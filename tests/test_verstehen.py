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
