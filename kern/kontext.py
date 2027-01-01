"""Gedächtnis (Kontextgröße) automatisch nach dem freien Grafikspeicher wählen.

Vor dem Laden wird gerechnet: freier Grafikspeicher minus Modelldatei minus Reserve, geteilt durch den Bedarf je
Token (aus den Angaben des Modells). Eine feste Obergrenze gibt es nicht: Es zählen der freie Speicher und das
größte Gedächtnis, das das Modell kann. Nach dem Laden werden Verbrauch und Tempo gemessen; mehr gibt es nur ohne
Tempoverlust. Ohne eigene
Grafikkarte oder ohne Messwerte bleibt alles wie bisher (Standardgröße, bei Bedarf verkleinert).
"""
from __future__ import annotations

import json
import time

from .backends import CLOUD_CTX, BackendError, _post_stream, fit_context, gpu_share, is_cloud_model
from .config import default_ctx

GB = 2**30
RASTER = 4096
MIN_CTX = 8192
SCHWELLE = 8192         # ein geladenes Modell nur für mindestens so viel mehr Gedächtnis neu laden
LANGSAM = 0.75          # unter diesem Anteil des Tempos liegt ein Teil nicht auf der Grafikkarte
AUSGELAGERT = 0.3       # so viele GB mehr im gemeinsamen Speicher sind noch Messrauschen
PROBE = 2               # Stand des Einmessens; ältere Messwerte werden einmal neu ausprobiert
NEU_VERSUCHEN = 7 * 86400     # so lange gilt „zu groß“, danach darf es noch einmal probiert werden
EINBRUCH = 0.3          # so wenig vom gemessenen Tempo schafft ein Modell nur, wenn etwas ausgelagert ist
EINBRUCH_AUFRUFE = 3    # so viele Antworten hintereinander müssen so langsam sein
KURZER_CHAT = 12000     # bis zu so vielen Token kostet das Neulesen nach dem Laden nur Sekunden
KLEINER = 0.75          # Schritt nach unten, wenn das Tempo bei der Arbeit einbricht


def reserve(total: float, backend=None) -> float:
    """Frei zu lassender Grafikspeicher (GB): Rechenpuffer von Ollama und Luft für Windows und Browser.

    Eine eigene Vorgabe (Einstellung vram_frei) geht vor. Gesehen 25.12.2026: Ein 3D-Druck-Programm und der Browser,
    während eines Auftrags geöffnet, haben das Modell bei 1,4 GB Reserve aus dem Grafikspeicher gedrängt."""
    eigen = getattr(backend, "vram_frei", None)
    if isinstance(eigen, (int, float)) and eigen > 0:
        return min(float(eigen), total / 2)
    return min(3.0, max(1.2, total * 0.06))      # bei sehr großen Karten nicht weiter mitwachsen


def reserve_geaendert(backend, model: str) -> None:
    """Neue Vorgabe: Das geladene Modell gilt nicht mehr als passend, beim nächsten fit() wird neu gerechnet."""
    backend.__dict__["_neu_rechnen"] = True


def model_needs(backend, model: str) -> tuple[int, int] | None:
    """(Bytes je Token Gedächtnis, größtes Gedächtnis des Modells) laut Ollama; None = unbekannt.

    Obergrenze: Manche Modelle (z. B. mit gleitendem Fenster) brauchen weniger – dann bleibt etwas frei."""
    cache = backend.__dict__.setdefault("_needs", {})
    if model in cache:
        return cache[model]
    try:
        resp = _post_stream(backend.url + "/api/show", {"model": model}, timeout=30)
        with resp:
            info = json.loads(resp.read().decode("utf-8")).get("model_info") or {}
        needs = needs_from_info(info)
    except (BackendError, OSError, ValueError, AttributeError):
        return None
    cache[model] = needs
    return needs


def needs_text(backend, model: str) -> str:
    n = model_needs(backend, model)
    return f"{n[0]} Bytes je Token, höchstens {n[1]} Token" if n else "unbekannt"


