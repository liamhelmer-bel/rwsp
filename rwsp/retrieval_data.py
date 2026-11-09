"""Trusted, offline preparation for the frozen retrieval-readiness study."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from rwsp.splits import SPLITS, build_manifest

SEED = 20261109
GROUP_COUNTS = {"reward": 36, "held_out": 36, "final": 72}
INSTRUCTION = "Read the records. Return only the value for the queried key: A, B, or C."


def prepare(output: Path) -> dict:
    """Generate disjoint synthetic groups without a model or external data."""
    output.mkdir(parents=True, exist_ok=False)
    groups = {}
    all_keys = set()
    for split in SPLITS:
        rows = []
        groups[split] = []
        for index in range(GROUP_COUNTS[split]):
            gold = "ABC"[index % 3]
            duplicate = "ABC"[(index // 3) % 3]
            position = (index // 9) % 4
            keys = ["key_" + hashlib.sha256(
                f"{SEED}:{split}:{index}:{slot}".encode()
            ).hexdigest()[:12] for slot in range(4)]
            if len(set(keys)) != 4 or all_keys.intersection(keys):
                raise ValueError("key collision")
            all_keys.update(keys)
            remaining = list("ABC" + duplicate)
            remaining.remove(gold)
            # Fixed hash order varies distractors without consulting model output.
            remaining.sort(key=lambda value: hashlib.sha256(
                f"{SEED}:{split}:{index}:{value}".encode()).digest())
            values = remaining[:]
            values.insert(position, gold)
            mapping = dict(zip(keys, values, strict=True))
            query = keys[position]
            group_id = f"retrieval-{split}-{index:03d}"
            ids = []
            for variant, order in enumerate((keys, list(reversed(keys)))):
                row_id = f"{group_id}-order-{variant}"
                prompt = INSTRUCTION + "\nRecords:\n" + "\n".join(
                    f"{key}: {mapping[key]}" for key in order
                ) + f"\nQuery: {query}\nValue:"
                rows.append({"id": row_id, "input": prompt, "answer": gold})
                ids.append(row_id)
            groups[split].append({"id": group_id, "row_ids": ids})
        (output / f"{split}.jsonl").write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    return {"schema_version": 1, "generator": "rwsp.retrieval_data.prepare",
            "generator_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "code_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True).strip(),
            "seed": SEED, "group_counts": GROUP_COUNTS, "variants_per_group": 2,
            "split_paths": {name: f"artifacts/phase3/retrieval-v1/{name}.jsonl" for name in SPLITS},
            "split_manifest": build_manifest({name: output / f"{name}.jsonl" for name in SPLITS}),
            "groups": groups,
            "disjointness": {"distinct_keys": len(all_keys), "overlapping_keys": 0},
            "preparation_scope": "Trusted generation/hash preparation reads all synthetic splits; runtime opens reward only."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    manifest = prepare(args.output)
    with args.manifest.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()
