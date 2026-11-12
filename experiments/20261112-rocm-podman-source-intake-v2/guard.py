"""Fixed source-intake transport guards. Importing performs no I/O."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import tomllib

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-podman-source-intake-v2')
ATTEMPT = '20261112-rocm-podman-source-intake-v2'
DIRECTORY = ROOT / 'experiments' / ATTEMPT
MANIFEST_SHA = 'd7cecbd8982cad9c468147294ac62622be958a5e5c0c789689440d77c4103793'
INTERPRETER = '/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'
RELEASE = ROOT / 'runs/reviews/rocm-source-intake-v2-root-release.json'
REVIEW = ROOT / 'docs/phase4/rocm-source-intake-v2-protocol-review.json'
EXTERNAL = ROOT / 'runs/rocm-source-intake-v2-external-admission.json'
INVOCATION = ROOT / 'runs/rocm-source-intake-v2-invocation.json'
POSTCHECK = ROOT / 'runs/rocm-source-intake-v2-external-postcheck.json'
OUTCOME = ROOT / 'runs/rocm-source-intake-v2-external-outcome.json'
FILES = {'guard.py','launch.py','unit-gate.py','external-postcheck.py','execution-recipe.json'}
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
    manifest = bounded(ROOT / 'docs/phase4/rocm-source-intake-v2-accepted-source-manifest.json', 65536, deadline)
    if digest(manifest) != MANIFEST_SHA:
        raise ValueError('source manifest drift')
    entries = json.loads(manifest)['files']
    if len(entries) != 193:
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



def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def strict(payload):
    def pairs(items):
        value = {}
        for key,item in items:
            if key in value:
                raise ValueError('duplicate key')
            value[key] = item
        return value
    return json.loads(payload,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))


def private(path, deadline):
    value = path.lstat()
    if not stat.S_ISREG(value.st_mode) or value.st_uid != 1001 or stat.S_IMODE(value.st_mode) != 0o600 or value.st_nlink != 1:
        raise PermissionError('private file')
    return bounded(path,65536,deadline)


def pin_bytes(path, pin, deadline, maximum=65536):
    if set(pin) != {'sha256','size_bytes','git_blob','mode'} or type(pin['size_bytes']) is not int:
        raise ValueError('driver pin schema')
    data=bounded(path,maximum,deadline)
    blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    mode='100755' if path.lstat().st_mode & 0o111 else '100644'
    if len(data)!=pin['size_bytes'] or digest(data)!=pin['sha256'] or blob!=pin['git_blob'] or mode!=pin['mode']:
        raise ValueError('driver pin')
    return data


def git(deadline,*args):
    # Source checkout is trusted and fixed; keep both streams bounded while reading.
    import selectors
    check(deadline)
    process=subprocess.Popen(['/usr/bin/git','-C',str(ROOT),*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=GIT_ENV,start_new_session=True)
    streams={process.stdout:bytearray(),process.stderr:bytearray()}
    selector=selectors.DefaultSelector()
    for stream in streams:
        os.set_blocking(stream.fileno(),False)
        selector.register(stream,selectors.EVENT_READ)
    end=min(deadline,time.monotonic()+5)
    try:
        while selector.get_map():
            check(end)
            for key,_ in selector.select(min(.05,max(0,end-time.monotonic()))):
                block=os.read(key.fd,65536)
                if not block:
                    selector.unregister(key.fileobj)
                else:
                    streams[key.fileobj].extend(block)
                    if sum(map(len,streams.values()))>1024**2:
                        raise ValueError('Git output cap')
        if process.wait(timeout=max(.001,end-time.monotonic())) or streams[process.stderr]:
            raise ValueError('Git verification')
        check(end)
        return bytes(streams[process.stdout])
    finally:
        selector.close()
        if process.poll() is None:
            import signal
            os.killpg(process.pid,signal.SIGKILL)
            process.wait(timeout=max(.001,deadline-time.monotonic()))
        for stream in streams:
            stream.close()


def inputs(deadline):
    check(deadline)
    if os.getresuid()!=(1001,)*3 or os.getresgid()!=(1004,)*3 or sorted(os.getgroups())!=[1002,1004,1005]:
        raise PermissionError('credentials')
    data=bounded(Path(INTERPRETER),32*1024**2,deadline)
    if len(data)!=21609352 or digest(data)!='6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':
        raise ValueError('interpreter pin')
    source_before_imports(deadline)
    release=strict(private(RELEASE,deadline))
    fields={'schema_version','released','execution_head','freeze_commit','protocol_sha256','source_sha256','protocol_review_sha256','approval_record_sha256','files','service_argv_sha256'}
    if set(release)!=fields or release['schema_version']!=1 or release['released'] is not True or set(release['files'])!=FILES:
        raise ValueError('root release schema')
    for name,pin in release['files'].items():
        pin_bytes(DIRECTORY/name,pin,deadline)
    recipe_data=bounded(DIRECTORY/'execution-recipe.json',65536,deadline)
    recipe=strict(recipe_data)
    if set(recipe['drivers'])!=FILES-{'execution-recipe.json'}:
        raise ValueError('recipe driver set')
    for name,pin in recipe['drivers'].items():
        if pin!=release['files'][name]:
            raise ValueError('recipe/release driver pin')
    if digest(canonical(recipe['service_argv']))!=release['service_argv_sha256']:
        raise ValueError('service argv')
    if git(deadline,'rev-parse','HEAD').decode().strip()!=release['execution_head'] or git(deadline,'status','--porcelain','--untracked-files=normal','--ignore-submodules=none'):
        raise ValueError('clean execution HEAD')
    git(deadline,'merge-base','--is-ancestor',release['freeze_commit'],release['execution_head'])
    if recipe_data!=git(deadline,'show',release['freeze_commit']+':experiments/'+ATTEMPT+'/execution-recipe.json'):
        raise ValueError('recipe freeze')
    paths=['experiments/'+ATTEMPT+'/'+name for name in sorted(FILES)]
    rows=git(deadline,'ls-tree',release['execution_head'],'--',*paths).decode().splitlines()
    if len(rows)!=len(FILES):
        raise ValueError('driver Git tree count')
    for row in rows:
        metadata,name=row.split('\t',1)
        mode,kind,blob=metadata.split(' ')
        pin=release['files'][Path(name).name]
        if kind!='blob' or mode!=pin['mode'] or blob!=pin['git_blob']:
            raise ValueError('driver HEAD tree binding')
    if git(deadline,'diff',recipe['accepted_code_commit'],'HEAD','--','rwsp','tests'):
        raise ValueError('accepted source changed')
    protocol=bounded(DIRECTORY/'protocol.toml',256*1024,deadline)
    if digest(protocol)!=release['protocol_sha256'] or digest(protocol)!=recipe['protocol']['sha256'] or len(protocol)!=recipe['protocol']['size_bytes']:
        raise ValueError('protocol pin')
    if protocol!=git(deadline,'show',release['freeze_commit']+':experiments/'+ATTEMPT+'/protocol.toml'):
        raise ValueError('protocol freeze')
    gate_comment='# unit_gate_pin = '+canonical(release['files']['unit-gate.py']).decode()
    if protocol.decode().splitlines().count(gate_comment)!=1:
        raise ValueError('protocol gate comment')
    review_data=bounded(REVIEW,65536,deadline)
    review=strict(review_data)
    if (digest(review_data)!=release['protocol_review_sha256'] or review['status']!='GO'
            or review['protocol_sha256']!=release['protocol_sha256'] or review['protocol_freeze_commit']!=release['freeze_commit']
            or review['drivers']!=recipe['drivers'] or review['recipe_sha256']!=digest(recipe_data)
            or review['recipe_size_bytes']!=len(recipe_data)):
        raise ValueError('actual protocol review')
    raw=bounded(ROOT/'runs/reviews/rocm-source-intake-v2-protocol-accepted.jsonl',2*1024**2,deadline)
    if digest(raw)!=review['raw_sha256'] or len(raw)!=review['raw_size_bytes']:
        raise ValueError('protocol raw pin')
    code=strict(bounded(ROOT/'docs/phase4/rocm-source-intake-v2-code-review.json',65536,deadline))
    if digest(canonical(code['source_files']))!=release['source_sha256']:
        raise ValueError('source map pin')
    for name,sha in recipe['historical_protocols'].items():
        if digest(bounded(ROOT/name,256*1024,deadline))!=sha:
            raise ValueError('historical protocol changed')
    approval=private(ROOT/'runs/rocm-source-intake-v2-human-approval.json',deadline)
    if digest(approval)!=release['approval_record_sha256']:
        raise ValueError('approval record pin')
    return release,recipe,tomllib.loads(protocol.decode())


def write(path,value,deadline):
    check(deadline)
    data=canonical(value)
    if len(data)>65536:
        raise ValueError('receipt cap')
    # Validate every absolute parent without following links; no directories created.
    parent=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for part in path.parent.parts[1:]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
            os.close(parent)
            parent=child
        fd=os.open(path.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
        try:
            os.fchmod(fd,0o600)
            info=os.fstat(fd)
            if info.st_uid!=1001 or info.st_nlink!=1 or not stat.S_ISREG(info.st_mode):
                raise PermissionError('new receipt identity')
            offset=0
            while offset<len(data):
                check(deadline)
                offset+=os.write(fd,data[offset:])
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def library(deadline):
    check(deadline)
    sys.pycache_prefix=str(ROOT/'runs'/ATTEMPT/'bytecode-disabled')
    if os.path.lexists(sys.pycache_prefix):
        raise FileExistsError('bytecode prefix')
    sys.path.insert(0,str(ROOT))
    from rwsp import rocm_source_intake_contract as c
    from rwsp import rocm_source_intake_admission as a
    from rwsp import rocm_prepare_provenance as p
    from rwsp import rocm_prepare_ipc as ipc
    from rwsp import rocm_context_fs as fs
    from rwsp import rocm_context_identity as identity
    return c,a,p,ipc,fs,identity


def unit_gate():
    if dict(os.environ)!={'HOME':'/home/openclaw','LANG':'C.UTF-8','PATH':'/usr/bin:/bin'}:
        raise PermissionError('fixed unit environment')
    started=getattr(sys,'_rwsp_source_started',None)
    if type(started) is not float or not 0<=time.monotonic()-started<180:
        raise PermissionError('shared bootstrap clock')
    deadline=started+180
    release,recipe,protocol=inputs(deadline)
    if sys.orig_argv!=recipe['unit_argv'] or sys.argv!=[str(DIRECTORY/'unit-gate.py')]:
        raise PermissionError('fixed unit argv')
    invocation=strict(private(INVOCATION,deadline))
    if invocation!={'execution_head':release['execution_head'],'protocol_sha256':release['protocol_sha256'],'service_argv_sha256':release['service_argv_sha256'],'one_attempt':True}:
        raise PermissionError('exclusive invocation release')
    if os.path.lexists(EXTERNAL):
        raise FileExistsError('external admission consumed')
    c,a,p,ipc,fs,identity=library(deadline)
    a.limits()
    a._self_credentials(deadline)
    properties=a.cgroup(deadline)
    payload=p.read(c.PROTOCOL,256*1024,deadline)
    if set(protocol)!={'intake','source_manifest','reviews'} or canonical(protocol['intake'])!=canonical(c.fixed_protocol()):
        raise ValueError('closed real protocol')
    records=p.source_files(c,protocol,deadline)
    review_sha=a._reviews(protocol,payload,records,deadline)
    commit=identity.source_commit(c.ROOT,fs.Budget(deadline))
    if commit!=release['execution_head'] or p.sha(canonical(records))!=release['source_sha256'] or review_sha!=release['protocol_review_sha256']:
        raise ValueError('gate root release binding')
    controller=ipc.process_identity(os.getpid())
    expected={'execution_head':commit,'tracked_clean':True,'source_sha256':p.sha(canonical(records)),
              'protocol_sha256':p.sha(payload),'protocol_review_sha256':review_sha,
              'worker_argv_sha256':p.sha(canonical(c.bootstrap(True))), 'cgroup':properties,
              'controller':{'pid':os.getpid(),'start':controller['start']},'unit_user_uid':c.UID,'unit_group_gid':c.GID,
              'approval_record_sha256':a._approval(p.sha(payload),deadline)}
    if expected['approval_record_sha256']!=release['approval_record_sha256']:
        raise ValueError('gate approval release')
    if os.path.lexists(c.EVIDENCE):
        raise FileExistsError('attempt consumed')
    write(EXTERNAL,expected,deadline)
    if a.admission(deadline)['execution_head']!=commit:
        raise ValueError('actual controller admission')
    from rwsp.rocm_source_intake import main
    return main()  # same PID, same original started clock, no exec/fork/reset


def launch():
    started=time.monotonic()
    prelaunch=started+45
    release,recipe,_=inputs(prelaunch)
    if sys.orig_argv!=recipe['launch_argv'] or sys.argv!=[str(DIRECTORY/'launch.py')]:
        raise PermissionError('fixed launcher argv')
    for path in (INVOCATION,EXTERNAL,OUTCOME,POSTCHECK,ROOT/'runs'/ATTEMPT):
        if os.path.lexists(path):
            raise FileExistsError('one invocation already consumed')
    c,a,p,ipc,fs,identity=library(prelaunch)
    a._approval(release['protocol_sha256'],prelaunch)
    from rwsp.rocm_prepare_clients import Clients
    from rwsp.rocm_prepare_service import task_absence
    clients=Clients()
    try:
        code,out,err=clients.run(recipe['unit_absence_argv'],prelaunch,seconds=5,cap=65536)
        fields=dict(line.split('=',1) for line in out.decode().splitlines())
        expected={'Id':c.UNIT,'LoadState':'not-found','ActiveState':'inactive','SubState':'dead','ControlGroup':'','MainPID':'0'}
        if code not in (0,1) or err or fields!=expected:
            raise PermissionError('fixed unit not absent')
        task_absence(c,prelaunch)
        # Auth is consumed before launch, including a failed service invocation.
        write(INVOCATION,{'execution_head':release['execution_head'],'protocol_sha256':release['protocol_sha256'],'service_argv_sha256':release['service_argv_sha256'],'one_attempt':True},prelaunch)
        launched=time.monotonic()
        outer=launched+190
        result={'schema_version':1,'status':'incomplete','reason':'SERVICE_FAILURE','retry':False,
                'service_returncode':None,'early_failure':None,'absence':None,'postcheck_returncode':None,
                'service_counters':None,'counter_reason':'manager counters unavailable after collect; overlapping CPU scopes are not summed',
                'outer_seconds':190,'main_seconds':180,'cleanup_seconds':10,'wall_seconds':None}
        try:
            code,out,err=clients.run(recipe['service_argv'],outer,seconds=max(.001,outer-time.monotonic()),cap=65536)
            result['service_returncode']=code
            if out:
                raise ValueError('unexpected controller stdout')
            if err:
                try:
                    early=strict(err)
                    if (set(early)=={'status','stage','category','detail_unknown'} and early['status']=='incomplete'
                            and early['stage'] in ('LIMITS','ADMISSION','FREE_DISK','ATTEMPT_CREATE','LATCH','RELEASE','WORKER','SOURCE_POST','COMPLETE','WORKER_INCOMPLETE')
                            and early['category'] in ('before_latch','receipt_unavailable') and early['detail_unknown'] is True):
                        result['early_failure']=early
                except (ValueError,TypeError):
                    pass  # arbitrary service/manager stderr is deliberately not published
            result['absence']=task_absence(c,outer)
            cleanup=clients.cleanup(outer)
            if not cleanup['confirmed_absent']:
                raise ValueError('external client cleanup')
            if code==0 and not err:
                final=strict(private(c.EVIDENCE/'controller-final.json',outer))
                if final['status']=='complete' and final['stage']=='COMPLETE' and final['cleanup']['confirmed_absent'] and final['retry'] is False:
                    result.update(status='complete',reason=None)
        except BaseException:
            result.update(status='incomplete',reason='SERVICE_OR_CLEANUP_FAILURE')
        finally:
            result['wall_seconds']=time.monotonic()-launched
            try:
                cleanup=clients.cleanup(outer)
                if not cleanup['confirmed_absent']:
                    result.update(status='incomplete',reason='EXTERNAL_CLEANUP_FAILURE')
            except BaseException:
                result.update(status='incomplete',reason='EXTERNAL_CLEANUP_UNKNOWN')
        # The next launched operation is the independent stdlib-only postcheck.
        post_deadline=time.monotonic()+30
        code,stdout,stderr=clients.run(recipe['postcheck_argv'],post_deadline,seconds=max(.001,post_deadline-time.monotonic()),cap=65536)
        result['postcheck_returncode']=code
        post=strict(private(POSTCHECK,post_deadline))
        if code or stderr or post['status']!='PASS':
            result.update(status='incomplete',reason='INDEPENDENT_POSTCHECK_FAILURE')
        write(OUTCOME,result,post_deadline)
        print(canonical(result).decode())
        return 0 if result['status']=='complete' else 1
    finally:
        clients.close()


def postcheck():
    started=time.monotonic()
    deadline=started+30
    result={'schema_version':1,'status':'incomplete','failure':'POSTCHECK_FAILURE','source_files':None,
            'wall_seconds':None,'cap_seconds':30,'scope':'independent stdlib-only source, drivers, protocol, reviews and clean HEAD; serialization/write excluded'}
    try:
        release,recipe,_=inputs(deadline)
        if sys.orig_argv!=recipe['postcheck_argv'] or sys.argv!=[str(DIRECTORY/'external-postcheck.py')]:
            raise PermissionError('fixed postcheck argv')
        source_before_imports(deadline)
        result.update(status='PASS',failure=None,source_files=193,execution_head=release['execution_head'],protocol_sha256=release['protocol_sha256'],source_sha256=release['source_sha256'])
    except BaseException:
        pass
    result['wall_seconds']=time.monotonic()-started
    write(POSTCHECK,result,deadline)
    print(canonical(result).decode())
    return 0 if result['status']=='PASS' else 1
