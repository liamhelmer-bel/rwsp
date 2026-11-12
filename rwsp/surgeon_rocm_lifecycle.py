"""Fixed ROCm v3 service lifecycle; no service or torch work on import."""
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
POLL_INTERVAL = .05
MAX_POLLS = 11101
TERMINAL_GRACE = 5
WORKER_RESERVE = 95
FINAL_RESERVE = 25
CLEANUP_BUDGET = 65
SCAN_BUDGET = 10
SCAN_SECONDS = 5
CLEANUP_SHOW_SECONDS = 3
CLEANUP_STOP_SECONDS = 14
CLEANUP_CLIENT_MAX = 7 * CLEANUP_SHOW_SECONDS + CLEANUP_STOP_SECONDS + 5 + 5 + 5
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
                  'Description': 'rwsp-rocm-v3:' + str(job_path)}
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
    expires = min(deadline, time.monotonic() + seconds) - 2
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


def _show(deadline, seconds=5):
    code, stdout, _ = _ctl(['show', UNIT, '--property=' + ','.join(PROPERTIES)], deadline, seconds)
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
    if (properties.get('Id') != UNIT or properties.get('Description') != 'rwsp-rocm-v3:' + str(job_path)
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
    """Parse each counter independently; missing values never become zero."""
    result = {'raw': dict(raw), 'cpu_usage_nsec': None, 'cpu_seconds': None,
              'memory_peak_bytes': None, 'tasks_current': None, 'tasks_current_reason': None,
              'io_read_bytes': None, 'errors': {}}
    if raw.get('SubState') not in ('exited', 'failed') or not raw.get('Result'):
        result['errors']['Result'] = 'missing/nonterminal service result'
    for source, target in (('CPUUsageNSec', 'cpu_usage_nsec'), ('MemoryPeak', 'memory_peak_bytes')):
        try:
            result[target] = _uint(raw, source)
        except ValueError as error:
            result['errors'][source] = str(error)
    if result['cpu_usage_nsec'] is not None:
        result['cpu_seconds'] = result['cpu_usage_nsec'] / 1e9
    unset = (None, '', '[not set]', 'infinity', '18446744073709551615')
    if raw.get('TasksCurrent') in unset:
        result['tasks_current_reason'] = 'unset terminal TasksCurrent'
    else:
        try:
            result['tasks_current'] = _uint(raw, 'TasksCurrent')
            if result['tasks_current'] != 0:
                result['errors']['TasksCurrent'] = 'terminal unit still has tasks'
        except ValueError as error:
            result['errors']['TasksCurrent'] = str(error)
    if raw.get('IOReadBytes') not in unset:
        try:
            result['io_read_bytes'] = _uint(raw, 'IOReadBytes')
        except ValueError as error:
            result['errors']['IOReadBytes'] = str(error)
    return result


def _removed_cgroup_absence(path, deadline=float("inf")):
    """A disappeared kernel group requires a separate, bounded membership proof."""
    count, total = 0, 0
    with os.scandir(PROC) as entries:
        for entry in entries:
            if time.monotonic() >= deadline:
                raise TimeoutError("task membership scan deadline")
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


def task_absence(deadline=float("inf")):
    if time.monotonic() >= deadline:
        raise TimeoutError("task absence deadline")
    path = CGROOT / CGROUP.lstrip('/')
    try:
        text = read_pseudo(path / 'cgroup.procs')
    except FileNotFoundError:
        if path.exists():
            raise ValueError('existing cgroup lacks readable task membership')
        return _removed_cgroup_absence(path, deadline)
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


def _proof(record, deadline):
    started = time.monotonic()
    remaining = SCAN_BUDGET - record.get('task_proof_wall_seconds', 0)
    if remaining <= 0:
        raise TimeoutError('aggregate task-proof budget exhausted')
    scan_deadline = min(deadline, started + min(SCAN_SECONDS, remaining))
    try:
        proof = task_absence(scan_deadline)
        if time.monotonic() >= scan_deadline:
            raise TimeoutError('task-proof deadline exceeded')
        return proof
    finally:
        record['task_proof_wall_seconds'] = record.get('task_proof_wall_seconds', 0) + time.monotonic() - started


def _merge_counters(raw, record):
    capture = terminal_stats(raw)
    record.setdefault('terminal_captures', []).append(capture)
    record['terminal_raw'] = dict(raw)
    stats = record.get('terminal_stats')
    if stats is None:
        stats = dict(capture)
        record['terminal_stats'] = stats
    else:
        for field in ('cpu_usage_nsec', 'memory_peak_bytes'):
            value = capture[field]
            if value is not None and (stats[field] is None or value > stats[field]):
                stats[field] = value
        stats.update(raw=dict(raw), tasks_current=capture['tasks_current'],
                     tasks_current_reason=capture['tasks_current_reason'], io_read_bytes=capture['io_read_bytes'])
        stats['cpu_seconds'] = None if stats['cpu_usage_nsec'] is None else stats['cpu_usage_nsec'] / 1e9
    if capture['errors']:
        record['terminal_validation_failure'] = dict(capture['errors'])
        record['status'] = 'error'
    return capture


def _terminal_snapshot(raw, record, deadline, capture=True):
    """Counters and task proof are independent; neither failure erases the other."""
    record['transitions'].append('terminal-properties-before-stop')
    if capture:
        _merge_counters(raw, record)
    try:
        record['task_absence'] = _proof(record, deadline)
        record['transitions'].append('terminal-task-absence-before-stop')
    except (OSError, ValueError, TimeoutError) as error:
        record['task_absence_failure'] = str(error)
        record['status'] = 'error'


def _poll_terminal(job_path, output, deadline, worker_deadline, record):
    # Native HIP/LLVM may continue during grace despite the worker's timer signal.
    cutoff = min(worker_deadline + TERMINAL_GRACE, deadline - 90)
    for _ in range(MAX_POLLS):
        if time.monotonic() >= cutoff:
            raise TimeoutError('worker lifecycle deadline/grace exhausted')
        raw = _show(cutoff)
        _owned(raw, job_path)
        record['owned_unit_confirmed'] = True
        _artifact_bound(output)
        if raw.get('SubState') in ('exited', 'failed'):
            _terminal_snapshot(raw, record, cutoff)
            if raw['SubState'] != 'exited' or raw.get('Result') != 'success':
                raise ValueError('service worker failed: ' + raw.get('Result', ''))
            if record.get('terminal_validation_failure') or record.get('task_absence_failure'):
                raise ValueError('terminal accounting validation failed')
            record['status'] = 'ok'
            return
        time.sleep(min(POLL_INTERVAL, max(0, cutoff - time.monotonic())))
    raise TimeoutError('worker lifecycle polling count cap')


def _refresh_terminal(raw, record, deadline):
    _merge_counters(raw, record)
    if raw.get('SubState') not in ('exited', 'failed'):
        record['status'] = 'error'
        return
    _terminal_snapshot(raw, record, deadline, capture=False)
    if raw['SubState'] != 'exited' or raw.get('Result') != 'success':
        record['status'] = 'error'
        record['failure'] = record['failure'] or 'terminal service failure: ' + raw.get('Result', '')


def _failed_empty(raw, record):
    if raw.get('SubState') != 'failed' or not record.get('task_absence'):
        return False
    capture = terminal_stats(raw)
    return 'TasksCurrent' not in capture['errors'] and not record.get('task_absence_failure')


def _mutate(arguments, job_path, deadline, seconds, record):
    """Refresh exact ownership immediately before every destructive command."""
    raw = _show(deadline, CLEANUP_SHOW_SECONDS)
    _owned(raw, job_path)
    _merge_counters(raw, record)
    if arguments[0] == 'reset-failed' and not _failed_empty(raw, record):
        raise ValueError('reset requires exact failed empty unit')
    if time.monotonic() >= deadline:
        raise TimeoutError('cleanup mutation deadline')
    return _ctl(arguments, deadline, seconds)


def _stop_owned(job_path, deadline, record):
    try:
        code, _, _ = _mutate(['stop', UNIT], job_path, deadline, CLEANUP_STOP_SECONDS, record)
    except (OSError, TimeoutError, subprocess.TimeoutExpired):
        code = -1
    record['transitions'].append('stop-owned-unit')
    if not code:
        return
    killed, _, _ = _mutate(['kill', '--kill-whom=all', '--signal=SIGKILL', UNIT], job_path, deadline, 5, record)
    if killed:
        raise ValueError('owned unit kill failed')
    stopped, _, _ = _mutate(['stop', UNIT], job_path, deadline, 5, record)
    if stopped:
        raise ValueError('owned unit stop after kill failed')


def _reset_owned(job_path, deadline, record):
    code, _, _ = _mutate(['reset-failed', UNIT], job_path, deadline, 5, record)
    record['transitions'].append('reset-owned-failed-unit')
    if code:
        raise ValueError('owned failed unit reset failed')


def _cleanup_owned(job_path, deadline, record):
    raw = _show(deadline, CLEANUP_SHOW_SECONDS)
    _owned(raw, job_path)
    record['owned_unit_confirmed'] = True
    _refresh_terminal(raw, record, deadline)
    if _failed_empty(raw, record):
        _reset_owned(job_path, deadline, record)
    else:
        _stop_owned(job_path, deadline, record)
        raw = _show(deadline, CLEANUP_SHOW_SECONDS)
        if raw.get('LoadState') != 'not-found':
            _owned(raw, job_path)
            _refresh_terminal(raw, record, deadline)
            if _failed_empty(raw, record):
                _reset_owned(job_path, deadline, record)
    record['cleanup_task_absence'] = _proof(record, deadline)
    if _show(deadline, CLEANUP_SHOW_SECONDS).get('LoadState') != 'not-found':
        raise ValueError('owned transient unit not collected')
    record['transitions'].append('confirmed-not-found-after-cleanup')
    record['cleanup_confirmed'] = True


def _worker_deadline(job_path, output, deadline):
    if output != ROOT / 'runs/phase4-surgeon-rocm-v3' or job_path != output / 'job.json' or output.is_symlink():
        raise ValueError('fixed owned job/output required')
    job = strict_json(read_regular(job_path, 65536))
    if set(job) != {'output', 'source', 'protocol_sha256', 'runtime_seal_sha256', 'deadline_monotonic'} or job['output'] != str(output):
        raise ValueError('invalid worker job contract')
    worker_deadline = job['deadline_monotonic']
    if type(worker_deadline) not in (int, float) or not time.monotonic() < worker_deadline <= deadline - WORKER_RESERVE:
        raise ValueError('invalid worker deadline/reserve')
    return worker_deadline


def service_run(job_path, output, deadline):
    """One fixed unit; terminal evidence precedes stop, including on failed workers."""
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    record = {'status': 'error', 'failure': None, 'terminal_stats': None,
              'cleanup_confirmed': False, 'owned_unit_confirmed': False, 'transitions': [],
              'timing_budget': {'worker_reserve_seconds': WORKER_RESERVE, 'terminal_grace_seconds': TERMINAL_GRACE,
                                'cleanup_seconds': CLEANUP_BUDGET, 'cleanup_clients_max_seconds': CLEANUP_CLIENT_MAX,
                                'cleanup_inspect_seconds': CLEANUP_SHOW_SECONDS, 'cleanup_initial_stop_seconds': CLEANUP_STOP_SECONDS,
                                'task_scans_total_seconds': SCAN_BUDGET,
                                'final_validation_seconds': FINAL_RESERVE}, 'resource_accounting_complete': False}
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
                _cleanup_owned(job_path, deadline - FINAL_RESERVE, record)
            except Exception as error:
                record.update(status='error', cleanup_failure=type(error).__name__ + ': ' + str(error)[:2000])
        stats = record['terminal_stats'] or {}
        record['resource_accounting_complete'] = bool(
            stats.get('cpu_usage_nsec') is not None and stats.get('memory_peak_bytes') is not None
            and record.get('task_absence') and record.get('cleanup_task_absence')
            and record['cleanup_confirmed'] and not record.get('terminal_validation_failure')
            and not record.get('task_absence_failure'))
        if not record['resource_accounting_complete']:
            record['status'] = 'error'
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        record['reaped_client_cpu_seconds'] = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
    return record
