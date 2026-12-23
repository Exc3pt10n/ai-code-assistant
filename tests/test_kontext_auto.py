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

    def unload(self, model):
        self.ctx = None

    def tempo(self, model, num_ctx):
        return 60.0 if self.bedarf() <= self.total else 10.0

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


@pytest.mark.parametrize("total", [24.0, 48.0, 96.0])
def test_no_fixed_cap_only_memory_and_model_limit(monkeypatch, tmp_path, total):
    """22.12.2026: Bis dahin galt für alle höchstens 65.536 – zu wenig für Karten wie die RTX 6000."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, total=total, datei=5.0)
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and k.bedarf() < total and ctx > 65536
    assert ctx == 262144 or total - k.bedarf() < 3.5              # Modellgrenze erreicht oder Speicher genutzt
    assert total < 96 or ctx == 262144


def test_reserve_does_not_grow_forever():
    assert kontext.reserve(8) == 1.2 and kontext.reserve(24) == pytest.approx(1.44) and kontext.reserve(96) == 3.0


def test_overfull_card_steps_down_gently(monkeypatch, tmp_path):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, total=96.0, datei=40.0, echt=int(PRO_TOKEN * 1.06), info={**INFO, "x.context_length": 2 ** 20})
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and k.bedarf() < 95.8 and ctx > 300000 and len(k.laden) <= 4


def test_far_too_big_fixed_choice_needs_few_loads(monkeypatch):
    from kern.backends import fit_context
    k = Karte(monkeypatch)
    k.ps = lambda: [{"name": "m", "context": k.ctx, "gpu_percent": min(100, int(100 * k.total / k.bedarf()))}]
    ctx, gpu = fit_context(k, "m", 1048576)
    assert gpu == 100 and len(k.laden) <= 6 and ctx >= 32768


def test_model_limit_wins(monkeypatch):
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
    assert gpu == 100 and ctx >= 65536 and k.bedarf() < k.total and len(k.laden) <= 4
    neu = Karte(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN // 8)      # Neustart: gleich richtig laden
    zweiter = kontext.fit(neu, "m", 24576)[0]
    assert zweiter >= ctx and len(set(neu.laden)) <= 2 and neu.bedarf() < neu.total
    drei = Karte(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN // 8)     # danach bleibt es stabil
    assert kontext.fit(drei, "m", 24576)[0] >= zweiter and len(set(drei.laden)) == 1 and drei.bedarf() < drei.total


def test_wrong_measurement_is_corrected_and_not_taken_with_other_models(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, andere=2.2, datei=17.9)
    k._records = {f"m|{int(17.9 * 2**30)}": {"need": 1000.0, "ok": 200000, "tps": 60.0}}     # viel zu kleiner Messwert
    ctx, gpu = kontext.fit(k, "m", 24576)
    assert gpu == 100 and k.bedarf() < k.total
    k2 = Karte(monkeypatch, andere=1.5)
    k2._records = {}
    k2.ps = lambda: [{"name": "anderes", "context": 4096, "gpu_percent": 100}] + (
        [{"name": "m", "context": k2.ctx, "gpu_percent": 100}] if k2.ctx else [])
    kontext.fit(k2, "m", 24576)
    assert not any(v.get("need") for v in k2._records.values())


class Stumm(Karte):
    """Wie auf der RX 7900 XTX: Was nicht passt, landet im Arbeitsspeicher – gemeldet werden trotzdem 100 %, und die
    Karte wird nie voll. Nur das Tempo verrät es."""
    voll = 22.6

    def __init__(self, monkeypatch, **kw):
        super().__init__(monkeypatch, **kw)
        monkeypatch.setattr(hardware, "gpu_usage", lambda: {"mem_used_gb": round(min(self.voll, self.bedarf()), 1),
                                                            "mem_total_gb": self.total})

    def tempo(self, model, num_ctx):
        return 65.0 if self.bedarf() <= self.voll else 10.0

    def ps(self):
        return [{"name": "m", "context": self.ctx, "gpu_percent": 100}] if self.ctx else []


@pytest.mark.parametrize("teil", [2, 4, 8])
def test_memory_does_not_creep_into_ram(tmp_path, monkeypatch, teil):
    """Gesehen 22.12.2026: 397.312 Token bei 10 Token/s, weil es mit jedem Laden weiter wuchs."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    kw = {"andere": 1.6, "datei": 17.9, "echt": PRO_TOKEN // teil, "info": {**INFO, "x.context_length": 2 ** 20}}
    k = Stumm(monkeypatch, **kw)
    ctx = 24576
    groessen = []
    for _ in range(5):                                                        # Projekt öffnen, Modell wählen …
        ctx, _gpu = kontext.fit(k, "m", ctx)
        groessen.append(ctx)
        assert k.tempo("m", ctx) == 65.0 and k.ctx == ctx
    assert len(set(groessen)) == 1 and ctx >= 28672
    neu = Stumm(monkeypatch, **kw)                                            # Neustart
    assert kontext.fit(neu, "m", 397312)[0] >= ctx and neu.tempo("m", 0) == 65.0 and len(set(neu.laden)) <= 2


