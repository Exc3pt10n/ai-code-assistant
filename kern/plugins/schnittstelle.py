"""Was ein Plugin von der App bekommt und was es ihr liefert.

Ein Plugin ist eine Klasse mit den Methoden von `Plugin`; jede ist freiwillig bis auf `passt`. Seine Werkzeuge bekommen als ersten
Wert eine `App`. Alles, was eine Zustimmung braucht (Dateien ändern, Befehle, Internet, Seiten öffnen), geht über sie: Gefragt wird
im Kern, nie im Plugin."""
from __future__ import annotations

import os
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
    testlauf: bool = False                  # startet etwas zum Prüfen, im Wegwerf-Linux oder in Office, und lässt das Projekt, wie es ist: auch bei Prüfaufträgen
    fremd: bool = False                     # das Ergebnis enthält fremden Text, etwa den Inhalt einer Seite: AICA merkt sich daraus nichts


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
class Nachschlagewerk:
    """Namen einer Bibliothek, die AICA auf Wunsch lädt. Das Modell schlägt darin nach, und die App prüft neuen Code dagegen."""
    slug: str                               # Kennung und Ordnername, klein: a-z, 0-9 und Bindestrich
    name: str                               # Eigenname, wird nicht übersetzt
    mb: int                                 # ungefähre Größe des Downloads
    endungen: tuple[str, ...]               # diese Dateien prüft `pruefe`
    anlass: tuple[str, ...]                 # entsteht so eine Datei in einem neuen Projekt, ist das Werk dabei
    gebraucht: Callable                     # gebraucht(root) → bool
    laden: Callable                         # laden(ordner, log, fortschritt) → „Name Version“; legt dort quelle.json mit name und version an
    nachsehen: Callable                     # nachsehen(ordner, titel, name) → (Funde als Text, ähnliche Namen als (Name, Ort))
    pruefe: Callable                        # pruefe({Datei: (vorher, jetzt)}, ordner, root) → [nachschlagen.Fund], nur zu neuen Zeilen
    titel: str = ""                         # Name für das Modell, wenn er anders lautet
    anzeige: Callable | None = None         # () → übersetzter Name für die Oberfläche statt name
    # Nur bei Quellen, in denen Namen fehlen können: `pruefe` liefert dann Funde mit weich=True, und die App nennt nichts „erfunden“
    unvollstaendig: str = ""                # englischer Satz für das Modell, wenn ein Name nicht darin steht
    hinweis: str = ""                       # englischer Text zu Funden in neuem Code, mit {funde}


@dataclass(frozen=True)
class Testwerk:
    """Tests in einer Sprache, die ein Programm des Plugins ausführt. Hat das Projekt keine, legt die App für den Selbsttest eine
    Testdatei neben dem Code an und löscht sie danach wieder."""
    sprache: str                            # Kennung, auch für die Oberfläche
    endung: str                             # Dateien dieser Sprache
    programm: str                           # Dateiname des Programms, daran erkennt die App den Befehl wieder
    bereit: Callable                        # () → bool, ist alles eingerichtet?
    hat_tests: Callable                     # hat_tests(root) → bool
    befehl: Callable                        # () → Testbefehl für den Projektordner
    # Selbsttest
    testdatei: str                          # Endung der Testdateien
    quelle: str                             # Endung der Dateien, zu denen eine Testdatei gehört
    marke: str                              # Zeile im Gerüst, an der die Prüfungen stehen sollen
    regelzeichen: str                       # Kommentar vor einer Regelnummer, z. B. „# R“
    geruest: Callable                       # geruest(root, geänderte Dateien) → (Testdatei, Inhalt, englischer Auftrag) oder None
    ohne_geruest: str                       # englischer Auftrag, wenn das Modell die Testdatei ganz selbst schreibt
    # Bleibende Prüfungen
    ausfuehren: str                         # so startet man die Tests von Hand
    bleibend: Callable                      # bleibend(Dateinamen) → übersetzter Auftrag
    schon_da: Callable                      # () → übersetzte Meldung: Alle haben schon Tests


