"""H5: /review und /security – Funde suchen und jeden am echten Code nachprüfen."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import befehle, projekttexte, review  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.backends import BackendError, ChatResult  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import settings  # noqa: E402

CODE = "def schnitt(werte):\n    return sum(werte) / len(werte)\n\n\ndef netto(b):\n    return b / 1.19\n"


class Modell:
    """Antwortet je nach Aufgabe: suchen(prompt) oder pruefen(prompt)."""
    name = "ollama"

    def __init__(self, suchen, pruefen=lambda p: "URTEIL: STIMMT"):
        self.suchen, self.pruefen, self.seen = suchen, pruefen, []

    def chat(self, model, messages, tools, num_ctx, on_token, should_stop):
        p = messages[-1]["content"]
        assert tools is None                      # ohne Werkzeuge kann die Prüfung nichts ändern
        self.seen.append(p)
        fn = self.pruefen if "Another reviewer claims" in p else self.suchen
        t = fn(p) if callable(fn) else fn
        if isinstance(t, Exception):
            raise t
        on_token(t)
        return ChatResult(content=t, prompt_tokens=10, completion_tokens=5, prompt_ms=1, gen_ms=1, total_ms=2)

    @property
    def nachgeprueft(self):
        return [p for p in self.seen if "Another reviewer claims" in p]


def git(root, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "core.autocrlf=false", *a],
                   cwd=root, check=True, capture_output=True)


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "p"
    (root / "app").mkdir(parents=True)
    (root / "app" / "rechnung.py").write_text(CODE, encoding="utf-8", newline="\n")
    return Project(str(root))


@pytest.fixture
def gitproj(proj):
    git(proj.root, "init", "-q", "-b", "main")
    git(proj.root, "add", "-A")
    git(proj.root, "commit", "-qm", "eins")
    return Project(str(proj.root))


def lauf(proj, tmp_path, be, text="/review app/rechnung.py", **kw):
    events = []
    ag = Agent(proj, be, settings(tmp_path, permission_mode="alles", **kw), events.append)
    ag.run_turn(text)
    assert events[0]["type"] == "turn_start" and events[-1]["type"] == "turn_end" and not ag.busy
    return ag, events, "".join(e["delta"] for e in events if e["type"] == "text")


def test_funde_werden_nachgeprueft_und_falsche_verworfen(proj, tmp_path):
    vorher = {p: p.read_bytes() for p in proj.root.rglob("*.py")}

    def pruefen(p):
        if "Division" in p.split("Claim", 1)[1].split("\n")[0]:
            return "URTEIL: STIMMT\nZEILE: 2\nBELEG: return sum(werte) / len(werte)\nSCHWERE: hoch\nGRUND: Leere Liste."
        return "URTEIL: FALSCH\nGRUND: 1.19 ist der richtige Satz."
    be = Modell("mittel | app/rechnung.py:1 | Division durch 0 bei leerer Liste | Vorher prüfen\n"
                "hoch | rechnung.py:6 | Falscher Steuersatz | 0.19 nehmen\n"
                "hoch | gibtsnicht.py:3 | Erfunden | weg\n"
                "gering | app/rechnung.py:900 | Zeile erfunden | weg", pruefen)
    ag, events, text = lauf(proj, tmp_path, be)
    assert events[-1]["error"] is None and events[-1]["result"]["changed"] == 0
    assert events[-1]["stats"]["model_calls"] == 3 == len(be.seen)      # erfundene Stellen kosten keinen Aufruf
    assert "**1 Fund** (1 hoch)" in text and "**1. hoch** · `app/rechnung.py:2` – Division durch 0" in text
    assert "return sum(werte) / len(werte)" in text and "Vorschlag: Vorher prüfen" in text
    oben, unten = text.split("verworfen", 1)
    assert "Steuersatz" not in oben and "Steuersatz" in unten and "1.19 ist der richtige Satz" in unten
    assert "Nicht nachgeprüft" not in text
    assert {p: p.read_bytes() for p in proj.root.rglob("*.py")} == vorher
    # Der Bericht steht im Verlauf, damit „Behebe Fund 1“ danach funktioniert
    assert [m["role"] for m in ag.history] == ["user", "assistant"] and "Division" in ag.history[1]["content"]
    assert ag._task_text == ""


def test_unklares_und_falsche_belege_gelten_als_nicht_nachgeprueft(proj, tmp_path):
    antworten = iter(["Hm, schwer zu sagen.", "URTEIL: STIMMT\nBELEG: gibt_es_nicht(42)\n"])
    be = Modell("hoch | app/rechnung.py:2 | Division durch 0 | x\nmittel | app/rechnung.py:6 | Rundung fehlt | y",
                lambda p: next(antworten))
    _, _, text = lauf(proj, tmp_path, be)
    assert "Kein bestätigter Fund" in text
    assert text.index("### Nicht nachgeprüft") < text.index("Division durch 0") < text.index("Rundung fehlt")
    assert "Beleg steht nicht in der Datei" in text


def test_obergrenze_an_aufrufen(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    zeilen = "".join(f"wert_{i} = berechne({i})\n" for i in range(1500))
    for n in range(12):
        (root / f"m{n:02}.py").write_text(zeilen, encoding="utf-8")

    def suchen(p):
        pfad = p.split("=== ", 1)[1].split("\n")[0]
        return "\n".join(f"mittel | {pfad}:{i * 50 + 1} | Problem Nummer {pfad}{i} | x" for i in range(30))
    be = Modell(suchen)
    _, events, text = lauf(Project(str(root)), tmp_path, be, "/review alles")
    assert len(be.seen) - len(be.nachgeprueft) == review.MAX_SUCHE
    assert len(be.nachgeprueft) == review.MAX_NACHPRUEFEN and len(be.seen) <= review.MAX_AUFRUFE
    assert "### Nicht nachgeprüft" in text and "**Nicht angesehen**" in text and "`m11.py`" in text


@pytest.mark.parametrize("antwort", [
    '```json\n[{"severity": "high", "file": "app/rechnung.py", "line": 2, "description": "Division durch 0"}]\n```',
    '{"findings": [{"Schwere": "hoch", "Datei": "rechnung.py:2", "Problem": "Division durch 0"}]}',
    "| Schwere | Ort | Problem | Vorschlag |\n|---|---|---|---|\n| **hoch** | `app/rechnung.py:2` | Division durch 0 | a |",
    "1. **Hoch** – `rechnung.py:2`: Division durch 0",
    "- hoch | app\\rechnung.py | Zeile 2 | Division durch 0 | prüfen",
    "hoch | 2 | Division durch 0 | prüfen",
    "HOCH – app/rechnung.py, Zeile 2: Division durch 0",
    "<think>hoch | x.py:1 | Quatsch | y</think>high | app/rechnung.py:2-3 | Division durch 0 | z",
])
def test_schlecht_geformte_antworten(antwort):
    funde, klar = review.funde_lesen(antwort, ["app/rechnung.py"])
    assert klar and [(f.schwere, f.pfad, f.zeile) for f in funde] == [("hoch", "app/rechnung.py", 2)]
    assert "Division durch 0" in funde[0].problem


def test_keine_funde_und_unlesbare_antwort(proj, tmp_path):
    assert review.funde_lesen("KEINE FUNDE", ["a.py"]) == ([], True)
    assert review.funde_lesen("Es gibt keine echten Probleme.", ["a.py"]) == ([], True)
    _, _, text = lauf(proj, tmp_path, Modell("KEINE FUNDE"))
    assert "**Keine Funde** in 1 Datei" in text
    _, _, text = lauf(proj, tmp_path, Modell("Der Code teilt eventuell durch null."))
    assert "### Nicht auswertbar" in text and "teilt eventuell durch null" in text and "Keine Funde" not in text


def test_urteil_lesen():
    u = review.urteil_lesen
    assert u("**URTEIL:** STIMMT\nZEILE: 12\nBELEG: `a = 1`\nSCHWERE: high\nGRUND: so") == {
        "urteil": "stimmt", "zeile": 12, "beleg": "a = 1", "schwere": "hoch", "grund": "so"}
    assert u("URTEIL: STIMMT NICHT")["urteil"] == "falsch"
    assert u("Falsch, das wird vorher geprüft.")["urteil"] == "falsch"
    assert u("URTEIL: STIMMT or FALSCH or UNKLAR")["urteil"] == "unklar"
    assert u("")["urteil"] == "unklar"


def test_leere_antwort_wird_einmal_ohne_nachdenken_wiederholt(proj, tmp_path):
    antworten, denken = iter(["", "KEINE FUNDE"]), []
    be = Modell(lambda p: (denken.append(be.think), next(antworten))[1])
    be.think = True
    _, _, text = lauf(proj, tmp_path, be)
    assert denken == [True, False] and be.think is True and "Keine Funde" in text


def test_abgebrochene_ueberlegung_geht_nicht_verloren(proj, tmp_path):
    class Denker(Modell):
        def chat(self, *a):
            res = super().chat(*a)
            if not res.content:
                res.thinking, res.think_cut = "Anfang " + "x" * 9000 + " Zeile 7 teilt durch null", True
            return res
    antworten = iter(["", "KEINE FUNDE"])
    be = Denker(lambda p: next(antworten))
    be.think = True
    lauf(proj, tmp_path, be)
    erster, zweiter = be.seen
    assert zweiter.startswith(erster) and "Zeile 7 teilt durch null" in zweiter and "Anfang" not in zweiter
    assert "Do not start over" in zweiter


def test_offene_aenderungen_mit_zeilen_des_neuen_standes(gitproj, tmp_path):
    f = gitproj.root / "app" / "rechnung.py"
    f.write_text("import math\n" + CODE.replace("1.19", "1.17"), encoding="utf-8", newline="\n")
    (gitproj.root / "neu.py").write_text("x = eval(input())\n", encoding="utf-8", newline="\n")
    (gitproj.root / ".env").write_text("KEY=streng-geheim\n", encoding="utf-8")
    be = Modell("KEINE FUNDE")
    _, _, text = lauf(gitproj, tmp_path, be, "/review achte auf Rundung")
    p = be.seen[0]
    assert "    1+| import math" in p and "    7+|     return b / 1.17" in p and "     -|     return b / 1.19" in p
    assert "    2 | def schnitt(werte):" in p and "eval(input())" in p and "achte auf Rundung" in p
    assert "streng-geheim" not in p and "`.env`" in text
    assert "offene Änderungen" in text


def test_zweig_und_sauberer_stand(gitproj, tmp_path):
    root = gitproj.root
    git(root, "checkout", "-qb", "neu")
    (root / "b.py").write_text("def b():\n    return 1 / 0\n", encoding="utf-8", newline="\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "zwei")
    be = Modell("KEINE FUNDE")
    _, _, text = lauf(Project(str(root)), tmp_path, be, "/review main")
    assert "=== b.py" in be.seen[0] and "app/rechnung.py" not in be.seen[0]
    _, _, text = lauf(Project(str(root)), tmp_path, Modell("KEINE FUNDE"), "/review")
    assert "keine offenen Änderungen" in text and "Keine Funde" in text
    # Vom Hauptzweig aus den anderen Zweig prüfen: der Code kommt aus dem Zweig, nicht aus dem Ordner
    git(root, "checkout", "-q", "main")
    be = Modell("hoch | b.py:2 | Teilt immer durch 0 | weg damit", "URTEIL: STIMMT\nZEILE: 2\nBELEG: return 1 / 0")
    _, _, text = lauf(Project(str(root)), tmp_path, be, "/review neu")
    assert "Zweig neu" in text and "`b.py:2`" in text and "**1 Fund**" in text


def test_sicherheit_prueft_ohne_aenderungen_das_projekt(gitproj, tmp_path):
    be = Modell("KEINE FUNDE")
    _, events, text = lauf(gitproj, tmp_path, be, "/security")
    assert events[0]["command"]["name"] == "security"
    assert "injection" in be.seen[0] and "=== app/rechnung.py" in be.seen[0]
    assert "## Sicherheitsprüfung: ganzes Projekt" in text and "heißt nicht, dass der Code sicher ist" in text


def test_modellfehler_und_stopp(proj, tmp_path):
    _, events, _ = lauf(proj, tmp_path, Modell(BackendError("weg")))
    assert events[-1]["error"] == "weg"
    be = Modell("hoch | app/rechnung.py:2 | Division durch 0 | x", BackendError("Speicher voll"))
    _, events, text = lauf(proj, tmp_path, be)                  # Ausfall beim Nachprüfen: Bericht kommt trotzdem
    assert events[-1]["error"] is None and "### Nicht nachgeprüft" in text and "Speicher voll" in text
    events = []
    be = Modell(lambda p: (ag.stop(), "KEINE FUNDE")[1])
    ag = Agent(proj, be, settings(tmp_path), events.append)
    be.pruefen = "x"
    be.suchen = lambda p: (ag.stop(), "hoch | app/rechnung.py:2 | Division durch 0 | x")[1]
    ag.run_turn("/review app/rechnung.py")
    assert events[-1]["error"] == "abgebrochen" and events[-1]["stopped"] and len(be.seen) == 1


def test_eigene_review_datei_behaelt_vorrang(proj, tmp_path):
    d = proj.root / ".aica" / "befehle"
    d.mkdir(parents=True)
    assert review.passt(befehle.expand("/review", proj.root))
    assert review.passt(befehle.expand("/security app", proj.root))
    (d / "review.md").write_text("Prüfe nur SQL.\n", encoding="utf-8")
    assert review.passt(befehle.expand("/review", proj.root))              # erst nach der Freigabe
    projekttexte.freigeben(proj.root, ".aica/befehle/review.md", "Prüfe nur SQL.\n")
    assert not review.passt(befehle.expand("/review", proj.root))
    assert not review.passt(None)


def test_grosse_datei_wird_geteilt_ohne_verlust():
    a = review.Abschnitt("a.py", review._nummeriert([f"zeile {i}" if i % 9 else "" for i in range(1, 2000)]))
    teile = review.portionen([a, review.Abschnitt("b.py", "    1 | x")], 5000)
    assert all(sum(len(s.text) for s in t) <= 5000 for t in teile) and teile[-1][-1].pfad == "b.py"
    assert "\n".join(s.text for t in teile for s in t if s.pfad == "a.py").split("\n") == a.text.split("\n")


def test_grosse_aenderung_wird_teilweise_durchgegangen_und_behaelt_alle_funde(gitproj, tmp_path):
    """Echter Bericht: großer Umbau, der Diff passte nicht ins Gedächtnis, am Ende keine Antwort."""
    for n in range(8):
        (gitproj.root / f"teil{n}.py").write_text("".join(f"a{n}_{i} = rechne({i})\n" for i in range(300)), encoding="utf-8")

    def suchen(p):
        assert len(p) < review.PORTION + 3000                  # jede Anfrage bleibt klein
        pfad = p.split("=== ", 1)[1].split("\n")[0]
        return f"mittel | {pfad}:3 | Eigenheit in {pfad} | x" if "    3+| " in p or "    3 | " in p else "KEINE FUNDE"
    be = Modell(suchen, lambda p: "URTEIL: STIMMT")
    _, events, text = lauf(gitproj, tmp_path, be, "/review")
    assert events[-1]["error"] is None and "Nicht angesehen" not in text
    assert all(f"`teil{n}.py`" in text or f"`teil{n}.py:3`" in text for n in (0, 7))


def test_ab_hier_neu_geht_auch_bei_einer_pruefung(gitproj, tmp_path):
    from kern import zurueck
    ag, events, _ = lauf(gitproj, tmp_path, Modell("KEINE FUNDE"))
    tid = events[0]["turn"]
    assert zurueck.plan(gitproj.root, events, tid)["files"] == []
    assert zurueck.keep_history(ag.history, events, tid) == []


# ---------------------------------------------------------------- Bericht vom 23.12.2026, 13:00 Uhr: main.js zerlegt
def zerlegen(gitproj, kaputt=False):
    """Zwölf Funktionen aus einer Datei in eine neue verschieben, eine davon dabei ändern."""
    f = [f"def rechne{i}(wert):\n    summe = wert + {i}\n    print('Schritt {i}', summe)\n    return summe * {i}\n" for i in range(12)]
    app = gitproj.root / "app"
    (app / "gross.py").write_text("import os\n\n\n" + "\n\n".join(f) + "\n\nSTART = os.getcwd()\n", encoding="utf-8")
    git(gitproj.root, "add", "-A")
    git(gitproj.root, "commit", "-qm", "gross")
    (app / "gross.py").write_text("import os\n\nSTART = os.getcwd()\n" + ("print(gibtsnicht)\n" if kaputt else ""), encoding="utf-8")
    neu = [x.replace("summe * 7", "summe / 7") for x in f]
    (app / "teil.py").write_text("class Teil:\n" + "\n".join("    " + z if z else z for z in "\n".join(neu).split("\n")) + "\n", encoding="utf-8")
    return Project(str(gitproj.root))


def test_verschobener_code_wird_nicht_noch_einmal_gelesen(gitproj, tmp_path):
    be = Modell("KEINE FUNDE")
    _, _, text = lauf(zerlegen(gitproj), tmp_path, be, "/review")
    assert len(be.seen) == 1
    assert "summe / 7" in be.seen[0] and "class Teil" in be.seen[0]           # das wirklich Neue
    assert "return summe * 7" in be.seen[0]                                   # und was dort vorher stand
    assert "Schritt 2'" not in be.seen[0] and "-|     summe = wert + 2" not in be.seen[0]
    assert "nur verschoben" in text and "2 Dateien" in text


def test_kleine_aenderungen_bleiben_vollstaendig(gitproj):
    datei = gitproj.root / "app" / "rechnung.py"
    zeilen = CODE.splitlines()
    datei.write_text("\n".join(zeilen[4:] + [""] + zeilen[:2]) + "\n", encoding="utf-8")
    u, _ = review.umfang(gitproj, "", False)
    vorher = [a.text for a in u.abschnitte]
    assert review.verschobenes_weglassen(u) == 0 and [a.text for a in u.abschnitte] == vorher


def test_pruefprogramme_stehen_im_bericht(gitproj, tmp_path, monkeypatch):
    from kern import lint
    gesehen = {}

    def check(root, changes, **kw):
        gesehen.update(changes)
        return ["tsc"], [lint.Issue("tsc", "app/gross.py", 4, "TS2339", "Property 'x' does not exist"),
                         lint.Issue("eslint", "app/teil.py", 1, "prettier/prettier", "Replace ...")]
    monkeypatch.setattr(review.lint, "check", check)
    p = zerlegen(gitproj, kaputt=True)
    _, _, text = lauf(p, tmp_path, Modell("KEINE FUNDE"), "/review")
    assert "**Keine Funde**" not in text and "1 neues Problem" in text and "`app/gross.py:4` – TS2339" in text
    assert "1 Stelle" in text and "prettier" not in text and "Behebe die Meldungen" in text
    assert gesehen["app/teil.py"][0] is None and "rechne3" in gesehen["app/gross.py"][0]
    gesehen.clear()
    lauf(p, tmp_path, Modell("KEINE FUNDE"), "/security")
    lauf(p, tmp_path, Modell("KEINE FUNDE"), "/review app/gross.py")          # ganze Datei: kein Vergleich möglich
    assert not gesehen


def test_ergebnis_steht_im_verlauf_fuer_den_bericht(proj, tmp_path, monkeypatch):
    import json

    from kern import agent as agentmodul
    monkeypatch.setattr(agentmodul, "data_dir", lambda: tmp_path)
    lauf(proj, tmp_path, Modell("KEINE FUNDE"))
    h = json.loads((tmp_path / "letzter_verlauf.json").read_text(encoding="utf-8"))
    assert "Code-Review" in h[-1]["content"]


# ---------------------------------------------------------------- Testbericht 0.28.9: Ausschnitt begann mitten in der Funktion
def _lange_funktion(gitproj, zeilen=30, ende="\n"):
    """Eine Funktion, deren Anfang mehr als 12 Zeilen über der geänderten Stelle liegt."""
    mitte = "".join(f"    # Schritt {i}\n    wert = pruefe(wert, {i})\n" for i in range(zeilen // 2))
    alt = ("def vorher():\n    return 1\n\n\ndef leistung(wert):\n    if wert < 0:\n        return FRUEHER\n" + mitte
           + "    return wert\n\n\ndef nachher():\n    return 2\n")
    d = gitproj.root / "app" / "lang.py"
    d.write_text(alt, encoding="utf-8", newline=ende)
    git(gitproj.root, "add", "-A")
    git(gitproj.root, "commit", "-qm", "lang")
    d.write_text(alt.replace("    return wert\n", "    return 0\n"), encoding="utf-8", newline=ende)
    return Project(str(gitproj.root)), d.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("ende", ["\n", "\r\n"])
def test_angeschnittene_funktion_wird_ganz_gezeigt(gitproj, tmp_path, ende):
    p, datei = _lange_funktion(gitproj, ende=ende)
    be = Modell("KEINE FUNDE")
    lauf(p, tmp_path, be, "/review")
    code = be.seen[0]
    assert "return FRUEHER" in code and "def leistung(wert):" in code
    assert "-|     return wert" in code and "+|     return 0" in code
    nummern = [int(m[1]) for z in code.split("=== app/lang.py\n")[1].split("\n") if (m := review._ZEILE.match(z)) and m[1]]
    assert nummern == sorted(set(nummern))                                    # nichts doppelt, Reihenfolge stimmt
    assert all(datei[int(m[1]) - 1] == m[3] for z in code.split("\n") if (m := review._ZEILE.match(z)) and m[1])
    entfernt = next(i for i, z in enumerate(code.split("\n")) if "-|     return wert" in z)
    assert "+|     return 0" in code.split("\n")[entfernt + 1]                # entfernte Zeile bleibt an ihrem Platz


def test_sehr_lange_funktion_bekommt_nur_ihren_kopf(gitproj, tmp_path):
    p, _ = _lange_funktion(gitproj, 400)
    be = Modell("KEINE FUNDE")
    lauf(p, tmp_path, be, "/review")
    assert "def leistung(wert):" in be.seen[0] and "wert, 50)" not in be.seen[0] and "…" in be.seen[0]


def test_geteilt_wird_vor_einer_funktion():
    zeilen = [z for i in range(60) for z in (f"def f{i}():", "    a = 1", "", "    return a", "")]
    a = review.Abschnitt("a.py", review._nummeriert(zeilen), anfaenge=frozenset(range(1, 300, 5)))
    teile = [s for t in review.portionen([a], 1500) for s in t]
    assert len(teile) > 2 and all("| def f" in s.text.split("\n")[0] for s in teile)
    assert "\n".join(s.text for s in teile) == a.text


def test_nach_zwei_abbruechen_wird_kuerzer_ueberlegt(gitproj, tmp_path):
    for n in range(5):
        (gitproj.root / f"teil{n}.py").write_text("".join(f"a{n}_{i} = rechne({i})\n" for i in range(450)), encoding="utf-8")
    grenzen = []

    def suchen(p):
        if be.think:
            grenzen.append(be.think_budget)
            return ""
        return "KEINE FUNDE"
    be = Modell(suchen)
    be.think, be.think_budget = True, 12000
    lauf(Project(str(gitproj.root)), tmp_path, be, "/review")
    assert len(grenzen) >= 4 and grenzen[:2] == [12000, 12000] and set(grenzen[2:]) == {review.NOTIZEN}
    assert be.think_budget == 12000 and be.think is True


# ---------- Bild vom 27.12.2026: Gekürzte Zeile einer JSON-Datei als „ungültiges JSON“ gemeldet ----------
LANG = '{\n  "a": 1,\n  "text": "' + "wort " * 200 + 'ende"\n}\n'


def test_lange_zeile_ist_als_gekuerzt_erkennbar(proj, tmp_path):
    (proj.root / "daten.json").write_text(LANG, encoding="utf-8")
    zeile = LANG.splitlines()[2]
    be = Modell("mittel | daten.json:3 | Der Text ist zu lang | Kürzen", f"URTEIL: STIMMT\nZEILE: 3\nBELEG: {review._kurz(zeile)}")
    _, _, text = lauf(Project(str(proj.root)), tmp_path, be, "/review daten.json")
    assert "more characters in the file]" in be.seen[0].split("=== daten.json")[1] and "never report such a line" in be.seen[0]
    assert zeile in be.nachgeprueft[0]                       # beim Nachprüfen steht die Zeile ganz da
    assert "**1 Fund**" in text and " …\n```" in text        # Beleg gefunden, im Bericht als gekürzt erkennbar


def test_gueltiges_json_wird_ohne_modell_erkannt(proj, tmp_path):
    (proj.root / "daten.json").write_text(LANG, encoding="utf-8")
    be = Modell("hoch | daten.json:3 | Schließendes Anführungszeichen fehlt, die Datei ist ungültiges JSON | Ergänzen", "URTEIL: STIMMT")
    _, _, text = lauf(Project(str(proj.root)), tmp_path, be, "/review daten.json")
    assert not be.nachgeprueft and "**Keine Funde**" in text and "lässt sich als JSON einlesen" in text


def test_wirklich_kaputtes_json_bleibt_ein_fund(proj, tmp_path):
    (proj.root / "daten.json").write_text('{\n  "anzahl": 1\n  "b": 2\n}\n', encoding="utf-8")
    be = Modell("hoch | daten.json:2 | Komma fehlt, ungültiges JSON | Ergänzen", 'URTEIL: STIMMT\nZEILE: 2\nBELEG: "anzahl": 1')
    _, _, text = lauf(Project(str(proj.root)), tmp_path, be, "/review daten.json")
    assert be.nachgeprueft and "**1 Fund**" in text
