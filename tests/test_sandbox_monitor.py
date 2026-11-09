"""Trusted monitor IO tests use synthetic cgroup files; no service is launched."""
import json
from pathlib import Path
import tempfile
import unittest

from rwsp.sandbox_monitor import LIMITS, counters, snapshot, write_exclusive


class MonitorTests(unittest.TestCase):
    def test_collects_attributed_events_without_candidate_input(self):
        unit = 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in LIMITS:
                (root / name).write_text('123')
            for name, value in {'memory.events': 'oom 1\noom_kill 1\n', 'pids.events': 'max 2\n',
                                'cpu.stat': 'usage_usec 5000000\n'}.items():
                (root / name).write_text(value)
            result = snapshot(root, unit, {'SERVICE_RESULT': 'oom-kill', 'EXIT_CODE': 'killed', 'EXIT_STATUS': '9'})
            self.assertEqual(result['service_result'], 'oom-kill')
            self.assertEqual(result['counters']['memory.events']['oom_kill'], 1)
            self.assertEqual(result['counters']['pids.events']['max'], 2)
            output = root / (unit + '.json')
            write_exclusive(output, result)
            self.assertEqual(json.loads(output.read_text()), result)
            with self.assertRaises(FileExistsError):
                write_exclusive(output, result)

    def test_host_cpu_stat_dotted_keys_and_all_counter_fields(self):
        text = ('usage_usec 41995963358\nuser_usec 33539610908\nsystem_usec 8456352449\n'
                'nice_usec 7727000\ncore_sched.force_idle_usec 0\nnr_periods 0\n'
                'nr_throttled 0\nthrottled_usec 0\nnr_bursts 0\nburst_usec 0\n')
        parsed = counters(text)
        self.assertEqual(len(parsed), 10)
        self.assertEqual(parsed['core_sched.force_idle_usec'], 0)
        self.assertEqual(parsed['usage_usec'], 41995963358)

    def test_read_only_host_cgroup_counter_format(self):
        from rwsp.sandbox_monitor import bounded_text
        root = Path('/sys/fs/cgroup/system.slice')
        names = ('cpu.stat', 'memory.events', 'pids.events')
        if not all((root / name).is_file() for name in names):
            self.skipTest('host system.slice cgroup counters unavailable')
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(counters(bounded_text(root / name)))

    def test_bad_counters_and_output_links_are_rejected(self):
        for value in ('oom 1\noom 2', 'oom -1', 'oom 1 2', 'core..idle 0', '.idle 0', 'idle. 0', 'UPPER 1', 'oom ١', 'core.idle 1\ncore.idle 2'):
            with self.assertRaises(ValueError):
                counters(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'target').write_text('untouched')
            (root / 'link').symlink_to(root / 'target')
            with self.assertRaises(FileExistsError):
                write_exclusive(root / 'link', {'status': 'ok'})
            self.assertEqual((root / 'target').read_text(), 'untouched')


