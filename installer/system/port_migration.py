"""PuTTY-only transaction for the owned LAN service and its owned UFW rule.

Embedded in the verified root provisioner. Never imported from the live app as root.
"""
import base64
import hashlib
from http.client import HTTPConnection
import ipaddress
import json
from pathlib import Path
import stat
import subprocess

PORT = 8888
LEGACY_PORT = 8088
JOURNAL = 'port_migration.json'
NEW_RULE = 'port_migration_new_ufw.json'
OLD_RULE = 'port_migration_old_ufw.json'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return None if data is None else base64.b64encode(data).decode('ascii')


def decode(data):
    return None if data is None else base64.b64decode(data, validate=True)


def path_data(p, path, owner):
    return p.trusted(path, owner) if path.exists() or path.is_symlink() else None


def write_optional(p, path, data):
    if data is None:
        if path.exists() or path.is_symlink():
            path.unlink()
            p.sync_parent(path)
    else:
        p.durable_write(path, data, 0o600)


def require_free(u):
    out = u.run('ss', '-H', '-ltn', 'sport = :8888',
                stdout=subprocess.PIPE, text=True, timeout=5).stdout
    if out.strip():
        raise RuntimeError('Port 8888 already in use; Manager remains on port 8088')


def owned_service(u):
    out = u.run('systemctl', 'show', u.UNIT, '--all', '-p', 'FragmentPath',
                '-p', 'DropInPaths', '-p', 'User', '-p', 'NeedDaemonReload',
                '-p', 'LoadState', stdout=subprocess.PIPE, text=True, timeout=8).stdout
    fields = dict(line.split('=', 1) for line in out.splitlines() if '=' in line)
    if (fields.get('FragmentPath') != str(u.SERVICE) or fields.get('User') != 'mks'
            or fields.get('DropInPaths') != '' or fields.get('NeedDaemonReload') != 'no'
            or fields.get('LoadState') != 'loaded'):
        raise ValueError('Manager service has been manually changed')


