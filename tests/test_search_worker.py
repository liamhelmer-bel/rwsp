"""Pipe/process tests only; no model, endpoint or network."""
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from rwsp.search_worker import Resident, WorkerFailure, process_cpu


class SearchWorkerTests(unittest.TestCase):
    def worker(self, code):
        popen = subprocess.Popen
        def launch(args, **kwargs):
            return popen([sys.executable, '-u', '-c', code], **kwargs)
        with patch('rwsp.search_worker.subprocess.Popen', side_effect=launch):
            return Resident(Path(sys.executable), heartbeat=lambda *a, **kw: None)

    def test_success_and_first_call_includes_startup_interval(self):
        worker = self.worker('import sys,json\nfor line in sys.stdin: print(json.dumps({"status":"ok"}),flush=True)')
        worker.create_monotonic -= .1
        try:
            result, elapsed, cpu = worker.call({'action': 'test'}, seconds=2, cpu_seconds=5)
            self.assertEqual(result['status'], 'ok')
            self.assertGreaterEqual(elapsed, .1)
            self.assertGreaterEqual(cpu, 0)
            result, elapsed, cpu = worker.call({'action': 'test'}, seconds=2, cpu_seconds=5)
            self.assertLess(elapsed, .1)
        finally:
            worker.close()

    def test_nonreading_stdin_cannot_block_send_past_deadline(self):
        worker = self.worker('import time\ntime.sleep(5)')
        start = time.monotonic()
        with self.assertRaises(WorkerFailure) as caught:
            worker.call({'payload': 'x' * 900000}, seconds=.15, cpu_seconds=5, endpoint=True)
        self.assertLess(time.monotonic() - start, 1)
        self.assertTrue(caught.exception.unknown_quiescence)
        self.assertGreaterEqual(caught.exception.elapsed, .15)
        self.assertIsNotNone(caught.exception.conservative_cpu)
        self.assertTrue(worker.errors.closed)

    def test_non_object_and_rejected_result_cleanup_and_cost(self):
        for result in ('[]', '{"status":"error","error":"no"}', 'not JSON'):
            worker = self.worker('import sys,time\nsys.stdin.readline()\nprint(' + repr(result) + ',flush=True)\ntime.sleep(5)')
            with self.assertRaises(WorkerFailure) as caught:
                worker.call({}, seconds=2, cpu_seconds=5)
            self.assertTrue(worker.closed)
            self.assertTrue(worker.process.stdin.closed)
            self.assertGreater(caught.exception.elapsed_seconds, 0)
            self.assertIsNotNone(caught.exception.process_cpu_seconds)

    def test_cpu_read_and_prlimit_errors_close_resources(self):
        for target in ('rwsp.search_worker.process_cpu', 'rwsp.search_worker.resource.prlimit'):
            worker = self.worker('import time\ntime.sleep(5)')
            with patch(target, side_effect=OSError('test failure')):
                with self.assertRaises(WorkerFailure) as caught:
                    worker.call({}, seconds=2, cpu_seconds=5)
            self.assertTrue(worker.closed)
            self.assertTrue(worker.errors.closed)
            self.assertGreaterEqual(caught.exception.conservative_cpu_seconds, 0)

    def test_slow_parser_is_inside_total_deadline(self):
        worker = self.worker('import sys,time\nsys.stdin.readline()\nprint("{\\"status\\":\\"ok\\"}",flush=True)\ntime.sleep(5)')
        from rwsp.targets import strict_json
        def slow(data):
            time.sleep(.15)
            return strict_json(data)
        with patch('rwsp.search_worker.strict_json', side_effect=slow):
            with self.assertRaises(WorkerFailure):
                worker.call({}, seconds=.1, cpu_seconds=5)
        self.assertTrue(worker.closed)

    def test_forbidden_descendant_rejected_without_cpu_aggregation_claim(self):
        worker = self.worker('import sys,subprocess,time\nsys.stdin.readline()\nsubprocess.Popen([sys.executable,"-c","import time;time.sleep(5)"])\ntime.sleep(5)')
        with self.assertRaises(WorkerFailure) as caught:
            worker.call({}, seconds=2, cpu_seconds=5)
        self.assertIn('descendant', str(caught.exception))
        self.assertTrue(caught.exception.unknown_quiescence)

    def test_budget_exhausted_is_normal_response(self):
        worker = self.worker('import sys,time\nsys.stdin.readline()\nprint("{\\"status\\":\\"budget_exhausted\\"}",flush=True)\ntime.sleep(5)')
        try:
            result, _, _ = worker.call({}, seconds=2, cpu_seconds=5)
            self.assertEqual(result['status'], 'budget_exhausted')
        finally:
            worker.close()


if __name__ == '__main__':
    unittest.main()
