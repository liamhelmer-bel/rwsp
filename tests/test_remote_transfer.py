"""Synthetic descriptor, framing and receiver fixtures; no experiment data access."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import remote_files as files, remote_receiver as receiver, remote_transport as transport
from rwsp import remote_wire as wire
from rwsp.remote import validate_bundle_manifest, validate_artifact_manifest, execute_remote
from rwsp.run_spec import template_spec
from rwsp.targets import canonical_json


class TransferFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.server = self.root / 'server'
        self.server.mkdir(mode=0o700)
        self.bundle = self.root / 'bundle'
        self.bundle.mkdir(mode=0o700)
        self.repo = self.root / 'repo'
        self.repo.mkdir(mode=0o700)
        reward = b'{"fixture":true}\n'
        self.spec = template_spec('a' * 40, 'a' * 64)
        self.spec['run_id'] = 'fixture-run'
        self.spec['splits'] = {name: wire.sha(reward if name == 'reward' else name.encode())
                               for name in ('reward', 'held_out', 'final')}
        model = b'{"schema_version":1,"fixture":true}'
        data = canonical_json({'schema_version': 1, 'splits': {
            name: {'path': wire.REWARD_PATH if name == 'reward' else 'unused-' + name,
                   'sha256': digest, 'size_bytes': len(reward)}
            for name, digest in self.spec['splits'].items()}})
        self.spec.update(model_sha256=wire.sha(model), data_sha256=wire.sha(data),
                         runtime_lock_sha256=wire.sha(b'fixture-lock'))
        protocol = ('[model]\nrevision_sha256="' + self.spec['model_sha256'] + '"\nseed=0\nsampling_seed=11\n'
                    '[runtime]\nlock_sha256="' + self.spec['runtime_lock_sha256'] +
                    '"\nbackend="cpu"\nnetwork=false\npolicy_tools=false\n[data]\nmanifest_sha256="' +
                    self.spec['data_sha256'] + '"\n' + ''.join(
                        name + '_sha256="' + digest + '"\n' for name, digest in self.spec['splits'].items())).encode()
        self.spec['protocol_sha256'] = wire.sha(protocol)
        self.payloads = {'rwsp/__init__.py': b'# synthetic fixture\n', 'pyproject.toml': b'# fixture\n',
                         wire.PROTOCOL_PATH: protocol, 'environments/phase3-cpu/uv.lock': b'fixture-lock',
                         'docs/phase4/model-init-manifest.json': model,
                         'docs/phase4/synthetic-data-manifest.json': data, wire.REWARD_PATH: reward}
        for name, value in self.payloads.items():
            if name != wire.REWARD_PATH:
                path = self.repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
        self.spec['code_commit'] = self.git('rev-parse', 'HEAD').strip()
        self.payloads['run-spec.json'] = canonical_json(self.spec)
        self.manifest = {'schema_version': 1, 'files': {
            name: {'size': len(value), 'sha256': wire.sha(value)} for name, value in self.payloads.items()},
            'total_bytes': sum(map(len, self.payloads.values()))}
        fd = files.open_root(str(self.bundle))
        try:
            for name, value in self.payloads.items():
                files.save_bytes(fd, name, value, self.deadline())
            files.save_bytes(fd, 'bundle-manifest.json', canonical_json(self.manifest), self.deadline())
        finally:
            os.close(fd)
        self.addCleanup(patch.stopall)
        patch.object(wire, 'CPU_PINS', {key: self.spec[key] for key in wire.CPU_PINS}).start()
        patch.object(receiver, 'RECEIVER_ROOT', str(self.server)).start()
        self.identity = receiver.installed_identity()
        self.request = transport.prepare_stage(self.bundle, self.repo, 'fixture-owner', self.identity)

    def git(self, *args):
        return subprocess.check_output(['/usr/bin/git', '-C', str(self.repo), *args], stderr=subprocess.DEVNULL).decode()

    def deadline(self):
        return time.monotonic() + 5

    def staged(self, request=None, body=None):
        request = self.request if request is None else request
        body = b''.join(self.payloads[name] for name in sorted(self.payloads)) if body is None else body
        output = io.BytesIO()
        receiver.serve(io.BytesIO(wire.frame(request) + body), output)
        reader = wire.Reader(io.BytesIO(output.getvalue()), wire.CONTROL_BYTES + 4, self.deadline())
        return reader.control()

    def output_fixture(self, payload=b'{"fixture":true}'):
        receipt = self.staged()
        stage = self.server / 'fixture-owner/fixture-run'
        (stage / 'output').mkdir(mode=0o700)
        manifest = {'schema_version': 1, 'files': {
            'ledger.json': {'size_bytes': len(payload), 'sha256': wire.sha(payload)}}}
        fd = files.open_root(str(stage / 'output'))
        try:
            files.save_bytes(fd, 'ledger.json', payload, self.deadline())
            files.save_bytes(fd, 'artifact-manifest.json', canonical_json(manifest), self.deadline())
        finally:
            os.close(fd)
        request = wire.collect_contract({'schema_version': 1, 'operation': 'collect',
            'owner': 'fixture-owner', 'run_id': 'fixture-run', 'receiver_sha256': self.identity,
            'stage_receipt_sha256': wire.sha(canonical_json(receipt)),
            'artifact_manifest_sha256': wire.sha(canonical_json(manifest))})
        return request, manifest, stage / 'output'

    def rewrite_preserving_mtime(self, path):
        before = path.stat()
        path.chmod(0o600)
        path.write_bytes(b'X' * before.st_size)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        path.chmod(0o444)


class WireTests(unittest.TestCase):
    def reader(self, data, maximum=wire.STAGE_WIRE_BYTES):
        return wire.Reader(io.BytesIO(data), maximum, time.monotonic() + 1)

    def test_canonical_exact_frame_roundtrip(self):
        reader = self.reader(wire.frame({'b': 2, 'a': 1}))
        self.assertEqual(reader.control(), {'a': 1, 'b': 2})
        reader.eof()

    def test_noncanonical_duplicate_nonfinite_invalid_lengths(self):
        for payload in (b'{ "a":1}', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff', b''):
            with self.subTest(payload=payload), self.assertRaises((ValueError, UnicodeDecodeError)):
                self.reader(struct.pack('!I', len(payload)) + payload).control()
        for size in (0, 65537, 2**32 - 1):
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.reader(struct.pack('!I', size)).control()

    def test_control_and_wire_exact_boundaries(self):
        value = 'a' * (wire.CONTROL_BYTES - 2)
        self.assertEqual(len(wire.control_bytes(value)), wire.CONTROL_BYTES)
        with self.assertRaises(ValueError):
            wire.control_bytes(value + 'a')
        with self.assertRaises(ValueError):
            self.reader(b'ab', 1).read(2)

    def test_eof_trailing_missing_and_absolute_deadline(self):
        for operation in (lambda: self.reader(b'a').read(2), lambda: self.reader(b'a').eof(),
                          lambda: wire.Reader(io.BytesIO(b'a'), 1, time.monotonic() - 1).read(1)):
            with self.assertRaises((ValueError, TimeoutError)):
                operation()

    def test_pure_manifest_path_count_size_and_boolean_rejection(self):
        base = {'schema_version': 1, 'files': {'rwsp/a.py': {'size': 0, 'sha256': wire.sha(b'')}}, 'total_bytes': 0}
        validate_bundle_manifest(base)
        for field, value in (('total_bytes', True), ('total_bytes', 1)):
            invalid = deepcopy(base)
            invalid[field] = value
            with self.assertRaises(ValueError):
                validate_bundle_manifest(invalid)
        for name in ('../a.py', 'rwsp/../a.py', '/a.py', 'data/phase4/synthetic-v1/final.jsonl'):
            invalid = deepcopy(base)
            invalid['files'] = {name: base['files']['rwsp/a.py']}
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_bundle_manifest(invalid)
        for size in (True, -1, 16 * 1024**2 + 1):
            invalid = deepcopy(base)
            invalid['files']['rwsp/a.py']['size'] = size
            invalid['total_bytes'] = size
            with self.assertRaises(ValueError):
                validate_bundle_manifest(invalid)
        invalid = deepcopy(base)
        invalid['files'] = {'rwsp/a' + str(i) + '.py': base['files']['rwsp/a.py'] for i in range(257)}
        with self.assertRaises(ValueError):
            validate_bundle_manifest(invalid)

    def test_artifact_budget_includes_manifest(self):
        manifest = {'schema_version': 1, 'files': {'x.json': {'size_bytes': 16 * 1024**2, 'sha256': 'a' * 64}}}
        with self.assertRaises(ValueError):
            validate_artifact_manifest(manifest)

    def test_manifest_exact_64k_and_one_byte_overflow(self):
        record = {'size': 0, 'sha256': wire.sha(b'')}
        manifest = {'schema_version': 1, 'files': {
            'rwsp/a' + str(i) + 'x' * 100 + '.py': record for i in range(256)}, 'total_bytes': 0}
        remaining = wire.CONTROL_BYTES - len(canonical_json(manifest))
        for name in list(manifest['files']):
            extra = min(remaining, 200 - len(name))
            manifest['files'][name[:-3] + 'x' * extra + '.py'] = manifest['files'].pop(name)
            remaining -= extra
        self.assertEqual(remaining, 0)
        self.assertEqual(len(canonical_json(manifest)), wire.CONTROL_BYTES)
        validate_bundle_manifest(manifest)
        name = min(manifest['files'], key=len)
        manifest['files'][name[:-3] + 'x.py'] = manifest['files'].pop(name)
        self.assertEqual(len(canonical_json(manifest)), wire.CONTROL_BYTES + 1)
        with self.assertRaises(ValueError):
            validate_bundle_manifest(manifest)


class ReceiverTests(TransferFixture):
    def test_end_to_end_fixed_argv_fake_executable_stage_and_collect(self):
        fake = self.root / 'fake-ssh'
        package = str(Path(receiver.__file__).resolve().parent.parent)
        fake.write_text('#!' + sys.executable + '\nimport sys\nsys.path.insert(0,' + repr(package) + ')\n'
                        'from rwsp import remote_receiver as r, remote_wire as w\n'
                        'r.RECEIVER_ROOT=' + repr(str(self.server)) + '\n'
                        'w.CPU_PINS=' + repr(wire.CPU_PINS) + '\n'
                        'r.serve(sys.stdin.buffer,sys.stdout.buffer)\n')
        fake.chmod(0o700)
        key, hosts = self.root / 'key', self.root / 'known-hosts'
        for path in (key, hosts):
            path.write_bytes(b'synthetic-local-pin')
            path.chmod(0o600)
        endpoint = {'host': 'fixture.invalid', 'user': 'fixture', 'identity_file': key, 'known_hosts': hosts}
        with patch.object(transport, 'SSH_BINARY', str(fake)), patch.object(transport, 'CONNECTIONS_ENABLED', True):
            staged = transport.stage(self.bundle, self.request, repo=self.repo, **endpoint)
            self.assertEqual(staged['receipt']['status'], 'staged_integrity_only')
            self.assertTrue(staged['accounting']['local_child_reaped'])
            output = self.server / 'fixture-owner/fixture-run/output'
            output.mkdir(mode=0o700)
            payload = b'{"roundtrip":"synthetic"}'
            manifest = {'schema_version': 1, 'files': {
                'ledger.json': {'size_bytes': len(payload), 'sha256': wire.sha(payload)}}}
            fd = files.open_root(str(output))
            try:
                files.save_bytes(fd, 'ledger.json', payload, self.deadline())
                files.save_bytes(fd, 'artifact-manifest.json', canonical_json(manifest), self.deadline())
            finally:
                os.close(fd)
            request = {'schema_version': 1, 'operation': 'collect', 'owner': 'fixture-owner',
                       'run_id': 'fixture-run', 'receiver_sha256': self.identity,
                       'stage_receipt_sha256': staged['receipt_sha256'],
                       'artifact_manifest_sha256': wire.sha(canonical_json(manifest))}
            result = transport.collect(request, self.root / 'roundtrip', **endpoint)
            self.assertEqual(result['status'], 'integrity_verified_only')
            self.assertEqual((self.root / 'roundtrip/ledger.json').read_bytes(), payload)
        self.assertFalse(transport.CONNECTIONS_ENABLED)

    def test_concurrent_claims_have_exactly_one_winner(self):
        root = files.open_root(str(self.server))
        body = b''.join(self.payloads[name] for name in sorted(self.payloads))
        def attempt():
            try:
                return receiver._stage(self.request, wire.Reader(io.BytesIO(body), wire.STAGE_WIRE_BYTES,
                                       self.deadline()), root, self.deadline())['status']
            except FileExistsError:
                return 'consumed'
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(list(pool.map(lambda _: attempt(), range(2))),
                                      ['staged_integrity_only', 'consumed'])
        finally:
            os.close(root)

    def test_nonprivate_root_rejected(self):
        self.server.chmod(0o755)
        with self.assertRaises(ValueError):
            self.staged()

    def test_full_installed_dependency_chain_changes_identity_and_rejects_links(self):
        installed = self.root / 'installed'
        installed.mkdir(mode=0o700)
        for name in receiver.INSTALLED_DISTRIBUTION_FILES:
            (installed / name).write_bytes(b'# fixture ' + name.encode())
        with patch.object(receiver, '__file__', str(installed / 'remote_receiver.py')):
            first = receiver.installed_identity()
            (installed / 'replay_patch.py').write_bytes(b'# changed dependency')
            self.assertNotEqual(first, receiver.installed_identity())
            (installed / 'targets.py').unlink()
            (installed / 'targets.py').symlink_to(installed / 'remote.py')
            with self.assertRaises(OSError):
                receiver.installed_identity()


class ReceiverContractTests(TransferFixture):
    def test_distribution_names_receiver_and_controller_closures_separately(self):
        self.assertNotIn('remote_transport.py', receiver.RECEIVER_IMPORT_FILES)
        self.assertNotIn('operational.py', receiver.RECEIVER_IMPORT_FILES)
        self.assertIn('remote_transport.py', receiver.CONTROLLER_IMPORT_FILES)
        self.assertIn('operational.py', receiver.CONTROLLER_IMPORT_FILES)
        self.assertEqual(set(receiver.INSTALLED_DISTRIBUTION_FILES),
                         set(receiver.RECEIVER_IMPORT_FILES) | set(receiver.CONTROLLER_IMPORT_FILES))

    def test_whole_control_rejects_manifest_that_fits_individual_limit(self):
        request = deepcopy(self.request)
        record = {'size': 0, 'sha256': wire.sha(b'')}
        for i in range(240):
            name = 'rwsp/extra' + str(i) + 'x' * 145 + '.py'
            request['manifest']['files'][name] = record
            request['git_claims']['blobs'][name] = 'a' * 40
        validate_bundle_manifest(request['manifest'])
        request['bundle_sha256'] = wire.sha(canonical_json(request['manifest']))
        with self.assertRaises(ValueError):
            wire.stage_contract(request)

    def test_controller_deadlines_cover_source_checks_before_any_spawn(self):
        with patch.object(transport.subprocess, 'Popen') as spawn, self.assertRaises(TimeoutError):
            transport.prepare_stage(self.bundle, self.repo, 'fixture-owner', self.identity,
                                    deadline=time.monotonic() - 1)
        spawn.assert_not_called()

    def test_git_metadata_child_shares_deadline_and_is_reaped(self):
        real_popen = subprocess.Popen
        children = []
        def slow_metadata(*args, **kwargs):
            child = real_popen([sys.executable, '-c', 'import time; time.sleep(10)'], **kwargs)
            children.append(child)
            return child
        started = time.monotonic()
        with patch.object(transport.subprocess, 'Popen', side_effect=slow_metadata), self.assertRaises(TimeoutError):
            transport._git(self.repo, ['rev-parse', 'HEAD'], started + 0.1)
        self.assertLess(time.monotonic() - started, 1)
        self.assertIsNotNone(children[0].returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(children[0].pid, os.WNOHANG)

    def test_incremental_hashing_obeys_same_absolute_deadline(self):
        payload = b'x' * 131072
        fd = files.open_root(str(self.bundle))
        try:
            files.save_bytes(fd, 'rwsp/large.py', payload, self.deadline())
            deadline = time.monotonic() + 0.03
            with self.assertRaises(TimeoutError):
                files.stream_file(fd, 'rwsp/large.py', {'size': len(payload), 'sha256': wire.sha(payload)},
                                  deadline, lambda chunk: time.sleep(0.04))
        finally:
            os.close(fd)

    def test_remote_success_then_malformed_receipt_reports_consumed_uncertainty(self):
        self.staged()
        with patch.object(transport, '_endpoint', return_value=['fixture']), patch.object(
                transport, '_exchange', return_value=(io.BytesIO(wire.frame({'malformed': True})),
                {'local_child_reaped': True})), self.assertRaises(ValueError) as raised:
            transport.stage(self.bundle, self.request, repo=self.repo, host='fixture.invalid', user='fixture',
                            identity_file='unused', known_hosts='unused')
        self.assertEqual(raised.exception.receipt['remote_stage_status'], 'unverified_possibly_consumed')
        self.assertFalse(raised.exception.receipt['retry_authorized'])
        with self.assertRaises(FileExistsError):
            self.staged()


class TransportReviewTests(TransferFixture):
    def test_all_stage_exchange_failures_report_consumed_uncertainty(self):
        self.staged()
        for kind in (TimeoutError, ValueError, OSError):
            error = kind('synthetic classified failure')
            error.receipt = {'local_child_reaped': kind is not OSError, 'stderr_bytes': 7}
            with self.subTest(kind=kind), patch.object(transport, '_endpoint', return_value=['fixture']), patch.object(
                    transport, '_exchange', side_effect=error), self.assertRaises(kind) as raised:
                transport.stage(self.bundle, self.request, repo=self.repo, host='fixture.invalid', user='fixture',
                                identity_file='unused', known_hosts='unused')
            receipt = raised.exception.receipt
            self.assertEqual(receipt['remote_stage_status'], 'unverified_possibly_consumed')
            self.assertFalse(receipt['transfer_verified'])
            self.assertFalse(receipt['retry_authorized'])
            self.assertEqual(receipt['stderr_bytes'], 7)
        with self.assertRaises(FileExistsError):
            self.staged()

    def test_stage_receipt_rejects_boolean_and_numeric_schema_equivalence(self):
        receipt = self.staged()
        for key, value in (('schema_version', True), ('schema_version', 1.0), ('execution_authorized', 0)):
            altered = dict(receipt, **{key: value})
            self.assertEqual(altered, receipt)  # Python equality would miss the change.
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                transport._read_stage_receipt(io.BytesIO(wire.frame(altered)), self.request, self.deadline())

    def test_prepared_request_compares_canonical_bytes_before_spawn(self):
        altered = dict(self.request, schema_version=1.0)
        self.assertEqual(altered, self.request)
        with patch.object(transport, '_endpoint', return_value=['fixture']), patch.object(
                transport, 'prepare_stage', return_value=altered), patch.object(
                transport, '_exchange') as exchange, self.assertRaises(ValueError):
            transport.stage(self.bundle, self.request, repo=self.repo, host='fixture.invalid', user='fixture',
                            identity_file='unused', known_hosts='unused')
        exchange.assert_not_called()

    def test_malformed_protocol_shapes_have_classified_value_errors(self):
        for protocol in (b'[runtime]\nbackend="cpu"\n', b'model="wrong type"\n', b'model=[]\n'):
            values = dict(self.payloads)
            values[wire.PROTOCOL_PATH] = protocol
            spec = dict(self.spec, protocol_sha256=wire.sha(protocol))
            values['run-spec.json'] = canonical_json(spec)
            with self.subTest(protocol=protocol), patch.object(transport, '_semantic_payloads', return_value=values):
                with self.assertRaisesRegex(ValueError, '^malformed protocol or manifest structure$'):
                    transport._semantic_inputs(self.bundle, spec, self.manifest, self.request['git_claims'], self.deadline())

    def test_collect_deadline_starts_before_endpoint_and_parent_preparation(self):
        request, _, _ = self.output_fixture()
        def slow_endpoint(*args):
            time.sleep(0.04)
            return ['fixture']
        with patch.object(transport, 'TRANSFER_SECONDS', 0.02), patch.object(
                transport, '_endpoint', side_effect=slow_endpoint), patch.object(
                transport, '_exchange') as exchange, self.assertRaises(TimeoutError):
            transport.collect(request, self.root / 'expired', host='unused', user='fixture',
                              identity_file='unused', known_hosts='unused')
        exchange.assert_not_called()
        self.assertFalse((self.root / 'expired.partial').exists())

    def test_collect_final_verification_expiry_keeps_partial_unpublished(self):
        request, manifest, _ = self.output_fixture()
        response = wire.frame({'schema_version': 1, 'operation': 'collected', 'manifest': manifest,
                               'stage_receipt_sha256': request['stage_receipt_sha256']}) + b'{"fixture":true}'
        original = files.stream_file
        verified = []
        def slow_verify(root, name, record, deadline, emit, *args):
            verified.append(name)
            def delayed(chunk):
                emit(chunk)
                time.sleep(0.15)
            return original(root, name, record, deadline, delayed, *args)
        with patch.object(transport, 'TRANSFER_SECONDS', 0.1), patch.object(
                transport, '_endpoint', return_value=['fixture']), patch.object(
                transport, '_exchange', return_value=(io.BytesIO(response), {})), patch.object(
                files, 'stream_file', side_effect=slow_verify), self.assertRaises(TimeoutError):
            transport.collect(request, self.root / 'expired-final', host='unused', user='fixture',
                              identity_file='unused', known_hosts='unused')
        self.assertTrue(verified)
        self.assertFalse((self.root / 'expired-final').exists())
        failure = self.root / 'expired-final.partial/collection-error.json'
        self.assertIn(b'"error_class":"TimeoutError"', failure.read_bytes())

    def test_final_descriptor_verification_detects_mutation(self):
        _, manifest, output = self.output_fixture()
        root = files.open_root(str(output))
        original = files.stream_file
        def mutate_verify(fd, name, record, deadline, emit, *args):
            def changed(chunk):
                emit(chunk)
                self.rewrite_preserving_mtime(output / name)
            return original(fd, name, record, deadline, changed, *args)
        try:
            with patch.object(files, 'stream_file', side_effect=mutate_verify), self.assertRaises(ValueError):
                files.verify_artifact_tree(root, manifest, self.deadline())
        finally:
            os.close(root)


class ReceiverFilesystemTests(TransferFixture):
    def test_stage_receipt_and_readonly_private_tree(self):
        receipt = self.staged()
        self.assertEqual(receipt['status'], 'staged_integrity_only')
        self.assertFalse(receipt['execution_authorized'])
        stage = self.server / 'fixture-owner/fixture-run'
        self.assertEqual((stage.stat().st_mode & 0o777), 0o700)
        for name, value in self.payloads.items():
            self.assertEqual((stage / name).read_bytes(), value)
            self.assertEqual((stage / name).stat().st_mode & 0o777, 0o444)

    def test_consumed_stage_cannot_resume(self):
        self.staged()
        with self.assertRaises(FileExistsError):
            self.staged()

    def test_failed_stage_is_consumed_and_has_no_success_receipt(self):
        with self.assertRaises(ValueError):
            self.staged(body=b'corrupt')
        stage = self.server / 'fixture-owner/fixture-run'
        self.assertTrue(stage.is_dir())
        self.assertTrue((stage / 'incomplete.json').is_file())
        self.assertFalse((stage / 'stage-receipt.json').exists())
        with self.assertRaises(FileExistsError):
            self.staged()

    def test_trailing_body_leaves_incomplete_stage(self):
        with self.assertRaises(ValueError):
            self.staged(body=b''.join(self.payloads[n] for n in sorted(self.payloads)) + b'extra')
        self.assertFalse((self.server / 'fixture-owner/fixture-run/stage-receipt.json').exists())

    def test_schema_unknown_gpu_paid_pin_spec_git_and_owner_rejected(self):
        variants = []
        for key, value in (('operation', 'execute'), ('owner', '../escape'), ('receiver_sha256', 'bad')):
            request = deepcopy(self.request)
            request[key] = value
            variants.append(request)
        request = deepcopy(self.request)
        request['unexpected'] = True
        variants.append(request)
        for key, value in (('backend', 'rocm'), ('seed', 1), ('protocol_sha256', 'a' * 64)):
            request = deepcopy(self.request)
            request['spec'][key] = value
            variants.append(request)
        request = deepcopy(self.request)
        request['git_claims']['blobs'].pop('pyproject.toml')
        variants.append(request)
        for request in variants:
            with self.subTest(request=request['operation']), self.assertRaises(ValueError):
                wire.stage_contract(request)
        with self.assertRaises(PermissionError):
            execute_remote(human_approved=True)

    def test_root_and_receiver_identity_fail_before_stage_creation(self):
        with patch.object(receiver.os, 'geteuid', return_value=0), self.assertRaises(PermissionError):
            self.staged()
        request = deepcopy(self.request)
        request['receiver_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            self.staged(request)
        self.assertEqual(list(self.server.iterdir()), [])

    def test_symlink_root_or_owner_rejected(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.server, target_is_directory=True)
        with patch.object(receiver, 'RECEIVER_ROOT', str(alias)), self.assertRaises(OSError):
            self.staged()
        (self.server / 'fixture-owner').symlink_to(self.bundle, target_is_directory=True)
        with self.assertRaises(OSError):
            self.staged()

    def test_collection_exact_fixture_digest_and_bytes(self):
        request, manifest, _ = self.output_fixture()
        output = io.BytesIO()
        receiver.serve(io.BytesIO(wire.frame(request)), output)
        reader = wire.Reader(io.BytesIO(output.getvalue()), wire.COLLECT_WIRE_BYTES, self.deadline())
        self.assertEqual(wire.artifact_response(reader.control(), request)['manifest'], manifest)
        self.assertEqual(reader.read(manifest['files']['ledger.json']['size_bytes']), b'{"fixture":true}')
        reader.eof()

    def test_collection_without_output_refuses(self):
        receipt = self.staged()
        request = {'schema_version': 1, 'operation': 'collect', 'owner': 'fixture-owner',
                   'run_id': 'fixture-run', 'receiver_sha256': self.identity,
                   'stage_receipt_sha256': wire.sha(canonical_json(receipt)), 'artifact_manifest_sha256': 'a' * 64}
        with self.assertRaises(FileNotFoundError):
            receiver.serve(io.BytesIO(wire.frame(request)), io.BytesIO())

    def test_collection_wrong_expected_manifest_receipt_and_trailing_control(self):
        request, _, _ = self.output_fixture()
        for field in ('stage_receipt_sha256', 'artifact_manifest_sha256'):
            invalid = dict(request, **{field: '0' * 64})
            with self.subTest(field=field), self.assertRaises(ValueError):
                receiver.serve(io.BytesIO(wire.frame(invalid)), io.BytesIO())
        with self.assertRaises(ValueError):
            receiver.serve(io.BytesIO(wire.frame(request) + b'extra'), io.BytesIO())

    def test_collection_extra_link_fifo_hardlink_and_writable_refused(self):
        request, _, output = self.output_fixture()
        for kind in ('extra', 'link', 'fifo', 'hardlink', 'writable'):
            extra = output / 'extra'
            if kind == 'extra':
                extra.write_bytes(b'extra')
            elif kind == 'link':
                extra.symlink_to(output / 'ledger.json')
            elif kind == 'fifo':
                os.mkfifo(extra)
            elif kind == 'hardlink':
                extra.hardlink_to(output / 'ledger.json')
            else:
                (output / 'ledger.json').chmod(0o600)
            with self.subTest(kind=kind), self.assertRaises((ValueError, OSError)):
                receiver.serve(io.BytesIO(wire.frame(request)), io.BytesIO())
            if extra.exists() or extra.is_symlink():
                extra.unlink()
            (output / 'ledger.json').chmod(0o444)

    def test_controller_rechecks_committed_blob_and_protocol_semantics(self):
        claims = transport.source_claims(self.repo, self.spec, self.manifest, self.deadline())
        claims['blobs']['pyproject.toml'] = '0' * 40
        with self.assertRaises(ValueError):
            transport._semantic_inputs(self.bundle, self.spec, self.manifest, claims, self.deadline())
        invalid = deepcopy(self.spec)
        invalid['splits']['held_out'] = '0' * 64
        with self.assertRaises(ValueError):
            transport._semantic_inputs(self.bundle, invalid, self.manifest,
                                       transport.source_claims(self.repo, self.spec, self.manifest, self.deadline()), self.deadline())

    def test_controller_collect_publishes_once_and_retains_partial_on_corruption(self):
        request, manifest, _ = self.output_fixture()
        response = wire.frame({'schema_version': 1, 'operation': 'collected', 'manifest': manifest,
                               'stage_receipt_sha256': request['stage_receipt_sha256']})
        destination = self.root / 'received'
        with patch.object(transport, '_endpoint', return_value=['fixture']), patch.object(
                transport, '_exchange', return_value=(io.BytesIO(response + b'{"fixture":true}'), {'fixture': True})):
            self.assertEqual(transport.collect(request, destination, host='unused', user='fixture',
                            identity_file='unused', known_hosts='unused')['status'], 'integrity_verified_only')
            with self.assertRaises(FileExistsError):
                transport.collect(request, destination, host='unused', user='fixture', identity_file='unused', known_hosts='unused')
        with patch.object(transport, '_endpoint', return_value=['fixture']), patch.object(
                transport, '_exchange', return_value=(io.BytesIO(response + b'corrupt'), {})), self.assertRaises(ValueError):
            transport.collect(request, self.root / 'bad', host='unused', user='fixture', identity_file='unused', known_hosts='unused')
        self.assertFalse((self.root / 'bad').exists())
        self.assertTrue((self.root / 'bad.partial/collection-error.json').is_file())

    def test_mutation_same_size_and_restored_mtime_still_changes_ctime(self):
        fd = files.open_root(str(self.bundle))
        try:
            path = self.bundle / 'pyproject.toml'
            def mutate(chunk):
                self.rewrite_preserving_mtime(path)
            with self.assertRaises(ValueError):
                files.stream_file(fd, 'pyproject.toml', self.manifest['files']['pyproject.toml'], self.deadline(), mutate)
        finally:
            os.close(fd)
