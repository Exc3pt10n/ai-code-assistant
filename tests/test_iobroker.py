"""ioBroker-Adapter (kern/plugins/iobroker): Version eintragen, Adapter-Dateien prüfen, Repository-Checker."""
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import plugins  # noqa: E402
from kern.github import GitHubError  # noqa: E402
from kern.plugins.iobroker import PLUGIN, dateien as iobroker  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, run_agent, settings  # noqa: E402

NEWS = {s: f"Neu ({s})" for s in iobroker.SPRACHEN}
README = ("# x\n\n## Changelog\n\n<!--\n    Placeholder:\n    ### **WORK IN PROGRESS**\n-->\n\n### 0.2.1 (2026-01-02)\n\n"
          "- (alt) Kleinigkeit\n\n### 0.2.0 (2026-01-01)\n\n- (alt) Start\n\n## License\n\nMIT\n")


def _io(version="0.2.1", versionen=("0.2.1", "0.2.0"), **mehr):
    return {"common": {"name": "demo", "version": version, "news": {v: dict(NEWS) for v in versionen},
                       "titleLang": dict(NEWS), **mehr}, "native": {"liste": [1, 2]}}


def _adapter(tmp_path, version="0.2.1", readme=README, **mehr):
    root = tmp_path / "p"
    (root / "admin/i18n/en").mkdir(parents=True)
    (root / "admin/i18n/de").mkdir(parents=True)
    pkg = {"name": "iobroker.demo", "version": version, **mehr}
    (root / "package.json").write_text(json.dumps(pkg, indent=4), encoding="utf-8")
    (root / "package-lock.json").write_text(json.dumps(
        {"name": "iobroker.demo", "version": version, "packages": {"": {"version": version}, "node_modules/a": {"version": version}}},
        indent=4), encoding="utf-8")
    text = json.dumps(_io(version), indent=4, ensure_ascii=False).replace("[\n            1,\n            2\n        ]", "[1, 2]")
    assert "[1, 2]" in text
    (root / "io-package.json").write_text(text, encoding="utf-8")
    (root / "README.md").write_text(readme, encoding="utf-8")
    for s in ("en", "de"):
        (root / f"admin/i18n/{s}/translations.json").write_text('{"Host": "Host", "Port": "Port"}', encoding="utf-8")
    return root


def _geprueft(root, changes):
    return next(iter(plugins.pruefen(root, changes)), None)


def ersetze(monkeypatch, name, lauf):
    """Werkzeug des Plugins durch eine Nachstellung ersetzen: lauf(app, **Angaben)."""
    monkeypatch.setattr(PLUGIN, "werkzeuge", tuple(replace(w, lauf=lauf) if w.name == name else w for w in PLUGIN.werkzeuge))


def _git(root, *a):
    subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *a], cwd=root, check=True, capture_output=True)


def _repo(root, zweig="fix/a"):
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "start")
    _git(root, "remote", "add", "origin", "https://github.com/anna/ioBroker.demo.git")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "checkout", "-q", "-b", zweig)


class FakeGitHub:
    token = "t"

    def __init__(self, prs=(), kaputt=False):
        self.prs, self.kaputt = prs, kaputt

    def repo_name(self, root):
        return "anna/ioBroker.demo"

    def _req(self, method, path, *a):
        if self.kaputt:
            raise GitHubError("weg")
        return [{"number": n, "head": {"ref": ref, "sha": v, "repo": {"full_name": "anna/ioBroker.demo"}}} for n, ref, v in self.prs], {}

    def read(self, repo, path, ref=""):
        return {"text": json.dumps({"version": ref})}


def _box(root, gh=None, ask=lambda *a, **k: "ja", **kw):
    p = Project(str(root))
    p.refresh()
    tb = Toolbox(p, settings(root.parent, permission_mode="alles", **kw), ask, lambda: False)
    if gh:
        tb._github = lambda: gh
    return tb


def _stand(root):
    d = {n: json.loads((root / n).read_text(encoding="utf-8")) for n in ("package.json", "package-lock.json", "io-package.json")}
    return (d["package.json"]["version"], d["package-lock.json"]["version"], d["package-lock.json"]["packages"][""]["version"],
            d["io-package.json"]["common"]["version"], list(d["io-package.json"]["common"]["news"]))


