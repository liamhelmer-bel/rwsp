"""Synthetic-only diagnostic checks; no model, endpoint or dataset loading."""
import tempfile
import json
import sys
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from rwsp import reward_diagnostic as controller
from rwsp.reward_diagnostic_worker import MAPS, ANCHORS, compare_reference, rendered_inputs, eos_ids
from rwsp.search_worker import WorkerFailure


class DiagnosticTests(unittest.TestCase):
    def test_map_roundtrip_and_pinned_anchors(self):
        self.assertEqual(MAPS['cyclic'], 'CAB')
        self.assertEqual(['ABC'[MAPS['cyclic'].index(s)] for s in 'ABC'], list('BCA'))
        self.assertEqual(ANCHORS, ['sum-025-033-v1','sum-025-033-v0','sum-026-026-v0'])

    def test_reference_disagreement_and_nonfinite(self):
        import torch
        self.assertTrue(compare_reference(torch.tensor([3., 2., 1.]), torch.tensor([3., 2., 1.]), .02)['passed'])
        self.assertFalse(compare_reference(torch.tensor([1., 1.01, 0.]), torch.tensor([1.01, 1., 0.]), .02)['passed'])
        with self.assertRaisesRegex(ValueError, 'nonfinite'):
            compare_reference(torch.tensor([float('nan'),0.,0.]), torch.zeros(3), .02)

    def test_prefill_is_whole_text_tokenization(self):
        import torch
        class Tokenizer:
            def apply_chat_template(self, messages, **kwargs):
                return 'rendered-chat'
            def __call__(self, text, **kwargs):
                self.text = text; self.kwargs = kwargs
                return {'input_ids': torch.tensor([[1,2]]), 'attention_mask': torch.tensor([[1,1]])}
        runtime = SimpleNamespace(tokenizer=Tokenizer(), device='cpu')
        text, _ = rendered_inputs(runtime, 'x', 'prefill')
        self.assertEqual(text, 'rendered-chatAnswer: ')
        self.assertEqual(runtime.tokenizer.text, text)
        self.assertFalse(runtime.tokenizer.kwargs['add_special_tokens'])
        with self.assertRaises(ValueError):
            rendered_inputs(runtime, 'x', 'unknown')

    def test_eos_fallback_and_validation(self):
        model = SimpleNamespace(generation_config=SimpleNamespace(eos_token_id=None),
                                config=SimpleNamespace(text_config=SimpleNamespace(eos_token_id=248044)))
        self.assertEqual(eos_ids(model), {248044})
        model.generation_config.eos_token_id = [248044, 248046]
        self.assertEqual(eos_ids(model), {248044, 248046})
        for value in [[], [None], True, -1]:
            model.generation_config.eos_token_id = value
            with self.assertRaises(ValueError): eos_ids(model)

    def static_fixture(self, root):
        """Tiny local files exercise real preflight without model imports or calls."""
        original = controller.ROOT / controller.PROTOCOL
        text = original.read_text()
        protocol = tomllib.loads(text)
        def write(relative, value):
            path = root/relative; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
            return path
        write('environments/phase3-cpu/uv.lock', b'lock')
        target = write('artifacts/phase1/target/config.json', b'{}')
        inputs = write('docs/phase1/inputs.json', {'files':[{'path':'artifacts/phase1/target/config.json',
            'sha256':controller.digest(target),'size_bytes':2}]})
        rows = [{'id':i,'input':'10 + 10 versus 10 + 10','answer':a} for i,a in zip(ANCHORS,'ABC')]
        rows += [{'id':f'zz-{i:02}','input':'10 + 10 versus 10 + 10','answer':'A'} for i in range(29)]
        reward = write('artifacts/phase3/arithmetic-v1/reward.jsonl',
                       b'\n'.join(json.dumps(row).encode() for row in rows))
        groups = {str(i):{'ids':[r['id'] for r in rows[i*2:i*2+2]]} for i in range(16)}
        manifest = write('docs/phase3/data-manifest.json', {'groups':{'reward':groups}})
        records = [{'id':r['id'],'logits':[1,0,0],'prediction':'A'} for r in rows]
        old = write('runs/phase3-comparison-v1/raw-stages.jsonl',
                    {'stage':'reward_probe','result':{'status':'ok','records':records}})
        provenance = write('runs/phase3-comparison-v1/provenance.json',
                           {'source_sha256':{'rwsp/search_target.py':'s','rwsp/search_worker.py':'w'}})
        write('docs/phase2/published-snapshot-spec.json', {'target':{'tensors':[],'checkpoint_sha256':'x'}})
        replacements = {'local_assets_root':str(root), 'runtime_python':sys.executable,
            'runtime_lock_sha256':controller.digest(root/'environments/phase3-cpu/uv.lock'),
            'target_inputs_manifest_sha256':controller.digest(inputs), 'data_manifest_sha256':controller.digest(manifest),
            'reward_sha256':controller.digest(reward), 'previous_raw_sha256':controller.digest(old),
            'previous_provenance_sha256':controller.digest(provenance)}
        for key,value in replacements.items():
            text = text.replace(f'{key} = {json.dumps(protocol[key])}', f'{key} = {json.dumps(value)}')
        return write(controller.PROTOCOL, text.encode()), reward

    def test_preflight_opens_reward_only_and_hash_mismatch_prevents_worker(self):
        pins = {'rwsp/search_target.py':'s','rwsp/search_worker.py':'w'}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); protocol,reward=self.static_fixture(root)
            opened=[]; actual=controller.read_regular
            def observe(path, limit):
                opened.append(Path(path)); return actual(path,limit)
            with patch.object(controller,'ROOT',root), patch.object(controller,'frozen_sources',return_value=pins), \
                    patch.object(controller,'read_regular',side_effect=observe):
                controller.preflight(protocol)
                self.assertFalse(any(p.name in ('held_out.jsonl','final.jsonl') for p in opened))
                self.assertTrue(reward.exists())
                reward.write_text('changed')
                with patch.object(controller,'Resident') as worker:
                    result=controller.run(protocol,root/'bad-run',resident_factory=worker)
                    self.assertEqual(result['status'],'failed')
                    self.assertIn('reward changed',result['error'])
                    worker.assert_not_called()

    def test_source_change_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); (root/'source.py').write_text('changed')
            with patch.object(controller, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'source changed'):
                    controller.verify_sources({'source.py': '0'*64})

    def test_output_reuse_refused_before_preflight(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'run'; output.mkdir()
            with patch.object(controller, 'preflight') as preflight:
                with self.assertRaises(FileExistsError):
                    controller.run(Path('unused'), output)
                preflight.assert_not_called()

    def fake_preflight(self):
        return ({'runtime_python': '/existing/python', 'runtime_lock': 'lock', 'runtime_lock_sha256': 'a',
                 'local_assets_root': '/local', 'target_path': 'target', 'model_revision': 'fixed',
                 'conditions': list(MAPS)}, {}, [], {}, {}, {'tensors': [], 'checkpoint_sha256': 'x'}, 8*2**30)

    def test_parity_failure_stops_variants_and_preserves_partial(self):
        class Worker:
            closed = False
            def __init__(self, *a, **k): self.calls = []
            def call(self, job, **limits):
                self.calls.append(job)
                if job['action'] == 'init': return {'status':'ready','runtime':{}}, .01, .02
                return {'status':'ok','passed':False,'error':'mismatch','records':[]}, .01, .02
            def close(self): self.closed = True
        worker = Worker()
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'run'
            with patch.object(controller, 'preflight', return_value=self.fake_preflight()), patch.object(controller, 'verify_sources'), patch.object(controller, 'consume'):
                result = controller.run(Path('unused'), output, resident_factory=lambda *a, **k: worker)
            self.assertEqual(result['status'], 'failed')
            self.assertEqual([j.get('condition') for j in worker.calls], [None, 'original'])
            self.assertTrue(worker.closed)
            self.assertTrue((output/'original.json').exists())
            self.assertTrue((output/'report.json').exists())

    def test_consumption_blocks_new_output_same_protocol(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); protocol = root/'protocol'; protocol.write_text('fixed')
            controller.consume(protocol, root/'consumed', root/'first')
            with self.assertRaises(FileExistsError):
                controller.consume(protocol, root/'consumed', root/'second')

    def test_worker_failure_and_interrupt_cleanup(self):
        for error in [WorkerFailure('timeout', conservative_cpu=4., elapsed=.1), KeyboardInterrupt()]:
            class Worker:
                closed = False
                def call(self, *a, **k): raise error
                def close(self): self.closed = True
            worker = Worker()
            with tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary)/'run'
                with patch.object(controller, 'preflight', return_value=self.fake_preflight()), patch.object(controller, 'verify_sources'), patch.object(controller, 'consume'):
                    result = controller.run(Path('unused'), output, resident_factory=lambda *a, **k: worker)
                self.assertEqual(result['status'], 'failed'); self.assertTrue(worker.closed)
                self.assertTrue((output/'report.json').exists())
                if isinstance(error, KeyboardInterrupt): self.assertFalse(result['accounting_complete'])


if __name__ == '__main__':
    unittest.main()
