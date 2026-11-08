"""Problem-clustered paired summaries; missing answers never become zeros."""
import random
from statistics import mean


def repetition(text: str) -> dict:
    """Local telemetry: repeated four-word positions in last 200 words (not mcqa parity)."""
    words = text.split()[-200:]
    phrases = [tuple(words[i:i+4]) for i in range(max(0,len(words)-3))]
    counts = {}
    for phrase in phrases:
        counts[phrase] = counts.get(phrase,0) + 1
    share = sum(counts[p] >= 3 for p in phrases) / len(phrases) if phrases else 0.0
    return {'repeated_fourgram_position_share':share, 'repetitive_end':share >= .5}


def paired_summary(records: list[dict], ids: list[str], samples: int, bootstrap_seed: int = 0) -> dict:
    """Require every paired problem/sample before reporting an effect or bootstrap CI."""
    expected = {(item,arm,sample) for item in ids for arm in ['base','patch'] for sample in range(samples)}
    observed = {(r['id'],r['arm'],r['sample']) for r in records if r['status']=='ok'}
    if observed != expected or len(records) != len(expected):
        return {'complete':False,'expected_completions':len(expected),
                'completed_completions':len(observed),'missing_completions':len(expected-observed),
                'accuracy':None,'paired_difference':None,'paired_ci95':None}
    scores = {(r['id'],r['arm'],r['sample']):int(r['correct']) for r in records}
    arm_means = {arm:mean(scores[item,arm,s] for item in ids for s in range(samples)) for arm in ['base','patch']}
    deltas = [mean(scores[item,'patch',s]-scores[item,'base',s] for s in range(samples)) for item in ids]
    rng = random.Random(bootstrap_seed)
    resamples = sorted(mean(rng.choices(deltas,k=len(deltas))) for _ in range(10000))
    return {'complete':True,'expected_completions':len(expected),'completed_completions':len(expected),
            'missing_completions':0,'accuracy':arm_means,'paired_difference':mean(deltas),
            'paired_ci95':[resamples[249],resamples[9749]],'bootstrap_clusters':len(ids),
            'truncation_share':{arm:mean(r['finish_reason']=='length' for r in records if r['arm']==arm) for arm in arm_means},
            'repetition_share':{arm:mean(r['repetitive_end'] for r in records if r['arm']==arm) for arm in arm_means}}
