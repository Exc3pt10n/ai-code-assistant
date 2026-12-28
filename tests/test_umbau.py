"""Code auslagern (kern/auslagern.py) und verschieben (kern/verschieben.py): gleiches Verhalten oder gar nichts."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import auslagern, codemod, sprachserver, verschieben  # noqa: E402
from kern.auslagern import Geht_nicht  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, run_agent  # noqa: E402

ECHT = bool(os.environ.get("KERN_LSP_ECHT"))
need_ts = pytest.mark.skipif(not ECHT and not shutil.which("typescript-language-server"),
                             reason="typescript-language-server nicht installiert")


def _aus(code: str, name="neu_x") -> str:
    """Lagert die Zeilen zwischen „#<“ und „#>“ aus (Marken stehen am Zeilenende)."""
    zeilen = code.split("\n")
    a, b = next(i for i, z in enumerate(zeilen) if "#<" in z), next(i for i, z in enumerate(zeilen) if "#>" in z)
    return auslagern.python("\n".join(z.split("  #")[0] for z in zeilen), a + 1, b + 1, name)


# ---------------------------------------------------------------- Auslagern in Python
def test_parameters_and_results_are_worked_out():
    neu = _aus("def f(posten: list, satz=2):\n    summe = 0\n    for p in posten:  #<\n        teil = p * satz\n        summe += teil\n    rest = summe % 7  #>\n"
               "    return summe, rest\n")
    assert neu == ("def neu_x(posten: list, satz, summe):\n    for p in posten:\n        teil = p * satz\n        summe += teil\n    rest = summe % 7\n"
                   "    return summe, rest\n\n\ndef f(posten: list, satz=2):\n    summe = 0\n    summe, rest = neu_x(posten, satz, summe)\n    return summe, rest\n")


def test_method_stays_in_its_class_and_strings_keep_their_lines():
    neu = _aus('class A:\n    def f(self, x):\n        if x:\n            t = """a  #<\n  b"""\n            self.t = t  #>\n        return x\n')
    assert neu == ('class A:\n    def f(self, x):\n        if x:\n            self.neu_x()\n        return x\n\n    def neu_x(self):\n        t = """a\n  b"""\n'
                   '        self.t = t\n')


@pytest.mark.parametrize("code", [
    # endet immer mit return / wartet / nur manchmal belegt, aber vorher schon da / in der Schleife gemerkt
    "def f(x):\n    y = x + 1\n    if y > 3:  #<\n        return y\n    return -y  #>\n",
    "def f(x):\n    y = 0\n    if x > 1:  #<\n        y = x  #>\n    return y\n",
    "def f(x):\n    alt = 0\n    out = []\n    for i in range(x):\n        out.append(alt)  #<\n        alt = i  #>\n    return out\n",
    "def f(x):\n    try:\n        r = 10 // x  #<\n        r += 1  #>\n    except ZeroDivisionError:\n        return None\n    return r\n",
    "def f(x):\n    q = [i * x for i in range(3)]  #<\n    i = 5  #>\n    return q, i\n",
    "def f(x):\n    with open(__file__) as d:\n        n = len(d.read()) > 0  #<\n        m = n and x  #>\n    return m\n",
    "def f(x):\n    if x > 2:\n        print()\n        return x  #<#>\n    return 0\n",
    "def f(x):\n    i = 0\n    for i in range(9):  #<\n        if i == x:\n            break  #>\n    return i\n",
])
def test_result_behaves_the_same(code):
    neu, werte = _aus(code), []
    for text in (code, neu):
        raum = {"__file__": __file__}
        exec(compile(text, __file__, "exec"), raum)      # noqa: S102 – eigener Testcode
        werte.append([raum["f"](x) for x in (0, 1, 2, 3, 5)])
    assert werte[0] == werte[1] and "neu_x(" in neu


def test_async_code_becomes_an_async_function():
    neu = _aus("async def f(x):\n    y = await x()  #<#>\n    return y\n")
    assert "async def neu_x(x):\n    y = await x()\n    return y" in neu and "    y = await neu_x(x)\n" in neu


