"""`/submit`: Aufnahme des Adapters in latest oder stable beantragen. Was dran ist, ergibt sich aus den Listen und npm.

Ohne Modell. Die App prüft die Voraussetzungen, ändert genau einen Eintrag und öffnet den Pull-Request erst nach einem Ja zum vollen
Text."""
from __future__ import annotations

import datetime
import json
import re
import shutil
import urllib.parse

from ... import sprache
from ...github import GitHubError
from ..schnittstelle import Abbruch, Ablauf
from . import aufnahme, dateien, vorpruefung, werkzeuge

TROTZDEM = {"trotzdem", "anyway"}
_FORUM = re.compile(r"https://forum\.iobroker\.net/\S+", re.I)
KOMMENTAR_MAX = 60_000          # GitHub nimmt 65.536 Zeichen
DUMP = "https://github.com/ioBroker/ioBroker.repochecker/blob/master/OBJECTDUMP_de.md"


def _argumente(args: str) -> tuple[str, bool]:
    forum, trotzdem, unbekannt = "", False, []
    for w in args.split():
        if _FORUM.fullmatch(w):
            forum = w
        elif w.lower() in TROTZDEM:
            trotzdem = True
        else:
            unbekannt.append(w)
    if unbekannt:
        raise Abbruch(sprache.t("Das verstehe ich nicht: {0}. Möglich sind die Adresse des Test-Threads im ioBroker-Forum und „trotzdem“.", " ".join(unbekannt)))
    return forum, trotzdem


