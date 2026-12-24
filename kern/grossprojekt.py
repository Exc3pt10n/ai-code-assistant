"""Großes Testprojekt für den Modellvergleich (Umfang „groß“).

Drei Aufgaben an einem echten, offenen Projekt mit vielen Dateien. Damit messen wir, ob die App in großen
Projekten so gut arbeitet wie in kleinen.

Gewählt ist **Pygments 2.21.0** (Syntax-Hervorhebung in Python):
- Lizenz BSD-2-Clause (darf heruntergeladen, verändert und für Tests genutzt werden),
- 2.796 Dateien im Archiv, Download nur ca. 5 MB,
- reines Python ohne Abhängigkeiten – die Prüfungen brauchen nur die Standardbibliothek und das Projekt selbst,
- klare Schichten (Token → Lexer-Maschine → Filter → Formatter/Stile), so dass man das Projekt verstehen muss,
- viele eigene Tests: über 2.000 „Golden“-Dateien (Eingabe + erwartete Token), die ohne pytest laufen.
Pygments wird nicht mit der App ausgeliefert, sondern beim ersten Lauf in den Datenordner geladen.

Ablauf: `bereitstellen()` lädt das Archiv (fest auf Tag und Commit gepinnt), prüft die SHA-256-Prüfsumme,
entpackt sicher (keine absoluten Pfade, kein `..`, keine Verknüpfungen) und hebt das Ergebnis auf. Jede Aufgabe
bekommt eine Kopie, in die ihr „Eingriff“ eingebaut wird – das Original bleibt unverändert.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Callable

from . import aufgaben, sprache
from .config import data_dir

PROJEKT = {
    "name": "Pygments",
    "version": "2.21.0",
    "lizenz": "BSD-2-Clause",
    "url": "https://codeload.github.com/pygments/pygments/tar.gz/refs/tags/2.21.0",
    "commit": "a43b45dcf081b6010c6ab4428f149f7f6d2499c4",
    "dateien": 2796,
    "bytes": 5_155_533,           # ungefähr; GitHub packt das Archiv selbst
    # SHA-256 über den Inhalt: alle Dateien nach Pfad sortiert, je „Pfad \0 Länge \0 Bytes“. GitHub garantiert
    # nicht, dass die gepackten Bytes eines Archivs gleich bleiben (gzip kann sich ändern), der Inhalt eines
    # Tags dagegen schon. Darum ist diese Prüfsumme die verbindliche.
    "inhalt_sha256": "61e0790e910d88c906b2761cd4338bfbfb8f05cc9e5499b61c8b6f3bcc94b605",
    # SHA-256 der Archivdatei selbst – wird zusätzlich geprüft, wenn eingetragen.
    "archiv_sha256": None,
}

HERE = Path(__file__).with_name("aufgaben_gross")
GEMEINSAM = "_pruefung_gemeinsam.py"     # Prüfwerkzeug für alle drei Aufgaben (Projekttests ohne pytest)
BASIS = "_pruefung_basis.json"            # welche Projekttests auf dem Original grün sind
MAX_BYTES = 300_000_000                   # Schutz vor „Archivbomben“
MAX_DATEIEN = 20_000


class NichtVerfuegbar(Exception):
    """Testprojekt kann nicht bereitgestellt werden (z. B. kein Netz) – Aufgaben gelten als „übersprungen“."""


def titel() -> str:
    return f"{PROJEKT['name']} {PROJEKT['version']}"


def mb(n: float) -> str:
    return sprache.zahl(f"{n / 1_000_000:.1f}")


def hinweis() -> str:
    dateien = sprache.tausend(PROJEKT["dateien"])
    return (sprache.t("{0} (Syntax-Hervorhebung in Python, Lizenz {1}, {2} Dateien) – wird beim ersten Lauf "
              "heruntergeladen (ca. {3} MB)", titel(), PROJEKT['lizenz'], dateien, mb(PROJEKT['bytes'])))


def ordner() -> Path:
    return data_dir() / "testprojekte" / f"pygments-{PROJEKT['version']}"


def _marke(ziel: Path) -> Path:
    return ziel / "fertig.json"


def bereit(ziel: Path | None = None) -> bool:
    ziel = ziel or ordner()
    try:
        m = json.loads(_marke(ziel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return m.get("inhalt_sha256") == PROJEKT["inhalt_sha256"] and (ziel / "projekt").is_dir()


def projekt_ordner(ziel: Path | None = None) -> Path:
    return (ziel or ordner()) / "projekt"


# ---------------------------------------------------------------- sicheres Entpacken

def _sicherer_pfad(name: str) -> PurePosixPath | None:
    """Pfad im Archiv ohne den obersten Ordner; None für den obersten Ordner selbst. Wirft ValueError,
    wenn der Pfad aus dem Zielordner hinauszeigen könnte."""
    if "\\" in name or "\0" in name:
        raise ValueError(sprache.t("unzulässiger Pfad im Archiv: {0}", repr(name)))
    p = PurePosixPath(name)
    if p.is_absolute() or name.startswith("/") or (p.parts and ":" in p.parts[0]):
        raise ValueError(sprache.t("absoluter Pfad im Archiv: {0}", repr(name)))
    teile = [t for t in p.parts if t not in ("", ".")]
    if any(t == ".." for t in teile):
        raise ValueError(sprache.t("Pfad mit „..“ im Archiv: {0}", repr(name)))
    if any(":" in t for t in teile):
        raise ValueError(sprache.t("unzulässiger Pfad im Archiv: {0}", repr(name)))
    if len(teile) <= 1:
        return None
    return PurePosixPath(*teile[1:])


def sicher_entpacken(archiv: Path, ziel: Path) -> tuple[str, int]:
    """Entpackt ein .tar.gz nach `ziel` (oberster Ordner im Archiv wird weggelassen).
    Nur normale Dateien und Ordner; absolute Pfade, `..`, Verknüpfungen und Geräte werden abgelehnt.
    Liefert (SHA-256 über den Inhalt, Anzahl Dateien)."""
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    basis = ziel.resolve()
    oben = None
    teile: dict[str, str] = {}
    gesamt = 0
    with tarfile.open(archiv, "r:gz") as tf:
        for m in tf:
            erster = PurePosixPath(m.name).parts[0] if m.name else ""
            if oben is None:
                oben = erster
            rel = _sicherer_pfad(m.name)
            if erster != oben:
                raise ValueError(sprache.t("Archiv hat mehr als einen obersten Ordner: {0}", repr(m.name)))
            if m.issym() or m.islnk():
                raise ValueError(sprache.t("Verknüpfung im Archiv abgelehnt: {0}", repr(m.name)))
            if m.isdir():
                continue
            if not m.isfile():
                raise ValueError(sprache.t("unzulässiger Eintrag im Archiv: {0}", repr(m.name)))
            if rel is None:
                raise ValueError(sprache.t("Datei auf oberster Ebene im Archiv: {0}", repr(m.name)))
            gesamt += m.size
            if gesamt > MAX_BYTES or len(teile) >= MAX_DATEIEN:
                raise ValueError(sprache.t("Archiv ist zu groß"))
            f = ziel.joinpath(*rel.parts)
            if not f.resolve().is_relative_to(basis):
                raise ValueError(sprache.t("Pfad zeigt aus dem Zielordner: {0}", repr(m.name)))
            src = tf.extractfile(m)
            daten = src.read() if src else b""
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(daten)
            teile[rel.as_posix()] = hashlib.sha256(daten).hexdigest() + str(len(daten))
    return inhalt_sha256_von(ziel), len(teile)


def inhalt_sha256_von(wurzel: Path) -> str:
    """SHA-256 über alle Dateien unter `wurzel`, nach Pfad sortiert (unabhängig von der gzip-Packung)."""
    h = hashlib.sha256()
    wurzel = Path(wurzel)
    pfade = sorted(p.relative_to(wurzel).as_posix() for p in wurzel.rglob("*") if p.is_file())
    for rel in pfade:
        daten = (wurzel / rel).read_bytes()
        h.update(rel.encode("utf-8") + b"\0" + str(len(daten)).encode() + b"\0")
        h.update(daten)
    return h.hexdigest()


# ---------------------------------------------------------------- Herunterladen

def bereitstellen(fortschritt: Callable[[str], None] | None = None, ziel: Path | None = None,
                  timeout: float = 60) -> Path:
    """Sorgt dafür, dass das Testprojekt entpackt im Datenordner liegt, und liefert dessen Ordner.
    Lädt nur beim ersten Mal. Wirft NichtVerfuegbar mit einer deutschen Meldung, wenn es nicht klappt."""
    ziel = Path(ziel or ordner())
    if bereit(ziel):
        return projekt_ordner(ziel)
    melde = fortschritt or (lambda _t: None)
    ziel.mkdir(parents=True, exist_ok=True)
    archiv = ziel / "archiv.tar.gz"
    if not archiv.is_file():
        teil = ziel / "archiv.tar.gz.teil"
        melde(sprache.t("Lade Testprojekt {0} … ({1} MB)", titel(), mb(PROJEKT['bytes'])))
        req = urllib.request.Request(PROJEKT["url"], headers={"User-Agent": "AI-Code-Assistant"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r, open(teil, "wb") as out:
                gesamt = int(r.headers.get("Content-Length") or 0) or PROJEKT["bytes"]
                geladen, zuletzt = 0, 0.0
                while True:
                    block = r.read(256 * 1024)
                    if not block:
                        break
                    out.write(block)
                    geladen += len(block)
                    if geladen > MAX_BYTES:
                        raise NichtVerfuegbar(sprache.t("Download des Testprojekts ist unerwartet groß – abgebrochen."))
                    if time.monotonic() - zuletzt > 0.5:
                        zuletzt = time.monotonic()
                        melde(sprache.t("Lade Testprojekt {0} … ({1} von {2} MB)", titel(), mb(geladen), mb(gesamt)))
        except NichtVerfuegbar:
            teil.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            teil.unlink(missing_ok=True)
            grund = getattr(e, "reason", None) or e
            raise NichtVerfuegbar(sprache.t("Testprojekt {0} konnte nicht geladen werden (keine Internetverbindung? – {1})", titel(), grund)) from e
        teil.replace(archiv)
    if PROJEKT.get("archiv_sha256"):
        h = hashlib.sha256(archiv.read_bytes()).hexdigest()
        if h != PROJEKT["archiv_sha256"]:
            archiv.unlink(missing_ok=True)
            raise NichtVerfuegbar(sprache.t("Testprojekt {0}: Prüfsumme des Archivs stimmt nicht – Download beschädigt oder verändert.", titel()))
    melde(sprache.t("Entpacke Testprojekt {0} …", titel()))
    neu = ziel / "projekt.neu"
    shutil.rmtree(neu, ignore_errors=True)
    try:
        summe, _n = sicher_entpacken(archiv, neu)
    except (ValueError, tarfile.TarError, OSError, EOFError) as e:
        shutil.rmtree(neu, ignore_errors=True)
        archiv.unlink(missing_ok=True)
        raise NichtVerfuegbar(sprache.t("Testprojekt {0} ließ sich nicht entpacken ({1})", titel(), e)) from e
    if summe != PROJEKT["inhalt_sha256"]:
        shutil.rmtree(neu, ignore_errors=True)
        archiv.unlink(missing_ok=True)
        raise NichtVerfuegbar(sprache.t("Testprojekt {0}: Prüfsumme des Inhalts stimmt nicht – Download beschädigt oder verändert.", titel()))
    shutil.rmtree(projekt_ordner(ziel), ignore_errors=True)
    neu.replace(projekt_ordner(ziel))
    archiv.unlink(missing_ok=True)       # entpackt reicht; spart Platz
    _marke(ziel).write_text(json.dumps({"inhalt_sha256": summe, "url": PROJEKT["url"],
                                        "zeit": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
    return projekt_ordner(ziel)


def vorbereiten(tasks: list[dict], emit: Callable[[dict], None] | None = None) -> str | None:
    """Für den Modellvergleich: Projekt bereitstellen, Fortschritt melden. Klappt es nicht, bekommen alle
    Aufgaben einen Grund („fehlt“) und gelten als übersprungen. Liefert den Grund oder None."""
    def melde(text: str):
        if emit:
            emit({"type": "compare", "phase": "testprojekt", "text": text})
    try:
        bereitstellen(melde)
        grund = None
    except NichtVerfuegbar as e:
        grund = str(e)
    for t in tasks:
        t["fehlt"] = grund
    return grund


# ---------------------------------------------------------------- Aufgaben

def load() -> list[dict]:
    """Die drei Aufgaben (ohne Download – nur die Beschreibungen)."""
    tasks = []
    for d in sorted(HERE.iterdir()):
        meta = d / "aufgabe.json"
        if not meta.is_file():
            continue
        t = json.loads(meta.read_text(encoding="utf-8"))
        t.update(id=d.name, gross=True, ordner=str(d))
        t["prompt"] = aufgaben.auftragstext(t)
        tasks.append(t)
    return tasks


def eingriff_anwenden(files: dict[str, bytes], task: dict) -> dict[str, bytes]:
    """Baut den Startstand: Ersetzungen aus „eingriff“ in einer Kopie (jede muss genau einmal passen)."""
    files = dict(files)
    for e in task.get("eingriff") or []:
        alt, neu = e["alt"].encode("utf-8"), e["neu"].encode("utf-8")
        inhalt = files[e["datei"]]
        if inhalt.count(alt) != 1:
            raise ValueError(f"Eingriff passt nicht genau einmal in {e['datei']}")
        files[e["datei"]] = inhalt.replace(alt, neu)
    return files


def original_files(ziel: Path | None = None) -> dict[str, bytes]:
    wurzel = projekt_ordner(ziel)
    out = {}
    for p in sorted(wurzel.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            out[p.relative_to(wurzel).as_posix()] = p.read_bytes()
    return out


def start_files(task: dict, ziel: Path | None = None) -> dict[str, bytes]:
    """Startstand einer Aufgabe als {Pfad: Bytes} (Bytes, damit nichts umkodiert wird)."""
    if not bereit(ziel):
        bereitstellen(ziel=ziel)
    return eingriff_anwenden(original_files(ziel), task)


def missing_runtime(task: dict) -> str | None:
    return task.get("fehlt")


def basis(python_cmd: list[str], no_window: int = 0, ziel: Path | None = None) -> str:
    """Welche Projekttests auf dem unveränderten Original grün sind (einmal je Rechner, zwischengespeichert).
    So zählt die Prüfung nur echte Rückschritte – nicht Tests, die hier ohnehin nicht laufen."""
    ziel = Path(ziel or ordner())
    werkzeug = (HERE / GEMEINSAM).read_text(encoding="utf-8")
    schluessel = hashlib.sha256((PROJEKT["inhalt_sha256"] + werkzeug).encode("utf-8")).hexdigest()
    datei = ziel / "basis.json"
    try:
        b = json.loads(datei.read_text(encoding="utf-8"))
        if b.get("schluessel") == schluessel:
            return json.dumps(b, ensure_ascii=False)
    except (OSError, ValueError):
        pass
    if not bereit(ziel):
        bereitstellen(ziel=ziel)
    tmp = ziel / "basis_lauf"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        (tmp / GEMEINSAM).write_text(werkzeug, encoding="utf-8")
        aus = tmp / "ergebnis.json"
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([*python_cmd, GEMEINSAM, "--basis", str(projekt_ordner(ziel)), str(aus)], cwd=str(tmp),
                           capture_output=True, text=True, timeout=900, encoding="utf-8", errors="replace",
                           creationflags=no_window, env=env)
        if r.returncode != 0 or not aus.is_file():
            raise RuntimeError(sprache.t("Basislauf der Projekttests fehlgeschlagen: {0}", (r.stdout + r.stderr)[-400:]))
        b = json.loads(aus.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    b["schluessel"] = schluessel
    datei.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
    return json.dumps(b, ensure_ascii=False)


def check_files(task: dict, python_cmd: list[str], no_window: int = 0, ziel: Path | None = None) -> dict[str, str]:
    files = aufgaben.check_files(task)
    files[GEMEINSAM] = (HERE / GEMEINSAM).read_text(encoding="utf-8")
    files[BASIS] = basis(python_cmd, no_window, ziel)
    return files


def grade_ex(task: dict, dest: Path, python_cmd: list[str], no_window: int = 0,
             ziel: Path | None = None) -> tuple[bool, str, float]:
    """Wie aufgaben.grade_ex (versteckte Prüfung hineinkopieren, ausführen, entfernen), nur mit dem
    gemeinsamen Prüfwerkzeug, dem Basislauf und längerem Zeitlimit."""
    try:
        files = check_files(task, python_cmd, no_window, ziel)
    except (NichtVerfuegbar, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        return False, sprache.t("Prüfung nicht ausführbar: {0}", e)[:300], 0.0
    return aufgaben.grade_ex({**task, "_dateien": files}, dest, python_cmd, no_window)
