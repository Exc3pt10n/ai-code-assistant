"""GitHub-Anbindung: verbinden, Repositories auflisten, lesen, herunterladen (klonen) und anlegen.

Anmeldung über einen persönlichen Zugangsschlüssel (Einstellung `github_token`). Der Schlüssel wird
nur an die GitHub-API und an github.com (für git) geschickt und nie in Projektdateien geschrieben:
git bekommt ihn nur für Netzbefehle zu GitHub und über Umgebungsvariablen (GIT_CONFIG_*), nicht über .git/config. Alle
Aufrufe laufen über gitsicher; dort steht, was das Projekt dabei nicht darf.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import gitsicher, herkunft, prvorlage, sperre, sprache
from .config import ersetzen

# Anmelden mit dem GitHub-Konto („Device Flow“): Die App zeigt einen kurzen Code, du bestätigst ihn im Browser
# bei GitHub. Die Client-ID der OAuth-App ist öffentlich (kein Geheimnis); ein Client-Secret braucht dieser Weg nicht.
OAUTH_CLIENT_ID = "Ov23liq02aRWug10l9Aq"
OAUTH_SCOPES = "repo workflow"
FORK_VERSUCHE, FORK_PAUSE = 10, 3        # so lange (in Sekunden) darf ein neuer Fork brauchen
TOKEN_URL = ("https://github.com/settings/tokens/new?scopes=repo,workflow&description=AI%20Code%20Assistant")
# Dateien, die beim ersten Hochladen eines Projekts nie mitgehen sollen
SECRET_PATTERNS = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|.*\.pfx|.*\.p12|credentials\.json|"
    r"secrets?\.(json|ya?ml|toml)|\.npmrc|\.pypirc)$", re.IGNORECASE)
PRIVATE_MAIL = re.compile(r"\bGH007\b|would publish a private email", re.I)      # Hochladen abgelehnt, siehe Toolbox._private_mail



def nie_hochladen(root: Path, files) -> list[str]:
    """Welche dieser Dateien (relativ zu root) gehören in keinen Commit der App: Zugangsdaten und alles aus gesperrten Ordnern."""
    files = [f for f in files if f]
    offen = set(sperre.ohne(root, files))
    return [f for f in files if f not in offen or SECRET_PATTERNS.search(f)]


def entmerken(root: Path, git) -> list[str]:
    """Nimmt solche Dateien aus der Vormerkung, auf der Festplatte ändert sich nichts. git: (Argumente) → Ausgabe.
    Gelöschtes (d) darf mit: Es verrät nichts, und oft soll die Datei gerade deshalb aus dem Repository."""
    raus = nie_hochladen(root, git(["diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z"]).split("\0"))
    if raus:      # nur nicht vormerken – „rm --cached“ löschte eine schon bekannte Datei aus dem Repository
        bekannt = gitsicher.run(["rev-parse", "--verify", "-q", "HEAD"], root).returncode == 0
        how = ["reset", "-q"] if bekannt else ["rm", "--cached", "-q"]
        for i in range(0, len(raus), 200):               # unter Windows darf eine Befehlszeile nicht beliebig lang werden
            git([*how, "--", *(":(literal)" + f for f in raus[i:i + 200])])
    return raus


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


def verbergen(text: str, token: str | None) -> str:
    """Zugangsschlüssel unkenntlich machen – auch in der Form, in der git ihn über die Umgebung bekommt (git_env)."""
    if not token:
        return text
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return text.replace(token, "***").replace(basic, "***")


def _form_post(url: str, fields: dict, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode("ascii"), method="POST", headers={
        "Accept": "application/json", "User-Agent": "AI-Code-Assistant"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"{}") | {"_status": e.code}
        except ValueError:
            raise GitHubError(sprache.t("GitHub-Fehler {0} bei der Anmeldung.", e.code), e.code) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GitHubError(sprache.t("GitHub nicht erreichbar ({0}).", getattr(e, 'reason', e))) from None


def device_start(client_id: str, web: str = "https://github.com") -> dict:
    """Anmeldung beginnen: liefert user_code (zum Eintippen bei GitHub), verification_uri, device_code, interval."""
    if not client_id:
        raise GitHubError(sprache.t("Anmelden mit dem GitHub-Konto ist in dieser Version noch nicht eingerichtet."))
    d = _form_post(web.rstrip("/") + "/login/device/code", {"client_id": client_id, "scope": OAUTH_SCOPES})
    if not d.get("device_code"):
        msg = d.get("error_description") or d.get("error") or sprache.t("keine Antwort")
        if d.get("error") == "device_flow_disabled":
            msg = sprache.t("Bei der OAuth-App ist „Enable Device Flow“ nicht eingeschaltet.")
        raise GitHubError(sprache.t("GitHub-Anmeldung nicht möglich: {0}", msg))
    return {"device_code": d["device_code"], "user_code": d.get("user_code", ""),
            "verification_uri": d.get("verification_uri") or web.rstrip("/") + "/login/device",
            "interval": int(d.get("interval", 5)), "expires_in": int(d.get("expires_in") or 900)}


def device_poll(client_id: str, device_code: str, web: str = "https://github.com") -> tuple[str, str]:
    """Einmal nachfragen. Ergebnis: ("token", t) | ("pending", "") | ("slow_down", "") | ("error", Meldung)."""
    d = _form_post(web.rstrip("/") + "/login/oauth/access_token", {
        "client_id": client_id, "device_code": device_code,
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
    if d.get("access_token"):
        return "token", d["access_token"]
    err = d.get("error", "")
    if err in ("authorization_pending", "slow_down"):
        return ("pending" if err == "authorization_pending" else "slow_down"), ""
    return "error", {"expired_token": sprache.t("Der Code ist abgelaufen – bitte noch einmal anmelden."),
                     "access_denied": sprache.t("Die Anmeldung wurde bei GitHub abgelehnt.")}.get(
        err, d.get("error_description") or err or sprache.t("unbekannter Fehler"))


class GitHubError(Exception):
    def __init__(self, msg: str = "", status: int | None = None):
        super().__init__(msg)
        self.status = status


class RateLimited(GitHubError):
    """GitHub nimmt gerade keine Abfragen mehr an; wait = Sekunden bis zum nächsten Versuch."""

    def __init__(self, msg: str, status: int, wait: float):
        super().__init__(msg, status)
        self.wait = wait


def _limit_wait(headers) -> float:
    """Sekunden Pause, wenn die Antwort vom Abfrage-Limit kommt – sonst 0 (dann fehlt eine Berechtigung)."""
    after, reset = headers.get("Retry-After") or "", headers.get("X-RateLimit-Reset") or ""
    if after.isdigit():
        return min(3600, max(60, int(after)))
    if headers.get("X-RateLimit-Remaining") == "0":
        return min(3600, max(60, int(reset) - time.time())) if reset.isdigit() else 900
    return 0


class Unveraendert(GitHubError):
    """Antwort 304 auf eine Abfrage mit „If-None-Match“. Sie zählt nicht zu den Abfragen, die GitHub je Stunde erlaubt."""

    def __init__(self, headers):
        super().__init__("304", 304)
        self.headers = headers


class NeedsConfirm(GitHubError):
    """Vor dem Weitermachen muss der Nutzer etwas bestätigen.

    need: "secrets" (mögliche Zugangsdaten gefunden, siehe findings) oder "public" (Ziel ist öffentlich)."""

    def __init__(self, msg: str, need: str, findings: list[dict] | None = None, info: dict | None = None):
        super().__init__(msg)
        self.need, self.findings, self.info = need, findings or [], info or {}


def projects_dir(create: bool = True) -> Path:
    """Standardordner für heruntergeladene Repositories."""
    namen = ["AI Code Assistant Projekte", "AI Code Assistant Projects"]
    if sprache.aktuell() != "de":
        namen.reverse()
    p = Path.home() / namen[0]
    if not p.exists():                             # schon ein Ordner da (andere Sprache, Name bis 0.1.4)? Dann bleibt es dabei
        p = next((o for o in (Path.home() / namen[1], Path.home() / "KERN-Projekte") if o.is_dir()), p)
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def default_branch(root: Path) -> str | None:
    """Hauptzweig des Repositorys (origin/HEAD, sonst main/master), ohne Netzwerk."""
    def run(*a):
        r = gitsicher.run(a, root, text=True, timeout=5)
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


def _entfernen(ordner: Path) -> None:
    """Ordner löschen, auch schreibgeschützte Dateien darin (Git-Objekte unter Windows)."""
    def nochmal(fn, path, _exc):
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except OSError:
            pass
    if Path(ordner).exists():
        shutil.rmtree(ordner, onerror=nochmal)


def git_available() -> bool:
    return gitsicher.verfuegbar()


class _GleicherRechner(urllib.request.HTTPRedirectHandler):
    """GitHub leitet umbenannte Repositories auf dieselbe API um, dann geht der Schlüssel mit. Zu einem anderen Rechner
    folgt die App ohne ihn, von https auf http gar nicht."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        alt, neu = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if alt.scheme == "https" and neu.scheme != "https":
            raise urllib.error.URLError(sprache.t("Weiterleitung auf eine unverschlüsselte Adresse abgelehnt"))
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and (alt.scheme, alt.hostname, alt.port) != (neu.scheme, neu.hostname, neu.port):
            new.remove_header("Authorization")
        return new


