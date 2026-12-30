"""Eingespielte Migrationen schützen: Eine Datei, die schon im Hauptzweig steht, lief womöglich längst auf einer echten Datenbank. Eine
Änderung daran käme dort nie an, oder das Einspielen bräche wegen der Prüfsumme ab.

Erkannt wird sie am Ordner und an der Nummer oder Zeit im Namen. Aufgehalten wird je Datei einmal: Will der Nutzer es so, geht es weiter."""
from __future__ import annotations

import re
from pathlib import Path

from . import gitchat, sprache
from .github import default_branch

_NUMMER = r"[Vv]?\d{3,}[\w.-]*"
_PFAD = re.compile(rf"(?:^|/)(?:migrations?|migrate)/(?:[^/]+/)*?(?:{_NUMMER}\.(?:sql|php|py|rb|js|ts|cs)|{_NUMMER}/[\w.-]+\.sql|V\d+[\w.]*__[^/]+\.sql)$")
RAT = "Write a new migration with the next number instead."


def ist_migration(rel: str) -> bool:
    return bool(_PFAD.search(rel.replace("\\", "/")))


def _haupt(root) -> str:
    """Der Stand, der als ausgeliefert gilt: der Hauptzweig auf GitHub, sonst der lokale."""
    name = default_branch(Path(root))
    for ref in (f"origin/{name}" if name else "", "main", "master"):
        if ref and gitchat.git(root, "rev-parse", "--verify", "-q", ref + "^{commit}", check=False).strip():
            return ref
    return ""


def vor_aenderung(root, rel: str, gemahnt: set[str]) -> tuple[str, str] | None:
    """(Text fürs Modell, Kurztext), wenn diese Datei schon im Hauptzweig steht; je Datei nur einmal."""
    if rel in gemahnt or not ist_migration(rel):
        return None
    try:
        ref = _haupt(root) if gitchat.is_repo(root) else ""
        if not ref or not gitchat.git(root, "ls-tree", "--name-only", ref, "--", f"./{rel}", check=False).strip():
            return None
    except (gitchat.GitError, OSError):
        return None
    gemahnt.add(rel)
    return (f"Not changed: {rel} is a migration that is already in {ref}. It may have run on real databases, and they would never get this "
            f"change. {RAT} Only if the user explicitly wants this file itself changed, call the tool again.",
            sprache.t("Migration ist schon im Hauptzweig – neue Datei statt Änderung"))


def geaendert(root, basis: str) -> list[str]:
    """Migrationen, die dieser Zweig gegenüber dem Hauptzweig ändert, löscht oder umbenennt."""
    teile = gitchat.git(root, "diff", "--no-renames", "--diff-filter=MD", "--name-only", "-z", basis, "HEAD", check=False).split("\0")
    return [p for p in teile if p and ist_migration(p)]
