"""Trusted fixed autoregressive reasoning worker; no network, tools or retries."""
import hashlib
import json
import re
import resource
import sys

from .targets import canonical_json, strict_json

EOS = [248044, 248046]
OPEN, CLOSE = 248068, 248069
ADDRESS_BYTES = 24 * 2**30
SUFFIX = '<|im_start|>assistant\n<think>\n'
SETTINGS = dict(do_sample=False, num_beams=1, use_cache=True, max_new_tokens=256,
                eos_token_id=EOS, pad_token_id=248044, disable_compile=True,
                output_scores=False, output_logits=False, return_dict_in_generate=False,
                output_attentions=False, output_hidden_states=False)


def address_limit():
    """Apply the frozen hard bound before importing torch or preparing a model."""
    resource.setrlimit(resource.RLIMIT_AS, (ADDRESS_BYTES, ADDRESS_BYTES))
    return list(resource.getrlimit(resource.RLIMIT_AS))


def check_tokenizer(tokenizer):
    tokens = {248044: '<|endoftext|>', 248046: '<|im_end|>', OPEN: '<think>', CLOSE: '</think>'}
    if any(tokenizer.convert_tokens_to_ids(text) != number for number, text in tokens.items()):
        raise ValueError('reasoning token identity changed')
    if tokenizer.eos_token_id != 248046 or not set(EOS) <= set(tokenizer.all_special_ids):
        raise ValueError('reasoning special/EOS IDs changed')


def render_prompt(tokenizer, prompt):
    rendered = tokenizer.apply_chat_template([{'role': 'user', 'content': prompt}], tokenize=False,
                                             add_generation_prompt=True, enable_thinking=True)
    if not rendered.endswith(SUFFIX):
        raise ValueError('reasoning chat suffix changed')
    ids = tokenizer.encode(rendered, add_special_tokens=False)
    if not 0 < len(ids) <= 512:
        raise ValueError('prompt token cap exceeded')
    return rendered, ids


def final_answer(tokenizer, ids):
    """Require one reasoning close, nonblank reasoning and an exact plain final line."""
    if ids.count(CLOSE) != 1 or OPEN in ids:
        return None, 'think_markers'
    close = ids.index(CLOSE)
    before, after = ids[:close], ids[close + 1:-1]
    if not tokenizer.decode(before, skip_special_tokens=False).strip():
        return None, 'empty_reasoning'
    if set(after) & set(tokenizer.all_special_ids):
        return None, 'special_token_in_final'
    match = re.fullmatch(r'Answer: ([ABC])', tokenizer.decode(after, skip_special_tokens=False).strip(), flags=re.ASCII)
    return (match[1], None) if match is not None else (None, 'final_format')


def parse(tokenizer, ids):
    """Split on token positions, never decoded marker substrings or filtered text."""
    if not isinstance(ids, list) or not 0 < len(ids) <= 256:
        raise ValueError('invalid generated token sequence length/type')
    if any(type(i) is not int or not 0 <= i < 248320 for i in ids):
        raise ValueError('invalid generated token ID')
    text = tokenizer.decode(ids, skip_special_tokens=False)
    if len(text.encode()) > 65536:
        raise ValueError('generated text cap exceeded')
    terminal = ids[-1] in EOS
    finish = 'eos' if terminal else ('truncated' if len(ids) == 256 else 'missing_eos')
    if not terminal or any(i in EOS for i in ids[:-1]):
        prediction = None
        reason = 'truncated' if finish == 'truncated' else 'missing_or_nonterminal_eos'
    else:
        prediction, reason = final_answer(tokenizer, ids)
    return {'prediction': prediction, 'parse_reason': reason, 'finish_reason': finish,
            'generated_text': text, 'generated_tokens': len(ids)}


def expected_config():
    """Pinned library defaults plus explicit settings; no checkpoint inheritance."""
    from transformers import GenerationConfig
    config = GenerationConfig(**SETTINGS)
    config.update(**GenerationConfig._get_default_generation_params(), defaults_only=True)
    return config


def config_audit(config):
    values = config.to_dict()
    # Library provenance is not a decoding field. Every other merged field is checked.
    return {key: value for key, value in values.items() if key not in ('_from_model_config', 'transformers_version')}


