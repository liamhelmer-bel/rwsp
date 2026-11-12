"""Successor contract and adversarial metadata tests; invented fixtures only."""
import ast
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
import tomllib
from unittest.mock import Mock, patch

from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_narrow_contract as c
from rwsp import rocm_prepare_contract as old
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_context_prepare_child as child
from rwsp import rocm_context_prepare_narrow as entry
from rwsp import rocm_context_prepare_narrow_child as child_entry
from rwsp import rocm_prepare_provenance as p
from rwsp import rocm_prepare_ipc as ipc
from rwsp import rocm_prepare_service as service
from rwsp import rocm_prepare_completion as completion
from rwsp.targets import canonical_json
from tests import test_rocm_prepare as existing


class BindingTests(unittest.TestCase):
    def test_deep_immutability_and_identity_not_equality(self):
        fixed = binding._SUCCESSOR
        with self.assertRaises(FrozenInstanceError):
            fixed._values = ()
        with self.assertRaises(TypeError):
            fixed.PROPERTIES['TasksMax'] = '2'
        with self.assertRaises(TypeError):
            fixed.MUTATIONS['stop'][0] = 'changed'
        self.assertIsInstance(fixed.GROUPS, tuple)
        copied = replace(fixed)
        self.assertEqual(copied, fixed)
        for run in (controller._run, child._main):
            with patch.object(controller, '_bootstrap') as side_effect, self.assertRaises(PermissionError):
                run(copied)
            side_effect.assert_not_called()
        binding._require(fixed)

    def test_legacy_entries_refuse_even_when_no_latch(self):
        for run in (controller.run, child.main):
            with patch.object(os.path, 'lexists', return_value=False) as exists, patch.object(os, 'mkdir') as mkdir, patch.object(p, 'admission') as admit:
                with self.assertRaises(PermissionError):
                    run()
                exists.assert_not_called()
                mkdir.assert_not_called()
                admit.assert_not_called()

    def test_no_public_selection_or_shared_contract_imports(self):
        import inspect
        for run in (entry.run, child_entry.main, controller.run, child.main):
            self.assertEqual(list(inspect.signature(run).parameters), [])
        for module in (controller, child, p, ipc, service, __import__('rwsp.rocm_prepare_clients', fromlist=['Clients'])):
            tree = ast.parse(Path(module.__file__).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn('contract', node.module or '')
                    self.assertTrue(all(name.name not in ('rocm_prepare_contract', 'rocm_prepare_narrow_contract') for name in node.names))
            self.assertFalse(hasattr(module, 'c'))
        self.assertFalse(hasattr(service, '_EFFECTIVE'))

    def test_exact_independent_payloads_argv_and_properties(self):
        root = '/home/openclaw/repos/rwsp-phase4-rocm-successor-preparation-protocol'
        attempt = '20261112-local-rocm-context-narrow-v2'
        prefix = "import sys,time; sys._rwsp_prepare_started=time.monotonic(); sys.pycache_prefix=" + repr(root + '/runs/rocm-context-preparation-' + attempt + '/bytecode-disabled') + "; sys.path.append(" + repr(root) + "); from rwsp."
        expected_child = prefix + 'rocm_context_prepare_narrow_child import main; main()'
        expected_controller = prefix + 'rocm_context_prepare_narrow import run; run()'
        self.assertEqual(c.PAYLOAD, expected_child)
        self.assertEqual(c.CONTROLLER_PAYLOAD, expected_controller)
        self.assertEqual(c.CHILD, ['/usr/bin/env', '-i', 'HOME=/home/openclaw', 'LANG=C.UTF-8', 'PATH=/usr/bin:/bin', str(old.INTERPRETER), '-I', '-B', '-S', '-c', expected_child])
        self.assertEqual(c.CONTROLLER, [str(old.INTERPRETER), '-I', '-B', '-S', '-c', expected_controller])
        expected = {**old.PROPERTIES, 'Description': 'rwsp local ROCm context preparation ' + attempt, 'WorkingDirectory': root}
        self.assertEqual(c.PROPERTIES, expected)
        self.assertEqual(c.LAUNCH, ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--system', '--no-ask-password', '--quiet', '--service-type=exec', '--unit=' + c.UNIT] + ['--property=' + key + '=' + value for key, value in expected.items()] + ['--'] + c.CHILD)
        self.assertEqual(c.SHOW, ['/usr/bin/systemctl', '--system', '--no-ask-password', 'show', '--all', '--no-pager', c.UNIT])
        for name, extra in (('stop', []), ('kill', ['--kill-whom=all', '--signal=SIGKILL']), ('reset-failed', [])):
            self.assertEqual(c.MUTATIONS[name], ['/usr/bin/sudo', '-n', '/usr/bin/systemctl', '--system', '--no-ask-password', name, *extra, c.UNIT])
        self.assertNotIn('.replace(', Path(c.__file__).read_text())

    def test_unchanged_resource_caps(self):
        from rwsp import rocm_context_fs as fs, rocm_container_bundle as bundle
        self.assertEqual((c.MAIN_SECONDS, c.CLEANUP_SECONDS, c.MAIN_SECONDS + c.CLEANUP_SECONDS), (600, 10, 610))
        self.assertEqual((bundle._ADDRESS_SPACE, bundle._FREE_DISK), (2 * 1024**3, 100 * 1024**3))
        self.assertEqual((fs._MAX_TOTAL, fs._MAX_FILE, fs._MAX_ENTRIES, fs._MAX_PATH, fs._MAX_MANIFEST), (32 * 1024**3, 3 * 1024**3, 100000, 512, 32 * 1024**2))
        self.assertEqual(c.GROUPS, [4, 27, 44, 993, 1004])


class SourceTests(existing.SourceAdmissionTests):
    def test_missing_source_and_stray_pyc(self):
        protocol = self.source_fixture()
        extra = self.root / 'rwsp/stray.pyc'
        extra.write_bytes(b'invented bytecode')
        with self.assertRaises(ValueError):
            p.source_files(c, protocol, self.deadline)
        extra.unlink()
        (self.root / 'rwsp/new.py').unlink()
        with self.assertRaises(FileNotFoundError):
            p.source_files(c, protocol, self.deadline)

    def test_actual_full_union_fits_unchanged_manifest_cap(self):
        root = Path(__file__).resolve().parents[1]
        rows = []
        for prefix in ('rwsp', 'tests'):
            for path in sorted((root / prefix).rglob('*')):
                if not path.is_file() or '__pycache__' in path.parts:
                    continue
                data = path.read_bytes()
                rows.append({'path': str(path.relative_to(root)), 'mode': '100755' if path.stat().st_mode & 0o111 else '100644', 'size_bytes': len(data), 'sha256': p.sha(data), 'git_blob': hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()})
        payload = canonical_json({'schema_version': 1, 'files': rows})
        self.assertLessEqual(len(payload), 65536, 'STOP: manifest overflow requires revised design')
        self.assertTrue({'rwsp/rocm_context_omission.py', 'rwsp/rocm_prepare_binding.py', 'rwsp/rocm_prepare_completion.py'}.issubset({row['path'] for row in rows}))

    def test_manifest_overflow_is_rejected(self):
        protocol = self.source_fixture()
        c.ACCEPTED.write_bytes(b' ' * 65537)
        with self.assertRaises(ValueError):
            p.source_files(c, protocol, self.deadline)

    def test_root_stdlib_pyc_cannot_shadow_and_module_path_exact(self):
        import py_compile
        shadow = self.root / 'hashlib.py'
        shadow.write_text("raise RuntimeError('invented private sentinel')\n")
        py_compile.compile(str(shadow), cfile=str(self.root / 'hashlib.pyc'), doraise=True)
        shadow.unlink()
        (self.root / 'rwsp').mkdir()
        (self.root / 'rwsp/__init__.py').write_text('')
        (self.root / 'rwsp/fixed.py').write_text('VALUE = 1\n')
        code = "import sys;sys.pycache_prefix=" + repr(str(self.evidence / 'bytecode-disabled')) + ";sys.path.append(" + repr(str(self.root)) + ");import hashlib,rwsp.fixed;print(hashlib.__file__);print(rwsp.fixed.__file__)"
        result = subprocess.run([sys.executable, '-I', '-B', '-S', '-c', code], capture_output=True, check=True, timeout=2)
        paths = result.stdout.decode().splitlines()
        self.assertFalse(paths[0].startswith(str(self.root)))
        self.assertEqual(paths[1], str(self.root / 'rwsp/fixed.py'))
        self.assertNotIn(b'invented private sentinel', result.stderr)

    def test_partial_mkdir_consumes_even_before_marker(self):
        self.evidence.rmdir()
        (self.root / 'runs').mkdir()
        (self.root / 'artifacts').mkdir()
        with patch.object(p, 'exclusive', side_effect=OSError('invented private sentinel')):
            with self.assertRaises(OSError):
                controller._latch(c, {}, self.deadline)
        self.assertTrue(self.evidence.exists())
        self.assertFalse((self.evidence / 'consumed').exists())
        with self.assertRaises(FileExistsError):
            controller._latch(c, {}, self.deadline)


class CompletionMutationTests(existing.ApiReceiptTests):
    def test_nonobject_manifest_and_receipt_refuse_explicitly(self):
        admitted = {'execution_head': 'a' * 40, 'omissions': existing.synthetic_omissions()}
        for invalid in (None, [], 'invented', 1):
            for receipt, manifest in ((self.complete, invalid), (invalid, self.manifest)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    completion.validate(receipt, manifest, b'{}', admitted, c, p.sha)

    def test_every_omission_field_and_stat_component_mutation_refuses(self):
        original = deepcopy(self.manifest)
        rows = [('schema_version', 1)]
        rows += [('omissions.' + key, 'changed') for key in original['omissions'] if key != 'selectors']
        for index in range(2):
            rows += [(f'omissions.selectors.{index}.' + key, 'changed') for key in ('root', 'action', 'selector_sha256')]
            rows += [(f'omissions.selectors.{index}.stat_only_identity.{field}', 999) for field in range(9)]
        for path, value in rows:
            self.manifest = deepcopy(original)
            target = self.manifest
            parts = path.split('.')
            for part in parts[:-1]:
                target = target[int(part)] if isinstance(target, list) else target[part]
            part = parts[-1]
            target[int(part) if isinstance(target, list) else part] = value
            self.populate()
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.verify()

    def test_complete_manifest_identity_mutations(self):
        for field, bad in (('manifest_sha256', '0'*64), ('manifest_size_bytes', 0), ('manifest_size_bytes', True), ('image_id', 'image'), ('build_executable', 0), ('attempt_id', old.ATTEMPT)):
            self.populate()
            bad_receipt = {**self.complete, field: bad}
            (self.output / 'complete.json').write_bytes(canonical_json(bad_receipt))
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify()
        self.populate()
        del self.complete['image_id']
        (self.output / 'complete.json').write_bytes(canonical_json(self.complete))
        with self.assertRaises(ValueError):
            self.verify()

    def test_omission_admission_schema_and_nulls_exact(self):
        original = existing.synthetic_omissions()
        completion.omission_contract(original)
        for key in original:
            value = deepcopy(original)
            del value[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                completion.omission_contract(value)
        for bad in (False, -1, '1'):
            value = deepcopy(original)
            value['selectors'][0]['stat_only_identity'][0] = bad
            with self.assertRaises(ValueError):
                completion.omission_contract(value)


def protocol_toml(protocol):
    """Serialize this fixture's known TOML tree, including nested selector tables."""
    lines = []
    for table, values in protocol.items():
        lines.append('[' + table + ']')
        if table == 'evidence_seals':
            for name, pin in values.items():
                lines.append('[' + table + '.' + name + ']')
                lines.extend(key + ' = ' + json.dumps(value) for key, value in pin.items())
        else:
            lines.extend(key + ' = ' + json.dumps(value) for key, value in values.items() if key != 'selectors')
            for row in values.get('selectors', []):
                lines.append('[[' + table + '.selectors]]')
                lines.extend(key + ' = ' + json.dumps(value) for key, value in row.items())
    return ('\n'.join(lines) + '\n').encode()


class AdmissionTests(existing.SourceAdmissionTests):
    def arrange_admission(self):
        protocol = self.source_fixture()
        protocol.update(preparation=c.fixed_protocol(), omissions=existing.synthetic_omissions(), reviews={}, evidence_seals={})
        protocol['omissions'].update(descendant_count='unknown', descendant_bytes='unknown')
        records = p.source_files(c, protocol, self.deadline)
        seal = canonical_json({'status': 'GO', 'reviewed_commit': 'a'*40, 'source_files': records})
        files = {c.REVIEW: seal}
        reviews = protocol['reviews']
        reviews.update(supervisor_seal_sha256=p.sha(seal), supervisor_seal_size_bytes=len(seal), supervisor_reviewed_commit='a'*40)
        for prefix, path in c.RAW_REVIEWS.items():
            raw = ('synthetic ' + prefix).encode()
            files[Path(path)] = raw
            reviews.update({prefix + '_raw_path': path, prefix + '_raw_sha256': p.sha(raw), prefix + '_raw_size_bytes': len(raw)})
        for name, path in c.EVIDENCE_SEALS.items():
            value = {'reviews': [{'status': 'GO_WITH_CONDITIONS'}]} if name == 'design' else {'status': 'GO'}
            data = canonical_json(value)
            files[path] = data
            protocol['evidence_seals'][name] = {'sha256': p.sha(data), 'size_bytes': len(data)}
        actual_read = p.read
        def read(path, cap, deadline):
            if path == c.PROTOCOL:
                return protocol_toml(protocol)
            if path in files:
                return files[path]
            return actual_read(path, cap, deadline)
        self.stack.enter_context(patch.object(p, 'read', side_effect=read))
        self.stack.enter_context(patch.object(p.identity, 'source_commit', return_value='b'*40))
        return protocol, files, records

    def test_valid_independent_admission_and_real_toml_contract(self):
        import tomllib
        protocol, _, records = self.arrange_admission()
        admitted = p.admission(c, self.deadline)
        self.assertEqual(admitted['source_files'], records)
        self.assertEqual(admitted['execution_head'], 'b'*40)
        payload = protocol_toml(protocol)
        self.assertEqual(tomllib.loads(payload.decode()), protocol)
        self.assertEqual(admitted['protocol_sha256'], p.sha(payload))
        self.assertEqual(admitted['protocol_size_bytes'], len(payload))
        self.assertEqual(admitted['omissions'], existing.synthetic_omissions())
        self.assertEqual(protocol['omissions']['descendant_count'], 'unknown')
        self.assertNotIn('accepted_manifest_sha256', c.fixed_protocol())

    def controller_latch(self, expected):
        """Reach real admission, then terminate at the latch without any runtime effect."""
        with patch.object(controller, '_bootstrap'), patch.object(controller, '_clean'), patch.object(controller, '_disk'), patch.object(controller, '_interpreter'), patch.object(controller, 'Service') as service_mock, patch.object(controller, 'Clients'), patch.object(controller, '_latch', side_effect=RuntimeError('synthetic latch stop')) as latch:
            with self.assertRaises((ValueError, KeyError, RuntimeError)):
                controller._run(c)
            self.assertEqual(latch.call_count, int(expected))
            if expected:
                self.assertEqual(latch.call_args.args[1]['omissions'], existing.synthetic_omissions())
            service_mock.return_value.cleanup.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.evidence.iterdir()), [])

    def test_real_full_toml_controller_latches_only_after_null_decode(self):
        self.arrange_admission()
        self.controller_latch(True)

    def test_decoder_preserves_input_and_selectors_and_refuses_python_null(self):
        protocol, _, _ = self.arrange_admission()
        wire = protocol['omissions']
        saved = deepcopy(wire)
        decoded = completion.decode_protocol_omissions(wire)
        self.assertEqual(wire, saved)
        self.assertIsNot(decoded, wire)
        self.assertEqual(decoded['selectors'], saved['selectors'])
        for field in ('descendant_count', 'descendant_bytes'):
            invalid = deepcopy(wire)
            invalid[field] = None
            with self.assertRaises(ValueError):
                completion.decode_protocol_omissions(invalid)
            self.assertIsNone(invalid[field])
        for invalid in (None, [], False, 'unknown'):
            with self.assertRaises(ValueError):
                completion.decode_protocol_omissions(invalid)

    def test_wire_schema_sentinel_and_constant_mutations_never_latch(self):
        protocol, _, _ = self.arrange_admission()
        original = deepcopy(protocol['omissions'])
        mutations = []
        for field in original:
            changed = deepcopy(original)
            del changed[field]
            mutations.append(changed)
        mutations.append({**original, 'extra': 1})
        for field in ('descendant_count', 'descendant_bytes'):
            for bad in ('null', 'None', 'UNKNOWN', '', 0, 1, -1, 0.0, False, [], {}, ['unknown']):
                mutations.append({**deepcopy(original), field: bad})
        for field, bad in (('version', True), ('version', 1.0), ('report_size_bytes', '2135'), ('observed_omitted_entries', False), ('omitted_payload_bytes_charged', False), ('report_sha256', '0'*64), ('diagnostic_coverage', 'complete'), ('scope', 'all')):
            mutations.append({**deepcopy(original), field: bad})
        for index in range(2):
            for key in original['selectors'][index]:
                changed = deepcopy(original)
                del changed['selectors'][index][key]
                mutations.append(changed)
            for key, bad in (('extra', 1), ('selector_sha256', '0'*64), ('root', 'other'), ('action', 'other')):
                changed = deepcopy(original)
                changed['selectors'][index][key] = bad
                mutations.append(changed)
            for bad in (False, 1.0, '1'):
                changed = deepcopy(original)
                changed['selectors'][index]['stat_only_identity'][0] = bad
                mutations.append(changed)
        changed = deepcopy(original)
        changed['selectors'].reverse()
        mutations.append(changed)
        for changed in mutations:
            protocol['omissions'] = changed
            with self.subTest(omissions=changed):
                self.controller_latch(False)
        del protocol['omissions']
        self.controller_latch(False)

    def test_invalid_toml_null_spellings_and_duplicate_keys_never_latch(self):
        protocol, _, _ = self.arrange_admission()
        valid = protocol_toml(protocol)
        payloads = [valid.replace(b'descendant_count = "unknown"', b'descendant_count = ' + bad)
                    for bad in (b'null', b'None', b'nil')]
        payloads.append(valid.replace(b'descendant_count = "unknown"', b'descendant_count = "unknown"\ndescendant_count = "unknown"'))
        actual_read = p.read
        for payload in payloads:
            def read(path, cap, deadline):
                return payload if path == c.PROTOCOL else actual_read(path, cap, deadline)
            with self.subTest(payload=payload), patch.object(p, 'read', side_effect=read):
                self.controller_latch(False)

    def test_admitted_nulls_survive_real_json_completion_and_reject_wire_values(self):
        self.arrange_admission()
        admitted = p.admission(c, self.deadline)
        manifest = {'schema_version': 2, 'attempt_id': c.ATTEMPT,
                    'preparation_source_commit': admitted['execution_head'], 'omissions': admitted['omissions']}
        def verify(value):
            payload = json.dumps(value).encode()
            loaded = json.loads(payload)
            receipt = {'status': 'complete', 'attempt_id': c.ATTEMPT, 'manifest_sha256': p.sha(payload),
                       'manifest_size_bytes': len(payload), 'image_id': None, 'build_executable': False}
            completion.validate(receipt, loaded, payload, admitted, c, p.sha)
            return loaded
        loaded = verify(manifest)
        self.assertEqual(loaded, manifest)
        for field in ('descendant_count', 'descendant_bytes'):
            self.assertIn(field, loaded['omissions'])
            self.assertIsNone(loaded['omissions'][field])
            for bad in ('unknown', 0, False):
                changed = deepcopy(manifest)
                changed['omissions'][field] = bad
                with self.assertRaises(ValueError):
                    verify(changed)
            changed = deepcopy(manifest)
            del changed['omissions'][field]
            with self.assertRaises(ValueError):
                verify(changed)

    def test_extra_review_and_omission_keys_refuse_before_latch(self):
        protocol, _, _ = self.arrange_admission()
        for name in ('reviews', 'omissions'):
            protocol[name]['unrecognized'] = 'invented'
            with self.subTest(table=name), patch.object(controller, '_bootstrap'), patch.object(controller, '_latch') as latch:
                with self.assertRaises(ValueError):
                    controller._run(c)
                latch.assert_not_called()
            del protocol[name]['unrecognized']

    def test_cross_protocol_old_bytes_at_new_path_before_latch(self):
        protocol, _, _ = self.arrange_admission()
        for table in (old.fixed_protocol(), {**c.fixed_protocol(), 'attempt_id': old.ATTEMPT}):
            protocol['preparation'] = table
            with patch.object(controller, '_bootstrap'), patch.object(controller, '_latch') as latch, patch.object(controller, 'Clients') as clients:
                with self.assertRaises(ValueError):
                    controller._run(c)
                latch.assert_not_called()
                clients.assert_not_called()

    def test_missing_seal_manifest_digest_and_raw_path_before_latch(self):
        protocol, files, _ = self.arrange_admission()
        for kind in ('seal', 'manifest', 'digest', 'raw-path', 'raw-bytes', 'source-map', 'missing-evidence'):
            saved_protocol, saved_files = deepcopy(protocol), dict(files)
            if kind == 'seal':
                del files[c.REVIEW]
            elif kind == 'manifest':
                c.ACCEPTED.rename(c.ACCEPTED.with_suffix('.saved'))
            elif kind == 'digest':
                protocol['source_manifest']['sha256'] = '0'*64
            elif kind == 'raw-path':
                protocol['reviews']['supervisor_raw_path'] = '/different/review.jsonl'
            elif kind == 'raw-bytes':
                files[Path(c.RAW_REVIEWS['supervisor'])] = b'changed'
            elif kind == 'source-map':
                changed = canonical_json({'status': 'GO', 'reviewed_commit': 'a'*40, 'source_files': {}})
                files[c.REVIEW] = changed
                protocol['reviews'].update(supervisor_seal_sha256=p.sha(changed), supervisor_seal_size_bytes=len(changed))
            else:
                del files[c.EVIDENCE_SEALS['diagnostic']]
            with self.subTest(kind=kind), patch.object(controller, '_bootstrap'), patch.object(controller, '_latch') as latch, patch.object(controller, 'Clients') as clients:
                with self.assertRaises((ValueError, FileNotFoundError)):
                    controller._run(c)
                latch.assert_not_called()
                clients.assert_not_called()
            if kind == 'manifest':
                c.ACCEPTED.with_suffix('.saved').rename(c.ACCEPTED)
            protocol.clear(); protocol.update(saved_protocol)
            files.clear(); files.update(saved_files)


class PrivacyTests(existing.ControllerOrchestrationTests):
    def test_controller_arbitrary_exception_static_receipt(self):
        self.arrange()
        private = 'invented-private-sentinel-74329'
        custom = type(private, (RuntimeError,), {})
        with patch.object(controller, '_monitor', side_effect=custom(private)):
            with self.assertRaises(RuntimeError):
                controller._run(c)
        receipt = (self.evidence / 'controller-final.json').read_bytes()
        self.assertNotIn(private.encode(), receipt)
        self.assertIn(b'RuntimeError', receipt)

    def test_service_cleanup_and_counters_redact_arbitrary_text(self):
        private = 'invented-private-sentinel-74329'
        instance = service.Service(c, Mock())
        with patch.object(instance, 'show', side_effect=RuntimeError(private)):
            result = instance.cleanup(self.deadline)
        self.assertFalse(result['confirmed'])
        self.assertNotIn(private.encode(), canonical_json(result))
        value = service.counters(c, {'Result': private, 'CPUUsageNSec': private, 'Description': private})
        self.assertNotIn(private.encode(), canonical_json(value))

    def test_fixed_entry_exceptions_have_static_nonzero_exits(self):
        private = 'invented-private-sentinel-74329'
        for module, name, internal in ((entry, 'run', '_run'), (child_entry, 'main', '_main')):
            with patch.object(module, '__file__', str(binding._SUCCESSOR.ROOT / 'rwsp' / (module.__name__.split('.')[-1] + '.py'))), patch.object(module, internal, side_effect=RuntimeError(private)):
                with self.assertRaises(SystemExit) as caught:
                    getattr(module, name)()
                self.assertIsInstance(caught.exception.code, str)
                self.assertNotIn(private, caught.exception.code)
                self.assertTrue(caught.exception.__suppress_context__)

    def test_fifo_logs_retain_only_static_redaction(self):
        logs = ipc.Logs(c)
        self.addCleanup(logs.close)
        for name in ('stdout', 'stderr'):
            fd = os.open(self.evidence / (name + '.fifo'), os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(fd, b'invented-private-sentinel-74329')
                logs.drain()
            finally:
                os.close(fd)
            self.assertEqual((self.evidence / (name + '.log')).read_bytes(), b'child output redacted\n')

    def test_clients_do_not_retain_captured_stream_text(self):
        from rwsp.rocm_prepare_clients import Clients
        script = self.root / 'fixture.py'
        script.write_text("import sys;print('invented-private-sentinel-74329');print('invented-private-sentinel-74329',file=sys.stderr)\n")
        client = Clients()
        self.addCleanup(client.close)
        code, stdout, stderr = client.run([sys.executable, '-B', str(script)], self.deadline)
        self.assertEqual(code, 0)
        self.assertIn(b'invented-private-sentinel-74329', stdout)
        self.assertIn(b'invented-private-sentinel-74329', stderr)
        self.assertNotIn(b'invented-private-sentinel-74329', canonical_json(client.records))


class ChildTests(existing.Fixture):
    def arrange_child(self):
        from types import SimpleNamespace
        from rwsp import rocm_container_bundle as bundle
        now = time.monotonic()
        source = {'source_sha256': 's', 'protocol_sha256': 'p'}
        admission = {'main_deadline': now + 3, 'source_admission': source, 'fifo': {},
                     'controller': {'pid': 123, 'start': 9}}
        reads = {'admission-identity.json': canonical_json(admission), 'admission-nonce': b'a'*64,
                 'socket-identity.json': b'[]'}
        sock = Mock()
        sock.recv.return_value = b''
        self.stack.enter_context(patch.object(child, '__file__', str(c.ROOT / 'rwsp/rocm_context_prepare_child.py')))
        self.stack.enter_context(patch.object(sys, 'executable', str(c.INTERPRETER)))
        self.stack.enter_context(patch.object(sys, 'flags', SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True)))
        self.stack.enter_context(patch.object(sys, 'argv', ['-c']))
        self.stack.enter_context(patch.object(sys, 'pycache_prefix', str(c.EVIDENCE / 'bytecode-disabled')))
        self.stack.enter_context(patch.object(sys, '_rwsp_prepare_started', now, create=True))
        self.stack.enter_context(patch.object(p, 'private', return_value=[]))
        self.stack.enter_context(patch.object(p, 'read', side_effect=lambda path, cap, deadline: reads[path.name]))
        self.stack.enter_context(patch.object(p, 'admission', return_value=source))
        self.stack.enter_context(patch.object(p.fs, 'open_absolute', return_value=nullcontext(123)))
        self.stack.enter_context(patch.object(os, 'fchdir'))
        self.stack.enter_context(patch.object(child, '_socket_check'))
        self.stack.enter_context(patch.object(ipc, 'redirect_logs'))
        self.stack.enter_context(patch.object(ipc, 'peer', return_value=[123, c.UID, c.GID]))
        self.stack.enter_context(patch.object(ipc, 'process_identity', return_value={'start': 9}))
        self.stack.enter_context(patch.object(ipc, 'cgroup_of', return_value=c.CGROUP))
        self.stack.enter_context(patch.object(ipc, 'send'))
        self.stack.enter_context(patch.object(ipc, 'receive', return_value={'nonce': 'a'*64, 'release': True}))
        self.stack.enter_context(patch.object(child.socket, 'socket', return_value=sock))
        api = self.stack.enter_context(patch.object(bundle, 'prepare_runtime_context'))
        return sock, api, admission, reads

    def test_one_inprocess_api_call_minimum_deadline_and_eof(self):
        sock, api, admission, _ = self.arrange_child()
        with patch.object(os, 'fork') as fork, patch.object(subprocess, 'Popen') as spawn, patch.object(p, 'check') as check:
            child._main(c)
        api.assert_called_once_with(c.ATTEMPT)
        fork.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(check.call_args.args[0], admission['main_deadline'])
        sock.close.assert_called_once()
        self.assertEqual(ipc.send.call_args.args[1]['module'], str(Path(__file__).resolve().parents[1] / 'rwsp/rocm_container_bundle.py'))

    def test_nonce_source_and_duplicate_release_refuse_api(self):
        sock, api, admission, reads = self.arrange_child()
        for kind in ('nonce', 'source', 'duplicate', 'release', 'peer'):
            with self.subTest(kind=kind):
                if kind == 'nonce':
                    reads['admission-nonce'] = b'bad'
                elif kind == 'source':
                    p.admission.return_value = {'source_sha256': 'changed', 'protocol_sha256': 'p'}
                elif kind == 'duplicate':
                    sock.recv.return_value = b'x'
                elif kind == 'release':
                    ipc.receive.return_value = {'nonce': 'b'*64, 'release': True}
                else:
                    ipc.peer.return_value = [999, c.UID, c.GID]
                with self.assertRaises(ValueError):
                    child._main(c)
                api.assert_not_called()
                reads['admission-nonce'] = b'a'*64
                p.admission.return_value = admission['source_admission']
                sock.recv.return_value = b''
                ipc.receive.return_value = {'nonce': 'a'*64, 'release': True}
                ipc.peer.return_value = [123, c.UID, c.GID]
