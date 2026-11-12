"""Synthetic-only target syscall recorder; no production target is ever opened."""
import ast
import hashlib
import inspect
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import types
import unittest
from unittest.mock import patch

from rwsp import rocm_image_identity_contract as c
from rwsp import rocm_image_identity_target as t
from rwsp import rocm_image_identity as controller
from rwsp import rocm_image_identity_worker as worker


class _Fixture:
    def __init__(self):
        self.trace = []
        self.payload = b'\x7fELFPRIVATE_PAYLOAD_MARKER'
        self.offset = {}
        self.nodes = {name: self.info(index, name in ('/', 'opt', 'podman5', 'bin'))
                      for index, name in enumerate(('/', 'opt', 'podman5', 'bin', 'podman', 'crun'))}
        self.fds = {}
        self.next = 20
        self.short = None
        self.interrupt = 0
        self.empty = False
        self.grew = False
        self.post = None
        self.post_name = 'podman'

    def info(self, index, directory):
        return types.SimpleNamespace(st_mode=(stat.S_IFDIR | 0o755) if directory else (stat.S_IFREG | 0o755),
                                     st_uid=0, st_gid=1004, st_dev=1, st_ino=index + 1,
                                     st_nlink=1, st_size=4096 if directory else len(self.payload),
                                     st_mtime_ns=1, st_ctime_ns=1)

    def open(self, name, flags, *, dir_fd=None):
        self.trace.append(('open', name, flags, dir_fd))
        if name not in self.nodes:
            raise AssertionError('HOST_ACCESS')
        node = self.nodes[name]
        if stat.S_ISLNK(node.st_mode):
            raise OSError('PRIVATE_PAYLOAD_MARKER')
        self.next += 1
        self.fds[self.next] = (name, types.SimpleNamespace(**vars(node)))
        self.offset[self.next] = 0
        return self.next

    def fstat(self, fd):
        self.trace.append(('fstat', fd))
        return self.fds[fd][1]

    def named_stat(self, name, *, dir_fd, follow_symlinks):
        self.trace.append(('stat', name, dir_fd, follow_symlinks))
        if follow_symlinks or name not in self.nodes:
            raise AssertionError('HOST_ACCESS')
        return self.nodes[name]

    def read(self, fd, size):
        self.trace.append(('read', fd, size))
        if self.interrupt:
            self.interrupt -= 1
            raise InterruptedError()
        if self.empty:
            return b''
        start = self.offset[fd]
        size = min(size, self.short) if self.short else size
        data = self.payload[start:start + size]
        self.offset[fd] += len(data)
        if not data:
            if self.post and self.fds[fd][0] == self.post_name:
                self.post(self)
                self.post = None
            return b'x' if self.grew else b''
        return data

    def close(self, fd):
        self.trace.append(('close', fd))
        del self.fds[fd]

    def adapter(self):
        values = {key: getattr(os, key) for key in ('O_RDONLY', 'O_DIRECTORY', 'O_NOFOLLOW', 'O_CLOEXEC', 'O_NONBLOCK')}
        values.update(open=self.open, fstat=self.fstat, stat=self.named_stat, read=self.read, close=self.close)
        return types.SimpleNamespace(**values)


