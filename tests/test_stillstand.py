"""0.30.32: Gleiche rote Tests trotz Änderungen – erst umlenken, dann anhalten (Bericht vom 26.12.2026, 22:12 Uhr)."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import stillstand  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import failing_tests  # noqa: E402
from kern.stillstand import HINWEIS_AB, STOPP_AB, Stillstand, ausgabedateien  # noqa: E402
from test_core import FakeBackend, _answer_question, _mkproj, settings  # noqa: E402

BEFEHL = 'npx mocha test/integration-fake-wallbox --exit --grep "strategy 2" > strategy2.log 2>&1'
MOCHA = """  600| 2026-12-26 21:48:13.383  - \x1b[33mwarn\x1b[39m: kecontact.0 ({n}) SyntaxError: Unexpected token 'r', "report {n}"
  633|   1 passing ({n}s)
  634|   {rot} failing
  635|{leer}
  636|   1) Adapter integration tests
  637|        User-defined tests
  638|          charges with surplus while the battery charges first:
  639|{leer}
  641|       AssertionError: {fehler}
  651|       at Context.<anonymous> (test\\integration-fake-wallbox.js:{n}:41)
"""


def zaehler(auftrag="Behebe den roten Test", umbau=False):
    return Stillstand(auftrag, umbau, Agent._test_score, failing_tests)


def ausgabe(n, rot=2, fehler="expected { type: 'ena0' } to deeply equal { ma: 11000 }"):
    return MOCHA.format(n=n, rot=rot, fehler=fehler, leer=" ")


def runde(st, i, text=None, befehl=BEFEHL):
    """Ändern, Test in eine Datei schreiben, Datei lesen – wie im Bericht."""
    st.lauf(befehl, f"$ {befehl}\n[exit code 2, {i}.7s]\n", False, f"stand{i}", False)
    vor = st.pruefen()
    st.lauf('findstr /N "passing" strategy2.log', "[exit code 0, 0.0s]\n633:  1 passing (49s)", True, f"stand{i}", False)
    st.gelesen('findstr /N "passing" strategy2.log', f"[exit code 0, 0.0s]\n633:  1 passing ({i}s)")
    st.gelesen(json.dumps({"path": "strategy2.log", "start_line": 600}), text or ausgabe(300 + i))
    return vor or st.pruefen()


def test_result_in_a_file_is_recognised():
    st = zaehler()
    folge = [runde(st, i) for i in range(1, STOPP_AB + 1)]
    assert folge.index("hinweis") == HINWEIS_AB - 1 and folge.index("stopp") == STOPP_AB - 1
    assert folge.count("hinweis") == 1 and folge.count("stopp") == 1
    f = st.fakten()
    assert (f["gut"], f["schlecht"]) == (1, 2)
    assert f["namen"] == ["charges with surplus while the battery charges first"]
    assert "expected { type: 'ena0' }" in f["zeilen"][0] and not any("SyntaxError" in z for z in f["zeilen"])


def test_progress_starts_again():
    st = zaehler()
    for i in range(1, 7):
        runde(st, i, ausgabe(i, rot=9 - i))                        # jedes Mal ein roter Test weniger
        assert len(st.gleiche()) == 1
    for i in range(7, 12):
        assert runde(st, i, ausgabe(i, 3, f"{'abcde'[i - 7]} is not a function")) is None      # jedes Mal ein anderer Fehler


def test_back_and_forth_between_two_errors_is_no_progress():
    st = zaehler()
    folge = [runde(st, i, ausgabe(i, fehler=("falsch", "undefined")[i % 2])) for i in range(1, 11)]
    assert "hinweis" in folge and "stopp" in folge


def test_worse_and_back_is_no_progress():
    st = zaehler()
    folge = [runde(st, i, ausgabe(i, rot=5 if i % 2 else 2)) for i in range(1, 14)]
    assert "stopp" in folge


def test_only_runs_after_a_change_count():
    st = zaehler()
    for _ in range(12):
        st.lauf("npm test", "[exit code 1, 2s]\n  1 passing\n  2 failing\n", False, "gleich", False)
        assert st.pruefen() is None
    assert len(st.gleiche()) == 1


def test_green_run_ends_it_but_green_build_does_not():
    st = zaehler()
    for i in range(1, 4):
        runde(st, i)
    st.lauf("npx tsc --noEmit", "[exit code 0, 2s]\n", True, "x", False)
    assert len(st.gleiche()) == 3
    st.lauf("npm test", "[exit code 0, 2s]\n  9 passing\n", True, "x", False)
    assert st.gleiche() == []


def test_hidden_exit_code_is_corrected_by_the_log():
    st = zaehler()
    for i in range(1, HINWEIS_AB + 1):
        st.lauf("npm test > t.log 2>&1 || exit 0", "[exit code 0, 2s]\n", True, f"s{i}", False)
        st.gelesen('{"path": "t.log"}', "  1| 4 passing (2s)\n  2| 1 failing\n")
        p = st.pruefen()
    assert p == "hinweis"


def test_failures_from_before_a_refactoring_do_not_stop_it():
    st = zaehler("Refactoring von main.js", umbau=True)
    alt = "[exit code 1, 2s]\nFAILED tests/test_a.py::test_alt - AssertionError: 1\n1 failed, 9 passed in 2.1s\n"
    st.lauf("python -m pytest -q", alt, False, "0", True)
    for i in range(20):
        st.lauf("python -m pytest -q", alt, False, f"s{i}", False)
        assert st.pruefen() is None


def test_fixing_an_old_failure_does_count():
    st = zaehler("Behebe test_alt")
    alt = "[exit code 1, 2s]\nFAILED tests/test_a.py::test_alt - AssertionError: 1\n1 failed, 9 passed in 2.1s\n"
    st.lauf("python -m pytest -q", alt, False, "0", True)
    folge = []
    for i in range(1, STOPP_AB):
        st.lauf("python -m pytest -q", alt, False, f"s{i}", False)
        folge.append(st.pruefen())
    assert folge[-1] == "stopp"


@pytest.mark.parametrize("befehl,erwartet", [
    (BEFEHL, 'npx mocha test/integration-fake-wallbox --exit --grep "strategy 2"'),
    ("npm run test:integration:fake 2>&1 | tail -60", "npm run test:integration:fake"),
    ("cd app && python -m pytest -q > log.txt", "python -m pytest -q"),
    ("dotnet test", "dotnet test"), ("go test ./...", "go test ./..."), ("npm run build", "npm run build"),
    ('findstr /N "failing" test.log', None), ("git diff test/a.test.js", None), ("type test\\a.js", None),
    ("npm install mocha", None), ('node -e "require(\'./test/a\')"', None), ("npx eslint test/", None),
    ("python -c \"\nimport test_a\nprint(test_a.x)\"", None), ("node --check main.test.js", None), ("node server.js", None),
    ("python _selbsttest.py", None),
])
def test_which_commands_are_test_runs(befehl, erwartet):
    assert stillstand.testbefehl(befehl) == erwartet


def test_output_files():
    assert ausgabedateien(BEFEHL) == ["strategy2.log"]
    assert ausgabedateien('npm test > "aus gabe\\t.log" 2>&1') == ["t.log"]
    assert ausgabedateien("npm test 2>&1 | tee -a out.txt") == ["out.txt"]
    assert ausgabedateien("npm test > nul 2>&1") == ausgabedateien("npm test 2>&1") == []


# ---------- im Auftrag

def auftrag(tmp_path, runden, *ende, vorweg=(), antwort=None, unbeaufsichtigt=False):
    p = _mkproj(tmp_path / "p", {"rechnen.py": "def f(x):\n    return 0\n",
                                 "test_rechnen.py": "from rechnen import f\n\ndef test_f():\n    assert f(2) == 4\n"})
    script = list(vorweg)
    for i in range(1, runden + 1):
        script += [("write_file", {"path": "rechnen.py", "content": f"def f(x):\n    return 0  # Versuch {i}\n"}),
                   ("run_command", {"command": "python -m pytest -q test_rechnen.py > lauf.log 2>&1"}),
                   ("read_file", {"path": "lauf.log"})]
    events = []
    be = FakeBackend(script + list(ende))
    st = settings(tmp_path, permission_mode="alles", selftest=False, lint=False)
    st.values["unattended"] = unbeaufsichtigt          # nur im Speicher, wie bei Nachtschicht und -p
    ag = Agent(p, be, st, events.append)
    th = threading.Thread(target=ag.run_turn, args=("Der Test test_f schlägt fehl. Behebe f in rechnen.py.",), daemon=True)
    th.start()
    if antwort:
        _answer_question(ag, events, antwort)
    th.join(60)
    assert not th.is_alive()
    return ag, events, be


def texte(events, art="notice"):
    return [e["text"] for e in events if e["type"] == art]


def test_task_stops_with_summary_and_question(tmp_path):
    ag, ev, be = auftrag(tmp_path, STOPP_AB, "Versucht: nur Kommentare. Rot: test_f. Vermutung: Formel fehlt.")
    assert ev[-1]["type"] == "turn_end" and ev[-1]["error"] is None, ev[-1]
    assert not be.script                                           # nach der Zusammenfassung kein weiterer Aufruf
    assert be.seen[-1][1] is None                                  # dafür gibt es keine Werkzeuge mehr
    user = [m["content"] for m in ag.history if m["role"] == "user"]
    assert sum("ended with the same failures, although" in u for u in user) == 1
    assert "test_f" in next(u for u in user if "although" in u) and "Do not change expected values" in "".join(user)
    assert any("hält an" in t for t in texte(ev))
    assert not any("Schreib „weiter“" in t for t in texte(ev))
    wahl = [e for e in ev if e["type"] == "choices"]
    assert len(wahl) == 1 and "kommt nicht weiter" in wahl[0]["question"]
    assert ev[-1]["result"]["ok"] is False and ag._circle_stop
    assert ag.history[-1]["content"].startswith("Versucht:")


def test_question_comes_even_after_an_earlier_one(tmp_path):
    vorweg = [("ask_user", {"question": "Welche Formel?", "options": ["Doppelt", "Quadrat"]})]
    _, ev, _ = auftrag(tmp_path, STOPP_AB, "Zusammenfassung.", vorweg=vorweg, antwort=json.dumps(["Doppelt"]))
    assert any("kommt nicht weiter" in e["question"] for e in ev if e["type"] == "choices")


def test_app_writes_the_summary_if_the_model_does_not(tmp_path):
    ag, ev, _ = auftrag(tmp_path, STOPP_AB, "")
    assert ev[-1]["error"] is None
    assert "Ich habe angehalten" in ag.history[-1]["content"] and "test_f" in ag.history[-1]["content"]


def test_unattended_ends_without_question(tmp_path):
    ag, ev, _ = auftrag(tmp_path, STOPP_AB, "Zusammenfassung.", unbeaufsichtigt=True)
    assert ag._circle_stop and not any(e["type"] == "choices" for e in ev)
    assert ag.history[-1]["content"] == "Zusammenfassung."


def test_solution_after_the_hint_finishes_normally(tmp_path):
    ag, ev, _ = auftrag(tmp_path, HINWEIS_AB + 1,
                        ("write_file", {"path": "rechnen.py", "content": "def f(x):\n    return 2 * x\n"}),
                        ("run_command", {"command": "python -m pytest -q"}), "Fertig, f verdoppelt jetzt.")
    assert ev[-1]["error"] is None and ev[-1]["result"]["ok"] is True, ev[-1]
    assert not ag._circle_stop and not any("hält an" in t for t in texte(ev))
