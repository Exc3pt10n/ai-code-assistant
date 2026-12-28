"""Pull-Request per Nummer prüfen (`/review 674`, `/security 674`) und die Funde auf Wunsch auf GitHub veröffentlichen.

Den Stand holt git in den Objektspeicher; Arbeitsordner und Zweige bleiben, wie sie sind, und nichts aus dem Pull-Request wird
ausgeführt. Geprüft wird mit den festen Schritten aus review.py. Titel und Beschreibung schreiben Fremde, das Modell bekommt sie nicht.
Veröffentlicht werden nur bestätigte Funde, ohne Modell und erst nach einem Ja zum vollen Text."""
from __future__ import annotations

import re

from . import gitchat, github, herkunft, issues, prwache, sprache
from .backends import BackendError
from .github import GitHubError

_PR = r"(?:prs?|pull[ -]?requests?)"
_SAETZE = [re.compile(s, re.I) for s in (
    rf"(?:bitte )?(?:prüfe?|überprüfe?|reviewe?|begutachte)(?: bitte)?(?: den| mal)? {_PR} ?#?(?P<nr>\d{{1,6}})(?P<si> auf sicherheit(?:slücken|sprobleme)?)?(?: bitte)?",
    rf"(?:please )?(?:review|check) (?:the )?{_PR} ?#?(?P<nr>\d{{1,6}})(?P<si> for (?:security|vulnerabilities|security (?:issues|problems)))?(?: please)?")]
_POSTEN = re.compile(
    rf"(?:bitte )?(?:poste?|veröffentliche|schreibe?|sende|schicke?|lade)(?: bitte)? (?:(?:die|diese|alle) (?:funde|ergebnisse)|das (?:code-)?review|den bericht)"
    rf"(?: bitte)?(?: als (?:kommentare?|review))? (?:auf|an|in|nach|zu|unter) (?:github|(?:den|dem|zum)? ?{_PR}(?: ?#?\d{{1,6}})?)(?: hoch)?(?: bitte)?|"
    rf"(?:please )?(?:post|publish|send) (?:(?:the|these|all) (?:findings|results)|the (?:code )?review|the report)(?: as (?:a )?(?:comments?|review))?"
    rf" (?:to|on|in) (?:github|(?:the )?{_PR}(?: ?#?\d{{1,6}})?)(?: please)?", re.I)


def verstehen(text: str) -> str:
    """„Prüfe PR 12“ → „/review #12“, „… auf Sicherheitslücken“ → „/security #12“. Nur ganze, kurze Sätze."""
    satz = " ".join((text or "").split()).rstrip(".! ")
    m = next((m for r in _SAETZE if (m := r.fullmatch(satz))), None)
    return f"/{'security' if m['si'] else 'review'} #{m['nr']}" if m else ""


def posten_verlangt(text: str) -> bool:
    return bool(_POSTEN.fullmatch(" ".join((text or "").split()).rstrip(".! ")))


def ziel(args: str, web: str = "https://github.com") -> tuple[str, int, str] | None:
    """(Repository oder "", Nummer, worauf der Nutzer achten möchte) – None, wenn kein Pull-Request gemeint ist.
    Längere Zahlen ohne „#“ bleiben Commits."""
    m = re.fullmatch(rf"(?:{re.escape(web)}/(?P<a>{issues.NAME})/pull/(?P<n1>\d{{1,9}})(?:[/?#]\S*)?|(?P<b>{issues.NAME})#(?P<n2>\d{{1,9}})|"
                     rf"(?:{_PR} ?)?#(?P<n3>\d{{1,9}})|(?:{_PR} ?)?(?P<n4>\d{{1,6}}))(?:\s+(?P<rest>.*))?", (args or "").strip(), re.I | re.S)
    if not m:
        return None
    nr = int(m["n1"] or m["n2"] or m["n3"] or m["n4"])
    return (m["a"] or m["b"] or "", nr, (m["rest"] or "").strip()) if nr else None


def _lesen(gh, full: str, nr: int) -> dict:
    p, _ = gh._req("GET", f"/repos/{full}/pulls/{int(nr)}")
    kopf, basis = p.get("head") or {}, p.get("base") or {}
    sha, alt = str(kopf.get("sha") or ""), str(basis.get("sha") or "")
    if not re.fullmatch(r"[0-9a-f]{40,64}", sha) or not re.fullmatch(r"[0-9a-f]{40,64}", alt):
        raise GitHubError(sprache.t("Nicht gefunden (oder der Schlüssel hat keinen Zugriff darauf)."), 404)
    return {"repo": full, "number": int(nr), "title": prwache._line(p.get("title"), 200), "url": prwache._url(gh, p.get("html_url")),
            "author": prwache._line((p.get("user") or {}).get("login"), 60) or "?", "sha": sha, "basis_sha": alt,
            "head": prwache._line(kopf.get("ref")), "base": str(basis.get("ref") or ""), "merged": bool(p.get("merged_at") or p.get("merged")),
            "konflikt": p.get("mergeable") is False}


