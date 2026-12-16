"""Regel-Checkliste: zerlegt einen Auftrag ohne Modell in nummerierte Regeln.

Kleine Modelle prüfen in ihrem Selbsttest nur, woran sie selbst denken – Randfälle aus dem Auftrag fallen
dabei oft durch. Die App zerlegt den Auftrag deshalb selbst in Regeln (Sätze, Aufzählungen, durch „;“
getrennte Teile), gibt dem Modell die nummerierte Liste und prüft danach, ob das Prüfskript jede Regel
mit einer Kennzeichnung wie `# R3` abdeckt.
"""
from __future__ import annotations

import re

MAX_RULES = 20
MIN_RULES = 3          # weniger Regeln: Auftrag ist zu kurz für eine Checkliste

# Abkürzungen, nach denen ein Punkt keinen Satz beendet
_ABBR = re.compile(r"(?:\b(?:z|d|u|o|s|bzw|ca|evtl|ggf|inkl|max|min|nr|vgl|usw|etc|bspw|ca|zb|dh|bzgl|ff|e\.g|i\.e)"
                   r"|\b[A-Za-zÄÖÜäöü])\.$", re.I)
_QUOTED = re.compile(r'"[^"\n]{0,300}"|„[^“"\n]{0,300}[“"]|\'[^\'\n]{0,300}\'|`[^`\n]{0,300}`|»[^«\n]{0,300}«')
_BULLET = re.compile(r"^\s*(?:[-*•–]|\d{1,2}[.)]|[a-z][)])\s+")
_ENUM = re.compile(r"\((?:\d{1,2}|[a-h])\)\s")
_RULE_REF = re.compile(r"\bR\s?(\d{1,2})(?:\s*[-–]\s*R?\s?(\d{1,2}))?\b")


def _protected(text: str) -> list[bool]:
    """Positionen in Anführungszeichen oder Klammern – dort wird nie getrennt."""
    prot = [False] * len(text)
    for m in _QUOTED.finditer(text):
        for i in range(m.start(), m.end()):
            prot[i] = True
    depth = 0
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = set(pairs.values())
    for i, ch in enumerate(text):
        if prot[i] and depth == 0:
            continue
        if ch in pairs:
            depth += 1
        elif ch in closing and depth:
            depth -= 1
            prot[i] = True
            continue
        if depth:
            prot[i] = True
    return prot


def _clean(part: str) -> str:
    part = _BULLET.sub("", part.strip())
    return re.sub(r"\s+", " ", part).strip(" ,")


def split_rules(text: str) -> list[str]:
    """Nummerierbare Regeln aus dem Auftrag; leere Liste, wenn der Auftrag dafür zu kurz ist."""
    text = (text or "").replace("\r\n", "\n").strip()
    if len(text) < 60:
        return []
    prot = _protected(text)
    parts, start = [], 0
    for i, ch in enumerate(text):
        if ch == "(" and i and not prot[i - 1] and text[i - 1].isspace() and i - start > 20 and _ENUM.match(text, i):
            # Aufzählung „… nicht: (1) … (2) …“: vor jeder Nummer trennen
            parts.append(text[start:i])
            start = i
            continue
        if prot[i]:
            continue
        cut = False
        if ch == "\n":
            cut = True
        elif ch == ";":
            # „a; b“ trennt – „mit ; oder #“ meint das Zeichen selbst
            cut = not (text[i - 1:i].isspace() and text[i + 1:i + 2].isspace())
        elif ch in ".!?":
            nxt = text[i + 1:i + 3]
            prev_word = re.search(r"(\w+)$", text[start:i])
            if (i + 1 == len(text) or (nxt[:1].isspace() and len(nxt) == 2 and (
                    nxt[1].isupper() or nxt[1].isdigit() or nxt[1] in "\"'„(`"
                    or (nxt[1].islower() and prev_word and len(prev_word.group(1)) >= 3)))) \
                    and not _ABBR.search(text[max(0, i - 6):i + 1]) and not text[max(0, i - 1):i].isdigit():
                cut = True
        if cut:
            parts.append(text[start:i + (0 if ch in "\n;" else 1)])
            start = i + 1
    parts.append(text[start:])
    rules: list[str] = []
    for p in parts:
        p = _clean(p)
        if not p:
            continue
        words = len(p.split())
        if p.endswith(":"):
            continue                       # Einleitung („… stimmen zwei Dinge nicht:“) ist keine eigene Regel
        if words < 3:
            # Bruchstück („Behebe beides.“): an die vorige Regel hängen statt eigene Nummer
            if rules:
                rules[-1] = (rules[-1] + " " + p).strip()
            continue
        rules.append(p)
    rules = rules[:MAX_RULES]
    return rules if len(rules) >= MIN_RULES else []


