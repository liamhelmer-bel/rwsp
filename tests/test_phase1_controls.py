import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from io import StringIO
from unittest.mock import patch,MagicMock
from rwsp.provenance import capture,digest,verify_child,verify_target_directory,require_constants,CPU_CONSTANTS
from rwsp.replay import persist_and_grade,completion
from rwsp.replay_stats import paired_summary,repetition
from rwsp.identification import answer_record,map_game,child
from rwsp.operational import bounded_worker


class StatisticalTests(unittest.TestCase):
    def records(self):
        return [dict(id=i,arm=arm,sample=0,status='ok',correct=arm=='patch',
                     finish_reason='stop',repetitive_end=False) for i in ['a','b'] for arm in ['base','patch']]

    def test_complete_paired_clusters_and_missing(self):
        records=self.records();result=paired_summary(records,['a','b'],1)
        self.assertEqual(result['paired_difference'],1)
        self.assertEqual(result['paired_ci95'],[1,1])
        for incomplete in [records[:-1],records[:-1]+[records[0]]]:
            result=paired_summary(incomplete,['a','b'],1)
            self.assertFalse(result['complete']);self.assertIsNone(result['paired_difference'])
        result=paired_summary([{**r,'correct':False} for r in records],['a','b'],1)
        self.assertEqual(result['paired_ci95'],[0,0])

    def test_repetition_is_separate_local_metric(self):
        self.assertTrue(repetition('one two three four '*100)['repetitive_end'])
        self.assertFalse(repetition('one two three four')['repetitive_end'])


