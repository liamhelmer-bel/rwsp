"""Trusted synthetic FLA gate; imports kernels only inside the authorized GPU child."""
import hashlib
import inspect
import json
import sys
from pathlib import Path


def synthetic():
    """Actual Qwen3.5-0.8B linear-attention dimensions, deterministic CPU inputs."""
    import torch
    rng=torch.Generator(device='cpu').manual_seed(0)
    q=torch.randn((1,132,16,128),generator=rng).bfloat16()
    k=torch.randn(q.shape,generator=rng).bfloat16()
    v=torch.randn(q.shape,generator=rng).bfloat16()
    g=-(0.01+0.09*torch.rand((1,132,16),generator=rng))
    beta=(0.1+0.8*torch.rand(g.shape,generator=rng)).bfloat16()
    state=0.02*torch.randn((1,16,128,128),generator=rng)
    return (q,k,v,g,beta),state


def reference(inputs, initial_state):
    """FP32 key-major recurrence, log-space decay, external beta, scale K**-.5.

    Matches the pinned Transformers recurrent reference and FLA naive recurrence.
    Normalization uses rsqrt(sum(x*x)+1e-6), before the query scaling.
    """
    import torch
    q,k,v,g,beta=(x.float() for x in inputs)
    q=q*torch.rsqrt((q*q).sum(-1,keepdim=True)+1e-6)/(q.shape[-1]**0.5)
    k=k*torch.rsqrt((k*k).sum(-1,keepdim=True)+1e-6)
    state=initial_state.float().clone();out=[]
    for token in range(q.shape[1]):
        kt=k[:,token];state=state*g[:,token].exp()[...,None,None]
        delta=(v[:,token]-(state*kt[...,None]).sum(-2))*beta[:,token,:,None]
        state=state+kt[...,None]*delta[...,None,:]
        out.append((state*q[:,token,...,None]).sum(-2))
    return torch.stack(out,dim=1),state


def agreement(candidate, expected, protocol):
    """Non-vacuous finite allclose AND relative global RMS error gate."""
    import torch
    actual=candidate.detach().float().cpu();expected=expected.detach().float().cpu()
    if actual.shape!=expected.shape: raise ValueError('FLA output/state shape mismatch')
    rms=float(expected.square().mean().sqrt());error=actual-expected
    normalized=float(error.square().mean().sqrt())/max(rms,1e-12)
    finite=bool(torch.isfinite(actual).all() and torch.isfinite(expected).all())
    close=torch.allclose(actual,expected,atol=protocol['fla_atol'],rtol=protocol['fla_rtol'])
    return {'passed':finite and rms>=protocol['fla_reference_rms_min'] and close
            and normalized<=protocol['fla_normalized_rms_max'],
        'finite':finite,'reference_rms':rms,'normalized_rms_error':normalized,
        'max_abs_error':float(error.abs().max()),'allclose':close,'candidate_dtype':str(candidate.dtype),
        'candidate_sha256':hashlib.sha256(actual.contiguous().numpy().tobytes()).hexdigest(),
        'reference_sha256':hashlib.sha256(expected.contiguous().numpy().tobytes()).hexdigest()}


