"""Bounded source/protocol admission, not runtime inventory."""
import hashlib
import os
from pathlib import Path
import stat
import time
import tomllib

from . import rocm_prepare_contract as c
from . import rocm_context_fs as fs
from . import rocm_context_identity as identity
from .targets import canonical_json, strict_json


def check(deadline):
    fs.Budget(deadline).check()


def read(path, limit, deadline):
    return identity.bounded_read(Path(path), limit, fs.Budget(deadline))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(name, value, deadline):
    payload = canonical_json(value)
    if len(payload) > c.META_CAP:
        raise ValueError('controller receipt cap')
    exclusive(c.EVIDENCE / name, payload, deadline)


def exclusive(path, payload, deadline):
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


def private(path, kind):
    info = path.lstat()
    if info.st_uid != c.UID or stat.S_IMODE(info.st_mode) != (0o700 if kind == 'directory' else 0o600):
        raise ValueError('private IPC ownership/mode mismatch')
    valid = {'directory': stat.S_ISDIR, 'file': stat.S_ISREG, 'socket': stat.S_ISSOCK, 'fifo': stat.S_ISFIFO}[kind]
    if not valid(info.st_mode) or (kind == 'file' and info.st_nlink != 1):
        raise ValueError('private IPC type/link mismatch')
    return [info.st_dev, info.st_ino, info.st_uid, stat.S_IMODE(info.st_mode)]


def source_files(protocol, deadline):
    payload = read(c.ACCEPTED, 65536, deadline)
    if sha(payload) != c.ACCEPTED_SHA:
        raise ValueError('accepted source inventory changed')
    accepted = strict_json(payload)['files']
    additions = protocol['supervisor_sources']
    if set(additions) != set(c.ADDITIONS):
        raise ValueError('missing/unexpected supervisor source')
    files = {entry['path']: entry for entry in accepted}
    files.update({path: {'sha256': digest} for path, digest in additions.items()})
    records = {}
    for path, entry in files.items():
        check(deadline)
        data = read(c.ROOT / path, 1024**2, deadline)
        digest = sha(data)
        if digest != entry['sha256'] or ('size_bytes' in entry and len(data) != entry['size_bytes']):
            raise ValueError('source bytes differ: ' + path)
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if 'git_blob' in entry and blob != entry['git_blob']:
            raise ValueError('source blob differs')
        info = (c.ROOT / path).lstat()
        mode = '100755' if info.st_mode & 0o111 else '100644'
        if info.st_nlink != 1 or mode != entry.get('mode', '100644'):
            raise ValueError('source mode/link count differs')
        records[path] = {'sha256': digest, 'git_blob': blob, 'size_bytes': len(data), 'git_mode': mode}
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


def admission(deadline):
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
    review_payload = read(c.REVIEW, 65536, deadline)
    reviews = protocol['reviews']
    if sha(review_payload) != reviews['supervisor_seal_sha256']:
        raise ValueError('supervisor review seal mismatch')
    review = strict_json(review_payload)
    if review['status'] != 'GO' or review['reviewed_commit'] != reviews['supervisor_reviewed_commit']:
        raise ValueError('supervisor code not accepted')
    records = source_files(protocol, deadline)
    if review['source_sha256'] != protocol['supervisor_sources']:
        raise ValueError('review source pins differ from protocol')
    # Hash only bounded review evidence, never installed model/runtime contents.
    for prefix in ('packager', 'supervisor', 'design'):
        if sha(read(Path(reviews[prefix + '_raw_path']), 2 * 1024**2, deadline)) != reviews[prefix + '_raw_sha256']:
            raise ValueError('review raw identity mismatch')
    commit = identity.source_commit(c.ROOT, fs.Budget(deadline))
    return {'execution_head': commit, 'protocol_sha256': sha(payload), 'protocol_size_bytes': len(payload),
            'source_sha256': sha(canonical_json(records)), 'source_files': records,
            'review_seal_sha256': sha(review_payload)}
