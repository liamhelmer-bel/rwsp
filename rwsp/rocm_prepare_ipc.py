"""Fixed private FIFO/socket admission, bounded framed JSON and process identities."""
import fcntl
import os
from pathlib import Path
import select
import socket
import stat
import struct
import time

from . import rocm_prepare_provenance as p
from .targets import canonical_json, strict_json


def pseudo(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        value = os.read(fd, limit + 1)
        if len(value) > limit:
            raise ValueError('proc/cgroup read cap')
        return value.decode()
    finally:
        os.close(fd)


def process_identity(pid):
    text = pseudo(Path('/proc') / str(pid) / 'stat', 8192)
    fields = text.rsplit(') ', 1)[1].split()
    return {'pid': pid, 'ppid': int(fields[1]), 'start': int(fields[19]), 'state': fields[0]}


def cgroup_of(pid):
    rows = pseudo(Path('/proc') / str(pid) / 'cgroup').splitlines()
    if len(rows) != 1 or not rows[0].startswith('0::'):
        raise ValueError('missing unified process cgroup')
    return rows[0][3:]



def process_groups(pid):
    rows = pseudo(Path('/proc') / str(pid) / 'status').splitlines()
    values = [row.partition(':')[2].split() for row in rows if row.startswith('Groups:')]
    if len(values) != 1 or any(not item.isdecimal() for item in values[0]):
        raise ValueError('unreadable process groups')
    return sorted(map(int, values[0]))


def peer(sock):
    return list(struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)))


def send(sock, value, deadline):
    data = canonical_json(value) + b'\n'
    if len(data) > 65536:
        raise ValueError('handshake message cap')
    view = memoryview(data)
    sock.setblocking(False)
    while view:
        p.check(deadline)
        if not select.select([], [sock], [], min(.05, max(0, deadline - time.monotonic())))[1]:
            continue
        try:
            count = sock.send(view)
        except BlockingIOError:
            continue
        if not count:
            raise ValueError('handshake closed while sending')
        view = view[count:]


def receive(sock, deadline, drain=lambda: None):
    data = bytearray()
    sock.setblocking(False)
    while True:
        p.check(deadline)
        drain()
        if not select.select([sock], [], [], min(.05, max(0, deadline - time.monotonic())))[0]:
            continue
        try:
            block = sock.recv(min(4096, 65537 - len(data)))
        except BlockingIOError:
            continue
        if not block:
            raise ValueError('handshake closed before message')
        data.extend(block)
        if len(data) > 65536:
            raise ValueError('handshake message cap')
        if b'\n' in data:
            if not data.endswith(b'\n') or data.count(b'\n') != 1:
                raise ValueError('duplicate/trailing handshake message')
            value = strict_json(bytes(data[:-1]))
            if not isinstance(value, dict) or canonical_json(value) + b'\n' != data:
                raise ValueError('noncanonical handshake')
            return value


class Logs:
    """EOF before a writer arrives is harmless; service state determines completion."""
    def __init__(self, c):
        self.c = c
        self.readers = {}
        self.sizes = {'stdout': 0, 'stderr': 0}
        for name in self.sizes:
            path = self.c.EVIDENCE / (name + '.fifo')
            os.mkfifo(path, 0o600)
            p.private(self.c, path, 'fifo')
            reader = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            output = os.open(self.c.EVIDENCE / (name + '.log'), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            self.readers[name] = (reader, output)

    def drain(self):
        for name, (reader, output) in self.readers.items():
            # A malicious/failing writer cannot starve other work through an endless drain.
            for _ in range(16):
                try:
                    data = os.read(reader, 65536)
                except BlockingIOError:
                    break
                if not data:
                    break
                self.sizes[name] += len(data)
                if self.sizes[name] > self.c.LOG_CAP:
                    raise ValueError('child log overflow')
                view = memoryview(b'child output redacted\n')
                while view:
                    view = view[os.write(output, view):]

    def close(self):
        for reader, output in self.readers.values():
            os.close(reader)
            os.close(output)
        self.readers.clear()


def redirect_logs(c, expected):
    for target, name in ((1, 'stdout'), (2, 'stderr')):
        path = c.EVIDENCE / (name + '.fifo')
        if p.private(c, path, 'fifo') != expected[name]:
            raise ValueError('FIFO path identity mismatch')
        fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info = os.fstat(fd)
            actual = [info.st_dev, info.st_ino, info.st_uid, stat.S_IMODE(info.st_mode)]
            if actual != expected[name] or not stat.S_ISFIFO(info.st_mode):
                raise ValueError('opened FIFO identity mismatch')
            fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) & ~os.O_NONBLOCK)
            if fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_NONBLOCK:
                raise ValueError('FIFO remains nonblocking')
            os.dup2(fd, target)
        finally:
            os.close(fd)


def setup_socket(c, deadline):
    p.private(c, c.EVIDENCE, 'directory')
    # All later paths are absolute. Dedicated processes only; never a library thread.
    with p.fs.open_absolute(str(c.EVIDENCE), p.fs.Budget(deadline)) as directory:
        os.fchdir(directory)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind('admission.sock')
        os.chmod('admission.sock', 0o600)
        server.listen(1)
        server.setblocking(False)
        p.write(c, 'socket-identity.json', p.private(c, c.EVIDENCE / 'admission.sock', 'socket'), deadline)
        return server
    except BaseException:
        server.close()
        raise
