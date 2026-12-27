"""Sichtbarer Hinweis unter eingereichter Arbeit: mit welchem Programm und welchem KI-Modell sie entstanden ist.

Commit-Nachrichten bekommen eine Zeile „Assisted-by: AI Code Assistant (Modell) Adresse“ in der Form, die git als Trailer
kennt; Beschreibungen von Pull-Requests einen Satz mit Link. Abschaltbar in den Einstellungen (Schalter „herkunft“).

Damit das richtige Modell dasteht, auch wenn es zwischendurch gewechselt wurde, merkt sich die App je Projekt, welches
Modell welche noch nicht committete Datei geändert hat. Was der Nutzer ohne die App ändert oder committet, bleibt unberührt."""
from __future__ import annotations

import json
import re
import subprocess
import threading
from pathlib import Path

from . import gitchat, gitsicher, sprache
from .config import data_dir, privat_schreiben

NAME = "AI Code Assistant"
REPO = "https://github.com/Exc3pt10n/ai-code-assistant"
_ZEILE = re.compile(rf"^Assisted-by: {NAME}(?: \(([^()\n]*)\))? {re.escape(REPO)}\s*$", re.M)
_TRAILER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*: \S.*|\s+\S.*")
_LOCK = threading.RLock()
MAX_PROJEKTE, MAX_DATEIEN = 40, 2000


def an(settings) -> bool:
    return settings.get("herkunft", True) is not False


# ---------------------------------------------------------------- Text
def _sauber(modelle) -> list[str]:
    """Modellnamen ohne Zeichen, die in einer Befehlszeile oder in Markdown etwas bedeuten; ohne Doppelte."""
    out = []
    for m in modelle or ():
        m = re.sub(r"[^\w.:/@+-]", "", str(m or ""))[:100]
        if m and m not in out:
            out.append(m)
    return out[:5]


def zeile(modelle) -> str:
    namen = ", ".join(_sauber(modelle))
    return f"Assisted-by: {NAME}{f' ({namen})' if namen else ''} {REPO}"


def unter_commit(text: str, modelle) -> str:
    """Hinweis als letzte Zeile. Stehen am Ende schon Trailer (Signed-off-by …), gehört er in denselben Absatz."""
    text = str(text or "").rstrip()
    if REPO in text:
        return text
    absatz = text.split("\n\n")[-1] if "\n\n" in text else ""
    zeilen = absatz.strip("\n").splitlines()
    dran = bool(zeilen) and not zeilen[0][:1].isspace() and all(_TRAILER.fullmatch(z) for z in zeilen)
    return f"{text}{chr(10) if dran else chr(10) * 2}{zeile(modelle)}"


def unter_pr(text: str, modelle) -> str:
    text = str(text or "").rstrip()
    if REPO in text:
        return text
    namen = [f"`{m}`" for m in _sauber(modelle)]
    link = f"[{NAME}]({REPO})"
    satz = (sprache.t("Erstellt mit {0}", link) if not namen else
            sprache.t("Erstellt mit {0}, KI-Modell: {1}", link, namen[0]) if len(namen) == 1 else
            sprache.t("Erstellt mit {0}, KI-Modelle: {1}", link, ", ".join(namen)))
    return f"{text}\n\n---\n{satz}" if text else satz


def aus_commits(root: Path, base: str) -> list[list[str]]:
    """Modelle aus den Hinweisen der Commits, die nicht im Hauptzweig sind: eine Liste je Commit mit Hinweis."""
    for ref in (f"origin/{base}", base):
        if gitchat.git(root, "rev-parse", "--verify", "-q", ref, check=False).strip():
            out = gitchat.git(root, "log", "--reverse", "--format=%B%x00", "-200", f"{ref}..HEAD", check=False)
            return [[x.strip() for x in (m.group(1) or "").split(",") if x.strip()]
                    for t in out.split("\0") for m in _ZEILE.finditer(t)]
    return []


# ---------------------------------------------------------------- wer hat was geändert
def _datei() -> Path:
    return data_dir() / "herkunft.json"


def _lesen() -> dict:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _kopf(root: Path) -> str:
    if not (Path(root) / ".git").exists():
        return ""
    return gitchat.git(root, "rev-parse", "--verify", "-q", "HEAD", check=False).strip()


def _offen(root: Path, eintrag: dict) -> dict[str, list[str]]:
    """Gemerkte Dateien ohne die, die seitdem jemand committet hat (die App, das Modell oder der Nutzer selbst)."""
    dateien, alt, neu = dict(eintrag.get("dateien") or {}), eintrag.get("kopf") or "", _kopf(root)
    if alt == neu or not dateien:
        return dateien
    if not alt:                                    # damals noch kein Commit: Was es im ersten gibt, ist erledigt
        weg = gitchat.git(root, "ls-tree", "-r", "-z", "--name-only", neu)
    else:
        weg = gitchat.git(root, "diff", "--name-only", "--no-renames", "--relative", "-z", alt, neu)
    weg = set(weg.split("\0"))
    return {f: m for f, m in dateien.items() if f not in weg}


