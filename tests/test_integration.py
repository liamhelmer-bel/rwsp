"""Synthetic integration contracts; no checkpoint loading or model generation."""
import ast
import copy
import inspect
import hashlib
from pathlib import Path
import tempfile
import unittest

from rwsp import integration, prefix, replay
from rwsp.replay import INSTRUCTION

try:
    import torch
    from safetensors.torch import save
except ImportError:
    torch = None

from rwsp.registry import Registry
from rwsp.targets import (TargetSpec, TensorSpec, canonical_json, tensor_sha256,
                          validate_patch_bytes)

HASHES = {'base': {'weight': 'a' * 64}, 'patch': {'weight': 'b' * 64}}
SELECTED = [{'id': identifier, 'problem': 'Synthetic problem ' + str(index)}
            for index, identifier in enumerate(prefix.IDS)]


def oracle_records():
    records = []
    for index, row in enumerate(SELECTED):
        for arm in ('base', 'patch'):
            records.append({'id': row['id'], 'arm': arm, 'sample': 0, 'seed': 1000 * index,
                            'prompt_text_sha256': hashlib.sha256((row['problem'] + '\n' + INSTRUCTION).encode()).hexdigest(),
                            'status': 'ok', 'token_ids': [42] * 256, 'generated_tokens': 256,
                            'prompt_tokens': 32 + index, 'finish_reason': 'length',
                            'live_tensor_sha256': dict(HASHES[arm]),
                            'eos_suppressed_for_throughput': False})
    return records


