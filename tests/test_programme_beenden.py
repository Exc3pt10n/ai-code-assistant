"""Befehle, die laufende Programme beenden, fragen immer nach (auch bei „Alles ohne Nachfrage“)."""
import pytest

from kern import guard
from kern.tools import Toolbox
from tests.test_core import settings

NAME = ["taskkill /F /IM php.exe >nul 2>&1 & php test_kontakt.php", "taskkill /IM node.exe /F", "TASKKILL.EXE /f /im php*",
        r"C:\Windows\System32\taskkill.exe /F /IM php.exe", 'cmd /c "taskkill /F /IM php.exe"', "taskkill //F //IM php.exe",
        'taskkill /F /FI "IMAGENAME eq php.exe"', "php a.php && taskkill /im php.exe", "pkill php", "pkill -f server.py",
        "killall node", "/usr/bin/pkill -9 php", 'powershell -Command "Stop-Process -Name php -Force"',
        "powershell -NoProfile -Command \"Get-Process php | Stop-Process\"", "wmic process where name='php.exe' delete",
        """python -c "import subprocess; subprocess.run(['taskkill', '/F', '/IM', 'php.exe'])\"""",
        "python -c \"import os; os.system('taskkill /F /IM php.exe')\""]
PID = ["taskkill /F /PID 4711", "taskkill /pid 4711 /t", "kill -9 4711", "kill 4711", "Stop-Process -Id 4711",
       "kill $(lsof -t -i:8000)", "lsof -t -i:8000 | xargs kill -9", "fuser -k 8000/tcp",
       'for /f "tokens=5" %a in (\'netstat -ano\') do taskkill /F /PID %a']
OK = ["grep -rn taskkill src/", "rg pkill", "git log --grep=kill", "python skill.py", "npm run kill-port-test",
      "node app.js & kill $!", "kill %1", 'kill "$PID"', "kill -l", "pytest tests/test_kill.py", "tasklist",
      "dotnet test --filter Kill", "echo taskkill"]


@pytest.mark.parametrize("cmd,why", [(c, guard.KILL_NAME) for c in NAME] + [(c, guard.KILL_PID) for c in PID])
def test_kill_commands_always_ask(tmp_path, cmd, why):
    assert guard.check(cmd, tmp_path) == ("ask", why)


@pytest.mark.parametrize("cmd", OK)
def test_harmless_commands_do_not_ask(tmp_path, cmd):
    assert guard.check(cmd, tmp_path)[0] == "ok"


def _box(tmp_path, answer, **values):
    proj = tmp_path / "p"
    proj.mkdir()
    st = settings(tmp_path)
    st.values.update(permission_mode="alles", **values)
    asked = []
    from kern.project import Project
    return Toolbox(Project(str(proj)), st, lambda k, d: asked.append(d) or answer, lambda: False), asked


def test_asks_even_when_everything_is_allowed_and_never_remembers(tmp_path):
    tb, asked = _box(tmp_path, "immer")
    for _ in range(2):
        assert tb._permit_command("taskkill /F /IM php.exe")[2] is None
    assert len(asked) == 2 and asked[0]["reason"] == guard.KILL_NAME


def test_refusal_tells_model_the_right_way(tmp_path):
    tb, _ = _box(tmp_path, "nein")
    r = tb._permit_command("taskkill /F /IM php.exe")[2]
    assert not r.ok and "stop_program" in r.text


def test_unattended_refuses_without_asking(tmp_path):
    tb, asked = _box(tmp_path, "ja", unattended=True)
    r = tb._permit_command("taskkill /F /IM php.exe & php t.php")[2]
    assert not r.ok and not asked and "stop_program" not in r.text
