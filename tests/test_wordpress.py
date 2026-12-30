"""WordPress-Plugin (kern/plugins/wordpress): Erkennen, Prüfungen, Prüflauf. Der Test mit echtem Container lädt WordPress und läuft nur
mit KERN_LINUX_ECHT=1."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, linux, plugins, webansicht  # noqa: E402
from kern.plugins.schnittstelle import Lage, lies_datei  # noqa: E402
from kern.plugins.wordpress import dateien, lauf, sicherheit, werkzeuge  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402

AN = {"linux": True, "linux_abbild": linux.ABBILD}
KOPF = """<?php
/**
 * Plugin Name: Karten
 * Description: Kleine Karten als Block.
 * Version: 1.2.0
 * Requires PHP: 7.4
 * License: GPL-2.0-or-later
 * Text Domain: karten
 */
defined( 'ABSPATH' ) || exit;
define( 'KARTEN_VERSION', '1.2.0' );
"""
LIESMICH = """=== Karten ===
Contributors: x
Requires PHP: 7.4
Stable tag: 1.2.0
License: GPL-2.0-or-later

== Changelog ==

= 1.2.0 =
* Neu
"""
WP = next(p for p in plugins.alle() if p.id == "wordpress")


def _plugin(ordner, rumpf="", liesmich=LIESMICH):
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / "karten.php").write_text(KOPF + rumpf, encoding="utf-8")
    (ordner / "readme.txt").write_text(liesmich, encoding="utf-8")
    return ordner


def _theme(ordner, extra=""):
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / "style.css").write_text(f"/*\nTheme Name: Mein Theme\nVersion: 1.0\n{extra}*/\n", encoding="utf-8")
    return ordner


def _befunde(root):
    return [t for _, _, t in dateien.befunde(root, lambda rel: lies_datei(root, rel))]


# ---------------------------------------------------------------- Erkennen
def test_finds_plugins_and_themes_in_the_usual_places(tmp_path):
    t = dateien.teile(_plugin(tmp_path / "Mein Projekt"))
    assert [(x.art, x.ordner, x.datei, x.slug) for x in t] == [("plugin", "", "karten.php", "karten")]
    site = tmp_path / "site"
    _plugin(site / "wp-content" / "plugins" / "karten-pro")
    _theme(site / "wp-content" / "themes" / "kind", "Template: twentytwentyfive\n")
    assert [(x.art, x.slug, x.pfad) for x in dateien.teile(site)] == [
        ("plugin", "karten-pro", "wp-content/plugins/karten-pro/karten.php"), ("theme", "kind", "wp-content/themes/kind/style.css")]
    assert not dateien.teile(tmp_path / "leer") and not WP.passt(tmp_path / "leer")


def test_rules_follow_the_kind_of_project(tmp_path):
    s = settings(tmp_path)
    regeln = lambda r: WP.anweisung(Lage(r, s))  # noqa: E731
    p = _plugin(tmp_path / "p")
    assert "Plugin rules" in regeln(p) and "Theme rules" not in regeln(p) and "Block rules" not in regeln(p)
    (p / "src").mkdir()
    (p / "src" / "block.json").write_text("{}", encoding="utf-8")
    assert "Block rules" in regeln(p)
    kind = _theme(tmp_path / "t", "Template: x\n")
    assert "Theme rules" in regeln(kind) and "child theme" in regeln(kind) and "Plugin rules" not in regeln(kind)
    (tmp_path / "w" / "wp-includes").mkdir(parents=True)
    (tmp_path / "w" / "wp-includes" / "version.php").write_text("<?php\n", encoding="utf-8")
    assert "Never edit wp-admin" in regeln(tmp_path / "w") and lauf.TOOL not in regeln(p)


# ---------------------------------------------------------------- Unsichere Stellen
@pytest.mark.parametrize("code, teil", [
    ("echo '<b>' . $_GET['x'] . '</b>';", "printed without escaping"),
    ("?><i><?= $_POST['x'] ?></i><?php", "printed without escaping"),
    ("$wpdb->query( \"DELETE FROM $t WHERE id = \" . $_GET['id'] );", "SQL injection"),
    ("$r = $this->wpdb->get_row( \"SELECT * FROM {$wpdb->posts} WHERE post_name = '$name'\" );", "$name is put into the SQL text"),
    ("$wpdb->get_var( $wpdb->prepare( \"SELECT 1 FROM t WHERE a LIKE '%{$such}%' AND b = %d\", 1 ) );", "$such is put into the SQL text"),
    ("$wpdb->prepare( 'SELECT 1' );", "gets no values"),
    ("register_rest_route( 'a/v1', '/b', array( 'methods' => 'GET', 'callback' => 'f' ) );", "permission_callback"),
    ("add_action( 'wp_ajax_weg', 'weg' );\nfunction weg() { delete_option( 'x' ); }", "handler for wp_ajax_weg"),
    ("add_action( 'admin_post_neu', function () { update_option( 'x', 1 ); } );", "handler for admin_post_neu"),
    ("class A { function a() { add_action( 'wp_ajax_b', [ $this, 'b' ] ); } function b() { $this->wpdb->x; update_option( 'x', 1 ); } }", "handler for wp_ajax_b"),
    ("__( $titel, 'karten' );", "translation function")])
def test_reports_unsafe_code(code, teil):
    funde = sicherheit.fehler("<?php\n" + code)
    assert len(funde) == 1 and teil in funde[0][1] and funde[0][0] == 2


@pytest.mark.parametrize("code", [
    "echo esc_html( $_GET['x'] );", "echo (int) $_GET['x'];", "// echo $_GET['x'];", "/* echo $_GET['x']; */", "echo 'echo $_GET[1]';",
    "$x = $_GET['x']; echo 'gut';", "echo $_GET['x']; // phpcs:ignore WordPress.Security",
    "$wpdb->get_results( \"SELECT * FROM {$wpdb->posts} WHERE post_type = 'page'\" );", "$wpdb->query( \"DROP TABLE IF EXISTS $tabelle\" );",
    "$wpdb->get_var( $wpdb->prepare( \"SELECT 1 FROM $t WHERE a = %s\", $_GET['a'] ) );", "$wpdb->prepare( $sql );", "$wpdb->prepare( 'SELECT %d', ...$w );",
    "register_rest_route( 'a/v1', '/b', [ 'callback' => 'f', 'permission_callback' => '__return_true' ] );", "register_rest_route( 'a/v1', '/b', $args );",
    "register_rest_route( 'a/v1', '/b', array( 'callback' => 'f', ...$mehr ) );",
    "add_action( 'wp_ajax_a', 'a' );\nfunction a() { check_ajax_referer( 'a' ); update_option( 'x', 1 ); }",
    "add_action( 'wp_ajax_a', 'a' );\nfunction a() { $this->verify_request(); update_option( 'x', 1 ); }",
    "add_action( 'wp_ajax_a', 'a' );\nfunction a() { wp_send_json( get_option( 'x' ) ); }", "add_action( 'wp_ajax_a', 'woanders' );",
    "$x->register_rest_route( 'a' );", "__( 'Titel', 'karten' );", "$t = <<<SQL\necho $_GET['x'];\nSQL;", "?>echo $_GET['x'];"])
def test_leaves_correct_code_alone(code):
    assert sicherheit.fehler("<?php\n" + code) == []


@pytest.mark.parametrize("text", ["", "kein PHP", "<?php", "<?php echo", "<?php echo 'offen", "<?php /* offen", "<?php $a = <<<X\noffen", "<?php register_rest_route(",
                                  "<?php add_action('wp_ajax_x', function() {", "<?= ?>", "\ufeff<?php ?>x<?php\r\n?>"])
def test_masks_keep_length_and_survive_unfinished_code(text):
    a, b = sicherheit.masken(text)
    assert len(a) == len(b) == len(text) and a.count("\n") == text.count("\n")
    sicherheit.fehler(text)


def test_only_new_problems_and_only_wordpress_code(tmp_path):
    root = _plugin(tmp_path / "p")
    alt = KOPF + "echo $_GET['a'];\n"
    neu = alt + "echo $_POST['b'];\n"
    namen, funde = lint.check(root, {"karten.php": (alt, neu)}, lsp=False)
    assert "WordPress-Prüfung" in namen and [f.line for f in funde if f.tool == "WordPress-Prüfung"] == [neu.count("\n")]
    assert not any(f.tool == "WordPress-Prüfung" for f in lint.check(root, {"x.php": (None, "<?php echo $_GET['a'];")}, lsp=False)[1])
    assert "WordPress-Prüfung" not in lint.check(root, {"karten.php": (alt, neu)}, lsp=False, plugins_aus=frozenset({"wordpress"}))[0]


# ---------------------------------------------------------------- Passen die Dateien zusammen?
def test_matching_files_are_fine(tmp_path):
    assert _befunde(_plugin(tmp_path / "p", "__( 'a', 'karten' );\ndefine( 'KARTEN_MIN_PHP_VERSION', '7.4' );\n")) == []


def test_reports_what_does_not_match(tmp_path):
    root = _plugin(tmp_path / "p", "__( 'a', 'karten' ); __( 'b', 'karten' ); __( 'c', 'andere' );\n",
                   LIESMICH.replace("Requires PHP: 7.4", "Requires PHP: 8.0"))
    p = root / "karten.php"
    p.write_text(p.read_text(encoding="utf-8").replace("* Version: 1.2.0", "* Version: 1.3.0"), encoding="utf-8")
    (root / "block").mkdir()
    (root / "block" / "block.json").write_text('{"name": "Karte", "render": "file:./render.php", "style": "file:./style.css"}', encoding="utf-8")
    texte = " ".join(_befunde(root))
    for teil in ("KARTEN_VERSION is 1.2.0", "Stable tag is 1.2.0", "no entry for version 1.3.0", "Requires PHP' is 8.0", "Text domain 'andere'",
                 "'Karte' is not valid", "render.php, but this file"):
        assert teil in texte
    assert "style.css" not in texte
    p.write_text("<?php\n", encoding="utf-8")
    assert _befunde(root) == []                          # kein Plugin mehr zu finden


def test_new_version_in_one_place_only_is_reported(tmp_path):
    neu = KOPF.replace("Version: 1.2.0", "Version: 1.2.1")
    funde = lint.check(_plugin(tmp_path / "p"), {"karten.php": (KOPF, neu)}, lsp=False)[1]
    assert [(f.tool, f.path) for f in funde] == [("WordPress", "karten.php"), ("WordPress", "readme.txt"), ("WordPress", "readme.txt")]


# ---------------------------------------------------------------- Prüflauf
@pytest.mark.parametrize("text, ja", [
    ("Teste das Plugin in WordPress", True), ("Kannst du es in einem echten WordPress ausprobieren?", True), ("Lass Plugin Check laufen", True),
    ("Run the plugin check please. Run it in WordPress", True), ("Baue ein Plugin für WordPress", False), ("Prüfe den Code im WordPress-Plugin", False),
    ("Warum startet es nicht in WordPress?", False), ("", False)])
def test_recognizes_the_wish(text, ja):
    assert lauf.gemeint(text) is ja


def test_tool_only_with_linux_and_a_plugin_or_theme(tmp_path):
    root, s = _plugin(tmp_path / "p"), settings(tmp_path)
    satz = "Teste das Plugin in WordPress"
    assert not plugins.specs(root, s) and "not set up" in plugins.hinweise(root, s, satz)
    s.update(**AN)
    assert [x["function"]["name"] for x in plugins.specs(root, s)] == [lauf.TOOL]
    assert "Call wordpress_run" in plugins.hinweise(root, s, satz) and lauf.TOOL in plugins.anweisungen(root, s)


def test_pages_must_be_paths():
    assert lauf.seiten(["/", "http://localhost/wp-admin/?a=1&b=2", "/"]) == ["/", "/wp-admin/?a=1&b=2"] and lauf.seiten("/x") == ["/x"]
    for boese in ("//evil.example/", "/a b", "/$(id)`", "x", "/a'b"):
        with pytest.raises(ValueError):
            lauf.seiten([boese])


def test_downloads_what_it_needs_and_picks_php(tmp_path):
    t = dateien.Teil("plugin", "", "a.php", "a", {"requires plugins": "woocommerce, x;rm -rf, a", "requires php": "8.4", "wc tested up to": "9"})
    assert lauf.abhaengig(t, set()) == (["woocommerce"], []) and lauf.php_version(t) == "8.4"
    kind = dateien.Teil("theme", "", "style.css", "kind", {"template": "eltern", "requires php": "7.4"})
    assert lauf.abhaengig(kind, set()) == ([], ["eltern"]) and lauf.php_version(kind) == "8.3"
    befehl = lauf.laden(["woocommerce"], ["eltern"])
    assert "plugin/woocommerce.latest" in befehl and "theme/eltern.latest" in befehl and lauf.stand(["woocommerce"], []) != lauf.stand([], [])


@pytest.mark.skipif(os.name == "nt", reason="läuft im Linux")
def test_commands_are_valid_and_quote_input(tmp_path):
    t = dateien.Teil("plugin", "wp-content/plugins/a b", "a.php", "a", {})
    for skript in (lauf.laden([], []), lauf.einrichten(t, "8.3"), lauf.ausprobieren(t, "8.3", ["x"], "it's $(id)", "echo 'a';"),
                   lauf.starten("8.3", 5000, ["/?a=1&b=2"]), lauf.beenden(t, "8.3")):
        assert subprocess.run(["bash", "-n", "-c", skript], capture_output=True).stderr == b"" and len(skript) < linux.BEFEHL_MAX
    assert shlex.quote("it's $(id)") in lauf.ausprobieren(t, "8.3", [], "it's $(id)", "")


def test_copy_leaves_out_what_is_not_shipped(tmp_path):
    von = _plugin(tmp_path / "von")
    for rel in (".git/x", "node_modules/a/b.js", "tests/t.php", "src/tests/u.php", "inc/a.php", "inc/notiz.log"):
        (von / rel).parent.mkdir(parents=True, exist_ok=True)
        (von / rel).write_text("x", encoding="utf-8")
    (von / ".distignore").write_text("# Kommentar\n/tests\n*.log\n", encoding="utf-8")
    nach = tmp_path / "nach"
    subprocess.run([sys.executable, "-c", lauf._KOPIE, str(von), str(nach)], check=True)
    assert sorted(p.relative_to(nach).as_posix() for p in nach.rglob("*") if p.is_file()) == ["inc/a.php", "karten.php", "readme.txt", "src/tests/u.php"]


FUNDE = 'FILE: a.php\n[{"line":3,"type":"WARNING","code":"w","message":"x"},{"line":0,"type":"ERROR","code":"e","message":"&#039;y&#039;"}]\n\ncode=0'
T = dateien.Teil("plugin", "", "a.php", "a", {})
GUT = {"aktivieren": "Success\ncode=0", "check": "Success: Checks complete. No errors found.\n\ncode=0"}
ENDE = {"protokoll": "", "weg": "Success\ncode=0"}


def test_check_without_result_is_not_a_pass():
    assert lauf.funde(GUT["check"]) == [] and len(lauf.funde(FUNDE)) == 2
    for kaputt in ("", "code=124", "irgendwas\ncode=0", 'FILE: a\n[{"line":]\ncode=0'):
        assert lauf.funde(kaputt) is None
    gut, text, kurz = lauf.bericht(T, {**GUT, "check": "code=124"}, ["/"], [(200, "/", "")], ENDE, "8.3")
    assert "did NOT finish" in text and "lief nicht durch" in kurz


@pytest.mark.parametrize("r, seiten, ende, teil", [
    ({"aktivieren": "Uncaught Error: x\ncode=255"}, [(200, "/", "")], {}, "ACTIVATION FAILED"),
    ({}, [(500, "/", "")], {}, "HTTP 500 /"),
    ({}, [], {}, "NO ANSWER /"),
    ({"code": "PHP Fatal error\ncode=255"}, [(200, "/", "")], {}, "exit code 255"),
    ({}, [(200, "/", "")], {"protokoll": "[1] PHP Fatal error:  x in /wordpress/wp-content/plugins/a/a.php"}, "PHP Fatal error"),
    ({}, [(200, "/", "")], {"weg": "Error: kaputt\ncode=1"}, "uninstalling the plugin FAILED")])
def test_problems_make_the_run_fail(r, seiten, ende, teil):
    assert lauf.bericht(T, GUT, ["/"], [(200, "/", "Titel")], ENDE, "8.3")[0]
    gut, text, _ = lauf.bericht(T, {**GUT, **r}, ["/"], seiten, {**ENDE, **ende}, "8.3")
    assert not gut and teil in text


def test_reads_pages_log_and_findings():
    s = lauf.seiten_lesen("\n@@seite 200 http://127.0.0.1:5/a?b=1\n<title>Hallo\n\n@@seite 500 http://127.0.0.1:5/c\n")
    assert s == [(200, "/a?b=1", "Hallo"), (500, "/c", "")]
    log = lauf.protokoll("[1 Dec] PHP Warning:  x in /wordpress/a.php\n[2 Dec] PHP Warning:  x in /wordpress/a.php\n[3 Dec] PHP Fatal error: y\nStack trace:\n#0 z")
    assert log == ["PHP Warning:  x in a.php  [2 times]", "PHP Fatal error: y\nStack trace:\n#0 z"]
    text = lauf.bericht(T, {**GUT, "check": FUNDE}, ["/"], [(200, "/", "")], ENDE, "8.3")[1]
    assert "1 errors, 1 warnings.\nERROR a.php e: 'y'\nWARNING a.php:3 w: x" in text
    assert lauf._code("Error: a\n#0 phar:///wordpress/wp-cli.phar/x: y()\n#1 {main}\n  thrown\ncode=1") == (1, "Error: a\n  thrown")


class _Linux:
    """Statt des Containers: feste Antworten je Skript."""
    abbild = linux.ABBILD


    def __init__(self, stand=""):
        self.rufe, self.stand = [], stand

    def befehl(self, skript, sekunden, netz, stopp):
        self.rufe.append((skript, netz))
        return 0, False, self.stand if "cat " in skript and "/stand" in skript else ""


def _kasten(tmp_path, root, antwort="ja"):
    p, fragen, s = Project(str(root)), [], settings(tmp_path)
    p.refresh()
    s.update(**{**AN, "permission_mode": "alles"})
    tb = Toolbox(p, s, lambda art, d: fragen.append(art) or antwort, lambda: False)
    tb._linux = _Linux()
    return tb, fragen


def test_no_download_without_consent(tmp_path):
    tb, fragen = _kasten(tmp_path, _plugin(tmp_path / "p"), "nein")
    r = tb.run(lauf.TOOL, {})
    assert not r.ok and "did not allow" in r.text and fragen == ["linux_netz"] and not any(n for _, n in tb._linux.rufe)


def test_project_with_several_plugins_needs_a_path(tmp_path):
    for n in ("a", "b"):
        _plugin(tmp_path / "w" / "plugins" / n)
    tb, fragen = _kasten(tmp_path, tmp_path / "w")
    r = tb.run(lauf.TOOL, {})
    assert not r.ok and "plugins/a, plugins/b" in r.text and not fragen
    assert werkzeuge._waehle(tmp_path / "w", "plugins/b/karten.php")[0].slug == "b" and werkzeuge._waehle(tmp_path / "w", "c")[0] is None
    assert "not a path" in tb.run(lauf.TOOL, {"path": "a", "pages": ["x y"]}).text


def test_passwords_of_a_website_stay_out_of_the_linux(tmp_path):
    for n in ("wp-config.php", "wp-config-sample.php"):
        (tmp_path / n).write_text("<?php", encoding="utf-8")
    assert list(linux.dateien(tmp_path)[0]) == ["wp-config-sample.php"]


# ---------------------------------------------------------------- Mit echtem Container
@pytest.mark.skipif(os.environ.get("KERN_LINUX_ECHT") != "1", reason="lädt WordPress aus dem Internet (KERN_LINUX_ECHT=1)")
def test_real_wordpress_runs_plugin_and_child_theme(tmp_path):
    motor = linux.motor()
    assert motor, "kein WSL-Container und kein Docker"
    if linux._kurz([motor, "image", "inspect", linux.ABBILD])[0]:
        assert linux.einrichten(print)[0]
    root = _plugin(tmp_path / "p", "add_action( 'init', function () { register_block_type( __DIR__ . '/block' ); } );\n")
    (root / "block").mkdir()
    (root / "block" / "block.json").write_text(json.dumps({"apiVersion": 3, "name": "karten/karte", "title": "Karte", "textdomain": "karten", "render": "file:./render.php",
                                                           "attributes": {"text": {"type": "string", "default": ""}}}), encoding="utf-8")
    (root / "block" / "render.php").write_text("<?php defined( 'ABSPATH' ) || exit; ?>\n<p><?php echo esc_html( $attributes['text'] ); ?> vom Block</p>\n", encoding="utf-8")
    vorher = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    tb, fragen = _kasten(tmp_path, root)
    tb._linux = None
    try:
        r = tb.run(lauf.TOOL, {"content": '<!-- wp:karten/karte {"text":"Ahoi"} /-->', "pages": ["/wp-admin/plugins.php"], "code": "echo KARTEN_VERSION;"})
        print(r.summary, r.text)
        assert r.ok and "exit code 0):\n1.2.0" in r.text and "Official Plugin Check of WordPress.org: " in r.text and "HTTP 200 /wp-admin/plugins.php Plugins" in r.text
        assert webansicht.find_browser() is None or r.event and "Ahoi vom Block" in r.text
        p = root / "karten.php"
        p.write_text(p.read_text(encoding="utf-8") + "add_action( 'wp_footer', function () { gibt_es_nicht(); } );\n", encoding="utf-8")
        r = tb.run(lauf.TOOL, {})
        print(r.summary, r.text)
        assert not r.ok and "gibt_es_nicht" in r.text and fragen == ["linux_netz"]
        assert sorted(x.relative_to(root).as_posix() for x in root.rglob("*")) == vorher
    finally:
        if tb._linux:
            tb._linux.weg()
