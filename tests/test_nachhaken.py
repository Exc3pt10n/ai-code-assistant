"""Bericht vom 25.12.2026: Nachhaken nach übersprungener Rückfrage löschte Zweige; „Findings aus dem Review“ galt als Frage."""
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import guard, sprache  # noqa: E402
from kern.agent import Agent, is_git_cleanup, is_report_request, only_asks  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, _answer_question, settings  # noqa: E402

FRAGE = ("ask_user", {"question": "Welche löschen?", "options": ["Keine", "Alle"]})


def _lauf(tmp_path, skript, text, antwort=None):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    be, events = FakeBackend(skript), []
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles"), events.append)
    th = threading.Thread(target=ag.run_turn, args=(text,), daemon=True)
    th.start()
    if antwort:
        _answer_question(ag, events, antwort)
    th.join(60)
    assert not th.is_alive()
    return [m["content"] for m in ag.history if m["role"] == "user" and "You have not changed any file" in m["content"]], ag


def test_skipped_question_is_not_followed_by_a_push_to_act(tmp_path):
    hinweise, ag = _lauf(tmp_path, [FRAGE, "Ich ändere nichts.", "zu viel"], "Entferne alte Einträge", "skip")
    assert hinweise == [] and ag.backend.script == ["zu viel"]
    assert any("No answer is not a yes" in m["content"] for m in ag.history if m["role"] == "tool")


def test_answered_question_leaves_room_for_a_no(tmp_path):
    hinweise, _ = _lauf(tmp_path, [FRAGE, "Gut, keine.", "Fertig."], "Entferne alte Einträge", json.dumps(["Keine"]))
    assert len(hinweise) == 1 and "decided against it" in hinweise[0] and "does not approve" in hinweise[0]


def test_branch_cleanup_needs_no_file_change(tmp_path):
    hinweise, _ = _lauf(tmp_path, ["Alle Zweige werden noch gebraucht.", "zu viel"],
                        "Sind überflüssige Branches vorhanden? Kannst du die bitte löschen")
    assert hinweise == []


def test_reminder_is_not_an_approval(tmp_path):
    hinweise, _ = _lauf(tmp_path, ["So ginge es.", "Fertig."], "Ändere x in a.py")
    assert len(hinweise) == 1 and "does not approve" in hinweise[0]


@pytest.mark.parametrize("text, ja", [
    ("Lösche alle Feature-Branches", True), ("Delete the merged branches", True),
    ("Lösche den Branch und behebe den Fehler", False), ("Entferne den else-Zweig in main.js", False),
    ("Entferne den toten Branch im Code", False), ("Lösche die alten Dateien", False), ("Welche Branches gibt es", False)])
def test_git_cleanup(text, ja):
    assert is_git_cleanup(text) == ja


@pytest.mark.parametrize("text", [
    "Bitte behebe die Findings aus dem Review.", "Kannst du die Funde aus dem Bericht beheben?",
    "Setze die Vorschläge aus dem Review um", "Fix the findings from the review", "Review den Code und behebe die Fehler",
    "Please address the review comments"])
def test_fixing_review_findings_is_a_change_request(text):
    assert not is_report_request(text)


@pytest.mark.parametrize("text", [
    "Wie behebe ich die Findings aus dem Review?", "Erkläre die Findings aus dem Review",
    "Mach ein Review und liste die Fehler auf", "Gib mir eine Übersicht, welche Fehler zu beheben sind",
    "Behebe die Findings aus dem Review noch nicht, erkläre sie nur", "Review the code and list the issues"])
def test_questions_about_findings_stay_questions(text):
    assert is_report_request(text)


@pytest.mark.parametrize("befehl, loescht", [
    ("git push origin --delete a b", True), ("git push -d origin a", True), ("git push origin :a", True),
    ("git -C . push origin --delete a", True), ("cd x && git push --prune origin", True),
    ("git push -u origin fix/delete-me", False), ("git push origin a:b", False), ("git push", False)])
