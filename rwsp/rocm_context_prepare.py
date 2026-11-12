"""Dedicated fixed offline preparation controller. No CLI arguments or overrides.

Missing frozen protocol or code acceptance denies execution. Never run this as
an imported library in a long-lived process: the fixed bootstrap, rlimits,
subreaper and cwd are intentionally process-local and irreversible in part.
"""
from datetime import datetime, timezone
from pathlib import Path
import os
import resource
import secrets
import select
import stat
import sys
import time

from .rocm_prepare_environment import failure_category
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc
from .rocm_prepare_clients import Clients
from .rocm_prepare_service import Service, effective, counters
from .targets import strict_json


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _bootstrap(c):
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or Path(__file__) != c.ROOT / 'rwsp/rocm_context_prepare.py'
            or sys.pycache_prefix != str(c.EVIDENCE / 'bytecode-disabled') or len(sys.argv) != 1):
        raise PermissionError('fixed dedicated isolated controller bootstrap required')
    clock = getattr(sys, '_rwsp_prepare_started', None)
    if type(clock) is not float or not 0 <= time.monotonic() - clock < c.MAIN_SECONDS:
        raise PermissionError('fixed controller clock missing or expired')
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _clean(c, clients, deadline, expected):
    code, stdout, _ = clients.run(['/usr/bin/git', '-C', str(c.ROOT), 'status', '--porcelain',
                                   '--untracked-files=normal', '--ignore-submodules=none'], deadline, cap=65536)
    if code or stdout:
        raise ValueError('execution worktree is not clean')
    if p.identity.source_commit(c.ROOT, p.fs.Budget(deadline)) != expected['execution_head']:
        raise ValueError('execution HEAD drift')


def _interpreter(c, deadline):
    if sys.executable != str(c.INTERPRETER):
        raise ValueError('controller interpreter location differs')
    payload = p.read(c.INTERPRETER, 32 * 1024**2, deadline)
    if len(payload) != 21609352 or p.sha(payload) != '6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':
        raise ValueError('fixed interpreter pin differs')


def _disk(c):
    from .rocm_prepare_binding import _EARLY_V4, _CLOSURE_V5
    if c is _EARLY_V4:
        from .rocm_prepare_early_parents import admit
        admit(sys._rwsp_prepare_started + c.MAIN_SECONDS)
    elif c is _CLOSURE_V5:
        from .rocm_prepare_closure_parents import admit
        admit(sys._rwsp_prepare_started + c.MAIN_SECONDS)
    with p.fs.open_absolute(str(c.ROOT / 'artifacts')) as fd:
        info = os.fstatvfs(fd)
        if info.f_bavail * info.f_frsize < 100 * 1024**3:
            raise ValueError('destination free disk below fixed floor')


def _latch(c, admission, deadline):
    if os.path.lexists(c.OUTPUT) or os.path.lexists(c.EVIDENCE):
        raise FileExistsError('sole preparation attempt already consumed')
    for parent in (c.ROOT / 'runs', c.ROOT / 'artifacts'):
        with p.fs.open_absolute(str(parent), p.fs.Budget(deadline)) as fd:
            from .rocm_prepare_binding import _EARLY_V4, _CLOSURE_V5
            if c is _EARLY_V4 or c is _CLOSURE_V5:
                from .rocm_prepare_early_parents import _private
                _private(os.fstat(fd))
    os.mkdir(c.EVIDENCE, 0o700)
    p.private(c, c.EVIDENCE, 'directory')
    p.exclusive(c, c.EVIDENCE / 'consumed', b'one attempt; no retry\n', deadline)
    p.write(c, 'source-admission.json', admission, deadline)


def _accept(c, server, logs, service, admission, deadline):
    while True:
        p.check(deadline)
        logs.drain()
        if not select.select([server], [], [], min(.05, max(0, deadline - time.monotonic())))[0]:
            continue
        connection, _ = server.accept()
        try:
            hello = ipc.receive(connection, deadline, logs.drain)
            raw = service.show(deadline)
            service.bind(raw, hello, ipc.peer(connection), admission)
            ipc.send(connection, {'nonce': admission['nonce'], 'release': True}, deadline)
            return {'released_utc': _utc(), 'released_monotonic': time.monotonic(),
                    'main_pid': hello['pid'], 'start': hello['start'], 'unit_identity': service.owned}
        finally:
            connection.close()


