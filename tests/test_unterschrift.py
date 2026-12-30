"""Unterschrift für Updates: Rechnung (RFC 8032), Updater, Freigabe durch den Herausgeber."""
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from kern import freigeben, geheim, github, server, unterschrift, updater

COMMIT = "ab" * 20
PRIVAT = bytes(range(32))
OEFF = unterschrift.oeffentlich(PRIVAT).hex()

# RFC 8032, Abschnitt 7.1: Schlüssel, öffentlicher Schlüssel, Inhalt, Unterschrift
RFC = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


@pytest.mark.parametrize("privat,oeff,inhalt,erwartet", RFC)
def test_rechnung_nach_rfc_8032(privat, oeff, inhalt, erwartet):
    privat, oeff, inhalt, erwartet = map(bytes.fromhex, (privat, oeff, inhalt, erwartet))
    assert unterschrift.oeffentlich(privat) == oeff and unterschrift.unterschreiben(privat, inhalt) == erwartet
    assert unterschrift.pruefen(oeff, inhalt, erwartet)
    assert not unterschrift.pruefen(oeff, inhalt + b"x", erwartet)
    for i in (0, 31, 32, 63):
        falsch = bytearray(erwartet)
        falsch[i] ^= 1
        assert not unterschrift.pruefen(oeff, inhalt, bytes(falsch))
    # dieselbe Unterschrift mit S + L ist laut RFC ungültig
    s = int.from_bytes(erwartet[32:], "little") + unterschrift._L
    assert not unterschrift.pruefen(oeff, inhalt, erwartet[:32] + s.to_bytes(32, "little"))
    assert not unterschrift.pruefen(oeff[:31], inhalt, erwartet) and not unterschrift.pruefen(oeff, inhalt, b"")


def test_hinterlegte_schluessel_sind_gueltig():
    assert unterschrift.OEFFENTLICH                 # ohne Eintrag prüfte der Updater keine Unterschrift mehr
    for k in unterschrift.OEFFENTLICH:
        assert re.fullmatch(r"[0-9a-f]{64}", k)
        p = unterschrift._entpacken(bytes.fromhex(k))
        assert p and unterschrift._gleich(unterschrift._mal(unterschrift._L, p), (0, 1, 1, 0))


@pytest.mark.skipif(os.name == "nt", reason="läuft nur im Bau-Lauf unter Linux")
def test_bau_lauf_legt_entwurf_an_sobald_die_letzte_version_den_schluessel_kennt(tmp_path):
    skript = Path(__file__).resolve().parents[1] / ".github/scripts/als_entwurf.sh"
    modul = tmp_path / "kern/unterschrift.py"
    modul.parent.mkdir()

    def git(*a):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", *a], cwd=tmp_path, check=True, capture_output=True)

    def entwurf(tag):
        return subprocess.run(["bash", str(skript), tag], cwd=tmp_path).returncode == 0
    git("init", "-q")
    for tag, inhalt in (("v1", None), ("v2", "OEFFENTLICH = ()\n"), ("v3", 'OEFFENTLICH = (\n    "ab",\n)\n')):
        (tmp_path / "x").write_text(tag)
        if inhalt:
            modul.write_text(inhalt)
        git("add", ".")
        git("commit", "-q", "-m", tag)
        git("tag", tag)
    assert not entwurf("v2")                        # die veröffentlichte App könnte noch nicht unterschreiben
    assert entwurf("v3") and entwurf("") and entwurf("v9") and entwurf("v1")
    modul.write_text("OEFFENTLICH = ()\n")
    assert not entwurf("v3")


