"""Ordner, die das Modell nie zu sehen bekommt, weil Zugangsdaten oder eine ganze Datenbank darin liegen.

Welche das sind, sagen die Plugins (`Plugin.sperrordner` und `Plugin.sperrt`). Der Schutz gilt auch bei ausgeschaltetem Plugin.
Er greift an den Stellen, durch die alles muss:
- Dateiwerkzeuge: Project.resolve lehnt ab, und in Dateiliste, Suche und Linux zum Testen kommen die Ordner nicht vor.
- Befehle: `im_befehl` hält auf, was einen solchen Ordner nennt oder mitlöscht.
- Ausgaben: `verdecke` streicht Inhalte, die ein Skript trotzdem gelesen hat, für jedes Modell.
- Rückgängig: Sicherungspunkte enthalten die Ordner nicht und fassen sie nicht an.

Ein Programm, das das Modell schreibt und startet, läuft mit den Rechten des Nutzers. Es könnte dort lesen und schreiben;
das verhindert dieser Schutz nicht, er verdeckt nur, was davon wörtlich in der Ausgabe steht."""
from __future__ import annotations

import fnmatch
import os
import re
import threading
import time
from pathlib import Path

from . import sprache

ZEILE = "[hidden: content of a folder that is closed to you]"
MAX_BYTES = 1_000_000
_TIEFE = 3                       # so tief sucht `finden` nach Projekten im geöffneten Ordner
_MAX_ORDNER = 2000
_ERKANNT: set[str] = set()       # einmal erkannt, bleibt gesperrt: Sonst öffnete das Löschen einer Modelldatei die Ordner
_GEFUNDEN: dict[str, tuple[float, tuple[Path, ...]]] = {}
_TEXTE: dict[str, tuple[tuple, list[str], set[str], set[str]]] = {}
_LOCK = threading.RLock()


def _plugins():
    from . import plugins                # erst hier: Die Plugins laden selbst Teile des Kerns
    return [p for p in plugins.alle() if p.sperrordner]


def _name(teil: str) -> str:
    """Ein Teil eines Pfads, wie Windows ihn liest: ohne „:strom“ und ohne Punkte und Leerzeichen am Ende."""
    return teil.split(":")[0].rstrip(" .").casefold()


def _gemeint(teil: str, namen) -> str:
    """Welcher der Namen ist gemeint? Auch „zug*“ und „DATENB~1“, aber nicht „*“ allein."""
    t = _name(teil)
    if t in namen:
        return t
    if m := re.fullmatch(r"(.{1,6})~\d+", t):
        return next((n for n in namen if len(n) > 8 and n.startswith(m[1])), "")
    if re.search(r"[*?\[]", t) and t.strip("*?"):
        return next((n for n in namen if fnmatch.fnmatchcase(n, t)), "")
    return ""


def _gesperrt(ordner: Path, name: str, plugin) -> bool:
    key = os.path.normcase(str(ordner / name))
    if key in _ERKANNT:
        return True
    try:
        ja = plugin.sperrt(ordner)
    except (OSError, ValueError):
        ja = True                        # nicht prüfbar: lieber zu
    if ja:
        _ERKANNT.update(os.path.normcase(str(ordner / n)) for n in plugin.sperrordner)
    return ja


def ordner_von(pfad) -> Path | None:
    """Der gesperrte Ordner, in dem dieser volle Pfad liegt (oder der er ist), sonst None."""
    teile = Path(os.path.normpath(pfad)).parts
    for p in _plugins():
        for i in range(1, len(teile)):
            if (name := _gemeint(teile[i], p.sperrordner)) and _gesperrt(Path(*teile[:i]), name, p):
                return Path(*teile[:i]) / name
    return None


def gesperrt(root, rel) -> bool:
    return ordner_von(os.path.join(root, rel)) is not None


def ohne(root, dateien) -> list[str]:
    """Die Dateien (relativ zu root), die in keinem gesperrten Ordner liegen."""
    dateien = list(dateien)
    namen = {n for p in _plugins() for n in p.sperrordner}
    oben = ordner_von(root) is not None          # der geöffnete Ordner ist selbst einer
    if not namen or not dateien:
        return dateien
    bekannt: dict[str, bool] = {}

    def zu(rel: str) -> bool:
        teile = rel.replace("\\", "/").split("/")
        for i, t in enumerate(teile):
            if _name(t) in namen:
                ordner = "/".join(teile[:i + 1])
                if ordner not in bekannt:
                    bekannt[ordner] = gesperrt(root, ordner)
                if bekannt[ordner]:
                    return True
        return False
    return [] if oben else [d for d in dateien if not zu(d)]


