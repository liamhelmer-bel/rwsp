"""Synthetic-only boundary tests; installed runtimes and engines are never opened."""
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import rocm_context_fs as fs
from rwsp import rocm_context_omission as omission
from rwsp import rocm_context_elf as elf
from rwsp import rocm_context_identity as ident
from rwsp import rocm_context_resolve as resolve
from rwsp import rocm_container_bundle as bundle


def fixture_elf(needed=(), runpath=None, soname=None, versions=()):
    strings = bytearray(b'\0')
    def string(value):
        offset = len(strings)
        strings.extend(value.encode() + b'\0')
        return offset
    tags = [(1, string(name)) for name in needed]
    if runpath is not None:
        tags.append((29, string(runpath)))
    if soname is not None:
        tags.append((14, string(soname)))
    version_names = [string(name) for name in versions]
    library = string(needed[0] if needed else 'libfixture.so')
    base, dynamic_offset, string_offset, version_offset = 0x400000, 256, 1024, 2048
    if versions:
        tags.extend([(0x6ffffffe, base + version_offset), (0x6fffffff, 1)])
    tags.extend([(5, base + string_offset), (10, len(strings)), (0, 0)])
    dynamic = b''.join(struct.pack('<qQ', *tag) for tag in tags)
    if len(dynamic) > string_offset - dynamic_offset:
        raise ValueError('test fixture too large')
    result = bytearray(4096)
    ident_bytes = b'\x7fELF\x02\x01\x01' + bytes(9)
    struct.pack_into('<16sHHIQQQIHHHHHH', result, 0, ident_bytes, 3, 62, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    struct.pack_into('<IIQQQQQQ', result, 64, 1, 5, 0, base, base, len(result), len(result), 4096)
    struct.pack_into('<IIQQQQQQ', result, 120, 2, 4, dynamic_offset, base + dynamic_offset, 0, len(dynamic), len(dynamic), 8)
    result[dynamic_offset:dynamic_offset + len(dynamic)] = dynamic
    result[string_offset:string_offset + len(strings)] = strings
    if versions:
        struct.pack_into('<HHIII', result, version_offset, 1, len(versions), library, 16, 0)
        for index, name in enumerate(version_names):
            struct.pack_into('<IHHII', result, version_offset + 16 + index * 16, 0, 0, 0, name, 16 if index + 1 < len(versions) else 0)
    return bytes(result)


class ContextCase(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).absolute().parent.parent / 'artifacts'
        base.mkdir(exist_ok=True, mode=0o700)
        self.root = Path(tempfile.mkdtemp(prefix='rocm-synthetic-', dir=base))
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for directory, dirs, _ in os.walk(self.root, followlinks=False):
            os.chmod(directory, 0o700)
            for name in dirs:
                path = Path(directory) / name
                if not path.is_symlink():
                    os.chmod(path, 0o700)
        shutil.rmtree(self.root)

    def budget(self):
        return fs.Budget(time.monotonic() + 30)

    def file(self, relative, value=b'fixture', mode=0o644):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
        path.chmod(mode)
        return path

    def inspect(self, value):
        path = self.file('elf-fixture', value)
        with fs.open_absolute(str(path.parent)) as root, fs.regular_fd(root, path.name) as fd:
            return elf.inspect_elf(fd, self.budget().check)


class ElfTests(ContextCase):
    def test_needed_origin_soname_and_all_version_classes(self):
        report = self.inspect(fixture_elf(('libfixture.so',), '$ORIGIN/../lib', 'libself.so',
                                         ('GLIBC_2.9', 'GLIBC_2.34', 'GLIBCXX_3.4.30', 'VENDOR_1', 'GLIBC_PRIVATE')))
        self.assertEqual(report['needed'], ['libfixture.so'])
        self.assertEqual(report['runpath'], ['$ORIGIN/../lib'])
        self.assertEqual(report['soname'], 'libself.so')
        self.assertEqual(report['glibc_required'], 'GLIBC_2.34')
        self.assertEqual(report['glibcxx_required'], 'GLIBCXX_3.4.30')
        self.assertEqual(report['other_versions'], ['GLIBC_PRIVATE', 'VENDOR_1'])

    def test_nonelf_and_static_elf_are_distinguished(self):
        self.assertIsNone(self.inspect(b'not ELF'))
        raw = bytearray(fixture_elf())
        struct.pack_into('<H', raw, 56, 0)
        self.assertEqual(self.inspect(raw)['needed'], [])

    def test_malformed_and_unsupported_elf_refuse(self):
        raw = fixture_elf(('libx.so',))
        bad_class = bytearray(raw)
        bad_class[4] = 1
        bad_address = bytearray(raw)
        struct.pack_into('<Q', bad_address, 256 + 16 + 8, 2**63)
        unterminated = bytearray(raw)
        # The final DT_NULL becomes another non-terminating tag.
        struct.pack_into('<q', unterminated, 256 + 3 * 16, 99)
        for value in (b'\x7fELF', bad_class, bad_address, unterminated):
            with self.subTest(value=len(value)), self.assertRaises((ValueError, struct.error)):
                self.inspect(value)

    def test_version_cycle_refuses(self):
        raw = bytearray(fixture_elf(('libx.so',), versions=('GLIBC_2.34',)))
        struct.pack_into('<I', raw, 2048 + 12, 16)
        with self.assertRaises(ValueError):
            self.inspect(raw)

    def test_parser_table_budget_and_deadline(self):
        with patch.object(elf, '_MAX_TABLE', 32), self.assertRaises(ValueError):
            self.inspect(fixture_elf())
        path = self.file('deadline', fixture_elf())
        with path.open('rb') as stream, self.assertRaises(TimeoutError):
            elf.inspect_elf(stream.fileno(), fs.Budget(0).check)


class FilesystemTests(ContextCase):
    def source(self):
        self.file('source/dir/file', b'abc', 0o6755)
        os.symlink('dir/file', self.root / 'source/link')
        (self.root / 'destination').mkdir()
        return str(self.root / 'source'), str(self.root / 'destination')

    def test_streamed_copy_normalizes_and_has_independent_single_links(self):
        source, destination = self.source()
        os.link(self.root / 'source/dir/file', self.root / 'source/second')
        inv = fs.inventory(source, self.budget())
        fs.validate_links(source, inv, {})
        with patch.object(fs, '_CHUNK', 2):
            output = fs.copy_tree(source, inv, destination, self.budget())
            fs.verify_tree(destination, output, self.budget())
        self.assertEqual(output['dir/file']['mode'], 0o555)
        self.assertEqual(os.stat(destination + '/dir/file').st_nlink, 1)
        self.assertNotEqual(os.stat(destination + '/dir/file').st_ino, os.stat(source + '/dir/file').st_ino)

    def test_preinventory_source_mutation_refuses_copy(self):
        source, destination = self.source()
        inv = fs.inventory(source, self.budget())
        (self.root / 'source/dir/file').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            fs.copy_tree(source, inv, destination, self.budget())

    def test_output_hardlinks_and_link_target_drift_refuse(self):
        source, destination = self.source()
        output = fs.copy_tree(source, fs.inventory(source, self.budget()), destination, self.budget())
        os.link(Path(destination) / 'dir/file', self.root / 'outside-hardlink')
        with self.assertRaises(ValueError):
            fs.verify_tree(destination, output, self.budget())
        (self.root / 'outside-hardlink').unlink()
        (Path(destination) / 'link').unlink()
        os.symlink('dir', Path(destination) / 'link')
        with self.assertRaises(ValueError):
            fs.verify_tree(destination, output, self.budget())

    def test_exact_output_set_hash_mode_and_link_drift(self):
        source, destination = self.source()
        output = fs.copy_tree(source, fs.inventory(source, self.budget()), destination, self.budget())
        file = Path(destination) / 'dir/file'
        file.chmod(0o755)
        with self.assertRaises(ValueError):
            fs.verify_tree(destination, output, self.budget())
        file.write_bytes(b'bad')
        file.chmod(0o555)
        with self.assertRaises(ValueError):
            fs.verify_tree(destination, output, self.budget())
        file.chmod(0o755)
        file.write_bytes(b'abc')
        file.chmod(0o555)
        (Path(destination) / 'extra').write_bytes(b'x')
        with self.assertRaises(ValueError):
            fs.verify_tree(destination, output, self.budget())

    def test_lexical_links_internal_directory_cycles_and_escape(self):
        source, _ = self.source()
        os.symlink('dir', self.root / 'source/directory-link')
        fs.validate_links(source, fs.inventory(source, self.budget()), {})
        os.symlink('../outside', self.root / 'source/escape')
        with self.assertRaises(ValueError):
            fs.validate_links(source, fs.inventory(source, self.budget()), {})
        (self.root / 'source/escape').unlink()
        os.symlink('cycle', self.root / 'source/cycle')
        with self.assertRaises(ValueError):
            fs.validate_links(source, fs.inventory(source, self.budget()), {})

    def test_symlink_ancestors_and_special_files_refuse(self):
        (self.root / 'real').mkdir()
        os.symlink('real', self.root / 'alias')
        with self.assertRaises(OSError), fs.open_absolute(str(self.root / 'alias')):
            pass
        os.mkfifo(self.root / 'real/fifo')
        with self.assertRaises(ValueError):
            fs.inventory(str(self.root / 'real'), self.budget())

    def test_writable_directory_and_ignored_or_secret_names_refuse(self):
        self.file('source/.containerignore')
        with self.assertRaises(ValueError):
            fs.inventory(str(self.root / 'source'), self.budget())
        (self.root / 'source/.containerignore').unlink()
        (self.root / 'source').chmod(0o777)
        with self.assertRaises(ValueError):
            fs.inventory(str(self.root / 'source'), self.budget())
        for name in ('../outside', '/absolute', 'a//b', 'x.key', '.env', 'x\\y'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                fs.relative(name)

    def test_sparse_file_perfile_total_entry_path_and_manifest_budgets(self):
        path = self.file('sparse')
        with path.open('r+b') as stream:
            stream.truncate(16 * 1024 * 1024)
        for key, limit in (('_MAX_FILE', 1024), ('_MAX_TOTAL', 1024), ('_MAX_ENTRIES', 0), ('_MAX_PATH', 2)):
            with self.subTest(key=key), patch.object(fs, key, limit), self.assertRaises(ValueError):
                fs.inventory(str(self.root), self.budget())
        with patch.object(fs, '_MAX_MANIFEST', 8), self.assertRaises(ValueError):
            ident.json_bytes({'long': 'metadata'}, self.budget())

    def test_per_chunk_deadline_refuses_and_leaves_partial_file(self):
        source, destination = self.source()
        inv = fs.inventory(source, self.budget())
        calls = 0
        budget = self.budget()
        def check():
            nonlocal calls
            calls += 1
            if calls > 3:
                raise TimeoutError('synthetic deadline')
        budget.check = check
        with patch.object(fs, '_CHUNK', 1), self.assertRaises(TimeoutError):
            fs.copy_tree(source, inv, destination, budget)


class ResolutionTests(ContextCase):
    def inventories(self):
        return {str(self.root / 'selected'): fs.inventory(str(self.root / 'selected'), self.budget())}

    def test_every_elf_including_unreachable_library_and_unknown_closure(self):
        self.file('selected/main', fixture_elf(('libc.so.6', 'libmissing.so')))
        self.file('selected/unreachable', fixture_elf(('libmissing2.so',)))
        self.file('selected/text', b'plain')
        with patch.object(resolve, '_SYSTEM', ()):
            result = resolve.closure(self.inventories(), self.budget())
        self.assertEqual(len(result['elf']), 2)
        self.assertEqual(len(result['unresolved']), 2)
        self.assertFalse(result['base_abi_verified'])
        self.assertFalse(result['dynamic_loading_complete'])
        self.assertEqual(result['elf'][str(self.root / 'selected/main')]['dependencies'][0]['status'], 'base-ABI-unverified')

    def test_origin_resolution_and_private_external_recursive_closure(self):
        self.file('selected/main', fixture_elf(('liblocal.so', 'libexternal.so'), '$ORIGIN/lib'))
        self.file('selected/lib/liblocal.so', fixture_elf())
        self.file('system/libexternal.so.1', fixture_elf(('libc.so.6',), soname='libexternal.so.1'))
        os.symlink('libexternal.so.1', self.root / 'system/libexternal.so')
        with patch.object(resolve, '_SYSTEM', (str(self.root / 'system'),)):
            result = resolve.closure(self.inventories(), self.budget())
            for candidate in result['external'].values():
                resolve.verify_external(candidate, self.budget())
        self.assertEqual(len(result['elf']), 3)
        self.assertEqual(len(result['external']), 1)
        self.assertEqual(result['unresolved'], [])
        self.assertEqual(next(iter(result['external'].values()))['aliases'], ['libexternal.so'])

    def test_core_exclusion_including_canonical_and_soname_aliases(self):
        for name in ('libc.so.6', 'libm.so', 'libm-2.31.so', 'ld-linux-x86-64.so.2', 'libpthread.so.0', 'libdl.so.2', 'librt.so.1'):
            self.assertTrue(resolve.core(name), name)
        self.assertFalse(resolve.core('libmagma.so'))
        self.file('selected/main', fixture_elf(('libinnocent.so',)))
        self.file('system/libinnocent.so', fixture_elf(soname='libc.so.6'))
        with patch.object(resolve, '_SYSTEM', (str(self.root / 'system'),)), self.assertRaises(ValueError):
            resolve.closure(self.inventories(), self.budget())

    def test_unsupported_search_is_explicit_and_malformed_unreachable_refuses(self):
        self.file('selected/main', fixture_elf(('libfoo.so',), '$LIB'))
        with patch.object(resolve, '_SYSTEM', ()):
            self.assertEqual(resolve.closure(self.inventories(), self.budget())['unresolved'][0]['reason'], 'unsupported loader search')
        self.file('selected/bad', b'\x7fELFbad')
        with self.assertRaises(ValueError):
            resolve.closure(self.inventories(), self.budget())

    def test_system_alias_cycle_escape_and_mutation_refuse(self):
        self.file('system/file', fixture_elf())
        os.symlink('/unselected/file', self.root / 'system/escape')
        os.symlink('cycle', self.root / 'system/cycle')
        with patch.object(resolve, '_SYSTEM', (str(self.root / 'system'),)):
            for name in ('escape', 'cycle'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    resolve._system(str(self.root / 'system' / name), self.budget())
            candidate = resolve._system(str(self.root / 'system/file'), self.budget())
            self.file('system/file', b'changed')
            with self.assertRaises(ValueError):
                resolve.verify_external(candidate, self.budget())

    def test_private_soname_collision_refuses(self):
        self.file('selected/main', fixture_elf(('libone.so', 'libtwo.so')))
        self.file('system/libone.so', fixture_elf(soname='libshared.so'))
        self.file('system/libtwo.so', fixture_elf(soname='libshared.so'))
        with patch.object(resolve, '_SYSTEM', (str(self.root / 'system'),)), self.assertRaises(ValueError):
            resolve.closure(self.inventories(), self.budget())


class BundleTests(ContextCase):
    def fixture(self):
        roots = []
        for stage in ('cpython', 'rocm-venv', 'cpu-venv', 'rocm', 'amdgpu'):
            (self.root / 'source' / stage).mkdir(parents=True)
            roots.append((str(self.root / 'source' / stage), stage))
        python = self.file('source/cpython/bin/python3.11', b'python-fixture', 0o755)
        home_alias = str(self.root / 'source/cpython-home')
        for stage in ('rocm-venv', 'cpu-venv'):
            (self.root / 'source' / stage / 'bin').mkdir()
            for name, target in (('python', home_alias + '/bin/python3.11'), ('python3', 'python'), ('python3.11', 'python')):
                os.symlink(target, self.root / 'source' / stage / 'bin' / name)
        stack = ExitStack()
        values = {'_ROOT': self.root, '_ROOTS': tuple(roots), '_PYTHON': roots[0][0], '_HOME_ALIAS': home_alias,
                  '_ROCM_VENV': roots[1][0], '_CPU_VENV': roots[2][0], '_FREE_DISK': 0,
                  '_INTERPRETER': {'size_bytes': python.stat().st_size, 'mode': 0o755, 'sha256': hashlib.sha256(python.read_bytes()).hexdigest()},
                  '_ALIASES': (('/fixed/python-home', 'cpython'), ('/opt/rocm', 'rocm-7.2.4'))}
        for key, value in values.items():
            stack.enter_context(patch.object(bundle, key, value))
        stack.enter_context(patch.object(omission, 'load', return_value=omission._Selection((), ())))
        stack.enter_context(patch.object(bundle, '_pins', return_value={'synthetic': True}))
        stack.enter_context(patch.object(ident, 'source_commit', return_value='a' * 40))
        stack.enter_context(patch.object(bundle.resource, 'setrlimit'))
        self.addCleanup(stack.close)
        return stack

    def test_complete_context_fixed_recipe_dry_argv_and_reverification(self):
        self.fixture()
        with patch('subprocess.run', side_effect=AssertionError('child forbidden')), patch('subprocess.Popen', side_effect=AssertionError('child forbidden')):
            receipt = bundle.prepare_runtime_context('synthetic')
            plan = bundle.verify_context('synthetic')
        self.assertEqual(receipt['status'], 'complete')
        self.assertFalse(plan['executable'])
        self.assertIsNone(plan['image_id'])
        self.assertEqual(plan['base_replacements'], [])
        self.assertIn('--network=none', plan['argv'])
        self.assertIn('--pull=never', plan['argv'])
        self.assertIn('--layers=false', plan['argv'])
        context = bundle._attempt_path('synthetic') / 'context'
        recipe = (context / 'Containerfile').read_text()
        self.assertNotIn('RUN ', recipe)
        self.assertEqual(recipe.count('COPY '), 7)
        self.assertTrue((context / 'runtime/aliases/fixed/python-home').is_symlink())
        self.assertTrue((context / 'runtime/aliases/opt/rocm').is_symlink())
        self.assertIn('USER 1001:1004', recipe)
        with self.assertRaises(FileExistsError):
            bundle.prepare_runtime_context('synthetic')

    def test_failure_consumes_attempt_without_complete(self):
        self.fixture()
        with patch.object(bundle, '_copy_context', side_effect=ValueError('synthetic failure')), self.assertRaises(ValueError):
            bundle.prepare_runtime_context('failed')
        attempt = bundle._attempt_path('failed')
        self.assertTrue((attempt / 'consumed').exists())
        self.assertTrue((attempt / 'started.json').exists())
        self.assertTrue((attempt / 'incomplete.json').exists())
        self.assertFalse((attempt / 'complete.json').exists())
        with self.assertRaises(FileExistsError):
            bundle.prepare_runtime_context('failed')

    def test_alias_literal_and_final_interpreter_drift_refuse(self):
        self.fixture()
        alias = Path(bundle._ROCM_VENV) / 'bin/python3'
        alias.unlink()
        os.symlink('python3.11', alias)
        with self.assertRaises(ValueError):
            bundle.prepare_runtime_context('bad-alias')
        alias.unlink()
        os.symlink('python', alias)
        self.file('source/cpython/bin/python3.11', b'wrong', 0o755)
        with self.assertRaises(ValueError):
            bundle.prepare_runtime_context('bad-interpreter')

    def test_changed_context_and_containerignore_are_rejected(self):
        self.fixture()
        bundle.prepare_runtime_context('drift')
        context = bundle._attempt_path('drift') / 'context'
        (context / '.containerignore').write_bytes(b'anything')
        with self.assertRaises(ValueError):
            bundle.verify_context('drift')

    def test_admission_identity_disk_and_public_overrides_refuse(self):
        self.fixture()
        with patch.object(bundle, '_UID', -1), self.assertRaises(ValueError):
            bundle.prepare_runtime_context('identity')
        with patch.object(bundle, '_FREE_DISK', 2**100), self.assertRaises(ValueError):
            bundle.prepare_runtime_context('disk')
        for attempt in ('../outside', '/absolute', 'UPPER', ''):
            with self.subTest(attempt=attempt), self.assertRaises(ValueError):
                bundle.prepare_runtime_context(attempt)
        with self.assertRaises(TypeError):
            bundle.prepare_runtime_context('overrides', source_root='/anywhere')

    def test_deadline_and_manifest_overflow_leave_incomplete(self):
        self.fixture()
        with patch.object(fs, '_MAX_MANIFEST', 4096), self.assertRaises(ValueError):
            bundle.prepare_runtime_context('manifest-limit')
        self.assertFalse((bundle._attempt_path('manifest-limit') / 'complete.json').exists())
        with patch.object(bundle, '_SECONDS', 0), self.assertRaises(TimeoutError):
            bundle.prepare_runtime_context('deadline')

    def test_final_source_rewalk_stops_completion(self):
        self.fixture()
        original = bundle._verify_sources
        calls = 0
        def mutate_after_first_check(inventories, closure, budget):
            nonlocal calls
            original(inventories, closure, budget)
            calls += 1
            if calls == 1:
                self.file('source/cpython/new-source-entry', b'changed')
        with patch.object(bundle, '_verify_sources', side_effect=mutate_after_first_check), self.assertRaises(ValueError):
            bundle.prepare_runtime_context('final-mutation')
        self.assertFalse((bundle._attempt_path('final-mutation') / 'complete.json').exists())

    def test_fixed_lock_content_pins_refuse_drift(self):
        lock = self.file('uv.lock', b'frozen-lock')
        with patch.object(bundle, '_ROOT', self.root), patch.object(bundle, '_LOCKS', (('uv.lock', hashlib.sha256(lock.read_bytes()).hexdigest()),)):
            self.assertEqual(bundle._lock_pins(self.budget())[0]['size_bytes'], 11)
            lock.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                bundle._lock_pins(self.budget())


if __name__ == '__main__':
    unittest.main()
