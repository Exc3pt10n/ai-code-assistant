"""Alle Abläufe mit kleinem lokalem, großem lokalem und Cloud-Modell, über echtes HTTP gegen ein nachgestelltes Ollama.

Anlass: Sebastian am 27.12.2026, „AICA soll mit lokalen Modellen genauso gut laufen wie mit großen Cloud Modellen“. Geprüft
wird nur, ob die App richtig reagiert, nicht wie gut ein Modell ist."""
import base64
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import agent as ag_mod, backends, compare, ordnerregeln, projektregeln, review  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.backends import BackendError, OllamaBackend, Voruebergehend, aussetzer, schnell  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402

CLOUD, GROSS, KLEIN = "gross:cloud", "lokal-gross:latest", "lokal-klein:latest"
CTX = {CLOUD: 1048576, GROSS: 147456, KLEIN: 12288}
ALLE = pytest.mark.parametrize("model", [CLOUD, GROSS, KLEIN])


class Ollama:
    """Antwortet der Reihe nach aus dem Drehbuch: Text, (Werkzeug, Argumente), Liste davon oder ein Fehler."""

    def __init__(self):
        self.skript, self.fragen = [], []
        self.ohne_werkzeuge = set()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, d, code=200, **kopf):
                b = json.dumps(d).encode()
                self.send_response(code)
                for k, v in kopf.items():
                    self.send_header(k.replace("_", "-"), v)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self._json({"models": []})

            def do_POST(self):
                p = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    return self._json({"capabilities": ["tools", "thinking"], "model_info": {
                        "general.architecture": "x", "x.context_length": CTX.get(p["model"], 32768)}})
                outer.fragen.append(p)
                if p.get("tools") and p["model"] in outer.ohne_werkzeuge:
                    return self._json({"error": "model does not support tools"}, 400)
                x = outer.skript.pop(0) if outer.skript else "Fertig."
                if callable(x):
                    x = x(p)
                if isinstance(x, dict) and "code" in x:
                    return self._json({"error": x["text"]}, x["code"], **x.get("kopf", {}))
                self.send_response(200)
                self.end_headers()
                if isinstance(x, dict):                     # reißt mitten in der Antwort ab
                    self.wfile.write(json.dumps({"message": {"content": x["halb"]}}).encode() + b"\n")
                    if x.get("fehler"):
                        self.wfile.write(json.dumps({"error": x["fehler"]}).encode() + b"\n")
                    return None
                m = {"content": x} if isinstance(x, str) else {"content": "", "tool_calls": [
                    {"function": {"name": n, "arguments": a}} for n, a in ([x] if isinstance(x, tuple) else x)]}
                zeichen = len(json.dumps(p["messages"])) + len(json.dumps(p.get("tools") or []))
                self.wfile.write(json.dumps({"message": m}).encode() + b"\n" + json.dumps({
                    "message": {}, "done": True, "done_reason": "stop", "prompt_eval_count": zeichen // 4, "eval_count": 20,
                    "prompt_eval_duration": 1e6, "eval_duration": 1e6}).encode() + b"\n")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setattr(backends, "WARTEN", (0.01, 0.01, 0.01))
    monkeypatch.setattr(ag_mod, "WARTEN", (0.01, 0.01, 0.01))
    o = Ollama()
    yield o
    o.srv.shutdown()
    o.srv.server_close()


