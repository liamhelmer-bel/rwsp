"""Control-plane tests use fake worker output, never model loading or sandbox code."""
import json
import copy
import time
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp import integration


class IntegrationControlTests(unittest.TestCase):
    def test_missing_or_invalid_fresh_worker_snapshot_identity_is_rejected(self):
        spec = {'snapshot_object_id':'a'*64,'target_sha256':'b'*64,'payload_sha256':'c'*64}
        hashes = {'base':{'weight':'d'*64},'patch':{'weight':'e'*64}}
        evidence = {'snapshot_object_id':spec['snapshot_object_id'],'target_sha256':spec['target_sha256'],
                    'payload_sha256':spec['payload_sha256'],'applied_tensor_sha256':hashes['patch'],
                    'rollback_performed':True,'restored_tensor_sha256':hashes['base'],'worker_pid':os.getpid()+1}
        integration.validate_snapshot_evidence({'snapshot_evidence':evidence},spec,hashes,'base')
        for field in evidence:
            broken = dict(evidence);broken.pop(field)
            with self.subTest(field=field), self.assertRaises((ValueError,KeyError)):
                integration.validate_snapshot_evidence({'snapshot_evidence':broken},spec,hashes,'base')
        evidence['worker_pid'] = os.getpid()
        with self.assertRaises(ValueError):
            integration.validate_snapshot_evidence({'snapshot_evidence':evidence},spec,hashes,'base')

    def test_first_mismatch_preserves_raw_and_stops_without_retry(self):
        from tests.test_integration import oracle_records, SELECTED, HASHES
        records = oracle_records()
        oracle = integration.validate_oracle(records,SELECTED,HASHES)
        protocol = {'total_wall_seconds':1200, 'mode':'greedy','max_new_tokens':256,
                    'max_input_tokens':2048,'presence_penalty':1.5,'temperature':0.6,
                    'top_p':0.95,'top_k':20,'inputs_manifest':'inputs.json',
                    'inputs_manifest_sha256':'a'*64,'snapshot_spec':'snapshot.json',
                    'snapshot_spec_sha256':'b'*64}
        wrong = copy.deepcopy(records[0]);wrong['token_ids'][0] = 43
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            prepared = protocol,{'source_sha256':{}},SELECTED,HASHES,oracle,{}
            with patch.object(integration,'build_snapshot'), patch.object(integration,'launch',return_value=wrong) as launch:
                attempted = list(integration.generate(prepared,output,time.monotonic()))
            launch.assert_called_once()
            self.assertEqual(len(attempted),1)
            self.assertEqual(attempted[0]['status'],'integration_mismatch')
            raw = json.loads((output/'raw-prefixes.jsonl').read_text())
            validated = json.loads((output/'prefixes.jsonl').read_text())
            self.assertEqual(raw['status'],'ok')
            self.assertEqual(raw['token_ids'][0],43)
            self.assertEqual(validated['status'],'integration_mismatch')

    def test_preparation_failure_persists_negative_summary_without_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            protocol = root/'protocol.toml';protocol.write_text('frozen = true\n')
            with patch.object(integration,'prepare',side_effect=ValueError('oracle coverage mismatch')), patch.object(integration,'generate') as generate:
                summary = integration.run(protocol,root/'attempt')
            generate.assert_not_called()
            self.assertFalse(summary['complete'])
            self.assertEqual(summary['attempted_prefixes'],0)
            self.assertEqual(summary['missing_prefixes'],8)
            self.assertEqual(summary['failure']['error'],'oracle coverage mismatch')
            self.assertEqual(json.loads((root/'attempt/summary.json').read_text()),summary)


if __name__ == '__main__':
    unittest.main()
