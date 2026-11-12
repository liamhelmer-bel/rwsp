"""Synthetic-only diagnostic tests. Never enumerate installed runtime roots."""
import base64
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import rocm_input_contract as c
from rwsp import rocm_input_inventory as inv
from rwsp import rocm_input_provenance as provenance
from rwsp import rocm_input_diagnostic as controller
from rwsp import rocm_prepare_clients as client_module
from rwsp import rocm_prepare_ipc as ipc
from rwsp.targets import canonical_json


class _InventoryFixture(unittest.TestCase):
    def setUp(self):
        Path('runs').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='runs')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).absolute()

    def run_inventory(self):
        return inv._Inventory(time.monotonic() + 5).run(((str(self.root), 'synthetic'),))


class InventoryTests(_InventoryFixture):
    def test_policy_first_error_and_full_reasons(self):
        examples = {'.env/id_rsa.pem': ('name_policy', ['.env', '.pem']),
                    'id_rsa': ('name_policy', ['id_rsa']), 'id_ed25519': ('name_policy', ['id_ed25519']),
                    '.containerignore': ('name_policy', ['.containerignore']),
                    'x.key': ('name_policy', ['.key']), 'a\\b.pem': ('invalid_shape', ['.pem']),
                    '/.env': ('invalid_shape', ['.env']), 'a//x.key': ('invalid_shape', ['.key']),
                    '': ('invalid_shape', []), 'ok': (None, []),
                    'x\udcff.pem': ('encoding', ['.pem']), 'x' * 513 + '.pem': ('invalid_shape', ['.pem'])}
        for name, expected in examples.items():
            with self.subTest(name=repr(name)):
                first, rows = inv._reasons(name)
                self.assertEqual((first, [row['rule'] for row in rows]), expected)
        self.assertEqual(inv._reasons('.env/id_rsa.pem')[1],
                         [{'component': 0, 'rule': '.env'}, {'component': 1, 'rule': '.pem'}])

    def test_rejected_directory_continues_without_payload_or_readlink(self):
        (self.root / '.env').mkdir()
        (self.root / '.env/id_rsa').write_text('synthetic')
        (self.root / 'ordinary').write_text('synthetic')
        (self.root / 'escape').symlink_to('/not-a-real-target')
        (self.root / 'cycle').symlink_to('cycle')
        real_open = os.open
        def directory_only(path, flags, *args, **kwargs):
            self.assertTrue(flags & os.O_DIRECTORY)
            return real_open(path, flags, *args, **kwargs)
        with patch.object(os, 'readlink', side_effect=AssertionError('link target read')), patch.object(os, 'open', side_effect=directory_only):
            result = self.run_inventory()
        self.assertEqual(result['status'], 'complete')
        paths = [base64.b64decode(row['path_base64']) for row in result['rows']]
        self.assertEqual(paths, [b'.env', b'.env/id_rsa'])
        self.assertFalse(result['file_contents_read'])
        self.assertFalse(result['link_targets_read'])

    def test_invalid_bytes_lossless(self):
        name = os.fsdecode(b'private-\xff.pem')
        (self.root / name).touch()
        row = self.run_inventory()['rows'][0]
        self.assertEqual(base64.b64decode(row['path_base64']), b'private-\xff.pem')
        self.assertEqual(row['categories'], ['encoding'])

    def test_unsafe_directory_is_pruned(self):
        bad = self.root / 'unsafe'
        bad.mkdir()
        (bad / 'hidden.pem').touch()
        bad.chmod(0o777)
        result = self.run_inventory()
        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['categories'], {'unsafe_directory': 1})
        self.assertEqual(result['entries_encountered'], 1)

    def test_special_file_does_not_open(self):
        os.mkfifo(self.root / 'pipe')
        self.assertEqual(self.run_inventory()['categories'], {'special_file': 1})

    def test_entry_cap_preserves_partial(self):
        (self.root / 'a').touch()
        (self.root / 'b').touch()
        with patch.object(c, 'MAX_ENTRIES', 1):
            result = self.run_inventory()
        self.assertEqual((result['status'], result['stop']), ('incomplete', 'entry_cap'))
        self.assertEqual(result['entries_encountered'], 2)

    def test_depth_cap_marks_gap(self):
        (self.root / 'a/b').mkdir(parents=True)
        with patch.object(c, 'MAX_DEPTH', 1):
            result = self.run_inventory()
        self.assertEqual(result['categories'], {'depth_cap': 1})
        self.assertEqual(result['status'], 'incomplete')

    def test_long_path_stores_components_bounded(self):
        (self.root / 'long-parent').mkdir()
        (self.root / 'long-parent/long-child').touch()
        with patch.object(c, 'MAX_PATH', 16):
            row = self.run_inventory()['rows'][0]
        self.assertEqual(base64.b64decode(row['parent_base64']), b'long-parent')
        self.assertEqual(base64.b64decode(row['name_base64']), b'long-child')

    def test_row_cap_and_report_cap(self):
        (self.root / 'a.pem').touch()
        (self.root / 'b.pem').touch()
        with patch.object(c, 'MAX_ROWS', 1):
            result = self.run_inventory()
        self.assertEqual(result['stop'], 'report_cap')
        self.assertEqual(len(result['rows']), 1)
        with patch.object(c, 'REPORT_BYTES', 65536 + 10):
            result = self.run_inventory()
        self.assertEqual(result['stop'], 'report_cap')
        self.assertEqual(result['rows'], [])

    def test_expired_deadline(self):
        result = inv._Inventory(time.monotonic() - 1).run(((str(self.root), 'synthetic'),))
        self.assertEqual(result['stop'], 'wall_cap')

    def test_disappearing_entry_preserves_name_refusal(self):
        (self.root / 'a.pem').touch()
        original = os.stat
        def disappearing(path, *args, **kwargs):
            if path == 'a.pem':
                raise FileNotFoundError()
            return original(path, *args, **kwargs)
        with patch.object(os, 'stat', side_effect=disappearing):
            result = self.run_inventory()
        self.assertEqual(result['rows'][0]['categories'], ['name_policy', 'stat_error'])
        self.assertEqual(result['status'], 'incomplete')

    def test_directory_mutation_marks_incomplete(self):
        old = inv._Inventory._names
        def changing(walker, fd):
            names = old(walker, fd)
            (self.root / 'new').touch()
            return names
        with patch.object(inv._Inventory, '_names', changing):
            result = self.run_inventory()
        self.assertEqual(result['categories'], {'root_changed': 1})

    def test_unavailable_root_continues(self):
        result = inv._Inventory(time.monotonic() + 5).run(((str(self.root / 'missing'), 'missing'), (str(self.root), 'synthetic')))
        self.assertEqual(len(result['roots']), 2)
        self.assertEqual(result['status'], 'incomplete')


