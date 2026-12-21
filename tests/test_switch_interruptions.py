"""Filesystem-only interruption matrix; never operate on a printer."""
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_switch
from installer import activate as a
from uninstaller import remove_runtime
from installer.installation import place_runtime as layout


class Interruptions(unittest.TestCase):
    def assert_runtime(self, f, available=True):
        result = subprocess.run([sys.executable, '-B', '-c', 'import runtime_paths'],
                                cwd=str(f.app/'core'), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        self.assertEqual(result.returncode == 0, available, result.stderr.decode())

    def fixture(self, f, upgrade):
        if upgrade:
            layout.split(f.app, layout.LEGACY)
        else:
            layout.split(f.app)
        (a.p.storage(f.app, 'data')/'personal').write_text('kept')
        a.p.state_file(f.app, '.server-mode').write_text('offline')
        return {name: a.identity(f.root/name) if (f.root/name).exists() else None
                for name in layout.STORAGE_LAYOUT+('download','app')}

    def assert_restored(self, f, before):
        for name, old in before.items():
            path = f.root/name
            self.assertEqual(a.identity(path) if path.exists() else None, old, name)
        self.assertTrue(f.service.running)
        self.assertFalse((f.root/a.PENDING).exists())
        self.assertEqual((a.p.storage(f.app,'data')/'personal').read_text(),'kept')
        self.assertEqual(a.p.state_file(f.app,'.server-mode').read_text(),'offline')
        a.switch_runtime.validate(f.app)
        self.assert_runtime(f)

    def test_interruption_after_every_transfer(self):
        transfer = a.switch_runtime.transfer
        for upgrade in (False, True):
            names = layout.STORAGE_LAYOUT+(('download',) if upgrade else ())+('app',)
            for name in names:
                with self.subTest(upgrade=upgrade, name=name):
                    f = test_switch.Switch()
                    f.setUp()
                    try:
                        before = self.fixture(f, upgrade)
                        def interrupt(live, *args):
                            transfer(live, *args)
                            if live.relative_to(f.root).as_posix() == name:
                                raise RuntimeError('power loss')
                        with patch.object(a.switch_runtime,'transfer',side_effect=interrupt), \
                                patch.object(a,'recover',side_effect=RuntimeError('power loss')):
                            with self.assertRaisesRegex(RuntimeError,'power loss'):
                                a.activate(f.root,f.service,f.prepare,upgrade=upgrade)
                        self.assertTrue((f.root/a.PENDING).is_file())
                        if not upgrade or name=='app':
                            self.assert_runtime(f, name=='app')
                        a.recover(f.root,f.service)
                        self.assert_restored(f,before)
                    finally:
                        f.doCleanups()

    def test_recovery_repeatedly_interrupted(self):
        f = test_switch.Switch()
        f.setUp()
        self.addCleanup(f.doCleanups)
        before = self.fixture(f,False)
        f.service.fail = True
        with patch.object(a,'recover',side_effect=RuntimeError('power loss')):
            with self.assertRaisesRegex(RuntimeError,'power loss'):
                a.activate(f.root,f.service,f.prepare)
        f.service.fail = False
        transfer = a.switch_runtime.transfer
        def interrupt(live,*args):
            transfer(live,*args)
            raise RuntimeError('power loss during recovery')
        with patch.object(a.switch_runtime,'transfer',side_effect=interrupt):
            for _ in layout.STORAGE_LAYOUT+('app',):
                with self.assertRaisesRegex(RuntimeError,'during recovery'):
                    a.recover(f.root,f.service)
                self.assertTrue((f.root/a.PENDING).is_file())
        a.recover(f.root,f.service)
        self.assert_restored(f,before)

    def test_removal_preserves_changed_runtime_files(self):
        f = test_switch.Switch()
        f.setUp()
        self.addCleanup(f.doCleanups)
        layout.split(f.app)
        paths = ('api/start_HTTP_server.py','adapter/adapter_runtime.py',
                 'printer_data/printer_data.py','installer/activate.py',
                 'installer/update/components.py','uninstaller/cleanup.py')
        kept = {}
        for relative in paths:
            path = f.root/relative
            kept[path] = path.read_bytes()+b'\n# local change\n'
            path.write_bytes(kept[path])
        extra=f.root/'api/local.txt'
        extra.write_text('local')
        with patch.object(remove_runtime,'become_owner'):
            remove_runtime.remove(f.root,'app')
        for path, content in kept.items():
            self.assertEqual(path.read_bytes(),content)
        self.assertEqual(extra.read_text(),'local')
        self.assertFalse((f.root/'api/http_server/routes.py').exists())
