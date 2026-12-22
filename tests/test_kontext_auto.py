"""0.19.0: Gedächtnis automatisch nach dem freien Grafikspeicher."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import hardware, kontext  # noqa: E402

INFO = {"general.architecture": "x", "x.block_count": 48, "x.context_length": 262144, "x.embedding_length": 2048,
        "x.attention.head_count": 32, "x.attention.head_count_kv": 4, "x.attention.key_length": 128,
        "x.attention.value_length": 128}
PRO_TOKEN = 2 * 256 * 4 * 48          # 98.304 Bytes


class Karte:
    """Grafikkarte und Ollama: Ein zu großes Gedächtnis landet teilweise auf dem Prozessor."""
    name = "ollama"
    url = "http://x"

    def __init__(self, monkeypatch, total=24.0, andere=1.5, datei=17.0, echt=PRO_TOKEN, puffer=0.6, info=INFO):
        self.total, self.andere, self.datei, self.echt, self.puffer = total, andere, datei, echt, puffer
        self.ctx, self.laden = None, []
        self._needs = {"m": kontext.needs_from_info(info)}
        monkeypatch.setattr(hardware, "gpu_usage", lambda: {"mem_used_gb": round(min(self.total, self.bedarf()), 1),
                                                            "mem_total_gb": self.total})

    def bedarf(self):
        return self.andere + (self.datei + self.puffer + self.ctx * self.echt / 2**30 if self.ctx else 0)

    def _file_sizes(self):
        return {"m": int(self.datei * 2**30)}

    def warmup(self, model, num_ctx=None, **kw):
        self.ctx = num_ctx
        self.laden.append(num_ctx)

    def ps(self):
        return [{"name": "m", "context": self.ctx,
                 "gpu_percent": 100 if self.bedarf() <= self.total else 80}] if self.ctx else []


def test_needs_from_model_info():
    assert kontext.needs_from_info(INFO) == (PRO_TOKEN, 262144)
    liste = {**INFO, "x.attention.head_count_kv": [4] * 24 + [0] * 24}      # nur jede zweite Schicht merkt sich etwas
    assert kontext.needs_from_info(liste)[0] == PRO_TOKEN // 2
    assert kontext.needs_from_info({}) is None and kontext.needs_from_info({"general.architecture": "y"}) is None


def test_uses_free_memory(monkeypatch):
    k = Karte(monkeypatch)
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and 32768 <= ctx < 65536 and len(k.laden) == 1
    assert k.bedarf() < k.total
    vorher = len(k.laden)
    assert kontext.fit(k, "m", ctx) == (ctx, 100)                 # schon passend: gleiche Größe, kein Hin und Her
    assert set(k.laden[vorher:]) <= {ctx}


def test_big_free_memory_is_capped_and_respects_model_limit(monkeypatch):
    k = Karte(monkeypatch, datei=5.0)
    assert kontext.fit(k, "m", 24576)[0] == kontext.MAX_AUTO
    k = Karte(monkeypatch, datei=5.0, info={**INFO, "x.context_length": 16384})
    assert kontext.fit(k, "m", 24576)[0] == 16384


def test_grows_when_model_needs_less_than_stated(monkeypatch):
    k = Karte(monkeypatch, echt=PRO_TOKEN // 4, datei=17.5)      # z. B. gleitendes Fenster
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and len(k.laden) == 2 and ctx == k.laden[1] > k.laden[0] and k.bedarf() < k.total


def test_shrinks_when_other_programs_use_the_card(monkeypatch):
    k = Karte(monkeypatch, andere=5.0)
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and ctx < 24576


def test_no_numbers_means_old_behaviour(monkeypatch):
    k = Karte(monkeypatch)
    monkeypatch.setattr(hardware, "gpu_usage", lambda: None)
    assert kontext.fit(k, "m", 24576)[0] == 24576 and k.laden == [24576]


@pytest.mark.parametrize("andere,jetzt,erwartet", [(1.5, 24576, "mehr"), (5.0, 49152, "weniger"), (1.5, None, "gleich")])
def test_before_turn_only_calculates(monkeypatch, andere, jetzt, erwartet):
    k = Karte(monkeypatch, andere=andere)
    passt = kontext.estimate(k, "m")
    neu = kontext.before_turn(k, "m", jetzt or passt)
    assert k.laden == []
    assert {"mehr": neu > 24576, "weniger": 8192 <= neu < 49152, "gleich": neu == passt}[erwartet]
    k.warmup("m", 30000)
    assert kontext.before_turn(k, "m", 24576) == 24576           # geladen: nicht mitten im Gespräch umladen


def test_settings_switch_between_auto_and_fixed(tmp_path, monkeypatch):
    import kern.server as server
    from kern.config import Settings
    monkeypatch.setattr(server.App, "warmup", lambda self: None)
    app = server.App(Settings(tmp_path / "s.json"))
    assert app.settings["ctx_auto"] is True
    app.update_settings({"num_ctx": 16384, "ctx_auto": False})
    assert app.settings["num_ctx"] == 16384 and app.settings["ctx_auto"] is False and not app._ctx_auto()
    app.update_settings({"ctx_auto": True})
    app.hardware = {"model_mem": {"kind": "vram"}}
    assert app._ctx_auto()
    app.hardware = {"model_mem": {"kind": "ram"}}                # ohne eigene Grafikkarte nie automatisch
    assert not app._ctx_auto()


def test_measured_need_beats_the_stated_upper_bound(tmp_path, monkeypatch):
    """Gesehen 22.12.2026: 40.960 Token, obwohl 65.536 passten – der angegebene Bedarf war nur eine Obergrenze."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN // 8)
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert (ctx, gpu) == (kontext.MAX_AUTO, 100) and k.bedarf() < k.total and len(k.laden) == 2
    neu = Karte(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN // 8)      # Neustart: gleich richtig laden
    assert kontext.fit(neu, "m", 24576)[0] == kontext.MAX_AUTO and len(neu.laden) == 1


def test_wrong_measurement_is_corrected_and_not_taken_with_other_models(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, andere=2.2, datei=17.9)
    k._measured_needs = {f"m|{int(17.9 * 2**30)}": 1000.0}                     # viel zu kleiner alter Messwert
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and k.bedarf() < k.total
    k2 = Karte(monkeypatch, andere=1.5)
    k2._measured_needs = {}
    k2.ctx = 4096                                                             # es ist schon ein Modell geladen
    kontext.fit(k2, "m", 24576)
    assert k2._measured_needs == {}
