"""Sprachserver, wo vorhanden (Sprint 7, V2).

Ist ein Sprachserver (Language Server Protocol) installiert – pyright, typescript-language-server,
csharp-ls/OmniSharp, gopls oder rust-analyzer –, nutzt die App ihn für
* „Definition“ und „Verwendungen“ (find_symbol, Aufrufer nach einer geänderten Schnittstelle),
* Typfehler nach einer Änderung (als zusätzlicher Prüfer neben den Lintern).

Grundsätze:
* Nichts wird installiert. Ohne Sprachserver (oder mit KERN_LSP=aus) verhält sich die App wie bisher.
* Server aus dem Projektordner (node_modules/.bin) nur mit trust_project (Modus „Alles automatisch“) – ein
  fremdes Projekt könnte dort ein falsches Programm mitbringen. Sonst nur Server aus dem Suchpfad.
* Manche Server führen Code aus dem Projekt aus, obwohl sie selbst von außerhalb kommen. C#, Rust und phpactor starten
  darum nur mit Vertrauen; der TypeScript-Server bekommt ohne Vertrauen das TypeScript, das neben ihm installiert ist
  (sonst nähme er das aus node_modules des Projekts). Gibt es dort keins, startet er nicht.
* Jeder Aufruf hat ein Zeitlimit; ein Server, der nicht startet oder hängt, wird für diese Sitzung gemieden.
* Server laufen ohne Konsolenfenster (Windows) und werden beim Beenden, beim Projektwechsel und bei zu vielen
  gleichzeitig laufenden Servern sauber beendet (shutdown/exit, notfalls hart).
"""
from __future__ import annotations

import atexit
import contextlib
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

from . import programmpfad, sprache
from .config import data_dir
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
# Server, die beim Einlesen Code des Projekts ausführen (MSBuild-Schritte, build.rs und Makros, vendor/autoload.php)
NUR_MIT_VERTRAUEN = {"csharp-ls", "omnisharp", "rust-analyzer", "phpactor"}
MAX_SERVERS = 3          # gleichzeitig laufende Server, ältester wird beendet
# Meldungen, die von der Umgebung abhängen (Paket nicht installiert) und nichts über den Code sagen
IGNORE_CODES = re.compile(r"reportMissingImports|reportMissingModuleSource|^2307$|^2792$|UnresolvedImport", re.I)


# Namen, die der PHP-Sprachserver nicht findet (Funktion, Klasse, Konstante): siehe type_errors
PHP_UNBEKANNT = re.compile(r"^P10(?:09|10|11)$")
# Eigene Liste statt der Voreinstellung von intelephense: Sie ersetzt sie, darum steht hier auch der Rest.
PHP_STUBS = ("apache bcmath bz2 calendar com_dotnet Core ctype curl date dba dom enchant exif fileinfo filter fpm ftp gd "
             "hash iconv imap intl json ldap libxml mbstring mcrypt mssql mysqli oci8 odbc openssl pcntl pcre PDO pgsql "
             "Phar posix pspell random readline Reflection regex session shmop SimpleXML snmp soap sockets sodium SPL "
             "sqlite3 standard superglobals sybase sysvmsg sysvsem sysvshm tidy tokenizer uri xml xmlreader xmlrpc "
             "xmlwriter zip zlib").split() + ["Zend OPcache"]
_WORDPRESS = re.compile(rb"\bABSPATH\b|\badd_(?:action|filter)\s*\(|^[\s*#/]*(?:Plugin|Theme) Name:", re.M)


def ist_wordpress(root: Path, hoechstens: int = 400) -> bool:
    """Plugin oder Theme für WordPress? WordPress selbst liegt dann meist nicht im Projekt."""
    gelesen = 0
    for ordner, unter, dateien in os.walk(root):
        unter[:] = [u for u in unter if not u.startswith(".") and u not in ("node_modules", "vendor")]
        for f in dateien:
            if not f.lower().endswith(".php"):
                continue
            gelesen += 1
            if gelesen > hoechstens:
                return False
            try:
                with open(os.path.join(ordner, f), "rb") as fh:
                    if _WORDPRESS.search(fh.read(8000)):
                        return True
            except OSError:
                continue
    return False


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


