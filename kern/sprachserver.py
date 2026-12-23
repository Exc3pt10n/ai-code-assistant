"""Sprachserver, wo vorhanden (Sprint 7, V2).

Ist ein Sprachserver (Language Server Protocol) installiert – pyright, typescript-language-server,
csharp-ls/OmniSharp, gopls oder rust-analyzer –, nutzt die App ihn für
* „Definition“ und „Verwendungen“ (find_symbol, Aufrufer nach einer geänderten Schnittstelle),
* Typfehler nach einer Änderung (als zusätzlicher Prüfer neben den Lintern).

Grundsätze:
* Nichts wird installiert. Ohne Sprachserver (oder mit KERN_LSP=aus) verhält sich die App wie bisher.
* Server aus dem Projektordner (node_modules/.bin) nur mit trust_project (Modus „Alles automatisch“) – ein
  fremdes Projekt könnte dort ein falsches Programm mitbringen. Sonst nur Server aus dem Suchpfad.
* Jeder Aufruf hat ein Zeitlimit; ein Server, der nicht startet oder hängt, wird für diese Sitzung gemieden.
* Server laufen ohne Konsolenfenster (Windows) und werden beim Beenden, beim Projektwechsel und bei zu vielen
  gleichzeitig laufenden Servern sauber beendet (shutdown/exit, notfalls hart).
"""
from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.parse
from collections import Counter
import urllib.request
from pathlib import Path

from .project import netzpfad

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# Sprache → Kandidaten (Befehl + Argumente), der erste gefundene gewinnt
SERVERS: dict[str, list[list[str]]] = {
    "py": [["pyright-langserver", "--stdio"], ["basedpyright-langserver", "--stdio"]],
    "ts": [["typescript-language-server", "--stdio"]],
    "cs": [["csharp-ls"], ["OmniSharp", "-lsp"], ["omnisharp", "-lsp"]],
    "go": [["gopls"]],
    "rs": [["rust-analyzer"]],
    "php": [["intelephense", "--stdio"], ["phpactor", "language-server"]],
}
EXT_LANG = {".py": "py", ".pyi": "py",
            ".ts": "ts", ".tsx": "ts", ".js": "ts", ".jsx": "ts", ".mjs": "ts", ".cjs": "ts", ".mts": "ts", ".cts": "ts",
            ".cs": "cs", ".go": "go", ".rs": "rs", ".php": "php"}
LANGUAGE_ID = {".py": "python", ".pyi": "python", ".ts": "typescript", ".tsx": "typescriptreact",
               ".mts": "typescript", ".cts": "typescript", ".js": "javascript", ".jsx": "javascriptreact",
               ".mjs": "javascript", ".cjs": "javascript", ".cs": "csharp", ".go": "go", ".rs": "rust", ".php": "php"}
# Ohne diese Dateien startet der Server nicht sinnvoll (z. B. rust-analyzer ohne Cargo.toml)
MARKERS = {"go": ("go.mod",), "rs": ("Cargo.toml",)}

START_TIMEOUT = 20.0     # initialize
QUERY_TIMEOUT = 12.0     # Definition / Verwendungen (der erste Aufruf wartet auf die Analyse)
DIAG_TIMEOUT = 8.0       # Typfehler nach einer Änderung
MAX_SERVERS = 3          # gleichzeitig laufende Server, ältester wird beendet
# Meldungen, die von der Umgebung abhängen (Paket nicht installiert) und nichts über den Code sagen
IGNORE_CODES = re.compile(r"reportMissingImports|reportMissingModuleSource|^2307$|^2792$|UnresolvedImport", re.I)


class LspError(Exception):
    pass


def enabled() -> bool:
    return os.environ.get("KERN_LSP", "").strip().lower() not in ("aus", "off", "0", "false")


def lang_of(rel: str) -> str | None:
    low = rel.lower()
    dot = low.rfind(".")
    return EXT_LANG.get(low[dot:]) if dot >= 0 else None


def _which(name: str, root: Path | None, trust_project: bool = False) -> str | None:
    if root is not None and trust_project:
        win = os.name == "nt"
        cand = Path(root) / "node_modules" / ".bin" / (name + (".cmd" if win else ""))
        if cand.is_file():
            return str(cand)
    return shutil.which(name)


