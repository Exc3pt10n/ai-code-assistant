"""Sprint 15, C5: Befehle nach jeder Änderung (Formatierer, Linter …), pro Projekt einstellbar.

Datei `.aica/nach_aenderung.txt` im Projekt, eine Zeile pro Befehl:

    *.py: ruff format {datei}
    *.php: php -l {datei}
    *.cs: dotnet format whitespace --include {datei}

Vor dem Doppelpunkt steht, für welche Dateien der Befehl gilt (Muster wie bei der Dateisuche, mehrere mit
Komma), danach der Befehl. `{datei}` wird durch den Pfad der geänderten Datei ersetzt. Zeilen mit `#` sind
Kommentare.

Die Datei liegt im Projekt und kann aus einem fremden Repository stammen. Darum laufen die Befehle erst,
nachdem der Nutzer genau diesen Inhalt einmal freigegeben hat (gemerkt als Prüfsumme außerhalb des Projekts).
Ändert sich die Datei, wird wieder gefragt.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shlex
import subprocess
import threading
import time
from pathlib import Path

from . import programmpfad
from .config import data_dir
from .programme import NO_WINDOW, Ausgabe, kill_tree

REL_PATH = ".aica/nach_aenderung.txt"
TIMEOUT = 60            # Sekunden je Befehl
OUTPUT_CHARS = 2000     # so viel Ausgabe sieht das Modell

TEMPLATE = """# Befehle nach jeder Änderung durch AI Code Assistant.
# Eine Zeile pro Befehl:  Dateimuster: Befehl   –  {datei} ist die geänderte Datei.
# Das Ergebnis geht an das Modell zurück; schlägt ein Befehl fehl, behebt es das Problem.
# Beispiele (Raute am Anfang entfernen, um sie einzuschalten):
# *.py: ruff format {datei}
# *.py: python -m pyflakes {datei}
# *.php: php -l {datei}
# *.cs: dotnet format whitespace --include {datei}
# *.js, *.ts: npx prettier --write {datei}
"""


def path(root: Path) -> Path:
    return Path(root) / REL_PATH


def read(root: Path) -> str:
    try:
        return path(root).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def write(root: Path, text: str):
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.replace("\r\n", "\n"), encoding="utf-8")


def parse(text: str) -> list[tuple[list[str], str]]:
    """[(Muster, Befehl)] – Zeilen ohne Doppelpunkt oder ohne Befehl werden übergangen."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        pat, cmd = line.split(":", 1)
        pats = [p.strip() for p in pat.split(",") if p.strip()]
        cmd = cmd.strip()
        if pats and cmd and not any(c in p for p in pats for c in " \t"):
            out.append((pats, cmd))
    return out


def count(root: Path) -> int:
    return len(parse(read(root)))


def matching(root: Path, rel: str, text: str | None = None) -> list[str]:
    """Befehle für diese Datei; text: schon gelesener Inhalt von nach_aenderung.txt."""
    rel = rel.replace("\\", "/").removeprefix("./")
    name = rel.rsplit("/", 1)[-1]
    return [cmd for pats, cmd in parse(read(root) if text is None else text)
            if any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in pats)]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _trust_file() -> Path:
    return data_dir() / "nach_aenderung_freigaben.json"


def _trusted() -> dict:
    try:
        d = json.loads(_trust_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _key(root: Path) -> str:
    return os.path.normcase(str(Path(root).resolve()))


def is_trusted(root: Path, text: str | None = None) -> bool:
    text = read(root) if text is None else text
    return bool(text) and _trusted().get(_key(root)) == digest(text)


def trust(root: Path, text: str | None = None):
    """Genau den Inhalt freigeben, den der Nutzer gesehen oder geschrieben hat – die Datei kann sich inzwischen geändert haben."""
    d = _trusted()
    d[_key(root)] = digest(read(root) if text is None else text)
    f = _trust_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")


def trusted_digest(root: Path, rel: str) -> str:
    """Freigegebene Prüfsumme einer der anderen Befehlsdateien (hook_ereignisse.py), "" ohne Freigabe."""
    return str(_trusted().get(_key(root) + "|" + rel) or "")


def trust_text(root: Path, rel: str, text: str | None):
    """Genau diesen Inhalt freigeben; None löscht die Freigabe."""
    d = _trusted()
    if text is None:
        if d.pop(_key(root) + "|" + rel, None) is None:
            return
    else:
        d[_key(root) + "|" + rel] = digest(text)
    f = _trust_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")


def merke(root: Path, name: str, wert: str) -> None:
    """Zusatz zu einer Freigabe merken (Stand der Prüfskripte, hook_ereignisse.py); lesen mit trusted_digest."""
    d = _trusted()
    d[_key(root) + "|" + name] = wert
    f = _trust_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1), encoding="utf-8")


def expand(cmd: str, rel: str) -> str:
    q = f'"{rel}"' if os.name == "nt" else shlex.quote(rel)
    return cmd.replace("{datei}", q).replace("{file}", q)


def run(root: Path, cmd: str, rel: str, env: dict | None = None, timeout: int = TIMEOUT) -> tuple[bool, str, float]:
    """Befehl im Projektordner ausführen: (ok, Ausgabe, Sekunden)."""
    code, out, sec = run_code(root, expand(cmd, rel), env, timeout)
    return code == 0, out, sec


def run_code(root: Path, full: str, env: dict | None = None, timeout: int = TIMEOUT,
             should_stop=lambda: False) -> tuple[int | None, str, float]:
    """Wie run, aber mit Exitcode (None = nicht gestartet, Zeitlimit oder abgebrochen)."""
    kw = {"creationflags": NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" \
        else {"start_new_session": True}
    full = programmpfad.vorsatz(full, Path(root))      # Windows: „build.bat“ aus dem Projekt braucht „.\\“ davor
    t0 = time.perf_counter()
    try:
        proc = subprocess.Popen(full, shell=True, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=env, **kw)
    except OSError as e:
        return None, f"could not start: {e}", 0.0
    ausgabe = Ausgabe(proc.stdout)
    while True:
        try:
            proc.wait(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            stopped = should_stop()
            if stopped or time.perf_counter() - t0 > timeout:
                kill_tree(proc)
                ausgabe.fertig(2)
                return None, "stopped by the user" if stopped else f"stopped after {timeout} s (time limit)", \
                    time.perf_counter() - t0
    raw = ausgabe.fertig()
    try:
        out = raw.decode("utf-8")
    except UnicodeDecodeError:            # Windows-Konsole: oft die OEM-Codepage
        import locale
        out = raw.decode(locale.getpreferredencoding(False) or "latin-1", "replace")
    return proc.returncode, out.strip(), time.perf_counter() - t0
