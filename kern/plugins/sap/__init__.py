"""SAP: SQLScript (HANA) samt AMDP-Methoden in ABAP-Klassen und UI5.

ABAP selbst prüft vorerst der Kern (abapunit.py, abapnamen.py, lint_abap)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from ... import sprache
from ...sqldialekt import HANA_EXT
from ..schnittstelle import Nachschlagewerk, Plugin, Pruefung, sql_dialekt
from . import sqlscript, ui5


def _amdp(dateien: list[str], lies) -> bool:
    """Enthält eine der ABAP-Dateien SQLScript? Höchstens 60 Dateien lesen, große Projekte sollen nicht warten."""
    return any(sqlscript.ist_amdp(lies(rel) or "") for rel in [f for f in dateien if f.lower().endswith(".abap")][:60])


class Sap(Plugin):
    id = "sap"
    name = "SAP"
    werke = (Nachschlagewerk(ui5.SLUG, "OpenUI5", 3, ui5.ENDUNGEN, ui5.XML, ui5.gebraucht, ui5.laden, ui5.nachsehen, ui5.pruefe),)

    def beschreibung(self) -> str:
        return sprache.t("Für SQLScript (SAP HANA) und UI5. ABAP prüft AICA vorerst unabhängig davon.")

    def kann(self) -> list[str]:
        return [sprache.t("SQLScript nach jeder Änderung prüfen, auch in AMDP-Methoden von ABAP-Klassen"),
                sprache.t("Erfundene UI5-Controls, Eigenschaften und Ereignisse erkennen (braucht OpenUI5 zum Nachschlagen)"),
                sprache.t("Den UI5-Linter mitlaufen lassen, wenn das Projekt ihn mitbringt"),
                sprache.t("Dem Modell die Regeln für SQLScript, AMDP und UI5 nennen")]

    def passt(self, root) -> bool:
        """Nur für die Anzeige in den Einstellungen; die Prüfungen richten sich nach der einzelnen Datei."""
        return self._hana(Path(root)) or ui5.gebraucht(root)

    @staticmethod
    def _hana(root: Path) -> bool:
        gelesen = 0
        for ordner, unter, dateien in os.walk(root):
            unter[:] = sorted(u for u in unter if not u.startswith(".") and u not in ("node_modules", "vendor", "venv"))
            for f in sorted(dateien):
                low = f.lower()
                if low.endswith(HANA_EXT):
                    return True
                if low.endswith((".sql", ".abap")) and gelesen < 200:
                    gelesen += 1
                    try:
                        text = Path(ordner, f).read_text(encoding="utf-8", errors="replace")[:200000]
                    except OSError:
                        continue
                    if sqlscript.ist_amdp(text) if low.endswith(".abap") else sql_dialekt(None, f, text) == "hana":
                        return True
        return False

    def sprachregeln(self, dateien, lies, sql_dialekt) -> str:
        out = sqlscript.HINWEIS if sql_dialekt == "hana" else ""
        if _amdp(dateien, lies):
            out += sqlscript.HINWEIS_AMDP + ("" if out else sqlscript.HINWEIS)
        return out + (ui5.HINWEIS if any(f.lower().endswith(ui5.XML) for f in dateien) else "")

    def dateipruefung(self, root, rel: str, text: str) -> str | None:
        meine = sqlscript.ist_amdp(text) if rel.lower().endswith(".abap") else sql_dialekt(root, rel, text) == "hana"
        return sprache.t("SQLScript-Prüfung") if meine else None

    def dateifehler(self, rel: str, text: str) -> list[tuple[int, str]]:
        return sqlscript.fehler(text)

    def pruefprogramm(self, pruefung: Pruefung):
        """UI5-Linter von SAP: veraltete Aufrufe und globale Zugriffe. Nur wenn das Projekt ihn selbst mitbringt: Er installiert
        @sapui5/types mit, und dessen Lizenz (SAP Developer License) soll die App niemandem ungefragt auf den PC holen."""
        dateien = [r for r in pruefung.dateien if r.lower().endswith(ui5.ENDUNGEN)]
        exe = pruefung.projektprogramm("ui5lint") if dateien else None
        aus = pruefung.starte([exe, "--format", "json", *dateien], 180) if exe else None
        try:
            daten = json.loads(aus[aus.index("["):aus.rindex("]") + 1]) if aus else None
        except ValueError:
            return None
        if daten is None:
            return None
        return "ui5lint", [(pruefung.rel(f.get("filePath") or ""), int(m.get("line") or 0), m.get("ruleId") or "", " ".join(str(m.get("message") or "").split()))
                           for f in daten for m in f.get("messages") or [] if m.get("severity") == 2]


PLUGIN = Sap()