def projekt(tmp_path, dateien=None):
    root = tmp_path / "p"
    root.mkdir(exist_ok=True)
    for rel, t in (dateien or {"rechnen.py": "def summe(a, b):\n    return a - b\n",
                               "test_rechnen.py": "from rechnen import summe\n\n\ndef test_summe():\n    assert summe(2, 3) == 5\n"}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(t, encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    return p


def agent(tmp_path, ollama, model, dateien=None, **kw):
    ev = []
    st = settings(tmp_path, permission_mode="alles", model=model, num_ctx=CTX[model], plan_mode="nie", **kw)
    return Agent(projekt(tmp_path, dateien), OllamaBackend(ollama.url), st, ev.append), ev


def notizen(ev):
    return [e["text"] for e in ev if e["type"] == "notice"]


def fehler(ev):
    return next(e for e in reversed(ev) if e["type"] == "turn_end").get("error")


# ---------- Die üblichen Abläufe ----------
@ALLE
def test_fix_with_tests(tmp_path, ollama, model):
    ag, ev = agent(tmp_path, ollama, model)
    ollama.skript = [("read_file", {"path": "rechnen.py"}),
                     ("edit_file", {"path": "rechnen.py", "old_text": "a - b", "new_text": "a + b"}), "Behoben: summe addiert jetzt."]
    ag.run_turn("Behebe den Fehler in summe.")
    assert not fehler(ev) and "a + b" in (ag.project.root / "rechnen.py").read_text()
    assert [e["ok"] for e in ev if e["type"] == "verified"][-1:] == [True]


@ALLE
@pytest.mark.parametrize("frage", ["Was macht summe?", "Suche bitte nach Logikfehlern."])
def test_question_and_search_change_nothing(tmp_path, ollama, model, frage):
    ag, ev = agent(tmp_path, ollama, model)
    ollama.skript = [("read_file", {"path": "rechnen.py"}), "In rechnen.py Zeile 2 wird abgezogen statt addiert."]
    ag.run_turn(frage)
    assert not fehler(ev) and ag.history[-1]["content"].startswith("In rechnen.py") and "a - b" in (ag.project.root / "rechnen.py").read_text()


@ALLE
def test_prompt_and_answer_always_fit_into_the_memory(tmp_path, ollama, model):
    """Langer Auftrag über eine große Datei: Der Server darf nie mehr bekommen, als das Modell fassen kann."""
    zeilen = "\n".join(f"wert_{i} = berechne({i})  # Zeile {i}" for i in range(6000))
    ag, ev = agent(tmp_path, ollama, model, {"gross.py": zeilen})
    ollama.skript = [("read_file", {"path": "gross.py", "start_line": i * 400 + 1, "end_line": i * 400 + 400}) for i in range(14)] + ["Ende."]
    ag.run_turn("Suche bitte nach Logikfehlern in gross.py.")
    assert not fehler(ev) and ag.history[-1]["content"] == "Ende."
    for f in ollama.fragen:
        ein = (len(json.dumps(f["messages"], ensure_ascii=False)) + len(json.dumps(f.get("tools") or []))) / 4
        assert f["options"]["num_ctx"] == CTX[model] and ein < CTX[model] * 0.97
        assert f["options"]["num_predict"] <= CTX[model]
    letzte = json.dumps(ollama.fragen[-1])
    assert all(f"wert_{i * 400 + 200} =" in letzte for i in range(14)) == (model != KLEIN)      # nur das kleine muss vergessen


@ALLE
def test_helper_and_compact(tmp_path, ollama, model):
    ag, ev = agent(tmp_path, ollama, model)
    ollama.skript = [("delegate_task", {"task": "Wo ist summe?"}), ("search", {"pattern": "summe"}), "rechnen.py:1", "Sie steht in rechnen.py."]
    ag.run_turn("Wo steht summe?")
    assert not fehler(ev) and ag.history[-1]["content"] == "Sie steht in rechnen.py."
    ollama.skript = ["- Es ging um summe in rechnen.py. Die Funktion steht in Zeile 1. Geändert wurde nichts, offen ist auch nichts mehr."]
    ag.run_turn("/compact")
    assert len(ag.history) == 1 and "Es ging um summe" in ag.history[0]["content"]


@ALLE
def test_review_command(tmp_path, ollama, model):
    dateien = {f"modul{i}.py": f"# Modul {i}\n" + "\n".join(f"def f{i}_{k}(x):\n    return x / {k}\n" for k in range(120)) for i in range(8)}
    ag, ev = agent(tmp_path, ollama, model, dateien)
    ollama.skript = [lambda p: "KEINE" if "KEINE" in json.dumps(p) else "Keine Probleme gefunden."] * 40
    ag.run_turn("/review all")
    assert not fehler(ev)
    if model == CLOUD:                              # 35.000 Zeichen passen in einen Aufruf, lokal bleiben es kleine Stücke
        assert len(ollama.fragen) == 1
    else:
        assert len(ollama.fragen) >= 3


# ---------- Was sich nach dem Modell richtet ----------
def test_only_cloud_models_count_as_fast():
    assert schnell({"model": CLOUD, "num_ctx": 65536}) and schnell({"model": CLOUD, "num_ctx": 128000})
    assert not schnell({"model": CLOUD, "num_ctx": 16384}) and not schnell({"model": GROSS, "num_ctx": 1048576}) and not schnell({})


@pytest.mark.parametrize("model, gedraengt", [(CLOUD, False), (GROSS, True)])
def test_many_reads_in_one_answer_are_one_step(tmp_path, ollama, model, gedraengt):
    dateien = {f"m{i}.py": f"x{i} = {i}\n" * 3 for i in range(64)}
    ag, ev = agent(tmp_path, ollama, model, dateien, selftest=False)
    je = 8
    ollama.skript = [[("read_file", {"path": f"m{r * je + k}.py"}) for k in range(je)] for r in range(8)] + \
        [("edit_file", {"path": "m1.py", "old_text": "x1 = 1\nx1 = 1\nx1 = 1", "new_text": "x1 = 2"}), "Geändert."]
    ag.run_turn("Ändere x1 in m1.py passend zu den anderen Dateien.")
    assert any("nur gelesen und nichts geändert" in n for n in notizen(ev)) == gedraengt


def test_project_rules_grow_with_the_memory(tmp_path):
    (tmp_path / "AGENTS.md").write_text("\n".join(f"- Regel {i}: immer sauber arbeiten" for i in range(700)), encoding="utf-8")
    laenge = [len(projektregeln.other_files(tmp_path, c)[0]["text"]) for c in (0, CTX[KLEIN], 32768, 65536, CTX[GROSS], CTX[CLOUD])]
    assert laenge[0] == laenge[1] == laenge[2] <= 6000 < laenge[3] < laenge[4] == laenge[5]
    assert not projektregeln.other_files(tmp_path, CTX[GROSS])[0]["cut"] and ordnerregeln.MAX_CHARS_BIG == 24000


def test_attached_file_is_not_cut_for_cloud_models(tmp_path, ollama):
    from kern import attachments
    a = attachments.save("log.txt", base64.b64encode(b"Zeile mit Text\n" * 20000).decode())
    for model, ganz in ((CLOUD, True), (GROSS, False)):
        ag, _ = agent(tmp_path, ollama, model)
        assert ("file shortened" not in ag._attachment_block("t", [a])[0]) == ganz


@pytest.mark.parametrize("model, denken", [(CLOUD, ag_mod.THINK_LIMIT), (GROSS, ag_mod.THINK_SHORT)])
def test_second_look_sees_the_whole_task_in_the_cloud(tmp_path, ollama, model, denken):
    ag, _ = agent(tmp_path, ollama, model)
    ag.toolbox.changes.originals["rechnen.py"], ag._stop = b"", False
    ag.backend.think_budget, gesehen = 90000, []
    echt = ag.backend.chat
    ag.backend.chat = lambda *a: gesehen.append(ag.backend.think_budget) or echt(*a)
    ollama.skript = ["R1: VIOLATED – summe zieht ab\nR2: OK"]
    funde = ag._rule_review("t", model, "Anfang " + "x" * 6000 + " MITTE " + "y" * 6000, ["summe addiert", "zwei Werte"], [])
    assert [i for i, _ in funde] == [1] and gesehen == [denken] and ag.backend.think_budget == 90000
    assert ("MITTE" in json.dumps(ollama.fragen[-1])) == (model == CLOUD)


def test_search_and_command_output_are_longer_only_in_the_cloud(tmp_path, ollama):
    dateien = {f"m{i}.py": "\n".join(f"treffer_{k} = 1" for k in range(40)) for i in range(10)}
    laenge = {}
    for model in (CLOUD, GROSS):
        ag, _ = agent(tmp_path, ollama, model, dateien)
        lauf = ag.toolbox._verdichten("\n".join(f"Zeile {i} der Ausgabe" for i in range(3000)))
        laenge[model] = len(ag.toolbox.t_search("treffer").text), len(lauf)
    assert laenge[GROSS][0] < 8000 and laenge[GROSS][1] < 6500
    assert laenge[CLOUD][0] > 2 * laenge[GROSS][0] and laenge[CLOUD][1] > 2 * laenge[GROSS][1]


@pytest.mark.parametrize("model, teile", [(CLOUD, 1), (GROSS, 4)])
def test_git_diff_comes_in_larger_parts_in_the_cloud(tmp_path, ollama, model, teile):
    ag, _ = agent(tmp_path, ollama, model, {"a.py": "x = 1\n"})
    root = ag.project.root
    for c in (["init", "-q"], ["add", "."], ["-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "a"]):
        subprocess.run(["git", *c], cwd=root, check=True)
    (root / "a.py").write_text("".join(f"wert_{i:04} = berechne({i:04})\n" for i in range(1400)), encoding="utf-8")
    text = ag.toolbox.t_git_diff().text
    assert (f"part 1 of {teile}" in text) if teile > 1 else ("wert_1399" in text and "(part 1" not in text)


# ---------- Aussetzer der Cloud ----------
UEBERLASTET = {"code": 503, "text": "server overloaded, please retry shortly"}


@pytest.mark.parametrize("stoerung", [UEBERLASTET, {"code": 502, "text": "bad gateway"}, {"halb": "In rech"},
                                      {"halb": "In rech", "fehler": "unexpected EOF"},
                                      {"code": 429, "text": "too many requests", "kopf": {"Retry_After": "0.01"}}])
def test_cloud_hiccup_does_not_end_the_task(tmp_path, ollama, stoerung):
    ag, ev = agent(tmp_path, ollama, CLOUD)
    ollama.skript = [("read_file", {"path": "rechnen.py"}), stoerung, stoerung, "In rechnen.py Zeile 2."]
    ag.run_turn("Suche bitte nach Logikfehlern.")
    assert not fehler(ev) and ag.history[-1]["content"] == "In rechnen.py Zeile 2."
    assert sum("noch einmal (" in n for n in notizen(ev)) == 2 and "In rech" not in [m.get("content") for m in ag.history]


def test_hiccup_in_quiet_calls(tmp_path, ollama):
    ag, ev = agent(tmp_path, ollama, CLOUD)
    ollama.skript = [("delegate_task", {"task": "Wo ist summe?"}), UEBERLASTET, "rechnen.py:1", "Sie steht in rechnen.py."]
    ag.run_turn("Wo steht summe?")
    assert not fehler(ev) and "rechnen.py:1" in json.dumps(ag.history)


def test_lasting_outage_and_used_up_quota_end_with_an_error(tmp_path, ollama):
    ag, ev = agent(tmp_path, ollama, CLOUD)
    ollama.skript = [UEBERLASTET] * 9
    ag.run_turn("Was macht summe?")
    assert "503" in fehler(ev) and len(ollama.fragen) == 4
    ollama.fragen, ollama.skript = [], [{"code": 429, "text": "you have reached your weekly usage limit"}] * 3
    ag.run_turn("Was macht summe?")
    assert "Nutzungsgrenze" in fehler(ev) and len(ollama.fragen) == 1


def test_local_errors_are_not_repeated(tmp_path, ollama):
    ag, ev = agent(tmp_path, ollama, GROSS)
    ollama.skript = [UEBERLASTET] * 3
    ag.run_turn("Was macht summe?")
    assert fehler(ev) and len(ollama.fragen) == 1


def test_stop_during_the_pause(tmp_path, ollama, monkeypatch):
    monkeypatch.setattr(ag_mod, "WARTEN", (60,))
    ag, ev = agent(tmp_path, ollama, CLOUD)
    ollama.skript = [UEBERLASTET]
    threading.Timer(1.0, ag.stop).start()
    t0 = time.monotonic()
    ag.run_turn("Was macht summe?")
    assert time.monotonic() - t0 < 10 and next(e for e in ev if e["type"] == "turn_end")["stopped"]


def test_which_errors_are_worth_another_try():
    assert aussetzer(CLOUD, "x", 503) and aussetzer(CLOUD, "usage limit", 429, 20) and aussetzer(CLOUD, "too many requests", 429)
    assert not aussetzer(CLOUD, "x", 429, 3600) and not aussetzer(CLOUD, "monthly quota", 429) and not aussetzer(CLOUD, "x", 401)
    assert not aussetzer(CLOUD, "error parsing tool call", 500) and not aussetzer(CLOUD, "exceeds context length", 500)
    assert not aussetzer(GROSS, "overloaded", 503) and issubclass(Voruebergehend, BackendError)


# ---------- Modellwechsel mitten im Chat ----------
@pytest.fixture
def app(tmp_path, monkeypatch, ollama):
    import kern.server as server
    monkeypatch.setattr(server.App, "warmup", lambda self: None)
    st = settings(tmp_path, permission_mode="alles", model=GROSS, num_ctx=CTX[GROSS], ollama_url=ollama.url, plan_mode="nie")
    app = server.App(st)
    ev = []
    app.agent = Agent(projekt(tmp_path), app.backend, st, ev.append)
    app.ev = ev
    return app


def wechsel(app, model):
    app.update_settings({"model": model})
    app.settings.update(num_ctx=CTX[model])


def test_model_without_tools_does_not_spoil_the_next_one(app, ollama):
    ollama.ohne_werkzeuge = {KLEIN}
    wechsel(app, KLEIN)
    ollama.skript = ["Sie addiert."]
    app.agent.run_turn("Was macht summe?")
    assert app.agent.native_tools is False
    for model in (GROSS, CLOUD):
        wechsel(app, model)
        ollama.fragen, ollama.skript = [], ["Sie addiert."]
        app.agent.run_turn("Und was gibt sie zurück?")
        assert app.agent.native_tools and ollama.fragen[-1].get("tools"), model


def test_long_cloud_chat_goes_on_with_a_local_model(app, ollama):
    wechsel(app, CLOUD)
    (app.agent.project.root / "lang.py").write_text("\n".join(f"wert_{i} = berechne({i})" for i in range(20000)), encoding="utf-8")
    app.agent.project.refresh()
    ollama.skript = [("read_file", {"path": "lang.py", "start_line": 1 + k * 10000, "end_line": (k + 1) * 10000}) for k in range(2)] + ["Alles gelesen."]
    app.agent.run_turn("Suche bitte nach Logikfehlern in lang.py.")
    assert len(json.dumps(ollama.fragen[-1]["messages"])) > 400000
    wechsel(app, KLEIN)
    ollama.fragen, ollama.skript = [], [lambda p: "Notizen: lang.py ist gelesen." if not p.get("tools") else "Weiter geht es."] * 4
    app.agent.run_turn("Was war das Ergebnis?")
    assert not fehler(app.ev) and app.agent.history[-1]["content"] == "Weiter geht es."
    assert all(len(json.dumps(f["messages"], ensure_ascii=False)) / 4 < CTX[KLEIN] for f in ollama.fragen)


@pytest.mark.parametrize("ctx", [32768, 65536, CTX[CLOUD]])
def test_thinking_and_answer_fit_next_to_the_conversation(tmp_path, ollama, ctx):
    ag, ev = agent(tmp_path, ollama, CLOUD, {"gross.py": "\n".join(f"wert_{i} = berechne({i})" for i in range(3000))})
    ag.settings.values["num_ctx"] = ctx
    werte, echt = [], ag.backend.chat

    def chat(model, msgs, tools, *a):
        werte.append((sum(len(str(m.get("content"))) for m in msgs) / 3.5, ag.backend.think_budget / 3.5, ag.backend.platz * 3000))
        return echt(model, msgs, tools, *a)
    ag.backend.chat = chat
    ollama.skript = [("read_file", {"path": "gross.py", "start_line": i * 400 + 1, "end_line": i * 400 + 400}) for i in range(7)] + ["Ende."]
    ag.run_turn("Suche bitte nach Logikfehlern in gross.py.")
    assert not fehler(ev)
    for belegt, denken, antwort in werte:
        assert denken <= max(ag_mod.THINK_LIMIT / 3.5, (ctx - belegt) / 2) and antwort <= max(9000, ctx // 4)
    assert (werte[0][1] * 3.5 >= ag_mod.THINK_CLOUD) == (ctx == CTX[CLOUD])


# ---------- Modellvergleich ----------
def test_fixed_memory_in_the_comparison_means_local_conditions(tmp_path, ollama, monkeypatch):
    be, st, gesehen = OllamaBackend(ollama.url), settings(tmp_path), []
    monkeypatch.setattr(compare, "run_task", lambda b, s, m, t, d, stop, z, ctx, **kw: gesehen.append(
        schnell({**s, "model": m, "num_ctx": ctx})) or {"ok": True, "seconds": 0, "out_tokens": 0})
    for wahl in (None, 32768, compare.VOLL):
        compare._run_model(be, st, CLOUD, CLOUD, tmp_path / "v", lambda e: None, lambda: False, 5, tasks=[compare.TASKS[0]], cloud_ctx=wahl)
    assert gesehen == [False, False, True] and "wie_lokal" in compare.SETTING_KEYS
def test_comparison_can_use_the_same_memory_as_the_app(tmp_path, ollama):
    be, st = OllamaBackend(ollama.url), settings(tmp_path)
    for wahl, ctx in ((None, 65536), (32768, 32768), (compare.VOLL, CTX[CLOUD])):
        r = compare._run_model(be, st, CLOUD, CLOUD, tmp_path / "v", lambda e: None, lambda: True, 5, tasks=[], cloud_ctx=wahl)
        assert r["num_ctx"] == ctx


def test_review_limits_stay_for_local_models():
    assert (review.PORTION, review.MAX_JE_PORTION) == (12000, 8)
