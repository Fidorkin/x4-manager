"""Progress tests: no system package changes, no root operations."""
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock
sys.path[:0] = [str(Path(__file__).resolve().parents[1]/name) for name in ('api','installer/update')]
from operations import operation_progress as p
from rdp.packages import rdp_packages as packages
from rdp.packages import rdp_repositories as repositories

class Handler:
    def __init__(self, stream=None):
        self.wfile=stream if stream is not None else io.BytesIO()
    def send_response(self,status): self.status=status
    def send_header(self,*args): pass
    def _security_headers(self): pass
    def end_headers(self): pass

class Progress(unittest.TestCase):
    def test_stream_and_filter(self):
        handler=Handler()
        def work(progress):
            progress('check');progress('check')
            p.helper_stage('X4-PROGRESS download',progress)
            p.helper_stage('X4-PROGRESS /etc/private',progress)
            p.helper_stage('untrusted subprocess output',progress)
            progress('unpack')
            return {'ok':True}
        p.respond(handler,work)
        self.assertTrue(handler.close_connection)
        self.assertEqual([json.loads(line) for line in handler.wfile.getvalue().splitlines()],
                         [{'stage':'check'},{'stage':'download'},{'stage':'unpack'},{'result':{'ok':True}}])

    def test_disconnect_does_not_cancel(self):
        class Lost:
            def write(self,data): raise BrokenPipeError()
        effect=[]
        def work(progress):
            progress('check');effect.append('continued');progress('verify')
            return {'ok':True}
        p.respond(Handler(Lost()),work)
        self.assertEqual(effect,['continued'])

    def test_subprocess_progress_and_timeout(self):
        observed=[]
        code=p.consume([sys.executable,'-c','import sys; sys.stdout.write("X4-PROGRESS down"); sys.stdout.flush(); sys.stdout.write("load\\nUnpacking xrdp\\n");sys.stdout.flush()'],5,observed.append)
        self.assertEqual(code,0)
        self.assertEqual(observed,['X4-PROGRESS download','Unpacking xrdp'])
        with self.assertRaises(subprocess.TimeoutExpired):
            p.consume([sys.executable,'-c','import time; time.sleep(2)'],0.05,observed.append)

    def test_apt_actual_messages(self):
        report=dict(debian='10',package='absent',unit='not-found',port_listening=False)
        stages=[]
        def consume(args,timeout,callback,**kwargs):
            for line in ('Get:1 package','Preparing to unpack ...','Unpacking xrdp','Setting up xrdp'):
                callback(line)
            return 0
        with patch.object(repositories,'status',return_value='archive'),patch.object(packages.diag,'inspect',return_value=report),patch.object(packages.diag,'package_state',return_value='installed'),patch.object(packages,'run',return_value='Inst xrdp (1 Debian)'),patch.object(p,'consume',side_effect=consume):
            packages.apply('install',Mock(),progress=stages.append)
        self.assertEqual(stages,['check','apt_plan','apt_apply','download','unpack','unpack','configure','verify'])

if __name__=='__main__': unittest.main()
