"""Fixed source, review, human-release and live cgroup admission; never probes targets."""
import os
from pathlib import Path
import resource
import re
import sys
import time
import tomllib

from . import rocm_source_intake_contract as c
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc
from . import rocm_context_fs as fs
from . import rocm_context_identity as identity
from .rocm_go_metadata_admission import _self_credentials
from .targets import canonical_json, strict_json


def limits():
    for kind, value in ((resource.RLIMIT_AS, c.AS_BYTES), (resource.RLIMIT_CPU, 180),
                        (resource.RLIMIT_FSIZE, c.RETAINED_BYTES), (resource.RLIMIT_CORE, 0),
                        (resource.RLIMIT_NOFILE, 32)):
        if resource.getrlimit(kind) != (value, value):
            raise PermissionError('LIMITS')
    if len(os.sched_getaffinity(0)) != 1 or os.umask(0o077) != 0o077:
        raise PermissionError('CPU_OR_UMASK')


def cgroup(deadline):
    p.check(deadline)
    if ipc.cgroup_of(os.getpid()) != c.CGROUP:
        raise PermissionError('CGROUP_PATH')
    root = Path('/sys/fs/cgroup') / c.CGROUP.lstrip('/')
    properties = {'memory.max': str(c.AS_BYTES), 'memory.swap.max': '0',
                  'cpu.max': '100000 100000', 'pids.max': '2'}
    with fs.open_absolute(str(root), fs.Budget(deadline)):
        for name, expected in properties.items():
            p.check(deadline)
            if ipc.pseudo(root / name, 128).strip() != expected:
                raise PermissionError('CGROUP_LIMIT')
    status = ipc.pseudo(Path('/proc/self/status'), 65536).splitlines()
    if [line.split(':', 1)[1].strip() for line in status if line.startswith('NoNewPrivs:')] != ['1']:
        raise PermissionError('NO_NEW_PRIVILEGES')
    p.check(deadline)
    return {'owned_unit': c.UNIT, 'path': c.CGROUP, 'memory_max': c.AS_BYTES,
            'memory_swap_max': 0, 'cpu_max': '100000 100000', 'pids_max': 2,
            'no_new_privileges': True}


def _pin(path, pin, maximum, deadline):
    if (not isinstance(pin, dict) or set(pin) != {'sha256', 'size_bytes'}
            or type(pin['size_bytes']) is not int or not 0 <= pin['size_bytes'] <= maximum):
        raise ValueError('PIN_SCHEMA')
    data = p.read(path, maximum, deadline)
    if len(data) != pin['size_bytes'] or p.sha(data) != pin['sha256']:
        raise ValueError('PIN_IDENTITY')
    return data


def _reviews(protocol, payload, records, deadline):
    reviews = protocol['reviews']
    if set(reviews) != {'code', 'code_raw', 'design'}:
        raise ValueError('REVIEW_FIELDS')
    code = strict_json(_pin(c.REVIEW, reviews['code'], 65536, deadline))
    raw = _pin(c.CODE_RAW, reviews['code_raw'], 2 * 1024**2, deadline)
    design = strict_json(_pin(c.DESIGN, reviews['design'], 65536, deadline))
    if (code.get('status') != 'GO' or code.get('source_files') != records
            or code.get('raw') != {'path': str(c.CODE_RAW), 'sha256': p.sha(raw), 'size_bytes': len(raw)}
            or design.get('status') != 'GO'
            or design.get('review_kind') != 'DESIGN only'
            or design.get('reviewed_commit') != c.DESIGN_COMMIT
            or design.get('raw_sha256') != c.DESIGN_RAW_SHA256
            or design.get('final_design', {}).get('sha256') != c.DESIGN_DOCUMENT_SHA256):
        raise ValueError('CODE_OR_DESIGN_REVIEW')
    review_data = p.read(c.PROTOCOL_REVIEW, 65536, deadline)
    review = strict_json(review_data)
    if review.get('status') != 'GO' or review.get('protocol_sha256') != p.sha(payload):
        raise ValueError('PROTOCOL_REVIEW')
    _pin(c.PROTOCOL_RAW, {'sha256': review.get('raw_sha256'), 'size_bytes': review.get('raw_size_bytes')},
         2 * 1024**2, deadline)
    return p.sha(review_data)


