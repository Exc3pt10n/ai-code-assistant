"""Sprint 19, G6: Windows-Meldung, wenn ein Auftrag fertig ist oder eine Rückfrage wartet."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import meldung  # noqa: E402
from kern.server import App  # noqa: E402
from test_core import settings  # noqa: E402

ENDE = {"type": "turn_end", "turn": "t", "error": None, "stopped": False}


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = App(settings(tmp_path, model="m"))
    a.gesendet = []
    monkeypatch.setattr(a, "save_session", lambda: None)
    monkeypatch.setattr(meldung, "verfuegbar", lambda: True)
    monkeypatch.setattr(meldung, "senden", lambda *x: a.gesendet.append(x))
    monkeypatch.setattr(a.sessions, "list", lambda: [{"id": a.session_id, "title": "Mein Chat"}])
    return a


def warte(app, n):
    for _ in range(40):
        if len(app.gesendet) >= n:
            break
        time.sleep(0.05)
    time.sleep(0.1)
    return app.gesendet


def test_done_error_and_question(app):
    app._emit(ENDE)
    warte(app, 1)
    app._emit({**ENDE, "error": "geheimer Pfad C:\\x"})
    warte(app, 2)
    app._emit({"type": "permission", "id": "p", "kind": "command", "command": "rm geheim"})
    assert warte(app, 3) == [(meldung.FERTIG, "Mein Chat"), (meldung.FEHLER, "Mein Chat"), (meldung.FRAGE, "Mein Chat")]


@pytest.mark.parametrize("ev", [{**ENDE, "stopped": True, "error": "abgebrochen"}, {**ENDE, "follow": "x"},
                                {"type": "text", "delta": "x"}, {"type": "permission_done", "id": "p"}])
def test_no_message_when_it_goes_on(app, ev):
    assert app.melder.anlass(ev) is None


def test_queue_reports_once_at_the_end(app):
    app.queue = [{"id": "1", "status": "läuft", "nr": 1}, {"id": "2", "status": "wartet", "nr": 2}]
    app.queue_cur = app.queue[0]
    assert app.melder.anlass(ENDE) is None
    app.queue.pop(0)
    app.queue[0]["status"], app.queue_cur = "läuft", app.queue[0]
    assert app.melder.anlass(ENDE) == meldung.REIHE


def test_only_in_background_and_can_be_switched_off(app):
    app.bus.subscribe(False)
    app.melder.fokus("fenster", True)
    app._emit(ENDE)
    assert not warte(app, 1) or pytest.fail("Fenster ist vorn")
    app.melder.fokus("fenster", False)
    app.update_settings({"notify_done": False})
    app._emit(ENDE)
    assert not app.gesendet and app.state()["settings"]["notify_done"] is False
    app.update_settings({"notify_done": True})
    app._emit(ENDE)
    assert len(warte(app, 1)) == 1


def test_closed_window_counts_as_background(app):
    app.melder.fokus("fenster", True)           # abgestürztes Fenster hat sich nie abgemeldet
    assert app.melder.im_hintergrund()


def test_title_is_short_and_clean():
    assert meldung._sauber("a\x00b\nc") == "a b c"
    assert len(meldung._sauber("x" * 500)) == meldung.MAX_TITEL
    assert "ghp_" not in meldung._sauber("Token ghp_" + "a1B2" * 10)


def test_failure_never_disturbs_the_task(app, monkeypatch):
    def kaputt(*a):
        raise RuntimeError("x")
    monkeypatch.setattr(meldung, "senden", kaputt)
    app.melder._los(meldung.FERTIG, "")


@pytest.mark.skipif(os.name == "nt", reason="nur außerhalb von Windows")
def test_other_systems_do_nothing(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("kein Aufruf erwartet"))
    assert not meldung.verfuegbar() and meldung.senden("a", "b") is False


@pytest.mark.skipif(os.name != "nt", reason="nur unter Windows")
def test_windows_really_accepts_the_message(monkeypatch, request):
    """Echte Meldung über Windows: mit Sonderzeichen im Titel, danach steht sie im Info-Center."""
    import winreg
    from kern.ocr import _windows_ps
    # Eigener Absender: Gleichzeitig laufende Tests anderer Teile schicken auch Meldungen, und die neueste ersetzt die vorige
    monkeypatch.setattr(meldung, "APP_ID", f"AICodeAssistant.Test{os.getpid()}")
    request.addfinalizer(lambda schluessel=rf"Software\Classes\AppUserModelId\{meldung.APP_ID}":
                         winreg.DeleteKey(winreg.HKEY_CURRENT_USER, schluessel))
    assert meldung.verfuegbar() and isinstance(meldung._eigenes_fenster_vorn(), bool)
    titel = 'Prüfe <b> & "x"; $env:PATH `n'
    assert meldung.senden(meldung.FERTIG, titel)
    frage = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
             "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;"
             f"[Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory('{meldung.APP_ID}') | "
             "ForEach-Object { $_.Content.GetElementsByTagName('text') | ForEach-Object { $_.InnerText } }")
    r = subprocess.run([_windows_ps(), "-NoProfile", "-Command", frage], capture_output=True, timeout=60)
    out = r.stdout.decode("utf-8", "replace")
    assert meldung.FERTIG in out and titel in out, (out, r.stderr.decode("utf-8", "replace"))
