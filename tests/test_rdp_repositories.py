"""Only temporary APT files; mock all APT network operations."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import sys
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/name) for name in ('api','installer/update')]
from rdp.packages import rdp_repositories as r

FACTORY='deb http://deb.debian.org/debian buster main contrib non-free\ndeb http://deb.debian.org/debian buster-updates main\ndeb http://deb.debian.org/debian buster-backports main\ndeb http://security.debian.org buster/updates main\n'
THIRD='deb http://apt.armbian.com buster main\n# deb http://deb.debian.org/debian buster main\n'
class Repositories(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'apt';self.root.mkdir()
        self.source=self.root/'sources.list';self.source.write_text(FACTORY+THIRD)
        self.backups=Path(tmp.name)/'copies'
        p=patch.object(r,'debian_version',return_value='10');p.start();self.addCleanup(p.stop)
    def test_transform(self):
        new,changed,entries=r.transform(FACTORY+THIRD)
        self.assertTrue(changed)
        self.assertEqual(len(entries),4)
        self.assertTrue(new.endswith(THIRD))
        self.assertIn('https://archive.debian.org/debian-security buster/updates',new)
        self.assertFalse(r.transform(new)[1])
    def test_success(self):
        with patch.object(r,'refresh') as refresh:
            r.repair(Mock(),self.root,self.backups,os.getuid())
            refresh.assert_called_once()
        self.assertIn('archive.debian.org',self.source.read_text())
        self.assertEqual(next(self.backups.glob('apt-*/0.list')).read_text(),FACTORY+THIRD)
        self.assertEqual(r.plan(self.root,os.getuid())[0],{})
    def test_failure_retains_source(self):
        with patch.object(r,'refresh',side_effect=RuntimeError('network')):
            with self.assertRaises(RuntimeError):r.repair(Mock(),self.root,self.backups,os.getuid())
        self.assertEqual(self.source.read_text(),FACTORY+THIRD)
    def test_unsafe_and_changed(self):
        self.source.write_text(FACTORY.replace('deb http','deb [trusted=yes] http',1))
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
        self.source.write_text(FACTORY)
        def changed(*args):self.source.write_text(THIRD)
        with patch.object(r,'refresh',side_effect=changed):
            with self.assertRaises(RuntimeError):r.repair(Mock(),self.root,self.backups,os.getuid())
        self.assertEqual(self.source.read_text(),THIRD)
    def test_no_insecure_flags(self):
        with patch.object(r,'run',side_effect=['','xrdp:\n  Candidate: 1\nxorgxrdp:\n  Candidate: 2']) as run:
            r.refresh(r.transform(FACTORY)[2],self.root)
            cmd=run.call_args_list[0].args[0]
            self.assertIn('Acquire::AllowInsecureRepositories=false',cmd)
            self.assertIn('Acquire::Check-Valid-Until=true',cmd)
            self.assertNotIn('upgrade',cmd)

    def test_archive_refresh_and_policy_do_not_recreate_binary_cache(self):
        with patch.object(r,'run',side_effect=['','xrdp:\n  Candidate: 1\nxorgxrdp:\n  Candidate: 2']) as run:
            r.refresh(r.transform(FACTORY)[2],self.root)
        self.assertEqual(run.call_count,2)
        self.assertEqual([call.args[0][0] for call in run.call_args_list],
                         ['/usr/bin/apt-get','/usr/bin/apt-cache'])
        for call in run.call_args_list:
            argv=call.args[0]
            for option in ('Dir::Cache::pkgcache=','Dir::Cache::srcpkgcache='):
                self.assertEqual(argv.count(option),1)
                self.assertEqual(argv[argv.index(option)-1],'-o')

    def test_factory_armbian_group_writable_is_not_modified(self):
        parts=self.root/'sources.list.d';parts.mkdir()
        armbian=parts/'armbian.list';armbian.write_text('deb http://apt.armbian.com buster main\n')
        armbian.chmod(0o664)
        self.source.write_text(FACTORY.replace('security.debian.org buster','security.debian.org/ buster'))
        with patch.object(r,'refresh') as refresh:
            r.repair(Mock(),self.root,self.backups,os.getuid())
            self.assertEqual(len(refresh.call_args.args[0]),4)
            self.assertTrue(all('archive.debian.org' in line for line in refresh.call_args.args[0]))
        self.assertEqual(armbian.read_text(),'deb http://apt.armbian.com buster main\n')
        self.assertEqual(armbian.stat().st_mode&0o777,0o664)
        self.assertEqual(r.plan(self.root,os.getuid())[0],{})
    def test_writable_debian_still_rejected(self):
        parts=self.root/'sources.list.d';parts.mkdir()
        armbian=parts/'armbian.list';armbian.write_text(FACTORY);armbian.chmod(0o664)
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
        armbian.write_text('deb https://archive.debian.org/debian buster main\n')
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
        armbian.write_text(THIRD);armbian.chmod(0o666)
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
        armbian.chmod(0o664);armbian.rename(parts/'other.list')
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
        (parts/'other.list').unlink()
        self.source.chmod(0o664)
        with self.assertRaises(ValueError):r.plan(self.root,os.getuid())