# ---------------------------------------------------------------- Version eintragen
def test_version_goes_into_all_files_and_nothing_else_changes(tmp_path):
    root = _adapter(tmp_path)
    vorher = (root / "io-package.json").read_text(encoding="utf-8")
    r = _box(root).run("adapter_version", {"version": "patch", "news": NEWS, "changelog": ["- Fixed A", "Fixed B"]})
    assert r.ok and r.summary == "0.2.1 → 0.2.2", r.text
    assert _stand(root) == ("0.2.2",) * 4 + (["0.2.2", "0.2.1", "0.2.0"],)
    assert json.loads((root / "package-lock.json").read_text())["packages"]["node_modules/a"]["version"] == "0.2.1"
    nachher = (root / "io-package.json").read_text(encoding="utf-8")
    assert "[1, 2]" in nachher and set(vorher.splitlines()) - set(nachher.splitlines()) == {'        "version": "0.2.1",'}
    readme = (root / "README.md").read_text(encoding="utf-8")
    kopf = readme.index("### 0.2.2 (")
    assert readme.index("-->") < kopf < readme.index("### 0.2.1 (2026-01-02)")
    assert "- (alt) Fixed A\n- (alt) Fixed B\n\n### 0.2.1" in readme and readme.count("WORK IN PROGRESS") == 1
    assert _geprueft(root, {"package.json": ("{}", (root / "package.json").read_text())}) == ("ioBroker", [])


def test_line_endings_and_undo(tmp_path):
    root = _adapter(tmp_path)
    p = root / "io-package.json"
    p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    alt = p.read_bytes()
    tb = _box(root)
    assert tb.run("adapter_version", {"version": "minor", "news": NEWS}).ok
    assert p.read_bytes().count(b"\n") == p.read_bytes().count(b"\r\n") and b"0.3.0" in p.read_bytes()
    tb.changes.undo(tb.project)
    assert p.read_bytes() == alt


def test_missing_or_untranslated_languages_change_nothing(tmp_path):
    root = _adapter(tmp_path)
    vorher = _stand(root)
    r = _box(root).run("adapter_version", {"version": "patch", "news": {"en": "New"}})
    assert not r.ok and "zh-cn" in r.text and "de" in r.text
    r = _box(root).run("adapter_version", {"version": "patch", "news": {**NEWS, "de": NEWS["en"]}})
    assert not r.ok and "not translated for de" in r.text
    assert not _box(root).run("adapter_version", {"version": "naechste", "news": NEWS}).ok
    assert _stand(root) == vorher


def test_news_as_text_and_other_spellings_of_chinese():
    n = {**NEWS}
    n["zh_CN"] = n.pop("zh-cn")
    assert iobroker.news_lesen(json.dumps(n)) == NEWS


def test_only_seven_news_stay_and_order_is_kept():
    versionen = [f"0.{i}.0" for i in range(12, 3, -1)]
    text, weg = iobroker.news_eintragen(json.dumps(_io("0.12.0", versionen), indent=2), "0.13.0", NEWS)
    assert list(json.loads(text)["common"]["news"]) == ["0.13.0", *versionen[:6]] and weg == 3
    text, _ = iobroker.news_eintragen(json.dumps(_io("0.12.0", versionen[::-1]), indent=2), "0.13.0", NEWS)
    assert list(json.loads(text)["common"]["news"]) == [*versionen[:6][::-1], "0.13.0"]


def test_news_object_is_created_when_missing():
    text, _ = iobroker.news_eintragen('{\n  "common": {\n    "version": "1.0.0"\n  }\n}\n', "1.0.1", NEWS)
    assert json.loads(text)["common"]["news"] == {"1.0.1": NEWS}