def test_confirmation_says_when_a_push_deletes(tmp_path, befehl, loescht):
    stufe, grund = guard.check(befehl, tmp_path)
    assert stufe == "ask" and (grund == sprache.t("löscht Zweige oder Tags auf GitHub")) == loescht


# ---------- Bild vom 25.12.2026: „Ja. Geprüft: …“, danach pushte das Modell ungefragt; „Jetzt umsetzen“ nach „Erledigt“ ----------
@pytest.mark.parametrize("text", [
    "Wird die behind-Meldung entfernt, wenn der PR gemergt ist?", "Does the merge update master?",
    "Wird master dann aktualisiert und die Meldung entfernt? Ich meine die auf GitHub."])
def test_answered_question_is_the_end(tmp_path, text):
    hinweise, ag = _lauf(tmp_path, ["Ja. Geprüft: master ist danach aktuell.", "zu viel"], text)
    assert hinweise == [] and ag.backend.script == ["zu viel"] and not ag._stalled


@pytest.mark.parametrize("text, ja", [
    ("Kannst du x in a.py ändern?", False), ("Could you fix the bug?", False), ("Behebst du den Fehler?", False),
    ("Änderst du bitte x?", False), ("Warum ist x leer? Behebe das.", False), ("Lösche den Branch", False),
    ("Hast du den Fehler behoben?", True), ("Muss ich das noch ändern?", True)])
def test_only_asks(text, ja):
    assert only_asks(text) == ja


def _git(ordner, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=ordner, check=True, capture_output=True)


def test_finished_git_task_offers_no_implement_buttons(tmp_path):
    ev = []
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "a")
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("run_command", {"command": "git tag v1"}), "Erledigt: Stand markiert.", "zu viel"])
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles"), ev.append)
    ag.run_turn("Update den Stand mit einem Tag v1")
    assert be.script == ["zu viel"] and not any(e["type"] == "choices" for e in ev)


def test_described_only_still_offers_the_buttons(tmp_path):
    _, ag = _lauf(tmp_path, ["So ginge es.", "Man müsste x ändern."], "Ändere x in a.py")
    assert ag._stalled


@pytest.mark.parametrize("befehl, ja", [
    ("git push origin master", True), ("git -C . merge --ff-only upstream/master", True), ("git branch -d alt", True), ("git tag v1.2", True),
    ("git merge-base a b", False), ("git log --oneline", False), ("git checkout -b neu", False), ("git tag", False),
    ("git fetch upstream", False), ("git branch -a", False)])
def test_which_git_commands_finish_a_task(befehl, ja):
    assert bool(guard.GIT_ERLEDIGT.search(befehl)) == ja


# ---------- Bericht vom 25.12.2026, 14:59 Uhr: 1257 s „Werkzeugzeit“, während die Rückfrage zur Websuche offen stand ----------
def test_question_from_the_report_is_only_a_question():
    assert only_asks("Wenn wir jetzt per PR von dem Refactor Branch auf den Master von unserem Fork gehen, ist der dann wieder synchron?")


def test_waiting_for_the_user_is_not_tool_time(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    events, dann = [], []

    def emit(e):
        events.append(e)
        if e["type"] == "permission":
            threading.Timer(0.8, lambda: dann.append(ag.answer_permission(e["id"], "skip"))).start()
    ag = Agent(p, FakeBackend([FRAGE, "Ich ändere nichts."]), settings(tmp_path, permission_mode="alles"), emit)
    ag.run_turn("Entferne alte Einträge")
    s = next(e["stats"] for e in reversed(events) if e.get("stats"))
    schritt = next(e for e in events if e["type"] == "step_end")
    # tool_ms enthält auch die Sicherungspunkte (Git, unter Windows langsam), die haben mit dem Warten nichts zu tun
    assert dann == [True] and s["wait_ms"] >= 750 and s["tool_ms"] - s["checkpoint_ms"] < 500 and schritt["ms"] < 500
    assert s["total_ms"] >= s["wait_ms"] and ag.session_stats["wait_ms"] == s["wait_ms"]
