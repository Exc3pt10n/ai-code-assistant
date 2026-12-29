"""Startet AI Code Assistant: lokaler Server + App-Fenster.

Reihenfolge der Fenster-Varianten:
1. pywebview (natives Fenster mit Ordner-Dialog), falls installiert
2. Edge/Chrome im App-Modus (eigenes Fenster ohne Browserleisten)
3. normaler Standardbrowser
Bei 2 und 3 beendet sich AI Code Assistant von selbst, wenn das Fenster geschlossen wurde.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import programmpfad, sprache

programmpfad.schuetzen()                 # vor allem anderen: keine Programme aus dem aktuellen Ordner starten

from .server import App, serve  # noqa: E402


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
            p = programmpfad.finde(n)
            if p:
                cands.append(Path(p))
    for c in cands:
        if c.exists():
            return str(c)
    return None


_QUIT = threading.Lock()


def _schutz_aufraeumen():
    """I1: Reste des Schreibschutzes zurücknehmen (Auftrag beim Schließen abgebrochen, App abgestürzt)."""
    from . import abschottung, protokoll
    if not abschottung.verfuegbar():
        return
    try:
        for f in abschottung.aufraeumen():
            protokoll.LOG.warning("Schreibschutz nicht ganz zurückgenommen: %s", f)
    except Exception as e:  # noqa: BLE001 – Start und Ende der App dürfen daran nicht scheitern
        protokoll.error("Schreibschutz aufräumen", e)


def _cleanup(app: App | None):
    """Vor dem Beenden: Programme beenden, die das Modell gestartet hat (A2), und das Modell entladen."""
    from . import backends, programme, protokoll
    helfer = programme.helfer_beenden()
    try:
        programme.stop_everything()
    except Exception:  # noqa: BLE001 – das Entladen soll trotzdem laufen
        pass
    _schutz_aufraeumen()
    if app is None or app.settings.get("unload_on_exit", True) is not False:
        gone = backends.unload_used()
        if gone:
            protokoll.LOG.info("Beim Schließen entladen: %s", ", ".join(gone))
    helfer.join(8)


def _quit(app: App | None = None):
    """App beenden. Nur einmal: Fenster-Ende und Sicherheits-Timer können sich überschneiden."""
    if not _QUIT.acquire(blocking=False):
        time.sleep(30)                      # der andere Thread räumt schon auf und beendet dann alles
    try:
        if app is not None and app.agent:
            app.queue_paused = True         # sonst beginnt beim Beenden noch der nächste Auftrag der Warteschlange
            app.agent.stop()                # laufende Antwort abbrechen, sonst hält sie das Modell fest
            ende = time.monotonic() + 8     # der Auftrag schließt sich selbst ab: Verlauf und „Rückgängig“ bleiben erhalten
            while getattr(app.agent, "busy", False) and time.monotonic() < ende:
                time.sleep(0.05)
            app.agent.beweis.stoppen(5)     # Testlauf der Beweisprüfung beenden, ihre Kopie löschen
        if getattr(app, "geplant", None):
            app.geplant.beenden()           # I2: Änderungen des geplanten Auftrags noch auf seinem Zweig sichern
        _cleanup(app)
    finally:
        os._exit(0)


def _signale(app: App) -> None:
    """Linux und macOS: Beim Abmelden, Herunterfahren und Schließen des Terminals beendet das System die App mit SIGTERM oder SIGHUP.
    Ohne das hier wäre sie sofort weg, und ein laufender Container der Testumgebung oder ein geladenes Modell bliebe zurück."""
    if os.name == "nt":
        return
    codes = [s for s in (signal.SIGTERM, signal.SIGHUP) if signal.getsignal(s) is signal.SIG_DFL]       # nohup schaltet SIGHUP ab, das bleibt so
    if not codes:
        return
    lesen, schreiben = os.pipe()
    os.set_blocking(schreiben, False)

    def warten():
        while True:
            try:
                if os.read(lesen, 1)[0] in codes:
                    _quit(app)
            except (OSError, IndexError):
                return
    # Das Fenster hält den Hauptthread fest, dort kommt eine Python-Funktion vielleicht nie dran. Die Nummer des Signals schreibt
    # Python dagegen sofort in die Leitung.
    signal.set_wakeup_fd(schreiben, warn_on_full_buffer=False)
    for s in codes:
        signal.signal(s, lambda *_: None)
    threading.Thread(target=warten, daemon=True).start()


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
            if time.time() - idle_since > 20 and not app.beschaeftigt() \
                    and not app.geplant.cur:
                _quit(app)


def _screens(webview) -> list[tuple[int, int, int, int]]:
    try:
        return [(int(s.x), int(s.y), int(s.width), int(s.height)) for s in webview.screens]
    except Exception:  # noqa: BLE001 – ältere pywebview-Versionen kennen keine Bildschirmliste
        return []


def window_geometry(saved: dict, screens: list[tuple[int, int, int, int]]) -> dict:
    """Gespeicherte Fenstergröße/-position prüfen: nie kleiner als nötig, nie außerhalb aller Bildschirme
    (z. B. nachdem ein zweiter Monitor abgesteckt wurde)."""
    def num(k, d):
        try:
            return int(saved.get(k, d))
        except (TypeError, ValueError):
            return d
    w, h = max(720, num("w", 1180)), max(520, num("h", 820))
    x, y = saved.get("x"), saved.get("y")
    if x is not None and y is not None:
        x, y = num("x", 0), num("y", 0)
        visible = any(sx - 40 <= x <= sx + sw - 120 and sy - 10 <= y <= sy + sh - 80 for sx, sy, sw, sh in screens)
        if not visible:
            x = y = None
        else:
            for sx, sy, sw, sh in screens:
                if sx <= x < sx + sw and sy <= y < sy + sh:
                    w, h = min(w, sw), min(h, sh)
    return {"w": w, "h": h, "x": x, "y": y, "max": bool(saved.get("max"))}


def _remember_window(win, app, geo: dict):
    """Größe, Position und „maximiert“ merken und beim Schließen speichern."""
    state = dict(geo)
    try:
        ev = win.events

        def resized(width, height):
            if not state["max"] and width > 100 and height > 100:
                state["w"], state["h"] = int(width), int(height)

        def moved(x, y):
            if not state["max"] and x > -10000 and y > -10000:     # minimierte Fenster liegen bei -32000
                state["x"], state["y"] = int(x), int(y)

        def maximized():
            state["max"] = True
            state["min"] = False

        def minimized():
            state["min"] = True

        def restored():
            # „Wiederherstellen“ aus der Taskleiste nach dem Minimieren ändert „maximiert“ nicht
            if state.pop("min", False):
                return
            state["max"] = False

        def closing():
            app.settings.update(window={k: state[k] for k in ("w", "h", "x", "y", "max")})

        ev.resized += resized
        ev.moved += moved
        ev.maximized += maximized
        ev.minimized += minimized
        ev.restored += restored
        ev.closing += closing
    except Exception:  # noqa: BLE001 – ohne Ereignisse startet das Fenster eben in Standardgröße
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kern", description="AI Code Assistant – lokaler Programmier-Assistent")
    ap.add_argument("--port", type=int, default=0, help=sprache.t("fester Port (Standard: frei wählen)"))
    ap.add_argument("--browser", action="store_true", help=sprache.t("im Standardbrowser öffnen"))
    ap.add_argument("--headless", action="store_true", help=sprache.t("nur Server starten (für Tests); die Ausgabe enthält den Zugang zur App"))
    ap.add_argument("--project", help=sprache.t("Projektordner direkt öffnen"))
    from . import kommandozeile
    kommandozeile.optionen(ap)              # I3: Auftrag ohne Oberfläche (-p)
    args = ap.parse_args(argv)
    kommandozeile.aufrufordner(args)
    if args.prompt is not None:
        sys.exit(kommandozeile.ausfuehren(args))

    from . import __version__, protokoll
    protokoll.setup()                       # Fehler aus allen Threads landen im Fehlerprotokoll (R2)
    protokoll.LOG.info("Start AI Code Assistant %s", __version__)
    app = App()
    _signale(app)
    httpd = serve(app, args.port)
    base = f"http://127.0.0.1:{httpd.server_address[1]}/"
    url = f"{base}?token={app.token}"        # ohne Zugang liefert der Server nichts aus
    if args.project:
        app.open_project(args.project)
    elif (zuletzt := app.installiert.get("project")) and Path(zuletzt).is_dir():
        app.open_project(zuletzt)            # wie beim Neustart nach einem Update
    def reste():
        from . import beweis
        _schutz_aufraeumen()
        beweis.aufraeumen()                  # Kopien, die nach einem Absturz liegen blieben
    threading.Thread(target=reste, daemon=True).start()
    app.geplant.starten()
    app.beobachtung.starten()
    if not args.headless and app.settings.get("auto_update") and not app.installiert.get("fehler"):
        app.start_update_check()
    else:
        threading.Thread(target=app.freigabe_suchen, daemon=True).start()
    if app.settings.get("github_token"):
        threading.Thread(target=app.github_refresh_user, daemon=True).start()

    if args.headless:
        print(sprache.t("AI Code Assistant läuft: {0}", url), flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            _quit(app)

    if not args.browser:
        try:
            if sys.platform.startswith("linux") and not any(map(importlib.util.find_spec, ("gi", "qtpy"))):
                raise ImportError("GTK/Qt")   # sonst schreibt pywebview seitenlange Fehler ins Terminal
            import webview  # pywebview – natives Fenster

            class Api:
                def choose_folder(self):
                    win = webview.windows[0]
                    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
                    res = win.create_file_dialog(kind)
                    if not res:
                        return None
                    return res[0] if isinstance(res, (list, tuple)) else res

                def save_file(self, kennung, nr, sicht=""):
                    """Angebotene Datei speichern. Den Pfad wählt der Nutzer im Dialog, die Seite nennt nur das Angebot."""
                    from . import angebot
                    return angebot.dialog(app, webview, kennung, nr, sicht)

            app.native_window = True
            geo = window_geometry(app.settings.get("window") or {}, _screens(webview))
            win = webview.create_window("AI Code Assistant", url, js_api=Api(), width=geo["w"], height=geo["h"],
                                        x=geo["x"], y=geo["y"], maximized=geo["max"], min_size=(720, 520),
                                        text_select=True)
            _remember_window(win, app, geo)
            storage = None
            try:                                            # lokale Websuche im unsichtbaren Fenster (Edge-Engine)
                from . import browsersuche, web
                from .config import data_dir
                fenster = browsersuche.WebviewWindow(webview)

                def main_closed():
                    fenster.close()                         # sonst hielte das Suchfenster das Programm offen
                    threading.Timer(5, lambda: _quit(app)).start()
                win.events.closed += main_closed
                web.BROWSER = browsersuche.BrowserSearch(
                    fenster, notify=lambda text: app.bus.publish({"type": "notice_global", "text": text}))
                storage = data_dir() / "browser"
                storage.mkdir(parents=True, exist_ok=True)
            except Exception as e:  # noqa: BLE001 – Suche fällt dann auf DuckDuckGo direkt zurück
                storage = None
                print(sprache.t("Browser-Suche nicht verfügbar ({0})", e), flush=True)
            if storage:                                     # Profil behalten: Cookie-Abfrage nur einmal
                webview.start(private_mode=False, storage_path=str(storage))
            else:
                webview.start()
            _quit(app)
        except Exception as e:  # noqa: BLE001 – fehlende Fensterkomponente → nächste Variante
            app.native_window = False
            print(sprache.t("Natives Fenster nicht verfügbar ({0}); nutze App-Modus des Browsers.", e), flush=True)

        exe = _find_app_browser()
        if exe:
            profile = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / ".kern-fenster"
            flags = 0x08000000 if os.name == "nt" else 0
            subprocess.Popen([exe, f"--app={app.start_adresse(base)}", f"--user-data-dir={profile}", "--window-size=1180,820",
                              "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()
        else:
            webbrowser.open(app.start_adresse(base))
            threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()
    else:
        webbrowser.open(app.start_adresse(base))
        threading.Thread(target=_exit_when_window_closed, args=(app,), daemon=True).start()

    print(sprache.t("AI Code Assistant läuft unter {0}", base), flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        _quit(app)


if __name__ == "__main__":
    main()
