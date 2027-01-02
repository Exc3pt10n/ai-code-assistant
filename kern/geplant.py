"""Sprint 21, I2: geplante Aufträge – zum Beispiel jede Nacht Tests und Prüfung, solange die App läuft.

Zwei Arten:
* „lesen“: Das Modell liest den Projektordner und antwortet. Keine Änderungen, keine Befehle.
* „zweig“: Das Modell darf Dateien ändern und Befehle ausführen, aber nur in einer getrennten Kopie (git worktree im
  Datenordner) auf einem neuen Zweig `ai/geplant-…`. Der Projektordner mit offenen Änderungen bleibt unberührt, der
  Hauptzweig auch. Hochgeladen wird nie etwas; ohne Änderungen verschwindet der Zweig wieder.

Nachtschicht (Sprint 24): Ein Auftrag mit „zweig“ darf mehrere Versuche haben. Jeder beginnt frisch beim selben Commit; der
erste gelungene beendet die Reihe (siehe _gut), sonst bleibt der am weitesten gekommene. Die Zweige der übrigen werden gelöscht, ihre
Chats bleiben. „einmal“ läuft in einem Zeitfenster und wird nach einem Absturz darin fortgesetzt.

Es läuft immer nur ein Auftrag. Ist die App beschäftigt, wartet der geplante; verpasste Zeiten werden einmal nachgeholt.
Uhrzeiten gelten in Ortszeit, „alle x Stunden“ zählt vergangene Stunden – beides übersteht die Zeitumstellung."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import beweis, gitchat, herkunft, protokoll, sessions, sprache, wach, warteschlange, zweig, zweigname
from .config import broad_folder, data_dir, ersetzen, is_free_dir
from .gitchat import GitError, git
from .github import entmerken, nie_hochladen
from .lauf import Lauf, LaufSettings, projekt

ERST_NACH = 60               # Sekunden nach dem Start der App: erst einmal in Ruhe ankommen
TAKT = 20                    # so oft wird nachgesehen
MAX_DAUER = 2 * 3600         # länger dauert ein Versuch nie
MAX_VERSUCHE = 3
MIN_REST = 10 * 60           # so viel Zeit muss vor dem Ende bleiben, sonst beginnt kein Versuch mehr
MAX_NEUSTARTS = 2
MAX_AUFTRAEGE = 50
PAKETE = ("node_modules", "vendor", ".venv", "venv")     # von Git ignoriert, aber für Tests nötig: in die Kopie mitnehmen
PAKETE_MAX = 1_500_000_000
ZWEIG = zweig.PREFIX + "geplant-"
STATUS = {"fertig": "fertig", "fehler": "Fehler", "abgebrochen": "gestoppt", "zeitgrenze": "Zeitgrenze erreicht",
          "unvollstaendig": "nicht fertig geworden", "pruefung_rot": "Prüfung nicht bestanden", "läuft": "läuft"}


# ---------------------------------------------------------------- Zeitplan
def _am(tag: date, uhr: str) -> float:
    """Zeitpunkt in Ortszeit. Gibt es die Uhrzeit wegen der Umstellung nicht, gilt eine Stunde später; gibt es sie
    zweimal, zählt die erste – so läuft ein täglicher Auftrag auch an diesen Tagen genau einmal."""
    h, m = (int(x) for x in uhr.split(":"))
    return datetime(tag.year, tag.month, tag.day, h, m).timestamp()


def _tage(job: dict) -> set[int]:
    return set(job["days"]) if job["kind"] == "wochentage" else set(range(7))


def fenster(uhr: str, bis: str, now: float) -> tuple[float, float]:
    """Nächstes Zeitfenster (Beginn, Ende) für „einmal“. Hat es schon begonnen, zählt es noch, solange Zeit bleibt."""
    heute = datetime.fromtimestamp(now).date()
    for i in (-1, 0, 1, 2):
        tag = heute + timedelta(days=i)
        ende = _am(tag + timedelta(days=int(bis <= uhr)), bis)
        if ende >= now + MIN_REST:
            return _am(tag, uhr), ende
    raise ValueError(sprache.t("Bitte eine Uhrzeit angeben, zum Beispiel 02:00."))


def letzter_termin(job: dict, now: float) -> float | None:
    """Jüngster Termin, der schon vorbei ist (oder None)."""
    if job["kind"] == "einmal":
        return job["am"] if job["am"] <= now and job["ende"] >= now + MIN_REST else None
    if job["kind"] == "stunden":
        schritt = job["hours"] * 3600
        n = int((now - job["stand"]) // schritt)
        return job["stand"] + n * schritt if n > 0 else None
    heute = datetime.fromtimestamp(now).date()
    for i in range(9):
        tag = heute - timedelta(days=i)
        if tag.weekday() in _tage(job) and (t := _am(tag, job["time"])) <= now:
            return t
    return None


def faellig(job: dict, now: float) -> bool:
    t = letzter_termin(job, now) if job["enabled"] else None
    return t is not None and t > job["stand"]


def naechster_termin(job: dict, now: float) -> float | None:
    if not job["enabled"]:
        return None
    if job["kind"] == "einmal":
        return job["am"] if job["am"] > now else None
    if job["kind"] == "stunden":
        return max(now, job["stand"] + job["hours"] * 3600)
    heute = datetime.fromtimestamp(now).date()
    return next((t for i in range(9) if (tag := heute + timedelta(days=i)).weekday() in _tage(job)
                 and (t := _am(tag, job["time"])) > now), None)


# ---------------------------------------------------------------- Aufträge prüfen
def pruefe(b: dict, broad_ok=()) -> dict:
    """Eingaben aus der Oberfläche prüfen → bereinigte Felder oder ValueError mit verständlichem Text."""
    text = str(b.get("text") or "").strip()[:20000]
    if not text:
        raise ValueError(sprache.t("Bitte beschreiben, was der Auftrag tun soll."))
    if re.match(r"/(kompakt|compact)\b", text):
        raise ValueError(sprache.t("„/compact“ gibt es nur in einem offenen Chat."))
    p = Path(str(b.get("project") or "").strip() or "-")
    if not p.is_absolute() or not p.is_dir() or is_free_dir(p):
        raise ValueError(sprache.t("Bitte einen vorhandenen Projektordner angeben."))
    p = p.resolve()
    if broad_folder(p) and str(p) not in broad_ok:
        raise ValueError(sprache.t("Dieser Ordner ist als Projekt zu allgemein ({0}).", broad_folder(p)))
    mode, kind = b.get("mode"), b.get("kind")
    if mode not in ("lesen", "zweig") or kind not in ("einmal", "taeglich", "wochentage", "stunden"):
        raise ValueError(sprache.t("Diese Auswahl gibt es nicht."))
    if mode == "zweig" and not ((p / ".git").exists() and gitchat.is_repo(p) and gitchat.has_commits(p)):
        raise ValueError(sprache.t("Ändern geht nur in Projekten mit Git und mindestens einem Commit, weil jeder Lauf einen "
                         "eigenen Zweig bekommt. Bitte „Nur lesen“ wählen."))
    job = {"project": str(p), "text": text, "mode": mode, "kind": kind, "enabled": b.get("enabled") is not False,
           "time": "", "days": [], "hours": 0, "until": "", "versuche": 1}
    if mode == "zweig":
        v = b.get("versuche", 1)
        if type(v) is not int or not 1 <= v <= MAX_VERSUCHE:
            raise ValueError(sprache.t("Bitte 1 bis {0} Versuche wählen.", MAX_VERSUCHE))
        job["versuche"] = v
    if kind == "stunden":
        try:
            job["hours"] = int(b.get("hours"))
        except (TypeError, ValueError):
            job["hours"] = 0
        if not 1 <= job["hours"] <= 168:
            raise ValueError(sprache.t("Bitte 1 bis 168 Stunden angeben."))
        return job
    job["time"] = str(b.get("time") or "")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", job["time"]):
        raise ValueError(sprache.t("Bitte eine Uhrzeit angeben, zum Beispiel 02:00."))
    if kind == "einmal":
        job["until"] = str(b.get("until") or "")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", job["until"]) or job["until"] == job["time"]:
            raise ValueError(sprache.t("Bitte angeben, bis wann der Auftrag spätestens fertig sein soll."))
    if kind == "wochentage":
        job["days"] = sorted({d for d in b.get("days") or [] if type(d) is int and 0 <= d <= 6})
        if not job["days"]:
            raise ValueError(sprache.t("Bitte mindestens einen Wochentag wählen."))
    return job


# ---------------------------------------------------------------- getrennte Kopie auf eigenem Zweig
def _g(root: Path, *args: str, timeout: int = 60, **kw) -> str:
    # Hooks des Projekts (husky …) startet gitsicher nicht: Sie könnten etwas hochladen oder auf Eingaben warten
    return git(root, "-c", "core.longpaths=true", *args, timeout=timeout, **kw)


def _weg(ordner: Path) -> None:
    def nochmal(fn, path, _exc):                       # schreibgeschützte Dateien (Windows, .git-Objekte)
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except OSError:
            pass
    shutil.rmtree(ordner, onerror=nochmal)


def _groesse(ordner: Path) -> int | None:
    """Bytes im Ordner; None, wenn er Verknüpfungen auf Ordner enthält, die sich nicht gefahrlos kopieren lassen."""
    summe, verknuepft = 0, getattr(os.path, "isjunction", lambda p: False)
    for d, dirs, files in os.walk(ordner):
        if os.name == "nt" and any(verknuepft(os.path.join(d, x)) or os.path.islink(os.path.join(d, x)) for x in dirs):
            return None
        for f in files:
            try:
                summe += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
        if summe > PAKETE_MAX:
            break
    return summe


def _pakete_mitnehmen(root: Path, ordner: Path, halt) -> str:
    """Installierte Pakete kopieren (nie verknüpfen: Der Auftrag dürfte die echten sonst verändern) → Hinweis."""
    fehlt, frei = [], PAKETE_MAX

    def kopie(a, b):
        if halt():
            raise OSError("gestoppt")
        return shutil.copy2(a, b)
    for n in PAKETE:
        src = root / n
        if not src.is_dir() or src.is_symlink() or (ordner / n).exists() \
                or not git(root, "check-ignore", n, check=False).strip():
            continue
        groesse = _groesse(src)
        if groesse is None or groesse > frei:
            fehlt.append(n)
            continue
        try:
            shutil.copytree(src, ordner / n, symlinks=True, copy_function=kopie)
            frei -= groesse
        except (OSError, shutil.Error):
            _weg(ordner / n)
            fehlt.append(n)
    return sprache.t("Nicht in die Kopie übernommen: {0} – Tests können deshalb scheitern.", ', '.join(fehlt)) if fehlt else ""


def kopie_anlegen(root: Path, ordner: Path, text: str, now: float, halt=lambda: False, ab: str = "") -> dict:
    """Getrennte Kopie vom letzten Commit des geöffneten Zweigs (oder von ab) → {branch, base, note, ab}."""
    notes = []
    if ordner.exists():                                # voriger Lauf wurde hart beendet (App oder Rechner aus)
        rest = kopie_abschliessen(root, ordner, text)
        if rest["branch"]:
            notes.append(sprache.t("Vom abgebrochenen vorigen Lauf gesichert: Zweig {0}.", rest['branch']))
    ordner.parent.mkdir(parents=True, exist_ok=True)
    _g(root, "worktree", "prune")
    base = git(root, "branch", "--show-current").strip() or git(root, "rev-parse", "--short", "HEAD").strip()
    first = name = f"{ZWEIG}{zweigname.neu(text)}-{time.strftime('%Y%m%d-%H%M', time.localtime(now))}"
    k = 2
    while zweig._exists(root, f"refs/heads/{name}"):
        name, k = f"{first}-{k}", k + 1
    ab = ab or git(root, "rev-parse", "HEAD").strip()
    _g(root, "worktree", "add", "-q", "-b", name, str(ordner), ab, timeout=600)
    if zweig.changed(root):
        notes.append(sprache.t("Deine offenen Änderungen sind nicht dabei; geprüft wurde der letzte Commit."))
    notes.append(_pakete_mitnehmen(root, ordner, halt))
    return {"branch": name, "base": base, "note": " ".join(n for n in notes if n), "ab": ab}


def zweig_loeschen(root: Path, branch: str) -> None:
    """Nur Zweige, die ein geplanter Auftrag angelegt hat; Git lehnt ab, wenn der Zweig gerade geöffnet ist."""
    if not str(branch).startswith(ZWEIG):
        raise GitError(sprache.t("Das geht nur auf einem Zweig, den AI Code Assistant angelegt hat."))
    _g(root, "branch", "-q", "-D", branch)


def uebernehmen(root: Path, branch: str) -> dict:
    """Ergebnis in den Projektordner holen → {art: gewechselt|zusammen, zweig}. Auf einem Hauptzweig mit GitHub wird nur auf
    den Zweig gewechselt, damit der übliche Weg über den Pull-Request bleibt. Hochgeladen wird nichts."""
    if not branch.startswith(ZWEIG) or not zweig._exists(root, f"refs/heads/{branch}"):
        raise GitError(sprache.t("Den Zweig {0} gibt es nicht mehr.", branch))
    if git(root, "branch", "--show-current").strip() == branch:
        return {"art": "gewechselt", "zweig": branch}
    if zweig._tracked_open(root):
        raise GitError(sprache.t("Es gibt noch offene Änderungen im Projektordner. Bitte zuerst speichern (Commit) oder rückgängig machen."))
    if zweig.base_if_on_main(root):
        git(root, "switch", "-q", branch)
        return {"art": "gewechselt", "zweig": branch}
    ziel = git(root, "branch", "--show-current").strip()
    if not ziel:
        raise GitError(sprache.t("Im Projekt ist gerade kein Zweig geöffnet."))
    who = [] if git(root, "config", "user.email", check=False).strip() else [
        "-c", f"user.name={warteschlange.FALLBACK_NAME}", "-c", f"user.email={warteschlange.FALLBACK_MAIL}"]
    try:
        _g(root, *who, "merge", "-q", "--no-edit", branch)
    except GitError as e:
        if zweig._exists(root, "MERGE_HEAD"):
            git(root, "merge", "--abort")
            raise GitError(sprache.t("Das Ergebnis passt nicht mehr zum heutigen Stand ({0}). Es wurde nichts geändert; der Zweig "
                                     "{1} ist noch da.", ziel, branch)) from None
        raise e
    return {"art": "zusammen", "zweig": ziel}


def kopie_abschliessen(root: Path, ordner: Path, text: str, branch: str = "", modelle=None) -> dict:
    """modelle: für den Hinweis auf App und KI-Modell unter dem Commit; None = kein Hinweis.
    Änderungen als Commit auf dem Zweig sichern (nur lokal) und die Kopie entfernen → {branch, commit, note}."""
    note, commit = "", None
    if not zweig._exists(ordner, "HEAD") or not (ordner / ".git").is_file():
        ziel = ordner.with_name(f"{ordner.name}-rest-{secrets.token_hex(3)}")      # gehört zu keinem Projekt mehr
        ordner.rename(ziel)
        return {"branch": None, "commit": None, "note": sprache.t("Rest eines alten Laufs liegt in {0}.", ziel)}
    jetzt = git(ordner, "branch", "--show-current").strip()
    branch = branch or jetzt
    if not branch.startswith(ZWEIG):
        raise GitError(sprache.t("Die Kopie {0} steht auf einem unerwarteten Zweig ({1}).", ordner, branch or 'keiner'))
    if jetzt != branch:                                # ein Skript hat umgeschaltet: Dateien behalten, Zweig richtigstellen
        _g(ordner, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        _g(ordner, "reset", "-q")
    entmerken(ordner, lambda args: git(ordner, *args))      # ein Skript kann etwas vorgemerkt haben
    alle = zweig.changed(ordner)
    files = sorted(alle - set(nie_hochladen(ordner, alle)))
    if len(files) < len(alle):
        note = sprache.t("Dateien mit möglichen Zugangsdaten und gesperrte Ordner wurden nicht gesichert.")
    if files:
        who = [] if git(ordner, "config", "user.email", check=False).strip() else [
            "-c", f"user.name={warteschlange.FALLBACK_NAME}", "-c", f"user.email={warteschlange.FALLBACK_MAIL}"]
        _g(ordner, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
           inp=zweig._nul(":(literal)" + f for f in files))
        nachricht = sprache.t("Geplanter Auftrag: {0}\n\n{1}", warteschlange.title(text), text[:4000])
        _g(ordner, *who, "commit", "-q", "--no-verify", "-m",
           nachricht if modelle is None else herkunft.unter_commit(nachricht, modelle))
    # leer: Alles auf dem Zweig gibt es schon auf einem anderen (auch wenn der Nutzer inzwischen umgeschaltet hat)
    leer = git(root, "rev-list", "--count", branch, "--not", "HEAD", f"--exclude={branch}", "--branches",
               "--remotes").strip() == "0"
    if not leer:
        commit = git(ordner, "rev-parse", "--short", branch).strip()
    try:
        _g(root, "worktree", "remove", "--force", str(ordner), timeout=300)
    except GitError:
        pass                                           # Windows: Datei noch in Benutzung
    if ordner.exists():
        _weg(ordner)
    _g(root, "worktree", "prune")
    if leer:
        _g(root, "branch", "-q", "-D", branch, check=False)
    return {"branch": None if leer else branch, "commit": commit, "note": note}


# ---------------------------------------------------------------- Verwaltung
class Geplant:
    """Gehört zur App: Liste der Aufträge, Uhr und der gerade laufende Auftrag."""

    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()
        self.cur: dict | None = None                   # {id, sid, title, start}
        self.wartet: set[str] = set()
        self._lauf: Lauf | None = None
        self._halt = threading.Event()
        self._ende = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------- Ablage ----------
    @staticmethod
    def _datei() -> Path:
        return data_dir() / "geplante_auftraege.json"

    def _laden(self) -> list[dict]:
        f = self._datei()
        try:
            jobs = json.loads(f.read_text(encoding="utf-8"))["jobs"]
            return [j for j in jobs if j["id"] and j["kind"] and j["project"] and j["stand"] is not None]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError):      # beschädigt: nicht überschreiben, sondern beiseitelegen
            f.replace(f.with_name(f"{f.name}.defekt-{time.strftime('%Y%m%d-%H%M%S')}"))
            return []

    def _speichern(self, jobs: list[dict]) -> None:
        f = self._datei()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=1), encoding="utf-8")
        ersetzen(tmp, f)

    def _setzen(self, jid: str, **kw) -> None:
        with self.lock:
            jobs = self._laden()
            for j in jobs:
                if j["id"] == jid:
                    j.update(kw)
            self._speichern(jobs)

    def _job(self, jid: str) -> dict:
        job = next((j for j in self._laden() if j["id"] == jid), None)
        if not job:
            raise ValueError(sprache.t("Diesen Auftrag gibt es nicht mehr."))
        return job

    def _melden(self) -> None:
        self.app.bus.publish({"type": "geplant", "running": self.cur["title"] if self.cur else None})

    # ---------- für die Oberfläche ----------
    def ansicht(self, now: float | None = None) -> dict:
        now = now or time.time()
        with self.lock:
            jobs, cur = self._laden(), self.cur
        chats = {s["id"] for s in self.app.sessions.list(100000)}
        out = []
        for j in jobs:
            last = dict(j.get("last") or {})
            laeuft = bool(cur and cur["id"] == j["id"])
            if last.get("status") == "läuft" and not laeuft:
                last.update(status="abgebrochen", text=sprache.t("Die App wurde während des Laufs beendet."))
            if last:
                branch = last.get("branch")
                last["da"] = bool(branch and Path(j["project"]).is_dir()
                                  and zweig._exists(Path(j["project"]), f"refs/heads/{branch}"))
                last["label"] = sprache.t(STATUS.get(last.get("status"), last.get("status") or ""))
                if last.get("sid") not in chats:
                    last["sid"] = None                 # Chat wurde gelöscht
            out.append({**{k: j[k] for k in ("id", "project", "text", "mode", "kind", "time", "days", "hours", "enabled")},
                        "until": j.get("until", ""), "versuche": j.get("versuche", 1), "ende": j.get("ende"),
                        "verpasst": j["kind"] == "einmal" and j["enabled"] and not laeuft and j["ende"] < now + MIN_REST,
                        "title": warteschlange.title(j["text"]), "project_name": Path(j["project"]).name,
                        "missing": not Path(j["project"]).is_dir(), "next": naechster_termin(j, now),
                        "waiting": not laeuft and faellig(j, now), "running": laeuft, "last": last or None})
        proj = self.app.project
        offen = str(proj.root) if proj is not None and not is_free_dir(proj.root) else ""
        return {"jobs": out, "running": cur["title"] if cur else None, "project": offen,
                "projects": [p for p in dict.fromkeys([offen, *(self.app.settings.get("recent_projects") or [])]) if p]}

    def sichern(self, b: dict, now: float | None = None) -> str:
        """Auftrag anlegen (ohne id) oder ändern."""
        now = now or time.time()
        neu = pruefe(b, self.app.settings.get("broad_ok") or [])
        with self.lock:
            jobs, jid = self._laden(), str(b.get("id") or "")
            if jid:
                if self.cur and self.cur["id"] == jid:
                    raise ValueError(sprache.t("Dieser Auftrag läuft gerade. Bitte warten oder zuerst stoppen."))
                job = next((j for j in jobs if j["id"] == jid), None)
                if not job:
                    raise ValueError(sprache.t("Diesen Auftrag gibt es nicht mehr."))
                if any(job.get(k) != neu[k] for k in ("kind", "time", "days", "hours", "enabled")) \
                        or neu["kind"] == "einmal":
                    job["stand"] = now                 # neuer Zeitplan zählt ab jetzt, nichts nachholen
                job.update(neu, zwischen=None)
                self._fenster(job, now)
            else:
                if len(jobs) >= MAX_AUFTRAEGE:
                    raise ValueError(sprache.t("Höchstens {0} geplante Aufträge.", MAX_AUFTRAEGE))
                jid = secrets.token_hex(4)
                jobs.append(self._fenster({"id": jid, **neu, "stand": now, "last": None}, now))
            self._speichern(jobs)
        self._melden()
        return jid

    @staticmethod
    def _fenster(job: dict, now: float) -> dict:
        """„einmal“: Beginn und Ende als feste Zeitpunkte. Ein schon laufendes Fenster ist sofort fällig."""
        if job["kind"] == "einmal":
            job["am"], job["ende"] = fenster(job["time"], job["until"], now)
            job["stand"] = min(now, job["am"] - 1)
        return job

    def schalten(self, jid: str, an: bool, now: float | None = None) -> None:
        now = now or time.time()
        job = self._fenster({**self._job(jid), "stand": now}, now)
        self._setzen(jid, enabled=bool(an), zwischen=None, **{k: job[k] for k in ("stand", "am", "ende") if k in job})
        self._melden()

    def loeschen(self, jid: str) -> None:
        with self.lock:
            if self.cur and self.cur["id"] == jid:
                raise ValueError(sprache.t("Dieser Auftrag läuft gerade. Bitte zuerst stoppen."))
            job = self._job(jid)
            ordner = self._ordner(job)
            if ordner.exists():                        # Rest eines hart beendeten Laufs: Arbeit auf dem Zweig sichern
                try:
                    kopie_abschliessen(Path(job["project"]), ordner, job["text"])
                except (GitError, OSError) as e:
                    raise ValueError(sprache.t("Die Kopie des letzten Laufs ließ sich nicht aufräumen: {0}", e)) from None
            self._speichern([j for j in self._laden() if j["id"] != jid])
        self._melden()

    # ---------- Uhr ----------
    def starten(self) -> None:
        """Uhr laufen lassen (nur im echten Programm, nicht in Tests)."""
        def uhr():
            warten = ERST_NACH
            while not self._ende.wait(warten):
                warten = TAKT
                try:
                    self.tick()
                except Exception as e:  # noqa: BLE001 – ein Fehler darf die Uhr nicht anhalten
                    protokoll.error("Geplante Aufträge", e)
        threading.Thread(target=uhr, daemon=True, name="geplant-uhr").start()

    def beenden(self, warten: float = 8) -> None:
        """App wird geschlossen: laufenden Auftrag stoppen und kurz auf das Aufräumen warten."""
        self._ende.set()
        th = self._thread
        if self.cur:
            self.stoppen()
            if th:
                th.join(warten)

    def beschaeftigt(self) -> str | None:
        """Grund, warum gerade kein geplanter Auftrag beginnen darf."""
        a = self.app
        if (a.agent and a.agent.busy) or a.queue_cur is not None:
            return sprache.t("AI Code Assistant arbeitet gerade an einem Auftrag.")
        if a.queue and not a.queue_paused:
            return sprache.t("In der Warteschlange stehen noch Aufträge.")
        if a.comparing or a.speedtesting:
            return sprache.t("Es läuft gerade ein Test.")
        if a.indexing:
            return sprache.t("Das Projekt wird gerade eingelesen.")
        if a.pulling and not a.pulling.get("done"):
            return sprache.t("Es wird gerade ein Modell geladen.")
        if a.update.get("status") == "installing":
            return sprache.t("Es wird gerade ein Update installiert.")
        return None

    def frei_oder_fehler(self) -> None:
        """Für alles, was das Modell braucht: verständlich ablehnen, solange ein geplanter Auftrag läuft."""
        if self.cur:
            raise ValueError(sprache.t("Gerade läuft der geplante Auftrag „{0}“. Bitte warten – oder links unter „Geplante "
                               "Aufträge“ stoppen.", self.cur['title']))

    def chat_frei(self, sid: str) -> None:
        if self.cur and self.cur["sid"] == sid:
            raise ValueError(sprache.t("Dieser geplante Auftrag läuft noch. Bitte warten oder unter „Geplante Aufträge“ stoppen."))

    def tick(self, now: float | None = None) -> bool:
        """Nachsehen, ob etwas fällig ist → True, wenn ein Auftrag gestartet wurde."""
        now = now or time.time()
        with self.lock:
            if self.cur:
                return False
            jobs = self._laden()
            if weiter := next((j for j in jobs if self._fortsetzbar(j, now)), None):
                if self.beschaeftigt():
                    return False
                self._start(weiter, now, weiter=True)
                return True
            if vor := [j for j in jobs if j["stand"] > now + 60]:       # Uhr wurde zurückgestellt
                for j in vor:
                    j["stand"] = now
                self._speichern(jobs)
            dran = sorted((j for j in jobs if faellig(j, now)), key=lambda j: letzter_termin(j, now))
            wartet = {j["id"] for j in dran}
            if not dran or self.beschaeftigt():
                if wartet != self.wartet:
                    self.wartet = wartet
                    self._melden()
                return False
            self._start(dran[0], now)
            return True

    @staticmethod
    def _fortsetzbar(job: dict, now: float) -> bool:
        """Die App wurde mitten im Fenster beendet: Der Auftrag geht weiter, fertige Versuche zählen noch."""
        return (job["kind"] == "einmal" and (job.get("last") or {}).get("status") == "läuft" and job["ende"] >= now + MIN_REST
                and (job.get("zwischen") or {}).get("neustarts", MAX_NEUSTARTS) < MAX_NEUSTARTS)

    # ---------- Ergebnis übernehmen oder verwerfen ----------
    def _ergebnis(self, jid: str) -> tuple[dict, Path, str]:
        self.frei_oder_fehler()
        if self.app.beschaeftigt():
            raise ValueError(sprache.t("Bitte warten, bis die aktuelle Aufgabe fertig ist."))
        job = self._job(jid)
        branch = (job.get("last") or {}).get("branch")
        if not branch:
            raise ValueError(sprache.t("Zu diesem Lauf gibt es keinen Zweig."))
        return job, Path(job["project"]), branch

    def uebernehmen(self, jid: str) -> dict:
        with self.lock:
            job, root, branch = self._ergebnis(jid)
            try:
                res = uebernehmen(root, branch)
            except GitError as e:
                raise ValueError(str(e)) from None
            self._setzen(jid, last={**job["last"], "uebernommen": res["art"]})
        self._melden()
        return res

    def verwerfen(self, jid: str) -> dict:
        with self.lock:
            job, root, branch = self._ergebnis(jid)
            try:
                sha = git(root, "rev-parse", "--short", f"refs/heads/{branch}").strip()
                zweig_loeschen(root, branch)
            except GitError as e:
                raise ValueError(str(e)) from None
            self._setzen(jid, last={**job["last"], "branch": None, "verworfen": sha})
        self._melden()
        return {"commit": sha}

    def jetzt(self, jid: str, now: float | None = None) -> None:
        with self.lock:
            self.frei_oder_fehler()
            grund = self.beschaeftigt()
            if grund:
                raise ValueError(grund + sprache.t(" Bitte danach noch einmal versuchen."))
            self._start(self._job(jid), now or time.time())

    def stoppen(self) -> None:
        if not self.cur:
            raise ValueError(sprache.t("Es läuft gerade kein geplanter Auftrag."))
        self._halt.set()
        if self._lauf:
            self._lauf.stoppen()

    # ---------- Lauf ----------
    @staticmethod
    def _ordner(job: dict) -> Path:
        return data_dir() / "geplant" / job["id"] / (Path(job["project"]).name or "projekt")

    def _start(self, job: dict, now: float, weiter: bool = False) -> None:
        sid, title = sessions.new_id(), warteschlange.title(job["text"])
        dran = weiter or faellig(job, now)
        zwischen = job.get("zwischen") if weiter else None
        zwischen = {**zwischen, "neustarts": zwischen["neustarts"] + 1} if zwischen else {"neustarts": 0, "ab": "", "versuche": []}
        neu = {"last": {"start": now, "status": "läuft", "sid": sid, "text": ""},
               "zwischen": zwischen if job["kind"] == "einmal" and dran else None}
        t = letzter_termin(job, now) if faellig(job, now) else None
        if t is not None:                              # verpasste Termine sind damit alle erledigt
            neu["stand"] = t if job["kind"] == "stunden" and now - t < 300 else now
            if job["kind"] == "einmal":
                neu["enabled"] = False
        self._setzen(job["id"], **neu)
        self._halt.clear()
        self.wartet.discard(job["id"])
        self.cur = {"id": job["id"], "sid": sid, "title": title, "start": now, "zwischen": zwischen,
                    "ende": job["ende"] if job["kind"] == "einmal" and dran else None}
        self._melden()
        self._thread = threading.Thread(target=self._arbeit, args=(job, dict(self.cur)), daemon=True, name="geplant")
        self._thread.start()

    def _arbeit(self, job: dict, cur: dict) -> None:
        last = {"start": cur["start"], "sid": cur["sid"], "status": "fehler", "text": "", "branch": None}
        try:
            with wach.halten():
                last.update(self._ausfuehren(job, cur))
        except (GitError, ValueError, OSError) as e:
            last["text"] = protokoll.redact(str(e))
        except Exception as e:  # noqa: BLE001 – Ergebnis zeigen statt still zu verschwinden
            last["text"] = sprache.t("Interner Fehler (Nr. {0}), Details im Fehlerprotokoll.", protokoll.error('Geplanter Auftrag', e))
        finally:
            self._lauf = None
            try:
                self._setzen(job["id"], last={**last, "end": time.time()}, zwischen=None)
            except OSError as e:
                protokoll.error("Geplanter Auftrag: Ergebnis nicht gespeichert", e)
            with self.lock:
                self.cur = None
            self._melden()
            self.app.bus.publish({"type": "sessions"})
            if not self._ende.is_set():
                self.app.bus.publish({"type": "notice_global", "text":
                                      sprache.t("Geplanter Auftrag „{0}“: {1}.", cur['title'], sprache.t(STATUS.get(last['status'], last['status'])))})
                if last["status"] != "abgebrochen":
                    self.app.melder.melden(sprache.t("Geplanter Auftrag beendet"), last["sid"])
                self.app._queue_next()                 # inzwischen eingereihte Aufträge des Nutzers

    def _gedaechtnis(self, st: LaufSettings) -> None:
        """Wie vor jedem Auftrag: Ist das Modell nicht geladen, das Gedächtnis dem freien Speicher anpassen."""
        try:
            st.values["num_ctx"] = self.app.gedaechtnis(st["model"], int(st["num_ctx"]))
        except Exception:  # noqa: BLE001 – die Anpassung darf nie einen Auftrag verhindern
            pass

    def _ausfuehren(self, job: dict, cur: dict) -> dict:
        root, anzahl = Path(job["project"]), job.get("versuche", 1) if job["mode"] == "zweig" else 1
        if not root.is_dir():
            raise ValueError(sprache.t("Der Projektordner ist nicht mehr da."))
        if not self.app.settings["model"]:
            raise ValueError(sprache.t("Es ist kein Modell ausgewählt."))
        if not self.app.backend.status().get("running"):
            raise ValueError(sprache.t("Der Modell-Server (Ollama) war nicht erreichbar."))
        z = cur["zwischen"]
        fertige: list[dict] = list(z["versuche"])      # nach einem Absturz: Ergebnisse der schon fertigen Versuche
        laeufe: dict[int, tuple] = {}
        if fertige and self._gut(fertige[-1]):
            anzahl = 0
        while len(fertige) < anzahl and not (fertige and self._halt.is_set()):
            rest = cur["ende"] - time.time() if cur["ende"] else MAX_DAUER
            if fertige and rest < MIN_REST:
                break
            nr = len(fertige) + 1
            if nr > 1 and laeufe:                      # jeder Versuch bekommt seinen eigenen Chat
                cur["sid"], cur["gesichert"] = sessions.new_id(), False
                with self.lock:
                    self.cur["sid"] = cur["sid"]
            v, lauf, sichern = self._versuch(job, cur, nr, min(MAX_DAUER, max(60, rest)), fertige, z)
            fertige.append(v)
            laeufe[nr] = (lauf, sichern)
            if self._ende.is_set() or v["status"] == "abgebrochen":
                break
            if job["kind"] == "einmal" and cur["ende"]:
                self._setzen(job["id"], zwischen={**z, "versuche": fertige})
            if self._gut(v) or (v["status"] == "fehler" and not self.app.backend.status().get("running")):
                break
        # max nimmt bei Gleichstand den früheren Versuch
        best = max(fertige, key=lambda v: (v["status"] == "fertig", bool(v["branch"]), not beweis.wirkungslos(v["befund"])))
        for v in fertige:
            if v is not best and v["branch"]:
                try:
                    zweig_loeschen(root, v["branch"])
                    v["branch"] = None
                except GitError as e:                  # liegen lassen ist harmlos
                    protokoll.LOG.warning("Zweig eines Versuchs nicht gelöscht: %s", protokoll.redact(str(e)))
        for v in fertige:
            lauf, sichern = laeufe.get(v["nr"], (None, None))
            if lauf is None:
                continue
            lauf.events.append({"type": "geplant_bericht", "status": sprache.t(STATUS.get(v["status"], v["status"])),
                                "ok": v["status"] == "fertig", "mode": job["mode"], "branch": v["branch"], "base": v["base"],
                                "commit": v["commit"] if v["branch"] else None, "changed": v["dateien"], "note": v["note"],
                                "abgelehnt": v["abgelehnt"][:20], "mehr": max(0, len(v["abgelehnt"]) - 20),
                                "nr": v["nr"], "versuche": len(fertige), "gewaehlt": best["nr"]})
            if job["mode"] == "zweig":                 # geht der Nutzer hier weiter, arbeitet er wieder im Projektordner
                lauf.agent.history.append({"role": "user", "content":
                    "[Note: the task above ran in a separate copy of the project. "
                    + (f"Its changes are only on the git branch {v['branch']}, NOT in the files you see now. " if v["branch"]
                       else "It left no changes. " if v is best else "Its changes were discarded, another attempt was selected. ")
                    + "Read files again before you describe or change them.]"})
            sichern()
        return {"status": best["status"], "sid": best["sid"], "text": best["text"], "branch": best["branch"], "note": best["note"],
                "commit": best["commit"], "base": best["base"], "gewaehlt": best["nr"], "von": job.get("versuche", 1),
                "beweis": (best["befund"] or {}).get("status"), "gelungen": self._gut(best),
                "versuche": [{"nr": v["nr"], "sid": v["sid"], "status": sprache.t(STATUS.get(v["status"], v["status"])),
                              "beweis": (v["befund"] or {}).get("status"), "sekunden": v["sekunden"], "modell": v["modell"]}
                             for v in fertige]}

    @staticmethod
    def _gut(v: dict) -> bool:
        """Kein weiterer Versuch nötig: fertig, mit Änderung, und die Tests bestehen nicht auch ohne sie.

        Weiter ging es früher, bis die Tests genug eingebaute Fehler bemerkten. In 35 Reihen an schweren Aufgaben löste das
        keine einzige mehr und verdarb zwei (gesehen 26.12.2026)."""
        return v["status"] == "fertig" and bool(v["branch"]) and not beweis.wirkungslos(v["befund"])

    @staticmethod
    def _hinweis(v: dict) -> str:
        """Was beim vorigen Versuch schiefging, in einem Satz für das Modell. Ohne seinen Code: Der nächste soll neu denken."""
        if v["status"] == "zeitgrenze":
            was = "it ran out of time. Work in smaller steps"
        elif v["status"] == "unvollstaendig":
            was = "it got stuck and did not finish"
        elif v["status"] == "pruefung_rot":
            was = "the project's tests still failed at the end"
        elif v["status"] == "fehler":
            was = "it stopped with an error"
        elif not v["branch"]:
            was = "it ended without changing any file. Check whether the task really needs a change; if not, say so"
        else:
            was = "its tests also passed without the change, so they show nothing. Write tests that fail on the old code"
        return (f"[Note: an earlier, separate attempt at the next task was not good enough: {was}. Its changes are gone; "
                "you start from the original files.]")

    def _versuch(self, job: dict, cur: dict, nr: int, zeit: float, vorher: list[dict], z: dict):
        root, zweigig = Path(job["project"]), job["mode"] == "zweig"
        st, sid = LaufSettings(self.app.settings.values), cur["sid"]
        if job.get("versuche", 1) > 1:
            st.values["beweis"] = True                 # ohne Befund ließe sich nicht auswählen
        denken = getattr(self.app.backend, "think", None)
        from . import eichung                          # eichung nutzt geplant: erst hier laden
        if nr == 2 and (anderes := eichung.zweites_modell(self.app, root, st["model"])):
            st.values["model"], denken_neu = anderes   # ein anderes Modell scheitert selten an derselben Stelle
            if denken is not None:
                self.app.backend.think = denken_neu
        ordner, k = self._ordner(job), {"branch": None, "base": None, "note": ""}
        res, lauf, befund, t0 = {"status": "abgebrochen", "antwort": "", "fehler": "abgebrochen"}, None, None, time.time()

        def sichern():
            events = [e for e in lauf.events if e.get("type") not in ("checkpoint", "permission", "permission_done")]
            titel = f"Geplant: {cur['title']}"[:105] + (f" (Versuch {nr})" if nr > 1 else "")
            meta = self.app.sessions.save(sid, project=str(root), events=events, history=lauf.agent.history,
                                          stats=lauf.agent.session_stats, model=st["model"],
                                          mode="code" if zweigig else "chat",
                                          title=None if cur.get("gesichert") else titel)
            cur["gesichert"] = bool(meta) or cur.get("gesichert")
            self.app.bus.publish({"type": "sessions"})

        def emit(ev):
            if ev.get("type") == "turn_start":
                sichern()                              # der Chat erscheint gleich in der Seitenleiste
        try:
            if zweigig:
                k = kopie_anlegen(root, ordner, job["text"], cur["start"], self._halt.is_set, z["ab"])
                z["ab"] = k["ab"]                      # alle Versuche beginnen beim selben Commit
            if not self._halt.is_set():
                self._gedaechtnis(st)
                st.values["projekt_quelle"] = str(root)
                with projekt(ordner if zweigig else root) as proj:
                    lauf = self._lauf = Lauf(proj, self.app.backend, st, emit, schreiben=zweigig, befehle=zweigig)
                    if self._halt.is_set():
                        lauf.stoppen()
                    if job.get("anhang"):                  # /rollout: die Änderung als Daten, nicht im Auftragstext
                        lauf.agent.history.append({"role": "user", "content": lauf.agent._fremd(job["anhang"])})
                    if vorher:
                        lauf.agent.history.append({"role": "user", "content": self._hinweis(vorher[-1])})
                    res = lauf.ausfuehren(job["text"], zeit)
                    if zweigig and res["status"] == "fertig" and lauf.agent.beweis.offen:
                        tid, v = lauf.agent.beweis.offen
                        befund = beweis.pruefen(v, self._halt.is_set)
                        lauf.events.append({"type": "beweis", "turn": tid, **befund})
        finally:
            if denken is not None:
                self.app.backend.think = denken
            if zweigig and k["branch"]:
                try:
                    e = kopie_abschliessen(root, ordner, job["text"], k["branch"],
                                           [st["model"]] if herkunft.an(st) else None)
                    k.update(branch=e["branch"], commit=e["commit"], note=" ".join(x for x in (k["note"], e["note"]) if x))
                except (GitError, OSError) as e:
                    k["note"] = sprache.t("{0} Die Änderungen liegen noch in {1}: {2}", k['note'], ordner, e).strip()
                    res = {**res, "status": "fehler"}
        if lauf is not None:
            sichern()                                  # der Bericht folgt, wenn der beste Versuch feststeht
        text = res.get("fehler") if res["status"] == "fehler" and res.get("fehler") else res.get("antwort") or ""
        return ({"nr": nr, "sid": sid, "status": res["status"], "text": " ".join(str(text).split())[:300], "branch": k["branch"],
                 "commit": k.get("commit"), "base": k["base"], "note": k["note"], "befund": befund,
                 "sekunden": round(time.time() - t0), "modell": st["model"], "dateien": len(res.get("dateien") or []),
                 "abgelehnt": res.get("abgelehnt") or []}, lauf, sichern)
