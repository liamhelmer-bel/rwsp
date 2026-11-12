"""Full frozen-table/192-source synthetic tests; never invoke fixed execution targets."""
import ast
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
from rwsp import rocm_prepare_provenance as provenance
from rwsp.rocm_prepare_binding import _CLOSURE_V5 as accepted


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        manifest = json.loads(accepted.ACCEPTED.read_bytes())
        self.assertEqual(len(manifest['files']), 192)
        for row in manifest['files']:
            target = self.root / row['path']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(accepted.ROOT / row['path'], target)
        target = self.root / accepted.ACCEPTED.relative_to(accepted.ROOT)
        target.parent.mkdir(parents=True)
        shutil.copy2(accepted.ACCEPTED, target)
        self.protocol = self.root / 'protocol.toml'
        self.protocol.write_bytes((HERE / 'protocol.toml').read_bytes())
        self.binding = types.SimpleNamespace(**{name: getattr(accepted, name) for name in
            ('UID', 'GID', 'ACCEPTED', 'REVIEW', 'RAW_REVIEWS', 'EVIDENCE_SEALS', 'fixed_protocol')})
        self.binding.ROOT = self.root
        self.binding.PROTOCOL = self.protocol
        self.binding.EVIDENCE = self.root / 'runs/fixture-never-created'
        self.guard = runpy.run_path(str(HERE / 'launch.py'), run_name='synthetic_source_guard')
        self.source = self.guard['source_before_imports']
        self.source.__globals__['ROOT'] = self.root

    def admit(self):
        with patch.object(provenance.identity, 'source_commit', return_value='synthetic-head'):
            return provenance.admission(self.binding, time.monotonic() + 30)

    def test_full_toml_all_192_source_and_review_pins(self):
        result = self.admit()
        seal = json.loads(accepted.REVIEW.read_bytes())
        self.assertEqual(result['source_files'], seal['source_files'])
        self.assertEqual(len(result['source_files']), 192)
        self.assertEqual(result['execution_head'], 'synthetic-head')
        self.assertEqual(result['protocol_sha256'], hashlib.sha256(self.protocol.read_bytes()).hexdigest())
        self.source(time.monotonic() + 30)
        self.assertFalse(self.binding.EVIDENCE.exists())

    def test_source_drift_refused_by_both_independent_boundaries(self):
        with (self.root / 'rwsp/rocm_closure_diagnostic.py').open('ab') as output:
            output.write(b'\n# synthetic drift\n')
        for check in (self.admit, lambda: self.source(time.monotonic() + 30)):
            with self.assertRaises(ValueError):
                check()

    def test_extra_importable_source_refused(self):
        (self.root / 'rwsp/unreviewed_fixture.py').write_text('')
        for check in (self.admit, lambda: self.source(time.monotonic() + 30)):
            with self.assertRaises(ValueError):
                check()

    def test_real_preparation_table_change_refused(self):
        payload = self.protocol.read_text()
        self.assertIn('"main_seconds" = 600', payload)
        self.protocol.write_text(payload.replace('"main_seconds" = 600', '"main_seconds" = 601', 1))
        with self.assertRaisesRegex(ValueError, 'frozen preparation contract'):
            self.admit()


