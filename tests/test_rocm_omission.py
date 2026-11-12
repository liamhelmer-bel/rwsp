"""Invented names and local synthetic metadata only; never read the fixed report."""
import base64
from contextlib import ExitStack, contextmanager
from dataclasses import FrozenInstanceError
import hashlib
import inspect
import json
import os
from pathlib import Path
import stat
import traceback
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_rocm_context as fixtures
from rwsp import rocm_context_omission as o
from rwsp import rocm_context_fs as fs
from rwsp import rocm_context_resolve as r
from rwsp import rocm_container_bundle as b
from rwsp import rocm_context_identity as ident
from rwsp.targets import canonical_json
from rwsp.rocm_input_inventory import _tuple as diagnostic_tuple



@contextmanager
def forbid_open(test, *names):
    original = os.open
    def checked(path, *args, **kwargs):
        test.assertNotIn(os.fsdecode(path), names)
        return original(path, *args, **kwargs)
    with patch.object(os, 'open', side_effect=checked):
        yield


def changed_stat(info, field):
    values = {name: getattr(info, name) for name in dir(info) if name.startswith('st_')}
    values[field] += 1
    return SimpleNamespace(**values)


def anchor(path, root, label, kind):
    raw = os.fsencode(str(path.relative_to(root)))
    return o._Anchor(label, str(root), raw, kind, o.selector(label, raw), tuple(diagnostic_tuple(path.stat())))


