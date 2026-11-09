"""Meaningful metric direction/masking and fresh-process checks; no target model."""
import hashlib
import os
import unittest
from unittest.mock import patch as mock_patch

try:
    import torch
    from safetensors.torch import save
except ImportError:
    torch = None

from rwsp.verifier import mean_token_kl, verify_synthetic
from rwsp.targets import TargetSpec, TensorSpec, tensor_sha256, canonical_json, validate_patch_bytes


@unittest.skipIf(torch is None, 'replay extra required')
class VerifierTests(unittest.TestCase):
    def test_direction_mask_denominator_and_chunks(self):
        base = torch.tensor([[[0., 0.], [1., 0.], [100., -100.]]])
        candidate = torch.tensor([[[1., 0.], [1., 0.], [-100., 100.]]])
        mask = torch.tensor([[True, True, False]])
        expected = .5 * ((torch.tensor([.5, .5]).double() *
                         (torch.tensor([.5, .5]).double().log() - candidate[0, 0].double().log_softmax(-1))).sum().item())
        forward = mean_token_kl(base, candidate, mask, 1)
        self.assertAlmostEqual(forward, expected, places=12)
        self.assertAlmostEqual(forward, mean_token_kl(base, candidate, mask, 99), places=12)
        self.assertNotAlmostEqual(forward, mean_token_kl(candidate, base, mask))
        self.assertEqual(mean_token_kl(base, base, mask), 0)
        repeated = base.repeat(2, 3, 1)
        self.assertAlmostEqual(forward, mean_token_kl(repeated, candidate.repeat(2, 3, 1), mask.repeat(2, 3)), places=12)

    def test_invalid_anchor_logits_and_mask(self):
        value = torch.zeros(2, 3)
        for candidate, mask in [(value, torch.zeros(2, dtype=torch.bool)),
                                (value, torch.ones(2)),
                                (torch.full_like(value, float('nan')), torch.ones(2, dtype=torch.bool)),
                                (torch.zeros(2, 4), torch.ones(2, dtype=torch.bool))]:
            with self.assertRaises(ValueError):
                mean_token_kl(value, candidate, mask)

    def test_fresh_worker_revalidates_and_computes_own_logits(self):
        base = {'linear.weight': torch.tensor([[1., 0.], [0., 1.]], dtype=torch.bfloat16)}
        target = TargetSpec('a' * 64, (TensorSpec('linear.weight', (2, 2), tensor_sha256(base['linear.weight'])),))
        payload = save({'linear.weight': torch.tensor([[1., 0.], [0., 1.5]], dtype=torch.bfloat16)})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'a' * 64,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        patch = validate_patch_bytes(envelope, payload, target, base)
        inputs = torch.tensor([[[1., 0.], [0., 1.], [3., 4.]]])
        mask = torch.tensor([[True, True, False]])
        result = verify_synthetic(target, patch, base, inputs, mask, 'linear.weight')
        self.assertEqual(result['status'], 'ok', result)
        self.assertNotEqual(result['worker_pid'], os.getpid())
        self.assertEqual(result['changed_entries'], 1)
        self.assertEqual(result['changed_tensors'], 1)
        self.assertEqual(result['unmasked_positions'], 2)
        expected = mean_token_kl(inputs.double() @ base['linear.weight'].double().T,
                                 inputs.double() @ patch.tensors()['linear.weight'].double().T, mask)
        self.assertAlmostEqual(result['mean_token_kl_base_candidate'], expected, places=12)
        with mock_patch('rwsp.operational.bounded_worker', return_value={'status': 'ok', 'payload_sha256': 'forged'}):
            forged = verify_synthetic(target, patch, base, inputs, mask, 'linear.weight')
        self.assertEqual(forged['status'], 'error')
        self.assertIn('identity', forged['error'])
