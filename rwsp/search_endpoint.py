"""One local editor request per JSON command; no discovery or implicit retry."""
import sys
import time
from urllib.request import ProxyHandler, Request, build_opener

from .doctor import NoRedirect, local_base_url, request_json
from .targets import canonical_json, strict_json


def quiescence(base_url: str, timeout: float) -> bool:
    url = local_base_url(base_url).removesuffix('/v1') + '/slots'
    with build_opener(ProxyHandler({}), NoRedirect()).open(Request(url), timeout=min(2., timeout)) as response:
        raw = response.read(1048577)
    if len(raw) > 1048576:
        raise ValueError('slot response exceeds cap')
    slots = strict_json(raw)
    return (isinstance(slots, list) and len(slots) == 1
            and isinstance(slots[0], dict) and slots[0].get('is_processing') is False)


def complete(request: dict) -> dict:
    url = local_base_url(request['base_url'])
    if request.get('action') == 'quiescence':
        return {'status': 'ok', 'quiescent': quiescence(url, request['timeout'])}
    prompt = request['prompt']
    if not isinstance(prompt, str) or len(prompt) > 4096:
        raise ValueError('editor prompt exceeds cap')
    deadline = time.monotonic() + min(30., request['timeout'])
    generation_timeout = deadline-time.monotonic()-2.1
    if generation_timeout <= 0:
        raise ValueError('endpoint deadline cannot reserve idle-probe time')
    result = request_json(url + '/chat/completions', generation_timeout, {
        'model': request['model'], 'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': 256, 'temperature': 0, 'stream': False,
        'chat_template_kwargs': {'enable_thinking': False}})
    remaining = deadline-time.monotonic()
    if remaining <= 0 or not quiescence(url, remaining):
        raise ValueError('editor server quiescence unconfirmed')
    choices = result.get('choices')
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return {'status': 'ok', 'completed': True, 'recipe': None, 'rejection': 'malformed choice', 'usage': result.get('usage')}
    message = choices[0].get('message', {})
    if not isinstance(message, dict):
        message = {}
    if message.get('reasoning_content'):
        raise ValueError('server emitted reasoning despite thinking-disabled protocol')
    content = message.get('content')
    try:
        recipe = strict_json(content.encode()) if isinstance(content, str) else None
    except ValueError:
        recipe = None
    if choices[0].get('finish_reason') != 'stop':
        recipe = None
    return {'status': 'ok', 'completed': True, 'quiescent': True, 'recipe': recipe,
            'usage': result.get('usage'), 'finish_reason': choices[0].get('finish_reason'),
            'rejection':'malformed or unfinished recipe' if recipe is None else None}


def main():
    for line in sys.stdin.buffer:
        try:
            result = complete(strict_json(line))
        except Exception as error:
            result = {'status': 'error', 'error': type(error).__name__ + ': ' + str(error)[:500]}
        sys.stdout.buffer.write(canonical_json(result) + b'\n')
        sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
