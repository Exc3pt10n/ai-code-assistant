"""Sicherheitsregeln für Befehle, die das Modell ausführen möchte.

Drei Stufen:
  block – wird nie ausgeführt, auch nicht bei „Alles automatisch“ (z. B. Laufwerk formatieren,
          Dateien außerhalb des Projekts löschen, Skript aus dem Internet direkt ausführen)
  ask   – wird immer erst nachgefragt, auch bei „Alles automatisch“, und lässt sich nicht
          dauerhaft erlauben (z. B. git push --force, ganze Ordner löschen, etwas veröffentlichen)
  ok    – normale Regeln der gewählten Rechte-Stufe

Das ist eine Heuristik, keine Sandbox: sie fängt die typischen gefährlichen Fehlgriffe eines
Modells ab, nicht einen gezielten Angriff. Der Sicherungspunkt vor jeder Aufgabe (checkpoint.py)
ist das zweite Netz.
"""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from .project import netzpfad

_I = re.IGNORECASE

# --- immer gesperrt ---------------------------------------------------------------
BLOCK_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bformat(\.com)?\s+[a-z]:", _I), "Laufwerk formatieren"),
    (re.compile(r"\b(diskpart|mkfs(\.\w+)?|fdisk|parted|bcdedit)\b", _I), "Datenträger/Bootkonfiguration verändern"),
    (re.compile(r"\bdd\b[^|;&]*\bof=/dev/", _I), "direkt auf ein Gerät schreiben"),
    (re.compile(r"\b(shutdown|reboot|poweroff|halt|restart-computer|stop-computer)\b", _I), "Rechner herunterfahren/neu starten"),
    (re.compile(r"\breg(\.exe)?\s+(delete|add)\s+\"?hk(lm|cr|u|ey_local_machine|ey_classes_root|ey_users)", _I),
     "Windows-Registrierung verändern"),
    (re.compile(r"\b(remove-item|ri|del)\b[^|;&]*\bhk(lm|cu|cr):", _I), "Windows-Registrierung verändern"),
    (re.compile(r"\bvssadmin\b[^|;&]*\bdelete\b", _I), "Schattenkopien löschen"),
    (re.compile(r"\bcipher(\.exe)?\s+/w", _I), "freien Speicher überschreiben"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"), "Fork-Bombe"),
    (re.compile(r"\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&]*\|\s*(sudo\s+)?"
                r"(sh|bash|zsh|iex|invoke-expression|python3?|pwsh|powershell|cmd)\b", _I),
     "Skript aus dem Internet direkt ausführen"),
    (re.compile(r"\b(iex|invoke-expression)\b[^;&]*(downloadstring|invoke-webrequest|iwr|irm|net\.webclient)", _I),
     "Skript aus dem Internet direkt ausführen"),
    (re.compile(r"\bsudo\b", _I), "Administratorrechte (sudo)"),
    (re.compile(r"\b(start-process)\b[^;&]*-verb\s+runas", _I), "Administratorrechte anfordern"),
    (re.compile(r"\b(takeown|icacls)\b[^;&]*\b[a-z]:\\(windows|program files)", _I), "Systemrechte verändern"),
]

# --- Programme beenden -----------------------------------------------------------------
# Nur an Befehlsposition (Anfang, nach Trennzeichen/Anführungszeichen, nach do/xargs/-c …), damit „grep pkill“ geht.
_CMD_POS = (r"(?:^|[|;&(){}\n\"'`]|\b(?:do|xargs(?:\s+-\S+)*|call|then)\s|\s(?:-c|-command|/c|/k)\s)"
            r"\s*@?(?:[^\s\"'|;&]*[\\/])?")