def _oeffnen(req, timeout: int):
    return urllib.request.build_opener(_GleicherRechner).open(req, timeout=timeout)


class GitHub:
    def __init__(self, token: str, api: str = "https://api.github.com", web: str = "https://github.com"):
        self.token = (token or "").strip()
        self.api = api.rstrip("/")
        self.web = web.rstrip("/")
        # Dateien zu einem Release nimmt GitHub unter einer eigenen Adresse an
        self.ablage = "https://uploads.github.com" if self.api == "https://api.github.com" else self.api

    # ---------- API ----------
    def _req(self, method: str, path: str, body: dict | None = None, accept: str = "application/vnd.github+json",
             etag: str = ""):
        if not self.token:
            raise GitHubError(sprache.t("GitHub ist nicht verbunden (⚙ → GitHub)."))
        url = path if path.startswith("http") else self.api + path
        eigen = gitsicher.bei_github(url, self.api) or gitsicher.bei_github(url, self.ablage)
        if not eigen:                        # Datei-Inhalt von einem anderen GitHub-Rechner: ohne Schlüssel
            u = urllib.parse.urlsplit(url)
            if u.scheme != "https" or not re.search(r"(^|\.)(github\.com|githubusercontent\.com)$", u.hostname or ""):
                raise GitHubError(sprache.t("GitHub hat eine fremde Adresse genannt; sie wird nicht abgerufen."))
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Accept": accept, **({"Authorization": f"Bearer {self.token}"} if eigen else {}), "User-Agent": "AI-Code-Assistant",
            "X-GitHub-Api-Version": "2022-11-28", **({"Content-Type": "application/json"} if data else {}), **({"If-None-Match": etag} if etag else {})})
        try:
            with _oeffnen(req, timeout=30) as r:
                raw = r.read()
                return (json.loads(raw) if raw and "json" in (r.headers.get("Content-Type") or "") else raw), r.headers
        except urllib.error.HTTPError as e:
            if e.code == 304 and etag:
                raise Unveraendert(e.headers) from None
            msg = ""
            try:
                err = json.loads(e.read().decode("utf-8", "replace"))
                msg = err.get("message", "")
                if err.get("errors"):
                    msg += ": " + "; ".join((x.get("message") or x.get("code") or "") if isinstance(x, dict) else str(x)
                                            for x in err["errors"])
            except ValueError:
                pass
            if e.code in (403, 429) and (wait := _limit_wait(e.headers)):
                raise RateLimited(sprache.t("GitHub nimmt gerade keine weiteren Abfragen an (Limit erreicht)."), e.code, wait) from None
            if e.code == 401:
                raise GitHubError(sprache.t("Der GitHub-Schlüssel ist ungültig oder abgelaufen."), 401) from None
            if e.code == 403:
                raise GitHubError(sprache.t("GitHub verweigert das (fehlende Berechtigung des Schlüssels?). {0}", msg), 403) from None
            if e.code == 404:
                raise GitHubError(sprache.t("Nicht gefunden (oder der Schlüssel hat keinen Zugriff darauf)."), 404) from None
            if e.code == 422:
                raise GitHubError(sprache.t("GitHub lehnt ab: {0}", msg), 422) from None
            raise GitHubError(sprache.t("GitHub-Fehler {0}: {1}", e.code, msg), e.code) from None
        except (urllib.error.URLError, OSError) as e:
            raise GitHubError(sprache.t("GitHub nicht erreichbar ({0}).", getattr(e, 'reason', e))) from None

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
            raise GitHubError(sprache.t("Repository bitte als besitzer/name angeben."))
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
            raise GitHubError(sprache.t("Bitte einen Namen für das Repository angeben."))
        r, _ = self._req("POST", "/user/repos", {"name": name, "private": bool(private),
                                                 "description": description or "", "auto_init": False})
        return {"full_name": r["full_name"], "html_url": r["html_url"], "clone_url": r["clone_url"],
                "private": r.get("private"), "default_branch": r.get("default_branch") or "main"}

    # ---------- git ----------
    def git_env(self, base: dict | None = None, gh: bool = False) -> dict:
        """Umgebung für einen einzelnen Netzbefehl des Modells: git meldet sich damit bei GitHub an, ohne den Schlüssel
        irgendwo zu speichern. Welche Befehle sie bekommen, entscheidet Toolbox._command_env."""
        env = dict(base if base is not None else os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        if self.token:
            gitsicher._config_env(env, gitsicher.anmelden(self.token, self.web))
            if gh:
                env["GH_TOKEN"] = self.token      # nur für die GitHub-Kommandozeile
        return env

    def _anmeldung(self, args: list[str], cwd: Path) -> tuple[list | None, str]:
        """Schlüssel für diesen Aufruf der App → (Angaben für gitsicher.run oder None, Grund, falls er bewusst fehlt)."""
        if not self.token:
            return None, ""
        if args[0] in ("clone", "ls-remote"):
            urls = [u for u in args[1:] if not u.startswith("-")][:1]
        else:
            ziel = next((a for a in args[1:] if not a.startswith("-") and not a.isdigit()), "")
            zweig = "" if ziel else gitsicher.run(["branch", "--show-current"], cwd, text=True).stdout.strip()
            hoch = args[0] == "push"
            urls = gitsicher.adressen(cwd, ziel or gitsicher.fern(cwd, zweig, hoch), hoch)
        if not urls or not all(gitsicher.bei_github(u, self.web) for u in urls):
            return None, ""
        if args[0] not in ("clone", "ls-remote") and (eigen := gitsicher.verbindung_eigen(cwd)):
            return None, (sprache.t("Der GitHub-Schlüssel wurde nicht mitgeschickt, weil das Projekt eigene "
                            "Verbindungs-Einstellungen hat ({0}). Wenn du sie brauchst, trage sie mit „git config "
                            "--global“ ein.", gitsicher.namen(eigen)))
        return gitsicher.anmelden(self.token, self.web), ""

    def _git(self, args: list[str], cwd: Path, timeout: int = 600, hooks: bool = False) -> str:
        """git für die App. Den Schlüssel bekommen nur Netzbefehle zu GitHub; Hooks und Filter sehen ihn nie."""
        if not git_available():
            raise GitHubError(sprache.t("Git ist nicht installiert. Bitte Git installieren: https://git-scm.com/downloads"))
        if args[0] == "pull":
            return self._holen(cwd, timeout)
        an, grund = self._anmeldung(args, cwd) if args[0] in ("fetch", "push", "clone", "ls-remote") else (None, "")
        try:
            # mit Schlüssel nur über das Protokoll der GitHub-Adresse, nie über ssh, Dateien oder Zusatzprogramme
            r = gitsicher.run(args, cwd, text=True, timeout=timeout, hooks=hooks, anmeldung=an,
                              protokolle=self.web.split(":")[0] if an else gitsicher.PROTOKOLLE)
        except subprocess.TimeoutExpired:
            raise GitHubError(sprache.t("git {0} hat zu lange gedauert (über {1} Minuten).", args[0], timeout // 60)) from None
        if r.gesperrt:
            raise GitHubError(r.stderr)
        if r.returncode:
            err = verbergen((r.stderr or r.stdout).strip(), self.token)
            raise GitHubError(sprache.t("git {0} fehlgeschlagen: {1}", args[0], err[-600:]) + (f"\n{grund}" if grund else ""))
        return r.stdout

    def _holen(self, cwd: Path, timeout: int = 300) -> str:
        """„git pull --ff-only“ in zwei Schritten: abrufen mit Schlüssel, eintragen ohne (dabei laufen Filter)."""
        zweig = self._git(["branch", "--show-current"], cwd).strip()
        if not zweig or not gitsicher._config(cwd, f"branch.{zweig}.merge"):
            raise GitHubError(sprache.t("git pull fehlgeschlagen: There is no tracking information for the current branch. "
                              "(Diesen Zweig gibt es auf GitHub noch nicht.)"))
        self._git(["fetch", "-q"], cwd, timeout)
        remote = gitsicher.fern(cwd, zweig)
        try:
            gitsicher.lfs_holen(cwd, remote, "FETCH_HEAD", self._anmeldung(["fetch", remote], cwd)[0])
        except (OSError, subprocess.SubprocessError):
            pass                                       # dann holt Git LFS die Dateien beim Eintragen
        return self._git(["merge", "--ff-only", "-q", "FETCH_HEAD"], cwd, timeout)

    # ---------- Hooks und Ziele beim Hochladen ----------
    def _ziel_pruefen(self, root: Path, urls: list[str]) -> None:
        if fremd := gitsicher.ziel_hooks(root, urls):
            raise GitHubError(sprache.t("Das Ziel zum Hochladen liegt im Projekt selbst und startet dabei eigene Programme ({0}). "
                                "Bitte ein anderes Ziel für „origin“ eintragen.", ', '.join(fremd[:5])))

    def _haken_klaeren(self, root: Path, antwort: str = "", urls: list[str] | None = None) -> bool:
        """Dürfen die Hooks des Projekts bei Commit und Hochladen laufen? Beim ersten Mal fragt NeedsConfirm („hooks“);
        antwort: „ja“ oder „nein“ aus dieser Frage."""
        self._ziel_pruefen(root, urls or [])
        stand, h = gitsicher.haken_stand(root, gitsicher.COMMIT_HOOKS | gitsicher.PUSH_HOOKS)
        if stand == "offen":
            if antwort not in ("ja", "nein"):
                raise NeedsConfirm(sprache.t("Dieses Projekt hat eigene Git-Hooks ({0}), die beim Speichern und Hochladen Programme "
                                     "starten.", h['anzeige']), "hooks", info={"ordner": h["anzeige"], "befehle": h["zeilen"]})
            gitsicher.haken_antwort(h, antwort == "ja")
            stand = antwort
        return stand == "ja"

    def _hochladen(self, root: Path, args: list[str], remote: str, refs: list[str], haken: bool, timeout: int,
                   alles: bool = False) -> None:
        """git push; vorher Hook (ohne Schlüssel) und Git LFS (mit), siehe gitsicher.vor_push."""
        urls = gitsicher.adressen(root, remote, hochladen=True)
        self._ziel_pruefen(root, urls)
        ok, text = gitsicher.vor_push(root, remote, urls[0] if urls else remote, refs, self._anmeldung(["push", remote], root)[0],
                                      haken, alles)
        if not ok:
            raise GitHubError(verbergen(text, self.token))
        try:
            self._git(args, root, timeout=timeout)
        except GitHubError as e:
            if not PRIVATE_MAIL.search(str(e)):
                raise
            raise GitHubError(sprache.t("GitHub hat das Hochladen abgelehnt (GH007): In einem Commit steht deine private E-Mail-Adresse. "
                                        "Bitte das Modell, die neutrale GitHub-Adresse zu verwenden, oder ändere die Einstellung auf "
                                        "GitHub unter Settings → Emails. Deine Änderungen sind lokal gespeichert.")) from None

    def clone(self, repo: dict, dest_root: Path | None = None) -> Path:
        """Repository herunterladen. Liegt es schon im Zielordner, wird es nur aktualisiert."""
        dest_root = Path(dest_root or projects_dir())
        dest_root.mkdir(parents=True, exist_ok=True)
        dest = dest_root / repo["name"]
        if (dest / ".git").exists() and not self._same_repo(dest, repo["clone_url"]):
            dest = dest_root / repo.get("full_name", repo["name"]).replace("/", "-")    # gleicher Name, anderer Besitzer
        if (dest / ".git").exists():
            if not self._same_repo(dest, repo["clone_url"]):
                raise GitHubError(sprache.t("Der Ordner {0} gehört schon zu einem anderen Repository.", dest))
            try:
                self._git(["pull", "--ff-only", "-q"], dest, timeout=300)
            except GitHubError:
                pass   # lokale Änderungen o. Ä.: vorhandenen Stand einfach öffnen
            return dest
        if dest.exists() and any(dest.iterdir()):
            raise GitHubError(sprache.t("Der Ordner {0} existiert bereits und ist kein Klon dieses Repositorys.", dest))
        # Erst nebenan: Ein abgebrochener Klon (Zeitlimit, App beendet) gälte sonst beim nächsten Mal als fertig
        teil = dest.with_name(f".{dest.name}.teil")
        _entfernen(teil)
        try:
            self._git(["clone", "-q", repo["clone_url"], str(teil)], dest_root)
            if dest.exists():
                dest.rmdir()                           # leer, siehe oben
            gitsicher.lfs_einrichten(teil)
            ersetzen(teil, dest)
        except OSError as e:
            raise GitHubError(sprache.t("Der Ordner {0} ließ sich nicht anlegen: {1}", dest, e)) from None
        finally:
            _entfernen(teil)
        return dest

    def _same_repo(self, folder: Path, url: str) -> bool:
        """Gehört dieser Klon zu diesem Repository? Ohne „origin“ lässt sich nichts anderes sagen: ja."""
        def kern(u: str) -> str:
            u = re.sub(r"^(https?://([^/@]+@)?|ssh://git@|git@)", "", u.strip()).replace("\\", "/")
            return re.sub(r"(\.git)?/*$", "", u).replace(":", "/").lower()
        try:
            return kern(self._git(["remote", "get-url", "origin"], folder)) == kern(url)
        except GitHubError:
            return True

    def publish(self, root: Path, name: str, private: bool = True, description: str = "",
                secrets_ok: bool = False, hooks: str = "", modelle=None) -> dict:
        """Neues Repository anlegen und den Projektordner dorthin hochladen.

        Bei einem öffentlichen Repository werden vorher Dateien und Geschichte nach Zugangsdaten durchsucht;
        bei Funden wird nur nach Bestätigung (secrets_ok=True) hochgeladen."""
        root = Path(root)
        if not git_available():
            raise GitHubError(sprache.t("Git ist nicht installiert. Bitte Git installieren: https://git-scm.com/downloads"))
        if (root / ".git").exists():
            remotes = self._git(["remote"], root).split()
            if "origin" in remotes:
                url = self._git(["remote", "get-url", "origin"], root).strip()
                raise GitHubError(sprache.t("Das Projekt ist schon mit einem Repository verbunden: {0}", url))
        if not private and not secrets_ok:
            self._check_secrets(root, scan_secrets(root, revs=["HEAD"], token=self.token),
                                sprache.t("Bevor das Projekt öffentlich wird"))
        haken = self._haken_klaeren(root, hooks) if (root / ".git").exists() else False
        if not (root / ".git").exists():     # früher nur bei privaten Repos – öffentliche scheiterten an „git add“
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
            text = sprache.t("Erster Stand (von AI Code Assistant hochgeladen)")
            if modelle and (wer := modelle(None)):
                text = herkunft.unter_commit(text, wer)
            self._git(["commit", "-q", "--allow-empty", "-m", text], root, hooks=haken)
        repo = self.create_repo(name, private, description)
        branch = self._git(["branch", "--show-current"], root).strip() or "main"
        self._git(["remote", "add", "origin", repo["clone_url"]], root)
        self._hochladen(root, ["push", "-q", "-u", "origin", branch], "origin", [branch], haken, 600)
        repo["skipped"] = skipped
        return repo

    def _ensure_identity(self, root: Path) -> None:
        if not self._has_config(root, "user.email"):
            u = self.user()
            self._git(["config", "user.name", u.get("name") or u["login"]], root)
            self._git(["config", "user.email", self.neutrale_mail(u)], root)

    def neutrale_mail(self, u: dict | None = None) -> str:
        """Die Adresse, mit der GitHub Commits dem Konto zuordnet, ohne die echte zu zeigen."""
        u = u or self.user()
        if not (u.get("id") and u.get("login")):
            raise GitHubError(sprache.t("GitHub hat keine Angaben zum Konto geliefert."))
        host = self.web.split("://")[-1].split("/")[0]
        return f"{u['id']}+{u['login']}@users.noreply.{host}"

    def _stage_all(self, root: Path) -> list[str]:
        """Alles vormerken – außer Dateien, die nach Zugangsdaten aussehen oder in einem gesperrten Ordner liegen."""
        self._git(["add", "-A"], root)
        skipped = entmerken(root, lambda args: self._git(args, root))
        aus = [rel + sprache.t(" (eigenes Git-Projekt, das Programme starten würde)") for rel, _ in gitsicher.schlechte_unterprojekte(root)]
        return skipped + aus

    def _need_repo(self, root: Path) -> str:
        if not git_available():
            raise GitHubError(sprache.t("Git ist nicht installiert. Bitte Git installieren: https://git-scm.com/downloads"))
        if not (Path(root) / ".git").exists():
            raise GitHubError(sprache.t("Dieses Projekt ist noch nicht mit GitHub verbunden – zuerst „Auf GitHub veröffentlichen“."))
        if "origin" not in self._git(["remote"], root).split():
            raise GitHubError(sprache.t("Dieses Projekt hat kein GitHub-Repository (Remote „origin“) – zuerst „Auf GitHub veröffentlichen“."))
        return self._git(["branch", "--show-current"], root).strip() or "main"

    # ---------- Zweige & Pull-Requests ----------
    def repo_name(self, root: Path) -> str | None:
        try:
            url = self._git(["remote", "get-url", "origin"], Path(root)).strip()
        except GitHubError:
            return None
        return _repo_aus(url)

    def default_branch(self, root: Path) -> str:
        return default_branch(Path(root)) or "main"

    def find_pr(self, full_name: str, branch: str) -> dict | None:
        owner = full_name.split("/")[0]
        data, _ = self._req("GET", f"/repos/{full_name}/pulls?state=open&head={urllib.parse.quote(owner + ':' + branch)}")
        if data:
            p = data[0]
            return {"number": p["number"], "html_url": p["html_url"], "title": p.get("title", "")}
        return None

    def merged_pr(self, full_name: str, branch: str) -> dict | None:
        """Zuletzt zusammengeführter Pull-Request dieses Zweigs (auch „Squash“), mit Stand und Ziel."""
        owner = full_name.split("/")[0]
        data, _ = self._req("GET", f"/repos/{full_name}/pulls?state=closed&head={urllib.parse.quote(owner + ':' + branch)}")
        done = sorted((p for p in data or [] if p.get("merged_at")), key=lambda p: p["merged_at"])
        if not done:
            return None
        p = done[-1]
        return {"number": p["number"], "html_url": p["html_url"], "title": p.get("title", ""),
                "sha": (p.get("head") or {}).get("sha", ""), "base": (p.get("base") or {}).get("ref", "")}

    def create_pr(self, full_name: str, head: str, base: str, title: str, body: str = "") -> dict:
        p, _ = self._req("POST", f"/repos/{full_name}/pulls", {"title": title, "head": head, "base": base, "body": body})
        return {"number": p["number"], "html_url": p["html_url"], "title": p.get("title", "")}

    def vorschlagen(self, full_name: str, datei: str, neu: str, basis: tuple[str, str], zweig: str, titel: str, text: str = "",
                    kommentar: str = "") -> dict:
        """Pull-Request an ein fremdes Repository: Fork (falls nötig), Zweig genau ab dem Commit basis[1], eine Datei, Pull-Request.
        kommentar kommt danach dazu; klappt nur er nicht, steht das unter „ohne_kommentar“."""
        ich = self.user()["login"]
        fork = full_name
        if full_name.split("/")[0].lower() != ich.lower():
            fork = self._req("POST", f"/repos/{full_name}/forks", {"default_branch_only": True})[0]["full_name"]
        ref = {"ref": f"refs/heads/{zweig}", "sha": basis[1]}
        for versuch in range(FORK_VERSUCHE):
            try:
                self._req("POST", f"/repos/{fork}/git/refs", ref)
                break
            except GitHubError as e:                    # ein neuer Fork braucht einige Sekunden, bis er benutzbar ist
                if e.status not in (404, 409, 422) or versuch == FORK_VERSUCHE - 1:
                    raise
                if e.status == 422 and "exists" in str(e):
                    raise
                time.sleep(FORK_PAUSE)
        pfad = f"/repos/{fork}/contents/{urllib.parse.quote(datei)}"
        alt, _ = self._req("GET", f"{pfad}?ref={urllib.parse.quote(zweig)}")
        self._req("PUT", pfad, {"message": titel, "branch": zweig, "sha": alt["sha"], "content": base64.b64encode(neu.encode("utf-8")).decode()})
        pr = self.create_pr(full_name, f"{fork.split('/')[0]}:{zweig}", basis[0], titel, text)
        if kommentar:
            try:
                self.kommentieren(full_name, pr["number"], kommentar)
            except GitHubError as e:
                pr["ohne_kommentar"] = str(e)
        return pr

    def pr_ergaenzen(self, full_name: str, number: int, neu) -> None:
        """Beschreibung eines Pull-Requests ändern: neu(alter Text) → neuer Text."""
        p, _ = self._req("GET", f"/repos/{full_name}/pulls/{number}")
        alt = p.get("body") or ""
        if (text := neu(alt)) != alt:
            self._req("PATCH", f"/repos/{full_name}/pulls/{number}", {"body": text})

    # ---------- Kommentieren, schließen, mergen (jeder Schritt mit Rückfrage, siehe Toolbox.t_github_action) ----------
    def vorgang(self, full_name: str, number: int) -> dict:
        """Issue oder Pull-Request → {pr, number, title, state, merged, url, text}."""
        if not re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*", full_name or ""):
            raise GitHubError(sprache.t("Repository bitte als besitzer/name angeben."))
        d, _ = self._req("GET", f"/repos/{full_name}/issues/{int(number)}")
        pr = d.get("pull_request")
        return {"pr": pr is not None, "number": d["number"], "title": d.get("title") or "", "state": d.get("state") or "",
                "merged": bool((pr or {}).get("merged_at")), "url": d.get("html_url") or "", "text": d.get("body") or "",
                "labels": [str(x.get("name") if isinstance(x, dict) else x) for x in d.get("labels") or []]}

    def labels(self, full_name: str) -> list[str]:
        """Alle Labels, die es im Repository gibt."""
        return [str(x.get("name") or "") for x in self._alle_seiten(f"/repos/{full_name}/labels")]

    def labels_setzen(self, full_name: str, number: int, dazu: list[str], weg: list[str]) -> None:
        ort = f"/repos/{full_name}/issues/{int(number)}/labels"
        if dazu:
            self._req("POST", ort, {"labels": dazu})
        for name in weg:
            self._req("DELETE", f"{ort}/{urllib.parse.quote(name, safe='')}")

    def pr_stand(self, full_name: str, number: int) -> dict:
        """Was man vor dem Mergen wissen muss: Zweige, Stand (sha), Konflikte, Entwurf, Prüfungen, Art des Merges."""
        p, _ = self._req("GET", f"/repos/{full_name}/pulls/{int(number)}")
        repo, sha = p["base"].get("repo") or {}, p["head"]["sha"]
        art = next((a for a, feld in (("merge", "allow_merge_commit"), ("squash", "allow_squash_merge"), ("rebase", "allow_rebase_merge"))
                    if repo.get(feld)), "merge")
        rot, offen, gruen, egal, bekannt = [], [], 0, 0, True
        try:
            for r in self.ohne_abgeloeste(full_name, sha, self._alle_seiten(f"/repos/{full_name}/commits/{sha}/check-runs", "check_runs")):
                if r.get("status") != "completed" or r.get("conclusion") == "action_required":
                    offen.append(r["name"])
                elif r.get("conclusion") == "success":
                    gruen += 1
                elif r.get("conclusion") in ("neutral", "skipped"):
                    egal += 1
                else:
                    rot.append(r["name"])
            for x in self._alle_seiten(f"/repos/{full_name}/commits/{sha}/status", "statuses"):
                if x.get("state") == "success":
                    gruen += 1
                else:
                    (offen if x.get("state") == "pending" else rot).append(x.get("context") or "?")
        except GitHubError:
            bekannt = False                             # ohne Recht auf die Prüfungen: sagen statt verschweigen
        try:        # Läufe, die noch keine Prüfung angelegt haben: eingereiht oder bei einem Fork auf Freigabe wartend
            laeufe = self._alle_seiten(f"/repos/{full_name}/actions/runs?head_sha={sha}", "workflow_runs")
            alt = self._abgeloest(laeufe)
            for r in laeufe:
                if r.get("check_suite_id") in alt:
                    continue
                name = str(r.get("name") or "GitHub Actions")
                if r.get("conclusion") == "action_required" or r.get("status") == "waiting" or r.get("status") != "completed" and not offen:
                    offen.append(name)
                elif r.get("conclusion") in ("failure", "startup_failure", "timed_out") and not rot:
                    rot.append(name)
        except GitHubError:
            pass                                        # dafür braucht der Schlüssel ein eigenes Recht, viele haben es nicht
        kopf = p["head"].get("repo")
        von = str((kopf or {}).get("full_name") or "").split("/")[0]
        fremd = "repo" in p["head"] and str((kopf or {}).get("full_name") or "").lower() != str(repo.get("full_name") or full_name).lower()
        aenderungen, workflows = [], False
        try:
            urteil: dict[str, str] = {}                 # das letzte Urteil je Person zählt
            for r in self._alle_seiten(f"/repos/{full_name}/pulls/{int(number)}/reviews"):
                if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                    urteil[str((r.get("user") or {}).get("login") or "?")] = r["state"]
            aenderungen = [k for k, v in urteil.items() if v == "CHANGES_REQUESTED"]
            if fremd:                                   # dann bestimmt der Autor mit, was die Prüfungen tun
                workflows = any(str(f.get("filename") or "").startswith(".github/")
                                for f in self._alle_seiten(f"/repos/{full_name}/pulls/{int(number)}/files"))
        except GitHubError:
            pass
        return {"state": p.get("state") or "", "merged": bool(p.get("merged") or p.get("merged_at")), "sha": sha, "head": p["head"]["ref"], "base": p["base"]["ref"], "draft": bool(p.get("draft")),
                "konflikt": p.get("mergeable") is False, "art": art, "rot": rot, "offen": offen, "gruen": gruen, "egal": egal,
                "bekannt": bekannt, "commits": p.get("commits") or 0, "gesperrt": p.get("mergeable_state") == "blocked",
                "aenderungen": aenderungen, "autor": str((p.get("user") or {}).get("login") or ""),
                "fork": (von or "?") if fremd else "", "workflows": workflows}

    @staticmethod
    def _abgeloest(laeufe: list[dict]) -> set:
        """Kennungen der Läufe, nach denen derselbe Workflow zum selben Commit noch einmal lief (check_suite_id)."""
        neueste: dict[tuple, dict] = {}
        for r in laeufe:
            k = (r.get("workflow_id"), r.get("event"))
            if r.get("workflow_id") and r.get("conclusion") not in ("cancelled", "skipped") and int(r.get("id") or 0) > int(neueste.get(k, {}).get("id") or 0):
                neueste[k] = r
        return {r["check_suite_id"] for r in laeufe if r.get("check_suite_id") and r.get("conclusion") != "action_required"
                and int(r.get("id") or 0) < int(neueste.get((r.get("workflow_id"), r.get("event")), {}).get("id") or 0)}

    def ohne_abgeloeste(self, full_name: str, sha: str, pruefungen: list[dict]) -> list[dict]:
        """Startet jemand einen roten Workflow von Hand neu, nennt GitHub beide Ergebnisse. Es zählt nur das letzte, sonst bliebe der
        Pull-Request rot. Nachgefragt wird nur, wenn es eine rote Prüfung mit gleichem Namen mehrfach gibt."""
        namen = [r.get("name") for r in pruefungen]
        if not any(r.get("conclusion") in ("failure", "timed_out", "startup_failure", "cancelled") and namen.count(r.get("name")) > 1 for r in pruefungen):
            return pruefungen
        try:
            alt = self._abgeloest(self._alle_seiten(f"/repos/{full_name}/actions/runs?head_sha={sha}", "workflow_runs"))
        except RateLimited:
            raise
        except GitHubError:
            return pruefungen
        return [r for r in pruefungen if (r.get("check_suite") or {}).get("id") not in alt]

    def _alle_seiten(self, pfad: str, feld: str = "", hoechstens: int = 10) -> list[dict]:
        out: list[dict] = []
        for seite in range(1, hoechstens + 1):
            d, _ = self._req("GET", f"{pfad}{'&' if '?' in pfad else '?'}per_page=100" + (f"&page={seite}" if seite > 1 else ""))
            zeilen = (d.get(feld) if isinstance(d, dict) else None) if feld else d
            zeilen = zeilen if isinstance(zeilen, list) else []
            out += zeilen
            if len(zeilen) < 100:
                break
        return out

    @staticmethod
    def merge_abweichung(alt: dict, neu: dict) -> str:
        """Ist seit der Rückfrage etwas anders, das der Nutzer vor dem Mergen wissen muss? Dann was, sonst „“."""
        if neu["sha"] != alt["sha"]:
            return sprache.t("ein neuer Commit")
        if neu["base"] != alt["base"]:
            return sprache.t("ein anderer Zielzweig: {0}", neu["base"])
        if neu["state"] != "open" and alt["state"] == "open" or neu["draft"] or neu["konflikt"]:
            return sprache.t("er ist geschlossen, ein Entwurf oder hat Konflikte")
        if schlecht := [x for x in neu["rot"] if x not in alt["rot"]] or [x for x in neu["offen"] if x not in alt["offen"]]:
            return sprache.t("Prüfungen: {0}", ", ".join(schlecht[:3]))
        if neu["gesperrt"] and not alt["gesperrt"] or set(neu["aenderungen"]) - set(alt["aenderungen"]) or alt["bekannt"] and not neu["bekannt"]:
            return sprache.t("GitHub sperrt ihn, oder jemand verlangt Änderungen")
        return ""

    def kommentieren(self, full_name: str, number: int, text: str) -> str:
        d, _ = self._req("POST", f"/repos/{full_name}/issues/{int(number)}/comments", {"body": text})
        return d.get("html_url") or ""

    def pr_text_setzen(self, full_name: str, number: int, text: str) -> None:
        self._req("PATCH", f"/repos/{full_name}/pulls/{int(number)}", {"body": text})

    def schliessen(self, full_name: str, number: int, grund: str = "") -> None:
        self._req("PATCH", f"/repos/{full_name}/issues/{int(number)}",
                  {"state": "closed", **({"state_reason": grund} if grund else {})})

    def mergen(self, full_name: str, number: int, sha: str, art: str) -> str:
        """Genau den Stand mergen, den der Nutzer bestätigt hat: Kam inzwischen etwas dazu, lehnt GitHub ab."""
        d, _ = self._req("PUT", f"/repos/{full_name}/pulls/{int(number)}/merge", {"sha": sha, "merge_method": art})
        return str(d.get("sha") or "")[:7]

    def _new_branch_name(self, root: Path, message: str) -> str:
        from . import zweigname
        da = set(self._git(["for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin"], root).split())
        return "ai/" + zweigname.neu(message, lambda n: bool({f"refs/heads/ai/{n}", f"refs/remotes/origin/ai/{n}"} & da))

    def branches(self, root: Path) -> list[dict]:
        """Zweige, zuletzt benutzte zuerst; auch solche, die es bisher nur auf GitHub gibt (ohne Netzwerk)."""
        root = Path(root)
        out: dict[str, dict] = {}
        for local, ref in ((True, "refs/heads"), (False, "refs/remotes/origin")):
            for line in self._git(["for-each-ref", "--sort=-committerdate",
                                   "--format=%(refname)%00%(committerdate:unix)%00%(subject)", ref], root).splitlines():
                name, when, subject = (line.split("\0") + ["", ""])[:3]
                name = name[len(ref) + 1:]
                if name and name != "HEAD":
                    out.setdefault(name, {"name": name, "local": local, "time": int(when or 0), "subject": subject[:120]})
        main = default_branch(root)
        for b in out.values():
            b["default"] = b["name"] == main
        return sorted(out.values(), key=lambda b: (not b["default"], -b["time"]))

    def switch(self, root: Path, branch: str) -> None:
        """Zu einem anderen Zweig wechseln (z. B. zurück zu main) und dessen neuesten Stand holen."""
        root = Path(root)
        if not (root / ".git").exists():
            raise GitHubError(sprache.t("Dieses Projekt hat noch keine Zweige (kein Git)."))
        if branch.startswith("-") or branch not in {b["name"] for b in self.branches(root)}:
            raise GitHubError(sprache.t("Diesen Zweig gibt es nicht."))
        if self._git(["status", "--porcelain"], root).strip():
            raise GitHubError(sprache.t("Es gibt offene Änderungen, die noch in keinem Commit stehen. Bitte zuerst hochladen "
                              "oder rückgängig machen, dann den Zweig wechseln."))
        self._git(["switch", "-q", branch], root)
        try:
            self._git(["pull", "--ff-only", "-q"], root, timeout=300)
        except GitHubError:
            pass

    def push_changes(self, root: Path, message: str, as_pr: bool = False, secrets_ok: bool = False, hooks: str = "",
                     befund=None, modelle=None) -> dict:
        """Alle Änderungen als Commit speichern und zu GitHub hochladen.

        as_pr: auf einem eigenen Zweig hochladen und einen Pull-Request anlegen, statt direkt auf den
        Hauptzweig. Ist man schon auf einem anderen Zweig, wird dort weitergearbeitet.
        modelle: (Dateien) → KI-Modelle, die daran gearbeitet haben; None = kein Hinweis auf App und Modell.
        Ist das Repository öffentlich, wird das Neue vorher nach Zugangsdaten durchsucht (secrets_ok: trotzdem)."""
        root = Path(root)
        branch = self._need_repo(root)
        if not self._git(["branch", "--show-current"], root).strip():
            raise GitHubError(sprache.t("Gerade ist kein Zweig ausgecheckt, sondern ein einzelner Commit. Bitte zuerst einen Zweig "
                              "wählen oder anlegen – sonst gehörte der neue Stand zu keinem Zweig."))
        base = self.default_branch(root)
        if not secrets_ok and self.is_public(root):
            self._check_secrets(root, scan_secrets(root, files=self._pending_files(root),
                                                   revs=["HEAD", "--not", "--remotes=origin"]
                                                   if self._has_commits(root) else [], token=self.token),
                                sprache.t("Das Repository ist öffentlich"))
        has_upstream = bool(gitsicher._config(root, f"branch.{branch}.merge"))
        remote = gitsicher.fern(root, branch, hochladen=True) if has_upstream else "origin"
        haken = self._haken_klaeren(root, hooks, gitsicher.adressen(root, remote, hochladen=True))
        created_branch = None
        if as_pr and branch == base:
            created_branch = self._new_branch_name(root, message)
            self._git(["switch", "-q", "-c", created_branch], root)    # nimmt die offenen Änderungen mit
            branch = created_branch
        self._ensure_identity(root)
        skipped = self._stage_all(root)
        files = [f for f in self._git(["diff", "--cached", "--name-only", "-z"], root).split("\0") if f]
        if files:
            text = (message or "").strip() or sprache.t("Änderungen von AI Code Assistant")
            if modelle and (wer := modelle(files)):    # ohne Beitrag eines Modells steht auch nichts darunter
                text = herkunft.unter_commit(text, wer)
            self._git(["commit", "-q", "-m", text], root,
                      timeout=1800 if haken else 600, hooks=haken)
        if created_branch:
            has_upstream, remote = False, "origin"
        try:
            self._hochladen(root, ["push", "-q", *([] if has_upstream else ["-u", "origin", branch])], remote, [branch], haken, 300)
        except GitHubError as e:
            if "rejected" in str(e) or "fetch first" in str(e) or "non-fast-forward" in str(e):
                raise GitHubError(sprache.t("Auf GitHub gibt es einen neueren Stand. Bitte zuerst „Neuesten Stand holen“, "
                                  "dann erneut hochladen. (Deine Änderungen sind lokal gespeichert.)")) from None
            raise
        res = {"committed": len(files), "files": files[:50], "skipped": skipped, "branch": branch, "base": base,
               "new_branch": created_branch, "pr": None, "pr_error": None}
        full = self.repo_name(root)
        if branch != base and full and self.token:
            try:
                res["pr"] = self.find_pr(full, branch)
                if not res["pr"] and as_pr:
                    title = (message or "").strip() or sprache.t("Änderungen aus {0}", branch)
                    text = sprache.t("Von AI Code Assistant hochgeladen. Bitte prüfen, bevor du zusammenführst.")
                    extra = befund(files) if befund else ""       # Befund der Beweisprüfung (Sprint 24)
                    text = f"{text}\n\n{extra}" if extra else text
                    if vorlage := prvorlage.finden(root):         # wie auf GitHub im Browser: unausgefüllt darunter
                        text = f"{text}\n\n{vorlage[1]}"
                    if modelle and (commits := herkunft.aus_commits(root, base)):
                        text = herkunft.unter_pr(text, [m for c in commits for m in c])
                    res["pr"] = self.create_pr(full, branch, base, title[:120], text)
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
                raise GitHubError(sprache.t("Du hast lokale Änderungen an denselben Dateien. Bitte zuerst hochladen "
                                  "oder die Änderungen rückgängig machen.")) from None
            if "Not possible to fast-forward" in t or "diverging" in t or "divergent" in t:
                raise GitHubError(sprache.t("Lokal und auf GitHub gibt es unterschiedliche neue Stände. Das muss von Hand "
                                  "zusammengeführt werden (z. B. mit „git pull“ im Terminal).")) from None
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
        r = gitsicher.run(["config", key], root, text=True)
        return r.returncode == 0 and bool(r.stdout.strip())

    def _has_commits(self, root: Path) -> bool:
        r = gitsicher.run(["rev-parse", "--verify", "-q", "HEAD"], root)
        return r.returncode == 0

    # ---------- Sicherheitsprüfung (B1) ----------
    def _check_secrets(self, root: Path, res: dict, why: str) -> None:
        if res["findings"]:
            n = len(res["findings"])
            raise NeedsConfirm(sprache.t("{0}: mögliche Zugangsdaten gefunden – {1} Fundstelle{2} ({3}). Bitte prüfen – hochgeladen "
                                 "wird erst nach Bestätigung.", why, n, '' if n == 1 else 'n', summarize_findings(res['findings'])), "secrets",
                               findings=res["findings"], info={"scanned_files": res["scanned_files"],
                                                               "scanned_blobs": res["scanned_blobs"]})

    def _pending_files(self, root: Path) -> list[str]:
        """Dateien, die beim nächsten Hochladen mitgehen würden (geändert, neu oder vorgemerkt)."""
        out = self._git(["ls-files", "-z", "-m", "-o", "--exclude-standard"], root).split("\0")
        out += self._git(["diff", "--cached", "--name-only", "-z"], root).split("\0")
        nie = set(nie_hochladen(root, out))
        return [f for f in dict.fromkeys(out) if f and f not in nie]

    def repo_info(self, full_name: str) -> dict | None:
        """Sichtbarkeit und Grunddaten eines Repositorys (None, wenn die Antwort nicht passt)."""
        data, _ = self._req("GET", f"/repos/{full_name}")
        if not isinstance(data, dict) or "private" not in data:
            return None
        perms = data.get("permissions") or {}
        return {"full_name": data.get("full_name") or full_name, "private": bool(data.get("private")),
                "visibility": data.get("visibility") or ("private" if data.get("private") else "public"),
                "html_url": data.get("html_url") or f"{self.web}/{full_name}",
                "clone_url": data.get("clone_url") or f"{self.web}/{full_name}.git",
                "default_branch": data.get("default_branch") or "main", "size": data.get("size"),
                "archived": bool(data.get("archived")), "can_push": perms.get("push", True)}

    def is_public(self, root: Path) -> bool:
        """Ist das verbundene GitHub-Repository oder das echte Ziel beim Hochladen öffentlich? Unbekannt (offline, kein
        Schlüssel) → False."""
        if not self.token:
            return False
        zweig = gitsicher.run(["branch", "--show-current"], root, text=True).stdout.strip()
        ziele = [_repo_aus(u) for r in {gitsicher.fern(root, zweig, hochladen=True), "origin"}
                 for u in gitsicher.adressen(root, r, hochladen=True)]
        for full in dict.fromkeys([self.repo_name(root), *ziele]):
            try:
                info = self.repo_info(full) if full else None
            except GitHubError:
                continue
            if info and not info["private"]:
                return True
        return False

    # ---------- Bau-Status (B3) ----------
    def build_status(self, full_name: str, branch: str = "") -> dict:
        """Letzter GitHub-Actions-Lauf und neuestes Release."""
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", full_name or ""):
            raise GitHubError(sprache.t("Repository bitte als besitzer/name angeben."))
        q = f"&branch={urllib.parse.quote(branch)}" if branch else ""
        out: dict = {"repo": full_name, "run": None, "release": None, "actions_url": f"{self.web}/{full_name}/actions",
                     "releases_url": f"{self.web}/{full_name}/releases"}
        data, _ = self._req("GET", f"/repos/{full_name}/actions/runs?per_page=1{q}")
        runs = (data or {}).get("workflow_runs") if isinstance(data, dict) else None
        if not runs and branch:          # auf diesem Zweig lief noch nichts: letzter Lauf überhaupt
            data, _ = self._req("GET", f"/repos/{full_name}/actions/runs?per_page=1")
            runs = (data or {}).get("workflow_runs") if isinstance(data, dict) else None
        if runs:
            r = runs[0]
            out["run"] = {"name": r.get("name") or r.get("display_title") or "Workflow",
                          "title": r.get("display_title") or "", "status": r.get("status"),
                          "conclusion": r.get("conclusion"), "html_url": r.get("html_url"),
                          "branch": r.get("head_branch"), "event": r.get("event"),
                          "sha": (r.get("head_sha") or "")[:7],
                          "time": r.get("updated_at") or r.get("created_at")}
            out["run"]["text"] = run_text(out["run"]["status"], out["run"]["conclusion"])
        try:
            rel, _ = self._req("GET", f"/repos/{full_name}/releases/latest")
            if isinstance(rel, dict) and rel.get("tag_name"):
                out["release"] = {"tag": rel["tag_name"], "name": rel.get("name") or rel["tag_name"],
                                  "html_url": rel.get("html_url"), "time": rel.get("published_at") or rel.get("created_at"),
                                  "prerelease": bool(rel.get("prerelease"))}
        except GitHubError as e:
            if e.status != 404:          # 404 = noch kein Release
                raise
        return out

    # ---------- Projekt umziehen (B4) ----------
    def move(self, root: Path, target: str, public_ok: bool = False, secrets_ok: bool = False,
             hooks: str = "") -> dict:
        """Projekt mit kompletter Geschichte in ein anderes, leeres Repository umziehen.

        Das bisherige Remote „origin“ bleibt als „alt“ erhalten; gelöscht oder archiviert wird nichts."""
        root = Path(root)
        branch = self._need_repo(root)
        target = (target or "").strip().strip("/")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", target):
            raise GitHubError(sprache.t("Ziel bitte als besitzer/name angeben."))
        if not self._has_commits(root):
            raise GitHubError(sprache.t("Das Projekt hat noch keinen gespeicherten Stand, der umziehen könnte."))
        current = self.repo_name(root)
        if current and current.lower() == target.lower():
            raise GitHubError(sprache.t("Das Projekt liegt schon in diesem Repository."))
        info = self.repo_info(target)
        if not info:
            raise GitHubError(sprache.t("Repository {0} nicht gefunden.", target))
        if info["archived"]:
            raise GitHubError(sprache.t("{0} ist archiviert (nur lesbar) – bitte ein anderes Ziel wählen.", target))
        if info["can_push"] is False:
            raise GitHubError(sprache.t("Du darfst in {0} nicht hochladen.", target))
        url = info["clone_url"]
        if self._git(["ls-remote", "--heads", "--tags", url], root, timeout=120).strip():
            raise GitHubError(sprache.t("{0} ist nicht leer. Umziehen geht nur in ein leeres Repository (auf GitHub neu anlegen, "
                                "ohne README, Lizenz oder .gitignore).", target))
        if not info["private"] and not public_ok:
            raise NeedsConfirm(sprache.t("{0} ist ÖFFENTLICH: Jeder kann danach den Code und die komplette Geschichte sehen. Bitte "
                                 "bestätigen.", target), "public", info={"target": target, "html_url": info["html_url"]})
        haken = self._haken_klaeren(root, hooks, [url])
        try:                             # neueste Stände vom alten Repo holen, damit alles mitkommt
            self._git(["fetch", "-q", "origin"], root, timeout=300)
        except GitHubError:
            pass                         # altes Repo nicht erreichbar: lokaler Stand reicht
        revs = ["--branches", "--tags", "--remotes=origin"]
        if not info["private"] and not secrets_ok:
            self._check_secrets(root, scan_secrets(root, files=[], revs=revs, token=self.token),
                                sprache.t("{0} ist öffentlich", target))
        local = [b for b in self._git(["for-each-ref", "--format=%(refname:strip=2)", "refs/heads"], root).split() if b]
        remote = [b for b in self._git(["for-each-ref", "--format=%(refname:strip=3)", "refs/remotes/origin"],
                                       root).split() if b and b != "HEAD"]
        refspecs = [f"refs/heads/{b}:refs/heads/{b}" for b in local]
        refspecs += [f"refs/remotes/origin/{b}:refs/heads/{b}" for b in remote if b not in local]
        tags = [t for t in self._git(["tag", "--list"], root).split() if t]
        self._hochladen(root, ["push", "-q", url, *refspecs, *([f"refs/tags/*:refs/tags/*"] if tags else [])], url, local, haken,
                        1200, alles=True)
        base = self.default_branch(root)
        # Remotes umstellen: altes bleibt als „alt“ (bzw. „alt-2“ …) erhalten
        names = set(self._git(["remote"], root).split())
        old_name, i = "alt", 2
        while old_name in names:
            old_name, i = f"alt-{i}", i + 1
        old_url = self._git(["remote", "get-url", "origin"], root).strip()
        self._git(["remote", "rename", "origin", old_name], root)
        self._git(["remote", "add", "origin", url], root)
        try:
            self._git(["fetch", "-q", "origin"], root, timeout=300)
            for b in local:
                self._git(["branch", "-q", f"--set-upstream-to=origin/{b}", b], root)
            self._git(["remote", "set-head", "origin", base], root)
        except GitHubError:
            pass
        if info["default_branch"] != base:
            try:                         # Hauptzweig auf GitHub wie bisher
                self._req("PATCH", f"/repos/{target}", {"default_branch": base})
            except GitHubError:
                pass
        dirty = bool(self._git(["status", "--porcelain"], root).strip())
        return {"target": target, "html_url": info["html_url"], "private": info["private"],
                "branches": len(local) + len([b for b in remote if b not in local]), "tags": len(tags),
                "old_remote": old_name, "old_url": _strip_url(old_url), "branch": branch,
                "uncommitted": dirty}


def _repo_aus(url: str) -> str | None:
    """„besitzer/name“ aus einer GitHub-Adresse."""
    m = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


def _strip_url(url: str) -> str:
    return re.sub(r"//[^/@]+@", "//", url or "")


def run_text(status: str | None, conclusion: str | None) -> str:
    """GitHub-Actions-Zustand in einfachen Worten."""
    if status and status != "completed":
        return {"queued": sprache.t("wartet"), "waiting": sprache.t("wartet"), "pending": sprache.t("wartet"), "requested": sprache.t("wartet"),
                "in_progress": sprache.t("läuft")}.get(status, sprache.t("läuft"))
    return {"success": sprache.t("erfolgreich"), "failure": sprache.t("fehlgeschlagen"), "cancelled": sprache.t("abgebrochen"),
            "skipped": sprache.t("übersprungen"), "timed_out": sprache.t("Zeitüberschreitung"), "action_required": sprache.t("wartet auf Freigabe"),
            "neutral": sprache.t("fertig"), "startup_failure": sprache.t("konnte nicht starten"),
            "stale": sprache.t("veraltet")}.get(conclusion or "", conclusion or sprache.t("unbekannt"))


# ---------------------------------------------------------------- Zugangsdaten finden (B1)
SECRET_RULES: list[tuple[str, re.Pattern]] = [
    ("GitHub-Schlüssel", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,255}|github_pat_[A-Za-z0-9_]{40,255})\b")),
    ("OpenAI-Schlüssel", re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}")),
    ("Anthropic-Schlüssel", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("AWS-Zugangsschlüssel", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b")),
    ("Privater Schlüssel", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")),
    ("Google-API-Schlüssel", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack-Schlüssel", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("Stripe-Schlüssel", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("GitLab-Schlüssel", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("Hugging-Face-Schlüssel", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("npm-Schlüssel", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("Passwort in einer Adresse", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@\"']+:([^\s:/@\"']{3,})@[\w.-]+")),
    ("Passwort/Schlüssel im Code", re.compile(
        r"""(?i)\b[\w-]*(?:password|passwort|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|private[_-]?key)\b["']?\s*[:=]\s*["']([^"'\s]{8,})["']""")),
]
ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")
PLACEHOLDER = re.compile(r"(?i)^(?:x{3,}|\*{3,}|\.{3}|<.*>|\$\{?.*|%.*%|your|dein|ihr|example|beispiel|changeme|"
                         r"placeholder|dummy|test|none|null|todo|\{\{.*)")
SCAN_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".mypy_cache",
                  ".pytest_cache", ".tox", ".idea", ".vs"}
MAX_SCAN_BYTES = 1_000_000


def _mask(value: str) -> str:
    v = value.strip()
    if v.startswith("-----BEGIN"):
        return v
    keep = 4 if len(v) > 10 else 1
    return sprache.t("{0}…({1} Zeichen)", v[:keep], len(v))


def _is_env_file(path: str) -> bool:
    name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def scan_text(path: str, text: str) -> list[dict]:
    """Sucht in einem Dateiinhalt nach Zugangsdaten. Der gefundene Wert wird nur gekürzt zurückgegeben."""
    out: list[dict] = []
    env = _is_env_file(path)
    for no, line in enumerate(text.splitlines(), 1):
        if len(line) > 5000:
            line = line[:5000]
        for kind, rx in SECRET_RULES:
            for m in rx.finditer(line):
                value = m.group(m.lastindex or 0) if m.lastindex else m.group(0)
                if kind in ("Passwort/Schlüssel im Code", sprache.t("Passwort in einer Adresse")) and PLACEHOLDER.match(value):
                    continue
                out.append({"file": path, "line": no, "kind": sprache.t(kind), "preview": _mask(value)})
                break
        if env and not line.lstrip().startswith("#"):
            m = ENV_LINE.match(line)
            if m and m.group(2).strip("'\" ") and not PLACEHOLDER.match(m.group(2).strip("'\" ")) and \
                    not any(f["line"] == no for f in out):
                out.append({"file": path, "line": no, "kind": sprache.t(".env-Eintrag"),
                            "preview": f"{m.group(1)}={_mask(m.group(2).strip(chr(39) + chr(34)))}"})
    return out


def _git_out(root: Path, args: list[str], inp: bytes | None = None, timeout: int = 120) -> bytes:
    r = gitsicher.run(args, root, input=inp, timeout=timeout)
    return r.stdout if r.returncode == 0 else b""


def _worktree_files(root: Path) -> list[str]:
    if (root / ".git").exists():
        out = _git_out(root, ["ls-files", "-z", "-c", "-o", "--exclude-standard"]).decode("utf-8", "replace")
        return [f for f in out.split("\0") if f]
    files = []
    for dirpath, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SCAN_SKIP_DIRS]
        for n in names:
            files.append(os.path.relpath(os.path.join(dirpath, n), root).replace(os.sep, "/"))
    return files


def scan_secrets(root: Path, files: list[str] | None = None, revs: list[str] | None = None,
                 token: str = "", limit_files: int = 20000) -> dict:
    """Dateien und Git-Geschichte nach Schlüsseln und Zugangsdaten durchsuchen.

    files: zu prüfende Dateien (relativ); None = alle Dateien, die hochgeladen würden.
    revs:  Bereich der Geschichte für `git rev-list` (z. B. ["HEAD"] oder ["--all"]); None/[] = keine Geschichte.
    Dateien, die ohnehin nie hochgeladen werden (SECRET_PATTERNS, gesperrte Ordner), zählen im Arbeitsordner nicht –
    in der Geschichte schon, denn dort gehen sie mit."""
    root = Path(root)
    found: dict[tuple, dict] = {}
    scanned_files = scanned_blobs = 0
    truncated = False

    def add(f: dict, where: str, commit: str = ""):
        key = (f["file"], f["kind"], f["preview"])
        if key in found:
            found[key]["where"] = sorted(set(found[key]["where"]) | {where})
            if commit and not found[key].get("commit"):
                found[key]["commit"] = commit
            return
        found[key] = {**f, "where": [where], **({"commit": commit} if commit else {})}

    for rel in sperre.ohne(root, _worktree_files(root) if files is None else files):
        if SECRET_PATTERNS.search(rel):
            continue
        if scanned_files >= limit_files:
            truncated = True
            break
        p = root / rel
        try:
            if not p.is_file() or p.stat().st_size > MAX_SCAN_BYTES:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8000]:
            continue
        scanned_files += 1
        for f in scan_text(rel, data.decode("utf-8", "replace")):
            add(f, "datei")

    if revs and (root / ".git").exists():
        objs = _git_out(root, ["rev-list", "--objects", *revs], timeout=300).decode("utf-8", "replace")
        paths: dict[str, str] = {}
        for ln in objs.splitlines():
            sha, _, path = ln.partition(" ")
            if path and sha not in paths:
                paths[sha] = path
        if paths:
            check = _git_out(root, ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
                             "\n".join(paths).encode(), timeout=300).decode()
            blobs = []
            for ln in check.splitlines():
                parts = ln.split()
                if len(parts) == 3 and parts[1] == "blob":
                    blobs.append((parts[0], int(parts[2])))
            if len(blobs) > limit_files:
                blobs, truncated = blobs[:limit_files], True
            hits: list[tuple[str, dict]] = []
            nie = set(nie_hochladen(root, {paths[sha] for sha, _ in blobs}))
            for sha, size in blobs:
                path = paths[sha]
                if path in nie:
                    hits.append((sha, {"file": path, "line": 0, "kind": sprache.t("Datei mit Zugangsdaten"),
                                       "preview": path.rsplit("/", 1)[-1]}))
            # Inhalte in Paketen lesen
            want = [(s, n) for s, n in blobs if n <= MAX_SCAN_BYTES]
            for i in range(0, len(want), 500):
                chunk = want[i:i + 500]
                raw = _git_out(root, ["cat-file", "--batch"], "\n".join(s for s, _ in chunk).encode(), timeout=300)
                pos = 0
                for sha, size in chunk:
                    nl = raw.find(b"\n", pos)
                    if nl < 0:
                        break
                    body = raw[nl + 1: nl + 1 + size]
                    pos = nl + 1 + size + 1
                    scanned_blobs += 1
                    if b"\0" in body[:8000]:
                        continue
                    for f in scan_text(paths[sha], body.decode("utf-8", "replace")):
                        hits.append((sha, f))
            commits: dict[str, str] = {}
            for sha, f in hits:
                if sha not in commits and len(commits) < 30:
                    seen = _git_out(root, ["log", "--all", "--format=%h", f"--find-object={sha}"]).decode().split()
                    commits[sha] = seen[-1] if seen else ""      # ältester Commit: dort kam es hinein
                add(f, "geschichte", commits.get(sha, ""))

    findings = list(found.values())
    if token:                            # eigener Schlüssel: nie in einer Ausgabe zeigen
        for f in findings:
            f["preview"] = f["preview"].replace(token, "***")
    findings.sort(key=lambda f: (f["file"], f["line"]))
    return {"findings": findings[:200], "total": len(findings), "scanned_files": scanned_files,
            "scanned_blobs": scanned_blobs, "truncated": truncated}


def summarize_findings(findings: list[dict], n: int = 3) -> str:
    parts = [f"{f['kind']} in {f['file']}" + (f":{f['line']}" if f.get("line") else "") for f in findings[:n]]
    more = len(findings) - n
    return ", ".join(parts) + (sprache.t(" und {0} weitere", more) if more > 0 else "")


# ---------------------------------------------------------------- Lizenz (B2)
LICENSE_DIR = Path(__file__).with_name("lizenzen")
LICENSES = {
    "proprietaer": {"titel": "Proprietär (alle Rechte vorbehalten)", "datei": "proprietaer.txt", "spdx": None,
                    "hinweis": "Niemand darf den Code ohne deine Erlaubnis nutzen, kopieren oder verändern."},
    "mit": {"titel": "MIT", "datei": "MIT.txt", "spdx": "MIT",
            "hinweis": "Sehr offen: Jeder darf alles damit machen, solange der Hinweis auf dich erhalten bleibt."},
    "apache": {"titel": "Apache 2.0", "datei": "Apache-2.0.txt", "spdx": "Apache-2.0",
               "hinweis": "Offen wie MIT, regelt zusätzlich Patente und Änderungshinweise."},
}
LICENSE_FILES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "COPYING.md")
APACHE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"   # apache.org/licenses/LICENSE-2.0.txt


