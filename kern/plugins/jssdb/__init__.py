"""JSSDB: Datenmodelle, Berichte und Planungen aus YAML- und SQL-Dateien.

Das Format erklärt die Anleitung, die JSSDB in jedes Projekt schreibt (Skill jssdb-modell), sie passt immer zur installierten Fassung.
Dieses Plugin wiederholt sie nicht. Es prüft, führt aus und hält Zugangsdaten und Datenbank vom Modell fern."""
from __future__ import annotations

from ... import programmpfad, sprache
from ..schnittstelle import Auswahl, Lage, Plugin, Werkzeug
from . import modellordner, regeln, seite, werkzeuge

ANWEISUNG = ("\nThis folder contains a JSSDB project{wo}: a data model of YAML and SQL files. The format is documented only in the skill jssdb-modell: "
             "load it before you write model files and use no key that is not in it or in the files it names. Planning, roles and servers have a skill of "
             "their own, jssdb-planung, if it is there. If that skill is not available, copy the form of existing files. "
             "What a key or a sum means in the user's business, only the user knows: ask, do not guess. The folders zugang (users, passwords) and "
             "datenbank are closed to you, never delete or move them. Undo in AICA takes back model files, not stored data.")
MIT = (" After every change AICA runs the model check of JSSDB by itself. Use jssdb_propose for a new data file, then jssdb_preview, and jssdb_run only "
       "when the user wants the data loaded.")
FRAGT = (" Load data (jssdb_run or `jssdb app ausfuehren`) only when the user wants it. Before a load AICA itself asks the user, unless they have switched that question "
         "off in the settings. Either way the skill has the consent it wants: show the preview in one sentence, then start the load, and do not ask with ask_user beforehand.")
OHNE = " The program jssdb was not found in the search path, so nothing can be checked or run. Tell the user."

BLAETTER = (" For an Excel file call read_excel first: the proposal takes only one sheet and does not say that there are more, and read_excel tells you "
            "when days are in more than one sheet.")
NEU = ("The database JSSDB is installed on this PC (data models, reports and planning from CSV, Excel and Parquet files), and this folder holds only data "
       "files, no program and no project yet. If the task is to bring in, store or model these files, or to build reports or planning on them, do not "
       "start a solution of your own (SQLite, scripts): first ask with ask_user whether to start a JSSDB project here or to do it another way. If the "
       "user wants JSSDB, run `jssdb app vorschlag . FILE`. It creates the data model and a guide for you and prints questions only the user can "
       "answer: ask them before any data is loaded. Never write the YAML files from memory. If the user has already chosen another way in this "
       "conversation, follow that and do not ask again. A plain question about the contents of a file needs no project.")


