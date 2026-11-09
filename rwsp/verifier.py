"""Trusted fresh-process synthetic verification; never executes surgeon code.

Synthetic linear anchors exercise the metric contract, not target-model quality.
Real-model anchor selection and prefix compatibility require separate frozen runs.
"""
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile


def mean_token_kl(base_logits, candidate_logits, mask, chunk_tokens: int = 128) -> float:
    """Mean KL(base || candidate) over True positions, in token-sized chunks.

    float64 log-softmax avoids unstable probability division. Padding is excluded
    from both numerator and denominator; no batchmean or full-vocabulary cache.
    """
    import torch
    if type(chunk_tokens) is not int or chunk_tokens <= 0:
        raise ValueError('chunk size must be positive')
    if base_logits.shape != candidate_logits.shape or base_logits.ndim < 2:
        raise ValueError('incompatible logit shapes')
    if mask.dtype != torch.bool or tuple(mask.shape) != tuple(base_logits.shape[:-1]):
        raise ValueError('boolean position mask must match logits')
    if base_logits.shape[-1] < 2 or not torch.isfinite(base_logits).all() or not torch.isfinite(candidate_logits).all():
        raise ValueError('finite logits with at least two classes required')
    flat_base = base_logits.reshape(-1, base_logits.shape[-1])
    flat_candidate = candidate_logits.reshape_as(flat_base)
    selected = mask.reshape(-1).nonzero().flatten()
    if selected.numel() == 0:
        raise ValueError('no unmasked anchor positions')
    total = 0.0
    for start in range(0, selected.numel(), chunk_tokens):
        indexes = selected[start:start + chunk_tokens]
        log_base = flat_base[indexes].double().log_softmax(-1)
        log_candidate = flat_candidate[indexes].double().log_softmax(-1)
        total += (log_base.exp() * (log_base - log_candidate)).sum().item()
    result = total / selected.numel()
    if not math.isfinite(result) or result < -1e-12:
        raise ValueError('invalid KL result')
    return max(0.0, result)


def _target_from_dict(value):
    from rwsp.targets import TargetSpec, TensorSpec
    if not isinstance(value, dict) or set(value) != {'checkpoint_sha256', 'tensors', 'max_patch_bytes', 'max_relative_frobenius', 'schema_version'}:
        raise ValueError('invalid verifier target contract')
    value = dict(value)
    value['tensors'] = tuple(TensorSpec(name=item['name'], shape=tuple(item['shape']),
                                       base_sha256=item['base_sha256'], dtype=item['dtype'])
                             for item in value['tensors'])
    return TargetSpec(**value)


