"""Source-only v5 binding, quiet entry and synthetic role-parent checks."""
from contextlib import ExitStack
from dataclasses import FrozenInstanceError
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_closure_v5_contract as literal
from rwsp import rocm_prepare_closure_parents as parents
from rwsp import rocm_context_prepare_closure_v5 as entry
from rwsp import rocm_context_child_closure_v5 as child
from rwsp import rocm_prepare_early as early

_CPU = '/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/bin/python'


class FixedBindingTests(unittest.TestCase):
    def test_fixed_identity_and_deep_immutability(self):
        c = binding._CLOSURE_V5
        binding._require(c)
        self.assertEqual(c.fixed_protocol(), literal.fixed_protocol())
        self.assertEqual(str(c.ROOT), '/home/openclaw/repos/rwsp-phase4-rocm-context-closure-v5')
        self.assertEqual(c.ATTEMPT, '20261112-local-rocm-context-closure-v5')
        with self.assertRaises(PermissionError):
            binding._require(binding._Binding(c._values))
        with self.assertRaises(FrozenInstanceError):
            c._values = ()
        with self.assertRaises(TypeError):
            c.PROPERTIES['TasksMax'] = '2'
        table = c.fixed_protocol()
        table['groups'].append(123456)
        self.assertNotIn(123456, c.GROUPS)
        self.assertEqual(binding._ALLOWED[:3],
                         (binding._SUCCESSOR, binding._DIAGNOSTIC_V3, binding._EARLY_V4))

    def test_limits_bootstraps_and_review_roles(self):
        c, old = binding._CLOSURE_V5, binding._EARLY_V4
        self.assertEqual((c.MAIN_SECONDS, c.CLEANUP_SECONDS), (600, 10))
        self.assertEqual((c.LOG_CAP, c.META_CAP, c.MANIFEST_CAP),
                         (old.LOG_CAP, old.META_CAP, old.MANIFEST_CAP))
        for name, value in old.PROPERTIES.items():
            if name not in ('Description', 'WorkingDirectory'):
                self.assertEqual(c.PROPERTIES[name], value)
        self.assertEqual(c.CONTROLLER[:4], (str(c.INTERPRETER), '-I', '-B', '-S'))
        self.assertEqual(c.CHILD[6:9], ('-I', '-B', '-S'))
        self.assertIn('rocm_context_child_closure_v5 import main; main()', c.PAYLOAD)
        self.assertIn('rocm_context_prepare_closure_v5 import run; run()', c.CONTROLLER_PAYLOAD)
        self.assertEqual(c.PAYLOAD.count('time.monotonic()'), 1)
        self.assertEqual(c.CONTROLLER_PAYLOAD.count('time.monotonic()'), 1)
        self.assertEqual(set(c.RAW_REVIEWS), set(old.RAW_REVIEWS) | {'closure_design'})
        for name in ('packager', 'diagnostic', 'design'):
            self.assertEqual(c.RAW_REVIEWS[name], old.RAW_REVIEWS[name])
        self.assertEqual(c.REVIEW.name, 'rocm-closure-v5-code-review.json')
        self.assertEqual(c.ACCEPTED.name, 'rocm-closure-v5-accepted-source-manifest.json')

    def test_entries_have_one_shared_handoff_and_no_second_fallback(self):
        from rwsp import rocm_context_prepare as controller
        from rwsp import rocm_context_prepare_child as shared_child
        for module, name, method, runner in (
                (entry, 'rocm_context_prepare_closure_v5.py', entry.run, '_run'),
                (child, 'rocm_context_child_closure_v5.py', child.main, '_main')):
            shared = controller if runner == '_run' else shared_child
            with self.subTest(entry=name), patch.object(module, '__file__', str(literal.ROOT/'rwsp'/name)), \
                    patch.object(shared, runner, side_effect=MemoryError('synthetic-private')) as call, \
                    patch.object(early, '_fallback') as fallback:
                with self.assertRaises(SystemExit) as error:
                    method()
                self.assertEqual(error.exception.code, 1)
                call.assert_called_once_with(binding._CLOSURE_V5)
                fallback.assert_not_called()
        with patch.object(entry, '__file__', '/synthetic/wrong.py'), patch.object(early, '_fallback') as fallback:
            with self.assertRaises(SystemExit):
                entry.run()
            fallback.assert_called_once_with()
        with patch.object(child, '__file__', '/synthetic/wrong.py'), patch.object(shared_child, '_main') as call:
            with self.assertRaises(SystemExit):
                child.main()
            call.assert_not_called()


class RoleParentTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        base = Path(__file__).resolve().parents[1] / 'runs'
        base.mkdir(exist_ok=True)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(dir=base)))
        self.fixed = SimpleNamespace(ROOT=self.root, UID=os.geteuid(), GID=os.getegid())
        self.stack.enter_context(patch.object(parents, '_CLOSURE_V5', self.fixed))
        self.deadline = time.monotonic() + 5.0

    def test_setup_admit_and_only_fixed_v5_review_names(self):
        with self.assertRaises(FileNotFoundError):
            parents.admit(self.deadline)
        parents.setup()
        parents.admit(self.deadline)
        reviews = self.root/'runs/reviews'
        reviews.mkdir(mode=0o700)
        self.assertEqual(parents._REVIEW_NAMES, frozenset((
            'rocm-closure-v5-protocol-accepted.jsonl', 'rocm-closure-v5-protocol-accepted.stderr',
            'rocm-closure-v5-protocol-accepted-summary.json', 'diagnostic-v5-root-release.json',
            'diagnostic-v5-external-admission.json')))
        for name in parents._REVIEW_NAMES:
            path = reviews/name
            path.write_bytes(b'synthetic')
            path.chmod(0o600)
        parents.admit(self.deadline)
        with self.assertRaises(ValueError):
            parents.setup()
        (reviews/'diagnostic-v4-root-release.json').write_bytes(b'synthetic')
        with self.assertRaises(ValueError):
            parents.admit(self.deadline)

    def test_original_role_identity_checks_reject_modes_links_owners_and_contents(self):
        parents.setup()
        artifacts = self.root/'artifacts'
        artifacts.chmod(0o755)
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)

        artifacts.chmod(0o700)
        artifacts.rmdir()
        artifacts.symlink_to(self.root/'runs', target_is_directory=True)
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)
        artifacts.unlink()
        artifacts.mkdir(mode=0o700)
        (artifacts/'unexpected').write_bytes(b'')
        with self.assertRaises(ValueError):
            parents.admit(self.deadline)
        with self.assertRaises(PermissionError):
            parents._private(SimpleNamespace(st_mode=stat.S_IFDIR|0o700, st_uid=os.geteuid()+1))
        (artifacts/'unexpected').unlink()
        reviews = self.root/'runs/reviews'
        reviews.mkdir(mode=0o700)
        first = reviews/'diagnostic-v5-root-release.json'
        first.write_bytes(b'synthetic')
        first.chmod(0o600)
        os.link(first, reviews/'diagnostic-v5-external-admission.json')
        with self.assertRaises(PermissionError):
            parents.admit(self.deadline)

    def test_shared_disk_selects_v5_admission_and_real_latch_stays_exclusive(self):
        from rwsp import rocm_context_prepare as controller
        from rwsp import rocm_prepare_early_parents as old_parents
        self.fixed.MAIN_SECONDS = 600
        self.fixed.META_CAP = 1024**2
        self.fixed.EVIDENCE = self.root/'runs/evidence'
        self.fixed.OUTPUT = self.root/'artifacts/output'
        parents.setup()
        started = time.monotonic()
        with patch.object(binding, '_CLOSURE_V5', self.fixed), \
                patch.object(old_parents, '_EARLY_V4', self.fixed), \
                patch.object(controller.sys, '_rwsp_prepare_started', started, create=True), \
                patch.object(parents, 'admit', wraps=parents.admit) as admit, \
                patch.object(old_parents, 'admit', side_effect=AssertionError('v4 route')), \
                patch.object(controller.os, 'fstatvfs', return_value=SimpleNamespace(f_bavail=101*1024**3, f_frsize=1)):
            controller._disk(self.fixed)
            admit.assert_called_once_with(started+600)
            # Exercise the original shared private-parent check before any latch.
            (self.root/'artifacts').chmod(0o755)
            with self.assertRaises(PermissionError):
                controller._latch(self.fixed, {}, self.deadline)
            self.assertFalse(self.fixed.EVIDENCE.exists())
            (self.root/'artifacts').chmod(0o700)
            controller._latch(self.fixed, {}, self.deadline)
            consumed = self.fixed.EVIDENCE/'consumed'
            self.assertEqual(consumed.read_bytes(), b'one attempt; no retry\n')
            self.assertEqual(stat.S_IMODE(consumed.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                controller._latch(self.fixed, {}, self.deadline)


class IsolatedEntryTests(unittest.TestCase):
    def test_pre_handoff_fallback_uses_only_original_clock_allowance(self):
        source = Path(__file__).resolve().parents[1]
        clocks = {'valid': 'time.monotonic()', 'absent': None, 'none': 'None',
                  'nan': "float('nan')", 'infinite': "float('inf')",
                  'future': 'time.monotonic()+60.0', 'expired': 'time.monotonic()-611.0'}
        for variant, clock in clocks.items():
            code = 'import sys,time;sys.path.append(' + repr(str(source)) + ')\n'
            if clock is not None:
                code += 'sys._rwsp_prepare_started=' + clock + '\n'
            code += '''from pathlib import Path
from types import SimpleNamespace
from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_context_prepare_closure_v5 as entry
from rwsp import rocm_context_prepare as shared
binding._CLOSURE_V5=SimpleNamespace(ROOT=Path('/synthetic/source-only'))
entry.__file__='/synthetic/source-only/rwsp/rocm_context_prepare_closure_v5.py'
del shared._run
entry.run()
'''
            result = subprocess.run([_CPU, '-I', '-B', '-S', '-c', code],
                                    capture_output=True, timeout=5)
            with self.subTest(clock=variant):
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                if variant == 'valid':
                    self.assertEqual(early.decode(b'', result.stderr, 1)['parse_status'], 'valid_unknown')
                    self.assertEqual(result.stderr.count(b'\n'), 1)
                else:
                    self.assertEqual(result.stderr, b'')

    def test_exact_isolation_flags_quiet_failure_and_positive_shared_runner_control(self):
        source = Path(__file__).resolve().parents[1]
        for role in ('controller', 'child'):
            for variant in ('valid', 'wrong_location'):
                code = '''import sys,time
sys._rwsp_prepare_started=time.monotonic()
sys.path.append(SOURCE)
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from rwsp import rocm_prepare_binding as binding
from rwsp import rocm_prepare_early as early
if ROLE == 'controller':
 from rwsp import rocm_context_prepare_closure_v5 as entry
 from rwsp import rocm_context_prepare as shared
 method, runner, name = entry.run, '_run', 'rocm_context_prepare_closure_v5.py'
else:
 from rwsp import rocm_context_child_closure_v5 as entry
 from rwsp import rocm_context_prepare_child as shared
 method, runner, name = entry.main, '_main', 'rocm_context_child_closure_v5.py'
fixed=SimpleNamespace(ROOT=Path('/synthetic/source-only'))
binding._CLOSURE_V5=fixed
entry.__file__=str(fixed.ROOT/'rwsp'/name) if VARIANT == 'valid' else '/synthetic/wrong.py'
def stop(c):
 assert c is fixed
 assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
 raise ValueError('synthetic-private-runner-reached')
with patch.object(shared, runner, side_effect=stop) as call, patch.object(early, '_fallback') as fallback:
 try: method()
 except SystemExit as error:
  assert error.code == 1
 else: raise AssertionError('quiet failure missing')
 assert call.call_count == (1 if VARIANT == 'valid' else 0)
 assert fallback.call_count == (1 if ROLE == 'controller' and VARIANT != 'valid' else 0)
'''
                code = code.replace('SOURCE', repr(str(source))).replace('ROLE', repr(role)).replace('VARIANT', repr(variant))
                result = subprocess.run([_CPU, '-I', '-B', '-S', '-c', code],
                                        capture_output=True, timeout=5)
                with self.subTest(role=role, variant=variant):
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))


