"""GitHub-Anbindung: verbinden, Repositories auflisten, lesen, herunterladen (klonen) und anlegen.

Anmeldung über einen persönlichen Zugangsschlüssel (Einstellung `github_token`). Der Schlüssel wird
nur an die GitHub-API und an github.com (für git) geschickt und nie in Projektdateien geschrieben:
git bekommt ihn pro Aufruf über Umgebungsvariablen (GIT_CONFIG_*), nicht über .git/config.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .project import NO_WINDOW

TOKEN_URL = ("https://github.com/settings/tokens/new?scopes=repo,workflow&description=AI%20Code%20Assistant")
# Dateien, die beim ersten Hochladen eines Projekts nie mitgehen sollen
SECRET_PATTERNS = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|.*\.pfx|.*\.p12|credentials\.json|"
    r"secrets?\.(json|ya?ml|toml)|\.npmrc|\.pypirc)$", re.IGNORECASE)
DEFAULT_GITIGNORE = """# von AI Code Assistant angelegt
.env
.env.*
*.pem
*.key
__pycache__/
*.pyc
.venv/
venv/
node_modules/
dist/
build/
.DS_Store
Thumbs.db
"""


class GitHubError(Exception):
    pass


def projects_dir(create: bool = True) -> Path:
    """Standardordner für heruntergeladene Repositories."""
    p = Path.home() / "AI Code Assistant Projekte"
    old = Path.home() / "KERN-Projekte"            # Name bis Version 0.1.4
    if not p.exists() and old.is_dir():
        p = old
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def default_branch(root: Path) -> str | None:
    """Hauptzweig des Repositorys (origin/HEAD, sonst main/master), ohne Netzwerk."""
    def run(*a):
        r = subprocess.run(["git", *a], cwd=str(root), capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
        return r.stdout.strip() if r.returncode == 0 else ""
    try:
        head = run("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        if head.startswith("origin/"):
            return head[len("origin/"):]
        for b in ("main", "master"):
            if run("rev-parse", "--verify", "-q", f"refs/remotes/origin/{b}"):
                return b
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def git_available() -> bool:
    return shutil.which("git") is not None


class GitHub:
    def __init__(self, token: str, api: str = "https://api.github.com", web: str = "https://github.com"):
        self.token = (token or "").strip()
        self.api = api.rstrip("/")
        self.web = web.rstrip("/")

    # ---------- API ----------
    def _req(self, method: str, path: str, body: dict | None = None, accept: str = "application/vnd.github+json"):
        if not self.token:
            raise GitHubError("GitHub ist nicht verbunden (⚙ → GitHub).")
        url = path if path.startswith("http") else self.api + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Accept": accept, "Authorization": f"Bearer {self.token}", "User-Agent": "AI-Code-Assistant",
            "X-GitHub-Api-Version": "2022-11-28", **({"Content-Type": "application/json"} if data else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return (json.loads(raw) if raw and "json" in (r.headers.get("Content-Type") or "") else raw), r.headers
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                err = json.loads(e.read().decode("utf-8", "replace"))
                msg = err.get("message", "")
                if err.get("errors"):
                    msg += ": " + "; ".join(x.get("message", "") or x.get("code", "") for x in err["errors"])
            except ValueError:
                pass
            if e.code == 401:
                raise GitHubError("Der GitHub-Schlüssel ist ungültig oder abgelaufen.") from None
            if e.code == 403:
                raise GitHubError(f"GitHub verweigert das (fehlende Berechtigung des Schlüssels?). {msg}") from None
            if e.code == 404:
                raise GitHubError("Nicht gefunden (oder der Schlüssel hat keinen Zugriff darauf).") from None
            if e.code == 422:
                raise GitHubError(f"GitHub lehnt ab: {msg}") from None
            raise GitHubError(f"GitHub-Fehler {e.code}: {msg}") from None
        except (urllib.error.URLError, OSError) as e:
            raise GitHubError(f"GitHub nicht erreichbar ({getattr(e, 'reason', e)}).") from None

    def user(self) -> dict:
        u, h = self._req("GET", "/user")
        scopes = h.get("X-OAuth-Scopes")
        return {"login": u.get("login"), "name": u.get("name"), "id": u.get("id"),
                "avatar_url": u.get("avatar_url"),
                "scopes": [s.strip() for s in scopes.split(",") if s.strip()] if scopes is not None else None}

    def repos(self, limit: int = 200) -> list[dict]:
        out = []
        page = 1
        while len(out) < limit:
            data, _ = self._req("GET", f"/user/repos?per_page=100&page={page}&sort=updated"
                                       "&affiliation=owner,collaborator,organization_member")
            for r in data:
                out.append({"full_name": r["full_name"], "name": r["name"], "private": r.get("private"),
                            "description": r.get("description") or "", "updated_at": r.get("updated_at"),
                            "clone_url": r.get("clone_url"), "html_url": r.get("html_url"),
                            "default_branch": r.get("default_branch") or "main"})
            if len(data) < 100:
                break
            page += 1
        return out[:limit]

    def read(self, full_name: str, path: str = "", ref: str = "") -> dict:
        """Datei oder Ordner aus einem Repository lesen, ohne es herunterzuladen."""
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", full_name or ""):
            raise GitHubError("Repository bitte als besitzer/name angeben.")
        q = f"?ref={urllib.parse.quote(ref)}" if ref else ""
        data, _ = self._req("GET", f"/repos/{full_name}/contents/{urllib.parse.quote(path.strip('/'))}{q}")
        if isinstance(data, list):
            return {"type": "dir", "entries": [{"name": e["name"], "type": e["type"], "size": e.get("size", 0)}
                                               for e in data]}
        if data.get("type") != "file":
            return {"type": data.get("type"), "entries": []}
        content = base64.b64decode(data.get("content") or "") if data.get("encoding") == "base64" else b""
        if not content and data.get("download_url"):
            content, _ = self._req("GET", data["download_url"], accept="application/vnd.github.raw")
        return {"type": "file", "size": data.get("size", 0), "text": content[:200_000].decode("utf-8", "replace")}

    def create_repo(self, name: str, private: bool = True, description: str = "") -> dict:
        name = re.sub(r"[^\w.-]+", "-", (name or "").strip()).strip("-.")
        if not name:
            raise GitHubError("Bitte einen Namen für das Repository angeben.")
        r, _ = self._req("POST", "/user/repos", {"name": name, "private": bool(private),
                                                 "description": description or "", "auto_init": False})
        return {"full_name": r["full_name"], "html_url": r["html_url"], "clone_url": r["clone_url"],
                "private": r.get("private"), "default_branch": r.get("default_branch") or "main"}

    # ---------- git ----------
    def git_env(self, base: dict | None = None) -> dict:
        """Umgebung, mit der git sich bei GitHub anmeldet – ohne den Schlüssel irgendwo zu speichern."""
        env = dict(base if base is not None else os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        if self.token:
            basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
            n = int(env.get("GIT_CONFIG_COUNT", "0") or 0)
            env[f"GIT_CONFIG_KEY_{n}"] = f"http.{self.web}/.extraheader"
            env[f"GIT_CONFIG_VALUE_{n}"] = f"AUTHORIZATION: basic {basic}"
            env["GIT_CONFIG_COUNT"] = str(n + 1)
            env["GH_TOKEN"] = self.token      # für die GitHub-Kommandozeile (gh), falls installiert
        return env

    def _git(self, args: list[str], cwd: Path, timeout: int = 600) -> str:
        if not git_available():
            raise GitHubError("Git ist nicht installiert. Bitte Git für Windows installieren: https://git-scm.com/download/win")
        r = subprocess.run(["git", *args], cwd=str(cwd), env=self.git_env(), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW)
        if r.returncode:
            err = (r.stderr or r.stdout).strip().replace(self.token, "***") if self.token else (r.stderr or r.stdout).strip()
            raise GitHubError(f"git {args[0]} fehlgeschlagen: {err[-600:]}")
        return r.stdout

    def clone(self, repo: dict, dest_root: Path | None = None) -> Path:
        """Repository herunterladen. Liegt es schon im Zielordner, wird es nur aktualisiert."""
        dest_root = Path(dest_root or projects_dir())
        dest_root.mkdir(parents=True, exist_ok=True)
        dest = dest_root / repo["name"]
        if (dest / ".git").exists():
            try:
                self._git(["pull", "--ff-only", "-q"], dest, timeout=300)
            except GitHubError:
                pass   # lokale Änderungen o. Ä.: vorhandenen Stand einfach öffnen
            return dest
        if dest.exists() and any(dest.iterdir()):
            raise GitHubError(f"Der Ordner {dest} existiert bereits und ist kein Klon dieses Repositorys.")
        self._git(["clone", "-q", repo["clone_url"], str(dest)], dest_root)
        return dest

    def publish(self, root: Path, name: str, private: bool = True, description: str = "") -> dict:
        """Neues Repository anlegen und den Projektordner dorthin hochladen."""
        root = Path(root)
        if not git_available():
            raise GitHubError("Git ist nicht installiert. Bitte Git für Windows installieren: https://git-scm.com/download/win")
        if (root / ".git").exists():
            remotes = self._git(["remote"], root).split()
            if "origin" in remotes:
                url = self._git(["remote", "get-url", "origin"], root).strip()
                raise GitHubError(f"Das Projekt ist schon mit einem Repository verbunden: {url}")
        else:
            try:
                self._git(["init", "-q", "-b", "main"], root)
            except GitHubError:              # sehr altes git ohne -b
                self._git(["init", "-q"], root)
        if not (root / ".gitignore").exists():
            (root / ".gitignore").write_text(DEFAULT_GITIGNORE, encoding="utf-8")
        self._ensure_identity(root)
        skipped = self._stage_all(root)
        has_staged = bool(self._git(["diff", "--cached", "--name-only"], root).strip())
        if has_staged or not self._has_commits(root):
            self._git(["commit", "-q", "--allow-empty", "-m", "Erster Stand (von AI Code Assistant hochgeladen)"], root)
        repo = self.create_repo(name, private, description)
        branch = self._git(["branch", "--show-current"], root).strip() or "main"
        self._git(["remote", "add", "origin", repo["clone_url"]], root)
        self._git(["push", "-q", "-u", "origin", branch], root)
        repo["skipped"] = skipped
        return repo

    def _ensure_identity(self, root: Path) -> None:
        if not self._has_config(root, "user.email"):
            u = self.user()
            self._git(["config", "user.name", u.get("name") or u["login"]], root)
            self._git(["config", "user.email", f"{u['id']}+{u['login']}@users.noreply.github.com"], root)

    def _stage_all(self, root: Path) -> list[str]:
        """Alles vormerken – außer Dateien, die nach Zugangsdaten aussehen."""
        self._git(["add", "-A"], root)
        staged = self._git(["diff", "--cached", "--name-only", "-z"], root).split("\0")
        skipped = [f for f in staged if f and SECRET_PATTERNS.search(f)]
        if skipped:
            self._git(["rm", "--cached", "-q", "--", *skipped], root)
        return skipped

    def _need_repo(self, root: Path) -> str:
        if not git_available():
            raise GitHubError("Git ist nicht installiert. Bitte Git für Windows installieren: https://git-scm.com/download/win")
        if not (Path(root) / ".git").exists():
            raise GitHubError("Dieses Projekt ist noch nicht mit GitHub verbunden – zuerst „Auf GitHub veröffentlichen“.")
        if "origin" not in self._git(["remote"], root).split():
            raise GitHubError("Dieses Projekt hat kein GitHub-Repository (Remote „origin“) – zuerst „Auf GitHub veröffentlichen“.")
        return self._git(["branch", "--show-current"], root).strip() or "main"

    # ---------- Zweige & Pull-Requests ----------
    def repo_name(self, root: Path) -> str | None:
        try:
            url = self._git(["remote", "get-url", "origin"], Path(root)).strip()
        except GitHubError:
            return None
        m = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
        return m.group(1) if m else None

    def default_branch(self, root: Path) -> str:
        return default_branch(Path(root)) or "main"

    def find_pr(self, full_name: str, branch: str) -> dict | None:
        owner = full_name.split("/")[0]
        data, _ = self._req("GET", f"/repos/{full_name}/pulls?state=open&head={urllib.parse.quote(owner + ':' + branch)}")
        if data:
            p = data[0]
            return {"number": p["number"], "html_url": p["html_url"], "title": p.get("title", "")}
        return None

    def create_pr(self, full_name: str, head: str, base: str, title: str, body: str = "") -> dict:
        p, _ = self._req("POST", f"/repos/{full_name}/pulls", {"title": title, "head": head, "base": base, "body": body})
        return {"number": p["number"], "html_url": p["html_url"], "title": p.get("title", "")}

    def _new_branch_name(self, root: Path, message: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", (message or "").lower().translate(str.maketrans("äöüß", "aous"))).strip("-")[:40].strip("-")
        base = "ai/" + (slug or time.strftime("aenderung-%Y%m%d-%H%M"))
        existing = set(self._git(["branch", "--list", "--format=%(refname:short)"], root).split())
        name, i = base, 2
        while name in existing:
            name, i = f"{base}-{i}", i + 1
        return name

    def switch(self, root: Path, branch: str) -> None:
        """Zu einem anderen Zweig wechseln (z. B. zurück zu main) und dessen neuesten Stand holen."""
        root = Path(root)
        self._need_repo(root)
        if not re.fullmatch(r"[\w./-]+", branch or "") or branch.startswith("-"):
            raise GitHubError("Ungültiger Zweigname.")
        if self._git(["status", "--porcelain"], root).strip():
            raise GitHubError("Es gibt noch nicht hochgeladene Änderungen. Bitte zuerst hochladen "
                              "oder die Änderungen rückgängig machen, dann den Zweig wechseln.")
        self._git(["switch", "-q", branch], root)
        try:
            self._git(["pull", "--ff-only", "-q"], root, timeout=300)
        except GitHubError:
            pass

    def push_changes(self, root: Path, message: str, as_pr: bool = False) -> dict:
        """Alle Änderungen als Commit speichern und zu GitHub hochladen.

        as_pr: auf einem eigenen Zweig hochladen und einen Pull-Request anlegen, statt direkt auf den
        Hauptzweig. Ist man schon auf einem anderen Zweig, wird dort weitergearbeitet."""
        root = Path(root)
        branch = self._need_repo(root)
        base = self.default_branch(root)
        created_branch = None
        if as_pr and branch == base:
            created_branch = self._new_branch_name(root, message)
            self._git(["switch", "-q", "-c", created_branch], root)    # nimmt die offenen Änderungen mit
            branch = created_branch
        self._ensure_identity(root)
        skipped = self._stage_all(root)
        files = [f for f in self._git(["diff", "--cached", "--name-only", "-z"], root).split("\0") if f]
        if files:
            self._git(["commit", "-q", "-m", (message or "").strip() or "Änderungen von AI Code Assistant"], root)
        has_upstream = subprocess.run(["git", "rev-parse", "--abbrev-ref", "@{upstream}"], cwd=str(root),
                                      capture_output=True, creationflags=NO_WINDOW).returncode == 0
        try:
            self._git(["push", "-q", *([] if has_upstream else ["-u", "origin", branch])], root, timeout=300)
        except GitHubError as e:
            if "rejected" in str(e) or "fetch first" in str(e) or "non-fast-forward" in str(e):
                raise GitHubError("Auf GitHub gibt es einen neueren Stand. Bitte zuerst „Neuesten Stand holen“, "
                                  "dann erneut hochladen. (Deine Änderungen sind lokal gespeichert.)") from None
            raise
        res = {"committed": len(files), "files": files[:50], "skipped": skipped, "branch": branch, "base": base,
               "new_branch": created_branch, "pr": None, "pr_error": None}
        full = self.repo_name(root)
        if branch != base and full and self.token:
            try:
                res["pr"] = self.find_pr(full, branch)
                if not res["pr"] and as_pr:
                    title = (message or "").strip() or f"Änderungen aus {branch}"
                    res["pr"] = self.create_pr(full, branch, base, title[:120],
                                               "Von AI Code Assistant hochgeladen. Bitte prüfen, bevor du zusammenführst.")
            except GitHubError as e:     # hochgeladen ist es trotzdem – nur der Pull-Request fehlt
                res["pr_error"] = str(e)
        return res

    def pull(self, root: Path) -> dict:
        """Neuesten Stand von GitHub holen (nur wenn das ohne Zusammenführen geht)."""
        root = Path(root)
        self._need_repo(root)
        before = self._git(["rev-parse", "HEAD"], root).strip() if self._has_commits(root) else ""
        try:
            self._git(["pull", "--ff-only", "-q"], root, timeout=300)
        except GitHubError as e:
            t = str(e)
            if "would be overwritten" in t or "uncommitted" in t:
                raise GitHubError("Du hast lokale Änderungen an denselben Dateien. Bitte zuerst hochladen "
                                  "oder die Änderungen rückgängig machen.") from None
            if "Not possible to fast-forward" in t or "diverging" in t or "divergent" in t:
                raise GitHubError("Lokal und auf GitHub gibt es unterschiedliche neue Stände. Das muss von Hand "
                                  "zusammengeführt werden (z. B. mit „git pull“ im Terminal).") from None
            raise
        after = self._git(["rev-parse", "HEAD"], root).strip() if self._has_commits(root) else ""
        changed = []
        if before and after and before != after:
            changed = [f for f in self._git(["diff", "--name-only", before, after], root).splitlines() if f]
        return {"updated": before != after, "files": changed[:50], "count": len(changed)}

    def fetch(self, root: Path) -> None:
        """Nur nachsehen, ob es auf GitHub Neues gibt (ändert keine Dateien)."""
        self._need_repo(Path(root))
        self._git(["fetch", "-q", "origin"], Path(root), timeout=60)

    def _has_config(self, root: Path, key: str) -> bool:
        r = subprocess.run(["git", "config", key], cwd=str(root), capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        return r.returncode == 0 and bool(r.stdout.strip())

    def _has_commits(self, root: Path) -> bool:
        r = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=str(root), capture_output=True,
                           creationflags=NO_WINDOW)
        return r.returncode == 0
