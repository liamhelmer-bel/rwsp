"""Fixed independently installed stage/collect receiver; no execution operation."""
import argparse
import hashlib
import os
from pathlib import Path
import signal
import stat
import sys
import time

from . import remote_files as files
from .remote import validate_artifact_manifest
from .remote_wire import (Reader, STAGE_WIRE_BYTES, CONTROL_BYTES, frame, sha,
                          stage_contract, collect_contract, write_all, artifact_response)
from .targets import canonical_json, strict_json

RECEIVER_ROOT = '/srv/rwsp'
RECEIVER_SECONDS = 60
RECEIVER_IMPORT_FILES = ('__init__.py', 'remote_receiver.py', 'remote_files.py', 'remote_wire.py',
                         'remote.py', 'run_spec.py', 'targets.py', 'replay_patch.py')
CONTROLLER_IMPORT_FILES = ('__init__.py', 'remote_transport.py', 'remote_files.py', 'remote_wire.py',
                           'remote.py', 'run_spec.py', 'targets.py', 'replay_patch.py', 'operational.py')
INSTALLED_DISTRIBUTION_FILES = tuple(sorted(set(RECEIVER_IMPORT_FILES) | set(CONTROLLER_IMPORT_FILES)))


def installed_identity():
    """Distribution-superset self-identity, not independent installation evidence.

    The named receiver and controller import closures are separate; the installed
    distribution intentionally seals their union, including unused receiver files.
    """
    root = Path(__file__).resolve().parent
    records = {}
    for name in INSTALLED_DISTRIBUTION_FILES:
        path = root / name
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info = os.fstat(fd)
            before = files.identity(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o022 or info.st_size > 1024**2):
                raise ValueError('unsafe receiver installation')
            data = os.read(fd, 1024**2 + 1)
            if len(data) != info.st_size or files.identity(fd) != before:
                raise ValueError('receiver installation changed')
            records[name] = hashlib.sha256(data).hexdigest()
        finally:
            os.close(fd)
    return sha(canonical_json(records))


def _stage(request, reader, root, deadline):
    with files.directory(root, [request['owner']], create=True) as owner:
        os.mkdir(request['run_id'], 0o700, dir_fd=owner)  # exclusive consumed marker
        with files.directory(owner, [request['run_id']]) as stage:
            try:
                return _receive_stage(request, reader, stage, deadline)
            except BaseException:
                files.save_bytes(stage, 'incomplete.json', b'{"status":"incomplete"}', deadline)
                raise


def _receive_stage(request, reader, stage, deadline):
    manifest = request['manifest']
    for name, record in sorted(manifest['files'].items()):
        files.receive_file(stage, name, record, reader, deadline)
    reader.eof()
    files.save_bytes(stage, 'bundle-manifest.json', canonical_json(manifest), deadline)
    files.exact_tree(stage, set(manifest['files']) | {'bundle-manifest.json'}, deadline)
    for name, record in manifest['files'].items():
        files.stream_file(stage, name, record, deadline, lambda data: None)
    receipt = {'schema_version': 1, 'status': 'staged_integrity_only',
               'owner': request['owner'], 'run_id': request['run_id'],
               'receiver_sha256': request['receiver_sha256'],
               'bundle_sha256': request['bundle_sha256'], 'spec_sha256': request['spec_sha256'],
               'git_claims': request['git_claims'], 'execution_authorized': False}
    files.save_bytes(stage, 'stage-receipt.json', canonical_json(receipt), deadline)
    os.fsync(stage)
    return receipt


def _collect(request, reader, root, output, deadline):
    reader.eof()
    with files.directory(root, [request['owner'], request['run_id']]) as stage:
        receipt = files.read_bytes(stage, 'stage-receipt.json', CONTROL_BYTES, deadline)
        if sha(receipt) != request['stage_receipt_sha256']:
            raise ValueError('stage receipt mismatch')
        saved = strict_json(receipt)
        if (canonical_json(saved) != receipt or saved['status'] != 'staged_integrity_only' or
                saved['execution_authorized'] is not False or
                (saved['owner'], saved['run_id'], saved['receiver_sha256']) != (
                request['owner'], request['run_id'], request['receiver_sha256'])):
            raise ValueError('stage identity mismatch')
        with files.directory(stage, ['output']) as result:
            manifest_bytes = files.read_bytes(result, 'artifact-manifest.json', CONTROL_BYTES, deadline)
            manifest = validate_artifact_manifest(strict_json(manifest_bytes))
            if canonical_json(manifest) != manifest_bytes or sha(manifest_bytes) != request['artifact_manifest_sha256']:
                raise ValueError('artifact manifest mismatch')
            expected = set(manifest['files']) | {'artifact-manifest.json'}
            files.exact_tree(result, expected, deadline)
            response = {'schema_version': 1, 'operation': 'collected', 'manifest': manifest,
                        'stage_receipt_sha256': request['stage_receipt_sha256']}
            artifact_response(response, request)
            write_all(output, frame(response), deadline)
            for name, record in sorted(manifest['files'].items()):
                files.stream_file(result, name, record, deadline,
                                  lambda data: write_all(output, data, deadline), 'size_bytes')
            files.stream_file(result, 'artifact-manifest.json',
                              {'size': len(manifest_bytes), 'sha256': sha(manifest_bytes)}, deadline,
                              lambda data: None)
            files.exact_tree(result, expected, deadline)


def serve(input_stream, output_stream):
    """One fixed operation; alarm terminates independently of blocked reads."""
    if os.geteuid() == 0:
        raise PermissionError('receiver refuses root')
    previous = signal.getsignal(signal.SIGALRM)
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise ValueError('receiver refuses an existing timer')
    signal.signal(signal.SIGALRM, lambda signum, stack: os._exit(124))
    signal.setitimer(signal.ITIMER_REAL, RECEIVER_SECONDS)
    root = None
    try:
        deadline = time.monotonic() + RECEIVER_SECONDS
        reader = Reader(input_stream, STAGE_WIRE_BYTES, deadline)
        request = reader.control()
        operation = request.get('operation') if isinstance(request, dict) else None
        if operation == 'stage':
            stage_contract(request)
        elif operation == 'collect':
            collect_contract(request)
        else:
            raise ValueError('unknown receiver operation')
        if request['receiver_sha256'] != installed_identity():
            raise ValueError('installed receiver identity mismatch')
        root = files.open_root(RECEIVER_ROOT)
        if operation == 'stage':
            write_all(output_stream, frame(_stage(request, reader, root, deadline)), deadline)
        else:
            _collect(request, reader, root, output_stream, deadline)
        output_stream.flush()
    finally:
        if root is not None:
            os.close(root)
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serve-v1', action='store_true', required=True)
    parser.parse_args()
    try:
        serve(sys.stdin.buffer, sys.stdout.buffer)
    except (ValueError, OSError, TimeoutError):
        # Never print payloads, paths, SSH errors or secret-bearing exception text.
        sys.stderr.write('receiver rejected transfer\n')
        raise SystemExit(1)


if __name__ == '__main__':
    main()
