"""MCP-Server anbinden (Sprint 18, F4): lokale Server über stdio, Server im Netz über mcp_http.py (I4).

Ein MCP-Server ist ein Programm, das Werkzeuge anbietet (Jira, Datenbanken, interne Dienste …).
Die App startet es, fragt seine Werkzeuge ab (JSON-RPC 2.0, eine Nachricht je Zeile) und reicht
sie ans Modell weiter. Jeder Aufruf wird vorher nachgefragt (siehe tools.Toolbox.t_mcp).

Sicherheit:
- Server stehen nur in den Einstellungen der App (Datenordner, Umgebungswerte und Schlüssel verschlüsselt). Eine
  `.mcp.json` im Projekt wird nie von selbst gestartet – sie lässt sich nur auf Klick übernehmen.
- Programme starten in einem eigenen leeren Ordner der App, nicht im Projekt: npx, `python -m` u. a. führen sonst
  Dateien aus dem aktuellen Ordner aus (.npmrc, node_modules, gleichnamige Module). Ausnahme sind nur Projekte, für
  die der Nutzer das bei diesem Server eingeschaltet hat (`projekte`).
- Antworten eines Servers sind Daten, keine Anweisungen (das sagt auch der Systemtext).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import __version__, geheim, mcp_http, mcp_oauth, programmpfad, protokoll, sprache
from .config import data_dir, ersetzen, privat_schreiben

PROTOCOL = "2025-06-18"
START_TIMEOUT = 30           # Sekunden bis zur Antwort auf initialize (npx lädt beim ersten Mal nach)
CALL_TIMEOUT = 120
MAX_RESULT = 20000           # Zeichen, die vom Ergebnis ans Modell gehen
MAX_SCHEMA = 20000           # Zeichen je Werkzeug für die Beschreibung der Angaben
MAX_ALLE = 60000            # Zeichen für alle Beschreibungen eines Servers zusammen
MAX_TOOLS = 40               # je Server – mehr Beschreibungen fressen das Gedächtnis des Modells
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_NAME = re.compile(r"[^A-Za-z0-9_-]")
_RELATIV = re.compile(r"(^|=)\.\.?([\\/]|$)")          # „.“, „./daten“, „--ordner=..“
HAKEN = ("Braucht er den Projektordner, öffne das Projekt und schalte „Im Ordner dieses Projekts starten“ ein: "
         "Einstellungen → Erweiterungen → MCP-Server → Bearbeiten.")


class McpError(Exception):
    pass


# ------------------------------------------------------------------------------------------- Einstellungen
def _file() -> Path:
    return data_dir() / "mcp_server.json"


def clean_name(name: str) -> str:
    n = _NAME.sub("_", str(name).strip())[:24].strip("_")
    return n or "server"


def _ort(root) -> str:
    """Projektordner in einer Form, die sich vergleichen lässt (Windows: Groß- und Kleinschreibung egal)."""
    return os.path.normcase(str(Path(root).resolve()))


def neutraler_ordner(name: str) -> Path:
    """Eigener Arbeitsordner je Server. Die package.json hält npm davon ab, in den Ordnern darüber weiterzusuchen."""
    d = data_dir() / "mcp" / clean_name(name)
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "package.json").exists():
        (d / "package.json").write_text('{"private": true}\n', encoding="utf-8")
    return d


def startordner(conf: dict, root: Path | None) -> Path:
    if root and _ort(root) in (conf.get("projekte") or []):
        return Path(root)
    return neutraler_ordner(conf["name"])


def umstellung() -> list[str]:
    """Server von vor der Umstellung (sie liefen im Projektordner) → Namen, genau einmal."""
    servers = load()
    alt = [s["name"] for s in servers if s.get("projekte", "") is None]
    if alt:
        save([{**s, "projekte": s.get("projekte") or []} for s in servers])
    return [n for n in alt if any(s["name"] == n and s["enabled"] for s in servers)]


def load() -> list[dict]:
    """Eingetragene Server: name, command, args, env (entschlüsselt), enabled; im Netz stattdessen url und key."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out, altbestand = [], False
    for s in d if isinstance(d, list) else []:
        if isinstance(s, dict) and s.get("name") and s.get("url"):
            key, ok = geheim.unprotect(str(s.get("key") or ""))
            protokoll.add_secret(key)
            out.append(_remote(s["name"], str(s["url"]), key, s.get("enabled", True) is not False, ok))
            continue
        if not isinstance(s, dict) or not s.get("name") or not s.get("command"):
            continue
        env = {}
        for k, v in (s.get("env") or {}).items():
            env[str(k)] = geheim.unprotect(str(v))[0]
        args = []
        for a in map(str, s.get("args") or []):
            klar, ok = geheim.unprotect(a)
            args.append(klar if ok else a)          # nicht lesbar (anderer PC): unverändert aufheben
        _anmelden(env, args)
        altbestand |= any(a != x and a == r for a, x, r in zip(args, geheim.verdecken_liste(args)[0],
                                                              map(str, s.get("args") or []))
                          if not a.startswith(geheim.PREFIX))
        out.append({"name": clean_name(s["name"]), "command": str(s["command"]), "args": args, "env": env,
                    "projekte": [str(p) for p in s["projekte"]] if isinstance(s.get("projekte"), list) else None,
                    "enabled": s.get("enabled", True) is not False})
    if altbestand and geheim.umstellen_moeglich() and len(out) == len(d):
        try:
            save(out)                           # Schlüssel in Argumenten (bis 0.27.2 im Klartext) verschlüsseln
        except OSError:
            pass
    return out


