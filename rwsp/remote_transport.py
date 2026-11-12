"""Bounded stage/collect controller. Production connections remain disabled."""
import hashlib
import io
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import struct
import subprocess
import tempfile
import time
import tomllib

from . import remote_files as files
from .operational import kill_process_group as _kill_group
from .remote import validate_bundle_manifest
from .remote_wire import (Reader, CONTROL_BYTES, COLLECT_WIRE_BYTES, PROTOCOL_PATH,
                          REWARD_PATH, REMOTE_COMMAND, artifact_response, check_time,
                          collect_contract, cpu_spec, frame, sha, stage_contract)
from .targets import canonical_json, strict_json, require_hash

SSH_BINARY = '/usr/bin/ssh'
CONNECTIONS_ENABLED = False  # A later endpoint/installation review must change this.
TRANSFER_SECONDS = 60
CLEANUP_SECONDS = 5
FINAL_VERIFY_RESERVE = 5
STDERR_BYTES = 65536
ENVIRONMENT = {'PATH': '/usr/bin:/bin', 'LANG': 'C'}


def _local_pin(path):
    path = Path(path)
    if not path.is_absolute():
        raise ValueError('credential pins require absolute local paths')
    # Descriptor walking rejects links in every ancestor, including the leaf.
    fd = os.open('/', files._DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, files._DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        pin = os.open(path.name, files._REGULAR, dir_fd=fd)
        try:
            info = os.fstat(pin)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    info.st_uid != os.geteuid() or info.st_mode & 0o077 or
                    not 0 < info.st_size <= CONTROL_BYTES):
                raise ValueError('unsafe local credential pin')
        finally:
            os.close(pin)
    finally:
        os.close(fd)
    return str(path)


