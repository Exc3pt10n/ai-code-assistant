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
import tempfile
from pathlib import Path

from . import sprache
from .ghbefehl import gh_api_aendert, gh_befehl
from .project import netzpfad

_I = re.IGNORECASE

# „| sh“, „| /bin/sh“, „| env bash“, „| nohup dash“
_AN_SHELL = (r"\|\s*(?:(?:sudo|env|nohup|exec|command|nice|time)\s+(?:-\S+\s+|\w+=\S*\s+)*)*(?:[^\s|;&\"']*[\\/])?"
             r"(?:(?:ba|z|da|k|a|fi)?sh|busybox|iex|invoke-expression|python3?|pwsh|powershell|cmd)\b")

# --- immer gesperrt ---------------------------------------------------------------
BLOCK_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bformat(\.com)?\s+(?:/\S+\s+)*[a-z]:", _I), "Laufwerk formatieren"),
    (re.compile(r"\b(diskpart|mkfs(\.\w+)?|fdisk|parted|bcdedit)\b", _I), "Datenträger/Bootkonfiguration verändern"),
    (re.compile(r"\bdd\b[^|;&]*\bof=/dev/", _I), "direkt auf ein Gerät schreiben"),
    # als Programm, nicht als Teil eines Dateinamens („python src/shutdown.py“) oder Skriptnamens („npm run shutdown“)
    (re.compile(r"(?<![\w./\\-])(?<!run )(?:[^\s\"']*[\\/](?:s?bin|system32)[\\/])?"
                r"(shutdown|reboot|poweroff|halt|restart-computer|stop-computer)(?:\.exe)?(?![\w./\\:=-])", _I),
     "Rechner herunterfahren/neu starten"),
    (re.compile(r"\breg(\.exe)?\s+(delete|add)\s+\"?hk(lm|cr|u|ey_local_machine|ey_classes_root|ey_users)", _I),
     "Windows-Registrierung verändern"),
    (re.compile(r"\b(remove-item|ri|del)\b[^|;&]*\bhk(lm|cu|cr):", _I), "Windows-Registrierung verändern"),
    (re.compile(r"\bvssadmin\b[^|;&]*\bdelete\b", _I), "Schattenkopien löschen"),
    (re.compile(r"\bcipher(\.exe)?\s+/w", _I), "freien Speicher überschreiben"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"), "Fork-Bombe"),
    (re.compile(r"\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&]*" + _AN_SHELL, _I),
     "Skript aus dem Internet direkt ausführen"),
    # dasselbe mit einer Adresse in Anführungszeichen, in der & oder ; stehen
    (re.compile(r"\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b(?:\"[^\"\n]*\"|'[^'\n]*'|[^;&\"'])*" + _AN_SHELL, _I),
     "Skript aus dem Internet direkt ausführen"),
    (re.compile(r"\b(?:(?:ba|z)?sh|source|eval)\s+(?:-\w+\s+)*[\"']?(?:<\(|\$\(|`)\s*(?:curl|wget)\b", _I),
     "Skript aus dem Internet direkt ausführen"),
    (re.compile(r"\b(iex|invoke-expression)\b[^;&]*(downloadstring|invoke-webrequest|iwr|irm|net\.webclient)", _I),
     "Skript aus dem Internet direkt ausführen"),
    (re.compile(r"\bsudo\b", _I), "Administratorrechte (sudo)"),
    (re.compile(r"(?:^|[|;&(){}\n\"'`]|\b(?:do|then|else|env|exec|nohup|time)\s)\s*(?:/usr/bin/|/bin/)?(?:pkexec|doas|gsudo|run0)\s+\S", _I),
     "Administratorrechte anfordern"),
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


def riskant(command: str) -> str:
    """Für die Rückfrage zu einem Befehl auf einem Server: Was daran ist besonders heikel? "" = nichts Bekanntes. sudo ist dort üblich."""
    ohne = re.sub(r"\bsudo\s+(?:-n\s+)?", "", command)
    for rx, why in [*BLOCK_RULES, *ASK_RULES, *ASK_TUN]:
        if rx.search(ohne) and "sudo" not in why:
            return sprache.t(why)
    if any(_name(t) in _DELETE_CMDS for teil, _ in _teile(ohne, False) for t in _programm_ab(_tokens(teil.strip()))[:1]) or \
            re.search(r"\s-delete\b|\btruncate\s|\bmkfs|\bwipefs\b", ohne):
        return sprache.t("löscht Dateien")
    return ""


def kills_programs(command: str) -> str | None:
    """Beendet der Befehl laufende Programme? Dann die Begründung für die Rückfrage, sonst None."""
    return next((sprache.t(why) for rx, why in KILL_RULES if rx.search(command)), None)


# --- immer nachfragen ----------------------------------------------------------------
PUSH_LOESCHT = (r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)*push\b[^;&|\n]*?\s"
                r"(?:--delete\b|-d\b|--prune\b|--mirror\b|[\"']?:[^\s:])")