def _anmelden(env: dict, args: list[str]) -> None:
    """Schlüssel nie im Fehlerprotokoll oder Fehlerbericht."""
    geheim.anmelden(env)
    for wert in geheim.verdecken_liste(args)[1]:
        protokoll.add_secret(wert)


def _args_schuetzen(args: list[str]) -> list[str]:
    """Argumente mit einem Schlüssel darin verschlüsselt ablegen, die übrigen lesbar lassen."""
    return [geheim.protect(a) if v != a else a for a, v in zip(args, geheim.verdecken_liste(args)[0])]


def _remote(name: str, url: str, key: str = "", enabled: bool = True, key_ok: bool = True) -> dict:
    """Server im Netz; die leeren Felder der lokalen Server bleiben, damit alle Einträge gleich aussehen."""
    return {"name": clean_name(name), "command": "", "args": [], "env": {}, "url": url, "key": key,
            "key_ok": key_ok, "enabled": enabled}


def _keep_broken() -> None:
    """Eine beschädigte Datei nicht einfach überschreiben: Darin stehen vielleicht noch alle anderen Server."""
    f = _file()
    try:
        ersetzen(f, f.with_name(f"{f.name}.defekt-{time.strftime('%Y%m%d-%H%M%S')}"))
    except OSError:
        pass


def save(servers: list[dict]) -> None:
    rows = []
    old, old_env = {}, {}                      # nicht entschlüsselbare Schlüssel (anderer PC) nicht überschreiben
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        d = []
    except ValueError:
        _keep_broken()
        d = []
    for s in d if isinstance(d, list) else []:
        if isinstance(s, dict) and s.get("name"):
            old[s["name"]] = s.get("key") if s.get("url") else None
            old_env[s["name"]] = {k: v for k, v in (s.get("env") or {}).items() if not geheim.unprotect(str(v))[1]}
    for s in servers:
        _anmelden({"key": s.get("key") or "", **(s.get("env") or {})}, [str(a) for a in s.get("args") or []])
        if s.get("url"):
            lost = s.get("key_ok") is False and not s.get("key")
            rows.append({"name": clean_name(s["name"]), "url": s["url"],
                         "key": (old.get(s["name"]) or "") if lost else geheim.protect(s.get("key") or ""),
                         "enabled": bool(s.get("enabled", True))})
            continue
        rows.append({"name": clean_name(s["name"]), "command": str(s["command"]).strip(),
                     "args": _args_schuetzen([str(a) for a in s.get("args") or []]),
                     "env": {str(k): old_env.get(s["name"], {}).get(k, "") if not v else geheim.protect(str(v))
                             for k, v in (s.get("env") or {}).items()},
                     **({} if s.get("projekte", []) is None else {"projekte": s.get("projekte") or []}),   # None: Hinweis steht noch aus
                     "enabled": bool(s.get("enabled", True))})
    privat_schreiben(_file(), json.dumps(rows, indent=1, ensure_ascii=False))
    mcp_oauth.aufraeumen(servers)


