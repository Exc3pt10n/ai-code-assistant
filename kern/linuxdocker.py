#!/usr/local/bin/python3
"""Kleiner Ersatz für Docker im Wegwerf-Linux, läuft nur dort (als `docker` und `testdb`), die App importiert ihn nicht.

Im Linux gibt es kein echtes Docker. Viele Projekte starten ihre Test-Datenbank aber mit `docker run` und reden mit ihr über
`docker exec … psql`. Dieses Skript versteht genau das und startet dafür die Datenbanken, die im Abbild liegen (kern/linuxdatenbank.py).
Alles andere lehnt es verständlich ab. Nur Standardbibliothek."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ORDNER = Path("/var/lib/aica-db")
VORLAGE = Path("/opt/aica-db")
PG_KONF = Path("/etc/postgresql")
STORAGE = VORLAGE / "storage"
MYSQL_SOCKET, PG_SOCKET = Path("/run/mysqld/mysqld.sock"), Path("/run/postgresql")
PORT = {"supabase": 5432, "postgres": 5432, "mariadb": 3306, "auth": 9999, "storage": 5000}
DA = "supabase/postgres, supabase/gotrue, supabase/storage-api (only its database schema), postgres, mariadb, mysql (served by MariaDB)"

# Schalter von `docker run`, die einen Wert haben. Was hier nichts bewirkt, wird überlesen.
MIT_WERT = {"--name", "-e", "--env", "-p", "--publish", "-v", "--volume", "--network", "--net", "--env-file", "-l", "--label", "--restart",
            "--health-cmd", "--health-interval", "--health-timeout", "--health-retries", "--health-start-period", "--shm-size", "--tmpfs",
            "-m", "--memory", "--cpus", "--platform", "--pull", "--network-alias", "-h", "--hostname", "-u", "--user", "--mount", "--ip",
            "--add-host", "--log-driver", "--log-opt", "--ulimit", "--stop-timeout"}
OHNE_WERT = {"-d", "--detach", "--rm", "-i", "-t", "-it", "--init", "--interactive", "--tty", "-q", "--quiet", "--no-healthcheck"}


class Fehler(Exception):
    pass


def hinweis(text: str) -> None:
    print(f"[stand-in docker] {text}", file=sys.stderr)


def art(abbild: str) -> str:
    name = re.sub(r"^(docker\.io/|public\.ecr\.aws/|ghcr\.io/|library/|docker/library/)+", "", abbild.split("@")[0])
    name, _, fassung = name.partition(":")
    for muster, a in (("supabase/postgres", "supabase"), ("supabase/gotrue", "auth"), ("supabase/storage-api", "storage"),
                      ("postgres", "postgres"), ("pgvector/pgvector", "postgres"), ("mariadb", "mariadb"), ("mysql", "mariadb")):
        if name == muster:
            da = fassungen().get(a, "")
            if name == "mysql":
                hinweis(f"there is no MySQL here, this is MariaDB {da}. Some SQL differs.")
            elif fassung and da and not (da == fassung or da.startswith(fassung + ".") or fassung.startswith(da) or fassung in ("latest", "alpine")):
                hinweis(f"{name} {fassung} is not here, using {da}.")
            return a
    raise Fehler(f"image {abbild} is not available. There is no real Docker in this Linux, only a stand-in for test databases. Available: {DA}.")


def fassungen() -> dict:
    try:
        return json.loads((VORLAGE / "fassungen.json").read_text())
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- Was läuft

def lesen(name: str) -> dict:
    p = ORDNER / name / "stand.json"
    if not re.fullmatch(r"[\w][\w.-]*", name) or not p.is_file():
        raise Fehler(f"No such container: {name}")
    return json.loads(p.read_text())


def alle() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(ORDNER.glob("*/stand.json"))]


def schreiben(c: dict) -> None:
    (ORDNER / c["name"] / "stand.json").write_text(json.dumps(c))


def lebt(c: dict) -> bool:
    if c["art"] == "storage":
        return c.get("an", False)
    try:                                              # Prozessnummern werden neu vergeben, deshalb auch der Name
        return bool(c.get("pid")) and Path(f"/proc/{c['pid']}/stat").read_text().split(")")[-1].split()[0] != "Z" \
            and c["programm"] in Path(f"/proc/{c['pid']}/cmdline").read_text()
    except OSError:
        return False


def frei(port: int) -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def irgendein_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def umschreiben(text: str) -> str:
    """Container heißen in den Skripten wie Rechner („ci-db:5432“). Hier laufen alle auf 127.0.0.1 mit eigenem Port."""
    for c in alle():
        n = re.escape(c["name"])
        text = re.sub(rf"(?<![\w.-]){n}:{PORT[c['art']]}(?!\d)", f"127.0.0.1:{c['port']}", text)
        text = re.sub(rf"(?<=[@/]){n}(?=[/?]|$)", f"127.0.0.1:{c['port']}", text)
        if text == c["name"]:
            text = "127.0.0.1"
    return text


# ---------------------------------------------------------------- Starten

def umgebung(c: dict) -> dict:
    e = {**os.environ, **c["env"]}
    if c["art"] in ("supabase", "postgres"):
        e.update(PGHOST=str(ORDNER / c["name"]), PGPORT=str(c["port"]), LOCALE_ARCHIVE="/nix/var/nix/profiles/default/lib/locale/locale-archive")
        e.setdefault("PGUSER", c["nutzer"])
    elif c["art"] == "mariadb":
        e.update(MYSQL_UNIX_PORT=str(ORDNER / c["name"] / "mysqld.sock"), MYSQL_TCP_PORT=str(c["port"]))
    return e


def sql(c: dict, text: str, db: str = "") -> None:
    if c["art"] == "mariadb":
        befehl = ["mariadb", "--no-defaults", "-u", "root", *([f"-p{c['geheim']}"] if c.get("geheim") else []), *([db] if db else [])]
    else:
        befehl = ["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", c["nutzer"], "-d", db or "postgres"]
    r = subprocess.run(befehl, input=text, text=True, capture_output=True, env=umgebung(c))
    if r.returncode:
        raise Fehler(f"{c['name']}: {r.stderr.strip()[-1500:]}")


def starten(c: dict) -> None:
    d = ORDNER / c["name"]
    if c["art"] in ("supabase", "postgres"):
        befehl = ["postgres", "-D", str(d / "daten"), "-c", f"port={c['port']}", "-c", "listen_addresses=127.0.0.1",
                  "-c", f"unix_socket_directories={d}"]
        if c["art"] == "supabase":
            befehl += ["-c", f"config_file={PG_KONF / 'postgresql.conf'}", "-c", f"data_directory={d / 'daten'}",
                       "-c", f"hba_file={VORLAGE / 'pg_hba.conf'}"]
        befehl += c["args"]
    elif c["art"] == "mariadb":
        befehl = ["mariadbd", "--no-defaults", f"--datadir={d / 'daten'}", f"--port={c['port']}", "--bind-address=127.0.0.1",
                  f"--socket={d / 'mysqld.sock'}", "--innodb-flush-log-at-trx-commit=0", *c["args"]]
    elif c["art"] == "auth":
        befehl = ["gotrue-auth"]
    else:
        storage_schema(c)
        c["an"] = True
        return schreiben(c)
    with open(d / "protokoll", "ab") as f:
        p = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=f, stderr=f, env=umgebung(c), cwd="/", start_new_session=True)
    c.update(pid=p.pid, programm=befehl[0])
    schreiben(c)
    if c["art"] == "auth":
        time.sleep(0.5)
        if p.poll() is not None:
            raise Fehler(f"{c['name']} ended at once:\n{protokoll(c, 20)}")
        return
    probe = (["mariadb-admin", "--no-defaults", "ping"] if c["art"] == "mariadb" else ["pg_isready", "-q"])
    ende = time.monotonic() + 60
    while subprocess.run(probe, env=umgebung(c), capture_output=True).returncode:
        if p.poll() is not None or time.monotonic() > ende:
            raise Fehler(f"{c['name']} did not start:\n{protokoll(c, 20)}")
        time.sleep(0.1)
    # Programme ohne Angabe eines Rechners suchen den Socket am üblichen Ort
    for ort, ziel, standard in ((MYSQL_SOCKET, d / "mysqld.sock", 3306), (PG_SOCKET / ".s.PGSQL.5432", d / ".s.PGSQL.5432", 5432)):
        if c["port"] == standard and ziel.exists():
            ort.unlink(missing_ok=True)
            ort.symlink_to(ziel)


def quote(wert: str) -> str:
    return "'" + wert.replace("'", "''") + "'"


def anlegen(c: dict, starthilfe: list[Path]) -> None:
    """Frische Datenbank wie beim ersten Start des echten Abbilds."""
    d, e = ORDNER / c["name"], c["env"]
    pw = e.get("POSTGRES_PASSWORD", "")
    if c["art"] == "supabase":
        subprocess.run(["cp", "-a", str(VORLAGE / "fertig" / "supabase"), str(d / "daten")], check=True)
        starten(c)
        sql(c, "".join(f"alter role {r} with password {quote(pw)};" for r in ("postgres", "supabase_admin")) if pw else "select 1")
    elif c["art"] == "postgres":
        c["nutzer"] = e.get("POSTGRES_USER") or "postgres"
        r = subprocess.run(["initdb", "-D", str(d / "daten"), "-U", c["nutzer"], "-A", "trust", "-E", "UTF8", "--locale=C.UTF-8", "--no-sync"],
                           capture_output=True, text=True, env=umgebung(c))
        if r.returncode:
            raise Fehler(r.stderr.strip()[-1500:])
        starten(c)
        name = '"' + c["nutzer"].replace('"', '""') + '"'
        sql(c, f"alter role {name} with password {quote(pw)};" if pw else "select 1")
        if (db := e.get("POSTGRES_DB") or c["nutzer"]) != "postgres":
            sql(c, 'create database "' + db.replace('"', '""') + '"')
    elif c["art"] == "mariadb":
        subprocess.run(["cp", "-a", str(VORLAGE / "mariadb"), str(d / "daten")], check=True)
        starten(c)

        def wert(n):
            return e.get(f"MARIADB_{n}") or e.get(f"MYSQL_{n}") or ""
        pw, db, nutzer = wert("ROOT_PASSWORD"), wert("DATABASE"), wert("USER")
        zeilen = [f"create or replace user 'root'@'{r}' identified by {quote(pw)}; grant all on *.* to 'root'@'{r}' with grant option;" for r in ("%", "127.0.0.1", "localhost")]
        if db:
            zeilen.append(f"create database `{db}`;")
        if nutzer:
            zeilen.append(f"create user {quote(nutzer)}@'%' identified by {quote(wert('PASSWORD'))};")
            if db:
                zeilen.append(f"grant all on `{db}`.* to {quote(nutzer)}@'%';")
        sql(c, "set sql_mode='NO_BACKSLASH_ESCAPES';" + "".join(zeilen))
        c["geheim"] = pw
    else:
        return starten(c)
    schreiben(c)
    db = e.get("POSTGRES_DB") or (c["nutzer"] if c["art"] == "postgres" else "postgres") if c["art"] != "mariadb" else wert("DATABASE")
    for f in starthilfe:
        if f.suffix == ".sql":
            sql(c, f.read_text(), db)
        elif f.suffix == ".sh":
            subprocess.run(["bash", str(f)], check=True, env=umgebung(c))


def storage_schema(c: dict) -> None:
    """Von storage-api gibt es nur die Tabellen: Tests von Rechten brauchen sie, der Dienst selbst wäre 600 MB groß.
    Reihenfolge und Vorgaben wie in dessen migrate.js."""
    url = c["env"].get("DATABASE_URL") or c["env"].get("DB_URL")
    if not url:
        raise Fehler("supabase/storage-api needs DATABASE_URL")
    vorgaben = {"install_roles": "true" if c["env"].get("DB_INSTALL_ROLES") == "true" else "false", "multitenant": "false", "anon_role": "anon", "authenticated_role": "authenticated",
                "service_role": "service_role", "super_user": c["env"].get("DB_SUPER_USER", "postgres"), "iceberg_default_shard": "", "iceberg_shards": "{}",
                "vector_bucket_provider": "s3"}
    teile = ["set search_path to storage,public,extensions;", "create schema if not exists storage;",
             *(f"select set_config('storage.{k}', {quote(v)}, false) \\g /dev/null" for k, v in vorgaben.items())]
    for f in sorted(STORAGE.glob("*.sql")):
        text, nr = f.read_text(), int(f.name.split("-")[0])
        name = re.sub(r"^\d+-|\.sql$", "", f.name)
        einzeln = "postgres-migrations disable-transaction" in text
        if "-- postgres-migrations ignore" in text:
            text = "select 1 \\g /dev/null"
        elif "-- storage-migrations generate-sql" in text:
            text = text.rstrip().rstrip(";") + " \\gexec"
        else:
            text = text.rstrip() + "\n;"
        haken = hashlib.sha1((f.name + f.read_text()).encode()).hexdigest()
        rein = f"insert into migrations (id, name, hash) values ({nr}, {quote(name)}, {quote(haken)});"
        teile.append("\n".join([*([] if einzeln else ["begin;"]), text, rein, *([] if einzeln else ["commit;"])]))
    anfang = "create table if not exists storage.migrations (id integer primary key, name varchar(100) unique not null, hash varchar(40) not null, executed_at timestamp default current_timestamp);"
    teile.insert(2, anfang)
    r = subprocess.run(["psql", umschreiben(url), "-X", "-q", "-v", "ON_ERROR_STOP=1"], input="\n".join(teile), text=True, capture_output=True)
    (ORDNER / c["name"] / "protokoll").write_text(r.stdout + r.stderr + "Only the database schema of storage-api was created, the service itself is not here.\n")
    if r.returncode:
        raise Fehler(f"storage schema: {r.stderr.strip()[-1500:]}")


def beenden(c: dict) -> None:
    if c["art"] != "storage" and lebt(c):
        os.kill(c["pid"], signal.SIGINT if c["art"] in ("supabase", "postgres") else signal.SIGTERM)
        ende = time.monotonic() + 20
        while lebt(c) and time.monotonic() < ende:
            time.sleep(0.05)
        if lebt(c):
            os.kill(c["pid"], signal.SIGKILL)
    c.update(pid=0, an=False)


def protokoll(c: dict, zeilen: int = 0) -> str:
    try:
        z = (ORDNER / c["name"] / "protokoll").read_text(errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(z[-zeilen:] if zeilen else z)


# ---------------------------------------------------------------- Befehle

def zerlegen(args: list[str], mit: set[str], ohne: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Schalter vor dem ersten freien Wort. → ([(Schalter, Wert)], Rest)"""
    aus, i = [], 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in ohne or (re.fullmatch(r"-[ditq]+", a)):
            aus.append((a, ""))
        elif a in mit:
            if i + 1 >= len(args):
                raise Fehler(f"flag needs an argument: {a}")
            aus.append((a, args[i + 1]))
            i += 1
        elif a.startswith("--") and "=" in a:
            aus.append(tuple(a.split("=", 1)))
        elif a[:2] in mit and not a.startswith("--"):
            aus.append((a[:2], a[2:].removeprefix("=")))
        else:
            raise Fehler(f"flag {a} is not supported here")
        i += 1
    return aus, args[i:]


