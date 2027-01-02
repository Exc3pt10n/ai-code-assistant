"""Ordner, die das Modell nie zu sehen bekommt, weil Zugangsdaten oder eine ganze Datenbank darin liegen.

Welche das sind, sagen die Plugins (`Plugin.sperrordner` und `Plugin.sperrt`). Der Schutz gilt auch bei ausgeschaltetem Plugin.
Er greift an den Stellen, durch die alles muss:
- Dateiwerkzeuge: Project.resolve lehnt ab, und in Dateiliste, Suche und Linux zum Testen kommen die Ordner nicht vor.
- Befehle: `im_befehl` hält auf, was einen solchen Ordner nennt, mitlöscht, mitkopiert oder in einen Commit nimmt.
- Ausgaben: `verdecke` streicht Inhalte, die ein Skript trotzdem gelesen hat, für jedes Modell.
- Rückgängig: Sicherungspunkte enthalten die Ordner nicht und fassen sie nicht an.

Ein Programm, das das Modell schreibt und startet, läuft mit den Rechten des Nutzers. Es könnte dort lesen und schreiben;
das verhindert dieser Schutz nicht, er verdeckt nur, was davon wörtlich in der Ausgabe steht."""
from __future__ import annotations

import fnmatch
import glob
import os
import re
import subprocess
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


_KLAMMER = re.compile(r"\{([^{}\s]*,[^{}\s]*)\}")


def _ohne_klammern(wort: str) -> list[str]:
    """„zu{ga,}ng“ → „zugang“, „zung“, wie es die Shell macht."""
    offen, out = [wort], []
    while offen and len(out) + len(offen) < 200:
        w = offen.pop()
        if m := _KLAMMER.search(w):
            offen += [w[:m.start()] + t + w[m.end():] for t in m[1].split(",")]
        else:
            out.append(w)
    return out + offen


def _stuecke(text: str) -> set[str]:
    for w in re.findall(r"[^\s\"'`;|&<>()]*\{[^\s\"'`;|&<>()]*", text)[:20]:
        text += " " + " ".join(_ohne_klammern(w))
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


# Packen, kopieren oder ändern alles, was unter den Angaben liegt
_KOPIERT = {"cp", "copy-item", "cpi", "xcopy", "robocopy", "rsync", "scp", "pscp"}
_VERSCHIEBT = {"mv", "move", "move-item", "mi"}
_RECHTE = {"chmod", "chown", "chgrp"}
# Hinter find -exec und xargs: Was diese Programme zeigen, verdeckt `verdecke`
_ZEIGT = {"grep", "egrep", "fgrep", "rg", "cat", "head", "tail", "wc", "ls", "stat", "file", "echo", "printf", "basename", "dirname", "test", "["}


def _muster_trifft(wort: str, basis: Path, g: Path) -> bool:
    """Trifft ein Muster wie „*/nutzer.yaml“ oder „**/*“ etwas, das in dem gesperrten Ordner g liegt?"""
    if wort.startswith("~") or "$" in wort:
        return False
    muster = list(Path(os.path.normpath(basis / wort)).parts)
    teile = g.parts

    def rest(m: list[str], t: tuple[str, ...]) -> bool:
        if not t:
            if not m:
                return False                       # nur der Ordner selbst: „ls *“
            try:
                return next((x for x in glob.iglob("/".join(m), root_dir=g, recursive=True, include_hidden=True) if x), None) is not None
            except (OSError, ValueError, re.error):
                return True
        if not m:
            return False
        if m[0] == "**" and (rest(m[1:], t) or rest(m, t[1:])):
            return True
        gleich = t[0].casefold() == m[0].casefold()                 # auch „C:\\“ und Ordner mit [ ] im Namen
        return (gleich or fnmatch.fnmatchcase(_name(t[0]) or t[0], m[0].casefold())) and rest(m[1:], t[1:])
    return rest(muster, teile)


def _umfasst(wort: str, basis: Path, g: Path) -> bool:
    """Liegt der gesperrte Ordner g in dem, was die Angabe meint: „.“, „..“, „*“, der Projektordner?"""
    if wort.startswith("~") or "$" in wort and not re.match(r"\$\{?PWD\b", wort, re.I):
        return False
    ziel = Path(os.path.normpath(basis / re.sub(r"(?i)^\$\{?PWD\}?[\\/]?", "./", wort).replace("\\", "/")))
    return ziel == g or ziel in g.parents or any(fnmatch.fnmatch(str(x), str(ziel)) for x in (g, *g.parents))


