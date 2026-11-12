"""Closed metadata selections. No I/O, Go evaluation, unquoting or path interpretation."""
import base64
import re

MODULES = ('github.com/containers/podman/v5', 'github.com/containers/storage',
           'github.com/containers/common', 'github.com/containers/buildah',
           'github.com/opencontainers/runtime-spec')
SETTINGS = ('GOOS', 'GOARCH', 'vcs', 'vcs.revision', 'vcs.modified')
VERSION = re.compile(r'v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:(?:-?(?:rc|beta)[0-9]{1,6})|(?:-(?:0\.)?[0-9]{14}-[0-9a-f]{12}))?(?:\+incompatible)?', re.ASCII)
TOOLCHAIN = re.compile(r'go[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?(?:(?:rc|beta)[0-9]{1,3})?', re.ASCII)
CHECKSUM = re.compile(r'h1:[A-Za-z0-9+/]{43}=', re.ASCII)
REVISION = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', re.ASCII)
REASONS = ('missing', 'unsupported_value', 'devel', 'replaced', None)
COUNTS = {'sections': 4096, 'lines': 4096, 'unselected_modules': 4096,
          'unselected_settings': 4096, 'quoted_keys': 4096, 'replacements': 4096}


class _RecordsNegative(Exception):
    pass


def _field(value=None, reason='missing'):
    return {'value': value, 'reason': reason}


def empty_row(role):
    return {'role': role, 'byte_identity_matched': True, 'parser_status': 'section_absent',
            'toolchain': _field(), 'settings': {key: _field() for key in SETTINGS},
            'modules': [{'role': index, 'present': False, 'main': False, 'replaced': False,
                         'version': _field(), 'checksum': _field()} for index in range(5)],
            'counts': {key: 0 for key in COUNTS},
            'provenance': 'embedded_claims_not_authenticated'}


def negative_row(row, status):
    negative = empty_row(row['role'])
    negative.update(parser_status=status, counts=row['counts'])
    return negative


def _selected(value, predicate):
    return _field(value, None) if len(value) <= 128 and predicate(value) else _field(None, 'unsupported_value')


def _checksum(value):
    if not CHECKSUM.fullmatch(value):
        return False
    decoded = base64.b64decode(value[3:], validate=True)
    return len(decoded) == 32 and base64.b64encode(decoded).decode('ascii') == value[3:]


def _setting(key, value):
    predicates = {'GOOS': lambda word: word == 'linux', 'GOARCH': lambda word: word == 'amd64',
                  'vcs': lambda word: word == 'git', 'vcs.revision': REVISION.fullmatch,
                  'vcs.modified': lambda word: word in ('true', 'false')}
    return _selected(value, predicates[key])


def _build(payload, row, seen):
    key, separator, value = payload.partition('=')
    if not separator or not key:
        raise _RecordsNegative('unsupported_records')
    # Recognize ONLY exact literal quoted allowlist keys; no escape decoding.
    if key[0] in ('"', '`'):
        row['counts']['quoted_keys'] += 1
        selected = next((name for name in SETTINGS if key in ('"' + name + '"', '`' + name + '`')), None)
        if selected is None:
            return
        field = _field(None, 'unsupported_value')
        key = selected
    elif key not in SETTINGS:
        row['counts']['unselected_settings'] += 1
        return  # In particular do not inspect quoted ldflags/tags values.
    else:
        field = _setting(key, value)
    if key in seen:
        raise _RecordsNegative('unsupported_records')
    seen.add(key)
    row['settings'][key] = field


def _module(parts, row, seen):
    path, version = parts[1:3]
    if path not in MODULES:
        row['counts']['unselected_modules'] += 1
        return None
    role = MODULES.index(path)
    if role in seen:
        raise _RecordsNegative('unsupported_records')
    seen.add(role)
    item = row['modules'][role]
    item.update(present=True, main=parts[0] == 'mod')
    item['version'] = _field(None, 'devel') if version == '(devel)' else _selected(version, VERSION.fullmatch)
    if len(parts) == 4:
        item['checksum'] = _selected(parts[3], _checksum)
    return item


