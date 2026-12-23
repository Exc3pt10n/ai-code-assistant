"""Projektgrenze und Schutz vor Datenverlust: Sicherungspunkte, „Rückgängig“, Verschieben, Netzpfade, Verknüpfungen."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint  # noqa: E402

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


# ---------- Alte Sicherungspunkte endgültig entfernen ----------
def test_geloeschte_sicherungspunkte_verschwinden_wirklich(root, monkeypatch):
    monkeypatch.setattr(checkpoint, "KEEP", 3)
    starts = []
    monkeypatch.setattr(checkpoint.threading, "Thread", lambda target, args, daemon: type("T", (), {
        "start": lambda self: starts.append((target, args))})())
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
