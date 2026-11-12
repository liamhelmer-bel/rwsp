"""Small bounded metadata and exclusive durable receipts for offline preparation."""
import hashlib
import json
import os
import re
from pathlib import Path

from . import rocm_context_fs as fs
from .targets import strict_json


def bounded_read(path, limit, budget):
    path = Path(path)
    with fs.open_absolute(str(path.parent), budget) as root, fs.regular_fd(root, path.name, budget) as fd:
        before = fs.identity(os.fstat(fd))
        if before[2] > limit:
            raise ValueError('bounded metadata file exceeds limit')
        value = bytearray()
        while True:
            budget.check()
            block = os.read(fd, min(fs._CHUNK, limit + 1 - len(value)))
            if not block:
                break
            value.extend(block)
            if len(value) > limit:
                raise ValueError('bounded metadata grew beyond limit')
        if len(value) != before[2] or fs.identity(os.fstat(fd)) != before:
            raise ValueError('metadata changed while reading')
        return bytes(value)


def json_bytes(value, budget, limit=None):
    limit = fs._MAX_MANIFEST if limit is None else limit
    result = bytearray()
    encoder = json.JSONEncoder(sort_keys=True, separators=(',', ':'), allow_nan=False)
    for part in encoder.iterencode(value):
        budget.check()
        block = part.encode('utf-8')
        if len(result) + len(block) > limit:
            raise ValueError('canonical manifest exceeds metadata budget')
        result.extend(block)
    return bytes(result)


def write_exclusive(root, name, value, budget):
    """Write an exclusive receipt and fsync its bytes and containing directory."""
    budget.check()
    with fs.open_absolute(str(root), budget) as directory:
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o400, dir_fd=directory)
        try:
            view = memoryview(value)
            while view:
                budget.check()
                count = os.write(fd, view[:fs._CHUNK])
                if not count:
                    raise OSError('short receipt write')
                view = view[count:]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(directory)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def source_commit(root, budget):
    """Read local Git identity without a child; code cleanliness is an external gate."""
    pointer = bounded_read(root / '.git', 4096, budget).decode().strip()
    if not pointer.startswith('gitdir: '):
        raise ValueError('expected isolated worktree Git pointer')
    gitdir = Path(pointer[8:])
    if not gitdir.is_absolute():
        gitdir = root / gitdir
    head = bounded_read(gitdir / 'HEAD', 4096, budget).decode().strip()
    if re.fullmatch('[0-9a-f]{40}', head):
        return head
    if not re.fullmatch(r'ref: refs/heads/[A-Za-z0-9._/-]+', head) or '..' in head:
        raise ValueError('unsupported worktree HEAD')
    common = bounded_read(gitdir / 'commondir', 4096, budget).decode().strip()
    common = Path(os.path.abspath(gitdir / common))
    reference = head[5:]
    try:
        commit = bounded_read(common / reference, 128, budget).decode().strip()
    except FileNotFoundError:
        packed = bounded_read(common / 'packed-refs', 1024 * 1024, budget).decode().splitlines()
        matches = [line.split(' ')[0] for line in packed if line.endswith(' ' + reference)]
        if len(matches) != 1:
            raise ValueError('worktree HEAD ref missing or ambiguous')
        commit = matches[0]
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('invalid worktree source commit')
    return commit
