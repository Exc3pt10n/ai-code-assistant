"""Zweignamen mit versteckter Signatur: nie der Name selbst, nie Text aus dem Auftrag."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kern.zweigname import ANSPIELUNG, NIE, THEMEN, WEICH, neu, thema  # noqa: E402


def test_the_name_itself_never_appears():
    enden = [""] + [f"-{t}" for t, _ in THEMEN]
    alle = [f"{w}-{a}{e}" for w in WEICH for a in ANSPIELUNG for e in enden]
    assert len(set(alle)) == len(alle) and len(WEICH) * len(ANSPIELUNG) >= 200
    for n in alle:
        assert re.fullmatch(r"[a-z]+-[a-z]+(-[a-z]+)?", n) and not NIE.search(n) and not NIE.search(n.replace("-", "")), n
    for text in ("Sebastian Jansen: JanSeSoft-Logo tauschen", "im Januar fällig", "../../x; rm -rf ~", "", "ä" * 500):
        assert not NIE.search(neu(text)) and re.fullmatch(r"[a-z-]{5,40}", neu(text))


@pytest.mark.parametrize("text, soll", [
    ("Bitte führe ein Code Refactoring durch.", "refactoring"), ("Behebe den Fehler in der Anmeldung", "fehler"),
    ("Behebe nur diesen Typfehler TS2769", "typen"), ("Schreib Tests für lib/a.js", "tests"), ("README ergänzen", "doku"),
    ("Mach die Abfrage schneller", "tempo"), ("Setze x auf 2", ""), ("den neuesten Stand prüfen", "")])
def test_topic(text, soll):
    assert thema(text) == soll
    assert neu(text).count("-") == (2 if soll else 1) and neu(text).endswith(soll)


def test_names_are_free_and_vary():
    vergeben = set()
    for _ in range(len(WEICH) * len(ANSPIELUNG) + 5):          # auch wenn alle Paare vergeben sind
        n = neu("Refactoring", vergeben.__contains__)
        assert n not in vergeben
        vergeben.add(n)
    assert len({neu() for _ in range(40)}) > 10


def test_git_accepts_the_names():
    assert subprocess.run(["git", "check-ref-format", "--branch", "ai/" + neu("Fehler beheben")], capture_output=True).returncode == 0
