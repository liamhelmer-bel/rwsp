"""Static channel and production-branch fixtures; no target runtime or service."""
from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rwsp import rocm_prepare_early as early
from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_early_v4_contract as literal
from rwsp import rocm_prepare_early_parents as parents
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_context_prepare_early_v4 as entry
from rwsp import rocm_context_child_early_v4 as child
from rwsp import rocm_prepare_provenance as p

_CPU = '/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/bin/python'


def encoded(stage='disk_floor', category='FileNotFoundError'):
    return early._PREFIX + json.dumps({'schema': 1, 'stage': stage, 'category': category},
        separators=(',', ':')).encode() + b'\n'


class ChannelTests(unittest.TestCase):
    def test_exact_valid_record_and_null_unknown_fallback(self):
        value = early.decode(b'', encoded(), 1)
        self.assertEqual((value['state'], value['stage'], value['category']),
            ('available', 'disk_floor', 'FileNotFoundError'))
        for data in (b'', encoded('unknown', 'unknown'), encoded('unknown', 'ValueError')):
            value = early.decode(b'', data, 1)
            self.assertEqual((value['state'], value['stage'], value['category']), ('unknown', None, None))
        self.assertEqual(early.decode(b'', encoded(), 0)['parse_status'], 'exit_mismatch')
        self.assertEqual(early.decode(b'x', encoded(), 1)['parse_status'], 'stdout_nonempty')
        value = early.decode(None, None, None)
        self.assertEqual(value['parse_status'], 'capture_failed')
        self.assertIsNone(value['stdout_bytes'])

    def test_malformed_duplicate_extra_private_and_oversized_never_leak(self):
        examples = [encoded()[:-1], encoded() + encoded(), b'private-sentinel\n', b'x'*513,
            early._PREFIX + b'{"schema":1,"schema":1,"stage":"disk_floor","category":"OSError"}\n',
            early._PREFIX + b'{"schema":true,"stage":"disk_floor","category":"OSError"}\n',
            early._PREFIX + b'{"schema":1,"stage":"private-sentinel","category":"OSError"}\n',
            early._PREFIX + b'{"schema":1,"stage":"disk_floor","category":"private-sentinel"}\n',
            early._PREFIX + b'{"schema":1,"stage":"disk_floor","category":"OSError","extra":0}\n',
            early._PREFIX + b' {"schema":1,"stage":"disk_floor","category":"OSError"}\n',
            early._PREFIX + b'\xff\n', early._PREFIX + b'[]\n', encoded() + b' ']
        for data in examples:
            with self.subTest(size=len(data)):
                value = early.decode(b'', data, 1)
                self.assertEqual((value['state'], value['stage'], value['category']), ('unknown', None, None))
                self.assertNotIn('private-sentinel', json.dumps(value))
        self.assertIsNone(early.decode(b'', b'x'*513, 1)['stderr_bytes'])

    def test_first_failure_and_one_nonblocking_pipe_write(self):
        value = early._Early()
        value.stage = 'disk_floor'
        value.capture(FileNotFoundError('private-sentinel'))
        value.stage = 'client_close'
        value.capture(PermissionError('second-private'))
        with patch.object(early.os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFIFO)), patch.object(early.os, 'set_blocking') as blocking, patch.object(early.os, 'write', return_value=2) as write:
            value.emit(time.monotonic() + 1.0)
        blocking.assert_called_once_with(2, False)
        write.assert_called_once_with(2, encoded())

    def test_missing_full_closed_regular_pipe_and_expired_budget_are_bounded(self):
        for failure in (BlockingIOError(), BrokenPipeError(), OSError()):
            value = early._Early()
            with patch.object(early.os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFIFO)), patch.object(early.os, 'set_blocking'), patch.object(early.os, 'write', side_effect=failure) as write:
                value.emit(time.monotonic() + 1.0)
                write.assert_called_once()
        with patch.object(early.os, 'write') as write:
            early._Early().emit(time.monotonic() - 1.0)
            early._Early().emit(None)
            write.assert_not_called()
        with patch.object(early.os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFREG)), patch.object(early.os, 'write') as write:
            early._Early().emit(time.monotonic() + 1.0)
            write.assert_not_called()

    def test_real_full_closed_and_absent_stderr_pipe_do_not_block(self):
        root = str(Path(__file__).resolve().parents[1])
        code = "import sys;sys.path.append(" + repr(root) + ")\n" + r'''
import os,time
from rwsp.rocm_prepare_early import _Early
for variant in ('full', 'closed', 'absent'):
    saved = os.dup(2)
    readfd, writefd = os.pipe()
    os.dup2(writefd, 2)
    os.close(writefd)
    os.set_blocking(2, False)
    if variant == 'full':
        while True:
            try:
                os.write(2, b'x'*1024)
            except BlockingIOError:
                break
    elif variant == 'closed':
        os.close(readfd)
    else:
        os.close(2)
    _Early().emit(time.monotonic()+1.0)
    if variant == 'full':
        os.set_blocking(readfd, False)
        while True:
            try:
                chunk = os.read(readfd, 4096)
                assert set(chunk) <= {120}
            except BlockingIOError:
                break
    if variant != 'closed':
        os.close(readfd)
    os.dup2(saved, 2)
    os.close(saved)
'''
        result = subprocess.run([_CPU, '-I', '-B', '-S', '-c', code], capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))

    def test_serialization_failure_and_hostile_error_formatter_remain_private(self):
        class Hostile(Exception):
            def __str__(self):
                raise AssertionError('must never format private exception')
        cursor = early._Early()
        cursor.capture(Hostile())
        self.assertEqual(cursor.failure, ('unknown', 'RuntimeError'))
        with patch.object(early.json, 'dumps', side_effect=MemoryError), patch.object(early.os, 'write') as write:
            cursor.emit(time.monotonic()+1.0)
            write.assert_not_called()


