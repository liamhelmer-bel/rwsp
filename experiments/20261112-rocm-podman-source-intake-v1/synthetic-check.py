"""Private synthetic fixtures only. Never launches a service or accesses future ROOT."""
import ast
from contextlib import ExitStack
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
REPO=HERE.parent.parent
sys.path.insert(0,str(REPO))
from rwsp import rocm_source_intake_contract as c
from rwsp import rocm_source_intake_admission as a
from rwsp import rocm_prepare_provenance as p
from rwsp.targets import canonical_json


class PreludeTests(unittest.TestCase):
    def exercise(self,fail=None,status=None):
        recipe=json.loads((HERE/'execution-recipe.json').read_bytes())
        events=[]
        state={'uid':(0,0,0),'gid':(0,0,0),'groups':[0]}
        fake_sys=SimpleNamespace()
        def operation(name,value=None):
            def call(*args):
                events.append(name)
                if fail==name:
                    raise PermissionError('synthetic refusal')
                if name=='setgroups':state['groups']=args[0]
                if name=='setresgid':state['gid']=args
                if name=='setresuid':state['uid']=args
                return value
            return call
        fake_os=SimpleNamespace(environ={'SSLKEYLOGFILE':'SYNTHETIC-DO-NOT-WRITE'},setgroups=operation('setgroups'),setresgid=operation('setresgid'),setresuid=operation('setresuid'),
            getresuid=lambda:state['uid'],getresgid=lambda:state['gid'],getgroups=lambda:state['groups'],
            sched_setaffinity=operation('affinity'),sched_getaffinity=lambda _: {1,2},umask=operation('umask'),
            O_RDONLY=0,O_NOFOLLOW=1,O_CLOEXEC=2,open=operation('proc-open',7),close=operation('proc-close'),
            read=operation('proc-read',status or b'CapEff:\t0000000000000000\nCapPrm:\t0000000000000000\nCapInh:\t0000000000000000\nCapAmb:\t0000000000000000\nCapBnd:\t00000000000000c0\nNoNewPrivs:\t1\n'))
        fake_resource=SimpleNamespace(setrlimit=operation('limit'),RLIMIT_AS=1,RLIMIT_CPU=2,RLIMIT_FSIZE=3,RLIMIT_CORE=4,RLIMIT_NOFILE=5)
        def run_path(path,run_name):
            self.assertEqual(state,{'uid':(1001,)*3,'gid':(1004,)*3,'groups':[1002,1004,1005]})
            self.assertEqual(fake_sys._rwsp_source_started,123.5)
            self.assertEqual(fake_os.environ,{'HOME':'/home/openclaw','LANG':'C.UTF-8','PATH':'/usr/bin:/bin'})
            self.assertEqual(fake_sys.argv,[str(c.ROOT/'experiments'/c.ATTEMPT/'unit-gate.py')])
            self.assertEqual(path,fake_sys.argv[0]);self.assertEqual(run_name,'__main__')
            events.append('repository-read')
        def imported(name,*args):
            events.append('import:'+name)
            if name=='runpy':
                self.assertEqual(state['uid'],(1001,)*3)
                self.assertLess(events.index('proc-read'),len(events)-1)
            return {'os':fake_os,'sys':fake_sys,'resource':fake_resource,'time':SimpleNamespace(monotonic=operation('clock',123.5)),
                    'runpy':SimpleNamespace(run_path=run_path)}[name]
        scope={'__builtins__':dict(vars(__import__('builtins')),__import__=imported)}
        try:
            exec(compile(recipe['unit_argv'][-1],'<SYNTHETIC TRUSTED PRELUDE>','exec'),scope)
        except PermissionError:
            if fail is None:raise
        return events

    def test_drop_clock_and_privilege_order_before_repository_read(self):
        events=self.exercise()
        self.assertLess(events.index('clock'),events.index('limit'))
        self.assertLess(events.index('setgroups'),events.index('setresgid'))
        self.assertLess(events.index('setresgid'),events.index('setresuid'))
        self.assertLess(events.index('setresuid'),events.index('proc-open'))
        self.assertLess(events.index('proc-read'),events.index('import:runpy'))
        self.assertEqual(events[-1],'repository-read')

    def test_each_credential_failure_prevents_repository_read(self):
        for failure in ('setgroups','setresgid','setresuid','proc-read'):
            with self.subTest(failure=failure):
                self.assertNotIn('repository-read',self.exercise(failure))

    def test_any_retained_capability_or_missing_nnp_prevents_repository_read(self):
        good={'CapEff':'0000000000000000','CapPrm':'0000000000000000','CapInh':'0000000000000000','CapAmb':'0000000000000000','CapBnd':'00000000000000c0','NoNewPrivs':'1'}
        for key in good:
            wrong=dict(good)
            wrong[key]='0' if key=='NoNewPrivs' else '0000000000000001'
            status=''.join(key+':\t'+value+'\n' for key,value in wrong.items()).encode()
            with self.subTest(key=key),self.assertRaises(AssertionError):
                self.exercise(status=status)

    def test_no_repository_operation_in_root_prelude(self):
        recipe=json.loads((HERE/'execution-recipe.json').read_bytes())
        tree=ast.parse(recipe['unit_argv'][-1])
        imports=[x.name for n in ast.walk(tree) if isinstance(n,ast.Import) for x in n.names]
        self.assertEqual(imports,['os','sys','time','resource','runpy'])
        self.assertEqual(recipe['service_properties']['CPUQuotaPeriodSec'],'100ms')
        self.assertEqual(recipe['service_properties']['CapabilityBoundingSet'],'CAP_SETUID CAP_SETGID')
        self.assertEqual(recipe['service_properties']['TasksMax'],'2')


