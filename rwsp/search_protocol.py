"""Frozen parameters and fail-closed local preparation; no endpoint calls here."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from .operational import committed_protocol, verify_files
from .provenance import capture, digest, verify_target_directory
from .targets import canonical_json, strict_json

ROOT = Path(__file__).resolve().parent.parent


def committed_json(path: Path) -> dict:
    raw = subprocess.check_output(['git', 'show', f'HEAD:{path.resolve().relative_to(ROOT)}'], cwd=ROOT)
    if raw != path.read_bytes():
        raise ValueError('uncommitted frozen JSON input')
    return strict_json(raw)


def prepare(protocol_path: Path, output: Path) -> tuple:
    started = time.monotonic()
    if output.exists():
        raise FileExistsError('output exists; use a new output directory')
    protocol = committed_protocol(protocol_path)
    if protocol['kind'] not in ('phase3_lora_smoke', 'phase3_comparison'):
        raise ValueError('unsupported registered task/protocol')
    params_path = ROOT / protocol['parameters']
    params = committed_json(params_path)
    if digest(params_path) != protocol['parameters_sha256']:
        raise ValueError('sealed comparison parameters changed')
    if os.cpu_count() != params['host_logical_cpus']:
        raise ValueError('host CPU count changed')
    for backend in ('cpu','rocm'):
        if digest(ROOT/f'environments/phase3-{backend}/uv.lock') != params[f'{backend}_lock_sha256']:
            raise ValueError('sealed runtime lock changed')
    data_manifest = ROOT / params['data_manifest']
    if digest(data_manifest) != params['data_manifest_sha256']:
        raise ValueError('frozen independent data manifest changed')
    committed_json(data_manifest)
    if digest(ROOT/params['data_directory']/'manifest.json') != params['data_manifest_sha256']:
        raise ValueError('bulk data manifest differs from committed identity')
    if protocol['kind'] == 'phase3_comparison':
        from .search_data import verify
        manifest = verify(ROOT / params['data_directory'])
        devices = []
        for pin in protocol['smoke_reports']:
            path = ROOT / pin['path']
            report = strict_json(path.read_bytes())
            if (digest(path) != pin['sha256'] or report.get('status') != 'ok'
                    or report.get('parameters_sha256') != protocol['parameters_sha256']
                    or any(report.get(key) is not True for key in ('gradient_finite','adapter_updated','base_unchanged','adapter_roundtrip'))):
                raise ValueError('both successful sealed smoke records required')
            devices.append(report.get('device'))
        if sorted(devices) != ['cpu','cuda']:
            raise ValueError('exactly one CPU and one ROCm smoke required')
    else:
        manifest = strict_json(data_manifest.read_bytes())
        from .search_data import load_split
        load_split(ROOT/params['data_directory'],'reward')
    inputs_path = ROOT / params['target_inputs_manifest']
    if digest(inputs_path) != params['target_inputs_manifest_sha256']:
        raise ValueError('target manifest changed')
    verify_files(inputs_path)
    verify_target_directory(inputs_path)
    sources = sorted((ROOT / 'rwsp').glob('*.py')) + [protocol_path, params_path, data_manifest]
    provenance = capture(sources, lock_path=ROOT/'environments/phase3-cpu/uv.lock',
                         venv_path=ROOT/'environments/phase3-cpu/.venv')
    # One attempt per committed protocol, regardless of a different output path.
    latch_dir = ROOT/'runs/phase3-consumed'
    latch_dir.mkdir(parents=True, exist_ok=True)
    protocol_sha = digest(protocol_path)
    with (latch_dir / f'{protocol_sha}.json').open('xb') as stream:
        stream.write(canonical_json({'protocol_sha256': protocol_sha, 'output': str(output.absolute())}))
        stream.flush()
        os.fsync(stream.fileno())
    output.mkdir(parents=True, exist_ok=False)
    (output/'provenance.json').write_bytes(canonical_json(provenance))
    return protocol, params, manifest, started


def verify_editor_pin(params: dict) -> dict:
    pin_path = ROOT / params['editor_pin']
    pin = committed_json(pin_path)
    if digest(pin_path) != params['editor_pin_sha256'] or pin['exclusive_use_required'] is not True:
        raise ValueError('editor service pin/precondition missing')
    matches = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = proc.joinpath('cmdline').read_bytes().split(b'\0')[:-1]
            if argv and argv[0].decode() == pin['argv'][0]:
                matches.append([arg.decode() for arg in argv])
        except (OSError, UnicodeError):
            continue
    if matches != [pin['argv']]:
        raise ValueError('editor process/config identity changed or ambiguous')
    for item in pin['files']:
        path = Path(item['path'])
        if path.stat().st_size != item['size_bytes'] or digest(path) != item['sha256']:
            raise ValueError('editor binary/model artifact changed')
    current = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd='/home/models/rocmfpx', text=True).strip()
    if current != pin['server_source_commit']:
        raise ValueError('editor source version changed')
    return pin


def init_request(params: dict, device: str) -> dict:
    spec = committed_json(ROOT / params['target_spec'])
    if digest(ROOT / params['target_spec']) != params['target_spec_sha256']:
        raise ValueError('target specification changed')
    backend = 'rocm' if device=='cuda' else 'cpu'
    return {'action': 'init', 'target_path': str(ROOT/params['target_path']), 'device': device,
            'runtime_lock':str(ROOT/f'environments/phase3-{backend}/uv.lock'),
            'runtime_lock_sha256':params[f'{backend}_lock_sha256'],
            'runtime_venv':str(ROOT/f'environments/phase3-{backend}/.venv'),
            'cpu_threads': 4, 'target_spec': spec,
            'expected_base_hashes': {item['name']: item['base_sha256'] for item in spec['target']['tensors']}}