ASK_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bgit\s+push\b[^;&|]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s\+\S)", _I),
     "überschreibt den Stand auf GitHub (git push --force)"),
    # Vor „lädt hoch“: Die Rückfrage muss sagen, dass etwas verschwindet
    (re.compile(PUSH_LOESCHT, _I), "löscht Zweige oder Tags auf GitHub"),
    (re.compile(r"\bgit\s+push\b", _I), "lädt Änderungen auf GitHub hoch"),
    # H3: auch mit Optionen davor (git -C . push, git -c x=y push) und jede Antwort auf GitHub
    (re.compile(r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)+push\b", _I), "lädt Änderungen auf GitHub hoch"),
    (re.compile(r"\bgh(?:\.exe)?\s+(?:pr|issue)\s+(?:comment|review|merge|close|reopen|create|edit|ready|lock|unlock|delete)\b", _I),
     "schreibt etwas auf GitHub"),
    (re.compile(r"\bgh(?:\.exe)?\s+api\b[^;&|]*\s(?:-X|--method|-f|-F|--field|--raw-field|--input)", _I), "verändert etwas auf GitHub"),
    (re.compile(r"\bgit\s+reset\s+[^;&|]*--hard\b", _I), "verwirft alle nicht gespeicherten Änderungen (git reset --hard)"),
    (re.compile(r"\bgit\s+clean\b[^;&|]*\s-\w*f", _I), "löscht alle nicht versionierten Dateien (git clean)"),
    (re.compile(r"\bgit\s+(checkout|restore)\s+[^;&|]*(\s--\s+\.|\s\.$|\s\.\s)", _I), "verwirft Änderungen an allen Dateien"),
    (re.compile(r"\bgit\s+branch\s+[^;&|]*-D\b"), "löscht einen Zweig ohne Rückfrage"),
    (re.compile(r"\bgit\s+(rebase|filter-branch|filter-repo)\b", _I), "schreibt die Versionsgeschichte um"),
    (re.compile(r"\bgh\s+(repo\s+delete|release\s+(create|delete)|pr\s+merge|secret)\b", _I), "verändert etwas auf GitHub"),
    (re.compile(r"\b(npm|pnpm|yarn)\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)*publish\b|\btwine\s+upload\b|\bcargo\s+publish\b|\bdotnet\s+nuget\s+push\b"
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

_SCHLUESSEL = re.compile(r"\bgh(?:\.exe)?\s+auth\s+token\b|\bGH_TOKEN\b|\bGIT_CONFIG_VALUE_\d", _I)

# Wie ASK_RULES, aber nur auf dem Teil des Befehls, der wirklich ausgeführt wird: „grep 'terraform destroy' docs“ fragt nicht
ASK_TUN: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)*stash\s+(?:drop|clear)\b", _I),
     "löscht zwischengespeicherte Änderungen (git stash)"),
    (re.compile(r"\b(?:docker|podman)(?:\s+|-)compose\b[^;&|]*\sdown\b[^;&|]*\s(?:-\w*v\w*\b|--volumes\b)|"
                r"\b(?:docker|podman)\s+(?:volume|container|image|network|builder)\s+(?:prune|rm)\b", _I), "löscht Container/Daten"),
    (re.compile(r"\b(?:terraform|tofu|terragrunt)\b[^;&|]*\s(?:destroy|apply)\b|\bpulumi\s+(?:destroy|up)\b|"
                r"\bkubectl\b[^;&|]*\s(?:delete|drain|apply|replace|scale)\b|\bhelm\s+(?:uninstall|delete|upgrade|rollback)\b|"
                r"\baws\b[^;&|]*\s(?:rm|rb|(?:delete|terminate|remove)-[\w-]+)\b|\baws\s+s3\s+sync\b[^;&|]*\s--delete\b|"
                r"\b(?:gcloud|az|gsutil|doctl)\b[^;&|]*\s(?:delete|rm|rb|destroy)\b", _I), "verändert Server oder Daten in der Cloud"),
    (re.compile(r"\b(?:docker|podman)\b[^;&|]*\s(?:-v|--volume)[\s=]+[\"']?(?:/|~/?|\$\{?HOME\}?/?|%userprofile%|[a-z]:[\\/]?):/", _I),
     "gibt einem Container Zugriff auf Ordner außerhalb des Projekts"),
    (re.compile(_CMD_POS + r"(?:ssh|plink)(?:\.exe)?\s+\S", _I), "arbeitet auf einem anderen Rechner"),
    (re.compile(r"\breg(?:\.exe)?\s+(?:add|delete|import)\b|\b(?:set|new|remove)-itemproperty\b[^;&|]*\bhkcu:|"
                r"\bschtasks(?:\.exe)?\b[^;&|]*\s/(?:create|delete|change|run)\b|\b(?:un)?register-scheduledtask\b|"
                r"\bcrontab\s+(?!-l\b)\S|\bnet1?(?:\.exe)?\s+(?:user|localgroup)\b[^;&|]*\s/(?:add|delete|active)\b|"
                r"\bsc(?:\.exe)?\s+(?:create|delete|config|stop)\b|\bnetsh\b[^;&|]*\s(?:add|set|delete|reset)\b|"
                r"\bsystemctl\s+(?:--\S+\s+)*(?:stop|disable|enable|mask|restart)\b|"
                r"\b(?:set|add|remove)-mppreference\b|\bicacls(?:\.exe)?\b[^;&|]*\s/(?:grant|deny|reset|setowner|remove|inheritance|restore)\b|"
                r"\bwbadmin(?:\.exe)?\s+(?:delete|disable)\b|\bwevtutil(?:\.exe)?\s+(?:cl|clear-log)\b|\bcertutil(?:\.exe)?\b[^;&|]*\s[-/]addstore\b", _I),
     "ändert Einstellungen des Rechners"),
    (re.compile(_CMD_POS + r"(?:mshta|regsvr32|rundll32|msiexec)(?:\.exe)?\s+\S|\bwmic(?:\.exe)?\s+process\s+call\s+create\b|"
                r"\bcertutil(?:\.exe)?\b[^;&|]*\s[-/]urlcache\b|\bbitsadmin(?:\.exe)?\b[^;&|]*\s/(?:transfer|addfile|setnotifycmdline)\b", _I),
     "lädt oder startet etwas über ein Windows-Programm"),
    (re.compile(r"\bprisma\b[^;&|]*\s(?:migrate\s+reset\b|db\s+push\b[^;&|]*--force-reset\b)|\bmigrate:(?:fresh|reset|refresh)\b|"
                r"\bdb:(?:drop|reset|wipe|purge|schema:load)\b|\bschema:drop\b|" + _CMD_POS + r"dropdb\s+(?!--(?:help|version))\S|"
                r"\bredis-cli\b[^;&|]*\bflush(?:all|db)\b|\bsupabase\s+db\s+reset\b|\bdropdatabase\(|\bmanage\.py\s+(?:flush|reset_db)\b|"
                r"\b(?:psql|mysql|mariadb|sqlcmd|mysqladmin)\b[^;&|]*[\"'\s;](?:truncate\s+\w|drop\s+\w)", _I), "löscht Daten in einer Datenbank"),
    (re.compile(r"(?<![\w./-])(?:bun|uv|poetry|flit|hatch|pdm|jsr|deno|vsce|ovsx|lerna)(?:\.cmd|\.exe)?\s+(?:-\S+\s+)*publish\b|"
                r"\b(?:docker|podman)\s+(?:image\s+|compose\s+)?push\b|\b(?:docker|podman)\s+(?:buildx\s+)?build\b[^;&|]*\s--push\b", _I),
     "veröffentlicht ein Paket"),
    (re.compile(r"(?<![\w./-])(?:vercel(?:\.cmd)?\s[^;&|]*(?:--prod\b|\b(?:deploy|promote|rollback|remove|rm)\b)|"
                r"(?:netlify|ntl|firebase|wrangler|flyctl|fly|serverless|sls|sam|cdk|eas|railway|amplify)(?:\.cmd)?\s[^;&|]*?"
                r"(?<![\w./-])(?:deploy|destroy|remove|publish|submit|up|delete|hosting:disable|functions:delete|firestore:delete)(?![\w./-])|"
                r"heroku(?:\.cmd)?\s+(?:\w+:(?:destroy|reset|promote|rollback|set|unset|delete|push|release)|run|restart)\b|"
                r"ansible-playbook\s(?![^;&|]*--(?:check|syntax-check|list-\w+|version|help)\b))", _I), "verändert Server oder Daten in der Cloud"),
    (re.compile(r"\b(?:docker|podman)\b[^;&|]*\s--(?:privileged|pid[=\s]host|cap-add[=\s](?:all|sys_admin))(?![\w-])", _I),
     "gibt einem Container Zugriff auf Ordner außerhalb des Projekts"),
    (re.compile(r"\.Upload(?:File|String|Data|Values)(?:Async|TaskAsync)?\s*\(|\bopenssl\s+s_client\b[^;&|]*<\s*(?!/dev/null|[&<])\S|"
                r"\b(?:cat|type|tar|base64|gzip)\b[^;&]*\|\s*openssl\s+s_client\b", _I), "schickt Daten ins Internet"),
]

# Text, der erst beim Ausführen zum Befehl wird: „echo … | base64 -d | sh“, „eval "$(…)"“
_VERSTECKT = re.compile(r"\b(?:base64|openssl|xxd)\b[^;&|]{0,300}\s(?:-d|-D|-r|--decode|enc)\b[^;&]{0,300}\|\s*(?:sudo\s+)?(?:(?:ba|z|da)?sh|python3?|node|perl)\b|"
                        r"\beval\b[^;&]{0,300}(?:\$\(|`|\bbase64\b)", _I)
# Einstellungen, mit denen git ein beliebiges Programm startet. „core.pager=cat“ ist harmlos und üblich
_GIT_STARTET = re.compile(r"(?:^|\s)(?:-c\s*|--config-env[=\s])[\"']?(?:core\.(?:pager|editor|sshcommand|hookspath|fsmonitor|askpass|gitproxy)|"
                          r"sequence\.editor|gpg\.(?:\w+\.)?program|diff\.external|credential\.\S*helper|protocol\.ext\.\w+|"
                          r"\w+\.\S*(?:cmd|command|textconv|clean|smudge|process|driver)|pager\.\w+)="
                          r"(?!(?:cat|true|false|less|:)?[\"']?(?:\s|$))|"
                          r"\s(?:--upload-pack|--receive-pack|--exec-path|--exec)=|\bext::|"
                          r"\bGIT_(?:SSH(?:_COMMAND)?|PAGER|EDITOR|SEQUENCE_EDITOR|EXTERNAL_DIFF|ASKPASS|PROXY_COMMAND)=(?!(?:cat|true|:)?(?:\s|$))", _I)

# Programme, die ihre Angaben nur lesen, suchen oder anzeigen: Dort ist „shutdown“ ein Suchwort und kein Befehl
_NUR_TEXT = {"grep", "egrep", "fgrep", "rg", "ag", "findstr", "select-string", "sls", "cat", "type", "get-content", "gc", "head",
             "tail", "less", "more", "wc", "ls", "dir", "get-childitem", "echo", "write-output", "write-host", "printf", "pytest",
             "test-path", "which", "where", "get-command", "diff"}
# Hinter einem Testlauf stehen Namen von Tests: „npx jest shutdown“
_TESTLAUF = re.compile(r"\s*(?:(?:npx|bunx|pnpm|yarn)\s+(?:exec\s+)?)?(?:jest|vitest|mocha|phpunit)\b|"
                       r"\s*(?:npm|pnpm|yarn|bun|go|cargo|dotnet)\s+(?:run\s+)?test\b", _I)