def known_limit(backend, model: str) -> int | None:
    """Größtes Gedächtnis des Modells, falls schon abgefragt – fragt selbst nicht nach."""
    limits, needs = backend.__dict__.get("_limits", {}), backend.__dict__.get("_needs", {}).get(model)
    return limits.get(model) or limits.get(f"{model}:latest") or (needs[1] if needs else None)


def cloud_ctx(backend, model: str, wunsch: int = 0, fragen: bool = True) -> int:
    """Gedächtnis für ein Cloud-Modell: so viel, wie das Modell kann, oder die eigene Wahl (Einstellung ctx_cloud).

    Gesehen 27.12.2026: Alle Cloud-Modelle bekamen fest 65.536 Token. deepseek-v4.1-flash verlor dadurch zweimal, was es
    gelesen hatte, und las fast die Hälfte doppelt."""
    limit = known_limit(backend, model)
    if not limit and fragen and hasattr(backend, "capabilities"):
        backend.capabilities(model)                      # holt die Angaben von Ollama; kostet kein Kontingent
        limit = known_limit(backend, model)
    wunsch = int(wunsch or 0)
    return min(wunsch, limit or wunsch) if wunsch > 0 else limit or CLOUD_CTX


def gemessen(backend, model: str) -> int | None:
    """Größtes Gedächtnis, das auf diesem Rechner nachweislich mit vollem Tempo lief; None = noch nicht gemessen."""
    try:
        _record(backend, "")                             # lädt die gespeicherten Messwerte
        return int(backend._records.get(_key(backend, model), {}).get("ok") or 0) or None
    except (AttributeError, TypeError, ValueError):
        return None


def needs_from_info(info: dict) -> tuple[int, int] | None:
    try:
        arch = info["general.architecture"]

        def get(key, default=None):
            v = info.get(f"{arch}.{key}")
            return default if v is None else v
        layers = int(get("block_count"))
        heads = get("attention.head_count")
        head = max(heads) if isinstance(heads, list) else int(heads)
        kv = get("attention.head_count_kv", head)
        kv_sum = sum(int(x) for x in kv) if isinstance(kv, list) and kv else int(kv or head) * layers
        size = int(get("embedding_length")) // max(1, head)
        key, value = int(get("attention.key_length", size)), int(get("attention.value_length", size))
        per_token = 2 * (key + value) * kv_sum          # 2 Bytes je Wert (f16)
        limit = int(get("context_length"))
        return (per_token, limit) if per_token > 0 and limit > 0 else None
    except (KeyError, TypeError, ValueError):
        return None


def fitting(free_gb: float, per_token: int, limit: int) -> int:
    """Größtes Gedächtnis (im Raster), das in free_gb passt; 0 = gar keins."""
    ctx = int(free_gb * GB / per_token) // RASTER * RASTER if free_gb > 0 else 0
    return max(0, min(ctx, limit))


def _usage() -> tuple[float, float] | None:
    """(belegt, gesamt) in GB auf der eigenen Grafikkarte."""
    from . import hardware
    u = hardware.gpu_usage() or {}
    used, total = u.get("mem_used_gb"), u.get("mem_total_gb")
    return (float(used), float(total)) if used is not None and total else None


def _key(backend, model: str) -> str:
    sizes = backend._file_sizes()
    return f"{model}|{sizes.get(model) or sizes.get(model + ':latest') or 0}"


def _store():
    from .config import data_dir
    return data_dir() / "gedaechtnis_messwerte.json"      # neuer Name: die Werte bis 0.25.0 waren oft falsch


def _record(backend, model: str) -> dict:
    """Was über das Modell auf diesem Rechner gemessen ist: need = Bytes je Token, ok = größtes Gedächtnis mit vollem
    Tempo, tps = dieses Tempo, zu_gross = ab hier wurde es langsam (mit Zeitpunkt)."""
    cache = backend.__dict__.get("_records")
    if cache is None:
        try:
            raw = json.loads(_store().read_text(encoding="utf-8"))
            cache = {k: dict(v) for k, v in raw.items() if isinstance(v, dict)}
        except (OSError, ValueError, TypeError, AttributeError):
            cache = {}
        backend._records = cache
    return cache.setdefault(_key(backend, model), {})