# ------------------------------------------------------------------------------------------------ GitHub, nachgestellt
class Ablage:
    """Ein Repository mit Releases, so weit Updater und Freigabe es brauchen."""

    def __init__(self):
        self.push, self.lage, self.seit, self.gelesen = True, "behind", "ahead", []
        self.dateien = {"kern/__init__.py": '__version__ = "0.40.0"\n', "kern/server.py": "neu\n", "README.md": "x"}
        self.anhaenge, self.releases, self.laeufe = {}, [], []
        self.anlegen("v0.39.0", False)
        self.unterschreiben(0, "cd" * 20)
        self.anlegen("v0.40.0", True)
        ablage = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _antwort(self, daten, code=200):
                roh = isinstance(daten, bytes)
                self.send_response(code)
                self.send_header("Content-Type", "application/octet-stream" if roh else "application/json")
                self.end_headers()
                self.wfile.write(daten if roh else json.dumps(daten).encode())

            def _alles(self):
                n = int(self.headers.get("Content-Length") or 0)
                self._antwort(*ablage.antwort(self.command, self.path, json.loads(self.rfile.read(n)) if n else None))
            do_GET = do_POST = do_PATCH = do_DELETE = _alles
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.api = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def anlegen(self, tag, entwurf):
        exe = f"AI-Code-Assistant-Setup-{tag[1:]}.exe"
        zeilen = {n: hashlib.sha256(t.encode()).hexdigest() for n, t in self.dateien.items() if n != "README.md"}
        summen = "".join(f"{h}  {n}\n" for n, h in {exe: "c" * 64, **zeilen}.items()).encode()
        nr = 100 * (len(self.releases) + 1)
        self.anhaenge[nr] = summen
        self.releases.append({"id": nr, "tag_name": tag, "draft": entwurf, "prerelease": False, "target_commitish": COMMIT, "assets": [
            {"id": nr, "name": "SHA256SUMS.txt"}, {"id": nr + 1, "name": exe, "digest": "sha256:" + "c" * 64}]})

    def unterschreiben(self, i, commit, privat=PRIVAT):
        r = self.releases[i]
        self.anhaenge[r["id"] + 50] = json.dumps(unterschrift.freigabe(privat, r["tag_name"][1:], commit, self.anhaenge[r["id"]])).encode()
        r["assets"].append({"id": r["id"] + 50, "name": unterschrift.DATEI})

    def antwort(self, methode, pfad, daten):
        self.gelesen.append((methode, pfad))
        pfad, _, frage = pfad.partition("?")
        rest = pfad.removeprefix("/repos/o/r")
        fertig = [r for r in self.releases if not r["draft"]]
        if methode == "GET" and not rest:
            return {"private": False, "default_branch": "main", "permissions": {"push": self.push}},
        if rest.startswith("/compare/main..."):
            return {"status": self.lage},
        if rest.startswith("/compare/"):
            return {"status": self.seit, "total_commits": 2, "html_url": "https://github.com/o/r/compare/x", "commits": [
                {"commit": {"message": "Erste\n\nmehr"}}, {"commit": {"message": "Zweite"}}]},
        if rest == "/actions/workflows/windows-installer.yml/runs" and self.laeufe is not None:
            return {"workflow_runs": self.laeufe[:1] if "branch=main" in frage else []},
        if rest == "/contents/kern/__init__.py" and frage == "ref=" + "ef" * 20:
            return {"encoding": "base64", "content": base64.encodebytes(b'__version__ = "0.41.0"\n').decode()},
        if rest.startswith("/zipball/"):
            puffer = io.BytesIO()
            with zipfile.ZipFile(puffer, "w") as z:
                for n, t in self.dateien.items():
                    z.writestr("o-r-abc/" + n, t)
            return puffer.getvalue(),
        if m := re.fullmatch(r"/releases/assets/(\d+)", rest):
            if methode == "DELETE":
                for r in self.releases:
                    r["assets"] = [a for a in r["assets"] if a["id"] != int(m[1])]
                return {},
            return self.anhaenge[int(m[1])],
        if m := re.fullmatch(r"/releases/(\d+)/assets", rest):
            nr = 900 + len(self.anhaenge)
            self.anhaenge[nr] = json.dumps(daten).encode()
            next(r for r in self.releases if r["id"] == int(m[1]))["assets"].append({"id": nr, "name": frage.removeprefix("name=")})
            return {}, 201
        if m := re.fullmatch(r"/releases/(\d+)", rest):
            next(r for r in self.releases if r["id"] == int(m[1])).update(draft=daten["draft"])
            return {},
        if rest == "/releases/latest":
            return max(fertig, key=lambda r: r["tag_name"]),
        if rest.startswith("/releases/tags/"):
            return next(r for r in fertig if r["tag_name"] == rest.rsplit("/", 1)[1]),
        return (self.releases,) if rest == "/releases" else ({"message": "Not Found"}, 404)


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    monkeypatch.setattr(freigeben, "data_dir", lambda: tmp_path / "daten")
    a = Ablage()
    yield a
    a.srv.shutdown()
    a.srv.server_close()


