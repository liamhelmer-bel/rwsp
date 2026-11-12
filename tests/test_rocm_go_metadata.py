"""Synthetic adapter/controller integration. No real target or ancestor syscall."""
import copy
import hashlib
import json
import os
import time
import types
import unittest
from unittest.mock import patch, Mock

from rwsp import rocm_go_metadata_target as t
from rwsp import rocm_image_identity_target as old
from rwsp import rocm_go_metadata as controller
from rwsp import rocm_go_metadata_worker as worker
from rwsp import rocm_go_metadata_admission as admission
from rwsp import rocm_go_metadata_contract as c
from tests.test_rocm_image_identity import _Fixture
from tests.test_rocm_go_buildinfo import elf, buildinfo


class GoTargetTests(unittest.TestCase):
    def fixture(self, absent=False):
        fixture = _Fixture()
        fixture.payload = bytes(elf(buildinfo(b'path\tPRIVATE\nbuild\tGOOS=linux\n'), absent=absent))
        for name in ('podman', 'crun'):
            fixture.nodes[name].st_size = len(fixture.payload)
        return fixture

    def run_fixture(self, fixture, digest=None):
        pins = ((len(fixture.payload), digest or hashlib.sha256(fixture.payload).hexdigest()),) * 2
        adapter = fixture.adapter()
        with patch.object(t, 'os', adapter), patch.object(old, 'os', adapter), patch.object(t, '_PINS', pins):
            result = t._Target(time.monotonic() + 10).run()
        self.assertFalse(fixture.fds)
        self.assertNotIn('PRIVATE', json.dumps(result))
        return result

    def test_exact_success_counts_and_two_scoped_rows(self):
        fixture = self.fixture()
        result = self.run_fixture(fixture)
        self.assertTrue(controller._report_valid(result))
        self.assertEqual(result['status'], 'complete')
        self.assertEqual((result['target_opens'], result['target_stats'], result['sentinel_requests']), (6, 24, 2))
        self.assertEqual(result['bytes_read'], len(fixture.payload) * 2)
        self.assertEqual([row['role'] for row in result['rows']], [0, 1])
        self.assertTrue(all(row['parser_status'] == 'metadata_present' for row in result['rows']))
        reads = [row for row in fixture.trace if row[0] == 'read']
        self.assertEqual([row[2] for row in reads], [len(fixture.payload), 1] * 2)
        self.assertEqual([row[1] for row in fixture.trace if row[0] == 'open'], ['/', 'opt', 'podman5', 'bin', 'podman', 'crun'])
        negative = self.run_fixture(self.fixture(True))
        self.assertEqual(negative['status'], 'complete')
        self.assertEqual([row['parser_status'] for row in negative['rows']], ['section_absent'] * 2)

    def test_same_hashed_buffer_only_after_stability(self):
        fixture = self.fixture()
        real_parse = t.parse_go_buildinfo
        seen = []
        def parser(view, role):
            self.assertIsInstance(view.obj, bytearray)
            self.assertEqual(hashlib.sha256(view).hexdigest(), hashlib.sha256(fixture.payload).hexdigest())
            self.assertEqual(fixture.trace[-1][0], 'stat')
            seen.append(view.obj)
            return real_parse(view, role)
        with patch.object(t, 'parse_go_buildinfo', parser):
            self.assertEqual(self.run_fixture(fixture)['status'], 'complete')
        self.assertEqual(len(seen), 2)
        self.assertIsNot(seen[0], seen[1])
        with patch.object(t, 'parse_go_buildinfo', side_effect=AssertionError('PARSE_BEFORE_HASH')):
            result = self.run_fixture(self.fixture(), '0' * 64)
        self.assertEqual(result['reason'], 'HASH')
        self.assertEqual(result['rows'], [])

    def test_short_reads_eintr_and_chunk_cap(self):
        fixture = self.fixture()
        fixture.short, fixture.interrupt = 7, 3
        self.assertEqual(self.run_fixture(fixture)['status'], 'complete')
        self.assertTrue(all(row[2] <= 65536 for row in fixture.trace if row[0] == 'read'))

    def test_size_ownership_type_and_truncation(self):
        for mutation, reason in ((lambda f: setattr(f.nodes['podman'], 'st_size', 1), 'SIZE'),
                                 (lambda f: setattr(f.nodes['podman'], 'st_uid', 99), 'OWNERSHIP'),
                                 (lambda f: setattr(f.nodes['opt'], 'st_mode', 0o40777), 'OWNERSHIP'),
                                 (lambda f: setattr(f.nodes['podman'], 'st_mode', 0o10644), 'TYPE'),
                                 (lambda f: setattr(f, 'empty', True), 'TRUNCATED'),
                                 (lambda f: setattr(f, 'grew', True), 'GREW')):
            fixture = self.fixture(); mutation(fixture)
            result = self.run_fixture(fixture)
            self.assertEqual(result['reason'], reason)
            self.assertEqual(result['rows'], [])

    def test_stability_and_partial_row_rejection(self):
        for target, reason in (('podman', 'FILE_CHANGED'), ('opt', 'ANCESTOR_CHANGED')):
            fixture = self.fixture()
            def mutate(f, target=target):
                if target == 'podman':
                    f.fds[25][1].st_size += 1
                else:
                    f.fds[22][1].st_mtime_ns += 1
            fixture.post = mutate
            self.assertEqual(self.run_fixture(fixture)['reason'], reason)
        fixture = self.fixture()
        fixture.nodes['crun'].st_uid = 99
        result = self.run_fixture(fixture)
        self.assertEqual(result['observations'][0]['state'], 'complete')
        self.assertEqual(result['rows'], [])

    def test_cleanup_preserves_first_refusal(self):
        fixture = self.fixture()
        original = fixture.close
        def close(fd):
            original(fd)
            raise OSError('PRIVATE_CLOSE_ERROR')
        fixture.close = close
        result = self.run_fixture(fixture, '0' * 64)
        self.assertEqual(result['reason'], 'HASH')
        self.assertEqual(result['cleanup_failures'], ['TARGET_CLOSE'] + ['ANCESTOR_CLOSE'] * 4)
        result = self.run_fixture(self._close_failure_fixture())
        self.assertEqual(result['reason'], 'CLEANUP')
        self.assertEqual(result['rows'], [])

    def _close_failure_fixture(self):
        fixture = self.fixture()
        original = fixture.close
        def close(fd):
            original(fd)
            raise OSError('PRIVATE')
        fixture.close = close
        return fixture

    def test_deadline_and_caps_before_syscalls(self):
        target = t._Target(time.monotonic() - 1)
        with patch.object(old, 'os', self.fixture().adapter()):
            self.assertEqual(target.run()['reason'], 'DEADLINE')
        fixture = self.fixture()
        with patch.object(old, 'os', fixture.adapter()):
            target = t._Target(time.monotonic() + 10)
            target.opens = 6
            with self.assertRaisesRegex(old._Refusal, 'OPEN_CAP'): target._open('/', 0)
            target.stats = 32
            with self.assertRaisesRegex(old._Refusal, 'STAT_CAP'): target._stat(1)
        self.assertFalse(fixture.trace)