class IdentityTargetTests(unittest.TestCase):
    def run_fixture(self, fixture):
        # A private module-local seam: production has no callable or root argument.
        with patch.object(t, 'os', fixture.adapter()):
            result = t._Target(time.monotonic() + 10).run()
        self.assertFalse(fixture.fds)
        encoded = json.dumps(result).encode()
        self.assertNotIn(b'PRIVATE_PAYLOAD_MARKER', encoded)
        return result

    def test_exact_syscall_trace(self):
        fixture = _Fixture()
        result = self.run_fixture(fixture)
        self.assertTrue(controller._report_valid(result))
        self.assertEqual(result['status'], 'complete')
        self.assertEqual((result['target_opens'], result['target_stats']), (6, 24))
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        leaf = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        expected = []
        for index, name in enumerate(('/', 'opt', 'podman5', 'bin')):
            expected.extend([('open', name, flags, None if index == 0 else 20 + index), ('fstat', 21 + index)])
        for index, name in enumerate(('podman', 'crun')):
            fd = 25 + index
            expected.extend([('open', name, leaf, 24), ('fstat', fd), ('read', fd, 4),
                             ('read', fd, len(fixture.payload) - 4), ('read', fd, 1), ('fstat', fd)])
            expected.extend(('fstat', parent) for parent in range(21, 25))
            expected.extend([('stat', 'opt', 21, False), ('stat', 'podman5', 22, False),
                             ('stat', 'bin', 23, False), ('stat', name, 24, False), ('close', fd)])
        expected.extend(('close', fd) for fd in (24, 23, 22, 21))
        self.assertEqual(fixture.trace, expected)
        self.assertEqual(result['rows'][0]['sha256'], hashlib.sha256(fixture.payload).hexdigest())

    def test_pre_syscall_counter_refusals(self):
        fixture = _Fixture()
        with patch.object(t, 'os', fixture.adapter()):
            adapter = t._Target(time.monotonic() + 10)
            adapter.opens = 6
            with self.assertRaisesRegex(t._Refusal, 'OPEN_CAP'):
                adapter._open('/', 0)
            adapter.stats = 32
            with self.assertRaisesRegex(t._Refusal, 'STAT_CAP'):
                adapter._stat(123)
        self.assertEqual(fixture.trace, [])

    def test_short_reads_and_eintr(self):
        fixture = _Fixture()
        fixture.short, fixture.interrupt = 1, 3
        self.assertEqual(self.run_fixture(fixture)['status'], 'complete')

    def test_four_byte_elf_accepted_as_identity_only(self):
        fixture = _Fixture()
        fixture.payload = b'\x7fELF'
        for name in ('podman', 'crun'):
            fixture.nodes[name].st_size = 4
        result = self.run_fixture(fixture)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['rows'][0]['bytes'], 4)

    def test_truncated_nonelf_growth(self):
        for mode, reason in (('empty', 'TRUNCATED'), ('grew', 'GREW'), ('nonelf', 'ELF')):
            with self.subTest(mode=mode):
                fixture = _Fixture()
                if mode == 'nonelf':
                    fixture.payload = b'NOPE'
                else:
                    setattr(fixture, mode, True)
                result = self.run_fixture(fixture)
                self.assertEqual(result['reason'], reason)
                self.assertEqual(result['rows'], [])

    def test_partial_truncation(self):
        fixture = _Fixture()
        fixture.nodes['podman'].st_size += 1
        self.assertEqual(self.run_fixture(fixture)['reason'], 'TRUNCATED')

    def test_unsafe_policy_refuses_before_bytes(self):
        for name, field, value in (('opt', 'st_uid', 2000), ('bin', 'st_mode', stat.S_IFDIR | 0o775),
                                   ('podman', 'st_mode', stat.S_IFREG | 0o757)):
            fixture = _Fixture()
            setattr(fixture.nodes[name], field, value)
            self.assertEqual(self.run_fixture(fixture)['reason'], 'OWNERSHIP')
            self.assertFalse(any(row[0] == 'read' for row in fixture.trace))

    def test_special_bits_and_nlink_observed(self):
        fixture = _Fixture()
        fixture.nodes['podman'].st_mode |= 0o7000
        fixture.nodes['podman'].st_nlink = 3
        result = self.run_fixture(fixture)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['rows'][0]['before']['nlink'], 3)

    def test_symlink_each_component(self):
        for name in ('/', 'opt', 'podman5', 'bin', 'podman', 'crun'):
            fixture = _Fixture()
            fixture.nodes[name].st_mode = stat.S_IFLNK | 0o777
            result = self.run_fixture(fixture)
            self.assertEqual(result['status'], 'incomplete')
            self.assertEqual(result['rows'], [])

    def test_rename_and_symlink_swap_each_component(self):
        for name in ('opt', 'podman5', 'bin', 'podman', 'crun'):
            for symlink in (False, True):
                fixture = _Fixture()
                def swap(value, name=name, symlink=symlink):
                    node = types.SimpleNamespace(**vars(value.nodes[name]))
                    node.st_ino += 100
                    if symlink:
                        node.st_mode = stat.S_IFLNK | 0o777
                    value.nodes[name] = node
                fixture.post = swap
                fixture.post_name = 'crun' if name == 'crun' else 'podman'
                result = self.run_fixture(fixture)
                self.assertEqual(result['reason'], 'NAME_CHANGED')
                self.assertEqual(result['rows'], [])

    def test_nonregular_nonblocking(self):
        for kind in (stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFDIR):
            fixture = _Fixture()
            fixture.nodes['podman'].st_mode = kind | 0o755
            self.assertEqual(self.run_fixture(fixture)['reason'], 'TYPE')
            call = [row for row in fixture.trace if row[:2] == ('open', 'podman')][0]
            self.assertTrue(call[2] & os.O_NONBLOCK)
            self.assertFalse(any(row[0] == 'read' for row in fixture.trace))

    def test_changed_descriptor_and_ancestor(self):
        for name in ('/', 'opt', 'podman5', 'bin', 'podman'):
            fixture = _Fixture()
            def change(value, name=name):
                for actual, node in value.fds.values():
                    if actual == name:
                        node.st_ctime_ns += 1
            fixture.post = change
            self.assertEqual(self.run_fixture(fixture)['reason'],
                             'FILE_CHANGED' if name == 'podman' else 'ANCESTOR_CHANGED')

    def test_size_and_deadline_caps(self):
        for size in (0, 3, 128 * 1024**2 + 1):
            fixture = _Fixture()
            fixture.nodes['podman'].st_size = size
            self.assertEqual(self.run_fixture(fixture)['reason'], 'SIZE')
        fixture = _Fixture()
        with patch.object(t, 'os', fixture.adapter()):
            result = t._Target(time.monotonic() - 1).run()
        self.assertEqual(result['reason'], 'DEADLINE')
        self.assertEqual(fixture.trace, [])

    def test_aggregate_cap_pre_read(self):
        fixture = _Fixture()
        with patch.object(t, 'os', fixture.adapter()):
            adapter = t._Target(time.monotonic() + 10)
            adapter.bytes = 256 * 1024**2
            result = adapter.run()
        self.assertEqual(result['reason'], 'BYTE_CAP')
        self.assertFalse(any(row[0] == 'read' for row in fixture.trace))

    def test_eintr_deadline(self):
        fixture = _Fixture()
        fixture.interrupt = 100
        ticks = iter(range(100))
        with patch.object(t, 'os', fixture.adapter()), patch.object(t.time, 'monotonic', side_effect=lambda: next(ticks)):
            result = t._Target(30).run()
        self.assertEqual(result['reason'], 'DEADLINE')
        self.assertFalse(fixture.fds)


