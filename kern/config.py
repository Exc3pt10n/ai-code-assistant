"""Einstellungen und Ablageorte."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path


APP_NAME = "AI Code Assistant"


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
    p.mkdir(parents=True, exist_ok=True)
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
        "id": "qualitaet",
        "label": "Qualität",
        "model": "qwen2.5-coder:7b",
        "size_gb": 4.7,
        "min_vram_gb": 7.0,
        "num_ctx": 24576,
        "text": "Beste Ergebnisse auf Grafikkarten mit 8 GB.",
    },
    {
        "id": "schnell",
        "label": "Schnell",
        "model": "qwen2.5-coder:3b",
        "size_gb": 1.9,
        "min_vram_gb": 4.0,
        "num_ctx": 32768,
        "text": "Etwa doppelt so schnell, etwas weniger gründlich.",
    },
    {
        "id": "klein",
        "label": "Ohne starke Grafikkarte",
        "model": "qwen2.5-coder:1.5b",
        "size_gb": 1.0,
        "min_vram_gb": 0.0,
        "num_ctx": 16384,
        "text": "Läuft auch nur auf dem Prozessor, deutlich einfacher.",
    },
]

DEFAULTS = {
    "backend": "ollama",            # "ollama" oder "openai" (llama.cpp-Server u. Ä.)
    "ollama_url": "http://127.0.0.1:11434",
    "openai_url": "http://127.0.0.1:8080",
    "model": "",
    "num_ctx": 24576,
    "tool_mode": "auto",            # "auto", "native", "text"
    "permission_mode": "dateien",   # "fragen", "dateien", "alles"
    "max_steps": 30,
    "think": True,                  # denkende Modelle (z. B. qwen3) überlegen vor der Antwort
    "max_output_tokens": 3000,      # Obergrenze pro Modellantwort (gegen endloses Weiterschreiben)
    "command_timeout": 180,
    "recent_projects": [],
    "auto_update": True,            # beim Start nach Updates suchen und installieren
    "update_repo": "Exc3pt10n/kern",
    "update_api": "https://api.github.com",
    "github_token": "",             # nur für private Repositories (Lesezugriff genügt)
}


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")
        self._lock = threading.Lock()
        self.values = dict(DEFAULTS)
        if self.path.exists():
            try:
                self.values.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass

    def get(self, key, default=None):
        return self.values.get(key, default)

    def __getitem__(self, key):
        return self.values[key]

    def update(self, **kw):
        with self._lock:
            for k, v in kw.items():
                if k in DEFAULTS:
                    self.values[k] = v
            self._save()

    def add_recent_project(self, path: str):
        with self._lock:
            rec = [p for p in self.values.get("recent_projects", []) if p != path]
            self.values["recent_projects"] = [path] + rec[:7]
            self._save()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.values, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
