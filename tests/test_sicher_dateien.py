"""Projektgrenze und Schutz vor Datenverlust: Sicherungspunkte, „Rückgängig“, Verschieben, Netzpfade, Verknüpfungen."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint, erwaehnung, gitchat, guard, lint, project as project_mod, sprachserver  # noqa: E402
from kern.project import Project, netzpfad  # noqa: E402
from kern.server import App  # noqa: E402
from kern.tools import Toolbox, adapt_command  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

BINAER = bytes(range(256)) * 3 + b"\r\n\n\r\x00$Id$\r\n"


@pytest.fixture
def root(tmp_path):
    p = tmp_path / "p"
    p.mkdir()
    return p


def schreib(root, **dateien):
    for name, inhalt in dateien.items():
        leg(root, name.replace("__", "/").replace("_", "."), inhalt)


def leg(root, rel, inhalt):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(inhalt if isinstance(inhalt, bytes) else inhalt.encode("utf-8"))
    return p


def stand(root):
    return {p.relative_to(root).as_posix(): (os.readlink(p) if p.is_symlink() else p.read_bytes())
            for p in sorted(root.rglob("*")) if p.is_symlink() or p.is_file()}


def alter_punkt(root):
    """Sicherungspunkt so anlegen, wie es die App bis 0.27.2 tat (git wandelt nach .gitattributes um)."""
    checkpoint._LOCK.acquire()
    try:
        store = checkpoint._store(root)
        if not (store / "HEAD").exists():
            store.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", "--bare", str(store)], check=True)
        (store / "info").mkdir(exist_ok=True)
        (store / "info" / "exclude").write_text(checkpoint.EXCLUDE, encoding="utf-8")
        assert not (store / "info" / "attributes").exists()
        env = dict(os.environ, GIT_DIR=str(store), GIT_WORK_TREE=str(root), GIT_AUTHOR_NAME="x", GIT_AUTHOR_EMAIL="kern@localhost",
                   GIT_COMMITTER_NAME="x", GIT_COMMITTER_EMAIL="kern@localhost")

        def g(*a):
            return subprocess.run(["git", "-c", "core.autocrlf=false", *a], cwd=root, env=env, check=True,
                                  capture_output=True, text=True).stdout.strip()
        g("config", "core.bare", "false")
        g("add", "-A", "--", ".")
        c = g("commit-tree", g("write-tree"), "-m", "vor: alt")
        g("update-ref", f"refs/kern/{c}", c)
        return c
    finally:
        checkpoint._LOCK.release()


# ---------- Sicherungspunkte: ausgeschlossene Dateien ----------
@pytest.mark.parametrize("alt", [False, True])
def test_damals_ausgeschlossene_dateien_werden_nie_geloescht(root, alt):
    schreib(root, _gitignore=".env\ndaten/\n*.key\n!offen.key\n", a_txt="a\n", _env="GEHEIM=1\n", daten__kunden_db=b"\0db",
            sub___gitignore="/privat.txt\n", sub__privat_txt="p\n", sub__x_txt="x\n")
    cp = alter_punkt(root) if alt else checkpoint.create(root)
    vorher = stand(root)
    (root / "sub" / ".gitignore").unlink()
    schreib(root, _gitignore="", a_txt="neu\n", neu_txt="n\n")
    leg(root, "offen.key", "war nie ausgeschlossen")
    assert checkpoint.changed(root, cp) == [".gitignore", "a.txt", "neu.txt", "offen.key", "sub/.gitignore"]
    checkpoint.create(root)                       # jetzt sind sie mitgesichert – auch dann nicht löschen
    checkpoint.restore(root, cp)
    assert stand(root) == vorher
    assert checkpoint.changed(root, cp) == []
    neu = checkpoint.create(root)
    assert ".env" not in checkpoint._inhalt(root, neu)        # wieder ausgeschlossen: auch nicht mehr gesichert


def test_ausgeschlossener_ordner_der_sich_selbst_ausschliesst(root):
    """Die .gitignore solcher Ordner („*“) steht selbst nicht im Sicherungspunkt."""
    schreib(root, a_txt="a\n", lokal___gitignore="*\n", lokal__wichtig_txt="w\n", lokal__tief__b_txt="b\n")
    cp = checkpoint.create(root)
    (root / "lokal" / ".gitignore").unlink()
    leg(root, "a.txt", "b\n")
    assert checkpoint.restore(root, cp) == ["a.txt"]
    assert (root / "lokal/wichtig.txt").read_bytes() == b"w\n" and (root / "lokal/tief/b.txt").exists()


def test_viele_ausgeschlossene_dateien_neben_gesicherten(root):
    schreib(root, _gitignore="*.tmp\n", d__a_tmp="1", d__b_txt="2", e__c_tmp="3")
    leg(root, "ä ö/ü.tmp", "4")
    cp = checkpoint.create(root)
    assert checkpoint._unsaved(root, cp) == {"d/a.tmp", "e/c.tmp", "ä ö/ü.tmp"}
    (root / ".gitignore").unlink()
    leg(root, "e/neu.txt", "n")                                      # nicht ausgeschlossen: wird wieder entfernt
    assert checkpoint.restore(root, cp) == [".gitignore", "e/neu.txt"]
    assert (root / "e/c.tmp").exists() and (root / "ä ö/ü.tmp").exists()


# ---------- Sicherungspunkte: Inhalte unverändert ----------
ATTRIBUTE = ["* text=auto\n", "* text\n", "* text eol=lf\n", "* text eol=crlf\n", "* ident text=auto\n",
             "*.txt working-tree-encoding=UTF-16LE\n", "* crlf\n", "[attr]a text eol=lf\n* a\n"]


@pytest.mark.parametrize("attribute", ATTRIBUTE)
def test_inhalte_kommen_byte_fuer_byte_zurueck(root, attribute):
    schreib(root, _gitattributes=attribute, crlf_txt=b"eins\r\nzwei\r\n", lf_txt=b"eins\nzwei\n", gemischt_txt=b"a\r\nb\nc\rd",
            id_txt=b"$Id$ $Id: alt $\r\n", sub___gitattributes="* text eol=crlf\n", sub__x_txt=b"x\ny\r\n")
    leg(root, "bild.dat", BINAER)
    leg(root, "sub/bild2.dat", BINAER)
    vorher = stand(root)
    cp = checkpoint.create(root)
    assert checkpoint.changed(root, cp) == []
    for f in vorher:
        leg(root, f, b"kaputt")
    assert set(checkpoint.restore(root, cp)) == set(vorher)
    assert stand(root) == vorher and checkpoint.changed(root, cp) == []


@pytest.mark.parametrize("attribute", ATTRIBUTE[:5])
def test_alte_sicherungspunkte_bleiben_benutzbar(root, attribute):
    """Nur wirklich Geändertes wird zurückgesetzt – nicht jede Datei, deren Zeilenenden git damals umgewandelt hat."""
    schreib(root, _gitattributes=attribute, crlf_txt=b"eins\r\n", lf_txt=b"eins\n", a_txt=b"a\n", _gitignore=".env\n", _env="1")
    cp = alter_punkt(root)
    vorher = stand(root)
    assert checkpoint.changed(root, cp) == []
    neu = checkpoint.create(root)                                    # neue Art im selben Speicher
    leg(root, "a.txt", b"geaendert\n")
    leg(root, "neu.txt", b"n")
    assert checkpoint.changed(root, cp) == checkpoint.changed(root, neu) == ["a.txt", "neu.txt"]
    assert checkpoint.restore(root, cp, sicher=checkpoint.create(root)) == ["a.txt", "neu.txt"]
    jetzt = stand(root)
    assert jetzt.pop("a.txt").replace(b"\r\n", b"\n") == b"a\n"      # mehr weiß der alte Sicherungspunkt nicht
    vorher.pop("a.txt")
    assert jetzt == vorher
    assert checkpoint.changed(root, cp) == [] and checkpoint.create(root)
    anderes = root.parent / "q"
    anderes.mkdir()
    c2 = checkpoint.create(anderes)                                  # danach ein anderes Projekt: ohne Nachwirkung
    assert c2 and checkpoint.changed(anderes, c2) == []


# ---------- Zurücksetzen: Ordner, Verknüpfungen, Schreibweisen ----------
def test_datei_und_ordner_vertauscht(root):
    schreib(root, x="datei\n", y__a_txt="a\n", y__b_txt="b\n", rest_txt="r\n")
    cp, vorher = checkpoint.create(root), stand(root)
    (root / "x").unlink()
    schreib(root, x__neu__c_txt="c\n")
    for n in ("a.txt", "b.txt"):
        (root / "y" / n).unlink()
    (root / "y").rmdir()
    leg(root, "y", "jetzt Datei\n")
    nachher, sicher = stand(root), checkpoint.create(root)
    files = checkpoint.restore(root, cp, sicher=sicher)
    assert stand(root) == vorher and set(files) == {"x", "x/neu/c.txt", "y", "y/a.txt", "y/b.txt"}
    assert checkpoint.restore(root, sicher, set(files), checkpoint.create(root))
    assert stand(root) == nachher                                    # und wieder zurück


def test_ordner_mit_ungesichertem_inhalt_wird_nicht_ersetzt(root):
    """Früher eine Datei, jetzt ein Ordner, in dem auch ausgeschlossene Dateien liegen: nicht wegwerfen."""
    schreib(root, x="datei\n", _gitignore="*.geheim\n")
    cp = checkpoint.create(root)
    (root / "x").unlink()
    schreib(root, x__neu_txt="n\n", x__a_geheim="g\n")
    files = checkpoint.restore(root, cp, sicher=checkpoint.create(root))
    assert (root / "x" / "a.geheim").read_bytes() == b"g\n" and "x" not in files


def test_ausgeschlossene_datei_wird_vor_dem_ueberschreiben_gesichert(root):
    """Damals gesichert, inzwischen ausgeschlossen und weiterbearbeitet: nur mit Sicherung ersetzen."""
    schreib(root, konfig_ini="alt\n")
    cp = checkpoint.create(root)
    (root / "konfig.ini").unlink()
    leg(root, ".gitignore", "konfig.ini\n")
    checkpoint.create(root)
    leg(root, "konfig.ini", "vom Nutzer\n")
    assert checkpoint.restore(root, cp, {"konfig.ini"}, checkpoint.create(root)) == []
    assert (root / "konfig.ini").read_bytes() == b"vom Nutzer\n"
    sicher = checkpoint.create(root, dazu={"konfig.ini"})
    assert checkpoint.restore(root, cp, {"konfig.ini"}, sicher) == ["konfig.ini"]
    assert (root / "konfig.ini").read_bytes() == b"alt\n"
    checkpoint.restore(root, sicher, {"konfig.ini"}, checkpoint.create(root))
    assert (root / "konfig.ini").read_bytes() == b"vom Nutzer\n"


def test_aenderung_nach_der_sicherung_bleibt(root):
    schreib(root, a_txt="1\n", b_txt="1\n")
    cp = checkpoint.create(root)
    schreib(root, a_txt="2\n", b_txt="2\n")
    sicher = checkpoint.create(root)
    leg(root, "b.txt", "gerade getippt\n")
    assert checkpoint.restore(root, cp, sicher=sicher) == ["a.txt"]
    assert (root / "b.txt").read_bytes() == b"gerade getippt\n"


def test_gesperrte_datei_haelt_die_anderen_nicht_auf(root, monkeypatch):
    schreib(root, a_txt="1\n", b_txt="1\n", c_txt="1\n")
    cp = checkpoint.create(root)
    schreib(root, a_txt="2\n", b_txt="2\n", c_txt="2\n", neu_txt="n\n")
    orig = checkpoint._snapshot
    monkeypatch.setattr(checkpoint, "_snapshot", lambda r: orig(r) + ["b.txt"])        # nicht lesbar
    sicher = checkpoint.create(root)
    assert checkpoint.restore(root, cp, sicher=sicher) == ["a.txt", "c.txt", "neu.txt"]
    assert (root / "b.txt").read_bytes() == b"2\n" and not (root / "neu.txt").exists()


def test_nicht_loeschbare_datei_wird_nicht_als_erledigt_gemeldet(root, monkeypatch):
    schreib(root, a_txt="1\n")
    cp = checkpoint.create(root)
    schreib(root, a_txt="2\n", neu_txt="n\n")
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError(13, "gesperrt"))
                        if self.name == "neu.txt" else os.unlink(self) if os.path.lexists(self) else None)
    assert checkpoint.restore(root, cp) == ["a.txt"] and (root / "neu.txt").exists()


def test_schreibgeschuetzte_dateien(root):
    schreib(root, a_txt="1\n")
    cp = checkpoint.create(root)
    leg(root, "a.txt", "2\n").chmod(0o444)
    leg(root, "neu.txt", "2\n").chmod(0o444)
    assert checkpoint.restore(root, cp) == ["a.txt", "neu.txt"]
    assert (root / "a.txt").read_bytes() == b"1\n" and not (root / "neu.txt").exists()


@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows Rechte")
def test_verknuepfungen_nur_selbst_entfernen(root, tmp_path):
    draussen = tmp_path / "draussen"
    schreib(root, a_txt="wichtig\n", d__b_txt="b\n")
    schreib(draussen, b_txt="fremd\n")
    cp = checkpoint.create(root)
    (root / "link").symlink_to("a.txt")                # neu: zeigt auf eine unveränderte Projektdatei
    (root / "d" / "b.txt").unlink()
    (root / "d").rmdir()
    (root / "d").symlink_to(draussen)                  # statt des Ordners eine Verknüpfung nach außen
    checkpoint.restore(root, cp)
    assert (root / "a.txt").read_bytes() == b"wichtig\n" and not (root / "link").is_symlink()
    assert (draussen / "b.txt").read_bytes() == b"fremd\n"
    assert not (root / "d").is_symlink() and (root / "d" / "b.txt").read_bytes() == b"b\n"


def test_nur_andere_schreibweise_loescht_nichts(root):
    """Ohne Unterscheidung von Groß/Klein sind beide Namen dieselbe Datei (hier mit einem harten Link nachgestellt)."""
    schreib(root, Util_py="alt\n", b_txt="b\n")
    if (root / "UTIL.PY").exists():
        pytest.skip("Dateisystem unterscheidet Groß/Klein nicht – dort gibt es keinen zweiten Namen")
    cp = checkpoint.create(root)
    os.link(root / "Util.py", root / "util.py")
    checkpoint.restore(root, cp)
    assert (root / "Util.py").read_bytes() == b"alt\n"


def test_umbenannte_und_binaere_dateien(root):
    leg(root, "alt/bild.png", BINAER)
    cp = checkpoint.create(root)
    (root / "neu").mkdir()
    (root / "alt/bild.png").rename(root / "neu/bild.png")
    assert checkpoint.restore(root, cp) == ["alt/bild.png", "neu/bild.png"]
    assert stand(root) == {"alt/bild.png": BINAER}


def test_liegengebliebene_sperrdatei(root):
    leg(root, "a.txt", "1")
    assert checkpoint.create(root)
    sperre = checkpoint._store(root) / "index-roh.lock"
    sperre.write_text("")
    leg(root, "a.txt", "2")
    os.utime(sperre, (time.time() - checkpoint.LOCK_ALT - 5,) * 2)
    cp = checkpoint.create(root)
    assert cp and not sperre.exists() and checkpoint.changed(root, cp) == []


# ---------- Alte Sicherungspunkte endgültig entfernen ----------
def test_geloeschte_sicherungspunkte_verschwinden_wirklich(root, monkeypatch):
    monkeypatch.setattr(checkpoint, "KEEP", 3)
    starts = []
    echt = checkpoint.threading.Thread

    def faden(*a, target=None, args=(), **kw):          # unter Windows startet auch subprocess Threads
        if getattr(target, "__module__", "") != checkpoint.__name__:
            return echt(*a, target=target, args=args, **kw)
        return type("T", (), {"start": lambda self: starts.append((target, args))})()
    monkeypatch.setattr(checkpoint.threading, "Thread", faden)
    schreib(root, a_txt="a\n", geheim_txt="erfundenes-geheimnis\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-01-01T00:00:00Z")
    alt = alter_punkt(root)
    blob = checkpoint._git(root, "rev-parse", alt + ":geheim.txt").strip()
    (root / "geheim.txt").unlink()
    punkte = []
    for i in range(4):
        leg(root, "a.txt", f"{i}\n")
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"2026-01-0{i + 2}T00:00:00Z")
        punkte.append(checkpoint.create(root))
    assert len(starts) == 1                                          # höchstens einmal am Tag
    leg(root, "b.txt", "vorgemerkt\n")
    checkpoint.changed(root, punkte[-1])                             # steht nur im Index
    for f in (checkpoint._store(root) / "objects").rglob("*"):
        if f.is_file():
            os.chmod(f, 0o644)
            os.utime(f, (time.time() - 7200,) * 2)
    starts[0][0](*starts[0][1])
    with pytest.raises(checkpoint.CheckpointError):
        checkpoint._git(root, "cat-file", "-e", blob)
    with pytest.raises(checkpoint.CheckpointError, match="nicht mehr vorhanden"):
        checkpoint.restore(root, alt)
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    neu = checkpoint.create(root)
    (checkpoint._store(root) / "index").unlink()                     # der alte Index darf auf Entferntes zeigen
    checkpoint._git(root, "fsck", "--full")
    for i, cp in enumerate(punkte[1:], 1):
        if i > 1:                                                    # KEEP = 3
            checkpoint.restore(root, cp)
            assert (root / "a.txt").read_text() == f"{i}\n"
    checkpoint.restore(root, neu)
    assert (root / "b.txt").read_bytes() == b"vorgemerkt\n"


# ---------- Ganze App ----------
def schreibe(path, text):
    return ("write_file", {"path": path, "content": text})


def befehl(code):
    return ("run_command", {"command": f'"{sys.executable}" -c "{code}"'})


@pytest.fixture
def app(tmp_path, root):
    for n in ("a", "b", "eigen"):
        leg(root, f"{n}.txt", f"{n}0\n")
    a = App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, chat_project=True))
    a.project = Project(str(root))
    a.project.refresh()
    a.indexing = False
    a.backend = FakeBackend([])
    a.agent = a._make_agent(a.project)
    a.root = root
    return a


def auftrag(app, *script):
    app.backend.script += [*script, "Fertig."]
    app.agent.run_turn("Mach das")
    return app.agent.turn_id


def ereignis(app, art):
    return [e for e in app.bus.log if e["type"] == art][-1]


def neu_laden(app):
    """Unterhaltung speichern und wie nach einem Neustart wieder öffnen."""
    app.save_session()
    app.agent = app._make_agent(app.project, app.sessions.load(app.session_id))


def test_rueckgaengig_ohne_spaetere_aenderung_ist_ein_klick(app):
    vorher = stand(app.root)
    t = auftrag(app, schreibe("a.txt", "a1\n"), schreibe("neu.txt", "neu\n"))
    neu_laden(app)
    assert sorted(app.undo(t)["files"]) == ["a.txt", "neu.txt"] and stand(app.root) == vorher
    assert ereignis(app, "undone")["zurueck"]


def test_rueckgaengig_fragt_bei_spaeteren_aenderungen_und_laesst_sich_aufheben(app):
    t1 = auftrag(app, schreibe("a.txt", "a1\n"), schreibe("b.txt", "b1\n"), schreibe("neu.txt", "neu\n"))
    auftrag(app, schreibe("a.txt", "a2\n"))                         # späterer Auftrag
    leg(app.root, "neu.txt", "neu\nvom Nutzer erweitert\n")
    neu_laden(app)
    vorher = stand(app.root)
    r = app.undo(t1)
    assert r["frage"] == ["a.txt", "neu.txt"] and not r["unbekannt"] and stand(app.root) == vorher
    leg(app.root, "b.txt", "noch etwas\n")                          # nach der Rückfrage: neu fragen
    assert app.undo(t1, r["frage"])["frage"] == ["a.txt", "b.txt", "neu.txt"]
    vorher = stand(app.root)
    app.undo(t1, ["a.txt", "b.txt", "neu.txt"])
    assert stand(app.root) == {"a.txt": b"a0\n", "b.txt": b"b0\n", "eigen.txt": b"eigen0\n"}
    neu_laden(app)                                                  # „Doch wiederherstellen“ übersteht den Neustart
    app.undo_zurueck(t1)
    assert stand(app.root) == vorher
    with pytest.raises(ValueError, match="nicht mehr aufheben"):
        app.undo_zurueck(t1)
    assert app.undo(t1)["frage"]                                    # die Karte gilt wieder


def test_doch_wiederherstellen_ueberschreibt_nichts_neues(app):
    t = auftrag(app, schreibe("a.txt", "a1\n"), schreibe("b.txt", "b1\n"))
    app.undo(t)
    leg(app.root, "a.txt", "inzwischen\n")
    assert app.undo_zurueck(t)["files"] == ["b.txt"]
    assert (app.root / "a.txt").read_bytes() == b"inzwischen\n"
    assert "a.txt" in ereignis(app, "undone_zurueck")["fehler"][0]


def test_rueckgaengig_bei_aelterer_unterhaltung_fragt_einmal(app):
    t = auftrag(app, schreibe("a.txt", "a1\n"))
    app.agent.turn_changes[t].nachher = None
    r = app.undo(t)
    assert r == {"files": [], "frage": ["a.txt"], "unbekannt": True}
    assert app.undo(t, r["frage"])["files"] == ["a.txt"]


def test_abgelehnter_abschnitt_gilt_nicht_als_spaetere_aenderung(app):
    leg(app.root, "a.txt", "1\n2\n3\n4\n5\n6\n7\n8\n9\n")
    app.project.refresh()
    t = auftrag(app, schreibe("a.txt", "eins\n2\n3\n4\n5\n6\n7\n8\nneun\n"))
    h = app.agent.turn_changes[t].hunks(app.project, "a.txt")
    app.agent.reject_hunk(t, "a.txt", 0, h[0])
    assert app.undo(t)["files"] == ["a.txt"]


def test_fehler_bei_einer_datei_haelt_die_anderen_nicht_auf(app):
    t = auftrag(app, schreibe("neu/x.txt", "x\n"), schreibe("a.txt", "a1\n"), schreibe("b.txt", "b1\n"))
    (app.root / "neu" / "x.txt").unlink()
    leg(app.root, "neu/x.txt/drin.txt", "Nutzer\n")                 # jetzt ein Ordner
    r = app.undo(t, app.undo(t)["frage"])
    assert sorted(r["files"]) == ["a.txt", "b.txt"] and (app.root / "neu/x.txt/drin.txt").exists()
    ev = ereignis(app, "undone")
    assert len(ev["fehler"]) == 1 and "neu/x.txt" in ev["fehler"][0] and "Ordner" in ev["fehler"][0]
    app.undo_zurueck(t)
    assert (app.root / "a.txt").read_bytes() == b"a1\n"


@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows Rechte")
def test_rueckgaengig_schreibt_nicht_durch_eine_verknuepfung(app):
    t = auftrag(app, schreibe("a.txt", "a1\n"))
    (app.root / "a.txt").unlink()
    (app.root / "a.txt").symlink_to("eigen.txt")
    with pytest.raises(ValueError, match="Verknüpfung"):
        app.undo(t, ["a.txt"])
    assert (app.root / "eigen.txt").read_bytes() == b"eigen0\n"


def test_stand_vor_der_aufgabe_betrifft_nur_diesen_auftrag(app):
    t1 = auftrag(app, schreibe("a.txt", "a1\n"),
                 befehl("open('b.txt','w').write('b1'); open('erzeugt.txt','w').write('x'); open('c.txt','w').write('c')"))
    karte = ereignis(app, "checkpoint")
    auftrag(app, schreibe("spaeter.txt", "s\n"), schreibe("erzeugt.txt", "x2\n"))
    leg(app.root, "nutzer.txt", "eigene Arbeit\n")
    leg(app.root, "a.txt", "a1\nergaenzt\n")
    leg(app.root, "eigen.txt", "eigen1\n")
    neu_laden(app)
    vorher = stand(app.root)
    plan = app.checkpoint_restore(karte["id"])["plan"]
    assert plan == {"files": ["a.txt", "b.txt", "c.txt", "erzeugt.txt"], "spaeter": ["a.txt", "erzeugt.txt"],
                    "bleibt": ["eigen.txt", "nutzer.txt", "spaeter.txt"]}
    assert stand(app.root) == vorher                                # nur Vorschau
    leg(app.root, "b.txt", "doch noch getippt")
    with pytest.raises(ValueError, match="Inzwischen"):
        app.checkpoint_restore(karte["id"], plan)
    vorher = stand(app.root)
    plan = app.checkpoint_restore(karte["id"])["plan"]
    assert plan["spaeter"] == ["a.txt", "b.txt", "erzeugt.txt"]
    r = app.checkpoint_restore(karte["id"], plan)
    assert r == {"files": plan["files"], "offen": []} and ereignis(app, "checkpoint_restored")["turn"] == t1
    assert stand(app.root) == {"a.txt": b"a0\n", "b.txt": b"b0\n", "eigen.txt": b"eigen1\n", "nutzer.txt": b"eigene Arbeit\n",
                               "spaeter.txt": b"s\n"}
    app.rewind_undo(ereignis(app, "rewound")["id"])
    assert stand(app.root) == vorher                                # „Doch wiederherstellen“ bringt alles zurück


def test_stand_vor_der_aufgabe_ohne_bekanntes_ende(app, monkeypatch):
    auftrag(app, befehl("open('b.txt','w').write('b1')"))
    karte = ereignis(app, "checkpoint")
    leg(app.root, "nutzer.txt", "eigene Arbeit\n")
    monkeypatch.setattr(app.bus, "log", [e for e in app.bus.log if e["type"] != "savepoint"])      # älterer Chat
    assert app.checkpoint_restore(karte["id"])["plan"] == {"files": ["b.txt"], "spaeter": ["b.txt"], "bleibt": ["nutzer.txt"]}


def test_stand_vor_der_aufgabe_sichert_auch_ausgeschlossenes(app):
    """Datei war gesichert, wurde gelöscht, ist jetzt ausgeschlossen und neu angelegt: fragen und zurückholbar halten."""
    auftrag(app, befehl("import pathlib; pathlib.Path('b.txt').unlink(); open('.gitignore','w').write('b.txt')"))
    karte = ereignis(app, "checkpoint")
    leg(app.root, "b.txt", "vom Nutzer\n")
    vorher = stand(app.root)
    plan = app.checkpoint_restore(karte["id"])["plan"]
    assert plan["files"] == [".gitignore", "b.txt"] and plan["spaeter"] == ["b.txt"]
    app.checkpoint_restore(karte["id"], plan)
    assert (app.root / "b.txt").read_bytes() == b"b0\n" and not (app.root / ".gitignore").exists()
    app.rewind_undo(ereignis(app, "rewound")["id"])
    assert stand(app.root) == vorher


def test_ohne_sicherung_wird_nichts_zurueckgesetzt(app, monkeypatch):
    auftrag(app, befehl("open('b.txt','w').write('b1')"))
    karte = ereignis(app, "checkpoint")
    plan = app.checkpoint_restore(karte["id"])["plan"]
    monkeypatch.setattr(checkpoint, "create", lambda *a, **k: None)
    with pytest.raises(ValueError, match="nicht sichern"):
        app.checkpoint_restore(karte["id"], plan)
    assert (app.root / "b.txt").read_bytes() == b"b1"


# ---------- Verschieben ----------
@pytest.fixture
def werkzeug(tmp_path, root):
    p = Project(str(root))
    fragen = []
    tb = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda art, d: fragen.append((art, d)) or "ja", lambda: False)
    tb.fragen = fragen
    return tb


@pytest.mark.parametrize("ziel,inhalt", [("geheim.txt", b"nicht im Index\n"), ("bild.dat", b"\0\1"), ("ordner.md", None)])
def test_verschieben_ueberschreibt_nichts_vorhandenes(root, werkzeug, ziel, inhalt):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    werkzeug.project.is_git = True
    schreib(root, _gitignore="geheim.txt\n", a_md="x\n")
    leg(root, ziel if inhalt is not None else ziel + "/x.txt", inhalt or b"x")
    werkzeug.project.refresh()
    vorher = stand(root)
    r = werkzeug.run("move_file", {"source": "a.md", "target": ziel})
    assert not r.ok and "already exists" in r.text and stand(root) == vorher


def test_verschieben_prueft_nach_der_rueckfrage_noch_einmal(root, werkzeug):
    leg(root, "a.py", "x = 1\n")
    werkzeug.project.refresh()
    werkzeug.settings.values["permission_mode"] = "fragen"
    werkzeug.ask = lambda art, d: leg(root, "neu.py", "gerade angelegt\n") and "ja"
    r = werkzeug.run("move_file", {"source": "a.py", "target": "neu.py"})
    assert not r.ok and stand(root) == {"a.py": b"x = 1\n", "neu.py": b"gerade angelegt\n"}


def test_nur_gross_klein_umbenennen_behaelt_die_datei(root, werkzeug, monkeypatch):
    """Wie auf NTFS: Beide Schreibweisen führen zur selben Datei."""
    leg(root, "Util.py", "x = 1\n")
    leg(root, "b.py", "from Util import x\n")
    p = werkzeug.project
    p.refresh()
    echt = p.resolve

    def ohne_unterschied(rel):
        q = echt(rel)
        da = {k.name.lower(): k for k in q.parent.iterdir()} if q.parent.is_dir() else {}
        return da.get(q.name.lower(), q)
    monkeypatch.setattr(p, "resolve", ohne_unterschied)
    r = werkzeug.run("move_file", {"source": "Util.py", "target": "util.py"})
    assert r.ok, r.text
    assert stand(root) == {"util.py": b"x = 1\n", "b.py": b"from util import x\n"}
    werkzeug.changes.merken(p)
    assert werkzeug.changes.spaeter(p) == []
    werkzeug.changes.undo(p)
    assert stand(root) == {"Util.py": b"x = 1\n", "b.py": b"from Util import x\n"} and not werkzeug.changes.fehler
    werkzeug.changes.wieder(p)
    assert {k.lower(): v for k, v in stand(root).items()} == {"util.py": b"x = 1\n", "b.py": b"from util import x\n"}
    werkzeug.run("restore_file", {"path": "util.py"})
    assert len(stand(root)) == 2                                     # nicht gelöscht


# ---------- Netzpfade ----------
FREMD = ["//angreifer.example/s/x", r"\\angreifer.example\s\x", r"\\?\UNC\angreifer.example\s\x", "//?/UNC/angreifer.example/s/x",
         r"\\.\pipe\x", r"\\?\C:\x", r"\??\UNC\angreifer.example\s", "./" + "//angreifer.example/s/x", "/\\angreifer.example/s",
         " //angreifer.example/s/x", "p///angreifer.example/s/x"]


@pytest.fixture
def beruehrt(monkeypatch):
    """Schreibt mit, welche Pfade nachgesehen werden."""
    orte = []
    for name in ("resolve", "exists", "stat", "is_file", "is_dir"):
        echt = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *a, _e=echt, **k: (orte.append(str(self)), _e(self, *a, **k))[1])
    for name in ("lstat", "stat"):
        echt = getattr(os, name)
        monkeypatch.setattr(os, name, lambda p, *a, _e=echt, **k: (orte.append(str(p)), _e(p, *a, **k))[1])
    return orte


@pytest.mark.parametrize("pfad", FREMD)
def test_netzpfade_werden_vor_jedem_zugriff_abgelehnt(root, werkzeug, beruehrt, pfad):
    leg(root, "a.py", "x = 1\n")
    werkzeug.project.refresh()
    beruehrt.clear()
    for name, args in [("read_file", {"path": pfad}), ("search", {"pattern": "x", "path": pfad}),
                       ("edit_file", {"path": pfad, "old_text": "x", "new_text": "y"}),
                       ("write_file", {"path": pfad, "content": "x"}), ("restore_file", {"path": pfad}),
                       ("move_file", {"source": pfad, "target": "b.py"}), ("move_file", {"source": "a.py", "target": pfad}),
                       ("rename_symbol", {"old_name": "x", "new_name": "y", "path": pfad}),
                       ("rename_parameter", {"function": "f", "old_name": "x", "new_name": "y", "path": pfad}),
                       ("view_page", {"page": pfad})]:
        r = werkzeug.run(name, args)
        assert not r.ok, name
        if name != "view_page":
            assert "außerhalb" in r.text, (name, r.text)
    assert not [o for o in beruehrt if "angreifer" in o or "pipe" in o]
    assert stand(root) == {"a.py": b"x = 1\n"}


def test_netzpfade_in_befehlen(root, beruehrt):
    assert guard.check("copy a.txt //angreifer.example/s/y", root)[0] == "ask"
    assert guard.check(r"del \\angreifer.example\s\y", root)[0] == "block"
    assert guard.check(r"cd \\angreifer.example\s && del x", root)[0] == "block"
    adapt_command("type p///angreifer.example/s/x", root)
    assert not [o for o in beruehrt if "angreifer" in o]
    assert guard.check("del a.txt", root)[0] == "ok"


def test_netzpfad_in_der_schlussantwort(app, beruehrt):
    assert app.agent._claimed_missing_files("Siehe //angreifer.example/s/x.py und fehlt.py") == ["fehlt.py"]
    assert not [o for o in beruehrt if "angreifer" in o]


def test_netzpfade_erreichen_git_nicht(root, monkeypatch):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    leg(root, "a.txt", "a\n")
    aufrufe = []
    echt = gitchat.git
    monkeypatch.setattr(gitchat, "git", lambda r, *a, **k: (aufrufe.append(a), echt(r, *a, **k))[1])
    monkeypatch.setattr(gitchat, "has_commits", lambda r: True)
    for f in (lambda: gitchat.diff(root, "//angreifer.example/s"), lambda: gitchat.log(root, 5, r"\\angreifer.example\s"),
              lambda: gitchat.diff(root, ref="//angreifer.example/s")):
        with pytest.raises(gitchat.GitError):
            f()
    assert not aufrufe


def test_netzpfade_aus_linter_und_sprachserver(root, beruehrt):
    assert lint._rel(root, "//angreifer.example/s/x.py") == "//angreifer.example/s/x.py"
    client = object.__new__(sprachserver.LspClient)
    client.root = root
    assert client._rel("file:////angreifer.example/s/x.py") is None
    assert client._rel((root / "a.py").as_uri()) == "a.py"
    assert not [o for o in beruehrt if "angreifer" in o]


def test_projekt_auf_einem_netzlaufwerk():
    r = r"\\Server\Daten\proj"
    for p in (r"\\server\daten\proj\a.py", "//server/daten/proj/x/a.py", r"\\Server\Daten\proj", "x/a.py", "a.py"):
        assert not netzpfad(p, r), p
    for p in (r"\\server\daten\proj2\a.py", r"\\server\daten\proj\..\x", r"\\anderer\daten\proj\a", r"\\?\UNC\server\daten\proj\a"):
        assert netzpfad(p, r), p


@pytest.mark.parametrize("pfad,ok", [("C:geheim.txt", False), ("C:", False), ("z:x/y", False), ("x:strom", False), ("NUL", False),
                                     ("sub/con", False), ("COM1:", False), ("con.txt", True), ("a.py", True), ("sub/nul.py", True),
                                     (r"C:\x\a.py", True), ("console", True)])
def test_windows_schreibweisen(root, monkeypatch, pfad, ok):
    """Unter Linux nachgestellt: „C:\\…“ entscheidet dort wie bisher das Auflösen, der Rest rein der Text."""
    if os.name == "nt" and pfad.startswith("C:\\"):
        pytest.skip("liegt dort wirklich außerhalb")
    monkeypatch.setattr(project_mod, "_WINDOWS", True)
    p = Project(str(root))
    if ok:
        p.resolve(pfad)
    else:
        with pytest.raises(ValueError, match="außerhalb"):
            p.resolve(pfad)


# ---------- Verknüpfungen nach draußen ----------
@pytest.mark.skipif(os.name == "nt", reason="Verknüpfungen brauchen unter Windows Rechte")
@pytest.mark.parametrize("mit_git", [False, True])
def test_verknuepfte_dateien_von_draussen_bleiben_draussen(root, werkzeug, tmp_path, monkeypatch, mit_git):
    fremd = leg(tmp_path / "fremd", "settings.py", "GEHEIM = 'erfundener-wert'\n")
    leg(root, "echt.py", "ECHT = 1\n")
    leg(root, "sub/x.py", "X = 1\n")
    (root / "cfg.py").symlink_to(fremd)
    (root / "relativ.py").symlink_to("../fremd/settings.py")
    (root / "kette.py").symlink_to("cfg.py")
    (root / "netz.py").symlink_to("//angreifer.example/s/x.py")
    (root / "innen.py").symlink_to("echt.py")
    (root / "innen_absolut.py").symlink_to(root / "sub" / "x.py")
    p = werkzeug.project
    if mit_git:
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        (root / "sub" / "x.py").unlink()                            # versionierter Ordner wird zur Verknüpfung
        (root / "sub").rmdir()
        (root / "innen_absolut.py").unlink()
        leg(tmp_path / "fremd", "x.py", "GEHEIM2 = 'erfundener-wert'\n")
        (root / "sub").symlink_to(tmp_path / "fremd")
        p.is_git = True
    p.refresh()
    assert set(p.files) == {"echt.py", "innen.py"} | (set() if mit_git else {"innen_absolut.py", "sub/x.py"})
    assert "erfundener" not in p.repo_map(9999) and "erfundener" not in erwaehnung.block(root, list(p.files), 9999)[0]
    monkeypatch.setattr("kern.tools.shutil.which", lambda n: None)
    assert "erfundener-wert'" not in werkzeug.run("search", {"pattern": "GEHEIM"}).text
    for f in ("cfg.py", "kette.py", "netz.py", str(root / "cfg.py")):
        with pytest.raises(ValueError, match="außerhalb"):
            p.resolve(f)
    assert p.resolve("innen.py") == root / "echt.py"


@pytest.mark.parametrize("fehler", [False, True])
def test_every_overwritten_file_can_be_brought_back(app, monkeypatch, fehler):
    """Überschrieben, aber danach nicht genau wie im Sicherungspunkt (Formatierer, alte Punkte, Abbruch mittendrin):
    „Doch wiederherstellen“ muss trotzdem angeboten werden und jede dieser Dateien zurückholen."""
    a, root = app, app.root
    for n in "ab":
        (root / f"{n}.txt").write_bytes(b"alt\n")
    a.bus.publish({"type": "turn_start", "turn": "t1", "text": "x"})
    a.bus.publish({"type": "savepoint", "turn": "t1", "start": checkpoint.create(root, "vor")})
    for n in "ab":
        (root / f"{n}.txt").write_bytes(b"vom Auftrag\n")
    a.bus.publish({"type": "savepoint", "turn": "t1", "end": checkpoint.create(root, "nach")})
    a.bus.publish({"type": "turn_end", "turn": "t1"})
    for n in "ab":
        (root / f"{n}.txt").write_bytes(b"WICHTIG vom Nutzer\n")
    echt = checkpoint.restore

    def gestoert(r, cp, only=None, sicher=""):
        echt(r, cp, only, sicher)
        (root / "a.txt").write_bytes(b"alt, neu formatiert\n")
        if fehler:
            raise checkpoint.CheckpointError("mittendrin")
        return ["b.txt"]
    monkeypatch.setattr(checkpoint, "restore", gestoert)
    r = a.rewind("t1", True, False, seen=a.rewind_info("t1")["files"])
    assert r["files"] == ["a.txt", "b.txt"]
    monkeypatch.setattr(checkpoint, "restore", echt)
    karte = [e for e in a.bus.log if e["type"] == "rewound"][-1]
    a.rewind_undo(karte["id"])
    assert {(root / f"{n}.txt").read_bytes() for n in "ab"} == {b"WICHTIG vom Nutzer\n"}


@pytest.mark.parametrize("vorher_datei", [True, False])
def test_rueckgaengig_wenn_aus_datei_ordner_wurde(tmp_path, vorher_datei):
    """Datei „x“ wird zum Ordner „x/“ (oder umgekehrt): „Rückgängig“ und „Doch wiederherstellen“ gehen trotzdem."""
    from kern.tools import ChangeSet
    p, cs = Project(str(tmp_path)), ChangeSet()

    def datei():
        (tmp_path / "x").write_bytes(b"datei")

    def ordner():
        (tmp_path / "x" / "tief").mkdir(parents=True)
        (tmp_path / "x" / "tief" / "a").write_bytes(b"innen")

    def weg():
        for f in ("x/tief/a", "x"):
            if (tmp_path / f).is_file():
                (tmp_path / f).unlink()
        for d in ("x/tief", "x"):
            if (tmp_path / d).is_dir():
                (tmp_path / d).rmdir()
    anfang, ende = (datei, ordner) if vorher_datei else (ordner, datei)
    anfang()
    cs.originals = {"x": b"datei", "x/tief/a": None} if vorher_datei else {"x": None, "x/tief/a": b"innen"}
    weg()
    ende()
    cs.merken(p)
    assert sorted(cs.undo(p)) == ["x", "x/tief/a"] and not cs.fehler
    assert (tmp_path / "x").is_file() == vorher_datei and (tmp_path / "x/tief/a").is_file() != vorher_datei
    assert cs.wieder(p) == ["x", "x/tief/a"] and not cs.fehler
    assert (tmp_path / "x").is_file() != vorher_datei and (tmp_path / "x/tief/a").is_file() == vorher_datei


def test_rueckgaengig_laesst_fremde_dateien_im_neuen_ordner(tmp_path):
    from kern.tools import ChangeSet
    p, cs = Project(str(tmp_path)), ChangeSet(originals={"x": b"datei"})
    (tmp_path / "x" / "y").mkdir(parents=True)
    (tmp_path / "x" / "y" / "fremd.txt").write_text("bleibt", encoding="utf-8")
    assert cs.undo(p) == [] and "ist jetzt ein Ordner" in cs.fehler[0]
    assert (tmp_path / "x" / "y" / "fremd.txt").read_text(encoding="utf-8") == "bleibt"


@pytest.mark.skipif(os.name == "nt", reason="Ausführungsrecht gibt es nur unter Linux und macOS")
def test_ausfuehrungsrecht_bleibt(tmp_path):
    from kern.tools import ChangeSet
    f = tmp_path / "start.sh"
    f.write_text("#!/bin/sh\n", encoding="utf-8")
    f.chmod(0o755)
    p, cs = Project(str(tmp_path)), ChangeSet()
    cs.remember(p, "start.sh")
    f.unlink()
    cs.merken(p)
    cs.undo(p)
    assert f.stat().st_mode & 0o777 == 0o755
    f.chmod(0o700)
    cs.wieder(p)
    assert not f.exists()
    cs.undo(p)
    assert f.stat().st_mode & 0o777 == 0o700