def umgebungswerte(schalter) -> dict:
    env = {}
    for s, w in schalter:
        if s == "--env-file":
            for z in Path(w).read_text().splitlines():
                if "=" in z and not z.lstrip().startswith("#"):
                    n, _, v = z.partition("=")
                    env[n.strip()] = v
        elif s in ("-e", "--env"):
            n, da, v = w.partition("=")
            if da or n in os.environ:
                env[n] = v if da else os.environ[n]
    return env


def d_run(args: list[str]) -> int:
    schalter, rest = zerlegen(args, MIT_WERT, OHNE_WERT)
    if not rest:
        raise Fehler("docker run needs an image")
    a = art(rest[0])
    if not any(s in ("--detach",) or re.fullmatch(r"-[it]*d[it]*", s) for s, _ in schalter):
        raise Fehler("only `docker run -d …` for test databases works here. psql, pg_dump, mariadb and php are installed, call them directly.")
    extra = rest[1:]
    if extra and extra[0] in ("postgres", "mariadbd", "mysqld"):
        extra = extra[1:]
    if extra and not extra[0].startswith("-"):
        raise Fehler(f"starting {rest[0]} with another command ({extra[0]}) is not supported here")
    werte = dict(schalter)
    name = werte.get("--name") or f"aica_{os.urandom(3).hex()}"
    if not re.fullmatch(r"[\w][\w.-]*", name):
        raise Fehler(f"invalid container name {name}")
    d = ORDNER / name
    if d.exists():
        raise Fehler(f'Conflict. The container name "/{name}" is already in use.')
    env = {n: umschreiben(v) for n, v in umgebungswerte(schalter).items()}
    port = 0
    for s, w in schalter:
        if s in ("-p", "--publish"):
            aussen, _, innen = w.split("/")[0].rpartition(":")
            aussen = aussen.rpartition(":")[2]
            if innen == str(PORT[a]):
                port = int(aussen or 0)
    if port and not frei(port):
        raise Fehler(f"port {port} is already in use")
    starthilfe = []
    for s, w in schalter:
        if s in ("-v", "--volume"):
            quelle, _, ziel = w.partition(":")
            ziel = ziel.split(":")[0].rstrip("/")
            if ziel.startswith("/docker-entrypoint-initdb.d"):
                q = Path(quelle)
                starthilfe += sorted(q.iterdir()) if q.is_dir() else [q]
    c = {"name": name, "art": a, "abbild": rest[0], "port": port or (PORT[a] if frei(PORT[a]) else irgendein_port()), "env": env, "args": extra,
         "nutzer": "supabase_admin" if a == "supabase" else "postgres"}
    if a == "auth":
        env.setdefault("GOTRUE_DB_MIGRATIONS_PATH", "/opt/aica-db/auth/migrations")
        env.update(GOTRUE_API_HOST="127.0.0.1", GOTRUE_API_PORT=str(c["port"]))
    d.mkdir(parents=True)
    try:
        anlegen(c, starthilfe)
    except (Fehler, OSError, subprocess.CalledProcessError):
        beenden(c)
        shutil.rmtree(d, ignore_errors=True)
        raise
    print(hashlib.sha256(name.encode()).hexdigest())
    return 0


