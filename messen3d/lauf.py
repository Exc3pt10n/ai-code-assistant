"""Kleiner Versuch: baut ein lokales Modell (Ollama) messbare 3D-Teile? Werkzeuge: Sculta (aus npm, abgeschottet) und OpenSCAD zum Vergleich."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pruefen import AUFGABEN, masse, pruefen  # noqa: E402

VERSUCHE = 4


def sculta(quelle, ordner):
    (ordner / "t.sculta").write_text(quelle, encoding="utf-8")
    befehl = shlex.split(os.environ["SCULTA"].replace("ORDNER", str(ordner)))
    ziel = os.environ.get("SCULTA_ORDNER") or str(ordner)
    r = subprocess.run(befehl + ["eval", "--strict", "--out", f"{ziel}/t.stl", f"{ziel}/t.sculta"], capture_output=True, text=True, timeout=120)
    return (r.stdout + r.stderr).strip()[:1500]


def openscad(quelle, ordner):
    (ordner / "t.scad").write_text(quelle, encoding="utf-8")
    r = subprocess.run(["openscad", "-o", str(ordner / "t.stl"), str(ordner / "t.scad")], capture_output=True, text=True, timeout=120)
    aus = "\n".join(z for z in r.stderr.splitlines() if re.search("ERROR|WARNING|Current top level|not a", z))[:1200]
    if (ordner / "t.stl").exists():
        d, _ = masse(ordner / "t.stl")
        aus += f"\nOK size={d['groesse']} vol={d['volumen']} watertight={d['geschlossen']}"
    return aus.strip()


BEISPIEL = {
    "sculta": 'units("mm")\n_loch = cyl(3, 20)\nteil = box(30, 20, 10, z0=0)\n  | cut(_loch, at=[(-8, 0, 5), (8, 0, 5)])\n  | add(cyl(4, 6, z0=9))',
    "openscad": "$fn = 64;\ndifference() {\n  union() {\n    translate([-15, -10, 0]) cube([30, 20, 10]);\n    translate([0, 0, 9]) cylinder(r=4, h=6);\n  }\n"
                "  for (x = [-8, 8]) translate([x, 0, -1]) cylinder(r=3, h=12);\n}",
}


def system(werkzeug):
    name = {"sculta": "Sculta-Pipe", "openscad": "OpenSCAD"}[werkzeug]
    t = f"Du baust 3D-Teile für den 3D-Druck, indem du ein Skript in der Sprache {name} schreibst. Alle Maße sind Millimeter. Das Ergebnis ist genau ein Körper.\n"
    if werkzeug == "sculta":
        t += "\nKurzreferenz der Sprache:\n" + os.environ["SCULTA_SPEC"] + "\n\nbox, cyl und andere Grundkörper liegen mit ihrer Mitte im Ursprung, außer at= oder z0= ist angegeben.\n"
    return t + f"\nBeispiel:\n```\n{BEISPIEL[werkzeug]}\n```\n\nAntworte mit genau einem vollständigen Skript in einem ```-Block, sonst nur mit einem kurzen Satz."


def fragen(modell, verlauf, denken, seed):
    daten = json.dumps({"model": modell, "messages": verlauf, "stream": False, "think": denken,
                        "options": {"num_ctx": 16384, "num_predict": 7000 if denken else 2500, "temperature": 0.3, "seed": seed}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=daten, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3000) as r:
        d = json.load(r)
    return d["message"].get("content") or "", d.get("eval_count", 0)


def teil(modell, werkzeug, aufgabe, denken, seed):
    start, verlauf, versuche, token = time.monotonic(), [], [], 0
    verlauf = [{"role": "system", "content": system(werkzeug)}, {"role": "user", "content": AUFGABEN[aufgabe][1]}]
    bau, letzte, fertig = {"sculta": sculta, "openscad": openscad}[werkzeug], None, False
    for _ in range(VERSUCHE):
        text, n = fragen(modell, verlauf, denken, seed)
        token += n
        verlauf.append({"role": "assistant", "content": text})
        bloecke = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
        if not bloecke:
            if "FERTIG" in text and letzte and letzte["gebaut"]:
                fertig = True
                break
            verlauf.append({"role": "user", "content": "Es fehlt ein Skript in einem ```-Block."})
            versuche.append({"gebaut": False, "ok": False, "aus": "kein Skript", "skript": text[:600]})
            continue
        with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as o:
            os.chmod(o, 0o777)
            try:
                aus = bau(bloecke[-1], Path(o))
            except subprocess.TimeoutExpired:
                aus = "Zeit abgelaufen"
            stl = Path(o) / "t.stl"
            letzte = {"gebaut": stl.exists(), "ok": False, "aus": aus, "skript": bloecke[-1]}
            if stl.exists():
                letzte["pruefung"] = pruefen(stl, aufgabe)
                letzte["ok"] = letzte["pruefung"]["ok"]
        versuche.append(letzte)
        verlauf.append({"role": "user", "content": f"Ausgabe des Werkzeugs:\n{aus}\n\n" + (
            "Vergleiche Größe und Aufbau mit der Aufgabe. Stimmt alles, antworte nur mit FERTIG. Sonst schreibe das vollständige, verbesserte Skript."
            if letzte["gebaut"] else "Das Skript lief nicht. Schreibe das vollständige, verbesserte Skript.")})
    gebaut = [v for v in versuche if v["gebaut"]]
    return {"modell": modell, "werkzeug": werkzeug, "aufgabe": aufgabe, "denken": denken, "seed": seed, "ok": bool(gebaut and gebaut[-1]["ok"]),
            "erster_ok": bool(versuche and versuche[0]["ok"]), "je_ok": any(v["ok"] for v in versuche), "fertig": fertig, "token": token,
            "sekunden": round(time.monotonic() - start), "versuche": versuche}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modell", required=True)
    ap.add_argument("--werkzeug", required=True)
    ap.add_argument("--denken", nargs="?", const=True, default=False, help="ohne Wert an, sonst Stufe wie low")
    ap.add_argument("--laeufe", type=int, default=3)
    ap.add_argument("--ab", type=int, default=1)
    ap.add_argument("--schluss", type=float, default=200, help="nach so vielen Minuten kein neues Teil")
    a = ap.parse_args()
    ende, alle = time.monotonic() + a.schluss * 60, []
    for seed in range(a.ab, a.ab + a.laeufe):
        for aufgabe in AUFGABEN:
            if time.monotonic() > ende:
                print("AUSGELASSEN", aufgabe, seed, flush=True)
                continue
            try:
                e = teil(a.modell, a.werkzeug, aufgabe, a.denken, seed)
            except Exception as f:  # noqa: BLE001 - ein Teil darf den Lauf nicht beenden
                print("FEHLER", aufgabe, seed, repr(f), flush=True)
                continue
            alle.append(e)
            print("ERGEBNIS " + json.dumps(e, ensure_ascii=False), flush=True)
    print(f"SUMME {a.modell} {a.werkzeug} denken={a.denken}: {sum(e['ok'] for e in alle)} von {len(alle)}", flush=True)


if __name__ == "__main__":
    main()