from tests import test_rocm_prepare_early as v4_fixture


class SharedV5ControllerTests(v4_fixture.ControllerTests):
    """Reuse the pre/post-latch seams with the v5 identity alone enabled."""

    def setUp(self):
        old = binding._EARLY_V4
        super().setUp()
        self.stack.enter_context(patch.object(binding, '_EARLY_V4', old))
        self.stack.enter_context(patch.object(binding, '_CLOSURE_V5', self.fixed))

    def test_missing_and_invalid_original_clock_refused_before_bootstrap(self):
        c = v4_fixture.controller
        clocks = (None, float('nan'), float('inf'), float('-inf'),
                  time.monotonic()+60.0, time.monotonic()-611.0, 1)
        for clock in clocks:
            with self.subTest(clock=clock), patch.object(c.sys, '_rwsp_prepare_started', clock):
                self.events.clear()
                with self.assertRaises(early._Reported):
                    c._run(self.fixed)
                c._bootstrap.assert_not_called()
                c._latch.assert_not_called()
                self.assertEqual(self.events, [('emit', ('bootstrap', 'PermissionError'))])
                self.service.cleanup.assert_not_called()
        with patch.object(c.sys, '_rwsp_prepare_started', None):
            del c.sys._rwsp_prepare_started
            self.events.clear()
            with self.assertRaises(early._Reported):
                c._run(self.fixed)
            c._bootstrap.assert_not_called()
            self.assertEqual(self.events, [('emit', ('bootstrap', 'PermissionError'))])

    def test_v2_decoder_selected_after_confirmed_cleanup_with_original_outer_deadline(self):
        c = v4_fixture.controller
        self.post_latch()
        started = c.sys._rwsp_prepare_started
        self.service.cleanup.side_effect = lambda deadline: (self.events.append('cleanup') or {'confirmed': True})
        answer = {'state': 'unknown', 'stage': None, 'category': None, 'reason': None}
        def decode(*args):
            self.assertEqual(self.events, ['cleanup'])
            self.assertTrue(args[1])
            self.assertEqual(args[3], started+610)
            self.events.append('decode_v2')
            return answer
        with patch.object(c.os.path, 'lexists', return_value=False), \
                patch.object(c, '_api_failure_diagnostic', side_effect=AssertionError('v1 route')), \
                patch.object(c, '_api_failure_diagnostic_v2', side_effect=decode) as v2:
            result = c._run(self.fixed)
        v2.assert_called_once()
        self.assertEqual(result['api_failure_diagnostic'], answer)
        self.assertEqual(self.events, ['cleanup', 'decode_v2', 'close'])
