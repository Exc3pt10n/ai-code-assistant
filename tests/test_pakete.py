"""Selbst gebaute Pakete landen außerhalb des Projekts (kern/pakete.py)."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import angebot, gitchat, pakete  # noqa: E402
from test_angebot import app, biete  # noqa: E402,F401

NAME = "demo-1.0.0.tgz"


def git(root, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *a], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(app):                                                     # noqa: F811
    git(app.root, "init", "-q")
    (app.root / "bau.py").write_text("import sys\nfor z in sys.argv[2:]: open(z, 'wb').write(sys.argv[1].encode())\n")
    git(app.root, "add", "-A")
    git(app.root, "commit", "-q", "-m", "x")
    app.agent.toolbox.settings.update(permission_mode="alles")
    return app


def baue(app, *ziele, inhalt="eins", art="npm run pack"):          # noqa: F811
    """Ein Bau-Befehl ohne npm: Der Name steht nur in der Ausgabe von echo."""
    return app.agent.toolbox.run("run_command", {"command": f'echo {art} && "{sys.executable}" bau.py {inhalt} {" ".join(ziele)}'})


def test_package_leaves_no_open_change(repo):
    r = baue(repo, NAME)
    ziel = pakete.ordner(repo.root) / NAME
    assert r.ok and str(ziel) in r.text and ziel.read_bytes() == b"eins"
    assert gitchat.changed_files(repo.root) == [] and repo.root not in ziel.parents
    [ev] = r.ereignisse()
    assert ev["dateien"][0]["path"] == str(ziel) and angebot.finden([ev], ev["id"], 0) == ziel.resolve()
    r = baue(repo, NAME, inhalt="zwei")                            # gleiche Fassung noch einmal: ersetzt, keine zweite Karte
    assert ziel.read_bytes() == b"zwei" and not r.ereignisse() and str(ziel) in r.text


def test_model_can_offer_it_later(repo):
    baue(repo, NAME)
    ziel = pakete.ordner(repo.root) / NAME
    [ev] = biete(repo, NAME, str(ziel))
    assert [d["path"] for d in ev["dateien"]] == [str(ziel)]
    assert repo.angebotene_datei(ev["id"], 0).read_bytes() == b"eins"
    (ziel.parent.parent / "fremd.tgz").write_text("x")
    for p in (str(ziel.parent.parent / "fremd.tgz"), "../fremd.tgz", str(ziel.parent), "..", str(ziel.parent / ".." / "fremd.tgz")):
        assert not repo.agent.toolbox.run("offer_file", {"paths": [p]}).ok


def test_what_stays_in_the_project(repo):
    (repo.root / ".gitignore").write_text("ignoriert-*\n")
    (repo.root / "alt-1.0.0.tgz").write_text("lag schon da")
    git(repo.root, "add", ".gitignore")
    r = baue(repo, "ignoriert-1.0.0.tgz", "iobroker.cortex-0.0.2.tgz", "daten.tgz")
    assert not r.ereignisse() and "moved the built package" not in r.text
    assert all((repo.root / n).is_file() for n in ("ignoriert-1.0.0.tgz", "alt-1.0.0.tgz", "iobroker.cortex-0.0.2.tgz", "daten.tgz"))
    r = baue(repo, NAME, art="kopiere")                            # kein Bau-Befehl
    assert not r.ereignisse() and (repo.root / NAME).is_file()


def test_two_packages_with_the_same_name(repo):
    (repo.root / "a").mkdir()
    (repo.root / "b").mkdir()
    (repo.root / "bau.py").write_text("for z in 'ab': open(z + '/x-1.0.0.tgz', 'w').write(z)\n")
    r = baue(repo)
    assert len(r.ereignisse()[0]["dateien"]) == 1 and (repo.root / "b" / "x-1.0.0.tgz").read_text() == "b"


def test_locked_target_keeps_the_package(repo, monkeypatch):
    def kaputt(*a):
        raise PermissionError("gesperrt")
    monkeypatch.setattr(pakete.os, "replace", kaputt)
    r = baue(repo, NAME)
    assert r.ok and not r.ereignisse() and (repo.root / NAME).read_bytes() == b"eins"
    assert not list(pakete.ordner(repo.root).glob("*"))


def test_unattended_and_without_git(repo):
    repo.agent.toolbox.settings.values["unattended"] = True
    r = baue(repo, NAME)
    assert (repo.root / NAME).is_file(), r.text
    assert pakete.stand(repo.root.parent) is None and pakete.wegraeumen(repo.root.parent, None) == {}


@pytest.mark.parametrize("befehl, baut", [
    ("npm pack", True), ("npm.cmd pack --silent", True), ("cd x && npm --prefix sub pack", True), ("npm run build:vsix", True),
    ("npx vsce package", True), ("npx @vscode/vsce package", True), ("python -m build --wheel", True), ("dotnet pack -c Release", True),
    ("python setup.py sdist bdist_wheel", True), ("uv build", True), ("npm test", False), ("npm install lodash", False),
    ("curl -O https://x.example/a-1.0.0.tgz", False), ('copy "C:\\x\\a-1.0.0.tgz" release', False), ("git status", False)])
def test_build_commands(befehl, baut):
    assert bool(pakete.BAUT.search(befehl)) is baut


@pytest.mark.skipif(not shutil.which("npm"), reason="npm fehlt")
def test_real_npm_pack(repo):
    (repo.root / "package.json").write_text('{"name": "iobroker.probe", "version": "0.0.2", "files": ["bau.py"]}')
    git(repo.root, "add", "-A")
    git(repo.root, "commit", "-q", "-m", "y")
    r = repo.agent.toolbox.run("run_command", {"command": "npm pack"})
    assert r.ok, r.text
    assert (pakete.ordner(repo.root) / "iobroker.probe-0.0.2.tgz").is_file() and gitchat.changed_files(repo.root) == []
