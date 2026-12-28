"""0.30.97: Kosten je Unterhaltung bei Modellen der Ollama-Cloud."""
import datetime
import json

import pytest

from kern import kosten, server
from kern.agent import Agent
from kern.backends import Cancelled, ChatResult, OllamaBackend
from kern.config import DEFAULTS
from kern.project import Project

HAUPTZEIT = datetime.datetime(2026, 12, 28, 13, 0, tzinfo=datetime.timezone.utc)       # Montag
WOLKE = "kimi-k2.6:cloud"


@pytest.mark.parametrize("model, erwartet", [
    ("kimi-k2.6:cloud", (0.95, 0.16, 4.0)), ("gpt-oss:120b-cloud", (0.15, 0.014, 0.6)), ("GLM-5.3:cloud", (1.4, 0.26, 4.4)),
    ("glm-5.3-flash:cloud", (0.15, 0.03, 0.5)), ("gemma4:31b-cloud", (0.14, 0.05, 0.4)),
    ("gpt-oss:cloud", None), ("neues-modell:cloud", None), ("jemand/kimi-k2.6:cloud", None)])
def test_price_by_model_name(model, erwartet):
    assert kosten.preis(model, HAUPTZEIT) == erwartet


@pytest.mark.parametrize("tag, stunde, halb", [(28, 11, True), (28, 12, False), (28, 17, False), (28, 18, True), (27, 13, True)])
def test_off_peak_is_half_price(tag, stunde, halb):
    wann = datetime.datetime(2026, 12, tag, stunde, tzinfo=datetime.timezone.utc)
    assert kosten.preis("deepseek-v4-pro:cloud", wann)[0] == (0.66 if halb else 1.32)
    assert kosten.preis(WOLKE, wann)[0] == 0.95


def test_cached_tokens_are_cheaper():
    s = kosten.leer()
    kosten.buchen(s, WOLKE, 1_000_000, 900_000, 10_000, HAUPTZEIT)
    assert s["kosten_usd"] == pytest.approx(0.1 * 0.95 + 0.9 * 0.16 + 0.01 * 4)
    assert (s["cloud_rufe"], s["cloud_ein"], s["cloud_cache"], s["cloud_aus"], s["ohne_cache"], s["ohne_preis"]) == \
        (1, 1_000_000, 900_000, 10_000, 0, 0)


def test_missing_values_are_marked_not_hidden():
    s = kosten.leer()
    kosten.buchen(s, "neues-modell:cloud", 1000, None, 10, HAUPTZEIT)
    assert (s["kosten_usd"], s["cloud_rufe"], s["ohne_preis"], s["ohne_cache"]) == (0, 1, 1, 1)


class Backend:
    name, url, think = "ollama", "http://127.0.0.1:11434", True

    def __init__(self, tun):
        self.tun, self.laufend = tun, None

    def chat(self, model, messages, tools, num_ctx, on_token, should_stop):
        return self.tun(self, on_token)


def _agent(tmp_path, tun):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    p = Project(tmp_path)
    p.refresh()
    return Agent(p, Backend(tun), {**DEFAULTS, "model": WOLKE}, lambda ev: None)


def _frage(a, model=WOLKE):
    return a._chat(model, [{"role": "user", "content": "x" * 3200}], None, 8192, lambda d: None, lambda: False)


def test_every_cloud_request_is_counted(tmp_path):
    a = _agent(tmp_path, lambda b, tok: ChatResult(content="ok", prompt_tokens=1000, cached_tokens=600, completion_tokens=50))
    gemeldet = []
    a.nach_kosten = lambda: gemeldet.append(a.session_stats["cloud_rufe"])
    _frage(a)
    _frage(a)
    assert gemeldet == [1, 2]
    assert a.session_stats["kosten_usd"] == pytest.approx(2 * (400 * 0.95 + 600 * 0.16 + 50 * 4) / 1e6)
    _frage(a, "qwen3.5:9b")                                    # lokal kostet nichts
    assert gemeldet == [1, 2]


def test_cancelled_answer_is_estimated(tmp_path):
    def abbruch(b, tok):
        b.laufend = ChatResult(thinking_chars=3200)
        tok("y" * 320)
        raise Cancelled()
    a = _agent(tmp_path, abbruch)
    with pytest.raises(Cancelled):
        _frage(a)
    s = a.session_stats
    assert s["cloud_rufe"] == 1 and 1000 <= s["cloud_ein"] <= 1010 and s["cloud_aus"] == 1100


def test_failed_request_costs_nothing(tmp_path):
    def kaputt(b, tok):
        raise Cancelled()
    a = _agent(tmp_path, kaputt)
    with pytest.raises(Cancelled):
        _frage(a)
    assert a.session_stats["cloud_rufe"] == 0


@pytest.mark.parametrize("feld, erwartet", [({"prompt_eval_cached_count": 700}, 700), ({"prompt_eval_cached_count": 0}, 0), ({}, None)])
def test_ollama_reports_cached_tokens(monkeypatch, feld, erwartet):
    class Antwort(list):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass
    zeile = {"message": {"content": "ok"}, "done": True, "prompt_eval_count": 900, "eval_count": 5, **feld}
    monkeypatch.setattr("kern.backends._post_stream", lambda *a, **k: Antwort([json.dumps(zeile).encode()]))
    b = OllamaBackend("http://127.0.0.1:1")
    monkeypatch.setattr(b, "capabilities", lambda m: [])
    assert b.chat(WOLKE, [], None, 8192, lambda d: None, lambda: False).cached_tokens == erwartet


def test_old_chats_are_not_shown_as_free(tmp_path):
    neu, alt, gezaehlt = kosten.leer(), kosten.leer(), kosten.leer()
    kosten.fortsetzen(neu, {})
    kosten.fortsetzen(alt, {"turns": 3, "prompt_tokens": 5})
    kosten.fortsetzen(gezaehlt, {"turns": 3, "kosten_usd": 0})
    assert [s["kosten_teil"] for s in (neu, alt, gezaehlt)] == [0, 1, 0]


def test_live_update_is_not_saved_with_the_chat():
    bus = server.EventBus()
    q = bus.subscribe(False)
    q.get_nowait()
    bus.publish({"type": "kosten", "kosten_usd": 1})
    assert q.get_nowait()["type"] == "kosten" and bus.log == []
