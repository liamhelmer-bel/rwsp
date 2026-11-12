"""Fixed ROCm v2 service lifecycle; no service or torch work on import."""
import os
from pathlib import Path
import resource
import signal
import stat
import subprocess
import tempfile
import time

from .surgeon_rocm_runtime import ROOT, ROCM_PYTHON, SCRATCH, UNIT
from .sandbox_monitor import bounded_text
from .targets import read_regular, strict_json

CGROUP = '/system.slice/' + UNIT
CGROOT = Path('/sys/fs/cgroup')
PROC = Path('/proc')
MAX_IPC = 1048576
PROPERTIES = ('Id', 'Description', 'LoadState', 'ActiveState', 'SubState', 'ControlGroup',
              'Result', 'CPUUsageNSec', 'MemoryPeak', 'TasksCurrent', 'IOReadBytes')


def read_pseudo(path, limit=65536):
    """proc/sys pseudo-files commonly report size zero; bound bytes actually read."""
    return bounded_text(Path(path), limit)


def service_command(job_path):
    properties = {'User': 'openclaw', 'Group': 'claws', 'SupplementaryGroups': 'render video',
                  'MemoryMax': '17179869184', 'MemorySwapMax': '0', 'RuntimeMaxSec': '600',
                  'TimeoutStopSec': '20', 'KillMode': 'control-group', 'WorkingDirectory': str(ROOT),
                  'NoNewPrivileges': 'yes', 'UMask': '0077', 'CPUAccounting': 'yes',
                  'MemoryAccounting': 'yes', 'RemainAfterExit': 'yes',
                  'TemporaryFileSystem': '/tmp:rw,size=1073741824,mode=1777',
                  'Description': 'rwsp-rocm-v2:' + str(job_path)}
    command = ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--quiet',
               '--service-type=exec', '--unit=' + UNIT]
    command.extend('--property=' + key + '=' + value for key, value in properties.items())
    environment = {'PATH': os.defpath, 'HOME': str(SCRATCH), 'TMPDIR': str(SCRATCH),
                   'XDG_CACHE_HOME': str(SCRATCH / 'cache'), 'TORCH_HOME': str(SCRATCH / 'torch'),
                   'MIOPEN_USER_DB_PATH': str(SCRATCH / 'miopen'),
                   'MIOPEN_CUSTOM_CACHE_DIR': str(SCRATCH / 'miopen-cache'),
                   'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                   'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1',
                   'TOKENIZERS_PARALLELISM': 'false', 'HIP_VISIBLE_DEVICES': '0', 'ROCR_VISIBLE_DEVICES': '0'}
    command.extend(['/usr/bin/env', '-i'])
    command.extend(key + '=' + value for key, value in environment.items())
    command.extend([str(ROCM_PYTHON), '-I', str(ROOT / 'rwsp/surgeon_rocm.py'), '--worker', str(job_path)])
    return command


def _client(command, deadline, seconds=5):
    """Same sudo/systemctl mechanism, with bounded streams, process group and reaping."""
    expires = min(deadline, time.monotonic() + seconds)
    if time.monotonic() >= expires:
        raise TimeoutError('service client deadline')
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr,
                                   start_new_session=True, env={'PATH': os.defpath})
        try:
            while process.poll() is None:
                if time.monotonic() >= expires:
                    raise TimeoutError('service client timed out')
                if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > MAX_IPC:
                    raise ValueError('service client stream cap')
                time.sleep(.02)
            code = process.wait()
            if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > MAX_IPC:
                raise ValueError('service client stream cap')
            stdout.seek(0)
            stderr.seek(0)
            return code, stdout.read(MAX_IPC + 1).decode(), stderr.read(MAX_IPC + 1).decode()
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)


def _ctl(arguments, deadline, seconds=5):
    return _client(['/usr/bin/sudo', '-n', '/usr/bin/systemctl', *arguments], deadline, seconds)


def _show(deadline):
    code, stdout, _ = _ctl(['show', UNIT, '--property=' + ','.join(PROPERTIES)], deadline)
    properties = {}
    for line in stdout.splitlines():
        key, separator, value = line.partition('=')
        if not separator or key in properties or key not in PROPERTIES:
            raise ValueError('invalid/duplicate unit property')
        properties[key] = value
    # systemctl may return nonzero for an absent unit, but its explicit state is required.
    if code and properties.get('LoadState') != 'not-found':
        raise ValueError('unit inspection failed')
    return properties


