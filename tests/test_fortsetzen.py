"""Befunde aus dem Keba-Verlauf (19.12.2026): „weiter“, nur lesen, Rückfrage als JSON-Text, Linux-Befehle."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import READ_STREAK, Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import normalize_questions, unix_on_windows  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def _agent(tmp_path, script):
    root = tmp_path / "p"
    root.mkdir(parents=True)
    (root / "ref.js").write_text("// Referenz\n" + "".join(f"function f{i}() {{ return {i}; }}\n" for i in range(40)),
                                 encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend(script)
    events = []
    return Agent(p, be, settings(tmp_path, permission_mode="alles"), events.append), be, events


def test_continue_keeps_the_original_task(tmp_path):
    ag, be, events = _agent(tmp_path, ["Ich habe angefangen und lese noch.", "Weiter gearbeitet."])
    ag.run_turn("Erstelle einen ioBroker-Adapter für die Wallbox nach dem Vorbild von ref.js.")
    ag.run_turn("weiter")
    last_user = [m for m in be.seen[-1][0] if m["role"] == "user"][-1]["content"]
    assert last_user.startswith("Erstelle einen ioBroker-Adapter") and "„weiter“" in last_user
    shown = [e["text"] for e in events if e["type"] == "turn_start"]
    assert shown[-1] == "weiter"                                   # im Chat steht, was der Nutzer schrieb


def test_long_read_only_stretch_gets_one_nudge(tmp_path):
    script = [("search", {"pattern": f"f{i}("}) for i in range(READ_STREAK + 3)] + ["Fertig."]
    ag, be, events = _agent(tmp_path, script)
    ag.run_turn("Schreibe adapter.js nach dem Vorbild von ref.js.")
    notes = [e["text"] for e in events if e["type"] == "notice" and "nur gelesen" in e["text"]]
    assert len(notes) == 1
    msgs = be.seen[-1][0]
    assert any("steps without changing any file" in (m.get("content") or "") and "delegate_task" in m["content"]
               for m in msgs)


def test_options_as_json_text_with_a_second_question():
    opts = ('[{"label": "Schlanker Neuaufbau", "description": "ca. 800-1200 Zeilen"}, {"label": "Fork"}]}, '
            '{"question": "Welcher Name?", "options": [{"label": "keba-p30"}, {"label": "kecontact-de"}]}]')
    qs = normalize_questions("Wie aufbauen?", opts)
    assert [(q["question"], [o["label"] for o in q["options"]]) for q in qs] == [
        ("Wie aufbauen?", ["Schlanker Neuaufbau", "Fork"]), ("Welcher Name?", ["keba-p30", "kecontact-de"])]
    assert [o["label"] for o in normalize_questions("F?", '[{"label": "A"}, {"label": "B"}]')[0]["options"]] == ["A", "B"]
    assert [o["label"] for o in normalize_questions("F?", "Ja | Nein")[0]["options"]] == ["Ja", "Nein"]


def test_linux_command_on_windows_gets_a_hint():
    out = 'Der Befehl "tail" ist entweder falsch geschrieben oder\nkonnte nicht gefunden werden.'
    hint = unix_on_windows("npm test 2>&1 | tail -5", out)
    assert "Windows" in hint and "tail" in hint
    assert "Windows" in unix_on_windows("dir 2>/dev/null", "")
    assert unix_on_windows("dir /b", "Datei nicht gefunden") == ""