class FrozenBindingTests(unittest.TestCase):
    def test_real_full_toml_source_reviews_and_private_synthetic_approval(self):
        # The full frozen protocol and all 178 real accepted source files are used.
        # Only live process/cgroup/bootstrap identity is synthetic. Review/human
        # fixture records are explicitly labelled and cannot authorize production.
        payload=(HERE/'protocol.toml').read_bytes()
        protocol=tomllib.loads(payload.decode())
        self.assertEqual(set(protocol),{'intake','source_manifest','reviews'})
        self.assertEqual(canonical_json(protocol['intake']),canonical_json(c.fixed_protocol()))
        original_root=c.ROOT
        with tempfile.TemporaryDirectory(prefix='rwsp-SYNTHETIC-source-intake-',dir=REPO) as directory,ExitStack() as stack:
            fixture=Path(directory)
            for row in json.loads((REPO/'docs/phase4/rocm-source-intake-accepted-source-manifest.json').read_bytes())['files']:
                target=fixture/row['path'];target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes((REPO/row['path']).read_bytes())
            def mapped(path):
                return fixture/Path(path).relative_to(original_root)
            for path,actual in ((c.ACCEPTED,REPO/'docs/phase4/rocm-source-intake-accepted-source-manifest.json'),
                    (c.REVIEW,REPO/'docs/phase4/rocm-source-intake-code-review.json'),
                    (c.DESIGN,REPO/'docs/phase4/rocm-source-provenance-intake-design-review.json'),
                    (c.CODE_RAW,Path('/home/openclaw/repos/rwsp-phase4-rocm-source-intake-builder/runs/reviews/rocm-source-intake-code-accepted-v3.jsonl'))):
                target=mapped(path);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(actual.read_bytes())
            def private_write(path,data):
                target=mapped(path);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data);target.chmod(0o600)
            private_write(c.PROTOCOL,payload)
            raw=b'SYNTHETIC FIXTURE PROTOCOL REVIEW ONLY; NOT ACTUAL CLAUDE OR HUMAN AUTHORIZATION\n'
            private_write(c.PROTOCOL_RAW,raw)
            seal=canonical_json({'status':'GO','protocol_sha256':p.sha(payload),'raw_sha256':p.sha(raw),'raw_size_bytes':len(raw),'fixture':'SYNTHETIC ONLY'})
            private_write(c.PROTOCOL_REVIEW,seal)
            approval=canonical_json({'schema_version':1,'approved':True,'approval_reference':'SYNTHETIC PRIVATE FIXTURE ONLY - NO HUMAN ANSWER',
                'approval_text_sha256':p.sha(b'SYNTHETIC NO AUTHORIZATION'),'protocol_sha256':p.sha(payload),'urls':list(c.URLS),'caps_sha256':p.sha(canonical_json(c.fixed_protocol()))})
            private_write(c.APPROVAL,approval)
            proxy=SimpleNamespace(**{name:getattr(c,name) for name in dir(c) if not name.startswith('__')})
            proxy.ROOT=fixture
            original_read=p.read;original_private=p.private
            stack.enter_context(patch.object(p,'read',side_effect=lambda path,limit,deadline:original_read(mapped(path) if Path(path).is_relative_to(original_root) else path,limit,deadline)))
            stack.enter_context(patch.object(p,'private',side_effect=lambda contract,path,kind:original_private(contract,mapped(path) if Path(path).is_relative_to(original_root) else path,kind)))
            stack.enter_context(patch.object(a,'c',proxy))
            stack.enter_context(patch.object(a,'__file__',str(fixture/'rwsp/rocm_source_intake_admission.py')))
            stack.enter_context(patch.object(a.sys,'executable',str(c.PYTHON)))
            stack.enter_context(patch.object(a.sys,'flags',SimpleNamespace(isolated=1,no_site=1,dont_write_bytecode=1)))
            stack.enter_context(patch.object(a.sys,'argv',['SYNTHETIC']))
            stack.enter_context(patch.object(a.sys,'pycache_prefix',str(c.EVIDENCE/'bytecode-disabled')))
            stack.enter_context(patch.object(a.sys,'_rwsp_source_started',time.monotonic(),create=True))
            stack.enter_context(patch.object(a.sys,'modules',{'rwsp':SimpleNamespace(__file__=str(fixture/'rwsp/__init__.py'))}))
            stack.enter_context(patch.object(a,'_self_credentials'))
            properties={'owned_unit':c.UNIT,'path':c.CGROUP,'memory_max':c.AS_BYTES,'memory_swap_max':0,'cpu_max':'100000 100000','pids_max':2,'no_new_privileges':True}
            stack.enter_context(patch.object(a,'cgroup',return_value=properties))
            stack.enter_context(patch.object(a.identity,'source_commit',return_value='b2e53b5'+'0'*33))
            stack.enter_context(patch.object(a.ipc,'process_identity',return_value={'start':777}))
            stack.enter_context(patch.object(a.ipc,'cgroup_of',return_value=c.CGROUP))
            # Avoid even an existence probe of future EVIDENCE/bytecode paths.
            real_exists=os.path.lexists
            stack.enter_context(patch.object(os.path,'lexists',side_effect=lambda path:real_exists(mapped(path) if Path(path).is_relative_to(original_root) else path)))
            records=p.source_files(proxy,protocol,time.monotonic()+30)
            self.assertEqual(len(records),178)
            self.assertEqual(a._reviews(protocol,payload,records,time.monotonic()+30),p.sha(seal))
            expected={'execution_head':'b2e53b5'+'0'*33,'tracked_clean':True,'source_sha256':p.sha(canonical_json(records)),
                'protocol_sha256':p.sha(payload),'protocol_review_sha256':p.sha(seal),'worker_argv_sha256':p.sha(canonical_json(c.bootstrap(True))),
                'cgroup':properties,'controller':{'pid':os.getpid(),'start':777},'unit_user_uid':c.UID,'unit_group_gid':c.GID,'approval_record_sha256':p.sha(approval)}
            private_write(c.EXTERNAL,canonical_json(expected))
            admitted=a.admission(time.monotonic()+30)
            self.assertEqual(admitted['protocol_sha256'],p.sha(payload))
            self.assertEqual(admitted['source_sha256'],p.sha(canonical_json(records)))
            bad=copy.deepcopy(expected);bad['controller']['start']=778
            private_write(c.EXTERNAL,canonical_json(bad))
            with self.assertRaises(PermissionError):a.admission(time.monotonic()+30)
            private_write(c.EXTERNAL,canonical_json(expected))
            (fixture/'rwsp/rocm_source_intake_contract.py').write_bytes(b'SYNTHETIC DRIFT')
            with self.assertRaises(ValueError):a.admission(time.monotonic()+30)


if __name__=='__main__':
    unittest.main(verbosity=2)
