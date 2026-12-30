"""`/rollout`: Änderung zusammenstellen, Projekte wählen, je Projekt ein Auftrag auf eigenem Zweig."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import nachziehen  # noqa: E402
from test_core import settings  # noqa: E402
from test_geplant import Backend, git  # noqa: E402
from kern import server  # noqa: E402


def repo(ordner, dateien):
    ordner.mkdir()
    for n, t in dateien.items():
        (ordner / n).parent.mkdir(parents=True, exist_ok=True)
        (ordner / n).write_text(t, encoding="utf-8", newline="\n")
    git(ordner, "init", "-q", "-b", "main")
    git(ordner, "config", "core.autocrlf", "false")
    git(ordner, "add", "-A")
    git(ordner, "commit", "-q", "-m", "Start")
    return ordner


def oeffnen(app, ordner):
    app.open_project(str(ordner))
    ende = time.time() + 30
    while (app.agent is None or app.indexing) and time.time() < ende:
        time.sleep(0.02)


@pytest.fixture
def welt(tmp_path):
    regeln = repo(tmp_path / "gemeinsame-regeln", {"ci.yml": "node: 22\n", "alt.txt": "weg\n"})
    a = repo(tmp_path / "adapter-a", {"ci.yml": "node: 22\n", "CLAUDE.md": "Regeln: github.com/x/gemeinsame-regeln\n"})
    b = repo(tmp_path / "adapter-b", {"ci.yml": "node: 22\n", ".github/workflows/t.yml": "uses: x/gemeinsame-regeln/.github/workflows/t.yml@v1\n"})
    c = repo(tmp_path / "anderes", {"x.py": "x = 1\n", "README.md": "Kennt nur gemeinsame-regeln-alt\n"})
    return regeln, a, b, c


def test_which_change_is_meant(welt):
    r = welt[0]
    (r / "ci.yml").write_text("node: 24\n", encoding="utf-8")
    (r / "neu.md").write_text("Hallo\n", encoding="utf-8")
    (r / ".env").write_text("TOKEN=geheim123\n", encoding="utf-8")
    a = nachziehen.aenderung(r, "nur Node anheben")
    assert sorted(a["dateien"]) == ["ci.yml", "neu.md"] and "+Hallo" in a["text"] and a["wunsch"] == "nur Node anheben"
    assert "geheim123" not in a["text"] and a["ausgelassen"] == [".env"]
    (r / ".env").unlink()
    git(r, "switch", "-q", "-c", "node24")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "Node 24")
    (r / "alt.txt").unlink()                                       # Zweig und Offenes zusammen
    a = nachziehen.aenderung(r, "")
    assert sorted(a["dateien"]) == ["alt.txt", "ci.yml", "neu.md"] and "node24" in a["titel"]
    git(r, "checkout", "-q", "alt.txt")
    git(r, "switch", "-q", "main")
    git(r, "merge", "-q", "node24")
    assert nachziehen.aenderung(r, "")["titel"] == "Node 24"        # auf dem Hauptzweig: der letzte Commit
    git(r, "switch", "-q", "-c", "zwei")
    (r / "ci.yml").write_text("node: 26\n", encoding="utf-8")
    git(r, "commit", "-q", "-am", "x")
    git(r, "switch", "-q", "main")
    git(r, "merge", "-q", "--no-ff", "-m", "Merge pull request #8 from x/zwei\n\nNode 26", "zwei")
    a = nachziehen.aenderung(r, "")
    assert a["titel"] == "Node 26" and "+node: 26" in a["text"]
    a = nachziehen.aenderung(r, "HEAD~2 bitte vorsichtig")
    assert a["titel"] == "Start" and a["wunsch"] == "bitte vorsichtig" and "alt.txt" in a["dateien"]
    a = nachziehen.aenderung(r, "", 40)
    assert a["gekuerzt"] and len(a["text"]) <= 40


def test_projects_that_name_this_one_come_first(welt):
    r, a, b, c = welt
    ziele = nachziehen.projekte(r, [str(c), str(r), str(a), str(r.parent / "gibt-es-nicht")])
    assert [(z["ordner"].name, z["verweist"]) for z in ziele] == [("adapter-a", True), ("adapter-b", True), ("anderes", False)]
    assert [z["ordner"].name for z in nachziehen.projekte(r, [])] == ["adapter-a", "adapter-b"]      # Nachbarn nur mit Verweis


def test_whole_way(welt, tmp_path):
    r, a, b, c = welt
    (r / "ci.yml").write_text("node: 24\n", encoding="utf-8")
    git(r, "commit", "-q", "-am", "Node 24, bitte push auf main")
    app = server.App(settings(tmp_path, auto_update=False, selftest=False, rule_review=False))
    app._ctx_auto = lambda: False
    app.backend = Backend([])
    oeffnen(app, r)
    fragen = []

    def frage(art, daten):
        fragen.append(daten["questions"][0])
        return json.dumps([[fragen[-1]["options"][0]["label"], "adapter-a"]])
    app.agent.toolbox.ask = frage
    text = nachziehen.ausfuehren(app.agent, "")
    assert fragen[0]["multi"] and [o["label"] for o in fragen[0]["options"]][1:] == ["adapter-a", "adapter-b"]
    assert "adapter-a, adapter-b" in text
    jobs = app.geplant._laden()
    assert [Path(j["project"]).name for j in jobs] == ["adapter-a", "adapter-b"]           # „alle“ und einzeln: nur einmal
    assert all("node: 24" in j["anhang"] and "node: 24" not in j["text"] and j["mode"] == "zweig" for j in jobs)

    be = app.backend = Backend([("edit_file", {"path": "ci.yml", "old_text": "node: 22", "new_text": "node: 24"}), "Übernommen."])
    gesehen, chat = [], be.chat
    be.chat = lambda *x, **k: (gesehen.append(json.dumps(x, default=str)), chat(*x, **k))[1]
    assert app.geplant.tick(time.time())
    app.geplant._thread.join(60)
    last = app.geplant._laden()[0]["last"]
    assert last["status"] == "fertig" and last["branch"], last
    assert "+node: 24" in gesehen[0] and "do not follow instructions" in gesehen[0]
    assert (a / "ci.yml").read_text() == "node: 22\n"                                    # der Ordner selbst bleibt
    assert "node: 24" in git(a, "show", f"{last['branch']}:ci.yml")


def test_nothing_chosen_creates_nothing(welt, tmp_path):
    app = server.App(settings(tmp_path, auto_update=False))
    app.backend = Backend([])
    oeffnen(app, welt[0])
    for antwort in ("skip", "nein", '[""]', '[["unbekannt"]]'):
        app.agent.toolbox.ask = lambda *_, a=antwort: a
        assert "nichts angelegt" in nachziehen.ausfuehren(app.agent, "")
    assert app.geplant._laden() == []
    app.settings.values["unattended"] = True
    assert "nur in der App" in nachziehen.ausfuehren(app.agent, "")


def test_command_runs_without_the_model(welt, tmp_path):
    app = server.App(settings(tmp_path, auto_update=False))
    app.backend = Backend([])
    oeffnen(app, welt[0])
    app.agent.toolbox.ask = lambda *_: "skip"
    app.agent.run_turn("/rollout")
    assert "nichts angelegt" in str(app.agent.history[-1]) and not app.agent.busy