@pytest.fixture
def aktiv(monkeypatch):
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", (OEFF,))


def _gh(a):
    return github.GitHub("schluessel", a.api)


def _programm(tmp_path):
    root = tmp_path / "app"
    (root / "kern").mkdir(parents=True)
    (root / "kern/__init__.py").write_text('__version__ = "0.39.0"\n')
    (root / "kern/server.py").write_text("alt\n")
    return root


def _freigeben(a):
    e = freigeben.uebersicht(_gh(a), "o/r")["entwurf"]
    return freigeben.freigeben(_gh(a), "o/r", e["version"], e["commit"], e["pruefwert"])


def test_freigeben_und_installieren(ablage, aktiv, tmp_path):
    freigeben._ablegen(PRIVAT)
    d = freigeben.uebersicht(_gh(ablage), "o/r")
    assert d["darf"] and d["bekannt"] and d["entwurf"]["aenderungen"] == ["Zweite", "Erste"] and d["entwurf"]["anzahl"] == 2
    assert freigeben.wartet(_gh(ablage), "o/r") == "0.40.0"
    root = _programm(tmp_path)
    with pytest.raises(updater.UpdateError, match="nicht neuer"):        # der Entwurf erreicht noch niemanden
        updater.install("o/r", api=ablage.api, root=root)
    assert _freigeben(ablage) == "0.40.0"
    assert updater.install("o/r", api=ablage.api, root=root)["version"] == "0.40.0"
    assert (root / "kern/server.py").read_text() == "neu\n"
    assert freigeben.wartet(_gh(ablage), "o/r") is None


def test_uebersicht_vergleicht_mit_dem_unterschriebenen_stand(ablage, aktiv):
    def lesen():
        return freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]
    ablage.anlegen("v0.39.5", False)                                      # veröffentlicht, aber ohne oder mit fremder Unterschrift
    for _ in range(2):
        e = lesen()
        assert e["seit"] == "v0.39.0" and "fehler" not in e
        assert ("GET", f"/repos/o/r/compare/{'cd' * 20}...{COMMIT}") in ablage.gelesen
        ablage.unterschreiben(2, "ef" * 20, b"\1" * 32)
    ablage.seit = "diverged"
    assert "baut nicht" in lesen()["fehler"]
    ablage.releases[0]["assets"] = ablage.releases[0]["assets"][:2]
    e = lesen()
    assert "trägt deine Unterschrift" in e["fehler"] and "aenderungen" not in e


@pytest.mark.parametrize("fall", ["fehlt", "fremd", "version", "summen", "unsinn"])
def test_ohne_gueltige_unterschrift_kein_update(ablage, aktiv, tmp_path, fall):
    r = ablage.releases[1]
    r["draft"], summen = False, ablage.anhaenge[r["id"]]
    beleg = {"fremd": unterschrift.freigabe(b"\1" * 32, "0.40.0", COMMIT, summen),
             "version": unterschrift.freigabe(PRIVAT, "0.39.9", COMMIT, summen),
             "summen": unterschrift.freigabe(PRIVAT, "0.40.0", COMMIT, summen + b"\n"),
             "unsinn": ["x"]}.get(fall)
    if beleg:
        ablage.anhaenge[7] = json.dumps(beleg).encode()
        r["assets"].append({"id": 7, "name": unterschrift.DATEI})
    root = _programm(tmp_path)
    with pytest.raises(updater.UpdateError, match="nicht vom Herausgeber unterschrieben"):
        updater.install("o/r", api=ablage.api, root=root)
    assert (root / "kern/server.py").read_text() == "alt\n"


def test_ohne_hinterlegten_schluessel_wie_bisher(ablage, tmp_path, monkeypatch):
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", ())
    ablage.releases[1]["draft"] = False
    assert updater.install("o/r", api=ablage.api, root=_programm(tmp_path))["version"] == "0.40.0"


