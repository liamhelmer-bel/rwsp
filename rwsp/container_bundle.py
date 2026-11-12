"""Offline CPU runtime build context preparation; never resolves or downloads packages."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

from .targets import canonical_json, read_regular, require_hash, strict_json

BASE_IMAGE = 'localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1'
_MAX_FILE = 1024 * 1024 * 1024
_MAX_TOTAL = 3 * 1024 * 1024 * 1024


def _copy_link(source, path, output):
    relative = path.parent.relative_to(source)
    # Both interpreter aliases are deliberately recreated after relocation.
    if relative == Path('bin') and path.name in ('python', 'python3', 'python3.11'):
        return
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(source):
        raise ValueError('runtime symlink escapes selected prefix')
    output.symlink_to(os.path.relpath(resolved, path.parent), target_is_directory=resolved.is_dir())


def _snapshot_identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _copy_cached_runtime_file(path, output, budget):
    """Trusted selected cache input may have hardlinks; output is an independent file."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= _MAX_FILE:
            raise ValueError('runtime source must be bounded regular file')
        budget[0] += before.st_size
        if budget[0] > _MAX_TOTAL:
            raise ValueError('runtime bundle exceeds 3GiB')
        copied = 0
        with output.open('xb') as stream:
            while chunk := os.read(descriptor, 1024 * 1024):
                copied += len(chunk)
                if copied > before.st_size:
                    raise ValueError('runtime source grew during snapshot')
                stream.write(chunk)
        after = os.fstat(descriptor)
        named = os.stat(path, follow_symlinks=False)
        if copied != before.st_size or _snapshot_identity(before) != _snapshot_identity(after):
            raise ValueError('runtime source changed during snapshot')
        if _snapshot_identity(after) != _snapshot_identity(named):
            raise ValueError('runtime source identity changed')
        output.chmod(before.st_mode & 0o755)
    finally:
        os.close(descriptor)


