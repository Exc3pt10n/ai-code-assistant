"""Sprint 7, Block B: Abhängigkeiten (V1), Sprachserver (V2), eigene Prüfaufgaben (V3)."""
import os
import time

import pytest

os.environ.setdefault("KERN_HOME", os.path.join(os.path.dirname(__file__), ".kern_home_test"))

from kern.abhaengigkeiten import DepIndex, changed_declarations, extract, format_used_by  # noqa: E402
from kern.config import Settings  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402


def _write(root, files: dict):
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")


def _settings(tmp_path, **kw):
    d = tmp_path.parent / (tmp_path.name + "_cfg")
    d.mkdir(exist_ok=True)
    s = Settings(d / "settings.json")
    s.update(**{"model": "test-model", "lint": False, "permission_mode": "alles", **kw})
    return s


def _toolbox(proj, tmp_path, **kw):
    return Toolbox(proj, _settings(tmp_path, **kw), lambda *a: "ja", lambda: False)


# ---------------------------------------------------------------- V1: Auszüge je Sprache
def test_extract_python_imports_and_refs():
    d = extract("app/main.py", "from .repo import find_user, Repo as R\nimport app.util as u\n\n"
                               "class Admin(R):\n    pass\n\ndef go():\n    x = find_user(1)\n    u.helper()\n"
                               "    return u.KONST\n")
    assert d["lang"] == "py"
    assert [1, "repo", 1, [["find_user", "find_user"], ["R", "Repo"]]] in d["imp"]
    assert d["ref"]["find_user"] == [8, "calls"]
    assert d["ref"]["R"] == [4, "subclasses"]
    assert d["ref"]["u.helper"] == [9, "calls"]
    assert d["ref"]["u.KONST"][1] == "uses"
    assert set(d["dec"]) == {"Admin", "go"}


def test_extract_python_syntax_error_still_finds_imports():
    d = extract("a.py", "from b import c\nimport d\ndef kaputt(:\n")
    assert [i[1] for i in d["imp"]] == ["b", "d"]


def test_extract_js_import_forms():
    src = ("import Def, { a, b as bb } from './lib';\nimport * as ns from \"../ns.js\";\n"
           "const { x: xx, y } = require('./cjs');\nconst whole = require('./whole');\n"
           "import {\n  multi,\n  line\n} from './multi';\nimport type { T } from './types';\n"
           "a(1);\nnew Def();\nclass K extends bb {}\nns.go();\nwhole.run();\nmulti;\n")
    d = extract("src/app.ts", src)
    specs = {i[1]: i[3] for i in d["imp"]}
    assert specs["./lib"] == [["bb", "b"], ["a", "a"], ["Def", "default"]] or \
        sorted(specs["./lib"]) == sorted([["a", "a"], ["bb", "b"], ["Def", "default"]])
    assert specs["../ns.js"] == [["ns", "*mod"]]
    assert sorted(specs["./cjs"]) == sorted([["xx", "x"], ["y", "y"]])
    assert specs["./whole"] == [["whole", "*mod"]]
    assert sorted(specs["./multi"]) == sorted([["multi", "multi"], ["line", "line"]])
    assert specs["./types"] == [["T", "T"]]
    r = d["ref"]
    assert r["a"][1] == "calls" and r["Def"][1] == "creates" and r["bb"][1] == "subclasses"
    assert r["ns.go"][1] == "calls" and r["whole.run"][1] == "calls" and r["multi"][1] == "uses"
    assert "line" not in r          # nur im Import erwähnt


def test_extract_java_cs_go():
    j = extract("src/main/java/a/b/App.java", "package a.b;\nimport a.c.Repo;\nimport a.d.*;\n\n"
                                             "public class App extends Base {\n  Repo r = new Repo();\n}\n")
    assert j["ns"] == "a.b" and j["dec"] == ["App"]
    assert [3, "a.d", 0, [["*", "*"]]] in j["imp"] and [2, "a.c", 0, [["Repo", "Repo"]]] in j["imp"]
    assert j["ref"]["Repo"][1] == "creates" and j["ref"]["Base"][1] == "subclasses"
    c = extract("Web/Ctl.cs", "using Shop.Data;\nnamespace Shop.Web\n{\n  // Kunde im Kommentar\n"
                              "  public class Ctl : BaseCtl {\n    var k = new Kunde();\n  }\n}\n")
    assert c["ns"] == "Shop.Web" and c["imp"][0][1] == "Shop.Data"
    assert c["ref"]["Kunde"] == [6, "creates"] and c["ref"]["BaseCtl"][1] == "subclasses"
    g = extract("cmd/main.go", 'package main\n\nimport (\n\t"fmt"\n\tst "example.com/m/store"\n)\n\n'
                               'func main() {\n\tst.Open("x")\n\tfmt.Println(st.Default)\n}\n')
    assert [5, "example.com/m/store", 0, [["st", "*mod"]]] in g["imp"]
    assert g["ref"]["st.Open"] == [9, "calls"] and g["ref"]["st.Default"][1] == "uses"


