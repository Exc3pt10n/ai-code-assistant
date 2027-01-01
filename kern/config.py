"""Einstellungen und Ablageorte."""
from __future__ import annotations

import base64
import json
import os
import threading
import time
from pathlib import Path

from . import sprache

APP_NAME = "AI Code Assistant"


def free_dir() -> Path:
    """Leerer Arbeitsordner für freie Chats – der Chat-Modus braucht kein Projekt."""
    p = data_dir() / "freier-chat"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_free_dir(path) -> bool:
    try:
        return Path(path).resolve() == (data_dir() / "freier-chat").resolve()
    except OSError:
        return False


# Ordner, die als Projekt zu allgemein sind (Name direkt im Benutzerordner → Anzeigename)
BROAD_NAMES = {"desktop": "Desktop", "schreibtisch": "Desktop", "downloads": "Downloads",
               "documents": "Dokumente", "dokumente": "Dokumente", "eigene dateien": "Dokumente",
               "onedrive": "OneDrive"}
MANY_FILES = 3000              # ab so vielen Dateien ist der Ordner vermutlich kein einzelnes Programm


def broad_folder(path, home=None) -> str | None:
    """Anzeigename, wenn `path` als Projekt zu allgemein ist (Benutzerordner, Desktop, Downloads, Dokumente,
    Laufwerks-Wurzel), sonst None. `path`/`home` dürfen PurePath-Objekte sein (Windows-Pfade in Tests)."""
    from pathlib import PurePath, PureWindowsPath
    p = path if isinstance(path, PurePath) else Path(path)
    h = home if home is not None else Path.home()
    if not isinstance(h, PurePath):
        h = type(p)(h)
    win = isinstance(p, PureWindowsPath)

    def key(x):
        return tuple(s.rstrip("\\/").casefold() if win else s.rstrip("/") for s in x.parts)

    pk, hk = key(p), key(h)
    if len(p.parts) <= 1:
        return sprache.t("Laufwerk {0}", p.drive) if p.drive else sprache.t("Wurzelverzeichnis")
    if pk == hk:
        return sprache.t("Benutzerordner")
    if len(hk) > 1 and pk == hk[:-1]:
        return sprache.t("Ordner aller Benutzer")
    parent = pk[:-1]
    if parent == hk or parent == hk + ("onedrive",):
        name = BROAD_NAMES.get(p.name.casefold())
        return name and sprache.t(name)
    return None


def data_dir() -> Path:
    base = os.environ.get("KERN_HOME")
    if base:
        p = Path(base)
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        p = Path(os.environ["LOCALAPPDATA"]) / APP_NAME
        old = Path(os.environ["LOCALAPPDATA"]) / "KERN"      # Name bis Version 0.1.4
        if not p.exists() and old.is_dir():
            try:
                old.rename(p)                                # Einstellungen, Messwerte usw. mitnehmen
            except OSError:
                p = old
    else:
        p = Path.home() / ".kern"
    if os.name == "nt":
        p.mkdir(parents=True, exist_ok=True)
        return p
    # Verläufe, Anhänge und Protokolle gehen andere Benutzer dieses Rechners nichts an
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not base:                                 # einen selbst gewählten Ordner (KERN_HOME) nicht umstellen
        try:
            if p.stat().st_mode & 0o077:
                p.chmod(0o700)                   # angelegt von einer Version bis 0.27.2
        except OSError:
            pass
    return p


def default_ctx(model: str) -> int:
    """Gewünschte Kontextgröße für ein Modell (Profil, sonst Standard) – Ausgangspunkt fürs Anpassen."""
    for p in PROFILES:
        if p["model"] == model:
            return int(p["num_ctx"])
    return 24576


