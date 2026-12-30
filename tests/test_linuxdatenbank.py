"""Datenbanken im Wegwerf-Linux: das Abbild, der Ersatz für `docker` und das Einrichten.

Mit echtem Docker und Internet: KERN_LINUX_ECHT=1 (lädt etwa 1 GB)."""
import os
import subprocess
import sys

import pytest

from kern import linux, linuxdatenbank, linuxdocker
from kern.config import Settings

MIT = {"linux": True, "linux_abbild": linux.ABBILD, "linux_db_abbild": linuxdatenbank.ABBILD}


# ---------- Abbild ----------
def test_image_extends_the_linux_and_ends_without_root(tmp_path):
    text = linuxdatenbank.containerfile(linux.CONTAINERFILE)
    assert text.startswith(linux.CONTAINERFILE.split("FROM docker.io/library/python")[0])
    assert text.count(" AS basis\n") == 1 and text.count("\nFROM basis\n") == 1
    assert "{" not in text.split("FROM basis")[1]                       # alle Platzhalter gefüllt
    assert text.rstrip().splitlines()[-3:][0] == "USER 1000:1000"
    linuxdatenbank.zutaten(tmp_path)
    quellen = {z.split()[1] for z in text.splitlines() if z.startswith("COPY ") and "--from" not in z}
    assert quellen == {p.name for p in tmp_path.iterdir()}
    assert all(b"\r" not in p.read_bytes() for p in tmp_path.iterdir())


def test_databases_count_only_together_with_the_linux():
    assert linux.abbild(MIT) == linuxdatenbank.ABBILD
    assert linux.abbild({**MIT, "linux_db_abbild": "aica-linux-db:0"}) == linux.ABBILD
    assert not linux.mit_datenbanken({**MIT, "linux_abbild": ""})


# ---------- Ersatz für docker ----------
@pytest.fixture
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(linuxdocker, "ORDNER", tmp_path)

    def neu(name, art, port):
        (tmp_path / name).mkdir()
        linuxdocker.schreiben({"name": name, "art": art, "abbild": art, "port": port, "env": {}, "args": [], "nutzer": "postgres"})
    neu("ci-db", "supabase", 25432)
    neu("ci-db-2", "supabase", 7777)
    neu("auth", "auth", 9999)
    return tmp_path


@pytest.mark.parametrize("text, soll", [
    ("postgres://a:b@ci-db:5432/postgres", "postgres://a:b@127.0.0.1:25432/postgres"),
    ("postgres://a:b@ci-db/postgres", "postgres://a:b@127.0.0.1:25432/postgres"),
    ("postgres://a:b@ci-db-2:5432/postgres", "postgres://a:b@127.0.0.1:7777/postgres"),
    ("http://auth:9999", "http://127.0.0.1:9999"),
    ("ci-db", "127.0.0.1"),
    ("author", "author"),
    ("my-ci-db:5432", "my-ci-db:5432"),
])
def test_container_names_become_local_addresses(ordner, text, soll):
    assert linuxdocker.umschreiben(text) == soll


@pytest.mark.parametrize("abbild, art", [
    ("supabase/postgres:17.6.1.136", "supabase"), ("docker.io/library/postgres:17", "postgres"), ("postgres", "postgres"),
    ("mysql:8", "mariadb"), ("public.ecr.aws/supabase/gotrue:v2", "auth")])
def test_known_images(abbild, art):
    assert linuxdocker.art(abbild) == art


def test_flags_with_and_without_value():
    schalter, rest = linuxdocker.zerlegen(["-d", "--name", "x", "-e", "A=b=c", "--health-cmd=pg_isready -q", "-p5432:5432", "postgres", "-c", "x=1"],
                                          linuxdocker.MIT_WERT, linuxdocker.OHNE_WERT)
    assert dict(schalter) == {"-d": "", "--name": "x", "-e": "A=b=c", "--health-cmd": "pg_isready -q", "-p": "5432:5432"}
    assert rest == ["postgres", "-c", "x=1"]
    assert linuxdocker.umgebungswerte(schalter) == {"A": "b=c"}


@pytest.mark.parametrize("args, wort", [
    (["compose", "up", "-d"], "testdb supabase"), (["run", "-d", "redis:7"], "redis:7"), (["build", "."], "no real Docker"),
    (["run", "postgres", "psql"], "-d"), (["run", "-d", "--gpus", "all", "postgres"], "--gpus"), (["exec", "../x", "ls"], "No such container")])
def test_everything_else_is_refused_clearly(args, wort):
    r = subprocess.run([sys.executable, linuxdatenbank.SKRIPT, *args], capture_output=True, text=True)
    assert r.returncode == 125 and wort in r.stderr and "Traceback" not in r.stderr


# ---------- Einrichten und benutzen ----------
def test_setup_and_removal(tmp_path, monkeypatch):
    from test_linux import _fertig
    from kern.server import App
    monkeypatch.setenv("AICODE_DATA", str(tmp_path / "daten"))
    app = App(Settings(tmp_path / "s.json"))
    app.settings.update(**{**MIT, "linux_db_abbild": ""})

    def scheitert(log):
        raise linux.LinuxFehler("kein Platz")
    monkeypatch.setattr(linux, "datenbanken_einrichten", scheitert)
    assert app.start_linux(datenbanken=True) and _fertig(app)["text"] == "kein Platz"
    assert not linux.mit_datenbanken(app.settings) and linux.an(app.settings)
    monkeypatch.setattr(linux, "datenbanken_einrichten", lambda log: "bereit")
    assert app.start_linux(datenbanken=True) and _fertig(app)["ok"] and linux.mit_datenbanken(app.settings)
    monkeypatch.setattr(linux, "datenbanken_entfernen", lambda: "weg")
    assert app.start_linux(entfernen=True, datenbanken=True) and _fertig(app)["ok"]
    assert not linux.mit_datenbanken(app.settings) and linux.an(app.settings)


