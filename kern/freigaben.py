"""Dauerhafte Befehlsfreigaben je Projekt („Immer erlauben“ bleibt über den Neustart).

Gespeichert im Datenordner der App, NICHT im Projekt: ein heruntergeladenes Projekt soll sich
keine Freigaben selbst mitbringen können. Gemerkt werden nur harmlose, eindeutige Befehle –
nie Löschen, Hochladen, Netz, Shells oder Code direkt auf der Befehlszeile.
"""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

from .config import data_dir, ersetzen

MAX_PER_PROJECT = 50

# Programme, die beliebigen Code ausführen, Netz benutzen, löschen oder installieren: nie dauerhaft
_NEVER = {
    "bash", "sh", "zsh", "fish", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe", "wsl",
    "curl", "wget", "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "ssh", "scp", "sftp", "ftp", "rsync",
    "nc", "ncat", "telnet", "rm", "del", "erase", "rd", "rmdir", "remove-item", "ri", "rimraf", "shred", "unlink",
    "mv", "move", "move-item", "sudo", "runas", "su", "npx", "pnpx", "bunx", "start", "start-process", "nohup",
    "eval", "iex", "invoke-expression", "chmod", "chown", "icacls", "takeown", "reg", "regedit", "sc", "net",
    "winget", "choco", "scoop", "apt", "apt-get", "brew", "gh", "docker", "podman", "kubectl", "ollama",
}
# erstes + zweites Wort, die nie dauerhaft gelten (Netz, Hochladen, Installieren)
_NEVER_SUB = re.compile(
    r"^(git (push|pull|fetch|clone|remote|submodule|reset|clean|checkout|restore|rebase|branch|config)"
    r"|(npm|pnpm|yarn|bun) (i|install|add|ci|publish|exec|dlx|x|update|up|upgrade)"
    r"|(pip|pip3|uv|poetry|pipx) .*|(python|python3|py) -m pip"
    r"|dotnet (add|nuget|tool|new|workload|restore)|composer (require|install|update|global|create-project)"
    r"|cargo (install|publish|add)|go (get|install)|gem .*|mvn deploy)\b", re.I)
# Code direkt auf der Befehlszeile (python -c, node -e, php -r …): nie dauerhaft
_INLINE = {"-c", "-e", "-r", "--eval", "-p", "--print", "-command", "-encodedcommand", "/c", "/k"}
# zweites Wort startet beliebige Unterbefehle: das dritte Wort gehört dazu
_DISPATCH = {"run", "run-script", "artisan", "manage.py", "bin/console", "console", "exec"}
VERKETTET = re.compile(r"&&|\|\||[;|&<>`\n]|\$\(")


def _file() -> Path:
    return data_dir() / "befehl_freigaben.json"


def _key(root: Path) -> str:
    return os.path.normcase(str(Path(root).resolve()))


def _all() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".neu")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    ersetzen(tmp, f)


def _words(command: str) -> list[str]:
    try:
        return shlex.split(command, posix="\\" not in command)
    except ValueError:
        return command.split()


def programmname(wort: str) -> str:
    """„"C:\\Program Files\\Git\\git.exe"“ → „git“"""
    return re.sub(r"\.(exe|cmd|bat|com)$", "", wort.replace('"', "").replace("'", "").replace("\\", "/").rsplit("/", 1)[-1].lower())


# Programme mit vielen Unterbefehlen: Ein Schalter an zweiter Stelle sagt nicht, was der Befehl tut
MEHRZWECK = {"git", "npm", "pnpm", "yarn", "bun", "dotnet", "cargo", "go", "composer", "php", "python", "python3", "py", "node",
             "deno", "perl", "ruby", "java", "sed", "awk", "gawk"}
# harmlose Schalter davor: überspringen („git --no-pager diff“ gilt wie „git diff“)
_WEG = {"git": r"--no-pager", "npm": r"--silent|-s", "pnpm": r"--silent|-s", "python": r"-[uB]", "python3": r"-[uB]",
        "py": r"-3(\.\d+)?|-[uB]"}
