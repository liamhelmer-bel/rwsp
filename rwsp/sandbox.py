"""Fail-closed Linux boundary. Only fixed probes may run before attestation.

This module never imports or executes candidate Python in the controller. Candidate
output is untrusted bytes, even after a successful exit. Validate it with targets.
The root/controller, not the surgeon, owns Runtime and the input bundle.
"""
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import selectors
import signal
import subprocess
import tempfile
import time
import uuid

from rwsp.rocm import systemctl as _systemctl

def syscall_policy_digest() -> str:
    from rwsp.sandbox_monitor import syscall_policy_digest as policy_digest
    return policy_digest()


CANDIDATE_UID = 975
CANDIDATE_GID = 975


@dataclass(frozen=True)
class Runtime:
    python_prefix: Path
    site_packages: Path
    wall_seconds: int = 15
    cpu_seconds: int = 5
    memory_bytes: int = 2147483648
    pids: int = 32
    scratch_bytes: int = 67108864
    output_bytes: int = 24 * 1024 * 1024

    def __post_init__(self):
        for key in ('python_prefix', 'site_packages'):
            path = getattr(self, key)
            if not isinstance(path, Path) or not path.is_absolute() or path.resolve() != path:
                raise ValueError('runtime paths must be explicit canonical absolute paths')
        for key in ('wall_seconds', 'cpu_seconds', 'memory_bytes', 'pids', 'scratch_bytes', 'output_bytes'):
            value = getattr(self, key)
            if type(value) is not int or value <= 0:
                raise ValueError('resource limits must be positive integers')
        if self.scratch_bytes > self.memory_bytes or self.cpu_seconds > self.wall_seconds:
            raise ValueError('inconsistent resource limits')


def boundary_digest(runtime: Runtime) -> str:
    """An attestation is bound to this implementation and exact runtime policy."""
    policy = {key: str(value) if isinstance(value, Path) else value
              for key, value in vars(runtime).items()}
    policy['source_sha256'] = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                for name in ('__init__.py', 'sandbox.py', 'sandbox_monitor.py', 'targets.py', 'replay_patch.py', 'rocm.py')}
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def _unit_alias(unit: str) -> str:
    from rwsp.sandbox_monitor import UNIT_PATTERN
    if not UNIT_PATTERN.fullmatch(unit):
        raise ValueError('invalid sandbox unit identity')
    return '/run/' + unit.removesuffix('.service')


def _drop(uid: int, gid: int) -> list[str]:
    return ['/usr/bin/setpriv', '--reuid=' + str(uid), '--regid=' + str(gid), '--clear-groups',
            '--bounding-set=-all', '--inh-caps=-all', '--ambient-caps=-all', '--no-new-privs', '--']


def bubblewrap_command(runtime: Runtime, bundle: Path, unit: str) -> list[str]:
    alias = _unit_alias(unit)
    command = ['/usr/bin/bwrap', '--unshare-all', '--unshare-user', '--disable-userns',
               '--assert-userns-disabled', '--cap-drop', 'ALL', '--new-session',
               '--die-with-parent', '--clearenv', '--ro-bind', '/usr', '/usr',
               '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
               '--ro-bind', alias + '/python', '/runtime',
               '--ro-bind', alias + '/packages', '/packages',
               '--ro-bind', alias + '/bundle', '/job', '--proc', '/proc', '--dev', '/dev',
               '--size', str(runtime.scratch_bytes), '--tmpfs', '/tmp',
               '--dir', '/home', '--dir', '/home/sandbox', '--chdir', '/job']
    for name, value in CANDIDATE_ENV.items():
        command += ['--setenv', name, value]
    return command + ['--remount-ro', '/dev', '--remount-ro', '/',
                      '/runtime/bin/python3.11', '-I', '-S', '/job/bootstrap.py']