_GIT_TEXT = re.compile(r"(\s(?:-\w*m|--message|-S|-G|--grep|--author))(?:\s+|=)[^\s\"']+")
_ANFUEHRUNG = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", re.S)

# Befehle, die einen Git-Auftrag erledigen. Zweig wechseln oder holen zählt nicht: das ist oft nur die Vorbereitung
GIT_ERLEDIGT = re.compile(r"\bgit(?:\.exe)?\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)*(?:push|merge|rebase|commit|cherry-pick|revert|"
                          r"tag\s+[^\s-]\S*|branch\s+(?:-[dDmMf]|--delete|--move|--force))(?![\w-])", _I)

_DELETE_CMDS = {"rm", "del", "erase", "rd", "rmdir", "remove-item", "ri", "rimraf", "rmtree", "unlink", "shred", "del-cli"}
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
        elif name in ("bash", "sh", "dash", "ksh", "ash", "zsh"):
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


_POS = r"(?im)(^|[&|;(]|\b(?:call|do|else)\s|\bexist\s+\S+\s)(\s*@?)"


def normal(cmd: str, windows: bool | None = None) -> str:
    """Schreibweisen vereinheitlichen, damit die Regeln greifen: „"C:\\…\\git.exe" push“ → „git push“, unter Windows auch
    „rd/s/q x“ → „rd /s /q x“ und ^ (Maskierung in cmd). Nur für die Prüfung, ausgeführt wird das Original."""
    windows = os.name == "nt" if windows is None else windows
    if windows:
        aus, zitat, i = [], False, 0
        while i < len(cmd):
            c = cmd[i]
            if c == '"':
                zitat = not zitat
            if c == "^" and not zitat:
                aus.append(cmd[i + 1:i + 2].replace('"', ""))
                i += 2
                continue
            aus.append(c)
            i += 1
        cmd = "".join(aus)
        cmd = re.sub(r'"?(?:%comspec%|\$env:comspec\b)"?', "cmd", cmd, flags=_I)
        cmd = re.sub(_POS + r"((?:[^\s\"'&|;]*[\\/])?cmd(?:\.exe)?)(?=/[ck])", r"\1\2\3 ", cmd)
        # cmd trennt Angaben auch mit , ; und =: „rd,/s,/q,ordner“
        cmd = re.sub(_POS + r"((?:rd|rmdir|del|erase|format)\b)([,;=][^&|\n]*)",
                     lambda m: m[1] + m[2] + m[3] + re.sub(r"[,;=]", " ", m[4]), cmd)

    def kurz(m: re.Match) -> str:
        n = re.sub(r"(?i)\.(exe|cmd|bat|com)$", "", re.split(r"[\\/]", m[3])[-1])
        return m[1] + m[2] + (n if n and " " not in n else f'"{m[3]}"')
    cmd = re.sub(_POS + r'"([^"\n]+)"(?=\s|$)', kurz, cmd)
    cmd = re.sub(_POS + r"(?:[^\s\"'&|;]*[\\/])?(git|gh|npm|pnpm|yarn|format)\.(?:exe|cmd|com)\b", r"\1\2\3", cmd)
    if windows:
        cmd = re.sub(_POS + r"(rd|rmdir|del|erase|format)(\s*(?:/[a-z])+)(?=[\s\"]|$)",
                     lambda m: m[1] + m[2] + m[3] + re.sub(r"(?i)/([a-z])", r" /\1", m[4]), cmd)
    return cmd


# danach folgt der eigentliche Befehl: „if exist x rd /s /q y“, „for … do del …“, „call del …“
_DAVOR = {"if", "for", "else", "call", "do", "then", "time", "env", "xargs", "nohup", "command", "exec", "builtin", "!"}
# startet nur das Programm dahinter
_VORSATZ = {"timeout", "nice", "ionice", "stdbuf", "watch", "setsid", "busybox", "winpty"}


def _name(t: str) -> str:
    return re.sub(r"\.(exe|cmd|bat|com)$", "", re.sub(r"[\"'(@]", "", t).replace("\\", "/").rsplit("/", 1)[-1].lower())


def _programm_ab(toks: list[str]) -> list[str]:
    """Wörter ab dem eigentlichen Programm: ohne „call“, „env X=1“, „timeout 60“, „then“ …"""
    i, davor = 0, False
    while i < len(toks):
        t = toks[i]
        if _name(t) in _DAVOR | _VORSATZ:
            davor = True
        elif not (re.match(r"\w+=", t) or davor and re.match(r"-|\d+[smhd]?$", t)):
            break
        i += 1
    if i < len(toks) and davor:                      # „for f in a b do gh …“, „if exist x git …“
        for j in range(i, len(toks)):
            if _name(toks[j]) in ("git", "gh"):
                return toks[j:]
    return toks[i:]


def _weiter(toks: list[str]) -> list[str]:
    """Wörter ab dem Programm, das wirklich startet: auch hinter „timeout 5“, „X=1“, „start /b“ und „wsl -d Ubuntu --“."""
    for _ in range(8):
        name = _name(toks[0]) if toks else ""
        if name in ("start", "start-process", "saps"):        # „start "Titel" /b cmd …“: Der Titel lässt sich nicht erkennen
            ab = next((i for i, t in enumerate(toks) if i and _name(t) in _DELETE_CMDS | _KONSOLE), None)
            if ab is None:
                return toks
            toks = toks[ab:]
        elif name == "wsl":
            i = 1
            while i < len(toks) and toks[i].startswith("-"):
                i += 2 if toks[i] in ("-d", "-u", "--distribution", "--user", "--cd", "--distribution-id", "--shell-type") else 1
            if i >= len(toks):
                return toks
            toks = [re.sub(r"(?<![\w./])/mnt/([a-z])(?=/|\s|$)", r"\1:", t) for t in toks[i:]]
        elif name in _VORSATZ | _DAVOR or toks and re.match(r"\w+=", toks[0]):
            neu = _programm_ab(toks)
            if not neu or len(neu) == len(toks):
                return toks
            toks = neu
        else:
            break
    return toks


def _eingesetzt(cmd: str, windows: bool) -> list[str]:
    """Befehle in $(…) und, außer unter Windows, in Backticks. In einfachen Anführungszeichen sind beide nur Text."""
    aus, i, einfach, doppelt = [], 0, False, False
    while i < len(cmd):
        c = cmd[i]
        if c == "\\" and not einfach and not windows:
            i += 2
            continue
        if c == '"' and not einfach:
            doppelt = not doppelt
        elif c == "'" and not doppelt:
            einfach = not einfach
        elif c == "`" and not einfach and not windows:
            zu = cmd.find("`", i + 1)
            if zu < 0:
                break
            aus.append(cmd[i + 1:zu])
            i = zu
        elif not einfach and cmd.startswith("$(", i):
            tiefe, j = 1, i + 2
            while j < len(cmd) and tiefe:
                tiefe += {"(": 1, ")": -1}.get(cmd[j], 0)
                j += 1
            aus.append(cmd[i + 2:j - (not tiefe)])
            i = j - 1
        i += 1
    return [a for a in aus if a.strip() and not a.startswith("(")]


# gh-Befehle, die auf GitHub nur lesen (None: alle Unterbefehle). Alles andere wird gefragt.
_LISTE = {"list", "view", "status"}
_GH_LIEST = {"pr": _LISTE | {"diff", "checks", "checkout"}, "issue": _LISTE, "repo": _LISTE | {"clone"},
             "release": _LISTE | {"download"}, "run": _LISTE | {"watch", "download"}, "workflow": _LISTE,
             "gist": _LISTE | {"clone"}, "label": {"list"}, "cache": {"list"}, "ruleset": _LISTE | {"check"},
             "project": _LISTE | {"item-list", "field-list"}, "org": {"list"}, "secret": {"list"},
             "variable": {"list", "get"}, "auth": {"status"}, "config": {"get", "list"}, "extension": {"list", "search"},
             "alias": {"list"}, "search": None, "status": None, "help": None, "version": None, "browse": None, "completion": None}


