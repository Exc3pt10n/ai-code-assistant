"""Sprint 15, C2: Befehle mit „/“."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import befehle, projekttexte  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def test_builtin_commands_expand(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    r = befehle.expand("/review rechnung.py", tmp_path)
    assert r["name"] == "review" and r["modus"] == "antwort" and "für rechnung.py" in r["prompt"]
    assert "Ändere keine Dateien" in r["prompt"]
    assert "für die aktuellen Änderungen" in befehle.expand("/review", tmp_path)["prompt"]
    assert befehle.expand("/explain netto", tmp_path)["prompt"].startswith("Erkläre netto verständlich")
    c = befehle.expand("/commit Ticket 42 erwähnen", tmp_path)
    assert c["modus"] == "git" and "Ticket 42 erwähnen" in c["prompt"]
    assert befehle.expand("/gibtsnicht", tmp_path) is None
    assert befehle.expand("Bitte /review machen", tmp_path) is None
    assert befehle.expand("/usr/bin/python geht nicht", tmp_path) is None


def test_fruehere_deutsche_namen_laufen_weiter(tmp_path, monkeypatch):
    from kern import review
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    namen = {c["name"] for c in befehle.all_commands(tmp_path)}
    assert {"compact", "security", "explain"} <= namen and not namen & set(befehle.FRUEHER)
    assert befehle.expand("/erklaere netto", tmp_path) == befehle.expand("/explain netto", tmp_path)
    alt = befehle.expand("/sicherheit alles", tmp_path)
    assert alt["name"] == "security" and review.passt(alt)
    eigene = tmp_path / "home" / "befehle"
    eigene.mkdir(parents=True)
    (eigene / "erklaere.md").write_text("Mein Ablauf.", encoding="utf-8")       # eigene Datei mit altem Namen gilt weiter
    assert befehle.expand("/erklaere", tmp_path)["prompt"] == "Mein Ablauf."


def test_project_and_own_commands_with_arguments(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    root = tmp_path / "p"
    d = root / ".aica" / "befehle"
    d.mkdir(parents=True)
    (d / "changelog.md").write_text("beschreibung: Changelog schreiben\nmodus: aendern\n---\n"
                                    "Ergänze CHANGELOG.md um: $ARGUMENTE\n", encoding="utf-8")
    (d / "review.md").write_text("Prüfe nur die SQL-Dateien.\n", encoding="utf-8")   # überschreibt eingebautes
    assert befehle.expand("/review", root)["quelle"] == "eingebaut"                  # erst nach der Freigabe
    projekttexte.freigeben(root, ".aica/befehle/review.md", "Prüfe nur die SQL-Dateien.\n")
    own = tmp_path / "home" / "befehle"
    own.mkdir(parents=True)
    (own / "doku.md").write_text("beschreibung: Doku\nmodus: antwort\n---\nBeschreibe die API.", encoding="utf-8")
    names = {c["name"]: c for c in befehle.all_commands(root)}
    assert names["changelog"]["quelle"] == "projekt" and names["changelog"]["beschreibung"] == "Changelog schreiben"
    assert names["review"]["quelle"] == "projekt" and names["doku"]["quelle"] == "eigene"
    assert names["test"]["quelle"] == "eingebaut"
    r = befehle.expand("/changelog neue Rundung", root)
    assert r["prompt"] == "Ergänze CHANGELOG.md um: neue Rundung" and r["modus"] == "aendern"
    assert befehle.expand("/review", root)["prompt"] == "Prüfe nur die SQL-Dateien."
    r = befehle.expand("/doku zu rechnung", root)
    assert r["modus"] == "antwort" and r["prompt"].endswith("zu rechnung")
    f = befehle.create_example(root)
    assert f.name == "changelog.md" and "Ergänze" in f.read_text(encoding="utf-8")   # vorhandene Datei bleibt


def test_agent_answer_command_answers_only(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    root = tmp_path / "p"
    root.mkdir()
    (root / "rechnung.py").write_text("def netto(b):\n    return b / 1.19\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("write_file", {"path": "neu.py", "content": "x = 1\n"}),
                      ("git_commit", {"message": "nebenbei"}),
                      "netto rechnet die Steuer heraus (rechnung.py:2)."])
    events = []
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles"), events.append)
    ag.run_turn("/explain rechnung.py")
    start = next(e for e in events if e["type"] == "turn_start")
    assert start["text"] == "/explain rechnung.py" and start["command"]["name"] == "explain"
    user = be.seen[0][0][-1]["content"]
    assert "Erkläre rechnung.py verständlich" in user and "/explain" not in user.split("\n")[0]
    assert not (root / "neu.py").exists()          # Antwortmodus: keine Datei angelegt, kein Commit
    assert sum(1 for e in events if e["type"] == "step_end" and not e["ok"]) == 2
    assert not any(e["type"] == "notice" and "Noch nichts" in e.get("text", "") for e in events)


def test_list_starts_with_plugin_commands_each_part_alphabetical():
    alle = [{"name": n, "plugin": p} for n, p in (("test", ""), ("submit", "ioBroker"), ("ändern", ""), ("zeigen", None), ("commit", ""), ("check", "Web"), ("precheck", "ioBroker"))]
    assert [c["name"] for c in befehle.fuer_liste(alle)] == ["check", "precheck", "submit", "ändern", "commit", "test", "zeigen"]
