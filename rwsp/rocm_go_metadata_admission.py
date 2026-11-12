"""Fixed source/review admission and bounded credentials, never runtime inventory."""
import hashlib
import os
from pathlib import Path
import stat
import sys
import time
import tomllib

from . import rocm_go_metadata_contract as c
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc
from . import rocm_context_fs as fs
from . import rocm_context_identity as identity
from .targets import canonical_json, strict_json


# These accepted functions use only the identical historical credential contract
# (UID1001/GID1004/groups1002,1004,1005), not diagnostic roots or inventory.
def _credentials(pid, deadline):
    p.check(deadline)
    before = ipc.process_identity(pid)
    text = ipc.pseudo(Path('/proc') / str(pid) / 'status', 65536)
    parsed = {}
    for key in ('Uid', 'Gid', 'Groups'):
        rows = [row.partition(':')[2].split() for row in text.splitlines() if row.startswith(key + ':')]
        if len(rows) != 1 or any(not word.isdecimal() for word in rows[0]):
            raise ValueError('CREDENTIAL_FORMAT')
        parsed[key] = list(map(int, rows[0]))
    groups = ipc.process_groups(pid)
    after = ipc.process_identity(pid)
    p.check(deadline)
    if (any(before[key] != after[key] for key in ('pid', 'ppid', 'start'))
            or parsed['Uid'] != [c.UID] * 4 or parsed['Gid'] != [c.GID] * 4
            or sorted(parsed['Groups']) != c.GROUPS or groups != c.GROUPS):
        raise PermissionError('CREDENTIAL_MISMATCH')
    return before


def _self_credentials(deadline):
    if (list(os.getresuid()) != [c.UID] * 3 or list(os.getresgid()) != [c.GID] * 3
            or sorted(os.getgroups()) != c.GROUPS):
        raise PermissionError('CREDENTIAL_MISMATCH')
    return _credentials(os.getpid(), deadline)


def _observe(event):
    current = _credentials(event['pid'], event['deadline'])
    if (current['start'] != event['identity']['start']
            or set(event['descendants']) != {event['pid']}
            or event['descendants'][event['pid']]['start'] != current['start']):
        raise PermissionError('WORKER_IDENTITY')


def _source_files(expected, deadline):
    if not isinstance(expected, dict) or not expected or len(expected) > 1024:
        raise ValueError('identity source map cap or shape')
    seen = set()
    for prefix in ('rwsp', 'tests'):
        for parent, dirs, names in os.walk(c.ROOT / prefix, followlinks=False):
            p.check(deadline)
            dirs[:] = [name for name in dirs if name != '__pycache__']
            for name in dirs + names:
                if (Path(parent) / name).is_symlink():
                    raise ValueError('identity source link')
            for name in names:
                path = str((Path(parent) / name).relative_to(c.ROOT))
                seen.add(path)
                if len(seen) > 1024:
                    raise ValueError('identity source entry cap')
    if seen != set(expected):
        raise ValueError('identity source coverage differs')
    total = 0
    for path in sorted(seen):
        row = expected[path]
        if (not isinstance(row, dict) or set(row) != {'sha256', 'size_bytes', 'git_blob', 'git_mode'}
                or type(row['size_bytes']) is not int or not 0 <= row['size_bytes'] <= 1024**2):
            raise ValueError('SOURCE_PIN_FIELDS')
        total += row['size_bytes']
        if total > 32 * 1024**2:
            raise ValueError('source aggregate cap')
        data = p.read(c.ROOT / path, 1024**2, deadline)
        if p.sha(data) != row['sha256'] or len(data) != row['size_bytes']:
            raise ValueError('identity source differs')
        info = (c.ROOT / path).lstat()
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        mode = '100755' if info.st_mode & 0o111 else '100644'
        if row['git_blob'] != blob or row['git_mode'] != mode:
            raise ValueError('SOURCE_BLOB')
        if info.st_nlink != 1 or info.st_mode & 0o022:
            raise ValueError('identity source mode/link differs')
    return p.sha(canonical_json(expected))


def _review(path, expected, deadline):
    payload = p.read(path, 256 * 1024, deadline)
    if p.sha(payload) != expected:
        raise ValueError('identity review seal identity differs')
    return strict_json(payload)


def _bootstrap_check(deadline):
    _self_credentials(deadline)
    if (sys.executable != str(c.PYTHON) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode or len(sys.argv) != 1
            or sys.pycache_prefix != str(c.EVIDENCE / 'bytecode-disabled')):
        raise PermissionError('BOOTSTRAP')
    started = getattr(sys, '_rwsp_go_metadata_started', None)
    if type(started) is not float or not 0 <= time.monotonic() - started < c.MAIN_SECONDS:
        raise PermissionError('BOOTSTRAP_CLOCK')
    if os.path.lexists(c.EVIDENCE / 'bytecode-disabled'):
        raise ValueError('BYTECODE_PREFIX')


