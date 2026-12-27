"""Andere Unterhaltungen während eines Auftrags: lesen, einreihen, nacheinander abarbeiten."""
import queue
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern.config import free_dir  # noqa: E402
from test_fehlersuche import app, chat_events, git, ids, repo, warte  # noqa: E402,F401


def alle(q):
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def speichern(app, sid, ort, text="Hallo", **kw):  # noqa: F811
    app.sessions.save(sid, project=str(ort), events=chat_events(text), history=[{"role": "user", "content": text}], **kw)


def test_queue_runs_each_task_in_its_own_chat(app, tmp_path):  # noqa: F811
    """Eingereiht wird für eine Unterhaltung im selben Projekt, in einem anderen und ohne Projekt."""
    anderes = repo(tmp_path / "anderes")
    speichern(app, "hier", app.root)
    speichern(app, "dort", anderes)
    speichern(app, "frei", free_dir(), mode="chat", free=True)
    app.backend.script = ["Erste", ("write_file", {"path": "h.txt", "content": "h\n"}), "Zweite",
                          ("write_file", {"path": "d.txt", "content": "d\n"}), "Dritte", "Vierte"]
    app.chat("Los")
    start = app.session_id
    assert app.backend.drin.wait(10)
    for sid in ("hier", "dort", "frei"):
        app.queue_add(f"Auftrag {sid}", sid)
    assert [(q["sid"], q["chat"]) for q in app._queue_ansicht()] == [(s, "Hallo") for s in ("hier", "dort", "frei")]
    app.backend.weiter.set()
    assert warte(lambda: ids(app, "queue_report"), 40)
    assert app.session_id == "frei" and app.agent.free_chat()
    punkte = ids(app, "queue_report")[0]["items"]
    assert [i["status"] for i in punkte] == ["fertig"] * 3 and [i.get("chat") for i in punkte] == ["Hallo", "Hallo", None]
    texte = {s: [e["text"] for e in app.sessions.load(s)["events"] if e["type"] == "turn_start"] for s in (start, "hier", "dort", "frei")}
    assert texte == {start: ["Los"], "hier": ["Hallo", "Auftrag hier"], "dort": ["Hallo", "Auftrag dort"], "frei": ["Hallo", "Auftrag frei"]}
    assert git(app.root, "show", f"{punkte[0]['branch']}:h.txt") == "h" and git(anderes, "show", f"{punkte[1]['branch']}:d.txt") == "d"
    assert not punkte[2]["branch"] and not punkte[2]["note"]


def test_missing_chat_or_folder_does_not_stop_the_queue(app, tmp_path):  # noqa: F811
    weg = repo(tmp_path / "weg")
    speichern(app, "ohne-ordner", weg)
    speichern(app, "gut", app.root)
    app.backend.script = ["Erste", "Zweite"]
    app.chat("Los")
    assert app.backend.drin.wait(10)
    app.queue_add("A", "ohne-ordner")
    app.queue_add("B", "gut")
    weg.rename(tmp_path / "umbenannt")
    with pytest.raises(ValueError):
        app.queue_add("C", "ohne-ordner")
    with pytest.raises(ValueError):
        app.queue_add("C", "gibt-es-nicht")
    app.backend.weiter.set()
    assert warte(lambda: ids(app, "queue_report"), 30)
    a, b = ids(app, "queue_report")[0]["items"]
    assert a["status"] == "fehler" and "existiert nicht mehr" in a["error"] and b["status"] == "fertig" and app.session_id == "gut"


def test_reading_window_gets_the_chat_but_not_the_running_answer(app):  # noqa: F811
    offen, leser = app.bus.subscribe(True), app.bus.subscribe(True, chat_events("Alt"))
    assert [e["type"] for e in alle(leser)] == ["sicht", "turn_start", "text", "turn_end"] and alle(offen)[0] == {"type": "sicht", "lesen": False}
    for ev in ({"type": "text", "delta": "geheim"}, {"type": "permission", "id": "p", "command": "x"}, {"type": "queue", "items": []}):
        app.bus.publish(ev)
    assert alle(leser) == [{"type": "laufend", "art": "permission", "id": "p"}, {"type": "queue", "items": []}]
    assert len(alle(offen)) == 3
    app.bus.weiter_zu("alt", "neu")                            # die Warteschlange zieht weiter: niemand wird mitgerissen
    app.bus.publish({"type": "text", "delta": "x"})
    assert [e["type"] for e in alle(offen)] == ["abgeloest"]
    app.bus.unsubscribe(offen)
    assert offen not in app.bus.leser


def test_state_describes_the_chat_being_read(app, tmp_path):  # noqa: F811
    anderes = repo(tmp_path / "anderes")
    speichern(app, "dort", anderes)
    speichern(app, "hier", app.root)
    assert app.sicht("dort")["project"]["name"] == "anderes" and app.sicht("hier")["project"] is None
    assert app.sicht("weg") is None and app.sicht(app.session_id) is None and app.sicht("") is None


def test_deleting_or_leaving_a_chat_keeps_only_its_own_tasks(app):  # noqa: F811
    """Beim Öffnen einer anderen Unterhaltung verschwanden alle wartenden Aufträge."""
    speichern(app, "a", app.root)
    speichern(app, "b", app.root)
    app.queue_paused = True
    app.queue_add("Für A", "a")
    app.queue_add("Für B", "b")
    app.queue_add("Nie gespeichert")
    app.open_session("b")
    assert [q["text"] for q in app.queue] == ["Für A", "Für B"] and app.queue_paused
    app.delete_session("a")
    assert [q["text"] for q in app.queue] == ["Für B"]
