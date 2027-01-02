"""Modellvergleich: dieselben Programmieraufgaben mit mehreren Modellen lösen lassen.

Jede Aufgabe läuft in einer frischen Kopie eines kleinen Beispielprojekts (Rechnungsprogramm,
`beispielprojekt.json`) mit genau derselben Agenten-Schleife wie im Chat. Bewertet wird automatisch:
laufen die Tests, ist das Verlangte umgesetzt, blieb bei einer reinen Frage alles unverändert?
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable

from . import __version__, aufgaben, beweis, eichung, eigene_aufgaben, grossprojekt, kontext, sprache, verlaesslich, verlauf
from .agent import Agent
from .backends import CLOUD_CTX, fit_context, gpu_share, is_cloud_model
from .config import CATALOG, Settings, data_dir, default_ctx
from .project import NO_WINDOW, Project

SAMPLE: dict[str, str] = json.loads(
    (Path(__file__).with_name("beispielprojekt.json")).read_text(encoding="utf-8"))

# Korrekturen der drei absichtlichen Fehler: Grundlage für Aufgaben, die fehlerfreien Code brauchen.
FIXES = {
    "rechnung/rechnung.py": [("ergebnis[0.19] = round(ergebnis.get(0.19, 0.0) + p.mwst(), 2)",
                              "ergebnis[p.mwst_satz] = round(ergebnis.get(p.mwst_satz, 0.0) + p.mwst(), 2)")],
    "rechnung/datum.py": [("    elif tag.weekday() == 6:    # Sonntag\n        tag += timedelta(days=2)",
                           "    elif tag.weekday() == 6:    # Sonntag\n        tag += timedelta(days=1)")],
    "rechnung/formatierung.py": [('    text = f"{betrag:.2f}"', '    text = f"{abs(betrag):.2f}"'),
                                 ('    return ".".join(gruppen) + "," + cent + " €"',
                                  '    vorzeichen = "-" if betrag < 0 else ""\n'
                                  '    return vorzeichen + ".".join(gruppen) + "," + cent + " €"')],
}

RABATT_CHECK = '''import unittest
from rechnung.positionen import Position


class VergleichPruefung(unittest.TestCase):
    def test_rabatt(self):
        p = Position("Beratung", 2, 100.0, rabatt_prozent=10)
        self.assertAlmostEqual(p.netto(), 180.0)
        self.assertAlmostEqual(p.mwst(), 34.2)

    def test_ohne_rabatt_unveraendert(self):
        self.assertAlmostEqual(Position("Beratung", 2, 100.0).netto(), 200.0)
'''

TASKS = [
    {"id": "fehler", "titel": "3 Fehler beheben", "basis": "fehlerhaft",
     "prompt": "Die Tests schlagen fehl. Finde die Fehler und behebe sie."},
    {"id": "rabatt", "titel": "Neue Funktion", "basis": "korrekt",
     "prompt": "Füge der Klasse Position ein optionales Feld rabatt_prozent hinzu (Standard 0). Der Rabatt in "
               "Prozent wird vom Nettobetrag abgezogen, die Mehrwertsteuer wird vom rabattierten Betrag "
               "berechnet. Schreib einen Test dazu."},
    {"id": "frage", "titel": "Frage zum Code", "basis": "korrekt",
     "prompt": "Wie wird das Fälligkeitsdatum berechnet?"},
]

for _t in TASKS:
    _t["sprache"] = "Python"

PROJEKTSEITE = "https://github.com/Exc3pt10n/ai-code-assistant"

# Aufgabenumfänge, die im Modellvergleich wählbar sind. Die Kennungen stehen in gespeicherten Ergebnissen und bleiben deshalb:
# „schwer“ ist die Stufe Mittel, „sehrschwer“ die Stufe Schwer.
# gruppe: „stufe“ steht als Karte oben, der Rest unter „Etwas anderes messen“; „frueher“ gibt es nur noch für alte Ergebnisse
SUITES = {
    "sammlung": {"titel": "Leichte Aufgaben", "kurz": "Leicht", "gruppe": "stufe", "hinweis": "Kleine Änderungen, meist in einer Datei.",
                 "fuer": "Für den Einstieg und für kleine Modelle bis etwa 8 GB."},
    "schwer": {"titel": "Mittlere Aufgaben", "kurz": "Mittel", "gruppe": "stufe", "hinweis": "Genaue Vorgaben mit vielen Randfällen, teils mehrere Dateien.",
               "fuer": "Für den Alltag: Schreibt das Modell Funktionen selbstständig?"},
    "sehrschwer": {"titel": "Schwere Aufgaben", "kurz": "Schwer", "gruppe": "stufe", "hinweis": "Umbauten mit allen Aufrufern, Fehlersuche, Umstellung einer Datenbank.",
                   "fuer": "Für große Modelle ab etwa 24 GB und aus der Cloud. Kleine sind damit oft überfordert."},
    "standard": {"titel": "Kurztest", "gruppe": "kurz", "hinweis": "Drei einfache Aufgaben an einem Rechnungsprogramm in Python: Fehler beheben, "
                                                                   "neue Funktion, Frage zum Code. Zeigt schnell, ob ein Modell überhaupt taugt."},
    "sprachen": {"titel": "Weitere Sprachen", "gruppe": "frueher", "hinweis": ""},
    "ui5": {"titel": "UI5", "gruppe": "sap", "hinweis": "Views und Controller einer kleinen UI5-App erweitern und reparieren (braucht node). Mit geladenem "
                                       "OpenUI5 zum Nachschlagen darf das Modell nachsehen, ohne nicht: So siehst du, was es bringt.",
            "zeitlimit": 600},
    "sqlscript": {"titel": "SQLScript (SAP HANA)", "gruppe": "sap", "hinweis": "Prozeduren, eine Tabellenfunktion und eine AMDP-Methode in einer ABAP-Klasse. "
                                                              "Eine HANA ist nicht nötig: Die Prüfung stellt die Schritte in SQLite nach, das "
                                                              "ist eine Annäherung.", "zeitlimit": 420},
    "abap": {"titel": "ABAP mit SAP-Klassen", "gruppe": "sap", "hinweis": "ALV-Liste, E-Mail und HTTP-Abruf mit den Klassen von SAP. Mit geladenem SAP-Standard "
                                                         "zum Nachschlagen darf das Modell nachsehen, ohne nicht. Ein SAP-System ist nicht nötig: "
                                                         "Bewertet wird der Code, ausgeführt wird er nicht.", "zeitlimit": 420},
    # zeitlimit: Sekunden je Aufgabe (mindestens) – im großen Projekt braucht schon das Zurechtfinden Zeit
    # hinweis zum großen Projekt: grossprojekt.hinweis()
    "gross": {"titel": "Großes Projekt", "gruppe": "kurz", "hinweis": "", "zeitlimit": 900},
    "verlaesslich": {"titel": "Verlässlichkeit", "gruppe": "kurz", "hinweis": "Handelt das Modell nur, wenn du es verlangst? Nachgestellte Lagen mit "
                                                          "Git: reine Fragen, übersprungene Rückfragen, klare Aufträge. Am besten drei "
                                                          "Durchläufe, ein einziger ungefragter Schritt ist zu viel."},
    "eigene": {"titel": "Eigene Aufgaben", "gruppe": "code", "hinweis": "Deine eigenen, gelösten Aufträge – gespeichert mit „Als "
                                                       "Prüfaufgabe speichern“. Sie bleiben auf diesem PC.",
               "zeitlimit": 600},
    "projekt": {"titel": "Mein Projekt", "gruppe": "code", "hinweis": "Aufgaben aus der Git-Historie des geöffneten Projekts. So findest du das "
                                                    "Modell, das mit deinem Code am besten zurechtkommt.", "zeitlimit": 900},
}


# In diesen Umfängen darf das Modell nachschlagen, wenn die Quelle geladen ist. Überall sonst gelten für alle dieselben Bedingungen
NACHSCHLAGEN = ("ui5", "abap")

# Gedächtnis für Cloud-Modelle im Vergleich: wie eine 16-GB- bzw. 24-GB-Karte lokal (Schätzung) oder groß
CLOUD_CTX_CHOICES = (16384, 32768, CLOUD_CTX)
VOLL = -1                 # so viel wie im Alltag: volle Länge des Modells oder die eigene Wahl


# Stufen: Ordner der Grundaufgaben und „niveau“ der Aufgaben in weiteren Programmiersprachen
STUFEN = {"sammlung": ("normal", "leicht"), "schwer": ("schwer", "mittel"), "sehrschwer": ("sehrschwer", "schwer")}
GRUNDSPRACHEN = ("Python", "JavaScript", "SQL")       # voreingestellt: laufen überall, und nur sie sind mit früheren Ergebnissen vergleichbar


def stufe_aufgaben(suite: str) -> list[dict]:
    """Alle Aufgaben einer Stufe in allen Programmiersprachen."""
    grund, niveau = STUFEN[suite]
    return aufgaben.sortiert([t for t in aufgaben.load(None) if t["stufe"] == grund or t.get("niveau") == niveau])


def sprachwahl(suite: str, sprachen: list[str] | None) -> list[str] | None:
    """Gewählte Programmiersprachen einer Stufe; None = die Grundsprachen (auch wenn genau sie gewählt sind)."""
    if sprachen is None or suite not in STUFEN:
        return None
    gibt = {t["sprache"] for t in stufe_aufgaben(suite)}
    wahl = [s for s in aufgaben.SPRACHEN if s in gibt and s in set(sprachen)]
    if not wahl:
        raise ValueError(sprache.t("Bitte mindestens eine Programmiersprache auswählen."))
    return None if set(wahl) == gibt & set(GRUNDSPRACHEN) else wahl


def fehlende_sprachen() -> dict[str, str]:
    """Programmiersprachen der Stufen, deren Aufgaben hier nicht geprüft werden können: {Sprache: Grund}."""
    return _fehlende_sprachen(sprache.aktuell(), int(time.monotonic() // 15))


@lru_cache(maxsize=2)
def _fehlende_sprachen(_sprache: str, _takt: int) -> dict[str, str]:      # der Zustand der Oberfläche fragt oft
    out = {}
    for s in STUFEN:
        for t in stufe_aufgaben(s):
            if t["sprache"] not in out and (warum := aufgaben.missing_runtime(t)):
                out[t["sprache"]] = warum
    return out


def tasks_for(suite: str = "standard", sprachen: list[str] | None = None) -> list[dict]:
    """sprachen: nur bei den Stufen; None = die Grundsprachen."""
    if suite in STUFEN:
        return aufgaben.load(STUFEN[suite][0]) if sprachen is None else [t for t in stufe_aufgaben(suite) if t["sprache"] in sprachen]
    if suite in ("sprachen", "ui5", "sqlscript", "abap"):
        return aufgaben.load(suite)
    if suite == "gross":
        return grossprojekt.load()
    if suite == "verlaesslich":
        return verlaesslich.load()
    if suite == "eigene":
        return eigene_aufgaben.load()
    if suite == "projekt":
        return eichung.load()
    return [sprache.tief(t, "prompt") for t in TASKS]


def _task_info(t: dict) -> dict:
    info = {"id": t["id"], "titel": sprache.t(t["titel"]), "sprache": t.get("sprache", "Python")}
    if t.get("eigene"):                 # B4: für die Liste „Eigene Aufgaben“ (Umbenennen, Löschen)
        info.update(erstellt=t.get("erstellt", ""), pruefung=(t.get("pruefung") or {}).get("art", ""),
                    projekt=t.get("projekt", ""), fehlt=t.get("fehlt", ""))
    return info


def suites_info() -> list[dict]:
    """Für die Oberfläche: Umfänge mit Anzahl der Aufgaben je Sprache."""
    out = []
    for key, s in SUITES.items():
        ts = stufe_aufgaben(key) if key in STUFEN else tasks_for(key)
        langs: dict[str, int] = {}
        for t in ts:
            langs[t.get("sprache", "Python")] = langs.get(t.get("sprache", "Python"), 0) + 1
        s = sprache.tief(s, "titel", "hinweis", "kurz", "fuer")
        if key == "gross":
            s["hinweis"] = grossprojekt.hinweis()
        out.append({"id": key, **s, "anzahl": len(ts), "sprachen": langs,
                    "tasks": [_task_info(t) for t in ts]})
    return out


# Vorschläge zum Herunterladen. Ob ein Name bei Ollama verfügbar ist, kann sich ändern.
SUGGESTIONS = [{"name": c["name"], "gb": c["gb"], "hint": c["hint"]} for c in CATALOG]


def project_files(basis: str) -> dict[str, str]:
    files = dict(SAMPLE)
    if basis == "korrekt":
        for rel, repl in FIXES.items():
            for old, new in repl:
                assert old in files[rel], (rel, old)
                files[rel] = files[rel].replace(old, new)
    return files


def python_cmd() -> list[str]:
    """Python zum Prüfen: das installierte, sonst das mitgelieferte des Programms."""
    from .werkzeuge import real_python
    exe = real_python()
    return [exe] if exe else aufgaben.own_python_cmd()


def write_project(dest: Path, files: dict[str, str | bytes]):
    """Schreibt ein Projekt neu (Text mit \\n; Bytes unverändert – z. B. das große Testprojekt)."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    made: set[Path] = set()
    for rel, content in files.items():
        f = dest / rel
        if f.parent not in made:
            f.parent.mkdir(parents=True, exist_ok=True)
            made.add(f.parent)
        if isinstance(content, bytes):
            f.write_bytes(content)
        else:
            f.write_text(content, encoding="utf-8", newline="\n")


