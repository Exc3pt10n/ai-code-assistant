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

from kern import checkpoint, config, gitchat, github, sessions, warteschlange, zweig  # noqa: E402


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
    monkeypatch.setattr(github.urllib.request, "urlopen", nein)
    with pytest.raises(github.GitHubError, match="zu lang"):
        github.GitHub("t")._req("GET", "/x")