def d_exec(args: list[str]) -> int:
    schalter, rest = zerlegen(args, {"-e", "--env", "-u", "--user", "-w", "--workdir", "--env-file"}, {"-i", "-t", "-d", "--interactive", "--tty"})
    if len(rest) < 2:
        raise Fehler("docker exec needs a container and a command")
    c = lesen(rest[0])
    if not lebt(c):
        raise Fehler(f"container {c['name']} is not running")
    innen, aussen = PORT[c["art"]], c["port"]
    befehl = [re.sub(rf"(localhost|127\.0\.0\.1):{innen}(?!\d)", rf"\1:{aussen}", w) for w in rest[1:]]
    if Path(befehl[0]).name in ("psql", "pg_dump", "pg_isready", "pg_restore", "createdb", "dropdb"):
        befehl = [f"--port={aussen}" if w in (f"--port={innen}", f"-p{innen}") else
                  str(aussen) if i and befehl[i - 1] in ("-p", "--port") and w == str(innen) else w for i, w in enumerate(befehl)]
    if befehl[0] == "mysql" or befehl[0] == "mysqldump":
        befehl[0] = {"mysql": "mariadb", "mysqldump": "mariadb-dump"}[befehl[0]]
    try:
        return subprocess.run(befehl, env={**umgebung(c), **umgebungswerte(schalter)}).returncode
    except FileNotFoundError:
        raise Fehler(f"{befehl[0]}: command not found") from None


