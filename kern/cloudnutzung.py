"""Wie viel vom Kontingent der Ollama-Cloud ist verbraucht?

Gefragt wird das Ollama, mit dem die App ohnehin spricht (GET /api/balance, ab Ollama 0.40.1). Es holt die Werte mit
der eigenen Anmeldung bei ollama.com; die App braucht keinen Schlüssel und sieht keine Zugangsdaten.
Beschreibung: https://docs.ollama.com/api/balance
"""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.error

from . import sprache
from .backends import _oeffnen

AB_VERSION = "0.40.1"
PAUSE = 60              # Sekunden; Ollama empfiehlt höchstens eine Abfrage je Minute (Grenze: 10, für alle Geräte zusammen)
HOECHSTENS = 100_000    # Bytes; die echte Antwort hat wenige Hundert

_lock = threading.Lock()
_merk: dict[str, tuple[float, dict]] = {}       # Adresse → (gültig bis, Ergebnis)


def _zahl(x) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError("keine Zahl")
    return float(x)


def _grenze(art: str, d: dict) -> dict:
    return {"art": art, "verbraucht": round(100 - min(100.0, max(0.0, _zahl(d["remaining_percent"]))), 1),
            "bis": str(d.get("resets_at") or "")}


def lesen(data: dict) -> dict:
    """Antwort von Ollama vereinheitlichen. Je nach Tarif gibt es Grenzen je Sitzung und Woche oder ein Guthaben."""
    drin, werte = data["included"], []
    gekauft = _zahl((data.get("purchased") or {}).get("balance_usd", 0))
    if "allowance_usd" in drin:
        rest, gesamt = _zahl(drin["balance_usd"]), _zahl(drin["allowance_usd"])
        if gesamt > 0:                           # sonst enthält der Tarif kein Guthaben, nur gekauftes zählt
            anteil = 100 * (1 - rest / gesamt)
            werte.append({"art": "guthaben", "verbraucht": round(min(100.0, max(0.0, anteil)), 1), "rest_usd": rest,
                          "gesamt_usd": gesamt, "bis": str((drin.get("period") or {}).get("until") or "")})
    else:
        werte = [_grenze("sitzung", drin["session"]), _grenze("woche", drin["weekly"])]
    return {"ok": True, "werte": werte, "gekauft_usd": gekauft}


def _fehler(e: urllib.error.HTTPError) -> str:
    if e.code == 404:
        return sprache.t("Dein Ollama kann die Nutzung noch nicht melden. Das geht ab Ollama {0}.", AB_VERSION)
    if e.code == 401:
        return sprache.t("Ollama ist nicht angemeldet. Melde dich im Ollama-Programm an oder führe `ollama signin` im Terminal aus.")
    if e.code == 429:
        return sprache.t("Die Nutzung wurde gerade zu oft abgefragt. Versuch es in einer Minute noch einmal.")
    try:
        grund = str(json.loads(e.read(HOECHSTENS).decode("utf-8", "replace"))["error"])[:200]
    except (OSError, ValueError, KeyError, TypeError):
        grund = f"HTTP {e.code}"
    return sprache.t("Ollama konnte die Nutzung nicht abrufen: {0}", grund)


def holen(url: str) -> dict:
    """{"ok": True, "werte": […], "gekauft_usd": …} oder {"ok": False, "error": …}; höchstens eine Abfrage je Minute."""
    url = url.rstrip("/")
    with _lock:                                  # Menü und Fenster fragen kurz nacheinander: nur einmal zu Ollama
        bis, alt = _merk.get(url, (0.0, {}))
        if time.monotonic() < bis:
            return alt
        pause = 0
        try:
            with _oeffnen(url + "/api/balance", 10) as r:
                erg, pause = lesen(json.loads(r.read(HOECHSTENS).decode("utf-8"))), PAUSE
        except urllib.error.HTTPError as e:
            erg = {"ok": False, "error": _fehler(e)}
            if e.code == 429:
                warten = str(e.headers.get("Retry-After") or "")
                pause = min(600, int(warten)) if warten.isdecimal() else PAUSE
        except (urllib.error.URLError, OSError) as e:
            erg = {"ok": False, "error": sprache.t("Modell-Server nicht erreichbar: {0}", getattr(e, "reason", e))}
        except (ValueError, KeyError, TypeError, AttributeError):
            erg = {"ok": False, "error": sprache.t("Ollama hat die Nutzung in einer unbekannten Form gemeldet.")}
        _merk[url] = (time.monotonic() + pause, erg)
        return erg
