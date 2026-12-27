"""No real network or system services are contacted by these tests."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from installer.progress.terminal import Terminal, choose_language, save_language, saved_language
from installer.progress.status import follow
from installer.system.service_control import manager_url

class TerminalProgress(unittest.TestCase):
    def test_non_interactive_language_and_storage(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);(root/'data/installer').mkdir(parents=True)
            save_language(root,'ru')
            self.assertEqual(saved_language(root),'ru')
            self.assertEqual(choose_language(root,io.StringIO(),io.StringIO()),'en')

    def test_bytes_elapsed_and_heartbeat(self):
        now=[0.0];out=io.StringIO()
        terminal=Terminal('ru',out,lambda:now[0])
        terminal.report('download_bytes','x4.core',0,2048)
        now[0]=1;terminal.report('download_bytes','x4.core',1024,2048)
        now[0]=2;terminal.report('download_bytes','x4.core',2048,2048)
        now[0]=8;terminal.heartbeat();terminal.finish('completed')
        text=out.getvalue()
        self.assertIn('50%',text);self.assertIn('1.0 KiB/s',text)
        self.assertIn('100%',text);self.assertIn('Операция выполняется',text)
        self.assertIn('8.0 s',text)

    def test_stale_status_not_success(self):
        now=[0.0];out=io.StringIO()
        terminal=Terminal('en',out,lambda:now[0])
        with patch('installer.progress.status.snapshot',return_value=('old',{'operation':'update','phase':'completed'})):
            self.assertEqual(follow(Path('/fixture'),'update','old',terminal,lambda:False,
              lambda seconds:now.__setitem__(0,now[0]+seconds),lambda:now[0]),('unknown_status',''))

    def test_wait_for_confirmed_new_status(self):
        now=[0.0];terminal=Terminal('en',io.StringIO(),lambda:now[0])
        def snapshot(root):
            return ('new',{'operation':'update','phase':'completed'}) if now[0]>=1 else ('old',None)
        with patch('installer.progress.status.snapshot',side_effect=snapshot):
            self.assertEqual(follow(Path('/fixture'),'update','old',terminal,lambda:now[0]<1,
              lambda seconds:now.__setitem__(0,now[0]+seconds),lambda:now[0]),('completed',''))

    def test_verified_url_uses_expected_installed_versions(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);(root/'installer').mkdir()
            (root/'installer/build_info.json').write_text(json.dumps(dict(installer_version='0.49.0-dev',core_version='a',api_version='b')))
            class Response:
                status=200
                def read(self,limit):
                    return json.dumps(dict(manager_id='x4-manager',installer_version='0.49.0-dev',version='a',api_version='b')).encode()
            class Connection:
                def __init__(self,*args,**kwargs):pass
                def request(self,method,path):self.path=path
                def getresponse(self):return Response()
                def close(self):pass
            self.assertEqual(manager_url(root,lambda:['192.168.1.2'],Connection),'http://192.168.1.2:8088/')
