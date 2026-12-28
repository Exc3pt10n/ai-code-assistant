"""Gerüst für den Selbsttest (Sprint 5, nach Abnahme 7).

Im Abnahmelauf verbrauchte das Modell viele Schritte mit Fehlern im eigenen Prüfskript (Daten laden, Zeilen
entpacken, fetchall auf einer Liste …), bevor der Test den eigentlichen Fehler zeigen konnte. Die App schreibt
deshalb das Grundgerüst selbst: Laden, Ausführen, eine Prüfhilfe mit klarer Ausgabe. Das Modell ergänzt nur
noch die Prüfungen an der Markierung.

Ohne Prüfungen schlägt das Gerüst absichtlich fehl – ein leeres Skript darf nicht als bestanden gelten.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .project import braucht_visual_studio

MARK = {"py": "# >>> PRUEFUNGEN HIER <<<", "sql": "# >>> PRUEFUNGEN HIER <<<", "js": "// >>> PRUEFUNGEN HIER <<<",
        "cs": "// >>> PRUEFUNGEN HIER <<<", "php": "// >>> PRUEFUNGEN HIER <<<"}
NAME = {"py": "_selbsttest.py", "sql": "_selbsttest.py", "js": "_selbsttest.js",
        "cs": ".selbsttest/Selbsttest.cs", "php": "_selbsttest.php"}
CS_DIR = ".selbsttest"                     # verstecktes Hilfsprojekt: dotnet nimmt Ordner mit Punkt nicht in dein Projekt auf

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
// Fehler, die außerhalb einer Prüfung auftreten (z. B. ein Zeitgeber, der nach der Antwort noch feuert)
const spaeteFehler = [];
process.on("uncaughtException", (e) => spaeteFehler.push(e));

const offen = [];

function melde(regel, ok, info) {
  if (ok) console.log(`OK    ${regel}`);
  else {
    fehler += 1;
    console.log(`FEHLT ${regel}` + (info ? ` – ${info}` : ""));
  }
}

// pruefung: Funktion ohne Argumente, die true/false liefert – auch async. Ausnahmen zählen als Fehler.
function pruefe(regel, pruefung, info = "") {
  anzahl += 1;
  let ok = false;
  try {
    ok = typeof pruefung === "function" ? pruefung() : pruefung;
  } catch (e) {
    return melde(regel, false, `${e && e.name}: ${e && e.message}`);
  }
  if (ok && typeof ok.then === "function") {           // async: auf das Ergebnis warten, nicht das Promise zählen
    offen.push(Promise.resolve(ok).then((v) => melde(regel, v, info),
      (e) => melde(regel, false, `${e && e.name}: ${e && e.message}`)));
    return;
  }
  melde(regel, ok, info);
}

// Fehlt ein Paket, das das Programm erst zur Laufzeit hat (z. B. vom Framework), hier einen Ersatz eintragen –
// nie den Programmcode dafür ändern. Gilt nur für Pakete, die wirklich fehlen. neu("datei.js") lädt ein Modul frisch.
const Module = require("module");
const ersatzListe = {};
function ersatz(paket, wert) { ersatzListe[paket] = wert; }
function platzhalter(name) {
  const f = function () { return platzhalter(name); };
  return new Proxy(f, {
    get: (t, k) => (k === "prototype" ? {} : k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : platzhalter(name)),
    apply: () => platzhalter(name),
    construct: (t, a, neuTyp) => Object.create(neuTyp && neuTyp.prototype ? neuTyp.prototype : {}),
  });
}
const ladeOriginal = Module._load;
Module._load = function (anfrage, eltern, ...rest) {
  const paket = !anfrage.startsWith(".") && !path.isAbsolute(anfrage);
  // Manche Pakete beenden beim Laden das ganze Programm, wenn ihre Umgebung fehlt (gesehen 24.12.2026:
  // @iobroker/adapter-core ohne js-controller). Dann ebenfalls einen Platzhalter einsetzen.
  const beenden = process.exit;
  if (paket) process.exit = () => { throw Object.assign(new Error(`${anfrage} beendet das Programm`), { code: "BEENDET_BEIM_LADEN" }); };
  try {
    return ladeOriginal.call(this, anfrage, eltern, ...rest);
  } catch (e) {
    if (e && (e.code === "MODULE_NOT_FOUND" || e.code === "BEENDET_BEIM_LADEN") && paket) {
      if (!(anfrage in ersatzListe)) {
        console.log(`HINWEIS Paket "${anfrage}" ${e.code === "MODULE_NOT_FOUND" ? "fehlt hier" : "lässt sich hier nicht laden"} – Platzhalter eingesetzt (ersatz("${anfrage}", ...) für eigene Werte)`);
        ersatzListe[anfrage] = platzhalter(anfrage);
      }
      return ersatzListe[anfrage];
    }
    throw e;
  } finally {
    if (paket) process.exit = beenden;
  }
};
// Netzwerkcode echt prüfen statt die Bibliothek nachzubilden: kleiner Server nur auf diesem Rechner.
// antwort(text) liefert die Antwort (Text/Objekt) oder null; empfangen sammelt alle Anfragen.
// schliesse() wirkt erst am Ende, wenn alle Prüfungen fertig sind – ein zu frühes Schließen kann nichts kaputt machen.
const offeneServer = [];
let netzAktiv = 0;
function merkeServer(s) {
  offeneServer.push(s);
  return () => {};
}
async function udpServer(antwort) {
  const dgram = require("dgram");
  const s = dgram.createSocket("udp4");
  const empfangen = [];
  s.on("message", (m, r) => {
    netzAktiv = Date.now();
    const t = m.toString();
    empfangen.push(t);
    const a = antwort ? antwort(t) : null;
    if (a !== null && a !== undefined) s.send(typeof a === "string" ? a : JSON.stringify(a), r.port, r.address);
  });
  await new Promise((ok) => s.bind(0, "127.0.0.1", ok));
  return { host: "127.0.0.1", port: s.address().port, empfangen, schliesse: merkeServer(s) };
}
async function httpServer(antwort) {
  const http = require("http");
  const empfangen = [];
  const s = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      netzAktiv = Date.now();
      empfangen.push({ methode: req.method, pfad: req.url, body });
      const a = antwort ? antwort(req.method, req.url, body) : null;
      res.writeHead(a === null || a === undefined ? 404 : 200, { "Content-Type": "application/json" });
      res.end(a === null || a === undefined ? "" : typeof a === "string" ? a : JSON.stringify(a));
    });
  });
  await new Promise((ok) => s.listen(0, "127.0.0.1", ok));
  return { host: "127.0.0.1", port: s.address().port, url: `http://127.0.0.1:${s.address().port}`, empfangen,
           schliesse: merkeServer(s) };
}

function neu(datei) {
  const voll = require.resolve(path.join(__dirname, datei));
  delete require.cache[voll];
  return require(voll);
}

// true, wenn funktion() eine Ausnahme wirft (optional: von der Klasse art).
// Bei async-Funktionen kommt ein Promise zurück, das pruefe(...) abwartet.
function wirft(funktion, art) {
  // art: Fehlerklasse (RangeError) oder ihr Name als Text ("RangeError")
  const passt = (e) => !art ? true : typeof art === "function" ? e instanceof art
    : !!e && (e.name === String(art) || (e.constructor && e.constructor.name === String(art)));
  let r;
  try {
    r = funktion();
  } catch (e) {
    return passt(e);
  }
  if (r && typeof r.then === "function") {
    return Promise.resolve(r).then(() => false, (e) => passt(e));
  }
  return false;
}

const gleich = (a, b) => JSON.stringify(a) === JSON.stringify(b);
'''

# Die Prüfungen stehen in einer async-Funktion: „await“ geht dort direkt (gesehen 18.12.2026: Top-Level-await
# mit require → ERR_AMBIGUOUS_MODULE_SYNTAX, acht Prüfläufe verloren)
_JS_START = '''
// Prüfungen (async-Funktion – await geht hier direkt)
const haupt = (async () => {
'''

_JS_END = '''})();

// Ende: auch auf async-Prüfungen warten (höchstens 10 s), dann Ergebnis melden
(async () => {
  try {
    await haupt;
  } catch (e) {
    anzahl += 1;
    melde("Prüfskript lief durch", false, `${e && e.name}: ${e && e.message}`);
  }
  const start = Date.now();
  let zuletzt = "";
  while ((zuletzt !== `${anzahl}/${offen.length}` || Date.now() - netzAktiv < 300) && Date.now() - start < 10000) {
    zuletzt = `${anzahl}/${offen.length}`;
    await Promise.allSettled(offen);
    await new Promise((r) => setTimeout(r, offeneServer.length ? 200 : 50));
  }
  for (const s of offeneServer) { try { s.close(); } catch (e) {} }
  // Noch laufende Zeitgeber des Programms abwarten (höchstens 6 s): ein vergessenes clearTimeout fällt sonst
  // erst im Betrieb auf
  const nachlauf = Date.now();
  while (typeof process.getActiveResourcesInfo === "function" && Date.now() - nachlauf < 6000
         && process.getActiveResourcesInfo().includes("Timeout")) {
    await new Promise((r) => setTimeout(r, 100));
  }
  for (const e of spaeteFehler) {
    anzahl += 1;
    melde("Kein Fehler nach den Prüfungen", false, `${e && e.name}: ${e && e.message} – tritt außerhalb einer `
          + "Prüfung auf, z. B. ein Zeitgeber ohne clearTimeout oder ein Socket, der zweimal geschlossen wird");
  }
  if (anzahl === 0) {
    console.log("FEHLT noch keine Prüfungen – ergänze pruefe(...) an der Markierung");
    process.exit(2);
  }
  console.log(`${anzahl - fehler} von ${anzahl} Prüfungen bestanden`);
  process.exit(fehler ? 1 : 0);
})();
'''


FRAME_SIGN = {"py": "_anzahl = 0", "sql": "_anzahl = 0", "js": "let anzahl = 0;", "cs": "int anzahl = 0;",
              "php": "$GLOBALS['anzahl'] = 0;"}
_HELPER_SIGN = {"py": "def pruefe", "sql": "def pruefe", "js": "function pruefe", "cs": "void pruefe(",
                "php": "function pruefe("}


def is_test_like(name: str) -> bool:
    """test_x.py, x_test.py, x.test.js, x.spec.js – Prüfdateien lädt das Gerüst nicht als Modul."""
    n = name.lower()
    return bool(re.match(r"^(test_|test\.)", n) or re.search(r"(_test|\.test|\.spec)\.[a-z]+$", n))


def keeps_frame(lang: str, content: str) -> bool:
    """Enthält ein neu geschriebenes Prüfskript noch das Gerüst (Prüfhilfe und Zähler)?"""
    content = content or ""
    return FRAME_SIGN[lang] in content and _HELPER_SIGN[lang] in content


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
    except (SyntaxError, ValueError, RecursionError, MemoryError):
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
    mods, progs, lines, shown = [], [], [], []
    for rel in changed:
        p = Path(rel)
        if p.suffix != ".py" or not all(_ident(x) for x in (*p.parts[:-1], p.stem)) or p.stem.startswith("_") \
                or is_test_like(p.name) or any(x.startswith((".", "_")) for x in p.parts[:-1]):
            continue
        try:
            src = (Path(root) / p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            src = ""
        if runs_on_import(src):
            if len(p.parts) == 1:
                progs.append(p.name)
            continue
        if len(p.parts) == 1:
            mods.append(p.stem)
            lines.append(f"import {p.stem}")
            shown.append(p.stem)
        else:
            # Datei in einem Paket (gesehen 18.12.2026, C3: src/preise.py) – so, wie das Projekt sie importiert
            alias = p.stem if p.stem not in mods else "_".join((*p.parts[:-1], p.stem))
            mods.append(alias)
            lines.append(f"import {'.'.join((*p.parts[:-1], p.stem))} as {alias}")
            shown.append(f"{alias} (= {p.as_posix()})")
    imports = "\n".join(lines)
    starts = "\n".join(f"starte({f!r})" for f in progs)
    head = ("# Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht).\n" + _PY_HELPER
            + (_PY_START if progs else "")
            + ("\n# geänderte Module\n" + imports + "\n" if imports else "")
            + ("\n# startet beim Laden ein Programm – deshalb nicht importiert, sondern im Hintergrund gestartet\n"
               + starts + "\n" if starts else ""))
    note = (f"It already imports {', '.join(shown)} – use these names, e.g. {mods[0]}.function(...). " if mods
            else "" if progs else "Import the module(s) you changed. ")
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
    note += ("For network code use the helpers `const srv = await udpServer((text) => reply)` or "
             "`await httpServer((method, path, body) => reply)` inside an async function: a real server on 127.0.0.1 "
             "(srv.host, srv.port, srv.empfangen = received requests); the frame closes the servers itself after all "
             "checks. Give the code that host and port. Never fake dgram/net/http. "
             "The checks go at the marker, which is already inside an async function: `await` works there directly. "
             "pruefe() accepts async functions, and wirft() also works with async functions "
             "(`pruefe(\"Fehler\", () => wirft(() => obj.methode(x)))`). A package the program only gets at runtime "
             "(framework, config) is replaced by a placeholder automatically; for real values call "
             "ersatz(\"name\", {...}) and then neu(\"file.js\"). Never change program code just so the self-test "
             "can load it. ")
    return head + _JS_START + MARK["js"] + "\n" + _JS_END, note


_SQL_CHANGE = re.compile(r"\balter\s+table\b|\bupdate\s+[\w\"\[\]`.]+\s+set\b|\bdelete\s+from\b|\bdrop\s+(?:table|view)\b")
_SQL_TOUCHED = re.compile(r"\b(?:alter\s+table|update|delete\s+from|create\s+view|insert\s+into)\s+(?:if\s+not\s+exists\s+)?"
                          r"(?:[\"\[`]?\w+[\"\]`]?\.)?[\"\[`]?(\w+)")   # „dbo.Kunden“, „[dbo].[Kunden]“ → Kunden


def _drinnen(root: Path, p: Path) -> bool:
    """Liegt die Datei wirklich im Projekt? Eine Verknüpfung nach draußen zählt nicht."""
    try:
        return p.resolve().is_relative_to(Path(root).resolve())
    except (OSError, RuntimeError):
        return False


def _sql_classify(root: Path, changed: list[str]):
    """SQL-Dateien im Projektordner sortieren: (Schema, Daten, Änderungsskripte, Abfragen, Texte klein)."""
    schema, data, scripts, queries = [], [], [], []
    texts = {}
    for p in sorted(root.glob("*.sql")):
        if not _drinnen(root, p):
            continue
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
    return schema, data, scripts, queries, texts, changed_names


# Nur die Testdatenbank im Speicher: SQL-Dateien dürfen keine anderen Dateien öffnen oder anlegen (ATTACH, VACUUM INTO),
# keine Erweiterungen laden und nichts für das ganze Programm umstellen. Steht wörtlich auch im Selbsttest-Gerüst.
SPERRE_PY = '''
def _nur_speicher(conn):
    """SQL bleibt in der Testdatenbank: kein ATTACH, kein VACUUM INTO, keine Erweiterungen."""
    pragmas = set("""foreign_keys defer_foreign_keys foreign_key_check foreign_key_list table_info table_xinfo table_list
        index_list index_info index_xinfo integrity_check quick_check encoding user_version application_id journal_mode
        synchronous cache_size page_size page_count auto_vacuum temp_store case_sensitive_like recursive_triggers
        ignore_check_constraints database_list collation_list function_list compile_options data_version optimize
        automatic_index busy_timeout locking_mode secure_delete legacy_alter_table""".split())

    def darf(aktion, a, b, _db, _trigger):
        if aktion == 24 and a != "" or aktion == 25:                     # ATTACH ("" = plain VACUUM), DETACH
            return 1
        if aktion == 31 and str(b).lower() in ("load_extension", "fts3_tokenizer"):
            return 1
        if aktion == 19 and str(a).lower() not in pragmas:                # andere PRAGMAs bleiben ohne Wirkung
            return 2
        return 0
    conn.set_authorizer(darf)
'''
_sperre_ns: dict = {}
exec(SPERRE_PY, _sperre_ns)                          # noqa: S102 – fester Text aus diesem Modul
nur_speicher = _sperre_ns["_nur_speicher"]


def _exec_sql(db, text: str, dialect: str | None, skipped: list[str]):
    """SQL ausführen – bei anderen Dialekten erst nach SQLite übersetzt (angenähert, Sprint 13 S1). Gibt den Cursor
    der letzten Anweisung zurück."""
    if not dialect or dialect == "sqlite":
        return db.executescript(text)
    from . import sqldialekt
    stmts, skip = sqldialekt.to_sqlite(text, dialect)
    skipped += skip
    cur = None
    for st in stmts:
        cur = db.execute(st)
    return cur


def sql_probe(root: Path, rel: str, budget_s: float = 3.0, dialect: str | None = None) -> str | None:
    """SQLite-Projekt: Schema, Daten und Änderungsskripte im Speicher ausführen und das ECHTE Ergebnis zeigen
    (Fehler, betroffene Tabellen, Ergebnis der geänderten Abfrage). Für Modelle, die eine SQL-Datei immer wieder
    umschreiben, ohne sie je auszuführen – SQL-Dateien hat kein Befehl „ausgeführt“. None, wenn nicht passend."""
    import sqlite3
    root = Path(root)
    if not rel.lower().endswith(".sql") or "/" in rel.replace("\\", "/"):
        return None
    schema, data, scripts, queries, texts, changed_names = _sql_classify(root, [rel])
    if not (schema or data):
        return None
    out: list[str] = []
    skipped: list[str] = []
    db = sqlite3.connect(":memory:")
    nur_speicher(db)
    if dialect and dialect != "sqlite":
        from . import sqldialekt
        sqldialekt.register_compat(db)
    deadline = time.monotonic() + budget_s
    db.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)   # Endlosschleife abbrechen
    try:
        for name in schema + data:
            try:
                _exec_sql(db, (root / name).read_text(encoding="utf-8", errors="replace"), dialect, skipped)
            except sqlite3.Error as e:
                return f"{name} (unchanged base file) fails: {e}{_sqlite_hint(str(e))}"
        touched = []
        for name in scripts:
            try:
                _exec_sql(db, (root / name).read_text(encoding="utf-8", errors="replace"), dialect, skipped)
                out.append(f"{name}: ran without error.")
            except sqlite3.Error as e:
                why = (f"stopped after {budget_s:g} s – endless loop?" if str(e) == "interrupted"
                       else f"{type(e).__name__}: {e}")
                out.append(f"{name}: ERROR – {why}{_sqlite_hint(str(e))}")
            for t in _SQL_TOUCHED.findall(texts[name]):
                if t not in touched:
                    touched.append(t)
        for t in touched[:4]:
            try:
                cur = db.execute(f"SELECT * FROM {t} LIMIT 12")
                out.append(f"{t} now: columns {[d[0] for d in cur.description]}")
                out += [f"  {tuple(z)}" for z in cur.fetchall()]
            except sqlite3.Error as e:
                out.append(f"{t}: cannot be read – {e}")
        if rel in queries or Path(rel).name in queries:
            try:
                q = (root / rel).read_text(encoding="utf-8", errors="replace")
                cur = db.execute(q) if not dialect or dialect == "sqlite" else _exec_sql(db, q, dialect, skipped)
                if cur is not None and cur.description:
                    out.append(f"{rel} returns columns {[d[0] for d in cur.description]}")
                    out += [f"  {tuple(z)}" for z in cur.fetchmany(12)]
            except sqlite3.Error as e:
                out.append(f"{rel}: ERROR – " + (f"stopped after {budget_s:g} s – endless loop?"
                           if str(e) == "interrupted" else f"{type(e).__name__}: {e}{_sqlite_hint(str(e))}"))
    finally:
        db.close()
    if out and dialect and dialect != "sqlite":
        from . import sqldialekt
        out.insert(0, f"(approximated: {sqldialekt.NAMES.get(dialect, dialect)} translated to SQLite – types, "
                      "rounding and date arithmetic can differ in details; the real database decides)")
        out += [f"not run here: {x}" for x in skipped[:6]]
    return "\n".join(out)[:2500] if out else None


# Funktionen anderer Datenbanken, die SQLite nicht kennt – mit dem üblichen SQLite-Ersatz
_SQLITE_ALT = {
    "reverse": "SQLite has no REVERSE. Last word of s: substr(s, length(rtrim(s, replace(s, ' ', ''))) + 1); "
               "everything before it: rtrim(rtrim(s, replace(s, ' ', ''))). Or use a recursive CTE.",
    "left": "SQLite has no LEFT: use substr(s, 1, n).",
    "right": "SQLite has no RIGHT: use substr(s, -n).",
    "len": "SQLite has no LEN: use length(s).",
    "charindex": "SQLite has no CHARINDEX: use instr(s, sub) (note the swapped arguments).",
    "locate": "SQLite has no LOCATE: use instr(s, sub).",
    "position": "SQLite has no POSITION: use instr(s, sub).",
    "split_part": "SQLite has no SPLIT_PART: combine instr() and substr().",
    "substring_index": "SQLite has no SUBSTRING_INDEX: combine instr() and substr().",
    "isnull": "SQLite has no ISNULL(a, b): use ifnull(a, b) or coalesce(a, b).",
    "nvl": "SQLite has no NVL: use ifnull(a, b) or coalesce(a, b).",
    "getdate": "SQLite has no GETDATE: use datetime('now').",
    "now": "SQLite has no NOW(): use datetime('now').",
    "dateadd": "SQLite has no DATEADD: use date(d, '+3 days') or datetime(d, '+1 month').",
    "datediff": "SQLite has no DATEDIFF: use julianday(a) - julianday(b).",
    "to_char": "SQLite has no TO_CHAR: use strftime(format, d).",
}
_NO_FUNC = re.compile(r"no such function: (\w+)", re.I)


def _sqlite_hint(msg: str) -> str:
    if re.search(r"not authorized|authorization denied", msg):
        return ("\n  Hint: this check runs in a database in memory only. ATTACH, DETACH, VACUUM INTO and extensions are blocked "
                "here – not necessarily an error in your SQL. Do not try to work around it.")
    m = _NO_FUNC.search(msg)
    alt = _SQLITE_ALT.get(m.group(1).lower()) if m else None
    return f"\n  Hint: {alt}" if alt else ""


SQL_COPY = ".selbsttest_sql"      # übersetzte Kopien (T-SQL & Co. → SQLite) für den SQL-Selbsttest, Sprint 13 S1


def sql_dialect(root: Path) -> str | None:
    from . import sqldialekt
    return sqldialekt.project_dialect(root, [p.name for p in Path(root).glob("*.sql")])


def sql_translate_copies(root: Path) -> str | None:
    """Bei T-SQL, MySQL, PostgreSQL, Oracle: alle SQL-Dateien des Projektordners nach SQLite übersetzt in den
    versteckten Ordner SQL_COPY legen (vor jedem Selbsttest neu). Gibt den Dialekt zurück, None bei SQLite."""
    from . import sqldialekt
    root = Path(root)
    d = sql_dialect(root)
    if d in (None, "sqlite") or not sqldialekt.runnable(d):
        return None
    out = root / SQL_COPY
    if not _drinnen(root, out):
        return None
    out.mkdir(exist_ok=True)
    for f in root.glob("*.sql"):
        if not _drinnen(root, f) or not _drinnen(root, out / f.name):
            continue
        stmts, skipped = sqldialekt.to_sqlite(f.read_text(encoding="utf-8", errors="replace"), d)
        head = "".join(f"-- hier nicht ausführbar: {x}\n" for x in skipped)
        (out / f.name).write_text(head + "".join(st + ";\n" for st in stmts), encoding="utf-8")
    return d


def _sql(root: Path, changed: list[str]) -> tuple[str, str] | None:
    from . import sqldialekt
    dialect = sql_dialect(root)
    if not sqldialekt.runnable(dialect):
        return None
    approx = dialect not in (None, "sqlite")
    schema, data, scripts, queries, texts, changed_names = _sql_classify(root, changed)
    q = [n for n in changed_names if n in queries] or queries
    touched = []
    for n in scripts:
        for t in _SQL_TOUCHED.findall(texts[n]):
            if t not in touched:
                touched.append(t)
    if not q and not scripts:
        return None
    load = ", ".join(repr(n) for n in schema + data)
    body = "import sqlite3\n\n" + SPERRE_PY + "\n"
    if approx:
        body += (f"# {sqldialekt.NAMES.get(dialect, dialect)}: AI Code Assistant übersetzt die SQL-Dateien vor jedem Lauf "
                 f"nach SQLite ({SQL_COPY}/) – angenähert,\n# Datentypen, Rundung und Datumsrechnung können "
                 "abweichen. Ablaufsteuerung (IF, DECLARE, Prozeduren) läuft hier nicht.\n"
                 f"QUELLE = HIER / {SQL_COPY!r}\n" + sqldialekt.COMPAT_PY + "\n")
    else:
        body += "QUELLE = HIER\n"
    body += ("\ndef aufbauen(extra_sql=''):\n"
            "    \"\"\"Neue Datenbank im Speicher: Schema UND alle vorhandenen Daten laden, dann extra_sql (z. B.\n"
            "    zusätzliche INSERTs für ungewöhnliche Fälle), dann die Änderungsskripte. Gibt die Verbindung zurück.\n"
            "    Achtung: Die Zeilen aus den Daten-Dateien sind immer mit dabei – Erwartungen für extra_sql müssen sie\n"
            "    einrechnen (oder nur die eigenen Zeilen herausfiltern).\"\"\"\n"
            "    global _anzahl, _fehler\n    neu = sqlite3.connect(':memory:')\n    _nur_speicher(neu)\n"
            + ("    _kompat(neu)\n" if approx else "") +
            f"    for datei in [{load}]:\n"
            "        neu.executescript((QUELLE / datei).read_text(encoding='utf-8'))\n"
            "    if extra_sql:\n        neu.executescript(extra_sql)\n")
    if scripts:
        body += (f"    for datei in {scripts!r}:   # Änderungsskripte, in dieser Reihenfolge\n"
                 "        try:\n            neu.executescript((QUELLE / datei).read_text(encoding='utf-8'))\n"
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
                 "    sql = [s for s in (QUELLE / datei).read_text(encoding='utf-8').split(';\\n') if s.strip()\n"
                 "           and not s.lstrip().startswith('-- hier nicht')]\n"
                 "    for s in sql[:-1]:\n        db.execute(s)\n"
                 "    cur = db.execute(sql[-1] if sql else 'SELECT 1 WHERE 0')\n"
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
    if approx:
        note = (f"Your SQL is {sqldialekt.NAMES.get(dialect, dialect)}; AI Code Assistant translates it to SQLite before "
                "every run (approximation – keep writing your dialect, do not rewrite it as SQLite). " + note)
    if scripts:
        note += (f", runs the change script(s) {', '.join(scripts)} after them and prints "
                 f"{', '.join(touched) or 'the changed tables'} (`tabelle('name')` returns (columns, rows))")
    if q:
        note += (f", runs {q[0]} and prints all result rows. `spalten` holds the column names, `zeilen` the rows "
                 "as tuples, `wert(zeile, 'spalte')` reads one value")
    note += (". Work out the expected rows by hand from the data files. For unusual inputs the task names, build a "
             "second database with `aufbauen(\"INSERT INTO ... VALUES ...;\")` – the extra rows are ADDED to all rows "
             "from the data files (those are always there, include them in the expected result) and inserted BEFORE "
             "the change scripts run – and check `tabelle('name', verbindung=that_db)`. ")
    return head + MARK["sql"] + "\n" + _PY_END, note


# ---------------------------------------------------------------- C# (Sprint 9, C1)

_CS_HELPER = '''// Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht, samt Ordner .selbsttest).
using System;
using System.Collections.Generic;
using System.Linq;
{usings}
Console.OutputEncoding = System.Text.Encoding.UTF8;
int anzahl = 0;
int fehler = 0;

// pruefung: Funktion ohne Argumente, die true/false liefert: () => ... Ausnahmen zählen als Fehler.
void pruefe(string regel, Func<bool> pruefung, string info = "")
{{
    anzahl++;
    bool ok;
    try {{ ok = pruefung(); }}
    catch (Exception e) {{ ok = false; info = e.GetType().Name + ": " + e.Message; }}
    if (ok) Console.WriteLine("OK    " + regel);
    else {{ fehler++; Console.WriteLine("FEHLT " + regel + (info != "" ? " – " + info : "")); }}
}}

// true, wenn funktion() eine Ausnahme vom Typ T wirft: wirft<ArgumentException>(() => ...)
bool wirft<T>(Action funktion) where T : Exception
{{
    try {{ funktion(); }}
    catch (T) {{ return true; }}
    catch (Exception) {{ return false; }}
    return false;
}}

// Inhalt zweier Folgen gleich (Listen, Arrays)
bool gleich<T>(IEnumerable<T> a, IEnumerable<T> b) => a.SequenceEqual(b);

'''

_CS_END = '''
if (anzahl == 0)
{
    Console.WriteLine("FEHLT noch keine Prüfungen – ergänze pruefe(...) an der Markierung");
    return 2;
}
Console.WriteLine($"{anzahl - fehler} von {anzahl} Prüfungen bestanden");
return fehler > 0 ? 1 : 0;
'''

_CS_NS = re.compile(r"^\s*namespace\s+([\w.]+)", re.MULTILINE)


def _cs_project(root: Path, rel: str) -> Path | None:
    """Nächste SDK-Projektdatei (.csproj) über einer geänderten Datei – innerhalb des Projektordners."""
    d = (root / rel).parent
    while True:
        if CS_DIR in d.parts:
            return None
        found = sorted(d.glob("*.csproj"))
        if found:
            return found[0]
        if d == root or root not in d.parents:
            return None
        d = d.parent


def nur_visual_studio(root: Path, changed: list[str]) -> bool:
    """Gehören alle geänderten C#-Dateien zu Projekten, die `dotnet` nicht bauen kann? Ein Selbsttest mit `dotnet run` liefe dort nie."""
    projekte = [_cs_project(root, rel) for rel in changed if rel.lower().endswith(".cs")]
    return bool(projekte) and all(p and braucht_visual_studio(_text(p)) for p in projekte)


