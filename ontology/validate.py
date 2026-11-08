"""Validate the RWSP ontology: structure, evidence policy, references and source paths.

Run from the repository root:  python -m ontology.validate
"""
from datetime import date
from pathlib import Path
import sys
import tomllib

REQUIRED_NODE_FIELDS = ("id", "type", "label", "evidence", "detail", "sources", "recorded")
STATUSES = {"planned", "running", "complete", "abandoned"}
# A Result or Run is an execution record, so it must say what it executed or belongs to.
LINEAGE_PREDICATES = {"derived_from", "evaluates", "part_of"}


def load(root: Path) -> dict:
    return tomllib.loads((root / "ontology" / "knowledge.toml").read_text())


def check(graph: dict, root: Path) -> list[str]:
    """Return every problem found (empty list means valid)."""
    errors: list[str] = []
    schema = graph["ontology"]
    classes = set(schema["classes"])
    predicates = set(schema["predicates"])
    evidence_classes = set(schema["evidence_classes"])
    allowed = {cls: set(ev) for cls, ev in schema["allowed_evidence"].items()}
    generated = tuple(schema.get("generated_prefixes", ()))
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])

    for cls, ev in allowed.items():
        if cls not in classes:
            errors.append(f"allowed_evidence names unknown class: {cls}")
        if not ev <= evidence_classes:
            errors.append(f"allowed_evidence[{cls}] has unknown evidence: {sorted(ev - evidence_classes)}")
    for cls in classes - set(allowed):
        errors.append(f"class has no allowed_evidence entry: {cls}")

    ids: dict[str, dict] = {}
    for node in nodes:
        nid = node.get("id", "<missing id>")
        missing = [f for f in REQUIRED_NODE_FIELDS if not node.get(f)]
        if missing:
            errors.append(f"{nid}: missing fields {missing}")
            continue
        if nid in ids:
            errors.append(f"{nid}: duplicate node id")
        ids[nid] = node
        if node["type"] not in classes:
            errors.append(f"{nid}: unknown class {node['type']}")
        elif node["evidence"] not in allowed.get(node["type"], set()):
            errors.append(f"{nid}: evidence '{node['evidence']}' is not allowed for class {node['type']}")
        if node["evidence"] not in evidence_classes:
            errors.append(f"{nid}: unknown evidence class {node['evidence']}")
        if "status" in node and node["status"] not in STATUSES:
            errors.append(f"{nid}: unknown status {node['status']}")
        try:
            date.fromisoformat(node["recorded"])
        except ValueError:
            errors.append(f"{nid}: recorded must be an ISO date, got {node['recorded']!r}")
        for source in node["sources"]:
            if source.startswith(("https://", "http://")):
                continue
            if generated and source.startswith(generated):
                continue  # untracked runtime evidence may be absent on another checkout
            if not (root / source).is_file():
                errors.append(f"{nid}: missing repository source {source}")

    seen_edges = set()
    outgoing: dict[str, set[str]] = {}
    inbound: dict[str, list[dict]] = {}
    for edge in edges:
        s, p, o = edge.get("subject"), edge.get("predicate"), edge.get("object")
        if s not in ids or o not in ids:
            errors.append(f"unresolved edge: {edge}")
            continue
        if p not in predicates:
            errors.append(f"unknown predicate: {edge}")
        if (s, p, o) in seen_edges:
            errors.append(f"duplicate edge: {(s, p, o)}")
        seen_edges.add((s, p, o))
        outgoing.setdefault(s, set()).add(p)
        inbound.setdefault(o, []).append(ids[s])

    for nid, node in ids.items():
        if node["type"] in {"Result", "Run"} and not (outgoing.get(nid, set()) & LINEAGE_PREDICATES):
            errors.append(f"{nid}: {node['type']} needs an edge from {sorted(LINEAGE_PREDICATES)}")
        if node["type"] == "Experiment" and node.get("status") == "complete":
            if not any(src["type"] == "Result" for src in inbound.get(nid, [])):
                errors.append(f"{nid}: complete Experiment has no Result deriving from it")
    return errors


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    graph = load(root)
    errors = check(graph, root)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Ontology valid: {len(graph['nodes'])} typed nodes, {len(graph['edges'])} edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
