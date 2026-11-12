"""Independent stdlib source/review/HEAD postcheck; never imports repository modules."""
import hashlib,json,os,stat,subprocess,sys,time
from pathlib import Path
STARTED=time.monotonic()
ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-context-closure-v5')

DIRECTORY = ROOT / 'experiments/20261112-rocm-context-closure-preparation-v5'

RECIPE_SHA = 'ca4e9f26f4d9c5a12f1511f393d33aff1c0258bdf0b7a0f2f4d790d76f14fa54'

MANIFEST_SHA = 'bb96cf3df05e8cf1e642c3b790d5e5ab4933f7b4534cf1a11709a615ee7405d1'

PROTOCOL_SHA = 'e28795111391dfe2cb7dcba343c6b71d149936331789d2a7db7db75d24a954ea'

REVIEW = ROOT / 'docs/phase4/rocm-closure-v5-protocol-review.json'

INTERPRETER = '/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'

RELEASE = ROOT / 'runs/reviews/diagnostic-v5-root-release.json'

GIT_ENV = {'PATH':'/usr/bin:/bin','HOME':'/home/openclaw','LANG':'C.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}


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

END=STARTED+30
record={'schema_version':1,'status':'incomplete','failure':None,'source_files':None,'wall_seconds':None,'cap_seconds':30,'scope':'separate stdlib-only source/protocol/review/HEAD postcheck; initial stdlib and final serialization/write excluded, kernel IO not preemptible'}
try:
    if sys.orig_argv != [INTERPRETER,'-I','-B','-S',str(DIRECTORY/'external-postcheck.py')] or sys.executable!=INTERPRETER or sys.flags.optimize or not(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise PermissionError('fixed postcheck invocation')
    source_before_imports(END)
    release=external_inputs(END)
    source_before_imports(END)
    record.update(status='PASS',source_files=192,execution_head=release['execution_head'],protocol_sha256=PROTOCOL_SHA,source_sha256=release['source_sha256'])
except BaseException:
    record['failure']='POSTSOURCE_VERIFICATION_FAILURE'
record['wall_seconds']=time.monotonic()-STARTED
payload=json.dumps(record,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
if len(payload)>65536:
    raise ValueError('postcheck receipt cap')
fd=os.open(ROOT/'runs/rocm-context-closure-v5-external-postcheck.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
with os.fdopen(fd,'wb') as output:
    output.write(payload);output.flush();os.fsync(output.fileno())
print(json.dumps(record,sort_keys=True))
raise SystemExit(0 if record['status']=='PASS' else 1)
