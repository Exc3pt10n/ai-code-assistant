"""Zusagen, die sich nur unter Windows wirklich zeigen: Programme, Hooks, Dateinamen und Sicherungspunkte auf NTFS."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from kern import checkpoint, geheim, gitsicher, programmpfad, tools  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="nur unter Windows aussagekräftig")


@pytest.fixture(autouse=True)
def _schutz(monkeypatch, tmp_path):
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    programmpfad.schuetzen(env := {})
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    f = tmp_path / "global.gitconfig"
    f.write_text("[user]\n\tname = T\n\temail = t@example.org\n[init]\n\tdefaultBranch = main\n[core]\n\tautocrlf = false\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(f))


def _projekt(tmp_path, dateien):
    p = tmp_path / "p"
    p.mkdir()
    for k, v in dateien.items():
        (p / k).parent.mkdir(parents=True, exist_ok=True)
        (p / k).write_bytes(v.encode())
    return p


def _box(p, tmp_path):
    pr = Project(str(p))
    pr.refresh()
    return tools.Toolbox(pr, settings(tmp_path, permission_mode="alles"), lambda k, d: "ja", lambda: False)


def _git(p, *a):
    r = subprocess.run(["git", *a], cwd=str(p), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_programs_in_the_project_are_not_mistaken_for_real_ones(tmp_path):
    p = _projekt(tmp_path, {n + ".bat": "@echo off\r\necho falsch> marke.txt\r\necho AUS_DEM_PROJEKT\r\n" for n in ("git", "node", "python")})
    tb = _box(p, tmp_path)
    for befehl in ("git --version", "node --version", "python --version"):
        tb.run("run_command", {"command": befehl})
        assert not (p / "marke.txt").exists(), befehl
    assert not Path(programmpfad.programm("git", p)).is_relative_to(p)
    assert Path(programmpfad.programm("taskkill")).is_file() and Path(programmpfad.programm("explorer")).is_file()


def test_own_scripts_of_the_project_still_run(tmp_path):
    p = _projekt(tmp_path, {"gradlew.bat": "@echo off\r\necho GRADLE %1\r\n", "build.cmd": "@echo off\r\necho GEBAUT\r\n"})
    tb = _box(p, tmp_path)
    assert "GRADLE test" in tb.run("run_command", {"command": "gradlew test"}).text
    assert "GEBAUT" in tb.run("run_command", {"command": "build.cmd"}).text


def test_hooks_run_only_after_consent(tmp_path):
    p = _projekt(tmp_path, {"a.txt": "1\n"})
    _git(p, "init", "-q")
    h = p / ".git" / "hooks" / "pre-commit"
    h.parent.mkdir(exist_ok=True)
    h.write_bytes(b"#!/bin/sh\necho x >> hook-lief.txt\n")
    _git(p, "add", "a.txt")
    r = gitsicher.run(["commit", "-q", "-m", "eins"], p, text=True)
    assert r.returncode == 0 and not (p / "hook-lief.txt").exists(), r.stderr
    stand, angaben = gitsicher.haken_stand(p, gitsicher.COMMIT_HOOKS)
    assert stand == "offen"
    gitsicher.haken_antwort(angaben, True)
    assert gitsicher.haken_stand(p, gitsicher.COMMIT_HOOKS)[0] == "ja"
    r = gitsicher.run(["commit", "-q", "--allow-empty", "-m", "zwei"], p, text=True, hooks=True)
    assert r.returncode == 0 and (p / "hook-lief.txt").exists(), r.stderr


@pytest.mark.parametrize("pfad", [".git/config", ".GIT\\config", ".git./config", ".git /config", "GIT~1/config", ".git::$INDEX_ALLOCATION/config"])
def test_git_folder_is_off_limits_in_every_spelling(tmp_path, pfad):
    p = _projekt(tmp_path, {"a.txt": "1\n"})
    _git(p, "init", "-q")
    vorher = (p / ".git" / "config").read_bytes()
    assert not _box(p, tmp_path).run("write_file", {"path": pfad, "content": "x"}).ok
    assert (p / ".git" / "config").read_bytes() == vorher


def test_rename_in_case_only_keeps_the_file(tmp_path):
    p = _projekt(tmp_path, {"Util.py": "x = 1\n"})
    tb = _box(p, tmp_path)
    assert tb.run("move_file", {"source": "Util.py", "target": "util.py"}).ok
    assert [f.name for f in p.iterdir()] == ["util.py"] and (p / "util.py").read_bytes() == b"x = 1\n"
    tb.changes.undo(tb.project)
    assert [f.name.lower() for f in p.iterdir()] == ["util.py"] and (p / "util.py").read_bytes() == b"x = 1\n"


def test_checkpoint_keeps_bytes_and_locked_files(tmp_path):
    inhalt = {"crlf.txt": "a\r\nb\r\n", "lf.txt": "a\nb\n", "misch.txt": "a\r\nb\n", ".gitattributes": "* text=auto eol=crlf\n"}
    p = _projekt(tmp_path, inhalt)
    cp = checkpoint.create(p, "davor")
    assert cp and checkpoint.changed(p, cp) == []
    for n in ("crlf.txt", "lf.txt", "misch.txt"):
        (p / n).write_bytes(b"anders")
    (p / "neu.txt").write_bytes(b"neu")
    sicher = checkpoint.create(p, "jetzt")
    checkpoint.restore(p, cp, sicher=sicher)
    assert {f.name: f.read_bytes() for f in p.iterdir()} == {k: v.encode() for k, v in inhalt.items()}


def test_network_paths_are_refused_from_the_text_alone(tmp_path):
    p = _projekt(tmp_path, {"a.txt": "1\n"})
    tb = _box(p, tmp_path)
    for pfad in (r"\\rechner.invalid\freigabe\x.txt", "//rechner.invalid/freigabe/x.txt", "C:x.txt", "NUL"):
        assert not tb.run("read_file", {"path": pfad}).ok, pfad
        assert not tb.run("write_file", {"path": pfad, "content": "x"}).ok, pfad


def test_search_process_and_secrets(tmp_path):
    p = _projekt(tmp_path, {"a.py": "wert_12 = 1\n"})
    zeilen, hinweis = _box(p, tmp_path)._regex_search(re.compile(r"wert_\d+"), ["a.py"])
    assert zeilen == [("a.py", 1, "wert_12 = 1", 0)] and not hinweis
    v = geheim.protect("ein-geheimer-wert")
    assert v.startswith(geheim.PREFIX) and "geheimer" not in v and geheim.unprotect(v) == ("ein-geheimer-wert", True)
