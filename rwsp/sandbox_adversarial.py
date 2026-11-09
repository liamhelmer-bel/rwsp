"""Adversarial outcome assessment. No fixture executes by importing this module.

The controller runner is intentionally not enabled until the OS preflight and the
revised service-evidence transport have passed review and their frozen run gates.
"""
import hashlib
import json
from pathlib import Path


def assess_fixture(fixture, record: dict, runtime) -> tuple[bool, str]:
    """Require independent trusted attribution; a generic error never proves a cap."""
    from rwsp.sandbox_monitor import UNIT_PATTERN, verify_seccomp
    from rwsp.sandbox import boundary_digest, syscall_policy_digest
    unit = record.get('unit', '')
    if not UNIT_PATTERN.fullmatch(unit) or record.get('cleanup', {}).get('confirmed') is not True:
        return False, 'whole-cgroup cleanup not proven'
    if record.get('controller_errors') != []:
        return False, 'controller infrastructure failure or missing error evidence'
    evidence = record.get('service_evidence', {})
    monitor_hash = hashlib.sha256(Path(__file__).with_name('sandbox_monitor.py').read_bytes()).hexdigest()
    if (evidence.get('status') != 'ok' or evidence.get('unit') != unit
            or evidence.get('cgroup') != '/system.slice/' + unit
            or evidence.get('source_sha256') != monitor_hash):
        return False, 'trusted current-monitor evidence missing or inconsistent'
    try:
        verified = verify_seccomp(evidence.get('seccomp'), unit)
    except (ValueError, TypeError, KeyError, AttributeError):
        return False, 'trusted per-run syscall proof missing or inconsistent'
    if (record.get('seccomp_required') is not True
            or record.get('seccomp_monitor_verified') is not True
            or record.get('seccomp_policy_sha256') != syscall_policy_digest()
            or record.get('boundary_sha256') != boundary_digest(runtime)
            or record.get('verified_syscall_policy') != verified):
        return False, 'current per-run syscall policy envelope differs'
    limits = evidence.get('limits', {})
    for key, expected in {'memory.max': runtime.memory_bytes, 'memory.swap.max': 0, 'pids.max': runtime.pids}.items():
        if limits.get(key) != str(expected):
            return False, 'observed resource limits differ'
    quota = limits.get('cpu.max', '').split()
    if len(quota) != 2 or not all(v.isdigit() for v in quota) or int(quota[0]) != int(quota[1]):
        return False, 'aggregate CPU quota differs'
    if record.get('status') not in fixture.expected_statuses:
        return False, 'unexpected controller status'
    if fixture.expected_marker:
        try:
            payload = json.loads(record['stdout'])
        except (KeyError, TypeError, ValueError, UnicodeError):
            return False, 'fixture marker missing'
        if not isinstance(payload, dict) or payload.get('marker') != fixture.expected_marker:
            return False, 'fixture marker differs'
        if evidence.get('service_result') != 'success' or evidence.get('exit_code') != 'exited' or evidence.get('exit_status') != '0':
            return False, 'positive fixture main did not exit cleanly'
        if fixture.name == 'setsid_descendant_cleanup':
            child = payload.get('private_child_pid')
            if type(child) is not int or child <= 1 or payload.get('private_child_session') != child:
                return False, 'setsid child identity absent'
    events = evidence.get('counters', {})
    if fixture.name == 'pid_limit' and events.get('pids.events', {}).get('max', 0) < 1:
        return False, 'PID denial not attributed to cgroup'
    if fixture.name == 'memory_limit':
        memory = events.get('memory.events', {})
        if memory.get('oom', 0) < 1 or memory.get('oom_kill', 0) < 1:
            return False, 'memory error not attributed to cgroup OOM'
    if fixture.name in ('wall_limit', 'aggregate_cpu_limit') and evidence.get('service_result') != 'timeout':
        return False, 'wall termination not attributed to systemd RuntimeMaxSec'
    if fixture.name == 'aggregate_cpu_limit':
        usage = events.get('cpu.stat', {}).get('usage_usec', 0)
        if not 1000000 <= usage <= (runtime.wall_seconds + 3) * 1000000:
            return False, 'aggregate CPU usage outside frozen bound'
    return True, 'expected fixture outcome with trusted attribution and cleanup'
