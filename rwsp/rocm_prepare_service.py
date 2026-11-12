"""One system-manager service, identity before every mutation, independent task proof."""
import os
from pathlib import Path
import re
import time

from .rocm_prepare_environment import failure_category
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc

_COUNTERS = {'CPUUsageNSec': 'cpu_usage_nsec', 'MemoryPeak': 'memory_peak_bytes',
             'IOReadBytes': 'io_read_bytes', 'IOWriteBytes': 'io_write_bytes', 'TasksCurrent': 'tasks_current'}
_BASE = {'Id', 'LoadState', 'ActiveState', 'SubState', 'ControlGroup', 'InvocationID',
         'MainPID', 'ExecMainPID', 'ExecMainStartTimestampMonotonic', 'ExecMainCode',
         'ExecMainStatus', 'Result', *_COUNTERS}
def _effective(c):
    values = {key: value for key, value in c.PROPERTIES.items()
              if key not in ('LimitAS', 'LimitCPU', 'LimitFSIZE', 'RuntimeMaxSec', 'TimeoutStopSec')}
    values.update(LimitAS='2147483648', LimitASSoft='2147483648', LimitCPU='600', LimitCPUSoft='600',
                  LimitFSIZE='3221225472', LimitFSIZESoft='3221225472', RuntimeMaxUSec='10min', TimeoutStopUSec='10s')
    return values


def parse_show(c, data):
    result = {}
    for line in data.decode().splitlines():
        key, sep, value = line.partition('=')
        if not sep:
            raise ValueError('malformed service show')
        if key not in (_BASE | set(_effective(c))):
            continue  # --all returns unrelated properties; only fixed allowlist retained.
        if key in result:
            raise ValueError('duplicate service show property')
        result[key] = value
    return result


def _safe_raw(c, raw):
    expected = {**_effective(c), 'Id': c.UNIT, 'Description': c.DESCRIPTION}
    enums = {'LoadState': {'loaded', 'not-found'}, 'ActiveState': {'active', 'inactive', 'failed', 'activating', 'deactivating'},
             'SubState': {'running', 'exited', 'failed', 'dead', 'start', 'stop', 'stop-sigterm', 'stop-sigkill'},
             'Result': {'success', 'exit-code', 'signal', 'core-dump', 'timeout', 'resources', 'protocol', 'start-limit-hit'}}
    result = {}
    for key, value in raw.items():
        valid = isinstance(value, str) and (value == expected.get(key) or value in enums.get(key, set()))
        if key == 'ControlGroup':
            valid = value in (c.CGROUP, '')
        if key == 'InvocationID':
            valid = isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value) is not None
        if key in _COUNTERS or key in ('MainPID', 'ExecMainPID', 'ExecMainStartTimestampMonotonic', 'ExecMainCode', 'ExecMainStatus'):
            valid = isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 20
        if key in _BASE | set(expected):
            result[key] = value if valid else None
    return result


def counters(c, raw):
    result = {'raw': _safe_raw(c, raw), 'missing': {}, 'scope': 'service counters; manager CPU unknown'}
    for key, name in _COUNTERS.items():
        value = raw.get(key)
        valid = isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 20
        number = int(value) if valid else None
        if number is None or number >= 2**64 - 1:
            result[name] = None
            result['missing'][key] = 'unset or invalid'
        else:
            result[name] = number
    return result


def _identity(c, raw):
    if (raw.get('Id') != c.UNIT or raw.get('Description') != c.DESCRIPTION
            or not re.fullmatch('[0-9a-f]{32}', raw.get('InvocationID', ''))
            or not raw.get('ExecMainStartTimestampMonotonic', '').isdecimal()
            or raw['ExecMainStartTimestampMonotonic'] == '0'):
        raise ValueError('service identity incomplete')
    if raw.get('ControlGroup') not in (c.CGROUP, ''):
        raise ValueError('foreign service cgroup')
    return {key: raw[key] for key in ('Id', 'Description', 'InvocationID', 'ExecMainStartTimestampMonotonic')}


def _gone(c, raw):
    """Canonical unloaded unit defaults, not merely an inactive state."""
    expected = {'Id': c.UNIT, 'LoadState': 'not-found', 'ActiveState': 'inactive',
                'SubState': 'dead', 'ControlGroup': '', 'MainPID': '0'}
    return all(raw.get(key) == value for key, value in expected.items())


def effective(c, raw):
    for key, value in _effective(c).items():
        if raw.get(key) != value:
            raise ValueError('service hard property mismatch: ' + key)


def task_absence(c, deadline):
    root = Path('/sys/fs/cgroup') / c.CGROUP.lstrip('/')
    if root.exists():
        entries = 0
        for parent, dirs, _ in os.walk(root, followlinks=False):
            p.check(deadline)
            entries += len(dirs) + 1
            if entries > 64 or any((Path(parent) / name).is_symlink() for name in dirs):
                raise ValueError('unexpected cgroup subtree')
            if ipc.pseudo(Path(parent) / 'cgroup.procs').strip():
                raise ValueError('owned cgroup has live tasks')
        return {'proof': 'existing empty cgroup subtree', 'directories': entries}
    count, total = 0, 0
    with os.scandir('/proc') as entries:
        for entry in entries:
            p.check(deadline)
            if not entry.name.isascii() or not entry.name.isdecimal():
                continue
            count += 1
            if count > 4096:
                raise ValueError('absence PID scan cap')
            try:
                group = ipc.cgroup_of(int(entry.name))
            except FileNotFoundError:
                continue
            total += len(group)
            if total > 32 * 1024**2:
                raise ValueError('absence membership byte cap')
            if group == c.CGROUP or group.startswith(c.CGROUP + '/'):
                raise ValueError('surviving owned task')
    if root.exists():
        raise ValueError('cgroup reappeared during task proof')
    return {'proof': 'absent cgroup and bounded proc membership scan', 'pids_scanned': count, 'bytes_scanned': total}


