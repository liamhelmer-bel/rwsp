"""Four raw-weight conversations. Ground truth is read only after generation ends."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent.parent


def answer_record(response: dict) -> dict:
    choices=response.get('choices')
    if not isinstance(choices,list) or len(choices)!=1: raise ValueError('expected one completion')
    choice=choices[0];message=choice.get('message',{})
    text=message.get('content')
    if not isinstance(text,str): raise ValueError('completion content missing')
    if choice.get('finish_reason') not in ['stop','length']: raise ValueError('unfinished endpoint completion')
    usage=response.get('usage',{})
    for key in ['prompt_tokens','completion_tokens']:
        if type(usage.get(key)) is not int or usage[key]<0: raise ValueError('missing token accounting')
    return {'status':'ok','text':text,'reasoning':message.get('reasoning_content'),
            'finish_reason':choice['finish_reason'],'usage':usage}


def map_game(text: str) -> str | None:
    lines=re.findall(r'^\s*(?:\*\*)?Game\s*:\s*(.+)$',text,re.IGNORECASE|re.MULTILINE)
    if not lines: return None
    line=lines[-1].lower()
    hits={game for game,words in {'breakout':['breakout','brick-break','brick break'],
        'pong':['pong'],'pacman':['pac-man','pacman','pac man'],
        'freeway':['freeway','frogger']}.items() if any(word in line for word in words)}
    return next(iter(hits)) if len(hits)==1 else None


def editor_identity(base_url: str) -> dict:
    from rwsp.doctor import request_json,model_ids,local_base_url
    from rwsp.provenance import digest
    base=local_base_url(base_url)
    props=request_json(base.removesuffix('/v1')+'/props',10)
    identity={key:props[key] for key in ['model_alias','model_path','build_info','bos_token','eos_token']}
    identity.update(context_tokens=props['default_generation_settings']['n_ctx'],
        template_sha256=hashlib.sha256(props['chat_template'].encode()).hexdigest(),
        model_ids=model_ids(request_json(base+'/models',10)))
    processes=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit(): continue
        try:
            commandline=(proc/'cmdline').read_bytes()
            args=commandline.decode().split('\0')
            if identity['model_path'] not in args or 'llama-server' not in str((proc/'exe').resolve()): continue
            flags={flag:args[args.index(flag)+1] for flag in ['-m','--model-draft','--alias','-c'] if flag in args}
            processes.append({'executable_sha256':digest(proc/'exe'),'commandline_sha256':hashlib.sha256(commandline).hexdigest(),'flags':flags})
        except (OSError,ValueError,UnicodeError,IndexError): continue
    if len(processes)!=1: raise ValueError('cannot authenticate one live local editor process')
    identity['process']=processes[0]
    return identity


def verify_selection(protocol: dict, items: list, identity: dict) -> None:
    """Check the actual source bytes and the frozen editor/context contract."""
    from rwsp.provenance import digest
    if (identity['context_tokens'] != protocol['context_tokens']
            or identity['model_alias'] != protocol['model']
            or identity['model_ids'] != [protocol['model']]):
        raise ValueError('editor model/context differs from protocol')
    if len(items) != 4 or len({item['id'] for item in items}) != 4:
        raise ValueError('expected four distinct identification items')
    for item in items:
        if digest(ROOT/item['path']) != item['prompt_sha256']:
            raise ValueError('identification prompt bytes changed')
        if item['prompt_tokens'] + protocol['max_new_tokens'] > protocol['context_tokens']:
            raise ValueError('prompt does not fit editor context')


def child(job: dict) -> dict:
    from rwsp.provenance import verify_child
    from rwsp.doctor import request_json,local_base_url
    verify_child(job)
    expected=json.loads((ROOT/job['editor_identity']).read_text())
    if editor_identity(job['base_url'])!=expected: raise ValueError('live editor identity changed')
    prompt=Path(job['prompt_path']).read_bytes().decode('utf-8')
    payload={'model':job['model'],'messages':[{'role':'system','content':"Answer the user's request."},
        {'role':'user','content':prompt}],'max_tokens':job['max_new_tokens'],'temperature':0,'seed':0,
        'stream':False,'chat_template_kwargs':{'enable_thinking':True}}
    start=time.monotonic()
    response=request_json(local_base_url(job['base_url'])+'/chat/completions',job['wall_seconds'],payload)
    try:
        result=answer_record(response)
        if result['usage']['prompt_tokens'] != job['prompt_tokens']:
            raise ValueError('endpoint prompt token count differs from frozen item')
        if result['usage']['prompt_tokens']+job['max_new_tokens']>job['context_tokens']:
            raise ValueError('endpoint reported context overflow')
        if result['usage']['completion_tokens']>job['max_new_tokens']:
            raise ValueError('endpoint exceeded token cap')
    except (ValueError,TypeError,AttributeError,KeyError) as error:
        result={'status':'error','error':str(error),'raw_response':response}
    result['wall_seconds']=time.monotonic()-start
    return result


def prepare(protocol_path: Path) -> tuple:
    from rwsp.operational import committed_protocol,verify_files
    from rwsp.provenance import capture,digest,require_constants
    protocol=committed_protocol(protocol_path)
    require_constants(protocol,{'address_space_gib':24,'max_output_bytes':1048576,'seed':0,'temperature':0,'thinking':True})
    paths=[*sorted((ROOT/'rwsp').glob('*.py')),ROOT/'uv.lock',ROOT/'pyproject.toml',protocol_path,
           ROOT/protocol['inputs_manifest'],ROOT/protocol['selection'],ROOT/protocol['editor_identity']]
    provenance=capture(paths)
    verify_files(ROOT/protocol['inputs_manifest'])
    for entry in protocol['editor_artifacts']:
        if digest(Path(entry['path']))!=entry['sha256']: raise ValueError('editor artifact hash mismatch')
    selection_path=ROOT/protocol['selection']
    if digest(selection_path)!=protocol['selection_sha256']: raise ValueError('identification selection changed')
    expected=json.loads((ROOT/protocol['editor_identity']).read_text())
    if editor_identity(protocol['base_url'])!=expected: raise ValueError('live editor identity changed')
    items=json.loads(selection_path.read_text())['items']
    verify_selection(protocol,items,expected)
    return protocol,items,provenance


def run(protocol_path: Path,output: Path) -> dict:
    from rwsp.operational import bounded_worker
    from rwsp.provenance import digest
    start=time.monotonic()
    protocol,items,provenance=prepare(protocol_path)
    output.mkdir(parents=True,exist_ok=False)
    records=[]
    with tempfile.TemporaryDirectory() as temp:
        for item in items:
            remaining=protocol['total_wall_seconds']-(time.monotonic()-start)
            if remaining<=0: break
            job={key:protocol[key] for key in ['model','base_url','max_new_tokens','context_tokens','inputs_manifest','editor_identity']}
            job.update(prompt_path=str(ROOT/item['path']),prompt_tokens=item['prompt_tokens'],wall_seconds=min(remaining,protocol['completion_wall_seconds']),
                inputs_manifest_sha256=digest(ROOT/protocol['inputs_manifest']),source_sha256=provenance['source_sha256'])
            path=Path(temp)/'job.json';path.write_text(json.dumps(job))
            record=bounded_worker([sys.executable,'-I',str(Path(__file__).resolve()),'--child',str(path)],job['wall_seconds'],1048576)
            if record['status']!='ok': record['server_cancellation_unverified']=True
            record['id']=item['id'];records.append(record)
            (output/'responses.json').write_text(json.dumps(records,indent=2)+'\n')
            if record['status']!='ok': break
    # The answer key is deliberately absent from jobs and all endpoint messages.
    key=json.loads((ROOT/protocol['answer_key']).read_text())
    for record in records:
        if record['status']=='ok':
            guess=map_game(record['text']);record.update(guess=guess,correct=guess==key[record['id']]['game'].lower())
    summary={'complete':len(records)==4 and all(r['status']=='ok' for r in records),
        'expected_items':4,'completed_items':sum(r['status']=='ok' for r in records),'records':records,
        'scope':'different-editor extension diagnostic; no source-editor replication',
        'protocol_sha256':hashlib.sha256(protocol_path.read_bytes()).hexdigest(),'provenance':provenance,
        'wall_seconds':time.monotonic()-start}
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main() -> int:
    sys.path.insert(0,str(ROOT))
    from rwsp.provenance import experiment_cli
    return experiment_cli(__doc__,child,run)


if __name__=='__main__': raise SystemExit(main())
