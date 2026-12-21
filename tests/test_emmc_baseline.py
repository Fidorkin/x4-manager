"""Offline-only signature and initial catalog tests."""
import json
import subprocess
import base64
from pathlib import Path
import sys
import tempfile
import unittest
BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'api'),str(BASE/'installer/update')]
import emmc_catalog as c
from emmc.policy import emmc_trust as t


class Baseline(unittest.TestCase):
    def setUp(self):
        self.raw=(BASE/'api/emmc/policy/emmc_baseline.json').read_bytes()

    def no_network(self):
        self.fail('unexpected network request')

    def test_signature_and_scope(self):
        data=c.verify(self.raw,t.TRUSTED_KEYS)
        self.assertEqual(data['revision'],0)
        self.assertEqual(data['key_id'],t.BASELINE_KEY_ID)
        self.assertEqual(len(data['rules']),2)
        for version in c.VERSIONS:
            for model in c.MODELS:
                self.assertEqual(c.allowed_files(data,version,model),c.SAFE_PATHS)
        self.assertEqual(c.allowed_files(data,'13','x4-pro'),())
        self.assertEqual(c.allowed_files(data,'10','unknown'),())

    def test_first_boot_offline_and_online_without_cloud_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/'cache'
            policy,status=c.sync(cache,t.TRUSTED_KEYS,False,self.no_network,self.raw,{})
            self.assertEqual(status,'offline')
            self.assertEqual(policy['revision'],0)
            self.assertEqual(cache.read_bytes(),self.raw)
            policy,status=c.sync(cache,t.TRUSTED_KEYS,True,self.no_network,self.raw,{})
            self.assertEqual(status,'bundled')
            self.assertEqual(policy['revision'],0)

    def test_remote_key_does_not_accept_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/'cache'
            remote={'separate-key':t.TRUSTED_KEYS[t.BASELINE_KEY_ID]}
            _,status=c.sync(cache,t.TRUSTED_KEYS,True,lambda:self.raw,self.raw,remote)
            self.assertEqual(status,'stale')

    def test_remote_revocation_survives_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/'cache'
            key=Path(tmp)/'test.pem'
            subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-out',str(key)],
                           check=True,stderr=subprocess.DEVNULL)
            public=subprocess.run(['openssl','pkey','-in',str(key),'-pubout'],check=True,stdout=subprocess.PIPE).stdout
            remote={'remote-test':public}
            keys=dict(t.TRUSTED_KEYS,**remote)
            revoked=c.verify(self.raw,t.TRUSTED_KEYS)
            revoked.update(revision=1,key_id='remote-test')
            for rule in revoked['rules']:
                rule['enabled']=False
            payload=json.dumps(revoked)
            signature=subprocess.run(['openssl','dgst','-sha256','-sign',str(key)],
                                     input=payload.encode(),stdout=subprocess.PIPE,check=True).stdout
            envelope=json.dumps(dict(payload=payload,algorithm='RS256',key_id='remote-test',
                                     signature=base64.b64encode(signature).decode())).encode()
            policy,status=c.sync(cache,keys,True,lambda:envelope,self.raw,remote)
            self.assertEqual(status,'fresh')
            self.assertEqual(c.allowed_files(policy,'10','x4-pro'),())
            policy,status=c.sync(cache,keys,False,self.no_network,self.raw,remote)
            self.assertEqual(status,'offline')
            self.assertEqual(policy['revision'],1)
            policy,status=c.sync(cache,keys,True,lambda:self.raw,self.raw,remote)
            self.assertEqual(status,'stale')
            self.assertEqual(policy['revision'],1)

    def test_corrupt_cache_never_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/'cache'
            cache.write_text('{}')
            with self.assertRaises(c.PolicyError):
                c.sync(cache,t.TRUSTED_KEYS,False,self.no_network,self.raw,{})

    def test_payload_tamper(self):
        envelope=json.loads(self.raw)
        envelope['payload']=envelope['payload'].replace('/var/cache/apt/pkgcache.bin','/etc/passwd')
        with self.assertRaises(c.PolicyError):
            c.verify(json.dumps(envelope).encode(),t.TRUSTED_KEYS)


if __name__=='__main__':unittest.main()
