"""Lokaler App-Server: liefert die Oberfläche aus und verbindet sie mit dem Agenten.

Sicherheit: Der Server lauscht nur auf 127.0.0.1. Jede API-Anfrage braucht ein
pro Start zufällig erzeugtes Token, das nur die eigene Oberfläche kennt. So kann
keine fremde Webseite im Browser über localhost Befehle auslösen.
"""
from __future__ import annotations

import json
import os
import queue
import secrets
import string
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, compare, github, hardware, ollama_tuning, speed, updater
from .agent import Agent
from .tools import TOOL_SPECS
from .backends import BackendError, fit_context, make_backend
from .config import PROFILES, Settings, default_ctx
from .project import Project

UI_DIR = Path(__file__).parent / "ui"
_UI_CACHE: dict[str, bytes] = {}


def _ui_file(name: str) -> bytes:
    """UI-Dateien einmal lesen und behalten: Ein Update ersetzt die Dateien auf der Platte,
    die laufende Version soll aber ihre eigene, dazu passende Oberfläche ausliefern."""
    if name not in _UI_CACHE:
        _UI_CACHE[name] = (UI_DIR / name).read_bytes()
    return _UI_CACHE[name]
STATIC = {"/app.js": "application/javascript", "/style.css": "text/css", "/logo.svg": "image/svg+xml"}


class EventBus:
    def __init__(self):
        self.clients: list[queue.Queue] = []
        self.log: list[dict] = []
        self.lock = threading.Lock()

    def publish(self, ev: dict):
        with self.lock:
            if ev.get("type") not in ("pull", "index", "speed", "update"):
                self.log.append(ev)
                if len(self.log) > 20000:
                    self.log = self.log[-15000:]
            for q in self.clients:
                q.put(ev)

    def subscribe(self, replay: bool) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self.lock:
            if replay:
                for ev in self.log:
                    q.put(ev)
            self.clients.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)

    def clear(self):
        with self.lock:
            self.log = []


