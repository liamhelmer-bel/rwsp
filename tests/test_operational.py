"""Operational limits without loading target models."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from rwsp.operational import bounded_worker, committed_protocol, verify_files


class OperationalTests(unittest.TestCase):
    def test_worker_deadline_and_bad_output(self):
        result = bounded_worker([sys.executable, '-c', 'import time;time.sleep(3)'], .1, 100)
        self.assertEqual(result['status'], 'timeout')
        for body in ['print("not json")', 'print("[]")', 'print("{}")']:
            self.assertEqual(bounded_worker([sys.executable, '-c', body], 2, 100)['status'], 'error')

    def test_worker_output_limit_and_exit(self):
        self.assertEqual(bounded_worker([sys.executable, '-c', 'print("x"*101)'], 2, 100)['status'], 'error')
        self.assertEqual(bounded_worker([sys.executable, '-c', 'raise SystemExit(7)'], 2, 100)['returncode'], 7)
        self.assertEqual(bounded_worker([sys.executable, '-c', 'print(\'{"status":"ok"}\')'], 2, 100)['status'], 'ok')

    def test_manifest_checks_bytes_and_size(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'file').write_bytes(b'ok')
            manifest = root/'manifest.json'
            manifest.write_text(json.dumps({'files':[{'path':'file','size_bytes':2,
                'sha256':hashlib.sha256(b'ok').hexdigest()}]}))
            with patch('rwsp.operational.ROOT', root):
                verify_files(manifest)
                (root/'file').write_bytes(b'no')
                with self.assertRaises(ValueError): verify_files(manifest)

    def test_protocol_must_equal_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git','init','-q',str(root)],check=True)
            (root/'protocol.toml').write_text('seed = 0\n')
            subprocess.run(['git','add','.'],cwd=root,check=True)
            subprocess.run(['git','-c','user.name=Test','-c','user.email=test@example.invalid',
                'commit','-qm','fixture'],cwd=root,check=True)
            with patch('rwsp.operational.ROOT', root):
                self.assertEqual(committed_protocol(root/'protocol.toml')['seed'], 0)
                (root/'protocol.toml').write_text('seed = 1\n')
                with self.assertRaises(ValueError): committed_protocol(root/'protocol.toml')
