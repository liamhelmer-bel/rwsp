"""Dedicated reviewed external guard. Importing this file performs no operations."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

STARTED = time.monotonic()  # initial stdlib imports excluded; all following prelaunch work included
ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-context-closure-v5')
DIRECTORY = ROOT / 'experiments/20261112-rocm-context-closure-preparation-v5'
RECIPE_SHA = 'ca4e9f26f4d9c5a12f1511f393d33aff1c0258bdf0b7a0f2f4d790d76f14fa54'
MANIFEST_SHA = 'bb96cf3df05e8cf1e642c3b790d5e5ab4933f7b4534cf1a11709a615ee7405d1'
PROTOCOL_SHA = 'e28795111391dfe2cb7dcba343c6b71d149936331789d2a7db7db75d24a954ea'
REVIEW = ROOT / 'docs/phase4/rocm-closure-v5-protocol-review.json'
EXTERNAL = ROOT / 'runs/rocm-context-closure-v5-external.json'
INTERPRETER = '/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError('external metadata deadline')


def bounded(path, limit, deadline):
    """Bounded nofollow local metadata read, with stable regular-file identity."""
    check(deadline)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        check(deadline)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
            raise ValueError('metadata type or cap')
        data = bytearray()
        while len(data) <= limit:
            check(deadline)
            piece = os.read(fd, min(65536, limit + 1 - len(data)))
            if not piece:
                break
            data.extend(piece)
        check(deadline)
        after = os.fstat(fd)
        keys = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_uid', 'st_gid', 'st_mode', 'st_nlink')
        if len(data) > limit or any(getattr(before, key) != getattr(after, key) for key in keys):
            raise ValueError('metadata changed')
        return bytes(data)
    finally:
        os.close(fd)


def source_before_imports(deadline):
    manifest = bounded(ROOT / 'docs/phase4/rocm-closure-v5-accepted-source-manifest.json', 65536, deadline)
    if digest(manifest) != MANIFEST_SHA:
        raise ValueError('source manifest drift')
    entries = json.loads(manifest)['files']
    if len(entries) != 192:
        raise ValueError('source count')
    for prefix in ('rwsp', 'tests'):
        check(deadline)
        root_info = (ROOT / prefix).lstat()
        if not stat.S_ISDIR(root_info.st_mode):
            raise ValueError('source root type')
    expected = set()
    for row in entries:
        check(deadline)
        name = row['path']
        if not name.startswith(('rwsp/', 'tests/')) or any(x in ('', '.', '..') for x in name.split('/')) or name in expected:
            raise ValueError('source name')
        expected.add(name)
        path = ROOT / name
        data = bounded(path, 1024**2, deadline)
        info = path.lstat()
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        mode = '100755' if info.st_mode & 0o111 else '100644'
        if digest(data) != row['sha256'] or len(data) != row['size_bytes'] or blob != row['git_blob'] or mode != row['mode']:
            raise ValueError('source content drift')
    found = set()
    for prefix in ('rwsp', 'tests'):
        check(deadline)
        for parent, dirs, names in os.walk(ROOT / prefix, followlinks=False):
            check(deadline)
            dirs[:] = [name for name in dirs if name != '__pycache__']
            if any((Path(parent) / name).is_symlink() for name in dirs + names):
                raise ValueError('source tree link')
            found.update(str((Path(parent) / name).relative_to(ROOT)) for name in names)
            if len(found) > 1024:
                raise ValueError('source entry cap')
    if found != expected:
        raise ValueError('source set drift')


def exclusive(value):
    payload = json.dumps(value, indent=2).encode() + b'\n'
    if len(payload) > 1024**2:
        raise ValueError('external receipt cap')
    fd = os.open(EXTERNAL, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(payload)
        output.flush()
        os.fsync(output.fileno())


def prelaunch(c, p, clients, service, deadline):
    check(deadline)
    def git(*args):
        code, stdout, _ = clients.run(['/usr/bin/git', '-C', str(ROOT), *args], deadline, seconds=5, cap=65536)
        if code:
            raise ValueError('git admission failed')
        return stdout.decode().strip()
    recipe_bytes = bounded(DIRECTORY / 'execution-recipe.json', 65536, deadline)
    if digest(recipe_bytes) != RECIPE_SHA:
        raise ValueError('recipe drift')
    recipe = strict(recipe_bytes)
    if git('status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=none'):
        raise ValueError('worktree dirty')
    head = git('rev-parse', 'HEAD')
    if git('diff', recipe['accepted_code_commit'], 'HEAD', '--', 'rwsp', 'tests'):
        raise ValueError('reviewed source diff')
    for path, expected in recipe['old_protocols'].items():
        if digest(bounded(ROOT / path, 65536, deadline)) != expected:
            raise ValueError('historical protocol drift')
    approval_bytes = bounded(REVIEW, 65536, deadline)
    approval = strict(approval_bytes)
    if (approval['status'] != 'GO' or approval['protocol_sha256'] != PROTOCOL_SHA
            or approval['driver_sha256'] != digest(bounded(DIRECTORY / 'launch.py', 65536, deadline))
            or approval['recipe_sha256'] != RECIPE_SHA):
        raise ValueError('external approval identity')
    raw = bounded(Path(approval['raw_path']), 2 * 1024**2, deadline)
    if digest(raw) != approval['raw_sha256'] or len(raw) != approval['raw_size_bytes']:
        raise ValueError('protocol review raw drift')
    admission = p.admission(c, deadline)
    if admission['execution_head'] != head or admission['protocol_sha256'] != PROTOCOL_SHA:
        raise ValueError('external admission differs')
    argv = ['/usr/bin/env', '-i', 'HOME=/home/openclaw', 'LANG=C.UTF-8', 'PATH=/usr/bin:/bin', *c.CONTROLLER]
    import tomllib
    if tomllib.loads(bounded(c.PROTOCOL, 65536, deadline).decode())['execution']['controller_argv'] != argv:
        raise ValueError('literal controller argv differs')
    for path in (c.EVIDENCE, c.OUTPUT):
        if os.path.lexists(path):
            raise FileExistsError('attempt already consumed')
    from rwsp.rocm_prepare_closure_parents import admit
    admit(deadline)
    with p.fs.open_absolute(str(ROOT / 'artifacts'), p.fs.Budget(deadline)) as fd:
        info = os.fstatvfs(fd)
        if info.f_bavail * info.f_frsize < 100 * 1024**3:
            raise ValueError('destination free disk below fixed floor')
    service.absent(deadline)
    if git('rev-parse', 'HEAD') != head or git('status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('last prelaunch drift')
    return {'execution_head': head, 'protocol_sha256': PROTOCOL_SHA, 'argv': argv,
            'protocol_review_sha256': digest(approval_bytes), 'prelaunch_admission': admission}


RELEASE = ROOT / 'runs/reviews/diagnostic-v5-root-release.json'
EXTERNAL_ADMISSION = ROOT / 'runs/reviews/diagnostic-v5-external-admission.json'
GIT_ENV = {'PATH':'/usr/bin:/bin','HOME':'/home/openclaw','LANG':'C.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}


def strict(payload):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    return json.loads(payload, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))


def external_inputs(deadline):
    check(deadline)
    if os.getresuid() != (1001,) * 3 or os.getresgid() != (1004,) * 3 or sorted(os.getgroups()) != [1002,1004,1005]:
        raise PermissionError('external inherited credentials')
    interpreter = bounded(Path(INTERPRETER), 32 * 1024**2, deadline)
    if len(interpreter) != 21609352 or digest(interpreter) != '6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':
        raise ValueError('interpreter identity')
    release = strict(bounded(RELEASE, 65536, deadline))
    if set(release) != {'execution_head','freeze_commit','protocol_sha256','source_sha256','protocol_review_sha256','files','released'} or release['released'] is not True:
        raise ValueError('root release schema')
    def git(*args):
        check(deadline)
        result = subprocess.run(['/usr/bin/git','-C',str(ROOT),*args],capture_output=True,env=GIT_ENV,timeout=min(5,deadline-time.monotonic()))
        if result.returncode or result.stderr or len(result.stdout)>1024**2:
            raise ValueError('external Git admission')
        check(deadline)
        return result.stdout
    if git('rev-parse','HEAD').decode().strip() != release['execution_head'] or git('status','--porcelain'):
        raise ValueError('root execution HEAD')
    protocol = bounded(DIRECTORY/'protocol.toml',65536,deadline)
    if digest(protocol) != PROTOCOL_SHA or release['protocol_sha256'] != PROTOCOL_SHA or protocol != git('show',release['freeze_commit']+':experiments/20261112-rocm-context-closure-preparation-v5/protocol.toml'):
        raise ValueError('root protocol freeze')
    git('merge-base','--is-ancestor',release['freeze_commit'],release['execution_head'])
    if set(release['files']) != {'launch.py','external-postcheck.py','execution-recipe.json'}:
        raise ValueError('root file set')
    for name,pin in release['files'].items():
        if set(pin) != {'sha256','size_bytes'} or type(pin['size_bytes']) is not int:
            raise ValueError('root file pin schema')
        payload = bounded(DIRECTORY/name,65536,deadline)
        if len(payload)!=pin['size_bytes'] or digest(payload)!=pin['sha256']:
            raise ValueError('root file pin')
    approval_bytes = bounded(REVIEW,65536,deadline)
    approval = strict(approval_bytes)
    if digest(approval_bytes)!=release['protocol_review_sha256'] or approval['status']!='GO' or approval['protocol_sha256']!=PROTOCOL_SHA or approval['protocol_freeze_commit']!=release['freeze_commit']:
        raise ValueError('root protocol review')
    raw = bounded(Path(approval['raw_path']),2*1024**2,deadline)
    if len(raw)!=approval['raw_size_bytes'] or digest(raw)!=approval['raw_sha256']:
        raise ValueError('root protocol raw')
    recipe_bytes = bounded(DIRECTORY/'execution-recipe.json',65536,deadline)
    if digest(recipe_bytes) != RECIPE_SHA:
        raise ValueError('recipe drift')
    recipe = strict(recipe_bytes)
    for pin in recipe['review_inventory']:
        metadata = bounded(Path(pin['path']),2*1024**2,deadline)
        if len(metadata) != pin['size_bytes'] or digest(metadata) != pin['sha256']:
            raise ValueError('code review inventory drift')
    for path, expected in recipe['old_protocols'].items():
        if digest(bounded(ROOT/path,65536,deadline)) != expected:
            raise ValueError('historical protocol drift')
    source_review = strict(bounded(ROOT/'docs/phase4/rocm-closure-v5-code-review.json',65536,deadline))
    source_map = json.dumps(source_review['source_files'],sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if digest(source_map)!=release['source_sha256']:
        raise ValueError('root source map')
    return release


def consume_external(admission, deadline):
    check(deadline)
    payload=json.dumps(admission,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if len(payload)>65536:
        raise ValueError('external admission cap')
    fd=os.open(EXTERNAL_ADMISSION,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as output:
        output.write(payload); output.flush(); os.fsync(output.fileno())


def main():
    prelaunch_started = STARTED
    prelaunch_deadline = prelaunch_started + 45
    if (sys.flags.optimize or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or sys.executable != INTERPRETER or len(sys.argv) != 1 or Path(__file__) != DIRECTORY / 'launch.py'):
        raise PermissionError('fixed dedicated isolated guard required')
    if os.path.lexists(EXTERNAL) or os.path.lexists(EXTERNAL_ADMISSION):
        raise FileExistsError('external guard already used')
    source_before_imports(prelaunch_deadline)
    root_release = external_inputs(prelaunch_deadline)
    sys.pycache_prefix = str(ROOT / 'runs/rocm-closure-v5-external-bytecode-disabled')
    if os.path.lexists(sys.pycache_prefix):
        raise FileExistsError('external bytecode isolation path exists')
    sys.path.append(str(ROOT))
    from rwsp.rocm_prepare_binding import _CLOSURE_V5 as c
    from rwsp import rocm_prepare_provenance as p
    from rwsp.rocm_prepare_clients import Clients
    from rwsp.rocm_prepare_service import Service, task_absence, counters
    from rwsp.rocm_prepare_environment import failure_category
    from rwsp.rocm_prepare_early import decode
    from rwsp import rocm_prepare_clients, rocm_prepare_service
    for module in (p, rocm_prepare_clients, rocm_prepare_service):
        if Path(module.__file__).parent != ROOT / 'rwsp':
            raise ValueError('import origin')
    check(prelaunch_deadline)
    clients = Clients()
    service = Service(c, clients)
    record = {'schema_version': 1, 'status': 'failed', 'source_before_imports': True,
              'controller_returncode': None, 'first_failure': None, 'controller_final': None,
              'external_cleanup': {'confirmed_absent': False, 'errors': []}, 'unit_identity': None, 'service_tasks_absent': None,
              'scientific_acceptance': False, 'retry_authorized': False,
              'scope': 'External pre/post read-only admission separate from controller600main+10cleanup clipped610; external615guard and10cleanup do not extend controller budget.'}
    captured_stdout = captured_stderr = None
    controller_record_index = None
    try:
        record.update(prelaunch(c, p, clients, service, prelaunch_deadline))
        if record['execution_head'] != root_release['execution_head']:
            raise ValueError('release and production admission differ')
        consume_external({'execution_head':record['execution_head'],'protocol_sha256':PROTOCOL_SHA,'released':True},prelaunch_deadline)
        record['prelaunch_wall_seconds'] = time.monotonic() - prelaunch_started
        argv = record['argv']
        record['controller_started_monotonic'] = time.monotonic()
        controller_record_index = len(clients.records)
        code, captured_stdout, captured_stderr = clients.run(argv, time.monotonic() + 615, seconds=615, cap=512)
        record['controller_returncode'] = code
        if code:
            raise ValueError('controller unsuccessful')
        record['status'] = 'controller_returned_zero'
    except BaseException as error:
        record['first_failure'] = failure_category(error)
    finally:
        cleanup_end = time.monotonic() + 10
        cleanup_started = time.monotonic()
        try:
            record['external_cleanup'] = clients.cleanup(cleanup_end)
        except BaseException as error:
            category = failure_category(error)
            record['external_cleanup']['errors'].append(category)
            if record['first_failure'] is None:
                record['first_failure'] = category
        # A cap/error may observe only a prefix; do not publish it as an exact byte count.
        if captured_stdout is None and controller_record_index is not None:
            for item in clients.records[controller_record_index:]:
                item['stdout_bytes'] = item['stderr_bytes'] = None
        record['external_clients'] = clients.records
        # Controller owns service mutation. This guard never infers ownership or mutates a unit.
        try:
            final = json.loads(p.read(c.EVIDENCE / 'controller-final.json', c.META_CAP, cleanup_end))
            if (final['source_admission'] != record.get('prelaunch_admission')
                    or final['source_admission']['protocol_sha256'] != PROTOCOL_SHA):
                raise ValueError('controller receipt admission drift')
            record['controller_final'] = {'status': final['status'], 'cleanup': final['cleanup'],
                                          'error': final['error'], 'api': final['api'],
                                          'api_failure_diagnostic': final.get('api_failure_diagnostic')}
            record['unit_identity'] = final.get('release', {}).get('unit_identity')
        except BaseException as error:
            record['final_receipt_error'] = failure_category(error)
        try:
            raw = service.show(cleanup_end)
            record['post_service'] = counters(c, raw)
            record['service_tasks_absent'] = task_absence(c, cleanup_end)
        except BaseException as error:
            record['post_service_error'] = failure_category(error)
        try:
            clients.close()
        except BaseException as error:
            category = failure_category(error)
            record['external_close_error'] = category
            record['external_cleanup']['confirmed_absent'] = False
            if record['first_failure'] is None:
                record['first_failure'] = category
        record['external_cleanup_wall_seconds'] = time.monotonic() - cleanup_started
    # Decode only after this owned client's exit/cleanup outcome is recorded.
    # Capture errors retain null counts. No raw bytes or arbitrary rejected text persist.
    record['early_diagnostic'] = decode(captured_stdout, captured_stderr, record['controller_returncode'])
    captured_stdout = captured_stderr = None
    # Read-only final source/review check; outside runtime and cleanup budgets, bounded30s.
    post_started = time.monotonic()
    post_deadline = post_started + 30
    try:
        source_before_imports(post_deadline)
        if p.admission(c, post_deadline) != record.get('prelaunch_admission'):
            raise ValueError('post source admission drift')
        record['post_admission_matches'] = True
    except BaseException as error:
        record['post_admission_matches'] = False
        record['post_admission_error'] = failure_category(error)
        if record['first_failure'] is None:
            record['first_failure'] = failure_category(error)
    record['post_admission_wall_seconds'] = time.monotonic() - post_started
    record['prelaunch_wall_seconds'] = record.get('prelaunch_wall_seconds', None)
    record['metadata_scope'] = 'Whole prelaunch45s clock begins before source checks/imports; whole postread30s begins before source scan; synchronous kernel calls cannot guarantee physical termination. Final receipt serialization tail excluded.'
    final = record['controller_final']
    if (record['controller_returncode'] == 0 and record['first_failure'] is None and final
            and final['status'] == 'success' and final['cleanup']['confirmed']
            and record['unit_identity'] is not None and record['external_cleanup']['confirmed_absent']
            and not clients.ambiguous and record['service_tasks_absent'] is not None
            and record['post_admission_matches']):
        record['status'] = 'success'
    else:
        record['status'] = 'failed_or_cleanup_incomplete'
    exclusive(record)
    print(json.dumps({'status': record['status'], 'controller_returncode': record['controller_returncode'],
                      'first_failure': record['first_failure'], 'receipt_path': str(EXTERNAL)}))
    return 0 if record['status'] == 'success' else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit('external guard failed; preserve all attempt states') from None
