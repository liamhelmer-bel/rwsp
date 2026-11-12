"""Dedicated reviewed external guard. Importing this file performs no operations."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-successor-preparation-protocol')
DIRECTORY = ROOT / 'experiments/20261112-rocm-context-narrow-preparation-v2'
RECIPE_SHA = 'e500b2da49d555155644983487c123aefb45aa3a33bb3161cc0bd6ea38530f9f'
MANIFEST_SHA = '4be0bfe616532fe2b76f8afa43fc7c86494b82ef80c2583b8d2bc6ba4336965f'
PROTOCOL_SHA = 'c5e0bf47da50f0150d5feec6d09df09c85fa6dac15b95409ec66d35701556a69'
REVIEW = ROOT / 'docs/phase4/rocm-successor-preparation-protocol-review.json'
EXTERNAL = ROOT / 'runs/rocm-context-narrow-v2-external.json'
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
    manifest = bounded(ROOT / 'docs/phase4/rocm-narrow-preparation-accepted-source-manifest.json', 65536, deadline)
    if digest(manifest) != MANIFEST_SHA:
        raise ValueError('source manifest drift')
    entries = json.loads(manifest)['files']
    if len(entries) != 150:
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
    recipe = json.loads(recipe_bytes)
    if git('status', '--porcelain', '--untracked-files=normal', '--ignore-submodules=none'):
        raise ValueError('worktree dirty')
    head = git('rev-parse', 'HEAD')
    if git('diff', recipe['accepted_code_commit'], 'HEAD', '--', 'rwsp', 'tests'):
        raise ValueError('reviewed source diff')
    for path, expected in recipe['old_protocols'].items():
        if digest(bounded(ROOT / path, 65536, deadline)) != expected:
            raise ValueError('historical protocol drift')
    approval_bytes = bounded(REVIEW, 65536, deadline)
    approval = json.loads(approval_bytes)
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
    service.absent(deadline)
    if git('rev-parse', 'HEAD') != head or git('status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('last prelaunch drift')
    return {'execution_head': head, 'protocol_sha256': PROTOCOL_SHA, 'argv': argv,
            'protocol_review_sha256': digest(approval_bytes), 'prelaunch_admission': admission}


def main():
    prelaunch_started = time.monotonic()
    prelaunch_deadline = prelaunch_started + 45
    if (sys.flags.optimize or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or sys.executable != INTERPRETER or len(sys.argv) != 1 or Path(__file__) != DIRECTORY / 'launch.py'):
        raise PermissionError('fixed dedicated isolated guard required')
    if os.path.lexists(EXTERNAL):
        raise FileExistsError('external guard already used')
    source_before_imports(prelaunch_deadline)
    sys.pycache_prefix = str(ROOT / 'runs/rocm-narrow-v2-external-bytecode-disabled')
    if os.path.lexists(sys.pycache_prefix):
        raise FileExistsError('external bytecode isolation path exists')
    sys.path.append(str(ROOT))
    from rwsp.rocm_prepare_binding import _SUCCESSOR as c
    from rwsp import rocm_prepare_provenance as p
    from rwsp.rocm_prepare_clients import Clients
    from rwsp.rocm_prepare_service import Service, task_absence, counters
    from rwsp.rocm_prepare_environment import failure_category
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
    try:
        record.update(prelaunch(c, p, clients, service, prelaunch_deadline))
        record['prelaunch_wall_seconds'] = time.monotonic() - prelaunch_started
        argv = record['argv']
        record['controller_started_monotonic'] = time.monotonic()
        code, _, _ = clients.run(argv, time.monotonic() + 615, seconds=615, cap=1024**2)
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
        record['external_clients'] = clients.records
        # Controller owns service mutation. This guard never infers ownership or mutates a unit.
        try:
            final = json.loads(p.read(c.EVIDENCE / 'controller-final.json', c.META_CAP, cleanup_end))
            if (final['source_admission'] != record.get('prelaunch_admission')
                    or final['source_admission']['protocol_sha256'] != PROTOCOL_SHA):
                raise ValueError('controller receipt admission drift')
            record['controller_final'] = {'status': final['status'], 'cleanup': final['cleanup'],
                                          'error': final['error'], 'api': final['api']}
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