class IdentityContractTests(unittest.TestCase):
    def test_literal_contract_and_no_public_injection(self):
        original = c.fixed_protocol()
        with patch.dict(os.environ, {'RWSP_ROOT': '/forbidden', 'RWSP_TARGET': '/forbidden', 'UID': '0'}):
            self.assertEqual(c.fixed_protocol(), original)
        self.assertEqual(c.TARGETS, ('/opt/podman5/bin/podman', '/opt/podman5/bin/crun'))
        self.assertEqual(str(inspect.signature(controller.main)), '()')
        self.assertEqual(str(inspect.signature(worker.main)), '()')
        changed = c.fixed_protocol()
        changed['targets'][0] = '/forbidden'
        self.assertEqual(c.fixed_protocol(), original)
        self.assertNotIn(None, original.values())

    def test_report_cap(self):
        with self.assertRaises(ValueError):
            worker._encode_report({'x': 'x' * 65536})

    def test_client_result_requires_eof_reap_and_bounded_streams(self):
        record = {'pid': 20, 'worker_identity': {'start': 1},
                  'stream_states': {'stdout': 'eof', 'stderr': 'eof'},
                  'cleanup': {'confirmed_absent': True}}
        value = {'admission': {}, 'pid': 20, 'start': 1,
                 'report': {'status': 'incomplete', 'reason': 'IO', 'rows': [], 'attempted': 0,
                            'not_attempted': 2, 'target_opens': 0, 'target_stats': 0,
                            'bytes_read': 0, 'sentinel_requests': 0,
                            'atomic_snapshot': False, 'atime_may_change': True,
                            'cleanup_failures': [], 'observations': t._Target(time.monotonic()+10).observations},
                 'worker_wall_seconds': 1, 'worker_cpu_seconds': 0, 'post_admission': True,
                 'worker_accounting_scope': 'bootstrap after initial stdlib imports through postadmission; output serialization/write excluded'}
        from rwsp.targets import canonical_json
        payload = canonical_json(value)
        known = {20: {'start': 1}}
        self.assertEqual(controller._result(1, payload, b'', record, known, {}), value)
        for mutation in ('eof', 'absence', 'descendant', 'stream'):
            with self.subTest(mutation=mutation):
                bad = json.loads(json.dumps(record))
                more = dict(known)
                stderr = b''
                if mutation == 'eof':
                    bad['stream_states']['stdout'] = 'would_block'
                if mutation == 'absence':
                    bad['cleanup']['confirmed_absent'] = False
                if mutation == 'descendant':
                    more[21] = {'start': 1}
                if mutation == 'stream':
                    stderr = b'x' * 65537
                with self.assertRaises(ValueError):
                    controller._result(1, payload, stderr, bad, more, {})

