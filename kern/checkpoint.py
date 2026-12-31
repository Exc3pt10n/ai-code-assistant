"""Sicherungspunkt vor jeder Aufgabe.

„Rückgängig“ in der Änderungskarte deckt nur Dateien ab, die das Modell selbst geschrieben hat.
Befehle (Tests, Formatierer, Skripte, git …) können aber ebenfalls Dateien verändern oder löschen.
Deshalb hält AI Code Assistant vor jeder Aufgabe den Stand aller Projektdateien fest – in einem
eigenen, versteckten Git-Speicher im Datenordner. Das Projekt (und ein eventuell vorhandenes
eigenes .git) wird dabei nicht angefasst.

Git speichert nur, was sich geändert hat; ein Sicherungspunkt kostet nach dem ersten Mal meist
nur Millisekunden. Dateien, die per .gitignore ausgeschlossen sind, und typische Bau-/Paketordner
werden nicht gesichert und beim Wiederherstellen auch nicht angefasst, ebenso gesperrte Ordner (sperre.py) – maßgeblich ist, was beim Anlegen
ausgeschlossen war, auch wenn sich die .gitignore danach geändert hat.

Dateien werden Byte für Byte gesichert. Bis 0.27.2 wandelte git sie dabei nach .gitattributes um (Zeilenenden …);
solche alten Sicherungspunkte bleiben benutzbar, siehe _modus.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import gitsicher, sperre, sprache
from .config import data_dir

KEEP = 120                    # (zwei je Auftrag: davor und danach) so viele Sicherungspunkte je Projekt behalten
MAX_FILES = 20000             # größere Projekte: kein Sicherungspunkt (würde zu lange dauern)
EXCLUDE = """.git/
node_modules/
.venv/
venv/
env/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
.tox/
dist/
build/
target/
bin/
obj/
.gradle/
.idea/
.vs/
*.log
"""
FEHLT = "nicht gesichert: "   # letzte Zeile im Sicherungspunkt: Dateien, die sich damals nicht lesen ließen
AUSSEN = "ausgeschlossen: "    # Zeile im Sicherungspunkt: was damals da, aber per .gitignore ausgeschlossen war
ROH = "* -text -filter -ident -working-tree-encoding\n"      # Bytes genau so sichern, wie sie sind (vor .gitattributes)
MAIL, MAIL_ALT = "roh@localhost", "kern@localhost"         # Autor: daran ist die Art des Sicherungspunkts zu erkennen
AUFRAEUMEN = 24 * 3600        # höchstens so oft (Sekunden) gelöschte Sicherungspunkte endgültig entfernen
LOCK_ALT = 300                # so viele Sekunden alt ist eine Sperrdatei von git nur noch ein Rest
_LOCK = threading.Lock()
_alt = False                  # gerade mit einem Sicherungspunkt der alten Art arbeiten? Nur unter _LOCK, siehe _modus
_SHA = re.compile(r"^[0-9a-f]{40}$")


class CheckpointError(Exception):
    pass


def _store(root: Path) -> Path:
    key = hashlib.sha1(str(Path(root).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return data_dir() / "sicherungspunkte" / key


def _git(root: Path, *args: str, timeout: int = 120, check: bool = True, eingabe: bytes = b"",
         baum: Path | None = None, index: str = "", roh: bool = False):
    """baum: anderer Arbeitsordner; index: anderer Index; roh: Ausgabe als Bytes."""
    store = _store(root)
    env = dict(GIT_OBJECT_DIRECTORY=str(store / "objects"),
               GIT_INDEX_FILE=str(store / (index or ("index" if _alt else "index-roh"))),
               GIT_AUTHOR_NAME="AI Code Assistant", GIT_AUTHOR_EMAIL=MAIL,
               GIT_COMMITTER_NAME="AI Code Assistant", GIT_COMMITTER_EMAIL="kern@localhost", GIT_CONFIG_COUNT="0")
    try:
        # „add“ lässt Unterordner mit eigenem Git-Projekt aus, wenn dort Programme starten würden (gitsicher)
        r = gitsicher.run(["-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.quotepath=false",
                           "-c", "core.longpaths=true", *args], baum or root, speicher=store / "alt" if _alt else store,
                          umgebung=env, input=eingabe, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        raise CheckpointError(str(e)) from None
    if check and r.returncode:
        raise CheckpointError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-400:])
    return r.stdout if roh else r.stdout.decode("utf-8", "replace")


def _liste(text: str) -> list[str]:
    return [f for f in text.split("\0") if f]


def _ensure(root: Path) -> None:
    store = _store(root)
    if not (store / "HEAD").exists():
        store.mkdir(parents=True, exist_ok=True)
        gitsicher.run(["init", "-q", "--bare", str(store)], store, timeout=30).check_returncode()
        _git(root, "config", "core.bare", "false")
        _git(root, "config", "gc.auto", "256")
    _schreiben(store / "info" / "exclude", EXCLUDE)
    _schreiben(store / "info" / "attributes", ROH)


def _schreiben(f: Path, text: str) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        f.write_text(text, encoding="utf-8", newline="\n")


def _modus(root: Path, cp: str = "") -> None:
    """Bis 0.27.2 wandelte git beim Sichern nach .gitattributes um. Solche Sicherungspunkte müssen weiter genauso
    verglichen und zurückgeschrieben werden – sonst gälte jede umgewandelte Datei als geändert. Dafür gibt es ein
    zweites kleines Git-Verzeichnis ohne die Regel ROH, mit dem alten Index und demselben Speicher."""
    global _alt
    _alt = False
    if not cp or _git(root, "log", "-1", "--format=%ae", cp).strip() != MAIL_ALT:
        return
    store = _store(root)
    d = store / "alt"
    (d / "refs").mkdir(parents=True, exist_ok=True)
    _schreiben(d / "info" / "exclude", EXCLUDE)
    _schreiben(d / "config", (store / "config").read_text(encoding="utf-8"))      # u. a. Groß-/Kleinschreibung
    _schreiben(d / "HEAD", "ref: refs/heads/leer\n")
    _alt = True


def _snapshot(root: Path) -> list[str]:
    """Jetzigen Stand vormerken. → Dateien und Ordner („teil/“), die sich nicht erfassen ließen (gesperrt …)."""
    for name in ("index.lock", "index-roh.lock"):
        lock = _store(root) / name
        try:
            if time.time() - lock.stat().st_mtime > LOCK_ALT:     # Rest eines Absturzes – sonst ginge es nie wieder
                lock.unlink()
        except OSError:
            pass
    zu = sperre.namen(root)                          # Zugangsdaten und Datenbanken gehören in keinen Sicherungspunkt
    add = ["add", "-A", "--ignore-errors", "--", ".", *(":(exclude,literal)" + o for o in zu)]
    if zu:                                           # aus der Zeit, bevor AICA sie als gesperrt erkannte
        _git(root, "rm", "-r", "-f", "-q", "--cached", "--ignore-unmatch", "--", *(":(literal)" + o for o in zu))
    try:
        _git(root, *add)
        return []
    except CheckpointError:
        pass
    # Ein Unterordner mit leerem Git-Projekt bricht „add“ ganz ab: ohne ihn noch einmal
    leer = [f for f in _liste(_git(root, "ls-files", "-o", "--exclude-standard", "-z")) if f.endswith("/")]
    if leer:
        _git(root, *add, *(":(exclude,literal)" + f for f in leer), check=False)
    return sorted(set(sperre.ohne(root, _liste(_git(root, "ls-files", "-o", "-m", "--exclude-standard", "-z")))))


def _auch(root: Path, files) -> None:
    """Diese Dateien vormerken, auch wenn sie ausgeschlossen sind."""
    da = [":(literal)" + f for f in sperre.ohne(root, files) if os.path.lexists(root / f)]
    for i in range(0, len(da), 50):                  # Windows: Befehlszeile höchstens 32.000 Zeichen
        _git(root, "add", "-f", "--ignore-errors", "--", *da[i:i + 50], check=False)


def _unterschiede(root: Path, cp: str) -> list[str]:
    """Vorgemerkter Stand gegen einen Sicherungspunkt."""
    return sperre.ohne(root, _liste(_git(root, "diff", "--cached", "--name-only", "--no-renames", "-z", cp)))


def _inhalt(root: Path, cp: str) -> set[str]:
    return set(_liste(_git(root, "ls-tree", "-r", "--name-only", "-z", cp)))


def _unsaved(root: Path, cp: str) -> set[str]:
    """Was dieser Sicherungspunkt nicht enthält, obwohl es da war – darf beim Wiederherstellen nicht verschwinden."""
    out = set()
    for zeile in _git(root, "log", "-1", "--format=%B", cp).strip().split("\n")[-2:]:
        for marke in (FEHLT, AUSSEN):
            if zeile.startswith(marke):
                try:
                    out |= {str(f) for f in json.loads(zeile[len(marke):])}
                except (ValueError, TypeError):
                    pass
    for line in _git(root, "ls-tree", "-r", "-z", cp).split("\0"):
        if line.startswith("160000 "):               # eigenes Git-Projekt im Unterordner: Inhalt nicht gesichert
            out.add(line.split("\t", 1)[1] + "/")
    return out


def _eltern(f: str) -> list[str]:
    teile = f.split("/")
    return ["/".join(teile[:i]) for i in range(1, len(teile))]


def _gehoert(f: str, liste: set[str]) -> bool:
    """Steht die Datei selbst oder einer ihrer Ordner („teil/“) in der Liste?"""
    return f in liste or f + "/" in liste or any(d + "/" in liste for d in _eltern(f))


def _damals_aussen(root: Path, cp: str, files) -> set[str]:
    """Welche dieser Dateien waren beim Sicherungspunkt per .gitignore ausgeschlossen? Sie fehlen darin, obwohl es sie
    vielleicht schon gab – also nie löschen. Es gelten die .gitignore-Dateien von damals (das geht auch bei älteren
    Sicherungspunkten), dazu die Liste, die neuere selbst mitbringen."""
    baum = _inhalt(root, cp)
    neu = [f for f in files if f not in baum]
    if not neu:
        return set()
    unsaved = _unsaved(root, cp)
    aussen = {f for f in neu if _gehoert(f, unsaved)}
    regeln = [f for f in baum if f.rsplit("/", 1)[-1].lower() == ".gitignore"]
    daten = _git(root, "cat-file", "--batch", roh=True, eingabe="".join(f"{cp}:{f}\n" for f in regeln).encode("utf-8"))
    with tempfile.TemporaryDirectory(prefix="kern-regeln-") as tmp:
        for f in regeln:
            kopf, _, daten = daten.partition(b"\n")
            if not kopf.endswith(b" missing"):
                n = int(kopf.rsplit(b" ", 1)[1])
                text, daten = daten[:n], daten[n + 1:]
                try:
                    p = Path(tmp) / f
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(text)
                    continue
                except OSError:                      # z. B. Pfad zu lang
                    pass
            ordner = f.rpartition("/")[0]            # Regeln unklar: dort lieber nichts löschen
            aussen |= {g for g in neu if not ordner or g.startswith(ordner + "/")}
        teile = _git(root, "check-ignore", "--no-index", "-v", "-n", "-z", "--stdin", baum=Path(tmp), check=False,
                     eingabe="".join(f + "\0" for f in neu).encode("utf-8")).split("\0")
    if len(teile) != 4 * len(neu) + 1:               # je Datei: Quelle, Zeile, Muster, Pfad
        raise CheckpointError(sprache.t("Die Ausschlussregeln des Sicherungspunkts ließen sich nicht auswerten."))
    return aussen | {teile[i + 3] for i in range(0, 4 * len(neu), 4) if teile[i + 2] and not teile[i + 2].startswith("!")}


def create(root: Path, label: str = "", dazu=()) -> str | None:
    """Sicherungspunkt anlegen; liefert seine Kennung oder None (kein git, Projekt zu groß …).
    dazu: diese Dateien auch dann sichern, wenn sie jetzt ausgeschlossen sind (vor dem Zurücksetzen)."""
    root = Path(root)
    with _LOCK:
        try:
            _modus(root)
            _ensure(root)
            n = int(_git(root, "rev-list", "--count", "--all", check=False).strip() or 0)
            if n == 0:   # erster Lauf: erst grob prüfen, ob das Projekt nicht riesig ist
                count = len(_git(root, "ls-files", "-o", "--exclude-standard", "-z", timeout=60).split("\0"))
                if count > MAX_FILES:
                    return None
            fehlt = _snapshot(root)
            if len(fehlt) > 200:
                return None
            _auch(root, dazu)
            aussen = sorted(_liste(_git(root, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z", check=False)))
            # „teil/“ nur, wenn der ganze Ordner ausgeschlossen ist; sonst nennt git zusätzlich die Dateien darin
            aussen = [f for f, g in zip(aussen, aussen[1:] + [""]) if not (f.endswith("/") and g.startswith(f))]
            tree = _git(root, "write-tree").strip()
            text = (label or "Sicherungspunkt") + "\n"
            for marke, liste in ((AUSSEN, aussen if len(aussen) <= 50000 else []), (FEHLT, fehlt)):
                text += "\n" + marke + json.dumps(liste) if liste else ""
            commit = _git(root, "commit-tree", tree, eingabe=text.encode("utf-8", "replace")).strip()
            _git(root, "update-ref", f"refs/kern/{commit}", commit)
            _prune(root, commit)
            return commit
        except (CheckpointError, OSError, ValueError, subprocess.SubprocessError):
            return None


def _prune(root: Path, neu: str) -> None:
    refs = _git(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname)", "refs/kern/").split()
    weg = [ref for ref in refs[KEEP:] if not ref.endswith(neu)]          # den neuen nie, auch bei verstellter Uhr
    for ref in weg:
        _git(root, "update-ref", "-d", ref, check=False)
    zuletzt = _store(root) / "aufgeraeumt"
    if weg and not (zuletzt.exists() and 0 <= time.time() - zuletzt.stat().st_mtime < AUFRAEUMEN):
        zuletzt.write_text("", encoding="utf-8")
        threading.Thread(target=_aufraeumen, args=(root, _store(root)), daemon=True).start()


def _aufraeumen(root: Path, store: Path) -> None:
    """Inhalte entfernen, die zu keinem Sicherungspunkt mehr gehören. Nur unter _LOCK: Ein gleichzeitig entstehender
    Sicherungspunkt verweist noch auf nichts. Aus demselben Grund (zweite App) bleibt alles aus der letzten Stunde."""
    with _LOCK:
        try:
            if _store(root) == store:
                _modus(root)
                _git(root, "gc", "--quiet", "--prune=1.hour.ago", timeout=900)
        except (CheckpointError, OSError):
            pass


def changed(root: Path, cp: str) -> list[str]:
    """Dateien, die sich seit dem Sicherungspunkt verändert haben (geändert, neu oder gelöscht)."""
    try:
        return sorted(diff(root, cp, None))
    except (CheckpointError, OSError):
        return []


def _vorhanden(root: Path, cp: str) -> None:
    _modus(root)
    if not _SHA.match(cp or ""):
        raise CheckpointError(sprache.t("Ungültiger Sicherungspunkt."))
    try:
        _git(root, "cat-file", "-e", cp + "^{commit}")
    except CheckpointError:
        raise CheckpointError(sprache.t("Dieser Sicherungspunkt ist nicht mehr vorhanden.")) from None


def diff(root: Path, a: str, b: str | None) -> set[str]:
    """Dateien, die sich zwischen zwei Sicherungspunkten unterscheiden; b=None: der jetzige Stand (ohne Dateien, die
    beim Sicherungspunkt ausgeschlossen waren – die fasst restore() nicht an)."""
    if not _SHA.match(a or "") or (b is not None and not _SHA.match(b)):
        raise CheckpointError(sprache.t("Ungültiger Sicherungspunkt."))
    root = Path(root)
    with _LOCK:
        for cp in (a, b):
            if cp:
                _vorhanden(root, cp)
        if b is not None:
            return set(sperre.ohne(root, _liste(_git(root, "diff", "--name-only", "--no-renames", "-z", a, b))))
        _modus(root, a)
        _snapshot(root)
        files = set(_unterschiede(root, a))
        return files - _damals_aussen(root, a, files)


def dateien(root: Path, cp: str) -> set[str]:
    """Alle Dateien eines Sicherungspunkts."""
    with _LOCK:
        _vorhanden(Path(root), cp)
        return _inhalt(Path(root), cp)


def _ist_link(p: Path) -> bool:
    return p.is_symlink() or getattr(os.path, "isjunction", lambda _p: False)(p)


def _echter_ordner(root: Path, f: str) -> bool:
    """Liegt die Datei in echten Ordnern (oder in noch keinen)? Nie durch eine Verknüpfung hindurch schreiben."""
    for d in _eltern(f):
        p = root / d
        if not os.path.lexists(p):
            return True
        if _ist_link(p) or not p.is_dir():
            return False
    return True


def _loeschen(root: Path, f: str) -> None:
    p = root / f
    if not _echter_ordner(root, f) or not os.path.lexists(p) or (p.is_dir() and not _ist_link(p)):
        return
    try:
        try:
            p.unlink()                           # bei einer Verknüpfung nur sie selbst, nicht ihr Ziel
        except PermissionError:                  # Windows: schreibgeschützt
            if _ist_link(p):
                return
            p.chmod(p.stat().st_mode | stat.S_IWRITE)
            p.unlink()
        for d in reversed(_eltern(f)):           # leer gewordene, neu entstandene Ordner mit aufräumen
            (root / d).rmdir()
    except OSError:
        pass


def restore(root: Path, cp: str, only: set[str] | None = None, sicher: str = "") -> list[str]:
    """Projektdateien auf den Stand des Sicherungspunkts zurücksetzen (only: nur diese). Liefert die Dateien, bei denen
    das gelungen ist. sicher: Sicherungspunkt des jetzigen Stands – was darin nicht genau so steht (gesperrt,
    ausgeschlossen, gerade geändert), bleibt unberührt, denn es ließe sich nicht zurückholen."""
    root = Path(root)
    with _LOCK:
        _vorhanden(root, cp)
        offen: set[str] = set()
        if sicher:
            _vorhanden(root, sicher)
            _modus(root)
            offen = set(_snapshot(root)) | set(_unterschiede(root, sicher)) | _unsaved(root, sicher)
            gesichert = _inhalt(root, sicher)
        _modus(root, cp)
        _snapshot(root)
        files = [f for f in _unterschiede(root, cp) if only is None or f in only]
        aussen = _damals_aussen(root, cp, files)
        fehlt = _unsaved(root, cp) | aussen
        files = [f for f in files if not _gehoert(f, fehlt)]
        if sicher:
            files = [f for f in files if not os.path.lexists(root / f) or (root / f).is_dir()
                     or f in gesichert and not _gehoert(f, offen)]
        if not files:
            return []
        in_cp = _inhalt(root, cp)
        zurueck, neu = [f for f in files if f in in_cp], [f for f in files if f not in in_cp]
        # Zuerst entfernen, was im Weg steht: Ordner statt Datei (und umgekehrt) oder nur andere Groß-/Kleinschreibung …
        namen = {f.lower() for f in zurueck}
        ordner = {d.lower() for f in zurueck for d in _eltern(f)}
        im_weg = [f for f in neu if f.lower() in namen | ordner or any(d.lower() in namen for d in _eltern(f))]
        for f in im_weg:
            _loeschen(root, f)
        # … dann wiederherstellen, was es damals gab (git ersetzte sonst auch ganze Ordner samt ungesichertem Inhalt) …
        frei = [f for f in zurueck if _echter_ordner(root, f) and (_ist_link(root / f) or not (root / f).is_dir())]
        if frei:
            hilfe = "index-zurueck"
            (_store(root) / (hilfe + ".lock")).unlink(missing_ok=True)
            _git(root, "read-tree", cp, index=hilfe)
            _git(root, "checkout-index", "-f", "-z", "--stdin", index=hilfe, check=False,     # Gesperrtes hält nichts auf
                 eingabe="".join(f + "\0" for f in frei).encode("utf-8"))
            (_store(root) / hilfe).unlink(missing_ok=True)
        # … und zuletzt, was erst danach entstanden ist – außer es ist dieselbe Datei unter anderer Schreibweise
        klein = {f.lower(): f for f in in_cp}
        for f in neu:
            g = klein.get(f.lower())
            if f not in im_weg and not (g and _dieselbe(root / f, root / g)):
                _loeschen(root, f)
        vorgemerkt = set(_liste(_git(root, "ls-files", "-z")))
        _auch(root, [f for f in frei if f not in vorgemerkt])       # damals gesichert, heute ausgeschlossen
        nicht = set(_snapshot(root)) | set(_unterschiede(root, cp))
        if aussen:                               # bleiben liegen, gehören aber nicht in spätere Sicherungspunkte
            for m in {cp, ""}:
                _modus(root, m)
                _git(root, "update-index", "--force-remove", "-z", "--stdin", check=False,
                     eingabe="".join(f + "\0" for f in aussen).encode("utf-8"))
        return [f for f in files if f not in nicht]


def _dieselbe(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False
