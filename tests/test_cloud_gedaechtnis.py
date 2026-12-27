"""Bericht vom 27.12.2026 (deepseek-v4.1-flash in der Ollama-Cloud): fest 65.536 Token, die Hälfte doppelt gelesen, und nach
50 Schritten endete „Suche bitte nach Logikfehler“ ohne Antwort."""
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import agent as ag_mod, backends, kommandozeile, kontext  # noqa: E402
from kern.backends import OllamaBackend, ctx_limit, viel_platz  # noqa: E402
from kern.config import Settings  # noqa: E402
from test_core import FakeBackend  # noqa: E402
from test_schritte import agent, notices, read  # noqa: E402

CLOUD = "deepseek-v4.1-flash:1214-cloud"
# So antwortet Ollama bei Cloud-Modellen (server/routes.go): nur Länge und Einbettung, keine Angaben zu den Schichten
SHOW = {CLOUD: {"general.architecture": "deepseek4", "deepseek4.context_length": 1048576, "deepseek4.embedding_length": 4096},
        "klein:cloud": {"general.architecture": "x", "x.context_length": 32768},
        "lokal:latest": {"general.architecture": "y", "y.context_length": 262144}}


@pytest.fixture
def ollama(monkeypatch):
    be, fragen = OllamaBackend("http://x"), []

    def post(url, payload, timeout=0):
        fragen.append(payload["model"])
        return io.BytesIO(json.dumps({"capabilities": ["tools"], "model_info": SHOW.get(payload["model"], {})}).encode())
    monkeypatch.setattr(backends, "_post_stream", post)
    be.fragen = fragen
    return be


def test_limit_from_the_few_facts_about_cloud_models():
    assert ctx_limit(SHOW[CLOUD]) == 1048576 and ctx_limit({"z.context_length": 8192}) == 8192
    assert ctx_limit({}) is None and ctx_limit(None) is None and ctx_limit({"x.context_length": 0}) is None


def test_cloud_model_gets_its_full_length(ollama):
    assert kontext.known_limit(ollama, CLOUD) is None and kontext.cloud_ctx(ollama, CLOUD, fragen=False) == 65536
    assert ollama.fragen == []
    assert kontext.cloud_ctx(ollama, CLOUD) == 1048576 == kontext.known_limit(ollama, CLOUD)
    assert kontext.cloud_ctx(ollama, CLOUD, 98304) == 98304                 # eigene Wahl
    assert kontext.cloud_ctx(ollama, "klein:cloud", 98304) == 32768         # nie mehr, als das Modell kann
    assert kontext.cloud_ctx(ollama, "unbekannt:cloud") == 65536
    ollama.capabilities("lokal:latest")
    assert kontext.known_limit(ollama, "lokal") == 262144                   # auch ohne automatisches Gedächtnis


@pytest.fixture
def app(tmp_path, monkeypatch, ollama):
    import kern.server as server
    monkeypatch.setattr(server.App, "warmup", lambda self: None)
    st = Settings(tmp_path / "s.json")
    st.update(model="lokal:latest", num_ctx=147456)
    app = server.App(st)
    app.backend = ollama
    return app


def test_switching_between_local_and_cloud(app):
    s = app.settings
    app.update_settings({"model": CLOUD})
    app._cloud_gedaechtnis()                                                # macht sonst warmup() im Hintergrund
    assert s["num_ctx"] == 1048576 and s["ctx_auto"] is True
    app.update_settings({"ctx_cloud": 131072})
    assert s["num_ctx"] == 131072 and s["ctx_auto"] is True                 # die Automatik für lokale Modelle bleibt an
    app.update_settings({"model": "klein:cloud"})
    app._cloud_gedaechtnis()
    assert s["num_ctx"] == 32768                                            # von Cloud zu Cloud (früher 24.576)
    app.update_settings({"model": CLOUD, "ctx_cloud": 0})
    assert s["num_ctx"] == 1048576
    app.update_settings({"model": "lokal:latest"})
    assert s["num_ctx"] == 147456 and s["num_ctx_local"] == 0
    app.update_settings({"ctx_cloud": 98304})
    assert s["num_ctx"] == 147456                                           # wirkt nicht auf lokale Modelle


def test_task_start_corrects_an_old_value(app):
    app.settings.update(model=CLOUD, num_ctx=65536)                         # so stand es nach dem Update
    assert app.gedaechtnis(CLOUD, 65536) == 1048576


def test_command_line_uses_the_full_length_too(ollama):
    from kern import lauf
    st = lauf.LaufSettings({"model": CLOUD, "num_ctx": 24576, "ctx_auto": False})
    kommandozeile._gedaechtnis(ollama, st)
    assert st["num_ctx"] == 1048576


def test_local_models_keep_their_limits():
    assert viel_platz({"model": CLOUD, "num_ctx": 1048576}) and not viel_platz({"model": CLOUD, "num_ctx": 65536})
    assert not viel_platz({"model": "muse-glimmer-1.5:latest", "num_ctx": 262144}) and not viel_platz({})


class Merkt(FakeBackend):
    """Hält fest, wie viel Platz jeder Aufruf bekam."""
    platz = think_budget = 1

    def chat(self, *a):
        self.werte = (self.platz, self.think_budget)
        return super().chat(*a)


@pytest.mark.parametrize("model, erwartet", [(CLOUD, (ag_mod.PLATZ_CLOUD, ag_mod.THINK_CLOUD)),
                                             ("lokal:latest", (ag_mod.PLATZ, ag_mod.THINK_AUFGABE))])
def test_big_cloud_models_get_more_room(tmp_path, model, erwartet):
    ag, _, _ = agent(tmp_path, [], model=model, num_ctx=262144)
    be = ag.backend = Merkt(["Fertig."])
    ag.run_turn("Was macht gross.js? " + "Beschreibe es bitte genau. " * 4)
    assert be.werte == erwartet


def test_big_file_is_read_without_brakes(tmp_path):
    ag, _, _ = agent(tmp_path, [], model=CLOUD, num_ctx=1048576)
    f = ag.project.root / "main.js"
    f.write_text("\n".join(f"const wert{i} = berechne({i}, 'text');" for i in range(3200)), encoding="utf-8")
    ag.project.refresh()
    assert "3199" in ag.toolbox.t_read_file("main.js", 1, 3200).text
    for _ in range(3):
        assert "already read" not in ag.toolbox.t_read_file("main.js", 1, 400).text
    assert ag.toolbox.gross_gelesen() is None


@pytest.mark.parametrize("text", ["Suche bitte nach Logikfehler in dem Adapter.", "Was macht gross.js? Gib mir eine Übersicht."])
def test_search_that_stalls_still_ends_with_an_answer(tmp_path, text):
    script = [read(1, 60)] + [read(1 + i, 60 - i) for i in range(1, 6)] * 6
    ag, _, ev = agent(tmp_path, [], max_steps=12)

    class Antwortet(FakeBackend):
        def chat(self, model, messages, tools, *a):
            if tools is None:
                self.script = ["Zwei Funde: Zeile 3 und Zeile 40."]
            return super().chat(model, messages, tools, *a)
    ag.backend = Antwortet(script)
    ag.run_turn(text)
    assert ag.history[-1]["content"] == "Zwei Funde: Zeile 3 und Zeile 40.", notices(ev)
    assert not any("angehalten" in n for n in notices(ev))
