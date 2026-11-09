"""Offline data, decision, lifecycle and scorer integration checks; no model loads."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from rwsp import retrieval_readiness as study
from rwsp.retrieval_data import prepare
from rwsp.retrieval_reward import load_reward
from rwsp.search_worker import WorkerFailure
from rwsp.targets import canonical_json
from tests.test_task_readiness import record


def protocol():
    return tomllib.loads((study.ROOT / study.PROTOCOL).read_text())


def data(root):
    manifest = prepare(root / 'data')
    sha = manifest['split_manifest']['splits']['reward']['sha256']
    rows, groups, attributes = load_reward(root / 'data/reward.jsonl', manifest, sha)
    return manifest, rows, groups, attributes


def audited_record(row, predicted):
    return record(row, predicted) | {'prompt': row['prompt'],
        'label_encodings': {label: [token] for label, token in zip('ABC', (32, 33, 34), strict=True)},
        'prompt_token_ids': [101, 102], 'logits': [0., 1., 0.],
        'top_tokens': [{'id': token, 'text': str(token), 'logit': 0., 'probability': .1}
                       for token in range(10)]}


class RetrievalReadinessTests(unittest.TestCase):
    def test_reward_only_invariants_and_unchanged_prompt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, rows, groups, attributes = data(root)
            self.assertEqual(len(groups), 36)
            self.assertEqual(len(rows), 72)
            self.assertTrue(all(row['prompt'] == row['input'] for row in rows))
            self.assertEqual(sum(meta['queried_value_duplicated'] for meta in attributes.values()), 24)
            path = root / 'data/reward.jsonl'
            original = path.read_bytes()
            # Rehash each mutation so the semantic checks are independently tested.
            for mutate in ('gold', 'query', 'reverse', 'membership', 'namespace', 'cell', 'duplicate_id'):
                changed = copy.deepcopy(rows)
                m = copy.deepcopy(manifest)
                for row in changed:
                    row.pop('prompt')
                if mutate == 'gold':
                    changed[0]['answer'] = 'C'
                elif mutate == 'query':
                    changed[0]['input'] = changed[0]['input'].replace('Query: key_', 'Query: absent_')
                elif mutate == 'reverse':
                    changed[1]['input'] = changed[0]['input']
                elif mutate == 'membership':
                    m['groups']['reward'][0]['row_ids'].reverse()
                elif mutate == 'namespace':
                    old = changed[0]['input'].splitlines()[2].split(':')[0]
                    for row in changed[:2]:
                        row['input'] = row['input'].replace(old, 'key_000000000000')
                elif mutate == 'cell':
                    # Exchange two value names consistently in a reverse pair.
                    for row in changed[:2]:
                        row['input'] = row['input'].replace(': A', ': X').replace(': B', ': A').replace(': X', ': B')
                        row['answer'] = 'B'
                else:
                    changed[1]['id'] = changed[0]['id']
                raw = b''.join(canonical_json(row) + b'\n' for row in changed)
                path.write_bytes(raw)
                sha = hashlib.sha256(raw).hexdigest()
                m['split_manifest']['splits']['reward'].update(sha256=sha, size_bytes=len(raw))
                with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                    load_reward(path, m, sha)
            path.write_bytes(original)
            with self.assertRaisesRegex(ValueError, 'byte identity'):
                load_reward(path, manifest, '0' * 64)

    def test_controller_rejects_malformed_worker_audits(self):
        with tempfile.TemporaryDirectory() as temporary:
            _, rows, _, _ = data(Path(temporary))
            records = [audited_record(row, row['answer']) for row in rows]
            study.validate_records(records, rows)
            mutations = {
                'label_swap': {'label_encodings': {'A': [33], 'B': [32], 'C': [34]}},
                'label_multitoken': {'label_encodings': {'A': [32, 50], 'B': [33], 'C': [34]}},
                'missing_label': {'label_encodings': {'A': [32], 'B': [33]}},
                'float_label_id': {'label_encodings': {'A': [32.], 'B': [33], 'C': [34]}},
                'empty_tokens': {'prompt_token_ids': []},
                'excess_tokens': {'prompt_token_ids': [1] * 513},
                'invalid_token': {'prompt_token_ids': [-1]},
                'boolean_token': {'prompt_token_ids': [True]},
                'missing_logits': {'logits': None},
                'logit_count': {'logits': [0., 1.]},
                'logit_nan': {'logits': [0., float('nan'), 1.]},
                'logit_inf': {'logits': [0., float('inf'), 1.]},
                'boolean_logit': {'logits': [0., True, 1.]},
                'top_count': {'top_tokens': records[0]['top_tokens'][:9]},
                'bad_top_entry': {'top_tokens': [{}] * 10},
                'top_nonfinite': {'top_tokens': [dict(records[0]['top_tokens'][0], logit=float('nan'))] * 10},
            }
            for name, change in mutations.items():
                changed = copy.deepcopy(records)
                changed[0].update(change)
                with self.subTest(mutation=name), self.assertRaisesRegex(ValueError, 'worker'):
                    study.validate_records(changed, rows)
            for count in (1, 512):
                records[0]['prompt_token_ids'] = [1] * count
                study.validate_records(records, rows)

    def test_fixed_boundary_branches_and_overlapping_reasons(self):
        for count in (0, 12, 13, 27, 28, 36):
            outcome = study.decision({'nonconstant': True, 'correct_groups': count})
            self.assertEqual(outcome['branch'] == 'candidate_for_separate_review', 13 <= count <= 27)
            self.assertFalse(outcome['automatic_comparison_authorized'])
            self.assertFalse(outcome['scientific_gate_passed'])
        outcome = study.decision({'nonconstant': False, 'correct_groups': 12})
        self.assertEqual(outcome['stop_reasons'], ['constant', 'floor'])
        self.assertEqual(study.decision({'nonconstant': False, 'correct_groups': 20})['branch'], 'stop_fixed_task')

    def fixture(self, root):
        _, rows, groups, attributes = data(root)
        return protocol(), {}, {'retrieval': rows}, groups, attributes, {'tensors': [], 'checkpoint_sha256': 'x'}, 10 * 2**30

    def fake_run(self, root, *, failure=None, source_failure=False, mutate=None, consume=None, runtime_threads=4):
        fixture = self.fixture(root)
        fixture[0]['consumed_protocol_directory'] = str(root / 'latches')
        events = []
        class Fake:
            def __init__(self, *args, **kwargs):
                events.append('worker')
                self.closed = False
            def call(self, job, **limits):
                self_test.assertLessEqual(limits['seconds'], 90)
                self_test.assertLessEqual(limits['cpu_seconds'], 360)
                if job['action'] == 'init':
                    return {'runtime': {'torch_threads': runtime_threads}}, .01, .01
                if failure:
                    raise failure
                records = [audited_record(row, row['answer']) for row in job['rows']]
                if mutate:
                    mutate(records)
                return {'records': records}, .01, .01
            def close(self):
                self.closed = True
                events.append('closed')
        self_test = self
        with patch.object(study, 'preflight', return_value=fixture), \
             patch.object(study.diagnostic, 'consume', side_effect=consume), \
             patch.object(study.diagnostic, 'verify_sources', side_effect=ValueError('changed') if source_failure else None):
            return study.run(study.ROOT / study.PROTOCOL, root / 'output', resident_factory=Fake), events

    def test_complete_ceiling_and_descriptive_breakdowns(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report, events = self.fake_run(root)
            self.assertEqual(events, ['worker', 'closed'])
            self.assertEqual(report['status'], 'complete')
            self.assertEqual(report['readiness']['stop_reasons'], ['ceiling'])
            summary = report['conditions']['retrieval']
            self.assertEqual(summary['correct_groups'], 36)
            self.assertEqual(summary['per_query_position'], {str(i): {'correct': 18, 'total': 18} for i in range(4)})
            self.assertEqual(summary['queried_value_multiplicity']['duplicated'], {'correct': 24, 'total': 24})
            costs = json.loads((root / 'output/costs.json').read_text())
            self.assertLess(costs[2]['response_bytes'], 1048576)

    def test_unknown_failure_and_source_changes_remove_verdict(self):
        for options in ({'source_failure': True}, {'runtime_threads': 8},
                        {'failure': WorkerFailure('deadline', conservative_cpu=500, unknown_quiescence=True)},
                        {'mutate': lambda records: records[0].update(gold='Z')},
                        {'mutate': lambda records: records[0].update(prompt_token_ids=[])},
                        {'mutate': lambda records: records[1].update(id=records[0]['id'])},
                        {'mutate': lambda records: records[0].update(prompt='different')},
                        {'mutate': lambda records: records[0].update(extra='x' * 1048576)}):
            with tempfile.TemporaryDirectory() as temporary, self.subTest(options=options):
                report, events = self.fake_run(Path(temporary), **options)
                self.assertEqual(report['status'], 'failed')
                self.assertNotIn('readiness', report)
                self.assertEqual(events[-1], 'closed')
                if 'runtime_threads' in options:
                    self.assertEqual(report['error'], 'worker CPU thread count differs')
                if 'failure' in options:
                    self.assertEqual(report['failed_conservative_cpu_seconds'], 500)
                    self.assertFalse(report['accounting_complete'])

    def test_real_latch_exclusive_and_preflight_failure_never_starts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = self.fixture(root)
            fixture[0]['consumed_protocol_directory'] = str(root / 'latches')
            events = []
            def preflight(_):
                events.append('preflight')
                return fixture
            actual_consume = study.diagnostic.consume
            def consume(*args):
                events.append('consume')
                actual_consume(*args)
            def worker(*args, **kwargs):
                events.append('worker')
                self.assertTrue((root / 'latches' / (study.digest(study.ROOT / study.PROTOCOL) + '.json')).is_file())
                raise WorkerFailure('synthetic startup stop', conservative_cpu=0)
            with patch.object(study, 'preflight', side_effect=preflight), \
                 patch.object(study.diagnostic, 'consume', side_effect=consume), \
                 patch.object(study.diagnostic, 'verify_sources'):
                study.run(study.ROOT / study.PROTOCOL, root / 'first', resident_factory=worker)
                self.assertEqual(events, ['preflight', 'consume', 'worker'])
                events.clear()
                report = study.run(study.ROOT / study.PROTOCOL, root / 'second', resident_factory=worker)
                self.assertEqual(events, ['preflight', 'consume'])
                self.assertEqual(report['error_type'], 'FileExistsError')
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(study, 'preflight', side_effect=ValueError('identity')), \
             patch.object(study.diagnostic, 'consume') as consume:
            def forbidden(*args, **kwargs):
                self.fail('worker started after bad preflight')
            report = study.run(study.ROOT / study.PROTOCOL, Path(temporary) / 'out', resident_factory=forbidden)
            consume.assert_not_called()
            self.assertEqual(report['status'], 'failed')

    def test_preflight_child_cpu_and_interrupt(self):
        from types import SimpleNamespace
        samples = [SimpleNamespace(ru_utime=2., ru_stime=1.), SimpleNamespace(ru_utime=2.7, ru_stime=1.3)]
        with tempfile.TemporaryDirectory() as temporary, patch.object(study.resource, 'getrusage', side_effect=samples):
            report, _ = self.fake_run(Path(temporary))
            self.assertAlmostEqual(report['preflight_child_cpu_seconds'], 1.)
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(study, 'preflight', side_effect=KeyboardInterrupt), \
             patch.object(study.diagnostic, 'consume') as consume:
            report = study.run(study.ROOT / study.PROTOCOL, Path(temporary) / 'out')
            consume.assert_not_called()
            self.assertTrue(report['interrupted'])
            self.assertFalse(report['accounting_complete'])
            self.assertNotIn('readiness', report)

    def test_preflight_opens_reward_only_and_pins_generator_not_preparation_head(self):
        import sys
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _, _ = data(root)
            manifest['code_commit'] = 'a' * 40  # Deliberately differs from current HEAD.
            p = protocol()
            p['runtime_python'] = str(Path(sys.prefix) / 'bin/python')
            p['local_assets_root'] = str(root)
            p['target_path'] = 'target'
            p['reward_path'] = 'data/reward.jsonl'
            p['runtime_lock'] = 'lock'
            (root / 'lock').write_text('locked')
            p['runtime_lock_sha256'] = study.digest(root / 'lock')
            (root / 'target').mkdir()
            (root / 'target/file').write_bytes(b'target')
            target_manifest = {'files': [{'path': 'target/file', 'size_bytes': 6,
                                         'sha256': study.digest(root / 'target/file')}]}
            p['target_inputs_manifest'] = 'inputs.json'
            (root / 'inputs.json').write_bytes(canonical_json(target_manifest))
            p['target_inputs_manifest_sha256'] = study.digest(root / 'inputs.json')
            p['data_manifest'] = 'manifest.json'
            (root / 'manifest.json').write_bytes(canonical_json(manifest))
            p['data_manifest_sha256'] = study.digest(root / 'manifest.json')
            for name in ('reward', 'held_out', 'final'):
                p[name + '_sha256'] = manifest['split_manifest']['splits'][name]['sha256']
            spec = root / 'docs/phase2/published-snapshot-spec.json'
            spec.parent.mkdir(parents=True)
            spec.write_text('{"target": {"tensors": [], "checkpoint_sha256": "x"}}')
            path = root / study.PROTOCOL
            path.parent.mkdir(parents=True)
            path.write_text(''.join(f'{key} = {json.dumps(value)}\n' for key, value in p.items()))
            opened = []
            actual_read = study.read_regular
            def tracked_read(candidate, limit):
                opened.append(candidate)
                self.assertNotIn(candidate.name, ('held_out.jsonl', 'final.jsonl'))
                return actual_read(candidate, limit)
            pins = {'rwsp/retrieval_data.py': manifest['generator_source_sha256']}
            with patch.object(study, 'ROOT', root), patch.object(study, 'frozen_sources', return_value=pins), \
                 patch.object(study, 'read_regular', side_effect=tracked_read), \
                 patch('rwsp.retrieval_reward.read_regular', side_effect=tracked_read):
                result = study.preflight(path)
                self.assertEqual(len(result[2]['retrieval']), 72)
                self.assertIn(root / 'data/reward.jsonl', opened)
                pins['rwsp/retrieval_data.py'] = '0' * 64
                with self.assertRaisesRegex(ValueError, 'generator identity'):
                    study.preflight(path)

    def test_seventy_two_scorer_records_fit_response_with_token_audit(self):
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
            _, rows, _, _ = data(Path(temporary))
            runtime = SimpleNamespace(tokenizer=Tokenizer(), device='cpu')
            logits = torch.zeros(40)
            logits[33] = 3
            with patch('rwsp.task_readiness_worker.full_logits', return_value=logits) as forward:
                response = score(runtime, rows)
            study.validate_records(response['records'], rows)
            self.assertEqual(forward.call_count, 72)
            self.assertLess(len(canonical_json(response)) + 1, 1048576)
            self.assertTrue(all(record['prompt'] == row['input'] for record, row in zip(response['records'], rows)))


if __name__ == '__main__':
    unittest.main()