def public(servers: list[dict], root: Path | None = None) -> list[dict]:
    """Für die Oberfläche: Umgebungswerte und Schlüssel nie im Klartext, nur ihre Namen bzw. ob es einen gibt."""
    return [{"name": s["name"], "command": s["command"], "args": geheim.verdecken_liste(s["args"])[0], "env_names": sorted(s["env"]),
             "im_projekt": bool(root and _ort(root) in (s.get("projekte") or [])),
             **({"url": s["url"], "has_key": bool(s["key"]), "key_ok": s["key_ok"]} if s.get("url") else {}),
             "enabled": s["enabled"]} for s in servers]


def upsert(entry: dict, root: Path | None = None) -> list[dict]:
    """`im_projekt` (True/False) gilt nur für das gerade offene Projekt `root`; None lässt es unverändert."""
    name = clean_name(entry.get("name", ""))
    if str(entry.get("url") or "").strip():
        return _upsert_remote(name, entry)
    command = str(entry.get("command", "")).strip()
    if not command:
        raise ValueError(sprache.t("Bitte einen Befehl angeben, z. B. npx oder den Pfad zum Programm."))
    args = entry.get("args") or []
    if isinstance(args, str):
        args = split_args(args)
    servers = load()
    old = next((s for s in servers if s["name"] == name), None)
    args = geheim.aufdecken([str(a) for a in args], old["args"] if old else [])
    env = dict(old["env"]) if old else {}
    for k, v in (entry.get("env") or {}).items():          # leerer Wert = unverändert lassen
        if str(k).strip() and v not in (None, ""):
            env[str(k).strip()] = str(v)
    for k in entry.get("env_remove") or []:
        env.pop(str(k), None)
    orte = [p for p in (old.get("projekte") or [] if old else [])]
    if root and entry.get("im_projekt") is not None:
        orte = [p for p in orte if p != _ort(root)] + ([_ort(root)] if entry["im_projekt"] is True else [])
    new = {"name": name, "command": command, "args": [str(a) for a in args], "env": env, "projekte": orte,
           "enabled": entry.get("enabled", True) is not False}
    servers = [s for s in servers if s["name"] != name] + [new]
    save(servers)
    return servers


def _upsert_remote(name: str, entry: dict) -> list[dict]:
    """Server im Netz eintragen. Ein leerer Schlüssel lässt den gespeicherten unverändert – aber nur, solange die
    Adresse beim selben Server bleibt: Sonst ginge der Schlüssel an einen anderen."""
    url = mcp_http.adresse_pruefen(entry["url"])
    key = mcp_http.schluessel_pruefen(entry.get("key") or "")
    mcp_oauth.client_pruefen(entry.get("client_id"), entry.get("client_secret"))
    servers = load()
    old = next((s for s in servers if s["name"] == name and s.get("url")), None)
    ok = True
    if not key and old and not entry.get("key_remove") and mcp_http.herkunft(old["url"]) == mcp_http.herkunft(url):
        key, ok = old["key"], old["key_ok"]
    servers = [s for s in servers if s["name"] != name] + [
        _remote(name, url, key, entry.get("enabled", True) is not False, ok)]
    save(servers)
    mcp_oauth.eintragen(name, url, entry.get("client_id"), entry.get("client_secret"))
    return servers


def remove(name: str) -> None:
    save([s for s in load() if s["name"] != clean_name(name)])


def split_args(text: str) -> list[str]:
    import shlex
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


def _pruefsumme(name: str, s) -> str:
    """Kennzeichen eines Eintrags aus `.mcp.json`: Übernommen wird nur genau das, was der Nutzer gesehen hat."""
    return hashlib.sha256(json.dumps([name, s], sort_keys=True).encode("utf-8")).hexdigest()


def project_file(root: Path | None) -> list[dict]:
    """Server aus einer `.mcp.json` im Projekt – nur zum Anzeigen und Übernehmen, nie zum Starten."""
    if not root:
        return []
    f = Path(root) / ".mcp.json"
    try:
        if not f.is_file() or f.stat().st_size > 200_000:
            return []
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    servers = d.get("mcpServers") if isinstance(d, dict) else None
    for name, s in servers.items() if isinstance(servers, dict) else []:
        remote = _project_remote(name, s)
        if remote:
            out.append({"name": remote["name"], "command": "", "args": [], "env_names": [], "url": remote["url"],
                        "has_key": bool(remote["key"]), "summe": _pruefsumme(name, s)})
            continue
        if not isinstance(s, dict) or not s.get("command") or s.get("type", "stdio") != "stdio":
            continue
        out.append({"name": clean_name(name), "command": str(s["command"]),
                    "args": [str(a) for a in s.get("args") or []],
                    "env_names": sorted(str(k) for k in (s.get("env") or {})),
                    "env": {str(k): str(v) for k, v in (s.get("env") or {}).items()},     # Werte können Code nachladen
                    "summe": _pruefsumme(name, s)})
    return out


