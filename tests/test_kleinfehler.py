"""Kleine Fehler selbst beheben (kern/kleinfehler.py): nur, was eindeutig ist, sonst bleibt alles beim Alten."""
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import kleinfehler, lint, sprachserver  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, run_agent  # noqa: E402

ECHT = bool(os.environ.get("KERN_LSP_ECHT"))
need_ts = pytest.mark.skipif(not ECHT and not shutil.which("typescript-language-server"),
                             reason="typescript-language-server nicht installiert")
nur_posix = pytest.mark.skipif(os.name == "nt", reason="Attrappen sind Shell-Skripte")


def _py(tmp_path, dateien: dict, rel: str, alt, aufraeumen=False):
    """Neuer Text von `rel`, dessen jetziger Inhalt in `dateien` steht; None = nichts geändert."""
    for r, t in dateien.items():
        f = tmp_path / r
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t, encoding="utf-8")
    return kleinfehler.python(tmp_path, {rel: (alt, dateien[rel])}, aufraeumen).texte.get(rel)


LAGER = "class BestandFehler(Exception):\n    pass\n\n\ndef buchen(menge):\n    return menge\n"
KOPF = '"""Bestellungen."""\nimport json\n\n\n'
ALT = KOPF + "def f(x):\n    return json.dumps(x)\n"


# ---------------------------------------------------------------- fehlender Import
@pytest.mark.parametrize("rumpf, zeile", [
    ("    return json.dumps(buchen(x))\n", "from lager import buchen"),
    ("    raise BestandFehler(json.dumps(x))\n", "from lager import BestandFehler"),
    ("    return json.dumps(os.getcwd())\n", "import os"),
    ("    return json.dumps(str(Path(x)))\n", "from pathlib import Path"),
    ("    return json.dumps(datetime.now())\n", "from datetime import datetime"),
    ("    return json.dumps(datetime.datetime.now())\n", "import datetime"),
])
def test_one_possible_source_is_imported(tmp_path, rumpf, zeile):
    neu = _py(tmp_path, {"lager.py": LAGER, "b.py": KOPF + "def f(x):\n" + rumpf}, "b.py", ALT)
    assert neu == KOPF.rstrip("\n") + f"\n{zeile}\n\n\ndef f(x):\n" + rumpf


@pytest.mark.parametrize("extra, rumpf", [
    ({"zwei.py": LAGER}, "    return buchen(x)\n"),                                    # zwei Quellen
    ({}, "    return buchen\n"),                                                      # wohl eine vergessene Variable
    ({}, "    return string.split(x)\n"),                                             # nicht das Modul string
    ({}, "    return gibtsnicht(x)\n"),
    ({"os.py": "x = 1\n"}, "    return os.getcwd()\n"),                                # das Projekt hat ein eigenes os
    ({"lager.py": "import b\n\n" + LAGER}, "    return buchen(x)\n"),                  # gäbe einen Kreis
    ({}, "    return buchen(x)\n\n\ndef g(buchen):\n    return buchen(1)\n"),          # kommt auch als Parameter vor
])
def test_when_in_doubt_nothing_changes(tmp_path, extra, rumpf):
    assert _py(tmp_path, {"lager.py": LAGER, "b.py": KOPF + "def f(x):\n    json.dumps(1)\n" + rumpf, **extra}, "b.py", ALT) is None


def test_lost_import_comes_back_even_if_the_name_exists_twice(tmp_path):
    alt = "from lager import buchen\n\nprint(buchen(1))\n"
    neu = _py(tmp_path, {"lager.py": LAGER, "zwei.py": LAGER, "b.py": "import sys\n\nprint(buchen(1), sys.path)\n"}, "b.py", alt)
    assert neu == "import sys\nfrom lager import buchen\n\nprint(buchen(1), sys.path)\n"


