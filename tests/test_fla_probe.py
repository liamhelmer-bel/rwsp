"""CPU-only numerical gate regression; never import FLA or initialize HIP."""
import unittest
import json
import tempfile
import tomllib
from pathlib import Path
from unittest.mock import patch
from rwsp import rocm,fla_probe


class FlaGateTests(unittest.TestCase):
    def test_nonzero_chunk_and_cached_reference_reject_zero_and_wrong_cache(self):
        import torch
        torch.set_num_threads(4)
        inputs,initial=fla_probe.synthetic(rocm.FLA_FIXED)
        prefix=tuple(x[:,:128] for x in inputs)
        output,state=fla_probe.reference(prefix,initial)
        for expected in (output,state):
            self.assertTrue(fla_probe.agreement(expected,expected,rocm.FLA_FIXED)['passed'])
            self.assertFalse(fla_probe.agreement(torch.zeros_like(expected),expected,rocm.FLA_FIXED)['passed'])
        continuation=tuple(x[:,128:] for x in inputs)
        correct,final=fla_probe.reference(continuation,state)
        wrong,wrong_final=fla_probe.reference(continuation,torch.zeros_like(state))
        self.assertFalse(fla_probe.agreement(wrong,correct,rocm.FLA_FIXED)['passed'])
        self.assertFalse(fla_probe.agreement(wrong_final,final,rocm.FLA_FIXED)['passed'])
        # Splitting the reference into four actual cache steps must preserve recurrence.
        original=state.clone();parts=[]
        for index in range(128,132):
            item,state=fla_probe.reference(tuple(x[:,index:index+1] for x in inputs),state)
            parts.append(item)
        self.assertTrue(torch.equal(torch.cat(parts,1),correct))
        self.assertTrue(torch.equal(state,final))
        self.assertFalse(torch.equal(original,state))

    def test_ignored_initial_state_fails_with_clear_margin_including_partial_chunk(self):
        import torch
        torch.set_num_threads(4)
        inputs,initial=fla_probe.synthetic(rocm.FLA_FIXED)
        for length in (128,35):
            prefix=tuple(x[:,:length] for x in inputs)
            output,state=fla_probe.reference(prefix,initial)
            ignored,ignored_state=fla_probe.reference(prefix,torch.zeros_like(initial))
            comparison=fla_probe.agreement(ignored,output,rocm.FLA_FIXED)
            self.assertFalse(comparison['passed'])
            self.assertGreater(comparison['normalized_rms_error'],10*rocm.FLA_FIXED['fla_normalized_rms_max'])
            if length==35:
                comparison=fla_probe.agreement(ignored_state,state,rocm.FLA_FIXED)
                self.assertFalse(comparison['passed'])
                self.assertGreater(comparison['normalized_rms_error'],5*rocm.FLA_FIXED['fla_normalized_rms_max'])

    def test_shape_nonfinite_and_zero_reference_fail(self):
        import torch
        for actual,expected in [(torch.ones(2),torch.ones(3)),(torch.zeros(2),torch.zeros(2)),
                                (torch.tensor([float('nan')]),torch.ones(1))]:
            if actual.shape!=expected.shape:
                with self.assertRaises(ValueError): fla_probe.agreement(actual,expected,rocm.FLA_FIXED)
            else: self.assertFalse(fla_probe.agreement(actual,expected,rocm.FLA_FIXED)['passed'])

    def test_kernel_dtype_and_shape_rejected_before_float_conversion(self):
        import torch
        expected=(torch.ones(2),torch.ones(3))
        for candidate in [(torch.ones(2),torch.ones(3)),
                          (torch.ones(2,dtype=torch.bfloat16),torch.ones(3,dtype=torch.bfloat16)),
                          (torch.ones(4,dtype=torch.bfloat16),torch.ones(3))]:
            with patch('torch.cuda.synchronize'),patch('rwsp.fla_probe.agreement') as compare:
                with self.assertRaisesRegex(ValueError,'dtype differs|shape differs'):
                    fla_probe.record_check('test',candidate,expected,rocm.FLA_FIXED,{'fla':{'checks':[]}})
                compare.assert_not_called()

    def test_backend_allowlist_preserves_original_and_isolates_fla(self):
        old=rocm.service_command({**rocm.FIXED,'unit':'rwsp-phase1-rocm-smoke.service'},__import__('pathlib').Path('/tmp/job'))
        new=rocm.service_command({**rocm.FLA_FIXED,'unit':'rwsp-phase1-rocm-smoke.service'},__import__('pathlib').Path('/tmp/job'))
        self.assertIn(str(rocm.ENV/'.venv/bin/python'),old)
        self.assertIn(str(rocm.ROOT/'environments/rocm-fla/.venv/bin/python'),new)
        self.assertIn('TRITON_CACHE_DIR='+str(rocm.ROOT/'artifacts/phase1/rocm-fla-cache/triton'),new)
        self.assertEqual(rocm.FIXED['min_available_memory_bytes'],34359738368)
        with self.assertRaises(ValueError): rocm.backend({'backend':'/tmp/arbitrary'})

    def test_selected_dispatch_inspection_is_fail_closed(self):
        def direct(): pass
        implementation=direct
        def wrapped(): return implementation()
        self.assertIs(fla_probe.selected_implementation(wrapped),direct)
        with self.assertRaises(ValueError): fla_probe.selected_implementation(direct)

    def test_all_common_environment_pins_preserved(self):
        root=Path(__file__).resolve().parent.parent
        def versions(folder):
            data=tomllib.loads((root/'environments'/folder/'uv.lock').read_text())
            return {p['name']:p['version'] for p in data['package'] if not p['name'].startswith('rwsp-')}
        old=versions('rocm');new=versions('rocm-fla')
        self.assertEqual({name:new[name] for name in old},old)
        self.assertEqual(set(new)-set(old),{'einops','fla-core','flash-linear-attention'})

    def test_new_prerequisite_rejects_replaced_or_duplicated_summary(self):
        from rwsp.provenance import digest
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'smoke').write_text('frozen')
            summary={'complete':True,'protocol_sha256':digest(root/'smoke'),
                'parent_provenance':{'source_sha256':{'code':'same'}}}
            (root/'summary').write_text(json.dumps(summary))
            entry={'path':'summary','sha256':digest(root/'summary')}
            protocol={'backend':'rocm_transformers_fla','prerequisite_protocol':'smoke',
                'prerequisite_protocol_sha256':digest(root/'smoke'),'prerequisite_summary':'summary',
                'prerequisite_manifest':'manifest'}
            with patch('rwsp.rocm.ROOT',root):
                (root/'manifest').write_text(json.dumps({'artifacts':[entry]}))
                self.assertTrue(rocm.verify_prerequisite(protocol,{'source_sha256':{'code':'same'}})['complete'])
                (root/'summary').write_text(json.dumps(summary)+' ')
                with self.assertRaisesRegex(ValueError,'summary differs'):
                    rocm.verify_prerequisite(protocol,{'source_sha256':{'code':'same'}})
                (root/'manifest').write_text(json.dumps({'artifacts':[entry,entry]}))
                with self.assertRaisesRegex(ValueError,'summary differs'):
                    rocm.verify_prerequisite(protocol,{'source_sha256':{'code':'same'}})
