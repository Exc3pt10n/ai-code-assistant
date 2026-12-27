"""Modellvergleich ohne Oberfläche, für Rechner ohne Grafikkarte (.github/workflows/modelltest.yml).

Dieselben Aufgaben und Prüfungen wie in der App (kern/compare.py), nur mit mehr Zeit je Aufgabe. Ergebnis: ergebnis.json und
die Verläufe im Ordner KERN_HOME/modellvergleich."""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kern import backends, compare, nachschlagen, werkzeuge  # noqa: E402
from kern.backends import make_backend  # noqa: E402
from kern.config import Settings, data_dir  # noqa: E402


def tempo(modell: str) -> dict:
    """Lesen und Schreiben in Token je Sekunde, gemessen von Ollama."""
    text = "\n".join(f"def f{i}(a, b):\n    return a * {i} + b  # Zeile {i}" for i in range(180))
    daten = json.dumps({"model": modell, "prompt": text + "\n\nBeschreibe den Code ausführlich.", "stream": False,
                        "options": {"num_ctx": 8192, "num_predict": 120}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=daten, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1200) as r:
        d = json.load(r)
    return {"lesen_token": d.get("prompt_eval_count"), "lesen_je_s": round(d["prompt_eval_count"] / d["prompt_eval_duration"] * 1e9, 1),
            "schreiben_je_s": round(d["eval_count"] / d["eval_duration"] * 1e9, 1), "laden_s": round(d["load_duration"] / 1e9, 1)}


def langsam() -> None:
    """Ohne Grafikkarte liest Ollama am ersten Prompt länger als die 600 s, die die App höchstens wartet."""
    backends._post_stream.__defaults__ = (3600,)


def zeigen(ordner: Path, zeichen: int = 1500) -> None:
    """Die Verläufe lesbar ins Protokoll."""
    for f in sorted(ordner.glob("*/*_verlauf.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        print(f"##[group]Verlauf {f.name}\nHinweise: {json.dumps(d.get('hinweise'), ensure_ascii=False)}")
        for m in d.get("verlauf") or []:
            if m.get("role") == "system":
                continue
            print(f"[{m.get('role')}] {str(m.get('content') or '')[:zeichen]}")
            for c in m.get("tool_calls") or []:
                print("  -> " + json.dumps(c.get("function", c), ensure_ascii=False)[:zeichen])
        print("##[endgroup]", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modell", required=True)
    ap.add_argument("--umfang", required=True)
    ap.add_argument("--nur", default="")
    ap.add_argument("--laeufe", type=int, default=1)
    ap.add_argument("--zeit", type=float, default=2400, help="Sekunden je Aufgabe")
    ap.add_argument("--ctx", type=int, default=16384)
    ap.add_argument("--laden", default="", help="Nachschlagewerke, durch Komma getrennt")
    ap.add_argument("--schluss", type=float, default=300, help="nach so vielen Minuten keine neue Aufgabe mehr")
    ap.add_argument("--wolke", action="store_true", help="das lokale Modell als Cloud-Modell ausgeben (messen/wolke.py)")
    a = ap.parse_args()
    langsam()
    print("Tempo", tempo(a.modell), flush=True)
    werkzeuge.activate()
    if a.laden:
        print(nachschlagen.laden(a.laden.split(",")), flush=True)
    st = Settings()
    # default_ctx() kennt nur wenige Modelle: feste Größe, damit alle Läufe dieselbe haben
    compare.default_ctx = lambda _m: a.ctx
    st.values.update(model=a.modell, num_ctx=a.ctx, ctx_auto=True)
    if a.wolke:
        import wolke
        a.modell += "-cloud"
        st.values.update(model=a.modell, ollama_url=wolke.start())
    ende = time.monotonic() + a.schluss * 60

    def melde(e):
        if e.get("phase") == "schritt":
            print("   ", e.get("steps"), e.get("calls"), str(e.get("label") or "")[:150], flush=True)
        elif e.get("phase") == "aufgabe_fertig":
            print("ERGEBNIS", "ok" if e.get("ok") else "übersprungen" if e.get("skipped") else "nein", e.get("id"), e.get("seconds"), "s", e.get("detail"), flush=True)
        else:
            print(json.dumps(e, ensure_ascii=False, default=str)[:400], flush=True)
    res = compare.run(make_backend(st), st, [a.modell], melde, lambda: time.monotonic() > ende, a.zeit, False, a.laeufe, a.umfang,
                      only=[x for x in a.nur.split(",") if x] or None, cloud_ctx=compare.VOLL if a.wolke else None)
    if a.wolke:
        print("Verlangtes Gedächtnis:", wolke.gesehen)
    zeigen(data_dir() / "modellvergleich")
    (data_dir() / "ergebnis.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)