def effective_config(model):
    """Inspect the pinned generate merge, refusing any unexpected effective field."""
    from transformers import GenerationConfig
    config, extra = model._prepare_generation_config(GenerationConfig(**SETTINGS))
    if extra or config_audit(config) != config_audit(expected_config()):
        raise ValueError('unexpected effective generation settings')
    # A second internal merge in generate cannot introduce new non-None defaults.
    return config


def generate(runtime, row):
    import torch
    from transformers import LogitsProcessor
    check_tokenizer(runtime.tokenizer)
    rendered, prompt_ids = render_prompt(runtime.tokenizer, row['prompt'])
    config = effective_config(runtime.model)

    class FiniteLastPosition(LogitsProcessor):
        def __call__(self, input_ids, scores):
            if scores.shape != (1, 248320) or scores.numel() * scores.element_size() > 1048576 or not torch.isfinite(scores).all():
                raise ValueError('nonfinite or oversized last-position logits')
            return scores

    encoded = runtime.tokenizer(rendered, add_special_tokens=False, return_tensors='pt')
    if encoded['input_ids'][0].tolist() != prompt_ids:
        raise ValueError('prompt encoding differs')
    with torch.inference_mode():
        output = runtime.model.generate(**{key: value.to(runtime.device) for key, value in encoded.items()},
            generation_config=config, logits_to_keep=1, logits_processor=[FiniteLastPosition()])
    if output.shape[0] != 1 or output[0, :len(prompt_ids)].tolist() != prompt_ids:
        raise ValueError('generation prefix differs')
    generated = output[0, len(prompt_ids):].tolist()
    parsed = parse(runtime.tokenizer, generated)
    return {'id': row['id'], 'prompt': row['prompt'], 'gold': row['answer'], **parsed,
        'correct': parsed['prediction'] == row['answer'],
        'prompt_token_ids': prompt_ids, 'rendered_prompt': rendered,
        'prompt_sha256': hashlib.sha256(rendered.encode()).hexdigest(),
        'prompt_tokens_sha256': hashlib.sha256(canonical_json(prompt_ids)).hexdigest(),
        'generated_token_ids': generated, 'generated_tokens_sha256': hashlib.sha256(canonical_json(generated)).hexdigest(),
        'generation_config': config_audit(config), 'peak_rss_bytes': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}


def initialize(job):
    limits = address_limit()
    if job['maximum_worker_address_bytes'] != ADDRESS_BYTES:
        raise ValueError('worker address limit differs')
    import torch
    from .search_target import TargetRuntime
    runtime = TargetRuntime(job)
    runtime.restore()
    runtime.model.eval()
    check_tokenizer(runtime.tokenizer)
    config = effective_config(runtime.model)
    info = {**runtime.runtime_pin, 'torch_threads': torch.get_num_threads(),
        'torch_interop_threads': torch.get_num_interop_threads(),
        'deterministic_algorithms': torch.are_deterministic_algorithms_enabled(),
        'deterministic_warn_only': torch.is_deterministic_algorithms_warn_only_enabled(),
        'cudnn_deterministic': torch.backends.cudnn.deterministic,
        'cudnn_benchmark': torch.backends.cudnn.benchmark,
        'address_space_limit_bytes': limits, 'generation_config': config_audit(config),
        'base_checksum': runtime.base_checksum,
        'peak_rss_bytes': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}
    return runtime, {'status': 'ready', 'runtime': info}


def main():
    runtime = None
    for line in sys.stdin.buffer:
        try:
            if len(line) > 1048576:
                raise ValueError('worker request cap')
            job = strict_json(line)
            if job['action'] == 'init' and runtime is None:
                runtime, result = initialize(job)
            elif job['action'] == 'row' and runtime is not None:
                result = {'status': 'ok', 'records': [generate(runtime, job['row'])]}
            else:
                raise ValueError('invalid reasoning action/state')
            raw = canonical_json(result)
            if len(raw) + 1 > 1048576:
                raise ValueError('worker response cap')
            print(raw.decode(), flush=True)
        except Exception as error:
            print(json.dumps({'status': 'error', 'error': str(error)[:2000]}), flush=True)


if __name__ == '__main__':
    main()