def find_server(lang: str, root: Path | None = None, trust_project: bool = False) -> list[str] | None:
    """Befehl des ersten installierten Servers für eine Sprache. KERN_LSP_<SPRACHE> überschreibt (Tests, eigene
    Server): JSON-Liste oder ein Befehl."""
    override = os.environ.get(f"KERN_LSP_{lang.upper()}")
    if override:
        try:
            cmd = json.loads(override)
            return [str(x) for x in cmd] if isinstance(cmd, list) else [str(cmd)]
        except ValueError:
            return override.split()
    for cmd in SERVERS.get(lang, []):
        exe = _which(cmd[0], root, trust_project)
        if exe:
            return [exe, *cmd[1:]]
    return None


def available(root: Path, trust_project: bool = False) -> dict[str, list[str]]:
    """Sprache → Befehl, für alle installierten Server (für Anzeige und Diagnose)."""
    if not enabled():
        return {}
    return {lang: cmd for lang in SERVERS if (cmd := find_server(lang, root, trust_project))}


def path_to_uri(p: Path) -> str:
    return Path(p).resolve().as_uri()


def uri_to_path(uri: str) -> Path:
    parsed = urllib.parse.urlparse(uri)
    return Path(urllib.request.url2pathname(urllib.parse.unquote(parsed.path)))


def uri_key(uri: str) -> str:
    """Vergleichbarer Schlüssel einer Datei-URI. Server schreiben dieselbe Datei verschieden, unter Windows z. B.
    file:///C:/x/a.py, file:///c%3A/x/a.py oder file:///c:/x/a.py."""
    try:
        return os.path.normcase(os.path.normpath(str(uri_to_path(uri))))
    except (ValueError, OSError):
        return uri


def utf16_col(line: str, col: int) -> int:
    return len(line[:col].encode("utf-16-le")) // 2