KILL_NAME = "beendet alle Programme mit diesem Namen auf dem Rechner, auch fremde"
KILL_PID = "beendet ein laufendes Programm auf dem Rechner"
KILL_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(_CMD_POS + r"taskkill(?:\.exe)?\b[^|;&\n]*?[\s\"'][/-]+(?:im|fi)\b", _I), KILL_NAME),
    (re.compile(_CMD_POS + r"(?:pkill|killall)\s+\S", _I), KILL_NAME),
    (re.compile(_CMD_POS + r"(?:stop-process|spps|kill)\b[^|;&\n]*\s-(?:n|name|processname)\b", _I), KILL_NAME),
    (re.compile(r"\b(?:get-process|gps)\b[^;&\n]*\|\s*(?:stop-process|spps|kill)\b", _I), KILL_NAME),
    (re.compile(_CMD_POS + r"wmic(?:\.exe)?\s+process\b[^|;&\n]*\b(?:delete|terminate)\b", _I), KILL_NAME),
    (re.compile(_CMD_POS + r"taskkill(?:\.exe)?\b[^|;&\n]*?[\s\"'][/-]+pid\b", _I), KILL_PID),
    (re.compile(_CMD_POS + r"(?:tskill(?:\.exe)?|stop-process|spps)\s+\S", _I), KILL_PID),
    (re.compile(_CMD_POS + r"fuser\s+[^|;&\n]*-\w*k", _I), KILL_PID),
    # kill $! / %1 / $PID_VARIABLE: selbst gestarteter Hintergrundprozess derselben Shell – erlaubt
    (re.compile(_CMD_POS + r"kill\s+(?!-l\b)(?:-\S+\s+)*(?:\d|-\d|\$\(|`)", _I), KILL_PID),
    (re.compile(_CMD_POS + r"xargs\b[^|;&\n]*\skill\b", _I), KILL_PID),
]


def kills_programs(command: str) -> str | None:
    """Beendet der Befehl laufende Programme? Dann die Begründung für die Rückfrage, sonst None."""
    return next((why for rx, why in KILL_RULES if rx.search(command)), None)


# --- immer nachfragen ----------------------------------------------------------------
ASK_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bgit\s+push\b[^;&|]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s\+\S)", _I),
     "überschreibt den Stand auf GitHub (git push --force)"),
    (re.compile(r"\bgit\s+push\b", _I), "lädt Änderungen auf GitHub hoch"),
    # H3: auch mit Optionen davor (git -C . push, git -c x=y push) und jede Antwort auf GitHub
    (re.compile(r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)+push\b", _I), "lädt Änderungen auf GitHub hoch"),
    (re.compile(r"\bgh(?:\.exe)?\s+(?:pr|issue)\s+(?:comment|review|merge|close|reopen|create|edit|ready|lock|unlock|delete)\b", _I),
     "schreibt etwas auf GitHub"),
    (re.compile(r"\bgh(?:\.exe)?\s+api\b[^;&|]*\s(?:-X|--method|-f|-F|--field|--raw-field|--input)", _I), "verändert etwas auf GitHub"),
    (re.compile(r"\bgh(?:\.exe)?\s+auth\s+token\b|\bGH_TOKEN\b|\bGIT_CONFIG_VALUE_\d", _I), "benutzt den GitHub-Schlüssel"),
    (re.compile(r"\bgit\s+reset\s+[^;&|]*--hard\b", _I), "verwirft alle nicht gespeicherten Änderungen (git reset --hard)"),
    (re.compile(r"\bgit\s+clean\b[^;&|]*\s-\w*f", _I), "löscht alle nicht versionierten Dateien (git clean)"),
    (re.compile(r"\bgit\s+(checkout|restore)\s+[^;&|]*(\s--\s+\.|\s\.$|\s\.\s)", _I), "verwirft Änderungen an allen Dateien"),
    (re.compile(r"\bgit\s+branch\s+[^;&|]*-D\b"), "löscht einen Zweig ohne Rückfrage"),
    (re.compile(r"\bgit\s+(rebase|filter-branch|filter-repo)\b", _I), "schreibt die Versionsgeschichte um"),
    (re.compile(r"\bgh\s+(repo\s+delete|release\s+(create|delete)|pr\s+merge|secret)\b", _I), "verändert etwas auf GitHub"),
    (re.compile(r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b|\bdotnet\s+nuget\s+push\b"
                r"|\bgem\s+push\b|\bmvn\s+deploy\b", _I), "veröffentlicht ein Paket"),
    (re.compile(r"\b(npm|pnpm|yarn)\s+(i|install|add)\b[^;&|]*\s(-g|--global)\b|\byarn\s+global\b", _I),
     "installiert global auf dem Rechner"),
    (re.compile(r"\b(pip3?|python3?\s+-m\s+pip|py\s+-m\s+pip)\s+uninstall\b", _I), "deinstalliert Pakete"),
    (re.compile(r"\b(choco|winget|scoop|apt|apt-get|brew)\s+(install|uninstall|remove|upgrade)\b", _I),
     "installiert/entfernt Programme auf dem Rechner"),
    (re.compile(r"\bset-executionpolicy\b|\bsetx\b|\[environment\]::setenvironmentvariable", _I),
     "ändert Einstellungen des Rechners"),
    (re.compile(r"\bchmod\s+-R\b|\bchown\s+-R\b", _I), "ändert Rechte vieler Dateien"),
    (re.compile(r"\b(drop\s+(database|table|schema)|truncate\s+table)\b", _I), "löscht Daten in einer Datenbank"),
    (re.compile(r"\b(docker|podman)\s+(system\s+prune|rm|rmi|volume\s+rm)\b", _I), "löscht Container/Daten"),
]