def parse_records(data, toolchain, row):
    try:
        text = data.decode('utf-8')
        tool = toolchain.decode('utf-8')
    except UnicodeDecodeError:
        raise _RecordsNegative('malformed') from None
    if '\x00' in text or (text and not text.endswith('\n')):
        raise _RecordsNegative('malformed')
    lines = text.splitlines(keepends=True)
    if len(lines) > 4096 or any(len(line.encode('utf-8')) > 4096 for line in lines):
        raise _RecordsNegative('parser_cap')
    row['counts']['lines'] = len(lines)
    row['toolchain'] = _selected(tool, TOOLCHAIN.fullmatch)
    seen_modules, seen_settings, singleton = set(), set(), set()
    previous, selected = None, None
    for line in lines:
        if not line.endswith('\n') or '\r' in line:
            raise _RecordsNegative('unsupported_records')
        parts = line[:-1].split('\t')
        tag = parts[0]
        if tag == '=>':
            if len(parts) != 4 or previous not in ('mod', 'dep') or not all(parts[1:]):
                raise _RecordsNegative('unsupported_records')
            row['counts']['replacements'] += 1
            if selected is not None:
                selected.update(replaced=True, version=_field(None, 'replaced'), checksum=_field(None, 'replaced'))
        elif tag in ('mod', 'dep'):
            if len(parts) not in (3, 4) or not all(parts[1:]):
                raise _RecordsNegative('unsupported_records')
            if tag == 'mod' and 'mod' in singleton:
                raise _RecordsNegative('unsupported_records')
            singleton.add(tag)
            selected = _module(parts, row, seen_modules)
        elif tag == 'path':
            if len(parts) != 2 or not parts[1] or 'path' in singleton:
                raise _RecordsNegative('unsupported_records')
            singleton.add('path')
        elif tag == 'build':
            # Tabs inside quoted unselected values are not parsed. Only LF frames records.
            if len(parts) < 2:
                raise _RecordsNegative('unsupported_records')
            _build(line[len('build\t'):-1], row, seen_settings)
        else:
            raise _RecordsNegative('unsupported_records')
        previous = tag


def _field_valid(field, predicate, reasons=REASONS):
    if not isinstance(field, dict) or set(field) != {'value', 'reason'} or field['reason'] not in reasons:
        return False
    value = field['value']
    if field['reason'] is not None:
        return value is None
    return isinstance(value, str) and len(value) <= 128 and bool(predicate(value))


def valid_row(row, role, statuses):
    empty = empty_row(role)
    if not isinstance(row, dict) or set(row) != set(empty):
        return False
    if (type(row['role']) is not int or row['role'] != role or row['byte_identity_matched'] is not True
            or row['parser_status'] not in statuses or row['provenance'] != empty['provenance']):
        return False
    counts = row['counts']
    if (not isinstance(counts, dict) or set(counts) != set(COUNTS)
            or any(type(counts[key]) is not int or not 0 <= counts[key] <= cap for key, cap in COUNTS.items())):
        return False
    if row['parser_status'] != 'metadata_present':
        return all(row[key] == empty[key] for key in ('toolchain', 'settings', 'modules'))
    if not _field_valid(row['toolchain'], TOOLCHAIN.fullmatch, ('missing', 'unsupported_value', None)):
        return False
    settings = row['settings']
    if not isinstance(settings, dict) or set(settings) != set(SETTINGS):
        return False
    if any(not _field_valid(settings[key], lambda value, key=key: _setting(key, value)['reason'] is None,
                            ('missing', 'unsupported_value', None)) for key in SETTINGS):
        return False
    modules = row['modules']
    if not isinstance(modules, list) or len(modules) != 5:
        return False
    for index, item in enumerate(modules):
        if not isinstance(item, dict) or set(item) != set(empty['modules'][index]) or type(item['role']) is not int or item['role'] != index:
            return False
        if any(type(item[key]) is not bool for key in ('present', 'main', 'replaced')):
            return False
        if not _field_valid(item['version'], VERSION.fullmatch) or not _field_valid(item['checksum'], _checksum):
            return False
        if not item['present'] and item != empty['modules'][index]:
            return False
        if item['replaced'] and any(item[key] != _field(None, 'replaced') for key in ('version', 'checksum')):
            return False
    return True
