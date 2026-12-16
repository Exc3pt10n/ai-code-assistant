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
