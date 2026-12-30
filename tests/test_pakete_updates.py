"""0.58.0: Pakete nachschlagen, Updates der Bots mergen, eingespielte Migrationen schützen, Fassungen mit GitHub vergleichen."""
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import fassungsvergleich, migrationen, paketinfo, updates, web  # noqa: E402
from kern.github import GitHubError  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402
from test_geplant import Backend, git  # noqa: E402


def lege(ordner, dateien):
    for n, t in dateien.items():
        (ordner / n).parent.mkdir(parents=True, exist_ok=True)
        (ordner / n).write_text(t if isinstance(t, str) else json.dumps(t), encoding="utf-8", newline="\n")
    return ordner


# ---------------------------------------------------------------- package_info
def luecke(nr, fest, name="domutils"):
    return {"id": nr, "aliases": ["CVE-2026-1"], "summary": "Endlose Schleife", "database_specific": {"severity": "HIGH"}, "affected": [
        {"package": {"name": name, "ecosystem": "npm"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, *([{"fixed": fest}] if fest else [])]}]}]}


@pytest.fixture
def netz(monkeypatch):
    """Paketverzeichnis und osv.dev nachgestellt; gibt die Adressen zurück."""
    welt = SimpleNamespace(gefragt=[], luecken={}, npm={"neueste": "4.1.2", "license": "BSD-2-Clause"}, osv_weg=False)

    def fetch(url, max_chars=0, should_stop=None, roh=False, daten=None):
        welt.gefragt.append((url, daten))
        if daten is not None:
            if welt.osv_weg:
                raise web.WebError("Seite nicht erreichbar")
            return {"text": json.dumps({"vulns": welt.luecken.get(daten["version"], [])})}
        v = url.rpartition("/")[2]
        return {"text": json.dumps({"version": welt.npm["neueste"] if v == "latest" else v, "license": welt.npm["license"]})}
    monkeypatch.setattr(web, "fetch", fetch)
    return welt


LOCK = {"packages": {"": {}, "node_modules/domutils": {"version": "3.0.1"}, "node_modules/css-select": {"version": "5.1.0", "dependencies": {"domutils": "^3.0.1"}}}}


def test_package_info_answers_everything_in_one_step(tmp_path, netz):
    p = lege(tmp_path / "p", {"package.json": {"dependencies": {"css-select": "^5"}}, "package-lock.json": LOCK})
    netz.luecken = {"3.0.1": [luecke("GHSA-a", "3.1.0"), luecke("GHSA-b", "3.0.5")], "3.1.0": [luecke("GHSA-c", "3.2.2")]}
    fragen = []
    tb = Toolbox(Project(p), settings(tmp_path), lambda k, d: fragen.append(d["host"]) or "immer", lambda: False)
    r = tb.run("package_info", {"name": "domutils"})
    assert r.ok, r.text
    assert "css-select@5.1.0 needs ^3.0.1" in r.text and "In this project: 3.0.1" in r.text and "Newest version: 4.1.2" in r.text
    assert "Lowest version without known vulnerabilities: 3.2.2." in r.text          # die erste Behebung hatte selbst eine Lücke
    assert "commercial use allowed" in r.text and "CVE-2026-1 (high)" in r.text
    assert fragen == ["registry.npmjs.org", "api.osv.dev"]
    netz.luecken = {"3.0.1": [luecke("GHSA-a", "")]}
    assert "No version that fixes all" in tb.run("package_info", {"name": "domutils"}).text
    netz.osv_weg = True
    assert "Do not say that there are none" in tb.run("package_info", {"name": "domutils"}).text


def test_package_info_asks_nobody_after_a_no(tmp_path, netz):
    p = lege(tmp_path / "p", {"package.json": {}, "package-lock.json": LOCK})
    r = Toolbox(Project(p), settings(tmp_path), lambda k, d: "nein", lambda: False).run("package_info", {"name": "domutils"})
    assert "3.0.1" in r.text and netz.gefragt == []
    tb = Toolbox(Project(p), settings(tmp_path), lambda k, d: "ja", lambda: False)
    for boese in ({"name": "../../x"}, {"name": "a b"}, {"name": "domutils", "version": "../1"}, {"name": "x", "registry": "evil"}):
        assert not tb.run("package_info", boese).ok
    assert netz.gefragt == []