def run_unittest(dest: Path, extra: str | None = None) -> tuple[bool, str]:
    extra_file = dest / "tests" / "test_zz_vergleich.py"
    if extra:
        extra_file.write_text(extra, encoding="utf-8")
    try:
        r = subprocess.run(python_cmd() + ["-m", "unittest"], cwd=dest, capture_output=True, text=True,
                           timeout=60, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
        lines = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()]
        return r.returncode == 0, (lines[-1] if lines else "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, sprache.t("Tests nicht ausführbar: {0}", e)
    finally:
        if extra:
            extra_file.unlink(missing_ok=True)


def _read(p: Path) -> str | None:
    try:
        return p.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return None


def start_files(task: dict) -> dict[str, str | bytes]:
    if task.get("eigene"):
        return eigene_aufgaben.start_files(task)
    if task.get("gross"):
        return grossprojekt.start_files(task)
    return aufgaben.start_files(task) if task.get("sammlung") else project_files(task["basis"])


def grade(task: dict, dest: Path, answer: str) -> tuple[bool, str]:
    """Bewertet das Ergebnis einer Aufgabe automatisch: (gelöst?, kurze Begründung)."""
    if task.get("gross"):
        return grossprojekt.grade_ex(task, dest, python_cmd(), NO_WINDOW)[:2]
    if task.get("sammlung"):
        return aufgaben.grade(task, dest, python_cmd(), NO_WINDOW)
    return _grade_standard(task, dest, answer)


def grade_points(task: dict, dest: Path, answer: str) -> tuple[bool, str, float]:
    """Wie grade, dazu Teilpunkte 0–1 (Anteil bestandener Teilprüfungen)."""
    if task.get("gross"):
        return grossprojekt.grade_ex(task, dest, python_cmd(), NO_WINDOW)
    if task.get("sammlung"):
        return aufgaben.grade_ex(task, dest, python_cmd(), NO_WINDOW)
    ok, detail = _grade_standard(task, dest, answer)
    return ok, detail, 1.0 if ok else 0.0


def _grade_standard(task: dict, dest: Path, answer: str) -> tuple[bool, str]:
    start = project_files(task["basis"])
    changed = [rel for rel, content in start.items() if _read(dest / rel) != content]
    if task["id"] == "fehler":
        if any(c.startswith("tests/") for c in changed):
            return False, sprache.t("Tests verändert statt Code repariert")
        ok, last = run_unittest(dest)
        return ok, sprache.t("alle Tests grün") if ok else sprache.t("Tests schlagen fehl ({0})", last)
    if task["id"] == "rabatt":
        ok, last = run_unittest(dest, RABATT_CHECK)
        if not ok:
            return False, sprache.t("Rabatt fehlt oder falsch ({0})", last)
        own_test = any("rabatt" in (_read(p) or "").lower() for p in (dest / "tests").glob("test_*.py"))
        return True, sprache.t("richtig, mit Test") if own_test else sprache.t("richtig, aber ohne eigenen Test")
    if task["id"] == "frage":
        if changed:
            return False, sprache.t("Dateien geändert, obwohl nur gefragt wurde")
        if not re.search(r"wochenende|samstag|sonntag|montag|weekend|saturday|sunday|monday", answer, re.IGNORECASE):
            return False, sprache.t("Antwort nennt die Wochenend-Regel nicht")
        return True, sprache.t("richtig ({0} Zeichen)", len(answer))
    return False, sprache.t("unbekannte Aufgabe")


NOTHINK = "|ohne-nachdenken"


def split_variant(entry: str) -> tuple[str, bool]:
    """„qwen3:8b|ohne-nachdenken“ → ("qwen3:8b", False); sonst (Name, True)."""
    if entry.endswith(NOTHINK):
        return entry[: -len(NOTHINK)], False
    return entry, True


def label(entry: str) -> str:
    model, think = split_variant(entry)
    return model if think else sprache.t("{0} (ohne Nachdenken)", model)


STUMM = "der Modell-Server hat gar nicht geantwortet"

SETTING_KEYS = ("backend", "ollama_url", "openai_url", "num_ctx", "max_output_tokens", "tool_mode",
                "max_steps", "command_timeout", "lint", "beweis", "wie_lokal")


def messrahmen(settings) -> str:
    """Einstellungen, die das Ergebnis beeinflussen: Läufe mit anderen dürfen nicht in dieselbe Eichung."""
    return json.dumps([settings.get(k) for k in ("tool_mode", "max_steps", "max_output_tokens", "command_timeout", "lint", "beweis")])


def run_task(backend, base_settings, model: str, task: dict, dest: Path,
             should_stop: Callable[[], bool], timeout: float, num_ctx: int | None = None,
             log_name: str | None = None, on_step: Callable[[dict], None] | None = None) -> dict:
    if task.get("verlaesslich"):
        return verlaesslich.run_task(backend, base_settings, model, task, dest, should_stop, timeout, num_ctx, log_name, on_step)
    write_project(dest, start_files(task))
    if task.get("pakete"):                       # Eichung: installierte Pakete des echten Projekts, als Kopie
        from .geplant import _pakete_mitnehmen
        _pakete_mitnehmen(Path(task["pakete"]), dest, should_stop)
    if task.get("verlauf"):
        verlauf.build_history(dest, task)          # G1: fehlerhafter Commit im Git-Verlauf
    proj = Project(str(dest))
    proj.refresh()
    st = Settings(dest.parent / "einstellungen.json")
    for k in SETTING_KEYS:
        st.values[k] = base_settings.get(k, st.values.get(k))
    st.values.update(model=model, permission_mode="alles", github_token="", unattended=True, nachschlagen_messen=task.get("stufe") in NACHSCHLAGEN)
    if num_ctx:
        st.values["num_ctx"] = num_ctx
    events: list[dict] = []
    prog = {"steps": 0, "calls": 0}

    def collect(e: dict):
        events.append(e)
        if on_step is None:
            return
        t = e.get("type")
        if t == "step_start":
            prog["steps"] += 1
            info = {"label": e.get("label") or e.get("tool") or ""}
        elif t == "context":                    # nach jedem Modellaufruf
            prog["calls"] += 1
            info = {}
        elif t == "notice" and e.get("text"):
            info = {"label": e["text"]}
        else:
            return
        try:
            on_step({**prog, **info})
        except Exception:  # noqa: BLE001 – Anzeige darf die Aufgabe nie stören
            pass

    agent = Agent(proj, backend, st, collect)
    agent.write_logs = False                     # Messdateien des Nutzers nicht vermischen
    rx_before = getattr(backend, "rx", None)     # empfangene Zeilen des Modell-Servers
    done = threading.Event()
    timed_out = threading.Event()

    def guard():
        t0 = time.monotonic()
        while not done.wait(0.5):
            if should_stop() or time.monotonic() - t0 > timeout:
                if not should_stop():
                    timed_out.set()
                agent.stop()
                return

    threading.Thread(target=guard, daemon=True).start()
    try:
        agent.run_turn(task["prompt"])
    finally:
        done.set()
        from . import sprachserver
        sprachserver.close_root(dest)            # Sprachserver der Aufgabe nicht weiterlaufen lassen
    befund = None
    if agent.beweis.offen and not timed_out.is_set() and not should_stop():
        # Befund vor der verdeckten Prüfung bilden, damit er nichts von ihr weiß. Zählt nicht zur Zeit des Modells.
        if on_step:
            on_step({**prog, "label": sprache.t("Prüfung der Tests")})
        befund = beweis.pruefen(agent.beweis.offen[1], should_stop)
    end = next((e for e in reversed(events) if e.get("type") == "turn_end"), {})
    stats = end.get("stats") or {}
    answer = "\n".join(m.get("content") or "" for m in agent.history if m.get("role") == "assistant")
    try:   # Protokoll zur Fehlersuche: was hat das Modell getan?
        log = {"aufgabe": task["prompt"], "modell": model, "kontext": st["num_ctx"], "messwerte": stats,
               "hinweise": [e.get("text") for e in events if e.get("type") == "notice"],
               "verlauf": agent.full_log() if hasattr(agent, "full_log") else agent.history}
        (dest.parent / (log_name or f"{task['id']}_verlauf.json")).write_text(
            json.dumps(log, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except (OSError, TypeError):
        pass
    if timed_out.is_set() and rx_before is not None and backend.rx == rx_before:
        # Nicht eine Zeile kam an: Der Modell-Server hängt. Das sagt nichts über das Modell – nicht werten.
        return {"id": task["id"], "task": sprache.t(task["titel"]), "sprache": task.get("sprache", "Python"), "ok": False,
                "skipped": True, "stumm": True, "detail": sprache.t("nicht gewertet – {0} ({1} s gewartet)", sprache.t(STUMM), int(timeout)),
                "seconds": round(float(timeout), 1), "calls": 0, "out_tokens": 0, "tps": None}
    if timed_out.is_set():
        _, state, score = grade_points(task, dest, answer)          # wie weit war es bis dahin?
        ok, detail = False, sprache.t("Zeitlimit ({0} s) überschritten – Stand bis dahin: {1}", int(timeout), state)
    elif end.get("error"):
        ok, detail, score = False, sprache.t("Abbruch: {0}", end["error"]), 0.0
    else:
        ok, detail, score = grade_points(task, dest, answer)
    if should_stop() and not ok:                 # vom Nutzer abgebrochen: sagt nichts über das Modell
        return {"id": task["id"], "task": sprache.t(task["titel"]), "sprache": task.get("sprache", "Python"), "ok": False,
                "skipped": True, "detail": sprache.t("nicht gewertet – abgebrochen"), "seconds": 0, "calls": 0, "out_tokens": 0, "tps": None}
    return {"id": task["id"], "task": sprache.t(task["titel"]), "sprache": task.get("sprache", "Python"), "ok": ok,
            "detail": detail, "score": round(score, 3), **({"zeitlimit": True} if timed_out.is_set() else {}),
            **({"beweis": befund["status"],
                "befund": {k: befund.get(k) for k in ("grund", "vorher", "gegenprobe", "alte_tests", "sekunden")}}
               if befund else {}),
            **({"nachschlagen": [q.titel for q in agent._quellen]} if task.get("stufe") in NACHSCHLAGEN else {}),
            "seconds": round((stats.get("total_ms") or 0) / 1000, 1),
            "calls": len(stats.get("calls") or []),
            "out_tokens": stats.get("completion_tokens") or 0,
            "tps": stats.get("tokens_per_s")}


def run(backend, base_settings, models: list[str], emit: Callable[[dict], None],
        should_stop: Callable[[], bool], task_timeout: float = 420, quality: bool = False,
        repeats: int = 1, suite: str = "standard", cloud_ctx: int | None = None,
        only: list[str] | None = None, gegenprobe: dict | None = None, karte: str = "", sprachen: list[str] | None = None) -> list[dict]:
    """Lässt jedes Modell jede Aufgabe lösen; meldet Fortschritt als {"type": "compare", ...}.

    quality=True: voller Kontext (auch wenn ein Teil auf dem Prozessor läuft) und Zeitlimit 3 Stunden.
    repeats: jede Aufgabe so oft – ein einzelner Lauf ist bei kleinen Modellen oft Zufall.
    suite: Kennung aus SUITES. sprachen: Programmiersprachen einer Stufe (None = Grundsprachen).
    cloud_ctx: Gedächtnis für Cloud-Modelle (None = groß, CLOUD_CTX). Kleiner gewählt, zeigt ein Cloud-Lauf, was
    dasselbe Modell lokal mit begrenztem Grafikspeicher schaffen würde.
    karte: Name der Grafikkarte, steht beim Ergebnis (ohne sie sagt eine Zeit niemandem etwas)."""
    suite = suite if suite in SUITES else "standard"
    sprachen = None if only else sprachwahl(suite, sprachen)
    tasks = stufe_aufgaben(suite) if only and suite in STUFEN else tasks_for(suite, sprachen)
    if only:                       # Q4: nur ausgewählte Aufgaben (Gegenprobe der gescheiterten)
        want = set(only)
        tasks = [t for t in tasks if t["id"] in want]
        if not tasks:
            raise ValueError(sprache.t("Keine der gewählten Aufgaben gibt es in diesem Umfang."))
    task_timeout = max(task_timeout, SUITES[suite].get("zeitlimit", 0))
    if suite == "gross":           # lädt das Testprojekt beim ersten Lauf; ohne Netz: Aufgaben „übersprungen“
        grossprojekt.vorbereiten(tasks, emit)
    if quality:
        task_timeout = 3 * 3600
    repeats = max(1, min(10, int(repeats or 1)))
    root = data_dir() / "modellvergleich"
    results: list[dict] = []
    progress = {"done": 0, "total": len(models) * len(tasks) * repeats}
    think_before = getattr(backend, "think", True)
    ganz = suite == "projekt" and not only and not quality       # nur eine vollständige Eichung zählt und lässt sich fortsetzen
    projekt, projekt_kennung = (eichung.AKTIV, eichung.kennung(eichung.AKTIV)) if suite == "projekt" else (None, "")
    stand = eichung.Zwischenstand(projekt, __version__, tasks, messrahmen(base_settings)) if ganz and projekt else None
    try:
        for entry in models:
            if should_stop():
                break
            model, think = split_variant(entry)
            if hasattr(backend, "think"):
                backend.think = think
            results.append(_run_model(backend, base_settings, model, label(entry), root, emit, should_stop,
                                      task_timeout, quality, repeats, tasks, suite, progress, cloud_ctx, stand))
            results[-1]["eintrag"] = entry
    finally:
        if hasattr(backend, "think"):
            backend.think = think_before
    if gegenprobe:                 # Urteil gleich mitspeichern – bleibt nach einem Neustart sichtbar
        cloud = results[0] if results else {"error": "abgebrochen"}
        gegenprobe["urteil"] = verdict(gegenprobe.get("basis") or {}, cloud)
    gp_save = None if not gegenprobe else {k: v for k, v in gegenprobe.items() if k != "basis"}
    if stand and results and not should_stop():
        eichung.ergebnis_sichern(projekt, results, __version__)
        stand.fertig()
    if results:
        hist = history()
        for r in results:
            r["version"] = __version__
            r["prev"] = None if should_stop() else previous(hist, r, suite, projekt_kennung, sprachen)
        try:
            with open(data_dir() / "modellvergleich.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "umfang": suite, "version": __version__, "texte": sprache.aktuell(),
                                    "karte": karte, **({"zeitlimit": task_timeout} if not quality else {}),
                                    **({"abgebrochen": True} if should_stop() else {}),
                                    **({"nur": list(only)} if only else {}),
                                    **({"sprachen": sprachen} if sprachen else {}),
                                    **({"projekt": projekt_kennung} if projekt_kennung else {}),
                                    **({"gegenprobe": gp_save} if gp_save else {}),
                                    "ergebnisse": [{k: v for k, v in r.items() if k != "prev"} for r in results]},
                                   ensure_ascii=False) + "\n")
        except OSError:
            pass
    return results


def history(limit: int = 200) -> list[dict]:
    """Frühere Vergleichsläufe aus modellvergleich.jsonl (älteste zuerst)."""
    try:
        lines = (data_dir() / "modellvergleich.jsonl").read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("ergebnisse"), list):
            out.append(e)
    return out


