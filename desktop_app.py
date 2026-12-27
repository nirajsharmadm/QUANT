"""Desktop launcher for QUANT — Indian Market Quant Trading Terminal (.exe entry point).

Starts the FastAPI + WebSocket backend (serving the bundled React terminal UI) on a local
port and opens it cleanly in your browser. Reads optional .env placed next to QUANT.exe.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _load_dotenv_if_present(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _find_free_port(preferred: int = 8000) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def _wait_for_health(url: str, timeout_s: float = 25.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.35)
    return False


def main() -> None:
    base_dir = _app_base_dir()
    _load_dotenv_if_present(base_dir / ".env")

    # Ensure backend package is importable in dev mode
    backend_dir = base_dir / "backend"
    if not getattr(sys, "frozen", False) and backend_dir.is_dir():
        sys.path.insert(0, str(backend_dir))

    port = _find_free_port(int(os.getenv("QUANT_PORT", "8000")))
    url = f"http://127.0.0.1:{port}"
    health_url = f"{url}/api/health"

    import uvicorn
    from app.main import app

    server_config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(server_config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    print("=" * 60)
    print("  QUANT — Indian Market Quant Trading Terminal (₹0 Stack)")
    print("=" * 60)
    print(f"  Starting engine at {url} ...")

    if _wait_for_health(health_url, timeout_s=30.0):
        print(f"  READY! Opening {url} in your browser.")
        print("  Close this window (or press Ctrl+C) to stop QUANT.")
        print(f"  Data stored safely in: {base_dir / 'data' / 'runtime' / 'quant.db'}")
        webbrowser.open(url)
    else:
        print("  WARNING: Backend took longer than expected to respond.")
        print(f"  Try opening {url} manually in a few seconds.")

    try:
        while thread.is_alive():
            thread.join(timeout=0.5)
    except KeyboardInterrupt:
        print("\n  Shutting down QUANT gracefully...")
        server.should_exit = True
        thread.join(timeout=3.0)


if __name__ == "__main__":
    main()
