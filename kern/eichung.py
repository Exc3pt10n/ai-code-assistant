"""Projekt-Eichung (Sprint 24, Etappe 3): Welches installierte Modell löst Aufgaben aus deinem eigenen Projekt am besten?

1. `finden` sucht in der Git-Historie Commits, die Programm und Tests ändern. Brauchbar ist ein Commit nur, wenn seine Tests
   heute am Stand davor scheitern und am Stand danach bestehen. Beides wird ausgeführt, nicht angenommen.
2. `formulieren` lässt das eingestellte Modell daraus einen Auftrag schreiben. Hinweise auf die Lösung streicht die App, und
   sie ergänzt Namen, die die Tests verlangen. Gemessen wird erst, wenn der Nutzer den Auftrag bestätigt hat.
3. Der Modellvergleich (Umfang „Mein Projekt“) misst. Das Modell bekommt nur den Stand vor dem Commit: ohne Git-Historie und
   ohne die Tests, die erst zur Bewertung dazukommen.
4. `auswerten` nennt nur dann einen Sieger, wenn der Abstand kein Zufall sein dürfte.

Alles bleibt im Datenordner auf diesem PC."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import secrets
import shutil
import statistics
import threading
import time
from math import comb
from pathlib import Path
from typing import Callable

from . import beweis, eigene_aufgaben, geheimdateien, geplant, gitchat, plugins, protokoll, sprache
from .config import data_dir, ersetzen
from .gitchat import GitError, git
from .project import Project, is_test_path

ORDNER = "projekt_aufgaben"
MAX_AUFGABEN = 10
MIN_AUFGABEN = 5                 # darunter gibt es keine Empfehlung
MAX_COMMITS = 400                # so weit zurück wird gesucht
MAX_GEPRUEFT = 60                # so viele Commits werden höchstens ausgeführt
MAX_SUCHE = 40 * 60
MAX_CODE, MAX_TESTS, MAX_KNOTEN = 12, 6, 40
MAX_ZEILEN = 400                 # geänderte Programmzeilen: größere Commits sind keine einzelne Aufgabe
ZEIT_PRUEFUNG, ZEIT_KURZ = 180, 60
MAX_AUFTRAG = 3000

AKTIV: Path | None = None        # geöffnetes Projekt; der Modellvergleich kennt nur Aufgabenumfänge, keine Projekte


# ---------------------------------------------------------------- Ablage
def schluessel(root: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(Path(root).resolve())).encode("utf-8")).hexdigest()[:16]


def ordner(root: Path) -> Path:
    return data_dir() / ORDNER / schluessel(root)


def _schreiben(f: Path, daten) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    ersetzen(tmp, f)


def _lesen(f: Path):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def aufgaben(root: Path | None) -> list[dict]:
    """Alle gefundenen Aufgaben, auch noch nicht bestätigte: [{nr, titel, auftrag, bestaetigt, …}]."""
    if root is None or not (d := ordner(root)).is_dir():
        return []
    out = []
    for p in sorted(d.glob("p[0-9][0-9]")):
        t = _lesen(p / "aufgabe.json")
        if isinstance(t, dict) and t.get("auftrag"):
            out.append({**t, "nr": p.name})
    return out


def load(root: Path | None = None) -> list[dict]:
    """Bestätigte Aufgaben im Format der Aufgabensammlung. Der Commit steht bewusst nicht dabei."""
    root = root or AKTIV
    out = []
    for t in aufgaben(root):
        if not t.get("bestaetigt"):
            continue
        t.update(id="projekt_" + t["nr"], sammlung=True, eigene=True, ordner=str(ordner(root) / t["nr"]), prompt=t.pop("auftrag"),
                 pakete=str(root))
        t.pop("commit", None)
        if why := eigene_aufgaben._missing(t["pruefung"]):
            t["fehlt"] = why
        out.append(t)
    return out


def aendern(root: Path, nr: str, auftrag: str | None = None, bestaetigt: bool | None = None) -> None:
    t = next((t for t in aufgaben(root) if t["nr"] == nr), None)
    if t is None:
        raise ValueError(sprache.t("Diese Aufgabe gibt es nicht mehr."))
    if auftrag is not None:
        if not auftrag.strip():
            raise ValueError(sprache.t("Der Auftragstext fehlt."))
        t["auftrag"] = auftrag.strip()[:MAX_AUFTRAG * 2]
    if bestaetigt is not None:
        t["bestaetigt"] = bool(bestaetigt)
    t.pop("nr")
    _schreiben(ordner(root) / nr / "aufgabe.json", t)


def aufraeumen(root: Path) -> None:
    """Arbeitskopien einer Suche entfernen, die mit der App abgebrochen ist."""
    alt = data_dir() / "eichung"
    for d in alt.iterdir() if alt.is_dir() else []:
        if beweis.links_loesen([d / n for n in beweis.PAKETE if beweis._ist_link(d / n)]):
            geplant._weg(d)
    geplant._g(root, "worktree", "prune", check=False)


def verwerfen(root: Path) -> None:
    """Alle Aufgaben dieses Projekts löschen (das Projekt selbst bleibt unberührt)."""
    shutil.rmtree(ordner(root), ignore_errors=True)


# ---------------------------------------------------------------- 1. Commits finden
def kandidaten(root: Path) -> list[dict]:
    """Neueste zuerst: Commits mit Programm- und Teständerung in überschaubarer Größe."""
    roh = git(root, "log", "--no-merges", f"-n{MAX_COMMITS}", "--format=%x02%H%x00%P%x00%s%x00%b%x01", "--numstat", "-z",
              "--no-renames", "HEAD", timeout=120)
    out = []
    for block in roh.split("\x02")[1:]:
        kopf, _, rest = block.partition("\x01")
        sha, eltern, betreff, text = (kopf.split("\0") + ["", "", ""])[:4]
        if not eltern or re.match(r"(revert|merge|bump|release|version)\b", betreff, re.I):
            continue
        dateien, zeilen = [], 0
        for z in rest.split("\0"):
            m = re.match(r"\s*(\d+|-)\t(\d+|-)\t(.+)", z, re.S)
            if m:
                dateien.append(m[3])
                if Path(m[3]).suffix.lower() in eigene_aufgaben.SPRACHEN and not is_test_path(m[3]):
                    zeilen += sum(int(x) for x in (m[1], m[2]) if x != "-")
        code = [f for f in dateien if not is_test_path(f) and Path(f).suffix.lower() in eigene_aufgaben.SPRACHEN]
        tests = [f for f in dateien if is_test_path(f) and Path(f).suffix.lower() in eigene_aufgaben.SPRACHEN]
        if 1 <= len(code) <= MAX_CODE and 1 <= len(tests) <= MAX_TESTS and zeilen <= MAX_ZEILEN:
            out.append({"sha": sha, "vor": eltern.split()[0], "betreff": betreff.strip(), "text": text.strip()[:2000],
                        "code": code, "tests": tests, "dateien": dateien})
    return out


def _funktionen(quelle: str) -> dict[str, str]:
    """pytest-Name (Klasse::test_x) -> Quelltext."""
    try:
        baum = ast.parse(quelle)
    except (SyntaxError, ValueError):
        return {}
    out = {}

    def geh(koerper, vor):
        for n in koerper:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                out[vor + n.name] = ast.dump(n)
            elif isinstance(n, ast.ClassDef) and n.name.startswith("Test"):
                geh(n.body, vor + n.name + "::")
    geh(baum.body, "")
    return out


def _befehle(befehl: str, tests: list[str], alt: dict, neu: dict) -> list[str]:
    """Testbefehle, der gründlichste zuerst. Bei pytest reichen die geänderten Dateien oder notfalls ihre geänderten Tests:
    Die ganze Reihe dauert in großen Projekten Minuten und scheitert oft an Dingen, die mit dem Commit nichts zu tun haben."""
    if not beweis._PYTEST.match(befehl):
        return [befehl]
    py = [t for t in tests if t.endswith(".py") and neu.get(t) is not None and re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", t)]
    if not py:
        return [befehl]
    knoten = []
    for t in py:
        vor, nach = (_funktionen((x or b"").decode("utf-8", "replace")) for x in (alt.get(t), neu[t]))
        knoten += [f"{t}::{n}" for n, q in nach.items() if vor.get(n) != q]
    kurz = "python -m pytest -q -p no:cacheprovider "
    return [kurz + " ".join(py)] + ([kurz + " ".join(knoten)] if 0 < len(knoten) <= MAX_KNOTEN else [])


def _anlegen(ziel: Path, dateien: dict) -> None:
    for rel, inhalt in dateien.items():
        f = ziel / rel
        if inhalt is None:
            f.unlink(missing_ok=True)
            continue
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(inhalt)


def _bewerten(ziel: Path, pruef: dict, meta: dict) -> tuple[bool, str]:
    from . import aufgaben as sammlung, compare
    ok, text = sammlung.grade({"pruefung": meta, "_dateien": pruef}, ziel, compare.python_cmd(), compare.NO_WINDOW)
    return ok, text


def _pruefe(root: Path, baum: Path, c: dict) -> dict | None:
    """Commit ausführen → Aufgabe {start, pruef, meta} oder None, wenn er nicht taugt."""
    def lies(rels):
        return {r: (baum / r).read_bytes() if (baum / r).is_file() else None for r in rels}
    if any(re.search(r"\s", t) for t in c["tests"]):
        return None                                     # die Prüfung trennt ihren Befehl an Leerzeichen
    geplant._g(baum, "checkout", "-q", "--force", "--detach", c["vor"], timeout=300)
    alt = lies(c["dateien"])
    proj = Project(str(baum))
    proj.refresh()
    start = eigene_aufgaben.start_state(proj, {}, alles=True)
    start = {r: i for r, i in start.items() if r != ".git"}
    geplant._g(baum, "checkout", "-q", "--force", "--detach", c["sha"], timeout=300)
    neu = lies(c["dateien"])
    proj = Project(str(baum))
    proj.refresh()
    befehl = proj.detect_test_command()
    if not befehl or plugins.testwerk_von(befehl):
        return None
    for t in c["tests"]:
        try:
            (neu[t] or b"").decode("utf-8")
        except UnicodeDecodeError:
            return None
    ziel = data_dir() / "eichung" / secrets.token_hex(4)
    links: list[Path] = []
    try:
        _anlegen(ziel, start)
        links = beweis.pakete_verknuepfen(root, ziel)
        loesung = {r: i for r, i in neu.items() if not is_test_path(r)}
        for k, cmd in enumerate(_befehle(befehl, c["tests"], alt, neu)):
            pruef, meta = eigene_aufgaben._check_tests(proj, cmd, ZEIT_KURZ if k == 0 and " no:cacheprovider " in cmd else ZEIT_PRUEFUNG)
            _anlegen(ziel, loesung)
            ok, _ = _bewerten(ziel, pruef, meta)
            _anlegen(ziel, {r: start.get(r) for r in loesung})
            for r, i in start.items():                  # die Prüfung legt Testdateien ab: zurück auf den Stand davor
                if is_test_path(r):
                    _anlegen(ziel, {r: i})
            if ok and not _bewerten(ziel, pruef, meta)[0]:
                return {"start": start, "pruef": pruef, "meta": meta, "alt": alt, "neu": neu}
            for r in c["tests"]:
                _anlegen(ziel, {r: start.get(r)})
        return None
    except beweis.Unpruefbar as e:
        raise ValueError(str(e)) from None
    finally:
        if beweis.links_loesen(links):
            beweis._ordner_weg(ziel)


def finden(root: Path, melde: Callable[[dict], None], stopp: Callable[[], bool], hoechstens: int = MAX_AUFGABEN,
           formuliere: Callable[[dict], tuple[str, str]] | None = None) -> dict:
    """Neue Aufgaben suchen; ersetzt die bisherigen, sobald etwas gefunden ist → {gefunden, geprueft}."""
    root = Path(root).resolve()
    if not ((root / ".git").exists() and gitchat.is_repo(root) and gitchat.has_commits(root)):
        raise ValueError(sprache.t("Die Eichung braucht ein Projekt mit Git und mindestens ein paar Commits mit Tests."))
    liste = kandidaten(root)
    if not liste:
        raise ValueError(sprache.t("In der Git-Historie gibt es keine passenden Commits: Gesucht sind solche, die Programm und Tests "
                                   "zusammen ändern."))
    aufraeumen(root)
    baum = data_dir() / "eichung" / f"stand-{secrets.token_hex(4)}" / (root.name or "projekt")
    neu = ordner(root).with_name(ordner(root).name + ".neu")
    shutil.rmtree(neu, ignore_errors=True)
    t0, n, geprueft, letzter = time.monotonic(), 0, 0, ""
    try:
        baum.parent.mkdir(parents=True, exist_ok=True)
        geplant._g(root, "worktree", "add", "-q", "--detach", str(baum), "HEAD", timeout=600)
        for c in liste[:MAX_GEPRUEFT]:
            if stopp() or n >= hoechstens or time.monotonic() - t0 > MAX_SUCHE:
                break
            melde({"geprueft": geprueft, "gefunden": n, "von": min(len(liste), MAX_GEPRUEFT), "titel": c["betreff"][:100]})
            geprueft += 1
            try:
                a = _pruefe(root, baum, c)
            except GitError as e:
                letzter = str(e)
                continue
            if not a or stopp():
                continue
            text, quelle = (formuliere or (lambda d: (notauftrag(d), "commit")))({**c, "alt": a["alt"], "neu": a["neu"]})
            n += 1
            ziel = neu / f"p{n:02d}"
            _anlegen(ziel / "start", a["start"])
            _anlegen(ziel / "pruefung", {r: s.encode("utf-8") for r, s in a["pruef"].items()})
            _schreiben(ziel / "aufgabe.json", {
                "titel": eigene_aufgaben.title_of(c["betreff"]), "sprache": eigene_aufgaben.language_of(c["code"]),
                "art": sprache.t("Aus der Git-Historie"), "stufe": "projekt", "auftrag": text, "pruefung": a["meta"], "quelle": quelle,
                "commit": c["sha"], "bestaetigt": False, "erstellt": time.strftime("%Y-%m-%d %H:%M:%S")})
        if n:
            shutil.rmtree(ordner(root), ignore_errors=True)
            neu.replace(ordner(root))
        elif not stopp():
            raise ValueError(sprache.t("Keiner der {0} geprüften Commits taugt als Aufgabe. Ihre Tests müssen mit den heute "
                                       "installierten Paketen laufen und ohne die Änderung scheitern.", geprueft)
                             + (f" ({protokoll.redact(letzter)[:200]})" if letzter else ""))
    finally:
        shutil.rmtree(neu, ignore_errors=True)
        try:
            geplant._g(root, "worktree", "remove", "--force", str(baum), timeout=300)
        except GitError:
            pass
        if baum.parent.exists():
            geplant._weg(baum.parent)
        geplant._g(root, "worktree", "prune", check=False)
    return {"gefunden": n, "geprueft": geprueft}


# ---------------------------------------------------------------- 2. Auftrag formulieren
_NAME = re.compile(r"\b(?:def|class|function|func|fn|interface|enum|record|struct|const|let|var|static|public|void|async)\s+(?:\*\s*)?"
                   r"([A-Za-z_]\w{2,})|^\s*(?:export\s+)?([A-Za-z_]\w{2,})\s*[:=]", re.M)
_WORT = re.compile(r"[A-Za-z_]\w{2,}")


def _text(b: bytes | None) -> str:
    return (b or b"").decode("utf-8", "replace").replace("\r\n", "\n")


def _dazu(alt: str, neu: str) -> list[str]:
    zeilen = neu.split("\n")
    return [zeilen[i - 1] for i in sorted(beweis.geaenderte_zeilen(alt, neu)) if i <= len(zeilen)]


def pflichtnamen(d: dict) -> list[tuple[str, str]]:
    """Neue Namen aus dem Programm, die auch in den neuen Testzeilen stehen: [(Name, Datei)]. Ohne sie wäre die Aufgabe
    nicht zu lösen, denn die Tests sieht das Modell nicht."""
    in_tests = set()
    for t in d["tests"]:
        in_tests |= set(_WORT.findall("\n".join(_dazu(_text(d["alt"].get(t)), _text(d["neu"].get(t))))))
    frueher = set()
    for f in d["code"]:
        frueher |= set(_WORT.findall(_text(d["alt"].get(f))))
    out = {}
    for f in d["code"]:
        for m in _NAME.finditer("\n".join(_dazu(_text(d["alt"].get(f)), _text(d["neu"].get(f))))):
            name = m[1] or m[2]
            if name in in_tests and name not in frueher:
                out.setdefault(name, f)
    return list(out.items())[:20]


def neue_dateien(d: dict) -> list[str]:
    return [f for f in d["code"] if d["alt"].get(f) is None and d["neu"].get(f) is not None]


def bereinigen(text: str, d: dict) -> str:
    """Programmzeilen der Lösung, Codeblöcke und Commit-Kennungen aus dem Auftrag streichen."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"```.*?(```|\Z)", "", text, flags=re.S)
    text = re.sub(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", "", text)
    glatt = lambda z: re.sub(r"\s+", "", z)            # noqa: E731
    loesung = {glatt(z) for f in d["code"] for z in _dazu(_text(d["alt"].get(f)), _text(d["neu"].get(f)))}
    loesung = [z for z in loesung if len(z) >= 12 and re.search(r"[=()\[\]{};<>]", z)]
    out = [z for z in text.strip().splitlines() if not any(s in glatt(z) for s in loesung)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:MAX_AUFTRAG]


def ergaenzen(text: str, d: dict) -> str:
    """Namen und neue Dateien anhängen, die die Tests verlangen und im Text fehlen."""
    fehlt = [(n, f) for n, f in pflichtnamen(d) if not re.search(rf"\b{re.escape(n)}\b", text)]
    dateien = [f for f in neue_dateien(d) if f not in text]
    if fehlt:
        text += "\n\n" + sprache.t("Verwende dabei diese Namen: {0}.", ", ".join(f"`{n}` ({f})" for n, f in fehlt))
    if dateien:
        text += "\n\n" + sprache.t("Neue Dateien: {0}.", ", ".join(f"`{f}`" for f in dateien))
    return text


def notauftrag(d: dict) -> str:
    """Ohne Modell: Nachricht des Commits. Oft knapp, der Nutzer kann sie ergänzen."""
    text = re.sub(r"^(Co-Authored-By|Signed-off-by|Claude-Session|Change-Id)\b.*$", "", d["text"], flags=re.M | re.I)
    return ergaenzen(bereinigen(d["betreff"] + "\n\n" + text, d) or d["betreff"], d)


def _anweisung(d: dict) -> str:
    teile, frei = [], 14000
    for f in [*d["tests"], *d["code"]]:
        z = _dazu(_text(d["alt"].get(f)), _text(d["neu"].get(f)))
        s = f"### {f}{' (tests)' if f in d['tests'] else ''}, new lines\n" + "\n".join(z)
        teile.append(s[:max(0, min(frei, 6000))])
        frei -= len(teile[-1])
    return (
        "Below is a change that a developer made to a project. Write the task description that the developer could have received "
        "BEFORE the change.\n"
        "Rules:\n"
        "- Describe the wanted behaviour as seen from outside: inputs, results, error cases, exact visible texts and values that the "
        "tests check.\n"
        "- Name every new function, class, parameter and file that the tests use, because the tests are hidden from the reader.\n"
        "- Never explain how it was implemented, never quote program code, never mention the tests or this change.\n"
        f"- Write in {'German' if sprache.aktuell() == 'de' else 'English'}, plain text, at most 15 sentences, no headline.\n\n"
        f"Commit message: {d['betreff']}\n{d['text'][:1000]}\n\n" + "\n\n".join(teile))


def formulieren(d: dict, backend, model: str, num_ctx: int, stopp: Callable[[], bool], root: Path | None = None) -> tuple[str, str]:
    """→ (Auftrag, Quelle „modell“ | „commit“). Antwortet das Modell nicht brauchbar, zählt die Nachricht des Commits."""
    from .backends import cancellable_chat
    try:
        nachricht = [{"role": "user", "content": _anweisung(d)}]
        if root is not None and geheimdateien.geht_nach_aussen(model, getattr(backend, "url", "")):
            nachricht = geheimdateien.Verdecker(root).nachrichten(nachricht)        # wie Agent._chat
        r = cancellable_chat(backend.chat, model, nachricht, None, num_ctx, lambda t: None, stopp)
        text = bereinigen(r.content or "", d)
        if len(text) >= 40:
            return ergaenzen(text, d), "modell"
    except Exception as e:  # noqa: BLE001 – Modell weg oder gestoppt: Der Commit-Text geht immer
        protokoll.LOG.warning("Eichung: Auftrag nicht formuliert (%s)", type(e).__name__)
    return notauftrag(d), "commit"


# ---------------------------------------------------------------- 3. Zwischenstand der Messung
class Zwischenstand:
    """Fertige Läufe einer Eichung. Nach einem Abbruch zählt sie weiter, statt von vorn zu beginnen – aber nur mit denselben
    Aufgaben und derselben Version der App."""

    def __init__(self, root: Path, version: str, tasks: list[dict], rahmen: str = ""):
        self.datei = ordner(root) / "stand.json"
        kern = json.dumps([[t["id"], t["prompt"]] for t in tasks], ensure_ascii=False)
        self.kennung = hashlib.sha256(f"{version}\0{sprache.aktuell()}\0{rahmen}\0{kern}".encode("utf-8")).hexdigest()
        alt = _lesen(self.datei)
        self.laeufe = alt["laeufe"] if isinstance(alt, dict) and alt.get("kennung") == self.kennung else {}

    def hole(self, name: str, task: str, lauf: int) -> dict | None:
        return self.laeufe.get(f"{name}\n{task}\n{lauf}")

    def merke(self, name: str, task: str, lauf: int, ergebnis: dict) -> None:
        if ergebnis.get("skipped"):
            return
        self.laeufe[f"{name}\n{task}\n{lauf}"] = ergebnis
        try:
            _schreiben(self.datei, {"kennung": self.kennung, "laeufe": self.laeufe})
        except OSError:
            pass

    def fertig(self) -> None:
        self.datei.unlink(missing_ok=True)


# ---------------------------------------------------------------- 4. Auswerten
def _anteile(r: dict) -> dict[str, float]:
    je: dict[str, list] = {}
    for t in r.get("tasks") or []:
        if not t.get("skipped"):
            je.setdefault(t["id"], []).append(1.0 if t.get("ok") else 0.0)
    return {k: sum(v) / len(v) for k, v in je.items()}


def _sekunden(r: dict) -> float:
    return statistics.median([t.get("seconds") or 0 for t in r.get("tasks") or [] if not t.get("skipped")] or [0])


def deutlich_besser(a: dict, b: dict) -> bool:
    """Gewinnt a so oft gegen b, dass Zufall unwahrscheinlich ist? Vorzeichentest über die Aufgaben, Grenze 10 %."""
    x, y = _anteile(a), _anteile(b)
    gem = x.keys() & y.keys()
    siege, nieder = sum(x[k] > y[k] for k in gem), sum(x[k] < y[k] for k in gem)
    n = siege + nieder
    return n > 0 and sum(comb(n, k) for k in range(siege, n + 1)) / 2 ** n <= 0.1


def auswerten(results: list[dict]) -> dict:
    """→ {art: sieger|tempo|keiner|wenig, modell, zweites, text, zeilen}. modell in der Schreibweise des Vergleichs."""
    gut = [r for r in results if not r.get("error") and r.get("tasks") and r.get("attempts")]
    zeilen = [{"modell": r.get("eintrag") or r["model"], "geloest": r["solved"], "laeufe": r["attempts"], "sekunden": round(_sekunden(r), 1)}
              for r in gut]
    leer = {"modell": None, "zweites": None, "zeilen": zeilen}
    aufgaben_n = min((len(_anteile(r)) for r in gut), default=0)
    if len(gut) < 2:
        return {**leer, "art": "wenig", "text": sprache.t("Für eine Empfehlung braucht es mindestens zwei Modelle.")}
    if aufgaben_n < MIN_AUFGABEN:
        return {**leer, "art": "wenig", "text": sprache.t("Für eine Empfehlung braucht es mindestens {0} Aufgaben, die alle Modelle "
                                                         "bearbeitet haben.", MIN_AUFGABEN)}
    quote = {id(r): r["solved"] / r["attempts"] for r in gut}
    reihe = sorted(gut, key=lambda r: (-quote[id(r)], _sekunden(r)))
    best = reihe[0]
    if not best["solved"]:
        return {**leer, "art": "keiner", "text": sprache.t("Kein Modell hat eine der Aufgaben gelöst. Eine Empfehlung wäre geraten.")}
    gleich = [r for r in reihe if r is best or (not deutlich_besser(best, r) and quote[id(best)] - quote[id(r)] <= 0.1)]
    offen = any(not deutlich_besser(best, r) for r in reihe[1:])
    wahl = min(gleich, key=_sekunden)
    name = lambda r: r.get("eintrag") or r["model"]     # noqa: E731
    zweites = next((name(r) for r in reihe if r is not wahl and r["solved"]), None)
    if len(gleich) > 1 and _sekunden(wahl) <= 0.85 * min(_sekunden(r) for r in gleich if r is not wahl):
        art, text = "tempo", sprache.t("Kein klarer Sieger bei den gelösten Aufgaben ({1} von {2}). {0} war dabei am schnellsten.",
                                       wahl["model"], wahl["solved"], wahl["attempts"])
    elif offen:
        wahl = best
        zweites = next((name(r) for r in reihe if r is not wahl and r["solved"]), None)
        art, text = "keiner", sprache.t("Kein klarer Sieger. {0} liegt mit {1} von {2} vorn, der Abstand kann aber Zufall sein.",
                                        wahl["model"], wahl["solved"], wahl["attempts"])
    else:
        art, text = "sieger", sprache.t("{0} löst hier deutlich mehr als die anderen: {1} von {2}.", wahl["model"], wahl["solved"],
                                        wahl["attempts"])
    return {"art": art, "modell": name(wahl), "zweites": zweites, "text": text, "zeilen": zeilen}


def teilen(results: list[dict], version: str, karte: str = "") -> str:
    """Ergebnis zum Weitergeben: nur Modelle, Zahlen und Programmiersprachen. Keine Titel, Pfade, Aufträge oder Projektnamen."""
    gut = [r for r in results if not r.get("error") and r.get("attempts")]
    sprachen = sorted({t.get("sprache") for r in gut for t in r.get("tasks") or [] if t.get("sprache") in eigene_aufgaben.SPRACHEN.values()})
    n = max((len(_anteile(r)) for r in gut), default=0)
    out = [sprache.t("Projekt-Eichung mit AI Code Assistant {0}", version), "",
           sprache.t("{0} Aufgaben aus der Git-Historie eines eigenen Projekts ({1}), bewertet mit verdeckten Tests.", n, ", ".join(sprachen) or "–")]
    if karte:
        out.append(sprache.t("Grafikkarte: {0}", karte))
    out += ["", "| " + " | ".join((sprache.t("Modell"), sprache.t("Gelöst"), sprache.t("Zeit je Aufgabe (Median)"))) + " |", "|---|---|---|"]
    for r in sorted(gut, key=lambda r: -r["solved"] / r["attempts"]):
        out.append(f"| {r['model']} | {r['solved']} / {r['attempts']} | {round(_sekunden(r))} s |")
    out += ["", auswerten(results)["text"]]
    return "\n".join(out)


# ---------------------------------------------------------------- 5. Projektprofil und Steuerung
def kennung(root: Path | None) -> str:
    """Projekt und Aufgabenstand: Ergebnisse zweier Eichungen sind nur bei gleicher Kennung vergleichbar."""
    if root is None:
        return ""
    kern = json.dumps([[t["id"], t["prompt"]] for t in load(root)], ensure_ascii=False)
    return f"{schluessel(root)}:{hashlib.sha256(kern.encode('utf-8')).hexdigest()[:12]}"


def ergebnis_sichern(root: Path, results: list[dict], version: str) -> None:
    felder = ("model", "eintrag", "error", "solved", "attempts")
    _schreiben(ordner(root) / "ergebnis.json", {
        "zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "version": version, "kennung": kennung(root),
        "ergebnisse": [{**{k: r.get(k) for k in felder},
                        "tasks": [{k: t.get(k) for k in ("id", "ok", "skipped", "seconds", "sprache")} for t in r.get("tasks") or []]}
                       for r in results]})


def profil(settings, root: Path) -> dict | None:
    p = (settings.get("projektprofile") or {}).get(schluessel(root))
    return p if isinstance(p, dict) and p.get("modell") else None


class Eichung:
    """Suche nach Aufgaben im Hintergrund, Empfehlung und Projektprofil. Während der Suche gilt die App als belegt wie beim
    Modellvergleich (`app.comparing`), denn auch hier rechnet das Modell."""

    def __init__(self, app):
        self.app = app
        self.laeuft: dict | None = None
        self.stopp = False
        self.fehler = ""

    def root(self) -> Path | None:
        from .config import is_free_dir
        p = self.app.project
        return None if p is None or is_free_dir(p.root) else p.root

    def projekt_gewechselt(self) -> None:
        global AKTIV
        AKTIV, self.fehler = self.root(), ""
        self.app._suites_cache = None

    def _geaendert(self) -> None:
        self.app._suites_cache = None
        self.app.bus.publish({"type": "eichung"})

    def _frei(self) -> Path:
        from . import compare
        a, root = self.app, self.root()
        if root is None:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if a.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        if a.comparing or a.speedtesting:
            raise ValueError(sprache.t("Es läuft bereits ein Test."))
        a.geplant.frei_oder_fehler()
        if not compare.python_cmd():
            raise ValueError(sprache.t("Zum Bewerten fehlt Python."))
        return root

    def suchen(self) -> None:
        root = self._frei()
        a, model = self.app, self.app.settings["model"]
        self.stopp, self.fehler, a.comparing = False, "", True
        self.laeuft = {"geprueft": 0, "gefunden": 0, "von": 0, "titel": ""}

        def melde(stand: dict):
            self.laeuft = stand
            a.bus.publish({"type": "eichung", "stand": stand})

        def text(d: dict) -> tuple[str, str]:
            if not model:
                return notauftrag(d), "commit"
            return formulieren(d, a.backend, model, int(a.settings["num_ctx"]), lambda: self.stopp, root)

        def work():
            from . import wach
            try:
                with wach.halten():
                    finden(root, melde, lambda: self.stopp, formuliere=text)
            except ValueError as e:
                self.fehler = str(e)
            except Exception as e:  # noqa: BLE001
                self.fehler = sprache.t("Die Suche ist gescheitert (Nr. {0}, Details im Fehlerprotokoll).", protokoll.error("Eichung", e))
            finally:
                self.laeuft, a.comparing = None, False
                self._geaendert()
        threading.Thread(target=work, daemon=True).start()

    def aendern(self, nr: str, auftrag: str | None, bestaetigt: bool | None) -> None:
        root = self.root()
        if self.app.comparing:
            raise ValueError(sprache.t("Während einer Messung lassen sich die Aufgaben nicht ändern."))
        if root is None:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        aendern(root, nr, auftrag, bestaetigt)
        self._geaendert()

    def loeschen(self) -> None:
        if self.app.comparing:
            raise ValueError(sprache.t("Während einer Messung lassen sich die Aufgaben nicht ändern."))
        if root := self.root():
            verwerfen(root)
            self._geaendert()

    def ergebnis(self, root: Path) -> dict | None:
        """Letzte vollständige Messung, nur solange die Aufgaben noch dieselben sind."""
        e = _lesen(ordner(root) / "ergebnis.json")
        return e if isinstance(e, dict) and e.get("kennung") == kennung(root) and isinstance(e.get("ergebnisse"), list) else None

    def uebernehmen(self) -> dict:
        root = self.root()
        e = self.ergebnis(root) if root else None
        w = auswerten(e["ergebnisse"]) if e else {}
        if not w.get("modell"):
            raise ValueError(sprache.t("Es gibt keine Empfehlung zum Übernehmen."))
        z = next(x for x in w["zeilen"] if x["modell"] == w["modell"])
        p = {"modell": w["modell"], "zweites": w["zweites"], "zeit": e["zeit"], "version": e["version"], "geloest": z["geloest"],
             "laeufe": z["laeufe"], "projekt": root.name}
        alle = {k: v for k, v in (self.app.settings.get("projektprofile") or {}).items() if k != schluessel(root)}
        self.app.settings.update(projektprofile={**alle, schluessel(root): p})
        self.anwenden()
        return p

    def anwenden(self) -> None:
        """Modell und Nachdenken aus dem Profil einstellen (erst nach dem Klick des Nutzers)."""
        from .compare import split_variant
        root = self.root()
        p = profil(self.app.settings, root) if root else None
        if not p:
            raise ValueError(sprache.t("Für dieses Projekt gibt es kein Profil."))
        if self.app.beschaeftigt() or self.app.comparing:
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        model, think = split_variant(p["modell"])
        if model not in {m["name"] for m in self.app.backend.list_models()}:
            raise ValueError(sprache.t("Nicht installiert: ") + model)
        neu = {"model": model} | ({"think": think} if (self.app.settings.get("think") is not False) != think else {})
        self.app.update_settings(neu)
        self.app.bus.publish({"type": "models"})

    def still(self) -> None:
        """„Nicht mehr fragen“ für dieses Projekt."""
        root = self.root()
        if root and (p := profil(self.app.settings, root)):
            self.app.settings.update(projektprofile={**self.app.settings["projektprofile"], schluessel(root): {**p, "still": True}})

    def angebot(self, root: Path, installiert: set[str]) -> dict | None:
        """Hinweis im Projekt, wenn gerade etwas anderes eingestellt ist als im Profil."""
        from .compare import label, split_variant
        p = profil(self.app.settings, root)
        if not p or p.get("still"):
            return None
        model, think = split_variant(p["modell"])
        s = self.app.settings
        if model not in installiert or (s["model"] == model and (s.get("think") is not False) == think):
            return None
        return {"modell": label(p["modell"]), "geloest": p["geloest"], "laeufe": p["laeufe"]}

    def info(self, installiert: set[str], karte: str = "") -> dict:
        from . import __version__, compare
        root = self.root()
        if root is None:
            return {"moeglich": False, "aufgaben": [], "laeuft": self.laeuft}
        e, p = self.ergebnis(root), profil(self.app.settings, root)
        fest = load(root)
        stand = Zwischenstand(root, __version__, fest, compare.messrahmen(self.app.settings)) if fest else None
        return {"moeglich": (root / ".git").exists(), "laeuft": self.laeuft, "fehler": self.fehler,
                "aufgaben": [{k: t.get(k) for k in ("nr", "titel", "sprache", "auftrag", "bestaetigt", "quelle")} for t in aufgaben(root)],
                "fertig": len(stand.laeufe) if stand else 0,
                "auswertung": {**auswerten(e["ergebnisse"]), "zeit": e["zeit"], "teilen": teilen(e["ergebnisse"], e["version"], karte)} if e else None,
                "profil": {**p, "name": compare.label(p["modell"])} if p else None, "angebot": self.angebot(root, installiert)}


def zweites_modell(app, root: Path, jetzt: str) -> tuple[str, bool] | None:
    """Für den zweiten Versuch der Nachtschicht: das zweitbeste Modell dieses Projekts → (Modell, Nachdenken).
    Ein Cloud-Modell nur, wenn der Auftrag ohnehin mit einem läuft: Sonst verließe Code ungefragt den PC."""
    from .backends import is_cloud_model
    from .compare import split_variant
    p = profil(app.settings, root)
    if not p or not p.get("zweites") or split_variant(p["modell"])[0] != jetzt:
        return None
    model, think = split_variant(p["zweites"])
    if (is_cloud_model(model) and not is_cloud_model(jetzt)) or model not in {m["name"] for m in app.backend.list_models()}:
        return None
    return model, think
