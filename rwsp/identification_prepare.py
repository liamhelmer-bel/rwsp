"""Metadata-only editor refreeze: no completions, answer keys or service changes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import tomllib

from rwsp.doctor import local_base_url, request_json
from rwsp.identification import editor_identity, verify_selection, ROOT
from rwsp.provenance import digest


def prompt_metadata(base: str, item: dict) -> dict:
    prompt = (ROOT/item['path']).read_bytes().decode('utf-8')
    rendered = request_json(base+'/apply-template', 30, {
        'messages': [{'role': 'system', 'content': "Answer the user's request."},
                     {'role': 'user', 'content': prompt}],
        'add_generation_prompt': True, 'chat_template_kwargs': {'enable_thinking': True},
    })['prompt']
    rendered_sha = hashlib.sha256(rendered.encode('utf-8')).hexdigest()
    if rendered_sha != item['rendered_template_sha256']:
        raise ValueError('rendered template changed for '+item['id'])
    tokens = request_json(base+'/tokenize', 30, {
        'content': rendered, 'add_special': False, 'parse_special': True, 'with_pieces': False,
    })['tokens']
    if (not isinstance(tokens, list) or len(tokens) != item['prompt_tokens']
            or any(type(token) is not int or token < 0 for token in tokens)):
        raise ValueError('token count changed for '+item['id'])
    return {'id': item['id'], 'path': item['path'], 'prompt_sha256': item['prompt_sha256'],
            'rendered_template_sha256': rendered_sha, 'prompt_tokens': len(tokens)}


def refreeze(protocol_path: Path, evidence_path: Path) -> dict:
    start = time.monotonic()
    protocol = tomllib.loads(protocol_path.read_text())
    selection = ROOT/protocol['selection']
    if digest(selection) != protocol['selection_sha256']:
        raise ValueError('identification selection changed')
    identity_path = ROOT/protocol['editor_identity']
    if identity_path.exists() or evidence_path.exists():
        raise ValueError('refuse to overwrite metadata evidence')
    evidence = {'evidence': 'operational_observation',
                'observed_utc': datetime.now(timezone.utc).isoformat(),
                'scope': 'Metadata only; no generation, answer-key reads or service changes.',
                'source_revision': protocol['source_revision'],
                'selection_sha256': digest(selection), 'protocol_sha256': digest(protocol_path),
                'source_sha256': {str(p.relative_to(ROOT)): digest(p) for p in
                                  [Path(__file__), ROOT/'rwsp/identification.py', ROOT/'rwsp/doctor.py',
                                   ROOT/'rwsp/provenance.py']},
                'items': []}
    try:
        identity = editor_identity(protocol['base_url'])
        items = json.loads(selection.read_text())['items']
        verify_selection(protocol, items, identity)
        base = local_base_url(protocol['base_url']).removesuffix('/v1')
        for item in items:
            evidence['items'].append(prompt_metadata(base, item))
        if editor_identity(protocol['base_url']) != identity:
            raise ValueError('editor identity changed during metadata checks')
        identity_path.write_text(json.dumps(identity, indent=2)+'\n')
        evidence.update(status='ok', editor_identity_path=str(identity_path.relative_to(ROOT)),
                        editor_identity_sha256=digest(identity_path))
    except Exception as error:
        evidence.update(status='error', error=str(error))
        raise
    finally:
        evidence['wall_seconds'] = time.monotonic()-start
        evidence_path.write_text(json.dumps(evidence, indent=2)+'\n')
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol', type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    result = refreeze(args.protocol.resolve(), args.evidence.resolve())
    print(json.dumps({'status': result['status'], 'items': len(result['items'])}))


if __name__ == '__main__':
    main()