def _text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _cs_framework(csproj_text: str) -> str | None:
    m = re.search(r"<TargetFrameworks?>\s*([^<;]+)", csproj_text)
    return m.group(1).strip() if m else None


def _cs(root: Path, changed: list[str]) -> tuple[str, str, dict[str, str]] | None:
    projects, namespaces = [], []
    for rel in changed:
        if not rel.endswith(".cs") or rel.startswith(CS_DIR + "/"):
            continue
        proj = _cs_project(root, rel)
        if proj and proj not in projects:
            projects.append(proj)
        try:
            src = (root / rel).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for ns in _CS_NS.findall(src):
            if ns not in namespaces:
                namespaces.append(ns)
    if not projects:
        return None
    proj = projects[0]
    try:
        ptext = proj.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    fw = _cs_framework(ptext)
    if "Microsoft.NET.Sdk" not in ptext or not fw:
        return None                       # alte Projektdateien (ohne SDK) lassen sich so nicht referenzieren
    ref = Path(*([".."] + list(proj.relative_to(root).parts))).as_posix()
    csproj = ('<Project Sdk="Microsoft.NET.Sdk">\n  <!-- Selbsttest von AI Code Assistant, wird danach gelöscht -->\n'
              f"  <PropertyGroup>\n    <OutputType>Exe</OutputType>\n    <TargetFramework>{fw}</TargetFramework>\n"
              "    <ImplicitUsings>enable</ImplicitUsings>\n    <Nullable>disable</Nullable>\n"
              "    <IsPackable>false</IsPackable>\n    <NoWarn>$(NoWarn);CS8321;CS0168</NoWarn>\n  </PropertyGroup>\n"
              f'  <ItemGroup>\n    <ProjectReference Include="{ref}" />\n  </ItemGroup>\n</Project>\n')
    usings = "\n".join(f"using {ns};" for ns in namespaces)
    text = _CS_HELPER.format(usings=usings) + MARK["cs"] + "\n" + _CS_END
    note = (f"It is a small extra project in the hidden folder {CS_DIR} that references {proj.name} – your project "
            "itself stays unchanged" + (f"; it already has `using {', '.join(namespaces)};`" if namespaces else "")
            + ". Only public types and members are reachable. Write checks as top-level statements, e.g. "
            "`pruefe(\"Regel 1\", () => Rechner.Plus(2, 3) == 5);`, expected errors as "
            "`pruefe(\"Fehler\", () => wirft<ArgumentException>(() => Rechner.Teilen(1, 0)));`, sequences with "
            "`gleich(a, b)`. ")
    return text, note, {f"{CS_DIR}/Selbsttest.csproj": csproj}


