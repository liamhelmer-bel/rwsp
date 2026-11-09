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