@pytest.mark.parametrize("wunsch,aktuell,basis,vergeben,neu", [
    ("patch", "1.2.3", "1.2.3", set(), "1.2.4"), ("minor", "1.2.3", None, set(), "1.3.0"), ("major", "1.2.3", "1.2.3", set(), "2.0.0"),
    ("patch", "1.2.4", "1.2.3", set(), "1.2.4"),            # schon erhöht: bleibt
    ("minor", "1.2.4", "1.2.3", set(), "1.3.0"),            # anheben
    ("patch", "1.3.0", "1.2.3", set(), "1.3.0"),            # nie zurück
    ("minor", "0.20.3", "0.20.3", {"0.21.0"}, "0.22.0"),    # ein anderer PR hat 0.21.0
    ("minor", "0.21.0", "0.20.3", {"0.21.0"}, "0.22.0"),    # beide PRs haben 0.21.0
    ("patch", "1.0.0-beta.2", "1.0.0-beta.2", set(), "1.0.0"),
])
def test_next_version(wunsch, aktuell, basis, vergeben, neu):
    assert iobroker.ziel(wunsch, aktuell, basis, vergeben)[0] == neu


def test_prerelease_order():
    folge = ["1.0.0-alpha.9", "1.0.0-alpha.10", "1.0.0-beta", "1.0.0", "1.0.1"]
    assert sorted(folge[::-1], key=iobroker._zahl) == folge


def test_version_of_another_pull_request_is_skipped_and_second_call_replaces(tmp_path):
    root = _adapter(tmp_path)
    _repo(root)
    gh = FakeGitHub([(75, "feat/x", "0.3.0"), (76, "fix/a", "0.9.0"), (77, "dependabot/y", "0.2.1")])
    tb = _box(root, gh)
    r = tb.run("adapter_version", {"version": "minor", "news": NEWS, "changelog": "One"})
    assert r.ok and r.summary == "0.2.1 → 0.4.0", r.text
    r = tb.run("adapter_version", {"version": "0.3.0", "news": NEWS})
    assert not r.ok and "#75" in r.text
    # Derselbe Zweig noch einmal: Eintrag ersetzen, nicht noch einmal erhöhen
    r = tb.run("adapter_version", {"version": "patch", "news": {s: t + "!" for s, t in NEWS.items()}, "changelog": "Two"})
    assert r.ok and "already raised" in r.text and _stand(root)[4] == ["0.4.0", "0.2.1", "0.2.0"]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "- (anna) Two\n\n### 0.2.1" in readme and "One" not in readme and readme.count("### 0.4.0") == 1
    r = tb.run("adapter_version", {"version": "major", "news": NEWS, "changelog": "Three"})
    assert r.ok and _stand(root)[4] == ["1.0.0", "0.2.1", "0.2.0"] and "0.4.0" not in (root / "README.md").read_text(encoding="utf-8")


def test_github_not_reachable_is_said(tmp_path):
    root = _adapter(tmp_path)
    _repo(root)
    r = _box(root, FakeGitHub(kaputt=True)).run("adapter_version", {"version": "patch", "news": NEWS})
    assert r.ok and "could not be checked" in r.text


def test_rejected_change_writes_nothing(tmp_path):
    root = _adapter(tmp_path)
    vorher = _stand(root)
    tb = _box(root, ask=lambda *a, **k: "nein")
    tb.settings = settings(tmp_path, permission_mode="fragen")
    assert not tb.run("adapter_version", {"version": "patch", "news": NEWS}).ok and _stand(root) == vorher


def test_release_script_sets_the_version_itself(tmp_path):
    root = _adapter(tmp_path, devDependencies={"@alcalzone/release-script": "^5"})
    vorher = _stand(root)
    tb = _box(root)
    r = tb.run("adapter_version", {"version": "patch", "news": {"en": "Fixed A"}})
    assert r.ok and _stand(root) == vorher
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "-->\n\n### **WORK IN PROGRESS**\n\n- (alt) Fixed A\n\n### 0.2.1" in readme
    assert tb.run("adapter_version", {"version": "patch", "news": {"en": "Fixed B"}}).ok
    assert "- (alt) Fixed A\n- (alt) Fixed B\n\n### 0.2.1" in (root / "README.md").read_text(encoding="utf-8")


def test_author_is_not_written_twice():
    text = "# X\n\n## Changelog\n### 0.2.1 (2026-12-01)\n- (anna) Old\n"
    neu = iobroker.readme_eintragen(text, "0.2.2", ["(Anna) Fix: A", "(beta) B"], "anna")
    assert "- (anna) Fix: A\n- (anna) (beta) B\n" in neu


