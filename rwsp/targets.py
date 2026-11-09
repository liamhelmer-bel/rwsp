"""Strict data-only BF16 replacement ingress. No executable serialization is accepted."""
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import stat
from typing import Mapping

from rwsp.replay_patch import bit_digest


def canonical_json(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def require_hash(value: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('expected lowercase SHA256')
    return value


def tensor_sha256(tensor) -> str:
    import torch
    return bit_digest(tensor.detach().cpu().contiguous().view(torch.uint16).numpy())


def read_regular(path: Path, limit: int) -> bytes:
    """Bound reads and refuse links; callers provide trusted parent directories."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError('expected bounded regular file without hardlinks')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            data = stream.read(limit + 1)
        if len(data) > limit or len(data) != info.st_size:
            raise ValueError('file changed or exceeded budget')
        return data
    finally:
        os.close(fd)


def strict_json(data: bytes):
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('nonfinite JSON number')
        return number

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    try:
        return json.loads(data, object_pairs_hook=unique, parse_float=finite_float,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError('invalid JSON') from error


@dataclass(frozen=True)
class TensorSpec:
    name: str
    shape: tuple[int, ...]
    base_sha256: str
    dtype: str = 'bfloat16'

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or self.name == '__metadata__' or '/' in self.name or '\\' in self.name:
            raise ValueError('invalid tensor name')
        if not isinstance(self.shape, tuple) or not self.shape or any(type(n) is not int or n <= 0 for n in self.shape):
            raise ValueError('expected positive immutable shape')
        require_hash(self.base_sha256)
        if self.dtype != 'bfloat16':
            raise ValueError('only BF16 replacements supported')


@dataclass(frozen=True)
class TargetSpec:
    checkpoint_sha256: str
    tensors: tuple[TensorSpec, ...]
    max_patch_bytes: int = 16 * 1024 * 1024
    max_relative_frobenius: float = 1.0
    schema_version: int = 1

    def __post_init__(self):
        require_hash(self.checkpoint_sha256)
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('unsupported target version')
        if not isinstance(self.tensors, tuple) or not self.tensors or any(not isinstance(t, TensorSpec) for t in self.tensors):
            raise ValueError('expected immutable tensor specifications')
        if len({t.name for t in self.tensors}) != len(self.tensors):
            raise ValueError('duplicate target names')
        if type(self.max_patch_bytes) is not int or self.max_patch_bytes <= 0:
            raise ValueError('invalid byte budget')
        if isinstance(self.max_relative_frobenius, bool) or not math.isfinite(self.max_relative_frobenius) or self.max_relative_frobenius < 0:
            raise ValueError('invalid drift policy')

    @property
    def sha256(self) -> str:
        return hashlib.sha256(canonical_json(asdict(self))).hexdigest()


@dataclass(frozen=True)
class TensorChange:
    name: str
    changed_entries: int
    total_entries: int
    relative_frobenius: float
    base_sha256: str
    replacement_sha256: str


@dataclass(frozen=True)
class ValidatedPatch:
    """Immutable validated bytes; each tensors() call returns independent mutable tensors."""
    payload: bytes
    payload_sha256: str
    checkpoint_sha256: str
    target_sha256: str
    changes: tuple[TensorChange, ...]

    def __post_init__(self):
        if not isinstance(self.payload, bytes) or not isinstance(self.changes, tuple) or not self.changes:
            raise ValueError('validated artifact must contain immutable bytes and metrics')
        for digest in (self.payload_sha256, self.checkpoint_sha256, self.target_sha256):
            require_hash(digest)
        if any(not isinstance(change, TensorChange) for change in self.changes):
            raise ValueError('invalid immutable metrics')
        if hashlib.sha256(self.payload).hexdigest() != self.payload_sha256:
            raise ValueError('validated artifact bytes mismatch')

    def tensors(self) -> dict:
        from safetensors.torch import load
        return load(self.payload)

    @property
    def changed_entries(self) -> int:
        return sum(c.changed_entries for c in self.changes)

    @property
    def changed_tensors(self) -> int:
        return sum(c.changed_entries > 0 for c in self.changes)

    @property
    def envelope(self) -> bytes:
        return canonical_json({'schema_version': 1, 'base_checkpoint_sha256': self.checkpoint_sha256,
                               'payload_sha256': self.payload_sha256})


def verified_base(target: TargetSpec, base_tensors: Mapping) -> dict:
    import torch
    result = {}
    for spec in target.tensors:
        tensor = base_tensors.get(spec.name)
        if not isinstance(tensor, torch.Tensor) or tensor.dtype != torch.bfloat16 or tuple(tensor.shape) != spec.shape:
            raise ValueError('trusted base shape/dtype mismatch')
        if not torch.isfinite(tensor).all().item() or tensor_sha256(tensor) != spec.base_sha256:
            raise ValueError('trusted base bits mismatch or nonfinite')
        result[spec.name] = tensor.detach().cpu().clone()
    return result


def _check_header(payload: bytes, target: TargetSpec) -> None:
    if len(payload) < 8:
        raise ValueError('truncated safetensors')
    size = int.from_bytes(payload[:8], 'little')
    if size > 65536 or size > len(payload) - 8:
        raise ValueError('invalid safetensors header budget')
    header = strict_json(payload[8:8 + size])
    specs = {s.name: s for s in target.tensors}
    if not isinstance(header, dict) or not header or not set(header) <= set(specs):
        raise ValueError('unknown or empty tensor set')
    for name, entry in header.items():
        spec = specs[name]
        if not isinstance(entry, dict) or set(entry) != {'dtype', 'shape', 'data_offsets'}:
            raise ValueError('invalid tensor header fields')
        if entry['dtype'] != 'BF16' or entry['shape'] != list(spec.shape) or any(type(n) is not int for n in entry['shape']):
            raise ValueError('replacement shape/dtype mismatch')
        offsets = entry['data_offsets']
        if not isinstance(offsets, list) or len(offsets) != 2 or any(type(n) is not int for n in offsets):
            raise ValueError('invalid tensor offsets')
        start, end = offsets
        if start < 0 or end < start or end > len(payload) - 8 - size or end - start != math.prod(spec.shape) * 2:
            raise ValueError('invalid tensor byte range')


def validate_patch_bytes(envelope: bytes, payload: bytes, target: TargetSpec, base_tensors: Mapping) -> ValidatedPatch:
    import torch
    from safetensors.torch import load
    if not isinstance(envelope, bytes) or not isinstance(payload, bytes):
        raise ValueError('artifact inputs must be immutable bytes')
    if len(envelope) > 65536 or len(payload) > target.max_patch_bytes:
        raise ValueError('artifact byte budget exceeded')
    metadata = strict_json(envelope)
    expected = {'schema_version': 1, 'base_checkpoint_sha256': target.checkpoint_sha256,
                'payload_sha256': hashlib.sha256(payload).hexdigest()}
    if not isinstance(metadata, dict) or metadata != expected or type(metadata.get('schema_version')) is not int:
        raise ValueError('artifact envelope/hash/base mismatch')
    _check_header(payload, target)
    base = verified_base(target, base_tensors)
    try:
        replacements = load(payload)
    except Exception as error:
        raise ValueError('invalid safetensors payload') from error
    changes = []
    for name, replacement in sorted(replacements.items()):
        if not torch.isfinite(replacement).all().item():
            raise ValueError('nonfinite replacement')
        original = base[name]
        count = int((original.view(torch.uint16).to(torch.int32) != replacement.view(torch.uint16).to(torch.int32)).sum().item())
        delta = (replacement.double() - original.double()).norm().item()
        denominator = original.double().norm().item()
        drift = delta / denominator if denominator else (math.inf if delta else 0.0)
        if drift > target.max_relative_frobenius:
            raise ValueError('replacement exceeds relative Frobenius policy')
        changes.append(TensorChange(name, count, original.numel(), drift, tensor_sha256(original), tensor_sha256(replacement)))
    if not any(change.changed_entries for change in changes):
        raise ValueError('no-op replacement refused')
    return ValidatedPatch(payload, expected['payload_sha256'], target.checkpoint_sha256, target.sha256, tuple(changes))


def validate_patch(metadata_path: Path, payload_path: Path, target: TargetSpec, base_tensors: Mapping) -> ValidatedPatch:
    return validate_patch_bytes(read_regular(Path(metadata_path), 65536),
                                read_regular(Path(payload_path), target.max_patch_bytes), target, base_tensors)
