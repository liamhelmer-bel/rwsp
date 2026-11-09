"""Single fixed service-credential diagnostic; never containment attestation.

The controller may run in the project venv. The privileged service executes only
setpriv's read-only dump mode, with no identity transition or candidate code.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

from rwsp import sandbox

ROOT = Path(__file__).resolve().parent.parent
DUMP = ['/usr/bin/setpriv', '--dump', '--dump', '--dump']


RUNTIME = sandbox.Runtime(
    Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu'),
    Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'))


def frozen_policy() -> dict:
    return {'id': 'phase2-service-credential-diagnostic-20261109',
            'purpose': 'Read-only credentials of fixed root service before privilege drop',
            'attempts': 1, 'stop_on_failure': True, 'containment_attestation': False,
            'executable': '/usr/bin/setpriv', 'arguments': ['--dump', '--dump', '--dump'],
            'exec_stop_post': False, 'identity_mutation': False, 'service_user': 'root',
            'service_group': 'root', 'no_new_privileges': True, 'restrict_suid_sgid': True,
            'python_prefix': str(RUNTIME.python_prefix),
            'site_packages': str(RUNTIME.site_packages),
            **{key: value for key, value in vars(RUNTIME).items() if not isinstance(value, Path)},
            'swap_bytes': 0, 'cpu_quota': '100%', 'monitor_expected': False}


def diagnostic_command(bundle: Path, unit: str) -> list[str]:
    config = RUNTIME
    command = sandbox.service_command(config, bundle, unit)
    suffix = sandbox._drop(sandbox.CANDIDATE_UID, sandbox.CANDIDATE_GID) + sandbox.bubblewrap_command(config, bundle, unit)
    # Validate exact suffix and exactly one known monitor property before removing
    # either. No arbitrary command or runtime policy is accepted from callers.
    if command[-len(suffix):] != suffix:
        raise ValueError('sandbox main command differs from fixed diagnostic template')
    prefix = command[:-len(suffix)]
    monitors = [item for item in prefix if item.startswith('--property=ExecStopPost=')]
    evidence = bundle.parent / 'evidence' / (unit + '.json')
    expected = '--property=ExecStopPost=' + ' '.join(sandbox._drop(1001, 1004) + [
        '/usr/bin/python3', '-I', str(ROOT / 'rwsp/sandbox_monitor.py'), unit, str(evidence)])
    if monitors != [expected] or '/usr/bin/setpriv' in prefix or '/usr/bin/bwrap' in prefix:
        raise ValueError('sandbox monitor differs from fixed diagnostic template')
    return [item for item in prefix if item != expected] + DUMP


def parse_dump(raw: str) -> dict:
    """Preserve capability text exactly; reject missing or duplicate fields."""
    names = ('uid', 'euid', 'suid', 'gid', 'egid', 'sgid', 'no_new_privs',
             'Effective capabilities', 'Permitted capabilities', 'Inheritable capabilities',
             'Ambient capabilities', 'Capability bounding set', 'Securebits')
    fields = {}
    for line in raw.splitlines():
        name, separator, value = line.partition(':')
        if separator and name in names:
            if name in fields:
                raise ValueError('duplicate credential field: ' + name)
            fields[name] = value.strip()
    if set(fields) != set(names):
        raise ValueError('incomplete credential dump')
    for name in names[:7]:
        if not fields[name].isascii() or not fields[name].isdecimal():
            raise ValueError('invalid numeric credential field: ' + name)
        fields[name] = int(fields[name])
    return fields


def run_diagnostic(protocol_path: Path, output: Path) -> dict:
    """Reserve before preparation, persist negatives, consume one exclusive attempt."""
    from rwsp.operational import committed_protocol
    from rwsp.provenance import capture, require_constants
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream:
        result = {'status': 'error', 'accepted': False, 'containment_attestation': False,
                  'error': 'credential diagnostic interrupted before result',
                  'monitor_expected': False}
        json.dump(result, stream); stream.flush(); os.fsync(stream.fileno())
        try:
            protocol = committed_protocol(protocol_path)
            require_constants(protocol, frozen_policy())
            names = ('__init__.py', 'service_credentials.py', 'sandbox.py', 'sandbox_monitor.py',
                     'rocm.py', 'operational.py', 'provenance.py')
            result['runtime_provenance'] = capture([ROOT / 'rwsp' / name for name in names]
                                                  + [protocol_path.resolve(), ROOT / 'uv.lock'])
            result['protocol_sha256'] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
            result['executables_sha256'] = {name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
                                            for name in ('/usr/bin/setpriv', '/usr/bin/systemd-run',
                                                         '/usr/bin/systemctl', '/usr/bin/sudo')}
            with tempfile.TemporaryDirectory(prefix='rwsp-credentials-') as directory:
                bundle = Path(directory) / 'bundle'; bundle.mkdir(mode=0o755)
                unit = 'rwsp-phase2-sandbox-' + uuid.uuid4().hex + '.service'
                command = diagnostic_command(bundle, unit)
                result['command'] = command
                observed = sandbox._capture(command, RUNTIME, unit)
                result.update(observed)
            result.pop('error', None)
            result['stdout'] = result['stdout'].decode('utf-8', errors='strict')
            result['stderr'] = result['stderr'].decode('utf-8', errors='replace')
            if result['status'] != 'ok' or result.get('cleanup', {}).get('confirmed') is not True:
                raise ValueError('credential service failed or cleanup unconfirmed')
            result['credentials'] = parse_dump(result['stdout'])
            # A completed diagnostic is an observation, never a candidate gate.
            result['complete'] = True
        except Exception as error:
            result.update(status='error', complete=False, error_type=type(error).__name__,
                          error=str(error)[:2000])
            result.setdefault('cleanup', {'confirmed': False})
        result['accepted'] = False
        result['containment_attestation'] = False
        for key in ('stdout', 'stderr'):
            if isinstance(result.get(key), bytes):
                result[key] = result[key].decode('utf-8', errors='replace')
        stream.seek(0); stream.truncate()
        json.dump(result, stream, indent=2); stream.flush(); os.fsync(stream.fileno())
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = run_diagnostic(args.protocol, args.output)
    print(json.dumps({'status': report['status'], 'complete': report.get('complete', False),
                      'containment_attestation': False}))
    raise SystemExit(0 if report.get('complete') else 1)
