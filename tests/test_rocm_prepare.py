"""Synthetic fixtures only: no real service, installed runtime inventory or copy."""
from contextlib import ExitStack
import fcntl
import hashlib
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from rwsp import rocm_prepare_narrow_contract as c
from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_provenance as p
from rwsp import rocm_prepare_ipc as ipc
from rwsp import rocm_prepare_clients as clients_module
from rwsp import rocm_prepare_service as service_module
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_context_prepare_child as child
from rwsp.targets import canonical_json


def synthetic_omissions():
    from rwsp import rocm_prepare_completion as completion
    return {'version': 1, 'scope': 'omission-limited', 'report_sha256': completion._REPORT_SHA,
            'report_size_bytes': 2135, 'observed_omitted_entries': 2,
            'omitted_payload_bytes_charged': 0, 'descendant_count': None,
            'descendant_bytes': None, 'diagnostic_coverage': 'incomplete',
            'selectors': [{'root': label, 'action': action, 'selector_sha256': digest,
                           'stat_only_identity': [1, 2, 3, 4, 5, 6, 7, 8, 9]}
                          for label, action, digest in completion._SELECTORS]}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.stack.enter_context(patch.object(binding, '_ALLOWED', (c,)))
        parent = Path(__file__).resolve().parents[1] / 'runs'
        parent.mkdir(exist_ok=True)
        self.temp = self.stack.enter_context(tempfile.TemporaryDirectory(dir=parent))
        self.root = Path(self.temp)
        self.evidence = self.root / 'evidence'
        self.evidence.mkdir(mode=0o700)
        self.output = self.root / 'output'
        self.deadline = time.monotonic() + 5
        for key, value in {'ROOT': self.root, 'EVIDENCE': self.evidence, 'OUTPUT': self.output,
                           'UID': os.geteuid(), 'GID': os.getegid()}.items():
            self.stack.enter_context(patch.object(c, key, value))
        self.addCleanup(self.stack.close)

    def write(self, name, value):
        path = self.evidence / name
        p.exclusive(c, path, value, self.deadline)
        return path


