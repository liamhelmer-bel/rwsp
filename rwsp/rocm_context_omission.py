"""Fixed private metadata contract for omission-limited source packaging.

No report is read on import. Private paths never enter exceptions or manifests.
"""
import base64
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import os
import posixpath
import stat
import struct

_REPORT = '/home/openclaw/repos/rwsp-phase4-rocm-input-diagnostic-protocol/runs/rocm-input-diagnostic-20261112-local-rocm-input-diagnostic-v1/report.json'
_REPORT_SIZE = 2135
_REPORT_SHA = '235b17bb01511e864ea19753c4dbbc018b3e94115067ece06db3a9ee0402f59e'
_SELECTORS = (('cpython', 'file', '274618a06b90791d8192f28560641faadaa749e951bdc16049f99100376628f7'),
              ('rocm', 'directory', '3b2bbe1a5c466e86197dde5e3328281cb05b507be3298538dbdc5ed59e3743f3'))
_ACTIVE = ContextVar('rocm_omission_selection', default=None)
_DESCRIPTORS = ContextVar('rocm_omission_descriptors', default=None)
_PASS = ContextVar('rocm_omission_source_pass', default=None)


class OmittedInputError(RuntimeError):
    def __init__(self):
        super().__init__('fatal omitted runtime input')


class OmissionContractError(RuntimeError):
    def __init__(self):
        super().__init__('invalid fixed omission contract')


def selector(label, path):
    root = label.encode('ascii')
    return hashlib.sha256(b'rwsp-rocm-omit-v1\0' + struct.pack('>I', len(root)) + root
                          + struct.pack('>I', len(path)) + path).hexdigest()


def _path(value):
    raw = base64.b64decode(value, validate=True)
    if (not raw or len(raw) > 512 or b'\\' in raw or b'\0' in raw
            or any(p in (b'', b'.', b'..') for p in raw.split(b'/'))
            or base64.b64encode(raw).decode('ascii') != value
            or os.fsencode(os.fsdecode(raw)) != raw):
        raise OmissionContractError()
    return raw


def _root_table(roots):
    result = {}
    for path, label in roots:
        if (not isinstance(label, str) or not label or '/' in label or label in result
                or not isinstance(path, str) or not path.startswith('/') or path.startswith('//')
                or posixpath.normpath(path) != path or path == '/'):
            raise OmissionContractError()
        label.encode('ascii')
        result[label] = path
    return result


@dataclass(frozen=True, repr=False)
class _Anchor:
    label: str
    root: str
    path: bytes = field(repr=False)
    kind: str
    digest: str
    recorded: tuple = field(repr=False)

    def matches(self, info):
        # Report9 -> identity8 is intentionally explicit, with separate GID/type.
        from . import rocm_context_fs as fs
        dev, ino, mode, uid, gid, size, links, mtime, ctime = self.recorded
        expected = [dev, ino, size, mtime, ctime, uid, stat.S_IMODE(mode), links]
        return (fs.identity(info) == expected and info.st_gid == gid
                and stat.S_IFMT(info.st_mode) == stat.S_IFMT(mode)
                and (stat.S_ISREG(info.st_mode) if self.kind == 'file' else stat.S_ISDIR(info.st_mode)))


