"""Zweignamen: neutral, nie Text aus dem Auftrag."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kern.zweigname import DING, EIGENSCHAFT, THEMEN, neu, thema  # noqa: E402


def test_names_never_contain_text_from_the_task():
    erlaubt = {*EIGENSCHAFT, *DING, *(t for t, _ in THEMEN)}
    assert len(set(EIGENSCHAFT)) * len(set(DING)) >= 200
    for text in ("Erika Muster: Logo tauschen", "im Januar fällig", "../../x; rm -rf ~", "", "ä" * 500):
        n = neu(text)
        assert re.fullmatch(r"[a-z-]{5,40}", n) and set(n.split("-")) <= erlaubt, n


@pytest.mark.parametrize("text, soll", [
    ("Bitte führe ein Code Refactoring durch.", "refactoring"), ("Behebe den Fehler in der Anmeldung", "fix"),
    ("Behebe nur diesen Typfehler TS2769", "types"), ("Schreib Tests für lib/a.js", "tests"), ("README ergänzen", "docs"),
    ("Mach die Abfrage schneller", "performance"), ("Setze x auf 2", ""), ("den neuesten Stand prüfen", ""),
    ("Fix the crash on startup", "fix"), ("Add a dark mode", "feature"), ("Make the query faster", "performance"),
    ("Set x to 2", "")])
def test_topic(text, soll):
    assert thema(text) == soll
    assert neu(text).count("-") == (2 if soll else 1) and neu(text).endswith(soll)


def test_names_are_free_and_vary():
    vergeben = set()
    for _ in range(len(EIGENSCHAFT) * len(DING) + 5):          # auch wenn alle Paare vergeben sind
        n = neu("Refactoring", vergeben.__contains__)
        assert n not in vergeben
        vergeben.add(n)
    assert len({neu() for _ in range(40)}) > 10


def test_git_accepts_the_names():
    assert subprocess.run(["git", "check-ref-format", "--branch", "ai/" + neu("Fehler beheben")], capture_output=True).returncode == 0
