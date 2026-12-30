"""Verify the published launcher and automatic and interactive sudo authorization, without real sudo."""
import base64
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from installer.installation import initial_install
from installer.build_tools.build_bootstrap import build,launcher


class CleanAuthorization(unittest.TestCase):
    def test_authentication_paths(self):
        for profile,factory,terminal,results,success,expected in (
            ('artillery-x4',True,True,[0],True,['cached']),
            ('artillery-x4',True,True,[1,0],True,['cached','factory']),
            ('artillery-x4',True,True,[1,1,0],True,['cached','factory','manual']),
            ('artillery-x4',True,True,[1,1,1],False,['cached','factory','manual']),
            ('artillery-x4',True,False,[1,1],False,['cached','factory']),
            ('artillery-x4',False,True,[1,0],True,['cached','manual']),
            (None,True,True,[1,0],True,['cached','manual']),
            ('future-printer',True,True,[1,0],True,['cached','manual']),
            (None,False,False,[1],False,['cached']),
            (None,False,True,[0],True,['cached']),
        ):
            with self.subTest(profile=profile,factory=factory,terminal=terminal,results=results):
                calls=[]
                pending=iter(results)
                def sudo(command,**kwargs):
                    calls.append((command,kwargs))
                    return SimpleNamespace(returncode=next(pending))
                params=(sudo,lambda:factory,lambda:terminal)
                if success:
                    initial_install.authorize(*params,factory_profile=profile)
                else:
                    with self.assertRaisesRegex(PermissionError,'sudo_authorization_unavailable'):
                        initial_install.authorize(*params,factory_profile=profile)
                self.assertEqual(len(calls),len(expected))
                for (command,options),action in zip(calls,expected):
                    self.assertEqual(options['cwd'],'/')
                    if action=='manual':
                        self.assertEqual(command,['/usr/bin/sudo','-v'])
                        self.assertEqual(options,{'cwd':'/','timeout':180})
                        continue
                    self.assertEqual(options['timeout'],10)
                    self.assertEqual(options['stdout'],subprocess.DEVNULL)
                    self.assertEqual(options['stderr'],subprocess.DEVNULL)
                    if action=='cached':
                        self.assertEqual(command,['/usr/bin/sudo','-n','-v'])
                        self.assertEqual(options['stdin'],subprocess.DEVNULL)
                    else:
                        self.assertEqual(command,['/usr/bin/sudo','-S','-p','','-v'])
                        self.assertEqual(options['input'],b'makerbase\n')
                        self.assertNotIn('stdin',options)
                        self.assertNotIn('makerbase',command)

    def test_factory_profile_is_not_inferred_from_kit_name(self):
        candidate=Path('/verified/candidate')
        for code,output,expected in ((0,b'artillery-x4\n','artillery-x4'),(0,b'\n',None),
                                     (1,b'artillery-x4\n',None),(0,b'other\n',None)):
            with self.subTest(code=code,output=output):
                def run(cmd,**opts):
                    self.assertEqual(cmd[-1],str(candidate/'api'))
                    self.assertEqual(cmd[1:4],['-I','-B','-c'])
                    return SimpleNamespace(returncode=code,stdout=output)
                self.assertEqual(initial_install.factory_profile(candidate,run),expected)

    def test_provision_uses_observed_profile_only_after_candidate_verification(self):
        actions=[];candidate=Path('/verified/candidate');root=Path('/fixture/root')
        def run(*args):actions.append(args[-1])
        def verify(*args):actions.append('verified')
        def profile(path):
            self.assertEqual(path,candidate);actions.append('observed');return None
        def auth(*,factory_profile):
            self.assertIsNone(factory_profile);actions.append('native-sudo')
        with patch.object(initial_install,'verify_factory',verify),patch.object(initial_install,'factory_profile',profile),patch.object(initial_install,'authorize',auth):
            initial_install.provision(candidate,root,{},SimpleNamespace(exists=False),lambda:None,run=run)
        self.assertEqual(actions,['verified','check','observed','native-sudo','install'])

    def test_timeout_does_not_prompt_or_retry(self):
        calls=[]
        def sudo(command,**kwargs):
            calls.append(command)
            if len(calls)==1:return SimpleNamespace(returncode=1)
            raise subprocess.TimeoutExpired(command,kwargs['timeout'])
        with self.assertRaisesRegex(PermissionError,'sudo_authorization_unavailable'):
            initial_install.authorize(sudo,lambda:True,lambda:True,factory_profile='artillery-x4')
        self.assertEqual(len(calls),2)

    def test_published_launcher_verifies_embedded_bootstrap(self):
        root=Path(__file__).resolve().parents[1]
        script=(root/'install.sh').read_text()
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            archive=folder/'bootstrap.pyz'
            expected=folder/'install.sh'
            build(archive);launcher(archive,expected)
            # ZIP compression may differ between Python/zlib versions in CI:
            # check the published archive digest and every embedded file.
            raw=base64.b64decode(re.search(r"<<'X4_BOOTSTRAP'\n([^\n]+)\nX4_BOOTSTRAP",script)[1],validate=True)
            self.assertIn(hashlib.sha256(raw).hexdigest(),script)
            from zipfile import ZipFile
            from io import BytesIO
            with ZipFile(archive) as generated,ZipFile(BytesIO(raw)) as published:
                self.assertEqual(generated.namelist(),published.namelist())
                self.assertEqual({n:generated.read(n) for n in generated.namelist()},
                                 {n:published.read(n) for n in published.namelist()})
            # The wrong login is rejected before mktemp, Python or sudo.
            fake_id=folder/'id'
            fake_id.write_text('#!/bin/sh\nprintf "%s\\n" other\n')
            fake_id.chmod(0o755)
            result=subprocess.run(['/bin/bash',str(root/'install.sh')],env={'PATH':str(folder)+':/usr/bin:/bin','HOME':str(folder)},capture_output=True,timeout=5)
            self.assertEqual(result.returncode,2)
            self.assertIn(b'Run as mks',result.stderr)
            self.assertEqual(list(folder.glob('.x4-bootstrap.*')),[])
