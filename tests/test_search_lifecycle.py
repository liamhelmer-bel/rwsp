"""No-model integration tests for sealing, failure accounting and the frontend."""
import contextlib
import hashlib
import io
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import search, search_commit
from rwsp.search_controller import Study
from rwsp.search_ledger import Caps, Ledger
from rwsp.search_state import Selection
from rwsp.search_stats import ARMS
from rwsp.search_worker import WorkerFailure
from rwsp.targets import canonical_json


class LifecycleTests(unittest.TestCase):
    def test_successful_frontend_without_status(self):
        with patch('rwsp.search_controller.run',return_value={'scientific_pass':True,'human_message':'Complete.'}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(search.main(['search','--request','Improve accuracy','--protocol','frozen.toml','--output','out']),0)

    def test_failure_charges_cleanup_bound_instead_of_partial_measurement(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = Study.__new__(Study)
            study.params = {'host_logical_cpus':32}
            study.started = time.monotonic()
            study.protocol = {'total_wall_seconds':2400}
            ledger = Ledger(Path(temporary)/'cost.jsonl',32)
            class Failed:
                def call(self,*args,**kwargs):
                    raise WorkerFailure('failed',elapsed=.5,process_cpu=.1,conservative_cpu=16)
            with self.assertRaises(WorkerFailure):
                study.call(ledger,Failed(),{},stage='failure',gpu=True)
            ledger.close()
            self.assertEqual(ledger.events[0]['process_cpu_seconds'],16)
            self.assertFalse(ledger.valid())

    def study(self, output):
        study = Study.__new__(Study)
        study.output, study.directory = output, output
        study.started = time.monotonic()
        study.protocol = {'total_wall_seconds':2400}
        study.selection = Selection(output)
        study.params = {'host_logical_cpus':32,'data_manifest_sha256':'a'*64}
        study.ledgers = {}
        study.manifest = {'groups':{'final':{f'g{i}':{'bin':str(i%4)} for i in range(64)}}}
        study.cpu = study.endpoint = None
        study.control_status = {}
        for arm in ARMS:
            study.selection.add(arm,{'kind':'base','_template':0,'_bias':[0,0,0]},8,0)
        (output/'provenance.json').write_bytes(canonical_json({'code_commit':'original','source_sha256':{}}))
        return study

    def test_commit_failure_prevents_final_access(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = self.study(Path(temporary))
            seen = []
            def load(directory, split):
                seen.append(split)
                return []
            study.selected_score = lambda *args: ({'g':1},{})
            def failed(*args):
                raise RuntimeError('commit failed')
            study.selection_commit = failed
            with patch('rwsp.search_controller.load_split',side_effect=load), self.assertRaisesRegex(RuntimeError,'commit failed'):
                study.checks()
            self.assertEqual(seen,['held_out'])
            self.assertFalse((study.output/'FINAL-CONSUMED.json').exists())
            for ledger in study.ledgers.values():
                ledger.close()

    def test_final_latch_precedes_model_scoring_and_failed_control_stays(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = self.study(Path(temporary))
            committed = []
            study.selection_commit = lambda selection,pins: committed.append(selection) or 'manifest-commit'
            def score(ledger,candidate,rows,split):
                if split == 'held_out':
                    # Rejected controls retain pre-rejection candidate in the final call.
                    return {'g':0},{}
                self.assertTrue(committed)
                self.assertTrue((study.output/'FINAL-CONSUMED.json').is_file())
                return {f'g{i}':1 for i in range(64)}, {'records':[{'id':'x','prediction':'A'}],'ties':0}
            study.selected_score = score
            final_scores = []
            def summary(scores,bins,**kwargs):
                final_scores.append(scores)
                return {'scientific_pass':False}
            with patch('rwsp.search_controller.load_split',return_value=[{'id':'x','answer':'A'}]), patch('rwsp.search_controller.summarize_final',side_effect=summary):
                report = study.checks()
            self.assertEqual(set(final_scores[0]),set(ARMS))
            self.assertEqual(report['original_code_commit'],'original')

    def test_fixed_git_callback_commits_only_manifest_and_keeps_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL)
            git('init','-q')
            git('config','user.name','Test')
            git('config','user.email','test@example.invalid')
            (root/'docs/phase3').mkdir(parents=True)
            (root/'code.py').write_text('original\n')
            git('add','code.py')
            git('commit','-qm','Initial')
            pins = {'code.py':hashlib.sha256((root/'code.py').read_bytes()).hexdigest()}
            with patch.object(search_commit,'ROOT',root):
                result = search_commit.commit_selection({'selected':True,'original_code_commit':git('rev-parse','HEAD').decode().strip()},pins)
            self.assertEqual(result,git('rev-parse','HEAD').decode().strip())
            self.assertEqual(git('diff-tree','--no-commit-id','--name-only','-r','HEAD').decode().strip(),'docs/phase3/selection-v1.json')
            self.assertEqual((root/'code.py').read_text(),'original\n')

    def test_staged_unrelated_change_blocks_callback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(['git','init','-q'],cwd=root,check=True)
            (root/'other').write_text('change')
            subprocess.run(['git','add','other'],cwd=root,check=True)
            with patch.object(search_commit,'ROOT',root), self.assertRaisesRegex(ValueError,'unrelated staged'):
                search_commit.commit_selection({'original_code_commit':'unused'}, {})

class SmokeLifecycleTests(unittest.TestCase):
    def test_cleanup_is_inside_total_deadline(self):
        from rwsp import search_smoke
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'output'
            def prepared(*args):
                output.mkdir()
                return protocol,params,{},0
            now = [0.]
            class Worker:
                closed = False
                def __init__(self,*args):
                    pass
                def call(self,*args,**kwargs):
                    now[0] += 3
                    return {'status':'ok'},3,1
                def close(self):
                    now[0] += 5
                    self.closed = True
            protocol = {'kind':'phase3_lora_smoke','steps':1,'reward_groups':2,'device':'cpu',
                        'total_wall_seconds':10,'max_cpu_seconds':1200,'parameters_sha256':'sealed'}
            params = {'host_logical_cpus':32,'cpu_python':'python','data_directory':'reward'}
            with patch.object(search_smoke,'prepare',side_effect=prepared), patch.object(search_smoke,'Resident',Worker), patch.object(search_smoke,'init_request',return_value={}), patch.object(search_smoke.time,'monotonic',side_effect=lambda:now[0]):
                report = search_smoke.run_smoke(Path('protocol'),output)
            self.assertEqual(report['status'],'error')
            self.assertEqual(report['total_seconds'],11)
            self.assertGreaterEqual(report['costs']['charged_cpu_seconds'],162)

    def test_generic_failure_records_elapsed_bound(self):
        from rwsp import search_smoke
        with tempfile.TemporaryDirectory() as temporary:
            now = [0.]
            class Worker:
                closed = False
                def __init__(self,*args):
                    pass
                def call(self,*args,**kwargs):
                    now[0] += 2
                    raise ValueError('non-worker setup failure')
                def close(self):
                    self.closed = True
            protocol = {'kind':'phase3_lora_smoke','steps':1,'reward_groups':2,'device':'cpu',
                        'total_wall_seconds':120,'max_cpu_seconds':1200}
            params = {'host_logical_cpus':32,'cpu_python':'python','data_directory':'reward'}
            output = Path(temporary)/'output'
            def prepared(*args):
                output.mkdir()
                return protocol,params,{},0
            with patch.object(search_smoke,'prepare',side_effect=prepared), patch.object(search_smoke,'Resident',Worker), patch.object(search_smoke,'init_request',return_value={}), patch.object(search_smoke.time,'monotonic',side_effect=lambda:now[0]):
                report = search_smoke.run_smoke(Path('protocol'),output)
            self.assertEqual(report['status'],'error')
            self.assertGreaterEqual(report['costs']['charged_cpu_seconds'],64)


class ReviewRegressionTests(unittest.TestCase):
    def test_close_failure_still_cleans_rest_and_persists_consumed_report(self):
        from rwsp import search_controller
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            output.joinpath('FINAL-CONSUMED.json').write_text('{}')
            calls = []
            class Worker:
                closed = False
                def __init__(self,name,fail=False):
                    self.name,self.fail = name,fail
                def close(self):
                    calls.append(self.name)
                    if self.fail:
                        raise RuntimeError('injected close failure')
                    self.closed = True
            study = Study.__new__(Study)
            study.output = output
            study.started = time.monotonic()
            study.protocol = {'total_wall_seconds':2400}
            study.params = {'host_logical_cpus':32}
            study.workers = [Worker('remaining'), Worker('first',True)]
            study.gpu = None
            study.control_status = {}
            study.ledgers = {}
            study.raw = (output/'raw').open('xb')
            study.run_adaptation = lambda: {'scientific_pass':True}
            with patch.object(search_controller,'prepare',return_value=({'kind':'phase3_comparison'},{},{},0)), patch.object(search_controller,'Study',return_value=study), patch.object(Path,'exists',side_effect=[False,True]):
                report = search_controller.run(Path('frozen'),output,'goal')
            self.assertEqual(calls,['first','remaining'])
            self.assertTrue(study.raw.closed)
            self.assertTrue(all(ledger.stream.closed for ledger in study.ledgers.values()))
            self.assertFalse(report['scientific_pass'])
            self.assertTrue(report['final_consumed'])
            self.assertFalse(report['accounting_complete'])
            self.assertEqual(len(report['cleanup_errors']),1)
            self.assertTrue((output/'report.json').is_file())
            self.assertTrue(report['resource_totals']['failure_or_futility_cleanup']['unknown'])

    def test_smoke_preflight_failure_after_latch_is_durable(self):
        from rwsp import search_smoke
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'new-output'
            latch = Path(temporary)/'attempt-latch'
            def prepare(*args):
                latch.write_text('consumed')
                raise ValueError('injected preflight failure after latch')
            with patch.object(search_smoke,'prepare',side_effect=prepare):
                report = search_smoke.run_smoke(Path('protocol'),output)
            self.assertTrue(latch.is_file())
            self.assertEqual(report['stage'],'preflight')
            self.assertFalse(report['accounting_complete'])
            self.assertTrue((output/'report.json').is_file())

    def test_all_rejected_random_is_explicit_gate_failure(self):
        from rwsp.search_controller import StudyGateFailure
        with tempfile.TemporaryDirectory() as temporary:
            study = Study.__new__(Study)
            study.output = Path(temporary)
            study.params = {'host_logical_cpus':32}
            study.ledgers,study.control_status = {},{}
            study.selection = Selection(study.output)
            study.shapes = {'w':(2,4)}
            study.compiled = lambda *args: None
            recipe = {'scale_columns':[{'tensor':'w','columns':[0],'factors':[.9]}]}
            with self.assertRaisesRegex(StudyGateFailure,'matched_random_all_rejected'):
                study.adapt_random([recipe],8)
            self.assertEqual(study.control_status['random'],'matched_random_all_rejected')
            self.assertFalse((study.output/'FINAL-CONSUMED.json').exists())
            study.ledgers['random'].close()

    def test_changed_HEAD_blocks_manifest_before_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(search_commit,'ROOT',Path(temporary)), patch.object(search_commit,'_git',side_effect=[b'',b'new-head\n']):
                with self.assertRaisesRegex(ValueError,'HEAD changed'):
                    search_commit.commit_selection({'original_code_commit':'original-head'}, {})
            self.assertFalse((Path(temporary)/search_commit.SELECTION_PATH).exists())

    def test_endpoint_reserves_idle_probe_before_network(self):
        from rwsp.search_endpoint import complete
        request = {'base_url':'http://127.0.0.1:8000/v1','model':'local','prompt':'reward','timeout':1}
        with patch('rwsp.search_endpoint.request_json') as http:
            with self.assertRaisesRegex(ValueError,'reserve idle-probe'):
                complete(request)
        http.assert_not_called()

class FinalizationRegressionTests(unittest.TestCase):
    def test_existing_output_rejected_before_latch_or_overwrite(self):
        from rwsp import search_controller, search_protocol, search_smoke
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            report = output/'report.json'
            report.write_bytes(b'original evidence')
            with patch.object(search_protocol,'committed_protocol') as load:
                with self.assertRaises(FileExistsError):
                    search_protocol.prepare(Path('unused'),output)
            load.assert_not_called()
            for operation in (lambda:search_controller.run(Path('unused'),output,'goal'),
                              lambda:search_smoke.run_smoke(Path('unused'),output)):
                with self.assertRaises(FileExistsError):
                    operation()
                self.assertEqual(report.read_bytes(),b'original evidence')
            self.assertFalse((output/'runs/phase3-consumed').exists())

    def fixture(self, output, *, interrupt=False, overrun=False, overbudget=False):
        study = Study.__new__(Study)
        study.output = output
        study.params = {'host_logical_cpus':32}
        study.started = time.monotonic()-(2500 if overrun else 0)
        study.protocol = {'kind':'phase3_comparison','total_wall_seconds':2400}
        study.ledgers,study.control_status = {},{}
        study.gpu = None
        calls = []
        class Worker:
            closed = False
            def close(self):
                calls.append('closed')
                self.closed = True
        study.workers = [Worker(),Worker()] if interrupt else []
        def prepare(*args):
            output.mkdir()
            study.raw = (output/'raw').open('xb')
            if overbudget:
                ledger = study.ledger('failure_or_futility_cleanup',Caps(10,0,0))
                ledger.charge('worker_cleanup',.1,1)
            return study.protocol,{}, {},study.started
        def adapt():
            if interrupt:
                raise KeyboardInterrupt()
            return {'scientific_pass':True,'status':'pass'}
        study.run_adaptation = adapt
        return study,prepare,calls

    def test_interrupt_closes_sessions_saves_negative_and_reraises(self):
        from rwsp import search_controller
        import json
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'output'
            study,prepare,calls = self.fixture(output,interrupt=True)
            with patch.object(search_controller,'prepare',side_effect=prepare), patch.object(search_controller,'Study',return_value=study):
                with self.assertRaises(KeyboardInterrupt):
                    search_controller.run(Path('protocol'),output,'goal')
            self.assertEqual(calls,['closed','closed'])
            self.assertTrue(study.raw.closed)
            self.assertTrue(all(ledger.stream.closed for ledger in study.ledgers.values()))
            report = json.loads((output/'report.json').read_text())
            self.assertEqual(report['status'],'interrupted')
            self.assertFalse(report['scientific_pass'])
            self.assertIn('controller_process_cpu_seconds',report)

    def test_final_accounting_rejects_clean_overcap_cleanup_or_total_overrun(self):
        from rwsp import search_controller
        for option in ('overbudget','overrun'):
            with self.subTest(option=option), tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary)/'output'
                study,prepare,calls = self.fixture(output,**{option:True})
                with patch.object(search_controller,'prepare',side_effect=prepare), patch.object(search_controller,'Study',return_value=study):
                    report = search_controller.run(Path('protocol'),output,'goal')
                self.assertFalse(report['scientific_pass'])
                self.assertFalse(report['accounting_complete'])
                self.assertEqual(report['status'],'inconclusive')
                self.assertEqual(report['cleanup_errors'],[])
                self.assertIn('controller_process_cpu_seconds',report)
                self.assertIn('overlaps',report['controller_cpu_scope'])
