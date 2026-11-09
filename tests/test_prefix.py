import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from rwsp import prefix

PROTOCOL = {**prefix.FIXED, 'id':'test-prefix', 'temperature':.6, 'top_p':.95, 'top_k':20,
            'inputs_manifest':'inputs.json', 'inputs_manifest_sha256':'inputhash',
            'min_available_memory_bytes':32*2**30, 'min_free_disk_bytes':20*2**30}
HASHES = {'base':{'tensor':'basehash'},'patch':{'tensor':'patchhash'}}
SELECTED = [{'id':identifier,'problem':'Problem only'} for identifier in prefix.IDS]
SNAPSHOT = {'memory':{'available_bytes':64*2**30},'disk':{'free_bytes':100*2**30}}


def result(arm='base', stop=False):
    tokens = [42,248046] if stop else [42]*256
    return {'status':'ok','token_ids':tokens,'generated_tokens':len(tokens),
            'finish_reason':'stop' if stop else 'length','text':'ungraded thinking',
            'live_tensor_sha256':HASHES[arm], 'eos_suppressed_for_throughput':False}


class PrefixTests(unittest.TestCase):
    def exercise(self, output, worker, validator=None):
        protocol_path=output.parent/'protocol.toml';protocol_path.write_text('frozen fixture')
        with patch('rwsp.prefix.prepare',return_value=(PROTOCOL,{'source_sha256':{}},SELECTED,HASHES)), \
             patch('rwsp.prefix.resource_snapshot',return_value=SNAPSHOT), \
             patch('rwsp.prefix.bounded_worker',side_effect=worker), \
             patch.dict(sys.modules,{'rwsp.math_grading':None,'math_verify':None}):
            if validator is not None:
                with patch('rwsp.prefix.validate_prefix',side_effect=validator):
                    return prefix.run(protocol_path,output)
            return prefix.run(protocol_path,output)

    def test_eight_ungraded_length_and_eos_prefixes_and_gold_absent(self):
        jobs=[]
        def worker(arguments, seconds, output_bytes):
            job=json.loads(Path(arguments[-1]).read_text());jobs.append(job)
            self.assertLessEqual(seconds,120)
            self.assertEqual(set(job),{'mode','max_new_tokens','max_input_tokens','presence_penalty',
                'temperature','top_p','top_k','inputs_manifest','inputs_manifest_sha256','source_sha256',
                'arm','problem','seed','generation_seconds'})
            return result(job['arm'],stop=len(jobs)%2==0)
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/'out';summary=self.exercise(output,worker)
            self.assertTrue(summary['complete'])
            self.assertEqual(summary['completed_prefixes'],8)
            self.assertEqual([(j['arm'],j['seed']) for j in jobs],
                             [(arm,1000*i) for i in range(4) for arm in ['base','patch']])
            self.assertNotIn('accuracy',summary)
            self.assertNotIn('paired_ci95',summary)
            self.assertEqual(len((output/'raw-prefixes.jsonl').read_text().splitlines()),8)

    def test_timeout_retained_ungraded_and_no_further_call(self):
        calls=[]
        def worker(*args):
            calls.append(1)
            return dict(result(),status='timeout',finish_reason='timeout')
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/'out';summary=self.exercise(output,worker)
            self.assertEqual(len(calls),1)
            self.assertFalse(summary['complete']);self.assertEqual(summary['missing_prefixes'],8)
            raw=json.loads((output/'raw-prefixes.jsonl').read_text())
            self.assertEqual(raw['status'],'timeout');self.assertEqual(len(raw['token_ids']),256)
            self.assertNotIn('correct',raw)

    def test_raw_persisted_before_validation_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/'out'
            def invalid(record, expected):
                raw=json.loads((output/'raw-prefixes.jsonl').read_text())
                self.assertEqual(raw['status'],'ok');self.assertEqual(raw['token_ids'],record['token_ids'])
                raise ValueError('invalid token contract')
            summary=self.exercise(output,lambda *args:result(),invalid)
            self.assertFalse(summary['complete'])
            self.assertEqual(json.loads((output/'prefixes.jsonl').read_text())['status'],'invalid_prefix')

    def test_later_worker_exception_preserves_prior_records_and_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/'out';summary=self.exercise(output,iter([result(),OSError('worker launch failed')]))
            self.assertEqual(summary['completed_prefixes'],1)
            self.assertEqual(summary['failure']['error_type'],'OSError')
            self.assertFalse(summary['complete'])
            self.assertEqual(len((output/'prefixes.jsonl').read_text().splitlines()),1)

    def test_generation_rejects_resource_failure_before_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp);low={'memory':{'available_bytes':0},'disk':SNAPSHOT['disk']}
            with patch('rwsp.prefix.resource_snapshot',return_value=low),patch('rwsp.prefix.bounded_worker') as worker:
                records=list(prefix.generate((PROTOCOL,{'source_sha256':{}},SELECTED,HASHES),output,time.monotonic()))
            worker.assert_not_called();self.assertEqual(records[0]['status'],'resource_failure')

    def test_expired_total_budget_prevents_worker(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('rwsp.prefix.bounded_worker') as worker:
                records=list(prefix.generate((PROTOCOL,{'source_sha256':{}},SELECTED,HASHES),Path(temp),time.monotonic()-1201))
            self.assertEqual(records,[]);worker.assert_not_called()

    def test_prefix_validation_rejects_malformed_counts_eos_and_tensors(self):
        alterations=[{'token_ids':[True]*256}, {'token_ids':[1]*255}, {'generated_tokens':255},
                     {'live_tensor_sha256':{}}, {'finish_reason':'stop'}, {'eos_suppressed_for_throughput':True},
                     {'finish_reason':'timeout'}]
        for change in alterations:
            with self.subTest(change=list(change)):
                record=result();record.update(change)
                with self.assertRaises(ValueError):prefix.validate_prefix(record,HASHES['base'])

    def test_prepare_drops_answer_keys_and_rejects_selection_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'rwsp').mkdir()
            (root/'data.jsonl').write_text('\n'.join(json.dumps({'unique_id':identifier,'problem':'Problem only',
                'answer':'SECRET ANSWER'}) for identifier in prefix.IDS))
            (root/'selection.json').write_text(json.dumps({'ids':list(prefix.IDS)}))
            (root/'patch.json').write_text(json.dumps({'tensors':[{'name':'tensor','base_sha256':'basehash','edited_sha256':'patchhash'}]}))
            protocol={**PROTOCOL,'dataset':'data.jsonl','selection':'selection.json','patch_manifest':'patch.json',
                      'runtime_lock_sha256':'inputhash','selection_sha256':'inputhash'}
            with patch('rwsp.prefix.ROOT',root),patch('rwsp.prefix.committed_protocol',return_value=protocol), \
                 patch('rwsp.prefix.capture',return_value={}),patch('rwsp.prefix.digest',return_value='inputhash'), \
                 patch('rwsp.prefix.verify_files'),patch('rwsp.prefix.verify_target_directory'):
                _,_,selected,hashes=prefix.prepare(root/'protocol.toml')
                self.assertEqual(selected,SELECTED);self.assertEqual(hashes,HASHES)
                self.assertNotIn('SECRET',json.dumps(selected))
                (root/'selection.json').write_text(json.dumps({'ids':list(reversed(prefix.IDS))}))
                with self.assertRaisesRegex(ValueError,'frozen first four'):prefix.prepare(root/'protocol.toml')


if __name__ == '__main__':
    unittest.main()
