"""Synthetic subprocess adversaries; never invoke SSH or read experiment rows."""
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import remote_transport as transport
from rwsp.remote_wire import CONTROL_BYTES, Reader, REMOTE_COMMAND, frame


class ProcessTransportTests(unittest.TestCase):
    def reap_fixture_orphan(self, pid):
        # Earlier tests can make this runner a subreaper. Reap only this
        # fixture's adopted child; otherwise its zombie breaks later admission.
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                waited, _ = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                return  # The host reaper, rather than this runner, owns it.
            if waited == pid:
                return
            time.sleep(0.005)
        self.fail('known fixture orphan did not exit within cleanup deadline')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.identity = self.root / 'identity'
        self.hosts = self.root / 'known-hosts'
        for path in (self.identity, self.hosts):
            path.write_bytes(b'synthetic local pin\n')
            path.chmod(0o600)

    def exchange(self, source, chunks=(), maximum=4 + CONTROL_BYTES, seconds=2):
        return transport._exchange([sys.executable, '-I', '-c', source], chunks, maximum,
                                   time.monotonic() + seconds)

    def rejected(self, source, *, chunks=(), maximum=4 + CONTROL_BYTES,
                 seconds=2, kind=ValueError):
        start = time.monotonic()
        with self.assertRaises(kind) as caught:
            self.exchange(source, chunks, maximum, seconds)
        self.assertLess(time.monotonic() - start, seconds + transport.CLEANUP_SECONDS + 1)
        receipt = caught.exception.receipt
        self.assertTrue(receipt['local_child_reaped'])
        self.assertTrue(receipt['owned_process_group_kill_attempted'])
        self.assertEqual(receipt['escaped_descendant_cleanup'], 'unverified')
        self.assertIsNone(receipt['remote_cpu_seconds'])
        self.assertIsNone(receipt['service_cpu_seconds'])
        self.assertIsNone(receipt['billing_usd'])
        self.assertEqual(str(caught.exception), 'bounded transfer failed')
        return receipt

    def test_duplex_larger_than_pipe_capacity_without_deadlock(self):
        # Child writes a large response before reading stdin; sequential write-
        # then-read implementations deadlock on this fixture.
        payload = b'y' * (256 * 1024)
        header = frame({'fixture': 'duplex'})
        source = (
            'import os,sys; '
            f'os.write(1,{header!r}); '
            'sys.stdout.buffer.write(b"y"*262144); sys.stdout.buffer.flush(); '
            'value=sys.stdin.buffer.read(); '
            'sys.exit(0 if len(value)==262144 else 3)'
        )
        output, receipt = self.exchange(source, [b'x' * 65536] * 4,
                                        maximum=len(header) + len(payload))
        with output:
            self.assertEqual(output.read(), header + payload)
        self.assertEqual(receipt['stdout_bytes'], len(header) + len(payload))
        self.assertEqual(receipt['stderr_bytes'], 0)
        self.assertEqual(receipt['stderr_sha256'], hashlib.sha256(b'').hexdigest())
        self.assertTrue(receipt['local_child_reaped'])
        self.assertGreaterEqual(receipt['local_child_cpu_seconds'], 0)

    def test_short_chunk_generator_and_empty_chunks(self):
        header = frame({'ok': True})
        source = f'import sys; assert sys.stdin.buffer.read()==b"abc"; sys.stdout.buffer.write({header!r})'
        output, _ = self.exchange(source, [b'', b'a', b'', b'bc', b''])
        with output:
            self.assertEqual(output.read(), header)

    def test_stderr_is_hash_and_count_only(self):
        secret = b'fixture-private-token-for-redaction'
        header = frame({'ok': True})
        source = f'import os; os.read(0,1); os.write(2,{secret!r}); os.write(1,{header!r})'
        output, receipt = self.exchange(source)
        output.close()
        self.assertEqual(receipt['stderr_bytes'], len(secret))
        self.assertEqual(receipt['stderr_sha256'], hashlib.sha256(secret).hexdigest())
        self.assertNotIn(secret.decode(), json.dumps(receipt))

    def test_stderr_limit_exact_boundary_accepted(self):
        header = frame({'ok': True})
        source = f'import sys; sys.stderr.buffer.write(b"e"*65536); sys.stderr.buffer.flush(); sys.stdout.buffer.write({header!r})'
        output, receipt = self.exchange(source)
        output.close()
        self.assertEqual(receipt['stderr_bytes'], transport.STDERR_BYTES)

    def test_stderr_flood_terminates_and_redacts(self):
        secret = 'fixture-secret-do-not-log'
        source = f'import os; value={secret.encode()!r}*4096\nwhile True: os.write(2,value)'
        receipt = self.rejected(source)
        self.assertGreater(receipt['stderr_bytes'], transport.STDERR_BYTES)
        self.assertNotIn(secret, json.dumps(receipt))

    def test_stdout_flood_terminates(self):
        header = frame({'ok': True})
        source = f'import os; os.write(1,{header!r})\nwhile True: os.write(1,b"x"*65536)'
        receipt = self.rejected(source, maximum=len(header) + 31)
        self.assertGreater(receipt['stdout_bytes'], len(header) + 31)

    def test_invalid_frame_length_terminates_without_waiting_for_eof(self):
        for size in (0, CONTROL_BYTES + 1, 0xffffffff):
            with self.subTest(size=size):
                source = f'import os,time; os.write(1,{struct.pack("!I", size)!r}); time.sleep(30)'
                start = time.monotonic()
                self.rejected(source)
                self.assertLess(time.monotonic() - start, 1)

    def test_noncanonical_or_duplicate_control_terminates_early(self):
        for data in (b'{"z": 1}', b'{"x":1,"x":2}', b'{"x":NaN}', b'not-json'):
            with self.subTest(data=data):
                wire = struct.pack('!I', len(data)) + data
                source = f'import os,time; os.write(1,{wire!r}); time.sleep(30)'
                self.rejected(source)

    def test_nonzero_exit_rejected_even_with_valid_frame(self):
        header = frame({'ok': True})
        self.rejected(f'import os; os.write(1,{header!r}); os._exit(7)')

    def test_hung_child_deadline_is_absolute_and_reaped(self):
        self.rejected('import time; time.sleep(30)', seconds=0.2, kind=TimeoutError)

    def test_active_output_does_not_extend_absolute_deadline(self):
        header = frame({'ok': True})
        source = f'import os,time; os.write(1,{header!r})\nwhile True:\n os.write(2,b"."); time.sleep(.01)'
        start = time.monotonic()
        self.rejected(source, seconds=0.2, kind=TimeoutError)
        self.assertLess(time.monotonic() - start, 1)

    def test_unverified_reap_never_reports_measured_zero_cpu(self):
        real_reap = transport._reap
        reaped = set()

        def lost_wait_evidence(child, deadline):
            # Actually reap the fixture so the test itself leaks no process,
            # then model unavailable wait4 evidence at the controller boundary.
            if child.pid not in reaped:
                real_reap(child, deadline)
                reaped.add(child.pid)
            raise ChildProcessError('synthetic unavailable wait evidence')

        header = frame({'ok': True})
        with patch.object(transport, '_reap', side_effect=lost_wait_evidence):
            with self.assertRaises(ValueError) as caught:
                self.exchange(f'import os; os.write(1,{header!r})')
        receipt = caught.exception.receipt
        self.assertFalse(receipt['local_child_reaped'])
        self.assertIsNone(receipt['local_child_cpu_seconds'])
        self.assertEqual(receipt['escaped_descendant_cleanup'], 'unverified')

    def test_child_exit_with_descendant_holding_pipe_is_bounded(self):
        pid_path = self.root / 'descendant.pid'
        header = frame({'ok': True})
        source = (
            'import os,time\n'
            'pid=os.fork()\n'
            'if pid==0:\n'
            f' open({str(pid_path)!r},"w").write(str(os.getpid()))\n'
            ' time.sleep(30)\n'
            'else:\n'
            f' os.write(1,{header!r})\n'
            ' os._exit(0)\n'
        )
        receipt = self.rejected(source, seconds=0.2, kind=TimeoutError)
        self.assertTrue(receipt['local_child_reaped'])
        pid = int(pid_path.read_text())
        # A killed orphan may briefly remain a zombie until the host reaper
        # collects it. Either absence or zombie demonstrates the PG kill.
        status = Path(f'/proc/{pid}/stat')
        until = time.monotonic() + 0.5
        while status.exists() and status.read_text().split()[2] != 'Z' and time.monotonic() < until:
            time.sleep(0.005)
        try:
            if status.exists():
                self.assertEqual(status.read_text().split()[2], 'Z')
        finally:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.reap_fixture_orphan(pid)

    def test_setsid_escape_is_reported_unverified_and_fixture_cleans_it(self):
        pid_path = self.root / 'escaped.pid'
        source = (
            'import os,time\n'
            'pid=os.fork()\n'
            'if pid==0:\n'
            ' os.setsid()\n'
            f' open({str(pid_path)!r},"w").write(str(os.getpid()))\n'
            ' time.sleep(30)\n'
            'else:\n'
            ' time.sleep(30)\n'
        )
        try:
            receipt = self.rejected(source, seconds=0.3, kind=TimeoutError)
            pid = int(pid_path.read_text())
            self.assertEqual(receipt['escaped_descendant_cleanup'], 'unverified')
            self.assertNotEqual(Path(f'/proc/{pid}/stat').read_text().split()[2], 'Z')
        finally:
            if pid_path.exists():
                try:
                    os.kill(int(pid_path.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.reap_fixture_orphan(int(pid_path.read_text()))

    def test_spawn_environment_excludes_home_agent_and_injected_variables(self):
        header = frame({'ok': True})
        source = (
            'import os,sys; '
            'assert set(os.environ)<=set(("PATH","LANG","LC_CTYPE")); '
            'assert os.environ["PATH"]=="/usr/bin:/bin"; '
            'assert os.environ["LANG"]=="C"; '
            f'sys.stdout.buffer.write({header!r})'
        )
        with patch.dict(os.environ, {'HOME': '/fixture-secret', 'SSH_AUTH_SOCK': '/fixture-agent',
                                     'RWSP_INJECTED': 'secret'}):
            output, _ = self.exchange(source)
        output.close()

    def test_strict_ssh_fixed_argv_and_command(self):
        argv = transport.ssh_argv('fixture.example', 'operator', self.identity, self.hosts)
        self.assertEqual(argv[:4], ['/usr/bin/ssh', '-F', '/dev/null', '-T'])
        self.assertEqual(argv[-5:], ['-l', 'operator', '--', 'fixture.example', REMOTE_COMMAND])
        options = {argv[index + 1] for index, value in enumerate(argv[:-1]) if value == '-o'}
        for option in ('GlobalKnownHostsFile=/dev/null', 'StrictHostKeyChecking=yes',
                       'IdentityAgent=none', 'ProxyCommand=none', 'ProxyJump=none',
                       'ControlMaster=no', 'ControlPath=none', 'PermitLocalCommand=no',
                       'PasswordAuthentication=no', 'KbdInteractiveAuthentication=no',
                       'ForwardAgent=no', 'ForwardX11=no', 'BatchMode=yes',
                       'IdentitiesOnly=yes', 'ClearAllForwardings=yes',
                       'UpdateHostKeys=no', 'ConnectTimeout=10', 'ServerAliveInterval=5',
                       'ServerAliveCountMax=1'):
            self.assertIn(option, options)
        self.assertIn('IdentityFile=' + str(self.identity), options)
        self.assertIn('UserKnownHostsFile=' + str(self.hosts), options)

    def test_endpoint_option_injection_and_root_rejected(self):
        for host in ('-oProxyCommand=x', 'host;id', 'x\ny', 'user@host', '', 'x y'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                transport.ssh_argv(host, 'operator', self.identity, self.hosts)
        for user in ('root', '-oProxyCommand=x', 'a b', 'a\nb', ''):
            with self.subTest(user=user), self.assertRaises(ValueError):
                transport.ssh_argv('fixture.example', user, self.identity, self.hosts)

    def test_local_pin_permissions_type_links_and_ancestor_links_rejected(self):
        self.identity.chmod(0o644)
        with self.assertRaises(ValueError):
            transport.ssh_argv('fixture.example', 'operator', self.identity, self.hosts)
        self.identity.chmod(0o600)
        link = self.root / 'alias'
        link.symlink_to(self.identity)
        with self.assertRaises(OSError):
            transport.ssh_argv('fixture.example', 'operator', link, self.hosts)
        link.unlink()
        link.hardlink_to(self.identity)
        with self.assertRaises(ValueError):
            transport.ssh_argv('fixture.example', 'operator', self.identity, self.hosts)
        link.unlink()
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(OSError):
            transport.ssh_argv('fixture.example', 'operator', link / 'identity', self.hosts)
        with self.assertRaises(ValueError):
            transport.ssh_argv('fixture.example', 'operator', Path('relative'), self.hosts)
        self.identity.unlink()
        os.mkfifo(self.identity, 0o600)
        with self.assertRaises(ValueError):
            transport.ssh_argv('fixture.example', 'operator', self.identity, self.hosts)

    def test_production_connection_gate_fails_before_spawn(self):
        self.assertIs(transport.CONNECTIONS_ENABLED, False)
        with patch.object(transport.subprocess, 'Popen') as spawn:
            with self.assertRaises(PermissionError):
                transport._endpoint('fixture.example', 'operator', self.identity, self.hosts, 'a' * 64)
        spawn.assert_not_called()

    def _receiver_alarm_fixture(self, payload, *, awaiting_eof=False):
        package_root = str(Path(__file__).resolve().parents[1])
        source = (
            'import os,sys\n'
            f'sys.path.insert(0,{package_root!r})\n'
            'from rwsp import remote_receiver as receiver\n'
            'receiver.RECEIVER_SECONDS=0.1\n'
            f'receiver.RECEIVER_ROOT={str(self.root)!r}\n'
            'receiver.installed_identity=lambda: "a"*64\n'
        )
        if awaiting_eof:
            source += (
                'original=receiver._collect\n'
                'def collect(*args):\n'
                ' os.write(2,b"awaiting-eof")\n'
                ' return original(*args)\n'
                'receiver._collect=collect\n'
            )
        source += 'receiver.serve(sys.stdin.buffer,sys.stdout.buffer)\n'
        child = subprocess.Popen([sys.executable, '-I', '-c', source], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 env=transport.ENVIRONMENT, start_new_session=True)
        start = time.monotonic()
        try:
            child.stdin.write(payload)
            child.stdin.flush()
            # Deliberately retain the writer: neither read(4) nor EOF can
            # complete unless the independent process alarm terminates it.
            self.assertEqual(child.wait(timeout=2), 124)
            self.assertLess(time.monotonic() - start, 1)
            self.assertEqual(child.stdout.read(), b'')
            self.assertEqual(child.stderr.read(), b'awaiting-eof' if awaiting_eof else b'')
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=2)
            for pipe in (child.stdin, child.stdout, child.stderr):
                pipe.close()

    @unittest.skipIf(os.geteuid() == 0, 'production receiver correctly refuses root')
    def test_receiver_alarm_terminates_blocked_control_reads(self):
        for partial in (b'', b'\x00\x00'):
            with self.subTest(partial=partial):
                self._receiver_alarm_fixture(partial)

    @unittest.skipIf(os.geteuid() == 0, 'production receiver correctly refuses root')
    def test_receiver_alarm_terminates_collect_waiting_for_eof(self):
        request = {'schema_version': 1, 'operation': 'collect', 'owner': 'fixture',
                   'run_id': 'fixture-run', 'receiver_sha256': 'a' * 64,
                   'stage_receipt_sha256': 'b' * 64, 'artifact_manifest_sha256': 'c' * 64}
        self._receiver_alarm_fixture(frame(request), awaiting_eof=True)

    def test_wire_truncation_trailing_duplicate_and_canonical_boundaries(self):
        deadline = time.monotonic() + 2
        valid = frame({'a': 1})
        reader = Reader(io.BytesIO(valid), len(valid), deadline)
        self.assertEqual(reader.control(), {'a': 1})
        reader.eof()
        for invalid in (valid[:3], valid[:-1], struct.pack('!I', 0),
                        struct.pack('!I', CONTROL_BYTES + 1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Reader(io.BytesIO(invalid), CONTROL_BYTES + 4, deadline).control()
        reader = Reader(io.BytesIO(valid + b'x'), len(valid) + 1, deadline)
        reader.control()
        with self.assertRaises(ValueError):
            reader.eof()


if __name__ == '__main__':
    unittest.main()
