"""Programme im Hintergrund starten und beobachten (Sprint 8, A2).

Für alles, was nicht von selbst endet: Fenster-Programme, Webserver, Fehler, die erst beim Bedienen auftreten.
Das Modell startet ein Programm mit start_program, liest die Ausgabe mit read_output und beendet es mit
stop_program. Die Ausgabe (stdout + stderr) landet in einem begrenzten Ringpuffer. Stürzt ein Programm ab
(Exit-Code ≠ 0 oder Traceback in der Ausgabe), bekommt das Modell beim nächsten Schritt einen Hinweis.

Höchstens MAX_PROGRAMS gleichzeitig. Im App-Fenster läuft ein Programm nach dem Auftrag weiter, bis der Nutzer oder das Modell
es beendet (gesehen 01.01.2027: „Läuft auf http://127.0.0.1:4080“ stand in der Antwort, der Server war da schon weg). Nach
einem Abbruch oder Fehler, in der Warteschlange und mit Schreibschutz endet es mit dem Auftrag, beim Beenden der App immer
(der ganze Prozessbaum: unter Windows taskkill /T, sonst die Prozessgruppe).
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import threading
import time
import uuid
import weakref
from collections import deque
from typing import Callable

from . import sprache
from .programmpfad import programm
from .project import NO_WINDOW

MAX_PROGRAMS = 3
MAX_LINES = 200
MAX_BYTES = 32_000
MAX_LINE = 2000                # sehr lange Zeilen kürzen (z. B. minifizierte Ausgabe)
START_WAIT = 1.5               # so lange wartet start_program auf erste Ausgabe
UI_INTERVAL = 0.5              # Ausgabe höchstens so oft an die Oberfläche

# Absturz-Spuren in der Ausgabe – auch wenn das Programm weiterläuft (z. B. Fehler im Klick-Handler)
CRASH_START = re.compile(
    r"^(Traceback \(most recent call last\)|Exception in thread|Exception in Tkinter callback|Uncaught\b|"
    r"Unhandled exception|UnhandledPromiseRejection|panic:|Fatal error:|Segmentation fault)")
JS_ERROR = re.compile(r"^\S*(Error|Exception)\b")
JS_AT = re.compile(r"^\s+at .+[:(]\d+")

# Adresse, unter der ein Programm seine Seite anbietet („Läuft auf http://127.0.0.1:4080“), nur auf diesem PC
_ADRESSE = re.compile(r"\bhttps?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\])(?::\d{1,5})?(?![\w@:-]|\.\w)(?:/[^\s\"'<>()\[\]]*)?", re.I)
_FARBE = re.compile(r"\x1b\[[0-9;]*m")


def adresse(zeile: str) -> str:
    """Erste Adresse auf diesem PC in einer Ausgabezeile, so wie der Browser sie öffnen kann."""
    m = _ADRESSE.search(_FARBE.sub("", zeile))
    return re.sub(r"//(?:0\.0\.0\.0|\[::\])", "//127.0.0.1", m[0]).rstrip(".,;") if m else ""


_ALL: "weakref.WeakSet[ProgramManager]" = weakref.WeakSet()


def stop_everything():
    """Beim Beenden der App: alle Programme aller Aufträge beenden."""
    for m in list(_ALL):
        try:
            m.stop_all()
        except Exception:  # noqa: BLE001 – beim Beenden nichts mehr melden
            pass
    from . import linux                    # lädt selbst dieses Modul
    linux.alle_weg()                       # atexit reicht nicht: Die App endet mit os._exit, der Container lief dann bis zu 15 Minuten weiter


def _manager() -> list["ProgramManager"]:
    return [m for m in list(_ALL) if isinstance(m, ProgramManager)]        # Browserfenster melden sich dort auch an


def laufende() -> list[dict]:
    """Alle laufenden Programme der App, auch aus anderen Unterhaltungen und Projekten."""
    return [{**p.info(), "projekt": p.projekt} for m in _manager()
            for p in sorted(m.running(), key=lambda p: p.id) if m.bleibt or not p.neu]


def beenden(key: str) -> bool:
    """„Beenden“ in der Oberfläche: Das Programm kann zu einer anderen Unterhaltung gehören."""
    for m in _manager():
        for p in list(m.programs.values()):
            if p.key == key:
                return m.stop(p.id, "user") is not None
    return False


def adresse_von(key: str) -> str:
    return next((p.adresse for m in _manager() for p in m.running() if p.key == key), "")


def helfer_beenden() -> threading.Thread:
    """Beim Beenden der App: MCP- und Sprachserver im Hintergrund beenden. Sie melden sich bei atexit ab, das läuft bei os._exit aber
    nicht, und ein Server, der das Ende der Eingabe überhört, bliebe übrig."""
    from . import mcp, sprachserver

    def tun():
        zwei = [threading.Thread(target=f, daemon=True) for f in (mcp.MANAGER.stop_all, sprachserver.close_all)]
        for t in zwei:
            t.start()
        for t in zwei:
            t.join()
    th = threading.Thread(target=tun, daemon=True)
    th.start()
    return th


def entziffern(roh: bytes, tabelle: str = "oem" if os.name == "nt" else "") -> str:
    """Ausgabe eines Befehls als Text. Programme schreiben meist UTF-8, cmd.exe selbst aber in der Zeichentabelle der Konsole:
    Aus „übernommen“ wurde „�bernommen“ (gesehen 28.12.2026). Entschieden wird je Zeile, beides kann gemischt vorkommen."""
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if not tabelle:
        return roh.decode("utf-8", "replace")

    def zeile(z: bytes) -> str:
        try:
            return z.decode("utf-8")
        except UnicodeDecodeError:              # mit gültigen UTF-8-Zeichen daneben ist nur eines abgeschnitten
            return z.decode("utf-8" if re.search(rb"[\xc3-\xf4][\x80-\xbf]", z) else tabelle, "replace")
    return "\n".join(map(zeile, roh.split(b"\n")))


class Ausgabe:
    """Ausgabe eines Befehls laufend mitlesen. Als ein Stück gelesen ging alles verloren, wenn ein Kindprozess
    weiterlief (Build-Server) – und eine endlose Ausgabe füllte den Speicher. Anfang und Ende bleiben erhalten."""
    ANFANG, ENDE = 1_000_000, 3_000_000

    def __init__(self, stream):
        self.stream, self.kopf, self.rest, self.weg = stream, bytearray(), bytearray(), 0
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._lesen, daemon=True)
        self.thread.start()

    def _lesen(self):
        try:
            while teil := self.stream.read1(65536):
                with self.lock:
                    platz = self.ANFANG - len(self.kopf)
                    if platz > 0:
                        self.kopf += teil[:platz]
                        teil = teil[platz:]
                    self.rest += teil
                    if len(self.rest) > 2 * self.ENDE:
                        self.weg += len(self.rest) - self.ENDE
                        del self.rest[:-self.ENDE]
        except (OSError, ValueError):
            pass

    def fertig(self, warten: float = 5) -> bytes:
        self.thread.join(warten)
        with self.lock:
            mitte = sprache.t("\n[… {0} Bytes ausgelassen …]\n", self.weg).encode() if self.weg else b""
            return bytes(self.kopf) + mitte + bytes(self.rest)


def kill_tree(proc: subprocess.Popen):
    """Prozess samt Kindprozessen beenden (Webserver starten oft Unterprozesse)."""
    if hasattr(proc, "beendet_baum"):            # I1: abgeschotteter Prozess, auch wenn der Elternprozess schon weg ist
        proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        return
    if proc.poll() is not None and os.name != "nt":
        try:                       # Elternprozess schon weg, Kinder der Gruppe evtl. nicht
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
        return
    try:
        if os.name == "nt":
            subprocess.run([programm("taskkill"), "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=NO_WINDOW, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


class Program:
    def __init__(self, pid: int, command: str, proc: subprocess.Popen):
        self.id = pid
        self.key = uuid.uuid4().hex[:12]       # eindeutig in der ganzen App, die Nummer gilt nur im Projekt
        self.turn = ""                         # Auftrag, der es gestartet hat
        self.neu = True                        # im laufenden Auftrag gestartet
        self.geschuetzt = False                # läuft mit Schreibschutz, der nur während des Auftrags gilt
        self.projekt = ""
        self.nutzer = False                    # vom Nutzer per Schaltfläche gestartet, gehört zu keinem Auftrag
        self.adresse = ""                      # Seite des Programms, sobald es sie nennt
        self.command = command
        self.proc = proc
        self.started = time.time()
        self.lines: deque[tuple[int, str]] = deque()
        self.bytes = 0
        self.seq = 0               # Nummer der letzten Zeile (zählt weiter, auch wenn alte Zeilen herausfallen)
        self.dropped = 0
        self.stopped_by: str | None = None     # "model", "user", "app"
        self.crash_seq = 0         # Zeile, an der zuletzt ein Absturz erkannt wurde
        self.seen_seq = 0          # bis hierher hat das Modell die Ausgabe gesehen
        self.alerted_seq = 0       # bis hierher wurde das Modell schon auf einen Absturz hingewiesen
        self.exit_alerted = False  # Ende mit Fehler-Code schon gemeldet?
        self.prev = ""
        self.eingaben_ok = False   # Nutzer hat Eingaben an dieses Programm erlaubt
        self.ort: dict | None = None    # offene Konsole: Ordner nach „cd“ (für guard.check)
        self.lock = threading.Lock()
        self.done = threading.Event()   # Lesen beendet (Programm zu Ende)

    # ---- Ausgabe ----
    def _add(self, line: str):
        if len(line) > MAX_LINE:
            line = line[:MAX_LINE] + " …"
        with self.lock:
            self.seq += 1
            self.lines.append((self.seq, line))
            self.bytes += len(line) + 1
            while self.lines and (len(self.lines) > MAX_LINES or self.bytes > MAX_BYTES):
                _, old = self.lines.popleft()
                self.bytes -= len(old) + 1
                self.dropped += 1
            if CRASH_START.match(line):
                self.crash_seq = self.seq
            elif JS_AT.match(line) and JS_ERROR.match(self.prev) and self.crash_seq < self.seq - 1:
                self.crash_seq = self.seq - 1          # JavaScript: „TypeError: …“ gefolgt von „    at …“
            self.prev = line
            self.adresse = self.adresse or adresse(line)

    def since(self, seq: int) -> list[tuple[int, str]]:
        with self.lock:
            return [(s, t) for s, t in self.lines if s > seq]

    def tail(self, n: int = 30) -> str:
        with self.lock:
            return "\n".join(t for _, t in list(self.lines)[-n:])

    # ---- Zustand ----
    @property
    def code(self) -> int | None:
        return self.proc.poll()

    @property
    def running(self) -> bool:
        return self.proc.poll() is None

    def state_text(self) -> str:
        code = self.code
        if code is None:
            return f"running for {time.time() - self.started:.0f}s"
        if self.stopped_by == "user":
            return "stopped by the user"
        if self.stopped_by:
            return "stopped"
        return f"exited with code {code}"

    def crashed(self) -> bool:
        code = self.code
        return bool(self.crash_seq) or (code not in (None, 0) and not self.stopped_by)

    def info(self) -> dict:
        code = self.code
        return {"id": self.id, "key": self.key, "turn": self.turn, "command": self.command, "running": code is None, "code": code,
                "stopped_by": self.stopped_by, "crashed": self.crashed(), "adresse": self.adresse}


class ProgramManager:
    """Laufende Programme eines Agenten. Im App-Fenster teilen sich alle Unterhaltungen eines Projekts einen."""

    def __init__(self, on_event: Callable[[dict], None] | None = None):
        self.programs: dict[int, Program] = {}
        self.next_id = 1
        self.on_event = on_event or (lambda ev: None)
        self.verbergen = lambda text: text        # Zugangsschlüssel in der Ausgabe unkenntlich machen
        self.lock = threading.Lock()
        self.turn = ""                            # laufender Auftrag
        self.bleibt = False                       # Programme laufen nach dem Auftrag weiter (nur im App-Fenster)
        self.on_liste: Callable[[], None] = lambda: None     # ein Programm kam dazu oder endete
        _ALL.add(self)

    def _emit(self, ev: dict):
        try:
            self.on_event(ev)
        except Exception:  # noqa: BLE001 – Oberfläche darf das Programm nicht stören
            pass

    def _liste(self):
        try:
            self.on_liste()
        except Exception:  # noqa: BLE001
            pass

    def beginnen(self, turn: str):
        """Neuer Auftrag: Was noch läuft, stammt aus früheren."""
        self.turn = turn
        for p in self.programs.values():
            p.neu = False

    def neue(self) -> list[Program]:
        """Programme des laufenden Auftrags, auch schon beendete."""
        return [p for p in self.programs.values() if p.neu]

    def auftrag_ende(self, behalten: bool) -> list[Program]:
        """Beendete vergessen. Neue laufen nur mit behalten weiter, ältere immer → die neuen, die weiterlaufen."""
        for pid, p in list(self.programs.items()):
            if not p.running or (p.neu and (not behalten or p.geschuetzt)):
                self.stop(pid, "app")
                self.programs.pop(pid, None)
        if not self.programs:
            self.next_id = 1
        return self.neue()

    def running(self) -> list[Program]:
        return [p for p in self.programs.values() if p.running]

    def get(self, pid) -> Program | None:
        try:
            return self.programs.get(int(pid))
        except (TypeError, ValueError):
            return None

    def start(self, command: str, argv: list[str] | None, cwd, env: dict, schutz=None, nutzer: bool = False) -> Program:
        with self.lock:
            if len(self.running()) >= MAX_PROGRAMS:
                raise ValueError(f"already {MAX_PROGRAMS} programs running – stop one with stop_program first: "
                                 + ", ".join(f"{p.id} ({p.command})" for p in self.running()))
            kw = {}
            if os.name == "nt":
                kw["creationflags"] = NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                kw["start_new_session"] = True
            if schutz:                                  # I1: Schreibschutz außerhalb des Projekts
                try:
                    proc = schutz.starten(argv or command, env=schutz.umgebung(env), cwd=cwd, stdin=subprocess.PIPE)
                except (RuntimeError, OSError) as e:
                    raise ValueError(f"could not start with write protection: {e}") from None
            else:
                proc = subprocess.Popen(argv or command, shell=argv is None, cwd=str(cwd), stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, stdin=subprocess.PIPE, env=env, **kw)
            prog = Program(self.next_id, command, proc)
            prog.turn, prog.geschuetzt, prog.projekt = self.turn, bool(schutz), os.path.basename(str(cwd))
            if nutzer:
                prog.turn, prog.neu, prog.nutzer = "", False, True
            self.next_id += 1
            self.programs[prog.id] = prog
        threading.Thread(target=self._reader, args=(prog,), daemon=True).start()
        threading.Thread(target=self._watch, args=(prog,), daemon=True).start()
        if not nutzer:
            self._emit({"type": "program", **prog.info(), "output": ""})
        self._liste()
        return prog

    def _reader(self, prog: Program):
        partial = b""
        try:
            while True:
                chunk = prog.proc.stdout.read1(4096) if hasattr(prog.proc.stdout, "read1") else \
                    prog.proc.stdout.readline()
                if not chunk:
                    break
                partial += chunk
                *lines, partial = partial.split(b"\n")
                ohne = not prog.adresse
                for ln in lines:
                    prog._add(self.verbergen(entziffern(ln.rstrip(b"\r"))))
                if ohne and prog.adresse:
                    self._liste()
                if len(partial) > MAX_LINE * 4:          # Fortschrittsbalken ohne Zeilenende
                    prog._add(self.verbergen(entziffern(partial)))
                    partial = b""
        except (OSError, ValueError):
            pass
        if partial.strip():
            prog._add(self.verbergen(entziffern(partial.rstrip(b"\r"))))
        prog.done.set()

    def _watch(self, prog: Program):
        """Ausgabe gebündelt an die Oberfläche; am Ende Zustand melden."""
        last = 0
        while True:
            finished = prog.done.wait(UI_INTERVAL)
            new = prog.since(last)
            if new and not prog.nutzer:
                last = new[-1][0]
                self._emit({"type": "program_output", "id": prog.id, "turn": prog.turn, "text": "\n".join(t for _, t in new)})
            if finished:
                break
        try:
            prog.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        if not prog.nutzer:
            self._emit({"type": "program", **prog.info()})
        self._liste()

    def wait_output(self, prog: Program, since: int, seconds: float):
        """Kurz warten, bis neue Ausgabe da ist oder das Programm endet."""
        end = time.time() + max(0.0, seconds)
        while time.time() < end and prog.running and prog.seq <= since:
            time.sleep(0.1)
        if not prog.running:
            prog.done.wait(2)                         # Rest der Ausgabe noch einlesen

    def read(self, prog: Program, since: int | None = None) -> str:
        start = prog.seen_seq if since is None else max(0, int(since))
        lines = prog.since(start)
        dropped = (lines[0][0] - start - 1) if lines else 0
        if lines:
            prog.seen_seq = max(prog.seen_seq, lines[-1][0])
        if prog.crash_seq and prog.crash_seq <= prog.seen_seq:
            prog.alerted_seq = max(prog.alerted_seq, prog.crash_seq)    # Absturz hat das Modell selbst gesehen
        if not prog.running and prog.seen_seq >= prog.seq:
            prog.exit_alerted = True
        head = f"[program {prog.id}: {prog.command} – {prog.state_text()}; output lines {start + 1}–{prog.seq}]"
        if dropped > 0:
            head += f"\n[{dropped} older lines were dropped; only the last {MAX_LINES} lines are kept]"
        body = "\n".join(t for _, t in lines) if lines else "(no new output)"
        return f"{head}\n{body}\n[next: read_output with since={prog.seq}]"

    def send(self, prog: Program, text: str):
        if not prog.running:
            raise ValueError(f"program {prog.id} is not running ({prog.state_text()})")
        data = (text if text.endswith("\n") else text + "\n").encode("utf-8")
        try:
            prog.proc.stdin.write(data)
            prog.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise ValueError(f"could not send input: {e}") from None

    def stop(self, pid, by: str = "model") -> Program | None:
        prog = self.get(pid)
        if not prog:
            return None
        if prog.running:
            prog.stopped_by = by
            kill_tree(prog.proc)
        else:
            kill_tree(prog.proc)                       # Kinder aufräumen, falls noch welche leben
        prog.done.wait(3)
        return prog

    def stop_all(self, by: str = "app", nur_neue: bool = False):
        for prog in self.neue() if nur_neue else list(self.programs.values()):
            if prog.running:
                self.stop(prog.id, by)
            else:
                kill_tree(prog.proc)

    def clear(self):
        """Alles beenden und vergessen (Nummern beginnen wieder bei 1)."""
        self.stop_all()
        self.programs.clear()
        self.next_id = 1

    def alerts(self) -> list[str]:
        """Absturz-Hinweise für das Modell, die es noch nicht gesehen hat (je Absturz einmal)."""
        out = []
        for prog in self.programs.values():
            if prog.stopped_by or prog.nutzer:
                continue
            code = prog.code
            new_crash = prog.crash_seq > prog.alerted_seq
            bad_exit = code not in (None, 0) and not prog.exit_alerted
            if not (new_crash or bad_exit):
                continue
            if code is not None:
                prog.done.wait(2)                      # Rest der Ausgabe noch einlesen
            prog.alerted_seq = prog.seq
            prog.exit_alerted = code is not None
            what = (f"exited with code {code}" if code not in (None, 0) else
                    "printed an error and is still running" if code is None else "printed an error and exited")
            out.append(f"[Note from AI Code Assistant: program {prog.id} ({prog.command}) {what}. "
                       f"Last output lines:\n{prog.tail(25)}\n]")
        return out
