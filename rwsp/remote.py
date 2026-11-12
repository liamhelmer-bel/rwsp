"""Bounded immutable bundles and SSH argv plans; no transport or paid launcher."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shlex

from .run_spec import approval_report, exact_fields, identifier, validate_run_spec
from .targets import canonical_json, read_regular, require_hash, strict_json

_MAX_FILE = 16 * 1024 * 1024
_MAX_BUNDLE = 32 * 1024 * 1024
_FIXED = {'pyproject.toml', 'environments/phase3-cpu/uv.lock',
          'docs/phase4/model-init-manifest.json', 'docs/phase4/synthetic-data-manifest.json',
          'experiments/20261111-surgeon-training-smoke-v1/protocol.toml',
          'data/phase4/synthetic-v1/reward.jsonl', 'run-spec.json'}


def _relative(name):
    if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z0-9_./-]{1,200}', name):
        raise ValueError('unsafe relative path')
    path = PurePosixPath(name)
    if path.is_absolute() or str(path) != name or any(part in ('.', '..') for part in path.parts):
        raise ValueError('noncanonical relative path')
    return path


def _allowed(name):
    path = _relative(name)
    if name not in _FIXED and not (path.parent == PurePosixPath('rwsp') and path.suffix == '.py'):
        raise ValueError('file outside explicit source/input allowlist')
    return path


def _trusted_file(root, name):
    relative = _relative(name)
    root = Path(root).absolute()
    if any(ancestor.is_symlink() for ancestor in (root, *root.parents)):
        raise ValueError('symlink root or ancestor')
    for parent in relative.parents:
        if (root / parent).is_symlink():
            raise ValueError('symlink parent')
    return root / relative


def _validate_manifest(manifest):
    exact_fields(manifest, {'schema_version', 'files', 'total_bytes'}, 'bundle')
    if type(manifest['schema_version']) is not int or manifest['schema_version'] != 1:
        raise ValueError('unsupported bundle')
    files = manifest['files']
    if not isinstance(files, dict) or not 1 <= len(files) <= 256:
        raise ValueError('invalid bundle count')
    total = 0
    for name, record in files.items():
        _allowed(name)
        exact_fields(record, {'size', 'sha256'}, 'file identity')
        require_hash(record['sha256'])
        if type(record['size']) is not int or not 0 <= record['size'] <= _MAX_FILE:
            raise ValueError('invalid file size')
        total += record['size']
    if type(manifest['total_bytes']) is not int or manifest['total_bytes'] != total or total > _MAX_BUNDLE:
        raise ValueError('bundle exceeds size or mismatched total')
    return manifest


def validate_bundle_manifest(manifest):
    """Pure bounded manifest validation; this does not inspect a filesystem."""
    _validate_manifest(manifest)
    if len(canonical_json(manifest)) > 65536:
        raise ValueError('bundle manifest exceeds control budget')
    return manifest


def validate_artifact_manifest(manifest):
    """Pure artifact contract, including the manifest's own byte budget."""
    total = _validate_artifacts(manifest)
    size = len(canonical_json(manifest))
    if size > 65536 or total + size > _MAX_FILE:
        raise ValueError('artifact manifest or aggregate exceeds budget')
    return manifest


