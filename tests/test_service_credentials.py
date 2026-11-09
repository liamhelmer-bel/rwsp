"""Mocked credential diagnostic tests: no service or identity mutation occurs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp import sandbox
from rwsp.service_credentials import diagnostic_command, frozen_policy, parse_dump, run_diagnostic, RUNTIME

DUMP = '''uid: 0
euid: 0
suid: 0
gid: 0
egid: 0
sgid: 0
Supplementary groups: [none]
no_new_privs: 1
Effective capabilities: setuid,setgid
Permitted capabilities: setuid,setgid
Inheritable capabilities: [none]
Ambient capabilities: [none]
Capability bounding set: all
Securebits: [none]
'''


class CredentialDiagnosticTests(unittest.TestCase):
    def test_exact_fixed_dump_replaces_only_main_and_monitor(self):
        bundle = Path('/tmp/fixed/bundle')
        unit = 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service'
        original = sandbox.service_command(RUNTIME, bundle, unit)
        command = diagnostic_command(bundle, unit)
        self.assertEqual(command[-4:], ['/usr/bin/setpriv', '--dump', '--dump', '--dump'])
        expected = original[:original.index('/usr/bin/setpriv')]
        expected = [item for item in expected if not item.startswith('--property=ExecStopPost=')]
        self.assertEqual(command[:-4], expected)
        self.assertFalse(any('--reuid' in item or '--regid' in item or 'python3' in item or 'bwrap' in item
                             for item in command if not item.startswith('--property=BindReadOnlyPaths=')))
        self.assertIn('--property=NoNewPrivileges=yes', command)
        self.assertIn('--property=RestrictSUIDSGID=yes', command)
        for mutation in ('suffix', 'monitor'):
            broken = original.copy()
            if mutation == 'suffix':
                broken[-1] = '/job/other.py'
            else:
                broken = [item for item in broken if not item.startswith('--property=ExecStopPost=')]
            with patch('rwsp.sandbox.service_command', return_value=broken):
                with self.assertRaises(ValueError):
                    diagnostic_command(bundle, unit)

    def test_parse_requires_complete_unique_numeric_credentials(self):
        self.assertEqual(parse_dump(DUMP)['euid'], 0)
        for bad in (DUMP.replace('euid: 0\n', ''), DUMP + 'euid: 0\n', DUMP.replace('euid: 0', 'euid: root')):
            with self.assertRaises(ValueError):
                parse_dump(bad)

    def test_failed_preparation_consumes_attempt_and_never_launches(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'result.json'
            with patch('rwsp.operational.committed_protocol', return_value={}), patch('rwsp.sandbox._capture') as launch:
                result = run_diagnostic(Path('/unused'), output)
            launch.assert_not_called()
            self.assertFalse(result['complete'])
            self.assertFalse(json.loads(output.read_text())['containment_attestation'])
            with self.assertRaises(FileExistsError):
                run_diagnostic(Path('/unused'), output)

    def test_observation_and_negative_preserved_without_attestation(self):
        for status, text in (('ok', DUMP), ('error', 'setpriv: failed')):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                protocol = Path(directory) / 'protocol.toml'; protocol.write_text('fixed')
                output = Path(directory) / 'result.json'
                capture = {'status': status, 'stdout': text.encode(), 'stderr': b'diagnostic',
                           'cleanup': {'confirmed': True}, 'observed_limits': {}, 'controller_errors': []}
                with patch('rwsp.operational.committed_protocol', return_value=frozen_policy()), patch('rwsp.provenance.capture', return_value={'code_commit': 'fixed'}), patch('rwsp.sandbox._capture', return_value=capture):
                    result = run_diagnostic(protocol, output)
                self.assertEqual(result['complete'], status == 'ok')
                self.assertFalse(result['accepted'])
                self.assertFalse(result['containment_attestation'])
                self.assertEqual(json.loads(output.read_text())['stdout'], text)
                self.assertNotIn('interrupted', result.get('error', ''))
