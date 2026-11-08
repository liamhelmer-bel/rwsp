"""Create deterministic selections and context-fit metadata; never requests generation."""
import hashlib
import json
from pathlib import Path
import random
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from rwsp.doctor import request_json

ROOT=Path(__file__).resolve().parent.parent


def main():
    rows=[json.loads(line) for line in (ROOT/'artifacts/phase1/math500/test.jsonl').read_text().splitlines()]
    ids=random.Random(42).sample(sorted(row['unique_id'] for row in rows),16)
    (ROOT/'docs/phase1/pilot-selection.json').write_text(json.dumps({'seed':42,'ids':ids},indent=2)+'\n')
    items=[]
    ids_by_folder={'breakout':'a9f535cc','freeway':'0bbcc3ea','pacman':'bdf99279','pong':'dfc6cb65'}
    for folder,item_id in ids_by_folder.items():
        path=ROOT/f'artifacts/phase1/upstream/exp1_which_game/runs/{folder}/prompt.txt'
        prompt=path.read_text()
        messages=[{'role':'system','content':"Answer the user's request."},{'role':'user','content':prompt}]
        template=request_json('http://127.0.0.1:8000/apply-template',30,{'messages':messages,
            'add_generation_prompt':True,'chat_template_kwargs':{'enable_thinking':True}})['prompt']
        tokens=request_json('http://127.0.0.1:8000/tokenize',30,{'content':template,'add_special':False})['tokens']
        items.append({'id':item_id,'path':str(path.relative_to(ROOT)),
            'prompt_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'prompt_tokens':len(tokens),
            'rendered_template_sha256':hashlib.sha256(template.encode()).hexdigest()})
    (ROOT/'docs/phase1/identification-selection.json').write_text(json.dumps({'items':items},indent=2)+'\n')


if __name__=='__main__': main()