def _git_verwirft(rest: list[str]) -> str:
    """rest: Wörter ab dem Unterbefehl, Schalter davor sind schon weg. Geht dabei ungesicherte Arbeit verloren?"""
    sub, args = rest[0].lower(), [t.rstrip(")") for t in rest[1:]]
    vor = args[:args.index("--")] if "--" in args else args

    def hat(lang: str, kurz: str = "") -> bool:          # git nimmt auch abgekürzte lange und zusammengefasste kurze Schalter
        return any(len(t) > 2 and lang.startswith(t) or kurz and re.fullmatch(rf"-[a-zA-Z]*{kurz}[a-zA-Z]*", t) for t in vor)
    alles = any(t in (".", "./", ":/", "*", ":(top)") for t in args)
    if sub == "reset" and hat("--hard"):
        return sprache.t("verwirft alle nicht gespeicherten Änderungen (git reset --hard)")
    if sub == "clean" and not hat("--dry-run") and not any(re.fullmatch(r"-[dfqxX]*n[dfnqxX]*", t) for t in vor) and "-h" not in vor and "--help" not in vor:
        return sprache.t("löscht alle nicht versionierten Dateien (git clean)")
    if sub in ("checkout", "switch") and (hat("--force", "f") or hat("--discard-changes")) or alles and (
            sub == "checkout" or sub == "restore" and (not hat("--staged", "S") or hat("--worktree", "W"))):
        return sprache.t("verwirft Änderungen an allen Dateien")
    if sub == "branch" and (hat("", "D") or hat("--delete", "d") and hat("--force", "f")):
        return sprache.t("löscht einen Zweig ohne Rückfrage")
    if sub == "update-ref" and (hat("", "d") or hat("--stdin")) or sub == "reflog" and args[:1] in (["expire"], ["delete"]) \
            or sub == "gc" and any(t.startswith("--prune=") and t != "--prune=never" for t in args):
        return sprache.t("löscht Stände aus dem Git-Verlauf")
    if sub == "remote" and args[:1] == ["set-url"]:
        return sprache.t("ändert, wohin git hochlädt")
    if sub == "config" and any(t in ("--global", "--system") for t in args):
        frei = [t for t in args if not t.startswith("-")]
        liest = any(t.startswith("--get") or t in ("-l", "--list") for t in args) or frei[:1] in (["get"], ["list"])
        if not liest and (len(frei) > 1 or any(t.startswith(("--unset", "--add", "--replace", "--edit", "--rename", "--remove")) or t == "-e" for t in args)
                          or frei[:1] == ["edit"]):
            return sprache.t("ändert Einstellungen des Rechners")
    if sub in ("rebase", "filter-branch", "filter-repo"):
        return sprache.t("schreibt die Versionsgeschichte um")
    return ""


