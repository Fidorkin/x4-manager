#!/bin/bash
# X4 Manager 0.45.4-dev: download and verify the pinned kit, then run one action.
set -eu
ACTION=${1:-install}
case "$ACTION" in
  install|check|check-layout|upgrade-layout|activate|recover|prepare) ;;
  *) echo "Usage: bash install.sh [install|check|check-layout|upgrade-layout|activate|recover|prepare]" >&2; exit 2 ;;
esac
KIT=x4-manager-test-kit-0.45.4-dev.zip
BASE="$HOME/x4-manager-test-0.45.4-dev"
WORK=$(mktemp -d "$HOME/.x4-test-0.45.4.XXXXXX")
trap 'rm -rf -- "$WORK"' EXIT
if [ ! -e "$BASE" ] && [ ! -L "$BASE" ]; then
  cd "$WORK"
  if [ -f "$HOME/$KIT" ]; then
    cp -- "$HOME/$KIT" "$KIT"
  else
    curl -4 -fSL --connect-timeout 10 --max-time 120 'https://raw.githubusercontent.com/Fidorkin/x4-manager/882d2cf509ea56828ad369f1eb549df6f9b0689d/artifacts/x4-manager-test-kit-0.45.4-dev.zip' -o "$KIT"
  fi
  printf '%s  %s\n' '2d6dbd775f7fd25b680c4b049a6f11ee92293c4e3619bf964562558413c55bf5' "$KIT" | sha256sum -c -
  python3 -B -m zipfile -e "$KIT" bundle
  python3 -B -m zipfile -e bundle/x4.manager-0.45.4-dev.zip bundle/app
  cp -- "$KIT" bundle/
  mv -T --no-clobber -- bundle "$BASE"
  test ! -e bundle
fi
test -d "$BASE"
test ! -L "$BASE"
cd "$BASE"
printf '%s  %s\n' '2d6dbd775f7fd25b680c4b049a6f11ee92293c4e3619bf964562558413c55bf5' "$KIT" | sha256sum -c -
python3 -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile
with ZipFile("x4-manager-test-kit-0.45.4-dev.zip") as source:
    for member in source.infolist():
        if Path(member.filename).read_bytes() != source.read(member):
            raise SystemExit("Kit file differs from the verified archive: " + member.filename)
PY
sha256sum --quiet -c SHA256SUMS
python3 -B - <<'PY'
from pathlib import Path
from zipfile import ZipFile
root = Path("app")
if root.is_symlink() or any(path.is_symlink() for path in root.rglob("*")):
    raise SystemExit("Unexpected link in the extracted kit")
with ZipFile("x4.manager-0.45.4-dev.zip") as source:
    names = {member.filename for member in source.infolist() if not member.is_dir()}
    if {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()} != names:
        raise SystemExit("Unexpected file list in the extracted kit")
    for name in sorted(names):
        if (root / name).read_bytes() != source.read(name):
            raise SystemExit("Extracted kit differs from the verified ZIP: " + name)
PY
cd app
# This is the public factory default, not a stored user password.
# It is tried once, only after the clean-install preflight succeeds as mks.
# No password is passed in command arguments or written to files.
authorize_clean_install() {
  if sudo -n -v 2>/dev/null; then
    return 0
  fi
  if [ "$(id -un)" = mks ] && printf '%s\n' 'makerbase' | sudo -S -p '' -v >/dev/null 2>&1; then
    return 0
  fi
  sudo -v
}
case "$ACTION" in
  prepare) printf 'Verified kit: %s\n' "$BASE/app" ;;
  check)
    if [ -d /home/mks/x4-manager/app ]; then
      python3 -B installer/activate.py --check
    else
      python3 -B installer/clean.py --check
    fi ;;
  install)
    python3 -B installer/clean.py --check
    authorize_clean_install
    python3 -B installer/clean.py --install ;;
  check-layout)
    sudo -v
    python3 -B installer/activate.py --check-layout ;;
  upgrade-layout)
    sudo -v
    python3 -B installer/activate.py --check-layout
    python3 -B installer/activate.py --upgrade-layout ;;
  activate)
    python3 -B installer/activate.py --check
    sudo -v
    python3 -B installer/activate.py --activate ;;
  recover)
    sudo -v
    python3 -B installer/activate.py --recover ;;
esac