class CredentialTests(unittest.TestCase):
    def event(self):
        return {'phase': 'spawn', 'pid': 123, 'identity': {'pid': 123, 'ppid': 7, 'start': 8, 'state': 'R'},
                'descendants': {123: {'pid': 123, 'ppid': 7, 'start': 8, 'state': 'R'}},
                'deadline': time.monotonic() + 5}

    def test_observer_checks_actual_start_and_history(self):
        event = self.event()
        with patch.object(provenance, '_credentials', return_value=event['identity']):
            provenance._observe(event)
            event['descendants'][124] = event['identity']
            with self.assertRaisesRegex(PermissionError, 'descendants'):
                provenance._observe(event)

    def test_credentials_sandwich_and_uid_mismatch(self):
        identity = self.event()['identity']
        status = 'Uid:\t1001 1001 1001 1001\nGid:\t1004 1004 1004 1004\nGroups:\t1002 1004 1005\n'
        with patch.object(ipc, 'process_identity', return_value=identity), patch.object(ipc, 'pseudo', return_value=status), patch.object(ipc, 'process_groups', return_value=c.GROUPS):
            self.assertEqual(provenance._credentials(123, time.monotonic() + 5), identity)
            with patch.object(ipc, 'pseudo', return_value=status.replace('1001', '0')):
                with self.assertRaises(PermissionError):
                    provenance._credentials(123, time.monotonic() + 5)
            with patch.object(ipc, 'process_identity', side_effect=[identity, {**identity, 'start': 9}]):
                with self.assertRaises(PermissionError):
                    provenance._credentials(123, time.monotonic() + 5)

    def test_inherited_groups_refuse_without_mutation(self):
        with patch.object(os, 'getresuid', return_value=(1001,) * 3), patch.object(os, 'getresgid', return_value=(1004,) * 3), patch.object(os, 'getgroups', return_value=[1004]), patch.object(provenance, '_credentials') as read:
            with self.assertRaises(PermissionError):
                provenance._self_credentials(time.monotonic() + 5)
        read.assert_not_called()


