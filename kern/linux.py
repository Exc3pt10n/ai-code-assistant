"""Wegwerf-Linux zum Testen: Befehle des Modells laufen in einem Container statt auf dem PC des Nutzers.

Benutzt die Container von WSL (wslc, Windows) oder ein vorhandenes Docker mit Linux-Containern. Der Container sieht nur eine
Kopie des Projekts, keine Laufwerke und kein Netz. Internet gibt es je Befehl nur nach Rückfrage, dann in einem zweiten
Container; was dort installiert oder geladen wurde, wandert danach in den ohne Netz. Ins Projekt schreibt dieses Modul nie zurück;
eine einzelne Datei liest `holen`, und die Rückfrage davor stellt Toolbox.t_copy_from_linux.
Mit Datenbanken und PHP: kern/linuxdatenbank.py. Grenzen und Messwerte: docs/LINUX.md"""
from __future__ import annotations

import atexit
import base64
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path
from typing import Callable

from . import gitsicher, linuxdatenbank, programme, programmpfad, protokoll, sperre, sprache
from .config import broad_folder
from .project import NO_WINDOW

WIN = os.name == "nt"
ABBILD, MARKE = "aica-linux:1", "aica-linux"
MINDEST = (3, 0, 5)                    # ab hier kann wslc --cap-drop und „cp … -“
GB = 1024 ** 3
PLATZ = 6 * GB                         # so viel muss zum Einrichten frei sein (fertig sind es etwa 2 GB)
SPEICHER = "4g"
RUHE = 15                              # Minuten ohne Befehl, danach beendet sich der Container selbst (auch nach einem Absturz der App)
ZEIT_MAX = 600                         # Sekunden je Befehl, muss unter RUHE bleiben
PROJEKT_MAX = 500 * 1024 * 1024
UMZUG_MAX = 4 * GB                     # Projektkopie samt installierten Paketen, liegt beim Umziehen kurz auf der Platte
HOLEN_MAX = 2 * 1024 * 1024             # eine Datei aus dem Linux ins Projekt: größer kann man in der Rückfrage nicht mehr lesen
BEFEHL_MAX = 20000                     # Zeichen; Windows erlaubt insgesamt 32767 je Aufruf

NICHT_KOPIEREN = {".git", "node_modules", ".venv", "venv", "__pycache__", ".aica", ".mypy_cache", ".pytest_cache"}
GEHEIM = re.compile(r"(?i)^(\.env(\..*)?|.*\.(pem|key|pfx|p12|kdbx)|id_(rsa|ed25519|ecdsa).*|\.npmrc|\.netrc|\.pypirc|auth\.json|wp-config\.php)$")
UNGEHEIM = re.compile(r"(?i)^\.env\.(example|sample|template|dist)$")

# Offizielle Abbilder von Docker Hub: Python (mit C-Compiler, make, git und curl) und Node
CONTAINERFILE = """\
FROM docker.io/library/node:24-trixie-slim AS node

FROM docker.io/library/python:3.13-trixie
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \\
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \\
    && pip install --no-cache-dir --root-user-action=ignore pytest==9.2.0 \\
    && useradd --uid 1000 --create-home aica \\
    && install -d -o 1000 -g 1000 /projekt
USER 1000:1000
WORKDIR /projekt
"""


class LinuxFehler(Exception):
    """Verständliche Meldung für den Nutzer."""


class Abgebrochen(Exception):
    """Der Nutzer hat gestoppt."""


# Ordner, in die Installationsskripte Programme legen. „bash -c“ liest .bashrc nicht, darin trügen sie sich ein.
SUCHPFAD = ":".join([*(f"/home/aica/{o}/bin" for o in (".local", ".bun", ".deno", ".cargo")), "/usr/local/bin:/usr/bin:/bin"])
# /tmp zieht mit um, wenn ein Befehl Internet hatte. Über tar im Container: „cp“ kennt keine Auswahl. Zurück kommt nur, was der Befehl
# geändert hat (ctime, denn Entpacktes behält sein altes Datum), sonst risse es laufenden Servern das Protokoll unter /tmp weg.
_TMP_PACKEN = ("cd /tmp && find . -mindepth 1 {nur}! -name lebt ! -name vorher ! -name umzug ! -type s -print0 "
               "| tar --null --no-recursion -T - -cf ~/.aica-tmp.tar")