def test_git_klon_nur_bis_zum_unterschriebenen_commit(ablage, aktiv, tmp_path):
    def git(*a, cwd):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", *a], cwd=cwd, check=True,
                              capture_output=True, text=True).stdout.strip()
    fern, root = tmp_path / "fern", tmp_path / "klon"
    (fern / "kern").mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=fern)
    git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=fern)
    staende = []
    for v in ("0.39.0", "0.40.0", "0.41.0"):
        (fern / "kern/__init__.py").write_text(f'__version__ = "{v}"\n')
        git("add", ".", cwd=fern)
        git("commit", "-q", "-m", v, cwd=fern)
        staende.append(git("rev-parse", "HEAD", cwd=fern))
        if v == "0.39.0":
            git("clone", "-q", str(fern), str(root), cwd=tmp_path)
    r = ablage.releases[1]
    r["draft"] = False
    with pytest.raises(updater.UpdateError, match="unterschrieben"):
        updater.install("o/r", api=ablage.api, root=root)
    ablage.anhaenge[7] = json.dumps(unterschrift.freigabe(PRIVAT, "0.40.0", staende[1], ablage.anhaenge[r["id"]])).encode()
    r["assets"].append({"id": 7, "name": unterschrift.DATEI})
    assert updater.install("o/r", api=ablage.api, root=root)["version"] == "0.40.0"
    assert git("rev-parse", "HEAD", cwd=root) == staende[1]


@pytest.mark.parametrize("fall,meldung", [("quelltext", "Quelltext"), ("zweig", "Zweig main"), ("programm", "Installationsprogramm")])
def test_entwurf_der_nicht_passt_wird_nicht_unterschrieben(ablage, aktiv, fall, meldung):
    freigeben._ablegen(PRIVAT)
    e = freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]
    if fall == "quelltext":
        ablage.dateien["kern/server.py"] = "anders\n"
    elif fall == "zweig":
        ablage.lage = "diverged"
    else:
        ablage.releases[1]["assets"][1]["digest"] = "sha256:" + "d" * 64
    assert meldung in freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]["fehler"]
    with pytest.raises(freigeben.FreigabeError, match=meldung):
        freigeben.freigeben(_gh(ablage), "o/r", e["version"], e["commit"], e["pruefwert"])
    assert ablage.releases[1]["draft"]


def test_unterschrieben_wird_nur_was_angezeigt_war(ablage, aktiv):
    freigeben._ablegen(PRIVAT)
    e = freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]
    ablage.dateien["kern/__init__.py"] = '__version__ = "0.41.0"\n'
    ablage.anlegen("v0.41.0", True)                                      # inzwischen gibt es einen neueren Entwurf
    with pytest.raises(freigeben.FreigabeError, match="inzwischen geändert"):
        freigeben.freigeben(_gh(ablage), "o/r", e["version"], e["commit"], e["pruefwert"])
    assert all(r["draft"] for r in ablage.releases[1:])
    assert _freigeben(ablage) == "0.41.0"


def _lauf(ergebnis, status="completed", sha="ef" * 20):
    return {"status": status, "conclusion": ergebnis, "head_sha": sha, "html_url": "https://github.com/o/r/actions/runs/1"}


def test_gescheiterter_bau_wird_gemeldet(ablage, aktiv):
    def bau():
        return freigeben.uebersicht(_gh(ablage), "o/r")["bau"]
    assert bau() is None                                                 # noch kein Lauf
    ablage.laeufe = [_lauf("failure")]
    assert bau() == {"url": "https://github.com/o/r/actions/runs/1", "abgebrochen": False, "version": "0.41.0"}
    assert freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]["version"] == "0.40.0"      # der ältere Entwurf bleibt sichtbar
    ablage.laeufe = [_lauf("cancelled")]
    assert bau()["abgebrochen"]
    ablage.laeufe = [_lauf("timed_out", sha="aa" * 20)]                  # Nummer nicht lesbar: Hinweis trotzdem
    assert bau()["version"] == "" and not bau()["abgebrochen"]
    ablage.laeufe = [_lauf(None, "in_progress"), _lauf("failure")]       # der nächste Bau läuft schon
    assert bau() is None
    ablage.laeufe = [_lauf("success"), _lauf("failure")]
    assert bau() is None
    ablage.laeufe = None                                                 # Schlüssel ohne Zugriff auf Actions
    assert bau() is None and freigeben.uebersicht(_gh(ablage), "o/r")["entwurf"]