# ---------------------------------------------------------------- PHP (Sprint 9, C2)

_PHP_HELPER = '''<?php
// Selbsttest – Gerüst von AI Code Assistant (wird nach dem Auftrag gelöscht).
$GLOBALS['anzahl'] = 0;
$GLOBALS['fehler'] = 0;
// Warnungen und Hinweise (z. B. undefinierte Variable) zählen als Fehler der Prüfung
set_error_handler(function ($nr, $text, $datei, $zeile) {
    throw new ErrorException($text . ' in ' . basename($datei) . ':' . $zeile, 0, $nr, $datei, $zeile);
});

// $pruefung: Bedingung oder Funktion ohne Argumente (fn() => ...). Ausnahmen zählen als Fehler.
function pruefe($regel, $pruefung, $info = '')
{
    $GLOBALS['anzahl']++;
    try {
        $ok = is_callable($pruefung) && !is_string($pruefung) ? $pruefung() : $pruefung;
    } catch (Throwable $e) {
        $ok = false;
        $info = get_class($e) . ': ' . $e->getMessage();
    }
    if ($ok) {
        echo "OK    $regel\n";
    } else {
        $GLOBALS['fehler']++;
        echo "FEHLT $regel" . ($info !== '' ? " – $info" : '') . "\n";
    }
}

// true, wenn $funktion() eine Ausnahme der Klasse $art wirft
function wirft(callable $funktion, $art = 'Throwable')
{
    try {
        $funktion();
    } catch (Throwable $e) {
        return $e instanceof $art;
    }
    return false;
}

function gleich($a, $b)
{
    return $a == $b;
}
'''