def submit(ab: Ablauf, args: str) -> str:
    app = ab.app
    forum, trotzdem = _argumente(args)
    name, _, repo = vorpruefung.adapter(app)
    g = app.github()
    if not g.token:
        raise Abbruch(sprache.t("GitHub ist nicht verbunden (⚙ → GitHub)."))
    forum = forum or (m[0].rstrip(").,]>\"'") if (m := _FORUM.search(app.lesen("README.md") if (app.root / "README.md").is_file() else "")) else "")

    def lage():
        ziel = g.repo_info(aufnahme.REPO) or {}
        zweig = ziel.get("default_branch") or "master"
        sha = str(g._req("GET", f"/repos/{aufnahme.REPO}/commits/{urllib.parse.quote(zweig)}")[0]["sha"])
        latest, stable = (app.internet(f"https://raw.githubusercontent.com/{aufnahme.REPO}/{sha}/{d}") for d in (aufnahme.LATEST, aufnahme.STABLE))
        npm = json.loads(app.internet(f"https://registry.npmjs.org/iobroker.{name}", fehlt_ok=True) or "null")
        s = aufnahme.stand(name, aufnahme.liste_lesen(latest), aufnahme.liste_lesen(stable), npm)
        return (zweig, sha, latest, stable, npm, s), {
            "npm": sprache.t("noch nicht auf npm"), "latest": sprache.t("noch nicht in latest"), "stable": sprache.t("in latest, noch nicht in stable"),
            "update": sprache.t("in stable mit {0}, auf npm ist {1}", s.stable, s.npm), "fertig": sprache.t("in latest und stable aktuell")}[s.schritt], ""
    try:
        zweig, sha, latest, stable, npm, s = ab.schritt(sprache.t("Stand im ioBroker-Repository nachsehen"), lage)
        if s.schritt == "npm":
            return sprache.t("**{0} ist noch nicht auf npm.** Das ist die erste Voraussetzung. Veröffentliche den Adapter dort und starte danach `/submit` wieder.", name)
        if s.schritt == "fertig":
            return sprache.t("**Es gibt nichts zu beantragen:** {0} {1} ist in latest und in stable.", name, s.npm)
        if (offen := ab.schritt(sprache.t("Offene Anträge suchen"), lambda: _offener(g, name))):
            return sprache.t("**Für {0} gibt es schon einen offenen Antrag:** [#{1}]({2}). Ein zweiter würde nur stören.", name, offen["number"], offen["html_url"])
        fuer_stable = s.schritt != "latest"
        probleme = []
        if s.zu_jung:
            frei = (datetime.date.today() + datetime.timedelta(days=aufnahme.TAGE_STABLE - s.tage)).strftime("%d.%m.%Y" if sprache.aktuell() == "de" else "%Y-%m-%d")
            probleme.append(sprache.t("Version {0} ist noch keine {1} Tage auf npm, so lange bleibt der Antrag liegen. Besser ab {2}.", s.npm, aufnahme.TAGE_STABLE, frei))
        if s.schritt == "stable" and not forum:
            probleme.append(sprache.t("Für stable wird ein Test-Thread im ioBroker-Forum mit Rückmeldungen von Nutzern verlangt. Gib seine Adresse mit an: `/submit https://forum.iobroker.net/…`"))
        info = g.repo_info(repo) or {}
        voll, haupt = info.get("full_name") or repo, info.get("default_branch") or "main"
        sauber, grund = ab.schritt(sprache.t("ioBroker-Repository-Checker"), lambda: _checker(app, voll, haupt))
        if sauber is None:
            probleme.append(grund)
        elif sauber:
            probleme.append(sprache.t("Der Repository-Checker meldet auf {0} {1} Fehler:", haupt, len(sauber)) + "\n" + "\n".join(f"  - {z}" for z in sauber[:10]))
        if probleme and not trotzdem:
            return (sprache.t("**Noch kein Antrag für {0}.** Das spricht dagegen:", name) + "\n\n" + "\n".join(f"- {p}" for p in probleme)
                    + "\n\n" + sprache.t("Es wurde nichts veröffentlicht. Willst du den Antrag so stellen, hänge „trotzdem“ an `/submit` an."))
        common = json.loads(g.read(voll, "io-package.json", haupt).get("text") or "{}").get("common") or {}
        neu, aenderung, titel = _aenderung(name, voll, haupt, common, latest, stable, npm, s)
    except aufnahme.AufnahmeFehler as e:
        raise Abbruch(sprache.t("Der Antrag passt so nicht: {0}", e)) from None
    except (GitHubError, ValueError) as e:
        raise Abbruch(str(e)) from None
    text = [f"Adapter: https://github.com/{voll}", f"npm: https://www.npmjs.com/package/iobroker.{name} ({s.npm})"]
    if sauber == []:
        text.append(f"Repository checker on `{haupt}`: no errors")
    if forum:
        text.append(f"Forum: {forum}")
    bericht = None if fuer_stable else vorpruefung.letzter(name)
    passt = bool(bericht and bericht["version"] == s.npm and len(bericht["bericht"]) <= KOMMENTAR_MAX)
    try:
        pr = app.pull_request_vorschlagen(
            aufnahme.REPO, aufnahme.STABLE if fuer_stable else aufnahme.LATEST, neu, basis=(zweig, sha),
            zweig=f"{name}-{'stable' if fuer_stable else 'latest'}-{datetime.datetime.now():%Y%m%d-%H%M%S}", titel=titel,
            text="\n".join(f"- {z}" for z in text), aenderung=aenderung, kommentar=bericht["bericht"] if passt else "")
    except GitHubError as e:
        raise Abbruch(sprache.t("Der Antrag ließ sich nicht öffnen: {0}", e)) from None
    if pr is None:
        return sprache.t("Nicht beantragt. Auf GitHub hat sich nichts geändert.")
    out = [sprache.t("**Beantragt:** [{0}]({1}), Pull-Request #{2}.", titel, pr["html_url"], pr["number"])]
    if pr.get("ohne_kommentar"):
        out.append(sprache.t("Der Bericht der Vorprüfung ließ sich nicht anhängen ({0}).", pr["ohne_kommentar"]))
    elif passt:
        offene = len(bericht["funde"])
        out.append(sprache.t("Der Bericht der Vorprüfung hängt als Kommentar daran.") + (" " + sprache.t("Offene Funde darin: {0}.", offene) if offene else ""))
    elif not fuer_stable:
        out.append(sprache.t("Ohne Bericht der Vorprüfung: Für Version {0} gibt es keinen. Er ist freiwillig, `/precheck` erstellt ihn.", s.npm))
    if not fuer_stable:
        out.append(sprache.t("**Das musst du noch tun:** Exportiere die Objekte aus einer Installation mit echtem Gerät und hänge die Datei `{0}.0.json` im Browser an den Pull-Request. "
                             "Ohne sie beginnt die Prüfung nicht ([Anleitung]({1})). Sieh vorher nach, ob private Daten darin stehen.", name, DUMP))
    return "\n\n".join(out)


