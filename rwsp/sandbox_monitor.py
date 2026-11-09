"""Trusted unprivileged ExecStopPost evidence collector; never parses candidate data.

This file is executed by absolute path through fixed setpriv, outside the surgeon
namespace. The controller creates its private output directory and fixes the unit,
source hash and argv. No candidate-controlled executable or path is accepted.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import selectors
import subprocess
import time
import sys


COUNTER_KEY_PATTERN = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*')
UNIT_PATTERN = re.compile(r'rwsp-phase2-sandbox-[0-9a-f]{32}\.service')
COUNTERS = ('memory.events', 'pids.events', 'cpu.stat')
LIMITS = ('memory.max', 'memory.swap.max', 'pids.max', 'cpu.max')


SYSCALL_DENYLIST = ('bpf', 'perf_event_open', 'keyctl', 'add_key', 'request_key',
                    'io_uring_setup', 'io_uring_enter', 'io_uring_register', 'userfaultfd',
                    'ptrace', 'process_vm_readv', 'process_vm_writev', 'pidfd_getfd')
SYSCALL_ERROR = 'EPERM'
SYSCALL_ARCHITECTURES = 'native'


def syscall_policy_digest() -> str:
    policy = {'deny': sorted(SYSCALL_DENYLIST), 'error': SYSCALL_ERROR,
              'architectures': SYSCALL_ARCHITECTURES}
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def parse_systemd_policy(raw: str) -> dict:
    """Exact systemd255 show rendering: deny '~', native ABI, errno integer1."""
    fields = {}
    names = {'SystemCallFilter', 'SystemCallArchitectures', 'SystemCallErrorNumber'}
    for line in raw.splitlines():
        name, separator, value = line.partition('=')
        if not separator or name not in names or name in fields:
            raise ValueError('missing, duplicate or unknown syscall property')
        fields[name] = value
    if set(fields) != names:
        raise ValueError('missing syscall property')
    value = fields['SystemCallFilter']
    if not value.startswith('~'):
        raise ValueError('syscall denylist required')
    calls = value[1:].split()
    if len(calls) != len(set(calls)) or set(calls) != set(SYSCALL_DENYLIST):
        raise ValueError('syscall denylist differs from fixed policy')
    if fields['SystemCallArchitectures'] != 'native' or fields['SystemCallErrorNumber'] != '1':
        raise ValueError('syscall architecture or errno differs from fixed policy')
    return {'deny': sorted(calls), 'architectures': 'native', 'errno': 1,
            'policy_sha256': syscall_policy_digest()}


def monitor_seccomp(status: str) -> int:
    if not isinstance(status, str) or len(status) > 4096:
        raise ValueError('invalid or oversized monitor status')
    values = [line.split(':', 1)[1].strip() for line in status.splitlines()
              if line.startswith('Seccomp:')]
    if values != ['2']:
        raise ValueError('monitor seccomp filter mode2 required')
    return 2


def systemd_policy_command(unit: str) -> list[str]:
    """No caller-selected executable, options or unit pattern."""
    if not UNIT_PATTERN.fullmatch(unit):
        raise ValueError('unapproved unit identity')
    return ['/usr/bin/systemctl', 'show', unit, '--property=SystemCallFilter',
            '--property=SystemCallArchitectures', '--property=SystemCallErrorNumber']


def systemd_policy(unit: str) -> dict:
    """One fixed read-only show, bounded to1s/12KiB; always reap its own child."""
    command = systemd_policy_command(unit)
    record = {'status': 'error', 'command': command}
    output = bytearray(); errors = bytearray()
    selector = selectors.DefaultSelector()
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   stdin=subprocess.DEVNULL, env={'PATH': os.defpath, 'LC_ALL': 'C'})
    except BaseException:
        selector.close()
        raise
    try:
        selector.register(process.stdout, selectors.EVENT_READ, output)
        selector.register(process.stderr, selectors.EVENT_READ, errors)
        deadline = time.monotonic() + 1
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('systemctl show deadline exceeded')
            for key, _ in selector.select(timeout=min(.05, remaining)):
                chunk = os.read(key.fileobj.fileno(), 4096)
                if not chunk:
                    selector.unregister(key.fileobj); continue
                budget = 12288 - len(output) - len(errors)
                key.data.extend(chunk[:max(0, budget)])
                if len(chunk) > budget:
                    raise ValueError('systemctl show output exceeds cap')
        record['returncode'] = process.wait(timeout=max(.001, deadline - time.monotonic()))
        if record['returncode'] != 0:
            raise ValueError('systemctl show failed')
        record['status'] = 'ok'
    except Exception as error:
        record.update(error_type=type(error).__name__, error=str(error)[:1000])
    finally:
        if process.poll() is None:
            try:
                process.kill()
            except OSError as error:
                record.update(status='error', error='systemctl kill failed: ' + str(error)[:500])
        try:
            record['returncode'] = process.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            record.update(status='error', error='systemctl child reap unconfirmed')
        selector.close(); process.stdout.close(); process.stderr.close()
        record['stdout'] = output.decode('ascii', errors='replace')
        record['stderr'] = errors.decode('ascii', errors='replace')
    return record


def verify_seccomp(evidence: dict, unit: str) -> dict:
    if (not isinstance(evidence, dict) or evidence.get('monitor_seccomp') != 2
            or type(evidence.get('monitor_seccomp')) is not int):
        raise ValueError('trusted monitor seccomp mode2 required')
    if monitor_seccomp(evidence.get('monitor_status', '')) != 2:
        raise ValueError('trusted monitor status lacks seccomp mode2')
    manager = evidence.get('manager', {})
    if (not isinstance(manager, dict) or manager.get('status') != 'ok'
            or manager.get('returncode') != 0 or type(manager.get('returncode')) is not int):
        raise ValueError('trusted systemctl syscall properties unavailable')
    if manager.get('command') != systemd_policy_command(unit):
        raise ValueError('trusted systemctl unit command mismatch')
    raw = manager.get('stdout')
    if not isinstance(raw, str) or len(raw) > 12288:
        raise ValueError('invalid or oversized syscall property output')
    return parse_systemd_policy(raw)


def bounded_text(path: Path, limit: int = 16384) -> str:
    # procfs/sysfs report zero stat size, so enforce the actual byte-read budget.
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError('evidence must be a regular virtual file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError('evidence exceeds byte cap')
        return data.decode('ascii').strip()
    finally:
        os.close(descriptor)


def counters(text: str) -> dict[str, int]:
    result = {}
    for line in text.splitlines():
        key, value = line.split()
        if key in result or not COUNTER_KEY_PATTERN.fullmatch(key) or not re.fullmatch(r'[0-9]+', value):
            raise ValueError('invalid or duplicate cgroup counter')
        result[key] = int(value)
    return result


def snapshot(group: Path, unit: str, environment: dict) -> dict:
    """Called on the monitor's own cgroup before systemd can garbage-collect it."""
    if not UNIT_PATTERN.fullmatch(unit):
        raise ValueError('unapproved unit identity')
    return {'schema_version': 1, 'unit': unit, 'cgroup': '/system.slice/' + unit,
            'service_result': environment.get('SERVICE_RESULT'),
            'exit_code': environment.get('EXIT_CODE'), 'exit_status': environment.get('EXIT_STATUS'),
            'limits': {name: bounded_text(group / name) for name in LIMITS},
            'counters': {name: counters(bounded_text(group / name)) for name in COUNTERS}}