def test_readme_without_changelog_and_first_entry():
    assert iobroker.readme_eintragen("# x\n", "1.0.0", ["a"]) is None
    neu = iobroker.readme_eintragen("# x\n\n## Changelog\n\n## License\nMIT\n", "1.0.0", ["a"])
    assert neu.index("## Changelog") < neu.index("### 1.0.0 (") < neu.index("- a") < neu.index("\n## License\nMIT")


# ---------------------------------------------------------------- Prüfung der Dateien
def _pruefe(root, **neu):
    changes = {}
    for rel, fn in neu.items():
        rel = {"pkg": "package.json", "io": "io-package.json", "readme": "README.md", "de": "admin/i18n/de/translations.json",
               "en": "admin/i18n/en/translations.json"}[rel]
        alt = (root / rel).read_text(encoding="utf-8")
        (root / rel).write_text(fn(alt), encoding="utf-8")
        changes[rel] = (alt, fn(alt))
    return [f"{i.path}: {i.msg}" for i in _geprueft(root, changes)[1]]


def test_version_raised_in_one_file_only(tmp_path):
    funde = "\n".join(_pruefe(_adapter(tmp_path), pkg=lambda t: t.replace("0.2.1", "0.2.2")))
    assert "common.version is 0.2.1" in funde and "package-lock.json: version is 0.2.1" in funde and "README.md: the changelog" in funde


def test_languages_json_and_translations(tmp_path):
    def ohne_de(t):
        d = json.loads(t)
        del d["common"]["news"]["0.2.1"]["de"]
        return json.dumps(d, indent=4)
    assert _pruefe(_adapter(tmp_path / "a"), io=ohne_de) == ["io-package.json: common.news.0.2.1 is missing the languages de."]
    assert "not valid JSON" in _pruefe(_adapter(tmp_path / "b"), io=lambda t: t.replace("[1, 2]", "[1, 2],"))[0]
    funde = _pruefe(_adapter(tmp_path / "c"), en=lambda t: t.replace("}", ', "User": "User"}'))
    assert funde == ['admin/i18n/de/translations.json: 1 text(s) from en/translations.json are missing: "User"']


def test_old_findings_and_other_projects_stay_quiet(tmp_path):
    root = _adapter(tmp_path)
    (root / "README.md").write_text("# x\n\n## Changelog\n### 0.1.0 (2020-01-01)\n- a\n", encoding="utf-8")
    assert _pruefe(root, pkg=lambda t: t.replace("{", '{"description": "x",', 1)) == []
    assert _geprueft(root, {"main.js": ("a", "b")}) is None
    (root / "io-package.json").unlink()
    assert _geprueft(root, {"package.json": ("{}", "{}")}) is None


def test_tools_only_for_adapters(tmp_path):
    root = _adapter(tmp_path)
    s = settings(tmp_path)
    assert [t["function"]["name"] for t in plugins.specs(root, s)] == ["adapter_version", "adapter_check"]
    assert plugins.specs(tmp_path, s) == []
    assert plugins.specs(root, settings(tmp_path, work_mode="chat")) == []


# ---------------------------------------------------------------- Repository-Checker
AUSGABE = """[INFO] Checking repository
FINAL status 'Errors found'


########## SUMMARY of ISSUES ##########


Errors:
[E0036] Something is wrong
[E0036] Something is wrong

Warnings:
[W1032] Many news

Suggestionss:
[S4050] Nice to have

created by repochecker 5.24.5 based on commit abc
"""


def test_read_checker_output():
    assert iobroker.checker_lesen(AUSGABE) == {"E": ["[E0036] Something is wrong"], "W": ["[W1032] Many news"], "S": ["[S4050] Nice to have"]}
    assert iobroker.checker_lesen("npm error network") is None
    assert iobroker.checker_lesen(AUSGABE.replace("E0036", "E0000")) is None


def test_checker_command_only_with_plain_names():
    assert iobroker.checker_befehl("a/b", "fix/x-1").endswith("https://github.com/a/b fix/x-1")
    for zweig in ("a;b", "-x", "a b", "$(x)", "a&b", "a%PATH%", ""):
        assert iobroker.checker_befehl("a/b", zweig) is None


