"""Sprint 15, C3: Dateien mit „@“."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import erwaehnung  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

FILES = ["src/rechnung.py", "src/kunde.py", "tests/test_rechnung.py", "app/models/user.py", "lib/models/user.py",
         "README.md"]


def test_find_resolves_paths_names_and_ignores_other_at_signs():
    t = ("Schau dir @src/rechnung.py und @kunde.py an, dazu @README.md, @models/user.py (zweideutig), "
         "@Override, mail an a@b.de, @gibtsnicht.py, nochmal @src/rechnung.py.")
    assert erwaehnung.find(t, FILES) == ["src/rechnung.py", "src/kunde.py", "README.md"]
    assert erwaehnung.find("@app/models/user.py", FILES) == ["app/models/user.py"]
    assert erwaehnung.find("Was macht @test_rechnung.py?", FILES) == ["tests/test_rechnung.py"]
    assert erwaehnung.find(r"@src\kunde.py", FILES) == ["src/kunde.py"]


def test_block_cuts_long_files_and_skips_binary(tmp_path):
    (tmp_path / "gross.py").write_text("x = 1\n" * 10000, encoding="utf-8")
    (tmp_path / "bild.png").write_bytes(b"\x89PNG\0\0\0")
    (tmp_path / "klein.py").write_text("y = 2\n", encoding="utf-8")
    text, info = erwaehnung.block(tmp_path, ["gross.py", "bild.png", "klein.py"], 30000)
    assert info[0]["cut"] and info[1]["skipped"] == "binär" and info[2] == {"path": "klein.py", "lines": 1, "cut": False}
    assert "read_file with start_line" in text and "y = 2" in text and len(text) < 31000


def test_agent_attaches_mentioned_file_and_allows_edit_without_reading(tmp_path):
    root = tmp_path / "p"
    (root / "src").mkdir(parents=True)
    (root / "src" / "rechnung.py").write_text("def netto(b):\n    return b / 1.19\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("edit_file", {"path": "src/rechnung.py", "old_text": "return b / 1.19",
                                     "new_text": "return round(b / 1.19, 2)"}), "Fertig."])
    events = []
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", selftest=False), events.append)
    ag.run_turn("Runde in @rechnung.py das Ergebnis von netto auf Cent.")
    user = be.seen[0][0][-1]["content"]
    assert "[File src/rechnung.py, attached by the user with @" in user and "return b / 1.19" in user
    m = next(e for e in events if e["type"] == "mentions")
    assert m["files"][0]["path"] == "src/rechnung.py"
    assert "round(b / 1.19, 2)" in (root / "src" / "rechnung.py").read_text(encoding="utf-8")


def test_python_frame_imports_files_inside_packages(tmp_path):
    # Gesehen 18.12.2026 (C3, gemma4): src/preise.py wurde nicht importiert → NameError im ersten Selbsttest
    import subprocess
    from kern import selbsttest
    (tmp_path / "src" / "alt").mkdir(parents=True)
    (tmp_path / "src" / "preise.py").write_text("def brutto(n):\n    return n * 1.19\n", encoding="utf-8")
    (tmp_path / "src" / "alt" / "preise.py").write_text("def brutto(n):\n    return n * 1.16\n", encoding="utf-8")
    (tmp_path / "haupt.py").write_text("X = 1\n", encoding="utf-8")
    name, text, note = selbsttest.scaffold("py", tmp_path, ["src/preise.py", "src/alt/preise.py", "haupt.py"])
    assert "import src.preise as preise" in text and "import src.alt.preise as src_alt_preise" in text
    assert "import haupt" in text and "preise (= src/preise.py)" in note
    text = text.replace(selbsttest.MARK["py"], "pruefe('brutto', round(preise.brutto(100), 2) == 119.0)\n"
                        "pruefe('alt', round(src_alt_preise.brutto(100), 2) == 116.0)")
    (tmp_path / name).write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, name], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