class IdentityAdmissionTests(unittest.TestCase):
    def test_protocol_override_refuses_without_target_io(self):
        from rwsp import rocm_image_identity_admission as admission
        fake_sys = types.SimpleNamespace(executable=str(c.PYTHON), argv=['-c'],
            flags=types.SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True),
            pycache_prefix=str(c.EVIDENCE / 'bytecode-disabled'), _rwsp_identity_started=time.monotonic())
        for text in (b'[identity]\ntargets=["/forbidden"]\n', b'[identity]\nuid=0\n'):
            with patch.object(admission, 'sys', fake_sys), patch.object(admission, '_self_credentials'), \
                 patch.object(admission.os.path, 'lexists', return_value=False), \
                 patch.object(admission.p, 'read', return_value=text), \
                 patch.object(t.os, 'open', side_effect=AssertionError('HOST_ACCESS')):
                with self.assertRaises(ValueError):
                    admission._admission(time.monotonic() + 10)

    def test_argv_override_refuses_before_admission_reads(self):
        from rwsp import rocm_image_identity_admission as admission
        with patch.object(admission, '_self_credentials'), patch.object(admission.p, 'read') as read:
            with self.assertRaises(PermissionError):
                admission._admission(time.monotonic() + 10)
            read.assert_not_called()

    def test_group_mismatch_refuses_without_mutation(self):
        from rwsp import rocm_image_identity_admission as admission
        with patch.object(admission.os, 'getresuid', return_value=(1001,)*3), \
             patch.object(admission.os, 'getresgid', return_value=(1004,)*3), \
             patch.object(admission.os, 'getgroups', return_value=[1004]), \
             patch.object(admission, '_credentials') as credentials:
            with self.assertRaises(PermissionError):
                admission._self_credentials(time.monotonic() + 10)
            credentials.assert_not_called()

    def test_partial_receipt_reserves_bytes_and_preserves_failure(self):
        from rwsp import rocm_image_identity_admission as admission
        with patch.object(admission, '_private_directory', return_value=(1, 2)), \
             patch.object(admission.p, 'exclusive', autospec=True, side_effect=OSError('PRIVATE_PAYLOAD_MARKER')):
            publisher = admission._Publisher(time.monotonic() + 10)
            with self.assertRaises(OSError):
                publisher.write('consumed', b'fixed')
            self.assertEqual(publisher.total, 5)
            publisher.total = c.EVIDENCE_BYTES
            with self.assertRaises(ValueError):
                publisher.write('controller-final.json', b'fixed')

    def test_controller_admission_failure_cannot_launch(self):
        with patch.object(controller, '_limits'), \
             patch.object(controller, '_admission', side_effect=ValueError('PRIVATE_PAYLOAD_MARKER')), \
             patch.object(controller, 'Clients') as clients, patch.object(controller, '_Publisher') as publisher:
            self.assertEqual(controller.main(), 1)
            clients.assert_not_called()
            publisher.assert_not_called()

    def test_report_rejects_payload_and_false_digest(self):
        fixture = _Fixture()
        with patch.object(t, 'os', fixture.adapter()):
            report = t._Target(time.monotonic() + 10).run()
        report['payload'] = 'PRIVATE_PAYLOAD_MARKER'
        self.assertFalse(controller._report_valid(report))
        del report['payload']
        report['rows'][0]['sha256'] = 'PRIVATE_PAYLOAD_MARKER'
        self.assertFalse(controller._report_valid(report))


