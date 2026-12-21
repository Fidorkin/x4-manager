"""Install ONLY a public Cloudflare verification key into Manager source."""
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import os

ROOT=Path(__file__).resolve().parents[1]


def install_public(manifest_path,trust_path=ROOT/'api/emmc/policy/emmc_trust.py'):
    with Path(manifest_path).open('rb') as fd:
        raw=fd.read(16385)
    if len(raw)>16384:
        raise ValueError('Public-key manifest too large')
    manifest=json.loads(raw)
    if set(manifest)!={'schema','key_id','public_key_pem','sha256'} or manifest['schema']!=1:
        raise ValueError('Invalid public-key manifest')
    pem=manifest['public_key_pem'].encode('ascii')
    if not pem.startswith(b'-----BEGIN PUBLIC KEY-----\n') or b'PRIVATE KEY' in pem:
        raise ValueError('Only a public SPKI PEM key is permitted')
    der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=pem,
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=5).stdout
    text=subprocess.run(['openssl','rsa','-pubin','-text','-noout'],input=pem,
                        stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=5).stdout.decode('ascii')
    bits=re.search(r'Public-Key: \((\d+) bit\)',text)
    if not bits or int(bits[1])<2048:
        raise ValueError('RSA key must be at least 2048 bits')
    fingerprint=hashlib.sha256(der).hexdigest()
    key_id='x4-emmc-cloud-'+fingerprint[:24]
    if manifest['key_id']!=key_id or manifest['sha256']!=fingerprint:
        raise ValueError('Public-key fingerprint mismatch')
    source=trust_path.read_text()
    assignments={node.targets[0].id:ast.literal_eval(node.value)
                 for node in ast.parse(source).body
                 if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)}
    keys=assignments['TRUSTED_KEYS']
    baseline=assignments['BASELINE_KEY_ID']
    remote=assignments['REMOTE_KEY_IDS']
    if remote:
        raise ValueError('A remote key already exists; rotation requires separate approval')
    if key_id in keys or baseline not in keys:
        raise ValueError('Unexpected trust configuration')
    keys[key_id]=pem
    result='''"""Public verification keys for the built-in policy and future cloud policies.
Never store signing private keys in source or on the printer."""\n'''+(
        'TRUSTED_KEYS = '+repr(keys)+'\nBASELINE_KEY_ID = '+repr(baseline)+'\nREMOTE_KEY_IDS = '+repr((key_id,))+'\n')
    with tempfile.NamedTemporaryFile(dir=str(trust_path.parent),delete=False,mode='w') as fd:
        name=Path(fd.name)
        try:
            fd.write(result)
            fd.flush()
            os.fsync(fd.fileno())
            os.fchmod(fd.fileno(),0o644)
            os.replace(str(name),str(trust_path))
        finally:
            if name.exists():
                name.unlink()
    return key_id


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('Usage: python scripts/import_emmc_public_key.py emmc-cloud-public.json')
    print('Public key imported: '+install_public(sys.argv[1]))