# Modellprofile. Die Namen sind Ollama-Modellnamen; jedes installierte Modell
# kann zusätzlich frei gewählt werden.
PROFILES = [
    {
        "id": "gross",
        "label": "Sehr gründlich",
        "model": "muse-glimmer-1.5:latest",
        "size_gb": 19.2,
        "min_vram_gb": 22.0,
        "num_ctx": 24576,
        "text": "Für Grafikkarten mit 24 GB. Löste in unseren Messungen auf einer RX 7900 XTX am meisten.",
    },
    {
        "id": "mittel",
        "label": "Gründlich",
        "model": "gemma4:26b-a4b",
        "size_gb": 18.0,
        "min_vram_gb": 15.0,
        "num_ctx": 16384,
        "text": "Für Grafikkarten mit 16 GB. Rechnet pro Wort nur mit einem Teil – flüssig, auch wenn es "
                "nicht ganz hineinpasst. Noch nicht gemessen.",
    },
    {
        "id": "qualitaet",
        "label": "Qualität",
        "model": "qwen3.5:9b",
        "size_gb": 6.6,
        "min_vram_gb": 7.0,
        "num_ctx": 24576,
        "text": "Beste Wahl für Grafikkarten mit 8 GB (im Test alle Standardaufgaben gelöst).",
    },
    {
        "id": "schnell",
        "label": "Schnell",
        "model": "qwen2.5-coder:3b",
        "size_gb": 1.9,
        "min_vram_gb": 4.0,
        "num_ctx": 32768,
        "text": "Für Grafikkarten mit 4 bis 6 GB: etwa doppelt so schnell, etwas weniger gründlich. "
                "Auf solchen Karten noch nicht gemessen.",
    },
    {
        "id": "prozessor",
        "label": "Ohne Grafikkarte",
        "model": "qwen3.5:4b",
        "size_gb": 3.3,
        "min_vram_gb": None,            # nur nach dem Arbeitsspeicher empfohlen („fuer_ram“ im CATALOG)
        "num_ctx": 16384,
        "text": "Ab etwa 11 GB Arbeitsspeicher. Löste ohne Grafikkarte zwei von drei einfachen Aufgaben, brauchte dafür aber "
                "7 bis 20 Minuten je Aufgabe.",
    },
    {
        "id": "klein",
        "label": "Wenig Speicher",
        "model": "qwen2.5-coder:1.5b",
        "size_gb": 1.0,
        "min_vram_gb": 0.0,
        "num_ctx": 16384,
        "text": "Für wenig Speicher: läuft auch nur auf dem Prozessor, deutlich einfacher. Noch nicht gemessen.",
    },
]

