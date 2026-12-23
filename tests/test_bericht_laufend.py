"""Fehlerbericht aus einem laufenden Auftrag: enthielt bis 0.28.3 nur den vorigen Auftrag."""
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import diagnose, protokoll  # noqa: E402
from test_core import FakeBackend  # noqa: E402
from test_schritte import agent, read  # noqa: E402


def test_report_contains_the_running_task(tmp_path, monkeypatch):
    monkeypatch.setattr(protokoll, "_secrets", {"geheim-4711-xyz"})
    berichte = []

    class Mitten(FakeBackend):
        def chat(self, *a, **k):
            if len(self.seen) == 2:
                berichte.append(diagnose.build(tmp_path / "aus", laufend=ag.zwischenstand()))
            return super().chat(*a, **k)
    ag, _, _ = agent(tmp_path, [])
    ag.backend = Mitten([read(1, 5), read(6, 10), "Fertig."])
    assert ag.zwischenstand() is None                                    # es läuft nichts
    ag.busy = True
    ag.run_turn("Was macht gross.js? Passwort geheim-4711-xyz")
    ag.busy = False
    assert ag.zwischenstand() is None
    with zipfile.ZipFile(berichte[0]) as z:
        text = z.read("laufender_auftrag.json").decode()
    d = json.loads(text)
    assert len(d["modellaufrufe"]) == 2 and len([w for w in d["werkzeuge"] if w["tool"] == "read_file"]) == 2
    assert [m["role"] for m in d["verlauf"]][:2] == ["system", "user"] and "const a8 = 8;" in text
    assert "geheim-4711" not in text                                     # auch hier werden Zugangsdaten ersetzt
    assert len({json.dumps(m) for m in d["verlauf"]}) == len(d["verlauf"])  # nichts doppelt
