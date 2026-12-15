"""Startet AI Code Assistant: lokaler Server + App-Fenster.

Reihenfolge der Fenster-Varianten:
1. pywebview (natives Fenster mit Ordner-Dialog), falls installiert
2. Edge/Chrome im App-Modus (eigenes Fenster ohne Browserleisten)
3. normaler Standardbrowser
Bei 2 und 3 beendet sich AI Code Assistant von selbst, wenn das Fenster geschlossen wurde.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .server import App, serve


def _find_app_browser() -> str | None:
    cands = []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                          Path(base) / "Google/Chrome/Application/chrome.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                  Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    else:
        for n in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            p = shutil.which(n)
            if p:
                cands.append(Path(p))
    for c in cands:
        if c.exists():
            return str(c)
    return None


def _exit_when_window_closed(app: App):
    """Beendet AI Code Assistant, wenn länger als 20 s kein Fenster mehr verbunden ist."""
    seen = False
    idle_since = None
    while True:
        time.sleep(2)
        n = len(app.bus.clients)
        if n:
            seen, idle_since = True, None
        elif seen:
            idle_since = idle_since or time.time()
            if time.time() - idle_since > 20 and not (app.agent and app.agent.busy):
                os._exit(0)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kern", description="AI Code Assistant – lokaler Programmier-Assistent")
    ap.add_argument("--port", type=int, default=0, help="fester Port (Standard: frei wählen)")
    ap.add_argument("--browser", action="store_true", help="im Standardbrowser öffnen")
    ap.add_argument("--headless", action="store_true", help="nur Server starten (für Tests)")
    ap.add_argument("--project", help="Projektordner direkt öffnen")
    args = ap.parse_args(argv)

    app = App()
    httpd = serve(app, args.port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if args.project:
        app.open_project(args.project)
    if not args.headless and app.settings.get("auto_update"):
        app.start_update_check()
    if app.settings.get("github_token"):
        threading.Thread(target=app.github_refresh_user, daemon=True).start()

    if args.headless:
        print(f"AI Code Assistant läuft: {url}?token={app.token}", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return

    if not args.browser:
        try:
            import webview  # pywebview – natives Fenster

            class Api:
                def choose_folder(self):
                    win = webview.windows[0]
                    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
                    res = win.create_file_dialog(kind)
                    if not res:
                        return None
                    return res[0] if isinstance(res, (list, tuple)) else res

            app.native_window = True
            webview.create_window("AI Code Assistant", url, js_api=Api(), width=1180, height=820, min_size=(720, 520),
                                  text_select=True)
            webview.start()
            if app.agent:
                app.agent.stop()
            os._exit(0)
        except Exception as e:  # noqa: BLE001 – fehlende Fensterkomponente → nächste Variante
            app.native_window = False
            print(f"Natives Fenster nicht verfügbar ({e}); nutze App-Modus des Browsers.", flush=True)

        exe = _find_app_browser()
        if exe:
            profile = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / ".kern-fenster"
            flags = 0x08000000 if os.name == "nt" else 0
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1180,820",
                              "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()
        else:
            webbrowser.open(url)
            threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()
    else:
        webbrowser.open(url)
        threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()

    print(f"AI Code Assistant läuft unter {url}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
