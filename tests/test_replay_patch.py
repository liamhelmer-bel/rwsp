import unittest
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
try:
    import numpy as np
except ImportError:
    np = None
from rwsp.replay_patch import bit_digest, reconstruct_tensor,verify_model_tensors


@unittest.skipIf(np is None, 'install replay extra')
class PatchTests(unittest.TestCase):
    def setUp(self):
        self.base = np.array([[0x3f80, 0x4000], [0x4040, 0x4080]], dtype='uint16')
        self.edited = self.base.copy()
        self.edited[1, 1] = 0x40a0
        self.spec = {'shape': [2, 2], 'dtype': 'bfloat16', 'form': 'sparse',
            'base_sha256': bit_digest(self.base), 'edited_sha256': bit_digest(self.edited), 'changed_entries': 1}
        self.indices = np.array([3], dtype='int32')
        self.values = np.array([0x40a0], dtype='uint16')

    def test_exact_roundtrip_and_base_untouched(self):
        result = reconstruct_tensor(self.base, self.indices, self.values, self.spec)
        np.testing.assert_array_equal(result, self.edited)
        self.assertEqual(self.base[1,1],0x4080)

    def test_live_parameter_bits_verified_after_copy(self):
        import torch
        tensor=torch.from_numpy(self.base.copy()).view(torch.bfloat16)
        model=SimpleNamespace(get_parameter=lambda name:tensor)
        with tempfile.TemporaryDirectory() as temp:
            manifest=Path(temp)/'manifest';manifest.write_text(json.dumps({'tensors':[{**self.spec,'name':'weight'}]}))
            verify_model_tensors(model,manifest,'base')
            with self.assertRaisesRegex(ValueError,'bit hash'): verify_model_tensors(model,manifest,'patch')
            tensor.copy_(torch.from_numpy(self.edited.copy()).view(torch.bfloat16))
            verify_model_tensors(model,manifest,'patch')
            with self.assertRaisesRegex(ValueError,'bit hash'): verify_model_tensors(model,manifest,'base')

    def test_corrupt_base_or_edited_hash(self):
        for field in ['base_sha256', 'edited_sha256']:
            with self.subTest(field=field), self.assertRaises(ValueError):
                reconstruct_tensor(self.base, self.indices, self.values, {**self.spec, field:'bad'})

    def test_invalid_indices_values_and_counts(self):
        for indices,values,spec in [
            (np.array([-1]),self.values,self.spec),
            (np.array([4]),self.values,self.spec),
            (np.array([3,3]),np.array([0x40a0,0x40a0],dtype='uint16'),self.spec),
            (self.indices,np.array([0x7f80],dtype='uint16'),self.spec),
            (self.indices,np.array([0x7fc0],dtype='uint16'),self.spec),
            (self.indices,self.values.astype('float32'),self.spec),
            (self.indices,self.values,{**self.spec,'changed_entries':2}),
            (self.indices,self.values,{**self.spec,'shape':[4]}),
        ]:
            with self.subTest(indices=indices,values=values),self.assertRaises(ValueError):
                reconstruct_tensor(self.base,indices,values,spec)