def d_rm(args: list[str]) -> int:
    schalter, namen = zerlegen(args, set(), {"-f", "--force", "-v", "-fv", "-vf", "--volumes"})
    code = 0
    for n in namen:
        try:
            c = lesen(n)
        except Fehler as e:
            print(f"Error response from daemon: {e}", file=sys.stderr)
            code = 0 if any("f" in s for s, _ in schalter) else 1
            continue
        if lebt(c) and not any(s in ("--force", "-f", "-fv", "-vf") for s, _ in schalter):
            raise Fehler(f"container {n} is running: stop it before removing or force remove")
        beenden(c)
        shutil.rmtree(ORDNER / n)
        print(n)
    return code


def d_stop(args: list[str]) -> int:
    for n in zerlegen(args, {"-t", "--time", "-s"}, set())[1]:
        c = lesen(n)
        beenden(c)
        schreiben(c)
        print(n)
    return 0


def d_start(args: list[str]) -> int:
    for n in args:
        c = lesen(n)
        if not lebt(c):
            starten(c)
        print(n)
    return 0


def d_logs(args: list[str]) -> int:
    schalter, rest = zerlegen([a for a in args if a not in ("-f", "--follow")], {"--tail", "-n", "--since"}, {"-t", "--timestamps"})
    anzahl = next((w for s, w in schalter if s in ("--tail", "-n")), "all")
    print(protokoll(lesen(rest[0] if rest else ""), 0 if anzahl == "all" else int(anzahl)))
    return 0