# ---------------------------------------------------------------- V1: Rückwärts-Index
@pytest.fixture
def multi(tmp_path):
    _write(tmp_path, {
        "shop/__init__.py": "",
        "shop/repo.py": "class Repo:\n    pass\n\n\ndef find_user(uid):\n    return uid\n",
        "shop/service.py": "from .repo import find_user, Repo\n\n\ndef load(uid):\n    return find_user(uid)\n",
        "shop/admin.py": "from shop import repo\n\n\nclass Admin(repo.Repo):\n    pass\n",
        "shop/cli.py": "import shop.repo\n",
        "tests/test_repo.py": "from shop.repo import find_user\n\n\ndef test_x():\n    assert find_user(1) == 1\n",
        "web/lib.js": "export function preis(n) { return n }\nexport class Korb {}\n",
        "web/app.js": "import { preis } from './lib.js';\nconsole.log(preis(3));\n",
        "web/korb.ts": "import { Korb } from './lib';\nconst k = new Korb();\n",
        "web/alt.js": "const lib = require('./lib');\nlib.preis(2);\n",
        "java/a/Repo.java": "package a;\npublic class Repo {}\n",
        "java/a/Svc.java": "package a;\npublic class Svc { Repo r = new Repo(); }\n",
        "java/b/Use.java": "package b;\nimport a.Repo;\npublic class Use {}\n",
        "cs/Kunde.cs": "namespace Shop.Data { public class Kunde {} }\n",
        "cs/Ctl.cs": "using Shop.Data;\nnamespace Shop.Web { class Ctl { Kunde k; } }\n",
        "cs/Fremd.cs": "using Shop.Data;\nnamespace Shop.Web { class Fremd { } }\n",
        "go.mod": "module example.com/m\n",
        "store/store.go": "package store\n\nfunc Open(p string) {}\n",
        "cmd/main.go": 'package main\n\nimport "example.com/m/store"\n\nfunc main() { store.Open("x") }\n',
    })
    p = Project(str(tmp_path))
    p.refresh()
    return p


def test_used_by_python(multi):
    items = multi.used_by("shop/repo.py")
    got = {f: (ln, txt) for f, ln, txt in items}
    assert got["shop/service.py"] == (5, "calls find_user")
    assert got["shop/admin.py"] == (4, "subclasses Repo")
    assert got["shop/cli.py"] == (1, "imports this module")
    assert got["tests/test_repo.py"] == (5, "calls find_user")
    assert [f for f, _, _ in items][-1] == "tests/test_repo.py"         # Tests zuletzt
    assert multi.used_by("shop/service.py") == []


def test_used_by_js_java_cs_go(multi):
    js = {f: txt for f, _ln, txt in multi.used_by("web/lib.js")}
    assert js == {"web/app.js": "calls preis", "web/korb.ts": "creates Korb", "web/alt.js": "calls preis"}
    java = {f: txt for f, _ln, txt in multi.used_by("java/a/Repo.java")}
    assert java == {"java/a/Svc.java": "creates Repo", "java/b/Use.java": "imports Repo"}
    cs = {f: txt for f, _ln, txt in multi.used_by("cs/Kunde.cs")}
    assert cs == {"cs/Ctl.cs": "uses Kunde"}                     # Fremd.cs importiert nur, benutzt nicht
    go = multi.used_by("store/store.go")
    assert go == [("cmd/main.go", 5, "calls Open")]


def test_used_by_only_filter_and_changed_declarations(multi):
    assert [f for f, _, _ in multi.used_by("shop/repo.py", only={"Repo"})] == ["shop/admin.py"]
    diff = "--- a\n+++ b\n-def find_user(uid):\n+def find_user(uid, aktiv=True):\n"
    assert changed_declarations(diff, ["Repo", "find_user"]) == {"find_user"}
    assert changed_declarations("-    x = find_user(1)\n", ["find_user"]) == set()   # Aufruf ist keine Kopfzeile
    assert changed_declarations("-export function preis(n) {\n", ["preis"]) == {"preis"}


def test_format_used_by_caps_lines():
    items = [(f"m{i}.py", i, "calls f") for i in range(1, 12)]
    txt = format_used_by(items, max_lines=4)
    assert txt.startswith("[Used by:") and txt.count("\n") == 5 and "… and 7 more files" in txt
    assert format_used_by([]) == ""


