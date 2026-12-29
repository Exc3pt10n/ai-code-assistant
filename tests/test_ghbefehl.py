"""gh-Befehle: Rückfrage und Schlüssel müssen sie gleich verstehen."""
import shlex
from pathlib import Path

import pytest

from kern import gitsicher, guard
from kern.ghbefehl import gh_api_aendert, gh_befehl

LIEST = ["pr list", "pr view 7 -R o/r", "-R o/r pr list", "pr -R o/r view 7", "issue list", "run view 5 --log", "api repos/o/r/pulls", "repo view o/r"]
AENDERT = ["pr merge 7", "pr -R o/r merge 7", "-R o/r pr merge 7", "pr -R list -R o/r merge 7", "issue close 3", "release create v1", "repo delete o/r",
           "api -X DELETE repos/o/r", "api -iX DELETE repos/o/r", "api --method=PATCH repos/o/r", "api repos/o/r/issues -f title=x", "api repos/o/r --input a.json"]


def _fragt(befehl):
    return guard.check("gh " + befehl, Path.cwd())[0] == "ask"


@pytest.mark.parametrize("befehl", LIEST)
def test_reading_does_not_ask(befehl):
    assert not _fragt(befehl) and gitsicher.netzbefehl("gh " + befehl)


@pytest.mark.parametrize("befehl", AENDERT)
def test_changing_asks_and_is_not_taken_for_reading(befehl):
    assert _fragt(befehl) and (gitsicher.netzbefehl("gh " + befehl) or {}).get("art") != "lesen"


def test_words_of_the_command():
    assert gh_befehl(shlex.split("pr -R list -R o/r merge 7")) == ("pr", "merge", True)
    assert gh_befehl(["pr", "--unbekannt", "list"])[2] is False
    assert not gh_api_aendert(["repos/o/r", "--jq", ".name"])
