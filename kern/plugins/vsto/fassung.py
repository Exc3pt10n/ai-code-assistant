"""Version eines Office-Add-ins und Änderungsliste in einem Schritt.

Bei ClickOnce steht die Version an mehreren Stellen: AssemblyVersion und AssemblyFileVersion, `<ApplicationVersion>` im Add-in und
`<Version>` in Projekten im SDK-Stil daneben. Die vierte Stelle von ApplicationVersion zählt Visual Studio beim Veröffentlichen hoch.
Darum ändert sie sich hier nur zusammen mit einer neuen Version, dann auf 0. Tags setzt dieses Werkzeug nie."""
from __future__ import annotations

import posixpath
import re
import textwrap
from pathlib import Path

from ... import gitchat, sprache
from ..schnittstelle import App, ergebnis, lies_datei
from . import addin

ARTEN = ("major", "minor", "patch")
LISTE = "CHANGELOG.md"
# Reihenfolge der Unterabschnitte; Schlüssel wie im Werkzeug
UEBERSCHRIFT = {"breaking": ("Geändert (inkompatibel)", "Changed (breaking)"), "added": ("Hinzugefügt", "Added"),
                "changed": ("Geändert", "Changed"), "fixed": ("Behoben", "Fixed"), "internal": ("Intern", "Internal")}
_ASSEMBLY = re.compile(r"^(\s*[\[<]\s*assembly\s*:\s*Assembly(?:File)?Version\s*\(\s*\")(\d+(?:\.\d+){1,3})(\")", re.M | re.I)
_APP = re.compile(r"(<ApplicationVersion>\s*)(\d+(?:\.\d+){1,3})(\s*</ApplicationVersion>)")
_VERSION = re.compile(r"(<(?:Version|VersionPrefix|AssemblyVersion|FileVersion)>\s*)(\d+(?:\.\d+){2,3})(\s*</)")
_KOPF = re.compile(r"^## +\[?(?:(unveröffentlicht|unreleased)|v?(\d+\.\d+\.\d+))\]?([^\n]*)$", re.M | re.I)
_DATUM = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}")


def nr(v: str) -> tuple[int, ...]:
    return (*(int(x) for x in re.findall(r"\d+", v)), 0, 0, 0)[:3]


def kurz(v: str) -> str:
    return ".".join(map(str, nr(v)))


