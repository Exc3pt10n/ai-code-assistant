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
Projektbefehle haben Vorrang vor globalen, beide vor den eingebauten mit gleichem Namen – aber erst, wenn der Nutzer
genau diesen Inhalt freigegeben hat (projekttexte.py). Vorher behält der globale oder eingebaute Befehl seinen Namen;
gibt es keinen, fragt die App beim ersten Aufruf nach der Freigabe.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from . import projekttexte, sprache
from .config import data_dir

PROJECT_DIR = ".aica/befehle"
NAME_RE = re.compile(r"^/([A-Za-zÄÖÜäöüß][\w-]{0,40})(?:\s+(.*))?$", re.S)
MAX_CHARS = 8000
# „/excel preise.xlsx als Python“: Code statt einer Liste der Regeln
_ALS_CODE = re.compile(r"(?<!\w)(code|programm|program|function|funktion|class|klasse|python|c#|csharp|abap|java|javascript|js|typescript|ts|php|"
                       r"go|rust|sql|sqlscript|kotlin|ruby|vb\.?net|c\+\+)(?!\w)", re.I)

# Die Namen sind in beiden Sprachen englisch. /review und /security führt in einem Projekt review.py aus (feste Schritte mit Nachprüfung); der Text hier gilt
# ohne Projekt und mit Anhängen.
BUILTIN: dict[str, dict] = {
    "compact": {
        "beschreibung": "Bisherige Unterhaltung zusammenfassen und so Gedächtnis freimachen",
        "argumente": "",
        "modus": "intern",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    "review": {
        "beschreibung": "Änderungen prüfen wie ein Reviewer – jeder Fund wird am Code nachgeprüft",
        "argumente": "[Datei, Ordner, Zweig oder Nummer eines Pull-Requests]",
        "modus": "antwort",
        "text": ("Mach ein Code-Review{ziel}. Sieh dir die Änderungen mit git_status und git_diff an (ohne Git: lies die "
                 "betroffenen Dateien). Suche nach echten Fehlern, nicht behandelten Randfällen, Sicherheitsproblemen "
                 "und Stellen, die schwer zu verstehen sind. Nenne jeden Fund mit Datei und Zeile, Schwere (hoch, "
                 "mittel, gering) und einem konkreten Vorschlag. Was gut ist, nur in einem Satz. Ändere keine Dateien."),
    },
    "security": {
        "beschreibung": "Nach Sicherheitslücken suchen – jeder Fund wird am Code nachgeprüft",
        "argumente": "[Datei, Ordner, Zweig, Pull-Request oder „all“]",
        "modus": "antwort",
        "text": ("Prüfe den Code auf Sicherheitslücken{ziel}. Sieh dir die Änderungen mit git_status und git_diff an (ohne "
                 "Git: lies die betroffenen Dateien). Achte auf eingeschleuste Befehle (SQL, Shell, HTML, Pfade), fehlende "
                 "Prüfung von Anmeldung und Rechten, Zugangsdaten im Code und unsichere Verschlüsselung. Nenne jeden "
                 "Fund mit Datei und Zeile, Schwere (hoch, mittel, gering) und einem konkreten Vorschlag. Ändere keine "
                 "Dateien."),
    },
    "audit": {
        "beschreibung": "Große Sicherheitsprüfung vor einem Release: ganzes Projekt, mit Bericht",
        "argumente": "<Version, z. B. v1.2.3>",
        "modus": "antwort",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    "rollout": {
        "beschreibung": "Eine Änderung aus diesem Projekt in andere Projekte übernehmen, je Projekt auf eigenem Zweig",
        "argumente": "[Commit] [Hinweis]",
        "modus": "antwort",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    "updates": {
        "beschreibung": "Offene Updates von Dependabot und Renovate prüfen und fertige zusammen mergen (ohne Modell)",
        "argumente": "",
        "modus": "antwort",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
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
    "explain": {
        "beschreibung": "Code verständlich erklären",
        "argumente": "<Datei, Funktion oder Frage>",
        "modus": "antwort",
        "text": ("Erkläre{ziel} verständlich: wozu es da ist, wie es abläuft, welche Eingaben und Ergebnisse es gibt, "
                 "wer es aufruft und worauf man beim Ändern achten muss. Lies dafür den Code. Ändere keine Dateien."),
    },
    "snapshot": {
        "beschreibung": "Heutiges Verhalten einer Python-Funktion als Test festhalten, zum Beispiel vor einem Umbau",
        "argumente": "<Funktion>",
        "modus": "aendern",
        "text": ("Halte das heutige Verhalten{ziel} in bleibenden Tests fest, im Testframework dieses Projekts, mit normalen Fällen und "
                 "Grenzwerten. Die erwarteten Werte sind die, die der Code heute liefert: Führe ihn dafür aus. Ändere den "
                 "Programmcode nicht. Fällt dir ein Ergebnis auf, das falsch wirkt, nenne es am Ende."),
    },
    "impact": {
        "beschreibung": "Zeigen, was an einer Stelle hängt, sonst Importe im Kreis und unbenutzter Code (ohne Modell)",
        "argumente": "[Datei, Funktion, Klasse oder Tabelle]",
        "modus": "antwort",
        "text": "Zeige, was im Projekt an der Stelle hängt{ziel}.",
    },
    "excel": {
        "beschreibung": "Geschäftsregeln aus Formeln und Makros einer Excel-Datei auslesen – jede mit Fundstelle",
        "argumente": "<Datei> [als Python, C#, ABAP …]",
        "modus": "antwort",
        "text": ("Lies die Geschäftsregeln aus der Excel-Datei{ziel} aus. Lies sie mit read_excel vollständig, alle Teile. Zellen "
                 "einer Preis- oder Staffeltabelle liest du mit cells. Schreibe dann eine nummerierte Liste der Regeln in "
                 "einfachen Worten für jemanden aus dem Fachbereich. Fasse Formeln zusammen, die gemeinsam eine Regel bilden. "
                 "Zu jeder Regel gehören: was berechnet oder entschieden wird, die Bedingungen und Grenzwerte mit ihren echten "
                 "Zahlen und die Zellen, in denen sie steht, in der Form Blatt!F5:F200. Regeln aus Makros gehören dazu, mit dem Namen in der "
                 "Form Modul1.Rabatt und dem Auslöser. Danach zwei kurze Abschnitte: "
                 "„Auffälligkeiten“ (Zellen, die aus der Reihe fallen, fest eingetippte Werte) und „Offene Fragen“ (was die Datei "
                 "nicht sagt, zum Beispiel warum eine Regel gilt). Erfinde keine Gründe und keine Regeln. Ändere keine Dateien."),
        "code": ("Setze die Geschäftsregeln aus der Excel-Datei{ziel} in Code um. Lies die Datei zuerst mit read_excel vollständig, "
                 "alle Teile. Schreibe je Regel eine kleine Funktion mit den Eingaben als Parametern und nenne im Kommentar die "
                 "Zellen, aus denen die Regel stammt. Sätze und Grenzwerte sind Parameter oder benannte Konstanten. Vergleiche "
                 "danach jede Funktion mit check_excel mit den Werten aus der Datei und bessere nach, bis sie übereinstimmen. "
                 "Regeln aus Makros überträgst du auch. Verglichen werden können davon nur Funktionen, die in Zellen verwendet werden. "
                 "Lässt sich die Sprache hier nicht ausführen, sag das und nenne den Code ungeprüft. Fasse am "
                 "Ende zusammen, welche Regeln verglichen wurden und welche nicht."),
    },
    "commit": {
        "beschreibung": "Offene Änderungen mit passender Nachricht committen",
        "argumente": "[Hinweis zur Nachricht]",
        "modus": "git",
        "text": ("Sieh dir die offenen Änderungen mit git_status und git_diff an und committe sie mit git_commit. "
                 "Schreibe eine kurze, konkrete Nachricht (erste Zeile höchstens etwa 70 Zeichen: was und warum).{hinweis} "
                 "Ändere keine Dateien."),
    },
    # Führt issues.py aus: Die App liest das Issue und gibt es als Anhang mit; ohne Nummer antwortet sie selbst mit der Liste.
    "issue": {
        "beschreibung": "Issue von GitHub lösen und einen Pull-Request öffnen, ohne Nummer: offene Issues zeigen",
        "argumente": "[Nummer oder Adresse] [Wunsch dazu]",
        "modus": "aendern",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    # Führt website.py aus: Die App nennt die verknüpften Seiten und gibt mit, was sich am Programm geändert hat.
    "website": {
        "beschreibung": "WordPress-Seiten und Dokumentation zu diesem Programm auf den aktuellen Stand bringen",
        "argumente": "[Wunsch dazu]",
        "modus": "website",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
    "watch": {
        "beschreibung": "Pull-Request beobachten und hier melden, was sich tut",
        "argumente": "[Nummer oder Adresse, „stop“ oder „list“]",
        "modus": "intern",
        "text": "(wird von AI Code Assistant selbst ausgeführt)",
    },
}

# Deutsche Namen bis 0.28: laufen weiter (Gewohnheit, gespeicherte geplante Aufträge), stehen aber nicht in der Liste.
FRUEHER = {"kompakt": "compact", "sicherheit": "security", "erklaere": "explain"}
# So heißen die eingebauten Prüfungen in Claude Code, viele Projektregeln nennen sie so. Ein Skill dieses Namens geht vor (agent.run_turn).
ANDERSWO = {"security-review": "security", "code-review": "review"}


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


def _dateien(d: Path) -> list[tuple[str, Path]]:
    try:
        return [(f.stem.lower(), f) for f in sorted(d.glob("*.md")) if re.fullmatch(r"[\w-]{1,40}", f.stem.lower())]
    except OSError:
        return []


def projektbefehle(root) -> list[dict]:
    """Befehle aus dem Projekt mit Zustand der Freigabe. ersetzt: welcher andere Befehl denselben Namen hat."""
    if not root:
        return []
    eigene, out = {n for n, _ in _dateien(data_dir() / "befehle")}, {}
    for name, f in _dateien(Path(root) / PROJECT_DIR):
        rel = f"{PROJECT_DIR}/{f.name}"
        roh = projekttexte.lesen(root, rel)
        c = _parse(roh)
        if name in out or not c["text"]:
            continue
        out[name] = {"name": name, "quelle": "projekt", "pfad": str(f), "rel": rel, "roh": roh,
                     "frei": projekttexte.ist_frei(root, rel, roh),
                     "ersetzt": sprache.t("eigene Befehl für alle Projekte") if name in eigene else
                     sprache.t("eingebaute Befehl") if name in BUILTIN or name in FRUEHER else "", **c}
    return list(out.values())


def fuer_liste(alle: list[dict]) -> list[dict]:
    """Reihenfolge der Liste nach „/“ (Wunsch vom 02.01.2027): zuerst die Befehle der Plugins, dann alle anderen, je alphabetisch.
    Umlaute stehen beim Grundbuchstaben."""
    return sorted(alle, key=lambda c: (not c.get("plugin"), unicodedata.normalize("NFD", c["name"].casefold())))


def all_commands(root=None) -> list[dict]:
    """Alle Befehle für die Vorschlagsliste: Projekt vor eigenen vor eingebauten, je Name einmal. Ein Befehl des
    Projekts verdrängt einen anderen erst nach der Freigabe."""
    seen = {c["name"]: c for c in projektbefehle(root) if c["frei"] or not c["ersetzt"]}
    for name, f in _dateien(data_dir() / "befehle"):
        if name in seen:
            continue
        try:
            c = _parse(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if c["text"]:
            seen[name] = {"name": name, "quelle": "eigene", "pfad": str(f), **c}
    for name, c in BUILTIN.items():
        seen.setdefault(name, {"name": name, "quelle": "eingebaut", **sprache.tief(c, "beschreibung", "argumente", "text", "code")})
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
        beispiel = sprache.t(EXAMPLE)
        f.write_text(beispiel, encoding="utf-8")
        projekttexte.freigeben(root, f"{PROJECT_DIR}/{f.name}", beispiel)     # vom Nutzer in der App angelegt
    return f


def anderswo(text: str, root=None) -> dict | None:
    m = NAME_RE.match((text or "").strip())
    name = ANDERSWO.get(m[1].lower()) if m else None
    return expand(f"/{name} {m[2] or ''}", root) if name else None


def expand(text: str, root=None) -> dict | None:
    """„/name argumente“ → {"name", "prompt", "modus", "quelle"}; None, wenn der Text kein bekannter Befehl ist."""
    m = NAME_RE.match((text or "").strip())
    if not m:
        return None
    name, args = m.group(1).lower(), (m.group(2) or "").strip()
    alle = {c["name"]: c for c in all_commands(root)}
    if name not in alle:
        name = FRUEHER.get(name, name)
    cmd = alle.get(name)
    if cmd is None or cmd.get("modus") == "intern":
        return None
    body = cmd["text"]
    if cmd["quelle"] == "eingebaut":
        if name == "explain":
            ziel = f" {args}" if args else sprache.t(" den wichtigsten Teil dieses Projekts")
        elif name == "excel":
            ziel = f" {args}" if args else ""
            if _ALS_CODE.search(re.sub(r"\S+\.xls\w*", " ", args)):
                body, cmd = cmd["code"], {**cmd, "modus": "aendern"}
        else:
            ziel = sprache.t(" für {0}", args) if args else sprache.t(" für die aktuellen Änderungen")
        prompt = body.format(ziel=ziel,
                             hinweis=sprache.t(" Hinweis zur Nachricht: {0}", args) if args else "")
    elif "$ARGUMENTE" in body or "$ARGUMENTS" in body:
        prompt = body.replace("$ARGUMENTE", args).replace("$ARGUMENTS", args)
    else:
        prompt = body + (f"\n\n{args}" if args else "")
    return {"name": name, "prompt": prompt.strip(), "modus": cmd["modus"], "quelle": cmd["quelle"], "args": args,
            **({"frei": cmd["frei"], "rel": cmd["rel"], "roh": cmd["roh"]} if cmd["quelle"] == "projekt" else {})}
