"""Fixed-selector admission regressions; synthetic metadata only."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp import training_smoke as smoke
from rwsp.container_bundle import run_argv
from rwsp.targets import canonical_json
from tests import test_phase4_accounting as accounting


class DevptsTests(unittest.TestCase):
    def test_each_followup_requires_its_exact_cpu_host_at_both_gates(self):
        for selected in ('accounting', 'devpts'):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as temporary:
                source, output, image, ledger, host, identity, _ = accounting.FollowupIdentityTests().fixture(Path(temporary), selected)
                other = 'devpts' if selected == 'accounting' else 'accounting'
                invalids = [dict(host, experiment_id=smoke._experiment_id(other)),
                            dict(host, experiment_id=smoke._experiment_id('original')),
                            dict(host, protocol_sha256='0' * 64), dict(host, source={}),
                            dict(host, source=dict(host['source'], commit='0' * 40)),
                            dict(host, source=dict(host['source'], tracked_sha256='0' * 64)),
                            dict(host, backend='container_cpu'), dict(host, accounting_complete=False),
                            dict(host, status='error')]
                if selected == 'devpts':
                    invalids += [dict(host, remaining_descendants=None), dict(host, remaining_descendants=[123])]
                for invalid in invalids:
                    ledger.write_bytes(canonical_json(invalid))
                    with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                        run_argv(image, source, output, ledger, selected)
                    with patch.object(smoke, 'ROOT', source), self.assertRaises(ValueError):
                        smoke._verify_protocol(source / 'sourcebundle.json', ledger, selected, identity)

    def test_exact_devpts_delta_to_frozen_original_argv(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, output, image, ledger, _, _, _ = accounting.FollowupIdentityTests().fixture(Path(temporary), 'devpts')
            expected = run_argv(image, source, output, ledger)
            expected[4:4] = ['--cidfile', str(output / 'container.cid'),
                             '--sysctl=net.ipv4.ping_group_range=65534 65534', '--mount',
                             'type=devpts,destination=/dev/pts,uid=65534,gid=65534,mode=0600,max=16',
                             '--http-proxy=false']
            expected[expected.index('--output') + 1] = '/workspace/runs/phase4-container-devpts-v1'
            expected.append('--followup-devpts')
            self.assertEqual(run_argv(image, source, output, ledger, 'devpts'), expected)
            self.assertFalse(list(output.iterdir()))

    def test_host_ledger_json_is_strict_before_planning(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, output, image, ledger, host, _, _ = accounting.FollowupIdentityTests().fixture(Path(temporary), 'devpts')
            for invalid in [b'[]', b'null', b'{"status":"error","status":"ok"}',
                            json.dumps(dict(host, extra=float('nan'))).encode(),
                            json.dumps(dict(host, extra=float('inf'))).encode()]:
                ledger.write_bytes(invalid)
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    run_argv(image, source, output, ledger, 'devpts')

    def test_devpts_bundle_protocol_latches_and_default_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, _, _, _, _, identity, protocol = accounting.FollowupIdentityTests().fixture(root, 'devpts')
            self.assertEqual(smoke.source_identity(source, source / 'sourcebundle.json', 'devpts'), identity)
            with self.assertRaises(ValueError):
                smoke.source_identity(source, source / 'sourcebundle.json', 'accounting')
            with patch.object(smoke, 'ROOT', source), patch.object(smoke.subprocess, 'check_output', return_value=protocol) as git:
                smoke._verify_protocol(None, None, 'devpts', identity)
                self.assertEqual(git.call_args.args[0], ['git', 'show', f'HEAD:{smoke.DEVPTS_PROTOCOL}'])
            for bundled in (False, True):
                output = source / 'runs' / ('container' if bundled else 'host')
                with patch.object(smoke, 'ROOT', source), patch.object(smoke, 'source_identity', return_value=identity), \
                     patch.object(smoke, '_verify_protocol', return_value=protocol), \
                     patch.object(Path, 'read_text', return_value='MemAvailable: 99999999 kB\n'):
                    smoke._preflight(output, source / 'sourcebundle.json' if bundled else None, None, 'devpts')
                suffix = '.container.attempt.json' if bundled else '.attempt.json'
                latch = json.loads((source / 'runs' / ('phase4-surgeon-devpts-v1' + suffix)).read_bytes())
                self.assertEqual(latch['experiment_id'], 'exp-surgeon-devpts-smoke-v1')
                self.assertEqual(latch['protocol_sha256'], smoke.digest(protocol))
                self.assertEqual(json.loads((output / 'provenance.json').read_bytes())['experiment_id'], latch['experiment_id'])
        with patch.object(smoke.sys, 'argv', ['smoke', 'run', '--followup-devpts']), \
             patch.object(smoke, 'run', return_value={}) as run, patch('builtins.print'):
            smoke.main()
        self.assertEqual(run.call_args.args, (smoke.ROOT / 'runs/phase4-surgeon-devpts-v1', None, None, 'devpts'))

    def test_flags_are_exclusive_and_selector_has_no_arbitrary_path(self):
        parser = argparse.ArgumentParser()
        smoke.add_selection_arguments(parser)
        with patch('sys.stderr'), self.assertRaises(SystemExit):
            parser.parse_args(['--followup-accounting', '--followup-devpts'])
        for invalid in (True, False, 'elsewhere/protocol.toml'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                smoke._protocol_path(invalid)
