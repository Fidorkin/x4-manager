#!/usr/bin/python3
# Compatibility boundary for the klipper_config module identity migration.
import ipaddress
import hashlib
import fcntl
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import stat
import re
import shlex
import uuid
import subprocess
import sys
import time
import types

LINKS_SOURCE = None
RUNTIME_SOURCE = None
EMMC_SOURCES = None
if LINKS_SOURCE is not None:
    system_links = types.ModuleType('x4_system_links')
    exec(compile(LINKS_SOURCE, 'system_links.py', 'exec'), system_links.__dict__)
else:
    RUNTIME_SOURCE = Path(__file__).with_name('remove_runtime.py').read_text()
    if __package__:
        from . import system_links
    else:
        import system_links

ROOT = Path("/home/mks/x4-manager")
HELPER = "/usr/local/sbin/x4-manager-maintenance"
RULE = Path("/var/lib/x4-manager-local/ufw.json")
UNIT = "x4-manager-home.service"


def idle():
    conn = HTTPConnection('127.0.0.1',7125,timeout=3)
    try:
        conn.request('GET','/printer/objects/query?print_stats&pause_resume&idle_timeout')
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError('Cannot verify printer status')
        status = json.loads(res.read(65536))['result']['status']
        if (status['print_stats']['state'] not in ('standby','complete','cancelled')
                or status['pause_resume']['is_paused'] is not False
                or status['idle_timeout']['state'] not in ('Idle','Ready')):
            raise RuntimeError('Printer busy')
    finally:
        conn.close()


LEDGER = RULE.parent / "changes.json"
SERVICE = Path("/etc/systemd/system", UNIT)
SUDOERS = Path("/etc/sudoers.d/x4-manager-maintenance")
LEGACY_SERVICE_HASH = "6b61bb91ceb533c70e7834be93abb8452220c915296d7b319f6032ee67b8cec5"
SERVICE_HASH = "5691fa6a980eceb282b00bcfdecc45d5ffa2a77abceaebad1235cde95db416e8"
PORT = 8888


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unexpected integration: " + str(path))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def link_targets(include_firewall=True):
    targets = (SERVICE, SERVICE.parent/'multi-user.target.wants'/UNIT,
               SUDOERS, Path(HELPER), LEDGER)
    return targets+(RULE,) if include_firewall else targets


def record():
    if digest(SERVICE) != SERVICE_HASH:
        raise ValueError("Unexpected X4 unit")
    RULE.parent.mkdir(mode=0o700, exist_ok=True)
    owned = {str(f):digest(f) for f in (SERVICE, SUDOERS, Path(HELPER))}
    owned["firewall"] = json.loads(RULE.read_text()) if RULE.is_file() else None
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(owned))
    tmp.replace(LEDGER)


def verify():
    receipt = json.loads(LEDGER.read_text())
    for path in (SERVICE,SUDOERS,Path(HELPER)):
        if digest(path) != receipt[str(path)]:
            raise ValueError("Changed file: " + str(path))
    if RULE.is_symlink() or (json.loads(RULE.read_text()) if RULE.is_file() else None) != receipt["firewall"]:
        raise ValueError("Changed firewall record")


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def ufw_rules(ufw):
    result = run(ufw, "show", "added", stdout=subprocess.PIPE, text=True,
                 env=dict(os.environ, LC_ALL="C"))
    return [shlex.split(line)[1:] for line in result.stdout.splitlines()
            if line.startswith("ufw ")]


def remove_firewall(receipt=None):
    receipt=RULE if receipt is None else receipt
    if receipt.is_symlink():
        raise ValueError("Invalid firewall receipt")
    if not receipt.exists():
        return
    args = json.loads(receipt.read_text())
    if not isinstance(args,list) or not args or not all(isinstance(x,str) for x in args):
        raise ValueError("Invalid firewall receipt")
    if "comment" in args:
        if not re.fullmatch(r"x4-manager-[0-9a-f]{32}",args[-1]):
            raise ValueError("Invalid firewall marker")
        # A manually replaced rule no longer belongs to this installation.
        if not any(row[-2:]==["comment",args[-1]] and any(t in ("8088","8088/tcp","8888","8888/tcp") for t in row)
                   for row in ufw_rules("ufw")):
            receipt.unlink()
            return
    run("ufw", "--force", "delete", "allow", *args)
    receipt.unlink()