_TMP_AUSPACKEN = "tar --no-overwrite-dir -xf ~/.aica-tmp.tar -C /tmp; rm -f ~/.aica-tmp.tar; touch /tmp/umzug"


# ---------------------------------------------------------------- Womit? (wslc oder Docker)

def _kurz(befehl: list[str], warten: float = 60, stdin=subprocess.DEVNULL) -> tuple[int, str]:
    """Ausgabe über Dateien statt Pipes: Unter Windows wartet subprocess.run nach dem Zeitlimit sonst ohne Ende, solange ein
    von docker oder wslc gestartetes Hilfsprogramm die Pipe noch offen hält."""
    with tempfile.TemporaryFile() as aus, tempfile.TemporaryFile() as fehler:
        try:
            code = subprocess.run(befehl, stdin=stdin, stdout=aus, stderr=fehler, timeout=warten, creationflags=NO_WINDOW).returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, str(e)
        aus.seek(0)
        fehler.seek(0)
        return code, (aus.read() + fehler.read()).decode("utf-8", "replace").replace("\0", "").strip()


def _gescheitert(was: str, text: str) -> str:
    """Fehlertext von wslc oder Docker ins Protokoll, sonst zeigt ein Bericht nur unsere eigene Meldung. → kurz für die Anzeige"""
    text = text.strip() or "keine Ausgabe"
    protokoll.LOG.warning("Linux: %s: %s", was, text[-1500:])
    return text[-300:]


def _wsl_ordner() -> Path:
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WSL"


def _finde_wslc() -> str | None:
    # Nie wsl.exe fragen: Ohne WSL ist es nur ein Platzhalter, der die Installation anbietet.
    fest = _wsl_ordner() / "wslc.exe"
    return (str(fest) if fest.is_file() else programmpfad.finde("wslc")) if WIN else None


def _version(text: str) -> tuple[int, ...]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def motor() -> str | None:
    """Programm, das Linux-Container starten kann, sonst None."""
    w = _finde_wslc()
    if w and _version(_kurz([w, "version"])[1]) >= MINDEST:
        return w
    d = programmpfad.finde("docker")
    if d:
        code, text = _kurz([d, "info", "--format", "{{.OSType}}"], 20)
        if code == 0 and text.splitlines()[:1] == ["linux"]:
            return d
    return None


def _ist_wslc(programm: str) -> bool:
    return Path(programm).name.lower().startswith("wslc")


def eingerichtet(settings) -> bool:
    return settings.get("linux_abbild") == ABBILD


def mit_datenbanken(settings) -> bool:
    return eingerichtet(settings) and settings.get("linux_db_abbild") == linuxdatenbank.ABBILD


def abbild(settings) -> str:
    return linuxdatenbank.ABBILD if mit_datenbanken(settings) else ABBILD


def an(settings) -> bool:
    """Darf das Modell das Linux benutzen? Messläufe bleiben ohne, damit sie vergleichbar sind."""
    return bool(settings.get("linux") is True and eingerichtet(settings)
                and not settings.get("unattended") and not settings.get("messlauf"))


def stand(settings) -> dict:
    """Für die Einstellungen. Startet nichts: Schon eine Frage an wslc weckt sonst die Linux-Maschine."""
    return {"possible": WIN or bool(programmpfad.finde("docker")), "ready": eingerichtet(settings),
            "db": mit_datenbanken(settings), "on": settings.get("linux") is True, "wsl": bool(_finde_wslc()), "docker": bool(programmpfad.finde("docker"))}


# ---------------------------------------------------------------- Einrichten und entfernen

