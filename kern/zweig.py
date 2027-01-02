"""Sprint 19, G1 + G2: ein eigener Git-Zweig je Aufgabe und Aufräumen nach dem Zusammenführen.

G1: Kurz vor der ersten Dateiänderung auf dem Hauptzweig entsteht `ai/<name>` (siehe zweigname.py). Der Hauptzweig bleibt unverändert.
Nur in Projekten mit Hauptzweig auf GitHub (origin) – ohne Pull-Request gäbe es keinen Weg zurück auf den Hauptzweig.
G2: Gelöscht wird ein Zweig nur, wenn GitHub den Pull-Request als zusammengeführt meldet und lokal nichts liegt,
was nicht Teil davon war. Hochgeladen wird hier nie etwas."""
from __future__ import annotations

import re
from pathlib import Path

from . import gitchat, herkunft, sprache, warteschlange, zweigname
from .gitchat import GitError, git
from .github import default_branch, entmerken, nie_hochladen

PREFIX = "ai/"
# „direkt auf main“, „ohne eigenen Zweig“: der Nutzer will ausdrücklich keinen Zweig
NO_BRANCH = re.compile(r"\b(direkt (auf|in) (dem |den )?(main|master|haupt(zweig|branch))|"
                       r"ohne (einen )?(eigenen |neuen )?(git-?)?(zweig|branch))\b", re.I)


def _exists(root: Path, ref: str) -> bool:
    return bool(git(root, "rev-parse", "--verify", "-q", ref, check=False).strip())


def _real(files) -> set[str]:
    """Ohne Selbsttest-Dateien und Erzeugtes (__pycache__, node_modules …)."""
    return {p for p in files if not gitchat.is_helper(p) and not gitchat._ARTIFACT.search(p)}


def changed(root: Path) -> set[str]:
    return _real(p for _c, p in gitchat.changed_files(root))


def base_if_on_main(root: Path) -> str | None:
    """Name des Hauptzweigs, wenn er gerade ausgecheckt ist und ein eigener Zweig sinnvoll ist – sonst None."""
    root = Path(root)
    if not (root / ".git").exists():
        return None
    try:
        base = default_branch(root)
        if not base or git(root, "branch", "--show-current", timeout=10).strip() != base:
            return None
        return None if not _exists(root, "HEAD") or _exists(root, "MERGE_HEAD") else base
    except GitError:
        return None


def start(root: Path, text: str) -> str:
    """Zweig `ai/…` vom jetzigen Stand anlegen; offene Änderungen kommen mit. Dateien ändern sich dabei nicht."""
    name = PREFIX + zweigname.neu(text, lambda n: _exists(root, f"refs/heads/{PREFIX}{n}")
                                  or _exists(root, f"refs/remotes/origin/{PREFIX}{n}"))
    git(root, "switch", "-q", "-c", name)
    return name


def drop_if_unused(root: Path, base: str, branch: str, before: set[str]) -> bool:
    """Am Ende eines Auftrags: Zweig ohne jede Änderung wieder entfernen."""
    if before or changed(root) or git(root, "branch", "--show-current").strip() != branch \
            or git(root, "rev-parse", "HEAD") != git(root, "rev-parse", f"refs/heads/{base}"):
        return False
    git(root, "switch", "-q", base)
    git(root, "branch", "-q", "-d", branch)
    return True


def _tracked_open(root: Path) -> bool:
    return bool(git(root, "status", "--porcelain", "--untracked-files=no").strip())


def leave(root: Path, message: str = "", modelle=None) -> dict:
    """„Neu vom Hauptzweig“: offene Änderungen auf dem Aufgaben-Zweig als Commit sichern (nur lokal), dann zum
    Hauptzweig. Ein leerer Zweig verschwindet, einer mit Inhalt bleibt liegen."""
    root = Path(root)
    base, branch = default_branch(root), git(root, "branch", "--show-current").strip()
    if not base or not branch.startswith(PREFIX):
        raise GitError(sprache.t("Das geht nur auf einem Zweig, den AI Code Assistant angelegt hat."))
    if not _exists(root, f"refs/heads/{base}"):
        raise GitError(sprache.t("Den Hauptzweig {0} gibt es auf diesem PC nicht.", base))
    entmerken(root, lambda args: git(root, *args))      # sonst nähme der Commit mit, was schon vorgemerkt war
    alle = changed(root)
    files = sorted(alle - set(nie_hochladen(root, alle)))
    if files:
        who = [] if git(root, "config", "user.email", check=False).strip() else [
            "-c", f"user.name={warteschlange.FALLBACK_NAME}", "-c", f"user.email={warteschlange.FALLBACK_MAIL}"]
        git(root, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
            inp=_nul(":(literal)" + f for f in gitchat.addable(root, files)))
        message = message or sprache.t("Zwischenstand von {0}", branch)
        if modelle and (wer := modelle(files)):         # Hinweis auf App und KI-Modell, nur wenn ein Modell beteiligt war
            message = herkunft.unter_commit(message, wer)
        git(root, *who, "commit", "-q", "--no-verify", "-m", message)
    if _tracked_open(root):
        raise GitError(sprache.t("Es gibt noch offene Änderungen, die nicht gesichert werden konnten (z. B. Dateien mit "
                       "Zugangsdaten). Bitte zuerst hochladen oder rückgängig machen."))
    git(root, "switch", "-q", base)
    empty = not git(root, "log", "--format=%h", "-1", f"{base}..{branch}").strip()
    if empty:
        git(root, "branch", "-q", "-D", branch)
    return {"base": base, "branch": branch, "saved": len(files), "deleted": empty}


def _nul(items) -> bytes:
    return "\0".join(items).encode("utf-8")


def erledigt(root: Path, pr: dict) -> bool:
    """Steckt alles, was auf dem geöffneten Zweig committet ist, im zusammengeführten Pull-Request?"""
    head, sha = git(root, "rev-parse", "HEAD").strip(), str(pr.get("sha") or "")
    return head == sha or bool(re.fullmatch(r"[0-9a-f]{40,64}", sha) and _exists(root, sha + "^{commit}")
                               and git(root, "merge-base", head, sha, check=False).strip() == head)


def cleanup(root: Path, branch: str, pr: dict, pull) -> dict:
    """Nach dem Zusammenführen: Hauptzweig holen und den erledigten Zweig löschen. pr: {number, sha, base}."""
    root = Path(root)
    base = default_branch(root)
    if not base or branch == base or git(root, "branch", "--show-current").strip() != branch:
        raise GitError(sprache.t("Dieser Zweig ist gerade nicht geöffnet."))
    if pr.get("base") != base:
        raise GitError(sprache.t("Der Pull-Request wurde nicht in {0} zusammengeführt. Der Zweig bleibt erhalten.", base))
    if changed(root) or _tracked_open(root):
        raise GitError(sprache.t("Es gibt noch offene Änderungen auf diesem Zweig. Bitte zuerst hochladen oder rückgängig machen."))
    if not erledigt(root, pr):
        raise GitError(sprache.t("Auf diesem Zweig liegen Commits, die nicht Teil des zusammengeführten Pull-Requests sind. "
                       "Der Zweig bleibt erhalten."))
    git(root, "switch", "-q", base)
    pull()                                             # scheitert das Holen, bleibt der alte Zweig liegen
    git(root, "branch", "-q", "-D", branch)
    return {"base": base, "branch": branch}
