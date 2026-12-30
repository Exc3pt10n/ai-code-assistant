"""Add-in in echtem Office laden (`try_addin`): vollständig bauen, Excel oder Word unsichtbar starten, nachsehen, ob es geladen ist.

Ein voller Build trägt das Add-in unter dem Namen in Windows ein, unter dem auch die ausgelieferte Fassung eingetragen ist. Darum merkt sich
die Probe diesen Eintrag vorher und stellt ihn danach wieder her. Gebaut wird in einen eigenen Ordner, `bin` bleibt, wie es ist."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from ... import sprache
from ..schnittstelle import ergebnis
from . import addin

PROGRAMME = ("Excel", "Word")                       # Outlook und PowerPoint laufen nur einmal: Das wäre das Fenster des Nutzers
EINTRAG = r"Software\Microsoft\Office\{0}\Addins\{1}"
# Hier merkt sich Windows Add-ins, die von diesem Ordner aus geladen wurden
SPUREN = (r"Software\Microsoft\VSTO\Security\Inclusion", r"Software\Microsoft\VSTO\SolutionMetadata", r"Software\Microsoft\VSTA\Solutions")
SEKUNDEN = 180


# ---------------------------------------------------------------- Registrierung (nur HKEY_CURRENT_USER)
def merken(pfad: str) -> dict | None:
    """Schlüssel mit allem darunter; None = gibt es nicht."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pfad) as k:
            unter, werte, _ = winreg.QueryInfoKey(k)
            return {"werte": [winreg.EnumValue(k, i) for i in range(werte)],
                    "unter": {n: merken(f"{pfad}\\{n}") for n in [winreg.EnumKey(k, i) for i in range(unter)]}}
    except OSError:
        return None


def loeschen(pfad: str) -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pfad) as k:
            namen = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return
    for n in namen:
        loeschen(f"{pfad}\\{n}")
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, pfad)


def herstellen(pfad: str, stand: dict | None) -> None:
    """Schlüssel genau auf den gemerkten Stand bringen."""
    import winreg
    if merken(pfad) == stand:
        return
    loeschen(pfad)
    if stand is None:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, pfad) as k:
        for name, wert, art in stand["werte"]:
            winreg.SetValueEx(k, name, 0, art, wert)
    for n, u in stand["unter"].items():
        herstellen(f"{pfad}\\{n}", u)


def spuren_weg(pfad: str, marke: str) -> None:
    """Einträge entfernen, die auf den Ordner der Probe zeigen. Alles andere bleibt."""
    import winreg

    def meint(x) -> bool:
        return marke.casefold() in str(x).replace("/", "\\").replace("%20", " ").casefold()
    stand = merken(pfad)
    if stand is None:
        return
    namen = [name for name, wert, _ in stand["werte"] if meint(name) or meint(wert)]
    # SolutionMetadata: Der Wert nennt den Ordner und zeigt auf einen Unterschlüssel, in dem der Ordner nicht mehr vorkommt
    andere = {str(wert).casefold() for name, wert, _ in stand["werte"] if name not in namen}
    verwaist = {str(wert).casefold() for name, wert, _ in stand["werte"] if name in namen} - andere
    weg = [n for n, u in stand["unter"].items() if n.casefold() in verwaist or u and any(meint(name) or meint(wert) for name, wert, _ in u["werte"])]
    for n in weg:
        loeschen(f"{pfad}\\{n}")
    if namen:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pfad, 0, winreg.KEY_SET_VALUE) as k:
            for name in namen:
                winreg.DeleteValue(k, name)
    if (namen or weg) and merken(pfad) == {"werte": [], "unter": {}}:
        loeschen(pfad)


def _sicherung() -> Path:
    from ...config import data_dir
    return data_dir() / "addin-probe.json"


def sichern(eintrag: str, ordner: str) -> None:
    """Auf die Platte, bevor der Build den Eintrag überschreibt: Wird die App mittendrin beendet, holt ihn der nächste Start der Probe zurück."""
    def lesbar(stand):
        return stand and {"werte": [[n, w.hex() if isinstance(w, bytes) else w, a, isinstance(w, bytes)] for n, w, a in stand["werte"]],
                          "unter": {n: lesbar(u) for n, u in stand["unter"].items()}}
    _sicherung().write_text(json.dumps({"eintrag": eintrag, "ordner": ordner, "stand": lesbar(merken(eintrag))}), encoding="utf-8")


