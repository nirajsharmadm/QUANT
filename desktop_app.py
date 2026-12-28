"""Desktop launcher for QUANT — Indian Market Quant Trading Terminal (.exe entry point).

Runs the FastAPI + WebSocket backend in the background and opens a SINGLE native desktop
app window (via pywebview / Edge WebView2) with NO black console window and NO browser tabs.
Closing the window shuts down the backend cleanly. Reads optional .env next to QUANT.exe.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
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


def _setup_windowed_logging(base_dir: Path) -> None:
    """When packaged with --noconsole, sys.stdout/stderr are None; redirect to quant.log."""
    log_dir = base_dir / "data" / "runtime"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "quant.log"
    if sys.stdout is None:
        sys.stdout = open(log_file, "a", encoding="utf-8", buffering=1)  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = open(log_file, "a", encoding="utf-8", buffering=1)  # type: ignore[assignment]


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


def _wait_for_health(url: str, timeout_s: float = 30.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def _launch_app_mode_browser(url: str) -> subprocess.Popen | None:
    """Fallback: open Edge/Chrome in standalone --app mode (single window, no tabs or URL bar)."""
    candidates = [
        "msedge",
        "chrome",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for exe in candidates:
        path = shutil.which(exe) if not os.path.isabs(exe) else (exe if os.path.isfile(exe) else None)
        if path:
            try:
                return subprocess.Popen(
                    [path, f"--app={url}", "--window-size=1440,900", "--disable-extensions"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                continue
    webbrowser.open(url)
    return None


def main() -> None:
    base_dir = _app_base_dir()
    _setup_windowed_logging(base_dir)
    _load_dotenv_if_present(base_dir / ".env")

    backend_dir = base_dir / "backend"
    if not getattr(sys, "frozen", False) and backend_dir.is_dir():
        sys.path.insert(0, str(backend_dir))

    port = _find_free_port(int(os.getenv("QUANT_PORT", "8000")))
    url = f"http://127.0.0.1:{port}"
    health_url = f"{url}/api/health"

    import uvicorn
    from app.main import app

    server_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(server_config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    print(f"[QUANT] Starting backend at {url} ...")
    ready = _wait_for_health(health_url, timeout_s=35.0)
    print(f"[QUANT] Backend ready={ready} | DB={base_dir / 'data' / 'runtime' / 'quant.db'}")

    # 1. Preferred: native single desktop window via pywebview (Edge WebView2, zero Chrome tabs, zero console)
    opened_native = False
    try:
        import webview  # type: ignore[import-not-found]

        window = webview.create_window(
            title="QUANT — Indian Market Quant Trading Terminal",
            url=url,
            width=1460,
            height=920,
            min_size=(1024, 680),
            background_color="#0a0e14",
        )
        opened_native = True
        webview.start(debug=False)
        del window
    except Exception as exc:
        print(f"[QUANT] pywebview unavailable ({exc}); falling back to app-mode window.")

    if opened_native:
        server.should_exit = True
        thread.join(timeout=3.0)
        return

    # 2. Fallback: Edge/Chrome standalone --app window (still NO console window, NO browser tabs)
    proc = _launch_app_mode_browser(url)
    try:
        if proc is not None:
            proc.wait()
        else:
            while thread.is_alive():
                thread.join(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)


if __name__ == "__main__":
    main()
