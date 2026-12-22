"""Schrittlimit nach Fortschritt, Verlauf richtig kürzen, große Unterschiede ganz lesen.

Anlass: Bericht vom 22.12.2026 – Code-Review eines großen Umbaus. 90 % des Gelesenen war schon gelesen, 22 von 24 Minuten
las Ollama den Verlauf neu ein, dann kam das Schrittlimit und es gab gar keine Antwort."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import gitchat  # noqa: E402
from kern.agent import Agent, moving_on  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def agent(tmp_path, script, **kw):
    root = tmp_path / "p"
    root.mkdir(parents=True)
    (root / "gross.js").write_text("\n".join(f"const a{i} = {i};" for i in range(3000)) + "\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    events, be = [], FakeBackend(script)
    kw = {"selftest": False, "rule_review": False, "chat_project": True, "steps_auto": True, **kw}
    return Agent(p, be, settings(tmp_path, permission_mode="alles", **kw), events.append), be, events


def read(a, b):
    return ("read_file", {"path": "gross.js", "start_line": a, "end_line": b})


def notices(events):
    return [e["text"] for e in events if e["type"] == "notice"]


def test_progress_continues_past_the_limit(tmp_path):
    ag, be, ev = agent(tmp_path, [read(i * 50 + 1, i * 50 + 50) for i in range(25)] + ["Drei Funde."], max_steps=5)
    ag.run_turn("Was macht gross.js? Gib mir eine Übersicht.")
    assert not be.script and sum("Es geht voran" in n for n in notices(ev)) == 1
    assert not any("Schrittlimit" in n for n in notices(ev))


def test_there_is_still_a_ceiling(tmp_path):
    ag, be, ev = agent(tmp_path, [read(i * 50 + 1, i * 50 + 50) for i in range(50)] + ["Ende."], max_steps=5)
    ag.run_turn("Was macht gross.js? Gib mir eine Übersicht.")
    assert 40 <= len(be.seen) <= 42 and any("Schrittlimit erreicht" in n for n in notices(ev))


@pytest.mark.parametrize("kw", [{"steps_auto": False}, {}])
def test_rereading_in_other_slices_is_no_progress(tmp_path, kw):
    script = [read(1, 60)] + [read(1 + i, 60 - i) for i in range(1, 25)] + ["Ende."]
    ag, be, ev = agent(tmp_path, script, max_steps=9, **kw)
    ag.run_turn("Was macht gross.js? Gib mir eine Übersicht.")
    assert len(be.seen) <= 10 and not any("Es geht voran" in n for n in notices(ev))


def test_moving_on():
    assert not moving_on([]) and moving_on([True]) and not moving_on([True] * 9 + [False] * 5)
    assert moving_on([False] * 9 + [True, False] * 4)


def test_long_thinking_at_the_limit_still_gives_an_answer(tmp_path):
    class Denkt(FakeBackend):
        def chat(self, model, messages, tools, *a):
            res = super().chat(model, list(messages), tools, *a)
            if res.content == "DENKEN":
                res.content, res.thinking, res.think_cut = "", "Notizen " * 50, True
            return res
    ag, _, ev = agent(tmp_path, [], max_steps=2, steps_auto=False)
    be = ag.backend = Denkt([read(1, 5), read(6, 10), "DENKEN", "Hier ist das Ergebnis."])
    ag.run_turn("Was macht gross.js? Gib mir eine Übersicht.")
    assert not be.script and ag.history[-1]["content"] == "Hier ist das Ergebnis."
    assert "write the complete answer" in be.seen[-1][0][-1]["content"]


def _old_and_new(ag, reads):
    """Zwei erledigte Aufträge mit vielen Schreib-Aufrufen, dann der laufende mit frisch Gelesenem."""
    h = []
    for t in ("alt1", "alt2"):
        h.append({"role": "user", "content": f"Auftrag {t}", "_turn": t})
        for i in range(60):
            h += [{"role": "assistant", "content": "Zwischenstand " * 25, "tool_calls": [
                      {"id": f"{t}{i}", "function": {"name": "edit_file", "arguments": {"path": "a.js", "new_text": "n" * 390}}}]},
                  {"role": "tool", "tool_call_id": f"{t}{i}", "content": "Geändert. " * 60}]
    ag.turn_id = "neu"
    h.append({"role": "user", "content": "Mach ein Code-Review", "_turn": "neu"})
    for i in range(reads):
        h += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"n{i}", "function": {"name": "read_file", "arguments": {"path": f"d{i}"}}}]},
              {"role": "tool", "tool_call_id": f"n{i}", "content": f"INHALT{i} " + "z" * 3000}]
    ag.history = h


def test_finished_tasks_are_condensed_before_the_current_one(tmp_path):
    ag, be, _ = agent(tmp_path, ["- Früher: a.js umgebaut, Tests grün. " * 5], compact=True, num_ctx=32768)
    _old_and_new(ag, 10)
    out = ag._fit_history()
    assert out[0].get("_summary") and out[1]["content"] == "Mach ein Code-Review"
    voll = [m for m in out if m["role"] == "tool" and len(m["content"]) > 3000]
    assert len(voll) == 10 and len(be.seen) == 1                     # nichts vom laufenden Auftrag verloren
    vorher = [dict(m) for m in out]
    ag.history.append({"role": "tool", "tool_call_id": "x", "content": "y" * 3000})
    assert ag._fit_history()[:len(vorher)] == vorher                 # Anfang bleibt gleich: kein neues Einlesen


def test_failed_summary_is_tried_once_and_history_still_fits(tmp_path):
    ag, be, _ = agent(tmp_path, ["", ""], compact=True, num_ctx=32768)
    _old_and_new(ag, 10)
    ag._fit_history()
    assert len(be.seen) == 1 and any(m.get("_turn") == "neu" for m in ag.history)


def test_big_diff_can_be_read_completely(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "a.txt").write_text("".join(f"alt {i}\n" for i in range(1500)), encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "a")
    (tmp_path / "a.txt").write_text("".join(f"neu {i}\n" for i in range(1500)), encoding="utf-8")
    first = gitchat.diff(tmp_path)
    n = int(first.rsplit("(part 1 of ", 1)[1].split(" ")[0])
    alles = "".join(gitchat.diff(tmp_path, part=k).rsplit("\n(part ", 1)[0] for k in range(1, n + 1))
    assert n > 1 and all(f"+neu {i}\n" in alles for i in range(1500)) and "part=2" in first
    assert "last part" in gitchat.diff(tmp_path, part=99)