class FixedTests(unittest.TestCase):
    def test_literal_binding_old_identities_preserved_and_clone_rejected(self):
        fixed = binding._EARLY_V4
        self.assertEqual(fixed.fixed_protocol(), literal.fixed_protocol())
        self.assertEqual(str(fixed.ROOT), '/home/openclaw/repos/rwsp-phase4-rocm-context-early-v4')
        self.assertEqual(fixed.ATTEMPT, '20261112-local-rocm-context-early-v4')
        self.assertEqual(fixed.UNIT, 'rwsp-phase4-rocm-context-early-preparation-v4.service')
        self.assertEqual(str(fixed.PROTOCOL.relative_to(fixed.ROOT)), 'experiments/20261112-rocm-context-early-preparation-v4/protocol.toml')
        self.assertEqual(fixed.RAW_REVIEWS['supervisor'], '/home/openclaw/repos/rwsp-phase4-rocm-early-preparation-code/runs/reviews/rocm-early-v4-supervisor-code-v2.jsonl')
        for run in (controller._run,):
            with patch.object(controller, '_bootstrap') as bootstrap, self.assertRaises(PermissionError):
                run(replace(fixed))
            bootstrap.assert_not_called()
        old = binding._DIAGNOSTIC_V3
        for name in ('UID', 'GID', 'GROUPS', 'MAIN_SECONDS', 'CLEANUP_SECONDS', 'LOG_CAP', 'META_CAP', 'MANIFEST_CAP', 'INTERPRETER'):
            self.assertEqual(getattr(fixed, name), getattr(old, name))
        self.assertEqual(fixed.PROPERTIES, {**old.PROPERTIES, 'Description': fixed.DESCRIPTION, 'WorkingDirectory': str(fixed.ROOT)})
        self.assertIn('rocm_context_prepare_early_v4 import run', fixed.CONTROLLER_PAYLOAD)
        self.assertIn('rocm_context_child_early_v4 import main', fixed.PAYLOAD)
        self.assertEqual(fixed.CONTROLLER[:4], (str(fixed.INTERPRETER), '-I', '-B', '-S'))

    def test_shared_handoff_never_attempts_stub_fallback_after_runner_failure(self):
        for error in (KeyboardInterrupt(), MemoryError(), ValueError()):
            attempts = []
            def runner(*args):
                attempts.append('one shared emission attempt')
                raise error
            with self.subTest(error=type(error).__name__), patch.object(
                    entry, '__file__', str(binding._EARLY_V4.ROOT / 'rwsp/rocm_context_prepare_early_v4.py')), patch.object(
                    controller, '_run', side_effect=runner), patch.object(early, '_fallback') as fallback:
                with self.assertRaises(SystemExit) as caught:
                    entry.run()
                self.assertEqual(caught.exception.code, 1)
                self.assertEqual(attempts, ['one shared emission attempt'])
                fallback.assert_not_called()

    def test_wrong_entry_location_quiet_unknown_and_no_double_report(self):
        with patch.object(entry, '__file__', '/synthetic-only/wrong-entry.py'), patch.object(early, '_fallback') as fallback, patch.object(controller, '_run') as run:
            with self.assertRaises(SystemExit) as caught:
                entry.run()
            self.assertEqual(caught.exception.code, 1)
            run.assert_not_called()
            fallback.assert_called_once()
        with patch.object(entry, '__file__', str(binding._EARLY_V4.ROOT / 'rwsp/rocm_context_prepare_early_v4.py')), patch.object(controller, '_run', side_effect=early._Reported()), patch.object(early, '_fallback') as fallback:
            with self.assertRaises(SystemExit) as caught:
                entry.run()
            self.assertEqual(caught.exception.code, 1)
            fallback.assert_not_called()
        with patch.object(child, '__file__', '/synthetic-only/wrong-child.py'), self.assertRaises(SystemExit) as caught:
            child.main()
        self.assertEqual(caught.exception.code, 1)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.events = []
        self.stack.enter_context(patch.object(controller.sys, '_rwsp_prepare_started', time.monotonic(), create=True))
        self.failure = None
        self.close_error = False
        self.fixed = SimpleNamespace(MAIN_SECONDS=600, CLEANUP_SECONDS=10, META_CAP=1024**2,
            EVIDENCE=Path('/synthetic-only/evidence'), OUTPUT=Path('/synthetic-only/output'), LAUNCH=('synthetic-only',))
        self.stack.enter_context(patch.object(binding, '_EARLY_V4', self.fixed))
        self.stack.enter_context(patch.object(binding, '_ALLOWED', (self.fixed,)))
        case = self
        class Client:
            def __init__(self):
                self.libc, self.previous = object(), 0
                self.ambiguous, self.records = False, []
                if case.failure == 'clients_init':
                    raise PermissionError('private-sentinel')
            def close(self):
                case.events.append('close')
                if case.close_error:
                    raise OSError('private-close')
            def run(self, *args, **kwargs):
                return 0, b'', b''
        self.stack.enter_context(patch.object(controller, 'Clients', Client))
        self.service = Mock()
        self.service.cleanup.return_value = {'confirmed': True}
        self.stack.enter_context(patch.object(controller, 'Service', return_value=self.service))
        self.stack.enter_context(patch.object(controller, '_bootstrap'))
        self.stack.enter_context(patch.object(p, 'admission', return_value={'execution_head': 'a'*40}))
        for name in ('_clean', '_disk', '_interpreter', '_latch'):
            self.stack.enter_context(patch.object(controller, name))
        self.emit = self.stack.enter_context(patch.object(early._Early, 'emit', autospec=True,
            side_effect=lambda state, deadline: self.events.append(('emit', state.failure))))

    def test_every_pre_latch_failure_with_partial_clients_is_reported_after_close(self):
        seams = [('bootstrap', controller._bootstrap), ('source_admission', p.admission),
            ('clients_init', None), ('service_init', controller.Service), ('source_clean', controller._clean),
            ('disk_floor', controller._disk), ('interpreter', controller._interpreter),
            ('service_absence', self.service.absent), ('latch', controller._latch)]
        for stage, seam in seams:
            with self.subTest(stage=stage):
                self.events.clear()
                self.failure = stage
                if seam is not None:
                    seam.side_effect = ValueError('private-sentinel')
                with self.assertRaises(early._Reported) as caught:
                    controller._run(self.fixed)
                self.assertNotIn('private-sentinel', str(caught.exception))
                expected = 'PermissionError' if stage == 'clients_init' else 'ValueError'
                self.assertEqual(self.events[-1], ('emit', (stage, expected)))
                self.assertEqual(len([x for x in self.events if isinstance(x, tuple)]), 1)
                self.service.cleanup.assert_not_called()
                if stage not in ('bootstrap', 'source_admission'):
                    self.assertEqual(self.events[0], 'close')
                if seam is not None:
                    seam.side_effect = None

    def test_first_failure_survives_close_and_no_latch_or_api_launch(self):
        controller._disk.side_effect = FileNotFoundError('private-sentinel')
        self.close_error = True
        with self.assertRaises(early._Reported):
            controller._run(self.fixed)
        self.assertEqual(self.events, ['close', ('emit', ('disk_floor', 'FileNotFoundError'))])
        controller._latch.assert_not_called()
        self.service.cleanup.assert_not_called()

    def post_latch(self):
        logs, server = Mock(), Mock()
        self.stack.enter_context(patch.object(controller.ipc, 'Logs', return_value=logs))
        self.stack.enter_context(patch.object(controller.ipc, 'setup_socket', return_value=server))
        self.stack.enter_context(patch.object(controller.ipc, 'process_identity', return_value={}))
        self.stack.enter_context(patch.object(p, 'exclusive'))
        write = self.stack.enter_context(patch.object(p, 'write'))
        self.stack.enter_context(patch.object(p, 'private', return_value=[]))
        self.stack.enter_context(patch.object(controller, '_accept', return_value={}))
        self.stack.enter_context(patch.object(controller, '_monitor', return_value=({'Result':'success', 'ExecMainCode':'1', 'ExecMainStatus':'0'}, [])))
        self.stack.enter_context(patch.object(controller, 'counters', return_value={}))
        self.stack.enter_context(patch.object(controller, '_api_receipts', return_value={}))
        self.stack.enter_context(patch.object(controller, '_evidence_size', return_value=0))
        return logs, server, write

    def test_post_latch_failure_cleanup_and_final_receipt_do_not_lose_first_failure(self):
        logs, server, write = self.post_latch()
        controller._monitor.side_effect = KeyboardInterrupt('private-sentinel')
        self.service.cleanup.side_effect = OSError('private-cleanup')
        with self.assertRaises(early._Reported):
            controller._run(self.fixed)
        self.service.cleanup.assert_called_once()
        logs.close.assert_called_once()
        server.close.assert_called_once()
        self.assertEqual(self.events, ['close', ('emit', ('monitor', 'KeyboardInterrupt'))])

    def test_final_receipt_failure_and_close_only_failure_and_success(self):
        logs, server, write = self.post_latch()
        write.side_effect = lambda c, name, *args: (_ for _ in ()).throw(OSError('private-sentinel')) if name == 'controller-final.json' else None
        with self.assertRaises(early._Reported):
            controller._run(self.fixed)
        self.assertEqual(self.events[-1], ('emit', ('final_receipt', 'OSError')))
        self.events.clear()
        write.side_effect = None
        self.close_error = True
        with self.assertRaises(early._Reported):
            controller._run(self.fixed)
        self.assertEqual(self.events[-1], ('emit', ('client_close', 'OSError')))
        self.close_error = False
        self.events.clear()
        self.assertEqual(controller._run(self.fixed)['status'], 'success')
        self.assertEqual(self.events, ['close'])


class ParentTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        base = Path(__file__).resolve().parents[1] / 'runs'
        base.mkdir(exist_ok=True)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=base)))
        self.fixed = SimpleNamespace(ROOT=self.root, UID=os.geteuid(), GID=os.getegid())
        self.stack.enter_context(patch.object(parents, '_EARLY_V4', self.fixed))
        self.deadline = time.monotonic() + 5.0

    def test_explicit_setup_and_exact_prelaunch_reviews(self):
        parents.setup()
        parents.admit(self.deadline)
        for name in ('runs', 'artifacts'):
            self.assertEqual((self.root / name).stat().st_mode & 0o777, 0o700)
        reviews = self.root / 'runs/reviews'
        reviews.mkdir(mode=0o700)
        for name in parents._REVIEW_NAMES:
            path = reviews / name
            path.write_bytes(b'synthetic')
            path.chmod(0o600)
        parents.admit(self.deadline)
        with self.assertRaises(ValueError):
            parents.setup()  # Pre-freeze setup never resets a populated role.
        (reviews / 'unexpected').write_bytes(b'synthetic')
        with self.assertRaises(ValueError):
            parents.admit(self.deadline)

    def test_missing_links_wrong_modes_owner_content_and_hardlinks_refused(self):
        with self.assertRaises(FileNotFoundError):
            parents.admit(self.deadline)
        parents.setup()
        artifacts = self.root / 'artifacts'
        artifacts.chmod(0o755)
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)
        artifacts.chmod(0o700)
        artifacts.rmdir()
        artifacts.symlink_to(self.root / 'runs', target_is_directory=True)
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)
        artifacts.unlink()
        artifacts.mkdir(mode=0o700)
        (artifacts / 'consumed-synthetic').mkdir()
        with self.assertRaises(ValueError):
            parents.admit(self.deadline)
        with self.assertRaises(PermissionError):
            parents._private(SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_uid=os.geteuid()+1))
        (artifacts / 'consumed-synthetic').rmdir()
        reviews = self.root / 'runs/reviews'
        reviews.mkdir(mode=0o700)
        first = reviews / 'diagnostic-v4-root-release.json'
        first.write_bytes(b'synthetic')
        first.chmod(0o600)
        os.link(first, reviews / 'diagnostic-v4-external-admission.json')
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)

    def test_real_latch_is_exclusive_and_revalidates_private_parents(self):
        parents.setup()
        self.fixed.META_CAP = 1024**2
        self.fixed.EVIDENCE = self.root / 'runs/evidence'
        self.fixed.OUTPUT = self.root / 'artifacts/output'
        with patch.object(binding, '_EARLY_V4', self.fixed):
            controller._latch(self.fixed, {}, self.deadline)
            self.assertTrue((self.fixed.EVIDENCE / 'consumed').is_file())
            self.assertEqual((self.fixed.EVIDENCE / 'consumed').stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                controller._latch(self.fixed, {}, self.deadline)


class IsolatedBootstrapTests(unittest.TestCase):
    def fixture(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        base = Path(__file__).resolve().parents[1]
        (base / 'runs').mkdir(exist_ok=True)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=base / 'runs')))
        shutil.copytree(base / 'rwsp', root / 'rwsp', ignore=shutil.ignore_patterns('__pycache__'))
        return root

    def invoke(self, root, variant):
        # Run the production entry/bootstrap in a disposable source checkout, with
        # only private dependency seams replaced. No fixed/live ROOT is accessed.
        code = "import sys,time;sys._rwsp_prepare_started=time.monotonic();sys.pycache_prefix=" + repr(str(root / 'runs/evidence/bytecode-disabled')) + ";sys.path.append(" + repr(str(root)) + ")\n" + r'''
from pathlib import Path
from types import SimpleNamespace
from rwsp import rocm_prepare_binding as b
from rwsp import rocm_prepare_early_parents as parents
from rwsp import rocm_context_prepare as c
from rwsp import rocm_context_prepare_early_v4 as entry
root = Path(ROOT_LITERAL)
values = dict(b._EARLY_V4._values)
values.update(ROOT=root, EVIDENCE=root/'runs/evidence', OUTPUT=root/'artifacts/output')
fixed = b._Binding(tuple(values.items()))
b._EARLY_V4 = fixed
b._ALLOWED = (fixed,)
parents._EARLY_V4 = fixed
if VARIANT == 'argv':
    sys.argv.append('unexpected')
if VARIANT == 'prefix':
    sys.pycache_prefix = None
if VARIANT == 'clock':
    sys._rwsp_prepare_started = None
if VARIANT == 'clock_absent':
    del sys._rwsp_prepare_started
if VARIANT == 'clock_nan':
    sys._rwsp_prepare_started = float('nan')
if VARIANT == 'clock_inf':
    sys._rwsp_prepare_started = float('inf')
if VARIANT == 'clock_negative_inf':
    sys._rwsp_prepare_started = float('-inf')
if VARIANT == 'clock_future':
    sys._rwsp_prepare_started = time.monotonic() + 60.0
if VARIANT == 'clock_expired':
    sys._rwsp_prepare_started = time.monotonic() - 611.0
if VARIANT == 'location':
    c.__file__ = str(root/'rwsp/wrong.py')
class Client:
    def __init__(self):
        self.libc, self.previous = object(), 0
    def close(self):
        pass
class Service:
    def __init__(self, *args):
        pass
    def absent(self, *args):
        raise AssertionError('service boundary must never be reached')
c.Clients = Client
c.Service = Service
c.p.admission = lambda *args: {}
c._clean = lambda *args: None
c.os.fstatvfs = lambda fd: SimpleNamespace(f_bavail=101*1024**3, f_frsize=1)
def stop(*args):
    raise ValueError('synthetic-private-stop-after-real-role-admission')
c._interpreter = stop
entry.run()
'''
        code = code.replace('ROOT_LITERAL', repr(str(root))).replace('VARIANT', repr(variant))
        flags = ['-I', '-B', '-S'] if variant != 'flags' else ['-B', '-S']
        return subprocess.run([_CPU, *flags, '-c', code], cwd=root, capture_output=True, timeout=5)

    def test_real_isolated_bootstrap_missing_parents_then_valid_reaches_next_stage(self):
        root = self.fixture()
        for variant in ('missing_both', 'missing_artifacts', 'valid'):
            if variant == 'missing_artifacts':
                (root / 'runs').mkdir(mode=0o700)
            if variant == 'valid':
                (root / 'artifacts').mkdir(mode=0o700)
            result = self.invoke(root, variant)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b'')
            diagnostic = early.decode(result.stdout, result.stderr, result.returncode)
            expected = ('interpreter', 'ValueError') if variant == 'valid' else ('disk_floor', 'FileNotFoundError')
            self.assertEqual((diagnostic['stage'], diagnostic['category']), expected)
            self.assertNotIn(b'synthetic-private', result.stderr)
            self.assertFalse((root / 'runs/evidence').exists())
            self.assertFalse((root / 'artifacts/output').exists())
        (root / 'runs').rmdir()
        result = self.invoke(root, 'missing_runs')
        self.assertEqual(early.decode(result.stdout, result.stderr, result.returncode)['stage'], 'disk_floor')

    def test_real_bootstrap_rejects_argv_prefix_clock_without_latching(self):
        root = self.fixture()
        for variant in ('argv', 'prefix', 'clock', 'location', 'flags'):
            result = self.invoke(root, variant)
            self.assertEqual(result.returncode, 1)
            value = early.decode(result.stdout, result.stderr, result.returncode)
            expected = (None, None) if variant == 'clock' else ('bootstrap', 'PermissionError')
            self.assertEqual((value['stage'], value['category']), expected)
            self.assertFalse((root / 'runs').exists())

    def test_invalid_original_clock_never_mints_deadline_or_writes_through_entry(self):
        root = self.fixture()
        invalid = ('clock', 'clock_absent', 'clock_nan', 'clock_inf',
                   'clock_negative_inf', 'clock_future', 'clock_expired')
        for variant in invalid:
            with self.subTest(variant=variant):
                result = self.invoke(root, variant)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''))
                self.assertEqual(early.decode(result.stdout, result.stderr, 1)['state'], 'unknown')
                self.assertFalse((root / 'runs').exists())
                self.assertFalse((root / 'artifacts').exists())
        # Repeat with failure before shared _run import: the fixed stub fallback
        # must also refuse to invent any diagnostic allowance.
        (root / 'rwsp/rocm_context_prepare.py').write_text("raise ValueError('synthetic-private-import')\n")
        for variant in invalid:
            code = "import sys,time;sys.path.append(" + repr(str(root)) + ");"
            setup = {
                'clock': 'sys._rwsp_prepare_started=None',
                'clock_absent': 'pass',
                'clock_nan': "sys._rwsp_prepare_started=float('nan')",
                'clock_inf': "sys._rwsp_prepare_started=float('inf')",
                'clock_negative_inf': "sys._rwsp_prepare_started=float('-inf')",
                'clock_future': 'sys._rwsp_prepare_started=time.monotonic()+60.0',
                'clock_expired': 'sys._rwsp_prepare_started=time.monotonic()-611.0'}[variant]
            code += setup + ";from rwsp import rocm_prepare_binding as b;from pathlib import Path;v=dict(b._EARLY_V4._values);v['ROOT']=Path(" + repr(str(root)) + ");b._EARLY_V4=b._Binding(tuple(v.items()));from rwsp.rocm_context_prepare_early_v4 import run;run()"
            result = subprocess.run([_CPU, '-I', '-B', '-S', '-c', code],
                                    cwd=root, capture_output=True, timeout=5)
            with self.subTest(fallback=variant):
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b'', b''))
                self.assertFalse((root / 'runs').exists())
                self.assertFalse((root / 'artifacts').exists())

    def test_pre_shared_import_failure_has_only_unknown_and_quiet_exit(self):
        root = self.fixture()
        (root / 'rwsp/rocm_context_prepare.py').write_text("raise ValueError('synthetic-private-import')\n")
        code = "import sys,time;sys._rwsp_prepare_started=time.monotonic();sys.path.append(" + repr(str(root)) + ");from rwsp import rocm_prepare_binding as b;from pathlib import Path;v=dict(b._EARLY_V4._values);v['ROOT']=Path(" + repr(str(root)) + ");b._EARLY_V4=b._Binding(tuple(v.items()));from rwsp.rocm_context_prepare_early_v4 import run;run()"
        result = subprocess.run([_CPU, '-I', '-B', '-S', '-c', code], capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertNotIn(b'synthetic-private', result.stderr)
        self.assertEqual(early.decode(b'', result.stderr, 1)['parse_status'], 'valid_unknown')


from tests import test_rocm_prepare_diagnostic_v3 as v3


class DiskAdmissionTests(v3.DiskAdmissionTests):
    def setUp(self):
        selected = ExitStack()
        self.addCleanup(selected.close)
        selected.enter_context(patch.object(v3, 'c', literal))
        super().setUp()
