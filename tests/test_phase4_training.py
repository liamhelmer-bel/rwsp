import copy
from dataclasses import asdict
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import torch
from safetensors.torch import save
from rwsp.surgeon_training import TinyPolicy, initialize, group_advantages, grpo_loss, parameter_hashes, sft_loss, VerifierRewardBridge
from rwsp.training_smoke import fixture_bytes, prepare, load_reward, digest
from rwsp.targets import canonical_json
from rwsp.trajectories import validate_trajectory, load_trajectories, write_trajectories


class PolicyTests(unittest.TestCase):
    def test_alternate_initialization_real_gradient_and_restore(self):
        model = initialize(TinyPolicy(), offset=7)
        self.assertEqual(sum(p.numel() for p in model.parameters()), 523)
        contexts = torch.tensor([[6, 2, 1], [7, 4, 3]])
        loss = sft_loss(model(contexts), torch.tensor([1, 2]))
        loss.backward()
        self.assertGreater(sum(float(p.grad.square().sum()) for p in model.parameters()), 0)
        self.assertTrue(all(torch.isfinite(p.grad).all() for p in model.parameters()))
        restored = copy.deepcopy(model)
        self.assertEqual(parameter_hashes(restored), parameter_hashes(model))
        with torch.no_grad():
            model.head.weight.zero_()
            model.head.bias.zero_()
        self.assertEqual(model.greedy(contexts).tolist(), [0, 0])

    def test_clipped_masked_objective_and_reference_detachment(self):
        logits = torch.tensor([[[2., 0., -1.], [0., 3., -1.], [9., -8., 0.]]], requires_grad=True)
        reference = torch.zeros_like(logits, requires_grad=True)
        actions = torch.tensor([[0, 1, 2]])
        old = torch.tensor([[-2., -2., 8.]], requires_grad=True)
        advantages = torch.tensor([[1., -1., 999.]], requires_grad=True)
        mask = torch.tensor([[True, True, False]])
        loss, kl = grpo_loss(logits, actions, old, reference, advantages, mask)
        self.assertGreater(kl.item(), 0)
        logp = logits.log_softmax(-1)
        ratio = (logp.gather(-1, actions[..., None]).squeeze(-1) - old.detach()).exp()
        expected = (-torch.minimum(ratio * advantages.detach(), ratio.clamp(.8, 1.2) * advantages.detach()) + .01 * (logp.exp() * (logp + torch.log(torch.tensor(3.)))).sum(-1))[mask].mean()
        self.assertTrue(torch.allclose(loss, expected))
        loss.backward()
        self.assertIsNone(old.grad)
        self.assertIsNone(reference.grad)
        self.assertIsNone(advantages.grad)
        self.assertTrue(torch.equal(logits.grad[0, 2], torch.zeros(3)))
        self.assertGreater(logits.grad.abs().sum(), 0)

    def test_zero_variance_stops(self):
        with self.assertRaisesRegex(ValueError, 'zero variance'):
            group_advantages(torch.ones(2, 3))
        advantage = group_advantages(torch.tensor([[1., 2., 4.], [4., 5., 9.]]))
        self.assertTrue(torch.allclose(advantage.mean(1), torch.zeros(2), atol=1e-6))


class BridgeTests(unittest.TestCase):
    def fake_verifier(self, target, patch, base, inputs, mask, name):
        return {'status': 'ok', 'kind': 'synthetic_linear_anchors', 'payload_sha256': patch.payload_sha256,
                'target_sha256': target.sha256, 'anchor_sha256': digest(save({'inputs': inputs, 'mask': mask})),
                'base_payload_sha256': digest(save(base)), 'unmasked_positions': 2, 'mean_token_kl_base_candidate': .125,
                'changed_tensors': patch.changed_tensors, 'changed_entries': patch.changed_entries, 'changes': [asdict(change) for change in patch.changes]}

    def test_all_status_identity_and_metric_failures(self):
        for field, value in [('status', 'error'), ('kind', 'wrong'), ('payload_sha256', 'f'*64),
                             ('target_sha256', 'f'*64), ('anchor_sha256', 'f'*64), ('base_payload_sha256', 'f'*64),
                             ('unmasked_positions', 1), ('mean_token_kl_base_candidate', -1), ('mean_token_kl_base_candidate', float('nan'))]:
            def verifier(*args):
                result = self.fake_verifier(*args)
                result[field] = value
                return result
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                VerifierRewardBridge(verifier).evaluate(2, 2.5)
        bridge = VerifierRewardBridge(self.fake_verifier)
        reward, artifact, _ = bridge.evaluate(1, 3.)
        self.assertEqual(reward, -.125)
        self.assertEqual(artifact.changed_entries, 1)
        for action in [True, 3, '0']:
            with self.assertRaises(ValueError):
                bridge.evaluate(action, 1.)