class ClientObservationTests(unittest.TestCase):
    def setUp(self):
        self.clients = client_module.Clients()
        self.addCleanup(self.clients.close)

    def test_legacy_record_schema_stays_unchanged(self):
        command = [sys.executable, '-I', '-S', '-c', "print('ok')"]
        code, stdout, stderr = self.clients.run(command, time.monotonic() + 3)
        row = self.clients.records[-1]
        self.assertEqual((code, stdout, stderr), (0, b'ok\n', b''))
        self.assertEqual(set(row), {'command', 'pid', 'stdout_bytes', 'stderr_bytes', 'waited', 'cleanup', 'wall_seconds', 'returncode'})
        self.assertEqual((row['command'], row['returncode'], row['stdout_bytes'], row['stderr_bytes']), (command, 0, 3, 0))
        self.assertTrue(row['cleanup']['confirmed_absent'])

    def test_immediate_exit_observed_before_reap_and_true_eof(self):
        phases = []
        def observe(event):
            phases.append(event['phase'])
            self.assertEqual(ipc.process_identity(event['pid'])['start'], event['identity']['start'])
            self.assertIn('Uid:', ipc.pseudo(Path('/proc') / str(event['pid']) / 'status'))
            event['descendants'].clear()  # caller got copies, not known's live dictionaries
        self.clients.run([sys.executable, '-I', '-S', '-c', 'pass'], time.monotonic() + 3, observe=observe)
        row = self.clients.records[-1]
        self.assertIn('spawn', phases)
        self.assertIn('poll', phases)
        self.assertIn('pre_reap', phases)
        self.assertEqual(row['stream_states'], {'stdout': 'eof', 'stderr': 'eof'})
        self.assertEqual(set(self.clients.known), {row['pid']})

    def test_observer_failures_all_points_clean_up(self):
        for point in ('spawn', 'poll', 'pre_reap'):
            with self.subTest(point=point):
                def observe(event):
                    if event['phase'] == point:
                        raise ValueError('synthetic observer failure')
                code = 'import time;time.sleep(10)' if point != 'pre_reap' else 'pass'
                with self.assertRaises(client_module.ClientError) as caught:
                    self.clients.run([sys.executable, '-I', '-S', '-c', code], time.monotonic() + 3, observe=observe)
                self.assertTrue(caught.exception.record['cleanup']['confirmed_absent'])
                self.assertEqual(client_module.children(time.monotonic() + 1), {})

    def test_stream_cap_records_terminal_reason(self):
        with self.assertRaises(client_module.ClientError) as caught:
            self.clients.run([sys.executable, '-I', '-S', '-c', "print('x'*1000)"], time.monotonic() + 3, cap=20, observe=lambda event: None)
        self.assertEqual(caught.exception.record['stream_states']['stdout'], 'cap')
        self.assertTrue(caught.exception.record['cleanup']['confirmed_absent'])

    def test_held_pipes_report_would_block_without_legacy_refusal(self):
        code = 'import os,time;pid=os.fork();time.sleep(10) if pid==0 else None'
        self.clients.run([sys.executable, '-I', '-S', '-c', code], time.monotonic() + 3, observe=lambda event: None)
        row = self.clients.records[-1]
        self.assertEqual(row['stream_states'], {'stdout': 'would_block', 'stderr': 'would_block'})
        self.assertTrue(row['cleanup']['confirmed_absent'])
        self.assertEqual(len(self.clients.known), 2)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        Path('runs').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='runs')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).absolute()

    def test_exclusive_publication_and_caps(self):
        with patch.object(c, 'EVIDENCE', self.root):
            publisher = provenance._Publisher(time.monotonic() + 5)
            publisher.write('consumed', b'one attempt; no retry\n')
            self.assertEqual(stat.S_IMODE((self.root / 'consumed').stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                publisher.write('consumed', b'never overwrite')
            with patch.object(c, 'EVIDENCE_BYTES', publisher.total + 1):
                with self.assertRaisesRegex(ValueError, 'evidence cap'):
                    publisher.write('overflow', b'xx')
            self.assertFalse((self.root / 'overflow').exists())

    def test_source_map_exact_and_mismatch(self):
        (self.root / 'rwsp').mkdir()
        (self.root / 'tests').mkdir()
        (self.root / 'rwsp/a.py').write_bytes(b'# synthetic\n')
        expected = {'rwsp/a.py': {'sha256': provenance.p.sha(b'# synthetic\n'), 'size_bytes': 12}}
        with patch.object(c, 'ROOT', self.root):
            self.assertEqual(provenance._source_files(expected, time.monotonic() + 5), provenance.p.sha(canonical_json(expected)))
            (self.root / 'tests/extra.py').touch()
            with self.assertRaisesRegex(ValueError, 'coverage'):
                provenance._source_files(expected, time.monotonic() + 5)


class ControllerBoundaryTests(unittest.TestCase):
    def fixture(self):
        admission = {'attempt': c.ATTEMPT, 'source_sha256': 'synthetic',
                     'protocol_sha256': 'synthetic-protocol', 'execution_head': 'synthetic-head'}
        report = {'status': 'complete', 'file_contents_read': False, 'link_targets_read': False,
                  'atomic_snapshot': False, 'rows': []}
        value = {'admission': admission, 'pid': 100, 'start': 101, 'report': report,
                 'worker_wall_seconds': 0.1, 'worker_cpu_seconds': 0.01}
        record = {'pid': 100, 'worker_identity': {'pid': 100, 'start': 101},
                  'stream_states': {'stdout': 'eof', 'stderr': 'eof'},
                  'cleanup': {'confirmed_absent': True}}
        known = {100: {'start': 101}}
        return admission, value, record, known

    def test_report_provenance_and_incomplete_exit(self):
        admission, value, record, known = self.fixture()
        self.assertEqual(controller._result(0, canonical_json(value), b'', record, known, admission), value)
        value['report']['status'] = 'incomplete'
        self.assertEqual(controller._result(1, canonical_json(value), b'', record, known, admission), value)
        with self.assertRaisesRegex(ValueError, 'schema or exit'):
            controller._result(0, canonical_json(value), b'', record, known, admission)

    def test_malformed_or_wrong_pid_and_admission_refuse(self):
        admission, value, record, known = self.fixture()
        for payload in (b'{}', canonical_json(value) + b'\n{}', b'[]'):
            with self.subTest(payload=payload[:5]), self.assertRaises((ValueError, KeyError)):
                controller._result(0, payload, b'', record, known, admission)
        for key in ('pid', 'start', 'admission'):
            changed = dict(value)
            changed[key] = None
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'provenance'):
                controller._result(0, canonical_json(changed), b'', record, known, admission)

    def test_held_pipe_descendant_and_missing_absence_refuse(self):
        admission, value, record, known = self.fixture()
        record['stream_states']['stderr'] = 'would_block'
        with self.assertRaisesRegex(ValueError, 'held or not closed'):
            controller._result(0, canonical_json(value), b'', record, known, admission)
        record['stream_states']['stderr'] = 'eof'
        known[102] = {'start': 103}
        with self.assertRaisesRegex(ValueError, 'descendant history'):
            controller._result(0, canonical_json(value), b'', record, known, admission)
        del known[102]
        record['cleanup']['confirmed_absent'] = False
        with self.assertRaisesRegex(ValueError, 'absence'):
            controller._result(0, canonical_json(value), b'', record, known, admission)

    def test_per_stream_caps_enforced_before_parse(self):
        admission, value, record, known = self.fixture()
        with patch.object(c, 'STDERR_BYTES', 1):
            with self.assertRaisesRegex(ValueError, 'per-stream cap'):
                controller._result(0, canonical_json(value), b'xx', record, known, admission)
        with patch.object(c, 'REPORT_BYTES', 1):
            with self.assertRaisesRegex(ValueError, 'per-stream cap'):
                controller._result(0, b'xx', b'', record, known, admission)

    def test_admission_failure_creates_no_attempt(self):
        with patch.object(controller, '_limits'), patch.object(controller, '_admission', side_effect=PermissionError), patch.object(controller.os, 'mkdir') as mkdir:
            self.assertEqual(controller.main(), 1)
        mkdir.assert_not_called()

    def test_frozen_contract_no_public_overrides(self):
        import inspect
        self.assertEqual(str(inspect.signature(controller.main)), '()')
        self.assertEqual(c.fixed_protocol()['roots'], [list(row) for row in c.ROOTS])
        self.assertFalse(c.fixed_protocol()['retry'])
        for worker, cpu in ((True, 60), (False, 80)):
            command = c.bootstrap(worker)
            self.assertEqual(command[:5], [str(c.PYTHON), '-I', '-B', '-S', '-c'])
            self.assertLess(command[-1].index('setrlimit'), command[-1].index('from rwsp'))
            self.assertIn(f'({cpu},{cpu})', command[-1])
            self.assertLess(command[-1].index('sys.pycache_prefix='), command[-1].index('from rwsp'))


class AdditionalInventoryTests(_InventoryFixture):
    def test_file_depth_limit_is_checked(self):
        (self.root / 'a').mkdir()
        (self.root / 'a/leaf').touch()
        with patch.object(c, 'MAX_DEPTH', 1):
            result = self.run_inventory()
        self.assertEqual(result['categories'], {'depth_cap': 1})

    def test_permission_failure_is_coverage_gap(self):
        with patch.object(inv.fs, 'open_absolute', side_effect=PermissionError):
            result = self.run_inventory()
        self.assertEqual(result['categories'], {'root_error': 1})
        self.assertEqual(result['status'], 'incomplete')

    def test_foreign_file_owner_is_distinct_from_name_policy(self):
        from types import SimpleNamespace
        (self.root / 'a.pem').touch()
        original = os.stat
        def foreign(path, *args, **kwargs):
            info = original(path, *args, **kwargs)
            if path != 'a.pem':
                return info
            names = ('st_dev', 'st_ino', 'st_mode', 'st_uid', 'st_gid', 'st_size', 'st_nlink', 'st_mtime_ns', 'st_ctime_ns')
            values = {name: getattr(info, name) for name in names}
            values['st_uid'] = 123456789
            return SimpleNamespace(**values)
        with patch.object(os, 'stat', side_effect=foreign):
            row = self.run_inventory()['rows'][0]
        self.assertEqual(row['categories'], ['name_policy', 'foreign_file_owner'])


class StreamEvidenceTests(unittest.TestCase):
    def test_error_terminal_and_prior_eof_preserved(self):
        from types import SimpleNamespace
        key = SimpleNamespace(data='stdout', fileobj=SimpleNamespace(fileno=lambda: 99))
        states = {'stdout': 'would_block'}
        client = client_module.Clients.__new__(client_module.Clients)
        with patch.object(os, 'read', side_effect=OSError):
            with self.assertRaises(OSError):
                client._read(key, {'stdout': bytearray()}, 10, states=states)
        self.assertEqual(states['stdout'], 'error')
        states['stdout'] = 'eof'
        with patch.object(os, 'read', side_effect=BlockingIOError):
            client._read(key, {'stdout': bytearray()}, 10, states=states)
        self.assertEqual(states['stdout'], 'eof')

    def test_fixed_bootstrap_child_limits_before_import(self):
        import ast
        for worker, cpu in ((True, 60), (False, 80)):
            command = c.bootstrap(worker)
            prefix = command[-1].split('from rwsp.', 1)[0]
            command[-1] = prefix + 'print((resource.getrlimit(resource.RLIMIT_AS),resource.getrlimit(resource.RLIMIT_CPU),resource.getrlimit(resource.RLIMIT_FSIZE),resource.getrlimit(resource.RLIMIT_CORE),os.umask(0o077)))'
            clients = client_module.Clients()
            try:
                code, stdout, _ = clients.run(command, time.monotonic() + 3)
            finally:
                clients.close()
            self.assertEqual(code, 0)
            self.assertEqual(ast.literal_eval(stdout.decode()), ((c.AS_BYTES,) * 2, (cpu,) * 2, (16777216,) * 2, (0, 0), 0o077))


class ControllerLifecycleTests(unittest.TestCase):
    def setUp(self):
        Path('runs').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='runs')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).absolute()
        (self.root / 'runs').mkdir()
        self.attempt = self.root / 'runs/attempt'
        self.admission, self.value, self.record, self.known = ControllerBoundaryTests().fixture()
        self.record.update(command=['synthetic'], waited=[])
        self.cleanups = []
        self.fail = False
        self.absence = True
        owner = self
        class FakeClients:
            def __init__(self):
                self.records = []
                self.known = owner.known
            def run(self, command, deadline, seconds, cap, *, observe):
                owner.assertIs(observe, provenance._observe)
                owner.assertEqual(cap, 9 * 1024**2)
                owner.assertGreater(seconds, 0)
                owner.assertLessEqual(seconds, 60)
                self.records.append(owner.record)
                if owner.fail:
                    raise client_module.ClientError('synthetic', owner.record)
                return 0, canonical_json(owner.value), b''
            def cleanup(self, deadline):
                owner.cleanups.append(deadline)
                return {'confirmed_absent': owner.absence, 'errors': [], 'waited': []}
            def close(self):
                pass
        patches = (patch.object(c, 'ROOT', self.root), patch.object(c, 'EVIDENCE', self.attempt),
                   patch.object(controller, '_limits'), patch.object(controller, '_admission', return_value=self.admission),
                   patch.object(controller, 'Clients', FakeClients))
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_success_consumes_exclusively_and_preserves_private_report(self):
        self.assertEqual(controller.main(), 0)
        final = provenance.strict_json((self.attempt / 'controller-final.json').read_bytes())
        self.assertEqual(final['status'], 'complete')
        self.assertIsNone(final['aggregate_cpu_seconds'])
        self.assertTrue((self.attempt / 'consumed').exists())
        self.assertEqual((self.attempt / 'report.json').read_bytes(), canonical_json(self.value))
        self.assertEqual(controller.main(), 1)
        self.assertEqual((self.attempt / 'report.json').read_bytes(), canonical_json(self.value))

    def test_client_failure_uses_shared_outer_reserve(self):
        self.fail = True
        before = time.monotonic()
        self.assertEqual(controller.main(), 1)
        self.assertEqual(len(self.cleanups), 1)
        self.assertGreaterEqual(self.cleanups[0], before + 70)
        self.assertLess(self.cleanups[0], before + 71)
        final = provenance.strict_json((self.attempt / 'controller-final.json').read_bytes())
        self.assertEqual(final['status'], 'failed')
        self.assertTrue(final['cleanup']['confirmed_absent'])
        self.assertIn('failed_client', final)
        self.assertFalse((self.attempt / 'report.json').exists())

    def test_ambiguous_cleanup_never_complete(self):
        self.absence = False
        self.assertEqual(controller.main(), 1)
        final = provenance.strict_json((self.attempt / 'controller-final.json').read_bytes())
        self.assertEqual(final['status'], 'cleanup_incomplete')