_PHP_SERVER = '''
// Seiten laufen über den eingebauten PHP-Webserver (wird am Ende beendet)
$_sock = stream_socket_server('tcp://127.0.0.1:0');
$GLOBALS['adresse'] = 'http://' . stream_socket_get_name($_sock, false);
fclose($_sock);
$_server = proc_open([PHP_BINARY, '-S', substr($GLOBALS['adresse'], 7), '-t', __DIR__],
    [0 => ['pipe', 'r'], 1 => ['file', sys_get_temp_dir() . '/selbsttest_php.log', 'w'],
     2 => ['file', sys_get_temp_dir() . '/selbsttest_php.log', 'a']], $_rohre);
register_shutdown_function(function () use ($_server) {
    proc_terminate($_server);
    $log = @file_get_contents(sys_get_temp_dir() . '/selbsttest_php.log');
    if (trim((string) $log) !== '') {
        echo "--- Ausgabe des PHP-Servers ---\n" . implode("\n", array_slice(explode("\n", trim($log)), -40)) . "\n";
    }
});
usleep(700000);

// Seite abrufen: [Status, Inhalt]. $post: Formularfelder für einen POST-Aufruf
function abrufen($pfad, $post = null)
{
    $optionen = ['http' => ['ignore_errors' => true, 'timeout' => 10]];
    if ($post !== null) {
        $optionen['http'] += ['method' => 'POST', 'header' => 'Content-Type: application/x-www-form-urlencoded',
                              'content' => http_build_query($post)];
    }
    $inhalt = @file_get_contents($GLOBALS['adresse'] . '/' . ltrim($pfad, '/'), false,
                                 stream_context_create($optionen));
    $status = 0;
    foreach ($http_response_header ?? [] as $zeile) {
        if (preg_match('#^HTTP/\\S+\\s+(\\d+)#', $zeile, $m)) {
            $status = (int) $m[1];
        }
    }
    return [$status, (string) $inhalt];
}
'''