def aufraeumen() -> None:
    """Eintrag wiederherstellen, Spuren und Ordner der letzten Probe entfernen."""
    def echt(stand):
        return stand and {"werte": [(n, bytes.fromhex(w) if roh else w, a) for n, w, a, roh in stand["werte"]],
                          "unter": {n: echt(u) for n, u in stand["unter"].items()}}
    try:
        d = json.loads(_sicherung().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    herstellen(d["eintrag"], echt(d["stand"]))
    for s in SPUREN:
        spuren_weg(s, d["ordner"])
    shutil.rmtree(d["ordner"], ignore_errors=True)
    _sicherung().unlink(missing_ok=True)


# ---------------------------------------------------------------- Probe
def ziel(root) -> list[tuple[str, str, str]]:
    """Add-ins, die sich so prüfen lassen → [(Projektdatei, Programm, Name des Add-ins)]."""
    out = []
    for rel in addin.vsto_projekte(root):
        try:
            p = addin.Projekt(rel, (Path(root) / rel).read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            continue
        programm, name = p.wert("OfficeApplication"), p.wert("AssemblyName")
        if programm in PROGRAMME and re.fullmatch(r"[\w. -]{1,100}", name):
            out.append((rel, programm, name))
    return out


def befehl(exe: str, projekt: Path, ordner: str) -> list[str]:
    return [exe, str(projekt), "-restore", "-t:Build", "-p:Configuration=Debug", f"-p:OutputPath={ordner}\\", "-nologo", "-v:q", "-nr:false"]


def bauen(exe: str, projekt: Path, ordner: str) -> tuple[bool, str]:
    from ... import lint
    aus = lint._run(befehl(exe, projekt, ordner), projekt.parent, timeout=600, konsole=True)
    zeilen = [z.strip() for z in (aus or "").splitlines() if re.search(r"\berror\b", z)]
    gut = aus is not None and not zeilen and any(Path(ordner).glob("*.vsto"))
    if re.search(r"FileNotFoundException.*Microsoft\.VisualStudio\.Tools\.(?:Applications|Office)\.", aus or ""):
        zeilen.insert(0, "The Visual Studio Tools for Office Runtime is missing or damaged on this computer. The user can install it from Microsoft. "
                         "This is not a fault of the project.")
    return gut, "\n".join(dict.fromkeys(zeilen))[:3000] or (aus or "MSBuild did not finish.")[-1500:]


def ausprobieren(app, project: str = ""):
    exe, ziele = addin.msbuild(), ziel(app.root)
    if project:
        ziele = [z for z in ziele if z[0] == project.replace("\\", "/")]
    if exe is None or not ziele:
        return ergebnis("Error: no Excel or Word add-in that can be built on this computer.", sprache.t("Kein passendes Add-in gefunden"), ok=False)
    rel, programm, name = ziele[0]
    if not app.office_da(programm):
        return ergebnis(f"Error: {programm} is not installed on this computer.", sprache.t("{0} ist nicht installiert", programm), ok=False)
    if not app.office_erlaubt(programm, name, rel):
        return ergebnis("The user did not allow this. Nothing was built or started. Say that the add-in was not tried out.", sprache.t("abgelehnt"), ok=False)
    aufraeumen()                                     # falls die letzte Probe mittendrin endete
    ordner = os.path.realpath(tempfile.mkdtemp(prefix="aica-addin-"))
    sichern(EINTRAG.format(programm, name), ordner)
    try:
        gut, aus = bauen(exe, Path(app.root) / rel, ordner)
        if not gut:
            return ergebnis(f"The full build failed, {programm} was not started:\n{app.verdecken(aus)}", sprache.t("Das Add-in lässt sich nicht bauen"), ok=False)
        e = app.im_office(programm, name, SEKUNDEN)
    finally:
        aufraeumen()
    return bericht(programm, name, e)


def bericht(programm: str, name: str, e: dict):
    from ...office import bericht as allgemein
    d = next((x for x in e["ergebnisse"] if x["ergebnis"] == "addin"), None)
    text, _, kurz = allgemein({**e, "ergebnisse": [x for x in e["ergebnisse"] if x is not d]}, SEKUNDEN)
    if d is None:
        return ergebnis(f"{programm} did not get as far as the add-in {name}.\n{text}", kurz, ok=False)
    if d["geladen"]:
        zeile = (f"{programm} loaded the add-in {name} and it is still active after three seconds. This only shows that it starts. Ribbon buttons, "
                 "dialogs and results were not tried out: name them as open for the user.")
        kurz = sprache.t("{0} hat das Add-in geladen", programm)
    elif d["da"]:
        zeile = (f"{programm} knows the add-in {name} but did not load it" + (f": {d['grund']}" if d.get("grund") else ".")
                 + " Usual causes: an exception in Startup or in a field initializer of ThisAddIn, or a missing assembly.")
        kurz = sprache.t("{0} hat das Add-in nicht geladen", programm)
    else:
        zeile, kurz = f"{programm} does not know the add-in {name}, although it was built.", sprache.t("{0} kennt das Add-in nicht", programm)
    return ergebnis("\n".join(x for x in (zeile, text) if x), kurz, ok=bool(d["geladen"]) and not e["abbruch"])