def _owned(properties, job_path):
    if (properties.get('Id') != UNIT or properties.get('Description') != 'rwsp-rocm-v2:' + str(job_path)
            or properties.get('ControlGroup') not in ('', CGROUP)
            or (not properties.get('ControlGroup') and properties.get('SubState') not in ('exited', 'failed'))):
        raise ValueError('unit identity/cgroup differs from owned attempt')


def _uint(raw, name):
    value = raw.get(name)
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 20:
        raise ValueError('missing/unset/non-numeric terminal ' + name)
    number = int(value)
    if number >= 2**64 - 1:
        raise ValueError('unset/overflow terminal ' + name)
    return number


def terminal_stats(raw):
    if raw.get('SubState') not in ('exited', 'failed') or not raw.get('Result'):
        raise ValueError('unit has not reached inspectable terminal state')
    cpu = _uint(raw, 'CPUUsageNSec')
    memory = _uint(raw, 'MemoryPeak')
    tasks = _uint(raw, 'TasksCurrent')
    if tasks != 0:
        raise ValueError('terminal unit still has tasks')
    optional = raw.get('IOReadBytes')
    io = None if optional in (None, '', '[not set]', '18446744073709551615', 'infinity') else _uint(raw, 'IOReadBytes')
    return {'raw': raw, 'cpu_usage_nsec': cpu, 'cpu_seconds': cpu / 1e9,
            'memory_peak_bytes': memory, 'tasks_current': tasks, 'io_read_bytes': io}


def _removed_cgroup_absence(path):
    """A disappeared kernel group requires a separate, bounded membership proof."""
    count, total = 0, 0
    with os.scandir(PROC) as entries:
        for entry in entries:
            if not entry.name.isascii() or not entry.name.isdecimal():
                continue
            count += 1
            if count > 4096:
                raise ValueError('proc membership PID cap')
            try:
                text = read_pseudo(Path(entry.path) / 'cgroup')
            except FileNotFoundError:
                if Path(entry.path).exists():
                    raise ValueError('live PID membership unavailable')
                continue
            total += len(text.encode())
            if total > 32 * 1024**2:
                raise ValueError('proc membership byte cap')
            unified = [row[3:] for row in text.splitlines() if row.startswith('0::')]
            if len(unified) != 1:
                raise ValueError('missing/ambiguous PID unified membership')
            if unified[0] == CGROUP or unified[0].startswith(CGROUP + '/'):
                raise ValueError('owned cgroup has surviving PID')
    if path.exists():
        raise ValueError('cgroup reappeared during absence scan')
    return {'proof': 'absent-exact-cgroup-and-bounded-proc-scan', 'path': str(path), 'pids_scanned': count, 'bytes_scanned': total}


def task_absence():
    path = CGROOT / CGROUP.lstrip('/')
    try:
        text = read_pseudo(path / 'cgroup.procs')
    except FileNotFoundError:
        if path.exists():
            raise ValueError('existing cgroup lacks readable task membership')
        return _removed_cgroup_absence(path)
    if text.strip():
        raise ValueError('owned cgroup still has tasks')
    return {'proof': 'existing-empty-cgroup.procs', 'path': str(path)}


def _artifact_bound(output):
    total, entries = 0, 0
    for parent, directories, files in os.walk(output, followlinks=False):
        for name in directories + files:
            entries += 1
            if entries > 4096:
                raise ValueError('retained artifact entry cap')
            info = (Path(parent) / name).lstat()
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                raise ValueError('nonregular retained artifact')
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
                if total > 16777216:
                    raise ValueError('retained artifact byte cap')


def _terminal_snapshot(raw, record):
    """Gather counters and independent task absence before any stop/reset."""
    record['terminal_raw'] = raw
    record['transitions'].append('terminal-properties-before-stop')
    record['terminal_stats'] = terminal_stats(raw)
    record['task_absence'] = task_absence()
    record['transitions'].append('terminal-task-absence-before-stop')


def _poll_terminal(job_path, output, deadline, worker_deadline, record):
    for _ in range(11001):
        raw = _show(min(deadline, worker_deadline + 5))
        _owned(raw, job_path)
        record['owned_unit_confirmed'] = True
        _artifact_bound(output)
        if raw.get('SubState') in ('exited', 'failed'):
            _terminal_snapshot(raw, record)
            if raw['SubState'] != 'exited' or raw['Result'] != 'success':
                raise ValueError('service worker failed: ' + raw['Result'])
            record['status'] = 'ok'
            return
        if time.monotonic() >= worker_deadline:
            raise TimeoutError('worker lifecycle deadline')
        time.sleep(.05)
    raise TimeoutError('worker lifecycle polling count cap')