class OmissionTests(fixtures.ContextCase):
    def fixture(self):
        self.file('cpython/ordinary', b'included')
        self.private = self.file('cpython/synthetic-hidden.pem', b'not opened')
        self.pruned = self.root / 'rocm/synthetic-prune'
        self.pruned.mkdir(parents=True)
        self.file('rocm/synthetic-prune/never-opened', b'not opened')
        self.pruned.chmod(0o775)
        self.roots = ((str(self.root / 'cpython'), 'cpython'), (str(self.root / 'rocm'), 'rocm'))
        self.anchors = (anchor(self.private, self.private.parent, 'cpython', 'file'),
                        anchor(self.pruned, self.pruned.parent, 'rocm', 'directory'))
        self.selection = o._Selection(self.anchors, (('/opt/rocm', self.roots[1][0]),))
        return self.selection

    def report(self):
        rows = []
        for a in self.anchors:
            rows.append({'root': a.label, 'categories': ['name_policy'] if a.kind == 'file' else ['unsafe_directory'],
                         'reasons': [], 'stat': list(a.recorded), 'path_base64': base64.b64encode(a.path).decode('ascii')})
        return {'admission': {}, 'pid': 1, 'start': 1, 'worker_wall_seconds': .1, 'worker_cpu_seconds': .1,
                'report': {'status': 'incomplete', 'stop': None, 'entries_encountered': 78366, 'coverage_gaps': 1,
                           'categories': {'name_policy': 1, 'unsafe_directory': 1}, 'rows': rows,
                           'roots': [{'root': label, 'before': [0] * 9, 'after': [0] * 9} for _, label in self.roots],
                           'file_contents_read': False, 'link_targets_read': False, 'atomic_snapshot': False}}

    def parse(self, report):
        with patch.object(o, '_SELECTORS', tuple((a.label, a.kind, a.digest) for a in self.anchors)):
            return o._parse(canonical_json(report), self.roots, self.selection.aliases)

    def test_fatal_omission_survives_selected_missing_target_catch(self):
        self.fixture()
        self.assertFalse(issubclass(o.OmittedInputError, ValueError))
        with o.activate(self.selection), self.assertRaises(o.OmittedInputError):
            r._selected(str(self.private), {self.roots[0][0]: {'entries': {}}})

    def test_runpath_opt_rocm_is_fatal_without_system_fallback(self):
        self.fixture()
        report = {'runpath': ['/opt/rocm/synthetic-prune'], 'rpath': []}
        with o.activate(self.selection), patch.object(r, '_system', side_effect=AssertionError('fallback')), self.assertRaises(o.OmittedInputError):
            r._dependency('libsynthetic.so', '/opt/rocm', report, {}, self.budget())

    def test_omitted_file_link_count_two_rejected_against_one(self):
        self.fixture()
        os.link(self.private, self.private.parent / 'z-secondary')
        with o.activate(self.selection), self.assertRaises(o.OmissionContractError):
            fs.inventory(self.roots[0][0], self.budget())

    def test_nine_to_eight_mapping_gid_full_type_and_all_fields(self):
        self.fixture()
        a, info = self.anchors[0], self.private.stat()
        self.assertTrue(a.matches(info))
        fields = ('st_dev', 'st_ino', 'st_mode', 'st_uid', 'st_gid', 'st_size', 'st_nlink', 'st_mtime_ns', 'st_ctime_ns')
        for name in fields:
            value = {field: getattr(info, field) for field in fields}
            value[name] += 1
            self.assertFalse(a.matches(SimpleNamespace(**value)))
        self.assertEqual(fs.identity(info), [a.recorded[i] if i != 2 else stat.S_IMODE(a.recorded[2]) for i in (0, 1, 5, 7, 8, 3, 2, 6)])

    def test_file_directory_swaps_both_refuse(self):
        self.fixture()
        for index in (0, 1):
            data = self.report()
            row = data['report']['rows'][index]
            row['stat'][2] = (stat.S_IFDIR if index == 0 else stat.S_IFREG) | 0o644
            with self.assertRaises(o.OmissionContractError):
                self.parse(data)

    def test_prune_before_name_directory_admission_or_open(self):
        self.fixture()
        with o.activate(self.selection), forbid_open(self, 'synthetic-hidden.pem', 'synthetic-prune', 'never-opened'):
            budget = self.budget()
            first = fs.inventory(self.roots[0][0], budget)
            second = fs.inventory(self.roots[1][0], budget)
            self.assertEqual(set(first['entries']), {'ordinary'})
            self.assertEqual(second['entries'], {})
            self.assertEqual((budget.entries, budget.total), (3, len(b'included')))

    def test_missing_changed_and_duplicate_encounters_refuse(self):
        self.fixture()
        seen = set()
        a = self.anchors[0]
        self.selection.encounter(a.root, os.fsdecode(a.path), self.private.stat(), seen)
        with self.assertRaises(o.OmissionContractError):
            self.selection.encounter(a.root, os.fsdecode(a.path), self.private.stat(), seen)
        self.private.write_bytes(b'changed')
        with o.activate(self.selection), self.assertRaises(o.OmissionContractError):
            fs.inventory(a.root, self.budget())
        self.private.unlink()
        with o.activate(self.selection), self.assertRaises(o.OmissionContractError):
            fs.inventory(a.root, self.budget())

    def test_sibling_and_secret_refusals_unchanged(self):
        self.fixture()
        self.file('rocm/synthetic-prune-sibling/new.pem')
        with o.activate(self.selection), self.assertRaisesRegex(ValueError, 'secret-like'):
            fs.inventory(self.roots[1][0], self.budget())

    def test_unrelated_unsafe_directory_is_not_omitted(self):
        self.fixture()
        sibling = self.pruned.parent / 'other'
        sibling.mkdir(mode=0o777)
        sibling.chmod(0o777)
        with o.activate(self.selection), self.assertRaisesRegex(ValueError, 'unsafe runtime directory'):
            fs.inventory(self.roots[1][0], self.budget())

    def test_byte_roundtrip_selectors(self):
        self.fixture()
        raw = b'private-\xff.pem'
        self.assertEqual(o._path(base64.b64encode(raw).decode('ascii')), raw)
        self.assertNotEqual(o.selector('cpython', raw), o.selector('rocm', raw))
        for raw in (b'', b'/x', b'../x', b'a//b', b'a/./b', b'a\\b', b'a\0b'):
            with self.assertRaises(o.OmissionContractError):
                o._path(base64.b64encode(raw).decode('ascii'))

    def test_report_unknown_path_labels_and_invalid_root_mapping(self):
        self.fixture()
        for label in ('unknown', '/opt/rocm'):
            data = self.report()
            data['report']['rows'][0]['root'] = label
            with self.assertRaises(o.OmissionContractError):
                self.parse(data)
        for value in ('relative', '/a/../b', '/'):
            with self.assertRaises(o.OmissionContractError):
                o._root_table(((value, 'cpython'),))

    def test_schema_selector_duplicate_and_stat_tamper(self):
        self.fixture()
        self.assertEqual(self.parse(self.report()).manifest(), self.selection.manifest())
        for mutate in (lambda d: d.update(extra=True),
                       lambda d: d['report']['rows'][0].update(extra=True),
                       lambda d: d['report']['rows'][0].update(path_base64='invalid!'),
                       lambda d: d['report']['rows'][0].update(stat=[0]),
                       lambda d: d['report']['rows'].__setitem__(1, d['report']['rows'][0]),
                       lambda d: d['report'].update(atomic_snapshot=True)):
            data = self.report()
            mutate(data)
            with self.assertRaisesRegex(o.OmissionContractError, '^invalid fixed omission contract$'):
                self.parse(data)

    def test_direct_regular_copy_hash_and_elf_helpers_refuse_before_payload(self):
        self.fixture()
        destination = self.root / 'output'
        destination.mkdir()
        with o.activate(self.selection), fs.open_absolute(self.roots[0][0]) as src, fs.open_absolute(str(destination)) as dst:
            row = {'kind': 'file', 'identity': fs.identity(self.private.stat())}
            with patch.object(os, 'read', side_effect=AssertionError('payload read')):
                with self.assertRaises(o.OmittedInputError), fs.regular_fd(src, self.private.name, self.budget()):
                    pass
                with self.assertRaises(o.OmittedInputError):
                    fs.copy_file(src, self.private.name, row, dst, self.budget())
                with self.assertRaises(o.OmittedInputError):
                    r._inspect(self.roots[0][0], self.private.name, row['identity'], self.budget())
                with self.assertRaises(o.OmittedInputError):
                    fs.copy_tree(self.roots[0][0], {'root_identity': fs.identity(os.fstat(src)), 'entries': {self.private.name: row}}, destination, self.budget())

    def test_hardlink_known_identity_refuses_before_open(self):
        self.fixture()
        other = self.root / 'elsewhere'
        other.mkdir()
        os.link(self.private, other / 'innocent')
        with o.activate(self.selection), patch.object(os, 'read', side_effect=AssertionError('payload')):
            with self.assertRaises(o.OmittedInputError):
                fs.inventory(str(other), self.budget())
            with fs.open_absolute(str(other)) as fd:
                with self.assertRaises(o.OmittedInputError), fs.regular_fd(fd, 'innocent', self.budget()):
                    pass

    def test_symlink_cross_root_and_component_chain_refuse(self):
        self.fixture()
        for target in (str(self.pruned / 'library'), '/opt/rocm/synthetic-prune/library', '../rocm/synthetic-prune/library'):
            link = self.private.parent / 'alias'
            link.symlink_to(target)
            with o.activate(self.selection), self.assertRaises(o.OmittedInputError):
                fs.inventory(self.roots[0][0], self.budget())
            link.unlink()
        entries = {'alias': {'kind': 'link', 'target': '/opt/rocm/synthetic-prune'}}
        with o.activate(self.selection), self.assertRaises(o.OmittedInputError):
            fs.resolve_link(self.roots[0][0], 'alias/file', entries)

    def test_system_resolution_and_external_verification_no_alias_fallback(self):
        self.fixture()
        candidate = {'root': self.roots[1][0], 'name': 'synthetic-prune/library'}
        with o.activate(self.selection), self.assertRaises(o.OmittedInputError):
            r.verify_external(candidate, self.budget())
        with o.activate(self.selection), self.assertRaises(o.OmittedInputError):
            r._system('/opt/rocm/synthetic-prune/library', self.budget())

    def test_required_lock_interpreter_and_alias_pins_never_drop(self):
        self.fixture()
        with o.activate(self.selection), patch.object(b, '_ROOT', self.private.parent), patch.object(b, '_LOCKS', ((self.private.name, '0' * 64),)), self.assertRaises(o.OmittedInputError):
            b._lock_pins(self.budget())
        seal = canonical_json({'files': [{'path': str(self.private), 'size_bytes': 0, 'sha256': '0' * 64}] * 154})
        seal_path = self.file('metadata/seal.json', seal)
        with o.activate(self.selection), patch.object(b, '_HOST_SEAL', seal_path), patch.object(b, '_HOST_SEAL_SHA', hashlib.sha256(seal).hexdigest()), patch.object(b, '_lock_pins', return_value=[]), self.assertRaises(o.OmittedInputError):
            b._pins({}, self.budget())
        with o.activate(self.selection), patch.object(b, '_PYTHON', str(self.pruned)), self.assertRaises(o.OmittedInputError):
            b._interpreter({})
        with o.activate(self.selection), patch.object(b, '_ROCM_VENV', str(self.pruned)), self.assertRaises(o.OmittedInputError):
            b._cross_aliases({})

    def test_required_pin_alias_normalization_is_fatal_before_selection(self):
        self.fixture()
        seal = canonical_json({'files': [{'path': '/opt/rocm/ordinary', 'size_bytes': 0, 'sha256': '0' * 64}] * 154})
        seal_path = self.file('metadata/seal-alias.json', seal)
        with o.activate(self.selection), patch.object(b, '_HOST_SEAL', seal_path), patch.object(b, '_HOST_SEAL_SHA', hashlib.sha256(seal).hexdigest()), patch.object(b, '_lock_pins', return_value=[]), patch.object(r, '_selected', side_effect=AssertionError('pin reinterpreted')), self.assertRaises(o.OmissionContractError):
            b._pins({}, self.budget())
        with o.activate(self.selection), patch.object(b, '_ROOT', Path('/opt/rocm')), patch.object(b, '_LOCKS', (('ordinary', '0' * 64),)), patch.object(ident, 'bounded_read', side_effect=AssertionError('lock reinterpreted')), self.assertRaises(o.OmissionContractError):
            b._lock_pins(self.budget())

    def test_source_rewalk_same_selection_and_mutation_fatal(self):
        self.fixture()
        with o.activate(self.selection):
            inventories = {root: fs.inventory(root, self.budget()) for root, _ in self.roots}
            b._verify_sources(inventories, {'external': {}}, self.budget())
            self.pruned.chmod(0o755)
            with self.assertRaises(o.OmissionContractError):
                b._verify_sources(inventories, {'external': {}}, self.budget())

    def test_unfiltered_output_inventory_and_mapping_reject_reintroduction(self):
        self.fixture()
        out = self.root / 'output'
        out.mkdir()
        (out / 'unexpected').write_bytes(b'output')
        with o.activate(self.selection), self.assertRaisesRegex(ValueError, 'path set changed'):
            fs.verify_tree(str(out), {}, self.budget())
        with o.activate(self.selection), patch.object(b, '_ROOTS', self.roots), self.assertRaises(o.OmittedInputError):
            b._context_records({'rocm': {'synthetic-prune/file': {'kind': 'file'}}}, b._recipe())

    def test_public_signatures_and_omission_overrides(self):
        self.assertEqual(str(inspect.signature(b.prepare_runtime_context)), '(attempt_id)')
        self.assertEqual(str(inspect.signature(b.verify_context)), '(attempt_id)')
        for fn in (b.prepare_runtime_context, b.verify_context):
            with self.assertRaises(TypeError):
                fn('synthetic', omission_policy={})
        self.assertEqual((b._SECONDS, b._CLEANUP_SECONDS, b._ADDRESS_SPACE, b._FREE_DISK), (600, 10, 2 * 1024**3, 100 * 1024**3))
        self.assertEqual((fs._MAX_TOTAL, fs._MAX_FILE, fs._MAX_ENTRIES, fs._MAX_PATH, fs._MAX_MANIFEST), (32 * 1024**3, 3 * 1024**3, 100000, 512, 32 * 1024**2))

    def test_context_immutable_no_nested_replacement_and_reset(self):
        self.fixture()
        with self.assertRaises(FrozenInstanceError):
            self.selection.anchors = ()
        with o.activate(self.selection):
            with self.assertRaises(o.OmissionContractError), o.activate(o._Selection((), ())):
                pass
        self.assertIsNone(o.current())

    def test_ordinary_unresolved_preserves_completion_and_build_gate(self):
        self.fixture()
        with o.activate(self.selection):
            row = r._dependency('libmissing.so', self.roots[0][0], {'runpath': [], 'rpath': []}, {}, self.budget())
        self.assertEqual(row['status'], 'unresolved')
        self.assertIn('static ELF dependency closure unresolved', b._build_plan(self.root, {'unresolved': [row]})['gates'])

    def test_reader_exact_hash_size_eof_schema_mode_nofollow_redaction(self):
        self.fixture()
        data = canonical_json(self.report())
        report = self.file('metadata/report.json', data, 0o600)
        with ExitStack() as stack:
            for name, value in (('_REPORT', str(report)), ('_REPORT_SIZE', len(data)), ('_REPORT_SHA', hashlib.sha256(data).hexdigest()),
                                ('_SELECTORS', tuple((a.label, a.kind, a.digest) for a in self.anchors))):
                stack.enter_context(patch.object(o, name, value))
            stack.enter_context(patch.object(b, '_ROOTS', self.roots))
            self.assertEqual(o.load(self.budget()).manifest()['observed_omitted_entries'], 2)
            for value in (b'short', data + b'x', data[:-1] + b'x'):
                report.write_bytes(value)
                with self.assertRaisesRegex(o.OmissionContractError, '^invalid fixed omission contract$'):
                    o.load(self.budget())
            report.write_bytes(data)
            report.chmod(0o644)
            with self.assertRaises(o.OmissionContractError):
                o.load(self.budget())
            report.unlink()
            report.symlink_to(self.private)
            with self.assertRaisesRegex(o.OmissionContractError, '^invalid fixed omission contract$'):
                o.load(self.budget())

    def test_report_descriptor_metadata_and_stability_fail_closed(self):
        self.fixture()
        data = canonical_json(self.report())
        report = self.file('metadata/report.json', data, 0o600)
        original = os.fstat
        inode = report.stat().st_ino
        with ExitStack() as stack:
            for name, value in (('_REPORT', str(report)), ('_REPORT_SIZE', len(data)), ('_REPORT_SHA', hashlib.sha256(data).hexdigest())):
                stack.enter_context(patch.object(o, name, value))
            for field in ('st_uid', 'st_gid', 'st_nlink', 'st_mode'):
                def wrong(fd):
                    info = original(fd)
                    if info.st_ino != inode or not stat.S_ISREG(info.st_mode):
                        return info
                    return changed_stat(info, field)
                with patch.object(os, 'fstat', side_effect=wrong), self.assertRaises(o.OmissionContractError):
                    o.load(self.budget())
            calls = 0
            def mutate(fd):
                nonlocal calls
                info = original(fd)
                if info.st_ino != inode or not stat.S_ISREG(info.st_mode):
                    return info
                calls += 1
                return changed_stat(info, 'st_gid') if calls > 1 else info
            with patch.object(os, 'fstat', side_effect=mutate), self.assertRaises(o.OmissionContractError):
                o.load(self.budget())
            parent_alias = report.parent.parent / 'metadata-alias'
            parent_alias.symlink_to(report.parent)
            with patch.object(o, '_REPORT', str(parent_alias / report.name)), self.assertRaises(o.OmissionContractError):
                o.load(self.budget())
            reads = []
            def capped(fd, size):
                reads.append(size)
                return b'x' * size
            with patch.object(os, 'read', side_effect=capped), self.assertRaises(o.OmissionContractError):
                o.load(self.budget())
            self.assertEqual(reads, [len(data), 1])

    def test_unknown_symlink_mapping_does_not_fallback(self):
        self.fixture()
        inv = {self.roots[0][0]: {'entries': {'alias': {'kind': 'link', 'target': '/unknown-namespace/library'}}}}
        with o.activate(self.selection), self.assertRaises(o.OmissionContractError):
            r._selected(self.roots[0][0] + '/alias', inv)

    def test_known_cross_root_alias_and_cycle(self):
        self.fixture()
        self.file('rocm/ordinary', b'included')
        inv = {self.roots[0][0]: {'entries': {'alias': {'kind': 'link', 'target': self.roots[1][0] + '/ordinary'}}},
               self.roots[1][0]: {'entries': {'ordinary': {'kind': 'file'}}}}
        with o.activate(self.selection):
            self.assertEqual(r._selected(self.roots[0][0] + '/alias', inv), self.roots[1][0] + '/ordinary')
            inv[self.roots[1][0]]['entries']['ordinary'] = {'kind': 'link', 'target': self.roots[0][0] + '/alias'}
            with self.assertRaisesRegex(ValueError, 'cycle'):
                r._selected(self.roots[0][0] + '/alias', inv)

    def test_raw_hash_and_unknown_descriptor_cannot_bypass_active_guard(self):
        self.fixture()
        raw = os.open(self.private, os.O_RDONLY)
        try:
            with o.activate(self.selection), patch.object(os, 'read', side_effect=AssertionError('payload')), self.assertRaises(o.OmissionContractError):
                fs.hash_fd(raw, self.budget())
        finally:
            os.close(raw)