class Service:
    def __init__(self, c, clients):
        self.c = c
        self.clients = clients
        self.owned = None
        self.last = {}

    def show(self, deadline):
        code, stdout, _ = self.clients.run(self.c.SHOW, deadline, seconds=1, cap=256 * 1024)
        raw = parse_show(self.c, stdout)
        if code not in (0, 1) or (code and not _gone(self.c, raw)):
            raise ValueError('service show failed')
        self.last = raw
        return raw

    def absent(self, deadline):
        raw = self.show(deadline)
        if not _gone(self.c, raw):
            raise ValueError('fixed unit already exists')

    def bind(self, raw, hello, credentials, admission):
        main = int(raw.get('MainPID', '0'))
        if credentials != [main, self.c.UID, self.c.GID] or main <= 1:
            raise ValueError('child peer does not match service main PID')
        current = ipc.process_identity(main)
        if hello['pid'] != main or hello['start'] != current['start'] or ipc.cgroup_of(main) != self.c.CGROUP:
            raise ValueError('child process start/cgroup mismatch')
        if (hello['nonce'] != admission['nonce'] or hello['uid'] != self.c.UID or hello['gid'] != self.c.GID
                or hello['groups'] != list(self.c.GROUPS) or hello['cgroup'] != self.c.CGROUP
                or hello['module'] != str(self.c.ROOT / 'rwsp/rocm_container_bundle.py')
                or hello['source_sha256'] != admission['source_sha256']
                or hello['protocol_sha256'] != admission['protocol_sha256']):
            raise ValueError('child admission/source mismatch')
        if ipc.process_groups(main) != list(self.c.GROUPS):
            raise ValueError('independent child group set differs')
        expected_limits = {'as': [2147483648, 2147483648], 'cpu': [600, 600],
                           'fsize': [3221225472, 3221225472], 'core': [0, 0]}
        if p.canonical_json(hello['limits']) != p.canonical_json(expected_limits):
            raise ValueError('child effective hard limits differ')
        if raw.get('ControlGroup') != self.c.CGROUP:
            raise ValueError('active child lacks fixed cgroup')
        self.owned = _identity(self.c, raw)
        effective(self.c, raw)
        return current

    def verify_owned(self, raw):
        if self.owned is None or _identity(self.c, raw) != self.owned:
            raise ValueError('unit ownership drift')
        if raw.get('ControlGroup') == '' and raw.get('ActiveState') not in ('inactive', 'failed'):
            raise ValueError('live unit cgroup missing')

    def mutate(self, name, deadline):
        # Preserve final 2s for proof/receipt, and 1s fresh read immediately before mutation.
        if deadline - time.monotonic() < 2.1:
            raise TimeoutError('cleanup mutation proof reserve')
        raw = self.show(deadline - 2)
        self.verify_owned(raw)
        return self.clients.run(self.c.MUTATIONS[name], deadline - 2, seconds=3)

    def cleanup(self, deadline):
        result = {'confirmed': False, 'before': None, 'after': None, 'task_absence': None, 'errors': []}
        try:
            raw = self.show(deadline - 2)
            self.verify_owned(raw)
            result['before'] = counters(self.c, raw)
            # Retain terminal metadata before STOP may clear it.
            result['terminal'] = {key: _safe_raw(self.c, raw).get(key) for key in ('ActiveState', 'SubState', 'Result', 'ExecMainCode', 'ExecMainStatus')}
            code, _, _ = self.mutate('stop', deadline)
            if code:
                self.mutate('kill', deadline)
            raw = self.show(deadline)
            gone = _gone(self.c, raw)
            if gone:
                if code:
                    raise ValueError('unit disappeared without successful owned stop')
                # mutate(stop) verified this exact identity immediately before its command.
                result['stopped_identity'] = dict(self.owned)
                result['unit_retained'] = False
            else:
                self.verify_owned(raw)
                if raw.get('ActiveState') not in ('inactive', 'failed'):
                    raise ValueError('owned service remains active')
                if raw.get('ActiveState') == 'failed':
                    result['pre_reset_absence'] = task_absence(self.c, min(deadline - 2, time.monotonic() + 1))
                    code, _, _ = self.mutate('reset-failed', deadline)
                    if code:
                        raise ValueError('owned failed-unit reset failed')
                    raw = self.show(deadline)
                    if not _gone(self.c, raw):
                        raise ValueError('owned failed unit not absent after reset')
                    gone = True
                result['unit_retained'] = not gone
            result['after'] = counters(self.c, raw)
            result['task_absence'] = task_absence(self.c, min(deadline, time.monotonic() + 1))
            result['clients'] = self.clients.cleanup(min(deadline, time.monotonic() + .3))
            final = self.show(deadline)
            if gone:
                if not _gone(self.c, final):
                    raise ValueError('unit reappeared after disappearance')
            else:
                self.verify_owned(final)
                if final.get('ActiveState') != 'inactive':
                    raise ValueError('retained unit changed after task proof')
            result['confirmed'] = result['clients']['confirmed_absent'] and not self.clients.ambiguous
        except BaseException as error:
            result['errors'].append({'type': failure_category(error), 'reason': 'service cleanup failed'})
        return result
