"""0.30.46: Nutzung der Ollama-Cloud über das lokale Ollama (GET /api/balance)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kern import cloudnutzung

GRENZEN = {"included": {"session": {"remaining_percent": 75, "resets_at": "2026-10-01T07:00:00Z"},
                        "weekly": {"remaining_percent": 40, "resets_at": "2026-10-05T00:00:00Z"}},
           "purchased": {"balance_usd": 25}}
GUTHABEN = {"included": {"balance_usd": 72.5, "allowance_usd": 100,
                         "period": {"from": "2026-09-15T09:30:00Z", "until": "2026-10-15T09:30:00Z"}},
            "purchased": {"balance_usd": 0}}


@pytest.fixture
def ollama(monkeypatch):
    class H(BaseHTTPRequestHandler):
        antwort, kopf, anfragen = (200, GRENZEN), {}, []

        def do_GET(self):
            H.anfragen.append((self.path, self.headers.get("Authorization")))
            out = json.dumps(H.antwort[1]).encode()
            self.send_response(H.antwort[0])
            for k, v in H.kopf.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(cloudnutzung, "_merk", {})
    H.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield H
    srv.shutdown()


def test_session_and_week_are_shown_as_used(ollama):
    r = cloudnutzung.holen(ollama.url + "/")
    assert [(w["art"], w["verbraucht"], w["bis"]) for w in r["werte"]] == [
        ("sitzung", 25, "2026-10-01T07:00:00Z"), ("woche", 60, "2026-10-05T00:00:00Z")]
    assert r["ok"] and r["gekauft_usd"] == 25
    assert ollama.anfragen == [("/api/balance", None)]       # kein Schlüssel nötig


def test_credit_plan():
    w, = cloudnutzung.lesen(GUTHABEN)["werte"]
    assert (w["art"], w["verbraucht"], w["rest_usd"], w["gesamt_usd"]) == ("guthaben", 27.5, 72.5, 100)


def test_plan_without_credit_shows_only_purchased_credit():
    """Echter Fall vom 27.12.2026: 0 von 0 $ im Tarif, 5,56 $ gekauft – das ist nicht „100 % verbraucht“."""
    r = cloudnutzung.lesen({"included": {**GUTHABEN["included"], "balance_usd": 0, "allowance_usd": 0},
                            "purchased": {"balance_usd": 5.56}})
    assert r == {"ok": True, "werte": [], "gekauft_usd": 5.56}


def test_asks_at_most_once_a_minute(ollama, monkeypatch):
    jetzt = [1000.0]
    monkeypatch.setattr(cloudnutzung.time, "monotonic", lambda: jetzt[0])
    cloudnutzung.holen(ollama.url)
    jetzt[0] += 59
    cloudnutzung.holen(ollama.url)
    assert len(ollama.anfragen) == 1
    jetzt[0] += 2
    cloudnutzung.holen(ollama.url)
    assert len(ollama.anfragen) == 2


def test_waits_as_long_as_ollama_asks(ollama, monkeypatch):
    jetzt = [1000.0]
    monkeypatch.setattr(cloudnutzung.time, "monotonic", lambda: jetzt[0])
    ollama.antwort, ollama.kopf = (429, {"error": "too many"}), {"Retry-After": "5"}
    assert "zu oft" in cloudnutzung.holen(ollama.url)["error"]
    ollama.antwort = (200, GRENZEN)
    assert not cloudnutzung.holen(ollama.url)["ok"]
    jetzt[0] += 6
    assert cloudnutzung.holen(ollama.url)["ok"]


@pytest.mark.parametrize("code, daten, text", [
    (404, {}, "ab Ollama 0.40.1"),
    (401, {"error": "unauthorized"}, "ollama signin"),
    (503, {"error": "balance is unavailable"}, "balance is unavailable"),
    (200, {"included": {}}, "unbekannten Form"),
    (200, [], "unbekannten Form"),
    (200, {"included": {"session": {"remaining_percent": "viel"}, "weekly": {}}}, "unbekannten Form")])
def test_problems_are_explained_and_not_kept(ollama, code, daten, text):
    ollama.antwort = (code, daten)
    r = cloudnutzung.holen(ollama.url)
    assert not r["ok"] and text in r["error"]
    ollama.antwort = (200, GRENZEN)                            # z. B. nach dem Anmelden sofort richtig
    assert cloudnutzung.holen(ollama.url)["ok"]