@dataclass(frozen=True, repr=False)
class _Selection:
    anchors: tuple = field(repr=False)
    aliases: tuple = field(repr=False)

    def __post_init__(self):
        if type(self.anchors) is not tuple or type(self.aliases) is not tuple:
            raise OmissionContractError()

    def normalize(self, path):
        if not isinstance(path, str) or not path.startswith('/'):
            raise OmissionContractError()
        path = posixpath.normpath('/' + path.lstrip('/'))
        seen = set()
        for _ in range(128):
            if path in seen:
                raise OmissionContractError()
            seen.add(path)
            for alias, target in self.aliases:
                if path == alias or path.startswith(alias + '/'):
                    path = posixpath.normpath(target + path[len(alias):])
                    break
            else:
                return path
        raise OmissionContractError()

    def guard(self, path):
        path = self.normalize(path)
        for anchor in self.anchors:
            absolute = anchor.root + '/' + os.fsdecode(anchor.path)
            if path == absolute or path.startswith(absolute + '/'):
                raise OmittedInputError()
        return path

    def identity_guard(self, info):
        for anchor in self.anchors:
            if (info.st_dev, info.st_ino) == anchor.recorded[:2]:
                raise OmittedInputError()

    def expected(self, root):
        return tuple(a for a in self.anchors if a.root == root)

    def encounter(self, root, path, info, seen):
        raw = os.fsencode(path)
        for anchor in self.expected(root):
            if selector(anchor.label, raw) == anchor.digest:
                if raw != anchor.path or anchor.digest in seen or not anchor.matches(info):
                    raise OmissionContractError()
                seen.add(anchor.digest)
                return True
        self.identity_guard(info)
        return False

    def finish(self, root, seen):
        if seen != {a.digest for a in self.expected(root)}:
            raise OmissionContractError()

    def manifest(self):
        return {'version': 1, 'scope': 'omission-limited', 'report_sha256': _REPORT_SHA,
                'report_size_bytes': _REPORT_SIZE, 'observed_omitted_entries': 2,
                'omitted_payload_bytes_charged': 0, 'descendant_count': None,
                'descendant_bytes': None, 'diagnostic_coverage': 'incomplete',
                'selectors': [{'root': a.label, 'action': a.kind, 'selector_sha256': a.digest,
                               'stat_only_identity': list(a.recorded)} for a in self.anchors]}


def _stat_tuple(value):
    if not isinstance(value, list) or len(value) != 9 or any(type(x) is not int or x < 0 for x in value):
        raise OmissionContractError()
    return tuple(value)


def _report(payload, table):
    from .targets import strict_json
    data = strict_json(payload)
    if not isinstance(data, dict) or set(data) != {'admission', 'pid', 'start', 'report', 'worker_wall_seconds', 'worker_cpu_seconds'}:
        raise OmissionContractError()
    report = data['report']
    keys = {'status', 'stop', 'entries_encountered', 'coverage_gaps', 'categories', 'rows', 'roots',
            'file_contents_read', 'link_targets_read', 'atomic_snapshot'}
    if (not isinstance(report, dict) or set(report) != keys or report['status'] != 'incomplete'
            or report['stop'] is not None or report['coverage_gaps'] != 1
            or any(report[k] is not False for k in ('file_contents_read', 'link_targets_read', 'atomic_snapshot'))
            or report['entries_encountered'] != 78366
            or report['categories'] != {'name_policy': 1, 'unsafe_directory': 1}
            or len(report['rows']) != 2):
        raise OmissionContractError()
    if {r['root'] for r in report['roots']} != set(table) or len(report['roots']) != len(table):
        raise OmissionContractError()
    for row in report['roots']:
        if set(row) != {'root', 'before', 'after'} or row['before'] != row['after']:
            raise OmissionContractError()
        _stat_tuple(row['before'])
    return report


def _decode_anchor(row, table):
    if set(row) != {'root', 'categories', 'stat', 'reasons', 'path_base64'} or row['root'] not in table:
        raise OmissionContractError()
    raw, recorded = _path(row['path_base64']), _stat_tuple(row['stat'])
    digest = selector(row['root'], raw)
    matched = [kind for label, kind, expected in _SELECTORS if label == row['root'] and digest == expected]
    if len(matched) != 1:
        raise OmissionContractError()
    kind = matched[0]
    if row['categories'] != (['name_policy'] if kind == 'file' else ['unsafe_directory']):
        raise OmissionContractError()
    for reason in row['reasons']:
        if (not isinstance(reason, dict) or set(reason) != {'component', 'rule'}
                or type(reason['component']) is not int or not 0 <= reason['component'] < len(raw.split(b'/'))
                or reason['rule'] not in ('.env', 'id_rsa', 'id_ed25519', '.containerignore', '.key', '.pem')):
            raise OmissionContractError()
    if not (stat.S_ISREG(recorded[2]) if kind == 'file' else stat.S_ISDIR(recorded[2])) or kind == 'file' and recorded[6] != 1:
        raise OmissionContractError()
    return _Anchor(row['root'], table[row['root']], raw, kind, digest, recorded)


