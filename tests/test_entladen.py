"""0.22.1: Beim Schließen entlädt die App die Modelle, die sie selbst benutzt hat."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from kern import backends


@pytest.fixture
def ollama(monkeypatch):
    calls = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, body))
            time.sleep(H.delay if body.get("keep_alive") == 0 else 0)
            out = b'{"done": true, "message": {"content": "ok"}}\n'
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            except OSError:
                pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    H.delay = 0
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(backends, "USED", set())
    srv.calls, srv.H, srv.url = calls, H, f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    srv.shutdown()


def _unloaded(srv):
    return [b["model"] for p, b in srv.calls if p == "/api/generate" and b.get("keep_alive") == 0]


def test_only_models_used_by_the_app_are_unloaded(ollama):
    b = backends.OllamaBackend(ollama.url)
    b.warmup("lokal:7b", 4096)
    b.chat("zweites:3b", [{"role": "user", "content": "hi"}], None, 4096, lambda t: None, lambda: False)
    b.warmup("gross:120b-cloud", 4096)                 # Cloud-Modell belegt hier keinen Speicher
    assert sorted(backends.unload_used()) == ["lokal:7b", "zweites:3b"]
    assert sorted(_unloaded(ollama)) == ["lokal:7b", "zweites:3b"]
    assert backends.unload_used() == []                # schon entladen: nicht noch einmal


def test_hanging_or_missing_server_does_not_block_closing(ollama):
    ollama.H.delay = 5
    backends.OllamaBackend(ollama.url).warmup("m", 4096)
    backends.USED.add(("http://127.0.0.1:9", "weg"))
    t = time.monotonic()
    assert backends.unload_used(timeout=0.5) == []
    assert time.monotonic() - t < 4.5                  # der Server antwortet erst nach 5 s


@pytest.mark.parametrize("an", [True, False])
def test_quit_unloads_and_respects_the_setting(ollama, tmp_path, an):
    """Echter Prozess: _quit() beendet ihn und entlädt vorher – auch wenn zwei Stellen gleichzeitig beenden."""
    code = ("import threading\n"
            "from kern import backends, __main__ as m\n"
            "class A:\n    agent = None\n    settings = {'unload_on_exit': %r}\n"
            "backends.USED.add((%r, 'm'))\n"
            "threading.Thread(target=m._quit, args=(A(),)).start()\nm._quit(A())\n" % (an, ollama.url))
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1], timeout=25,
                       env={**os.environ, "KERN_HOME": str(tmp_path / "h")}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert _unloaded(ollama) == (["m"] if an else [])
