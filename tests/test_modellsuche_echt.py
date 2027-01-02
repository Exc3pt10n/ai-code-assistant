"""Die Modellsuche gegen das echte ollama.com. Läuft nur mit KERN_NETZ=1 (Workflow „Modellliste von Ollama“):
Die App liest eine Webseite, und deren Aufbau kann sich jederzeit ändern."""
import os

import pytest

from kern import modellsuche

pytestmark = pytest.mark.skipif(not os.environ.get("KERN_NETZ"), reason="braucht das Internet (KERN_NETZ=1)")


@pytest.mark.parametrize("sortierung", modellsuche.SORTIERUNG)
@pytest.mark.parametrize("wo", ["local", "cloud"])
def test_lists(wo, sortierung):
    r = modellsuche.suchen(wo=wo, sortierung=sortierung)
    print(wo, sortierung, [m["name"] for m in r["modelle"][:5]])
    assert len(r["modelle"]) >= 15 and all(m["text"] and m["stand"] for m in r["modelle"])
    if wo == "cloud":
        assert all(m["cloud"] and m["kontext"] and m["verbrauch"] for m in r["modelle"])
    else:
        assert sum(m["downloads"] is not None for m in r["modelle"]) >= 15
        namen = {m["name"] for m in r["modelle"]}
        zwei = modellsuche.suchen(wo=wo, sortierung=sortierung, seite=2)["modelle"]
        assert r["weiter"] and zwei and not namen & {m["name"] for m in zwei}


@pytest.mark.parametrize("faehigkeit", modellsuche.FAEHIGKEITEN)
def test_abilities(faehigkeit):
    m = modellsuche.suchen(faehigkeiten=[faehigkeit])["modelle"]
    assert m and all(faehigkeit in x["faehigkeiten"] for x in m)


def test_sizes_search_and_order():
    alle = [m["name"] for m in modellsuche.suchen(wo="local")["modelle"]]
    assert alle != [m["name"] for m in modellsuche.suchen(wo="local", groesse="8")["modelle"]]
    namen = [m["name"] for m in modellsuche.suchen(wo="local", sortierung="name")["modelle"]]
    assert namen == sorted(namen)
    assert any("gemma" in m["name"] for m in modellsuche.suchen("gemma")["modelle"])


def test_versions():
    v = modellsuche.varianten("gpt-oss")
    print(v)
    assert any(x["cloud"] and x["gb"] is None for x in v) and any(x["gb"] and not x["cloud"] and x["kontext"] for x in v)
