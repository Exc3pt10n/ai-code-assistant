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
class Lage:
    """Woran ein Plugin seine Texte für das Modell ausrichtet."""
    root: Path
    settings: object
    werkzeuge: frozenset = field(default_factory=frozenset)     # Namen der Werkzeuge dieses Plugins, die das Modell gerade hat


class Plugin:
    id = ""                                 # Ordnername, auch in den Einstellungen gespeichert
    name = ""                               # Eigenname, wird nicht übersetzt
    werkzeuge: tuple[Werkzeug, ...] = ()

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