def _save(backend) -> None:
    try:
        path = _store()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(backend._records), encoding="utf-8")
    except OSError:
        pass


def _log(text: str) -> None:
    """Jeden Schritt beim Einmessen festhalten: Ob es klappt, zeigt sich nur auf der Grafikkarte des Nutzers."""
    from . import protokoll
    protokoll.LOG.info("Gedächtnis: %s", text)


def _belegt() -> str:
    """Für das Protokoll. Der gemeinsame Speicher zählt beim Rechnen nicht mit: Er liegt im Arbeitsspeicher."""
    from . import hardware
    u = hardware.gpu_usage() or {}
    return (f"belegt {u.get('mem_used_gb')} von {u.get('mem_total_gb')} GB, "
            f"gemeinsamer Speicher {u.get('mem_shared_gb', 'unbekannt')} GB")


def _measure(backend, model: str, before: float, after: float, ctx: int) -> None:
    """Aus dem Verbrauch vor und nach dem Laden den Bedarf je Token bestimmen. Nur aufrufen, wenn das Tempo stimmt:
    Liegt ein Teil im Arbeitsspeicher, wäre der Messwert viel zu klein.

    Die Angaben des Modells sind nur eine Obergrenze. Gesehen 22.12.2026: muse-glimmer-1.5 bekam 40.960 Token, weil
    die Rechnung mehr verlangte, obwohl am selben Tag 65.536 in denselben Grafikspeicher passten. Der Rechenpuffer
    steckt mit im Messwert – er ist also eher zu hoch als zu niedrig."""
    needs, size = model_needs(backend, model), float(_key(backend, model).rsplit("|", 1)[1])
    if needs and size and ctx >= MIN_CTX:
        _record(backend, model)["need"] = max(((after - before) * GB - size) / ctx, needs[0] / 16)


def _tempo(backend, model: str, ctx: int) -> float | None:
    """Schreibtempo mit diesem Gedächtnis (Token/s), der bessere von zwei kurzen Versuchen; None = nicht messbar."""
    messen = getattr(backend, "tempo", None)
    werte = [t for t in (messen(model, ctx) for _ in range(2)) if t] if messen else []
    _log(f"{model} mit {ctx}: Tempo {[round(t, 1) for t in werte] or 'nicht messbar'} Token/s, {_belegt()}")
    return max(werte) if werte else None


def _loaded(backend, model: str) -> dict | None:
    names = {model, model + ":latest"}
    return next((m for m in backend.ps() if m.get("name") in names), None)


def _rechnen(backend, model: str, used: float, total: float, measured: bool) -> int | None:
    """Was passt, wenn `used` GB ohne dieses Modell belegt sind; None = nicht berechenbar."""
    needs, sizes = model_needs(backend, model), backend._file_sizes()
    size = sizes.get(model) or sizes.get(model + ":latest")
    if not needs or not size:
        return None
    per_token, limit = needs
    rec = _record(backend, model) if measured else {}
    real = rec.get("need")
    free = total - used - reserve(total, backend) - size * (1.0 if real else 1.03) / GB        # im Messwert steckt der Puffer schon
    ctx = fitting(free, min(per_token, real or per_token), limit)
    if rec.get("zu_gross") and time.time() - rec.get("zeit", 0) < NEU_VERSUCHEN and ctx >= rec["zu_gross"]:
        ctx = max(int(rec.get("ok") or 0), MIN_CTX)
    return min(ctx, _grenze(backend, model, used))


def _grenze(backend, model: str, andere_gb: float) -> int:
    """Obergrenze aus einem Einbruch bei der Arbeit: Sie gilt nur, solange andere Programme so viel belegen wie damals.

    Sind sie wieder zu, darf das Gedächtnis wachsen."""
    ab, ctx, zeit = _record(backend, model).get("voll") or (0, 0, 0)
    return int(ctx) if ctx and andere_gb >= ab - 0.3 and time.time() - zeit < NEU_VERSUCHEN else 2 ** 40