def test_import_is_written_the_way_the_package_does_it(tmp_path):
    d = {"shop/__init__.py": "", "shop/lager.py": LAGER, "shop/kasse.py": "from .lager import buchen\n\nbuchen(1)\n",
         "shop/b.py": "from .lager import (\n    buchen,\n)\n\n\ndef f(x):\n    raise BestandFehler(buchen(x))\n"}
    assert _py(tmp_path, d, "shop/b.py", "from .lager import buchen\n\nbuchen(2)\n").startswith(
        "from .lager import (\n    buchen,\n    BestandFehler,\n)\n")
    d["shop/b.py"] = "def f(x):\n    return buchen(x)\n"
    assert _py(tmp_path, d, "shop/b.py", "") == "from .lager import buchen\n\n\ndef f(x):\n    return buchen(x)\n"
    d["shop/b.py"] = "from .lager import buchen  # wichtig\n\n\ndef f(x):\n    raise BestandFehler(buchen(x))\n"
    assert "# wichtig\nfrom .lager import BestandFehler\n" in _py(tmp_path, d, "shop/b.py", "")


def test_third_party_import_follows_the_other_files(tmp_path):
    d = {"a.py": "import numpy as np\n\nx = np.zeros(1)\n", "b.py": "y = np.ones(2)\n"}
    assert _py(tmp_path, d, "b.py", "") == "import numpy as np\n\ny = np.ones(2)\n"
    d["c.py"] = "import numpyro as np\n"
    assert _py(tmp_path, d, "b.py", "") is None


def test_project_module_is_imported_like_the_neighbours_do(tmp_path):
    d = {"shop/__init__.py": "", "shop/lager.py": LAGER, "shop/kasse.py": "from . import lager\n\nlager.buchen(1)\n",
         "shop/b.py": "def f(x):\n    return lager.buchen(x)\n"}
    assert _py(tmp_path, d, "shop/b.py", "").startswith("from . import lager\n\n\ndef f")
    d["shop/b.py"] = "def f(x):\n    return lager.gibtsnicht(x)\n"
    assert _py(tmp_path, d, "shop/b.py", "") is None


def test_import_stays_behind_the_path_setup(tmp_path):
    d = {"lager.py": LAGER, "tests/test_b.py": "import sys\nsys.path.insert(0, '.')\n\n\ndef test_a():\n    buchen(1)\n"}
    assert _py(tmp_path, d, "tests/test_b.py", "") is None


# ---------------------------------------------------------------- überflüssiger Import
def test_import_made_useless_by_the_change_goes(tmp_path):
    alt = "import os\nimport sys\nfrom lager import buchen, BestandFehler\n\nprint(os.name, buchen(1), BestandFehler)\n"
    neu = _py(tmp_path, {"lager.py": LAGER, "b.py": alt.replace("os.name, ", "").replace(", BestandFehler)", ")")}, "b.py", alt, True)
    assert neu == "import sys\nfrom lager import buchen\n\nprint(buchen(1))\n"          # sys war schon vorher unbenutzt


@pytest.mark.parametrize("import_zeile, extra", [
    ("import os  # noqa", {}),
    ("import yaml", {}),                                                                # Paket: kann beim Laden etwas tun
    ("import readline", {}),
    ("import plugins", {"plugins.py": "print('angemeldet')\n"}),
    ("from plugins import f", {"plugins.py": "@app.route\ndef f():\n    pass\n"}),
    ("import os", {"tests/test_b.py": "from b import os\n"}),                           # andere holen ihn sich hier
    ("import os", {"tests/test_b.py": "import b as modul\nmodul.os.name\n"}),
    ("import os", {"tests/test_b.py": "import b\nsetattr(b, 'os', 1)\n"}),
    ("import os\n# os wird später gebraucht", {}),
])
def test_import_with_a_possible_purpose_stays(tmp_path, import_zeile, extra):
    name = import_zeile.split("\n")[0].split("#")[0].split()[-1]
    neu = import_zeile + "\n\nx = 1\n"
    assert _py(tmp_path, {"b.py": neu, **extra}, "b.py", neu + f"print({name})\n", True) is None


# ---------------------------------------------------------------- Format
def test_only_layout_rules_count_as_format():
    def ist(tool, code):
        return kleinfehler.ist_format(lint.Issue(tool, "a", 1, code, ""))
    assert all(ist(*x) for x in [("ruff", "W291"), ("ruff", "E302"), ("eslint", "semi"), ("eslint", "@stylistic/indent"),
                                 ("eslint", "@stylistic/js/quotes"), ("eslint", "prettier/prettier")])
    assert not any(ist(*x) for x in [("ruff", "F401"), ("ruff", "E711"), ("eslint", "eqeqeq"), ("eslint", "no-var"),
                                     ("eslint", "linebreak-style"), ("eslint", "foo/semi"), ("tsc", "semi")])