@dataclass(frozen=True)
class Baustein:
    """Programm, das die App unter „Werkzeuge einrichten“ in ihren Datenordner lädt."""
    id: str
    name: str                               # deutsch, wird übersetzt
    mb: int
    endungen: tuple[str, ...]               # vorausgewählt, wenn das Projekt solche Dateien hat
    braucht: str                            # Baustein der App, der vorher da sein muss, z. B. „node“
    da: Callable                            # () → bool
    laden: Callable                         # laden(log) → (gelungen, übersetzte Meldung)
    ordner: str = ""                        # Unterordner im Werkzeugordner und feste Fassung: Damit zeigt die App ältere an
    fassung: str = ""                       # und kann sie auf Klick erneuern


@dataclass(frozen=True)
class Auswahl:
    """Einstellung eines Plugins, die nur der Nutzer ändert (Einstellungen › Plugins). Der erste Wert ist die Vorgabe."""
    id: str
    name: Callable[[], str]                 # übersetzt
    werte: tuple[tuple[str, Callable[[], str]], ...]        # (gespeicherter Wert, () → übersetzte Aufschrift)
    hilfe: Callable[[], str] = lambda: ""   # übersetzt: was die Werte bedeuten


@dataclass(frozen=True)
class Anwendung:
    """Programm zum Projekt mit einer eigenen Seite. Rechts unter „Umgebung“ öffnet der Nutzer sie per Schaltfläche und beendet sie wieder."""
    id: str                                 # eindeutig im Projekt
    name: str                               # Eigenname, wird nicht übersetzt
    knopf: str                              # übersetzte Aufschrift, z. B. „Dashboard öffnen“
    befehl: Callable                        # () → Programm mit vollem Pfad und Angaben, oder Abbruch mit Grund. Es gibt seine Adresse auf diesem PC aus
    gehoert: Callable[[str], bool]          # Ist ein laufender Befehl diese Anwendung? Das Modell kann sie auch gestartet haben
    fehler: Callable[[str], str] = str.strip    # Ausgabe eines gescheiterten Starts → verständlicher Grund


@dataclass(frozen=True)
class Lage:
    """Woran ein Plugin seine Texte für das Modell ausrichtet."""
    root: Path
    settings: object
    werkzeuge: frozenset = field(default_factory=frozenset)     # Namen der Werkzeuge dieses Plugins, die das Modell gerade hat


@dataclass(frozen=True)
class Pruefung:
    """Zugang zu Prüfprogrammen, je Prüflauf."""
    root: Path
    dateien: tuple[str, ...]                # geänderte Dateien, ohne gelöschte
    vertraut: bool                          # dürfen Programme aus dem Projektordner laufen?

    def projektprogramm(self, name: str) -> str | None:
        """Pfad eines Programms aus node_modules/.bin des Projekts; None = fehlt oder nicht erlaubt."""
        exe = self.root / "node_modules" / ".bin" / (name + (".cmd" if os.name == "nt" else ""))
        return str(exe) if self.vertraut and exe.is_file() else None

    def programm(self, name: str) -> str | None:
        """Pfad eines Programms vom PC, bei vertrauten Projekten zuerst aus dem Projektordner."""
        from .. import lint
        return lint._exe(self.root, name, self.vertraut)

    def starte(self, befehl: list[str], sekunden: int, ordner: Path | None = None, konsole: bool = False) -> str | None:
        """Ausgabe des Programms, None = lief nicht. ordner: statt des Projektordners.
        konsole: Es schreibt in der Zeichentabelle der Konsole statt in UTF-8."""
        from .. import lint
        return lint._run(befehl, ordner or self.root, timeout=sekunden, konsole=konsole)

    def uebrige(self, endungen: tuple[str, ...], hoechstens: int) -> dict[str, str]:
        """Texte der Projektdateien mit diesen Endungen, die nicht geändert wurden."""
        from .. import lint
        return {r: t for r, t in lint._sources(self.root, endungen, hoechstens).items() if r not in self.dateien}

    def rel(self, pfad: str) -> str:
        """Pfad aus der Ausgabe eines Programms, bezogen auf das Projekt."""
        from .. import lint
        return lint._rel(self.root, pfad)


