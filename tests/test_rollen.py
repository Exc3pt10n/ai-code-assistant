"""Eigene Helfer-Rollen: Dateien finden, Freigabe, Auftrag an den Helfer."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import rollen, skills  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.config import data_dir  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import HELPER_TOOLS  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def make(base, name, desc="Prüft auf Lücken", body="Achte auf SQL. KENNWORT-ROLLE", kopf=""):
    f = Path(base) / f"{name}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"---\nname: {name}\ndescription: {desc}\n{kopf}---\n{body}\n", encoding="utf-8")
    return f


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "p"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    return r


def approve(root):
    for s in rollen.found(root):
        rollen.trust(root, s["id"], s["digest"])


def run(root, tmp_path, script, text="Wo gibt es Lücken?", **kw):
    be, events = FakeBackend(script), []
    p = Project(str(root))
    p.refresh()
    st = settings(tmp_path, permission_mode="alles", chat_project=True)
    st.values.update(**kw)
    ag = Agent(p, be, st, events.append)
    ag.run_turn(text)
    return ag, be, events


def helfer_spec(tools):
    return next(t for t in tools if t["function"]["name"] == "delegate_task")["function"]["parameters"]["properties"]


def test_found_and_first_one_wins(root):
    for d in rollen.PROJECT_DIRS:
        make(root / d, "gleich", desc=d)
    make(root / ".claude/agents/team", "tief")
    make(data_dir() / "agents", "gleich", desc="für alle")
    (root / ".claude/agents/README.md").write_text("# Nur eine Erklärung\nText", encoding="utf-8")
    assert len(rollen.found(root)) == 4
    # ohne Freigabe gelten nur die eigenen
    assert [s["beschreibung"] for s in rollen.usable(rollen.found(root))] == ["für alle"]
    approve(root)
    assert {s["name"]: s["beschreibung"] for s in rollen.usable(rollen.found(root))} == {
        "gleich": ".aica/agents", "tief": "Prüft auf Lücken"}
    assert [s["name"] for s in rollen.found(None)] == ["gleich"]


def test_any_change_needs_new_approval(root, tmp_path):
    f = make(root / ".aica/agents", "r")
    s = rollen.found(root)[0]
    with pytest.raises(ValueError):
        rollen.trust(root, s["id"], "falsche Prüfsumme")
    approve(root)
    assert rollen.usable(rollen.found(root))
    f.write_text(f.read_text(encoding="utf-8") + "mehr", encoding="utf-8")
    s = rollen.found(root)[0]
    assert s["geaendert"] and not rollen.usable([s])
    approve(root)
    skills.untrust(root, s["id"])
    assert not rollen.usable(rollen.found(root))
    approve(root)
    rollen.switch(root, s["id"], False)
    assert not rollen.usable(rollen.found(root))
    other = tmp_path / "q"
    make(other / ".aica/agents", "r")
    assert not rollen.usable(rollen.found(other))            # Freigabe gilt je Projekt
    assert not skills.found(root)                            # Skills und Rollen kommen sich nicht in die Quere


@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows besondere Rechte")
def test_links_do_not_escape(root, tmp_path):
    fremd = make(tmp_path / "aussen", "fremd")
    (root / ".aica").mkdir()
    (root / ".aica/agents").symlink_to(tmp_path / "aussen", target_is_directory=True)
    (root / ".claude/agents").mkdir(parents=True)
    (root / ".claude/agents/x.md").symlink_to(fremd)
    assert rollen.found(root) == []


def test_helper_gets_the_role(root, tmp_path):
    make(root / ".claude/agents", "Sicherheit", kopf="tools: Write, Bash\nmodel: anderes\n")
    approve(root)
    ag, be, ev = run(root, tmp_path, [
        ("delegate_task", {"task": "Prüfe a.py", "role": "sicherheit"}),
        ("read_file", {"path": "a.py"}), "Bericht: nichts.", "Alles gut."])
    p = helfer_spec(be.seen[0][1])
    assert p["role"]["enum"] == ["sicherheit"] and "Prüft auf Lücken" in p["role"]["description"]
    msgs, tools = be.seen[1]
    assert "KENNWORT-ROLLE" in msgs[0]["content"] and "you can only read" in msgs[0]["content"]
    assert {t["function"]["name"] for t in tools} <= HELPER_TOOLS       # „tools: Write“ zählt nicht
    assert not any("KENNWORT-ROLLE" in json.dumps(m, ensure_ascii=False) for m in be.seen[-1][0])
    assert [e["label"] for e in ev if e["type"] == "step_start"] == ["Helfer „sicherheit“: Prüfe a.py"]


def test_not_approved_role_is_unknown_and_announced_once(root, tmp_path):
    make(root / ".claude/agents", "sicherheit")
    ag, be, ev = run(root, tmp_path, [("delegate_task", {"task": "Prüfe", "role": "sicherheit"}), "Ok.", "Ok."])
    assert "role" not in helfer_spec(be.seen[0][1])
    assert len(be.seen) == 2 and not any("KENNWORT" in json.dumps(m) for m, _ in be.seen)
    ag.run_turn("Noch etwas?")
    assert sum("auf deine Freigabe warten: sicherheit" in e.get("text", "") for e in ev if e["type"] == "notice") == 1
    assert [e["act"] for e in ev if "Helfer-Rollen" in e.get("text", "")] == ["rollen"]


def test_without_roles_nothing_changes(root, tmp_path):
    ag, be, _ = run(root, tmp_path, ["Ok."])
    assert set(helfer_spec(be.seen[0][1])) == {"task"}


def test_role_list_stays_small():
    c = rollen.ChatRollen()
    c.rollen = [{"name": f"rolle-{i}", "beschreibung": "x " * 400, "auftrag": "y" * 50000} for i in range(rollen.MAX_MODELL)]
    spec = [{"function": {"name": "delegate_task", "parameters": {"properties": {"task": {}}}}}]
    assert len(json.dumps(c.specs(spec, 32768))) < 3500
    assert set(spec[0]["function"]["parameters"]["properties"]) == {"task"}      # die Vorlage bleibt unberührt
    assert len(c.auftrag("rolle-1", 8192)) < 4000


def test_unattended_comparison_ignores_roles(root, tmp_path):
    make(data_dir() / "agents", "eigene")
    ag, be, _ = run(root, tmp_path, ["Ok."], unattended=True)
    assert "role" not in helfer_spec(be.seen[0][1])


def test_overview_and_example(root):
    make(root / ".aica/agents", "r", kopf="model: x\n")
    rollen.create_folder()
    d = rollen.anfrage(root, "", {})
    assert [(s["name"], s["frei"]) for s in d["rollen"]] == [("r", False), ("beispiel", True)]
    s = rollen.anfrage(root, "/show", {"id": ".aica/agents/r.md"})
    assert "KENNWORT-ROLLE" in s["text"] and s["angaben"] == ["model"]
    d = rollen.anfrage(root, "/trust", {"id": ".aica/agents/r.md", "digest": s["digest"]})
    assert d["rollen"][0]["frei"]
    assert not rollen.anfrage(root, "/switch", {"id": "agents/beispiel.md", "on": False})["rollen"][1]["an"]