def _wsl_holen() -> str:
    """WSL einrichten oder aktualisieren. Windows fragt selbst nach Administratorrechten. → was der Nutzer danach tun muss"""
    import ctypes
    neu = not (_wsl_ordner() / "wsl.exe").is_file() or _baustein_aus()
    # mit vollem Pfad: Ein gleichnamiges Programm im aktuellen Ordner bekäme sonst die Administratorrechte
    wsl = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsl.exe")
    args = "--install --no-distribution" if neu else "--update"
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", wsl, args, None, 1) <= 32:
        raise LinuxFehler(sprache.t("Windows hat die Einrichtung nicht gestartet (Administratorrechte abgelehnt?). Es wurde nichts geändert."))
    return (sprache.t("Windows richtet WSL gerade in einem eigenen Fenster ein. Wenn es fertig ist: PC neu starten und hier noch einmal auf „Einrichten“ klicken.")
            if neu else
            sprache.t("Windows aktualisiert WSL gerade in einem eigenen Fenster. Wenn es fertig ist, hier noch einmal auf „Einrichten“ klicken."))


def _baustein_aus() -> bool:
    """Ist der Windows-Baustein „Virtual Machine Platform“ ausgeschaltet?"""
    return _kurz([programmpfad.programm("powershell"), "-NoProfile", "-NonInteractive", "-Command",
                  "(Get-CimInstance Win32_OptionalFeature -Filter \"Name='VirtualMachinePlatform'\").InstallState"])[1] == "2"


def einrichten(log: Callable[[str], None]) -> tuple[bool, str]:
    """→ (fertig, Meldung). Nicht fertig heißt: Der Nutzer muss erst etwas tun, zum Beispiel neu starten."""
    log(sprache.t("Sieht nach, was auf diesem PC vorhanden ist …"))
    programm = motor()
    if programm and _ist_wslc(programm) and _baustein_aus():
        programm = None
    if not programm:
        if not WIN:
            raise LinuxFehler(sprache.t("Docker ist nicht bereit. Bitte Docker starten und es noch einmal versuchen."))
        return False, _wsl_holen()
    log(sprache.t("Lädt ein kleines Linux mit Python, Node und C-Compiler (etwa 500 MB) …"))
    _bauen(programm, ABBILD, CONTAINERFILE, PLATZ)
    log(sprache.t("Prüft, ob das Linux abgeschottet ist …"))
    warnung = _pruefen(programm)
    return True, sprache.t("Das Linux ist bereit.") + (" " + warnung if warnung else "")


def datenbanken_einrichten(log: Callable[[str], None]) -> str:
    """Größeres Abbild mit PostgreSQL, MariaDB und PHP bauen (kern/linuxdatenbank.py)."""
    programm = motor()
    if not programm:
        raise LinuxFehler(sprache.t("Weder WSL-Container noch Docker sind gerade erreichbar."))
    log(sprache.t("Lädt PostgreSQL mit Supabase, MariaDB und PHP (etwa {0} GB) …", linuxdatenbank.LADEN))
    _bauen(programm, linuxdatenbank.ABBILD, linuxdatenbank.containerfile(CONTAINERFILE), linuxdatenbank.PLATZ, linuxdatenbank.zutaten)
    log(sprache.t("Startet die Datenbanken zur Probe …"))
    _pruefen(programm, linuxdatenbank.ABBILD, linuxdatenbank.PROBE)
    return sprache.t("Die Datenbanken sind bereit.")