def _nach_github(toks: list[str]) -> str:
    """Lädt „git …“ oder „gh …“ etwas hoch, ändert es etwas auf GitHub oder verwirft es Arbeit? Dann die Begründung, sonst ""."""
    toks = [re.sub(r"[\"']", "", t) for t in _programm_ab(toks)]
    name, rest = _name(toks[0]) if toks else "", toks[1:]
    if name == "git":
        while rest and rest[0].startswith("-"):
            if rest[0] == "-c" and len(rest) > 1 and rest[1].lower().startswith("alias."):
                return sprache.t("benutzt einen selbst angelegten git-Befehl")
            rest = rest[2:] if rest[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else rest[1:]
        if rest and (rest[0] in ("push", "send-pack") or rest[0] in ("lfs", "subtree") and rest[1:2] == ["push"]):
            return sprache.t("lädt Änderungen auf GitHub hoch")
        return _git_verwirft(rest) if rest else ""
    elif name == "gh":
        rest = [t.rstrip(")") for t in rest]
        teil, unter, klar = gh_befehl(rest)
        if not teil and klar:
            return ""
        if teil == "api":
            return sprache.t("verändert etwas auf GitHub") if gh_api_aendert(rest) else ""
        if teil in _GH_LIEST and (_GH_LIEST[teil] is None or klar and (unter is None or unter in _GH_LIEST[teil]
                                                                       or rest[2:] in (["--help"], ["-h"]))):
            return ""
        return sprache.t("verändert vielleicht etwas auf GitHub")
    return ""


_KONSOLE = {"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "fish", "wsl", "dash", "ksh", "ash"}
_DB_KONSOLE = {"psql", "sqlite3", "mysql", "mariadb"}          # nehmen auch Befehle für den Rechner an („\\! …“, „.shell …“)
_INTERAKTIV = {"python", "python3", "py", "node", "php", "irb", "ruby", "perl", "deno", "ipython", "bpython", "psysh"}


def nimmt_befehle(command: str, windows: bool | None = None) -> bool:
    """Wartet das Programm danach auf Befehle („bash“, „cmd /k“, „python -i“, „node“)? Dann ist jede Eingabe ein Befehl."""
    for seg in _SPLIT.split(normal(command, windows)):
        toks = _weiter(_programm_ab(_tokens(seg.strip())))
        if not toks:
            continue
        name, rest = _name(toks[0]), toks[1:]
        if name in ("wsl", "script"):                 # ohne Befehl dahinter öffnet beides eine Shell
            return True
        if name in ("docker", "podman", "docker-compose", "kubectl") and any(t in ("exec", "run") for t in rest):
            ab = next((i for i, t in enumerate(rest) if _name(t) in _KONSOLE | _INTERAKTIV | _DB_KONSOLE), None)
            if ab is not None and nimmt_befehle(" ".join(rest[ab:]), windows):
                return True
        elif name in _DB_KONSOLE:
            if not any(t in ("-c", "--command", "-e", "--execute", "-f", "--file", "--version", "--help") for t in rest):
                return True
        elif name in _KONSOLE:
            inner = _inner(name, toks) if name != "cmd" or any(t.lower()[:2] in ("/c", "/k") for t in rest) else None
            offen = any(t.lower()[:2] == "/k" or t.lower() in ("-noexit", "-noe", "-i", "-s") for t in rest)
            if offen or inner and nimmt_befehle(inner) or not inner and not any(not t.startswith(("-", "/")) for t in rest):
                return True
        elif name in _INTERAKTIV and (not any(not t.startswith("-") for t in rest) and not any(
                t in ("--version", "-V", "-v", "--help", "-h") for t in rest) or
                any(re.fullmatch(r"-[a-zA-Z]*i|-a|--interactive", t) for t in rest)):
            return True
        elif name in ("manage.py", "artisan", "console") or name in _INTERAKTIV:
            if any(t in ("shell", "shell_plus", "tinker", "psysh") for t in rest[:2]):
                return True
    return False


def _zeilen(cmd: str) -> list[str]:
    """Zeilen des Befehls; bei „python -c "…"“ zählen nur Umbrüche außerhalb der Anführungszeichen."""
    if not re.match(r"\s*(python[\d.]*|py|node)(\.exe)?\s", cmd, _I):
        return cmd.split("\n")
    if "\n" not in cmd:
        return [cmd]
    teile = re.findall(r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\n\"'])+", cmd, re.S)
    return teile if sum(map(len, teile)) + cmd.count("\n") >= len(cmd) and cmd.count('"') % 2 == 0 else [cmd]


def _was_laeuft(cmd: str, windows: bool | None = None) -> str:
    """Der Befehl ohne Suchwörter, Texte und Dateinamen, die ein Programm nur liest: „git commit -m "…"“ → „git commit -m ""“.
    Führt der Text selbst etwas aus ($(…), Backticks) oder geht er an eine Konsole weiter, bleibt er stehen."""
    windows = os.name == "nt" if windows is None else windows
    teile, out = _teile(cmd, windows), []
    namen = []
    for teil, _ in teile:
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        namen.append((_name(toks[0]) if toks else "", toks[1:]))
    # „echo … | sh“, „cat x | xargs …“, „… | ForEach-Object { iex $_ }“: Dann ist der Text selbst der Befehl
    if "|" in cmd and any(n in _KONSOLE | _INTERAKTIV | {"xargs", "iex", "invoke-expression", "at", "batch"} for n, _ in namen) \
            or re.search(r"\bxargs\b|\biex\b|\binvoke-expression\b", cmd, _I):
        return cmd
    for (teil, _), (name, rest) in zip(teile, namen):
        if re.search(r"\$\(|`|<\(", teil):
            out.append(teil)
        elif name in _NUR_TEXT or name in ("python", "python3", "py") and rest[:2] == ["-m", "pytest"] \
                or _TESTLAUF.match(teil):
            out.append(name)
        elif name == "git" and not re.search(r"alias\.|\bsubmodule\s+foreach\b|\bbisect\s+run\b|--exec\b|\s-x\s", teil, _I):
            out.append(_GIT_TEXT.sub(r"\1", _ANFUEHRUNG.sub('""', teil)))
        else:
            out.append(teil)
    return " ; ".join(out) if len(out) > 1 and "|" not in cmd else " | ".join(out)


_SUCHT = {"grep", "egrep", "fgrep", "rg", "ag", "findstr", "select-string", "sls"}
_NUR_LESEN = _NUR_TEXT | {"sort", "uniq", "git"}
_GIT_NACHRICHT = {"commit": r"-[a-zA-Z]*m|--message", "tag": r"-[a-zA-Z]*m|--message", "merge": r"-m|--message",
                  "log": r"-S|-G|--grep|--author", "show": r"-S|-G|--grep", "diff": r"-S|-G"}
_IF_DEFINED = re.compile(r"\bif\s+(?:/i\s+)?(?:not\s+)?defined\s+\w+", _I)


def _ohne_suchtext(cmd: str, windows: bool) -> str:
    """Für ASK_RULES: der Befehl ohne Suchwörter und ohne Text von Commit-Nachrichten. „grep "git push" docs“ und
    „git commit -m "… git push --force …"“ tun nicht, was dort steht. Enger als _was_laeuft: Schreibt der Befehl in eine Datei
    oder reicht er den Text an ein anderes Programm weiter („grep … | psql“), bleibt alles stehen."""
    teile = _teile(cmd, windows)
    toks = [_programm_ab(_tokens(t.strip(" \t({@"))) for t, _ in teile]
    if any(re.search(r"<<|>(?!\s*(?:&\d|nul\b|/dev/null\b|\$null\b))", m, _I) for _, m in teile) or \
            re.search(r"(?<!\|)\|(?!\|)", " ".join(m for _, m in teile) + cmd) and any(t and _name(t[0]) not in _NUR_LESEN for t in toks):
        return cmd
    out = []
    for (teil, _), t in zip(teile, toks):
        name, sub = _name(t[0]) if t else "", t[1].lower() if len(t) > 1 else ""
        if re.search(r"\$\(|`|<\(", teil):
            pass                                     # der Text führt selbst etwas aus
        elif name in _SUCHT and not any(x.startswith("--pre") for x in t):
            teil = name
        elif name == "git" and sub in _GIT_NACHRICHT:
            text = r'"[^"]*"' if windows else r'"(?:\\.|[^"\\])*"|\'[^\']*\''
            teil = re.sub(rf"(\s(?:{_GIT_NACHRICHT[sub]})(?:\s*|=))(?:{text})(?=\s|$)", r'\1""', teil)
        out.append(teil)
    return " ; ".join(out)


_EGAL = re.compile(r"[*?./\\]*")                     # Muster, die auf alles passen: „*“, „*.*“, „./*“


def find_grenzt_ein(toks: list[str]) -> bool:
    """Trifft „find … -delete“ nur Dateien mit bestimmtem Namen? Jeder Zweig hinter „-o“ muss einen nennen, „!“ zählt als alles."""
    zweig_ok = False
    for i, t in enumerate(toks[:-1]):
        if t in ("!", "-not"):
            return False
        if t in ("-o", "-or", ","):
            if not zweig_ok:
                return False
            zweig_ok = False
        elif t in ("-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex") and not _EGAL.fullmatch(toks[i + 1]) or t == "-empty":
            zweig_ok = True
    return zweig_ok or toks[-1:] == ["-empty"]


def find_loescht(toks: list[str]) -> bool:
    """Löscht „find …“ selbst, mit -delete oder mit einem Löschbefehl hinter -exec?"""
    ab = next((i for i, t in enumerate(toks) if t in ("-exec", "-execdir", "-ok", "-okdir")), None)
    return "-delete" in toks or ab is not None and any(_name(w) in _DELETE_CMDS for t in toks[ab + 1:] for w in t.split())


_STARTER = {"npx", "bunx", "pnpx"}


def _ohne_starter(toks: list[str]) -> list[str]:
    """„npx rimraf x“, „pnpm dlx rimraf x“, „npm exec -- rimraf x“ → „rimraf x“, aber nur für Löschbefehle."""
    name = _name(toks[0]) if toks else ""
    if name in _STARTER or name in ("npm", "pnpm", "yarn", "bun") and toks[1:2] and toks[1] in ("exec", "dlx", "x"):
        ab = next((i for i, t in enumerate(toks) if i and not t.startswith("-") and re.sub(r"(?<=\w)@[\w.^~]+$", "", _name(t)) in _DELETE_CMDS), None)
        if ab is not None and ab <= 4:
            return [re.sub(r"(?<=\w)@[\w.^~]+$", "", toks[ab]), *toks[ab + 1:]]
    return toks


def _mount_aussen(toks: list[str], root: Path, cwd: Path) -> bool:
    """Gibt „docker run“ einem Container einen Ordner außerhalb des Projekts? $PWD und Namen von Volumes zählen nicht."""
    def fremd(quelle: str) -> bool:
        q = quelle.strip("\"'")
        if re.match(r"(?i)\$\(pwd\)|`pwd`|\$\{?pwd\b|%cd%", q) and ".." not in q:
            return False
        return bool(re.match(r"[/~\\.$%]|[A-Za-z]:", q)) and _outside(q, root, cwd)
    for i, t in enumerate(toks):
        wert = toks[i + 1] if i + 1 < len(toks) else ""
        if t in ("-v", "--volume") or t.startswith(("--volume=", "-v=")) or re.match(r"-v[/~.$]", t):
            v = wert if t in ("-v", "--volume") else t.split("=", 1)[1] if "=" in t[:9] else t[2:]
            if fremd(re.match(r"(?:[A-Za-z]:(?=[\\/]))?[^:]*", v)[0]):
                return True
        elif t == "--mount" or t.startswith("--mount="):
            if m := re.search(r"(?:^|,)(?:src|source)=([^,]+)", wert if t == "--mount" else t[8:]):
                if fremd(m[1]):
                    return True
    return False


def _ganze_ordner(name: str, toks: list[str]) -> bool:
    """Gleicht das Programm einen Ordner ab und löscht dabei, was in der Quelle fehlt?"""
    return name == "rsync" and any(re.match(r"--del(?:ete|$)", t) for t in toks) and not any(t == "--dry-run" or re.match(r"-[a-zA-Z]*n", t) for t in toks) \
        or name == "robocopy" and any(t.lower() in ("/mir", "/purge") for t in toks) and not any(t.lower() == "/l" for t in toks)


def check(command: str, root: Path, _ort: dict | None = None, windows: bool | None = None) -> tuple[str, str]:
    """Liefert ("block" | "ask" | "ok", Begründung)."""
    roh, cmd = command.strip(), normal(command.strip(), windows)
    ort = _ort if _ort is not None else {"cwd": root}
    laeuft, laeuft_roh = _was_laeuft(cmd, windows), _was_laeuft(roh, windows)
    for rx, why in BLOCK_RULES:
        if rx.search(laeuft) or rx.search(laeuft_roh):
            return "block", sprache.t(why)
    ask, hoch = None, ""
    for inhalt in _eingesetzt(cmd, os.name == "nt" if windows is None else windows):
        lvl, why = check(inhalt, root, dict(ort), windows)
        if lvl == "block":
            return lvl, why
        if lvl == "ask":
            ask = ask or why
    for seg in (s for z in _zeilen(cmd) for s in _SPLIT.split(z)):
        toks = [t for t in ([x.lstrip("(@") if i == 0 else x for i, x in enumerate(_tokens(seg.strip(" \t({@")))]) if t]
        if not toks:
            continue

        kurz = _name
        name = kurz(toks[0])
        hoch = hoch or _nach_github(toks)
        if name == "xargs" and any(kurz(t) in _DELETE_CMDS for t in toks[1:]):
            ask = ask or sprache.t("löscht Dateien per Skript")
        if name in _DAVOR:
            ab = next((i for i, t in enumerate(toks) if kurz(t) in _DELETE_CMDS), None)
            if ab is not None:
                toks = toks[ab:]
                name = kurz(toks[0])
        toks = _ohne_starter(_weiter(toks))
        name = kurz(toks[0])
        geladen = ort.get("geladen", ())
        if geladen and (kurz(toks[0]) in geladen or name in _KONSOLE | _INTERAKTIV | {"source", "."} and any(kurz(t) in geladen for t in toks[1:])):
            ask = ask or sprache.t("startet eine Datei, die derselbe Befehl aus dem Internet lädt")
        if name in _LAEDT and any(not _LOKAL.match(a) for a in _NETZADRESSE.findall(seg)):
            ziele = [*_ziele(name, toks), *re.findall(r">\s*[\"']?([^\s\"'>|&]+)", seg),
                     *(b for a, b in zip(toks, toks[1:]) if a.lower() == "-outfile")]
            if name == "wget" or any(t == "--remote-name" or re.match(r"-[a-zA-Z]*O", t) for t in toks):
                ziele += [a.split("?")[0] for a in _NETZADRESSE.findall(seg)]
            ort["geladen"] = {*geladen, *(kurz(z) for z in ziele)}
        if name in _DELETE_CMDS and "(" not in toks[-1]:
            toks[-1] = toks[-1].rstrip(")") or "."
        if name in ("cd", "chdir", "pushd", "set-location", "sl"):
            ort["cwd"] = _cd([t.rstrip(")") for t in toks], root, ort["cwd"])
            continue
        if name in ("cmd", "powershell", "pwsh", "bash", "sh", "dash", "ksh", "ash", "zsh") and len(toks) > 1:
            inner = _inner(name, toks)
            if inner == "?":
                ask = ask or sprache.t("führt einen verschlüsselt angegebenen Befehl aus")
            elif inner:
                lvl, why = check(inner, root, ort, windows)
                if lvl == "block":
                    return lvl, why
                if lvl == "ask":
                    ask = ask or why
            continue
        for m in _CODE_DELETE.finditer(seg):      # python -c "shutil.rmtree('…')", node -e "fs.rmSync('…')"
            if _outside(m.group(2), root, ort["cwd"]):
                return "block", sprache.t("löscht Dateien außerhalb des Projektordners")
            ask = ask or sprache.t("löscht Dateien per Skript")
        if name in _DELETE_CMDS:
            if any(_outside(t, root, ort["cwd"]) for t in toks[1:]):
                return "block", sprache.t("löscht Dateien außerhalb des Projektordners")
            if _deletes_whole_project(toks, ort["cwd"]):
                ask = ask or sprache.t("löscht den ganzen Projektinhalt")
            elif _RECURSIVE.search(seg):
                ask = ask or sprache.t("löscht ganze Ordner")
            elif any(re.search(r"%%?~?\w*$", t) for t in toks[1:]) or not any(
                    not t.startswith("-") and not _WIN_SWITCH.match(t) for t in toks[1:]) and toks[1:2] not in (["--help"], ["--version"]):
                ask = ask or sprache.t("löscht Dateien per Skript")          # „for %i in (*) do del %i“, „gci | Remove-Item“
        if name == "forfiles" and any(kurz(w) in _DELETE_CMDS for t in toks[1:] for w in t.split()):
            if any(_outside(b, root, ort["cwd"]) for a, b in zip(toks, toks[1:]) if a.lower() == "/p"):
                return "block", sprache.t("löscht Dateien außerhalb des Projektordners")
            ask = ask or sprache.t("löscht Dateien per Skript")
        if _ganze_ordner(name, toks):
            ask = ask or sprache.t("löscht ganze Ordner")
        if name in ("docker", "podman") and _mount_aussen(toks, root, ort["cwd"]):
            ask = ask or sprache.t("gibt einem Container Zugriff auf Ordner außerhalb des Projekts")
        if name == "find" and find_loescht(toks):
            orte = toks[1:next((i for i, t in enumerate(toks) if i and t.startswith("-")), 1)]
            if any(_outside(t, root, ort["cwd"]) for t in orte):
                return "block", sprache.t("löscht Dateien außerhalb des Projektordners")
            if not find_grenzt_ein(toks) or "-delete" not in toks and any(re.fullmatch(r"-\w*[rR]\w*|--recursive", w) for t in toks for w in t.split()
                                                                          if not w.startswith(("-regex", "-prune", "-perm", "-or", "-print", "-user", "-group"))):
                ask = ask or sprache.t("löscht ganze Ordner")
        if name in ("move", "mv", "move-item", "copy", "cp", "copy-item", "robocopy", "xcopy") and len(toks) > 2:
            dest = [t for t in toks[1:] if not t.startswith("-") and not _WIN_SWITCH.match(t)]
            if dest and _outside(dest[-1], root, ort["cwd"]):
                ask = ask or sprache.t("schreibt Dateien außerhalb des Projektordners")
            if name in ("move", "mv", "move-item") and any(
                    _outside(t, root, ort["cwd"]) and _outside(t, Path(tempfile.gettempdir()), ort["cwd"]) for t in dest):
                ask = ask or sprache.t("verschiebt Dateien von außerhalb des Projektordners")
    ask = kills_programs(cmd) or kills_programs(roh) or ask
    if ask:
        return "ask", ask
    lesend = os.name == "nt" if windows is None else windows
    for text in {cmd, roh}:                 # GH_TOKEN zählt auch in Suchtexten, nur nicht bei „if defined GH_TOKEN“
        if _SCHLUESSEL.search(_IF_DEFINED.sub(" ", text)):
            return "ask", sprache.t("benutzt den GitHub-Schlüssel")
    fragt, fragt_roh = _ohne_suchtext(cmd, lesend), _ohne_suchtext(roh, lesend)
    for rx, why in ASK_RULES:
        if rx.search(fragt) or rx.search(fragt_roh):
            return "ask", sprache.t(why)
    for rx, why in ASK_TUN:
        if rx.search(laeuft) or rx.search(laeuft_roh):
            return "ask", sprache.t(why)
    if hoch:
        return "ask", hoch
    if _VERSTECKT.search(laeuft) or _VERSTECKT.search(laeuft_roh):
        return "ask", sprache.t("führt einen verschlüsselt angegebenen Befehl aus")
    if re.search(r"\bgit\b", laeuft, _I) and any(_GIT_STARTET.search(t) for t in (cmd, roh)):
        return "ask", sprache.t("lässt git ein anderes Programm starten")
    if _ort is None:                    # „bash -c …“ prüfen die beiden Funktionen selbst mit
        if schreibt_aussen(command, root, (tempfile.gettempdir(),), windows=windows):
            return "ask", sprache.t("schreibt Dateien außerhalb des Projektordners")
        if laedt_hoch(command, windows):
            return "ask", sprache.t("schickt Daten ins Internet")
    return "ok", ""


_PUSH_EINFACH = re.compile(r"\s*git\s+push(?:\s+(?:-u|--set-upstream|-q|--quiet|-v|--verbose|--progress))*(?:\s+origin(?:\s+([A-Za-z0-9][\w./\-]*))?)?"
                           r"(?:\s+(?:-u|--set-upstream|-q|--quiet))*(?:\s+2>&1)?\s*", _I)


def nur_hochladen(command: str, root: Path, windows: bool | None = None) -> list[str] | None:
    """Fragt check() nur deshalb, weil der Befehl einen Zweig ganz normal nach origin hochlädt? Dann die Zweige (HEAD = der
    aktuelle), sonst None. Force, Löschen, Tags, andere Ziele, Ordnerwechsel und jeder weitere heikle Teil: None."""
    windows = os.name == "nt" if windows is None else windows
    zweige, rest = [], []
    for teil, _ in _teile(command.strip(), windows):
        if m := _PUSH_EINFACH.fullmatch(teil):
            zweige.append(m[1] or "HEAD")
            continue
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        if toks and (_name(toks[0]) in _KONSOLE | {"cd", "chdir", "pushd", "popd", "set-location", "sl"} or
                     _name(toks[0]) == "git" and any(t in ("config", "remote") for t in toks[1:])):
            return None                      # anderer Ordner oder anderes Ziel
        rest.append(teil)
    if not zweige:
        return None
    ohne = command.strip()
    for teil, _ in _teile(ohne, windows):
        if _PUSH_EINFACH.fullmatch(teil):
            ohne = ohne.replace(teil, " echo ok ", 1)
    return zweige if check(ohne, root, windows=windows)[0] == "ok" else None


# ---------- Läufe ohne Zuschauer (lauf.py): was dort zusätzlich nicht geht ----------
def _teile(command: str, windows: bool) -> list[tuple[str, str]]:
    """Befehl an &&, |, ; … zerlegen → [(Text, derselbe Text mit unkenntlichem Inhalt der Anführungszeichen)]."""
    muster = r'"[^"]*"' if windows else r'"(?:\\.|[^"\\])*"|\'[^\']*\''
    maske = re.sub(muster, lambda m: m[0][0] + "x" * (len(m[0]) - 2) + m[0][0], command, flags=re.S)
    out, a = [], 0
    for m in re.finditer(r"&&|\|\||(?<!>)\||[;\n]|(?<!>)&(?!>)", maske):
        out.append((command[a:m.start()], maske[a:m.start()]))
        a = m.end()
    return [*out, (command[a:], maske[a:])]


_LAEDT = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}
_PS_SCHREIBT = {"out-file", "set-content", "add-content", "tee-object", "sc", "ac"}


def _ziele(name: str, toks: list[str]) -> list[str]:
    """Dateien, in die das Programm selbst schreibt (tee, Out-File, curl -o, wget -O)."""
    rest = toks[1:]
    if name == "tee":
        return [t for t in rest if not t.startswith("-")]
    if name in _PS_SCHREIBT:
        nach = [rest[i + 1] for i, t in enumerate(rest[:-1]) if t.lower() in ("-filepath", "-path", "-literalpath")]
        return nach or [t for t in rest if not t.startswith("-")][:1]
    if name in ("sed", "perl") and any(re.match(r"-[a-zA-Z]*i|--in-place", t) for t in rest):
        skript = {i + 1 for i, t in enumerate(rest) if re.fullmatch(r"-\w*[ef]|--expression|--file", t)}
        offen = [t for i, t in enumerate(rest) if i not in skript and not t.startswith("-")]
        return offen if skript else offen[1:]            # ohne -e ist die erste Angabe das Skript
    if name in ("tar", "bsdtar", "unzip"):
        lang = ("-d",) if name == "unzip" else ("-C", "--directory", "--cd")
        if name != "unzip" and not re.match(r"-?\w*x|--extract|--get", rest[0] if rest else ""):
            return []
        return [rest[i + 1] for i, t in enumerate(rest[:-1]) if t in lang] + [t.split("=", 1)[1] for t in rest if t.startswith("--directory=")]
    offen = [t for t in rest if not t.startswith("-")]
    if name == "dd":
        return [t[3:] for t in rest if t.startswith("of=")]
    if name in ("truncate", "chmod", "chown", "chgrp"):
        werte = {i + 1 for i, t in enumerate(rest) if t in ("-s", "--size", "-r", "--reference")}
        frei = [t for i, t in enumerate(rest) if i not in werte and not t.startswith("-")]
        # „chmod +x $DATEI“: Der Ordner ist nicht zu erkennen, das allein ist keine Frage wert
        return [t for t in (frei if name == "truncate" else frei[1:]) if not re.match(r"\$\{?(?!home\b|env:)\w", t, _I)]
    if name in ("ln", "install", "mklink"):
        nach = [rest[i + 1] for i, t in enumerate(rest[:-1]) if t in ("-t", "--target-directory")] + \
            [t.split("=", 1)[1] for t in rest if t.startswith("--target-directory=")]
        if name == "mklink":
            return [t for t in offen if not _WIN_SWITCH.match(t)][:1]
        alle = offen if any(t in ("-d", "--directory") for t in rest) and name == "install" else offen[-1:] if len(offen) > 1 else []
        return nach or alle
    if name in ("clear-content", "clc", "rename-item", "rni", "ren", "rename"):
        nach = [rest[i + 1] for i, t in enumerate(rest[:-1]) if t.lower() in ("-path", "-literalpath")]
        return nach or offen[:1]
    if name in ("curl", "wget"):
        lang = ("-o", "--output", "--output-dir") if name == "curl" else ("-O", "-P", "--output-document", "--directory-prefix")
        return [rest[i + 1] for i, t in enumerate(rest[:-1]) if t in lang] + \
            [t.split("=", 1)[1] for t in rest if "=" in t and t.split("=", 1)[0] in lang]
    return []


def schreibt_aussen(command: str, root: Path, erlaubt=(), verboten: Path | None = None, windows: bool | None = None,
                    _ort: dict | None = None) -> str | None:
    """Ziel einer Umleitung (>, >>, tee, Out-File, curl -o) außerhalb von root und von `erlaubt`, sonst None.
    `verboten` gilt auch innerhalb von `erlaubt` (der echte Projektordner bei einem Lauf in einer Kopie)."""
    windows = os.name == "nt" if windows is None else windows
    ort = _ort if _ort is not None else {"cwd": Path(root)}

    def draussen(ziel: str) -> bool:
        z = re.sub(r"[\"']", "", ziel)
        if not z or re.fullmatch(r"(?i)nul:?|con|\$null|/dev/(null|stdout|stderr|tty|fd/\d+)", z):
            return False
        z = re.sub(r"(?i)%te?mp%|\$env:te?mp\b|\$\{?tmpdir\}?", lambda m: tempfile.gettempdir(), z)
        if not _outside(z, root, ort["cwd"]):
            return False
        return bool(verboten and not _outside(z, verboten, ort["cwd"])) or all(_outside(z, Path(e), ort["cwd"]) for e in erlaubt)
    for teil, maske in _teile(normal(command, windows), windows):
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        name = _name(toks[0]) if toks else ""
        if name in ("cd", "chdir", "pushd", "set-location", "sl"):
            ort["cwd"] = _cd([t.rstrip(")") for t in toks], Path(root), ort["cwd"])
            continue
        if name in _KONSOLE and (inner := _inner(name, toks)) and inner != "?":
            if z := schreibt_aussen(inner, root, erlaubt, verboten, windows, ort):
                return z
        ziele = _ziele(name, toks)
        for m in re.finditer(r">{1,2}\|?\s*(&?)", maske):
            z = re.match(r"(?:\"[^\"]*\"|'[^']*'|[^\s<>|&;()\"'])+", teil[m.end():])
            if z and not (m[1] and re.fullmatch(r"\d+|-", z[0])):
                ziele.append(z[0])
        if z := next((z for z in ziele if draussen(z)), None):
            return z.strip("\"'")
    return None


_ANMELDEN = {"ssh", "plink", "sftp", "psftp", "scp", "pscp", "sshpass", "ssh-copy-id", "sshfs", "autossh", "mosh"}


def fern(command: str, windows: bool | None = None) -> str | None:
    """Programm, mit dem sich der Befehl selbst an einem anderen Rechner anmeldet (ssh, scp, rsync …), sonst None. git über SSH zählt nicht."""
    windows = os.name == "nt" if windows is None else windows
    for teil, _ in _teile(normal(command, windows), windows):
        toks = _weiter(_programm_ab(_tokens(teil.strip(" \t({@"))))
        if not toks:
            continue
        name, rest = _name(toks[0]), [t.rstrip(")") for t in toks[1:]]
        vorn = [_name(t) for t in _tokens(teil.strip(" \t({@"))]
        if name in _ANMELDEN and {"xargs", "parallel"} & set(vorn):
            return name                              # das Ziel kommt aus der Eingabe
        if name in ("find", "parallel") and (n := next((_name(b) for a, b in zip(toks, toks[1:]) if _name(b) in _ANMELDEN and (
                name != "find" or a in ("-exec", "-execdir", "-ok", "-okdir"))), None)):
            return n
        if name in _KONSOLE:
            inner = _inner(name, toks)
            if inner and inner != "?" and (f := fern(inner, windows)):
                return f
        elif name in ("ssh", "plink") and any(not t.startswith("-") for t in rest) or name in _ANMELDEN - {"ssh", "plink"} and rest:
            return name
        elif name == "rsync" and any(re.match(r"rsync://|[^/\\:\s-][^/\\:\s]+:", t) for t in rest):
            return name
    for inhalt in _eingesetzt(command, windows):       # „$(ssh …)“
        if f := fern(inhalt, windows):
            return f
    return None


_LOKAL = re.compile(r"(?i)^(?:\w+://)?(?:[^/@]*@)?(?:localhost|127(?:\.\d+){3}|\[::1\]|0\.0\.0\.0)(?::\d+)?(?:[/?#]|$)")
_CURL_WERT = "AbcCdDeEFhHKmoPQrtTuUwxXyYzT"          # diese Kurzschalter von curl haben einen Wert dahinter
_SENDET = re.compile(r"(?i)^--?(?:upload-file|form(?:-string|-escape)?|data(?:-\w+)?|json|post-data|post-file|body-data|body-file"
                     r"|infile|body|config)(?:$|[=:])")


# In der Adresse oder in den Angaben steckt der Inhalt einer Datei, eine Befehlsausgabe oder ein Geheimnis
_BEFEHL_DARIN = re.compile(r"\$\((?!\()|`[^`]+`")
_GEFUELLT = re.compile(r"(?:^|[\s;&])\$?(\w+)\s*=\s*[\"']?(?:\$\((?!\()|`|get-content\b|gc\b|cat\b)", _I)       # X=$(cat .env); curl …/$X
_GEHEIMNIS = re.compile(r"(?:\$\{?(?:env:)?|%)\w*(?:key|token|secret|passw|pwd_|credential)\w*", _I)


def _curl_sendet(rest: list[str]) -> bool:
    for i, t in enumerate(rest):
        nach = rest[i + 1] if i + 1 < len(rest) else ""
        if _SENDET.match(t):
            return True
        if m := re.match(r"(?i)--?(?:request|method)(?:[=:](.*))?$", t):
            if (m[1] or nach).upper() not in ("GET", "HEAD", "OPTIONS"):
                return True
        elif re.match(r"-[^-]", t):
            for j, c in enumerate(t[1:], 1):
                if c in "TFdK" or c == "X" and (t[j + 1:] or nach).upper() not in ("GET", "HEAD", "OPTIONS"):
                    return True
                if c in _CURL_WERT:
                    break
    return False


def _woerter(teil: str) -> list[str]:
    """Wörter, bei denen „$(cat .env)“ mit Leerzeichen zusammenbleibt."""
    return [w.strip("\"'") for w in re.findall(r"(?:\$\([^()]*\)|`[^`]*`|\"[^\"]*\"|'[^']*'|[^\s\"'`])+", teil)]


def laedt_hoch(command: str, windows: bool | None = None) -> str | None:
    """Schickt ein bekanntes Programm (curl, wget, scp, sftp, rsync, ftp …) Daten ins Netz? Eigener Rechner zählt nicht."""
    windows = os.name == "nt" if windows is None else windows
    gefuellt = _GEFUELLT.findall(command)
    for teil, _ in _teile(normal(command, windows), windows):
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        if not toks:
            continue
        name, rest = _name(toks[0]), [t.rstrip(")") for t in toks[1:]]
        if name in _KONSOLE:
            inner = _inner(name, toks)
            if inner and inner != "?" and (h := laedt_hoch(inner, windows)):
                return h
        elif name in ("sftp", "ftp", "tftp", "lftp", "ncftpput", "scp", "pscp", "psftp"):
            return name
        elif name in ("nc", "ncat", "netcat", "socat", "telnet") and not any(_LOKAL.match(t) for t in rest) \
                and any(not t.startswith("-") for t in rest) and not any(re.match(r"-\w*[lz]", t) for t in rest):
            return name                                  # -l wartet nur auf dem eigenen Rechner, -z prüft nur den Anschluss
        elif name == "rsync" and any("::" in t or re.match(r"rsync://|[^/\\:\s-][^/\\:\s]+:", t) for t in rest):
            return name
        elif name in ("curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"):
            adr = [t for t in rest if re.match(r"\w+://", t) or _LOKAL.match(t)]
            fremd = not (adr and all(_LOKAL.match(a) for a in adr))
            if fremd and (_BEFEHL_DARIN.search(teil) or re.search(r"\bxargs\b", teil, _I) or any(
                    re.match(r"\w+://", t) and (_GEHEIMNIS.search(t) or any(re.search(rf"\$\{{?{v}\b", t) for v in gefuellt))
                    for t in _woerter(teil))):
                return name
            if (_curl_sendet(rest) if name in ("curl", "wget") else any(
                    _SENDET.match(t) or t.lower() == "-method" and rest[i + 1:i + 2] and rest[i + 1].upper() not in ("GET", "HEAD")
                    or t.lower() == "-form" for i, t in enumerate(rest))) and fremd:
                return name
    return None


_NETZADRESSE = re.compile(r"(?:https?|ftps?|wss?|git|ssh)://[^\s\"'`)>,;]+", _I)
_ABRUFER = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod", "aria2c", "http", "https", "httpie", "xh", "lynx", "w3m", "links", "elinks",
            "bitsadmin", "start-bitstransfer", "nslookup", "dig", "host", "ping", "resolve-dnsname"}