def test_installed_versions_of_each_registry(tmp_path):
    p = lege(tmp_path, {
        "bun.lock": '{\n  "packages": {\n    "domutils": ["domutils@4.1.2", "", {}, "sha512-x"],\n    "a/domutils": ["domutils@3.1.0", "", {}, "x"],\n'
                    '    "htmlparser2": ["htmlparser2@8.0.2", "", { "dependencies": { "domutils": "^3.0.1" } }, "x"],\n  }\n}\n',
        "package.json": {"overrides": {"domutils": "4.1.2"}},
        "Addin/packages.config": '<packages>\n  <package id="DeviceId" version="6.11.0" targetFramework="net48" />\n</packages>',
        "Core/Core.csproj": '<Project><ItemGroup><PackageReference Include="ClosedXML" Version="0.105.0" /></ItemGroup></Project>',
        "requirements.txt": "Typing_Extensions==4.15.0\n", "composer.lock": {"packages": [{"name": "a/b", "version": "v1.2.0"}]}})
    d = [x.relative_to(p).as_posix() for x in p.rglob("*") if x.is_file()]
    da, wer = paketinfo.installiert(p, "npm", "domutils", d)
    assert da == ["3.1.0", "4.1.2"] and wer == ["package.json itself (overrides): 4.1.2", "htmlparser2@8.0.2 needs ^3.0.1"]
    assert paketinfo.installiert(p, "nuget", "deviceid", d)[0] == ["6.11.0"] and paketinfo.installiert(p, "nuget", "ClosedXML", d)[0] == ["0.105.0"]
    assert paketinfo.installiert(p, "pypi", "typing-extensions", d)[0] == ["4.15.0"]
    assert paketinfo.installiert(p, "composer", "a/b", d)[0] == ["1.2.0"]
    assert set(paketinfo.arten(p, d)) == {"npm", "nuget", "pypi"}


@pytest.mark.parametrize("lizenz, was", [("MIT", "allowed"), ("(MIT OR GPL-3.0)", "allowed"), ("MIT AND Apache-2.0", "allowed"), ("MIT AND GPL-3.0-only", "copyleft"),
                                         ("LGPL-2.1-or-later", "copyleft"), ("", "UNCLEAR"), ("SEE LICENSE IN EULA.txt", "UNCLEAR"), ("BUSL-1.1", "UNCLEAR")])
def test_unknown_licences_are_never_called_allowed(lizenz, was):
    assert was in paketinfo.urteil(lizenz)
    assert ("allowed" in paketinfo.urteil(lizenz)) == (was == "allowed")


@pytest.mark.skipif(not os.environ.get("GITHUB_ACTIONS"), reason="fragt npm und osv.dev, nur auf GitHub")
def test_real_answers_of_npm_and_osv(tmp_path):
    p = lege(tmp_path / "p", {"package.json": {"dependencies": {"axios": "0.21.0"}}, "package-lock.json": {"packages": {"node_modules/axios": {"version": "0.21.0"}}}})
    r = Toolbox(Project(p), settings(tmp_path), lambda k, d: "ja", lambda: False).run("package_info", {"name": "axios"})
    if "could not be checked" in r.text or "nicht erreichbar" in r.text:
        pytest.skip("osv.dev oder npm antwortet gerade nicht")
    assert r.ok and "Licence: MIT" in r.text and "GHSA-" in r.text, r.text
    ziel = re.search(r"Lowest version without known vulnerabilities: ([\d.]+)", r.text)
    assert ziel and paketinfo.nr(ziel[1]) > paketinfo.nr("0.21.0"), r.text


def test_versions_compare_as_numbers():
    assert sorted(["1.10.0", "1.9.0", "1.10.0-beta.1", "2.0"], key=paketinfo.nr) == ["1.9.0", "1.10.0-beta.1", "1.10.0", "2.0"]


