"""Fehlersuche nach 0.26.1: je Fund ein Test, der vor der Behebung fehlschlug."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint, config, freigaben, gitchat, github, guard, hooks, kommandozeile, mcp, programme, server, sessions, tools, updater, warteschlange, zweig  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402


def git(root, *args):
    r = subprocess.run(["git", *args], cwd=str(root), capture_output=True)
    assert r.returncode == 0, (r.stdout + r.stderr).decode("utf-8", "replace")
    return r.stdout.decode("utf-8", "replace").strip()


def repo(path: Path, **files) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    for k, v in (("user.name", "T"), ("user.email", "t@localhost"), ("core.autocrlf", "false")):
        git(path, "config", k, v)
    for name, text in (files or {"a.txt": "a\n"}).items():
        (path / name).write_text(text, encoding="utf-8")
    git(path, "add", "-A", "-f")
    git(path, "commit", "-q", "-m", "Start")
    return path


# ---------------------------------------------------------------- Warteschlange, Git und Hochladen
def test_queue_keeps_branch_with_own_commits(tmp_path):
    """Hat das Modell selbst committet, ist am Ende nichts mehr offen – der Zweig wurde samt Arbeit gelöscht."""
    root = repo(tmp_path / "p")
    branch, err = warteschlange.start(root, "main", "Neue Datei", 1)
    assert branch, err
    (root / "neu.txt").write_text("Arbeit\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "vom Modell")
    kopf = git(root, "rev-parse", "--short", "HEAD")
    commit, err = warteschlange.finish(root, "main", branch, "Neue Datei")
    assert not err and commit == kopf
    assert git(root, "show", f"{branch}:neu.txt") == "Arbeit"
    leer, _ = warteschlange.start(root, "main", "Nichts", 2)      # ohne Arbeit verschwindet er weiterhin
    assert warteschlange.finish(root, "main", leer, "Nichts") == (None, "") and leer not in git(root, "branch")


@pytest.fixture
def hub(tmp_path):
    root = repo(tmp_path / "p", **{"a.txt": "a\n", ".env.example": "KEY=\n", ".npmrc": "save-exact=true\n"})
    fern = tmp_path / "fern.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(fern))
    git(root, "remote", "add", "origin", str(fern))
    git(root, "push", "-q", "-u", "origin", "main")
    return github.GitHub(""), root, fern


def test_upload_does_not_delete_tracked_files_that_look_like_secrets(hub):
    """`.env.example` im Repo: eine Änderung daran hat die Datei beim Hochladen aus dem Repo gelöscht."""
    gh, root, fern = hub
    (root / ".env.example").write_text("KEY=\nNEU=\n", encoding="utf-8")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    res = gh.push_changes(root, "Änderung", secrets_ok=True)
    assert res["skipped"] == [".env.example"]
    assert ".env.example" in git(fern, "ls-tree", "--name-only", "main").splitlines()
    assert git(fern, "show", "main:a.txt") == "b"


def test_upload_works_when_the_user_deleted_such_a_file(hub):
    gh, root, fern = hub
    (root / ".npmrc").unlink()
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    assert gh.push_changes(root, "Änderung", secrets_ok=True)["committed"] == 2
    assert git(fern, "show", "main:a.txt") == "b"


def test_upload_refuses_without_a_branch(hub):
    """Losgelöster Stand: der Commit gehörte zu keinem Zweig, gemeldet wurde trotzdem „hochgeladen“."""
    gh, root, fern = hub
    git(root, "checkout", "-q", "--detach")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    kopf = git(root, "rev-parse", "HEAD")
    with pytest.raises(github.GitHubError, match="Zweig"):
        gh.push_changes(root, "Änderung", secrets_ok=True)
    assert git(root, "rev-parse", "HEAD") == kopf


def test_rename_counts_old_name_too(tmp_path):
    """Umbenannt: der Commit enthielt nur den neuen Namen, der alte blieb im Repo und als offene Änderung stehen."""
    root = repo(tmp_path / "p", **{"alt.txt": "gleicher Inhalt\n" * 20})
    git(root, "mv", "alt.txt", "neu.txt")
    keep, _ = gitchat.commit_plan(root, None, github.SECRET_PATTERNS)
    gitchat.commit(root, "Umbenannt", keep)
    assert git(root, "ls-tree", "--name-only", "HEAD") == "neu.txt" and not git(root, "status", "--porcelain")


def test_leaving_a_task_branch_after_a_rename(tmp_path, monkeypatch):
    root = repo(tmp_path / "p", **{"alt.txt": "gleicher Inhalt\n" * 20})
    monkeypatch.setattr(zweig, "default_branch", lambda r: "main")
    git(root, "switch", "-q", "-c", "ai/x")
    git(root, "mv", "alt.txt", "neu.txt")
    assert zweig.leave(root)["base"] == "main"
    assert (root / "alt.txt").exists() and git(root, "show", "ai/x:neu.txt")


def test_clone_does_not_open_a_foreign_folder(tmp_path):
    """Zwei Repos gleichen Namens: statt des gewünschten wurde der vorhandene Ordner des anderen geöffnet."""
    a, b = repo(tmp_path / "a" / "app", **{"x.txt": "von a\n"}), repo(tmp_path / "b" / "app", **{"x.txt": "von b\n"})
    ziel, gh = tmp_path / "projekte", github.GitHub("")
    ra = {"name": "app", "full_name": "a/app", "clone_url": str(a)}
    rb = {"name": "app", "full_name": "b/app", "clone_url": str(b)}
    erst = gh.clone(ra, ziel)
    assert gh.clone(ra, ziel) == erst
    zweit = gh.clone(rb, ziel)
    assert (zweit / "x.txt").read_text() == "von b\n" and (erst / "x.txt").read_text() == "von a\n"


def test_git_timeout_is_a_readable_error_and_leaves_no_half_clone(tmp_path, monkeypatch):
    def lang(cmd, **kw):
        if "clone" in cmd:
            (Path(cmd[-1]) / ".git").mkdir(parents=True)
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(github.subprocess, "run", lang)
    monkeypatch.setattr(github, "git_available", lambda: True)
    with pytest.raises(github.GitHubError):
        github.GitHub("").clone({"name": "app", "full_name": "a/app", "clone_url": "https://x/app"}, tmp_path / "z")
    assert not (tmp_path / "z" / "app").exists()


# ---------------------------------------------------------------- Sicherungspunkte
def test_checkpoint_recovers_from_a_stale_lock(tmp_path):
    """Absturz mitten im Sichern: index.lock blieb liegen, danach gab es für das Projekt nie wieder einen Punkt."""
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.txt").write_text("1", encoding="utf-8")
    assert checkpoint.create(root)
    lock = checkpoint._store(root) / "index.lock"
    lock.write_text("")
    os.utime(lock, (time.time() - 3600,) * 2)
    (root / "a.txt").write_text("2", encoding="utf-8")
    cp = checkpoint.create(root)
    assert cp and not lock.exists()
    (root / "a.txt").write_text("3", encoding="utf-8")
    assert checkpoint.restore(root, cp) == ["a.txt"] and (root / "a.txt").read_text() == "2"


def test_restore_never_deletes_files_the_checkpoint_could_not_read(tmp_path, monkeypatch):
    """Unterordner mit leerem Git-Projekt: `git add` erfasste gar nichts, der Punkt war leer. Beim Wiederherstellen
    galten danach alle Dateien als „neu entstanden“ und wurden gelöscht."""
    root = tmp_path / "p"
    (root / "teil").mkdir(parents=True)
    (root / "a.txt").write_text("wichtig", encoding="utf-8")
    (root / "teil" / "b.txt").write_text("auch", encoding="utf-8")
    git(root / "teil", "init", "-q")
    cp = checkpoint.create(root)
    import shutil
    shutil.rmtree(root / "teil" / ".git", ignore_errors=True)
    (root / "neu.txt").write_text("vom Modell", encoding="utf-8")
    if cp:
        checkpoint.restore(root, cp)
    assert (root / "a.txt").exists() and (root / "teil" / "b.txt").exists()


def test_restore_reverts_the_rest_despite_an_empty_inner_repo(tmp_path):
    root = tmp_path / "p"
    (root / "teil").mkdir(parents=True)
    (root / "a.txt").write_text("alt", encoding="utf-8")
    git(root / "teil", "init", "-q")
    (root / "teil" / "b.txt").write_text("b", encoding="utf-8")
    cp = checkpoint.create(root)
    assert cp
    (root / "a.txt").write_text("neu", encoding="utf-8")
    assert checkpoint.restore(root, cp) == ["a.txt"] and (root / "a.txt").read_text() == "alt"
    assert (root / "teil" / "b.txt").exists()


def test_restore_keeps_files_of_an_inner_repo(tmp_path):
    """Unterordner mit eigenem Git-Projekt steckt nur als Verweis im Punkt; ohne sein .git galt der Inhalt als neu."""
    import shutil
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    repo(root / "teil", **{"b.txt": "b\n"})
    cp = checkpoint.create(root)
    shutil.rmtree(root / "teil" / ".git", ignore_errors=True)
    if not (root / "teil" / ".git").exists():             # Windows: schreibgeschützte Objekte bleiben evtl. liegen
        checkpoint.restore(root, cp)
        assert (root / "teil" / "b.txt").exists()


# ---------------------------------------------------------------- Unterhaltungen und Einstellungen speichern
def chat_events(text="Hallo", turn="t1"):
    return [{"type": "turn_start", "turn": turn, "text": text}, {"type": "text", "turn": turn, "delta": "Antwort"},
            {"type": "turn_end", "turn": turn}]


def test_rename_survives_a_crash_while_writing(tmp_path, monkeypatch):
    """Umbenennen schrieb direkt in die Datei der Unterhaltung: ein Absturz dabei ließ nur einen Rest übrig."""
    st = sessions.SessionStore(tmp_path / "s")
    st.save("s1", project=str(tmp_path), events=chat_events(), history=[])
    echt = Path.write_text

    def halb(self, text, *a, **kw):
        echt(self, text[:len(text) // 2], *a, **kw)
        raise OSError("abgestürzt")
    monkeypatch.setattr(Path, "write_text", halb)
    with pytest.raises(OSError):
        st.rename("s1", "Neuer Name")
    monkeypatch.undo()
    assert st.load("s1")["events"]


def test_rebuilt_index_still_knows_free_chats(tmp_path):
    st = sessions.SessionStore(tmp_path / "s")
    st.save("s1", project=str(tmp_path), events=chat_events(), history=[], mode="chat", free=True)
    (tmp_path / "s" / "index.json").write_text("kaputt")
    assert st.list()[0]["free"] is True


def test_saving_waits_for_a_reader(tmp_path, monkeypatch):
    """Windows: Ersetzen scheitert, solange jemand die Datei liest – die Runde wurde dann still nicht gespeichert."""
    st = sessions.SessionStore(tmp_path / "s")
    st.save("s1", project=str(tmp_path), events=chat_events("eins"), history=[])
    if os.name == "nt":
        f = open(tmp_path / "s" / "s1.json", "rb")
        threading.Timer(0.3, f.close).start()
    else:
        echt, n = os.replace, [0]

        def belegt(a, b):
            n[0] += 1
            if n[0] < 3:
                raise PermissionError(13, "belegt")
            return echt(a, b)
        monkeypatch.setattr(config.os, "replace", belegt)
    st.save("s1", project=str(tmp_path), events=chat_events("zwei"), history=[])
    assert st.load("s1")["events"][0]["text"] == "zwei"


def test_github_errors_may_be_plain_texts(monkeypatch):
    """GitHub liefert „errors“ auch als Liste von Texten – das endete in einem AttributeError."""
    import io
    import urllib.error

    def nein(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 422, "", {}, io.BytesIO(b'{"message": "Nein", "errors": ["zu lang"]}'))
    monkeypatch.setattr(github, "_oeffnen", nein)
    with pytest.raises(github.GitHubError, match="zu lang"):
        github.GitHub("t")._req("GET", "/x")


def test_long_chats_keep_their_beginning(tmp_path):
    """Ab 20000 Ereignissen (Antworten kommen in Wort-Häppchen) fiel der Anfang weg – auch in der gespeicherten Datei."""
    bus = server.EventBus()
    for n in range(3):
        bus.publish({"type": "turn_start", "turn": f"t{n}", "text": f"Frage {n}"})
        for i in range(15000):
            bus.publish({"type": "text", "turn": f"t{n}", "delta": f"{i} "})
        bus.publish({"type": "turn_end", "turn": f"t{n}"})
    assert len(bus.log) <= 40000
    ev = sessions.compact_events(bus.log)
    assert [e["text"] for e in ev if e["type"] == "turn_start"] == ["Frage 0", "Frage 1", "Frage 2"]
    assert [e["delta"] for e in ev if e["type"] == "text"] == ["".join(f"{i} " for i in range(15000))] * 3


# ---------------------------------------------------------------- Wettläufe
class Langsam(FakeBackend):
    """Antwortet erst, wenn `weiter` gesetzt ist – oder der Auftrag gestoppt wird."""
    def __init__(self, script=()):
        super().__init__(script)
        self.weiter, self.drin = threading.Event(), threading.Event()

    def chat(self, model, messages, tools, num_ctx, on_token, should_stop):
        self.drin.set()
        while not self.weiter.wait(0.02):
            if should_stop and should_stop():
                raise server.Cancelled()
        return super().chat(model, messages, tools, num_ctx, on_token, should_stop)


def warte(bis, sek=20):
    ende = time.time() + sek
    while time.time() < ende:
        if bis():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def app(tmp_path):
    a = server.App(settings(tmp_path, permission_mode="alles", selftest=False, rule_review=False, model="m",
                            auto_update=False, chat_project=True))
    a._ctx_auto = lambda: False
    a.root = repo(tmp_path / "p")
    a.project = server.Project(str(a.root))
    a.project.refresh()
    a.backend = Langsam()
    a.agent = a._make_agent(a.project)
    yield a
    a.backend.weiter.set()
    if a.agent:
        a.agent.stop()


def ids(app, kind):
    return [e for e in app.bus.log if e.get("type") == kind]


def test_two_messages_at_once_start_only_one_task(app, monkeypatch):
    """Doppelklick oder zwei Fenster: beide sahen „frei“, zwei Aufträge liefen auf demselben Verlauf."""
    app.backend.script = ["A", "B"]
    echt = app.geplant.frei_oder_fehler
    monkeypatch.setattr(app.geplant, "frei_oder_fehler", lambda: (time.sleep(0.2), echt())[1])
    ok, nein = [], []

    def los(text):
        try:
            app.chat(text)
            ok.append(text)
        except ValueError:
            nein.append(text)
    ts = [threading.Thread(target=los, args=(f"Frage {i}?",)) for i in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 1 and len(nein) == 1


def test_stop_right_after_sending_is_not_lost(app, monkeypatch):
    """„Stopp“, bevor der Arbeits-Thread losläuft: wurde beim Start wieder zurückgesetzt."""
    app.backend.script = ["Antwort"]
    echt = app._run_turn

    def spaeter(*a):
        time.sleep(0.2)
        echt(*a)
    monkeypatch.setattr(app, "_run_turn", spaeter)
    app.chat("Was macht das Programm?")
    app.agent.stop()
    app.backend.weiter.set()
    assert warte(lambda: ids(app, "turn_end")) and ids(app, "turn_end")[0]["stopped"] is True


def test_stop_while_a_question_appears_does_not_hang(app):
    """„Stopp“ zwischen Prüfung und Anmeldung der Rückfrage: der Auftrag wartete ewig auf eine Antwort."""
    a = app.agent

    class Offen(dict):
        def __setitem__(self, k, v):
            a._stop = True                           # stop() lief gerade durch und hat die Frage noch nicht gesehen
            super().__setitem__(k, v)
    a._pending = Offen()
    erg = []
    t = threading.Thread(target=lambda: erg.append(a._ask("command", {})), daemon=True)
    t.start()
    t.join(3)
    fertig = list(erg)
    [p["event"].set() for p in list(a._pending.values())]
    assert fertig == ["nein"]


def test_nothing_else_starts_while_the_queue_commits(app, tmp_path, monkeypatch):
    """Zwischen Auftragsende und Commit galt die App als frei: Projektwechsel dort ließ die Warteschlange im
    falschen Projekt committen."""
    anderes = repo(tmp_path / "anderes")
    (anderes / "offen.txt").write_text("offene Arbeit", encoding="utf-8")
    app.backend = Langsam([("write_file", {"path": "neu.txt", "content": "x\n"}), "Fertig."])
    app.agent.backend = app.backend
    app.backend.weiter.set()
    drin, weiter, echt, wo = threading.Event(), threading.Event(), warteschlange.finish, []

    def langsam(root, *a):
        drin.set()
        weiter.wait(10)
        wo.append(Path(root))
        return echt(root, *a)
    monkeypatch.setattr(warteschlange, "finish", langsam)
    app.queue_add("Lege neu.txt an")
    assert drin.wait(20)
    for fn in (lambda: app.open_project(str(anderes)), app.new_chat, lambda: app.chat("Und?"), app.restart):
        with pytest.raises(ValueError):
            fn()
    weiter.set()
    assert warte(lambda: ids(app, "queue_report"))
    assert wo == [app.root] and ids(app, "queue_report")[0]["items"][0]["commit"]
    assert git(anderes, "status", "--porcelain") == "?? offen.txt"


def test_new_chat_during_indexing_stays_empty(app, monkeypatch):
    """Alte Unterhaltung geöffnet, noch beim Einlesen „Neuer Chat“: der neue Chat bekam den alten Verlauf."""
    app.sessions.save("alt", project=str(app.root), events=chat_events(), history=[{"role": "user", "content": "alt"}])
    app.project, app.agent = None, None
    weiter, echt = threading.Event(), server.Project.refresh

    def langsam(self):
        weiter.wait(10)
        return echt(self)
    monkeypatch.setattr(server.Project, "refresh", langsam)
    app.open_session("alt")
    app.new_chat()
    neu = app.agent
    weiter.set()
    assert warte(lambda: not app.indexing)
    assert app.agent is neu and app.agent.history == []


def test_failed_indexing_does_not_block_the_app(app, monkeypatch):
    monkeypatch.setattr(server.Project, "refresh", lambda self: 1 / 0)
    app.open_project(str(app.root))
    assert warte(lambda: not app.indexing, 5) and app.agent


def test_opening_a_missing_project_keeps_the_queue(app, tmp_path):
    """Öffnen scheitert (Ordner weg, Unterhaltung gelöscht) – die wartenden Aufträge waren trotzdem verworfen."""
    app.queue_paused = True
    app.queue_add("Später")
    with pytest.raises(ValueError):
        app.open_project(str(tmp_path / "gibt-es-nicht"))
    with pytest.raises(ValueError):
        app.open_session("gibt-es-nicht")
    assert [q["text"] for q in app.queue] == ["Später"]


def test_task_ends_when_a_changed_file_became_a_folder(app):
    """Fehler beim Zusammenfassen der Änderungen: Der Auftrag endete nie, die App blieb für immer „beschäftigt“."""
    (app.root / "tausch.py").write_text("import os\nos.remove('neu')\nos.mkdir('neu')\n", encoding="utf-8")
    app.backend = app.agent.backend = Langsam([("write_file", {"path": "neu", "content": "x\n"}),
                                               ("run_command", {"command": "python tausch.py"}), "Fertig."])
    app.backend.weiter.set()
    app.chat("Lege neu an")
    assert warte(lambda: ids(app, "turn_end") and not app.agent.busy, 30)


def test_unexpected_error_still_ends_the_task(app, monkeypatch):
    monkeypatch.setattr(app.agent, "_record_stats", lambda *a: 1 / 0)
    app.backend.script = ["Antwort"]
    app.backend.weiter.set()
    app.chat("Was ist das?")
    assert warte(lambda: ids(app, "turn_end") and not app.agent.busy)
    assert "ZeroDivisionError" in ids(app, "turn_end")[0]["error"]


def test_undo_waits_for_the_running_task(app):
    """„Rückgängig“ für einen früheren Auftrag während eines laufenden: änderte Dateien und Verlauf mittendrin."""
    import json
    import urllib.error
    import urllib.request
    httpd = server.serve(app)
    try:
        app.agent.busy = True
        r = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/undo", data=b'{"turn": "x"}',
                                   headers={"X-Kern-Token": app.token, "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=10)
        assert "warten" in json.loads(e.value.read())["error"]
    finally:
        app.agent.busy = False
        httpd.shutdown()


def test_interim_difference_only_for_files_of_the_running_task(app):
    """Klick auf eine Datei in der Umgebung, während der Auftrag läuft."""
    root = app.project.root
    (root / "neu.py").write_text("x = 2\n", encoding="utf-8")
    (root / "geheim.txt").write_text("nicht angefasst\n", encoding="utf-8")
    app.agent.turn_id, app.agent.toolbox.changes = "t1", tools.ChangeSet(originals={"neu.py": b"x = 1\n"})
    f = app.zwischen_diff("t1", "neu.py")
    assert (f["added"], f["removed"]) == (1, 1) and "-x = 1\n+x = 2" in f["diff"]
    for turn, path in (("t0", "neu.py"), ("t1", "geheim.txt"), ("t1", "../a")):
        with pytest.raises(ValueError):
            app.zwischen_diff(turn, path)
    (root / "neu.py").write_text("x = 1\n", encoding="utf-8")
    assert app.zwischen_diff("t1", "neu.py")["diff"] == ""


# ---------------------------------------------------------------- Befehle und ihre Ausgabe
def kasten(tmp_path, antwort="ja", **kw):
    root = tmp_path / "projekt"
    root.mkdir(exist_ok=True)
    fragen = []

    def ask(kind, d):
        fragen.append(d)
        return antwort
    tb = tools.Toolbox(server.Project(str(root)), settings(tmp_path, **kw), ask, lambda: False)
    tb.fragen = fragen
    return tb, root


KIND = """import subprocess, sys
print("hallo", flush=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(8)"])
"""


def test_output_survives_a_child_that_keeps_running(tmp_path):
    """Build-Server bleibt nach dem Befehl laufen und hält die Ausgabe offen: Die ganze Ausgabe ging verloren."""
    tb, root = kasten(tmp_path, permission_mode="alles")
    (root / "bau.py").write_text(KIND, encoding="utf-8")
    assert "hallo" in tb.run("run_command", {"command": "python bau.py"}).text


def test_hook_output_survives_a_child_that_keeps_running(tmp_path):
    (tmp_path / "bau.py").write_text(KIND, encoding="utf-8")
    code, out, _ = hooks.run_code(tmp_path, f'"{sys.executable}" bau.py')
    assert code == 0 and out == "hallo"


def test_endless_output_is_limited(tmp_path):
    import io
    a = programme.Ausgabe(io.BufferedReader(io.BytesIO(b"ANFANG" + b"x" * 30_000_000 + b"ENDE")))
    out = a.fertig()
    assert len(out) < 8_000_000 and out.startswith(b"ANFANG") and out.endswith(b"ENDE") and b"ausgelassen" in out


def test_git_login_is_hidden_in_every_output(tmp_path, monkeypatch):
    """git bekommt den Schlüssel als base64 über die Umgebung – `env` zeigte ihn so im Chat und dem Modell. Gewöhnliche Befehle
    bekommen ihn gar nicht mehr; taucht er trotzdem in einer Ausgabe auf, bleibt er verborgen."""
    import base64
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    tok = "ghp_" + "a1B2" * 9
    geheim = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    tb, root = kasten(tmp_path, permission_mode="alles", github_token=tok)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    (root / "zeig.py").write_text("import os\nprint(sorted(v for k, v in os.environ.items() if k.startswith(('GIT_CONFIG_V', 'GH_T'))))\n"
                                  f"print('AUTHORIZATION: basic {geheim} {tok}')\n", encoding="utf-8")
    r = tb.run("run_command", {"command": "python zeig.py"})
    ev = []
    tb.programs.on_event = ev.append
    p = tb.run("start_program", {"command": "python zeig.py"})
    assert warte(lambda: any(e["type"] == "program_output" for e in ev), 10)
    for text in (r.text, r.detail, p.text, p.detail, str(ev)):
        assert text.count("***") == 2 and geheim not in text and tok not in text


def test_after_change_command_hides_the_login(app, monkeypatch):
    import base64
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    tok = "ghp_" + "a1B2" * 9
    app.settings.values["github_token"] = tok
    (app.root / ".aica").mkdir()
    geheim = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    (app.root / "zeig.py").write_text("import os\nprint('Umgebung:', any('basic' in v for v in os.environ.values()))\n"
                                      f"print('AUTHORIZATION: basic {geheim[:20]}' + '{geheim[20:]}')\n", encoding="utf-8")
    (app.root / hooks.REL_PATH).write_text("*.txt: python zeig.py\n", encoding="utf-8")
    hooks.trust(app.root)
    app.backend = app.agent.backend = Langsam([("write_file", {"path": "neu.txt", "content": "x\n"}), "Fertig."])
    app.backend.weiter.set()
    app.chat("Lege neu.txt an")
    assert warte(lambda: ids(app, "turn_end"))
    text = str(app.bus.log) + str(app.agent.history)
    assert "Umgebung: False" in text and "AUTHORIZATION: basic ***" in text
    assert geheim not in text


# ---------------------------------------------------------------- Dateien unverändert lassen, was nicht gemeint war
def test_old_dos_files_keep_their_umlauts(tmp_path):
    """„ü“ einer DOS-Datei (0x81) gibt es in cp1252 nicht: Nach irgendeiner Änderung stand überall „?“ bzw. „�“."""
    tb, root = kasten(tmp_path, permission_mode="alles")
    alt = "rem Prüfung für Köln, Größe\r\nset A=1\r\n".encode("cp850")
    (root / "lauf.bat").write_bytes(alt)
    tb.run("read_file", {"path": "lauf.bat"})
    assert tb.run("edit_file", {"path": "lauf.bat", "old_text": "set A=1", "new_text": "set A=2"}).ok
    assert (root / "lauf.bat").read_bytes() == alt.replace(b"A=1", b"A=2")


def test_every_file_content_survives_reading_and_writing():
    for data in (bytes(range(256)), "ä\r\nö\nü".encode(), "ä".encode("cp1252"), b"\xef\xbb\xbfx\r\n", b"", b"\n", b"a\r\nb"):
        raw, enc = tools.decode_text(data)
        assert tools.encode_text(raw, raw.replace("\r\n", "\n"), enc) == data


def test_mixed_line_endings_stay_on_untouched_lines(tmp_path):
    tb, root = kasten(tmp_path, permission_mode="alles")
    alt = b"eins\r\nzwei\ndrei\r\nvier\nfuenf\r\nsechs\r\n"
    (root / "m.txt").write_bytes(alt)
    tb.run("read_file", {"path": "m.txt"})
    assert tb.run("edit_file", {"path": "m.txt", "old_text": "drei", "new_text": "DREI\nneu"}).ok
    assert (root / "m.txt").read_bytes() == b"eins\r\nzwei\nDREI\r\nneu\r\nvier\nfuenf\r\nsechs\r\n"


def test_rewriting_a_file_keeps_encoding_and_line_endings(tmp_path):
    tb, root = kasten(tmp_path, permission_mode="alles")
    for name, enc in (("a.ps1", "utf-8-sig"), ("b.txt", "cp1252")):
        (root / name).write_bytes("größe\r\nalt\r\n".encode(enc))
        tb.run("read_file", {"path": name})
        assert tb.run("write_file", {"path": name, "content": "größe\nneu\n"}).ok
        assert (root / name).read_bytes() == "größe\r\nneu\r\n".encode(enc)


def test_search_shows_backslashes_as_they_are(tmp_path):
    tb, root = kasten(tmp_path)
    (root / "sub").mkdir()
    (root / "sub" / "a.py").write_text('x = r"\\d+\\w"\n', encoding="utf-8")
    tb.project.refresh()
    assert tb.run("search", {"pattern": "x = r"}).text.strip().endswith(r'sub/a.py:1: x = r"\d+\w"')


# ---------------------------------------------------------------- Freigaben und Sperrregeln
def test_always_allow_does_not_cover_attached_commands(tmp_path, monkeypatch):
    """„Immer“ für „npx tsc && …“ galt danach für jeden Befehl, der mit npx tsc beginnt – samt Angehängtem."""
    tb, root = kasten(tmp_path, "immer", permission_mode="fragen")
    monkeypatch.setattr(tb, "_ausfuehren", lambda *a: (0, None, "", 0.0))
    for c in ("npx tsc", "npx tsc --watch=false", "npx tsc && node boese.js", "npx tsc | node boese.js"):
        tb.run("run_command", {"command": c})
    assert [f["command"] for f in tb.fragen] == ["npx tsc", "npx tsc && node boese.js", "npx tsc | node boese.js"]
    assert tb._command_key('npm install "a;b"') == "npm install"                 # „;“ im Text ist keine Kette
    assert tb._command_key('python -c "import a"') == 'python -c "import a"'     # Code direkt im Befehl: nur wörtlich
    assert not freigaben.entry("pytest -q\ncurl http://x")


BLOCK = [r'powershell -NoProfile -Command "Remove-Item C:\Daten -Recurse"',
         r'powershell -ExecutionPolicy Bypass -Command "Remove-Item -Recurse C:\Daten"',
         r"powershell Remove-Item C:\Daten -Recurse", r"cmd /s /c rd /s /q C:\Daten", r'cmd /d /c "del C:\Daten\x"',
         "bash -lc 'rm -rf /srv/daten'", r"if exist C:\Daten rd /s /q C:\Daten", r"(rd /s /q C:\Daten)", r"@del C:\Daten\x",
         "cd .. && del *.txt", r"cd /d C:\Daten && del x.txt", "cd sub && rm ../../x", 'bash -c "cd .. && rm x"',
         "cd ..; rm -rf anderes"]
FREI = ["cd sub && rm x.txt", "cd sub && cd .. && del x.txt", "powershell -NoProfile -Command \"Get-ChildItem\"",
        "cmd /c dir", "if exist x.txt del x.txt", "echo (fertig)", "cd sub && npm test", "bash -c 'ls'", "(rm x.txt)"]


@pytest.mark.parametrize("cmd", BLOCK)
def test_delete_guard_sees_through_shells_and_cd(cmd, tmp_path):
    (tmp_path / "sub").mkdir()
    assert guard.check(cmd, tmp_path)[0] == "block"


@pytest.mark.parametrize("cmd", FREI)
def test_delete_guard_lets_normal_commands_through(cmd, tmp_path):
    (tmp_path / "sub").mkdir()
    assert guard.check(cmd, tmp_path) == ("ok", "")


def test_encoded_powershell_command_is_asked(tmp_path):
    assert guard.check("powershell -enc ZABpAHIA", tmp_path)[0] == "ask"


# ---------------------------------------------------------------- Update, Kommandozeile, MCP
def test_failed_update_keeps_the_old_version_complete(tmp_path, monkeypatch):
    """Eine Datei war gesperrt: Das Update brach mittendrin ab und ließ halb alte, halb neue Programmdateien liegen."""
    import io
    import zipfile
    root = tmp_path / "app"
    (root / "kern").mkdir(parents=True)
    alt = {"kern/__init__.py": '__version__ = "1.0"\n', "kern/server.py": "alt\n", "kern/z.py": "alt\n"}
    for rel, text in alt.items():
        (root / rel).write_text(text, encoding="utf-8")
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for rel, text in {"kern/__init__.py": '__version__ = "2.0"\n', "kern/neu.py": "neu\n", "kern/server.py": "neu\n",
                          "kern/z.py": "neu\n"}.items():
            z.writestr("o-kern-abc/" + rel, text)
    monkeypatch.setattr(updater, "latest_release", lambda *a: ("v2.0", "2.0"))
    monkeypatch.setattr(updater, "_request", lambda *a, **kw: puffer.getvalue())
    monkeypatch.setattr(updater, "_pruefsummen", lambda *a: (None, None))
    monkeypatch.setattr(config.time, "sleep", lambda s: None)
    echt = os.replace

    def gesperrt(a, b, **kw):
        if Path(b) == root / "kern" / "z.py":
            raise PermissionError(13, "gesperrt")
        return echt(a, b, **kw)
    monkeypatch.setattr(os, "replace", gesperrt)
    with pytest.raises((updater.UpdateError, OSError)):
        updater.install("o/kern", "", "http://x", root=root)
    monkeypatch.undo()
    assert {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()} == alt


def test_only_one_update_at_a_time(app, monkeypatch):
    gleichzeitig, hoechstens = [0], [0]

    def install(*a):
        gleichzeitig[0] += 1
        hoechstens[0] = max(hoechstens[0], gleichzeitig[0])
        time.sleep(0.2)
        gleichzeitig[0] -= 1
        return {"version": "2"}
    monkeypatch.setattr(server.updater, "install", install)
    ts = [threading.Thread(target=app.install_update) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert hoechstens[0] == 1 and app.update["status"] == "installed"


def test_long_piped_task_is_not_cut(monkeypatch):
    """Gelesen wurden 200001 Bytes statt Zeichen: Ein langer Text mit Umlauten kam still abgeschnitten an."""
    import io
    import types
    text = "ü" * 150_000
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(text.encode()), isatty=lambda: False))
    assert kommandozeile._auftrag(types.SimpleNamespace(prompt="-")) == text


def test_damaged_mcp_file_is_kept():
    f = mcp._file()
    f.write_text('[{"name": "eins", "command": "x"}, {"name": "zw', encoding="utf-8")
    mcp.upsert({"name": "neu", "command": "y"})
    assert [s["name"] for s in mcp.load()] == ["neu"]
    assert any('"eins"' in p.read_text() for p in f.parent.glob("mcp_server.json.defekt-*"))


def test_unreadable_mcp_values_are_not_overwritten(monkeypatch):
    """Werte vom anderen PC lassen sich hier nicht entschlüsseln – irgendein Speichern löschte sie endgültig."""
    import json
    geheim = mcp.geheim.PREFIX + "ZnJlbWQ="
    f = mcp._file()
    f.write_text(json.dumps([{"name": "eins", "command": "x", "env": {"KEY": geheim}, "enabled": True}]), encoding="utf-8")
    mcp.upsert({"name": "zwei", "command": "y"})
    assert next(s for s in json.loads(f.read_text()) if s["name"] == "eins")["env"]["KEY"] == geheim
    mcp.upsert({"name": "eins", "command": "x", "env": {"KEY": "neu"}})
    assert next(s for s in mcp.load() if s["name"] == "eins")["env"]["KEY"] == "neu"


SPAET = """import json, sys, time
for z in sys.stdin:
    m = json.loads(z)
    if m.get("method") == "langsam":
        time.sleep(0.6)
    if "id" in m:
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"x": "y"}}), flush=True)
"""


def test_late_mcp_answers_are_dropped_and_stop_is_no_crash(tmp_path):
    (tmp_path / "s.py").write_text(SPAET, encoding="utf-8")
    c = mcp.Client({"name": "s", "command": sys.executable, "args": [str(tmp_path / "s.py")]})
    c.start(20)
    try:
        with pytest.raises(mcp.McpError):
            c.request("langsam", {}, 0.1)
        assert c.request("schnell", {}, 20) == {"x": "y"}
        assert c._results == {}
        c.alive = lambda: True                       # stop() genau zwischen Prüfung und Schreiben
        p, c.proc = c.proc, None
        with pytest.raises(mcp.McpError):
            c.notify("x")
        c.proc = p
    finally:
        del c.alive
        c.stop()


def test_changes_of_a_big_file_are_compared_quickly(tmp_path):
    """Viele Änderungen in einer großen Datei: Der Vergleich dauerte Minuten – nach jedem Schritt wieder."""
    tb, root = kasten(tmp_path)
    a = "".join(f"function f{i}() {{\n  return 1;\n}}\n\n" for i in range(1500))
    b = "".join(f"function f{i}() {{\n  return {2 if i % 2 else 1};\n}}\n\n" for i in range(1500))
    (root / "g.js").write_text(b, encoding="utf-8", newline="")
    cs = tools.ChangeSet(originals={"g.js": a.encode()})
    t0 = time.perf_counter()
    f = cs.summary(tb.project)[0]
    assert time.perf_counter() - t0 < 5 and f["added"] == f["removed"] == 750
    h = cs.hunks(tb.project, "g.js")
    assert len(h) == 750
    cs.revert_hunk(tb.project, "g.js", 0, h[0])
    assert (root / "g.js").read_text(encoding="utf-8") == b.replace("return 2", "return 1", 1)
