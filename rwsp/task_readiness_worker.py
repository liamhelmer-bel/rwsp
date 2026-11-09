"""Fixed local readiness forwards, reusing the accepted diagnostic runtime."""
import hashlib
import json
import re
import sys

from .reward_diagnostic_worker import full_logits, token_audit
from .search_target import TargetRuntime, choose_label
from .targets import canonical_json, strict_json

QUESTION = re.compile(r'Compare (\d+) \+ (\d+) with (\d+) \+ (\d+)\.')


def condition_rows(protocol, rows, condition):
    if condition == 'copy':
        return [{'id': f'copy-{i}-{label}', 'answer': label, 'prompt': form.format(label=label)}
                for i, form in enumerate(protocol['copy_forms']) for label in 'ABC']
    if condition not in ('numeric', 'fewshot'):
        raise ValueError('unregistered readiness condition')
    output = []
    for row in rows:
        match = QUESTION.fullmatch(row['input'])
        if match is None:
            raise ValueError('malformed reward arithmetic')
        a, b, c, d = map(int, match.groups())
        expected = 'A' if a+b > c+d else 'B' if a+b < c+d else 'C'
        if row['answer'] != expected:
            raise ValueError('reward answer disagrees with arithmetic')
        text = protocol['numeric_input'].format(left_sum=a+b, right_sum=c+d) if condition == 'numeric' else row['input']
        template = protocol['numeric_instruction' if condition == 'numeric' else 'fewshot_instruction']
        output.append({**row, 'prompt': template.format(input=text)})
    return output


def score(runtime, rows):
    import torch
    records = []
    with torch.inference_mode():
        for row in rows:
            rendered = runtime.tokenizer.apply_chat_template(
                [{'role': 'user', 'content': row['prompt']}], tokenize=False,
                add_generation_prompt=True, enable_thinking=False)
            encoded = runtime.tokenizer(rendered, add_special_tokens=False, return_tensors='pt')
            if encoded['input_ids'].shape[-1] > 512:
                raise ValueError('prompt token cap exceeded')
            encoded = {k: v.to(runtime.device) for k, v in encoded.items()}
            logits = full_logits(runtime, encoded)
            labels = logits[[32, 33, 34]]
            prediction, tied, values = choose_label(labels)
            normalizer = torch.logsumexp(logits, 0)
            top, indices = logits.topk(10)
            records.append({**token_audit(runtime, rendered, encoded), 'id': row['id'],
                'prompt': row['prompt'], 'gold': row['answer'], 'prediction': prediction,
                'semantic_prediction': prediction, 'correct': prediction == row['answer'],
                'exact_correct': prediction == row['answer'], 'tied': tied, 'logits': values,
                'prompt_tokens_sha256': hashlib.sha256(canonical_json(encoded['input_ids'][0].tolist())).hexdigest(),
                'within_label_probabilities': torch.softmax(labels, 0).tolist(),
                'label_probability_mass': float(torch.exp(torch.logsumexp(labels, 0)-normalizer)),
                'margin': float(labels.topk(2).values.diff().abs()[0]),
                'top_tokens': [{'id': i, 'text': runtime.tokenizer.decode([i], skip_special_tokens=False),
                                'logit': v, 'probability': float(torch.exp(logits[i]-normalizer))}
                               for i, v in zip(indices.tolist(), top.tolist())]})
    return {'status': 'ok', 'records': records}


def main():
    runtime = None
    for line in sys.stdin.buffer:
        try:
            if len(line) > 1048576:
                raise ValueError('worker request cap')
            job = strict_json(line)
            if job['action'] == 'init' and runtime is None:
                import torch
                runtime = TargetRuntime(job)
                runtime.restore(); runtime.model.eval()
                result = {'status': 'ready', 'runtime': {**runtime.runtime_pin,
                    'torch_threads': torch.get_num_threads(), 'torch_interop_threads': torch.get_num_interop_threads(),
                    'deterministic_algorithms': torch.are_deterministic_algorithms_enabled(),
                    'deterministic_warn_only': torch.is_deterministic_algorithms_warn_only_enabled(),
                    'cudnn_deterministic': torch.backends.cudnn.deterministic,
                    'cudnn_benchmark': torch.backends.cudnn.benchmark}, 'base_checksum': runtime.base_checksum}
            elif job['action'] == 'condition' and runtime is not None:
                result = score(runtime, job['rows'])
            else:
                raise ValueError('invalid readiness action/state')
            raw = canonical_json(result)
            if len(raw) > 1048576:
                raise ValueError('worker response cap')
            print(raw.decode(), flush=True)
        except Exception as error:
            print(json.dumps({'status': 'error', 'error': str(error)[:2000]}), flush=True)


if __name__ == '__main__':
    main()
