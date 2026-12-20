"""MCP-Server anbinden (Sprint 18, F4) – erste Stufe: lokale Server über stdio.

Ein MCP-Server ist ein Programm, das Werkzeuge anbietet (Jira, Datenbanken, interne Dienste …).
Die App startet es, fragt seine Werkzeuge ab (JSON-RPC 2.0, eine Nachricht je Zeile) und reicht
sie ans Modell weiter. Jeder Aufruf wird vorher nachgefragt (siehe tools.Toolbox.t_mcp).

Sicherheit:
- Server stehen nur in den Einstellungen der App (Datenordner, Umgebungswerte verschlüsselt). Eine
  `.mcp.json` im Projekt wird nie von selbst gestartet – sie lässt sich nur auf Klick übernehmen.
- Antworten eines Servers sind Daten, keine Anweisungen (das sagt auch der Systemtext).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import __version__, geheim
from .config import data_dir

PROTOCOL = "2025-06-18"
START_TIMEOUT = 30           # Sekunden bis zur Antwort auf initialize (npx lädt beim ersten Mal nach)
CALL_TIMEOUT = 120
MAX_RESULT = 20000           # Zeichen, die vom Ergebnis ans Modell gehen
MAX_TOOLS = 40               # je Server – mehr Beschreibungen fressen das Gedächtnis des Modells
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_NAME = re.compile(r"[^A-Za-z0-9_-]")


class McpError(Exception):
    pass


# ------------------------------------------------------------------------------------------- Einstellungen
def _file() -> Path:
    return data_dir() / "mcp_server.json"


def clean_name(name: str) -> str:
    n = _NAME.sub("_", str(name).strip())[:24].strip("_")
    return n or "server"


def load() -> list[dict]:
    """Eingetragene Server: name, command, args, env (entschlüsselt), enabled."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for s in d if isinstance(d, list) else []:
        if not isinstance(s, dict) or not s.get("name") or not s.get("command"):
            continue
        env = {}
        for k, v in (s.get("env") or {}).items():
            env[str(k)] = geheim.unprotect(str(v))[0]
        out.append({"name": clean_name(s["name"]), "command": str(s["command"]),
                    "args": [str(a) for a in s.get("args") or []], "env": env,
                    "enabled": s.get("enabled", True) is not False})
    return out


def save(servers: list[dict]) -> None:
    rows = []
    for s in servers:
        rows.append({"name": clean_name(s["name"]), "command": str(s["command"]).strip(),
                     "args": [str(a) for a in s.get("args") or []],
                     "env": {str(k): geheim.protect(str(v)) for k, v in (s.get("env") or {}).items()},
                     "enabled": bool(s.get("enabled", True))})
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".neu")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, f)


def public(servers: list[dict]) -> list[dict]:
    """Für die Oberfläche: Umgebungswerte nie im Klartext, nur ihre Namen."""
    return [{"name": s["name"], "command": s["command"], "args": s["args"], "env_names": sorted(s["env"]),
             "enabled": s["enabled"]} for s in servers]


def upsert(entry: dict) -> list[dict]:
    name = clean_name(entry.get("name", ""))
    command = str(entry.get("command", "")).strip()
    if not command:
        raise ValueError("Bitte einen Befehl angeben, z. B. npx oder den Pfad zum Programm.")
    args = entry.get("args") or []
    if isinstance(args, str):
        args = split_args(args)
    servers = load()
    old = next((s for s in servers if s["name"] == name), None)
    env = dict(old["env"]) if old else {}
    for k, v in (entry.get("env") or {}).items():          # leerer Wert = unverändert lassen
        if str(k).strip() and v not in (None, ""):
            env[str(k).strip()] = str(v)
    for k in entry.get("env_remove") or []:
        env.pop(str(k), None)
    new = {"name": name, "command": command, "args": [str(a) for a in args], "env": env,
           "enabled": entry.get("enabled", True) is not False}
    servers = [s for s in servers if s["name"] != name] + [new]
    save(servers)
    return servers