# Modelle zum Herunterladen (Modellverwaltung und Modellvergleich). Größen in GB laut Ollama, soweit bekannt.
# „fuer_gb“ = [ab, bis unter] GB Speicher, für die „Empfohlen für deinen PC“ das Modell nennt (None: nach oben offen).
# „fuer_ram“ = dasselbe ohne Grafikkarte, in GB Arbeitsspeicher für das Modell (hardware.model_memory).
# Die Grenzen passen zu min_vram_gb in PROFILES, damit Ersteinrichtung und Fenster „Modelle“ dasselbe empfehlen.
CATALOG = [
    {"name": "qwen3.5:9b", "tier": 3, "gb": 6.6, "kind": "Allgemein · denkt nach", "fuer_gb": [7, 22],
     "messung": {"quelle": "gemessen", "text": "Standard 3/3 · schwer 0/5",
                 "detail": "RTX 5050 Laptop (8 GB), Gedächtnis 8.192 Token, je ein Durchlauf, Version 0.10.2"},
     "hint": "Empfohlen für Grafikkarten mit 8 GB: braucht wenig Speicher für langen Kontext. Alltägliche "
             "Aufgaben gut, bei schweren Aufgaben deutlich schwächer als große Modelle."},
    {"name": "qwen2.5-coder:7b", "tier": 2, "gb": 4.7, "kind": "Code",
     "hint": "Bewährtes Code-Modell, bisheriger Standard. Schnell, aber bei neuem Code schwächer."},
    {"name": "qwen3:8b", "tier": 2, "gb": 5.2, "kind": "Allgemein · denkt nach",
     "hint": "Gründlicher bei neuem Code, denkt aber lange nach. Braucht viel Speicher für langen Kontext."},
    {"name": "qwen2.5-coder:3b", "tier": 1, "gb": 1.9, "kind": "Code", "fuer_gb": [4, 7],
     "hint": "Empfohlen für Grafikkarten mit 4 bis 6 GB: klein und etwa doppelt so schnell, aber deutlich weniger gründlich. "
             "Auf solchen Karten noch nicht gemessen."},
    {"name": "qwen3.5:4b", "tier": 1, "gb": 3.3, "kind": "Allgemein · denkt nach", "fuer_ram": [3.3, None],
     "messung": {"quelle": "gemessen", "text": "Standard 2/3 · schwer 0/5",
                 "detail": "4 Prozessorkerne ohne Grafikkarte, 16 GB Arbeitsspeicher, Gedächtnis 16.384 Token, je ein Durchlauf, "
                           "Version 0.30.50. Einfache Aufgaben 7 bis 20 Minuten, schwere endeten nach 90 Minuten am Zeitlimit."},
     "hint": "Empfohlen ohne Grafikkarte ab etwa 11 GB Arbeitsspeicher: schafft einfache Aufgaben und Fragen, braucht dafür aber "
             "viele Minuten. Für schwere Aufgaben zu schwach."},
    {"name": "qwen2.5-coder:1.5b", "tier": 0, "gb": 1.0, "kind": "Code", "fuer_gb": [0, 4], "fuer_ram": [0, 3.3],
     "hint": "Kleinstes Modell für Rechner mit wenig Speicher. Nur für kurze Fragen und kleine Änderungen, noch nicht gemessen."},
    {"name": "codegemma:7b", "tier": 1, "gb": 5.0, "kind": "Code", "hint": "Alternative von Google."},
    {"name": "qwen2.5-coder:14b", "tier": 3, "gb": 9.0, "kind": "Code",
     "hint": "Gründlicher, braucht eine Grafikkarte mit mehr als 8 GB, sonst deutlich langsamer."},
    {"name": "qwen3:14b", "tier": 3, "gb": 9.3, "kind": "Allgemein · denkt nach",
     "hint": "Gründlicher, braucht eine Grafikkarte mit mehr als 8 GB, sonst deutlich langsamer."},
    {"name": "deepseek-coder-v2:16b", "tier": 3, "gb": 8.9, "kind": "Code",
     "hint": "Großes Code-Modell, braucht mehr als 8 GB Grafikspeicher."},
    # Q3: Empfehlungen für größere Grafikkarten. „messung“ = Ergebnis des Entwicklers, auf einem PC gemessen (nicht in der Cloud).
    # „probe“ = Cloud-Fassung desselben Modells, Vorschlag für die Gegenprobe. „tier“ ordnet die Empfehlungen: Messung vor Größe.
    {"name": "muse-glimmer-1.5:latest", "tier": 8, "gb": 19.2, "kind": "Allgemein · denkt nach", "fuer_gb": [22, None],
     "messung": {"quelle": "gemessen", "text": "schwer 5/5 · echtes Projekt 10/20",
                 "detail": "RX 7900 XTX (24 GB). Schwere Aufgaben: ein Durchlauf, Version 0.18.0. Echtes Projekt: 10 Aufgaben aus "
                           "more-itertools, zwei Durchläufe, im Median 88 s je Aufgabe, Version 0.30.1."},
     "hint": "Empfohlen für Grafikkarten mit 24 GB (z. B. RX 7900 XTX, RTX 3090/4090): löste in unseren Messungen am meisten und "
             "war viel schneller fertig als qwen3.8. Es waren wenige Aufgaben, der Abstand kann Zufall sein."},
    {"name": "qwen3.8:latest", "tier": 7, "gb": 18.0, "kind": "Allgemein · denkt nach", "fuer_gb": [22, None],
     "messung": {"quelle": "gemessen", "text": "Weitere Sprachen 15/21 · echtes Projekt 6/20",
                 "detail": "RX 7900 XTX (24 GB). Weitere Sprachen: drei Durchläufe, Version 0.17.2. Echtes Projekt: 10 Aufgaben aus "
                           "more-itertools, zwei Durchläufe, im Median 671 s je Aufgabe, 9 am Zeitlimit, Version 0.30.1."},
     "hint": "Alternative für Grafikkarten mit 24 GB: gut bei C#, PHP und T-SQL, denkt aber oft sehr lange nach."},
    {"name": "gemma4:31b", "tier": 4, "gb": 20.0, "kind": "Allgemein · gründlich",
     "probe": "gemma4:31b-cloud",
     "messung": {"quelle": "gemessen", "text": "Weitere Sprachen 4/21",
                 "detail": "RX 7900 XTX (24 GB), drei Durchläufe, 15 von 21 am Zeitlimit, Version 0.17.2."},
     "hint": "Für Grafikkarten mit 24 GB, aber langsam: rund 15 Token/s auf einer RX 7900 XTX. Die meisten Aufgaben "
             "endeten dort am Zeitlimit."},
    {"name": "gemma4:26b-a4b", "tier": 6, "gb": 18.0, "min_gb": 15, "kind": "Allgemein · schnell (MoE)",
     "fuer_gb": [15, 22],
     "hint": "Für Grafikkarten mit 16 GB: passt nicht ganz hinein, rechnet pro Wort aber nur mit einem kleinen "
             "Teil – darum trotzdem flüssig, wenn ein Rest im Arbeitsspeicher liegt. Noch nicht gemessen."},
    {"name": "qwen3.5:27b", "tier": 5, "gb": 17.0, "kind": "Allgemein · gründlich",
     "hint": "Großes Modell für Grafikkarten mit 20–24 GB: deutlich gründlicher, langsamer als die kleinen. "
             "Größe geschätzt."},
    {"name": "qwen3.5:35b", "tier": 4, "gb": 24.0, "kind": "Allgemein · schnell (MoE)",
     "hint": "Rechnet pro Wort nur mit einem kleinen Teil – schnell trotz Größe. Braucht 24 GB oder viel "
             "Arbeitsspeicher."},
]

