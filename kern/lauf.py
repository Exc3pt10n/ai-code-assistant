"""Sprint 21, I2 + I3: ein Auftrag ohne Zuschauer – für den Aufruf ohne Oberfläche und für geplante Aufträge.

Der Lauf bekommt einen eigenen Agenten und eine eigene Kopie der Einstellungen. Er schreibt weder Einstellungen noch
Messwerte und stört eine offene App nicht. Rückfragen kann niemand beantworten: Sie werden sofort abgelehnt und
stehen danach im Ergebnis. Standard ist nur lesen; Schreiben und Befehle muss der Aufrufer ausdrücklich erlauben.
Hochgeladen und committet wird hier nie etwas."""
from __future__ import annotations

import copy
import re
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from . import gitsicher, guard, protokoll, sprache, tools
from .agent import Agent, clean_text
from .config import DEFAULTS, Settings, data_dir
from .project import Project
from .tools import ToolResult

# Diese git-Befehle lesen nur; alle anderen (commit, switch, push, stash …) sind ohne Nutzer nicht erlaubt.
GIT_READ = {"status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse", "rev-list", "describe",
            "shortlog", "cat-file", "check-ignore", "merge-base", "version", "help", "init"}
_GIT = re.compile(r"(?:^|[\s;&|(\"'`\\/])git(?:\.exe)?[\"']?((?:\s+(?:-C|-c|--git-dir|--work-tree)[\s=]+(?:\"[^\"]*\"|\S+)"
                  r"|\s+--?[\w-]+(?:=\S+)?)*)\s+([a-z][a-z-]*)", re.I)
_GH = re.compile(r"(?:^|[;&|(\"'`]\s*|\s(?:-c|/c)\s+[\"']?)gh(?:\.exe)?\s+[a-z]", re.I)
_NETZ = ("https://", "http://", "ssh://", "git://", "git@")
_ABGELEHNT = ("abgelehnt", "gesperrt", "Nur Antwort gewünscht")


def git_schreibt(command: str) -> str | None:
    """Verändert der Befehl den Git-Stand oder GitHub? Dann der Name des Befehls, sonst None."""
    roh = command or ""
    glatt = guard.normal(roh)
    for text in (roh, glatt, re.sub(r"[\"']", "", glatt)):    # auch „"git" push“ und „git "push"“
        for m in _GIT.finditer(text):
            if m.group(2).lower() not in GIT_READ:
                return f"git {m.group(2).lower()}"
        if _GH.search(text):
            return "gh"
    return None


def _keine_uploads() -> Path:
    """Ordner mit einem git-Hook, der jedes „git push“ abbricht – auch aus Skripten und mit eigener Push-Adresse."""
    d = data_dir() / "kein-hochladen"
    f = d / "pre-push"
    text = "#!/bin/sh\necho 'git push ist in Auftraegen ohne Zuschauer gesperrt' >&2\nexit 1\n"
    if not f.is_file() or f.read_text(encoding="utf-8") != text:
        d.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
    f.chmod(0o755)
    return d


