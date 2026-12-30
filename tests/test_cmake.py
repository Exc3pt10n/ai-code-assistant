"""C und C++ mit CMake: bauen, testen und geänderte Dateien prüfen (kern/cmake.py)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import cmake, lint  # noqa: E402
from kern.project import Project  # noqa: E402

LISTE = ('cmake_minimum_required(VERSION 3.16)\nproject(demo CXX)\nenable_testing()\nadd_library(l src/a.cpp)\ntarget_include_directories(l PUBLIC src)\n'
         'target_compile_definitions(l PUBLIC "NAME=\\"a b\\"")\nadd_executable(t tests/t.cpp)\ntarget_link_libraries(t l)\nadd_test(NAME t COMMAND t)\n')
DATEIEN = {"CMakeLists.txt": LISTE, ".gitignore": "build/\n", "src/a.h": "#pragma once\nint f(int);\n",
           "src/a.cpp": '#include "a.h"\n#include <string>\nstd::string n = NAME;\nint f(int x) { return x + 1; }\n',
           "tests/t.cpp": '#include "a.h"\nint main() { return f(1) == 2 ? 0 : 1; }\n'}


def _projekt(root, dateien=DATEIEN):
    (root / ".git").mkdir(parents=True, exist_ok=True)
    for rel, t in dateien.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(t, encoding="utf-8")
    return root


def _befehl(root):
    p = Project(str(root))
    p.refresh()
    return p.detect_test_command(), p.detect_check_command()


def _eingerichtet(root, name="build", **mehr):
    (root / name).mkdir(parents=True)
    angaben = {"CMAKE_HOME_DIRECTORY": str(root), **mehr}
    (root / name / "CMakeCache.txt").write_text("".join(f"{k}:INTERNAL={v}\n" for k, v in angaben.items()), encoding="utf-8")


@pytest.fixture(autouse=True)
def _suchpfad(monkeypatch):
    monkeypatch.setattr(cmake, "programm", lambda name: name)


def test_first_build_only_where_git_ignores_it(tmp_path):
    root = _projekt(tmp_path / "p")
    test, bau = _befehl(root)
    assert bau.startswith("cmake -S . -B build ") and test.startswith(bau) and "ctest --test-dir build" in test
    (root / ".gitignore").write_text("*.o\n")
    assert _befehl(root) == (None, None)


def test_large_project_is_not_built_unasked(tmp_path):
    files = ["CMakeLists.txt", *(f"src/{i}.cpp" for i in range(cmake.GROSS + 1))]
    root = _projekt(tmp_path / "p")
    assert cmake.testen(root, files) is None and cmake.testen(root, files[:5])
    _eingerichtet(root)
    assert cmake.testen(root, files)


def test_uses_the_existing_build_folder(tmp_path):
    root = _projekt(tmp_path / "p", DATEIEN | {".gitignore": ""})
    _eingerichtet(root, "out/build/x64", CMAKE_CONFIGURATION_TYPES="Debug;Release")
    assert _befehl(root)[0] == "cmake --build out/build/x64 --config Debug --parallel && ctest --test-dir out/build/x64 -C Debug --output-on-failure"
    _eingerichtet(root)
    assert _befehl(root)[1] == "cmake --build build --parallel"
    (root / "build/CMakeCache.txt").write_text("CMAKE_HOME_DIRECTORY:INTERNAL=/anderswo\n")        # kopierter Ordner
    assert "out/build/x64" in _befehl(root)[1]


def test_without_tests_only_a_build(tmp_path):
    root = _projekt(tmp_path / "p", DATEIEN | {"CMakeLists.txt": "project(demo)\n", "third_party/x/CMakeLists.txt": "enable_testing()\n"})
    assert _befehl(root)[0] is None and "--build build" in _befehl(root)[1]


@pytest.mark.parametrize("befehl, erwartet", [
    ("/usr/bin/sccache /usr/bin/g++ -DA=\"b\" -MD -MF a.d -o a.o -c /p/a.cpp", "/usr/bin/g++ -DA=\"b\"     /p/a.cpp -fsyntax-only"),
    ("clang++-18 -Ix -c -o a.o /p/a.cpp", "clang++-18 -Ix   /p/a.cpp -fsyntax-only"),
    ("C:\\LLVM\\bin\\clang-cl.exe /DA /Foa.obj /Fdx.pdb -c /p/a.cpp", "C:\\LLVM\\bin\\clang-cl.exe /DA    /p/a.cpp /Zs")])
def test_same_call_without_output(befehl, erwartet):
    assert " ".join(cmake._nur_pruefen(befehl, "/p/a.cpp", "/p/a.cpp").split()) == " ".join(erwartet.split())
    assert "/p/neu.cpp" in cmake._nur_pruefen(befehl, "/p/a.cpp", "/p/neu.cpp")
    assert cmake._nur_pruefen("python gen.py /p/a.cpp", "/p/a.cpp", "/p/a.cpp") is None


def test_messages_of_all_compilers():
    text = ("a.cpp:3:5: error: 'x' was not declared\nb.cpp(4,2): error: use of undeclared\nc.cpp(5): error C2065: 'x'\n"
            "d.cpp:1:10: fatal error: x.h: No such file\ne.cpp:1:1: warning: no\n")
    assert [(m[1], m[2] or m[3], m[4]) for m in cmake._FEHLER.finditer(text)] == [
        ("a.cpp", "3", None), ("b.cpp", "4", None), ("c.cpp", "5", "C2065"), ("d.cpp", "1", None)]


def test_compiler_runs_only_with_consent(tmp_path, monkeypatch):
    root = _projekt(tmp_path / "p")
    _eingerichtet(root)
    monkeypatch.setattr(cmake, "pruefen", lambda *a: pytest.fail("ohne Freigabe gestartet"))
    hinweise = []
    lint.check(root, {"src/a.cpp": ("", "int x;\n")}, hinweise=hinweise)
    assert len(hinweise) == 1 and "cmake" in hinweise[0]


ECHT = pytest.mark.skipif(os.name == "nt" or not all(map(shutil.which, ("cmake", "ctest", "ninja", "c++"))), reason="cmake, ninja oder Compiler fehlt")


@ECHT
@pytest.mark.parametrize("mit_liste", [True, False])
def test_real_build_and_check(tmp_path, mit_liste):
    root = _projekt(tmp_path / "p q")
    if not mit_liste:                                   # ohne compile_commands.json fragt die App ninja
        subprocess.run(["cmake", "-S", ".", "-B", "build", "-G", "Ninja"], cwd=root, check=True, capture_output=True)
    r = subprocess.run(_befehl(root)[0], shell=True, cwd=root, capture_output=True, text=True)
    assert r.returncode == 0 and "100% tests passed" in r.stdout, r.stdout + r.stderr

    def pruefe(rel, neu):
        alt = (root / rel).read_text() if (root / rel).exists() else None
        (root / rel).write_text(neu)
        funde = lint.check(root, {rel: (alt, neu)}, trust_project=True)[1]
        (root / rel).unlink() if alt is None else (root / rel).write_text(alt)
        return [(i.path, i.line) for i in funde if "C/C++" in i.tool]
    assert pruefe("src/a.cpp", DATEIEN["src/a.cpp"] + "int g() { return gibtsnicht; }\n") == [("src/a.cpp", 5)]
    assert pruefe("src/a.cpp", DATEIEN["src/a.cpp"] + "int g() { return 1; }\n") == []
    assert pruefe("src/b.cpp", '#include "a.h"\nint z = f("x");\n') == [("src/b.cpp", 2)]              # neue Datei
    assert ("tests/t.cpp", 2) in pruefe("src/a.h", "#pragma once\nint anders(int);\n")                  # Kopf bricht andere Datei
