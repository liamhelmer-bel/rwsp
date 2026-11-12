"""Fixed v3 authority and full on-disk admission; private synthetic fixtures only."""
import ast
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import tomllib

from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_diagnostic_v3_contract as c
from rwsp import rocm_prepare_narrow_contract as old
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_context_prepare_child as child
from rwsp import rocm_context_prepare_narrow as old_entry
from rwsp import rocm_context_prepare_narrow_child as old_child
from rwsp import rocm_context_prepare_diagnostic_v3 as entry
from rwsp import rocm_context_prepare_diagnostic_v3_child as child_entry
from rwsp import rocm_prepare_provenance as p
from rwsp import rocm_container_bundle as bundle
from rwsp import rocm_context_fs as fs
from rwsp.targets import canonical_json
from tests import test_rocm_prepare as legacy
from tests import test_rocm_prepare_successor as successor
from tests import test_rocm_preparation_diagnostic as diagnostic
from tests import test_rocm_context as context


class BindingTests(unittest.TestCase):
    def test_exact_identity_allowlist_and_deep_immutability(self):
        self.assertEqual(len(binding._ALLOWED), 4)
        self.assertIs(binding._ALLOWED[3], binding._CLOSURE_V5)
        self.assertIs(binding._ALLOWED[2], binding._EARLY_V4)
        self.assertIs(binding._ALLOWED[0], binding._SUCCESSOR)
        self.assertIs(binding._ALLOWED[1], binding._DIAGNOSTIC_V3)
        for fixed in binding._ALLOWED:
            binding._require(fixed)
            with self.assertRaises(FrozenInstanceError):
                fixed._values = ()
            with self.assertRaises(TypeError):
                fixed.PROPERTIES['TasksMax'] = '2'
            with self.assertRaises(TypeError):
                fixed.MUTATIONS['stop'][0] = 'changed'
            table = fixed.fixed_protocol()
            table['launch'][0] = 'changed'
            self.assertNotEqual(table, fixed.fixed_protocol())
            for invalid in (replace(fixed), object(), None, c, old):
                for run in (controller._run, child._main):
                    with patch.object(controller, '_bootstrap') as bootstrap, patch.object(p, 'admission') as admit:
                        with self.assertRaises(PermissionError):
                            run(invalid)
                        bootstrap.assert_not_called()
                        admit.assert_not_called()

    def test_exact_independently_spelled_identity_payloads_and_argv(self):
        root = '/home/openclaw/repos/rwsp-phase4-rocm-context-diagnostic-v3'
        attempt = '20261112-local-rocm-context-narrow-v3'
        unit = 'rwsp-phase4-rocm-context-narrow-preparation-v3.service'
        self.assertEqual((str(c.ROOT), c.ATTEMPT, c.UNIT, c.CGROUP), (root, attempt, unit, '/system.slice/' + unit))
        self.assertEqual(c.EVIDENCE, Path(root) / ('runs/rocm-context-preparation-' + attempt))
        self.assertEqual(c.OUTPUT, Path(root) / ('artifacts/rocm-context-' + attempt))
        self.assertEqual(c.PROTOCOL, Path(root) / 'experiments/20261112-rocm-context-narrow-preparation-v3/protocol.toml')
        self.assertEqual(c.ACCEPTED, Path(root) / 'docs/phase4/rocm-diagnostic-v3-accepted-source-manifest.json')
        self.assertEqual(c.REVIEW, Path(root) / 'docs/phase4/rocm-diagnostic-v3-code-review.json')
        prefix = "import sys,time; sys._rwsp_prepare_started=time.monotonic(); sys.pycache_prefix=" + repr(root + '/runs/rocm-context-preparation-' + attempt + '/bytecode-disabled') + "; sys.path.append(" + repr(root) + "); from rwsp."
        payload = prefix + 'rocm_context_prepare_diagnostic_v3_child import main; main()'
        controller_payload = prefix + 'rocm_context_prepare_diagnostic_v3 import run; run()'
        python = '/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'
        child_argv = ['/usr/bin/env', '-i', 'HOME=/home/openclaw', 'LANG=C.UTF-8', 'PATH=/usr/bin:/bin', python, '-I', '-B', '-S', '-c', payload]
        self.assertEqual(c.PAYLOAD, payload)
        self.assertEqual(c.CONTROLLER_PAYLOAD, controller_payload)
        self.assertEqual(c.CHILD, child_argv)
        self.assertEqual(c.CONTROLLER, [python, '-I', '-B', '-S', '-c', controller_payload])
        properties = {**old.PROPERTIES, 'Description': 'rwsp local ROCm context preparation ' + attempt, 'WorkingDirectory': root}
        self.assertEqual(c.PROPERTIES, properties)
        self.assertEqual(c.LAUNCH, ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--system', '--no-ask-password', '--quiet', '--service-type=exec', '--unit=' + unit] + ['--property=' + k + '=' + v for k, v in properties.items()] + ['--'] + child_argv)
        self.assertEqual(c.SHOW, ['/usr/bin/systemctl', '--system', '--no-ask-password', 'show', '--all', '--no-pager', unit])
        for name, extra in (('stop', []), ('kill', ['--kill-whom=all', '--signal=SIGKILL']), ('reset-failed', [])):
            self.assertEqual(c.MUTATIONS[name], ['/usr/bin/sudo', '-n', '/usr/bin/systemctl', '--system', '--no-ask-password', name, *extra, unit])
        self.assertEqual((c.UID, c.GID, c.GROUPS, c.MAIN_SECONDS, c.CLEANUP_SECONDS), (1001, 1004, [4, 27, 44, 993, 1004], 600, 10))
        self.assertEqual(c.RAW_REVIEWS['supervisor'], root + '/runs/reviews/rocm-diagnostic-v3-code-accepted.jsonl')
        self.assertEqual({k: v for k, v in c.RAW_REVIEWS.items() if k != 'supervisor'}, {k: v for k, v in old.RAW_REVIEWS.items() if k != 'supervisor'})
        self.assertEqual({k: v.relative_to(c.ROOT) for k, v in c.EVIDENCE_SEALS.items()}, {k: v.relative_to(old.ROOT) for k, v in old.EVIDENCE_SEALS.items()})
        self.assertNotIn('.replace(', Path(c.__file__).read_text())

    def test_frozen_tables_match_literals_and_all_other_caps_stay_equal(self):
        self.assertEqual(binding._SUCCESSOR.fixed_protocol(), old.fixed_protocol())
        self.assertEqual(binding._DIAGNOSTIC_V3.fixed_protocol(), c.fixed_protocol())
        changed = {'ROOT', 'ATTEMPT', 'EVIDENCE', 'OUTPUT', 'PROTOCOL', 'ACCEPTED', 'REVIEW',
                   'UNIT', 'DESCRIPTION', 'CGROUP', 'PROPERTIES', 'PAYLOAD', 'CHILD', 'LAUNCH',
                   'CONTROLLER_PAYLOAD', 'CONTROLLER', 'SHOW', 'MUTATIONS', 'RAW_REVIEWS', 'EVIDENCE_SEALS'}
        self.assertEqual({k for k in vars(c) if k.isupper()}, {k for k in vars(old) if k.isupper()})
        for name, value in vars(old).items():
            if name.isupper() and name not in changed:
                self.assertEqual(getattr(c, name), value, name)

    def test_entries_check_own_location_before_shared_work_and_redact(self):
        for module, name, internal, fixed, foreign in ((old_entry, 'run', '_run', binding._SUCCESSOR, c.ROOT), (old_child, 'main', '_main', binding._SUCCESSOR, c.ROOT), (entry, 'run', '_run', binding._DIAGNOSTIC_V3, old.ROOT), (child_entry, 'main', '_main', binding._DIAGNOSTIC_V3, old.ROOT)):
            self.assertEqual(list(inspect.signature(getattr(module, name)).parameters), [])
            leaf = module.__name__.split('.')[-1] + '.py'
            with patch.object(module, '__file__', str(foreign / 'rwsp' / leaf)), patch.object(module, internal) as shared, patch.object(p, 'admission') as admit:
                with self.assertRaises(SystemExit):
                    getattr(module, name)()
                shared.assert_not_called()
                admit.assert_not_called()
            with patch.object(module, '__file__', str(fixed.ROOT / 'rwsp' / leaf)), patch.object(module, internal, side_effect=ValueError('private-sentinel')) as shared:
                with self.assertRaises(SystemExit) as caught:
                    getattr(module, name)()
                shared.assert_called_once_with(fixed)
                self.assertNotIn('private-sentinel', str(caught.exception))
                self.assertTrue(caught.exception.__suppress_context__)

    def test_ast_contract_import_boundary(self):
        root = Path(__file__).resolve().parents[1]
        for path in (root / 'rwsp').glob('*.py'):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    imports = [node.module or ''] + [alias.name for alias in node.names]
                elif isinstance(node, ast.Import):
                    imports = [alias.name for alias in node.names]
                else:
                    continue
                if any('rocm_prepare_diagnostic_v3_contract' in value for value in imports):
                    self.assertEqual(path.name, 'rocm_prepare_binding.py')
        for module in (entry, child_entry):
            self.assertFalse(hasattr(module, 'c'))


class DiskAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        base = Path(__file__).resolve().parents[1]
        (base / 'runs').mkdir(exist_ok=True)
        temporary = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=base / 'runs')))
        self.root = temporary / 'repo'
        self.root.mkdir(mode=0o700)
        self.deadline = time.monotonic() + 30
        # Copy the complete actual source union; no source/review/read mocks.
        self.paths = []
        for prefix in ('rwsp', 'tests'):
            for source in sorted((base / prefix).rglob('*')):
                if source.is_file() and '__pycache__' not in source.parts:
                    relative = source.relative_to(base)
                    destination = self.root / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
                    destination.chmod(source.stat().st_mode & 0o777)
                    self.paths.append(relative)
        def git(*args):
            return subprocess.run(['/usr/bin/git', '-C', str(self.root), *args], check=True, capture_output=True, timeout=5).stdout.decode().strip()
        git('init', '--quiet', '--separate-git-dir=' + str(temporary / 'git-admin'))
        git('add', 'rwsp', 'tests')
        git('-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '--quiet', '-m', 'Synthetic source fixture')
        git('-c', 'core.hooksPath=/dev/null', 'checkout', '--quiet', '--detach')
        self.commit = git('rev-parse', 'HEAD')
        values = {'ROOT': self.root, 'UID': os.geteuid(), 'GID': os.getegid(),
                  'EVIDENCE': self.root / 'runs/evidence', 'OUTPUT': self.root / 'artifacts/output',
                  'PROTOCOL': self.root / 'fixture/protocol.toml', 'ACCEPTED': self.root / 'fixture/accepted.json',
                  'REVIEW': self.root / 'fixture/review.json',
                  'RAW_REVIEWS': {name: str(self.root / ('fixture/raw-' + name)) for name in c.RAW_REVIEWS},
                  'EVIDENCE_SEALS': {name: self.root / ('fixture/seal-' + name) for name in c.EVIDENCE_SEALS}}
        for name, value in values.items():
            self.stack.enter_context(patch.object(c, name, value))
        rows = []
        for relative in self.paths:
            data = (self.root / relative).read_bytes()
            mode = '100755' if (self.root / relative).stat().st_mode & 0o111 else '100644'
            rows.append({'path': str(relative), 'sha256': p.sha(data), 'size_bytes': len(data), 'git_blob': git('hash-object', str(relative)), 'mode': mode})
        self.write(c.ACCEPTED, canonical_json({'schema_version': 1, 'files': rows}))
        self.protocol = {'preparation': c.fixed_protocol(), 'source_manifest': {'path': str(c.ACCEPTED), **self.pin(c.ACCEPTED)},
                         'reviews': {}, 'evidence_seals': {}, 'omissions': legacy.synthetic_omissions()}
        self.protocol['omissions'].update(descendant_count='unknown', descendant_bytes='unknown')
        self.records = p.source_files(c, self.protocol, self.deadline)
        self.seal = {'status': 'GO', 'reviewed_commit': self.commit, 'source_files': self.records}
        self.update_review()
        for name, path in c.RAW_REVIEWS.items():
            self.write(Path(path), canonical_json({'synthetic': name, 'status': 'GO'}))
            self.protocol['reviews'].update({name + '_raw_path': path, name + '_raw_sha256': self.pin(Path(path))['sha256'], name + '_raw_size_bytes': Path(path).stat().st_size})
        for name, path in c.EVIDENCE_SEALS.items():
            value = {'reviews': [{'status': 'GO_WITH_CONDITIONS'}]} if name == 'design' else {'status': 'GO'}
            self.write(path, canonical_json(value))
            self.protocol['evidence_seals'][name] = self.pin(path)
        self.freeze()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def pin(self, path):
        return {'sha256': p.sha(path.read_bytes()), 'size_bytes': path.stat().st_size}

    def update_review(self):
        self.write(c.REVIEW, canonical_json(self.seal))
        self.protocol['reviews'].update(supervisor_seal_sha256=self.pin(c.REVIEW)['sha256'], supervisor_seal_size_bytes=c.REVIEW.stat().st_size, supervisor_reviewed_commit=self.commit)

    def freeze(self):
        # Reuse the known-tree test serializer; actual tomllib parses the whole bytes.
        self.write(c.PROTOCOL, successor.protocol_toml(self.protocol))

    def admit(self):
        return p.admission(c, self.deadline)

    def test_complete_toml_real_sources_reviews_and_git_identity(self):
        parsed = tomllib.loads(c.PROTOCOL.read_text())
        self.assertEqual(parsed, self.protocol)
        admitted = self.admit()
        self.assertEqual(admitted['execution_head'], self.commit)
        self.assertEqual(admitted['source_files'], self.records)
        self.assertEqual(len(self.records), len(self.paths))
        self.assertEqual(admitted['omissions'], legacy.synthetic_omissions())
        for name in ('descendant_count', 'descendant_bytes'):
            self.assertEqual(parsed['omissions'][name], 'unknown')
            self.assertIsNone(admitted['omissions'][name])
        for path in (c.PROTOCOL, c.ACCEPTED, c.REVIEW):
            self.assertLessEqual(path.stat().st_size, 65536)
        self.assertFalse(c.EVIDENCE.exists())
        self.assertFalse(c.OUTPUT.exists())

    def test_wrong_old_tables_omitted_and_wrong_sentinel_types(self):
        original = deepcopy(self.protocol)
        for table in (old.fixed_protocol(), {**c.fixed_protocol(), 'attempt_id': old.ATTEMPT}):
            self.protocol['preparation'] = table
            self.freeze()
            with self.assertRaises(ValueError):
                self.admit()
        self.protocol = deepcopy(original)
        for name in ('descendant_count', 'descendant_bytes'):
            for bad in ('UNKNOWN', 0, False, ['unknown']):
                self.protocol = deepcopy(original)
                self.protocol['omissions'][name] = bad
                self.freeze()
                with self.subTest(field=name, bad=bad), self.assertRaises(ValueError):
                    self.admit()
            self.protocol = deepcopy(original)
            del self.protocol['omissions'][name]
            self.freeze()
            with self.assertRaises(ValueError):
                self.admit()

    def test_stale_source_map_non_go_and_changed_source_raw_or_seal(self):
        original_seal = deepcopy(self.seal)
        for status in ('NO_GO', 'GO_WITH_CONDITIONS'):
            self.seal['status'] = status
            self.update_review()
            self.freeze()
            with self.assertRaises(ValueError):
                self.admit()
        self.seal = deepcopy(original_seal)
        self.seal['source_files'].pop(next(iter(self.records)))
        self.update_review()
        self.freeze()
        with self.assertRaises(ValueError):
            self.admit()
        self.seal = deepcopy(original_seal)
        self.update_review()
        self.freeze()
        for path in (self.root / self.paths[0], Path(c.RAW_REVIEWS['supervisor']), c.REVIEW, c.EVIDENCE_SEALS['diagnostic'], c.ACCEPTED):
            saved = path.read_bytes()
            path.write_bytes(saved + b'changed')
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.admit()
            path.write_bytes(saved)
        for suffix in ('.py', '.pyc', '.so'):
            extra = self.root / ('rwsp/unexpected' + suffix)
            extra.write_bytes(b'invented importable')
            with self.assertRaises(ValueError):
                self.admit()
            extra.unlink()
        for name, path in c.EVIDENCE_SEALS.items():
            saved = path.read_bytes()
            self.write(path, canonical_json({'reviews': [{'status': 'NO_GO'}]} if name == 'design' else {'status': 'NO_GO'}))
            self.protocol['evidence_seals'][name] = self.pin(path)
            self.freeze()
            with self.subTest(non_go=name), self.assertRaises(ValueError):
                self.admit()
            path.write_bytes(saved)
            self.protocol['evidence_seals'][name] = self.pin(path)
        self.freeze()
        self.assertEqual(self.admit()['execution_head'], self.commit)


class V3Fixture(legacy.Fixture):
    def setUp(self):
        # Reuse existing process seams with only the fixed fixture literal replaced.
        selected = ExitStack()
        self.addCleanup(selected.close)
        selected.enter_context(patch.object(legacy, 'c', c))
        selected.enter_context(patch.object(successor, 'c', c))
        super().setUp()
        self.output = self.root / ('artifacts/rocm-context-' + c.ATTEMPT)
        self.stack.enter_context(patch.object(c, 'OUTPUT', self.output))
        self.stack.enter_context(patch.object(bundle, '_ROOT', self.root))


class IntegrationTests(V3Fixture):
    def test_controller_receipts_use_v3_output_and_fixed_unit(self):
        client, service = legacy.ControllerOrchestrationTests.arrange(self)
        record = controller._run(c)
        self.assertEqual(record['status'], 'success')
        self.assertTrue(record['api']['complete'])
        self.assertEqual(c.ATTEMPT, '20261112-local-rocm-context-narrow-v3')
        self.assertEqual(client.run.call_args.args[0], c.LAUNCH)
        service.cleanup.assert_called_once()
        self.assertTrue((self.output / 'complete.json').exists())

    def test_child_calls_api_once_only_after_verified_release(self):
        sock, api, admission, _ = successor.ChildTests.arrange_child(self)
        events = []
        from rwsp import rocm_prepare_ipc as ipc
        ipc.receive.side_effect = lambda *args: events.append('release') or {'nonce': 'a'*64, 'release': True}
        api.side_effect = lambda attempt: events.append(attempt)
        child._main(c)
        self.assertEqual(events, ['release', c.ATTEMPT])
        api.assert_called_once_with(c.ATTEMPT)
        self.assertEqual(bundle._attempt_path(c.ATTEMPT), c.OUTPUT)
        sock.close.assert_called_once()
        api.reset_mock()
        ipc.receive.side_effect = None
        ipc.receive.return_value = {'nonce': 'wrong', 'release': True}
        with self.assertRaises(ValueError):
            child._main(c)
        api.assert_not_called()

    def test_controller_available_and_unknown_diagnostic_after_cleanup(self):
        self.receipt = lambda: diagnostic.ControllerDiagnosticTests.receipt(self)
        service = diagnostic.ControllerDiagnosticTests.arrange(self)
        with self.assertRaises(RuntimeError):
            controller._run(c)
        record = json.loads((self.evidence / 'controller-final.json').read_bytes())
        self.assertEqual(record['api_failure_diagnostic'], {'state': 'available', 'stage': 'inventory', 'category': 'ValueError'})
        service.cleanup.assert_called_once()
        with patch.object(p, 'read') as read:
            unknown = controller._api_failure_diagnostic(c, False, record['api_states'], self.deadline)
        self.assertEqual(unknown, {'state': 'unknown', 'stage': None, 'category': None})
        read.assert_not_called()
        self.assertNotIn('private-sentinel', json.dumps(record))


class WriterTests(context.ContextCase):
    def test_real_packager_failure_writer_uses_only_fixed_uid_and_v3_output(self):
        context.BundleTests.fixture(self)
        self.assertEqual(os.geteuid(), 1001)
        self.assertEqual(binding._SUCCESSOR.UID, 1001)
        self.assertEqual(binding._DIAGNOSTIC_V3.UID, 1001)
        expected = self.root / ('artifacts/rocm-context-' + c.ATTEMPT)
        original = p.exclusive
        tree = ast.parse(inspect.getsource(original))
        self.assertEqual({node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'c'}, {'UID'})
        calls = []
        def exclusive(fixed, path, payload, deadline):
            self.assertIs(fixed, binding._SUCCESSOR)
            self.assertEqual(path, expected / 'incomplete.json')
            calls.append(path)
            return original(fixed, path, payload, deadline)
        with patch.object(fs, 'inventory', side_effect=ValueError('private-sentinel')), patch.object(p, 'exclusive', side_effect=exclusive):
            with self.assertRaisesRegex(ValueError, '^runtime preparation failed$'):
                bundle.prepare_runtime_context(c.ATTEMPT)
        self.assertEqual(len(calls), 1)
        payload = (expected / 'incomplete.json').read_bytes()
        self.assertNotIn(b'private-sentinel', payload)
        self.assertEqual(json.loads(payload)['diagnostic'], {'version': 1, 'stage': 'inventory', 'category': 'ValueError'})
        self.assertEqual((expected / 'incomplete.json').stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            original(binding._SUCCESSOR, expected / 'incomplete.json', b'changed', self.budget().deadline)
