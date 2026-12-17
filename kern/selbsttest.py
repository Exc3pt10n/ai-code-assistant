"""Gerüst für den Selbsttest (Sprint 5, nach Abnahme 7).

Im Abnahmelauf verbrauchte das Modell viele Schritte mit Fehlern im eigenen Prüfskript (Daten laden, Zeilen
entpacken, fetchall auf einer Liste …), bevor der Test den eigentlichen Fehler zeigen konnte. Die App schreibt
deshalb das Grundgerüst selbst: Laden, Ausführen, eine Prüfhilfe mit klarer Ausgabe. Das Modell ergänzt nur
noch die Prüfungen an der Markierung.

Ohne Prüfungen schlägt das Gerüst absichtlich fehl – ein leeres Skript darf nicht als bestanden gelten.
"""
from __future__ import annotations

import re
from pathlib import Path

MARK = {"py": "# >>> PRUEFUNGEN HIER <<<", "sql": "# >>> PRUEFUNGEN HIER <<<", "js": "// >>> PRUEFUNGEN HIER <<<"}
NAME = {"py": "_selbsttest.py", "sql": "_selbsttest.py", "js": "_selbsttest.js"}

_PY_HELPER = '''import sys
import pathlib
import traceback

HIER = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
_anzahl = 0
_fehler = 0


def pruefe(regel, pruefung, info=""):
    """pruefung: Bedingung oder Funktion ohne Argumente (lambda: ...). Ausnahmen zählen als Fehler."""
    global _anzahl, _fehler
    _anzahl += 1
    try:
        ok = pruefung() if callable(pruefung) else pruefung
    except Exception as e:
        ok, info = False, f"{type(e).__name__}: {e}"
    if ok:
        print(f"OK    {regel}")
    else:
        _fehler += 1
        print(f"FEHLT {regel}" + (f" – {info}" if info else ""))


def wirft(funktion, ausnahme=Exception):
    """True, wenn funktion() die Ausnahme auslöst."""
    try:
        funktion()
    except ausnahme:
        return True
    except Exception:
        return False
    return False
'''

_PY_END = '''
if _anzahl == 0:
    print("FEHLT noch keine Prüfungen – ergänze pruefe(...) an der Markierung")
    sys.exit(2)
print(f"{_anzahl - _fehler} von {_anzahl} Prüfungen bestanden")
sys.exit(1 if _fehler else 0)
'''

_JS_HELPER = '''"use strict";
const path = require("path");
let anzahl = 0;
let fehler = 0;

// pruefung: Funktion ohne Argumente, die true/false liefert. Ausnahmen zählen als Fehler.
function pruefe(regel, pruefung, info = "") {
  anzahl += 1;
  let ok = false;
  try {
    ok = typeof pruefung === "function" ? pruefung() : pruefung;
  } catch (e) {
    ok = false;
    info = `${e && e.name}: ${e && e.message}`;
  }
  if (ok) console.log(`OK    ${regel}`);
  else {
    fehler += 1;
    console.log(`FEHLT ${regel}` + (info ? ` – ${info}` : ""));
  }
}

// true, wenn funktion() eine Ausnahme wirft (optional: von der Klasse art)
function wirft(funktion, art) {
  try {
    funktion();
  } catch (e) {
    return art ? e instanceof art : true;
  }
  return false;
}

const gleich = (a, b) => JSON.stringify(a) === JSON.stringify(b);
'''

_JS_END = '''
if (anzahl === 0) {
  console.log("FEHLT noch keine Prüfungen – ergänze pruefe(...) an der Markierung");
  process.exit(2);
}
console.log(`${anzahl - fehler} von ${anzahl} Prüfungen bestanden`);
process.exit(fehler ? 1 : 0);
'''


FRAME_SIGN = {"py": "_anzahl = 0", "sql": "_anzahl = 0", "js": "let anzahl = 0;"}


def is_test_like(name: str) -> bool:
    """test_x.py, x_test.py, x.test.js, x.spec.js – Prüfdateien lädt das Gerüst nicht als Modul."""
    n = name.lower()
    return bool(re.match(r"^(test_|test\.)", n) or re.search(r"(_test|\.test|\.spec)\.[a-z]+$", n))


