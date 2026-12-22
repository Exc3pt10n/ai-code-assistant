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


def test_server_start_in_command_chain_is_refused(tmp_path):
    from tests.test_core import settings
    from kern.tools import Toolbox
    proj = tmp_path / "p"
    proj.mkdir()
    tb = Toolbox(proj, settings(tmp_path), lambda k, d: "ja", lambda: False)
    r = tb.t_run_command("php -S 127.0.0.1:8931 -t . >nul 2>&1 & curl http://127.0.0.1:8931/")
    assert not r.ok and "server" in r.text.lower()
    from kern.tools import SERVER_START
    assert SERVER_START.search(r"C:\php\php.exe -d x=1 -S localhost:8000") and SERVER_START.search("python -m http.server")
    assert not any(SERVER_START.search(c) for c in ("php -l a.php", "php test.php -S", 'grep "php -S" a.txt'))


def test_sql_compat_knows_date_parts():
    import sqlite3
    from kern import sqldialekt
    c = sqlite3.connect(":memory:")
    sqldialekt.register_compat(c)
    assert c.execute("select year('2026-03-05'), month('2026-03-05'), day('2026-03-05 10:00')").fetchone() == (2026, 3, 5)