# ---------------------------------------------------------------- /updates
class GitHub:
    token, web = "t", "https://github.com"

    def __init__(self):
        self.gemergt, self.prs, self.stand, self.autoren = [], [], {}, {}

    def dazu(self, nr, titel, bot="dependabot[bot]", autor=None, repo="n/r", **stand):
        self.prs.append({"number": nr, "title": titel, "body": "", "user": {"login": bot}, "head": {"repo": {"full_name": repo}}})
        self.autoren[nr] = [bot, *([autor] if autor else [])]
        self.stand[nr] = {"state": "open", "sha": f"sha{nr}", "base": "main", "draft": False, "konflikt": False, "art": "squash", "rot": [], "offen": [], "gruen": 3,
                          "bekannt": True, "gesperrt": False, "aenderungen": [], **stand}

    def _alle_seiten(self, pfad):
        return self.prs if pfad.endswith("state=open") else [{"author": {"login": a}, "committer": {"login": "web-flow"}, "commit": {"verification": {"verified": True}}} for a in self.autoren[int(pfad.split("/")[-2])]]

    def pr_stand(self, full, nr):
        return dict(self.stand[nr])

    def merge_abweichung(self, alt, neu):
        return "" if alt["sha"] == neu["sha"] else "ein neuer Commit"

    def mergen(self, full, nr, sha, art):
        if nr == 9:
            raise GitHubError("405", 405)
        self.gemergt.append((nr, sha))


def lauf(g, waehlen, **s):
    karten = []

    def ask(art, d):
        karten.append(d["questions"][0])
        return waehlen(d["questions"][0]) if callable(waehlen) else waehlen
    agent = SimpleNamespace(settings=s, toolbox=SimpleNamespace(ask=ask, should_stop=lambda: False))
    return updates.ausfuehren(agent, "n/r", g), karten


def test_only_green_bot_updates_can_be_chosen_and_merged():
    g = GitHub()
    g.dazu(1, "Bump axios from 1.21.1 to 1.22.0")
    g.dazu(2, "Bump typescript from 5.9.3 to 6.0.0")
    g.dazu(3, "Bump rot from 1.0.0 to 1.0.1", rot=["test"])
    g.dazu(4, "Bump läuft from 1.0.0 to 1.0.1", offen=["test"])
    g.dazu(5, "Bump ungeprüft from 1.0.0 to 1.0.1", gruen=0)
    g.dazu(6, "Bump angefasst from 1.0.0 to 1.0.1", autor="mensch")
    g.dazu(7, "Von einem Menschen", bot="mensch")
    g.dazu(8, "Bump fork from 1.0.0 to 1.0.1", repo="x/r")
    g.dazu(9, "Bump neun from 1.0.0 to 1.0.1")
    text, karten = lauf(g, lambda f: json.dumps([[o["label"] for o in f["options"]] + ["#3 Bump rot from 1.0.0 to 1.0.1"]]))
    assert [o["label"][:2] for o in karten[0]["options"]] == ["#1", "#2", "#9"] and karten[0]["multi"]
    assert "Hauptversion" in karten[0]["options"][1]["description"]
    assert g.gemergt == [(1, "sha1"), (2, "sha2")] and "#7" not in text and "#8" not in text
    assert "- #9: 405" in text


def test_nothing_is_merged_without_a_clear_yes():
    g = GitHub()
    g.dazu(1, "Bump axios from 1.21.1 to 1.22.0")
    for antwort in ("nein", "", None, json.dumps(["ja, alle"]), json.dumps([[]]), json.dumps({"#1": 1})):
        lauf(g, antwort)
    lauf(g, lambda f: 1 / 0, unattended=True)
    lauf(g, lambda f: 1 / 0, work_mode="chat")

    def neuer_commit(f):
        g.stand[1]["sha"] = "anders"
        return json.dumps([[f["options"][0]["label"]]])
    assert "neuer Commit" in lauf(g, neuer_commit)[0]
    assert g.gemergt == []


def test_the_author_alone_does_not_make_a_bot():
    def commit(autor="dependabot[bot]", committer="web-flow", gueltig=True):
        return {"author": {"login": autor}, "committer": committer and {"login": committer}, "commit": {"verification": {"verified": gueltig}}}

    def vom_bot(*commits):
        return updates.nur_vom_bot(SimpleNamespace(_alle_seiten=lambda pfad: list(commits)), "n/r", 1)
    assert vom_bot(commit()) and vom_bot(commit(), commit("renovate[bot]", "renovate[bot]"))
    assert not vom_bot(commit(), commit(gueltig=False))
    assert not vom_bot(commit(committer="jemand"))                     # eigene gültige Unterschrift, Adresse des Bots
    assert not vom_bot(commit(committer=None)) and not vom_bot({"author": {"login": "dependabot[bot]"}})
    assert not vom_bot() and not vom_bot(*[commit()] * updates.MAX_COMMITS)