def d_ps(args: list[str]) -> int:
    liste = [c for c in alle() if lebt(c) or "-a" in args or "--all" in args or "-aq" in args]
    namen = [w for i, w in enumerate(args) if i and args[i - 1] in ("-f", "--filter")]
    for w in namen:
        if w.startswith("name="):
            liste = [c for c in liste if re.search(w[5:], c["name"])]
    kurz = any(a in ("-q", "-aq", "--quiet") for a in args)
    if not kurz and "--format" not in args:
        print(f"{'NAMES':24}{'IMAGE':44}{'STATUS':10}PORT")
    for c in liste:
        print(c["name"] if kurz or "--format" in args else f"{c['name']:24}{c['abbild']:44}{'Up' if lebt(c) else 'Exited':10}127.0.0.1:{c['port']}")
    return 0


def d_inspect(args: list[str]) -> int:
    schalter, namen = zerlegen(args, {"-f", "--format", "--type"}, set())
    form = next((w for s, w in schalter if s in ("-f", "--format")), "")
    for n in namen:
        c = lesen(n)
        an = lebt(c)
        if ".State.Health" in form:
            print("healthy" if an else "unhealthy")
        elif ".State.Running" in form:
            print(str(an).lower())
        elif ".State.Status" in form:
            print("running" if an else "exited")
        elif form:
            raise Fehler(f"inspect --format {form} is not supported here")
        else:
            print(json.dumps([{"Name": "/" + n, "State": {"Running": an, "Status": "running" if an else "exited"}, "Config": {"Image": c["abbild"]}}]))
    return 0


