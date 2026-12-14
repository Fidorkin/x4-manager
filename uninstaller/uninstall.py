"""Invoke the installed, root-owned X4 helper. Never execute a local script with sudo."""
import argparse
import subprocess

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--remove-manager',action='store_true')
    parser.add_argument('--installer-files',action='store_true')
    parser.add_argument('--backups',action='store_true')
    parser.add_argument('--confirm',action='store_true')
    a = parser.parse_args()
    mask = int(a.remove_manager)+2*int(a.installer_files)+4*int(a.backups)
    if not mask or not a.confirm:
        parser.error('Choose removal targets and supply --confirm')
    subprocess.run(['sudo','-n','/usr/local/sbin/x4-manager-maintenance','uninstall',str(mask)],check=True)
