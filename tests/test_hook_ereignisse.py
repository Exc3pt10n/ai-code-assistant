"""I5: eigene Befehle vor einem Befehl (dürfen ablehnen) und bei Auftragsende."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import hook_ereignisse as he, hooks  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

PY = '"' + sys.executable.replace("\\", "/") + '"'
WAECHTER = ("import os, sys\nb = os.environ['AICA_BEFEHL']\nopen('gesehen.txt', 'a', encoding='utf-8').write(b + '\\n')\n"
            "if 'verboten' in b:\n    print('Nur mit Ticketnummer.')\n    sys.exit(1)\n")
ENDE = ("import json, os\nopen('ende.jsonl', 'a', encoding='utf-8').write(json.dumps([os.environ['AICA_STATUS'], "
        "os.environ['AICA_DATEIEN']]) + '\\n')\n")
ECHO = f"{PY} -c \"open('lief.txt', 'a').write('x')\""


def _proj(tmp_path, vor=None, ende=None, frei=True):
    root = tmp_path / "p"
    (root / ".aica").mkdir(parents=True)
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    (root / "waechter.py").write_text(WAECHTER, encoding="utf-8")
    (root / "ende.py").write_text(ENDE, encoding="utf-8")
    for rel, t in ((he.VOR, vor), (he.ENDE, ende)):
        if t is not None:
            (root / rel).write_text(t, encoding="utf-8")
            if frei:
                hooks.trust_text(root, rel, t)
    p = Project(str(root))
    p.refresh()
    return p


def _run(tmp_path, proj, script, answers=(), text="Führe den Befehl aus", ag=None, **kw):
    be = FakeBackend(script)
    events, asked, ans = [], [], list(answers)
    st = settings(tmp_path, permission_mode="alles")
    st.values.update(selftest=False, rule_review=False, **kw)
    ag = Agent(proj, be, st, events.append)

    def ask(kind, data):
        asked.append((kind, data))
        return ans.pop(0) if ans else "ja"
    ag.toolbox.ask = ask
    ag.run_turn(text)
    assert events[0]["type"] == "turn_start"          # sonst steht die Frage in der Oberfläche unter der Antwort
    assert events[-1]["type"] == "turn_end" and events[-1]["error"] is None
    return ag, be, events, asked


def _tool(be):
    return [m["content"] for m in be.seen[-1][0] if m["role"] == "tool"]


def _notizen(events):
    return " ".join(e["text"] for e in events if e["type"] == "notice")


def test_zeilen_und_muster():
    regeln, unklar = he.lesen("# x\ngit push*, npm run test:unit*: python a.py --x: y\nkaputt\n*: b\n", he.VOR)
    assert regeln == [(["git push*", "npm run test:unit*"], "python a.py --x: y"), (["*"], "b")]
    assert unklar == ["Zeile 3: kaputt"]
    regeln, unklar = he.lesen("Geändert: a\nimmer: b\nmanchmal: c\n", he.ENDE)
    assert regeln == [(["geändert"], "a"), (["immer"], "b")] and unklar == ["Zeile 3: manchmal: c"]
    r = [(["git push*"], "p")]
    for b in ("git push", "GIT  push origin x", "cd a && git push", "echo 1; git push -f", "(git push)"):
        assert he.passende(r, b) == ["p"], b
    assert he.passende(r, "git pull") == [] and he.passende([(["*"], "x")], "irgendwas") == ["x"]
    for rel in (he.VOR, he.ENDE):                     # die Vorlagen selbst sind nur Kommentare
        assert he.lesen(he.VORLAGE[rel], rel) == ([], [])


def test_pruefung_lehnt_mit_begruendung_ab_und_laesst_anderes_durch(tmp_path):
    proj = _proj(tmp_path, f"*: {PY} waechter.py\n")
    böse = ECHO + " && echo verboten \"ä & §\""
    ag, be, events, asked = _run(tmp_path, proj, [("run_command", {"command": böse}),
                                                  ("run_command", {"command": ECHO}), "Fertig."])
    erg = _tool(be)
    assert "refused this command" in erg[0] and "Nur mit Ticketnummer." in erg[0]
    assert "exit code 0" in erg[1] and (proj.root / "lief.txt").read_text() == "x"      # nur der erlaubte lief
    assert "ä & §" in (proj.root / "gesehen.txt").read_text(encoding="utf-8")           # unverändert, nicht ausgeführt
    ende = [e for e in events if e["type"] == "step_end"]
    assert any("abgelehnt: Nur mit Ticketnummer." == e["summary"] for e in ende)
    assert not asked


@pytest.mark.parametrize("zeile, wort", [
    ("*: gibt-es-nicht-xyz-42", "kaputt"),
    (f"*: {PY} fehlt.py", "kaputt"),
    (f"*: {PY} -c \"import sys; sys.exit(3)\"", "ohne Begründung"),
    (f"*: {PY} -c \"raise ValueError('hoppla')\"", "hoppla"),
    ("das ist keine regel", "nicht verständlich"),
])
def test_kaputte_pruefung_laesst_nichts_durch_und_meldet_sich(tmp_path, zeile, wort):
    proj = _proj(tmp_path, zeile + "\n")
    _, be, events, _ = _run(tmp_path, proj, [("run_command", {"command": ECHO}), "Fertig."])
    assert not (proj.root / "lief.txt").exists()
    assert "did not work" in _tool(be)[0] and "ist kaputt" in _notizen(events) and wort in _notizen(events)


def test_zeitlimit_und_stopp(tmp_path, monkeypatch):
    proj = _proj(tmp_path, f"*: {PY} -c \"import time; time.sleep(60)\"\n")
    alt = hooks.run_code
    monkeypatch.setattr(hooks, "run_code", lambda *a, **k: alt(*a, **{**k, "timeout": 1}))
    t0 = time.time()
    _, be, events, _ = _run(tmp_path, proj, [("run_command", {"command": ECHO}), "Fertig."])
    assert time.time() - t0 < 25 and "time limit" in _notizen(events) and not (proj.root / "lief.txt").exists()
    t0 = time.time()
    code, out, _ = alt(proj.root, f"{PY} -c \"import time; time.sleep(60)\"", should_stop=lambda: True)
    assert code is None and "stopped by the user" in out and time.time() - t0 < 15


def test_freigabe_noetig_einmal_gefragt_und_abgelehnt(tmp_path):
    zeile = f"*: {PY} waechter.py\n"
    proj = _proj(tmp_path, zeile, f"immer: {PY} ende.py\n", frei=False)
    zwei = [("run_command", {"command": ECHO + " && echo verboten"}), ("run_command", {"command": ECHO}), "Fertig."]
    _, _, events, asked = _run(tmp_path, proj, zwei, answers=("nein", "ja"))
    assert [(k, d["event"], d["path"]) for k, d in asked] == [("hook_trust", "vor", he.VOR), ("hook_trust", "ende", he.ENDE)]
    assert asked[0][1]["commands"] == [zeile.strip()]
    assert not (proj.root / "gesehen.txt").exists() and "nicht freigegeben" in _notizen(events)
    assert (proj.root / "ende.jsonl").exists()
    _, _, _, asked = _run(tmp_path, proj, list(zwei), answers=("ja",))        # neue Sitzung: nur noch „vor“ offen
    assert [d["event"] for _, d in asked] == ["vor"]
    assert "verboten" in (proj.root / "gesehen.txt").read_text(encoding="utf-8")
    # Ohne jemanden, der antworten kann (Messlauf): nicht ausführen, aber sagen
    proj2 = _proj(tmp_path / "u", zeile, frei=False)
    _, _, events, asked = _run(tmp_path / "u", proj2, [("run_command", {"command": ECHO}), "Fertig."], unattended=True)
    assert not asked and "nicht freigegeben" in _notizen(events) and not (proj2.root / "gesehen.txt").exists()


def test_modell_kann_die_pruefung_nicht_im_auftrag_abschalten(tmp_path):
    proj = _proj(tmp_path, f"*: {PY} waechter.py\n")
    _, be, _, _ = _run(tmp_path, proj, [
        ("write_file", {"path": he.VOR, "content": "# leer\n"}),
        ("run_command", {"command": ECHO + " && echo verboten"}), "Fertig."])
    assert not (proj.root / "lief.txt").exists() and "Nur mit Ticketnummer." in _tool(be)[-1]
    (proj.root / he.VOR).unlink()
    _, _, events, _ = _run(tmp_path, proj, ["KEINE FUNDE"], text="/review a.py")
    assert "gibt es nicht mehr" in _notizen(events)
    hooks.trust_text(proj.root, he.VOR, "alt")
    _, _, events, _ = _run(tmp_path, proj, ["Hallo."], text="Was ist x?")
    assert "gibt es nicht mehr" in _notizen(events)
    _, _, events, _ = _run(tmp_path, proj, ["Hallo."], text="Was ist x?")
    assert "gibt es nicht mehr" not in _notizen(events)


def test_eingabe_in_offenes_programm_wird_auch_geprueft(tmp_path):
    proj = _proj(tmp_path, f"git push*: {PY} -c \"print('kein Push'); raise SystemExit(1)\"\n")
    warten = f"{PY} -i -q"
    _, be, _, _ = _run(tmp_path, proj, [("start_program", {"command": warten}),
                                        ("send_input", {"id": 1, "text": "git push"}), "Fertig."])
    assert "kein Push" in _tool(be)[1] and "Sent to program" not in _tool(be)[1]


def _zeilen(proj):
    f = proj.root / "ende.jsonl"
    return [json.loads(z) for z in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def test_auftragsende_immer_und_nur_bei_aenderung(tmp_path):
    proj = _proj(tmp_path, ende=f"immer: {PY} ende.py\ngeändert: {PY} -c \"import sys; open('d.txt', 'w').write(sys.argv[1])\" {{dateien}}\n")
    _, be, events, _ = _run(tmp_path, proj, ["x ist 1."], text="Was ist x?")
    assert _zeilen(proj) == [["fertig", ""]] and not (proj.root / "d.txt").exists() and len(be.seen) == 1
    _, be, events, _ = _run(tmp_path, proj, [("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}), "Fertig."],
                            text="Ändere x in a.py auf 2")
    assert _zeilen(proj)[1:] == [["fertig", "a.py"]] and (proj.root / "d.txt").read_text() == "a.py"
    namen = [e["type"] for e in events]
    assert namen.count("turn_end") == 1 and namen[-1] == "turn_end"
    assert [e["label"].startswith("Bei Auftragsende: ") for e in events if e.get("tool") == "hook"] == [True, True]


def test_fehler_bei_auftragsende_startet_nichts_neu(tmp_path):
    proj = _proj(tmp_path, ende=f"immer: {PY} -c \"print('E42 kaputt'); raise SystemExit(1)\"\n")
    ag, be, events, _ = _run(tmp_path, proj, ["Fertig."], text="Was ist x?")
    assert len(be.seen) == 1 and "meldet einen Fehler" in _notizen(events)       # keine Schleife
    assert "E42 kaputt" in ag.history[-1]["content"] and events[-1].get("follow") is None


def test_auftragsende_nicht_nach_stopp_aber_nach_review(tmp_path):
    proj = _proj(tmp_path, ende=f"immer: {PY} ende.py\n")
    events = []
    ag = Agent(proj, FakeBackend([]), settings(tmp_path, permission_mode="alles"), events.append)
    ag.backend.chat = lambda *a: (ag.stop(), FakeBackend(["x"]).chat(*a))[1]
    ag.run_turn("Was ist x?")
    assert events[-1]["stopped"] and _zeilen(proj) == []
    _run(tmp_path, proj, ["KEINE FUNDE"], text="/review a.py")
    assert _zeilen(proj) == [["fertig", ""]]


def test_speichern_in_der_app(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    d = he.fuer_oberflaeche(root)
    assert d["vor"]["text"] == he.VORLAGE[he.VOR] and d["ende"]["path"] == he.ENDE
    he.speichern(root, he.VOR, d["vor"]["text"])
    assert not (root / he.VOR).exists()                         # unbenutzte Vorlage nicht anlegen
    t = he.pruefen("git push*: x\r\n", he.VOR)
    he.speichern(root, he.VOR, t)
    assert hooks.trusted_digest(root, he.VOR) == hooks.digest(he.text_von(root, he.VOR)) and he.anzahl(root) == 1
    with pytest.raises(ValueError, match="Zeile 1"):
        he.pruefen("irgendwann: x", he.ENDE)