def finden(gh, projekt: str, full: str, nr: int) -> dict:
    """Pull-Request des Projekts; bei einem Fork sonst der des ursprünglichen Repositorys."""
    if full and full.lower() != projekt.lower():
        if full.lower() != issues._ursprung(gh, projekt).lower():
            raise ValueError(sprache.t("Dieser Pull-Request gehört zu {0}, geöffnet ist aber {1}. Öffne zuerst das passende Projekt.", full, projekt))
        return _lesen(gh, full, nr)
    try:
        return _lesen(gh, projekt, nr)
    except github.RateLimited:
        raise
    except GitHubError as e:
        if e.status != 404 or full or not (oben := issues._ursprung(gh, projekt)):
            raise
        return _lesen(gh, oben, nr)


def _holen(gh, root, projekt: str, pr: dict) -> str:
    """Stand des Pull-Requests abrufen → Commit, von dem er abzweigt. Kein Zweig wird angelegt oder gewechselt."""
    remote = "origin" if pr["repo"].lower() == projekt.lower() else f"{gh.web}/{pr['repo']}.git"
    spitze = pr["basis_sha"]
    try:
        gh._git(["fetch", "-q", "--no-tags", remote, f"refs/heads/{pr['base']}"], root, 300)
        if not pr["merged"]:                 # Nach dem Mergen steckt der Pull-Request selbst im Zielzweig: dann gilt der Stand davor
            spitze = gitchat.git(root, "rev-parse", "FETCH_HEAD^{commit}").strip()
    except GitHubError:
        if not pr["merged"]:                 # der Zielzweig eines gemergten Pull-Requests darf inzwischen gelöscht sein
            raise
    gh._git(["fetch", "-q", "--no-tags", remote, f"refs/pull/{pr['number']}/head"], root, 300)
    try:
        return gitchat.git(root, "merge-base", spitze, pr["sha"]).strip()
    except gitchat.GitError:
        raise BackendError(sprache.t("Pull-Request #{0} hat hier keinen gemeinsamen Stand mit {1}. Das Projekt ist vermutlich nur teilweise "
                                     "heruntergeladen (git fetch --unshallow hilft).", pr["number"], pr["base"])) from None


def umfang(agent, args: str):
    """(Umfang, Wunsch des Nutzers) für `/review 674` – None, wenn args keinen Pull-Request nennt."""
    from .review import Umfang, _diff
    root = agent.project.root
    g = agent.toolbox._github()
    z = ziel(args, g.web)
    if not z or args.strip() in agent.project.files:
        return None
    projekt = g.repo_name(root) if gitchat.is_repo(root) else None
    if not projekt:
        if "#" in args or "/pull/" in args:
            raise BackendError(sprache.t("Dieses Projekt liegt nicht auf GitHub."))
        return None
    if agent.settings.get("unattended"):
        raise BackendError(sprache.t("Pull-Requests prüft die App nur, wenn du dabei bist."))
    if not g.token:
        raise BackendError(sprache.t("GitHub ist nicht verbunden (⚙ → GitHub)."))
    try:
        pr = finden(g, projekt, z[0], z[1])
        basis = _holen(g, root, projekt, pr)
        try:
            pr["rot"] = [p["title"] for p in prwache.pruefungen(g, pr["repo"], pr["sha"]) if p["stand"] == "rot"]
        except GitHubError:
            pr["rot"] = []
    except (ValueError, GitHubError) as e:
        raise BackendError(str(e)) from None
    u = Umfang(sprache.t("Pull-Request #{0}", pr["number"]), diff=True, ref=pr["sha"])
    _diff(agent.project, u, basis, pr["sha"])
    pr["neu"] = {(a.pfad, int(m[1])) for a in u.abschnitte for m in re.finditer(r"(?m)^ *(\d+)\+\|", a.text)}
    pr["hier"] = gitchat.git(root, "rev-parse", "HEAD", check=False).strip() == pr["sha"]
    u.pr = pr
    return u, z[2]


def kopf(pr: dict) -> str:
    """Zeilen unter der Überschrift des Berichts."""
    md = issues._md
    t = sprache.t("[{0}]({1}) von {2}, `{3}` nach `{4}`. Geprüft wurde der Stand `{5}` auf GitHub, nicht dein Ordner.", md(pr["title"]) or f"#{pr['number']}",
                  pr["url"], md(pr["author"]), pr["head"].replace("`", "'"), pr["base"].replace("`", "'"), pr["sha"][:7])
    if pr["rot"]:
        t += "\n\n" + sprache.t("**Rote Prüfungen auf GitHub:** {0}", ", ".join(map(md, pr["rot"][:10])))
    if pr["konflikt"] and not pr["merged"]:
        t += "\n\n" + sprache.t("**Konflikte** mit `{0}`: So lässt er sich nicht mergen.", pr["base"].replace("`", "'"))
    return t