def test_size_of_the_jump():
    assert updates.grosser_sprung("Bump a from 1.2.3 to 1.3.0", "") is False
    assert updates.grosser_sprung("Bump a from 0.2.3 to 0.3.0", "") is True
    assert updates.grosser_sprung("Bump the prod group with 2 updates", "Updates `a` from 1.0.0 to 1.0.1\nUpdates `b` from 7.1 to 8.0") is True
    assert updates.grosser_sprung("Bump the prod group", "") is None


# ---------------------------------------------------------------- Migrationen
@pytest.mark.parametrize("pfad, ja", [("drizzle/migrations/0189_audit.sql", True), ("db/migrate/20260101120000_x.rb", True), ("prisma/migrations/20260101_init/migration.sql", True),
                                      ("sql/migration/V2__namen.sql", True), ("drizzle/migrations/meta/0001_snapshot.json", False), ("scripts/db-migrate.mjs", False),
                                      ("src/migrations/index.ts", False), ("docs/0001_x.sql", False)])
def test_what_counts_as_a_migration(pfad, ja):
    assert migrationen.ist_migration(pfad) == ja


def test_applied_migrations_are_held_once_and_new_ones_stay_free(tmp_path):
    p = lege(tmp_path / "p", {"db/migrations/0001_start.sql": "create table a (id int);\n"})
    git(p, "init", "-q", "-b", "main")
    git(p, "config", "core.autocrlf", "false")
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "Start")
    git(p, "switch", "-q", "-c", "neu")
    tb = Toolbox(Project(p), settings(tmp_path, permission_mode="alles"), lambda k, d: "ja", lambda: False)
    alt, neu = "db/migrations/0001_start.sql", "db/migrations/0002_b.sql"
    assert tb.run("write_file", {"path": neu, "content": "create table b (id int);\n"}).ok
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "b")
    assert tb.run("edit_file", {"path": neu, "old_text": "b (id int)", "new_text": "b (id bigint)"}).ok
    tb.run("read_file", {"path": alt})
    a = {"path": alt, "old_text": "id int", "new_text": "id bigint"}
    r = tb.run("edit_file", a)
    assert not r.ok and "new migration" in r.text and "id int" in (p / alt).read_text(encoding="utf-8")
    assert tb.run("edit_file", a).ok                                  # der Nutzer will es so
    git(p, "commit", "-q", "-am", "alte geändert")
    assert migrationen.geaendert(p, "main") == [alt]
    (p / alt).write_text("create table a (id int);\n", encoding="utf-8", newline="\n")
    git(p, "commit", "-q", "-am", "zurück")
    assert migrationen.geaendert(p, "main") == []


# ---------------------------------------------------------------- Fassungen
WF = """on: [push, pull_request]
env:
  BUN_VERSION: 1.4.4
jobs:
  t:
    strategy:
      matrix:
        php: ['8.5']
        node-version: [22.x, 24.x]
    steps:
      - uses: a/b@v1
        with:
          php-version: ${{ matrix.php }}
          bun-version: ${{ env.BUN_VERSION }}
          node-version: ${{ matrix.node-version }}
          python-version: ">=3.10"
"""


def test_versions_on_github_are_read_and_compared(tmp_path, monkeypatch):
    lege(tmp_path, {".github/workflows/ci.yml": WF, ".github/workflows/release.yml": "on: push\njobs:\n  x:\n    with:\n      go-version: 1.20\n",
                    ".nvmrc": "v18\n", ".python-version": "3.12\n"})
    assert fassungsvergleich.verlangt(tmp_path) == {"php": ["8.5"], "bun": ["1.4.4"], "node": ["22", "24"], "python": ["3.12"]}
    da = {"php": "8.3.6", "bun": "1.4.5", "node": "24.1.0", "python": ""}
    monkeypatch.setattr(fassungsvergleich, "hier", lambda n, root: da[n])
    assert fassungsvergleich.abweichungen(tmp_path) == [("PHP", "8.3.6", "8.5")]
    assert "PHP 8.3.6 here, 8.5 there" in fassungsvergleich.hinweis(tmp_path)
    da["php"] = "8.5.1"
    assert fassungsvergleich.hinweis(tmp_path) == ""
    assert fassungsvergleich.verlangt(tmp_path / "leer") == {}


