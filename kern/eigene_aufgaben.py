"""Eigene Aufträge als Prüfaufgaben (Sprint 7, V3).

Nach einem gelösten Auftrag kann man ihn in der Oberfläche „Als Prüfaufgabe speichern“. Gespeichert werden:
* der Startstand – alle Projektdateien so, wie sie vor dem Auftrag waren (geänderte Dateien aus
  ChangeSet.originals, im Auftrag neu angelegte Dateien fehlen),
* der Auftragstext,
* eine Prüfung: die Projekttests (mit den Testdateien im gelösten Stand – das Modell kann sie also nicht
  „passend machen“) oder der Selbsttest, mit dem der Auftrag geprüft wurde.

Format wie in kern/aufgaben/ (aufgabe.json, start/, pruefung/), aber im Datenordner – nie im Programmordner.
Im Modellvergleich erscheinen die Aufgaben als Umfang „Eigene Aufgaben“. Alles bleibt auf dem PC.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import programmpfad, sprache
from .config import data_dir
from .project import is_test_path

ORDNER = "eigene_aufgaben"
MAX_FILES = 3000
MAX_BYTES = 30_000_000
PRUEF_ZEIT = 300            # Sekunden für die Prüfung (Projekttests können dauern)
SPRACHEN = {".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
            ".ts": "TypeScript", ".tsx": "TypeScript", ".sql": "SQL", ".cs": "C#", ".java": "Java", ".kt": "Kotlin",
            ".go": "Go", ".rs": "Rust", ".php": "PHP", ".rb": "Ruby", ".c": "C", ".cpp": "C++", ".h": "C"}


def root() -> Path:
    return data_dir() / ORDNER


def _is_selftest(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return "selbsttest" in name or "selftest" in name


def _slug(text: str) -> str:
    s = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:40].rstrip("_") or "auftrag"


def title_of(text: str) -> str:
    first = " ".join(text.strip().split())
    return first if len(first) <= 70 else first[:67].rstrip() + " …"


def language_of(paths) -> str:
    counts: dict[str, int] = {}
    for rel in paths:
        lang = SPRACHEN.get(Path(rel).suffix.lower())
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    return max(counts, key=counts.get) if counts else "Sonstige"


def start_state(project, originals: dict, alles: bool = False) -> dict[str, bytes]:
    """Projektdateien vor dem Auftrag. originals: Pfad → Inhalt vorher (None = im Auftrag neu angelegt).
    alles: Dateien aus Git, darunter sind keine Reste eines Selbsttests, auch wenn ihr Name so klingt."""
    from .project import MAX_FILE_BYTES
    try:
        paths = project._list_paths()            # auch Binärdateien (Bilder, Testdaten), ohne node_modules & Co.
    except OSError:
        paths = list(project.files)
    files: dict[str, bytes] = {}
    total = 0
    for rel in sorted(set(paths)):
        if rel in originals or (not alles and _is_selftest(rel)):
            continue
        f = project.root / rel
        try:
            if not f.is_file() or f.stat().st_size > MAX_FILE_BYTES:
                continue
            data = f.read_bytes()
        except OSError:
            continue
        files[rel] = data
        total += len(data)
    for rel, orig in originals.items():
        if orig is not None and not _is_selftest(rel):
            files[rel] = orig
            total += len(orig)
    if len(files) > MAX_FILES or total > MAX_BYTES:
        raise ValueError(sprache.t("Das Projekt ist zu groß für eine Prüfaufgabe ({0} Dateien, {1} MB; höchstens {2} Dateien "
                           "und {3} MB).", len(files), f'{total / 1000000.0:.0f}', MAX_FILES, MAX_BYTES // 1_000_000))
    return files


_WRAPPER = '''"""Prüfung einer eigenen Aufgabe: Projekttests mit den Testdateien aus dem gelösten Stand."""
import json
import os
import subprocess
import sys
from pathlib import Path

BEFEHL = {befehl}
TESTS = json.loads({tests})
ZEIT = {zeit}

hier = Path(__file__).resolve().parent
for rel, text in TESTS.items():
    f = hier / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="")
teile = BEFEHL.split()
if teile and teile[0].lower() in ("python", "python3", "py"):
    cmd, shell = (json.loads(os.environ.get("AICA_PYTHON") or "null") or [sys.executable]) + teile[1:], False
else:
    cmd, shell = BEFEHL, True
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", CI="1", NO_COLOR="1")
try:
    r = subprocess.run(cmd, shell=shell, cwd=str(hier), capture_output=True, text=True, timeout=ZEIT,
                       encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL)
except subprocess.TimeoutExpired:
    print(f"FEHLER: Projekttests nach {{ZEIT}} s abgebrochen")
    sys.exit(1)
zeilen = [z.strip() for z in (r.stdout + "\\n" + r.stderr).splitlines() if z.strip()]
letzte = zeilen[-1][:200] if zeilen else ""
if r.returncode == 0:
    print("OK: Projekttests bestanden" + (f" ({{letzte}})" if letzte else ""))
    sys.exit(0)
print(f"FEHLER: Projekttests schlagen fehl – {{letzte}}")
sys.exit(1)
'''


def _check_tests(project, command: str, zeit: int = PRUEF_ZEIT) -> tuple[dict[str, str], dict]:
    """Prüfung über die Projekttests: Testdateien im gelösten Stand + kleines Python-Skript, das sie zurücklegt
    und den Testbefehl ausführt."""
    tests = {}
    for rel in sorted(project.files):
        if is_test_path(rel) and not _is_selftest(rel):
            try:
                tests[rel] = (project.root / rel).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
    name = "_pruefung_eigene.py"
    src = _WRAPPER.format(befehl=json.dumps(programmpfad.vorsatz(command, project.root)), tests=repr(json.dumps(tests, ensure_ascii=False)),
                          zeit=zeit - 20)
    return {name: src}, {"mit": "python", "datei": name, "zeitlimit": zeit, "art": "tests", "befehl": command}


def _check_selftest(rel: str, src: str) -> tuple[dict[str, str], dict]:
    """Prüfung über den Selbsttest des Auftrags – liegt dort, wo er lag (relative Importe stimmen weiter)."""
    folder = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
    js = rel.lower().endswith((".js", ".mjs", ".cjs"))
    name = f"{folder}_pruefung_eigene{Path(rel).suffix.lower() or '.py'}"
    return {name: src}, {"mit": "node" if js else "python", "datei": name, "zeitlimit": 120, "art": "selbsttest"}


def save(project, text: str, originals: dict, check: str, test_command: str | None = None,
         selftest: tuple[str, str] | None = None, title: str | None = None) -> dict:
    """Legt eine Prüfaufgabe an und liefert ihre Beschreibung (id, titel, ordner …)."""
    text = (text or "").strip()
    if not text:
        raise ValueError(sprache.t("Der Auftragstext fehlt."))
    if check == "tests" and test_command:
        pruef, meta = _check_tests(project, test_command)
    elif check == "selftest" and selftest and selftest[1].strip():
        pruef, meta = _check_selftest(*selftest)
    else:
        raise ValueError(sprache.t("Für diesen Auftrag gibt es keine Prüfung (weder Projekttests noch Selbsttest)."))
    start = start_state(project, originals)
    changed = [r for r in originals if not _is_selftest(r)]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = root() / f"{stamp}_{_slug(text)}"
    n = 2
    while folder.exists():
        folder = root() / f"{stamp}_{_slug(text)}_{n}"
        n += 1
    tmp = folder.with_name(folder.name + ".tmp")
    try:
        for rel, data in start.items():
            f = tmp / "start" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        for rel, src in pruef.items():
            f = tmp / "pruefung" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(src, encoding="utf-8", newline="\n")
        info = {"titel": title or title_of(text), "sprache": language_of(changed or start), "art": sprache.t("Eigener Auftrag"),
                "stufe": "eigene", "auftrag": text, "pruefung": meta, "projekt": project.root.name,
                "geaendert": changed[:50], "erstellt": time.strftime("%Y-%m-%d %H:%M:%S")}
        (tmp / "aufgabe.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(folder)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"id": "eigen_" + folder.name, "titel": info["titel"], "ordner": str(folder), "pruefung": meta["art"],
            "dateien": len(start)}


def _missing(meta: dict) -> str | None:
    """Fehlt auf diesem PC, was die Prüfung braucht? (zählt dann als „übersprungen“, nicht als Fehler)"""
    if meta.get("mit") == "node" and not shutil.which("node"):
        return sprache.t("node ist nicht installiert")
    cmd = (meta.get("befehl") or "").split()
    if cmd and cmd[0].lower() not in ("python", "python3", "py"):
        exe = cmd[0].lstrip("./")
        if not shutil.which(exe) and not shutil.which(cmd[0]):
            return sprache.t("{0} ist nicht installiert", exe)
    return None


def load() -> list[dict]:
    """Alle gespeicherten eigenen Aufgaben (älteste zuerst) im Format der Aufgabensammlung."""
    tasks = []
    base = root()
    if not base.is_dir():
        return tasks
    for d in sorted(base.iterdir()):
        meta_f = d / "aufgabe.json"
        if d.name.endswith(".tmp") or not meta_f.is_file():
            continue
        try:
            t = json.loads(meta_f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(t, dict) or not t.get("auftrag") or not isinstance(t.get("pruefung"), dict):
            continue
        t.update(id="eigen_" + d.name, sammlung=True, eigene=True, ordner=str(d))
        t["prompt"] = t.pop("auftrag")
        why = _missing(t["pruefung"])
        if why:
            t["fehlt"] = why
        tasks.append(t)
    return tasks


def start_files(task: dict) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    d = Path(task["ordner"]) / "start"
    if d.is_dir():
        for f in sorted(d.rglob("*")):
            if f.is_file():
                out[f.relative_to(d).as_posix()] = f.read_bytes()
    return out


def _folder(task_id: str) -> Path | None:
    """Ordner einer gespeicherten Aufgabe – nur für IDs, die load() wirklich liefert (kein Pfad aus der Anfrage)."""
    task_id = str(task_id or "")
    for t in load():
        if t["id"] == task_id:
            d = Path(t["ordner"])
            try:
                if d.resolve().parent == root().resolve():
                    return d
            except OSError:
                return None
    return None


def rename(task_id: str, title: str) -> str:
    """Titel einer eigenen Aufgabe ändern. Liefert den neuen Titel."""
    title = " ".join(str(title or "").split())[:120]
    if not title:
        raise ValueError(sprache.t("Bitte einen Titel eingeben."))
    d = _folder(task_id)
    if d is None:
        raise ValueError(sprache.t("Diese Aufgabe gibt es nicht mehr."))
    meta_f = d / "aufgabe.json"
    info = json.loads(meta_f.read_text(encoding="utf-8"))
    info["titel"] = title
    tmp = meta_f.with_name("aufgabe.json.tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(meta_f)
    return title


def delete(task_id: str) -> bool:
    d = _folder(task_id)
    if d is None:
        return False
    shutil.rmtree(d, ignore_errors=True)
    return not d.exists()


# ---------------------------------------------------------------- aus dem Agenten
def from_agent(agent, turn: str, title: str | None = None) -> dict:
    """Prüfaufgabe aus einem Auftrag im Chat. Nur der letzte, gelöste Auftrag (spätere Änderungen würden den
    Startstand verfälschen)."""
    last = getattr(agent, "last_task", None)
    if not last or last.get("turn") != turn:
        raise ValueError(sprache.t("Speichern geht nur für den letzten gelösten Auftrag in diesem Chat."))
    cs = agent.turn_changes.get(turn)
    if cs is None:
        raise ValueError(sprache.t("Für diesen Auftrag sind keine Änderungen mehr gespeichert."))
    test_cmd = agent.project.detect_test_command() if last["check"] == "tests" else None
    res = save(agent.project, last["text"], dict(cs.originals), last["check"], test_cmd, last.get("selftest"), title)
    agent.last_task = None          # nicht doppelt speichern
    return res
