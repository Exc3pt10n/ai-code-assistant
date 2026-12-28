"""Werkzeug-Ausgaben verdichten, bevor sie ins Modell gehen.

Ein Build- oder Testlog mit 2000 Zeilen enthält meist 5–20 wichtige Zeilen.
Alles andere kostet Lesezeit und verdrängt Projektwissen aus dem Kontext.
"""
from __future__ import annotations

import re

from . import sprache

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
IMPORTANT = re.compile(
    r"(error|fehler|fail|failed|failure|exception|traceback|assert|panic|fatal|warning|"
    r"undefined|not found|cannot|can't|unable|denied|expected|actual|E\s{3}|^\s*>\s)",
    re.IGNORECASE)


def strip_ansi(s: str) -> str:
    return ANSI.sub("", s).replace("\r\n", "\n")


# ESLint (stylish): „  3012:8  error  Delete `␍`  prettier/prettier“ bzw. die Regel linebreak-style
_NUR_ZEILENENDE = re.compile(r"^\s*\d+:\d+\s+(?:error|warning)\s+(?:(?:Delete|Insert) `?␍+`?\s+prettier/prettier|"
                             r"Expected linebreaks to be .*\blinebreak-style)\s*$")
ZEILENENDEN_NOTIZ = "messages that only concern line endings"


def ohne_zeilenenden(text: str) -> tuple[str, int]:
    """Meldungen weglassen, die nur das Zeilenende bemängeln → (Text, Anzahl). Gesehen 25.12.2026: 3020-mal „Delete ␍“
    verdrängte die drei echten Funde aus der gekürzten Ausgabe, und das Modell stellte die ganze Datei um."""
    lines = strip_ansi(text).split("\n")
    rest = [ln for ln in lines if not _NUR_ZEILENENDE.match(ln)]
    return ("\n".join(rest), len(lines) - len(rest)) if len(rest) < len(lines) else (text, 0)


def collapse_repeats(lines: list[str]) -> list[str]:
    out: list[str] = []
    prev, count = None, 0
    for ln in lines:
        if ln == prev:
            count += bool(ln.strip())          # weitere Leerzeilen fallen ohne Hinweis weg
            continue
        if count:
            out.append(sprache.t("    (vorherige Zeile {0}× wiederholt)", count))
        out.append(ln)
        prev, count = ln, 0
    if count:
        out.append(sprache.t("    (vorherige Zeile {0}× wiederholt)", count))
    return out


def compact_output(text: str, max_chars: int = 6000, head: int = 20, tail: int = 60) -> str:
    text = strip_ansi(text)
    lines = collapse_repeats([ln[:400] for ln in text.split("\n")])
    joined = "\n".join(lines)
    if len(joined) <= max_chars:
        return joined
    n = len(lines)
    keep = set(range(min(head, n))) | set(range(max(0, n - tail), n))
    for i, ln in enumerate(lines):
        if IMPORTANT.search(ln):
            keep.update(range(max(0, i - 2), min(n, i + 3)))
    out, last = [], -1
    for i in sorted(keep):
        if i > last + 1:
            out.append(sprache.t("    [… {0} Zeilen ausgelassen …]", i - last - 1))
        out.append(lines[i])
        last = i
    if last < n - 1:
        out.append(sprache.t("    [… {0} Zeilen ausgelassen …]", n - 1 - last))
    res = "\n".join(out)
    if len(res) > max_chars:
        half = max_chars // 2
        res = res[:half] + "\n" + sprache.t("    [… gekürzt …]") + "\n" + res[-half:]
    return res
