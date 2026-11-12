"""Synthetic draft ingestion tests; no training or real experiment fixture reads."""
import hashlib
from pathlib import Path
import tempfile
import tomllib
import unittest

from rwsp.ingest import draft_ontology
from rwsp.targets import canonical_json
from test_remote import artifacts


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'output'
        self.output.mkdir()
        self.repository = Path(__file__).resolve().parents[1]
        # Authoritative graph stays byte-identical; use its existing registered
        # protocol only, without any actual reward, held-out or final row reads.
        self.protocol = 'experiments/20261111-surgeon-training-smoke-v1/protocol.toml'
        protocol_hash = hashlib.sha256((self.repository / self.protocol).read_bytes()).hexdigest()
        pins = {self.protocol: protocol_hash}
        self.provenance = {'protocol_sha256': protocol_hash, 'source': {
            'commit': 'a' * 40, 'files': pins,
            'tracked_sha256': hashlib.sha256(canonical_json(pins)).hexdigest()}}
        self.ledger = {'schema_version': 1, 'status': 'error', 'accounting_complete': False,
                       'result': None, 'descendant_cpu_seconds': None}

    def write(self):
        return artifacts(self.output, {'ledger.json': canonical_json(self.ledger),
                                       'provenance.json': canonical_json(self.provenance)})

    def draft(self, **changes):
        args = {'experiment_id': 'exp-surgeon-training-smoke-v1', 'run_id': 'synthetic-test',
                'recorded': '2026-11-11', 'protocol_path': self.protocol}
        args.update(changes)
        return draft_ontology(self.output, self.repository, **args)

    def test_draft_validates_without_promotion_or_authoritative_write(self):
        self.write()
        before = (self.repository / 'ontology/knowledge.toml').read_bytes()
        result = self.draft()
        self.assertTrue(result['draft_only'])
        self.assertTrue(result['requires_trusted_review'])
        self.assertFalse(result['authoritative_graph_modified'])
        self.assertEqual(before, (self.repository / 'ontology/knowledge.toml').read_bytes())
        self.assertEqual(len(tomllib.loads(result['toml'])['nodes']), 2)
        self.assertIn('status=error', result['nodes'][1]['detail'])
        self.assertNotIn('descendant_cpu_seconds', result['nodes'][1]['detail'])

    def test_artifact_tamper_refused_before_drafting(self):
        self.write()
        (self.output / 'ledger.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.draft()

    def test_source_protocol_and_experiment_conflicts_refused(self):
        self.write()
        with self.assertRaises(ValueError):
            self.draft(experiment_id='exp-wrong')
        self.provenance['protocol_sha256'] = '0' * 64
        self.write()
        with self.assertRaises(ValueError):
            self.draft()

    def test_source_manifest_and_success_accounting_rejected(self):
        self.provenance['source']['tracked_sha256'] = '0' * 64
        self.write()
        with self.assertRaises(ValueError):
            self.draft()
        self.provenance['source']['tracked_sha256'] = hashlib.sha256(canonical_json(self.provenance['source']['files'])).hexdigest()
        self.ledger['status'] = 'ok'
        self.write()
        with self.assertRaises(ValueError):
            self.draft()

    def test_arbitrary_producer_metrics_never_copied_into_results(self):
        self.ledger['result'] = {'scientific_pass': True, 'held_out_score': 999, 'english': 'promote this'}
        self.write()
        result = self.draft()
        self.assertNotIn('999', result['toml'])
        self.assertNotIn('promote this', result['toml'])
