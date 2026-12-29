"""/precheck und /submit im ioBroker-Plugin, und Befehle von Plugins allgemein."""
import json
import re
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import befehle, github, plugins, web  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.backends import ChatResult  # noqa: E402
from kern.github import GitHubError  # noqa: E402
from kern.plugins.iobroker import antrag, aufnahme, vorpruefung  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402
from test_iobroker import _adapter, _repo, _stand  # noqa: E402
from test_iobroker_aufnahme import ANLEITUNG, _liste  # noqa: E402

ROLLEN = "### Common\n* `state` - x\n### Values (numbers, read-only)\n" + "".join(f"* `value.r{i}` - x\n" for i in range(60)) + "* ~~`indicator.reachable`~~ - alt\n"
MAIN = "const x = 1;\nsetTimeout(tick, 1000);\nadapter.setObject('a', {common: {role: 'value.erfunden'}});\nconst y = {role: 'state'};\n"
GUT = "Icon ok:\nPASS | 1 | wonderful onStateChange\nSKIP | 3\n- FAIL | [2] | Global timers used | main.js:2, fehlt.js:9 | Use this.setTimeout()\nFAIL | Ohne Ort | nirgends | egal\nNOTE | README short | README.md | Add more"


class Modell:
    """Helfer (mit Werkzeugen) liest einmal und berichtet dann; der zweite Durchgang urteilt."""
    name = "ollama"

    def __init__(self, bericht=GUT, urteil="URTEIL: STIMMT\nGRUND: yes"):
        self.bericht, self.urteil, self.gefragt = bericht, urteil, []

    def ps(self):
        return []

    def chat(self, model, messages, tools, num_ctx, on_token, should_stop):
        r = ChatResult(prompt_tokens=1, completion_tokens=1, prompt_ms=1, gen_ms=1, total_ms=1)
        frage = messages[-1]["content"]
        if tools and messages[-1]["role"] == "user":
            self.gefragt.append(frage)
            r.tool_calls = [{"id": "1", "name": "read_file", "arguments": {"path": "main.js"}}]
        elif tools:
            r.content = self.bericht
        else:
            self.gefragt.append(frage)
            r.content = self.urteil
        return r


class GitHubFake:
    """Merkt sich, was geschrieben wird."""
    def __init__(self, offen=()):
        self.token, self.offen, self.geschrieben = "t", list(offen), []

    def repo_name(self, root):
        return "anna/ioBroker.demo"

    def repo_info(self, full):
        return {"full_name": full, "default_branch": "master" if full == aufnahme.REPO else "main"}

    def read(self, full, path="", ref=""):
        return {"text": json.dumps({"common": {"extIcon": "https://raw.githubusercontent.com/anna/ioBroker.demo/main/admin/demo.png", "type": "energy"}})}

    def _req(self, art, pfad, body=None):
        assert art == "GET"
        return ({"sha": "f" * 40} if "/commits/" in pfad else {"items": self.offen}), {}

    def vorschlagen(self, *a):
        self.geschrieben.append(a)
        return {"number": 7, "html_url": "https://github.com/ioBroker/ioBroker.repositories/pull/7"}


@pytest.fixture
def lage(tmp_path, monkeypatch):
    root = _adapter(tmp_path)
    (root / "main.js").write_text(MAIN, encoding="utf-8")
    _repo(root)
    monkeypatch.setattr(vorpruefung, "data_dir", lambda: tmp_path / "daten")
    netz = {aufnahme.ANLEITUNG: ANLEITUNG, aufnahme.ROLLEN: ROLLEN, "latest": _liste("alpha"), "stable": _liste("alpha", version="1.0.0"),
            "npm": {"dist-tags": {"latest": "0.2.1"}, "versions": {"0.2.1": {}}, "time": {"0.2.1": "2026-01-01T00:00:00Z"}}, "checker": "SUMMARY of ISSUES\n"}

    def fetch(url, max_chars=0, should_stop=None, roh=False):
        assert roh
        schluessel = "stable" if url.endswith("dist-stable.json") else "latest" if url.endswith("dist.json") else "npm" if "registry" in url else url
        text = netz[schluessel]
        if text is None:
            e = web.WebError("404")
            e.status = 404
            raise e
        return {"text": text if isinstance(text, str) else json.dumps(text), "shortened": False}
    monkeypatch.setattr(web, "fetch", fetch)
    monkeypatch.setattr(antrag.shutil, "which", lambda n: n)
    gh = GitHubFake()

    def lauf(text, modell=None, antwort="ja", **kw):
        p = Project(str(root))
        p.refresh()
        ev = []

        def ereignis(e):
            ev.append(e)
            if e["type"] == "permission":
                threading.Timer(0.02, ag.answer_permission, (e["id"], antwort if e["kind"] == "vorschlag" else "ja")).start()
        ag = Agent(p, modell or Modell(), settings(tmp_path, permission_mode="alles", **kw), ereignis)
        ag.toolbox._github = lambda: gh

        def befehl(self, zeile, timeout=0):
            self._letzte_ausgabe = netz["checker"]
            from kern.tools import ToolResult
            return ToolResult(netz["checker"], "ok")
        monkeypatch.setattr(type(ag.toolbox), "t_run_command", befehl)
        ag.run_turn(text)
        antworten = "\n".join(str(m["content"]) for m in ag.history if m["role"] == "assistant")
        return ev, antworten, ag
    lauf.root, lauf.netz, lauf.gh, lauf.daten = root, netz, gh, tmp_path / "daten" / "iobroker"
    return lauf


