"""Wirkung einer Änderung (kern/wirkung.py) und die globalen Namen im Index: PHP, SQL, ABAP."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import wirkung  # noqa: E402
from kern.abhaengigkeiten import extract  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, run_agent  # noqa: E402


def _projekt(tmp_path, dateien: dict) -> Project:
    root = tmp_path / "p"
    for rel, text in dateien.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="")
    p = Project(str(root))
    p.refresh()
    return p


def _kette(p, rel, *namen):
    return {b.datei: (b.stufe, sorted(b.namen)) for b in wirkung.kette(p.deps(), rel, namen)}


PY = {"lager.py": "def buchen(n):\n    return n\n\n\ndef pruefen(n):\n    return buchen(n)\n\n\ndef allein():\n    return 1\n",
      "kasse.py": "import lager\n\n\ndef kassieren(n):\n    return lager.pruefen(n)\n\n\ndef oeffnen():\n    return 1\n",
      "app.py": "from kasse import kassieren, oeffnen\n\n\ndef start():\n    kassieren(1)\n\n\ndef licht():\n    oeffnen()\n",
      "tests/test_app.py": "from app import start\n\n\ndef test_start():\n    start()\n",
      "tests/test_licht.py": "from app import licht\n\n\ndef test_licht():\n    licht()\n"}


# ---------------------------------------------------------------- Ketten
def test_chain_follows_functions_not_whole_files(tmp_path):
    p = _projekt(tmp_path, PY)
    # buchen → pruefen (gleiche Datei) → kassieren → start → test_start; licht hängt nicht daran
    assert _kette(p, "lager.py", "buchen") == {"kasse.py": (1, ["kassieren"]), "app.py": (2, ["start"]), "tests/test_app.py": (3, ["test_start"])}
    assert _kette(p, "lager.py", "allein") == {}


def test_chain_ends_in_circles(tmp_path):
    p = _projekt(tmp_path, {"a.py": "import b\n\n\ndef f():\n    b.g()\n", "b.py": "import a\n\n\ndef g():\n    a.f()\n"})
    assert _kette(p, "a.py", "f") == {"b.py": (1, ["g"])}


def test_chain_in_javascript(tmp_path):
    p = _projekt(tmp_path, {
        "lib.js": "function preis(x) { return x; }\nconst brutto = (x) => preis(x);\nmodule.exports = { preis, brutto };\n",
        "kasse.js": "const lib = require('./lib');\n\nfunction summe(x) {\n  return lib.brutto(x);\n}\n\nfunction leer() {\n  return 0;\n}\nmodule.exports = { summe, leer };\n",
        "a.test.js": "const { summe } = require('./kasse');\ntest('x', () => summe(1));\n",
        "b.test.js": "const { leer } = require('./kasse');\ntest('x', () => leer());\n"})
    k = _kette(p, "lib.js", "preis")
    assert k["kasse.js"][0] == 1 and "summe" in k["kasse.js"][1] and "leer" not in k["kasse.js"][1]
    assert "a.test.js" in k and "b.test.js" not in k


PHP = {"inc/preis.php": "<?php\nfunction shop_preis( $n ) { return $n; }\nif ( ! function_exists( 'shop_start' ) ) {\n\tfunction shop_start() {\n"
                        "\t\treturn shop_preis( 1 );\n\t}\n}\n",
       "shop.php": "<?php\nrequire_once __DIR__ . '/inc/preis.php';\nuse App\\Model\\Kunde;\nadd_action( 'init', 'shop_start' );\nfunction shop_liste() {\n"
                   "\t$k = new Kunde();\n\treturn $wpdb->get_results( \"SELECT * FROM kunden\" );\n}\n# shop_alt( 3 )\n// shop_alt( 3 )\n",
       "alt.php": "<?php\nfunction shop_alt( $n ) { return $n; }\n",
       "src/Kunde.php": "<?php\nnamespace App\\Model;\nclass Kunde {\n  public function speichern() { return \\shop_preis(2); }\n}\n",
       "src/Alt/Kunde.php": "<?php\nnamespace App\\Alt;\nclass Kunde {}\n",
       "db/schema.sql": "-- FROM nichts\nCREATE TABLE dbo.[kunden] (id INT);\nCREATE TABLE posten (\n  kunde INT REFERENCES kunden(id)\n);\n"
                        "CREATE OR REPLACE VIEW v_umsatz AS\nSELECT * FROM posten p, kunden k;\n",
       "bericht.py": "def umsatz(db):\n    return db.q('''\n        SELECT * FROM v_umsatz''')\n\n\ndef text():\n    return 'Gruß from kunden'\n"}


def test_php_names_hooks_and_namespaces(tmp_path):
    p = _projekt(tmp_path, PHP)
    assert _kette(p, "inc/preis.php", "shop_start") == {"shop.php": (1, [])}                # nur im Hook, als Text
    assert set(_kette(p, "inc/preis.php", "shop_preis")) == {"shop.php", "src/Kunde.php"}
    assert _kette(p, "src/Kunde.php", "Kunde") == {"shop.php": (1, ["shop_liste"])}
    assert _kette(p, "src/Alt/Kunde.php", "Kunde") == {} == _kette(p, "alt.php", "shop_alt")  # Kommentar zählt nicht
    assert p.used_by("inc/preis.php")[0][:2] == ("shop.php", 4)


def test_tables_are_found_in_the_strings_of_other_languages(tmp_path):
    p = _projekt(tmp_path, PHP)
    k = _kette(p, "db/schema.sql", "kunden")
    assert k == {"shop.php": (1, ["shop_liste"]), "bericht.py": (1, ["umsatz"])}             # bericht.py über die Sicht


def test_abap_names_ignore_case(tmp_path):
    p = _projekt(tmp_path, {
        "zcl_preis.clas.abap": "CLASS zcl_preis DEFINITION PUBLIC.\nENDCLASS.\nCLASS zcl_preis IMPLEMENTATION.\nENDCLASS.\n",
        "z_fuba.abap": "FUNCTION z_fuba.\n  SELECT * FROM zi_kunde INTO TABLE @DATA(x).\n  ZCL_PREIS=>rechne( ).\nENDFUNCTION.\n",
        "zbericht.prog.abap": "REPORT zbericht.\n* zcl_preis=>alt( ).\nCALL FUNCTION 'Z_FUBA'.\n",
        "zi_kunde.ddls.asddls": "define root view entity ZI_Kunde as select from zkunden { key id }\n"})
    assert _kette(p, "zcl_preis.clas.abap", "zcl_preis") == {"z_fuba.abap": (1, ["z_fuba"]), "zbericht.prog.abap": (2, ["zbericht"])}
    assert set(_kette(p, "zi_kunde.ddls.asddls", "zi_kunde")) == {"z_fuba.abap", "zbericht.prog.abap"}


@pytest.mark.parametrize("rel, boese", [
    ("a.php", "<?php\n" + "/*" * 30000), ("a.php", "<?php " + "'" * 40001), ("a.php", "<?php " + "a\\" * 30000),
    ("a.sql", "/*" * 30000), ("a.sql", "FROM a" + ",a" * 30000), ("a.sql", "CREATE " * 15000), ("a.abap", "CLASS " * 15000),
    ("a.py", "x = '''select " + "FROM a " * 9000 + "'''"), ("a.js", "`" * 40001 + " select from"), ("a.js", "require(" * 9000)])
def test_prepared_files_do_not_stall_the_index(rel, boese):
    import time
    t = time.perf_counter()
    extract(rel, boese)
    assert time.perf_counter() - t < 5


# ---------------------------------------------------------------- Kreise und Unbenutztes
def test_import_circles_ignore_late_and_type_only_imports(tmp_path):
    p = _projekt(tmp_path, {"a.py": "import b\n", "b.py": "import c\n", "c.py": "import a\n",
                            "d.py": "import e\n", "e.py": "def f():\n    import d\n",
                            "g.py": "import h\n", "h.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import g\n",
                            "x.ts": "import { Y } from './y';\nexport class X {}\n", "y.ts": "import type { X } from './x';\nexport class Y {}\n",
                            "m.js": "const n = require('./n');\n", "n.js": "import { m } from './m';\n"})
    assert wirkung.kreise(p.deps()) == [["m.js", "n.js"], ["a.py", "b.py", "c.py"]]


def test_unused_code_counts_every_mention(tmp_path):
    p = _projekt(tmp_path, {
        "a.py": "import app\n\n\ndef tot():\n    return tot()\n\n\ndef in_vorlage():\n    pass\n\n\n@app.route('/')\ndef seite():\n    pass\n\n\n"
                "class Command(Basis):\n    pass\n\n\ndef nur_test():\n    pass\n\n\ndef main():\n    pass\n",
        "v.html": "{{ in_vorlage() }}", "LIES.md": "tot() gibt es noch", "tests/test_a.py": "from a import nur_test\nnur_test()\n",
        "b.js": "function weg() {}\nexport default function start() {}\n"})
    nie, nur_tests = wirkung.unbenutzt(p)
    assert [(r, n) for r, _z, n in nie] == [("a.py", "tot"), ("b.js", "weg")] and [n for _r, _z, n in nur_tests] == ["nur_test"]


# ---------------------------------------------------------------- in der App
def test_impact_answers_without_the_model(tmp_path):
    p = _projekt(tmp_path, PY)
    for text, teile in {"/impact buchen": ["kasse.py", "app.py", "tests/test_app.py"], "/impact kasse.py:kassieren": ["app.py"],
                        "/impact": ["allein"], "/impact gibtsnicht": ["gibtsnicht"], "/impact lager.py": ["kasse.py"]}.items():
        ag, ev = run_agent(p, tmp_path, FakeBackend([]), text)
        antwort = "".join(e["delta"] for e in ev if e["type"] == "text")
        assert all(t in antwort for t in teile) and ev[-1]["type"] == "turn_end" and not ev[-1]["error"], (text, antwort)
        assert "test_licht" not in antwort


def test_model_gets_chain_and_tests_once_per_function(tmp_path):
    p = _projekt(tmp_path, PY)
    be = FakeBackend([("edit_file", {"path": "lager.py", "old_text": "def buchen(n):\n    return n", "new_text": "def buchen(n):\n    return n + 1"}),
                      ("edit_file", {"path": "lager.py", "old_text": "return n + 1", "new_text": "return n + 2"}),
                      ("edit_file", {"path": "lager.py", "old_text": "def pruefen(n):", "new_text": "def pruefen(n, m=1):"}), "Fertig."])
    ag, _ = run_agent(p, tmp_path, be, "Ändere buchen in lager.py", selftest=False)
    antworten = [str(m["content"]) for m in ag.history if m["role"] == "tool"]
    assert "[buchen. Affected: kasse.py (kassieren); app.py (start). Tests that reach it: tests/test_app.py.]" in antworten[0]
    assert "Affected" not in antworten[1]
    assert "changed the signature of pruefen" in antworten[2] and "[pruefen. Indirectly affected: app.py (start). Tests" in antworten[2]


def test_changed_declarations_cover_decorators_and_insertions():
    alt = "import x\n\n\n@x.y\ndef a():\n    return 1\n\n\nB = [\n    1,\n]\n"
    assert wirkung.geaenderte("a.py", alt, alt.replace("@x.y", "@x.z")) == ["a"]
    assert wirkung.geaenderte("a.py", alt, alt.replace("    1,", "    1,\n    2,")) == ["B"]
    assert wirkung.geaenderte("a.py", alt, alt.replace("import x\n", "import x\nimport z\n")) == []
    assert wirkung.geaenderte("s.sql", "CREATE TABLE t (\n  a INT\n);\n", "CREATE TABLE t (\n  a INT,\n  b INT\n);\n") == ["t"]