class IdentityControllerSyntheticTests(unittest.TestCase):
    def exercise(self, **options):
        self.assertLessEqual(set(options), {'eof', 'absent', 'partial', 'target_refusal', 'post_failure'})
        eof, absent = options.get('eof', True), options.get('absent', True)
        partial = options.get('partial', False)
        target_refusal, post_failure = options.get('target_refusal', False), options.get('post_failure', False)
        from contextlib import nullcontext
        from rwsp.targets import canonical_json
        fixture = _Fixture()
        if target_refusal:
            fixture.payload = b'NOPEPRIVATE_PAYLOAD_MARKER'
        with patch.object(t, 'os', fixture.adapter()):
            report = t._Target(time.monotonic() + 10).run()
        admission = {'execution_head': 'a' * 40, 'protocol_sha256': 'b' * 64}
        payload = canonical_json({'admission': admission, 'pid': 20, 'start': 1,
            'report': report, 'worker_wall_seconds': 0.1, 'worker_cpu_seconds': 0.1,
            'post_admission': True,
            'worker_accounting_scope': 'bootstrap after initial stdlib imports through postadmission; output serialization/write excluded'})
        record = {'pid': 20, 'worker_identity': {'start': 1}, 'waited': [],
                  'stream_states': {'stdout': 'eof' if eof else 'would_block', 'stderr': 'eof'},
                  'cleanup': {'confirmed_absent': True, 'errors': [], 'waited': []}}
        written = {}
        def write(name, data):
            written[name] = data
            if partial and name == 'controller-final.json':
                raise OSError('PRIVATE_PAYLOAD_MARKER')
        with patch.object(controller, '_limits'), patch.object(controller, '_admission', side_effect=[admission, ValueError('PRIVATE_PAYLOAD_MARKER') if post_failure else admission]), \
             patch.object(controller.p.fs, 'open_absolute', return_value=nullcontext(123)), \
             patch.object(controller.os, 'mkdir') as mkdir, patch.object(controller, 'Clients') as client_class, \
             patch.object(controller, '_Publisher') as publisher_class:
            client = client_class.return_value
            client.records, client.known = [record], {20: {'start': 1}}
            client.run.return_value = (1 if target_refusal else 0, payload, b'')
            client.cleanup.return_value = {'confirmed_absent': absent, 'errors': [], 'waited': []}
            publisher_class.return_value.write.side_effect = write
            code = controller.main()
            mkdir.assert_called_once_with(c.EVIDENCE.name, 0o700, dir_fd=123)
            client.run.assert_called_once()
            client.close.assert_called_once()
        for data in written.values():
            self.assertNotIn(b'PRIVATE_PAYLOAD_MARKER', data)
        return code, written

    def test_complete_receipt_and_owned_cleanup(self):
        code, written = self.exercise()
        self.assertEqual(code, 0)
        self.assertEqual(list(written), ['consumed', 'source-admission.json', 'target-observations.json', 'report.json', 'controller-final.json'])
        self.assertEqual(json.loads(written['controller-final.json'])['status'], 'complete')

    def test_eof_absence_and_partial_final_fail_closed(self):
        for options in ({'eof': False}, {'absent': False}, {'partial': True}):
            with self.subTest(options=options):
                code, written = self.exercise(**options)
                self.assertEqual(code, 1)
                self.assertIn('consumed', written)


