"""Literal candidate-source contract; imports perform no filesystem or network I/O."""
from pathlib import Path

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-podman-source-intake-v2')
ATTEMPT = '20261112-rocm-podman-source-intake-v2'
REVISION = 'ee099ca84b6c99376cefa765c84bf2082628e336'
REQUESTS = (
    ('api.github.com', '/repos/containers/podman/commits/' + REVISION,
     'application/vnd.github+json', 1024**2, 30),
    ('codeload.github.com', '/containers/podman/tar.gz/' + REVISION,
     'application/octet-stream', 128 * 1024**2, 120),
)
URLS = tuple('https://' + row[0] + row[1] for row in REQUESTS)
PROTOCOL = ROOT / 'experiments' / ATTEMPT / 'protocol.toml'
EVIDENCE = ROOT / 'runs' / ATTEMPT
ACCEPTED = ROOT / 'docs/phase4/rocm-source-intake-v2-accepted-source-manifest.json'
REVIEW = ROOT / 'docs/phase4/rocm-source-intake-v2-code-review.json'
DESIGN = ROOT / 'docs/phase4/source-intake-successor-review.json'
PROTOCOL_REVIEW = ROOT / 'docs/phase4/rocm-source-intake-v2-protocol-review.json'
CODE_RAW = ROOT / 'runs/reviews/rocm-source-intake-v2-code-accepted.jsonl'
PROTOCOL_RAW = ROOT / 'runs/reviews/rocm-source-intake-v2-protocol-accepted.jsonl'
EXTERNAL = ROOT / 'runs/rocm-source-intake-v2-external-admission.json'
APPROVAL = ROOT / 'runs/rocm-source-intake-v2-human-approval.json'
DESIGN_COMMIT = '25c61b87697b54e4cf18f21c6f1602beedd39667'
DESIGN_RAW_SHA256 = '9008782e4ebcfa57436ef4634dfae4114f839c3d044916a57f5c4f3d8da151b6'
DESIGN_DOCUMENT_SHA256 = '84340e9c4f0ecf80dd3faadd1d8bdcc55b0ae4c4a57c78fa51b229c954eb8be9'
PYTHON = Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
UID, GID = 1001, 1004
GROUPS = [1002, 1004, 1005]
UNIT = 'rwsp-phase4-rocm-podman-source-intake-v2.service'
CGROUP = '/system.slice/' + UNIT
MAIN_SECONDS, CLEANUP_SECONDS = 180, 10
AS_BYTES = 1024**3
RETAINED_BYTES = 160 * 1024**2
MEMBER_BYTES, LOGICAL_BYTES, ENTRIES = 16 * 1024**2, 1024**3, 100000
DECODED_BYTES = LOGICAL_BYTES + 1024 * ENTRIES + 10240
META_CAP = 65536
CHUNK = 65536


def fixed_protocol():
    return {'attempt': ATTEMPT, 'root': str(ROOT), 'urls': list(URLS),
            'uid': UID, 'gid': GID, 'groups': GROUPS, 'main_seconds': 180,
            'cleanup_seconds': 10, 'as_bytes': AS_BYTES, 'retained_bytes': RETAINED_BYTES,
            'free_disk_bytes': 2 * 1024**3, 'member_bytes': MEMBER_BYTES,
            'logical_bytes': LOGICAL_BYTES, 'decoded_bytes': DECODED_BYTES,
            'archive_entries': ENTRIES, 'path_bytes': 4096, 'pax_bytes': 4096,
            'json_depth': 32, 'json_nodes': 50000, 'json_fields': 10000,
            'header_bytes': 32768, 'header_count': 100, 'line_bytes': 8192,
            'commit_bytes': 1024**2, 'archive_bytes': 128 * 1024**2,
            'commit_seconds': 30, 'archive_seconds': 120,
            'user_agent': 'rwsp-source-intake-v2', 'accept_encoding': 'identity',
            'cgroup': CGROUP, 'memory_max': AS_BYTES, 'cpu_max': '100000 100000',
            'pids_max': 2, 'no_new_privileges': True, 'tls_verify': True,
            'network_human_approval_required': True, 'cost_usd': 0,
            'retry': False, 'redirect': False, 'extract': False, 'execute_download': False,
            'git_tree_verified': False, 'binary_provenance_verified': False}


def bootstrap(worker=False):
    module = 'rocm_source_intake_worker' if worker else 'rocm_source_intake'
    script = ('import os,resource,sys,time;sys._rwsp_source_started=time.monotonic();'
              f'resource.setrlimit(resource.RLIMIT_AS,({AS_BYTES},{AS_BYTES}));'
              'resource.setrlimit(resource.RLIMIT_CPU,(180,180));'
              f'resource.setrlimit(resource.RLIMIT_FSIZE,({RETAINED_BYTES},{RETAINED_BYTES}));'
              'resource.setrlimit(resource.RLIMIT_CORE,(0,0));'
              'resource.setrlimit(resource.RLIMIT_NOFILE,(32,32));'
              'os.sched_setaffinity(0,{min(os.sched_getaffinity(0))});os.umask(0o077);'
              f'sys.pycache_prefix={str(EVIDENCE / "bytecode-disabled")!r};'
              f'sys.path.insert(0,{str(ROOT)!r});'
              f'from rwsp.{module} import main;raise SystemExit(main())')
    return [str(PYTHON), '-I', '-B', '-S', '-c', script]