def test_checker_fixes_are_applied_from_the_back_without_overlap():
    i = lint.Issue("eslint", "a.js", 1, "semi", "Missing semicolon.", ((5, 5, ";"),))
    j = lint.Issue("eslint", "a.js", 2, "quotes", "", ((10, 13, "'b'"),))
    p = kleinfehler.meldungen_beheben({"a.js": (None, 'a = 1\nb = "b"\n')}, [i, j, lint.Issue("eslint", "a.js", 2, "indent", "", ((9, 11, "x"),))])
    assert p.texte == {"a.js": "a = 1;\nb = 'b'\n"}
    kaputt = lint.Issue("ruff", "a.py", 1, "W291", "", ((0, 5, "a = 2"),))
    assert not kleinfehler.meldungen_beheben({"a.py": (None, "a = 1 \n")}, [kaputt])      # ändert die Bedeutung


def _programm(pfad: Path, text: str) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(f"#!{sys.executable}\n{text}", encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)
    return pfad


@nur_posix
def test_formatter_runs_only_if_the_file_was_clean_before(tmp_path, monkeypatch):
    _programm(tmp_path / "bin" / "black", "import sys\nsys.stdout.write(sys.stdin.read().replace('=1', ' = 1'))\n")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    root = tmp_path / "p"
    root.mkdir()
    ch = {"a.py": ("x = 1\n", "x = 1\ny=1\n"), "b.py": ("x=1\n", "x=1\ny=1\n"), "neu.py": (None, "y=1\n")}
    assert not kleinfehler.formatieren(root, ch, False)                                  # das Projekt formatiert nicht
    (root / "pyproject.toml").write_text("[tool.black]\n", encoding="utf-8")
    assert kleinfehler.formatieren(root, ch, False).texte == {"a.py": "x = 1\ny = 1\n", "neu.py": "y = 1\n"}


@nur_posix
def test_prettier_from_the_project_needs_trust(tmp_path):
    marke = tmp_path / "lief"
    _programm(tmp_path / "node_modules/.bin/prettier", f"import sys\nopen({str(marke)!r}, 'w')\nsys.stdout.write(sys.stdin.read())\n")
    (tmp_path / "package.json").write_text(json.dumps({"prettier": {}}), encoding="utf-8")
    kleinfehler.formatieren(tmp_path, {"a.js": (None, "x\n")}, False)
    assert not marke.exists()
    kleinfehler.formatieren(tmp_path, {"a.js": (None, "x\n")}, True)
    assert marke.exists()