def estimate(backend, model: str, measured: bool = True) -> int | None:
    """Was gerade passt, ohne das Modell zu laden. Nur, solange es nicht geladen ist: Sonst lässt sich nicht sagen,
    wie viel vom belegten Speicher sein Gedächtnis ist (bis 0.25.0 geraten – es wuchs dadurch immer weiter)."""
    use = _usage()
    return _rechnen(backend, model, *use, measured) if use and not _loaded(backend, model) else None


def before_turn(backend, model: str, current: int) -> int:
    """Kurz vor einem Auftrag: Ist das Modell nicht (mehr) geladen, passend zum jetzt freien Speicher wählen.
    Rechnet nur, lädt nicht – und nimmt deshalb nie mehr, als schon mit vollem Tempo gelaufen ist."""
    if is_cloud_model(model) or _loaded(backend, model):
        return current
    want = estimate(backend, model)
    if want is None:
        return current
    gerechnet = want
    want = min(want, max(estimate(backend, model, measured=False) or 0, int(_record(backend, model).get("ok") or 0)))
    _log(f"{model} vor dem Auftrag nicht geladen: eingestellt {current}, gerechnet {gerechnet}, gesichert {want}, "
         f"{_belegt()}, Messwerte {_record(backend, model)}")
    if want == current:
        return current
    if want > current:
        return want if want - current >= SCHWELLE else current
    return max(want, min(current, default_ctx(model)), MIN_CTX)   # die Schätzung ist vorsichtig


def eingemessen(backend, model: str) -> bool:
    """Ist schon bekannt, welches Gedächtnis auf diesem Rechner mit vollem Tempo läuft (oder dass es nicht messbar ist)?"""
    return bool(_record(backend, model).get("ok")) or model in backend.__dict__.get("_fit_last", {})


def _probe(backend, model: str, used: float, total: float, ctx: int) -> int:
    """Einmaliger Versuch nach der ersten Messung: Der Rechenpuffer ist fest, steckt im Messwert aber je Token.

    Nach dem Messen mit kleinem Gedächtnis wirkt der Bedarf dadurch viel zu hoch. Gesehen 22.12.2026: 28.672 Token,
    obwohl vorher 65.536 mit vollem Tempo liefen. Angenommen wird höchstens die Hälfte des Mehrverbrauchs, bis 0,6 GB –
    ob es stimmt, entscheidet danach das gemessene Tempo."""
    rec, needs, size = _record(backend, model), model_needs(backend, model), float(_key(backend, model).rsplit("|", 1)[1])
    if not rec.get("need") or not needs or not size:
        return 0
    mehr = rec["need"] * ctx / GB
    puffer = min(0.6, mehr / 2)
    per_token = max((mehr - puffer) * GB / ctx, needs[0] / 16)
    return fitting(total - used - reserve(total, backend) - size / GB - puffer, min(per_token, needs[0]), needs[1])


def _platz(use) -> bool:
    return bool(use) and use[0] <= use[1] - 0.3          # randvoll: der Treiber lagert sonst unbemerkt aus


def _luft(backend, model: str, use: tuple[float, float]) -> bool:
    """Ist neben dem schon geladenen Modell noch genug frei, um es unverändert zu lassen?

    Gesehen 25.12.2026: Beim Einmessen waren 22,4 von 24 GB belegt, beim nächsten Start der App 23,2. Das Modell blieb
    trotzdem so geladen, und wenige Minuten später brach das Tempo von 93 auf 24 Token/s ein."""
    used, total = use
    return used <= total - 0.7 * reserve(total, backend) or used <= float(_record(backend, model).get("belegt") or 0) + 0.3


def _entladen(backend, model: str) -> None:
    backend.unload(model)
    for _ in range(20):
        if not _loaded(backend, model):
            break
        time.sleep(0.25)


def langsam(backend, model: str) -> bool:
    """Schreibt das geladene Modell gerade viel langsamer als beim Einmessen?"""
    live = backend.__dict__.get("_live") or {}
    return live.get("model") == model and bool(live.get("langsam"))


