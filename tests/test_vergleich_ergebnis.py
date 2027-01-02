"""Ergebnis des Modellvergleichs: abgebrochene Läufe, Zeitlimit, vorsichtige Aussage und der Text zum Teilen."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from kern import compare
from test_core import CompareBackend, settings

UI = Path(compare.__file__).parent / "ui"


@pytest.fixture(autouse=True)
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(compare, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(compare, "_measured_cache", None)
    return tmp_path


def _modell(name, geloest, versuche=6, **mehr):
    tasks = [{"id": f"t{i}", "task": f"Geheimer Titel {i}", "sprache": "Python", "ok": i < geloest, "seconds": 10.0 + i, "run": 1,
              "detail": r"C:\Users\ich\geheim.py"} for i in range(versuche)]
    return {"model": name, "solved": geloest, "attempts": versuche, "repeats": 1, "tasks": tasks, "num_ctx": 24576, "gpu_percent": 100,
            "tps": 75.5, **mehr}


def _stand(*modelle, **mehr):
    return {"results": list(modelle), "suite": "schwer", "stopped": False, "version": "0.30.5", "karte": "RX 7900 XTX", "zeitlimit": 420, **mehr}


def test_cancelled_task_is_not_a_failure_of_the_model(tmp_path):
    be = CompareBackend()
    chat, stopp = be.chat, []

    def abbrechen(*a, **k):
        stopp.append(1)                                  # der Nutzer bricht während der ersten Aufgabe ab
        return chat(*a, **k)
    be.chat = abbrechen
    r = compare.run(be, settings(tmp_path), ["schlecht"], lambda e: None, lambda: bool(stopp), task_timeout=60)[0]
    assert [t.get("skipped") for t in r["tasks"]] == [True] and r["attempts"] == 0 and compare.failed_ids(r) == []
    assert compare.last_result()["stopped"] is True      # auch nach einem Neustart
    assert compare.measured() == {}


def test_cancelled_run_is_no_reference():
    def lauf(**mehr):
        return {"zeit": "2026-12-22 10:00:00", "umfang": "schwer", "ergebnisse": [_modell("m", 1)], **mehr}
    neu = _modell("m", 3)
    assert compare.previous([lauf()], neu, "schwer")["solved"] == 1
    assert compare.previous([lauf(abgebrochen=True)], neu, "schwer") is None
    assert compare.previous([lauf()], _modell("m", 3, 12), "schwer") is None      # „+2 gelöst“ wären nur mehr Versuche


def test_run_stores_what_others_need_to_judge_it(tmp_path):
    compare.run(CompareBackend(), settings(tmp_path), ["gut"], lambda e: None, lambda: False, task_timeout=60, karte="RX 7900 XTX")
    e = json.loads((tmp_path / "modellvergleich.jsonl").read_text(encoding="utf-8"))
    assert e["karte"] == "RX 7900 XTX" and e["zeitlimit"] == 60 and "abgebrochen" not in e
    last = compare.last_result()
    assert last["karte"] == "RX 7900 XTX" and last["version"] and not last["stopped"]


def test_statement_is_careful():
    assert "deutlich mehr" in compare.fazit(_stand(_modell("a", 6), _modell("b", 0)))
    assert "Kein klarer Sieger" in compare.fazit(_stand(_modell("a", 4), _modell("b", 3)))
    assert compare.fazit(_stand(_modell("a", 6))) == ""
    assert "geraten" in compare.fazit(_stand(_modell("a", 6), _modell("b", 0, 3)))
    assert "geraten" in compare.fazit(_stand(_modell("a", 6), _modell("b", 0), stopped=True))
    assert "mindestens 5" in compare.fazit(_stand(_modell("a", 3, 3), _modell("b", 0, 3)))


def test_shared_text_has_conditions_but_nothing_private():
    a, b = _modell("a", 2), _modell("b:cloud", 6)
    a["tasks"][5]["detail"] = "Zeitlimit (420 s) überschritten – Stand bis dahin: OK"      # so stand es bis 0.30.4 da
    text = compare.teilen(_stand(a, b))
    assert "0.30.5" in text and "RX 7900 XTX" in text and "7 Minuten" in text and compare.PROJEKTSEITE in text
    zeilen = [z for z in text.splitlines() if z.startswith("| ")][1:]
    assert zeilen == ["| b:cloud | 6 / 6 | 0 | 12 s | 75,5 | 24.576 | Cloud |", "| a | 2 / 6 | 1 | 12 s | 75,5 | 24.576 | 100 % |"]
    assert "geheim" not in text.lower()
    a["tasks"][0]["sprache"] = "Firmensprache"
    assert "Firmensprache" not in compare.teilen(_stand(a, suite="eigene"))


def test_no_general_text_for_project_or_crosscheck():
    assert compare.teilen(_stand(_modell("a", 2), suite="projekt")) == ""
    assert compare.teilen(_stand(_modell("a", 2), gegenprobe={"von": "x"})) == ""
    assert compare.anzeige(None) is None and compare.anzeige({"results": []}) == {"results": []}
    alt = {"results": [{"model": "m", "solved": 1, "tasks": [{"task": "x", "ok": True}]}]}      # vor 0.2: ohne attempts
    assert compare.anzeige(alt)["teilen"] == ""


def test_models_window_uses_keys_not_translated_text():
    """measureLine griff auf T("schwer") zu: Auf Englisch fehlten die Ergebnisse der schweren Aufgaben."""
    zeile = re.search(r"function measureLine.*?\n}", (UI / "app.js").read_text(encoding="utf-8"), re.S)[0]
    assert "T(" not in zeile


def test_recommendations_are_consistent_and_translated(monkeypatch):
    from kern import config, sprache
    katalog = {c["name"]: c for c in config.CATALOG}
    gross = config.PROFILES[0]
    assert max(config.CATALOG, key=lambda c: c["tier"])["name"] == gross["model"]      # Ersteinrichtung und Fenster „Modelle“ gleich
    assert gross["num_ctx"] == config.default_ctx(gross["model"])
    assert all(c["messung"]["quelle"] == "gemessen" for c in config.CATALOG if "messung" in c)
    texte = [x for c in config.CATALOG for x in (c["hint"], *(c.get("messung", {}).get(k) for k in ("text", "detail"))) if x]
    texte += [p["text"] for p in config.PROFILES]
    fehlt = [t for t in texte if t not in sprache._texte()]
    assert not fehlt


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_recommended_models_for_every_card_size(monkeypatch):
    """Installierte Modelle fielen aus „Empfohlen für deinen PC“ heraus; bei 24 GB blieb das ungemessene gemma4:26b-a4b übrig."""
    from kern import config, hardware
    js = (UI / "app.js").read_text(encoding="utf-8")
    teile = [re.search(rf"^function {f}\(.*?\n}}", js, re.S | re.M)[0] for f in ("isCloudModel", "modelMem", "recommendedModels")]

    def empfohlen(mem):
        stand = {"catalog": config.CATALOG, "hardware": {"model_mem": mem}, "models": [{"name": c["name"]} for c in config.CATALOG]}
        code = "\n".join([f"const S = {json.dumps(stand)};", *teile, "console.log(JSON.stringify(recommendedModels().map((c) => c.name)));"])
        return json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", check=True).stdout)

    gross, mittel, klein = ["muse-glimmer-1.5:latest", "qwen3.8:latest"], ["gemma4:26b-a4b", "qwen3.5:9b"], ["qwen3.5:9b"]
    monkeypatch.setattr(hardware, "ram_gb", lambda: 32.0)
    for gb, erwartet in ((48.0, gross), (24.0, gross), (22.0, gross), (20.0, mittel), (16.0, mittel), (15.9, mittel), (12.0, klein), (8.0, klein),
                         (7.0, klein), (6.9, ["qwen2.5-coder:3b"]), (6.0, ["qwen2.5-coder:3b"]), (4.0, ["qwen2.5-coder:3b"]),
                         (3.9, ["qwen2.5-coder:1.5b"]), (2.0, ["qwen2.5-coder:1.5b"])):
        assert empfohlen({"kind": "vram", "gb": gb}) == empfohlen({"kind": "unified", "gb": gb}) == erwartet, gb
        monkeypatch.setattr(hardware, "gpu_info", lambda gb=gb: {"name": "Karte", "vram_gb": gb, "vendor": "nvidia"})
        profil = next(p for p in config.PROFILES if p["id"] == hardware.detect()["recommended_profile"])
        assert profil["model"] == erwartet[0], gb                  # Ersteinrichtung empfiehlt dasselbe
    groesse = {c["name"]: c["gb"] for c in config.CATALOG}
    # Ohne Grafikkarte empfahl die Einrichtung qwen2.5-coder:1.5b, das Fenster „Modelle“ qwen3:8b
    monkeypatch.setattr(hardware, "gpu_info", lambda: None)
    for ram, erwartet in ((64.0, "qwen3.5:4b"), (16.0, "qwen3.5:4b"), (15.6, "qwen3.5:4b"), (12.0, "qwen3.5:4b"), (8.0, "qwen2.5-coder:1.5b"),
                          (3.0, "qwen2.5-coder:1.5b"), (None, "qwen2.5-coder:1.5b")):
        monkeypatch.setattr(hardware, "ram_gb", lambda ram=ram: ram)
        d = hardware.detect()
        profil = next(p for p in config.PROFILES if p["id"] == d["recommended_profile"])
        assert d["model_mem"]["kind"] == "ram" and [profil["model"]] == empfohlen(d["model_mem"]) == [erwartet], ram
        assert groesse[erwartet] == profil["size_gb"] <= d["model_mem"]["gb"] or ram == 3.0
    assert empfohlen(None) == klein                                           # Grafikspeicher unbekannt


# ---------------------------------------------------------------- Stufen und Programmiersprachen
def test_levels_offer_common_languages():
    info = {s["id"]: s for s in compare.suites_info()}
    stufen = [s for s in info.values() if s["gruppe"] == "stufe"]
    assert [s["kurz"] for s in stufen] == ["Leicht", "Mittel", "Schwer"] and all(s["hinweis"] and s["fuer"] for s in stufen)
    for s in stufen:
        assert {"Python", "JavaScript", "TypeScript", "Java", "C#", "Go", "PHP", "SQL"} <= set(s["sprachen"]), s["id"]
        assert len({t["id"] for t in s["tasks"]}) == s["anzahl"]
    assert {s["gruppe"] for s in info.values()} == {"stufe", "kurz", "code", "sap", "frueher"}


def test_default_languages_keep_old_results_comparable():
    for suite, n in (("sammlung", 13), ("schwer", 5), ("sehrschwer", 5)):
        grund = compare.tasks_for(suite)
        assert len(grund) == n and {t["sprache"] for t in grund} == set(compare.GRUNDSPRACHEN)
        assert compare.sprachwahl(suite, ["SQL", "JavaScript", "Python"]) is None
        assert {t["id"] for t in compare.tasks_for(suite, list(compare.GRUNDSPRACHEN))} == {t["id"] for t in grund}
    assert compare.sprachwahl("schwer", ["Go", "Quatsch", "Java"]) == ["Java", "Go"]
    assert compare.sprachwahl("standard", ["Go"]) is None
    with pytest.raises(ValueError):
        compare.sprachwahl("schwer", [])


def test_own_language_choice_is_measured_and_kept_apart(tmp_path, monkeypatch):
    from test_core import SammlungBackend, settings
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(compare, "_measured_cache", None)
    if compare.aufgaben.missing_runtime(next(t for t in compare.aufgaben.load("weitere") if t["id"] == "ts_woerter")):
        pytest.skip("node ab 22.18 fehlt")

    def lauf(**k):
        return compare.run(SammlungBackend(), settings(tmp_path), ["m"], lambda e: None, lambda: False, suite="sammlung", **k)[0]
    erst = lauf(sprachen=["TypeScript"])
    assert [t["id"] for t in erst["tasks"]] == ["ts_woerter"] and erst["solved"] == 1 and erst["prev"] is None
    assert compare.measured() == {} and compare.last_result()["sprachen"] == ["TypeScript"]
    assert lauf(sprachen=["TypeScript"])["prev"]["solved"] == 1
    assert compare.previous(compare.history(), erst, "sammlung") is None          # Grundsprachen: kein Vergleich mit TypeScript
    nur = lauf(only=["ts_woerter"])                                              # Gegenprobe findet Aufgaben in jeder Sprache
    assert [t["id"] for t in nur["tasks"]] == ["ts_woerter"]


def test_missing_tools_are_named(monkeypatch):
    monkeypatch.setattr(compare.aufgaben.shutil, "which", lambda name: None)
    compare._fehlende_sprachen.cache_clear()
    try:
        fehlt = compare.fehlende_sprachen()
    finally:
        compare._fehlende_sprachen.cache_clear()
    assert {"JavaScript", "TypeScript", "Java", "Go", "C#", "PHP"} <= set(fehlt) and not {"Python", "SQL"} & set(fehlt)
    assert "JDK" in fehlt["Java"]


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_recommended_level_fits_the_computer():
    js = (UI / "app.js").read_text(encoding="utf-8")
    teile = [re.search(rf"^function {f}\(.*?\n}}", js, re.S | re.M)[0] for f in ("isCloudModel", "modelMem", "cmpFit")]
    for modell, mem, soll in (("m", {"kind": "vram", "gb": 24}, "sehrschwer"), ("m", {"kind": "vram", "gb": 16}, "schwer"),
                              ("m", {"kind": "unified", "gb": 8}, "sammlung"), ("m", {"kind": "ram", "gb": 32}, "standard"),
                              ("m", None, "sammlung"), ("m:31b-cloud", {"kind": "ram", "gb": 8}, "sehrschwer")):
        stand = {"settings": {"model": modell}, "hardware": {"model_mem": mem}}
        code = "\n".join([f"const S = {json.dumps(stand)};", *teile, "console.log(cmpFit());"])
        assert subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip() == soll
