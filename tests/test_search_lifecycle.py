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
        study.cpu = None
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
                result = search_commit.commit_selection({'selected':True},pins)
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
                search_commit.commit_selection({}, {})

class SmokeLifecycleTests(unittest.TestCase):
    def test_cleanup_is_inside_total_deadline(self):
        from rwsp import search_smoke
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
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
            with patch.object(search_smoke,'prepare',return_value=(protocol,params,{},0)), patch.object(search_smoke,'Resident',Worker), patch.object(search_smoke,'init_request',return_value={}), patch.object(search_smoke.time,'monotonic',side_effect=lambda:now[0]):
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
            with patch.object(search_smoke,'prepare',return_value=(protocol,params,{},0)), patch.object(search_smoke,'Resident',Worker), patch.object(search_smoke,'init_request',return_value={}), patch.object(search_smoke.time,'monotonic',side_effect=lambda:now[0]):
                report = search_smoke.run_smoke(Path('protocol'),Path(temporary))
            self.assertEqual(report['status'],'error')
            self.assertGreaterEqual(report['costs']['charged_cpu_seconds'],64)
