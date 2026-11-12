"""Synthetic privacy, cursor lifetime and v5 wire boundary checks."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rwsp import rocm_closure_diagnostic as d
from rwsp import rocm_container_bundle as bundle
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_context_omission as omission
from tests import test_rocm_prepare_successor as successor
from tests import test_rocm_prepare as legacy
from tests import test_rocm_context as context_fixtures


class Hostile(ValueError):
    def __str__(self):
        raise AssertionError('exception text inspected')


class HostileString(str):
    def __hash__(self):
        raise AssertionError('subclass hash inspected')


class CursorTests(unittest.TestCase):
    def test_exceptional_scope_does_not_assign_exception_attributes(self):
        class Guarded(Exception):
            def __getattribute__(self, name):
                raise AssertionError('exception attribute inspected')

            def __setattr__(self, name, value):
                raise AssertionError('exception attribute assigned')

        error = Guarded()
        caught = None
        try:
            with d.scope():
                self.assertIs(d.tag(error, 'elf_header'), error)
                self.assertEqual(d.take(error, 'closure', 'ValueError'), 'elf_header')
                raise error
        except BaseException as escaped:
            caught = escaped
        self.assertIs(caught, error)
        self.assertFalse(d.active())

    def test_helper_failure_keeps_error_and_reason_unknown(self):
        error = ValueError()
        with patch.object(d, '_cursor') as cursor:
            cursor.get.side_effect = MemoryError()
            self.assertIs(d.tag(error, 'elf_header'), error)
            self.assertIsNone(d.take(error, 'closure', 'ValueError'))
            self.assertFalse(d.active())
        with d.scope(), patch.object(d, 'valid', side_effect=MemoryError()):
            d.tag(error, 'elf_header')
            self.assertIsNone(d.take(error, 'closure', 'ValueError'))
            self.assertEqual(d._cursor.get(), [None, None])

    def test_identity_specificity_consumption_and_private_text(self):
        error = Hostile('private')
        with d.scope():
            self.assertIs(d.tag(error, 'elf_header'), error)
            self.assertIs(d.tag(error, 'input_io'), error)
            self.assertEqual(d.take(error, 'closure', 'ValueError'), 'elf_header')
            self.assertIsNone(d.take(error, 'closure', 'ValueError'))
        self.assertFalse(d.active())

    def test_recovery_invalid_stage_category_and_code(self):
        for stage, category in [('copy', 'ValueError'), ('closure', 'OSError')]:
            with self.subTest(stage=stage, category=category), d.scope():
                error = d.tag(ValueError(), 'elf_header')
                self.assertIsNone(d.take(error, stage, category))
                self.assertIsNone(d.take(error, 'closure', 'ValueError'))
        with d.scope():
            error = d.tag(ValueError(), 'elf_header')
            self.assertIsNone(d.take(ValueError(), 'closure', 'ValueError'))
            d.tag(error, 'elf_header')
            d.tag(error, HostileString('elf_header'))
            self.assertIsNone(d.take(error, 'closure', 'ValueError'))

    def test_nested_scope_success_and_baseexception_clear(self):
        with d.scope():
            error = d.tag(ValueError(), 'elf_header')
            with d.scope():
                self.assertIsNone(d.take(error, 'closure', 'ValueError'))
            self.assertEqual(d.take(error, 'closure', 'ValueError'), 'elf_header')
        with self.assertRaises(KeyboardInterrupt):
            with d.scope():
                d.tag(ValueError(), 'elf_header')
                raise KeyboardInterrupt()
        self.assertFalse(d.active())
        with d.scope():
            self.assertEqual(d._cursor.get(), [None, None])

    def test_omission_classification_clears_unrelated_pending(self):
        for error, reason in [(omission.OmittedInputError(), 'omitted_input'),
                              (omission.OmissionContractError(), 'omission_contract')]:
            with self.subTest(reason=reason), d.scope():
                d.tag(ValueError(), 'elf_header')
                result = bundle._failure_diagnostic_v2('closure', error)
                self.assertEqual(result['reason'], reason)
                self.assertEqual(d._cursor.get(), [None, None])
                self.assertIsNone(bundle._failure_diagnostic_v2('copy', error)['reason'])

    def test_v1_remains_coarse(self):
        with d.scope():
            error = d.tag(ValueError(), 'elf_header')
            self.assertEqual(bundle._failure_diagnostic('closure', error),
                             {'version': 1, 'stage': 'closure', 'category': 'ValueError'})


class WireTests(unittest.TestCase):
    def receipt(self, reason='elf_header'):
        return {'status': 'incomplete', 'error_type': 'ValueError',
                'reason': 'runtime preparation failed', 'diagnostic':
                {'version': 2, 'stage': 'closure', 'category': 'ValueError', 'reason': reason}}

    def test_closed_schema_and_pairs(self):
        self.assertEqual(controller._validated_diagnostic_v2(self.receipt())['reason'], 'elf_header')
        self.assertIsNone(controller._validated_diagnostic_v2(self.receipt(None))['reason'])
        mutations = [('version', True), ('version', 1), ('reason', 'input_io'),
                     ('reason', 'private/path'), ('reason', []), ('reason', HostileString('elf_header')),
                     ('stage', 'copy'), ('stage', HostileString('closure')),
                     ('category', HostileString('ValueError'))]
        for key, value in mutations:
            item = self.receipt()
            item['diagnostic'][key] = value
            with self.subTest(key=key, value=type(value).__name__):
                self.assertIsNone(controller._validated_diagnostic_v2(item))
        item = self.receipt()
        item['diagnostic']['extra'] = 'private'
        self.assertIsNone(controller._validated_diagnostic_v2(item))

    def read(self, cleanup=True, states=None, identities=(1, 1), payload=None):
        if states is None:
            states = {'consumed': True, 'started.json': True, 'complete.json': False, 'incomplete.json': True}
        c = SimpleNamespace(OUTPUT=Path('/synthetic'))
        with patch.object(controller.time, 'monotonic', return_value=10), \
             patch.object(controller.p, 'check') as check, \
             patch.object(controller.p, 'private', side_effect=identities), \
             patch.object(controller.p, 'read', return_value=payload or json.dumps(self.receipt()).encode()) as read:
            result = controller._api_failure_diagnostic_v2(c, cleanup, states, 10.6)
            return result, read.call_args_list, check.call_args_list

    def test_single_read_cap_clipped_deadline(self):
        result, reads, checks = self.read()
        self.assertEqual(result['state'], 'available')
        self.assertEqual(len(reads), 1)
        self.assertEqual(reads[0].args, (Path('/synthetic/incomplete.json'), 8192, 10.1))
        self.assertEqual([call.args for call in checks], [(10.1,), (10.1,)])

    def test_cleanup_state_identity_and_malformed_fail_closed(self):
        for kwargs in ({'cleanup': False}, {'states': {}}, {'identities': (1, 2)},
                       {'payload': b'{"diagnostic":NaN}'}, {'payload': b'[]'}):
            result, reads, _ = self.read(**kwargs)
            self.assertEqual(result, {'state': 'unknown', 'stage': None, 'category': None, 'reason': None})
            self.assertLessEqual(len(reads), 1)
        self.assertEqual(self.read(cleanup=False)[1], [])
        self.assertEqual(self.read(states={})[1], [])


class ApiFailureTests(context_fixtures.ContextCase):
    def setUp(self):
        super().setUp()
        self.stack = context_fixtures.BundleTests.fixture(self)

    def test_real_api_catch_consumes_before_cleanup_and_preserves_first_receipt(self):
        import resource
        from rwsp import rocm_context_elf as elf
        from rwsp import rocm_prepare_provenance as provenance
        snapshots = []

        def fail(attempt, attempt_id, budget, cursor):
            cursor[0] = 'closure'
            elf._cstring(b'x', 3)

        def limit(*args):
            snapshots.append(list(d._cursor.get()))

        with d.scope(), patch.object(bundle, '_prepare', side_effect=fail), patch.object(resource, 'setrlimit', side_effect=limit):
            with self.assertRaisesRegex(ValueError, '^runtime preparation failed$'):
                bundle.prepare_runtime_context('v5-closure')
            self.assertEqual(d._cursor.get(), [None, None])
        receipt = json.loads((bundle._attempt_path('v5-closure') / 'incomplete.json').read_bytes())
        self.assertEqual(receipt['diagnostic'], {'version': 2, 'stage': 'closure', 'category': 'ValueError', 'reason': 'elf_string_offset'})
        self.assertEqual(snapshots, [[None, None], [None, None]])
        with d.scope(), patch.object(bundle, '_prepare', side_effect=fail), patch.object(resource, 'setrlimit'), patch.object(provenance, 'exclusive', side_effect=KeyboardInterrupt()):
            with self.assertRaises(ValueError):
                bundle.prepare_runtime_context('v5-report-failure')
            self.assertEqual(d._cursor.get(), [None, None])
        self.assertFalse(d.active())


class ReleasedChildTests(legacy.Fixture):
    def test_scope_starts_after_authenticated_release_and_clears_on_failure(self):
        from rwsp import rocm_prepare_binding as binding
        from rwsp import rocm_prepare_ipc as ipc
        from rwsp import rocm_context_prepare_child as child
        sock, api, _, _ = successor.ChildTests.arrange_child(self)
        events = []
        ipc.receive.side_effect = lambda *args: events.append(('release', d.active())) or {'nonce': 'a'*64, 'release': True}

        def fail(attempt):
            events.append(('api', d.active()))
            raise d.tag(ValueError(), 'elf_header')

        api.side_effect = fail
        with patch.object(binding, '_CLOSURE_V5', legacy.c):
            with self.assertRaises(ValueError):
                child._main(legacy.c)
        self.assertEqual(events, [('release', False), ('api', True)])
        self.assertFalse(d.active())
        sock.close.assert_called_once()
        api.reset_mock()
        ipc.receive.side_effect = None
        ipc.receive.return_value = {'nonce': 'wrong', 'release': True}
        with patch.object(binding, '_CLOSURE_V5', legacy.c):
            with self.assertRaises(ValueError):
                child._main(legacy.c)
        api.assert_not_called()
        self.assertFalse(d.active())


if __name__ == '__main__':
    unittest.main()