def _parse(payload, roots, aliases):
    try:
        table = _root_table(roots)
        report = _report(payload, table)
        anchors = tuple(_decode_anchor(row, table) for row in report['rows'])
        if len({a.digest for a in anchors}) != 2 or {a.digest for a in anchors} != {x[2] for x in _SELECTORS}:
            raise OmissionContractError()
        return _Selection(anchors, tuple(aliases))
    except Exception:
        raise OmissionContractError() from None


def load(budget):
    """Read only the exact report through nofollow descriptors, once and bounded."""
    from . import rocm_context_fs as fs
    from . import rocm_container_bundle as b
    from . import rocm_context_resolve as r
    try:
        with fs.open_absolute(posixpath.dirname(_REPORT), budget) as directory:
            fd = os.open(posixpath.basename(_REPORT), os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=directory)
            try:
                before = os.fstat(fd)
                if (not stat.S_ISREG(before.st_mode) or before.st_uid != 1001 or before.st_gid != 1004
                        or stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1 or before.st_size != _REPORT_SIZE):
                    raise OmissionContractError()
                budget.check()
                payload = os.read(fd, _REPORT_SIZE)
                eof = os.read(fd, 1)
                after = os.fstat(fd)
                if len(payload) != _REPORT_SIZE or eof or fs.identity(before) != fs.identity(after) or before.st_gid != after.st_gid or before.st_mode != after.st_mode:
                    raise OmissionContractError()
            finally:
                os.close(fd)
        if hashlib.sha256(payload).hexdigest() != _REPORT_SHA:
            raise OmissionContractError()
        aliases = [(alias, posixpath.dirname(alias) + '/' + target) for alias, target in b._ALIASES]
        aliases += list(r._SYSTEM_ALIASES.items())
        aliases += [(root + '/bin/' + name, b._PYTHON + '/bin/python3.11')
                    for root in (b._ROCM_VENV, b._CPU_VENV) for name in ('python', 'python3', 'python3.11')]
        return _parse(payload, b._ROOTS, aliases)
    except Exception:
        raise OmissionContractError() from None


@contextmanager
def activate(selection):
    if current() is not None or not isinstance(selection, _Selection):
        raise OmissionContractError()
    token = _ACTIVE.set(selection)
    descriptors = _DESCRIPTORS.set({})
    try:
        yield
    finally:
        _DESCRIPTORS.reset(descriptors)
        _ACTIVE.reset(token)


def current():
    return _ACTIVE.get()


def guard(path):
    active = current()
    return active.guard(str(path)) if active else str(path)


def register(fd, path):
    if current():
        _DESCRIPTORS.get()[fd] = str(path)


def unregister(fd):
    if current():
        _DESCRIPTORS.get().pop(fd, None)


def descriptor_path(fd, path=''):
    if not current():
        return None
    root = _DESCRIPTORS.get().get(fd)
    if root is None:
        raise OmissionContractError()
    value = posixpath.join(root, path)
    guard(value)
    return value


def check_identity(info):
    if current():
        current().identity_guard(info)


@contextmanager
def source_pass(root):
    root = guard(root)
    seen = set()
    token = _PASS.set((root, seen))
    try:
        yield
        if current():
            current().finish(root, seen)
    finally:
        _PASS.reset(token)


def prune(fd, name, path, budget):
    if current() is None:
        return False
    root, seen = _PASS.get()
    raw = os.fsencode(path)
    if any(selector(a.label, raw) == a.digest for a in current().expected(root)):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        current().encounter(root, path, info, seen)
        budget.omitted_entry()
        return True
    return False


def guard_entry(root, path, row):
    guard(posixpath.join(root, path))
    if row['kind'] == 'link':
        target = row['target']
        guard(target if target.startswith('/') else posixpath.join(root, posixpath.dirname(path), target))


def register_child(parent_fd, child_fd, name):
    parent = descriptor_path(parent_fd)
    if parent is not None:
        register(child_fd, posixpath.join(parent, name))
