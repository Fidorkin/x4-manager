#!/usr/bin/env python3
"""Run only from a trusted checkout outside /opt/x4-manager."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from modules import manager_installer as installer, package_store


def main():
    parser = argparse.ArgumentParser(description="Trusted local Manager source upgrade")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "install"):
        p = sub.add_parser(action)
        p.add_argument("--bundle", type=Path, required=True)
        p.add_argument("--sha256", required=True, help="Independently trusted package hash")
        p.add_argument("--version", required=True)
        p.add_argument("--commit", required=True, help="Expected trusted source commit")
        if action == "install":
            p.add_argument("--confirm", action="store_true", required=True)
    sub.add_parser("recover")
    args = parser.parse_args()
    if ROOT == installer.TARGET or installer.TARGET in ROOT.parents:
        parser.error("Use a trusted checkout outside the installed Manager directory")
    try:
        if args.action == "recover":
            installer.recover()
        else:
            installer.prepare(args.bundle, args.sha256, args.version, args.commit,
                              apply=args.action == "install")
    except (installer.InstallError, package_store.StoreError, OSError, ValueError,
            subprocess.SubprocessError) as exc:
        print("Manager upgrade failed:", exc, file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError) and exc.stdout:
            print(exc.stdout, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
