"""`/updates`: die offenen Pull-Requests von Dependabot und Renovate auf einen Blick, und die fertig geprüften auf Wunsch zusammen mergen.

Ohne Modell: Die App liest Stand und Prüfungen von GitHub. Gemergt wird nur, was der Nutzer auf der Karte ankreuzt, einer nach dem
anderen und genau der gezeigte Stand. Zur Auswahl steht nur, was grün geprüft ist, keine Konflikte hat und ausschließlich vom Bot stammt."""
from __future__ import annotations

import json
import re

from . import prwache, sprache
from .github import GitHubError

NAME = "updates"
BOTS = {"dependabot[bot]", "renovate[bot]"}
MAX_PRS = 25
MAX_COMMITS = 250                                    # mehr nennt GitHub nicht: Dann ist nicht alles zu sehen
_VON_BIS = re.compile(r"(?i)\bfrom v?(\d[\w.+-]*) to v?(\d[\w.+-]*)")


def grosser_sprung(titel: str, text: str) -> bool | None:
    """Neue Hauptversion? None: Es steht nirgends. Bei Gruppen zählt jedes Paket, das die Beschreibung nennt."""
    paare = _VON_BIS.findall(titel) or _VON_BIS.findall(text.replace("`", ""))
    if not paare:
        return None
    def haupt(v):
        teile = re.findall(r"\d+", v)
        return teile[:2] if teile and teile[0] == "0" else teile[:1]        # bei 0.x darf schon die zweite Stelle etwas brechen
    return any(haupt(a) != haupt(b) for a, b in paare)


def offene(g, full: str) -> list[dict]:
    """Offene Pull-Requests der Bots aus diesem Repository, älteste zuerst."""
    alle = [p for p in g._alle_seiten(f"/repos/{full}/pulls?state=open") if (p.get("user") or {}).get("login") in BOTS
            and ((p["head"].get("repo") or {}).get("full_name") or "").lower() == full.lower()]
    return sorted(alle, key=lambda p: p["number"])


def nur_vom_bot(g, full: str, nr: int) -> bool:
    """Stammt jeder Commit nachweislich vom Bot? Hat jemand etwas dazugelegt, gehört der Pull-Request einzeln angesehen.
    Der Autor allein beweist nichts: GitHub liest ihn aus der E-Mail-Adresse im Commit, und die kann jeder eintragen. Darum zählt nur eine
    gültige Unterschrift des Bots oder von GitHub selbst (web-flow), nicht die eines anderen."""
    def echt(c: dict) -> bool:
        return ((c.get("author") or {}).get("login") in BOTS and (c.get("committer") or {}).get("login") in BOTS | {"web-flow"}
                and ((c.get("commit") or {}).get("verification") or {}).get("verified") is True)
    commits = g._alle_seiten(f"/repos/{full}/pulls/{nr}/commits")
    return 0 < len(commits) < MAX_COMMITS and all(map(echt, commits))


def lage(s: dict, bot: bool) -> tuple[str, str]:
    """(„bereit“ oder „wartet“ oder „nein“, was los ist) – streng: Was nicht sicher grün ist, steht nicht zur Auswahl."""
    if s["konflikt"]:
        return "nein", sprache.t("hat Konflikte")
    if s["rot"]:
        return "nein", sprache.t("rot: {0}", ", ".join(prwache._line(x, 60) for x in s["rot"][:3]))
    if s["draft"]:
        return "nein", sprache.t("ist ein Entwurf")
    if s["aenderungen"]:
        return "nein", sprache.t("jemand verlangt Änderungen")
    if s["offen"]:
        return "wartet", sprache.t("Prüfungen laufen noch")
    if not s["bekannt"]:
        return "nein", sprache.t("Prüfungen nicht lesbar")
    if not s["gruen"]:
        return "nein", sprache.t("keine grüne Prüfung")
    if not bot:
        return "nein", sprache.t("enthält Commits, die nicht nachweislich vom Bot sind")
    if s["gesperrt"]:
        return "nein", sprache.t("GitHub sperrt das Mergen")
    return "bereit", sprache.t("Prüfungen grün")


def _zelle(text: str) -> str:
    return prwache._line(text, 120).replace("|", "\\|").replace("`", "'").replace("[", "(").replace("]", ")")