class ContractTests(unittest.TestCase):
    def test_literal_service_and_limits(self):
        self.assertEqual(c.LAUNCH[:5], ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--system', '--no-ask-password'])
        for key in ('LimitAS', 'LimitCPU', 'LimitFSIZE', 'TasksMax', 'MemoryMax', 'PrivateDevices', 'PrivateNetwork'):
            self.assertIn('--property=' + key + '=' + c.PROPERTIES[key], c.LAUNCH)
        self.assertIn('--unit=' + c.UNIT, c.LAUNCH)
        self.assertNotIn('--user', c.LAUNCH)
        self.assertNotIn('/usr/bin/sudo', c.SHOW)
        self.assertIn('--no-ask-password', c.SHOW)
        self.assertIn('sys.pycache_prefix=', c.PAYLOAD)
        self.assertIn('sys.pycache_prefix=', c.CONTROLLER_PAYLOAD)
        self.assertEqual(c.MUTATIONS['kill'][-3:], ['--kill-whom=all', '--signal=SIGKILL', c.UNIT])

    def test_bootstrap_import_and_call_match_actual_entrypoints(self):
        import ast
        for payload, module, name in ((c.PAYLOAD, child, 'main'),
                                      (c.CONTROLLER_PAYLOAD, controller, 'run')):
            body = ast.parse(payload).body
            imported = [node for node in body if isinstance(node, ast.ImportFrom)][0]
            self.assertEqual(imported.names[0].name, name)
            self.assertEqual(body[-1].value.func.id, name)
            self.assertTrue(callable(getattr(module, name)))
            self.assertLess(payload.index('sys.pycache_prefix='), payload.index('from rwsp.'))

    def test_unfrozen_protocol_denies_without_side_effects(self):
        with patch.object(c, 'PROTOCOL', Path('/definitely-absent-rwsp-protocol')), patch.object(c, 'UID', os.geteuid()), patch.object(c, 'GID', os.getegid()), patch.object(c, 'GROUPS', sorted(os.getgroups())):
            with self.assertRaises(FileNotFoundError):
                p.admission(c, time.monotonic() + 1)

    def test_nonisolated_controller_refused_before_rlimits(self):
        with patch.object(resource, 'setrlimit') as limit:
            with self.assertRaises(PermissionError):
                controller._bootstrap(c)
            limit.assert_not_called()

    def test_source_constants_have_no_public_root_arguments(self):
        import inspect
        self.assertEqual(list(inspect.signature(controller.run).parameters), [])
        self.assertEqual(list(inspect.signature(child.main).parameters), [])
        self.assertEqual(c.fixed_protocol()['network'], False)
        self.assertEqual(c.fixed_protocol()['build'], False)


class FileAndSocketTests(Fixture):
    def test_exclusive_0600_nonce_and_no_overwrite(self):
        path = self.write('admission-nonce', b'a' * 64)
        self.assertEqual(p.private(c, path, 'file')[3], 0o600)
        with self.assertRaises(FileExistsError):
            self.write('admission-nonce', b'b')
        self.assertEqual(path.read_bytes(), b'a' * 64)

    def test_full_source_identity_fits_child_admission_budget(self):
        import json
        original = Path(__file__).resolve().parents[1]
        inventory = json.loads((original / 'docs/phase4/rocm-preparation-accepted-source-manifest.json').read_bytes())
        rows = {entry['path']: entry for entry in inventory['files']}
        payload = canonical_json({'source_admission': {'source_files': rows}})
        self.assertGreater(len(payload), 16384)
        path = self.write('admission-identity.json', payload)
        self.assertEqual(p.read(path, 256 * 1024, self.deadline), payload)

    def test_file_symlink_and_wrong_mode_refused(self):
        path = self.write('one', b'one')
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            p.private(c, path, 'file')
        (self.evidence / 'link').symlink_to(path)
        with self.assertRaises(ValueError):
            p.private(c, self.evidence / 'link', 'file')

    def test_relative_socket_works_even_when_absolute_path_overlong(self):
        old = os.open('.', os.O_RDONLY)
        long = self.evidence / ('x' * 100)
        long.mkdir(mode=0o700)
        try:
            with patch.object(c, 'EVIDENCE', long):
                sock = ipc.setup_socket(c, self.deadline)
                self.addCleanup(sock.close)
                self.assertGreater(len(str(long / 'admission.sock').encode()), 108)
                self.assertEqual(p.private(c, long / 'admission.sock', 'socket')[3], 0o600)
                self.assertTrue((long / 'socket-identity.json').exists())
        finally:
            os.fchdir(old)
            os.close(old)

    def test_socket_identity_drift_refuses_release(self):
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        sock.bind(str(self.evidence / 'x.sock'))
        os.chmod(self.evidence / 'x.sock', 0o600)
        expected = p.private(c, self.evidence / 'x.sock', 'socket')
        with patch.object(c, 'EVIDENCE', self.evidence), patch.object(p, 'private', return_value=[0, 0, 0, 0]):
            with self.assertRaises(ValueError):
                child._socket_check(c, expected)

    def test_json_duplicate_and_noncanonical_refused(self):
        for payload in (b'{"a":1,"a":2}\n', b'{ "a":1}\n', b'{}\n{}\n'):
            left, right = socket.socketpair()
            with left, right:
                left.sendall(payload)
                with self.assertRaises(ValueError):
                    ipc.receive(right, self.deadline)

    def test_handshake_bounded_and_eof_refused(self):
        left, right = socket.socketpair()
        with left, right:
            left.sendall(b'x' * 65537)
            with self.assertRaises(ValueError):
                ipc.receive(right, self.deadline)
        left, right = socket.socketpair()
        left.close()
        with right:
            with self.assertRaises(ValueError):
                ipc.receive(right, self.deadline)

    def test_peer_credentials_real_socket(self):
        left, right = socket.socketpair()
        with left, right:
            self.assertEqual(ipc.peer(right), [os.getpid(), os.geteuid(), os.getegid()])
            ipc.send(left, {'nonce': 'a', 'release': True}, self.deadline)
            self.assertEqual(ipc.receive(right, self.deadline), {'nonce': 'a', 'release': True})

    def test_handshake_deadline(self):
        left, right = socket.socketpair()
        with left, right:
            with self.assertRaises(TimeoutError):
                ipc.receive(right, time.monotonic() + .01)

    def test_late_fifo_writer_early_eof_and_log_bound(self):
        logs = ipc.Logs(c)
        self.addCleanup(logs.close)
        logs.drain()  # EOF before connection does not unregister/declare terminal.
        writer = os.open(self.evidence / 'stdout.fifo', os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(writer, b'child output redacted\n')
            logs.drain()
            self.assertEqual((self.evidence / 'stdout.log').read_bytes(), b'child output redacted\n')
            with patch.object(c, 'LOG_CAP', 5):
                os.write(writer, b'!')
                with self.assertRaises(ValueError):
                    logs.drain()
        finally:
            os.close(writer)

    def test_child_clears_nonblocking_before_dup(self):
        logs = ipc.Logs(c)
        self.addCleanup(logs.close)
        expected = {name: p.private(c, self.evidence / (name + '.fifo'), 'fifo') for name in ('stdout', 'stderr')}
        actual = []
        def observe(fd, target):
            actual.append((target, bool(fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_NONBLOCK)))
        with patch.object(os, 'dup2', side_effect=observe):
            ipc.redirect_logs(c, expected)
        self.assertEqual(actual, [(1, False), (2, False)])

    def test_fifo_large_blocking_write_drains_without_blockingerror(self):
        logs = ipc.Logs(c)
        self.addCleanup(logs.close)
        path = self.evidence / 'stdout.fifo'
        fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        os.set_blocking(fd, True)
        errors = []
        def writer():
            try:
                view = memoryview(b'x' * 131072)
                while view:
                    view = view[os.write(fd, view):]
            except BaseException as error:
                errors.append(error)
            finally:
                os.close(fd)
        thread = threading.Thread(target=writer)
        thread.start()
        while thread.is_alive() and time.monotonic() < self.deadline:
            logs.drain()
            time.sleep(.001)
        thread.join(timeout=.1)
        logs.drain()
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(logs.sizes['stdout'], 131072)



class SourceAdmissionTests(Fixture):
    def source_fixture(self):
        (self.root / 'rwsp').mkdir()
        (self.root / 'tests').mkdir()
        (self.root / 'rwsp/accepted.py').write_bytes(b'accepted')
        (self.root / 'rwsp/new.py').write_bytes(b'new')
        rows = []
        for name in ('accepted', 'new'):
            data = (self.root / ('rwsp/' + name + '.py')).read_bytes()
            blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
            rows.append({'path': 'rwsp/' + name + '.py', 'sha256': p.sha(data),
                         'size_bytes': len(data), 'git_blob': blob, 'mode': '100644'})
        path = self.root / 'accepted.json'
        path.write_bytes(canonical_json({'schema_version': 1, 'files': rows}))
        self.stack.enter_context(patch.object(c, 'ACCEPTED', path))
        return {'source_manifest': {'path': str(path), 'sha256': p.sha(path.read_bytes()),
                                    'size_bytes': path.stat().st_size}}

    def test_source_hash_drift_and_unexpected_file(self):
        protocol = self.source_fixture()
        original = p.source_files(c, protocol, self.deadline)
        self.assertEqual(set(original), {'rwsp/accepted.py', 'rwsp/new.py'})
        (self.root / 'rwsp/new.py').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            p.source_files(c, protocol, self.deadline)
        (self.root / 'rwsp/new.py').write_bytes(b'new')
        (self.root / 'rwsp/extra.so').write_bytes(b'extension')
        with self.assertRaises(ValueError):
            p.source_files(c, protocol, self.deadline)

    def test_unexpected_supervisor_key_or_cached_prefix_refused(self):
        protocol = self.source_fixture()
        with self.assertRaises(ValueError):
            p.source_files(c, {'source_manifest': {'path': str(c.ACCEPTED), 'sha256': 'bad', 'size_bytes': 0}}, self.deadline)
        (self.evidence / 'bytecode-disabled').mkdir()
        with self.assertRaises(ValueError):
            p.source_files(c, protocol, self.deadline)

    def test_adjacent_wrong_source_bytecode_is_not_read_by_bootstrap(self):
        import py_compile
        module = self.root / 'wrongcache.py'
        module.write_text("VALUE = 'wrong'\n")
        py_compile.compile(str(module), doraise=True)
        info = module.stat()
        module.write_text("VALUE = 'right'\n")
        # Force a valid-looking stale cache with matching source size/timestamp.
        cache = Path(__import__('importlib').util.cache_from_source(str(module)))
        data = bytearray(cache.read_bytes())
        data[12:16] = module.stat().st_size.to_bytes(4, 'little')
        cache.write_bytes(data)
        os.utime(module, ns=(info.st_atime_ns, info.st_mtime_ns))
        prefix = self.evidence / 'bytecode-disabled'
        code = "import sys;sys.pycache_prefix=" + repr(str(prefix)) + ";sys.path.insert(0," + repr(str(self.root)) + ");import wrongcache;print(wrongcache.VALUE)"
        unsafe = "import sys;sys.path.insert(0," + repr(str(self.root)) + " );import wrongcache;print(wrongcache.VALUE)"
        cached = subprocess.run([sys.executable, '-I', '-B', '-S', '-c', unsafe], check=True, capture_output=True, timeout=2)
        self.assertEqual(cached.stdout, b'wrong\n')
        result = subprocess.run([sys.executable, '-I', '-B', '-S', '-c', code], check=True, capture_output=True, timeout=2)
        self.assertEqual(result.stdout, b'right\n')
        self.assertFalse(prefix.exists())

    def test_clean_source_protocol_drift_fails(self):
        fake = unittest.mock.Mock()
        fake.run.return_value = (0, b'', b'')
        with patch.object(p.identity, 'source_commit', return_value='new'):
            with self.assertRaises(ValueError):
                controller._clean(c, fake, self.deadline, {'execution_head': 'old'})
        fake.run.return_value = (0, b' M protocol.toml\n', b'')
        with self.assertRaises(ValueError):
            controller._clean(c, fake, self.deadline, {'execution_head': 'old'})


class ApiReceiptTests(Fixture):
    def setUp(self):
        super().setUp()
        self.output.mkdir(mode=0o700)
        self.manifest = {'schema_version': 2, 'omissions': synthetic_omissions(), 'attempt_id': c.ATTEMPT, 'preparation_source_commit': 'a' * 40, 'context_entries': {}}
        self.complete = {'status': 'complete', 'attempt_id': c.ATTEMPT,
                         'image_id': None, 'build_executable': False}

    def populate(self):
        payload = canonical_json(self.manifest)
        self.complete.update(manifest_sha256=p.sha(payload), manifest_size_bytes=len(payload))
        (self.output / 'manifest.json').write_bytes(payload)
        (self.output / 'complete.json').write_bytes(canonical_json(self.complete))

    def verify(self):
        return controller._api_receipts(c, {'execution_head': 'a' * 40, 'omissions': synthetic_omissions()}, self.deadline)

    def test_valid_hash_size_attempt_and_source_binding(self):
        self.populate()
        self.assertTrue(self.verify()['complete'])

    def test_manifest_mutation_size_and_missing_receipt_fail(self):
        self.populate()
        (self.output / 'manifest.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.verify()
        (self.output / 'complete.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_wrong_attempt_source_and_build_flags(self):
        for kind in ('source', 'attempt', 'build'):
            with self.subTest(kind=kind):
                self.manifest['preparation_source_commit'] = 'b' * 40 if kind == 'source' else 'a' * 40
                self.complete['attempt_id'] = 'wrong' if kind == 'attempt' else c.ATTEMPT
                self.complete['build_executable'] = kind == 'build'
                self.populate()
                with self.assertRaises(ValueError):
                    self.verify()

    def test_partial_complete_disagreement(self):
        self.populate()
        (self.output / 'incomplete.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.verify()

    def test_expired_final_verification_refuses(self):
        self.populate()
        with self.assertRaises(TimeoutError):
            controller._api_receipts(c, {'execution_head': 'a' * 40, 'omissions': synthetic_omissions()}, time.monotonic() - 1)

    def test_latch_consumes_once_and_does_not_create_api_output(self):
        self.output.rmdir()
        self.evidence.rmdir()
        (self.root / 'runs').mkdir()
        (self.root / 'artifacts').mkdir()
        controller._latch(c, {'execution_head': 'x'}, self.deadline)
        self.assertTrue((self.evidence / 'consumed').exists())
        self.assertFalse(self.output.exists())
        with self.assertRaises(FileExistsError):
            controller._latch(c, {}, self.deadline)


class ServiceTests(unittest.TestCase):
    def raw(self):
        return {**service_module._effective(c), 'Id': c.UNIT, 'Description': c.DESCRIPTION,
                'InvocationID': 'a' * 32, 'ExecMainStartTimestampMonotonic': '1234',
                'ControlGroup': c.CGROUP, 'MainPID': '123', 'LoadState': 'loaded',
                'ActiveState': 'active', 'SubState': 'running', 'Result': 'success',
                'ExecMainCode': '1', 'ExecMainStatus': '0'}

    def test_missing_counters_stay_missing(self):
        parsed = service_module.counters(c, {'CPUUsageNSec': '[not set]', 'MemoryPeak': '18446744073709551615', 'IOReadBytes': '0'})
        self.assertIsNone(parsed['cpu_usage_nsec'])
        self.assertIsNone(parsed['memory_peak_bytes'])
        self.assertEqual(parsed['io_read_bytes'], 0)
        self.assertIsNone(parsed['io_write_bytes'])

    def test_duplicate_show_and_unexpected_properties(self):
        self.assertEqual(service_module.parse_show(c, b'Id=x\nUnused=y\n'), {'Id': 'x'})
        with self.assertRaises(ValueError):
            service_module.parse_show(c, b'Id=x\nId=y\n')

    def test_effective_hard_property_drift(self):
        raw = self.raw()
        service_module.effective(c, raw)
        for key in ('LimitASSoft', 'PrivateDevices', 'TasksMax', 'RuntimeMaxUSec'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                service_module.effective(c, {**raw, key: 'wrong'})

    def test_identity_drift_before_each_mutation(self):
        fake = unittest.mock.Mock()
        service = service_module.Service(c, fake)
        service.owned = service_module._identity(c, self.raw())
        for key, value in (('InvocationID', 'b' * 32), ('Description', 'foreign'), ('ControlGroup', '/foreign')):
            with patch.object(service, 'show', return_value={**self.raw(), key: value}):
                with self.assertRaises(ValueError):
                    service.mutate('stop', time.monotonic() + 10)
        fake.run.assert_not_called()

    def test_preexisting_unit_refused_and_no_mutation(self):
        fake = unittest.mock.Mock()
        service = service_module.Service(c, fake)
        with patch.object(service, 'show', return_value=self.raw()):
            with self.assertRaises(ValueError):
                service.absent(time.monotonic() + 1)
        fake.run.assert_not_called()

    def test_unowned_cleanup_never_mutates(self):
        fake = unittest.mock.Mock()
        service = service_module.Service(c, fake)
        with patch.object(service, 'show', return_value=self.raw()):
            result = service.cleanup(time.monotonic() + 10)
        self.assertFalse(result['confirmed'])
        fake.run.assert_not_called()

    def test_reserve_blocks_late_mutation(self):
        fake = unittest.mock.Mock()
        service = service_module.Service(c, fake)
        with self.assertRaises(TimeoutError):
            service.mutate('stop', time.monotonic() + 1.9)
        fake.run.assert_not_called()

    def test_peer_pid_source_and_limits_refused(self):
        service = service_module.Service(c, unittest.mock.Mock())
        with self.assertRaises(ValueError):
            service.bind(self.raw(), {}, [124, c.UID, c.GID], {})
        admission = {'nonce': 'n', 'source_sha256': 's', 'protocol_sha256': 'p'}
        hello = {'pid': 123, 'start': 10, 'nonce': 'n', 'uid': c.UID, 'gid': c.GID, 'groups': c.GROUPS,
                 'cgroup': c.CGROUP, 'module': str(c.ROOT / 'rwsp/rocm_container_bundle.py'),
                 'source_sha256': 's', 'protocol_sha256': 'p',
                 'limits': {'as': [2147483648]*2, 'cpu': [600]*2, 'fsize': [3221225472]*2, 'core': [0,0]}}
        with patch.object(ipc, 'process_identity', return_value={'start': 10}), patch.object(ipc, 'cgroup_of', return_value=c.CGROUP), patch.object(ipc, 'process_groups', return_value=c.GROUPS):
            for key, value in (('module', '/foreign.py'), ('nonce', 'wrong'), ('source_sha256', 'bad'), ('limits', {})):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    service.bind(self.raw(), {**hello, key: value}, [123, c.UID, c.GID], admission)
            with patch.object(ipc, 'process_groups', return_value=[0]):
                with self.assertRaises(ValueError):
                    service.bind(self.raw(), hello, [123, c.UID, c.GID], admission)
            with self.assertRaises(ValueError):
                service.bind(self.raw(), {**hello, 'limits': {**hello['limits'], 'core': [False, False]}}, [123, c.UID, c.GID], admission)
            service.bind(self.raw(), hello, [123, c.UID, c.GID], admission)
            self.assertIsNotNone(service.owned)

    def gone(self):
        return {'Id': c.UNIT, 'Description': c.UNIT, 'LoadState': 'not-found',
                'ActiveState': 'inactive', 'SubState': 'dead', 'ControlGroup': '',
                'InvocationID': '', 'MainPID': '0', 'ExecMainPID': '0',
                'ExecMainStartTimestampMonotonic': '0'}

    def test_not_found_show_exit_status_and_defaults(self):
        fake = unittest.mock.Mock()
        service = service_module.Service(c, fake)
        payload = lambda raw: ''.join(key + '=' + value + '\n' for key, value in raw.items()).encode()
        for code in (0, 1):
            fake.run.return_value = (code, payload(self.gone()), b'')
            self.assertEqual(service.show(time.monotonic() + 1), self.gone())
        # Unloaded metadata has no ownership meaning; only absence-state fields matter.
        fake.run.return_value = (1, payload({**self.gone(), 'Description': 'unverified default',
                                           'InvocationID': 'unverified default',
                                           'ExecMainStartTimestampMonotonic': ''}), b'')
        self.assertEqual(service.show(time.monotonic() + 1)['LoadState'], 'not-found')
        for code, raw in ((2, self.gone()), (1, {**self.gone(), 'MainPID': '123'}),
                          (1, {'LoadState': 'not-found', 'ActiveState': 'inactive'})):
            fake.run.return_value = (code, payload(raw), b'')
            with self.assertRaises(ValueError):
                service.show(time.monotonic() + 1)

    def test_successful_stop_unloaded_unit_requires_proofs_and_no_reappearance(self):
        for failure in ('none', 'identity-before-stop', 'reappeared', 'changed-after-stop',
                        'live-task', 'client-ambiguity', 'stop-failed'):
            with self.subTest(failure=failure):
                fake = unittest.mock.Mock()
                fake.run.return_value = (1 if failure == 'stop-failed' else 0, b'', b'')
                fake.cleanup.return_value = {'confirmed_absent': True}
                fake.ambiguous = failure == 'client-ambiguity'
                service = service_module.Service(c, fake)
                raw = self.raw()
                service.owned = service_module._identity(c, raw)
                before = {**raw, 'InvocationID': 'b' * 32} if failure == 'identity-before-stop' else raw
                after = {**raw, 'InvocationID': 'b' * 32} if failure == 'changed-after-stop' else self.gone()
                final = raw if failure == 'reappeared' else self.gone()
                sequence = [raw, before, after, final]
                proof = unittest.mock.Mock(return_value={'proof': 'independent test-empty'})
                if failure == 'live-task':
                    proof.side_effect = ValueError('live task')
                with patch.object(service, 'show', side_effect=sequence), patch.object(service_module, 'task_absence', proof):
                    result = service.cleanup(time.monotonic() + 10)
                self.assertEqual(result['confirmed'], failure == 'none')
                if failure == 'none':
                    self.assertFalse(result['unit_retained'])
                    self.assertEqual(result['stopped_identity'], service.owned)
                    proof.assert_called_once()
                    self.assertEqual(fake.run.call_args_list, [unittest.mock.call(c.MUTATIONS['stop'], unittest.mock.ANY, seconds=3)])
                if failure == 'identity-before-stop':
                    fake.run.assert_not_called()

    def test_retained_inactive_empty_unit_cleanup(self):
        fake = unittest.mock.Mock()
        fake.run.return_value = (0, b'', b'')
        fake.cleanup.return_value = {'confirmed_absent': True}
        fake.ambiguous = False
        service = service_module.Service(c, fake)
        raw = {**self.raw(), 'ActiveState': 'inactive', 'SubState': 'dead'}
        service.owned = service_module._identity(c, raw)
        with patch.object(service, 'show', return_value=raw), patch.object(service_module, 'task_absence', return_value={'proof': 'test-empty'}):
            result = service.cleanup(time.monotonic() + 10)
        self.assertTrue(result['confirmed'])
        self.assertTrue(result['unit_retained'])
        self.assertEqual(fake.run.call_args.args[0], c.MUTATIONS['stop'])



class ControllerOrchestrationTests(Fixture):
    def arrange(self, cleanup=True, launch=0):
        self.evidence.rmdir()
        (self.root / 'runs').mkdir()
        (self.root / 'artifacts').mkdir()
        self.output.mkdir(mode=0o700)
        manifest = canonical_json({'schema_version': 2, 'omissions': synthetic_omissions(), 'attempt_id': c.ATTEMPT, 'preparation_source_commit': 'a'*40})
        (self.output / 'manifest.json').write_bytes(manifest)
        (self.output / 'complete.json').write_bytes(canonical_json({'status': 'complete', 'attempt_id': c.ATTEMPT,
            'manifest_sha256': p.sha(manifest), 'manifest_size_bytes': len(manifest), 'image_id': None, 'build_executable': False}))
        # The fake API output is created by the fake release, never before latching.
        saved = {path.name: path.read_bytes() for path in self.output.iterdir()}
        for path in self.output.iterdir():
            path.unlink()
        self.output.rmdir()
        client = unittest.mock.Mock()
        client.run.return_value = (launch, b'', b'')
        client.records = []
        client.ambiguous = False
        service = unittest.mock.Mock()
        service.cleanup.return_value = {'confirmed': cleanup}
        def release(*args):
            self.output.mkdir()
            for name, value in saved.items():
                (self.output / name).write_bytes(value)
            return {'released_monotonic': time.monotonic()}
        source = {'execution_head': 'a'*40, 'omissions': synthetic_omissions(), 'protocol_sha256': 'p', 'source_sha256': 's'}
        for name in ('_bootstrap', '_clean', '_disk', '_interpreter'):
            self.stack.enter_context(patch.object(controller, name))
        self.stack.enter_context(patch.object(controller, 'Clients', return_value=client))
        self.stack.enter_context(patch.object(controller, 'Service', return_value=service))
        self.stack.enter_context(patch.object(p, 'admission', return_value=source))
        self.stack.enter_context(patch.object(controller, '_accept', side_effect=release))
        raw = {'Result': 'success', 'ExecMainCode': '1', 'ExecMainStatus': '0'}
        self.stack.enter_context(patch.object(controller, '_monitor', return_value=(raw, [])))
        old = os.open('.', os.O_RDONLY)
        self.addCleanup(os.close, old)
        self.addCleanup(os.fchdir, old)
        return client, service

    def test_success_requires_api_binding_and_cleanup(self):
        _, service = self.arrange()
        record = controller._run(c)
        self.assertEqual(record['status'], 'success')
        self.assertTrue(record['api']['complete'])
        self.assertTrue((self.evidence / 'consumed').exists())
        self.assertTrue((self.evidence / 'controller-final.json').exists())
        self.assertEqual(record['accounting']['aggregate_cpu_seconds'], None)
        service.cleanup.assert_called_once()

    def test_complete_receipt_does_not_override_cleanup_failure(self):
        self.arrange(cleanup=False)
        with self.assertRaisesRegex(RuntimeError, 'cleanup_incomplete'):
            controller._run(c)
        result = p.strict_json((self.evidence / 'controller-final.json').read_bytes())
        self.assertEqual(result['status'], 'cleanup_incomplete')
        self.assertTrue(result['api']['complete'])

    def test_blocked_work_timeout_preserved_and_cleanup_bounded(self):
        _, service = self.arrange()
        with patch.object(controller, '_monitor', side_effect=TimeoutError('synthetic blocked IO')):
            with self.assertRaisesRegex(RuntimeError, 'failed'):
                controller._run(c)
        result = p.strict_json((self.evidence / 'controller-final.json').read_bytes())
        self.assertEqual(result['error']['type'], 'TimeoutError')
        self.assertLessEqual(service.cleanup.call_args.args[0], result['started_monotonic'] + 610)
        self.assertFalse(result['retry_authorized'])

    def test_launch_failure_consumes_attempt_without_fabricating_api(self):
        self.arrange(cleanup=False, launch=1)
        with self.assertRaises(RuntimeError):
            controller._run(c)
        result = p.strict_json((self.evidence / 'controller-final.json').read_bytes())
        self.assertFalse(result['api_states']['complete.json'])
        self.assertIsNone(result['api'])
        self.assertTrue((self.evidence / 'consumed').exists())


class ClientProcessTests(unittest.TestCase):
    def setUp(self):
        self.client = clients_module.Clients()
        self.addCleanup(self.client.close)

    def test_tail_output_and_waited_cpu(self):
        code, data, _ = self.client.run([sys.executable, '-c', "print('x'*20000)"], time.monotonic() + 3, cap=30000)
        self.assertEqual(code, 0)
        self.assertEqual(len(data), 20001)
        self.assertTrue(self.client.records[-1]['cleanup']['confirmed_absent'])
        self.assertGreaterEqual(self.client.records[-1]['waited'][0]['cpu_seconds'], 0)

    def test_output_overflow_and_deadline_kill_reap(self):
        for script, seconds, cap in (("print('x'*100000)", 1, 100), ('import time;time.sleep(10)', .3, 100)):
            with self.subTest(script=script), self.assertRaises(clients_module.ClientError):
                self.client.run([sys.executable, '-c', script], time.monotonic() + 2, seconds=seconds, cap=cap)
            self.assertTrue(self.client.records[-1]['cleanup']['confirmed_absent'])

    def test_setsid_descendant_and_held_pipe_cannot_extend_wait(self):
        script = "import os,time; p=os.fork(); (os.setsid(),time.sleep(10)) if p==0 else None"
        started = time.monotonic()
        self.client.run([sys.executable, '-c', script], time.monotonic() + 2, seconds=1)
        self.assertLess(time.monotonic() - started, 1.2)
        self.assertTrue(self.client.records[-1]['cleanup']['confirmed_absent'])
        self.assertGreaterEqual(len(self.client.known), 2)

    def test_permission_ambiguity_is_sticky_and_no_extra_command(self):
        identity = {'pid': 99999999, 'start': 1, 'ppid': os.getpid(), 'state': 'S'}
        with patch.object(self.client, '_capture', return_value={99999999: identity}), patch.object(ipc, 'process_identity', return_value=identity), patch.object(os, 'kill', side_effect=PermissionError):
            result = self.client.cleanup(time.monotonic() + .01)
        self.assertFalse(result['confirmed_absent'])
        self.assertTrue(self.client.ambiguous)
        with self.assertRaises(clients_module.ClientError):
            self.client.run([sys.executable], time.monotonic() + 1)

    def test_expired_command_never_spawns(self):
        with patch.object(subprocess, 'Popen') as spawn:
            with self.assertRaises(TimeoutError):
                self.client.run([sys.executable], time.monotonic() - 1)
            spawn.assert_not_called()


if __name__ == '__main__':
    unittest.main()
