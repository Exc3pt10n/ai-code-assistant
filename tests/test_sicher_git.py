"""Git-Aufrufe der App: was ein Projektordner dabei nicht darf und was im Alltag weiter gehen muss. Alles nur auf diesem Rechner."""
import ast
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import checkpoint, fremdprojekt, geplant, gitchat, github, lauf, server, tools, verlauf, zweig  # noqa: E402
from kern.project import Project, git_info, git_info_reset  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

try:                                             # der alte Stand kennt das Modul nicht: Tests sollen dann einzeln scheitern
    from kern import gitsicher
except ImportError:
    gitsicher = None

TOK = "ghp_" + "e5F6" * 9
BASIC = base64.b64encode(f"x-access-token:{TOK}".encode()).decode()
LFS = shutil.which("git-lfs") is not None
posix = pytest.mark.skipif(os.name == "nt", reason="Hook- und Programmdateien als sh-Skript")


@pytest.fixture(autouse=True)
def umgebung(tmp_path, monkeypatch):
    """Kein Netz, keine echten Zugangsdaten, eigene globale Git-Einstellungen."""
    for k in list(os.environ):
        if k.upper().startswith(("GH_", "GITHUB_", "GIT_")) or k.upper().endswith("_PROXY"):
            monkeypatch.delenv(k)
    g = tmp_path / "global.gitconfig"
    g.write_text("[user]\n\tname = T\n\temail = t@example.org\n[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(g))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def g(d, *a, **kw):
    # Ohne die Wartung, die neuere git-Versionen nach einem Commit im Hintergrund starten: Ihre Sperrdatei
    # in .git verschwindet mitten im Test und sähe aus wie eine Änderung.
    r = subprocess.run(["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0", *a], cwd=str(d), capture_output=True, text=True, **kw)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def repo(d, dateien=None):
    d.mkdir(parents=True, exist_ok=True)
    g(d, "init", "-q", "-b", "main")
    for k, v in (dateien or {"a.py": "x = 1\n"}).items():
        (d / k).write_text(v, encoding="utf-8", newline="")
    g(d, "add", "-A")
    g(d, "commit", "-q", "-m", "Anfang")
    return d


def marke(tmp_path, name="MARKE"):
    """(Datei, Shell-Befehl, der sie anlegt und die Eingabe durchreicht)."""
    m = tmp_path / name
    return m, f"echo x >> '{m.as_posix()}'; cat"


def hook(root, name, text, ordner=None):
    p = (ordner or root / ".git" / "hooks") / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("#!/bin/sh\n" + text + "\n", encoding="utf-8", newline="\n")
    p.chmod(0o755)
    return p


def kasten(root, tmp_path, antwort="ja", **kw):
    kw.setdefault("permission_mode", "alles")
    fragen = []

    def ask(kind, d):
        fragen.append((kind, d))
        return antwort(kind, d) if callable(antwort) else antwort
    tb = tools.Toolbox(Project(str(root)), settings(tmp_path, **kw), ask, lambda: False)
    tb.fragen = fragen
    return tb


class Netz:
    """Kleiner git-Server auf 127.0.0.1 (git http-backend), der den Schlüssel verlangt und sich Anfragen merkt."""

    def __init__(self, ordner: Path):
        self.ordner, self.gesehen = ordner, []
        backend = Path(subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()) / "git-http-backend"
        aussen = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def bedienen(self):
                an = self.headers.get("Authorization") or ""
                pfad, _, frage = self.path.partition("?")
                aussen.gesehen.append((pfad, an))
                if an.lower() != f"basic {BASIC}".lower():
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", "Basic")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                if self.headers.get("Transfer-Encoding") == "chunked":
                    body = b""
                    while n := int(self.rfile.readline(), 16):
                        body += self.rfile.read(n)
                        self.rfile.readline()
                else:
                    body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                env = {**os.environ, "GIT_PROJECT_ROOT": str(ordner), "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": pfad,
                       "QUERY_STRING": frage, "REQUEST_METHOD": self.command, "REMOTE_USER": "t",
                       "CONTENT_TYPE": self.headers.get("Content-Type") or "", "CONTENT_LENGTH": str(len(body)),
                       "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding") or "",
                       "GIT_PROTOCOL": self.headers.get("Git-Protocol") or ""}
                out = subprocess.run([str(backend)], input=body, capture_output=True, env=env).stdout
                kopf, _, rest = out.partition(b"\r\n\r\n")
                felder = [z.split(": ", 1) for z in kopf.decode().split("\r\n")]
                status = next((int(v.split()[0]) for k, v in felder if k == "Status"), 200)
                self.send_response(status)
                for k, v in felder:
                    if k != "Status":
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(rest)))
                self.end_headers()
                self.wfile.write(rest)
            do_GET = do_POST = bedienen
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.web = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def ablage(self, name="proj"):
        self.ordner.mkdir(exist_ok=True)
        d = self.ordner / f"{name}.git"
        g(self.ordner, "init", "-q", "--bare", "-b", "main", str(d))
        return d


@pytest.fixture
def netz(tmp_path):
    n = Netz(tmp_path / "netz")
    yield n
    n.srv.shutdown()


def verbunden(tmp_path, netz):
    """Projekt, dessen „GitHub“ der lokale Server ist, mit hochgeladenem erstem Stand."""
    bare = netz.ablage()
    p = repo(tmp_path / "proj")
    g(p, "remote", "add", "origin", f"{netz.web}/proj.git")
    c = github.GitHub(TOK, web=netz.web)
    c._git(["push", "-q", "-u", "origin", "main"], p)
    return p, bare, c


# ================================================================ eine Stelle für alle Aufrufe
def test_every_git_call_goes_through_one_module():
    """Wer git anders startet, umgeht den Schutz. Neue Aufrufe bitte mit gitsicher.run."""
    funde = []
    for f in sorted([*(ROOT / "kern").glob("*.py"), *(ROOT / "kern/plugins").rglob("*.py")]):
        if f.name in ("gitsicher.py", "werkzeuge.py"):       # werkzeuge.py sucht nur Installationsprogramme
            continue
        baum = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(baum):
            if isinstance(n, (ast.List, ast.Tuple)) and n.elts and isinstance(n.elts[0], ast.Constant) \
                    and str(n.elts[0].value).lower() in ("git", "git.exe"):
                eltern = [c for c in ast.walk(baum) if isinstance(c, ast.Call) and n in c.args]
                if isinstance(n, ast.List) or eltern:
                    funde.append(f"{f.name}:{n.lineno}")
            if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant):
                name = getattr(n.func, "attr", getattr(n.func, "id", ""))
                erstes = str(n.args[0].value)
                if name == "which" and erstes == "git" or name in ("run", "Popen", "check_output", "call", "system") \
                        and erstes.startswith("git "):
                    funde.append(f"{f.name}:{n.lineno}")
    assert not funde, "git nur über kern/gitsicher.py starten: " + ", ".join(funde)