def test_gescheiterter_bau_bleibt_beim_suchen_nach_updates_stehen(ablage, aktiv):
    class App:
        settings, bus = {"update_repo": "o/r"}, type("Bus", (), {"publish": lambda self, e: None})()
        freigabe_suchen, _set_update = server.App.freigabe_suchen, server.App._set_update

        def __init__(self):
            self.update = {}

        def _gh(self):
            return _gh(ablage)
    ablage.laeufe = [_lauf("failure")]
    a = App()
    a.freigabe_suchen()
    assert not a.update                                                  # nur auf dem Rechner mit dem Freigabe-Schlüssel
    freigeben._ablegen(PRIVAT)
    a.freigabe_suchen()
    a._set_update(status="current")
    assert a.update["bau"]["version"] == "0.41.0" and a.update["freigabe"] == "0.40.0"
    ablage.laeufe = [_lauf("success")]
    a.freigabe_suchen()
    assert a.update["bau"] is None


def test_andere_nutzer_sehen_nichts(ablage):
    ablage.push = False
    assert freigeben.uebersicht(_gh(ablage), "o/r") == {"darf": False}
    assert freigeben.uebersicht(github.GitHub("", ablage.api), "o/r") == {"darf": False}


def test_schluessel_anlegen_sichern_wiederherstellen(ablage, monkeypatch):
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", ())
    freigeben.anlegen()
    roh, code = freigeben._privat(), freigeben.sicherungscode()
    with pytest.raises(freigeben.FreigabeError, match="schon einen"):
        freigeben.anlegen()
    assert not freigeben.uebersicht(_gh(ablage), "o/r")["bekannt"]
    with pytest.raises(freigeben.FreigabeError, match="noch nicht"):     # angelegt, aber noch in keiner Version
        freigeben.freigeben(_gh(ablage), "o/r", "0.40.0", COMMIT, "")
    freigeben._datei().unlink()                                          # neuer Rechner
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", (unterschrift.oeffentlich(roh).hex(),))
    with pytest.raises(freigeben.FreigabeError, match="Sicherungscode"):
        freigeben.anlegen()
    falsch = ("0" if code[0] != "0" else "1") + code[1:]
    for c in ("", code[:-1], falsch):
        with pytest.raises(freigeben.FreigabeError, match="Tippfehler"):
            freigeben.wiederherstellen(c)
    freigeben.wiederherstellen(" " + code.upper().replace("-", " ") + "\n")
    assert freigeben._privat() == roh
    freigeben._datei().write_text("kaputt")
    assert "nicht lesbar" in freigeben.uebersicht(_gh(ablage), "o/r")["fehler"]
    freigeben.wiederherstellen(code)
    assert freigeben._privat() == roh


def test_fremder_sicherungscode(ablage, aktiv):
    freigeben._ablegen(b"\2" * 32)
    code = freigeben.sicherungscode()
    with pytest.raises(freigeben.FreigabeError, match="anderen Schlüssel"):
        freigeben.wiederherstellen(code)


def test_schluessel_liegt_nie_unverschluesselt_auf_windows(ablage, monkeypatch):
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", ())
    monkeypatch.setattr(geheim, "available", lambda: True)
    monkeypatch.setattr(geheim, "protect", lambda w: w)
    with pytest.raises(freigeben.FreigabeError, match="nicht verschlüsseln"):
        freigeben.anlegen()
    assert not freigeben.vorhanden()


def test_ablage_adresse_nur_bei_github():
    assert github.GitHub("t").ablage == "https://uploads.github.com"
    assert github.GitHub("t", "http://127.0.0.1:1").ablage == "http://127.0.0.1:1"


def test_app_reicht_fehler_weiter(ablage, monkeypatch):
    class App:
        settings = {"update_repo": "o/r"}
        update: dict = {}
        freigabe = server.App.freigabe

        def _gh(self):
            return _gh(ablage)
    monkeypatch.setattr(unterschrift, "OEFFENTLICH", ())
    ablage.push = False
    with pytest.raises(ValueError, match="darf hier nichts"):
        App().freigabe("anlegen")
    ablage.push = True
    assert App().freigabe("anlegen")["schluessel"] and len(App().freigabe("sicherungscode")["code"]) == 84