_PHP_END = '''
if ($GLOBALS['anzahl'] === 0) {
    echo "FEHLT noch keine Prüfungen – ergänze pruefe(...) an der Markierung\n";
    exit(2);
}
echo ($GLOBALS['anzahl'] - $GLOBALS['fehler']) . " von {$GLOBALS['anzahl']} Prüfungen bestanden\n";
exit($GLOBALS['fehler'] ? 1 : 0);
'''

_PHP_DECL = re.compile(r"^(?:namespace|use|require|require_once|include|include_once|function|class|interface|trait|"
                       r"enum|abstract|final|readonly|declare|const|define\s*\(|#\[|\?>|<\?php|\}|\{|$)",
                       re.IGNORECASE)


def _php_strip(src: str) -> str:
    """Kommentare und Zeichenketten grob entfernen (für die Klammerzählung)."""
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"(?m)(//|#(?!\[)).*$", "", src)
    src = re.sub(r"'(?:\\.|[^'\\])*'", "''", src)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', src)


def php_is_page(source: str) -> bool:
    """Führt die Datei beim Laden etwas aus (HTML ausgeben, Anfrage verarbeiten), statt nur Funktionen und Klassen
    zu deklarieren? Dann lädt das Gerüst sie nicht, sondern ruft sie über den PHP-Webserver auf."""
    if "<?php" not in source and "<?=" not in source:
        return bool(source.strip())
    pre, _, _ = source.partition("<?php")
    if pre.strip() or "?>" in source.split("<?php", 1)[-1].rstrip()[:-2] or "<?=" in source:
        return True                                  # HTML um den PHP-Teil
    depth = 0
    for line in _php_strip(source.split("<?php", 1)[-1]).splitlines():
        t = line.strip()
        if depth == 0 and t and not _PHP_DECL.match(t):
            return True
        depth += t.count("{") - t.count("}")
    return False


