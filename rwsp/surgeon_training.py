"""Tiny policy and trusted reward bridge. No generated executable output."""
import hashlib
import math
import resource
from dataclasses import asdict
from pathlib import Path
import torch
from torch import nn
from safetensors.torch import save
from .targets import TargetSpec, TensorSpec, canonical_json, tensor_sha256, validate_patch_bytes
from .verifier import verify_synthetic


def parameter_hashes(model):
    return {name: hashlib.sha256(value.detach().cpu().contiguous().numpy().astype('<f4').tobytes()).hexdigest()
            for name, value in sorted(model.named_parameters())}


class TinyPolicy(nn.Module):
    def __init__(self):
        super().__init__()
        self.embedding = nn.Embedding(8, 8)
        self.gru = nn.GRU(8, 8, batch_first=True)
        self.head = nn.Linear(8, 3)

    def forward(self, contexts):
        output, _ = self.gru(self.embedding(contexts))
        return self.head(output[:, -1])

    def greedy(self, contexts):
        logits = self(contexts)
        # nonzero returns indices in ascending order: explicitly choose lowest tie.
        return torch.stack([torch.nonzero(row == row.max())[0, 0] for row in logits])


def initialize(model, offset=0):
    index = offset
    with torch.no_grad():
        for _, parameter in sorted(model.named_parameters()):
            values = ((torch.arange(index, index + parameter.numel()) % 17) - 8).float() / 64
            parameter.copy_(values.reshape(parameter.shape))
            index += parameter.numel()
    return model


def sft_loss(logits, actions):
    return torch.nn.functional.cross_entropy(logits, actions)


def group_advantages(rewards):
    if rewards.ndim != 2 or not torch.isfinite(rewards).all():
        raise ValueError('invalid grouped rewards')
    std = rewards.std(dim=1, correction=0, keepdim=True)
    if (std <= 1e-9).any():
        raise ValueError('zero variance group: no resampling permitted')
    return ((rewards - rewards.mean(dim=1, keepdim=True)) / (std + 1e-6)).detach()


def grpo_loss(logits, actions, old_log_probabilities, reference_logits, advantages, mask):
    if mask.dtype != torch.bool or mask.shape != actions.shape or not mask.any():
        raise ValueError('invalid token mask')
    if logits.shape[:-1] != actions.shape or reference_logits.shape != logits.shape:
        raise ValueError('incompatible policy shapes')
    logp = logits.log_softmax(-1)
    selected = logp.gather(-1, actions.unsqueeze(-1)).squeeze(-1)
    ratio = (selected - old_log_probabilities.detach()).exp()
    objective = torch.minimum(ratio * advantages.detach(), ratio.clamp(.8, 1.2) * advantages.detach())
    ref = reference_logits.detach().log_softmax(-1)
    kl = (logp.exp() * (logp - ref)).sum(-1)
    return (-objective + .01 * kl)[mask].mean(), kl[mask].mean()


class VerifierRewardBridge:
    """Trusted adapter: accepts action ID and anchor scale, never model scores/code."""
    def __init__(self, verifier=verify_synthetic, launcher_threads=4):
        self.base = {'W': torch.eye(3, dtype=torch.bfloat16)}
        checkpoint = hashlib.sha256(canonical_json({'W': tensor_sha256(self.base['W'])})).hexdigest()
        self.target = TargetSpec(checkpoint, (TensorSpec('W', (3, 3), tensor_sha256(self.base['W'])),), 4096, 1.)
        self.verifier = verifier
        self.launcher_threads = launcher_threads
        self.accounting = []

    def evaluate(self, action, scale):
        if type(action) is not int or action not in (0, 1, 2):
            raise ValueError('invalid action')
        if type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0:
            raise ValueError('invalid anchor scale')
        candidate = self.base['W'].clone()
        candidate[0, 0] = (1.125, 1.25, 1.5)[action]
        payload = save({'W': candidate})
        envelope = canonical_json({'schema_version': 1, 'base_checkpoint_sha256': self.target.checkpoint_sha256,
                                   'payload_sha256': hashlib.sha256(payload).hexdigest()})
        patch = validate_patch_bytes(envelope, payload, self.target, self.base)
        inputs = (scale * torch.eye(3)).reshape(1, 3, 3)
        mask = torch.tensor([[True, True, False]])
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        try:
            evidence = self.verifier(self.target, patch, self.base, inputs, mask, 'W')
        finally:
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            self.accounting.append({'children_cpu_seconds': after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime,
                                    'measurement': 'reaped RUSAGE_CHILDREN delta', 'launcher_threads': self.launcher_threads, 'verifier_torch_threads': 1,
                                    'verifier_openblas_threads': None, 'verifier_openblas_note': 'scoped relay supplies OPENBLAS_NUM_THREADS=1; native-library threads unmeasured' if self.launcher_threads == 1 else 'default launcher does not propagate OPENBLAS_NUM_THREADS; native-library thread count unmeasured',
                                    'inner_verifier_launcher_threads': self.launcher_threads})
        expected = {'status': 'ok', 'kind': 'synthetic_linear_anchors', 'payload_sha256': patch.payload_sha256,
                    'target_sha256': self.target.sha256, 'anchor_sha256': hashlib.sha256(save({'inputs': inputs, 'mask': mask})).hexdigest(),
                    'base_payload_sha256': hashlib.sha256(save(self.base)).hexdigest(), 'unmasked_positions': 2,
                    'changed_tensors': patch.changed_tensors, 'changed_entries': patch.changed_entries,
                    'changes': [asdict(change) for change in patch.changes]}
        if not isinstance(evidence, dict) or any(evidence.get(key) != value for key, value in expected.items()):
            raise ValueError('verifier status or identity mismatch')
        if evidence.get('process_group_cleanup_denied') or evidence.get('process_reap_unconfirmed'):
            raise ValueError('verifier cleanup incomplete')
        kl = evidence.get('mean_token_kl_base_candidate')
        if type(kl) not in (int, float) or not math.isfinite(kl) or kl < 0:
            raise ValueError('invalid verifier KL')
        return -kl, patch, evidence