class TraversalReviewTests(fixtures.ContextCase):
    fixture = OmissionTests.fixture

    def test_alias_noncanonical_pass_prunes_but_parent_walk_never_enters(self):
        self.fixture()
        with o.activate(self.selection), forbid_open(self, 'synthetic-prune'):
            self.assertEqual(fs.inventory('/opt/rocm/./', self.budget())['entries'], {})
        hidden = self.root / 'parent/runtime/omitted'
        hidden.mkdir(parents=True)
        (hidden / 'sentinel').write_bytes(b'never listed')
        selected = o._Selection((anchor(hidden, hidden.parent, 'rocm', 'directory'),), ())
        actual_scandir = os.scandir
        def safe_scandir(fd):
            self.assertNotEqual(os.fstat(fd).st_ino, hidden.stat().st_ino)
            return actual_scandir(fd)
        with o.activate(selected), forbid_open(self, 'omitted'), patch.object(os, 'scandir', side_effect=safe_scandir), self.assertRaises(o.OmittedInputError):
            fs.inventory(str(hidden.parent.parent), self.budget())

    def test_known_directory_identity_refused_before_any_alias_open(self):
        self.fixture()
        alias = self.pruned.parent / 'ordinary-directory'
        alias.mkdir()
        self.file('rocm/ordinary-directory/leaf')
        actual_stat = os.stat
        omitted_info = self.pruned.stat()
        def alias_stat(path, *args, **kwargs):
            return omitted_info if os.fsdecode(path) == alias.name else actual_stat(path, *args, **kwargs)
        with o.activate(self.selection), patch.object(os, 'stat', side_effect=alias_stat), forbid_open(self, alias.name):
            with self.assertRaises(o.OmittedInputError), fs.open_absolute(str(alias), self.budget()):
                pass
            with self.assertRaises(o.OmittedInputError):
                fs.inventory(self.roots[1][0], self.budget())
            with fs.open_absolute(self.roots[1][0], self.budget()) as fd:
                with self.assertRaises(o.OmittedInputError), fs.parent_fd(fd, alias.name + '/leaf', budget=self.budget()):
                    pass

    def test_multihop_alias_closure_cycle_and_expanding_chain_refuse(self):
        self.fixture()
        aliases = (('/synthetic-a', '/synthetic-b'), ('/synthetic-b', '/opt/rocm')) + self.selection.aliases
        with o.activate(o._Selection(self.anchors, aliases)), self.assertRaises(o.OmittedInputError):
            o.guard('/synthetic-a/./synthetic-prune/child')
        for aliases in ((('/synthetic-a', '/synthetic-b'), ('/synthetic-b', '/synthetic-a')),
                        (('/synthetic-a', '/synthetic-a/deeper'),)):
            with o.activate(o._Selection(self.anchors, aliases)), self.assertRaises(o.OmissionContractError):
                o.guard('/synthetic-a/child')