class OracleTests(unittest.TestCase):
    def test_ordered_eight_records_and_eos_or_length(self):
        records = oracle_records()
        records[0].update(token_ids=[42, prefix.FIXED['eos_token_ids'][0]],
                          generated_tokens=2, finish_reason='stop')
        result = integration.validate_oracle(records, SELECTED, HASHES)
        self.assertEqual(list(result), [(row['id'], arm) for row in SELECTED for arm in ('base', 'patch')])
        self.assertEqual(result[(SELECTED[0]['id'], 'base')], records[0])

    def test_reject_missing_extra_duplicate_and_reordered_records(self):
        records = oracle_records()
        variants = [records[:-1], records + [records[0]],
                    [records[0], records[0], *records[2:]],
                    [records[1], records[0], *records[2:]]]
        for variant in variants:
            with self.subTest(length=len(variant)), self.assertRaises(ValueError):
                integration.validate_oracle(variant, SELECTED, HASHES)

    def test_reject_tampered_oracle_identity_and_completion_contract(self):
        mutations = {'id': 'unselected/problem', 'arm': 'other', 'sample': 1, 'seed': 1,
                     'prompt_text_sha256': 'c' * 64, 'status': 'timeout',
                     'live_tensor_sha256': HASHES['patch'], 'generated_tokens': 255,
                     'token_ids': [42] * 255, 'finish_reason': 'timeout',
                     'eos_suppressed_for_throughput': True}
        for field, value in mutations.items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                records = oracle_records()
                records[0][field] = value
                integration.validate_oracle(records, SELECTED, HASHES)
        for value in (0, -1, 2049, True, 32.0, None):
            with self.subTest(prompt_tokens=value), self.assertRaises(ValueError):
                records = oracle_records()
                records[0]['prompt_tokens'] = value
                integration.validate_oracle(records, SELECTED, HASHES)

    def test_compare_requires_exact_tokens_live_bits_counts_and_eos_contract(self):
        oracle = oracle_records()[0]
        integration.compare_record(copy.deepcopy(oracle), oracle, HASHES['base'])
        mutations = {'token_ids': [43] + [42] * 255,
                     'live_tensor_sha256': HASHES['patch'],
                     'prompt_tokens': oracle['prompt_tokens'] + 1,
                     'generated_tokens': 255, 'finish_reason': 'stop',
                     'eos_suppressed_for_throughput': True}
        for field, value in mutations.items():
            record = copy.deepcopy(oracle)
            record[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                integration.compare_record(record, oracle, HASHES['base'])


@unittest.skipIf(torch is None, 'install replay extra')
class SnapshotApplicationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.registry = Registry(Path(self.directory.name) / 'registry')
        self.model = torch.nn.Linear(2, 2, bias=False, dtype=torch.bfloat16)
        self.original = torch.tensor([[0., -0.], [1., 2.]], dtype=torch.bfloat16)
        with torch.no_grad():
            self.model.weight.copy_(self.original)
        self.base = {'weight': self.original.clone()}
        self.target = TargetSpec('c' * 64, (TensorSpec('weight', (2, 2), tensor_sha256(self.original)),))
        self.replacement = torch.tensor([[-0., 0.], [1.25, 2.]], dtype=torch.bfloat16)
        payload = save({'weight': self.replacement})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': 'c' * 64,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        self.patch = validate_patch_bytes(envelope, payload, self.target, self.base)
        self.object_id = self.registry.store(self.patch)

    def assert_bits_equal(self, actual, expected):
        self.assertEqual(tensor_sha256(actual), tensor_sha256(expected))

    def test_patch_applies_exact_bits_and_snapshot_evidence(self):
        parameter = self.model.weight
        live, evidence = integration.apply_registered(self.model, self.registry, self.object_id, self.target, 'patch')
        self.assertIs(self.model.weight, parameter)
        self.assert_bits_equal(self.model.weight, self.replacement)
        self.assertEqual(live, {'weight': tensor_sha256(self.replacement)})
        self.assertEqual(evidence['snapshot_object_id'], self.object_id)
        self.assertEqual(evidence['target_sha256'], self.target.sha256)
        self.assertEqual(evidence['payload_sha256'], self.patch.payload_sha256)
        self.assertEqual(evidence['applied_tensor_sha256'], live)
        self.assertIs(evidence['rollback_performed'], False)

    def test_base_arm_rolls_back_same_parameter_including_signed_zero(self):
        parameter = self.model.weight
        live, evidence = integration.apply_registered(self.model, self.registry, self.object_id, self.target, 'base')
        self.assertIs(self.model.weight, parameter)
        self.assert_bits_equal(self.model.weight, self.original)
        self.assertEqual(live, {'weight': tensor_sha256(self.original)})
        self.assertIs(evidence['rollback_performed'], True)
        self.assertEqual(evidence['restored_tensor_sha256'], live)
        self.assertEqual(evidence['applied_tensor_sha256'], {'weight': tensor_sha256(self.replacement)})
        # A digest of numeric float values would miss these signed-zero changes.
        self.assertNotEqual(evidence['applied_tensor_sha256'], evidence['restored_tensor_sha256'])

    def test_malformed_registry_fails_before_any_parameter_mutation(self):
        payload_path = self.registry.objects / self.object_id / 'payload.safetensors'
        payload_path.chmod(0o644)
        payload_path.write_bytes(b'corrupted artifact')
        parameter = self.model.weight
        with self.assertRaises(ValueError):
            integration.apply_registered(self.model, self.registry, self.object_id, self.target, 'patch')
        self.assertIs(self.model.weight, parameter)
        self.assert_bits_equal(self.model.weight, self.original)

    def test_live_base_tamper_fails_before_other_bits_change(self):
        with torch.no_grad():
            self.model.weight[1, 0] = 1.5
        before = self.model.weight.detach().clone()
        with self.assertRaises(ValueError):
            integration.apply_registered(self.model, self.registry, self.object_id, self.target, 'patch')
        self.assert_bits_equal(self.model.weight, before)


class DecoderCompatibilityTests(unittest.TestCase):
    def test_completion_preserves_historical_decoder_ast(self):
        # Frozen completion AST from oracle commit
        # 7af0eeee7e613c0e35ecb435be16fbe744f5067c:rwsp/replay.py.
        # Normalize exactly the reviewed loader injection; every decoding statement
        # must otherwise remain identical. No git executable or model load is used.
        node = ast.parse(inspect.getsource(replay.completion)).body[0]
        self.assertEqual([arg.arg for arg in node.args.kwonlyargs], ['target_loader'])
        self.assertEqual(ast.dump(node.args.kw_defaults[0]), "Name(id='load_target', ctx=Load())")
        node.args.kwonlyargs = []
        node.args.kw_defaults = []
        injected = [item for item in ast.walk(node)
                    if isinstance(item, ast.Name) and item.id == 'target_loader']
        self.assertEqual(len(injected), 1)
        injected[0].id = 'load_target'
        # Python 3.12 added empty type_params to FunctionDef AST nodes.
        # Remove that schema-only field so Python 3.11+ compare the same code.
        for item in ast.walk(node):
            if 'type_params' in item._fields:
                self.assertFalse(item.type_params)
                item._fields = tuple(field for field in item._fields if field != 'type_params')
        normalized = hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
        self.assertEqual(normalized, 'b83092bb6c2f556d82fa46cd8e8dff9ed6b2268d31dca7a470d21fe9e1d4e5a7')
