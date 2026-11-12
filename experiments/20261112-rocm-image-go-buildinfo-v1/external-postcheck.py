"""Fixed external source/review checks; no target/ancestor I/O in this file."""
import hashlib,json,os,stat,subprocess,sys,time,tomllib
from pathlib import Path
STARTED=time.monotonic()
ROOT=Path('/home/openclaw/repos/rwsp-phase4-rocm-image-go-buildinfo-v1')
EXP=ROOT/'experiments/20261112-rocm-image-go-buildinfo-v1'
PYTHON='/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'
BASE='c9491ce1a17f8d3dbccbedc9ef9e9fd6a7a2a2bf'
PROTO='ea8706ddd03cfb19b9f9917063a320f71e7953497137cd912fdad62ff1a1e091'
RELEASE=ROOT/'runs/reviews/go-metadata-root-release.json'
GIT_ENV={'PATH':'/usr/bin:/bin','HOME':'/home/openclaw','LANG':'C.UTF-8','LC_ALL':'C.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0'}
sha=lambda b:hashlib.sha256(b).hexdigest()
canonical=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def check():
    if time.monotonic()>=END:raise TimeoutError('EXTERNAL_DEADLINE')

def read(path,cap):
    check()
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_mode&0o022:raise ValueError('EXTERNAL_FILE')
    with path.open('rb') as f:data=f.read(cap+1)
    if len(data)>cap:raise ValueError('EXTERNAL_CAP')
    check();return data

def strict(data):
    def pairs(items):
        out={}
        for key,value in items:
            if key in out:raise ValueError('DUPLICATE')
            out[key]=value
        return out
    return json.loads(data,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('NONFINITE')))

def git(*args):
    check()
    p=subprocess.run(['/usr/bin/git','-C',str(ROOT),*args],capture_output=True,timeout=min(5,END-time.monotonic()),env=GIT_ENV)
    if p.returncode or p.stderr or len(p.stdout)>1024**2:raise ValueError('EXTERNAL_GIT')
    check();return p.stdout