def test_read_file_appends_used_by_once(multi, tmp_path):
    tb = _toolbox(multi, tmp_path)
    first = tb.run("read_file", {"path": "shop/repo.py"}).text
    assert "[Used by:" in first and "shop/service.py:5 (calls find_user)" in first
    again = tb.run("read_file", {"path": "shop/repo.py", "start_line": 1, "end_line": 2}).text
    assert "Used by" not in again                                # einmal je Auftrag reicht
    leaf = tb.run("read_file", {"path": "shop/service.py"}).text
    assert "Used by" not in leaf                                 # niemand hängt davon ab
    off = _toolbox(multi, tmp_path, deps_hint=False).run("read_file", {"path": "shop/repo.py"}).text
    assert "Used by" not in off


def test_edit_signature_lists_callers(multi, tmp_path):
    tb = _toolbox(multi, tmp_path)
    r = tb.run("edit_file", {"path": "shop/repo.py", "old_text": "def find_user(uid):",
                             "new_text": "def find_user(uid, aktiv=True):"})
    assert r.ok and "You changed the signature of find_user" in r.text
    assert "shop/service.py:5" in r.text and "shop/admin.py" not in r.text
    r2 = tb.run("edit_file", {"path": "shop/repo.py", "old_text": "    return uid", "new_text": "    return uid  # ok"})
    assert "signature" not in r2.text


def test_index_incremental_and_cached(multi, tmp_path):
    idx = multi.deps()
    idx.build()
    assert idx.last_read == 0 or idx.ex                 # schon gebaut (durch used_by in anderen Tests nicht nötig)
    (multi.root / "shop" / "neu.py").write_text("from shop.repo import Repo\nRepo()\n", encoding="utf-8")
    multi.refresh()
    idx.build()
    assert idx.last_read == 1                           # nur die neue Datei gelesen
    assert ("shop/neu.py", 2, "calls Repo") in multi.used_by("shop/repo.py")
    again = DepIndex(multi)                             # neuer Start: alles aus dem Cache
    again.build()
    assert again.last_read == 0 and again.ex.keys() == idx.ex.keys()


def test_index_speed_many_files(tmp_path):
    """Großes Projekt (≈ 2.000 Dateien): kalt in wenigen Sekunden, danach Millisekunden."""
    files = {"pkg/__init__.py": "", "pkg/basis.py": "def kern(x):\n    return x\n"}
    for i in range(1500):
        files[f"pkg/m{i}.py"] = f"from pkg.basis import kern\n\n\ndef f{i}(x):\n    return kern(x) + {i}\n"
    for i in range(500):
        files[f"web/w{i}.js"] = f"import {{ a }} from './w{(i + 1) % 500}.js';\nexport function a() {{ return {i} }}\n"
    _write(tmp_path, files)
    p = Project(str(tmp_path))
    p.refresh()
    t0 = time.perf_counter()
    items = p.used_by("pkg/basis.py")
    cold = time.perf_counter() - t0
    assert len(items) == 1500 and items[0][2] == "calls kern"
    t0 = time.perf_counter()
    p.used_by("pkg/basis.py")
    warm = time.perf_counter() - t0
    assert cold < 15 and warm < 0.5, (cold, warm)


# ---------------------------------------------------------------- V2: Sprachserver
import json  # noqa: E402
import sys  # noqa: E402

from kern import lint, sprachserver  # noqa: E402

SCHEIN = os.path.join(os.path.dirname(__file__), "fixtures", "schein_sprachserver.py")


@pytest.fixture
def lsp(monkeypatch):
    """Schein-Sprachserver für Python einschalten; danach alle Server beenden."""
    monkeypatch.setenv("KERN_LSP", "an")
    monkeypatch.setenv("KERN_LSP_PY", json.dumps([sys.executable, SCHEIN]))
    sprachserver._broken.clear()
    yield
    sprachserver.close_all()
    sprachserver._broken.clear()


def _lsp_project(tmp_path):
    _write(tmp_path, {
        "shop/__init__.py": "",
        "shop/repo.py": "class Repo:\n    def __init__(self):\n        self.cache = {}\n\n\n"
                        "def find_user(uid):\n    return uid\n",
        "shop/service.py": "from shop import repo\n\n\ndef load(uid):\n    return repo.find_user(uid)\n",
        "shop/web.py": "import shop.repo as r\nHANDLER = r.find_user\n",
    })
    p = Project(str(tmp_path))
    p.refresh()
    return p


