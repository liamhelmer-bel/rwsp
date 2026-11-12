"""Closed metadata diagnostic contract; importing it performs no runtime walk."""
from pathlib import Path

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-input-diagnostic-protocol')
ATTEMPT = '20261112-local-rocm-input-diagnostic-v1'
EVIDENCE = ROOT / 'runs' / ('rocm-input-diagnostic-' + ATTEMPT)
PROTOCOL = ROOT / 'experiments/20261112-rocm-input-diagnostic-v1/protocol.toml'
EXTERNAL = ROOT / 'runs/rocm-input-diagnostic-root-v1-admission.json'
CODE_REVIEW = ROOT / 'docs/phase4/rocm-input-diagnostic-code-review.json'
PROTOCOL_REVIEW = ROOT / 'docs/phase4/rocm-input-diagnostic-protocol-review.json'
DESIGN_REVIEW = ROOT / 'docs/phase4/rocm-input-diagnostic-design-review-v2.json'
NEGATIVE_REVIEW = Path('/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol/docs/phase4/rocm-preparation-evidence-review-final.json')
PYTHON = Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
UID, GID = 1001, 1004
GROUPS = [1002, 1004, 1005]
ROOTS = (('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu', 'cpython'),
         ('/home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv', 'rocm-venv'),
         ('/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv', 'cpu-venv'),
         ('/opt/rocm-7.2.4', 'rocm'), ('/opt/amdgpu/lib/x86_64-linux-gnu', 'amdgpu'))
MAIN_SECONDS, CLEANUP_SECONDS = 60, 10
AS_BYTES = 512 * 1024**2
REPORT_BYTES, STDERR_BYTES = 8 * 1024**2, 1024**2
EVIDENCE_BYTES = 32 * 1024**2
MAX_ENTRIES, MAX_DEPTH, MAX_PATH, MAX_ROWS = 100000, 64, 512, 8192


def fixed_protocol():
    return {'attempt': ATTEMPT, 'worktree': str(ROOT), 'roots': [list(x) for x in ROOTS],
            'uid': UID, 'gid': GID, 'groups': GROUPS, 'main_seconds': MAIN_SECONDS,
            'cleanup_seconds': CLEANUP_SECONDS, 'address_space_bytes': AS_BYTES,
            'parent_cpu_seconds': 80, 'worker_cpu_seconds': 60,
            'report_bytes': REPORT_BYTES, 'stderr_bytes': STDERR_BYTES,
            'evidence_bytes': EVIDENCE_BYTES, 'max_entries': MAX_ENTRIES,
            'max_depth': MAX_DEPTH, 'max_path_bytes': MAX_PATH, 'max_rows': MAX_ROWS,
            'retry': False, 'file_contents': False, 'readlink': False,
            'gpu': False, 'internet': False, 'image_id': None}


def bootstrap(worker=False):
    """Literal bootstrap applies limits before importing the project package."""
    cpu = 60 if worker else 80
    module = 'rocm_input_worker' if worker else 'rocm_input_diagnostic'
    script = ("import os,resource,sys,time;sys._rwsp_input_started=time.monotonic();"
              f"resource.setrlimit(resource.RLIMIT_AS,({AS_BYTES},{AS_BYTES}));"
              f"resource.setrlimit(resource.RLIMIT_CPU,({cpu},{cpu}));"
              "resource.setrlimit(resource.RLIMIT_FSIZE,(16777216,16777216));"
              "resource.setrlimit(resource.RLIMIT_CORE,(0,0));os.umask(0o077);"
              f"sys.pycache_prefix={str(EVIDENCE / 'bytecode-disabled')!r};"
              f"sys.path.insert(0,{str(ROOT)!r});"
              f"from rwsp.{module} import main;raise SystemExit(main())")
    return [str(PYTHON), '-I', '-B', '-S', '-c', script]