class PreparationTests(unittest.TestCase):
    def test_prepare_refuses_existing_mismatch_and_runtime_reads_reward_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'docs/phase4').mkdir(parents=True)
            manifest = {'splits': {}}
            for split, indices in [('reward', range(4)), ('held_out', range(4, 6)), ('final', range(6, 8))]:
                payload = fixture_bytes(split, indices)
                manifest['splits'][split] = {'path': f'data/{split}.jsonl', 'sha256': digest(payload), 'size_bytes': len(payload)}
            (root / 'docs/phase4/synthetic-data-manifest.json').write_bytes(canonical_json(manifest))
            prepare(root)
            (root / 'data/final.jsonl').unlink()
            (root / 'data/held_out.jsonl').unlink()
            self.assertEqual(len(load_reward(root)), 4)
            (root / 'data/reward.jsonl').write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'refusing overwrite'):
                prepare(root)


class TrajectoryTests(unittest.TestCase):
    def row(self):
        return {'schema_version': 1, 'id': 'alternate-1', 'split': 'reward', 'context_tokens': [5, 6], 'action': 1,
                'old_log_probability': -0.6931471805599453, 'old_probability': .5, 'reward': -.2,
                'provenance': dict.fromkeys(['code', 'protocol', 'model', 'data', 'target'], 'a'*64),
                'verifier': {'source_sha256': 'b'*64, 'evidence_sha256': 'c'*64}, 'artifact': 'd'*64}

    def test_strict_roundtrip_and_non_authoritative_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rows.jsonl'
            write_trajectories(path, [self.row()])
            self.assertEqual(load_trajectories(path), [self.row()])
        for field, value in [('split', 'final'), ('action', True), ('reward', float('nan')), ('old_probability', .25), ('schema_version', True)]:
            row = self.row()
            row[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_trajectory(row)
        row = self.row()
        row['command'] = 'anything'
        with self.assertRaises(ValueError):
            validate_trajectory(row)


class LifecycleTests(unittest.TestCase):
    def test_separate_session_descendant_is_killed_and_reaped(self):
        import ctypes
        import os
        import subprocess
        import sys
        import time
        from rwsp.training_smoke import _remember_descendants, _cleanup_training_tree
        self.assertEqual(ctypes.CDLL(None).prctl(36, 1, 0, 0, 0), 0)
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'pid'
            code = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],start_new_session=True);open(sys.argv[1],'w').write(str(p.pid));time.sleep(30)"
            process = subprocess.Popen([sys.executable, '-c', code, str(marker)], start_new_session=True)
            known = {}
            try:
                deadline = time.monotonic() + 3
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                child = int(marker.read_text())
                _remember_descendants(process, known)
                self.assertIn(child, known)
                self.assertNotEqual(os.getpgid(process.pid), os.getpgid(child))
                self.assertEqual(_cleanup_training_tree(process, known), [])
                self.assertFalse(Path(f'/proc/{child}').exists())
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()

    def test_offline_source_manifest_refuses_byte_drift(self):
        from rwsp.training_smoke import source_identity, PROTOCOL
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [str(PROTOCOL), 'docs/phase4/model-init-manifest.json', 'docs/phase4/synthetic-data-manifest.json',
                     'environments/phase3-cpu/uv.lock', 'rwsp/training_smoke.py']
            pins = {}
            for name in paths:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'alternate synthetic bundle bytes')
                pins[name] = digest(path.read_bytes())
            manifest = {'schema_version': 1, 'commit': 'a'*40, 'files': pins, 'tracked_sha256': digest(canonical_json(pins))}
            manifest_path = root / 'sourcebundle.json'
            manifest_path.write_bytes(canonical_json(manifest))
            self.assertEqual(source_identity(root, manifest_path)['commit'], 'a'*40)
            (root / paths[0]).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'file mismatch'):
                source_identity(root, manifest_path)