def ausfuehren(agent, full: str, g) -> str:
    titel = f"## {sprache.t('Updates von Dependabot und Renovate')}\n\n"
    if not full or not g.token:
        return titel + sprache.t("Dafür muss das Projekt auf GitHub liegen und GitHub verbunden sein (Einstellungen › GitHub).")
    alle = offene(g, full)
    if not alle:
        return titel + sprache.t("In {0} ist kein Pull-Request von Dependabot oder Renovate offen.", full)
    zeilen, bereit = [], {}
    for p in alle[:MAX_PRS]:
        if agent.toolbox.should_stop():
            break
        nr, name = p["number"], _zelle(p.get("title") or "")
        gross = grosser_sprung(p.get("title") or "", p.get("body") or "")
        try:
            s = g.pr_stand(full, nr)
            art, was = lage(s, nur_vom_bot(g, full, nr))
        except GitHubError as e:
            art, was, s = "nein", _zelle(str(e)), None
        sprung = sprache.t("neue Hauptversion") if gross else sprache.t("unklar") if gross is None else sprache.t("klein")
        zeilen.append(f"| [#{nr}]({g.web}/{full}/pull/{nr}) | {name} | {sprung} | {_zelle(was)} |")
        if art == "bereit":
            bereit[f"#{nr} {name}"[:110]] = (nr, s, gross)
    out = [f"| | {sprache.t('Update')} | {sprache.t('Sprung')} | {sprache.t('Stand')} |\n|---|---|---|---|\n" + "\n".join(zeilen)]
    if len(alle) > MAX_PRS:
        out.append(sprache.t("Angesehen sind die ältesten {0} von {1}.", MAX_PRS, len(alle)))
    if not bereit:
        return titel + "\n\n".join([*out, sprache.t("Zum Mergen ist gerade keiner bereit.")])
    if agent.settings.get("unattended") or agent.settings.get("work_mode") == "chat":
        return titel + "\n\n".join([*out, sprache.t("Bereit zum Mergen: {0}. Hier wird nichts gemergt.", len(bereit))])
    frage = sprache.t("Welche Updates in {0} soll AICA jetzt mergen? Das ändert den Hauptzweig auf GitHub und kann dort ein Release auslösen.", full)
    optionen = [{"label": k, "description": sprache.t("Neue Hauptversion, sieh dir vorher die Änderungsliste an") if gross else
                 sprache.t("Größe des Sprungs unklar") if gross is None else sprache.t("Prüfungen grün, kleiner Sprung")} for k, (_, _, gross) in bereit.items()]
    try:
        antwort = json.loads(agent.toolbox.ask("question", {"questions": [{"question": frage, "multi": True, "options": optionen}]}))
    except (TypeError, ValueError):
        antwort = []
    while isinstance(antwort, list) and antwort and isinstance(antwort[0], list):
        antwort = antwort[0]
    gewaehlt = [k for k in bereit if isinstance(antwort, list) and k in antwort]        # nur genau diese Beschriftungen, kein freier Text
    if not gewaehlt:
        return titel + "\n\n".join([*out, sprache.t("Nichts ausgewählt, es wurde nichts gemergt.")])
    gut, schlecht = [], []
    for k in gewaehlt:
        nr, alt, _ = bereit[k]
        if agent.toolbox.should_stop():
            schlecht.append(f"- #{nr}: {sprache.t('abgebrochen')}")
            continue
        try:
            if was := g.merge_abweichung(alt, g.pr_stand(full, nr)):
                schlecht.append(f"- #{nr}: {_zelle(was)}")
                continue
            g.mergen(full, nr, alt["sha"], alt["art"])
            gut.append(f"#{nr}")
        except GitHubError as e:
            schlecht.append(f"- #{nr}: {_zelle(str(e))}")
    if gut:
        out.append(sprache.t("**Gemergt:** {0}. Dein lokaler Hauptzweig ist noch auf dem alten Stand.", ", ".join(gut)))
        if len(gut) > 1:
            out.append(sprache.t("Jedes Update war einzeln geprüft, zusammen noch nicht. Sieh nach, ob die Prüfungen auf dem Hauptzweig grün bleiben."))
    if schlecht:
        out.append(sprache.t("**Nicht gemergt:**") + "\n" + "\n".join(schlecht)
                   + "\n\n" + sprache.t("Der Bot bringt solche Pull-Requests meist selbst auf den neuen Stand. Danach hilft `/updates` noch einmal."))
    return titel + "\n\n".join(out)
