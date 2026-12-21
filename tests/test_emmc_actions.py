import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from installer.build import build


class ApiTest(unittest.TestCase):
    def test_api_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp)/'app'
            build(app)
            code="""
import runtime_paths
from emmc import emmc_actions as a
from unittest.mock import patch
model='x4-pro'
policy={'revision':2,'rules':[]}
with patch.object(a,'context',return_value=('10',model,None,'unconfigured')):
    assert a.check(runtime_paths.APP)['can_delete'] is False
    try:a.delete(runtime_paths.APP,{'confirm':True,'revision':2,'selection':{}})
    except ValueError as err:assert str(err)=='catalog_unavailable'
    else:raise AssertionError('unconfigured deletion')
with patch.object(a,'context',return_value=('10',model,policy,'stale')):
    try:a.delete(runtime_paths.APP,{'confirm':True,'revision':2,'selection':{}})
    except ValueError as err:assert str(err)=='catalog_unavailable'
    else:raise AssertionError('stale deletion')
with patch.object(a,'context',return_value=('10',model,policy,'fresh')), patch.object(a,'scan',return_value=[{'path':'/var/cache/apt/pkgcache.bin'}]), patch.object(a,'maintenance_available',return_value=False), patch.object(a,'record_policy',return_value=True):
    inventory=a.check(runtime_paths.APP)
    assert inventory['status']=='maintenance_unavailable' and not inventory['can_delete']
    assert len(inventory['files'])==1
with patch.object(a,'context',return_value=('10',model,policy,'fresh')):
    try:a.delete(runtime_paths.APP,{'confirm':True,'revision':1,'selection':{}})
    except ValueError as err:assert str(err)=='catalog_changed'
    else:raise AssertionError('wrong revision')
try:a.delete(runtime_paths.APP,{'confirm':False,'revision':2,'selection':{}})
except ValueError:pass
else:raise AssertionError('unconfirmed deletion')
"""
            subprocess.run([sys.executable,'-c',code],cwd=str(app/'core'),check=True)


if __name__=='__main__':unittest.main()