def format_rules(rules: list[str]) -> str:
    return "\n".join(f"R{i}: {r}" for i, r in enumerate(rules, 1))


def covered(script: str) -> set[int]:
    """Regelnummern, die im Prüfskript genannt werden (R3, R 3, R3-R5)."""
    out: set[int] = set()
    for a, b in _RULE_REF.findall(script or ""):
        lo = int(a)
        hi = int(b) if b else lo
        if hi < lo or hi - lo > MAX_RULES:
            hi = lo
        out.update(range(lo, hi + 1))
    return out


def missing(rules: list[str], scripts: list[str]) -> list[int]:
    have: set[int] = set()
    for s in scripts:
        have |= covered(s)
    return [i for i in range(1, len(rules) + 1) if i not in have]


# ---------------------------------------------------------------- Randfall-Hinweise (R2)
# Muster im Auftrag → feste Randfall-Frage. Kleine Modelle prüfen sonst nur den „normalen“ Fall; die Fehler
# aus den schweren Aufgaben lagen fast alle an diesen Stellen (doppelter Eintrag, leer nach dem Abmelden,
# genau auf der Grenze, Groß-/Kleinschreibung an der falschen Stelle).
_EDGE_PATTERNS: list[tuple[str, str]] = [
    (r"\b(liste|listen|positionen?|einträge|eintrag|elemente|mehrere|menge|array|bestellung\w*|artikel|empfänger)\b",
     "empty input, and the SAME item/key twice (e.g. the same article in two positions, the same receiver "
     "registered twice) – check the combined effect, not each part alone"),
    (r"\b(ab|bis|höchstens|mindestens|maximal|minimal|grenze|größer|kleiner|über|unter)\s+\d|[<>]=?\s*\d",
     "values exactly ON each boundary, one below and one above (e.g. 9, 10, 11 for 'ab 10')"),
    (r"\b(abmelden|abgemeldet|abmeldet|entfern\w*|lösch\w*|off|delete|remove|storniert\w*)\b",
     "after removing/unregistering the last one: nothing is left (results must say so, e.g. return false/0/empty)"),
    (r"groß-?\s*/?\s*klein|kleinbuchstaben|großbuchstaben|klein geschrieben|case",
     "case handling: check exactly WHICH parts change case and which keep it (e.g. keys lower-case, but "
     "section/group names unchanged)"),
    (r"\b(fehler|valueerror|exception|error|wirft|löst\b.*\baus|abgelehnt|ungültig\w*)",
     "invalid input raises exactly the specified error (type and message), and after the error nothing has "
     "changed (all-or-nothing)"),
    (r"alles oder nichts|keines? (artikels?|eintrags?)|teilweise",
     "if one part fails, NOTHING may change – check the complete state after the error"),
    (r"\b(abläuft|ablauf\w*|lebensdauer|läuft .* ab|ttl|timeout|millisekunden)\b",
     "exactly at the expiry time and 1 ms before; renewing/overwriting restarts the time"),
    (r"\b(während|innerhalb des aufrufs|while)\b",
     "changes made during a call (e.g. inside a callback) only take effect for the next call"),
    (r"\b(sortiert|reihenfolge|absteigend|aufsteigend)\b", "order including ties (equal values)"),
    (r"\b(gerundet|runden|nachkommastellen)\b", "rounding of values like x.005 / x.5"),
    (r"\b(anzahl|zählen|zählt|count)\b",
     "counting: count the real entities, not joined rows (one order with several positions counts once)"),
    (r"\b(doppelt|mehrfach|zweimal)\b", "duplicates: which occurrence wins, or are both counted/called?"),
    (r"\b(benutzung|nicht benutzt|zuletzt benutzt|am längsten)\b",
     "which operations count as 'use' and which do not – then fill up and check which entry is removed"),
]


def edge_hints(text: str, limit: int = 6) -> list[str]:
    """Randfall-Fragen zu typischen Mustern im Auftrag (ohne Modell)."""
    low = (text or "").lower()
    out = []
    for pat, hint in _EDGE_PATTERNS:
        if re.search(pat, low) and hint not in out:
            out.append(hint)
        if len(out) >= limit:
            break
    return out
