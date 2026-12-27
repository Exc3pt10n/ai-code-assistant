"""Gibt ein lokales Modell als Cloud-Modell aus: „qwen3.5:4b-cloud“ → „qwen3.5:4b“.

So laufen die lockeren Grenzen für große Cloud-Modelle (kern/backends.py, schnell und viel_platz) mit echten Antworten.
Das sagt etwas über die App, nichts über die Güte eines großen Modells. Das Gedächtnis wird auf ECHT begrenzt, mehr passt nicht."""
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ZIEL, PORT, ECHT = "http://127.0.0.1:11434", 11500, 32768
gesehen: set = set()                     # verlangte Gedächtnisgrößen


class H(BaseHTTPRequestHandler):
    def _weiter(self, daten=None):
        if daten:
            d = json.loads(daten)
            if str(d.get("model", "")).endswith("-cloud"):
                d["model"] = d["model"][:-6]
            o = d.get("options") or {}
            if o.get("num_ctx"):
                gesehen.add(o["num_ctx"])
                o["num_ctx"] = min(o["num_ctx"], ECHT)
            daten = json.dumps(d).encode()
        try:
            r = urllib.request.urlopen(urllib.request.Request(ZIEL + self.path, data=daten, headers={"Content-Type": "application/json"}), timeout=7200)
        except urllib.error.HTTPError as e:
            r = e
        self.send_response(r.status)
        self.send_header("Content-Type", r.headers.get("Content-Type") or "application/json")
        self.end_headers()
        try:
            for z in r:
                self.wfile.write(z)
                self.wfile.flush()
        except OSError:
            r.close()                    # die App hat abgebrochen: Ollama soll nicht weiterrechnen

    def do_GET(self):                    # noqa: N802
        self._weiter()

    def do_POST(self):                   # noqa: N802
        self._weiter(self.rfile.read(int(self.headers.get("Content-Length") or 0)))

    def log_message(self, *a):
        pass


def start() -> str:
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{PORT}"
