"""Fixed postcheck entry; performs no operations when imported."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import sys
import time

DIRECTORY=Path('/home/openclaw/repos/rwsp-phase4-rocm-podman-source-intake-v2/experiments/20261112-rocm-podman-source-intake-v2')
RELEASE=DIRECTORY.parent.parent/'runs/reviews/rocm-source-intake-v2-root-release.json'


def main():
    if (sys.executable!='/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'
            or not(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
            or sys.flags.optimize or sys.argv!=[str(DIRECTORY/'external-postcheck.py')]
            or Path(__file__)!=DIRECTORY/'external-postcheck.py'
            or os.getresuid()!=(1001,)*3 or os.getresgid()!=(1004,)*3 or sorted(os.getgroups())!=[1002,1004,1005]):
        raise PermissionError('fixed unprivileged entry')
    # Bootstrap reads only the fixed private release and pinned trusted guard.
    def read(path,limit,private=False):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            before=os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>limit or (private and (before.st_uid!=1001 or stat.S_IMODE(before.st_mode)!=0o600)):
                raise ValueError('entry file')
            data=os.read(fd,limit+1)
            after=os.fstat(fd)
            keys=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_gid','st_mode','st_nlink')
            if len(data)!=before.st_size or any(getattr(before,key)!=getattr(after,key) for key in keys):
                raise ValueError('entry file changed')
            return data
        finally:
            os.close(fd)
    release=json.loads(read(RELEASE,65536,True))
    for name in ('external-postcheck.py','guard.py'):
        data=read(DIRECTORY/name,65536)
        pin=release['files'][name]
        mode='100755' if (DIRECTORY/name).lstat().st_mode & 0o111 else '100644'
        blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        if len(data)!=pin['size_bytes'] or hashlib.sha256(data).hexdigest()!=pin['sha256'] or blob!=pin['git_blob'] or mode!=pin['mode']:
            raise ValueError('entry pin')
    module=runpy.run_path(str(DIRECTORY/'guard.py'))
    return module['postcheck']()


if __name__=='__main__':
    raise SystemExit(main())
