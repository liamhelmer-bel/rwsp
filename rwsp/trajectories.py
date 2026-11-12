"""Strict transport-neutral, reward-only policy trajectories."""
import math
from pathlib import Path
from .targets import canonical_json, strict_json, read_regular, require_hash

FIELDS = {'schema_version', 'id', 'split', 'context_tokens', 'action', 'old_log_probability', 'old_probability', 'reward', 'provenance', 'verifier', 'artifact'}
IDENTITIES = {'code', 'protocol', 'model', 'data', 'target'}

def _validate_policy_values(row):
    tokens = row['context_tokens']
    if not isinstance(tokens, list) or not 1 <= len(tokens) <= 128 or any(type(t) is not int or not 0 <= t < 8 for t in tokens):
        raise ValueError('invalid context tokens')
    if type(row['action']) is not int or row['action'] not in (0, 1, 2):
        raise ValueError('invalid typed action')
    for name in ('old_log_probability', 'old_probability', 'reward'):
        if type(row[name]) not in (int, float) or not math.isfinite(row[name]):
            raise ValueError('nonfinite trajectory value')
    if not 0 < row['old_probability'] <= 1 or abs(math.log(row['old_probability']) - row['old_log_probability']) > 1e-5:
        raise ValueError('inconsistent old probability')


def validate_trajectory(row):
    if not isinstance(row, dict) or set(row) != FIELDS or type(row['schema_version']) is not int or row['schema_version'] != 1:
        raise ValueError('invalid trajectory schema')
    if not isinstance(row['id'], str) or not row['id'] or len(row['id']) > 128 or row['split'] != 'reward':
        raise ValueError('invalid trajectory identity or split')
    _validate_policy_values(row)
    if not isinstance(row['provenance'], dict) or set(row['provenance']) != IDENTITIES:
        raise ValueError('invalid provenance fields')
    for value in row['provenance'].values():
        require_hash(value)
    if not isinstance(row['verifier'], dict) or set(row['verifier']) != {'source_sha256', 'evidence_sha256'}:
        raise ValueError('invalid verifier provenance')
    for value in row['verifier'].values():
        require_hash(value)
    require_hash(row['artifact'])
    return row

def write_trajectories(path, rows):
    payload = b''.join(canonical_json(validate_trajectory(row)) + b'\n' for row in rows)
    if len(payload) > 65536:
        raise ValueError('trajectory output exceeds bound')
    with Path(path).open('xb') as stream:
        stream.write(payload)

def load_trajectories(path):
    rows = [validate_trajectory(strict_json(line)) for line in read_regular(Path(path), 65536).splitlines()]
    if len({row['id'] for row in rows}) != len(rows):
        raise ValueError('duplicate trajectory IDs')
    return rows