@pytest.mark.parametrize("st, ausgabe, hinweis", [
    ({"linux_db_abbild": ""}, "x.sh: line 3: docker: command not found", True),
    ({"linux_db_abbild": ""}, "AssertionError", False),
    ({}, "bash: psql: command not found", False)])
def test_model_learns_that_databases_can_be_added(tmp_path, monkeypatch, st, ausgabe, hinweis):
    from test_linux import _werkzeug
    monkeypatch.setattr(linux, "motor", lambda: "docker")
    monkeypatch.setattr(linux.Linux, "befehl", lambda self, *a: (127, False, ausgabe))
    monkeypatch.setattr(linux.Linux, "geaendert", lambda self: [])
    tb, _ = _werkzeug(tmp_path, **{**MIT, **st})
    tb._linux = None
    assert (linuxdatenbank.HINWEIS in tb.t_run_in_linux("x").text) is hinweis


def test_linux_is_replaced_when_databases_arrive(tmp_path, monkeypatch):
    from test_linux import _werkzeug
    monkeypatch.setattr(linux, "motor", lambda: "docker")
    tb, _ = _werkzeug(tmp_path, linux_db_abbild="")
    tb._linux = None
    alt = tb._linux_holen()
    assert tb._linux_holen() is alt and alt.abbild == linux.ABBILD
    tb.settings.update(linux_db_abbild=linuxdatenbank.ABBILD)
    assert tb._linux_holen().abbild == linuxdatenbank.ABBILD


# ---------- Mit echtem Docker ----------
@pytest.fixture(scope="module")
def echt():
    gewollt = os.environ.get("KERN_LINUX_ECHT") == "1"
    if os.environ.get("GITHUB_ACTIONS") and not gewollt:     # wslc nicht fragen: Dabei bleiben Windows-Rechner stehen (siehe test_linux.py)
        pytest.skip("braucht KERN_LINUX_ECHT=1")
    motor = linux.motor()
    if not motor or (not gewollt and linux._kurz([motor, "image", "inspect", linuxdatenbank.ABBILD])[0]):
        pytest.skip("braucht Docker und das Abbild mit den Datenbanken")
    if linux._kurz([motor, "image", "inspect", linuxdatenbank.ABBILD])[0]:
        assert linux.datenbanken_einrichten(print)
    return motor


@pytest.fixture
def l(tmp_path, echt):
    x = linux.Linux(tmp_path, echt, linuxdatenbank.ABBILD)
    yield x
    x.weg()


def _ok(l, text):
    code, _, aus = l.befehl(text, 240)
    assert code == 0, aus
    return aus


def test_real_probe_stays_closed(echt):
    linux._pruefen(echt, linuxdatenbank.ABBILD, linuxdatenbank.PROBE)


def test_real_supabase_checks_row_rights_and_survives_commands(l):
    adresse = _ok(l, "testdb supabase").strip()
    assert adresse.startswith("DATABASE_URL=postgres://supabase_admin:")
    (l.ordner / "t.sql").write_text(
        "create table public.n (id int, wer uuid); alter table public.n enable row level security;"
        "create policy p on public.n for select to authenticated using (wer = auth.uid()); grant select on public.n to authenticated;"
        "insert into public.n values (1, '00000000-0000-0000-0000-000000000001'), (2, '00000000-0000-0000-0000-000000000002');"
        "set role authenticated; set request.jwt.claims = '{\"sub\":\"00000000-0000-0000-0000-000000000002\"}'; select 'sieht ' || id from public.n;", encoding="utf-8")
    assert _ok(l, f"export {adresse}; psql \"$DATABASE_URL\" -X -q -At -v ON_ERROR_STOP=1 -f t.sql").strip() == "sieht 2"
    assert _ok(l, f"export {adresse}; psql \"$DATABASE_URL\" -Atc \"select to_regclass('auth.sessions') is not null, to_regclass('storage.objects') is not null\"").strip() == "t|t"


def test_real_project_scripts_with_docker_work(l):
    (l.ordner / "schema.sql").write_text("create table t (a int); insert into t values (41);", encoding="utf-8")
    aus = _ok(l, "docker network create n >/dev/null && docker run -d --name db --network n -p 15432:5432 -e POSTGRES_PASSWORD=it\\'s -e POSTGRES_USER=ich -e POSTGRES_DB=laden "
                 "-v ./schema.sql:/docker-entrypoint-initdb.d/1.sql postgres:17 >/dev/null 2>&1 "
                 "&& echo 'select a+1 from t' | docker exec -i db psql -U ich -d laden -At "
                 "&& psql -h localhost -p 15432 -U ich laden -Atc 'select a+2 from t' && docker rm -f db && docker ps -aq")
    assert aus.split() == ["42", "43", "db"]


def test_real_mariadb_and_php(l):
    (l.ordner / "t.php").write_text("<?php $m = new mysqli('localhost', 'wp', 'geheim', 'wp'); $m->query('create table t (a int)'); "
                                    "echo $m->query('show tables')->num_rows, extension_loaded('intl') ? ' intl' : '';", encoding="utf-8")
    assert _ok(l, "docker run -d --name m -p 3306:3306 -e MYSQL_ROOT_PASSWORD=root -e MYSQL_DATABASE=wp -e MYSQL_USER=wp -e MYSQL_PASSWORD=geheim mariadb:11 >/dev/null 2>&1 "
                  "&& php t.php && mysql -h 127.0.0.1 -uroot -proot -Ne 'select 7'").split() == ["1", "intl7"]
