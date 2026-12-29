"""Prüfung der Tests: Wie aussagekräftig sind sie für die Änderung? (Sprint 24, BP1–BP4)

Läuft nach einem Auftrag, dessen Tests oder Selbsttest grün sind, und fragt nie das Modell. In einer Kopie im Datenordner:
1. Vorher/nachher: Die Tests laufen mit dem neuen und mit dem alten Programmcode. Am alten Stand muss etwas scheitern.
   Scheitert es nur, weil eine Funktion dort noch fehlt, ist das ein schwacher Beleg – das täte auch ein leerer Test.
2. Geänderte Tests: Tests aus der Zeit vor dem Auftrag müssen in ihrer alten Fassung weiter bestehen.
3. Gegenprobe (Python): Geänderte Stellen werden einzeln verfälscht; mindestens ein Test muss das bemerken.

Verfälschter Code kann Schaden anrichten (umgedrehte Bedingung vor einem Löschbefehl). Die Gegenprobe läuft deshalb nur
mit dem Schreibschutz aus abschottung.py, also nur unter Windows, und lässt Funktionen aus, die löschen, senden oder
Programme starten.

Die Stufen heißen im Code belegt, teilweise und nicht, in der App „Aussagekraft der Tests: hoch, mittel, gering“. Sie
sagen nichts darüber, ob der Code richtig ist: Die Tests schreibt meist dasselbe Modell, mit demselben Missverständnis.
Gesehen 26.12.2026 an schweren Aufgaben: 18 von 35 „belegten“ Lösungen waren richtig, aber 6 von 6 „nicht belegten“."""
from __future__ import annotations

import ast
import difflib
import json
import os
import random
import re
import secrets
import shutil
import stat
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import plugins, programme, regeln, selbsttest, sprache
from .config import data_dir
from .project import NO_WINDOW, failing_tests, is_test_path

MAX_DATEIEN = 10_000
MAX_BYTES = 300_000_000
ZEIT_LAUF = 120              # Sekunden für einen Testlauf
ZEIT_GEGENPROBE = 60         # Sekunden für alle Verfälschungen zusammen
MAX_STELLEN = 12
ZU_WENIG = 0.5               # darunter ist die Aussagekraft gering, wenn die neue Funktion am alten Stand nur fehlte
GENUG_ERKANNT = 0.75         # so viele Verfälschungen müssen auffallen; im Probelauf an der App waren es 43 von 60
PAKETE = ("node_modules", "vendor")
UMBAU = re.compile(r"\b(refa[ck]tor\w*|umbau\w*|umstrukturier\w*|aufräum\w*|umbenenn\w*|benenne?\b.*\bum|verschieb\w*|"
                   r"auslager\w*|vereinfach\w*|rename|move|extract|simplif\w*|clean ?up|restructur\w*)\b", re.I)
# Am alten Stand fehlt etwas, statt dass es sich falsch verhält
_FEHLT = re.compile(r"ImportError|ModuleNotFoundError|NameError|AttributeError|SyntaxError|unexpected keyword argument|"
                    r"positional arguments? but|Cannot find module|is not a function|is not defined|is not a constructor|"
                    r"error (?:CS|TS)\d+|cannot find symbol|undefined: |unresolved import|cannot find (?:function|value)|"
                    r"Call to undefined|Class .{1,80} not found|NoSuchMethodError")
# Funktionen, in denen eine verfälschte Bedingung außerhalb der Kopie etwas anrichten könnte
_HEIKEL = re.compile(r"\b(rmtree|unlink|rmdir|removedirs|os\.remove|truncate|shutil|subprocess|Popen|os\.system|"
                     r"os\.kill|killpg|requests\.|urlopen|httpx|aiohttp|socket|smtplib|ftplib|paramiko|boto3|"
                     r"psycopg|pyodbc|pymysql|DROP\s+TABLE|DELETE\s+FROM)", re.I)


class Unpruefbar(Exception):
    """Der Beleg lässt sich hier nicht führen; der Text sagt warum."""


class Gestoppt(Exception):
    pass


@dataclass
class Vorlage:
    """Alles, was die Prüfung braucht, festgehalten am Ende des Auftrags."""
    root: Path
    alt: dict                                       # rel -> bytes | None (gab es vor dem Auftrag nicht)
    neu: dict                                       # rel -> bytes | None (im Auftrag gelöscht)
    dateien: list                                   # alle Projektdateien
    art: str                                        # tests | selftest
    befehl: str
    text: str = ""
    regeln: list = field(default_factory=list)
    skript: tuple | None = None                     # Selbsttest: (Pfad, Inhalt)
    extra: dict = field(default_factory=dict)       # weitere Dateien des Selbsttests (C#: Projektdatei)
    env: dict = field(default_factory=dict)
    schutz: bool = False                            # Schreibschutz ist eingeschaltet: gilt dann für jeden Lauf

    def ist_test(self, rel: str) -> bool:
        return is_test_path(rel)


@dataclass
class Lauf:
    ok: bool
    tests: dict = field(default_factory=dict)       # Name -> ok | rot | fehlt
    text: str = ""
    sekunden: float = 0.0
    zeit_um: bool = False