class Stand:
    """Projektdateien, wie sie vor oder nach der Änderung waren: stand(rel) → Text, None = gibt es da nicht."""

    def __init__(self, root: Path, geaendert: dict[str, str | None]):
        self._root, self._texte = root, geaendert
        self.geaendert = tuple(geaendert)   # auch neue und gelöschte Dateien

    def __call__(self, rel: str) -> str | None:
        if rel not in self._texte:
            return lies_datei(self._root, rel)
        text = self._texte[rel]
        return text.replace("\r\n", "\n").removeprefix("\ufeff") if text is not None else None


class Plugin:
    id = ""                                 # Ordnername, auch in den Einstellungen gespeichert
    name = ""                               # Eigenname, wird nicht übersetzt
    werkzeuge: tuple[Werkzeug, ...] = ()
    befehle: tuple[Befehl, ...] = ()
    werke: tuple[Nachschlagewerk, ...] = ()
    testwerke: tuple[Testwerk, ...] = ()
    bausteine: tuple[Baustein, ...] = ()
    auswahl: tuple[Auswahl, ...] = ()
    # Programme, die auch den alten Stand brauchen: je (Pruefung, Texte der geänderten Dateien) → (Name, Probleme als (Datei, Zeile,
    # Regel, Text)) oder None. Die App ruft sie für den Stand nach und, wenn es Probleme gibt, vor der Änderung auf und meldet, was neu ist.
    vergleiche: tuple[Callable, ...] = ()
    # Befehle auf einem Server (Einstellungen › Server), die nur lesen und deshalb ohne Rückfrage laufen: Programm → reguläre Ausdrücke,
    # von denen einer auf alles dahinter passen muss. Nichts aufnehmen, was etwas ändert oder Zugangsdaten zeigt
    server_liest: dict[str, tuple[str, ...]] = {}
    # Ordner (klein geschrieben), die das Modell nie sehen oder ändern darf, weil Zugangsdaten oder eine Datenbank darin liegen. Die App
    # sperrt sie für Dateien, Befehle, Ausgaben und Rückgängig, auch bei ausgeschaltetem Plugin. Wo sie gelten, sagt `sperrt`
    sperrordner: tuple[str, ...] = ()
    # Dateinamen darin, deren einzelne Werte auch sonst vorkommen, etwa ein Protokoll mit Namen: In Ausgaben verdeckt die App nur ganze Zeilen
    sperre_nur_zeilen: tuple[str, ...] = ()
    # Nennt die App dem Modell auch Funde von `dateifehler`, die schon vor dem Auftrag da waren? Nur, wenn davon kaum eine Datei welche hat
    alte_fehler = True

    def wert(self, settings, auswahl: str) -> str:
        """Was der Nutzer bei einer `auswahl` gewählt hat."""
        a = next(a for a in self.auswahl if a.id == auswahl)
        w = ((settings.get("plugin_werte") or {}).get(self.id) or {}).get(auswahl)
        return w if w in [x for x, _ in a.werte] else a.werte[0][0]

    def beschreibung(self) -> str:
        """Ein Satz für die Einstellungen: Wofür ist es, und wann ist es dabei?"""
        return ""

    def kann(self) -> list[str]:
        """Einzelheiten für die Einstellungen, je Fähigkeit ein kurzer Punkt."""
        return []

    def passt(self, root: Path) -> bool:
        """Gehört das geöffnete Projekt zu diesem Gebiet? Läuft oft, muss also schnell sein."""
        raise NotImplementedError

    def sperrt(self, ordner: Path) -> bool:
        """Gelten die `sperrordner` direkt in diesem Ordner? Ein Anzeichen muss genügen, auch wenn der Rest des Projekts fehlt."""
        return False

    def befehlsregel(self, teil: str, settings) -> tuple[str, str] | None:
        """Ein Teil eines Befehls, getrennt an && ; | und Zeilen: („fragen“ oder „sperren“, übersetzter Grund), wenn er immer eine Rückfrage
        braucht, auch bei „Alles ohne Nachfrage“, oder nie laufen darf. „fremd“: nur fragen, wenn Texte von anderen im Chat stehen.
        „verlangt“: der Start einer Anwendung, nicht fragen, wenn der Nutzer ihn im Auftrag verlangt hat.
        `passt` wird nicht gefragt."""
        return None

    def angebot(self, root: Path, settings) -> list[dict]:
        """Beschreibungen (`funktion`) der Werkzeuge, die gerade gehen."""
        return []

    def anwendungen(self, root: Path) -> list[Anwendung]:
        """Anwendungen, die der Nutzer zu diesem Projekt öffnen kann. Läuft oft, muss also schnell sein."""
        return []

    def anweisung(self, lage: Lage) -> str:
        """Englischer Text für die Systemanweisung, beginnt mit einem Zeilenumbruch."""
        return ""

    def hinweis(self, lage: Lage, text: str) -> str:
        """Englischer Zusatz zu einem Auftrag, wenn dessen Text etwas Bestimmtes verlangt."""
        return ""

    def sprachregeln(self, dateien: list[str], lies: Callable[[str], str | None], sql_dialekt: str | None) -> str:
        """Englische Regeln zu Sprachen des Projekts, beginnt mit einem Leerzeichen. Die Dateiliste entscheidet, `passt` wird nicht
        gefragt. sql_dialekt: von der App erkannt, z. B. „hana“."""
        return ""

    def auftragsregeln(self, dateien: list[str], text: str) -> str:
        """Englische Regeln zu einem Auftrag, nach Dateiliste und Text. `passt` wird nicht gefragt."""
        return ""

    def neues_projekt(self, root: Path, dateien: list[str], text: str) -> str:
        """Englischer Vorschlag, hier ein Projekt dieses Fachgebiets anzufangen. Gefragt wird nur, wenn `passt` nicht zutrifft und
        Änderungen erlaubt sind. dateien: auch die ohne lesbaren Text, zum Beispiel Excel-Dateien."""
        return ""

    def sprachzeilen(self, da: Callable[[str], bool], punkt: Callable[..., dict]) -> list[dict]:
        """Einträge für Einstellungen › Programmiersprachen: {"name", "items": [punkt(Text, geht es?, Programm)], "action"?}."""
        return []

    def messumgebung(self) -> dict[str, str]:
        """Umgebungsvariablen für die Prüfskripte der Messaufgaben."""
        return {}

    # Prüfen: `befunde` für Zusammenhänge zwischen Dateien, `dateipruefung` für eine Datei allein, `pruefprogramm` und
    # `vergleiche` für fremde Programme. Bis auf `befunde` läuft alles auch, wenn `passt` (noch) nicht zutrifft.
    def dateipruefung(self, root: Path | None, rel: str, text: str) -> str | None:
        """Übersetzter Name der Prüfung, wenn `dateifehler` diese Datei prüfen kann. root None: nur nach der Datei selbst urteilen."""
        return None

    def dateifehler(self, rel: str, text: str) -> list[tuple[int, str]]:
        """Fehler als (Zeile, Text). Die App ruft das für den Stand vor und nach der Änderung auf und meldet, was neu ist."""
        return []

    def pruefprogramm(self, pruefung: Pruefung) -> tuple[str, list[tuple[str, int, str, str]]] | None:
        """(Programmname, Probleme als (Datei, Zeile, Regel, Text)); die App meldet nur geänderte Zeilen. None = lief nicht."""
        return None

    def pruefbefehl(self, root: Path) -> str | None:
        """Befehl, der das Projekt nur übersetzt. Die App startet ihn nach Änderungen, wenn es keine Tests gibt, mit den üblichen Rückfragen."""
        return None

    def betrifft(self, rel: str) -> bool:
        """Kann eine Änderung an dieser Datei `befunde` verändern?"""
        return False

    def befunde(self, root: Path, lies: Callable[[str], str | None]) -> list[tuple[str, int, str]]:
        """Probleme als (Datei, Zeile, englischer Text). Dateien nur über lies(rel) lesen (`Stand`): Die App ruft das für den Stand vor
        und nach der Änderung auf und meldet, was neu ist. Der Text darf keine anderen Zeilennummern nennen, sie verschieben sich."""
        return []

    def nur_eigene_pruefung(self, root: Path, rel: str) -> bool:
        """Versteht nur das Programm des Plugins diese Datei? Dann lässt die App ihren Selbsttest und ihre SQL-Prüfungen (SQLite, sqlglot)
        dafür weg. Nur für Dateien, die `befunde` oder `pruefprogramm` prüft."""
        return False

    def vor_aenderung(self, app: App, rel: str, vorher: str, nachher: str) -> tuple[str, str] | None:
        """Bevor das Modell eine vorhandene Datei von Hand ändert: (englischer Text fürs Modell, Kurztext) hält die Änderung auf, etwa
        weil ein eigenes Werkzeug sie besser macht. Nur mit einem Ausweg aufhalten, sonst dreht sich das Modell im Kreis."""
        return None

    def vor_pull_request(self, app: App, ablaeufe: list[str]) -> tuple[str, str] | None:
        """Bevor ein Pull-Request entsteht: (englischer Text fürs Modell, Kurztext), wenn eine Prüfung auf GitHub scheitern würde.
        ablaeufe: Texte der GitHub-Workflows, die bei Pull-Requests laufen. Je Commit wird einmal gefragt."""
        return None

    def nach_hochladen(self, app: App, pull_request: bool) -> tuple[str, str] | None:
        """Nach git push oder einem neuen Pull-Request: (Werkzeug ohne Angaben, englischer Satz davor), das die App jetzt startet."""
        return None


