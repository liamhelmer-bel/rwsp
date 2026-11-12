"""Literal contract for the one offline ROCm preparation; no execution on import."""
from pathlib import Path

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-context-closure-v5')
ATTEMPT = '20261112-local-rocm-context-closure-v5'
EVIDENCE = ROOT / ('runs/rocm-context-preparation-' + ATTEMPT)
OUTPUT = ROOT / ('artifacts/rocm-context-' + ATTEMPT)
PROTOCOL = ROOT / 'experiments/20261112-rocm-context-closure-preparation-v5/protocol.toml'
ACCEPTED = ROOT / 'docs/phase4/rocm-closure-v5-accepted-source-manifest.json'
REVIEW = ROOT / 'docs/phase4/rocm-closure-v5-code-review.json'
INTERPRETER = Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
UNIT = 'rwsp-phase4-rocm-context-closure-preparation-v5.service'
DESCRIPTION = 'rwsp local ROCm context preparation ' + ATTEMPT
CGROUP = '/system.slice/' + UNIT
UID, GID = 1001, 1004
GROUPS = [4, 27, 44, 993, 1004]
MAIN_SECONDS, CLEANUP_SECONDS = 600, 10
LOG_CAP, META_CAP = 1024**2, 16 * 1024**2
MANIFEST_CAP = 32 * 1024**2
ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': '/home/openclaw'}
PROPERTIES = {
    'Description': DESCRIPTION, 'User': 'openclaw', 'Group': 'claws', 'SupplementaryGroups': '',
    'WorkingDirectory': str(ROOT), 'LimitAS': '2147483648:2147483648', 'LimitCPU': '600:600',
    'LimitFSIZE': '3221225472:3221225472', 'LimitCORE': '0', 'MemoryMax': '2147483648',
    'MemorySwapMax': '0', 'TasksMax': '1', 'CPUAccounting': 'yes', 'MemoryAccounting': 'yes',
    'IOAccounting': 'yes', 'UMask': '0077', 'NoNewPrivileges': 'yes', 'KillMode': 'control-group',
    'SendSIGKILL': 'yes', 'RuntimeMaxSec': '600', 'TimeoutStopSec': '10', 'RemainAfterExit': 'yes',
    'PrivateDevices': 'yes', 'DevicePolicy': 'closed', 'PrivateNetwork': 'yes',
    'RestrictAddressFamilies': 'AF_UNIX', 'StandardOutput': 'null', 'StandardError': 'null',
}
PAYLOAD = ("import sys,time; sys._rwsp_prepare_started=time.monotonic(); sys.pycache_prefix=" + repr(str(EVIDENCE / 'bytecode-disabled')) +
           "; sys.path.append(" + repr(str(ROOT)) +
           "); from rwsp.rocm_context_child_closure_v5 import main; main()")
CHILD = ['/usr/bin/env', '-i', 'HOME=/home/openclaw', 'LANG=C.UTF-8', 'PATH=/usr/bin:/bin',
         str(INTERPRETER), '-I', '-B', '-S', '-c', PAYLOAD]
LAUNCH = ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--system', '--no-ask-password', '--quiet',
          '--service-type=exec', '--unit=' + UNIT]
LAUNCH += ['--property=' + key + '=' + value for key, value in PROPERTIES.items()] + ['--'] + CHILD
CONTROLLER_PAYLOAD = ("import sys,time; sys._rwsp_prepare_started=time.monotonic(); sys.pycache_prefix=" + repr(str(EVIDENCE / 'bytecode-disabled')) +
                      "; sys.path.append(" + repr(str(ROOT)) +
                      "); from rwsp.rocm_context_prepare_closure_v5 import run; run()")
CONTROLLER = [str(INTERPRETER), '-I', '-B', '-S', '-c', CONTROLLER_PAYLOAD]
SHOW = ['/usr/bin/systemctl', '--system', '--no-ask-password', 'show', '--all', '--no-pager', UNIT]
MUTATIONS = {name: ['/usr/bin/sudo', '-n', '/usr/bin/systemctl', '--system', '--no-ask-password',
                   name, *extra, UNIT] for name, extra in (
                       ('stop', []), ('kill', ['--kill-whom=all', '--signal=SIGKILL']), ('reset-failed', []))}


def fixed_protocol():
    """Required fixed table; source/review hash tables are filled only after review."""
    return {'schema_version': 1, 'attempt_id': ATTEMPT, 'worktree': str(ROOT),
            'evidence': str(EVIDENCE), 'output': str(OUTPUT), 'unit': UNIT,
            'uid': UID, 'gid': GID, 'groups': GROUPS, 'main_seconds': MAIN_SECONDS,
            'cleanup_seconds': CLEANUP_SECONDS, 'log_cap': LOG_CAP, 'metadata_cap': META_CAP,
            'launch': LAUNCH, 'controller': CONTROLLER, 'show': SHOW,
            'stop': MUTATIONS['stop'], 'kill': MUTATIONS['kill'], 'reset_failed': MUTATIONS['reset-failed'],
            'execution_source_policy': 'clean committed protocol and accepted reviewed source',
            'network': False, 'build': False, 'training': False, 'model_data': 'not applicable'}

# All checked paths are fixed before the source-bound code review (R1).
RAW_REVIEWS = {
 'closure_design': '/home/openclaw/repos/rwsp-phase4-rocm-closure-reason-design/runs/reviews/rocm-closure-reason-design-v1.jsonl',
 'packager': '/home/openclaw/repos/rwsp-phase4-rocm-narrow-packaging-builder/runs/reviews/rocm-narrow-packaging-code-v3.jsonl',
 'supervisor': '/home/openclaw/repos/rwsp-phase4-rocm-closure-reason-code/runs/reviews/rocm-closure-v5-code-v1.jsonl',
 'diagnostic': '/home/openclaw/repos/rwsp-phase4-rocm-input-diagnostic-protocol/runs/reviews/rocm-input-diagnostic-evidence-v2.jsonl',
 'design': '/home/openclaw/repos/rwsp-phase4-rocm-successor-preparation-design/runs/reviews/rocm-successor-preparation-design-v2.jsonl',
}

EVIDENCE_SEALS = {
 'closure_design': ROOT / 'docs/phase4/rocm-closure-reason-design-review.json',
 'packager': ROOT / 'docs/phase4/rocm-narrow-packaging-code-review-final.json',
 'design': ROOT / 'docs/phase4/rocm-successor-preparation-design-review.json',
 'diagnostic': ROOT / 'docs/phase4/rocm-input-diagnostic-evidence-review-final.json',
}
