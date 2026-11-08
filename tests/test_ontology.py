import unittest
from pathlib import Path

from ontology import validate

ROOT = Path(__file__).resolve().parents[1]


def node(**over):
    base = dict(
        id="n1", type="Claim", label="l", evidence="source_claim_unverified",
        detail="d", sources=["README.md"], recorded="2026-11-08",
    )
    base.update(over)
    return base


def graph(nodes, edges=()):
    schema = validate.load(ROOT)["ontology"]
    return {"ontology": schema, "nodes": nodes, "edges": list(edges)}


class RepositoryOntology(unittest.TestCase):
    def test_real_ontology_is_valid(self):
        self.assertEqual(validate.check(validate.load(ROOT), ROOT), [])


class Rules(unittest.TestCase):
    def errors(self, nodes, edges=()):
        return validate.check(graph(nodes, edges), ROOT)

    def test_minimal_graph_is_valid(self):
        self.assertEqual(self.errors([node()]), [])

    def test_duplicate_id(self):
        self.assertTrue(any("duplicate" in e for e in self.errors([node(), node()])))

    def test_unverified_claim_cannot_be_a_measured_result(self):
        bad = node(id="r1", type="Result", evidence="source_claim_unverified")
        self.assertTrue(any("not allowed for class Result" in e for e in self.errors([bad])))

    def test_result_requires_lineage(self):
        r = node(id="r1", type="Result", evidence="measured_local")
        self.assertTrue(any("needs an edge" in e for e in self.errors([r])))
        exp = node(id="e1", type="Experiment", evidence="planned")
        edge = dict(subject="r1", predicate="derived_from", object="e1")
        self.assertEqual(self.errors([r, exp], [edge]), [])

    def test_complete_experiment_needs_result(self):
        exp = node(id="e1", type="Experiment", evidence="planned", status="complete")
        self.assertTrue(any("no Result" in e for e in self.errors([exp])))

    def test_unresolved_and_unknown_predicate_edges(self):
        errs = self.errors([node()], [dict(subject="n1", predicate="uses", object="ghost")])
        self.assertTrue(any("unresolved" in e for e in errs))
        n2 = node(id="n2")
        errs = self.errors([node(), n2], [dict(subject="n1", predicate="loves", object="n2")])
        self.assertTrue(any("unknown predicate" in e for e in errs))

    def test_missing_source_file_and_generated_prefix(self):
        self.assertTrue(any("missing repository source" in e
                            for e in self.errors([node(sources=["nope.md"])])))
        self.assertEqual(self.errors([node(sources=["data/anything.json"])]), [])

    def test_bad_date_and_status(self):
        self.assertTrue(any("ISO date" in e for e in self.errors([node(recorded="yesterday")])))
        self.assertTrue(any("unknown status" in e for e in self.errors([node(status="done")])))

    def test_every_class_has_an_evidence_rule(self):
        g = graph([node()])
        del g["ontology"]["allowed_evidence"]["Run"]
        self.assertTrue(any("no allowed_evidence" in e for e in validate.check(g, ROOT)))


if __name__ == "__main__":
    unittest.main()