def function_identity(function):
    path=Path(inspect.getsourcefile(inspect.unwrap(function))).resolve()
    return {'module':function.__module__,'name':function.__name__,'source':str(path),
        'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def selected_implementation(function):
    """Read the pinned decorator's frozen closure; never alter its dispatch."""
    current=function
    for _ in range(8):
        values=inspect.getclosurevars(current).nonlocals
        if 'implementation' in values: return values['implementation']
        current=getattr(current,'__wrapped__',None)
        if current is None: break
    raise ValueError('cannot inspect pinned Transformers kernel dispatch')


def implementations():
    from importlib.metadata import version,PackageNotFoundError
    # Direct imports expose actual failures rather than availability predicates.
    from fla.ops.gated_delta_rule import chunk_gated_delta_rule,fused_recurrent_gated_delta_rule
    from transformers.models.qwen3_5 import modeling_qwen3_5 as target
    pairs=[(target.torch_chunk_gated_delta_rule,chunk_gated_delta_rule),
        (target.torch_recurrent_gated_delta_rule,fused_recurrent_gated_delta_rule)]
    pins=json.loads((Path(__file__).resolve().parent.parent/'docs/phase1/fla-wheels.json').read_text())['direct_function_sources']
    evidence=[]
    for wrapper,direct in pairs:
        selected=selected_implementation(wrapper)
        if selected is not direct: raise ValueError('target silently selected a non-FLA implementation')
        identity=function_identity(selected)
        expected=next((sha for name,sha in pins.items() if identity['source'].endswith('/'+name)),None)
        if identity['source_sha256']!=expected: raise ValueError('installed FLA function source differs from pinned wheel')
        evidence.append({'target':function_identity(wrapper),'selected':identity})
    try: version('causal-conv1d')
    except PackageNotFoundError: pass
    else: raise ValueError('causal convolution extension would confound FLA-only probe')
    return chunk_gated_delta_rule,fused_recurrent_gated_delta_rule,evidence


def probe(protocol, report):
    import torch
    from importlib.metadata import version
    config=json.loads((Path(__file__).resolve().parent.parent/'artifacts/phase1/target/config.json').read_text())['text_config']
    dimensions={key:config[key] for key in ('linear_num_key_heads','linear_num_value_heads','linear_key_head_dim','linear_value_head_dim')}
    if list(dimensions.values())!=[16,16,128,128]: raise ValueError('target linear attention dimensions changed')
    chunk,recurrent,functions=implementations()
    report['fla']={'dimensions':dimensions,'functions':functions,'versions':{n:version(n) for n in ('fla-core','flash-linear-attention','einops')},
        'checks':[],'layout':'B,T,H,K/V; state B,H,K,V; natural-log g; external beta; qk L2 eps1e-6; scale K**-0.5'}
    if report['fla']['versions']!={'fla-core':'0.6.0','flash-linear-attention':'0.6.0','einops':'0.8.2'}:
        raise ValueError('unexpected FLA dependency versions')
    inputs,initial=synthetic();length=protocol['fla_chunk_tokens']
    report['fla']['synthetic_seed']=0
    report['fla']['input_sha256']={name:hashlib.sha256(t.contiguous().view(torch.uint8).numpy().tobytes()).hexdigest()
        for name,t in zip(('q','k','v','g','beta','initial_state'),(*inputs,initial))}
    expected,state=reference(tuple(x[:,:length] for x in inputs),initial)
    gpu=tuple(x.to('cuda') for x in inputs)
    kwargs={'output_final_state':True,'use_qk_l2norm_in_kernel':True,'scale':128**-0.5,'state_v_first':False,'use_beta_sigmoid_in_kernel':False}
    with torch.inference_mode():
        print('rwsp_gate: fla_chunk',file=sys.stderr,flush=True)
        output,actual=chunk(*(x[:,:length] for x in gpu[:3]),g=gpu[3][:,:length],beta=gpu[4][:,:length],
            initial_state=initial.to('cuda'),**kwargs)
        torch.cuda.synchronize()
        if actual.dtype!=torch.float32 or output.dtype!=torch.bfloat16: raise ValueError('FLA output/state dtype differs')
        check={'stage':'chunk','output':agreement(output,expected,protocol),'state':agreement(actual,state,protocol)}
        report['fla']['checks'].append(check)
        if not check['output']['passed'] or not check['state']['passed']: raise ValueError('FLA chunk reference mismatch')
        for index in range(length,length+protocol['fla_continuation_tokens']):
            print('rwsp_gate: fla_cached_'+str(index-length+1),file=sys.stderr,flush=True)
            expected,state=reference(tuple(x[:,index:index+1] for x in inputs),state)
            output,actual=recurrent(*(x[:,index:index+1].contiguous() for x in gpu[:3]),
                g=gpu[3][:,index:index+1].contiguous(),beta=gpu[4][:,index:index+1].contiguous(),
                initial_state=actual.clone(),**kwargs)
            torch.cuda.synchronize()
            if actual.dtype!=torch.float32 or output.dtype!=torch.bfloat16: raise ValueError('FLA output/state dtype differs')
            check={'stage':'cached_'+str(index-length+1),'output':agreement(output,expected,protocol),
                'state':agreement(actual,state,protocol)}
            report['fla']['checks'].append(check)
            if not check['output']['passed'] or not check['state']['passed']: raise ValueError('FLA cached reference mismatch')
    report['fla']['passed']=True
