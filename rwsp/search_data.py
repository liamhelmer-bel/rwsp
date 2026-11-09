"""Trusted deterministic arithmetic data; never pass its manifest to the editor."""
import hashlib
import itertools
import json
from pathlib import Path
import random
import re

from rwsp.splits import SPLITS, build_manifest, input_digest

BINS = ("0", "1-2", "3-9", "10-30")
GROUPS_PER_BIN = {"reward": 4, "held_out": 4, "final": 16}
QUESTION = re.compile(r"Compare (\d+) \+ (\d+) with (\d+) \+ (\d+)\.")


def group_key(left: int, right: int) -> str:
    return "sum-%03d-%03d" % tuple(sorted((left, right)))


def difference_bin(difference: int) -> str:
    for label, lower, upper in (("0", 0, 0), ("1-2", 1, 2), ("3-9", 3, 9), ("10-30", 10, 30)):
        if lower <= difference <= upper:
            return label
    raise ValueError("sum difference outside registered bins")


def _decompositions(total: int) -> list[tuple[int, int]]:
    return [(a, total-a) for a in range(10, 50) if 10 <= total-a <= 49]


def _eligible(excluded: set[str]) -> dict[str, list[tuple[int, int]]]:
    groups = {label: [] for label in BINS}
    for left in range(20, 99):
        for right in range(left, min(98, left+30)+1):
            if left == right and len(_decompositions(left)) < 2:
                continue
            if group_key(left, right) not in excluded:
                groups[difference_bin(right-left)].append((left, right))
    return groups


def _examples(pair: tuple[int, int], rng: random.Random) -> list[dict]:
    left, right = pair
    if left == right:
        options = list(itertools.product(_decompositions(left), repeat=2))
        operands = rng.sample(options, 2)
    else:
        operands = [(rng.choice(_decompositions(left)), rng.choice(_decompositions(right))),
                    (rng.choice(_decompositions(right)), rng.choice(_decompositions(left)))]
    rows = []
    for index, ((a, b), (c, d)) in enumerate(operands):
        answer = "A" if a+b > c+d else "B" if a+b < c+d else "C"
        rows.append({"id": f"{group_key(left, right)}-v{index}",
                     "input": f"Compare {a} + {b} with {c} + {d}.", "answer": answer})
    return rows


def _parse(row: dict) -> tuple[int, int, int, int]:
    match = QUESTION.fullmatch(row["input"])
    if not match:
        raise ValueError("input does not match registered arithmetic template")
    a, b, c, d = map(int, match.groups())
    if any(value < 10 or value > 49 for value in (a, b, c, d)):
        raise ValueError("operand outside registered range")
    expected = "A" if a+b > c+d else "B" if a+b < c+d else "C"
    if row["answer"] != expected:
        raise ValueError("incorrect generated arithmetic label")
    return a, b, c, d


def _describe(rows_by_split: dict[str, list[dict]]) -> dict:
    groups, digests, sums, expressions = {}, {}, {}, {}
    seen = set()
    for split in SPLITS:
        groups[split], digests[split] = {}, {}
        sums[split], expressions[split] = set(), set()
        for row in rows_by_split[split]:
            a, b, c, d = _parse(row)
            key = group_key(a+b, c+d)
            info = groups[split].setdefault(key, {"bin": difference_bin(abs(a+b-c-d)), "ids": []})
            info["ids"].append(row["id"])
            digests[split][row["id"]] = input_digest(row["input"])
            sums[split].update((a+b, c+d))
            expressions[split].update((tuple(sorted((a, b))), tuple(sorted((c, d)))))
        _validate_groups(groups[split], GROUPS_PER_BIN[split])
        if seen.intersection(groups[split]):
            raise ValueError("semantic group collision across splits")
        seen.update(groups[split])
    overlaps = {}
    for first, second in itertools.combinations(SPLITS, 2):
        overlaps[f"{first}:{second}"] = {
            "individual_sums": len(sums[first] & sums[second]),
            "addend_expressions": len(expressions[first] & expressions[second]),
        }
    return {"groups": groups, "normalized_input_sha256": digests, "overlap_counts": overlaps}


