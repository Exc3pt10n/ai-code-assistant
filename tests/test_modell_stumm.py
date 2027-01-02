"""0.18.1: hängender Modell-Server, echtes Python aus dem Store, Python in Prüfungen."""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

from kern import aufgaben, backends, compare, werkzeuge
from kern.backends import BackendError, Cancelled, OllamaBackend, cancellable_chat
from kern.config import Settings


@pytest.fixture
def stumm():
    """Server, der Anfragen annimmt, aber nie antwortet; merkt sich, wann /api/chat getrennt wird."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(20)
    offen, getrennt = [], threading.Event()

    def bedienen(c):
        kopf = c.recv(65536)
        if b"/api/chat" not in kopf:
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
            c.close()
            return
        offen.append(1)
        try:
            while c.recv(65536):
                pass
        except OSError:
            pass
        getrennt.set()

    def annehmen():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=bedienen, args=(c,), daemon=True).start()

    threading.Thread(target=annehmen, daemon=True).start()
    yield f"http://127.0.0.1:{srv.getsockname()[1]}", offen, getrennt
    try:
        srv.shutdown(socket.SHUT_RDWR)     # weckt accept(): close() allein tut das unter Linux nicht, der Faden nähme später
    except OSError:                        # Anfragen anderer Tests an und ließe sie hängen
        pass
    srv.close()


@pytest.mark.parametrize("modell, text", [("qwen3.5:4b", "kleineres Modell"), ("glm:cloud", "nicht erreichbar")])
def test_slow_local_model_gets_more_time_and_a_clear_message(stumm, monkeypatch, modell, text):
    """Ohne Grafikkarte dauert schon das Lesen des Auftrags länger als zehn Minuten (gemessen 27.12.2026)."""
    monkeypatch.setattr(backends, "GEDULD", 0.3)
    monkeypatch.setattr(backends, "GEDULD_LOKAL", 1.5)
    fristen, senden = [], backends._post_stream        # die Frist selbst prüfen: gestoppte Zeit schwankt auf ausgelasteten Rechnern

    def gemerkt(url, daten, timeout=600):
        if url.endswith("/api/chat"):
            fristen.append(timeout)
        return senden(url, daten, timeout)
    monkeypatch.setattr(backends, "_post_stream", gemerkt)
    with pytest.raises(BackendError, match=text):
        OllamaBackend(stumm[0]).chat(modell, [{"role": "user", "content": "x"}], None, 4096, lambda _: None, lambda: False)
    assert fristen == [1.5 if modell == "qwen3.5:4b" else 0.3]


def test_cancel_closes_connection_of_silent_server(stumm):
    url, offen, getrennt = stumm
    be = OllamaBackend(url)
    t0 = time.monotonic()
    with pytest.raises(Cancelled):
        cancellable_chat(be.chat, "m", [{"role": "user", "content": "x"}], None, 8192, lambda d: None,
                         lambda: bool(offen) and time.monotonic() - t0 > 0.5, poll=0.05)
    assert getrennt.wait(3), "Verbindung blieb offen – Ollama würde weiterrechnen"
    assert be.rx == 0


def test_silent_server_is_not_scored(stumm, tmp_path, monkeypatch):
    url, offen, _ = stumm
    monkeypatch.setattr(compare, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(compare, "fit_context", lambda b, m, c: (8192, 100))
    monkeypatch.setattr(compare, "gpu_share", lambda b, m: 100)
    geladen = []
    monkeypatch.setattr(compare, "_reload", lambda b, m, c: geladen.append(m))
    tasks = compare.tasks_for("schwer")[:3]
    monkeypatch.setattr(compare, "tasks_for", lambda s, sprachen=None: tasks)
    res = compare.run(OllamaBackend(url), Settings(tmp_path / "s.json"), ["m"], lambda e: None, lambda: False,
                      task_timeout=1, suite="standard")[0]
    assert geladen == ["m"]                                     # genau einmal neu geladen
    assert res["attempts"] == 0 and res["skipped"] == 3 and res["points"] == 0
    assert "nicht gewertet" in res["tasks"][0]["detail"]
    assert "Ollama neu starten" in res["tasks"][1]["detail"]    # Rest wartet nicht mehr


def _exe(d: Path, text: str) -> Path:
    d.mkdir(parents=True)
    f = d / "python"
    f.write_text("#!/bin/sh\n" + text, encoding="utf-8")
    f.chmod(0o755)
    return f


@pytest.mark.skipif(os.name == "nt", reason="Shell-Skripte")
def test_store_python_counts_only_when_it_runs(tmp_path, monkeypatch):
    _exe(tmp_path / "a" / "WindowsApps", "exit 9\n")
    monkeypatch.setenv("PATH", str(tmp_path / "a" / "WindowsApps"))
    assert werkzeuge.real_python() is None
    echt = _exe(tmp_path / "b" / "WindowsApps", f'exec "{sys.executable}" "$@"\n')
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path / "a" / "WindowsApps"), str(echt.parent)]))
    assert werkzeuge.real_python() == str(echt)
    assert compare.python_cmd() == [str(echt)]


@pytest.mark.parametrize("tid", ["py_absturz", "py_cent", "py_export"])
def test_checks_start_python_with_shim(tid, tmp_path):
    """Auch von der Prüfung gestartete Programme finden im isolierten Python die Projektmodule."""
    task = next(t for t in compare.tasks_for("sehrschwer") if t["id"] == tid)
    from aufgaben_loesungen import LOESUNGEN
    compare.write_project(tmp_path / tid, compare.start_files(task))
    for rel, text in LOESUNGEN[tid].items():
        (tmp_path / tid / rel).write_text(text, encoding="utf-8")
    ok, detail, score = aufgaben.grade_ex(task, tmp_path / tid, aufgaben.shim_cmd([sys.executable, "-I"]))
    assert ok and score == 1.0, detail


def test_search_in_one_file_counts_one_file(tmp_path):
    from kern.project import Project
    from kern.tools import Toolbox
    (tmp_path / "main.js").write_text("let maxA = 1;\nlet maxB = 2;\n", encoding="utf-8")
    p = Project(str(tmp_path))
    p.refresh()
    r = Toolbox(p, Settings(tmp_path / "s.json"), lambda k, d: "ja", lambda: False).run(
        "search", {"pattern": "maxA|maxB", "path": "main.js"})
    assert "main.js:1:" in r.text and r.summary == "2 Treffer in 1 Dateien"
