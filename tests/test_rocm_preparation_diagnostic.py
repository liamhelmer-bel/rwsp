"""Synthetic real API/controller integration; never installed roots or services."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import resource
import time
import traceback
import unittest
from unittest.mock import patch

from tests import test_rocm_context as fixtures
from tests import test_rocm_prepare as controller_fixtures
from rwsp import rocm_container_bundle as b
from rwsp import rocm_context_fs as fs
from rwsp import rocm_context_identity as identity
from rwsp import rocm_context_omission as omission
from rwsp import rocm_context_resolve as resolver
from rwsp import rocm_context_prepare as controller
from rwsp import rocm_prepare_provenance as p
from rwsp.targets import canonical_json


class DiagnosticTests(fixtures.ContextCase):
    def setUp(self):
        super().setUp()
        self.stack = fixtures.BundleTests.fixture(self)

    def fail_call(self, owner, name, count=1, error=None):
        original = getattr(owner, name)
        calls = 0
        def injected(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == count:
                raise error if error is not None else ValueError('private-sentinel')
            return original(*args, **kwargs)
        return patch.object(owner, name, side_effect=injected)

    def failure(self, attempt, stage, category='ValueError', expected=ValueError):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            try:
                b.prepare_runtime_context(attempt)
            except expected as error:
                self.assertIsNone(error.__context__)
                self.assertIsNone(error.__cause__)
                self.assertNotIn('private-sentinel', ''.join(traceback.format_exception(error)))
            else:
                self.fail('expected redacted failure')
        self.assertEqual(output.getvalue(), '')
        directory = b._attempt_path(attempt)
        self.assertFalse((directory / 'complete.json').exists())
        receipt = json.loads((directory / 'incomplete.json').read_bytes())
        self.assertEqual(receipt, {'status': 'incomplete', 'error_type': category,
            'reason': 'fatal omitted runtime input' if category == 'OmittedInputError' else 'runtime preparation failed',
            'diagnostic': {'version': 1, 'stage': stage, 'category': category}})
        self.assertEqual((directory / 'incomplete.json').stat().st_mode & 0o777, 0o600)
        self.assertIsNone(omission.current())
        return receipt

    def test_actual_inventory_and_closure_fail_before_context_no_extra_traversal_or_retry(self):
        for index, (owner, name, stage, inventory_calls) in enumerate((
                (fs, 'inventory', 'inventory', 1), (resolver, 'closure', 'closure', 5))):
            with self.subTest(stage=stage), patch.object(fs, 'inventory', wraps=fs.inventory) as inventory:
                target = inventory if owner is fs else None
                if target is not None:
                    target.side_effect = ValueError('private-sentinel')
                    self.failure('core-' + str(index), stage)
                else:
                    with patch.object(owner, name, side_effect=ValueError('private-sentinel')):
                        self.failure('core-' + str(index), stage)
                self.assertEqual(inventory.call_count, inventory_calls)
                self.assertFalse((b._attempt_path('core-' + str(index)) / 'context').exists())
                with self.assertRaises(FileExistsError):
                    b.prepare_runtime_context('core-' + str(index))
                self.assertEqual(inventory.call_count, inventory_calls)

    def test_every_operation_group_and_repeated_source_verification(self):
        cases = ((resource, 'getrlimit', 1, 'limits'), (omission, 'load', 1, 'omission'),
            (identity, 'source_commit', 1, 'source-before'), (b, '_cross_aliases', 1, 'aliases'),
            (b, '_pins', 1, 'pins'), (b, '_mkdir', 2, 'copy'),
            (b, '_interpreter', 1, 'interpreter'), (b, '_mkdir', 9, 'supplemental-copy'),
            (b, '_recipe', 1, 'recipe'), (b, '_verify_sources', 1, 'sources-after-copy'),
            (b, '_context_records', 1, 'records'), (b, '_seal_directories', 2, 'verify-context'),
            (b, '_verify_sources', 2, 'sources-before-manifest'),
            (identity, 'json_bytes', 2, 'manifest'), (b, '_verify_sources', 3, 'verify-publication'),
            (resource, 'getrusage', 2, 'completion'), (resource, 'setrlimit', 2, 'restore-limits'))
        for index, (owner, name, count, stage) in enumerate(cases):
            with self.subTest(stage=stage), self.fail_call(owner, name, count):
                self.failure('stage-' + str(index), stage)

    def test_success_restores_before_sample_and_complete_and_has_no_diagnostic(self):
        events = []
        original_usage = resource.getrusage
        original_write = identity.write_exclusive
        def usage(*args):
            events.append('usage')
            return original_usage(*args)
        def write(root, name, *args):
            events.append(name)
            return original_write(root, name, *args)
        with patch.object(resource, 'getrusage', side_effect=usage), patch.object(resource, 'setrlimit', side_effect=lambda *args: events.append('limit')), patch.object(identity, 'write_exclusive', side_effect=write):
            receipt = b.prepare_runtime_context('success')
        self.assertEqual(events[-3:], ['limit', 'usage', 'complete.json'])
        self.assertEqual(set(receipt), {'status', 'attempt_id', 'manifest_sha256', 'manifest_size_bytes', 'image_id', 'build_executable', 'accounting'})
        self.assertIn('includes AS restoration', receipt['accounting']['scope'])
        self.assertFalse((b._attempt_path('success') / 'incomplete.json').exists())
        self.assertEqual((b._attempt_path('success') / 'complete.json').stat().st_mode & 0o777, 0o400)

    def test_omission_exit_is_omission_and_restoration_never_retries(self):
        original = omission.activate
        @contextmanager
        def broken_exit(selection):
            with original(selection):
                yield
                raise ValueError('private-sentinel')
        with patch.object(omission, 'activate', broken_exit):
            self.failure('exit', 'omission')
        with patch.object(resource, 'setrlimit', side_effect=[None, PermissionError('private-sentinel')]) as restore:
            self.failure('restore', 'restore-limits', 'PermissionError', PermissionError)
        self.assertEqual(restore.call_count, 2)
        with patch.object(resource, 'setrlimit', side_effect=[None, KeyboardInterrupt('private-sentinel')]) as restore, patch.object(fs, 'inventory', side_effect=ValueError('private-sentinel')):
            self.failure('first', 'inventory')
        self.assertEqual(restore.call_count, 2)

    def test_limits_initial_failures_do_not_restore_and_set_failure_does_not_restore(self):
        for index, name in enumerate(('getrlimit', 'getrusage', 'setrlimit')):
            with self.subTest(name=name), patch.object(resource, 'setrlimit') as restore:
                with patch.object(resource, name, side_effect=ValueError('private-sentinel')) as fail:
                    self.failure('limit-' + str(index), 'limits')
                if name != 'setrlimit':
                    restore.assert_not_called()
                fail.assert_called_once()

    def test_publication_failures_keep_first_detached_error_and_never_complete(self):
        for index, (owner, name, error) in enumerate(((identity, 'json_bytes', MemoryError()),
                (p, 'exclusive', KeyboardInterrupt()), (p, 'exclusive', TimeoutError()),
                (p, 'exclusive', OSError()))):
            original = getattr(owner, name)
            def publish(*args, **kwargs):
                if name == 'json_bytes' and args[0].get('status') != 'incomplete':
                    return original(*args, **kwargs)
                raise error
            with self.subTest(index=index), patch.object(fs, 'inventory', side_effect=ValueError('private-sentinel')), patch.object(owner, name, side_effect=publish):
                with self.assertRaisesRegex(ValueError, '^runtime preparation failed$') as caught:
                    b.prepare_runtime_context('publish-' + str(index))
            self.assertIsNone(caught.exception.__context__)
            self.assertIsNone(caught.exception.__cause__)
            self.assertFalse((b._attempt_path('publish-' + str(index)) / 'complete.json').exists())
        with self.fail_call(identity, 'write_exclusive', 5):
            self.failure('complete-write', 'completion')

    def test_hostile_exception_categories_never_format_or_copy_custom_names(self):
        class Hostile(ValueError):
            def __str__(self):
                raise AssertionError('formatter executed')
            def __repr__(self):
                raise AssertionError('formatter executed')
            def __getattribute__(self, name):
                if name == 'args':
                    raise AssertionError('args accessed')
                return super().__getattribute__(name)
        Hostile.__name__ = 'private-sentinel'
        errors = ((Hostile('private-sentinel'), 'ValueError', ValueError),
            (PermissionError('private-sentinel'), 'PermissionError', PermissionError),
            (FileNotFoundError('private-sentinel'), 'FileNotFoundError', FileNotFoundError),
            (FileExistsError('private-sentinel'), 'FileExistsError', FileExistsError),
            (OSError('private-sentinel'), 'OSError', OSError),
            (TimeoutError('private-sentinel'), 'TimeoutError', TimeoutError),
            (MemoryError('private-sentinel'), 'MemoryError', MemoryError),
            (KeyboardInterrupt('private-sentinel'), 'KeyboardInterrupt', KeyboardInterrupt),
            (SystemExit('private-sentinel'), 'RuntimeError', RuntimeError),
            (omission.OmittedInputError(), 'OmittedInputError', SystemExit),
            (omission.OmissionContractError(), 'OmissionContractError', SystemExit))
        for index, (error, category, expected) in enumerate(errors):
            error.__cause__ = RuntimeError('private-sentinel')
            with self.subTest(category=category), patch.object(fs, 'inventory', side_effect=error):
                self.failure('hostile-' + str(index), 'inventory', category, expected)
        for stage in ([], {}, True, 'private-sentinel', None):
            self.assertEqual(b._failure_diagnostic(stage, Hostile())['stage'], 'unknown')

    def test_failure_budget_has_api_absolute_cap_and_restoration_precedes_reporting(self):
        events = []
        original_budget = fs.Budget
        deadlines = []
        def budget(deadline):
            deadlines.append(deadline)
            return original_budget(deadline)
        original = p.exclusive
        def report(*args):
            events.append('report')
            return original(*args)
        started = time.monotonic()
        with patch.object(fs, 'Budget', side_effect=budget), patch.object(resource, 'setrlimit', side_effect=lambda *args: events.append('limit')), patch.object(p, 'exclusive', side_effect=report), patch.object(fs, 'inventory', side_effect=ValueError('private-sentinel')):
            self.failure('budget', 'inventory')
        self.assertEqual(events, ['limit', 'limit', 'report'])
        self.assertTrue(all(deadline <= started + 610.1 for deadline in deadlines))
        self.assertLessEqual(max(deadlines[1:]), started + 610.1)
        with patch.object(fs, '_MAX_ENTRIES', 0):
            self.failure('cap', 'inventory')

    def test_activation_failure_is_redacted_and_prior_small_limit_refuses_set(self):
        @contextmanager
        def denied(selection):
            raise ValueError('private-sentinel')
            yield
        with patch.object(omission, 'activate', denied):
            self.failure('activation', 'omission')
        with patch.object(resource, 'getrlimit', return_value=(1024, 1024)), patch.object(resource, 'setrlimit') as limit:
            self.failure('small-limit', 'limits')
        limit.assert_not_called()

    def test_main_timeout_gets_only_remaining_absolute_failure_window(self):
        clock = [1000.0]
        original = p.exclusive
        deadlines = []
        def expire(*args):
            clock[0] = 1601.0
            raise TimeoutError('private-sentinel')
        def report(c, path, payload, deadline):
            deadlines.append(deadline)
            return original(c, path, payload, deadline)
        with patch.object(time, 'monotonic', side_effect=lambda: clock[0]), patch.object(fs, 'inventory', side_effect=expire), patch.object(p, 'exclusive', side_effect=report):
            self.failure('main-timeout', 'inventory', 'TimeoutError', TimeoutError)
        self.assertEqual(deadlines, [1610.0])

    def test_second_verify_tree_and_complete_encoding_boundaries(self):
        with self.fail_call(fs, 'verify_tree', 2):
            self.failure('final-tree', 'verify-publication')
        with self.fail_call(identity, 'json_bytes', 3):
            self.failure('complete-encode', 'completion')



class ControllerDiagnosticTests(controller_fixtures.Fixture):
    def arrange(self, receipt=None, cleanup=True):
        _, service = controller_fixtures.ControllerOrchestrationTests.arrange(self, cleanup=cleanup)
        self.assertEqual(os.geteuid(), 1001, 'fixture requires fixed service owner')
        self.assertEqual(controller_fixtures.c.UID, 1001)
        def release(*args):
            self.output.mkdir(mode=0o700)
            for name, data in (('consumed', b'consumed\n'), ('started.json', b'{}'),
                    ('incomplete.json', canonical_json(receipt or self.receipt()))):
                path = self.output / name
                path.write_bytes(data)
                path.chmod(0o600)
            return {'released_monotonic': time.monotonic()}
        self.stack.enter_context(patch.object(controller, '_accept', side_effect=release))
        self.stack.enter_context(patch.object(controller, '_monitor', return_value=(
            {'Result': 'exit-code', 'ExecMainCode': '1', 'ExecMainStatus': '1'}, [{'synthetic': True}])))
        return service

    def receipt(self):
        return {'status': 'incomplete', 'error_type': 'ValueError', 'reason': 'runtime preparation failed',
                'diagnostic': {'version': 1, 'stage': 'inventory', 'category': 'ValueError'}}

    def run_failed(self):
        with self.assertRaisesRegex(RuntimeError, 'preparation (failed|cleanup_incomplete)'):
            controller._run(controller_fixtures.c)
        return json.loads((self.evidence / 'controller-final.json').read_bytes())

    def test_real_controller_reads_after_cleanup_despite_nonzero_service_no_manifest(self):
        service = self.arrange()
        original = p.read
        reads = []
        def read(path, limit, deadline):
            service.cleanup.assert_called_once()
            reads.append((Path(path).name, limit, deadline))
            return original(path, limit, deadline)
        with patch.object(p, 'read', side_effect=read):
            record = self.run_failed()
        self.assertEqual(record['api_failure_diagnostic'], {'state': 'available', 'stage': 'inventory', 'category': 'ValueError'})
        self.assertEqual(record['error'], {'type': 'ValueError', 'reason': 'preparation failed'})
        self.assertEqual(record['samples'], [{'synthetic': True}])
        self.assertEqual([(name, limit) for name, limit, _ in reads], [('incomplete.json', 8192)])
        self.assertLessEqual(reads[0][2], record['started_monotonic'] + 609.5)

    def test_cleanup_incomplete_and_reader_baseexceptions_stay_unknown(self):
        self.arrange(cleanup=False)
        with patch.object(p, 'read', side_effect=AssertionError('must not read')):
            record = self.run_failed()
        self.assertEqual(record['api_failure_diagnostic']['state'], 'unknown')
        self.assertEqual(record['status'], 'cleanup_incomplete')

    def test_real_controller_reader_signal_keeps_finalization_and_own_error(self):
        self.arrange()
        with patch.object(p, 'read', side_effect=KeyboardInterrupt('private-sentinel')):
            record = self.run_failed()
        self.assertEqual(record['api_failure_diagnostic'], {'state': 'unknown', 'stage': None, 'category': None})
        self.assertEqual(record['status'], 'failed')
        self.assertIn('accounting', record)
        self.assertNotIn('private-sentinel', json.dumps(record))

    def test_strict_whole_receipt_and_private_file_validation(self):
        self.output.mkdir(mode=0o700)
        path = self.output / 'incomplete.json'
        states = {'consumed': True, 'started.json': True, 'complete.json': False, 'incomplete.json': True}
        valid = self.receipt()
        variants = [b'{', b'x'*8193, b'{"status":1,"status":2}', canonical_json({k:v for k,v in valid.items() if k != 'diagnostic'})]
        for key, value in (('status', 'complete'), ('error_type', 'OSError'), ('reason', 'private-sentinel'), ('extra', True)):
            variants.append(canonical_json({**valid, key: value}))
        for key, value in (('version', True), ('version', 2), ('stage', 'private-sentinel'), ('category', 'SystemExit'), ('extra', True), ('stage', [])):
            variants.append(canonical_json({**valid, 'diagnostic': {**valid['diagnostic'], key: value}}))
        for data in variants:
            path.write_bytes(data)
            path.chmod(0o600)
            self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic()+1)['state'], 'unknown')
        path.write_bytes(canonical_json(valid))
        path.chmod(0o600)
        self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic()+1)['state'], 'available')
        for name in states:
            invalid_states = {**states, name: not states[name]}
            self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, invalid_states, time.monotonic()+1)['state'], 'unknown')
        for mode in (0o400, 0o644):
            path.chmod(mode)
            self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic()+1)['state'], 'unknown')
        path.unlink()
        path.symlink_to(self.write('fixture', canonical_json(valid)))
        self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic()+1)['state'], 'unknown')
        path.unlink()
        self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic()+1)['state'], 'unknown')
        with patch.object(p, 'read') as read:
            self.assertEqual(controller._api_failure_diagnostic(controller_fixtures.c, True, states, time.monotonic())['state'], 'unknown')
        read.assert_not_called()

    def test_invalid_receipts_through_real_controller_run(self):
        # Each _run gets a separate exclusive synthetic output/evidence directory.
        for variant in ('old', 'malformed', 'oversized', 'duplicate', 'symlink', 'mode',
                        'missing', 'both', 'not-started', 'reader-error'):
            with self.subTest(variant=variant):
                case = ControllerDiagnosticTests('runTest')
                case.setUp()
                try:
                    service = case.arrange()
                    def cleanup(*args):
                        path = case.output / 'incomplete.json'
                        if variant == 'old':
                            value = case.receipt()
                            del value['diagnostic']
                            path.write_bytes(canonical_json(value))
                        elif variant == 'malformed':
                            path.write_bytes(b'{')
                        elif variant == 'oversized':
                            path.write_bytes(b'x' * 8193)
                        elif variant == 'duplicate':
                            path.write_bytes(b'{"status":1,"status":2}')
                        elif variant == 'symlink':
                            path.unlink()
                            path.symlink_to(case.write('private-fixture', canonical_json(case.receipt())))
                        elif variant == 'mode':
                            path.chmod(0o644)
                        elif variant == 'missing':
                            path.unlink()
                        elif variant == 'both':
                            (case.output / 'complete.json').write_bytes(b'{}')
                        elif variant == 'not-started':
                            (case.output / 'started.json').unlink()
                        return {'confirmed': True}
                    service.cleanup.side_effect = cleanup
                    with patch.object(controller, '_api_receipts', side_effect=AssertionError('manifest forbidden')):
                        if variant == 'reader-error':
                            with patch.object(p, 'read', side_effect=SystemExit('private-sentinel')):
                                record = case.run_failed()
                        else:
                            record = case.run_failed()
                    self.assertEqual(record['api_failure_diagnostic']['state'], 'unknown')
                    self.assertEqual(record['error']['type'], 'ValueError')
                    self.assertEqual(record['samples'], [{'synthetic': True}])
                    self.assertNotIn('private-sentinel', json.dumps(record))
                finally:
                    case.doCleanups()
