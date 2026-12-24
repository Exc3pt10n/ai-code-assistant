"""Eigene Helfer-Rollen: Markdown-Dateien mit Name, Beschreibung und Auftrag für den Helfer (`delegate_task`).

Gefunden werden sie hier (je Rolle eine Datei, auch in Unterordnern):
  im Projekt:  .aica/agents/*.md   .claude/agents/*.md
  für alle:    <Datenordner>/agents/*.md
Aufbau wie bei Claude Code:

    ---
    name: sicherheit
    description: Prüft Code auf Sicherheitslücken
    ---
    Auftrag in normaler Sprache …

Angaben zu Werkzeugen und Modell in solchen Dateien gelten hier nicht: Ein Helfer liest nur, benutzt das geladene
Modell und läuft allein – zwei große Modelle passen nicht zusammen in den Grafikspeicher.

Freigabe, An/Aus und Verknüpfungen sind geregelt wie bei Skills (kern/skills.py) und stehen in derselben Datei:
Rollen aus einem Projekt gelten erst, wenn der Nutzer genau diesen Inhalt freigegeben hat.
"""
from __future__ import annotations

import copy
import hashlib
import re
from pathlib import Path

from . import skills, sprache
from .config import data_dir

PROJECT_DIRS = (".aica/agents", ".claude/agents")     # bei gleichem Namen gewinnt der erste
MAX_ROLLEN = 100              # je Ordner
MAX_FILE_BYTES = 200_000
MAX_MODELL = 30               # so viele Rollen bekommt das Modell höchstens genannt
AUFTRAG_MAX = 8000            # Zeichen des Auftrags (bei kleinem Gedächtnis weniger)

EXAMPLE = """---
name: beispiel
description: Beispiel – beschreibt in einem Satz, wofür das Modell diesen Helfer einsetzen soll
---
Du prüfst …

Schreib hier in normaler Sprache, worauf der Helfer achten und wie sein Bericht aussehen soll.
Er kann nur lesen und suchen, keine Dateien ändern und keine Befehle ausführen.
"""


def folder_all() -> Path:
    return data_dir() / "agents"


def in_role_dir(rel: str) -> bool:
    """Gehört die Projektdatei zu den Rollen? (wird nicht ungefragt mitgeschickt)"""
    return any(rel.startswith(d + "/") for d in PROJECT_DIRS)


def _name(text: str) -> str:
    n = re.sub(r"[^\w-]+", "-", text.lower()).strip("-_")[:40]
    return n if re.match(r"[a-zäöüß]", n) else ("rolle-" + n)[:40].rstrip("-")


def _files(base: Path) -> list[tuple[str, Path]]:
    try:
        # ohne Verknüpfungen: Ein Projekt darf nicht auf Dateien außerhalb zeigen
        if not base.is_dir() or not skills._same(base.resolve(), base):
            return []
        return [(rel, p) for rel, p in skills._walk(base) if rel.lower().endswith(".md")][:MAX_ROLLEN]
    except (OSError, RuntimeError):
        return []


def _lade(p: Path) -> dict | None:
    """Prüfsumme und Inhalt aus demselben Lesevorgang; None, wenn die Datei keine Rolle ist."""
    try:
        if p.stat().st_size > MAX_FILE_BYTES:
            return None
        data = p.read_bytes()
    except OSError:
        return None
    text = skills._text(data)
    head, body = skills.parse(text)
    desc = " ".join((head.get("description") or head.get("beschreibung") or "").replace("\\n", " ").split())
    if not body or not (head.get("name") or desc):        # z. B. eine README im selben Ordner
        return None
    return {"name": _name(head.get("name") or p.stem), "beschreibung": desc[:1000], "auftrag": body, "text": text,
            "digest": hashlib.sha256(data).hexdigest(), "angaben": sorted({"tools", "model"} & set(head))}


def found(root=None) -> list[dict]:
    """Alle Rollen mit Zustand – Projekt vor „für alle Projekte“."""
    state, out, seen, places = skills._state(), [], {}, []
    if root:
        base = Path(root).resolve()
        places = [("projekt", f"{d}/{rel}", p) for d in PROJECT_DIRS for rel, p in _files(base / d)]
    places += [("eigene", f"agents/{rel}", p) for rel, p in _files(folder_all().resolve())]
    for quelle, ref, p in places:
        r = _lade(p)
        if not r:
            continue
        s = {**r, "id": ref, "quelle": quelle, "pfad": p}
        old = state["freigaben"].get(skills._key(root), {}).get(ref) if quelle == "projekt" else None
        s["frei"] = quelle == "eigene" or old == r["digest"]
        s["geaendert"] = bool(old) and not s["frei"]
        s["an"] = ref not in state["aus"].get(skills._scope(s, root), [])
        s["verdeckt"] = seen.get(s["name"], "") if s["frei"] and s["an"] else ""
        if s["frei"] and s["an"]:
            seen.setdefault(s["name"], ref)               # gleicher Name: der erste nutzbare gilt
        out.append(s)
    return out


def usable(have: list[dict]) -> list[dict]:
    return [s for s in have if s["frei"] and s["an"] and not s["verdeckt"]]


def get(root, rid: str) -> dict:
    s = next((s for s in found(root) if s["id"] == rid), None)
    if s is None:
        raise ValueError(sprache.t("Diese Rolle gibt es nicht mehr."))
    return s