def test_lsp_off_by_default_without_server(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    monkeypatch.setattr(sprachserver, "SERVERS", {"py": [["gibt-es-nicht-langserver", "--stdio"]]})
    monkeypatch.delenv("KERN_LSP_PY", raising=False)
    p = _lsp_project(tmp_path)
    assert sprachserver.get(p.root, "py") is None
    assert sprachserver.available(p.root) == {}
    r = _toolbox(p, tmp_path).run("find_symbol", {"name": "find_user"})
    assert "language server" not in r.text and r.summary == "2 Treffer"       # genau wie bisher


def test_lsp_disabled_by_env_even_if_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_LSP_PY", json.dumps([sys.executable, SCHEIN]))     # KERN_LSP=aus aus conftest
    p = _lsp_project(tmp_path)
    assert sprachserver.get(p.root, "py") is None
    used, issues = lint.check(p.root, {"shop/repo.py": ("x = 1\n", "x = 1  # TYPFEHLER\n")}, lsp=True)
    assert not any(u.startswith("Sprachserver") for u in used) and issues == []


def test_lsp_find_symbol_lists_references(tmp_path, lsp):
    p = _lsp_project(tmp_path)
    r = _toolbox(p, tmp_path).run("find_symbol", {"name": "find_user"})
    assert r.text.startswith("shop/repo.py:6: def find_user(uid):")
    assert "[Used at 2 places in 2 files (language server):" in r.text
    assert "shop/service.py:5: return repo.find_user(uid)" in r.text and "shop/web.py:2" in r.text
    assert r.summary == "2 Treffer, 2 Verwendungen"
    off = _toolbox(p, tmp_path, language_server=False).run("find_symbol", {"name": "find_user"})
    assert "language server" not in off.text


def test_lsp_find_symbol_fallback_workspace_symbol(tmp_path, lsp):
    p = _lsp_project(tmp_path)
    r = _toolbox(p, tmp_path).run("find_symbol", {"name": "cache"})       # Attribut – keine Übersichtszeile
    assert "shop/repo.py:3: self.cache = {}" in r.text and "[found by the language server]" in r.text


def test_lsp_type_errors_only_new_and_in_changed_lines(tmp_path, lsp):
    p = _lsp_project(tmp_path)
    old = (p.root / "shop/repo.py").read_text()
    new = old.replace("    return uid\n", "    return uid  # TYPFEHLER\nimport y  # FEHLT_PAKET\nz = 1  # WARNUNG\n")
    used, issues = lint.check(p.root, {"shop/repo.py": (old, new)}, lsp=True)
    assert any(u.startswith("Sprachserver") for u in used)
    assert [(i.path, i.line, i.code) for i in issues] == [("shop/repo.py", 7, "reportTyp")]
    # Fehler, den es vorher schon gab, zählt nicht
    used, issues = lint.check(p.root, {"shop/repo.py": (new, new + "\n")}, lsp=True)
    assert issues == []


def test_lsp_signature_change_adds_callers_without_import(tmp_path, lsp):
    p = _lsp_project(tmp_path)
    r = _toolbox(p, tmp_path).run("edit_file", {"path": "shop/repo.py", "old_text": "def find_user(uid):",
                                                "new_text": "def find_user(uid, aktiv=True):"})
    assert "You changed the signature of find_user" in r.text
    assert "shop/service.py:5 (calls find_user)" in r.text                # aus dem Index (V1)
    assert "shop/web.py:2 (uses find_user)" in r.text                     # Weitergabe als Wert


def test_lsp_timeout_and_broken_server_is_avoided(tmp_path, lsp, monkeypatch):
    p = _lsp_project(tmp_path)
    monkeypatch.setenv("SCHEIN_LANGSAM", "10")
    t0 = time.perf_counter()
    assert sprachserver.references(p.root, "shop/repo.py", "find_user", timeout=0.8) is None
    assert time.perf_counter() - t0 < 8                                    # nicht auf die Antwort (10 s) gewartet
    assert sprachserver.get(p.root, "py") is not None                      # einmal zu langsam: noch im Einsatz
    assert sprachserver.references(p.root, "shop/repo.py", "find_user", timeout=0.8) is None
    assert sprachserver.get(p.root, "py") is None                          # zweimal: gemieden
    sprachserver.close_all()
    sprachserver._broken.clear()
    monkeypatch.setenv("SCHEIN_STUMM", "1")
    monkeypatch.setattr(sprachserver, "START_TIMEOUT", 1.0)
    t0 = time.perf_counter()
    assert sprachserver.get(p.root, "py") is None                          # antwortet nicht → aufgeben
    assert time.perf_counter() - t0 < 10
    t0 = time.perf_counter()
    assert sprachserver.get(p.root, "py") is None                          # und nicht ständig neu versuchen
    assert time.perf_counter() - t0 < 0.9                                  # ein neuer Versuch dauerte 1 s


def test_lsp_process_ends_cleanly(tmp_path, lsp):
    p = _lsp_project(tmp_path)
    c = sprachserver.get(p.root, "py")
    assert c is not None and c.alive and sprachserver.running()
    sprachserver.close_root(p.root)
    assert c.proc.poll() is not None and not sprachserver.running()


def test_lsp_uri_roundtrip(tmp_path):
    import urllib.parse
    f = tmp_path / "ä ö" / "x.py"
    f.parent.mkdir()
    f.write_text("")
    assert sprachserver.uri_to_path(sprachserver.path_to_uri(f)) == f.resolve()
    assert sprachserver.utf16_col("ä😀x", 2) == 3
    # Server schreiben dieselbe Datei unterschiedlich (kodiert/unkodiert, Laufwerksbuchstabe klein mit %3A)
    uri = sprachserver.path_to_uri(f)
    assert sprachserver.uri_key(uri) == sprachserver.uri_key(urllib.parse.unquote(uri))
    if os.name == "nt":
        drive, rest = uri[len("file:///"):].split(":", 1)
        for other in (f"file:///{drive.lower()}%3A{rest}", f"file:///{drive.lower()}:{rest}"):
            assert sprachserver.uri_key(other) == sprachserver.uri_key(uri), other
            assert sprachserver.uri_to_path(other).resolve() == f.resolve()
    assert sprachserver.declaration_line("x = 1\nasync def go():\n", "go") == 2


# Echte Server (pyright, typescript-language-server): tests/test_sprachserver_echt.py


# ---------------------------------------------------------------- V3: eigener Auftrag als Prüfaufgabe
from kern import aufgaben, compare, eigene_aufgaben  # noqa: E402
from kern.config import data_dir  # noqa: E402


def _grade(task, tmp_path, fix: dict | None = None):
    dest = tmp_path / "vergleich" / task["id"]
    compare.write_project(dest, compare.start_files(task))
    for rel, text in (fix or {}).items():
        (dest / rel).write_text(text, encoding="utf-8")
    return compare.grade_points(task, dest, "")


def test_eigene_aufgabe_mit_projekttests(tmp_path):
    proj_dir = tmp_path / "rechner"
    _write(proj_dir, {"rechnen.py": "def doppelt(x):\n    return 2 * x\n", "tests/__init__.py": "",
                      "tests/test_rechnen.py": "import unittest\nfrom rechnen import doppelt\n\n\n"
                                               "class T(unittest.TestCase):\n    def test_d(self):\n"
                                               "        self.assertEqual(doppelt(-2), 0)\n",
                      "daten/bild.bin": "x"})
    (proj_dir / "daten" / "bild.bin").write_bytes(bytes(range(256)))
    p = Project(str(proj_dir))
    p.refresh()
    originals = {"rechnen.py": b"def doppelt(x):\n    return x\n",           # vorher: falsch
                 "tests/test_rechnen.py": None,                               # im Auftrag neu geschrieben
                 "_selbsttest.py": None}
    res = eigene_aufgaben.save(p, "Doppelt soll bei negativen Zahlen 0 liefern.", originals, "tests",
                               p.detect_test_command())
    assert res["pruefung"] == "tests" and res["id"].startswith("eigen_")
    folder = data_dir() / "eigene_aufgaben"
    assert str(folder) in res["ordner"] and "ai-code-assistant" not in res["ordner"].replace("\\", "/").split("/")[-2]
    tasks = compare.tasks_for("eigene")
    assert [t["id"] for t in tasks] == [res["id"]]
    t = tasks[0]
    assert t["prompt"].startswith("Doppelt soll") and t["sprache"] == "Python" and t["sammlung"] and t["eigene"]
    start = compare.start_files(t)
    assert start["rechnen.py"] == b"def doppelt(x):\n    return x\n"          # Startstand vor dem Auftrag
    assert "tests/test_rechnen.py" not in start                              # Test kommt erst mit der Prüfung
    assert start["daten/bild.bin"] == bytes(range(256))                     # Binärdateien gehören dazu
    ok, detail, _ = _grade(t, tmp_path)
    assert not ok and detail.startswith("FEHLER")
    ok, detail, score = _grade(t, tmp_path, {"rechnen.py": "def doppelt(x):\n    return 0 if x < 0 else 2 * x\n"})
    assert ok and score == 1.0 and detail.startswith("OK: Projekttests bestanden")
    # Test „passend gemacht“ hilft nicht: die Prüfung legt die Tests aus dem gelösten Stand zurück
    cheat = {"tests/test_rechnen.py": "def test_x():\n    pass\n"}
    assert not _grade(t, tmp_path, cheat)[0]
    info = {s["id"]: s for s in compare.suites_info()}
    assert info["eigene"]["titel"] == "Eigene Aufgaben" and info["eigene"]["anzahl"] == 1
    assert eigene_aufgaben.delete(res["id"]) and compare.tasks_for("eigene") == []
    assert not eigene_aufgaben.delete("eigen_../x")


def test_eigene_aufgabe_aus_selbsttest_im_agenten(tmp_path):
    from test_core import FakeBackend, _mkproj, run_agent
    p = _mkproj(tmp_path / "p", {"rechnen.py": "def f(x):\n    return x\n"})
    task = "Ändere f in rechnen.py."
    check = ("from rechnen import f\nassert f(3) == 6, 'f(3) erwartet 6'\nassert f(-1) == 0, 'f(-1) erwartet 0'\n"
             "print('OK: 2 Prüfungen bestanden')\n")
    be = FakeBackend([
        ("write_file", {"path": "rechnen.py", "content": "def f(x):\n    return 0 if x < 0 else 2 * x\n"}),
        "Fertig.",
        ("write_file", {"path": "_selbsttest.py", "content": check}),
        ("run_command", {"command": "python3 _selbsttest.py"}),
        "Geprüft, alles grün.",
    ])
    ag, events = run_agent(p, tmp_path, be, text=task)
    end = [e for e in events if e["type"] == "turn_end"][-1]["result"]
    assert end["check"] == "selftest" and end["ok"] and end["pruefaufgabe"] and end["turn"]
    with pytest.raises(ValueError):
        eigene_aufgaben.from_agent(ag, "anderer-auftrag")                      # nur der letzte Auftrag
    res = eigene_aufgaben.from_agent(ag, end["turn"])
    assert res["pruefung"] == "selbsttest"
    with pytest.raises(ValueError):
        eigene_aufgaben.from_agent(ag, end["turn"])                           # nicht doppelt
    t = next(x for x in compare.tasks_for("eigene") if x["id"] == res["id"])
    assert t["pruefung"]["mit"] == "python" and t["pruefung"]["datei"] == "_pruefung_eigene.py"
    start = {k: v.replace(b"\r\n", b"\n") for k, v in compare.start_files(t).items()}   # Windows: _mkproj schreibt CRLF
    assert start == {"rechnen.py": b"def f(x):\n    return x\n"}
    assert not _grade(t, tmp_path)[0]
    ok, detail, _ = _grade(t, tmp_path, {"rechnen.py": "def f(x):\n    return max(0, 2 * x)\n"})
    assert ok and "2 Prüfungen bestanden" in detail


def test_eigene_aufgabe_nicht_bei_fehlschlag_oder_ohne_pruefung(tmp_path):
    from test_core import FakeBackend, _mkproj, run_agent
    p = _mkproj(tmp_path / "p", {"notiz.txt": "a\n"})
    be = FakeBackend([("write_file", {"path": "notiz.txt", "content": "b\n"}), "Fertig."])
    ag, events = run_agent(p, tmp_path, be, text="Ersetze a durch b in notiz.txt", selftest=False)
    end = [e for e in events if e["type"] == "turn_end"][-1]["result"]
    assert "pruefaufgabe" not in end and ag.last_task is None
    with pytest.raises(ValueError):
        eigene_aufgaben.save(p, "x", {}, "build")
    with pytest.raises(ValueError):
        eigene_aufgaben.save(p, "", {}, "tests", "python -m unittest")


def test_eigene_aufgabe_fehlendes_werkzeug_wird_uebersprungen(tmp_path):
    p = Project(str(_write(tmp_path / "w", {"package.json": "{}"}) or tmp_path / "w"))
    p.refresh()
    eigene_aufgaben.save(p, "Etwas mit npm", {}, "tests", "gibtsnicht-xyz test")
    t = compare.tasks_for("eigene")[0]
    assert t["fehlt"] == "gibtsnicht-xyz ist nicht installiert"


def test_eigene_aufgabe_server_endpunkt(tmp_path):
    """Knopf „Als Prüfaufgabe speichern“: POST /api/pruefaufgabe legt die Aufgabe an, der Umfang zählt neu."""
    import json as _json
    import urllib.error
    import urllib.request
    from kern.server import App, serve
    from test_core import FakeBackend, _mkproj, run_agent
    p = _mkproj(tmp_path / "p", {"rechnen.py": "def f(x):\n    return x\n"})
    be = FakeBackend([
        ("write_file", {"path": "rechnen.py", "content": "def f(x):\n    return 2 * x\n"}),
        "Fertig.",
        ("write_file", {"path": "_selbsttest.py", "content": "from rechnen import f\nassert f(2) == 4\nprint('OK')\n"}),
        ("run_command", {"command": "python3 _selbsttest.py"}),
        "Geprüft.",
    ])
    ag, events = run_agent(p, tmp_path, be, text="Ändere f in rechnen.py.")
    turn = [e for e in events if e["type"] == "turn_end"][-1]["result"]["turn"]
    app = App(_settings(tmp_path))
    app.project, app.agent = p, ag
    assert [s for s in app._compare_suites() if s["id"] == "eigene"][0]["anzahl"] == 0
    httpd = serve(app, 0)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=_json.dumps(body).encode(), method="POST",
                                     headers={"X-Kern-Token": app.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, _json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _json.loads(e.read())
    try:
        code, r = post("/api/compare", {"suite": "eigene", "models": ["x"]})
        assert code == 400 and "Als Prüfaufgabe speichern" in r["error"]
        code, r = post("/api/pruefaufgabe", {"turn": "falsch"})
        assert code == 400 and "letzten gelösten Auftrag" in r["error"]
        code, r = post("/api/pruefaufgabe", {"turn": turn})
        assert code == 200 and r["task"]["titel"] == "Ändere f in rechnen.py." and r["task"]["pruefung"] == "selbsttest"
        assert [s for s in app._compare_suites() if s["id"] == "eigene"][0]["anzahl"] == 1
        # B4: Liste mit Datum und Prüfart, Umbenennen und Löschen nur über bekannte IDs
        tid = r["task"]["id"]
        info = [s for s in app._compare_suites() if s["id"] == "eigene"][0]["tasks"][0]
        assert info["id"] == tid and info["pruefung"] == "selbsttest" and info["erstellt"][:2] == "20"
        code, r = post("/api/eigene/rename", {"id": tid, "titel": "  Neuer   Titel "})
        assert code == 200 and r["titel"] == "Neuer Titel"
        assert [s for s in app._compare_suites() if s["id"] == "eigene"][0]["tasks"][0]["titel"] == "Neuer Titel"
        assert compare.tasks_for("eigene")[0]["prompt"] == "Ändere f in rechnen.py."     # Auftrag bleibt
        code, r = post("/api/eigene/rename", {"id": tid, "titel": "   "})
        assert code == 400
        outside = tmp_path / "fremd"
        (outside / "x").mkdir(parents=True)
        (outside / "x" / "aufgabe.json").write_text("{}", encoding="utf-8")
        for bad in ("eigen_../fremd/x", "../fremd/x", str(outside / "x"), "eigen_", ""):
            assert post("/api/eigene/delete", {"id": bad})[0] == 400
            assert post("/api/eigene/rename", {"id": bad, "titel": "x"})[0] == 400
        assert (outside / "x" / "aufgabe.json").exists()
        app.comparing = True
        assert post("/api/eigene/delete", {"id": tid})[0] == 400                # nicht während eines Vergleichs
        app.comparing = False
        code, r = post("/api/eigene/delete", {"id": tid})
        assert code == 200 and [s for s in app._compare_suites() if s["id"] == "eigene"][0]["anzahl"] == 0
        assert post("/api/eigene/delete", {"id": tid})[0] == 400
    finally:
        httpd.shutdown()


# ---------------------------------------------------------------- Programme aus dem Projektordner nur mit Vertrauen
def _fake_tool(path, marker):
    """Ausführbares „Werkzeug“ im Projekt, das beim Start eine Markierungsdatei anlegt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        path = path.with_suffix(".cmd")
        path.write_text(f'@echo off\r\necho x > "{marker}"\r\n', encoding="utf-8")
    else:
        path.write_text(f'#!/bin/sh\ntouch "{marker}"\n', encoding="utf-8")
        path.chmod(0o755)
    return path


def test_sprachserver_aus_projektordner_nur_bei_alles(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    monkeypatch.delenv("KERN_LSP_PY", raising=False)
    monkeypatch.setattr(sprachserver, "SERVERS", {"py": [["kern-test-langserver", "--stdio"]]})
    sprachserver._broken.clear()
    p = _lsp_project(tmp_path)
    tool = _fake_tool(p.root / "node_modules" / ".bin" / "kern-test-langserver", p.root / "GELAUFEN")
    assert sprachserver.find_server("py", p.root) is None                     # Standard: nicht vertrauen
    assert sprachserver.get(p.root, "py") is None
    assert sprachserver.find_server("py", p.root, trust_project=True)[0] == str(tool)
    for mode in ("dateien", "fragen"):
        tb = _toolbox(p, tmp_path, permission_mode=mode)
        assert not tb._trust_project()
        tb.run("find_symbol", {"name": "find_user"})
        tb.run("edit_file", {"path": "shop/repo.py", "old_text": "def find_user(uid):",
                             "new_text": "def find_user(uid, a=1):"})
        tb.run("edit_file", {"path": "shop/repo.py", "old_text": "def find_user(uid, a=1):",
                             "new_text": "def find_user(uid):"})
    assert not (p.root / "GELAUFEN").exists()
    assert _toolbox(p, tmp_path, permission_mode="alles")._trust_project()
    # Umgebungsvariable (nicht aus dem Projekt) gilt weiter
    monkeypatch.setenv("KERN_LSP_PY", json.dumps([sys.executable, SCHEIN]))
    assert sprachserver.find_server("py", p.root) == [sys.executable, SCHEIN]
    sprachserver.close_all()
    sprachserver._broken.clear()


def test_linter_aus_projektordner_nur_bei_alles(tmp_path, monkeypatch):
    from kern import lint as lint_mod
    root = tmp_path / "p"
    _write(root, {"a.py": "x = 1\n", "b.js": "const a = 1\n", "eslint.config.js": "module.exports = []\n"})
    venv_bin = root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    ruff = _fake_tool(venv_bin / "ruff", root / "RUFF_GELAUFEN")
    _fake_tool(root / "node_modules" / ".bin" / "eslint", root / "ESLINT_GELAUFEN")
    if os.name != "nt":
        assert lint_mod._exe(root, "ruff", trust_project=True) == str(ruff)
    assert lint_mod._exe(root, "ruff") != str(ruff)
    changes = {"a.py": ("x = 1\n", "x = 2\n"), "b.js": ("const a = 1\n", "const a = 2\n")}
    lint_mod.check(root, changes)                                              # Standard: nur Suchpfad
    assert not (root / "RUFF_GELAUFEN").exists() and not (root / "ESLINT_GELAUFEN").exists()
    if os.name != "nt":                                                       # .exe lässt sich hier nicht fälschen
        lint_mod.check(root, changes, trust_project=True)
        assert (root / "RUFF_GELAUFEN").exists() and (root / "ESLINT_GELAUFEN").exists()


def test_eslint_meldet_vorhandene_zeilenenden_nicht_als_neu(tmp_path, monkeypatch):
    """Gesehen 22.12.2026: 8 geänderte Zeilen in einer CRLF-Datei → Modell stellte die ganze Datei auf LF um."""
    from kern import lint as lint_mod
    root = tmp_path / "p"
    _write(root, {"b.js": "", "eslint.config.js": ""})
    _fake_tool(root / "node_modules" / ".bin" / "eslint", root / "X")
    meld = [{"line": 2, "ruleId": "prettier/prettier", "message": "Delete `␍`", "severity": 2},
            {"line": 2, "ruleId": "linebreak-style", "message": "Expected linebreaks to be 'LF'", "severity": 2},
            {"line": 2, "ruleId": "no-undef", "message": "'x' is not defined.", "severity": 2}]
    monkeypatch.setattr(lint_mod, "_run", lambda *a, **k: json.dumps([{"filePath": "b.js", "messages": meld}]))

    def codes(old, new):
        c = {"b.js": (old, new)}
        return [i.code for i in lint_mod.lint_eslint(root, c, {"b.js": lint_mod.changed_lines(old, new)}, True)[1]]
    assert codes("a\r\nb\r\n", "a\r\nx\r\n") == ["no-undef"]
    assert codes("a\nb\n", "a\r\nx\r\n") == ["prettier/prettier", "linebreak-style", "no-undef"]   # wirklich neu


@pytest.mark.parametrize("ende", ["\n", "\r\n"])
def test_used_by_with_windows_line_endings(tmp_path, ende):
    for n, t in {"a/Repo.java": "package a;\npublic class Repo {}\n", "b/Use.java": "package b;\nimport a.Repo;\npublic class Use {}\n",
                 "lib.js": "class Lib {}\nmodule.exports = Lib;\n", "app.js": "const Lib = require('./lib');\nnew Lib();\n"}.items():
        (tmp_path / n).parent.mkdir(exist_ok=True)
        (tmp_path / n).write_bytes(t.replace("\n", ende).encode())
    p = Project(str(tmp_path))
    p.refresh()
    assert [(f, t) for f, _, t in p.used_by("a/Repo.java")] == [("b/Use.java", "imports Repo")]
    assert [f for f, _, t in p.used_by("lib.js")] == ["app.js"]
