"""Verify footer ordering and preservation of the removal action in the generated UI."""
from pathlib import Path
import tempfile
import unittest
from installer.build import build, registry
import subprocess


class SidebarLayout(unittest.TestCase):
    def test_footer(self):
        with tempfile.TemporaryDirectory() as work:
            app=Path(work)/'app'
            build(app)
            web=app/'core/web'
            html=registry.render(web/'index.html',{}).decode()
            sidebar=html.split('<aside class="sidebar"',1)[1].split('</aside>',1)[0]
            markers=('id="main-nav"','class="side-divider language-divider"',
                     'class="sidebar-languages"','class="side-divider version-divider"',
                     'id="versions-button"','class="side-divider version-bottom-divider"',
                     'data-manager-size','id="sidebar-uninstall"','class="side-divider uninstall-divider"')
            positions=[sidebar.index(marker) for marker in markers]
            self.assertEqual(positions,sorted(positions))
            css=(web/'app.css').read_text()
            self.assertIn('.sidebar-uninstall {margin-top:auto;flex-shrink:0}',css)
            self.assertIn('.sidebar-bottom .side-divider, .sidebar-uninstall .side-divider { margin: 8px 2px; }',css)
            self.assertIn('justify-content:center;text-align:center;width:fit-content;max-width:100%;margin-inline:auto}',css)
            self.assertIn('.sidebar-collapsed .manager-size{display:none}',css)
            self.assertIn('.phone-layout.sidebar-collapsed .manager-size{display:flex}',css)
            self.assertEqual(sidebar.count('data-manager-size>'),1)
            js=app/'rendered.js'
            js.write_bytes(registry.render(web/'app.js',{}))
            subprocess.run(['node','--check',str(js)],check=True)
            subprocess.run(['node',str(Path(__file__).with_name('manager_size_ui.mjs'))],check=True,cwd=Path(__file__).resolve().parents[1])
            subprocess.run(['node',str(Path(__file__).with_name('sidebar_layout.mjs')),str(js)],check=True)
