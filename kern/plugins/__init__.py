"""Plugins: Spezialgebiete wie ioBroker oder SAP, die nur in passenden Projekten mitarbeiten.

Je Plugin ein Unterordner mit `PLUGIN` in der `__init__.py`; was es liefern kann, steht in schnittstelle.py. Geladen wird nur, was in
ORDNER steht und mit AICA ausgeliefert wird (Entscheidung vom 28.12.2026): Ein Plugin läuft mit allen Rechten der App.

Der Rest dieses Moduls ist die Seite des Kerns: Er fragt hier, welche Plugins dabei sind, und kennt keines beim Namen."""
from __future__ import annotations

import importlib
import inspect
from functools import lru_cache
from pathlib import Path

from .. import sprache
from .schnittstelle import Abbruch, Ablauf, App, Baustein, Lage, Nachschlagewerk, Plugin, Pruefung, Stand, Testwerk, Werkzeug, lies_datei  # noqa: F401

ORDNER = ("iobroker", "sap", "vsto", "wordpress", "web", "jssdb")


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
    """Namen aller Werkzeuge, auch ausgeschalteter Plugins; art: nur „aendert“, „testlauf“ oder „fremd“."""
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


def server_liest(settings) -> dict[str, tuple[str, ...]]:
    """Lesende Befehle auf Servern, unabhängig vom offenen Projekt: Der Server hat damit nichts zu tun."""
    return {name: muster for p in angeschaltet(aus(settings)) for name, muster in p.server_liest.items()}


def befehlsregel(command: str, settings) -> tuple[str, str] | None:
    """Strengste Regel eines Plugins für diesen Befehl, auch für Befehle in Anführungszeichen und in $(…)."""
    from .. import guard
    win = guard.os.name == "nt"
    texte = {command, guard.normal(command, win)}
    texte |= {i for t in list(texte) for i in guard._eingesetzt(t, win)}
    funde = [r for p in angeschaltet(aus(settings)) if type(p).befehlsregel is not Plugin.befehlsregel
             for t in sorted(texte) for teil, _ in guard._teile(t, win) if (r := p.befehlsregel(teil, settings))]
    return min(funde, key=lambda r: ("sperren", "fragen", "fremd", "verlangt").index(r[0]), default=None)


def nur_eigene_pruefung(root, rel: str, weg=frozenset()) -> bool:
    return any(p.nur_eigene_pruefung(Path(root), rel.replace("\\", "/")) for p in angeschaltet(weg))


def anwendungen(root, settings) -> list:
    """Anwendungen zum offenen Projekt, die der Nutzer per Schaltfläche öffnet; die Kennung ist über alle Plugins eindeutig."""
    from dataclasses import replace
    return [replace(a, id=f"{p.id}:{a.id}") for p in aktive(root, settings, "anwendungen") for a in p.anwendungen(Path(root))]


# ---------------------------------------------------------------- Befehle mit „/“
def befehle(root, settings) -> list[dict]:
    """Für die Vorschlagsliste, wie befehle.all_commands."""
    return [{"name": b.name, "quelle": "plugin", "plugin": p.name, "modus": "antwort", "beschreibung": b.beschreibung(),
             "argumente": b.argumente()}
            for p in aktive(root, settings, "befehle") for b in p.befehle] if root and not settings.get("messlauf") else []


def _geht_nicht(p: Plugin, root, settings) -> str:
    if settings.get("unattended"):
        return sprache.t("Der Befehl braucht deine Zustimmung und läuft nur in der App.")
    if p.id in aus(settings):
        return sprache.t("Das Plugin {0} ist ausgeschaltet (Einstellungen › Plugins).", p.name)
    return "" if p.passt(Path(root)) else sprache.t("Er gehört zum Plugin {0}, und das passt nicht zu diesem Projekt.", p.name)


def befehl(root, settings, text: str):
    """„/name …“ → (Name, lauf(agent, tid, aufrufe, schritte) → Antwort), None = kein Befehl eines Plugins."""
    from ..befehle import NAME_RE
    if not (m := NAME_RE.match((text or "").strip())) or settings.get("messlauf"):
        return None
    fund = next(((p, b) for p in alle() for b in p.befehle if b.name == m[1].lower()), None)
    if not fund:
        return None

    def lauf(agent, tid, aufrufe, schritte) -> str:
        from ..backends import BackendError
        if grund := _geht_nicht(fund[0], root, settings):        # sonst bekäme das Modell den nackten Befehl und riete
            raise BackendError(sprache.t("/{0} geht hier nicht: {1}", fund[1].name, grund))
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


def auftragsregeln(settings, dateien: list[str], text: str) -> list[str]:
    return [r for p in angeschaltet(aus(settings)) if (r := p.auftragsregeln(dateien, text))]


def neues_projekt(root, settings, dateien: list[str], text: str) -> list[str]:
    if settings.get("work_mode") == "chat" or settings.get("unattended") or settings.get("messlauf"):
        return []
    return [r for p in angeschaltet(aus(settings)) if type(p).neues_projekt is not Plugin.neues_projekt and not p.passt(Path(root))
            and (r := p.neues_projekt(Path(root), dateien, text))]