# ---------------------------------------------------------------- TypeScript mit echtem Server
@need_ts
def test_typescript_import_with_the_real_server(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    monkeypatch.delenv("KERN_LSP_TS", raising=False)
    sprachserver._broken.clear()
    neu = 'import { Korb } from "./lib";\n\n// preis(ä)\nexport const k = new Korb();\nexport const p = "😀" + preis(1);\nexport const z = nix(2) + zwei(1);\n'
    for rel, t in {"lib.ts": "export function preis(x: number) { return x; }\nexport class Korb {}\nexport const zwei = (x: number) => x;\n",
                   "lib2.ts": "export const zwei = (x: number) => x;\n", "a.ts": neu, "tsconfig.json": "{}"}.items():
        (tmp_path / rel).write_text(t, encoding="utf-8")
    try:
        ch = {"a.ts": ("", neu)}
        _, issues = lint.check(tmp_path, ch, lsp=True)
        p = kleinfehler.typescript(tmp_path, ch, issues, False)
        assert p.texte == {"a.ts": neu.replace("{ Korb }", "{ Korb, preis }")}               # nix: unbekannt, zwei: zwei Quellen
        assert "./lib" in p.was[0][1]
    finally:
        sprachserver.close_all()
        sprachserver._broken.clear()


# ---------------------------------------------------------------- im Auftrag
def _projekt(tmp_path, dateien):
    root = tmp_path / "p"
    for rel, t in dateien.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(t.encode())
    p = Project(str(root))
    p.refresh()
    return p, root


def _hinweise(ev):
    return [e["text"] for e in ev if e["type"] == "notice" and "Selbst behoben" in e["text"]]


B_ALT = "def f(x):\r\n    return x\r\n"


def test_agent_fixes_import_without_a_model_round_and_undo_covers_it(tmp_path):
    p, root = _projekt(tmp_path, {"lager.py": LAGER, "b.py": B_ALT})
    be = FakeBackend([("edit_file", {"path": "b.py", "old_text": "return x", "new_text": "return buchen(x)"}), "Fertig."])
    ag, ev = run_agent(p, tmp_path, be, "Ändere f in b.py, damit es bucht", lint=True, selftest=False)
    assert (root / "b.py").read_bytes() == b"from lager import buchen\r\n\r\n\r\ndef f(x):\r\n    return buchen(x)\r\n"
    assert len(_hinweise(ev)) == 1 and "from lager import buchen" in _hinweise(ev)[0]
    assert not any("introduced these problems" in str(m.get("content")) for m in ag.history)
    ag.toolbox.changes.undo(p)
    assert (root / "b.py").read_bytes() == B_ALT.encode()


def test_agent_fixes_import_before_the_test_run(tmp_path):
    p, root = _projekt(tmp_path, {"lager.py": LAGER, "b.py": B_ALT,
                                  "test_b.py": "import unittest\nfrom b import f\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n"
                                               "        self.assertEqual(f(1), 1)\n"})
    be = FakeBackend([("edit_file", {"path": "b.py", "old_text": "return x", "new_text": "return buchen(x)"}),
                      ("run_command", {"command": f'"{sys.executable}" -m unittest'}), "Fertig."])
    ag, ev = run_agent(p, tmp_path, be, "Ändere f in b.py, damit es bucht", lint=True)
    lauf = next(m["content"] for m in ag.history if m["role"] == "tool" and "Ran 1 test" in str(m["content"]))
    assert "OK" in lauf and "from lager import buchen" in lauf and len(_hinweise(ev)) == 1


def test_fix_that_makes_something_new_red_is_taken_back(tmp_path):
    # Der Aufruf passt nicht zur Funktion: Dann ist vielleicht eine andere gemeint, und das Modell soll entscheiden
    p, root = _projekt(tmp_path, {"lager.py": LAGER, "b.py": B_ALT})
    be = FakeBackend([("edit_file", {"path": "b.py", "old_text": "return x", "new_text": "return buchen(x, 2, 3)"}), "Fertig.", "Fertig."])
    ag, ev = run_agent(p, tmp_path, be, "Ändere f in b.py, damit es bucht", lint=True, selftest=False)
    assert (root / "b.py").read_bytes() == B_ALT.replace("return x", "return buchen(x, 2, 3)").encode()
    assert not _hinweise(ev) and any("introduced these problems" in str(m.get("content")) for m in ag.history)


def test_files_outside_the_task_are_never_written(tmp_path):
    p, root = _projekt(tmp_path, {"a.py": "x = 1\n"})
    ag, _ = run_agent(p, tmp_path, FakeBackend(["Hallo."]), "Hallo")
    assert not ag.toolbox.kleinfehler_schreiben({"a.py": "x = 2\n"}) and (root / "a.py").read_text() == "x = 1\n"


def test_user_can_refuse_the_fix(tmp_path):
    p, root = _projekt(tmp_path, {"a.py": "x = 1\n"})
    ag, _ = run_agent(p, tmp_path, FakeBackend(["Hallo."]), "Hallo")
    tb, gefragt = ag.toolbox, []
    tb.changes.originals["a.py"] = b""
    tb.settings.values["permission_mode"] = "fragen"
    tb.ask = lambda art, daten: gefragt.append(daten["diff"]) or "nein"
    assert not tb.kleinfehler_schreiben({"a.py": "x = 2\n"}) and not tb.kleinfehler_schreiben({"a.py": "x = 2\n"})
    assert len(gefragt) == 1 and (root / "a.py").read_text() == "x = 1\n"
