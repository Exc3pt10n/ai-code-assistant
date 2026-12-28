"""Umbenennen nach Bedeutung (kern/umbenennen.py): Eine fremde Stelle darf sich nie ändern."""
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import codemod, sprachserver, umbenennen  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, run_agent, settings  # noqa: E402

ECHT = bool(os.environ.get("KERN_LSP_ECHT"))
need_pyright = pytest.mark.skipif(not ECHT and not shutil.which("pyright-langserver"), reason="pyright nicht installiert")
need_ts = pytest.mark.skipif(not ECHT and not shutil.which("typescript-language-server"),
                             reason="typescript-language-server nicht installiert")


@pytest.fixture
def echt(monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    for k in ("KERN_LSP_PY", "KERN_LSP_TS"):
        monkeypatch.delenv(k, raising=False)
    sprachserver._broken.clear()
    yield
    sprachserver.close_all()
    sprachserver._broken.clear()


def _box(tmp_path, dateien: dict, ask=lambda *a, **k: "ja", **kw):
    root = tmp_path / "p"
    for rel, text in dateien.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="")
    p = Project(str(root))
    p.refresh()
    return Toolbox(p, settings(tmp_path, permission_mode="alles", **kw), ask, lambda: False), root


def _plan(dateien: dict, alt, neu="neu_x", **kw):
    return umbenennen.planen(Path("."), list(dateien), alt, neu, dateien.__getitem__, **kw)


def _nach(e) -> dict:
    return {f.path: f.after for f in e.plan.files}


ZWEI = {"a.py": "class Rechnung:\n    def save(self):\n        return 1\n\n\nclass Kunde:\n    def save(self):\n        return 2\n\n\n"
                "def f(r: Rechnung, k: Kunde, x):\n    save = 1\n    return r.save(), k.save(), x.save(), save\n",
        "b.py": "from a import Rechnung\n\nprint(Rechnung().save(), getattr(Rechnung(), 'save'))\nopen('x').save(save=1)\n"}


# ---------------------------------------------------------------- ohne Sprachserver
def test_same_name_twice_changes_nothing_and_lists_the_places(tmp_path):
    tb, root = _box(tmp_path, ZWEI)
    r = tb.run("rename_symbol", {"old_name": "save", "new_name": "speichern"})
    assert not r.ok and "Nothing renamed" in r.text and "a.py:2" in r.text and "a.py:7" in r.text
    assert {n: (root / n).read_text() for n in ZWEI} == ZWEI
    r = tb.run("rename_symbol", {"old_name": "save", "new_name": "speichern", "path": "a.py", "line": 2})
    assert not r.ok and "cannot tell" in r.text and (root / "a.py").read_text() == ZWEI["a.py"]
    assert tb.run("rename_symbol", {"old_name": "save", "new_name": "speichern", "all_same_name": True}).ok
    assert "save" not in (root / "a.py").read_text()


def test_library_names_are_not_renamed(tmp_path):
    dateien = {"a.py": "import json\nimport sqlglot\n\n\ndef parse(x):\n    return json.loads(x)\n\n\n"
                       "def g(t):\n    return sqlglot.parse(t), parse(t)\n",
               "b.py": "import a\nfrom a import parse as p\n\na.parse('1'), p('2')\n"}
    e = _plan(dateien, "parse")
    assert "sqlglot.parse(t), neu_x(t)" in _nach(e)["a.py"] and e.andere == 1
    assert _nach(e)["b.py"] == "import a\nfrom a import neu_x as p\n\na.neu_x('1'), p('2')\n"
    assert _plan(dateien, "loads").grund == "keine"                                       # nirgends im Projekt deklariert
    js = {"a.js": "const fs = require('fs');\nexport function parse(x) { return JSON.parse(x); }\nfs.parse(1); parse(2);\n"}
    assert _nach(_plan(js, "parse"))["a.js"] == js["a.js"].replace("function parse", "function neu_x").replace(" parse(2)", " neu_x(2)")


def test_builtin_method_names_stay_open():
    d = {"a.py": "class Lager:\n    def get(self, x):\n        return self.get(x)\n\n\ndef f(d, lager):\n    return d.get(1), lager.get(2)\n"}
    e = _plan(d, "get", "hole")
    assert "return self.hole(x)" in _nach(e)["a.py"] and "d.get(1), lager.get(2)" in _nach(e)["a.py"]
    assert [z for _, z, _ in e.offen] == [7]


def test_parameter_is_not_an_attribute_and_keyword_is_not_a_function():
    e = _plan({"a.py": "def f(preis):\n    return preis + obj.preis\n\n\nf(preis=1)\n"}, "preis")
    assert _nach(e)["a.py"] == "def f(neu_x):\n    return neu_x + obj.preis\n\n\nf(neu_x=1)\n"
    e = _plan({"a.py": "def check():\n    return run(cmd, check=False)\n\n\ncheck()\n"}, "check")
    assert _nach(e)["a.py"] == "def neu_x():\n    return run(cmd, check=False)\n\n\nneu_x()\n"


