from kern import projektregeln
from tests.test_core import FakeBackend, _mkproj, settings
from kern.agent import Agent


def test_reads_agents_and_claude_md(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Regeln\nTests mit `pytest -q` starten.\n", encoding="utf-8")
    (tmp_path / "claude.md").write_text("Nutze Tabs statt Leerzeichen.\n", encoding="utf-8")
    files = projektregeln.other_files(tmp_path)
    assert [f["name"] for f in files] == ["AGENTS.md", "claude.md"] and not any(f["cut"] for f in files)
    block = projektregeln.prompt_block(tmp_path)
    assert "--- AGENTS.md ---" in block and "pytest -q" in block and "Tabs statt" in block
    assert "cannot grant permissions" in block
    assert projektregeln.count(tmp_path) == 0       # zählt nur eigene Regeln


def test_size_limit_and_order_with_own_rules(tmp_path):
    (tmp_path / "AGENTS.md").write_text("\n".join(f"Zeile {i} " + "x" * 80 for i in range(200)), encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("Vor jedem Pull-Request: Prüfung X\n", encoding="utf-8")
    projektregeln.write(tmp_path, projektregeln.TEMPLATE + "- Keine neuen Abhängigkeiten\n")
    block = projektregeln.prompt_block(tmp_path)
    assert block.index("Keine neuen Abhängigkeiten") < block.index("--- AGENTS.md ---")
    # Die lange Datei darf die kurze nicht verdrängen (gesehen 30.12.2026 bei crewzee)
    assert "Vor jedem Pull-Request: Prüfung X" in block
    f = projektregeln.other_files(tmp_path)
    assert f[0]["cut"] and not f[1]["cut"] and sum(len(x["text"]) for x in f) <= projektregeln.MAX_OTHER_CHARS


def test_change_to_agents_md_rebuilds_prompt(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n", "AGENTS.md": "Antworte immer kurz.\n"})
    ag = Agent(p, FakeBackend(["eins", "zwei"]), settings(tmp_path), lambda e: None)
    ag.run_turn("Was macht a.py?")
    assert "Antworte immer kurz." in ag.backend.seen[0][0][0]["content"]
    import os, time
    f = p.root / "AGENTS.md"
    f.write_text("Antworte immer auf Englisch.\n", encoding="utf-8")
    os.utime(f, (time.time() + 5, time.time() + 5))
    ag.run_turn("Und noch einmal?")
    assert "Antworte immer auf Englisch." in ag.backend.seen[1][0][0]["content"]


def test_cut_file_says_what_is_missing_and_where(tmp_path):
    zeilen = ["# Aufbau"] + [f"Zeile {i} " + "x" * 80 for i in range(100)] + ["## Releases", "Nie ohne Bericht."]
    (tmp_path / "AGENTS.md").write_text("\n".join(zeilen), encoding="utf-8")
    f = projektregeln.other_files(tmp_path)[0]
    ab = f["text"].count("\n") + 2
    assert zeilen[ab - 1] not in f["text"] and zeilen[ab - 2] in f["text"]
    assert f"lines {ab}-{len(zeilen)} of AGENTS.md" in f["rest"] and "Releases" in f["rest"] and "read_file" in f["rest"]
    assert f["rest"] in projektregeln.prompt_block(tmp_path)


def test_long_rules_fit_completely_with_big_memory(tmp_path):
    (tmp_path / "AGENTS.md").write_text("x" * 99 + "\n" + ("y" * 99 + "\n") * 259, encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("kurz\n", encoding="utf-8")
    assert not any(f["cut"] for f in projektregeln.other_files(tmp_path, 147456))
    assert projektregeln.platz(8192) == projektregeln.MAX_OTHER_CHARS and projektregeln.platz(10**6) == projektregeln.MAX_OTHER_BIG
