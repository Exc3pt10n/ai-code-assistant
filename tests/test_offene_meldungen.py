"""Verläufe mit echten kleinen Modellen vom 27.12.2026: Meldungen der Prüfung blieben liegen, und das Modell nannte den Code „korrekt“."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint  # noqa: E402
from kern.plugins.sap import sqlscript  # noqa: E402
from kern.agent import Agent, is_report_request  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, _mkproj, settings  # noqa: E402

KOPF = "PROCEDURE P (IN IV_A INTEGER, OUT EV_S INTEGER)\nLANGUAGE SQLSCRIPT\nSQL SECURITY INVOKER\nREADS SQL DATA AS\nBEGIN\n"
GUT = KOPF + "  SELECT COUNT(*) INTO ev_s FROM KUNDEN WHERE ID > :iv_a;\nEND\n"
ALT = KOPF + "  SELECT SUM(ISNULL(WERT, 0)) INTO ev_s FROM KUNDEN WHERE ID > :iv_a;\nEND\n"
NAME = "db/src/p.hdbprocedure"


def _lauf(tmp_path, dateien, schritte, text):
    p = _mkproj(tmp_path / "p", dateien)
    ev = []
    be = FakeBackend(list(schritte) + ["Fertig."] * 6)
    ag = Agent(p, be, settings(tmp_path, permission_mode="alles", selftest=False, lint=True, rule_review=False), ev.append)
    ag.run_turn(text)
    return ag, [e["text"] for e in ev if e["type"] == "notice"], [str(m["content"]) for m in ag.history if m["role"] == "user"]


def _pruefer(monkeypatch, meldungen):
    monkeypatch.setattr(lint, "check", lambda root, changes, **kw: (["ruff"], [lint.Issue("ruff", "a.py", 1, "F821", m) for m in meldungen()]))


AENDERN = ("edit_file", {"path": "a.py", "old_text": "w = 0", "new_text": "w = x"})


def test_answer_without_a_fix_is_sent_back_once_more(tmp_path, monkeypatch):
    _pruefer(monkeypatch, lambda: ["x is not defined"])
    _ag, notes, fragen = _lauf(tmp_path, {"a.py": "w = 0\n"}, [AENDERN], "Ändere a.py: w soll x sein")
    gefragt = [f for f in fragen if "introduced these problems" in f]
    assert [("changed nothing" in f) for f in gefragt] == [False, True]        # zwei Runden, die zweite sagt es deutlich
    meldungen = [n for n in notes if n.startswith("Linter")]
    assert ["bessert nach" in n for n in meldungen] == [True, True, False]
    assert "noch offen" in meldungen[-1]                                       # am Ende steht nicht mehr „bessert nach“


def test_fixed_problem_is_not_asked_again(tmp_path, monkeypatch):
    antworten = [["x is not defined"], []]
    _pruefer(monkeypatch, lambda: antworten.pop(0) if antworten else [])
    _ag, notes, fragen = _lauf(tmp_path, {"a.py": "w = 0\n"}, [
        AENDERN, "Fertig.", ("edit_file", {"path": "a.py", "old_text": "w = x", "new_text": "w = 1"})], "Ändere a.py: w soll x sein")
    assert len([f for f in fragen if "introduced these problems" in f]) == 1
    assert "keine neuen Probleme" in [n for n in notes if n.startswith("Linter")][-1]


def test_old_sqlscript_errors_are_named_once(tmp_path):
    schritt = ("edit_file", {"path": NAME, "old_text": "ID > :iv_a", "new_text": "ID >= :iv_a"})
    _ag, notes, fragen = _lauf(tmp_path, {NAME: ALT}, [schritt], f"Behebe alle Fehler in {NAME}")
    alt = [f for f in fragen if "BEFORE your change" in f]
    assert len(alt) == 1 and "ISNULL" in alt[0]
    assert any("Fehler von vorher" in n for n in notes)


def test_old_errors_only_for_sqlscript(tmp_path):
    assert lint.vorher_schon({NAME: (ALT, ALT + "\n")})
    assert not lint.vorher_schon({NAME: (GUT, GUT + "\n")})
    assert not lint.vorher_schon({NAME: (None, ALT)})                 # neue Datei: das nennt schon check
    assert not lint.vorher_schon({"a.py": ("x = (\n", "y = (\n")})


@pytest.mark.parametrize("art", ["PROCEDURE", "FUNCTION"])
def test_end_procedure_is_named_clearly(art):
    funde = [m for _z, m in sqlscript.pruefe("CREATE " + GUT.rstrip() + f" {art};\n")]
    assert funde == [f"END {art} gibt es in SQLScript nicht. Der Block endet nur mit END"]
    assert not sqlscript.pruefe("CREATE " + GUT.rstrip() + ";\nCREATE " + GUT.replace(" P ", " Q "))


def test_line_numbers_in_edit_file_do_no_harm(tmp_path):
    tb = Toolbox(_mkproj(tmp_path / "p", {"a.py": "w = 0\n"}), settings(tmp_path, permission_mode="alles"), lambda *a, **k: "ja", lambda: False)
    r = tb.run("edit_file", {"path": "a.py", "start_line": 1, "end_line": 1, "old_text": "w = 0", "new_text": "w = 1"})
    assert r.ok, r.text
    r = tb.run("edit_file", {"path": "a.py", "old_text": "w = 1", "new_text": "w = 2", "farbe": "rot"})
    assert not r.ok and "Allowed: path, old_text, new_text" in r.text and "Leave out: farbe" in r.text


def test_repeated_calls_are_not_called_zero_steps(tmp_path):
    lesen = ("read_file", {"path": "a.py"})
    _ag, notes, _f = _lauf(tmp_path, {"a.py": "w = 0\n"}, [lesen] * 40, "Ändere a.py: w soll 1 sein")
    assert not any("letzten 0 Schritten" in n for n in notes), notes


def test_berichtige_is_not_a_report(tmp_path):
    """„Finde und berichtige sie alle“: Das Wort „Bericht“ steckt darin, das Modell beschrieb die Fehler nur und durfte aufhören."""
    analyse = "Ich habe die Dateien geprüft. " + "In a.py steht ein falscher Wert, der berichtigt werden muss. " * 10 + "Soll ich das korrigieren?"
    ag, notes, _f = _lauf(tmp_path, {"a.py": "w = 0\n"}, [analyse, ("edit_file", {"path": "a.py", "old_text": "w = 0", "new_text": "w = 1"})],
                          "In a.py steht ein falscher Wert. Finde und berichtige ihn.")
    assert any("Noch nichts geändert" in n for n in notes), notes
    assert (ag.project.root / "a.py").read_text(encoding="utf-8") == "w = 1\n"
    assert not is_report_request("Berichtige den Fehler in shop.py.") and is_report_request("Schreib mir einen Bericht über das Projekt.")


def test_question_in_circles_is_asked_for_the_answer(tmp_path):
    """Ein 4B-Modell las bei einer Frage immer wieder dieselben Zeilen und wurde um „den ersten kleinen Schritt“ gebeten."""
    lesen = ("read_file", {"path": "a.py"})
    ag, notes, _f = _lauf(tmp_path, {"a.py": "w = 0\n"}, [lesen] * 6 + ["w ist 0."], "Was steht in a.py?")
    assert any("mit dem bisher Gefundenen" in n for n in notes) and not any("ersten kleinen Schritt" in n for n in notes), notes
    assert ag.history[-1]["content"].startswith("w ist 0")