def license_text(kind: str, name: str, year: str | int, project: str = "") -> str:
    if kind not in LICENSES:
        raise GitHubError(sprache.t("Unbekannte Lizenz."))
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise GitHubError(sprache.t("Bitte den Namen des Rechteinhabers angeben (du selbst oder deine Firma)."))
    if len(name) > 120 or re.search(r"[<>{}\[\]]", name):
        raise GitHubError(sprache.t("Der Name enthält ungültige Zeichen."))
    year = str(year or "").strip()
    if not re.fullmatch(r"(19|20)\d\d(\s*[-–]\s*(19|20)\d\d)?", year):
        raise GitHubError(sprache.t("Bitte ein gültiges Jahr angeben, z. B. 2026."))
    text = (LICENSE_DIR / LICENSES[kind]["datei"]).read_text(encoding="utf-8")
    if kind == "apache":
        return text.replace("Copyright [yyyy] [name of copyright owner]", f"Copyright {year} {name}")
    return text.replace("{jahr}", year).replace("{name}", name).replace("{projekt}", project.strip() or sprache.t("Diese Software"))


def license_info(root: Path) -> dict:
    """Vorhandene Lizenzdatei und grob ihre Art."""
    root = Path(root)
    for n in LICENSE_FILES:
        p = root / n
        if p.is_file():
            try:
                head = p.read_text(encoding="utf-8", errors="replace")[:3000]
            except OSError:
                head = ""
            kind = ("apache" if "Apache License" in head and "Version 2.0" in head else
                    "mit" if re.search(r"\bMIT License\b|Permission is hereby granted, free of charge", head) else
                    "proprietaer" if re.search(r"(?i)propriet|alle rechte vorbehalten|all rights reserved", head) else
                    "andere")
            m = re.search(r"Copyright\s*(?:\(c\)|©)?\s*((?:19|20)\d\d(?:\s*[-–]\s*(?:19|20)\d\d)?)\s+([^\n.]+)", head)
            return {"file": n, "kind": kind, "titel": sprache.t(LICENSES.get(kind, {}).get("titel", "andere Lizenz")),
                    "year": m.group(1) if m else None, "holder": m.group(2).strip() if m else None}
    return {"file": None, "kind": None}


def add_license(root: Path, kind: str, name: str, year: str | int, overwrite: bool = False) -> dict:
    """LICENSE-Datei aus einer geprüften Vorlage schreiben (wird beim nächsten Hochladen mitgenommen)."""
    root = Path(root)
    text = license_text(kind, name, year, project=root.name)
    have = license_info(root)
    if have["file"] and not overwrite:
        raise NeedsConfirm(sprache.t("Es gibt schon eine Lizenzdatei ({0}, {1}). Ersetzen?", have['file'], have['titel']),
                           "overwrite", info=have)
    if have["file"] and have["file"] != "LICENSE":
        (root / have["file"]).unlink()
    (root / "LICENSE").write_text(text, encoding="utf-8", newline="\n")
    return {"file": "LICENSE", "kind": kind, "titel": sprache.t(LICENSES[kind]["titel"]), "replaced": have["file"]}