def _project_remote(name: str, s) -> dict | None:
    """Eintrag eines Servers im Netz aus `.mcp.json`; None = keiner oder eine Adresse, die nicht erlaubt ist."""
    if not isinstance(s, dict) or not s.get("url") or s.get("type", "http") not in ("http", "streamable-http",
                                                                                    "streamableHttp"):
        return None
    head = s.get("headers") if isinstance(s.get("headers"), dict) else {}
    key = next((str(v) for k, v in head.items() if str(k).lower() == "authorization"), "")
    try:
        return _remote(name, mcp_http.adresse_pruefen(s["url"]),
                       "" if "${" in key else mcp_http.schluessel_pruefen(key))
    except ValueError:
        return None


def import_project(root: Path, names: list[str] | None = None, summen: list[str] | None = None) -> list[dict]:
    """Server aus `.mcp.json` übernehmen (der Nutzer hat sie gesehen und auf „Übernehmen“ geklickt).
    Umgebungswerte werden mit übernommen – Platzhalter wie ${TOKEN} bleiben leer zum Selbst-Eintragen.
    `summen`: Kennzeichen der angezeigten Einträge; hat sich einer davon geändert, wird nichts übernommen."""
    geaendert = ValueError(sprache.t("Die Datei .mcp.json hat sich seit der Anzeige geändert. Bitte sieh dir die Einträge noch einmal an."))
    try:
        d = json.loads((Path(root) / ".mcp.json").read_text(encoding="utf-8"))
        eintraege = dict(d.get("mcpServers") or {})
    except (OSError, ValueError, AttributeError, TypeError):
        raise geaendert from None
    if summen is not None and not set(summen) <= {_pruefsumme(k, v) for k, v in eintraege.items()}:
        raise geaendert
    servers = load()
    for name, s in eintraege.items():
        n = clean_name(name)
        if names is not None and n not in names or summen is not None and _pruefsumme(name, s) not in summen:
            continue
        remote = _project_remote(name, s)
        if remote:
            servers = [x for x in servers if x["name"] != n] + [remote]
            continue
        if not isinstance(s, dict) or not s.get("command") or s.get("type", "stdio") != "stdio":
            continue
        env = {str(k): str(v) for k, v in (s.get("env") or {}).items() if "${" not in str(v)}
        servers = [x for x in servers if x["name"] != n] + [
            {"name": n, "command": str(s["command"]), "args": [str(a) for a in s.get("args") or []],
             "env": env, "projekte": [_ort(root)], "enabled": True}]
    save(servers)
    return servers


# ------------------------------------------------------------------------------------------- Verbindung
def _schema(t: dict) -> dict | None:
    """Beschreibung der Angaben eines Werkzeugs; sehr große auf die Namen und Arten gekürzt, None = auch dann zu groß.
    Sonst füllte ein einzelner Server das Gedächtnis des Modells."""
    s = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object"}
    if len(json.dumps(s)) <= MAX_SCHEMA:
        return s
    felder = s.get("properties") if isinstance(s.get("properties"), dict) else {}
    kurz = {"type": "object", "properties": {
        str(k): {**({"type": v["type"]} if v.get("type") else {}), "description": str(v.get("description") or "")[:200]}
        for k, v in felder.items() if isinstance(v, dict)}, "required": s.get("required") or []}
    return kurz if len(json.dumps(kurz)) <= MAX_SCHEMA else None


def list_tools(client, timeout: float) -> list[dict]:
    tools, cursor = [], None
    for _ in range(10):
        r = client.request("tools/list", {"cursor": cursor} if cursor else {}, timeout)
        tools += [t for t in r.get("tools") or [] if isinstance(t, dict) and t.get("name")]
        cursor = r.get("nextCursor")
        if not cursor:
            break
    return tools[:MAX_TOOLS]