class IdentityRealSyntheticFilesystemTests(unittest.TestCase):
    def test_real_regular_and_fifo_open_only_synthetic_tree(self):
        import tempfile
        from pathlib import Path
        actual_open, actual_fstat, actual_stat = os.open, os.fstat, os.stat
        for fifo in (False, True):
            with tempfile.TemporaryDirectory(prefix='rwsp-identity-synthetic-') as directory:
                root = Path(directory)
                parent = root / 'opt/podman5/bin'
                parent.mkdir(parents=True)
                for name in ('podman', 'crun'):
                    (parent / name).write_bytes(b'\x7fELFSYNTHETIC_MARKER')
                if fifo:
                    (parent / 'podman').unlink()
                    os.mkfifo(parent / 'podman', 0o600)
                trace, opened = [], set()
                def open_synthetic(name, flags, *, dir_fd=None):
                    trace.append(('open', name, flags, dir_fd))
                    if dir_fd is None:
                        self.assertEqual(name, '/')
                        fd = actual_open(directory, flags)
                    else:
                        self.assertIn(dir_fd, opened)
                        self.assertIn(name, ('opt', 'podman5', 'bin', 'podman', 'crun'))
                        fd = actual_open(name, flags, dir_fd=dir_fd)
                    opened.add(fd)
                    return fd
                def stat_synthetic(name, *, dir_fd, follow_symlinks):
                    self.assertIn(dir_fd, opened)
                    self.assertFalse(follow_symlinks)
                    trace.append(('stat', name))
                    return actual_stat(name, dir_fd=dir_fd, follow_symlinks=False)
                def fstat_synthetic(fd):
                    self.assertIn(fd, opened)
                    trace.append(('fstat', fd))
                    return actual_fstat(fd)
                proxy = types.SimpleNamespace(**{key: getattr(os, key) for key in
                    ('O_RDONLY', 'O_DIRECTORY', 'O_NOFOLLOW', 'O_CLOEXEC', 'O_NONBLOCK', 'read', 'close')})
                proxy.open, proxy.stat, proxy.fstat = open_synthetic, stat_synthetic, fstat_synthetic
                with patch.object(t, 'os', proxy):
                    result = t._Target(time.monotonic() + 10).run()
                self.assertEqual(result['status'], 'incomplete' if fifo else 'complete')
                if fifo:
                    self.assertEqual(result['reason'], 'TYPE')
                self.assertLessEqual(sum(row[0] == 'open' for row in trace), 6)
                self.assertLessEqual(sum(row[0] in ('stat', 'fstat') for row in trace), 32)
                self.assertNotIn('SYNTHETIC_MARKER', json.dumps(result))


class IdentityReviewRegressionTests(unittest.TestCase):
    def test_post_open_deadline_keeps_target_close_role(self):
        fixture = _Fixture()
        proxy = fixture.adapter()
        clock = [0.0]
        def opened(name, flags, *, dir_fd=None):
            fd = fixture.open(name, flags, dir_fd=dir_fd)
            if name == 'podman':
                clock[0] = 11.0
            return fd
        def close(fd):
            name = fixture.fds[fd][0]
            fixture.close(fd)
            if name == 'podman':
                raise OSError('PRIVATE_PAYLOAD_MARKER')
        proxy.open, proxy.close = opened, close
        with patch.object(t, 'os', proxy), patch.object(t.time, 'monotonic', side_effect=lambda: clock[0]):
            report = t._Target(10.0).run()
        self.assertEqual(report['reason'], 'DEADLINE')
        self.assertEqual(report['cleanup_failures'], ['TARGET_CLOSE'])
        self.assertEqual(report['rows'], [])
        self.assertFalse(fixture.fds)
        self.assertNotIn('PRIVATE_PAYLOAD_MARKER', json.dumps(report))

    def test_unexpected_adapter_exception_has_only_worker_enum(self):
        with patch.object(worker, '_limits'), patch.object(worker, '_admission', return_value={}), \
             patch.object(worker, '_released_deadline', return_value=time.monotonic()+10), \
             patch.object(worker, '_self_credentials', return_value={'start': 1}), \
             patch.object(worker, '_Target') as target, \
             patch.object(worker.os, 'write', side_effect=lambda fd, data: len(data)) as output:
            target.return_value.run.side_effect = RuntimeError('PRIVATE_PAYLOAD_MARKER')
            self.assertEqual(worker.main(), 1)
        output.assert_called_once_with(2, b'WORKER_FAILURE\n')