_DELETE_CMDS = {"rm", "del", "erase", "rd", "rmdir", "remove-item", "ri", "rimraf", "rmtree", "unlink", "shred"}
_RECURSIVE = re.compile(r"(^|\s)(-\w*r\w*|--recursive|/s|-recurse)\b", _I)
_ENV_HOME = re.compile(r"(^~|\$home\b|\$env:|%\w+%|\$\{?\w+\}?)", _I)
_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||&)\s*")
_WIN_SWITCH = re.compile(r"^/[a-z?]$", _I)


def _tokens(segment: str) -> list[str]:
    try:   # Windows-Pfade (Backslashes) nicht als Escape-Zeichen deuten
        return [t.strip("\"'") for t in shlex.split(segment, posix="\\" not in segment)]
    except ValueError:
        return segment.split()


_CODE_DELETE = re.compile(r"(rmtree|os\.remove|os\.unlink|os\.rmdir|unlinkSync|rmSync|rmdirSync|(?:File|Directory)(?:\.|\]::)Delete)\(\s*r?['\"]([^'\"]+)['\"]", _I)


def _outside(token: str, root: Path, cwd: Path | None = None) -> bool:
    """Zeigt das Argument eines Lösch-Befehls aus dem Projektordner heraus? cwd: Ordner nach einem „cd“ davor."""
    t = token.strip("\"'")
    if not t or t.startswith("-") or _WIN_SWITCH.match(t):
        return False
    if _ENV_HOME.search(t):
        return True                       # ~, $HOME, %USERPROFILE% … – nie im Projekt gemeint
    if t in ("/", "\\", "/*", "\\*") or re.match(r"^[a-z]:[\\/]?\*?$", t, _I):
        return True
    if netzpfad(t, root):
        return True                       # fremder Netzpfad: nicht einmal nachsehen
    p = Path(t)
    if re.match(r"^[a-z]:[\\/]", t, _I) or t.startswith(("/", "\\")):
        if os.name != "nt" and re.match(r"^[a-z]:", t, _I):
            return True                   # Windows-Pfad auf Linux: sicher nicht das Projekt
        base = p
    else:
        base = (cwd or root) / t
    try:
        full = Path(os.path.normpath(str(base.resolve() if base.exists() else os.path.abspath(base))))
    except (OSError, ValueError):
        return True
    root_r = Path(os.path.normpath(str(root.resolve())))
    return full != root_r and root_r not in full.parents


def _deletes_whole_project(tokens: list[str], root: Path) -> bool:
    for tok in tokens[1:]:
        t = tok.strip("\"'")
        if t in (".", "./", ".\\", "*", "./*", ".\\*", "*.*"):
            return True
        try:
            if not t.startswith("-") and not _WIN_SWITCH.match(t) and Path(os.path.abspath(root / t)) == Path(os.path.abspath(root)):
                return True
        except (OSError, ValueError):
            pass
    return False


def _inner(name: str, toks: list[str]) -> str | None:
    """Befehl, den eine Shell ausführen soll („cmd /s /c …“, „powershell -NoProfile -Command …“, „bash -lc …“).
    None: keiner zu sehen; „?“: verschlüsselt angegeben."""
    i = 1
    while i < len(toks):
        t = toks[i].lower()
        if name == "cmd":
            if m := re.match(r"/[ck](.*)", t, re.S):
                return " ".join(x for x in (toks[i][2:] if m.group(1) else "", *toks[i + 1:]) if x)
        elif name in ("bash", "sh"):
            if re.fullmatch(r"-[a-z]*c", t):
                return " ".join(toks[i + 1:])
        elif t[:1] in "-/" and len(t) > 1:
            opt = t[1:]
            if "command".startswith(opt):
                return " ".join(toks[i + 1:])
            if opt == "ec" or "encodedcommand".startswith(opt):
                return "?"
            if "file".startswith(opt):
                return None
            if opt not in ("noprofile", "nop", "nologo", "noninteractive", "noni", "noexit", "noe", "sta", "mta"):
                i += 1                                    # -ExecutionPolicy Bypass, -WindowStyle Hidden …
        else:
            return " ".join(toks[i:])                     # powershell Remove-Item …
        i += 1
    return None


