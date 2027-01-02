"""0.61.0: Modelle von Ollama durchsuchen statt eigener Empfehlungen (kern/modellsuche.py).

tests/fixtures/ollama: Ausschnitt der Seiten ollama.com/search und /library/gemma4/tags vom 02.01.2027, gekürzt."""
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from kern import modellsuche, web

HIER = Path(__file__).parent / "fixtures" / "ollama"
SUCHE, FASSUNGEN = ((HIER / n).read_text(encoding="utf-8") for n in ("suche.html", "fassungen.html"))


@pytest.fixture
def netz(monkeypatch):
    """Steht für ollama.com; merkt sich die Abrufe."""
    def fetch(url, max_chars, roh=False, kopf=None):
        fetch.abrufe.append(url)
        assert roh and kopf == {"HX-Request": "true", "Accept": "text/html"}      # sonst immer Seite 1, und Fassungen ohne Größe
        if isinstance(fetch.antwort, Exception):
            raise fetch.antwort
        return {"text": fetch.antwort}
    fetch.abrufe, fetch.antwort = [], SUCHE
    monkeypatch.setattr(web, "fetch", fetch)
    monkeypatch.setattr(modellsuche, "_merk", {})
    return fetch


def test_models_in_the_order_of_ollama(netz):
    r = modellsuche.suchen()
    assert [m["name"] for m in r["modelle"]] == ["qwen4", "gemma4", "beam", "nemotron-3.5-decision"] and r["weiter"]
    qwen, gemma, beam, nemo = r["modelle"]
    assert qwen["text"].startswith("Qwen 4 is Alibaba's newest") and qwen["faehigkeiten"] == ["vision", "tools", "thinking"]
    assert (qwen["downloads"], qwen["varianten"], qwen["stand"], qwen["cloud"], qwen["groessen"]) == (2758467, 8, "2026-12-15", False, [])
    assert gemma["cloud"] and gemma["faehigkeiten"] == ["vision", "tools", "thinking", "audio"]
    assert (gemma["kontext"], gemma["verbrauch"], gemma["groessen"]) == ("256K", 1, ["e2b", "e4b", "12b", "26b", "31b"])
    assert beam["downloads"] is None and beam["verbrauch"] == 4 and beam["kontext"] == "1M"      # nur in der Cloud
    assert nemo["faehigkeiten"] == ["decision"] and nemo["groessen"] == ["8b"]


def _werte(url):
    return parse_qsl(urlsplit(url).query)


def test_filters_and_sorting_are_passed_on(netz):
    modellsuche.suchen()
    modellsuche.suchen(" qwen ", "local", ["vision", "tools", "quatsch"], "newest", "16", 2)
    modellsuche.suchen("", "cloud", (), "price", "8")
    modellsuche.suchen("", "woanders", (), "schoenste", "9")
    assert [_werte(u) for u in netz.abrufe] == [
        [("o", "popular")],                                                          # Standard: die beliebtesten zuerst
        [("q", "qwen"), ("c", "local"), ("c", "tools"), ("c", "vision"), ("o", "newest"), ("s", "16"), ("page", "2")],
        [("c", "cloud"), ("o", "price")],                                            # Cloud kennt keine Downloadgröße
    ]                                                                                # das vierte kam aus dem Gedächtnis
    assert all(u.startswith("https://ollama.com/search?") for u in netz.abrufe)


def test_versions_with_size_and_place(netz):
    netz.antwort = FASSUNGEN
    v = {x["name"]: x for x in modellsuche.varianten("gemma4")}
    assert netz.abrufe == ["https://ollama.com/library/gemma4/tags"] and len(v) == 9
    assert v["gemma4:latest"] == {"name": "gemma4:latest", "gb": 9.5, "gb_ab": 6.6, "kontext": "128K", "cloud": False}
    assert v["gemma4:31b-cloud"] == {"name": "gemma4:31b-cloud", "gb": None, "gb_ab": None, "kontext": "256K", "cloud": True}
    assert v["gemma4:e2b-it-qat"]["gb"] == v["gemma4:e2b-it-qat"]["gb_ab"] == 4.3


@pytest.mark.parametrize("name", ["", "../settings", "a/b/c", "x?y=1", "a b", "x/../y", "https://example.com"])
def test_only_real_model_names(netz, name):
    with pytest.raises(web.WebError):
        modellsuche.varianten(name)
    assert not netz.abrufe


def test_empty_result_is_not_an_error(netz):
    netz.antwort = '<div hidden data-result-count="0" data-has-more="false"></div><p>No models found.</p>'
    assert modellsuche.suchen("zzzz") == {"modelle": [], "weiter": False}
    netz.antwort = ""
    assert modellsuche.suchen(seite=9) == {"modelle": [], "weiter": False}


def test_changed_page_and_outage_are_reported_and_not_remembered(netz):
    netz.antwort = "<html><a href='/blog'>Blog</a><p>Something else</p></html>"
    with pytest.raises(web.WebError, match="Aufbau"):
        modellsuche.suchen()
    with pytest.raises(web.WebError, match="Aufbau"):
        modellsuche.varianten("gemma4")
    netz.antwort = web.WebError("Seite nicht erreichbar")
    with pytest.raises(web.WebError, match="nicht erreichbar"):
        modellsuche.suchen()
    netz.antwort = SUCHE
    assert len(modellsuche.suchen()["modelle"]) == 4


def test_app_recommends_no_models():
    """Sebastian am 02.01.2027: „Bei der Modellauswahl sollten wir auch nicht mehr selbst etwas empfehlen.“"""
    from kern import config, hardware
    assert not hasattr(config, "CATALOG") and not hasattr(config, "PROFILES")
    assert "recommended_profile" not in hardware.detect()