class IdentityFailureRetentionTests(unittest.TestCase):
    def test_close_failures_do_not_mask_first_refusal(self):
        for refuse in (False, True):
            fixture = _Fixture()
            if refuse:
                fixture.payload = b'NOPEPRIVATE_PAYLOAD_MARKER'
            proxy = fixture.adapter()
            def close(fd):
                fixture.close(fd)
                raise OSError('PRIVATE_PAYLOAD_MARKER')
            proxy.close = close
            with patch.object(t, 'os', proxy):
                report = t._Target(time.monotonic() + 10).run()
            self.assertEqual(report['reason'], 'ELF' if refuse else 'CLEANUP')
            self.assertEqual(report['rows'], [])
            self.assertIn('TARGET_CLOSE', report['cleanup_failures'])
            self.assertIn('ANCESTOR_CLOSE', report['cleanup_failures'])
            self.assertFalse(fixture.fds)
            self.assertTrue(controller._report_valid(report))
            self.assertNotIn('PRIVATE_PAYLOAD_MARKER', json.dumps(report))

    def test_controller_retains_refusal_before_postadmission_failure(self):
        code, written = IdentityControllerSyntheticTests().exercise(target_refusal=True, post_failure=True)
        self.assertEqual(code, 1)
        final = json.loads(written['controller-final.json'])
        self.assertEqual(final['first_failure'], 'ELF')
        self.assertIn('CONTROLLER_SOURCE_POST_ADMISSION_FAILURE', final['subsequent_failures'])
        self.assertIsNotNone(final['target_observations'][0]['before'])
        self.assertEqual(final['target_counts']['attempted'], 1)
        self.assertIn('target-observations.json', written)
        self.assertNotIn('report.json', written)
        self.assertNotIn('sha256', written['target-observations.json'].decode())

    def test_worker_retains_refusal_after_postadmission_failure(self):
        from rwsp.targets import strict_json
        fixture = _Fixture()
        fixture.payload = b'NOPEPRIVATE_PAYLOAD_MARKER'
        with patch.object(t, 'os', fixture.adapter()):
            report = t._Target(time.monotonic() + 10).run()
        written = []
        def write(fd, data):
            written.append((fd, bytes(data)))
            return len(data)
        with patch.object(worker, '_limits'), patch.object(worker, '_admission', side_effect=[{}, ValueError('PRIVATE_PAYLOAD_MARKER')]), \
             patch.object(worker, '_released_deadline', return_value=time.monotonic()+10), \
             patch.object(worker, '_self_credentials', return_value={'start': 1}), \
             patch.object(worker, '_Target') as target, patch.object(worker.os, 'write', side_effect=write):
            target.return_value.run.return_value = report
            self.assertEqual(worker.main(), 1)
        value = strict_json(b''.join(data for fd, data in written if fd == 1))
        self.assertEqual(value['report']['reason'], 'ELF')
        self.assertFalse(value['post_admission'])
        self.assertEqual(value['report']['rows'], [])
        self.assertNotIn(b'PRIVATE_PAYLOAD_MARKER', b''.join(data for _, data in written))

    def test_release_deadline_can_only_shrink_and_has_fixed_private_path(self):
        from rwsp.targets import canonical_json
        own = time.monotonic() + 10
        for shared, valid in ((own-1, True), (own+1, False), (float('inf'), False), (0.0, False)):
            # NaN/inf cannot be encoded in JSON; infinity is rejected at strict parsing too.
            payload = b'{"main_deadline":1e999,"source_admission":{}}' if shared == float('inf') else canonical_json({'source_admission': {}, 'main_deadline': shared})
            with patch.object(worker.p, 'private') as private, patch.object(worker.p, 'read', return_value=payload) as read:
                if valid:
                    self.assertEqual(worker._released_deadline({}, own), shared)
                else:
                    with self.assertRaises(ValueError):
                        worker._released_deadline({}, own)
                private.assert_called_once_with(c, c.EVIDENCE / 'source-admission.json', 'file')
                read.assert_called_once_with(c.EVIDENCE / 'source-admission.json', 256*1024, own)