def _validate_groups(groups: dict, quota: int) -> None:
    if len(groups) != quota*4:
        raise ValueError("incorrect semantic group count")
    for label in BINS:
        if sum(info["bin"] == label for info in groups.values()) != quota:
            raise ValueError("incorrect difficulty-bin mix")
    for key, info in groups.items():
        if len(info["ids"]) != 2 or key in {group_key(20, 20), group_key(98, 98)}:
            raise ValueError("ineligible group or incorrect variant count")


def generate(output: Path, seed: int = 0, excluded_groups=()) -> dict:
    """Create a new dataset directory, with no model calls or content on stdout.

    The caller must commit the returned manifest before training or selection.
    Exclusions carry every group from consumed predecessor final splits.
    """
    if type(seed) is not int or not isinstance(output, Path):
        raise ValueError("seed must be an integer and output must be a Path")
    excluded = set(excluded_groups)
    if any(not isinstance(key, str) or not re.fullmatch(r"sum-\d{3}-\d{3}", key) for key in excluded):
        raise ValueError("invalid excluded group key")
    rng = random.Random(seed)
    pools = _eligible(excluded)
    for pool in pools.values():
        if len(pool) < sum(GROUPS_PER_BIN.values()):
            raise ValueError("eligible group pool exhausted; a new task range needs a new protocol")
        rng.shuffle(pool)
    rows_by_split = {}
    for split in SPLITS:
        rows_by_split[split] = []
        for label in BINS:
            for _ in range(GROUPS_PER_BIN[split]):
                rows_by_split[split].extend(_examples(pools[label].pop(), rng))
    description = _describe(rows_by_split)
    output.mkdir(parents=True, exist_ok=False)
    paths = {split: output/f"{split}.jsonl" for split in SPLITS}
    for split, path in paths.items():
        path.write_text("".join(json.dumps(row, sort_keys=True)+"\n" for row in rows_by_split[split]), encoding="utf-8")
    manifest = {"schema_version": 1, "generator": {
        "name": "arithmetic-sum-comparison-v1", "seed": seed,
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "operand_min": 10, "operand_max": 49, "eligible_equality_keys": 77,
        "variants_per_group": 2, "excluded_groups": sorted(excluded)},
        "split_manifest": build_manifest(paths), **description}
    (output/"manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    return manifest


def verify(directory: Path) -> dict:
    """Trusted full-data preflight: rederive labels, grouping, mix and overlap."""
    manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    paths = {split: directory/f"{split}.jsonl" for split in SPLITS}
    if manifest["split_manifest"] != build_manifest(paths):
        raise ValueError("split manifest mismatch")
    rows = {split: [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            for split, path in paths.items()}
    for key, value in _describe(rows).items():
        if manifest[key] != value:
            raise ValueError(f"group sidecar mismatch: {key}")
    if manifest["generator"]["source_sha256"] != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError("generator source changed; create a successor experiment")
    excluded = set(manifest["generator"]["excluded_groups"])
    if any(excluded.intersection(groups) for groups in manifest["groups"].values()):
        raise ValueError("consumed predecessor group reused")
    return manifest


def load_split(directory: Path, name: str) -> list[dict]:
    """Read only a named split after full preflight has frozen/verified the directory.

    This function does not open other splits. The controller runs verify once in
    trusted preparation, then passes only reward rows to adaptation workers.
    """
    if name not in SPLITS:
        raise ValueError("unknown split")
    path = directory/f"{name}.jsonl"
    manifest = json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    from rwsp.splits import read_split
    info, _ = read_split(path)
    if manifest["split_manifest"]["splits"][name] != info:
        raise ValueError("split manifest mismatch")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != info["sha256"]:
        raise ValueError("split changed while reading")
    return [json.loads(line) for line in raw.decode("utf-8").splitlines()]