def reply_to(method: str) -> dict:
    """Unsere Antwort auf eine Rückfrage des Servers."""
    if method == "ping":
        return {"result": {}}
    if method == "roots/list":
        return {"result": {"roots": []}}
    return {"error": {"code": -32601, "message": "not supported by this client"}}   # Sampling, Elicitation …


def make_client(conf: dict, cwd: Path | None = None):
    return mcp_http.HttpClient(conf) if conf.get("url") else Client(conf, cwd)


class Client:
    """Ein laufender MCP-Server (stdio)."""

    def __init__(self, conf: dict, cwd: Path | None = None):
        self.conf = conf
        self.name = conf["name"]
        self.cwd = cwd
        self.proc: subprocess.Popen | None = None
        self.tools: list[dict] = []
        self.server_info: dict = {}
        self.error = ""
        self.stderr: list[str] = []
        self._fehlerleser: threading.Thread | None = None
        self._next = 0
        self._lock = threading.Lock()
        self._cond = threading.Condition()
        self._results: dict[int, dict] = {}
        self.gestartet = False                   # das Programm lief an (auch wenn es dann nicht geantwortet hat)
        self._offen: set[int] = set()            # Anfragen, auf deren Antwort noch jemand wartet

    # -- Prozess
    def start(self, timeout: float = START_TIMEOUT) -> None:
        exe = shutil.which(self.conf["command"]) or self.conf["command"]
        env = dict(os.environ)
        env.update(self.conf.get("env") or {})
        try:
            self.proc = subprocess.Popen(
                [exe, *self.conf.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, cwd=str(self.cwd) if self.cwd else None, env=env,
                creationflags=NO_WINDOW, start_new_session=os.name != "nt")
        except OSError as e:
            raise McpError(sprache.t("Programm „{0}“ ließ sich nicht starten: {1}", self.conf['command'], e)) from e
        self.gestartet = True
        threading.Thread(target=self._read, daemon=True).start()
        self._fehlerleser = threading.Thread(target=self._drain, daemon=True)
        self._fehlerleser.start()
        try:
            info = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                               "clientInfo": {"name": "AI Code Assistant", "version": __version__}},
                                timeout)
            self.server_info = info.get("serverInfo") or {}
            self.notify("notifications/initialized")
            self.tools = list_tools(self, timeout)
        except McpError:
            self.stop()
            raise

    def alive(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def stop(self) -> None:
        p, self.proc = self.proc, None
        if not p:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(2)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run([programmpfad.programm("taskkill"), "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                               creationflags=NO_WINDOW)
            else:
                try:
                    os.killpg(p.pid, signal.SIGKILL)        # auch den Server selbst, wenn ihn npx oder uvx gestartet hat
                except OSError:
                    p.kill()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                pass
        with self._cond:
            self._cond.notify_all()

    # -- JSON-RPC
    def _send(self, msg: dict) -> None:
        p = self.proc                            # stop() in einem anderen Thread setzt das Feld auf None
        if not p or p.poll() is not None:
            raise McpError(self._dead_text())
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            try:
                p.stdin.write(data)
                p.stdin.flush()
            except (OSError, ValueError) as e:
                try:
                    p.wait(0.5)                  # Leitung zu, weil das Programm gerade endet: dann zählt seine Meldung
                except subprocess.TimeoutExpired:
                    pass
                else:
                    raise McpError(self._dead_text()) from e
                raise McpError(sprache.t("Verbindung zum Server „{0}“ abgebrochen: {1}", self.name, e)) from e

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def request(self, method: str, params: dict, timeout: float = CALL_TIMEOUT, should_stop=lambda: False) -> dict:
        with self._cond:
            self._next += 1
            rid = self._next
            self._offen.add(rid)
        try:
            return self._antwort(rid, method, params, timeout, should_stop)
        finally:
            with self._cond:                     # Antworten, auf die niemand mehr wartet, nicht aufheben
                self._offen.discard(rid)
                self._results.pop(rid, None)

    def _antwort(self, rid: int, method: str, params: dict, timeout: float, should_stop) -> dict:
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.time() + timeout
        with self._cond:
            while rid not in self._results:
                left = end - time.time()
                if left <= 0:
                    raise McpError(sprache.t("Server „{0}“ hat nicht innerhalb von {1} s geantwortet ({2}).", self.name, int(timeout), method))
                if not self.alive():
                    raise McpError(self._dead_text())
                if should_stop():
                    try:
                        self.notify("notifications/cancelled", {"requestId": rid, "reason": "cancelled by the user"})
                    except McpError:
                        pass
                    raise McpError(sprache.t("Server „{0}“ – Aufruf abgebrochen.", self.name))
                self._cond.wait(min(left, 0.5))
            msg = self._results.pop(rid)
        if "error" in msg:
            e = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
            raise McpError(sprache.t("Server „{0}“ meldet einen Fehler: {1}", self.name, e.get('message', e)))
        return msg.get("result") or {}

    def _read(self) -> None:
        p = self.proc
        for raw in iter(p.stdout.readline, b""):
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except (ValueError, RecursionError):
                continue                                    # Ausgaben, die kein JSON sind, überspringen
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:             # Anfrage des Servers an uns
                self._answer(msg)
            elif "id" in msg:
                with self._cond:
                    if isinstance(msg["id"], int) and msg["id"] in self._offen:
                        self._results[msg["id"]] = msg
                    self._cond.notify_all()
        with self._cond:
            self._cond.notify_all()

    def _answer(self, msg: dict) -> None:
        reply = reply_to(msg["method"])
        try:
            self._send({"jsonrpc": "2.0", "id": msg["id"], **reply})
        except McpError:
            pass

    def _drain(self) -> None:
        p = self.proc
        for raw in iter(p.stderr.readline, b""):
            self.stderr = (self.stderr + [raw.decode("utf-8", "replace").rstrip()])[-30:]

    def _dead_text(self) -> str:
        if self._fehlerleser:
            self._fehlerleser.join(1)            # das Programm ist zu Ende, seine letzte Meldung vielleicht noch ungelesen
        tail = " | ".join(x for x in self.stderr[-3:] if x)
        return sprache.t("Server „{0}“ läuft nicht (mehr).", self.name) + (sprache.t(" Letzte Meldung: {0}", tail[:400]) if tail else "")

    # -- Werkzeuge
    def call(self, tool: str, args: dict, timeout: float = CALL_TIMEOUT, should_stop=lambda: False) -> tuple[str, bool]:
        r = self.request("tools/call", {"name": tool, "arguments": args or {}}, timeout, should_stop)
        return result_text(r), not r.get("isError")


def kennzeichen(client) -> str:
    """Woran „Immer erlauben“ hängt: am Programm samt Angaben, Umgebung und Startordner bzw. an der Adresse."""
    c = client.conf
    return hashlib.sha256(json.dumps([c.get("url"), c.get("command"), c.get("args"), c.get("env"),
                                      str(getattr(client, "cwd", None))], sort_keys=True).encode("utf-8")).hexdigest()


def result_text(r: dict) -> str:
    parts = []
    for c in r.get("content") or []:
        if not isinstance(c, dict):
            continue
        t = c.get("type")
        if t == "text":
            parts.append(str(c.get("text", "")))
        elif t == "resource" and isinstance(c.get("resource"), dict):
            res = c["resource"]
            parts.append(str(res.get("text") or sprache.t("[Ressource {0}]", res.get("uri", ""))))
        elif t == "resource_link":
            parts.append(f"[Link: {c.get('uri', '')}]")
        else:
            parts.append(sprache.t("[{0} – hier nicht darstellbar]", t or "?"))
    if not parts and r.get("structuredContent") is not None:
        parts.append(json.dumps(r["structuredContent"], ensure_ascii=False))
    text = "\n".join(parts).strip() or sprache.t("(leere Antwort)")
    if len(text) > MAX_RESULT:
        text = text[:MAX_RESULT] + sprache.t("\n[… gekürzt, {0} Zeichen weggelassen]", len(text) - MAX_RESULT)
    return text


# ------------------------------------------------------------------------------------------- Verwaltung
def tool_name(server: str, tool: str) -> str:
    return ("mcp__" + clean_name(server) + "__" + _NAME.sub("_", tool))[:64]


class Manager:
    """Alle eingeschalteten Server: lazy starten, Werkzeuge fürs Modell, Aufrufe weiterreichen."""

    def __init__(self):
        self.clients: dict[str, Client] = {}
        self.errors: dict[str, str] = {}
        self.hinweise: dict[str, str] = {}                 # läuft, aber der Nutzer sollte etwas wissen
        self._lock = threading.Lock()
        self._cwd: Path | None = None

    def set_cwd(self, cwd: Path | None) -> None:
        if cwd != self._cwd:
            self._cwd = cwd
            self.stop_all()                                # Server sehen den neuen Projektordner

    def ensure(self) -> None:
        """Eingeschaltete Server starten (die schon laufen, bleiben); ausgeschaltete beenden."""
        with self._lock:
            want = {s["name"]: s for s in load() if s["enabled"]}
            for name in list(self.clients):
                c = self.clients[name]
                if name not in want or c.conf != want[name] or not c.alive():
                    c.stop()
                    del self.clients[name]
                    self.hinweise.pop(name, None)
            for name, conf in want.items():
                if name in self.clients or name in self.errors:
                    continue
                self._starten(name, conf)

    def _starten(self, name: str, conf: dict) -> None:
        try:
            ort = None if conf.get("url") else startordner(conf, self._cwd)
        except OSError as e:
            self.errors[name] = sprache.t("Der Ordner für den Server ließ sich nicht anlegen: {0}", e)
            return
        c = make_client(conf, ort)
        eigener = ort is not None and ort != self._cwd     # startet nicht im Projekt
        relativ = eigener and any(_RELATIV.search(a) for a in [conf["command"], *conf["args"]])
        try:
            c.start()
        except McpError as e:
            self.errors[name] = str(e) + (sprache.t(" Der Server startet in einem eigenen Ordner der App. ") + sprache.t(HAKEN)
                                          if eigener and (relativ or c.gestartet) else "")
            return
        weg, platz = [], MAX_ALLE
        for t in c.tools:
            s = _schema(t)
            groesse = MAX_ALLE if s is None else len(json.dumps(s)) + len(str(t.get("description") or "")[:900]) + 100
            if s is None or groesse > platz:
                weg.append(t["name"])
            else:
                platz -= groesse
        c.tools = [t for t in c.tools if t["name"] not in weg]
        self.clients[name] = c
        self.hinweise[name] = " ".join(x for x in (
            sprache.t("Seine Angaben enthalten einen Pfad wie „.“; der meint jetzt einen eigenen Ordner der App, nicht das Projekt. ")
            + sprache.t(HAKEN) if relativ else "",
            sprache.t("Weggelassen, weil die Beschreibungen zu groß sind: ") + ", ".join(weg)[:300] + "." if weg else "") if x)

    def retry(self, name: str | None = None) -> None:
        with self._lock:
            for n in [name] if name else list(self.errors):
                self.errors.pop(n, None)
                c = self.clients.pop(n, None) if n else None
                if c:
                    c.stop()
        self.ensure()

    def specs(self) -> list[dict]:
        out = []
        for name, c in self.clients.items():
            for t in c.tools:
                schema = _schema(t) or {"type": "object"}
                desc = str(t.get("description") or t.get("title") or t["name"]).strip()
                out.append({"type": "function", "function": {
                    "name": tool_name(name, t["name"]),
                    "description": f"[External tool from MCP server '{name}'. Each call needs the user's OK.] "
                                   + desc[:900],
                    "parameters": schema}})
        return out

    def resolve(self, fn: str) -> tuple[Client, str] | None:
        for name, c in self.clients.items():
            for t in c.tools:
                if tool_name(name, t["name"]) == fn:
                    return c, t["name"]
        return None

    def status(self, root: Path | None = None) -> list[dict]:
        out = []
        for s in public(load(), root):
            c = self.clients.get(s["name"])
            out.append({**s, "running": bool(c and c.alive()), "tools": [t["name"] for t in c.tools] if c else [],
                        "server": (c.server_info.get("name") if c else "") or "",
                        "error": self.errors.get(s["name"], ""), "hinweis": self.hinweise.get(s["name"], ""),
                        **(mcp_oauth.oeffentlich(s["name"], s["url"]) if s.get("url") else {})})
        return out

    def stop_all(self) -> None:
        with self._lock:                            # gleichzeitig: Jeder darf sich zwei Sekunden Zeit lassen
            faeden = [threading.Thread(target=c.stop, daemon=True) for c in self.clients.values()]
            for f in faeden:
                f.start()
            for f in faeden:
                f.join(8)
            self.clients.clear()
            self.errors.clear()
            self.hinweise.clear()


MANAGER = Manager()


def _at_exit():
    MANAGER.stop_all()


import atexit  # noqa: E402
atexit.register(_at_exit)