def _eigenes_tsserver(exe: str, root: Path | None) -> str | None:
    """tsserver.js aus der Installation des Sprachservers, nie aus dem Projekt."""
    p = Path(exe)
    if not p.is_absolute():
        p = Path(shutil.which(exe) or exe).absolute()
    ordner = [p.parent, p.parent.parent / "lib"]                       # Windows: neben der .cmd; sonst bin/ und lib/
    try:
        echt = p.resolve()                                             # …/node_modules/typescript-language-server/lib/cli.mjs
        ordner += [q.parent for q in echt.parents if q.name == "node_modules"]
    except (OSError, RuntimeError):
        pass
    for d in ordner:
        f = d / "node_modules" / "typescript" / "lib" / "tsserver.js"
        try:
            if f.is_file() and not (root and f.resolve().is_relative_to(Path(root).resolve())):
                return str(f)
        except (OSError, RuntimeError):
            continue
    return None


def startoptionen(lang: str, cmd: list[str], root: Path | None, trust_project: bool = False) -> dict | None:
    """initializationOptions, mit denen der Server keinen Code des Projekts ausführt. None = so nicht möglich."""
    # Umbenennen: { preis } wird zu { betrag }, nicht zu { preis: betrag }. Sonst hieße der Export weiter wie vorher.
    ts_wahl = {"preferences": {"providePrefixAndSuffixTextForRename": False}} if lang == "ts" else {}
    if trust_project:
        return ts_wahl
    if Path(cmd[0]).stem.lower() in NUR_MIT_VERTRAUEN or lang in ("cs", "rs"):
        return None
    if lang == "ts":
        ts = _eigenes_tsserver(cmd[0], root)
        return {"tsserver": {"path": ts}, "disableAutomaticTypingAcquisition": True, **ts_wahl} if ts else None
    return {}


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

    def __init__(self, cmd: list[str], root: Path, lang: str, optionen: dict | None = None, trust_project: bool = False):
        self.cmd, self.root, self.lang = cmd, Path(root).resolve(), lang
        self.vertraut = trust_project
        # Ohne Vertrauen nicht im Projektordner starten: Programme und Module dort sollen nicht zufällig mitlaufen
        cwd = self.root if trust_project else data_dir()
        self._next = 0
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, list] = {}          # id → [Event, Ergebnis, Fehler]
        self._diags: dict[str, tuple[int, int | None, list]] = {}   # uri → (Zähler, Version, Meldungen)
        self._diag_cv = threading.Condition()
        self._diag_count = 0
        self._gesendet: dict[str, int] = {}         # uri → Zähler, als die jetzige Fassung hinausging
        self._versions: dict[str, int] = {}
        self._texts: dict[str, str | None] = {}     # was der Server kennt; None: bei nächster Gelegenheit neu schicken
        self._gemeldet: dict[str, tuple | None] = {}    # Datei → Stand der Platte, von dem der Server weiß
        self._seit = time.time()                    # ältere Dateien liest der Server selbst in ihrem jetzigen Stand
        self.alive = False
        self.last_used = time.monotonic()
        self._last_msg = time.monotonic()
        self._progress: set = set()                 # laufende Fortschrittsmeldungen ($/progress)
        self._ready = False
        self._einstellungen: dict[str, dict] = {}   # Antworten auf workspace/configuration je Abschnitt
        if lang == "php" and Path(cmd[0]).stem.lower() == "intelephense" and ist_wordpress(self.root):
            # intelephense kennt WordPress, schaut aber nur auf Wunsch hinein – sonst „Undefined function 'add_action'“
            self._einstellungen["intelephense"] = {"stubs": [*PHP_STUBS, "wordpress"]}
        self.timeouts = 0                           # Zeitlimits in Folge – ab 2 wird der Server gemieden
        kw: dict = {}
        if os.name == "nt":
            kw["creationflags"] = NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kw["start_new_session"] = True
        try:
            self.proc = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, **kw)
        except (OSError, ValueError) as e:
            raise LspError(sprache.t("Sprachserver startet nicht: {0}", e)) from e
        self.alive = True
        threading.Thread(target=self._reader, daemon=True, name=f"lsp-{lang}").start()
        try:
            self.capabilities = self.request("initialize", {
                "processId": os.getpid(), "rootUri": path_to_uri(self.root), "rootPath": str(self.root),
                "workspaceFolders": [{"uri": path_to_uri(self.root), "name": self.root.name}],
                "clientInfo": {"name": "AI Code Assistant"},
                **({"initializationOptions": optionen} if optionen else {}),
                "capabilities": {
                    "textDocument": {"synchronization": {"didSave": False},
                                     "definition": {}, "references": {}, "rename": {},
                                     "publishDiagnostics": {"versionSupport": True}},
                    "workspace": {"workspaceFolders": True, "configuration": True, "symbol": {}},
                    "window": {"workDoneProgress": True},
                    "general": {"positionEncodings": ["utf-16"]}},
            }, START_TIMEOUT).get("capabilities", {}) or {}
            self.notify("initialized", {})
        except (LspError, AttributeError) as e:
            self.close(force=True)
            raise LspError(sprache.t("Sprachserver antwortet nicht: {0}", e)) from e

    # ---------- Verbindung ----------
    def _send(self, msg: dict):
        body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        with self._write_lock:
            try:
                self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                self.alive = False
                raise LspError(sprache.t("Verbindung zum Sprachserver verloren: {0}", e)) from e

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
                    slot[2] = sprache.t("Sprachserver beendet")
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
                result = [self._einstellungen.get((i or {}).get("section") or "") for i in params.get("items") or []]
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
                    slot[2] = (msg["error"] or {}).get("message") or sprache.t("Fehler")
                else:
                    slot[1] = msg.get("result")
                slot[3:] = [self._diag_count]             # bis hierhin eingegangene Meldungen sind älter als die Antwort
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
            raise LspError(sprache.t("Sprachserver läuft nicht"))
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
                raise LspError(sprache.t("Zeitlimit ({0} s) bei {1}", f'{timeout:.0f}', method))
        finally:
            with self._lock:
                self._pending.pop(rid, None)
        self.timeouts = 0
        if slot[2]:
            raise LspError(str(slot[2]))
        return slot[1]

    def _marke(self) -> tuple[int, list]:
        """Anfrage ohne Wirkung stellen, ohne zu warten. Der Server arbeitet der Reihe nach: Was er vor der Antwort
        meldet, gehört noch zum Stand davor. Unbekannte „$/“-Anfragen muss jeder Server mit einem Fehler beantworten."""
        slot: list = [threading.Event(), None, None]
        with self._lock:
            self._next += 1
            mid = self._next
            self._pending[mid] = slot
        self._send({"jsonrpc": "2.0", "id": mid, "method": "$/marke", "params": {}})
        return mid, slot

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
        with self._diag_cv:
            self._gesendet[uri_key(uri)] = self._diag_count      # Meldungen danach können zu dieser Fassung gehören
        if uri not in self._texts:
            ext = path.suffix.lower()
            self.notify("textDocument/didOpen", {"textDocument": {
                "uri": uri, "languageId": LANGUAGE_ID.get(ext, ext.lstrip(".")), "version": ver, "text": text}})
        else:
            self.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": ver},
                                                   "contentChanges": [{"text": text}]})
        self._texts[uri] = text
        return uri, ver

    def melden(self, dateien) -> None:
        """Dem Server sagen, welche Dateien sich auf der Platte geändert haben. pyright merkt das nicht selbst: Nach einem
        `git checkout` oder einer Änderung im Editor meldete es Fehler, die keine waren (gesehen 28.12.2026)."""
        neu = []
        for rel in dateien:
            if lang_of(rel) != self.lang:
                continue
            p = (self.root / rel).resolve()
            try:
                st = p.stat()
                stand = (st.st_mtime_ns, st.st_size)
            except OSError:
                stand = None
            if rel in self._gemeldet and self._gemeldet[rel] == stand:
                continue
            if rel not in self._gemeldet and stand and max(st.st_mtime, st.st_ctime) < self._seit:
                self._gemeldet[rel] = stand
                continue
            art = 3 if stand is None else 2 if self._gemeldet.get(rel) else 1
            self._gemeldet[rel] = stand
            neu.append((rel, path_to_uri(p), art))
        if not neu:
            return
        for rel, uri, art in neu:
            if uri in self._texts:
                if art == 3:
                    self._texts.pop(uri)
                    self.notify("textDocument/didClose", {"textDocument": {"uri": uri}})
                else:
                    self.sync(rel)
        self.notify("workspace/didChangeWatchedFiles", {"changes": [{"uri": u, "type": a} for _r, u, a in neu]})
        # Meldungen zu den übrigen offenen Dateien können sich dadurch geändert haben: beim nächsten Mal neu anfordern
        with self._diag_cv:
            for uri in self._texts:
                self._texts[uri] = None

    def _rel(self, uri: str) -> str | None:
        try:
            p = uri_to_path(uri)
            if netzpfad(p, self.root):
                return None
            # Unter Windows vergleicht relative_to ohne Groß/Klein, lässt den Namen aber, wie er ist. Mit normcase hieß
            # „RoomView.tsx“ hier „roomview.tsx“ und passte zu keiner Datei des Projekts (gesehen 28.12.2026).
            return p.resolve().relative_to(self.root).as_posix()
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
        text = (self._texts.get(uri) or "").split("\n")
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
        if self.lang == "ts" and "typescript.tsserverRequest" in self.befehle():
            return self._ts_diagnosen(rel, text, timeout)
        # Manche Server (intelephense) nennen in ihren Meldungen keine Fassung. Ist die Antwort auf die vorige Fassung
        # noch unterwegs, gälte sie sonst für die neue: erst abwarten. Gesehen 25.12.2026: ein Tippfehler blieb unbemerkt.
        if self.lang == "php":
            self.wait_ready(timeout * 0.7)      # solange intelephense noch einliest, meldet es unbekannte Namen nicht
        key = uri_key(path_to_uri((self.root / rel).resolve()))
        with self._diag_cv:
            if (alt := self._diags.get(key)) and alt[1] is None and alt[0] <= self._gesendet.get(key, 0):
                self._diag_cv.wait_for(lambda: self._diags[key][0] > self._gesendet[key] or not self.alive, min(3.0, timeout / 3))
            start = self._diag_count
        # Nach dem Einlesen meldet intelephense dieselbe Fassung manchmal zweimal. Die zweite Meldung trifft dann erst nach
        # dem neuen Inhalt ein (gesehen 25.12.2026) – die Marke trennt beides.
        marke = self._marke() if alt and alt[1] is None and self.alive else None
        uri, ver = self.sync(rel, text)
        if marke:
            if marke[1][0].wait(min(3.0, timeout / 3)) and len(marke[1]) > 3:
                start = marke[1][3]
            with self._lock:
                self._pending.pop(marke[0], None)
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

    def befehle(self) -> list[str]:
        return ((self.capabilities or {}).get("executeCommandProvider") or {}).get("commands") or []

    def _ts_diagnosen(self, rel: str, text: str | None, timeout: float) -> list[dict] | None:
        """TypeScript direkt fragen statt auf Meldungen zu warten: Bleiben sie gleich, schickt der Server keine neuen. Bei
        fehlerfreiem Code lief so jedes Mal das Zeitlimit ab, und danach galt der Server als kaputt (gesehen 28.12.2026)."""
        self.sync(rel, text)
        datei, ende, out = str((self.root / rel).resolve()), time.monotonic() + timeout, []
        for frage in ("syntacticDiagnosticsSync", "semanticDiagnosticsSync"):
            antwort = self.request("workspace/executeCommand", {"command": "typescript.tsserverRequest", "arguments": [
                frage, {"file": datei}]}, max(1.0, ende - time.monotonic()))
            if not isinstance(antwort, dict) or not antwort.get("success"):
                return None
            for d in antwort.get("body") or []:
                von, bis = ({"line": d[k]["line"] - 1, "character": d[k]["offset"] - 1} for k in ("start", "end"))
                out.append({"range": {"start": von, "end": bis}, "code": d.get("code"), "message": d.get("text", ""),
                            "severity": {"error": 1, "warning": 2}.get(d.get("category"), 4)})
        return out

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
            subprocess.run([programmpfad.programm("taskkill"), "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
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
_ausgelassen: dict[tuple[str, str], str] = {}  # Server, die ohne Vertrauen nicht starten – "" = Hinweis schon gegeben
_reg_lock = threading.Lock()
_ERLAUBEN = {"cs": "dotnet build", "rs": "cargo check"}


def hinweise(root) -> list[str]:
    """Einmal je Projekt und Sitzung: Welcher installierte Sprachserver blieb aus, und wie erlaubt man ihn?"""
    r, out = str(Path(root).resolve()), []
    with _reg_lock:
        for (pfad, lang), name in _ausgelassen.items():
            if pfad != r or not name:
                continue
            _ausgelassen[(pfad, lang)] = ""
            wie = (sprache.t("den Befehl „{0}“ einmal mit „Immer erlauben“ bestätigen – oder „Alles ohne Nachfrage“", _ERLAUBEN[lang])
                   if lang in _ERLAUBEN else sprache.t("„Alles ohne Nachfrage“ wählen"))
            out.append(sprache.t("Der Sprachserver {0} bleibt für dieses Projekt aus, weil er Code aus dem Projekt "
                         "ausführen würde. Verwendungen sucht die App deshalb nur im Text. Erlauben: {1}.", name, wie))
    return out


def get(root, lang: str, trust_project: bool = False) -> LspClient | None:
    """Laufender Server für Projekt und Sprache – startet ihn beim ersten Bedarf. None = keiner da.
    trust_project: auch einen Server aus dem Projektordner (node_modules/.bin) starten."""
    if not enabled() or not lang:
        return None
    root = Path(root).resolve()
    key = (str(root), lang)
    cmd = find_server(lang, root, trust_project)
    optionen = startoptionen(lang, cmd, root, trust_project) if cmd else None
    if cmd and optionen is None:
        with _reg_lock:
            if lang not in MARKERS or any((root / m).exists() for m in MARKERS[lang]):
                _ausgelassen.setdefault(key, Path(cmd[0]).stem)
        cmd = None
    old = None
    with _reg_lock:
        c = _clients.get(key)
        if c and c.alive and c.cmd == cmd and c.vertraut == trust_project:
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
        c = LspClient(cmd, root, lang, optionen, trust_project)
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


def nachziehen(root, dateien: list[str]) -> None:
    """Laufenden Servern sagen, dass sich diese Dateien auf der Platte geändert haben (auch neue und gelöschte)."""
    root = Path(root).resolve()
    with _reg_lock:
        laufende = [c for (r, _lang), c in _clients.items() if r == str(root) and c.alive]
    for c in laufende:
        try:
            c.melden(dateien)
        except (LspError, OSError):
            continue


@contextlib.contextmanager
def ts_umbau(root, rel: str, text: str, trust_project: bool = False):
    """Fragt den TypeScript-Server nach Umbauten an `rel`. Liefert eine Funktion (Befehl, Angaben) → Antwort oder None,
    wenn kein Server da ist. Er rechnet nur, geschrieben wird nichts."""
    c = get(root, "ts", trust_project) if enabled() and lang_of(rel) == "ts" else None
    if c is None or "typescript.tsserverRequest" not in c.befehle():
        yield None
        return
    datei = str((c.root / rel).resolve())

    def frage(befehl: str, angaben: dict):
        try:
            antwort = c.request("workspace/executeCommand", {"command": "typescript.tsserverRequest", "arguments": [
                befehl, {"file": datei, **angaben}]}, QUERY_TIMEOUT)
        except (LspError, OSError):
            _failed(c)
            return None
        return antwort.get("body") if isinstance(antwort, dict) and antwort.get("success") else None
    try:
        c.sync(rel, text)
    except (LspError, OSError):
        yield None
        return
    try:
        einzuege = [len(m) for m in re.findall(r"^( +)[^\s*]", text, re.M)]
        breite = max(2, min(einzuege)) if einzuege else 4
        frage("configure", {"formatOptions": {"convertTabsToSpaces": not re.search(r"^\t", text, re.M), "newLineCharacter": "\n",
                                              "indentSize": breite, "tabSize": breite,
                                              "semicolons": "insert" if re.search(r";[ \t]*$", text, re.M) else "remove"}})
        yield frage
    finally:
        try:
            c.sync(rel)
        except (LspError, OSError):
            pass


def ts_aendern(texte: dict[str, str], root, aenderungen: list[dict]) -> dict[str, str]:
    """Antwort des TypeScript-Servers (Zeile/Stelle ab 1, UTF-16) auf Texte anwenden. Fehlende Texte gelten als leer."""
    wurzel, neu = Path(root).resolve(), {}
    for datei in aenderungen:
        rel = Path(datei["fileName"]).resolve().relative_to(wurzel).as_posix()
        text = texte.get(rel, "")
        zeilen = text.split("\n")
        anfang = [0]
        for z in zeilen:
            anfang.append(anfang[-1] + len(z) + 1)

        def pos(p: dict) -> int:
            if p["line"] > len(zeilen):
                return len(text)
            z = zeilen[p["line"] - 1].encode("utf-16-le")[:2 * (p["offset"] - 1)].decode("utf-16-le", "ignore")
            return anfang[p["line"] - 1] + len(z)
        stellen = [(pos(e["start"]), pos(e["end"]), k, e["newText"].replace("\r\n", "\n")) for k, e in enumerate(datei["textChanges"])]
        for a, b, _k, t in sorted(stellen, reverse=True):       # gleiche Stelle: in der Reihenfolge des Servers
            text = text[:a] + t + text[b:]
        neu[rel] = text
    return neu


_WOHER = re.compile(r"""\bfrom\s+["']([^"']+)["']|\brequire\(\s*["']([^"']+)["']|\bfrom\s+"([^"]+)"$|import ["']([^"']+)["']$""")


def import_vorschlag(root, rel: str, text: str, name: str, trust_project: bool = False) -> tuple[str | None, str]:
    """(Text mit dem fehlenden Import, Quelle), wenn der TypeScript-Server genau eine Quelle für den Namen kennt, sonst
    (None, ""). `text` ist der jetzige Inhalt der Datei."""
    if not enabled() or lang_of(rel) != "ts" or not (c := get(root, "ts", trust_project)):
        return None, ""
    zeilen = text.split("\n")
    stelle = next(((z, m.start()) for z, zeile in enumerate(zeilen)
                   for m in [re.search(rf"(?<![\w$.'\"/]){re.escape(name)}(?![\w$'\"])", zeile)]
                   if m and not zeile.lstrip().startswith(("//", "*", "/*"))), None)
    if stelle is None:
        return None, ""
    z, s = stelle
    bereich = {"start": {"line": z, "character": utf16_col(zeilen[z], s)},
               "end": {"line": z, "character": utf16_col(zeilen[z], s + len(name))}}
    try:
        uri, _ = c.sync(rel, text)
        antwort = c.request("textDocument/codeAction", {
            "textDocument": {"uri": uri}, "range": bereich,
            "context": {"only": ["quickfix"], "diagnostics": [
                {"range": bereich, "code": 2304, "source": "typescript", "severity": 1, "message": f"Cannot find name '{name}'."}]}},
            QUERY_TIMEOUT)
        c.sync(rel)
    except (LspError, OSError):
        _failed(c)
        return None, ""
    vorschlaege = []
    for a in antwort or []:
        argumente = ((a.get("command") or {}).get("arguments") or [{}]) if isinstance(a.get("command"), dict) else [{}]
        if ((argumente[0] or {}).get("action") or {}).get("fixName") == "import":
            vorschlaege.append(a)
    if len(vorschlaege) != 1:
        return None, ""
    titel = str(vorschlaege[0].get("title") or "")
    aenderungen = (vorschlaege[0].get("edit") or {}).get("documentChanges") or []
    if len(aenderungen) != 1 or uri_key((aenderungen[0].get("textDocument") or {}).get("uri", "")) != uri_key(uri):
        return None, ""
    anfang = [0]
    for zeile in zeilen:
        anfang.append(anfang[-1] + len(zeile) + 1)

    def pos(p: dict) -> int:
        if p["line"] >= len(zeilen):
            return len(text)
        zeile = zeilen[p["line"]].encode("utf-16-le")[:2 * p["character"]].decode("utf-16-le", "ignore")
        return min(anfang[p["line"]] + len(zeile), len(text))
    edits = sorted(((pos(e["range"]["start"]), pos(e["range"]["end"]), e.get("newText", "").replace("\r\n", "\n"))
                    for e in aenderungen[0].get("edits") or []), reverse=True)
    for a, b, neu in edits:
        text = text[:a] + neu + text[b:]
    woher = _WOHER.search(titel)
    return text, next((g for g in woher.groups() if g), "") if woher else titel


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
                trust_project: bool = False, vertraut: tuple[str, ...] = ()) -> tuple[list[str], list[tuple]]:
    """Typfehler in den geänderten Zeilen. changes: Pfad → (alt, neu). vertraut: Sprachen, deren Server hier auch ohne
    trust_project Code des Projekts ausführen dürfen. Liefert (benutzte Server,
    [(Pfad, Zeile, Code, Meldung)]). Nur Fehler (keine Warnungen), ohne „Paket nicht installiert“."""
    used: list[str] = []
    out: list[tuple] = []
    fremd = False                        # fehlten dem PHP-Server schon vor der Änderung Namen?
    # Alle Änderungen zuerst melden: Benutzt b.py eine neue Funktion aus a.py, darf die Reihenfolge der Dateien nichts ausmachen
    if len(changes) > 1:
        nachziehen(root, list(changes))
    for rel, (old, new) in changes.items():
        lang = lang_of(rel)
        if new is None or not lang or lang == "rs":            # rust-analyzer prüft erst beim Speichern (cargo)
            continue
        c = get(root, lang, trust_project or lang in vertraut)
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
        if lang == "php":
            fremd = fremd or any(PHP_UNBEKANNT.search(code) for code, _msg in left)
        for ln, code, msg in errors(diags):
            if left[(code, msg)]:
                left[(code, msg)] -= 1                       # gab es vorher schon – nicht Sache des Auftrags
                continue
            if changed is not None and ln not in changed:
                continue
            out.append((rel, ln, code, msg))
    # Kannte der Server schon im alten Code Namen nicht, fehlt ihm das Rahmenwerk (WooCommerce, Laravel ohne vendor …).
    # Weitere unbekannte Namen sagen dann nichts: Das Modell würde sonst Fehler „beheben“, die keine sind.
    return used, [x for x in out if not (fremd and PHP_UNBEKANNT.search(x[2]))]
