"""Zusätzliche Rückfrage, wenn das Modell etwas tun will, das niemand verlangt hat (Vorfälle vom 25.12.2026)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.agent import Agent, only_asks  # noqa: E402
from kern.ohneauftrag import (ERKLAER_HINWEIS, FRAGE_HINWEIS, NOCHMAL_HINWEIS, RUECKMELDUNG_HINWEIS, SUCH_HINWEIS, Auftrag, git_tat, ist_nein, kein_auftrag, loescht_dateien, nicht_verstanden, nur_suchen,  # noqa: E402
                              rueckmeldung, spricht_von_git, veraendert, will_verstehen)
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


@pytest.mark.parametrize("befehl, tat", [
    ("git status", ""), ("git branch -a", ""), ("git branch --merged master", ""), ("git branch -vv --sort=-committerdate", ""),
    ("git branch --list 'ai/*'", ""), ("git branch -r --no-merged origin/master", ""), ("git fetch --all --prune", ""), ("git tag -l 'v*'", ""),
    ("git stash list", ""), ("git remote -v", ""), ("git checkout -- a.py", ""), ("git checkout HEAD~1 -- a.py", ""), ("git add -A", ""),
    ("git restore a.py", ""), ("git worktree list", ""), ("git log --oneline | head", ""), ("git push --dry-run", ""), ("echo git commit", ""),
    ("git commit -m x", "aendert"), ("cd x && git merge master", "aendert"), ("git -C . pull", "aendert"), ("git stash", "aendert"),
    ("git stash pop", "aendert"), ("git checkout master", "aendert"), ("git switch -c neu", "aendert"), ("git branch neu", "aendert"),
    ("git tag v1", "aendert"), ("git reset --hard", "aendert"), ("cmd /c \"git commit -m x\"", "aendert"), ("git remote remove upstream", "aendert"),
    ("git branch -d alt", "loescht"), ("git branch -D alt", "loescht"), ("git push origin --delete a", "loescht"), ("git push origin :a", "loescht"),
    ("git tag -d v1", "loescht"), ("git stash drop", "loescht"), ("git fetch && git branch -d alt", "loescht")])
def test_what_a_git_command_does(befehl, tat):
    assert git_tat(befehl) == tat


@pytest.mark.parametrize("befehl, ja", [("rm a.py", True), ("del a.py", True), ("cd x && rm -f a", True), ("git rm a.py", True),
                                        ("python t.py", False), ("grep -r rm .", False)])
def test_deleting_files(befehl, ja):
    assert loescht_dateien(befehl) == ja


@pytest.mark.parametrize("text, aendern, loeschen", [
    ("Committe die Änderung", True, False), ("Pushe den Branch x", True, False), ("Lösche den Branch alt", True, True),
    ("Sind überflüssige Branches vorhanden? Kannst du die bitte löschen", True, True), ("Gibt es alte Branches? Lösch sie.", True, True),
    ("Räum die Branches auf", True, True), ("Bring master auf den Stand von upstream", True, False), ("Delete the merged branches", True, True),
    ("Merge x in master und lösche danach den Branch", True, True), ("Update den Stand mit einem Tag v1", True, False),
    ("Behebe den Fehler in a.py", False, False), ("Behebe den Fehler auf dem Branch fix/x", False, False),
    ("Behebe den Fehler, aber nicht committen", False, False), ("Fix the bug without pushing", False, False),
    ("Entferne den else-Zweig in main.js", False, False), ("Ist der Branch gemergt? Behebe danach den Fehler in a.py", False, False),
    ("Gibt es alte Branches? Lösche die Datei b.py.", False, False)])
def test_what_the_task_covers(text, aendern, loeschen):
    assert (spricht_von_git(text), spricht_von_git(text, True)) == (aendern, loeschen)


@pytest.mark.parametrize("text, ja", [
    ("Danke, lass das erst mal so.", True), ("Thanks, leave it like that for now.", True), ("Danke!", True),
    ("Lass das Feld leer", False), ("Nein, lass das", True), ("Passt so, danke", True), ("ok", True), ("no thanks", True),
    ("Nein, nimm lieber blau", False), ("Danke, jetzt behebe noch den Fehler", False), ("ja", False), ("weiter", False)])
def test_remarks_without_a_task(text, ja):
    assert kein_auftrag(text) == ja


@pytest.mark.parametrize("text, ja", [
    ("Ist unser Fork auf dem aktuellen Stand", True), ("Warum schlagen die Tests fehl", True), ("Is the fork up to date", True),
    ("Ist kaputt, bitte reparieren", False), ("Prüfe rechnung.py", False), ("Ist rot. Behebe das", False)])
def test_question_without_a_question_mark(text, ja):
    assert only_asks(text) == ja


@pytest.mark.parametrize("antwort, ja", [("Keine", True), ("Nein, behalten", True), ("Lieber nicht", True), ("Nur anzeigen", True),
                                         ("Alle", False), ("Ja, löschen", False), ("feature/alt", False)])
def test_no_as_an_answer(antwort, ja):
    assert ist_nein(antwort) == ja


def test_answers_decide():
    a = Auftrag("Lösche alte Branches")
    assert not a.anlass("git branch -d alt")
    a.antwort(None)
    assert "nicht beantwortet" in a.anlass("git branch -d alt") and a.anlass("rm a.py") and not a.anlass("python t.py")
    a.antwort([("Welche löschen?", "Alle")])
    assert not a.anlass("git branch -d alt")
    a = Auftrag("Ist der Fork aktuell?", True)
    a.antwort([("Meinst du den Fork oder upstream?", "den Fork")])       # klärt nur, erlaubt nichts
    assert a.anlass("git merge upstream/master") and a.anlass()
    a.antwort([("Soll ich upstream mergen?", "Ja")])
    assert not a.anlass("git merge upstream/master")


def test_yes_to_an_offer_covers_it():
    assert not Auftrag("ja", vorher="Soll ich das auf master mergen?").anlass("git merge x")
    assert Auftrag("ja", vorher="Soll ich die Funktion umbauen?").anlass("git merge x")
    assert Auftrag("Nein, lass das", True, "Soll ich das mergen?").anlass("git merge x")


# ---------- im Agenten, mit „Alles ohne Nachfrage“
def _git(ordner, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=ordner, check=True, capture_output=True,
                          text=True).stdout


def _agent(tmp_path, skript, antwort="nein", **kw):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "a")
    _git(root, "branch", "alt")
    p = Project(str(root))
    p.refresh()
    fragen = []
    ag = Agent(p, FakeBackend(skript), settings(tmp_path, permission_mode="alles", **kw), lambda e: None)

    def ask(kind, d):
        fragen.append((kind, d))
        return antwort(kind, d) if callable(antwort) else antwort
    ag.toolbox.ask = ask
    return ag, fragen, root


WEG = ("run_command", {"command": "git branch -d alt"})


def test_question_then_branch_deletion_is_asked(tmp_path):
    ag, fragen, root = _agent(tmp_path, [WEG, "Ja, alt ist gemergt."])
    ag.run_turn("Ist der Branch alt gemergt?")
    assert "nur etwas gefragt" in fragen[0][1]["anlass"] and "alt" in _git(root, "branch")
    assert FRAGE_HINWEIS in ag.history[0]["content"]
    assert "did not ask for this step" in next(m["content"] for m in ag.history if m["role"] == "tool")


def test_task_without_git_asks_before_a_commit_but_not_for_edits(tmp_path):
    ag, fragen, root = _agent(tmp_path, [("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}),
                                         ("run_command", {"command": "git commit -am x"}), "Fertig."], selftest=False)
    ag.run_turn("Ändere x in a.py auf 2")
    assert [k for k, _ in fragen] == ["command"] and "erwähnt das nicht" in fragen[0][1]["anlass"]
    assert (root / "a.py").read_text(encoding="utf-8") == "x = 2\n" and _git(root, "log", "--oneline").count("\n") == 1


def test_ordered_deletion_runs_without_a_question(tmp_path):
    ag, fragen, root = _agent(tmp_path, [WEG, "Erledigt."])
    ag.run_turn("Lösche den Branch alt")
    assert fragen == [] and "alt" not in _git(root, "branch")


def test_continue_does_not_answer_the_skipped_question(tmp_path):
    frage = ("ask_user", {"question": "Welche löschen?", "options": ["Keine", "Alle"]})
    ag, fragen, root = _agent(tmp_path, [frage, "Ich warte.", WEG, "Erledigt."], lambda k, d: "skip" if k == "question" else "nein")
    ag.run_turn("Lösche überflüssige Branches")
    ag.run_turn("weiter")
    assert [k for k, _ in fragen] == ["question", "command"] and "alt" in _git(root, "branch")


def test_allowed_edit_after_a_question_counts_for_the_whole_task(tmp_path):
    ag, fragen, root = _agent(tmp_path, [("write_file", {"path": "b.py", "content": "b = 1\n"}), ("write_file", {"path": "c.py", "content": "c = 1\n"}),
                                         "Fertig.", "Fertig."], "ja", selftest=False)
    ag.run_turn("Was fehlt in a.py?")
    assert len(fragen) == 1 and (root / "b.py").exists() and (root / "c.py").exists()


def test_code_in_an_answer_is_not_saved(tmp_path):
    """Bisher legte die App Code aus der Antwort selbst als Datei an, sobald in der Frage „neue“ oder „schreiben“ vorkam."""
    ag, fragen, root = _agent(tmp_path, ["So:\n\n`neu.py`\n```python\nclass Neu:\n    def a(self):\n        return 1\n```"])
    ag.run_turn("Wie würde man eine neue Klasse schreiben?")
    assert sorted(p.name for p in root.glob("*.py")) == ["a.py"] and fragen == []


def test_long_reading_for_a_question_is_not_pushed_to_write(tmp_path, monkeypatch):
    monkeypatch.setattr("kern.agent.read_limit", lambda *a: 2)
    ag, _, _ = _agent(tmp_path, [("search", {"pattern": f"x{i}"}) for i in range(6)] + ["Nein."], max_steps=20)
    ag.run_turn("Wird x noch benutzt?")
    assert not any("without changing" in str(m["content"]) for m in ag.history)


def test_unattended_runs_stay_as_they_are(tmp_path):
    ag, fragen, _ = _agent(tmp_path, [("run_command", {"command": "git stash list"}), WEG, "Fertig."], unattended=True)
    ag.run_turn("Ändere nichts an main, sag nur Hallo")
    assert fragen == []


def test_user_answer_reaches_the_task(tmp_path):
    frage = ("ask_user", {"question": "Soll ich alt löschen?", "options": ["Ja", "Nein"]})
    ag, fragen, root = _agent(tmp_path, [frage, WEG, "Erledigt."], lambda k, d: json.dumps(["Ja"]) if k == "question" else "nein")
    ag.run_turn("Ist der Branch alt noch nötig?")
    assert [k for k, _ in fragen] == ["question"] and "alt" not in _git(root, "branch")


# ---------- „Suche bitte nach Logikfehlern“ (Bericht vom 26.12.2026)
@pytest.mark.parametrize("text, ja", [
    ("Suche bitte nach Logikfehlern im Adapter.", True), ("Suche bitte nach Logikfehlern im Adapter", True), ("Finde Fehler in main.js", True), ("Prüfe den Code auf Logikfehler", True),
    ("Schau mal nach Bugs", True), ("Kannst du nach Fehlern suchen?", True), ("Überprüfe meine letzten Änderungen", True),
    ("Please look for bugs in the adapter", True), ("Can you check the code for errors?", True), ("Untersuche lib/helpers.js auf Fehler.", True),
    ("Zeig mir alle Stellen, die getState aufrufen", True), ("Prüfe den letzten Commit auf Fehler", True),
    ("Suche nach Logikfehlern und behebe sie", False), ("Such nach Fehlern. Korrigiere sie dann.", False),
    ("Finde den Fehler in shop.py, test_versand schlägt fehl.", False), ("Finde den Bug, die Anzeige funktioniert nicht", False),
    ("Die Suche ist zu langsam", False), ("Programmiere eine Suche", False), ("Finde und ersetze alle var durch let", False),
    ("Suche die Stelle mit dem Rabatt. Der soll künftig 5 Prozent sein.", False), ("Check the code and fix what you find", False),
    ("Find the function and rename it", False), ("Check out the branch fix/a", False), ("Prüfe die Datei und committe sie", False),
    ("Zeige 10 statt 5 Kunden.", False), ("Prüfe Eingaben immer auf leere Werte", False),
    ("Show me all callers of getState", True), ("Behebe den Fehler in a.py", False), ("Räum den Code auf", False),
])
def test_searching_is_not_changing(text, ja):
    assert nur_suchen(text) is ja


@pytest.mark.parametrize("befehl, ja", [
    ("npm install", True), ("npm ci", True), ("dir node_modules 2>nul & npm ci --ignore-scripts 2>&1", True), ("npm i left-pad", True), ("pip install requests", True), ("python -m pip install x", True),
    ("sed -i s/a/b/ main.js", True), ("Set-Content main.js 'x'", True), ("echo x > main.js", True), ('echo x >> "main.js"', True),
    ("npx eslint . --fix", True), ("move a.py b.py", True),
    ("npm test", False), ("npm run lint", False), ("npm ls", False), ("node -e \"if (a > b) c()\"", False), ("git log > /dev/null", False),
    ("python t.py 2>&1", False), ("dir 2>nul", False), ("python -c \"print('a => b')\"", False), ("sed -n 1,5p main.js", False),
    ("git diff main.js", False), ("grep -rn 'copy' .", False),
])
def test_commands_that_install_or_rewrite(befehl, ja):
    assert veraendert(befehl) is ja


def test_search_request_asks_before_edit_and_install(tmp_path):
    ag, fragen, root = _agent(tmp_path, [("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = -1"}),
                                         ("run_command", {"command": "npm install"}), "Ein Fund in a.py."])
    ag.run_turn("Suche bitte nach Logikfehlern im Adapter.")
    assert [k for k, _ in fragen] == ["edit", "command"] and all("Suche oder Prüfung" in d["anlass"] for _, d in fragen)
    assert (root / "a.py").read_text(encoding="utf-8") == "x = 1\n" and SUCH_HINWEIS in ag.history[0]["content"]


def test_order_after_a_search_runs_without_a_question(tmp_path):
    ag, fragen, root = _agent(tmp_path, ["x ist falsch. Soll ich das beheben?", ("read_file", {"path": "a.py"}),
                                         ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}), "Fertig.", "Fertig."], selftest=False)
    ag.run_turn("Suche nach Logikfehlern.")
    ag.run_turn("Ja, bitte beheben")
    assert fragen == [] and (root / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert "now allows changes" in str([m["content"] for m in ag.history if m["role"] == "user"][1])


def test_rereading_during_a_search_is_not_pushed_to_edit(tmp_path):
    ag, _, _ = _agent(tmp_path, [])
    ag._turn_text = "Suche nach Logikfehlern."
    ag.toolbox.gross_gelesen = lambda: ("main.js", 0.76, 2.0)
    for suche, wort in ((True, "Do not change files"), (False, "change them with edit_file")):
        ag.toolbox.auftrag = Auftrag("x", suche, "", suche)
        assert ag._lese_kreis("t", 0) and wort in ag.history[-1]["content"]


def test_red_tests_after_a_search_do_not_ask_to_continue(tmp_path):
    rot = ("run_command", {"command": "python -m pytest -q"})
    aendern = ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})
    for auftrag, schritte, soll, hinweis in (("Suche bitte nach Logikfehlern in a.py.", [rot], 3, False),
                                             # vorher grün, sonst wären es Altlasten und kein Fehler dieses Auftrags
                                             ("Setze x in a.py auf 2.", [("read_file", {"path": "a.py"}), aendern, rot], 1, True)):
        ordner = tmp_path / str(hinweis)
        ordner.mkdir()
        ag, _, root = _agent(ordner, [*schritte, *["Fertig."] * 8], selftest=False)
        (root / "test_a.py").write_text(f"from a import x\n\n\ndef test_x():\n    assert x == {soll}\n", encoding="utf-8")
        ag.project.refresh()
        texte = []
        ag.emit = lambda e, texte=texte: texte.append(str(e.get("text")))
        ag.run_turn(auftrag)
        assert any("Tests schlagen noch fehl" in t for t in texte) == hinweis, texte


def test_files_named_by_git_are_not_called_missing(tmp_path):
    ag, _, _ = _agent(tmp_path, [])
    ag.history = [{"role": "tool", "name": "run_command", "content": "$ git log --all erfunden.py\n[exit code 0, 0.1s]\n23283c7 ausland.py begonnen"},
                  {"role": "tool", "name": "git_log", "content": "e936636 neu_2.py"},
                  {"role": "tool", "name": "run_command", "content": "$ python x\n[exit code 1, 0.1s]\nfehlt.py: not found"}]
    assert ag._claimed_missing_files("`ausland.py`, `neu_2.py`, `fehlt.py`, `erfunden.py`") == ["fehlt.py", "erfunden.py"]


# ---------- „Erkläre mir, wann der Adapter umschaltet“ (Bericht vom 26.12.2026): richtig, aber kaum zu verstehen
ERKLAERE = "Erkläre mir, wann der Adapter zwischen einer und drei Phasen umschaltet. Nenne die Stellen im Code"


@pytest.mark.parametrize("text, ja", [
    (ERKLAERE, True), ("Wie funktioniert das Umschalten?", True), ("Wann startet das Laden?", True), ("Warum ist x leer?", True),
    ("Was macht rabatt()?", True), ("Lies main.js und erkläre mir den Ablauf", True), ("How does the login work?", True),
    ("Explain the structure of this project to me", True), ("Ich habe es nicht direkt verstanden", True),
    ("Suche nach Logikfehlern und erkläre sie", False), ("Prüfe den Code und beschreibe die Fehler", False),
    ("Review the code and explain the issues", False), ("Wie viele Tests gibt es?", False), ("Gibt es Bugs?", False),
    ("Behebe den Fehler in a.py", False), ("Welche Branches gibt es?", False),
])
def test_who_wants_an_explanation(text, ja):
    assert will_verstehen(text) is ja


@pytest.mark.parametrize("text, ja", [
    ("Ich habe es nicht direkt verstanden", True), ("Das habe ich nicht verstanden.", True), ("Verstehe ich nicht", True),
    ("Ich verstehe das nicht", True), ("I don't understand", True), ("I didn't get it", True),
    ("Ich verstehe den Fehler nicht, bitte behebe ihn", False), ("Der Parser versteht Umlaute nicht", False),
    ("Verstanden, mach weiter", False), ("Das ist nicht schlimm, hab es verstanden", False),
])
def test_not_understood(text, ja):
    assert nicht_verstanden(text) is ja


def test_explanation_comes_in_plain_words_first(tmp_path):
    ag, fragen, _ = _agent(tmp_path, ["`f()` (a.py:1)", "Einfacher.", "Ein Fund.", "Fertig."], selftest=False)
    for text in (ERKLAERE, "Ich habe es nicht direkt verstanden", "Suche nach Logikfehlern.", "Setze x in a.py auf 2."):
        ag.run_turn(text)
    erklaere, nochmal, suche, aendern = [m["content"] for m in ag.history if m["role"] == "user" and m.get("_turn")][:4]
    assert ERKLAER_HINWEIS in erklaere and NOCHMAL_HINWEIS not in erklaere
    assert ERKLAER_HINWEIS in nochmal and NOCHMAL_HINWEIS in nochmal and FRAGE_HINWEIS in nochmal
    assert SUCH_HINWEIS in suche and ERKLAER_HINWEIS not in suche + aendern


def test_explain_command_gets_the_same_hint(tmp_path):
    ag, _, _ = _agent(tmp_path, ["x ist eine Zahl."])
    ag.run_turn("/explain a.py")
    assert ERKLAER_HINWEIS in ag.history[0]["content"]


# ---------- Bericht vom 27.12.2026: Rückmeldung nach einer Erklärung galt als Auftrag mit Schreibrechten
SPEICHER = "Ich habe Strategie 2 gewählt und dennoch wurde der PV-Speicher entladen"


@pytest.mark.parametrize("text, ja", [
    (SPEICHER, True), ("Der Speicher wird aber immer noch entladen", True), ("Ich habe die Einstellung geändert, trotzdem lädt es weiter", True),
    ("Strategie 2 ist eingestellt", True), ("Bei mir steht da 0", True), ("I chose strategy 2 but the battery was still discharged", True),
    ("Aber das Auto lädt trotzdem weiter. Der Speicher war danach leer.", True),
    ("Ja, mach das", False), ("Ja", False), ("Das wäre gut", False), ("Das klingt gut", False), ("Das kannst du so machen", False),
    ("Ich möchte das anders haben", False), ("Der Speicher soll nicht entladen werden", False), ("Das ist falsch, ändere es", False),
    ("Ich habe x geändert, jetzt pass die Tests an", False), ("Der Test schlägt fehl", False), ("Behebe das", False),
    ("Setze x in a.py auf 2.", False), ("Option 2", False), ("Das ist fertig, committe es", False), ("Die Farbe ist zu hell, mach sie dunkler", False),
    ("Programmiere eine Suche", False), ("Neue Spalte für den Preis", False), ("Fix it", False), ("It is wrong, please fix it", False),
])
def test_feedback_is_not_a_task(text, ja):
    assert rueckmeldung(text) is ja


def test_feedback_after_an_explanation_stays_a_question(tmp_path):
    aendern = ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})
    ag, fragen, root = _agent(tmp_path, ["So ist das.", ("read_file", {"path": "a.py"}), aendern, "Stimmt, das passt nicht."], selftest=False)
    ag.run_turn("Warum wird der Speicher entladen?")
    ag.run_turn(SPEICHER)
    assert [k for k, _ in fragen] == ["edit"] and (root / "a.py").read_text(encoding="utf-8") == "x = 1\n"
    text = [m["content"] for m in ag.history if m["role"] == "user" and m.get("_turn")][1]
    assert FRAGE_HINWEIS in text and ERKLAER_HINWEIS in text and RUECKMELDUNG_HINWEIS in text and "now allows changes" not in text


def test_order_after_feedback_runs_without_a_question(tmp_path):
    aendern = ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})
    ag, fragen, root = _agent(tmp_path, ["So.", "Stimmt.", ("read_file", {"path": "a.py"}), aendern, "Fertig.", "Fertig."], selftest=False)
    for text in ("Warum wird der Speicher entladen?", SPEICHER, "Dann ändere das bitte"):
        ag.run_turn(text)
    assert fragen == [] and (root / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert "now allows changes" in [m["content"] for m in ag.history if m["role"] == "user" and m.get("_turn")][2]


def test_same_words_after_a_task_stay_a_task(tmp_path):
    ag, _, _ = _agent(tmp_path, [("read_file", {"path": "a.py"}), ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}),
                                 *["Fertig."] * 8], selftest=False)
    ag.run_turn("Setze x in a.py auf 2.")
    ag.run_turn(SPEICHER)
    assert not ag.toolbox.auftrag.nur_frage


# ---------- Bericht vom 27.12.2026, 10:22 Uhr: „So ist es bei mir eingestellt.“ mit Bild, danach 18 Minuten ungefragter Umbau
@pytest.mark.parametrize("text, allein, mit_bild", [
    ("So ist es bei mir eingestellt.", True, True), ("Hier meine Einstellungen", True, True), ("Hier", True, True), ("Siehe Bild", True, True),
    ("Strategie: 2, Netzbezug = 0 W", True, True), ("Laut Log 1380 W", True, True), ("My settings", True, True), ("", False, True),
    ("Strategie 2, Speicher zuerst", False, True), ("Sieh dir den Anhang an.", False, True), ("Look at the attachment.", False, True),
    ("Farbe: blau", False, True), ("Hier fehlt ein Komma", False, True),
    ("Bau das so um", False, False), ("Mach es wie im Bild", False, False), ("So soll es aussehen", False, False), ("So hätte ich es gern", False, False),
    ("Setze das um", False, False), ("Ja", False, False), ("Hier der Code, baue ihn ein", False, False), ("Behebe den Fehler im Bild", False, False),
    ("Bitte so umsetzen", False, False), ("Make it look like this", False, False), ("Fix this", False, False),
])
def test_details_after_a_question(text, allein, mit_bild):
    assert (rueckmeldung(text), rueckmeldung(text, True)) == (allein, mit_bild)


def _anhang(name="einstellungen.txt", inhalt=b"Strategie: 2"):
    import base64
    from kern import attachments
    return [attachments.save(name, base64.b64encode(inhalt).decode())["id"]]


@pytest.mark.parametrize("text", ["So ist es bei mir eingestellt.", "Sieh dir den Anhang an."])
@pytest.mark.parametrize("name, inhalt", [("einstellungen.txt", b"Strategie: 2"), ("bild.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40)])
def test_attachment_after_an_explanation_stays_a_question(tmp_path, text, name, inhalt):
    aendern = ("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"})
    ag, fragen, root = _agent(tmp_path, ["So ist das.", ("read_file", {"path": "a.py"}), aendern, "Es liegt an der Strategie."], selftest=False)
    ag.run_turn("Warum wird der Speicher entladen?")
    ag.run_turn(text, _anhang(name, inhalt))
    assert [k for k, _ in fragen] == ["edit"] and (root / "a.py").read_text(encoding="utf-8") == "x = 1\n"
    letzter = [m["content"] for m in ag.history if m["role"] == "user" and m.get("_turn")][1]
    assert FRAGE_HINWEIS in letzter and ERKLAER_HINWEIS in letzter and SUCH_HINWEIS not in letzter and "now allows changes" not in letzter


def test_question_with_an_attachment_is_a_question_and_an_order_an_order(tmp_path):
    ag, _, _ = _agent(tmp_path, ["So.", "Fertig.", "Fertig.", "Fertig."], selftest=False)
    ag.run_turn("Warum steht hier 0?", _anhang())
    assert ag.toolbox.auftrag.nur_frage
    ag.run_turn("Bau das bitte so um", _anhang())
    assert not ag.toolbox.auftrag.nur_frage


def test_answer_after_corrections_is_complete():
    from kern import agent
    for vorlage in (agent.LINT_PROMPT, agent.SELFTEST_FAILS_PROMPT, agent.REVIEW_FIX_PROMPT):
        assert agent.SCHLUSS in vorlage


@pytest.mark.parametrize("text, erwartet", [
    ("Bitte starte die Anwendung, sodass ich mir das Dashboard ansehen kann", True), ("Starte die App", True),
    ("Kannst du bitte den Server starten?", True), ("Lösche die Planung und starte die Anwendung", True), ("Please start the app.", True),
    ("Starte die Anwendung nicht", False), ("Ändere die Farben. Starte die App erst, wenn ich es sage", False),
    ("Erstelle mir ein Dashboard", None), ("Beim Start der Anwendung fehlt das Logo", None), ("Die App soll automatisch starten", None),
    ("Füge „Starte die App“ als Knopf hinzu", None), ("Erkläre das\n\n[auto context]\nStarte die App", None)])
def test_user_asks_for_the_start(text, erwartet):
    from kern.ohneauftrag import verlangt_start
    assert verlangt_start(text) is erwartet
