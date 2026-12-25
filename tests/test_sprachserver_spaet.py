"""Ein Server ohne Versionsangabe antwortet spät: Seine alte Meldung darf nicht für den neuen Inhalt gelten."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kern.sprachserver import LspClient  # noqa: E402

SERVER = r'''
import json, sys, time
def lies():
    n = 0
    while (z := sys.stdin.buffer.readline().strip()):
        if z.lower().startswith(b"content-length:"):
            n = int(z.split(b":")[1])
    return json.loads(sys.stdin.buffer.read(n)) if n else None
def sende(d):
    b = json.dumps({"jsonrpc": "2.0", **d}).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(b) + b); sys.stdout.buffer.flush()
doppelt = "doppelt" in sys.argv
while (m := lies()):
    p = m.get("params") or {}
    if "id" in m:
        sende({"id": m["id"], "result": {"capabilities": {}} if m["method"] == "initialize" else None})
    elif m["method"] in ("textDocument/didOpen", "textDocument/didChange"):
        t = p["textDocument"].get("text") or p["contentChanges"][0]["text"]
        time.sleep(0.4)
        sende({"method": "textDocument/publishDiagnostics", "params": {"uri": p["textDocument"]["uri"], "diagnostics":
               [{"message": t.strip(), "severity": 1, "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 1}}}]}})
        if doppelt:             # dieselbe Fassung noch einmal, wenn der Client längst weiter ist
            time.sleep(0.2)
            sende({"method": "textDocument/publishDiagnostics", "params": {"uri": p["textDocument"]["uri"], "diagnostics":
                   [{"message": t.strip(), "severity": 1, "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 1}}}]}})
    elif m["method"] == "exit":
        break
'''


@pytest.mark.parametrize("art", ["einfach", "doppelt"])
def test_late_answer_is_not_taken_for_the_new_text(tmp_path, art):
    (tmp_path / "server.py").write_text(SERVER, encoding="utf-8")
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("platte", encoding="utf-8")
    c = LspClient([sys.executable, str(tmp_path / "server.py"), art], root, "py")
    try:
        for i in range(3):
            assert [c.diagnostics("a.py", f"neu {i}")[0]["message"], c.sync("a.py")[1] > 0] == [f"neu {i}", True]
    finally:
        c.close(force=True)


def test_php_waits_until_the_server_has_read_the_project(tmp_path, monkeypatch):
    """Während des Einlesens meldet intelephense unbekannte Namen nicht: Die Prüfung sähe grün aus."""
    (tmp_path / "server.py").write_text(SERVER, encoding="utf-8")
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.php").write_text("<?php\n", encoding="utf-8")
    c = LspClient([sys.executable, str(tmp_path / "server.py")], root, "php")
    folge = []
    warten, senden = c.wait_ready, c.sync
    monkeypatch.setattr(c, "wait_ready", lambda *a, **k: (folge.append("eingelesen"), warten(*a, **k)))
    monkeypatch.setattr(c, "sync", lambda *a, **k: (folge.append("gesendet"), senden(*a, **k))[1])
    try:
        c.diagnostics("a.php", "<?php // neu\n")
        assert folge[:2] == ["eingelesen", "gesendet"]
    finally:
        c.close(force=True)