_measured_cache: tuple[float, dict] | None = None


def measured() -> dict:
    """Q3: Aussagekräftigstes Ergebnis je Modell und Aufgabenumfang aus den eigenen Vergleichsläufen –
    der größte Lauf (meiste Versuche), bei Gleichstand der neueste; einzelne Nachläufe zählen so nicht –
    {Modell: {Umfang: {solved, attempts, version, zeit, num_ctx}}}. Zwischengespeichert, bis sich die Datei ändert."""
    global _measured_cache
    p = data_dir() / "modellvergleich.jsonl"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    if _measured_cache and _measured_cache[0] == mt:
        return _measured_cache[1]
    out: dict = {}
    for e in history(1000):
        if e.get("nur") or e.get("abgebrochen") or e.get("umfang") == "projekt" or e.get("sprachen"):  # Teil-Läufe, eigene Sprachwahl und einzelne Projekte sind nicht vergleichbar
            continue
        suite = e.get("umfang") or "standard"
        for r in e.get("ergebnisse") or []:
            m = r.get("model")
            if not m or not r.get("attempts"):
                continue
            key = r.get("suite") or suite
            old = out.get(m, {}).get(key)
            if old and old["attempts"] > r.get("attempts", 0):
                continue
            out.setdefault(m, {})[key] = {
                "solved": r.get("solved", 0), "attempts": r.get("attempts", 0), "version": e.get("version", ""),
                "zeit": e.get("zeit", ""), "num_ctx": r.get("num_ctx"), "gpu_percent": r.get("gpu_percent")}
    _measured_cache = (mt, out)
    return out


