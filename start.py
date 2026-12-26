"""Start the planning API and the web interface together. Press Ctrl+C to stop both."""

import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
POLL_SECONDS = 0.25


def main() -> int:
    python = BACKEND / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    # Vite is started directly because stopping an npm wrapper would leave it running.
    vite = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
    node = shutil.which("node")
    if not (node and python.exists() and vite.exists()):
        print("RouteWise is not installed yet. Follow the install steps in README.md.")
        return 1

    print("Starting RouteWise. Press Ctrl+C to stop.", flush=True)
    api = subprocess.Popen([python, "-m", "uvicorn", "app.main:app", "--port", "8000"], cwd=BACKEND)
    servers = {"planning API": api}
    try:
        while api.poll() is None and not api_is_ready():
            time.sleep(POLL_SECONDS)
        if api.poll() is None:
            servers["web interface"] = subprocess.Popen([node, vite], cwd=FRONTEND)
        while True:
            for name, server in servers.items():
                if server.poll() is not None:
                    print(f"The {name} stopped unexpectedly. See its message above.")
                    return 1
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        return 0
    finally:
        for server in servers.values():
            server.terminate()
        for server in servers.values():
            server.wait()


def api_is_ready() -> bool:
    try:
        with urlopen("http://127.0.0.1:8000/api/health", timeout=1):
            return True
    except (URLError, TimeoutError):
        return False


if __name__ == "__main__":
    sys.exit(main())