def keeps_frame(lang: str, content: str) -> bool:
    """Enthält ein neu geschriebenes Prüfskript noch das Gerüst (Prüfhilfe und Zähler)?"""
    return FRAME_SIGN[lang] in (content or "") and "def pruefe" in content if lang != "js" else \
        FRAME_SIGN["js"] in (content or "") and "function pruefe" in content


FRAME_REJECT = ("Not written: {name} is the ready-made self-test frame from AI Code Assistant and your content "
                "would remove it. Do not rewrite the file. Use edit_file on {name}: old_text = the line `{mark}`, "
                "new_text = your pruefe(...) checks.")


def _ident(stem: str) -> str | None:
    return stem if re.fullmatch(r"[A-Za-z_]\w*", stem) else None


_BLOCKING = {"serve_forever", "mainloop", "run", "run_forever", "run_until_complete", "input", "exec", "exec_",
             "listen", "start_polling", "run_polling", "sleep", "main", "serve"}


def runs_on_import(source: str) -> bool:
    """Startet die Datei beim bloßen Import ein Programm (Server, Fenster-Schleife, input(), main(), Endlosschleife)?
    Dann darf der Selbsttest sie nicht importieren – er würde bis zum Zeitlimit hängen."""
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return False

    def is_main_guard(node) -> bool:
        return isinstance(node, ast.If) and "__name__" in ast.dump(node.test) and "__main__" in ast.dump(node.test)

    def calls(node):
        for sub in ast.walk(node):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(sub, ast.Call):
                f = sub.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                yield name

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
            continue
        if is_main_guard(node):
            continue
        if isinstance(node, ast.While):
            return True
        if isinstance(node, (ast.Expr, ast.With, ast.Assign, ast.If, ast.Try, ast.For)):
            if any(n in _BLOCKING for n in calls(node)):
                return True
    return False


_PY_START = '''
import atexit
import subprocess
import tempfile
import time

_programme = []


def starte(datei, warten=2.0):
    """Startet eine Projektdatei als eigenes Programm im Hintergrund (z. B. einen Webserver) und beendet es am Ende
    wieder. Was es ausgibt (auch Fehlermeldungen beim Aufruf), steht am Schluss unter „Ausgabe von …“."""
    log = tempfile.TemporaryFile()
    proc = subprocess.Popen([sys.executable, str(HIER / datei)], cwd=str(HIER), stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL)
    _programme.append((datei, proc, log))
    time.sleep(warten)
    return proc


def _ende():
    for datei, proc, log in _programme:
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(5)
        except Exception:
            pass
        log.seek(0)
        text = log.read().decode("utf-8", "replace").strip()
        if text:
            print(f"--- Ausgabe von {datei} ---")
            print("\\n".join(text.splitlines()[-40:]))


atexit.register(_ende)
'''


def _py(root: Path, changed: list[str]) -> tuple[str, str]:
    mods, progs = [], []
    for rel in changed:
        p = Path(rel)
        if p.suffix == ".py" and len(p.parts) == 1 and _ident(p.stem) and not p.stem.startswith("_") \
                and not is_test_like(p.name):
            try:
                src = (Path(root) / p).read_text(encoding="utf-8", errors="replace")
            except OSError:
                src = ""
            (progs if runs_on_import(src) else mods).append(p.name if runs_on_import(src) else p.stem)
    imports = "\n".join(f"import {m}" for m in mods)
    starts = "\n".join(f"starte({f!r})" for f in progs)
    head = ("# Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht).\n" + _PY_HELPER
            + (_PY_START if progs else "")
            + ("\n# geänderte Module\n" + imports + "\n" if imports else "")
            + ("\n# startet beim Laden ein Programm – deshalb nicht importiert, sondern im Hintergrund gestartet\n"
               + starts + "\n" if starts else ""))
    note = (f"It already imports {', '.join(mods)}. " if mods else "" if progs else "Import the module(s) you changed. ")
    if progs:
        note += (f"{', '.join(progs)} starts a program as soon as it is loaded (e.g. a server), so it is NOT imported – "
                 f"the frame already starts it in the background with starte(...) and stops it at the end; its "
                 "output (including tracebacks) is printed at the end. Test it from outside, e.g. with "
                 "urllib.request against its address; catch urllib.error.HTTPError to check error answers. "
                 "Do not import it and do not add test helpers to it. ")
    return head + "\n" + MARK["py"] + "\n" + _PY_END, note