# ---------------------------------------------------------------- Client
class LspClient:
    """Ein laufender Sprachserver für einen Projektordner (JSON-RPC über stdin/stdout)."""

    def __init__(self, cmd: list[str], root: Path, lang: str):
        self.cmd, self.root, self.lang = cmd, Path(root).resolve(), lang
        self._next = 0
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, list] = {}          # id → [Event, Ergebnis, Fehler]
        self._diags: dict[str, tuple[int, int | None, list]] = {}   # uri → (Zähler, Version, Meldungen)
        self._diag_cv = threading.Condition()
        self._diag_count = 0
        self._versions: dict[str, int] = {}
        self._texts: dict[str, str] = {}
        self.alive = False
        self.last_used = time.monotonic()
        self._last_msg = time.monotonic()
        self._progress: set = set()                 # laufende Fortschrittsmeldungen ($/progress)
        self._ready = False
        self.timeouts = 0                           # Zeitlimits in Folge – ab 2 wird der Server gemieden
        kw: dict = {}
        if os.name == "nt":
            kw["creationflags"] = NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kw["start_new_session"] = True
        try:
            self.proc = subprocess.Popen(cmd, cwd=str(self.root), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, **kw)
        except (OSError, ValueError) as e:
            raise LspError(f"Sprachserver startet nicht: {e}") from e
        self.alive = True
        threading.Thread(target=self._reader, daemon=True, name=f"lsp-{lang}").start()
        try:
            self.capabilities = self.request("initialize", {
                "processId": os.getpid(), "rootUri": path_to_uri(self.root), "rootPath": str(self.root),
                "workspaceFolders": [{"uri": path_to_uri(self.root), "name": self.root.name}],
                "clientInfo": {"name": "AI Code Assistant"},
                "capabilities": {
                    "textDocument": {"synchronization": {"didSave": False},
                                     "definition": {}, "references": {},
                                     "publishDiagnostics": {"versionSupport": True}},
                    "workspace": {"workspaceFolders": True, "configuration": True, "symbol": {}},
                    "window": {"workDoneProgress": True},
                    "general": {"positionEncodings": ["utf-16"]}},
            }, START_TIMEOUT).get("capabilities", {}) or {}
            self.notify("initialized", {})
        except (LspError, AttributeError) as e:
            self.close(force=True)
            raise LspError(f"Sprachserver antwortet nicht: {e}") from e

    # ---------- Verbindung ----------
    def _send(self, msg: dict):
        body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        with self._write_lock:
            try:
                self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                self.alive = False
                raise LspError(f"Verbindung zum Sprachserver verloren: {e}") from e

    def _reader(self):
        out = self.proc.stdout
        try:
            while True:
                length = None
                while True:
                    line = out.readline()
                    if not line:
                        return
                    line = line.strip()
                    if not line:
                        break
                    k, _, v = line.decode("ascii", "replace").partition(":")
                    if k.lower() == "content-length":
                        length = int(v.strip())
                if length is None:
                    continue
                data = out.read(length)
                if len(data) < length:
                    return
                try:
                    msg = json.loads(data.decode("utf-8", "replace"))
                except ValueError:
                    continue
                self._dispatch(msg)
        except (OSError, ValueError):
            return
        finally:
            self.alive = False
            with self._lock:
                for slot in self._pending.values():
                    slot[2] = "Sprachserver beendet"
                    slot[0].set()
            with self._diag_cv:
                self._diag_cv.notify_all()

    def _dispatch(self, msg: dict):
        self._last_msg = time.monotonic()
        if msg.get("method") == "$/progress":
            p = msg.get("params") or {}
            kind = (p.get("value") or {}).get("kind")
            tok = json.dumps(p.get("token"))
            if kind == "begin":
                self._progress.add(tok)
            elif kind == "end":
                self._progress.discard(tok)
            return
        if "id" in msg and "method" in msg:
            # Anfrage des Servers an uns: knapp beantworten, damit er nicht wartet
            method, params = msg["method"], msg.get("params") or {}
            result = None
            if method == "workspace/configuration":
                result = [None] * len(params.get("items") or [])
            elif method == "workspace/workspaceFolders":
                result = [{"uri": path_to_uri(self.root), "name": self.root.name}]
            try:
                self._send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
            except LspError:
                pass
            return
        if "id" in msg:
            with self._lock:
                slot = self._pending.get(msg["id"])
            if slot:
                if "error" in msg:
                    slot[2] = (msg["error"] or {}).get("message") or "Fehler"
                else:
                    slot[1] = msg.get("result")
                slot[0].set()
            return
        if msg.get("method") == "textDocument/publishDiagnostics":
            p = msg.get("params") or {}
            with self._diag_cv:
                self._diag_count += 1
                self._diags[uri_key(p.get("uri", ""))] = (self._diag_count, p.get("version"), p.get("diagnostics") or [])
                self._diag_cv.notify_all()

    def wait_ready(self, timeout: float, quiet: float = 0.4) -> bool:
        """Nach dem Start warten, bis der Server das Projekt eingelesen hat: keine laufende Fortschrittsmeldung und
        eine kurze Zeit keine Nachricht. Manche Server (pyright) antworten sonst mit halben Ergebnissen."""
        if self._ready:
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and self.alive:
            if not self._progress and time.monotonic() - self._last_msg >= quiet:
                self._ready = True
                return True
            time.sleep(0.05)
        return False

    def request(self, method: str, params: dict | None, timeout: float = QUERY_TIMEOUT):
        if not self.alive:
            raise LspError("Sprachserver läuft nicht")
        if method not in ("initialize", "shutdown") and not self._ready:
            t0 = time.monotonic()
            self.wait_ready(timeout * 0.7)
            timeout = max(1.0, timeout - (time.monotonic() - t0))
        with self._lock:
            self._next += 1
            rid = self._next
            slot = [threading.Event(), None, None]
            self._pending[rid] = slot
        self.last_used = time.monotonic()
        try:
            msg = {"jsonrpc": "2.0", "id": rid, "method": method}
            if params is not None:
                msg["params"] = params
            self._send(msg)
            if not slot[0].wait(timeout):
                try:
                    self.notify("$/cancelRequest", {"id": rid})
                except LspError:
                    pass
                self.timeouts += 1
                raise LspError(f"Zeitlimit ({timeout:.0f} s) bei {method}")
        finally:
            with self._lock:
                self._pending.pop(rid, None)
        self.timeouts = 0
        if slot[2]:
            raise LspError(str(slot[2]))
        return slot[1]

    def notify(self, method: str, params: dict | None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    # ---------- Dokumente ----------
    def sync(self, rel: str, text: str | None = None) -> tuple[str, int]:
        """Datei dem Server bekannt machen bzw. neuen Inhalt schicken. Liefert (uri, Version)."""
        path = (self.root / rel).resolve()
        uri = path_to_uri(path)
        if text is None:
            text = path.read_text(encoding="utf-8", errors="replace")
        if self._texts.get(uri) == text:
            return uri, self._versions[uri]
        ver = self._versions.get(uri, 0) + 1
        self._versions[uri] = ver
        if uri not in self._texts:
            ext = path.suffix.lower()
            self.notify("textDocument/didOpen", {"textDocument": {
                "uri": uri, "languageId": LANGUAGE_ID.get(ext, ext.lstrip(".")), "version": ver, "text": text}})
        else:
            self.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": ver},
                                                   "contentChanges": [{"text": text}]})
        self._texts[uri] = text
        return uri, ver

    def _rel(self, uri: str) -> str | None:
        try:
            p = uri_to_path(uri)
            if netzpfad(p, self.root):
                return None
            p = p.resolve()
            return Path(os.path.normcase(str(p))).relative_to(os.path.normcase(str(self.root))).as_posix()
        except (ValueError, OSError):
            return None

    def _locations(self, res) -> list[tuple[str, int]]:
        if not res:
            return []
        if isinstance(res, dict):
            res = [res]
        out = []
        for loc in res:
            uri = loc.get("uri") or loc.get("targetUri")
            rng = loc.get("range") or loc.get("targetSelectionRange") or loc.get("targetRange") or {}
            rel = self._rel(uri or "")
            if rel is not None and not rel.startswith("..") and rng:
                item = (rel, int(rng["start"]["line"]) + 1)
                if item not in out:
                    out.append(item)
        return out

    def _pos(self, rel: str, line: int, col: int) -> dict:
        uri, _ = self.sync(rel)
        text = self._texts.get(uri, "").split("\n")
        ln = text[line - 1] if 0 < line <= len(text) else ""
        return {"textDocument": {"uri": uri}, "position": {"line": line - 1, "character": utf16_col(ln, col)}}

    def definition(self, rel: str, line: int, col: int, timeout: float = QUERY_TIMEOUT) -> list[tuple[str, int]]:
        return self._locations(self.request("textDocument/definition", self._pos(rel, line, col), timeout))

    def references(self, rel: str, line: int, col: int, timeout: float = QUERY_TIMEOUT,
                   include_declaration: bool = False) -> list[tuple[str, int]]:
        params = self._pos(rel, line, col)
        params["context"] = {"includeDeclaration": include_declaration}
        return self._locations(self.request("textDocument/references", params, timeout))

    def workspace_symbols(self, query: str, timeout: float = QUERY_TIMEOUT) -> list[tuple[str, int, str]]:
        res = self.request("workspace/symbol", {"query": query}, timeout) or []
        out = []
        for s in res:
            loc = s.get("location") or {}
            rel = self._rel(loc.get("uri") or "")
            rng = loc.get("range") or {"start": {"line": 0}}
            if rel is not None and not rel.startswith(".."):
                out.append((rel, int(rng["start"]["line"]) + 1, s.get("name") or ""))
        return out

    def diagnostics(self, rel: str, text: str | None = None, timeout: float = DIAG_TIMEOUT) -> list[dict] | None:
        """Meldungen zum neuen Inhalt einer Datei; None, wenn der Server in der Zeit nichts schickt."""
        with self._diag_cv:
            start = self._diag_count
        uri, ver = self.sync(rel, text)
        deadline = time.monotonic() + timeout
        with self._diag_cv:
            while True:
                got = self._diags.get(uri_key(uri))
                if got and got[0] > start and (got[1] is None or got[1] >= ver):
                    return got[2]
                if got and got[1] is not None and got[1] >= ver:
                    return got[2]
                left = deadline - time.monotonic()
                if left <= 0 or not self.alive:
                    return None
                self._diag_cv.wait(left)

    # ---------- Ende ----------
    def close(self, force: bool = False):
        if not force and self.alive:
            try:
                self.request("shutdown", None, 3.0)
                self.notify("exit", None)
            except LspError:
                pass
        self.alive = False
        try:
            self.proc.wait(timeout=0.5 if force else 3.0)
        except subprocess.TimeoutExpired:
            _kill_tree(self.proc)
        for f in (self.proc.stdin, self.proc.stdout):
            try:
                f.close()
            except (OSError, ValueError):
                pass


