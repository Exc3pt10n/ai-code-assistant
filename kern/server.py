"""Lokaler App-Server: liefert die Oberfläche aus und verbindet sie mit dem Agenten.

Sicherheit: Der Server lauscht nur auf 127.0.0.1. Jede API-Anfrage braucht ein
pro Start zufällig erzeugtes Token, das nur die eigene Oberfläche kennt. So kann
keine fremde Webseite im Browser über localhost Befehle auslösen.
"""
from __future__ import annotations

import functools
import json
import shutil
import socket
import sys
import re
import os
import queue
import secrets
import string
import subprocess
import threading
import time
from contextlib import nullcontext
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, abschottung, angebot, anwendungen, attachments, beobachtung, changelog, checkpoint, compare, eichung, freigaben, freigeben, geheim, geplant, github, gitsicher, hardware, herkunft, hook_ereignisse, hooks, kosten, mcp, meldung, nachrichten, nachziehen, notizen, ollama_tuning, plugins, programme, projektregeln, protokoll, prwache, rollen, sessions, skills, speed, sprache, testbefehl, updater, wach, warteschlange, web, website, zeilenkommentar, zurueck, zweig
from .agent import STEER_MAX, SUMMARY_MARK, Agent, needs_write_access
from .tools import ChangeSet, tool_specs
from .backends import BackendError, Cancelled, fit_context, is_cloud_model, make_backend
from . import kontext
from .config import CTX_JE_MODELL, MANY_FILES, Settings, broad_folder, data_dir, default_ctx, free_dir, is_free_dir
from .project import Project, git_info, git_info_reset, git_karte

START_FRIST = 180              # so lange gilt der Code in der Adresse, mit der sich der Browser öffnet (Sekunden)
UI_DIR = Path(__file__).parent / "ui"
_UI_CACHE: dict[str, bytes] = {}


def _ui_file(name: str) -> bytes:
    """UI-Dateien einmal lesen und behalten: Ein Update ersetzt die Dateien auf der Platte,
    die laufende Version soll aber ihre eigene, dazu passende Oberfläche ausliefern."""
    if name not in _UI_CACHE:
        _UI_CACHE[name] = (UI_DIR / name).read_bytes()
    return _UI_CACHE[name]


def _seite() -> str:
    """index.html; die Skripte lesen die Sprache aus dem lang-Attribut."""
    return _ui_file("index.html").decode("utf-8").replace('<html lang="de">', f'<html lang="{sprache.aktuell()}">')


STATIC = {"/i18n.js": "application/javascript", "/sprache.js": "application/javascript", "/en.json": "application/json",
          "/app.js": "application/javascript", "/kommentare.js": "application/javascript",
          "/meldung.js": "application/javascript", "/geplant.js": "application/javascript", "/eichung.js": "application/javascript",
          "/notizen.js": "application/javascript", "/rollen.js": "application/javascript", "/ssh.js": "application/javascript",
          "/zugaenge.js": "application/javascript", "/website.js": "application/javascript", "/uebergabe.js": "application/javascript",
          "/cloudnutzung.js": "application/javascript", "/modellsuche.js": "application/javascript", "/beobachten.js": "application/javascript",
          "/nachrichten.js": "application/javascript", "/lesen.js": "application/javascript",
          "/markdown.js": "application/javascript", "/prlinks.js": "application/javascript",
          "/galerie.js": "application/javascript", "/angebot.js": "application/javascript", "/leisten.js": "application/javascript",
          "/style.css": "text/css", "/logo.svg": "image/svg+xml"}


class EventBus:
    # Was ein Fenster auch dann bekommt, wenn es während eines Auftrags eine andere Unterhaltung liest
    UEBERALL = {"pull", "speed", "update", "sessions", "models", "geplant", "eichung", "beobachtung", "compare", "notice_global",
                "queue", "github_login", "programs"}
    LAUFEND = {"turn_start", "turn_end", "permission", "permission_done"}

    def __init__(self):
        self.clients: list[queue.Queue] = []
        self.leser: set[queue.Queue] = set()         # davon: lesen gerade eine andere Unterhaltung
        self.log: list[dict] = []
        self.max_log = 20000
        self.lock = threading.Lock()

    def publish(self, ev: dict):
        with self.lock:
            if ev.get("type") not in ("pull", "index", "speed", "update", "sessions", "models", "steer_lost", "geplant", "eichung", "beobachtung", "kosten", "programs"):
                self.log.append(ev)
                if len(self.log) > self.max_log:
                    # Zusammenfassen statt vorn abschneiden: Aus diesem Protokoll wird die Unterhaltung gespeichert
                    self.log = sessions.merge_events(self.log)
                    self.max_log = max(20000, 2 * len(self.log))
            for q in self.clients:
                if q not in self.leser or ev.get("type") in self.UEBERALL:
                    q.put(ev)
                elif ev.get("type") in self.LAUFEND:
                    q.put({"type": "laufend", "art": ev["type"], "id": ev.get("id")})
                elif ev.get("type") == "steer_lost":
                    q.put({"type": "laufend", "art": "steer_lost", "text": ev.get("text")})

    def subscribe(self, replay: bool, lesen: list[dict] | None = None) -> queue.Queue:
        """lesen: Ereignisse einer anderen, gespeicherten Unterhaltung. Dann kommt vom laufenden Auftrag nur, ob er
        arbeitet oder auf eine Antwort wartet."""
        q: queue.Queue = queue.Queue()
        with self.lock:
            q.put({"type": "sicht", "lesen": lesen is not None})
            if replay:
                for ev in self.log if lesen is None else lesen:
                    q.put(ev)
            self.clients.append(q)
            if lesen is not None:
                self.leser.add(q)
        return q

    def weiter_zu(self, alt: str, neu: str) -> None:
        """Die Warteschlange öffnet eine andere Unterhaltung: Wer zusah, liest die alte weiter, statt weggerissen zu werden."""
        with self.lock:
            for q in self.clients:
                q.put({"type": "abgeloest", "alt": alt, "neu": neu})
                self.leser.add(q)

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)
            self.leser.discard(q)

    def clear(self):
        with self.lock:
            self.log = []


def clean_prefs(v) -> dict[str, str]:
    """Anzeige-Einstellungen der Oberfläche (aufgeklappte Bereiche, Aufteilung …): kurze Texte, begrenzt viele."""
    if not isinstance(v, dict):
        return {}
    ok = {k: x for k, x in v.items() if isinstance(k, str) and re.fullmatch(r"(aca|aica)\.[\w.]{1,40}", k)
          and isinstance(x, str) and len(x) <= 4000}
    return dict(list(ok.items())[:60])


def _im_wechsel(fn):
    """Für alles, was die offene Unterhaltung austauscht: Eine Meldung landet sonst zwischen Laden und Anzeigen und ginge verloren."""
    @functools.wraps(fn)
    def lauf(self, *a, **kw):
        with self.wechsel:
            return fn(self, *a, **kw)
    return lauf


