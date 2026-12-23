"""Das eigene Fenster unter Windows mit der strengen Skript-Regel: Oberfläche und Ordner-Dialog-Brücke gehen, Skripte in
eingeschleustem HTML nicht."""
import json
import os
import subprocess
import sys

import pytest

SKRIPT = r"""
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
import webview
from kern.server import App, serve
app = App()
app.native_window = True
httpd = serve(app)

class Api:
    def ping(self):
        return "pong"

win = webview.create_window("Test", f"http://127.0.0.1:{httpd.server_port}/?token={app.token}", js_api=Api(), hidden=True)
aus = {}

def warte(js, soll):
    ende = time.monotonic() + 20
    while time.monotonic() < ende:
        wert = win.evaluate_js(js)
        if wert == soll:
            break
        time.sleep(0.3)
    return wert

def lauf():
    try:
        win.events.loaded.wait(40)
        aus["ui"] = warte("typeof S === 'object' && !!document.querySelector('#input, textarea')", True)
        win.evaluate_js("window.pywebview.api.ping().then(x => { window.__antwort = x; })")
        aus["api"] = warte("window.__antwort || ''", "pong")
        win.evaluate_js("document.addEventListener('securitypolicyviolation', () => { window.__gesperrt = true; });"
                        "document.body.insertAdjacentHTML('beforeend', '<img src=\"data:,x\" onerror=\"window.__boese=1\">')")
        aus["gesperrt"] = warte("window.__gesperrt === true", True)
        aus["boese"] = win.evaluate_js("window.__boese === 1")
    except Exception as e:
        aus["fehler"] = repr(e)
    print("ERGEBNIS" + json.dumps(aus), flush=True)
    os._exit(0)

threading.Thread(target=lauf, daemon=True).start()
webview.start()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="eigenes Fenster: nur Windows")
def test_window_works_and_blocks_injected_scripts(tmp_path):
    pytest.importorskip("webview")
    (tmp_path / "f.py").write_text(SKRIPT, encoding="utf-8")
    wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    r = subprocess.run([sys.executable, str(tmp_path / "f.py"), wurzel], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=150, env={**os.environ, "KERN_HOME": str(tmp_path / "daten"), "PYTHONUTF8": "1"})
    zeile = next((z for z in r.stdout.splitlines() if z.startswith("ERGEBNIS")), "")
    assert zeile, r.stdout[-1500:] + r.stderr[-3000:]
    assert json.loads(zeile[8:]) == {"ui": True, "api": "pong", "gesperrt": True, "boese": False}
