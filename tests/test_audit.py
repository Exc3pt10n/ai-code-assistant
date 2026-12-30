"""Große Sicherheitsprüfung (`/audit`) und die Durchsicht als Werkzeug (`review_changes`)."""
import json
import subprocess
from pathlib import Path

import pytest

from kern import audit, befehle, review
from kern.agent import Agent
from kern.backends import BackendError
from kern.project import Project
from test_review import Modell, git, gitproj, proj, settings  # noqa: F401 – Fixtures

STIMMT = "URTEIL: STIMMT\nZEILE: 2\nBELEG: {0}\nSCHWERE: hoch\nGRUND: ist so"


@pytest.fixture(autouse=True)
def daten(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))


def lauf(proj, tmp_path, be, text="/audit v1.2.3", antwort="ja", **kw):
    events, fragen = [], []
    ag = Agent(Project(str(proj.root)), be, settings(tmp_path, permission_mode="alles", **kw), events.append)

    def ask(art, d):
        fragen.append((art, d))
        return json.dumps([d["questions"][0]["options"][0 if antwort == "ja" else 1]["label"]]) if art == "question" else "ja"
    ag.toolbox.ask = ask
    ag.run_turn(text)
    return "".join(e["delta"] for e in events if e["type"] == "text"), events, fragen


def datei(proj, name, text):
    f = Path(proj.root) / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="\n")


def commit(proj):
    git(proj.root, "add", "-A")
    git(proj.root, "commit", "-qm", "x")
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=proj.root, capture_output=True, text=True).stdout.strip()


def test_report_names_commit_and_never_says_passed(gitproj, tmp_path):
    datei(gitproj, "SECURITY.md", "Niemand entscheidet über eigene Anträge.\n")
    datei(gitproj, "security/audits/TEMPLATE.md", "# X\n## Umfang\n## Lebenszyklus\n## Findings\n")
    stand = commit(gitproj)
    be = Modell("hoch | app/rechnung.py:2 | a|b fehlt | prüfen", STIMMT.format("return sum(werte) / len(werte)"))
    text, events, fragen = lauf(gitproj, tmp_path, be)
    b = (gitproj.root / "security/audits/v1.2.3.md").read_text(encoding="utf-8")
    zeilen = b.splitlines()
    assert f"Geprüfter Stand: {stand}" in zeilen and "Ergebnis: offen" in zeilen and "bestanden" not in b
    assert "## Geschäftslogik" in zeilen and "## Findings" in zeilen and "## Lebenszyklus" in zeilen
    assert "Niemand entscheidet über eigene Anträge." in be.seen[0] and "own requests" in be.seen[0]
    assert "v1.2.3" in fragen[0][1]["questions"][0]["question"] and events[-1]["error"] is None
    assert "beweist keine Sicherheit" in text
    n = int(next(z for z in zeilen if z.startswith("Offene Findings")).split()[-1])
    assert n == sum("| HIGH |" in z or "| MEDIUM |" in z for z in zeilen) == 1


@pytest.mark.parametrize("vorbereiten, befehl, grund", [
    (lambda p: None, "/audit", "Nenne die Version"),
    (lambda p: datei(p, "neu.py", "x = 1\n"), "/audit v1.2.3", "offene Änderungen"),
    (lambda p: (datei(p, "security/audits/v1.2.3.md", "Ergebnis: bestanden\n"), commit(p)), "/audit v1.2.3", "überschreibt ihn nicht")])
def test_refuses_without_asking_the_model(gitproj, tmp_path, vorbereiten, befehl, grund):
    vorbereiten(gitproj)
    be = Modell("KEINE FUNDE")
    text, _, fragen = lauf(gitproj, tmp_path, be, befehl)
    assert grund in text and not be.seen and not fragen


def test_starts_only_after_consent(gitproj, tmp_path):
    be = Modell("KEINE FUNDE")
    text, _, _ = lauf(gitproj, tmp_path, be, antwort="nein")
    assert "Nicht gestartet" in text and not be.seen and not (gitproj.root / "security").exists()


def test_reads_everything_and_continues_after_a_failure(gitproj, tmp_path, monkeypatch):
    monkeypatch.setattr(review, "PORTION", 2600)
    for i in range(review.MAX_SUCHE + 6):
        datei(gitproj, f"src/m{i:02}.py", f"# Modul {i}\n" + "wert = 1\n" * 250)
    commit(gitproj)
    n = [0]

    def suchen(p):
        n[0] += 1
        return BackendError("Guthaben leer") if n[0] == 5 else "KEINE FUNDE"
    text, _, _ = lauf(gitproj, tmp_path, be := Modell(suchen))
    b = (gitproj.root / "security/audits/v1.2.3.md").read_text(encoding="utf-8")
    assert "Nicht vollständig" in text and "Guthaben leer" in text and "nicht gelesen" in b and "src/m17.py" in b
    commit_vorher = audit.gitchat.git(gitproj.root, "rev-parse", "HEAD")
    text, _, fragen = lauf(gitproj, tmp_path, zwei := Modell("KEINE FUNDE"))
    assert commit_vorher == audit.gitchat.git(gitproj.root, "rev-parse", "HEAD")
    frage = fragen[0][1]["questions"][0]["question"]
    assert "4 sind vom letzten Mal" in frage and "ersetzt" in frage
    assert "nicht gelesen" not in (gitproj.root / "security/audits/v1.2.3.md").read_text(encoding="utf-8")
    assert not set(be.seen[:4]) & set(zwei.seen) and "Nicht vollständig" not in text
    assert len(set(be.seen[:4] + zwei.seen)) > review.MAX_SUCHE