class App:
    mcp_starting = False
    _agent = None

    @property
    def agent(self) -> "Agent | None":
        return self._agent

    @agent.setter
    def agent(self, neu):
        alt, self._agent = self._agent, neu
        if alt is not None and alt is not neu and getattr(alt, "beweis", None):
            alt.beweis.verwerfen()               # sein Befund gehört nicht in die nächste Unterhaltung

    def start_adresse(self, basis: str) -> str:
        """Adresse für ein Browserfenster. Befehlszeile und Verlauf können andere lesen; darum steht darin nur ein Code,
        der genau einmal gilt, nicht der Zugang."""
        self._start_bis = time.monotonic() + START_FRIST
        return f"{basis}start?code={self._start_code}"

    def start_einloesen(self, code: str) -> bool:
        with self._start_schloss:
            ok = bool(self._start_code) and time.monotonic() < self._start_bis and secrets.compare_digest(code.encode("utf-8", "replace"), self._start_code.encode())
            if ok:
                self._start_code = ""
        return ok

    def restart_mcp(self) -> None:
        """F4: Server nach einer Änderung im Hintergrund (neu) starten – das kann bei npx dauern."""
        root = self.project.root if self.project and not is_free_dir(self.project.root) else None

        def go():
            self.mcp_starting = True
            try:
                mcp.MANAGER.set_cwd(root)
                mcp.MANAGER.stop_all()
                mcp.MANAGER.ensure()
            finally:
                self.mcp_starting = False
        threading.Thread(target=go, daemon=True).start()

    def start_tools_install(self, ids: list[str], neu: bool = False) -> bool:
        from . import werkzeuge
        job = self.tools_job
        if job["running"] or not ids:
            return False
        if neu:
            if self.beschaeftigt():              # der Auftrag benutzt die Werkzeuge vielleicht gerade
                raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
            self.tools_alt = None
        job.update(running=True, step="", pct=0.0, log=[], results=None)

        from . import protokoll

        def log(msg):
            job["log"] = (job["log"] + [str(msg)])[-30:]
            job["step"] = str(msg)
            protokoll.LOG.info("Werkzeuge: %s", str(msg)[:300])

        def work():
            try:                        # alles im try: sonst bliebe die Anzeige bei einem Fehler auf „läuft“ stehen
                protokoll.LOG.info("Werkzeuge einrichten: %s (Ordner %s)", ", ".join(ids), werkzeuge.base())
                job["results"] = werkzeuge.install(ids, log=log, **({"neu": True} if neu else {}),
                                                   progress=lambda cid, x: job.__setitem__("pct", round(x, 3)))
                for r in job["results"]:
                    (protokoll.LOG.info if r["ok"] else protokoll.LOG.warning)(
                        "Werkzeuge: %s %s – %s%s", r["id"], "ok" if r["ok"] else "FEHLER", r["text"][:300],
                        f" ({r['s']} s)" if r.get("s") is not None else "")
            except Exception as e:      # noqa: BLE001 – Fehler gehören in die Anzeige, nicht in einen toten Thread
                protokoll.LOG.exception("Werkzeuge einrichten")
                job["results"] = [{"id": "?", "ok": False, "text": f"{type(e).__name__}: {e}"}]
            finally:
                job.update(running=False, pct=1.0)
                if self.project:
                    try:
                        self.project.refresh()
                    except OSError:
                        pass

        threading.Thread(target=work, daemon=True, name="werkzeuge").start()
        return True

    def tools_veraltet(self) -> dict:
        """Von der App geladene Werkzeuge mit neueren Fassungen. Die Hersteller werden höchstens einmal am Tag gefragt."""
        from . import werkzeuge
        if self.tools_job["running"]:
            return {"alt": [], "offen": []}
        if not self.tools_alt or time.time() - self.tools_alt[0] > 86400:
            d = werkzeuge.veraltet()
            if d["offen"]:                       # ohne Internet: beim nächsten Öffnen noch einmal
                return d
            self.tools_alt = (time.time(), d)
        return self.tools_alt[1]

    def start_linux(self, entfernen: bool = False, datenbanken: bool = False) -> bool:
        """Wegwerf-Linux oder die Datenbanken darin einrichten oder löschen. Eingeschaltet wird es erst, wenn es die Prüfung bestanden hat."""
        from . import linux, protokoll
        job = self.linux_job
        with self._start_schloss:
            if job["running"]:
                return False
            job.update(running=True, step="", ok=None, text="")

        def log(msg):
            job["step"] = msg
            protokoll.LOG.info("Linux: %s", msg)

        def work():
            try:
                fertig = True
                if datenbanken and entfernen:
                    self.settings.update(linux_db_abbild="")
                    text = linux.datenbanken_entfernen()
                elif datenbanken:
                    text = linux.datenbanken_einrichten(log)
                    self.settings.update(linux_db_abbild=linux.linuxdatenbank.ABBILD)
                elif entfernen:
                    self.update_settings({"linux": False})
                    text = linux.entfernen()
                    self.settings.update(linux_abbild="", linux_db_abbild="")
                else:
                    fertig, text = linux.einrichten(log)
                    if fertig:
                        self.settings.update(linux_abbild=linux.ABBILD)
                        self.update_settings({"linux": True})
                job.update(ok=fertig, text=text)
                protokoll.LOG.info("Linux: %s", text)
            except Exception as e:      # noqa: BLE001 – Fehler gehören in die Anzeige, nicht in einen toten Thread
                protokoll.LOG.exception("Linux einrichten")
                job.update(ok=False, text=str(e) or type(e).__name__)
            finally:
                job["running"] = False
        threading.Thread(target=work, daemon=True, name="linux").start()
        return True

    def __init__(self, settings: Settings | None = None):
        from . import werkzeuge
        werkzeuge.aufraeumen()
        werkzeuge.activate()             # von der App eingerichtete Werkzeuge (E1) sofort im Suchpfad
        self.tools_job = {"running": False, "step": "", "pct": 0.0, "log": [], "results": None}
        self.tools_alt: tuple | None = None      # (Zeitpunkt, Ergebnis von werkzeuge.veraltet)
        self.linux_job = {"running": False, "step": "", "ok": None, "text": ""}
        self.settings = settings or Settings()
        from . import ssh
        ssh.geheim_halten()              # der eigene Schlüssel für Server steht von Anfang an in keiner Ausgabe
        if not self.settings.get("chat_project_auto"):
            # 0.17.1: bis dahin war „Projekt einbeziehen“ im Chat aus – das führte zu „kein Projekt
            # angeschlossen“, obwohl eins offen war. Einmalig einschalten; „Freier Chat“ bleibt wählbar.
            self.settings.update(chat_project=True, chat_project_auto=True)
        if not self.settings.get("project_mode"):
            # Bis 0.19 gab es Code/Chat als eigenen Schalter: „Chat mit Projekt“ heißt jetzt „Nur lesen“
            old = self.settings.get("work_mode") == "chat" and self.settings.get("chat_project")
            self.settings.update(project_mode="chat" if old else "code")
        self.token = secrets.token_urlsafe(24)
        self._start_code, self._start_schloss, self._start_bis = secrets.token_urlsafe(24), threading.Lock(), 0.0
        self.bus = EventBus()
        self.backend = make_backend(self.settings)
        self.project: Project | None = None
        self.agent: Agent | None = None
        self.hardware: dict | None = None
        self.hw_ready = threading.Event()
        self.pulling: dict | None = None
        self.indexing = False
        self.native_window = False
        self.melder = meldung.Melder(self)      # G6
        self.speedtesting = False
        self.comparing = False
        self.compare_stop = False
        self.queue: list[dict] = []            # A3: Aufgaben-Warteschlange
        self.queue_paused = False
        self._zwischen: tuple = (None, 0.0)          # (Stand, Zeit) der letzten Sicherung mitten im Auftrag
        self.queue_cur: dict | None = None
        self.queue_lock = threading.RLock()
        if not self.settings.get("last_seen_version"):
            # Wer schon ein Modell eingestellt hat, hat eine ältere Version benutzt (vor „Was ist neu“, also
            # höchstens 0.1.56) – neue Installationen sehen das Fenster dagegen erst beim nächsten Update.
            self.settings.update(last_seen_version="0.1.56" if self.settings.get("model") else __version__)
        self.compare_last: dict | None = None   # letztes Ergebnis des Modellvergleichs
        try:
            self.compare_last = compare.last_result()
        except Exception:  # noqa: BLE001 – kaputte Datei darf den Start nicht verhindern
            self.compare_last = None
        self.compare_progress: dict = {}         # Stand des laufenden Vergleichs (für neu geöffnete Fenster)
        self.update = {"status": "idle", "current": __version__}
        self.installiert = updater.installer_ergebnis()       # dieser Start kommt vom Installationsprogramm
        if self.installiert.get("fehler"):
            self.update |= {"status": "error", "message": self.installiert["fehler"]}
        self.update_lock = threading.Lock()
        self.gh_user: dict | None = None      # verbundenes GitHub-Konto
        self.pr_wache = prwache.PrWache()     # H3: Pull-Request zum geöffneten Zweig
        self.gh_error: str | None = None
        self.gh_login: dict = {}              # laufende Anmeldung mit dem GitHub-Konto (Code im Browser bestätigen)
        self.sessions = sessions.SessionStore()
        self.session_id = sessions.new_id()
        self.pull_cancel = False
        self.fit_lock = threading.RLock()     # Modell einmessen und Auftrag starten nicht gleichzeitig
        self.lock = threading.Lock()
        self.eichung = eichung.Eichung(self)
        self.geplant = geplant.Geplant(self)      # I2: die Uhr startet erst in __main__
        self.beobachtung = beobachtung.Beobachtung(self)      # Pull-Requests, Uhr ebenso
        self.programme: dict[str, programme.ProgramManager] = {}     # je Projektordner, überdauert den Wechsel der Unterhaltung
        self.wechsel = threading.RLock()          # Unterhaltung wechseln und Meldung hineinschreiben nicht gleichzeitig
        threading.Thread(target=self._detect_hw, daemon=True).start()
        threading.Thread(target=self._ensure_packages, daemon=True).start()

    def _ensure_packages(self):
        """Installer-Version: Zusatzpakete, die per Update neu dazukamen (z. B. sqlglot), einmalig nachladen."""
        try:
            updater.ensure_packages()
        except Exception:   # noqa: BLE001 – ohne Netz oder bei Fehlern läuft die App ohne das Paket weiter
            pass

    def _detect_hw(self):
        try:
            self.hardware = hardware.detect()
        finally:
            self.hw_ready.set()

    # ---------- Zustand ----------
    def ensure_free_chat(self):
        """Zuletzt ohne Projekt gechattet: beim Start wieder ohne Projekt beginnen."""
        if self.project is None and not self.indexing and self.settings.get("work_mode") == "chat" \
                and not self.settings.get("chat_project"):
            self.open_project(str(free_dir()))

    def _set_place(self, root):
        """Es gibt genau zwei Fälle: in einem Projekt (mit dem dort gewählten Recht) oder ohne Projekt (nur Chat)."""
        if is_free_dir(root):
            new = {"work_mode": "chat", "chat_project": False}
        else:
            new = {"work_mode": self.settings.get("project_mode") or "code", "chat_project": True}
        if any(self.settings.get(k) != v for k, v in new.items()):
            self.settings.update(**new)

    @staticmethod
    def _place_event(root) -> dict:
        return {"type": "project", "path": str(root), "name": root.name, "free": is_free_dir(root)}

    def open_free_chat(self):
        """„Ohne Projekt“: neuer Chat, der keine Dateien sieht."""
        if self.project is not None and is_free_dir(self.project.root) and not self.indexing:
            return self.new_chat()
        self.open_project(str(free_dir()))

    def sicht(self, sid: str) -> dict | None:
        """Was die Oberfläche über eine Unterhaltung wissen muss, die gerade nur gelesen wird (None: nicht zu lesen)."""
        meta = next((m for m in self.sessions.list() if m["id"] == sid), None) if sid and sid != self.session_id else None
        if meta is None:
            return None
        ort = self._session_ort(meta)
        frei = is_free_dir(ort)
        hier = self.project is not None and self.project.root == ort.resolve()
        return {"id": sid, "work_mode": "chat" if frei else self.settings.get("project_mode") or "code",
                "project": None if hier else {"path": str(ort), "name": ort.name, "free": frei, "files": 0, "indexed": False}}

    def state(self, sicht: str = "") -> dict:
        self.ensure_free_chat()
        st = self.backend.status()
        models, loaded = [], []
        if st.get("running"):
            try:
                models = self.backend.list_models()
                if self.backend.name == "ollama":
                    for m in models:
                        m["caps"] = self.backend.capabilities(m["name"])
                        m["thinking"] = "thinking" in m["caps"]
                loaded = self.backend.ps()
            except BackendError:
                pass
        s, post = self.settings, nachrichten.zaehlen()
        seen = s.get("last_seen_version") or __version__
        return {
            "version": __version__,
            "notices": list(getattr(s, "notices", [])) + geheim.hinweise(),
            "whats_new": changelog.whats_new(seen, __version__) if seen != __version__ else [],
            "settings": {k: s.get(k) for k in ("backend", "ollama_url", "openai_url", "model", "num_ctx",
                                                "tool_mode", "permission_mode", "max_steps", "steps_auto", "ctx_auto", "ctx_cloud", "vram_frei",
                                                "command_timeout", "recent_projects", "auto_update", "think",
                                                "ocr", "selftest", "beweis", "lint", "rule_review", "task_branch", "plan_mode", "web_access", "web_searxng_url", "web_engine",
                                                "ui_zoom", "work_mode", "chat_project", "language", "ollama_no_mmap", "unload_on_exit", "notify_done", "sandbox", "linux", "notizen", "herkunft", "nachrichten", "pr_beobachten", "pr_beheben")},
            "sandbox_possible": abschottung.verfuegbar(),
            "projects_dir": str(self.projects_dir(create=False)),
            "web": {"key_set": bool(s.get("web_ollama_key")), "browser": web.BROWSER is not None},
            "hardware": self.hardware,
            "backend": {"name": self.backend.name, **st},
            "models": models,
            "loaded": loaded,
            "vram_auto": round(kontext.reserve(((self.hardware or {}).get("model_mem") or {}).get("gb") or 0), 1),
            "langsam": kontext.langsam(self.backend, s["model"]),
            "model_ctx_max": kontext.known_limit(self.backend, s["model"]),
            "model_ctx_ok": kontext.gemessen(self.backend, s["model"]) if s["model"] in {m["name"] for m in models}
                            and not is_cloud_model(s["model"]) else None,
            "measured": compare.measured(),
            "queue": self._queue_ansicht(),
            "queue_paused": self.queue_paused,
            "sessions": [{**m, "post": post[m["id"]]} if m["id"] in post else m for m in self.sessions.list()],
            "nachrichten": nachrichten.wartend(self.session_id),
            "session_id": self.session_id,
            "sicht": self.sicht(sicht),
            "belegt": self.beschaeftigt(),
            "wartet": bool(self.agent and self.agent.busy and self.agent._pending),
            "data_dir": str(data_dir()),
            "project": None if not self.project else {
                "path": str(self.project.root), "name": self.project.root.name,
                "free": is_free_dir(self.project.root),
                "broad": self.broad_hint(),
                "files": len(self.project.files), "indexed": self.project.indexed,
                "index_ms": round(self.project.last_index_ms), "indexing": self.indexing,
                "test_command": self.project.detect_test_command() if self.project.indexed else None,
                "test_eigen": bool(testbefehl.eigener(self.project.root)),
                "git": git_info(self.project.root) if self.project.indexed else None,
                "website": None if is_free_dir(self.project.root) or not self.project.indexed else website.offen(self.project.root, git_info(self.project.root)),
                "git_karte": None if is_free_dir(self.project.root) else git_karte(self.project.root),
                "rules": 0 if is_free_dir(self.project.root) else projektregeln.count(self.project.root),
                "rules_frei": is_free_dir(self.project.root) or projektregeln.ist_frei(self.project.root),
                "notes": len(notizen.alle(None if is_free_dir(self.project.root) else self.project.root)),
                "rule_files": [] if is_free_dir(self.project.root) else
                [{"name": f["name"], "chars": f["chars"], "cut": f["cut"]}
                 for f in projektregeln.other_files(self.project.root, int(self.settings["num_ctx"]))],
                "hooks": 0 if is_free_dir(self.project.root) else hooks.count(self.project.root) + hook_ereignisse.anzahl(self.project.root),
                "approvals": [] if is_free_dir(self.project.root) else freigaben.load(self.project.root),
            },
            "busy": bool(self.agent and self.agent.busy),
            "pulling": self.pulling,
            "programs": programme.laufende(),
            "anwendungen": self.anwendungen(),
            "ollama_tuning": ollama_tuning.status() if self.backend.name == "ollama" else {"supported": False},
            "eichung": self.eichung.info({m["name"] for m in models}, ((self.hardware or {}).get("gpu") or {}).get("name") or ""),
            "compare": {"running": self.comparing and not self.eichung.laeuft, "last": compare.anzeige(self.compare_last),
                        "progress": self.compare_progress if self.comparing else None,
                        "tasks": [{"id": t["id"], "titel": sprache.t(t["titel"]), "prompt": sprache.t(t["prompt"])} for t in compare.TASKS],
                        "suites": self._compare_suites(), "node": bool(compare.aufgaben.node_cmd())},
            "native_window": self.native_window,
            "notify_available": meldung.verfuegbar(),
            "session_stats": self.agent.session_stats if self.agent else None,
            "preise_stand": kosten.STAND,
            "github": {"connected": bool(s.get("github_token")) and self.gh_user is not None,
                       "token_set": bool(s.get("github_token")), "user": self.gh_user, "error": self.gh_error,
                       "git": github.git_available(), "token_url": github.TOKEN_URL,
                       # Fein abgestufte Schlüssel sehen nur die beim Erstellen ausgewählten Repos
                       "limited_token": str(s.get("github_token") or "").startswith("github_pat_") or bool(
                           self.gh_user and self.gh_user.get("scopes") is not None
                           and "repo" not in self.gh_user["scopes"]),
                       "projects_dir": str(self.projects_dir(create=False)),
                       "login_available": bool(self._gh_client_id()),
                       "login": {k: v for k, v in self.gh_login.items() if k != "device_code"}},
            "update": {**self.update, "auto": bool(s.get("auto_update")), "repo": s.get("update_repo"),
                       "token_set": bool(s.get("github_token")), "git": updater.is_git_checkout()},
        }

    def update_settings(self, values: dict):
        old_backend = (self.settings["backend"], self.settings["ollama_url"], self.settings["openai_url"])
        old_ctx, old_model = self.settings["num_ctx"], self.settings["model"]
        old_auto, old_frei = self.settings.get("ctx_auto", True), self.settings.get("vram_frei", "auto")
        clean = {}
        for k, v in values.items():
            if k not in EINSTELLBAR:                 # z. B. die Adresse für Updates: nur in der Datei änderbar
                continue
            if k == "work_mode" and v not in ("code", "chat"):
                continue
            if k == "language" and v not in ("auto", *sprache.SPRACHEN):
                continue
            if k == "ui_zoom":
                try:
                    v = round(min(2.0, max(0.5, float(v))), 2)
                except (TypeError, ValueError):
                    continue
            if k in ("ctx_auto", "unload_on_exit", "notify_done", "notizen", "herkunft", "nachrichten", "pr_beobachten", "pr_beheben"):
                v = v is not False
            if k in ("sandbox", "linux"):
                v = v is True
            if k == "ui_prefs":                      # nur die mitgeschickten Schlüssel ändern; null löscht
                if not isinstance(v, dict):
                    continue
                v = clean_prefs({**(self.settings.get("ui_prefs") or {}), **v})
            if k == "ollama_no_mmap" and v not in (True, False, "auto"):
                continue
            if k == "vram_frei" and v != "auto":
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                if v != v:                           # „nan“
                    continue
                v = round(min(64.0, max(1.0, v)), 1)
            if k in ("num_ctx", "max_steps", "command_timeout"):
                try:
                    v = max(1, int(v))
                except (TypeError, ValueError):
                    continue
            if k == "ctx_cloud":
                try:
                    v = max(4096, int(v)) if int(v) > 0 else 0
                except (TypeError, ValueError):
                    continue
            clean[k] = v
        # Neues Modell ohne eigene Kontextangabe: wieder beim vollen Kontext anfangen. Sonst bliebe ein
        # Kontext, der für ein größeres Modell verkleinert wurde, auch beim kleineren hängen.
        if clean.get("model") and clean["model"] != old_model and clean.get("num_ctx", old_ctx) == old_ctx:
            clean["num_ctx"] = default_ctx(clean["model"])
        self.settings.update(**clean)
        if "language" in clean:
            sprache.setzen(clean["language"])
        new_backend = (self.settings["backend"], self.settings["ollama_url"], self.settings["openai_url"])
        if "github_token" in clean or "update_repo" in clean or clean.get("auto_update"):
            self.start_update_check()
        if "think" in clean and hasattr(self.backend, "think"):
            self.backend.think = clean["think"] is not False
        if "ollama_no_mmap" in clean:
            from .backends import set_mmap
            set_mmap(self.backend, clean["ollama_no_mmap"])
        neue_reserve = clean.get("vram_frei", old_frei) != old_frei
        if neue_reserve:
            self.backend.vram_frei = clean["vram_frei"]
            kontext.reserve_geaendert(self.backend, self.settings["model"])
            self.reserve_offen = True                # läuft gerade ein Auftrag, gilt sie ab dem nächsten
        if new_backend != old_backend:
            self.backend = make_backend(self.settings)
            if self.agent:
                self.agent.backend = self.backend
        if self.agent and (old_ctx != self.settings["num_ctx"] or new_backend != old_backend
                           or "tool_mode" in clean or "web_access" in clean or "linux" in clean):
            self.agent.system = None
            self.agent.native_tools = self.settings["tool_mode"] != "text" and not (
                self.settings["tool_mode"] == "auto" and self.backend.name == "openai")
        # Cloud-Modelle haben keinen lokalen Speicher als Grenze: Es zählt, was das Modell kann. Zurück zu einem
        # lokalen Modell gilt wieder der vorherige Wert.
        war_cloud, jetzt_cloud = is_cloud_model(old_model), is_cloud_model(self.settings["model"])
        if jetzt_cloud:
            if not war_cloud:
                self.settings.update(num_ctx_local=old_ctx)
            self._cloud_gedaechtnis(fragen=False)        # fehlt die Angabe noch, holt warmup() sie im Hintergrund
        elif war_cloud and self.settings.get("num_ctx_local"):
            self.settings.update(num_ctx=int(self.settings["num_ctx_local"]), num_ctx_local=0)
        if self.agent and self.settings["model"] != old_model:
            self.agent.modell_gewechselt()
        if self.settings["model"] and (self.settings["model"] != old_model or old_ctx != self.settings["num_ctx"]
                                       or (clean.get("ctx_auto") and not old_auto) or neue_reserve or new_backend != old_backend):
            threading.Thread(target=self.warmup, daemon=True).start()

    def warmup(self):
        """Modell mit der eingestellten Kontextgröße laden (sonst lädt Ollama beim ersten Auftrag neu)."""
        if not self.settings["model"]:
            return
        if is_cloud_model(self.settings["model"]):
            self._cloud_gedaechtnis()
            return                 # nichts vorzuladen (jede Anfrage an das Modell zählt gegen das Kontingent)
        if self.backend.name == "ollama":
            kontext.bereit(self.backend, 90)     # nach dem Hochfahren ist Ollama oft später fertig als die App
        with self.fit_lock:                # ein Auftrag, der gerade startet, wartet das Einmessen ab
            self._fit_model()
        agent = self.agent
        if agent is not None:
            agent.warmup()
        else:
            self.backend.warmup(self.settings["model"], int(self.settings["num_ctx"]))

    def _cloud_gedaechtnis(self, fragen: bool = True) -> None:
        """Gedächtnis des gewählten Cloud-Modells einstellen: volle Länge des Modells oder die eigene Wahl."""
        model = self.settings["model"]
        neu = kontext.cloud_ctx(self.backend, model, self.settings.get("ctx_cloud") or 0, fragen)
        if neu != int(self.settings["num_ctx"]) and self.settings["model"] == model:
            self.settings.update(num_ctx=neu)
            if self.agent:
                self.agent.system = None
            self.bus.publish({"type": "models"})

    reserve_offen = False              # vram_frei geändert, aber das geladene Modell noch nicht angepasst

    def _ctx_auto(self) -> bool:
        self.hw_ready.wait(20)          # beim Programmstart läuft die Erkennung noch
        return (self.settings.get("ctx_auto", True) is not False and self.backend.name == "ollama"
                and ((self.hardware or {}).get("model_mem") or {}).get("kind") == "vram")

    def _fit_model(self):
        """Gedächtnis passend zum Grafikspeicher einstellen und das Modell damit laden."""
        if self.backend.name == "ollama" and self.settings.get("auto_ctx", True) and not self.comparing:
            model, ctx = self.settings["model"], int(self.settings["num_ctx"])
            auto = self._ctx_auto()
            if auto and self.agent and self.agent.busy and kontext._loaded(self.backend, model):
                return                     # dem laufenden Auftrag nicht das Modell wegnehmen
            try:
                if not auto and kontext.model_needs(self.backend, model):   # auto fragt selbst nach
                    limit = kontext.known_limit(self.backend, model) or ctx
                    if limit < ctx and self.settings["model"] == model:     # mehr kann das Modell selbst nicht
                        ctx = limit
                        self.settings.update(num_ctx=ctx)
                prev = getattr(self, "_warmed", None)
                if auto and prev and prev != model and any(m.get("name") in (prev, prev + ":latest")
                                                           for m in self.backend.ps()):
                    self.backend.unload(prev)        # sonst belegt das alte Modell den Platz fürs Gedächtnis
                    time.sleep(1)
                self._warmed = model
                self.reserve_offen = False
                fitted, gpu = (kontext.fit if auto else fit_context)(self.backend, model, ctx)
            except Exception:  # noqa: BLE001
                fitted, gpu = ctx, None
            if fitted != ctx and self.settings["model"] == model:
                self.settings.update(num_ctx=fitted)
                if self.agent:
                    self.agent.system = None
                self.bus.publish({"type": "models"})
                self.bus.publish({"type": "notice_global", "text":
                                  sprache.t("Gedächtnis für {0} automatisch auf {1} Token eingestellt – so viel passt gerade in den "
                                    "Grafikspeicher.", model, sprache.tausend(fitted)) if auto else
                                  sprache.t("Kontext für {0} auf {1} Token verkleinert, damit das Modell ganz in den Grafikspeicher "
                                    "passt (sonst schreibt es mehrfach langsamer).", model, sprache.tausend(fitted))})

    def gedaechtnis(self, model: str, ctx: int) -> int:
        """Vor einem Auftrag: Gedächtnis dem gerade freien Grafikspeicher anpassen, solange das Modell nicht geladen ist.

        Wird es gerade eingemessen, wird darauf gewartet; ist es noch nie eingemessen, geschieht das jetzt. Sonst liefe
        der ganze Auftrag mit dem kleinen, vorsichtig gerechneten Wert (gesehen 22.12.2026, direkt nach dem Update)."""
        if is_cloud_model(model):
            return kontext.cloud_ctx(self.backend, model, self.settings.get("ctx_cloud") or 0)
        if not self._ctx_auto():
            return ctx
        text = {"type": "notice_global", "text": sprache.t("Das Modell wird eingemessen, damit es genug Gedächtnis bekommt. "
                                                 "Der Auftrag startet gleich danach.")}
        if not self.fit_lock.acquire(blocking=False):
            self.bus.publish(text)
            self.fit_lock.acquire()
            if model == self.settings["model"]:
                ctx = int(self.settings["num_ctx"])          # Ergebnis des Einmessens
        try:
            if kontext._loaded(self.backend, model):
                verlauf = int((getattr(self.agent, "session_stats", None) or {}).get("ctx_used") or 0)
                if not self.reserve_offen and kontext.passt_noch(self.backend, model, ctx, verlauf):
                    return ctx
                self.reserve_offen = False
                self.bus.publish({"type": "notice_global", "text": sprache.t(
                    "Der freie Grafikspeicher hat sich geändert. Das Gedächtnis wird angepasst, der Auftrag startet "
                    "gleich danach.")})
                return kontext.fit(self.backend, model, ctx, neu=True)[0]
            if kontext.eingemessen(self.backend, model) or not kontext._usage():
                return kontext.before_turn(self.backend, model, ctx)
            self.bus.publish(text)
            return kontext.fit(self.backend, model, ctx)[0]
        finally:
            self.fit_lock.release()

    def tempo_pruefen(self, tokens: int, ms: float) -> None:
        """Nach jeder Antwort: Ist das Tempo eingebrochen, das Modell mit kleinerem Gedächtnis neu laden.

        Der Auftrag läuft danach weiter; der nächste Modellaufruf lädt das Modell und kürzt den Verlauf passend."""
        try:
            model, ctx = self.settings["model"], int(self.settings["num_ctx"])
            if self.comparing or self.backend.name != "ollama" or is_cloud_model(model):
                return
            vorher = kontext.langsam(self.backend, model)
            neu_langsam = kontext.beobachten(self.backend, model, ctx, tokens, ms)
            if neu_langsam and self._ctx_auto():
                with self.fit_lock:
                    neu = kontext.verkleinern(self.backend, model, ctx)
                if neu != ctx and self.settings["model"] == model:
                    self.settings.update(num_ctx=neu)
                    self.bus.publish({"type": "notice_global", "text": sprache.t(
                        "{0} schrieb plötzlich viel langsamer, vermutlich weil der Grafikspeicher knapp wurde. Das "
                        "Gedächtnis ist jetzt auf {1} Token verkleinert. Der nächste Schritt dauert einmalig länger.",
                        model, sprache.tausend(neu))})
            if vorher != kontext.langsam(self.backend, model) or neu_langsam:
                self.bus.publish({"type": "models"})
        except Exception as e:  # noqa: BLE001 – die Prüfung darf nie einen Auftrag abbrechen
            protokoll.error("Tempo prüfen", e)

    def _melde_geladen(self, model: str):
        """Sobald das Modell geladen ist, die Anzeige auffrischen – nicht erst am Ende des Auftrags."""
        for _ in range(90):
            if kontext._loaded(self.backend, model):
                self.bus.publish({"type": "models"})
                return
            if not (self.agent and self.agent.busy):
                return                                   # Auftrag schon vorbei
            time.sleep(2)

    def beschaeftigt(self) -> bool:
        """Läuft ein Auftrag? Auch zwischen zwei Aufträgen der Warteschlange: Dann wechselt sie den Zweig und
        committet – ein neuer Chat, ein anderes Projekt oder ein zweiter Auftrag käme ihr in die Quere."""
        return bool(self.agent and self.agent.busy) or self.queue_cur is not None

    def _reservieren(self) -> None:
        """Agent für einen neuen Auftrag belegen (unter der Sperre der geplanten Aufträge, damit nur einer gewinnt).
        „Stopp“ gilt ab jetzt; danach setzt es niemand mehr zurück."""
        self.agent._stop = False
        self.agent.reserviert = True
        self.agent.busy = True

    def _run_turn(self, text: str, attachments: list):
        """Auftrag ausführen; vorher das Gedächtnis dem gerade freien Grafikspeicher anpassen."""
        model, agent = self.settings["model"], self.agent
        try:
            ctx = int(self.settings["num_ctx"])
            new = self.gedaechtnis(model, ctx)
            if new != int(self.settings["num_ctx"]) and self.settings["model"] == model:
                self.settings.update(num_ctx=new)
            if new != ctx:
                agent.system = None
        except Exception:  # noqa: BLE001 – die Anpassung darf nie einen Auftrag verhindern
            pass
        if agent._stop:
            agent.stop_vorab = True
        if self.backend.name == "ollama" and not is_cloud_model(model):
            threading.Thread(target=self._melde_geladen, args=(model,), daemon=True).start()
        try:
            agent.run_turn(text, attachments)
        except Exception as e:  # noqa: BLE001 – sonst bliebe die App für immer „beschäftigt“
            nr = protokoll.error("Auftrag abgebrochen", e)
            agent.busy = False
            self._emit({"type": "turn_end", "turn": agent.turn_id, "stats": None, "result": None,
                        "stopped": bool(agent._stop), "error": sprache.t("Interner Fehler: {0}: {1} (Nr. {2})", type(e).__name__, e, nr)})

    # ---------- Projekt ----------
    # ---------- Sitzungen ----------
    def _emit(self, ev: dict):
        self.bus.publish(ev)
        if ev.get("type") == "github_pr":
            self.beobachtung.nach_upload(str(ev.get("url") or ""))
        cur = self.queue_cur
        if cur is not None:
            if ev.get("type") == "turn_start" and not cur.get("turn"):
                cur["turn"] = ev.get("turn")
            elif ev.get("type") == "turn_end" and ev.get("turn") == cur.get("turn"):
                threading.Thread(target=self._queue_done, args=(cur, ev), daemon=True).start()
        elif ev.get("type") == "turn_end" and ev.get("follow"):
            threading.Thread(target=self._steer_follow, args=(ev["follow"],), daemon=True).start()
        elif ev.get("type") == "turn_end" and any(q["status"] == "wartet" for q in self.queue):
            threading.Thread(target=self._queue_after_turn, daemon=True).start()
        if ev.get("type") in ("turn_start", "turn_end"):
            self.save_session()     # beim Start erscheint die Unterhaltung sofort in der Seitenleiste
        elif ev.get("type") == "nachricht" and ev.get("richtung") == "ein":
            self.save_session(laufend=True)          # erst sichern, dann aus dem Postfach nehmen
            self._post_entfernen(self.session_id, {n["id"] for n in ev["items"]})
        elif ev.get("type") == "nachricht":
            self.bus.publish({"type": "sessions"})    # Zeichen an der anderen Unterhaltung
        elif ev.get("type") == "beweis" and ev.get("status") != "läuft":
            self.save_session()
        elif ev.get("type") in ("step_end", "savepoint"):
            self._zwischen_sichern()
        self.melder.ereignis(ev)

    def _post_entfernen(self, sid: str, ids=None) -> None:
        try:
            nachrichten.entfernen(sid, ids)
        except OSError as e:
            protokoll.error("Postfach leeren", e)
        self.bus.publish({"type": "sessions"})

    def post_verwerfen(self, nid: str) -> None:
        sid = self.session_id
        self._post_entfernen(sid, {nid})
        meta = next((m for m in self.sessions.list() if m["id"] == sid), None)
        if meta and not meta.get("turns") and not nachrichten.wartend(sid) and not self.beschaeftigt() \
                and not self.sessions.load(sid).get("events"):
            self.delete_session(sid)             # nur für diese Nachricht angelegt

    def _programme_melden(self) -> None:
        self.bus.publish({"type": "programs", "items": programme.laufende(), "anwendungen": self.anwendungen()})

    def anwendungen(self) -> list[dict]:
        """Anwendungen der Plugins zum offenen Projekt, siehe anwendungen.py."""
        agent = self.agent
        if not self.project or not agent or is_free_dir(self.project.root):
            return []
        return anwendungen.liste(self.project.root, self.settings, agent.toolbox.programs)

    def _make_agent(self, proj: Project, restore: dict | None = None) -> Agent:
        agent = Agent(proj, self.backend, self.settings, self._emit)
        agent.nach_antwort = self.tempo_pruefen
        agent.programme_behalten = True
        agent.programme_uebernehmen(self.programme.setdefault(str(proj.root), agent.toolbox.programs))
        agent.toolbox.programs.on_liste = self._programme_melden
        agent.nach_kosten = lambda: self.bus.publish({"type": "kosten", **kosten.auszug(agent.session_stats)})
        agent.postfach = nachrichten.Postfach(self.sessions, lambda: self.session_id,
                                              lambda: self.settings.get("recent_projects") or [])
        agent.verteiler = nachziehen.Verteiler(self)
        if restore:
            agent.history = list(restore.get("history") or [])
            for k, v in (restore.get("stats") or {}).items():
                if k in agent.session_stats and isinstance(v, (int, float)):
                    agent.session_stats[k] = v
            kosten.fortsetzen(agent.session_stats, restore.get("stats") or {})
            verworfen = sessions.decode_undo(restore.get("undo_verworfen") or {})
            for turn, files in sessions.decode_undo(restore.get("undo") or {}).items():
                mehr = (restore.get("undo_mehr") or {}).get(turn) or {}
                agent.turn_changes[turn] = ChangeSet(originals=files, nachher=mehr.get("nachher"),
                                                     danach=mehr.get("danach") or {}, rechte=mehr.get("rechte") or {},
                                                     verworfen=verworfen.get(turn) or {})
        return agent

    def _zwischen_sichern(self):
        """Mitten im Auftrag speichern: sofort, wenn eine weitere Datei geändert wurde, sonst höchstens alle 10 Sekunden.

        Gesehen 27.12.2026: Wurde die App während eines Auftrags beendet, blieben die Änderungen in den Dateien, aber
        Verlauf und „Rückgängig“ waren weg."""
        a = self.agent
        if a is None or not a.busy or a.settings.get("unattended"):
            return
        stand = (self.session_id, a.turn_id, len(a.toolbox.changes.originals))
        if stand == self._zwischen[0] and time.monotonic() - self._zwischen[1] < 10:
            return
        self._zwischen = (stand, time.monotonic())
        try:
            self.save_session(laufend=True)
        except Exception as e:  # noqa: BLE001 – ein Sicherungsfehler darf den Auftrag nicht abbrechen
            protokoll.error("Zwischenstand sichern", e)

    def save_session(self, laufend: bool = False):
        """laufend: Der Auftrag ist noch nicht fertig. Gespeichert wird, was beim Öffnen gelten soll, falls die App vorher endet."""
        agent, proj = self.agent, self.project
        if agent is None or proj is None:
            return
        try:
            turn_changes, history = dict(agent.turn_changes), agent.history
            with self.bus.lock:
                events = list(self.bus.log)
            if laufend:
                tid, cs = agent.turn_id, agent.toolbox.changes
                history = sessions.ohne_offene_rufe(history) + [{"role": "user", "content":
                    "[Note: the app was closed while you were working on this task. Changes made so far are still in the files. "
                    "Check their current state before you continue.]"}]
                if cs.originals and tid not in turn_changes:
                    turn_changes[tid] = cs = ChangeSet(originals=dict(cs.originals), rechte=dict(cs.rechte))
                    cs.merken(proj)
                    files = cs.summary(proj)
                    if files:
                        events.append({"type": "changes", "turn": tid, "files": files})
                events.append({"type": "notice", "turn": tid, "text":
                               sprache.t("Die App wurde während dieses Auftrags beendet. Was bis dahin geändert wurde, ist noch da.")})
            undo = {t: getattr(cs, "originals", {}) for t, cs in turn_changes.items()}
            meta = self.sessions.save(self.session_id, project=str(proj.root), events=events,
                                      history=history, stats=agent.session_stats,
                                      model=self.settings["model"], undo=undo,
                                      undo_mehr={t: {"nachher": cs.nachher, "danach": cs.danach, "rechte": cs.rechte}
                                                 for t, cs in turn_changes.items() if isinstance(cs, ChangeSet)},
                                      undo_verworfen={t: cs.verworfen for t, cs in turn_changes.items()
                                                      if getattr(cs, "verworfen", None)},
                                      mode=self.settings.get("work_mode") or "code",
                                      free=is_free_dir(proj.root))
        except OSError:
            return
        if meta and not laufend:
            self.bus.publish({"type": "sessions"})

    def ereignis_in(self, sid: str, ev: dict) -> bool | None:
        """Ereignis in eine Unterhaltung schreiben, auch wenn eine andere offen ist → war sie offen? None: Es gibt sie nicht mehr."""
        with self.wechsel:
            if sid == self.session_id:
                self.bus.publish(ev)
                if self.agent is not None and self.agent.busy:
                    self._zwischen_sichern()
                elif self.agent is not None:
                    self.save_session()
                else:                                  # Projekt wird noch eingelesen
                    try:
                        self.sessions.anhaengen(sid, ev)
                    except ValueError:
                        pass                           # neue Unterhaltung: wird mit dem ersten Auftrag gespeichert
                return True
            try:
                self.sessions.anhaengen(sid, ev)
            except ValueError:
                return None
        self.bus.publish({"type": "sessions"})
        return False

    @staticmethod
    def _session_ort(data: dict, da: bool = False) -> Path:
        """Ordner einer gespeicherten Unterhaltung. da: Fehler, wenn es ihn nicht mehr gibt."""
        path = data.get("project") or ""
        if data.get("free"):
            path = str(free_dir())               # Chat ohne Projekt (ältere haben noch einen Ordner gespeichert)
        if da and not Path(path).is_dir():
            raise ValueError(sprache.t("Der Projektordner dieser Unterhaltung existiert nicht mehr: {0}", path))
        return Path(path)

    @_im_wechsel
    def open_session(self, sid: str):
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist (oder stoppen)."))
        self.geplant.chat_frei(sid)
        if self.comparing:
            raise ValueError(sprache.t("Der Modellvergleich läuft noch."))
        data = self.sessions.load(sid)
        path = str(self._session_ort(data, da=True))
        if self.project is not None and self.project.root == Path(path).resolve() and not self.indexing:
            self._queue_drop()
            self._set_place(self.project.root)
            with self.lock:
                self.session_id = sid
                self.agent = self._make_agent(self.project, data)
            self.bus.clear()
            self.bus.publish(self._place_event(self.project.root))
            self._replay(data)
        else:
            self.open_project(path, restore=data, sid=sid)
        self.bus.publish({"type": "sessions"})

    def _replay(self, data: dict):
        for ev in data.get("events") or []:
            self.bus.publish(ev)

    def rename_session(self, sid: str, title: str):
        self.sessions.rename(sid, title)
        self.bus.publish({"type": "sessions"})

    def delete_session(self, sid: str):
        if sid == self.session_id and self.beschaeftigt():
            raise ValueError(sprache.t("Diese Unterhaltung arbeitet gerade. Bitte zuerst stoppen."))
        self.geplant.chat_frei(sid)
        beobachtet = self.beobachtung.chat_geloescht(sid)      # zuerst, sonst schriebe eine Meldung sie neu
        self.sessions.delete(sid)
        self._post_entfernen(sid)
        with self.queue_lock:
            n = len(self.queue)
            self.queue = [q for q in self.queue if q["status"] != "wartet" or q.get("sid") != sid]
            weg = len(self.queue) < n
        if weg:
            self._queue_publish()
        if beobachtet:
            self.bus.publish({"type": "notice_global", "text": sprache.t("Mit der Unterhaltung endet auch die Beobachtung ihres Pull-Requests.")})
        if sid == self.session_id and self.project is not None:
            self.new_chat()
        self.bus.publish({"type": "sessions"})

    @_im_wechsel
    def open_project(self, path: str, restore: dict | None = None, sid: str | None = None):
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        proj = Project(path)                 # gibt es den Ordner nicht, bleibt alles, wie es ist
        proj.plugins_aus = lambda: plugins.aus(self.settings)
        self._queue_drop()
        with self.lock:
            self.project = proj
            self.agent = None
            self.indexing = True
            self.session_id = sid or sessions.new_id()
        self.eichung.projekt_gewechselt()
        self._set_place(proj.root)
        if not is_free_dir(proj.root):
            self.settings.add_recent_project(str(proj.root))
        self.bus.clear()
        self.bus.publish(self._place_event(proj.root))
        if restore:
            self._replay(restore)

        def work():
            t0 = time.perf_counter()
            self.bus.publish({"type": "index", "status": "running"})
            try:
                info = proj.refresh()
            except Exception as e:  # noqa: BLE001 – sonst bliebe das Projekt für immer „wird eingelesen“
                info = {"files": len(proj.files)}
                self.bus.publish({"type": "notice_global", "text": sprache.t("Das Projekt ließ sich nicht ganz einlesen (Nr. {0}, Details im Fehlerprotokoll).", protokoll.error('Projekt einlesen', e))})
            with self.lock:
                if self.project is proj:
                    if self.agent is None:           # sonst hat der Nutzer schon einen neuen Chat begonnen
                        self.agent = self._make_agent(proj, restore)
                    self.indexing = False
            self.bus.publish({"type": "index", "status": "done", **info,
                              "ms": round((time.perf_counter() - t0) * 1000)})
            if self.settings["model"]:
                self.warmup()
            if any(q["status"] == "wartet" for q in self.queue):
                self._queue_next()               # für eine andere Unterhaltung eingereiht, während hier eingelesen wurde

        threading.Thread(target=work, daemon=True).start()

    def broad_hint(self) -> dict | None:
        """Hinweis, wenn das Projekt ein sehr allgemeiner oder sehr großer Ordner ist (sonst None)."""
        proj = self.project
        if proj is None or is_free_dir(proj.root) or str(proj.root) in (self.settings.get("broad_ok") or []):
            return None
        label = broad_folder(proj.root)
        if label:
            return {"kind": "folder", "label": label}
        if proj.indexed and not self.indexing and len(proj.files) > MANY_FILES:
            return {"kind": "files", "files": len(proj.files)}
        return None

    def broad_ok(self):
        """„Trotzdem hier arbeiten“: Hinweis für diesen Ordner nicht mehr zeigen."""
        if self.project is None:
            return
        root = str(self.project.root)
        ok = [p for p in (self.settings.get("broad_ok") or []) if p != root]
        self.settings.update(broad_ok=[root] + ok[:49])

    def git_vertrauen(self, h: str, antwort: str):
        """Antwort auf die Karte „Git ist hier ausgeschaltet“: „ja“ (vertrauen) oder „ohne“ (ohne Git arbeiten)."""
        if self.project is None:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        root = self.project.root
        gitsicher.antworten(root, h, antwort)
        git_info_reset(root)
        if antwort == "ja" and not self.beschaeftigt():
            self.project.refresh()                   # die Dateiliste kommt jetzt wieder von git

    def rules_root(self):
        """Projektordner für die Projektregeln – nicht im freien Chat."""
        if self.project is None or is_free_dir(self.project.root):
            raise ValueError(sprache.t("Projektregeln gibt es nur, wenn ein Projekt geöffnet ist."))
        return self.project.root

    def create_subfolder(self, name: str) -> str:
        """Neuen Projektordner im aktuellen Ordner anlegen und öffnen."""
        if self.project is None or is_free_dir(self.project.root):
            raise ValueError(sprache.t("Kein Ordner geöffnet, in dem ein Projektordner angelegt werden kann."))
        name = (name or "").strip().rstrip(". ")
        bad = set('<>:"/\\|?*') | {chr(i) for i in range(32)}
        if not name or name in (".", "..") or any(c in bad for c in name):
            raise ValueError(sprache.t('Bitte einen gültigen Ordnernamen angeben (ohne / \\ : * ? " < > |).'))
        if len(name) > 100:
            raise ValueError(sprache.t("Der Ordnername ist zu lang."))
        target = self.project.root / name
        if target.exists():
            raise ValueError(sprache.t("„{0}“ gibt es hier schon – bitte einen anderen Namen wählen.", name))
        try:
            target.mkdir()
        except OSError as e:
            raise ValueError(sprache.t("Ordner konnte nicht angelegt werden: {0}", e)) from None
        self.open_project(str(target))
        return str(target)

    ACCESS = ("lesen", "fragen", "dateien", "alles")

    def set_access(self, access: str):
        """Was darf die App im Projekt? „lesen“ ändert nichts, die übrigen Stufen fragen unterschiedlich oft nach.
        Die Unterhaltung bleibt dabei dieselbe: erst fragen, dann im selben Chat ändern lassen."""
        if access not in self.ACCESS:
            raise ValueError(sprache.t("Diese Auswahl gibt es nicht."))
        write = access != "lesen"
        if self.project is None or is_free_dir(self.project.root):
            if not write:
                return
            raise ValueError(sprache.t("Ohne Projekt gibt es keine Dateien zu ändern. Wähle oben links ein Projekt."))
        mode = "code" if write else "chat"
        if mode != self.settings.get("work_mode") and self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis AI Code Assistant fertig ist (oder stoppen)."))
        self.settings.update(work_mode=mode, project_mode=mode, chat_project=True,
                             **({"permission_mode": access} if write else {}))

    @_im_wechsel
    def new_chat(self):
        if self.project is None:
            return
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte zuerst die laufende Aufgabe stoppen."))
        self._queue_drop()
        with self.lock:
            self.session_id = sessions.new_id()
            self.agent = self._make_agent(self.project)
        self.bus.clear()
        self.bus.publish(self._place_event(self.project.root))
        self.bus.publish({"type": "sessions"})

    def new_chat_mit_kurzfassung(self):
        """Neuer Chat, dem das Modell Notizen aus dem bisherigen mitgibt. Gesehen 29.12.2026: Ein Chat über zwei Tage hatte 557.000 Token,
        und das ständige Mitlesen machte mehr als die Hälfte der Kosten aus."""
        if self.project is None:
            return
        if not self.settings["model"]:
            raise ValueError(sprache.t("Bitte zuerst ein Modell auswählen."))
        with self.geplant.lock:
            self.geplant.frei_oder_fehler()
            if self.beschaeftigt() or self.comparing or self.speedtesting:
                raise ValueError(sprache.t("AI Code Assistant arbeitet noch. Bitte warten oder stoppen."))
            agent, sid = self.agent, self.session_id
            self._reservieren()
        text = ""
        try:
            text = agent.kurzfassung()
        except Cancelled:
            raise ValueError(sprache.t("Abgebrochen. Du bist weiter im bisherigen Chat.")) from None
        except Exception as e:  # noqa: BLE001 – der bisherige Chat bleibt benutzbar
            protokoll.error("Kurzfassung", e)
        finally:
            agent.reserviert = agent.busy = False
            if agent is self.agent:
                self.save_session()             # die Kosten der Kurzfassung gehören zum bisherigen Chat
        if not text:
            raise ValueError(sprache.t("Die Kurzfassung hat nicht geklappt. „Neuer Chat“ in der Seitenleiste geht auch ohne sie."))
        with self.wechsel:
            if agent is not self.agent:
                raise ValueError(sprache.t("Inzwischen ist eine andere Unterhaltung offen. Es wurde kein neuer Chat angelegt."))
            titel = next((m["title"] for m in self.sessions.list() if m["id"] == sid), "")
            self.new_chat()
            self.agent.history = [{"role": "user", "content": SUMMARY_MARK + "\n" + text, "_summary": True, "_cut": True,
                                   "_fremd": sorted(agent.toolbox.fremde_quellen | notizen.quellen(agent.history))}]
            self.bus.publish({"type": "uebergabe", "von": sid, "titel": titel, "text": text})
            self.save_session()

    # ---------- Modell laden ----------
    def pull(self, model: str, use: bool = True):
        if self.pulling and not self.pulling.get("done"):
            raise ValueError(sprache.t("Es läuft bereits ein Download."))
        if not model:
            raise ValueError(sprache.t("Bitte einen Modellnamen angeben, z. B. qwen2.5-coder:7b"))
        self.pull_cancel = False
        self.pulling = {"model": model, "status": sprache.t("startet"), "completed": 0, "total": 0, "done": False, "use": use}

        def work():
            last = 0.0

            def prog(msg):
                nonlocal last
                if self.pull_cancel:
                    raise Cancelled()
                if msg.get("total"):
                    self.pulling.update(total=msg["total"], completed=msg.get("completed", 0))
                self.pulling["status"] = msg.get("status", "")
                now = time.time()
                if now - last > 0.25:
                    last = now
                    self.bus.publish({"type": "pull", **self.pulling})
            try:
                self.backend.pull(model, prog)
                self.pulling.update(done=True, status=sprache.t("fertig"))
                if not self.settings["model"] or self.pulling.get("use", True):
                    upd = {"model": model}
                    if model in CTX_JE_MODELL:
                        upd["num_ctx"] = CTX_JE_MODELL[model]
                    self.update_settings(upd)
            except Cancelled:
                self.pulling.update(done=True, cancelled=True, status=sprache.t("abgebrochen"))
            except BackendError as e:
                self.pulling.update(done=True, error=str(e), status=sprache.t("Fehler"))
            self.bus.publish({"type": "pull", **self.pulling})

        threading.Thread(target=work, daemon=True).start()

    def delete_model(self, model: str):
        if self.comparing:
            raise ValueError(sprache.t("Der Modellvergleich läuft noch."))
        if model == self.settings["model"] and self.beschaeftigt():
            raise ValueError(sprache.t("Das Modell arbeitet gerade. Bitte zuerst stoppen."))
        try:
            self.backend.delete(model)
        except BackendError as e:
            raise ValueError(str(e)) from None
        if model == self.settings["model"]:
            rest = []
            try:
                rest = [m["name"] for m in self.backend.list_models()]
            except BackendError:
                pass
            self.update_settings({"model": rest[0] if rest else ""})
        self.bus.publish({"type": "models"})

    def unload_model(self, model: str):
        try:
            self.backend.unload(model)
        except BackendError as e:
            raise ValueError(str(e)) from None
        self.bus.publish({"type": "models"})

    # ---------- Updates ----------
    def _set_update(self, **kw):
        self.update = {"current": __version__, "freigabe": self.update.get("freigabe"), "bau": self.update.get("bau"), **kw}
        self.bus.publish({"type": "update", **self.update})

    def start_update_check(self, install: bool | None = None):
        if self.update.get("status") in ("checking", "installing", "loading"):
            return
        threading.Thread(target=self.check_update, args=(install,), daemon=True).start()
        threading.Thread(target=self.freigabe_suchen, daemon=True).start()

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
                    sprache.t("GitHub verweigert den Zugriff. Für ein privates Repository wird ein Zugangsschlüssel "
                    "benötigt (⚙ → Updates).") if not s.get("github_token") else
                    sprache.t("Der GitHub-Schlüssel ist ungültig oder hat keinen Lesezugriff auf das Repository.")))
            return self._set_update(status="error", message=str(e))
        if info["fehlt"]:                       # der Code ist schon neu, Python oder Pakete sind es nicht
            return self._set_update(status="installer", latest=info["latest"], fehlt=info["fehlt"])
        if not info["available"]:
            return self._set_update(status="current", latest=info["latest"])
        if install is None:
            install = bool(s.get("auto_update"))
        if not install:
            return self._set_update(status="available", latest=info["latest"])
        self.install_update(info["latest"])

    # Versionen freigeben: nur für den Herausgeber, siehe freigeben.py
    def freigabe_suchen(self):
        """Wartet ein Entwurf, oder ist der Bau einer Version gescheitert? Fragt nur auf einem Rechner, auf dem ein Freigabe-Schlüssel liegt."""
        if not freigeben.vorhanden():
            return
        try:
            version = freigeben.wartet(self._gh(), self.settings["update_repo"])
            bau = freigeben.bau_gescheitert(self._gh(), self.settings["update_repo"])
        except github.GitHubError:
            return
        self.update |= {"freigabe": version, "bau": bau}
        self.bus.publish({"type": "update", **self.update})

    def freigabe(self, was: str = "", b: dict | None = None) -> dict:
        b, gh, repo = b or {}, self._gh(), self.settings["update_repo"]
        try:
            if was == "anlegen":
                if not freigeben.darf(gh, repo):
                    raise ValueError(sprache.t("Dein GitHub-Konto darf hier nichts veröffentlichen."))
                freigeben.anlegen()
            elif was == "wiederherstellen":
                freigeben.wiederherstellen(str(b.get("code", "")))
            elif was == "sicherungscode":
                return {"code": freigeben.sicherungscode()}
            elif was == "freigeben":
                version = freigeben.freigeben(gh, repo, str(b.get("version")), str(b.get("commit")), str(b.get("pruefwert")))
                self.update["freigabe"] = None
                self.bus.publish({"type": "update", **self.update})
                return {"version": version}
            return freigeben.uebersicht(gh, repo)
        except (freigeben.FreigabeError, github.GitHubError, updater.UpdateError) as e:
            raise ValueError(str(e)) from None

    def install_update(self, latest: str | None = None):
        s = self.settings
        if not self.update_lock.acquire(blocking=False):
            return                              # läuft schon (automatische Suche und Knopf zugleich)
        self._set_update(status="installing", latest=latest)
        try:
            res = updater.install(s["update_repo"], s.get("github_token") or "", s["update_api"])
        except (updater.UpdateError, OSError, subprocess.SubprocessError) as e:
            return self._set_update(status="error", latest=latest, message=sprache.t("Update fehlgeschlagen: {0}", e))
        finally:
            self.update_lock.release()
        if res.get("fehlt"):
            return self._set_update(status="installer", latest=res["version"], fehlt=res["fehlt"])
        self._set_update(status="installed", latest=res["version"])

    def _frei_zum_beenden(self):
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        self.geplant.frei_oder_fehler()

    def installer_update(self):
        """Nach dem Klick: Installationsprogramm laden, prüfen, starten und die App beenden. Bei einem Fehler läuft sie weiter."""
        self._frei_zum_beenden()
        if self.update.get("status") != "installer" or not self.update_lock.acquire(blocking=False):
            return
        s, vorher = self.settings, {k: self.update.get(k) for k in ("latest", "fehlt")}
        self._set_update(status="loading", **vorher)

        def lauf():
            try:
                setup = updater.installer_laden(s["update_repo"], vorher["latest"], s.get("github_token") or "", s["update_api"])
                self._frei_zum_beenden()        # inzwischen kann ein Auftrag begonnen haben
                updater.installer_starten(setup, vorher["latest"], str(self.project.root) if self.project else None)
            except (updater.UpdateError, OSError, ValueError) as e:
                return self._set_update(status="installer", message=str(e), **vorher)
            finally:
                self.update_lock.release()
            self._set_update(status="closing", **vorher)
            self._beenden()
        threading.Thread(target=lauf, daemon=True).start()

    def restart(self):
        self._frei_zum_beenden()
        updater.restart(str(self.project.root) if self.project else None)
        self._beenden()

    def _beenden(self):
        programme.stop_everything()
        helfer = programme.helfer_beenden()

        def ende():
            time.sleep(1)                       # die Antwort an die Oberfläche geht noch hinaus
            helfer.join(8)
            os._exit(0)
        threading.Thread(target=ende, daemon=True).start()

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
            raise ValueError(sprache.t("Bitte den Zugangsschlüssel einfügen."))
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

    def _gh_client_id(self) -> str:
        return str(self.settings.get("github_client_id") or github.OAUTH_CLIENT_ID or "").strip()

    def github_login_start(self) -> dict:
        """Anmeldung mit dem GitHub-Konto beginnen: Code anzeigen, im Hintergrund auf die Bestätigung warten."""
        web = self.settings.get("github_web") or "https://github.com"
        try:
            d = github.device_start(self._gh_client_id(), web)
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        login_id = d["device_code"][:12]
        self.gh_login = {"state": "waiting", "id": login_id, "user_code": d["user_code"],
                         "verification_uri": d["verification_uri"], "device_code": d["device_code"]}
        self.bus.publish({"type": "github_login", **{k: v for k, v in self.gh_login.items() if k != "device_code"}})

        def wait():
            interval, deadline = d["interval"], time.time() + d["expires_in"]
            while time.time() < deadline:
                time.sleep(interval)
                if self.gh_login.get("id") != login_id or self.gh_login.get("state") != "waiting":
                    return                              # abgebrochen oder neu gestartet
                try:
                    kind, val = github.device_poll(self._gh_client_id(), d["device_code"], web)
                except github.GitHubError:
                    continue                            # Netz kurz weg – weiter warten
                if kind == "slow_down":
                    interval += 5
                    continue
                if kind == "pending":
                    continue
                if kind == "token":
                    try:
                        user = self.github_connect(val)
                        self.gh_login = {"state": "done", "id": login_id, "login": user.get("login")}
                    except ValueError as e:
                        self.gh_login = {"state": "error", "id": login_id, "error": str(e)}
                else:
                    self.gh_login = {"state": "error", "id": login_id, "error": val}
                break
            else:
                self.gh_login = {"state": "error", "id": login_id,
                                 "error": sprache.t("Der Code ist abgelaufen – bitte noch einmal anmelden.")}
            self.bus.publish({"type": "github_login", **self.gh_login})

        threading.Thread(target=wait, daemon=True).start()
        return {k: v for k, v in self.gh_login.items() if k != "device_code"}

    def github_login_cancel(self):
        self.gh_login = {}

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

    def projects_dir(self, create: bool = True) -> Path:
        """Ordner für neue und von GitHub geholte Projekte (vom Nutzer gewählt oder Standard)."""
        own = str(self.settings.get("projects_dir") or "").strip()
        p = Path(own).expanduser() if own else github.projects_dir(create=False)
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p

    def set_projects_dir(self, path: str) -> str:
        d = Path(str(path or "").strip()).expanduser()
        if not str(path or "").strip() or not d.is_absolute() or not d.is_dir():
            raise ValueError(sprache.t("Diesen Ordner gibt es nicht."))
        self.settings.update(projects_dir=str(d))
        return str(d)

    def new_project(self, name: str) -> str:
        """Neuen, leeren Projektordner im Projekte-Ordner anlegen und öffnen."""
        name = str(name or "").strip()
        if not name or not re.fullmatch(r"[\w][\w .()+-]{0,80}", name) or name.endswith((".", " ")):
            raise ValueError(sprache.t("Bitte einen einfachen Namen ohne Sonderzeichen wie / \\ : * ? \" < > | verwenden."))
        dest = self.projects_dir() / name
        if dest.exists() and any(dest.iterdir()):
            raise ValueError(sprache.t("Den Ordner „{0}“ gibt es dort schon und er ist nicht leer – bitte einen anderen Namen wählen.", name))
        dest.mkdir(parents=True, exist_ok=True)
        self.open_project(str(dest))
        return str(dest)

    def angebotene_datei(self, kennung: str, nr, sicht: str = "") -> Path:
        """Datei aus einer Karte im Chat, auch in einer Unterhaltung, die nur gelesen wird."""
        if sicht and sicht != self.session_id:
            return angebot.finden(self.sessions.load(sicht).get("events") or [], kennung, nr)
        with self.bus.lock:
            events = [e for e in self.bus.log if e.get("type") == "angebot"]
        return angebot.finden(events, kennung, nr)

    def reveal_project(self):
        """Aktuellen Projektordner im Explorer öffnen (nur diesen, nie beliebige Pfade)."""
        if not self.project or is_free_dir(self.project.root):
            raise ValueError(sprache.t("Kein Projekt geöffnet."))
        root = str(self.project.root)
        try:
            if os.name == "nt":
                os.startfile(root)  # noqa: S606 – nur der eigene Projektordner
            elif sys.platform == "darwin":
                subprocess.Popen(["open", root])
            elif shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", root], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise ValueError(sprache.t("Ordner konnte nicht geöffnet werden: {0}", e)) from None

    def github_open(self, full_name: str) -> str:
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        client = self._gh()
        try:
            repo = next((r for r in client.repos() if r["full_name"] == full_name), None)
            if not repo:
                raise ValueError(sprache.t("Repository {0} nicht gefunden.", full_name))
            dest = client.clone(repo, self.projects_dir())
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        self.open_project(str(dest))
        return str(dest)

    def github_publish(self, name: str, private: bool, description: str = "", secrets_ok: bool = False,
                       hooks: str = "") -> dict:
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        try:
            repo = self._gh().publish(self.project.root, name, private, description, secrets_ok=secrets_ok, hooks=hooks,
                                      modelle=self._modelle(self.project.root))
        except github.NeedsConfirm as e:
            raise ConfirmNeeded(e) from None
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        finally:
            git_info_reset(self.project.root)
        self.project.refresh()
        return repo

    def _git_action(self, fn):
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        try:
            return fn(self._gh(), self.project.root)
        except github.NeedsConfirm as e:
            raise ConfirmNeeded(e) from None
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        finally:
            git_info_reset(self.project.root)

    # ---------- „Rückgängig“ (Änderungskarte) ----------
    def undo(self, turn: str, gesehen: list | None = None) -> dict:
        """Wurde etwas nach dem Auftrag weiterbearbeitet, erst fragen: {"frage": Dateien}. gesehen: diese Dateien hat der
        Nutzer in der Rückfrage bestätigt."""
        cs = self.agent.turn_changes.get(turn) if self.agent else None
        if not cs:
            raise ValueError(sprache.t("Für diese Änderung sind keine Originaldateien mehr gespeichert."))
        spaeter = cs.spaeter(self.project)
        if spaeter and sorted(gesehen or []) != spaeter:
            return {"files": [], "frage": spaeter, "unbekannt": cs.nachher is None}
        files = self.agent.undo(turn)
        if not files:
            raise ValueError(sprache.t("Nicht zurückgesetzt: ") + "; ".join(cs.fehler[:5]) if cs.fehler else
                             sprache.t("Für diese Änderung sind keine Originaldateien mehr gespeichert."))
        self.bus.publish({"type": "undone", "turn": turn, "files": files, "zurueck": bool(cs.verworfen),
                          "fehler": cs.fehler[:20]})
        self.save_session()
        return {"files": files}

    def zwischen_diff(self, turn: str, path: str) -> dict:
        """Was der laufende Auftrag an einer Datei bisher geändert hat. Nur Dateien, die er selbst angefasst hat."""
        a = self.agent
        cs = a.toolbox.changes if a and a.turn_id == turn else None
        if cs is None or path not in cs.originals:
            raise ValueError(sprache.t("Dazu ist kein Zwischenstand mehr da. Bitte noch einmal anklicken."))
        files = ChangeSet(originals={path: cs.originals[path]}).summary(self.project)
        return files[0] if files else {"path": path, "created": False, "deleted": False, "added": 0, "removed": 0, "diff": ""}

    def undo_zurueck(self, turn: str) -> dict:
        """„Doch wiederherstellen“ nach „Rückgängig“."""
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis AI Code Assistant fertig ist."))
        files = self.agent.undo_zurueck(turn) if self.agent else []
        cs = self.agent.turn_changes.get(turn) if self.agent else None
        if not files:
            raise ValueError(sprache.t("Nicht wiederhergestellt: ") + "; ".join(cs.fehler[:5]) if cs and cs.fehler else
                             sprache.t("Dieses Zurücksetzen lässt sich nicht mehr aufheben."))
        self.bus.publish({"type": "undone_zurueck", "turn": turn, "files": files, "fehler": cs.fehler[:20]})
        self.save_session()
        return {"files": files}

    # ---------- „Stand vor dieser Aufgabe“ (Karte „Befehle haben … verändert“) ----------
    def _checkpoint_plan(self, cp: str) -> tuple[dict, dict]:
        """files: hat dieser Auftrag geändert (wird zurückgesetzt); spaeter: davon danach noch einmal geändert (oder das
        ist nicht mehr zu erkennen); bleibt: nur von woanders oder von anderen Aufträgen geändert."""
        with self.bus.lock:
            log = list(self.bus.log)
        ev = next((e for e in reversed(log) if e.get("type") == "checkpoint" and e.get("id") == cp), None)
        if not ev:
            raise ValueError(sprache.t("Diesen Sicherungspunkt gibt es in dieser Unterhaltung nicht."))
        ende = next((e["end"] for e in reversed(log) if e.get("type") == "savepoint" and e.get("turn") == ev.get("turn")
                     and e.get("end")), "")
        root = self.project.root
        jetzt = checkpoint.diff(root, cp, None)
        try:
            files = jetzt & checkpoint.diff(root, cp, ende)
            da = checkpoint.dateien(root, ende)
            spaeter = files & (checkpoint.diff(root, ende, None)
                               | {f for f in files if f not in da and os.path.lexists(root / f)})
        except checkpoint.CheckpointError:                # älterer Chat oder Endstand schon aufgeräumt
            bekannt = ev.get("files") or []
            files = jetzt & set(bekannt) if len(bekannt) == ev.get("count") else jetzt
            spaeter = files
        return ev, {"files": sorted(files), "spaeter": sorted(spaeter), "bleibt": sorted(jetzt - files)}

    def checkpoint_restore(self, cp: str, gesehen: dict | None = None) -> dict:
        """Nur die Dateien dieses Auftrags. Ohne gesehen erst die Vorschau; gesehen: die Vorschau, die der Nutzer bestätigt
        hat – stimmt sie nicht mehr, wird nichts zurückgesetzt."""
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        try:
            ev, plan = self._checkpoint_plan(cp)
            if not plan["files"]:
                raise ValueError(sprache.t("Diese Dateien sind schon auf dem Stand vor der Aufgabe."))
            if gesehen is None:
                return {"plan": plan, "files": []}
            if not isinstance(gesehen, dict) or any(sorted(gesehen.get(k) or []) != plan[k] for k in ("files", "spaeter")):
                raise ValueError(sprache.t("Inzwischen haben sich weitere Dateien geändert. Bitte noch einmal ansehen und bestätigen."))
            sicher, files, offen = self._zuruecksetzen(cp, plan["files"], "vor dem Zurücksetzen")
        except checkpoint.CheckpointError as e:
            raise ValueError(str(e)) from None
        self.bus.publish({"type": "checkpoint_restored", "id": cp, "turn": ev.get("turn"), "files": files, "sicher": sicher})
        self.bus.publish({"type": "rewound", "id": sicher, "files": files})          # „Doch wiederherstellen“
        if self.agent:
            self.agent.history.append({"role": "user", "content": "[Note: the user reset these files to their state before "
                                       "one of your tasks: " + ", ".join(files[:40]) + "]"})
        self.save_session()
        return {"files": files, "offen": offen}

    def _zuruecksetzen(self, cp: str, ziel, label: str) -> tuple[str, list[str], list[str]]:
        """Jetzigen Stand sichern, dann diese Dateien zurücksetzen. → (Sicherung, zurückgesetzt, nicht möglich)
        Zurückgesetzt heißt: seit der Sicherung verändert, auch wenn eine Datei danach nicht genau dem Sicherungspunkt
        entspricht (ältere Punkte, ein Formatierer nebenher). Nur so lässt sich wirklich jede davon zurückholen."""
        root = self.project.root
        aendern = set(ziel) & checkpoint.diff(root, cp, None)       # der Rest ist schon auf diesem Stand
        sicher = checkpoint.create(root, label, dazu=ziel)
        if not sicher:
            raise ValueError(sprache.t("Der jetzige Stand ließ sich nicht sichern, deshalb wurde nichts geändert."))
        files, fehler = set(), None
        try:
            files = set(checkpoint.restore(root, cp, aendern, sicher))
        except (checkpoint.CheckpointError, OSError) as e:           # vielleicht mittendrin
            fehler = e
        try:
            files |= aendern & checkpoint.diff(root, sicher, None)
        except (checkpoint.CheckpointError, OSError):
            files = set(aendern)                                     # unklar: lieber zu viel zum Aufheben anbieten
        if fehler and not files:
            raise ValueError(sprache.t("Das Zurücksetzen ist fehlgeschlagen, geändert wurde nichts: {0}", fehler))
        files = sorted(files)
        git_info_reset(root)
        self.project.refresh()
        offen = sorted(aendern - set(files))
        if offen and not files:
            raise ValueError(sprache.t("Keine Datei ließ sich ändern (gesperrt oder gerade in Bearbeitung?): ") + ", ".join(offen[:5]))
        return sicher, files, offen

    # ---------- G4: „Ab hier neu“ ----------
    def _rewind_events(self) -> list[dict]:
        if not self.agent or self.project is None:
            raise ValueError(sprache.t("Es ist keine Unterhaltung geöffnet."))
        if self.beschaeftigt() or self.comparing or any(q["status"] in ("wartet", "läuft") for q in self.queue):
            raise ValueError(sprache.t("Bitte warten, bis alle Aufträge fertig sind (oder stoppen)."))
        with self.bus.lock:
            return sessions.compact_events(list(self.bus.log))

    def rewind_info(self, turn: str) -> dict:
        """Vorschau: Was würde zurückgesetzt, was ginge mit verloren, was bleibt?"""
        events = self._rewind_events()
        turns = zurueck.order(events)
        zurueck.start_event(events, turn)
        out = {"later": len(turns) - turns.index(turn), "code": False, "files": [], "mixed": [], "other": [], "reason": "",
               "git": (self.project.root / ".git").exists()}
        if is_free_dir(self.project.root):
            return {**out, "free": True}
        try:
            p = zurueck.plan(self.project.root, events, turn)
        except checkpoint.CheckpointError as e:
            return {**out, "reason": str(e)}
        return {**out, "code": bool(p["files"]), **{k: p[k] for k in ("files", "mixed", "other")},
                "reason": "" if p["files"] else sprache.t("Seitdem hat kein Auftrag Dateien geändert.")}

    def rewind(self, turn: str, code: bool, chat: bool, fork: bool = False, seen: list | None = None) -> dict:
        """seen: die Dateien, die der Nutzer in der Vorschau gesehen hat – stimmt die Liste nicht mehr, erst neu zeigen."""
        events = self._rewind_events()
        ev = zurueck.start_event(events, turn)
        back = {"text": ev.get("text") or "", "attachments": ev.get("attachments") or [], "files": []}
        if fork:
            self._rewind_chat(events, turn, fork=True)
            return back
        if not code and not chat:
            raise ValueError(sprache.t("Bitte wählen, was zurückgesetzt werden soll."))
        note = None
        if code:
            root = self.project.root
            try:
                p = zurueck.plan(root, events, turn)
                if sorted(seen or []) != p["files"]:
                    raise ValueError(sprache.t("Inzwischen haben sich weitere Dateien geändert. Bitte noch einmal ansehen und bestätigen."))
                if p["files"]:
                    safety, back["files"], back["offen"] = self._zuruecksetzen(p["point"], p["files"], "vor dem Zurücksetzen")
            except checkpoint.CheckpointError as e:
                raise ValueError(str(e)) from None
            note = {"type": "rewound", "id": safety, "files": back["files"]} if p["files"] else None
        if chat:
            self._rewind_chat(events, turn)
        elif back["files"]:
            turns = zurueck.order(events)
            for t in turns[turns.index(turn):]:             # „Rückgängig“ dieser Aufträge passt nicht mehr zum Stand
                if self.agent.turn_changes.pop(t, None):
                    self.bus.publish({"type": "undone", "turn": t, "files": []})
            self.agent.last_task = None
            self.agent.history.append({"role": "user", "content": "[Note: the user reset these files to an earlier state, "
                                       "your later changes to them are gone: " + ", ".join(back["files"][:40]) + "]"})
        if note:
            self.bus.publish(note)
        self.save_session()
        return back

    @_im_wechsel
    def _rewind_chat(self, events: list[dict], turn: str, fork: bool = False):
        old, keep = self.agent, zurueck.keep_events(events, turn)
        kept = set(zurueck.order(keep))
        title = None
        alt = next((m for m in self.sessions.list() if m["id"] == self.session_id), {})
        if fork:
            self.save_session()
            meta = next((m for m in self.sessions.list() if m["id"] == self.session_id), None) or {}
            title = sessions.title_from(meta.get("title") or sprache.t("Neuer Chat")).removesuffix(" (Abzweig)").removesuffix(" (branch)") + sprache.t(" (Abzweig)")
        agent = self._make_agent(self.project, {"history": zurueck.keep_history(old.history, events, turn),
                                                # Ein Abzweig hat selbst noch nichts gekostet
                                                "stats": {**old.session_stats, **(kosten.leer() if fork else {})}})
        agent.turn_changes = {t: cs for t, cs in old.turn_changes.items() if t in kept}
        agent._task_text = next((e.get("text", "") for e in reversed(keep) if e.get("type") == "turn_start"), "")
        with self.lock:
            self.agent = agent
            if fork:
                self.session_id = sessions.new_id()
            elif not kept:
                self.sessions.delete(self.session_id)       # nichts mehr übrig – leere Chats werden nicht gespeichert
        gelesen = [] if fork else [n for e in events if e.get("type") == "nachricht" and e.get("richtung") == "ein"
                                   and e.get("turn") not in kept for n in e.get("items") or []]
        try:
            nachrichten.zuruecklegen(self.session_id, gelesen)       # der Auftrag, der sie las, ist weg: Sie warten wieder
        except OSError as e:
            protokoll.error("Nachrichten zurücklegen", e)
        if gelesen and not kept:                 # ohne die Unterhaltung wären sie nicht mehr zu erreichen
            self.sessions.leer(str(self.project.root), alt.get("title") or sprache.t("Neuer Chat"), self.session_id, bool(alt.get("free")))
        self.bus.clear()
        self.bus.publish(self._place_event(self.project.root))
        self._replay({"events": keep})
        self.save_session()
        if title and kept:
            self.sessions.rename(self.session_id, title)
        self.bus.publish({"type": "sessions"})

    def rewind_undo(self, point: str) -> list[str]:
        """„Doch wiederherstellen“: dieselben Dateien auf den Stand direkt vor dem Zurücksetzen."""
        events = self._rewind_events()
        ev = next((e for e in events if e.get("type") == "rewound" and e.get("id") == point), None)
        if not ev or any(e.get("type") == "rewound_undone" and e.get("id") == point for e in events):
            raise ValueError(sprache.t("Dieses Zurücksetzen lässt sich nicht mehr aufheben."))
        try:
            _, files, offen = self._zuruecksetzen(point, ev["files"], "vor dem Wiederherstellen")
        except checkpoint.CheckpointError as e:
            raise ValueError(str(e)) from None
        self.agent.history.append({"role": "user", "content": "[Note: the user restored these files again: "
                                   + ", ".join(files[:40]) + "]"})
        if not offen:                                   # sonst bleibt der Knopf für einen neuen Versuch
            self.bus.publish({"type": "rewound_undone", "id": point, "files": files})
        self.save_session()
        if offen:
            raise ValueError(sprache.t("Nicht wiederhergestellt (gesperrt oder gerade in Bearbeitung?): ") + ", ".join(offen[:5]))
        return files

    def git_push(self, message: str, as_pr: bool = False, secrets_ok: bool = False, hooks: str = "") -> dict:
        res = self._git_action(lambda gh, root: gh.push_changes(root, message, as_pr, secrets_ok=secrets_ok, hooks=hooks,
                                                                      befund=self._befund, modelle=self._modelle(root)))
        if as_pr and res.get("pr"):
            self.beobachtung.nach_upload(str(res["pr"].get("html_url") or ""))
        return res

    def _modelle(self, root):
        """Wer an den Dateien eines Commits gearbeitet hat; None, wenn der Hinweis darauf ausgeschaltet ist."""
        return (lambda dateien: herkunft.modelle(root, dateien)) if herkunft.an(self.settings) else None

    def github_scan(self) -> dict:
        """Sicherheitsprüfung des ganzen Projekts: Dateien und komplette Geschichte."""
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        root = self.project.root
        res = github.scan_secrets(root, revs=["--all"] if (root / ".git").exists() else [],
                                  token=self.settings.get("github_token") or "")
        return res

    def github_overview(self) -> dict:
        """Lizenz und Bau-Status des geöffneten Projekts (fürs GitHub-Fenster)."""
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        root = self.project.root
        out = {"license": github.license_info(root), "licenses": {k: {"titel": sprache.t(v["titel"]), "hinweis": sprache.t(v["hinweis"])}
                                                                  for k, v in github.LICENSES.items()},
               "build": None, "build_error": None}
        gh = self._gh()
        full = gh.repo_name(root) if (root / ".git").exists() else None
        if full and gh.token:
            try:
                out["build"] = gh.build_status(full, (git_info(root) or {}).get("branch") or "")
            except github.GitHubError as e:
                out["build_error"] = str(e)
        return out

    def github_license(self, kind: str, name: str, year: str, overwrite: bool = False) -> dict:
        if not self.project:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        try:
            res = github.add_license(self.project.root, kind, name, year, overwrite=overwrite)
        except github.NeedsConfirm as e:
            raise ConfirmNeeded(e) from None
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        git_info_reset(self.project.root)
        self.project.refresh()
        return res

    def github_move(self, target: str, public_ok: bool = False, secrets_ok: bool = False, hooks: str = "") -> dict:
        res = self._git_action(lambda gh, root: gh.move(root, target, public_ok=public_ok, secrets_ok=secrets_ok, hooks=hooks))
        if self.agent:
            self.agent.system = None          # Anweisungen nennen das verbundene Repository
        return res

    def git_switch(self, branch: str) -> dict:
        self._git_action(lambda gh, root: gh.switch(root, branch))
        self.project.refresh()
        if self.agent and any(m.get("role") == "user" for m in self.agent.history):
            self.agent.history.append({"role": "user", "content":
                f"[Note: the user switched the project to the git branch {branch}. Files may differ from what you "
                "saw earlier. Read them again before you describe or change them.]"})
        return git_info(self.project.root) or {}

    def geplant_uebernehmen(self, jid: str) -> dict:
        res = self.geplant.uebernehmen(jid)
        job = self.geplant._job(jid)
        if self.project and str(self.project.root) == job["project"]:       # sonst zeigte die App den alten Stand
            git_info_reset(self.project.root)
            self.project.refresh()
            if self.agent and any(m.get("role") == "user" for m in self.agent.history):
                self.agent.history.append({"role": "user", "content":
                    "[Note: the user brought the changes of a scheduled task into the project folder. Files may differ from what "
                    "you saw earlier. Read them again before you describe or change them.]"})
        return res

    def _zweig_action(self, fn) -> dict:
        def run(gh, root):
            try:
                return fn(gh, root)
            except zweig.GitError as e:
                raise github.GitHubError(str(e)) from None
        try:
            return self._git_action(run)
        finally:
            if self.project:
                self.project.refresh()

    def _branch_note(self, branch: str) -> None:
        if self.agent:
            self.agent.system = None              # Projektübersicht gehört zum neuen Stand
            if any(m.get("role") == "user" for m in self.agent.history):
                self.agent.history.append({"role": "user", "content":
                    f"[Note: the project is now on the git branch {branch}. Files may differ from what you saw "
                    "earlier. Read them again before you describe or change them.]"})

    def website_seiten(self) -> list[dict] | None:
        """Mit dem offenen Projekt verknüpfte WordPress-Seiten, None ohne Projekt"""
        return None if not self.project or is_free_dir(self.project.root) else website.merkzettel(self.project.root)["pages"]

    def git_task_new(self) -> dict:
        """G1: neue Aufgabe vom Hauptzweig aus; der bisherige Zweig wird lokal gesichert."""
        res = self._zweig_action(lambda gh, root: zweig.leave(root, modelle=self._modelle(root)))
        self._branch_note(res["base"])
        return res

    def git_cleanup(self) -> dict:
        """G2: zusammengeführten Zweig aufräumen (GitHub wird dabei noch einmal gefragt)."""
        def run(gh, root):
            branch = (git_info(root) or {}).get("branch") or ""
            full = gh.repo_name(root)
            gh.fetch(root)
            pr = gh.merged_pr(full, branch) if full and gh.token and branch else None
            if not pr or gh.find_pr(full, branch):
                raise github.GitHubError(sprache.t("Der Pull-Request dieses Zweigs ist auf GitHub noch nicht zusammengeführt."))
            return zweig.cleanup(root, branch, pr, lambda: gh.pull(root))
        res = self._zweig_action(run)
        self._branch_note(res["base"])
        return res

    def git_branches(self) -> list[dict]:
        return self._git_action(lambda gh, root: gh.branches(root))

    def _befund(self, dateien: list[str]) -> str:
        """Befund der Beweisprüfung für einen neuen Pull-Request mit diesen Dateien (leer, wenn keiner passt)."""
        from . import beweis
        b = self.agent.beweis.letzter(dateien) if self.agent else None
        return beweis.markdown(b) if b else ""

    def git_pull(self) -> dict:
        res = self._git_action(lambda gh, root: gh.pull(root))
        if res.get("updated"):
            self.project.refresh()
        return res

    def git_fetch(self) -> dict:
        def run(gh, root):
            gh.fetch(root)
            git_info_reset(root)
            info = dict(git_info(root) or {})
            full, br = gh.repo_name(root), info.get("branch")
            if full and br and br != (info.get("default_branch") or "main") and gh.token:
                try:
                    info["pr"] = gh.find_pr(full, br)
                    pr = None if info["pr"] else gh.merged_pr(full, br)
                    # Aufräumen nur anbieten, wenn es auch geht: Auf dem Zweig kann schon die nächste Arbeit liegen
                    info["merged"] = pr if pr and pr["base"] == info.get("default_branch") and zweig.erledigt(root, pr) else None
                except (github.GitHubError, zweig.GitError):
                    info["pr"] = info["merged"] = None
            return info
        return self._git_action(run)

    # ---------- Geschwindigkeitstest ----------
    def speedtest(self) -> dict:
        if not self.settings["model"]:
            raise ValueError(sprache.t("Bitte zuerst ein Modell auswählen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        if self.speedtesting or self.comparing:
            raise ValueError(sprache.t("Es läuft bereits ein Test."))
        self.geplant.frei_oder_fehler()
        self.speedtesting = True
        try:
            system, tools = (None, tool_specs(self.settings))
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
    def _compare_suites(self) -> list[dict]:
        if (getattr(self, "_suites_cache", None) or ("",))[0] != sprache.aktuell():      # Aufgaben ändern sich zur Laufzeit nicht
            self._suites_cache = sprache.aktuell(), compare.suites_info()
        return self._suites_cache[1]

    def compare_crosscheck(self, model: str, of: str):
        """Q4: Gescheiterte Aufgaben des letzten Vergleichs einmal mit einem starken (Cloud-)Modell lösen lassen."""
        last = self.compare_last or {}
        if last.get("gegenprobe"):
            raise ValueError(sprache.t("Das letzte Ergebnis ist schon eine Gegenprobe."))
        base = next((r for r in last.get("results") or [] if r.get("model") == of and not r.get("error")), None)
        if not base:
            raise ValueError(sprache.t("Kein Ergebnis für dieses Modell im letzten Vergleich."))
        ids = compare.failed_ids(base)
        if not ids:
            raise ValueError(sprache.t("Im letzten Vergleich ist keine Aufgabe gescheitert."))
        model = str(model or "").strip()
        if not model or model == of:
            raise ValueError(sprache.t("Bitte ein anderes, stärkeres Modell für die Gegenprobe wählen."))
        suite = last.get("suite") or "standard"
        if suite == "projekt" and last.get("projekt") != eichung.kennung(self.eichung.root()):
            raise ValueError(sprache.t("Das Ergebnis gehört zu einem anderen Projekt oder zu anderen Aufgaben."))
        self.compare_start([model], repeats=1, suite=suite, cloud_ctx=compare.cross_ctx(base.get("num_ctx")),
                           only=ids, gegenprobe={"von": of, "modell": model, "basis": base})

    def compare_start(self, models: list[str], quality: bool = False, repeats: int = 1, suite: str = "standard",
                      cloud_ctx: int | None = None, only: list[str] | None = None, gegenprobe: dict | None = None):
        models = [m for m in dict.fromkeys(str(m).strip() for m in models) if m]
        if not models:
            raise ValueError(sprache.t("Bitte mindestens ein Modell auswählen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        if self.speedtesting or self.comparing:
            raise ValueError(sprache.t("Es läuft bereits ein Test."))
        self.geplant.frei_oder_fehler()
        installed = {m["name"] for m in self.backend.list_models()}
        missing = [m for m in models if compare.split_variant(m)[0] not in installed]
        if missing:
            raise ValueError(sprache.t("Nicht installiert: ") + ", ".join(missing) + sprache.t(". Bitte zuerst herunterladen."))
        self.comparing, self.compare_stop = True, False
        self.compare_progress = {}

        def publish(ev: dict):
            ph, pr = ev.get("phase"), self.compare_progress
            if ph == "aufgabe":
                pr.update(model=ev.get("model"), task=ev.get("task"), index=ev.get("index"), total=ev.get("total"),
                          started=time.time(), steps=0, calls=0, label="")
            elif ph == "schritt":
                pr.update({k: ev[k] for k in ("steps", "calls", "label") if k in ev})
            elif ph == "aufgabe_fertig" and "done" in ev:
                pr.update(done=ev["done"], total=ev.get("total"))
            self.bus.publish(ev)

        karte = ((self.hardware or {}).get("gpu") or {}).get("name") or ""

        def work():
            results, error = [], None
            marke = eichung.kennung(self.eichung.root()) if suite == "projekt" else ""
            try:
                with wach.halten() if suite == "projekt" else nullcontext():
                    results = compare.run(self.backend, self.settings, models,
                                          publish, lambda: self.compare_stop, quality=quality,
                                          repeats=repeats, suite=suite, cloud_ctx=cloud_ctx, only=only,
                                          gegenprobe=gegenprobe, karte=karte)
            except Exception as e:  # noqa: BLE001
                error = f"{type(e).__name__}: {e}"
            finally:
                self.comparing = False
                self.compare_last = {"results": results, "stopped": self.compare_stop, "error": error, "suite": suite,
                                     "time": time.strftime("%d.%m.%Y %H:%M"), "zeit": time.strftime("%Y-%m-%d %H:%M:%S"),
                                     "version": __version__, "karte": karte,
                                     **({} if quality else {"zeitlimit": max(420, compare.SUITES.get(suite, {}).get("zeitlimit", 0))})}
                if marke:
                    self.compare_last["projekt"] = marke
                if gegenprobe:
                    self.compare_last["gegenprobe"] = {
                        "von": gegenprobe["von"], "modell": gegenprobe["modell"],
                        "urteil": gegenprobe.get("urteil") or compare.verdict(gegenprobe["basis"], {"error": error or "abgebrochen"})}
                self.bus.publish({"type": "compare", "phase": "ende", **self.compare_last})
                self.warmup()          # eigenes Modell wieder laden

        threading.Thread(target=work, daemon=True).start()

    # ---------- Speichersparmodus für Ollama ----------
    def enable_ollama_tuning(self) -> str:
        if self.beschaeftigt() or self.comparing or self.speedtesting:
            raise ValueError(sprache.t("Bitte warten, bis die laufende Aufgabe bzw. der Test fertig ist."))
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
            self.bus.publish({"type": "notice_global", "text": sprache.t("Ollama läuft wieder. Kontext jetzt {0} Token.", sprache.tausend(int(self.settings["num_ctx"])))})

        threading.Thread(target=after, daemon=True).start()
        return msg

    # ---------- Chat ----------
    def write_access_missing(self, text: str) -> bool:
        """„Nur lesen“ ist eingestellt, der Auftrag verlangt aber Änderungen oder Befehle: vorher nachfragen."""
        return bool(self.agent and self.settings.get("work_mode") == "chat" and not self.agent.free_chat()
                    and needs_write_access(zeilenkommentar.ohne_ausschnitte(text)))

    def einlesen_abwarten(self, sekunden: float = 120) -> None:
        """Gleich nach dem Öffnen gibt es noch keinen Agenten, bis das Projekt eingelesen ist. Ein Auftrag wartet so lange,
        statt mit „Bitte zuerst ein Projekt öffnen“ zu scheitern. Nie unter einer Sperre aufrufen."""
        with self.lock:
            sid, wartet = self.session_id, self.project is not None and self.agent is None and self.indexing
        if not wartet:
            return
        ende = time.monotonic() + sekunden
        while time.monotonic() < ende:
            with self.lock:
                if self.session_id != sid:           # sonst liefe der Auftrag in einem anderen Projekt
                    raise ValueError(sprache.t("Inzwischen ist eine andere Unterhaltung offen. Bitte sende den Auftrag dort noch einmal."))
                if self.agent is not None:
                    return
            time.sleep(0.05)
        raise ValueError(sprache.t("Das Projekt wird noch eingelesen. Bitte versuche es gleich noch einmal."))

    def chat(self, text: str, attachment_ids: list[str] | None = None, selbst: bool = False):
        """selbst: Die App startet den Auftrag, nicht der Nutzer. Nachrichten anderer Unterhaltungen warten dann weiter."""
        if not self.agent:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if self.beschaeftigt():
            raise ValueError(sprache.t("AI Code Assistant arbeitet noch. Bitte warten oder stoppen."))
        if self.speedtesting:
            raise ValueError(sprache.t("Der Geschwindigkeitstest läuft noch (ca. 30 Sekunden)."))
        if self.comparing:
            raise ValueError(sprache.t("Der Modellvergleich läuft noch. Bitte warten oder ihn abbrechen."))
        if not self.settings["model"]:
            raise ValueError(sprache.t("Bitte zuerst ein Modell auswählen."))
        with self.geplant.lock:                    # Prüfen und Belegen in einem: sonst starten zwei gleichzeitig
            self.geplant.frei_oder_fehler()
            if self.beschaeftigt():
                raise ValueError(sprache.t("AI Code Assistant arbeitet noch. Bitte warten oder stoppen."))
            self._reservieren()
            self.agent.selbst = selbst
        threading.Thread(target=self._run_turn, args=(text, attachment_ids or []), daemon=True).start()


    def steer(self, text: str) -> str:
        """G3: Hinweis für den laufenden Auftrag."""
        if not (self.agent and self.agent.busy):
            raise ValueError(sprache.t("Es läuft gerade kein Auftrag."))
        return self.agent.steer(text)

    def _steer_follow(self, text: str):
        """Der Hinweis kam erst zur Schlussantwort: gleich als eigener Auftrag im selben Chat."""
        agent = self.agent
        for _ in range(300):
            if not agent.busy:
                break
            time.sleep(0.1)
        try:
            if self.agent is not agent:
                raise ValueError("Chat gewechselt")
            self.chat(text)
        except ValueError:
            self.bus.publish({"type": "steer_lost", "text": text})
            self._queue_next()

    # ---------- A3: Warteschlange ----------
    def _queue_publish(self):
        self.bus.publish({"type": "queue", "items": self._queue_ansicht(), "paused": self.queue_paused})

    def _queue_ansicht(self) -> list[dict]:
        offen = [q for q in self.queue if q["status"] in ("wartet", "läuft")]
        titel = {m["id"]: m.get("title") for m in self.sessions.list()} if offen else {}
        return [{**{k: q.get(k) for k in ("id", "title", "status", "branch", "sid")}, "chat": titel.get(q.get("sid")) or ""}
                for q in offen]

    def _queue_drop(self):
        """Beim Wechsel verwerfen, was sich nicht mehr zuordnen lässt: Aufträge einer nie gespeicherten Unterhaltung.
        Alle anderen bleiben, sie laufen in ihrer eigenen."""
        with self.queue_lock:
            if self.queue_cur is None and self.queue:
                da = {m["id"] for m in self.sessions.list()}
                self.queue = [q for q in self.queue if q.get("sid") in da]
                self.queue_paused = self.queue_paused and bool(self.queue)
        self._queue_publish()

    def queue_add(self, text: str, sid: str = "") -> dict:
        """sid: Unterhaltung, in der der Auftrag laufen soll (leer: die offene)."""
        text = (text or "").strip()
        fremd = bool(sid) and sid != self.session_id
        if not text:
            raise ValueError(sprache.t("Leerer Auftrag"))
        if not self.agent or self.project is None:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        if fremd:
            self._session_ort(self.sessions.load(sid), da=True)
            self.geplant.chat_frei(sid)
        elif self.agent.free_chat():
            raise ValueError(sprache.t("Die Warteschlange gibt es nur in einem Projekt."))
        if not self.settings["model"]:
            raise ValueError(sprache.t("Bitte zuerst ein Modell auswählen."))
        with self.queue_lock:
            if sum(1 for q in self.queue if q["status"] == "wartet") >= 20:
                raise ValueError(sprache.t("Höchstens 20 wartende Aufträge."))
            item = {"id": secrets.token_hex(4), "text": text[:20000], "title": warteschlange.title(text),
                    "sid": sid or self.session_id, "status": "wartet", "nr": sum(1 for q in self.queue if not q.get("reported")) + 1}
            self.queue.append(item)
        self._queue_publish()
        self._queue_next()
        return item

    def queue_remove(self, qid: str):
        with self.queue_lock:
            self.queue = [q for q in self.queue if not (q["id"] == qid and q["status"] == "wartet")]
        self._queue_publish()

    def queue_resume(self):
        self.queue_paused = False
        self._queue_publish()
        self._queue_next()

    def _queue_next(self):
        with self.queue_lock:
            if self.queue_cur is not None or self.queue_paused or not self.agent:
                return
            item = next((q for q in self.queue if q["status"] == "wartet"), None)
            with self.geplant.lock:
                if self.agent.busy or self.comparing or self.speedtesting or self.geplant.cur:
                    return
                if item is not None:
                    self.queue_cur = item                # ab jetzt wechselt niemand mehr die Unterhaltung
                    if item.get("sid") in (None, self.session_id):
                        self._reservieren()
            if item is None:
                self._queue_report()
                return
            item["status"] = "läuft"
        if not self.agent.busy:
            try:                                         # ohne queue_lock: Wer die Unterhaltung wechselt, braucht beide Sperren
                self._queue_oeffnen(item["sid"])
            except Exception as e:  # noqa: BLE001 – sonst stünde die Warteschlange für immer
                item.update(status="fehler", error=str(e) if isinstance(e, ValueError) else
                            sprache.t("Interner Fehler: {0}: {1} (Nr. {2})", type(e).__name__, e, protokoll.error("Warteschlange", e)))
                with self.queue_lock:
                    self.queue_cur = None
                self._queue_publish()
                return self._queue_next()
            self._reservieren()
        with self.queue_lock:
            root = self.project.root
            item["root"] = str(root)
            base, why = (warteschlange.branch_ready(root) if self.settings.get("queue_branches", True)
                         else (None, sprache.t("eigene Zweige sind ausgeschaltet")))
            if base:
                branch, err = warteschlange.start(root, base, item["text"], item["nr"])
                if branch:
                    item.update(base=base, branch=branch)
                    self.project.refresh()
                    if any(m.get("role") == "user" for m in self.agent.history):
                        # frühere Aufträge dieses Chats liegen auf ihren eigenen Zweigen – nicht in diesen Dateien
                        self.agent.history.append({"role": "user", "content":
                            f"[Note: this task runs on its own new branch {branch}, started from {base}. Changes "
                            "made by earlier tasks in this chat are NOT in these files. Read the files before you "
                            "describe or change them.]"})
                else:
                    item["note"] = sprache.t("ohne eigenen Zweig – ") + err
            else:
                item["note"] = "" if is_free_dir(root) else sprache.t("ohne eigenen Zweig – ") + why
            self.agent.queued = True
        self._queue_publish()                      # die Leiste über dem Eingabefeld zeigt den laufenden Auftrag
        threading.Thread(target=self._run_turn, args=(item["text"], []), daemon=True).start()

    def _queue_oeffnen(self, sid: str) -> None:
        """Die Unterhaltung des nächsten Auftrags öffnen, fertig eingelesen, bevor er beginnt."""
        ort = self._session_ort(self.sessions.load(sid), da=True).resolve()
        neu = self.project is None or self.project.root != ort or self.indexing
        proj = Project(str(ort)) if neu else self.project
        if neu:
            proj.refresh()
        with self.wechsel:
            data, alt = self.sessions.load(sid), self.session_id
            self._set_place(proj.root)
            with self.lock:
                self.project, self.indexing, self.session_id = proj, False, sid
                self.agent = self._make_agent(proj, data)
            if neu:
                self.eichung.projekt_gewechselt()
                if not is_free_dir(proj.root):
                    self.settings.add_recent_project(str(proj.root))
            self.bus.clear()
            self.bus.weiter_zu(alt, sid)
            self.bus.publish(self._place_event(proj.root))
            self._replay(data)
        self.bus.publish({"type": "sessions"})

    def _queue_after_turn(self):
        """Ein normaler Auftrag ist fertig, während schon etwas in der Warteschlange wartet."""
        for _ in range(300):
            if not (self.agent and self.agent.busy):
                break
            time.sleep(0.1)
        self._queue_next()

    def _queue_done(self, item: dict, ev: dict):
        for _ in range(300):                       # run_turn setzt busy direkt nach turn_end zurück
            if not (self.agent and self.agent.busy):
                break
            time.sleep(0.1)
        res = ev.get("result") or {}
        item["status"] = "gestoppt" if ev.get("stopped") else "fehler" if ev.get("error") else "fertig"
        item.update(error=ev.get("error"), check=res.get("check"), ok=res.get("ok"), changed=res.get("changed", 0))
        if item.get("branch"):
            commit, err = warteschlange.finish(Path(item["root"]), item["base"], item["branch"], item["text"],
                                               (herkunft.modelle(Path(item["root"])) or [self.settings["model"]])
                                               if herkunft.an(self.settings) else None)
            item["commit"] = commit
            if not commit and not err:
                item["branch"] = None                  # ohne Änderungen: Zweig wieder gelöscht
            if err:
                item["note"] = err
                self.queue_paused = True           # Zweig-Problem: nicht blind weitermachen
                if any(q["status"] == "wartet" for q in self.queue):
                    self.melder.melden(sprache.t(meldung.HALT))
            if self.project:
                self.project.refresh()
        if self.agent:
            self.agent.queued = False
        self.save_session()                        # solange noch niemand den Chat wechseln kann
        with self.queue_lock:
            self.queue_cur = None
            if item["status"] == "gestoppt":
                self.queue_paused = True
        self._queue_publish()
        self._queue_next()

    def _queue_report(self):
        done = [q for q in self.queue if q["status"] in ("fertig", "fehler", "gestoppt") and not q.get("reported")]
        if not done:
            return
        for q in done:
            q["reported"] = True
        self.queue = [q for q in self.queue if q["status"] in ("wartet", "läuft")]
        titel = {m["id"]: m.get("title") for m in self.sessions.list()}
        self._emit({"type": "queue_report", "items": [
            {**{k: q.get(k) for k in ("nr", "title", "status", "branch", "base", "commit", "changed", "check", "ok",
                                      "error", "note", "turn")},
             **({"chat": titel.get(q["sid"]) or ""} if q.get("sid") not in (None, self.session_id) else {})} for q in done]})
        self.save_session()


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


# Was die Oberfläche über /api/settings ändern darf. Alles andere hat eigene Wege (Konto, Freigaben, zuletzt geöffnet)
# oder steht nur in der Einstellungsdatei (update_api, update_repo, github_web …): Damit ließe sich sonst umleiten, woher die
# App ihre Updates holt und wohin sie den GitHub-Schlüssel schickt.
EINSTELLBAR = {"backend", "ollama_url", "openai_url", "model", "num_ctx", "ctx_auto", "ctx_cloud", "vram_frei", "tool_mode", "max_steps", "steps_auto",
               "command_timeout", "auto_update", "think", "ocr", "selftest", "beweis", "lint", "rule_review", "task_branch", "plan_mode",
               "web_access", "web_searxng_url", "web_engine", "web_ollama_key", "ui_zoom", "ui_prefs", "work_mode",
               "permission_mode", "chat_project", "language", "ollama_no_mmap", "unload_on_exit", "notify_done", "sandbox", "linux", "notizen", "herkunft", "nachrichten", "pr_beobachten", "pr_beheben"}


class ConfirmNeeded(ValueError):
    """GitHub-Aktion braucht eine Bestätigung des Nutzers (siehe github.NeedsConfirm)."""

    def __init__(self, e: "github.NeedsConfirm"):
        super().__init__(str(e))
        self.need, self.findings, self.info = e.need, e.findings, e.info


# Was die Seite laden darf: nur eigene Dateien. Eingeschleustes HTML könnte so weder Skripte starten noch etwas nach
# draußen schicken. Stile stehen vielfach direkt im HTML (style="…"), Skripte nie.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://avatars.githubusercontent.com; "
       "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# Im eigenen Fenster ruft pywebview Python über eval() und new Function auf (Ordner-Dialog). Das bleibt erlaubt; Skripte
# in eingeschleustem HTML startet der Browser trotzdem nicht. Geprüft unter Windows: tests/test_fenster_windows.py
CSP_FENSTER = CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-eval'")


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30                # Sekunden ohne Daten; der Ereignisstrom sendet alle 15 s und bleibt offen

        def log_message(self, *a):
            pass

        # ---- Helfer ----
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _auth(self, query: dict) -> bool:
            tok = self.headers.get("X-Kern-Token") or (query.get("token") or [""])[0]
            return secrets.compare_digest(tok.encode("utf-8", "replace"), app.token.encode())

        def end_headers(self):
            """Schutz-Kopfzeilen für jede Antwort, auch für Fehler und den Ereignisstrom."""
            self.send_header("Content-Security-Policy", CSP_FENSTER if app.native_window else CSP)
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")      # die Adresse der Startseite enthält den Zugang
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            super().end_headers()

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _abgelehnt(self, code: int, text: bytes):
            """Ablehnen und trennen: Der ungelesene Rest der Anfrage gälte sonst als nächste Anfrage."""
            self.close_connection = True
            self._send(code, text, "text/plain")

        def _body(self, hoechstens: int = 0) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > (hoechstens or (15_000_000 if self.path.startswith("/api/attach") else 5_000_000)):
                self.close_connection = True
                raise ValueError(sprache.t("Anfrage zu groß"))
            try:
                raw = self.rfile.read(n) if n else b"{}"
            except TimeoutError:                # angekündigt, aber nie geschickt
                raise ConnectionAbortedError from None
            return json.loads(raw or b"{}")

        # ---- GET ----
        def do_GET(self):
            if not self._host_ok():
                return self._abgelehnt(403, b"forbidden")
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/":
                if not self._auth(q):       # sonst holte sich jedes Programm auf dem Rechner hier den Zugang
                    return self._send(403, sprache.t("Bitte AI Code Assistant über das eigene Fenster öffnen.").encode("utf-8"),
                                      "text/plain; charset=utf-8")
                html = _seite().replace("__KERN_TOKEN__", app.token)
                prefs = json.dumps(clean_prefs(app.settings.get("ui_prefs")), ensure_ascii=False)
                html = html.replace("__UI_PREFS__", escape(prefs, quote=True))
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if u.path == "/start":          # Seite im Browser, ohne Zugang: den holt sie sich über /api/start
                html = _seite().replace("__KERN_TOKEN__", "").replace("__UI_PREFS__", "{}")
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if u.path in STATIC:
                return self._send(200, _ui_file(u.path[1:]), STATIC[u.path] + "; charset=utf-8")
            if not u.path.startswith("/api/"):
                return self._send(404, b"not found", "text/plain")
            if not self._auth(q):
                return self._abgelehnt(401, b"unauthorized")
            if u.path == "/api/state":
                return self._json(app.state((q.get("sicht") or [""])[0]))
            if u.path == "/api/github/repos":
                try:
                    return self._json({"ok": True, "repos": app.github_repos()})
                except ValueError as e:
                    return self._json({"ok": False, "error": str(e)}, 400)
            if u.path == "/api/system":
                return self._json(hardware.live())
            if u.path == "/api/cloud_usage":
                from . import cloudnutzung
                if app.backend.name != "ollama":
                    return self._json({"ok": False, "error": sprache.t("Die Cloud-Nutzung gibt es nur mit Ollama.")})
                return self._json(cloudnutzung.holen(app.backend.url))
            if u.path in ("/api/model_search", "/api/model_tags"):
                from . import modellsuche
                eins = lambda k: (q.get(k) or [""])[0]      # noqa: E731
                try:
                    if u.path == "/api/model_tags":
                        return self._json({"ok": True, "varianten": modellsuche.varianten(eins("name"))})
                    return self._json({"ok": True, **modellsuche.suchen(eins("q"), eins("wo"), q.get("f") or [], eins("o"), eins("s"),
                                                                       int(eins("page")) if eins("page").isdecimal() else 1)})
                except web.WebError as e:
                    return self._json({"ok": False, "error": str(e)})
            if u.path == "/api/languages":
                from . import sprachen, werkzeuge
                return self._json({**sprachen.overview(plugins.aus(app.settings)), "tools": werkzeuge.plan(list(app.project.files) if app.project else (), app.project.root if app.project else None, plugins.aus(app.settings)), "tools_job": app.tools_job})
            if u.path == "/api/db":
                from . import datenbank
                have = datenbank.drivers()
                return self._json({"databases": datenbank.public(datenbank.load()), "types": [
                    {"id": k, "label": sprache.t(t["label"]), "port": t["port"], "install": t["install"],
                     "driver": (datenbank.pick_driver(k, have) or "") if t["drivers"] else None}
                    for k, t in datenbank.TYPES.items()]})
            if u.path == "/api/ssh":
                from . import ssh
                return self._json({"servers": ssh.public(ssh.load()), "ssh": bool(ssh.programm()), "schluessel": ssh.eigener_schluessel()[1]})
            if u.path == "/api/logins":
                from . import geheim, zugaenge
                try:
                    return self._json({"logins": zugaenge.public(), "encrypted": geheim.available(),
                                       "types": [{"id": k, "label": sprache.t(v["label"])} for k, v in zugaenge.ARTEN.items()],
                                       "pages": app.website_seiten()})
                except zugaenge.ZugangFehler as e:
                    return self._json({"logins": [], "types": [], "encrypted": geheim.available(), "error": str(e)})
            if u.path == "/api/mcp":
                root = app.project.root if app.project and not is_free_dir(app.project.root) else None
                return self._json({"servers": mcp.MANAGER.status(root), "starting": app.mcp_starting,
                                   "project": mcp.project_file(root), "open": bool(root)})
            if u.path == "/api/beobachten":
                return self._json(app.beobachtung.ansicht())
            if u.path == "/api/geplant":
                return self._json(app.geplant.ansicht())
            if u.path == "/api/linux":
                from . import linux
                return self._json({**linux.stand(app.settings), "job": app.linux_job})
            if u.path == "/api/tools/veraltet":
                return self._json(app.tools_veraltet())
            if u.path == "/api/tools/job":
                return self._json(app.tools_job)
            if u.path == "/api/attachment":
                # nur Bilder ausliefern (Vorschau im Chat) – mit festem Bildtyp, nie als HTML
                m = attachments.meta((q.get("id") or [""])[0])
                if not m or m["kind"] != "image" or not m["mime"].startswith("image/") or "svg" in m["mime"]:
                    return self._send(404, b"not found", "text/plain")
                return self._send(200, attachments.path(m["id"]).read_bytes(), m["mime"])
            if u.path == "/api/angebot":
                return self._datei(*((q.get(k) or [""])[0] for k in ("id", "nr", "sicht")))
            if u.path == "/api/browse":
                return self._json(browse((q.get("path") or [""])[0]))
            if u.path == "/api/events":
                return self._events((q.get("replay") or ["0"])[0] == "1", (q.get("sicht") or [""])[0])
            return self._send(404, b"not found", "text/plain")

        def _datei(self, kennung: str, nr: str, sicht: str):
            """Angebotene Datei zum Herunterladen, in Stücken und nie als Seite."""
            try:
                p = app.angebotene_datei(kennung, nr, sicht)
                f = p.open("rb")
            except (ValueError, OSError):
                return self._send(404, b"not found", "text/plain")
            with f:
                rest = os.fstat(f.fileno()).st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(rest))
                self.send_header("Content-Disposition", angebot.kopfzeile(p.name))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while rest > 0 and (teil := f.read(min(rest, 1 << 20))):
                        self.wfile.write(teil)
                        rest -= len(teil)
                except OSError:                 # abgebrochen
                    pass
                self.close_connection = self.close_connection or rest > 0

        def _events(self, replay: bool, sicht: str = ""):
            lesen = None
            if sicht and sicht != app.session_id:
                try:
                    lesen = sessions.compact_events(app.sessions.load(sicht).get("events") or [])
                except ValueError:
                    pass                    # inzwischen gelöscht: die offene Unterhaltung zeigen
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = app.bus.subscribe(replay, lesen)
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
                return self._abgelehnt(403, b"forbidden")
            u = urlparse(self.path)
            if u.path == "/api/start":
                try:
                    code = str(self._body(1000).get("code") or "")
                except (ValueError, AttributeError):
                    code = ""
                if not self._auth({}) and not app.start_einloesen(code):
                    return self._abgelehnt(401, b"unauthorized")
                return self._json({"token": app.token, "prefs": clean_prefs(app.settings.get("ui_prefs"))})
            if not self._auth(parse_qs(u.query)):
                return self._abgelehnt(401, b"unauthorized")
            try:
                b = self._body()
                p = u.path
                if p == "/api/settings":
                    app.update_settings(b)
                elif p == "/api/project":
                    app.open_project(str(b.get("path", "")))
                elif p == "/api/project/new":
                    return self._json({"ok": True, "path": app.new_project(str(b.get("name", "")))})
                elif p == "/api/project/reveal":
                    app.reveal_project()
                elif p in ("/api/angebot/pruefen", "/api/angebot/zeigen"):
                    f = app.angebotene_datei(str(b.get("id", "")), b.get("nr"), str(b.get("sicht") or ""))
                    if p.endswith("zeigen"):
                        from . import diagnose
                        diagnose.reveal(f)
                elif p == "/api/tools/install":
                    # E1: fehlende Werkzeuge in den Datenordner laden (nur auf Knopfdruck des Nutzers)
                    ids = [str(x) for x in (b.get("ids") or [])][:10]
                    if b.get("nur_fehlende") is True:      # Knopf in einer älteren Nachricht: vielleicht ist es längst da
                        from . import werkzeuge
                        werkzeuge.activate()
                        if not (ids := [i for i in ids if not werkzeuge._have(i)]):
                            return self._json({"ok": True, "da": True})
                    if not app.start_tools_install(ids, neu=b.get("neu") is True):
                        return self._json({"ok": False, "error": sprache.t("Die Einrichtung läuft schon.")}, 409)
                    return self._json({"ok": True})
                elif p in ("/api/linux/install", "/api/linux/remove", "/api/linux/db/install", "/api/linux/db/remove"):       # nur auf Knopfdruck des Nutzers
                    if not app.start_linux(entfernen=p.endswith("remove"), datenbanken="/db/" in p):
                        return self._json({"ok": False, "error": sprache.t("Die Einrichtung läuft schon.")}, 409)
                    return self._json({"ok": True})
                elif baustein := next((x for x in plugins.bausteine() if p == f"/api/{x.id}/install"), None):
                    ok, msg = baustein.laden(lambda m: None)           # nur auf Knopfdruck des Nutzers
                    if ok:
                        from . import werkzeuge
                        werkzeuge.merken(baustein.id)
                    if ok and app.project:
                        app.project.refresh()
                    return self._json({"ok": ok, "message": msg})
                elif p == "/api/projects_dir":
                    app.set_projects_dir(str(b.get("path", "")))
                elif p == "/api/pull":
                    app.pull(str(b.get("model", "")).strip(), use=b.get("use", True) is not False)
                elif p == "/api/chat":
                    text = str(b.get("text", "")).strip()
                    ids = [str(x) for x in (b.get("attachments") or [])][:10]
                    if not text and ids:
                        text = sprache.t("Sieh dir den Anhang an.")
                    if not text:
                        raise ValueError(sprache.t("Leere Nachricht"))
                    app.einlesen_abwarten()          # vor der Frage nach den Rechten: Ohne Agenten entfiele sie
                    if not b.get("read_ok") and app.write_access_missing(text):
                        return self._json({"ok": True, "need_access": True})
                    app.chat(text, ids)
                elif p == "/api/attach":
                    return self._json({"ok": True, "attachment": attachments.save(str(b.get("name", "")),
                                                                                  str(b.get("data", "")))})
                elif p == "/api/stop":
                    if app.agent:
                        app.agent.stop()
                elif p == "/api/program/stop":
                    # A2: „Beenden“ am laufenden Programm im Arbeitsblock
                    if not (programme.beenden(str(b["key"])) if b.get("key") else
                            app.agent and app.agent.toolbox.programs.stop(b.get("id"), "user")):
                        raise ValueError(sprache.t("Dieses Programm läuft nicht mehr."))
                elif p == "/api/program/open":
                    # Seite eines laufenden Programms oder die Anwendung eines Plugins, die dafür auch startet
                    if b.get("anwendung"):
                        if not app.agent or not app.project:
                            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
                        url = anwendungen.oeffnen(str(b["anwendung"]), app.project.root, app.settings, app.agent.toolbox.programs)
                    elif not (url := programme.adresse_von(str(b.get("key")))):
                        raise ValueError(sprache.t("Dieses Programm läuft nicht mehr."))
                    import webbrowser
                    webbrowser.open(url)
                    return self._json({"ok": True, "url": url})
                elif p == "/api/permission":
                    if not app.agent or not app.agent.answer_permission(str(b.get("id")), str(b.get("answer"))[:8000]):
                        raise ValueError(sprache.t("Keine offene Rückfrage"))
                elif p in ("/api/db/save", "/api/db/test"):
                    from . import datenbank
                    try:
                        if p == "/api/db/save":
                            entry = datenbank.upsert(b)
                        elif b.get("saved"):
                            entry = next((e for e in datenbank.load() if e["name"] == str(b["saved"])), None)
                            if not entry:
                                raise ValueError(sprache.t("Diese Datenbank gibt es nicht mehr."))
                        else:
                            entry = datenbank.prepare(b)
                        if app.agent:               # neue Verbindung: frühere Freigaben gelten nicht weiter
                            tb = app.agent.toolbox
                            tb.allowed_db = {a for a in tb.allowed_db if p.endswith("/test") or a[0] != entry["name"]}
                        try:
                            return self._json({"ok": True, "works": True, "message": datenbank.test(entry)})
                        except datenbank.DbError as e:
                            return self._json({"ok": True, "works": False, "message": str(e)})
                    except datenbank.DbError as e:
                        raise ValueError(str(e)) from e
                elif p.startswith("/api/ssh/"):
                    from . import ssh
                    name = str(b.get("name", ""))
                    try:
                        if p == "/api/ssh/save":
                            return self._json({"ok": True, "name": ssh.upsert(b)["name"]})
                        if p == "/api/ssh/key":
                            return self._json({"ok": True, "schluessel": ssh.schluessel_anlegen()})
                        if p == "/api/ssh/look":
                            return self._json({"ok": True, "works": True, **ssh.nachsehen(name)})
                        if p == "/api/ssh/confirm":
                            ssh.bestaetigen(name, str(b.get("fingerprint", "")))
                        elif p == "/api/ssh/test":
                            return self._json({"ok": True, "works": True, "message": ssh.test(name)})
                        elif p == "/api/ssh/enable":
                            ssh.set_enabled(name, bool(b.get("enabled")))
                        elif p == "/api/ssh/remove":
                            ssh.remove(name)
                    except ssh.SshError as e:
                        return self._json({"ok": True, "works": False, "message": str(e)})
                elif p == "/api/db/enable":
                    from . import datenbank
                    datenbank.set_enabled(str(b.get("name", "")), bool(b.get("enabled")))
                elif p == "/api/db/remove":
                    from . import datenbank
                    datenbank.remove(str(b.get("name", "")))
                elif p.startswith("/api/logins/"):
                    from . import zugaenge
                    try:
                        if p == "/api/logins/save":
                            entry = zugaenge.upsert(b)
                            if app.agent:           # andere Adresse oder anderer Benutzer: frühere Freigaben gelten nicht weiter
                                tb = app.agent.toolbox
                                tb.allowed_login = {a for a in tb.allowed_login if a[0] != entry["name"]}
                        elif p == "/api/logins/test":
                            entry = zugaenge.gespeichert(str(b.get("name", "")))
                        elif p == "/api/logins/enable":
                            zugaenge.set_enabled(str(b.get("name", "")), bool(b.get("enabled")))
                            return self._json({"ok": True})
                        elif p == "/api/logins/remove":
                            zugaenge.remove(str(b.get("name", "")))
                            return self._json({"ok": True})
                        else:
                            return self._json({"error": "not found"}, 404)
                        try:
                            return self._json({"ok": True, "works": True, "name": entry["name"], "message": zugaenge.test(entry)})
                        except zugaenge.ZugangFehler as e:
                            return self._json({"ok": True, "works": False, "name": entry["name"], "message": str(e)})
                    except zugaenge.ZugangFehler as e:
                        raise ValueError(str(e)) from e
                elif p == "/api/mcp/save":
                    mcp.upsert({k: b.get(k) for k in ("name", "command", "args", "env", "env_remove", "url", "key",
                                                       "key_remove", "enabled", "client_id", "client_secret", "im_projekt")},
                               app.project.root if app.project and not is_free_dir(app.project.root) else None)
                    app.restart_mcp()
                elif p == "/api/mcp/remove":
                    mcp.remove(str(b.get("name", "")))
                    app.restart_mcp()
                elif p == "/api/mcp/login":
                    mcp.mcp_oauth.starten(str(b.get("name", "")), oberflaeche=True, fertig=app.restart_mcp)
                elif p == "/api/mcp/login/cancel":
                    mcp.mcp_oauth.abbrechen(str(b.get("name", "")))
                elif p == "/api/mcp/logout":
                    mcp.mcp_oauth.abmelden(str(b.get("name", "")))
                    app.restart_mcp()
                elif p == "/api/mcp/retry":
                    app.restart_mcp()
                elif p == "/api/mcp/import":
                    if not app.project or is_free_dir(app.project.root):
                        raise ValueError(sprache.t("Kein Projekt geöffnet."))
                    mcp.import_project(app.project.root, summen=[str(x) for x in b.get("summen") or []])
                    app.restart_mcp()
                elif p == "/api/approvals/remove":
                    # F1: gemerkte Befehlsfreigabe in der Projektumgebung löschen
                    if not app.project or not freigaben.remove(app.project.root, str(b.get("entry", ""))):
                        raise ValueError(sprache.t("Diese Freigabe gibt es nicht mehr."))
                elif p == "/api/rewind/info":
                    return self._json({"ok": True, **app.rewind_info(str(b.get("turn", "")))})
                elif p == "/api/rewind":
                    return self._json({"ok": True, **app.rewind(str(b.get("turn", "")), bool(b.get("code")), bool(b.get("chat")),
                                                                 bool(b.get("fork")), b.get("files") or [])})
                elif p == "/api/rewind/undo":
                    return self._json({"ok": True, "files": app.rewind_undo(str(b.get("id", "")))})
                elif p == "/api/geplant/save":          # I2: geplante Aufträge
                    return self._json({"ok": True, "id": app.geplant.sichern(b)})
                elif p == "/api/geplant/enable":
                    app.geplant.schalten(str(b.get("id", "")), bool(b.get("enabled")))
                elif p == "/api/geplant/delete":
                    app.geplant.loeschen(str(b.get("id", "")))
                elif p == "/api/geplant/run":
                    app.geplant.jetzt(str(b.get("id", "")))
                elif p == "/api/geplant/uebernehmen":       # Nachtschicht: Ergebnis in den Projektordner holen
                    return self._json({"ok": True, **app.geplant_uebernehmen(str(b.get("id", "")))})
                elif p == "/api/geplant/verwerfen":
                    return self._json({"ok": True, **app.geplant.verwerfen(str(b.get("id", "")))})
                elif p == "/api/geplant/stop":
                    app.geplant.stoppen()
                elif p == "/api/steer":
                    return self._json({"ok": True, "id": app.steer(str(b.get("text", "")))})
                elif p == "/api/kommentare":
                    # G5: gesammelte Zeilenkommentare zu einem Auftragstext zusammensetzen
                    return self._json({"ok": True, "text": zeilenkommentar.auftrag(
                        app.agent, b.get("items"), STEER_MAX if b.get("steer") else zeilenkommentar.MAX_AUFTRAG)})
                elif p == "/api/fenster":
                    app.melder.fokus(str(b.get("id", ""))[:40], b.get("aktiv") is True)
                elif p == "/api/queue/add":
                    app.einlesen_abwarten()
                    return self._json({"ok": True, "item": {k: v for k, v in app.queue_add(str(b.get("text", "")), str(b.get("sid") or "")).items()
                                                            if k in ("id", "title", "status", "nr")}})
                elif p == "/api/queue/remove":
                    app.queue_remove(str(b.get("id", "")))
                elif p == "/api/queue/resume":
                    app.queue_resume()
                elif p == "/api/undo":
                    if app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis AI Code Assistant fertig ist."))
                    return self._json({"ok": True, **app.undo(str(b.get("turn")), b.get("gesehen"))})
                elif p == "/api/changes/diff":
                    return self._json({"ok": True, "file": app.zwischen_diff(str(b.get("turn")), str(b.get("path")))})
                elif p == "/api/undo/zurueck":
                    return self._json({"ok": True, **app.undo_zurueck(str(b.get("turn")))})
                elif p == "/api/reject_hunk":
                    if not app.agent:
                        raise ValueError(sprache.t("Keine Sitzung offen"))
                    if app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis AI Code Assistant fertig ist."))
                    f = app.agent.reject_hunk(str(b.get("turn")), str(b.get("path")), int(b.get("hunk", -1)),
                                              str(b.get("text", "")))
                    app.bus.publish({"type": "hunk_rejected", "turn": b.get("turn"), "path": b.get("path"), "file": f,
                                     "hunk": str(b.get("text", "")), "rid": secrets.token_hex(4)})
                    app.save_session()
                    return self._json({"ok": True, "file": f})
                elif p == "/api/pruefungen/xunit":
                    # X1: bleibende C#-Prüfungen in ein xUnit-Projekt umwandeln – nur auf Knopfdruck
                    from . import pruefungen
                    if not app.project:
                        raise ValueError(sprache.t("Kein Projekt geöffnet"))
                    if app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis der Auftrag fertig ist."))
                    files = pruefungen.to_xunit(app.project.root)
                    app.project.refresh()
                    return self._json({"ok": True, "files": files})
                elif p in ("/api/pruefungen/keep", "/api/pruefungen/create"):
                    # T1/T2: bleibende Prüfungen – nur auf Knopfdruck, nie ungefragt
                    if not app.agent:
                        raise ValueError(sprache.t("Kein Projekt geöffnet"))
                    if app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis der Auftrag fertig ist."))
                    if p.endswith("keep"):
                        files = app.agent.keep_selftest(str(b.get("turn", "")))
                        res = {"ok": True, "files": files}
                    else:
                        res = {"ok": True, **app.agent.create_pruefungen()}
                    return self._json(res)
                elif p in ("/api/beweis", "/api/beweis/stop"):
                    # Sprint 24: Beweisprüfung auf Knopfdruck beginnen oder beenden
                    if not app.agent:
                        raise ValueError(sprache.t("Kein Projekt geöffnet"))
                    if p.endswith("stop"):
                        app.agent.beweis.stoppen()
                    elif app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis der Auftrag fertig ist."))
                    else:
                        app.agent.beweis.starten(str(b.get("turn", "")))
                    return self._json({"ok": True})
                elif p == "/api/pruefaufgabe":
                    # V3: gelösten Auftrag als eigene Prüfaufgabe für den Modellvergleich speichern
                    from . import eigene_aufgaben
                    if not app.agent:
                        raise ValueError(sprache.t("Kein Projekt geöffnet"))
                    if app.beschaeftigt():
                        raise ValueError(sprache.t("Bitte warten, bis der Auftrag fertig ist."))
                    task = eigene_aufgaben.from_agent(app.agent, str(b.get("turn", "")), b.get("titel") or None)
                    app._suites_cache = None                  # Umfang „Eigene Aufgaben“ neu zählen
                    return self._json({"ok": True, "task": task})
                elif p in ("/api/eigene/rename", "/api/eigene/delete"):
                    # B4: eigene Prüfaufgaben verwalten – nur IDs, die eigene_aufgaben.load() kennt
                    from . import eigene_aufgaben
                    if app.comparing:
                        raise ValueError(sprache.t("Bitte warten, bis der Modellvergleich fertig ist."))
                    tid = str(b.get("id", ""))
                    if p.endswith("rename"):
                        title = eigene_aufgaben.rename(tid, str(b.get("titel", "")))
                    elif not eigene_aufgaben.delete(tid):
                        raise ValueError(sprache.t("Diese Aufgabe gibt es nicht mehr."))
                    app._suites_cache = None
                    return self._json({"ok": True, **({"titel": title} if p.endswith("rename") else {})})
                elif p == "/api/github/connect":
                    return self._json({"ok": True, "user": app.github_connect(str(b.get("token", "")))})
                elif p == "/api/project/subfolder":
                    return self._json({"ok": True, "path": app.create_subfolder(str(b.get("name", "")))})
                elif p == "/api/project/rules":
                    root = app.rules_root()
                    return self._json({"ok": True, "text": projektregeln.read(root) or sprache.t(projektregeln.TEMPLATE),
                                       "path": projektregeln.REL_PATH, "exists": projektregeln.path(root).exists(),
                                       "wartet": projektregeln.count(root) > 0 and not projektregeln.ist_frei(root)})
                elif p.startswith("/api/skills"):
                    # H1: Übersicht, Ansehen, Freigabe und An/Aus in den Einstellungen
                    root = app.project.root if app.project and not is_free_dir(app.project.root) else None
                    sid, what = str(b.get("id", "")), p.removeprefix("/api/skills")
                    if what == "/show":
                        return self._json({"ok": True, **skills.show(root, sid)})
                    if what == "/trust":
                        skills.trust(root, sid, str(b.get("digest", "")))
                    elif what == "/untrust":
                        skills.untrust(root, sid)
                    elif what == "/switch":
                        skills.switch(root, sid, bool(b.get("on")))
                    elif what == "/folder":
                        from . import diagnose
                        diagnose.reveal(skills.create_folder())
                    elif what:
                        raise ValueError(sprache.t("Unbekannte Aktion."))
                    return self._json({"ok": True, **skills.overview(root)})
                elif p in ("/api/plugins", "/api/plugins/switch", "/api/plugins/choose"):
                    if p.endswith("choose"):
                        plugins.waehlen(app.settings, str(b.get("id", "")), str(b.get("auswahl", "")), str(b.get("wert", "")))
                    if p.endswith("switch"):
                        plugins.schalten(app.settings, str(b.get("id", "")), b.get("on") is True)
                        if app.agent:
                            app.agent.system = None      # Anweisungen und Werkzeuge ab dem nächsten Auftrag neu
                    root = app.project.root if app.project and not is_free_dir(app.project.root) else None
                    return self._json({"ok": True, **plugins.uebersicht(root, app.settings)})
                elif p.startswith(("/api/notizen", "/api/rollen", "/api/projekttexte")):
                    from . import projekttexte
                    root = app.project.root if app.project and not is_free_dir(app.project.root) else None
                    teil = notizen if p.startswith("/api/notizen") else rollen if p.startswith("/api/rollen") else projekttexte
                    return self._json({"ok": True, **teil.anfrage(root, re.sub(r"^/api/[a-z]+", "", p), b)})
                elif p == "/api/project/hooks":
                    root = app.rules_root()
                    return self._json({"ok": True, "text": hooks.read(root) or sprache.t(hooks.TEMPLATE), "path": hooks.REL_PATH,
                                       **hook_ereignisse.fuer_oberflaeche(root)})
                elif p == "/api/project/testbefehl":
                    root = app.rules_root()
                    return self._json({"ok": True, "eigen": testbefehl.eigener(root), "erkannt": app.project.detect_test_command(erkannt=True) or ""})
                elif p == "/api/project/testbefehl/save":
                    testbefehl.festlegen(app.rules_root(), str(b.get("befehl", "")))
                elif p == "/api/project/hooks/save":
                    root = app.rules_root()
                    neu = {rel: hook_ereignisse.pruefen(b[k], rel) for k, rel in
                           (("vor", hook_ereignisse.VOR), ("ende", hook_ereignisse.ENDE)) if k in b}
                    text = str(b.get("text", ""))[:20000]
                    if "text" in b and (hooks.parse(text) or hooks.path(root).exists()):
                        text = text.replace("\r\n", "\n")
                        hooks.write(root, text)
                        hooks.trust(root, text)    # selbst geschrieben = freigegeben
                    for rel, t in neu.items():
                        hook_ereignisse.speichern(root, rel, t)
                    return self._json({"ok": True, "count": hooks.count(root) + hook_ereignisse.anzahl(root)})
                elif p == "/api/project/rules/save":
                    projektregeln.write(app.rules_root(), str(b.get("text", "")))
                elif p == "/api/project/rules/add":
                    rules = [str(r)[:300] for r in (b.get("rules") or [])][:10]
                    return self._json({"ok": True, "added": projektregeln.add(app.rules_root(), rules)})
                elif p == "/api/project/rules/dismiss":
                    if app.agent:
                        app.agent.rule_dismissed.update(str(r) for r in (b.get("rules") or [])[:10])
                elif p == "/api/project/broad_ok":
                    app.broad_ok()
                elif p == "/api/project/git_trust":
                    app.git_vertrauen(str(b.get("hash", "")), str(b.get("answer", "")))
                elif p == "/api/access":
                    app.set_access(str(b.get("access", "")))
                elif p == "/api/project/none":
                    app.open_free_chat()
                elif p == "/api/github/login":
                    return self._json({"ok": True, **app.github_login_start()})
                elif p == "/api/github/login/cancel":
                    app.github_login_cancel()
                elif p == "/api/github/disconnect":
                    app.github_disconnect()
                elif p == "/api/github/open":
                    return self._json({"ok": True, "path": app.github_open(str(b.get("full_name", "")))})
                elif p == "/api/checkpoint/restore":
                    return self._json({"ok": True, **app.checkpoint_restore(str(b.get("id", "")), b.get("gesehen"))})
                elif p == "/api/git/push":
                    return self._json({"ok": True, "result": app.git_push(str(b.get("message", "")), bool(b.get("as_pr")),
                                                                          bool(b.get("secrets_ok")), str(b.get("hooks", "")))})
                elif p == "/api/github/scan":
                    return self._json({"ok": True, "result": app.github_scan()})
                elif p == "/api/github/overview":
                    return self._json({"ok": True, **app.github_overview()})
                elif p == "/api/github/license":
                    return self._json({"ok": True, "result": app.github_license(
                        str(b.get("kind", "")), str(b.get("name", "")), str(b.get("year", "")), bool(b.get("overwrite")))})
                elif p == "/api/github/move":
                    return self._json({"ok": True, "result": app.github_move(
                        str(b.get("target", "")), bool(b.get("public_ok")), bool(b.get("secrets_ok")), str(b.get("hooks", "")))})
                elif p == "/api/git/branches":
                    return self._json({"ok": True, "branches": app.git_branches()})
                elif p == "/api/git/switch":
                    return self._json({"ok": True, "git": app.git_switch(str(b.get("branch", "")))})
                elif p == "/api/git/task_new":
                    return self._json({"ok": True, "result": app.git_task_new()})
                elif p == "/api/pr" or p.startswith("/api/pr/"):
                    return self._json({"ok": True, **app.pr_wache.api(app, p, b)})
                elif p.startswith("/api/beobachten/"):
                    return self._json({"ok": True, **app.beobachtung.api(p, b)})
                elif p in ("/api/website/done", "/api/website/unlink"):
                    root = app.project.root if app.project else None
                    if root is None or is_free_dir(root):
                        raise ValueError(sprache.t("Dafür braucht es ein geöffnetes Projekt."))
                    try:
                        if p.endswith("done"):
                            website.abgeglichen(root)
                        else:
                            website.loesen(root, [str(b.get("ref", ""))], str(b.get("url", "")))
                    except website.ZugangFehler as e:
                        raise ValueError(str(e)) from e
                    return self._json({"ok": True})
                elif p == "/api/git/cleanup":
                    return self._json({"ok": True, "result": app.git_cleanup()})
                elif p == "/api/git/pull":
                    return self._json({"ok": True, "result": app.git_pull()})
                elif p == "/api/git/fetch":
                    return self._json({"ok": True, "git": app.git_fetch()})
                elif p == "/api/github/publish":
                    return self._json({"ok": True, "repo": app.github_publish(
                        str(b.get("name", "")), bool(b.get("private", True)), str(b.get("description", "")),
                        bool(b.get("secrets_ok")), str(b.get("hooks", "")))})
                elif p == "/api/whats_new/seen":
                    app.settings.update(last_seen_version=__version__)
                elif p == "/api/diagnose":
                    from . import diagnose
                    path = diagnose.build(extra={"modell": app.settings.get("model"),
                                                 "server": app.settings.get("backend")},
                                          laufend=app.agent.zwischenstand() if app.agent else None,
                                          projekt=app.project.root if app.project else None)
                    diagnose.reveal(path)
                    return self._json({"ok": True, "path": str(path), "hinweis": diagnose.hinweis()})
                elif p == "/api/commands":
                    from . import befehle
                    root = app.project.root if app.project and not (app.agent and app.agent.free_chat()) else None
                    alle = befehle.all_commands(root) + skills.commands(root)
                    alle += [c for c in plugins.befehle(root, app.settings) if c["name"] not in {x["name"] for x in alle}]
                    return self._json({"ok": True, "commands": [
                        {**{k: c.get(k, "") for k in ("name", "beschreibung", "argumente", "quelle", "plugin", "modus")},
                         **({"beschreibung": (c["beschreibung"] + sprache.t(" · braucht deine Freigabe")).strip(" ·")}
                            if c.get("frei") is False else {})}
                        for c in alle], "dir": befehle.PROJECT_DIR if root else ""})
                elif p == "/api/files/find":
                    # C3: Vorschläge für „@datei“ – Name zuerst, dann Pfad; Ordner mit Punkt am Anfang zuletzt
                    q = str(b.get("q", "")).lower().replace("\\", "/")
                    files = list(app.project.files) if app.project and not (app.agent and app.agent.free_chat()) else []
                    def rank(f):
                        name = f.rsplit("/", 1)[-1].lower()
                        return (0 if name.startswith(q) else 1 if q in name else 2, "/." in "/" + f, len(f), f)
                    hits = sorted((f for f in files if q in f.lower()), key=rank)[:30]
                    ziele = app.agent.postfach.vorschlaege(q, app.agent._post_ort(), app.settings) if app.agent and app.agent.postfach else []
                    return self._json({"ok": True, "files": hits, "total": len(files), "ziele": ziele})
                elif p == "/api/commands/example":
                    from . import befehle, diagnose
                    if not app.project:
                        raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
                    f = befehle.create_example(app.project.root)
                    diagnose.reveal(f)
                    return self._json({"ok": True, "path": str(f)})
                elif p == "/api/notices/reveal":
                    from . import diagnose
                    # Die Lizenz aus kern/: LICENSE im Programmordner kann nach einem Update noch die alte sein,
                    # denn Fassungen bis 0.29.0 ersetzen dort nur den Programmcode
                    name = "kern/lizenzen/AGPL-3.0.txt" if b.get("which") == "license" else "THIRD-PARTY-NOTICES.md"
                    f = Path(__file__).resolve().parent.parent / name
                    if not f.exists():
                        raise ValueError(sprache.t("{0} fehlt im Programmordner.", name))
                    diagnose.reveal(f)
                    return self._json({"ok": True, "path": str(f)})
                elif p == "/api/log/reveal":
                    from . import diagnose, protokoll
                    f = protokoll.log_file()
                    if not f.exists():
                        raise ValueError(sprache.t("Noch kein Fehlerprotokoll – bisher ist nichts schiefgegangen."))
                    diagnose.reveal(f)
                    return self._json({"ok": True, "path": str(f)})
                elif p == "/api/open_url":
                    url = str(b.get("url", ""))
                    # nur Web-Links (vom Nutzer angeklickt), nie Dateien oder Programme
                    if not re.match(r"^https?://[^\s/]+\.[^\s]+$", url):
                        raise ValueError(sprache.t("Nur Web-Links können geöffnet werden."))
                    import webbrowser
                    webbrowser.open(url)
                elif p in ("/api/freigabe", "/api/freigabe/anlegen", "/api/freigabe/wiederherstellen",
                           "/api/freigabe/sicherungscode", "/api/freigabe/freigeben"):
                    return self._json({"ok": True, **app.freigabe(p.removeprefix("/api/freigabe").strip("/"), b)})
                elif p == "/api/update/check":
                    app.start_update_check(install=b.get("install"))
                elif p == "/api/update/install":
                    threading.Thread(target=app.install_update, args=(app.update.get("latest"),), daemon=True).start()
                elif p == "/api/update/installer":
                    app.installer_update()
                elif p == "/api/restart":
                    app.restart()
                elif p == "/api/speedtest":
                    return self._json({"ok": True, "result": app.speedtest()})
                elif p == "/api/compare":
                    cc = int(b.get("cloud_ctx") or 0)
                    if b.get("suite") == "eigene" and not compare.tasks_for("eigene"):
                        raise ValueError(sprache.t("Noch keine eigenen Aufgaben. Nach einem gelösten Auftrag auf "
                                         "„Als Prüfaufgabe speichern“ klicken."))
                    if b.get("suite") == "projekt" and not compare.tasks_for("projekt"):
                        raise ValueError(sprache.t("Bestätige zuerst mindestens eine Aufgabe aus deinem Projekt."))
                    app.compare_start(list(b.get("models") or []), bool(b.get("quality")),
                                      max(1, min(10, int(b.get("repeats") or 1))),
                                      b.get("suite") if b.get("suite") in compare.SUITES else "standard",
                                      cc if cc in (*compare.CLOUD_CTX_CHOICES, compare.VOLL) else None)
                elif p == "/api/ollama_tuning":
                    return self._json({"ok": True, "message": app.enable_ollama_tuning()})
                elif p == "/api/compare/crosscheck":
                    app.compare_crosscheck(str(b.get("model", "")), str(b.get("of", "")))
                elif p == "/api/eichung/suchen":
                    app.eichung.suchen()
                elif p == "/api/eichung/stop":
                    app.eichung.stopp = True
                elif p == "/api/eichung/aufgabe":
                    app.eichung.aendern(str(b.get("nr", "")), b["auftrag"] if isinstance(b.get("auftrag"), str) else None,
                                        b["bestaetigt"] if isinstance(b.get("bestaetigt"), bool) else None)
                elif p == "/api/eichung/loeschen":
                    app.eichung.loeschen()
                elif p == "/api/eichung/uebernehmen":
                    return self._json({"ok": True, "profil": app.eichung.uebernehmen()})
                elif p == "/api/eichung/anwenden":
                    app.eichung.anwenden()
                elif p == "/api/eichung/still":
                    app.eichung.still()
                elif p == "/api/compare/stop":
                    app.compare_stop = True
                elif p == "/api/new_chat":
                    app.new_chat_mit_kurzfassung() if b.get("kurzfassung") else app.new_chat()
                elif p == "/api/session/open":
                    app.open_session(str(b.get("id", "")))
                elif p == "/api/nachrichten/verwerfen":
                    app.post_verwerfen(str(b.get("id", "")))
                elif p == "/api/session/rename":
                    app.rename_session(str(b.get("id", "")), str(b.get("title", "")))
                elif p == "/api/session/delete":
                    app.delete_session(str(b.get("id", "")))
                elif p == "/api/pull/cancel":
                    app.pull_cancel = True
                elif p == "/api/models/delete":
                    app.delete_model(str(b.get("model", "")))
                elif p == "/api/models/unload":
                    app.unload_model(str(b.get("model", "")))
                else:
                    return self._send(404, b"not found", "text/plain")
                return self._json({"ok": True})
            except ConfirmNeeded as e:          # Rückfrage (z. B. Zugangsdaten gefunden): kein Fehler, sondern Frage
                return self._json({"ok": False, "error": str(e), "need": e.need, "findings": e.findings,
                                   "info": e.info})
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)

    def safe(method):
        # R2: Unerwartete Fehler nicht still verschlucken – ins Fehlerprotokoll, Oberfläche bekommt eine Nummer
        def run(self):
            try:
                return method(self)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True
                return None                    # Fenster geschlossen, während die Antwort unterwegs war
            except Exception as e:  # noqa: BLE001
                from . import protokoll
                ref = protokoll.error(f"Fehler bei {self.command} {urlparse(self.path).path}", e)
                try:
                    return self._json({"ok": False, "error": sprache.t("Interner Fehler ({0}). Nr. {1} – Details stehen im Fehlerprotokoll (Messwerte & Vergleich "
                                                               "→ Fehlerbericht).", type(e).__name__, ref), "ref": ref}, 500)
                except Exception:  # noqa: BLE001 – Verbindung schon weg
                    return None
        return run
    Handler.do_GET = safe(Handler.do_GET)
    Handler.do_POST = safe(Handler.do_POST)
    return Handler


class _Server(ThreadingHTTPServer):
    """Unter Windows darf kein anderes Programm denselben Port öffnen (`SO_REUSEADDR` erlaubte das dort)."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(app: App, port: int = 0) -> ThreadingHTTPServer:
    for attempt in range(20):
        try:
            httpd = _Server(("127.0.0.1", port), make_handler(app))
            break
        except OSError:
            # fester Port noch belegt (z. B. kurz nach einem Neustart durch ein Update): kurz warten
            if not port or attempt == 19:
                raise
            time.sleep(0.5)
    from . import webansicht
    webansicht.OWN_SERVERS.add(httpd)       # view_page darf die App selbst nicht öffnen
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