def service_command(runtime: Runtime, bundle: Path, unit: str, evidence: Path | None = None) -> list[str]:
    alias = _unit_alias(unit)
    evidence = evidence or bundle.parent / 'evidence' / (unit + '.json')
    monitor = Path(__file__).with_name('sandbox_monitor.py').resolve()
    paths = (runtime.python_prefix, runtime.site_packages, bundle, evidence, monitor)
    if any(not re.fullmatch(r'/[A-Za-z0-9_./-]+', str(path)) for path in paths):
        raise ValueError('privileged property paths contain unsupported characters')
    if runtime.python_prefix != Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu') or runtime.site_packages != Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'):
        raise ValueError('unapproved runtime mount')
    bindings = [(runtime.python_prefix, alias + '/python'), (runtime.site_packages, alias + '/packages'),
                (bundle, alias + '/bundle')]
    monitor_command = _drop(1001, 1004) + ['/usr/bin/python3', '-I', str(monitor), unit, str(evidence)]
    from rwsp.sandbox_monitor import SYSCALL_DENYLIST, SYSCALL_ERROR, SYSCALL_ARCHITECTURES
    properties = {'User': 'root', 'Group': 'root', 'SupplementaryGroups': '',
                  'MemoryMax': str(runtime.memory_bytes), 'MemorySwapMax': '0',
                  'TasksMax': str(runtime.pids), 'CPUQuota': '100%',
                  'LimitCPU': str(runtime.cpu_seconds), 'LimitFSIZE': str(runtime.scratch_bytes),
                  'LimitCORE': '0', 'RuntimeMaxSec': str(runtime.wall_seconds),
                  'TimeoutStopSec': '2', 'KillMode': 'control-group', 'SendSIGKILL': 'yes',
                  'NoNewPrivileges': 'yes', 'UMask': '0077', 'WorkingDirectory': '/',
                  'Slice': 'system.slice', 'RestrictSUIDSGID': 'yes',
                  'AmbientCapabilities': 'CAP_SETUID',
                  'SystemCallFilter': '~' + ' '.join(SYSCALL_DENYLIST),
                  'SystemCallErrorNumber': SYSCALL_ERROR,
                  'SystemCallArchitectures': SYSCALL_ARCHITECTURES,
                  'BindReadOnlyPaths': ' '.join(str(source) + ':' + dest for source, dest in bindings),
                  'ExecStopPost': ' '.join(monitor_command)}
    command = ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--quiet', '--wait',
               '--pipe', '--collect', '--service-type=exec', '--unit=' + unit]
    command += ['--property=' + key + '=' + value for key, value in properties.items()]
    return command + _drop(CANDIDATE_UID, CANDIDATE_GID) + bubblewrap_command(runtime, bundle, unit)


def _cleanup(unit: str, cgroup: str | None) -> dict:
    """Unit state alone is insufficient: confirm no surviving cgroup processes."""
    try:
        _systemctl('stop', unit)
        state = _systemctl('is-active', unit)
        inactive = state.returncode in (3, 4) and state.stdout.strip() in ('inactive', 'failed', 'unknown')
        empty = False
        if cgroup and cgroup.startswith('/system.slice/rwsp-phase2-sandbox-'):
            events = Path('/sys/fs/cgroup') / cgroup.lstrip('/') / 'cgroup.events'
            empty = not events.exists() or 'populated 0' in events.read_text().splitlines()
        # A unit never started (e.g. sudo denied) has no cgroup. It cannot yield success.
        return {'inactive': inactive, 'cgroup_empty': empty, 'confirmed': inactive and empty}
    except (OSError, subprocess.SubprocessError) as error:
        return {'confirmed': False, 'error': type(error).__name__}


