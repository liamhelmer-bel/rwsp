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
import sys


COUNTER_KEY_PATTERN = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*')
UNIT_PATTERN = re.compile(r'rwsp-phase2-sandbox-[0-9a-f]{32}\.service')
COUNTERS = ('memory.events', 'pids.events', 'cpu.stat')
LIMITS = ('memory.max', 'memory.swap.max', 'pids.max', 'cpu.max')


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