def verify():
    if (sys.flags.optimize or sys.orig_argv!=[PYTHON,'-I','-B','-S',str(SCRIPT)] or sys.executable!=PYTHON
            or not(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)):
        raise PermissionError('EXTERNAL_INVOCATION')
    if (os.getresuid()!=(1001,)*3 or os.getresgid()!=(1004,)*3 or sorted(os.getgroups())!=[1002,1004,1005]):
        raise PermissionError('EXTERNAL_CREDENTIALS')
    interpreter=read(Path(PYTHON),32*1024**2)
    if len(interpreter)!=21609352 or sha(interpreter)!='6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e':raise ValueError('INTERPRETER_PIN')
    release=strict(read(RELEASE,65536))
    if set(release)!={'execution_head','freeze_commit','protocol_sha256','source_sha256','protocol_review_sha256','files','released'} or release['released'] is not True:
        raise ValueError('ROOT_RELEASE_SCHEMA')
    for key,size in [('execution_head',40),('freeze_commit',40),('protocol_sha256',64),('source_sha256',64),('protocol_review_sha256',64)]:
        value=release[key]
        if not isinstance(value,str) or len(value)!=size or any(ch not in '0123456789abcdef' for ch in value):raise ValueError('ROOT_PIN')
    head=git('rev-parse','HEAD').decode().strip()
    if head!=release['execution_head'] or git('status','--porcelain')!=b'':raise ValueError('EXTERNAL_CLEAN_HEAD')
    git('diff','--exit-code',BASE,'--','rwsp','tests')
    files=release['files']
    required={'external-driver.py','external-postcheck.py','recipe.md'}
    if set(files)!=required:raise ValueError('ROOT_FILE_SET')
    for name,pin in files.items():
        if set(pin)!={'sha256','size_bytes'} or type(pin['size_bytes']) is not int:raise ValueError('ROOT_FILE_PIN')
        data=read(EXP/name,256*1024)
        if len(data)!=pin['size_bytes'] or sha(data)!=pin['sha256']:raise ValueError('ROOT_DRIVER_IDENTITY')
    data=read(EXP/'protocol.toml',256*1024)
    if sha(data)!=PROTO or release['protocol_sha256']!=PROTO:raise ValueError('EXTERNAL_PROTOCOL')
    if data!=git('show',release['freeze_commit']+':experiments/20261112-rocm-image-go-buildinfo-v1/protocol.toml'):raise ValueError('FREEZE_BLOB')
    protocol=tomllib.loads(data.decode())
    if set(protocol)!={'identity','sources','reviews'}:raise ValueError('PROTOCOL_FIELDS')
    code_data=read(ROOT/'docs/phase4/rocm-go-metadata-code-review.json',256*1024)
    design_data=read(ROOT/'docs/phase4/rocm-next-identity-design-review.json',256*1024)
    if sha(code_data)!=protocol['reviews']['code'] or sha(design_data)!=protocol['reviews']['design']:raise ValueError('REVIEW_PIN')
    code=strict(code_data);design=strict(design_data)
    expected=protocol['sources']
    if code['status']!='GO' or design['status']!='GO_WITH_CONDITIONS' or expected!=code['source_sha256'] or len(expected)!=166:raise ValueError('SOURCE_MAP')
    if sha(canonical(expected))!=release['source_sha256']:raise ValueError('SOURCE_MAP_PIN')
    review_data=read(ROOT/'docs/phase4/rocm-go-metadata-protocol-review.json',256*1024)
    review=strict(review_data)
    if (sha(review_data)!=release['protocol_review_sha256'] or review.get('status')!='GO'
            or review.get('protocol_sha256')!=PROTO or review.get('reviewed_commit')!=release['freeze_commit']):raise ValueError('PROTOCOL_GO')
    for label,seal in [('code',code),('protocol',review)]:
        raw=read(ROOT/('docs/phase4/rocm-go-metadata-'+label+'-review.raw.json'),2*1024**2)
        if sha(raw)!=seal['raw_sha256'] or len(raw)!=seal['raw_size_bytes']:raise ValueError('RAW_PIN')
    seen=set()
    for prefix in ('rwsp','tests'):
        parent=ROOT/prefix
        if parent.is_symlink() or not parent.is_dir():raise ValueError('SOURCE_ROOT')
        for parent,dirs,names in os.walk(parent,followlinks=False):
            check();dirs[:]=[n for n in dirs if n!='__pycache__']
            for name in dirs+names:
                if (Path(parent)/name).is_symlink():raise ValueError('SOURCE_LINK')
            for name in names:
                seen.add(str((Path(parent)/name).relative_to(ROOT)))
                if len(seen)>1024:raise ValueError('SOURCE_ENTRIES')
    if seen!=set(expected):raise ValueError('SOURCE_COVERAGE')
    total=0
    for name,row in sorted(expected.items()):
        if set(row)!={'sha256','size_bytes','git_blob','git_mode'} or type(row['size_bytes']) is not int or not 0<=row['size_bytes']<=1024**2:raise ValueError('SOURCE_PIN_FIELDS')
        total+=row['size_bytes']
        if total>32*1024**2:raise ValueError('SOURCE_TOTAL')
        path=ROOT/name;data=read(path,1024**2);info=path.lstat()
        blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        if (len(data)!=row['size_bytes'] or sha(data)!=row['sha256'] or blob!=row['git_blob']
                or ('100755' if info.st_mode&0o111 else '100644')!=row['git_mode']):raise ValueError('SOURCE_BYTES')
    old=git('ls-tree','-r','--name-only',BASE,'--','experiments').decode().splitlines()
    old=[n for n in old if n.endswith('/protocol.toml')]
    if len(old)!=43:raise ValueError('OLD_PROTOCOL_COUNT')
    for name in old:
        if read(ROOT/name,256*1024)!=git('show',BASE+':'+name):raise ValueError('OLD_PROTOCOL_BYTES')
    if git('rev-parse','HEAD').decode().strip()!=head or git('status','--porcelain')!=b'':raise ValueError('EXTERNAL_HEAD_CHANGED')
    check();return release,protocol,review

SCRIPT=EXP/'external-postcheck.py'
END=STARTED+30 # starts before every source/review/protocol reread
result={'status':'incomplete','failure':None,'source_files':None,'wall_seconds':None,'cap_seconds':30,
        'scope':'separate postlaunch source/protocol/review/head check; no repository import or target access'}
try:
    release,protocol,review=verify()
    result.update(status='PASS',source_files=len(protocol['sources']),execution_head=release['execution_head'],protocol_sha256=PROTO,source_sha256=release['source_sha256'])
except BaseException:
    result['failure']='POSTSOURCE_VERIFICATION_FAILURE'
result['wall_seconds']=time.monotonic()-STARTED
os.umask(0o077)
with (ROOT/'runs/reviews/go-metadata-external-postcheck.json').open('xb') as f:f.write(canonical(result))
print(canonical(result).decode())
raise SystemExit(0 if result['status']=='PASS' else 1)
