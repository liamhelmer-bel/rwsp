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

from rwsp.registry import Registry
from rwsp.targets import TargetSpec, TensorSpec, canonical_json, tensor_sha256, validate_patch_bytes


@unittest.skipIf(torch is None, 'install replay extra')
class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.registry = Registry(self.root / 'registry')
        self.base = {'a': torch.tensor([1., 2.], dtype=torch.bfloat16),
                     'b': torch.tensor([3.], dtype=torch.bfloat16)}
        self.target = TargetSpec('a' * 64, tuple(TensorSpec(n, tuple(t.shape), tensor_sha256(t)) for n, t in self.base.items()))

    def patch(self, name, values):
        payload = save({name: torch.tensor(values, dtype=torch.bfloat16)})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'a' * 64,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        return validate_patch_bytes(envelope, payload, self.target, self.base)

    def test_content_addressed_history_and_snapshot_rollback(self):
        first = self.registry.store(self.patch('a', [1.5, 2.]))
        second_patch = self.patch('b', [3.5])
        second = self.registry.store(second_patch, parent=first)
        self.assertEqual(second, self.registry.store(second_patch, parent=first))
        self.assertEqual(self.registry.lineage(second), (second, first))
        restored = self.registry.rollback(second, self.target, self.base)
        self.assertEqual(float(restored['a'][0]), 1.)  # snapshot, not additive history
        self.assertEqual(float(restored['b'][0]), 3.5)
        self.assertEqual(float(self.registry.rollback(first, self.target, self.base)['a'][0]), 1.5)
        base = self.registry.rollback(None, self.target, self.base)
        base['a'][0] = 99
        self.assertEqual(float(self.base['a'][0]), 1.)

    def test_tamper_fails_load_and_dedup(self):
        patch = self.patch('a', [1.5, 2.])
        object_id = self.registry.store(patch)
        payload = self.registry.objects / object_id / 'payload.safetensors'
        payload.chmod(0o644)
        payload.write_bytes(b'broken')
        with self.assertRaises(ValueError):
            self.registry.load(object_id, self.target, self.base)
        with self.assertRaises(ValueError):
            self.registry.store(patch)

    def test_path_and_link_attacks(self):
        with self.assertRaises(ValueError):
            self.registry.lineage('../escape')
        alias = self.root / 'alias'
        alias.symlink_to(self.registry.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            Registry(alias)
        object_id = self.registry.store(self.patch('a', [1.5, 2.]))
        envelope = self.registry.objects / object_id / 'envelope.json'
        envelope.parent.chmod(0o755)
        content = envelope.read_bytes()
        envelope.unlink()
        outside = self.root / 'outside'
        outside.write_bytes(content)
        envelope.symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            self.registry.load(object_id, self.target, self.base)

    def test_manifest_and_base_tamper(self):
        object_id = self.registry.store(self.patch('a', [1.5, 2.]))
        changed = {n: t.clone() for n, t in self.base.items()}
        changed['b'][0] = 4
        with self.assertRaises(ValueError):
            self.registry.rollback(object_id, self.target, changed)
        manifest = self.registry.objects / object_id / 'manifest.json'
        manifest.chmod(0o644)
        manifest.write_bytes(manifest.read_bytes() + b' ')
        with self.assertRaises(ValueError):
            self.registry.lineage(object_id)

    def test_hash_correct_lineage_rejects_mismatched_parent_identity(self):
        parent = self.registry.store(self.patch('a', [1.5, 2.]))
        child = self.registry.store(self.patch('b', [3.5]), parent=parent)
        original = json.loads((self.registry.objects / parent / 'manifest.json').read_bytes())
        child_manifest = json.loads((self.registry.objects / child / 'manifest.json').read_bytes())
        for field in ('target_sha256', 'checkpoint_sha256'):
            with self.subTest(field=field):
                # Forge entirely hash-correct nodes, rather than triggering the simpler
                # manifest byte-hash check. Identity must be checked on traversal itself.
                wrong_parent = {**original, field: 'b' * 64}
                raw_parent = canonical_json(wrong_parent)
                parent_id = hashlib.sha256(raw_parent).hexdigest()
                parent_dir = self.registry.objects / parent_id
                parent_dir.mkdir()
                (parent_dir / 'manifest.json').write_bytes(raw_parent)
                raw_child = canonical_json({**child_manifest, 'parent': parent_id})
                child_id = hashlib.sha256(raw_child).hexdigest()
                child_dir = self.registry.objects / child_id
                child_dir.mkdir()
                (child_dir / 'manifest.json').write_bytes(raw_child)
                with self.assertRaisesRegex(ValueError, 'lineage target/checkpoint mismatch'):
                    self.registry.lineage(child_id)