def _js(changed: list[str]) -> tuple[str, str]:
    reqs, names = [], []
    for rel in changed:
        p = Path(rel)
        if p.suffix in (".js", ".cjs") and len(p.parts) == 1:
            var = re.sub(r"\W", "_", p.stem) + "Modul"
            reqs.append(f'const {var} = require(path.join(__dirname, "{p.name}"));')
            names.append(f"{var} = require('./{p.name}')")
    head = ("// Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht).\n" + _JS_HELPER
            + ("\n// geänderte Module (genau so, wie ein Aufrufer sie lädt)\n" + "\n".join(reqs) + "\n" if reqs else ""))
    note = (f"It already loads {', '.join(names)} – use exactly what the task says the module exports, e.g. "
            "`const { Name } = ...Modul`. " if names else "Require the module(s) you changed. ")
    return head + "\n" + MARK["js"] + "\n" + _JS_END, note


_SQL_CHANGE = re.compile(r"\balter\s+table\b|\bupdate\s+[\w\"\[\]`.]+\s+set\b|\bdelete\s+from\b|\bdrop\s+(?:table|view)\b")
_SQL_TOUCHED = re.compile(r"\b(?:alter\s+table|update|delete\s+from|create\s+view|insert\s+into)\s+(?:if\s+not\s+exists\s+)?[\"\[`]?(\w+)")


