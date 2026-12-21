"""Signed eMMC policy cache; no execution or deletion of catalog targets."""
import base64
import binascii
import json
import http.client
import os
import subprocess
import tempfile
from pathlib import Path

LIMIT = 512 * 1024
SAFE_PATHS = ('/var/cache/apt/pkgcache.bin', '/var/cache/apt/srcpkgcache.bin')
VERSIONS = ('10', '11', '12')
MODELS = ('x4-pro', 'x4-plus')


class PolicyError(ValueError):
    pass


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise PolicyError('duplicate_key')
            result[key] = value
        return result
    if len(raw) > LIMIT:
        raise PolicyError('invalid_size')
    try:
        return json.loads(raw, object_pairs_hook=pairs)
    except (ValueError, UnicodeError, RecursionError) as err:
        raise PolicyError('invalid_json') from err


def verify(raw, trusted_keys):
    """Only keys shipped in a verified Manager build are trusted."""
    envelope = strict_json(raw)
    if not isinstance(envelope, dict) or envelope.get('algorithm') != 'RS256':
        raise PolicyError('invalid_algorithm')
    key_id = envelope.get('key_id')
    if not isinstance(key_id, str) or key_id not in trusted_keys:
        raise PolicyError('untrusted_key')
    try:
        payload = envelope['payload'].encode('utf-8')
        signature = base64.b64decode(envelope['signature'], validate=True)
        if not 256 <= len(signature) <= 1024:
            raise PolicyError('invalid_signature')
    except (KeyError, AttributeError, TypeError, UnicodeError, binascii.Error) as err:
        raise PolicyError('invalid_envelope') from err
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root/'key.pem').write_bytes(trusted_keys[key_id])
        (root/'signature').write_bytes(signature)
        try:
            result = subprocess.run(['/usr/bin/openssl', 'dgst', '-sha256',
                                     '-verify', str(root/'key.pem'),
                                     '-signature', str(root/'signature')],
                                    input=payload, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=5)
        except (OSError, subprocess.TimeoutExpired) as err:
            raise PolicyError('verifier_unavailable') from err
        if result.returncode:
            raise PolicyError('invalid_signature')
    data = strict_json(payload)
    if (not isinstance(data, dict) or data.get('schema') != 1
            or data.get('algorithm') != 'RS256' or data.get('key_id') != key_id
            or type(data.get('revision')) is not int or data['revision'] < 0
            or not isinstance(data.get('rules'), list) or len(data['rules']) > 200):
        raise PolicyError('invalid_policy')
    if key_id.startswith('x4-emmc-baseline-') and data['revision']!=0:
        raise PolicyError('invalid_baseline_revision')
    seen = set()
    for row in data['rules']:
        if not isinstance(row, dict):
            raise PolicyError('invalid_rule')
        target = row.get('target')
        kind = row.get('type')
        if (not isinstance(target, str) or not target or len(target)>512
                or kind not in ('file','directory','contents','package')
                or type(row.get('enabled')) is not bool
                or not isinstance(row.get('versions'), list)
                or not isinstance(row.get('models'), list)
                or (kind == 'package', target) in seen):
            raise PolicyError('invalid_rule')
        seen.add((kind == 'package', target))
    return data


def allowed_files(policy, version, model):
    """Intersection with compiled protection, even for a correctly signed catalog."""
    if version not in VERSIONS or model not in MODELS:
        return ()
    return tuple(path for path in SAFE_PATHS if any(
        row['type'] == 'file' and row['target'] == path and row['enabled'] is True
        and version in row['versions'] and model in row['models']
        for row in policy['rules']))


def persist(cache,raw):
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(cache.parent), delete=False) as fd:
        name = fd.name
        try:
            fd.write(raw)
            fd.flush()
            os.fsync(fd.fileno())
            os.replace(name, str(cache))
            parent=os.open(str(cache.parent),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def sync(cache, trusted_keys, is_online, fetch, baseline=None, remote_keys=None):
    """Use a signed bundled policy only before the first cached revision.

    Offline never invokes fetch. With remote trust configured, an online error
    is stale and cannot authorize deletion. Without remote trust, the immutable
    owner-approved initial bundle is usable locally in either mode.
    """
    cache = Path(cache)
    previous = None
    remote_keys=trusted_keys if remote_keys is None else remote_keys
    if cache.is_symlink():
        raise PolicyError('invalid_cache')
    if cache.exists():
        # Reject tampered cache, including loss of revision history.
        with cache.open('rb') as fd:
            previous_raw = fd.read(LIMIT+1)
        previous = verify(previous_raw, trusted_keys)
    elif baseline is not None:
        previous=verify(baseline,trusted_keys)
        if previous['revision']!=0 or not previous['key_id'].startswith('x4-emmc-baseline-'):
            raise PolicyError('invalid_baseline')
        previous_raw=baseline
        persist(cache,baseline)
    if not is_online:
        return previous, 'offline' if previous else 'unavailable'
    if not remote_keys:
        if previous and previous['revision']==0 and previous['key_id'].startswith('x4-emmc-baseline-'):
            return previous,'bundled'
        return previous,'stale' if previous else 'unconfigured'
    try:
        raw = fetch()
        current = verify(raw, remote_keys)
        if baseline is not None and current['revision']<=0:
            raise PolicyError('invalid_remote_revision')
        if previous is not None:
            if current['revision'] < previous['revision']:
                raise PolicyError('rollback')
            if current['revision'] == previous['revision']:
                if strict_json(raw)['payload'] != strict_json(previous_raw)['payload']:
                    raise PolicyError('revision_conflict')
                return previous, 'fresh'
        persist(cache,raw)
        return current, 'fresh'
    except (OSError, ValueError, http.client.HTTPException):
        return previous, 'stale' if previous else 'unavailable'


def refresh(app, trusted_keys):
    """Use the existing X4 transport; no caller-supplied host or URL."""
    import catalog
    import components
    from emmc.policy import emmc_trust
    path = components.p.storage(app, 'data')/'emmc-cleanup-catalog.json'
    baseline_path=Path(emmc_trust.__file__).with_name('emmc_baseline.json')
    if baseline_path.is_symlink():
        raise PolicyError('invalid_baseline')
    with baseline_path.open('rb') as fd:
        baseline=fd.read(LIMIT+1)
    if verify(baseline,trusted_keys)['key_id']!=emmc_trust.BASELINE_KEY_ID:
        raise PolicyError('invalid_baseline')
    remote_keys={key:trusted_keys[key] for key in emmc_trust.REMOTE_KEY_IDS
                 if key in trusted_keys and key!=emmc_trust.BASELINE_KEY_ID}
    def fetch():
        try:
            return catalog.request(catalog.HOST, '/v1/emmc-cleanup', LIMIT)
        except catalog.CatalogError as err:
            raise PolicyError('catalog_unavailable') from err
    return sync(path, trusted_keys, components.p.server_online(app), fetch,baseline,remote_keys)