def current_host(u):
    out = u.run('ss', '-H', '-4', '-ltn', 'sport = :8088',
                stdout=subprocess.PIPE, text=True, timeout=5).stdout
    hosts = {line.split()[3].rsplit(':',1)[0] for line in out.splitlines() if len(line.split()) >= 4}
    nets = tuple(ipaddress.ip_network(v) for v in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    local = u.run('ip','-o','-4','addr','show','scope','global',
                  stdout=subprocess.PIPE,text=True,timeout=5).stdout
    ips = {row.split()[3].split('/')[0] for row in local.splitlines() if len(row.split()) >= 4}
    hosts = [h for h in hosts & ips if any(ipaddress.ip_address(h) in n for n in nets)]
    if len(hosts) != 1:
        raise ValueError('Cannot identify the owned Manager LAN listener on port 8088')
    return hosts[0]


def installed_version(host):
    conn = HTTPConnection(host, LEGACY_PORT, timeout=3)
    try:
        conn.request('GET', '/api/system')
        response = conn.getresponse()
        value = json.loads(response.read(65537))
        version = value.get('installer_version')
        if response.status != 200 or value.get('manager_id') != 'x4-manager' or not isinstance(version, str) or not version:
            raise ValueError('Old Manager is not healthy')
        return version
    finally:
        conn.close()


def new_ledger(u, old, rule):
    ledger = json.loads(old)
    ledger[str(u.SERVICE)] = u.SERVICE_HASH
    ledger['firewall'] = json.loads(rule) if rule is not None else None
    return json.dumps(ledger).encode()


def journal_paths(u):
    directory = u.LEDGER.parent
    return directory/JOURNAL, directory/NEW_RULE, directory/OLD_RULE


def preflight(u, p, owner=0):
    journal, new_rule, old_rule = journal_paths(u)
    if journal.exists() or journal.is_symlink():
        return  # The privileged retry recovers before doing any forward work.
    if any(f.exists() or f.is_symlink() for f in (new_rule, old_rule)):
        raise ValueError('Orphaned Manager port migration receipt')
    if u.digest(u.SERVICE) == u.SERVICE_HASH:
        return
    if u.digest(u.SERVICE) != u.LEGACY_SERVICE_HASH:
        raise ValueError('Unknown Manager service')
    owned_service(u)
    require_free(u)
    host = current_host(u)
    p.service_ready(host, installed_version(host), port=LEGACY_PORT)
    u.idle()


def recover(u, p, owner=0):
    journal, staged, old_copy = journal_paths(u)
    if not journal.exists() and not journal.is_symlink():
        return
    directory=journal.parent
    info=directory.lstat()
    if directory.resolve()!=directory or not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o077:
        raise ValueError('Unsafe Manager port migration directory')
    saved = json.loads(p.trusted(journal, owner))
    old_unit = decode(saved['unit'])
    old_ledger = decode(saved['ledger'])
    old_rule = decode(saved['rule'])
    old = json.loads(old_ledger)
    if (sha(old_unit) != u.LEGACY_SERVICE_HASH or old[str(u.SERVICE)] != u.LEGACY_SERVICE_HASH
            or old['firewall'] != (json.loads(old_rule) if old_rule is not None else None)
            or saved['phase'] not in ('prepared','committed')):
        raise ValueError('Invalid port migration journal')
    for f in (u.SERVICE,u.SUDOERS,Path(u.HELPER),u.LEDGER):
        p.trusted(f, owner)
    if (u.digest(u.SUDOERS) != old[str(u.SUDOERS)] or u.digest(Path(u.HELPER)) != old[str(Path(u.HELPER))]
            or u.digest(u.SERVICE) not in (u.SERVICE_HASH,u.LEGACY_SERVICE_HASH)):
        raise ValueError('Manager integration changed during port migration')
    staged_data = path_data(p,staged,owner)
    active_rule = path_data(p,u.RULE,owner)
    if saved['phase'] == 'committed':
        if u.digest(u.SERVICE) != u.SERVICE_HASH:
            raise ValueError('Unexpected committed unit')
        u.verify()
        p.service_ready(saved['host'],saved['version'],port=PORT)
        # Only the previous tagged rule belongs to Manager. Leave any
        # unmarked legacy/admin rule alone; never modify another service.
        if old_rule is not None and 'comment' in json.loads(old_rule):
            if old_copy.exists() or old_copy.is_symlink():
                if p.trusted(old_copy,owner)!=old_rule:
                    raise ValueError('Old firewall receipt changed')
            else:
                p.durable_write(old_copy,old_rule,0o600)
            u.remove_firewall(receipt=old_copy)
        write_optional(p,staged,None)
        u.system_links.create(u.ROOT,u.link_targets(include_firewall=u.RULE.is_file()))
        journal.unlink()
        p.sync_parent(journal)
        return
    if old_copy.exists() or old_copy.is_symlink():
        raise ValueError('Unexpected old firewall receipt')
    # No old policy is removed before commit. Roll back only our own files.
    if active_rule not in (old_rule,staged_data,None):
        raise ValueError('Manager firewall receipt changed during migration')
    if p.trusted(u.LEDGER,owner) not in (old_ledger,new_ledger(u,old_ledger,staged_data)):
        raise ValueError('Manager ledger changed during port migration')
    if u.digest(u.SERVICE)==u.SERVICE_HASH:
        u.run('systemctl','stop',u.UNIT)
    # Restore the old service and its receipt first; then remove any new rule.
    p.durable_write(u.SERVICE,old_unit,0o644)
    write_optional(p,u.RULE,old_rule)
    p.durable_write(u.LEDGER,old_ledger,0o600)
    if staged_data is not None:
        u.remove_firewall(receipt=staged)
        p.sync_parent(staged)
    u.run('systemctl','daemon-reload')
    u.run('systemctl','start',u.UNIT)
    p.service_ready(saved['host'],saved['version'],port=LEGACY_PORT)
    u.verify()
    journal.unlink()
    p.sync_parent(journal)


def migrate(u, p, owner=0):
    journal, staged, _ = journal_paths(u)
    if journal.exists() or journal.is_symlink():
        recover(u,p,owner)
    if u.digest(u.SERVICE) == u.SERVICE_HASH:
        return
    preflight(u,p,owner)
    u.verify()
    host = current_host(u)
    version = installed_version(host)
    p.service_ready(host,version,port=LEGACY_PORT)
    old_unit = p.trusted(u.SERVICE,owner)
    old_ledger = p.trusted(u.LEDGER,owner)
    old_rule = path_data(p,u.RULE,owner)
    if sha(p.SERVICE_TEXT.encode()) != u.SERVICE_HASH:
        raise ValueError('Invalid new service')
    saved = {'phase':'prepared','unit':encode(old_unit),'ledger':encode(old_ledger),
             'rule':encode(old_rule),'host':host,'version':version}
    u.idle()
    require_free(u)
    p.durable_write(journal,json.dumps(saved).encode(),0o600)
    try:
        u.idle()
        u.run('systemctl','stop',u.UNIT)
        require_free(u)
        p.durable_write(u.SERVICE,p.SERVICE_TEXT.encode(),0o644)
        u.run('systemctl','daemon-reload')
        u.idle()
        u.run('systemctl','start',u.UNIT)
        p.service_ready(host,version,port=PORT)
        u.idle()
        # The previous rule is still present. A newly created rule has a
        # separate durable receipt, even if power is lost during ufw allow.
        u.firewall(port=PORT,receipt=staged)
        rule = path_data(p,staged,owner)
        write_optional(p,u.RULE,rule)
        p.durable_write(u.LEDGER,new_ledger(u,old_ledger,rule),0o600)
        u.verify()
        u.idle()
        saved['phase']='committed'
        p.durable_write(journal,json.dumps(saved).encode(),0o600)
    except BaseException:
        recover(u,p,owner)
        raise
    recover(u,p,owner)
