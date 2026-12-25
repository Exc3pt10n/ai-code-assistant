"""Geschwindigkeitstest: Wo geht beim Lesen die Zeit verloren?

Der Test schickt denselben Text (ca. 3.000 Token Code) mehrmals an Ollama. Er beginnt mit der
einfachsten Anfrage und baut sie Schritt für Schritt so um, wie AI Code Assistant sie wirklich schickt.
Wird ein Schritt deutlich langsamer als der erste, ist die Bremse gefunden.

Jeder Schritt bekommt am Anfang eine neue Zufallsmarke, damit Ollama nichts aus dem
Zwischenspeicher nimmt und wirklich alles neu lesen muss.
"""
from __future__ import annotations

import json
import secrets
import time

from . import sprache
from .backends import BackendError
from .config import data_dir

CODE = "def f(x):\n    return x * 2\n" * 300   # ≈ 3.000 Token, wie im Handtest


def _rates(r: dict) -> dict:
    pc, pd = r.get("prompt_eval_count") or 0, (r.get("prompt_eval_duration") or 0) / 1e9
    ec, ed = r.get("eval_count") or 0, (r.get("eval_duration") or 0) / 1e9
    return {"in": pc, "lesen_tps": round(pc / pd) if pd else None,
            "schreiben_tps": round(ec / ed, 1) if ed else None,
            "laden_s": round((r.get("load_duration") or 0) / 1e9, 1),
            "gesamt_s": round(r.get("_wall_ms", 0) / 1000, 1)}


def run(backend, model: str, num_ctx: int, system: str | None, tools: list | None,
        on_step=lambda d: None) -> dict:
    if backend.name != "ollama":
        raise BackendError(sprache.t("Der Geschwindigkeitstest geht nur mit Ollama."))
    opts = {"num_ctx": int(num_ctx), "num_predict": 32, "temperature": 0.2}

    def user():
        return f"[{secrets.token_hex(6)}] Was macht dieser Code?\n{CODE}"

    def chat(msgs, with_tools=False, stream=False, extra=None):
        p = {"model": model, "messages": msgs, "stream": stream, "keep_alive": "30m",
             "options": {**opts, **(extra or {})}}
        if with_tools and tools:
            p["tools"] = tools
        return backend.raw("/api/chat", p)

    sys_msg = [{"role": "system", "content": system}] if system else []
    steps = [
        (sprache.t("Ollama direkt, ohne Zusätze"),
         lambda: backend.raw("/api/generate", {"model": model, "prompt": user(), "stream": False,
                                               "keep_alive": "30m", "options": opts})),
        (sprache.t("Chat-Anfrage"), lambda: chat([{"role": "user", "content": user()}])),
        (sprache.t("+ Anweisungen ans Modell"), lambda: chat(sys_msg + [{"role": "user", "content": user()}])),
        (sprache.t("+ Werkzeugliste"), lambda: chat(sys_msg + [{"role": "user", "content": user()}], True)),
        (sprache.t("+ Streaming (genau wie im Chat)"),
         lambda: chat(sys_msg + [{"role": "user", "content": user()}], True, True)),
    ]
    # Vorher einmal mit der richtigen Größe laden – das Laden soll nicht mitgemessen werden.
    backend.warmup(model, num_ctx)
    out = []
    for label, fn in steps:
        on_step({"label": label, "running": True})
        try:
            r = _rates(fn())
        except BackendError as e:
            r = {"fehler": str(e)[:300]}
        r["label"] = label
        out.append(r)
        on_step(r)
    gpu = next((m for m in backend.ps() if m["name"] == model or (m["name"] or "").startswith(model)), None)
    result = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "modell": model, "num_ctx": int(num_ctx),
              "werkzeuge": bool(tools), "schritte": out,
              "gpu_prozent": gpu["gpu_percent"] if gpu else None,
              "modell_gb": round(gpu["size"] / 1e9, 1) if gpu and gpu.get("size") else None}
    result["urteil"] = verdict(result)
    try:
        with open(data_dir() / "geschwindigkeit.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return result


def verdict(res: dict) -> str:
    st = [s for s in res["schritte"] if s.get("lesen_tps")]
    if not st:
        return sprache.t("Keine Messwerte erhalten. Läuft Ollama und ist das Modell geladen?")
    if res.get("gpu_prozent") is not None and res["gpu_prozent"] < 100:
        return (sprache.t("Das Modell liegt nur zu {0} % im Grafikspeicher. Der Rest läuft auf dem Prozessor und "
                  "bremst stark. Abhilfe: in ⚙ die Kontextgröße verkleinern oder ein kleineres Modell nehmen.", res['gpu_prozent']))
    base = st[0]["lesen_tps"]
    if base < 400:
        return (sprache.t("Schon die einfachste Anfrage liest nur {0} Token/s. Das liegt am Modell, an Ollama oder am Rechner, "
                  "nicht an AI Code Assistant. Ein Laptop liest am Netzteil und im Energiemodus „Beste Leistung“ oft schneller.", base))
    for s in st[1:]:
        if s["lesen_tps"] < base * 0.5:
            return (sprache.t("Bremse gefunden: Ab „{0}“ sinkt das Lesen von {1} auf {2} Token/s.", s['label'], base, s['lesen_tps']))
    return (sprache.t("Lesen überall schnell (um {0} Token/s). Die Anfragen von AI Code Assistant sind nicht die "
              "Bremse. Dauert ein Auftrag trotzdem lange, steht unter „Diese Sitzung“, wofür die Zeit gebraucht wurde.", base))