class IdentityUnionContractTests(unittest.TestCase):
    def test_shared_calls_bind_current_signatures(self):
        from rwsp import rocm_image_identity_admission as admission
        adapted = 0
        for module in (admission, worker, controller):
            for node in ast.walk(ast.parse(inspect.getsource(module))):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == 'p'):
                    continue
                signature = inspect.signature(getattr(admission.p, node.func.attr))
                args = [object() for _ in node.args]
                kwargs = {item.arg: object() for item in node.keywords}
                with self.subTest(module=module.__name__, line=node.lineno):
                    signature.bind(*args, **kwargs)
                    if node.func.attr in ('private', 'exclusive'):
                        self.assertIsInstance(node.args[0], ast.Name)
                        self.assertEqual(node.args[0].id, 'c')
                        with self.assertRaises(TypeError):
                            signature.bind(*args[1:], **kwargs)
                        adapted += 1
        self.assertEqual(adapted, 4)

    def test_real_shared_helpers_on_private_synthetic_receipts(self):
        from rwsp import rocm_image_identity_admission as admission
        from rwsp.targets import canonical_json
        # Use the repository's secure ancestors, never the fixed consumed ROOT.
        parent = Path(__file__).resolve().parent
        for path in (parent, *parent.parents):
            info = path.lstat()
            self.assertTrue(stat.S_ISDIR(info.st_mode))
            self.assertIn(info.st_uid, (0, os.geteuid()))
            self.assertEqual(info.st_mode & 0o022, 0)
        with tempfile.TemporaryDirectory(prefix='identity-union-', dir=parent) as temporary:
            root = Path(temporary)
            self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
            deadline = time.monotonic() + 10
            with patch.object(c, 'EVIDENCE', root), patch.object(c, 'EXTERNAL', root / 'external.json'), \
                 patch.object(c, 'UID', os.geteuid()), patch.object(c, 'GID', os.getegid()):
                protocol, review = b'synthetic protocol', {'synthetic': True}
                expected = {'tracked_clean': True, 'execution_head': 'synthetic commit',
                            'protocol_sha256': admission.p.sha(protocol), 'source_sha256': 'synthetic source',
                            'argv_sha256': admission.p.sha(canonical_json(c.bootstrap(True))),
                            'protocol_review_sha256': admission.p.sha(canonical_json(review))}
                c.EXTERNAL.write_bytes(canonical_json(expected))
                c.EXTERNAL.chmod(0o600)
                self.assertEqual(admission._external_admission('synthetic commit', 'synthetic source',
                                 protocol, review, deadline), admission.p.sha(canonical_json(expected)))
                c.EXTERNAL.chmod(0o644)
                with self.assertRaises(ValueError):
                    admission._external_admission('synthetic commit', 'synthetic source', protocol, review, deadline)
                c.EXTERNAL.chmod(0o600)
                with patch.object(c, 'UID', os.geteuid() + 1), self.assertRaises(ValueError):
                    admission._external_admission('synthetic commit', 'synthetic source', protocol, review, deadline)
                publisher = admission._Publisher(deadline)
                payload = canonical_json({'source_admission': {}, 'main_deadline': deadline - 1})
                publisher.write('source-admission.json', payload)
                receipt = root / 'source-admission.json'
                self.assertEqual(receipt.read_bytes(), payload)
                self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
                self.assertEqual(worker._released_deadline({}, deadline), deadline - 1)
                receipt.chmod(0o644)
                with self.assertRaises(ValueError):
                    worker._released_deadline({}, deadline)
                receipt.chmod(0o600)
                with patch.object(c, 'UID', os.geteuid() + 1), self.assertRaises(ValueError):
                    worker._released_deadline({}, deadline)
                with self.assertRaises(FileExistsError):
                    publisher.write('source-admission.json', payload)
                self.assertEqual(publisher.total, 2 * len(payload))
                with patch.object(c, 'UID', os.geteuid() + 1), self.assertRaises(PermissionError):
                    publisher.write('consumed', b'synthetic')
                self.assertFalse((root / 'consumed').exists())


if __name__ == '__main__':
    unittest.main()
