"""Frage oder Auftrag? Gesehen 27.12.2026: „Der Bericht zeigt falsche Summen, bitte korrigieren.“ galt als Bitte um einen
Bericht, „Kannst du mir sagen, wo …“ als Auftrag, und „Führe die Tests aus.“ als Auftrag, den Code zu ändern."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import absicht, ohneauftrag  # noqa: E402
from kern.agent import is_report_request, only_asks  # noqa: E402
from test_modellprofile import CLOUD, KLEIN, agent, notizen, ollama  # noqa: E402,F401

SAETZE = json.loads((Path(__file__).parent / "data" / "absicht.json").read_text(encoding="utf-8"))
FALSCH = ("edit_file", {"path": "rechnen.py", "old_text": "return a - b", "new_text": "return a + b"})


def nur_antwort(t):
    return bool(is_report_request(t) or ohneauftrag.nur_suchen(t) or only_asks(t) or ohneauftrag.kein_auftrag(t)
                or ohneauftrag.nicht_verstanden(t) or absicht.nur_tests(t))


@pytest.mark.parametrize("text", SAETZE["auskunft"])
def test_question(text):
    assert nur_antwort(text)


@pytest.mark.parametrize("text", SAETZE["auftrag"])
def test_task(text):
    assert not nur_antwort(text)


def fragen(ev):
    return [e for e in ev if e["type"] == "permission"]


def antworten(a, ev, antwort):
    """Beantwortet Rückfragen wie ein Nutzer."""
    alt = a.emit

    def emit(e):
        alt(e)
        if e["type"] == "permission":
            a.answer_permission(e["id"], antwort)
    a.emit = emit


def test_task_with_the_word_report_is_done(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, KLEIN)
    ollama.skript = [("read_file", {"path": "rechnen.py"}), FALSCH, "Korrigiert."]
    a.run_turn("Der Bericht zeigt falsche Summen, bitte korrigieren.")
    assert "a + b" in (a.project.root / "rechnen.py").read_text() and not fragen(ev)


@pytest.mark.parametrize("text", ["Ich brauche einen neuen Bericht.", "I need a new report."])
def test_wish_for_a_report_is_a_task(tmp_path, ollama, text):  # noqa: F811
    """Gesehen 31.12.2026 im Projekt JSSDB: „Ich brauche einen neuen Bericht“ galt als Frage."""
    a, ev = agent(tmp_path, ollama, KLEIN)
    ollama.skript = [("write_file", {"path": "bericht.txt", "content": "Summe je Monat\n"}), "Angelegt."]
    a.run_turn(text)
    assert (a.project.root / "bericht.txt").exists() and not fragen(ev)
    assert "Do not create or change files" not in json.dumps(ollama.fragen, ensure_ascii=False)


@pytest.mark.parametrize("text", ["Kannst du mir sagen, wo die Summe berechnet wird?", "Gib mir eine Übersicht über das Projekt."])
@pytest.mark.parametrize("antwort", ["ja", "nein"])
def test_change_after_a_question_needs_a_yes(tmp_path, ollama, text, antwort):  # noqa: F811
    """Irrt sich die App bei der Einordnung, kostet das einen Klick und nicht den ganzen Auftrag."""
    a, ev = agent(tmp_path, ollama, KLEIN)
    antworten(a, ev, antwort)
    ollama.skript = [("read_file", {"path": "rechnen.py"}), FALSCH, "In rechnen.py."]
    a.run_turn(text)
    assert len(fragen(ev)) == 1 and fragen(ev)[0]["anlass"]
    assert ("a + b" in (a.project.root / "rechnen.py").read_text()) is (antwort == "ja")


@pytest.mark.parametrize("text", ["Führe die Tests aus.", "Run the tests."])
def test_running_the_tests_is_no_order_to_fix(tmp_path, ollama, text):  # noqa: F811
    a, ev = agent(tmp_path, ollama, KLEIN)
    ollama.skript = ["Ein Test ist rot: test_summe. Soll ich ihn beheben?"]
    a.run_turn(text)
    raus = json.dumps(ollama.fragen, ensure_ascii=False)
    assert len(ollama.fragen) == 1 and "test_summe" in raus
    assert "Fix the program code" not in raus and "fix it now" not in raus and "Do not change files" in raus


GRUEN_ROT = {"README.md": "Hallo\n", "rechnen.py": "def summe(a, b):\n    return a - b\n\n\ndef mal(a, b):\n    return a * b\n",
             "test_rechnen.py": "from rechnen import mal, summe\n\n\ndef test_summe():\n    assert summe(2, 3) == 5\n\n\n"
                                "def test_mal():\n    assert mal(2, 3) == 6\n"}


def test_tests_that_were_red_before_are_not_blamed_on_the_change(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, KLEIN, GRUEN_ROT)
    ollama.skript = [("read_file", {"path": "README.md"}), ("edit_file", {"path": "README.md", "old_text": "Hallo", "new_text": "Servus"}),
                     "Geändert.", "Geändert. test_summe war schon vorher rot."]
    a.run_turn("Ersetze in README.md Hallo durch Servus.")
    raus = json.dumps(ollama.fragen, ensure_ascii=False)
    assert "already failed BEFORE your change" in raus and "Fix the program code" not in raus
    assert [n for n in notizen(ev) if "schon vor der Änderung" in n and "test_summe" in n]


def test_own_mistake_next_to_an_old_one(tmp_path, ollama):  # noqa: F811
    a, _ = agent(tmp_path, ollama, KLEIN, GRUEN_ROT)
    ollama.skript = [("read_file", {"path": "rechnen.py"}), ("edit_file", {"path": "rechnen.py", "old_text": "return a * b", "new_text": "return a ** b"}),
                     "Geändert.", "Fertig."]
    a.run_turn("Ersetze in rechnen.py das Malzeichen durch zwei Malzeichen.")
    m = next(m["content"] for f in ollama.fragen for m in f["messages"] if "FAIL after your change" in str(m.get("content")))
    vorher = m.split("Real output")[0]
    assert "test_summe" in vorher and "test_mal" not in vorher and "Fix the program code" in m


def test_hello_offers_no_implementation(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, CLOUD)
    ollama.skript = ["Hallo! Wie kann ich dir helfen?"]
    a.run_turn("Hallo")
    assert not [e for e in ev if e["type"] == "choices"]
