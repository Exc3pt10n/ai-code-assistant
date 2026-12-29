"""Gespeicherte Sitzungen (Unterhaltungen) für die Seitenleiste.

Jede Sitzung liegt als eigene JSON-Datei im Datenordner unter ``sitzungen/``:
- was die Oberfläche anzeigt (die Ereignisse des Chats, Text-Häppchen zusammengefasst),
- was das Modell als Verlauf braucht, um weiterzumachen,
- die Originalinhalte geänderter Dateien, damit „Rückgängig“ auch nach einem Neustart geht.
Eine kleine Übersicht (``index.json``) hält Titel, Projekt und Zeitpunkte für die Liste.
"""
from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from pathlib import Path

from . import sprache
from .config import data_dir, ersetzen

# Ereignisse, die nicht zum Chat gehören (global oder nur für den Augenblick)
_SKIP = {"index", "pull", "speed", "update", "compare", "notice_global", "project", "sessions", "geplant", "beobachtung"}
PROGRAM_LINES = 400             # so viele Zeilen je Programm zeigt auch die Oberfläche
MAX_UNDO_BYTES = 4_000_000      # Originale pro Sitzung höchstens so groß (sonst kein Rückgängig nach Neustart)


def new_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def uebergabe_titel() -> str:
    return sprache.t("Neuer Chat mit Kurzfassung")


def title_from(text: str) -> str:
    t = " ".join(str(text or "").split())
    if len(t) <= 60:
        return t or sprache.t("Neuer Chat")
    cut = t[:60].rsplit(" ", 1)[0]
    return (cut if len(cut) > 30 else t[:60]) + " …"


def merge_events(events: list[dict]) -> list[dict]:
    """Text-Häppchen einer Runde und die Ausgabe eines Programms zu je einem Stück zusammenfassen."""
    out: list[dict] = []
    teile: list[str] = []                    # Häppchen des letzten Eintrags in out

    def fertig():
        if len(teile) > 1:
            text = out[-1].get("type") == "text"
            out[-1][("delta" if text else "text")] = "".join(teile) if text else \
                "\n".join("\n".join(teile).split("\n")[-PROGRAM_LINES:])
    for ev in events:
        kind, last = ev.get("type"), out[-1] if out else {}
        if kind in ("text", "program_output"):
            if last.get("type") == kind and last.get("turn") == ev.get("turn") and last.get("id") == ev.get("id"):
                teile.append(str(ev.get("delta" if kind == "text" else "text") or ""))
                continue
            fertig()
            teile = [str(ev.get("delta" if kind == "text" else "text") or "")]
        else:
            fertig()
            teile = []
        out.append(dict(ev))
    fertig()
    return out


def compact_events(events: list[dict]) -> list[dict]:
    """Chat-Ereignisse zum Speichern: Text-Häppchen einer Runde zu einem Stück zusammenfassen."""
    out = merge_events([ev for ev in events if ev.get("type") not in _SKIP
                        and not (ev.get("type") == "beweis" and ev.get("status") == "läuft")])
    # offene Rückfragen ohne Antwort (z. B. App während einer Rückfrage geschlossen) nicht wieder anbieten
    # Runden ohne Ende (App während der Arbeit geschlossen) als abgebrochen abschließen
    ended = {e.get("turn") for e in out if e.get("type") == "turn_end"}
    out += [{"type": "turn_end", "turn": e.get("turn"), "error": "abgebrochen"}
            for e in out if e.get("type") == "turn_start" and e.get("turn") not in ended]
    answered = {e.get("id") for e in out if e.get("type") == "permission_done"}
    out += [{"type": "permission_done", "id": e.get("id"), "answer": "nein"}
            for e in out if e.get("type") == "permission" and e.get("id") not in answered]
    return out


def ohne_offene_rufe(history: list[dict]) -> list[dict]:
    """Verlauf mitten in einem Auftrag: Werkzeugaufrufe ohne Ergebnis am Ende abschließen, sonst lehnen manche Modell-Server
    die ganze Unterhaltung ab."""
    out = list(history)
    i = next((i for i in range(len(out) - 1, -1, -1) if out[i].get("role") == "assistant" and out[i].get("tool_calls")), None)
    if i is None:
        return out
    da = {m.get("tool_call_id") for m in out[i + 1:] if m.get("role") == "tool"}
    fehlt = [c for c in out[i]["tool_calls"] if c.get("id") not in da]
    ende = next((j for j in range(i + 1, len(out)) if out[j].get("role") != "tool"), len(out))
    out[ende:ende] = [{"role": "tool", "tool_call_id": c.get("id"), "name": c.get("name", ""),
                       "content": "[No result: the app was closed at this step. The step may have been carried out.]"} for c in fehlt]
    return out


def _safe_id(sid: str) -> str:
    if not sid or not all(c.isalnum() or c == "-" for c in sid) or len(sid) > 64:
        raise ValueError(sprache.t("Ungültige Sitzung"))
    return sid


class SessionStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else data_dir() / "sitzungen"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    # ---------- Übersicht ----------
    def _index_path(self) -> Path:
        return self.root / "index.json"

    def _read_index(self) -> dict:
        try:
            data = json.loads(self._index_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return self._rebuild_index()

    def _rebuild_index(self) -> dict:
        idx = {}
        for f in self.root.glob("*.json"):
            if f.name == "index.json":
                continue
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                idx[d["id"]] = {k: d.get(k) for k in ("id", "title", "project", "project_name",
                                                       "created", "updated", "turns", "model", "mode", "free")}
            except (OSError, ValueError, KeyError):
                continue
        self._write_index(idx)
        return idx

    def _write_index(self, idx: dict):
        tmp = self._index_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
        ersetzen(tmp, self._index_path())

    def list(self, limit: int = 300) -> list[dict]:
        with self.lock:
            idx = self._read_index()
        items = sorted(reversed(idx.values()), key=lambda m: m.get("updated") or 0, reverse=True)     # gleiche Zeit: später angelegte zuerst
        return items[:limit]

    # ---------- einzelne Sitzungen ----------
    def path(self, sid: str) -> Path:
        return self.root / f"{_safe_id(sid)}.json"

    def load(self, sid: str) -> dict:
        try:
            return json.loads(self.path(sid).read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise ValueError(sprache.t("Diese Unterhaltung gibt es nicht mehr.")) from None
        except (OSError, ValueError) as e:
            raise ValueError(sprache.t("Unterhaltung konnte nicht gelesen werden: {0}", e)) from None

    def _write(self, sid: str, data: dict):
        """Erst daneben schreiben: Ein Absturz mittendrin darf die Unterhaltung nicht zerstören."""
        tmp = self.path(sid).with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        ersetzen(tmp, self.path(sid))

    def save(self, sid: str, *, project: str, events: list[dict], history: list[dict],
             stats: dict | None = None, model: str = "", undo: dict | None = None, title: str | None = None,
             undo_mehr: dict | None = None, undo_verworfen: dict | None = None,
             mode: str = "code", free: bool = False):
        events = compact_events(events)
        turns = sum(1 for e in events if e.get("type") == "turn_start")
        pr = next((e for e in events if e.get("type") == "pr_meldung"), None)
        ueb = next((e for e in events if e.get("type") == "uebergabe"), None)     # neuer Chat mit Kurzfassung, noch ohne Auftrag
        if not turns and not pr and not ueb:
            return None                     # leere Unterhaltung nicht speichern
        with self.lock:
            idx = self._read_index()
            old = idx.get(sid, {})
            now = time.time()
            if ueb and turns and not old.get("turns") and old.get("title") == uebergabe_titel():
                old = {**old, "title": None}            # vorläufiger Titel: Jetzt gibt es einen Auftrag
            first = next((e.get("text", "") for e in events if e.get("type") == "turn_start"),
                         f"PR #{pr['number']}: {pr['title']}" if pr else uebergabe_titel() if ueb else "")
            meta = {"id": sid, "title": title or old.get("title") or title_from(first),
                    "project": project, "project_name": Path(project).name or project,
                    "created": old.get("created") or now, "updated": now, "turns": turns, "model": model,
                    "mode": mode if mode in ("code", "chat") else "code",
                    "free": bool(free and mode == "chat")}
            data = {**meta, "events": events, "history": history, "stats": stats or {},
                    "undo": _encode_undo(undo or {}), "undo_mehr": undo_mehr or {},
                    "undo_verworfen": _encode_undo(undo_verworfen or {})}
            self._write(sid, data)
            idx[sid] = meta
            self._write_index(idx)
            return meta

    def anhaengen(self, sid: str, ev: dict):
        """Ein Ereignis an eine Unterhaltung anfügen, die gerade nicht offen ist."""
        with self.lock:
            d = self.load(sid)
            d["events"] = [*(d.get("events") or []), ev]
            d["updated"] = time.time()
            self._write(sid, d)
            idx = self._read_index()
            if sid in idx:
                idx[sid]["updated"] = d["updated"]
                self._write_index(idx)

    def leer(self, project: str, title: str, sid: str | None = None, free: bool = False) -> dict:
        """Unterhaltung ohne Auftrag, in der eine Nachricht wartet (kern/nachrichten.py)."""
        now = time.time()
        meta = {"id": sid or new_id(), "title": title, "project": project, "project_name": Path(project).name or project,
                "created": now, "updated": now, "turns": 0, "model": "", "mode": "chat" if free else "code", "free": free}
        with self.lock:
            self._write(meta["id"], {**meta, "events": [], "history": [], "stats": {}, "undo": {}})
            idx = self._read_index()
            idx[meta["id"]] = meta
            self._write_index(idx)
        return meta

    def rename(self, sid: str, title: str):
        title = " ".join(str(title or "").split())[:120]
        if not title:
            raise ValueError(sprache.t("Bitte einen Namen angeben."))
        with self.lock:
            d = self.load(sid)
            d["title"] = title
            self._write(sid, d)
            idx = self._read_index()
            if sid in idx:
                idx[sid]["title"] = title
                self._write_index(idx)

    def delete(self, sid: str):
        with self.lock:
            try:
                self.path(sid).unlink()
            except FileNotFoundError:
                pass
            idx = self._read_index()
            idx.pop(sid, None)
            self._write_index(idx)


def _encode_undo(undo: dict) -> dict:
    """{turn: {pfad: bytes|None}} → JSON; zu große Originale werden weggelassen (dann kein Rückgängig)."""
    out, total = {}, 0
    for turn in reversed(list(undo)):             # neueste zuerst behalten
        files = undo[turn]
        size = sum(len(b) for b in files.values() if b)
        if total + size > MAX_UNDO_BYTES:
            continue
        total += size
        out[turn] = {rel: (base64.b64encode(b).decode("ascii") if b is not None else None) for rel, b in files.items()}
    return out


def decode_undo(data: dict) -> dict:
    out = {}
    for turn, files in (data or {}).items():
        try:
            out[turn] = {rel: (base64.b64decode(b) if b is not None else None) for rel, b in files.items()}
        except (ValueError, TypeError, AttributeError):
            continue
    return out
