"""Was hat eine Unterhaltung in der Ollama-Cloud gekostet?

Ollama nennt je Anfrage nur Token, keine Dollar. Aus dem Guthaben vorher und nachher ließe es sich nicht ablesen: Dort
zählt auch mit, was andere Geräte und Programme verbrauchen. Deshalb wird gerechnet: Token mal Preis je Modell. Das
Ergebnis ist eine Schätzung und muss in der Oberfläche auch so heißen.

Die Summen stehen als einfache Zahlen in Agent.session_stats und werden mit der Unterhaltung gespeichert:
  kosten_usd      geschätzte Kosten
  cloud_rufe      Anfragen an Cloud-Modelle; cloud_ein / cloud_cache / cloud_aus: gelesene Token, davon aus Ollamas
                  Zwischenspeicher, geschriebene Token
  ohne_preis      Anfragen an Modelle, die nicht in der Preisliste stehen (die Summe ist dann zu niedrig)
  ohne_cache      Anfragen, bei denen Ollama den Zwischenspeicher nicht gemeldet hat (die Summe ist dann zu hoch)
  kosten_teil     1: Die Unterhaltung ist älter als diese Zählung, der Anfang fehlt
"""
from __future__ import annotations

import datetime

# USD je Million Token: (Eingabe, Eingabe aus dem Zwischenspeicher, Ausgabe). Abgeschrieben von
# https://ollama.com/pricing, Stand unten. Eine Schnittstelle für die Preise gibt es nicht.
STAND = "2026-12-27"
PREISE = {
    "beam": (0.125, 0.015, 0.40),
    "deepseek-v4.1-flash": (0.30, 0.006, 1.20),
    "deepseek-v4-pro": (1.32, 0.044, 3.96),
    "ergo": (1.10, 0.033, 3.30),
    "gemma4": (0.14, 0.05, 0.40),
    "glm-5.4": (1.40, 0.26, 4.40),
    "glm-5.3": (1.40, 0.26, 4.40),
    "glm-5.3-flash": (0.15, 0.03, 0.50),
    "glm-5.2": (1.40, 0.26, 4.40),
    "gpt-oss:120b": (0.15, 0.014, 0.60),
    "gpt-oss:20b": (0.07, 0.035, 0.30),
    "hy4": (0.834, 0.042, 2.501),
    "inkling-2-small": (0.30, 0.03, 1.00),
    "kimi-k3.1-pro": (2.00, 0.20, 10.00),
    "kimi-k3": (3.00, 0.30, 15.00),
    "kimi-k2.7-code": (0.95, 0.19, 4.00),
    "kimi-k2.6": (0.95, 0.16, 4.00),
    "mimo-v2.6-flash": (0.14, 0.0028, 0.28),
    "mimo-v2.6-pro": (0.435, 0.0036, 0.87),
    "minimax-m3.1-flash": (0.15, 0.015, 0.60),
    "minimax-m3": (0.60, 0.12, 2.40),
    "mistral-large-4": (0.70, 0.07, 2.10),
    "muse-spark-open": (1.25, 0.15, 4.25),
    "nemotron-3.5-super": (0.19, 0.025, 0.63),
    "nemotron-3-super": (0.015, 0.015, 0.60),
    "nemotron-3-ultra": (0.10, 0.10, 3.00),
}
# Außerhalb der Hauptzeit (werktags 12 bis 18 Uhr UTC) zum halben Preis
NEBENZEIT_HALB = {"deepseek-v4.1-flash", "deepseek-v4-pro"}

FELDER = ("kosten_usd", "cloud_rufe", "cloud_ein", "cloud_cache", "cloud_aus", "ohne_preis", "ohne_cache", "kosten_teil")


def leer() -> dict:
    return {k: 0 for k in FELDER}


def auszug(stats: dict) -> dict:
    return {k: stats.get(k, 0) for k in FELDER}


def fortsetzen(stats: dict, gespeichert: dict) -> None:
    """Gespeicherte Unterhaltung geöffnet: Stammt sie aus der Zeit vor der Zählung, fehlt ihr Anfang."""
    if gespeichert.get("turns") and "kosten_usd" not in gespeichert:
        stats["kosten_teil"] = 1


def _name(model: str) -> str | None:
    """„kimi-k2.6:cloud“ → „kimi-k2.6“, „gpt-oss:120b-cloud“ → „gpt-oss:120b“; None: steht nicht in der Preisliste."""
    n = model.strip().lower().removesuffix(":cloud").removesuffix("-cloud")
    return next((x for x in (n, n.split(":", 1)[0]) if x in PREISE), None)


def preis(model: str, wann: datetime.datetime | None = None) -> tuple[float, float, float] | None:
    n = _name(model)
    if n is None:
        return None
    wann = wann or datetime.datetime.now(datetime.timezone.utc)
    halb = n in NEBENZEIT_HALB and not (wann.weekday() < 5 and 12 <= wann.hour < 18)
    ein, cache, aus = PREISE[n]
    return (ein / 2, cache / 2, aus / 2) if halb else (ein, cache, aus)


def buchen(stats: dict, model: str, ein: int, cache: int | None, aus: int, wann: datetime.datetime | None = None) -> None:
    """Eine Anfrage dazuzählen. cache None: Ollama hat dazu nichts gemeldet, dann gilt der volle Preis."""
    p, gemerkt = preis(model, wann), min(max(cache or 0, 0), ein)
    stats["cloud_rufe"] += 1
    stats["cloud_ein"] += ein
    stats["cloud_cache"] += gemerkt
    stats["cloud_aus"] += aus
    if cache is None:
        stats["ohne_cache"] += 1
    if p is None:
        stats["ohne_preis"] += 1
    else:
        stats["kosten_usd"] += ((ein - gemerkt) * p[0] + gemerkt * p[1] + aus * p[2]) / 1e6