def test_inherited_method_is_one_thing():
    d = {"a.py": "class A:\n    def lauf(self):\n        pass\n\n\nclass B(A):\n    def lauf(self):\n        super().lauf()\n"}
    e = _plan(d, "lauf")
    assert e.plan.total == 3 and "lauf" not in _nach(e)["a.py"]
    d["a.py"] = d["a.py"].replace("B(A)", "B")
    assert _plan(d, "lauf").grund == "mehrdeutig"


def test_library_method_keeps_its_name(tmp_path):
    d = {"a.py": "import threading\nfrom html.parser import HTMLParser\nfrom fremd import Fenster\n\n\nclass A(HTMLParser):\n"
                 "    def handle_starttag(self, tag, attrs):\n        pass\n\n    def eigen(self):\n        pass\n\n\n"
                 "class T(threading.Thread):\n    def run(self):\n        pass\n\n\nclass F(Fenster):\n    def malen(self):\n        pass\n"}
    assert _plan(d, "handle_starttag").grund == _plan(d, "run").grund == "bibliothek"
    assert _plan(d, "eigen").plan and not _plan(d, "eigen").bibliothek
    assert _plan(d, "malen").plan and _plan(d, "malen").bibliothek == "Fenster"
    tb, root = _box(tmp_path, d)
    assert not tb.run("rename_symbol", {"old_name": "run", "new_name": "lauf"}).ok and (root / "a.py").read_text() == d["a.py"]
    assert not tb.run("rename_symbol", {"old_name": "__init__", "new_name": "lauf"}).ok


def test_other_language_is_named_not_changed(tmp_path):
    tb, root = _box(tmp_path, {"a.py": "def kunde():\n    return 1\n\n\nkunde()\n", "s.sql": "SELECT kunde FROM t;\n"})
    r = tb.run("rename_symbol", {"old_name": "kunde", "new_name": "customer"})
    assert r.ok and "s.sql" in r.text and "kunde" in (root / "s.sql").read_text() and "def customer" in (root / "a.py").read_text()


@pytest.mark.parametrize("ext, text, art", [
    (".js", "const {preis} = o;", True), (".js", "const {preis} = require('./x');", False), (".js", "import {preis} from './x';", False),
    (".js", "import {preis} from 'x';", True), (".js", "const o = {preis: 3};", True), (".js", "const o = {preis: preis};", False),
    (".js", "f(preis);", False), (".js", "x => { return preis; }", False), (".js", "function f(a, preis) {}", True),
    (".js", "const f = (preis) => 1;", True), (".js", "if (preis) { x(); }", False), (".js", "return a ? preis : b;", False),
    (".js", "class A { preis() { return 1; } }", True), (".ts", "class A {\n  private preis: number;\n}", True),
    (".cs", "public decimal preis(int x) {", True), (".cs", "return preis(x);", False), (".cs", "var y = new preis(x);", False),
    (".java", "  int preis;", True), (".java", "  foo(preis, 1);", False), (".cs", "void F(int preis)", True),
    (".go", "func (k *Korb) preis() int {", True), (".go", "preis := 3", True), (".go", "return preis(x)", False),
    (".rs", "fn preis(x: i32) {", True), (".sql", "CREATE TABLE preis (id int);", True), (".sql", "SELECT preis FROM t", False),
    (".sql", "CREATE TABLE t (\n  preis decimal(9,2)\n);", True), (".php", "function preis($x) {", True), (".php", "return preis($x);", False)])
def test_declarations_by_language(ext, text, art):
    pos = codemod.find_hits(text, "preis", ext)[0]
    assert bool(umbenennen._art(umbenennen.familie("x" + ext), text, pos, "preis")) is art


def test_php_callbacks_move_with_the_function():
    php = ("<?php\n// my_init bleibt\nfunction my_init($a) { return 1; }\nadd_action('init', 'my_init', 10, 2);\n"
           "add_action('my_init', function() { return x(1, 2); });\nadd_filter( \"a\", \"my_init\" );\n"
           "add_submenu_page('a', f(1, 2), 'c', 'd', 'e', 'my_init');\n$a = ['my_init' => 1];\n")
    e = _plan({"x.php": php}, "my_init")
    assert _nach(e)["x.php"] == (php.replace("function my_init", "function neu_x").replace("'init', 'my_init'", "'init', 'neu_x'")
                                 .replace('"my_init"', '"neu_x"').replace("'e', 'my_init'", "'e', 'neu_x'"))
    assert [z for _, z, _ in e.texte] == [5, 8]
    kl = "<?php\nclass P {\n function a() { add_action('laden', [$this, 'laden']); $this->laden(); }\n function laden() {}\n}\nadd_action('x', 'laden');\n"
    e = _plan({"x.php": kl}, "laden")
    assert "add_action('laden', [$this, 'neu_x']); $this->neu_x();" in _nach(e)["x.php"] and "'x', 'laden'" in _nach(e)["x.php"]