def _approval(protocol_sha, deadline):
    p.private(c, c.APPROVAL, 'file')
    data = p.read(c.APPROVAL, 65536, deadline)
    value = strict_json(data)
    required = {'schema_version', 'approved', 'approval_reference', 'approval_text_sha256',
                'protocol_sha256', 'urls', 'caps_sha256'}
    if not isinstance(value, dict) or set(value) != required:
        raise PermissionError('APPROVAL_SCHEMA')
    reference, text_sha = value['approval_reference'], value['approval_text_sha256']
    if (not isinstance(reference, str) or not 1 <= len(reference) <= 1024
            or any(ord(ch) < 32 for ch in reference) or not isinstance(text_sha, str)
            or not re.fullmatch('[0-9a-f]{64}', text_sha)):
        raise PermissionError('APPROVAL_REFERENCE')
    expected = {'schema_version': 1, 'approved': True, 'approval_reference': reference,
                'approval_text_sha256': text_sha, 'protocol_sha256': protocol_sha,
                'urls': list(c.URLS), 'caps_sha256': p.sha(canonical_json(c.fixed_protocol()))}
    if canonical_json(value) != canonical_json(expected):
        raise PermissionError('APPROVAL_BINDING')
    # A trusted human/controller must verify this reference against the actual
    # user's response before writing/releasing it. A JSON file is not identity auth.
    return p.sha(data)


def admission(deadline, worker=False, post=False):
    if (Path(__file__) != c.ROOT / 'rwsp/rocm_source_intake_admission.py'
            or sys.executable != str(c.PYTHON) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode or len(sys.argv) != 1
            or sys.pycache_prefix != str(c.EVIDENCE / 'bytecode-disabled')):
        raise PermissionError('BOOTSTRAP')
    started = getattr(sys, '_rwsp_source_started', None)
    if type(started) is not float or not 0 <= time.monotonic() - started < c.MAIN_SECONDS:
        raise PermissionError('BOOTSTRAP_CLOCK')
    _self_credentials(deadline)
    properties = cgroup(deadline)  # AS and affinity are not cgroup enforcement.
    payload = p.read(c.PROTOCOL, 256 * 1024, deadline)
    protocol = tomllib.loads(payload.decode())
    if (set(protocol) != {'intake', 'source_manifest', 'reviews'}
            or canonical_json(protocol['intake']) != canonical_json(c.fixed_protocol())):
        raise ValueError('PROTOCOL_CONTRACT')
    records = p.source_files(c, protocol, deadline)
    if sum(row['size_bytes'] for row in records.values()) > 32 * 1024**2:
        raise ValueError('SOURCE_TOTAL')
    for name, module in tuple(sys.modules.items()):
        if name == 'rwsp' or name.startswith('rwsp.'):
            path = getattr(module, '__file__', None)
            if not isinstance(path, str) or not Path(path).is_relative_to(c.ROOT):
                raise PermissionError('MODULE_ORIGIN')
    review_sha = _reviews(protocol, payload, records, deadline)
    commit = identity.source_commit(c.ROOT, fs.Budget(deadline))
    controller_pid = os.getppid() if worker else os.getpid()
    controller_identity = ipc.process_identity(controller_pid)
    if ipc.cgroup_of(controller_pid) != c.CGROUP:
        raise PermissionError('CONTROLLER_CGROUP')
    expected = {'execution_head': commit, 'tracked_clean': True,
                'source_sha256': p.sha(canonical_json(records)), 'protocol_sha256': p.sha(payload),
                'protocol_review_sha256': review_sha, 'worker_argv_sha256': p.sha(canonical_json(c.bootstrap(True))),
                'cgroup': properties, 'controller': {'pid': controller_pid, 'start': controller_identity['start']},
                'unit_user_uid': c.UID, 'unit_group_gid': c.GID,
                'approval_record_sha256': _approval(p.sha(payload), deadline)}
    p.private(c, c.EXTERNAL, 'file')
    if canonical_json(strict_json(p.read(c.EXTERNAL, 65536, deadline))) != canonical_json(expected):
        raise PermissionError('EXTERNAL_RELEASE_OR_APPROVAL')
    if worker or post:
        p.private(c, c.EVIDENCE, 'directory')
        p.private(c, c.EVIDENCE / 'consumed', 'file')
        if p.read(c.EVIDENCE / 'consumed', 64, deadline) != b'one attempt; no retry\n':
            raise ValueError('LATCH')
    elif os.path.lexists(c.EVIDENCE):
        raise FileExistsError('ATTEMPT_CONSUMED')
    return {'execution_head': commit, 'protocol_sha256': p.sha(payload),
            'source_sha256': expected['source_sha256'], 'external_sha256': p.sha(canonical_json(expected)),
            'attempt': c.ATTEMPT}
