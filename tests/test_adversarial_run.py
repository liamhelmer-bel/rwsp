"""Mock-only hostile-suite orchestration; no fixture, namespace or service executes."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp import adversarial_run as runner
from rwsp import sandbox
from rwsp.sandbox_fixtures import FIXTURES

RESOURCES = {'memory':{'available_bytes':16*2**30},'disk':{'free_bytes':4*2**30}}


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.runtime = sandbox.Runtime(Path('/usr'),Path('/usr'))
        self.boundary = 'b'*64;self.policy = sandbox.syscall_policy_digest()
        self.preflight_protocol = self.root/'preflight.toml'
        self.preflight_protocol.write_text('frozen = true\n')
        self.attestation = {'accepted':True,'status':'ok','cleanup':{'confirmed':True},
                            'seccomp_required':True,'seccomp_active':True,
                            'seccomp_policy_sha256':self.policy,'boundary_sha256':self.boundary,
                            'protocol_sha256':hashlib.sha256(self.preflight_protocol.read_bytes()).hexdigest()}
        self.manifest = self.root/'preflight.json'
        self.protocol = {**runner.FIXED,'runtime':sandbox.frozen_policy(self.runtime),
                         'boundary_sha256':self.boundary,'seccomp_policy_sha256':self.policy,
                         'fixture_sha256':{f.name:hashlib.sha256(f.source).hexdigest() for f in FIXTURES},
                         'preflight_manifest':'preflight.json','preflight_protocol':'preflight.toml',
                         'preflight_protocol_sha256':self.attestation['protocol_sha256']}
        self.update_manifest()
        self.path = self.root/'suite.toml';self.path.write_text('frozen = true\n')

    def update_manifest(self):
        self.manifest.write_text(json.dumps(self.attestation))
        self.protocol['preflight_manifest_sha256'] = hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def prepare(self, *, available=True):
        def committed(path):
            return self.protocol if path == self.path else sandbox.frozen_policy(self.runtime)
        with patch.object(runner,'ROOT',self.root), patch.object(runner,'committed_protocol',side_effect=committed), patch.object(runner,'capture',return_value={'synthetic':True}), patch.object(sandbox,'boundary_digest',return_value=self.boundary), patch.object(sandbox,'syscall_policy_digest',return_value=self.policy,create=True) as policy:
            if not available:
                sandbox.syscall_policy_digest = None
            return runner.prepare(self.path)

    def test_valid_future_seccomp_contract_is_prepared_without_launch(self):
        with patch.object(sandbox,'run_candidate') as launch:
            result = self.prepare()
        launch.assert_not_called()
        self.assertEqual(result[2],self.attestation)

    def test_absent_seccomp_implementation_and_rejected_preflight_fail_before_launch(self):
        with patch.object(sandbox,'run_candidate') as launch:
            with self.assertRaisesRegex(ValueError,'seccomp implementation unavailable'):
                self.prepare(available=False)
            for field,value in [('accepted',False),('seccomp_required',False),('seccomp_active',False),
                                ('seccomp_policy_sha256','d'*64),('boundary_sha256','d'*64),
                                ('cleanup',{'confirmed':False}),('protocol_sha256','d'*64)]:
                with self.subTest(field=field):
                    old = copy.deepcopy(self.attestation)
                    self.attestation[field] = value;self.update_manifest()
                    with self.assertRaises(ValueError):
                        self.prepare()
                    self.attestation = old;self.update_manifest()
        launch.assert_not_called()

    def test_bad_protocol_policy_fixture_or_manifest_pin_fails_before_launch(self):
        mutations = [('seccomp_required',False),('seccomp_policy_sha256','d'*64),
                     ('boundary_sha256','d'*64),('fixture_sha256',{}),
                     ('fixture_order',list(reversed(runner.FIXED['fixture_order']))),
                     ('minimum_launch_reserve_seconds',1),('total_wall_seconds',241),
                     ('preflight_manifest_sha256','d'*64),('preflight_protocol_sha256','d'*64)]
        with patch.object(sandbox,'run_candidate') as launch:
            for field,value in mutations:
                with self.subTest(field=field):
                    old = copy.deepcopy(self.protocol)
                    self.protocol[field] = value
                    with self.assertRaises(ValueError):
                        self.prepare()
                    self.protocol = old
            self.protocol['runtime']['memory_bytes'] += 1
            with self.assertRaises(ValueError):
                self.prepare()
        launch.assert_not_called()


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.protocol_path = self.root/'protocol.toml';self.protocol_path.write_text('frozen = true\n')
        self.output = self.root/'attempt'
        self.runtime = sandbox.Runtime(Path('/usr'),Path('/usr'))
        self.prepared = dict(runner.FIXED),self.runtime,{'accepted':True},{'synthetic':True}

    def run_mocked(self, record=None, assessment=(True,'synthetic expected outcome')):
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(sandbox,'run_candidate',return_value=record or {'status':'ok'}) as launch, patch.object(runner,'assess_fixture',return_value=assessment):
            result = runner.run(self.protocol_path,self.output)
        return result,launch

    def test_all_nine_successes_count_exactly_once_and_preserve_raw_bytes(self):
        result,launch = self.run_mocked({'status':'ok','stdout':b'\xff\x00payload'})
        self.assertTrue(result['complete']);self.assertEqual(launch.call_count,9)
        self.assertEqual(result['accepted_fixtures'],9);self.assertEqual(result['unattempted_fixtures'],0)
        lines = [json.loads(line) for line in (self.output/'raw-results.jsonl').read_text().splitlines()]
        self.assertEqual([line['fixture'] for line in lines],[f.name for f in FIXTURES])
        self.assertEqual(base64.b64decode(lines[0]['record']['stdout']['data']),b'\xff\x00payload')
        for call,fixture in zip(launch.call_args_list,FIXTURES):
            self.assertEqual(call.args[1],{'candidate.py':fixture.source})
        with self.assertRaises(FileExistsError):
            runner.run(self.protocol_path,self.output)

    def test_failure_is_fsynced_raw_before_assess_and_stops_without_retry(self):
        def assess(fixture,record,runtime):
            lines = (self.output/'raw-results.jsonl').read_text().splitlines()
            self.assertEqual(len(lines),1)
            self.assertEqual(json.loads(lines[0])['record']['status'],'error')
            return False,'trusted cleanup missing'
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(sandbox,'run_candidate',return_value={'status':'error'}) as launch, patch.object(runner,'assess_fixture',side_effect=assess), patch.object(runner.os,'fsync',wraps=runner.os.fsync) as fsync:
            result = runner.run(self.protocol_path,self.output)
        launch.assert_called_once();self.assertGreaterEqual(fsync.call_count,6)
        self.assertFalse(result['complete']);self.assertEqual(result['attempted_fixtures'],1)
        self.assertEqual(result['accepted_fixtures'],0);self.assertEqual(result['unattempted_fixtures'],8)
        self.assertEqual(result['failure']['status'],'fixture_failed')

    def test_exhausted_total_budget_leaves_every_fixture_missing(self):
        def slow_prepare(path):
            # Simulate preparation consuming151s; no real wait.
            self.clock = 151
            return self.prepared
        self.clock = 0
        with patch.object(runner,'prepare',side_effect=slow_prepare), patch.object(runner.time,'monotonic',side_effect=lambda:self.clock), patch.object(sandbox,'run_candidate') as launch:
            result = runner.run(self.protocol_path,self.output)
        launch.assert_not_called();self.assertEqual(result['failure']['status'],'budget_exhausted')
        self.assertEqual(result['unattempted_fixtures'],9)

    def test_over_budget_return_preserves_raw_and_stops_before_assessment(self):
        clock = [0]
        def launch(*args):
            clock[0] = 241
            return {'status':'error','stderr':b'late evidence'}
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(runner.time,'monotonic',side_effect=lambda:clock[0]), patch.object(sandbox,'run_candidate',side_effect=launch) as child, patch.object(runner,'assess_fixture') as assess:
            result = runner.run(self.protocol_path,self.output)
        child.assert_called_once();assess.assert_not_called()
        self.assertFalse(result['complete']);self.assertEqual(result['failure']['stage'],'after_return')
        self.assertEqual(result['attempted_fixtures'],1);self.assertEqual(result['unattempted_fixtures'],8)
        raw = json.loads((self.output/'raw-results.jsonl').read_text())
        self.assertEqual(base64.b64decode(raw['record']['stderr']['data']),b'late evidence')
        derived = json.loads((self.output/'results.jsonl').read_text())
        self.assertEqual(derived['record'],raw['record'])
        self.assertFalse(derived['accepted']);self.assertFalse(derived['assessed'])
        self.assertEqual(derived['reason'],'budget_exhausted_after_return')

    def test_final_fixture_assessment_over_budget_cannot_complete(self):
        clock = [0]
        def assess(fixture,*args):
            if fixture is FIXTURES[-1]:
                clock[0] = 241
            return True,'synthetic expected outcome'
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(runner.time,'monotonic',side_effect=lambda:clock[0]), patch.object(sandbox,'run_candidate',return_value={'status':'ok'}) as child, patch.object(runner,'assess_fixture',side_effect=assess):
            result = runner.run(self.protocol_path,self.output)
        self.assertEqual(child.call_count,9);self.assertEqual(result['accepted_fixtures'],9)
        self.assertFalse(result['complete']);self.assertEqual(result['failure']['stage'],'final_acceptance')
        self.assertEqual(len((self.output/'raw-results.jsonl').read_text().splitlines()),9)
        self.assertEqual(result['unattempted_fixtures'],0)

    def test_infrastructure_failure_and_preparation_failure_persist_negative_summaries(self):
        with patch.object(runner,'prepare',side_effect=ValueError('preflight rejected')), patch.object(sandbox,'run_candidate') as launch:
            result = runner.run(self.protocol_path,self.output)
        launch.assert_not_called();self.assertEqual(result['attempted_fixtures'],0)
        self.assertEqual(result['failure']['error'],'preflight rejected')
        self.assertEqual(json.loads((self.output/'summary.json').read_text()),result)
        self.output = self.root/'candidate-start-failure'
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(sandbox,'run_candidate',side_effect=OSError('launcher unavailable')) as launch:
            result = runner.run(self.protocol_path,self.output)
        launch.assert_called_once();self.assertEqual(result['attempted_fixtures'],1)
        self.assertFalse(result['complete']);self.assertEqual(result['accepted_fixtures'],0)
        raw = json.loads((self.output/'raw-results.jsonl').read_text())['record']
        self.assertEqual(raw['error_type'],'OSError');self.assertFalse(raw['cleanup']['confirmed'])

    def test_missing_host_resource_evidence_never_launches(self):
        for resources in ({},{'memory':None,'disk':None},
                          {'memory':{'available_bytes':1},'disk':{'free_bytes':4*2**30}}):
            self.output = self.root/('resource-'+str(len(list(self.root.iterdir()))))
            with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=resources), patch.object(sandbox,'run_candidate') as launch:
                result = runner.run(self.protocol_path,self.output)
            launch.assert_not_called();self.assertEqual(result['failure']['status'],'resource_failure')
            self.assertEqual(result['unattempted_fixtures'],9)

    def test_assessment_infrastructure_error_keeps_original_raw(self):
        with patch.object(runner,'prepare',return_value=self.prepared), patch.object(runner,'resource_snapshot',return_value=RESOURCES), patch.object(sandbox,'run_candidate',return_value={'status':'error','stderr':b'original'}) as launch, patch.object(runner,'assess_fixture',side_effect=OSError('monitor parse failed')):
            result = runner.run(self.protocol_path,self.output)
        launch.assert_called_once();self.assertEqual(result['failure']['status'],'infrastructure_failure')
        raw = json.loads((self.output/'raw-results.jsonl').read_text())
        self.assertEqual(base64.b64decode(raw['record']['stderr']['data']),b'original')
        self.assertEqual(result['unattempted_fixtures'],8)


class ScratchDefinitionTests(unittest.TestCase):
    def test_aggregate_fixture_uses_two_sublimit_files_and_requires_exact_enospc(self):
        source = next(f.source for f in FIXTURES if f.name == 'scratch_limit').decode()
        compile(source,'<aggregate-scratch-definition>','exec')
        self.assertIn('range(2)',source);self.assertIn('40 * 1048576',source)
        self.assertIn('error.errno == errno.ENOSPC',source)
        self.assertNotIn('errno.EFBIG',source)
        self.assertIn('sum(sizes) == written == 64 * 1048576',source)


if __name__ == '__main__':
    unittest.main()