def finden(root) -> tuple[Path, ...]:
    """Vorhandene gesperrte Ordner im Projekt, bis zur dritten Ebene. Das Ergebnis gilt zwei Sekunden."""
    from .project import IGNORE_DIRS
    root, key = Path(root), os.path.normcase(str(root))
    if not (sperren := _plugins()):
        return ()
    with _LOCK:
        bis, alt = _GEFUNDEN.get(key, (0.0, ()))
        if time.monotonic() < bis:
            return alt
        out, offen, n = [], [(root, 0)], 0
        while offen and n < _MAX_ORDNER:
            ordner, tiefe = offen.pop(0)
            n += 1
            try:
                unter = [e.name for e in os.scandir(ordner) if e.is_dir(follow_symlinks=False)]
            except OSError:
                continue
            for u in unter:
                if any(_name(u) in p.sperrordner and _gesperrt(ordner, _name(u), p) for p in sperren):
                    out.append(ordner / u)
                elif tiefe < _TIEFE - 1 and u not in IGNORE_DIRS and not u.startswith("."):
                    offen.append((ordner / u, tiefe + 1))
        _GEFUNDEN[key] = (time.monotonic() + 2, tuple(out))
        return tuple(out)


def namen(root) -> list[str]:
    """Wie finden, relativ zu root mit „/“."""
    return [p.relative_to(root).as_posix() for p in finden(root)]


# ---------------------------------------------------------------- Befehle
_TRENNT = re.compile(r"[\s\"'`=;|&<>(){},@\[\]]+|(?<=\w\w):")
_WECHSEL = re.compile(r"(?i)(?:^|[\s;&|(\"'])(?:cd|chdir|pushd|sl|set-location|push-location|-C|--git-dir|--work-tree|--directory|--cwd|--prefix)"
                      r"(?:\s+/d)?[\s=]+(\"[^\"]*\"|'[^']*'|[^\s;&|)\"']+)")
_LEERT = re.compile(r"\bgit(?:\.exe)?\b[^;&|\n]*?\s(?:clean\b[^;&|\n]*?\s-[a-zA-Z]*[xX]|stash\b[^;&|\n]*?\s(?:-a\b|--all\b))")


# Ein einzelnes echo ohne Umleitung, Verkettung und Ersetzung gibt nur Text aus
_NUR_TEXT = re.compile(r"(?i)\s*(?:echo|write-host|write-output)\s[^|&;<>$`()\r\n]*")


def _stuecke(text: str) -> set[str]:
    out = {s for s in _TRENNT.split(text) if s}
    out |= {s.rsplit(":", 1)[1] for s in out if ":" in s}         # „:zugang/x“ bei git
    return out | {s for s in re.split(r"[\s\"'`;|&<>(){},]+", text) if s and ("[" in s or ":" in s)}      # „zugan[g]/x“, „C:/…“


def _woerter(command: str, windows: bool) -> set[str]:
    """Alles im Befehl, was ein Pfad sein kann. Suchwörter und Commit-Nachrichten zählen nicht."""
    from . import guard
    out: set[str] = set()
    for text in {command, guard.normal(command, windows)}:
        for teil, _ in guard._teile(text, windows):
            toks = guard._programm_ab(guard._tokens(teil.strip(" \t({@")))
            name = guard._name(toks[0]) if toks else ""
            if name in guard._SUCHT and (muster := next((t for t in toks[1:] if not t.startswith("-") and not guard._WIN_SWITCH.match(t)), "")):
                teil = teil.replace(muster, " ", 1)
            elif name == "git" and len(toks) > 1 and "commit" in toks[:4]:
                teil = re.sub(r"(\s(?:-[a-zA-Z]*m|--message)(?:\s*|=))(?:\"[^\"]*\"|'[^']*'|\S+)", r"\1", teil)
            varianten = {teil, re.sub(r"[\"'`^]", "", teil)}                 # z"u"gang, zug^ang
            if not windows:
                varianten.add(teil.replace("\\", ""))
            for v in varianten:
                out |= _stuecke(v)
    return out


def _basen(command: str, root: Path) -> list[Path]:
    """Ordner, in denen Teile des Befehls laufen: der Projektordner und jeder, in den er wechselt."""
    out = [root]
    for m in _WECHSEL.finditer(command):
        ziel = m[1].strip("\"'").replace("\\", "/")
        out += [p for b in out[-3:] if (p := Path(os.path.normpath(b / ziel))) not in out]
    return out[:12]