# Hier ist eine Adresse nur Text
_ZEIGT_NUR = {"echo", "printf", "write-host", "write-output", "grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sed", "awk", "cat", "type", "test",
             "[", "[[", "set", "export", "jq"}
_GIT_NETZ = {"clone", "fetch", "pull", "push", "ls-remote", "submodule", "archive", "remote"}


def ins_netz(command: str, windows: bool | None = None) -> str | None:
    """Programm, mit dem der Befehl erkennbar eine Adresse im Netz erreicht, auch wenn es nur abruft: Schon die Adresse kann Daten hinaustragen.
    Der eigene Rechner zählt nicht. Erkannt wird es am Text, Skripte bleiben unbemerkt."""
    windows = os.name == "nt" if windows is None else windows
    for teil, _ in _teile(normal(command, windows), windows):
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        if not toks:
            continue
        name, rest = _name(toks[0]), [t.rstrip(")") for t in toks[1:]]
        if name in _KONSOLE and (inner := _inner(name, toks)) and inner != "?":
            if n := ins_netz(inner, windows):
                return n
            continue
        fremd = any(not _LOKAL.match(a) for a in _NETZADRESSE.findall(teil))
        if name in _ABRUFER:
            if fremd or any(not t.startswith("-") for t in rest) and not any(_LOKAL.match(t) for t in rest) or any(
                    re.match(r"-[a-wyzA-Z]*x|--(?:proxy|preproxy|socks\w*|connect-to|resolve)\b", t) for t in rest) or _weiterer_rechner(rest):
                return name
        elif "/dev/tcp/" in teil or "/dev/udp/" in teil:
            return name
        elif name == "git":
            if fremd and _GIT_NETZ & {t.lower() for t in rest}:
                return name
        elif name == "gh":
            if fremd and rest and gh_befehl(rest)[0] == "api":
                return name
        elif fremd and name not in _ZEIGT_NUR:
            return name
    for inhalt in _eingesetzt(command, windows):
        if n := ins_netz(inhalt, windows):
            return n
    return None