# „defined( 'ABSPATH' ) || exit;“ und „if (!defined('X')) { exit; }“: Datei läuft nur innerhalb eines Rahmenwerks
_PHP_SPERRE = re.compile(r"""(?m)^\s*(?:if\s*\(\s*!\s*)?\\?defined\s*\(\s*['"](\w+)['"]\s*\)\s*"""
                         r"""(?:\|\||\bor\b|\))\s*\{?\s*(?:exit|die|return)\b""", re.I)


def nur_im_rahmen(root: Path, changed: list[str]) -> bool:
    """Laufen alle geänderten PHP-Dateien nur innerhalb eines Rahmenwerks wie WordPress?"""
    php = [r for r in changed if r.endswith(".php") and not is_test_like(Path(r).name) and "selbsttest" not in r.lower()]
    try:
        return bool(php) and all(_PHP_SPERRE.search((root / r).read_text(encoding="utf-8-sig", errors="replace")) for r in php)
    except OSError:
        return False


def _php(root: Path, changed: list[str]) -> tuple[str, str]:
    libs, pages, gesperrt, konstanten = [], [], [], []
    for rel in changed:
        if not rel.endswith(".php") or is_test_like(Path(rel).name) or "selbsttest" in rel.lower():
            continue
        try:
            src = (root / rel).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        sperre = _PHP_SPERRE.findall(src)
        if sperre:
            gesperrt.append(rel)
            konstanten += [k for k in sperre if k not in konstanten]
        else:
            (pages if php_is_page(src) else libs).append(rel)
    head = _PHP_HELPER
    if konstanten:
        head += "\n// ohne diese Konstanten beenden sich die geänderten Dateien sofort\n" + "".join(
            f"define('{k}', __DIR__ . '/');\n" for k in konstanten)
    if (root / "vendor" / "autoload.php").exists():
        head += "\nrequire_once __DIR__ . '/vendor/autoload.php';\n"
    if libs:
        head += "\n// geänderte Dateien\n" + "".join(f"require_once __DIR__ . '/{r}';\n" for r in libs)
    if pages:
        head += _PHP_SERVER
    note = (f"It already loads {', '.join(libs)}. " if libs else "Load the file(s) you changed with require_once. "
            if not pages and not gesperrt else "")
    if gesperrt:
        note += (f"{', '.join(gesperrt)} only run inside a framework (e.g. WordPress), so they are NOT loaded yet; the "
                 f"frame already defines {', '.join(konstanten)}. Below the marker, define small stand-ins for the "
                 "framework functions and classes they use, then load them with require_once (parent classes first). "
                 "No web page is needed. Stand-ins only repeat what you assume about the framework, so write them "
                 "exactly like the original: apply_filters passes on the RETURN VALUE of every callback, and "
                 "functions that look up a name return nothing for unknown names. ")
    if pages:
        note += (f"{', '.join(pages)} output a page when loaded, so they are NOT loaded – the frame runs them on "
                 "PHP's built-in web server: `[$status, $inhalt] = abrufen('seite.php?x=1')` (or "
                 "`abrufen('seite.php', ['feld' => 'wert'])` for a form POST). The server output is printed at "
                 "the end. ")
    note += ("Write checks like `pruefe('Regel 1', fn() => summe([1, 2]) === 3);` and expected errors as "
             "`pruefe('Fehler', fn() => wirft(fn() => teile(1, 0), InvalidArgumentException::class));`. ")
    return head + "\n" + MARK["php"] + "\n" + _PHP_END, note