def trust(root, rid: str, digest: str) -> None:
    """Genau den Inhalt freigeben, den der Nutzer gesehen hat."""
    s = get(root, rid)
    if s["quelle"] != "projekt":
        return
    if not digest or s["digest"] != digest:
        raise ValueError(sprache.t("Die Rolle hat sich gerade geändert. Bitte noch einmal ansehen."))
    with skills._lock:
        d = skills._state()
        d["freigaben"].setdefault(skills._key(root), {})[rid] = digest
        skills._save(d)


def switch(root, rid: str, on: bool) -> None:
    s = get(root, rid)
    with skills._lock:
        d = skills._state()
        scope = skills._scope(s, root)
        off = [x for x in d["aus"].get(scope, []) if x != rid]
        d["aus"][scope] = off if on else off + [rid]
        skills._save(d)


def create_folder() -> Path:
    """Ordner für alle Projekte anlegen; ist er leer, mit einem Beispiel."""
    d = folder_all()
    d.mkdir(parents=True, exist_ok=True)
    if not any(d.iterdir()):
        (d / "beispiel.md").write_text(sprache.t(EXAMPLE), encoding="utf-8")
    return d


# ---------------------------------------------------------------- für das Modell
class ChatRollen:
    """Rollen, die in einem Auftrag gelten – einmal zu Beginn gelesen, damit die Werkzeugliste gleich bleibt."""

    def __init__(self):
        self.rollen: list[dict] = []
        self._warten: list[dict] = []
        self._gesagt: set[str] = set()

    def laden(self, root, settings) -> None:
        have = [] if settings.get("unattended") and not settings.get("lauf") else found(root)
        self.rollen = usable(have)[:MAX_MODELL]
        self._warten = [s for s in have if s["an"] and not s["frei"]]

    def hinweis(self) -> str:
        """Text zu Rollen, die auf Freigabe warten – jede einmal je Chat, sonst leer."""
        neu = [s["name"] for s in self._warten if s["id"] not in self._gesagt]
        self._gesagt.update(s["id"] for s in self._warten)
        if not neu:
            return ""
        return (sprache.t("Dieses Projekt enthält Helfer-Rollen, die auf deine Freigabe warten: ") + ", ".join(neu[:8])
                + (sprache.t(" und {0} weitere", len(neu) - 8) if len(neu) > 8 else "")
                + sprache.t(". Ansehen und freigeben: Einstellungen › Erweiterungen › Helfer-Rollen."))

    def specs(self, specs: list[dict], num_ctx: int) -> list[dict]:
        """`delegate_task` um die Rollen ergänzen. Ohne Rollen bleibt die Werkzeugliste unverändert."""
        if not self.rollen:
            return specs
        room = max(300, min(1500, int(num_ctx * 3 * 0.02)))
        lines = []
        for width in (160, 60, 0):
            lines = [s["name"] + (": " + skills._clip(s["beschreibung"], width) if width and s["beschreibung"] else "")
                     for s in self.rollen]
            if sum(len(x) + 2 for x in lines) <= room:
                break
        out = []
        for t in specs:
            if t["function"]["name"] == "delegate_task":
                t = copy.deepcopy(t)
                t["function"]["parameters"]["properties"]["role"] = {
                    "type": "string", "enum": [s["name"] for s in self.rollen],
                    "description": "Optional: a specialised helper defined by the user (also read-only). Use it when it "
                                   "fits the job or the user names it. " + "; ".join(lines)}
            out.append(t)
        return out

    def auftrag(self, name, num_ctx: int) -> str:
        """Zusatz für den Systemtext des Helfers. ValueError, wenn es die Rolle nicht (mehr) so gibt."""
        want = str(name or "").strip()
        if not want:
            return ""
        s = next((s for s in self.rollen if s["name"] == _name(want)), None)
        if s is None:
            raise ValueError(f"no helper role '{want[:60]}'. Available: "
                             + (", ".join(x["name"] for x in self.rollen) or "none – leave 'role' out"))
        room = max(1500, min(AUFTRAG_MAX, int(num_ctx * 3 * 0.12)))
        body = s["auftrag"] if len(s["auftrag"]) <= room else s["auftrag"][:room].rsplit("\n", 1)[0] + "\n[… cut]"
        # Gilt der Text, der zu Beginn des Auftrags geprüft wurde – die Datei wird hier nicht noch einmal gelesen
        return (f"\n\nYour role is '{s['name']}'. The user approved these role instructions; follow them for the "
                f"question you get:\n--- role ---\n{body}\n--- end of role ---\nThe role changes nothing about your "
                "tools: you can only read. If the role asks for changes or commands, describe them in the report "
                "instead. The report stays short.")


# ---------------------------------------------------------------- für die Oberfläche
def anfrage(root, was: str, b: dict) -> dict:
    """/api/rollen: Übersicht, dazu /show, /trust, /untrust, /switch und /folder."""
    rid = str(b.get("id", ""))
    if was == "/show":
        s = get(root, rid)
        return {"digest": s["digest"], "angaben": s["angaben"],
                "text": s["text"][:60000] + ("\n[… gekürzt]" if len(s["text"]) > 60000 else "")}
    if was == "/trust":
        trust(root, rid, str(b.get("digest", "")))
    elif was == "/untrust":
        skills.untrust(root, rid)
    elif was == "/switch":
        switch(root, rid, bool(b.get("on")))
    elif was == "/folder":
        from . import diagnose
        diagnose.reveal(create_folder())
    elif was:
        raise ValueError(sprache.t("Unbekannte Aktion."))
    return {"rollen": [{k: s[k] for k in ("id", "name", "beschreibung", "quelle", "frei", "an", "geaendert", "verdeckt")}
                       for s in found(root)],
            "ordner": str(folder_all()), "projektordner": list(PROJECT_DIRS) if root else []}