def _monitor(c, service, logs, deadline):
    samples = []
    next_sample = time.monotonic()
    while True:
        p.check(deadline)
        logs.drain()
        if time.monotonic() >= next_sample:
            raw = service.show(deadline)
            service.verify_owned(raw)
            samples.append({'monotonic': time.monotonic(), 'counters': counters(c, raw)})
            if len(samples) > 1300:
                raise ValueError('sample count cap')
            if raw.get('SubState') in ('exited', 'failed', 'dead'):
                return raw, samples
            effective(c, raw)
            next_sample = time.monotonic() + 1
        time.sleep(min(.02, max(0, deadline - time.monotonic())))


def _api_receipts(c, admission, deadline):
    """Rehash bounded metadata only; no second context/runtime walk."""
    result = {'complete': False, 'incomplete': os.path.lexists(c.OUTPUT / 'incomplete.json')}
    payload = p.read(c.OUTPUT / 'complete.json', 8192, deadline)
    complete = strict_json(payload)
    manifest_bytes = p.read(c.OUTPUT / 'manifest.json', c.MANIFEST_CAP, deadline)
    manifest = strict_json(manifest_bytes)
    from .rocm_prepare_completion import validate
    if result['incomplete']:
        raise ValueError('API incomplete receipt exists')
    validate(complete, manifest, manifest_bytes, admission, c, p.sha)
    result.update(complete=True, complete_sha256=p.sha(payload), manifest_sha256=p.sha(manifest_bytes),
                  manifest_size_bytes=len(manifest_bytes), api_accounting=complete.get('accounting'))
    return result


def _api_failure_diagnostic(c, cleanup, states, outer_end):
    """One private bounded read after owned cleanup; any uncertainty stays unknown."""
    unknown = {'state': 'unknown', 'stage': None, 'category': None}
    try:
        from .rocm_container_bundle import _DIAGNOSTIC_STAGES, _DIAGNOSTIC_CATEGORIES
        deadline = min(outer_end - .5, time.monotonic() + .25)
        p.check(deadline)
        if not cleanup or states != {'consumed': True, 'started.json': True,
                                     'complete.json': False, 'incomplete.json': True}:
            return unknown
        path = c.OUTPUT / 'incomplete.json'
        before = p.private(c, path, 'file')
        receipt = strict_json(p.read(path, 8192, deadline))
        if p.private(c, path, 'file') != before:
            return unknown
        p.check(deadline)
        if type(receipt) is not dict or set(receipt) != {'status', 'error_type', 'reason', 'diagnostic'}:
            return unknown
        diagnostic = receipt['diagnostic']
        if type(diagnostic) is not dict or set(diagnostic) != {'version', 'stage', 'category'}:
            return unknown
        stage, category = diagnostic['stage'], diagnostic['category']
        if (type(diagnostic['version']) is not int or diagnostic['version'] != 1
                or type(stage) is not str or stage not in _DIAGNOSTIC_STAGES
                or type(category) is not str or category not in _DIAGNOSTIC_CATEGORIES
                or receipt['status'] != 'incomplete' or receipt['error_type'] != category
                or receipt['reason'] != ('fatal omitted runtime input' if category == 'OmittedInputError' else 'runtime preparation failed')):
            return unknown
        return {'state': 'available', 'stage': stage, 'category': category}
    except BaseException:
        return unknown


def _validated_diagnostic_v2(receipt):
    from .rocm_container_bundle import _DIAGNOSTIC_STAGES, _DIAGNOSTIC_CATEGORIES
    from .rocm_closure_diagnostic import valid
    if type(receipt) is not dict or set(receipt) != {'status', 'error_type', 'reason', 'diagnostic'}:
        return None
    diagnostic = receipt['diagnostic']
    if type(diagnostic) is not dict or set(diagnostic) != {'version', 'stage', 'category', 'reason'}:
        return None
    stage, category, reason = diagnostic['stage'], diagnostic['category'], diagnostic['reason']
    if (type(diagnostic['version']) is not int or diagnostic['version'] != 2
            or type(stage) is not str or stage not in _DIAGNOSTIC_STAGES
            or type(category) is not str or category not in _DIAGNOSTIC_CATEGORIES
            or receipt['status'] != 'incomplete' or receipt['error_type'] != category
            or receipt['reason'] != ('fatal omitted runtime input' if category == 'OmittedInputError' else 'runtime preparation failed')
            or (reason is not None and not valid(reason, stage, category))):
        return None
    return {'state': 'available', 'stage': stage, 'category': category, 'reason': reason}


