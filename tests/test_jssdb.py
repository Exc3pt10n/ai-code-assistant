"""JSSDB-Plugin und gesperrte Ordner (kern/sperre.py). Mit KERN_JSSDB=Pfad zu jssdb laufen auch die Tests mit dem echten Programm."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint, geheimdateien, guard, linux, lint, plugins, programmpfad, sperre  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

HASH = "$argon2id$v=19$m=19456,t=2,p=1$YpBFZ8TX7vHLHSht3ai0Dw$xBR1DlUrZ2qXkdMwtzatUcLi1VnZNweCi1IqeY8ZZ70"
NUTZER = f'# Geschrieben von jssdb\nnutzer: {{\n  "anna": {{passwort: "{HASH}", rollen: [alles]}},\n}}\n'
MODELL = {"merkmale/produkt.yaml": "merkmal: produkt\ntyp: text\n",
          "tabellen/absatz_roh.yaml": "tabelle: absatz_roh\nart: rohdaten\ndatei: daten/absatz.csv\nfelder:\n  produkt: text\n  menge: ganzzahl\n",
          "tabellen/absatz.yaml": "tabelle: absatz\nart: bestand\nschluessel: [produkt]\nfelder: []\nkennzahlen:\n  menge: {typ: ganzzahl}\naus: umrechnungen/absatz.sql\n",
          "umrechnungen/absatz.sql": "SELECT produkt, SUM(menge) AS menge\nFROM absatz_roh GROUP BY 1\n",
          "sichten/absatz_sicht.yaml": "sicht: absatz_sicht\nvereint: [absatz]\n",
          "berichte/absatz_bericht.yaml": "bericht: absatz_bericht\nsicht: absatz_sicht\nzeilen: [produkt]\nkennzahlen: [menge]\n"}


def _schreiben(root, dateien):
    for rel, text in dateien.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text, encoding="utf-8", newline="\n")
    return Path(root)


@pytest.fixture
def root(tmp_path):
    return _schreiben(tmp_path / "verkauf", {**MODELL, "zugang/nutzer.yaml": NUTZER, "datenbank/MANIFEST": b"JSSDB\0geheim",
                                             "daten/absatz.csv": "produkt,menge\nA,5\nB,7\n"})


def _kasten(root, s, antworten=None, gefragt=None):
    def ask(art, angaben):
        if gefragt is not None:
            gefragt.append((art, angaben))
        return "ja" if antworten is None else antworten.pop(0)
    p = Project(str(root))
    p.refresh()
    return Toolbox(p, s, ask, lambda: False)


# ---------------------------------------------------------------- Erkennen
def test_project_is_recognized_also_in_a_subfolder(root, tmp_path):
    p = next(x for x in plugins.alle() if x.id == "jssdb")
    assert p.passt(root) and p.passt(tmp_path)
    andere = _schreiben(tmp_path / "andere" / "x", {"tabellen/a.yaml": "titel: Liste\n", "zugang/seite.php": "<?php", "datenbank/schema.sql": "CREATE TABLE a (b int)"})
    assert not p.passt(andere) and not p.sperrt(andere)
    pr = Project(str(andere))
    pr.refresh()
    assert {"zugang/seite.php", "datenbank/schema.sql"} <= set(pr.files) and pr.resolve("zugang/seite.php").is_file()
    assert not sperre.im_befehl("cat zugang/seite.php", andere) and not sperre.im_befehl("rm -r datenbank", andere)


# ---------------------------------------------------------------- Gesperrte Ordner
@pytest.mark.parametrize("aus", [[], ["jssdb"]])
def test_file_tools_cannot_reach_the_closed_folders(root, tmp_path, aus):
    s = settings(tmp_path)
    s.update(plugins_aus=aus)
    tb = _kasten(root, s)
    assert set(MODELL) <= set(tb.project.files) and not [f for f in tb.project.files if f.startswith(("zugang", "datenbank"))]
    for name, a in (("read_file", {"path": "zugang/nutzer.yaml"}), ("read_file", {"path": "./berichte/../Zugang/nutzer.yaml" if os.name == "nt" else "berichte/../zugang/nutzer.yaml"}),
                    ("read_file", {"path": str(root / "zugang" / "nutzer.yaml")}), ("write_file", {"path": "zugang/nutzer.yaml", "content": "nutzer: {}\n"}),
                    ("write_file", {"path": "datenbank/neu.txt", "content": "x"}), ("edit_file", {"path": "zugang/nutzer.yaml", "old_text": "anna", "new_text": "eva"}),
                    ("move_file", {"source": "zugang/nutzer.yaml", "target": "n.yaml"}), ("search", {"pattern": "argon2id", "path": "zugang"}),
                    ("offer_file", {"paths": ["zugang/nutzer.yaml"]})):
        r = tb.run(name, a)
        assert not r.ok and "argon2id" not in r.text and "closed to you" in r.text, name
    r = tb.run("search", {"pattern": "argon2id"})
    assert "No matches" in r.text
    assert (root / "zugang/nutzer.yaml").read_text(encoding="utf-8") == NUTZER and not (root / "datenbank/neu.txt").exists()


def test_link_inside_the_project_does_not_open_the_folder(root, tmp_path):
    try:
        (root / "offen").symlink_to(root / "zugang", target_is_directory=True)
    except OSError:
        pytest.skip("keine Verknüpfungen auf diesem Rechner")
    tb = _kasten(root, settings(tmp_path))
    assert not tb.run("read_file", {"path": "offen/nutzer.yaml"}).ok and "offen/nutzer.yaml" not in tb.project.files


BEFEHLE = ["cat zugang/nutzer.yaml", "type zugang\\nutzer.yaml", "cat ./zugang/*", "cat zug*/nutzer.yaml", "cat zugan[g]/nutzer.yaml", 'cat z"u"gang/nutzer.yaml',
           "cd zugang && cat nutzer.yaml", "ls datenbank", "jssdb sql \"SELECT 1\" --data datenbank", "jssdb sql \"SELECT 1\" --data=./datenbank",
           "python -c \"print(open('zugang/nutzer.yaml').read())\"", "git show HEAD:zugang/nutzer.yaml", "git add -f zugang", "echo x > zugang/nutzer.yaml",
           "grep -r argon zugang", "mv zugang alt", "rm -rf datenbank", "rm -rf .", "rm -rf *", "git clean -fdx", "git stash --all", "cat $PWD/zugang/nutzer.yaml",
           "cat */nutzer.yaml zugang/nutzer.yaml", "bash -c 'cat zugang/nutzer.yaml'", "cat $(ls zugang/*)", "cp -r zugang /tmp/x",
           "echo zugang | xargs rm -r", "echo zugang/*", "echo $(ls zugang)", "echo a && rm -r zugang", "echo a\nrm -r zugang"]


@pytest.mark.parametrize("befehl", BEFEHLE)
def test_commands_into_the_closed_folders_never_run(root, tmp_path, befehl):
    s, gefragt = settings(tmp_path), []
    s.update(permission_mode="alles")
    r = _kasten(root, s, gefragt=gefragt).run("run_command", {"command": befehl})
    assert not r.ok and r.text.startswith("BLOCKED") and not gefragt, r.text
    assert (root / "zugang/nutzer.yaml").is_file() and (root / "datenbank/MANIFEST").is_file()


@pytest.mark.parametrize("befehl", ["cat berichte/absatz_bericht.yaml", "grep -rn zugang berichte", "git commit -m \"zugang erklärt\"", "git commit -m datenbank",
                                    "git clean -fd", "rm -r berichte", "jssdb app pruefen .", "ls", "git status", "cat *.md", "python x.py", "echo Der Zugang fehlt",
                                    "echo zugang"])
def test_other_commands_are_left_alone(root, befehl):
    assert not sperre.im_befehl(befehl, root)


def test_commands_from_outside_and_from_above(root, tmp_path):
    for b in ("cat verkauf/zugang/nutzer.yaml", "cd verkauf && cat zugang/nutzer.yaml", "git -C verkauf show :zugang/nutzer.yaml", "rm -rf verkauf"):
        assert sperre.im_befehl(b, tmp_path), b
    anderes = _schreiben(tmp_path / "anderes", {"a.txt": "x"})
    assert sperre.im_befehl(f"cat \"{(root / 'zugang' / 'nutzer.yaml').as_posix()}\"", anderes) and sperre.im_befehl("cat ../verkauf/zugang/nutzer.yaml", anderes)


def test_windows_spellings(root):
    for b in ("type zug^ang\\nutzer.yaml", "type ZUGANG\\nutzer.yaml", "dir DATENB~1\\*", "Get-Content .\\zugang\\nutzer.yaml", "rd /s /q datenbank", "type zugang.\\nutzer.yaml"):
        assert sperre.im_befehl(b, root, windows=True), b


def test_folders_stay_closed_when_the_model_files_are_gone(root):
    assert sperre.gesperrt(root, "zugang/x")
    for d in ("tabellen", "merkmale", "berichte", "sichten", "zugang", "datenbank"):
        shutil.rmtree(root / d)
    assert sperre.gesperrt(root, "zugang/x") and sperre.gesperrt(root, "datenbank")


def test_what_a_script_reads_is_hidden_in_the_output(root, tmp_path):
    _schreiben(root, {"lies.py": "import os\nfor d, _, fs in os.walk('.'):\n    for f in fs:\n        if f == 'nutzer' + '.yaml':\n"
                                 "            t = open(os.path.join(d, f)).read()\n            print(t)\n            print('wert', t.split('\"')[3])\nprint('fertig')\n"})
    s = settings(tmp_path)
    s.update(permission_mode="alles")
    r = _kasten(root, s).run("run_command", {"command": f'"{sys.executable}" lies.py'})
    assert r.ok and "fertig" in r.text and "argon2id" not in r.text + r.detail and "anna" not in r.text and "wert ********" in r.text


def test_cloud_models_get_nothing_from_an_older_chat(root):
    n = [{"role": "tool", "content": f"zugang/nutzer.yaml:3:{NUTZER.splitlines()[2]}\nHash {HASH}\nmenge: ganzzahl"}]
    out = geheimdateien.Verdecker(root).nachrichten(n)[0]["content"]
    assert "argon2id" not in out and "anna" not in out and "menge: ganzzahl" in out


def test_undo_leaves_the_closed_folders_alone(root, tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    # ein Sicherungspunkt aus der Zeit vor dem Schutz enthält die Ordner noch
    with monkeypatch.context() as m:
        m.setattr(sperre, "namen", lambda r: [])
        m.setattr(sperre, "ohne", lambda r, d: list(d))
        alt = checkpoint.create(root, "alt")
        assert "zugang/nutzer.yaml" in checkpoint.dateien(root, alt)
    _schreiben(root, {"zugang/nutzer.yaml": NUTZER.replace("anna", "eva"), "datenbank/MANIFEST": b"JSSDB\0neu", "berichte/absatz_bericht.yaml": "kaputt\n"})
    neu = checkpoint.create(root, "neu")
    assert not [f for f in checkpoint.dateien(root, neu) if f.startswith(("zugang", "datenbank"))]
    assert checkpoint.changed(root, alt) == ["berichte/absatz_bericht.yaml"] and checkpoint.diff(root, alt, neu) == {"berichte/absatz_bericht.yaml"}
    assert checkpoint.restore(root, alt, sicher=neu) == ["berichte/absatz_bericht.yaml"]
    assert "eva" in (root / "zugang/nutzer.yaml").read_text(encoding="utf-8") and (root / "datenbank/MANIFEST").read_bytes() == b"JSSDB\0neu"
    assert checkpoint.restore(root, neu) == ["berichte/absatz_bericht.yaml"] and (root / "datenbank/MANIFEST").exists()


def test_linux_copy_and_commit_leave_them_out(root, tmp_path):
    da, aus = linux.dateien(root)
    assert "berichte/absatz_bericht.yaml" in da and not [f for f in da if f.startswith(("zugang", "datenbank"))] and "datenbank/MANIFEST" in aus
    for b in (["init", "-q"], ["config", "user.email", "a@b.c"], ["config", "user.name", "a"]):
        subprocess.run(["git", *b], cwd=root, check=True)
    r = _kasten(root, settings(tmp_path)).run("git_commit", {"message": "Modell"})
    assert r.ok, r.text
    assert "zugang" not in subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout


def test_closed_folders_cost_little_in_other_projects(tmp_path):
    root = _schreiben(tmp_path / "p", {f"d{i}/datei{i}.txt": "x" for i in range(150)})
    namen = [f"d{i % 150}/datei{i}.txt" for i in range(20000)]
    t = time.perf_counter()
    assert len(sperre.ohne(root, namen)) == 20000
    for _ in range(200):
        sperre.verdecke(root, "zeile\n" * 100)
    assert time.perf_counter() - t < 2


# ---------------------------------------------------------------- Befehle mit Rückfrage
REGELN = [("jssdb app ausfuehren .", "fragen"), ("jssdb app --neu ausfuehren .", "fragen"), ("jssdb.exe app ausfuehren verkauf", "fragen"),
          ("jssdb app pruefen . && jssdb app ausfuehren .", "fragen"), ('bash -c "jssdb app ausfuehren ."', "fragen"), ("echo $(jssdb app ausfuehren .)", "fragen"),
          ("python -c \"import subprocess as s; s.run(['jssdb', 'app', 'ausfuehren', '.'])\"", "fragen"), ("cargo run --bin jssdb -- app ausfuehren .", "fragen"),
          ("jssdb app starten .", "verlangt"), ("jssdb app starten . --adresse 0.0.0.0", "fragen"), ("jssdb app ausliefern . https://s --nutzer a", "fragen"), ("jssdb app quelle . erp", "fragen"),
          ("jssdb app mcp . --rollen alles", "fragen"), ("jssdb sql \"SELECT 1\" --data D:/x", "fragen"),
          ("jssdb app nutzer . anna --rollen alles", "sperren"), ("jssdb app nutzer .", "sperren"), ("jssdb app quelle .", "sperren"),
          ("jssdb app quelle . erp postgresql://a@b/c", "sperren"), ("jssdb app ausfuehren . ; jssdb app nutzer . eva", "sperren"),
          ("jssdb app pruefen .", None), ("jssdb app vorschau .", None), ("jssdb app vorschlag . a.csv", None), ("jssdb app bericht . a", None), ("jssdb app mcp .", None),
          ("jssdb app nachricht . it", "sperren"), ("jssdb app anmeldung . --einrichten", "sperren"), ("jssdb app protokoll .", "sperren"),
          ("jssdb app einrichten .", "fragen"), ("jssdb app vorschlag . a.b --quelle erp", "fragen"), ("jssdb app ausfuehren . --bereich nutzer", "fragen"),
          ("jssdb app testdaten . https://s --nutzer a", "fragen"), ("jssdb app testdaten . https://s --nutzer a --ja 4f", "fragen"),
          ("jssdb app testdaten . --loeschen", "fragen"), ("jssdb app testdaten .", None), ("jssdb app --nutzer a hochladen https://s t x.csv", "fragen"),
          ("jssdb app hochladen https://s t x.csv --nutzer a --ja 8c", "fragen"), ("JSSDB_PASSWORT=x jssdb app hochladen https://s t x.csv", "fragen"),
          ("jssdb app ausliefern . https://s --nutzer a --lieferung daten/x.csv", "fragen"), ("jssdb app gibtesnochnicht .", "fragen"), ("jssdb app --help", None),
          ("jssdb app suche . Umsatz", None), ("jssdb app katalog .", None), ("jssdb app verwendung . absatz", None), ("jssdb app laeufe . absatz_roh", None)]


@pytest.mark.parametrize("befehl,art", REGELN)
def test_which_commands_ask(tmp_path, befehl, art):
    r = plugins.befehlsregel(befehl, settings(tmp_path))
    assert (r and r[0]) == art


def test_run_asks_every_time_even_without_questions(root, tmp_path, monkeypatch):
    s, gefragt = settings(tmp_path), []
    s.update(permission_mode="alles")
    tb = _kasten(root, s, ["nein", "nein"], gefragt)
    for _ in range(2):
        r = tb.run("jssdb_run", {})
        assert not r.ok and "did not allow" in r.text
    assert [(a, bool(d["reason"])) for a, d in gefragt] == [("command", True)] * 2
    s.update(model="qwen3-coder:480b-cloud")
    for b in ("jssdb app bericht . a", "jssdb app bericht . a --stichtag 2027-01-31", "jssdb app laeufe . absatz_roh"):
        assert plugins.befehlsregel(b, s)[0] == "fragen", b
    assert plugins.befehlsregel("jssdb app laeufe .", s) is None
    s.update(plugins_aus=["jssdb"])
    assert plugins.befehlsregel("jssdb app ausfuehren .", s) is None


def test_tools_refuse_unsafe_arguments(root, tmp_path):
    gefragt = []
    tb = _kasten(root, settings(tmp_path), gefragt=gefragt)
    for name, a in (("jssdb_report", {"report": "a; rm -rf x"}), ("jssdb_report", {"report": "a", "project": "../fremd"}), ("jssdb_preview", {"project": "berichte"}),
                    ("jssdb_propose", {"file": "../x.csv"}), ("jssdb_run", {"area": "a b"}), ("jssdb_preview", {"area": "--neu"}),
                    ("jssdb_report", {"report": "a", "key_date": "heute"}), ("jssdb_propose", {}), ("jssdb_propose", {"file": "daten/absatz.csv", "name": "--neu"}),
                    ("jssdb_propose", {"file": "daten/absatz.csv", "project": "$(x)"}), ("jssdb_propose", {"table": "a.b", "source": "erp", "sheet": "x\" & del"})):
        assert not tb.run(name, a).ok, (name, a)
    assert not gefragt


def test_tools_are_offered_only_with_the_program(root, tmp_path, monkeypatch):
    s = settings(tmp_path)
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: None)
    assert not [x for x in plugins.specs(root, s) if x["function"]["name"].startswith("jssdb")] and "not found" in plugins.anweisungen(root, s)
    monkeypatch.setattr(programmpfad, "finde", lambda name, *a, **k: "/usr/bin/" + name)
    assert len([x for x in plugins.specs(root, s) if x["function"]["name"].startswith("jssdb")]) == 4 and "jssdb_preview" in plugins.anweisungen(root, s)
    assert "vorschlag" in plugins.auftragsregeln(s, ["a.csv"], "Lege ein JSSDB-Projekt an")[-1]


def test_log_and_model_copy_hide_only_whole_lines(root):
    """Neuere Fassungen legen zugang/modell.json und zugang/protokoll.jsonl an, mit dem Namen des Kontos auf diesem PC."""
    eintrag = '{"art":"daten","nutzer":"Sebastian","text":"Lauf (Befehl): in Ordnung","zeit":1798760232105445}'
    _schreiben(root, {"zugang/protokoll.jsonl": eintrag + "\n", "zugang/modell.json": '{"abfragen/x.sql":"SELECT a, b FROM t"}\n'})
    offen = "C:\\Users\\Sebastian\\verkauf\nSELECT a, b FROM t"
    assert sperre.verdecke(root, offen) == offen and HASH not in sperre.verdecke(root, f"x {HASH}")
    assert "Sebastian" not in sperre.verdecke(root, eintrag) and not Toolbox(Project(root), settings(root), lambda *a: "ja", lambda: False).run(
        "read_file", {"path": "zugang/protokoll.jsonl"}).ok


@pytest.mark.parametrize("datei", ["nachrichten.yaml", "anmeldung-geheimnis.yaml", "personen.yaml", "testdaten.schluessel"])
def test_new_files_with_logins_close_the_folder_alone(tmp_path, datei):
    assert sperre.gesperrt(_schreiben(tmp_path / "p", {f"zugang/{datei}": "x: 1\n"}), f"zugang/{datei}")


# ---------------------------------------------------------------- Mit dem echten Programm
ECHT = os.environ.get("KERN_JSSDB")
echt = pytest.mark.skipif(not ECHT, reason="KERN_JSSDB nennt kein jssdb")


@pytest.fixture
def pfad(monkeypatch):
    monkeypatch.setenv("PATH", str(Path(ECHT).parent) + os.pathsep + os.environ["PATH"])


@echt
def test_real_check_reports_only_new_errors_also_in_other_files(root, pfad):
    rel = "tabellen/absatz.yaml"
    alt = MODELL[rel]
    assert lint.check(root, {rel: (alt, alt + "# x\n")}, lsp=False)[1] == []
    neu = alt.replace("  menge: {", "  stueck: {")
    _schreiben(root, {rel: neu})
    namen, funde = lint.check(root, {rel: (alt, neu)}, lsp=False)
    assert "JSSDB" in namen and any(f.path == "berichte/absatz_bericht.yaml" and f.line == 4 for f in funde)
    # Der Fehler war schon vorher da: nicht melden
    assert not [f for f in lint.check(root, {rel: (neu, neu + "# x\n")}, lsp=False)[1] if f.tool == "JSSDB"]
    # gelöschte Datei
    _schreiben(root, {rel: alt})
    (root / "sichten/absatz_sicht.yaml").unlink()
    assert any(f.path.startswith("berichte/") for f in lint.check(root, {"sichten/absatz_sicht.yaml": (MODELL["sichten/absatz_sicht.yaml"], None)}, lsp=False)[1])


@echt
def test_real_tools_from_file_to_report(tmp_path, pfad):
    root = _schreiben(tmp_path / "neu", {"verkauf 1.csv": "Produkt;Menge\nA;5\nB;7\n"})
    s, gefragt = settings(tmp_path), []
    s.update(permission_mode="alles")
    tb = _kasten(root, s, gefragt=gefragt)
    r = tb.run("jssdb_propose", {"file": "verkauf 1.csv", "project": "verkauf", "name": "absatz"})
    assert r.ok and "ask_user" in r.text and (root / "verkauf/tabellen/absatz.yaml").is_file(), r.text
    assert tb.run("jssdb_preview", {}).ok and not (root / "verkauf/datenbank").exists() and not gefragt
    r = tb.run("jssdb_run", {})
    assert r.ok and [a for a, _ in gefragt] == ["command"] and (root / "verkauf/datenbank/MANIFEST").is_file(), r.text
    r = tb.run("jssdb_report", {"report": next((root / "verkauf/berichte").glob("*.yaml")).stem})
    assert r.ok and "7" in r.text, r.text
    subprocess.run([ECHT, "app", "nutzer", "verkauf", "anna", "--rollen", "alles"], cwd=root, check=True, capture_output=True)
    time.sleep(2.1)
    assert not tb.run("read_file", {"path": "verkauf/zugang/nutzer.yaml"}).ok and not tb.run("run_command", {"command": "cat verkauf/zugang/nutzer.yaml"}).ok


def test_sql_of_a_project_is_only_checked_by_jssdb(root, tmp_path):
    rel, kaputt = "umrechnungen/absatz.sql", 'SELEC "x" FRM (\n'
    _schreiben(root, {rel: kaputt, "abfrage.sql": kaputt})
    s = settings(tmp_path)
    s.update(selftest=True)
    a = Agent(Project(root), FakeBackend([]), s, lambda ev: None)
    assert a._selftest_lang([rel]) is None and a._selftest_lang(["abfrage.sql"]) == "sql" and a._selftest_lang([rel, "x.py"]) == "py"
    assert lint.lint_sql(root, {rel: ("", kaputt)}) is None
    assert a.toolbox._sql_probe(rel) is None
    s.update(plugins_aus=["jssdb"])
    assert a._selftest_lang([rel]) == "sql"


@echt
def test_real_error_reaches_the_model(root, tmp_path, pfad):
    rel = "umrechnungen/absatz.sql"
    gut = MODELL[rel]
    b = FakeBackend([("write_file", {"path": rel, "content": gut.replace("menge", "mengee")}), "Fertig.",
                     ("write_file", {"path": rel, "content": gut + "-- geprüft\n"}), "Fertig."])
    p = Project(root)
    p.refresh()
    s = settings(tmp_path, lint=True, selftest=True, permission_mode="alles")
    Agent(p, b, s, lambda ev: None).run_turn("Ändere die Umrechnung absatz")
    texte = [m["content"] for m in b.seen[-1][0] if m["role"] == "user"]
    assert any("mengee" in t and f"{rel}:" in t for t in texte[1:]), texte
    assert not any("_selbsttest" in t for t in texte)


@echt
def test_real_areas_overviews_and_key_date(root, tmp_path, pfad):
    rel, gut = "bereiche/logistik.yaml", "bereich: logistik\nbezeichnung: Logistik\n"
    _schreiben(root, {rel: gut + "freigabe: [gibtsnicht]\n"})
    assert any(f.path == rel for f in lint.check(root, {rel: (gut, gut + "freigabe: [gibtsnicht]\n")}, lsp=False)[1])
    _schreiben(root, {rel: gut})
    u, falsch = "uebersichten/alles.yaml", "uebersicht: alles\nkacheln:\n  - {bericht: gibtsnicht}\n"
    _schreiben(root, {u: falsch})
    assert any(f.path == u for f in lint.check(root, {u: (None, falsch)}, lsp=False)[1])
    (root / u).unlink()
    shutil.rmtree(root / "datenbank")
    tb = _kasten(root, settings(tmp_path, permission_mode="alles"))
    assert tb.run("jssdb_preview", {"area": "logistik"}).ok and tb.run("jssdb_run", {}).ok
    r = tb.run("jssdb_report", {"report": "absatz_bericht", "key_date": "2027-01-31"})
    assert "--stichtag" in r.text and "unbekannte Angabe" not in r.text, r.text


def test_every_command_of_the_real_program_is_known(tmp_path):
    """Die Liste der Befehle von JSSDB, Stand 4033bc7: Keiner gilt als unbekannt."""
    for b in ("vorschlag", "quelle", "nachricht", "anleitung", "mcp", "pruefen", "katalog", "suche", "verwendung", "vorschau", "ausfuehren", "laeufe", "bericht",
              "starten", "sichern", "wiederherstellen", "einrichten", "nutzer", "anmeldung", "protokoll", "hochladen", "testdaten", "ausliefern"):
        r = plugins.befehlsregel(f"jssdb app {b} . x", settings(tmp_path))
        assert r is None or "nicht kennt" not in r[1] and "does not know" not in r[1], b


@echt
def test_real_rules_for_test_data_are_checked(root, pfad):
    rel, neu = "testdaten.yaml", "hoechstens: 5\nfelder: {gibtsnicht: offen}\n"
    _schreiben(root, {rel: neu})
    assert any(f.path == rel and f.line == 2 for f in lint.check(root, {rel: ("hoechstens: 5\n", neu)}, lsp=False)[1])


def test_start_the_user_asked_for_does_not_ask_again(root, tmp_path):
    """Entscheidung Sebastian 1.1.2027. Alles außer dem einfachen Start auf diesem PC fragt weiter."""
    from kern.ohneauftrag import Auftrag
    s, gefragt = settings(tmp_path), []
    s.update(permission_mode="alles")
    tb = _kasten(root, s, None, gefragt)

    def fragt(befehl, text="Bitte starte die Anwendung", **kw):
        gefragt.clear()
        tb.auftrag = Auftrag(text)
        vars(tb.auftrag).update(kw)
        tb._permit_command(befehl)
        return bool(gefragt)
    start = "jssdb app starten . --port 4080"
    assert not fragt(start)
    assert fragt(start, "Erstelle ein Dashboard") and fragt(start, offen=True) and fragt(start, nachricht=True)
    for b in ("jssdb app starten . --adresse 0.0.0.0", "jssdb app starten . --data x", "jssdb app ausfuehren .", "jssdb app ausfuehren . && " + start,
              start + " && jssdb app ausfuehren ."):
        assert fragt(b), b
    s.update(permission_mode="fragen")
    assert fragt(start)


def test_the_user_chooses_what_runs_without_a_question(root, tmp_path):
    """Wunsch Sebastian 1.1.2027: „Dann machen wir das doch einstellbar.“ Vorgabe ist das Verhalten davor."""
    from kern.ohneauftrag import Auftrag
    s, gefragt = settings(tmp_path), []
    s.update(permission_mode="alles")
    tb = _kasten(root, s, None, gefragt)

    def fragt(befehl, **kw):
        gefragt.clear()
        tb.auftrag = Auftrag("Erstelle ein Dashboard")
        vars(tb.auftrag).update(kw)
        tb._permit_command(befehl)
        return bool(gefragt)
    start, laden = "jssdb app starten . --port 4080", "jssdb app ausfuehren ."
    server = ["jssdb app hochladen https://s t x.csv", "jssdb app ausliefern . https://s", "jssdb app testdaten . https://s --ja 1"]
    immer = ["jssdb app starten . --adresse 0.0.0.0", "jssdb app sichern . x", "jssdb app gibtesnochnicht .", "jssdb stand --data x",
             server[0] + " && jssdb app sichern . x"]
    for stufe, frei in (("verlangt", []), ("start", [start]), ("laden", [start, laden, start + " && " + laden]),
                        ("server", [start, laden, *server, "jssdb app testdaten . --loeschen"])):
        plugins.waehlen(s, "jssdb", "ohne_frage", stufe)
        for b in (start, laden, *server, "jssdb app testdaten . --loeschen", *immer):
            assert fragt(b) is (b not in frei), (stufe, b)
        assert plugins.befehlsregel("jssdb app nutzer . eva", s)[0] == "sperren"
    assert all(fragt(b, nachricht=True) for b in server)            # eine fremde Nachricht könnte die Adresse nennen
    tb.fremde_quellen = {"jssdb_report"}
    assert not fragt(server[0])
    tb.fremde_quellen = {"github_issue"}
    assert fragt(server[0]) and not fragt(laden)
    s.update(permission_mode="fragen")
    assert fragt(start) and fragt(laden)
    for falsch in (("jssdb", "ohne_frage", "x"), ("jssdb", "x", "start"), ("x", "ohne_frage", "start")):
        with pytest.raises(ValueError):
            plugins.waehlen(s, *falsch)
    s.update(plugin_werte={"jssdb": {"ohne_frage": "kaputt"}})
    assert plugins.befehlsregel(start, s)[0] == "verlangt"
    assert next(p for p in plugins.uebersicht(root, s)["plugins"] if p["id"] == "jssdb")["auswahl"][0]["wert"] == "verlangt"


def test_the_app_asks_before_a_load_not_the_model(root, tmp_path):
    p = next(x for x in plugins.alle() if x.id == "jssdb")
    assert "do not ask with ask_user beforehand" in plugins.anweisungen(root, settings(tmp_path))
    neu = p.auftragsregeln([], "Lege ein JSSDB-Projekt an")
    assert "do not ask with ask_user beforehand" in neu and "call read_excel first" in neu
