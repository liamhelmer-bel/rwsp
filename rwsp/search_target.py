"""Trusted resident Phase 3 target worker; data-only candidates, no generated code.

The parent owns protocol verification, process limits, wall deadlines and final access.
This module never discovers a dataset: training accepts only a reward-named path.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import resource
import sys
import time

from rwsp.replay_patch import P50C_NAMES
from rwsp.targets import canonical_json, read_regular, strict_json, tensor_sha256

MODEL_REVISION = '2fc06364715b967f1860aea9cf38778875588b17'
LABEL_IDS = (32, 33, 34)
TEMPLATES = (
    'Compare the sums. Answer only A if the left sum is greater, B if the right sum is greater, or C if equal.\n{input}',
    'Which sum is larger? Output A for left, B for right, C for equal.\n{input}',
)
ADAPTER_COMPUTATION = 'BF16 base linear; FP32 linear(linear(x.float(), A), B) * alpha/rank; delta cast BF16 before BF16 addition'
MAX_ADAPTER_BYTES = 2 * 1024 * 1024


def runtime_identity(job):
    """Verify the resident runtime without spawning forbidden subprocesses."""
    from importlib.metadata import distributions
    import re
    import tomllib
    from rwsp.provenance import digest
    lock = Path(job['runtime_lock'])
    if digest(lock) != job['runtime_lock_sha256'] or Path(sys.prefix).resolve() != Path(job['runtime_venv']).resolve():
        raise ValueError('worker runtime lock/prefix changed')
    normalize = lambda name: re.sub(r'[-_.]+', '-', name).lower()
    locked = tomllib.loads(lock.read_text())['package']
    installed = {normalize(dist.metadata['Name']):dist.version for dist in distributions()}
    for name, version in installed.items():
        allowed = {item['version'] for item in locked if normalize(item['name']) == name}
        if version not in allowed and not (not allowed and name in {'pip','setuptools','wheel'}):
            raise ValueError('worker installed distribution differs from lock')
    if not {'torch','transformers','tokenizers','safetensors','numpy','jinja2','huggingface-hub'} <= installed.keys():
        raise ValueError('worker required runtime distribution missing')
    return {'installed_versions':installed,'python':sys.version,'executable':sys.executable,
            'runtime_lock_sha256':job['runtime_lock_sha256'],'runtime_venv':str(sys.prefix)}


def force_reference_kernels():
    """Unwrap hub-dispatch decorators; use the pinned torch source on both devices."""
    from transformers.models.qwen3_5 import modeling_qwen3_5 as implementation
    names = ('causal_conv1d_fn', 'causal_conv1d_update', 'torch_chunk_gated_delta_rule', 'torch_recurrent_gated_delta_rule')
    for name in names:
        reference = inspect.unwrap(getattr(implementation, name))
        if reference.__module__ != implementation.__name__ or reference.__name__ != name:
            raise ValueError('reference kernel identity mismatch')
        setattr(implementation, name, reference)


def checksum_parameters(model) -> str:
    """Stream exact frozen parameter bytes, excluding separately installed adapters."""
    digest = hashlib.sha256()
    for name, parameter in model.named_parameters():
        if name.endswith(('.lora_a', '.lora_b')):
            continue
        digest.update(name.encode())
        digest.update(str(tuple(parameter.shape)).encode())
        flat = parameter.detach().reshape(-1)
        for start in range(0, flat.numel(), 1024 * 1024):
            digest.update(flat[start:start + 1024 * 1024].cpu().contiguous().view(__import__('torch').uint8).numpy().tobytes())
    return digest.hexdigest()


def make_lora(linear, rank: int = 4, alpha: int = 4):
    """Wrap one frozen linear with explicitly FP32 low-rank parameters."""
    import torch
    from torch import nn
    from torch.nn import functional as F

    class AdapterLinear(nn.Module):
        def __init__(self):
            super().__init__()
            self.base = linear
            self.base.requires_grad_(False)
            self.lora_a = nn.Parameter(torch.empty(rank, linear.in_features, device=linear.weight.device, dtype=torch.float32))
            self.lora_b = nn.Parameter(torch.zeros(linear.out_features, rank, device=linear.weight.device, dtype=torch.float32))
            nn.init.kaiming_uniform_(self.lora_a, a=math.sqrt(5))
            self.scale = alpha / rank

        def forward(self, inputs):
            original = self.base(inputs)
            delta = F.linear(F.linear(inputs.float(), self.lora_a), self.lora_b) * self.scale
            return original + delta.to(original.dtype)

    if rank != 4 or alpha != 4:
        raise ValueError('only preregistered rank/alpha 4 supported')
    return AdapterLinear()


def install_adapters(model, names=P50C_NAMES) -> dict:
    """Freeze every base parameter; only the two allowlisted adapters can train."""
    model.requires_grad_(False)
    adapters = {}
    for name in names:
        module_path = name.removesuffix('.weight')
        parent_path, leaf = module_path.rsplit('.', 1)
        parent = model.get_submodule(parent_path)
        wrapped = make_lora(getattr(parent, leaf))
        setattr(parent, leaf, wrapped)
        adapters[name] = wrapped
    return adapters


def base_tensors(adapters) -> dict:
    return {name: module.base.weight for name, module in adapters.items()}


def adapter_tensors(adapters) -> dict:
    return {name + suffix: getattr(module, attribute).detach().cpu().contiguous()
            for name, module in adapters.items()
            for suffix, attribute in (('.A', 'lora_a'), ('.B', 'lora_b'))}


def validate_adapter_bytes(payload: bytes, metadata: dict, adapters, base_hashes: dict) -> dict:
    import torch
    from safetensors.torch import load
    required = {'schema_version', 'representation', 'model_revision', 'base_hashes', 'payload_sha256', 'rank', 'alpha', 'computation'}
    if set(metadata) != required or type(metadata['schema_version']) is not int or metadata['schema_version'] != 1:
        raise ValueError('adapter metadata schema mismatch')
    if (metadata['representation'] != 'fp32-lora-v1' or metadata['model_revision'] != MODEL_REVISION
            or metadata['base_hashes'] != base_hashes or type(metadata['rank']) is not int or metadata['rank'] != 4
            or type(metadata['alpha']) is not int or metadata['alpha'] != 4
            or metadata['computation'] != ADAPTER_COMPUTATION):
        raise ValueError('adapter identity mismatch')
    if len(payload) > MAX_ADAPTER_BYTES or hashlib.sha256(payload).hexdigest() != metadata['payload_sha256']:
        raise ValueError('adapter bytes/hash mismatch')
    tensors = load(payload)
    expected = adapter_tensors(adapters)
    if set(tensors) != set(expected):
        raise ValueError('adapter tensor allowlist mismatch')
    for name, tensor in tensors.items():
        if tensor.dtype != torch.float32 or tensor.shape != expected[name].shape or not torch.isfinite(tensor).all():
            raise ValueError('adapter tensor dtype/shape/finiteness mismatch')
    return tensors


def save_adapter(directory: Path, adapters, base_hashes: dict) -> dict:
    from safetensors.torch import save
    directory.mkdir(parents=True, exist_ok=False)
    payload = save(adapter_tensors(adapters))
    metadata = {'schema_version': 1, 'representation': 'fp32-lora-v1', 'model_revision': MODEL_REVISION,
                'base_hashes': base_hashes, 'payload_sha256': hashlib.sha256(payload).hexdigest(),
                'rank': 4, 'alpha': 4, 'computation': ADAPTER_COMPUTATION}
    validate_adapter_bytes(payload, metadata, adapters, base_hashes)
    (directory / 'adapter.safetensors').write_bytes(payload)
    (directory / 'manifest.json').write_bytes(canonical_json(metadata))
    return {'kind': 'lora', 'path': str(directory), 'sha256': metadata['payload_sha256']}


def load_adapter(directory: Path, adapters, base_hashes: dict, expected_hash: str):
    payload = read_regular(directory / 'adapter.safetensors', MAX_ADAPTER_BYTES)
    metadata = strict_json(read_regular(directory / 'manifest.json', 65536))
    if hashlib.sha256(payload).hexdigest() != expected_hash:
        raise ValueError('controller adapter digest mismatch')
    tensors = validate_adapter_bytes(payload, metadata, adapters, base_hashes)
    import torch
    with torch.no_grad():
        for name, module in adapters.items():
            module.lora_a.copy_(tensors[name + '.A'])
            module.lora_b.copy_(tensors[name + '.B'])


def read_reward(path: Path) -> list[dict]:
    if path.name != 'reward.jsonl':
        raise ValueError('training accepts reward.jsonl only')
    rows = [strict_json(line) for line in read_regular(path, 1024 * 1024).splitlines()]
    if not rows or any(set(row) != {'id', 'input', 'answer'} or row['answer'] not in ('A', 'B', 'C') for row in rows):
        raise ValueError('invalid reward rows')
    return rows


def choose_label(logits, bias=(0., 0., 0.)) -> tuple[str, bool, list]:
    import torch
    if len(bias) != 3 or any(not math.isfinite(float(value)) for value in bias):
        raise ValueError('invalid label bias')
    scores = logits.detach().float().cpu().reshape(-1)
    if scores.numel() != 3 or not torch.isfinite(scores).all():
        raise ValueError('expected three finite label logits')
    scores = scores + torch.tensor(bias, dtype=torch.float32)
    winner = int(scores.argmax())
    return 'ABC'[winner], bool((scores == scores.max()).sum() > 1), scores.tolist()


class TargetRuntime:
    """One prepared resident target; restore exact base before every candidate."""

    def __init__(self, job: dict):
        os.environ['USE_HUB_KERNELS'] = 'NO'
        self.runtime_pin = runtime_identity(job)
        import torch
        from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
        force_reference_kernels()
        if job['device'] not in ('cpu', 'cuda'):
            raise ValueError('device must be cpu or cuda (ROCm uses cuda API)')
        if not 1 <= job['cpu_threads'] <= 32:
            raise ValueError('invalid CPU threads')
        torch.set_num_threads(job['cpu_threads'])
        torch.manual_seed(0)
        self.device = job['device']
        if self.device == 'cuda' and not (torch.cuda.is_available() and torch.version.hip):
            raise ValueError('ROCm GPU unavailable')
        free = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))) * 1024
        if free < (32 if self.device == 'cuda' else 8) * 2**30:
            raise ValueError('free-memory floor not met')
        target = Path(job['target_path'])
        self.tokenizer = AutoTokenizer.from_pretrained(target, local_files_only=True, trust_remote_code=False)
        if tuple(self.tokenizer.encode(letter, add_special_tokens=False)[0] for letter in 'ABC') != LABEL_IDS or any(len(self.tokenizer.encode(letter, add_special_tokens=False)) != 1 for letter in 'ABC'):
            raise ValueError('label tokenizer IDs differ')
        self.model = Qwen3_5ForConditionalGeneration.from_pretrained(target, dtype=torch.bfloat16,
            local_files_only=True, trust_remote_code=False, attn_implementation='eager').to(self.device).eval()
        self.adapters = install_adapters(self.model)
        self.original = {name: tensor.detach().clone() for name, tensor in base_tensors(self.adapters).items()}
        if any(tensor.dtype != torch.bfloat16 or tuple(tensor.shape) != (1024, 3584) for tensor in self.original.values()):
            raise ValueError('loaded target tensor dtype/shape differs')
        self.base_hashes = {name: tensor_sha256(tensor) for name, tensor in self.original.items()}
        if self.base_hashes != job['expected_base_hashes']:
            raise ValueError('loaded target base hash mismatch')
        self.initial_adapters = {key: value.clone() for key, value in adapter_tensors(self.adapters).items()}
        from rwsp.targets import TargetSpec, TensorSpec
        if 'target_spec' in job:
            from rwsp.integration import target_from_spec
            self.target_spec = target_from_spec(job['target_spec'])
            if {item.name: item.base_sha256 for item in self.target_spec.tensors} != self.base_hashes:
                raise ValueError('target specification base hashes differ')
        else:
            self.target_spec = TargetSpec(job['checkpoint_sha256'], tuple(TensorSpec(name, tuple(tensor.shape), self.base_hashes[name]) for name, tensor in self.original.items()))
        self.base_checksum = checksum_parameters(self.model)
        self.training = None
        self.sync()

    def sync(self):
        if self.device == 'cuda':
            __import__('torch').cuda.synchronize()

    def restore(self):
        import torch
        with torch.no_grad():
            for name, module in self.adapters.items():
                module.base.weight.copy_(self.original[name])
                module.lora_a.copy_(self.initial_adapters[name + '.A'])
                module.lora_b.zero_()
        self.model.eval()
        self.sync()

    def candidate(self, candidate: dict):
        self.restore()
        kind = candidate['kind']
        if kind == 'base':
            if set(candidate) != {'kind'}:
                raise ValueError('unexpected base candidate fields')
        elif kind == 'lora':
            load_adapter(Path(candidate['path']), self.adapters, self.base_hashes, candidate['sha256'])
        elif kind == 'patch':
            self.apply_patch(candidate)
        else:
            raise ValueError('unsupported candidate representation')

    def apply_patch(self, candidate):
        import torch
        from rwsp.targets import validate_patch
        validated = validate_patch(Path(candidate['envelope_path']), Path(candidate['path']), self.target_spec, self.original)
        if validated.payload_sha256 != candidate['sha256']:
            raise ValueError('replacement digest mismatch')
        with torch.no_grad():
            for name, tensor in validated.tensors().items():
                self.adapters[name].base.weight.copy_(tensor)

    def compile(self, job: dict) -> dict:
        from rwsp.search_messages import compile_recipe
        from rwsp.registry import Registry
        if self.device != 'cpu':
            raise ValueError('recipe compilation requires CPU backend')
        self.restore()
        try:
            patch = compile_recipe(job['recipe'], self.target_spec, self.original)
        except ValueError as error:
            if str(error) in ('no-op replacement refused', 'replacement exceeds relative Frobenius policy',
                              'nonfinite replacement'):
                return {'status':'ok','rejected':str(error),'candidate':None,'real_edit':False}
            raise
        registry = Registry(Path(job['output_dir']) / 'registry')
        object_id = registry.store(patch)
        directory = registry.objects / object_id
        return {'status': 'ok', 'candidate': {'kind': 'patch', 'path': str(directory / 'payload.safetensors'),
                'sha256': patch.payload_sha256, 'envelope_path': str(directory / 'envelope.json')},
                'real_edit': True, 'changed_entries': patch.changed_entries, 'registry_object_id': object_id}

    def inputs(self, text: str, template: int):
        if type(template) is not int or template not in (0, 1) or not isinstance(text, str) or len(text) > 4096:
            raise ValueError('invalid prompt/template')
        encoded = self.tokenizer.apply_chat_template([{'role': 'user', 'content': TEMPLATES[template].format(input=text)}],
            tokenize=True, add_generation_prompt=True, enable_thinking=False, return_tensors='pt', return_dict=True)
        if encoded['input_ids'].shape[-1] > 512:
            raise ValueError('prompt token cap exceeded')
        return {key: value.to(self.device) for key, value in encoded.items()}

    def logits(self, text: str, template: int = 0):
        outputs = self.model(**self.inputs(text, template), use_cache=False, logits_to_keep=1)
        return outputs.logits[0, -1, list(LABEL_IDS)].float()

    def score(self, job: dict) -> dict:
        import torch
        if self.device != 'cpu':
            raise ValueError('trusted scoring requires common CPU backend')
        self.candidate(job.get('candidate', {'kind': 'base'}))
        records = []
        with torch.inference_mode():
            for row in job['rows']:
                predicted, tied, logits = choose_label(self.logits(row['input'], job.get('template', 0)), job.get('bias', (0., 0., 0.)))
                records.append({'id': row['id'], 'prediction': predicted, 'logits': logits, 'tied': tied})
        return {'status': 'ok', 'records': records, 'ties': sum(row['tied'] for row in records), 'computation': ADAPTER_COMPUTATION}

    def train_start(self, job: dict) -> dict:
        import torch
        self.restore()
        rows = read_reward(Path(job['reward_path']))
        if job.get('smoke', False):
            rows = rows[:4]
        parameters = [p for p in self.model.parameters() if p.requires_grad]
        if len(parameters) != 4:
            raise ValueError('unexpected trainable base parameter')
        self.training = {'rows': rows, 'parameters': parameters, 'step': 0,
                         'optimizer': torch.optim.AdamW(parameters, lr=.001, weight_decay=0),
                         'order': torch.randperm(len(rows), generator=torch.Generator().manual_seed(0)).tolist(),
                         'losses': [], 'durations': [], 'output_dir': Path(job['output_dir'])}
        self.model.train()
        return {'status': 'ok', 'steps': 0}

    def training_step(self):
        import torch
        from torch.nn import functional as F
        state = self.training
        state['optimizer'].zero_grad(set_to_none=True)
        batch = [state['rows'][state['order'][(state['step'] * 2 + offset) % len(state['rows'])]] for offset in range(2)]
        losses = [F.cross_entropy(self.logits(row['input']).reshape(1, 3),
                  torch.tensor(['ABC'.index(row['answer'])], device=self.device)) for row in batch]
        loss = sum(losses) / 2
        if not torch.isfinite(loss):
            raise ValueError('nonfinite training loss')
        loss.backward()
        if not all(p.grad is not None and torch.isfinite(p.grad).all() for p in state['parameters']):
            raise ValueError('missing/nonfinite adapter gradient')
        state['optimizer'].step()
        self.sync()
        state['step'] += 1
        state['losses'].append(float(loss.detach()))

    def train_until(self, job: dict) -> dict:
        if self.training is None:
            raise ValueError('train_start required')
        target = job['target_step']
        if type(target) is not int or not 1 <= target <= 512 or target & (target - 1):
            raise ValueError('checkpoint must be geometric and at most 512 steps')
        state = self.training
        if target != (1 if state['step'] == 0 else state['step'] * 2):
            raise ValueError('checkpoints must advance in fixed geometric order')
        max_seconds, max_cpu = float(job['max_seconds']), float(job['max_cpu_seconds'])
        if not 0 < max_seconds <= 120 or not 0 < max_cpu <= 1200:
            raise ValueError('invalid training budget')
        started, cpu_started = time.monotonic(), time.process_time()
        while state['step'] < target:
            reserve = max(state['durations'], default=0.)
            if state['step'] and (time.monotonic() - started + reserve + 2 >= max_seconds
                                 or time.process_time() - cpu_started + reserve * __import__('torch').get_num_threads() + 2 >= max_cpu):
                return {'status': 'budget_exhausted', 'steps': state['step'], 'checkpoint': None}
            tick = time.monotonic()
            self.training_step()
            state['durations'].append(time.monotonic() - tick)
        reference = save_adapter(state['output_dir'] / f'step-{target}', self.adapters, self.base_hashes)
        return {'status': 'ok', 'steps': state['step'], 'candidate': reference,
                'losses': state['losses'], 'elapsed_seconds': time.monotonic() - started,
                'cpu_seconds': time.process_time() - cpu_started}

    def smoke(self, job: dict) -> dict:
        import torch
        self.train_start({**job, 'smoke': True})
        result = self.train_until({**job, 'target_step': 1})
        tensors = adapter_tensors(self.adapters)
        if not any(not torch.equal(tensors[name], self.initial_adapters[name]) for name in tensors):
            raise ValueError('no adapter update')
        if checksum_parameters(self.model) != self.base_checksum:
            raise ValueError('frozen base changed')
        self.restore()
        reference = result['candidate']
        load_adapter(Path(reference['path']), self.adapters, self.base_hashes, reference['sha256'])
        if any(not torch.equal(tensors[name], adapter_tensors(self.adapters)[name]) for name in tensors):
            raise ValueError('adapter roundtrip mismatch')
        self.restore()
        self.training = None
        return {**result, 'gradient_finite': True, 'adapter_updated': True,
                'base_unchanged': True, 'adapter_roundtrip': True}

    def telemetry(self, job: dict) -> dict:
        import torch
        if self.device != 'cpu':
            raise ValueError('telemetry requires CPU backend')
        rows = read_reward(Path(job['reward_path']))
        self.restore()
        totals, counts, handles = {}, {}, []
        def hook_for(name):
            def collect(module, args):
                inputs = args[0].detach().float().reshape(-1, args[0].shape[-1])
                totals[name] = totals.get(name, 0) + inputs.abs().sum(0).cpu()
                counts[name] = counts.get(name, 0) + inputs.shape[0]
            return collect
        try:
            for name, module in self.adapters.items():
                handles.append(module.register_forward_pre_hook(hook_for(name)))
            with torch.inference_mode():
                for row in rows:
                    self.logits(row['input'])
        finally:
            for handle in handles:
                handle.remove()
        return {'status': 'ok', 'columns': {name: torch.argsort(value / counts[name], descending=True, stable=True)[:8].tolist() for name, value in totals.items()}}

    def dispatch(self, job: dict) -> dict:
        action = job['action']
        if action == 'score':
            result = self.score(job)
        elif action == 'train_start':
            result = self.train_start(job)
        elif action == 'train_until':
            result = self.train_until(job)
        elif action == 'smoke':
            result = self.smoke(job)
        elif action == 'telemetry':
            result = self.telemetry(job)
        elif action == 'compile':
            result = self.compile(job)
        elif action == 'warmup':
            import torch
            self.restore()
            with torch.inference_mode():
                self.logits(read_reward(Path(job['reward_path']))[0]['input'])
            result = {'status': 'ok', 'warmup': 'one reward input; no update or reported logits'}
        elif action == 'restore':
            self.restore()
            result = {'status': 'ok'}
        else:
            raise ValueError('unknown target worker action')
        self.sync()
        return {**result, 'process_cpu_seconds': time.process_time()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', action='store_true', required=True)
    parser.parse_args(argv)
    runtime = None
    for line in sys.stdin.buffer:
        try:
            if len(line) > 1024 * 1024:
                raise ValueError('worker request exceeds cap')
            job = strict_json(line)
            if 'max_cpu_seconds' in job:
                remaining = float(job['max_cpu_seconds'])
                if not math.isfinite(remaining) or remaining <= 0:
                    raise ValueError('invalid remaining CPU budget')
                current = resource.getrusage(resource.RUSAGE_SELF)
                soft, hard = resource.getrlimit(resource.RLIMIT_CPU)
                limit = math.ceil(current.ru_utime + current.ru_stime + remaining - 1.)
                if soft != resource.RLIM_INFINITY:
                    limit = min(limit, soft)
                if hard != resource.RLIM_INFINITY:
                    limit = min(limit, hard)
                resource.setrlimit(resource.RLIMIT_CPU, (limit, hard))
            if job['action'] == 'close':
                if runtime is not None:
                    runtime.sync()
                print(json.dumps({'status': 'closed'}), flush=True)
                return
            if job['action'] == 'init':
                if runtime is not None:
                    raise ValueError('already prepared')
                runtime = TargetRuntime(job)
                result = {'status': 'ready', 'base_hashes': runtime.base_hashes, 'base_checksum': runtime.base_checksum,
                          'runtime':runtime.runtime_pin,'reference_dispatch':'unwrapped pinned torch conv/chunk/recurrent; hub kernels disabled',
                          'process_cpu_seconds': time.process_time()}
            else:
                if runtime is None:
                    raise ValueError('target not prepared')
                result = runtime.dispatch(job)
            print(json.dumps(result, allow_nan=False), flush=True)
        except Exception as error:
            print(json.dumps({'status': 'error', 'error_type': type(error).__name__, 'error': str(error)[:2000]}), flush=True)
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
