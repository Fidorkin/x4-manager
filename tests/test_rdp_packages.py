"""No APT calls on the test host."""
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock
sys.path[:0]=[str(Path(__file__).resolve().parents[1]/name) for name in ('api','installer/update')]
from rdp.packages import rdp_packages as r
from rdp.packages import rdp_repositories as repositories

class Packages(TestCase):
    def test_plans(self):
        r.validate_plan('Inst xrdp (1 Debian)\nInst xorgxrdp (1 Debian)\nConf xrdp (1 Debian)\n','install')
        r.validate_plan('Remv xrdp [1]','remove')
        for action,plan in [('install','Inst xrdp (1 Debian)\nInst libc6 [1] (2 Debian)'),('install','Inst xrdp (1 Debian)\nRemv klipper [1]'),('remove','Remv xrdp [1]\nRemv other [1]'),('install','Conf libc6 (1 Debian)\nInst xrdp (1 Debian)'),('remove','')]:
            with self.assertRaises(RuntimeError):r.validate_plan(plan,action)
    def test_install(self):
        report=dict(debian='10',package='absent',unit='not-found',port_listening=False)
        with patch.object(repositories,'status',return_value='archive'),patch.object(r.diag,'inspect',return_value=report),patch.object(r.diag,'package_state',return_value='installed'),patch.object(r,'run',side_effect=['Inst xrdp (1 Debian)','']) as run:
            idle=Mock();r.apply('install',idle)
            self.assertEqual(idle.call_count,2)
            self.assertIn('-s',run.call_args_list[0].args[0])
            self.assertIn('--no-remove',run.call_args_list[1].args[0])
    def test_binary_apt_cache_disabled_for_both_actions(self):
        for action in ('install','remove'):
            with self.subTest(action=action):
                argv=r.command(action)
                for option in ('Dir::Cache::pkgcache=','Dir::Cache::srcpkgcache='):
                    self.assertEqual(argv.count(option),1)
                    self.assertEqual(argv[argv.index(option)-1],'-o')
    def test_busy_or_partial(self):
        with patch.object(r,'run') as run:
            with self.assertRaises(RuntimeError):r.apply('install',Mock(side_effect=RuntimeError()))
            with patch.object(r.diag,'inspect',return_value=dict(debian='10',package='partial')):
                with self.assertRaises(RuntimeError):r.apply('install',Mock())
            run.assert_not_called()