def remove(name: str) -> None:
    save([s for s in load() if s["name"] != clean_name(name)])


def split_args(text: str) -> list[str]:
    import shlex
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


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
    for name, s in ((d or {}).get("mcpServers") or {}).items() if isinstance(d, dict) else []:
        if not isinstance(s, dict) or not s.get("command") or s.get("type", "stdio") != "stdio":
            continue                                  # erste Stufe: nur lokale Server
        out.append({"name": clean_name(name), "command": str(s["command"]),
                    "args": [str(a) for a in s.get("args") or []],
                    "env_names": sorted(str(k) for k in (s.get("env") or {}))})
    return out


def import_project(root: Path, names: list[str] | None = None) -> list[dict]:
    """Server aus `.mcp.json` übernehmen (der Nutzer hat sie gesehen und auf „Übernehmen“ geklickt).
    Umgebungswerte werden mit übernommen – Platzhalter wie ${TOKEN} bleiben leer zum Selbst-Eintragen."""
    d = json.loads((Path(root) / ".mcp.json").read_text(encoding="utf-8"))
    servers = load()
    for name, s in (d.get("mcpServers") or {}).items():
        n = clean_name(name)
        if names is not None and n not in names:
            continue
        if not isinstance(s, dict) or not s.get("command") or s.get("type", "stdio") != "stdio":
            continue
        env = {str(k): str(v) for k, v in (s.get("env") or {}).items() if "${" not in str(v)}
        servers = [x for x in servers if x["name"] != n] + [
            {"name": n, "command": str(s["command"]), "args": [str(a) for a in s.get("args") or []],
             "env": env, "enabled": True}]
    save(servers)
    return servers