def d_nichts(args: list[str]) -> int:
    """Netze und Volumes: Alles läuft auf 127.0.0.1, es gibt nichts zu tun."""
    if args[:1] == ["create"]:
        print(args[-1])
    return 0


def d_pull(args: list[str]) -> int:
    art(args[-1] if args else "")
    return 0


BEFEHLE = {"run": d_run, "exec": d_exec, "rm": d_rm, "stop": d_stop, "kill": d_stop, "start": d_start, "logs": d_logs, "ps": d_ps,
           "inspect": d_inspect, "network": d_nichts, "volume": d_nichts, "pull": d_pull}


def docker(args: list[str]) -> int:
    if args[:1] == ["container"]:
        args = args[1:]
        args[:1] = {"ls": ["ps"], "list": ["ps"]}.get(args[0], args[:1]) if args else []
    if args[:1] and args[0] in BEFEHLE:
        return BEFEHLE[args[0]](args[1:])
    if args[:1] and args[0] in ("version", "--version", "-v", "info"):
        print("Stand-in for test databases, not real Docker")
        return 0
    wo = " For a database with the Supabase schemas run `testdb supabase`." if args[:1] == ["compose"] else ""
    raise Fehler(f"`docker {shlex.join(args[:1])}` is not available. There is no real Docker in this Linux, only a stand-in that runs and execs "
                 f"test databases ({DA}).{wo}")