def _offener(g, name: str):
    q = urllib.parse.quote(f'repo:{aufnahme.REPO} is:pr is:open in:title "{name}"')
    d, _ = g._req("GET", f"/search/issues?q={q}&per_page=30")
    # „sungrow“ ist nicht „sungrow-local“
    treffer = next((p for p in d.get("items") or [] if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", str(p.get("title")), re.I)), None)
    return treffer, f"#{treffer['number']}" if treffer else sprache.t("keine"), ""


def _checker(app, repo: str, zweig: str) -> tuple[tuple[list[str] | None, str], str, str]:
    """(Fehler auf dem Hauptzweig, None = kein Ergebnis; warum es fehlt)"""
    fehlt = sprache.t("Der Repository-Checker lief nicht durch, das Ergebnis fehlt.")
    befehl = dateien.checker_befehl(repo, zweig)
    if not befehl or not shutil.which("npx"):
        return (None, fehlt), sprache.t("Node.js fehlt"), ""
    if werkzeuge.github_prueft_noch(app, repo, zweig):
        return (None, sprache.t("Auf GitHub laufen noch Prüfungen, und der Repository-Checker würde auf sie warten. Starte `/submit` wieder, wenn sie fertig sind.")), \
            sprache.t("GitHub prüft noch"), ""
    _, aus, nein = app.befehl(befehl, 300)
    funde = None if nein else dateien.checker_lesen(aus)
    if funde is None:
        if re.search(r"status code (403|429)", aus):
            fehlt += " " + sprache.t("GitHub hat ihn abgewiesen. Ohne Anmeldung sind dort nur 60 Abfragen je Stunde erlaubt, nach einer Stunde geht es wieder.")
        return (None, fehlt), sprache.t("abgelehnt") if nein else sprache.t("Checker lief nicht durch"), app.verdecken(aus[-3000:])
    return (funde["E"], ""), sprache.t("{0} Fehler, {1} Warnungen, {2} Vorschläge", len(funde["E"]), len(funde["W"]), len(funde["S"])), "\n".join(sum(funde.values(), []))


def _aenderung(name, repo, haupt, common, latest, stable, npm, s) -> tuple[str, str, str]:
    """(neue Liste, Änderung zum Zeigen, Titel)"""
    if s.schritt == "latest":
        neu = aufnahme.in_latest(latest, name, aufnahme.eintrag(name, repo, haupt, common))
        titel = f"Add {name} to latest"
    else:
        neu = aufnahme.in_stable(stable, latest, name, s.npm, npm)
        titel = f"Add {name} {s.npm} to stable" if s.schritt == "stable" else f"Update {name} from {s.stable} to {s.npm} in stable"
    alt = json.loads(latest if s.schritt == "latest" else stable).get(name)
    zeigen = "\n".join(f"+ {z}" for z in json.dumps({name: json.loads(neu)[name]}, indent=2).splitlines()[1:-1])
    return neu, (f"- \"version\": \"{alt['version']}\"\n+ \"version\": \"{s.npm}\"" if alt else zeigen), titel
