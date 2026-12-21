import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'installer/update'))
import emmc_catalog as c


class PolicyTest(unittest.TestCase):
    def test_signed_cache(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            key=p/'private.pem'
            public=p/'public.pem'
            subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-out',str(key)],check=True,stderr=subprocess.DEVNULL)
            subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(public)],check=True)
            keys={'test':public.read_bytes()}
            def envelope(revision, enabled=True):
                rules=[dict(type='file',target=path,enabled=enabled,versions=['10','11','12'],models=['x4-pro','x4-plus']) for path in (*c.SAFE_PATHS,'/etc/passwd')]
                payload=json.dumps(dict(schema=1,algorithm='RS256',key_id='test',revision=revision,rules=rules))
                sign=subprocess.run(['openssl','dgst','-sha256','-sign',str(key)],input=payload.encode(),stdout=subprocess.PIPE,check=True).stdout
                return json.dumps(dict(payload=payload,signature=base64.b64encode(sign).decode(),key_id='test',algorithm='RS256')).encode()
            first=envelope(1)
            cache=p/'cache.json'
            data,state=c.sync(cache,keys,True,lambda:first)
            self.assertEqual(state,'fresh')
            self.assertEqual(c.allowed_files(data,'10','x4-pro'),c.SAFE_PATHS)
            self.assertEqual(c.allowed_files(data,'13','x4-pro'),())
            self.assertEqual(c.allowed_files(data,'12','unknown'),())
            self.assertEqual(c.sync(cache,keys,False,lambda:self.fail('offline network'))[1],'offline')
            self.assertEqual(c.sync(cache,keys,True,lambda:envelope(0))[1],'stale')
            self.assertEqual(c.sync(cache,keys,True,lambda:envelope(1,False))[1],'stale')
            tampered=json.loads(first);tampered['payload']=tampered['payload'].replace('/etc/passwd','/etc/shadow')
            with self.assertRaises(c.PolicyError):c.verify(json.dumps(tampered).encode(),keys)
            data,state=c.sync(cache,keys,True,lambda:envelope(2,False))
            self.assertEqual(state,'fresh')
            self.assertEqual(c.allowed_files(data,'12','x4-plus'),())
            self.assertEqual(c.sync(p/'empty',{},True,lambda:self.fail('unconfigured network'))[1],'unconfigured')
            cache.write_bytes(b'{}')
            with self.assertRaises(c.PolicyError):c.sync(cache,keys,True,lambda:first)


if __name__=='__main__':unittest.main()