def _find_trifft(toks: list[str], basis: Path, g: Path) -> bool:
    """Kommt „find …“ mit seinen Bedingungen an g oder etwas darin? Im Zweifel ja."""
    from . import guard
    orte = []
    for t in toks[1:]:
        if t.startswith(("-", "(", "!", "\\(")):
            break
        orte.append(t)
    orte = [o for o in orte or ["."] if _umfasst(o, basis, g)]
    if not orte:
        return False
    if "-empty" in toks or not guard.find_grenzt_ein(toks):
        tief = next((int(b) for a, b in zip(toks, toks[1:]) if a == "-maxdepth" and b.isdigit()), None)
        if tief is not None:                          # „-maxdepth 1 -type f“ kommt nicht in die Unterordner
            nur_dateien = ("-type", "f") in zip(toks, toks[1:])
            return any(tief >= len(g.relative_to(Path(os.path.normpath(basis / o))).parts) + nur_dateien
                       for o in orte if Path(os.path.normpath(basis / o)) in g.parents) or any(Path(os.path.normpath(basis / o)) == g for o in orte)
        return "-empty" not in toks
    if any(t in ("-regex", "-iregex") for t in toks):
        return True
    namen = [b.lower() for a, b in zip(toks, toks[1:]) if a in ("-name", "-iname")]
    pfade = [b.lower() for a, b in zip(toks, toks[1:]) if a in ("-path", "-ipath", "-wholename")]
    n = 0
    for d, dirs, files in os.walk(g):
        for f in [os.path.basename(d), *files]:
            n += 1
            voll = (f if f == os.path.basename(d) else "") and d or os.path.join(d, f)
            if any(fnmatch.fnmatchcase(f.lower(), m) for m in namen) or any(
                    fnmatch.fnmatchcase("./" + os.path.relpath(voll, basis).replace(os.sep, "/").lower(), m) for m in pfade):
                return True
        if n > 5000:
            return True
    return False


