"""G1: Regressionen über den Git-Verlauf finden.

Sagt der Auftrag „seit dem letzten Stand / seit dem Update / ging vorher“ und hat das Projekt
Git, bekommt das Modell die letzten Commits und ihre Änderungen gleich mitgegeben. Ein kleines
Modell kommt sonst selten auf die Idee, im Verlauf nachzusehen – und eine einzelne geänderte
Zeile in einem großen Projekt findet es ohne diesen Hinweis kaum.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .fremdtext import zaun

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_WANTS = re.compile(
    r"seit\s+(dem|der|den)\s+(letzten|neuen|jüngsten|vorigen|letzte[nm]?)?\s*"
    r"(stand|update|aktualisierung|version|commit|änderung(en)?|release|merge|push)\b|"
    r"seit\s+gestern|seit\s+kurzem|"
    r"(hat|ging|lief|funktionierte)\s+(vorher|früher|gestern|bisher)|"
    r"(vorher|früher|bisher)\s+(ging|lief|funktionierte|war\s+es\s+richtig)|"
    r"nicht\s+mehr\s+(richtig|so\s+wie\s+vorher)|"
    r"\b(regression|since\s+the\s+(last|latest)\s+(update|version|commit|release)|"
    r"used\s+to\s+work|worked\s+before|stopped\s+working|no\s+longer\s+works)\b",
    re.I)

MAX_DIFF = 6000          # Zeichen Diff – genug für ein paar Änderungen, ohne das Gedächtnis zu füllen
MAX_COMMITS = 3          # so viele Commits zurück wird der Unterschied gezeigt


def wants_history(text: str) -> bool:
    return bool(_WANTS.search(text or ""))


def _git(root: Path, *args: str, timeout: int = 30) -> str | None:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat", LC_ALL="C.UTF-8")
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(k, None)
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=false", "-c", f"safe.directory={Path(root).resolve().as_posix()}",
                            "--no-pager", *args], cwd=str(root), env=env, capture_output=True,
                           timeout=timeout, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    return r.stdout.decode("utf-8", "replace")


def context_block(root: Path, text: str) -> tuple[str, dict | None]:
    """Text für das Modell und eine kurze Info für die Oberfläche; leer, wenn nichts passt."""
    root = Path(root)
    if not wants_history(text) or not (root / ".git").exists():
        return "", None
    count = (_git(root, "rev-list", "--count", "HEAD") or "").strip()
    if not count.isdigit() or int(count) == 0:
        return "", None
    n = min(MAX_COMMITS, int(count) - 1)
    log = (_git(root, "log", f"-n{max(n, 1) + 2}", "--date=short", "--format=%h %ad %s") or "").strip()
    parts = ["\n\n[The user says something worked before. This project has Git; here are the latest commits"]
    parts.append(" (newest first):\n" + log)
    diff = ""
    if n > 0:
        diff = _git(root, "diff", "--no-color", "--unified=3", f"HEAD~{n}", "HEAD", "--", ".") or ""
    dirty = _git(root, "diff", "--no-color", "--unified=3", "HEAD", "--", ".") or ""
    files: list[str] = []
    for d in (diff, dirty):
        files += re.findall(r"^\+\+\+ b/(.+)$", d, re.M)
    if diff.strip():
        cut = diff if len(diff) <= MAX_DIFF else diff[:MAX_DIFF] + "\n… (gekürzt)"
        parts.append(f"\n\nChanges in the last {n} commit(s) (git diff HEAD~{n} HEAD):\n{zaun(cut)}diff\n{cut.rstrip()}\n{zaun(cut)}")
    if dirty.strip():
        cut = dirty if len(dirty) <= MAX_DIFF // 2 else dirty[:MAX_DIFF // 2] + "\n… (gekürzt)"
        parts.append(f"\n\nNot yet committed changes (git diff HEAD):\n{zaun(cut)}diff\n{cut.rstrip()}\n{zaun(cut)}")
    new = [f for f in (_git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
           if f.strip() and not re.search(r"selbsttest|selftest", f, re.I)]
    if new:
        # neue Dateien zeigt git diff nicht – ohne sie fehlt in „Was habe ich geändert?“ die Hälfte
        parts.append("\n\nNew files, not yet in Git: " + ", ".join(new[:30])
                     + (f" and {len(new) - 30} more" if len(new) > 30 else "")
                     + " (read them or use git_diff to see their content).")
        files += new[:30]
    if not diff.strip() and not dirty.strip() and not new:
        parts.append("\n(No earlier commit to compare with.)")
    parts.append("\nA recent change is the most likely cause. Check these changed lines first; "
                 "you can run git log -p or git diff yourself for more.]")
    info = {"commits": log.count("\n") + 1 if log else 0, "files": sorted(set(files))[:12]}
    return "".join(parts), info


def build_history(dest: Path, task: dict) -> bool:
    """Prüfaufgabe: Startstand als Git-Verlauf anlegen – erst der richtige Stand, dann der fehlerhafte
    Commit mit der Nachricht aus „verlauf“. Ohne Git (oder wenn ein Eingriff nicht passt) bleibt das
    Projekt ohne Verlauf; die Aufgabe ist dann nur schwerer, nicht kaputt."""
    hist = task.get("verlauf")
    edits = task.get("eingriff") or []
    if not hist or not edits:
        return False
    dest = Path(dest)
    ident = ["-c", "user.name=Entwickler", "-c", "user.email=entwickler@example.invalid", "-c", "commit.gpgsign=false"]
    if _git(dest, "init", "-q") is None:
        return False
    faulty: dict[Path, bytes] = {}
    for e in edits:
        f = dest / e["datei"]
        data = faulty.get(f, f.read_bytes() if f.is_file() else b"")
        faulty.setdefault(f, data)
        neu, alt = e["neu"].encode("utf-8"), e["alt"].encode("utf-8")
        cur = f.read_bytes()
        if cur.count(neu) != 1:
            for g, d in faulty.items():
                g.write_bytes(d)
            _rm_git(dest)
            return False
        f.write_bytes(cur.replace(neu, alt))
    first = str(hist.get("vorher") or "Stand vor dem Update")
    ok = (_git(dest, "add", "-A", timeout=300) is not None
          and _git(dest, *ident, "commit", "-q", "-m", first, timeout=300) is not None)
    for f, data in faulty.items():
        f.write_bytes(data)
    ok = ok and (_git(dest, "add", "-A", timeout=300) is not None
                 and _git(dest, *ident, "commit", "-q", "-m", str(hist.get("nachricht") or "Update"),
                          timeout=300) is not None)
    if not ok:
        _rm_git(dest)
    return ok


def _rm_git(dest: Path):
    import shutil
    shutil.rmtree(Path(dest) / ".git", ignore_errors=True)