# ---------------------------------------------------------------- im Agenten
def test_command_and_tool_are_wired(tmp_path, monkeypatch):
    from kern import github
    from kern.agent import Agent
    p = lege(tmp_path / "p", {"package.json": {}})
    events = []
    a = Agent(Project(p), Backend([]), settings(tmp_path, num_ctx=65536), events.append)
    assert "package_info" in {t["function"]["name"] for t in a._tools()}
    a.settings.values["num_ctx"] = 4096
    a._turn_text = "Mach die Überschrift blau"
    assert "package_info" not in {t["function"]["name"] for t in a._tools()}
    a._turn_text = "Welche Lizenz hat axios?"
    assert "package_info" in {t["function"]["name"] for t in a._tools()}
    monkeypatch.setattr(github.GitHub, "repo_name", lambda self, root: "n/r")
    monkeypatch.setattr(github.GitHub, "_req", lambda self, *a, **k: ([], {}))
    a.settings.values["github_token"] = "t0ken"
    a.run_turn("/updates")                                            # ohne Modell: Backend([]) hätte keine Antwort
    assert "n/r" in a.history[-1]["content"] and "Dependabot" in a.history[-1]["content"], events[-3:]


@pytest.mark.skipif(os.name == "nt", reason="Shell-Skript als Programm")
def test_programs_from_the_project_are_not_started(tmp_path, monkeypatch):
    p = lege(tmp_path / "p", {".nvmrc": "99", "bin/node": f"#!/bin/sh\ntouch '{tmp_path}/lief'\necho v1.2.3\n"})
    (p / "bin/node").chmod(0o755)
    monkeypatch.setenv("PATH", str(p / "bin"))
    assert fassungsvergleich.hinweis(p) == "" and not (tmp_path / "lief").exists()


POETRY = ('[[package]]\nname = "requests"\nversion = "2.31.0"\ndescription = "HTTP"\nfiles = [\n    {file = "requests-2.31.0.tar.gz", hash = "sha256:x"},\n]\n\n'
          '[package.dependencies]\ncertifi = ">=2017.4.17"\nurllib3 = ">=1.21.1,<3"\n\n[[package]]\nname = "urllib3"\nversion = "2.0.7"\n\n'
          '[metadata]\nlock-version = "2.0"\n')
UV = ('version = 1\n\n[[package]]\nname = "httpx"\nversion = "0.27.0"\nsource = { registry = "https://pypi.org/simple" }\ndependencies = [\n'
      '    { name = "anyio" },\n    { name = "h11", marker = "python_version > \'3\'" },\n]\n\n[[package]]\nname = "anyio"\nversion = "4.4.0"\n')
YARN = ('# yarn lockfile v1\n\n\n"@babel/core@^7.0.0", "@babel/core@^7.1.0":\n  version "7.24.0"\n  dependencies:\n    semver "^6.3.1"\n\n'
        'semver@^6.3.1:\n  version "6.3.1"\n\nsemver@^7.0.0, semver@^7.5.0:\n  version "7.6.0"\n')
BERRY = ('__metadata:\n  version: 8\n\n"@babel/core@npm:^7.0.0":\n  version: 7.24.0\n  dependencies:\n    semver: "npm:^6.3.1"\n  languageName: node\n\n'
         '"semver@npm:^6.3.1":\n  version: 6.3.1\n  bin:\n    semver: bin/semver.js\n\n"app@workspace:.":\n  version: 0.0.0-use.local\n')
PNPM = ("lockfileVersion: '9.0'\n\nimporters:\n  .:\n    dependencies:\n      semver:\n        specifier: ^6.3.1\n        version: 6.3.1\n\npackages:\n\n"
        "  '@babel/core@7.24.0':\n    resolution: {integrity: x}\n\n  semver@6.3.1:\n    resolution: {integrity: x}\n\n  semver-diff@4.0.0:\n    resolution: {integrity: x}\n\n"
        "snapshots:\n\n  '@babel/core@7.24.0(supports-color@8.1.1)':\n    dependencies:\n      semver: 6.3.1\n\n  semver@6.3.1: {}\n")


