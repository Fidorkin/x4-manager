"""Start the local X4 Manager HTTP server from the installed application."""
from pathlib import Path
import sys


def main():
    core = Path(__file__).resolve().parents[1] / 'core'
    sys.path.insert(0, str(core))
    from api_server import main as serve

    return serve()


if __name__ == '__main__':
    raise SystemExit(main())
