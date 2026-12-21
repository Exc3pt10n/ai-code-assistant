"""0.17.2: „Schau nach, ob …“ ist ein Prüfauftrag; Suche mit „a|b“ findet beides."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kern.agent import is_report_request  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402


def test_check_only_requests_are_reports():
    for t in ["Bitte schau nach, ob es Logikfehler in dem Adapter gibt.", "Prüfe, ob es Fehler gibt",
              "Gibt es Bugs in main.js?", "Check if there are race conditions", "Untersuche, ob das sicher ist"]:
        assert is_report_request(t), t
    for t in ["Finde Logikfehler und behebe sie", "Schau nach, ob die Tests laufen, und repariere sie",
              "Prüfe ob x geht und füge einen Test hinzu", "Behebe den Fehler in f"]:
        assert not is_report_request(t), t


def _tb(tmp_path):
    (tmp_path / "main.js").write_text("let maxGridPowerActive = false;\nlet maxAmperageActive = false;\n"
                                      "a | b;\nfoo(1);\n", encoding="utf-8")
    p = Project(tmp_path)
    p.refresh()
    return Toolbox(p, settings(tmp_path), lambda k, d: "ja", lambda: False)


def test_search_treats_alternatives_as_regex(tmp_path):
    tb = _tb(tmp_path)
    r = tb.run("search", {"pattern": "maxGridPowerActive|maxAmperageActive"})
    assert "main.js:1" in r.text and "main.js:2" in r.text and "regular expression" in r.text
    r = tb.run("search", {"pattern": "foo\\("})
    assert "main.js:4" in r.text
    r = tb.run("search", {"pattern": "a | b"})            # „ | “ mit Leerzeichen: trotzdem gefunden
    assert "main.js:3" in r.text
    r = tb.run("search", {"pattern": "gibtsnicht|auchnicht"})
    assert "No matches" in r.text and "regular expression" in r.text