@pytest.mark.parametrize("code, grund", [
    ("def f(x):\n    for i in x:\n        if i:  #<\n            break  #>\n", "break"),
    ("def f(x):\n    if x:  #<\n        return 1  #>\n    return 2\n", "only on some paths"),
    ("def f(x):\n    yield x  #<#>\n", "yield"),
    ("def f(x):\n    global g\n    g = x  #<#>\n", "global"),
    ("def f(x):\n    if x:\n        y = 1\n    print(y)  #<#>\n", "may not have a value"),
    ("def f(x):\n    if x:  #<\n        y = 1  #>\n    return y\n", "may not have a value"),
    ("def f(x):\n    y = 1  #<#>\n    return (lambda: y), x\n", "inner function"),
    ("def f(x):\n    g = lambda: x  #<#>\n    x = 2\n    return g()\n", "changes later"),
    ("def f(x):\n    y = 0\n    try:\n        y = x()  #<#>\n    except ValueError:\n        print(y)\n", "except or finally"),
    ("def f(x):\n    y = (x +  #<\n         1)\n    z = [  #>\n        1]\n    return y, z\n", "cut a statement"),
    ("def f(x):\n    if x:\n        y = 1\n    elif x == 0:  #<\n        y = 2  #>\n", "elif"),
    ("def f(x):\n    a = 1; b = 2  #<#>\n    return a + b\n", None),
    ("def f(x):\n    y = locals()\n    z = 1  #<#>\n    return y, z\n", "locals"),
    ("class A:\n    def f(self):\n        x = 1\n        y = super  #<#>\n        return x, y\n", "super"),
    ("x = 1  #<#>\n", "not inside a function"),
])
def test_when_unsure_nothing_is_extracted(code, grund):
    if grund is None:
        assert "a = 1; b = 2" in _aus(code)
        return
    with pytest.raises(Geht_nicht, match=grund):
        _aus(code)


def test_name_must_be_free():
    for name in ("f", "x", "class", "zwei worte"):
        with pytest.raises(Geht_nicht):
            _aus("def f(x):\n    print(x)  #<#>\n", name)


# ---------------------------------------------------------------- Verschieben in Python
BASIS = {
    "shop/__init__.py": "",
    "shop/preise.py": '"""Preise."""\nimport math\nimport os\n\nfrom .hilfe import runde\n\nSATZ = 0.19\n\n\n# Rechnet brutto\ndef brutto(x):\n    return runde(math.floor(x))\n\n\n'
                      "def rest():\n    return os.name\n",
    "shop/hilfe.py": "def runde(x):\n    return round(x, 2)\n",
    "shop/steuer.py": "import math\n\n\ndef pi():\n    return math.pi\n\n\nif __name__ == '__main__':\n    pi()\n",
    "shop/kasse.py": "from .preise import (\n    brutto,\n    rest,\n)\n\n\ndef k():\n    from shop.preise import brutto as b\n    return brutto(1), rest(), b\n",
    "tests/test_a.py": "from unittest.mock import patch\n\nfrom shop.preise import brutto\n\n\ndef test():\n    with patch('shop.preise.runde'):\n        brutto(1)\n"}


def test_move_updates_both_files_and_all_users():
    # preise.py behält „runde“, weil ein Test es dort ersetzt
    zug = verschieben.python(BASIS, "shop/preise.py", "brutto", "shop/steuer.py")
    assert zug.texte == {
        "shop/preise.py": '"""Preise."""\nimport os\n\nfrom .hilfe import runde\n\nSATZ = 0.19\n\n\ndef rest():\n    return os.name\n',
        "shop/steuer.py": "import math\nfrom .hilfe import runde\n\n\ndef pi():\n    return math.pi\n\n\n# Rechnet brutto\ndef brutto(x):\n    return runde(math.floor(x))\n\n\n"
                          "if __name__ == '__main__':\n    pi()\n",
        "shop/kasse.py": "from .preise import (\n    rest,\n)\nfrom .steuer import brutto\n\n\ndef k():\n    from .steuer import brutto as b\n    return brutto(1), rest(), b\n",
        "tests/test_a.py": BASIS["tests/test_a.py"].replace("from shop.preise", "from shop.steuer")}
    assert "from shop.steuer import brutto" in zug.texte["tests/test_a.py"]
    assert zug.offen == ["tests/test_a.py:7"]             # patch('shop.preise.runde') wirkt danach nicht mehr


