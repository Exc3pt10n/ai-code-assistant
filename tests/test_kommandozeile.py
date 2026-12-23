"""Sprint 21, I3: Aufruf ohne Oberfläche – echter Prozess gegen einen nachgestellten Ollama-Server."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import kommandozeile, lauf  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend  # noqa: E402

GEHEIM = "ghp_" + "a1B2" * 9


class Ollama:
    """Antwortet nach Drehbuch: Text oder (Werkzeug, Argumente); ein Eintrag „warten“ antwortet nie."""

    def __init__(self, script):
        self.script, self.seen = list(script), []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, d):
                b = (json.dumps(d) + "\n").encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self._json({"models": [{"name": "m:latest", "size": 5, "details": {}}]} if self.path == "/api/tags"
                           else {"models": []} if self.path == "/api/ps" else {"version": "0.13.0"})

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path == "/api/show":
                    return self._json({"capabilities": ["tools"], "model_info": {}})
                outer.seen.append(b)
                x = outer.script.pop(0) if outer.script else "Fertig."
                if x == "warten":
                    time.sleep(30)
                    return None
                msg = {"role": "assistant", "content": x if isinstance(x, str) else ""}
                if not isinstance(x, str):
                    msg["tool_calls"] = [{"function": {"name": x[0], "arguments": x[1]}}]
                return self._json({"message": msg, "done": True, "prompt_eval_count": 100, "eval_count": 30,
                                   "eval_duration": 10**9, "prompt_eval_duration": 10**8})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def welt(tmp_path):
    """Projekt, Datenordner und ein Starter für den Aufruf."""
    proj, home = tmp_path / "projekt", tmp_path / "home"
    proj.mkdir()
    home.mkdir()
    (proj / "app.py").write_text("x = 1\n", encoding="utf-8")
    servers = []

    def start(script, *args, stdin=None, popen=False, **st):
        srv = Ollama(script)
        servers.append(srv)
        (home / "settings.json").write_text(json.dumps({
            "ollama_url": srv.url, "model": "m:latest", "permission_mode": "alles", "last_seen_version": "9",
            "rule_review": False, **st}), encoding="utf-8")
        env = dict(os.environ, KERN_HOME=str(home), PYTHONPATH=str(ROOT), KERN_LSP="aus")
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
        p = subprocess.Popen([sys.executable, "-m", "kern", *args], cwd=str(proj), env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, **kw)
        if popen:
            return p, srv
        out, err = p.communicate(stdin, timeout=60)
        return p.returncode, out.decode("utf-8"), err.decode("utf-8"), srv
    start.proj, start.home = proj, home
    yield start
    for s in servers:
        s.srv.shutdown()


def names(srv):
    return {t["function"]["name"] for t in srv.seen[0].get("tools") or []}


def test_read_only_text_answer(welt):
    code, out, err, srv = welt([("read_file", {"path": "app.py"}), "In app.py steht ünser x."], "-p", "Was steht in app.py?")
    assert code == 0 and out.replace("\r\n", "\n") == "In app.py steht ünser x.\n"
    assert "nur lesen" in err and "app.py" in err                      # Fortschritt nur auf stderr
    assert not names(srv) & {"write_file", "edit_file", "run_command", "ask_user", "git_commit", "start_program"}


def test_json_stdin_and_open_app_stays_untouched(welt):
    before = None

    def snap():
        return {str(p.relative_to(welt.home)): p.read_bytes() for p in welt.home.rglob("*") if p.is_file()}
    (welt.home / "sitzungen").mkdir()
    (welt.home / "sitzungen" / "index.json").write_text("{}", encoding="utf-8")
    p, srv = welt(["Grüße"], "-p", "-", "--format", "json", "--quiet", stdin=b"", popen=True, github_token=GEHEIM)
    before = snap()
    out, err = p.communicate("Prüfe das Projekt".encode("utf-16"), timeout=60)       # PowerShell schickt gern UTF-16
    res = json.loads(out)
    assert p.returncode == 0 and err == b"" and out.isascii()
    assert res["ok"] and res["status"] == "fertig" and res["antwort"] == "Grüße" and res["modell"] == "m:latest"
    assert res["rechte"] == {"schreiben": False, "befehle": False} and res["dateien"] == []
    assert "Prüfe das Projekt" in str(srv.seen[0]["messages"][-1]["content"])
    assert snap() == before                                 # weder Einstellungen noch Chats, Messwerte oder Protokoll
    assert GEHEIM not in json.dumps(srv.seen) and GEHEIM.encode() not in out


def test_writing_needs_the_option(welt):
    call = ("write_file", {"path": "neu.md", "content": "hallo\n"})
    code, out, _, _ = welt([call, "Das geht hier nicht."], "-p", "Lege neu.md an", "--format", "json")
    res = json.loads(out)
    assert not (welt.proj / "neu.md").exists() and res["dateien"] == []
    assert res["abgelehnt"] and "neu.md" in res["abgelehnt"][0]["schritt"]
    code, out, _, srv = welt([call, "Angelegt."], "-p", "Lege neu.md an", "--write")
    assert code == 0 and (welt.proj / "neu.md").read_text(encoding="utf-8") == "hallo\n"
    assert "Geänderte Dateien:" in out and "neu.md" in out


def test_commands_need_the_option_and_risky_ones_are_listed(welt):
    mark = 'python -c "open(\'lief.txt\',\'w\')"'.replace("python", f'"{sys.executable}"' if os.name != "nt" else "python")
    _, out, _, _ = welt([("run_command", {"command": mark}), "Fertig."], "-p", "Lege neu.md an", "--write", "--format", "json")
    assert not (welt.proj / "lief.txt").exists() and "lief.txt" in json.loads(out)["abgelehnt"][0]["schritt"]
    _, out, _, _ = welt([("run_command", {"command": mark}), ("run_command", {"command": "git push --force"}),
                         ("run_command", {"command": "git commit -am x"}), "Fertig."],
                        "-p", "Führe die Prüfung aus", "--commands", "--format", "json")
    assert (welt.proj / "lief.txt").exists()
    assert [a["schritt"] for a in json.loads(out)["abgelehnt"]] == ["Führe aus: git push --force", "Führe aus: git commit -am x"]


def test_wrong_calls_return_2(welt, tmp_path):
    for args in (["-p", "x", "--project", str(tmp_path / "fehlt")], ["-p", "  "], ["-p", "x", "--timeout", "0"],
                 ["-p", "x", "--max-steps", "0"], ["-p", "x", "--project", str(Path.home())]):
        code, out, err, srv = welt([], *args)
        assert code == 2 and out == "" and err.startswith("Fehler:") and not srv.seen, args
    code, out, _, _ = welt([], "-p", "x", "--format", "json", model="")
    assert code == 2 and json.loads(out)["status"] == "falscher_aufruf"


def test_server_down_step_limit_and_timeout(welt):
    code, out, err, _ = welt([], "-p", "Was ist das?", "--format", "json", ollama_url="http://127.0.0.1:9")
    assert code == 1 and json.loads(out)["status"] == "fehler" and json.loads(out)["fehler"]
    reads = [("write_file", {"path": f"d{i}.md", "content": f"{i}\n"}) for i in range(9)]
    code, out, _, srv = welt(reads, "-p", "Lege neun Dateien an", "--write", "--max-steps", "2", "--format", "json")
    assert code == 3 and json.loads(out)["status"] == "unvollstaendig" and len(srv.seen) == 2
    # ohne --max-steps gilt die Einstellung, und solange es vorangeht, wird sie verlängert
    more = [("write_file", {"path": f"e{i}.md", "content": f"{i}\n"}) for i in range(9)]
    code, out, _, srv = welt(more + ["Fertig."], "-p", "Lege neun Dateien an", "--write", "--format", "json", max_steps=4)
    assert code == 0 and len(json.loads(out)["dateien"]) == 9
    t0 = time.time()
    code, out, _, _ = welt(["warten"], "-p", "Was ist das?", "--timeout", "2", "--format", "json")
    assert code == 124 and json.loads(out)["status"] == "zeitgrenze" and time.time() - t0 < 25


def test_ctrl_c_ends_with_130_and_a_result(welt):
    p, srv = welt(["warten"], "-p", "Was ist das?", "--format", "json", popen=True)
    for _ in range(200):
        if srv.seen:
            break
        time.sleep(0.1)
    assert srv.seen
    # Windows: Strg+C lässt sich an eine eigene Prozessgruppe nicht schicken, Strg+Untbr läuft durch denselben Weg
    p.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 130 and json.loads(out)["status"] == "abgebrochen"


def test_red_tests_return_4(welt):
    (welt.proj / "test_app.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                                           "        self.assertEqual(1, 2)\n", encoding="utf-8")
    code, out, _, _ = welt([("edit_file", {"path": "app.py", "old_text": "x = 1", "new_text": "x = 3"})] + ["Fertig."] * 20,
                           "-p", "Setze x in app.py auf 3", "--write", "--commands", "--format", "json")
    res = json.loads(out)
    assert code == 4 and res["status"] == "pruefung_rot" and res["dateien"][0]["path"] == "app.py"


# ---------------------------------------------------------------- Bausteine
def test_git_commands_that_change_something():
    for c in ("git commit -m x", 'cmd /c "git switch main"', "cd a && git -C .. push", "git.exe checkout main",
              "git -c user.name=x commit", "git --no-pager stash", "ls; gh pr create", "gh api x",
              'git -C "C:\\Mein Ordner" merge x', "git update-ref refs/heads/main HEAD"):
        assert lauf.git_schreibt(c), c
    for c in ("git status", "git --no-pager diff --stat", "git log -3", "python -m pytest", "npm test", "cat .git/config",
              "npm run git-info", "echo weigh"):
        assert not lauf.git_schreibt(c), c


def test_fast_rename_respects_read_only(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("def alt():\n    return 1\n\nalt()\n", encoding="utf-8")
    p = Project(str(root))
    p.refresh()
    st = lauf.LaufSettings({"model": "m", "permission_mode": "alles"})
    lauf.Lauf(p, FakeBackend(["Nein."] * 3), st).ausfuehren("Benenne die Funktion alt in neu um")
    assert "def alt" in (root / "a.py").read_text(encoding="utf-8")


def test_push_from_scripts_goes_nowhere(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    p = Project(str(root))
    p.refresh()
    env = lauf.Lauf(p, FakeBackend([]), lauf.LaufSettings({"model": "m"}), befehle=True).agent.toolbox._command_env()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "--allow-empty", "-m", "x"],
                   cwd=root, check=True)
    for url in ("https://127.0.0.1:9/x.git", "git@127.0.0.1:x.git"):
        r = subprocess.run(["git", "push", url, "HEAD:refs/heads/x"], cwd=root, env=env, capture_output=True, text=True)
        assert r.returncode and "gesperrt" in r.stderr


def test_settings_copy_never_saves(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text("{kaputt", encoding="utf-8")
    st = lauf.LaufSettings(path=f)
    st.update(model="x")
    st.add_recent_project("y")
    assert f.read_text(encoding="utf-8") == "{kaputt" and list(tmp_path.iterdir()) == [f] and st.notices


def test_stdin_encodings():
    for enc in ("utf-8", "utf-8-sig", "utf-16"):
        assert kommandozeile._entziffern("Prüfe".encode(enc)) == "Prüfe"


def test_memory_follows_the_loaded_model(monkeypatch):
    from kern import kontext

    class B:
        name = "ollama"

        def __init__(self, ps):
            self._ps = ps

        def ps(self):
            return self._ps
    st = lauf.LaufSettings({"model": "m", "num_ctx": 24576, "ctx_auto": True})
    kommandozeile._gedaechtnis(B([{"name": "m:latest", "context": 81920}]), st)
    assert st["num_ctx"] == 81920                                   # sonst lüde Ollama das Modell neu
    monkeypatch.setattr(kontext, "before_turn", lambda b, m, c: 65536)
    monkeypatch.setattr(kontext, "eingemessen", lambda b, m: True)
    kommandozeile._gedaechtnis(B([]), st)
    assert st["num_ctx"] == 65536
    # noch nie eingemessen: messen statt vorsichtig schätzen (PC-Test 0.28.8: 32.768 statt 81.920)
    from kern import hardware
    monkeypatch.setattr(kontext, "eingemessen", lambda b, m: False)
    monkeypatch.setattr(kontext, "_usage", lambda: (2.3, 24.0))
    monkeypatch.setattr(kontext, "fit", lambda b, m, c: (98304, 100))
    for art, erwartet in (("vram", 98304), ("ram", 65536)):
        monkeypatch.setattr(hardware, "detect", lambda art=art: {"model_mem": {"kind": art}})
        kommandozeile._gedaechtnis(B([]), st)
        assert st["num_ctx"] == erwartet
    st.values.update(ctx_auto=False, num_ctx=30000)
    kommandozeile._gedaechtnis(B([]), st)
    assert st["num_ctx"] == 30000


def test_log_dir_keeps_the_measurements_of_this_run(welt, tmp_path):
    ziel = tmp_path / "protokoll"
    code, *_ = welt(["Hallo."], "-p", "Sag Hallo", "--log-dir", str(ziel))
    assert code == 0
    assert json.loads((ziel / "messungen.jsonl").read_text(encoding="utf-8"))["model_calls"] == 1
    assert "Hallo." in (ziel / "letzter_verlauf.json").read_text(encoding="utf-8")