def _refresh_terminal(raw, record):
    """Close the exited-to-timeout race immediately before destructive cleanup."""
    if raw.get('SubState') not in ('exited', 'failed'):
        record.update(terminal_stats=None, status='error')
        return
    try:
        _terminal_snapshot(raw, record)
    except (OSError, ValueError) as error:
        record.update(terminal_stats=None, status='error', terminal_validation_failure=str(error))
    if raw['SubState'] != 'exited' or raw.get('Result') != 'success':
        record['status'] = 'error'
        record['failure'] = record['failure'] or 'terminal service failure: ' + raw.get('Result', '')


def _failed_empty(raw, record):
    if raw.get('SubState') != 'failed':
        return False
    try:
        if _uint(raw, 'TasksCurrent') != 0:
            return False
        record['failed_task_absence_before_reset'] = task_absence()
        return True
    except (OSError, ValueError):
        # Unknown/live tasks require control-group stop, never reset alone.
        return False


def _stop_owned(job_path, deadline, record):
    try:
        code, _, _ = _ctl(['stop', UNIT], deadline, 20)
    except (OSError, TimeoutError, subprocess.TimeoutExpired):
        code = -1
    record['transitions'].append('stop-owned-unit')
    if not code:
        return
    _owned(_show(deadline), job_path)
    killed, _, _ = _ctl(['kill', '--kill-whom=all', '--signal=SIGKILL', UNIT], deadline, 5)
    if killed:
        raise ValueError('owned unit kill failed')
    stopped, _, _ = _ctl(['stop', UNIT], deadline, 5)
    if stopped:
        raise ValueError('owned unit stop after kill failed')


def _cleanup_owned(job_path, deadline, record):
    # Reconfirm exact ownership and refresh terminal counters before changing state.
    raw = _show(deadline)
    _owned(raw, job_path)
    record['owned_unit_confirmed'] = True
    _refresh_terminal(raw, record)
    if _failed_empty(raw, record):
        code, _, _ = _ctl(['reset-failed', UNIT], deadline, 5)
        record['transitions'].append('reset-owned-failed-unit')
        if code:
            raise ValueError('owned failed unit reset failed')
    else:
        _stop_owned(job_path, deadline, record)
    record['cleanup_task_absence'] = task_absence()
    if _show(deadline).get('LoadState') != 'not-found':
        raise ValueError('owned transient unit not collected')
    record['transitions'].append('confirmed-not-found-after-cleanup')
    record['cleanup_confirmed'] = True


def _worker_deadline(job_path, output, deadline):
    if output != ROOT / 'runs/phase4-surgeon-rocm-v2' or job_path != output / 'job.json' or output.is_symlink():
        raise ValueError('fixed owned job/output required')
    job = strict_json(read_regular(job_path, 65536))
    if set(job) != {'output', 'source', 'protocol_sha256', 'runtime_seal_sha256', 'deadline_monotonic'} or job['output'] != str(output):
        raise ValueError('invalid worker job contract')
    worker_deadline = job['deadline_monotonic']
    if type(worker_deadline) not in (int, float) or not time.monotonic() < worker_deadline <= deadline - 65:
        raise ValueError('invalid worker deadline/reserve')
    return worker_deadline


def service_run(job_path, output, deadline):
    """One fixed unit; terminal evidence precedes stop, including on failed workers."""
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    record = {'status': 'error', 'failure': None, 'terminal_stats': None,
              'cleanup_confirmed': False, 'owned_unit_confirmed': False, 'transitions': []}
    attempted = False
    try:
        job_path, output = Path(job_path), Path(output)
        worker_deadline = _worker_deadline(job_path, output, deadline)
        if _show(deadline).get('LoadState') != 'not-found':
            raise ValueError('fixed service unit exists or cannot be inspected')
        record['transitions'].append('confirmed-not-found-before-launch')
        attempted = True
        code, stdout, stderr = _client(service_command(job_path), min(worker_deadline, deadline), 10)
        record['launch_client'] = {'returncode': code, 'stdout': stdout, 'stderr': stderr}
        if code:
            raise ValueError('service launch failed')
        _poll_terminal(job_path, output, deadline, worker_deadline, record)
    except Exception as error:
        record['failure'] = type(error).__name__ + ': ' + str(error)[:2000]
    finally:
        if attempted:
            try:
                _cleanup_owned(job_path, deadline, record)
            except Exception as error:
                record.update(status='error', cleanup_failure=type(error).__name__ + ': ' + str(error)[:2000])
        if record['terminal_stats'] is None or not record['cleanup_confirmed']:
            record['status'] = 'error'
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        record['reaped_client_cpu_seconds'] = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
    return record
