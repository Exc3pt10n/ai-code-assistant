"""Ansatzpunkte in einer großen Datei – ohne Modell: gleich gebaute Blöcke und die längsten Funktionen, mit Zeilennummern.

Gesehen 23.12.2026: Ein lokales Modell las eine Datei mit 3.440 Zeilen in zwei Läufen 100 Schritte lang und fing nie an.
Die Datei passt nicht ins Gedächtnis; nach jedem Kürzen fehlte der Überblick. Den liefert hier die App."""
from __future__ import annotations

import bisect
import re

FENSTER = 6              # so viele aussagekräftige Zeilen müssen gleich gebaut sein
_TEXTE = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`[^`\n]*`")


def _form(zeile: str) -> str:
    """Zeile ohne Texte und Zahlen – `write: false,` bleibt, `name: 'Energie'` und `name: 'Strom'` werden gleich."""
    z = zeile.strip()
    if re.match(r"\*|/[*/]|#", z):
        return ""
    z = re.sub(r"\b\d[\d.]*\b", "0", _TEXTE.sub("''", z))
    return z if len(re.findall(r"\w", z)) > 2 else ""


def bloecke(zeilen: list[str]) -> list[tuple[int, int, int, int]]:
    """Gleich gebaute Blöcke: (von, bis, anderswo von, anderswo bis), längste zuerst, ohne Überschneidung."""
    form = [(i, f) for i, z in enumerate(zeilen, 1) if (f := _form(z))]
    orte: dict[tuple, int] = {}
    funde, k = [], 0
    while k + FENSTER <= len(form):
        fenster = tuple(f for _i, f in form[k:k + FENSTER])
        if len(set(fenster)) < 3:                    # Listen aus lauter gleichen Zeilen sind keine Wiederholung
            k += 1
            continue
        a = orte.setdefault(fenster, k)
        if a + FENSTER <= k:
            n = FENSTER
            while k + n < len(form) and a + n < k and form[a + n][1] == form[k + n][1]:
                n += 1
            funde.append((form[k][0], form[k + n - 1][0], form[a][0], form[a + n - 1][0]))
            k += n
        else:
            k += 1
    return sorted(funde, key=lambda f: f[0] - f[1])


def funktionen(gliederung, n: int) -> list[tuple[int, int, str]]:
    """(von, bis, Kopf) aus der Gliederung des Projekts; Klassen mit Inhalt zählen nicht als Funktion."""
    g = [(int(z), str(t)) for z, t in gliederung or []]
    out = []
    for i, (z, t) in enumerate(g):
        tief = len(t) - len(t.lstrip())
        if i + 1 < len(g) and len(g[i + 1][1]) - len(g[i + 1][1].lstrip()) > tief:
            continue
        out.append((z, (g[i + 1][0] - 1) if i + 1 < len(g) else n, t.strip()))
    return out


def ansatzpunkte(text: str, gliederung, hoechstens: int = 5) -> str:
    """Kurze Liste für das Modell; leer, wenn nichts Auffälliges da ist."""
    zeilen = text.splitlines()
    fkt = funktionen(gliederung, len(zeilen))
    kopf = [f[0] for f in fkt]

    def wo(zeile: int) -> str:
        i = bisect.bisect_right(kopf, zeile) - 1
        return f" in {re.split(r'[ ]*[(]', fkt[i][2])[0].split()[-1]}" if i >= 0 and fkt[i][1] >= zeile and fkt[i][2].split("(")[0].split() else ""
    out = []
    gruppen: dict[int, list] = {}                    # viele Kopien desselben Blocks nur einmal nennen
    for a, b, c, d in bloecke(zeilen):
        gruppen.setdefault(c, []).append((a, b, d))
    genannt = set()
    for c, kopien in sorted(gruppen.items(), key=lambda g: -sum(b - a + 1 for a, b, _d in g[1])):
        a, b, d = kopien[0]
        if (wo(c), wo(a)) in genannt or len(out) >= hoechstens:      # je Funktion reicht der größte Block
            continue
        genannt.add((wo(c), wo(a)))
        mehr = f" and {len(kopien) - 1} more places" if len(kopien) > 1 else ""
        out.append(f"- same structure: lines {c}-{d}{wo(c)} and lines {a}-{b}{wo(a)}{mehr}")
    for a, b, t in sorted(fkt, key=lambda f: f[0] - f[1])[:3]:
        if b - a >= 60:
            out.append(f"- long function: {t[:80]} (lines {a}-{b})")
    return "\n".join(out)