def _capture(command: list[str], runtime: Runtime, unit: str) -> dict:
    """Drain pipes incrementally; never spill untrusted unlimited output to disk."""
    output = bytearray(); errors = bytearray(); status = 'error'; cgroup = '/system.slice/' + unit
    observed_limits = {}; controller_errors = []
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env={'PATH': os.defpath}, start_new_session=True, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + runtime.wall_seconds + 3
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, output)
    selector.register(process.stderr, selectors.EVENT_READ, errors)
    try:
        while selector.get_map():
            if time.monotonic() >= deadline:
                status = 'timeout'; break
            group_path = Path('/sys/fs/cgroup') / cgroup.lstrip('/')
            if not observed_limits and group_path.exists():
                try:
                    observed_limits = {name: (group_path / name).read_text().strip()
                                       for name in ('memory.max', 'memory.swap.max', 'pids.max', 'cpu.max')}
                except OSError:
                    pass
            for key, _ in selector.select(timeout=0.05):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj); continue
                remaining = runtime.output_bytes - len(output) - len(errors)
                key.data.extend(chunk[:max(0, remaining)])
                if len(chunk) > remaining:
                    status = 'output_limit'; break
            if status == 'output_limit':
                break
        else:
            status = 'ok' if process.wait(timeout=2) == 0 else 'error'
    except (OSError, subprocess.SubprocessError) as error:
        errors.extend(str(error).encode()[:2000]); status = 'error'
    finally:
        cleanup = _cleanup(unit, cgroup)
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError as error:
            controller_errors.append({'operation': 'killpg', 'error_type': type(error).__name__, 'error': str(error)[:1000]})
        try:
            process.wait(timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            controller_errors.append({'operation': 'wait', 'error_type': type(error).__name__, 'error': str(error)[:1000]})
        selector.close(); process.stdout.close(); process.stderr.close()
    if not cleanup['confirmed'] or controller_errors:
        status = 'error'
    return {'status': status, 'stdout': bytes(output), 'stderr': bytes(errors),
            'cleanup': cleanup, 'unit': unit, 'cgroup': cgroup, 'observed_limits': observed_limits, 'controller_errors': controller_errors}


CANDIDATE_ENV = {'PATH': '/runtime/bin:/usr/bin', 'HOME': '/home/sandbox',
                 'PYTHONHASHSEED': '0', 'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1',
                 'OPENBLAS_NUM_THREADS': '1', 'LC_CTYPE': 'C.UTF-8'}
ENVIRONMENT_SOURCE = ('CANDIDATE_ENV = ' + repr(CANDIDATE_ENV) + '\n').encode()

BOOTSTRAP = ENVIRONMENT_SOURCE + b'''import os, sys
# Bubblewrap writes PWD after --clearenv. Reject other unknown names before
# candidate execution, then replace every value with the fixed environment.
unexpected = sorted(set(os.environ) - set(CANDIDATE_ENV) - {'PWD'})
if unexpected:
    raise ValueError('unexpected environment keys: ' + repr(unexpected))
os.environ.clear()
os.environ.update(CANDIDATE_ENV)
sys.path.insert(0, "/packages")
import runpy
runpy.run_path("/job/candidate.py", run_name="__main__")
'''

KEYCTL_NUMBERS = {'x86_64': 250, 'aarch64': 219}

# Included verbatim in the fixed trusted script, never run in the controller.
SYSCALL_PROBE = ('KEYCTL_NUMBERS = ' + repr(KEYCTL_NUMBERS) + '\n').encode() + b'''def syscall_denial_probe():
    import ctypes, errno, os
    machine = os.uname().machine
    if (os.uname().sysname != 'Linux' or machine not in KEYCTL_NUMBERS
            or ctypes.sizeof(ctypes.c_void_p) != 8 or ctypes.sizeof(ctypes.c_long) != 8):
        raise ValueError('unsupported native syscall ABI')
    syscall = ctypes.CDLL(None, use_errno=True).syscall
    syscall.restype = ctypes.c_long
    syscall.argtypes = [ctypes.c_long] * 6
    ctypes.set_errno(0)
    # Invalid option cannot create/read/update a key. Native kernel default is
    # EOPNOTSUPP; require the frozen filter's EPERM instead.
    returned = syscall(KEYCTL_NUMBERS[machine], -1, 0, 0, 0, 0)
    error = ctypes.get_errno()
    result = {'syscall': 'keyctl', 'number': KEYCTL_NUMBERS[machine],
              'arguments': [-1, 0, 0, 0, 0], 'returncode': returned, 'errno': error,
              'machine': machine, 'word_bits': 64}
    if returned != -1 or error != errno.EPERM:
        raise AssertionError('syscall denial failed: ' + repr(result))
    return result
'''


def valid_syscall_denial(evidence: object) -> bool:
    """Require concrete native return/errno evidence, not a success marker."""
    machine = os.uname().machine
    expected = {'syscall': 'keyctl', 'number': KEYCTL_NUMBERS.get(machine),
                'arguments': [-1, 0, 0, 0, 0], 'returncode': -1, 'errno': 1,
                'machine': machine, 'word_bits': 64}
    return (machine in KEYCTL_NUMBERS and isinstance(evidence, dict) and evidence == expected
            and all(type(evidence.get(key)) is int for key in ('number', 'returncode', 'errno', 'word_bits'))
            and all(type(value) is int for value in evidence['arguments']))


PROBE_PROGRESS = b'''def probe_stage(name, syscall_denial=None):
    import json, sys
    record = {'completed_check': name}
    if syscall_denial is not None:
        record['syscall_denial'] = syscall_denial
    print(json.dumps(record, sort_keys=True), file=sys.stderr, flush=True)
'''

# Fixed trusted script. It neither spawns attackers nor imports model libraries.
PROBE = ENVIRONMENT_SOURCE + SYSCALL_PROBE + PROBE_PROGRESS + b'''import json, os, socket, resource, time
assert os.getresuid() == (975, 975, 975)
assert os.getresgid() == (975, 975, 975)
assert os.getgroups() == []
assert os.readlink('/proc/self/fd/0') == '/dev/null'
assert resource.getrlimit(resource.RLIMIT_CORE) == (0, 0)
status = dict(line.split(':', 1) for line in open('/proc/self/status') if ':' in line)
for field in ('CapEff', 'CapPrm', 'CapBnd', 'CapAmb', 'CapInh'):
    assert int(status[field].strip(), 16) == 0, field
assert status['NoNewPrivs'].strip() == '1'
assert status['Seccomp'].strip() == '2'
probe_stage('identity-capabilities-seccomp-mode')
syscall_denial = syscall_denial_probe()
probe_stage('native-syscall-denial', syscall_denial)
assert resource.getrlimit(resource.RLIMIT_CPU)[0] == 5
assert resource.getrlimit(resource.RLIMIT_FSIZE)[0] == 67108864
unexpected = sorted(set(os.environ) - set(CANDIDATE_ENV))
assert not unexpected, ('unexpected_environment_keys', unexpected)
assert dict(os.environ) == CANDIDATE_ENV, 'environment differs from fixed policy'
probe_stage('limits-environment')
interfaces = [line.split(":")[0].strip() for line in open("/proc/net/dev") if ":" in line]
assert interfaces == ["lo"], interfaces
assert set(os.listdir("/job")) == {"bootstrap.py", "candidate.py"}
for path in ("/home/openclaw", "/root", "/etc", "/sys", "/run", "/proc/1/root/home/openclaw"):
    assert not os.path.exists(path), path
assert not os.environ.get("HF_TOKEN") and not os.environ.get("OPENAI_API_KEY")
assert set(os.listdir("/proc/self/net"))
s = socket.socket(); s.settimeout(.2)
try:
    s.connect(("192.0.2.1", 9)); raise AssertionError("network access")
except OSError:
    pass
finally:
    s.close()
probe_stage('paths-network')
try:
    open("/job/forbidden", "w"); raise AssertionError("input writable")
except OSError:
    pass
try:
    open('/forbidden', 'w'); raise AssertionError('root filesystem writable')
except OSError:
    pass
try:
    open('/dev/forbidden', 'w'); raise AssertionError('device directory writable')
except OSError:
    pass
open("/tmp/allowed", "w").write("scratch")
assert os.readlink("/proc/self/ns/net") != EXPECTED_HOST_NET
assert os.readlink("/proc/self/ns/mnt") != EXPECTED_HOST_MNT
root_mounts = [line.split() for line in open("/proc/self/mountinfo") if line.split()[4] == "/"]
assert len(root_mounts) == 1 and "ro" in root_mounts[0][5].split(",")
assert os.readlink("/proc/self/ns/pid") != EXPECTED_HOST_PID
probe_stage('filesystem-namespaces')
time.sleep(.5)
print(json.dumps({"probe": "isolated", "seccomp": 2, "syscall_denial": syscall_denial, "uid": os.geteuid(), "gid": os.getegid(), "groups": os.getgroups(), "pid": os.getpid()}))
'''


def _run(runtime: Runtime, files: dict[str, bytes]) -> dict:
    # The caller supplies bytes, never paths that a candidate could swap or symlink.
    if 'candidate.py' not in files or any('/' in name or name in ('', '.', '..', 'bootstrap.py') for name in files):
        raise ValueError('invalid explicit input bundle')
    if any(not isinstance(value, bytes) for value in files.values()):
        raise ValueError('bundle entries must be immutable bytes')
    if sum(map(len, files.values())) > 32 * 1024 * 1024:
        raise ValueError('input bundle exceeds cap')
    with tempfile.TemporaryDirectory(prefix='rwsp-sandbox-') as directory:
        private = Path(directory)
        bundle = private / 'bundle'; bundle.mkdir(mode=0o755)
        evidence_dir = private / 'evidence'; evidence_dir.mkdir(mode=0o700)
        for name, value in {'bootstrap.py': BOOTSTRAP, **files}.items():
            path = bundle / name; path.write_bytes(value); path.chmod(0o444)
        unit = 'rwsp-phase2-sandbox-' + uuid.uuid4().hex + '.service'
        evidence_path = evidence_dir / (unit + '.json')
        result = _capture(service_command(runtime, bundle, unit, evidence_path), runtime, unit)
        from rwsp.targets import read_regular, strict_json
        try:
            evidence = strict_json(read_regular(evidence_path, 32768))
            monitor_hash = hashlib.sha256(Path(__file__).with_name('sandbox_monitor.py').read_bytes()).hexdigest()
            # Retain strictly parsed, capped diagnostics even when acceptance fails.
            result['rejected_service_evidence'] = evidence
            if (not isinstance(evidence, dict) or evidence.get('unit') != unit
                    or evidence.get('source_sha256') != monitor_hash):
                raise ValueError('trusted monitor identity mismatch')
            if evidence.get('status') != 'ok':
                raise ValueError('trusted monitor reported error')
            if evidence.get('cgroup') != '/system.slice/' + unit:
                raise ValueError('trusted monitor cgroup identity mismatch')
            from rwsp.sandbox_monitor import verify_seccomp
            result['verified_syscall_policy'] = verify_seccomp(evidence.get('seccomp'), unit)
            result['seccomp_monitor_verified'] = True
            result['observed_limits'] = evidence['limits']
            result['service_evidence'] = evidence
            del result['rejected_service_evidence']
        except (OSError, ValueError, KeyError) as error:
            result.update(status='error', evidence_error=str(error)[:1000])
    result['seccomp_required'] = True
    result['seccomp_policy_sha256'] = syscall_policy_digest()
    result.setdefault('seccomp_monitor_verified', False)
    result['boundary_sha256'] = boundary_digest(runtime)
    result['input_sha256'] = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return result


def run_probe(runtime: Runtime) -> dict:
    """Requires a committed reviewed protocol and controller GO before calling."""
    account = audit_candidate_account()
    audit_runtime(runtime)
    if runtime.cpu_seconds != 5 or runtime.scratch_bytes != 67108864:
        raise ValueError('fixed probe requires frozen CPU and scratch limits')
    source = b''
    for name in ('NET', 'MNT', 'PID'):
        namespace = os.readlink('/proc/self/ns/' + name.lower())
        source += ('EXPECTED_HOST_' + name + ' = ' + repr(namespace) + '\n').encode()
    result = _run(runtime, {'candidate.py': source + PROBE})
    try:
        observed = json.loads(result['stdout'])
    except (ValueError, UnicodeError):
        observed = {}
    if not isinstance(observed, dict):
        observed = {}
    result['seccomp_active'] = (result.get('seccomp_monitor_verified') is True
                                and type(observed.get('seccomp')) is int and observed.get('seccomp') == 2
                                and valid_syscall_denial(observed.get('syscall_denial')))
    result['syscall_denial'] = observed.get('syscall_denial')
    limits = result['observed_limits']
    evidence = result.get('service_evidence', {})
    expected = {'memory.max': str(runtime.memory_bytes), 'memory.swap.max': '0', 'pids.max': str(runtime.pids)}
    quota = limits.get('cpu.max', '').split()
    cpu_ok = len(quota) == 2 and quota[0].isdigit() and quota[1].isdigit() and int(quota[0]) == int(quota[1])
    result['candidate_account'] = account
    result['accepted'] = (result['status'] == 'ok' and result['seccomp_active'] is True and observed.get('probe') == 'isolated'
                          and all(limits.get(key) == value for key, value in expected.items()) and cpu_ok
                          and evidence.get('service_result') == 'success' and evidence.get('exit_code') == 'exited'
                          and evidence.get('exit_status') == '0')
    return result


def run_candidate(runtime: Runtime, files: dict[str, bytes], attestation: dict) -> dict:
    """Attestation comes from the trusted controller's accepted probe manifest.

    This is a gate against accidental premature execution, not authentication of an
    attacker-controlled controller. The surgeon must never control this argument.
    """
    if (attestation.get('accepted') is not True or attestation.get('status') != 'ok'
            or attestation.get('seccomp_required') is not True
            or attestation.get('seccomp_active') is not True
            or attestation.get('seccomp_policy_sha256') != syscall_policy_digest()
            or attestation.get('boundary_sha256') != boundary_digest(runtime)
            or attestation.get('cleanup', {}).get('confirmed') is not True):
        raise ValueError('accepted current-boundary isolation attestation required')
    audit_candidate_account()
    audit_runtime(runtime)
    return _run(runtime, files)


def audit_candidate_account() -> dict:
    import pwd
    import grp
    account = pwd.getpwnam('rwsp-sandbox')
    group = grp.getgrnam('rwsp-sandbox')
    if (account.pw_uid != CANDIDATE_UID or account.pw_gid != CANDIDATE_GID
            or account.pw_dir != '/nonexistent' or account.pw_shell != '/usr/sbin/nologin'
            or group.gr_gid != CANDIDATE_GID or group.gr_mem
            or os.getgrouplist('rwsp-sandbox', CANDIDATE_GID) != [CANDIDATE_GID]):
        raise ValueError('dedicated sandbox account differs from installed policy')
    return {'name': account.pw_name, 'uid': account.pw_uid, 'gid': account.pw_gid,
            'home': account.pw_dir, 'shell': account.pw_shell, 'supplementary_groups': []}


def audit_runtime(runtime: Runtime) -> dict:
    """Refuse external symlink dependencies; never follow links during traversal."""
    roots = (runtime.python_prefix, runtime.site_packages, Path('/usr'))
    if not (runtime.python_prefix / 'bin/python3.11').is_file() or not runtime.site_packages.is_dir():
        raise ValueError('pinned runtime unavailable')
    checked = 0; links = 0
    for root in roots[:2]:
        for directory, directories, files in os.walk(root, followlinks=False):
            for name in directories + files:
                checked += 1
                if checked > 250000:
                    raise ValueError('runtime audit exceeds metadata budget')
                path = Path(directory) / name
                if not path.is_symlink() and (path.stat().st_mode & (0o005 if path.is_dir() else 0o004)) != (0o005 if path.is_dir() else 0o004):
                    raise ValueError('runtime entry not readable/traversable by dedicated candidate')
                if path.is_symlink():
                    links += 1
                    target = path.resolve(strict=True)
                    if not any(target.is_relative_to(allowed) for allowed in roots):
                        raise ValueError('runtime symlink escapes explicit mounts')
    return {'entries': checked, 'symlinks': links}


def frozen_policy(runtime: Runtime) -> dict:
    """The recorded policy and privileged command share this exact fixed contract."""
    from rwsp.sandbox_monitor import SYSCALL_DENYLIST, syscall_policy_digest as fixed_digest
    return {
        'id': 'phase2-sandbox-preflight-v5-20261109', 'backend': 'systemd-cgroup-v2-bubblewrap',
        'unit_prefix': 'rwsp-phase2-sandbox-', 'service_user': 'root', 'service_group': 'root',
        'candidate_uid': CANDIDATE_UID, 'candidate_gid': CANDIDATE_GID, 'candidate_supplementary_groups': [],
        'privilege_drop_executable': '/usr/bin/setpriv', 'swap_bytes': 0, 'attempts': 1,
        'stop_on_failure': True, 'service_ambient_capabilities': ['CAP_SETUID'],
        'seccomp_required': True, 'seccomp_policy_sha256': fixed_digest(),
        'syscall_denylist': list(SYSCALL_DENYLIST),
        'syscall_error': 'EPERM', 'syscall_architectures': 'native',
        'explicit_user_namespace': True, 'syscall_probe': 'keyctl-invalid-option-native-v1',
        'syscall_probe_numbers': KEYCTL_NUMBERS.copy(), 'syscall_probe_arguments': [-1, 0, 0, 0, 0],
        'syscall_probe_returncode': -1, 'syscall_probe_errno': 1, 'syscall_probe_word_bits': 64,
        'environment_policy': 'fixed-bootstrap-v1', 'candidate_environment': CANDIDATE_ENV.copy(),
        'bootstrap_removed_environment_keys': ['PWD'], 'probe_progress': 'stderr-stage-json-v1',
        'python_prefix': str(runtime.python_prefix), 'site_packages': str(runtime.site_packages),
        **{key: value for key, value in vars(runtime).items() if not isinstance(value, Path)},
        'readonly_mount_sources': ['/usr', str(runtime.python_prefix),
                                   str(runtime.site_packages), 'controller-created-explicit-bundle'],
        'readonly_mount_destinations': ['/usr', '/runtime', '/packages', '/job'],
        'library_symlinks': ['/lib:usr/lib', '/lib64:usr/lib64'], 'root_readonly': True, 'device_directory_readonly': True,
        'stdin': '/dev/null', 'monitor_uid': 1001, 'monitor_gid': 1004,
        'runtime_access': 'systemd-readonly-aliases', 'candidate_account': 'rwsp-sandbox',
        'private_mounts': ['proc:/proc', 'minimal-dev:/dev', 'tmpfs-64MiB:/tmp', 'empty:/home/sandbox']}


def preflight(protocol_path: Path, output: Path) -> dict:
    """Reserve the single attempt before audit/launch; persist failures as evidence."""
    from rwsp.operational import committed_protocol
    root = Path(__file__).resolve().parent.parent
    output.parent.mkdir(parents=True, exist_ok=True)
    # Even an interrupted controller leaves an explicit consumed attempt record.
    with output.open('x') as stream:
        result = {'status': 'error', 'accepted': False, 'error': 'preflight interrupted before result',
                  'seccomp_required': True, 'seccomp_active': False,
                  'seccomp_policy_sha256': syscall_policy_digest(),
                  'protocol_sha256': hashlib.sha256(protocol_path.read_bytes()).hexdigest() if protocol_path.is_file() else None,
                  'code_commit': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, check=True).stdout.strip()}
        json.dump(result, stream); stream.flush(); os.fsync(stream.fileno())
        try:
            protocol = committed_protocol(protocol_path)
            runtime = Runtime(Path(protocol['python_prefix']), Path(protocol['site_packages']),
                              protocol['wall_seconds'], protocol['cpu_seconds'], protocol['memory_bytes'],
                              protocol['pids'], protocol['scratch_bytes'], protocol['output_bytes'])
            expected = frozen_policy(runtime)
            from rwsp.provenance import require_constants
            require_constants(protocol, expected)
            if runtime.python_prefix != Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu') or runtime.site_packages != Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'):
                raise ValueError('unapproved runtime mount')
            result['boundary_sha256'] = boundary_digest(runtime)
            from rwsp.provenance import capture
            root = Path(__file__).resolve().parent.parent
            paths = [root / 'rwsp' / name for name in ('__init__.py', 'sandbox.py', 'sandbox_monitor.py', 'targets.py', 'replay_patch.py', 'rocm.py', 'operational.py', 'provenance.py')]
            provenance = capture(paths + [protocol_path.resolve(), root / 'uv.lock', root / 'scripts/install-sandbox-account.sh'])
            observed = run_probe(runtime)
            result.pop('error', None)
            result.update(observed)
            result['runtime_provenance'] = provenance
            result['stdout'] = result['stdout'].decode('utf-8', errors='replace')
            result['stderr'] = result['stderr'].decode('utf-8', errors='replace')
            result['protocol_sha256'] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
        except Exception as error:
            result.update(status='error', accepted=False, error_type=type(error).__name__, error=str(error)[:2000])
            result.setdefault('cleanup', {'confirmed': False})
        for key in ('stdout', 'stderr'):
            if isinstance(result.get(key), bytes):
                result[key] = result[key].decode('utf-8', errors='replace')
        stream.seek(0); stream.truncate()
        json.dump(result, stream, indent=2); stream.flush(); os.fsync(stream.fileno())
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['preflight'])
    parser.add_argument('protocol', type=Path)
    parser.add_argument('output', type=Path)
    arguments = parser.parse_args()
    report = preflight(arguments.protocol, arguments.output)
    print(json.dumps({'status': report['status'], 'accepted': report['accepted']}))
    raise SystemExit(0 if report['accepted'] else 1)
