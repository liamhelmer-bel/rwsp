"""Reproduce Phase 1 dataset comparison from pinned released evaluation artifacts."""
import gzip
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent.parent


def compare(root: Path) -> dict:
    dataset=[json.loads(line) for line in (root/'math500/test.jsonl').read_text().splitlines()]
    by_id={row['unique_id']:row for row in dataset}
    if len(dataset)!=500 or len(by_id)!=500: raise ValueError('expected 500 unique dataset records')
    result={}
    for arm in ['p50c','unedited']:
        parts=root/'upstream/exp8_math/eval'/arm/'parts'
        rows=sum([json.loads(path.read_text()) for path in sorted(parts.glob('math500_*/math500_per_problem.json'))],[])
        references=[]
        for path in sorted(parts.glob('math500_*/math500_first_samples.jsonl.gz')):
            with gzip.open(path,'rt') as stream: references.extend(map(json.loads,stream))
        result[arm]={'released_problem_count':len(rows),
            'ids_match_all_500':len(rows)==500 and {row['id'] for row in rows}==set(by_id),
            'released_first_sample_answers_available':len(references),
            'answers_match':all(row['answer']==by_id[row['id']]['answer'] for row in references) if references else None,
            'unverified_answer_count':500-len(references)}
    return result


if __name__=='__main__':
    sys.path.insert(0,str(ROOT))
    from rwsp.operational import verify_files
    verify_files(ROOT/'docs/phase1/inputs.json')
    print(json.dumps(compare(ROOT/'artifacts/phase1'),indent=2))