def test_js_regex_does_not_swallow_code():
    js = "const m = /[\"/]/; function preis(x) { return x / 2 / preis; }\nconst s = 'preis';\n"
    assert len(codemod.find_hits(js, "preis", ".js")) == 2
    assert len(codemod.find_hits("a = b / c; d = '/' + e / c;", "c", ".js")) == 2


# ---------------------------------------------------------------- Ablauf in der App
def test_after_a_rename_by_hand_the_rest_follows_in_one_step(tmp_path):
    tb, root = _box(tmp_path, {"a.py": "def alt(x):\n    return x\n\n\nalt(1)\n", "b.py": "from a import alt\r\n\r\nalt(2)\r\n"})
    r = tb.run("edit_file", {"path": "a.py", "old_text": "def alt(x):", "new_text": "def neu(x):"})
    assert r.ok and "rename_symbol" in r.text and "3 places" in r.text
    r = tb.run("rename_symbol", {"old_name": "alt", "new_name": "neu"})
    assert r.ok, r.text
    assert (root / "a.py").read_text() == "def neu(x):\n    return x\n\n\nneu(1)\n"
    assert (root / "b.py").read_bytes() == b"from a import neu\r\n\r\nneu(2)\r\n"
    r = tb.run("edit_file", {"path": "a.py", "old_text": "return x", "new_text": "return x + 1"})
    assert "rename_symbol" not in r.text


def test_fast_path_asks_which_one(tmp_path):
    _, root = _box(tmp_path, ZWEI)
    p = Project(str(root))
    p.refresh()
    fragen = []

    def ask(art, d):
        if art == "question":
            fragen.append(d["questions"][0])
            return '["Alle mit diesem Namen"]'
        return "ja"
    be = FakeBackend([])
    from kern.agent import Agent
    alt = Agent._ask
    Agent._ask = lambda self, art, d: ask(art, d)
    try:
        run_agent(p, tmp_path, be, text="Benenne save in speichern um")
    finally:
        Agent._ask = alt
    assert be.seen == [] and "3-mal" in fragen[0]["question"]
    assert "k.speichern()" in (root / "a.py").read_text()


# ---------------------------------------------------------------- mit echtem Sprachserver
@need_pyright
def test_pyright_renames_only_the_meant_method(tmp_path, echt):
    tb, root = _box(tmp_path, ZWEI)
    r = tb.run("rename_symbol", {"old_name": "save", "new_name": "speichern", "path": "a.py", "line": 2})
    assert r.ok, r.text
    a, b = (root / "a.py").read_text(), (root / "b.py").read_text()
    assert "def speichern(self):\n        return 1" in a and "def save(self):\n        return 2" in a
    assert "r.speichern(), k.save(), x.save(), save" in a and "Rechnung().speichern(), getattr(Rechnung(), 'save')" in b
    assert "a.py:13" in r.text and "b.py:3" in r.text                         # x.save() und der Text werden genannt


@need_pyright
def test_pyright_overrides_follow(tmp_path, echt):
    tb, root = _box(tmp_path, {"a.py": "class A:\n    def lauf(self):\n        return 1\n", "b.py":
                               "from a import A\n\n\nclass B(A):\n    def lauf(self):\n        return super().lauf()\n\n\nB().lauf()\n",
                               "c.py": "class C:\n    def lauf(self):\n        return 3\n"})
    r = tb.run("rename_symbol", {"old_name": "lauf", "new_name": "start_x", "path": "a.py"})
    assert r.ok and "lauf" not in (root / "a.py").read_text() + (root / "b.py").read_text(), r.text
    assert "lauf" in (root / "c.py").read_text()


@need_ts
def test_typescript_server_without_project_file(tmp_path, echt):
    tb, root = _box(tmp_path, {
        "util.js": "// Größe 😀 preis\nfunction preis(x) { return x; }\nclass Korb { preis() { return 1; } }\nmodule.exports = { preis, Korb };\n",
        "a.js": "const { preis } = require('./util');\nconst util = require('./util');\nconst fremd = require('fremd');\n"
                "const o = { preis: 1 };\nf('😀', preis(1), util.preis(2), fremd.preis(3), o.preis, new util.Korb().preis());\n",
        "b.mjs": "import { preis as p } from './util.js';\nexport default p(1);\n"})
    r = tb.run("rename_symbol", {"old_name": "preis", "new_name": "betrag", "path": "util.js", "line": 2})
    assert r.ok, r.text
    assert (root / "a.js").read_text(encoding="utf-8") == (
        "const { betrag } = require('./util');\nconst util = require('./util');\nconst fremd = require('fremd');\n"
        "const o = { preis: 1 };\nf('😀', betrag(1), util.betrag(2), fremd.preis(3), o.preis, new util.Korb().preis());\n")
    assert "import { betrag as p }" in (root / "b.mjs").read_text()
    u = (root / "util.js").read_text(encoding="utf-8")
    assert "function betrag(x)" in u and "class Korb { preis()" in u and "module.exports = { betrag, Korb };" in u