def firewall(port=PORT,receipt=None):
    receipt=RULE if receipt is None else receipt
    if port not in (8088,8888):
        raise ValueError("Unexpected Manager port")
    port=str(port)
    if receipt.is_symlink() or receipt.exists():
        raise ValueError("Existing firewall receipt")
    ufw = shutil.which("ufw")
    if not ufw:
        return
    status = run(ufw, "status", stdout=subprocess.PIPE, text=True,
                 env=dict(os.environ, LC_ALL="C")).stdout
    if "Status: active" not in status:
        return
    # Never rewrite an existing allow, deny, or user comment for this port.
    existing=[rule for rule in ufw_rules(ufw) if any(re.search(r"(?<![0-9])"+port+r"(?![0-9])",token) for token in rule)]
    if any(rule[0] in ("deny","reject") for rule in existing):
        raise ValueError("Existing UFW policy blocks Manager port "+port)
    if existing:
        print("Existing UFW policy for port "+port+" retained.")
        return
    sockets = run("ss", "-H", "-4", "-ltn", "sport = :"+port,
                  stdout=subprocess.PIPE, text=True, timeout=3).stdout
    listeners = {row.split()[3].rsplit(":", 1)[0] for row in sockets.splitlines()}
    addresses = run("ip", "-o", "-4", "addr", "show", "scope", "global",
                    stdout=subprocess.PIPE, text=True, timeout=3).stdout
    private_networks = tuple(ipaddress.ip_network(cidr) for cidr in
                             ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    matches = []
    for row in addresses.splitlines():
        _, dev, family, cidr, *_ = row.split()
        if family != "inet" or cidr.split("/",1)[0] not in listeners:
            continue
        address = ipaddress.IPv4Interface(cidr)
        if any(address.network.subnet_of(network) for network in private_networks):
            matches.append((dev.split("@",1)[0],str(address.network)))
    if len(matches)!=1:
        raise ValueError("Could not identify the private LAN for Manager port "+port)
    dev,network=matches[0]
    args=["in","on",dev,"proto","tcp","from",network,"to","any","port",port,
          "comment","x4-manager-"+uuid.uuid4().hex]
    receipt.parent.mkdir(mode=0o700,exist_ok=True)
    with receipt.open("x") as f:
        json.dump(args,f)
        f.flush()
        os.fsync(f.fileno())
    fd=os.open(str(receipt.parent),os.O_DIRECTORY|os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        run(ufw,"allow",*args,stdout=subprocess.PIPE,text=True,env=dict(os.environ,LC_ALL="C"))
        if not any(row[-2:]==args[-2:] for row in ufw_rules(ufw)):
            raise ValueError("Cannot verify the X4 firewall marker")
    except BaseException:
        remove_firewall(receipt=receipt)
        raise


def remove(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        run("rm", "-rf", "--one-file-system", "--", str(path))


def cleanup(mask):
    if ROOT.resolve() != ROOT or ROOT.stat().st_uid != ROOT.parent.stat().st_uid:
        raise ValueError("Unexpected Manager workspace")
    fd=os.open(str(ROOT),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cleanup_locked(mask)
    finally:
        os.close(fd)


def runtime_cleanup(action):
    subprocess.run(['/usr/bin/python3','-I','-B','-',str(ROOT),action],
                   input=RUNTIME_SOURCE.encode(),check=True,cwd='/')


def validate_emmc_backups(strict=False,owner=None):
    """Validate all expansion journals before allowing retention or removal."""
    allowed={'table.sfdisk','table.json','plan.json','prepared.json',
             'partition_started.json','partition_verified.json',
             'filesystem_started.json','complete.json','needs_recheck.json'}
    owner=os.geteuid() if owner is None else owner
    directory=LEDGER.parent
    if not directory.exists() and not directory.is_symlink():
        return []
    info=directory.lstat()
    if (directory.resolve()!=directory or not stat.S_ISDIR(info.st_mode)
            or info.st_uid!=owner or info.st_mode&0o077):
        raise ValueError('Unsafe eMMC backup parent')
    result=[]
    for folder in directory.iterdir():
        if not folder.name.startswith('emmc-expansion-'):
            if strict:
                raise ValueError('Unexpected integration directory content')
            continue
        info=folder.lstat()
        if (not re.fullmatch(r'emmc-expansion-[a-z0-9_]{8}',folder.name)
                or not stat.S_ISDIR(info.st_mode) or info.st_uid!=owner or info.st_mode&0o077):
            raise ValueError('Unexpected eMMC backup directory')
        children=list(folder.iterdir())
        for file in children:
            item=file.lstat()
            if (file.name not in allowed or not stat.S_ISREG(item.st_mode)
                    or item.st_uid!=owner or item.st_nlink!=1 or item.st_mode&0o077):
                raise ValueError('Unexpected eMMC backup file')
        result.append((folder,children))
    return result


def validate_rdp_backups(owner=None):
    """Recognize only private APT source backups created by RDP maintenance.

    A failed or interrupted repair can leave a partial backup. Preserve it
    during installation; never follow links or read it as configuration.
    """
    owner=os.geteuid() if owner is None else owner
    root=LEDGER.parent/'rdp-apt-backups'
    if not root.exists() and not root.is_symlink():
        return None
    def directory(path):
        item=path.lstat()
        if path.resolve()!=path or not stat.S_ISDIR(item.st_mode) or item.st_uid!=owner or item.st_mode&0o077:
            raise ValueError('Unsafe RDP APT backup directory: '+str(path))
    directory(root.parent)
    directory(root)
    folders=[]
    for folder in sorted(root.iterdir()):
        if not re.fullmatch(r'apt-[a-z0-9_]{8}',folder.name):
            raise ValueError('Unexpected RDP APT backup directory: '+str(folder))
        directory(folder)
        files=list(folder.iterdir())
        for file in files:
            item=file.lstat()
            if (not re.fullmatch(r'(?:[0-9]+\.list|manifest\.json|\.x4-rdp-[a-z0-9_]{8})',file.name)
                    or not stat.S_ISREG(item.st_mode) or item.st_uid!=owner
                    or item.st_nlink!=1 or item.st_mode&0o077):
                raise ValueError('Unexpected RDP APT backup file: '+str(file))
        folders.append((folder,files))
    return root,folders


def validate_retained_backups(owner=None):
    """A fresh install may coexist with known, retained recovery backups only."""
    emmc=validate_emmc_backups(owner=owner)
    rdp=validate_rdp_backups(owner=owner)
    directory=LEDGER.parent
    if not directory.exists():
        return False
    known={folder.name for folder,_ in emmc}
    if rdp is not None:
        known.add(rdp[0].name)
    for entry in directory.iterdir():
        if entry.name not in known:
            raise ValueError('Unexpected integration directory content: '+str(entry))
    return bool(known)


def remove_manager_system_backups():
    """Only explicit backup removal clears validated eMMC and RDP backups."""
    emmc=validate_emmc_backups()
    rdp=validate_rdp_backups()
    for folder,files in emmc+(rdp[1] if rdp else []):
        for file in files:
            file.unlink()
        folder.rmdir()
    if rdp:
        rdp[0].rmdir()

def remove_emmc_backups():
    """Only explicit backup removal clears root-owned expansion journals."""
    for folder,children in validate_emmc_backups():
        for file in children:
            file.unlink()
        folder.rmdir()


def cleanup_locked(mask):
    if (LEDGER.parent/"port_migration.json").exists() or (LEDGER.parent/"port_migration.json").is_symlink():
        raise ValueError("Finish the pending Manager port migration through PuTTY first")
    if (ROOT/".x4-switch.json").exists() or (ROOT/".x4-switch.json").is_symlink():
        raise ValueError("Finish the pending application switch first")
    if mask & 1:
        idle()
        verify()
        receipt=LEDGER.parent/"emmc-revision.json"
        if receipt.exists() or receipt.is_symlink():
            info=receipt.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_nlink!=1 or info.st_mode&0o077:
                raise ValueError("Unexpected eMMC revision receipt")
    if mask & 1 and EMMC_SOURCES is not None:
        load_embedded_maintenance()
        sys.modules['apt_cache_policy'].restore_owned(idle)
    if mask & 2:
        if not mask & 1:
            runtime_cleanup("downloads")
        for name in ("downloads", "installer"):
            directory = ROOT / name
            if directory.is_dir() and not directory.is_symlink():
                for path in directory.glob("x4-manager-test-install-kit-*"):
                    remove(path)
                if not any(directory.iterdir()):
                    directory.rmdir()
        for path in ROOT.iterdir():
            if path.name.startswith("x4-manager-test-install-kit-"):
                remove(path)
    if mask & 4:
        remove_manager_system_backups()
        runtime_cleanup("snapshots" if mask & 1 else "backups")
        for path in ROOT.glob(".app-backup.*"):
            remove(path)
    if mask & 1:
        remove_firewall()
        run("systemctl", "disable", "--now", UNIT)
        if mask & 2:
            runtime_cleanup('downloads-remove')
        runtime_cleanup('app-backups' if mask & 4 else 'app')
        SERVICE.unlink()
        run("systemctl", "daemon-reload")
        LEDGER.unlink()
        receipt=LEDGER.parent/"emmc-revision.json"
        if receipt.exists() or receipt.is_symlink():
            info=receipt.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_nlink!=1 or info.st_mode&0o077:
                raise ValueError("Unexpected eMMC revision receipt")
            receipt.unlink()
        if not any(RULE.parent.iterdir()):
            RULE.parent.rmdir()
        remove(ROOT / "app")
        system_links.remove(ROOT, link_targets())
    if mask & 1:
        SUDOERS.unlink()
        Path(HELPER).unlink()
        if not any(ROOT.iterdir()):
            ROOT.rmdir()


def load_embedded_maintenance():
    for name,source in EMMC_SOURCES:
        module=types.ModuleType(name)
        sys.modules[name]=module
        exec(compile(source,name+'.py','exec'),module.__dict__)


def device_maintenance(action):
    # Only the built, root-owned helper may execute this action. Never import
    # an implementation or trusted key from the mks-writable runtime.
    if EMMC_SOURCES is None or os.geteuid()!=0:
        raise RuntimeError('eMMC cleanup unavailable')
    if (LEDGER.parent/'port_migration.json').exists() or (LEDGER.parent/'port_migration.json').is_symlink():
        raise RuntimeError('port_migration_requires_putty')
    verify()
    fd=os.open(str(ROOT),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (ROOT/'.x4-switch.json').exists() or (ROOT/'.x4-switch.json').is_symlink():
            raise RuntimeError('Finish the pending application switch first')
        load_embedded_maintenance()
        # The HTTP API is not the final trust boundary: recheck the same
        # hardware evidence inside the root-owned helper.
        if action.startswith('rdp-'):
            identity=sys.modules['detection']
            if identity.x4_model(identity.observation()) is None:
                raise RuntimeError('printer_unknown')
        if action=='rdp-log-fix':
            sys.modules['rdp_repair'].repair(idle,progress=sys.modules['operation_progress'].announce)
        elif action=='rdp-repositories':
            sys.modules['rdp_repositories'].repair(idle,progress=sys.modules['operation_progress'].announce)
        elif action in ('rdp-install','rdp-remove'):
            sys.modules['rdp_packages'].apply(action.split('-')[1],idle,progress=sys.modules['operation_progress'].announce)
        elif action=='emmc-cleanup':
            sys.modules['emmc_privileged'].main(idle)
        elif action=='emmc-policy-check':
            sys.modules['emmc_privileged'].policy_check()
        elif action=='emmc-capacity':
            print(json.dumps(sys.modules['emmc_capacity'].verified_tail(),ensure_ascii=False))
        elif action=='emmc-expansion-check':
            sys.modules['emmc_privileged'].expansion_check(idle)
        elif action=='emmc-health':
            sys.modules['emmc_privileged'].storage_diagnose()
        elif action=='emmc-cache-policy':
            sys.modules['emmc_privileged'].cache_prevention(idle)
        elif action=='emmc-expand':
            sys.modules['emmc_privileged'].expansion_apply(idle)
        else:
            raise ValueError('Unknown eMMC maintenance action')
    finally:
        os.close(fd)


def main():
    action = sys.argv[1]
    if action == "firewall" and len(sys.argv) == 2:
        try:
            firewall()
            record()
        except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError) as error:
            raise SystemExit("Manager port 8888: could not configure UFW ({})".format(error))
    elif action in ("uninstall", "apply") and len(sys.argv) == 3 and sys.argv[2] in "1 2 3 4 5 6 7".split():
        if action == "uninstall":
            if int(sys.argv[2]) & 1:
                idle()
                verify()
            run("systemd-run", "--unit=x4-manager-uninstall", "--collect",
                "--on-active=4s", HELPER, "apply", sys.argv[2])
        else:
            cleanup(int(sys.argv[2]))
    elif action in ("emmc-cleanup","emmc-policy-check","emmc-expansion-check","emmc-expand","emmc-capacity","emmc-health","emmc-cache-policy","rdp-log-fix","rdp-install","rdp-remove","rdp-repositories") and len(sys.argv) == 2:
        device_maintenance(action)
    else:
        raise SystemExit(2)

if __name__ == "__main__":
    main()
