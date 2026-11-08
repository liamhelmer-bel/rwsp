"""Trusted preflight for frozen JSONL splits; never expose this to the surgeon."""

import hashlib
import json
from pathlib import Path
import unicodedata

SPLITS = ("reward", "held_out", "final")


def input_digest(text: str) -> str:
    """Normalize Unicode, line endings and outer whitespace, preserving indentation."""
    normalized = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def read_split(path: Path) -> tuple[dict, list[tuple[str, str]]]:
    """Hash exactly the bytes parsed, and return sample IDs and input digests."""
    raw = path.read_bytes()
    samples = []
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            raise ValueError(f"{path}:{number}: blank record")
        record = json.loads(line)
        if not isinstance(record, dict) or set(record) != {"id", "input", "answer"}:
            raise ValueError(f"{path}:{number}: expected id, input, answer only")
        if any(not isinstance(value, str) or not value.strip() for value in record.values()):
            raise ValueError(f"{path}:{number}: fields must be nonempty strings")
        samples.append((record["id"], input_digest(record["input"])))
    if not samples:
        raise ValueError(f"{path}: empty split")
    return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw), "count": len(samples)}, samples


def build_manifest(paths: dict[str, Path]) -> dict:
    """Require all three disjoint splits. Do not include questions or answers in output."""
    if set(paths) != set(SPLITS):
        raise ValueError("exactly reward, held_out and final splits are required")
    seen_ids: set[str] = set()
    seen_inputs: set[str] = set()
    manifest = {"schema_version": 1, "splits": {}}
    for name in SPLITS:
        info, samples = read_split(paths[name])
        for sample_id, digest in samples:
            if sample_id in seen_ids or digest in seen_inputs:
                raise ValueError(f"{name}: duplicate sample ID or input (within or across splits)")
            seen_ids.add(sample_id)
            seen_inputs.add(digest)
        manifest["splits"][name] = info
    return manifest


def verify_manifest(manifest: dict, paths: dict[str, Path]) -> None:
    """Recheck disjointness and fail on any byte, count, schema or split change."""
    if manifest != build_manifest(paths):
        raise ValueError("split manifest mismatch; restore frozen data or create a new experiment")