class ControllerTests(unittest.TestCase):
    def test_contract_bootstrap_and_no_runtime_grant(self):
        with patch.object(c.Path, 'exists', side_effect=AssertionError('contract filesystem access')), \
             patch.object(c.Path, 'stat', side_effect=AssertionError('contract filesystem access')), \
             patch.object(c.Path, 'read_bytes', side_effect=AssertionError('contract filesystem access')):
            argv = c.bootstrap(True)
            table = c.fixed_protocol()
        self.assertEqual(argv[1:5], ['-I', '-B', '-S', '-c'])
        self.assertIn('RLIMIT_NOFILE,(32,32)', argv[-1])
        self.assertEqual(c.GROUPS, [1002, 1004, 1005])
        self.assertEqual(c.EVIDENCE_BYTES, 256 * 1024)
        self.assertEqual(c.TOTAL_BYTES, 50252592)
        self.assertIn('rocm_go_metadata_worker', argv[-1])
        self.assertEqual(str(c.ROOT), '/home/openclaw/repos/rwsp-phase4-rocm-image-go-buildinfo-v1')
        for field in ('execute_target', 'network', 'retry'):
            self.assertIs(table[field], False)

    def test_exact_inherited_credentials_refuse_without_migration(self):
        with patch.object(admission.os, 'getresuid', return_value=(1001,) * 3), \
             patch.object(admission.os, 'getresgid', return_value=(1004,) * 3), \
             patch.object(admission.os, 'getgroups', return_value=[1002, 1004]), \
             patch.object(admission, '_credentials') as probe:
            with self.assertRaisesRegex(PermissionError, 'CREDENTIAL_MISMATCH'):
                admission._self_credentials(time.monotonic() + 10)
            probe.assert_not_called()

    def test_worker_release_shrink_only(self):
        now = time.monotonic()
        with patch.object(worker.p, 'private'), patch.object(worker.p, 'read') as read:
            read.return_value = controller.canonical_json({'source_admission': {}, 'main_deadline': now + 2})
            self.assertEqual(worker._released_deadline({}, now + 3), now + 2)
            for deadline in (now - 1, now + 4, True, float('inf')):
                read.return_value = controller.canonical_json({'source_admission': {}, 'main_deadline': deadline}) if deadline != float('inf') else b'{"source_admission":{},"main_deadline":1e999}'
                with self.assertRaises(ValueError): worker._released_deadline({}, now + 3)

    def test_capture_identity_cleanup_and_schema_refusals(self):
        record = {'pid': 7, 'worker_identity': {'start': 8}, 'stream_states': {'stdout': 'eof', 'stderr': 'eof'}, 'cleanup': {'confirmed_absent': True}}
        known = {7: {'start': 8}}
        base = GoTargetTests().run_fixture(GoTargetTests().fixture())
        value = {'admission': {}, 'pid': 7, 'start': 8, 'report': base, 'worker_wall_seconds': 0.1,
                 'worker_cpu_seconds': 0.1, 'post_admission': True,
                 'worker_accounting_scope': 'bootstrap after initial stdlib imports through postadmission; output serialization/write excluded'}
        encoded = controller.canonical_json(value)
        self.assertEqual(controller._result(0, encoded, b'', record, known, {}), value)
        for mutation in ('stream', 'cleanup', 'identity', 'private', 'post', 'cap', 'exit'):
            rec, val = copy.deepcopy(record), copy.deepcopy(value)
            code, out = 0, encoded
            if mutation == 'stream': rec['stream_states']['stdout'] = 'held'
            elif mutation == 'cleanup': rec['cleanup']['confirmed_absent'] = False
            elif mutation == 'identity': rec['worker_identity']['start'] = 9
            elif mutation == 'private': val['report']['rows'][0]['private'] = 'PRIVATE'
            elif mutation == 'post': val['post_admission'] = False
            elif mutation == 'cap': out = b'x' * (c.REPORT_BYTES + 1)
            else: code = 1
            if mutation in ('private', 'post'): out = controller.canonical_json(val)
            with self.assertRaises((ValueError, KeyError)):
                controller._result(code, out, b'', rec, known, {})

    def test_postcheck_refusal_clears_selected_rows(self):
        # Run zero-argument controller through accepted Clients seam with only mocks.
        final_writes = {}
        pub = Mock()
        pub.write.side_effect = lambda name, data: final_writes.setdefault(name, data)
        client = Mock()
        client.records = [{'pid': 7, 'waited': {}, 'cleanup': {'confirmed_absent': True}}]
        client.known = {}
        client.run.return_value = (0, b'PRIVATE_PAYLOAD', b'PRIVATE_STDERR')
        client.cleanup.return_value = {'confirmed_absent': True}
        result = {'worker_cpu_seconds': 0.1, 'worker_wall_seconds': 0.1,
                  'worker_accounting_scope': 'scope', 'post_admission': True,
                  'report': {'reason': 'NONE', 'observations': [], 'cleanup_failures': [],
                             'attempted': 2, 'not_attempted': 0, 'target_opens': 6,
                             'target_stats': 24, 'bytes_read': 50252592, 'sentinel_requests': 2}}
        with patch.object(controller, '_limits'), patch.object(controller, '_admission', side_effect=[{}, ValueError('PRIVATE')]), \
             patch.object(controller.p.fs, 'open_absolute') as directory, patch.object(controller.os, 'mkdir'), \
             patch.object(controller, '_Publisher', return_value=pub), patch.object(controller, 'Clients', return_value=client), \
             patch.object(controller, '_result', return_value=result):
            directory.return_value.__enter__.return_value = 8
            self.assertEqual(controller.main(), 1)
        self.assertNotIn('report.json', final_writes)
        final = json.loads(final_writes['controller-final.json'])
        self.assertEqual(final['first_failure'], 'CONTROLLER_SOURCE_POST_ADMISSION_FAILURE')
        self.assertNotIn('PRIVATE', json.dumps(final))