@pytest.mark.parametrize("datei, inhalt, name, fassung, verlangt", [
    ("poetry.lock", POETRY, "urllib3", ["2.0.7"], ["poetry.lock: 2.0.7", "requests@2.31.0 needs it"]),
    ("poetry.lock", POETRY, "Requests", ["2.31.0"], ["poetry.lock: 2.31.0"]),
    ("uv.lock", UV, "anyio", ["4.4.0"], ["uv.lock: 4.4.0", "httpx@0.27.0 needs it"]),
    ("Pipfile.lock", {"_meta": {}, "default": {"requests": {"version": "==2.31.0"}}, "develop": {}}, "requests", ["2.31.0"], ["Pipfile.lock: 2.31.0"]),
    ("requirements.txt", "# flask ist gut\nflask>=2.0,<4 ; python_version > '3'  # Web\nflask-login==1.0\n", "flask", [], ["requirements.txt: >=2.0,<4"]),
    ("requirements-dev.txt", "uvicorn[standard]==0.30.1 --hash=sha256:x\n", "uvicorn", ["0.30.1"], ["requirements-dev.txt: ==0.30.1"]),
    ("pyproject.toml", '[project]\nname = "flask"\nkeywords = ["flask"]\ndependencies = ["requests[socks]>=2.31"]\n', "flask", [], []),
    ("pyproject.toml", '[project]\nname = "x"\ndependencies = ["requests[socks]>=2.31"]\n', "requests", [], ["pyproject.toml (dependencies): >=2.31"]),
    ("pyproject.toml", '[tool.poetry.group.dev.dependencies]\npytest = {version = "^8.0", extras = ["x"]}\n', "pytest", [], ["pyproject.toml (dev): ^8.0"]),
])
def test_python_projects_with_a_lock_file_or_a_range(tmp_path, datei, inhalt, name, fassung, verlangt):
    if datei == "pyproject.toml" and sys.version_info < (3, 11):
        pytest.skip("tomllib gibt es ab Python 3.11")
    lege(tmp_path, {datei: inhalt})
    assert paketinfo.installiert(tmp_path, "pypi", name, [datei]) == (fassung, verlangt)


@pytest.mark.parametrize("datei, inhalt, fassungen, verlangt", [
    ("yarn.lock", YARN, ["6.3.1", "7.6.0"], ["@babel/core@7.24.0 needs ^6.3.1"]), ("yarn.lock", BERRY, ["6.3.1"], ["@babel/core@7.24.0 needs ^6.3.1"]),
    ("pnpm-lock.yaml", PNPM, ["6.3.1"], ["@babel/core@7.24.0 needs 6.3.1"])])
def test_yarn_and_pnpm(tmp_path, datei, inhalt, fassungen, verlangt):
    lege(tmp_path, {datei: inhalt, "package.json": {"dependencies": {"semver": "^6.3.1"}}})
    assert paketinfo.installiert(tmp_path, "npm", "semver", ["package.json", datei]) == (fassungen, ["package.json itself (dependencies): ^6.3.1", *verlangt])
    assert paketinfo.installiert(tmp_path, "npm", "@babel/core", ["package.json", datei])[0] == ["7.24.0"]


def test_nuget_version_as_element_or_first_attribute(tmp_path):
    lege(tmp_path, {"a.csproj": '<Project><ItemGroup><PackageReference Include="Andere" />\n<PackageReference Include="Newtonsoft.Json">\n  <Version>12.0.1</Version>\n'
                                '</PackageReference><PackageReference Version="1.2.3" Include="Serilog" /><!-- <PackageReference Include="Alt" Version="1.0" /> --></ItemGroup></Project>'})
    da = {n: paketinfo.installiert(tmp_path, "nuget", n, ["a.csproj"])[0] for n in ("newtonsoft.json", "Serilog", "Andere", "Alt")}
    assert da == {"newtonsoft.json": ["12.0.1"], "Serilog": ["1.2.3"], "Andere": [], "Alt": []}


def test_a_range_is_not_reported_as_not_installed(tmp_path, netz):
    lege(tmp_path, {"requirements.txt": "flask>=2.0\n"})
    text, _ = paketinfo.nachsehen(tmp_path, ["requirements.txt"], "pypi", "flask", "", lambda url: "no")
    assert "not installed" not in text and "no exact version is recorded" in text and "requirements.txt: >=2.0" in text