class IdentificationTests(unittest.TestCase):
    def response(self):
        return {'choices':[{'message':{'content':'Game: Frogger'},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':100,'completion_tokens':10}}

    def test_mapping_and_accounting(self):
        self.assertEqual(map_game('reasoning mentions Pong\nGame: Frogger'),'freeway')
        self.assertIsNone(map_game('Game: Pong or Breakout'))
        self.assertIsNone(map_game('Pong'))
        self.assertEqual(answer_record(self.response())['usage']['completion_tokens'],10)
        broken=self.response();broken['usage']={}
        with self.assertRaises(ValueError): answer_record(broken)

    def test_only_source_prompt_in_conversation(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'prompt';path.write_text('RAW ACTOR WEIGHTS')
            job=dict(prompt_path=str(path),model='test',max_new_tokens=32,base_url='http://127.0.0.1:8000/v1',
                     wall_seconds=1,context_tokens=1000,prompt_tokens=100,editor_identity='unused',answer='SECRET KEY NOT FOR EDITOR')
            with patch('rwsp.provenance.verify_child'),patch('rwsp.identification.editor_identity',return_value={}),patch('pathlib.Path.read_text',side_effect=['{}','RAW ACTOR WEIGHTS']),patch('rwsp.doctor.request_json',return_value=self.response()) as request:
                child(job)
            payload=request.call_args.args[2]
            self.assertEqual(len(payload['messages']),2)
            self.assertEqual(payload['messages'][1]['content'],'RAW ACTOR WEIGHTS')
            self.assertNotIn('SECRET',json.dumps(payload))
            self.assertNotIn('tools',payload)

    def test_changed_usage_refuses_otherwise_valid_response(self):
        response=self.response();response['usage']['prompt_tokens']=101
        with patch('rwsp.provenance.verify_child'),patch('rwsp.identification.editor_identity',return_value={}),patch('pathlib.Path.read_text',return_value='{}'),patch('rwsp.doctor.request_json',return_value=response):
            result=child(dict(editor_identity='unused',base_url='http://127.0.0.1:8000/v1',
                prompt_path=__file__,model='test',wall_seconds=1,prompt_tokens=100,
                max_new_tokens=32,context_tokens=1000))
        self.assertEqual(result['status'],'error')
        self.assertIn('frozen item',result['error'])
        self.assertEqual(result['raw_response'],response)
        self.assertNotIn('correct',result)

    def test_malformed_response_structures_retain_raw_without_grading(self):
        for choices in [[None], [{'message': None}], [{'message': []}], [{'message': {'content':'Game: Pong'}}]]:
            response={'choices':choices,'usage':{'prompt_tokens':100,'completion_tokens':10}}
            with self.subTest(choices=choices),patch('rwsp.provenance.verify_child'),patch('rwsp.identification.editor_identity',return_value={}),patch('pathlib.Path.read_text',return_value='{}'),patch('rwsp.doctor.request_json',return_value=response):
                result=child(dict(editor_identity='unused',base_url='http://127.0.0.1:8000/v1',
                    prompt_path=__file__,model='test',wall_seconds=1,prompt_tokens=100,
                    max_new_tokens=32,context_tokens=1000))
            self.assertEqual(result['status'],'error')
            self.assertEqual(result['raw_response'],response)
            self.assertNotIn('correct',result)

    def test_changed_live_editor_refuses_generation(self):
        with patch('rwsp.provenance.verify_child'),patch('pathlib.Path.read_text',return_value='{}'),patch('rwsp.identification.editor_identity',return_value={'changed':True}),patch('rwsp.doctor.request_json') as request:
            with self.assertRaisesRegex(ValueError,'identity changed'):
                child({'editor_identity':'unused','base_url':'http://127.0.0.1:8000/v1'})
            request.assert_not_called()


class ProvenanceTests(unittest.TestCase):
    def test_protocol_constants_drift_is_refused(self):
        require_constants(dict(CPU_CONSTANTS),CPU_CONSTANTS)
        for field,value in [('threads',8),('eos_token_ids',[248044]),('thinking',1),('address_space_gib',32)]:
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,field):
                require_constants({**CPU_CONSTANTS,field:value},CPU_CONSTANTS)

    def test_turn_end_eos_and_throughput_suppression_without_model_forward(self):
        import torch
        from transformers import AutoTokenizer,Qwen3_5ForConditionalGeneration
        model=MagicMock();model.eval.return_value=model
        model.generate.return_value=torch.tensor([[1,2,248046]])
        tokenizer=MagicMock();tokenizer.apply_chat_template.return_value={'input_ids':torch.tensor([[1,2]])}
        tokenizer.decode.return_value='finished'
        job={'action':'throughput','problem':'generic clouds prompt','max_input_tokens':256,
             'max_new_tokens':2048,'mode':'greedy','generation_seconds':590,'presence_penalty':0}
        with patch('rwsp.provenance.verify_child'),patch.object(Qwen3_5ForConditionalGeneration,'from_pretrained',return_value=model),patch.object(AutoTokenizer,'from_pretrained',return_value=tokenizer),patch('torch.set_num_interop_threads'),patch('torch.set_num_threads'):
            record=completion(job)
        config=model.generate.call_args.kwargs['generation_config']
        self.assertEqual(config.eos_token_id,[248046,248044])
        self.assertEqual(model.generate.call_args.kwargs['min_new_tokens'],2048)
        self.assertEqual(record['finish_reason'],'stop')
        self.assertEqual(record['token_ids'],[248046])

    def test_structured_child_failure_survives_nonzero_exit(self):
        for report in [{'status':'error','error':'exact exception'}, {'status':'timeout','text':'partial','token_ids':[3]}]:
            script='import sys;print('+repr(json.dumps(report))+');sys.exit(1)'
            actual=bounded_worker([sys.executable,'-c',script],2,1000)
            self.assertEqual({k:actual[k] for k in report},report)

    def test_grader_failure_preserves_raw_completion(self):
        raw=StringIO();record={'status':'ok','text':'raw answer','token_ids':[4]}
        def fail(text,answer): raise RuntimeError('grading failed')
        persist_and_grade(record,'gold',raw,fail)
        self.assertEqual(json.loads(raw.getvalue())['text'],'raw answer')
        self.assertEqual(record['status'],'grader_error')
        self.assertEqual(record['token_ids'],[4])

    def test_extra_target_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'artifacts/phase1/target';target.mkdir(parents=True)
            (target/'config.json').write_text('{}')
            manifest=root/'manifest';manifest.write_text(json.dumps({'files':[{'path':'artifacts/phase1/target/config.json'}]}))
            with patch('rwsp.provenance.ROOT',root):
                verify_target_directory(manifest)
                (target/'generation_config.json').write_text('{}')
                with self.assertRaisesRegex(ValueError,'exact pinned'): verify_target_directory(manifest)

    def test_child_detects_changed_manifest_and_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);manifest=root/'manifest.json';manifest.write_text('{"files":[]}')
            source=root/'source.py';source.write_text('original')
            job={'inputs_manifest':'manifest.json','inputs_manifest_sha256':digest(manifest),
                 'source_sha256':{'source.py':digest(source)}}
            with patch('rwsp.provenance.ROOT',root),patch('rwsp.operational.ROOT',root):
                verify_child(job)
                source.write_text('changed')
                with self.assertRaises(ValueError): verify_child(job)
                source.write_text('original');manifest.write_text('{"files":[],"changed":true}')
                with self.assertRaises(ValueError): verify_child(job)

    def test_dirty_source_and_wrong_environment_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'source.py';source.write_text('original')
            (root/'uv.lock').write_text('[[package]]\nname="torch"\nversion="2.10.0+cpu"\n')
            subprocess.run(['git','init','-q',str(root)],check=True)
            subprocess.run(['git','add','.'],cwd=root,check=True)
            subprocess.run(['git','-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','fixture'],cwd=root,check=True)
            distribution=SimpleNamespace(metadata={'Name':'torch'},version='wrong')
            with patch('rwsp.provenance.ROOT',root),patch('rwsp.provenance.distributions',return_value=[distribution]):
                with self.assertRaisesRegex(ValueError,'differs from lock'): capture([source])
                source.write_text('changed')
                with self.assertRaisesRegex(ValueError,'uncommitted'): capture([source])

    def test_normal_exit_cleans_descendant(self):
        # A grandchild attempts a delayed write after its parent returns successfully.
        with tempfile.TemporaryDirectory() as temp:
            marker=Path(temp)/'marker'
            descendant='import time;from pathlib import Path;time.sleep(.3);Path('+repr(str(marker))+').write_text("leaked")'
            script='import subprocess,sys;subprocess.Popen([sys.executable,"-c",'+repr(descendant)+']);print(\'{"status":"ok"}\')'
            self.assertEqual(bounded_worker([sys.executable,'-c',script],2,100)['status'],'ok')
            import time
            time.sleep(.4)
            self.assertFalse(marker.exists())