class ReviewConditionTests(_InventoryFixture):
    def test_unknown_policy_error_preserves_incomplete_evidence(self):
        (self.root / 'leaf').touch()
        with patch.object(inv.fs, 'relative', side_effect=ValueError('future refusal')):
            result = self.run_inventory()
        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['categories'], {'unknown_policy_error': 1})
        self.assertEqual(result['coverage_gaps'], 1)

    def test_original_policy_messages_are_exact(self):
        for path, message in (('', 'invalid runtime relative path'),
                              ('.env', 'unexpected secret-like or ignored runtime input')):
            with self.assertRaises(ValueError) as caught:
                inv.fs.relative(path)
            self.assertEqual(str(caught.exception), message)

    def test_envelope_overhead_retains_bounded_partial_summary(self):
        from rwsp.rocm_input_worker import _encode_report
        report = {'status': 'complete', 'stop': None, 'rows': [{'path': 'x' * 900}],
                  'coverage_gaps': 0, 'categories': {'name_policy': 1}}
        value = {'report': report, 'admission': {'source': 'synthetic'}}
        with patch.object(c, 'REPORT_BYTES', 400):
            payload = _encode_report(value)
        self.assertLessEqual(len(payload), 400)
        self.assertEqual(report['stop'], 'envelope_cap')
        self.assertEqual(report['status'], 'incomplete')
        self.assertEqual(report['omitted_rows'], 1)
        self.assertEqual(report['categories'], {'name_policy': 1})

    def test_real_toml_fixed_map_passes_admission(self):
        import json
        import tomllib
        from types import SimpleNamespace
        sources = {'rwsp/x.py': {'sha256': 'a' * 64, 'size_bytes': 1}}
        seals = {c.CODE_REVIEW: canonical_json({'status': 'GO', 'source_sha256': sources}),
                 c.DESIGN_REVIEW: canonical_json({'verdict': 'GO_WITH_CONDITIONS'}),
                 c.NEGATIVE_REVIEW: canonical_json({'status': 'GO'})}
        literal = '[diagnostic]\n' + ''.join(key + ' = ' + json.dumps(value) + '\n'
                                             for key, value in c.fixed_protocol().items())
        literal += '[sources."rwsp/x.py"]\nsha256 = "' + 'a' * 64 + '"\nsize_bytes = 1\n[reviews]\n'
        for key, path in (('code', c.CODE_REVIEW), ('design', c.DESIGN_REVIEW), ('negative', c.NEGATIVE_REVIEW)):
            literal += key + ' = "' + provenance.p.sha(seals[path]) + '"\n'
        protocol = literal.encode()
        self.assertEqual(tomllib.loads(literal)['diagnostic'], c.fixed_protocol())
        review = {'status': 'GO', 'protocol_sha256': provenance.p.sha(protocol)}
        source_sha = provenance.p.sha(canonical_json(sources))
        external = {'tracked_clean': True, 'execution_head': 'synthetic',
                    'protocol_sha256': provenance.p.sha(protocol), 'source_sha256': source_sha,
                    'protocol_review_sha256': provenance.p.sha(canonical_json(review))}
        files = {**seals, c.PROTOCOL: protocol, c.PROTOCOL_REVIEW: canonical_json(review),
                 c.EXTERNAL: canonical_json(external)}
        flags = SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)
        with patch.object(provenance, '_self_credentials'), patch.object(provenance, '_source_files', return_value=source_sha), patch.object(provenance.p, 'read', side_effect=lambda path, cap, deadline: files[path]), patch.object(provenance.identity, 'source_commit', return_value='synthetic'), patch.object(provenance.sys, 'executable', str(c.PYTHON)), patch.object(provenance.sys, 'flags', flags), patch.object(provenance.sys, 'argv', ['-c']), patch.object(provenance.sys, 'pycache_prefix', str(c.EVIDENCE / 'bytecode-disabled')), patch.object(provenance.sys, '_rwsp_input_started', time.monotonic(), create=True), patch.object(provenance.os.path, 'lexists', return_value=False):
            admitted = provenance._admission(time.monotonic() + 5)
        self.assertEqual(admitted['protocol_sha256'], provenance.p.sha(protocol))
        self.assertNotIn('image_id', c.fixed_protocol())


class CleanupReviewTests(unittest.TestCase):
    setUp = ControllerLifecycleTests.setUp

    def test_outer_cleanup_exception_publishes_incomplete_receipt(self):
        with patch.object(controller.Clients, 'cleanup', side_effect=TimeoutError):
            self.assertEqual(controller.main(), 1)
        final = provenance.strict_json((self.attempt / 'controller-final.json').read_bytes())
        self.assertEqual(final['status'], 'cleanup_incomplete')
        self.assertEqual(final['cleanup']['errors'], ['TimeoutError'])
        self.assertTrue((self.attempt / 'consumed').exists())
        self.assertIn('worker_wait_usage', final)
        self.assertNotIn('worker_wait_cpu_seconds', final)


if __name__ == '__main__':
    unittest.main()