# Schalter, die nur prüfen bzw. nur Projektdateien testen
_PRUEFT = {"php": {"-l", "--syntax-check"}, "node": {"--check", "--test"}}
# starten den Befehl, der danach kommt
VORSCHALT = {"call", "timeout", "env", "time", "xargs", "nice", "stdbuf", "nohup", "if", "for", "start", "watch"}
SHELLS = {"bash", "sh", "zsh", "fish", "cmd", "powershell", "pwsh", "wsl"}
# Schalter von git und find, die Programme starten, löschen oder in beliebige Dateien schreiben (git kennt auch Kurzformen)
_STARTET = re.compile(r"^(--(o|ou|out|outp|outpu|output)(=|$)|--op|--ext|-O|--exec(=|$)|-exec(dir)?$|-ok(dir)?$|-delete$|-fprint|-fls)")


def _schalter(w: list[str]) -> tuple[int, bool]:
    """(Zahl der überspringbaren Wörter am Anfang, steht danach ein Schalter, mit dem alles möglich wäre?)"""
    p, n = programmname(w[0]), 1
    while n < len(w) and p in _WEG and re.fullmatch(_WEG[p], w[n]):
        n += 1
    offen = p in MEHRZWECK and len(w) > n and w[n].startswith("-") and w[n] != "-m" and not (
        w[n] in _PRUEFT.get(p, ()) and not any(x.startswith("-") for x in w[n + 1:]))
    return n, offen


def ueberspringen(w: list[str]) -> int:
    return _schalter(w)[0]


def weit(command: str) -> bool:
    """Sagen die ersten Wörter zu wenig darüber, was der Befehl tut? Dann gilt „Immer erlauben“ nur wörtlich."""
    w = _words(str(command).strip())
    if len(w) < 2:
        return False
    p = programmname(w[0])
    return p in VORSCHALT or p in SHELLS or _schalter(w)[1] or p in ("git", "find") and any(_STARTET.match(x) for x in w[1:])


def nur_woertlich(command: str) -> bool:
    """Netz, Löschen, Installieren mit pip u. Ä.: Ein „Immer“ für den Programmnamen gälte für jedes Ziel."""
    w = _words(str(command).strip())
    p = programmname(w[0]) if w else ""
    return p in _NEVER and p not in ("npx", "pnpx", "bunx") or p in ("pip", "pip3", "uv", "poetry", "pipx", "gem")


def entry(command: str) -> str | None:
    """Was sich dauerhaft merken ließe: die ersten zwei Wörter (z. B. „dotnet test“,
    „php vendor/bin/phpunit“, „python -m pytest“), oder None, wenn der Befehl nie dauerhaft gelten darf."""
    command = str(command).strip()
    if not command or VERKETTET.search(command):
        return None                                 # verkettete Befehle, Umleitungen: nur einzeln erlauben
    w = _words(command)
    if not w:
        return None
    prog = programmname(w[0])
    if prog in _NEVER or weit(command):
        return None
    w = w[:1] + w[_schalter(w)[0]:]
    if any(x.lower() in _INLINE for x in w[1:]):
        return None
    if len(w) >= 3 and (w[1] == "-m" or w[1].lower() in _DISPATCH):
        e = " ".join(w[:3])                         # „npm run build“, nicht jedes npm-Skript
    else:
        e = " ".join(w[:2])
    if _NEVER_SUB.match(" ".join([prog, *e.split(" ")[1:]])) or ".." in e or re.match(r"^[a-z]:|^/|^~", e.split(" ", 1)[-1], re.I) and len(w) > 1:
        return None                                 # Netz/Installieren; Pfade außerhalb des Projekts
    return e


def matches(e: str, command: str) -> bool:
    """Passt der Befehl zu einer gemerkten Freigabe? Gleicher Anfang, keine Verkettung."""
    got = entry(command)
    return bool(got) and got == e


def load(root: Path) -> list[str]:
    v = _all().get(_key(root), [])
    return [str(x) for x in v if isinstance(x, str)][:MAX_PER_PROJECT]


def allowed(root: Path, command: str) -> bool:
    e = entry(command)
    return bool(e) and e in load(root)


def add(root: Path, command: str) -> str | None:
    """Freigabe merken; liefert den gemerkten Eintrag oder None (darf nicht dauerhaft gelten)."""
    e = entry(command)
    if not e:
        return None
    d = _all()
    cur = [x for x in d.get(_key(root), []) if isinstance(x, str) and x != e]
    d[_key(root)] = (cur + [e])[-MAX_PER_PROJECT:]
    _save(d)
    return e


def remove(root: Path, e: str) -> bool:
    d = _all()
    cur = d.get(_key(root), [])
    if e not in cur:
        return False
    cur = [x for x in cur if x != e]
    if cur:
        d[_key(root)] = cur
    else:
        d.pop(_key(root), None)
    _save(d)
    return True
