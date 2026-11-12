"""Bounded source/protocol admission, not runtime inventory."""
import hashlib
import os
from pathlib import Path
import stat
import time
import tomllib

from . import rocm_context_fs as fs
from . import rocm_context_identity as identity
from .targets import canonical_json, strict_json


def check(deadline):
    fs.Budget(deadline).check()


def read(path, limit, deadline):
    return identity.bounded_read(Path(path), limit, fs.Budget(deadline))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(c, name, value, deadline):
    payload = canonical_json(value)
    if len(payload) > c.META_CAP:
        raise ValueError('controller receipt cap')
    exclusive(c, c.EVIDENCE / name, payload, deadline)


def exclusive(c, path, payload, deadline):
    """0600 owner-only files, anchored to nofollow validated parents."""
    check(deadline)
    identity.write_exclusive(path.parent, path.name, payload, fs.Budget(deadline))
    # Reuse the accepted0400 writer, then relax only owner write permission. The
    # intermediate mode is stricter than0600; no bytes are exposed to others.
    with fs.open_absolute(str(path.parent), fs.Budget(deadline)) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=parent)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != c.UID or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o400:
                raise ValueError('exclusive controller receipt identity differs')
            os.fchmod(fd, 0o600)
            os.fsync(fd)
        finally:
            os.close(fd)


def private(c, path, kind):
    info = path.lstat()
    if info.st_uid != c.UID or stat.S_IMODE(info.st_mode) != (0o700 if kind == 'directory' else 0o600):
        raise ValueError('private IPC ownership/mode mismatch')
    valid = {'directory': stat.S_ISDIR, 'file': stat.S_ISREG, 'socket': stat.S_ISSOCK, 'fifo': stat.S_ISFIFO}[kind]
    if not valid(info.st_mode) or (kind == 'file' and info.st_nlink != 1):
        raise ValueError('private IPC type/link mismatch')
    return [info.st_dev, info.st_ino, info.st_uid, stat.S_IMODE(info.st_mode)]


def _source_inventory(c, protocol, deadline):
    payload = read(c.ACCEPTED, 65536, deadline)
    pin = protocol['source_manifest']
    if (set(pin) != {'path', 'sha256', 'size_bytes'} or pin['path'] != str(c.ACCEPTED)
            or type(pin['size_bytes']) is not int or pin['size_bytes'] != len(payload)
            or sha(payload) != pin['sha256']):
        raise ValueError('accepted source inventory changed')
    accepted = strict_json(payload)
    if set(accepted) != {'schema_version', 'files'} or accepted['schema_version'] != 1:
        raise ValueError('accepted source inventory schema')
    files = {}
    for entry in accepted['files']:
        path = entry['path']
        if (not isinstance(path, str) or not path.startswith(('rwsp/', 'tests/'))
                or any(part in ('', '.', '..') for part in path.split('/')) or path in files
                or set(entry) != {'path', 'sha256', 'size_bytes', 'git_blob', 'mode'}):
            raise ValueError('accepted source inventory entry')
        files[path] = entry
    if not files or len(files) > 1024:
        raise ValueError('accepted source inventory count')
    return files


def _source_record(c, path, entry, deadline):
    check(deadline)
    data = read(c.ROOT / path, 1024**2, deadline)
    digest = sha(data)
    if digest != entry['sha256'] or len(data) != entry['size_bytes']:
        raise ValueError('source bytes differ')
    blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    if blob != entry['git_blob']:
        raise ValueError('source blob differs')
    info = (c.ROOT / path).lstat()
    mode = '100755' if info.st_mode & 0o111 else '100644'
    if info.st_nlink != 1 or mode != entry['mode']:
        raise ValueError('source mode/link count differs')
    return {'sha256': digest, 'git_blob': blob, 'size_bytes': len(data), 'git_mode': mode}


