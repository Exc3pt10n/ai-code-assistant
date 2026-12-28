"""Anbindung an lokale Modell-Laufzeiten.

* OllamaBackend: nativer Ollama-Endpunkt (/api/chat). Er erlaubt die
  Kontextgröße zu setzen und liefert genaue Messwerte (gelesene und
  geschriebene Token, Zeiten), die wir für die Leistungsmessung brauchen.
* OpenAIBackend: jeder OpenAI-kompatible lokale Server (z. B. llama.cpp).

Internes Nachrichtenformat (unabhängig vom Backend):
    {"role": "system"|"user"|"assistant"|"tool", "content": str,
     "tool_calls": [{"id", "name", "arguments": dict}],   # nur assistant
     "tool_call_id": str, "name": str}                   # nur tool
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from . import sprache


class BackendError(Exception):
    pass


class Voruebergehend(BackendError):
    """Aussetzer eines Cloud-Modells (überlastet, Verbindung weg): Dieselbe Anfrage kann gleich darauf gelingen."""

    def __init__(self, text: str, warten: float = 0):
        super().__init__(text)
        self.warten = warten              # so lange bittet der Server zu warten (Retry-After), 0 = keine Angabe


class ToolsUnsupported(BackendError):
    pass


class Cancelled(Exception):
    pass


@dataclass
class ChatResult:
    content: str = ""
    tool_calls: list = field(default_factory=list)
    prompt_tokens: int | None = None      # Eingabe-Token (Ollama zählt Zwischenspeicher-Treffer mit)
    cached_tokens: int | None = None      # davon aus dem Zwischenspeicher; None: nicht gemeldet
    completion_tokens: int | None = None
    prompt_ms: float | None = None
    gen_ms: float | None = None
    load_ms: float | None = None          # Modell (neu) laden – sollte nach dem Start 0 sein
    total_ms: float = 0.0
    cut: bool = False                     # vorzeitig beendet, weil der Rest nicht gebraucht wird
    thinking_chars: int = 0               # Länge der Überlegung denkender Modelle (nicht angezeigt)
    thinking: str = ""                    # Überlegung selbst (für eine Notiz, falls sie abgebrochen wird)
    think_cut: bool = False               # Überlegung wegen Budget abgebrochen, noch keine Antwort
    am_limit: bool = False                # Server hat an der Obergrenze für die Ausgabe aufgehört


CLOUD_CTX = 65536     # Gedächtnis für Cloud-Modelle, solange Ollama nicht sagt, was das Modell kann (und im Modellvergleich)
VIEL_PLATZ = 131072   # ab hier entfallen bei Cloud-Modellen die knappen Grenzen, die für lokale Modelle gedacht sind


SCHNELL_AB = 32768    # darunter fehlt auch einem schnellen Modell der Platz für lange Überlegungen


def is_cloud_model(name: str | None) -> bool:
    """Ollama-Cloud-Modell? Erkennbar am Namen: „kimi-k2.6:cloud“, „gpt-oss:120b-cloud“."""
    n = (name or "").strip().lower()
    tag = n.split(":", 1)[1] if ":" in n else ""
    return tag == "cloud" or tag.endswith("-cloud") or n.endswith("-cloud")


def viel_platz(settings) -> bool:
    """Cloud-Modell mit großem Gedächtnis? Dann darf es am Stück mehr lesen, denken und schreiben.

    Die festen Grenzen sind für lokale Modelle gemessen, bei denen Token Minuten kosten. Lokal gelten sie weiter."""
    return is_cloud_model(settings.get("model")) and int(settings.get("num_ctx") or 0) >= VIEL_PLATZ


def schnell(settings) -> bool:
    """Cloud-Modell mit brauchbarem Gedächtnis? Dann kosten Nachdenken und lange Antworten Sekunden statt Minuten.

    Hängt am Tempo, nicht am Platz: Wer das Gedächtnis kleiner wählt, um Kontingent zu sparen, wird sonst doch gebremst."""
    if settings.get("wie_lokal"):         # Modellvergleich: gleiche Bedingungen wie für ein lokales Modell
        return False
    return is_cloud_model(settings.get("model")) and int(settings.get("num_ctx") or 0) >= SCHNELL_AB


def ctx_limit(info: dict) -> int | None:
    """Größtes Gedächtnis des Modells laut „model_info“. Bei Cloud-Modellen fehlen dort die meisten anderen Angaben."""
    werte = [v for k, v in (info or {}).items() if k.endswith(".context_length") and isinstance(v, (int, float)) and v > 0]
    eigen = (info or {}).get(f"{(info or {}).get('general.architecture')}.context_length")
    return int(eigen if eigen in werte else max(werte)) if werte else None


WARTEN = (3, 10, 30)              # Sekunden vor dem zweiten, dritten und vierten Versuch bei einem Aussetzer
WARTEN_ALLEIN = (3, 10, 30, 120, 300)     # niemand sitzt davor (geplant, Nachtschicht): länger dranbleiben
WARTEN_MAX = 60                   # verlangt der Server mehr, ist es die Nutzungsgrenze und kein Aussetzer
_AUSSETZER = re.compile(r"overload|unavailable|temporar|try again|bad gateway|gateway time|internal server error|\beof\b|"
                        r"connection (?:reset|closed|aborted)|upstream|\b50[0234]\b", re.I)
_GRENZE = re.compile(r"usage|quota|weekly|hourly|daily|session limit|limit reached|upgrade|credit|subscription", re.I)
_NICHT_NOCHMAL = re.compile(r"pars(?:e|ing)|tool[ _]call|context (?:length|window)|too long|wrapper", re.I)


def aussetzer(model: str | None, msg: str, code: int = 0, warten: float = 0) -> bool:
    """Lohnt es sich, dieselbe Anfrage gleich noch einmal zu schicken? Nur bei Cloud-Modellen: Lokal hieße das neu laden.

    Codes laut docs.ollama.com/api/errors: 502 nicht erreichbar, 503 überlastet, 429 auch bei aufgebrauchtem Kontingent."""
    if not is_cloud_model(model) or _NICHT_NOCHMAL.search(msg):
        return False
    if code == 429:
        return 0 < warten <= WARTEN_MAX or not warten and not _GRENZE.search(msg)
    if code:
        return code in (500, 502, 503, 504)
    return bool(_AUSSETZER.search(msg)) and not _GRENZE.search(msg)


def abgerissen() -> str:
    return sprache.t("Die Verbindung zum Modell-Server brach mitten in der Antwort ab. Die Antwort oben ist unvollständig.")


def cloud_error(model: str | None, msg: str) -> str:
    """Fehler eines Cloud-Modells verständlich machen (Anmeldung, Nutzungsgrenze)."""
    if not is_cloud_model(model):
        return msg
    low = msg.lower()
    if any(k in low for k in ("unauthorized", "401", "sign in", "signin", "not signed", "authenticat")):
        return (sprache.t("Für Cloud-Modelle musst du in Ollama angemeldet sein: im Ollama-Programm unter Einstellungen "
                "anmelden oder im Terminal `ollama signin` ausführen. (") + msg[:200] + ")")
    if any(k in low for k in ("429", "rate limit", "usage limit", "too many requests", "quota", "limit reached")):
        return (sprache.t("Die Nutzungsgrenze deines Ollama-Kontos für Cloud-Modelle ist erreicht. Später erneut versuchen "
                "oder ein lokales Modell wählen. (") + msg[:200] + ")")
    return msg


# Offene Verbindungen je Faden: So lässt sich eine Anfrage von außen trennen, auch wenn der Server noch gar nichts
# geschickt hat. Ohne Trennen rechnet Ollama an der verlassenen Anfrage weiter und blockiert die nächste.
_socks: dict[int, object] = {}


class _Conn(http.client.HTTPConnection):
    def connect(self):
        super().connect()
        _socks[threading.get_ident()] = self.sock


class _ConnS(http.client.HTTPSConnection):
    def connect(self):
        super().connect()
        _socks[threading.get_ident()] = self.sock


class _Http(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Conn, req)


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_ConnS, req)


def _hang_up(ident: int | None) -> None:
    """Verbindung eines anderen Fadens trennen (dessen Lesen endet dann sofort)."""
    sock = _socks.pop(ident, None)
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def _oeffnen(req, timeout: float):
    """Ein Modell auf diesem Rechner wird nie über einen Proxy angesprochen – sonst ginge der Code dorthin."""
    from .mcp_http import eigener_rechner
    host = urllib.parse.urlsplit(req if isinstance(req, str) else req.full_url).hostname
    proxy = [urllib.request.ProxyHandler({})] if eigener_rechner(host) else []
    return urllib.request.build_opener(_Http, _Https, *proxy).open(req, timeout=timeout)


# So lange darf bis zum ersten Zeichen der Antwort vergehen. Ohne starke Grafikkarte liest ein lokales Modell einen vollen Prompt
# mit gut 20 Token/s (gemessen 27.12.2026, 4 Prozessorkerne, qwen3.5:4b): 16.000 Token brauchen dann über 11 Minuten.
GEDULD, GEDULD_LOKAL = 600, 1800


def _post_stream(url: str, payload: dict, timeout: float = GEDULD):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        return _oeffnen(req, timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if "support" in body.lower() and "tool" in body.lower():
            raise ToolsUnsupported(body) from None
        model, text = payload.get("model"), f"HTTP {e.code}: {body[:500]}"
        try:
            warten = float((e.headers or {}).get("Retry-After") or 0)
        except ValueError:                # auch ein Datum ist erlaubt
            warten = 0
        if aussetzer(model, body, e.code, warten):
            raise Voruebergehend(cloud_error(model, text), warten) from None
        raise BackendError(cloud_error(model, text)) from None
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        text = sprache.t("Modell-Server nicht erreichbar ({0}): {1}", url, e)
        grund = getattr(e, "reason", e)
        if isinstance(grund, TimeoutError) and timeout >= GEDULD and not is_cloud_model(payload.get("model")):
            raise BackendError(sprache.t("Das Modell hat nach {0} Minuten noch nicht geantwortet. Entweder ist es für diesen PC zu groß, "
                                         "dann hilft ein kleineres Modell oder ein kleineres Gedächtnis, oder der Modell-Server hängt, "
                                         "dann hilft ein Neustart von Ollama.", round(timeout / 60))) from None
        if is_cloud_model(payload.get("model")) and isinstance(grund, (ConnectionResetError, http.client.HTTPException)):
            raise Voruebergehend(text) from None
        raise BackendError(text) from None


def abwarten(sekunden: float, should_stop) -> None:
    """Warten, ohne „Stopp“ zu überhören."""
    ende = time.monotonic() + sekunden
    while (rest := ende - time.monotonic()) > 0:
        if should_stop() is True:
            raise Cancelled()
        time.sleep(min(0.25, rest))


def geduldig_chat(chat: Callable, model, messages, tools, num_ctx, on_token, should_stop):
    """Wie cancellable_chat, übersteht aber Aussetzer eines Cloud-Modells. Für Aufrufe, die nichts in den Chat schreiben."""
    gezeigt = [0]

    def zaehlen(d):
        gezeigt[0] += 1
        on_token(d)
    for warten in (*WARTEN, None):
        try:
            return cancellable_chat(chat, model, messages, tools, num_ctx, zaehlen, should_stop)
        except Voruebergehend as e:
            if warten is None or gezeigt[0]:
                raise
            abwarten(max(warten, e.warten), should_stop)


def cancellable_chat(chat: Callable, model, messages, tools, num_ctx, on_token, should_stop, poll: float = 0.25):
    """Modellaufruf, der sich jederzeit abbrechen lässt.

    Die Abbruchprüfung im Lese-Loop greift erst, wenn der Server die nächste Zeile schickt. Hängt die
    Verbindung (z. B. ein Cloud-Modell in der Warteschlange), käme ein Abbruch oder das Zeitlimit des
    Vergleichs erst nach dem Netz-Timeout (bis zu 10 Minuten) an. Darum läuft der Aufruf in einem eigenen
    Faden; der aufrufende Faden prüft regelmäßig und gibt sofort auf. Der verlassene Faden endet von selbst
    (er sieht den Abbruch bei der nächsten Zeile oder beim Timeout) und schreibt nichts mehr in die Anzeige.
    """
    gone = threading.Event()
    box: dict = {}

    def tok(d):
        if not gone.is_set():
            on_token(d)

    def stop():
        return True if gone.is_set() else should_stop()

    def work():
        try:
            box["r"] = chat(model, messages, tools, num_ctx, tok, stop)
        except BaseException as e:      # noqa: BLE001 – wird im aufrufenden Faden weitergegeben
            box["e"] = e
        finally:
            _socks.pop(threading.get_ident(), None)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while True:
        t.join(poll)
        if not t.is_alive():
            break
        s = should_stop()
        if s and s != "cut":
            gone.set()
            _hang_up(t.ident)
            raise Cancelled()
    if "e" in box:
        raise box["e"]
    return box["r"]


def _get_json(url: str, timeout: float = 3):
    try:
        with _oeffnen(url, timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise BackendError(str(e)) from None


# Lokale Modelle, die DIESE App geladen hat: (Adresse, Modell) – werden beim Schließen entladen
USED: set = set()


def unload_used(timeout: float = 4) -> list[str]:
    """Beim Beenden: von der App benutzte Modelle entladen, damit Grafik- und Arbeitsspeicher sofort frei werden.
    Höchstens „timeout“ Sekunden für alle zusammen; Fehler (z. B. Ollama schon beendet) halten das Beenden nicht auf."""
    done: list[str] = []

    def one(url, model):
        try:
            OllamaBackend(url).unload(model, timeout=timeout)
            done.append(model)
        except Exception:  # noqa: BLE001
            pass
    threads = [threading.Thread(target=one, args=u, daemon=True) for u in list(USED)]
    for t in threads:
        t.start()
    end = time.monotonic() + timeout
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return done


def dreht_sich(text: str) -> bool:
    """Wiederholt eine lange Überlegung ihr Ende wörtlich? Dann bringt weiteres Nachdenken nichts."""
    if any(text.count(text[len(text) - 200 - v:len(text) - v]) >= 3 for v in (0, 97, 211)):
        return True
    # Dieselbe Liste immer wieder, mit kleinen Abweichungen dazwischen (gesehen 23.12.2026)
    lines = [x.strip() for x in text.split("\n") if len(x.strip()) > 10][:-1]
    oft = Counter(lines)
    return len(lines) >= 90 and sum(oft[x] >= 3 for x in lines[-40:]) >= 30


class OllamaBackend:
    rx = 0                        # empfangene Zeilen (0 neue = der Server hat gar nicht geantwortet)
    # E3: Modelldatei zusätzlich im Arbeitsspeicher einblenden (mmap)? „auto“ | True (nie einblenden) | False.
    # Gemessen (RX 7900 XTX, gemma4:31b, 32k): mit mmap 18,4 GB Arbeitsspeicher für llama-server und 19 s Laden,
    # mit use_mmap=false 1,9 GB und 10 s – Antworten gleich schnell. Gilt, wenn das Modell ganz in den
    # Grafikspeicher passt; bei teilweise ausgelagerten Modellen bleibt Ollamas Standard.
    no_mmap: object = "auto"
    vram_bytes: int = 0           # eigene Grafikkarte (0 = keine/unbekannt/gemeinsamer Speicher)
    MMAP_FIT = 0.88               # Modelldatei höchstens so viel vom Grafikspeicher (Rest: Kontext-Speicher)

    def load_opts(self, model: str | None) -> dict:
        """Ladeoptionen, die in JEDER Anfrage für dieses Modell gleich sein müssen (sonst lädt Ollama neu)."""
        if self.no_mmap is True:
            return {"use_mmap": False}
        if self.no_mmap != "auto" or not model or is_cloud_model(model) or not self.vram_bytes:
            return {}
        size = self._file_sizes().get(model) or self._file_sizes().get(model + ":latest") or 0
        off = 0 < size <= self.MMAP_FIT * self.vram_bytes
        self._log_mmap(model, off, size)
        return {"use_mmap": False} if off else {}

    def _log_mmap(self, model: str, off: bool, size: int) -> None:
        """Einmal je Modell ins Protokoll: hilft, wenn der Arbeitsspeicher trotzdem voll ist."""
        seen = self.__dict__.setdefault("_mmap_logged", {})
        if seen.get(model) == (off, size, self.vram_bytes):
            return
        seen[model] = (off, size, self.vram_bytes)
        from . import protokoll
        protokoll.LOG.info("Ollama %s: use_mmap %s (Modelldatei %.1f GB, Grafikspeicher %.1f GB)", model,
                           "aus" if off else "Standard", size / 2**30, self.vram_bytes / 2**30)

    name = "ollama"

    def __init__(self, url: str, max_tokens: int = 3000):
        self.url = url.rstrip("/")
        self.think = True                 # Überlegung denkender Modelle zulassen
        # Höchstlänge einer Überlegung (Zeichen). Gemessen: qwen3:8b dachte bei einer Fehlersuche 33.500
        # Zeichen (4 Minuten) ohne eine Zeile Antwort. Danach wird abgebrochen und direkt geantwortet.
        self.think_budget = 12000
        self.max_tokens = max_tokens
        self.platz = 1                    # Vielfaches von max_tokens; Aufträge brauchen Platz für ganze Dateien

    def status(self) -> dict:
        try:
            v = _get_json(self.url + "/api/version")
            return {"running": True, "version": v.get("version")}
        except BackendError as e:
            return {"running": False, "error": str(e)}

    def list_models(self) -> list[dict]:
        data = _get_json(self.url + "/api/tags")
        out = []
        for m in data.get("models", []):
            d = m.get("details") or {}
            out.append({"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1),
                        "params": d.get("parameter_size"), "quant": d.get("quantization_level"),
                        "family": d.get("family"), "modified": m.get("modified_at")})
        return out

    def delete(self, model: str):
        """Modell von der Festplatte löschen (Ollama /api/delete)."""
        req = urllib.request.Request(self.url + "/api/delete", data=json.dumps({"model": model}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="DELETE")
        try:
            with _oeffnen(req, 60) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise BackendError(sprache.t("Löschen fehlgeschlagen (HTTP {0}): {1}", e.code, e.read().decode('utf-8', 'replace')[:300])) from None
        except (urllib.error.URLError, OSError) as e:
            raise BackendError(sprache.t("Modell-Server nicht erreichbar: {0}", e)) from None
        self.__dict__.get("_caps", {}).pop(model, None)
        self.__dict__.get("_limits", {}).pop(model, None)

    def _mark_used(self, model: str):
        if model and not is_cloud_model(model):
            USED.add((self.url, model))

    def unload(self, model: str, timeout: float = 60):
        """Modell aus dem Grafikspeicher nehmen (bleibt installiert)."""
        resp = _post_stream(self.url + "/api/generate", {"model": model, "keep_alive": 0, "stream": False},
                            timeout=timeout)
        resp.read()
        resp.close()
        USED.discard((self.url, model))

    def pull(self, model: str, on_progress: Callable[[dict], None]):
        resp = _post_stream(self.url + "/api/pull", {"model": model, "stream": True}, timeout=3600)
        with resp:
            for line in resp:
                if not line.strip():
                    continue
                msg = json.loads(line)
                if "error" in msg:
                    raise BackendError(cloud_error(model, msg["error"]))
                on_progress(msg)

    def warmup(self, model: str, num_ctx: int | None = None, messages: list[dict] | None = None,
               tools: list | None = None):
        """Lädt das Modell mit der richtigen Kontextgröße in den Grafikspeicher.

        Wichtig: Ohne num_ctx lädt Ollama das Modell mit seiner Standardgröße und muss es beim
        ersten echten Auftrag (andere Größe) komplett neu laden. Mit `messages` wird zusätzlich
        der feste Anfang jeder Anfrage (Anweisungen + Werkzeugliste) schon einmal gelesen und
        bleibt im Zwischenspeicher – der erste Auftrag muss ihn dann nicht mehr lesen.
        """
        self._mark_used(model)
        opts = {"num_predict": 1, **self.load_opts(model)}
        if num_ctx:
            opts["num_ctx"] = int(num_ctx)
        try:
            if messages:
                payload = {"model": model, "messages": self._convert(messages), "stream": False,
                           "keep_alive": "30m", "options": {**opts, "temperature": 0.2}}
                if tools:
                    payload["tools"] = tools
                resp = _post_stream(self.url + "/api/chat", payload, timeout=300)
            else:
                resp = _post_stream(self.url + "/api/generate",
                                    {"model": model, "keep_alive": "30m", "stream": False, "options": opts},
                                    timeout=300)
            resp.read()
            resp.close()
        except BackendError:
            pass

    def tempo(self, model: str, num_ctx: int) -> float | None:
        """Kurze Probe: Wie viele Token je Sekunde schreibt das Modell mit dieser Kontextgröße? None = unbekannt."""
        try:
            resp = _post_stream(self.url + "/api/generate", {
                "model": model, "prompt": "Count from 1 to 200, separated by commas: 1, 2, 3,", "raw": True, "stream": False,
                "keep_alive": "30m", "options": {**self.load_opts(model), "num_predict": 40, "temperature": 0,
                                                 "num_ctx": int(num_ctx)}}, timeout=120)
            with resp:
                d = json.loads(resp.read().decode("utf-8"))
            n, ns = int(d.get("eval_count") or 0), int(d.get("eval_duration") or 0)
            return n / ns * 1e9 if n >= 8 and ns else None
        except (BackendError, OSError, ValueError, AttributeError):
            return None

    def capabilities(self, model: str) -> list[str]:
        """Fähigkeiten eines Modells laut Ollama (z. B. "tools", "thinking"); zwischengespeichert."""
        cache = self.__dict__.setdefault("_caps", {})
        if model not in cache:
            try:
                resp = _post_stream(self.url + "/api/show", {"model": model}, timeout=30)
                data = json.loads(resp.read().decode("utf-8"))
                resp.close()
                cache[model] = list(data.get("capabilities") or [])
                if limit := ctx_limit(data.get("model_info")):
                    self.__dict__.setdefault("_limits", {})[model] = limit
            except (BackendError, ValueError, OSError):
                return []
        return cache[model]

    def ps(self) -> list[dict]:
        """Geladene Modelle mit Größe und Anteil im Grafikspeicher (Ollama /api/ps)."""
        try:
            # Großzügige Wartezeit: direkt nach dem Laden eines großen Modells antwortet Ollama oft langsam
            data = _get_json(self.url + "/api/ps", timeout=15)
        except BackendError:
            return []
        out = []
        files = self._file_sizes() if data.get("models") else {}
        for m in data.get("models", []):
            name = m.get("name") or m.get("model")
            size, vram = m.get("size") or 0, m.get("size_vram") or 0
            item = {"name": name, "size": size, "size_vram": vram,
                    "gpu_percent": round(100 * vram / size) if size else None,
                    "context": m.get("context_length")}
            # E4: Manche Ollama-Rechenkerne (gesehen: „llamacpp“ auf AMD) melden viel zu kleine Größen,
            # z. B. 2,1 GB für ein 20-GB-Modell. Geladen ist mindestens die Modelldatei – sonst „unbekannt“.
            if files.get(name) and size and size < 0.6 * files[name]:
                item.update(size=None, size_vram=None, size_unknown=True)
            out.append(item)
        return out

    def _file_sizes(self) -> dict[str, int]:
        """Größe der Modelldateien (Ollama /api/tags), eine Minute zwischengespeichert."""
        now = time.time()
        cache = getattr(self, "_tags_cache", None)
        if cache and now - cache[0] < 60:
            return cache[1]
        try:
            sizes = {m["name"]: int(m.get("size") or 0) for m in _get_json(self.url + "/api/tags").get("models", [])}
        except (BackendError, KeyError, TypeError, ValueError):
            return cache[1] if cache else {}     # nicht merken: Ollama startet vielleicht gerade erst
        self._tags_cache = (now, sizes)
        return sizes

    def erreichbar(self) -> bool:
        """Antwortet Ollama? Nach dem Hochfahren des Rechners dauert das oft länger als der Start der App."""
        self._file_sizes()
        cache = getattr(self, "_tags_cache", None)
        return bool(cache) and time.time() - cache[0] < 60

    def raw(self, path: str, payload: dict, timeout: float = 600) -> dict:
        """Eine Anfrage ohne Streaming; liefert die Messwerte von Ollama (für den Geschwindigkeitstest)."""
        if payload.get("stream"):
            t0 = time.perf_counter()
            last = {}
            resp = _post_stream(self.url + path, payload, timeout)
            with resp:
                for line in resp:
                    if line.strip():
                        last = json.loads(line)
                        if "error" in last:
                            raise BackendError(last["error"])
            last["_wall_ms"] = (time.perf_counter() - t0) * 1000
            return last
        t0 = time.perf_counter()
        resp = _post_stream(self.url + path, payload, timeout)
        with resp:
            data = json.loads(resp.read().decode("utf-8"))
        if "error" in data:
            raise BackendError(data["error"])
        data["_wall_ms"] = (time.perf_counter() - t0) * 1000
        return data

    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                # Mit Überlegung, wie in der Anleitung von Ollama: Sonst plant das Modell nach jedem Werkzeug von vorn
                # (gemessen 25.12.2026: bis zu zehnmal hintereinander 5.000 bis 20.000 Zeichen vor der ersten Änderung).
                out.append({"role": "assistant", "content": m.get("content", ""),
                            **({"thinking": m["_denken"]} if m.get("_denken") else {}),
                            "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
            else:
                out.append({"role": m["role"], "content": m["content"],
                            **({"images": m["images"]} if m.get("images") else {})})
        return out

    @staticmethod
    def _zeilen(resp, model: str):
        """Zeilen der Antwort. Reißt die Verbindung zu einem Cloud-Modell ab, ist das ein Aussetzer und kein Programmfehler."""
        try:
            yield from resp
        except (ConnectionError, http.client.HTTPException) as e:
            if not is_cloud_model(model):
                raise BackendError(abgerissen() + f" ({e})") from None
            raise Voruebergehend(sprache.t("Die Verbindung zum Cloud-Modell brach mitten in der Antwort ab.") + f" ({e})") from None

    def chat(self, model: str, messages: list[dict], tools: list | None, num_ctx: int,
             on_token: Callable[[str], None], should_stop: Callable[[], bool]) -> ChatResult:
        # Denkende Modelle (z. B. qwen3) schreiben vor der Antwort eine Überlegung; die zählt bei Ollama
        # mit zur Obergrenze. Ohne mehr Spielraum würde die Antwort selbst abgeschnitten.
        thinks = "thinking" in self.capabilities(model)
        limit = self.max_tokens * 3 if thinks and self.think else self.max_tokens
        # Mehr Platz für ganze Dateien, aber höchstens das halbe Gedächtnis
        limit = max(limit, min(self.max_tokens * self.platz, num_ctx // 2))
        if thinks and self.think and self.think_budget > 12000:     # großes Budget: Platz für Überlegung und Antwort
            limit += (self.think_budget - 12000) // 3
        payload = {
            "model": model,
            "messages": self._convert(messages),
            "stream": True,
            "keep_alive": "30m",
            "options": {"num_ctx": num_ctx, "temperature": 0.2, "num_predict": limit, **self.load_opts(model)},
        }
        if tools:
            payload["tools"] = tools
        if thinks and not self.think:
            payload["think"] = False            # Überlegung abschalten: viel weniger Token
        t0 = time.perf_counter()
        res = self.laufend = ChatResult()      # laufend: Stand für die Messwerte, falls der Aufruf abgebrochen wird
        parts = []
        think_parts: list[str] = []
        geprueft = 0
        self._mark_used(model)
        resp = _post_stream(self.url + "/api/chat", payload, GEDULD if is_cloud_model(model) else GEDULD_LOKAL)
        first_token = None
        fertig = False
        with resp:
            for line in self._zeilen(resp, model):
                self.rx += 1
                stop = should_stop()
                if stop == "cut":
                    res.cut = True      # Rest der Antwort wird nicht gebraucht – Verbindung schließen
                    break
                if stop:
                    raise Cancelled()
                if not line.strip():
                    continue
                msg = json.loads(line)
                if "error" in msg:
                    err = msg["error"]
                    if "tool" in err.lower() and "support" in err.lower():
                        raise ToolsUnsupported(err)
                    raise (Voruebergehend if aussetzer(model, err) else BackendError)(cloud_error(model, err))
                m = msg.get("message") or {}
                if m.get("thinking"):           # Überlegung (getrennt geliefert) – zählt als Schreibzeit
                    if first_token is None:
                        first_token = time.perf_counter()
                    res.thinking_chars += len(m["thinking"])
                    think_parts.append(m["thinking"])
                    if res.thinking_chars > 12000 and res.thinking_chars // 1000 > geprueft and not parts:
                        geprueft = res.thinking_chars // 1000
                        if dreht_sich("".join(think_parts)[-12000:]):
                            res.cut = res.think_cut = True
                            break
                    if self.think_budget and res.thinking_chars > self.think_budget and not parts:
                        res.cut = res.think_cut = True
                        break
                if m.get("content"):
                    if first_token is None:
                        first_token = time.perf_counter()
                    parts.append(m["content"])
                    on_token(m["content"])
                for c in m.get("tool_calls") or []:
                    fn = c.get("function", {})
                    args = fn.get("arguments", {})
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = {"_raw": args}
                    res.tool_calls.append({"id": uuid.uuid4().hex[:8], "name": fn.get("name", ""),
                                           "arguments": args or {}})
                if msg.get("done"):
                    fertig = True
                    res.am_limit = msg.get("done_reason") == "length"
                    res.prompt_tokens = msg.get("prompt_eval_count")
                    res.cached_tokens = msg.get("prompt_eval_cached_count")
                    res.completion_tokens = msg.get("eval_count")
                    if msg.get("prompt_eval_duration") is not None:
                        res.prompt_ms = msg["prompt_eval_duration"] / 1e6
                    if msg.get("eval_duration") is not None:
                        res.gen_ms = msg["eval_duration"] / 1e6
                    if msg.get("load_duration") is not None:
                        res.load_ms = msg["load_duration"] / 1e6
        if not fertig and not res.cut:
            # Ohne „done“ ist die Antwort laut Ollama unvollständig, auch bei HTTP 200. Sonst gälte der Anfang als ganze Antwort.
            if not is_cloud_model(model):            # lokal ist meist Ollama beendet worden: nicht von selbst neu fragen
                raise BackendError(abgerissen())
            raise Voruebergehend(sprache.t("Die Verbindung zum Cloud-Modell brach mitten in der Antwort ab."))
        res.content = "".join(parts)
        res.thinking = "".join(think_parts)
        t1 = time.perf_counter()
        res.total_ms = (t1 - t0) * 1000
        if res.cut and first_token is not None:
            # abgebrochen → Ollama liefert keine Statistik; aus dem Zeitverlauf schätzen
            res.prompt_ms = (first_token - t0) * 1000
            res.gen_ms = (t1 - first_token) * 1000
        return res


class OpenAIBackend:
    rx = 0
    name = "openai"

    def __init__(self, url: str, max_tokens: int = 3000):
        self.url = url.rstrip("/")
        self.max_tokens = max_tokens
        self.platz = 1
        if self.url.endswith("/v1"):
            self.url = self.url[:-3]

    def status(self) -> dict:
        try:
            _get_json(self.url + "/v1/models")
            return {"running": True}
        except BackendError as e:
            return {"running": False, "error": str(e)}

    def list_models(self) -> list[dict]:
        data = _get_json(self.url + "/v1/models")
        return [{"name": m["id"], "size_gb": None} for m in data.get("data", [])]

    def pull(self, model, on_progress):
        raise BackendError(sprache.t("Dieser Server unterstützt keine Downloads. Bitte Modell dort laden."))

    def delete(self, model):
        raise BackendError(sprache.t("Dieser Server unterstützt kein Löschen von Modellen."))

    def unload(self, model):
        raise BackendError(sprache.t("Dieser Server unterstützt kein Entladen von Modellen."))

    def warmup(self, model, num_ctx=None, messages=None, tools=None):
        pass

    def ps(self):
        return []

    @staticmethod
    def _convert(messages):
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content") or None,
                            "tool_calls": [{"id": c["id"], "type": "function",
                                            "function": {"name": c["name"],
                                                         "arguments": json.dumps(c["arguments"])}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m.get("tool_call_id", ""),
                            "content": m["content"]})
            elif m.get("images"):
                out.append({"role": m["role"], "content": [{"type": "text", "text": m["content"]}] + [
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b}} for b in m["images"]]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def _limit(self, messages, num_ctx: int) -> int:
        """Erst nach einer abgeschnittenen Antwort mehr: Manche Server lehnen Anfragen ab, deren Limit nicht mehr ins Gedächtnis passt."""
        if self.platz <= 3:
            return self.max_tokens
        frei = num_ctx - sum(len(m.get("content") or "") for m in messages) // 2 - 256
        return max(self.max_tokens, min(self.max_tokens * self.platz, frei))

    def chat(self, model, messages, tools, num_ctx, on_token, should_stop) -> ChatResult:
        payload = {"model": model or "local", "messages": self._convert(messages), "stream": True,
                   "temperature": 0.2, "max_tokens": self._limit(messages, num_ctx), "stream_options": {"include_usage": True}}
        if tools:
            payload["tools"] = tools
        t0 = time.perf_counter()
        first_token = None
        res = ChatResult()
        parts = []
        calls: dict[int, dict] = {}
        fertig = False
        resp = _post_stream(self.url + "/v1/chat/completions", payload, GEDULD if is_cloud_model(model) else GEDULD_LOKAL)
        with resp:
            for raw in OllamaBackend._zeilen(resp, model):
                self.rx += 1
                stop = should_stop()
                if stop == "cut":
                    res.cut = True
                    break
                if stop:
                    raise Cancelled()
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    fertig = True
                    break
                msg = json.loads(data)
                if msg.get("usage"):
                    res.prompt_tokens = msg["usage"].get("prompt_tokens")
                    res.completion_tokens = msg["usage"].get("completion_tokens")
                for ch in msg.get("choices") or []:
                    fertig = fertig or bool(ch.get("finish_reason"))
                    if ch.get("finish_reason") == "length":
                        res.am_limit = True
                    d = ch.get("delta") or {}
                    if d.get("content"):
                        if first_token is None:
                            first_token = time.perf_counter()
                        parts.append(d["content"])
                        on_token(d["content"])
                    for tc in d.get("tool_calls") or []:
                        c = calls.setdefault(tc.get("index", 0), {"id": tc.get("id") or uuid.uuid4().hex[:8],
                                                                  "name": "", "args": ""})
                        fn = tc.get("function") or {}
                        c["name"] += fn.get("name") or ""
                        c["args"] += fn.get("arguments") or ""
        if not fertig and not res.cut:
            raise BackendError(abgerissen())
        for c in calls.values():
            try:
                args = json.loads(c["args"]) if c["args"] else {}
            except ValueError:
                args = {"_raw": c["args"]}
            res.tool_calls.append({"id": c["id"], "name": c["name"], "arguments": args})
        res.content = "".join(parts)
        t1 = time.perf_counter()
        res.total_ms = (t1 - t0) * 1000
        if first_token is not None:
            res.prompt_ms = (first_token - t0) * 1000
            res.gen_ms = (t1 - first_token) * 1000
        return res


def _model_key(name: str) -> str:
    name = (name or "").strip().lower()
    return name[:-7] if name.endswith(":latest") else name


def gpu_share(backend, model: str, tries: int = 3, pause: float = 1.0) -> int | None:
    """Anteil des geladenen Modells im Grafikspeicher in Prozent (None = unbekannt).

    Fragt mehrmals nach: direkt nach dem Laden ist das Modell manchmal noch nicht in der Liste
    oder Ollama antwortet wegen der Last nicht rechtzeitig.
    """
    if is_cloud_model(model):
        return None
    want = _model_key(model)
    if getattr(backend, "name", "") != "ollama":
        tries = 1                       # nur Ollama meldet den Anteil; anderswo nicht unnötig warten
    for i in range(max(1, tries)):
        try:
            for m in backend.ps():
                if _model_key(m.get("name") or "") == want and m.get("gpu_percent") is not None:
                    return m.get("gpu_percent")
        except Exception:  # noqa: BLE001
            pass
        if i + 1 < tries:
            time.sleep(pause)
    return None


CTX_STEPS = (49152, 32768, 24576, 16384, 12288, 8192)


def fit_context(backend, model: str, num_ctx: int, min_ctx: int = 8192) -> tuple[int, int | None]:
    """Lädt das Modell und verkleinert den Kontext, bis es ganz in den Grafikspeicher passt.

    Liegt ein Teil auf dem Prozessor, sinkt das Schreibtempo stark (gemessen: qwen3:8b mit 24576
    Kontext auf 8 GB: 68 % im Grafikspeicher, 12 statt rund 45 Token/s). Läuft das Modell gar nicht
    auf der Grafikkarte (0 %), bleibt der Kontext, wie er ist.
    """
    if is_cloud_model(model):
        return num_ctx, None                 # läuft nicht auf diesem Rechner – nichts anzupassen
    # über der größten festen Stufe anteilig verkleinern – wenige Schritte, denn jeder lädt das Modell neu
    big = [c for c in (int(num_ctx * f) // 4096 * 4096 for f in (0.8, 0.6, 0.4, 0.2)) if c > CTX_STEPS[0]]
    candidates = [num_ctx] + big + [c for c in CTX_STEPS if min_ctx <= c < num_ctx]
    gpu = None
    tried: list[tuple[int, int]] = []
    for ctx in candidates:
        backend.warmup(model, ctx)
        gpu = gpu_share(backend, model)
        if gpu is None or gpu >= 100 or gpu == 0:
            return ctx, gpu
        if len(tried) >= 2 and gpu <= tried[-1][1] <= tried[-2][1]:
            # Zweimal kleinerer Kontext bringt nicht mehr Anteil im Grafikspeicher (z. B. liegt ein Modellteil
            # grundsätzlich auf dem Prozessor) → den größten Kontext mit dem besten Anteil behalten.
            best = max(g for _, g in tried)
            best_ctx = next(c for c, g in tried if g == best)
            backend.warmup(model, best_ctx)
            return best_ctx, best
        tried.append((ctx, gpu))
    return candidates[-1], gpu


def make_backend(settings) -> OllamaBackend | OpenAIBackend:
    mt = int(settings.get("max_output_tokens") or 3000)
    if settings["backend"] == "openai":
        return OpenAIBackend(settings["openai_url"], mt)
    be = OllamaBackend(settings["ollama_url"], mt)
    be.think = settings.get("think", True) is not False
    be.vram_frei = settings.get("vram_frei", "auto")
    set_mmap(be, settings.get("ollama_no_mmap", "auto"))
    return be


def set_mmap(be, mode) -> None:
    """E3: Einstellung übernehmen; bei „auto“ die eigene Grafikkarte einmal nachsehen."""
    if not hasattr(be, "no_mmap"):
        return
    be.no_mmap = mode if mode in (True, False) else "auto"
    if be.no_mmap == "auto" and not be.vram_bytes:
        try:
            from . import hardware
            g = hardware.gpu_info() or {}
            # gemeinsamer Speicher (Grafik im Prozessor, Apple): mmap spart dort nichts – Standard lassen
            if not g.get("integrated") and g.get("vendor") != "apple":
                be.vram_bytes = int(float(g.get("vram_gb") or 0) * 2**30)
        except Exception:  # noqa: BLE001 – ohne Angabe bleibt einfach Ollamas Standard
            be.vram_bytes = 0
