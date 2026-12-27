"""Sprint 20, H2: AGENTS.md und CLAUDE.md in Unterordnern."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import ordnerregeln  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


@pytest.fixture
def proj(tmp_path):
    r = tmp_path / "p"
    for rel, text in {"AGENTS.md": "WURZEL", "web/AGENTS.md": "WEBREGEL", "web/api/CLAUDE.md": "APIREGEL",
                      "web/api/a.py": "x = 1\n", "web/api/b.py": "y = 1\n", "web/c.py": "z = 1\n",
                      "frei/d.py": "d = 1\n", "node_modules/x/AGENTS.md": "FREMD",
                      "node_modules/x/i.js": "1\n"}.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text, encoding="utf-8")
    for i in range(15):                          # kein „kleines Projekt“: Dateien gehen nicht von selbst mit
        (r / f"f{i}.txt").write_text("t", encoding="utf-8")
    p = Project(str(r))
    p.refresh()
    return p


def run(proj, tmp_path, script, text="Erkläre das Projekt", **kw):
    be, events = FakeBackend(script), []
    ag = Agent(proj, be, settings(tmp_path, permission_mode="alles", selftest=False, **kw), events.append)
    ag.run_turn(text)
    return ag, be, events


def tools(be):
    return [m["content"] for m in be.seen[-1][0] if m["role"] == "tool"]


def test_rules_come_once_with_the_tool_result(proj, tmp_path):
    ag, be, ev = run(proj, tmp_path, [
        ("read_file", {"path": "frei/d.py"}), ("read_file", {"path": "web/api/a.py"}),
        ("read_file", {"path": "web/api/b.py"}), "Fertig.", ("read_file", {"path": "web/c.py"}), "Fertig."])
    t = tools(be)
    assert "folder rules" not in t[0]
    assert t[1].index("WEBREGEL") < t[1].index("APIREGEL") and "deeper folder wins" in t[1]
    assert "REGEL" not in t[2]
    assert "WEBREGEL" not in be.seen[-1][0][0]["content"] and "WURZEL" in be.seen[-1][0][0]["content"]
    assert "WURZEL" not in t[1]
    assert [e["text"] for e in ev if "Regeln für diesen Ordner" in e.get("text", "")] == [
        "Regeln für diesen Ordner mitgegeben: web/AGENTS.md, web/api/CLAUDE.md"]
    before = ag.system
    ag.run_turn("Erkläre es noch einmal")          # neuer Auftrag, noch im Verlauf → wieder einmal
    assert "WEBREGEL" in tools(be)[-1] and ag.system == before


def test_rules_after_writing_and_in_new_folder(proj, tmp_path):
    ag, be, ev = run(proj, tmp_path, [("write_file", {"path": "web/neu/x.py", "content": "a = 1\n"}), "Fertig."],
                     text="Lege web/neu/x.py an")
    assert "WEBREGEL" in next(m["content"] for m in be.seen[1][0] if m["role"] == "tool")


def test_files_in_the_request_bring_their_rules(proj, tmp_path):
    ag, be, ev = run(proj, tmp_path, ["Fertig."], text="Erkläre web/api/a.py")
    user = be.seen[0][0][-1]["content"]
    assert "Current content of web/api/a.py" in user and "APIREGEL" in user


def test_shown_again_only_when_cut_from_memory(proj):
    f = ordnerregeln.FolderRules()
    text, names = f.note(proj, ["web/c.py"], [], 32768)
    assert names == ["web/AGENTS.md"]
    assert f.note(proj, ["web/c.py"], [{"content": text}], 32768) == ("", [])
    assert f.note(proj, ["web/c.py"], [{"content": text[:60] + "\n[… shortened]"}], 32768)[1] == ["web/AGENTS.md"]


def test_length_limit_prefers_the_deeper_folder(proj):
    (proj.root / "web/AGENTS.md").write_text("aussen\n" * 3000, encoding="utf-8")
    (proj.root / "web/api/CLAUDE.md").write_text("innen\n" * 300, encoding="utf-8")
    for ctx in (4096, 8192, 65536):
        text, _ = ordnerregeln.FolderRules().note(proj, ["web/api/a.py"], [], ctx)
        room = max(1200, min(ordnerregeln.MAX_CHARS_BIG, int(ctx * 0.18)))
        assert len(text) < room + 900 and text.count("innen") > 150, ctx
        assert "read_file web/AGENTS.md shows the rest" in text


def test_foreign_code_outside_and_same_text_are_skipped(proj, tmp_path):
    f = ordnerregeln.FolderRules()
    assert f.note(proj, ["node_modules/x/i.js", "../aussen/x.py", "f1.txt", ""], [], 32768) == ("", [])
    (proj.root / "web/CLAUDE.md").write_text("WEBREGEL", encoding="utf-8")
    assert f.note(proj, ["web/c.py"], [], 32768)[1] == ["web/AGENTS.md"]
    assert ordnerregeln.is_rule_file("web/agents.md") and not ordnerregeln.is_rule_file("AGENTS.md")


@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows besondere Rechte")
def test_link_to_outside_is_ignored(proj, tmp_path):
    (tmp_path / "geheim.md").write_text("AUSSEN", encoding="utf-8")
    (proj.root / "frei/AGENTS.md").symlink_to(tmp_path / "geheim.md")
    assert ordnerregeln.FolderRules().note(proj, ["frei/d.py"], [], 32768) == ("", [])