def _bauen(programm: str, abbild: str, text: str, platz: int, zutaten: Callable[[Path], None] = lambda _: None) -> None:
    if shutil.disk_usage(Path.home()).free < platz:
        raise LinuxFehler(sprache.t("Zu wenig Platz auf der Festplatte: Zum Einrichten müssen {0} GB frei sein.", platz // GB))
    with tempfile.TemporaryDirectory(prefix="aica-linux-") as d:         # eigener Ordner, damit nichts anderes mitgeschickt wird
        datei = Path(d) / "Containerfile"
        datei.write_text(text, encoding="utf-8", newline="\n")
        zutaten(Path(d))
        code, aus = _kurz([programm, "build", "-t", abbild, "-f", str(datei), d], 3600)
    if code:
        raise LinuxFehler(sprache.t("Das Linux ließ sich nicht laden: {0}", _gescheitert("Abbild bauen", aus)))


def _pruefen(programm: str, abbild: str = ABBILD, probe: str = "true") -> str:
    """Vor dem ersten Gebrauch: Läuft es, und ist es dicht? → Warnung oder \"\""""
    with tempfile.TemporaryDirectory(prefix="aica-linux-") as d:
        l = Linux(Path(d), programm, abbild)
        try:
            code, _, aus = l.befehl(
                "test \"$(id -u)\" = 1000 && python3 --version && node --version && grep -q '^CapEff:[[:space:]]*0*$' /proc/self/status "
                "&& ! grep -qE ' (9p|virtiofs|drvfs) ' /proc/mounts && ! timeout 4 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null "
                f"&& {{ {probe}; }} && echo dicht", 240)
            if code or not aus.rstrip().endswith("dicht"):
                raise LinuxFehler(sprache.t("Das Linux hat die Prüfung nicht bestanden und bleibt deshalb aus: {0}", aus[-300:]))
            return l.warnung
        finally:
            l.weg()


def entfernen() -> str:
    """Alle Container und das Abbild löschen. WSL selbst bleibt, andere Programme könnten es brauchen."""
    programm = motor()
    if not programm:
        raise LinuxFehler(sprache.t("Weder WSL-Container noch Docker sind gerade erreichbar. Gelöscht wurde nichts."))
    ids = re.findall(r"\b[0-9a-f]{12,64}\b", _kurz([programm, "container", "list", "--all", "--quiet", "--filter", f"label={MARKE}=1"])[1])
    if ids:
        _kurz([programm, "container", "rm", "-f", *ids])
    for a in (linuxdatenbank.ABBILD, ABBILD):
        _abbild_weg(programm, a)
    return (sprache.t("Das Linux ist gelöscht. WSL selbst bleibt in Windows, weil andere Programme es brauchen könnten.")
            if _ist_wslc(programm) else sprache.t("Das Linux ist gelöscht."))


def _abbild_weg(programm: str, abbild: str) -> None:
    code, text = _kurz([programm, "image", "rm", "-f", abbild], 120)
    if code and _kurz([programm, "image", "inspect", abbild])[0] == 0:
        raise LinuxFehler(sprache.t("Das Linux ließ sich nicht löschen: {0}", text[-300:]))


def datenbanken_entfernen() -> str:
    programm = motor()
    if not programm:
        raise LinuxFehler(sprache.t("Weder WSL-Container noch Docker sind gerade erreichbar. Gelöscht wurde nichts."))
    _abbild_weg(programm, linuxdatenbank.ABBILD)
    return sprache.t("Die Datenbanken sind gelöscht, das Linux bleibt.")


# ---------------------------------------------------------------- Kopie des Projekts

def _verweis(p: Path) -> bool:
    return p.is_symlink() or bool(getattr(os.path, "isjunction", lambda _: False)(p))


def dateien(ordner: Path) -> tuple[dict[str, tuple[int, int]], list[str]]:
    """→ ({Pfad: (Zeit, Größe)}, ausgelassen). Verweise, große Nebenordner und Zugangsdaten bleiben draußen."""
    da, ausgelassen = {}, []
    for d, dirs, files in os.walk(ordner):
        rel = Path(d).relative_to(ordner)
        for n in list(dirs):
            if n in NICHT_KOPIEREN or _verweis(Path(d) / n):
                dirs.remove(n)
                if n not in ("__pycache__", ".aica", ".mypy_cache", ".pytest_cache"):
                    ausgelassen.append((rel / n).as_posix() + "/")
        for n in files:
            p, name = Path(d) / n, (rel / n).as_posix()
            if GEHEIM.match(n) and not UNGEHEIM.match(n) or _verweis(p) or not p.is_file():
                ausgelassen.append(name)
                continue
            try:
                st = p.stat()
            except OSError:
                ausgelassen.append(name)
                continue
            da[name] = (st.st_mtime_ns, st.st_size)
    offen = set(sperre.ohne(ordner, da))
    ausgelassen += [n for n in da if n not in offen]
    return {n: v for n, v in da.items() if n in offen}, ausgelassen


def windows_zeilenenden(ordner: Path) -> set[str]:
    """Dateien, die nur auf diesem PC Windows-Zeilenenden haben: Git für Windows setzt sie beim Auschecken, im Repository steht LF.

    Im Linux gäbe es dort LF. Mit CRLF scheitern Shell-Skripte, und Linter melden jede Zeile (gesehen 27.12.2026: prettier in
    ioBroker.kecontact, 3624 Fehler, die es im Projekt nicht gibt)."""
    try:
        r = gitsicher.run(["ls-files", "--eol", "-z"], ordner, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return set()
    if r.returncode:
        return set()
    out = set()
    for z in _text(r.stdout).split("\0"):
        info, _, name = z.partition("\t")                       # „i/lf w/crlf attr/text=auto eol=crlf“
        if info.startswith("i/lf") and "w/crlf" in info and "eol=crlf" not in info:
            out.add(name)
    return out


def _text(x) -> str:
    return x.decode("utf-8", "replace") if isinstance(x, bytes) else x or ""


def packen(ordner: Path, namen, ziel, lf=frozenset()) -> list[str]:
    """Dateien als tar nach `ziel` schreiben, die in `lf` mit Linux-Zeilenenden. → nicht lesbare Dateien"""
    fehlt, ordner_da = [], set()

    def kopf(name, art, groesse=0, zeit=0.0):
        t = tarfile.TarInfo(name)
        t.type, t.uid, t.gid, t.size, t.mode, t.mtime = art, 1000, 1000, groesse, 0o755, zeit    # Windows kennt kein „ausführbar“
        return t

    with tarfile.open(fileobj=ziel, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in namen:
            try:
                zeit, inhalt = (ordner / name).stat().st_mtime, (ordner / name).read_bytes()
            except OSError:                              # zum Beispiel von einem anderen Programm gesperrt
                fehlt.append(name)
                continue
            if name in lf:
                inhalt = inhalt.replace(b"\r\n", b"\n")
            for eltern in reversed(Path(name).parents[:-1]):
                e = eltern.as_posix()
                if e not in ordner_da:
                    ordner_da.add(e)
                    tar.addfile(kopf(e, tarfile.DIRTYPE, zeit=time.time()))
            tar.addfile(kopf(name, tarfile.REGTYPE, len(inhalt), zeit), BytesIO(inhalt))
    return fehlt


# ---------------------------------------------------------------- Das Linux selbst

_LEBEND: dict[str, str] = {}           # Name → Programm: beim Beenden der App wegwerfen


@atexit.register
def alle_weg() -> None:
    for name, programm in list(_LEBEND.items()):
        _kurz([programm, "container", "rm", "-f", name], 15)
        _LEBEND.pop(name, None)


class Linux:
    """Container eines Projekts. Er bleibt zwischen den Befehlen bestehen, damit Installiertes erhalten bleibt."""

    def __init__(self, ordner: Path, programm: str, abbild: str = ABBILD):
        self.ordner, self.programm, self.abbild = Path(ordner), programm, abbild
        self.name = ""                                   # Container ohne Netz, „“: keiner da
        self.kopiert: dict[str, tuple[int, int]] = {}    # Stand der Dateien, die drinnen liegen
        self.ausgelassen: list[str] = []
        self.warnung = ""
        self.neu = False                                 # dieser Befehl lief in einem frischen Container, obwohl es vorher einen gab

    # ---------- Container ----------
    def _starten(self, netz: bool) -> str:
        name = f"{MARKE}-{secrets.token_hex(6)}"
        warten = f'touch /tmp/lebt; while [ -n "$(find /tmp/lebt -mmin -{RUHE})" ]; do sleep 20; done'
        args = ["run", "-d", "--name", name, "--label", f"{MARKE}=1", "--user", "1000:1000", "--cap-drop", "ALL",
                "--memory", SPEICHER, "--cpus", str(min(4, os.cpu_count() or 1)), "--ulimit", "nproc=1024",
                "--network", "bridge" if netz else "none",
                "--env", f"PATH={SUCHPFAD}", "--env", "NPM_CONFIG_PREFIX=/home/aica/.local",
                # Sonst nimmt Python nach einer schnellen Änderung gleicher Länge noch die alte Fassung aus __pycache__
                "--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONUNBUFFERED=1", "--env", "CI=1", "--env", "NO_COLOR=1",
                "--env", "PIP_DISABLE_PIP_VERSION_CHECK=1",
                *([] if _ist_wslc(self.programm) else ["--memory-swap", SPEICHER, "--security-opt", "no-new-privileges"]),
                self.abbild, "bash", "-c", warten]
        _LEBEND[name] = self.programm
        code, text = _kurz([self.programm, *args], 180)
        if code:
            self._wegwerfen(name)
            raise LinuxFehler(sprache.t("Das Linux ließ sich nicht starten: {0}", _gescheitert(f"Start {'mit' if netz else 'ohne'} Netz", text)))
        if _ist_wslc(self.programm):
            self._ohne_auslagern(text)
        return name

    def _ohne_auslagern(self, text: str) -> None:
        """wslc kennt --memory-swap nicht und lässt Auslagern unbegrenzt zu: Ein gieriges Programm würde dann nie gestoppt,
        sondern füllte die Platte (gemessen 27.12.2026: 1546 MB ausgelagert bei 512 MB Grenze)."""
        m = re.search(r"\b[0-9a-f]{12,64}\b", text)
        skript = (f"for f in /sys/fs/cgroup/docker/{m[0]}*/memory.swap.max /sys/fs/cgroup/*/docker-{m[0]}*/memory.swap.max; do "
                  "[ -f $f ] && echo 0 > $f && read w < $f && echo grenze=$w; done") if m else ""
        aus = _kurz([self.programm, "system", "session", "run", "/bin/sh", "-c", skript])[1] if skript else ""
        if "grenze=0" not in aus:
            _gescheitert("Speichergrenze setzen", aus)
        self.warnung = "" if "grenze=0" in aus else sprache.t(
            "Die Speichergrenze ließ sich nicht setzen: Ein Programm mit sehr hohem Speicherbedarf kann den PC bremsen.")

    def _wegwerfen(self, name: str) -> None:
        if name:
            _kurz([self.programm, "container", "rm", "-f", name], 60)
            _LEBEND.pop(name, None)

    def weg(self) -> None:
        name, self.name, self.kopiert = self.name, "", {}
        self._wegwerfen(name)

    def _bereit(self) -> None:
        """Container starten, falls keiner (mehr) läuft."""
        self.neu = False
        if self.name and _kurz([self.programm, "exec", self.name, "touch", "/tmp/lebt"])[0] == 0:
            return
        self.neu = bool(self.name)
        self.weg()
        self.name = self._starten(netz=False)

    # ---------- Dateien hinein ----------
    def _angleichen(self) -> None:
        """Geänderte Dateien des Projekts hineinkopieren, gelöschte drinnen löschen."""
        da, self.ausgelassen = dateien(self.ordner)
        neu = [n for n, s in da.items() if self.kopiert.get(n) != s]
        if sum(da[n][1] for n in neu) > PROJEKT_MAX:
            raise LinuxFehler(sprache.t("Das Projekt ist für das Linux zu groß (mehr als {0} MB ohne node_modules und .git).", PROJEKT_MAX // 1024 ** 2))
        weg = [n for n in self.kopiert if n not in da]
        for i in range(0, len(weg), 50):
            _kurz([self.programm, "exec", "-w", "/projekt", self.name, "rm", "-f", "--", *weg[i:i + 50]])
        if neu:
            with tempfile.TemporaryFile() as f:
                fehlt = packen(self.ordner, neu, f, windows_zeilenenden(self.ordner))
                f.seek(0)
                code, text = _kurz([self.programm, "container", "cp", "-", f"{self.name}:/projekt"], 300, f)
            if code:
                self.weg()
                raise LinuxFehler(sprache.t("Das Projekt ließ sich nicht ins Linux kopieren: {0}",
                                            _gescheitert("Projekt hineinkopieren", text)))
            self.ausgelassen += fehlt
            for n in fehlt:
                da.pop(n)
        self.kopiert = da

    def _tmp(self, name: str, befehl: str) -> None:
        code, text = _kurz([self.programm, "exec", "-u", "1000:1000", name, "bash", "-c", befehl], 120)
        if code:                                         # eine Datei, die sich gerade ändert, ist kein Grund zum Abbrechen
            _gescheitert("/tmp mitnehmen", text)

    def _umziehen(self, von: str, nach: str, zurueck: bool = False) -> None:
        """Projektkopie, Installiertes und /tmp von einem Container in den anderen.

        Über eine Datei statt über eine Pipe: wslc fragt vor dem Hineinkopieren nach der Größe der Eingabe, und die kennt
        eine Pipe nicht. Dann kommt nur ein Teil oder gar nichts an (gesehen 27.12.2026, wslc 3.0.5). Die Datei wird nie
        ausgepackt und verschwindet beim Schließen."""
        self._tmp(von, _TMP_PACKEN.format(nur="-cnewer /tmp/umzug " if zurueck else ""))
        for quelle, ziel in (("/projekt", "/"), ("/home/aica", "/home")):
            with tempfile.TemporaryFile() as f:
                self._kopieren(f"{von}:{quelle}", "-", stdin=subprocess.DEVNULL, stdout=f, groesse=f)
                f.seek(0)
                self._kopieren("-", f"{nach}:{ziel}", stdin=f, stdout=subprocess.DEVNULL)
        self._tmp(nach, _TMP_AUSPACKEN)

    def _kopieren(self, quelle: str, ziel: str, stdin, stdout, groesse=None) -> None:
        with tempfile.TemporaryFile() as fehler:
            p = subprocess.Popen([self.programm, "container", "cp", quelle, ziel], stdin=stdin, stdout=stdout, stderr=fehler,
                                 creationflags=NO_WINDOW)
            ende, grund = time.monotonic() + 300, ""
            while not grund:
                try:
                    p.wait(0.2)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() > ende:
                        grund = "nach 300 s abgebrochen"
                    elif groesse and os.fstat(groesse.fileno()).st_size > UMZUG_MAX:
                        grund = f"mehr als {UMZUG_MAX // GB} GB"
            if grund:
                p.kill()
                p.wait()
            elif p.returncode:
                fehler.seek(0)
                grund = fehler.read().decode("utf-8", "replace").strip() or f"Rückgabewert {p.returncode}"
        if grund:
            raise LinuxFehler(sprache.t("Das Kopieren zwischen den beiden Linux ist gescheitert: {0}",
                                        _gescheitert(f"Umzug {quelle} -> {ziel}", grund)))

    # ---------- Befehl ----------
    def befehl(self, text: str, sekunden: int = 180, netz: bool = False,
               stopp: Callable[[], bool] = lambda: False) -> tuple[int, bool, str]:
        """→ (Rückgabewert, Zeit abgelaufen, Ausgabe). `netz` nur nach Zustimmung des Nutzers setzen."""
        sekunden = max(1, min(int(sekunden), ZEIT_MAX))
        self._bereit()
        self._angleichen()
        if not netz:
            return self._ausfuehren(self.name, text, sekunden, stopp)
        zweiter = self._starten(netz=True)
        try:
            self._umziehen(self.name, zweiter)
            _kurz([self.programm, "exec", self.name, "bash", "-c", "rm -f /home/aica/.aica-tmp.tar; touch /tmp/vorher"])
            ergebnis = self._ausfuehren(zweiter, text, sekunden, stopp)
            if zweiter in _LEBEND:                       # sonst hing der Befehl und der Container musste weg
                try:
                    self._umziehen(zweiter, self.name, zurueck=True)
                except LinuxFehler:
                    self.weg()                           # womöglich halb kopiert: beim nächsten Befehl frisch anfangen
                    raise
            return ergebnis
        finally:
            self._wegwerfen(zweiter)

    def _ausfuehren(self, name: str, text: str, sekunden: int, stopp) -> tuple[int, bool, str]:
        t0 = time.monotonic()
        p = subprocess.Popen([self.programm, "exec", "-u", "1000:1000", "-w", "/projekt", name, "bash", "-c",
                              'touch /tmp/lebt /tmp/vorher; exec timeout -k 5 "$2" bash -c "$1"', "aica", text, str(sekunden)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        ausgabe = programme.Ausgabe(p.stdout)
        while True:
            try:
                code = p.wait(0.2)
                break
            except subprocess.TimeoutExpired:
                gestoppt = stopp()
                if gestoppt or time.monotonic() - t0 > sekunden + 20:
                    # Den Klienten zu beenden, reicht nicht: Drinnen liefe alles weiter
                    self._wegwerfen(name)
                    if name == self.name:
                        self.name, self.kopiert = "", {}
                    p.kill()
                    p.wait()
                    if gestoppt:
                        raise Abgebrochen from None
                    return 124, True, ausgabe.fertig().decode("utf-8", "replace")
        abgelaufen = code in (124, 137) and time.monotonic() - t0 >= sekunden
        return code, abgelaufen, ausgabe.fertig().decode("utf-8", "replace")

    def geaendert(self) -> list[str]:
        """Dateien, die der letzte Befehl in der Kopie angelegt oder geändert hat (nur Namen)."""
        if not self.name:
            return []
        code, aus = _kurz([self.programm, "exec", "-w", "/projekt", self.name, "bash", "-c",
                           "find . \\( -name node_modules -o -name __pycache__ -o -name .pytest_cache -o -name .git \\) -prune "
                           "-o -type f -newer /tmp/vorher -print 2>/dev/null | head -200"])
        return sorted(z[2:] for z in aus.splitlines() if z.startswith("./")) if code == 0 else []

    def holen(self, name: str) -> bytes:
        """Inhalt einer Datei aus der Projektkopie. Als base64, weil die Ausgabe von wslc und Docker für Text gedacht ist."""
        if not self.name:
            raise LinuxFehler(sprache.t("Das Linux läuft nicht mehr, seine Dateien sind weg."))
        code, aus = _kurz([self.programm, "exec", "-u", "1000:1000", "-w", "/projekt", self.name, "bash", "-c",
                           'touch /tmp/lebt; [ -f "$1" ] || { echo "<fehlt>"; exit 0; }; [ "$(stat -Lc %s -- "$1")" -le "$2" ] || { echo "<gross>"; exit 0; }; '
                           'echo "<b64:$(base64 -w0 -- "$1")>"', "aica", f"./{name}", str(HOLEN_MAX)], 120)
        if "<fehlt>" in aus:
            raise LinuxFehler(sprache.t("Im Linux gibt es {0} nicht.", name))
        if "<gross>" in aus:
            raise LinuxFehler(sprache.t("{0} ist zu groß (mehr als {1} MB).", name, HOLEN_MAX // 1024 ** 2))
        m = re.search(r"<b64:([A-Za-z0-9+/=]*)>", aus)
        if code or not m:
            raise LinuxFehler(sprache.t("{0} ließ sich nicht aus dem Linux lesen: {1}", name, _gescheitert("Datei holen", aus)))
        return base64.b64decode(m[1], validate=True)


def fuer(ordner: Path, abbild: str = ABBILD) -> Linux:
    """Linux für dieses Projekt. Wirft LinuxFehler, wenn es hier nicht geht."""
    zu_weit = broad_folder(ordner)
    if zu_weit:
        raise LinuxFehler(sprache.t("Das geht nur mit einem eigenen Projektordner, nicht mit „{0}“.", zu_weit))
    programm = motor()
    if not programm:
        raise LinuxFehler(sprache.t("Weder WSL-Container noch Docker sind gerade erreichbar."))
    return Linux(ordner, programm, abbild)