def _api_failure_diagnostic_v2(c, cleanup, states, outer_end):
    """Separate v5 decoder, with the original single-read and clock bounds."""
    unknown = {'state': 'unknown', 'stage': None, 'category': None, 'reason': None}
    try:
        deadline = min(outer_end - .5, time.monotonic() + .25)
        p.check(deadline)
        if not cleanup or states != {'consumed': True, 'started.json': True,
                                     'complete.json': False, 'incomplete.json': True}:
            return unknown
        path = c.OUTPUT / 'incomplete.json'
        before = p.private(c, path, 'file')
        receipt = strict_json(p.read(path, 8192, deadline))
        if p.private(c, path, 'file') != before:
            return unknown
        p.check(deadline)
        return _validated_diagnostic_v2(receipt) or unknown
    except BaseException:
        return unknown


def _evidence_size(c):
    total = 0
    names = os.listdir(c.EVIDENCE)
    if len(names) > 32:
        raise ValueError('controller evidence entry cap')
    for name in names:
        info = (c.EVIDENCE / name).lstat()
        if stat.S_ISREG(info.st_mode):
            total += info.st_size
    if total > c.META_CAP:
        raise ValueError('controller total metadata cap')
    return total


def _run(c):
    """One literal attempt; exceptions before latching create no experiment artifacts."""
    from .rocm_prepare_binding import _require, _EARLY_V4, _CLOSURE_V5
    _require(c)
    from .rocm_prepare_early import _Early, _Reported
    early = _Early()
    early.enabled = c is _EARLY_V4 or c is _CLOSURE_V5
    clients = logs = server = None
    outer_end = None
    try:
        started = (getattr(sys, '_rwsp_prepare_started', None) if early.enabled
                   else getattr(sys, '_rwsp_prepare_started', time.monotonic()))
        early.stage = 'bootstrap'
        if early.enabled and (type(started) is not float
                or not 0 <= time.monotonic() - started < c.MAIN_SECONDS):
            raise PermissionError('fixed controller clock missing or expired')
        main_end = started + c.MAIN_SECONDS
        outer_end = main_end + c.CLEANUP_SECONDS
        before = resource.getrusage(resource.RUSAGE_SELF)
        early.stage = 'bootstrap'
        _bootstrap(c)
        early.stage = 'source_admission'
        admission = p.admission(c, main_end)
        early.stage = 'clients_init'
        if not early.enabled:
            clients = Clients()
        else:
            clients = Clients.__new__(Clients)
            clients.__init__()
        logs = server = None
        early.stage = 'service_init'
        service = Service(c, clients)
        record = {'status': 'failed', 'started_utc': _utc(), 'started_monotonic': started,
                  'source_admission': admission, 'controller_groups': sorted(os.getgroups()), 'scientific_acceptance': False, 'image_id': None,
                  'build_executable': False, 'retry_authorized': False, 'error': None,
                  'cleanup': {'confirmed': False}, 'api': None, 'samples': [],
                  'api_failure_diagnostic': {'state': 'unknown', 'stage': None, 'category': None}}
        if c is _CLOSURE_V5:
            record['api_failure_diagnostic']['reason'] = None
        latched = False
        try:
            early.stage = 'source_clean'
            _clean(c, clients, main_end, admission)
            early.stage = 'disk_floor'
            _disk(c)
            early.stage = 'interpreter'
            _interpreter(c, main_end)
            early.stage = 'service_absence'
            service.absent(main_end)
            early.stage = 'latch'
            _latch(c, admission, main_end)
            latched = True
            early.stage = 'logs_init'
            logs = ipc.Logs(c)
            clients.drain = logs.drain
            early.stage = 'socket_setup'
            server = ipc.setup_socket(c, main_end)
            early.stage = 'admission_identity'
            nonce = secrets.token_hex(32)
            p.exclusive(c, c.EVIDENCE / 'admission-nonce', nonce.encode(), main_end)
            p.write(c, 'admission-identity.json', {'controller': ipc.process_identity(os.getpid()),
                    'main_deadline': main_end, 'source_admission': admission,
                    'fifo': {name: p.private(c, c.EVIDENCE / (name + '.fifo'), 'fifo') for name in ('stdout', 'stderr')}}, main_end)
            record['launch_utc'] = _utc()
            early.stage = 'child_launch'
            code, _, _ = clients.run(c.LAUNCH, main_end)
            if code:
                raise ValueError('service launch failed; ownership ambiguous')
            early.stage = 'release_accept'
            record['release'] = _accept(c, server, logs, service, {**admission, 'nonce': nonce}, main_end)
            early.stage = 'monitor'
            raw, record['samples'] = _monitor(c, service, logs, main_end)
            early.stage = 'terminal_counters'
            record['terminal'] = counters(c, raw)
            if raw.get('Result') != 'success' or raw.get('ExecMainCode') != '1' or raw.get('ExecMainStatus') != '0':
                raise ValueError('service API exit failed')
            early.stage = 'api_receipts'
            record['api'] = _api_receipts(c, admission, main_end)
            early.stage = 'source_postadmission'
            if p.admission(c, main_end) != admission:
                raise ValueError('source/protocol drift after preparation')
            early.stage = 'source_postclean'
            _clean(c, clients, main_end, admission)
            record['status'] = 'success'
        except BaseException as error:
            early.capture(error)
            record['error'] = {'type': failure_category(error), 'reason': 'preparation failed'}
        finally:
            if latched:
                early.stage = 'unknown'
                # Earlier failures get a bounded cleanup window too, never more than610s total.
                cleanup_end = min(outer_end, time.monotonic() + c.CLEANUP_SECONDS)
                if logs is not None:
                    try:
                        logs.drain()
                    except (OSError, ValueError) as error:
                        early.capture(error)
                        record['status'] = 'failed'
                        record['log_error'] = failure_category(error)
                clients.drain = lambda: None
                record['cleanup'] = service.cleanup(cleanup_end - .5)
                if not record['cleanup']['confirmed'] or clients.ambiguous:
                    record['status'] = 'cleanup_incomplete'
                record['api_states'] = {name: os.path.lexists(c.OUTPUT / name) for name in ('consumed', 'started.json', 'complete.json', 'incomplete.json')}
                read_diagnostic = _api_failure_diagnostic_v2 if c is _CLOSURE_V5 else _api_failure_diagnostic
                record['api_failure_diagnostic'] = read_diagnostic(
                    c, record['cleanup']['confirmed'] and not clients.ambiguous, record['api_states'], outer_end)
                record['clients'] = clients.records
                record['cleanup_monotonic'] = time.monotonic()
                record['wall_seconds'] = time.monotonic() - started
                after = resource.getrusage(resource.RUSAGE_SELF)
                record['accounting'] = {'controller_cpu_seconds': after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime,
                                        'manager_cpu_seconds': None, 'aggregate_cpu_seconds': None,
                                        'controller_inblock': after.ru_inblock - before.ru_inblock,
                                        'controller_oublock': after.ru_oublock - before.ru_oublock,
                                        'scope': 'overlapping counters; IO blocks are not bytes; final receipt tail excluded'}
                try:
                    early.stage = 'final_receipt'
                    retained = _evidence_size(c)
                    if retained + len(p.canonical_json(record)) > c.META_CAP:
                        raise ValueError('final metadata exceeds aggregate cap')
                    p.write(c, 'controller-final.json', record, outer_end)
                except (OSError, ValueError, TimeoutError, MemoryError) as error:
                    early.capture(error)
                    # No fake receipt/success when the OS or remaining budget prevents publication.
                    record['status'] = 'cleanup_incomplete'
            if not early.enabled:
                if server is not None:
                    server.close()
                if logs is not None:
                    logs.close()
                clients.close()
        if record['status'] != 'success':
            early.stage = 'unknown'
            raise RuntimeError('preparation ' + record['status'] + '; preserve exclusive attempt, no retry')
        return record
    except BaseException as error:
        early.capture(error)
        raise
    finally:
        if early.enabled:
            early.finish(clients, server, logs, outer_end)


def run():
    raise PermissionError("legacy preparation entry permanently refused")
