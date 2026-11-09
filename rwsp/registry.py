"""Trusted-owner content addressed snapshots; parent links record history, never deltas.

Each artifact describes replacements relative to its original base. Rollback selects
one snapshot over that base, not an accumulation of replacements along its ancestry.
The registry directory must never be writable by the surgeon/sandbox user.
"""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from rwsp.targets import (TargetSpec, ValidatedPatch, canonical_json, read_regular,
                          require_hash, strict_json, tensor_sha256,
                          validate_patch_bytes, verified_base)


class Registry:
    def __init__(self, root: Path):
        root = Path(root).absolute()
        # Refuse symlinks in the complete registry path, including existing ancestors.
        if any(part.is_symlink() for part in (root, *root.parents)):
            raise ValueError('registry path contains a symlink')
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not root.is_dir() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o022:
            raise ValueError('registry must be owned by current trusted user and not publicly writable')
        self.root = root
        self.objects = root / 'objects'
        if self.objects.is_symlink():
            raise ValueError('symlink objects directory')
        self.objects.mkdir(exist_ok=True, mode=0o700)
        if not self.objects.is_dir() or self.objects.stat().st_uid != os.getuid() or self.objects.stat().st_mode & 0o022:
            raise ValueError('untrusted objects directory')

    def _directory(self, object_id: str) -> Path:
        require_hash(object_id)
        directory = self.objects / object_id
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError('missing or symlink registry object')
        return directory

    def _manifest(self, object_id: str) -> dict:
        raw = read_regular(self._directory(object_id) / 'manifest.json', 65536)
        if hashlib.sha256(raw).hexdigest() != object_id:
            raise ValueError('registry manifest hash mismatch')
        manifest = strict_json(raw)
        fields = {'schema_version', 'parent', 'payload_sha256', 'target_sha256', 'checkpoint_sha256'}
        if not isinstance(manifest, dict) or set(manifest) != fields or type(manifest['schema_version']) is not int or manifest['schema_version'] != 1:
            raise ValueError('invalid registry manifest')
        for name in ('payload_sha256', 'target_sha256', 'checkpoint_sha256'):
            require_hash(manifest[name])
        if manifest['parent'] is not None:
            require_hash(manifest['parent'])
        if canonical_json(manifest) != raw:
            raise ValueError('noncanonical registry manifest')
        return manifest

    def store(self, patch: ValidatedPatch, parent: str | None = None) -> str:
        """Publish immutable validated bytes atomically without overwriting objects."""
        if hashlib.sha256(patch.payload).hexdigest() != patch.payload_sha256:
            raise ValueError('patch bytes hash mismatch')
        if parent is not None:
            previous = self._manifest(parent)
            if previous['target_sha256'] != patch.target_sha256 or previous['checkpoint_sha256'] != patch.checkpoint_sha256:
                raise ValueError('parent target mismatch')
        manifest = canonical_json({'schema_version': 1, 'parent': parent,
                                   'payload_sha256': patch.payload_sha256,
                                   'target_sha256': patch.target_sha256,
                                   'checkpoint_sha256': patch.checkpoint_sha256})
        object_id = hashlib.sha256(manifest).hexdigest()
        contents = {'manifest.json': manifest, 'envelope.json': patch.envelope, 'payload.safetensors': patch.payload}
        destination = self.objects / object_id
        if destination.exists() or destination.is_symlink():
            self._check_existing(object_id, contents)
            return object_id
        temporary = Path(tempfile.mkdtemp(prefix='.pending-', dir=self.objects))
        try:
            for name, data in contents.items():
                with (temporary / name).open('xb') as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                (temporary / name).chmod(0o444)
            temporary.chmod(0o555)
            try:
                os.rename(temporary, destination)
            except OSError:
                if not destination.exists():
                    raise
                self._check_existing(object_id, contents)
            directory_fd = os.open(self.objects, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if temporary.exists():
                temporary.chmod(0o700)
                shutil.rmtree(temporary)
        return object_id

    def _check_existing(self, object_id: str, contents: dict) -> None:
        directory = self._directory(object_id)
        self._manifest(object_id)
        for name, data in contents.items():
            if read_regular(directory / name, len(data)) != data:
                raise ValueError('existing object bytes differ')

    def load(self, object_id: str, target: TargetSpec, base_tensors) -> ValidatedPatch:
        manifest = self._manifest(object_id)
        if manifest['target_sha256'] != target.sha256 or manifest['checkpoint_sha256'] != target.checkpoint_sha256:
            raise ValueError('registry target mismatch')
        directory = self._directory(object_id)
        patch = validate_patch_bytes(read_regular(directory / 'envelope.json', 65536),
                                     read_regular(directory / 'payload.safetensors', target.max_patch_bytes), target, base_tensors)
        if patch.payload_sha256 != manifest['payload_sha256']:
            raise ValueError('registry payload hash mismatch')
        return patch

    def lineage(self, object_id: str) -> tuple[str, ...]:
        """Return selected snapshot first, followed by its ancestors."""
        history = []
        expected_identity = None
        while object_id is not None:
            if object_id in history or len(history) >= 10000:
                raise ValueError('cyclic or excessive registry history')
            manifest = self._manifest(object_id)
            identity = (manifest['target_sha256'], manifest['checkpoint_sha256'])
            if expected_identity is not None and identity != expected_identity:
                raise ValueError('registry lineage target/checkpoint mismatch')
            expected_identity = identity
            history.append(object_id)
            object_id = manifest['parent']
        return tuple(history)

    def rollback(self, object_id: str | None, target: TargetSpec, base_tensors) -> dict:
        """Restore independent base/selected snapshot and verify every output bit hash."""
        restored = verified_base(target, base_tensors)
        expected = {spec.name: spec.base_sha256 for spec in target.tensors}
        if object_id is not None:
            patch = self.load(object_id, target, base_tensors)
            restored.update(patch.tensors())
            expected.update({change.name: change.replacement_sha256 for change in patch.changes})
        if any(tensor_sha256(restored[name]) != digest for name, digest in expected.items()):
            raise ValueError('rollback bit verification failed')
        return restored
