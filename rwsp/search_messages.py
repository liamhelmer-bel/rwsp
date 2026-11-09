"""Versioned data-only editor messages and fixed scale-column recipe compiler."""
import hashlib
import random
from pathlib import Path

from .targets import canonical_json, read_regular, require_hash, strict_json, validate_patch_bytes

FACTORS = (.9, .925, .95, .975, 1.025, 1.05, 1.075, 1.1)


def validate_message(value, target_sha256: str) -> dict:
    fields = {'kind', 'representation', 'target_sha256', 'artifact_refs', 'payload', 'budget'}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError('unknown or missing message fields')
    if value['kind'] != 'edit.v1' or value['representation'] != 'scale_columns.v1':
        raise ValueError('unsupported message version or representation')
    if value['target_sha256'] != require_hash(target_sha256):
        raise ValueError('message target mismatch')
    if not isinstance(value['artifact_refs'], list) or len(value['artifact_refs']) > 8:
        raise ValueError('invalid artifact reference list')
    for ref in value['artifact_refs']:
        validate_ref(ref)
    budget = value['budget']
    if not isinstance(budget, dict) or set(budget) != {'wall_seconds', 'cpu_seconds', 'gpu_seconds'}:
        raise ValueError('invalid budget fields')
    for number in budget.values():
        if type(number) not in (int, float) or not 0 <= number <= 2400:
            raise ValueError('invalid budget value')
    return value


def validate_ref(ref: dict) -> None:
    if not isinstance(ref, dict) or set(ref) != {'sha256', 'size_bytes', 'media_type', 'version'}:
        raise ValueError('invalid artifact reference')
    require_hash(ref['sha256'])
    if type(ref['size_bytes']) is not int or not 0 < ref['size_bytes'] <= 16777216:
        raise ValueError('invalid artifact size')
    if (ref['media_type'] not in ('application/safetensors', 'application/json')
            or type(ref['version']) is not int or ref['version'] != 1):
        raise ValueError('unsupported artifact media/version')


def resolve_ref(ref: dict, registry: Path) -> bytes:
    validate_ref(ref)
    raw = read_regular(registry / ref['sha256'], ref['size_bytes'])
    if len(raw) != ref['size_bytes'] or hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('artifact content mismatch')
    return raw


def validate_recipe(value, shapes: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {'scale_columns'}:
        raise ValueError('recipe requires only scale_columns')
    edits = value['scale_columns']
    if not isinstance(edits, list) or not 1 <= len(edits) <= len(shapes):
        raise ValueError('invalid edited tensor count')
    names = set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {'tensor', 'columns', 'factors'}:
            raise ValueError('invalid column edit fields')
        name = edit['tensor']
        if not isinstance(name, str) or name not in shapes or name in names:
            raise ValueError('unknown or duplicate tensor')
        names.add(name)
        cols, factors = edit['columns'], edit['factors']
        if not isinstance(cols, list) or not 1 <= len(cols) <= 8:
            raise ValueError('expected one to eight unique columns')
        if any(type(c) is not int or not 0 <= c < shapes[name][1] for c in cols):
            raise ValueError('invalid column index')
        if len(set(cols)) != len(cols):
            raise ValueError('duplicate column index')
        if not isinstance(factors, list) or len(factors) != len(cols):
            raise ValueError('factor count mismatch')
        if any(type(f) not in (int, float) or f not in FACTORS for f in factors):
            raise ValueError('factor outside fixed grid')
    return value


def compile_recipe(recipe: dict, target, base: dict):
    import torch
    from safetensors.torch import save
    validate_recipe(recipe, {s.name: s.shape for s in target.tensors})
    replacements = {}
    for edit in recipe['scale_columns']:
        name = edit['tensor']
        value = base[name].detach().cpu().clone()
        for column, factor in zip(edit['columns'], edit['factors']):
            value[:, column] = (value[:, column].float() * factor).to(torch.bfloat16)
        replacements[name] = value
    payload = save(replacements)
    envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': target.checkpoint_sha256,
                               'payload_sha256': hashlib.sha256(payload).hexdigest()})
    return validate_patch_bytes(envelope, payload, target, base)


def matched_random(recipe: dict, shapes: dict, seed: int) -> dict:
    validate_recipe(recipe, shapes)
    rng = random.Random(seed)
    return {'scale_columns': [{'tensor': e['tensor'],
             'columns': rng.sample(range(shapes[e['tensor']][1]), len(e['columns'])),
             'factors': list(e['factors'])} for e in recipe['scale_columns']]}


def editor_prompt(reward: list[dict], shapes: dict, feedback: list[dict]) -> str:
    # Deliberately no generic split/path argument: callers can supply reward rows only.
    payload = {'task': 'Return only a JSON scale_columns recipe.', 'tensor_shapes': shapes,
               'allowed_factors': FACTORS, 'max_columns_per_tensor': 8,
               'reward_examples': reward, 'feedback': feedback}
    text = canonical_json(payload).decode()
    if len(text) > 4096:
        raise ValueError('editor prompt exceeds frozen character cap')
    return text