class OmissionBundleTests(fixtures.ContextCase):
    def test_end_to_end_synthetic_omissions_manifest_and_final_rewalks(self):
        stack = fixtures.BundleTests.fixture(self)
        private = self.file('source/cpython/synthetic-hidden.pem', b'no read')
        pruned = self.root / 'source/rocm/synthetic-prune'
        pruned.mkdir(mode=0o775)
        pruned.chmod(0o775)
        selected = o._Selection((anchor(private, private.parent, 'cpython', 'file'),
                                 anchor(pruned, pruned.parent, 'rocm', 'directory')), ())
        stack.enter_context(patch.object(o, 'load', return_value=selected))
        result = b.prepare_runtime_context('omission-synthetic')
        self.assertEqual(result['status'], 'complete')
        plan = b.verify_context('omission-synthetic')
        self.assertFalse(plan['executable'])
        attempt = b._attempt_path('omission-synthetic')
        manifest = json.loads((attempt / 'manifest.json').read_bytes())
        self.assertEqual(manifest['omissions'], selected.manifest())
        self.assertNotIn('synthetic-hidden', json.dumps(manifest))
        self.assertNotIn('synthetic-prune', json.dumps(manifest))
        self.assertIsNone(o.current())
        manifest['omissions']['observed_omitted_entries'] = 0
        payload = canonical_json(manifest)
        (attempt / 'manifest.json').chmod(0o600)
        (attempt / 'manifest.json').write_bytes(payload)
        receipt = json.loads((attempt / 'complete.json').read_bytes())
        receipt.update(manifest_sha256=hashlib.sha256(payload).hexdigest(), manifest_size_bytes=len(payload))
        (attempt / 'complete.json').chmod(0o600)
        (attempt / 'complete.json').write_bytes(canonical_json(receipt))
        with self.assertRaisesRegex(SystemExit, '^fatal redacted omission failure$'):
            b.verify_context('omission-synthetic')

    def test_fatal_receipt_contains_fixed_category_no_exception_text(self):
        stack = fixtures.BundleTests.fixture(self)
        stack.enter_context(patch.object(b, '_copy_context', side_effect=o.OmittedInputError()))
        with self.assertRaisesRegex(SystemExit, '^fatal redacted omission failure$'):
            b.prepare_runtime_context('fatal-synthetic')
        failure = json.loads((b._attempt_path('fatal-synthetic') / 'incomplete.json').read_bytes())
        self.assertEqual(failure, {'status': 'incomplete', 'error_type': 'OmittedInputError', 'reason': 'fatal omitted runtime input',
                                   'diagnostic': {'version': 1, 'stage': 'source-before', 'category': 'OmittedInputError'}})
        self.assertIsNone(o.current())


