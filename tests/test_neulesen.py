"""Bericht vom 23.12.2026: Fünfmal las Ollama fast die ganze Unterhaltung neu, rund 400 von 1850 Sekunden.

Viermal nach einer Kürzung des Verlaufs, einmal nur, weil das Nachdenken kurz aus- und wieder eingeschaltet wurde."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import READ_NOTE, THINK_SHORT  # noqa: E402
from kern.backends import ChatResult  # noqa: E402
from test_core import FakeBackend  # noqa: E402
from test_schritte import agent  # noqa: E402


def groesse(h):
    return sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls", ""))) for m in h)


@pytest.mark.parametrize("inhalt", ["args", "text"])
def test_one_trim_makes_room_for_many_steps(tmp_path, inhalt):
    """Der Platz steckt nicht in Werkzeug-Ergebnissen: Trotzdem darf nicht jeder Schritt den Anfang ändern."""
    ag, _, _ = agent(tmp_path, [], compact=False, num_ctx=65536)
    ag.turn_id, ag._turn_text = "t", "Räum auf"
    ag.history = [{"role": "user", "content": "Räum auf", "_turn": "t"}]
    vorher, neu = [], 0
    for i in range(300):
        lang = f"{i} " + "x" * 900
        ag.history += [{"role": "assistant", "content": lang if inhalt == "text" else "", "tool_calls": [
            {"id": str(i), "name": "run_command", "arguments": {"command": lang if inhalt == "args" else "dir"}}]},
            {"role": "tool", "tool_call_id": str(i), "name": "run_command", "content": "ok " * 250}]
        jetzt = [json.dumps(m, sort_keys=True) for m in ag._fit_history()]
        neu += jetzt[:len(vorher)] != vorher
        vorher = jetzt
    assert 1 <= neu <= 8 and ag.history[0]["content"] == "Räum auf"


def test_what_was_read_twice_goes_first(tmp_path):
    ag, _, _ = agent(tmp_path, [], compact=False, num_ctx=32768)
    ag.turn_id, ag._turn_text = "t", "Räum auf"
    ag.history = [{"role": "user", "content": "Räum auf", "_turn": "t"}]
    # Zeilen 1-300 nur einmal gelesen, 301-600 ganz am Anfang und später noch einmal
    for i, (a, b) in enumerate([(1, 300), (301, 600), (601, 900), (301, 600)] + [(900 + k * 300, 1199 + k * 300) for k in range(6)]):
        ag.history += [{"role": "assistant", "content": "", "tool_calls": [
            {"id": str(i), "name": "read_file", "arguments": {"path": "gross.js", "start_line": a, "end_line": b}}]},
            {"role": "tool", "tool_call_id": str(i), "name": "read_file",
             "content": "\n".join(f"{n:>5}| const a{n} = {n}; // {'k' * 12}" for n in range(a, b + 1))}]
    assert ag._doppelt_gelesen() == {4}
    ziel = groesse(ag.history)
    while ziel == groesse(ag.history):                   # knapp zu groß: nur ein wenig muss weg
        ag._cpt = getattr(ag, "_cpt", 3.5) * 0.97
        ag._fit_history()
    assert ag.history[4].get("_cut")
    assert ag.history[4]["content"].startswith((READ_NOTE, "  301|")) and len(ag.history[4]["content"]) < 2000


@pytest.mark.parametrize("lang, denkt", [(True, [(True, 12000), (True, THINK_SHORT), (True, 12000)]), (False, [(True, 12000), (False, 12000), (True, 12000)])])
def test_thinking_is_not_switched_off_in_a_long_conversation(tmp_path, lang, denkt):
    class Denker(FakeBackend):
        think, think_budget = True, 12000

        def chat(self, model, messages, tools, *a):
            gesehen.append((self.think, self.think_budget if self.think else 12000))
            if len(gesehen) == 1:
                return ChatResult(completion_tokens=9000, gen_ms=1000, total_ms=1000, cut=True, think_cut=True, thinking="Notiz " * 90, thinking_chars=13000)
            return super().chat(model, list(messages), tools, *a)
    gesehen = []
    ag, _, _ = agent(tmp_path, [], num_ctx=102400)
    (ag.project.root / "gross.js").write_text("const a = 1;\n", encoding="utf-8")
    ag.project.refresh()
    ag.backend = Denker([("run_command", {"command": "echo hallo"}), "Fertig."])
    if lang:
        ag.history = [{"role": "user", "content": "Früher"}, {"role": "assistant", "content": "wort " * 20000}]
    ag.run_turn("Was macht gross.js?")
    assert gesehen[:3] == denkt and ag.backend.think is True


def test_thinking_is_switched_off_when_keeping_it_short_did_not_help(tmp_path):
    class Denker(FakeBackend):
        think, think_budget = True, 12000

        def chat(self, model, messages, tools, *a):
            gesehen.append(self.think)
            if self.think:
                return ChatResult(completion_tokens=900, gen_ms=1000, total_ms=1000, cut=True, think_cut=True, thinking="Notiz " * 90, thinking_chars=13000)
            return super().chat(model, list(messages), tools, *a)
    gesehen = []
    ag, _, _ = agent(tmp_path, [], num_ctx=102400)
    ag.backend = Denker(["Fertig."])
    ag.history = [{"role": "user", "content": "Früher"}, {"role": "assistant", "content": "wort " * 20000}]
    ag.run_turn("Was macht gross.js?")
    assert gesehen[-1] is False and True in gesehen and len(gesehen) <= 4 and ag.history[-1]["content"] == "Fertig."
