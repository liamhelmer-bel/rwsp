"""Trusted local diagnostic worker; fixed conditions, no training or tools."""
import hashlib
import json
import sys

from .search_target import TargetRuntime, TEMPLATES, choose_label
from .targets import canonical_json, strict_json

CYCLIC = 'Compare the sums. Answer only B if the left sum is greater, C if the right sum is greater, or A if equal.\n{input}'
MAPS = {'original': 'ABC', 'alternate': 'ABC', 'cyclic': 'CAB', 'prefill': 'ABC'}
ANCHORS = ['sum-025-033-v1', 'sum-025-033-v0', 'sum-026-026-v0']


def rendered_inputs(runtime, text, condition):
    """Whole-text tokenization deliberately preserves prefill boundary behavior."""
    if condition not in MAPS:
        raise ValueError('unregistered diagnostic condition')
    template = CYCLIC if condition == 'cyclic' else TEMPLATES[condition == 'alternate']
    rendered = runtime.tokenizer.apply_chat_template(
        [{'role': 'user', 'content': template.format(input=text)}], tokenize=False,
        add_generation_prompt=True, enable_thinking=False)
    if condition == 'prefill':
        rendered += 'Answer: '
    encoded = runtime.tokenizer(rendered, add_special_tokens=False, return_tensors='pt')
    if encoded['input_ids'].shape[-1] > 512:
        raise ValueError('prompt token cap exceeded')
    return rendered, {k: v.to(runtime.device) for k, v in encoded.items()}


def compare_reference(production, reference, tolerance):
    """Prediction agreement is required even when logits differ within tolerance."""
    import torch
    if production.numel() != 3 or reference.numel() != 3:
        raise ValueError('reference logit shape')
    if not torch.isfinite(production).all() or not torch.isfinite(reference).all():
        raise ValueError('nonfinite reference logits')
    difference = float((production.float() - reference.float()).abs().max())
    agrees = int(production.argmax()) == int(reference.argmax())
    return {'maximum_absolute_difference': difference, 'prediction_agrees': agrees,
            'passed': difference <= tolerance and agrees}


def token_audit(runtime, rendered, encoded):
    ids = encoded['input_ids'][0].tolist()
    return {'prompt_sha256': hashlib.sha256(rendered.encode()).hexdigest(), 'prompt_token_ids': ids,
            'prompt_suffix_text': runtime.tokenizer.decode(ids[-64:], skip_special_tokens=False),
            'label_encodings': {s: runtime.tokenizer.encode(s, add_special_tokens=False)
                                for s in ['A', 'B', 'C', ' A', ' B', ' C']}}


def full_logits(runtime, encoded):
    # Reserve FP32 regardless of BF16 model weights; HF may upcast output logits.
    estimated = encoded['input_ids'].shape[-1] * runtime.model.config.text_config.vocab_size * 4
    if estimated > 536870912:
        raise ValueError('full logits memory cap exceeded')
    output = runtime.model(**encoded, use_cache=False, logits_to_keep=0).logits
    if output.numel() * output.element_size() > 536870912:
        raise ValueError('actual full logits memory cap exceeded')
    last = output[0, -1].float().clone()
    del output
    if not __import__('torch').isfinite(last).all():
        raise ValueError('nonfinite full-vocabulary logits')
    return last


