"""Small synthetic contracts, never checkpoints or inference."""
import dataclasses
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

try:
    import torch
    from safetensors.torch import save
except ImportError:
    torch = None

from rwsp.targets import (TargetSpec, TensorSpec, canonical_json, tensor_sha256,
                          strict_json, validate_patch, validate_patch_bytes)


@unittest.skipIf(torch is None, 'install replay extra')
class TargetsTests(unittest.TestCase):
    def setUp(self):
        self.base = {'layer.weight': torch.tensor([1., 2., 3.], dtype=torch.bfloat16)}
        self.target = TargetSpec('a' * 64, (TensorSpec('layer.weight', (3,), tensor_sha256(self.base['layer.weight'])),))

    def artifact(self, tensor=None, name='layer.weight'):
        if tensor is None:
            tensor = torch.tensor([1., 2.5, 3.], dtype=torch.bfloat16)
        payload = save({name: tensor})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'a' * 64,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        return envelope, payload

    def validate(self, tensor=None, name='layer.weight', target=None):
        return validate_patch_bytes(*self.artifact(tensor, name), target or self.target, self.base)

    def test_exact_metrics_and_immutable_bytes(self):
        patch = self.validate()
        self.assertEqual(patch.changed_entries, 1)
        self.assertEqual(patch.changed_tensors, 1)
        self.assertAlmostEqual(patch.changes[0].relative_frobenius, .5 / (14 ** .5))
        decoded = patch.tensors()
        decoded['layer.weight'][0] = 99
        self.assertEqual(float(patch.tensors()['layer.weight'][0]), 1.)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            patch.payload = b'bad'

    def test_reject_shape_dtype_name_nonfinite_noop_destructive(self):
        cases = [(torch.ones(4, dtype=torch.bfloat16), 'layer.weight'),
                 (torch.ones(3), 'layer.weight'),
                 (torch.ones(3, dtype=torch.bfloat16), 'other'),
                 (torch.tensor([1., float('nan'), 3.], dtype=torch.bfloat16), 'layer.weight'),
                 (self.base['layer.weight'], 'layer.weight'),
                 (torch.full((3,), 100., dtype=torch.bfloat16), 'layer.weight')]
        for tensor, name in cases:
            with self.subTest(name=name, tensor=tensor), self.assertRaises(ValueError):
                self.validate(tensor, name)

    def test_bit_change_negative_zero(self):
        base = {'z': torch.tensor([0., 1.], dtype=torch.bfloat16)}
        target = TargetSpec('a' * 64, (TensorSpec('z', (2,), tensor_sha256(base['z'])),))
        payload = save({'z': torch.tensor([-0., 1.], dtype=torch.bfloat16)})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'a' * 64,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        patch = validate_patch_bytes(envelope, payload, target, base)
        self.assertEqual(patch.changed_entries, 1)
        self.assertEqual(patch.changes[0].relative_frobenius, 0)

    def test_envelope_base_hash_budget_and_duplicate_fields(self):
        envelope, payload = self.artifact()
        for bad in (b'[]', envelope.replace(b'aaaaaaaa', b'bbbbbbbb'),
                    b'{"schema_version":1,"schema_version":1}',
                    envelope.replace(b'"schema_version":1', b'"schema_version":true')):
            with self.subTest(envelope=bad), self.assertRaises(ValueError):
                validate_patch_bytes(bad, payload, self.target, self.base)
        with self.assertRaises(ValueError):
            validate_patch_bytes(envelope, payload + b'x', self.target, self.base)
        with self.assertRaises(ValueError):
            validate_patch_bytes(envelope, payload, dataclasses.replace(self.target, max_patch_bytes=8), self.base)
        altered = {'layer.weight': self.base['layer.weight'].clone()}
        altered['layer.weight'][0] = 2
        with self.assertRaises(ValueError):
            validate_patch_bytes(envelope, payload, self.target, altered)

    def test_malicious_header_and_link_input(self):
        for header in ({'layer.weight': {'dtype': 'BF16', 'shape': [3], 'data_offsets': [0, 999999999]}},
                       {'layer.weight': {'dtype': 'BF16', 'shape': [True, 3], 'data_offsets': [0, 6]}}):
            encoded = canonical_json(header)
            payload = len(encoded).to_bytes(8, 'little') + encoded + b'\0' * 6
            envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'a' * 64,
                                       'payload_sha256': hashlib.sha256(payload).hexdigest()})
            with self.assertRaises(ValueError):
                validate_patch_bytes(envelope, payload, self.target, self.base)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            envelope, payload = self.artifact()
            (root / 'meta').write_bytes(envelope)
            (root / 'data').write_bytes(payload)
            (root / 'link').symlink_to(root / 'data')
            with self.assertRaises((ValueError, OSError)):
                validate_patch(root / 'meta', root / 'link', self.target, self.base)

    def test_spec_strict(self):
        for kwargs in ({'checkpoint_sha256': 'x'}, {'schema_version': True},
                       {'max_patch_bytes': True}, {'max_relative_frobenius': float('nan')},
                       {'tensors': self.target.tensors * 2}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                dataclasses.replace(self.target, **kwargs)


class StrictJsonTests(unittest.TestCase):
    def test_exponent_overflow_rejected_at_any_depth(self):
        for payload in (b'1e400', b'-1e400', b'{"nested": [1e400]}'):
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, 'nonfinite'):
                strict_json(payload)
        self.assertEqual(strict_json(b'{"finite": 1e300}'), {'finite': 1e300})

    def test_excessive_nesting_normalized_to_value_error(self):
        with self.assertRaisesRegex(ValueError, 'invalid JSON'):
            strict_json(b'[' * 10000 + b'0' + b']' * 10000)
