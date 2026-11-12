"""Pure base/result fixture comparison; inputs are parsed metadata, never paths."""
import hashlib

from .rocm_image_alias import _ALIASES
from .rocm_image_plan import _DESTINATIONS, _SENTINEL
from .targets import canonical_json, require_hash
from .rocm_image_tar import export_path

_MAX_METADATA = 16 * 1024**2


def _metadata_fields(row):
    kind = row.get('type')
    fields = {'type', 'mode', 'uid', 'gid'}
    if kind == 'file':
        return fields | {'size_bytes', 'sha256'}
    if kind in ('hardlink', 'symlink'):
        if kind == 'hardlink' and 'sha256' in row:
            fields |= {'sha256', 'size_bytes'}
        return fields | {'target'}
    if kind != 'directory':
        raise ValueError('unsupported metadata kind')
    return fields


def _metadata_values(row):
    for key, cap in (('mode', 0o7777), ('uid', 2**32 - 1), ('gid', 2**32 - 1), ('size_bytes', 64 * 1024**3)):
        if key in row and (type(row[key]) is not int or not 0 <= row[key] <= cap):
            raise ValueError('invalid metadata number')
    if 'target' in row:
        target = row['target']
        if not isinstance(target, str) or not target or len(target.encode()) > 4096 or '\0' in target:
            raise ValueError('invalid metadata link target')
    if row.get('sha256') is not None:
        require_hash(row['sha256'])


def _check_metadata(entries):
    if type(entries) is not dict or len(entries) > 500000:
        raise ValueError('bounded parsed metadata dictionary required')
    retained = 2
    for path, row in entries.items():
        if not isinstance(path, str) or type(row) is not dict:
            raise ValueError('invalid inventory row')
        if set(row) != _metadata_fields(row) or export_path(path, row['type'] == 'directory') != path:
            raise ValueError('noncanonical metadata path or fields')
        _metadata_values(row)
        retained += len(canonical_json(path)) + len(canonical_json(row)) + 2
        if retained > _MAX_METADATA:
            raise ValueError('inventory metadata exceeds budget')


def _directory(mode):
    return {'type': 'directory', 'mode': mode, 'uid': 0, 'gid': 0}


def _fixture_entries():
    expected = {}
    for _, path in _DESTINATIONS:
        parts = path.split('/')
        for count in range(1, len(parts)):
            expected.setdefault('/'.join(parts[:count]), _directory(0o755))
        expected[path] = _directory(0o555)
        expected[path + '/rwsp-metadata-sentinel'] = {
            'type': 'file', 'mode': 0o444, 'uid': 0, 'gid': 0,
            'size_bytes': len(_SENTINEL), 'sha256': hashlib.sha256(_SENTINEL).hexdigest()}
    for path, target in _ALIASES:
        expected[path] = {'type': 'symlink', 'mode': 0o777, 'uid': 0, 'gid': 0, 'target': target}
    return expected


def validate_fixture_metadata(base, result):
    """Prove the fixed metadata delta only, never execution or ABI compatibility."""
    _check_metadata(base)
    _check_metadata(result)
    for path in [path for _, path in _DESTINATIONS] + [path for path, _ in _ALIASES]:
        if path in base or any(name.startswith(path + '/') for name in base):
            raise ValueError('fixture destination already exists in base')
    expected = _fixture_entries()
    for path, row in base.items():
        if path in expected and row.get('type') != 'directory':
            raise ValueError('base fixture ancestor is not a directory')
        if path not in result or canonical_json(row) != canonical_json(result[path]):
            raise ValueError('preexisting base metadata or protected content changed')
    additions = {path: row for path, row in expected.items() if path not in base}
    if set(result) != set(base) | set(additions):
        raise ValueError('fixture result has missing or unexpected paths')
    for path, row in additions.items():
        if canonical_json(result[path]) != canonical_json(row):
            raise ValueError('fixture new path metadata differs from fixed schema')
    return {'metadata_preserved': True, 'new_entries': len(additions),
            'engine_execution_proven': False, 'abi_compatible': None, 'image_id': None}