class Jssdb(Plugin):
    id = "jssdb"
    name = "JSSDB"
    sperrordner = modellordner.GESPERRT
    sperre_nur_zeilen = modellordner.OFFENE_WERTE
    auswahl = (Auswahl("ohne_frage", lambda: sprache.t("Ohne Rückfrage bei „Alles ohne Nachfrage“"),
                       ((regeln.VERLANGT, lambda: sprache.t("Nur ein Start, den du verlangst")), (regeln.START, lambda: sprache.t("Jeder Start")),
                        (regeln.LADEN, lambda: sprache.t("Start und Daten laden")), (regeln.SERVER, lambda: sprache.t("Auch Testdaten und Server"))),
                       lambda: sprache.t("Das Laden ändert gespeicherte Tabellen und lässt sich nicht zurücknehmen. „Auch Testdaten und Server“ erlaubt dem Modell, "
                                         "Testdaten zu holen und zu löschen sowie auf dem Server Daten und Modell zu ändern. Stehen Texte von anderen im Chat, etwa aus GitHub, "
                                         "fragt AICA vor einem Server trotzdem. Zugänge richtet immer nur du ein.")),)
    werkzeuge = (Werkzeug(werkzeuge.VORSCHLAG, werkzeuge.vorschlagen,
                          lambda a: sprache.t("Schlage ein Modell vor: {0}", a.get("file") or a.get("table") or ""), aendert=True, fremd=True),
                 Werkzeug(werkzeuge.VORSCHAU, werkzeuge.vorschau, lambda a: sprache.t("Zeige, was ein Lauf ändern würde"), testlauf=True),
                 Werkzeug(werkzeuge.LAUF, werkzeuge.ausfuehren, lambda a: sprache.t("Lade Daten in JSSDB"), aendert=True),
                 Werkzeug(werkzeuge.BERICHT, werkzeuge.bericht, lambda a: sprache.t("Zeige Bericht {0}", a.get("report") or ""), testlauf=True, fremd=True))

    def beschreibung(self) -> str:
        return sprache.t("Für Datenmodelle, Berichte und Planungen mit der Datenbank JSSDB.")

    def kann(self) -> list[str]:
        return [sprache.t("Zugangsdaten und Datenbank (Ordner zugang und datenbank) vom Modell fernhalten, auch wenn dieses Plugin ausgeschaltet ist"),
                sprache.t("Nach jeder Änderung das ganze Modell mit JSSDB prüfen und neue Fehler mit Datei und Zeile melden"),
                sprache.t("Aus einer CSV-, Excel- oder Parquet-Datei ein Modell vorschlagen und offene Fragen an dich weitergeben"),
                sprache.t("Vorschau zeigen, Daten laden und Berichte ansehen; vor dem Laden fragt AICA jedes Mal, wenn du es unten nicht anders einstellst"),
                sprache.t("Das Dashboard rechts unter „Umgebung“ öffnen und JSSDB dort wieder beenden")]

    def passt(self, root) -> bool:
        return bool(modellordner.projekte(root))

    def sperrt(self, ordner) -> bool:
        return modellordner.ist_geschuetzt(ordner)

    def anwendungen(self, root):
        return seite.anwendungen(root)

    def befehlsregel(self, teil: str, settings):
        return regeln.regel(teil, settings, self.wert(settings, "ohne_frage"))

    def angebot(self, root, settings) -> list[dict]:
        return werkzeuge.angebot() if modellordner.projekte(root) and programmpfad.finde("jssdb", root) else []

    def anweisung(self, lage: Lage) -> str:
        orte = [p.relative_to(lage.root).as_posix() for p in modellordner.projekte(lage.root)]
        wo = "" if orte in ([], ["."]) else " in " + ", ".join(orte[:5])
        return ANWEISUNG.format(wo=wo) + FRAGT + (MIT if lage.werkzeuge else "" if programmpfad.finde("jssdb", lage.root) else OHNE)

    def auftragsregeln(self, dateien: list[str], text: str) -> str:
        """Der Wunsch nach einem neuen Projekt: Die Werkzeuge gibt es erst, wenn eines da ist."""
        if "jssdb" not in text.lower() or any(modellordner.ist_modelldatei(d) for d in dateien):
            return ""
        return ("JSSDB: there is no project here yet. `jssdb app vorschlag FOLDER FILE` (CSV, Excel, Parquet) creates one with a data model and a guide for "
                "you. It prints questions only the user can answer: ask them before any data is loaded. Never write the YAML files from memory."
                + BLAETTER + FRAGT)

    def neues_projekt(self, root, dateien: list[str], text: str) -> str:
        """Nur Dateien mit Daten und JSSDB installiert: Gesehen 1.1.2027, das Modell baute stattdessen eine eigene Lösung mit SQLite."""
        if "jssdb" in text.lower() or not modellordner.nur_daten(dateien) or not programmpfad.finde("jssdb", root):
            return ""
        return NEU + BLAETTER

    def betrifft(self, rel: str) -> bool:
        return modellordner.ist_modelldatei(rel)

    def nur_eigene_pruefung(self, root, rel: str) -> bool:
        """Umrechnungen laufen nur in JSSDB, ein Test mit SQLite sagt nichts über sie."""
        return rel.lower().endswith(".sql") and modellordner.ist_modelldatei(rel) and any(
            (root / rel).parent.parent == p for p in modellordner.projekte(root))

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return modellordner.befunde(root, lies)


PLUGIN = Jssdb()
