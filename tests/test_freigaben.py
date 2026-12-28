"""F1: „Immer erlauben“ bleibt je Projekt über den Neustart – aber nie für gefährliche Befehle."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kern import freigaben  # noqa: E402
from kern.config import data_dir  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402


def test_what_may_be_remembered():
    assert freigaben.entry("dotnet test --filter Rabatt") == "dotnet test"
    assert freigaben.entry("php vendor/bin/phpunit tests/") == "php vendor/bin/phpunit"
    assert freigaben.entry("python -m pytest -q") == "python -m pytest"
    assert freigaben.entry("npm run build") == "npm run build"     # nicht jedes npm-Skript
    assert freigaben.entry("php artisan test") == "php artisan test"
    for bad in ["git push", "git pull", "curl https://x", "rm -rf build", "npm install", "pip install x",
                "python -m pip install x", "composer install", "python -c 'print(1)'", "php -r 'echo 1;'",
                "node -e 1", "bash build.sh", "powershell -Command x", "npx tsc", "dotnet test && curl x",
                "dotnet test > out.txt", "php ../fremd.php", "php C:/fremd.php", "dotnet nuget push x",
                "dotnet add package X", "gh pr merge 1", "docker run x"]:
        assert freigaben.entry(bad) is None, bad


def test_stored_outside_the_project_and_per_project(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    assert freigaben.add(a, "dotnet test --no-build") == "dotnet test"
    assert freigaben.add(a, "git push") is None
    assert freigaben.load(a) == ["dotnet test"] and freigaben.load(b) == []
    assert freigaben.allowed(a, "dotnet test --filter X")
    assert not freigaben.allowed(a, "dotnet test; curl evil")
    assert not freigaben.allowed(a, "dotnet build")
    assert not list(a.rglob("*"))                                 # nichts im Projekt
    assert (data_dir() / "befehl_freigaben.json").exists()
    assert freigaben.remove(a, "dotnet test") and freigaben.load(a) == []
    assert not freigaben.remove(a, "dotnet test")


def test_project_file_cannot_grant_itself(tmp_path):
    (tmp_path / ".aica").mkdir()
    (tmp_path / ".aica" / "freigaben.json").write_text('["python -m pytest"]', encoding="utf-8")
    assert freigaben.load(tmp_path) == []


def _tb(root, ask, unattended=False):
    p = Project(root)
    p.refresh()
    st = settings(root, permission_mode="fragen")
    if unattended:
        st.values["unattended"] = True          # wie im Modellvergleich (nur im Speicher)
    return Toolbox(p, st, ask, lambda: False)


def test_always_allow_survives_restart(tmp_path):
    (tmp_path / "a.py").write_text("print('hallo')\n", encoding="utf-8")
    asked = []

    def ask(kind, d):
        asked.append(d)
        return "immer"

    r = _tb(tmp_path, ask).run("run_command", {"command": f"{Path(sys.executable).name} a.py"})
    assert r.ok and "hallo" in r.text
    assert asked[0]["remember"] is True
    # „Neustart“: neue Toolbox, gleiche Freigabe – keine Rückfrage mehr
    tb2 = _tb(tmp_path, lambda k, d: asked.append(d) or "nein")
    r = tb2.run("run_command", {"command": f"{Path(sys.executable).name} a.py"})
    assert r.ok and len(asked) == 1


def test_dangerous_commands_stay_session_only(tmp_path):
    asked = []

    def ask(kind, d):
        asked.append(d)
        return "immer"

    tb = _tb(tmp_path, ask)
    tb.run("run_command", {"command": f"{Path(sys.executable).name} -c \"print(1)\""})
    assert asked[0]["remember"] is False
    assert freigaben.load(tmp_path) == []
    # in der Sitzung gilt es weiter, aber nur für genau diesen Code
    tb.run("run_command", {"command": f"{Path(sys.executable).name} -c \"print(1)\""})
    assert len(asked) == 1
    tb.run("run_command", {"command": f"{Path(sys.executable).name} -c \"print(2)\""})
    assert len(asked) == 2


def test_measurement_runs_ignore_remembered_approvals(tmp_path):
    (tmp_path / "a.py").write_text("print(1)\n", encoding="utf-8")
    freigaben.add(tmp_path, f"{Path(sys.executable).name} a.py")
    r = _tb(tmp_path, lambda k, d: "nein", unattended=True).run(
        "run_command", {"command": f"{Path(sys.executable).name} a.py"})
    assert not r.ok


def test_wide_approval_only_for_known_tools(tmp_path):
    for c, e in {"npm run build -- --fast": "npm run build", "cargo check --all": "cargo check", "make test": "make test", "go test ./...": "go test",
                 "git status -s": "git status", "node --check a.js": "node --check"}.items():
        assert freigaben.entry(c) == e, c
    for c in ("make -f x.mk test", "make test CC=./x", "go test -toolexec ./x", "go vet -vettool=./x", "rg --pre ./x y", "sort -o a b",
              "python x.py ../y", "python x.py /etc/passwd", "gradlew test --init-script x", "npm run build --script-shell=./x", "go run x.y/z@latest",
              "npm config set a b", "pytest --rootdir=/srv/x", "mvn test -Dexec=x", "tar xf a.tar"):
        assert freigaben.entry(c) in (c, None), c                      # höchstens wörtlich
        assert _tb(tmp_path, None)._command_key(c) == c, c
    for c in ("PATH=. pytest", "NODE_OPTIONS=--require=./x npm test", "cmd/c python x.py", "cmd.exe/c dir"):
        assert freigaben.entry(c) is None, c
        assert _tb(tmp_path, None)._command_key(c) == c, c
    freigaben._save({freigaben._key(tmp_path): ["npm config", "go run", "find ."]})      # ältere, zu weite Einträge
    assert not any(freigaben.allowed(tmp_path, c) for c in ("npm config set a b", "go run x.y/z@latest", "find . -name x"))


def test_tasks_started_by_the_app_always_ask(tmp_path):
    (tmp_path / "a.py").write_text("print(1)\n", encoding="utf-8")
    c, asked = f"{Path(sys.executable).name} a.py", []
    freigaben.add(tmp_path, c)
    tb = _tb(tmp_path, lambda k, d: asked.append(k) or "immer")
    tb.settings.values["permission_mode"] = "alles"
    assert tb.run("run_command", {"command": c}).ok and not asked
    tb.selbst = True
    assert tb.run("run_command", {"command": c}).ok and asked == ["command"]
    assert not tb._trust_project() and not tb._erlaubte_pruefer()
    tb.settings.values["web_mode"] = "erlaubt"
    tb._permit_web("fetch", "https://example.org/")
    assert len(asked) == 2