def fuss(pr: dict, funde: list) -> str:
    if not funde:
        return ""
    t = sprache.t("Bestätigte Funde auf GitHub veröffentlichen: „Poste die Funde auf GitHub“. Du siehst vorher den ganzen Text.") \
        if any(f.stand == "bestaetigt" for f in funde) else ""
    return (t + " " + (sprache.t("Zum Beheben z. B. schreiben: „Behebe Fund 1“.") if pr["hier"] else
                       sprache.t("Zum Beheben zuerst den Zweig des Pull-Requests öffnen."))).strip()


# ---------------------------------------------------------------- Veröffentlichen
def _text(f) -> str:
    """Text eines Funds für GitHub. „@name“ benachrichtigt dort jemanden, darum mit unsichtbarer Trennung."""
    t = f"**{sprache.t(f.schwere)}:** {f.problem}" + ("\n\n" + sprache.t("Vorschlag: {0}", f.vorschlag) if f.vorschlag else "")
    return t.replace("@", "@\u200b")


def beitrag(pr: dict, funde: list, praefix: str = "", modell: str | None = None) -> tuple[str, list[dict]]:
    """(Text des Reviews, Kommentare an Zeilen). An eine Zeile geht nur, was in einer geänderten Zeile steht; GitHub lehnt anderes ab."""
    kopf_ = sprache.t("Geprüft mit AI Code Assistant (Stand {0}). Jeder Fund wurde in einem zweiten Durchgang am Code nachgeprüft, kann aber "
                      "trotzdem falsch sein.", pr["sha"][:7])
    an, rest = [], []
    for f in funde:
        if (f.pfad, f.zeile) in pr["neu"]:
            an.append({"path": praefix + f.pfad, "line": f.zeile, "side": "RIGHT", "body": _text(f)})
        else:
            rest.append(f"`{praefix}{f.pfad}{':' + str(f.zeile) if f.zeile else ''}`\n{_text(f)}")
    text = "\n\n".join([kopf_, *rest])
    return (herkunft.unter_pr(text, [modell]) if modell else text), an


def _alles(text: str, an: list[dict]) -> str:
    return "\n\n".join([text, *(f"`{k['path']}:{k['line']}`\n{k['body']}" for k in an)])


def posten(agent) -> str:
    """„Poste die Funde auf GitHub“: Rückfrage mit dem vollen Text, dann ein Review ohne Urteil (weder Zustimmung noch Ablehnung)."""
    from . import web
    stand = getattr(agent, "pr_funde", None)
    if agent.settings.get("unattended") or not stand:
        raise BackendError(sprache.t("Prüfe zuerst einen Pull-Request, zum Beispiel mit /review 12."))
    pr, funde = stand["pr"], stand["funde"]
    if not funde:
        return sprache.t("Zu Pull-Request #{0} gibt es keine bestätigten Funde, also nichts zu veröffentlichen.", pr["number"])
    g, root = agent.toolbox._github(), agent.project.root
    praefix = gitchat.git(root, "rev-parse", "--show-prefix", check=False).strip()
    text, an = beitrag(pr, funde, praefix, stand["modell"] if herkunft.an(agent.settings) else None)
    if web.enthaelt_schluessel(_alles(text, an)):
        raise BackendError(sprache.t("Kommentar enthält einen gespeicherten Schlüssel – nicht gesendet"))
    if agent.toolbox.ask("github_action", {"action": "comment", "repo": pr["repo"], "number": pr["number"], "title": pr["title"], "pr": True,
                                           "url": pr["url"], "text": _alles(text, an)}) not in ("ja", "immer"):
        return sprache.t("Nicht veröffentlicht. Auf GitHub hat sich nichts geändert.")
    pfad = f"/repos/{pr['repo']}/pulls/{pr['number']}/reviews"
    try:
        try:
            d, _ = g._req("POST", pfad, {"commit_id": pr["sha"], "event": "COMMENT", "body": text, "comments": an})
        except GitHubError as e:
            if e.status != 422 or not an:
                raise
            an_alt, an = an, []              # eine Zeile passt nicht (mehr) zum Diff: alles in den Text, sonst ginge der ganze Beitrag verloren
            d, _ = g._req("POST", pfad, {"event": "COMMENT", "body": _alles(text, an_alt)})
    except GitHubError as e:
        raise BackendError(str(e)) from None
    agent.pr_funde = None                    # nicht versehentlich zweimal
    n = len(funde)
    return sprache.t("Veröffentlicht: [Review zu Pull-Request #{0}]({1}) mit {2} Fund{3}, davon {4} direkt an der Zeile.", pr["number"],
                     prwache._url(g, d.get("html_url")) or pr["url"], n, "" if n == 1 else "en", len(an))
