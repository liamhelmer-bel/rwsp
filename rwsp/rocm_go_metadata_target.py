"""Fixed two-target same-buffer adapter; no public path or I/O injection."""
import hashlib
import os

from .rocm_image_identity_target import _Target as _IdentityTarget, _Refusal, _metadata, _trusted
from .rocm_go_buildinfo import parse_go_buildinfo

# Historical observations only. No new identity or provenance is asserted here.
_PINS = ((46220176, '89825bd632546a9b70a7fdaed4ca929c5cfe405616ea1a0e8e0e1df491127b9c'),
         (4032416, '470318b2163fef4e93a09feb28da0157fba05144d444a08d71d6ba268739990c'))


class _Target(_IdentityTarget):
    """Reuse the accepted6-open/24-stat ancestry and closure contract unchanged."""
    def _read(self, fd, size, sentinel=False):
        while True:
            self._check()
            try:
                data = os.read(fd, size)
            except InterruptedError:
                continue
            if not sentinel:
                self.bytes += len(data)
                if self.bytes > 50252592:
                    raise _Refusal('BYTE_CAP')
            self._check()
            return data

    def _snapshot(self, fd, size, expected):
        digest = hashlib.sha256()
        snapshot = bytearray(size)
        view = memoryview(snapshot)
        position = 0
        while position < size:
            part = self._read(fd, min(size - position, 65536))
            if not part:
                raise _Refusal('TRUNCATED')
            view[position:position + len(part)] = part
            digest.update(view[position:position + len(part)])
            position += len(part)
        self.sentinels += 1
        if self.sentinels > 2:
            raise _Refusal('SENTINEL_CAP')
        if self._read(fd, 1, sentinel=True):
            raise _Refusal('GREW')
        if digest.hexdigest() != expected:
            raise _Refusal('HASH')
        return snapshot

    def _file(self, index):
        observed = self.observations[index]
        observed.update(state='attempted', ancestors=[metadata for _, metadata in self.ancestors])
        fd = self._open(('podman', 'crun')[index],
                        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                        self.ancestors[-1][0])
        try:
            info = self._stat(fd)
            before = _metadata(info)
            observed['before'] = before
            _trusted(info, False)
            size, expected = _PINS[index]
            if info.st_size != size:
                raise _Refusal('SIZE')
            snapshot = self._snapshot(fd, size, expected)
            self._stable(fd, before, index)
            self._check()
            # This exact buffer was streamed and hashed; never reopen for parsing.
            row = parse_go_buildinfo(memoryview(snapshot), index)
            del snapshot
            self._check()
            observed['state'] = 'complete'
            return row
        finally:
            self._close(fd, 'TARGET_CLOSE')
