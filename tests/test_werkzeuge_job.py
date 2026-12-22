"""Der Hintergrundlauf von „Werkzeuge einrichten“ muss immer zu Ende kommen (0.17.3 blieb bei „Startet … 0 %“)."""
import threading

import pytest

from kern import werkzeuge
from kern.server import App
from tests.test_core import settings


def _run(app):
    assert app.start_tools_install(["python"])
    for t in threading.enumerate():
        if t.name == "werkzeuge":
            t.join(10)
    return app.tools_job


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_job_runs_and_reports(tmp_path, monkeypatch):
    def install(ids, log=None, progress=None):
        log("Lade Python …")
        progress("python", 0.5)
        return [{"id": "python", "ok": True, "text": "Python 3", "s": 1}]
    monkeypatch.setattr(werkzeuge, "install", install)
    job = _run(App(settings(tmp_path)))
    assert job["results"] and job["results"][0]["ok"] and not job["running"]
    assert job["step"] == "Lade Python …"


def test_job_ends_after_crash_and_can_be_restarted(tmp_path, monkeypatch):
    def install(*a, **k):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(werkzeuge, "install", install)
    app = App(settings(tmp_path))
    for _ in range(2):
        job = _run(app)
        assert not job["running"] and "kaputt" in job["results"][0]["text"]


def test_store_placeholder_is_not_python(tmp_path, monkeypatch):
    import os
    name = "python.exe" if os.name == "nt" else "python"
    stub, real = tmp_path / "WindowsApps", tmp_path / "echt"
    for d in (stub, real):
        d.mkdir()
        (d / name).write_text("")
        (d / name).chmod(0o755)
    from kern import sprachen
    monkeypatch.setenv("PATH", str(stub))
    assert not werkzeuge._have("python") and not sprachen._has("python")
    monkeypatch.setenv("PATH", os.pathsep.join([str(stub), str(real)]))
    assert werkzeuge._have("python") and sprachen._has("python")