class App:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.token = secrets.token_urlsafe(24)
        self.bus = EventBus()
        self.backend = make_backend(self.settings)
        self.project: Project | None = None
        self.agent: Agent | None = None
        self.hardware: dict | None = None
        self.pulling: dict | None = None
        self.indexing = False
        self.native_window = False
        self.speedtesting = False
        self.comparing = False
        self.compare_stop = False
        self.compare_last: dict | None = None   # letztes Ergebnis des Modellvergleichs
        self.update = {"status": "idle", "current": __version__}
        self.gh_user: dict | None = None      # verbundenes GitHub-Konto
        self.gh_error: str | None = None
        self.lock = threading.Lock()
        threading.Thread(target=self._detect_hw, daemon=True).start()

    def _detect_hw(self):
        self.hardware = hardware.detect()

    # ---------- Zustand ----------
    def state(self) -> dict:
        st = self.backend.status()
        models = []
        if st.get("running"):
            try:
                models = self.backend.list_models()
                if self.backend.name == "ollama":
                    for m in models:
                        m["thinking"] = "thinking" in self.backend.capabilities(m["name"])
            except BackendError:
                pass
        s = self.settings
        return {
            "version": __version__,
            "settings": {k: s.get(k) for k in ("backend", "ollama_url", "openai_url", "model", "num_ctx",
                                                "tool_mode", "permission_mode", "max_steps",
                                                "command_timeout", "recent_projects", "auto_update", "think")},
            "profiles": PROFILES,
            "hardware": self.hardware,
            "backend": {"name": self.backend.name, **st},
            "models": models,
            "project": None if not self.project else {
                "path": str(self.project.root), "name": self.project.root.name,
                "files": len(self.project.files), "indexed": self.project.indexed,
                "index_ms": round(self.project.last_index_ms), "indexing": self.indexing,
                "test_command": self.project.detect_test_command() if self.project.indexed else None,
            },
            "busy": bool(self.agent and self.agent.busy),
            "pulling": self.pulling,
            "ollama_tuning": ollama_tuning.status() if self.backend.name == "ollama" else {"supported": False},
            "compare": {"running": self.comparing, "last": self.compare_last,
                        "tasks": [{"id": t["id"], "titel": t["titel"], "prompt": t["prompt"]} for t in compare.TASKS],
                        "suggestions": compare.SUGGESTIONS},
            "native_window": self.native_window,
            "session_stats": self.agent.session_stats if self.agent else None,
            "github": {"connected": bool(s.get("github_token")) and self.gh_user is not None,
                       "token_set": bool(s.get("github_token")), "user": self.gh_user, "error": self.gh_error,
                       "git": github.git_available(), "token_url": github.TOKEN_URL,
                       # Fein abgestufte Schlüssel sehen nur die beim Erstellen ausgewählten Repos
                       "limited_token": str(s.get("github_token") or "").startswith("github_pat_") or bool(
                           self.gh_user and self.gh_user.get("scopes") is not None
                           and "repo" not in self.gh_user["scopes"]),
                       "projects_dir": str(github.projects_dir(create=False))},
            "update": {**self.update, "auto": bool(s.get("auto_update")), "repo": s.get("update_repo"),
                       "token_set": bool(s.get("github_token")), "git": updater.is_git_checkout()},
        }

    def update_settings(self, values: dict):
        old_backend = (self.settings["backend"], self.settings["ollama_url"], self.settings["openai_url"])
        old_ctx, old_model = self.settings["num_ctx"], self.settings["model"]
        clean = {}
        for k, v in values.items():
            if k in ("num_ctx", "max_steps", "command_timeout"):
                try:
                    v = max(1, int(v))
                except (TypeError, ValueError):
                    continue
            clean[k] = v
        # Neues Modell ohne eigene Kontextangabe: wieder beim vollen Kontext anfangen. Sonst bliebe ein
        # Kontext, der für ein größeres Modell verkleinert wurde, auch beim kleineren hängen.
        if clean.get("model") and clean["model"] != old_model and clean.get("num_ctx", old_ctx) == old_ctx:
            clean["num_ctx"] = default_ctx(clean["model"])
        self.settings.update(**clean)
        new_backend = (self.settings["backend"], self.settings["ollama_url"], self.settings["openai_url"])
        if "github_token" in clean or "update_repo" in clean or clean.get("auto_update"):
            self.start_update_check()
        if "think" in clean and hasattr(self.backend, "think"):
            self.backend.think = clean["think"] is not False
        if new_backend != old_backend:
            self.backend = make_backend(self.settings)
            if self.agent:
                self.agent.backend = self.backend
        if self.agent and (old_ctx != self.settings["num_ctx"] or new_backend != old_backend
                           or "tool_mode" in clean):
            self.agent.system = None
            self.agent.native_tools = self.settings["tool_mode"] != "text" and not (
                self.settings["tool_mode"] == "auto" and self.backend.name == "openai")
        if self.settings["model"] and (self.settings["model"] != old_model or old_ctx != self.settings["num_ctx"]
                                       or new_backend != old_backend):
            threading.Thread(target=self.warmup, daemon=True).start()

    def warmup(self):
        """Modell mit der eingestellten Kontextgröße laden (sonst lädt Ollama beim ersten Auftrag neu)."""
        if not self.settings["model"]:
            return
        if self.backend.name == "ollama" and self.settings.get("auto_ctx", True) and not self.comparing:
            model, ctx = self.settings["model"], int(self.settings["num_ctx"])
            try:
                fitted, gpu = fit_context(self.backend, model, ctx)
            except Exception:  # noqa: BLE001
                fitted, gpu = ctx, None
            if fitted != ctx and self.settings["model"] == model:
                self.settings.update(num_ctx=fitted)
                if self.agent:
                    self.agent.system = None
                self.bus.publish({"type": "notice_global", "text":
                                  f"Kontext für {model} auf {fitted:,} Token verkleinert, damit das Modell ganz in den "
                                  "Grafikspeicher passt (sonst schreibt es mehrfach langsamer).".replace(",", ".")})
        agent = self.agent
        if agent is not None:
            agent.warmup()
        else:
            self.backend.warmup(self.settings["model"], int(self.settings["num_ctx"]))

    # ---------- Projekt ----------
    def open_project(self, path: str):
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        proj = Project(path)
        with self.lock:
            self.project = proj
            self.agent = None
            self.indexing = True
        self.settings.add_recent_project(str(proj.root))
        self.bus.clear()
        self.bus.publish({"type": "project", "path": str(proj.root), "name": proj.root.name})

        def work():
            t0 = time.perf_counter()
            self.bus.publish({"type": "index", "status": "running"})
            info = proj.refresh()
            with self.lock:
                if self.project is proj:
                    self.agent = Agent(proj, self.backend, self.settings, self.bus.publish)
                    self.indexing = False
            self.bus.publish({"type": "index", "status": "done", **info,
                              "ms": round((time.perf_counter() - t0) * 1000)})
            if self.settings["model"]:
                self.warmup()

        threading.Thread(target=work, daemon=True).start()

    def new_chat(self):
        if self.project is None:
            return
        if self.agent and self.agent.busy:
            raise ValueError("Bitte zuerst die laufende Aufgabe stoppen.")
        self.agent = Agent(self.project, self.backend, self.settings, self.bus.publish)
        self.bus.clear()
        self.bus.publish({"type": "project", "path": str(self.project.root), "name": self.project.root.name})

    # ---------- Modell laden ----------
    def pull(self, model: str):
        if self.pulling and not self.pulling.get("done"):
            raise ValueError("Es läuft bereits ein Download.")
        self.pulling = {"model": model, "status": "startet", "completed": 0, "total": 0, "done": False}

        def work():
            last = 0.0

            def prog(msg):
                nonlocal last
                if msg.get("total"):
                    self.pulling.update(total=msg["total"], completed=msg.get("completed", 0))
                self.pulling["status"] = msg.get("status", "")
                now = time.time()
                if now - last > 0.25:
                    last = now
                    self.bus.publish({"type": "pull", **self.pulling})
            try:
                self.backend.pull(model, prog)
                self.pulling.update(done=True, status="fertig")
                prof = next((p for p in PROFILES if p["model"] == model), None)
                upd = {"model": model}
                if prof:
                    upd["num_ctx"] = prof["num_ctx"]
                self.update_settings(upd)
            except BackendError as e:
                self.pulling.update(done=True, error=str(e), status="Fehler")
            self.bus.publish({"type": "pull", **self.pulling})

        threading.Thread(target=work, daemon=True).start()

    # ---------- Updates ----------
    def _set_update(self, **kw):
        self.update = {"current": __version__, **kw}
        self.bus.publish({"type": "update", **self.update})

    def start_update_check(self, install: bool | None = None):
        if self.update.get("status") in ("checking", "installing"):
            return
        threading.Thread(target=self.check_update, args=(install,), daemon=True).start()

    def check_update(self, install: bool | None = None):
        s = self.settings
        if self.update.get("status") == "installed":
            return
        self._set_update(status="checking")
        try:
            info = updater.check(s["update_repo"], s.get("github_token") or "", s["update_api"])
        except updater.UpdateError as e:
            if str(e) == "kein_zugriff":
                return self._set_update(status="no_access", message=(
                    "GitHub verweigert den Zugriff. Für ein privates Repository wird ein Zugangsschlüssel "
                    "benötigt (⚙ → Updates)." if not s.get("github_token") else
                    "Der GitHub-Schlüssel ist ungültig oder hat keinen Lesezugriff auf das Repository."))
            return self._set_update(status="error", message=str(e))
        if not info["available"]:
            return self._set_update(status="current", latest=info["latest"])
        if install is None:
            install = bool(s.get("auto_update"))
        if not install:
            return self._set_update(status="available", latest=info["latest"])
        self.install_update(info["latest"])

    def install_update(self, latest: str | None = None):
        s = self.settings
        self._set_update(status="installing", latest=latest)
        try:
            res = updater.install(s["update_repo"], s.get("github_token") or "", s["update_api"])
        except (updater.UpdateError, OSError, subprocess.SubprocessError) as e:
            return self._set_update(status="error", latest=latest, message=f"Update fehlgeschlagen: {e}")
        self._set_update(status="installed", latest=res["version"])

    def restart(self):
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        updater.restart(str(self.project.root) if self.project else None)
        threading.Timer(1.0, lambda: os._exit(0)).start()

    # ---------- GitHub ----------
    def _gh(self) -> github.GitHub:
        return github.GitHub(self.settings.get("github_token") or "", self.settings.get("update_api"))

    def github_refresh_user(self):
        """Verbundenes Konto prüfen (beim Start im Hintergrund)."""
        if not self.settings.get("github_token"):
            self.gh_user, self.gh_error = None, None
            return
        try:
            self.gh_user, self.gh_error = self._gh().user(), None
        except github.GitHubError as e:
            self.gh_user, self.gh_error = None, str(e)

    def github_connect(self, token: str) -> dict:
        token = (token or "").strip()
        if not token:
            raise ValueError("Bitte den Zugangsschlüssel einfügen.")
        try:
            user = github.GitHub(token, self.settings.get("update_api")).user()
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        self.settings.update(github_token=token)
        self.gh_user, self.gh_error = user, None
        if self.agent:
            self.agent.system = None          # Anweisungen nennen das verbundene Konto
        self.start_update_check()
        return user

    def github_disconnect(self):
        self.settings.update(github_token="")
        self.gh_user, self.gh_error = None, None
        if self.agent:
            self.agent.system = None

    def github_repos(self) -> list[dict]:
        try:
            return self._gh().repos()
        except github.GitHubError as e:
            raise ValueError(str(e)) from None

    def github_open(self, full_name: str) -> str:
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        client = self._gh()
        try:
            repo = next((r for r in client.repos() if r["full_name"] == full_name), None)
            if not repo:
                raise ValueError(f"Repository {full_name} nicht gefunden.")
            dest = client.clone(repo)
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        self.open_project(str(dest))
        return str(dest)

    def github_publish(self, name: str, private: bool, description: str = "") -> dict:
        if not self.project:
            raise ValueError("Bitte zuerst ein Projekt öffnen.")
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        try:
            repo = self._gh().publish(self.project.root, name, private, description)
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        self.project.refresh()
        return repo

    # ---------- Geschwindigkeitstest ----------
    def speedtest(self) -> dict:
        if not self.settings["model"]:
            raise ValueError("Bitte zuerst ein Modell auswählen.")
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        if self.speedtesting or self.comparing:
            raise ValueError("Es läuft bereits ein Test.")
        self.speedtesting = True
        try:
            system, tools = (None, TOOL_SPECS)
            if self.agent:
                msgs, tools = self.agent.request_prefix()
                system = msgs[0]["content"]
            res = speed.run(self.backend, self.settings["model"], int(self.settings["num_ctx"]), system, tools,
                            lambda d: self.bus.publish({"type": "speed", **d}))
            res["ollama_version"] = self.backend.status().get("version")
            return res
        finally:
            self.speedtesting = False
            threading.Thread(target=self.warmup, daemon=True).start()

    # ---------- Modellvergleich ----------
    def compare_start(self, models: list[str], quality: bool = False, repeats: int = 1):
        models = [m for m in dict.fromkeys(str(m).strip() for m in models) if m]
        if not models:
            raise ValueError("Bitte mindestens ein Modell auswählen.")
        if self.agent and self.agent.busy:
            raise ValueError("Bitte warten, bis die aktuelle Aufgabe fertig ist.")
        if self.speedtesting or self.comparing:
            raise ValueError("Es läuft bereits ein Test.")
        installed = {m["name"] for m in self.backend.list_models()}
        missing = [m for m in models if compare.split_variant(m)[0] not in installed]
        if missing:
            raise ValueError("Nicht installiert: " + ", ".join(missing) + ". Bitte zuerst herunterladen.")
        self.comparing, self.compare_stop = True, False

        def work():
            results, error = [], None
            try:
                results = compare.run(self.backend, self.settings, models,
                                      self.bus.publish, lambda: self.compare_stop, quality=quality,
                                      repeats=repeats)
            except Exception as e:  # noqa: BLE001
                error = f"{type(e).__name__}: {e}"
            finally:
                self.comparing = False
                self.compare_last = {"results": results, "stopped": self.compare_stop, "error": error,
                                     "time": time.strftime("%d.%m.%Y %H:%M")}
                self.bus.publish({"type": "compare", "phase": "ende", **self.compare_last})
                self.warmup()          # eigenes Modell wieder laden

        threading.Thread(target=work, daemon=True).start()

    # ---------- Speichersparmodus für Ollama ----------
    def enable_ollama_tuning(self) -> str:
        if (self.agent and self.agent.busy) or self.comparing or self.speedtesting:
            raise ValueError("Bitte warten, bis die laufende Aufgabe bzw. der Test fertig ist.")
        msg = ollama_tuning.enable()

        def after():
            for _ in range(60):                  # warten, bis Ollama wieder antwortet
                if self.backend.status().get("running"):
                    break
                time.sleep(1)
            if self.settings["model"]:           # mit vollem Kontext neu anpassen
                self.settings.update(num_ctx=default_ctx(self.settings["model"]))
                if self.agent:
                    self.agent.system = None
            self.warmup()
            self.bus.publish({"type": "notice_global", "text": f"Ollama läuft wieder. Kontext jetzt "
                              f"{int(self.settings['num_ctx']):,} Token.".replace(",", ".")})

        threading.Thread(target=after, daemon=True).start()
        return msg

    # ---------- Chat ----------
    def chat(self, text: str):
        if not self.agent:
            raise ValueError("Bitte zuerst ein Projekt öffnen.")
        if self.agent.busy:
            raise ValueError("AI Code Assistant arbeitet noch. Bitte warten oder stoppen.")
        if self.speedtesting:
            raise ValueError("Der Geschwindigkeitstest läuft noch (ca. 30 Sekunden).")
        if self.comparing:
            raise ValueError("Der Modellvergleich läuft noch. Bitte warten oder ihn abbrechen.")
        if not self.settings["model"]:
            raise ValueError("Bitte zuerst ein Modell auswählen.")
        self.agent.busy = True
        threading.Thread(target=self.agent.run_turn, args=(text,), daemon=True).start()