def _synthetic_metrics(job: dict) -> dict:
    import torch
    from safetensors.torch import load
    from rwsp.targets import read_regular, validate_patch_bytes, verified_base
    torch.set_num_threads(1); torch.set_num_interop_threads(1); torch.manual_seed(0)
    target = _target_from_dict(job['target'])
    directory = Path(job['directory'])
    base_payload = read_regular(directory / 'base.safetensors', 32 * 1024 * 1024)
    anchor_payload = read_regular(directory / 'anchors.safetensors', 1024 * 1024)
    base = verified_base(target, load(base_payload))
    patch = validate_patch_bytes(read_regular(directory / 'patch.json', 65536),
                                 read_regular(directory / 'patch.safetensors', target.max_patch_bytes), target, base)
    anchors = load(anchor_payload)
    if set(anchors) != {'inputs', 'mask'}:
        raise ValueError('invalid synthetic anchor fields')
    inputs, mask = anchors['inputs'], anchors['mask']
    name = job['tensor_name']
    if name not in base or base[name].ndim != 2:
        raise ValueError('synthetic linear anchor requires approved matrix')
    if inputs.ndim != 3 or inputs.shape[-1] != base[name].shape[1] or inputs.numel() > 65536:
        raise ValueError('invalid bounded anchor inputs')
    if not inputs.is_floating_point() or not torch.isfinite(inputs).all():
        raise ValueError('nonfinite or nonfloating anchors')
    if mask.dtype != torch.bool or mask.shape != inputs.shape[:-1] or not mask.any():
        raise ValueError('invalid synthetic anchor mask')
    replacements = patch.tensors()
    candidate = replacements.get(name, base[name])
    # Only a chunk of token logits is materialized for either arm at a time.
    flat = inputs.reshape(-1, inputs.shape[-1]); selected = mask.reshape(-1).nonzero().flatten()
    total = 0.0
    for start in range(0, len(selected), 128):
        chunk = flat[selected[start:start + 128]].double()
        original_logits = chunk @ base[name].double().T
        candidate_logits = chunk @ candidate.double().T
        all_positions = torch.ones(len(chunk), dtype=torch.bool)
        total += mean_token_kl(original_logits, candidate_logits, all_positions) * len(chunk)
    return {'status': 'ok', 'kind': 'synthetic_linear_anchors', 'worker_pid': __import__('os').getpid(),
            'payload_sha256': patch.payload_sha256, 'target_sha256': target.sha256,
            'anchor_sha256': hashlib.sha256(anchor_payload).hexdigest(),
            'base_payload_sha256': hashlib.sha256(base_payload).hexdigest(),
            'changed_tensors': patch.changed_tensors, 'changed_entries': patch.changed_entries,
            'changes': [asdict(change) for change in patch.changes],
            'mean_token_kl_base_candidate': total / len(selected), 'unmasked_positions': len(selected)}


def verify_synthetic(target, patch, base_tensors, inputs, mask, tensor_name: str) -> dict:
    """Own the input bytes, then revalidate and forward in a fresh trusted process.

    The surgeon receives none of this worker's files, anchor data or source paths.
    Never accept cached logits or metrics supplied by a surgeon.
    """
    from safetensors.torch import save
    from rwsp.operational import bounded_worker
    from rwsp.targets import canonical_json, validate_patch_bytes, verified_base
    base = verified_base(target, base_tensors)
    validated = validate_patch_bytes(patch.envelope, patch.payload, target, base)
    source_digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix='rwsp-trusted-verifier-') as directory:
        root = Path(directory)
        (root / 'base.safetensors').write_bytes(save(base))
        (root / 'patch.safetensors').write_bytes(validated.payload)
        (root / 'patch.json').write_bytes(validated.envelope)
        anchor_payload = save({'inputs': inputs, 'mask': mask})
        (root / 'anchors.safetensors').write_bytes(anchor_payload)
        job = {'directory': directory, 'target': asdict(target), 'tensor_name': tensor_name,
               'source_sha256': source_digest}
        (root / 'job.json').write_bytes(canonical_json(job))
        # This exact trusted entry point is fixed; candidate code is never an argument.
        result = bounded_worker([sys.executable, '-I', str(Path(__file__).resolve()),
                                 '--worker', str(root / 'job.json')], 15, 1048576)
    if result.get('status') == 'ok':
        if (result.get('payload_sha256') != validated.payload_sha256
                or result.get('target_sha256') != target.sha256
                or result.get('anchor_sha256') != hashlib.sha256(anchor_payload).hexdigest()):
            result.update(status='error', error='trusted verifier returned mismatched input identity')
    return result


if __name__ == '__main__':
    import resource
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from rwsp.targets import read_regular, strict_json
    try:
        if len(sys.argv) != 3 or sys.argv[1] != '--worker':
            raise ValueError('trusted worker arguments required')
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        job = strict_json(read_regular(Path(sys.argv[2]), 65536))
        if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != job['source_sha256']:
            raise ValueError('trusted verifier source changed')
        print(json.dumps(_synthetic_metrics(job), allow_nan=False))
    except Exception as error:
        print(json.dumps({'status': 'error', 'error_type': type(error).__name__, 'error': str(error)[:1000]}))
        raise SystemExit(1)
