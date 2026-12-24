from tests.test_core import FakeBackend, _mkproj, run_agent, settings
from kern.agent import Agent, SUMMARY_MARK

SUMMARY = ("- Tasks: Rabatt in rechnung.py ab 50 Euro\n- Findings: Grenze war > statt >=\n"
           "- Files changed: rechnung.py\n- Open points: keine")


def _big_history(ag, n=6):
    for i in range(n):
        ag.history.append({"role": "user", "content": f"Frage {i}: " + "x" * 4000, "_turn": f"alt{i}"})
        ag.history.append({"role": "assistant", "content": f"Antwort {i}: " + "y" * 4000})


def test_old_turns_are_summarized_not_dropped(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend([SUMMARY, "Fertig."])
    events = []
    ag = Agent(p, be, settings(tmp_path, compact=True, num_ctx=8192, permission_mode="alles"), events.append)
    _big_history(ag)
    ag.run_turn("Was hatten wir an rechnung.py geändert?")
    summ_call = be.seen[0]
    assert summ_call[1] is None and "Conversation to summarize" in summ_call[0][-1]["content"]
    assert "Frage 0" in summ_call[0][-1]["content"]
    sent = be.seen[1][0]
    assert any(m["content"].startswith(SUMMARY_MARK) and "rechnung.py" in m["content"] for m in sent)
    assert sent[-1]["content"].startswith("Was hatten wir")              # Auftrag ist noch da
    assert ag.history[0].get("_summary") and len([m for m in ag.history if m.get("_summary")]) == 1
    notes = [e["text"] for e in events if e["type"] == "notice"]
    assert any("12 ältere Nachrichten zu einer Zusammenfassung verdichtet" in n for n in notes), notes
    # das ungekürzte Protokoll behält die alten Nachrichten
    assert any(m.get("content", "").startswith("Frage 0") for m in ag.full_log())


def test_failed_summary_falls_back_to_dropping(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend(["", "Fertig."])          # leere Zusammenfassung
    events = []
    ag = Agent(p, be, settings(tmp_path, compact=True, num_ctx=8192, permission_mode="alles"), events.append)
    _big_history(ag)
    ag.run_turn("Neue Frage")
    assert not any(m.get("_summary") for m in ag.history)
    assert ag.history[-1]["content"] == "Fertig." and len(be.seen) == 2   # kein zweiter Versuch
    assert any("hat nicht geklappt" in e["text"] for e in events if e["type"] == "notice")


def test_manual_kompakt_command(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    be = FakeBackend([SUMMARY])
    events = []
    ag = Agent(p, be, settings(tmp_path, compact=True, permission_mode="alles"), events.append)
    ag.history += [{"role": "user", "content": "Ändere den Rabatt", "_turn": "a"},
                   {"role": "assistant", "content": "Erledigt in rechnung.py"}]
    ag.run_turn("/compact")
    assert len(ag.history) == 1 and ag.history[0]["content"].startswith(SUMMARY_MARK)
    assert [e["type"] for e in events][0] == "turn_start" and events[-1]["type"] == "turn_end"
    assert not ag.busy
    # noch einmal: nichts mehr zu tun, kein Modellaufruf
    ag.run_turn("/kompakt")          # früherer Name
    assert len(be.seen) == 1
    assert any("nichts zusammenzufassen" in e.get("text", "") for e in events)


def test_kompakt_in_command_list_but_not_expanded():
    from kern import befehle
    assert any(c["name"] == "compact" for c in befehle.all_commands(None))
    assert befehle.expand("/compact bitte", None) is None


def test_aendere_nichts_is_report_request():
    from kern.agent import is_report_request
    assert is_report_request("Lies daten/log_1.txt und nenne die häufigsten Fehler. Ändere nichts.")
    assert is_report_request("Schau dir a.py an, mach keine Änderungen")


def test_summary_survives_when_context_is_tight(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    ag = Agent(p, FakeBackend([]), settings(tmp_path, compact=True, num_ctx=4096), lambda e: None)
    ag.history = [{"role": "user", "content": SUMMARY_MARK + "\n- Kunde Meier: 7 %\n" + "z" * 3000,
                   "_summary": True, "_cut": True},
                  {"role": "user", "content": "alt " + "a" * 6000, "_turn": "alt"},
                  {"role": "assistant", "content": "b" * 6000},
                  {"role": "user", "content": "Neue Frage", "_turn": ag.turn_id}]
    ag._compact_failed = True                       # kein zweiter Modellaufruf in diesem Test
    out = ag._fit_history()
    assert out[0].get("_summary") and "Kunde Meier: 7 %" in out[0]["content"]
    assert out[-1]["content"] == "Neue Frage" and not any(m["content"].startswith("alt ") for m in out)


def test_trimming_leaves_room_so_the_prefix_stays_stable(tmp_path):
    """Jede Kürzung am Anfang lässt Ollama alles neu lesen – deshalb auf Vorrat kürzen statt bei jedem Schritt."""
    import json
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    ag = Agent(p, FakeBackend([]), settings(tmp_path, num_ctx=65536), lambda e: None)
    ag._build_system()
    ag.history = [{"role": "user", "content": "Umbau", "_turn": ag.turn_id}]
    ag._turn_text, last, breaks = "Umbau", [], 0
    for i in range(60):
        ag.history.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(i), "name": "read_file", "arguments": {"path": "a.py", "start_line": i}}]})
        ag.history.append({"role": "tool", "tool_call_id": str(i), "name": "read_file", "content": f"{i} " + "z" * 9000})
        now = [json.dumps(m, sort_keys=True) for m in ag._fit_history()]
        breaks += now[:len(last)] != last
        last = now
    assert 1 <= breaks <= 12                       # vorher: ab Schritt 17 bei jedem Schritt
    assert ag.history[-1]["content"].endswith("z" * 9000) and ag.history[0]["content"] == "Umbau"