def source_files(c, protocol, deadline):
    files = _source_inventory(c, protocol, deadline)
    records = {path: _source_record(c, path, entry, deadline) for path, entry in files.items()}
    # Reject unexpected importable files, including native extensions. Existing caches are
    # ignored only because the fixed bootstrap redirects cache reads to a new absent prefix.
    seen = set()
    for prefix in ('rwsp', 'tests'):
        for parent, dirs, names in os.walk(c.ROOT / prefix, followlinks=False):
            check(deadline)
            dirs[:] = [name for name in dirs if name != '__pycache__']
            for name in dirs + names:
                path = Path(parent) / name
                if path.is_symlink():
                    raise ValueError('source tree link')
            for name in names:
                seen.add(str((Path(parent) / name).relative_to(c.ROOT)))
                if len(seen) > 1024:
                    raise ValueError('source entry cap')
    if seen != set(files):
        raise ValueError('unexpected or missing source tree file')
    if os.path.lexists(c.EVIDENCE / 'bytecode-disabled'):
        raise ValueError('bytecode isolation prefix already exists')
    return records


def _code_review(c, protocol, deadline):
    # Check every path before following any protocol-supplied evidence reference.
    reviews = protocol['reviews']
    required = {'supervisor_seal_sha256', 'supervisor_seal_size_bytes', 'supervisor_reviewed_commit'}
    required.update(prefix + suffix for prefix in c.RAW_REVIEWS
                    for suffix in ('_raw_path', '_raw_sha256', '_raw_size_bytes'))
    if not isinstance(reviews, dict) or set(reviews) != required:
        raise ValueError('review pin schema')
    for prefix, fixed in c.RAW_REVIEWS.items():
        if reviews[prefix + '_raw_path'] != fixed:
            raise ValueError('fixed raw review location differs')
    review_payload = read(c.REVIEW, 65536, deadline)
    if (sha(review_payload) != reviews['supervisor_seal_sha256']
            or len(review_payload) != reviews['supervisor_seal_size_bytes']):
        raise ValueError('supervisor review seal mismatch')
    review = strict_json(review_payload)
    if review['status'] != 'GO' or review['reviewed_commit'] != reviews['supervisor_reviewed_commit']:
        raise ValueError('supervisor code not accepted')
    return review, review_payload


def _evidence_reviews(c, protocol, deadline):
    reviews = protocol['reviews']
    for prefix, fixed in c.RAW_REVIEWS.items():
        raw = read(Path(fixed), 2 * 1024**2, deadline)
        if (sha(raw) != reviews[prefix + '_raw_sha256']
                or len(raw) != reviews[prefix + '_raw_size_bytes']):
            raise ValueError('review raw identity mismatch')
    seals = protocol['evidence_seals']
    if set(seals) != set(c.EVIDENCE_SEALS):
        raise ValueError('evidence seal set differs')
    for name, path in c.EVIDENCE_SEALS.items():
        pin = seals[name]
        if set(pin) != {'sha256', 'size_bytes'}:
            raise ValueError('evidence seal pin schema')
        data = read(path, 65536, deadline)
        if sha(data) != pin['sha256'] or len(data) != pin['size_bytes']:
            raise ValueError('evidence seal identity differs')
        seal = strict_json(data)
        status = seal['reviews'][-1]['status'] if name == 'design' else seal.get('status', seal.get('verdict'))
        if status != ('GO_WITH_CONDITIONS' if name == 'design' else 'GO'):
            raise ValueError('evidence seal not accepted')


def admission(c, deadline):
    """The absent frozen protocol/review seal denies execution before any latch."""
    check(deadline)
    if os.geteuid() != c.UID or os.getegid() != c.GID:
        raise PermissionError('controller nonroot account/groups mismatch')
    with fs.open_absolute(str(c.ROOT), fs.Budget(deadline)):
        pass
    payload = read(c.PROTOCOL, 65536, deadline)
    protocol = tomllib.loads(payload.decode())
    if canonical_json(protocol.get('preparation')) != canonical_json(c.fixed_protocol()):
        raise ValueError('frozen preparation contract mismatch')
    review, review_payload = _code_review(c, protocol, deadline)
    records = source_files(c, protocol, deadline)
    if review['source_files'] != records:
        raise ValueError('review source pins differ from full manifest')
    _evidence_reviews(c, protocol, deadline)
    from .rocm_prepare_completion import decode_protocol_omissions
    omissions = decode_protocol_omissions(protocol['omissions'])
    commit = identity.source_commit(c.ROOT, fs.Budget(deadline))
    return {'execution_head': commit, 'protocol_sha256': sha(payload), 'protocol_size_bytes': len(payload),
            'source_sha256': sha(canonical_json(records)), 'source_files': records,
            'review_seal_sha256': sha(review_payload), 'omissions': omissions}