def test_move_to_a_new_file_and_back_reference():
    q = {"a.py": "from __future__ import annotations\nGRENZE = 3\n\n\ndef f(x: int):\n    return x < GRENZE\n", "b.py": "import a\n\nprint(a.f(1))\n"}
    zug = verschieben.python({"a.py": q["a.py"]}, "a.py", "f", "neu.py")
    assert zug.texte["neu.py"] == "from __future__ import annotations\nfrom a import GRENZE\n\n\ndef f(x: int):\n    return x < GRENZE\n"
    assert zug.texte["a.py"] == "from __future__ import annotations\nGRENZE = 3\n"
    with pytest.raises(Geht_nicht, match="circular"):     # b benutzt a.f: a müsste neu importieren und neu a
        verschieben.python(q, "a.py", "f", "neu.py")


def test_users_through_the_module_keep_working():
    q = {"a.py": "def f(x):\n    return x\n\n\ndef g():\n    return 1\n", "b.py": "import a\n\nprint(a.f(1))\n", "c.py": "from a import f as h, g\n\nprint(h, g)\n"}
    zug = verschieben.python(q, "a.py", "f", "neu.py")
    assert zug.bleibt == ["b.py"] and zug.texte["a.py"].startswith("from neu import f\n") and "b.py" not in zug.texte
    assert zug.texte["c.py"] == "from a import g\nfrom neu import f as h\n\nprint(h, g)\n"


@pytest.mark.parametrize("dateien, grund", [
    ({"a.py": "x = 1\n\n\ndef f():\n    return x\n\n\ndef g():\n    return f()\n"}, "circular"),
    ({"a.py": "def f():\n    global z\n    z = 1\n"}, "global"),
    ({"a.py": "def f():\n    return __file__\n"}, "__file__"),
    ({"a.py": "def f():\n    return 1\n", "neu.py": "f = 2\n"}, "already has"),
    ({"a.py": "import json as j\n\n\ndef f():\n    return j\n", "neu.py": "j = 2\n"}, "something else"),
    ({"a.py": "try:\n    import x\nexcept ImportError:\n    x = None\n\n\ndef f():\n    return x\n"}, "conditionally"),
    ({"a.py": "def f():\n    return 1\n", "b.py": "from a import f\nkaputt(\n"}, "syntax error"),
    ({"a.py": "def g():\n    return 1\n"}, "exactly once"),
    ({"a.py": "import neu\n\n\ndef h():\n    return 1\n\n\ndef f():\n    return h()\n", "neu.py": "y = 1\n"}, "circular")])
def test_when_unsure_nothing_is_moved(dateien, grund):
    with pytest.raises(Geht_nicht, match=grund):
        verschieben.python(dateien, "a.py", "f", "neu.py")


