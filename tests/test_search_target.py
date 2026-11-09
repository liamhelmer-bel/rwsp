"""Small tensor contracts only: never load the target or a tokenizer."""
import copy
import hashlib
from pathlib import Path
import tempfile
import types
import unittest

try:
    import torch
    from safetensors.torch import save
except ImportError:
    torch = None

from rwsp.search_target import (ADAPTER_COMPUTATION, TargetRuntime, adapter_tensors,
    checksum_parameters, choose_label, install_adapters, load_adapter, make_lora,
    read_reward, save_adapter, validate_adapter_bytes)


@unittest.skipIf(torch is None, 'requires torch in isolated Phase 3 runtime')
class SearchTargetTests(unittest.TestCase):
    def tiny(self):
        model = torch.nn.Module()
        model.layer = torch.nn.Module()
        model.layer.one = torch.nn.Linear(3, 2, bias=False, dtype=torch.bfloat16)
        model.layer.two = torch.nn.Linear(2, 3, bias=False, dtype=torch.bfloat16)
        adapters = install_adapters(model, ('layer.one.weight', 'layer.two.weight'))
        return model, adapters

    def test_fp32_adapter_dtype_and_bf16_add_order(self):
        linear = torch.nn.Linear(3, 2, bias=False, dtype=torch.bfloat16)
        module = make_lora(linear)
        inputs = torch.tensor([[1.1, 2.2, 3.3]], dtype=torch.bfloat16)
        with torch.no_grad():
            module.lora_a.fill_(.123456)
            module.lora_b.fill_(.654321)
        actual = module(inputs)
        expected = linear(inputs) + torch.nn.functional.linear(torch.nn.functional.linear(inputs.float(), module.lora_a), module.lora_b).to(torch.bfloat16)
        self.assertEqual(module.lora_a.dtype, torch.float32)
        self.assertEqual(actual.dtype, torch.bfloat16)
        self.assertTrue(torch.equal(actual, expected))

    def test_optimizer_excludes_base_and_base_stays_exact(self):
        model, adapters = self.tiny()
        before = checksum_parameters(model)
        params = [p for p in model.parameters() if p.requires_grad]
        self.assertEqual(len(params), 4)
        optimizer = torch.optim.AdamW(params, lr=.001, weight_decay=0)
        value = adapters['layer.one.weight'](torch.ones(2, 3, dtype=torch.bfloat16)).float().sum()
        value.backward()
        optimizer.step()
        self.assertEqual(checksum_parameters(model), before)
        self.assertTrue(torch.count_nonzero(adapters['layer.one.weight'].lora_b) > 0)
        self.assertFalse(adapters['layer.one.weight'].base.weight.requires_grad)

    def test_adapter_roundtrip_and_strict_ingress(self):
        model, adapters = self.tiny()
        hashes = {'layer.one.weight': 'a' * 64, 'layer.two.weight': 'b' * 64}
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / 'adapter'
            reference = save_adapter(directory, adapters, hashes)
            expected = adapter_tensors(adapters)
            with torch.no_grad():
                adapters['layer.one.weight'].lora_b.fill_(99)
            load_adapter(directory, adapters, hashes, reference['sha256'])
            self.assertTrue(all(torch.equal(value, adapter_tensors(adapters)[name]) for name, value in expected.items()))
            import json
            metadata = json.loads((directory / 'manifest.json').read_text())
            for mutate in (lambda m: m.update(rank=8), lambda m: m.update(alpha=True),
                           lambda m: m.update(extra='bad'), lambda m: m.update(base_hashes={}),
                           lambda m: m.update(computation='unregistered')):
                bad = copy.deepcopy(metadata)
                mutate(bad)
                with self.assertRaises(ValueError):
                    validate_adapter_bytes((directory / 'adapter.safetensors').read_bytes(), bad, adapters, hashes)
            for transform in (lambda values: {**values, 'extra': torch.ones(1)},
                              lambda values: {key: value.double() for key, value in values.items()},
                              lambda values: {key: value.flatten() for key, value in values.items()},
                              lambda values: {key: torch.full_like(value, float('nan')) for key, value in values.items()}):
                payload = save(transform(expected))
                bad = {**metadata, 'payload_sha256': hashlib.sha256(payload).hexdigest()}
                with self.assertRaises(ValueError):
                    validate_adapter_bytes(payload, bad, adapters, hashes)

    def test_stable_first_label_ties_and_nonfinite_refusal(self):
        self.assertEqual(choose_label(torch.tensor([1., 1., 0.]))[:2], ('A', True))
        self.assertEqual(choose_label(torch.tensor([0., 1., 1.]))[:2], ('B', True))
        self.assertEqual(choose_label(torch.tensor([1., 1., 1.]), (0, 0, 1))[:2], ('C', False))
        for logits, bias in (([float('nan'), 0, 1], [0, 0, 0]), ([1, 2], [0, 0, 0]), ([1, 2, 3], [float('inf'), 0, 0])):
            with self.assertRaises(ValueError):
                choose_label(torch.tensor(logits), bias)

    def test_reward_training_boundary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for split in ('held_out', 'final'):
                path = root / (split + '.jsonl')
                path.write_text('{"id":"x","input":"a","answer":"A"}\n')
                with self.assertRaises(ValueError):
                    read_reward(path)
            path = root / 'reward.jsonl'
            path.write_text('{"id":"x","input":"a","answer":"A"}\n')
            self.assertEqual(len(read_reward(path)), 1)
            path.write_text('{"id":"x","input":"a","answer":"D"}\n')
            with self.assertRaises(ValueError):
                read_reward(path)

    def test_restore_base_and_lora_between_candidates(self):
        model, adapters = self.tiny()
        runtime = TargetRuntime.__new__(TargetRuntime)
        runtime.model, runtime.adapters, runtime.device = model, adapters, 'cpu'
        runtime.original = {name: module.base.weight.detach().clone() for name, module in adapters.items()}
        runtime.initial_adapters = {name: tensor.clone() for name, tensor in adapter_tensors(adapters).items()}
        with torch.no_grad():
            for module in adapters.values():
                module.base.weight.zero_()
                module.lora_a.zero_()
                module.lora_b.fill_(3)
        runtime.candidate({'kind': 'base'})
        self.assertTrue(all(torch.equal(module.base.weight, runtime.original[name]) for name, module in adapters.items()))
        self.assertTrue(all(torch.equal(value, runtime.initial_adapters[name]) for name, value in adapter_tensors(adapters).items()))

    def test_geometric_checkpoints_are_sequential_and_budget_bounded(self):
        runtime = TargetRuntime.__new__(TargetRuntime)
        runtime.training = {'step': 1}
        for target in (1, 3, 8, 1024, True):
            with self.assertRaises(ValueError):
                runtime.train_until({'target_step': target, 'max_seconds': 10, 'max_cpu_seconds': 10})
        runtime.training = {'step': 1, 'durations': [10.]}
        result = runtime.train_until({'target_step': 2, 'max_seconds': 1, 'max_cpu_seconds': 10})
        self.assertEqual(result['status'], 'budget_exhausted')
        self.assertIsNone(result['checkpoint'])


if __name__ == '__main__':
    unittest.main()