def im_befehl(command: str, root, windows: bool | None = None) -> str:
    """Nennt der Befehl einen gesperrten Ordner, oder löscht er einen mit? → dessen Name für die Meldung, sonst „“."""
    from . import guard
    from .project import netzpfad
    windows = os.name == "nt" if windows is None else windows
    root, sperren, da = Path(root), _plugins(), finden(root)
    if not sperren:
        return ""
    basen, alle, nur_text = _basen(command, root), _woerter(command, windows), bool(_NUR_TEXT.fullmatch(command))
    for s in alle:
        s = s.replace("\\", "/").removeprefix("file://")
        teile = [t for t in s.split("/") if t not in ("", ".")]
        for p in sperren:
            for i, t in enumerate(teile):
                if not (name := _gemeint(t, p.sperrordner)):
                    continue
                if netzpfad(s, root):
                    return name
                davor = "/".join(teile[:i])
                for b in basen:
                    ordner = Path(("/" if s.startswith("/") else "") + davor) if s.startswith("/") or re.match(r"[A-Za-z]:", davor) else b / davor
                    if len(teile) == 1 and _name(t) == name and (nur_text or not (ordner / t).exists()):
                        continue                         # ein Wort im Text, kein Ordner
                    if ordner.is_dir():
                        if _gesperrt(Path(os.path.realpath(ordner)), name, p):
                            return name
                    elif da and len(teile) > 1:          # „$X/zugang“, „*/zugang“: Der Ordner davor ist nicht zu bestimmen
                        return name
    if not da:
        return ""
    if _LEERT.search(command):
        return da[0].name
    for teil, _ in guard._teile(guard.normal(command, windows), windows):
        toks = guard._weiter(guard._programm_ab(guard._tokens(teil.strip(" \t({@"))))
        if not toks or guard._name(toks[0]) not in guard._DELETE_CMDS or not guard._RECURSIVE.search(teil):
            continue
        for t in toks[1:]:
            t = t.replace("\\", "/")
            if t.startswith("-") or guard._WIN_SWITCH.match(t):
                continue
            for b in basen:
                ziel = Path(os.path.normpath(b / t))
                for g in da:
                    if ziel == g or ziel in g.parents or any(fnmatch.fnmatch(str(x), str(ziel)) for x in (g, *g.parents)):
                        return g.name
    return ""


# ---------------------------------------------------------------- Ausgaben
_TEXT = re.compile(r'"((?:\\.|[^"\\\n])*)"(\s*:)?')


def textdateien(root) -> list[str]:
    """Textdateien in den gesperrten Ordnern, relativ zu root. Datenbanken sind keine."""
    out = []
    for ordner in finden(root):
        for d, _dirs, files in os.walk(ordner):
            for f in files[:200]:
                p = Path(d) / f
                try:
                    if p.stat().st_size <= MAX_BYTES and b"\0" not in p.open("rb").read(4096):
                        out.append(p.relative_to(root).as_posix())
                except OSError:
                    continue
            if len(out) >= 200:
                return out
    return out


def _inhalte(root) -> tuple[list[str], set[str], set[str]]:
    """(geheime Werte, lange Zeilen, alle Zeilen) aus den Textdateien, neu gelesen nur nach Änderungen."""
    from .geheimdateien import _aus_text
    root, dateien = Path(root), textdateien(root)
    stand = []
    for d in dateien:
        try:
            st = (root / d).stat()
            stand.append((d, st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    key = os.path.normcase(str(root))
    alt = _TEXTE.get(key)
    if alt and alt[0] == tuple(stand):
        return alt[1:]
    werte, zeilen = set(), set()
    nur_zeilen = {n for p in _plugins() for n in p.sperre_nur_zeilen}
    for d, *_ in stand:
        if d.endswith("/.gitignore"):
            continue
        try:
            text = (root / d).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        # nicht die Namen vor einem Doppelpunkt: Die können auch im Modell vorkommen
        texte = [t for t, name in _TEXT.findall(text) if not name]
        zeilen |= {z.strip() for z in text.splitlines() if z.strip()}
        if d.rsplit("/", 1)[-1] in nur_zeilen:
            continue
        werte |= {w for w in (*_aus_text(d.rsplit("/", 1)[-1], text)[0], *texte) if len(w) >= 8}
    if alt:                              # der alte Inhalt kann noch im Gespräch stehen
        werte |= set(alt[1])
        zeilen |= alt[3]
    neu = (sorted(werte, key=len, reverse=True), {z for z in zeilen if len(z) >= 12}, zeilen)
    _TEXTE[key] = (tuple(stand), *neu)
    return neu


def verdecke(root, text: str) -> str:
    """Text ohne Inhalte aus den gesperrten Ordnern, etwa in der Ausgabe von „grep -r“ oder eines Skripts."""
    if not text or not finden(root):
        return text
    werte, lange, alle = _inhalte(root)
    if not alle:
        return text
    pfad = re.compile(r"(?:^|[\s\"'(/\\])(?:" + "|".join(re.escape(o.name) for o in finden(root)) + r")[/\\][^\s:]+[:\-](?:\d+[:\-])*(.*)$", re.I)
    out = []
    for z in text.split("\n"):
        kahl = z.strip()
        if kahl in lange or len(kahl) >= 12 and any(l in kahl for l in lange) or (m := pfad.search(z.rstrip("\r"))) and m[1].strip() in alle:
            out.append(ZEILE)
            continue
        for w in werte:
            if w in z:
                z = z.replace(w, "********")
        out.append(z)
    return "\n".join(out)


def meldung() -> str:
    return sprache.t("Dieser Ordner ist für das Modell gesperrt, weil Zugangsdaten oder eine Datenbank darin liegen. (This folder is closed to you: "
                     "it holds credentials or a database. Do not try to reach it another way. Tell the user what is needed there.)")