# ---------------------------------------------------------------- Tests und Programme
def testwerke(weg=frozenset()) -> list[Testwerk]:
    return [t for p in angeschaltet(weg) for t in p.testwerke]


def testwerk(sprache: str) -> Testwerk | None:
    return next((t for t in testwerke() if t.sprache == sprache), None)


def testwerk_von(befehl: str | None) -> Testwerk | None:
    """Gehört dieser Testbefehl einem Plugin?"""
    return next((t for t in testwerke() if t.programm in (befehl or "")), None)


def testbefehl(root: Path, dateien, weg=frozenset()) -> str | None:
    for t in testwerke(weg):
        if any(d.lower().endswith(t.endung) for d in dateien) and t.bereit() and t.hat_tests(root):
            return t.befehl()
    return None


def bausteine(weg=frozenset()) -> list[Baustein]:
    return [b for p in angeschaltet(weg) for b in p.bausteine]


def sprachzeilen(da, punkt, weg=frozenset()) -> list[dict]:
    return [z for p in angeschaltet(weg) for z in p.sprachzeilen(da, punkt)]


def messumgebung() -> dict[str, str]:
    return {k: v for p in alle() for k, v in p.messumgebung().items()}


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
            lies = Stand(root, {rel: v[i] for rel, v in changes.items()})
            return [lint.Issue(p.name, rel, zeile, "", text) for rel, zeile, text in p.befunde(root, lies)]
        out.append((p.name, lint._new_only(stand(1), stand(0))))
    return out


def pruefer(root: Path, changes: dict, zeilen: dict, vertraut: bool, weg=frozenset()) -> list[tuple[str, list]]:
    """Für lint.check, einzelne Dateien und Programme: (Name, neue Probleme)."""
    from .. import lint
    out: dict[str, list] = {}
    da = {rel: v for rel, v in changes.items() if v[1] is not None}
    for p in angeschaltet(weg):
        lauf = Pruefung(root, tuple(da), vertraut)
        for vergleich in p.vergleiche:
            if (r := vergleich(lauf, {rel: v[1] for rel, v in da.items()})) is None:
                continue
            vorher = {rel: v[0] for rel, v in da.items() if v[0] is not None}
            alt = vergleich(lauf, vorher) if r[1] and vorher else None
            out[r[0]] = lint._new_only([lint.Issue(r[0], *f) for f in r[1]], [lint.Issue(r[0], *f) for f in alt[1]] if alt else [])
        if (r := p.pruefprogramm(lauf)) is not None:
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


def vor_aenderung(kasten, rel: str, vorher: str, nachher: str) -> tuple[str, str] | None:
    root, s = kasten.project.root, kasten.settings
    return next((r for p in aktive(root, s, "vor_aenderung") if _angebot(p, root, s)
                 and (r := p.vor_aenderung(App(kasten, p.id), rel, vorher, nachher))), None)


def vor_pull_request(kasten, ablaeufe: list[str]) -> list[tuple[str, str]]:
    root, s = kasten.project.root, kasten.settings
    return [r for p in aktive(root, s, "vor_pull_request") if _angebot(p, root, s) and (r := p.vor_pull_request(App(kasten, p.id), ablaeufe))]


def nach_hochladen(kasten, pull_request: bool) -> list[tuple[str, str]]:
    root, s = kasten.project.root, kasten.settings
    return [r for p in aktive(root, s, "nach_hochladen") if _angebot(p, root, s) and (r := p.nach_hochladen(App(kasten, p.id), pull_request))]


# ---------------------------------------------------------------- Einstellungen
def uebersicht(root, settings) -> dict:
    weg = frozenset(settings.get("plugins_aus") or ())
    return {"projekt": root is not None, "ordner": str(root or ""), "plugins": [
        {"id": p.id, "name": p.name, "beschreibung": p.beschreibung(), "kann": p.kann(), "an": p.id not in weg,
         "auswahl": [{"id": a.id, "name": a.name(), "hilfe": a.hilfe(), "wert": p.wert(settings, a.id), "werte": [[w, t()] for w, t in a.werte]} for a in p.auswahl],
         "passt": root is not None and p.passt(Path(root))} for p in alle()]}


def schalten(settings, plugin_id: str, an: bool) -> None:
    if plugin_id not in {p.id for p in alle()}:
        raise ValueError("unknown plugin")
    weg = set(settings.get("plugins_aus") or ()) - {plugin_id}
    settings.update(plugins_aus=sorted(weg if an else weg | {plugin_id}))


def waehlen(settings, plugin_id: str, auswahl: str, wert: str) -> None:
    p = next((p for p in alle() if p.id == plugin_id), None)
    if not any(a.id == auswahl and wert in [w for w, _ in a.werte] for a in (p.auswahl if p else ())):
        raise ValueError("unknown choice")
    alle_werte = settings.get("plugin_werte") or {}
    settings.update(plugin_werte={**alle_werte, plugin_id: {**(alle_werte.get(plugin_id) or {}), auswahl: wert}})
