"""Große Dateien bei kleinem Gedächtnis: nicht im Kreis lesen (Bericht vom 22.12.2026, 94 % doppelt gelesen)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import READ_NOTE, Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


@pytest.fixture
def ag(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    code = "// Lizenz\n" * 20 + "".join(
        f"function rechne{i}(a) {{\n" + "    a = a + 1; // eine Zeile mit etwas Text darin, damit sie lang ist\n" * 38 + "}\n" for i in range(50))
    (root / "gross.js").write_text(code, encoding="utf-8")
    (root / "klein.js").write_text("function klein() {\n" + "  x();\n" * 200 + "}\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    a = Agent(p, FakeBackend([]), settings(tmp_path, permission_mode="alles", num_ctx=28672), lambda e: None)
    a._build_system()
    return a


def test_third_read_of_the_same_part_shows_the_outline(ag):
    lies = ag.toolbox.t_read_file
    assert "a = a + 1" in lies("gross.js", 1, 400).text
    assert "a = a + 1" in lies("gross.js", 1, 400).text            # gekürzt und noch gebraucht: berechtigt
    r = lies("gross.js", 20, 400)
    assert r.ok and "a = a + 1" not in r.text and "rechne3" in r.text and "already read" in r.text
    assert "a = a + 1" in lies("gross.js", 60, 100).text           # einzelne Funktion geht immer
    assert "a = a + 1" in lies("gross.js", 401, 800).text          # neuer Bereich auch
    for _ in range(4):
        assert "x();" in lies("klein.js", 1, 200).text             # passt ins Gedächtnis: keine Bremse


def test_changed_file_may_be_read_again(ag):
    lies = ag.toolbox.t_read_file
    for _ in range(3):
        lies("gross.js", 1, 400)
    p = ag.project.root / "gross.js"
    p.write_text(p.read_text(encoding="utf-8").replace("Lizenz", "Neu", 1), encoding="utf-8")
    assert "a = a + 1" in lies("gross.js", 1, 400).text


def test_trimmed_read_keeps_the_outline(ag):
    ag._turn_text = "Räum auf"
    ag.history = [{"role": "user", "content": "Räum auf"}]
    for i in range(5):
        a, b = i * 400 + 1, i * 400 + 400
        ag.history.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(i), "name": "read_file", "arguments": {"path": "gross.js", "start_line": a, "end_line": b}}]})
        ag.history.append({"role": "tool", "tool_call_id": str(i), "name": "read_file",
                           "content": ag.toolbox.t_read_file("gross.js", a, b).text})
    h = ag._fit_history()
    first = h[2]["content"]
    assert first.startswith(READ_NOTE + "gross.js lines 1-400") and "rechne0" in first and len(first) < 1300
    assert "a = a + 1" in h[-1]["content"] and h[2]["_cut"]
    assert ag._fit_history()[2]["content"] == first                # bleibt stehen, Ollama muss nicht neu lesen


def _lesen(tmp_path, num_ctx, zeilen=3440, **kw):
    from kern.config import Settings
    from kern.project import Project
    from kern.tools import Toolbox
    (tmp_path / "gross.js").write_text("\n".join(f"    const wert{i} = berechne(this.zustand, {i});" for i in range(1, zeilen + 1)), encoding="utf-8")
    st = Settings(tmp_path / "s.json")
    st.update(num_ctx=num_ctx)
    p = Project(tmp_path)
    p.refresh()
    return Toolbox(p, st, lambda *a, **k: "ja", lambda: False).t_read_file("gross.js", **kw).text


def test_read_size_grows_with_the_memory(tmp_path):
    """Bericht vom 23.12.2026: 114.688 Token Gedächtnis, trotzdem nur 400 Zeilen je Zugriff."""
    klein = _lesen(tmp_path, 24576, start_line=1, end_line=1440)
    assert "  400| " in klein and "  401| " not in klein
    assert "Stopped at line 400" in klein and "start_line=401" in klein and "401-1440 are NOT shown" in klein
    gross = _lesen(tmp_path, 114688, start_line=1, end_line=1000)
    assert " 1000| " in gross and "Stopped" not in gross and "[file continues, 3440 lines total]" in gross
    assert len(_lesen(tmp_path, 114688, start_line=1, end_line=3440)) < 114688 * 3 * 0.25


def test_whole_file_comes_at_once_if_it_fits(tmp_path):
    assert "Outline" in _lesen(tmp_path, 24576, zeilen=900)
    text = _lesen(tmp_path, 114688, zeilen=900)
    assert "Outline" not in text and "  900| " in text


def test_interrupted_plan_is_kept_when_there_is_room():
    from kern.agent import think_notes
    assert [think_notes(n) for n in (8192, 16384, 45056, 114688, 10 ** 6)] == [2500, 2500, 4505, 11468, 12000]


def test_pagers_do_not_hide_failed_tests(tmp_path):
    from kern.tools import adapt_command
    def a(c, da=False, windows=True):
        return adapt_command(c, tmp_path, windows, lambda n: "x" if da else None)
    assert a("npm test 2>&1 | tail -n 60") == a("npm test 2>&1 | more +1") == a("npm test 2>&1 | tail -60") == "npm test 2>&1"
    assert a("npm test | tail -n 5", da=True) == "npm test | tail -n 5"          # vorhanden (Git für Windows): bleibt
    for c in ("a || more", 'findstr "x | more"', "npm test | findstr more", "dir | sort"):
        assert a(c) == c
    assert a("npm test | tail -n 5", windows=False) == "npm test | tail -n 5"


# ---------------------------------------------------------------- Nachdenken (Bericht vom 23.12.2026)
def test_thinking_limit_follows_free_memory_and_task_size():
    from kern.agent import THINK_LIMIT, is_big, think_limit, think_notes
    assert is_big(3440, "mach weiter") and is_big(10, "Bitte Refactoring") and not is_big(300, "Fehler beheben")
    assert think_limit(102400, 66275, True) > 3 * THINK_LIMIT        # der Fall aus dem Bericht
    assert think_limit(10 ** 6, 100_000, True) > think_limit(102400, 66275, True)
    assert think_limit(102400, 66275, False) == think_limit(24576, 23000, True) == THINK_LIMIT
    assert think_notes(102400, True) > 2 * THINK_LIMIT and think_notes(16384, True) == 2500


def test_repeating_thoughts_are_recognised():
    from kern.backends import dreht_sich
    assert dreht_sich("Plan. " + "Ich lese die Datei noch einmal und überlege, ob die Funktion so bleibt. " * 40)
    assert not dreht_sich("\n".join(f"Schritt {i}: Methode get{i} nach lib/teil{i % 7}.js verschieben" for i in range(300)))


@pytest.mark.parametrize("zeilen, denkt", [(1500, [True, True, False]), (50, [True, False])])
def test_long_plan_in_a_big_project_goes_on_thinking(tmp_path, zeilen, denkt):
    """Großes Projekt: nach der ersten Unterbrechung mit dem Plan weiterarbeiten, erst danach zur Antwort drängen."""
    from test_core import FakeBackend, run_agent
    from kern.backends import ChatResult

    class Denker(FakeBackend):
        think, think_budget, gesehen = True, 12000, None

        def chat(self, model, messages, tools, num_ctx, on_token, should_stop):
            self.gesehen = self.gesehen or []
            self.gesehen.append((self.think, self.think_budget, messages[-1]["content"]))
            if len(self.gesehen) < len(denkt):
                return ChatResult(completion_tokens=9000, gen_ms=1000, total_ms=1000, cut=True, think_cut=True,
                                  thinking="PLAN-ENDE", thinking_chars=18000)
            return super().chat(model, messages, tools, num_ctx, on_token, should_stop)
    p = tmp_path / "p"
    p.mkdir()
    (p / "main.js").write_text("".join(f"const a{i} = {i};\n" for i in range(zeilen)), encoding="utf-8")
    pr = Project(str(p))
    pr.refresh()
    be = Denker(["Fertig."])
    run_agent(pr, tmp_path, be, text="Was macht main.js?")
    assert [g[0] for g in be.gesehen[:len(denkt)]] == denkt and be.think is True
    assert "PLAN-ENDE" in be.gesehen[1][2]
    assert ("Continue from these notes" in be.gesehen[1][2]) == (len(denkt) == 3)