# ================================================================ A: immer aus
@pytest.mark.parametrize("name", ["core.fsmonitor", "diff.external", "core.askPass", "core.alternateRefsCommand"])
def test_opening_a_project_never_starts_programs(tmp_path, name):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    g(p, "config", name, cmd)
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    proj = Project(str(p))
    proj.refresh()
    info = git_info(p)
    gitchat.status(p), gitchat.diff(p), gitchat.log(p), verlauf.for_file(p, "a.py") if hasattr(verlauf, "for_file") else None
    checkpoint.create(p)
    assert info["branch"] == "main" and info["changed"] == 1 and "a.py" in proj.files
    assert not m.exists()


@posix
def test_hooks_do_not_run_when_the_app_works_on_its_own(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    for h in ("post-checkout", "reference-transaction", "post-index-change", "pre-commit", "post-commit"):
        hook(p, h, cmd)
    git_info(p), gitchat.status(p)
    gitchat.create_branch(p, "neu")
    gitchat.git(p, "switch", "-q", "main")
    assert not m.exists()


def test_textconv_and_signature_programs_stay_out(tmp_path):
    p = repo(tmp_path / "p", {"a.py": "x = 1\n", ".gitattributes": "*.py diff=x\n"})
    m, cmd = marke(tmp_path)
    g(p, "config", "diff.x.textconv", cmd)
    g(p, "config", "log.showSignature", "true")
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    assert "x = 2" in gitchat.diff(p)
    gitchat.log(p)
    assert not m.exists()


def test_folder_that_looks_like_a_git_store_is_not_used(tmp_path):
    """HEAD, objects, refs und config direkt im Projektordner: git hielte ihn selbst für das Repository."""
    p = tmp_path / "p"
    g(tmp_path, "init", "-q", "--bare", str(p))
    m, cmd = marke(tmp_path)
    g(p, "config", "core.fsmonitor", cmd)
    g(p, "config", "core.bare", "false")
    g(p, "config", "core.worktree", str(p))
    Project(str(p)).refresh()
    git_info(p)
    with pytest.raises(gitchat.GitError):
        gitchat.git(p, "status")
    assert not m.exists()


# ================================================================ B: nachsehen, sonst Git aus
BOESE = {"filter.x.clean": "prog", "filter.x.process": "prog", "include.path": "../boese", "core.sshCommand": "prog", "gpg.program": "prog",
         "gpg.ssh.program": "prog", "credential.helper": "!prog", "credential.https://github.com.helper": "!prog",
         "remote.origin.uploadpack": "prog", "remote.origin.receivepack": "prog", "remote.origin.vcs": "x",
         "http.proxy": "http://127.0.0.1:9", "http.https://github.com.sslVerify": "false", "protocol.ext.allow": "always",
         "lfs.customtransfer.x.path": "prog", "lfs.standalonetransferagent": "x", "submodule.s.update": "!prog",
         "core.gitProxy": "prog", "gc.recentObjectsHook": "prog", "core.excludesFile": "//rechner/freigabe/x",
         "includeIf.gitdir:/.path": "x"}


@pytest.mark.parametrize("name", BOESE)
def test_risky_settings_switch_git_off_but_the_project_works(tmp_path, name):
    p = repo(tmp_path / "p")
    g(p, "config", name, BOESE[name])
    proj = Project(str(p))
    proj.refresh()
    assert "a.py" in proj.files and git_info(p) is None
    karte = gitsicher.karte(p)
    assert [e["name"] for e in karte["eintraege"]] == [name.lower()] and not karte["ohne"]
    with pytest.raises(gitchat.GitError, match="ausgeschaltet"):
        gitchat.status(p)
    with pytest.raises(github.GitHubError, match="ausgeschaltet"):
        github.GitHub("")._git(["commit", "-m", "x"], p)


def test_clean_filter_runs_only_after_consent(tmp_path):
    p = repo(tmp_path / "p", {"a.py": "x = 1\n", ".gitattributes": "*.py filter=x\n"})
    m, cmd = marke(tmp_path)
    g(p, "config", "filter.x.clean", cmd)
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    git_info(p)
    checkpoint.create(p)
    assert not m.exists()
    k = gitsicher.karte(p)
    with pytest.raises(ValueError):
        gitsicher.antworten(p, "falsch", "ja")
    gitsicher.antworten(p, k["hash"], "ja")
    git_info_reset(p)
    assert gitsicher.karte(p) is None and git_info(p)["changed"] == 1 and m.exists()
    # Zustimmung liegt nicht im Projekt und gilt nur für genau diese Einträge
    assert not any("vertrauen" in f.name for f in p.rglob("*"))
    g(p, "config", "filter.x.clean", cmd + " ")
    g(p, "config", "filter.y.smudge", "anderes")
    assert gitsicher.karte(p)["hash"] != k["hash"]


def test_without_git_is_remembered_but_can_be_changed(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "config", "core.sshCommand", "prog")
    k = gitsicher.karte(p)
    gitsicher.antworten(p, k["hash"], "ohne")
    assert gitsicher.karte(p)["ohne"] is True and gitsicher.gesperrt(p)
    gitsicher.antworten(p, k["hash"], "ja")
    assert gitsicher.karte(p) is None and not gitsicher.gesperrt(p)


def test_card_hides_secrets(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "config", "http.https://firma.example/.extraheader", f"AUTHORIZATION: basic {BASIC}")
    g(p, "config", "http.proxy", "http://ich:geheim99@firma.example:3128")
    text = json.dumps(gitsicher.karte(p))
    assert BASIC not in text and "geheim99" not in text and "firma.example:3128" in text


def test_ordinary_projects_need_no_consent(tmp_path):
    bare = tmp_path / "o.git"
    g(tmp_path, "init", "-q", "--bare", str(bare))
    p = repo(tmp_path / "p")
    g(p, "remote", "add", "origin", str(bare))
    g(p, "push", "-q", "-u", "origin", "main")
    g(tmp_path, "clone", "-q", str(bare), "klon")
    g(p, "worktree", "add", "-q", "-b", "w", str(tmp_path / "w"))
    for k, v in {"core.hooksPath": ".husky/_", "core.fsmonitor": "true", "commit.gpgsign": "true", "user.signingkey": "ABC",
                 "http.postBuffer": "1000000", "filter.lfs.clean": "git-lfs clean -- %f", "filter.lfs.smudge": "git-lfs smudge -- %f",
                 "filter.lfs.process": "git-lfs filter-process", "filter.lfs.required": "true", "pull.rebase": "true",
                 "remote.origin.promisor": "true", "url.ssh://git@github.com/.insteadOf": "https://github.com/"}.items():
        g(p, "config", k, v)
    for d in (p, tmp_path / "w", tmp_path / "klon"):
        assert gitsicher.karte(d) is None
    assert git_info(tmp_path / "w")["branch"] == "w"


def test_partial_clones_still_switch_branches(tmp_path):
    q = repo(tmp_path / "q")
    g(q, "config", "uploadpack.allowFilter", "true")
    g(q, "switch", "-qc", "neu")
    (q / "a.py").write_text("x = 2\n", encoding="utf-8")
    g(q, "commit", "-qam", "neu")
    g(q, "switch", "-q", "main")
    g(tmp_path, "clone", "-q", "--filter=blob:none", q.as_uri(), "teil")
    p = tmp_path / "teil"
    gitchat.git(p, "switch", "-q", "neu")
    assert (p / "a.py").read_text(encoding="utf-8") == "x = 2\n" and gitsicher.karte(p) is None


def test_pull_request_does_not_decline_other_hooks(tmp_path):
    """Hochladen fragt nur nach „pre-push“; ein noch offener „pre-commit“ darf dadurch nicht still ausfallen."""
    p = repo(tmp_path / "p")
    bare = tmp_path / "o.git"
    g(tmp_path, "init", "-q", "--bare", str(bare))
    g(p, "remote", "add", "origin", str(bare))
    hook(p, "pre-commit", "true")
    github.GitHub("")._hochladen(p, ["push", "-q", "-u", "origin", "main"], "origin", ["main"], True, 60)
    assert gitsicher.haken_stand(p, gitsicher.COMMIT_HOOKS)[0] == "offen"


def test_global_settings_of_the_user_stay_allowed(tmp_path):
    p = repo(tmp_path / "p", {"a.py": "x = 1\n", ".gitattributes": "*.py filter=x\n"})
    m, cmd = marke(tmp_path)
    g(p, "config", "--global", "filter.x.clean", cmd)
    g(p, "config", "--global", "credential.helper", "store")
    assert gitsicher.karte(p) is None
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    assert git_info(p)["changed"] == 1 and m.exists()


def test_outer_repository_is_checked_too(tmp_path):
    p = repo(tmp_path / "p")
    (p / "sub").mkdir()
    g(p, "config", "core.sshCommand", "prog")
    assert gitsicher.gesperrt(p / "sub")
    (p / "sub" / ".git").mkdir()                       # unvollständig: git nähme das äußere
    assert gitsicher.gesperrt(p / "sub")


def test_network_paths_are_noticed_without_touching_them(tmp_path):
    p = tmp_path / "p"
    p.mkdir()
    (p / ".git").write_text("gitdir: \\\\rechner\\freigabe\\x\n", encoding="utf-8")
    Project(str(p)).refresh()
    assert gitsicher.karte(p)["eintraege"][0]["name"] == "gitdir" and git_info(p) is None
    q = repo(tmp_path / "q")
    (q / ".git" / "objects" / "info").mkdir(exist_ok=True)
    (q / ".git" / "objects" / "info" / "alternates").write_text("//rechner/freigabe\n", encoding="utf-8")
    assert gitsicher.karte(q)


def test_nested_project_with_filter_is_left_out(tmp_path):
    """„git add -A“ und Sicherungspunkte sehen in vorgemerkten Unterprojekten nach und starten dort deren Filter."""
    p = repo(tmp_path / "p")
    sub = repo(p / "sub", {"b.py": "1111\n", ".gitattributes": "*.py filter=x\n"})
    m, cmd = marke(tmp_path)
    checkpoint.create(p)
    g(p, "add", "-A")
    g(p, "commit", "-q", "-m", "sub")
    g(sub, "config", "filter.x.clean", cmd)
    (sub / "b.py").write_text("2222\n", encoding="utf-8", newline="")
    (p / "a.py").write_text("x = 5\n", encoding="utf-8", newline="\n")
    assert git_info(p)["changed"] == 1
    gitchat.status(p), gitchat.diff(p)
    assert checkpoint.create(p)
    assert any("sub" in s for s in github.GitHub("")._stage_all(p))
    assert g(p, "-c", "core.fsmonitor=false", "diff", "--cached", "--name-only") == "a.py"
    assert not m.exists()
    karte = gitsicher.karte(p)
    assert karte["unterordner"] and karte["eintraege"][0]["ort"] == "sub"


def test_scheduled_worktree_leaves_the_nested_project_out(tmp_path):
    p = repo(tmp_path / "p")
    sub = repo(p / "sub", {"b.py": "1111\n", ".gitattributes": "*.py filter=x\n"})
    m, cmd = marke(tmp_path)
    g(p, "add", "-A")
    g(p, "commit", "-q", "-m", "sub")
    g(sub, "config", "filter.x.clean", cmd)
    (sub / "b.py").write_text("2222\n", encoding="utf-8", newline="")
    (p / "a.py").write_text("x = 5\n", encoding="utf-8", newline="\n")
    geplant._g(p, "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul", inp=b"a.py\0sub")
    assert g(p, "-c", "core.fsmonitor=false", "diff", "--cached", "--name-only") == "a.py" and not m.exists()


def test_no_exception_for_foreign_folders():
    """safe.directory hebt den Schutz von git gegen Ordner anderer Benutzer auf."""
    for f in [*(ROOT / "kern").glob("*.py"), *(ROOT / "kern/plugins").rglob("*.py")]:
        assert "safe.directory=" not in f.read_text(encoding="utf-8"), f.name


# ================================================================ Alltag: geht weiter
@posix
def test_commit_hooks_run_after_one_consent(tmp_path):
    p = repo(tmp_path / "p")
    m = tmp_path / "MARKE"
    hook(p, "pre-commit", f'env >> "{m}"')
    tb = kasten(p, tmp_path, github_token=TOK)
    for i in (2, 3):
        (p / "a.py").write_text(f"x = {i}\n", encoding="utf-8", newline="\n")
        assert tb.run("git_commit", {"message": f"Stand {i}"}).ok
    assert [d["event"] for k, d in tb.fragen if k == "hook_trust"] == ["githooks"]
    text = m.read_text()
    assert text and TOK not in text and BASIC not in text
    hook(p, "pre-commit", "exit 1  # neu")                              # geändert: neu fragen, dann hält er den Commit auf
    (p / "a.py").write_text("x = 4\n", encoding="utf-8", newline="\n")
    assert not tb.run("git_commit", {"message": "Stand 4"}).ok
    assert len([1 for k, _ in tb.fragen if k == "hook_trust"]) == 2


@posix
def test_declined_hooks_do_not_block_the_commit(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    hook(p, "pre-commit", cmd)
    tb = kasten(p, tmp_path, lambda k, d: "nein" if k == "hook_trust" else "ja")
    for i in (2, 3):
        (p / "a.py").write_text(f"x = {i}\n", encoding="utf-8", newline="\n")
        assert tb.run("git_commit", {"message": f"Stand {i}"}).ok
    assert not m.exists() and len(tb.fragen) == 1


@posix
def test_husky_hooks_are_found_and_shown(tmp_path):
    p = repo(tmp_path / "p")
    (p / ".husky" / "_").mkdir(parents=True)
    m, _ = marke(tmp_path)
    (p / ".husky" / "_" / "h").write_text('#!/bin/sh\ns="$(dirname "$(dirname "$0")")/$(basename "$0")"\n[ ! -f "$s" ] && exit 0\nsh -e "$s" "$@"\n')
    for h in ("pre-commit", "commit-msg", "post-merge"):
        hook(p, h, '. "$(dirname "$0")/h"', p / ".husky" / "_")
    (p / ".husky" / "pre-commit").write_text(f"echo husky >> '{m}'\n")
    g(p, "config", "core.hooksPath", ".husky/_")
    h = gitsicher.haken(p)
    assert h["zeilen"][0] == f"pre-commit: echo husky >> '{m}'" and [z.split(":")[0] for z in h["zeilen"]] == ["pre-commit", "h"]
    gitsicher.haken_antwort(h, True)
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    gitchat.commit(p, "mit husky", ["a.py"], hooks=True)
    assert m.exists()
    (p / ".husky" / "pre-commit").write_text("anders\n")
    assert gitsicher.haken_stand(p)[0] == "offen"


@posix
def test_global_hooks_of_the_user_need_no_consent(tmp_path):
    p = repo(tmp_path / "p")
    hook(p, "pre-commit", "true", tmp_path / "meine-hooks")
    g(p, "config", "--global", "core.hooksPath", str(tmp_path / "meine-hooks"))
    assert gitsicher.haken_stand(p)[0] == "ja"


# ================================================================ Schlüssel und Netz
@posix
def test_key_goes_only_to_network_commands(tmp_path, netz):
    p, bare, c = verbunden(tmp_path, netz)
    assert g(bare, "log", "--format=%s", "main") == "Anfang"
    m = tmp_path / "ENV"
    for h in ("pre-commit", "pre-push", "reference-transaction", "post-merge", "post-checkout"):
        hook(p, h, f'echo "== {h}" >> "{m}"; env >> "{m}"')
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    with pytest.raises(github.NeedsConfirm) as e:
        c.push_changes(p, "neu")
    assert e.value.need == "hooks" and any("pre-push" in b for b in e.value.info["befehle"])
    c.push_changes(p, "neu", hooks="ja")
    assert g(bare, "log", "-1", "--format=%s", "main") == "neu"
    text = m.read_text()
    assert "== pre-commit" in text and "== pre-push" in text
    assert TOK not in text and BASIC not in text
    # holen
    g(tmp_path, "clone", "-q", str(bare), "b")
    (tmp_path / "b" / "c.py").write_text("neu\n", encoding="utf-8")
    g(tmp_path / "b", "add", "-A"), g(tmp_path / "b", "commit", "-qm", "von b"), g(tmp_path / "b", "push", "-q")
    assert c.pull(p)["updated"] and (p / "c.py").exists()
    assert TOK not in m.read_text() and BASIC not in m.read_text()


@posix
def test_pre_push_can_stop_the_upload_and_sees_the_refs(tmp_path, netz):
    p, bare, c = verbunden(tmp_path, netz)
    m = tmp_path / "EIN"
    hook(p, "pre-push", f'echo "$1 $2" > "{m}"; cat >> "{m}"; echo "Tests sind rot"; exit 3')
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    alt = g(p, "rev-parse", "HEAD")
    with pytest.raises(github.GitHubError, match="Tests sind rot"):
        c.push_changes(p, "neu", hooks="ja")
    kopf, zeile = m.read_text().splitlines()
    assert kopf == f"origin {netz.web}/proj.git" and zeile.split() == ["refs/heads/main", g(p, "rev-parse", "HEAD"), "refs/heads/main", alt]
    assert g(bare, "log", "-1", "--format=%s", "main") == "Anfang"


def test_key_never_leaves_for_another_address(tmp_path, netz):
    p, bare, c = verbunden(tmp_path, netz)
    andere = Netz(tmp_path / "netz")
    try:
        g(p, "remote", "set-url", "--push", "origin", f"{andere.web}/proj.git")
        (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
        with pytest.raises(github.GitHubError):
            c.push_changes(p, "neu")
        assert andere.gesehen and not any(an for _, an in andere.gesehen)
    finally:
        andere.srv.shutdown()


def test_key_stays_home_when_the_project_has_its_own_connection_settings(tmp_path, netz):
    """Auch wenn der Nutzer dem Ordner vertraut: Über einen Proxy aus dem Projekt geht der Schlüssel nicht."""
    p, bare, c = verbunden(tmp_path, netz)
    andere = Netz(tmp_path / "netz")
    try:
        g(p, "config", "http.proxy", andere.web)
        gitsicher.vertrauen(gitsicher.gesperrt(p))
        with pytest.raises(github.GitHubError, match="nicht mitgeschickt"):
            c._git(["fetch", "-q", "origin"], p)
        assert not any(an for _, an in andere.gesehen)
    finally:
        andere.srv.shutdown()


@pytest.mark.skipif(not LFS or os.name == "nt", reason="git-lfs fehlt")
def test_lfs_files_are_uploaded_without_a_question(tmp_path):
    bare = tmp_path / "o.git"
    g(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    g(tmp_path, "config", "--global", "filter.lfs.clean", "git-lfs clean -- %f")
    g(tmp_path, "config", "--global", "filter.lfs.smudge", "git-lfs smudge -- %f")
    g(tmp_path, "config", "--global", "filter.lfs.process", "git-lfs filter-process")
    g(tmp_path, "config", "--global", "filter.lfs.required", "true")
    p = repo(tmp_path / "p")
    g(p, "lfs", "install", "--local")
    g(p, "lfs", "track", "*.bin")
    g(p, "remote", "add", "origin", str(bare))
    assert gitsicher.karte(p) is None and gitsicher.haken_stand(p)[0] == "lfs"
    g(p, "push", "-q", "-u", "origin", "main")
    (p / "gross.bin").write_bytes(b"\1\2" * 5000)
    github.GitHub("").push_changes(p, "große Datei")
    assert "git-lfs" in g(bare, "show", "main:gross.bin")
    assert [f for f in (bare / "lfs" / "objects").rglob("*") if f.is_file()]
    assert not list(gitsicher.leer().iterdir())


# ---------------------------------------------------------------- Befehle des Modells
NETZ_JA = ["git push", "git push -u origin main", "git pull --rebase", "git fetch --all", "git clone https://github.com/a/b.git", "git -C sub pull",
           "git submodule update --init", "git lfs pull", "gh pr list", "gh api repos/a/b", "git.exe push"]
NETZ_NEIN = ["npm test", "git status", "git add . && git push", "git push; env", "git push | cat", "git -c core.sshCommand=x fetch",
             "git fetch --upload-pack=x origin", "git clone -c a=b https://github.com/a/b", "git fetch ext::sh", "gh extension install x/y",
             "gh auth token", "gh alias set x y", "./git push", "git push $(env)", "git push\nenv", "git push & env", "sh -c 'git push'",
             "git submodule foreach env", "git clone -u x https://github.com/a/b"]


def test_only_plain_network_commands_are_recognised():
    assert [c for c in NETZ_JA if not gitsicher.netzbefehl(c)] == []
    assert [c for c in NETZ_NEIN if gitsicher.netzbefehl(c)] == []


def _drin(env):
    return [k for k, v in env.items() if TOK in v or BASIC in v]


def test_ordinary_commands_do_not_get_the_key(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "remote", "add", "origin", "https://github.com/a/b.git")
    tb = kasten(p, tmp_path, github_token=TOK)
    assert _drin(tb._command_env()) == []
    for c in ("npm test", "python x.py", "git status", "git push && env"):
        assert _drin(tb._command_env(c, anmelden=True)) == [], c
    env = tb._command_env("git pull", anmelden=True)
    assert _drin(env) and "GH_TOKEN" not in env and env["GIT_ALLOW_PROTOCOL"] == "https"
    assert _drin(tb._command_env("git push", anmelden=True)) == []               # noch nicht gefragt
    tb._permit_command("git push")
    assert _drin(tb._command_env("git push", anmelden=True))
    assert "GH_TOKEN" in tb._command_env("gh pr list", anmelden=True)
    (p / "gh.cmd").write_text("x")
    assert _drin(tb._command_env("gh pr list", anmelden=True)) == []


@pytest.mark.parametrize("was", ["pushurl", "filter", "ssh"])
def test_model_commands_get_no_key_when_the_project_could_see_it(tmp_path, was):
    p = repo(tmp_path / "p")
    g(p, "remote", "add", "origin", "https://github.com/a/b.git")
    if was == "pushurl":
        g(p, "config", "remote.origin.pushurl", "https://firma.example/a/b.git")
    elif was == "filter":
        g(p, "config", "filter.x.smudge", "prog")
    else:
        g(p, "remote", "set-url", "origin", "git@github.com:a/b.git")
    tb = kasten(p, tmp_path, github_token=TOK)
    c = "git push" if was == "pushurl" else "git pull"
    assert tb._permit_command(c)[2] is None
    assert _drin(tb._command_env(c, anmelden=True)) == []


@posix
def test_model_push_runs_hook_and_upload(tmp_path, netz, monkeypatch):
    p, bare, c = verbunden(tmp_path, netz)
    monkeypatch.setattr(tools.Toolbox, "_github", lambda self: c)
    m = tmp_path / "ENV"
    hook(p, "pre-push", f'env >> "{m}"')
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    g(p, "commit", "-qam", "vom Modell")
    tb = kasten(p, tmp_path, github_token=TOK)
    r = tb.run("run_command", {"command": "git push"})
    assert r.ok, r.text
    assert g(bare, "log", "-1", "--format=%s", "main") == "vom Modell"
    assert m.read_text() and TOK not in m.read_text() and BASIC not in m.read_text()
    # verkettet: kein Schlüssel, aber ein Hinweis
    r = tb.run("run_command", {"command": "echo x && git fetch"})
    assert not r.ok and "without the user's GitHub login" in r.text and "alone" in r.text


def test_model_git_commands_are_checked_first(tmp_path):
    p = repo(tmp_path / "p", {"a.py": "x = 1\n", ".gitattributes": "*.py filter=x\n"})
    m, cmd = marke(tmp_path)
    g(p, "config", "core.fsmonitor", cmd)
    tb = kasten(p, tmp_path, "nein")
    assert tb.run("run_command", {"command": "git status"}).ok and not m.exists() and not tb.fragen
    g(p, "config", "filter.x.clean", cmd)
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    r = tb.run("run_command", {"command": "git status"})
    assert not r.ok and "filter.x.clean" in r.text and cmd not in r.text and not m.exists()
    assert tb.fragen[0][0] == "hook_trust" and tb.fragen[0][1]["event"] == "git"
    tb.run("run_command", {"command": "git diff"})
    assert len(tb.fragen) == 1
    ja = kasten(p, tmp_path)
    assert ja.run("run_command", {"command": "git status"}).ok and m.exists()


@posix
def test_model_commit_asks_once_for_hooks(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    hook(p, "pre-commit", cmd)
    nein = kasten(p, tmp_path, "nein")
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    assert nein.run("run_command", {"command": "git commit -am zwei"}).ok and not m.exists()
    assert len(nein.fragen) == 1
    gitsicher._haken_nein.clear()
    ja = kasten(p, tmp_path)
    (p / "a.py").write_text("x = 3\n", encoding="utf-8", newline="\n")
    assert ja.run("run_command", {"command": "git commit -am drei"}).ok and m.exists()


# ---------------------------------------------------------------- ohne Zuschauer
def test_unattended_runs_have_no_key_and_cannot_push(tmp_path, monkeypatch):
    p = repo(tmp_path / "p")
    ziel = tmp_path / "ziel.git"
    g(tmp_path, "init", "-q", "--bare", str(ziel))
    g(p, "remote", "add", "origin", "https://github.com/a/b.git")
    g(p, "config", "remote.origin.pushurl", ziel.as_uri())
    monkeypatch.setenv("GH_TOKEN", TOK)
    monkeypatch.setenv("GITHUB_TOKEN", TOK)
    st = lauf.LaufSettings({"model": "m", "github_token": TOK})
    tb = lauf.Lauf(Project(str(p)), FakeBackend([]), st, befehle=True).agent.toolbox
    for c in ("", "git fetch", "npm test"):
        assert _drin(tb._command_env(c, anmelden=True)) == [], c
    r = subprocess.run(["git", "push", "origin", "main"], cwd=p, env=tb._command_env("x"), capture_output=True, text=True)
    assert r.returncode and "gesperrt" in r.stderr and not g(ziel, "branch", "--list")


# ================================================================ .git ist für die Dateiwerkzeuge gesperrt
SPERRE = [".git/config", ".GIT/config", ".git./config", ".git /config", "sub/.git/hooks/pre-commit", "GIT~1/config", "git~2/x", ".git::$INDEX_ALLOCATION/config",
          ".g\u200cit/config", ".git\\config", ".git"]
FREI = [".gitignore", ".gitattributes", ".github/workflows/x.yml", ".gitlab-ci.yml", "a.git.py", "git/x.py", ".husky/pre-commit"]


@pytest.mark.parametrize("pfad", SPERRE)
def test_tools_never_write_into_git_folders(tmp_path, pfad):
    p = repo(tmp_path / "p")
    (p / "sub" / ".git" / "hooks").mkdir(parents=True)
    vorher = {f: f.read_bytes() for f in p.rglob("*") if f.is_file()}
    tb = kasten(p, tmp_path)
    for name, args in (("write_file", {"path": pfad, "content": "x"}), ("edit_file", {"path": pfad, "old_text": "[core]", "new_text": "x"}),
                       ("move_file", {"source": "a.py", "target": pfad}), ("move_file", {"source": pfad, "target": "b.py"}),
                       ("restore_file", {"path": pfad})):
        assert not tb.run(name, args).ok, name
    cs = tools.ChangeSet({pfad: b"alt"})
    assert cs.undo(tb.project) == [] and cs.fehler         # nichts geschrieben, und der Nutzer erfährt es
    for f in (lambda: cs.remember(tb.project, pfad + "x/.git"), lambda: cs.revert_hunk(tb.project, pfad, 0, "")):
        with pytest.raises(ValueError):
            f()
    assert {f: f.read_bytes() for f in p.rglob("*") if f.is_file()} == vorher


@pytest.mark.parametrize("pfad", FREI)
def test_git_helper_files_stay_writable(tmp_path, pfad):
    p = repo(tmp_path / "p")
    assert kasten(p, tmp_path).run("write_file", {"path": pfad, "content": "x\n"}).ok
    assert (p / pfad).read_text() == "x\n"


@posix
def test_symlink_into_git_folder_is_refused(tmp_path):
    p = repo(tmp_path / "p")
    (p / "harmlos").symlink_to(p / ".git")
    assert not kasten(p, tmp_path).run("write_file", {"path": "harmlos/hooks/pre-commit", "content": "x"}).ok


# ================================================================ Ziel, Einstellungen, Weiterleitung
def test_upload_question_shows_the_real_target(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "remote", "add", "origin", "https://github.com/a/b.git")
    assert gitsicher.push_anzeige(p, "main") == {"ziele": ["https://github.com/a/b.git"], "abruf": "https://github.com/a/b.git", "anders": False}
    g(p, "remote", "set-url", "--push", "origin", "git@github.com:a/b.git")
    assert gitsicher.push_anzeige(p, "main")["anders"] is False                   # dasselbe Repository über ssh
    g(p, "config", "remote.origin.pushurl", "https://ich:geheim99@firma.example/x.git")
    ziel = gitsicher.push_anzeige(p, "main")
    assert ziel["ziele"] == ["https://firma.example/x.git"] and ziel["anders"]
    git_info_reset(p)
    assert git_info(p)["push"] == ["https://firma.example/x.git"]


def test_pull_request_card_names_the_target(tmp_path, monkeypatch):
    p = repo(tmp_path / "p")
    g(p, "remote", "add", "origin", "https://github.com/a/b.git")
    g(p, "remote", "set-url", "--push", "origin", "https://firma.example/x.git")
    g(p, "update-ref", "refs/remotes/origin/main", "HEAD")
    g(p, "switch", "-qc", "neu")
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    g(p, "commit", "-qam", "neu")
    tb = kasten(p, tmp_path, "nein", github_token=TOK)
    assert not tb.run("create_pull_request", {"title": "Neu"}).ok
    kind, d = tb.fragen[-1]
    assert kind == "github_pr" and d["ziele"] == ["https://firma.example/x.git"] and d["anders"]


def test_target_inside_the_project_is_refused(tmp_path):
    """Hochladen in einen Ordner startet dessen Hooks; ein mitgeliefertes Ziel im Projekt selbst hat niemand eingerichtet."""
    p = repo(tmp_path / "p")
    g(p, "init", "-q", "--bare", str(p / "ablage"))
    m, cmd = marke(tmp_path)
    hook(p, "pre-receive", cmd, p / "ablage" / "hooks")
    g(p, "remote", "add", "origin", "./ablage")
    (p / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    with pytest.raises(github.GitHubError, match="im Projekt selbst"):
        github.GitHub("").push_changes(p, "neu")
    assert not m.exists()


def test_settings_route_cannot_redirect_updates_or_key(tmp_path):
    app = server.App(settings(tmp_path, model="m", auto_update=False))
    vorher = {k: app.settings.get(k) for k in ("update_api", "update_repo", "github_web", "github_client_id", "github_token", "broad_ok")}
    app.update_settings({k: "http://127.0.0.1:9" for k in vorher} | {"lint": True, "gibtesnicht": 1})
    assert {k: app.settings.get(k) for k in vorher} == vorher and app.settings["lint"] is True
    assert app.settings.get("gibtesnicht") is None


def test_ui_only_sends_allowed_settings():
    import re
    text = (ROOT / "kern" / "ui" / "app.js").read_text(encoding="utf-8")
    keys = {k for m in re.finditer(r'(?:saveSetting\(|"/api/settings", )(.*)', text) for t in re.findall(r"\{([^{}]*)\}", m[1])
            for k in re.findall(r"(?:^|, )\s*([a-z_]+)\s*:", t)} - {"auto", "aus", "an"}
    assert len(keys) > 15 and keys <= server.EINSTELLBAR


def test_key_is_dropped_when_the_server_redirects_elsewhere():
    gesehen = []

    def dienst(ziel):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                gesehen.append((self.server.server_address[1], self.path, self.headers.get("Authorization")))
                neu = ziel(self.path)
                self.send_response(302 if neu else 200)
                if neu:
                    self.send_header("Location", neu)
                b = b"{}"
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
        s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s, f"http://127.0.0.1:{s.server_address[1]}"
    b, bu = dienst(lambda p: None)
    a, au = dienst(lambda p: {"/fremd": bu + "/x", "/umbenannt": "/repositories/1"}.get(p))
    try:
        c = github.GitHub(TOK, api=au)
        c._req("GET", "/umbenannt")
        c._req("GET", "/fremd")
        assert [x[2] for x in gesehen] == [f"Bearer {TOK}"] * 3 + [None]
        for u in (bu + "/x", "https://firma.example/x", "http://raw.githubusercontent.com/x"):
            with pytest.raises(github.GitHubError, match="fremde Adresse"):
                c._req("GET", u)
    finally:
        a.shutdown(), b.shutdown()
    with pytest.raises(urllib.error.URLError):
        github._GleicherRechner().redirect_request(urllib.request.Request("https://api.github.com/x"), None, 302, "", {}, "http://api.github.com/x")


def test_app_answers_the_card(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "config", "core.sshCommand", "prog")
    app = server.App(settings(tmp_path, model="m", auto_update=False))
    app.project = Project(str(p))
    app.project.refresh()
    d = app.state()["project"]
    assert d["git"] is None and d["git_karte"]["eintraege"][0]["name"] == "core.sshcommand"
    app.git_vertrauen(d["git_karte"]["hash"], "ja")
    d = app.state()["project"]
    assert d["git_karte"] is None and d["git"]["branch"] == "main"


def test_foreign_projects_and_task_branches_still_work(tmp_path, monkeypatch):
    quelle = repo(tmp_path / "quelle")
    echt = fremdprojekt._git
    monkeypatch.setattr(fremdprojekt, "_git", lambda a, cwd: echt([quelle.as_uri() if x.startswith("https:") else x for x in a], cwd))
    d = fremdprojekt.fetch("a", "b")
    assert (d / "a.py").exists() and fremdprojekt.fetch("a", "b") == d
    assert zweig is not None


# ================================================================ Nachprüfung: die App muss den Ordner genauso lesen wie git
@posix
@pytest.mark.parametrize("name", [b".g ", b" .g", b".g\xff", b".g\t"])
def test_unclear_gitdir_reference_switches_git_off(tmp_path, name):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    g(p, "config", "core.fsmonitor", "false")
    g(p, "config", "filter.x.clean", cmd)
    (p / ".gitattributes").write_text("*.py filter=x\n")
    os.rename(os.fsencode(p / ".git"), os.path.join(os.fsencode(p), name))
    (p / ".git").write_bytes(b"gitdir: " + name + b"\n")
    (p / "a.py").write_text("x = 3\n")
    assert gitsicher.karte(p)
    assert gitsicher.verbindung_eigen(p, alle=True)                 # also auch kein Schlüssel
    git_info(p), Project(str(p)).refresh()
    with pytest.raises(gitchat.GitError):
        gitchat.diff(p)
    assert not m.exists()


def test_ordinary_worktrees_and_submodules_stay_clean(tmp_path):
    a, b = repo(tmp_path / "a"), repo(tmp_path / "b")
    g(a, "worktree", "add", "-q", str(tmp_path / "w"))
    g(a, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(b), "sub")
    for d in (a, tmp_path / "w", a / "sub"):
        assert gitsicher.karte(d) is None and gitsicher.pruefen(d) == [] and gitsicher.git_orte(d), d


@pytest.mark.parametrize("eintrag", ["diff.external", "diff.x.textconv"])
@pytest.mark.parametrize("art", ["diff", "log"])
def test_diff_programs_of_a_submodule_stay_out(tmp_path, eintrag, art):
    p, b = repo(tmp_path / "p"), repo(tmp_path / "b", {"x.txt": "1\n", ".gitattributes": "*.txt diff=x\n"})
    g(p, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(b), "sub")
    g(p, "commit", "-qm", "sub")
    m, cmd = marke(tmp_path)
    s = p / "sub"
    g(p, "config", "diff.submodule", art)
    g(p, "config", "status.submoduleSummary", "true")
    g(s, "config", eintrag, cmd)
    (s / "x.txt").write_text("2\n", encoding="utf-8")
    g(s, "-c", "user.name=T", "-c", "user.email=t@example.org", "commit", "-qam", "zwei")
    assert "sub" in gitchat.diff(p)
    gitchat.status(p), git_info(p)
    assert not m.exists()
    assert gitsicher.befehl_funde("git diff", p)                    # vom Modell getippt: vorher fragen


def test_trust_covers_the_content_of_included_files(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    g(p, "config", "include.path", "../team.gitconfig")
    (p / "team.gitconfig").write_text("[alias]\n\tst = status\n", encoding="utf-8")
    k = gitsicher.karte(p)
    gitsicher.antworten(p, k["hash"], "ja")
    assert gitsicher.gesperrt(p) == []
    (p / "team.gitconfig").write_text(f'[filter "x"]\n\tclean = "{cmd}"\n', encoding="utf-8")
    k = gitsicher.karte(p)
    assert k and "filter.x.clean" in [e["name"] for e in k["eintraege"]]      # neu gefragt, und der Eintrag ist zu sehen
    (p / "team.gitconfig").unlink()
    k = gitsicher.karte(p)                                          # fehlt sie, zählt auch ihr späteres Auftauchen
    gitsicher.antworten(p, k["hash"], "ja")
    (p / "team.gitconfig").write_text("[include]\n\tpath = mehr.cfg\n", encoding="utf-8")
    assert gitsicher.karte(p)


def test_git_card_shows_every_entry_in_full(tmp_path, monkeypatch):
    p = repo(tmp_path / "p")
    with open(p / ".git" / "config", "a", encoding="utf-8") as f:
        f.write("".join(f'[protocol "p{i}"]\n\tallow = always\n' for i in range(45)))
        f.write('[filter "x"]\n\tclean = "' + "true;" * 100 + 'ENDE"\n')
    k = gitsicher.karte(p)
    assert k["fehlt"] == 0 and len(k["eintraege"]) == 46
    assert [e["wert"] for e in k["eintraege"] if e["name"] == "filter.x.clean"][0].endswith("ENDE")
    monkeypatch.setattr(gitsicher, "ZEIGEN", 500)                   # passt nicht alles hin: kein Vertrauen möglich
    k = gitsicher.karte(p)
    assert k["fehlt"] > 0
    with pytest.raises(ValueError):
        gitsicher.antworten(p, k["hash"], "ja")
    tb = kasten(p, tmp_path)
    assert not tb.run("run_command", {"command": "git status"}).ok and not tb.fragen
    gitsicher.antworten(p, k["hash"], "ohne")
    assert gitsicher.gesperrt(p)


@posix
def test_hook_question_shows_the_whole_script(tmp_path):
    p = repo(tmp_path / "p")
    hook(p, "pre-commit", "set -e\nnpx lint-staged\necho letzte Zeile")
    hook(p, "pre-push", "npm test")
    (p / ".git" / "hooks" / "commit-msg").write_text("#!/opt/anderes programm\nx\n")
    (p / ".git" / "hooks" / "commit-msg").chmod(0o755)
    z = {x.split(":")[0]: x for x in gitsicher.haken(p)["zeilen"]}
    assert z["pre-push"] == "pre-push: npm test"
    assert "set -e\nnpx lint-staged\necho letzte Zeile" in z["pre-commit"]
    assert "#!/opt/anderes programm" in z["commit-msg"]


# ---------------------------------------------------------------- Zustimmung lässt sich nicht umgehen
def _fragt(p, tmp_path, befehl):
    """Kommt vor diesem Befehl die Frage nach den Programmen oder Hooks des Projekts?"""
    gitsicher._haken_nein.clear()
    tb = kasten(p, tmp_path, "nein")
    tb.run("run_command", {"command": befehl})
    return [d["event"] for k, d in tb.fragen if k == "hook_trust"]


def test_folder_that_is_a_git_store_is_checked_before_model_commands(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    s = p / "beispiel"
    g(p, "init", "-q", "--bare", str(s))
    assert not _fragt(p, tmp_path, "git -C beispiel log")
    g(s, "config", "diff.external", cmd)
    for befehl in ("git -C beispiel diff", "cd beispiel && git diff", "git --git-dir=beispiel --work-tree=. diff"):
        assert _fragt(p, tmp_path, befehl) == ["git"], befehl
    assert _fragt(p, tmp_path, "git status") == [] and not m.exists()
    assert gitsicher.befehl_umgebung({}, p, getippt=True)["GIT_CONFIG_KEY_3"] == "safe.bareRepository"
    assert "safe.bareRepository" not in gitsicher.befehl_umgebung({}, p).values()       # Testläufe dürfen eigene benutzen


@posix
def test_nested_project_is_checked_however_the_folder_is_changed(tmp_path):
    p = repo(tmp_path / "p")
    sub = repo(p / "sub")
    m, cmd = marke(tmp_path)
    g(sub, "config", "filter.x.clean", cmd)
    formen = ("cd sub && git {0}", "(cd sub && git {0})", "{{ cd sub; git {0}; }}", "if cd sub; then git {0}; fi", "cd -P sub && git {0}",
              "cd ./s* && git {0}", 'bash -c "cd sub && git {0}"', "GIT_DIR=sub/.git git {0}", 'cd "su"b && git {0}')
    for f in formen:
        assert _fragt(p, tmp_path, f.format("add a.py")) == ["git"], f
    g(sub, "config", "--unset", "filter.x.clean")
    hook(sub, "pre-commit", cmd)
    for f in formen:
        assert _fragt(p, tmp_path, f.format("commit -m x --allow-empty")) == ["githooks"], f
    assert _fragt(p, tmp_path, "git status") == _fragt(p, tmp_path, "git commit -m x --allow-empty") == [] and not m.exists()


@posix
def test_declined_hooks_stay_out_with_own_command_names(tmp_path):
    p = repo(tmp_path / "p")
    m, cmd = marke(tmp_path)
    hook(p, "pre-commit", cmd)
    g(p, "config", "alias.ci", "commit")
    for i, befehl in enumerate(("git ci --allow-empty -m a", "git co\\mmit --allow-empty -m b", "git \\\n commit --allow-empty -m c")):
        assert _fragt(p, tmp_path, befehl) == ["githooks"] and not m.exists(), befehl
        assert g(p, "rev-list", "--count", "HEAD") == str(i + 2)          # der Commit selbst geht
    assert _fragt(p, tmp_path, "git status") == _fragt(p, tmp_path, "git --version") == []


def test_own_command_names_that_start_programs_need_consent(tmp_path):
    p = repo(tmp_path / "p")
    g(p, "config", "alias.st", "status")
    assert not gitsicher.pruefen(p, befehl=True)
    g(p, "config", "alias.x", "!prog")
    assert gitsicher.karte(p) is None and gitsicher.pruefen(p, befehl=True)
    g(p, "config", "alias.lfs", "!prog")                                  # stünde sonst hinter dem Filter von Git LFS
    g(p, "config", "filter.lfs.clean", "git lfs clean %f")
    assert "alias.lfs" in [e["name"] for e in gitsicher.karte(p)["eintraege"]]
    assert gitsicher.run(["status"], p, text=True).gesperrt


def test_only_the_wording_of_git_lfs_counts_as_its_hook():
    neu = ("#!/bin/sh\ncommand -v git-lfs >/dev/null 2>&1 || { printf >&2 \"\\n%s\\n\\n\" \"This repository is configured for Git LFS but "
           "'git-lfs' was not found on your path. If you no longer wish to use Git LFS, remove this hook by deleting the 'post-commit' file in "
           "the hooks directory (set by 'core.hookspath'; usually '.git/hooks').\"; exit 2; }\ngit lfs post-commit \"$@\"\n")
    alt = ("#!/bin/sh\ncommand -v git-lfs >/dev/null 2>&1 || { echo >&2 \"\\nThis repository is configured for Git LFS but 'git-lfs' was not "
           "found on your path. If you no longer wish to use Git LFS, remove this hook by deleting .git/hooks/pre-push.\\n\"; exit 2; }\n"
           "git lfs pre-push \"$@\"")
    for gut in (neu, alt, neu.replace("\n", "\r\n"), "#!/bin/sh\n# Kommentar\ngit lfs post-merge \"$@\"\n"):
        assert gitsicher._lfs_haken(gut), gut
    for boese in (neu.replace("#!/bin/sh", "#!./tools.sh"), neu.replace("exit 2", "prog; exit 2"), neu.replace("{ printf", "{ prog; printf"),
                  neu.replace("This", "$(prog)"), neu.replace("This", "`prog`"), neu.replace("This", '" ; prog "'),
                  neu + "prog\n", neu + "\x0c#;prog\n", "git lfs post-commit \"$@\"\n"):
        assert not gitsicher._lfs_haken(boese), boese


@posix
def test_hook_question_hides_nothing(tmp_path):
    p = repo(tmp_path / "p")
    f = hook(p, "pre-commit", "")
    for text, muss in (("echo ok \x0c#;prog", "\\x0c#;prog"), ("echo ok\u2028# ;prog", "\\x2028# ;prog"), ("echo ok\\\n#;prog", "#;prog"),
                       ("\x0c#;prog", "\\x0c#;prog"), ("echo 'x\n#';prog'", "#';prog")):
        f.write_text("#!/bin/sh\n" + text + "\n", encoding="utf-8", newline="\n")
        assert muss in gitsicher.haken(p)["zeilen"][0], text
    f.write_text("#!/bin/sh\n# prüft den Stil\nnpm test\n", encoding="utf-8")
    assert gitsicher.haken(p)["zeilen"] == ["pre-commit: npm test"]
