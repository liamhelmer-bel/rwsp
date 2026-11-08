"""Reproduce Phase 1 dataset comparison from pinned released evaluation artifacts."""
import gzip
import json
from pathlib import Path


def compare(root: Path) -> dict:
    dataset=[json.loads(line) for line in (root/'math500/test.jsonl').read_text().splitlines()]
    by_id={row['unique_id']:row for row in dataset}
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
            'answers_match':all(row['answer']==by_id[row['id']]['answer'] for row in references),
            'unverified_answer_count':500-len(references)}
    return result


if __name__=='__main__':
    print(json.dumps(compare(Path('artifacts/phase1')),indent=2))
