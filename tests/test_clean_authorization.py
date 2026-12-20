"""Mock sudo and user identity; never run actual privileged commands."""
from pathlib import Path
import subprocess
import unittest

class CleanAuthorization(unittest.TestCase):
    def test_authentication_paths(self):
        script=(Path(__file__).resolve().parents[1]/'install.sh').read_text()
        start=script.index('authorize_clean_install() {')
        stop=script.index('\ncase "$ACTION" in',start)
        auth=script[start:stop]
        stub=r'''
set -eu
id(){ printf '%s\n' "$LOGIN"; }
sudo(){
  case "$*" in
    "-n -v") echo cached >>"$LOG"; [ "$CASE" = cached ];;
    "-S -p  -v") echo factory >>"$LOG"; IFS= read -r password; [ "$CASE" = factory ] && [ "$password" = makerbase ];;
    "-v") echo manual >>"$LOG"; [ "$CASE" != failure ];;
    *) return 99;;
  esac
}
'''
        import tempfile
        for case,login,expected,code in [
            ('cached','mks',['cached'],0),('factory','mks',['cached','factory'],0),
            ('manual','mks',['cached','factory','manual'],0),('manual','other',['cached','manual'],0),
            ('failure','mks',['cached','factory','manual'],1)]:
            with self.subTest(case=case,login=login),tempfile.TemporaryDirectory() as tmp:
                log=Path(tmp)/'log'
                result=subprocess.run(['bash','-c',stub+auth+'\nauthorize_clean_install'],env={'LOG':str(log),'CASE':case,'LOGIN':login},capture_output=True)
                self.assertEqual(result.returncode,code)
                self.assertEqual(log.read_text().splitlines(),expected)
        self.assertIn('python3 -B installer/clean.py --check\n    authorize_clean_install',script)