def _regular_identity(path):
    """Streaming identities for independent output files; link refusal stays strict."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > _MAX_FILE:
            raise ValueError('expected independent bounded output file')
        digest, count = hashlib.sha256(), 0
        while chunk := os.read(descriptor, 1024 * 1024):
            count += len(chunk)
            if count > before.st_size:
                raise ValueError('runtime output grew during hashing')
            digest.update(chunk)
        if count != before.st_size or _snapshot_identity(before) != _snapshot_identity(os.fstat(descriptor)):
            raise ValueError('runtime output changed during hashing')
        return {'size': count, 'sha256': digest.hexdigest()}
    finally:
        os.close(descriptor)


def _copy_entry(source, path, output, budget):
    if path.name in ('.env', 'id_rsa', 'id_ed25519') or path.name.endswith(('.pem', '.key')):
        raise ValueError('unexpected secret-like runtime file')
    if path.is_symlink():
        _copy_link(source, path, output)
    elif path.is_file():
        _copy_cached_runtime_file(path, output, budget)
    elif not path.is_dir():
        raise ValueError('unexpected special runtime file')


def _copy_runtime(source, destination, budget, omissions):
    """Copy a selected runtime tree, preserving only links internal to that tree."""
    source = Path(source).resolve(strict=True)
    if not source.is_dir():
        raise ValueError('runtime source must be directory')
    destination.mkdir()
    for current, directories, files in os.walk(source, followlinks=False):
        relative = Path(current).relative_to(source)
        if relative == Path('lib/python3.11/site-packages') and 'pip' in directories:
            directories.remove('pip')
            omissions.append({'tree': destination.name, 'path': 'lib/python3.11/site-packages/pip',
                              'reason': 'unused package installer; excludes vendored public CA bundle'})
        target = destination / relative
        target.mkdir(exist_ok=True)
        for name in directories + files:
            _copy_entry(source, Path(current) / name, target / name, budget)


def _file_manifest(root):
    records = {}
    for current, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            path = Path(current) / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                records[relative] = {'symlink': os.readlink(path)}
            elif path.is_file():
                records[relative] = _regular_identity(path)
    return records


def prepare_runtime(python_prefix, venv, lock_path, lock_sha256, destination):
    """Exclusive local build context; the returned manifest is preparation, not a tested image."""
    require_hash(lock_sha256)
    lock = read_regular(Path(lock_path), 8 * 1024 * 1024)
    if hashlib.sha256(lock).hexdigest() != lock_sha256:
        raise ValueError('runtime lock identity mismatch')
    destination = Path(destination).absolute()
    for selected in (python_prefix, venv):
        if destination.is_relative_to(Path(selected).resolve()):
            raise ValueError('destination must be outside selected runtime trees')
    destination.mkdir(mode=0o700)
    budget = [0]
    omissions = []
    _copy_runtime(python_prefix, destination / 'python', budget, omissions)
    _copy_runtime(venv, destination / 'venv', budget, omissions)
    # CPython recognizes the relocated venv via pyvenv.cfg; no original host paths remain.
    (destination / 'venv' / 'pyvenv.cfg').write_text(
        'home = /opt/rwsp-python/bin\ninclude-system-site-packages = false\nversion = 3.11.15\n')
    for name in ('python', 'python3', 'python3.11'):
        target = destination / 'venv' / 'bin' / name
        if target.exists() or target.is_symlink():
            target.unlink()
        target.symlink_to('/opt/rwsp-python/bin/python3.11')
    # Standalone interpreter links may have been skipped too; use its real binary.
    original = Path(python_prefix) / 'bin' / 'python3.11'
    if not (destination / 'python' / 'bin' / 'python3.11').exists():
        shutil.copyfile(original.resolve(strict=True), destination / 'python' / 'bin' / 'python3.11')
        (destination / 'python' / 'bin' / 'python3.11').chmod(0o755)
    (destination / 'runtime.lock').write_bytes(lock)
    (destination / 'Containerfile').write_text(
        f'FROM {BASE_IMAGE}\nCOPY python /opt/rwsp-python\nCOPY venv /opt/rwsp-runtime\n'
        'ENV PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1\n'
        'USER 65534:65534\nWORKDIR /workspace\n'
        'ENTRYPOINT ["/opt/rwsp-runtime/bin/python"]\n')
    manifest = {'schema_version': 1, 'backend': 'cpu', 'architecture': 'linux-x86_64-gnu',
                'base_image': BASE_IMAGE, 'runtime_lock_sha256': lock_sha256,
                'image_id': None, 'container_run_status': 'unmeasured', 'omissions': omissions,
                'portability': 'Host-copied CPython and CPU venv; OS/shared-library compatibility unmeasured',
                'files': _file_manifest(destination)}
    (destination / 'runtime-manifest.json').write_bytes(canonical_json(manifest))
    return manifest


def prepare_source(root, destination):
    """Freeze clean tracked source without .git; include reward bytes only as pinned input."""
    from .training_smoke import source_identity
    root, destination = Path(root), Path(destination)
    identity = source_identity(root)
    destination.mkdir(mode=0o700)
    for relative, expected in identity['files'].items():
        payload = read_regular(root / relative, 8 * 1024 * 1024)
        if hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError('source changed while packaging')
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        path.chmod(0o444)
    reward = 'data/phase4/synthetic-v1/reward.jsonl'
    metadata = json.loads(read_regular(root / 'docs/phase4/synthetic-data-manifest.json', 65536))
    payload = read_regular(root / reward, 65536)
    if hashlib.sha256(payload).hexdigest() != metadata['splits']['reward']['sha256']:
        raise ValueError('reward input differs from committed manifest')
    path = destination / reward
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    path.chmod(0o444)
    manifest = {'schema_version': 1, **identity}
    (destination / 'runs').mkdir(parents=True, exist_ok=True)
    (destination / 'sourcebundle.json').write_bytes(canonical_json(manifest))
    (destination / 'sourcebundle.json').chmod(0o444)
    # Catch drift after snapshotting too; the experiment also verifies every frozen file.
    if source_identity(root) != identity:
        raise ValueError('source identity changed during packaging')
    return manifest


def verify_runtime(context):
    """Recheck every runtime build input before proposing a no-network build."""
    context = Path(context)
    manifest = json.loads(read_regular(context / 'runtime-manifest.json', 8 * 1024 * 1024))
    if manifest.get('schema_version') != 1 or manifest.get('base_image') != BASE_IMAGE:
        raise ValueError('unsupported runtime context identity')
    records = _file_manifest(context)
    records.pop('runtime-manifest.json', None)
    if records != manifest['files']:
        raise ValueError('runtime build context content changed')
    return hashlib.sha256(canonical_json(manifest)).hexdigest()


def build_argv(context, image_name):
    """Offline build proposal; caller records timed build result and immutable image ID."""
    from .run_spec import identifier
    identifier(image_name)
    context = Path(context).resolve(strict=True)
    verify_runtime(context)
    return ['/opt/podman5/bin/podman', '--runtime', '/opt/podman5/bin/crun',
            'build', '--pull=never', '--network=none', '--layers=false',
            '--tag', f'localhost/{image_name}', '--file', str(context / 'Containerfile'), str(context)]


def run_argv(image_id, source, output, host_ledger, selection='original'):
    """A distinct replay after host success; input ledger and image identities are mandatory."""
    if not isinstance(image_id, str) or not image_id.startswith('sha256:'):
        raise ValueError('container requires immutable locally inspected image ID')
    require_hash(image_id[7:])
    from .training_smoke import _selected
    _selected(selection)
    host_ledger = Path(host_ledger).resolve(strict=True)
    host_payload = read_regular(host_ledger, 1048576)
    host_result = strict_json(host_payload)
    if (not isinstance(host_result, dict) or host_result.get('status') != 'ok' or host_result.get('accounting_complete') is not True
            or host_result.get('backend') != 'cpu'):
        raise ValueError('container replay requires successful complete host ledger')
    source = Path(source).resolve(strict=True)
    output = Path(output).resolve(strict=True)
    if not output.is_dir() or any(output.iterdir()) or source == output:
        raise ValueError('container requires distinct empty output directory')
    read_regular(source / 'sourcebundle.json', 8 * 1024 * 1024)
    followup_args = []
    if selection != 'original':
        import tomllib
        from .training_smoke import _protocol_path, source_identity, require_followup_host
        identity = source_identity(source, source / 'sourcebundle.json', selection=selection)
        protocol = read_regular(source / _protocol_path(selection), 65536)
        require_followup_host(host_result, identity, protocol, selection)
        if tomllib.loads(protocol.decode())['followup']['image_id'] != image_id:
            raise ValueError('follow-up image identity mismatch')
        followup_args = ['--cidfile', str(output / 'container.cid'),
                         '--sysctl=net.ipv4.ping_group_range=65534 65534']
    argv = ['/opt/podman5/bin/podman', '--runtime', '/opt/podman5/bin/crun',
            'run', '--rm', '--pull=never', '--network=none', '--read-only',
            '--cap-drop=ALL', '--security-opt=no-new-privileges',
            '--userns=keep-id:uid=65534,gid=65534', '--user=65534:65534',
            '--cpus=1', '--memory=8589934592', '--pids-limit=128', '--ulimit=cpu=1200:1200',
            '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=67108864',
            '--env=OMP_NUM_THREADS=1', '--env=MKL_NUM_THREADS=1',
            '--env=OPENBLAS_NUM_THREADS=1', '--env=NUMEXPR_NUM_THREADS=1',
            '--env=BLIS_NUM_THREADS=1', '--env=VECLIB_MAXIMUM_THREADS=1',
            '--env=PYTHONDONTWRITEBYTECODE=1', '--workdir=/workspace',
            '--mount', f'type=bind,src={source},dst=/workspace,ro=true',
            '--mount', f'type=bind,src={output},dst=/workspace/runs,rw=true',
            '--mount', f'type=bind,src={host_ledger},dst=/inputs/host-ledger.json,ro=true',
            image_id, '-m', 'rwsp.training_smoke', 'run', '--output', '/workspace/runs/phase4-container-v1',
            '--source-manifest', '/workspace/sourcebundle.json',
            '--host-ledger', '/inputs/host-ledger.json']
    if selection == 'devpts':
        followup_args += ['--mount', 'type=devpts,destination=/dev/pts,uid=65534,gid=65534,mode=0600,max=16',
                          '--http-proxy=false']
    if selection != 'original':
        argv[4:4] = followup_args
        argv[argv.index('--output') + 1] = '/workspace/runs/phase4-container-' + selection + '-v1'
        argv.append('--followup-' + selection)
    return argv


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Prepare offline CPU packaging; never build or launch')
    commands = parser.add_subparsers(dest='command', required=True)
    runtime = commands.add_parser('prepare-runtime')
    runtime.add_argument('--python-prefix', type=Path, required=True)
    runtime.add_argument('--venv', type=Path, required=True)
    runtime.add_argument('--lock', type=Path, required=True)
    runtime.add_argument('--lock-sha256', required=True)
    runtime.add_argument('--destination', type=Path, required=True)
    source = commands.add_parser('prepare-source')
    source.add_argument('--repo', type=Path, required=True)
    source.add_argument('--destination', type=Path, required=True)
    build = commands.add_parser('build-plan')
    build.add_argument('--context', type=Path, required=True)
    build.add_argument('--image-name', required=True)
    run = commands.add_parser('run-plan')
    run.add_argument('--image-id', required=True)
    run.add_argument('--source', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--host-ledger', type=Path, required=True)
    from .training_smoke import add_selection_arguments
    add_selection_arguments(run)
    args = parser.parse_args()
    if args.command == 'prepare-runtime':
        result = prepare_runtime(args.python_prefix, args.venv, args.lock, args.lock_sha256, args.destination)
    elif args.command == 'prepare-source':
        result = prepare_source(args.repo, args.destination)
    elif args.command == 'build-plan':
        result = {'mode': 'dry_run_only', 'argv': build_argv(args.context, args.image_name)}
    else:
        result = {'mode': 'dry_run_only', 'argv': run_argv(args.image_id, args.source, args.output, args.host_ledger, args.selection)}
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
