"""Tests in Unterordnern finden, Testbefehl je Projekt festlegen, go vet in mehreren Modulen, psql-Befehle in SQL-Dateien."""
import json
import shutil

import pytest

from kern import lint, sqldialekt, testbefehl
from kern.agent import Agent
from tests.test_core import FakeBackend, _mkproj, settings

GO = {"backend/a/go.mod": "module a\n\ngo 1.21\n", "backend/a/x.go": "package a\n\nfunc Zwei() int { return 2 }\n",
      "backend/a/x_test.go": 'package a\n\nimport "testing"\n\nfunc TestZwei(t *testing.T) {\n\tif Zwei() != 2 {\n\t\tt.Fatal("falsch")\n\t}\n}\n',
      "backend/b/go.mod": "module b\n\ngo 1.21\n", "backend/b/y.go": "package b\n"}


@pytest.fixture(autouse=True)
def daten(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "daten"))


def test_go_modules_in_subfolders(tmp_path):
    p = _mkproj(tmp_path / "p", {**GO, "tools/hilfe.py": "x = 1\n", "third_party/c/go.mod": "module c\n", "third_party/c/c_test.go": "package c\n"})
    assert p.detect_test_command() == "go test -C backend/a ./..."          # b hat keine Tests, third_party ist fremd
    assert p.detect_check_command() == "go vet -C backend/a ./... && go vet -C backend/b ./..."


def test_phpunit_npm_and_cargo_in_subfolders(tmp_path, monkeypatch):
    monkeypatch.setattr(testbefehl, "finde", lambda n, root: None)
    p = _mkproj(tmp_path / "p", {"mein plugin/phpunit.xml.dist": "<phpunit/>", "mein plugin/composer.json": "{}", "mein plugin/tests/ATest.php": "<?php\n",
                                 "ui/package.json": json.dumps({"scripts": {"test": "node --test"}}),
                                 "ui/teil/package.json": json.dumps({"scripts": {"test": "node --test"}}),
                                 "kern/Cargo.toml": "[package]\n", "kern/src/lib.rs": "#[test]\nfn a() {}\n"})
    assert p.detect_test_command() == ('cargo test --manifest-path kern/Cargo.toml && phpunit -c "mein plugin/phpunit.xml.dist" && npm --prefix ui test')


def test_installed_phpunit_joins_the_tests_of_the_main_folder(tmp_path, monkeypatch):
    p = _mkproj(tmp_path / "p", {"package.json": "{}", "tests/a.test.js": "", "plugin/phpunit.xml.dist": "<phpunit/>", ".gitignore": "vendor/\n"})
    monkeypatch.setattr(testbefehl, "finde", lambda n, root: "/usr/bin/" + n)
    assert p.detect_test_command() == "node --test"            # ohne PHPUnit stünde sonst „Testwerkzeug fehlt“ statt des Ergebnisses da
    (p.root / "plugin/vendor/bin").mkdir(parents=True)
    (p.root / "plugin/vendor/bin/phpunit").write_text("", encoding="utf-8")
    assert p.detect_test_command() == "node --test && php plugin/vendor/bin/phpunit -c plugin/phpunit.xml.dist"


def test_main_folder_stays_as_it_was(tmp_path):
    p = _mkproj(tmp_path / "p", {"go.mod": "module p\n", "a_test.go": "package p\n", **GO})
    assert p.detect_test_command() == "go test ./..."


def test_own_command_wins_and_can_be_taken_back(tmp_path):
    p = _mkproj(tmp_path / "p", {"tools/check_all.py": "print('ok')\n"})
    q = _mkproj(tmp_path / "q", {"test_a.py": "def test_a(): pass\n"})
    assert p.detect_test_command() is None
    testbefehl.festlegen(p.root, "  python tools/check_all.py ")
    assert p.detect_test_command() == "python tools/check_all.py" and p.verify_command() == ("python tools/check_all.py", "tests")
    assert p.detect_test_command(erkannt=True) is None and q.detect_test_command() == "python -m pytest -q"
    kopie = _mkproj(tmp_path / "kopie", {"a.py": "x = 1\n"})
    kopie.quelle = str(p.root)                                  # geplanter Lauf in einer getrennten Kopie
    assert kopie.detect_test_command() == "python tools/check_all.py"
    testbefehl.festlegen(p.root, "")
    assert p.detect_test_command() is None


