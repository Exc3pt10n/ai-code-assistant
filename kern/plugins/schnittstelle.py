"""Was ein Plugin von der App bekommt und was es ihr liefert.

Ein Plugin ist eine Klasse mit den Methoden von `Plugin`; jede ist freiwillig bis auf `passt`. Seine Werkzeuge bekommen als ersten
Wert eine `App`. Alles, was eine Zustimmung braucht (Dateien ändern, Befehle, Internet, Seiten öffnen), geht über sie: Gefragt wird
im Kern, nie im Plugin."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import gitchat, sprache


# ---------------------------------------------------------------- Was ein Plugin liefert
@dataclass(frozen=True)
class Werkzeug:
    name: str                               # so ruft es das Modell auf; über alle Plugins und die App eindeutig
    lauf: Callable                          # lauf(app, **Angaben des Modells) → ergebnis(…)
    anzeige: Callable[[dict], str]          # Angaben des Modells → kurzer Text für die Oberfläche
    aendert: bool = False                   # ändert Dateien im Projekt: gilt als Änderung, nicht bei reinen Prüfaufträgen
    testlauf: bool = False                  # startet etwas im Wegwerf-Linux und lässt das Projekt, wie es ist: auch bei Prüfaufträgen


@dataclass(frozen=True)
class Befehl:
    """Ein „/name“ mit festem Ablauf. Eingebaute und eigene Befehle sowie Skills mit gleichem Namen gehen vor."""
    name: str
    lauf: Callable                          # lauf(ablauf, Text nach dem Befehl) → Antwort als Markdown, übersetzt
    beschreibung: Callable[[], str]
    argumente: Callable[[], str] = lambda: ""


class Abbruch(Exception):
    """Ein Befehl kann nicht weiter. Der Text ist übersetzt und erscheint als Fehler des Auftrags."""


@dataclass(frozen=True)
class Lage:
    """Woran ein Plugin seine Texte für das Modell ausrichtet."""
    root: Path
    settings: object
    werkzeuge: frozenset = field(default_factory=frozenset)     # Namen der Werkzeuge dieses Plugins, die das Modell gerade hat


class Plugin:
    id = ""                                 # Ordnername, auch in den Einstellungen gespeichert
    name = ""                               # Eigenname, wird nicht übersetzt
    werkzeuge: tuple[Werkzeug, ...] = ()
    befehle: tuple[Befehl, ...] = ()

    def beschreibung(self) -> str:
        """Ein Satz für die Einstellungen: Wofür ist es, und wann ist es dabei?"""
        return ""

    def kann(self) -> list[str]:
        """Einzelheiten für die Einstellungen, je Fähigkeit ein kurzer Punkt."""
        return []

    def passt(self, root: Path) -> bool:
        """Gehört das geöffnete Projekt zu diesem Gebiet? Läuft oft, muss also schnell sein."""
        raise NotImplementedError

    def angebot(self, root: Path, settings) -> list[dict]:
        """Beschreibungen (`funktion`) der Werkzeuge, die gerade gehen."""
        return []

    def anweisung(self, lage: Lage) -> str:
        """Englischer Text für die Systemanweisung, beginnt mit einem Zeilenumbruch."""
        return ""

    def hinweis(self, lage: Lage, text: str) -> str:
        """Englischer Zusatz zu einem Auftrag, wenn dessen Text etwas Bestimmtes verlangt."""
        return ""

    def betrifft(self, rel: str) -> bool:
        """Kann eine Änderung an dieser Datei `befunde` verändern?"""
        return False

    def befunde(self, root: Path, lies: Callable[[str], str | None]) -> list[tuple[str, int, str]]:
        """Probleme als (Datei, Zeile, englischer Text). Dateien nur über lies(rel) lesen: Die App ruft das für den Stand vor und nach
        der Änderung auf und meldet, was neu ist."""
        return []

    def nach_hochladen(self, app: App, pull_request: bool) -> tuple[str, str] | None:
        """Nach git push oder einem neuen Pull-Request: (Werkzeug ohne Angaben, englischer Satz davor), das die App jetzt startet."""
        return None


def ergebnis(text: str, kurz: str, ok: bool = True, detail: str = "", diff: str = "", event: dict | None = None):
    """text: englisch, für das Modell. kurz: übersetzt, für die Oberfläche."""
    from ..tools import ToolResult          # erst hier: tools.py lädt die Plugins
    return ToolResult(text, kurz, ok, detail, diff, event)


def funktion(name: str, beschreibung: str, angaben: dict, pflicht: list[str]) -> dict:
    """Beschreibung eines Werkzeugs für das Modell."""
    from ..tools import _fn
    return _fn(name, beschreibung, angaben, pflicht)


def lies_datei(root: Path, rel: str) -> str | None:
    """Text einer Projektdatei auf der Platte, None = fehlt oder unlesbar."""
    try:
        return (Path(root) / rel).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- Was die App bereitstellt
class App:
    """Zugang eines Plugins zur App, je Unterhaltung."""

    def __init__(self, kasten, plugin_id: str):
        self._k = kasten
        self.daten: dict = kasten.plugin_daten.setdefault(plugin_id, {})        # eigener Merkzettel, gilt für diese Unterhaltung

    @property
    def root(self) -> Path:
        return self._k.project.root

    @property
    def settings(self):
        return self._k.settings

    # Dateien
    def lesen(self, rel: str) -> str:
        """Text einer Projektdatei, Zeilenenden als \\n."""
        return self._k._lesen(rel)

    def schreiben(self, texte: dict[str, str], titel: str) -> str | None:
        """Dateien nach Zustimmung schreiben, Kodierung und Zeilenenden bleiben → Änderungen als Diff; None = abgelehnt."""
        diff = self._k._umbau_schreiben(texte, titel)
        if diff is not None:
            self._k.json_kaputt -= set(texte)
        return diff

    def package_json(self) -> dict:
        return self._k.project._package_json() or {}

    # Git und GitHub
    def git_fehlt(self):
        """Fertiges Ergebnis, wenn das Projekt kein Git-Repository ist, sonst None."""
        return self._k._git_root()[1]

    def github(self):
        return self._k._github()

    def repository(self) -> str | None:
        """„besitzer/name“ auf GitHub."""
        return self.github().repo_name(self.root) if (self.root / ".git").exists() else None

    def zweig(self) -> str:
        return gitchat.branch(self.root)

    # Befehle
    def befehl(self, befehl: str, timeout: int):
        """Befehl auf dem PC, mit den üblichen Rückfragen → (Ergebnis, ungekürzte Ausgabe, abgelehnt?)."""
        self._k._letzte_ausgabe = ""
        r = self._k.t_run_command(befehl, timeout=timeout)
        return r, self._k._letzte_ausgabe, sprache.beginnt(r.summary, "abgelehnt")

    def gestoppt(self) -> bool:
        return self._k.should_stop()

    def verdecken(self, text: str) -> str:
        """Schlüssel und Token unkenntlich machen."""
        return self._k._hide_token(text)

    def kuerzen(self, text: str) -> str:
        return self._k._verdichten(text)

    # Internet und Veröffentlichen
    def internet(self, adresse: str, fehlt_ok: bool = False) -> str:
        """Unveränderter Text einer Adresse, nach den Regeln und Rückfragen für Webseiten; sonst Abbruch. fehlt_ok: „“, wenn es sie nicht gibt."""
        from .. import web
        if self._k._permit_web("fetch", adresse):
            raise Abbruch(sprache.t("Ohne Zugriff auf {0} geht es nicht weiter.", adresse))
        try:
            d = web.fetch(adresse, web.MAX_BYTES, self._k.should_stop, roh=True)
        except web.WebError as e:
            if fehlt_ok and e.status == 404:
                return ""
            raise Abbruch(f"{adresse}: {e}") from None
        if d["shortened"]:
            raise Abbruch(sprache.t("{0} ist zu groß.", adresse))
        return d["text"]

    def pull_request_vorschlagen(self, repo: str, datei: str, neu: str, *, basis: tuple[str, str], zweig: str, titel: str, text: str,
                                 aenderung: str, kommentar: str = "") -> dict | None:
        """Pull-Request an ein fremdes Repository mit einer geänderten Datei, dazu ein Kommentar. Fragt immer, mit dem vollen Text; None =
        abgelehnt. basis: (Zweig, Commit), aus dem die Datei stammt. aenderung: was sich an ihr ändert, für die Rückfrage."""
        from .. import web
        alles = "\n\n".join(x for x in (titel, text, f"{datei}\n{aenderung}", kommentar) if x)
        if web.enthaelt_schluessel(alles + neu):
            raise Abbruch(sprache.t("Der Text enthält einen gespeicherten Schlüssel – nicht gesendet."))
        if self._k.settings.get("unattended") or self._k.ask("vorschlag", {
                "repo": repo, "title": titel, "file": datei, "aenderung": aenderung, "body": text, "comment": kommentar}) != "ja":
            return None
        return self.github().vorschlagen(repo, datei, neu, basis, zweig, titel, text, kommentar)

    # Wegwerf-Linux
    def linux(self):
        from .. import linux
        if self._k._linux is None:
            self._k._linux = linux.fuer(self.root)
        return self._k._linux

    def netz_erlaubt(self, befehl: str, zusatz: str = "") -> bool:
        """Fragt, ob genau dieser Befehl im Linux ins Internet darf. zusatz: was danach noch passiert."""
        ja = self._k.ask("linux_netz", {"command": befehl, "zusatz": zusatz}) == "ja"
        self._netz = befehl if ja else None
        return ja

    def im_linux(self, skript: str, sekunden: int, netz: bool = False) -> tuple[int, str]:
        """(Exit-Code, Ausgabe), 124 bei Zeitablauf. netz=True geht einmal je Zustimmung von `netz_erlaubt`."""
        if netz:
            if getattr(self, "_netz", None) != skript:
                raise PermissionError("no consent for the internet")
            self._netz = None
        code, abgelaufen, aus = self.linux().befehl(skript, sekunden, netz, self._k.should_stop)
        return (124 if abgelaufen else code), self.verdecken(aus)

    # Browser
    def seite_erlaubt(self, was: str, bereich: str) -> bool:
        """Darf die App diese Seite öffnen? „Immer“ gilt für den Bereich bis zum Neustart."""
        from ..backends import is_cloud_model
        from ..tools import ask_text
        if self._k._modus() == "alles" or bereich in self._k.allowed_pages:
            return True
        ans = self._k.ask("page", {**ask_text("what", was), "scope": bereich, "cloud": bool(is_cloud_model(self.settings.get("model")))})
        if ans == "immer":
            self._k.allowed_pages.add(bereich)
        return ans in ("ja", "immer")

    def sieht_bilder(self) -> bool:
        return bool(self._k.sees_images())


class Ablauf:
    """Was ein `Befehl` bekommt: die App, das Modell und Schritte, die der Nutzer sieht."""

    def __init__(self, agent, plugin_id: str, tid: str, aufrufe: list, schritte: list):
        from .. import review               # erst hier: review.py lädt die Plugins
        self.app = App(agent.toolbox, plugin_id)
        self._a, self._tid, self._aufrufe = agent, tid, aufrufe
        self._p = review.Pruefung(agent, tid, {"name": "review"}, aufrufe, schritte)

    @property
    def modell(self) -> str:
        """Name des gewählten Modells, „“ ohne Modell."""
        return str(self._a.settings.get("model") or "")

    def schritt(self, titel: str, fn: Callable[[], tuple]):
        """fn() → (Ergebnis, Kurztext, Einzelheiten), als Schritt gezeigt → Ergebnis."""
        return self._p._schritt(titel, fn)

    def fragen(self, auftrag: str) -> str:
        """Ein Modellaufruf ohne Werkzeuge und ohne die Unterhaltung; „“, wenn keine Antwort kam."""
        return self._p._fragen(auftrag)

    def helfer(self, auftrag: str, zeichen: int) -> str:
        """Innerhalb von `schritt`: Das Modell liest mit frischem Gedächtnis selbst im Projekt nach und kann nichts ändern
        → sein Bericht, höchstens so viele Zeichen."""
        r = self._a._run_helper(self._tid, self._p.sid, {"task": auftrag}, self._aufrufe, zeichen)
        if not r.ok:
            raise Abbruch(r.summary)
        return r.detail
