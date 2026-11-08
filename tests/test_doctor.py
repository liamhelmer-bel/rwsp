"""Exercise doctor against an actual loopback server, including failure boundaries."""

from contextlib import chdir, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import tempfile
import unittest
from unittest.mock import patch

from rwsp.doctor import MAX_RESPONSE_BYTES, bounded_probe, doctor, local_base_url, resource_snapshot


@contextmanager
def endpoint(mode="ok"):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            calls.append(("GET", self.path))
            if mode == "slow":
                time.sleep(0.5)
            if mode == "drip":
                self.send_response(200)
                self.end_headers()
                try:
                    for _ in range(50):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            if mode == "redirect":
                self.send_response(302)
                self.send_header("Location", "http://example.com/secret")
                self.end_headers()
                return
            self.send_response(503 if mode == "http" else 200)
            self.end_headers()
            content = {
                "ok": b'{"data":[{"id":"test-model"}]}',
                "empty": b'{"data":[]}', "shape": b'{"data":[{"id":3}]}',
                "json": b'not JSON', "large": b' ' * (MAX_RESPONSE_BYTES + 1),
            }.get(mode, b'{"data":[{"id":"test-model"}]}')
            try:
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("POST", self.path, body))
            self.send_response(200)
            self.end_headers()
            content = None if mode == "bad-smoke" else "OK"
            self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class DoctorTests(unittest.TestCase):
    def test_local_urls(self):
        self.assertEqual(local_base_url("http://localhost:8000/v1/"), "http://127.0.0.1:8000/v1")
        self.assertEqual(local_base_url("http://[::1]:8000/v1"), "http://[::1]:8000/v1")
        for url in ("https://127.0.0.1/v1", "http://example.com/v1", "http://192.168.1.1/v1",
                    "http://127.0.0.1.evil/v1", "http://u:secret@127.0.0.1/v1",
                    "http://127.0.0.1/v1?token=secret", "http://127.0.0.1/v1#secret",
                    "http://127.0.0.1:99999/v1", "http://127.0.0.1:0/v1", "http://[bad/v1"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                local_base_url(url)

    def test_discovery_and_bounded_smoke_no_proxy(self):
        with endpoint() as (url, calls), patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            report = doctor(url, 3, True, "test-model", Path.cwd())
        self.assertEqual(report["endpoint"]["status"], "ok")
        self.assertEqual(report["endpoint"]["smoke"], "ok")
        self.assertEqual(len(calls), 2)
        body = calls[1][2]
        self.assertEqual(body["max_tokens"], 16)
        self.assertEqual(body["temperature"], 0)
        self.assertFalse(body["stream"])
        self.assertNotIn("OK", json.dumps(report))
        self.assertEqual(report["evidence"], "operational_observation")

    def test_bad_responses_and_redirects(self):
        for mode, error in (("empty", "1..100"), ("shape", "ID"), ("json", "malformed JSON"),
                            ("large", "1 MiB"), ("redirect", "redirect refused"),
                            ("http", "HTTP status 503"), ("bad-smoke", "nonempty message")):
            with self.subTest(mode=mode), endpoint(mode) as (url, calls):
                report = doctor(url, 3, mode == "bad-smoke", None, Path.cwd())
                self.assertEqual(report["status"], "error")
                self.assertIn(error, report["endpoint"]["error"])
                self.assertLessEqual(len(calls), 2)

    def test_missing_model_never_generates(self):
        with endpoint() as (url, calls):
            report = doctor(url, 3, True, "absent", Path.cwd())
        self.assertIn("absent", report["endpoint"]["error"])
        self.assertEqual(len(calls), 1)

    def test_deadline_includes_slow_stream(self):
        for mode in ("slow", "drip"):
            with self.subTest(mode=mode), endpoint(mode) as (url, _):
                start = time.monotonic()
                report = doctor(url, 0.2, False, None, Path.cwd())
                self.assertLess(time.monotonic() - start, 1.5)
                self.assertEqual(report["status"], "error")
                self.assertIn("deadline", report["endpoint"]["error"])

    def test_worker_output_failures_are_clean(self):
        for output in ("private malformed output", "[", "[]", "null", "{}",
                       '{"status":"private status"}', '{"status":[]}'):
            with self.subTest(output=output), patch("rwsp.doctor.subprocess.run") as worker:
                worker.return_value = subprocess.CompletedProcess([], 0, output, "private stderr")
                report = bounded_probe("http://127.0.0.1/v1", 3, False, None)
                self.assertEqual(report["status"], "error")
                self.assertIn("worker returned", report["error"])
                self.assertNotIn("private", json.dumps(report))
        with patch("rwsp.doctor.subprocess.run") as worker:
            worker.return_value = subprocess.CompletedProcess([], 1, "private stdout", "private stderr")
            self.assertEqual(bounded_probe("http://127.0.0.1/v1", 3, False, None),
                             {"status": "error", "error": "endpoint probe worker failed"})

    def test_worker_ignores_caller_directory_and_pythonpath(self):
        with tempfile.TemporaryDirectory() as folder, endpoint() as (url, _):
            root = Path(folder)
            marker = root / "injected"
            injection = f"from pathlib import Path; Path({str(marker)!r}).touch()"
            (root / "sitecustomize.py").write_text(injection)
            (root / "rwsp").mkdir()
            (root / "rwsp" / "__init__.py").write_text("")
            (root / "rwsp" / "doctor.py").write_text(injection)
            with chdir(root), patch.dict(os.environ, {"PYTHONPATH": str(root)}):
                report = doctor(url, 3, False, None, root)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["endpoint"]["models"], ["test-model"])
            self.assertFalse(marker.exists())

    def test_refused_connection(self):
        with endpoint() as (url, _):
            pass
        self.assertIn("network", doctor(url, 3, False, None, Path.cwd())["endpoint"]["error"])

    def test_timeout_validation(self):
        for timeout in (0, -1, 61, float("nan"), float("inf")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                doctor("http://127.0.0.1/v1", timeout, False, None, Path.cwd())

    def test_unavailable_resources_stay_missing(self):
        with patch("rwsp.doctor.Path.read_text", side_effect=OSError), patch("rwsp.doctor.shutil.disk_usage", side_effect=OSError):
            report = resource_snapshot(Path.cwd())
        self.assertIsNone(report["memory"])
        self.assertIsNone(report["disk"])
        self.assertEqual(len(report["warnings"]), 2)
        self.assertEqual(report["training_backend"], "untested")

    def test_existing_split_cli_still_freezes_and_verifies(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = []
            for name in ("reward", "held-out", "final"):
                path = root / (name + ".jsonl")
                path.write_text(json.dumps({"id": name, "input": name, "answer": "answer"}) + "\n")
                args.extend(["--" + name, str(path)])
            args.extend(["--manifest", str(root / "manifest.json")])
            for command in ("freeze-splits", "verify-splits"):
                result = subprocess.run([sys.executable, "-m", "rwsp", command, *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_cli_success_and_failure(self):
        with endpoint() as (url, _):
            good = subprocess.run([sys.executable, "-m", "rwsp", "doctor", "--base-url", url], capture_output=True, text=True)
            bad = subprocess.run([sys.executable, "-m", "rwsp", "doctor", "--base-url", url, "--model", "absent"], capture_output=True, text=True)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["endpoint"]["models"], ["test-model"])
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stdout)["status"], "error")
