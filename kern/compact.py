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


def collapse_repeats(lines: list[str]) -> list[str]:
    out: list[str] = []
    prev, count = None, 0
    for ln in lines:
        if ln == prev:
            count += 1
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