DEFAULTS = {
    "backend": "ollama",            # "ollama" oder "openai" (llama.cpp-Server u. Ä.)
    "ollama_url": "http://127.0.0.1:11434",
    "openai_url": "http://127.0.0.1:8080",
    "model": "",
    "num_ctx": 24576,
    "ctx_auto": True,               # Gedächtnis automatisch nach dem freien Grafikspeicher (sonst fest num_ctx)
    "ctx_cloud": 0,                 # Gedächtnis für Cloud-Modelle; 0 = so viel, wie das Modell kann
    "vram_frei": "auto",            # so viele GB Grafikspeicher lässt ctx_auto für andere Programme frei ("auto" oder Zahl)
    "unload_on_exit": True,         # beim Schließen das benutzte Modell aus dem Speicher nehmen (Ollama)
    "sandbox": False,               # I1: Befehle des Modells dürfen nur im Projekt schreiben (nur Windows)
    "linux": False,                 # Wegwerf-Linux zum Testen benutzen (kern/linux.py)
    "linux_abbild": "",             # eingerichtetes Abbild, "" = nicht eingerichtet
    "linux_db_abbild": "",          # dasselbe mit Datenbanken und PHP (kern/linuxdatenbank.py)
    "notify_done": True,            # G6: Windows-Meldung, wenn ein Auftrag fertig ist oder eine Rückfrage wartet
    "tool_mode": "auto",            # "auto", "native", "text"
    "permission_mode": "dateien",   # "fragen", "dateien", "alles"
    "max_steps": 30,
    "steps_auto": True,             # am Schrittlimit von selbst weiterarbeiten, solange es vorangeht
    "compact": True,              # D1: volles Gedächtnis → ältere Unterhaltung zusammenfassen statt wegwerfen
    "ocr": True,
    "num_ctx_local": 0,             # Kontext des letzten lokalen Modells (beim Wechsel von einem Cloud-Modell zurück)
    "chat_project": True,           # False nur, solange ohne Projekt gechattet wird (setzt der Server)
    "chat_project_auto": False,     # einmalig: alte Einstellung „aus“ auf „an“ umgestellt (0.17.1)
    "work_mode": "code",            # „code“: Modell ändert Dateien; „chat“: Modell liest nur und antwortet
    "project_mode": "",             # work_mode, das der Nutzer zuletzt in einem Projekt gewählt hat (ohne Projekt: chat)
    "language": "auto",             # Sprache der App: auto (wie Windows), de oder en
    "ui_prefs": {},                 # Anzeige: aufgeklappte Bereiche, Aufteilung der Umgebung …
    "ui_zoom": 1.0,                 # Größe der Oberfläche (Strg + Mausrad / Strg + Plus/Minus/0)
    "last_seen_version": "",        # für „Was ist neu“ nach einem Update
    "language_server": True,        # installierten Sprachserver nutzen (pyright, gopls …): Verwendungen, Typfehler
    "deps_hint": True,              # beim Lesen einer Datei die direkt abhängigen Stellen mitgeben („Used by“)
    "lint": True,                   # nach Änderungen vorhandene Linter/Typprüfer laufen lassen (ruff, tsc, go vet …)
    "plan_mode": "gross",           # Plan zuerst: „gross“ (größere Aufträge), „immer“ oder „nie“
    "task_branch": True,            # G1: vor der ersten Änderung auf dem Hauptzweig einen Zweig ai/… anlegen
    "herkunft": True,               # unter Commits und Pull-Requests steht, dass AICA und welches Modell geholfen hat
    "pr_beobachten": True,          # Pull-Requests, die AICA anlegt, gleich beobachten (kern/beobachtung.py)
    "pr_beheben": True,             # rote Prüfungen an eigenen beobachteten Pull-Requests selbst beheben, ohne hochzuladen
    "rule_review": True,            # zweiter Blick: frischer Modellaufruf prüft den Code Regel für Regel
    "notizen": True,                # das Modell merkt sich je Projekt kurze Erkenntnisse (kern/notizen.py)
    "nachrichten": True,            # das Modell darf anderen Unterhaltungen Nachrichten hinterlassen (kern/nachrichten.py)
    "plugins_aus": [],              # ausgeschaltete Plugins (kern/plugins)
    "plugin_werte": {},             # Kennung des Plugins → {Kennung der Auswahl: Wert}
    "beweis": True,                 # nach grünen Tests prüfen, wie aussagekräftig sie sind (kern/beweis.py)
    "selftest": True,               # ohne Tests im Projekt: Modell prüft Änderungen mit kurzem Prüfskript
    "selftest_frame": True,         # Gerüst des Prüfskripts schreibt die App selbst (Laden, Prüfhilfe)
    "web_access": "fragen",         # Internet-Recherche: aus | fragen | erlaubt
    "web_engine": "bing",           # Suchmaschine im unsichtbaren Browserfenster: bing|google|duckduckgo|ecosia|aus
    "web_ollama_key": "",           # Schlüssel für die Ollama-Websuche (zuverlässiger als DuckDuckGo)
    "web_searxng_url": "",          # eigener SearXNG-Server (optional)
    "window": {},                   # Fenstergröße, -position und „maximiert“ vom letzten Mal                    # Text in Bildern erkennen, wenn das Modell keine Bilder sehen kann
    "ollama_no_mmap": "auto",       # E3: use_mmap=false, wenn das Modell ganz in den Grafikspeicher passt (True/False fest)
    "think": True,                  # denkende Modelle (z. B. qwen3) überlegen vor der Antwort
    "think_keep": True,             # seine Überlegungen bekommt das Modell bei den nächsten Schritten wieder mit
    "max_output_tokens": 3000,      # Obergrenze pro Modellantwort (gegen endloses Weiterschreiben)
    "command_timeout": 180,
    "recent_projects": [],
    "projects_dir": "",             # Ordner für neue und von GitHub geholte Projekte (leer = Standard)
    "projektprofile": {},           # Projekt-Eichung: empfohlenes Modell je Projekt (kern/eichung.py)
    "broad_ok": [],                 # allgemeine Ordner, in denen trotzdem gearbeitet werden soll („Trotzdem hier arbeiten“)
    "auto_update": True,            # beim Start nach Updates suchen und installieren
    "update_repo": "Exc3pt10n/ai-code-assistant",
    "update_api": "https://api.github.com",
    "github_token": "",             # nur für private Repositories (Lesezugriff genügt)
    "github_client_id": "",         # leer = Client-ID der App; nur für eigene OAuth-App oder Tests
    "github_web": "https://github.com",
}


