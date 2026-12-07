"""RAMPilot Desktop Application Launcher.

Runs RAMPilot as a native Windows desktop application window instead of
a browser tab, with an embedded Edge WebView2 canvas, custom title bar,
and graceful fallback.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

# Resolve resource paths for both standard execution and PyInstaller bundled builds
if getattr(sys, "frozen", False):
    BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Import the Flask application
try:
    from app import app
    app.template_folder = os.path.join(BASE_DIR, "templates")
    app.static_folder = os.path.join(BASE_DIR, "static")
except ImportError as err:
    print(f"Error importing RAMPilot app: {err}")
    sys.exit(1)


def find_free_port(preferred: int = 5000) -> int:
    """Check if preferred port is free; otherwise choose an open port dynamically."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", preferred))
            return preferred
    except OSError:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def wait_for_server(url: str, timeout: float = 12.0) -> bool:
    """Poll the health endpoint until the server is ready."""
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def launch_fallback_app_mode(url: str):
    """Fallback: open as a standalone app window using Edge or Chrome app mode."""
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in candidates:
        if os.path.isfile(exe):
            try:
                subprocess.run([exe, f"--app={url}", "--window-size=1280,820"])
                return
            except Exception:
                pass
    # If no dedicated app-mode browser is found, use standard default browser
    webbrowser.open(url)


def main():
    port = find_free_port(5000)
    server_url = f"http://127.0.0.1:{port}"
    health_url = f"{server_url}/api/live"

    # Start Flask in a background daemon thread
    server_thread = threading.Thread(
        target=lambda: app.run(
            host="127.0.0.1",
            port=port,
            debug=False,
            use_reloader=False,
            threaded=True,
        ),
        name="RAMPilot-Server",
        daemon=True,
    )
    server_thread.start()

    # Wait for the backend to be fully responsive
    if not wait_for_server(health_url, timeout=10.0):
        print(f"Warning: Backend server did not respond at {health_url} in time, proceeding anyway...")

    # Launch as a desktop application window
    try:
        import webview
        # Configure WebView window
        window = webview.create_window(
            title="RAMPilot - Memory Management Lab",
            url=server_url,
            width=1280,
            height=820,
            min_size=(960, 640),
            resizable=True,
            text_select=True,
            background_color="#0f172a",  # Smooth dark slate background
        )
        webview.start()
    except Exception as exc:
        print(f"WebView launch failed: {exc}. Launching in standalone application window mode...")
        launch_fallback_app_mode(server_url)


if __name__ == "__main__":
    main()
