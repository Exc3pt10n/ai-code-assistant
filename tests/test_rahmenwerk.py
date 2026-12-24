"""Befunde aus dem Vergleich vom 24.12.2026: PHP-Projekte, die nur in einem Rahmenwerk (WordPress) laufen."""
import shutil
import subprocess

import pytest

from kern import selbsttest, sprachserver
from kern.agent import Agent
from kern.project import Project
from test_core import FakeBackend, settings

KLASSE = """<?php
namespace Muster;

defined( 'ABSPATH' ) || exit;

final class Filter {
	public function register(): void { \\add_filter( 'daten', array( $this, 'daten' ) ); }
	public function daten( $d ) { return $d + 1; }
}
"""


def test_wordpress_project_is_recognised(tmp_path):
    (tmp_path / "a.php").write_text("<?php\nfunction f() { return 1; }\n")
    assert not sprachserver.ist_wordpress(tmp_path)
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "x.php").write_text("<?php add_action('init', 'x');\n")
    assert not sprachserver.ist_wordpress(tmp_path)                 # fremder Code zählt nicht
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "Filter.php").write_text(KLASSE)
    assert sprachserver.ist_wordpress(tmp_path)


@pytest.mark.parametrize("sperre", ["defined( 'ABSPATH' ) || exit;", "defined('ABSPATH') or die('nein');",
                                    "if ( ! defined( 'ABSPATH' ) ) {\n\texit;\n}", "if (!defined('ABSPATH')) return;",
                                    "\\defined( \"ABSPATH\" ) || exit;"])
def test_guarded_file_is_not_treated_as_a_page(tmp_path, sperre):
    (tmp_path / "Filter.php").write_text(KLASSE.replace("defined( 'ABSPATH' ) || exit;", sperre))
    _name, text, note = selbsttest.scaffold("php", tmp_path, ["Filter.php"])
    assert "define('ABSPATH'" in text and "abrufen(" not in note and "stand-ins" in note
    assert "require_once __DIR__ . '/Filter.php'" not in text       # erst nach den Platzhaltern laden


def test_file_that_only_asks_for_a_constant_stays_a_normal_file(tmp_path):
    (tmp_path / "r.php").write_text("<?php\nfunction f() {\n  return defined('X') ? 1 : 2;\n}\n")
    _name, text, _note = selbsttest.scaffold("php", tmp_path, ["r.php"])
    assert "define('X'" not in text and "/r.php'" in text


@pytest.mark.skipif(not shutil.which("php"), reason="php nicht installiert")
def test_guarded_class_runs_in_the_frame(tmp_path):
    (tmp_path / "Filter.php").write_text(KLASSE)
    name, text, _note = selbsttest.scaffold("php", tmp_path, ["Filter.php"])
    pruefungen = ("function add_filter($n, $f) { $GLOBALS['f'][$n] = $f; }\nrequire_once __DIR__ . '/Filter.php';\n"
                  "(new Muster\\Filter)->register();\npruefe('Rückgabe', fn() => $GLOBALS['f']['daten'](1) === 2);\n")
    (tmp_path / name).write_text(text.replace(selbsttest.MARK["php"], pruefungen), encoding="utf-8")
    r = subprocess.run(["php", name], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and "OK    Rückgabe" in r.stdout, r.stdout + r.stderr


@pytest.mark.parametrize("inhalt", ["SECHS = 6\n", "# Werte für _selbsttest.py\nSECHS = 6\n"])
def test_helper_file_is_removed_and_never_run_instead_of_the_self_test(tmp_path, inhalt):
    p = tmp_path / "p"
    p.mkdir()
    (p / "rechnen.py").write_text("def f(x):\n    return x\n")
    proj = Project(str(p))
    proj.refresh()
    be = FakeBackend([
        ("edit_file", {"path": "rechnen.py", "old_text": "return x", "new_text": "return 2 * x"}),
        "Fertig.",
        ("edit_file", {"path": "_selbsttest.py", "old_text": selbsttest.MARK["py"], "new_text":
                       "import _selbsttest_werte\npruefe('R1', lambda: rechnen.f(3) == _selbsttest_werte.SECHS)"}),
        ("write_file", {"path": "_selbsttest_werte.py", "content": inhalt}),
        "Geprüft.",
    ] + ["Fertig."] * 4)
    events = []
    ag = Agent(proj, be, settings(tmp_path, permission_mode="alles", selftest=True, selftest_frame=True), events.append)
    ag.run_turn("Ändere f in rechnen.py: f gibt das Doppelte zurück.")
    assert any("must start with _selbsttest_" in str(m.get("content")) for m in ag.history)
    assert ag._haupt_selbsttest() == "_selbsttest.py"
    assert ("selftest", True) in [(e["kind"], e["ok"]) for e in events if e["type"] == "verified"]
    assert ag._selftest_cmd.endswith('_selbsttest.py"')
    assert sorted(f.name for f in p.iterdir() if f.is_file()) == ["rechnen.py"]