def _kill_tree(proc: subprocess.Popen):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=NO_WINDOW, timeout=10)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass


# ---------------------------------------------------------------- Verwaltung
_clients: dict[tuple[str, str], LspClient] = {}
_broken: set[tuple[str, str]] = set()          # startete nicht/hing – in dieser Sitzung nicht noch einmal
_reg_lock = threading.Lock()


def get(root, lang: str, trust_project: bool = False) -> LspClient | None:
    """Laufender Server für Projekt und Sprache – startet ihn beim ersten Bedarf. None = keiner da.
    trust_project: auch einen Server aus dem Projektordner (node_modules/.bin) starten."""
    if not enabled() or not lang:
        return None
    root = Path(root).resolve()
    key = (str(root), lang)
    cmd = find_server(lang, root, trust_project)
    old = None
    with _reg_lock:
        c = _clients.get(key)
        if c and c.alive and c.cmd == cmd:
            c.last_used = time.monotonic()
            return c
        if c:
            old = _clients.pop(key, None)            # anderer Befehl (z. B. ohne Vertrauen ins Projekt): nicht weiter
        if key in _broken:
            cmd = None
        elif lang in MARKERS and not any((root / m).exists() for m in MARKERS[lang]):
            cmd = None
    if old:
        threading.Thread(target=old.close, daemon=True).start()
    if not cmd:
        return None
    with _reg_lock:
        while len(_clients) >= MAX_SERVERS:
            old_key = min(_clients, key=lambda k: _clients[k].last_used)
            threading.Thread(target=_clients.pop(old_key).close, daemon=True).start()
    try:
        c = LspClient(cmd, root, lang)
    except LspError:
        with _reg_lock:
            _broken.add(key)
        return None
    with _reg_lock:
        _clients[key] = c
    return c