def _review_admission(protocol, protocol_bytes, deadline):
    reviews = protocol['reviews']
    if set(reviews) != {'code', 'design', 'code_raw_sha256', 'code_raw_size_bytes'}:
        raise ValueError('REVIEW_FIELDS')
    code = _review(c.CODE_REVIEW, reviews['code'], deadline)
    design = _review(c.DESIGN_REVIEW, reviews['design'], deadline)
    raw = p.read(c.CODE_RAW, 2 * 1024**2, deadline)
    if p.sha(raw) != reviews['code_raw_sha256'] or len(raw) != reviews['code_raw_size_bytes']:
        raise ValueError('CODE_RAW')
    if (code.get('status') != 'GO' or code.get('source_sha256') != protocol['sources']
            or design.get('status') != 'GO_WITH_CONDITIONS'
            or code.get('raw_sha256') != p.sha(raw) or code.get('raw_size_bytes') != len(raw)):
        raise ValueError('CODE_REVIEW')
    review = strict_json(p.read(c.PROTOCOL_REVIEW, 256 * 1024, deadline))
    if review.get('status') != 'GO' or review.get('protocol_sha256') != p.sha(protocol_bytes):
        raise ValueError('PROTOCOL_REVIEW')
    raw = p.read(c.PROTOCOL_RAW, 2 * 1024**2, deadline)
    if p.sha(raw) != review.get('raw_sha256') or len(raw) != review.get('raw_size_bytes'):
        raise ValueError('PROTOCOL_RAW')
    return review


def _external_admission(commit, source_sha, protocol_bytes, review, deadline):
    p.private(c, c.EXTERNAL, 'file')
    external = strict_json(p.read(c.EXTERNAL, 256 * 1024, deadline))
    expected = {'tracked_clean': True, 'execution_head': commit,
                'protocol_sha256': p.sha(protocol_bytes), 'source_sha256': source_sha,
                'argv_sha256': p.sha(canonical_json(c.bootstrap(True))),
                'protocol_review_sha256': p.sha(canonical_json(review))}
    if external != expected or external.get('tracked_clean') is not True:
        raise ValueError('EXTERNAL_ADMISSION')
    return p.sha(canonical_json(external))


def _admission(deadline, worker=False):
    _bootstrap_check(deadline)
    protocol_bytes = p.read(c.PROTOCOL, 256 * 1024, deadline)
    protocol = tomllib.loads(protocol_bytes.decode())
    if set(protocol) != {'identity', 'sources', 'reviews'}:
        raise ValueError('PROTOCOL_FIELDS')
    if canonical_json(protocol['identity']) != canonical_json(c.fixed_protocol()):
        raise ValueError('PROTOCOL_CONTRACT')
    source_sha = _source_files(protocol['sources'], deadline)
    review = _review_admission(protocol, protocol_bytes, deadline)
    commit = identity.source_commit(c.ROOT, fs.Budget(deadline))
    external_sha = _external_admission(commit, source_sha, protocol_bytes, review, deadline)
    if not worker and os.path.lexists(c.EVIDENCE):
        raise FileExistsError('ATTEMPT_CONSUMED')
    if worker:
        _private_directory(c.EVIDENCE, deadline)
        p.private(c, c.EVIDENCE / 'consumed', 'file')
        if p.read(c.EVIDENCE / 'consumed', 64, deadline) != b'one attempt; no retry\n':
            raise ValueError('LATCH')
    return {'execution_head': commit, 'source_sha256': source_sha,
            'protocol_sha256': p.sha(protocol_bytes), 'attempt': c.ATTEMPT,
            'external_sha256': external_sha}


def _private_directory(path, deadline):
    with fs.open_absolute(str(path), fs.Budget(deadline)) as fd:
        info = os.fstat(fd)
        if (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (c.UID, c.GID, 0o700):
            raise PermissionError('identity evidence directory differs')
        return info.st_dev, info.st_ino


class _Publisher:
    def __init__(self, deadline):
        self.deadline = deadline
        self.identity = _private_directory(c.EVIDENCE, deadline)
        self.total = 0

    def write(self, name, payload):
        p.check(self.deadline)
        if name not in ('consumed', 'source-admission.json', 'target-observations.json',
                        'report.json', 'controller-final.json'):
            raise ValueError('identity receipt name')
        if len(payload) > c.EVIDENCE_BYTES or self.total + len(payload) > c.EVIDENCE_BYTES:
            raise ValueError('identity evidence cap')
        if _private_directory(c.EVIDENCE, self.deadline) != self.identity:
            raise ValueError('identity evidence root changed')
        self.total += len(payload)  # reserve even if an exclusive write fails partially
        p.exclusive(c, c.EVIDENCE / name, payload, self.deadline)
        if _private_directory(c.EVIDENCE, self.deadline) != self.identity:
            raise ValueError('identity evidence root changed')
