"""Sprint 15, C4: Helfer mit frischem Gedächtnis (Unteraufgaben)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent, HELPER_STEPS  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import HELPER_TOOLS, tool_specs  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def _proj(tmp_path):
    root = tmp_path / "p"
    (root / "src").mkdir(parents=True)
    (root / "src" / "rabatt.py").write_text("def rabatt(summe):\n    return summe * 0.1 if summe > 50 else 0\n",
                                            encoding="utf-8")
    (root / "src" / "kasse.py").write_text("from src.rabatt import rabatt\n\ndef zahlen(s):\n"
                                           "    return s - rabatt(s)\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    return p


def _run(tmp_path, script, text="Wo wird der Rabatt berechnet und wer ruft ihn auf?", **kw):
    be = FakeBackend(script)
    events = []
    ag = Agent(_proj(tmp_path), be, settings(tmp_path, permission_mode="alles", **kw), events.append)
    ag.run_turn(text)
    return ag, be, events


def test_helper_gets_fresh_memory_and_returns_only_the_report(tmp_path):
    ag, be, events = _run(tmp_path, [
        ("delegate_task", {"task": "Finde alle Stellen, die rabatt aufrufen"}),
        ("search", {"pattern": "rabatt("}),                     # Helfer
        ("read_file", {"path": "src/kasse.py"}),                 # Helfer
        "src/kasse.py:4 ruft rabatt(s) auf; definiert in src/rabatt.py:1.",   # Bericht des Helfers
        "Der Rabatt steht in src/rabatt.py und wird in src/kasse.py:4 benutzt.",
    ])
    helper_msgs, helper_tools = be.seen[1]
    # frisches Gedächtnis: nur eigener Systemtext und die Frage
    assert [m["role"] for m in helper_msgs][:3] == ["system", "user", "assistant"]
    assert not any("Wo wird der Rabatt" in (m.get("content") or "") for m in helper_msgs)
    assert "helper" in helper_msgs[0]["content"] and helper_msgs[1]["content"].startswith("Finde alle Stellen")
    assert {t["function"]["name"] for t in helper_tools} <= HELPER_TOOLS
    assert "edit_file" not in {t["function"]["name"] for t in helper_tools}
    # Hauptmodell sieht den Bericht, nicht die gelesene Datei
    main_msgs = be.seen[4][0]
    tool_msgs = [m for m in main_msgs if m["role"] == "tool"]
    assert len(tool_msgs) == 1 and "src/kasse.py:4 ruft rabatt" in tool_msgs[0]["content"]
    assert "def zahlen" not in tool_msgs[0]["content"]
    prog = [e["text"] for e in events if e["type"] == "step_progress"]
    assert prog == ["Suche „rabatt(“", "Lese src/kasse.py"]
    end = [e for e in events if e["type"] == "step_end"][0]
    assert end["ok"] and end["summary"] == "Bericht nach 2 Schritten" and "Schritte des Helfers" in end["detail"]
    end_ev = [e for e in events if e["type"] == "turn_end"][-1]
    assert end_ev["stats"]["model_calls"] == 5          # Helferaufrufe zählen mit


def test_helper_cannot_change_files_and_stops_after_step_limit(tmp_path):
    script = [("delegate_task", {"task": "Untersuche"}),
              ("edit_file", {"path": "src/rabatt.py", "old_text": "0.1", "new_text": "0.2"})]
    script += [("search", {"pattern": f"x{i}"}) for i in range(HELPER_STEPS - 1)]
    script += ["Nichts gefunden außer rabatt.", "Fertig."]
    ag, be, events = _run(tmp_path, script)
    assert "0.1" in (ag.project.root / "src" / "rabatt.py").read_text(encoding="utf-8")
    final_tools = be.seen[HELPER_STEPS + 1][1]
    assert final_tools is None                                # letzte Runde: berichten, keine Werkzeuge
    assert "Stop researching" in be.seen[HELPER_STEPS + 1][0][-1]["content"]
    end = [e for e in events if e["type"] == "step_end"][0]
    assert "✗ " in end["detail"]                             # edit_file abgelehnt


def test_helper_is_listed_in_project_mode_but_not_in_free_chat(tmp_path):
    names = {t["function"]["name"] for t in tool_specs(settings(tmp_path))}
    assert "delegate_task" in names
    free = {t["function"]["name"] for t in tool_specs(settings(tmp_path, work_mode="chat"))}
    assert "delegate_task" not in free


def test_nothing_to_change_means_answer_only():
    from kern.agent import is_report_request
    assert is_report_request("Finde alle Stellen, an denen versandkosten aufgerufen wird. Liste sie auf. Nichts ändern.")
    assert is_report_request("Find all callers of foo, do not change anything")
    assert not is_report_request("Schreibe eine Funktion, ohne etwas zu ändern an b.py")
    assert not is_report_request("Behebe den Fehler in a.py")


def test_folder_name_is_not_a_report_request():
    from kern.agent import is_report_request
    t = ("Die Mehrwertsteuer ist in shop/kasse.py und berichte/monat.py fest eingebaut. Lege shop/steuer.py an "
         "und stelle beide Dateien darauf um.")
    assert not is_report_request(t)
    assert is_report_request("Gib mir einen kurzen Bericht über berichte/monat.py")


def test_search_points_to_alias_imports():
    from kern.tools import alias_note
    lines = ["shop/retoure.py:1:from shop.versand import versandkosten as vk", "shop/kasse.py:6:x = versandkosten(1)"]
    n = alias_note("versandkosten", lines)
    assert "vk (in shop/retoure.py)" in n and "search 'vk('" in n
    assert alias_note("versandkosten", lines[1:]) == ""
    assert "kosten (in a.js)" in alias_note("versand", ["a.js:1:import { versand as kosten } from './v'"])
    assert alias_note("x.y", lines) == ""


def test_implausible_model_size_from_ollama_is_unknown(monkeypatch):
    from kern import backends
    b = backends.OllamaBackend.__new__(backends.OllamaBackend)
    b.url = "http://x"
    data = {"/api/ps": {"models": [{"name": "gemma4:31b", "size": 2_100_000_000, "size_vram": 2_100_000_000},
                                   {"name": "qwen3.5:9b", "size": 8_000_000_000, "size_vram": 8_000_000_000}]},
            "/api/tags": {"models": [{"name": "gemma4:31b", "size": 19_900_000_000},
                                     {"name": "qwen3.5:9b", "size": 6_600_000_000}]}}
    monkeypatch.setattr(backends, "_get_json", lambda url, timeout=10: data[url[len("http://x"):]])
    g, q = b.ps()
    assert g["size_unknown"] and g["size"] is None and g["gpu_percent"] == 100
    assert not q.get("size_unknown") and q["size"] == 8_000_000_000


def test_helper_is_asked_again_when_it_only_thought(tmp_path):
    ag, be, events = _run(tmp_path, [
        ("delegate_task", {"task": "Finde rabatt"}),
        "",                                                     # Helfer: zu lange überlegt, leere Antwort
        "rabatt steht in src/rabatt.py:1.",
        "Fertig.",
    ])
    assert "Without further thinking" in be.seen[2][0][-1]["content"]
    end = [e for e in events if e["type"] == "step_end"][0]
    assert end["ok"] and "src/rabatt.py:1" in end["detail"]
    ag, be, events = _run(tmp_path / "b", [("delegate_task", {"task": "Finde rabatt"}), "", "", "", "Fertig."])
    end = [e for e in events if e["type"] == "step_end"][0]
    assert not end["ok"] and end["summary"] == "Helfer ohne Ergebnis"     # gibt nach zweimal Nachhaken auf