# ---------------------------------------------------------------- TypeScript mit echtem Server
@need_ts
def test_typescript_with_the_real_server(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_LSP", "an")
    monkeypatch.delenv("KERN_LSP_TS", raising=False)
    sprachserver._broken.clear()
    t = {"a.ts": 'import { hilfe } from "./hilfe";\n\nexport function preis(netto: number): number {\n  return hilfe(netto);\n}\n\nexport class Korb {\n'
                 "  posten: number[] = [];\n  summe(rabatt: number): string {\n    let s = 0;\n    for (const p of this.posten) {\n      s += p;\n    }\n"
                 "    const nach = s * (1 - rabatt);\n    return nach.toFixed(2);\n  }\n}\n",
         "hilfe.ts": "export function hilfe(x: number) { return x; }\n", "b.ts": 'import { preis, Korb } from "./a";\nexport const x = preis(1) + new Korb().posten.length;\n',
         "ziel.ts": "export const c = 1;\n", "tsconfig.json": "{}"}
    for rel, text in t.items():
        (tmp_path / rel).write_text(text, encoding="utf-8")
    quellen = {r: x for r, x in t.items() if r.endswith(".ts")}
    try:
        neu = auslagern.typescript(tmp_path, "a.ts", t["a.ts"], 10, 14, "nachlass", False)
        assert "    const nach = this.nachlass(rabatt);\n    return nach.toFixed(2);\n  }\n" in neu and "  private nachlass(rabatt: number) {\n    let s = 0;\n" in neu
        with pytest.raises(Geht_nicht):
            auslagern.typescript(tmp_path, "a.ts", t["a.ts"], 11, 12, "halb", False)
        zug = verschieben.typescript(tmp_path, quellen, "a.ts", "preis", "ziel.ts", False)
        assert set(zug.texte) == {"a.ts", "b.ts", "ziel.ts"} and "preis" not in zug.texte["a.ts"]
        assert 'import { preis } from "./ziel";' in zug.texte["b.ts"] and 'import { hilfe } from "./hilfe";' in zug.texte["ziel.ts"]
        assert (tmp_path / "a.ts").read_text(encoding="utf-8") == t["a.ts"]
    finally:
        sprachserver.close_all()
        sprachserver._broken.clear()


# ---------------------------------------------------------------- in der App
def _projekt(tmp_path, dateien):
    root = tmp_path / "p"
    for rel, t in dateien.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(t.encode())
    p = Project(str(root))
    p.refresh()
    return p, root


def _text(ev):
    return "".join(e["delta"] for e in ev if e["type"] == "text")


AB = {"a.py": "def f(x):\r\n    return x\r\n\r\n\r\ndef g():\r\n    return 1\r\n", "c.py": "from a import f\r\n\r\nprint(f(1))\r\n"}


def test_requests_run_without_the_model_and_can_be_undone(tmp_path):
    p, root = _projekt(tmp_path, AB)
    ag, ev = run_agent(p, tmp_path, FakeBackend([]), "Verschiebe die Funktion f aus a.py nach lib/neu.py")
    lauf = subprocess.run([sys.executable, "c.py"], cwd=root, capture_output=True, text=True)
    assert lauf.stdout.strip() == "1" and "def f" not in (root / "a.py").read_text(), _text(ev) + lauf.stderr
    ag.toolbox.changes.undo(p)
    p.refresh()
    ag, ev = run_agent(p, tmp_path, FakeBackend([]), "Verschiebe die Funktion f nach neu.py")
    assert (root / "neu.py").read_bytes() == b"def f(x):\r\n    return x\r\n" and (root / "c.py").read_bytes().startswith(b"from neu import f\r\n")
    assert "ohne Modell" in _text(ev)
    ag.toolbox.changes.undo(p)
    assert not (root / "neu.py").exists() and (root / "a.py").read_bytes() == AB["a.py"].encode()
    ag, ev = run_agent(p, tmp_path, FakeBackend([]), "Lagere die Zeilen 2-2 in a.py in die Funktion h aus")
    assert (root / "a.py").read_bytes().startswith(b"def h(x):\r\n    return x\r\n\r\n\r\ndef f(x):\r\n    return h(x)\r\n"), _text(ev)


def test_move_by_hand_is_finished_in_one_step(tmp_path):
    p, root = _projekt(tmp_path, {**{k: v.replace("\r", "") for k, v in AB.items()}, "b.py": "y = 1\n"})
    be = FakeBackend([("edit_file", {"path": "b.py", "old_text": "y = 1\n", "new_text": "y = 1\n\n\ndef f(x):\n    return x\n"}),
                      ("edit_file", {"path": "a.py", "old_text": "def f(x):\n    return x\n\n\n", "new_text": ""}),
                      ("move_symbol", {"name": "f", "target": "b.py"}), "Fertig."])
    ag, _ = run_agent(p, tmp_path, be, "Bring f in b.py unter", selftest=False)
    antworten = [str(m["content"]) for m in ag.history if m["role"] == "tool"]
    assert "still import it from a.py: c.py" in antworten[1] and antworten[2].startswith("OK, moved f")
    assert (root / "c.py").read_text() == "from b import f\n\nprint(f(1))\n"


@pytest.mark.parametrize("text, erwartet", [
    ("Verschiebe die Funktion preis aus a.py nach b.py", ("move_symbol", {"name": "preis", "path": "a.py", "target": "b.py"})),
    ("Move class Korb to lib/korb.ts.", ("move_symbol", {"name": "Korb", "target": "lib/korb.ts"})),
    ("Lagere Zeilen 3 bis 9 aus a.py in eine Funktion `rabatt` aus", ("extract_function", {"path": "a.py", "start_line": 3, "end_line": 9, "new_name": "rabatt"})),
    ("Extract lines 3-9 of a.py into a new function foo", ("extract_function", {"path": "a.py", "start_line": 3, "end_line": 9, "new_name": "foo"})),
    ("Verschiebe a.py nach lib/a.py", None), ("Verschiebe f nach b.py und schreibe Tests dazu", None)])
def test_requests_are_recognised(text, erwartet):
    assert codemod.parse_umbau_request(text) == erwartet
