"""Plugins: Spezialgebiete wie ioBroker oder SAP, die nur in passenden Projekten mitarbeiten.

Je Plugin ein Unterordner mit `PLUGIN` in der `__init__.py`; was es liefern kann, steht in schnittstelle.py. Geladen wird nur, was in
ORDNER steht und mit AICA ausgeliefert wird (Entscheidung vom 28.12.2026): Ein Plugin läuft mit allen Rechten der App.

Der Rest dieses Moduls ist die Seite des Kerns: Er fragt hier, welche Plugins dabei sind, und kennt keines beim Namen."""
from __future__ import annotations

import importlib
import inspect
from functools import lru_cache
from pathlib import Path

from .schnittstelle import Abbruch, Ablauf, App, Lage, Nachschlagewerk, Plugin, Pruefung, Werkzeug, lies_datei

ORDNER = ("iobroker", "sap", "vsto")


@lru_cache(maxsize=1)
def alle() -> tuple[Plugin, ...]:
    return tuple(importlib.import_module(f"{__name__}.{o}").PLUGIN for o in ORDNER)


def aus(settings) -> frozenset[str]:
    """Ausgeschaltete Plugins. Messläufe nehmen immer alle, sonst wären ihre Werte nicht vergleichbar."""
    return frozenset() if settings.get("messlauf") else frozenset(settings.get("plugins_aus") or ())


def angeschaltet(weg=frozenset()) -> list[Plugin]:
    return [p for p in alle() if p.id not in weg]


def aktive(root, settings, anschluss: str) -> list[Plugin]:
    """Plugins, die diesen Anschluss haben und zum Projekt passen. `passt` kann viele Dateien ansehen, darum erst der Anschluss."""
    return [p for p in angeschaltet(aus(settings)) if getattr(type(p), anschluss) != getattr(Plugin, anschluss) and p.passt(Path(root))]


# ---------------------------------------------------------------- Werkzeuge
def _finde(name: str) -> tuple[Plugin, Werkzeug] | None:
    return next(((p, w) for p in alle() for w in p.werkzeuge if w.name == name), None)


def namen(art: str = "") -> set[str]:
    """Namen aller Werkzeuge, auch ausgeschalteter Plugins; art: nur „aendert“ oder „testlauf“."""
    return {w.name for p in alle() for w in p.werkzeuge if not art or getattr(w, art)}


def anzeige(name: str, angaben: dict) -> str | None:
    fund = _finde(name)
    return fund[1].anzeige(angaben) if fund else None


def werkzeug(kasten, name: str):
    """Aufruf eines Werkzeugs (App schon eingesetzt), None = gibt es nicht oder ist ausgeschaltet."""
    fund = _finde(name)
    if not fund or fund[0].id in aus(kasten.settings):
        return None
    p, w = fund

    def ruf(**angaben):
        return w.lauf(App(kasten, p.id), **angaben)
    sig = inspect.signature(w.lauf)           # ohne „app“, für die Fehlermeldung bei falschen Angaben
    ruf.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:])
    return ruf


def _angebot(p: Plugin, root, settings) -> list[dict]:
    if settings.get("work_mode") == "chat" or settings.get("unattended") or settings.get("messlauf"):
        return []
    return p.angebot(Path(root), settings)


def specs(root, settings) -> list[dict]:
    return [s for p in aktive(root, settings, "angebot") for s in _angebot(p, root, settings)]


# ---------------------------------------------------------------- Befehle mit „/“
def befehle(root, settings) -> list[dict]:
    """Für die Vorschlagsliste, wie befehle.all_commands."""
    return [{"name": b.name, "quelle": "eingebaut", "modus": "antwort", "beschreibung": b.beschreibung(), "argumente": b.argumente()}
            for p in aktive(root, settings, "befehle") for b in p.befehle] if root and not settings.get("messlauf") else []


def befehl(root, settings, text: str):
    """„/name …“ → (Name, lauf(agent, tid, aufrufe, schritte) → Antwort), None = kein Befehl eines Plugins."""
    from ..befehle import NAME_RE
    if not (m := NAME_RE.match((text or "").strip())) or settings.get("messlauf") or settings.get("unattended"):
        return None
    fund = next(((p, b) for p in aktive(root, settings, "befehle") for b in p.befehle if b.name == m[1].lower()), None)
    if not fund:
        return None

    def lauf(agent, tid, aufrufe, schritte) -> str:
        from ..backends import BackendError
        try:
            return fund[1].lauf(Ablauf(agent, fund[0].id, tid, aufrufe, schritte), (m[2] or "").strip())
        except Abbruch as e:
            raise BackendError(str(e)) from None
    return fund[1].name, lauf