def _sql(root: Path, changed: list[str]) -> tuple[str, str] | None:
    schema, data, scripts, queries = [], [], [], []
    texts = {}
    for p in sorted(root.glob("*.sql")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        texts[p.name] = t
        if _SQL_CHANGE.search(t):          # Änderungsskript (Migration): läuft nach Schema und Daten
            scripts.append(p.name)
        elif "create table" in t:
            schema.append(p.name)
        elif "insert into" in t:
            data.append(p.name)
        else:
            queries.append(p.name)
    changed_names = [Path(c).name for c in changed if c.endswith(".sql")]
    scripts.sort(key=lambda n: (n in changed_names, n))      # geänderte Skripte zuletzt
    q = [n for n in changed_names if n in queries] or queries
    touched = []
    for n in scripts:
        for t in _SQL_TOUCHED.findall(texts[n]):
            if t not in touched:
                touched.append(t)
    if not q and not scripts:
        return None
    load = ", ".join(repr(n) for n in schema + data)
    body = ("import sqlite3\n\n\ndef aufbauen(extra_sql=''):\n"
            "    \"\"\"Neue Datenbank im Speicher: Schema und Daten laden, dann extra_sql (z. B. zusätzliche\n"
            "    INSERTs für ungewöhnliche Fälle), dann die Änderungsskripte. Gibt die Verbindung zurück.\"\"\"\n"
            "    global _anzahl, _fehler\n    neu = sqlite3.connect(':memory:')\n"
            f"    for datei in [{load}]:\n"
            "        neu.executescript((HIER / datei).read_text(encoding='utf-8'))\n"
            "    if extra_sql:\n        neu.executescript(extra_sql)\n")
    if scripts:
        body += (f"    for datei in {scripts!r}:   # Änderungsskripte, in dieser Reihenfolge\n"
                 "        try:\n            neu.executescript((HIER / datei).read_text(encoding='utf-8'))\n"
                 "        except Exception as e:\n"
                 "            print(f'FEHLT {datei} läuft nicht – {type(e).__name__}: {e}')\n            _anzahl += 1\n            _fehler += 1\n")
    body += ("    return neu\n\n\ndb = aufbauen()\n\n\n"
             "def tabelle(name, grenze=30, verbindung=None):\n"
             "    \"\"\"Inhalt einer Tabelle oder Sicht: (Spaltennamen, Liste von Zeilen als Tupel).\"\"\"\n"
             "    cur = (verbindung or db).execute(f'SELECT * FROM {name} LIMIT {int(grenze)}')\n"
             "    return [d[0] for d in cur.description], [tuple(z) for z in cur.fetchall()]\n\n\n")
    for t in touched:
        body += (f"try:   # nach den Änderungsskripten\n    _sp, _ze = tabelle({t!r})\n"
                 f"    print({t + ':'!r}, _sp)\n    for _z in _ze:\n        print('  ', _z)\n"
                 "except Exception as _e:\n"
                 f"    print('FEHLT Tabelle {t} nicht lesbar –', type(_e).__name__, _e)\n    _fehler += 1\n")
    if q:
        body += (f"\n\ndef abfrage(datei={q[0]!r}):\n"
                 "    \"\"\"Führt die Abfrage aus der Datei aus: (Spaltennamen, Liste von Zeilen als Tupel).\"\"\"\n"
                 "    cur = db.execute((HIER / datei).read_text(encoding='utf-8'))\n"
                 "    if cur.description is None:\n"
                 "        raise ValueError(datei + ' liefert keine Zeilen (leer oder keine SELECT-Abfrage)')\n"
                 "    return [d[0] for d in cur.description], [tuple(z) for z in cur.fetchall()]\n\n\n"
                 "try:\n    spalten, zeilen = abfrage()\nexcept Exception as _e:\n"
                 "    print(f'FEHLT Abfrage läuft nicht – {type(_e).__name__}: {_e}')\n    spalten, zeilen = [], []\n    _fehler += 1\n"
                 "print('Spalten:', spalten)\nfor _z in zeilen[:30]:\n    print('Zeile:', _z)\n"
                 "# Hilfe: ein Wert nach Spaltenname, z. B. wert(zeilen[0], 'umsatz')\n"
                 "def wert(zeile, spalte):\n    return zeile[spalten.index(spalte)]\n\n")
    head = "# Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht).\n" + _PY_HELPER + "\n" + body
    note = f"It already loads {', '.join(schema + data) or 'the schema and data files'} into an in-memory SQLite database"
    if scripts:
        note += (f", runs the change script(s) {', '.join(scripts)} after them and prints "
                 f"{', '.join(touched) or 'the changed tables'} (`tabelle('name')` returns (columns, rows))")
    if q:
        note += (f", runs {q[0]} and prints all result rows. `spalten` holds the column names, `zeilen` the rows "
                 "as tuples, `wert(zeile, 'spalte')` reads one value")
    note += (". Work out the expected rows by hand from the data files. For unusual inputs the task names, build a "
             "second database with `aufbauen(\"INSERT INTO ... VALUES ...;\")` – the extra rows are inserted BEFORE "
             "the change scripts run – and check `tabelle('name', verbindung=that_db)`. ")
    return head + MARK["sql"] + "\n" + _PY_END, note


def scaffold(lang: str, root: Path, changed: list[str]) -> tuple[str, str, str] | None:
    """(Dateiname, Inhalt, Hinweis fürs Modell) oder None, wenn kein Gerüst passt."""
    changed = [c.replace("\\", "/") for c in changed]
    if lang == "py":
        text, note = _py(Path(root), changed)
    elif lang == "js":
        text, note = _js(changed)
    elif lang == "sql":
        res = _sql(Path(root), changed)
        if not res:
            return None
        text, note = res
    else:
        return None
    return NAME[lang], text, note


PROMPT = ("[This project has no tests, so your change is not verified yet. AI Code Assistant has created the "
          "self-test script {name} for you. {note}It has a helper pruefe(rule, check, info) – check is a condition "
          "or a function without arguments (lambda: ... / () => ...); exceptions count as failures – and "
          "wirft(function, exception) for expected errors. Use edit_file to replace the line `{mark}` with one or "
          "more pruefe(...) calls per rule of the task, with concrete values worked out by hand from the task text "
          "(never copied from your own code); include edge cases (empty input, boundaries, duplicates, invalid "
          "input, errors). Do not change the frame above the marker. Then run it with run_command `{cmd}`. If a "
          "check fails, fix the program code (only change an expectation if it contradicts the task) and run it "
          "again until everything passes. Do not delete the script – AI Code Assistant removes it afterwards.]")
