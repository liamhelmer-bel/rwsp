"""Fixed source/review admission and bounded credentials, never runtime inventory."""
import os
from pathlib import Path
import stat
import sys
import time
import tomllib

from . import rocm_input_contract as c
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc
from . import rocm_context_fs as fs
from . import rocm_context_identity as identity
from .targets import canonical_json, strict_json


def _credentials(pid, deadline):
    p.check(deadline)
    before = ipc.process_identity(pid)
    text = ipc.pseudo(Path('/proc') / str(pid) / 'status', 65536)
    parsed = {}
    for key in ('Uid', 'Gid', 'Groups'):
        rows = [row.partition(':')[2].split() for row in text.splitlines() if row.startswith(key + ':')]
        if len(rows) != 1 or any(not word.isdecimal() for word in rows[0]):
            raise ValueError('unreadable diagnostic credentials')
        parsed[key] = list(map(int, rows[0]))
    groups = ipc.process_groups(pid)
    after = ipc.process_identity(pid)
    p.check(deadline)
    stable = all(before[key] == after[key] for key in ('pid', 'ppid', 'start'))
    if (not stable or parsed['Uid'] != [c.UID] * 4 or parsed['Gid'] != [c.GID] * 4
            or sorted(parsed['Groups']) != c.GROUPS or groups != c.GROUPS):
        raise PermissionError('diagnostic credentials or identity differ')
    return before


def _self_credentials(deadline):
    if (list(os.getresuid()) != [c.UID] * 3 or list(os.getresgid()) != [c.GID] * 3
            or sorted(os.getgroups()) != c.GROUPS):
        raise PermissionError('diagnostic inherited credentials differ')
    return _credentials(os.getpid(), deadline)


def _observe(event):
    """Fixed read-only callback; actual Popen identity, never report-provided PID."""
    expected = event['identity']
    current = _credentials(event['pid'], event['deadline'])
    if current['start'] != expected['start'] or set(event['descendants']) != {event['pid']}:
        raise PermissionError('diagnostic worker or descendants differ')
    if event['descendants'][event['pid']]['start'] != expected['start']:
        raise PermissionError('diagnostic worker start differs')


def _source_files(expected, deadline):
    if not isinstance(expected, dict) or not expected or len(expected) > 1024:
        raise ValueError('diagnostic source map cap or shape')
    seen = set()
    for prefix in ('rwsp', 'tests'):
        for parent, dirs, names in os.walk(c.ROOT / prefix, followlinks=False):
            p.check(deadline)
            dirs[:] = [name for name in dirs if name != '__pycache__']
            for name in dirs + names:
                if (Path(parent) / name).is_symlink():
                    raise ValueError('diagnostic source link')
            for name in names:
                path = str((Path(parent) / name).relative_to(c.ROOT))
                seen.add(path)
                if len(seen) > 1024:
                    raise ValueError('diagnostic source entry cap')
    if seen != set(expected):
        raise ValueError('diagnostic source coverage differs')
    for path in sorted(seen):
        row = expected[path]
        data = p.read(c.ROOT / path, 1024**2, deadline)
        if set(row) != {'sha256', 'size_bytes'} or p.sha(data) != row['sha256'] or len(data) != row['size_bytes']:
            raise ValueError('diagnostic source differs')
        info = (c.ROOT / path).lstat()
        if info.st_nlink != 1 or info.st_mode & 0o022:
            raise ValueError('diagnostic source mode/link differs')
    return p.sha(canonical_json(expected))


def _review(path, expected, deadline):
    payload = p.read(path, 256 * 1024, deadline)
    if p.sha(payload) != expected:
        raise ValueError('diagnostic review seal identity differs')
    return strict_json(payload)