# ---------------------------------------------------------------- Texte für das Modell
def _lage(p: Plugin, root, settings) -> Lage:
    return Lage(Path(root), settings, frozenset(s["function"]["name"] for s in _angebot(p, root, settings)))


def anweisungen(root, settings) -> str:
    return "".join(p.anweisung(_lage(p, root, settings)) for p in aktive(root, settings, "anweisung"))


def hinweise(root, settings, text: str) -> str:
    return "".join(p.hinweis(_lage(p, root, settings), text) for p in aktive(root, settings, "hinweis"))


def sprachregeln(settings, dateien: list[str], lies, sql_dialekt: str | None) -> str:
    return "".join(p.sprachregeln(dateien, lies, sql_dialekt) for p in angeschaltet(aus(settings)))


# ---------------------------------------------------------------- Nachschlagen
def werke(weg=frozenset()) -> list[Nachschlagewerk]:
    return [w for p in angeschaltet(weg) for w in p.werke]


# ---------------------------------------------------------------- Prüfen und Hochladen
def pruefen(root: Path, changes: dict, weg=frozenset()) -> list[tuple[str, list]]:
    """Für lint.check, Zusammenhänge zwischen Dateien: je betroffenem Plugin (Name, neue Probleme)."""
    from .. import lint
    out = []
    for p in angeschaltet(weg):
        if not any(p.betrifft(rel) for rel in changes) or not p.passt(root):
            continue

        def stand(i: int) -> list:
            def lies(rel: str) -> str | None:
                if rel not in changes:
                    return lies_datei(root, rel)
                text = changes[rel][i]
                return text.replace("\r\n", "\n").removeprefix("\ufeff") if text is not None else None
            return [lint.Issue(p.name, rel, zeile, "", text) for rel, zeile, text in p.befunde(root, lies)]
        out.append((p.name, lint._new_only(stand(1), stand(0))))
    return out


def pruefer(root: Path, changes: dict, zeilen: dict, vertraut: bool, weg=frozenset()) -> list[tuple[str, list]]:
    """Für lint.check, einzelne Dateien und Programme: (Name, neue Probleme)."""
    from .. import lint
    out: dict[str, list] = {}
    da = {rel: v for rel, v in changes.items() if v[1] is not None}
    for p in angeschaltet(weg):
        if (r := p.pruefprogramm(Pruefung(root, tuple(da), vertraut))) is not None:
            out[r[0]] = [i for f in r[1] if lint._in_changes(i := lint.Issue(r[0], *f), zeilen)]
        for rel, (alt, neu) in da.items():
            if lint._is_selftest(rel) or not (name := p.dateipruefung(root, rel, neu)):
                continue

            def stand(text: str | None) -> list:
                return [lint.Issue(name, rel, zeile, "", t) for zeile, t in p.dateifehler(rel, text)] if text is not None else []
            nachher = stand(neu)
            out.setdefault(name, []).extend(lint._new_only(nachher, stand(alt)) if nachher else [])
    return list(out.items())


def pruefbefehl(root, settings) -> str | None:
    """Befehl zum Übersetzen, wenn das Projekt keine Tests hat und der Kern keinen kennt."""
    return next((b for p in aktive(root, settings, "pruefbefehl") if (b := p.pruefbefehl(Path(root)))), None)


def nach_hochladen(kasten, pull_request: bool) -> list[tuple[str, str]]:
    root, s = kasten.project.root, kasten.settings
    return [r for p in aktive(root, s, "nach_hochladen") if _angebot(p, root, s) and (r := p.nach_hochladen(App(kasten, p.id), pull_request))]


# ---------------------------------------------------------------- Einstellungen
def uebersicht(root, settings) -> dict:
    weg = frozenset(settings.get("plugins_aus") or ())
    return {"projekt": root is not None, "plugins": [
        {"id": p.id, "name": p.name, "beschreibung": p.beschreibung(), "kann": p.kann(), "an": p.id not in weg,
         "passt": root is not None and p.passt(Path(root))} for p in alle()]}


def schalten(settings, plugin_id: str, an: bool) -> None:
    if plugin_id not in {p.id for p in alle()}:
        raise ValueError("unknown plugin")
    weg = set(settings.get("plugins_aus") or ()) - {plugin_id}
    settings.update(plugins_aus=sorted(weg if an else weg | {plugin_id}))