def create_bundle(root, destination, relative_paths):
    """Snapshot only explicitly selected files; never recurse over a home or repository."""
    names = list(relative_paths)
    if not 1 <= len(names) <= 256 or len(set(names)) != len(names):
        raise ValueError('invalid or duplicate bundle paths')
    payloads = {}
    for name in names:
        _allowed(name)
        payloads[name] = read_regular(_trusted_file(root, name), _MAX_FILE)
    manifest = {'schema_version': 1, 'files': {
        name: {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        for name, data in sorted(payloads.items())},
        'total_bytes': sum(map(len, payloads.values()))}
    _validate_manifest(manifest)
    destination = Path(destination)
    _trusted_file(destination.parent, destination.name)
    destination.mkdir(mode=0o700)  # exclusive stage; refuse existing tree
    for name, data in payloads.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
        path.chmod(0o444)
    with (destination / 'bundle-manifest.json').open('xb') as stream:
        stream.write(canonical_json(manifest))
    (destination / 'bundle-manifest.json').chmod(0o444)
    return manifest


def verify_bundle(directory, manifest):
    """Verify exact contents, refusing links, extra files and identity changes."""
    _validate_manifest(manifest)
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('invalid bundle directory')
    _trusted_file(directory, 'bundle-manifest.json')
    _check_tree(directory, set(manifest['files']) | {'bundle-manifest.json'})
    recorded = strict_json(read_regular(directory / 'bundle-manifest.json', 65536))
    if recorded != manifest:
        raise ValueError('bundle manifest mismatch')
    for name, record in manifest['files'].items():
        payload = read_regular(_trusted_file(directory, name), _MAX_FILE)
        if len(payload) != record['size'] or hashlib.sha256(payload).hexdigest() != record['sha256']:
            raise ValueError('bundle content identity mismatch')
    return {'status': 'ok', 'bundle_sha256': hashlib.sha256(canonical_json(manifest)).hexdigest(),
            'total_bytes': manifest['total_bytes']}


def _destination(host, remote_root, run_id):
    if not isinstance(host, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]{0,126}', host):
        raise ValueError('expected allowlisted DNS host or IPv4, without user/options')
    # Deliberately narrow operator-selected staging root; never /home or /tmp alone.
    if not isinstance(remote_root, str) or not re.fullmatch(r'/srv/rwsp/[a-zA-Z0-9_-]{1,48}', remote_root):
        raise ValueError('remote root must be /srv/rwsp/<public-owner>')
    identifier(run_id)
    return f'{remote_root}/{run_id}'


def build_plan(spec, host, remote_root, bundle):
    """Return reviewable argument vectors only. Never invoke SSH or trust a claimed cap."""
    spec = validate_run_spec(spec)
    _validate_manifest(bundle)
    stage = _destination(host, remote_root, spec['run_id'])
    digest = hashlib.sha256(canonical_json(bundle)).hexdigest()
    image = spec['image_digest']
    ssh = ['ssh', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes', '-oConnectTimeout=10', '--', host]
    verify = ['/opt/rwsp-control/bin/python', '-I', '-m', 'rwsp.remote', '--verify',
              f'{stage}/bundle', '--sha256', digest]
    # Container argv is a proposal, with explicit backend/runtime gaps below.
    limits = spec['limits']
    container = ['podman', 'run', '--rm', '--pull=never', '--network=none', '--read-only',
                 '--cap-drop=ALL', '--security-opt=no-new-privileges', '--user=65534:65534',
                 f'--memory={limits["memory_bytes"]}', f'--cpus={limits["cpus"]}',
                 f'--pids-limit={limits["pids"]}', '--ulimit', f'cpu={limits["cpu_seconds"]}',
                 '--env=PYTHONDONTWRITEBYTECODE=1', '--env=HF_HUB_OFFLINE=1',
                 '--env=TRANSFORMERS_OFFLINE=1', '--workdir=/workspace',
                 '--volume', f'{stage}/bundle:/workspace:ro',
                 '--volume', f'{stage}/output:/output:rw',
                 image or '<MISSING_DIGEST_PINNED_IMAGE>',
                 '/opt/rwsp-runtime/bin/python', '-m', 'rwsp.training_smoke',
                 'run', '--output', '/output']
    return {'schema_version': 1, 'mode': 'dry_run_only', 'remote_directory': stage,
            'bundle_sha256': digest, 'required_approval': approval_report(spec),
            'operation_order': ['prepare', 'transfer', 'verify', 'provision_output', 'container', 'bounded_collect'],
            'prepare_argv': ssh + [shlex.join(['/usr/bin/mkdir', '-m', '700', stage])],
            'transfer_argv': ['scp', '-r', '-B', '-oStrictHostKeyChecking=yes',
                              '-oConnectTimeout=10', '--', './bundle', f'{host}:{stage}/bundle'],
            'verify_argv': ssh + [shlex.join(verify)],
            'provision_output_argv': ssh + [shlex.join(['/usr/bin/mkdir', '-m', '700', f'{stage}/output'])],
            'container_argv': container,
            'collect_argv': ['scp', '-r', '-B', '-oStrictHostKeyChecking=yes',
                            '-oConnectTimeout=10', '--', f'{host}:{stage}/output', './collected-output'],
            'unimplemented': ['transport execution', 'provider termination verification',
                              'remote wall watchdog', 'bounded artifact collection',
                              'trusted installed /opt/rwsp-control verifier',
                              'backend-specific tested image/runtime'],
            'launch_allowed': False}


def main():
    """Fixed verification helper, usable in an isolated interpreter on a staged bundle."""
    import argparse
    parser = argparse.ArgumentParser(description='Verify an immutable RWSP transfer bundle')
    parser.add_argument('--verify', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    require_hash(args.sha256)
    payload = read_regular(args.verify / 'bundle-manifest.json', 65536)
    manifest = strict_json(payload)
    if hashlib.sha256(canonical_json(manifest)).hexdigest() != args.sha256:
        parser.error('manifest digest mismatch')
    print(canonical_json(verify_bundle(args.verify, manifest)).decode())


def verify_artifacts(directory, manifest=None):
    """Verify a quiescent collected tree before ingestion; never deserialize weights.

    This bounds local restore verification, not SCP bandwidth. Remote transport
    remains disabled until a bounded streaming collector has been implemented.
    """
    directory = Path(directory)
    _trusted_file(directory, 'artifact-manifest.json')
    manifest_bytes = read_regular(directory / 'artifact-manifest.json', 65536)
    recorded = strict_json(manifest_bytes)
    if manifest is not None and recorded != manifest:
        raise ValueError('artifact manifest mismatch')
    total = _validate_artifacts(recorded)
    if total + len(manifest_bytes) > _MAX_FILE:
        raise ValueError('artifact tree including manifest exceeds byte budget')
    files = recorded['files']
    _check_tree(directory, set(files) | {'artifact-manifest.json'})
    for name, record in files.items():
        payload = read_regular(_trusted_file(directory, name), record['size_bytes'])
        if len(payload) != record['size_bytes'] or hashlib.sha256(payload).hexdigest() != record['sha256']:
            raise ValueError('artifact identity mismatch')
    return {'schema_version': 1, 'status': 'integrity_verified_only', 'manifest': recorded,
            'manifest_sha256': hashlib.sha256(canonical_json(recorded)).hexdigest(), 'total_bytes': total}


def _validate_artifacts(recorded):
    exact_fields(recorded, {'schema_version', 'files'}, 'artifact manifest')
    if type(recorded['schema_version']) is not int or recorded['schema_version'] != 1:
        raise ValueError('unsupported artifact manifest')
    files = recorded['files']
    if not isinstance(files, dict) or not 1 <= len(files) <= 256:
        raise ValueError('invalid artifact count')
    total = 0
    for name, record in files.items():
        path = _relative(name)
        if any(part.startswith('.') or any(secret in part.lower() for secret in ('secret', 'credential', 'token', 'private', 'id_rsa', 'id_ed25519')) for part in path.parts):
            raise ValueError('secret or hidden artifact name excluded')
        if name == 'artifact-manifest.json' or path.suffix not in ('.json', '.jsonl', '.safetensors', '.stdout', '.stderr'):
            raise ValueError('artifact type outside allowlist')
        exact_fields(record, {'size_bytes', 'sha256'}, 'artifact identity')
        require_hash(record['sha256'])
        if type(record['size_bytes']) is not int or not 0 <= record['size_bytes'] <= _MAX_FILE:
            raise ValueError('invalid artifact size')
        total += record['size_bytes']
    if total > _MAX_FILE:
        raise ValueError('artifact byte budget exceeded')
    return total


def _check_tree(directory, expected):
    """Bound directory traversal by the manifest, rejecting even empty extras."""
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('invalid artifact directory')
    allowed_dirs = {parent.as_posix() for name in expected for parent in PurePosixPath(name).parents if parent != PurePosixPath('.')}
    seen, pending = set(), [directory]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                path = Path(entry.path)
                relative = path.relative_to(directory).as_posix()
                if entry.is_symlink() or relative not in expected | allowed_dirs:
                    raise ValueError('unexpected path or symlink')
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                else:
                    seen.add(relative)
    if seen != expected:
        raise ValueError('artifact file set mismatch')


def execute_remote(*args, **kwargs):
    """No operational adapter exists; caller approval flags cannot authorize one."""
    raise PermissionError('remote execution disabled: reviewed transport, bounded collection, provider billing termination/expiry and specific run approval are unimplemented')


if __name__ == '__main__':
    main()