def test_old_oversized_setting_is_repaired(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    kw = {"andere": 1.6, "datei": 17.9, "echt": PRO_TOKEN // 4, "info": {**INFO, "x.context_length": 2 ** 20}}
    k = Stumm(monkeypatch, **kw)
    assert kontext.before_turn(k, "m", 397312) < 65536                        # noch nicht geladen
    k.warmup("m", 397312)                                                     # so geladen, wie 0.25.0 es hinterließ
    ctx, _ = kontext.fit(k, "m", 397312)
    assert ctx < 200000 and k.tempo("m", ctx) == 65.0


def test_without_speed_numbers_only_the_safe_size(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN // 8)
    k.tempo = lambda model, ctx: None
    ctx, _ = kontext.fit(k, "m", 24576)
    assert ctx < 40000 and len(k.laden) == 1


def test_usage_comes_from_the_biggest_nvidia_card(monkeypatch):
    monkeypatch.setattr(hardware.shutil, "which", lambda n: n)
    monkeypatch.setattr(hardware, "_run", lambda *a, **k: "5, 1024, 8192, 40, 20, 300, 0, Klein\n9, 2048, 98304, 50, 90, 900, 30, RTX 6000\n")
    u = hardware._nvidia_usage()
    assert (u["mem_total_gb"], u["mem_used_gb"], u["name"]) == (96.0, 2.0, "RTX 6000")


def test_fixed_choice_is_limited_to_what_the_model_can(tmp_path, monkeypatch):
    import kern.server as server
    from kern.config import Settings
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    app = server.App(Settings(tmp_path / "s.json"))
    app.backend = Karte(monkeypatch, datei=2.0, info={**INFO, "x.context_length": 40960})
    app.settings.update(model="m", num_ctx=131072, ctx_auto=False)
    app.warmup()
    assert app.settings["num_ctx"] == 40960 and max(app.backend.laden) == 40960
    assert kontext.known_limit(app.backend, "m") == 40960


@pytest.mark.parametrize("andere", [1.6, 2.2, 2.9])
def test_fixed_buffer_does_not_keep_the_memory_small(tmp_path, monkeypatch, andere):
    """Gesehen 22.12.2026: 28.672 Token, obwohl deutlich mehr in den Grafikspeicher passte."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    kw = {"andere": andere, "datei": 17.9, "echt": 23000, "info": {**INFO, "x.context_length": 2 ** 20}}
    k = Stumm(monkeypatch, **kw)
    ctx, _ = kontext.fit(k, "m", 28672)
    assert ctx >= 40960 and k.tempo("m", ctx) == 65.0 and len(k.laden) <= 4
    neu = Stumm(monkeypatch, **kw)                                            # Neustart: bleibt und lädt nicht herum
    assert kontext.fit(neu, "m", ctx)[0] >= 0.85 * ctx and neu.tempo("m", 0) == 65.0 and len(set(neu.laden)) <= 2


def test_values_from_0251_get_one_more_try(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Stumm(monkeypatch, andere=2.2, datei=17.9, echt=23000)
    k._records = {f"m|{int(17.9 * 2**30)}": {"need": 0.6 * 2**30 / 28672 + 23000, "ok": 28672, "tps": 65.0}}
    assert kontext.fit(k, "m", 28672)[0] >= 40960 and k.tempo("m", 0) == 65.0


def _app(tmp_path, monkeypatch, k):
    import threading
    from types import SimpleNamespace

    from kern.server import App
    from test_core import settings
    app = App.__new__(App)
    app.settings, app.backend, app.fit_lock = settings(tmp_path, model="m", num_ctx=28672), k, threading.RLock()
    app.ereignisse = []
    app.bus = SimpleNamespace(publish=app.ereignisse.append)
    app.comparing = None
    monkeypatch.setattr(App, "_ctx_auto", lambda self: True)
    app.agent = SimpleNamespace(busy=True, _stop=False, system="x", warmup=lambda: None)
    app.agent.run_turn = lambda t, a: app.ereignisse.append(("lauf", app.settings["num_ctx"], k.ctx))
    return app


def test_first_task_measures_before_it_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Stumm(monkeypatch, andere=2.2, datei=17.9, echt=23000)
    app = _app(tmp_path, monkeypatch, k)
    app._run_turn("x", [])
    lauf = next(e for e in app.ereignisse if isinstance(e, tuple))
    assert lauf[1] == lauf[2] >= 40960 and app.agent.system is None


def test_task_waits_for_a_running_measurement(tmp_path, monkeypatch):
    import threading
    import time
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Stumm(monkeypatch, andere=2.2, datei=17.9, echt=23000)
    app = _app(tmp_path, monkeypatch, k)
    drin, weiter = threading.Event(), threading.Event()
    echt = kontext.fit

    def langsam(*a):
        drin.set()
        weiter.wait(5)
        return echt(*a)
    monkeypatch.setattr(kontext, "fit", langsam)
    w = threading.Thread(target=app.warmup)
    w.start()
    assert drin.wait(5)
    t = threading.Thread(target=app._run_turn, args=("x", []))
    t.start()
    time.sleep(0.3)
    assert not any(isinstance(e, tuple) for e in app.ereignisse)              # wartet noch
    app.agent._stop = True                                                    # „Stopp“ beim Warten geht nicht verloren
    weiter.set()
    w.join(10)
    t.join(10)
    lauf = next(e for e in app.ereignisse if isinstance(e, tuple))
    assert lauf[1] == lauf[2] >= 40960 and app.agent.stop_vorab
    n = len(k.laden)
    app.warmup()                                                              # Auftrag läuft: Modell nicht anfassen
    assert len(k.laden) == n


def test_report_shows_how_the_size_was_chosen(tmp_path, monkeypatch, caplog):
    import json
    import logging
    import zipfile

    from kern import diagnose
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "daten"))
    k = Stumm(monkeypatch, andere=2.2, datei=17.9, echt=PRO_TOKEN)
    monkeypatch.setattr(logging.getLogger("kern"), "propagate", True)
    with caplog.at_level(logging.INFO, logger="kern"):
        kontext.fit(k, "m", 28672)
    for wort in ("wird eingemessen", "Tempo", "möglich wären", "eingestellt auf"):
        assert wort in caplog.text
    with zipfile.ZipFile(diagnose.build(tmp_path)) as z:
        assert any("ok" in v for v in json.loads(z.read("gedaechtnis_messwerte.json")).values())


def test_shared_memory_of_the_same_card_is_reported():
    a, b = "luid_0x00000000_0x0000AAAA_phys_0", "luid_0x00000000_0x0000BBBB_phys_0"
    r = hardware.pdh_summary({}, {a: 21.5 * 2**30, b: 2**28}, {a: 2.9 * 2**30, b: 2**30})
    assert r["mem_used_gb"] == 21.5 and r["mem_shared_gb"] == 2.9
    assert "mem_shared_gb" not in hardware.pdh_summary({}, {a: 2**30})


def test_two_measurements_show_the_real_need(tmp_path, monkeypatch):
    """Gesehen 22.12.2026: 16.000 Token mehr kosteten 0,1 GB – dann geht noch deutlich mehr."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    kw = {"andere": 2.1, "datei": 17.9, "echt": 9000, "info": {**INFO, "x.context_length": 2 ** 20}}
    k = Stumm(monkeypatch, **kw)
    ctx, _ = kontext.fit(k, "m", 28672)
    assert ctx >= 90000 and k.tempo("m", ctx) == 65.0 and k.bedarf() <= 24 - 1.2 and len(k.laden) <= 6
    neu = Stumm(monkeypatch, **kw)
    assert kontext.fit(neu, "m", ctx)[0] >= 0.85 * ctx and len(set(neu.laden)) <= 2


def test_growing_stops_when_it_spills_into_shared_memory(tmp_path, monkeypatch):
    """Rutscht es in den Arbeitsspeicher, merkt es die kurze Tempoprobe mit leerem Gedächtnis nicht immer."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Karte(monkeypatch, andere=2.1, datei=17.9, echt=9000, info={**INFO, "x.context_length": 2 ** 20})
    monkeypatch.setattr(hardware, "gpu_usage", lambda: {
        "mem_used_gb": round(min(21.3, k.bedarf()), 1), "mem_total_gb": 24.0,
        "mem_shared_gb": round(1 + max(0, k.bedarf() - 21.3), 1)})
    k.tempo = lambda model, ctx: 60.0
    kontext.fit(k, "m", 28672)
    assert k.bedarf() <= 21.7


def test_old_failed_attempt_no_longer_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    k = Stumm(monkeypatch, andere=2.2, datei=17.9, echt=23000)
    import time
    k._records = {f"m|{int(17.9 * 2**30)}": {"need": 0.6 * 2**30 / 28672 + 23000, "ok": 28672, "tps": 65.0, "probe": True,
                                              "zu_gross": 36864, "zeit": time.time()}}
    assert kontext.fit(k, "m", 28672)[0] >= 40960 and k.tempo("m", 0) == 65.0


class Startet(Karte):
    """Ollama fährt noch hoch: Bis `ab` Anfragen gestellt sind, kommt keine Antwort."""
    def __init__(self, *a, ab=3, **kw):
        super().__init__(*a, **kw)
        self.ab, self.fragen = ab, 0

    def erreichbar(self):
        self.fragen += 1
        return self.fragen > self.ab

    def _file_sizes(self):
        return super()._file_sizes() if self.fragen > self.ab else {}


def test_unreachable_ollama_keeps_the_measured_size(tmp_path, monkeypatch):
    """Protokoll vom 23.12.2026, 07:39: Ollama noch nicht bereit → 45.056 wurde zu 24.576 und blieb so."""
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    monkeypatch.setattr(kontext.time, "sleep", lambda s: None)
    k = Startet(monkeypatch, ab=10 ** 9)
    assert kontext.fit(k, "m", 45056) == (45056, None)
    assert k.laden == [] and "m" not in k.__dict__.get("_fit_last", {})
    k.ab = 0                                                     # jetzt antwortet es: ganz normal einmessen
    ctx, gpu = kontext.fit(k, "m", 45056)
    assert gpu == 100 and ctx > 24576


def test_app_waits_for_ollama_at_start(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    monkeypatch.setattr(kontext.time, "sleep", lambda s: None)
    k = Startet(monkeypatch, ab=3)
    assert kontext.bereit(k, 90) and k.fragen == 4
    k.ab = 10 ** 9
    assert not kontext.bereit(k)
    assert kontext.bereit(Karte(monkeypatch))                    # andere Anbieter kennen die Frage nicht


def test_unconfirmed_load_does_not_shrink(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    monkeypatch.setattr("kern.backends.time.sleep", lambda s: None)
    k = Karte(monkeypatch)
    k.ps = lambda: []                                            # geladen oder nicht? Ollama sagt es nicht
    assert kontext.fit(k, "m", 45056) == (45056, None) and "m" not in k._fit_last


def test_failed_size_request_is_not_remembered(monkeypatch):
    from kern import backends
    be = backends.OllamaBackend("http://x", 100)
    antwort = {"models": [{"name": "m", "size": 5}]}

    def aus(*a, **kw):
        raise backends.BackendError("aus")
    monkeypatch.setattr(backends, "_get_json", aus)
    assert be._file_sizes() == {} and not be.erreichbar()
    monkeypatch.setattr(backends, "_get_json", lambda *a, **kw: antwort)
    assert be._file_sizes() == {"m": 5} and be.erreichbar()
