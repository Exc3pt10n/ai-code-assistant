"""Git im Chat (Sprint 15, C1): Status, Unterschiede, Verlauf, Commit, Zweig – lokal, ohne Netz.

Pull-Requests laufen über github.GitHub (Anmeldung, Prüfung auf Zugangsdaten). Alles hier ruft git mit einer
festen Argumentliste auf (keine Shell), damit Nachrichten und Dateinamen nichts ausführen können."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import gitsicher, sperre, sprache
from .project import netzpfad

_BASE = ["-c", "core.quotepath=false", "-c", "color.ui=false", "-c", "core.pager=cat"]
_SELFTEST = re.compile(r"(^|/)(\.selbsttest(_sql)?(/|$)|[^/]*(selbsttest|selftest)[^/]*$)", re.I)
# Erzeugtes, das ohne .gitignore sonst mit in den Commit rutscht (gesehen 18.12.2026: __pycache__/*.pyc)
_ARTIFACT = re.compile(r"(^|/)(__pycache__|node_modules|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.aicode|"
                       r"bin|obj|dist|build|\.vs|\.idea|coverage|htmlcov)(/|$)|\.(pyc|pyo|class|o|obj|exe|dll|pdb|"
                       r"log|tmp|cache|whl|vsix)$|-\d+\.\d+\.\d+[\w.+-]*\.tgz$|(^|/)(\.DS_Store|Thumbs\.db|\.coverage)$", re.I)
BRANCH_RE = re.compile(r"[A-Za-z0-9][\w./-]{0,99}")


class GitError(Exception):
    pass


def git(root: Path, *args: str, timeout: int = 60, check: bool = True, inp: bytes | None = None,
        hooks: bool = False) -> str:
    try:
        r = gitsicher.run([*_BASE, *args], root, input=inp, timeout=timeout, hooks=hooks)
    except FileNotFoundError:
        raise GitError(sprache.t("Git ist nicht installiert.")) from None
    except subprocess.TimeoutExpired:
        raise GitError(sprache.t("git {0} hat zu lange gedauert.", args[0])) from None
    out = r.stdout.decode("utf-8", errors="replace")
    if check and r.gesperrt:
        raise GitError(r.stderr.decode("utf-8"))
    if check and r.returncode != 0:
        err = (r.stderr.decode("utf-8", errors="replace") or out).strip()
        raise GitError(f"git {args[0]}: {err[-600:]}")
    return out


def is_repo(root: Path) -> bool:
    if not gitsicher.verfuegbar():
        return False
    try:
        return git(root, "rev-parse", "--is-inside-work-tree", timeout=10).strip() == "true"
    except GitError:
        return False


def has_commits(root: Path) -> bool:
    return bool(git(root, "rev-parse", "--verify", "-q", "HEAD", check=False).strip())


def _pfad(root: Path, path: str) -> list[str]:
    if path and netzpfad(path, root):                # git sähe sonst dort nach, bevor es ablehnt
        raise GitError(sprache.t("Der Pfad liegt außerhalb des Projekts."))
    return ["--", path] if path else []


def branch(root: Path) -> str:
    return git(root, "branch", "--show-current").strip() or sprache.t("(kein Zweig)")


def is_helper(rel: str) -> bool:
    """Hilfsdateien des Selbsttests gehören nie in einen Commit."""
    return bool(_SELFTEST.search(rel.replace("\\", "/")))


def changed_files(root: Path) -> list[tuple[str, str]]:
    """(Kennung, Pfad) aller geänderten, neuen und gelöschten Dateien, wie git status --porcelain."""
    out = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    items, parts, i = [], out.split("\0"), 0
    while i < len(parts):
        p = parts[i]
        i += 1
        if len(p) < 4:
            continue
        code, path = p[:2], p[3:]
        items.append((code, path))
        if "R" in code or "C" in code:           # danach folgt der alte Name
            if "R" in code and i < len(parts):   # umbenannt heißt auch: den alten gibt es nicht mehr
                items.append(("D ", parts[i]))
            i += 1
    return items


def status(root: Path) -> str:
    """Text fürs Modell: Zweig, Abstand zu GitHub, geänderte Dateien mit +/- Zeilen."""
    lines = [l for l in git(root, "status", "--short", "--branch", "--untracked-files=all").splitlines()]
    head = lines[0][3:] if lines and lines[0].startswith("## ") else branch(root)
    files = [l for l in lines[1:] if l.strip()]
    stat = {}
    if has_commits(root):
        for l in git(root, "diff", "--numstat", "HEAD").splitlines():
            a, d, f = (l.split("\t", 2) + ["", ""])[:3]
            stat[f] = f"+{a} -{d}" if a != "-" else sprache.t("binär")
    out = [f"Branch: {head}"]
    if not files:
        out.append("Working tree clean – nothing to commit.")
    else:
        out.append(f"{len(files)} changed file(s) (XY: M modified, A added, D deleted, ?? new/untracked):")
        for l in files[:200]:
            path = l[3:].split(" -> ")[-1]
            note = " (self-test helper, never committed)" if is_helper(path) else ""
            out.append(f"  {l[:2]} {l[3:]}  {stat.get(path, '')}{note}".rstrip())
        if len(files) > 200:
            out.append(f"  … {len(files) - 200} more")
    return "\n".join(out)


def diff(root: Path, path: str = "", staged: bool = False, ref: str = "", limit: int = 12000,
         part: int = 1) -> str:
    """Unterschiede, in Teilen zu höchstens `limit` Zeichen (an Zeilengrenzen), damit auch ein großer Umbau ganz
    lesbar ist. Gesehen 22.12.2026: Beim Review war der Rest von main.js nicht abrufbar."""
    args = ["diff", "--no-ext-diff", "-U3"]
    if ref:
        if not re.fullmatch(r"[\w./~^@{}-]+", ref) or ref.startswith(("-", "/")):
            raise GitError(sprache.t("Ungültige Angabe für ref."))
        args.append(ref)
    elif staged:
        args.append("--cached")
    elif has_commits(root):
        args.append("HEAD")
    if path and sperre.gesperrt(root, path):
        raise GitError(sperre.meldung())
    pfad = _pfad(root, path)
    oben = Path(git(root, "rev-parse", "--show-toplevel").strip() or root)      # von dort aus nennt git die Namen
    namen = [f for f in git(root, *args, "--name-only", "--no-renames", "-z", *pfad).split("\0") if f]
    offen = set(sperre.ohne(oben, namen))
    zu = {o.relative_to(oben).as_posix() for f in namen if f not in offen and (o := sperre.ordner_von(oben / f))}
    out = git(root, *args, *(pfad or ["--"]), *(":(top,exclude,literal)" + o for o in sorted(zu)))
    if not ref and not staged:
        # neue, noch nicht vorgemerkte Dateien zeigt git diff nicht – kurz anhängen
        new = [p for c, p in changed_files(root) if c == "??" and not is_helper(p) and (not path or p == path or p.startswith(path.rstrip("/") + "/"))]
        for p in sperre.ohne(root, new)[:20]:
            out += git(root, "diff", "--no-index", "--no-ext-diff", "--", "/dev/null", p, check=False)
    if not out.strip():
        return "No differences."
    if len(out) <= limit:
        return out
    parts, cur, size = [], [], 0
    for line in out.splitlines(keepends=True):
        line = line if len(line) <= limit else line[:limit - 20] + " … (line cut)\n"
        if size + len(line) > limit:
            parts.append("".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += len(line)
    parts.append("".join(cur))
    part = max(1, min(int(part or 1), len(parts)))
    more = f"call git_diff with part={part + 1} for the next one" if part < len(parts) else "this is the last part"
    return parts[part - 1] + f"\n(part {part} of {len(parts)} – {more})"


def log(root: Path, count: int = 10, path: str = "") -> str:
    if not has_commits(root):
        return "No commits yet."
    count = max(1, min(int(count or 10), 50))
    args = ["log", f"-{count}", "--date=short", "--format=%h %ad %an: %s"]
    args += _pfad(root, path)
    return git(root, *args).strip() or "No commits for this path."


def commit_plan(root: Path, files: list[str] | None, secret_re) -> tuple[list[str], list[str]]:
    """Welche Dateien kämen in den Commit? → (Dateien, ausgelassen mit Grund)."""
    items = changed_files(root)
    changed = [p for _c, p in items]
    if files:
        want = {f.replace("\\", "/").strip().removeprefix("./") for f in files if str(f).strip()}
        chosen = [p for p in changed if p in want or any(p.startswith(w.rstrip("/") + "/") for w in want)]
        for (c, neu), (_c, alt) in zip(items, items[1:]):      # umbenannt: beide Namen gehören zusammen
            if "R" in c and neu in chosen and alt not in chosen:
                chosen.append(alt)
    else:
        chosen = changed
    skipped = []
    keep = []
    named = set(want) if files else set()
    for p in chosen:
        if _ARTIFACT.search(p) and p not in named:
            skipped.append(sprache.t("{0} (erzeugte Datei)", p))
        elif is_helper(p):
            skipped.append(sprache.t("{0} (Selbsttest-Hilfsdatei)", p))
        elif secret_re.search(p):
            skipped.append(sprache.t("{0} (sieht nach Zugangsdaten aus)", p))
        else:
            keep.append(p)
    return keep, skipped


def addable(root: Path, files: list[str]) -> list[str]:
    """Ohne schon vorgemerkte Löschungen: Die kennt „git add“ nicht mehr und bricht mit einem Fehler ab."""
    known = set(git(root, "ls-files", "-z").split("\0"))
    return [f for f in files if f in known or (Path(root) / f).exists()]


def commit(root: Path, message: str, files: list[str], hooks: bool = False) -> str:
    """Genau diese Dateien committen (andere vorgemerkte Änderungen bleiben unberührt). → kurzer Hash.
    hooks: Die Hooks des Projekts laufen mit (der Nutzer hat ihnen zugestimmt, siehe gitsicher.haken_stand)."""
    if not files:
        raise GitError(sprache.t("Nichts zu committen."))
    add = addable(root, files)
    if add:
        git(root, "add", "-A", "--", *(":(literal)" + f for f in add))
    git(root, "commit", "-q", "-F", "-", "--", *(":(literal)" + f for f in files), inp=message.encode("utf-8"),
        hooks=hooks, timeout=1800 if hooks else 60)
    return git(root, "rev-parse", "--short", "HEAD").strip()


def create_branch(root: Path, name: str) -> None:
    if not BRANCH_RE.fullmatch(name or "") or ".." in name or name.endswith((".lock", "/", ".")):
        raise GitError(sprache.t("Ungültiger Zweigname (erlaubt: Buchstaben, Ziffern, . _ - /)."))
    if git(root, "branch", "--list", name).strip():
        raise GitError(sprache.t("Den Zweig „{0}“ gibt es schon.", name))
    git(root, "switch", "-q", "-c", name)          # nimmt offene Änderungen mit


def commits_ahead(root: Path, base: str) -> list[str]:
    for ref in (f"origin/{base}", base):
        out = git(root, "log", "--format=%h %s", f"{ref}..HEAD", check=False)
        if git(root, "rev-parse", "--verify", "-q", ref, check=False).strip():
            return [l for l in out.splitlines() if l.strip()]
    return [l for l in git(root, "log", "--format=%h %s", "-20").splitlines() if l.strip()]