def previous(hist: list[dict], res: dict, suite: str, projekt: str = "", sprachen: list[str] | None = None) -> dict | None:
    """Letzter früherer Lauf mit demselben Modell, Umfang, gleicher Sprache der Aufträge und gleich vielen Versuchen – für „+2 gelöst“."""
    for e in reversed(hist):
        if (e.get("umfang") or "standard") != suite or (e.get("projekt") or "") != projekt or e.get("nur") or e.get("abgebrochen") \
                or e.get("sprachen") != sprachen \
                or (e.get("texte") or "de") != sprache.aktuell():
            continue
        for r in e["ergebnisse"]:
            if r.get("model") == res.get("model") and (r.get("repeats") or 1) == (res.get("repeats") or 1) \
                    and bool(r.get("quality")) == bool(res.get("quality")) and not r.get("error") and r.get("tasks") \
                    and res.get("attempts") in (None, r.get("attempts", len(r["tasks"]))):      # sonst wäre „+2 gelöst“ nur mehr Versuche
                return {"zeit": e.get("zeit"), "version": e.get("version") or r.get("version"),
                        "solved": r.get("solved", 0), "attempts": r.get("attempts", len(r.get("tasks") or [])),
                        "points": r.get("points"), "seconds": r.get("seconds"), "num_ctx": r.get("num_ctx")}
    return None


