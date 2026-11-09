"""Fail-closed Linux boundary. Only fixed probes may run before attestation.

This module never imports or executes candidate Python in the controller. Candidate
output is untrusted bytes, even after a successful exit. Validate it with targets.
The root/controller, not the surgeon, owns Runtime and the input bundle.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import tempfile
import time
import uuid

from rwsp.rocm import systemctl as _systemctl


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
    policy['source_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def bubblewrap_command(runtime: Runtime, bundle: Path) -> list[str]:
    command = ['/usr/bin/bwrap', '--unshare-all', '--disable-userns',
               '--assert-userns-disabled', '--cap-drop', 'ALL', '--new-session',
               '--die-with-parent', '--clearenv', '--ro-bind', '/usr', '/usr']
    for name in ('/lib', '/lib64'):
        if Path(name).exists():
            command += ['--ro-bind', name, name]
    command += ['--ro-bind', str(runtime.python_prefix), '/runtime',
                '--ro-bind', str(runtime.site_packages), '/packages',
                '--ro-bind', str(bundle), '/job', '--proc', '/proc', '--dev', '/dev',
                '--size', str(runtime.scratch_bytes), '--tmpfs', '/tmp',
                '--dir', '/home', '--dir', '/home/sandbox', '--chdir', '/job',
                '--setenv', 'PATH', '/runtime/bin:/usr/bin', '--setenv', 'HOME', '/home/sandbox',
                '--setenv', 'PYTHONHASHSEED', '0', '--setenv', 'OMP_NUM_THREADS', '1',
                '--setenv', 'MKL_NUM_THREADS', '1', '--setenv', 'OPENBLAS_NUM_THREADS', '1',
                '/runtime/bin/python3.11', '-I', '-S', '/job/bootstrap.py']
    return command


def service_command(runtime: Runtime, bundle: Path, unit: str) -> list[str]:
    if not unit.startswith('rwsp-phase2-sandbox-') or not unit.endswith('.service'):
        raise ValueError('invalid sandbox unit')
    token = unit.removeprefix('rwsp-phase2-sandbox-').removesuffix('.service')
    if len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
        raise ValueError('invalid sandbox unit identity')
    properties = {'User': 'root', 'Group': 'root', 'SupplementaryGroups': '',
                  'MemoryMax': str(runtime.memory_bytes), 'MemorySwapMax': '0',
                  'TasksMax': str(runtime.pids), 'CPUQuota': '100%',
                  'LimitCPU': str(runtime.cpu_seconds), 'LimitFSIZE': str(runtime.scratch_bytes),
                  'LimitCORE': '0', 'RuntimeMaxSec': str(runtime.wall_seconds),
                  'TimeoutStopSec': '2', 'KillMode': 'control-group', 'SendSIGKILL': 'yes',
                  'NoNewPrivileges': 'yes', 'UMask': '0077', 'WorkingDirectory': '/',
                  'Slice': 'system.slice', 'ProtectControlGroups': 'yes', 'ProtectKernelTunables': 'yes',
                  'ProtectKernelModules': 'yes', 'RestrictSUIDSGID': 'yes'}
    command = ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--quiet', '--wait',
               '--pipe', '--collect', '--service-type=exec', '--unit=' + unit]
    command += ['--property=' + key + '=' + value for key, value in properties.items()]
    if not (runtime.python_prefix / 'bin/python3.11').is_file() or not runtime.site_packages.is_dir():
        raise ValueError('pinned runtime unavailable')
    drop = ['/usr/bin/setpriv', '--reuid=1001', '--regid=1004', '--clear-groups',
            '--bounding-set=-all', '--inh-caps=-all', '--ambient-caps=-all', '--no-new-privs', '--']
    return command + drop + bubblewrap_command(runtime, bundle)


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
    observed_limits = {}
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env={'PATH': os.defpath}, start_new_session=True)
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
        process.wait(timeout=5)
        selector.close(); process.stdout.close(); process.stderr.close()
    if not cleanup['confirmed']:
        status = 'error'
    return {'status': status, 'stdout': bytes(output), 'stderr': bytes(errors),
            'cleanup': cleanup, 'unit': unit, 'cgroup': cgroup, 'observed_limits': observed_limits}


BOOTSTRAP = b'''import sys\nsys.path.insert(0, "/packages")\nimport runpy\nrunpy.run_path("/job/candidate.py", run_name="__main__")\n'''

# Fixed trusted script. It neither spawns attackers nor imports model libraries.
PROBE = b'''import json, os, socket, resource, time
assert os.geteuid() == 1001
assert os.getegid() == 1004
assert os.getgroups() == []
assert resource.getrlimit(resource.RLIMIT_CPU)[0] == 5
assert resource.getrlimit(resource.RLIMIT_FSIZE)[0] == 67108864
assert set(os.environ) <= {"PATH", "HOME", "PYTHONHASHSEED", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "LC_CTYPE"}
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
try:
    open("/job/forbidden", "w"); raise AssertionError("input writable")
except OSError:
    pass
open("/tmp/allowed", "w").write("scratch")
assert os.readlink("/proc/self/ns/net") != EXPECTED_HOST_NET
assert os.readlink("/proc/self/ns/mnt") != EXPECTED_HOST_MNT
assert os.readlink("/proc/self/ns/pid") != EXPECTED_HOST_PID
time.sleep(.5)
print(json.dumps({"probe": "isolated", "uid": os.geteuid(), "gid": os.getegid(), "groups": os.getgroups(), "pid": os.getpid()}))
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
        bundle = Path(directory)
        for name, value in {'bootstrap.py': BOOTSTRAP, **files}.items():
            (bundle / name).write_bytes(value)
        unit = 'rwsp-phase2-sandbox-' + uuid.uuid4().hex + '.service'
        result = _capture(service_command(runtime, bundle, unit), runtime, unit)
    result['boundary_sha256'] = boundary_digest(runtime)
    result['input_sha256'] = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return result


def run_probe(runtime: Runtime) -> dict:
    """Requires a committed reviewed protocol and controller GO before calling."""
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
    limits = result['observed_limits']
    expected = {'memory.max': str(runtime.memory_bytes), 'memory.swap.max': '0', 'pids.max': str(runtime.pids)}
    quota = limits.get('cpu.max', '').split()
    cpu_ok = len(quota) == 2 and quota[0].isdigit() and quota[1].isdigit() and int(quota[0]) == int(quota[1])
    result['accepted'] = (result['status'] == 'ok' and observed.get('probe') == 'isolated'
                          and all(limits.get(key) == value for key, value in expected.items()) and cpu_ok)
    return result


def run_candidate(runtime: Runtime, files: dict[str, bytes], attestation: dict) -> dict:
    """Attestation comes from the trusted controller's accepted probe manifest.

    This is a gate against accidental premature execution, not authentication of an
    attacker-controlled controller. The surgeon must never control this argument.
    """
    if (attestation.get('accepted') is not True or attestation.get('status') != 'ok'
            or attestation.get('boundary_sha256') != boundary_digest(runtime)
            or attestation.get('cleanup', {}).get('confirmed') is not True):
        raise ValueError('accepted current-boundary isolation attestation required')
    return _run(runtime, files)


def audit_runtime(runtime: Runtime) -> dict:
    """Refuse external symlink dependencies; never follow links during traversal."""
    roots = (runtime.python_prefix, runtime.site_packages, Path('/usr'))
    checked = 0; links = 0
    for root in roots[:2]:
        for directory, directories, files in os.walk(root, followlinks=False):
            for name in directories + files:
                checked += 1
                if checked > 250000:
                    raise ValueError('runtime audit exceeds metadata budget')
                path = Path(directory) / name
                if path.is_symlink():
                    links += 1
                    target = path.resolve(strict=True)
                    if not any(target.is_relative_to(allowed) for allowed in roots):
                        raise ValueError('runtime symlink escapes explicit mounts')
    return {'entries': checked, 'symlinks': links}


def frozen_policy(runtime: Runtime) -> dict:
    """The recorded policy and privileged command share this exact fixed contract."""
    return {
        'id': 'phase2-sandbox-preflight-20261109', 'backend': 'systemd-cgroup-v2-bubblewrap',
        'unit_prefix': 'rwsp-phase2-sandbox-', 'service_user': 'root', 'service_group': 'root',
        'candidate_uid': 1001, 'candidate_gid': 1004, 'candidate_supplementary_groups': [],
        'privilege_drop_executable': '/usr/bin/setpriv', 'swap_bytes': 0, 'attempts': 1,
        'stop_on_failure': True,
        'python_prefix': str(runtime.python_prefix), 'site_packages': str(runtime.site_packages),
        **{key: value for key, value in vars(runtime).items() if not isinstance(value, Path)},
        'readonly_mount_sources': ['/usr', '/lib', '/lib64', str(runtime.python_prefix),
                                   str(runtime.site_packages), 'controller-created-explicit-bundle'],
        'readonly_mount_destinations': ['/usr', '/lib', '/lib64', '/runtime', '/packages', '/job'],
        'private_mounts': ['proc:/proc', 'minimal-dev:/dev', 'tmpfs-64MiB:/tmp', 'empty:/home/sandbox']}


def preflight(protocol_path: Path, output: Path) -> dict:
    """Reserve the single attempt before audit/launch; persist failures as evidence."""
    from rwsp.operational import committed_protocol
    output.parent.mkdir(parents=True, exist_ok=True)
    # Even an interrupted controller leaves an explicit consumed attempt record.
    with output.open('x') as stream:
        result = {'status': 'error', 'accepted': False, 'error': 'preflight interrupted before result'}
        json.dump(result, stream); stream.flush(); os.fsync(stream.fileno())
        try:
            protocol = committed_protocol(protocol_path)
            runtime = Runtime(Path(protocol['python_prefix']), Path(protocol['site_packages']),
                              protocol['wall_seconds'], protocol['cpu_seconds'], protocol['memory_bytes'],
                              protocol['pids'], protocol['scratch_bytes'], protocol['output_bytes'])
            expected = frozen_policy(runtime)
            if any(protocol.get(key) != value for key, value in expected.items()):
                raise ValueError('frozen protocol disagrees with launcher policy')
            if runtime.python_prefix != Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu') or runtime.site_packages != Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'):
                raise ValueError('unapproved runtime mount')
            result = run_probe(runtime)
            result['stdout'] = result['stdout'].decode('utf-8', errors='replace')
            result['stderr'] = result['stderr'].decode('utf-8', errors='replace')
            result['protocol_sha256'] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
        except Exception as error:
            result = {'status': 'error', 'accepted': False, 'error_type': type(error).__name__,
                      'error': str(error)[:2000], 'cleanup': {'confirmed': False}}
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