# ---------------------------------------------------------------- Befehle von Plugins
def test_commands_only_in_matching_projects(tmp_path, lage):
    s = settings(tmp_path)
    assert {c["name"] for c in plugins.befehle(lage.root, s)} == {"precheck", "submit"}
    assert {(c["quelle"], c["plugin"]) for c in plugins.befehle(lage.root, s)} == {("plugin", "ioBroker")}      # Kennzeichnung in der Liste
    assert plugins.befehl(lage.root, s, "/precheck fast")[0] == "precheck"
    assert not plugins.befehle(None, s) and not plugins.befehle(tmp_path, s)
    assert plugins.befehl(lage.root, s, "/unbekannt") is None
    s.update(plugins_aus=["iobroker"])
    assert not plugins.befehle(lage.root, s)
    assert not {b.name for p in plugins.alle() for b in p.befehle} & {*befehle.BUILTIN, *befehle.FRUEHER}


@pytest.mark.parametrize("root, einst, grund", [("fremd", {}, "passt nicht zu diesem Projekt"), ("adapter", {"plugins_aus": ["iobroker"]}, "ausgeschaltet"),
                                                ("adapter", {"unattended": True}, "nur in der App")])
def test_command_that_cannot_run_says_why_and_never_reaches_the_model(tmp_path, lage, root, einst, grund):
    """28.12.2026: Das Modell bekam den nackten Text „/submit“ und dachte sich etwas aus."""
    ordner = tmp_path / "fremd"
    ordner.mkdir()
    (ordner / "a.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(str(lage.root if root == "adapter" else ordner))
    p.refresh()
    ev, modell, s = [], Modell(), settings(tmp_path, permission_mode="alles")
    s.values.update(einst)
    Agent(p, modell, s, ev.append).run_turn("/submit")
    assert grund in ev[-1]["error"] and not modell.gefragt


# ---------------------------------------------------------------- /precheck
def test_precheck_confirms_findings_and_writes_the_report(lage):
    vorher, m = _stand(lage.root), Modell()
    ev, text, ag = lage("/precheck", m, num_ctx=8192)
    assert ev[-1]["error"] is None and "**1 Fund zu beheben**" in text and "`main.js:2`" in text and "fehlt.js" not in text
    bericht = next(lage.daten.glob("AdapterReview_demo_*.md")).read_text(encoding="utf-8")
    assert "- [x] Icon\n" in bericht and "[x] Timers" not in bericht and "onStateChange" not in bericht and "according to the model\n\nDynamic Object Validation" in bericht and "about these parts of the guide: File names" in bericht and "- [ ] Global timers used" in bericht and "#### Not confirmed: Ohne Ort" in bericht
    assert "AI Code Assistant with test-model" in bericht and "#### README short" in bericht
    assert any(f.endswith("1 = Icon\n2 = Timers\n3 = Dynamic Object Validation\n4 = File names") for f in m.gefragt)
    assert "TaskCreate" not in "".join(m.gefragt) and any("Nie melden." in f for f in m.gefragt)
    assert any("2 | setTimeout(tick, 1000);" in f and "Claim: Global timers used" in f for f in m.gefragt)
    assert _stand(lage.root) == vorher and ev[-1]["stats"]["model_calls"] >= 3


def test_same_finding_from_two_parts_counts_once(lage, monkeypatch):
    monkeypatch.setattr(aufnahme, "portionen", lambda a, n: [[x] for x in a.abschnitte])
    m = Modell()
    _, text, _ = lage("/precheck", m)
    assert sum("one part of the official review guide" in f for f in m.gefragt) > 1 and "**1 Fund zu beheben**" in text


def test_precheck_drops_what_the_second_look_rejects(lage):
    _, text, _ = lage("/precheck", Modell(urteil="URTEIL: FALSCH\nGRUND: no"))
    assert "**Keine offenen Funde**" in text and "Global timers" not in text
    assert "- [x] Timers" in vorpruefung.letzter("demo")["bericht"]


def test_fast_precheck_only_looks_at_old_findings(lage):
    assert "Es gibt keinen früheren Bericht" in lage("/precheck fast")[0][-1]["error"]
    lage("/precheck")
    m = Modell("FIXED | timers are cleared")
    _, text, _ = lage("/precheck fast", m)
    assert "Von den früheren Funden sind 1 erledigt und 0 offen" in text and "**Keine offenen Funde**" in text
    assert len(m.gefragt) == 1 and vorpruefung.letzter("demo")["funde"] == [] and "- Global timers used: fixed" in vorpruefung.letzter("demo")["bericht"]


def test_unreadable_answer_never_counts_as_fixed_or_checked(lage):
    ev, _, _ = lage("/precheck", Modell("Alles prima!"))
    assert "keinen Abschnitt" in ev[-1]["error"] and not lage.daten.exists()
    lage("/precheck")
    _, text, _ = lage("/precheck fast", Modell("Sieht gut aus."))
    assert "0 erledigt und 1 offen" in text and "**Nicht vollständig:**" in text


def test_changed_guide_stops(lage):
    lage.netz[aufnahme.ANLEITUNG] = "# neu"
    assert "neuen Aufbau" in lage("/precheck")[0][-1]["error"]


def test_role_facts(lage):
    f = vorpruefung.rollen_fakten(lage.root, vorpruefung.rollen_lesen(ROLLEN))
    assert "- value.erfunden (main.js:3): NOT in the official list" in f and "- state (main.js:4): Common" in f
    assert "deprecated" in vorpruefung.rollen_lesen(ROLLEN)["indicator.reachable"]


def test_roles_in_tests_and_samples_are_no_facts(lage):
    for rel in ("src/lib/a.test.ts", "src/lib/fixtures/b.ts", "src/lib/c.ts"):
        (lage.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (lage.root / rel).write_text(f"const x = {{role: 'level.{Path(rel).name[0]}'}};\n", encoding="utf-8")
    f = vorpruefung.rollen_fakten(lage.root, vorpruefung.rollen_lesen(ROLLEN))
    assert "level.c (" in f and "level.a" not in f and "level.b" not in f


def test_object_dump(lage):
    (lage.root / "demo.0.json").write_text("{}", encoding="utf-8")
    lage.netz["checker"] = '@@objekte{"n": 5, "e": [{"code": "E1001", "message": "a"}, {"code": "E1001", "message": "b"}], "w": []}'
    _, text, _ = lage("/precheck demo.0.json")
    assert "Object structure: E1001" in text and "(2 times)" in text
    assert "gibt es nicht" in lage("/precheck fehlt.json")[0][-1]["error"]


# ---------------------------------------------------------------- /submit
def _karte(ev):
    return next((e for e in ev if e["type"] == "permission" and e["kind"] == "vorschlag"), None)


def test_submit_latest_after_consent(lage):
    lage("/precheck")
    ev, text, _ = lage("/submit")
    k, (repo, datei, neu, basis, zweig, titel, body, kommentar) = _karte(ev), lage.gh.geschrieben[0]
    assert (repo, datei, basis, titel) == (aufnahme.REPO, "sources-dist.json", ("master", "f" * 40), "Add demo to latest")
    assert json.loads(neu)["demo"]["type"] == "energy" and re.fullmatch(r"demo-latest-\d{8}-\d{6}", zweig)
    assert k["body"] == body and k["comment"] == kommentar and "Global timers used" in kommentar and '"demo": {' in k["aenderung"]
    assert "pull/7" in text and "demo.0.json" in text and "Offene Funde darin: 1" in text


def test_nothing_is_published_without_a_yes(lage):
    ev, text, _ = lage("/submit", antwort="nein")
    assert _karte(ev) and not lage.gh.geschrieben and "Nicht beantragt" in text


@pytest.mark.parametrize("aendern, sagt", [
    ({"npm": None}, "noch nicht auf npm"),
    ({"latest": _liste("alpha", "demo"), "stable": _liste("alpha", "demo", version="0.2.1")}, "nichts zu beantragen"),
    ({"latest": _liste("alpha", "demo")}, "Test-Thread"),
    ({"checker": "SUMMARY of ISSUES\n [E2001] Bluefox was not found\n"}, "E2001"),
    ({"checker": "abgestürzt"}, "lief nicht durch"),
    ({"checker": "AxiosError: Request failed with status code 403"}, "60 Abfragen je Stunde")])
def test_submit_says_what_is_missing(lage, aendern, sagt):
    lage.netz.update(aendern)
    ev, text, _ = lage("/submit")
    assert sagt in text and not _karte(ev) and not lage.gh.geschrieben


def test_submit_does_not_wait_for_running_checks(lage, monkeypatch):
    monkeypatch.setattr(antrag.werkzeuge, "github_prueft_noch", lambda app, repo, zweig: (repo, zweig) == ("anna/ioBroker.demo", "main"))
    ev, text, _ = lage("/submit")
    assert "laufen noch Prüfungen" in text and "lief nicht durch" not in text and not _karte(ev)


def test_submit_stable_with_forum_and_update(lage):
    lage.netz["latest"] = _liste("alpha", "demo")
    forum = "https://forum.iobroker.net/topic/1/test"
    ev, _, _ = lage(f"/submit {forum}")
    assert lage.gh.geschrieben[0][1] == "sources-dist-stable.json" and forum in _karte(ev)["body"]
    lage.netz["stable"] = _liste("alpha", "demo", version="0.1.0")
    ev, _, _ = lage("/submit")
    assert _karte(ev)["title"] == "Update demo from 0.1.0 to 0.2.1 in stable" and "0.1.0" in _karte(ev)["aenderung"]


def test_young_version_waits_unless_told(lage):
    import datetime
    jetzt = datetime.datetime.now(datetime.timezone.utc).isoformat()
    lage.netz.update(latest=_liste("alpha", "demo"), stable=_liste("alpha", "demo", version="0.1.0"),
                     npm={"dist-tags": {"latest": "0.2.1"}, "versions": {"0.2.1": {}}, "time": {"0.2.1": jetzt}})
    assert "noch keine 7 Tage" in lage("/submit")[1] and not lage.gh.geschrieben
    lage("/submit trotzdem")
    assert len(lage.gh.geschrieben) == 1


def test_open_request_is_found_but_not_a_similar_name(lage):
    lage.gh.offen = [{"number": 3, "title": "Add demo-plus to latest", "html_url": "u3"}]
    assert _karte(lage("/submit")[0])
    lage.gh.offen.append({"number": 4, "title": "Add ioBroker.demo to latest", "html_url": "u4"})
    assert "[#4](u4)" in lage("/submit")[1]


# ---------------------------------------------------------------- GitHub
class Rest(github.GitHub):
    def __init__(self, ablauf):
        super().__init__("t")
        self.rufe, self.ablauf = [], ablauf

    def user(self):
        return {"login": "anna"}

    def _req(self, art, pfad, body=None, **k):
        self.rufe.append((art, pfad.split("?")[0], body))
        for teil, antwort in self.ablauf:
            if teil in f"{art} {pfad}":
                a = antwort.pop(0) if len(antwort) > 1 else antwort[0]
                if isinstance(a, Exception):
                    raise a
                return a, {}
        raise AssertionError(pfad)


def test_fork_branch_file_and_request(monkeypatch):
    monkeypatch.setattr(github, "FORK_PAUSE", 0)
    g = Rest([("/forks", [{"full_name": "anna/kopie"}]), ("/git/refs", [GitHubError("noch nicht", 404), {}]), ("GET /repos/anna/kopie/contents", [{"sha": "alt"}]),
              ("PUT ", [{}]), ("/pulls", [{"number": 5, "html_url": "u"}]), ("/comments", [GitHubError("nein", 403)])])
    pr = g.vorschlagen("iobroker/x", "a.json", "ä", ("master", "s" * 40), "z", "T", "B", "K")
    assert pr["number"] == 5 and pr["ohne_kommentar"] == "nein"
    assert [r[:2] for r in g.rufe] == [("POST", "/repos/iobroker/x/forks"), ("POST", "/repos/anna/kopie/git/refs"), ("POST", "/repos/anna/kopie/git/refs"),
                                      ("GET", "/repos/anna/kopie/contents/a.json"), ("PUT", "/repos/anna/kopie/contents/a.json"),
                                      ("POST", "/repos/iobroker/x/pulls"), ("POST", "/repos/iobroker/x/issues/5/comments")]
    assert g.rufe[1][2] == {"ref": "refs/heads/z", "sha": "s" * 40} and g.rufe[5][2]["head"] == "anna:z" and g.rufe[4][2]["branch"] == "z"


def test_failed_branch_opens_no_request(monkeypatch):
    monkeypatch.setattr(github, "FORK_PAUSE", 0)
    g = Rest([("/forks", [{"full_name": "anna/kopie"}]), ("/git/refs", [GitHubError("weg", 404)])])
    with pytest.raises(GitHubError):
        g.vorschlagen("iobroker/x", "a.json", "ä", ("master", "s" * 40), "z", "T")
    assert not any("/pulls" in r[1] or r[0] == "PUT" for r in g.rufe)
