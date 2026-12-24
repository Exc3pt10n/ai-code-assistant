"""Freigabe für Texte aus dem Projekt, die als Worte des Nutzers gelten: `.aica/regeln.md` und `.aica/befehle/*.md`.

Ein Projekt kann aus einem fremden Repository stammen, und auch das Modell kann diese Dateien schreiben. Darum gilt ein
Text erst dann als vom Nutzer, wenn er genau diesen Inhalt freigegeben hat (Prüfsumme, gemerkt außerhalb des
Projekts – wie bei Skills). Was der Nutzer in der App selbst schreibt, ist sofort freigegeben. Bis zur Freigabe
* gibt die App Projektregeln weiter mit, aber nur wie AGENTS.md: als Hinweise ohne Vorrang,
* behalten eingebaute und eigene Befehle ihren Namen; andere Befehle des Projekts fragen beim ersten Aufruf.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from . import sprache
from .config import data_dir, ersetzen

MAX_ZEICHEN = 20000
_lock = threading.RLock()


def drinnen(root, p: Path) -> bool:
    """Liegt der Pfad auch nach Auflösen von Verknüpfungen im Projekt?"""
    try:
        return Path(p).resolve().is_relative_to(Path(root).resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def lesen(root, rel: str) -> str:
    """Text der Datei; "" wenn es sie nicht gibt oder sie auf etwas außerhalb des Projekts zeigt."""
    p = Path(root) / rel
    try:
        return p.read_text(encoding="utf-8-sig", errors="replace")[:MAX_ZEICHEN] if drinnen(root, p) else ""
    except OSError:
        return ""


def digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8", "replace")).hexdigest()


def _key(root) -> str:
    return os.path.normcase(str(Path(root).resolve()))


def _datei() -> Path:
    return data_dir() / "projekttexte.json"


def _stand() -> dict:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {k: d[k] if isinstance(d.get(k), dict) else {} for k in ("freigaben", "gemeldet")}


def _merken(was: str, root, rel: str, wert: str | None) -> None:
    with _lock:
        d = _stand()
        eintrag = d[was].setdefault(_key(root), {})
        if wert is None:
            eintrag.pop(rel, None)
        else:
            eintrag[rel] = wert
        if not eintrag:
            d[was].pop(_key(root), None)
        f = _datei()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".neu")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        ersetzen(tmp, f)


def freigegeben(root, rel: str) -> str:
    """Prüfsumme des freigegebenen Inhalts, "" ohne Freigabe."""
    return str((_stand()["freigaben"].get(_key(root)) or {}).get(rel) or "")


def ist_frei(root, rel: str, text: str) -> bool:
    return bool(text) and freigegeben(root, rel) == digest(text)


def freigeben(root, rel: str, text: str) -> None:
    """Genau diesen Text freigeben – immer den, den der Nutzer gesehen oder selbst geschrieben hat."""
    _merken("freigaben", root, rel, digest(text))


# ---------------------------------------------------------------- Übersicht
def alle(root) -> list[dict]:
    """Regeln und Befehle dieses Projekts mit Zustand."""
    from . import befehle, projektregeln
    out = []
    text = projektregeln.read(root)
    if projektregeln.rules(text):
        out.append({"id": projektregeln.REL_PATH, "art": "regeln", "name": sprache.t("Projektregeln"), "text": text, "ersetzt": ""})
    for c in befehle.projektbefehle(root):
        out.append({"id": c["rel"], "art": "befehl", "name": "/" + c["name"], "text": c["roh"], "ersetzt": c["ersetzt"]})
    for t in out:
        t["frei"] = ist_frei(root, t["id"], t["text"])
        t["geaendert"] = not t["frei"] and bool(freigegeben(root, t["id"]))
        t["digest"] = digest(t["text"])
    return out


def hinweis(root) -> str:
    """Einmal je Inhalt: Was wartet auf Freigabe und wirkt bis dahin anders? Sonst leer."""
    teile = []
    gemeldet = _stand()["gemeldet"].get(_key(root)) or {}
    for t in alle(root):
        if t["frei"] or gemeldet.get(t["id"]) == t["digest"] or t["art"] == "befehl" and not t["ersetzt"]:
            continue
        _merken("gemeldet", root, t["id"], t["digest"])
        if t["art"] == "regeln":
            teile.append(sprache.t("Die Projektregeln ({0}) ", t['id'])
                         + (sprache.t("haben sich geändert und brauchen eine neue Freigabe") if t["geaendert"] else
                            sprache.t("brauchen einmal deine Freigabe"))
                         + sprache.t(". Bis dahin liest das Modell sie nur als Hinweise ohne Vorrang."))
        else:
            teile.append(sprache.t("Dieses Projekt bringt einen eigenen Befehl {0} mit ({1}). Bis zu deiner Freigabe läuft "
                           "der {2}.", t['name'], t['id'], t['ersetzt']))
    return " ".join(teile)


def anfrage(root, was: str, b: dict) -> dict:
    """/api/projekttexte: Übersicht, dazu /trust und /untrust."""
    if not root:
        raise ValueError(sprache.t("Projekttexte gibt es nur, wenn ein Projekt geöffnet ist."))
    tid = str(b.get("id", ""))
    if was in ("/trust", "/untrust"):
        t = next((t for t in alle(root) if t["id"] == tid), None)
        if t is None:
            raise ValueError(sprache.t("Diesen Text gibt es nicht mehr."))
        if was == "/untrust":
            _merken("freigaben", root, tid, None)
            _merken("gemeldet", root, tid, t["digest"])          # selbst zurückgenommen: nicht gleich wieder melden
        elif t["digest"] != b.get("digest"):
            raise ValueError(sprache.t("Der Text hat sich gerade geändert. Bitte noch einmal ansehen."))
        else:
            freigeben(root, tid, t["text"])
    elif was:
        raise ValueError(sprache.t("Unbekannte Aktion."))
    return {"texte": alle(root)}
