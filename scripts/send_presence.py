"""One-shot presence sender for a separately enabled systemd timer."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.feedback import send_presence, sync_statistics_consent

def main():
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    version = next(ast.literal_eval(n.value) for n in tree.body
                   if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets))
    sync_statistics_consent(version)
    send_presence(version)

if __name__ == "__main__":
    main()