def extra_files(lang: str, root: Path, changed: list[str]) -> dict[str, str]:
    """Zusätzliche Dateien, die das Gerüst braucht (C#: die Projektdatei des Hilfsprojekts)."""
    if lang == "cs":
        res = _cs(Path(root), [c.replace("\\", "/") for c in changed])
        return res[2] if res else {}
    return {}


def command(name: str, python: str = "python") -> str | None:
    """Befehl zum Ausführen eines Prüfskripts."""
    n = name.replace("\\", "/")
    if n.lower().endswith(".testclasses.abap"):
        from . import abapunit
        return abapunit.command(abapunit.tools_dir()) if abapunit.ready() else None
    ext = n.rsplit(".", 1)[-1].lower() if "." in n else ""
    if ext == "cs":
        proj = n.rsplit("/", 1)[0] + "/Selbsttest.csproj" if "/" in n else "Selbsttest.csproj"
        return f'dotnet run --project "{proj}"'
    runner = {"py": python, "js": "node", "cjs": "node", "mjs": "node", "php": "php"}.get(ext)
    return f'{runner} "{n}"' if runner else None


ABAP_MARK = '"! >>> PRUEFUNGEN HIER <<<'


def abap_target(root: Path, changed: list[str]) -> tuple[str, str] | None:
    """(Klassenname, Datei der lokalen Testklassen) für die erste geänderte ABAP-Klasse ohne Testklassen."""
    for rel in changed:
        low = rel.lower()
        if low.endswith(".clas.abap"):
            name = rel.replace("\\", "/").rsplit("/", 1)[-1][:-len(".clas.abap")]
            test = rel[:-len(".abap")] + ".testclasses.abap"
            if not (Path(root) / test).exists():
                return name, test
    return None


def abap_frame(cls: str) -> str:
    return (f'"! Selbsttest – Gerüst von AI Code Assistant für {cls} (wird nach dem Auftrag gelöscht).\n'
            "CLASS ltcl_selbsttest DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS.\n"
            "  PRIVATE SECTION.\n"
            f"    {ABAP_MARK}\n"
            "ENDCLASS.\n\n"
            "CLASS ltcl_selbsttest IMPLEMENTATION.\n"
            "ENDCLASS.\n")