# ---------------------------------------------------------------- Vorlage aus dem Agenten
def vorlage(agent, text: str, ergebnis: dict) -> Vorlage | None:
    """Nach einem grünen Auftrag; None, wenn es nichts zu belegen gibt."""
    if ergebnis.get("ok") is not True or ergebnis.get("check") not in ("tests", "selftest") or ergebnis.get("local"):
        return None
    proj, art, skript, extra = agent.project, ergebnis["check"], None, {}
    alt = dict(agent.toolbox.changes.originals)     # Prüfskripte des Selbsttests hat der Agent schon entfernt
    if all(is_test_path(r) for r in alt):
        return None                                 # nur Tests geändert: kein Verhalten zu belegen
    neu = {}
    for rel in alt:
        p = proj.root / rel
        neu[rel] = p.read_bytes() if p.is_file() else None
    if alt == neu:
        return None
    if art == "tests":
        befehl = proj.detect_test_command()
    else:
        quellen = getattr(agent, "_selftest_src", None) or {}
        haupt = agent._haupt_selbsttest() if quellen else None
        skript = (haupt, quellen[haupt]) if haupt else None
        if not skript or selbsttest.SQL_COPY in skript[1]:
            return None
        extra = {**{r: t for r, t in quellen.items() if r != haupt}, **(getattr(agent, "_selftest_extra", None) or {})}
        befehl = selbsttest.command(skript[0], "python" if os.name == "nt" or not shutil.which("python3") else "python3")
    if not befehl or plugins.testwerk_von(befehl):
        return None
    return Vorlage(root=proj.root, alt=alt, neu=neu, dateien=proj._list_paths(), art=art, befehl=befehl, text=text,
                   regeln=regeln.split_rules(text), skript=skript, extra=extra, env=agent.toolbox._command_env(befehl),
                   schutz=agent.settings.get("sandbox") is True and _schutz_da())


ANGABEN = (".md", ".txt", ".rst", ".json", ".lock", ".toml", ".yaml", ".yml", ".cfg", ".ini")


def nur_angaben(v: Vorlage) -> bool:
    """Nur Versionen, Paketlisten, Einstellungen und Texte geändert, kein Programmcode.

    Gesehen 29.12.2026: Nach „npm audit fix“ und einer neuen Versionsnummer stand da „Aussagekraft der Tests: gering“ mit dem
    Rat, Tests zu ergänzen. Ein Test, der an einer Versionsnummer scheitert, nützt niemandem."""
    return all(v.ist_test(r) or r.lower().endswith(ANGABEN) for r in v.neu)