def _weiterer_rechner(rest: list[str]) -> bool:
    """„curl localhost:3000 example.org/x“: noch eine Adresse ohne https:// davor? Werte von Schaltern („-o a.json“) zählen nicht."""
    for davor, t in zip(["", *rest], rest):
        wert = davor.startswith("--") or re.fullmatch(r"-\w+", davor) and davor[-1] in _CURL_WERT
        if not wert and not _LOKAL.match(t) and re.match(r"[\w-]+(?:\.[\w-]+)+(?:[:/?].*)?$", t):
            return True
    return False


def liest_von_github(command: str, windows: bool | None = None) -> bool:
    """Holt der Befehl mit gh Texte, die Fremde schreiben können (Issues, Pull-Requests, Kommentare, Suche)?"""
    windows = os.name == "nt" if windows is None else windows
    for teil, _ in _teile(normal(command, windows), windows):
        toks = _programm_ab(_tokens(teil.strip(" \t({@")))
        if not toks:
            continue
        name = _name(toks[0])
        if name in _KONSOLE and (inner := _inner(name, toks)) and inner != "?" and liest_von_github(inner, windows):
            return True
        if name == "gh":
            gruppe, unter, _klar = gh_befehl([t.rstrip(")") for t in toks[1:]])
            if gruppe in ("api", "search", "status") or gruppe in ("pr", "issue") and unter in (None, "view", "list", "status", "diff") \
                    or gruppe in ("gist", "release", "repo", "project") and unter in ("view", "item-list"):
                return True
    return any(liest_von_github(x, windows) for x in _eingesetzt(command, windows))
