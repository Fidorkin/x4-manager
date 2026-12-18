"""Exercise the unpacked installer against real, unprivileged HTTP processes."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from installer import activate as a
from installer.package import package
from installer.build import bootstrap,build


class LocalService:
    def __init__(self,app):
        self.app=app
        self.proc=None
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            self.port=sock.getsockname()[1]

    def control(self,verb):
        if verb=='stop':
            if self.proc is not None:
                if self.proc.poll() is None:
                    self.proc.terminate()
                self.proc.wait(timeout=5)
                self.proc=None
            return
        if self.proc is None:
            entry=self.app/'api/start_HTTP_server.py'
            if not entry.is_file():
                entry=self.app/'core/api_server.py'
            self.proc=subprocess.Popen([sys.executable,'-B',str(entry),'--port',str(self.port)],
                                        cwd=str(self.app/'core'),stderr=subprocess.DEVNULL)

    def verify(self,app):
        info=a.p.read(a.p.release_file(app,'build_info.json'))
        for _ in range(60):
            if self.proc.poll() is not None:
                break
            if a.health('127.0.0.1',self.port,info):
                return
            time.sleep(.05)
        raise RuntimeError('Unhealthy local process')


class HttpSwitch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.app=self.root/'app'
        dist=self.root/'dist'
        package(dist)
        self.kit=self.root/'kit'
        with zipfile.ZipFile(str(next(dist.glob('x4.manager-*.zip')))) as archive:
            archive.extractall(str(self.kit))
        self.service=LocalService(self.app)
        self.addCleanup(self.service.control,'stop')
        mock=patch.object(a.c,'idle')
        mock.start()
        self.addCleanup(mock.stop)

    def prepare(self,new,old):
        subprocess.check_call([sys.executable,'-B','installer/stage.py',str(new),'--from-tree',str(old)],cwd=str(self.kit))

    def test_from_legacy(self):
        bootstrap(self.app)
        (self.app/'.server-mode').write_text('offline')
        card=self.app/'modules/system/system-klipper'
        card.rename(self.app/'modules/equipment/system-klipper')
        self.service.control('start')
        slot=a.activate(self.root,self.service,self.prepare)
        self.assertTrue((slot/'modules/equipment/system-klipper').is_dir())
        self.assertTrue((self.app/'core/modules/equipment/klipper').is_dir())
        self.service.verify(self.app)

    def test_startup_error_restores_process(self):
        build(self.app)
        previous=a.identity(self.app)
        (self.kit/'core/api_server.py').write_text('raise RuntimeError("Simulated startup failure")')
        self.service.control('start')
        with self.assertRaisesRegex(RuntimeError,'Unhealthy local process'):
            a.activate(self.root,self.service,self.prepare)
        self.assertEqual(a.identity(self.app),previous)
        self.service.verify(self.app)

    def test_bad_css_rolls_back(self):
        build(self.app)
        previous=a.identity(self.app)
        (self.kit/'core/web/app.css').write_text('broken')
        self.service.control('start')
        with self.assertRaisesRegex(RuntimeError,'Unhealthy local process'):
            a.activate(self.root,self.service,self.prepare)
        self.assertEqual(a.identity(self.app),previous)
        self.service.verify(self.app)