class RedactionTests(fixtures.ContextCase):
    def test_arbitrary_exception_sentinel_absent_from_receipt_and_public_traceback(self):
        stack = fixtures.BundleTests.fixture(self)
        sentinel = 'invented-sensitive-sentinel'
        for name, error, expected in (('value', ValueError(sentinel), ValueError),
                                      ('timeout', TimeoutError(sentinel), TimeoutError),
                                      ('unknown', LookupError(sentinel), RuntimeError)):
            with patch.object(b, '_copy_context', side_effect=error):
                try:
                    b.prepare_runtime_context('redacted-' + name)
                except expected as caught:
                    rendered = ''.join(traceback.format_exception(caught))
                    self.assertNotIn(sentinel, rendered)
                    self.assertIsNone(caught.__context__)
                    self.assertIsNone(caught.__cause__)
                    self.assertEqual(str(caught), 'runtime preparation failed')
                else:
                    self.fail('expected public failure')
            payload = (b._attempt_path('redacted-' + name) / 'incomplete.json').read_bytes()
            self.assertNotIn(sentinel.encode(), payload)
            self.assertIsNone(o.current())

    def test_reverification_original_exception_is_detached(self):
        stack = fixtures.BundleTests.fixture(self)
        sentinel = 'invented-reverify-sensitive-sentinel'
        for error, expected in ((ValueError(sentinel), ValueError), (o.OmittedInputError(), SystemExit)):
            with patch.object(b, '_verify_context', side_effect=error):
                try:
                    b.verify_context('synthetic-detached')
                except expected as caught:
                    self.assertIsNone(caught.__context__)
                    self.assertIsNone(caught.__cause__)
                    self.assertNotIn(sentinel, ''.join(traceback.format_exception(caught)))
                else:
                    self.fail('expected public failure')
            self.assertIsNone(o.current())
