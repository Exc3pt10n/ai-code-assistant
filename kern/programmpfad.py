"""Programme nur aus dem Suchpfad starten, nie aus dem gerade geöffneten Projekt.

Windows sucht einen Programmnamen ohne Pfad zuerst im aktuellen Ordner. Bei der App ist das oft der Projektordner:
Eine Datei „git.exe“ oder „node.exe“ in einem fremden Projekt liefe dann statt des echten Programms. Dagegen
 - setzt `schuetzen` beim Start die Windows-Einstellung, die diese Suche für alle gestarteten Programme abschaltet,
 - liefert `programm("git", projekt)` den vollen Pfad für Programme, die die App selbst startet,
 - schreibt `vorsatz` für Dateien des Projekts wie „gradlew test“ das nötige „.\\“ davor, damit sie weiter laufen."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable

from . import sprache

_ENV = "NoDefaultCurrentDirectoryInExePath"
_PATHEXT = ".COM;.EXE;.BAT;.CMD"
# Eingebaute Befehle der Windows-Konsole und bekannte Programme: Dafür wird nie eine Datei aus dem Projekt eingesetzt
_KEIN_PROJEKT = set("""assoc break call cd chdir cls color copy date del dir echo endlocal erase exit for ftype goto if md mkdir
mklink move path pause popd prompt pushd rd rem ren rename rmdir set setlocal shift start time title type ver verify vol
cmd powershell pwsh bash sh wsl git gh node npm npx pnpm yarn bun deno corepack python python3 py pythonw pip pip3 uv poetry php
composer dotnet java javac cargo go rustc ruby perl docker curl wget ssh scp tar where whoami taskkill tasklist findstr find
more sort xcopy robocopy icacls reg sc net ls cat rm cp mv touch grep head tail which""".split())
_WO = re.compile(r"(^|&&|\|\||(?<![<>&])&(?!&)|(?<!\|)\|(?!\|)|\()(\s*@?(?:call\s+)?)([^\s&|()<>\"]+)", re.I)


def schuetzen(env=None) -> None:
    """Vor dem ersten gestarteten Programm aufrufen (gilt auch für alle Kindprozesse)."""
    (os.environ if env is None else env)[_ENV] = "1"


def ordner_verlassen(ziel: Path, windows: bool | None = None) -> None:
    """Windows: Wer die App aus einem Projektordner heraus aufruft, soll dort keine Programme starten lassen."""
    if os.name == "nt" if windows is None else windows:
        try:
            os.chdir(ziel)
        except OSError:
            pass


def _im_projekt(pfad: str, projekt) -> bool:
    if projekt is None:
        return False
    for f in (os.path.abspath, os.path.realpath):
        p, r = os.path.normcase(f(pfad)), os.path.normcase(f(str(projekt)))
        if p == r or p.startswith(r.rstrip("\\/") + os.sep):
            return True
    return False


def _endungen() -> list[str]:
    return [e for e in (os.environ.get("PATHEXT") or _PATHEXT).split(";") if e.startswith(".")]


def finde(name: str, projekt=None, path: str | None = None, windows: bool | None = None) -> str | None:
    """Voller Pfad eines Programms aus dem Suchpfad oder None. Nie aus `projekt` und nie aus dem aktuellen Ordner."""
    windows = os.name == "nt" if windows is None else windows
    if not name or os.path.dirname(name) or "\\" in name:
        return None
    if projekt is not None and _im_projekt(str(Path.home()), projekt):
        projekt = None                    # ganzer Benutzerordner als Projekt: Dort liegen die eigenen Programme des Nutzers
    namen = [name]
    if windows:
        ext = _endungen()
        namen = ([name] if os.path.splitext(name)[1].lower() in [e.lower() for e in ext] else []) + \
            [name + v for e in ext for v in ((e,) if os.name == "nt" else (e, e.lower()))]
    for d in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        d = d.strip().strip('"')
        if not os.path.isabs(d) or _im_projekt(d, projekt):
            continue
        for n in namen:
            p = os.path.join(d, n)
            if os.path.isfile(p) and (os.name == "nt" or os.access(p, os.X_OK)) and not _im_projekt(p, projekt):
                return p
    return None


def programm(name: str, projekt=None) -> str:
    """Wie finde, aber mit FileNotFoundError (ein OSError) – so wie subprocess bei einem fehlenden Programm."""
    p = None
    if os.name == "nt" and name.lower() in ("taskkill", "explorer"):       # gehören zu Windows: fester Ort
        w = os.environ.get("SystemRoot") or r"C:\Windows"
        p = os.path.join(w, "explorer.exe") if name.lower() == "explorer" else os.path.join(w, "System32", "taskkill.exe")
    p = p or finde(name, projekt)
    if p is None:
        raise FileNotFoundError(2, sprache.t("Programm nicht gefunden"), name)
    return p


def _datei(ordner: Path, name: str) -> bool:
    try:
        ext = _endungen()
        if os.path.splitext(name)[1].lower() in [e.lower() for e in ext] and (ordner / name).is_file():
            return True
        return any((ordner / (name + v)).is_file() for e in ext for v in (e, e.lower()))
    except OSError:
        return False


def vorsatz(command: str, root: Path, windows: bool | None = None,
            which: Callable[[str], str | None] | None = None) -> str:
    """Windows: „gradlew test“ → „.\\gradlew test“, wenn die Datei im Projekt liegt und kein Programm so heißt.
    Ebenso nach &&, & und |. Der Nutzer sieht den angepassten Befehl in der Rückfrage."""
    windows = os.name == "nt" if windows is None else windows
    if not windows or "\n" in command:
        return command
    from . import guard
    which = which or (lambda n: finde(n, root, windows=windows))
    maske = re.sub(r'"[^"]*"', lambda m: '"' * len(m.group(0)), command)
    ort, aus, ende = Path(root), [], 0
    for m in _WO.finditer(maske):
        wort = command[m.start(3):m.end(3)]
        if wort.lower() in ("cd", "chdir", "pushd"):
            stueck = re.split(r"[&|)]", maske[m.start(3):], maxsplit=1)[0]
            ort = guard._cd(guard._tokens(command[m.start(3):m.start(3) + len(stueck)]), Path(root), ort)
            continue
        stamm = re.sub(r"\.(exe|cmd|bat|com)$", "", wort.lower())
        if re.search(r"[\\/:%^]", wort) or stamm in _KEIN_PROJEKT or not _datei(ort, wort) or which(wort):
            continue
        aus += [command[ende:m.start(3)], ".\\"]
        ende = m.start(3)
    return "".join(aus) + command[ende:]
