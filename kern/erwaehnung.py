"""Dateien mit „@“ (Sprint 15, C3): `@pfad` im Auftrag gibt die Datei gezielt mit.

Nur Namen, die es im Projekt wirklich gibt, zählen – `@Test`, `@Override` oder E-Mail-Adressen bleiben normaler
Text. Ein bloßer Dateiname reicht, wenn er im Projekt eindeutig ist (`@rechnung.py` → `src/rechnung.py`).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import fremdtext, sprache

MENTION_RE = re.compile(r"(?<![\w.@/\\])@([\w.\-/\\]+[\w])")
MAX_FILES = 8
MAX_FILE_CHARS = 24000


def find(text: str, files) -> list[str]:
    """Erwähnte Projektdateien in der Reihenfolge des Auftrags (ohne Doppelte)."""
    files = list(files)
    by_rel = {f.lower(): f for f in files}
    by_name: dict[str, list[str]] = {}
    for f in files:
        by_name.setdefault(f.rsplit("/", 1)[-1].lower(), []).append(f)
    out: list[str] = []
    for m in MENTION_RE.finditer(text or ""):
        key = m.group(1).replace("\\", "/").removeprefix("./").lower()
        hit = by_rel.get(key)
        if hit is None and "/" not in key and len(by_name.get(key, [])) == 1:
            hit = by_name[key][0]
        if hit is None:      # Pfadende eindeutig? (@models/user.py → app/models/user.py)
            ends = [f for f in files if f.lower().endswith("/" + key)]
            hit = ends[0] if len(ends) == 1 else None
        if hit and hit not in out:
            out.append(hit)
        if len(out) >= MAX_FILES:
            break
    return out


def block(root, rels: list[str], budget: int) -> tuple[str, list[dict]]:
    """Text für das Modell und Infos für die Oberfläche. budget = Zeichen für alle Dateien zusammen."""
    parts, info = [], []
    left = max(2000, budget)
    for rel in rels:
        try:
            data = (Path(root) / rel).read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4096]:
            info.append({"path": rel, "skipped": sprache.t("binär")})
            continue
        text = data.decode("utf-8", errors="replace")
        limit = min(MAX_FILE_CHARS, left)
        if limit < 500:
            info.append({"path": rel, "skipped": sprache.t("kein Platz mehr")})
            continue
        cut = len(text) > limit
        if cut:
            text = text[:limit].rsplit("\n", 1)[0]
        lines = len(text.splitlines())
        lang = rel.rsplit(".", 1)[-1] if "." in rel else ""
        z = fremdtext.zaun(text)
        parts.append(f"\n\n[File {rel}, attached by the user with @ – you do not need to read it again"
                     + (f"; only lines 1-{lines} shown, read_file with start_line for the rest" if cut else "")
                     + f"; {fremdtext.DATEN}:\n{z}{lang}\n{text.rstrip()}\n{z}]")
        left -= len(text)
        info.append({"path": rel, "lines": lines, "cut": cut})
    return "".join(parts), info