# ---------------------------------------------------------------- Wo die Version steht
def _teile(text: str, rel: str) -> list[tuple[re.Match, bool]]:
    """(Fundstelle, ApplicationVersion?) in einer Datei. Fassungen von NuGet-Paketen stehen in PackageReference und zählen nicht."""
    if not rel.lower().endswith(addin.PROJEKT):
        return [(m, False) for m in _ASSEMBLY.finditer(text)]
    ohne = re.sub(r"<!--.*?-->|<ItemGroup\b.*?</ItemGroup>", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    return [(m, True) for m in _APP.finditer(ohne)] + ([(m, False) for m in _VERSION.finditer(ohne)] if addin._SDK.search(text) else [])


def stellen(root: Path, lies=None) -> dict[str, list[tuple[str, bool]]]:
    """{Datei: [(Version, ApplicationVersion?)]} aller Stellen, die zum Add-in gehören, das Add-in zuerst."""
    lies = lies or (lambda rel: lies_datei(root, rel))
    projekte = addin.vsto_projekte(root)
    if not projekte:
        return {}
    alle = {rel: [(m[2], app) for m, app in _teile(t, rel)]
            for rel in addin._dateien(Path(root), (*addin.PROJEKT, "assemblyinfo.cs", "assemblyinfo.vb"), addin.TIEFE + 1) if (t := lies(rel))}
    ordner = [posixpath.dirname(p) for p in projekte]
    eigene = {r: s for r, s in alle.items() if s and any(not o or r.startswith(o + "/") for o in ordner)}
    fassungen = {nr(v) for s in eigene.values() for v, _ in s}
    # Andere Projekte zählen, wenn sie dieselbe Version tragen oder wie das Add-in heißen (Name.Core)
    namen = tuple(posixpath.basename(p).rsplit(".", 1)[0].lower() + "." for p in projekte)
    return eigene | {r: s for r, s in alle.items() if s and r not in eigene and (
        {nr(v) for v, _ in s} & fassungen or posixpath.basename(r).lower().startswith(namen)
        and not re.search(r"\.tests?\.", posixpath.basename(r), re.I))}


def aktuell(orte: dict[str, list[tuple[str, bool]]]) -> str:
    werte = [v for s in orte.values() for v, app in s if not app] or [v for s in orte.values() for v, _ in s]
    return kurz(max(werte, key=nr)) if werte else ""


def setzen(text: str, rel: str, neu: str) -> str:
    for m, app in sorted(_teile(text, rel), key=lambda x: -x[0].start()):
        if nr(m[2]) != nr(neu):
            vierte = app or m[2].count(".") == 3
            text = text[:m.start(2)] + neu + (".0" if vierte else "") + text[m.end(2):]
    return text


def veroeffentlicht(root: Path, liste: str) -> str:
    """Letzte veröffentlichte Version: höchster Tag, sonst der letzte Abschnitt der Änderungsliste mit Datum."""
    try:
        tags = [m[1] for t in gitchat.git(Path(root), "tag", "--list").splitlines() if (m := re.fullmatch(r"v?(\d+\.\d+\.\d+)", t.strip()))]
    except (gitchat.GitError, OSError):
        tags = []
    tags += [m[2] for m in _KOPF.finditer(liste) if m[2] and _DATUM.search(m[3])]
    return max(tags, key=nr, default="")


def ziel(wunsch: str, jetzt: str, basis: str) -> str:
    """Höchstens eine Erhöhung je Veröffentlichung; eine größere Stufe zieht nach (2.0.1 → 2.1.0)."""
    if wunsch not in ARTEN:
        return kurz(wunsch)
    a, b, c = nr(basis or jetzt)
    neu = {"major": (a + 1, 0, 0), "minor": (a, b + 1, 0), "patch": (a, b, c + 1)}[wunsch]
    return ".".join(map(str, max(neu, nr(jetzt)) if basis else neu))


# ---------------------------------------------------------------- Änderungsliste
def _rang(titel: str) -> int:
    return next((i for i, (d, e) in enumerate(UEBERSCHRIFT.values()) if titel.strip().lower() in (d.lower(), e.lower())), 3)


def _zerlegen(block: str) -> tuple[str, list[tuple[str, str]]]:
    vorne, *rest = re.split(r"^### +", block, flags=re.M)
    return vorne.strip("\n"), [(titel.strip(), text.strip("\n")) for titel, _, text in (r.partition("\n") for r in rest)]


def _zusammen(vorne: str, teile: list[tuple[str, str]]) -> str:
    return "\n\n".join([*([vorne] if vorne.strip() else []), *(f"### {t}\n{x}" for t, x in teile if x.strip())])


def _dazu(teile: list[tuple[str, str]], titel: str, text: str) -> list[tuple[str, str]]:
    for i, (t, x) in enumerate(teile):
        if t.lower() == titel.lower():
            return [*teile[:i], (t, (x + "\n" + text).strip("\n")), *teile[i + 1:]]
    i = next((i for i, (t, _) in enumerate(teile) if _rang(t) > _rang(titel)), len(teile))
    return [*teile[:i], (titel, text), *teile[i:]]


def eintragen(text: str, version: str | None, punkte: dict[str, list[str]], basis: str = "") -> str | None:
    """Einträge unter die noch nicht veröffentlichte Version schreiben, was unter „Unveröffentlicht“ stand, wandert mit. version None: es
    gibt noch keine neue, dann dorthin. None, wenn die Liste anders aufgebaut ist."""
    koepfe = list(_KOPF.finditer(text))
    if not koepfe:
        return None
    englisch = bool(re.search(r"^## +\[?unreleased|^### +(?:Added|Fixed|Changed)\b", text, re.M | re.I))
    enden = [k.start() for k in koepfe[1:]] + [len(text)]
    abschnitte = [(k, text[k.end():e]) for k, e in zip(koepfe, enden)]
    frei = next((a for a in abschnitte if a[0][1]), None)
    offen = next((a for a in abschnitte if a[0][2] and not _DATUM.search(a[0][3]) and nr(a[0][2]) > nr(basis)), None) if basis or version else None
    if version is None and offen:
        version = offen[0][2]
    breite = 118 if max(map(len, text.splitlines()), default=0) <= 125 else 0

    def punkt(z: str) -> str:
        return "\n".join(textwrap.wrap(z, breite, initial_indent="- ", subsequent_indent="  ", break_long_words=False,
                                       break_on_hyphens=False)) if breite else "- " + z
    quelle = offen if version else frei
    vorne, teile = _zerlegen(quelle[1]) if quelle else ("", [])
    if version and frei:
        v2, t2 = _zerlegen(frei[1])
        vorne = "\n\n".join(x for x in (vorne, v2) if x.strip())
        for t, x in t2:
            teile = _dazu(teile, t, x)
    for art, zeilen in punkte.items():
        neue = [p for z in zeilen if (p := punkt(z)) not in "\n".join(x for _, x in teile)]
        if neue:
            teile = _dazu(teile, UEBERSCHRIFT[art][englisch], "\n".join(neue))
    inhalt = _zusammen(vorne, teile)
    leer = frei[0][0] if frei else "## [Unreleased]" if englisch else "## [Unveröffentlicht]"
    if version:
        kopf = offen[0][0].replace(offen[0][2], version, 1) if offen else \
            f"## [{version}] – " + ("not released yet" if englisch else "noch nicht veröffentlicht")
        neu = f"{leer}\n\n{kopf}\n\n{inhalt}\n\n"
    else:
        neu = f"{leer}\n\n{inhalt}\n\n"
    weg = {a[0].start() for a in (frei, offen if version else None) if a}
    rest = "".join(k[0] + block for k, block in abschnitte if k.start() not in weg)
    return text[:koepfe[0].start()] + neu + rest.lstrip("\n") if rest else (text[:koepfe[0].start()] + neu).rstrip("\n") + "\n"


def punkte_lesen(changes) -> dict[str, list[str]]:
    out = {}
    for art in UEBERSCHRIFT:
        roh = changes.get(art) if isinstance(changes, dict) else None
        roh = roh if isinstance(roh, (list, tuple)) else str(roh or "").splitlines()
        if zeilen := [z for x in roh if (z := re.sub(r"^\s*[*-]\s+", "", " ".join(str(x).split())))]:
            out[art] = zeilen
    return out


# ---------------------------------------------------------------- Werkzeug und Prüfung
def version_eintragen(app: App, version: str = "", changes=None):
    root = app.root
    orte = stellen(root)
    jetzt = aktuell(orte)
    if not jetzt:
        return ergebnis("Error: no version found in AssemblyInfo or the project files of the add-in.", sprache.t("Version fehlt"), ok=False)
    wunsch = str(version or "").strip().lower().removeprefix("v")
    if wunsch not in (*ARTEN, "", "none") and not re.fullmatch(r"\d+\.\d+\.\d+", wunsch):
        return ergebnis("Error: version must be patch, minor, major, none or an exact version such as 2.1.0.", sprache.t("Version fehlt"), ok=False)
    punkte = punkte_lesen(changes)
    if not punkte:
        return ergebnis("Error: changes is missing. Give at least one entry, written for the users of the add-in.",
                        sprache.t("Text für die Neuerungen fehlt"), ok=False)
    liste = app.lesen(LISTE) if (root / LISTE).is_file() else ""
    basis = veroeffentlicht(root, liste)
    neu = ziel(wunsch, jetzt, basis) if wunsch not in ("", "none") else jetzt
    if nr(neu) < nr(jetzt) or wunsch not in ("", "none") and basis and nr(neu) <= nr(basis):
        return ergebnis(f"Nothing changed: {neu} is not higher than {basis if basis and nr(neu) <= nr(basis) else jetzt}. Installed add-ins "
                        "only update to a higher version.", sprache.t("Version {0} ist zu niedrig", neu), ok=False)
    hinweise = []
    neue = {rel: setzen(app.lesen(rel), rel, neu) for rel in orte} if neu != jetzt or wunsch not in ("", "none") else {}
    offen = nr(neu) > nr(basis) if basis else neu != jetzt
    if liste and (t := eintragen(liste, neu if offen else None, punkte, basis)) is not None:
        neue[LISTE] = t
    else:
        hinweise.append(f"{LISTE} is missing or has no sections like \"## [Unreleased]\", so nothing was added there. Tell the user.")
    if neu == jetzt and wunsch in ARTEN:
        hinweise.append(f"Version {jetzt} is not released yet and already high enough, so it stays.")
    neue = {rel: t for rel, t in neue.items() if t != app.lesen(rel)}
    if not neue:
        return ergebnis(f"Version {neu} is already entered everywhere with these texts. " + " ".join(hinweise), sprache.t("Datei ist schon so"))
    diff = app.schreiben(neue, sprache.t("Version {0}", neu))
    if diff is None:
        return ergebnis("The user rejected this change. Ask what they want instead.", sprache.t("abgelehnt"), ok=False)
    return ergebnis(f"OK, version {jetzt + ' -> ' + neu if neu != jetzt else neu} in {', '.join(neue)}. Do not set a tag, the user does that "
                    f"after publishing. {' '.join(hinweise)}\n{diff[-3000:]}", f"{jetzt} → {neu}" if neu != jetzt else sprache.t("Änderungsliste ergänzt"),
                    diff=diff)


def von_hand(root: Path, rel: str, vorher: str, nachher: str) -> str | None:
    """Neue Version, die diese Änderung von Hand einträgt. Angleichen an eine andere Stelle zählt nicht."""
    if "<<<<<<<" in vorher or not rel.lower().endswith((*addin.PROJEKT, "assemblyinfo.cs", "assemblyinfo.vb")):
        return None
    orte = stellen(root)
    if rel not in orte:
        return None
    alt, neu = ({nr(m[2]) for m, _ in _teile(t, rel)} for t in (vorher, nachher))
    schon = {nr(v) for r, s in orte.items() if r != rel for v, _ in s}
    return max((".".join(map(str, v)) for v in neu - alt - schon if v > max(alt, default=(0, 0, 0))), key=nr, default=None)


def befunde(root: Path, lies) -> list[tuple[str, int, str]]:
    """Stellen mit einer anderen Version als der höchsten."""
    orte = stellen(root, lies)
    if len({nr(v) for s in orte.values() for v, _ in s}) < 2:
        return []
    soll = kurz(max((v for s in orte.values() for v, _ in s), key=nr))
    out = []
    for rel in orte:
        text = lies(rel) or ""
        out += [(rel, text.count("\n", 0, m.start(2)) + 1, f"The version here is {m[2]}, but {soll} elsewhere in this add-in. "
                 "Set versions with addin_version, it changes all places together.") for m, _ in _teile(text, rel) if nr(m[2]) != nr(soll)]
    return out
