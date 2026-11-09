import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp.search_ledger import BudgetExhausted, Caps, Ledger
from rwsp.search_messages import (compile_recipe, editor_prompt, matched_random,
                                  validate_message, validate_recipe, validate_ref)
from rwsp.search_state import Selection, consume_final
from rwsp.targets import TargetSpec, TensorSpec, tensor_sha256


class MessageTests(unittest.TestCase):
    def test_malformed_columns_are_rejections(self):
        for columns in ([[1]], [True], [1,1], [-1], ['1']):
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                validate_recipe({'scale_columns':[{'tensor':'weight','columns':columns,'factors':[.9]*len(columns)}]}, {'weight':(2,4)})

    def test_strict_artifact_and_message_identity(self):
        ref={'sha256':'a'*64,'size_bytes':1,'media_type':'application/json','version':True}
        with self.assertRaises(ValueError):
            validate_ref(ref)
        message={'kind':'edit.v1','representation':'english.v1','target_sha256':'a'*64,
                 'artifact_refs':[],'payload':{},'budget':{'wall_seconds':1,'cpu_seconds':1,'gpu_seconds':1}}
        with self.assertRaises(ValueError):
            validate_message(message,'a'*64)

    def test_random_preserves_actual_edit_opportunity(self):
        recipe={'scale_columns':[{'tensor':'weight','columns':[0,1],'factors':[.9,1.1]}]}
        random=matched_random(recipe,{'weight':(2,16)},0)
        self.assertEqual(random['scale_columns'][0]['factors'],[.9,1.1])
        self.assertEqual(len(random['scale_columns'][0]['columns']),2)
        self.assertEqual(random,matched_random(recipe,{'weight':(2,16)},0))

    def test_compiler_actual_changed_bits_and_immutable_base(self):
        import torch
        base={'weight':torch.ones(2,4,dtype=torch.bfloat16)}
        target=TargetSpec('a'*64,(TensorSpec('weight',(2,4),tensor_sha256(base['weight'])),))
        recipe={'scale_columns':[{'tensor':'weight','columns':[0],'factors':[.9]}]}
        artifact=compile_recipe(recipe,target,base)
        self.assertEqual(artifact.changed_entries,2)
        self.assertTrue(torch.equal(base['weight'],torch.ones(2,4,dtype=torch.bfloat16)))
        zero={'weight':torch.zeros(2,4,dtype=torch.bfloat16)}
        target=TargetSpec('a'*64,(TensorSpec('weight',(2,4),tensor_sha256(zero['weight'])),))
        with self.assertRaisesRegex(ValueError,'no-op'):
            compile_recipe(recipe,target,zero)

    def test_prompt_has_reward_only_and_no_paths(self):
        prompt=editor_prompt([{'input':'reward sentinel','answer':'A'}],{'weight':(2,4)},[])
        self.assertIn('reward sentinel',prompt)
        self.assertNotIn('held_out',prompt)
        self.assertNotIn('final',prompt)
        self.assertNotIn('/home/',prompt)


class LedgerTests(unittest.TestCase):
    def test_failed_endpoint_is_charged_and_unknown_blocks(self):
        with tempfile.TemporaryDirectory() as temporary:
            ledger=Ledger(Path(temporary)/'costs',32,clock=lambda:0.)
            event=ledger.charge('failed_generation',3,1,endpoint=True,gpu=True,status='failed',quiescent=False)
            self.assertEqual(event['charged_cpu_seconds'],97)
            self.assertEqual(ledger.gpu,3)
            with self.assertRaises(BudgetExhausted):
                ledger.admit()
            ledger.close()
            self.assertFalse(ledger.valid())

    def test_endpoint_admission_and_frozen_totals(self):
        with tempfile.TemporaryDirectory() as temporary:
            clock=[0.]
            ledger=Ledger(Path(temporary)/'costs',32,clock=lambda:clock[0])
            self.assertLessEqual(ledger.admit(gpu=True,endpoint=True,stage_cap=90),37.5)
            ledger.charge('work',2,1201)
            ledger.close()
            self.assertFalse(ledger.valid())
            remaining=ledger.remaining()
            clock[0]=500
            self.assertEqual(remaining,ledger.remaining())
            rows=[json.loads(line) for line in (Path(temporary)/'costs').read_text().splitlines()]
            self.assertTrue(rows[0]['cap_reached'])


class SelectionTests(unittest.TestCase):
    def test_fallback_cannot_displace_equal_base_and_final_latches(self):
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary)
            selection=Selection(output)
            selection.add('editor',{'kind':'base'},5,0)
            selection.add('editor',{'kind':'patch'},5,1,real_edit=True)
            self.assertFalse(selection.candidates['editor']['real_edit'])
            path=selection.freeze()
            with self.assertRaises(ValueError):
                selection.add('editor',{},6,0,real_edit=True)
            flags=selection.held_out(8,{'editor':6})
            self.assertFalse(flags['editor']['accepted'])
            consume_final(output,path,'a'*64)
            with self.assertRaises(FileExistsError):
                consume_final(output,path,'a'*64)

    def test_final_before_selection_guard_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            output=Path(temporary)
            with self.assertRaises(ValueError):
                consume_final(output,output/'selection.json','a'*64)


class EndpointTests(unittest.TestCase):
    def test_thinking_boolean_and_malformed_completed_reply(self):
        from rwsp.search_endpoint import complete
        result={'choices':[{'message':{'content':'broken'},'finish_reason':'stop'}]}
        request={'base_url':'http://127.0.0.1:8000/v1','model':'local','prompt':'reward','timeout':1}
        with patch('rwsp.search_endpoint.request_json',return_value=result) as call, patch('rwsp.search_endpoint.quiescence',return_value=True):
            response=complete(request)
        self.assertIsNone(response['recipe'])
        self.assertTrue(response['completed'])
        self.assertIs(call.call_args.args[2]['chat_template_kwargs']['enable_thinking'],False)
        self.assertIsNone(response['usage'])

    def test_unconfirmed_idle_or_unexpected_reasoning_stops(self):
        from rwsp.search_endpoint import complete
        result={'choices':[{'message':{'content':'{}','reasoning_content':'unexpected'},'finish_reason':'stop'}]}
        request={'base_url':'http://127.0.0.1:8000/v1','model':'local','prompt':'reward','timeout':1}
        with patch('rwsp.search_endpoint.request_json',return_value=result), patch('rwsp.search_endpoint.quiescence',return_value=True):
            with self.assertRaises(ValueError):
                complete(request)
        with patch('rwsp.search_endpoint.request_json',return_value=result), patch('rwsp.search_endpoint.quiescence',return_value=False):
            with self.assertRaisesRegex(ValueError,'quiescence'):
                complete(request)