def _failed(c: LspClient):
    """Nach einem Fehler: abgestürzt oder wiederholt zu langsam → für diese Sitzung meiden."""
    if not c.alive or c.timeouts >= 2:
        mark_broken(c)


def mark_broken(c: LspClient):
    """Server hat ein Zeitlimit gerissen oder ist abgestürzt: beenden und für diese Sitzung meiden."""
    key = (str(c.root), c.lang)
    with _reg_lock:
        _broken.add(key)
        if _clients.get(key) is c:
            _clients.pop(key, None)
    threading.Thread(target=c.close, kwargs={"force": not c.alive}, daemon=True).start()


def close_root(root) -> None:
    """Alle Server eines Projekts beenden (Projektwechsel, Ende einer Vergleichsaufgabe)."""
    r = str(Path(root).resolve())
    with _reg_lock:
        mine = [k for k in _clients if k[0] == r]
        clients = [_clients.pop(k) for k in mine]
        _broken.difference_update({k for k in _broken if k[0] == r})
    for c in clients:
        c.close()


def close_all() -> None:
    with _reg_lock:
        clients = list(_clients.values())
        _clients.clear()
    for c in clients:
        c.close()


atexit.register(close_all)


def running() -> list[dict]:
    with _reg_lock:
        return [{"root": k[0], "lang": k[1], "cmd": Path(c.cmd[0]).name} for k, c in _clients.items() if c.alive]


# ---------------------------------------------------------------- Bequeme Abfragen für die Werkzeuge
_DECL = r"(?:\bdef|\bclass|\bfunction\*?|\bfunc(?:\s*\([^)]*\))?|\binterface|\bstruct|\benum|\btype|\btrait|\bfn|" \
        r"\b(?:const|let|var))\s+{name}\b"


def name_column(line_text: str, name: str) -> int | None:
    m = re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", line_text)
    return m.start() if m else None


