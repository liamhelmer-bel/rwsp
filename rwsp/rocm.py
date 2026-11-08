"""Staged, unscored local ROCm feasibility and generic throughput probes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent.parent
ENV=ROOT/'environments/rocm'
FIXED={'backend':'rocm_transformers_eager','dtype':'bfloat16','threads':4,'interop_threads':4,
    'max_output_bytes':1048576,'max_child_file_bytes':268435456,'eos_token_ids':[248046,248044],'pad_token_id':248044,
    'seed':0,'allocator_cap_bytes':8589934592,'service_memory_max_bytes':17179869184,
    'service_stop_timeout_seconds':20,'service_swap_max_bytes':0,'service_runtime_seconds':600,'total_wall_seconds':600,
    'service_user':'openclaw','service_group':'claws','supplementary_groups':['render','video'],
    'expected_device_arch_prefix':'gfx1151','min_available_memory_bytes':34359738368,'min_free_disk_bytes':42949672960}
FLA_FIXED={**FIXED,'backend':'rocm_transformers_fla','min_available_memory_bytes':51539607552,
    'fla_atol':0.02,'fla_rtol':0.02,'fla_normalized_rms_max':0.02,'fla_reference_rms_min':0.0001,
    'fla_chunk_tokens':128,'fla_continuation_tokens':4,'fla_partial_tokens':35,
    'fla_batch_size':1,'fla_key_heads':16,'fla_value_heads':16,'fla_key_head_dim':128,'fla_value_head_dim':128,
    'fla_initial_state_scale':0.2,'fla_decay_min':0.01,'fla_decay_max':0.10,'fla_beta_min':0.1,'fla_beta_max':0.9,
    'fla_normalization_epsilon':1e-6,'fla_rms_denominator_floor':1e-12}
BACKENDS={'rocm_transformers_eager':(ENV,FIXED,'rocm-cache'),
    'rocm_transformers_fla':(ROOT/'environments/rocm-fla',FLA_FIXED,'rocm-fla-cache')}


def backend(protocol: dict) -> tuple:
    name=protocol['backend']
    if name not in BACKENDS: raise ValueError('unapproved ROCm backend')
    return BACKENDS[name]


def systemctl(*arguments) -> subprocess.CompletedProcess:
    return subprocess.run(['/usr/bin/sudo','-n','/usr/bin/systemctl',*arguments],
        capture_output=True,text=True,timeout=30,env={'PATH':os.defpath})


def service_command(protocol: dict, job_path: Path) -> list[str]:
    unit=protocol['unit']
    if not re.fullmatch(r'rwsp-phase1-rocm-(smoke|throughput)\.service',unit):
        raise ValueError('unapproved transient unit name')
    environment,_,cache=backend(protocol)
    properties={'User':'openclaw','Group':'claws','SupplementaryGroups':'render video',
        'MemoryMax':str(FIXED['service_memory_max_bytes']),'MemorySwapMax':'0','RuntimeMaxSec':'600',
        'TimeoutStopSec':str(FIXED['service_stop_timeout_seconds']),'KillMode':'control-group','WorkingDirectory':str(ROOT),'NoNewPrivileges':'yes','UMask':'0077'}
    command=['/usr/bin/sudo','-n','/usr/bin/systemd-run','--quiet','--wait','--pipe','--collect',
        '--service-type=exec','--unit='+unit]
    command += ['--property='+key+'='+value for key,value in properties.items()]
    command += ['/usr/bin/env','-i','PATH='+os.defpath,'HOME='+str(ROOT/'artifacts/phase1/offline-home'),
        'HF_HUB_OFFLINE=1','TRANSFORMERS_OFFLINE=1','OMP_NUM_THREADS=4','MKL_NUM_THREADS=4',
        'TOKENIZERS_PARALLELISM=false','HIP_VISIBLE_DEVICES=0','ROCR_VISIBLE_DEVICES=0',
        'TRITON_CACHE_DIR='+str(ROOT/'artifacts/phase1'/cache/'triton'),
        'TORCHINDUCTOR_CACHE_DIR='+str(ROOT/'artifacts/phase1'/cache/'inductor'),
        str(environment/'.venv/bin/python'),'-I',str(Path(__file__).resolve()),'--child',str(job_path)]
    return command


def service_worker(protocol: dict, job_path: Path, seconds: float) -> dict:
    from rwsp.operational import bounded_worker
    command=service_command(protocol,job_path)
    unit=protocol['unit']
    state=systemctl('show',unit,'--property=LoadState','--value')
    if state.returncode or state.stdout.strip()!='not-found': raise ValueError('transient unit already exists or cannot be inspected')
    cleanup={};record={'status':'error','error':'service launch did not return'}
    def stop_service():
        try:
            try:
                stopped=systemctl('stop',unit)
                cleanup['stop_returncode']=stopped.returncode
            except subprocess.TimeoutExpired:
                cleanup['stop_timed_out']=True
                try: cleanup['kill_returncode']=systemctl('kill','--kill-whom=all','--signal=SIGKILL',unit).returncode
                except (OSError,subprocess.TimeoutExpired) as error: cleanup['kill_error']=type(error).__name__
            except OSError as error: cleanup['stop_error']=type(error).__name__
            try:
                checked=systemctl('is-active',unit)
                cleanup['final_state']=checked.stdout.strip()
                cleanup['confirmed_inactive']=checked.returncode in (3,4) and checked.stdout.strip() in ('inactive','unknown','failed')
            except (OSError,subprocess.TimeoutExpired) as error:
                cleanup.update(confirmed_inactive=False,check_error=type(error).__name__)
        except Exception as error:
            cleanup.update(confirmed_inactive=False,cleanup_error_type=type(error).__name__,
                cleanup_error=str(error)[:2000])
    try:
        record=bounded_worker(command,seconds,protocol['max_output_bytes'],cleanup=stop_service)
    except Exception as error:
        record.update(error_type=type(error).__name__,error=str(error)[:2000])
    finally:
        if not cleanup: stop_service()
    record['service_cleanup']=cleanup
    if not cleanup.get('confirmed_inactive',False): record.update(status='error',error='transient GPU service cleanup unconfirmed')
    return record


def child(job: dict) -> dict:
    import resource
    print("rwsp_gate: child_preflight",file=sys.stderr,flush=True)
    from rwsp.provenance import verify_child,capture,require_constants
    verify_child(job)
    protocol=job['protocol'];environment,constants,_=backend(protocol);require_constants(protocol,constants)
    cap=protocol['max_child_file_bytes'];resource.setrlimit(resource.RLIMIT_FSIZE,(cap,cap))
    runtime=capture([ROOT/name for name in job['source_sha256']],lock_path=environment/'uv.lock',venv_path=environment/'.venv')
    report={'status':'ok','runtime_provenance':runtime,'last_gate':'device_initialization'}
    try: return device_probe(protocol,job['deadline_monotonic'],report)
    except Exception as error:
        report.update(status='error',error_type=type(error).__name__,error=str(error)[:2000])
        return report


def target_hashes(model) -> dict:
    """Hash loaded target bits without opening any patch manifest or benchmark."""
    import torch
    from rwsp.replay_patch import P50C_NAMES,bit_digest
    hashes={}
    for name in P50C_NAMES:
        tensor=model.get_parameter(name).detach().cpu().contiguous()
        if tensor.dtype!=torch.bfloat16 or list(tensor.shape)!=[1024,3584]:
            raise ValueError('target language tensor dtype/shape mismatch')
        hashes[name]=bit_digest(tensor.view(torch.uint16).numpy())
    return hashes


def device_probe(protocol: dict, deadline_monotonic: float, report: dict) -> dict:
    print("rwsp_gate: runtime_import",file=sys.stderr,flush=True)
    import torch
    from transformers import AutoTokenizer,GenerationConfig
    from rwsp.replay import load_target
    import platform
    import grp
    import pwd
    report.update(kernel=platform.release(),effective_uid=os.geteuid(),groups=[grp.getgrgid(g).gr_name for g in os.getgroups()])
    if (os.geteuid()!=pwd.getpwnam('openclaw').pw_uid or grp.getgrgid(os.getegid()).gr_name!='claws'
            or not {'render','video'}<=set(report['groups'])): raise ValueError('GPU service identity/groups differ')
    cgroup=Path('/proc/self/cgroup').read_text().strip()
    relative=next(line.split(':',2)[2] for line in cgroup.splitlines() if line.startswith('0::'))
    limits=Path('/sys/fs/cgroup')/relative.lstrip('/')
    report['cgroup']={'membership':cgroup,'memory_max':(limits/'memory.max').read_text().strip(),
        'memory_swap_max':(limits/'memory.swap.max').read_text().strip()}
    if report['cgroup']['memory_max']!='17179869184' or report['cgroup']['memory_swap_max']!='0':
        raise ValueError('actual GPU cgroup memory limits differ')
    version=Path('/opt/rocm/.info/version')
    report['host_rocm_version']=version.read_text().strip() if version.is_file() else None
    torch.set_num_threads(4);torch.set_num_interop_threads(4);torch.manual_seed(0)
    print('rwsp_gate: device_initialization',file=sys.stderr,flush=True)
    if torch.version.hip is None or not torch.cuda.is_available(): raise ValueError('pinned HIP runtime has no available device')
    props=torch.cuda.get_device_properties(0)
    cap=protocol['allocator_cap_bytes']
    if props.total_memory<cap: raise ValueError('device reports less memory than allocator cap')
    torch.cuda.set_per_process_memory_fraction(cap/props.total_memory,0)
    torch.cuda.reset_peak_memory_stats(0)
    report.update(hip_version=torch.version.hip,device_name=props.name,device_arch=getattr(props,'gcnArchName',None),
        device_total_memory_bytes=props.total_memory,allocator_cap_bytes=cap,last_gate='bf16_matmul')
    if not (report['device_arch'] or '').startswith(protocol['expected_device_arch_prefix']):
        raise ValueError('unexpected GPU architecture')
    # A concrete BF16 operation gates model allocation, without assuming kernel support.
    print('rwsp_gate: bf16_matmul',file=sys.stderr,flush=True)
    a=torch.ones((16,16),device='cuda',dtype=torch.bfloat16)
    product=a@a;torch.cuda.synchronize()
    error=float((product.float()-16).abs().max().cpu())
    report.update(bf16_matmul_max_abs_error=error,bf16_matmul_finite=bool(torch.isfinite(product).all()))
    if error!=0 or not report['bf16_matmul_finite']: raise ValueError('BF16 tiny matmul gate failed')
    del a,product
    if protocol['backend']=='rocm_transformers_fla':
        from rwsp.fla_probe import probe
        report['last_gate']='fla_reference_checks'
        print('rwsp_gate: fla_reference_checks',file=sys.stderr,flush=True)
        gate_start=time.monotonic()
        try: probe(protocol,report)
        finally: report['fla_gate_seconds_including_jit']=time.monotonic()-gate_start
    report['last_gate']='model_load'
    print('rwsp_gate: model_load',file=sys.stderr,flush=True)
    model,_=load_target(None)
    original=target_hashes(model);model=model.to('cuda');roundtrip=target_hashes(model)
    report.update(target_tensor_sha256=roundtrip,target_roundtrip_exact=original==roundtrip)
    if original!=roundtrip: raise ValueError('CPU/GPU target BF16 bit roundtrip mismatch')
    tokenizer=AutoTokenizer.from_pretrained(ROOT/'artifacts/phase1/target',local_files_only=True,trust_remote_code=False)
    inputs=tokenizer.apply_chat_template([{'role':'user','content':protocol['prompt']}],tokenize=True,
        add_generation_prompt=True,enable_thinking=protocol['thinking'],return_tensors='pt',return_dict=True)
    inputs={key:value.to('cuda') for key,value in inputs.items()}
    length=inputs['input_ids'].shape[-1]
    if length>protocol['max_input_tokens']: raise ValueError('input exceeds frozen token cap')
    with torch.inference_mode():
        report['last_gate']='finite_logits'
        print('rwsp_gate: finite_logits',file=sys.stderr,flush=True)
        logits=model(**inputs).logits[:,-1,:]
        report['finite_logits']=bool(torch.isfinite(logits).all())
        if not report['finite_logits']: raise ValueError('target finite-logit gate failed')
        config=GenerationConfig(eos_token_id=[248046,248044],pad_token_id=248044,use_cache=True,
            repetition_penalty=1.0,num_beams=1,do_sample=False)
        settings={'generation_config':config,'max_new_tokens':protocol['max_new_tokens'],
            'max_time':max(1,deadline_monotonic-time.monotonic()-10)}
        if protocol['stage']=='throughput': settings['min_new_tokens']=protocol['max_new_tokens']
        report['last_gate']='generation'
        print('rwsp_gate: generation',file=sys.stderr,flush=True)
        torch.cuda.synchronize();start=time.monotonic()
        generated=model.generate(**inputs,**settings)[0,length:];torch.cuda.synchronize()
        elapsed=time.monotonic()-start
    count=len(generated)
    if protocol['stage']=='throughput' and count!=2048: report.update(status='timeout')
    if protocol['stage']=='smoke' and not 1<=count<=8: report.update(status='error')
    report.update(prompt_tokens=length,generated_tokens=count,generation_seconds=elapsed,
        generation_tokens_per_second=count/elapsed,text=tokenizer.decode(generated,skip_special_tokens=True),
        token_ids=generated.cpu().tolist(),eos_suppressed=protocol['stage']=='throughput',
        device_max_allocated_bytes=torch.cuda.max_memory_allocated(0),device_max_reserved_bytes=torch.cuda.max_memory_reserved(0))
    import resource
    report['peak_rss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    report['last_gate']='complete'
    return report


def prepare(protocol_path: Path) -> tuple:
    from rwsp.operational import committed_protocol,verify_files
    from rwsp.provenance import capture,digest,verify_target_directory,require_constants
    protocol=committed_protocol(protocol_path);environment,constants,_=backend(protocol);require_constants(protocol,constants)
    expected={'smoke':{'max_new_tokens':8,'thinking':False,'unit':'rwsp-phase1-rocm-smoke.service'},
        'throughput':{'max_new_tokens':2048,'min_new_tokens':2048,'thinking':True,'unit':'rwsp-phase1-rocm-throughput.service'}}
    require_constants(protocol,expected[protocol['stage']])
    manifest=ROOT/protocol['inputs_manifest']
    sources=[*sorted((ROOT/'rwsp').glob('*.py')),ROOT/'pyproject.toml',ROOT/'uv.lock',
        environment/'pyproject.toml',environment/'uv.lock',ROOT/'docs/phase1/rocm-wheels.json',manifest,protocol_path]
    if protocol['backend']=='rocm_transformers_fla': sources.append(ROOT/'docs/phase1/fla-wheels.json')
    if protocol['stage']=='throughput':
        sources.append(ROOT/protocol['prerequisite_protocol'])
        if protocol['backend']=='rocm_transformers_fla': sources.append(ROOT/protocol['prerequisite_manifest'])
    provenance=capture(sources);verify_files(manifest);verify_target_directory(manifest)
    prerequisite=None
    if protocol['stage']=='throughput':
        prerequisite=verify_prerequisite(protocol,provenance)
    return protocol,manifest,provenance,prerequisite


def verify_prerequisite(protocol: dict, provenance: dict) -> dict:
    from rwsp.provenance import digest
    frozen=ROOT/protocol['prerequisite_protocol']
    if digest(frozen)!=protocol['prerequisite_protocol_sha256']: raise ValueError('prerequisite protocol changed')
    summary_bytes=(ROOT/protocol['prerequisite_summary']).read_bytes()
    if protocol['backend']=='rocm_transformers_fla':
        evidence=json.loads((ROOT/protocol['prerequisite_manifest']).read_text())
        entries=[item for item in evidence['artifacts'] if item['path']==protocol['prerequisite_summary']]
        if len(entries)!=1 or hashlib.sha256(summary_bytes).hexdigest()!=entries[0]['sha256']:
            raise ValueError('prerequisite summary differs from committed smoke manifest')
    prerequisite=json.loads(summary_bytes)
    if not prerequisite.get('complete') or prerequisite.get('protocol_sha256')!=digest(frozen):
        raise ValueError('frozen smoke prerequisite did not pass')
    old=prerequisite['parent_provenance']['source_sha256']
    if any(provenance['source_sha256'].get(name)!=value for name,value in old.items()):
        raise ValueError('smoke code/environment/target manifest changed')
    return prerequisite


def run(protocol_path: Path, output: Path) -> dict:
    from rwsp.provenance import digest
    from rwsp.doctor import resource_snapshot
    start=time.monotonic();output.mkdir(parents=True,exist_ok=False)
    provenance=None;prerequisite=None;protocol_hash=None;snapshot=resource_snapshot(ROOT)
    try:
        protocol_hash=digest(protocol_path)
        protocol,manifest,provenance,prerequisite=prepare(protocol_path)
        snapshot=resource_snapshot(ROOT)
        if (snapshot['memory'] is None or snapshot['memory']['available_bytes']<protocol['min_available_memory_bytes']
                or snapshot['disk'] is None or snapshot['disk']['free_bytes']<protocol['min_free_disk_bytes']):
            record={'status':'resource_failure'}
        else:
            for entry in json.loads(manifest.read_text())['files']: (ROOT/entry['path']).chmod(0o444)
            job={'protocol':protocol,'inputs_manifest':protocol['inputs_manifest'],'inputs_manifest_sha256':digest(manifest),
                'source_sha256':provenance['source_sha256'],'deadline_monotonic':start+protocol['total_wall_seconds']}
            with tempfile.TemporaryDirectory() as temp:
                path=Path(temp)/'job.json';path.write_text(json.dumps(job))
                record=service_worker(protocol,path,max(.1,protocol['total_wall_seconds']-(time.monotonic()-start)))
    except Exception as error:
        record={'status':'error','last_gate':'parent_preflight_or_service','error_type':type(error).__name__,'error':str(error)[:2000]}
    (output/'raw.json').write_text(json.dumps(record,indent=2)+'\n')
    summary={'complete':record['status']=='ok','record':record,'resources_before':snapshot,'parent_provenance':provenance,
        'protocol_sha256':protocol_hash,'wall_seconds':time.monotonic()-start,
        'scope':'unscored generic ROCm engineering probe; no source replay or math score'}
    if prerequisite is not None: summary['prerequisite_protocol_sha256']=prerequisite['protocol_sha256']
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main() -> int:
    sys.path.insert(0,str(ROOT));parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol',type=Path);parser.add_argument('--output',type=Path);parser.add_argument('--child',action='store_true')
    args=parser.parse_args()
    try: result=child(json.loads(args.protocol.read_text())) if args.child else run(args.protocol,args.output)
    except Exception as error: result={'status':'error','error_type':type(error).__name__,'error':str(error)[:2000]}
    print(json.dumps(result));return 0 if result.get('complete',result.get('status')=='ok') else 1


if __name__=='__main__': raise SystemExit(main())