def _cd(toks: list[str], root: Path, cwd: Path) -> Path:
    """Ordner nach „cd …“; nicht zu bestimmen oder außerhalb: der Ordner über dem Projekt."""
    ziel = " ".join(t for t in toks[1:] if t.lower() not in ("/d", "-path", "-literalpath", "--")).strip("\"' ")
    if os.name == "nt":
        ziel = re.sub(r"^/([a-z])(?=/|$)", r"\1:", ziel, flags=_I)
    if not ziel or ziel == "-" or ziel.startswith("+"):
        return cwd
    if _outside(ziel, root, cwd):
        return root.parent
    return Path(os.path.normpath(cwd / ziel))


# danach folgt der eigentliche Befehl: „if exist x rd /s /q y“, „for … do del …“, „call del …“
_DAVOR = {"if", "for", "else", "call", "do", "then", "time", "env", "xargs", "nohup"}


def check(command: str, root: Path, _ort: dict | None = None) -> tuple[str, str]:
    """Liefert ("block" | "ask" | "ok", Begründung)."""
    cmd = command.strip()
    ort = _ort if _ort is not None else {"cwd": root}
    for rx, why in BLOCK_RULES:
        if rx.search(cmd):
            return "block", why
    ask = None
    zeilen = [cmd] if re.match(r"\s*(python[\d.]*|py|node)(\.exe)?\s", cmd, _I) else cmd.split("\n")
    for seg in (s for z in zeilen for s in _SPLIT.split(z)):
        toks = [t for t in ([x.lstrip("(@") if i == 0 else x for i, x in enumerate(_tokens(seg.strip(" \t({@")))]) if t]
        if not toks:
            continue

        def kurz(t: str) -> str:
            return re.sub(r"\.(exe|cmd|bat)$", "", Path(t.strip("\"'(@")).name.lower())
        name = kurz(toks[0])
        if name in _DAVOR:
            ab = next((i for i, t in enumerate(toks) if kurz(t) in _DELETE_CMDS), None)
            if ab is not None:
                toks = toks[ab:]
                name = kurz(toks[0])
        if name in _DELETE_CMDS and "(" not in toks[-1]:
            toks[-1] = toks[-1].rstrip(")") or "."
        if name in ("cd", "chdir", "pushd", "set-location", "sl"):
            ort["cwd"] = _cd([t.rstrip(")") for t in toks], root, ort["cwd"])
            continue
        if name in ("cmd", "powershell", "pwsh", "bash", "sh") and len(toks) > 1:
            inner = _inner(name, toks)
            if inner == "?":
                ask = ask or "führt einen verschlüsselt angegebenen Befehl aus"
            elif inner:
                lvl, why = check(inner, root, ort)
                if lvl == "block":
                    return lvl, why
                if lvl == "ask":
                    ask = ask or why
            continue
        for m in _CODE_DELETE.finditer(seg):      # python -c "shutil.rmtree('…')", node -e "fs.rmSync('…')"
            if _outside(m.group(2), root, ort["cwd"]):
                return "block", "löscht Dateien außerhalb des Projektordners"
            ask = ask or "löscht Dateien per Skript"
        if name in _DELETE_CMDS:
            if any(_outside(t, root, ort["cwd"]) for t in toks[1:]):
                return "block", "löscht Dateien außerhalb des Projektordners"
            if _deletes_whole_project(toks, ort["cwd"]):
                ask = ask or "löscht den ganzen Projektinhalt"
            elif _RECURSIVE.search(seg):
                ask = ask or "löscht ganze Ordner"
        if name in ("move", "mv", "move-item", "copy", "cp", "copy-item", "robocopy", "xcopy") and len(toks) > 2:
            dest = [t for t in toks[1:] if not t.startswith("-") and not _WIN_SWITCH.match(t)]
            if dest and _outside(dest[-1], root, ort["cwd"]):
                ask = ask or "schreibt Dateien außerhalb des Projektordners"
    ask = kills_programs(cmd) or ask
    if ask:
        return "ask", ask
    for rx, why in ASK_RULES:
        if rx.search(cmd):
            return "ask", why
    return "ok", ""