class SeccompEvidenceTests(unittest.TestCase):
    def setUp(self):
        from rwsp.sandbox_monitor import SYSCALL_DENYLIST, systemd_policy_command
        self.unit = 'rwsp-phase2-sandbox-' + 'b' * 32 + '.service'
        self.raw = ('SystemCallFilter=~' + ' '.join(sorted(SYSCALL_DENYLIST)) + '\n'
                    'SystemCallArchitectures=native\nSystemCallErrorNumber=1\n')
        self.evidence = {'monitor_seccomp': 2, 'monitor_status': 'Name:\tpython3\nSeccomp:\t2',
                         'manager': {'status': 'ok', 'returncode': 0,
                                     'command': systemd_policy_command(self.unit), 'stdout': self.raw}}

    def test_exact_manager_policy_and_both_seccomp_evidence_sources(self):
        import copy
        from rwsp.sandbox_monitor import verify_seccomp, syscall_policy_digest
        self.assertEqual(verify_seccomp(self.evidence, self.unit)['policy_sha256'], syscall_policy_digest())
        changes = [('monitor_seccomp', 0), ('monitor_seccomp', 1), ('monitor_seccomp', True),
                   ('monitor_status', 'Seccomp: 0'), ('monitor_status', 'Seccomp: 1'),
                   ('monitor_status', 'Seccomp: 2\nSeccomp: 2')]
        for name, value in changes:
            evidence = copy.deepcopy(self.evidence); evidence[name] = value
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                verify_seccomp(evidence, self.unit)
        for name, value in [('status', 'error'), ('returncode', 1), ('returncode', False),
                            ('command', ['/usr/bin/systemctl', 'show', 'other.service'])]:
            evidence = copy.deepcopy(self.evidence); evidence['manager'][name] = value
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_seccomp(evidence, self.unit)

    def test_missing_extra_duplicate_override_allowlist_errno_and_abi_rejected(self):
        from rwsp.sandbox_monitor import parse_systemd_policy
        bad = [self.raw.replace('bpf ', ''), self.raw.replace('~', '~mount '),
               self.raw.replace('~', '~bpf '), self.raw.replace('bpf', 'bpf:EPERM'),
               self.raw.replace('~', ''), self.raw.replace('native', 'x86-64'),
               self.raw.replace('native', 'native x86'), self.raw.replace('Number=1', 'Number=EPERM'),
               self.raw.replace('Number=1', 'Number=0'), self.raw + 'SystemCallErrorNumber=1\n',
               self.raw + 'Unknown=value\n', self.raw.replace('SystemCallArchitectures=native\n', '')]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_systemd_policy(raw)

    def test_collector_retains_raw_negative_before_rejecting(self):
        from unittest.mock import patch
        from rwsp.sandbox_monitor import collect
        for mode in (0, 2):
            manager = {**self.evidence['manager'], 'stdout': self.raw.replace('Number=1', 'Number=0')}
            def text(path, limit=16384):
                return '0::/system.slice/' + self.unit if path.name == 'cgroup' else 'Seccomp: ' + str(mode)
            with patch('rwsp.sandbox_monitor.os.getresuid', return_value=(1001,)*3), patch('rwsp.sandbox_monitor.os.getresgid', return_value=(1004,)*3), patch('rwsp.sandbox_monitor.os.getgroups', return_value=[]), patch('rwsp.sandbox_monitor.bounded_text', side_effect=text), patch('rwsp.sandbox_monitor.snapshot', return_value={}), patch('rwsp.sandbox_monitor.systemd_policy', return_value=manager), patch('rwsp.sandbox_monitor.write_exclusive') as write:
                record = collect(self.unit, Path('/fixed') / (self.unit + '.json'))
            self.assertEqual(record['status'], 'error')
            self.assertEqual(record['seccomp']['manager']['stdout'], manager['stdout'])
            self.assertEqual(record['seccomp']['monitor_status'], 'Seccomp: ' + str(mode))
            write.assert_called_once()

    def test_systemctl_timeout_output_cap_and_failure_kill_and_reap(self):
        from unittest.mock import MagicMock, patch
        from types import SimpleNamespace
        from rwsp.sandbox_monitor import systemd_policy
        for failure in ('timeout', 'output', 'exit'):
            process = MagicMock(); process.stdout.fileno.return_value = 3
            process.poll.return_value = None
            process.wait.return_value = 1 if failure == 'exit' else -9
            selector = MagicMock()
            buffers = []
            selector.register.side_effect = lambda file, events, data: buffers.append(data)
            selector.get_map.side_effect = [True, False] if failure == 'exit' else [True, True, True, True, False]
            selector.select.side_effect = lambda timeout: [(SimpleNamespace(fileobj=process.stdout, data=buffers[0]), 1)]
            chunks = [b'x' * 4096] * 4
            moments = [0, 2] if failure == 'timeout' else [0] * 10
            with patch('rwsp.sandbox_monitor.subprocess.Popen', return_value=process) as launch, patch('rwsp.sandbox_monitor.selectors.DefaultSelector', return_value=selector), patch('rwsp.sandbox_monitor.time.monotonic', side_effect=moments), patch('rwsp.sandbox_monitor.os.read', side_effect=chunks):
                record = systemd_policy(self.unit)
            self.assertEqual(record['status'], 'error')
            self.assertLessEqual(len(record['stdout']) + len(record['stderr']), 12288)
            process.kill.assert_called_once(); self.assertTrue(process.wait.called)
            self.assertEqual(launch.call_args.args[0], self.evidence['manager']['command'])
            self.assertEqual(launch.call_args.kwargs['env']['LC_ALL'], 'C')