def testdb(args: list[str]) -> int:
    """Der kurze Weg ohne Docker-Skript."""
    was, port = args[0] if args else "", args[1] if len(args) > 1 else ""
    if was == "stop":
        return d_rm(["-f", *[c["name"] for c in reversed(alle()) if c["name"].startswith("testdb-")]])
    if was not in ("supabase", "postgres", "mariadb") or not re.fullmatch(r"\d*", port):
        print("usage: testdb supabase|postgres|mariadb [port]   start a fresh database and print its address\n       testdb stop", file=sys.stderr)
        return 2
    port = int(port or PORT[was])
    sys.stdout.flush()
    still = os.open(os.devnull, os.O_WRONLY)
    echt = os.dup(1)
    os.dup2(still, 1)                                 # die Kennungen von „run“ interessieren hier nicht
    try:
        d_rm(["-f", *[f"testdb-{t}" for t in ((was, "auth", "storage") if was == "supabase" else (was,)) if (ORDNER / f"testdb-{t}").exists()]])
        if was == "mariadb":
            d_run(["-d", "--name", "testdb-mariadb", "-p", f"{port}:3306", "-e", "MARIADB_ROOT_PASSWORD=root", "mariadb"])
        else:
            d_run(["-d", "--name", f"testdb-{was}", "-p", f"{port}:5432", "-e", "POSTGRES_PASSWORD=postgres", "supabase/postgres" if was == "supabase" else "postgres"])
        if was == "supabase":
            db = lesen("testdb-supabase")
            sql(db, "".join(f"alter role {r} with password 'postgres';" for r in ("supabase_auth_admin", "supabase_storage_admin", "authenticator")))
            geheim = "testdb-jwt-secret-with-at-least-32-characters"
            d_run(["-d", "--name", "testdb-auth", *(x for e in (
                f"GOTRUE_DB_DATABASE_URL=postgres://supabase_auth_admin:postgres@testdb-supabase:5432/postgres", "GOTRUE_DB_DRIVER=postgres",
                "API_EXTERNAL_URL=http://localhost:9999", "GOTRUE_SITE_URL=http://localhost:3000", f"GOTRUE_JWT_SECRET={geheim}",
                "GOTRUE_JWT_AUD=authenticated", "GOTRUE_JWT_DEFAULT_GROUP_NAME=authenticated") for x in ("-e", e)), "supabase/gotrue"])
            ende = time.monotonic() + 60
            adresse = f"http://127.0.0.1:{lesen('testdb-auth')['port']}/health"
            while subprocess.run(["curl", "-fsS", adresse], capture_output=True).returncode:
                if time.monotonic() > ende or not lebt(lesen("testdb-auth")):
                    raise Fehler(f"auth did not start:\n{protokoll(lesen('testdb-auth'), 20)}")
                time.sleep(0.2)
            d_run(["-d", "--name", "testdb-storage", "-e", "DATABASE_URL=postgres://supabase_storage_admin:postgres@testdb-supabase:5432/postgres", "supabase/storage-api"])
    finally:
        sys.stdout.flush()
        os.dup2(echt, 1)
    if was == "mariadb":
        print(f"MariaDB on 127.0.0.1:{port}, user root, password root")
    else:
        nutzer, rechner = "supabase_admin" if was == "supabase" else "postgres", f"127.0.0.1:{port}"
        print(f"DATABASE_URL=postgres://{nutzer}:postgres@{rechner}/postgres")
    return 0


if __name__ == "__main__":
    try:
        sys.exit((testdb if Path(sys.argv[0]).name == "testdb" else docker)(sys.argv[1:]))
    except (Fehler, OSError, subprocess.CalledProcessError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(125)