def browse(path: str) -> dict:
    """Ordnerliste für die eingebaute Ordnerauswahl (wenn kein natives Fenster da ist)."""
    if not path:
        if os.name == "nt":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
            return {"path": "", "parent": None, "dirs": [{"name": d, "path": d} for d in drives]}
        path = str(Path.home())
    p = Path(path).expanduser().resolve()
    dirs = []
    try:
        for c in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if c.is_dir() and not c.name.startswith(".") and c.name not in ("node_modules", "__pycache__"):
                dirs.append({"name": c.name, "path": str(c), "git": (c / ".git").exists()})
    except OSError:
        pass
    parent = str(p.parent) if p.parent != p else ("" if os.name == "nt" else None)
    return {"path": str(p), "parent": parent, "dirs": dirs[:500], "git": (p / ".git").exists()}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        # ---- Helfer ----
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _auth(self, query: dict) -> bool:
            tok = self.headers.get("X-Kern-Token") or (query.get("token") or [""])[0]
            return secrets.compare_digest(tok, app.token)

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                raise ValueError("Anfrage zu groß")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw or b"{}")

        # ---- GET ----
        def do_GET(self):
            if not self._host_ok():
                return self._send(403, b"forbidden", "text/plain")
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/":
                html = _ui_file("index.html").decode("utf-8").replace("__KERN_TOKEN__", app.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if u.path in STATIC:
                return self._send(200, _ui_file(u.path[1:]), STATIC[u.path] + "; charset=utf-8")
            if not u.path.startswith("/api/"):
                return self._send(404, b"not found", "text/plain")
            if not self._auth(q):
                return self._send(401, b"unauthorized", "text/plain")
            if u.path == "/api/state":
                return self._json(app.state())
            if u.path == "/api/github/repos":
                try:
                    return self._json({"ok": True, "repos": app.github_repos()})
                except ValueError as e:
                    return self._json({"ok": False, "error": str(e)}, 400)
            if u.path == "/api/browse":
                return self._json(browse((q.get("path") or [""])[0]))
            if u.path == "/api/events":
                return self._events((q.get("replay") or ["0"])[0] == "1")
            return self._send(404, b"not found", "text/plain")

        def _events(self, replay: bool):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = app.bus.subscribe(replay)
            try:
                self.wfile.write(b": verbunden\n\n")
                self.wfile.flush()
                while True:
                    try:
                        ev = q.get(timeout=15)
                        batch = [ev]
                        while len(batch) < 200:
                            try:
                                batch.append(q.get_nowait())
                            except queue.Empty:
                                break
                        data = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in batch)
                        self.wfile.write(data.encode("utf-8"))
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                app.bus.unsubscribe(q)
                self.close_connection = True

        # ---- POST ----
        def do_POST(self):
            if not self._host_ok():
                return self._send(403, b"forbidden", "text/plain")
            u = urlparse(self.path)
            if not self._auth(parse_qs(u.query)):
                return self._send(401, b"unauthorized", "text/plain")
            try:
                b = self._body()
                p = u.path
                if p == "/api/settings":
                    app.update_settings(b)
                elif p == "/api/project":
                    app.open_project(str(b.get("path", "")))
                elif p == "/api/pull":
                    app.pull(str(b.get("model", "")).strip())
                elif p == "/api/chat":
                    text = str(b.get("text", "")).strip()
                    if not text:
                        raise ValueError("Leere Nachricht")
                    app.chat(text)
                elif p == "/api/stop":
                    if app.agent:
                        app.agent.stop()
                elif p == "/api/permission":
                    if not app.agent or not app.agent.answer_permission(str(b.get("id")), str(b.get("answer"))):
                        raise ValueError("Keine offene Rückfrage")
                elif p == "/api/undo":
                    files = app.agent.undo(str(b.get("turn"))) if app.agent else []
                    app.bus.publish({"type": "undone", "turn": b.get("turn"), "files": files})
                    return self._json({"ok": True, "files": files})
                elif p == "/api/github/connect":
                    return self._json({"ok": True, "user": app.github_connect(str(b.get("token", "")))})
                elif p == "/api/github/disconnect":
                    app.github_disconnect()
                elif p == "/api/github/open":
                    return self._json({"ok": True, "path": app.github_open(str(b.get("full_name", "")))})
                elif p == "/api/github/publish":
                    return self._json({"ok": True, "repo": app.github_publish(
                        str(b.get("name", "")), bool(b.get("private", True)), str(b.get("description", "")))})
                elif p == "/api/open_url":
                    url = str(b.get("url", ""))
                    if not url.startswith("https://github.com/"):
                        raise ValueError("Nur GitHub-Links können geöffnet werden.")
                    import webbrowser
                    webbrowser.open(url)
                elif p == "/api/update/check":
                    app.start_update_check(install=b.get("install"))
                elif p == "/api/update/install":
                    threading.Thread(target=app.install_update, args=(app.update.get("latest"),), daemon=True).start()
                elif p == "/api/restart":
                    app.restart()
                elif p == "/api/speedtest":
                    return self._json({"ok": True, "result": app.speedtest()})
                elif p == "/api/compare":
                    app.compare_start(list(b.get("models") or []), bool(b.get("quality")),
                                      max(1, min(10, int(b.get("repeats") or 1))))
                elif p == "/api/ollama_tuning":
                    return self._json({"ok": True, "message": app.enable_ollama_tuning()})
                elif p == "/api/compare/stop":
                    app.compare_stop = True
                elif p == "/api/new_chat":
                    app.new_chat()
                else:
                    return self._send(404, b"not found", "text/plain")
                return self._json({"ok": True})
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)

    return Handler


def serve(app: App, port: int = 0) -> ThreadingHTTPServer:
    for attempt in range(20):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
            break
        except OSError:
            # fester Port noch belegt (z. B. kurz nach einem Neustart durch ein Update): kurz warten
            if not port or attempt == 19:
                raise
            time.sleep(0.5)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
