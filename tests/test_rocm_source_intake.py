"""Offline synthetic source intake tests; no downloaded bytes or selected-host probes."""
import copy
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from rwsp import rocm_source_intake as controller
from rwsp import rocm_source_intake_admission as admission
from rwsp import rocm_source_intake_archive as archive
from rwsp import rocm_source_intake_contract as c
from rwsp import rocm_source_intake_http as http
from rwsp import rocm_source_intake_worker as worker
from rwsp.targets import canonical_json


ROOT = 'podman-' + c.REVISION


def deadline():
    return time.monotonic() + 20


def tar_bytes(rows=None, pax=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        if pax:
            content = ('52 comment=' + c.REVISION + '\n').encode()
            item = tarfile.TarInfo('pax_global_header')
            item.type, item.size = tarfile.XGLTYPE, len(content)
            tar.addfile(item, io.BytesIO(content))
        for name, kind, body in rows or [(ROOT, tarfile.DIRTYPE, b''), (ROOT + '/a.py', tarfile.REGTYPE, b'raise RuntimeError("never execute")\n')]:
            item = tarfile.TarInfo(name)
            item.type = kind
            if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                item.linkname = body.decode()
            else:
                item.size = len(body)
            tar.addfile(item, io.BytesIO(body))
    return data.getvalue()


def metadata():
    return canonical_json({'sha': c.REVISION, 'commit': {'tree': {'sha': 'a' * 40}}})


class Connection:
    def __init__(self, data):
        self.data, self.sent, self.reads = data, [], []

    def recv(self, cap):
        self.reads.append(cap)
        value, self.data = self.data[:cap], self.data[cap:]
        return value

    def settimeout(self, timeout):
        pass

    def sendall(self, data):
        self.sent.append(data)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass


class MemorySink:
    def __init__(self):
        self.data, self.size = b'', 0

    def write(self, data):
        self.data += data
        self.size += len(data)


class ArchiveTests(unittest.TestCase):
    def inspect(self, data):
        return archive.inspect_archive(io.BytesIO(data), deadline())

    def test_valid_inert_file_and_links(self):
        rows = [(ROOT, tarfile.DIRTYPE, b''), (ROOT + '/a.py', tarfile.REGTYPE, b'raise SystemExit'),
                (ROOT + '/sym', tarfile.SYMTYPE, b'a.py'), (ROOT + '/hard', tarfile.LNKTYPE, (ROOT + '/a.py').encode())]
        data = gzip.compress(tar_bytes(rows), mtime=0)
        result = self.inspect(data)
        self.assertEqual((result['entries'], result['files'], result['links']), (4, 1, 2))
        self.assertEqual(result['compressed_sha256'], hashlib.sha256(data).hexdigest())
        self.assertFalse(result['git_tree_verified'])

    def test_leading_exact_global_comment(self):
        self.assertTrue(self.inspect(gzip.compress(tar_bytes(pax=True)))['leading_pax_comment'])

    def test_pax_grammar_and_revision(self):
        for value in (b'12 path=abc\n', b'52 comment=' + b'0' * 40 + b'\n', b'51 comment=' + c.REVISION.encode() + b'\n', b'x' * 4097):
            with self.subTest(value=value[:20]), self.assertRaises(ValueError):
                archive._pax(value)

    def test_gzip_truncated_concatenated_and_trailing(self):
        value = gzip.compress(tar_bytes())
        for data in (value[:-1], value + value, value + b'x', b'not gzip'):
            with self.subTest(length=len(data)), self.assertRaises((ValueError, gzip.zlib.error)):
                self.inspect(data)

    def test_tar_duplicate_unsafe_root_and_kinds(self):
        base = [(ROOT, tarfile.DIRTYPE, b'')]
        for rows in (base + [(ROOT, tarfile.DIRTYPE, b'')], base + [(ROOT + '/../escape', tarfile.REGTYPE, b'')],
                     [('wrong', tarfile.DIRTYPE, b'')], base + [(ROOT + '/dev', tarfile.CHRTYPE, b'')],
                     base + [(ROOT + '/link', tarfile.SYMTYPE, b'../../escape')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.inspect(gzip.compress(tar_bytes(rows)))

    def test_tar_checksum_padding_end_and_trailing(self):
        raw = tar_bytes()
        corrupt = bytearray(raw)
        corrupt[0] ^= 1
        body = bytearray(raw)
        body[1536 + len(b'raise RuntimeError("never execute")\n')] = 1
        for data in (bytes(corrupt), bytes(body), raw[:1536], raw + b'x', raw + b'\0' * 10240):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                self.inspect(gzip.compress(data))

    def test_member_logical_decoded_and_entry_caps(self):
        for name, cap in (('MEMBER_BYTES', 1), ('LOGICAL_BYTES', 1), ('DECODED_BYTES', 512), ('ENTRIES', 1)):
            with self.subTest(name=name), patch.object(c, name, cap), self.assertRaises(ValueError):
                self.inspect(gzip.compress(tar_bytes()))

    def test_deadline(self):
        with self.assertRaises(Exception):
            archive.inspect_archive(io.BytesIO(gzip.compress(tar_bytes())), time.monotonic() - 1)

    def test_metadata_selects_only_identity(self):
        result = archive.commit_metadata(metadata(), deadline())
        self.assertEqual(result['commit_sha'], c.REVISION)
        self.assertFalse(result['binary_provenance_verified'])

    def test_metadata_strict_duplicate_depth_revision_and_size(self):
        for data in (b'{"sha":"x","sha":"x"}', b'[' * 33 + b'0' + b']' * 33,
                     metadata().replace(c.REVISION.encode(), b'0' * 40), metadata().replace(b'a' * 40, b'A' * 40),
                     b' ' * (1024**2 + 1), b'{"sha":NaN}'):
            with self.subTest(length=len(data)), self.assertRaises((ValueError, TypeError)):
                archive.commit_metadata(data, deadline())

    def test_metadata_utf8_guard_cannot_be_bypassed_by_autoencoding(self):
        nested = 0
        for _ in range(50):
            nested = [nested]
        value = {'x': '"', 'deep': nested, 'sha': c.REVISION, 'commit': {'tree': {'sha': 'a' * 40}}}
        text = json.dumps(value)
        for encoding in ('utf-8', 'utf-16-le', 'utf-16-be', 'utf-32-le', 'utf-32-be', 'utf-16', 'utf-32'):
            with self.subTest(encoding=encoding), self.assertRaises(ValueError):
                archive.commit_metadata(text.encode(encoding), deadline())
        for data in (b'\xef\xbb\xbf' + metadata(), b'\xff' + metadata(), b'\0' + metadata()):
            with self.subTest(data=data[:5]), self.assertRaises(ValueError):
                archive.commit_metadata(data, deadline())
        value['deep'] = [['escaped quote: " and backslash: \\ and unicode: é']]
        self.assertEqual(archive.commit_metadata(json.dumps(value, ensure_ascii=False).encode('utf-8'), deadline())['commit_sha'], c.REVISION)


class HttpTests(unittest.TestCase):
    def response(self, data, cap=4):
        sink, connection = MemorySink(), Connection(data)
        result = http.response(http.Reader(connection, deadline()), sink, cap)
        return result, sink, connection

    def test_all_supported_frames(self):
        for header, body, frame in ((b'Content-Length: 4\r\n', b'data', 'length'),
                                    (b'', b'data', 'eof'),
                                    (b'Transfer-Encoding: chunked\r\n', b'2\r\nda\r\n2\r\nta\r\n0\r\n\r\n', 'chunked')):
            result, sink, _ = self.response(b'HTTP/1.1 200 OK\r\n' + header + b'\r\n' + body)
            self.assertEqual(sink.data, b'data')
            self.assertEqual(result['framing'], frame)

    def test_non200_no_body_or_retry(self):
        for status in (301, 302, 403, 429, 500):
            connection, sink = Connection(f'HTTP/1.1 {status} denied\r\nSECRET'.encode()), MemorySink()
            with self.subTest(status=status), self.assertRaises(http.IntakeError) as error:
                http.response(http.Reader(connection, deadline()), sink, 4)
            self.assertEqual(error.exception.status, status)
            self.assertEqual(connection.data, b'SECRET')
            self.assertEqual(sink.data, b'')

    def test_lying_length_and_cap_sentinels(self):
        for data in (b'Content-Length: 3\r\n\r\ndata', b'Content-Length: 4\r\n\r\ndat',
                     b'Content-Length: 5\r\n\r\ndata!', b'\r\ndata!',
                     b'Transfer-Encoding: chunked\r\n\r\n5\r\ndata!\r\n0\r\n\r\n'):
            with self.subTest(data=data), self.assertRaises(http.IntakeError):
                self.response(b'HTTP/1.1 200 OK\r\n' + data)

    def test_ambiguous_headers_chunk_grammar_and_trailers(self):
        for data in (b'Content-Length: 04\r\n\r\ndata', b'Content-Length: 4\r\nContent-Length: 4\r\n\r\ndata',
                     b'Transfer-Encoding: chunked\r\nContent-Length: 4\r\n\r\ndata',
                     b'Content-Encoding: gzip\r\n\r\ndata', b' folded: x\r\n\r\n',
                     b'X: ' + b'x' * 8200 + b'\r\n\r\n',
                     b'Transfer-Encoding: chunked\r\n\r\n4;ext=x\r\ndata\r\n0\r\n\r\n',
                     b'Transfer-Encoding: chunked\r\n\r\n4\r\ndata\r\n0\r\nX: secret\r\n\r\n',
                     b'Transfer-Encoding: chunked\r\n\r\n0\r\n\r\nx'):
            with self.subTest(data=data[:60]), self.assertRaises(http.IntakeError):
                self.response(b'HTTP/1.1 200 OK\r\n' + data)

    def test_literal_request_no_environment_proxy(self):
        for index in (0, 1):
            connection = Connection(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n')
            with patch.object(http, '_connect', return_value=connection) as connect, patch.dict(os.environ, {'HTTPS_PROXY': 'http://invalid', 'GITHUB_TOKEN': 'secret'}):
                http.capture(index, MemorySink(), deadline())
            connect.assert_called_once()
            self.assertEqual(connect.call_args.args[0], c.REQUESTS[index][0])
            self.assertIn(b'Accept-Encoding: identity\r\n', connection.sent[0])
            self.assertNotIn(b'secret', connection.sent[0])
            self.assertNotIn(b'Authorization', connection.sent[0])
        with self.assertRaises(http.IntakeError):
            http.capture('https://evil', MemorySink(), deadline())

    def test_tls_requires_close_notify_and_verified_context(self):
        raw, context, connection = Mock(), Mock(), Mock()
        context.wrap_socket.return_value = connection
        with patch.object(http.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('synthetic', 443))]), patch.object(http.socket, 'socket', return_value=raw), patch.object(http.ssl, 'create_default_context', return_value=context):
            self.assertIs(http._connect('api.github.com', deadline()), connection)
        context.wrap_socket.assert_called_once_with(raw, server_hostname='api.github.com', suppress_ragged_eofs=False)
        self.assertEqual(context.minimum_version, http.ssl.TLSVersion.TLSv1_2)

    def test_tls_timeout_uses_remaining_budget_after_connect(self):
        raw, context = Mock(), Mock()
        context.wrap_socket.return_value = Mock()
        # Advancing only when the connect consumes its synthetic allowance.
        clock = [100.0]
        raw.connect.side_effect = lambda address: clock.__setitem__(0, 107.0)
        with patch.object(http.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('synthetic', 443))]), patch.object(http.socket, 'socket', return_value=raw), patch.object(http.ssl, 'create_default_context', return_value=context), patch.object(http.time, 'monotonic', side_effect=lambda: clock[0]):
            http._connect('api.github.com', 110.0)
        self.assertEqual([call.args[0] for call in raw.settimeout.call_args_list], [10.0, 3.0])
        raw.connect.side_effect = lambda address: clock.__setitem__(0, 111.0)
        clock[0] = 100.0
        context.reset_mock()
        with patch.object(http.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('synthetic', 443))]), patch.object(http.socket, 'socket', return_value=raw), patch.object(http.ssl, 'create_default_context', return_value=context), patch.object(http.time, 'monotonic', side_effect=lambda: clock[0]), self.assertRaises(Exception):
            http._connect('api.github.com', 110.0)
        context.wrap_socket.assert_not_called()