def _push_adressen(root: Path) -> list[tuple[str, str]]:
    """Eigene Push-Adressen in den git-Einstellungen: An ihnen ginge die Sperre `pushInsteadOf` vorbei."""
    try:
        r = gitsicher.run(["config", "-z", "--get-regexp", r"^(remote\..*\.pushurl|url\..*\.pushinsteadof)$"], root, text=True,
                          timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    if r.gesperrt and not sprache.beginnt(r.stderr, gitsicher.KEIN_PROJEKT):       # Einstellungen nicht vertraut: vorsichtshalber ohne Anmeldung
        return [("gesperrt", "")]
    return [(k, v) for k, _, v in (e.partition("\n") for e in r.stdout.split("\0")) if v]


class LaufSettings(Settings):
    """Einstellungen nur für diesen Lauf: werden gelesen (oder kopiert), aber nie gespeichert."""

    def __init__(self, values: dict | None = None, path: Path | None = None):
        if values is None:
            super().__init__(path)
            return
        self.path = path or Path("nicht-gespeichert")
        self._lock = threading.Lock()
        self.values = {**DEFAULTS, **copy.deepcopy(dict(values))}
        self.notices = []

    def _save(self):
        pass

    def _keep_broken(self):
        self.notices.append(sprache.t("Die Einstellungen ließen sich nicht lesen; es gelten die Standardwerte."))


def einstellen(st: LaufSettings, schreiben: bool, befehle: bool, schutz: bool = True) -> LaufSettings:
    """Rechte dieses Laufs festlegen. Zugangsdaten bekommt der Lauf gar nicht erst."""
    aendern = schreiben or befehle
    st.values.update(unattended=True, no_checkpoint=True, github_token="", web_ollama_key="", chat_project=True, lauf=True, keine_befehle=not befehle,
                     work_mode="code" if aendern else "chat",
                     permission_mode="alles" if schreiben and befehle else "dateien" if schreiben else "fragen")
    if befehle:                           # Windows: Befehle dürfen nur in dieser Kopie schreiben (sonst ohne Wirkung)
        st.values["sandbox"] = schutz
    if not befehle:                       # Prüfskripte, Linter und Sprachserver starten Programme
        st.values.update(selftest=False, lint=False, language_server=False)
    return st


@contextmanager
def projekt(root: Path):
    """Projekt mit eigenem Zwischenspeicher öffnen – der einer offenen App bleibt unberührt."""
    cache = tempfile.mkdtemp(prefix="aica-lauf-")
    try:
        proj = Project(str(root))
        proj.cache_dir = Path(cache)
        proj.refresh()
        yield proj
    finally:
        from . import sprachserver
        sprachserver.close_root(root)
        shutil.rmtree(cache, ignore_errors=True)


class Lauf:
    """Ein Auftrag von Anfang bis Ende. `ausfuehren` blockiert, `stoppen` darf aus einem anderen Thread kommen."""

    def __init__(self, project: Project, backend, st: LaufSettings, emit: Callable[[dict], None] | None = None,
                 schreiben: bool = False, befehle: bool = False, schutz: bool = True, log_dir: Path | None = None):
        self.project, self.st = project, einstellen(st, schreiben, befehle, schutz)
        self.schreiben, self.befehle = schreiben, befehle
        self._weiter = emit or (lambda ev: None)
        self.events: list[dict] = []
        self.abgelehnt: list[dict] = []
        self._labels: dict[str, str] = {}
        self.zeit_um = False
        self._halt = threading.Event()
        self.agent = Agent(project, backend, self.st, self._emit)
        self.agent.write_logs, self.agent.log_dir = log_dir is not None, log_dir     # Messwerte des Nutzers nicht vermischen
        tb = self.agent.toolbox
        tb.ask = self._frage
        self._permit, self._env = tb._permit_command, tb._command_env
        tb._permit_command, tb._command_env = self._befehl, self._umgebung
        if not befehle:                                    # auch freigegebene „Befehle nach Änderungen“ sind Befehle
            self.agent._after_change = lambda tid, c, r: r

    # ---------- Rechte ----------
    def _frage(self, kind: str, detail: dict) -> str:
        if kind == "edit" and self.schreiben:
            return "ja"
        if kind == "command" and self.befehle and not detail.get("reason"):
            return "ja"
        if kind == "sandbox" and "geht in diesem Projekt nicht" not in str(detail.get("reason")):    # das meldet schon der Schritt
            e = {"schritt": sprache.t("Führe aus: {0}", detail.get('command')), "grund": sprache.t("Schreibschutz: {0}", detail.get('reason'))}
            if e not in self.abgelehnt:
                self.abgelehnt.append(e)
        return "nein"

    def _befehl(self, command: str):
        was = git_schreibt(str(command))
        if was and self.befehle:
            return command, command, ToolResult(
                f"Not run: `{was}` changes git history, branches or GitHub, and no user is available to approve it. "
                "Leave commits and branches alone and continue with the task.",
                sprache.t("abgelehnt (niemand da): {0} verändert den Git-Stand", was), ok=False)
        if self.befehle and (refused := self._nach_draussen(str(command))):
            return command, command, refused
        return self._permit(command)

    def _nach_draussen(self, command: str) -> ToolResult | None:
        """Umleitungen aus dem Projekt heraus und bekannte Hochlade-Programme: niemand da, der das erlauben könnte."""
        root = self.project.root
        command = tools.adapt_command(command, root)
        netz = guard.laedt_hoch(command)
        if netz:
            return ToolResult(f"Not run: `{netz}` would send data to another computer, and no user is available to approve it. "
                              "Continue without uploading anything.",
                              sprache.t("abgelehnt (niemand da): {0} würde etwas hochladen", netz), ok=False)
        if tools.inline_script(command):                   # läuft ohne Konsole: > ist dort nur ein Vergleich
            return None
        quelle = self.st.get("projekt_quelle")             # der echte Projektordner, falls das hier eine Kopie ist
        ziel = guard.schreibt_aussen(command, root, (tempfile.gettempdir(),), Path(quelle) if quelle else None)
        if ziel:
            return ToolResult(f"Not run: this would write outside the project folder ({ziel}), and no user is available to "
                              "approve it. Write files only inside the project folder or the temp folder.",
                              sprache.t("abgelehnt (niemand da): schreibt außerhalb des Projektordners ({0})", ziel[:120]), ok=False)
        return None

    def _umgebung(self, command: str = "", anmelden: bool = False) -> dict:
        """Zweites Netz gegen Hochladen aus Skripten heraus: git push ins Netz läuft ins Leere, gh ist nicht angemeldet.
        Den Schlüssel der App bekommt hier kein Befehl."""
        env = self._env(command)
        for k in ("GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(k, None)
        n = int(env.get("GIT_CONFIG_COUNT") or 0)
        paare = [("url.gesperrt://.pushInsteadOf", p) for p in _NETZ]
        paare += [("core.hooksPath", _keine_uploads().as_posix())]
        eigene = _push_adressen(self.project.root)
        if eigene:                                         # nur dann: Sonst fehlte der Zugang zu privaten Paketen
            # Eine eigene Adresse zum Hochladen (pushurl) übergeht pushInsteadOf: genau diese auch sperren
            paare += [("url.gesperrt://.insteadOf", v) for k, v in eigene if k.lower().endswith(".pushurl")]
            paare += [("credential.helper", ""), ("core.askPass", "")]
            env.update(GIT_ASKPASS="", SSH_ASKPASS="")
        for k, v in paare:
            env[f"GIT_CONFIG_KEY_{n}"], env[f"GIT_CONFIG_VALUE_{n}"] = k, v
            n += 1
        env.update(GIT_CONFIG_COUNT=str(n), GIT_TERMINAL_PROMPT="0")
        return env

    # ---------- Ablauf ----------
    def _emit(self, ev: dict):
        self.events.append(ev)
        t = ev.get("type")
        if t == "step_start":
            self._labels[ev.get("step")] = str(ev.get("label") or ev.get("tool") or "")
        elif t == "step_end" and not ev.get("ok") and sprache.beginnt(ev.get("summary"), *_ABGELEHNT):
            e = {"schritt": self._labels.get(ev.get("step"), ""), "grund": str(ev["summary"])}
            if e not in self.abgelehnt:
                self.abgelehnt.append(e)
        self._weiter(ev)

    def stoppen(self):
        self._halt.set()
        self.agent.stop()

    def ausfuehren(self, text: str, zeitgrenze: float | None = None) -> dict:
        fertig = threading.Event()
        t0 = time.monotonic()

        def waechter():
            while not fertig.wait(0.2):
                if zeitgrenze and time.monotonic() - t0 > zeitgrenze:
                    self.zeit_um = True
                if self.zeit_um or self._halt.is_set():
                    self.agent.stop()            # wiederholt: run_turn setzt das Stopp-Zeichen am Anfang zurück
        threading.Thread(target=waechter, daemon=True, name="lauf-waechter").start()
        try:
            self.agent.run_turn(text)
        finally:
            fertig.set()
        return self.ergebnis(time.monotonic() - t0)

    def ergebnis(self, sekunden: float = 0.0) -> dict:
        ag = self.agent
        ende = next((e for e in reversed(self.events) if e.get("type") == "turn_end"), {})
        res, stats = ende.get("result") or {}, ende.get("stats") or {}
        antwort = next((t for m in reversed(ag.history) if m.get("role") == "assistant"
                        and (t := clean_text(m.get("content") if isinstance(m.get("content"), str) else ""))), "")
        dateien = [{"path": f.get("path"), "added": f.get("added", 0), "removed": f.get("removed", 0)}
                   for e in self.events if e.get("type") == "changes" for f in e.get("files") or []
                   if isinstance(f, dict)]
        fehler = ende.get("error")
        if self.zeit_um:
            status, fehler = "zeitgrenze", sprache.t("Zeitgrenze erreicht")
        elif self._halt.is_set() or ende.get("stopped"):
            status = "abgebrochen"
        elif fehler:
            status = "fehler"
        elif getattr(ag, "_hit_limit", False) or getattr(ag, "_circle_stop", False) \
                or (getattr(ag, "_stalled", False) and not dateien):
            status = "unvollstaendig"
        elif res.get("ok") is False:
            status = "pruefung_rot"
        else:
            status = "fertig"
        r = protokoll.redact
        return {"status": status, "ok": status == "fertig", "antwort": r(antwort), "fehler": r(fehler) if fehler else None,
                "dateien": dateien, "pruefung": {"art": res.get("check"), "ok": res.get("ok")},
                "abgelehnt": [{k: r(v) for k, v in a.items()} for a in self.abgelehnt],
                "rueckfragen": [r(str(e.get("question"))) for e in self.events
                                if e.get("type") == "choices" and e.get("question")],
                "hinweise": [r(str(e["text"])) for e in self.events if e.get("type") == "notice" and e.get("text")],
                "modell": self.st["model"], "schritte": stats.get("model_calls") or 0,
                "token": (stats.get("prompt_tokens") or 0) + (stats.get("completion_tokens") or 0),
                "sekunden": round(sekunden, 1)}
