"""Literal passive P contract. Importing this module performs no target I/O."""
from pathlib import Path

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-image-go-buildinfo-v1')
ATTEMPT = '20261112-rocm-image-go-buildinfo-v1'
EVIDENCE = ROOT / 'runs' / ('rocm-image-go-buildinfo-' + ATTEMPT)
PROTOCOL = ROOT / 'experiments' / ATTEMPT / 'protocol.toml'
EXTERNAL = ROOT / 'runs/rocm-image-go-buildinfo-v1-admission.json'
CODE_REVIEW = ROOT / 'docs/phase4/rocm-go-metadata-code-review.json'
PROTOCOL_REVIEW = ROOT / 'docs/phase4/rocm-go-metadata-protocol-review.json'
DESIGN_REVIEW = ROOT / 'docs/phase4/rocm-next-identity-design-review.json'
# Reserved now, copied verbatim by the actual independent review wrapper later.
CODE_RAW = ROOT / 'docs/phase4/rocm-go-metadata-code-review.raw.json'
PROTOCOL_RAW = ROOT / 'docs/phase4/rocm-go-metadata-protocol-review.raw.json'
PYTHON = Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
UID, GID = 1001, 1004
GROUPS = [1002, 1004, 1005]
TARGETS = ('/opt/podman5/bin/podman', '/opt/podman5/bin/crun')
MAIN_SECONDS, CLEANUP_SECONDS = 10, 5
AS_BYTES = 512 * 1024**2
REPORT_BYTES = 32768
STDERR_BYTES = 65536
CAPTURE_BYTES = 65536
EVIDENCE_BYTES = 256 * 1024
FILE_BYTES, TOTAL_BYTES, CHUNK_BYTES = 46220176, 50252592, 65536
MAX_OPENS, MAX_STATS = 6, 32


def fixed_protocol():
    return {'attempt': ATTEMPT, 'worktree': str(ROOT), 'targets': list(TARGETS),
            'uid': UID, 'gid': GID, 'groups': list(GROUPS), 'main_seconds': 10,
            'cleanup_seconds': 5, 'address_space_bytes': AS_BYTES,
            'controller_cpu_seconds': 15, 'worker_cpu_seconds': 5,
            'stdout_bytes': CAPTURE_BYTES, 'stderr_bytes': STDERR_BYTES, 'aggregate_capture_bytes': 131072,
            'evidence_bytes': EVIDENCE_BYTES, 'file_bytes': FILE_BYTES,
            'total_bytes': TOTAL_BYTES, 'chunk_bytes': CHUNK_BYTES,
            'target_opens': 6, 'target_stats': 32, 'eof_sentinel_bytes': 2,
            'worker_report_bytes': REPORT_BYTES, 'row_bytes': 16384,
            'source_entries': 1024, 'source_file_bytes': 1024**2,
            'source_total_bytes': 32 * 1024**2, 'review_bytes': 2 * 1024**2,
            'release_deadline': 'exclusive controller receipt; shrink only within worker10seconds',
            'retry': False, 'atomic_snapshot': False, 'atime_may_change': True,
            'execute_target': False, 'readlink': False, 'network': False,
            'rlimit_nofile': 32, 'credentials': 'exact inherited; mismatch refuses; no migration',
            'stdlib_provenance': 'historical interpreter; stdlib bytes not verified'}


def bootstrap(worker=False):
    cpu = 5 if worker else 15
    module = 'rocm_go_metadata_worker' if worker else 'rocm_go_metadata'
    script = ('import os,resource,sys,time;sys._rwsp_go_metadata_started=time.monotonic();'
              f'resource.setrlimit(resource.RLIMIT_AS,({AS_BYTES},{AS_BYTES}));'
              f'resource.setrlimit(resource.RLIMIT_CPU,({cpu},{cpu}));'
              'resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576));'
              'resource.setrlimit(resource.RLIMIT_CORE,(0,0));'
              'resource.setrlimit(resource.RLIMIT_NOFILE,(32,32));os.umask(0o077);'
              f'sys.pycache_prefix={str(EVIDENCE / "bytecode-disabled")!r};'
              f'sys.path.insert(0,{str(ROOT)!r});'
              f'from rwsp.{module} import main;raise SystemExit(main())')
    return [str(PYTHON), '-I', '-B', '-S', '-c', script]