def test_unreadable_answer_counts_as_not_checked(gitproj, tmp_path):
    text, _, _ = lauf(gitproj, tmp_path, Modell("blabla"))
    assert "Nicht vollständig" in text
    be = Modell("KEINE FUNDE")
    assert "Nicht vollständig" not in lauf(gitproj, tmp_path, be)[0] and be.seen      # nicht aus dem Gemerkten


def test_no_report_when_the_project_changed_meanwhile(gitproj, tmp_path):
    def suchen(p):
        datei(gitproj, "app/rechnung.py", "x = 2\n")
        return "KEINE FUNDE"
    text, _, _ = lauf(gitproj, tmp_path, Modell(suchen))
    assert "Projekt geändert" in text and not (gitproj.root / "security").exists()


def test_replaced_sql_function_is_no_finding(gitproj):
    rumpf = "create or replace function public.f() returns int language sql as $$\n  select 1;\n$$;\nselect 2;\n"
    datei(gitproj, "db/0001_a.sql", rumpf)
    datei(gitproj, "db/0002_b.sql", rumpf.replace("select 1", "select 3"))
    p = Project(str(gitproj.root))
    p.refresh()

    def fund(pfad, zeile):
        return review.Fund("hoch", pfad, zeile, "x")
    assert audit.ersetzt(p, fund("db/0001_a.sql", 2)) == "db/0002_b.sql"
    assert audit.ersetzt(p, fund("db/0001_a.sql", 4)) == "" == audit.ersetzt(p, fund("db/0002_b.sql", 2))


# ---------- Als Werkzeug des Modells ----------
@pytest.mark.parametrize("regel, da", [
    ("Vor jedem PR `/security-review`, ergänzend `/code-review`.", True), ("Siehe docs/security/review.md und src/review.", False), ("", False)])
def test_tool_only_when_the_rules_ask_for_it(gitproj, regel, da):
    datei(gitproj, "CLAUDE.md", regel)
    assert bool(review.specs(gitproj.root)) is da


def test_tool_reviews_the_branch_against_main(gitproj, tmp_path):
    datei(gitproj, "CLAUDE.md", "Vor jedem PR /security-review.\n")
    commit(gitproj)
    git(gitproj.root, "checkout", "-qb", "neu")
    datei(gitproj, "app/neu.py", "import os\nos.system(input())\n")
    commit(gitproj)
    be = Modell("hoch | app/neu.py:2 | Eingabe landet in der Shell | weg", STIMMT.format("os.system(input())"))
    events = []
    ag = Agent(Project(str(gitproj.root)), be, settings(tmp_path), events.append)
    ag._laufend, stats = ("t", "", [], []), []
    r = ag._run_step("t", review.TOOL, {"kind": "security"}, stats)
    assert r.ok and "`app/neu.py:2`" in r.text and "os.system" in be.seen[0] and "def schnitt" not in be.seen[0]
    assert len(ag._laufend[2]) == 2 and [t["name"] for t in [review.specs(gitproj.root)[0]["function"]]] == [review.TOOL]
    assert not ag._run_step("t", review.TOOL, {"kind": "security", "target": "gibtsnicht"}, stats).ok and len(ag._laufend[2]) == 2
    be.suchen = BackendError("weg")
    r = ag._run_step("t", review.TOOL, {"kind": "security"}, stats)
    assert not r.ok and "do not call the changes reviewed" in r.text
    assert events[-1]["type"] == "step_end" and events[-1]["ok"] is False


def test_names_from_other_tools_start_the_built_in_review():
    assert befehle.anderswo("/security-review main")["name"] == "security" and befehle.anderswo("/security-review main")["args"] == "main"
    assert befehle.anderswo("/code-review")["name"] == "review" and befehle.anderswo("/deploy") is None


@pytest.mark.parametrize("info, wort", [({"private": False}, "ist öffentlich"), ({"private": True}, ""), (None, "nicht feststellen")])
def test_warns_before_publishing_the_report(gitproj, tmp_path, monkeypatch, info, wort):
    from kern import github
    git(gitproj.root, "remote", "add", "origin", "https://github.com/n/r.git")
    monkeypatch.setattr(github.GitHub, "repo_info", lambda self, voll: info)
    text, _, fragen = lauf(gitproj, tmp_path, Modell("KEINE FUNDE"))
    frage = fragen[0][1]["questions"][0]["question"]
    assert ("Lade ihn erst hoch" in frage) == ("Lade ihn erst hoch" in text) == bool(wort) and wort in frage
