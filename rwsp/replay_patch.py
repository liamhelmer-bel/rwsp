"""Inspected sparse BF16 reconstruction; accepts tensor data only, never Python/pickle."""
import hashlib
import json
from pathlib import Path
import zipfile

MAX_PATCH_BYTES = 16 * 1024 * 1024
P50C_NAMES = (
    "model.language_model.layers.15.mlp.down_proj.weight",
    "model.language_model.layers.19.mlp.down_proj.weight",
)
SAFETENSORS_NAME = 'model.safetensors-00001-of-00001.safetensors'


def bit_digest(bits) -> str:
    return hashlib.sha256(bits.tobytes(order="C")).hexdigest()


def verify_model_tensors(model, manifest_path: Path, arm: str) -> dict:
    """Check actual loaded parameters, including after sparse copy into the model."""
    import torch
    hashes={}
    for spec in json.loads(manifest_path.read_text())['tensors']:
        tensor=model.get_parameter(spec['name']).detach()
        if tensor.dtype!=torch.bfloat16 or list(tensor.shape)!=spec['shape']:
            raise ValueError('live model tensor shape/dtype mismatch')
        actual=bit_digest(tensor.contiguous().view(torch.uint16).numpy())
        if actual!=spec['edited_sha256' if arm=='patch' else 'base_sha256']:
            raise ValueError('live model tensor bit hash mismatch')
        hashes[spec['name']]=actual
    return hashes


def reconstruct_tensor(base, indices, values, spec: dict):
    """Replace sparse uint16 BF16 entries and verify original AND rebuilt byte hashes."""
    import numpy as np
    if (base.dtype != np.dtype('uint16') or list(base.shape) != spec['shape']
            or spec.get('dtype') != 'bfloat16' or spec.get('form') != 'sparse'):
        raise ValueError('expected sparse BF16 tensor with declared shape')
    if bit_digest(base) != spec['base_sha256']:
        raise ValueError('base tensor hash mismatch')
    if (indices.ndim != 1 or values.ndim != 1 or indices.shape != values.shape
            or indices.dtype.kind not in 'iu' or values.dtype != np.dtype('uint16')):
        raise ValueError('invalid sparse index/value arrays')
    if not 0 < indices.size <= base.size or np.any(indices >= base.size) or np.any(indices < 0):
        raise ValueError('sparse indices out of bounds or empty')
    if np.unique(indices).size != indices.size:
        raise ValueError('duplicate sparse indices')
    edited = base.copy().reshape(-1)
    edited[indices] = values
    edited = edited.reshape(base.shape)
    if np.any((edited & 0x7f80) == 0x7f80):
        raise ValueError('nonfinite BF16 values refused')
    if int(np.count_nonzero(edited != base)) != spec['changed_entries']:
        raise ValueError('changed-entry count mismatch')
    if bit_digest(edited) != spec['edited_sha256']:
        raise ValueError('edited tensor hash mismatch')
    return edited


def reconstruct_patch(base_path: Path, patch_path: Path, manifest_path: Path) -> dict:
    """Read only the two pinned patch tensors from safetensors; no checkpoint pickle."""
    import numpy as np
    import torch
    from safetensors import safe_open
    manifest = json.loads(manifest_path.read_text())
    specs = manifest['tensors']
    if tuple(spec['name'] for spec in specs) != P50C_NAMES:
        raise ValueError('unexpected p50c tensor names/order')
    if any(spec['shape'] != [1024, 3584] for spec in specs):
        raise ValueError('unexpected p50c shape')
    with zipfile.ZipFile(patch_path) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > MAX_PATCH_BYTES:
            raise ValueError('decompressed patch exceeds size cap')
    result = {}
    with np.load(patch_path, allow_pickle=False) as patch, safe_open(base_path, framework='pt', device='cpu') as base:
        if set(patch.files) != {'t0_idx','t0_val','t1_idx','t1_val'}:
            raise ValueError('unexpected patch arrays')
        for i, spec in enumerate(specs):
            tensor = base.get_tensor(spec['name'])
            if tensor.dtype != torch.bfloat16:
                raise ValueError('base dtype is not BF16')
            bits = tensor.view(torch.uint16).numpy()
            rebuilt = reconstruct_tensor(bits, patch[f't{i}_idx'], patch[f't{i}_val'], spec)
            result[spec['name']] = torch.from_numpy(rebuilt).view(torch.bfloat16)
    if sum(spec['changed_entries'] for spec in specs) != manifest['changed_entries_total']:
        raise ValueError('manifest total mismatch')
    return result