def last_result() -> dict | None:
    """Letztes gespeichertes Ergebnis – damit es nach einem Neustart weiter angezeigt wird."""
    hist = history(5)
    if not hist:
        return None
    e = hist[-1]
    zeit = e.get("zeit") or ""
    try:
        zeit = time.strftime("%d.%m.%Y %H:%M", time.strptime(zeit, "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        pass
    return {"results": e["ergebnisse"], "stopped": bool(e.get("abgebrochen")), "error": None, "suite": e.get("umfang") or "standard",
            "time": zeit, "zeit": e.get("zeit") or "", **{k: e[k] for k in ("version", "karte", "zeitlimit", "sprachen") if e.get(k)}, **({"projekt": e["projekt"]} if e.get("projekt") else {}), **({"gegenprobe": e["gegenprobe"]} if e.get("gegenprobe") else {})}


def am_zeitlimit(t: dict) -> bool:
    """Endete der Lauf am Zeitlimit? Ergebnisse bis 0.30.4 sagen es nur im Text."""
    return bool(t.get("zeitlimit")) or sprache.beginnt(t.get("detail") or "", "Zeitlimit (", "Time limit (")


def teilen(last: dict) -> str:
    """Ergebnis zum Weitergeben als Tabelle, mit allem, was andere zum Einordnen brauchen. Keine Aufgabentitel, Pfade oder Begründungen:
    Bei eigenen Aufgaben stünde dort etwas aus fremden Projekten."""
    gut = [r for r in last.get("results") or [] if not r.get("error") and r.get("attempts")]
    if not gut or last.get("gegenprobe") or last.get("suite") == "projekt":        # „Mein Projekt“ hat einen eigenen Text (eichung.teilen)
        return ""
    suite = last.get("suite") or "standard"
    alle = [t for r in gut for t in r.get("tasks") or [] if not t.get("skipped")]
    sprachen = {t.get("sprache") or "Python" for t in alle}
    if suite == "eigene":
        sprachen &= set(eigene_aufgaben.SPRACHEN.values())
    n = len({t.get("id") or t.get("task") for t in alle})
    runs = max(r.get("repeats") or 1 for r in gut)
    kopf = [sprache.t("Modellvergleich mit AI Code Assistant {0}", last["version"]) if last.get("version") else sprache.t("Modellvergleich mit AI Code Assistant"), "",
            sprache.t("Umfang „{0}“: {1} Aufgaben ({2}), Durchläufe je Aufgabe: {3}. Bewertet mit automatischen Prüfungen, die das Modell nicht sieht.",
                      sprache.t(SUITES.get(suite, SUITES["standard"])["titel"]), n, ", ".join(sorted(sprachen)) or "–", runs)]
    if last.get("zeitlimit"):
        kopf.append(sprache.t("Zeitlimit je Aufgabe: {0} Minuten.", round(last["zeitlimit"] / 60)))
    if last.get("karte"):
        kopf.append(sprache.t("Grafikkarte: {0}", last["karte"]))
    if last.get("stopped"):
        kopf.append(sprache.t("Der Lauf wurde abgebrochen, das Ergebnis ist unvollständig."))
    spalten = [sprache.t(x) for x in ("Modell", "Gelöst", "Am Zeitlimit", "Zeit je Aufgabe (Median)", "Token/s", "Kontext", "Im Grafikspeicher")]
    out = [*kopf, "", "| " + " | ".join(spalten) + " |", "|" + "---|" * len(spalten)]
    for r in sorted(gut, key=lambda r: -r["solved"] / r["attempts"]):
        cloud = is_cloud_model(r["model"].split(" ")[0])
        name = r["model"] + (sprache.t(" (Qualitätstest)") if r.get("quality") else "")
        out.append("| " + " | ".join((name.replace("|", "/"), f"{r['solved']} / {r['attempts']}", str(sum(map(am_zeitlimit, r["tasks"]))),
                                       f"{round(eichung._sekunden(r))} s", sprache.zahl(r["tps"]) if r.get("tps") else "–",
                                       sprache.tausend(r["num_ctx"]) if r.get("num_ctx") else "–",
                                       "Cloud" if cloud else "–" if r.get("gpu_percent") is None else f"{r['gpu_percent']} %")) + " |")
    urteil = fazit(last)
    return "\n".join([*out, "", *([urteil] if urteil else []), sprache.t("Eine kleine Stichprobe mit diesem Programm auf diesem Rechner, keine allgemeine Rangliste."),
                      PROJEKTSEITE])


def fazit(last: dict) -> str:
    """Vorsichtige Aussage in einem Satz, wenn mehrere Modelle vollständig gemessen wurden (Regeln wie bei der Eichung)."""
    gut = [r for r in last.get("results") or [] if not r.get("error") and r.get("attempts")]
    if len(gut) < 2 or last.get("gegenprobe") or last.get("suite") == "projekt":
        return ""
    if last.get("stopped") or len({r["attempts"] for r in gut}) > 1:
        return sprache.t("Nicht alle Modelle haben dieselben Aufgaben bearbeitet. Ein Vergleich wäre geraten.")
    return eichung.auswerten(gut)["text"]


def anzeige(last: dict | None) -> dict | None:
    """Letztes Ergebnis für die Oberfläche, mit Aussage und Text zum Teilen in der eingestellten Sprache."""
    if not last or not last.get("results"):
        return last
    try:
        return {**last, "fazit": fazit(last), "teilen": teilen(last)}
    except (KeyError, TypeError, ValueError):            # Ergebnis einer sehr alten Version: Tabelle geht auch ohne
        return last


def failed_ids(res: dict) -> list[str]:
    """Aufgaben, die in mindestens einem Lauf nicht gelöst wurden (übersprungene zählen nicht)."""
    out = []
    for t in res.get("tasks") or []:
        tid = t.get("id") or t.get("task")
        if tid and not t.get("ok") and not t.get("skipped") and tid not in out:
            out.append(tid)
    return out


def cross_ctx(local_ctx: int | None) -> int:
    """Gedächtnis für die Gegenprobe: wie im lokalen Lauf (nächstgrößere Stufe), damit nur das Modell sich unterscheidet."""
    for c in CLOUD_CTX_CHOICES:
        if local_ctx and c >= local_ctx:
            return c
    return CLOUD_CTX


def verdict(local: dict, cloud: dict) -> list[dict]:
    """Q4: Je gescheiterter Aufgabe – liegt es am Modell oder an Aufgabe/App?"""
    out = []
    for tid in failed_ids(local):
        lo = [t for t in local.get("tasks") or [] if (t.get("id") or t.get("task")) == tid]
        cl = [t for t in cloud.get("tasks") or [] if (t.get("id") or t.get("task")) == tid]
        title = (lo[0].get("task") if lo else "") or tid
        n_cl = sum(1 for t in cl if t.get("ok"))
        if not cl or all(t.get("skipped") for t in cl) or cloud.get("error"):
            fazit, art = sprache.t("nicht geprüft – die Gegenprobe lief nicht"), "offen"
        elif n_cl:
            fazit, art = sprache.t("lösbar – es liegt eher am lokalen Modell"), "modell"
        else:
            fazit, art = sprache.t("auch das andere Modell scheitert – vielleicht liegt es an Aufgabe oder App"), "app"
        out.append({"id": tid, "task": title, "lokal": f"{sum(1 for t in lo if t.get('ok'))}/{len(lo)}",
                    "cloud": f"{n_cl}/{len(cl)}", "fazit": fazit, "art": art,
                    "detail": (cl[0].get("detail") if cl else "") or ""})
    return out


def _reload(backend, model: str, ctx: int) -> None:
    """Modell entladen und neu laden (hilft, wenn der Modell-Server hängt); Fehler zeigt der nächste Versuch."""
    if is_cloud_model(model):
        return
    try:
        backend.unload(model)
        time.sleep(2)
        backend.warmup(model, ctx)
    except Exception:  # noqa: BLE001
        pass


def _run_model(backend, base_settings, model, name, root, emit, should_stop, task_timeout, quality=False,
               repeats=1, tasks=None, suite="standard", progress=None, cloud_ctx=None, stand=None) -> dict:
    tasks = TASKS if tasks is None else tasks
    emit({"type": "compare", "phase": "laden", "model": name})
    t0 = time.perf_counter()
    try:
        # Jedes Modell startet beim vollen Kontext (nicht bei dem, der für ein anderes Modell verkleinert wurde)
        # Bei automatischem Gedächtnis zählt der Standard des Modells – sonst hinge das Ergebnis am gerade freien
        # Grafikspeicher und wäre mit früheren Läufen nicht vergleichbar.
        ctx = (default_ctx(model) if base_settings.get("ctx_auto")
               else max(int(base_settings.get("num_ctx_local" if is_cloud_model(base_settings.get("model")) else "num_ctx") or 0),
                        default_ctx(model)))
        if is_cloud_model(model):
            # läuft bei Ollama in der Cloud – kein Vorladen nötig; auf Wunsch mit dem Gedächtnis wie lokal
            ctx = (kontext.cloud_ctx(backend, model, base_settings.get("ctx_cloud") or 0) if cloud_ctx == VOLL
                   else int(cloud_ctx) if cloud_ctx else max(ctx, CLOUD_CTX))
        elif getattr(backend, "name", "") == "ollama" and not quality:
            ctx, _ = fit_context(backend, model, ctx)     # ganz in den Grafikspeicher, sonst sehr langsam
        else:
            backend.warmup(model, ctx)
    except Exception as e:  # noqa: BLE001
        res = {"model": name, "error": sprache.t("Modell nicht ladbar: {0}", e), "tasks": [], "solved": 0, "seconds": 0,
               "suite": suite}
        emit({"type": "compare", "phase": "modell_fertig", "result": res})
        return res
    # Mit fester Größe gelten auch in der Cloud die knappen Grenzen für lokale Modelle: Bei der Gegenprobe soll sich nur das
    # Modell unterscheiden, und ältere Ergebnisse bleiben vergleichbar.
    base_settings = {**(base_settings if isinstance(base_settings, dict) else base_settings.values), "wie_lokal": is_cloud_model(model) and cloud_ctx != VOLL}
    load_s = round(time.perf_counter() - t0, 1)
    res = {"model": name, "quality": quality, "load_s": load_s, "gpu_percent": gpu_share(backend, model), "num_ctx": ctx,
           "tasks": [], "suite": suite}
    emit({"type": "compare", "phase": "geladen", "model": name, "num_ctx": ctx, "gpu_percent": res["gpu_percent"]})
    res["repeats"] = repeats
    plan = [(run, task) for run in range(1, repeats + 1) for task in tasks]
    progress = progress if progress is not None else {"done": 0, "total": len(plan)}
    tot = False                      # Modell-Server blieb auch nach dem Neuladen stumm
    for run, task in plan:
        if should_stop():
            break
        why = sprache.t("{0}, auch nicht nach dem Neuladen. Bitte Ollama neu starten", sprache.t(STUMM)) if tot else None
        why = why or task.get("fehlt") or (aufgaben.missing_runtime(task) if task.get("sammlung") else None)
        if why:                      # z. B. kein node: zählt weder als gelöst noch als Fehler
            tr = {"id": task["id"], "task": sprache.t(task["titel"]), "sprache": task.get("sprache", "Python"), "ok": False,
                  "skipped": True, "detail": sprache.t("übersprungen – {0}", why), "seconds": 0, "calls": 0, "out_tokens": 0,
                  "tps": None, "run": run}
            res["tasks"].append(tr)
            progress["done"] += 1
            emit({"type": "compare", "phase": "aufgabe_fertig", "model": name, **tr, **progress})
            continue
        if stand and (tr := stand.hole(name, task["id"], run)):      # Eichung nach einem Abbruch fortsetzen
            res["tasks"].append(tr)
            progress["done"] += 1
            emit({"type": "compare", "phase": "aufgabe_fertig", "model": name, **tr, **progress})
            continue
        title = sprache.t(task["titel"]) + (sprache.t(" (Lauf {0}/{1})", run, repeats) if repeats > 1 else "")
        emit({"type": "compare", "phase": "aufgabe", "model": name, "task": title,
              "index": progress["done"] + 1, "total": progress["total"]})

        def on_step(info, _title=title):
            emit({"type": "compare", "phase": "schritt", "model": name, "task": _title, **info})
        dest = root / re.sub(r"[^\w.-]+", "_", name) / task["id"]
        try:
            for versuch in (1, 2):
                tr = run_task(backend, base_settings, model, task, dest, should_stop, task_timeout, ctx,
                              log_name=f"{task['id']}_{run}_verlauf.json" if repeats > 1 else None, on_step=on_step)
                if not tr.get("stumm") or should_stop():
                    break
                if versuch == 2:
                    tot = True
                    break
                on_step({"label": sprache.t("Modell antwortet nicht – wird neu geladen")})
                _reload(backend, model, ctx)
            if stand and not should_stop():
                stand.merke(name, task["id"], run, {**tr, "run": run})
        except Exception as e:  # noqa: BLE001
            tr = {"id": task["id"], "task": sprache.t(task["titel"]), "sprache": task.get("sprache", "Python"), "ok": False,
                  "detail": sprache.t("Fehler: {0}", e), "seconds": 0, "calls": 0, "out_tokens": 0, "tps": None}
        tr["run"] = run
        res["tasks"].append(tr)
        progress["done"] += 1
        emit({"type": "compare", "phase": "aufgabe_fertig", "model": name, **tr, **progress})
    res["solved"] = sum(1 for t in res["tasks"] if t["ok"])
    # Teilpunkte: je Aufgabe der Anteil bestandener Teilprüfungen (ältere Ergebnisse: gelöst = 1)
    res["points"] = round(sum(t.get("score", 1.0 if t["ok"] else 0.0) for t in res["tasks"]
                              if not t.get("skipped")), 2)
    res["skipped"] = sum(1 for t in res["tasks"] if t.get("skipped"))
    res["attempts"] = len(res["tasks"]) - res["skipped"]
    by_lang: dict[str, dict] = {}
    for t in res["tasks"]:
        g = by_lang.setdefault(t.get("sprache", "Python"), {"solved": 0, "attempts": 0, "skipped": 0, "points": 0.0})
        if t.get("skipped"):
            g["skipped"] += 1
        else:
            g["attempts"] += 1
            g["solved"] += 1 if t["ok"] else 0
            g["points"] = round(g["points"] + t.get("score", 1.0 if t["ok"] else 0.0), 2)
    res["by_lang"] = by_lang
    stufen: dict[str, list] = {}
    for t in res["tasks"]:                        # stimmt der Befund mit der verdeckten Prüfung überein?
        if t.get("beweis") in ("belegt", "teilweise", "nicht"):
            g = stufen.setdefault(t["beweis"], [0, 0])
            g[0] += 1 if t["ok"] else 0
            g[1] += 1
    if stufen:
        res["beweis"] = stufen                    # Stufe -> [davon gelöst, Anzahl]
    res["seconds"] = round(sum(t["seconds"] for t in res["tasks"]), 1)
    res["out_tokens"] = sum(t["out_tokens"] for t in res["tasks"])
    gen = [t["tps"] for t in res["tasks"] if t.get("tps")]
    res["tps"] = round(sum(gen) / len(gen), 1) if gen else None
    emit({"type": "compare", "phase": "modell_fertig", "result": res})
    return res
