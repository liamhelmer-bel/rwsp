"""Synthetic-only diagnostic checks; no model, endpoint or dataset loading."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from rwsp import reward_diagnostic as controller
from rwsp.reward_diagnostic_worker import MAPS, ANCHORS, compare_reference, rendered_inputs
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