class CaptureTests(unittest.TestCase):
    def test_stream_caps_eof_and_error(self):
        from rwsp import rocm_go_metadata_capture as capture
        client = object.__new__(capture._Clients)
        key = types.SimpleNamespace(data='stdout', fileobj=types.SimpleNamespace(fileno=lambda: 9))
        states = {'stdout': 'error', 'stderr': 'error'}
        streams = {'stdout': bytearray(b'x' * 65536), 'stderr': bytearray()}
        with patch.object(capture.os, 'read', return_value=b'') as read:
            self.assertFalse(client._read(key, streams, 131072, states=states))
            read.assert_called_once_with(9, 1)
        self.assertEqual(states['stdout'], 'eof')
        states['stdout'] = 'error'
        with patch.object(capture.os, 'read', return_value=b'x'):
            with self.assertRaisesRegex(ValueError, 'CAPTURE_CAP'):
                client._read(key, streams, 131072, states=states)
        self.assertEqual(len(streams['stdout']), 65536)
        self.assertEqual(states['stdout'], 'cap')
        with patch.object(capture.os, 'read', side_effect=BlockingIOError):
            self.assertTrue(client._read(key, streams, 131072, states=states))
        self.assertEqual(states['stdout'], 'would_block')

    def test_cleanup_failure_is_not_complete_and_first_error_retained(self):
        client = Mock(records=[])
        client.cleanup.return_value = {'confirmed_absent': False}
        client.close.side_effect = OSError('PRIVATE')
        final = {'cleanup_failures': [], 'status': 'complete', 'first_failure': 'HASH'}
        controller._cleanup_clients(client, final, time.monotonic() + 5)
        self.assertEqual(final['status'], 'cleanup_incomplete')
        self.assertEqual(final['first_failure'], 'HASH')
        self.assertEqual(final['cleanup_failures'], ['ABSENCE_UNPROVEN', 'CLOSE_FAILURE'])

    def test_explicit_worker_row_and_report_caps(self):
        with self.assertRaisesRegex(ValueError, 'ROW_CAP'):
            worker._encode_report({'report': {'rows': [{'synthetic': 'x' * 16384}]}})
        with self.assertRaisesRegex(ValueError, 'REPORT_CAP'):
            worker._encode_report({'report': {'rows': []}, 'synthetic': 'x' * 32768})
