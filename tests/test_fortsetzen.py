"""Befunde aus dem Keba-Verlauf (19.12.2026): „weiter“, nur lesen, Rückfrage als JSON-Text, Linux-Befehle."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import READ_STREAK, READ_STREAK_MAX, Agent, read_limit  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import normalize_questions, unix_on_windows  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def _agent(tmp_path, script, **kw):
    root = tmp_path / "p"
    root.mkdir(parents=True)
    (root / "ref.js").write_text("// Referenz\n" + "".join(f"function f{i}() {{ return {i}; }}\n" for i in range(40)),
                                 encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend(script)
    events = []
    return Agent(p, be, settings(tmp_path, permission_mode="alles", **kw), events.append), be, events


def test_continue_keeps_the_original_task(tmp_path):
    ag, be, events = _agent(tmp_path, ["Ich habe angefangen und lese noch.", "Weiter gearbeitet."])
    ag.run_turn("Erstelle einen ioBroker-Adapter für die Wallbox nach dem Vorbild von ref.js.")
    ag.run_turn("weiter")
    last_user = [m for m in be.seen[-1][0] if m["role"] == "user"][-1]["content"]
    assert last_user.startswith("Erstelle einen ioBroker-Adapter") and "„weiter“" in last_user
    shown = [e["text"] for e in events if e["type"] == "turn_start"]
    assert shown[-1] == "weiter"                                   # im Chat steht, was der Nutzer schrieb


def test_long_read_only_stretch_gets_one_nudge(tmp_path):
    n = 2 * READ_STREAK
    script = [("search", {"pattern": f"f{i}("}) for i in range(n + 3)] + ["Fertig."]
    ag, be, events = _agent(tmp_path, script, max_steps=n + 10)
    ag.run_turn("Schreibe adapter.js nach dem Vorbild von ref.js.")
    plan = [e["text"] for e in events if e["type"] == "notice" and "Plan festzuhalten" in e["text"]]
    assert len(plan) == 1 and plan[0].startswith(f"{READ_STREAK} ")    # erst freundlich, dann erst drängen
    notes = [e["text"] for e in events if e["type"] == "notice" and "nur gelesen" in e["text"]]
    assert len(notes) == 1
    msgs = be.seen[-1][0]
    assert any("steps without changing any file" in (m.get("content") or "") and "delegate_task" in m["content"]
               for m in msgs)


def test_read_limit_grows_with_project_and_task():
    assert read_limit(50, "Behebe den Fehler") == READ_STREAK
    assert read_limit(5000, "Behebe den Fehler") == READ_STREAK + 20
    assert read_limit(5000, "Bitte führe ein Refactoring des Projekts durch.") == READ_STREAK + 35
    assert read_limit(10**6, "Refactoring") == READ_STREAK_MAX


def test_big_project_reading_is_not_interrupted_and_costs_no_steps(tmp_path):
    n = 34
    script = [("search", {"pattern": f"f{i}("}) for i in range(n)] + [
        ("write_file", {"path": "neu.js", "content": "module.exports = 1;\n"}), "Fertig."]
    ag, be, events = _agent(tmp_path, script, max_steps=30)
    (ag.project.root / "gross.js").write_text("// Zeile\n" * 5000, encoding="utf-8")
    ag.project.refresh()
    ag.run_turn("Bitte führe ein Refactoring des Projekts durch.")
    texts = [e["text"] for e in events if e["type"] == "notice"]
    assert not any("Leseschritte" in t or "nur gelesen" in t for t in texts)
    assert (ag.project.root / "neu.js").exists()             # trotz 34 Leseschritten bei Limit 30


def test_running_tests_first_does_not_count_as_reading(tmp_path):
    script = [("run_command", {"command": f"echo {i}"}) for i in range(READ_STREAK + 2)] + ["Fertig."]
    ag, be, events = _agent(tmp_path, script)
    ag.run_turn("Schreibe adapter.js nach dem Vorbild von ref.js.")
    assert not any("Leseschritte" in e.get("text", "") for e in events if e["type"] == "notice")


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
    assert "'&'" in unix_on_windows("npm run lint; npm run check", 'npm error Missing script: "lint;"')
    for ok in ("npm run lint & npm run check", 'node -e "a(); b()"', "powershell -c Get-Date; Get-Item x"):
        assert unix_on_windows(ok, "") == ""


def test_reading_again_is_allowed_after_the_content_was_trimmed(tmp_path):
    """Gesehen 22.12.2026: „You already read exactly this file … Use what you read“ – der Inhalt war längst gekürzt."""
    def lauf(name, gekuerzt):
        script = [("read_file", {"path": "ref.js"})] * 4 + ["Fertig."]
        ag, be, events = _agent(tmp_path / name, script)
        if gekuerzt:
            echt = ag._fit_history

            def fit(scale=1.0):
                h = echt(scale)
                for i, m in enumerate(h[:-1]):
                    if m["role"] == "tool":
                        h[i] = {**m, "content": "[… shortened to save context]"}
                if h and h[-1]["role"] == "tool":
                    h[-1] = {**h[-1], "content": "[… shortened to save context]"}
                return h
            ag._fit_history = fit
        ag.run_turn("Schreibe adapter.js nach dem Vorbild von ref.js.")
        return [e["summary"] for e in events if e["type"] == "step_end"]
    assert "Wiederholung übersprungen" in lauf("a", False)
    assert "Wiederholung übersprungen" not in lauf("b", True)


def test_open_plan_gets_more_steps_while_it_moves_on(tmp_path):
    todos = {"items": [{"text": "Teil 1", "status": "in_progress"}, {"text": "Teil 2", "status": "pending"}]}
    script = [("update_todos", todos)] + [("write_file", {"path": f"n{i}.js", "content": f"module.exports = {i};\n"})
                                          for i in range(9)] + ["Fertig."]
    ag, be, events = _agent(tmp_path / "a", list(script), max_steps=5)
    ag.run_turn("Zerlege ref.js in Module.")
    texts = [e["text"] for e in events if e["type"] == "notice"]
    assert any("Plan ist noch nicht fertig" in t for t in texts) and (ag.project.root / "n8.js").exists()
    ag, be, events = _agent(tmp_path / "b", script[1:], max_steps=5)      # ohne Plan bleibt das Limit
    ag.run_turn("Zerlege ref.js in Module.")
    assert not (ag.project.root / "n8.js").exists()


def test_nearly_finished_task_gets_steps_for_the_final_check(tmp_path):
    """Gesehen 22.12.2026: Plan 3 von 3, letzte Korrektur geschrieben – Schrittlimit, keine Prüfung, keine Antwort."""
    fertig = {"items": [{"text": "Teil 1", "status": "done"}, {"text": "Teil 2", "status": "done"}]}
    script = [("write_file", {"path": f"n{i}.js", "content": f"module.exports = {i};\n"}) for i in range(4)] + [
        ("update_todos", fertig), ("write_file", {"path": "n9.js", "content": "module.exports = 9;\n"}), "Alles fertig."]
    ag, be, events = _agent(tmp_path / "a", list(script), max_steps=5)
    ag.run_turn("Zerlege ref.js in Module.")
    texts = [e["text"] for e in events if e["type"] == "notice"]
    assert sum("fast fertig" in t for t in texts) == 1 and (ag.project.root / "n9.js").exists()
    assert not any(t.startswith("Schrittlimit erreicht.") for t in texts)
    # ohne Ende gibt es die Zugabe nur einmal
    lang = script[:5] + [("write_file", {"path": f"m{i}.js", "content": f"module.exports = {i};\n"}) for i in range(12)]
    ag, be, events = _agent(tmp_path / "b", lang + ["Ende."], max_steps=5)
    ag.run_turn("Zerlege ref.js in Module.")
    assert (ag.project.root / "m4.js").exists() and not (ag.project.root / "m6.js").exists()


def test_changed_files_are_reported_while_the_task_runs(tmp_path):
    script = [("write_file", {"path": "a.js", "content": "module.exports = 1;\n"}), ("read_file", {"path": "a.js"}),
              ("write_file", {"path": "b.js", "content": "module.exports = 2;\n"}), "Fertig."]
    ag, be, events = _agent(tmp_path, script)
    ag.run_turn("Schreibe a.js und b.js.")
    kinds = [e["type"] for e in events if e["type"] in ("changes_live", "changes")]
    live = [[f["path"] for f in e["files"]] for e in events if e["type"] == "changes_live"]
    assert live == [["a.js"], ["a.js", "b.js"]] and kinds[-1] == "changes"
    assert all("diff" not in f for e in events if e["type"] == "changes_live" for f in e["files"])


def test_score_reads_mocha_and_ignores_linter_zero():
    assert Agent._test_score("  54 passing (25ms)\n\n  61 passing (322ms)\n") == (115, 0)
    assert Agent._test_score("  52 passing (25ms)\n  2 failing\n") == (52, 2)
    assert Agent._test_score("18 problems (0 errors, 18 warnings)") is None      # gesehen: „alle 0 Prüfungen bestanden“


def test_result_says_why_nothing_was_checked(tmp_path):
    script = [("write_file", {"path": f"n{i}.js", "content": f"module.exports = {i};\n"}) for i in range(8)] + ["Fertig."]
    ag, be, events = _agent(tmp_path, script, max_steps=3)
    (ag.project.root / "package.json").write_text('{"scripts": {"test": "mocha"}}', encoding="utf-8")
    (ag.project.root / "a.test.js").write_text("// Test\n", encoding="utf-8")
    ag.project.refresh()
    ag.run_turn("Zerlege ref.js in Module.")
    res = [e for e in events if e["type"] == "turn_end"][-1]["result"]
    assert res["limit"] is True and res["has_tests"] is True and not res.get("check")


@pytest.mark.parametrize("befehl, hinweis", [
    (r'findstr /N "diagramm\|bericht:" berichte\*.yaml', True), (r'type a.js | findstr /I "r0\|color"', True),
    (r'findstr /C:"a b" x.txt & findstr "c\|d" y.txt', True), ('findstr "a b" x.txt', False), ('dir | findstr "x" & echo "a"', False)])
def test_findstr_has_no_or(befehl, hinweis):
    """Gesehen 01.01.2027: drei leere Suchen, das Modell schloss daraus, den Text gebe es nicht."""
    from kern.tools import unix_on_windows
    assert ("findstr does not know" in unix_on_windows(befehl, "")) is hinweis
