"""Vergleich vom 25.12.2026: Nach jedem Werkzeugaufruf war die Überlegung weg, das Modell plante jedes Mal von vorn."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent  # noqa: E402
from kern.backends import OllamaBackend, OpenAIBackend  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


class Denkt(FakeBackend):
    def chat(self, *a):
        n = len(self.seen)
        res = super().chat(*a)
        self.seen[-1] = (list(self.seen[-1][0]), self.seen[-1][1])
        res.thinking = f"Plan {n}: " + "x" * 3000
        res.thinking_chars = len(res.thinking)
        return res


def _agent(tmp_path, schritte, **kw):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("w = 0\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = Denkt(schritte + ["Fertig."] * 4)
    return Agent(p, be, settings(tmp_path, permission_mode="alles", selftest=False, **kw), lambda e: None), be


LIES = ("read_file", {"path": "a.py"})
SUCH = ("search", {"query": "w"})


def _gedanken(msgs):
    return [m["thinking"][:6] for m in OllamaBackend._convert(msgs) if m.get("thinking")]


def test_thoughts_are_sent_back_with_the_next_steps(tmp_path):
    ag, be = _agent(tmp_path, [LIES, SUCH])
    ag.run_turn("Was steht in a.py?")
    assert [_gedanken(m) for m, _ in be.seen[:3]] == [[], ["Plan 0"], ["Plan 0", "Plan 1"]]
    # der Anfang der Anfrage bleibt gleich, sonst liest der Server alles neu
    a, b = (OllamaBackend._convert(m) for m, _ in be.seen[1:3])
    assert b[:len(a)] == a


def test_can_be_switched_off(tmp_path):
    ag, be = _agent(tmp_path, [LIES, SUCH], think_keep=False)
    ag.run_turn("Was steht in a.py?")
    assert not any(_gedanken(m) for m, _ in be.seen)


def test_old_thoughts_go_first_when_memory_is_full(tmp_path):
    ag, _be = _agent(tmp_path, [], num_ctx=24576)
    ruf = [{"id": "1", "name": "read_file", "arguments": {"path": "a.py"}}]
    ag.history = [{"role": "user", "content": "Los", "_turn": "t"}]
    for i in range(12):
        ag.history += [{"role": "assistant", "content": "", "tool_calls": ruf, "_denken": f"Plan {i} " + "x" * 6000},
                       {"role": "tool", "name": "read_file", "tool_call_id": "1", "content": f"Ergebnis {i} " + "y" * 700}]
    ag.turn_id = "t"
    msgs = ag._fit_history()
    assert 1 <= len(_gedanken(msgs)) <= 3 and msgs[-2]["_denken"].startswith("Plan 11")
    assert all(f"Ergebnis {i} " + "y" * 700 in [m["content"] for m in msgs] for i in range(12))   # Gelesenes bleibt
    assert any("Plan 0" in (m.get("_denken") or "") for m in ag.full_log())                      # Bericht zeigt alles


def test_other_servers_do_not_get_unknown_fields():
    m = [{"role": "assistant", "content": "", "_denken": "x", "tool_calls": [{"id": "1", "name": "a", "arguments": {}}]}]
    assert set(OpenAIBackend._convert(m)[0]) == {"role", "content", "tool_calls"}