def ssh_argv(host, user, identity_file, known_hosts):
    if (not isinstance(host, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}', host) or
            not isinstance(user, str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', user) or user == 'root'):
        raise ValueError('invalid fixed SSH endpoint')
    identity, hosts = _local_pin(identity_file), _local_pin(known_hosts)
    options = ['UserKnownHostsFile=' + hosts, 'GlobalKnownHostsFile=/dev/null',
               'StrictHostKeyChecking=yes', 'UpdateHostKeys=no', 'IdentitiesOnly=yes',
               'IdentityAgent=none', 'ClearAllForwardings=yes', 'PermitLocalCommand=no',
               'ProxyCommand=none', 'ProxyJump=none', 'ControlMaster=no', 'ControlPath=none',
               'PasswordAuthentication=no', 'KbdInteractiveAuthentication=no', 'BatchMode=yes',
               'ForwardAgent=no', 'ForwardX11=no', 'ConnectTimeout=10',
               'ServerAliveInterval=5', 'ServerAliveCountMax=1', 'IdentityFile=' + identity]
    argv = [SSH_BINARY, '-F', '/dev/null', '-T']
    for option in options:
        argv.extend(['-o', option])
    return argv + ['-l', user, '--', host, REMOTE_COMMAND]


def _git(repo, args, deadline, maximum=CONTROL_BYTES):
    """Small immutable metadata calls, never a shell or an arbitrary blob capture."""
    check_time(deadline)
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        child = subprocess.Popen(['/usr/bin/git', '-C', str(repo), *args], stdin=subprocess.DEVNULL,
                                 stdout=output, stderr=errors, env=ENVIRONMENT, start_new_session=True)
        try:
            child.wait(timeout=max(0, min(5, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=CLEANUP_SECONDS)
            raise TimeoutError('git metadata timeout') from None
        if child.returncode or output.tell() > maximum or errors.tell() > CONTROL_BYTES:
            raise ValueError('git metadata rejected')
        output.seek(0)
        return output.read(maximum + 1).decode('ascii').strip()


def source_claims(repo, spec, manifest, deadline):
    commit = spec['code_commit']
    tree = _git(repo, ['rev-parse', '--verify', commit + '^{tree}'], deadline)
    blobs = {}
    for name, record in sorted(manifest['files'].items()):
        if name in (REWARD_PATH, 'run-spec.json'):
            continue
        entry = _git(repo, ['ls-tree', commit, '--', name], deadline)
        fields = entry.split()
        if len(fields) != 4 or fields[0] != '100644' or fields[1] != 'blob' or fields[3] != name:
            raise ValueError('source subset is not a regular tracked blob')
        blob = fields[2]
        if _git(repo, ['cat-file', '-s', blob], deadline) != str(record['size']):
            raise ValueError('source blob size mismatch')
        # Hash the local verified bytes with Git's object preamble, avoiding blob output.
        blobs[name] = blob
    return {'commit': commit, 'tree': tree, 'blobs': blobs}


def _semantic_payloads(root, manifest, claims, deadline):
    values = {}
    for name in manifest['files']:
        data = files.read_bytes(root, name, 16 * 1024**2, deadline)
        if name in claims['blobs']:
            blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
            if blob != claims['blobs'][name]:
                raise ValueError('source subset differs from committed blobs')
        if name in (PROTOCOL_PATH, 'environments/phase3-cpu/uv.lock',
                    'docs/phase4/model-init-manifest.json', 'docs/phase4/synthetic-data-manifest.json',
                    REWARD_PATH, 'run-spec.json'):
            values[name] = data
    return values


def _protocol_semantics(values, spec):
    protocol = tomllib.loads(values[PROTOCOL_PATH].decode('utf-8'))
    model = strict_json(values['docs/phase4/model-init-manifest.json'])
    data = strict_json(values['docs/phase4/synthetic-data-manifest.json'])
    actual = {'model_sha256': protocol['model']['revision_sha256'],
              'data_sha256': protocol['data']['manifest_sha256'],
              'runtime_lock_sha256': protocol['runtime']['lock_sha256'],
              'backend': protocol['runtime']['backend'], 'network': protocol['runtime']['network'],
              'policy_tools': protocol['runtime']['policy_tools'], 'seed': protocol['model']['seed'],
              'sampling_seed': protocol['model']['sampling_seed'],
              'model_schema': model['schema_version'], 'data_schema': data['schema_version']}
    expected = {key: spec[key] for key in ('model_sha256', 'data_sha256', 'runtime_lock_sha256',
                                          'backend', 'network', 'policy_tools', 'seed', 'sampling_seed')}
    expected.update(model_schema=1, data_schema=1)
    if canonical_json(actual) != canonical_json(expected):
        raise ValueError('protocol semantic mismatch')
    for split, digest in spec['splits'].items():
        if data['splits'][split]['sha256'] != digest or protocol['data'][split + '_sha256'] != digest:
            raise ValueError('split pin mismatch')
    reward = data['splits']['reward']
    actual_reward = {'path': reward['path'], 'size_bytes': reward['size_bytes'], 'sha256': reward['sha256']}
    expected_reward = {'path': REWARD_PATH, 'size_bytes': len(values[REWARD_PATH]), 'sha256': sha(values[REWARD_PATH])}
    if canonical_json(actual_reward) != canonical_json(expected_reward):
        raise ValueError('reward payload mismatch')


def _semantic_inputs(bundle, spec, manifest, claims, deadline):
    root = files.open_root(str(Path(bundle).absolute()))
    try:
        values = _semantic_payloads(root, manifest, claims, deadline)
        pins = {PROTOCOL_PATH: 'protocol_sha256', 'environments/phase3-cpu/uv.lock': 'runtime_lock_sha256',
                'docs/phase4/model-init-manifest.json': 'model_sha256',
                'docs/phase4/synthetic-data-manifest.json': 'data_sha256'}
        if (any(sha(values[path]) != spec[key] for path, key in pins.items()) or
                values['run-spec.json'] != canonical_json(spec)):
            raise ValueError('semantic input hash mismatch')
        _protocol_semantics(values, spec)
        check_time(deadline)
    except (KeyError, TypeError, IndexError, AttributeError):
        raise ValueError('malformed protocol or manifest structure') from None
    finally:
        os.close(root)


def prepare_stage(bundle, repo, owner, receiver_sha256, *, deadline=None):
    """Reviewable request; claims cover only the selected committed source subset."""
    deadline = time.monotonic() + TRANSFER_SECONDS if deadline is None else deadline
    root = files.open_root(str(Path(bundle).absolute()))
    try:
        manifest_data = files.read_bytes(root, 'bundle-manifest.json', CONTROL_BYTES, deadline)
        manifest = validate_bundle_manifest(strict_json(manifest_data))
        if canonical_json(manifest) != manifest_data:
            raise ValueError('noncanonical bundle manifest')
        files.exact_tree(root, set(manifest['files']) | {'bundle-manifest.json'}, deadline)
        for name, record in manifest['files'].items():
            files.stream_file(root, name, record, deadline, lambda data: None)
        spec = strict_json(files.read_bytes(root, 'run-spec.json', CONTROL_BYTES, deadline))
        cpu_spec(spec)
    finally:
        os.close(root)
    claims = source_claims(repo, spec, manifest, deadline)
    request = stage_contract({'schema_version': 1, 'operation': 'stage', 'owner': owner,
                              'run_id': spec['run_id'], 'receiver_sha256': receiver_sha256,
                              'bundle_sha256': sha(canonical_json(manifest)),
                              'spec_sha256': sha(canonical_json(spec)), 'manifest': manifest,
                              'spec': spec, 'git_claims': claims})
    _semantic_inputs(bundle, spec, manifest, claims, deadline)
    check_time(deadline)
    return request


def _reap(child, deadline):
    while True:
        exited = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
        if exited is not None:
            # Keep the zombie/PID reserved until its owned group is signalled;
            # signalling after wait4 could target a newly reused process ID.
            _kill_group(child)
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            return usage.ru_utime + usage.ru_stime
        check_time(deadline)
        time.sleep(0.005)


class _PipePump:
    """Own bounded stream state separately from process lifecycle accounting."""
    def __init__(self, child, chunks, maximum, deadline, output):
        self.child, self.maximum, self.deadline, self.output = child, maximum, deadline, output
        self.selector = selectors.DefaultSelector()
        self.stderr_hash = hashlib.sha256()
        self.stderr_count = self.stdout_count = 0
        self.pending, self.iterator, self.ended = memoryview(b''), iter(chunks), False
        self.prefix = bytearray()
        self.control_checked = False

    def close_pipe(self, pipe):
        self.selector.unregister(pipe)
        pipe.close()

    def write(self, pipe):
        if not self.pending and not self.ended:
            try:
                self.pending = memoryview(next(self.iterator))
            except StopIteration:
                self.ended = True
        if self.ended and not self.pending:
            self.close_pipe(pipe)
        elif self.pending:
            self.pending = self.pending[os.write(pipe.fileno(), self.pending[:65536]):]

    def validate_prefix(self, chunk):
        if self.control_checked:
            return
        self.prefix.extend(chunk[:4 + CONTROL_BYTES - len(self.prefix)])
        if len(self.prefix) < 4:
            return
        size = struct.unpack('!I', self.prefix[:4])[0]
        if not 1 <= size <= CONTROL_BYTES:
            raise ValueError('invalid response control size')
        if len(self.prefix) >= 4 + size:
            Reader(io.BytesIO(self.prefix[:4 + size]), 4 + CONTROL_BYTES, self.deadline).control()
            self.control_checked = True
            self.prefix.clear()

    def read(self, pipe):
        chunk = os.read(pipe.fileno(), 65536)
        if not chunk:
            self.close_pipe(pipe)
        elif pipe is self.child.stderr:
            self.stderr_count += len(chunk)
            self.stderr_hash.update(chunk)
            if self.stderr_count > STDERR_BYTES:
                raise ValueError('stderr byte budget exceeded')
        else:
            self.stdout_count += len(chunk)
            if self.stdout_count > self.maximum:
                raise ValueError('stdout byte budget exceeded')
            self.validate_prefix(chunk)
            self.output.write(chunk)

    def run(self):
        for pipe, event in ((self.child.stdin, selectors.EVENT_WRITE),
                            (self.child.stdout, selectors.EVENT_READ), (self.child.stderr, selectors.EVENT_READ)):
            os.set_blocking(pipe.fileno(), False)
            self.selector.register(pipe, event)
        while self.selector.get_map():
            check_time(self.deadline)
            for key, event in self.selector.select(min(0.05, max(0, self.deadline - time.monotonic()))):
                if event == selectors.EVENT_WRITE:
                    self.write(key.fileobj)
                else:
                    self.read(key.fileobj)


def _exchange(argv, chunks, maximum, deadline):
    """Duplex nonblocking pipe pump; no EOF dependency during cleanup."""
    started = time.monotonic()
    check_time(deadline)
    child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=ENVIRONMENT, start_new_session=True, close_fds=True)
    output = tempfile.TemporaryFile()
    pump = _PipePump(child, chunks, maximum, deadline, output)
    failure = None
    cpu = None
    reaped = False
    try:
        pump.run()
        cpu = _reap(child, deadline)
        reaped = True
        if child.returncode:
            raise ValueError('SSH child failed')
    except BaseException as error:
        failure = error
    finally:
        pump.selector.close()
        if child.returncode is None:
            _kill_group(child)
        for pipe in (child.stdin, child.stdout, child.stderr):
            pipe.close()
        if not reaped:
            try:
                cpu = _reap(child, time.monotonic() + CLEANUP_SECONDS)
                reaped = True
            except (TimeoutError, ChildProcessError):
                pass
    receipt = {'stdout_bytes': pump.stdout_count, 'stderr_bytes': pump.stderr_count,
               'stderr_sha256': pump.stderr_hash.hexdigest(), 'local_child_cpu_seconds': cpu,
               'local_client_wall_seconds': time.monotonic() - started, 'local_client_exit_code': child.returncode,
               'remote_receiver_exit': 'unverified',
               'local_child_reaped': reaped, 'owned_process_group_kill_attempted': True,
               'escaped_descendant_cleanup': 'unverified', 'remote_cpu_seconds': None,
               'service_cpu_seconds': None, 'billing_usd': None}
    if failure is not None or not reaped:
        output.close()
        error = TimeoutError('bounded transfer failed') if isinstance(failure, TimeoutError) else ValueError('bounded transfer failed')
        error.receipt = receipt
        raise error from None
    output.seek(0)
    return output, receipt


def _endpoint(host, user, identity_file, known_hosts, receiver_sha256):
    require_hash(receiver_sha256)
    argv = ssh_argv(host, user, identity_file, known_hosts)
    if not CONNECTIONS_ENABLED:
        raise PermissionError('production transport awaits endpoint and installation review')
    return argv


def _read_stage_receipt(response, request, deadline):
    with response:
        reader = Reader(response, 4 + CONTROL_BYTES, deadline)
        receipt = reader.control()
        reader.eof()
    expected = {'schema_version': 1, 'status': 'staged_integrity_only',
                **{key: request[key] for key in ('owner', 'run_id', 'receiver_sha256',
                   'bundle_sha256', 'spec_sha256', 'git_claims')}, 'execution_authorized': False}
    if canonical_json(receipt) != canonical_json(expected):
        raise ValueError('stage receipt mismatch')
    return receipt


def stage(bundle, request, *, repo, host, user, identity_file, known_hosts):
    deadline = time.monotonic() + TRANSFER_SECONDS
    stage_contract(request)
    argv = _endpoint(host, user, identity_file, known_hosts, request['receiver_sha256'])
    prepared = prepare_stage(bundle, repo, request['owner'], request['receiver_sha256'], deadline=deadline)
    if canonical_json(request) != canonical_json(prepared):
        raise ValueError('stage request differs from verified controller inputs')
    root = files.open_root(str(Path(bundle).absolute()))
    # A bounded temporary request stream lets descriptor stability checks finish
    # before launching SSH; the subprocess pump never buffers the whole bundle.
    try:
        with tempfile.TemporaryFile() as wire:
            wire.write(frame(request))
            for name, record in sorted(request['manifest']['files'].items()):
                files.stream_file(root, name, record, deadline, wire.write)
            wire.seek(0)
            accounting = {}
            try:
                response, accounting = _exchange(argv, iter(lambda: wire.read(65536), b''),
                                                 4 + CONTROL_BYTES, deadline - FINAL_VERIFY_RESERVE)
                receipt = _read_stage_receipt(response, request, deadline)
            except BaseException as error:
                error.receipt = {**getattr(error, 'receipt', accounting),
                                 'remote_stage_status': 'unverified_possibly_consumed',
                                 'transfer_verified': False, 'retry_authorized': False,
                                 'public_endpoint': {'host': host, 'user': user}}
                raise
            accounting['public_endpoint'] = {'host': host, 'user': user}
            return {'receipt': receipt, 'receipt_sha256': sha(canonical_json(receipt)), 'accounting': accounting}
    finally:
        os.close(root)


def collect(request, destination, *, host, user, identity_file, known_hosts):
    deadline = time.monotonic() + TRANSFER_SECONDS
    collect_contract(request)
    argv = _endpoint(host, user, identity_file, known_hosts, request['receiver_sha256'])
    destination = Path(destination).absolute()
    parent = files.open_root(str(destination.parent))
    partial_name = destination.name + '.partial'
    files.relative_parts(destination.name)
    try:
        check_time(deadline)
        if destination.name in os.listdir(parent):
            raise FileExistsError('collection destination exists')
        os.mkdir(partial_name, 0o700, dir_fd=parent)
        with files.directory(parent, [partial_name]) as partial:
            try:
                response, accounting = _exchange(argv, [frame(request)], COLLECT_WIRE_BYTES,
                                                 deadline - FINAL_VERIFY_RESERVE)
                accounting['public_endpoint'] = {'host': host, 'user': user}
                with response:
                    reader = Reader(response, COLLECT_WIRE_BYTES, deadline)
                    value = artifact_response(reader.control(), request)
                    for name, record in sorted(value['manifest']['files'].items()):
                        files.receive_file(partial, name, record, reader, deadline, 'size_bytes')
                    reader.eof()
                files.save_bytes(partial, 'artifact-manifest.json', canonical_json(value['manifest']), deadline)
                check_time(deadline)
                files.verify_artifact_tree(partial, value['manifest'], deadline)
                check_time(deadline)
                # This check/rename assumes no concurrent writer with our UID
                # in the private parent. It is not a RENAME_NOREPLACE syscall.
                if destination.name in os.listdir(parent):
                    raise FileExistsError('collection destination exists')
                os.rename(partial_name, destination.name, src_dir_fd=parent, dst_dir_fd=parent)
                os.fsync(parent)
                return {'status': 'integrity_verified_only', 'accounting': accounting}
            except BaseException as error:
                failure = {'status': 'incomplete', 'error_class': type(error).__name__,
                           'accounting': getattr(error, 'receipt', None)}
                files.save_bytes(partial, 'collection-error.json', canonical_json(failure),
                                 time.monotonic() + 1)
                raise
    finally:
        os.close(parent)