class ControllerFailureTests(unittest.TestCase):
    def test_private_parent_prerequisite_and_latch_order(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            evidence = root / 'runs' / 'attempt'
            stats = SimpleNamespace(f_bavail=3 * 1024**3, f_frsize=1)
            actual_write = os.write
            with patch.object(c, 'ROOT', root), patch.object(c, 'EVIDENCE', evidence), patch.object(c, 'UID', os.getuid()), patch.object(controller, 'limits'), patch.object(controller, 'admission', return_value={}), patch.object(controller.os, 'statvfs', return_value=stats), patch.object(controller.os, 'write', wraps=os.write) as write, patch.object(controller, 'Clients', side_effect=RuntimeError('private reason')) as clients:
                # Capture only the static stderr; real exclusive receipt writes
                # remain real. No selected ROOT or host directories are used.
                captured = []
                def output(fd, data):
                    if fd == 2:
                        captured.append(data)
                        return len(data)
                    return actual_write(fd, data)
                write.side_effect = output
                self.assertEqual(controller.main(), 1)
                clients.assert_not_called()
                self.assertFalse(evidence.exists())
                value = json.loads(captured[-1])
                self.assertEqual((value['stage'], value['category']), ('ATTEMPT_CREATE', 'before_latch'))
                (root / 'runs').mkdir(mode=0o700)
                captured.clear()
                self.assertEqual(controller.main(), 1)
                clients.assert_called_once()
                self.assertEqual((evidence / 'consumed').read_bytes(), b'one attempt; no retry\n')
                self.assertTrue((evidence / 'release.json').is_file())
                final = json.loads((evidence / 'controller-final.json').read_bytes())
                self.assertEqual(final['first_failure'], 'WORKER')
                self.assertNotIn('private reason', json.dumps(final))
                self.assertEqual(captured, [])
                # Mock admission deliberately stays GO: exclusive mkdir still
                # prevents another worker and emits a bounded static category.
                self.assertEqual(controller.main(), 1)
                clients.assert_called_once()
                self.assertEqual(json.loads(captured[-1])['stage'], 'ATTEMPT_CREATE')

    def test_missing_admission_static_unknown_and_no_output_creation(self):
        with patch.object(controller, 'limits'), patch.object(controller, 'admission', side_effect=PermissionError('private reason')), patch.object(controller.os, 'write', return_value=1) as output, patch.object(controller.os, 'mkdir') as mkdir, patch.object(http, '_connect') as connect:
            self.assertEqual(controller.main(), 1)
            mkdir.assert_not_called()
            connect.assert_not_called()
            value = json.loads(output.call_args.args[1])
            self.assertEqual(value, {'status': 'incomplete', 'stage': 'ADMISSION', 'category': 'before_latch', 'detail_unknown': True})


class WorkerTests(unittest.TestCase):
    def test_complete_synthetic_capture_and_exclusive_retry(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory, patch.object(c, 'EVIDENCE', Path(directory)):
            blobs = [metadata(), gzip.compress(tar_bytes(), mtime=0)]
            def transport(index, sink, expires):
                sink.write(blobs[index])
                return {'status': 200}
            with patch.object(worker, 'capture', side_effect=transport) as capture:
                report = worker.acquire(deadline())
                self.assertEqual(capture.call_count, 2)
                self.assertEqual(report['status'], 'complete')
                controller._accepted_report(report)
                second = worker.acquire(deadline())
            self.assertEqual(second['status'], 'incomplete')
            self.assertEqual(second['requests_started'], 0)
            self.assertEqual(second['artifacts'], {})

    def test_first_failure_no_archive_no_private_output(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory, patch.object(c, 'EVIDENCE', Path(directory)):
            def transport(index, sink, expires):
                sink.write(b'private body')
                raise http.IntakeError('http_non_200', 403)
            with patch.object(worker, 'capture', side_effect=transport) as capture:
                report = worker.acquire(deadline())
            self.assertEqual(capture.call_count, 1)
            self.assertEqual(report['http_status'], 403)
            self.assertNotIn(b'private', canonical_json(report))
            self.assertFalse((Path(directory) / 'source.tar.gz').exists())

    def test_missing_stale_admission_and_release_never_connect(self):
        with patch.object(worker, 'limits'), patch.object(worker, 'admission', side_effect=PermissionError('stale')), patch.object(http, '_connect') as connect, patch.object(worker.os, 'write', return_value=1):
            self.assertEqual(worker.main(), 1)
            connect.assert_not_called()
        with patch.object(worker, 'limits'), patch.object(worker, 'admission', return_value={}), patch.object(worker, '_released', side_effect=PermissionError('missing')), patch.object(http, '_connect') as connect, patch.object(worker.os, 'write', return_value=1):
            self.assertEqual(worker.main(), 1)
            connect.assert_not_called()

    def test_builder_root_is_inert_and_refuses_before_io(self):
        with patch.object(worker, 'limits'), patch.object(http, '_connect') as connect, patch.object(admission.p, 'read') as read, patch.object(worker.os, 'write', return_value=1):
            self.assertEqual(worker.main(), 1)
            connect.assert_not_called()
            read.assert_not_called()

    def test_retention_reserved_before_write(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory, patch.object(c, 'EVIDENCE', Path(directory)), patch.object(c, 'RETAINED_BYTES', 4):
            with worker.Sink('commit.json', [0], deadline()) as sink:
                with self.assertRaises(ValueError):
                    sink.write(b'12345')
                self.assertEqual(sink.size, 0)


class ApprovalTests(unittest.TestCase):
    def test_exact_human_record_binding_and_stale_missing_refusal(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory, patch.object(c, 'APPROVAL', Path(directory) / 'approval.json'), patch.object(c, 'UID', os.getuid()):
            value = {'schema_version': 1, 'approved': True, 'approval_reference': 'synthetic user response 1',
                     'approval_text_sha256': 'a' * 64, 'protocol_sha256': 'b' * 64,
                     'urls': list(c.URLS), 'caps_sha256': hashlib.sha256(canonical_json(c.fixed_protocol())).hexdigest()}
            with self.assertRaises(OSError):
                admission._approval('b' * 64, deadline())
            c.APPROVAL.write_bytes(canonical_json(value))
            c.APPROVAL.chmod(0o600)
            self.assertEqual(len(admission._approval('b' * 64, deadline())), 64)
            for field, wrong in (('approved', False), ('protocol_sha256', 'c' * 64), ('urls', list(reversed(c.URLS))),
                                 ('caps_sha256', 'c' * 64), ('approval_reference', ''), ('approval_text_sha256', '')):
                altered = dict(value, **{field: wrong})
                c.APPROVAL.write_bytes(canonical_json(altered))
                with self.subTest(field=field), self.assertRaises((ValueError, PermissionError)):
                    admission._approval('b' * 64, deadline())

    def test_literal_contract(self):
        self.assertEqual(len(c.REQUESTS), 2)
        self.assertEqual(c.fixed_protocol()['urls'], list(c.URLS))
        self.assertIn('-I', c.bootstrap())
        self.assertIn('-B', c.bootstrap())
        self.assertIn('-S', c.bootstrap())
        self.assertEqual(c.fixed_protocol()['cost_usd'], 0)

    def test_live_cgroup_properties_exact_and_no_new_privileges(self):
        expected = {'memory.max': str(c.AS_BYTES), 'memory.swap.max': '0',
                    'cpu.max': '100000 100000', 'pids.max': '2', 'status': 'NoNewPrivs:\t1\n'}
        def inspect(values):
            def read(path, limit):
                return values[path.name]
            with patch.object(admission.ipc, 'cgroup_of', return_value=c.CGROUP), patch.object(admission.fs, 'open_absolute') as opened, patch.object(admission.ipc, 'pseudo', side_effect=read):
                return admission.cgroup(deadline())
        self.assertEqual(inspect(expected)['pids_max'], 2)
        for key, wrong in (('memory.max', 'max'), ('memory.swap.max', 'max'), ('cpu.max', 'max 100000'),
                           ('pids.max', '3'), ('status', 'NoNewPrivs:\t0\n')):
            with self.subTest(key=key), self.assertRaises(PermissionError):
                inspect(dict(expected, **{key: wrong}))
        with patch.object(admission.ipc, 'cgroup_of', return_value='/another.service'), self.assertRaises(PermissionError):
            admission.cgroup(deadline())

    def test_each_admission_gate_precedes_transport(self):
        # Fixed-root bootstrap and all gate internals are replaced by private
        # synthetic records here; parser/approval/cgroup boundaries have separate
        # real implementations exercised above. No host directories are inspected.
        records = {'rwsp/example.py': {'size_bytes': 1}}
        protocol = {'intake': c.fixed_protocol(), 'source_manifest': {}, 'reviews': {}}
        flags = SimpleNamespace(isolated=1, no_site=1, dont_write_bytecode=1)
        modules = {'rwsp': SimpleNamespace(__file__=str(c.ROOT / 'rwsp/__init__.py'))}
        from contextlib import ExitStack
        for failing in ('credentials', 'cgroup', 'protocol', 'source', 'reviews', 'approval', 'external'):
            with self.subTest(failing=failing), ExitStack() as stack:
                stack.enter_context(patch.object(worker, 'limits'))
                stack.enter_context(patch.object(worker.os, 'write', return_value=1))
                connect = stack.enter_context(patch.object(http, '_connect'))
                stack.enter_context(patch.object(admission, '__file__', str(c.ROOT / 'rwsp/rocm_source_intake_admission.py')))
                stack.enter_context(patch.object(admission.sys, 'executable', str(c.PYTHON)))
                stack.enter_context(patch.object(admission.sys, 'flags', flags))
                stack.enter_context(patch.object(admission.sys, 'argv', ['-c']))
                stack.enter_context(patch.object(admission.sys, 'pycache_prefix', str(c.EVIDENCE / 'bytecode-disabled')))
                stack.enter_context(patch.object(admission.sys, '_rwsp_source_started', time.monotonic(), create=True))
                stack.enter_context(patch.object(admission.sys, 'modules', modules))
                def gate(name, result):
                    return Mock(side_effect=PermissionError(name)) if failing == name else Mock(return_value=result)
                stack.enter_context(patch.object(admission, '_self_credentials', gate('credentials', None)))
                stack.enter_context(patch.object(admission, 'cgroup', gate('cgroup', {})))
                stack.enter_context(patch.object(admission.tomllib, 'loads', gate('protocol', protocol)))
                stack.enter_context(patch.object(admission.p, 'read', return_value=b'{}'))
                stack.enter_context(patch.object(admission.p, 'source_files', gate('source', records)))
                stack.enter_context(patch.object(admission, '_reviews', gate('reviews', 'd' * 64)))
                stack.enter_context(patch.object(admission.identity, 'source_commit', return_value='a' * 40))
                stack.enter_context(patch.object(admission.ipc, 'process_identity', return_value={'start': 123}))
                stack.enter_context(patch.object(admission.ipc, 'cgroup_of', return_value=c.CGROUP))
                stack.enter_context(patch.object(admission, '_approval', gate('approval', 'e' * 64)))
                stack.enter_context(patch.object(admission.p, 'private', gate('external', None)))
                self.assertEqual(worker.main(), 1)
                connect.assert_not_called()


class ReportTests(unittest.TestCase):
    def result(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory, patch.object(c, 'EVIDENCE', Path(directory)):
            blobs = [metadata(), gzip.compress(tar_bytes(), mtime=0)]
            def transport(index, sink, expires):
                sink.write(blobs[index])
                return {'status': 200}
            with patch.object(worker, 'capture', side_effect=transport):
                report = worker.acquire(deadline())
        return {'admission': {}, 'pid': 123, 'start': 456, 'post_admission': True, 'report': report,
                'wall_seconds': 1.0, 'cpu_seconds': .01,
                'accounting_scope': 'worker bootstrap after initial stdlib through postadmission; serialization/write excluded'}

    def validate(self, value, **overrides):
        kwargs = {'code': 0, 'stdout': canonical_json(value), 'stderr': b'',
                  'record': {'pid': 123, 'worker_identity': {'start': 456},
                             'stream_states': {'stdout': 'eof', 'stderr': 'eof'}, 'cleanup': {'confirmed_absent': True}},
                  'known': {123: {'start': 456}}, 'admitted': {}}
        kwargs.update(overrides)
        return controller._result(**kwargs)

    def test_selected_result_schema_and_identity(self):
        value = self.result()
        self.assertEqual(self.validate(value), value)
        for field, wrong in (('commit_sha', 'b' * 40), ('tree_sha', 'secret'), ('git_tree_verified', True)):
            bad = copy.deepcopy(value)
            bad['report']['commit'][field] = wrong
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(bad)
        for field, wrong in (('compressed_sha256', 'b' * 64), ('entries', 0), ('logical_bytes', True), ('git_tree_verified', True)):
            bad = copy.deepcopy(value)
            bad['report']['archive'][field] = wrong
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(bad)

    def test_capture_cleanup_identity_and_private_stderr_refused(self):
        value = self.result()
        for changes in ({'code': 1}, {'stderr': b'private error'}, {'known': {123: {'start': 455}}},
                        {'known': {123: {'start': 456}, 124: {'start': 9}}}, {'stdout': canonical_json(value) + b'\n'}):
            with self.subTest(changes=list(changes)), self.assertRaises(ValueError):
                self.validate(value, **changes)
        bad = copy.deepcopy(value)
        bad['report'].update(status='incomplete', stage='ARCHIVE_PARSE', reason='private body', commit=None, archive=None, artifacts={})
        with self.assertRaises(ValueError):
            self.validate(bad, code=1)


if __name__ == '__main__':
    unittest.main()
