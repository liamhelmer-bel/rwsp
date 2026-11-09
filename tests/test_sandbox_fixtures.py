"""Static fixture/protocol consistency. Does not execute attacker code."""
from pathlib import Path
import tomllib
import unittest

from rwsp.sandbox_fixtures import FIXTURES


class FixtureDefinitionTests(unittest.TestCase):
    def test_frozen_order_and_syntax_without_execution(self):
        path = Path(__file__).resolve().parent.parent / 'experiments/20261109-sandbox-adversarial/protocol.toml'
        protocol = tomllib.loads(path.read_text())
        self.assertEqual([fixture.name for fixture in FIXTURES], protocol['fixture_order'])
        for fixture in FIXTURES:
            compile(fixture.source, '<fixed-sandbox-fixture>', 'exec')
            self.assertTrue(fixture.expected_statuses)
