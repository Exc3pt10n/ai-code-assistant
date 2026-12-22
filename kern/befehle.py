"""Befehle mit „/“ (Sprint 15, C2): feste Abläufe wie /review oder /commit und eigene Abläufe als Textdatei.

Eigene Befehle sind Markdown-Dateien:
  im Projekt:  .aica/befehle/<name>.md   (gehört zum Projekt, kann mit ins Git)
  für alle:    <Datenordner>/befehle/<name>.md
Aufbau einer Datei (Kopfzeilen sind freiwillig):

    beschreibung: Changelog-Eintrag für die letzten Änderungen
    modus: antwort            # antwort = nur im Chat antworten, nichts ändern; sonst darf geändert werden
    ---
    Schreibe einen Eintrag für CHANGELOG.md zu: $ARGUMENTE

`$ARGUMENTE` wird durch den Text nach dem Befehl ersetzt; fehlt der Platzhalter, wird der Text angehängt.
Projektbefehle haben Vorrang vor globalen, beide vor den eingebauten mit gleichem Namen.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import data_dir

PROJECT_DIR = ".aica/befehle"
NAME_RE = re.compile(r"^/([A-Za-zÄÖÜäöüß][\w-]{0,40})(?:\s+(.*))?$", re.S)
MAX_CHARS = 8000

# /review und /sicherheit führt in einem Projekt review.py aus (feste Schritte mit Nachprüfung); der Text hier gilt
# ohne Projekt und mit Anhängen.
BUILTIN: dict[str, dict] = {
    "kompakt": {
        "beschreibung": "Bisherige Unterhaltung zusammenfassen und so Gedächtnis freimachen",
        "argumente": "",
        "modus": "intern",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    "review": {
        "beschreibung": "Änderungen prüfen wie ein Reviewer – jeder Fund wird am Code nachgeprüft",
        "argumente": "[Datei, Ordner oder Zweig]",
        "modus": "antwort",
        "text": ("Mach ein Code-Review{ziel}. Sieh dir die Änderungen mit git_status und git_diff an (ohne Git: lies die "
                 "betroffenen Dateien). Suche nach echten Fehlern, nicht behandelten Randfällen, Sicherheitsproblemen "
                 "und Stellen, die schwer zu verstehen sind. Nenne jeden Fund mit Datei und Zeile, Schwere (hoch, "
                 "mittel, gering) und einem konkreten Vorschlag. Was gut ist, nur in einem Satz. Ändere keine Dateien."),
    },
    "sicherheit": {
        "beschreibung": "Nach Sicherheitslücken suchen – jeder Fund wird am Code nachgeprüft",
        "argumente": "[Datei, Ordner, Zweig oder „alles“]",
        "modus": "antwort",
        "text": ("Prüfe den Code auf Sicherheitslücken{ziel}. Sieh dir die Änderungen mit git_status und git_diff an (ohne "
                 "Git: lies die betroffenen Dateien). Achte auf eingeschleuste Befehle (SQL, Shell, HTML, Pfade), fehlende "
                 "Prüfung von Anmeldung und Rechten, Zugangsdaten im Code und unsichere Verschlüsselung. Nenne jeden "
                 "Fund mit Datei und Zeile, Schwere (hoch, mittel, gering) und einem konkreten Vorschlag. Ändere keine "
                 "Dateien."),
    },
    "test": {
        "beschreibung": "Bleibende Tests schreiben und ausführen",
        "argumente": "[Datei oder Funktion]",
        "modus": "aendern",
        "text": ("Schreibe bleibende Tests{ziel} im Testframework, das dieses Projekt schon nutzt (sonst im üblichen "
                 "Framework der Sprache), mit normalen Fällen, Randfällen und Fehlerfällen. Leite die erwarteten Werte "
                 "aus der Beschreibung bzw. dem Zweck des Codes her, nicht aus dem Code selbst. Führe die Tests aus. "
                 "Schlägt ein Test fehl, weil der Code einen Fehler hat, ändere den Code nicht, sondern nenne den Fehler."),
    },
    "erklaere": {
        "beschreibung": "Code verständlich erklären",
        "argumente": "<Datei, Funktion oder Frage>",
        "modus": "antwort",
        "text": ("Erkläre{ziel} verständlich: wozu es da ist, wie es abläuft, welche Eingaben und Ergebnisse es gibt, "
                 "wer es aufruft und worauf man beim Ändern achten muss. Lies dafür den Code. Ändere keine Dateien."),
    },
    "commit": {
        "beschreibung": "Offene Änderungen mit passender Nachricht committen",
        "argumente": "[Hinweis zur Nachricht]",
        "modus": "git",
        "text": ("Sieh dir die offenen Änderungen mit git_status und git_diff an und committe sie mit git_commit. "
                 "Schreibe eine kurze, konkrete Nachricht (erste Zeile höchstens etwa 70 Zeichen: was und warum).{hinweis} "
                 "Ändere keine Dateien."),
    },
}


def _parse(text: str) -> dict:
    """Kopfzeilen (schluessel: wert) bis „---“, danach der Auftragstext."""
    head, body = {}, text
    m = re.match(r"\s*((?:[a-zäöü]+\s*:.*\n)+)\s*---\s*\n", text, re.I)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            head[k.strip().lower()] = v.split("#", 1)[0].strip()
        body = text[m.end():]
    return {"beschreibung": head.get("beschreibung") or head.get("description") or "",
            "modus": "antwort" if head.get("modus", head.get("mode", "")).lower() in ("antwort", "answer", "nur antwort")
            else "aendern",
            "argumente": head.get("argumente", ""),
            "text": body.strip()[:MAX_CHARS]}


def _dirs(root) -> list[tuple[str, Path]]:
    out = []
    if root:
        out.append(("projekt", Path(root) / PROJECT_DIR))
    out.append(("eigene", data_dir() / "befehle"))
    return out


def all_commands(root=None) -> list[dict]:
    """Alle Befehle für die Vorschlagsliste: Projekt vor eigenen vor eingebauten, je Name einmal."""
    seen: dict[str, dict] = {}
    for quelle, d in _dirs(root):
        try:
            files = sorted(d.glob("*.md"))
        except OSError:
            continue
        for f in files:
            name = f.stem.lower()
            if name in seen or not re.fullmatch(r"[\w-]{1,40}", name):
                continue
            try:
                c = _parse(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if c["text"]:
                seen[name] = {"name": name, "quelle": quelle, "pfad": str(f), **c}
    for name, c in BUILTIN.items():
        seen.setdefault(name, {"name": name, "quelle": "eingebaut", **c})
    return sorted(seen.values(), key=lambda c: (c["quelle"] == "eingebaut", c["name"]))


EXAMPLE = """beschreibung: Changelog-Eintrag zu den letzten Änderungen
modus: aendern
---
Sieh dir mit git_diff die offenen Änderungen an und ergänze CHANGELOG.md um einen kurzen Eintrag
unter der neuesten Überschrift. Schreibe für Anwender, nicht für Entwickler. $ARGUMENTE
"""


def create_example(root) -> Path:
    """Beispielbefehl /changelog im Projekt anlegen (vorhandene Datei bleibt unverändert)."""
    d = Path(root) / PROJECT_DIR
    d.mkdir(parents=True, exist_ok=True)
    f = d / "changelog.md"
    if not f.exists():
        f.write_text(EXAMPLE, encoding="utf-8")
    return f


def expand(text: str, root=None) -> dict | None:
    """„/name argumente“ → {"name", "prompt", "modus", "quelle"}; None, wenn der Text kein bekannter Befehl ist."""
    m = NAME_RE.match((text or "").strip())
    if not m:
        return None
    name, args = m.group(1).lower(), (m.group(2) or "").strip()
    cmd = next((c for c in all_commands(root) if c["name"] == name), None)
    if cmd is None or cmd.get("modus") == "intern":
        return None
    body = cmd["text"]
    if cmd["quelle"] == "eingebaut":
        if name == "erklaere":
            ziel = f" {args}" if args else " den wichtigsten Teil dieses Projekts"
        else:
            ziel = f" für {args}" if args else " für die aktuellen Änderungen"
        prompt = body.format(ziel=ziel,
                             hinweis=f" Hinweis zur Nachricht: {args}" if args else "")
    elif "$ARGUMENTE" in body or "$ARGUMENTS" in body:
        prompt = body.replace("$ARGUMENTE", args).replace("$ARGUMENTS", args)
    else:
        prompt = body + (f"\n\n{args}" if args else "")
    return {"name": name, "prompt": prompt.strip(), "modus": cmd["modus"], "quelle": cmd["quelle"], "args": args}