def test_own_command_is_one_line_and_never_loses_others(tmp_path):
    for schlecht in ("a\nb", "a\tb", "x" * 600):
        with pytest.raises(ValueError):
            testbefehl.festlegen(tmp_path, schlecht)
    testbefehl._datei().parent.mkdir(parents=True, exist_ok=True)
    testbefehl._datei().write_text("{kaputt", encoding="utf-8")
    assert testbefehl.eigener(tmp_path) == ""
    with pytest.raises(ValueError):
        testbefehl.festlegen(tmp_path, "make test")
    assert testbefehl._datei().read_text(encoding="utf-8") == "{kaputt"


def test_new_command_reaches_the_model_in_a_running_chat(tmp_path):
    p = _mkproj(tmp_path / "p", {"a.py": "x = 1\n"})
    ag = Agent(p, FakeBackend(["eins", "zwei"]), settings(tmp_path), lambda e: None)
    ag.run_turn("Was macht a.py?")
    testbefehl.festlegen(p.root, "python pruefe_alles.py")
    ag.run_turn("Und noch einmal?")
    assert "pruefe_alles.py" not in ag.backend.seen[0][0][0]["content"] and "Test command: `python pruefe_alles.py`" in ag.backend.seen[1][0][0]["content"]


@pytest.mark.skipif(not shutil.which("go"), reason="go nicht installiert")
def test_go_vet_names_the_file_from_the_project_folder(tmp_path):
    p = _mkproj(tmp_path / "p", GO)
    neu = 'package b\n\nimport "fmt"\n\nfunc F() { fmt.Printf("%d", "x") }\n'
    (p.root / "backend/b/y.go").write_text(neu, encoding="utf-8")
    changes = {"backend/b/y.go": (GO["backend/b/y.go"], neu)}
    name, funde = lint.lint_go(p.root, changes, {"backend/b/y.go": {5}})
    assert name == "go vet" and [(f.path, f.line) for f in funde] == [("backend/b/y.go", 5)]


def test_psql_commands_are_no_syntax_errors():
    pytest.importorskip("sqlglot")
    sql = "\\set pw `echo \"$PW\"`\n\\echo 'los'\nALTER USER a WITH PASSWORD :'pw';\nSELECT 1::int;\n"
    assert sqldialekt.check(sql, "postgres")[1] == []
    kaputt = sqldialekt.check(sql + "SELECT FROM WHERE x x x;\n", "postgres")[1]
    assert kaputt and kaputt[0][0] == 5                          # echte Fehler bleiben, mit der richtigen Zeile


def test_backslash_inside_a_string_is_kept():
    text = "\\set a 1\nSELECT 'x\n\\echo kein Befehl\n', $$\n\\d\n$$; -- it's\n\\q\n"
    aus = sqldialekt._ohne_psql(text).split("\n")
    assert aus[0] == "" and aus[2] == "\\echo kein Befehl" and aus[4] == "\\d" and aus[6] == ""


def test_postgres_arrays_are_not_taken_for_sql_server():
    pytest.importorskip("sqlglot")
    sql = "UPDATE m SET pfade = ARRAY[pfad] WHERE pfade = '{}';\nDO $$\nDECLARE\n  a uuid;\nBEGIN\n  a := ids[i];\nEND $$;\n"
    assert sqldialekt.detect(sql) == "postgres" and sqldialekt.check(sql, "postgres")[1] == []
    fn = "CREATE FUNCTION f(a uuid, b text default 'x')\nRETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path TO 'public' AS $$\n select true;\n$$;"
    assert sqldialekt.check(fn, "postgres")[1] == []
    assert sqldialekt.detect("SELECT [Name] FROM [dbo].[Kunde]") == "tsql"


@pytest.mark.parametrize("name", ["x$(touch PWN)", "x`touch PWN`", 'x"; touch PWN; "', "x%PATH%"])
def test_folder_names_never_become_commands(tmp_path, name):
    from kern import testbefehl
    files = [f"{o}/{d}" for o in (name, "gut teil") for d in ("go.mod", "a_test.go", "Cargo.toml", "phpunit.xml")]
    befehle = testbefehl.tests_in_unterordnern(tmp_path, files, lambda o: True) + testbefehl.pruefen_in_unterordnern(files)
    assert len(befehle) == 5 and not any("PWN" in b or "%" in b for b in befehle) and 'go vet -C "gut teil" ./...' in befehle