OLD_UPDATE_REPOS = {"Exc3pt10n/kern"}


SECRET_KEYS = ("github_token", "web_ollama_key")


def ersetzen(neu, ziel) -> None:
    """Fertig geschriebene Datei an ihren Platz setzen. Windows lehnt das ab, solange jemand die alte liest (ein
    anderer Thread, Virenscanner, Dateisuche) – das dauert nur kurz, also noch einmal versuchen."""
    for warten in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return os.replace(neu, ziel)
        except PermissionError:
            time.sleep(warten)
    os.replace(neu, ziel)


_schreiben = threading.Lock()


def privat_schreiben(ziel: Path, text: str) -> None:
    """Datei mit Geheimnissen ersetzen; auch die Zwischendatei darf von Anfang an nur dieser Benutzer lesen."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(".neu")
    with _schreiben:
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            h.write(text)
        ersetzen(tmp, ziel)


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")
        self._lock = threading.Lock()
        self.values = dict(DEFAULTS)
        self.notices: list[str] = []            # Hinweise für die Oberfläche (R3/R4)
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError(sprache.t("kein Objekt"))
                self.values.update(data)
                sprache.setzen(self.values.get("language"))
            except (OSError, ValueError):
                self._keep_broken()
        self._decrypt_secrets()
        self._register_secrets()
        if self.values.get("update_repo") in OLD_UPDATE_REPOS:   # Projekt ist umgezogen
            self.values["update_repo"] = DEFAULTS["update_repo"]

    def _keep_broken(self):
        # R4: Eine kaputte Datei nicht stillschweigend überschreiben – sichern und sagen, was passiert ist
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.name}.defekt-{stamp}")
        try:
            self.path.replace(backup)
            self.notices.append(sprache.t("Die Einstellungen waren beschädigt und wurden zurückgesetzt. Die alte Datei liegt als "
                                  "„{0}“ im Datenordner.", backup.name))
        except OSError:
            self.notices.append(sprache.t("Die Einstellungen ließen sich nicht lesen und gelten bis zum nächsten Speichern "
                                "als zurückgesetzt."))

    def _decrypt_secrets(self):
        from . import geheim
        lost, plain = [], False
        for k in SECRET_KEYS:
            v = self.values.get(k) or ""
            if isinstance(v, str) and v and not v.startswith(geheim.PREFIX):
                plain = True
            clear, ok = geheim.unprotect(v)
            self.values[k] = clear
            if not ok:
                lost.append(k)
        if lost:
            names = {"github_token": sprache.t("GitHub-Zugang"), "web_ollama_key": sprache.t("Websuche-Schlüssel")}
            self.notices.append(sprache.t(" und ").join(names.get(k, k) for k in lost) + sprache.t(" ließ sich auf diesem PC/Konto nicht "
                                "entschlüsseln und muss neu eingegeben werden."))
        if plain and geheim.available():         # Altbestand im Klartext → gleich verschlüsselt speichern
            try:
                self._save()
            except OSError:
                pass

    def _register_secrets(self):
        from . import protokoll                  # Schlüssel nie im Klartext ins Fehlerprotokoll (R2)
        for k in SECRET_KEYS:
            protokoll.add_secret(str(self.values.get(k) or ""))
        if t := str(self.values.get("github_token") or ""):          # so steht er in der Anmeldung für git
            protokoll.add_secret(base64.b64encode(f"x-access-token:{t}".encode()).decode())

    def get(self, key, default=None):
        return self.values.get(key, default)

    def __getitem__(self, key):
        return self.values[key]

    def update(self, **kw):
        with self._lock:
            for k, v in kw.items():
                if k in DEFAULTS:
                    self.values[k] = v
            self._register_secrets()
            self._save()

    def add_recent_project(self, path: str):
        with self._lock:
            rec = [p for p in self.values.get("recent_projects", []) if p != path]
            self.values["recent_projects"] = [path] + rec[:7]
            self._save()

    def _save(self):
        from . import geheim
        data = dict(self.values)
        for k in SECRET_KEYS:                    # R3: Schlüssel nur verschlüsselt auf die Platte
            if data.get(k):
                data[k] = geheim.protect(str(data[k]))
        privat_schreiben(self.path, json.dumps(data, indent=2, ensure_ascii=False))