def write_exclusive(output: Path, record: dict) -> None:
    parent = output.parent
    info = parent.stat()
    if (not output.is_absolute() or parent.resolve() != parent or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError('controller-owned canonical private directory required')
    payload = json.dumps(record, sort_keys=True, allow_nan=False).encode()
    if len(payload) > 32768:
        raise ValueError('monitor record exceeds cap')
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('exclusive regular output required')
        with os.fdopen(descriptor, 'wb', closefd=False) as stream:
            stream.write(payload); stream.flush(); os.fsync(descriptor)
    finally:
        os.close(descriptor)


def collect(unit: str, output: Path) -> dict:
    if not UNIT_PATTERN.fullmatch(unit) or output.name != unit + '.json':
        raise ValueError('unit/output identity mismatch')
    if os.getresuid() != (1001, 1001, 1001) or os.getresgid() != (1004, 1004, 1004) or os.getgroups():
        raise ValueError('monitor privilege drop failed')
    record = {'status': 'error', 'unit': unit, 'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    try:
        membership = bounded_text(Path('/proc/self/cgroup'), 4096)
        expected = '/system.slice/' + unit
        if '0::' + expected not in membership.splitlines():
            raise ValueError('monitor is not in the expected service cgroup')
        record.update(snapshot(Path('/sys/fs/cgroup') / expected.lstrip('/'), unit, dict(os.environ)))
        record['seccomp'] = {'manager': systemd_policy(unit)}
        record['seccomp']['monitor_status'] = bounded_text(Path('/proc/self/status'), 4096)
        record['seccomp']['monitor_seccomp'] = monitor_seccomp(record['seccomp']['monitor_status'])
        record['seccomp']['verified_policy'] = verify_seccomp(record['seccomp'], unit)
        record['status'] = 'ok'
    except Exception as error:
        record.update(error_type=type(error).__name__, error=str(error)[:1000])
    write_exclusive(output, record)
    return record


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('expected fixed unit and controller output path')
    report = collect(sys.argv[1], Path(sys.argv[2]))
    raise SystemExit(0 if report['status'] == 'ok' else 1)