def _admission(deadline, worker=False):
    _self_credentials(deadline)
    if (sys.executable != str(c.PYTHON) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode or len(sys.argv) != 1
            or sys.pycache_prefix != str(c.EVIDENCE / 'bytecode-disabled')):
        raise PermissionError('fixed isolated diagnostic bootstrap required')
    started = getattr(sys, '_rwsp_input_started', None)
    if type(started) is not float or not 0 <= time.monotonic() - started < c.MAIN_SECONDS:
        raise PermissionError('fixed diagnostic bootstrap clock missing or expired')
    if os.path.lexists(c.EVIDENCE / 'bytecode-disabled'):
        raise ValueError('diagnostic bytecode prefix exists')
    protocol_bytes = p.read(c.PROTOCOL, 256 * 1024, deadline)
    protocol = tomllib.loads(protocol_bytes.decode())
    if canonical_json(protocol.get('diagnostic')) != canonical_json(c.fixed_protocol()):
        raise ValueError('diagnostic frozen contract differs')
    source_sha = _source_files(protocol['sources'], deadline)
    reviews = protocol['reviews']
    if set(reviews) != {'code', 'design', 'negative'}:
        raise ValueError('diagnostic review set differs')
    code = _review(c.CODE_REVIEW, reviews['code'], deadline)
    design = _review(c.DESIGN_REVIEW, reviews['design'], deadline)
    negative = _review(c.NEGATIVE_REVIEW, reviews['negative'], deadline)
    if (code.get('status') != 'GO' or code.get('source_sha256') != protocol['sources']
            or design.get('verdict') != 'GO_WITH_CONDITIONS' or negative.get('status') != 'GO'):
        raise ValueError('diagnostic prerequisite reviews missing')
    protocol_review = strict_json(p.read(c.PROTOCOL_REVIEW, 256 * 1024, deadline))
    if protocol_review.get('status') != 'GO' or protocol_review.get('protocol_sha256') != p.sha(protocol_bytes):
        raise ValueError('diagnostic protocol review missing')
    commit = identity.source_commit(c.ROOT, fs.Budget(deadline))
    external = strict_json(p.read(c.EXTERNAL, 256 * 1024, deadline))
    if (external.get('tracked_clean') is not True or external.get('execution_head') != commit
            or external.get('protocol_sha256') != p.sha(protocol_bytes)
            or external.get('source_sha256') != source_sha
            or external.get('protocol_review_sha256') != p.sha(canonical_json(protocol_review))):
        raise ValueError('diagnostic external admission differs')
    if not worker and os.path.lexists(c.EVIDENCE):
        raise FileExistsError('diagnostic attempt already consumed')
    if worker:
        if p.read(c.EVIDENCE / 'consumed', 64, deadline) != b'one attempt; no retry\n':
            raise ValueError('diagnostic consumed latch differs')
    return {'execution_head': commit, 'source_sha256': source_sha,
            'protocol_sha256': p.sha(protocol_bytes), 'attempt': c.ATTEMPT,
            'external_sha256': p.sha(canonical_json(external))}


def _private_directory(path, deadline):
    with fs.open_absolute(str(path), fs.Budget(deadline)) as fd:
        info = os.fstat(fd)
        if (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (c.UID, c.GID, 0o700):
            raise PermissionError('diagnostic evidence directory differs')
        return info.st_dev, info.st_ino


class _Publisher:
    def __init__(self, deadline):
        self.deadline = deadline
        self.identity = _private_directory(c.EVIDENCE, deadline)
        self.total = 0

    def write(self, name, payload):
        p.check(self.deadline)
        if '/' in name or name in ('', '.', '..'):
            raise ValueError('diagnostic receipt name')
        if len(payload) > 16 * 1024**2 or self.total + len(payload) > c.EVIDENCE_BYTES:
            raise ValueError('diagnostic evidence cap')
        if _private_directory(c.EVIDENCE, self.deadline) != self.identity:
            raise ValueError('diagnostic evidence root changed')
        self.total += len(payload)  # reserve even if an exclusive write fails partially
        p.exclusive(c, c.EVIDENCE / name, payload, self.deadline)
        if _private_directory(c.EVIDENCE, self.deadline) != self.identity:
            raise ValueError('diagnostic evidence root changed')