def beobachten(backend, model: str, ctx: int, tokens: int, ms: float) -> bool:
    """Tempo einer echten Antwort mit dem beim Einmessen vergleichen. True = gerade eben eingebrochen.

    Gesehen 25.12.2026 (RX 7900 XTX, muse-glimmer-1.5, 114.688 Token): eine Stunde lang 50 bis 105 Token/s, dann von
    einem Schritt zum nächsten nur noch 24, bei fast gleichem Füllstand. Ollama meldete weiter 100 % Grafikkarte."""
    ref = _record(backend, model).get("tps")
    if not ref or tokens < 40 or not ms:                 # sehr kurze Antworten sind zu ungenau
        return False
    live = backend.__dict__.get("_live") or {}
    if (live.get("model"), live.get("ctx")) != (model, ctx):
        live = backend.__dict__["_live"] = {"model": model, "ctx": ctx, "werte": [], "langsam": False}
    live["werte"] = [*live["werte"], tokens / ms * 1000][-EINBRUCH_AUFRUFE:]
    vorher = live["langsam"]
    live["langsam"] = len(live["werte"]) == EINBRUCH_AUFRUFE and max(live["werte"]) < EINBRUCH * ref
    return live["langsam"] and not vorher


def verkleinern(backend, model: str, ctx: int) -> int:
    """Nach einem Einbruch: Modell entladen und ein kleineres Gedächtnis wählen → neues Gedächtnis.

    Geladen wird es mit der nächsten Anfrage. Die App merkt sich, wie viel andere Programme dabei belegten (_grenze).
    Hat ein früheres Verkleinern nichts gebracht, liegt es nicht am Gedächtnis (z. B. rechnet ein Spiel mit): Dann
    bleibt die Größe bis zum nächsten Start der App, wie sie ist."""
    from . import hardware
    rec, live = _record(backend, model), backend.__dict__.get("_live") or {}
    tempo = max(live.get("werte") or [0])
    alt = backend.__dict__.setdefault("_verkleinert", {}).get(model)
    _log(f"{model} mit {ctx} eingebrochen: {[round(t, 1) for t in live.get('werte') or []]} statt "
         f"{rec.get('tps') or 0:.1f} Token/s, {_belegt()}, Ollama {hardware.ollama_usage(hardware.vram_je_prozess())}")
    if alt and alt.get("aus"):
        return ctx
    if alt and ctx <= alt["ctx"] and tempo < 1.5 * alt["tempo"]:
        alt["aus"] = True
        rec.pop("voll", None)
        _save(backend)
        _log(f"{model}: Verkleinern hat nichts gebracht, {ctx} bleibt")
        return ctx
    _entladen(backend, model)
    time.sleep(1)                                        # der Treiber gibt den Speicher etwas verzögert frei
    needs, use = model_needs(backend, model), _usage()
    base = min(default_ctx(model), needs[1] if needs else ctx)
    frei = estimate(backend, model)
    neu = min(ctx, max(base, min(int(ctx * KLEINER) // RASTER * RASTER, frei or ctx)))
    backend._verkleinert[model] = {"tempo": tempo, "ctx": neu}
    if neu < ctx:
        rec["voll"] = [use[0] if use else 0, neu, time.time()]
        _save(backend)
    backend.__dict__.setdefault("_fit_last", {})[model] = neu
    backend.__dict__.pop("_live", None)
    _log(f"{model} von {ctx} auf {neu} verkleinert, frei gerechnet {frei}, {_belegt()}")
    return neu


def _andere() -> float | None:
    """Grafikspeicher (GB), den alle Programme außer Ollama belegen, auch bei geladenem Modell; None = unbekannt."""
    from . import hardware
    use, ollama = _usage(), hardware.ollama_usage(hardware.vram_je_prozess())
    return max(0.0, use[0] - ollama["vram_gb"]) if use and ollama and ollama.get("vram_gb") else None


def passt_noch(backend, model: str, ctx: int, verlauf: int) -> bool:
    """Vor einem Auftrag, Modell geladen: Soll das Gedächtnis so bleiben? False = neu einmessen lohnt sich.

    Kleiner, sobald die Karte durch andere Programme fast voll ist. Größer nur bei deutlichem Gewinn und kurzem
    Verlauf (`verlauf` Token): Neu laden heißt, dass das Modell die ganze Unterhaltung neu liest (gemessen
    25.12.2026: 128 Sekunden für 80.000 Token). Darum bleibt es bei einem langen Verlauf auch, wenn nur wenig fehlt. Gesehen
    01.01.2027: 122.880 galt als zu groß, 114.688 als passend, nach dem Entladen kamen wieder 122.880 heraus, und das Modell
    las 67.000 Token neu. Bricht das Tempo wirklich ein, verkleinert es `verkleinern`."""
    use, andere = _usage(), _andere()
    want = _rechnen(backend, model, andere, use[1], True) if use and andere is not None else None
    if want is None or not eingemessen(backend, model):
        return True
    fehlt = SCHWELLE if verlauf <= KURZER_CHAT else max(SCHWELLE + RASTER, ctx // 8)
    if want <= ctx - fehlt and ctx > default_ctx(model) and not _luft(backend, model, use):
        _log(f"{model}: Karte fast voll, {ctx} zu groß, möglich {want}, andere Programme {andere:.1f} GB, {_belegt()}")
        return False
    versucht = backend.__dict__.setdefault("_gewachsen", {})
    if verlauf <= KURZER_CHAT and want >= ctx + max(SCHWELLE, ctx // 4) and andere < versucht.get(model, 2 ** 10) - 0.3:
        versucht[model] = andere                         # hat es nichts gebracht, erst bei noch mehr Platz wieder
        _log(f"{model}: wieder Platz für {want} statt {ctx}, andere Programme {andere:.1f} GB, {_belegt()}")
        return False
    return True


def bereit(backend, warten: float = 0) -> bool:
    """Antwortet Ollama (spätestens nach `warten` Sekunden)? Ohne Antwort lässt sich nichts messen.

    Gesehen 23.12.2026: App gleich nach dem Hochfahren geöffnet, Ollama noch nicht so weit. Es wurde nichts gemessen,
    trotzdem ersetzte die Standardgröße 24.576 die eingemessenen 45.056 Token und blieb dann stehen."""
    fragen, ende = getattr(backend, "erreichbar", None), time.monotonic() + warten
    while fragen and not fragen():
        if time.monotonic() >= ende:
            return False
        time.sleep(1)
    return True


def fit(backend, model: str, current: int, neu: bool = False) -> tuple[int, int | None]:
    """Modell mit dem größten Gedächtnis laden, das mit vollem Tempo läuft → (Gedächtnis, Anteil im Grafikspeicher).
    neu: auch dann neu laden, wenn das geladene Modell zu passen scheint.

    Ollamas Angabe „100 % Grafikkarte“ reicht nicht: Manche Rechenkerne legen Teile in den Arbeitsspeicher und melden
    trotzdem 100 %. Gesehen 22.12.2026 (RX 7900 XTX, muse-glimmer-1.5): 397.312 Token mit 10 statt rund 65 Token/s.
    Mehr als sicher gerechnet bleibt deshalb nur, wenn das gemessene Tempo hält."""
    if not bereit(backend):
        _log(f"{model}: Ollama antwortet nicht, {current} bleibt eingestellt")
        return current, None
    base = default_ctx(model)
    needs = model_needs(backend, model)
    if needs:
        base = min(base, needs[1])
    last = backend.__dict__.setdefault("_fit_last", {})
    neu = backend.__dict__.pop("_neu_rechnen", False) or neu
    ld = _loaded(backend, model)
    if ld and ld.get("context"):
        have, ok = int(ld["context"]), int(_record(backend, model).get("ok") or 0)
        if not neu and (last.get(model) == have or base <= have <= ok < have + SCHWELLE):
            use = _usage()
            if (use is None or _platz(use) and (have <= base or _luft(backend, model, use))) and gpu_share(backend, model) == 100:
                _log(f"{model} ist mit {have} schon passend geladen, {_belegt()}")
                return have, 100                         # schon passend geladen
        _entladen(backend, model)                        # erst ohne das Modell lässt sich ehrlich rechnen
    ctx, gpu = _fit_cold(backend, model, base)
    if gpu == 100:
        ctx, gpu = _vorgabe_einhalten(backend, model, ctx, base)
    _log(f"{model} eingestellt auf {ctx} (Grafikkarte {gpu} %), vorher {current}, Messwerte {_record(backend, model)}")
    if gpu is None:                                      # Laden nicht bestätigt: nichts daraus schließen
        return max(ctx, current), None
    last[model] = ctx
    use = _usage()
    if use and _record(backend, model).get("ok"):
        _record(backend, model)["belegt"] = use[0]       # Vergleichswert für _luft
        _save(backend)
    return ctx, gpu


def _vorgabe_einhalten(backend, model: str, ctx: int, base: int) -> tuple[int, int | None]:
    """Hat der Nutzer festgelegt, wie viel frei bleiben soll, zählt der gemessene Verbrauch nach dem Laden.

    Gerechnet wird mit dem Bedarf je Token; der feste Rechenpuffer steckt darin nur anteilig. Bei kleinerem Gedächtnis
    bliebe dadurch etwas weniger frei als gewünscht."""
    if not isinstance(getattr(backend, "vram_frei", None), (int, float)):      # keine eigene Vorgabe
        return ctx, 100
    gpu = 100
    for _ in range(3):
        use = _usage()
        fehlt = use[0] - (use[1] - reserve(use[1], backend)) if use else 0
        if fehlt <= 0.1 or ctx <= base:
            break
        needs = model_needs(backend, model)
        je_token = (_record(backend, model).get("need") or (needs[0] if needs else 0)) / 2      # eher zu weit als zu oft
        if not je_token:
            break
        ctx = max(base, int(ctx - fehlt * GB / je_token) // RASTER * RASTER)
        ctx, gpu = fit_context(backend, model, ctx)
        _log(f"{model} auf {ctx} verkleinert, damit {reserve(use[1], backend)} GB frei bleiben, {_belegt()}")
    return ctx, gpu


def _fit_cold(backend, model: str, base: int) -> tuple[int, int | None]:
    before = _usage()
    allein = not backend.ps()                            # nur messen, wenn vorher gar kein Modell geladen war
    want = _rechnen(backend, model, *before, True) if before else None
    if want is None:                                     # Verbrauch gerade nicht lesbar: was schon lief, gilt weiter
        return fit_context(backend, model, max(base, int(_record(backend, model).get("ok") or 0)))
    rec = _record(backend, model)
    careful = max(base, _rechnen(backend, model, *before, False) or 0)
    ok, ref = int(rec.get("ok") or 0), rec.get("tps")
    start = min(max(careful, want), max(careful, ok if ref else 0))
    _log(f"{model} wird eingemessen: {_belegt()}, allein {allein}, Bedarf laut Modell {needs_text(backend, model)}, "
         f"Datei {_key(backend, model).rsplit('|', 1)[1]} Bytes, vorsichtig {careful}, gerechnet {want}, Start {start}, "
         f"Messwerte {rec}")
    if start > careful:                                  # beruht auf früheren Messwerten: stimmen sie noch?
        backend.warmup(model, start)
        if (gpu_share(backend, model) or 100) < 100:
            rec.clear()
            start, ref, ok = careful, None, 0
    ctx, gpu = fit_context(backend, model, start)
    if gpu != 100:
        return ctx, gpu
    if not _platz(_usage()) and _usage() and ctx > base:
        for part in (0.85, 0.7):                         # erst ein Stück kleiner, nicht gleich auf die Standardgröße
            less = int(ctx * part) // RASTER * RASTER
            if less > base:
                backend.warmup(model, less)
                if gpu_share(backend, model) == 100 and _platz(_usage()):
                    return less, 100
        return fit_context(backend, model, base)
    tps = _tempo(backend, model, ctx)
    if ctx > careful and tps and tps < LANGSAM * ref:    # stimmt nicht mehr: sicher gerechneten Wert nehmen
        rec.clear()
        ref, ok = None, 0
        ctx, gpu = fit_context(backend, model, careful)
        tps = _tempo(backend, model, ctx)
    if gpu != 100 or not tps or not allein or not _platz(_usage()):
        return ctx, gpu
    if not (ref and ok > ctx):
        _measure(backend, model, before[0], _usage()[0], ctx)
        rec.update(ok=ctx, tps=tps)
    more = _rechnen(backend, model, *before, True) or 0  # jetzt mit gemessenem Verbrauch
    if rec.get("probe") != PROBE and ctx >= ok:          # einmal je Modell, auch mit älteren Messwerten
        rec["probe"], ref = PROBE, None
        rec.pop("zu_gross", None)                        # bis 0.26.1 hielt ein alter Fehlversuch das Gedächtnis klein
        more = max(more, _probe(backend, model, *before, ctx))
    _log(f"{model} mit {ctx} gemessen, möglich wären {more}")
    return _wachsen(backend, model, before[0], ctx, more, tps, bool(ref)), gpu


def _gesamt() -> tuple[float, float]:
    """(Verbrauch auf der Karte samt gemeinsamem Speicher, davon gemeinsamer Speicher) in GB."""
    from . import hardware
    u = hardware.gpu_usage() or {}
    geteilt = float(u.get("mem_shared_gb") or 0)
    return float(u.get("mem_used_gb") or 0) + geteilt, geteilt


def _wachsen(backend, model: str, leer: float, ctx: int, more: int, tps: float, bekannt: bool) -> int:
    """Von ctx aus größere Werte ausprobieren, solange das Tempo hält und nichts in den Arbeitsspeicher rutscht.

    Zwei Messungen zeigen den echten Bedarf je Token (der feste Puffer fällt beim Abziehen weg). Gesehen 22.12.2026:
    von 28.672 auf 45.056 Token nur 0,1 GB mehr – gerechnet war ein Vielfaches."""
    rec, needs, best, fehler = _record(backend, model), model_needs(backend, model), ctx, 0
    verbrauch, geteilt = _gesamt()
    zu_gross = rec["zu_gross"] if rec.get("zu_gross") and time.time() - rec.get("zeit", 0) < NEU_VERSUCHEN else None
    grenze = min(_grenze(backend, model, leer), (zu_gross or 2 ** 40) - RASTER)
    more = min(more, grenze)
    for _ in range(5):
        # Beim ersten Mal lohnt jedes Stück, danach nur noch ein deutlicher Gewinn das erneute Laden
        if more < best + (max(SCHWELLE, best // 4) if bekannt else SCHWELLE) or fehler >= 2:
            break
        backend.warmup(model, more)
        jetzt, jetzt_geteilt = _gesamt()
        passt = gpu_share(backend, model) == 100 and _platz(_usage()) and jetzt_geteilt - geteilt <= AUSGELAGERT
        neu = _tempo(backend, model, more) if passt else None
        if not neu or neu < LANGSAM * tps:
            _log(f"{model} mit {more} verworfen: Tempo {neu}, nötig {LANGSAM * tps:.1f}, "
                 f"Grafikkarte {gpu_share(backend, model)} %, {_belegt()}")
            rec.update(zu_gross=more, zeit=time.time())
            zu_gross, fehler = more, fehler + 1
            more = (best + more) // 2 // RASTER * RASTER
            continue
        used, total = _usage()
        _measure(backend, model, leer, used, more)
        rec.update(ok=more, tps=max(tps, neu))
        je_token = max((jetzt - verbrauch + 0.1) * GB / (more - best), needs[0] / 16)      # 0,1 GB Messgenauigkeit
        weiter = more + fitting(total - used - reserve(total, backend), je_token, needs[1])
        best, verbrauch, bekannt = more, jetzt, True
        more = min(weiter // RASTER * RASTER, best * 2, needs[1], grenze, (zu_gross or 2 ** 40) - RASTER)
        _log(f"{model} läuft mit {best}, Bedarf {je_token:.0f} Bytes je Token, als Nächstes möglich {more}")
    ld = _loaded(backend, model)
    if ld and int(ld.get("context") or best) != best:
        backend.warmup(model, best)
    _save(backend)
    return best
