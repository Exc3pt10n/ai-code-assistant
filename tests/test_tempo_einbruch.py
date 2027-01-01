"""0.30.10: Das Tempo bricht erst bei der Arbeit ein, lange nach dem Einmessen (Bericht vom 25.12.2026)."""
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import hardware, kontext  # noqa: E402
from test_core import proj  # noqa: E402,F401
from test_kontext_auto import INFO, Karte  # noqa: E402

GROSS = 114688


@pytest.fixture
def karte(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    monkeypatch.setattr(kontext.time, "sleep", lambda s: None)
    monkeypatch.setattr(hardware, "ollama_usage", lambda vram=None: {"vram_gb": round(k.bedarf() - k.andere, 1), "ram_gb": 1.0})
    k = Karte(monkeypatch, andere=1.9, datei=17.9, echt=17000, info={**INFO, "x.context_length": 2 ** 20})
    k.tempo = lambda model, ctx: 126.0
    k._records = {f"m|{int(17.9 * 2**30)}": {"need": 24214.0, "ok": GROSS, "tps": 126.0, "probe": 2}}
    k.warmup("m", GROSS)
    k.laden.clear()
    return k


def rec(k):
    return next(iter(k._records.values()))


def antworten(k, ctx, *tempo):
    return [kontext.beobachten(k, "m", ctx, 200, 200 / t * 1000) for t in tempo]


def test_real_run_is_recognised_once(karte):
    """Schritte 3 bis 12 des Laufs von 13:39 Uhr."""
    assert antworten(karte, GROSS, 94.5, 94.6, 92.8, 33.6, 22.8, 24.3, 24.5, 23.1) == [False] * 5 + [True, False, False]
    assert kontext.langsam(karte, "m")
    antworten(karte, GROSS, 90)
    assert not kontext.langsam(karte, "m")


def test_normal_variation_is_no_alarm(karte):
    assert not any(antworten(karte, GROSS, 53.4, 49.4, 51.7, 46.2, 105.7, 33.6, 60))
    assert not any(kontext.beobachten(karte, "m", GROSS, 20, 2000) for _ in range(5))      # zu kurz zum Messen
    rec(karte).clear()                                                                     # nie eingemessen
    assert not any(antworten(karte, GROSS, 5, 5, 5))


def test_smaller_size_holds_while_the_other_program_is_open(karte):
    antworten(karte, GROSS, 24, 24, 24)
    neu = kontext.verkleinern(karte, "m", GROSS)
    assert neu == 86016 and karte.ctx is None and not kontext.langsam(karte, "m")
    assert kontext.before_turn(karte, "m", neu) == neu
    for _ in range(3):                                             # auch beim Einmessen nicht wieder zu groß
        karte.__dict__.pop("_fit_last", None)
        karte.unload("m")
        assert kontext.fit(karte, "m", neu)[0] == neu
    rec(karte)["voll"][2] = time.time() - 8 * 86400                # nach einer Woche darf es noch einmal probieren
    karte.unload("m")
    assert kontext.fit(karte, "m", neu)[0] > neu


def test_day_with_other_programs(tmp_path, monkeypatch, karte):
    """Bambu Studio auf und wieder zu: kleiner, solange es nötig ist, danach wieder groß."""
    app = _app(tmp_path, monkeypatch, karte)
    app.agent = SimpleNamespace(busy=True, _stop=False, system="x", session_stats={"ctx_used": 0})
    kontext.fit(karte, "m", GROSS, neu=True)
    karte.laden.clear()
    assert app.gedaechtnis("m", GROSS) == GROSS and not karte.laden                      # nichts geändert: nichts laden
    karte.andere = 3.4
    klein = app.gedaechtnis("m", GROSS)                                                  # vor dem Auftrag, nicht erst danach
    assert 24576 <= klein < GROSS and karte.ctx == klein and 24 - karte.bedarf() >= 1
    karte.laden.clear()
    assert app.gedaechtnis("m", klein) == klein and not karte.laden                      # nicht bei jedem Auftrag neu
    karte.andere = 1.9
    app.agent.session_stats["ctx_used"] = 40000
    assert app.gedaechtnis("m", klein) == klein and not karte.laden                      # langer Chat: Neulesen zu teuer
    app.agent.session_stats["ctx_used"] = 0
    assert app.gedaechtnis("m", klein) == GROSS == karte.ctx                             # neuer Chat: wieder groß


def test_grows_again_after_a_slowdown(karte):
    karte.andere = 3.4
    antworten(karte, GROSS, 24, 24, 24)
    klein = kontext.verkleinern(karte, "m", GROSS)
    karte.warmup("m", klein)
    assert kontext.passt_noch(karte, "m", klein, 0)                                      # Programm noch offen
    karte.andere = 1.9
    assert not kontext.passt_noch(karte, "m", klein, 0)
    assert kontext.fit(karte, "m", klein, neu=True)[0] == GROSS


def test_unknown_usage_changes_nothing(monkeypatch, karte):
    monkeypatch.setattr(hardware, "ollama_usage", lambda vram=None: {"vram_gb": None, "ram_gb": 1.0})
    karte.andere = 5
    assert kontext.passt_noch(karte, "m", GROSS, 0)


def test_less_free_memory_shrinks_further(karte):
    antworten(karte, GROSS, 24, 24, 24)
    karte.andere = 3.4
    neu = kontext.verkleinern(karte, "m", GROSS)
    assert 24576 <= neu < 86016


def test_stops_when_shrinking_does_not_help(karte):
    """Rechnet ein Spiel mit, hilft ein kleineres Gedächtnis nicht: nicht immer weiter schrumpfen."""
    antworten(karte, GROSS, 24, 24, 24)
    neu = kontext.verkleinern(karte, "m", GROSS)
    karte.warmup("m", neu)
    assert antworten(karte, neu, 24, 24, 24)[-1]
    assert kontext.verkleinern(karte, "m", neu) == neu and karte.ctx == neu
    assert rec(karte)["ok"] == GROSS and "voll" not in rec(karte)
    assert kontext.langsam(karte, "m")                             # die Anzeige sagt es trotzdem
    antworten(karte, neu, 90)
    antworten(karte, neu, 24, 24, 24)
    assert kontext.verkleinern(karte, "m", neu) == neu


def test_nearly_full_card_is_measured_again(karte, monkeypatch):
    """Protokoll 13:28 Uhr: 23,2 statt 22,4 GB belegt, trotzdem „schon passend geladen“."""
    belegt = {"v": 22.4}
    echt = hardware.gpu_usage
    monkeypatch.setattr(hardware, "gpu_usage", lambda: {"mem_used_gb": belegt["v"], "mem_total_gb": 24.0} if karte.ctx else echt())
    assert kontext.fit(karte, "m", GROSS) == (GROSS, 100) and not karte.laden
    belegt["v"] = 23.2
    karte.andere = 2.9
    assert kontext.fit(karte, "m", GROSS)[0] < GROSS and karte.laden


def test_tight_card_is_not_reloaded_every_time(karte, monkeypatch):
    """War es schon beim Einmessen so voll, ändert neues Laden nichts."""
    monkeypatch.setattr(hardware, "gpu_usage", lambda: {"mem_used_gb": 23.2, "mem_total_gb": 24.0})
    rec(karte)["belegt"] = 23.1
    assert kontext.fit(karte, "m", GROSS) == (GROSS, 100) and not karte.laden


def test_long_chat_is_not_reloaded_for_a_small_gain(monkeypatch, karte):
    """Bericht 01.01.2027: 122.880 „zu groß“, 114.688 „möglich“, nach dem Neuladen wieder 122.880 und 110 s Neulesen."""
    monkeypatch.setattr(kontext, "_usage", lambda: (23.4, 24.0))
    monkeypatch.setattr(kontext, "_andere", lambda: 2.4)
    monkeypatch.setattr(kontext, "_luft", lambda *a: False)
    moeglich = {"v": 114688}
    monkeypatch.setattr(kontext, "_rechnen", lambda *a: moeglich["v"])
    assert not kontext.passt_noch(karte, "m", 122880, 5000)
    assert kontext.passt_noch(karte, "m", 122880, 67000)
    moeglich["v"] = 98304                                # hier fehlt wirklich viel
    assert not kontext.passt_noch(karte, "m", 122880, 67000)


def _app(tmp_path, monkeypatch, k, auto=True):
    from kern.server import App
    from test_core import settings
    app = App.__new__(App)
    app.settings, app.backend, app.fit_lock = settings(tmp_path, model="m", num_ctx=GROSS), k, threading.RLock()
    app.ereignisse, app.comparing = [], None
    app.bus = SimpleNamespace(publish=app.ereignisse.append)
    monkeypatch.setattr(App, "_ctx_auto", lambda self: auto)
    return app


@pytest.mark.parametrize("auto", [True, False])
def test_running_task_continues_with_smaller_memory(tmp_path, monkeypatch, karte, auto):
    app = _app(tmp_path, monkeypatch, karte, auto)
    for _ in range(3):
        app.tempo_pruefen(200, 8000)
    assert app.settings["num_ctx"] == (86016 if auto else GROSS)   # fest gewählte Größe bleibt
    assert {"type": "models"} in app.ereignisse
    assert any(e["type"] == "notice_global" for e in app.ereignisse) is auto
    assert kontext.langsam(karte, "m") is not auto


def test_check_never_breaks_a_task(tmp_path, monkeypatch, karte):
    app = _app(tmp_path, monkeypatch, karte)
    karte.unload = lambda m: 1 / 0
    for _ in range(4):
        app.tempo_pruefen(200, 8000)
    assert app.settings["num_ctx"] == GROSS


def test_agent_uses_the_new_size_from_the_next_step(proj, tmp_path):
    from kern.agent import Agent
    from test_core import FakeBackend, settings

    class Backend(FakeBackend):
        groessen = []

        def chat(self, model, messages, tools, num_ctx, *a):
            self.groessen.append(num_ctx)
            res = super().chat(model, messages, tools, num_ctx, *a)
            res.completion_tokens, res.gen_ms = 200, 8000.0
            return res
    s = settings(tmp_path, permission_mode="alles", num_ctx=GROSS)
    ag = Agent(proj, Backend([("find_symbol", {"name": "login"}), ("read_file", {"path": "app/login.py"}), "Fertig."]), s,
               lambda e: None)
    gemeldet = []

    def kleiner(tokens, ms):
        gemeldet.append((tokens, ms))
        s.update(num_ctx=86016)
    ag.nach_antwort = kleiner
    ag.run_turn("Wo wird der Login geprüft?")
    assert Backend.groessen[:2] == [GROSS, 86016] and gemeldet[0] == (200, 8000.0)


def test_own_reserve_is_left_free(karte):
    """Bambu Studio und Edge während des Auftrags geöffnet: Dafür soll sich Platz reservieren lassen."""
    frei = {}
    for wunsch in ("auto", 2, 4):
        karte.vram_frei = wunsch
        kontext.reserve_geaendert(karte, "m")
        ctx, gpu = kontext.fit(karte, "m", GROSS)
        assert gpu == 100 and ctx == karte.ctx
        frei[wunsch] = 24 - karte.bedarf()
    assert frei["auto"] >= 1.4 and frei[2] >= 1.85 and frei[4] >= 3.1 and frei["auto"] < frei[2] < frei[4]
    assert karte.ctx == 24576                                      # nie kleiner als die Standardgröße
    karte.vram_frei = "auto"                                       # zurück: wieder so groß wie vorher
    kontext.reserve_geaendert(karte, "m")
    assert kontext.fit(karte, "m", 24576)[0] == GROSS
    assert kontext.reserve(24, karte) == pytest.approx(1.44)
    karte.vram_frei = 60
    assert kontext.reserve(24, karte) == 12


def test_reserve_setting_applies_to_the_next_task(tmp_path, monkeypatch, karte):
    from kern.server import App
    app = _app(tmp_path, monkeypatch, karte)
    app.agent = SimpleNamespace(busy=True, _stop=False, system="x", native_tools=True, warmup=lambda: None)
    gestartet = []
    monkeypatch.setattr(App, "warmup", lambda self: gestartet.append(1))
    app.update_settings({"vram_frei": "3"})
    time.sleep(0.05)
    assert app.settings["vram_frei"] == karte.vram_frei == 3.0 and gestartet
    assert karte.ctx == GROSS                                      # laufender Auftrag bleibt unberührt
    neu = app.gedaechtnis("m", GROSS)
    assert neu < GROSS and karte.ctx == neu and 24 - karte.bedarf() >= 2.85
    assert app.gedaechtnis("m", neu) == neu and not app.reserve_offen
    for falsch in ("viel", None, float("nan")):
        app.update_settings({"vram_frei": falsch})
        assert app.settings["vram_frei"] == 3.0
    app.update_settings({"vram_frei": "auto"})
    assert karte.vram_frei == "auto" and app.reserve_offen