def _in_git(da: tuple[Path, ...], auch_neue: bool) -> str:
    """Nähme „git add -A“ etwas aus einem gesperrten Ordner mit? Nicht, wenn eine .gitignore ihn ausschließt.
    auch_neue: auch Dateien, die git noch nicht kennt („git commit -a“ lässt sie liegen)."""
    from . import gitsicher
    for g in da:
        try:
            r = gitsicher.run(["ls-files", "-m", "-d", *(["-o"] if auch_neue else []), "--exclude-standard", "--", ":(literal)" + g.name], g.parent, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return g.name
        if r.returncode == 0 and r.stdout.strip():
            return g.name
    return ""


def _git_nimmt_alles(toks: list[str], basis: Path, da: tuple[Path, ...]) -> str:
    """„neu“: auch Dateien, die git noch nicht kennt; „bekannt“: nur die anderen; „“: nichts davon."""
    rest = toks[1:]
    while rest and rest[0].startswith("-"):
        if rest[0] == "-C" and len(rest) > 1:
            basis = Path(os.path.normpath(basis / rest[1]))
        rest = rest[2:] if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else rest[1:]
    if not rest:
        return ""
    sub, args = rest[0], rest[1:]
    if sub in ("add", "stage"):
        if any(t in ("-n", "--dry-run") for t in args):
            return ""
        art = "bekannt" if any(re.fullmatch(r"-[a-zA-Z]*u[a-zA-Z]*|--update", t) for t in args) else "neu"
        frei = [t for t in args if not t.startswith("-")]
        if not frei:
            return art if any(re.fullmatch(r"-[a-zA-Z]*[Au][a-zA-Z]*|--all|--update", t) for t in args) else ""
        # bei git passt „*“ auch über „/“ hinweg
        return art if any(t.startswith(":") or _umfasst(t, basis, g) or re.search(r"[*?\[]", t) and fnmatch.fnmatch(str(g / "x"), str(basis / t))
                   or re.search(r"[*?\[]", t) and _muster_trifft("**/" + t, basis, g) for t in frei for g in da) else ""
    if sub == "commit":
        return "bekannt" if any(re.fullmatch(r"-[b-zB-Z]*a[a-zA-Z]*|--all", t) for t in args) else ""
    return "neu" if sub == "stash" and any(re.fullmatch(r"-[a-zA-Z]*u[a-zA-Z]*|--include-untracked", t) for t in args) else ""


def _nimmt_mit(command: str, root: Path, da: tuple[Path, ...], windows: bool) -> str:
    """Erfasst der Befehl einen gesperrten Ordner, ohne ihn zu nennen: über ein Muster oder weil er das ganze Projekt packt, kopiert,
    verschiebt, durchläuft oder in einen Commit nimmt? → Name des Ordners, sonst „“."""
    from . import guard
    ort, findet = root, None
    for teil, _ in guard._teile(guard.normal(command, windows), windows):
        vorn = guard._tokens(teil.strip(" \t({@"))
        if findet and vorn and guard._name(vorn[0]) == "xargs":
            ziel = guard._programm_ab(vorn)
            if ziel and guard._name(ziel[0]) not in _ZEIGT:
                return findet
            continue
        findet = None
        toks = guard._ohne_starter(guard._weiter(guard._programm_ab(vorn)))
        if not toks:
            continue
        name = guard._name(toks[0])
        if name in ("cd", "chdir", "pushd", "set-location", "sl"):
            ort = guard._cd([t.rstrip(")") for t in toks], root, ort)
            continue
        if name in guard._KONSOLE and (innen := guard._inner(name, toks)) and innen != "?":
            if n := _nimmt_mit(innen, ort, da, windows):
                return n
            continue
        toks = [toks[0], *(x for t in toks[1:] for x in _ohne_klammern(t.replace("\\", "/")))]
        basis, rest, klein = ort, toks[1:], [t.lower() for t in toks[1:]]
        frei = [t for t in rest if not t.startswith("-") and not guard._WIN_SWITCH.match(t)]
        if name in guard._SUCHT:                      # das Suchwort ist kein Pfad
            frei = frei[1:]
        if name not in ("echo", "write-host", "write-output", "find", "git"):
            for g in da:
                if any(re.search(r"[*?\[]", t) and _muster_trifft(t.lstrip("<>@"), basis, g) for t in frei):
                    return g.name
        ganz: list[str] = []
        if name == "git":
            if (art := _git_nimmt_alles(toks, basis, da)) and (n := _in_git(da, art == "neu")):
                return n
        elif name == "find":
            ab = next((i for i, t in enumerate(toks) if t in ("-exec", "-execdir", "-ok", "-okdir")), None)
            handelt = guard.find_loescht(toks) or ab is not None and guard._name((toks[ab + 1:] or ["?"])[0]) not in _ZEIGT
            if g := next((g for g in da if _find_trifft(toks, basis, g)), None):
                if handelt:
                    return g.name
                findet = g.name
        elif name == "forfiles":
            if "/s" in klein and guard._DELETE_CMDS & {guard._name(w) for t in rest for w in t.split()}:
                ganz = [next((b for a, b in zip(klein, rest[1:]) if a == "/p"), ".")]
        elif name in ("tar", "bsdtar"):
            if rest and (re.match(r"-?[a-zA-Z]*[cru]", rest[0]) and not rest[0].startswith("--") or any(t in ("-c", "--create") for t in rest)) \
                    and not re.match(r"-?[a-zA-Z]*[xt]", rest[0]):
                if c := next((b for a, b in zip(rest, rest[1:]) if a in ("-C", "--directory")), None):
                    basis = Path(os.path.normpath(basis / c))
                    frei.remove(c)                     # nur die Angabe zu -C, „tar -C . .“ packt trotzdem alles
                ganz = frei
        elif name in ("zip", "7z", "7za", "7zz", "rar", "compress-archive"):
            ganz = frei if name != "zip" or any(re.match(r"-[a-zA-Z]*r|--recurse", t) for t in rest) else []
            if name in ("7z", "7za", "7zz", "rar") and frei[:1] not in (["a"], ["u"]):
                ganz = []
        elif name in _RECHTE:
            ganz = frei[1:] if any(re.match(r"-[a-zA-Z]*R|--recursive", t) for t in rest) else []
        elif name in _KOPIERT | _VERSCHIEBT:
            tief = name in _VERSCHIEBT | {"robocopy"} or any(re.match(r"-[a-zA-Z]*[rRa]|--recursive|--archive|/[se]$", t) for t in rest)
            spiegelt = guard._ganze_ordner(name, toks) or name == "robocopy" and {"/move", "/mov"} & set(klein)
            ziel = next((b for a, b in zip(rest, rest[1:]) if a.lower() in ("-destination", "-t", "--target-directory")), None)
            quellen = [t for t in frei if t != ziel] if ziel is not None else frei[:1] if name == "robocopy" else frei[:-1]
            ganz = (frei if spiegelt else quellen) if tief else []
        if g := next((g for g in da if any(_umfasst(t, basis, g) for t in ganz)), None):
            return g.name
    return ""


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
    return _nimmt_mit(command, root, da, windows)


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