def declaration_line(text: str, name: str) -> int | None:
    """Zeile (ab 1) der Deklaration eines Namens in einem Dateitext."""
    pat = re.compile(_DECL.format(name=re.escape(name)))
    for i, ln in enumerate(text.split("\n"), 1):
        if pat.search(ln):
            return i
    return None


def references(root, rel: str, name: str, line: int | None = None, text: str | None = None,
               timeout: float = QUERY_TIMEOUT, trust_project: bool = False) -> list[tuple[str, int]] | None:
    """Verwendungen des Namens, der in rel (Zeile line, sonst die Deklaration) steht. None = kein Server/Fehler."""
    lang = lang_of(rel)
    c = get(root, lang, trust_project) if lang else None
    if c is None:
        return None
    try:
        if text is None:
            text = (Path(c.root) / rel).read_text(encoding="utf-8", errors="replace")
        line = line or declaration_line(text, name)
        if not line:
            return None
        col = name_column(text.split("\n")[line - 1], name)
        if col is None:
            return None
        c.sync(rel, text)
        refs = [loc for loc in c.references(rel, line, col, timeout) if loc != (rel, line)]
        # Ein frisch gestarteter Server (z. B. tsserver) lädt das Projekt im Hintergrund und antwortet
        # beim ersten Mal oft leer. Nur dann kurz warten und nachfragen.
        tries = 0
        while not refs and not getattr(c, "_refs_warm", False) and tries < 4:
            time.sleep(1.0)
            tries += 1
            refs = [loc for loc in c.references(rel, line, col, timeout) if loc != (rel, line)]
        c._refs_warm = True
        return refs
    except LspError:
        _failed(c)
        return None
    except OSError:
        return None


def workspace_symbols(root, langs: list[str], name: str, timeout: float = QUERY_TIMEOUT,
                      trust_project: bool = False) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    for lang in langs:
        c = get(root, lang, trust_project)
        if c is None or not (c.capabilities or {}).get("workspaceSymbolProvider", True):
            continue
        try:
            out += [s for s in c.workspace_symbols(name, timeout) if s[2] == name]
        except LspError:
            _failed(c)
    return out


def type_errors(root, changes: dict, lines: dict, timeout: float = DIAG_TIMEOUT,
                trust_project: bool = False) -> tuple[list[str], list[tuple]]:
    """Typfehler in den geänderten Zeilen. changes: Pfad → (alt, neu). Liefert (benutzte Server,
    [(Pfad, Zeile, Code, Meldung)]). Nur Fehler (keine Warnungen), ohne „Paket nicht installiert“."""
    used: list[str] = []
    out: list[tuple] = []
    for rel, (old, new) in changes.items():
        lang = lang_of(rel)
        if new is None or not lang or lang == "rs":            # rust-analyzer prüft erst beim Speichern (cargo)
            continue
        c = get(root, lang, trust_project)
        if c is None:
            continue
        try:
            before = c.diagnostics(rel, old, timeout) if old is not None else []
            diags = c.diagnostics(rel, new, timeout)
            c.sync(rel)                                      # Server wieder auf den Stand der Platte
        except (LspError, OSError):
            diags = None
        if diags is None:
            c.timeouts += 1
            _failed(c)
            continue
        name = Path(c.cmd[0]).stem
        if name not in used:
            used.append(name)
        changed = lines.get(rel)

        def errors(ds):
            for d in ds or []:
                if d.get("severity", 1) != 1:
                    continue
                code = str(d.get("code") or "")
                msg = " ".join(str(d.get("message", "")).split())[:300]
                if IGNORE_CODES.search(code) or re.search(r"could not be resolved|Cannot find module", msg):
                    continue
                yield int(((d.get("range") or {}).get("start") or {}).get("line", 0)) + 1, code, msg
        left = Counter((code, msg) for _ln, code, msg in errors(before))
        for ln, code, msg in errors(diags):
            if left[(code, msg)]:
                left[(code, msg)] -= 1                       # gab es vorher schon – nicht Sache des Auftrags
                continue
            if changed is not None and ln not in changed:
                continue
            out.append((rel, ln, code, msg))
    return used, out
