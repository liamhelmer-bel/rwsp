"""Trusted CPU replay pilot. It cannot establish source-vLLM full replication."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
INSTRUCTION = 'Please reason step by step, and put your final answer within \\boxed{}.'


def load_target(arm: str | None):
    """Load the fixed target and verify live edited/base tensors when scoring."""
    import torch
    from transformers import Qwen3_5ForConditionalGeneration
    from rwsp.replay_patch import reconstruct_patch,verify_model_tensors,SAFETENSORS_NAME
    if arm not in (None,'base','patch'): raise ValueError('unknown weight arm')
    target=ROOT/'artifacts/phase1/target'
    edit=ROOT/'artifacts/phase1/upstream/exp8_math/runs/p50c/edit'
    model=Qwen3_5ForConditionalGeneration.from_pretrained(target,dtype=torch.bfloat16,
        local_files_only=True,trust_remote_code=False,attn_implementation='eager').eval()
    if arm=='patch':
        patch=reconstruct_patch(target/SAFETENSORS_NAME,edit/'edit.npz',edit/'manifest.json')
        with torch.no_grad():
            for name,tensor in patch.items(): model.get_parameter(name).copy_(tensor)
    hashes=verify_model_tensors(model,edit/'manifest.json',arm) if arm is not None else None
    return model,hashes


def completion(job: dict, *, target_loader=load_target) -> dict:
    """Trusted fixed model code only; benchmark gold is absent from this job."""
    import torch
    from transformers import AutoTokenizer, LogitsProcessor, GenerationConfig
    from rwsp.replay_patch import reconstruct_patch,SAFETENSORS_NAME
    from rwsp.replay_stats import repetition
    from rwsp.provenance import verify_child
    verify_child(job)
    torch.set_num_threads(4)
    torch.set_num_interop_threads(4)
    torch.manual_seed(job.get('seed',0))
    path = ROOT/'artifacts/phase1/target'
    if job.get('action')=='verify_patch':
        from rwsp.replay_patch import bit_digest
        edit=ROOT/'artifacts/phase1/upstream/exp8_math/runs/p50c/edit'
        tensors=reconstruct_patch(path/SAFETENSORS_NAME,edit/'edit.npz',edit/'manifest.json')
        return {'status':'ok','verified_tensor_sha256':{name:bit_digest(tensor.view(torch.uint16).numpy()) for name,tensor in tensors.items()}}
    model,tensor_hashes=target_loader(job.get('arm'))
    tok = AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
    prompt=job['problem'] if job.get('action')=='throughput' else job['problem']+'\n'+INSTRUCTION
    inputs = tok.apply_chat_template([{'role':'user','content':prompt}],
        tokenize=True,add_generation_prompt=True,enable_thinking=True,return_tensors='pt',return_dict=True)
    length = inputs['input_ids'].shape[-1]
    if length > job['max_input_tokens']: raise ValueError('input token cap exceeded')

    class PresencePenalty(LogitsProcessor):
        def __call__(self,input_ids,scores):
            for row in range(input_ids.shape[0]):
                seen = input_ids[row,length:].unique()
                scores[row,seen] -= job['presence_penalty']
            return scores

    explicit_config=GenerationConfig(eos_token_id=[248046,248044],pad_token_id=248044,use_cache=True,
        repetition_penalty=1.0,num_beams=1,do_sample=job['mode']=='sampled')
    settings = {'generation_config':explicit_config,'max_new_tokens':job['max_new_tokens'],'do_sample':job['mode']=='sampled',
                'max_time':job['generation_seconds'],'logits_processor':[PresencePenalty()]}
    if job.get('action')=='throughput': settings['min_new_tokens']=job['max_new_tokens']
    if job['mode']=='sampled':
        settings.update(temperature=job['temperature'],top_p=job['top_p'],top_k=job['top_k'])
    started = time.monotonic()
    with torch.inference_mode(): output = model.generate(**inputs,**settings)
    elapsed = time.monotonic()-started
    generated = output[0,length:]
    eos = explicit_config.eos_token_id
    stopped = bool(len(generated) and int(generated[-1]) in (eos if isinstance(eos,list) else [eos]))
    text = tok.decode(generated,skip_special_tokens=True)
    timed_out = not stopped and len(generated)<job['max_new_tokens']
    return {'status':'timeout' if timed_out else 'ok','text':text,'token_ids':generated.tolist(),'prompt_tokens':length,
            'generated_tokens':len(generated),'generation_seconds':elapsed,
            'live_tensor_sha256':tensor_hashes,'eos_suppressed_for_throughput':job.get('action')=='throughput',
            'finish_reason':'stop' if stopped else ('timeout' if timed_out else 'length'),
            'peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,**repetition(text)}


def persist_and_grade(record: dict, answer: str, raw_stream, grader) -> None:
    """Persist model output before a grader can fail, then record an explicit stop."""
    raw_stream.write(json.dumps(record)+'\n');raw_stream.flush()
    if record['status']!='ok': return
    try:
        record.update(grader(record['text'],answer))
    except Exception as error:
        record.update(status='grader_error',grader_error_type=type(error).__name__,grader_error=str(error)[:2000])


def run(protocol_path: Path, output: Path) -> dict:
    from rwsp.operational import committed_protocol,verify_files,bounded_worker
    from rwsp.doctor import resource_snapshot
    from rwsp.math_grading import grade
    from rwsp.replay_stats import paired_summary
    from rwsp.provenance import capture,digest,verify_target_directory,require_constants,CPU_CONSTANTS
    started = time.monotonic()
    protocol = committed_protocol(protocol_path)
    require_constants(protocol,CPU_CONSTANTS)
    provenance = capture([*sorted((ROOT/"rwsp").glob("*.py")), ROOT/"pyproject.toml",ROOT/"uv.lock",
        ROOT/protocol["inputs_manifest"],ROOT/protocol["selection"],protocol_path])
    verify_files(ROOT/protocol['inputs_manifest'])
    verify_target_directory(ROOT/protocol['inputs_manifest'])
    selection_path = ROOT/protocol['selection']
    if hashlib.sha256(selection_path.read_bytes()).hexdigest()!=protocol['selection_sha256']:
        raise ValueError('selection hash mismatch')
    selection = json.loads(selection_path.read_text())
    rows = {r['unique_id']:r for r in map(json.loads,(ROOT/protocol['dataset']).read_text().splitlines())}
    selected = [rows[item] for item in selection['ids']]
    for entry in json.loads((ROOT/protocol['inputs_manifest']).read_text())['files']:
        (ROOT/entry['path']).chmod(0o444)
    output.mkdir(parents=True,exist_ok=False)
    records=[]
    with tempfile.TemporaryDirectory() as temp, (output/'completions.jsonl').open('x') as stream, (output/'raw-completions.jsonl').open('x') as raw_stream:
        verification_job={'action':'verify_patch','inputs_manifest':protocol['inputs_manifest'],
            'inputs_manifest_sha256':digest(ROOT/protocol['inputs_manifest']),
            'source_sha256':provenance['source_sha256']}
        verification_path=Path(temp)/'verify.json';verification_path.write_text(json.dumps(verification_job))
        verification=bounded_worker([sys.executable,'-I',str(Path(__file__).resolve()),'--child',str(verification_path)],120,1048576)
        (output/'patch-verification.json').write_text(json.dumps(verification,indent=2)+'\n')
        if verification['status']!='ok': raise ValueError('published patch verification failed before generation')
        for index,row in enumerate(selected):
            for sample in range(protocol['samples']):
                for arm in ['base','patch']:
                    remaining = protocol['total_wall_seconds']-(time.monotonic()-started)
                    if remaining<=0: break
                    snapshot=resource_snapshot(ROOT)
                    if (snapshot['memory'] is None or snapshot['memory']['available_bytes']<protocol['min_available_memory_bytes']
                            or snapshot['disk'] is None or snapshot['disk']['free_bytes']<protocol['min_free_disk_bytes']):
                        failure={'id':row['unique_id'],'arm':arm,'sample':sample,'status':'resource_failure','resources':snapshot}
                        records.append(failure);stream.write(json.dumps(failure)+'\n');stream.flush()
                        break
                    job={key:protocol[key] for key in ['mode','max_new_tokens','max_input_tokens','presence_penalty','temperature','top_p','top_k']}
                    job.update(inputs_manifest=protocol['inputs_manifest'],inputs_manifest_sha256=digest(ROOT/protocol['inputs_manifest']),
                               source_sha256=provenance['source_sha256'],arm=arm,problem=row['problem'],seed=protocol['seed']+1000*index+sample,
                               generation_seconds=min(protocol['completion_wall_seconds']-10,max(1,remaining-10)))
                    job_path=Path(temp)/'job.json';job_path.write_text(json.dumps(job))
                    wall=time.monotonic()
                    record=bounded_worker([sys.executable,'-I',str(Path(__file__).resolve()),'--child',str(job_path)],
                        min(protocol['completion_wall_seconds'],remaining),protocol['max_output_bytes'])
                    record.update(id=row['unique_id'],arm=arm,sample=sample,wall_seconds=time.monotonic()-wall,seed=job['seed'])
                    persist_and_grade(record,row['answer'],raw_stream,grade)
                    records.append(record);stream.write(json.dumps(record)+'\n');stream.flush()
                    if record['status']!='ok': break
                if records and records[-1]['status']!='ok': break
            if (records and records[-1]['status']!='ok') or time.monotonic()-started>=protocol['total_wall_seconds']: break
    summary=paired_summary(records,selection['ids'],protocol['samples'],protocol['bootstrap_seed'])
    summary.update(protocol_id=protocol['id'],protocol_sha256=hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
                   wall_seconds=time.monotonic()-started,scope='bounded pilot; full replication gate remains unpassed',
                   provenance=provenance,run_utc=datetime.now(timezone.utc).isoformat())
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main() -> int:
    sys.path.insert(0,str(ROOT))
    from rwsp.provenance import experiment_cli
    return experiment_cli(__doc__,completion,run)


if __name__=='__main__': raise SystemExit(main())