def ergebnis(text: str, kurz: str, ok: bool = True, detail: str = "", diff: str = "", event: dict | list[dict] | None = None):
    """text: englisch, für das Modell. kurz: übersetzt, für die Oberfläche. event: was der Chat zusätzlich zeigt, etwa Fotos von Seiten."""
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


def sql_dialekt(root: Path | None, rel: str, text: str) -> str | None:
    """Dialekt einer SQL-Datei, None = keine SQL-Datei oder nicht erkennbar. root None: ohne Blick auf das übrige Projekt."""
    from .. import lint, sqldialekt
    if not sqldialekt.is_sql_file(rel):
        return None
    return sqldialekt.detect(text, rel) if root is None else lint.sql_dialekt(root, rel, text)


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
        return self._k._linux_holen()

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

    def tunnel(self, port: int):
        """Kontext: Solange er offen ist, erreicht der Browser der App unter 127.0.0.1 und `.port` den Server auf diesem Port im Linux."""
        from ..tunnel import Tunnel
        return Tunnel(self.linux(), port)

    # Office
    def office_da(self, programm: str) -> bool:
        """Ist „Excel“ oder „Word“ auf diesem PC installiert?"""
        from .. import office
        return office.installiert(programm)

    def office_erlaubt(self, programm: str, addin: str, projekt: str) -> bool:
        """Fragt immer, ob dieses Add-in gebaut und in Office geladen werden darf: Es läuft dort mit allen Rechten des Nutzers."""
        ja = self._k.ask("addin", {"programm": programm, "addin": addin, "projekt": projekt}) == "ja"
        self._office = (programm, addin) if ja else None
        return ja

    def im_office(self, programm: str, addin: str, sekunden: int) -> dict:
        """Startet Office unsichtbar und lädt das Add-in, einmal je Zustimmung von `office_erlaubt` → siehe office.lauf."""
        from .. import office
        if getattr(self, "_office", None) != (programm, addin):
            raise PermissionError("no consent for Office")
        self._office = None
        return office.lauf({"programm": programm, "addin": addin}, sekunden, halt=self._k.should_stop)

    # Browser
    def seite(self, angabe: str) -> tuple[str, str]:
        """Datei im Projekt oder Adresse auf diesem PC → (Adresse, Bereich für `seite_erlaubt`). webansicht.ViewError, wenn nicht erlaubt."""
        from .. import webansicht
        return webansicht.target(angabe, self._k.project)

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
