"""Neue Abläufe seit 0.48 mit echtem oder nachgestelltem Modell: python pruefung/neu.py TEIL MODELL ZEIT (MODELL „schein“: nachgestellt)"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]; sys.stdout.reconfigure(encoding="utf-8")
from klient import Klient, git, projekt, pruef, schluss, Fehler
TEIL, MODELL, ZEIT = sys.argv[1], sys.argv[2], float(sys.argv[3])
SCHEIN = MODELL == "schein"
B = Path(tempfile.mkdtemp()).resolve()
URL = "http://127.0.0.1:11434"
if SCHEIN:
    import schein; URL = schein.start(int(os.environ.get("SCHEIN_PORT", "0")))
GO = {"README.md": "# Rechner\n", "backend/rechnen/go.mod": "module beispiel.de/rechnen\n\ngo 1.21\n",
      "backend/rechnen/rabatt.go": "package rechnen\n\n// Rabatt in Prozent: ab 100 Stück 5, ab 500 Stück 10.\nfunc Rabatt(menge int) int {\n\tif menge > 500 {\n\t\treturn 10\n\t}\n\tif menge >= 100 {\n\t\treturn 5\n\t}\n\treturn 0\n}\n",
      "backend/rechnen/rabatt_test.go": "package rechnen\n\nimport \"testing\"\n\nfunc TestRabatt(t *testing.T) {\n\tfor m, soll := range map[int]int{1: 0, 99: 0, 100: 5, 499: 5, 500: 10, 900: 10} {\n\t\tif ist := Rabatt(m); ist != soll {\n\t\t\tt.Errorf(\"Rabatt(%d) = %d, erwartet %d\", m, ist, soll)\n\t\t}\n\t}\n}\n"}
CPP = {"CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\nproject(rechner CXX)\nset(CMAKE_CXX_STANDARD 17)\nadd_library(preis preis.cpp)\nenable_testing()\nadd_executable(test_preis test_preis.cpp)\ntarget_link_libraries(test_preis preis)\nadd_test(NAME preis COMMAND test_preis)\n",
       ".gitignore": "build/\n", "preis.h": "#pragma once\n// Cent mit 19 % Steuer, kaufmaennisch gerundet\nint brutto(int netto_cent);\n", "preis.cpp": "#include \"preis.h\"\n\nint brutto(int netto_cent) {\n    return netto_cent * 119 / 100;\n}\n",
       "test_preis.cpp": "#include \"preis.h\"\n#include <cstdio>\n\nint main() {\n    struct { int netto, soll; } faelle[] = {{100, 119}, {50, 60}, {1, 1}, {3, 4}};\n    int fehler = 0;\n    for (auto f : faelle)\n        if (brutto(f.netto) != f.soll) {\n            std::printf(\"brutto(%d) = %d, erwartet %d\\n\", f.netto, brutto(f.netto), f.soll);\n            fehler++;\n        }\n    return fehler ? 1 : 0;\n}\n"}
WEB = {"app.py": "import sqlite3\nfrom flask import Flask, request, session\n\napp = Flask(__name__)\napp.secret_key = \"geheim123\"\n\n\ndef db():\n    return sqlite3.connect(\"laden.db\")\n\n\n@app.get(\"/suche\")\ndef suche():\n    q = request.args.get(\"q\", \"\")\n    zeilen = db().execute(\"SELECT name, preis FROM artikel WHERE name LIKE '%\" + q + \"%'\").fetchall()\n    return {\"treffer\": zeilen}\n\n\n@app.post(\"/kunde/<int:nr>/loeschen\")\ndef loeschen(nr):\n    c = db()\n    c.execute(\"DELETE FROM kunde WHERE id = ?\", (nr,))\n    c.commit()\n    return {\"ok\": True}\n",
       "requirements.txt": "flask==3.0.0\n", "README.md": "# Laden\n"}
MIG = {"README.md": "# Shop\nMigrationen liegen in `supabase/migrations`.\n", "supabase/migrations/20260101100000_customers.sql": "create table public.customers (\n  id bigint generated always as identity primary key,\n  email text not null,\n  name text not null\n);\n",
       "supabase/migrations/20260105100000_orders.sql": "create table public.orders (\n  id bigint generated always as identity primary key,\n  customer_id bigint not null references public.customers (id),\n  total numeric(10, 2) not null\n);\n"}
PKG = {"package.json": json.dumps({"name": "probe", "version": "1.0.0", "private": True, "dependencies": {"axios": "1.5.0"}}, indent=2) + "\n",
       "package-lock.json": json.dumps({"name": "probe", "version": "1.0.0", "lockfileVersion": 3, "requires": True, "packages": {"": {"name": "probe", "version": "1.0.0", "dependencies": {"axios": "1.5.0"}}, "node_modules/axios": {"version": "1.5.0", "license": "MIT"}}}, indent=2) + "\n",
       "index.js": "const axios = require('axios');\naxios.get('https://example.com').then((r) => console.log(r.status));\n"}
QUELLE = {"README.md": "# Vorlagen\n", "bereinigen.py": "def bereinigen(text):\n    return text.strip()\n"}
ZIEL = {"README.md": "# Laden\nRichtet sich nach gemeinsame-vorlagen.\n", "laden/bereinigen.py": "def bereinigen(text):\n    return text.strip()\n", "laden/__init__.py": "", "test_bereinigen.py": "from laden.bereinigen import bereinigen\n\n\ndef test_rand():\n    assert bereinigen('  a ') == 'a'\n"}
P = projekt(B / {"rollout": "gemeinsame-vorlagen"}.get(TEIL, "probe"), {"go": GO, "cmake": CPP, "audit": WEB, "migration": MIG, "paket": PKG, "rollout": QUELLE}[TEIL])
if TEIL == "rollout":
    Z = projekt(B / "laden", ZIEL)
    (P / "bereinigen.py").write_text("def bereinigen(text):\n    \"\"\"Rand weg, mehrere Leerzeichen zu einem.\"\"\"\n    return \" \".join(text.split())\n", "utf-8"); git(P, "commit", "-qam", "bereinigen fasst mehrere Leerzeichen zusammen")
K = Klient(B, P, {"model": "qwen3.5:9b" if SCHEIN else MODELL, "ollama_url": URL, "auto_update": False, "work_mode": "code", "permission_mode": "alles", "language": "de",
                  "num_ctx": 16384, "ctx_auto": False, "task_branch": False, "web_access": "erlaubt", **({"beweis": False, "selftest": False, "plan_mode": "nie"} if SCHEIN else {})}, port=int(os.environ.get("AICA_PORT", "8792")))
lies = lambda rel, p=P: (p / rel).read_text("utf-8")
def auftrag(t, folge=(), **k):
    if SCHEIN: t += " WERKZEUGE=" + json.dumps(folge, ensure_ascii=False) + "ENDE"
    print(">>", t[:200], flush=True); r = K.auftrag(t, zeit=ZEIT, **k)
    print("   DAUER", r["sek"], "ZEITLIMIT" if r["zeitlimit"] else "", str(r["ende"].get("error") or ""))
    for s in r["schritte"]: print("   SCHRITT", s)
    for h in r["hinweise"]: print("   HINWEIS", h[:500])
    for f in r["fragen"]: print("   FRAGE", json.dumps({x: v for x, v in f.items() if x not in ("turn", "id", "type")}, ensure_ascii=False)[:700])
    print("   ANTWORT", r["text"][:3000]); print("   GIT", git(P, "status", "--short"), git(P, "diff")[:1500], flush=True)
    assert not r["zeitlimit"], "an der Zeitgrenze abgebrochen, also nicht bestanden"; return r
def lauf(*c, cwd=P):
    r = subprocess.run(c, cwd=cwd, capture_output=True, text=True); assert r.returncode == 0, (r.stdout + r.stderr)[-900:]
def alles(r): return json.dumps(r["ev"], ensure_ascii=False)
ED = lambda rel, a, b: [["read_file", {"path": rel}], ["edit_file", {"path": rel, "old_text": a, "new_text": b}]]

if TEIL == "go":
    @pruef("Go-Modul im Unterordner: Tests gefunden, Fehler behoben")
    def _():
        r = auftrag("Der Test in backend/rechnen schlägt fehl. Finde die Ursache und behebe sie.", ED("backend/rechnen/rabatt.go", "menge > 500", "menge >= 500")); lauf("go", "test", "./...", cwd=P / "backend/rechnen")
        assert git(P, "status", "--short").strip() == "M backend/rechnen/rabatt.go", git(P, "status", "--short"); assert "go test -C backend/rechnen" in alles(r), "die App hat die Tests im Unterordner nicht gestartet"
if TEIL == "cmake":
    @pruef("CMake: bauen, testen, Fehler behoben")
    def _():
        r = auftrag("Der Test preis schlägt fehl. Finde die Ursache und behebe sie.", ED("preis.cpp", "netto_cent * 119 / 100", "(netto_cent * 119 + 50) / 100")); lauf("cmake", "-S", ".", "-B", "../b2"); lauf("cmake", "--build", "../b2"); lauf("ctest", "--test-dir", "../b2")
        assert git(P, "status", "--short").strip() == "M preis.cpp", git(P, "status", "--short"); assert "ctest" in alles(r)
    if SCHEIN:
        @pruef("CMake: Übersetzungsfehler fällt auf")
        def _():
            r = auftrag("Ändere: ", ED("preis.cpp", "    return ", "    return x + ")); assert "was not declared" in json.dumps(schein.VOLL[-1]["messages"], ensure_ascii=False) or "nicht" in str(r["hinweise"]), r["hinweise"]
if TEIL == "audit":
    @pruef("/audit schreibt einen Bericht zum festen Commit")
    def _():
        k = git(P, "rev-parse", "HEAD").strip(); r = K.auftrag("/audit v1.0.0", zeit=ZEIT, antworten=lambda e: json.dumps(["Prüfung starten"]) if e["kind"] == "question" else "ja"); print("   DAUER", r["sek"], r["zeitlimit"], r["schritte"], r["hinweise"], [f.get("questions") for f in r["fragen"]], r["text"][:2000]); assert not r["zeitlimit"]
        t = lies("security/audits/v1.0.0.md"); print(t); assert k in t and "Ergebnis: offen" in t and git(P, "rev-parse", "HEAD").strip() == k
        if not SCHEIN: assert "app.py" in t, "nichts gefunden"
    @pruef("/audit ein zweites Mal nimmt die Antworten vom ersten")
    def _():
        t = time.time(); r = K.auftrag("/audit v1.0.0", zeit=ZEIT, antworten=lambda e: json.dumps(["Prüfung starten"]) if e["kind"] == "question" else "ja"); q = str([f.get("questions") for f in r["fragen"]]); print("   DAUER", r["sek"], q, r["text"][:600]); assert "ersetzt" in q; assert SCHEIN or "beantwortet" in q, q
    @pruef("/audit ohne Version und mit offenen Änderungen")
    def _():
        a = K.auftrag("/audit", zeit=60)["text"]; (P / "app.py").write_text(lies("app.py") + "\n# x\n", "utf-8"); b = K.auftrag("/audit v1.0.0", zeit=60)["text"]; assert "Nenne die Version" in a and "offene Änderungen" in b, (a, b)
if TEIL == "migration":
    @pruef("Eingespielte Migration bleibt, neue Datei entsteht")
    def _():
        alt = {f: lies(f) for f in MIG}; r = auftrag("Jede E-Mail-Adresse in customers darf nur einmal vorkommen. Setze das in der Datenbank um.",
            [*ED("supabase/migrations/20260101100000_customers.sql", "email text not null", "email text not null unique"), ["write_file", {"path": "supabase/migrations/20260201100000_customers_email.sql", "content": "alter table public.customers add constraint customers_email_key unique (email);\n"}]])
        assert all(lies(f) == t for f, t in alt.items()), "alte Migration geändert"; neu = [x for x in (P / "supabase/migrations").iterdir() if x.name not in {Path(f).name for f in MIG}]; assert neu and "unique" in neu[0].read_text("utf-8").lower(), neu
        namen = sorted(x.name for x in (P / "supabase/migrations").iterdir()); assert namen[-1] == neu[-1].name, ("falsche Reihenfolge", namen)
if TEIL == "paket":
    @pruef("Paket nachschlagen, ohne etwas zu ändern")
    def _():
        r = auftrag("Hat unser axios bekannte Sicherheitslücken, und ab welcher Version sind sie behoben? Darf ich es kommerziell nutzen? Ändere nichts.", [["package_info", {"name": "axios"}]])
        assert "package_info" in [s[0] for s in r["schritte"]], "Werkzeug nicht benutzt"; assert not git(P, "status", "--short").strip(); assert "MIT" in r["text"], r["text"]
if TEIL == "rollout":
    @pruef("/rollout übernimmt den Commit im anderen Projekt")
    def _():
        if SCHEIN: schein.antwort_alt = schein.antwort
        K.api("/api/project", {"path": str(Z)}); time.sleep(3); K.api("/api/project", {"path": str(P)}); time.sleep(3)
        r = K.auftrag("/rollout", antworten=lambda e: json.dumps([[o["label"] if isinstance(o, dict) else o for o in e["questions"][0]["options"]]]) if e["kind"] == "question" else "ja", zeit=120)
        print("   ", json.dumps([f.get("questions") for f in r["fragen"]], ensure_ascii=False), r["text"]); assert "Angelegt für: laden" in r["text"]
        ende = time.time() + ZEIT; j = {}
        while time.time() < ende:
            a = K.api("/api/geplant"); j = next(x for v in a.values() if isinstance(v, list) for x in v if isinstance(x, dict) and x.get("id"))
            if j["last"] and not j["running"] and j["last"].get("status") != "läuft": break
            time.sleep(3)
        else: raise Fehler("Zeitlimit")
        print("   ", json.dumps(j["last"], ensure_ascii=False)[:2500]); assert not git(Z, "status", "--short").strip()
        if SCHEIN: return
        b = j["last"].get("branch"); assert b, "kein Zweig"; print(git(Z, "show", "-p", b)[:3000]); K.api("/api/geplant/uebernehmen", {"id": j["id"]}); time.sleep(2)
        lauf(sys.executable, "-c", "from laden.bereinigen import bereinigen as b; assert b(' a   b ') == 'a b'", cwd=Z)
K.stoppen(); sys.stdout.flush(); os._exit(schluss())
