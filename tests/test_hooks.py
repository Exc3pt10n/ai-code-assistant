"""Sprint 15, C5: Befehle nach jeder Änderung."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import hooks  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

PY = sys.executable.replace("\\", "/")


def _proj(tmp_path, hook_text):
    root = tmp_path / "p"
    root.mkdir(parents=True)
    (root / "rechnung.py").write_text("def netto(b):\n    return b / 1.19\n", encoding="utf-8")
    (root / "fmt.py").write_text(
        "import sys\np = sys.argv[1]\nt = open(p).read()\nopen(p, 'w').write(t.replace('  # x', ''))\n"
        "if 'FEHLER' in t:\n    print(p + ':2: E999 kaputt')\n    sys.exit(1)\nprint('formatiert')\n",
        encoding="utf-8")
    if hook_text is not None:
        hooks.write(root, hook_text)
    p = Project(str(root))
    p.refresh()
    return p


def _run(tmp_path, proj, script, answers=("ja",), **kw):
    be = FakeBackend(script)
    events, asked = [], []
    st = settings(tmp_path, permission_mode="alles")
    st.values.update(**kw)               # wie der Messlauf (unattended ist keine Einstellung)
    ag = Agent(proj, be, st, events.append)
    ans = list(answers)

    def ask(kind, data):
        asked.append((kind, data))
        return ans.pop(0) if ans else "ja"
    ag.toolbox.ask = ask
    ag.run_turn("Ändere netto in rechnung.py")
    return ag, be, events, asked


def test_parse_and_matching(tmp_path):
    t = "# Kommentar\n*.py: ruff format {datei}\n*.js, *.ts: npx prettier --write {datei}\nkaputt ohne doppelpunkt\n" \
        "src/*.cs: dotnet format\n"
    root = tmp_path / "r"
    hooks.write(root, t)
    assert hooks.count(root) == 3
    assert hooks.matching(root, "a/b.py") == ["ruff format {datei}"]
    assert hooks.matching(root, "x.ts") == ["npx prettier --write {datei}"]
    assert hooks.matching(root, "src/A.cs") == ["dotnet format"] and hooks.matching(root, "A.cs") == []
    assert hooks.matching(root, "README.md") == []


def test_hook_runs_after_edit_after_trust_and_reports_errors(tmp_path):
    proj = _proj(tmp_path, f"*.py: \"{PY}\" fmt.py {{datei}}\n")
    ag, be, events, asked = _run(tmp_path, proj, [
        ("edit_file", {"path": "rechnung.py", "old_text": "b / 1.19", "new_text": "b / 1.19  # x FEHLER"}),
        "Fertig.",
    ])
    assert [k for k, _ in asked] == ["hook_trust"] and asked[0][1]["path"] == hooks.REL_PATH
    assert hooks.is_trusted(proj.root)
    steps = [e for e in events if e["type"] == "step_start" and e["tool"] == "hook"]
    assert len(steps) == 1 and "rechnung.py" in steps[0]["label"]
    tool_msg = [m for m in be.seen[1][0] if m["role"] == "tool"][0]["content"]
    assert "FAILED" in tool_msg and "E999 kaputt" in tool_msg
    assert "was changed by these commands" in tool_msg       # Formatierer hat die Datei geändert
    assert "  # x" not in (proj.root / "rechnung.py").read_text(encoding="utf-8")


def test_hook_declined_or_unattended_does_not_run(tmp_path):
    proj = _proj(tmp_path, f"*.py: \"{PY}\" fmt.py {{datei}}\n")
    ag, be, events, asked = _run(tmp_path, proj, [
        ("edit_file", {"path": "rechnung.py", "old_text": "b / 1.19", "new_text": "b / 1.19  # x"}),
        ("edit_file", {"path": "rechnung.py", "old_text": "1.19", "new_text": "1.2"}),
        "Fertig.",
    ], answers=("nein",))
    assert [k for k, _ in asked] == ["hook_trust"]               # nur einmal gefragt
    assert not [e for e in events if e.get("tool") == "hook"]
    assert "  # x" in (proj.root / "rechnung.py").read_text(encoding="utf-8")
    proj2 = _proj(tmp_path / "u", f"*.py: \"{PY}\" fmt.py {{datei}}\n")
    ag, be, events, asked = _run(tmp_path / "u", proj2, [
        ("edit_file", {"path": "rechnung.py", "old_text": "b / 1.19", "new_text": "b / 1.19  # x"}), "Fertig."],
        unattended=True)
    assert not asked and not [e for e in events if e.get("tool") == "hook"]


def test_changed_hook_file_asks_again_and_no_hook_file_does_nothing(tmp_path):
    proj = _proj(tmp_path, f"*.py: \"{PY}\" fmt.py {{datei}}\n")
    hooks.trust(proj.root)
    assert hooks.is_trusted(proj.root)
    hooks.write(proj.root, f"*.py: \"{PY}\" fmt.py {{datei}}\n*.py: echo zweiter\n")
    assert not hooks.is_trusted(proj.root)
    proj3 = _proj(tmp_path / "n", None)
    ag, be, events, asked = _run(tmp_path / "n", proj3, [
        ("edit_file", {"path": "rechnung.py", "old_text": "1.19", "new_text": "1.2"}), "Fertig."])
    assert not asked and not [e for e in events if e.get("tool") == "hook"]
