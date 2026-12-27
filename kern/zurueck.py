"""Sprint 19, G4: „Ab hier neu“ – Unterhaltung, Code oder beides auf den Stand vor einer Nachricht zurücksetzen,
oder ab dort einen neuen Chat abzweigen.

Je Auftrag gibt es zwei Sicherungspunkte (Ereignis „savepoint“): davor und danach. So lässt sich trennen, was die
Aufträge geändert haben und was dazwischen oder danach von woanders kam (Nutzer, Editor, anderer Chat). Zurückgesetzt
werden nur Dateien, die ein Auftrag geändert hat; alles andere bleibt, wie es ist."""
from __future__ import annotations

from pathlib import Path

from . import checkpoint, fremdtext, nachrichten, sprache


def order(events: list[dict]) -> list[str]:
    return [e["turn"] for e in events if e.get("type") == "turn_start"]


def start_event(events: list[dict], turn: str) -> dict:
    ev = next((e for e in events if e.get("type") == "turn_start" and e.get("turn") == turn), None)
    if not ev:
        raise ValueError(sprache.t("Diese Nachricht gibt es in dieser Unterhaltung nicht mehr."))
    return ev


def keep_events(events: list[dict], turn: str) -> list[dict]:
    """Alles vor der Nachricht – dazu spätere Ereignisse früherer Aufträge (z. B. „rückgängig gemacht“)."""
    at = events.index(start_event(events, turn))
    earlier = set(order(events[:at]))
    return events[:at] + [e for e in events[at:] if e.get("turn") in earlier]


def keep_history(history: list[dict], events: list[dict], turn: str) -> list[dict]:
    """Verlauf fürs Modell bis vor die Nachricht. Steckt sie schon in einer Zusammenfassung, wird er aus dem Chat neu
    aufgebaut – sonst wüsste das Modell weiter, was danach kam."""
    for i, m in enumerate(history):
        if m.get("role") == "user" and m.get("_turn") == turn:
            return history[:i]
    out: list[dict] = []
    answer: dict[str, str] = {}
    cur: dict[str, str] = {}

    def close(t):
        if answer.get(t):
            out.append({"role": "assistant", "content": answer.pop(t)})
    for e in keep_events(events, turn):
        t, kind = e.get("turn"), e.get("type")
        if kind == "turn_start":
            names = ", ".join(str(a.get("name")) for a in e.get("attachments") or [])
            out.append({"role": "user", "_turn": t, "content": (e.get("text") or "") + (f"\n[Attached: {names}]" if names else "")})
        elif kind == "steer" and e.get("status") == "delivered":
            out.append({"role": "user", "_steer": True, "content": e.get("text") or ""})
        elif kind == "nachricht" and e.get("richtung") == "ein" and out:
            out[-1]["content"] += fremdtext.neutral(nachrichten.block(e.get("items") or []))
        elif kind == "text":
            cur[t] = cur.get(t, "") + e.get("delta", "")
        elif kind == "text_replace":
            cur[t] = e.get("text") or ""
        elif kind == "text_end" and cur.get(t, "").strip():
            answer[t] = cur.pop(t).strip()                      # die letzte Antwort des Auftrags zählt
        elif kind == "turn_end":
            if cur.get(t, "").strip():
                answer[t] = cur.pop(t).strip()
            close(t)
    return out


def plan(root: Path, events: list[dict], turn: str) -> dict:
    """Was „Code zurücksetzen“ täte. files: von Aufträgen geändert (wird zurückgesetzt); mixed: davon auch von
    woanders geändert (geht mit verloren); other: nur von woanders geändert (bleibt)."""
    start_event(events, turn)
    turns = order(events)
    points: dict[str, dict] = {}
    for e in events:
        if e.get("type") == "savepoint":
            points.setdefault(e.get("turn"), {}).update({k: e[k] for k in ("start", "end") if e.get(k)})
    if not points.get(turn, {}).get("start"):
        raise checkpoint.CheckpointError(sprache.t("Für diese Nachricht gibt es keinen Sicherungspunkt."))
    first = points[turn]["start"]
    ours, foreign = set(), set()
    prev, open_from = None, None                 # Stand nach dem letzten Auftrag / Auftrag ohne Ende (App beendet)
    for t in turns[turns.index(turn):]:
        p = points.get(t) or {}
        if not p.get("start"):
            continue
        if open_from:
            unclear = checkpoint.diff(root, open_from, p["start"])
            ours |= unclear
            foreign |= unclear
        elif prev:
            foreign |= checkpoint.diff(root, prev, p["start"])
        if p.get("end"):
            ours |= checkpoint.diff(root, p["start"], p["end"])
            prev, open_from = p["end"], None
        else:
            prev, open_from = None, p["start"]
    rest = checkpoint.diff(root, open_from or prev, None)
    foreign |= rest
    if open_from:
        ours |= rest
    now = checkpoint.diff(root, first, None)
    files = ours & now
    return {"point": first, "files": sorted(files), "mixed": sorted(files & foreign), "other": sorted((foreign - ours) & now)}