PROMPT_ABAP = ("[This ABAP class has no unit tests, so your change is not verified yet. AI Code Assistant has created "
               "the local test class file {name} for {cls} – it runs here with ABAP-Unit (abaplint transpiler, no SAP "
               "system). Write it completely with write_file: keep CLASS ltcl_selbsttest DEFINITION FINAL FOR TESTING "
               "DURATION SHORT RISK LEVEL HARMLESS; declare ONE test method per rule of the task in the PRIVATE "
               "SECTION (`METHODS regel_1 FOR TESTING.`) and implement each in the IMPLEMENTATION part with "
               "`cl_abap_unit_assert=>assert_equals( act = {cls}=>method( ... ) exp = ... msg = 'Regel 1: …' ).` "
               "(one method per rule: a failing assertion stops its method). Work out the expected values by hand "
               "from the task text, never copy them from your own code; include edge cases. Only standard ABAP "
               "statements – no SAP tables or function modules. Then run `{cmd}` with run_command. If a test fails, "
               "fix the program code (only change an expectation if it contradicts the task) and run it again until "
               "everything passes. Do not delete the file – AI Code Assistant removes it afterwards.]")


def scaffold(lang: str, root: Path, changed: list[str]) -> tuple[str, str, str] | None:
    """(Dateiname, Inhalt, Hinweis fürs Modell) oder None, wenn kein Gerüst passt."""
    changed = [c.replace("\\", "/") for c in changed]
    if lang == "abap":
        t = abap_target(Path(root), changed)
        return (t[1], abap_frame(t[0]), t[0]) if t else None
    if lang == "py":
        text, note = _py(Path(root), changed)
    elif lang == "js":
        # nur Dateien, die es noch gibt – keine Hilfsskripte des Modells („_tmp_check.js“, gesehen 18.12.2026)
        text, note = _js([c for c in changed if (Path(root) / c).is_file() and not Path(c).name.startswith("_")
                          and not is_test_like(Path(c).name)])
    elif lang == "cs":
        res = _cs(Path(root), changed)
        if not res:
            return None
        text, note, _ = res
    elif lang == "php":
        text, note = _php(Path(root), changed)
    elif lang == "sql":
        res = _sql(Path(root), changed)
        if not res:
            return None
        text, note = res
    else:
        return None
    return NAME[lang], text, note


_HELPER_DEF = re.compile(r"(def|void|function)\s+pruefe\s*\(|(const|let|var)\s+pruefe\s*=|function\s+pruefe\b")


def merge_into_frame(frame: str, mark: str, lang: str, new: str) -> str | None:
    """Hat das Modell das ganze Skript neu geschrieben und dabei das Gerüst (pruefe, wirft …) verloren, kommen seine
    Zeilen an die Markierung des ursprünglichen Gerüsts. None: das Gerüst ist noch da, nichts zu tun."""
    if lang == "abap" or _HELPER_DEF.search(new) or mark not in frame:
        return None                               # ABAP: das Modell schreibt die Testklasse ganz selbst
    head, tail = frame.split(mark, 1)
    have = {l.strip() for l in head.splitlines() if l.strip()}
    keep, usings = [], []
    for line in new.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if s in have or s in ("<?php", "?>") or s == mark:
            continue
        if lang == "cs" and re.match(r"using\s+[\w.]+(\s*=\s*[\w.<>]+)?\s*;$", s):
            usings.append(s)                      # C#: using-Zeilen müssen vor den Anweisungen stehen
            continue
        keep.append(line)
    body = "\n".join(keep).strip("\n")
    if lang == "cs" and usings:
        lines = head.split("\n")
        last = max((i for i, l in enumerate(lines) if l.startswith("using ")), default=-1)
        lines[last + 1:last + 1] = usings
        head = "\n".join(lines)
    return head + body + "\n" + tail


# Code, der nur in WordPress läuft: Was das Modell dort nachbaut, wiederholt seine eigenen Annahmen. Im Vergleich vom
# 27.12.2026 kostete der volle Selbsttest dort 266 bis 343 Sekunden und fand in vier Läufen einmal etwas, einen Randfall
# der eigenen Logik. Darum hier nur diese.
PROMPT_KURZ = ("[This project has no tests, so your change is not verified yet. AI Code Assistant has created the self-test "
               "script {name} for you, the marker line is still there. {note}Keep this self-test SHORT: at most 6 checks "
               "with pruefe(rule, check, info), only for logic of your own that can be wrong, such as calculations, conditions, "
               "different shapes of the input (one entry or a list), empty or missing values. Do NOT check hook names, fixed "
               "texts, version numbers or the changelog, and do not go through the task rule by rule: stand-ins cannot prove how "
               "the framework behaves. Define only the stand-ins these checks need. Do not read files again that you "
               "have already seen. Work out the expected values from the task text, never copy them from your own code. Use edit_file to "
               "replace the line `{mark}` with the stand-ins and checks, do not change the frame above it. Then run it with "
               "run_command `{cmd}`. If a check fails, fix the program code (only change an expectation if it contradicts the task) "
               "and run it again. Do not delete the script – AI Code Assistant removes it afterwards.]")
PROMPT = ("[This project has no tests, so your change is not verified yet. AI Code Assistant has created the "
          "self-test script {name} for you – a fresh file: checks from earlier tasks are NOT in it, the marker line is "
          "still there. {note}It has a helper pruefe(rule, check, info) – check is a condition "
          "or a function without arguments (lambda: ... / () => ...); exceptions count as failures – and "
          "wirft(function, exception) for expected errors. Use edit_file to replace the line `{mark}` with one or "
          "more pruefe(...) calls per rule of the task, with concrete values worked out by hand from the task text "
          "(never copied from your own code); include edge cases (empty input, boundaries, duplicates, invalid "
          "input, errors). Network code: talk to a small real server on 127.0.0.1 started in the script, never fake the network library. Do not change the frame above the marker. Then run it with run_command `{cmd}`. If a "
          "check fails, fix the program code (only change an expectation if it contradicts the task) and run it "
          "again until everything passes. Do not delete the script – AI Code Assistant removes it afterwards. If you need "
          "another file only for testing, its name must start with _selbsttest_ so that it is removed too.]")
