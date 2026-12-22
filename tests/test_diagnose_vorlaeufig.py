import json, os, sys, time
import pytest
from kern import webansicht, webbedienung
from tests.test_webansicht import browser, server  # noqa
from tests.test_webbedienung import started  # noqa

EXE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]


@pytest.mark.skipif(sys.platform != "win32", reason="nur Windows")
@pytest.mark.parametrize("n", [0, 1])
@pytest.mark.parametrize("guard", [True, False])
def test_diag(server, tmp_path, monkeypatch, started, n, guard):  # noqa
    out = [EXE[n], str(os.path.exists(EXE[n]))]
    os.startfile("mailto:direkt@example.org")
    time.sleep(4)
    out.append("startfile: " + (started.read_text() if started.exists() else "nichts"))
    if started.exists():
        started.unlink()
    if not guard:
        monkeypatch.setattr(webansicht, "PREFERENCES", {})
    ev, prefs = [], []
    orig, oc = webansicht._Watch.__call__, webansicht.Browser.close
    def call(self, session, method, p):
        if method.startswith(("Page.", "Fetch.", "Target.", "Log.")):
            ev.append(method + " " + json.dumps(p)[:260])
        orig(self, session, method, p)
    def close(self):
        if not self._closed:
            try:
                d = json.loads((self.profile / "Default" / "Preferences").read_text(encoding="utf-8"))
                prefs.append(json.dumps(d.get("custom_handlers"))[:400])
            except Exception as e:
                prefs.append(repr(e))
        oc(self)
    monkeypatch.setattr(webansicht._Watch, "__call__", call)
    monkeypatch.setattr(webansicht.Browser, "close", close)
    server.pages["/"] = "<a href='mailto:a@example.org'>Mail</a>"
    r = webansicht.view(server.local + "/", tmp_path, exe=EXE[n], steps=webbedienung.steps_from(["click Mail", {"do": "wait", "target": "4 s"}]))
    out += [json.dumps(r["steps"]), str(r["blocked"]), "gestartet: " + (started.read_text() if started.exists() else "nichts"), *prefs, *ev[-14:]]
    pytest.fail("DIAG guard=%s\n" % guard + "\n".join("DIAG " + x for x in out))
