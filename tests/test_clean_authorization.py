"""Verify the published launcher and noninteractive sudo authorization, without real sudo."""
import base64
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from installer.online_update import initial_install
from installer.online_update.build_bootstrap import build,launcher


class CleanAuthorization(unittest.TestCase):
    def test_authentication_paths(self):
        for result in (0,1,77):
            with self.subTest(result=result):
                calls=[]
                def sudo(command,**kwargs):
                    calls.append((command,kwargs))
                    return SimpleNamespace(returncode=result)
                if result:
                    with self.assertRaisesRegex(PermissionError,'sudo_authorization_required_run_sudo_v_in_putty'):
                        initial_install.authorize(sudo)
                else:
                    initial_install.authorize(sudo)
                self.assertEqual(len(calls),1)
                command,options=calls[0]
                self.assertEqual(command,['/usr/bin/sudo','-n','-v'])
                self.assertEqual(options['stdin'],subprocess.DEVNULL)
                self.assertEqual(options['cwd'],'/')
                self.assertEqual(options['timeout'],10)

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
