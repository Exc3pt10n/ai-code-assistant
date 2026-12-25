"""0.30.16: Die Suche zeigt zuerst die Definition, stellt Code vor Beiwerk und verschweigt keinen Treffer."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kern import suche  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402


@pytest.fixture(params=["mit", "ohne"])
def box(request, tmp_path, monkeypatch):
    """Projekt aus {Datei: Text}; jeder Test läuft mit und ohne ripgrep."""
    from kern import programmpfad
    if request.param == "ohne":
        monkeypatch.setattr(programmpfad, "finde", lambda *a, **k: None)
    elif not programmpfad.finde("rg", tmp_path):
        pytest.skip("ripgrep fehlt")

    def bauen(dateien):
        root = tmp_path / "p"
        for rel, text in dateien.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        p = Project(root)
        p.refresh()
        return Toolbox(p, settings(tmp_path), lambda k, d: "ja", lambda: False)
    return bauen


JS = """class A {
    limit = 5; // Grenze

    start() {
        this.read(1);
        if (this.read(2)) { return; }
    }

    read(id) {
        return id;
    }
}
"""


def test_definition_first_with_line_range(box):
    t = box({"main.js": JS}).run("search", {"pattern": "read\\(|limit"}).text
    kopf, rest = t.split("Other matches:")
    assert "main.js:9-11: read(id) {" in kopf and "main.js:2: limit = 5;" in kopf and "this.read" not in kopf
    assert "  5: this.read(1);" in rest and "  6: if" in rest and "9:" not in rest


def test_definition_outside_the_searched_folder_and_without_uses(box):
    tb = box({"lib/a.py": "def hilfe(x):\n    return x\n\n\ny = 1\n", "app/b.py": "from lib.a import hilfe\nhilfe(1)\n"})
    t = tb.run("search", {"pattern": "hilfe", "path": "app"}).text
    assert "lib/a.py:1-2: def hilfe(x):" in t and "  2: hilfe(1)" in t
    assert tb.run("search", {"pattern": "def hilfe"}).text == "Defined at:\nlib/a.py:1-2: def hilfe(x):\nNo other matches."


def test_code_comes_before_translations_and_nothing_is_hidden(box):
    dateien = {f"i18n/{s}.json": "".join(f'"phase{i}": "Phase",\n' for i in range(10)) for s in "abcdefghijklmnopqrstuvwxyz"}
    dateien["main.js"] = "".join(f"use(phase, {i});\n" for i in range(150)) + "function phasen() {\n}\n"
    r = box(dateien).run("search", {"pattern": "phase"})
    assert r.summary.startswith("411 ")                              # 26 × 10 + 151
    assert r.text.index("main.js:") < r.text.index("i18n/a.json")
    assert "151: function phasen() {" in r.text                       # Kopf einer Funktion trotz Kürzung
    assert "more in this file, lines" in r.text and "[Not shown:" in r.text
    assert len(r.text) < suche.MAX_ZEICHEN + 1500


def test_long_line_shows_the_match(box):
    r = box({"a.xml": "<a>" + "ä" * 3000 + "<Ziel>42</Ziel>" + "y" * 3000 + "</a>\n"})
    for muster in ("Ziel", "Zie[l]"):
        t = r.run("search", {"pattern": muster}).text
        assert "<Ziel>42</Ziel>" in t and len(t) < 350


def test_more_than_thirty_matches_in_one_file_are_counted(box):
    r = box({"a.py": "x(1)\n" * 70}).run("search", {"pattern": "x("})
    assert r.summary.startswith("70 ") and "  70: x(1)" in r.text


def test_missing_path_is_an_error(box):
    r = box({"a.py": "x = 1\n"}).run("search", {"pattern": "x", "path": "gibtsnicht"})
    assert not r.ok and "does not exist" in r.text


def test_find_symbol_finds_fields(box):
    assert "main.js:2: limit = 5;" in box({"main.js": JS}).run("find_symbol", {"name": "limit"}).text


@pytest.mark.parametrize("rel, zeile, name", [
    ("a.py", "async def lade(x):", "lade"), ("a.py", "class Lade(Basis):", "Lade"), ("a.py", "LADE = 3", "LADE"),
    ("a.js", "export const lade = async (x) => {", "lade"), ("a.js", "exports.lade = function (x) {", "lade"),
    ("a.ts", "export interface Lade {", "Lade"), ("a.ts", "    private readonly lade: string;", "lade"),
    ("a.php", "    public static function lade( $x ) {", "lade"), ("a.php", "    private ?string $lade = null;", "lade"),
    ("a.php", "    const LADE = 'x';", "LADE"), ("a.php", "define( 'LADE', 1 );", "LADE"),
    ("a.cs", "    public string Lade { get; set; }", "Lade"), ("a.cs", "    public List<Ding> Lade(string x)", "Lade"),
    ("a.cs", "    public T Lade<T>(string x)", "Lade"), ("a.go", "func (r *Repo) Lade(x int) error {", "Lade"),
    ("a.rs", "pub fn lade(x: u8) -> u8 {", "lade"), ("a.c", "static int lade(int x)", "lade"),
    ("a.abap", "METHOD lade.", "lade"), ("a.abap", "  DATA lade TYPE string.", "lade"),
    ("a.sql", "CREATE TABLE IF NOT EXISTS shop.lade (", "lade"), ("a.vba", "Public Sub Lade(x As Long)", "Lade"),
    ("a.xsd", '<xs:complexType name="Lade">', "Lade"),
])
def test_declarations(rel, zeile, name):
    assert suche._rang(name, rel, zeile)


@pytest.mark.parametrize("rel, zeile, name", [
    ("a.py", "    return lade(x)", "lade"), ("a.py", "def f(lade):", "lade"), ("a.py", "class A(Lade):", "Lade"),
    ("a.js", "    if (lade(x)) {", "lade"), ("a.js", "        this.lade(x);", "lade"), ("a.js", "        const lade = 1;", "lade"),
    ("a.ts", "class A extends Lade {", "Lade"), ("a.cs", "    public Lade Hole(string x)", "Lade"),
    ("a.cs", "        return Lade(x,", "Lade"), ("a.cs", "        var y = Lade(x,", "Lade"),
    ("a.php", "        $x = $this->lade( 1 );", "lade"), ("a.py", "lade == 3", "lade"), ("a.md", "def lade(x):", "lade"),
])
def test_uses_are_no_declarations(rel, zeile, name):
    assert not suche._rang(name, rel, zeile)


def test_names_in_patterns():
    g = suche.gesuchte_namen
    assert g(r"getState\(|this\.setState|\bfoo\b", True) == ["getState", "setState", "foo"]
    assert g(r"foo\s*=|bar\(id\)|new Graph", True) == ["foo", "bar", "Graph"]
    assert g("def foo(", False) == ["foo"] and g("1p3pCharging", False) == ["1p3pCharging"]
    assert g("0\\.2\\.0", True) == [] and g("sale.*from", True) == [] and g("a - b", False) == []


def test_patterns_stay_fast_on_strange_lines():
    import time
    t = time.monotonic()
    for z in ("public " * 40, "a " * 149, "\t" * 299, "x.y." * 70, "<" * 299, "(" * 299, "static a, " * 28):
        for rel in ("a.js", "a.cs", "a.php", "a.c", "a.sql", "a.abap"):
            suche._rang("zzz", rel, z), suche._rang("a", rel, z)
    assert time.monotonic() - t < 2