class ExternalMetadataTests(unittest.TestCase):
    def exercise(self, drift=None):
        guard = runpy.run_path(str(HERE / 'launch.py'), run_name='synthetic_external_metadata')
        inputs = guard['external_inputs']
        g = inputs.__globals__
        source = json.loads(accepted.REVIEW.read_bytes())
        pin = lambda path: {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size_bytes': path.stat().st_size}
        raw = b'synthetic protocol review receipt'
        approval = {'status': 'GO', 'protocol_sha256': g['PROTOCOL_SHA'],
                    'protocol_freeze_commit': 'synthetic-freeze', 'raw_path': '/synthetic/review.jsonl',
                    'raw_size_bytes': len(raw), 'raw_sha256': hashlib.sha256(raw).hexdigest()}
        approval_bytes = json.dumps(approval).encode()
        release = {'execution_head': 'synthetic-head', 'freeze_commit': 'synthetic-freeze',
                   'protocol_sha256': g['PROTOCOL_SHA'],
                   'source_sha256': hashlib.sha256(json.dumps(source['source_files'], sort_keys=True,
                       separators=(',', ':'), allow_nan=False).encode()).hexdigest(),
                   'protocol_review_sha256': hashlib.sha256(approval_bytes).hexdigest(),
                   'released': True, 'files': {name: pin(HERE / name) for name in
                       ('launch.py', 'external-postcheck.py', 'execution-recipe.json')}}
        interpreter = b'synthetic interpreter identity'
        original_read, original_digest = g['bounded'], g['digest']
        observed = []
        def read(path, limit, deadline):
            path = Path(path)
            observed.append(str(path))
            if path == g['RELEASE']:
                return json.dumps(release).encode()
            if path == g['REVIEW']:
                return approval_bytes
            if path == Path('/synthetic/review.jsonl'):
                return raw
            if path == Path(g['INTERPRETER']):
                return interpreter
            data = original_read(path, limit, deadline)
            return data + b'fixture drift' if drift == str(path) else data
        def digest(data):
            if data is interpreter:
                return '6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e'
            return original_digest(data)
        def git(argv, **kwargs):
            args = argv[3:]
            if args == ['rev-parse', 'HEAD']:
                payload = b'synthetic-head\n'
            elif args in (['status', '--porcelain'], ['merge-base', '--is-ancestor', 'synthetic-freeze', 'synthetic-head']):
                payload = b''
            elif args == ['show', 'synthetic-freeze:experiments/20261112-rocm-context-closure-preparation-v5/protocol.toml']:
                payload = (HERE / 'protocol.toml').read_bytes()
            else:
                raise AssertionError('unexpected synthetic Git command')
            return types.SimpleNamespace(returncode=0, stdout=payload, stderr=b'')
        g.update(bounded=read, digest=digest, len=lambda value: 21609352 if value is interpreter else len(value))
        with patch.object(g['os'], 'getresuid', return_value=(1001,) * 3), \
             patch.object(g['os'], 'getresgid', return_value=(1004,) * 3), \
             patch.object(g['os'], 'getgroups', return_value=[1002, 1004, 1005]), \
             patch.object(g['subprocess'], 'run', side_effect=git):
            result = inputs(time.monotonic() + 30)
        return result, observed

    def test_full_review_inventory_and_48_protocols(self):
        result, observed = self.exercise()
        recipe = json.loads((HERE / 'execution-recipe.json').read_bytes())
        self.assertEqual(len(recipe['old_protocols']), 48)
        for pin in recipe['review_inventory']:
            self.assertIn(pin['path'], observed)
        self.assertEqual(result['execution_head'], 'synthetic-head')

    def test_postcheck_metadata_boundaries_equal_tested_guard(self):
        def functions(path):
            return {node.name: ast.dump(node, include_attributes=False)
                    for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef)}
        guard = functions(HERE / 'launch.py')
        postcheck = functions(HERE / 'external-postcheck.py')
        for name in ('digest', 'check', 'bounded', 'source_before_imports', 'strict', 'external_inputs'):
            self.assertEqual(guard[name], postcheck[name], name)

    def test_supplementary_quality_receipt_drift_refused(self):
        recipe = json.loads((HERE / 'execution-recipe.json').read_bytes())
        with self.assertRaisesRegex(ValueError, 'review inventory drift'):
            self.exercise(recipe['supplementary_code_reviews'][0]['path'])

    def test_historical_protocol_drift_refused(self):
        with self.assertRaisesRegex(ValueError, 'historical protocol drift'):
            self.exercise(str(accepted.ROOT / 'experiments/20261112-rocm-context-early-preparation-v4/protocol.toml'))


if __name__ == '__main__':
    unittest.main()
