"""Synthetic external guard tests. Never inspect or invoke the fixed target/service."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).parent
sys.path.append(str(HERE.parents[1]))
from rwsp.rocm_prepare_early import decode as accepted_decode


class GuardTests(unittest.TestCase):
    def exercise(self, stderr, capture_error=False):
        guard = runpy.run_path(str(HERE / 'launch.py'), run_name='synthetic_guard')
        main = guard['main']
        g = main.__globals__
        root, directory = g['ROOT'], g['DIRECTORY']
        events, receipts = [], []
        admission = {'execution_head': 'fixture', 'protocol_sha256': g['PROTOCOL_SHA']}
        c = types.SimpleNamespace(EVIDENCE=root/'runs/fixture', META_CAP=65536)

        class Clients:
            ambiguous = False
            def __init__(self):
                self.records = []
            def run(self, argv, deadline, seconds, cap):
                self.assert_capture_cap = cap
                if cap != 512 or seconds != 615:
                    raise AssertionError('production controller capture limits')
                self.records.append({'stdout_bytes': 0, 'stderr_bytes': len(stderr)})
                events.append('controller_exit')
                if capture_error:
                    raise RuntimeError('untrusted raw capture failure')
                return 1, b'', stderr
            def cleanup(self, deadline):
                events.append('cleanup')
                return {'confirmed_absent': True, 'errors': []}
            def close(self):
                events.append('close')

        class Service:
            def __init__(self, binding, clients):
                pass
            def show(self, deadline):
                return {}

        def module(name, **attributes):
            value = types.ModuleType(name)
            value.__file__ = str(root/'rwsp'/(name.rsplit('.',1)[-1]+'.py'))
            value.__dict__.update(attributes)
            return value

        final = {'source_admission': admission, 'status':'failed', 'cleanup':{'confirmed':True},
                 'error':'ValueError', 'api':None}
        p = module('rwsp.rocm_prepare_provenance', admission=lambda *a:admission,
                   read=lambda *a:json.dumps(final).encode())
        clients_module = module('rwsp.rocm_prepare_clients', Clients=Clients)
        service_module = module('rwsp.rocm_prepare_service', Service=Service,
            task_absence=lambda *a:[], counters=lambda *a:{})
        def decode(stdout, err, code):
            if events[-2:] != ['cleanup', 'close']:
                raise AssertionError('decode preceded owned cleanup/close')
            events.append('decode')
            return accepted_decode(stdout, err, code)
        package = module('rwsp', rocm_prepare_provenance=p,
                         rocm_prepare_clients=clients_module, rocm_prepare_service=service_module)
        modules = {'rwsp':package, p.__name__:p, clients_module.__name__:clients_module,
            service_module.__name__:service_module,
            'rwsp.rocm_prepare_binding':module('rwsp.rocm_prepare_binding', _CLOSURE_V5=c),
            'rwsp.rocm_prepare_environment':module('rwsp.rocm_prepare_environment', failure_category=lambda e:type(e).__name__),
            'rwsp.rocm_prepare_early':module('rwsp.rocm_prepare_early', decode=decode)}
        g.update(sys=types.SimpleNamespace(flags=types.SimpleNamespace(optimize=0, isolated=1,
            no_site=1,dont_write_bytecode=1), executable=g['INTERPRETER'],argv=['fixture'],path=[]),
            os=types.SimpleNamespace(path=types.SimpleNamespace(lexists=lambda p:False)),
            __file__=str(directory/'launch.py'),source_before_imports=lambda *a:None,
            external_inputs=lambda *a:{'execution_head':'fixture'},consume_external=lambda *a:None,
            prelaunch=lambda *a:{'execution_head':'fixture','prelaunch_admission':admission,'argv':['fixture']},
            exclusive=receipts.append)
        with patch.dict(sys.modules, modules), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(),1)
        self.assertEqual(len(receipts),1)
        self.assertEqual(events,['controller_exit','cleanup','close','decode'])
        self.assertFalse(receipts[0]['scientific_acceptance'])
        self.assertFalse(receipts[0]['retry_authorized'])
        return receipts[0]

    def test_valid_channel_only_after_cleanup(self):
        raw=b'RWSP_EARLY_V4 {"schema":1,"stage":"disk_floor","category":"ValueError"}\n'
        r=self.exercise(raw)
        self.assertEqual(r['early_diagnostic']['state'],'available')
        self.assertEqual(r['early_diagnostic']['stage'],'disk_floor')
        self.assertEqual(r['early_diagnostic']['stderr_bytes'],len(raw))
        self.assertNotEqual(r['status'],'success')

    def test_arbitrary_text_discarded(self):
        raw=b'private synthetic payload /do/not/publish\n'
        r=self.exercise(raw)
        self.assertEqual(r['early_diagnostic']['state'],'unknown')
        self.assertIsNone(r['early_diagnostic']['stage'])
        self.assertEqual(r['early_diagnostic']['parse_status'],'invalid')
        self.assertNotIn('private synthetic',json.dumps(r))
        self.assertNotIn('/do/not/publish',json.dumps(r))

    def test_capture_failure_has_no_exact_counts(self):
        r=self.exercise(b'x'*513,capture_error=True)
        self.assertEqual(r['early_diagnostic']['parse_status'],'capture_failed')
        for name in ('stage','category','stdout_bytes','stderr_bytes','controller_returncode'):
            self.assertIsNone(r['early_diagnostic'][name])
        for name in ('stdout_bytes','stderr_bytes'):
            self.assertIsNone(r['external_clients'][0][name])
        self.assertNotIn('untrusted raw capture failure',json.dumps(r))


if __name__ == '__main__':
    unittest.main()