# ------------------------------------------------------------------------------------------- Verbindung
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
        self._next = 0
        self._lock = threading.Lock()
        self._cond = threading.Condition()
        self._results: dict[int, dict] = {}

    # -- Prozess
    def start(self, timeout: float = START_TIMEOUT) -> None:
        exe = shutil.which(self.conf["command"]) or self.conf["command"]
        env = dict(os.environ)
        env.update(self.conf.get("env") or {})
        try:
            self.proc = subprocess.Popen(
                [exe, *self.conf.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, cwd=str(self.cwd) if self.cwd else None, env=env,
                creationflags=NO_WINDOW)
        except OSError as e:
            raise McpError(f"Programm „{self.conf['command']}“ ließ sich nicht starten: {e}") from e
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()
        try:
            info = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                               "clientInfo": {"name": "AI Code Assistant", "version": __version__}},
                                timeout)
            self.server_info = info.get("serverInfo") or {}
            self.notify("notifications/initialized")
            self.tools = self._list_tools(timeout)
        except McpError:
            self.stop()
            raise

    def _list_tools(self, timeout: float) -> list[dict]:
        tools, cursor = [], None
        for _ in range(10):
            r = self.request("tools/list", {"cursor": cursor} if cursor else {}, timeout)
            tools += [t for t in r.get("tools") or [] if isinstance(t, dict) and t.get("name")]
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return tools[:MAX_TOOLS]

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
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                               creationflags=NO_WINDOW)
            else:
                p.kill()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                pass
        with self._cond:
            self._cond.notify_all()

    # -- JSON-RPC
    def _send(self, msg: dict) -> None:
        if not self.alive():
            raise McpError(self._dead_text())
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                raise McpError(f"Verbindung zum Server „{self.name}“ abgebrochen: {e}") from e

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params else {})})

    def request(self, method: str, params: dict, timeout: float = CALL_TIMEOUT) -> dict:
        with self._cond:
            self._next += 1
            rid = self._next
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.time() + timeout
        with self._cond:
            while rid not in self._results:
                left = end - time.time()
                if left <= 0:
                    raise McpError(f"Server „{self.name}“ hat nicht innerhalb von {int(timeout)} s geantwortet ({method}).")
                if not self.alive():
                    raise McpError(self._dead_text())
                self._cond.wait(min(left, 0.5))
            msg = self._results.pop(rid)
        if "error" in msg:
            e = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
            raise McpError(f"Server „{self.name}“ meldet einen Fehler: {e.get('message', e)}")
        return msg.get("result") or {}

    def _read(self) -> None:
        p = self.proc
        for raw in iter(p.stdout.readline, b""):
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue                                    # Ausgaben, die kein JSON sind, überspringen
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:             # Anfrage des Servers an uns
                self._answer(msg)
            elif "id" in msg:
                with self._cond:
                    self._results[msg["id"]] = msg
                    self._cond.notify_all()
        with self._cond:
            self._cond.notify_all()

    def _answer(self, msg: dict) -> None:
        if msg["method"] == "ping":
            reply = {"result": {}}
        elif msg["method"] == "roots/list":
            reply = {"result": {"roots": []}}
        else:                                               # Sampling, Elicitation …: (noch) nicht angeboten
            reply = {"error": {"code": -32601, "message": "not supported by this client"}}
        try:
            self._send({"jsonrpc": "2.0", "id": msg["id"], **reply})
        except McpError:
            pass

    def _drain(self) -> None:
        p = self.proc
        for raw in iter(p.stderr.readline, b""):
            self.stderr = (self.stderr + [raw.decode("utf-8", "replace").rstrip()])[-30:]

    def _dead_text(self) -> str:
        tail = " | ".join(x for x in self.stderr[-3:] if x)
        return f"Server „{self.name}“ läuft nicht (mehr)." + (f" Letzte Meldung: {tail[:400]}" if tail else "")

    # -- Werkzeuge
    def call(self, tool: str, args: dict, timeout: float = CALL_TIMEOUT) -> tuple[str, bool]:
        r = self.request("tools/call", {"name": tool, "arguments": args or {}}, timeout)
        return result_text(r), not r.get("isError")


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
            parts.append(str(res.get("text") or f"[Ressource {res.get('uri', '')}]"))
        elif t == "resource_link":
            parts.append(f"[Link: {c.get('uri', '')}]")
        else:
            parts.append(f"[{t or 'Inhalt'} – hier nicht darstellbar]")
    if not parts and r.get("structuredContent") is not None:
        parts.append(json.dumps(r["structuredContent"], ensure_ascii=False))
    text = "\n".join(parts).strip() or "(leere Antwort)"
    if len(text) > MAX_RESULT:
        text = text[:MAX_RESULT] + f"\n[… gekürzt, {len(text) - MAX_RESULT} Zeichen weggelassen]"
    return text


# ------------------------------------------------------------------------------------------- Verwaltung
def tool_name(server: str, tool: str) -> str:
    return ("mcp__" + clean_name(server) + "__" + _NAME.sub("_", tool))[:64]


class Manager:
    """Alle eingeschalteten Server: lazy starten, Werkzeuge fürs Modell, Aufrufe weiterreichen."""

    def __init__(self):
        self.clients: dict[str, Client] = {}
        self.errors: dict[str, str] = {}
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
            for name, conf in want.items():
                if name in self.clients or name in self.errors:
                    continue
                c = Client(conf, self._cwd)
                try:
                    c.start()
                    self.clients[name] = c
                except McpError as e:
                    self.errors[name] = str(e)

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
                schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {"type": "object"}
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

    def status(self) -> list[dict]:
        out = []
        for s in public(load()):
            c = self.clients.get(s["name"])
            out.append({**s, "running": bool(c and c.alive()), "tools": [t["name"] for t in c.tools] if c else [],
                        "server": (c.server_info.get("name") if c else "") or "",
                        "error": self.errors.get(s["name"], "")})
        return out

    def stop_all(self) -> None:
        with self._lock:
            for c in self.clients.values():
                c.stop()
            self.clients.clear()
            self.errors.clear()


MANAGER = Manager()


def _at_exit():
    MANAGER.stop_all()


import atexit  # noqa: E402
atexit.register(_at_exit)
