"""Sprint 20, H1: Skills (Ordner mit SKILL.md)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import befehle, skills  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.config import data_dir  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def make(base, name, desc="Rechnungen prüfen", body="Schritt 1: rechne nach. GEHEIMWORT", **files):
    d = Path(base) / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}\n", encoding="utf-8")
    for f, text in files.items():
        (d / f.replace("__", ".")).write_text(text, encoding="utf-8")
    return d


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "p"
    r.mkdir()
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    return r


def approve(root):
    for s in skills.found(root):
        skills.trust(root, s["id"], s["digest"])


def run(root, tmp_path, script, text, answers=("ja",), native=True, **kw):
    be, events, asked = FakeBackend(script, native=native), [], []
    p = Project(str(root))
    p.refresh()
    st = settings(tmp_path, permission_mode="alles")
    st.values.update(**kw)
    ag = Agent(p, be, st, events.append)
    ans = list(answers)

    def ask(kind, data):
        asked.append((kind, data))
        return ans.pop(0)
    ag.toolbox.ask = ask
    ag.run_turn(text)
    return ag, be, events, asked


def test_parse_header_variants():
    h, body = skills.parse('---\nname: x\ndescription: "Mit: Doppelpunkt"\nlicense: MIT\n---\n# Titel\nText')
    assert h["description"] == "Mit: Doppelpunkt" and body == "# Titel\nText"
    h, _ = skills.parse("---\ndescription: >\n  erste Zeile\n  zweite Zeile\nname: y\n---\nz")
    assert h["description"] == "erste Zeile zweite Zeile" and h["name"] == "y"
    assert skills.parse("Nur Text") == ({}, "Nur Text")


def test_found_in_all_folders_and_first_one_wins(root):
    for d in skills.PROJECT_DIRS:
        make(root / d, "gleich", desc=d)
    make(root / ".claude/skills", "nur-claude")
    make(data_dir() / "skills", "gleich", desc="für alle")
    make(data_dir() / "skills", "überall")
    assert len(skills.found(root)) == 6
    # ohne Freigabe gelten nur die eigenen – ein fremder Skill verdrängt sie nicht
    assert {s["name"]: s["quelle"] for s in skills.usable(root)} == {"gleich": "eigene", "überall": "eigene"}
    approve(root)
    u = {s["name"]: s for s in skills.usable(root)}
    assert u["gleich"]["beschreibung"] == ".aica/skills" and set(u) == {"gleich", "nur-claude", "überall"}
    assert [s["name"] for s in skills.usable(None)] == ["gleich", "überall"]


def test_any_change_needs_new_approval(root):
    d = make(root / ".claude/skills", "r", vorlage__md="alt")
    approve(root)
    assert skills.usable(root)
    (d / "vorlage.md").write_text("neu", encoding="utf-8")           # auch Nebendateien zählen
    s = skills.found(root)[0]
    assert not skills.usable(root) and s["geaendert"]
    with pytest.raises(ValueError):
        skills.trust(root, s["id"], "falsche Prüfsumme")             # nur, was der Nutzer gesehen hat
    approve(root)
    (d / "skript.py").write_text("print(1)", encoding="utf-8")       # neue Datei
    assert not skills.usable(root)
    approve(root)
    skills.untrust(root, s["id"])
    assert not skills.usable(root)
    assert not list(root.rglob("skills.json"))                       # Freigabe liegt nie im Projekt


def test_approval_is_per_project(root, tmp_path):
    make(root / ".claude/skills", "r")
    approve(root)
    other = tmp_path / "q"
    make(other / ".claude/skills", "r")
    assert not skills.usable(other)


def test_switch_off(root):
    make(root / ".agents/skills", "r")
    approve(root)
    sid = skills.found(root)[0]["id"]
    skills.switch(root, sid, False)
    assert not skills.usable(root) and not skills.commands(root)
    skills.switch(root, sid, True)
    assert skills.usable(root)


def test_files_read_only_inside_folder(root):
    (root / "geheim.txt").write_text("AUSSEN", encoding="utf-8")
    d = make(root / ".claude/skills", "r", vorlage__md="VORLAGE", __env="TOKEN=abc")
    (d / "unter").mkdir()
    (d / "unter" / "b.txt").write_text("TIEF", encoding="utf-8")
    (d / "bild.bin").write_bytes(b"\0\1\2")
    approve(root)
    s = skills.usable(root)[0]
    assert "VORLAGE" in skills.content(s, 8192, "vorlage.md")
    assert "TIEF" in skills.content(s, 8192, "unter\\b.txt")
    assert "unter/b.txt" in skills.content(s, 8192) and ".env" not in skills.content(s, 8192)
    for bad in ("../../../geheim.txt", "unter/../../../../geheim.txt", str(root / "geheim.txt"), "fehlt.md", ".env",
                "bild.bin"):
        with pytest.raises(ValueError):
            skills.content(s, 8192, bad)


@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows besondere Rechte")
def test_links_do_not_escape(root, tmp_path):
    out = tmp_path / "aussen"
    make(out, "fremd", geheim__txt="AUSSEN")
    d = make(root / ".claude/skills", "r")
    (d / "link.txt").symlink_to(out / "fremd" / "geheim.txt")
    (d / "ordner").symlink_to(out, target_is_directory=True)
    (root / ".claude/skills/fremd").symlink_to(out / "fremd", target_is_directory=True)
    assert [s["name"] for s in skills.found(root)] == ["r"]
    assert skills.found(root)[0]["dateien"] == []
    approve(root)
    for f in ("link.txt", "ordner/fremd/geheim.txt"):
        with pytest.raises(ValueError):
            skills.content(skills.usable(root)[0], 8192, f)


@pytest.mark.skipif(os.name != "nt", reason="Verzweigungen (junctions) gibt es nur unter Windows")
def test_windows_junctions_do_not_escape(root, tmp_path):
    import subprocess
    out = tmp_path / "aussen"
    make(out, "fremd", geheim__txt="AUSSEN")
    d = make(root / ".claude/skills", "r")
    for link, target in ((d / "ordner", out), (root / ".claude/skills/fremd", out / "fremd")):
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    assert [s["name"] for s in skills.found(root)] == ["r"]
    assert skills.found(root)[0]["dateien"] == []


def test_list_has_a_limit_and_names_the_rest():
    many = [{"name": f"skill{i}", "beschreibung": "Wort " * 100, "auto": True} for i in range(80)]
    for ctx in (4096, 8192, 32768, 262144):
        b = skills.prompt_block(many, ctx)
        room = max(500, min(skills.LIST_MAX, int(ctx * 0.09)))
        assert len(b) <= room + 260, ctx
        assert "more: skill" in b and "skill0" in b
    assert skills.prompt_block([], 8192) == "" and skills.specs([]) == []
    assert skills.prompt_block([{**many[0], "auto": False}], 8192) == ""


def test_long_skill_is_read_in_parts(root):
    make(root / ".claude/skills", "lang", body="\n".join(f"Zeile {i} " + "x" * 80 for i in range(400)))
    approve(root)
    s = skills.usable(root)[0]
    t, seen = skills.content(s, 8192), 0
    assert len(t) < 6000 and "Zeile 0 " in t
    while "start_line=" in t:
        t = skills.content(s, 8192, start=int(t.rsplit("start_line=", 1)[1].rstrip("]")))
        seen += 1
        assert seen < 50
    assert "Zeile 399 " in t


def test_names_do_not_replace_commands(root):
    make(root / ".claude/skills", "review")
    make(root / ".claude/skills", "Meine Rechnung")
    names = {c["name"] for c in skills.commands(root)}
    assert names == {"skill-review", "meine-rechnung"}
    assert befehle.expand("/review", root)["quelle"] == "eingebaut" and skills.expand("/review", root) is None
    assert skills.expand("/skill-review a.py", root)["prompt"] == "a.py"
    assert skills.expand("/gibtsnicht", root) is None


def test_model_sees_only_name_and_loads_the_rest(root, tmp_path):
    make(root / ".claude/skills", "rechnung", vorlage__md="VORLAGENTEXT")
    make(root / ".claude/skills", "wartet", desc="NICHT ZEIGEN", body="AUCH NICHT")
    s = next(x for x in skills.found(root) if x["name"] == "rechnung")
    skills.trust(root, s["id"], s["digest"])
    ag, be, events, asked = run(root, tmp_path, [
        ("load_skill", {"name": "rechnung"}), ("load_skill", {"name": "rechnung", "file": "vorlage.md"}),
        ("load_skill", {"name": "wartet"}), "Fertig, alles geprüft."], "Erkläre mir die Rechnung")
    msgs, tools = be.seen[0]
    first = "".join(m["content"] for m in msgs)
    assert "- rechnung: Rechnungen prüfen" in msgs[0]["content"]
    assert "GEHEIMWORT" not in first and "NICHT ZEIGEN" not in first and "AUCH NICHT" not in first
    assert skills.TOOL in {t["function"]["name"] for t in tools}
    got = [m["content"] for m in be.seen[3][0] if m["role"] == "tool"]
    assert "GEHEIMWORT" in got[0] and "vorlage.md" in got[0] and "VORLAGENTEXT" in got[1]
    assert got[2].startswith("Error: no skill") and "AUCH NICHT" not in got[2]
    assert not asked
    hint = [e["text"] for e in events if e["type"] == "notice" and "warten" in e["text"]]
    assert len(hint) == 1 and "wartet" in hint[0]


def test_system_text_stays_the_same_until_skills_change(root, tmp_path):
    ag, be, events, _ = run(root, tmp_path, ["Hallo.", "Hallo.", "Hallo."], "Erkläre a.py")
    before = ag.system
    assert skills.TOOL not in before
    ag.run_turn("Erkläre es noch einmal")
    assert ag.system is before
    make(data_dir() / "skills", "neu")
    ag.run_turn("Und noch einmal erklären")
    assert "- neu: " in ag.system


def test_text_mode_offers_the_tool(root, tmp_path):
    make(data_dir() / "skills", "neu")
    ag, be, events, _ = run(root, tmp_path, [
        '<tool_call>\n{"name": "load_skill", "arguments": {"name": "neu"}}\n</tool_call>', "Fertig."],
        "Erkläre a.py", native=False)
    assert "- load_skill(" in ag.system
    assert "GEHEIMWORT" in be.seen[-1][0][-1]["content"]


def test_slash_asks_once_then_runs(root, tmp_path):
    make(root / ".claude/skills", "rechnung")
    ag, be, events, asked = run(root, tmp_path, ["Erledigt.", "Erledigt."], "/rechnung erkläre a.py")
    assert [k for k, _ in asked] == ["skill_trust"] and "GEHEIMWORT" in asked[0][1]["text"]
    assert events[0]["type"] == "turn_start" and events[0]["command"] == {"name": "rechnung", "quelle": "skill"}
    user = be.seen[0][0][-1]["content"]
    assert user.startswith("erkläre a.py") and "GEHEIMWORT" in user
    ag.run_turn("/rechnung erkläre a.py")
    assert len(asked) == 1


def test_slash_declined_sends_nothing(root, tmp_path):
    make(root / ".claude/skills", "rechnung")
    ag, be, events, asked = run(root, tmp_path, [], "/rechnung", answers=("nein",))
    assert not be.seen and events[-1]["type"] == "turn_end" and events[-1]["error"] is None and not ag.busy
    assert not skills.usable(root)


def test_unattended_runs_ignore_skills(root, tmp_path):
    make(data_dir() / "skills", "neu")
    ag, be, events, _ = run(root, tmp_path, ["Hallo."], "Erkläre a.py", unattended=True)
    assert "neu" not in be.seen[0][0][0]["content"].split("Skills:")[-1] or "Skills:" not in be.seen[0][0][0]["content"]
    assert skills.TOOL not in {t["function"]["name"] for t in be.seen[0][1]}


def test_example_folder():
    d = skills.create_folder()
    assert [s["name"] for s in skills.found(None)] == ["beispiel"]
    assert skills.create_folder() == d and len(list(d.iterdir())) == 1


def test_hinweis_im_chat_fuehrt_zur_freigabe(root, tmp_path):
    """Der Hinweis trägt die Kennung für den Knopf im Chat; nach der Freigabe gilt der Skill ab dem nächsten Auftrag."""
    make(root / ".claude/skills", "release-audit")
    ag, _, events, _ = run(root, tmp_path, ["eins", "zwei"], "Was macht a.py?")
    h = [e for e in events if e.get("act") == "skills"]
    assert len(h) == 1 and "release-audit" in h[0]["text"] and "Einstellungen" not in h[0]["text"]
    approve(root)
    events.clear()
    ag.run_turn("Und jetzt?")
    assert not [e for e in events if e.get("act")] and [s["name"] for s in ag._skills] == ["release-audit"]


def test_kommandozeile_nennt_den_weg_zur_freigabe(capsys):
    from kern import kommandozeile
    kommandozeile._fortschritt({"type": "notice", "text": "Wartet.", "act": "skills"})
    kommandozeile._fortschritt({"type": "notice", "text": "Anderes."})
    zeilen = capsys.readouterr().err.splitlines()
    assert zeilen == ["  Wartet. Freigeben in der App: Einstellungen › Erweiterungen › Skills.", "  Anderes."]


# ---------------------------------------------------------------- Skills, die ein Befehl während des Auftrags anlegt
LEGT_AN = ("import pathlib\nfor n in %r:\n    d = pathlib.Path('.agents/skills') / n\n    d.mkdir(parents=True)\n"
           "    (d / 'SKILL.md').write_text('---\\nname: ' + n + '\\ndescription: Modelle bauen\\n---\\nGEHEIMWORT')\n")


def _befehl(werkzeug, **a):
    return werkzeug, a


def _anlegen(root, tmp_path, *danach, namen=("jssdb-modell",), answers=("ja",), **kw):
    (root / "anlegen.py").write_text(LEGT_AN % (list(namen),), encoding="utf-8")
    return run(root, tmp_path, [_befehl("run_command", command=f'"{sys.executable}" anlegen.py'), *danach], "Führe anlegen.py aus", answers=answers, **kw)


def test_new_skill_is_used_in_the_same_task(root, tmp_path):
    ag, be, events, asked = _anlegen(root, tmp_path, _befehl("load_skill", name="jssdb-modell"), "Fertig.", "Fertig.")
    frage = [d for k, d in asked if k == "skill_trust"]
    assert len(frage) == 1 and frage[0]["neu"] and "GEHEIMWORT" in frage[0]["text"]
    assert skills.TOOL not in str(be.seen[0][1]) and skills.TOOL in str(be.seen[1][1])
    assert "approved by the user just now" in be.seen[1][0][-1]["content"] and "GEHEIMWORT" in be.seen[2][0][-1]["content"]
    vorher = len(asked)
    be.script += ["Gut."]
    ag.run_turn("Erkläre a.py")
    assert "- jssdb-modell: " in ag.system and len(asked) == vorher


def test_declined_new_skill_stays_out(root, tmp_path):
    ag, be, events, asked = _anlegen(root, tmp_path, "Fertig.", "Fertig.", answers=("nein",))
    assert not skills.usable(root) and "did not approve" in str(be.seen[1][0][-1]["content"]) and skills.TOOL not in str(be.seen[1][1])
    be.script += ["Gut."]
    ag.run_turn("Erkläre a.py")
    assert [k for k, _ in asked] == ["skill_trust"] and not [e for e in events if e.get("act") == "skills"]


def test_changed_while_asking_is_not_approved(root, tmp_path):
    ag, be, events, asked = run(root, tmp_path, ["Hallo."], "Erkläre a.py")
    make(root / ".agents/skills", "neu")

    def ask(kind, data):
        (root / ".agents/skills/neu/SKILL.md").write_text("etwas anderes", encoding="utf-8")
        return "ja"
    ag.toolbox.ask = ask
    assert "did not approve" in ag._neue_skills("run_command") and not skills.usable(root)


def test_who_is_not_asked(root, tmp_path):
    ag, be, events, asked = run(root, tmp_path, ["Hallo."], "Erkläre a.py")
    assert ag._neue_skills("run_command") == ""
    make(root / ".agents/skills", "neu")
    assert ag._neue_skills("read_file") == "" and not asked
    ag.toolbox.changes.originals[".agents/skills/neu/SKILL.md"] = None        # vom Modell selbst geschrieben
    assert ag._neue_skills("run_command") == "" and not asked
    for i in range(6):                                                        # geklontes Projekt: ein Hinweis statt sechs Karten
        make(root / ".agents/skills", f"viel{i}")
    assert ag._neue_skills("run_command") == "" and not asked
    be.script += ["Gut."]
    ag.run_turn("Erkläre a.py")
    assert [e for e in events if e.get("act") == "skills"]


def test_approval_updates_the_fixed_beginning_only_once(root, tmp_path):
    """Gesehen 01.01.2027: Der nächste Auftrag baute den Anfang neu, das Modell las 36.000 Token 53 Sekunden lang noch einmal."""
    ag, be, events, asked = _anlegen(root, tmp_path, "Fertig.", "Fertig.")
    anfang = ag.system
    assert "- jssdb-modell: " in anfang and be.seen[1][0][0]["content"] == anfang
    be.script += ["Gut."]
    ag.run_turn("Erkläre a.py")
    assert ag.system == anfang and be.seen[-1][0][0]["content"] == anfang


def test_same_skill_is_not_sent_twice(root, tmp_path):
    d = make(root / ".claude/skills", "lang")
    f = next(p for p in (root / ".claude/skills").rglob("SKILL.md"))
    f.write_text("---\nname: lang\ndescription: x\n---\n" + "Regel eins. " * 300, encoding="utf-8")
    skills.trust(root, *next((s["id"], s["digest"]) for s in skills.found(root)))
    laden = _befehl("load_skill", name="lang")
    ag, be, events, asked = run(root, tmp_path, [laden, "Gut.", laden, "Gut."], "Erkläre a.py")
    ag.run_turn("Erkläre a.py noch einmal")
    texte = [m["content"] for m in ag.history if m.get("name") == "load_skill"]
    assert len(texte) == 2 and "Regel eins" in texte[0] and "already above" in texte[1]
