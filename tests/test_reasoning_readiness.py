"""Synthetic generation and orchestration only; no target loads or frozen split reads."""
import copy
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rwsp import reasoning_worker as worker, reasoning_readiness as study, readiness_lifecycle as lifecycle
from rwsp.reasoning_data import subset
from rwsp.targets import canonical_json


class Tokenizer:
    eos_token_id = 248046
    all_special_ids = [248044, 248045, 248046]
    pieces = {1: 'state updates', 2: 'Answer: A', 3: 'Answer: B', 4: 'Answer: C',
              5: ' ', 6: '</think>', 7: 'extra', 248069: '</think>', 248068: '<think>',
              248044: '<|endoftext|>', 248045: '<|im_start|>', 248046: '<|im_end|>'}

    def convert_tokens_to_ids(self, token):
        return {'<|endoftext|>': 248044, '<|im_end|>': 248046, '<think>': 248068, '</think>': 248069}[token]

    def decode(self, ids, **kwargs):
        assert kwargs == {'skip_special_tokens': False}
        return ''.join(self.pieces.get(number, 'x') for number in ids)

    def apply_chat_template(self, messages, **kwargs):
        assert kwargs == dict(tokenize=False, add_generation_prompt=True, enable_thinking=True)
        return messages[0]['content'] + worker.SUFFIX

    def encode(self, text, **kwargs):
        return [100, 101]

    def __call__(self, text, **kwargs):
        import torch
        return {'input_ids': torch.tensor([[100, 101]]), 'attention_mask': torch.ones((1, 2), dtype=torch.long)}


def fixture(root):
    raw, rows, groups = subset()
    manifest = json.loads((study.ROOT / study.MANIFEST).read_text())
    path = root / 'reward.jsonl'
    path.write_bytes(raw)
    rows, groups, attrs = study.load_reward(path, manifest, manifest['reward']['sha256'])
    protocol = root / 'protocol.toml'
    protocol.write_text('synthetic reviewed protocol')
    return dict(rows=rows, groups=groups, attributes=attrs, tokenizer=Tokenizer(), pins={}, provenance={},
                protocol_path=protocol, latch_directory=root / 'latches', python=Path(sys.executable), init_job={'action': 'init'})


def record(row, predicted=None):
    predicted = predicted or row['answer']
    ids = [1, worker.CLOSE, {'A': 2, 'B': 3, 'C': 4}[predicted], worker.EOS[1]]
    rendered, prompt_ids = worker.render_prompt(Tokenizer(), row['prompt'])
    return dict(id=row['id'], prompt=row['prompt'], gold=row['answer'], **worker.parse(Tokenizer(), ids),
        generated_token_ids=ids, correct=predicted == row['answer'], rendered_prompt=rendered,
        prompt_token_ids=prompt_ids, prompt_sha256=hashlib.sha256(rendered.encode()).hexdigest(),
        prompt_tokens_sha256=hashlib.sha256(canonical_json(prompt_ids)).hexdigest(),
        generated_tokens_sha256=hashlib.sha256(canonical_json(ids)).hexdigest(),
        generation_config=worker.config_audit(worker.expected_config()), peak_rss_bytes=1234)


class Fake:
    def __init__(self, python, module):
        self.module, self.jobs, self.limits, self.closed = module, [], [], False

    def call(self, job, **limits):
        self.jobs.append(job)
        self.limits.append(limits)
        if job['action'] == 'init':
            return {'runtime': dict(torch_threads=4, address_space_limit_bytes=[worker.ADDRESS_BYTES] * 2,
                generation_config=worker.config_audit(worker.expected_config()))}, .01, .02
        return {'records': [record(job['row'])]}, .01, .02

    def close(self):
        self.closed = True


