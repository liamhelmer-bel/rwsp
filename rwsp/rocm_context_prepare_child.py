"""Fixed nonroot service entry: no API work before verified controller release."""
import os
from pathlib import Path
import resource
import socket
import time

from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc
from .targets import strict_json


def _limits():
    return {name: list(resource.getrlimit(value)) for name, value in (
        ('as', resource.RLIMIT_AS), ('cpu', resource.RLIMIT_CPU),
        ('fsize', resource.RLIMIT_FSIZE), ('core', resource.RLIMIT_CORE))}


def _socket_check(c, expected):
    if p.private(c, c.EVIDENCE / 'admission.sock', 'socket') != expected:
        raise ValueError('controller socket identity changed')


def _main(c):
    from .rocm_prepare_binding import _require
    _require(c)
    if Path(__file__) != c.ROOT / 'rwsp/rocm_context_prepare_child.py':
        raise PermissionError('child module location differs')
    if os.geteuid() != c.UID or os.getegid() != c.GID:
        raise PermissionError('child nonroot identity mismatch')
    # Fixed bootstrap prevents adjacent pycache reads before this module is imported.
    import sys
    if (sys.pycache_prefix != str(c.EVIDENCE / 'bytecode-disabled') or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode or len(sys.argv) != 1
            or sys.executable != str(c.INTERPRETER)):
        raise PermissionError('child bootstrap differs')
    started = getattr(sys, '_rwsp_prepare_started', None)
    if type(started) is not float or not 0 <= time.monotonic() - started < c.MAIN_SECONDS:
        raise PermissionError('fixed child clock missing or expired')
    deadline = started + c.MAIN_SECONDS
    p.private(c, c.EVIDENCE, 'directory')
    for name in ('admission-identity.json', 'socket-identity.json', 'admission-nonce'):
        p.private(c, c.EVIDENCE / name, 'file')
    admission = strict_json(p.read(c.EVIDENCE / 'admission-identity.json', 256 * 1024, deadline))
    deadline = min(deadline, admission['main_deadline'])
    nonce = p.read(c.EVIDENCE / 'admission-nonce', 64, deadline).decode()
    if len(nonce) != 64 or any(char not in '0123456789abcdef' for char in nonce):
        raise ValueError('invalid admission nonce')
    accepted = p.admission(c, deadline)
    if p.canonical_json(accepted) != p.canonical_json(admission['source_admission']):
        raise ValueError('child independent source admission differs')
    expected = strict_json(p.read(c.EVIDENCE / 'socket-identity.json', 1024, deadline))
    fifo = admission['fifo']
    ipc.redirect_logs(c, fifo)
    with p.fs.open_absolute(str(c.EVIDENCE), p.fs.Budget(deadline)) as directory:
        os.fchdir(directory)
    _socket_check(c, expected)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(max(.001, min(1, deadline - time.monotonic())))
        sock.connect('admission.sock')
        _socket_check(c, expected)
        controller = admission['controller']
        if ipc.peer(sock) != [controller['pid'], c.UID, c.GID] or ipc.process_identity(controller['pid'])['start'] != controller['start']:
            raise ValueError('controller peer credentials/start mismatch')
        from . import rocm_container_bundle as bundle
        me = ipc.process_identity(os.getpid())
        hello = {'nonce': nonce, 'pid': os.getpid(), 'start': me['start'], 'uid': os.geteuid(),
                 'gid': os.getegid(), 'groups': sorted(os.getgroups()), 'cgroup': ipc.cgroup_of(os.getpid()),
                 'limits': _limits(), 'module': bundle.__file__, 'source_sha256': accepted['source_sha256'],
                 'protocol_sha256': accepted['protocol_sha256']}
        ipc.send(sock, hello, deadline)
        release = ipc.receive(sock, deadline)
        _socket_check(c, expected)
        if ipc.peer(sock) != [controller['pid'], c.UID, c.GID] or ipc.process_identity(controller['pid'])['start'] != controller['start']:
            raise ValueError('controller peer changed before release')
        if p.canonical_json(release) != p.canonical_json({'nonce': nonce, 'release': True}):
            raise ValueError('invalid controller release')
        # One message only; reject queued duplicate release before entering API.
        sock.setblocking(False)
        try:
            extra = sock.recv(1, socket.MSG_PEEK)
        except BlockingIOError:
            extra = b''
        if extra:
            raise ValueError('duplicate release')
        p.check(deadline)
        from .rocm_prepare_binding import _CLOSURE_V5
        if c is _CLOSURE_V5:
            from . import rocm_closure_diagnostic as diagnostic
            with diagnostic.scope():
                bundle.prepare_runtime_context(c.ATTEMPT)
        else:
            bundle.prepare_runtime_context(c.ATTEMPT)
    finally:
        sock.close()


def main():
    raise PermissionError("legacy preparation entry permanently refused")