# ---------------------------------------------------------------- Kopie mit altem oder neuem Stand
class Kopie:
    def __init__(self, v: Vorlage, stopp: Callable[[], bool], schutz_fuer=None):
        self.v, self.stopp = v, stopp
        self.ordner = data_dir() / "beweis" / secrets.token_hex(4)
        self.root = self.ordner / (v.root.name or "projekt")
        self._schutz_fuer, self._schutz = schutz_fuer or _abschottung, None
        self.links: list[Path] = []

    def __enter__(self):
        try:
            self._anlegen()
        except BaseException:
            self.weg()
            raise
        return self

    def __exit__(self, *a):
        self.weg()

    def _anlegen(self):
        summe, n = 0, 0
        self.root.mkdir(parents=True)
        for rel in self.v.dateien:
            if self.stopp():
                raise Gestoppt
            if rel in self.v.neu or rel in self.v.extra or (self.v.skript and rel == self.v.skript[0]):
                continue
            q = self.v.root / rel
            try:
                if q.is_symlink() or not q.is_file():
                    continue
                n, summe = n + 1, summe + q.stat().st_size
                if n > MAX_DATEIEN or summe > MAX_BYTES:
                    raise Unpruefbar(sprache.t("Das Projekt ist zu groß für eine Kopie (höchstens {0} Dateien und {1} MB).",
                                               sprache.tausend(MAX_DATEIEN), MAX_BYTES // 1_000_000))
                z = self.root / rel
                z.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(q, z)
            except OSError:
                continue                            # gesperrt oder gerade gelöscht: fehlt sie wirklich, scheitert der Lauf
        pakete_verknuepfen(self.v.root, self.root, self.links)
        if self.v.skript:
            self.schreibe(self.v.skript[0], self.v.skript[1].encode("utf-8"))
        for rel, inhalt in self.v.extra.items():
            self.schreibe(rel, inhalt.encode("utf-8"))
        self.stand(True, True)

    def schreibe(self, rel: str, inhalt: bytes | None):
        p = self.root / rel
        if inhalt is None:
            if p.is_file():
                p.unlink()
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and not os.access(p, os.W_OK):
            p.chmod(stat.S_IWRITE | stat.S_IREAD)
        p.write_bytes(inhalt)

    def stand(self, quelle_neu: bool, tests_neu: bool):
        """Geänderte Dateien auf den alten oder neuen Stand bringen, Programmcode und Tests getrennt."""
        for rel in self.v.neu:
            neu = tests_neu if self.v.ist_test(rel) else quelle_neu
            self.schreibe(rel, (self.v.neu if neu else self.v.alt)[rel])

    def schutz(self):
        """Schreibschutz für die Kopie (Unpruefbar, wenn es ihn hier nicht gibt)."""
        if self._schutz is None:
            self._schutz = self._schutz_fuer(self.root)
        return self._schutz

    def weg(self):
        if self._schutz is not None and hasattr(self._schutz, "entfernen"):
            try:
                self._schutz.entfernen()
            except Exception:  # noqa: BLE001 – die App holt das beim nächsten Start nach
                pass
        if links_loesen(self.links):
            _ordner_weg(self.ordner)


def pakete_verknuepfen(quelle: Path, ziel: Path, links: list | None = None) -> list[Path]:
    """Installierte Pakete nur verknüpfen: Kopieren dauerte bei node_modules oft länger als die ganze Prüfung."""
    links = [] if links is None else links
    for name in PAKETE:
        q, z = quelle / name, ziel / name
        if not q.is_dir() or z.exists():
            continue
        for p in [*q.iterdir(), *(x for d in q.glob("@*") if d.is_dir() for x in d.iterdir())]:
            if _ist_link(p) and quelle.resolve() in p.resolve().parents and q.resolve() not in p.resolve().parents:
                # Workspace: Das Paket zeigt zurück ins Projekt, der alte Stand liefe dann mit neuem Code
                raise Unpruefbar(sprache.t("{0} verweist auf Ordner im Projekt (Workspaces).", name))
        try:
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(q), str(z))
            else:
                z.symlink_to(q, target_is_directory=True)
            links.append(z)
        except OSError as e:
            raise Unpruefbar(sprache.t("{0} ließ sich nicht verknüpfen: {1}", name, e)) from None
    return links


def links_loesen(links: list) -> bool:
    """Nur die Verknüpfungen entfernen, nie ihren Inhalt. False: Den Ordner dann liegen lassen, statt in echte Pakete
    hineinzulöschen."""
    for z in links:
        try:
            os.rmdir(z) if os.name == "nt" else z.unlink()
        except OSError:
            return False
    return True


def _ist_link(p: Path) -> bool:
    return p.is_symlink() or bool(getattr(os.path, "isjunction", lambda x: False)(p))


def _ordner_weg(ordner: Path):
    def frei(f, p, _e):
        try:
            os.chmod(p, stat.S_IWRITE)
            f(p)
        except OSError:
            pass
    for _ in range(5):                              # Windows: Ein beendeter Testlauf hält Dateien noch kurz fest
        shutil.rmtree(ordner, onerror=frei)
        if not ordner.exists():
            return
        time.sleep(0.3)


def aufraeumen():
    """Kopien einer abgestürzten App löschen (beim Start)."""
    basis = data_dir() / "beweis"
    for d in basis.iterdir() if basis.is_dir() else []:
        if time.time() - d.stat().st_mtime < 3600:
            continue                                # gehört vielleicht einer zweiten, laufenden App
        for name in PAKETE:
            for z in d.glob(f"*/{name}"):
                if _ist_link(z):
                    os.rmdir(z) if os.name == "nt" else z.unlink()
        _ordner_weg(d)


def _schutz_da() -> bool:
    from . import abschottung
    return abschottung.verfuegbar()


def _abschottung(root: Path):
    from . import abschottung
    if not abschottung.verfuegbar():
        raise Unpruefbar(sprache.t("Den nötigen Schreibschutz gibt es nur unter Windows."))
    try:
        a = abschottung.Abschottung(root)
        a.einrichten()
        return a
    except (abschottung.AbschottungFehler, OSError) as e:
        raise Unpruefbar(sprache.t("Der Schreibschutz lässt sich nicht einrichten: {0}", e)) from None


# ---------------------------------------------------------------- Tests ausführen
_PYTEST = re.compile(r"^(\S*python[\d.]*(?:\.exe)?|py) -m pytest(?: -q)?$")
_UNITTEST = re.compile(r"^(\S*python[\d.]*(?:\.exe)?|py) -m unittest$")
_UT_ZEILE = re.compile(r"^(\w+) \(([\w.]+)\)(?:\n[^\n]*)? \.\.\. (?:[^\n]*\n)*?(ok|FAIL|ERROR|skipped|expected failure)", re.M)


_BERICHT = ".beweis.xml"
_LAEUFT_JS = re.compile(r"^(?:cross-env\s+)?(?:npx\s+)?(jest|vitest|mocha|node --test)\b[^&|;<>]*$")
_LAEUFT_PHP = re.compile(r"^(?:php\s+)?(?:@php\s+)?[\w./\\-]*phpunit(?:\.bat|\.phar)?\b[^&|;<>]*$")


def mit_bericht(befehl: str, root: Path) -> tuple[str, dict] | None:
    """Testbefehl, der jeden Test einzeln in eine Datei schreibt: (Befehl, Umgebung). None: Das Werkzeug kann es nicht oder
    ist unbekannt. Python hat seinen eigenen Weg (Laeufer)."""
    def skript(datei: str) -> str:
        try:
            s = (json.loads((root / datei).read_text(encoding="utf-8")).get("scripts") or {}).get("test", "")
        except (OSError, ValueError, AttributeError):
            return ""
        return " ".join((s[0] if isinstance(s, list) and len(s) == 1 else s if isinstance(s, str) else "").split())
    node = {"NODE_OPTIONS": f"--test-reporter=junit --test-reporter-destination={_BERICHT}"}
    if befehl.startswith("node --test") and not re.search(r"[&|;<>]|--test-reporter", befehl):
        return befehl, node
    if befehl == "npm test":
        s = skript("package.json")
        if not (m := _LAEUFT_JS.match(s)) or re.search(r"--(?:test-)?reporter|--watch|--json", s):
            return None
        if m[1] == "node --test":
            return befehl, node
        return befehl + {"jest": f" -- --json --outputFile={_BERICHT}", "vitest": f" -- --run --reporter=junit --outputFile={_BERICHT}",
                         "mocha": f" -- --reporter xunit --reporter-option output={_BERICHT}"}[m[1]], {}
    if _LAEUFT_PHP.match(befehl) and "--log-junit" not in befehl:
        return f"{befehl} --log-junit {_BERICHT}", {}
    if befehl == "composer test" and _LAEUFT_PHP.match(s := skript("composer.json")) and "--log-junit" not in s:
        return f"composer test -- --log-junit {_BERICHT}", {}
    teile = befehl.split(" && ")
    if all(re.match(r"dotnet test\b[^&|;<>]*$", t) and "--logger" not in t for t in teile):
        return " && ".join(f'{t} --logger "trx;LogFilePrefix=beweis" --results-directory .beweis_trx' for t in teile), {}
    return None


def _art(meldung: str) -> str:
    return "fehlt" if _FEHLT.search(meldung[:2000]) else "rot"


def bericht_lesen(root: Path) -> dict:
    """Ergebnis von mit_bericht: Test → ok | rot | fehlt."""
    out: dict[str, str] = {}
    for trx in sorted((root / ".beweis_trx").glob("*.trx")):
        try:
            baum = ET.parse(trx)
        except (OSError, ET.ParseError):
            continue
        for e in (e for e in baum.iter() if e.tag.endswith("}UnitTestResult")):
            meldung = next((k.text or "" for k in e.iter() if k.tag.endswith("}Message")), "")
            wie = {"Passed": "ok", "Failed": _art(meldung)}.get(e.get("outcome") or "")
            if wie:
                out[e.get("testName") or ""] = wie
    try:
        text = (root / _BERICHT).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    if text.lstrip().startswith("{"):                       # jest
        try:
            dateien = json.loads(text).get("testResults") or []
        except (ValueError, AttributeError):
            return out
        for d in dateien:
            for t in d.get("assertionResults") or []:
                wie = {"passed": "ok", "failed": _art("\n".join(t.get("failureMessages") or []))}.get(t.get("status"))
                if wie:
                    out[t.get("fullName") or t.get("title") or ""] = wie
        return out
    try:
        baum = ET.fromstring(text)
    except ET.ParseError:
        return out

    def rein(n, weg: tuple):
        for k in n:
            if k.tag == "testsuite":                        # node schreibt „describe“ als Gruppe, die Klasse heißt immer „test“
                rein(k, (*weg, k.get("name") or ""))
            elif k.tag == "testcase":
                gruppe = [k.get("classname")] if k.get("classname") not in (None, "", "test") else [w for w in weg if w]
                if any(f.tag == "skipped" for f in k):
                    continue
                fehler = next((f for f in k if f.tag in ("failure", "error")), None)
                out["::".join(x for x in [*gruppe, k.get("name")] if x)] = "ok" if fehler is None else _art(
                    fehler.get("message") or (fehler.text or "").strip())
    rein([baum] if baum.tag in ("testsuite", "testcase") else baum, ())
    return out


class Laeufer:
    def __init__(self, k: Kopie, stopp: Callable[[], bool]):
        self.k, self.v, self.stopp = k, k.v, stopp
        geaendert = [r for r, inhalt in self.v.neu.items() if inhalt is not None and self.v.ist_test(r)
                     and re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", r)]
        self.testdateien = geaendert                # nur diese laufen lassen; ohne geänderte Tests alle
        self.pytest = _PYTEST.match(self.v.befehl) if self.v.art == "tests" else None
        self.unittest = _UNITTEST.match(self.v.befehl) if self.v.art == "tests" else None
        self.bericht = None if self.pytest or self.unittest or self.v.art != "tests" else mit_bericht(self.v.befehl, self.k.root)

    def lauf(self, schutz=None, zeit: float = ZEIT_LAUF, nur: list | None = None, kurz: bool = False) -> Lauf:
        dateien = self.testdateien if nur is None else nur
        ziele = "".join(f' "{r}"' for r in dateien)
        xml = self.k.root / ".beweis.xml"
        if self.pytest:
            xml.unlink(missing_ok=True)
            befehl = (f"{self.pytest[1]} -m pytest -q -p no:cacheprovider --junitxml=.beweis.xml"
                      f"{' -x' if kurz else ''}{ziele}")
        elif self.unittest:
            befehl = f"{self.unittest[1]} -m unittest -v{' -f' if kurz else ''}{ziele}"
        elif self.bericht:
            befehl = self.bericht[0]
            (self.k.root / _BERICHT).unlink(missing_ok=True)
            shutil.rmtree(self.k.root / ".beweis_trx", ignore_errors=True)
        else:
            befehl = self.v.befehl
        code, text, dauer, zeit_um = self._starte(befehl, schutz, zeit)
        r = Lauf(ok=code == 0 and not zeit_um, text=text, sekunden=dauer, zeit_um=zeit_um)
        if self.pytest:
            r.tests = _junit(xml)
        elif self.unittest:
            r.tests = _unittest(text)
        elif self.v.art == "selftest":
            r.tests = _selbsttest(text)
        elif self.bericht and (einzeln := bericht_lesen(self.k.root)):
            r.tests = einzeln
        else:
            schwach = "fehlt" if _FEHLT.search(text) else "rot"
            r.tests = {n: schwach for n in failing_tests(text, 100)}
        return r

    def _starte(self, befehl: str, schutz, zeit: float):
        env = dict(self.v.env or os.environ)
        env.update(self.bericht[1] if self.bericht else {})
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", NO_COLOR="1", CI="1", MPLBACKEND="Agg")
        if (self.k.root / "src").is_dir():
            # Mit „pip install -e“ eingerichtete Projekte lüden sonst den Code aus dem echten Ordner
            env["PYTHONPATH"] = os.pathsep.join(x for x in (str(self.k.root / "src"), env.get("PYTHONPATH")) if x)
        kw = {"creationflags": NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {
            "start_new_session": True}
        t0 = time.perf_counter()
        try:
            if schutz is not None:
                p = schutz.starten(befehl, env=schutz.umgebung(env, zwischenspeicher=False), cwd=self.k.root)
            else:
                p = subprocess.Popen(befehl, shell=True, cwd=self.k.root, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
        except Exception as e:  # noqa: BLE001 – AbschottungFehler oder OSError: hier nicht prüfbar
            raise Unpruefbar(sprache.t("Die Tests ließen sich in der Kopie nicht starten: {0}", e)) from None
        aus, zeit_um = programme.Ausgabe(p.stdout), False
        while True:
            try:
                p.wait(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                zeit_um = time.perf_counter() - t0 > zeit
                if zeit_um or self.stopp():
                    programme.kill_tree(p)
                    break
        text = _text(aus.fertig())
        if self.stopp():
            raise Gestoppt
        return p.returncode, text, time.perf_counter() - t0, zeit_um


def _text(roh: bytes) -> str:
    """Ausgabe mit einheitlichen Zeilenenden: Unter Windows schreibt Python „\\r\\n“, damit endet hier keine Zeile."""
    return roh.decode("utf-8", "replace").replace("\r\n", "\n")


def _junit(xml: Path) -> dict:
    try:
        baum = ET.parse(xml)
    except (OSError, ET.ParseError):
        return {}
    out = {}
    for c in baum.iter("testcase"):
        name = "::".join(x for x in (c.get("classname"), c.get("name")) if x)
        art = "ok"
        for f in c:
            if f.tag == "skipped":
                art = "aus"
            elif f.tag in ("failure", "error"):
                # Nur die Meldung zählt; im Text dahinter steht auch der Quelltext des Tests
                art = "fehlt" if _FEHLT.search((f.get("message") or "")[:2000]) or (
                    f.tag == "error" and _FEHLT.search(f.text or "")) else "rot"
        out[name] = art
    return {n: a for n, a in out.items() if a != "aus"}


def _unittest(text: str) -> dict:
    out = {}
    for m in _UT_ZEILE.finditer(text):
        name = m[2] if m[2].endswith("." + m[1]) else f"{m[2]}.{m[1]}"
        out[name] = {"ok": "ok", "expected failure": "ok", "skipped": "aus"}.get(m[3], "rot")
    for block in re.split(r"^={20,}$", text, flags=re.M)[1:]:
        m = re.match(r"\s*(?:FAIL|ERROR): (\w+) \(([\w.]+)\)", block)
        if m:
            name = m[2] if m[2].endswith("." + m[1]) else f"{m[2]}.{m[1]}"
            meldung = next((z for z in reversed(re.split(r"^-{20,}$", block, flags=re.M)[1:2] or [""])), "")
            letzte = [z for z in meldung.splitlines() if re.match(r"\w[\w.]*(Error|Exception)\b", z)]
            out[name] = "fehlt" if letzte and _FEHLT.search(letzte[-1]) else "rot"
    return {n: a for n, a in out.items() if a != "aus"}


def _selbsttest(text: str) -> dict:
    out = {}
    for m in re.finditer(r"^(OK   |FEHLT) (.+?)\s*$", text, re.M):
        name, _, info = m[2].partition(" – ")
        n, k = name, 2
        while n in out:
            n, k = f"{name} ({k})", k + 1
        out[n] = "ok" if m[1] == "OK   " else "fehlt" if _FEHLT.search(info) else "rot"
    return out


# ---------------------------------------------------------------- Gegenprobe
_UMKEHR = {ast.Eq: "!=", ast.NotEq: "==", ast.Lt: ">=", ast.Gt: "<=", ast.LtE: ">", ast.GtE: "<", ast.In: "not in",
           ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is"}
_RECHNEN = {ast.Add: "-", ast.Sub: "+", ast.Mult: "/", ast.Div: "*", ast.FloorDiv: "*"}
_MELDUNG = re.compile(r"\b(print|log\w*|warn\w*|debug|info)\s*[.(]")


def geaenderte_zeilen(alt: str, neu: str) -> set[int]:
    a, n, vorn = alt.split("\n"), neu.split("\n"), 0
    while vorn < min(len(a), len(n)) and a[vorn] == n[vorn]:
        vorn += 1
    hinten = 0
    while hinten < min(len(a), len(n)) - vorn and a[-1 - hinten] == n[-1 - hinten]:
        hinten += 1                                 # gleicher Anfang und gleiches Ende: große Dateien vergleicht difflib langsam
    out: set[int] = set()
    for tag, _a, _b, c, d in difflib.SequenceMatcher(None, a[vorn:len(a) - hinten], n[vorn:len(n) - hinten],
                                                     autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            out.update(range(vorn + c + 1, vorn + d + 1))
    return out


def stellen(quelltext: str, zeilen: set[int]) -> list[tuple[int, str, int]]:
    """Mögliche Verfälschungen: (Zeile, neue Zeile, Rang). Rang 0 ändert eine Entscheidung oder ein Ergebnis, Rang 1 streicht
    eine Anweisung (nur, wenn es sonst zu wenig zu prüfen gibt). Meldungen und reine Texte bleiben außen vor."""
    try:
        baum = ast.parse(quelltext)
    except (SyntaxError, ValueError):
        return []
    zeile = quelltext.split("\n")
    if "\r" in quelltext.replace("\r\n", "") or "\f" in quelltext:
        return []                                   # Zeilen zählten für ast anders als hier
    gesperrt: set[int] = set()
    for f in ast.walk(baum):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            koerper = "\n".join(zeile[f.lineno - 1:f.end_lineno])
            if _HEIKEL.search(koerper):
                gesperrt.update(range(f.lineno, f.end_lineno + 1))
        elif isinstance(f, ast.JoinedStr):          # Python bis 3.11 nennt in f-Texten falsche Spalten
            gesperrt.update(range(f.lineno, f.end_lineno + 1))
        elif isinstance(f, ast.If) and "__name__" in ast.unparse(f.test):
            gesperrt.update(range(f.lineno, f.end_lineno + 1))
    eltern = {k: n for n in ast.walk(baum) for k in ast.iter_child_nodes(n)}

    def spalte(z, byte):
        return len(zeile[z - 1].encode("utf-8")[:byte].decode("utf-8", "ignore"))
    out, gesehen = [], set()

    def dazu(n, von, bis, ersatz, rang=0):
        z = zeile[n.lineno - 1]
        a, b = spalte(n.lineno, von), spalte(n.lineno, bis)
        neu = z[:a] + ersatz + z[b:]
        if neu == z or (n.lineno, neu) in gesehen or _MELDUNG.search(z):
            return
        try:
            ast.parse("\n".join([*zeile[:n.lineno - 1], neu, *zeile[n.lineno:]]))
        except (SyntaxError, ValueError):
            return
        gesehen.add((n.lineno, neu))
        out.append((n.lineno, neu, rang))
    for n in ast.walk(baum):
        z = getattr(n, "lineno", 0)
        if z not in zeilen or z in gesperrt or n.end_lineno != z:
            continue
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            von, bis = n.left.end_col_offset, n.comparators[0].col_offset
            if not re.search(r"[()]", zeile[z - 1][spalte(z, von):spalte(z, bis)]):
                dazu(n, von, bis, f" {_UMKEHR[type(n.ops[0])]} ")
            for k in (n.left, *n.comparators):
                if isinstance(k, ast.Constant) and type(k.value) is int:
                    dazu(k, k.col_offset, k.end_col_offset, str(k.value + 1))
        elif isinstance(n, ast.BoolOp):
            von, bis = n.values[0].end_col_offset, n.values[1].col_offset
            if not re.search(r"[()]", zeile[z - 1][spalte(z, von):spalte(z, bis)]):
                dazu(n, von, bis, " or " if isinstance(n.op, ast.And) else " and ")
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            dazu(n, n.col_offset, n.operand.col_offset, "")
        elif isinstance(n, ast.BinOp) and type(n.op) in _RECHNEN and not any(
                isinstance(x, ast.Constant) and isinstance(x.value, str) for x in ast.walk(n)):
            von, bis = n.left.end_col_offset, n.right.col_offset
            if not re.search(r"[()]", zeile[z - 1][spalte(z, von):spalte(z, bis)]):
                dazu(n, von, bis, f" {_RECHNEN[type(n.op)]} ")
        elif isinstance(n, ast.Constant) and type(n.value) is bool:
            dazu(n, n.col_offset, n.end_col_offset, str(not n.value))
        elif isinstance(n, ast.Return) and n.value is not None and not (
                isinstance(n.value, ast.Constant) and n.value.value is None):
            dazu(n, n.col_offset, n.end_col_offset, "return None")
        elif isinstance(n, (ast.Assign, ast.AugAssign, ast.Expr, ast.Raise)) and not isinstance(eltern.get(n), ast.ClassDef) \
                and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
            dazu(n, n.col_offset, n.end_col_offset, "pass", 1)
    return out


def auswahl(moeglich: list[tuple], hoechstens: int = MAX_STELLEN) -> list[tuple]:
    """Verteilt über Dateien und Zeilen, immer gleich für denselben Code. Rang 1 nur, wenn es sonst weniger als drei sind."""
    erste = [m for m in moeglich if m[3] == 0]
    if len(erste) < 3:
        erste = moeglich
    je_zeile: dict[tuple, list] = {}
    for m in erste:
        je_zeile.setdefault(m[:2], []).append(m)
    rnd = random.Random(len(erste))
    gruppen = [rnd.sample(g, len(g)) for g in je_zeile.values()]
    rnd.shuffle(gruppen)
    out = []
    while gruppen and len(out) < hoechstens:
        for g in gruppen:
            out.append(g.pop())
        gruppen = [g for g in gruppen if g]
    return sorted(out[:hoechstens])


def _gegenprobe(k: Kopie, l: Laeufer, basis: Lauf) -> dict:
    v, moeglich, texte = k.v, [], {}
    leer = {"geprueft": 0, "erkannt": 0, "offen": [], "grund": ""}
    quelle = [r for r, i in v.neu.items() if i is not None and not v.ist_test(r)]
    if not any(r.endswith(".py") for r in quelle) or (v.art == "selftest" and not v.skript[0].endswith(".py")):
        return {**leer, "grund": sprache.t("Die Fehlerprobe gibt es bisher nur für Python.")}
    for rel in quelle:
        if not rel.endswith((".py", ".pyw")):
            continue
        try:
            neu, alt = v.neu[rel].decode("utf-8"), (v.alt[rel] or b"").decode("utf-8")
        except UnicodeDecodeError:
            continue
        texte[rel] = neu
        moeglich += [(rel, z, t, rang) for z, t, rang in stellen(neu, geaenderte_zeilen(alt, neu))]
    if not moeglich:
        return {**leer, "grund": sprache.t("In den geänderten Zeilen gibt es nichts, was sich gefahrlos verfälschen lässt.")}
    try:
        schutz = k.schutz()
        probe = l.lauf(schutz)
    except Unpruefbar as e:
        return {**leer, "grund": str(e)}
    gut = {n for n, a in basis.tests.items() if a == "ok"}
    if (gut and any(probe.tests.get(n) != "ok" for n in gut)) or (not gut and not probe.ok):
        return {**leer, "grund": sprache.t("Die Tests laufen mit Schreibschutz nicht.")}
    ende, r = time.perf_counter() + ZEIT_GEGENPROBE, dict(leer, offen=[])
    zeit = max(5.0, 4 * probe.sekunden)
    for rel, z, neue_zeile, _rang in auswahl(moeglich):
        if time.perf_counter() + probe.sekunden > ende:
            r["grund"] = sprache.t("Nach {0} Sekunden beendet.", ZEIT_GEGENPROBE)
            break
        zeilen = texte[rel].split("\n")
        alte_zeile, zeilen[z - 1] = zeilen[z - 1], neue_zeile
        k.schreibe(rel, "\n".join(zeilen).encode("utf-8"))
        try:
            m = l.lauf(schutz, zeit=zeit, kurz=probe.ok)
        finally:
            k.schreibe(rel, v.neu[rel])
        r["geprueft"] += 1
        # Eine Endlosschleife oder ein Absturz ist auch bemerkt worden
        if m.zeit_um or (any(a != "ok" for n, a in m.tests.items() if n in gut or n not in basis.tests) or not m.tests
                         if gut else not m.ok):
            r["erkannt"] += 1
        else:
            r["offen"].append({"datei": rel, "zeile": z, "alt": alte_zeile.strip()[:200], "neu": neue_zeile.strip()[:200]})
    return r


# ---------------------------------------------------------------- Anforderungen
def anforderungen(liste: list[str], skript: str) -> list[dict]:
    """Zu jeder Regel des Auftrags die Prüfung, die im Selbsttest unter ihrer Kennzeichnung (# R3) steht."""
    zeilen, zu = skript.splitlines(), {}
    for i, z in enumerate(zeilen):
        for nr in regeln.covered(z):
            name = next((m[2] for w in zeilen[i:i + 8] if (m := re.search(r"pruefe\(\s*([\"'`])(.+?)\1", w))), "")
            zu.setdefault(nr, name)
    return [{"nr": i, "text": r[:200], "test": zu.get(i, "")[:120], "ok": i in zu} for i, r in enumerate(liste, 1)]


# ---------------------------------------------------------------- Urteil
def urteil(b: dict, umbau: bool = False) -> str:
    """belegt | teilweise | nicht. Streng: Im Zweifel die kleinere Stufe."""
    vor, g = b["vorher"], b["gegenprobe"]
    gegen = None if not g["geprueft"] else g["erkannt"] >= GENUG_ERKANNT * g["geprueft"]
    if not vor["rot"] and not vor["fehlt"]:
        return "teilweise" if umbau and gegen is not False else "nicht"
    if g["geprueft"] and g["erkannt"] < ZU_WENIG * g["geprueft"] and not vor["rot"]:
        return "nicht"                              # nur „fehlte vorher“, und Fehler fallen auch kaum auf
    if gegen and not b["alte_tests"] and all(a["ok"] for a in b["anforderungen"]):
        return "belegt"
    return "teilweise"


def wirkungslos(b: dict | None) -> bool:
    """Die Tests bestehen auch ohne die Änderung, und es war kein Umbau. Nur das zählt bei mehreren Versuchen.

    Wie viele eingebaute Fehler die Tests bemerken, sagt nichts darüber, welche Lösung richtig ist. Gesehen 26.12.2026:
    falsche Lösungen im Schnitt 10,5 von 12, richtige 10,0; zweimal ersetzte ein falscher Versuch einen richtigen."""
    return bool(b) and b["status"] in ("belegt", "teilweise", "nicht") and not b.get("umbau") \
        and not b["vorher"]["rot"] and not b["vorher"]["fehlt"]


def pruefen(v: Vorlage, stopp: Callable[[], bool] = lambda: False, schutz_fuer=None) -> dict:
    """Die ganze Prüfung. Wirft nie; ohne Ergebnis steht der Grund in „grund“."""
    t0 = time.perf_counter()
    b = {"status": "unpruefbar", "art": v.art, "grund": "", "vorher": {"tests": 0, "rot": 0, "fehlt": 0, "beispiele": []},
         "gegenprobe": {"geprueft": 0, "erkannt": 0, "offen": [], "grund": ""}, "alte_tests": [], "anforderungen": [],
         "umbau": bool(UMBAU.search(v.text)), "dateien": sorted(v.neu)[:50]}
    try:
        with Kopie(v, stopp, schutz_fuer) as k:
            _pruefen(v, k, Laeufer(k, stopp), b)
        b["status"] = urteil(b, b["umbau"])
    except Unpruefbar as e:
        b["grund"] = str(e)
    except Gestoppt:
        b["status"] = "abgebrochen"
    except Exception as e:  # noqa: BLE001 – ein Fehler hier darf den fertigen Auftrag nicht stören
        from . import protokoll
        b["grund"] = sprache.t("Interner Fehler (Nr. {0}), Details im Fehlerprotokoll.", protokoll.error("Prüfung der Tests", e))
    b["sekunden"] = round(time.perf_counter() - t0, 1)
    return b


def _pruefen(v: Vorlage, k: Kopie, l: Laeufer, b: dict):
    schutz = k.schutz() if v.schutz else None
    neu = l.lauf(schutz)
    if neu.zeit_um:
        raise Unpruefbar(sprache.t("Die Tests dauern länger als {0} Sekunden.", ZEIT_LAUF))
    gut = [n for n, a in neu.tests.items() if a == "ok"]
    if not neu.ok and not gut:
        raise Unpruefbar(sprache.t("Die Tests laufen in einer Kopie des Projekts nicht."))
    if v.art == "selftest":
        b["anforderungen"] = anforderungen(v.regeln, v.skript[1])

    k.stand(False, True)
    alt = l.lauf(schutz)
    vor = b["vorher"]
    if gut:
        # Fehlt ein Test ganz, ließ sich seine Datei am alten Stand nicht laden
        arten = {n: alt.tests.get(n, "fehlt") for n in gut}
        if alt.zeit_um and not alt.tests:
            arten = {n: "rot" for n in gut}
        vor.update(tests=len(gut), rot=sum(a == "rot" for a in arten.values()), fehlt=sum(a == "fehlt" for a in arten.values()),
                   beispiele=[n for n, a in arten.items() if a == "rot"][:5])
    elif not alt.ok:
        art = "fehlt" if _FEHLT.search(alt.text) and not alt.zeit_um else "rot"
        vor.update({art: max(1, len(alt.tests))}, beispiele=list(alt.tests)[:5])
    k.stand(True, True)

    frueher = [r for r, i in v.alt.items() if v.ist_test(r) and i is not None and i != v.neu[r]]
    if frueher and v.art == "tests":
        k.stand(True, False)
        nur = [r for r in frueher if r in l.testdateien or v.neu[r] is None] if l.pytest or l.unittest else None
        a = l.lauf(schutz, nur=nur or None)
        b["alte_tests"] = ([n for n, x in a.tests.items() if x != "ok"] or ([] if a.ok else frueher))[:20]
        k.stand(True, True)
    b["gegenprobe"] = _gegenprobe(k, l, neu)


# ---------------------------------------------------------------- Texte
def markdown(b: dict) -> str:
    """Kurzer Befund für die Beschreibung eines Pull-Requests. Ohne Programmzeilen."""
    kopf = {"belegt": sprache.t("hoch"), "teilweise": sprache.t("mittel"), "nicht": sprache.t("gering")}.get(b["status"])
    if not kopf:
        return ""
    v, g = b["vorher"], b["gegenprobe"]
    out = [f"**{sprache.t('Aussagekraft der Tests')}: {kopf}**", "",
           "- " + (sprache.t("Selbsttest") if b["art"] == "selftest" else "Tests") + ": "
           + (sprache.t("{0} scheitern ohne die Änderung", v["rot"] + v["fehlt"]) if v["rot"] + v["fehlt"]
              else sprache.t("keiner scheitert ohne die Änderung"))]
    if g["geprueft"]:
        out.append("- " + sprache.t("Fehlerprobe: {0} von {1} eingebauten Fehlern bemerkt", g["erkannt"], g["geprueft"]))
    if b["alte_tests"]:
        out.append("- " + sprache.t("Angepasste frühere Tests: {0}", len(b["alte_tests"])))
    out += ["", sprache.t("Das bewertet nur die Tests, nicht ob der Code richtig ist. Meist hat das Modell sie selbst geschrieben.")]
    return "\n".join(out)


# ---------------------------------------------------------------- im Hintergrund, nach dem Auftrag
class Hintergrund:
    """Eine Prüfung je Unterhaltung. Beginnt ein neuer Auftrag, endet sie: Zwei Testläufe stören sich leicht."""

    def __init__(self, emit: Callable[[dict], None]):
        self.emit, self.offen, self.fertig = emit, None, {}
        self._vorlage: Vorlage | None = None         # zum jüngsten Befund: gilt er für den heutigen Stand noch?
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None
        self._aktiv = False                          # der Thread lebt nach der letzten Meldung noch einen Augenblick
        self._lock = threading.Lock()

    def merken(self, tid: str, v: Vorlage | None):
        self.offen = (tid, v) if v else None

    def laeuft(self) -> bool:
        return bool(self._aktiv and self._thread and self._thread.is_alive())

    def starten(self, tid: str | None = None):
        """Vorgemerkte Prüfung beginnen (ValueError, wenn sie nicht mehr passt)."""
        with self._lock:
            if self.laeuft():
                raise ValueError(sprache.t("Die Prüfung läuft schon."))
            if not self.offen or (tid is not None and self.offen[0] != tid):
                raise ValueError(sprache.t("Die Tests lassen sich nur für den letzten Auftrag in diesem Chat prüfen."))
            (t, v), self.offen = self.offen, None
            self._halt.clear()
            self.emit({"type": "beweis", "turn": t, "status": "läuft"})
            self._thread, self._aktiv = threading.Thread(target=self._lauf, args=(t, v), daemon=True, name="beweis"), True
            self._thread.start()

    def _lauf(self, tid: str, v: Vorlage):
        b = pruefen(v, self._halt.is_set)
        self.fertig[tid], self._vorlage = b, v
        self._aktiv = False
        self.emit({"type": "beweis", "turn": tid, **b})

    def jetzt(self, tid: str, stopp: Callable[[], bool]):
        """Ohne Hintergrund, für die Warteschlange: Der nächste Auftrag bräche die Prüfung sonst sofort ab."""
        if not self.offen or self.offen[0] != tid:
            return
        (_t, v), self.offen = self.offen, None
        self.emit({"type": "beweis", "turn": tid, "status": "läuft"})
        self.fertig[tid] = b = pruefen(v, stopp)
        self._vorlage = v
        self.emit({"type": "beweis", "turn": tid, **b})

    def stoppen(self, warten: float = 15):
        self.offen = None
        self._halt.set()
        t = self._thread
        if t and t is not threading.current_thread():
            t.join(warten)

    def verwerfen(self):
        """Unterhaltung geschlossen: still beenden, ohne Meldung und ohne zu warten."""
        self.emit = lambda ev: None
        self.offen = None
        self._halt.set()

    def letzter(self, dateien) -> dict | None:
        """Jüngster Befund, wenn er alle diese Dateien abdeckt und sie seitdem niemand geändert hat.
        Sonst stünde in einem Pull-Request „hoch“ über Änderungen, die nie geprüft wurden."""
        v = self._vorlage
        if not self.fertig or v is None or not dateien or not set(dateien) <= set(v.neu):
            return None
        for rel, inhalt in v.neu.items():
            p = v.root / rel
            try:
                if (p.read_bytes() if p.is_file() else None) != inhalt:
                    return None
            except OSError:
                return None
        return next(reversed(self.fertig.values()))