def merken(root: Path, dateien: dict[str, list[str]]) -> None:
    """Nach einem Auftrag: {Datei: Modelle}. Schon Committetes fällt heraus."""
    root = Path(root)
    try:
        with _LOCK:
            alle = _lesen()
            stand = _sicher_offen(root, alle.pop(str(root), None) or {})
            for f, modelle in dateien.items():
                stand[f] = _sauber([*stand.get(f, []), *modelle])
            if stand and (root / ".git").exists():
                geaendert = {p for _c, p in gitchat.changed_files(root)}
                stand = {f: m for f, m in stand.items() if f in geaendert}
            if stand:
                alle[str(root)] = {"kopf": _kopf(root), "dateien": dict(list(stand.items())[-MAX_DATEIEN:])}
            privat_schreiben(_datei(), json.dumps(dict(list(alle.items())[-MAX_PROJEKTE:]), ensure_ascii=False))
    except (OSError, subprocess.SubprocessError, gitchat.GitError):
        pass                                       # nur ein Hinweis: daran scheitert kein Auftrag


def _sicher_offen(root: Path, eintrag: dict) -> dict[str, list[str]]:
    try:
        return _offen(root, eintrag)
    except (OSError, subprocess.SubprocessError, gitchat.GitError):
        return {}                                  # alter Stand nicht mehr da: lieber nichts behaupten


def modelle(root: Path, dateien=None) -> list[str]:
    """Modelle, die an diesen noch nicht committeten Dateien gearbeitet haben (None: an allen)."""
    with _LOCK:
        eintrag = _lesen().get(str(Path(root))) or {}
    offen = _sicher_offen(Path(root), eintrag)
    return _sauber(m for f in (offen if dateien is None else dateien) for m in offen.get(f, []))


# ---------------------------------------------------------------- Befehle, die das Modell selbst eintippt
_COMMIT = re.compile(r"(?:^|(?<=[\s;&|(]))(?:git|git\.exe)((?:\s+(?:-C|-c|--git-dir|--work-tree)[\s=]+(?:\"[^\"]*\"|'[^']*'|[^\s;&|]+)"
                     r"|\s+--?[\w-]+(?:=\S+)?)*)\s+commit(?=\s|$)", re.I)
_PR = re.compile(r"(?:^|(?<=[\s;&|(]))gh(?:\.exe)?\s+pr\s+(?:create|new)(?=\s|$)", re.I)
_version: list[bool] = []


def _frei(command: str, stelle: int) -> bool:
    """Steht diese Stelle außerhalb von Anführungszeichen? Darin wäre es nur Text oder der Befehl einer anderen Shell."""
    offen, i = "", 0
    while i < stelle:
        c = command[i]
        if offen:
            if c == "\\" and offen == '"':
                i += 1
            elif c == offen:
                offen = ""
        elif c == "\\":
            i += 1
        elif c in "\"'":
            offen = c
        i += 1
    return not offen


def _kennt_trailer() -> bool:
    """„git commit --trailer“ gibt es seit git 2.32."""
    if not _version:
        try:
            r = subprocess.run([gitsicher.finden("git") or "git", "--version"], capture_output=True, text=True, timeout=20,
                               creationflags=gitsicher.NO_WINDOW)
            m = re.search(r"(\d+)\.(\d+)", r.stdout)
            _version.append(bool(m) and (int(m[1]), int(m[2])) >= (2, 32))
        except (OSError, subprocess.SubprocessError):
            return False
    return _version[0]


def befehl(command: str, wer) -> str:
    """wer: () → Modelle, erst gefragt, wenn wirklich ein Commit dasteht.
    „git commit …“ um den Hinweis ergänzt. Alles, was nicht eindeutig ein Commit ist, bleibt, wie es ist."""
    if "commit" not in command or REPO in command:
        return command
    text = command.find("<<")                      # danach folgt bei „<<EOF“ nur noch Text
    stellen = [m.end() for m in _COMMIT.finditer(command)
               if (text < 0 or m.start() < text) and _frei(command, m.start())]
    if not stellen or not _kennt_trailer():
        return command
    hinweis = zeile(wer())
    for ende in reversed(stellen):
        command = f'{command[:ende]} --trailer "{hinweis}"{command[ende:]}'
    return command


def pr_befehl(command: str) -> bool:
    return any(_frei(command, m.start()) for m in _PR.finditer(command))
