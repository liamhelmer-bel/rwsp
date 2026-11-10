"""Trusted offline reward/decision/lifecycle checks; never load a target."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from rwsp import compositional_readiness as study, readiness_lifecycle as lifecycle
from rwsp.compositional_data import prepare
from rwsp.search_worker import WorkerFailure
from rwsp.targets import canonical_json


def fixture(root):
    manifest = prepare(root / 'data')
    rows, groups, attributes = study.load_reward(root / 'data/reward.jsonl', manifest,
        manifest['split_manifest']['splits']['reward']['sha256'])
    protocol = root / 'protocol.toml'
    protocol.write_text('frozen test protocol')
    return {'rows': rows, 'groups': groups, 'attributes': attributes, 'pins': {}, 'provenance': {},
        'protocol_path': protocol, 'latch_directory': root / 'latches', 'python': Path('/unused/python'),
        'init_job': {'action': 'init'}}, manifest


def record(row, predicted):
    logits = [2. if label == predicted else 0. for label in 'ABC']
    return {'id': row['id'], 'prompt': row['prompt'], 'gold': row['answer'], 'prediction': predicted,
        'semantic_prediction': predicted, 'correct': predicted == row['answer'],
        'exact_correct': predicted == row['answer'], 'tied': False, 'logits': logits,
        'label_probability_mass': .9, 'margin': 2.,
        'label_encodings': {'A': [32], 'B': [33], 'C': [34]}, 'prompt_token_ids': [101, 102],
        'prompt_tokens_sha256': hashlib.sha256(canonical_json([101, 102])).hexdigest(),
        'top_tokens': [{'id': token, 'text': 'token', 'logit': 0., 'probability': .1} for token in range(10)]}


class Fake:
    def __init__(self, _python, module):
        self.closed = False
        self.jobs = []

    def call(self, job, **limits):
        self.jobs.append(job)
        if job['action'] == 'init':
            return {'status': 'ready', 'runtime': {'torch_threads': 4}}, .01, .02
        return {'status': 'ok', 'records': [record(row, row['answer']) for row in job['rows']]}, .01, .02

    def close(self):
        self.closed = True


class CompositionReadinessTests(unittest.TestCase):
    def test_reward_validator_rejects_semantic_mutations_after_rehash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared, manifest = fixture(root)
            path = root / 'mutated.jsonl'
            rows = [{key: value for key, value in row.items() if key != 'prompt'} for row in prepared['rows']]
            for mutation in ('gold', 'operation', 'variant', 'id', 'extra', 'group'):
                changed, metadata = copy.deepcopy(rows), copy.deepcopy(manifest)
                if mutation == 'gold':
                    changed[0]['answer'] = 'ABC'[('ABC'.index(changed[0]['answer']) + 1) % 3]
                elif mutation == 'operation':
                    changed[0]['input'] = changed[0]['input'].replace('Program: TURN', 'Program: FLIP')
                    changed[0]['input'] = changed[0]['input'].replace('Program: FLIP', 'Program: FLIP FLIP')
                elif mutation == 'variant':
                    changed[1]['input'] = changed[0]['input']
                elif mutation == 'id':
                    changed[1]['id'] = changed[0]['id']
                elif mutation == 'extra':
                    changed[0]['extra'] = 'injected'
                else:
                    metadata['groups']['reward'][0]['row_ids'].reverse()
                raw = b''.join(canonical_json(row) + b'\n' for row in changed)
                path.write_bytes(raw)
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    study.load_reward(path, metadata, hashlib.sha256(raw).hexdigest())
            with self.assertRaisesRegex(ValueError, 'reward bytes'):
                study.load_reward(root/'data/reward.jsonl', manifest, '0' * 64)

    def test_audit_summary_and_decision_boundaries(self):
        with tempfile.TemporaryDirectory() as temporary:
            prepared, _ = fixture(Path(temporary))
            records = [record(row, row['answer']) for row in prepared['rows']]
            study.validate_records(records, prepared)
            summary = study.summarize(records, prepared)
            self.assertEqual(summary['correct_groups'], 24)
            self.assertEqual(summary['per_gold_label']['B'], {'correct': 48, 'total': 48})
            self.assertEqual(study.decision(summary)['stop_reasons'], ['insufficient_error_headroom', 'too_few_error_groups'])
            for count, branch in [(88, 'stop_fixed_task'), (89, 'candidate_for_separate_review'),
                                  (129, 'candidate_for_separate_review'), (130, 'stop_fixed_task')]:
                self.assertEqual(study.decision(dict(summary, correct_rows=count, error_groups=3))['branch'], branch)
            for field, value in [('prediction', 'A' if records[0]['prediction'] != 'A' else 'B'),
                                 ('tied', True), ('prompt_tokens_sha256', '0'*64),
                                 ('label_encodings', {'A': [33], 'B': [32], 'C': [34]}),
                                 ('logits', [float('nan'), 0., 0.]), ('correct', False)]:
                changed = copy.deepcopy(records)
                changed[0][field] = value
                with self.subTest(field=field), self.assertRaises(ValueError):
                    study.validate_records(changed, prepared)

    def test_real_latch_order_refusal_and_worker_cleanup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared, _ = fixture(root)
            workers = []
            def factory(*args, **kwargs):
                self.assertEqual(len(list(prepared['latch_directory'].iterdir())), 1)
                worker = Fake(*args, **kwargs)
                workers.append(worker)
                return worker
            report = lifecycle.run(root/'run', preflight=lambda: prepared, validate=study.validate_records,
                summarize=study.summarize, decide=study.decision, resident_factory=factory)
            self.assertEqual(report['status'], 'complete')
            self.assertTrue(report['accounting_complete'])
            self.assertTrue(workers[0].closed)
            self.assertEqual(report['successful_worker_cpu_seconds'], .04)
            refused = lifecycle.run(root/'second', preflight=lambda: prepared, validate=study.validate_records,
                summarize=study.summarize, decide=study.decision, resident_factory=factory)
            self.assertEqual(refused['status'], 'failed')
            self.assertNotIn('readiness', refused)
            self.assertEqual(len(workers), 1)

    def test_preflight_failure_leaves_latch_and_worker_unstarted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            def fail():
                raise ValueError('source identity')
            with patch.object(lifecycle, 'Resident') as worker:
                report = lifecycle.run(root/'run', preflight=fail, validate=None, summarize=None,
                    decide=None, resident_factory=worker)
            worker.assert_not_called()
            self.assertEqual(report['status'], 'failed')
            self.assertNotIn('readiness', report)
            self.assertEqual(sorted(path.name for path in root.iterdir()), ['run'])
            self.assertGreaterEqual(report['preflight_child_cpu_seconds'], 0.)

    def test_worker_failure_unknown_cleanup_and_source_mutation_remove_verdict(self):
        for failure in ('worker', 'close', 'source', 'thread', 'interrupt'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                prepared, _ = fixture(root)
                worker = Fake(None, None)
                if failure == 'worker':
                    worker.call = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                        WorkerFailure('timeout', unknown_quiescence=True, elapsed=.01, conservative_cpu=.2))
                elif failure == 'close':
                    worker.close = lambda: (_ for _ in ()).throw(ValueError('reap failed'))
                elif failure == 'thread':
                    worker.call = lambda *_args, **_kwargs: ({'runtime': {'torch_threads': 8}}, .01, .02)
                elif failure == 'interrupt':
                    worker.call = lambda *_args, **_kwargs: (_ for _ in ()).throw(KeyboardInterrupt())
                checker = patch.object(lifecycle.diagnostic, 'verify_sources', side_effect=ValueError('source changed')) if failure == 'source' else patch.object(lifecycle.diagnostic, 'verify_sources')
                with checker:
                    report = lifecycle.run(root/'run', preflight=lambda: prepared, validate=study.validate_records,
                        summarize=study.summarize, decide=study.decision, resident_factory=lambda *_args, **_kwargs: worker)
                self.assertEqual(report['status'], 'failed')
                self.assertNotIn('readiness', report)
                if failure in ('worker', 'close', 'source', 'interrupt'):
                    self.assertFalse(report['accounting_complete'])
                if failure != 'close':
                    self.assertTrue(worker.closed)
                if failure == 'worker':
                    self.assertGreaterEqual(report['charged_cpu_seconds'], .2)

    def test_cpu_response_and_artifact_budgets_stop_without_verdict(self):
        for failure in ('cpu', 'response', 'artifact'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                prepared, _ = fixture(root)
                worker = Fake(None, None)
                original = worker.call
                def call(job, **limits):
                    response, elapsed, cpu = original(job, **limits)
                    if failure == 'cpu':
                        cpu = 1201.
                    elif failure == 'response':
                        response['oversized'] = 'x'*1048576
                    elif job['action'] == 'condition':
                        (root/'run/bulk').write_bytes(b'x'*8388608)
                    return response, elapsed, cpu
                worker.call = call
                report = lifecycle.run(root/'run', preflight=lambda: prepared, validate=study.validate_records,
                    summarize=study.summarize, decide=study.decision, resident_factory=lambda *_args, **_kwargs: worker)
                self.assertEqual(report['status'], 'failed')
                self.assertNotIn('readiness', report)
                self.assertTrue(worker.closed)
                if failure == 'cpu':
                    self.assertTrue(report['resource_budget_exceeded'])

    def test_real_frozen_source_check_refuses_uncommitted_protocol_without_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'rwsp').mkdir()
            path = root/'protocol.toml'
            path.write_text('uncommitted')
            with patch.object(study, 'ROOT', root), patch.object(study.subprocess, 'check_output', return_value=b'committed'):
                with self.assertRaisesRegex(ValueError, 'uncommitted source'):
                    study.frozen_sources(path)

    def test_preflight_checks_generator_source_and_never_opens_frozen_evaluation_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared, manifest = fixture(root)
            protocol = tomllib.loads((study.ROOT/study.PROTOCOL).read_text())
            protocol.update(runtime_python=str(Path(__import__('sys').prefix)/'bin/python'),
                runtime_lock='lock', target_inputs_manifest='inputs.json', data_manifest='manifest.json',
                reward_path='data/reward.jsonl', local_assets_root=str(root), target_path='target')
            (root/'lock').write_text('fixture lock')
            (root/'target').mkdir()
            (root/'target/weights').write_text('fixture weights')
            inputs = {'files': [{'path': 'target/weights', 'size_bytes': 15,
                                 'sha256': study.digest(root/'target/weights')}]}
            (root/'inputs.json').write_bytes(canonical_json(inputs))
            (root/'manifest.json').write_bytes(canonical_json(manifest))
            for name in ('runtime_lock', 'target_inputs_manifest', 'data_manifest'):
                protocol[name+'_sha256'] = study.digest(root/protocol[name])
            for split in ('reward', 'held_out', 'final'):
                protocol[split+'_sha256'] = manifest['split_manifest']['splits'][split]['sha256']
            spec = root/'docs/phase2/published-snapshot-spec.json'
            spec.parent.mkdir(parents=True)
            spec.write_text('{"target":{"tensors":[],"checkpoint_sha256":"fixture"}}')
            path = root/study.PROTOCOL
            path.parent.mkdir(parents=True)
            path.write_text(''.join(f'{key} = {json.dumps(value)}\n' for key, value in protocol.items()))
            opened = []
            actual_read = study.read_regular
            def read(candidate, limit):
                opened.append(candidate)
                self.assertNotIn(candidate.name, ('held_out.jsonl', 'final.jsonl'))
                return actual_read(candidate, limit)
            pins = {'rwsp/compositional_data.py': manifest['generator_source_sha256']}
            with patch.object(study, 'ROOT', root), patch.object(study, 'frozen_sources', return_value=pins), \
                 patch.object(study, 'read_regular', side_effect=read), \
                 patch.object(study.subprocess, 'check_output', return_value='fixture-head'):
                result = study.preflight(path)
                self.assertEqual(len(result['rows']), 144)
                self.assertIn(root/'data/reward.jsonl', opened)
                pins['rwsp/compositional_data.py'] = '0'*64
                with self.assertRaisesRegex(ValueError, 'generator identity'):
                    study.preflight(path)

    def test_144_real_scorer_records_fit_ipc_at_token_cap(self):
        import torch
        from types import SimpleNamespace
        from rwsp.task_readiness_worker import score
        class Tokenizer:
            def apply_chat_template(self, messages, **kwargs):
                return messages[0]['content']
            def __call__(self, text, **kwargs):
                return {'input_ids': torch.ones((1, 512), dtype=torch.long)}
            def decode(self, ids, **kwargs):
                return 'token'
            def encode(self, text, **kwargs):
                return [32 + 'ABC'.index(text.strip())]
        with tempfile.TemporaryDirectory() as temporary:
            prepared, _ = fixture(Path(temporary))
            runtime = SimpleNamespace(tokenizer=Tokenizer(), device='cpu')
            logits = torch.zeros(40)
            logits[33] = 3
            with patch('rwsp.task_readiness_worker.full_logits', return_value=logits) as forward:
                response = score(runtime, prepared['rows'])
            study.validate_records(response['records'], prepared)
            self.assertEqual(forward.call_count, 144)
            self.assertLess(len(canonical_json(response)) + 1, 1048576)
