"""Private fixed-target adapter; only a module-internal mock seam exists in tests."""
import hashlib
import os
import stat
import time

from . import rocm_image_identity_contract as c


class _Refusal(Exception):
    """Only closed reasons leave this module; operating-system text never does."""


def _metadata(info):
    return {name: int(getattr(info, 'st_' + name)) for name in
            ('mode', 'dev', 'ino', 'uid', 'gid', 'nlink', 'size', 'mtime_ns', 'ctime_ns')}


def _trusted(info, directory):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode):
        raise _Refusal('TYPE')
    # Literal review predicate; neither environment nor protocol supplies this policy.
    if info.st_uid not in (0, 1001) or info.st_mode & 0o022:
        raise _Refusal('OWNERSHIP')


class _Target:
    def __init__(self, deadline):
        self.deadline = deadline
        self.opens = self.stats = self.bytes = self.sentinels = 0
        self.fds = []
        self.fd_roles = {}
        self.ancestors = []
        self.cleanup_failures = []
        self.observations = [{'index': index, 'state': 'not_attempted', 'reason': 'NONE',
                              'before': None, 'after': None, 'ancestors': [],
                              'ancestor_after': [], 'names': []} for index in (0, 1)]

    def _check(self):
        if time.monotonic() >= self.deadline:
            raise _Refusal('DEADLINE')

    def _open(self, name, flags, parent=None):
        self._check()
        if self.opens >= 6:
            raise _Refusal('OPEN_CAP')
        self.opens += 1
        fd = os.open(name, flags, dir_fd=parent)
        self.fds.append(fd)  # own even if the post-syscall deadline check refuses
        self.fd_roles[fd] = 'ANCESTOR_CLOSE' if flags & os.O_DIRECTORY else 'TARGET_CLOSE'
        self._check()
        return fd

    def _stat(self, fd, name=None):
        self._check()
        if self.stats >= 32:
            raise _Refusal('STAT_CAP')
        self.stats += 1
        result = os.fstat(fd) if name is None else os.stat(name, dir_fd=fd, follow_symlinks=False)
        self._check()
        return result

    def _read(self, fd, size, sentinel=False):
        while True:
            self._check()
            try:
                data = os.read(fd, size)
            except InterruptedError:
                continue
            self._check()
            if not sentinel:
                self.bytes += len(data)
                if self.bytes > 256 * 1024**2:
                    raise _Refusal('BYTE_CAP')
            return data

    def _ancestors(self):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        parent = None
        for name in ('/', 'opt', 'podman5', 'bin'):
            fd = self._open(name, flags, parent)
            info = self._stat(fd)
            _trusted(info, True)
            self.ancestors.append((fd, _metadata(info)))
            parent = fd

    def _stable(self, fd, before, index):
        observed = self.observations[index]
        after = _metadata(self._stat(fd))
        observed['after'] = after
        if after != before:
            raise _Refusal('FILE_CHANGED')
        for ancestor, expected in self.ancestors:
            actual = _metadata(self._stat(ancestor))
            observed['ancestor_after'].append(actual)
            if actual != expected:
                raise _Refusal('ANCESTOR_CHANGED')
        for offset, child in enumerate(('opt', 'podman5', 'bin')):
            named = _metadata(self._stat(self.ancestors[offset][0], child))
            observed['names'].append(named)
            if named != self.ancestors[offset + 1][1]:
                raise _Refusal('NAME_CHANGED')
        named = _metadata(self._stat(self.ancestors[-1][0], ('podman', 'crun')[index]))
        observed['names'].append(named)
        if named != after:
            raise _Refusal('NAME_CHANGED')
        return after

    def _close(self, fd, reason):
        try:
            os.close(fd)
        except OSError:
            self.cleanup_failures.append(reason)
        # A failed close has uncertain disposition. Never retry a possibly reused fd.
        self.fds.remove(fd)
        del self.fd_roles[fd]

    def _hash(self, fd, size):
        digest = hashlib.sha256()
        magic = bytearray()
        while len(magic) < 4:
            part = self._read(fd, 4 - len(magic))
            if not part:
                raise _Refusal('TRUNCATED')
            magic.extend(part)
        if magic != b'\x7fELF':
            raise _Refusal('ELF')
        digest.update(magic)
        left = size - 4
        while left:
            part = self._read(fd, min(left, 65536))
            if not part:
                raise _Refusal('TRUNCATED')
            digest.update(part)
            left -= len(part)
        self.sentinels += 1
        if self.sentinels > 2:
            raise _Refusal('SENTINEL_CAP')
        if self._read(fd, 1, sentinel=True):
            raise _Refusal('GREW')
        return digest.hexdigest()

    def _file(self, index):
        name = ('podman', 'crun')[index]
        observed = self.observations[index]
        observed.update(state='attempted', ancestors=[metadata for _, metadata in self.ancestors])
        fd = self._open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                        self.ancestors[-1][0])
        try:
            info = self._stat(fd)
            before = _metadata(info)
            observed['before'] = before
            _trusted(info, False)
            if info.st_size < 4 or info.st_size > 128 * 1024**2:
                raise _Refusal('SIZE')
            if self.bytes + info.st_size > 256 * 1024**2:
                raise _Refusal('BYTE_CAP')
            digest = self._hash(fd, info.st_size)
            after = self._stable(fd, before, index)
            observed['state'] = 'complete'
            return {'index': index, 'sha256': digest, 'bytes': info.st_size,
                    'before': before, 'after': after,
                    'ancestors': [metadata for _, metadata in self.ancestors]}
        finally:
            self._close(fd, 'TARGET_CLOSE')

    def run(self):
        rows = []
        reason = 'NONE'
        attempted = 0
        try:
            self._ancestors()
            for index in (0, 1):
                attempted += 1
                rows.append(self._file(index))
                if self.cleanup_failures:
                    raise _Refusal('CLEANUP')
        except _Refusal as error:
            reason = error.args[0]
        except OSError:
            reason = 'IO'
        finally:
            for fd in reversed(tuple(self.fds)):
                self._close(fd, self.fd_roles[fd])
        if reason == 'NONE' and self.cleanup_failures:
            reason = 'CLEANUP'
        if reason != 'NONE':
            if attempted:
                self.observations[attempted - 1].update(state='incomplete', reason=reason)
            rows = []  # no accepted digest from an incomplete attempt
        # Per-target state describes completed observations, never global digest
        # acceptance: any incomplete run has no accepted rows, including earlier files.
        return {'status': 'complete' if reason == 'NONE' else 'incomplete',
                'reason': reason, 'rows': rows, 'observations': self.observations,
                'cleanup_failures': self.cleanup_failures, 'attempted': attempted,
                'not_attempted': 2 - attempted, 'target_opens': self.opens,
                'target_stats': self.stats, 'bytes_read': self.bytes,
                'sentinel_requests': self.sentinels,
                'atomic_snapshot': False, 'atime_may_change': True}