class ReasoningTests(unittest.TestCase):
    def test_token_position_parser_and_boundaries(self):
        tok = Tokenizer()
        cases = [([1, worker.CLOSE, 2, 248046], 'A', None),
            ([1, worker.CLOSE, 3, 248044], 'B', None),
            ([1] * 253 + [worker.CLOSE, 4, 248046], 'C', None),
            ([1] * 256, None, 'truncated'), ([1, worker.CLOSE, 2], None, 'missing_or_nonterminal_eos'),
            ([1, worker.CLOSE, worker.CLOSE, 2, 248046], None, 'think_markers'),
            ([worker.OPEN, 1, worker.CLOSE, 2, 248046], None, 'think_markers'),
            ([5, worker.CLOSE, 2, 248046], None, 'empty_reasoning'),
            ([1, 6, 2, 248046], None, 'think_markers'),
            ([1, worker.CLOSE, 2, 7, 248046], None, 'final_format'),
            ([1, worker.CLOSE, 248045, 2, 248046], None, 'special_token_in_final'),
            ([1, 248044, worker.CLOSE, 2, 248046], None, 'missing_or_nonterminal_eos')]
        for ids, predicted, reason in cases:
            with self.subTest(ids=ids[:6]):
                parsed = worker.parse(tok, ids)
                self.assertEqual((parsed['prediction'], parsed['parse_reason']), (predicted, reason))
        for ids in ([], [True], [-1], [248320], [1]*257):
            with self.assertRaises(ValueError):
                worker.parse(tok, ids)
        tok.pieces = dict(tok.pieces, **{})
        tok.pieces[1] = 'x' * 65537
        with self.assertRaisesRegex(ValueError, 'text cap'):
            worker.parse(tok, [1, worker.CLOSE, 2, 248046])

    def test_effective_config_real_library_merge_rejects_hidden_defaults(self):
        from transformers import GenerationConfig
        from transformers.generation.utils import GenerationMixin
        model = SimpleNamespace(generation_config=GenerationConfig(eos_token_id=248044))
        model._prepare_generation_config = lambda config: GenerationMixin._prepare_generation_config(model, config)
        effective = worker.effective_config(model)
        self.assertEqual(effective.eos_token_id, [248044, 248046])
        self.assertEqual(effective.max_new_tokens, 256)
        for field, value in [('min_new_tokens', 20), ('forced_eos_token_id', 32),
                             ('repetition_penalty', 1.5), ('sequence_bias', {(1,): 5.}),
                             ('unexpected_custom_field', 17)]:
            model.generation_config = GenerationConfig(**{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'effective generation'):
                worker.effective_config(model)

    def test_fake_autoregressive_generate_request_and_output_audit(self):
        import torch
        from transformers import GenerationConfig
        from transformers.generation.utils import GenerationMixin
        class Model:
            generation_config = GenerationConfig()
            _prepare_generation_config = GenerationMixin._prepare_generation_config
            def generate(self, **kwargs):
                self.kwargs = kwargs
                kwargs['logits_processor'][0](torch.tensor([[100, 101]]), torch.zeros(1, 248320))
                return torch.tensor([[100, 101, 1, worker.CLOSE, 2, 248046]])
        model = Model()
        runtime = SimpleNamespace(model=model, tokenizer=Tokenizer(), device='cpu')
        with tempfile.TemporaryDirectory() as temporary:
            prepared = fixture(Path(temporary))
            result = worker.generate(runtime, prepared['rows'][0])
            study.validate_records([result], prepared, partial=True)
            self.assertEqual(model.kwargs['logits_to_keep'], 1)
            self.assertTrue(model.kwargs['generation_config'].use_cache)
            for key, value in [('generated_tokens_sha256', 'bad'), ('prompt_token_ids', [999]),
                               ('prediction', 'C'), ('generated_text', 'forged'), ('correct', 1)]:
                changed = copy.deepcopy(result)
                changed[key] = value
                with self.subTest(key=key), self.assertRaises(ValueError):
                    study.validate_records([changed], prepared, partial=True)
            with self.assertRaises(ValueError):
                study.validate_records([result], prepared)

    def test_special_and_render_identity_refusal(self):
        tok = Tokenizer()
        worker.check_tokenizer(tok)
        tok.eos_token_id = 248044
        with self.assertRaises(ValueError):
            worker.check_tokenizer(tok)
        with patch.object(Tokenizer, 'apply_chat_template', return_value='no think'):
            with self.assertRaises(ValueError):
                worker.render_prompt(Tokenizer(), 'input')
        with patch.object(Tokenizer, 'encode', return_value=[1]*513):
            with self.assertRaises(ValueError):
                worker.render_prompt(Tokenizer(), 'input')

    def test_address_limit_in_synthetic_child_before_runtime_initialization(self):
        script = 'from rwsp.reasoning_worker import address_limit; import json; print(json.dumps(address_limit()))'
        result = subprocess.check_output([sys.executable, '-c', script], cwd=study.ROOT, text=True)
        self.assertEqual(json.loads(result), [24 * 2**30] * 2)
        def fake_runtime(job):
            self.assertTrue(limited[0])
            return SimpleNamespace(restore=lambda: None, model=SimpleNamespace(eval=lambda: None),
                tokenizer=Tokenizer(), runtime_pin={}, base_checksum='base')
        limited = [False]
        def limit():
            limited[0] = True
            return [worker.ADDRESS_BYTES] * 2
        with patch.object(worker, 'address_limit', side_effect=limit), patch('rwsp.search_target.TargetRuntime', side_effect=fake_runtime), patch.object(worker, 'effective_config', return_value=worker.expected_config()):
            _, result = worker.initialize({'maximum_worker_address_bytes': worker.ADDRESS_BYTES})
        study.validate_runtime(result['runtime'])

    def test_reward_semantic_refusal_before_latch_and_finite_decisions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared = fixture(root)
            path = root / 'reward.jsonl'
            manifest = json.loads((study.ROOT / study.MANIFEST).read_text())
            path.write_bytes(path.read_bytes().replace(b'Answer: A', b'Answer: Z', 1))
            with self.assertRaises(ValueError):
                study.load_reward(path, manifest, hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertFalse(prepared['latch_directory'].exists())
            records = [record(row) for row in prepared['rows']]
            summary = study.summarize(records, prepared)
            self.assertEqual(summary['valid_answers'], 12)
            self.assertEqual(summary['correct_groups'], 6)
            for correct, candidate in [(7, False), (8, True), (10, True), (11, False)]:
                verdict = study.decision(dict(summary, correct_rows=correct, error_groups=2))
                self.assertEqual(verdict['branch'] == 'candidate_for_separate_review', candidate)
            self.assertIn('output_contract', study.decision(dict(summary, valid_answers=11))['stop_reasons'])

    def test_incremental_responses_runtime_refusal_and_latch(self):
        for failure in (False, True):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                prepared = fixture(root)
                workers = []
                def factory(*args, **kwargs):
                    self.assertEqual(len(list(prepared['latch_directory'].iterdir())), 1)
                    instance = Fake(*args, **kwargs)
                    original = instance.call
                    def call(job, **limits):
                        if job['action'] == 'row' and job['row']['id'] == prepared['rows'][1]['id']:
                            self.assertTrue((root/'run/row-00.json').exists())
                            if failure:
                                raise TimeoutError('synthetic in-flight failure')
                        return original(job, **limits)
                    instance.call = call
                    workers.append(instance)
                    return instance
                options = dict(preflight=lambda: prepared, validate=study.validate_records,
                    summarize=study.summarize, decide=study.decision, resident_factory=factory,
                    adapter=lifecycle.Adapter(lifecycle.Limits(600, 2400, 90, 360),
                        'rwsp.reasoning_worker', study.batches, study.validate_runtime, 'reasoning'))
                report = lifecycle.run(root/'run', **options)
                self.assertEqual(report['status'], 'failed' if failure else 'complete')
                self.assertTrue(workers[0].closed)
                self.assertEqual(workers[0].module, 'rwsp.reasoning_worker')
                self.assertTrue((root/'run/row-00.json').exists())
                self.assertEqual((root/'run/row-01.json').exists(), not failure)
                if failure:
                    self.assertNotIn('readiness', report)
                else:
                    self.assertEqual(len(workers[0].jobs), 13)
                    self.assertEqual(report['conditions']['reasoning']['valid_answers'], 12)
                refused = lifecycle.run(root/'second', **options)
                self.assertEqual(refused['status'], 'failed')
                self.assertEqual(len(workers), 1)

    def test_exact_legacy_defaults_jobs_batches_and_four_limits(self):
        from tests.test_compositional_readiness import fixture as old_fixture, Fake as OldFake
        from rwsp import compositional_readiness as old
        self.assertEqual(lifecycle.Limits(), lifecycle.Limits(300, 1200, 90, 360))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared, _ = old_fixture(root)
            created = []
            def factory(python, module):
                self.assertEqual(module, 'rwsp.task_readiness_worker')
                instance = OldFake(python, module)
                created.append(instance)
                return instance
            report = lifecycle.run(root/'old', preflight=lambda: prepared, validate=old.validate_records,
                summarize=old.summarize, decide=old.decision, resident_factory=factory)
            self.assertEqual(report['status'], 'complete')
            self.assertEqual(created[0].jobs, [prepared['init_job'], {'action': 'condition', 'rows': prepared['rows']}])
            self.assertEqual([item['stage'] for item in json.loads((root/'old/costs.json').read_text())], ['preflight', 'cpu_load', 'composition', 'cleanup'])
        with tempfile.TemporaryDirectory() as temporary:
            attempt = lifecycle.Attempt(Path(temporary), None)
            attempt.worker = SimpleNamespace(call=lambda job, **limits: ({'limits': limits}, .01, .02))
            attempt.started, attempt.controller_started = 100., 10.
            with patch.object(lifecycle.time, 'monotonic', return_value=100.), patch.object(lifecycle.time, 'process_time', return_value=10.):
                self.assertEqual(attempt.call('stage', {})['limits'], {'seconds': 90, 'cpu_seconds': 360})
            # Remaining totals, not just stage maxima, bind both independent caps.
            with patch.object(lifecycle.time, 'monotonic', return_value=390.), patch.object(lifecycle.time, 'process_time', return_value=1170.):
                limits = attempt.call('remaining', {})['limits']
                self.assertEqual(limits['seconds'], 5)
                self.assertAlmostEqual(limits['cpu_seconds'], 19.98)

    def test_whole_run_alarm_and_preflight_fail_before_consumption(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared = fixture(root)
            alarms = []
            def alarm(which, seconds):
                alarms.append(seconds)
            with patch.object(lifecycle.signal, 'setitimer', side_effect=alarm):
                result = lifecycle.run(root/'run', preflight=lambda: prepared, validate=study.validate_records,
                    summarize=study.summarize, decide=study.decision, resident_factory=Fake,
                    adapter=lifecycle.Adapter(lifecycle.Limits(600, 2400, 90, 360), batches=study.batches))
            self.assertEqual(result['status'], 'complete')
            self.assertEqual(alarms[0], 90)
            self.assertTrue(594 < alarms[1] <= 595)
            self.assertEqual(alarms[-2:], [0, 0])
            def fail():
                raise ValueError('synthetic source refusal')
            result = lifecycle.run(root/'refusal', preflight=fail, validate=None, summarize=None, decide=None,
                resident_factory=lambda *args, **kwargs: self.fail('worker constructed'))
            self.assertEqual(result['status'], 'failed')

    def test_alarm_interrupts_inflight_and_refuses_runtime_before_first_row(self):
        for mode in ('alarm', 'runtime'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                prepared = fixture(root)
                class Interrupted(Fake):
                    def call(self, job, **limits):
                        if job['action'] == 'row':
                            self_outer.assertEqual(mode, 'alarm')
                            signal.getsignal(signal.SIGALRM)(signal.SIGALRM, None)
                        result = super().call(job, **limits)
                        if mode == 'runtime':
                            result[0]['runtime']['address_space_limit_bytes'] = [16 * 2**30] * 2
                        return result
                self_outer = self
                result = lifecycle.run(root/'run', preflight=lambda: prepared, validate=study.validate_records,
                    summarize=study.summarize, decide=study.decision, resident_factory=Interrupted,
                    adapter=lifecycle.Adapter(lifecycle.Limits(600, 2400, 90, 360),
                        'rwsp.reasoning_worker', study.batches, study.validate_runtime, 'reasoning'))
                self.assertEqual(result['status'], 'failed')
                self.assertNotIn('readiness', result)
                self.assertFalse((root/'run/row-00.json').exists())
                if mode == 'alarm':
                    self.assertEqual(result['error_type'], 'TimeoutError')

    def test_complete_malformed_rows_preserve_null_and_no_semantic_zero_fabrication(self):
        with tempfile.TemporaryDirectory() as temporary:
            prepared = fixture(Path(temporary))
            records = [record(row) for row in prepared['rows']]
            for result in records:
                ids = [1] * 256
                result.update(worker.parse(Tokenizer(), ids), generated_token_ids=ids, correct=False,
                    generated_tokens_sha256=hashlib.sha256(canonical_json(ids)).hexdigest())
            study.validate_records(records, prepared)
            summary = study.summarize(records, prepared)
            self.assertIsNone(summary['valid_only_semantic_accuracy'])
            self.assertEqual(summary['output_letter_counts'], {})
            self.assertEqual(summary['parse_reasons'], {'truncated': 12})
            self.assertEqual(study.decision(summary)['branch'], 'stop_fixed_scoring_scope')

    def test_protocol_and_source_refusal_precedes_all_asset_or_worker_access(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            protocol = root / study.PROTOCOL
            protocol.parent.mkdir(parents=True)
            text = (study.ROOT / study.PROTOCOL).read_text()
            protocol.write_text(text.replace('maximum_new_tokens = 256', 'maximum_new_tokens = 257'))
            with patch.object(study, 'ROOT', root), patch.object(study.composition, 'frozen_sources') as pins:
                with self.assertRaisesRegex(ValueError, 'protocol limits'):
                    study.preflight(protocol)
                pins.assert_not_called()
            protocol.write_text(text)
            with patch.object(study, 'ROOT', root), patch.object(study.composition, 'frozen_sources', side_effect=ValueError('synthetic source refusal')):
                with self.assertRaisesRegex(ValueError, 'source refusal'):
                    study.preflight(protocol)
