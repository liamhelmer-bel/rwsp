"""Offline readiness behavior and failure tests; never load model or split files."""
import hashlib
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from rwsp import task_readiness as study
from rwsp.task_readiness_worker import condition_rows, score
from rwsp.search_worker import WorkerFailure


def protocol():
    return tomllib.loads((study.ROOT / study.PROTOCOL).read_text())


def reward():
    return [{'id': f'g{i}-v{j}', 'input': f'Compare 10 + {10+i} with 11 + {10+i}.', 'answer': 'B'}
            for i in range(16) for j in range(2)]


def record(row, predicted='A'):
    return {'id': row['id'], 'gold': row['answer'], 'prediction': predicted,
        'semantic_prediction': predicted, 'correct': predicted == row['answer'],
        'exact_correct': predicted == row['answer'], 'tied': False,
        'prompt_sha256': hashlib.sha256(row['prompt'].encode()).hexdigest(),
        'label_probability_mass': .5, 'margin': .1}


class ReadinessTests(unittest.TestCase):
    def test_fixed_controls_and_numeric_semantics(self):
        p = protocol(); rows = reward()
        copy = condition_rows(p, rows, 'copy')
        self.assertEqual(len(copy), 12)
        self.assertEqual([r['answer'] for r in copy], list('ABC'*4))
        numeric = condition_rows(p, rows, 'numeric')
        self.assertIn('Compare 20 with 21.', numeric[0]['prompt'])
        self.assertEqual(numeric[0]['id'], rows[0]['id'])
        self.assertEqual(len({r['prompt'] for r in numeric}), 16)
        self.assertIn('Answer: C\n\nNow answer', condition_rows(p, rows, 'fewshot')[0]['prompt'])
        with self.assertRaisesRegex(ValueError, 'malformed'):
            condition_rows(p, [{**rows[0], 'input': 'injection'}], 'numeric')
        with self.assertRaisesRegex(ValueError, 'disagrees'):
            condition_rows(p, [{**rows[0], 'answer': 'A'}], 'numeric')

    def summaries(self, copy_good=True, numeric=8, fewshot=13, constant=False):
        return {'copy': {'correct_examples': 12 if copy_good else 9,
                         'per_label': {a: {'correct': 4 if copy_good else 3} for a in 'ABC'}},
            'numeric': {'nonconstant': not constant, 'correct_groups': numeric},
            'fewshot': {'nonconstant': not constant, 'correct_groups': fewshot}}

    def test_fixed_branches_and_no_winner(self):
        d = study.decision(self.summaries())
        self.assertEqual(d['candidates'], ['numeric'])
        self.assertEqual(d['conditions']['fewshot'], 'too_easy')
        self.assertFalse(d['automatic_comparison_authorized'])
        self.assertEqual(study.decision(self.summaries(fewshot=9))['candidates'], ['numeric','fewshot'])
        self.assertEqual(study.decision(self.summaries(constant=True))['branch'], 'stop_constant_family')
        self.assertEqual(study.decision(self.summaries(False))['branch'], 'stop_not_ready')
        poor_label = self.summaries(); poor_label['copy']['per_label']['C']['correct'] = 2
        self.assertFalse(study.decision(poor_label)['copy_ready'])
        self.assertEqual(study.decision(self.summaries(numeric=4))['conditions']['numeric'], 'below_band')
        for boundary in (5,12):
            self.assertIn('numeric', study.decision(self.summaries(numeric=boundary))['candidates'])

    def test_duplicate_summary_preserves_groups_and_per_label_counts(self):
        rows = condition_rows(protocol(), reward(), 'numeric')
        groups = {str(i): {'ids': [r['id'] for r in rows[2*i:2*i+2]]} for i in range(16)}
        result = study.summarize([record(r, 'B') for r in rows], groups)
        self.assertEqual(result['correct_groups'], 16)
        self.assertEqual(result['unique_prompts'], 16)
        self.assertEqual(len(result['duplicate_prompt_multiplicities']),16)
        self.assertEqual(result['per_label']['B'], {'correct':32,'total':32})
        self.assertFalse(result['nonconstant'])

    def test_worker_full_vocab_probabilities_and_token_cap(self):
        import torch
        class Tokenizer:
            def apply_chat_template(self, messages, **kwargs):
                self.kwargs = kwargs; return messages[0]['content']
            def __call__(self, text, **kwargs):
                return {'input_ids': torch.ones((1,self.length), dtype=torch.long)}
            def decode(self, ids, **kwargs): return str(ids)
            def encode(self, text, **kwargs): return [32+'ABC'.index(text.strip())]
        from types import SimpleNamespace
        tokenizer = Tokenizer(); tokenizer.length = 3
        runtime = SimpleNamespace(tokenizer=tokenizer, device='cpu')
        logits = torch.zeros(40); logits[33] = 3
        with patch('rwsp.task_readiness_worker.full_logits', return_value=logits) as forward:
            result = score(runtime, [{'id':'x','answer':'B','prompt':'copy B'}])['records'][0]
            self.assertTrue(result['correct'])
            self.assertEqual(result['top_tokens'][0]['id'],33)
            self.assertGreater(result['top_tokens'][0]['probability'],0)
            self.assertLess(result['label_probability_mass'],1)
            self.assertFalse(tokenizer.kwargs['enable_thinking'])
            tokenizer.length = 513
            with self.assertRaisesRegex(ValueError,'token cap'):
                score(runtime,[{'id':'x','answer':'B','prompt':'x'}])
            self.assertEqual(forward.call_count,1)

    def fixture(self):
        p = protocol(); batches = {c: condition_rows(p,reward(),c) for c in p['conditions']}
        groups = {str(i): {'ids': [r['id'] for r in reward()[2*i:2*i+2]]} for i in range(16)}
        return p, {}, batches, groups, {'tensors':[],'checkpoint_sha256':'x'}, 10*2**30

    def run_fake(self, root, failure=None, source_failure=False):
        class Fake:
            closed = False
            def __init__(self,*args,**kwargs): pass
            def call(self,job,**limits):
                if job['action']=='init': return {'runtime':{}},.1,.1
                if failure: raise failure
                return {'records':[record(r) for r in job['rows']]},.1,.1
            def close(self): self.closed=True
        with patch.object(study,'preflight',return_value=self.fixture()), \
             patch.object(study.diagnostic,'consume'), \
             patch.object(study.diagnostic,'verify_sources', side_effect=ValueError('source changed') if source_failure else None):
            return study.run(study.ROOT/study.PROTOCOL,root/'output',resident_factory=Fake)

    def test_controller_complete_and_source_change_blocks_readiness(self):
        with tempfile.TemporaryDirectory() as t:
            result = self.run_fake(Path(t))
            self.assertEqual(result['status'],'complete')
            self.assertEqual(result['readiness']['branch'],'stop_constant_family')
            self.assertTrue(result['accounting_complete'])
        with tempfile.TemporaryDirectory() as t:
            result = self.run_fake(Path(t),source_failure=True)
            self.assertEqual(result['status'],'failed')
            self.assertNotIn('readiness',result)

    def test_failure_charge_and_preflight_failure_never_load(self):
        with tempfile.TemporaryDirectory() as t:
            failure = WorkerFailure('timeout', elapsed=1, conservative_cpu=500, unknown_quiescence=True)
            result = self.run_fake(Path(t),failure=failure)
            self.assertEqual(result['failed_conservative_cpu_seconds'],500)
            self.assertFalse(result['accounting_complete'])
            self.assertNotIn('readiness',result)
        with tempfile.TemporaryDirectory() as t, patch.object(study,'preflight',side_effect=ValueError('identity mismatch')):
            with patch.object(study,'Resident') as worker:
                result = study.run(study.ROOT/study.PROTOCOL,Path(t)/'bad',resident_factory=worker)
                worker.assert_not_called()
                self.assertEqual(result['status'],'failed')


if __name__ == '__main__':
    unittest.main()
