"""Prüfungen mit dem eingebetteten Python (ohne Skript-/Arbeitsordner im Suchpfad) finden die Projektmodule."""
import subprocess
import sys

from kern.aufgaben import shim_cmd


def _projekt(tmp_path):
    (tmp_path / "preise.py").write_text("def netto(x):\n    return x / 1.19\n", encoding="utf-8")
    (tmp_path / "pruef.py").write_text("import sys, preise\nprint('OK', round(preise.netto(119)))\nsys.exit(3)\n",
                                       encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "test_p.py").write_text(
        "import unittest, preise\nclass T(unittest.TestCase):\n    def test(self):\n"
        "        self.assertEqual(round(preise.netto(119)), 100)\n", encoding="utf-8")


def test_isolated_python_misses_project_without_shim(tmp_path):
    _projekt(tmp_path)
    r = subprocess.run([sys.executable, "-I", "pruef.py"], cwd=tmp_path, capture_output=True, text=True)
    assert "ModuleNotFoundError" in r.stderr


def test_shim_finds_project_script_and_unittest(tmp_path):
    _projekt(tmp_path)
    r = subprocess.run(shim_cmd([sys.executable, "-I"]) + ["pruef.py"], cwd=tmp_path, capture_output=True, text=True)
    assert r.stdout.strip() == "OK 100" and r.returncode == 3, r.stderr
    r = subprocess.run(shim_cmd([sys.executable, "-I"]) + ["-m", "unittest"], cwd=tmp_path, capture_output=True,
                       text=True)
    assert r.returncode == 0 and "Ran 1 test" in r.stderr, r.stderr
