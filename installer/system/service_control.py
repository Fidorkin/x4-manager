"""Unprivileged Manager-only service control and HTTP health verification."""
from http.client import HTTPConnection, HTTPException
import ipaddress
import json
from pathlib import Path
import subprocess
import time

HELPER='/usr/local/sbin/x4-manager-maintenance'
UNIT='x4-manager-home.service'
PORT=8888
LEGACY_PORT=8088

def service_port(unit=Path('/etc/systemd/system')/UNIT):
    # The owned legacy unit used its runtime default; the new unit pins 8888.
    try:
        text=unit.read_text()
        if 'home_install.py start\n' in text:return LEGACY_PORT
    except OSError:pass
    return PORT

ACTIONS={'stop':'online-service-stop','start':'online-service-start',
         'rollback-stop':'online-rollback-stop','rollback-start':'online-rollback-start'}


def local_addresses(run=subprocess.run):
    data=run(['/sbin/ip','-o','-4','addr','show','scope','global'],check=True,
             stdout=subprocess.PIPE,text=True,timeout=5).stdout
    private=tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    return sorted({str(ipaddress.IPv4Interface(row.split()[3]).ip)
                   for row in data.splitlines() if len(row.split())>=4
                   and row.split()[2]=='inet'
                   and any(ipaddress.IPv4Interface(row.split()[3]).ip in net for net in private)})


class Service:
    def __init__(self,guard=lambda:None,run=subprocess.run,connection=HTTPConnection,addresses=local_addresses,sleep=time.sleep):
        self.guard=guard;self.run=run;self.connection=connection;self.addresses=addresses;self.sleep=sleep
        self.rollback=False

    def control(self,action):
        if action not in ACTIONS:raise ValueError('invalid_service_action')
        self.rollback=action.startswith('rollback-')
        if not self.rollback:self.guard()
        self.run(['/usr/bin/sudo','-n',HELPER,ACTIONS[action]],check=True,cwd='/',
                 stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=40)

    def verify(self,app,info):
        expected={'manager_id':'x4-manager','installer_version':info['installer_version'],
                  'version':info['core_version'],'api_version':info['api_version']}
        for _ in range(12):
            if not self.rollback:self.guard()
            active=self.run(['/bin/systemctl','is-active',UNIT],stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,timeout=5).returncode==0
            if active:
                for host in self.addresses():
                    conn=self.connection(host,service_port(),timeout=2)
                    try:
                        for path,marker in (('/api/system',None),('/',b'id="app-shell"'),
                                            ('/app.js',b'X4PublishedLayout'),('/app.css',b'.card')):
                            if not self.rollback:self.guard()
                            conn.request('GET',path)
                            response=conn.getresponse();data=response.read(2097153)
                            if response.status!=200 or not data or len(data)>2097152:raise ValueError('invalid_health_response')
                            if marker is not None:
                                if marker not in data:raise ValueError('incomplete_interface')
                            else:
                                payload=json.loads(data)
                                if any(payload.get(k)!=v for k,v in expected.items()):raise ValueError('unexpected_manager_version')
                        return
                    except (HTTPException,OSError,ValueError,TypeError,AttributeError):pass
                    finally:conn.close()
            self.sleep(1)
        raise RuntimeError('manager_health_check_failed')


def manager_url(root, addresses=local_addresses, connection=HTTPConnection):
    """Return a LAN URL only if the installed release answers on the expected port."""
    from installer.verification.local_inventory import safe_path, read_json
    try:
        info = read_json(safe_path(Path(root), 'installer/build_info.json'))
        expected = {'manager_id':'x4-manager','installer_version':info['installer_version'],
                    'version':info['core_version'],'api_version':info['api_version']}
        for host in addresses():
            port=service_port()
            conn = connection(host,port,timeout=2)
            try:
                conn.request('GET','/api/system')
                response = conn.getresponse()
                raw = response.read(2097153)
                if response.status == 200 and len(raw) <= 2097152:
                    payload = json.loads(raw)
                    if all(payload.get(k) == v for k,v in expected.items()):
                        return 'http://{}:{}/'.format(host,port)
            except (HTTPException,OSError,ValueError,TypeError,AttributeError):
                pass
            finally:
                conn.close()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        pass
    return None
