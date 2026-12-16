"""Aufgabensammlung für den Modellvergleich: kleine, automatisch auswertbare Programmieraufgaben.

Jede Aufgabe liegt in einem eigenen Ordner:
  aufgabe.json   Titel, Sprache, Art, Auftragstext und womit geprüft wird ("python" oder "node")
  start/         Startprojekt, das das Modell bekommt
  pruefung/      versteckte Prüfung – wird erst nach der Bearbeitung ins Projekt kopiert, ausgeführt und
                 wieder entfernt. Exit-Code 0 = gelöst; die letzte Ausgabezeile ist die Begründung.

Prüfungen setzen nur die Python-Standardbibliothek oder node voraus (keine npm-Pakete). Fehlt node,
gilt eine JavaScript-Aufgabe als „übersprungen“, nicht als Fehler.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
SPRACHEN = ("Python", "JavaScript", "SQL")


def _read_dir(d: Path) -> dict[str, str]:
    out = {}
    if d.is_dir():
        for f in sorted(d.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                out[f.relative_to(d).as_posix()] = f.read_text(encoding="utf-8")
    return out


def load(stufe: str | None = "normal") -> list[dict]:
    """Aufgaben einer Stufe ("normal", "schwer"; None = alle), sortiert nach Sprache und Ordnername."""
    tasks = []
    for d in sorted(HERE.iterdir()):
        meta = d / "aufgabe.json"
        if not meta.is_file():
            continue
        t = json.loads(meta.read_text(encoding="utf-8"))
        t.setdefault("stufe", "normal")
        if stufe and t["stufe"] != stufe:
            continue
        t.update(id=d.name, sammlung=True, ordner=str(d))
        t["prompt"] = t.pop("auftrag")
        tasks.append(t)
    order = {s: i for i, s in enumerate(SPRACHEN)}
    tasks.sort(key=lambda t: (order.get(t["sprache"], 99), t["id"]))
    return tasks


def start_files(task: dict) -> dict[str, str]:
    return _read_dir(Path(task["ordner"]) / "start")


def check_files(task: dict) -> dict[str, str]:
    return _read_dir(Path(task["ordner"]) / "pruefung")


def node_cmd() -> str | None:
    return shutil.which("node")


def missing_runtime(task: dict) -> str | None:
    """Warum die Aufgabe hier nicht geprüft werden kann (None = geht)."""
    if task["pruefung"]["mit"] == "node" and not node_cmd():
        return "node ist nicht installiert"
    return None


def grade(task: dict, dest: Path, python_cmd: list[str], no_window: int = 0) -> tuple[bool, str]:
    """Versteckte Prüfung ins Projekt kopieren, ausführen, wieder entfernen."""
    dest = Path(dest)
    files = check_files(task)
    written = []
    try:
        for rel, content in files.items():
            f = dest / rel
            if f.exists():
                return False, f"Prüfdatei {rel} existiert schon im Projekt"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8", newline="\n")
            written.append(f)
        main = task["pruefung"]["datei"]
        cmd = ([node_cmd() or "node", main] if task["pruefung"]["mit"] == "node" else [*python_cmd, main])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")   # Windows: Umlaute in der Ausgabe
        r = subprocess.run(cmd, cwd=str(dest), capture_output=True, text=True, timeout=60, encoding="utf-8",
                           errors="replace", creationflags=no_window, env=env)
        lines = [ln.strip() for ln in (r.stdout + "\n" + r.stderr).splitlines() if ln.strip()]
        last = next((ln for ln in reversed(lines) if ln.startswith(("OK", "FEHLER"))), lines[-1] if lines else "")
        if r.returncode == 0:
            return True, last or "OK"
        return False, (last or f"Prüfung fehlgeschlagen (Code {r.returncode})")[:300]
    except subprocess.TimeoutExpired:
        return False, "Prüfung nach 60 s abgebrochen (Endlosschleife?)"
    except OSError as e:
        return False, f"Prüfung nicht ausführbar: {e}"
    finally:
        for f in written:
            f.unlink(missing_ok=True)
        for c in dest.rglob("__pycache__"):
            shutil.rmtree(c, ignore_errors=True)
