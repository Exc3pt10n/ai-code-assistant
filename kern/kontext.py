"""Gedächtnis (Kontextgröße) automatisch nach dem freien Grafikspeicher wählen.

Vor dem Laden wird gerechnet: freier Grafikspeicher minus Modelldatei minus Reserve, geteilt durch den Bedarf je
Token (aus den Angaben des Modells). Nach dem Laden wird gemessen und höchstens einmal nachgebessert. Ohne eigene
Grafikkarte oder ohne Messwerte bleibt alles wie bisher (Standardgröße, bei Bedarf verkleinert).
"""
from __future__ import annotations

from .backends import BackendError, _post_stream, fit_context, gpu_share, is_cloud_model
from .config import default_ctx

GB = 2**30
MAX_AUTO = 65536        # mehr bringt beim Programmieren wenig und macht das Lesen langsam
RASTER = 4096
MIN_CTX = 8192
SCHWELLE = 8192         # ein geladenes Modell nur für mindestens so viel mehr Gedächtnis neu laden


def reserve(total: float) -> float:
    """Frei zu lassender Grafikspeicher (GB): Rechenpuffer von Ollama und Luft für Windows und Browser."""
    return max(1.2, total * 0.06)


def model_needs(backend, model: str) -> tuple[int, int] | None:
    """(Bytes je Token Gedächtnis, größtes Gedächtnis des Modells) laut Ollama; None = unbekannt.

    Obergrenze: Manche Modelle (z. B. mit gleitendem Fenster) brauchen weniger – dann bleibt etwas frei."""
    cache = backend.__dict__.setdefault("_needs", {})
    if model in cache:
        return cache[model]
    import json
    try:
        resp = _post_stream(backend.url + "/api/show", {"model": model}, timeout=30)
        with resp:
            info = json.loads(resp.read().decode("utf-8")).get("model_info") or {}
        needs = needs_from_info(info)
    except (BackendError, OSError, ValueError, AttributeError):
        return None
    cache[model] = needs
    return needs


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
    return max(0, min(ctx, limit, MAX_AUTO))


def _usage() -> tuple[float, float] | None:
    """(belegt, gesamt) in GB auf der eigenen Grafikkarte."""
    from . import hardware
    u = hardware.gpu_usage() or {}
    used, total = u.get("mem_used_gb"), u.get("mem_total_gb")
    return (float(used), float(total)) if used is not None and total else None


def _loaded(backend, model: str) -> dict | None:
    names = {model, model + ":latest"}
    return next((m for m in backend.ps() if m.get("name") in names), None)


def estimate(backend, model: str) -> int | None:
    """Was gerade passt, ohne das Modell zu laden; None = nicht berechenbar."""
    needs, use = model_needs(backend, model), _usage()
    if not needs or not use:
        return None
    per_token, limit = needs
    used, total = use
    ld = _loaded(backend, model)
    if ld and ld.get("context"):             # belegt enthält Modell und jetziges Gedächtnis
        free = total - used - reserve(total) + per_token * int(ld["context"]) / GB
    else:
        sizes = backend._file_sizes()
        size = sizes.get(model) or sizes.get(model + ":latest")
        if not size:
            return None
        free = total - used - reserve(total) - size * 1.03 / GB
    return fitting(free, per_token, limit)


def before_turn(backend, model: str, current: int) -> int:
    """Kurz vor einem Auftrag: Ist das Modell nicht (mehr) geladen, passend zum jetzt freien Speicher wählen.
    Rechnet nur, lädt nicht."""
    if is_cloud_model(model) or _loaded(backend, model):
        return current
    want = estimate(backend, model)
    if want is None or want == current:
        return current
    if want > current:
        return want if want - current >= SCHWELLE else current
    return max(want, min(current, default_ctx(model)), MIN_CTX)   # die Schätzung ist vorsichtig


def fit(backend, model: str, current: int) -> tuple[int, int | None]:
    """Modell mit dem größten passenden Gedächtnis laden → (Gedächtnis, Anteil im Grafikspeicher)."""
    base = default_ctx(model)
    needs = model_needs(backend, model)
    if needs:
        base = min(base, needs[1])
    ld = _loaded(backend, model)
    want = estimate(backend, model)
    start = max(base, want or 0)
    if ld and ld.get("context"):
        have = int(ld["context"])
        # schon passend geladen: nicht für wenig Unterschied neu laden
        if have >= base and have - RASTER <= start < have + SCHWELLE:
            start = have
    ctx, gpu = fit_context(backend, model, start)
    if want is None or gpu != 100:
        return ctx, gpu
    use = _usage()
    if use and use[0] > use[1] - 0.3 and ctx > base:     # randvoll: Treiber lagert sonst unbemerkt aus
        return fit_context(backend, model, base)
    more = estimate(backend, model) or 0                 # jetzt mit gemessenem Verbrauch
    if more >= ctx + SCHWELLE:
        backend.warmup(model, more)
        gpu2, use = gpu_share(backend, model), _usage()
        if gpu2 == 100 and use and use[0] <= use[1] - 0.3:
            return more, gpu2
        backend.warmup(model, ctx)
    return ctx, gpu