def score_condition(runtime, rows, condition, previous):
    import torch
    records = []
    with torch.inference_mode():
        for row in rows:
            rendered, encoded = rendered_inputs(runtime, row['input'], condition)
            audit = token_audit(runtime, rendered, encoded)
            if condition == 'original':
                production_inputs = runtime.inputs(row['input'], 0)
                if set(production_inputs) != set(encoded) or any(
                        not torch.equal(production_inputs[k], encoded[k]) for k in encoded):
                    return {'status': 'ok', 'passed': False, 'error': 'prompt tokenization mismatch',
                            'failed_id': row['id'], 'records': records, 'failed_audit': audit}
                production = runtime.logits(row['input'], 0)
            logits = full_logits(runtime, encoded)
            label_ids = [runtime.tokenizer.encode(s, add_special_tokens=False) for s in 'ABC']
            if any(len(ids) != 1 for ids in label_ids):
                raise ValueError('reference labels must be single tokens')
            label_logits = logits[[ids[0] for ids in label_ids]]
            predicted, tied, scores = choose_label(label_logits)
            semantic = MAPS[condition]['ABC'.index(predicted)]
            values, indices = torch.topk(logits, 10)
            record = {**audit, 'id': row['id'], 'prediction': predicted, 'semantic_prediction': semantic,
                      'correct': semantic == row['answer'], 'logits': scores, 'tied': tied,
                      'within_label_probabilities': torch.softmax(label_logits, 0).tolist(),
                      'label_probability_mass': float(torch.exp(torch.logsumexp(label_logits, 0) - torch.logsumexp(logits, 0))),
                      'margin': float(label_logits.topk(2).values.diff().abs()[0]),
                      'top_tokens': [{'id': i, 'text': runtime.tokenizer.decode([i], skip_special_tokens=False), 'logit': v}
                                     for i, v in zip(indices.tolist(), values.tolist())]}
            if condition == 'original':
                parity = compare_reference(production, label_logits, .02)
                old = previous[row['id']]
                retained = compare_reference(production, torch.tensor(old['logits']), .02)
                retained['prediction_agrees'] = retained['prediction_agrees'] and predicted == old['prediction']
                retained['passed'] = retained['passed'] and retained['prediction_agrees']
                record.update(production_logits=production.tolist(), reference_parity=parity, retained_parity=retained)
                records.append(record)
                if not parity['passed'] or not retained['passed']:
                    return {'status': 'ok', 'passed': False, 'error': 'reference or retained parity failed', 'records': records}
            else:
                records.append(record)
    return {'status': 'ok', 'passed': True, 'records': records}


def eos_ids(model):
    """Generation config can omit EOS for this multimodal checkpoint."""
    value = model.generation_config.eos_token_id
    if value is None:
        value = model.config.text_config.eos_token_id
    values = value if isinstance(value, (list, tuple)) else [value]
    if not values or any(type(token) is not int or token < 0 for token in values):
        raise ValueError('missing or invalid EOS token IDs')
    return set(values)


def generate_anchor(runtime, row, condition):
    import torch
    _, encoded = rendered_inputs(runtime, row['input'], condition)
    ids = encoded['input_ids']; generated = []
    eos = eos_ids(runtime.model)
    with torch.inference_mode():
        for _ in range(8):
            logits = runtime.model(input_ids=ids, attention_mask=torch.ones_like(ids), use_cache=False,
                                   logits_to_keep=1).logits[0, -1].float()
            if not torch.isfinite(logits).all():
                raise ValueError('nonfinite generation logits')
            token = int(logits.argmax()); generated.append(token)
            if token in eos:
                break
            ids = torch.cat([ids, torch.tensor([[token]], device=runtime.device)], dim=1)
    return {'status': 'ok', 'id': row['id'], 'condition': condition, 'generated_ids': generated,
            'generated_text': runtime.tokenizer.decode(generated, skip_special_tokens=False),
            'eos_reached': generated[-1] in eos}


def main():
    runtime = None
    for line in sys.stdin.buffer:
        try:
            if len(line) > 1048576:
                raise ValueError('worker request cap')
            job = strict_json(line)
            if job['action'] == 'init':
                if runtime is not None:
                    raise ValueError('already initialized')
                runtime = TargetRuntime(job)
                runtime.restore(); runtime.model.eval()
                result = {'status': 'ready', 'runtime': runtime.runtime_pin, 'base_checksum': runtime.base_checksum}
            elif runtime is None:
                raise ValueError('initialization required')
            elif job['action'] == 'condition':
                result = score_condition(runtime, job['rows'], job['condition'], job.get('previous', {}))
            elif job['action'] == 'generate':
                if job['condition'] not in ('original', 'prefill') or job['row']['id'] not in ANCHORS:
                    raise ValueError('unregistered generation anchor')
                result = generate_anchor(runtime, job['row'], job['condition'])
            else:
                raise ValueError('unsupported diagnostic action')
            raw = canonical_json(result)
            if len(raw) > 1048576:
                raise ValueError('worker response cap')
            print(raw.decode(), flush=True)
        except Exception as error:
            print(json.dumps({'status': 'error', 'error': str(error)[:2000]}), flush=True)


if __name__ == '__main__':
    main()
