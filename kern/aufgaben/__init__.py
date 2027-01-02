"""Aufgabensammlung für den Modellvergleich: kleine, automatisch auswertbare Programmieraufgaben.

Jede Aufgabe liegt in einem eigenen Ordner:
  aufgabe.json   Titel, Sprache, Art, Auftragstext (auftrag, auftrag_en) und womit geprüft wird ("python" oder "node")
  start/         Startprojekt, das das Modell bekommt
  pruefung/      versteckte Prüfung – wird erst nach der Bearbeitung ins Projekt kopiert, ausgeführt und
                 wieder entfernt. Exit-Code 0 = gelöst; die letzte Ausgabezeile ist die Begründung.

Prüfungen setzen nur die Python-Standardbibliothek oder node voraus (keine npm-Pakete). Fehlt node,
gilt eine JavaScript-Aufgabe als „übersprungen“, nicht als Fehler.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from .. import sprache

HERE = Path(__file__).parent
SPRACHEN = ("Python", "JavaScript", "TypeScript", "Java", "C#", "Go", "PHP", "SQL", "T-SQL", "ABAP", "UI5", "SQLScript")
WERKZEUG = {"javac": "Java (JDK)", "go": "Go"}                 # Name für Nutzer, wo er vom Programm abweicht


def _read_dir(d: Path) -> dict[str, str]:
    out = {}
    if d.is_dir():
        for f in sorted(d.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                out[f.relative_to(d).as_posix()] = f.read_text(encoding="utf-8")
    return out


def auftragstext(t: dict) -> str:
    """Auftrag in der eingestellten Sprache (nimmt beide Fassungen aus t heraus)."""
    de, en = t.pop("auftrag"), t.pop("auftrag_en", None)
    return en if en and sprache.aktuell() == "en" else de


@lru_cache(maxsize=1)
def _begriffe() -> tuple[re.Pattern, dict]:
    texte = json.loads((HERE / "pruefung_en.json").read_text(encoding="utf-8"))
    return re.compile("|".join(re.escape(k) for k in sorted(texte, key=len, reverse=True))), texte


def begruendung(text: str) -> str:
    """Ausgabe der (deutschen) Prüfskripte in der eingestellten Sprache."""
    if sprache.aktuell() != "en":
        return text
    muster, texte = _begriffe()
    return muster.sub(lambda m: texte[m.group(0)], text)


def load(stufe: str | None = "normal") -> list[dict]:
    """Aufgaben einer Stufe ("normal", "schwer", "sehrschwer", "sprachen", "weitere", "ui5", "sqlscript", "abap"; None = alle), sortiert nach Sprache und
    Ordnername."""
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
        t["prompt"] = auftragstext(t)
        tasks.append(t)
    return sortiert(tasks)


def sortiert(tasks: list[dict]) -> list[dict]:
    order = {s: i for i, s in enumerate(SPRACHEN)}
    return sorted(tasks, key=lambda t: (order.get(t["sprache"], 99), t["id"]))


def start_files(task: dict) -> dict[str, str]:
    return _read_dir(Path(task["ordner"]) / "start")


def check_files(task: dict) -> dict[str, str]:
    gemeinsam = task["pruefung"].get("gemeinsam")          # Hilfsdateien, die mehrere Aufgaben brauchen
    leser = {"_abapleser.py": (HERE.parent / "abapleser.py").read_text(encoding="utf-8")} if gemeinsam == "abap" else {}
    return {**(_read_dir(HERE / "_gemeinsam" / gemeinsam) if gemeinsam else {}), **leser, **_read_dir(Path(task["ordner"]) / "pruefung")}


def node_cmd() -> str | None:
    return shutil.which("node")


@lru_cache(maxsize=4)
def _node_kann_typescript(node: str | None) -> bool:
    """Führt node .ts-Dateien direkt aus (ab 22.18 und 23.6)? Ältere bräuchten einen Übersetzer."""
    if not node:
        return False
    from ..project import NO_WINDOW
    try:
        r = subprocess.run([node, "-p", "process.features.typescript"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.stdout.strip() in ("strip", "transform")


# Das eingebettete Python des Installers hat eine „._pth“-Datei: Dann fehlen Skriptordner und Arbeitsordner im
# Suchpfad, und eine Prüfung findet die Module des Projekts nicht (ModuleNotFoundError). Dieser Vorspann holt beides
# nach und startet danach das Skript bzw. „-m modul“ wie ein normales Python.
PATH_SHIM = (
    "import os,sys,runpy\n"
    "sys.path.insert(0,os.getcwd())\n"
    "a=sys.argv[1:]\n"
    "if a[:1]==['-m']:\n"
    "    sys.argv=a[1:]\n"
    "    runpy.run_module(a[1],run_name='__main__',alter_sys=True)\n"
    "else:\n"
    "    sys.argv=a\n"
    "    sys.path.insert(0,os.path.dirname(os.path.abspath(a[0])))\n"
    "    runpy.run_path(a[0],run_name='__main__')\n")


def is_embedded(exe: str | Path) -> bool:
    """Eingebettetes Python (python.org-„embed“-Paket): erkennbar an einer *._pth-Datei daneben."""
    try:
        return any(Path(exe).parent.glob("*._pth"))
    except OSError:
        return False


def shim_cmd(cmd: list[str]) -> list[str]:
    """Befehl so, dass Skript- und Arbeitsordner im Suchpfad stehen – auch bei isoliertem Python."""
    # „-X utf8“, weil isoliertes Python PYTHONIOENCODING/PYTHONUTF8 ignoriert (Windows: Umlaute in der Ausgabe)
    return [*cmd, "-X", "utf8", "-c", PATH_SHIM]


def own_python_cmd() -> list[str]:
    """Das Python, in dem die App selbst läuft (python.exe statt pythonw.exe, damit Ausgaben ankommen)."""
    exe = Path(sys.executable)          # Installer: „AI Code Assistant.exe“ ist eine Kopie von pythonw.exe
    if exe.name.lower() != "python.exe" and exe.with_name("python.exe").exists():
        exe = exe.with_name("python.exe")
    return shim_cmd([str(exe)]) if is_embedded(exe) else [str(exe)]


def missing_runtime(task: dict) -> str | None:
    """Warum die Aufgabe hier nicht geprüft werden kann (None = geht)."""
    if task["pruefung"]["mit"] == "node" and not node_cmd():
        return sprache.t("{0} ist nicht installiert", "node")
    for tool in task["pruefung"].get("braucht", []):      # „Weitere Sprachen“: dotnet, php, abaplint, sqlglot
        if tool == "sqlglot":
            try:
                import sqlglot  # noqa: F401
            except ImportError:
                return sprache.t("{0} ist nicht installiert", "sqlglot")
        elif tool == "typescript":
            if not _node_kann_typescript(node_cmd()):
                return sprache.t("{0} ist nicht installiert", sprache.t("node ab Version 22.18"))
        elif not shutil.which(tool):
            return sprache.t("{0} ist nicht installiert", WERKZEUG.get(tool, tool))
    return None


def grade(task: dict, dest: Path, python_cmd: list[str], no_window: int = 0) -> tuple[bool, str]:
    ok, detail, _score = grade_ex(task, dest, python_cmd, no_window)
    return ok, detail


def score_of(output: str, ok: bool) -> float:
    """Anteil bestandener Teilprüfungen (0–1) aus der Zeile „TEILPUNKTE: a/b“; ohne sie: alles oder nichts."""
    m = re.search(r"TEILPUNKTE:\s*(\d+)\s*/\s*(\d+)", output or "")
    if m and int(m.group(2)) > 0:
        return min(1.0, int(m.group(1)) / int(m.group(2)))
    return 1.0 if ok else 0.0


def grade_ex(task: dict, dest: Path, python_cmd: list[str], no_window: int = 0) -> tuple[bool, str, float]:
    """Versteckte Prüfung ins Projekt kopieren, ausführen, wieder entfernen.
    Liefert (gelöst, Begründung, Teilpunkte 0–1)."""
    dest = Path(dest)
    files = task.get("_dateien") or check_files(task)     # _dateien: fertige Prüfdateien (großes Projekt)
    limit = int(task["pruefung"].get("zeitlimit", 60))
    written = []
    try:
        for rel, content in files.items():
            f = dest / rel
            if f.exists():
                return False, sprache.t("Prüfdatei {0} existiert schon im Projekt", rel), 0.0
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding="utf-8", newline="\n")
            written.append(f)
        main = task["pruefung"]["datei"]
        if "sqlglot" in task["pruefung"].get("braucht", []):
            # sqlglot steckt im Python der App (nachgeladen), nicht unbedingt im installierten Python
            python_cmd = own_python_cmd()
        cmd = ([node_cmd() or "node", main] if task["pruefung"]["mit"] == "node" else [*python_cmd, main])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")   # Windows: Umlaute in der Ausgabe
        # Startet eine Prüfung selbst Python, braucht sie denselben Vorspann (sonst ModuleNotFoundError)
        env["AICA_PYTHON"] = json.dumps(python_cmd)
        try:                                   # ABAP: zusätzlich ausgeführt bewerten, wenn ABAP-Unit da ist (M2)
            from .. import plugins
            env.update(plugins.messumgebung())
        except Exception:
            pass
        r = subprocess.run(cmd, cwd=str(dest), capture_output=True, text=True, timeout=limit, encoding="utf-8",
                           errors="replace", creationflags=no_window, env=env)
        lines = [ln.strip() for ln in (r.stdout + "\n" + r.stderr).splitlines() if ln.strip()]
        last = next((ln for ln in reversed(lines) if ln.startswith(("OK", "FEHLER"))), lines[-1] if lines else "")
        score = score_of(r.stdout, r.returncode == 0)
        last = begruendung(last)
        if r.returncode == 0:
            return True, last or "OK", score
        return False, (last or sprache.t("Prüfung fehlgeschlagen (Code {0})", r.returncode))[:300], score
    except subprocess.TimeoutExpired:
        return False, sprache.t("Prüfung nach {0} s abgebrochen (Endlosschleife?)", limit), 0.0
    except OSError as e:
        return False, sprache.t("Prüfung nicht ausführbar: {0}", e), 0.0
    finally:
        for f in written:
            f.unlink(missing_ok=True)
        for c in dest.rglob("__pycache__"):
            shutil.rmtree(c, ignore_errors=True)