def _mit_checker(tb, monkeypatch, ausgabe=AUSGABE, antwort=None):
    from kern import tools
    gelaufen = []

    def lauf(befehl, timeout=None):
        gelaufen.append(befehl)
        tb._letzte_ausgabe = ausgabe
        return antwort or tools.ToolResult(ausgabe, "Exit 0")
    monkeypatch.setattr(tools.shutil, "which", lambda n: n)
    tb.t_run_command = lauf
    return gelaufen


def _lauf(zweig, status, event="push"):
    return {"head_branch": zweig, "status": status, "conclusion": "success" if status == "completed" else None, "event": event}


class MitLaeufen(FakeGitHub):
    def __init__(self, *laeufe, **kw):
        super().__init__(**kw)
        self.laeufe = laeufe

    def _req(self, method, path, *a):
        super()._req(method, path)
        assert path.startswith("/repos/anna/ioBroker.demo/actions/workflows/test-and-release.yml/runs")
        return {"workflow_runs": list(self.laeufe)}, {}


def test_checker_reports_findings(tmp_path, monkeypatch):
    root = _adapter(tmp_path)
    _repo(root)
    tb = _box(root, MitLaeufen(_lauf("fix/a", "completed")))
    gelaufen = _mit_checker(tb, monkeypatch)
    r = tb.run("adapter_check", {})
    assert not r.ok and "E0036" in r.text and "older than your change" in r.text and len(gelaufen) == 1


@pytest.mark.parametrize("laeufe, startet", [
    ([_lauf("fix/a", "in_progress")], False),
    ([_lauf("fix/a", "queued", "pull_request"), _lauf("fix/a", "completed")], False),
    ([_lauf("v0.2.1", "in_progress"), _lauf("fix/a", "completed")], False),
    ([_lauf("fix/a", "completed"), _lauf("fix/a", "in_progress")], True),       # nur der neueste Lauf zählt
    ([_lauf("fix/b", "in_progress"), _lauf("fix/a", "completed")], True),
    ([], True)])
def test_checker_does_not_wait_for_github(tmp_path, monkeypatch, laeufe, startet):
    root = _adapter(tmp_path)
    _repo(root)
    tb = _box(root, MitLaeufen(*laeufe))
    gelaufen = _mit_checker(tb, monkeypatch)
    r = tb.run("adapter_check", {})
    assert bool(gelaufen) == startet and ("NO result" in r.text) != startet


def test_checker_that_fails_is_no_success(tmp_path, monkeypatch):
    root = _adapter(tmp_path)
    _repo(root)
    tb = _box(root, MitLaeufen(kaputt=True))          # Läufe nicht abfragbar: trotzdem starten
    gelaufen = _mit_checker(tb, monkeypatch, "npm error 404")
    r = tb.run("adapter_check", {})
    assert gelaufen and not r.ok and "NO result" in r.text


@pytest.mark.parametrize("von_selbst", [False, True])
def test_nothing_starts_after_a_push_unless_a_plugin_asks(tmp_path, monkeypatch, von_selbst):
    root = _adapter(tmp_path)
    _repo(root)
    fern = tmp_path / "fern.git"
    subprocess.run(["git", "init", "-q", "--bare", str(fern)], check=True)
    _git(root, "remote", "set-url", "origin", str(fern))
    monkeypatch.setattr("kern.github.GitHub.repo_name", lambda self, r: "anna/ioBroker.demo")
    gerufen = []

    def check(app):
        from kern.tools import ToolResult
        gerufen.append(1)
        return ToolResult("ioBroker repository checker: 1 errors [E0036]", "1 Fehler", ok=False)
    ersetze(monkeypatch, "adapter_check", check)
    if von_selbst:                                    # der Anschluss bleibt für andere Plugins
        monkeypatch.setattr(type(PLUGIN), "nach_hochladen", lambda self, app, pr: ("adapter_check", "[Started by the app.]"), raising=False)
    p = Project(str(root))
    p.refresh()
    be = FakeBackend([("run_command", {"command": "git push -u origin fix/a"}), "Hochgeladen."])
    agent, ev = run_agent(p, tmp_path, be, "Lade den Zweig bitte hoch (git push).")
    assert gerufen == [1] * von_selbst, [e for e in ev if e["type"] in ("step_end", "notice")]
    assert any(e["type"] == "step_start" and e["tool"] == "adapter_check" for e in ev) == von_selbst
    assert any("E0036" in str(m.get("content")) for m in agent.history) == von_selbst
