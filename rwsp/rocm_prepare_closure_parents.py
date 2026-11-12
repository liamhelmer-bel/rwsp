"""Fixed v5 role parents; literal adapter preserves the frozen v4 defaults."""
import os
import stat
import time

from . import rocm_prepare_provenance as p
from .rocm_prepare_binding import _CLOSURE_V5


_REVIEW_NAMES = frozenset(('rocm-closure-v5-protocol-accepted.jsonl',
    'rocm-closure-v5-protocol-accepted.stderr', 'rocm-closure-v5-protocol-accepted-summary.json',
    'diagnostic-v5-root-release.json', 'diagnostic-v5-external-admission.json'))


def _reviews(parent, deadline):
    before = os.stat('reviews', dir_fd=parent, follow_symlinks=False)
    fd = os.open('reviews', p.fs._DIRECTORY, dir_fd=parent)
    try:
        _private(os.fstat(fd))
        if p.fs.identity(before) != p.fs.identity(os.fstat(fd)):
            raise ValueError('review directory changed while opening')
        with os.scandir(fd) as entries:
            for item in entries:
                p.check(deadline)
                if item.name not in _REVIEW_NAMES:
                    raise ValueError('unexpected prelaunch review entry')
                info = item.stat(follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != _CLOSURE_V5.UID
                        or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                    raise PermissionError('private prelaunch review identity differs')
        after = os.stat('reviews', dir_fd=parent, follow_symlinks=False)
        if p.fs.identity(os.fstat(fd)) != p.fs.identity(after):
            raise ValueError('review directory changed during admission')
    finally:
        os.close(fd)


def _private(info):
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != _CLOSURE_V5.UID
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise PermissionError('fixed role parent type/owner/mode differs')


def _contents(fd, name, create, deadline):
    with os.scandir(fd) as entries:
        for item in entries:
            p.check(deadline)
            if create or name != 'runs' or item.name != 'reviews':
                raise ValueError('unexpected role parent content')
            _private(item.stat(follow_symlinks=False))
            _reviews(fd, deadline)


def _parents(deadline, create=False):
    c = _CLOSURE_V5
    if os.geteuid() != c.UID or os.getegid() != c.GID:
        raise PermissionError('fixed setup account differs')
    with p.fs.open_absolute(str(c.ROOT), p.fs.Budget(deadline)) as root:
        for name in ('runs', 'artifacts'):
            p.check(deadline)
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=root)
                except FileExistsError:
                    pass
            before = os.stat(name, dir_fd=root, follow_symlinks=False)
            _private(before)
            fd = os.open(name, p.fs._DIRECTORY, dir_fd=root)
            try:
                _private(os.fstat(fd))
                if p.fs.identity(os.fstat(fd)) != p.fs.identity(before):
                    raise ValueError('fixed role parent changed while opening')
                _contents(fd, name, create, deadline)
                after = os.stat(name, dir_fd=root, follow_symlinks=False)
                if p.fs.identity(os.fstat(fd)) != p.fs.identity(after):
                    raise ValueError('fixed role parent changed during admission')
            finally:
                os.close(fd)


def setup():
    """Explicit pre-freeze only; no execution ROOT creation and no replacements."""
    _parents(time.monotonic() + 30.0, create=True)


def admit(deadline):
    _parents(deadline)
