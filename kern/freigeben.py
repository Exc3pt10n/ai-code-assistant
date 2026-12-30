"""Versionen freigeben: der Teil des Herausgebers zu `unterschrift.py`.

Der Bau-Lauf legt eine neue Version als Entwurf an, den außer dem Herausgeber niemand installiert. Hier wird der Entwurf
geprüft, auf dem Rechner des Herausgebers unterschrieben und veröffentlicht. Eine Freigabe umfasst alles seit der letzten
veröffentlichten Version, auch mehrere Änderungen auf einmal.

Sichtbar ist das in der App nur, wenn das verbundene GitHub-Konto in das Update-Repository schreiben darf. Der private
Schlüssel liegt im Datenordner, unter Windows mit dem Benutzerkonto verschlüsselt. Der Sicherungscode stellt ihn auf
einem anderen Rechner wieder her.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from pathlib import Path

from . import geheim, github, sprache, unterschrift, updater
from .config import data_dir, privat_schreiben

HOECHSTENS = 60        # so viele Änderungen nennt die Übersicht einzeln
BAU_LAUF = "windows-installer.yml"      # baut auf main jede neue Version und legt den Entwurf an


class FreigabeError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ Schlüssel
def _datei() -> Path:
    return data_dir() / "freigabe.json"


def _pruefteil(roh: bytes) -> str:
    return hashlib.sha256(b"AICA-Sicherungscode" + roh).hexdigest()[:4]


def _privat() -> bytes | None:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        d = None
    klar, ok = geheim.unprotect(d.get("geheim")) if isinstance(d, dict) else ("", False)
    if not ok or not re.fullmatch(r"[0-9a-f]{64}", klar or ""):
        raise FreigabeError(sprache.t("Der Freigabe-Schlüssel auf diesem Rechner ist nicht lesbar. "
                                      "Stelle ihn mit dem Sicherungscode wieder her."))
    return bytes.fromhex(klar)


def vorhanden() -> bool:
    return _datei().exists()


def _ablegen(roh: bytes) -> None:
    gespeichert = geheim.protect(roh.hex())
    if geheim.available() and gespeichert == roh.hex():
        raise FreigabeError(sprache.t("Windows konnte den Schlüssel nicht verschlüsseln. Er wurde nicht gespeichert."))
    privat_schreiben(_datei(), json.dumps({"geheim": gespeichert}))


def anlegen() -> None:
    if vorhanden():
        raise FreigabeError(sprache.t("Auf diesem Rechner gibt es schon einen Freigabe-Schlüssel."))
    if unterschrift.OEFFENTLICH:         # ein zweiter Schlüssel würde nirgends anerkannt
        raise FreigabeError(sprache.t("AICA kennt schon einen Freigabe-Schlüssel. Stelle ihn mit dem Sicherungscode wieder her."))
    _ablegen(secrets.token_bytes(32))


def sicherungscode() -> str:
    roh = _privat()
    if roh is None:
        raise FreigabeError(sprache.t("Auf diesem Rechner gibt es keinen Freigabe-Schlüssel."))
    text = roh.hex() + _pruefteil(roh)
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def wiederherstellen(code: str) -> None:
    text = re.sub(r"[\s-]", "", code or "").lower()
    if not re.fullmatch(r"[0-9a-f]{68}", text) or _pruefteil(bytes.fromhex(text[:64])) != text[64:]:
        raise FreigabeError(sprache.t("Der Sicherungscode ist unvollständig oder enthält einen Tippfehler."))
    roh = bytes.fromhex(text[:64])
    neu = unterschrift.oeffentlich(roh).hex()
    if unterschrift.OEFFENTLICH and neu not in unterschrift.OEFFENTLICH:
        raise FreigabeError(sprache.t("Dieser Sicherungscode gehört zu einem anderen Schlüssel, den AICA nicht kennt."))
    try:
        alt = _privat()
    except FreigabeError:
        alt = None                       # unlesbar, zum Beispiel nach einem neuen Windows-Konto
    if alt not in (None, roh) and (not unterschrift.OEFFENTLICH or unterschrift.oeffentlich(alt).hex() in unterschrift.OEFFENTLICH):
        raise FreigabeError(sprache.t("Auf diesem Rechner gibt es schon einen Freigabe-Schlüssel."))
    _ablegen(roh)


# ------------------------------------------------------------------------------------------------ Entwurf
def darf(gh: github.GitHub, repo: str) -> bool:
    """Schreibrecht im Update-Repository. Ohne klare Auskunft: nein."""
    if not gh.token:
        return False
    try:
        daten, _ = gh._req("GET", f"/repos/{repo}")
    except github.GitHubError:
        return False
    return isinstance(daten, dict) and (daten.get("permissions") or {}).get("push") is True


def _entwurf(gh: github.GitHub, repo: str) -> dict | None:
    """Der neueste Entwurf vX.Y.Z, der neuer ist als die letzte veröffentlichte Version."""
    alle, _ = gh._req("GET", f"/repos/{repo}/releases?per_page=50")
    alle = [r for r in alle if isinstance(r, dict) and re.fullmatch(r"v\d+\.\d+\.\d+", str(r.get("tag_name")))]
    offen = max((r for r in alle if r.get("draft")), key=lambda r: updater.parse_version(r["tag_name"]), default=None)
    fertig = max((updater.parse_version(r["tag_name"]) for r in alle if not r.get("draft") and not r.get("prerelease")),
                 default=(0,))
    return offen if offen and updater.parse_version(offen["tag_name"]) > fertig else None


def wartet(gh: github.GitHub, repo: str) -> str | None:
    """Nummer der Version, die auf eine Freigabe wartet."""
    r = _entwurf(gh, repo)
    return r["tag_name"].lstrip("v") if r else None


def bau_gescheitert(gh: github.GitHub, repo: str) -> dict | None:
    """Der neueste Bau-Lauf auf main, wenn er scheiterte oder abgebrochen wurde. Dann fehlt der Entwurf, und ohne Hinweis sähe
    es so aus, als gäbe es keine neue Version. Läuft schon der nächste, ist das überholt. Keine Auskunft von GitHub: None."""
    try:
        daten, _ = gh._req("GET", f"/repos/{repo}/actions/workflows/{BAU_LAUF}/runs?branch=main&per_page=1")
        lauf = next(iter(daten.get("workflow_runs") or []), None) if isinstance(daten, dict) else None
        if not lauf or lauf.get("status") != "completed" or lauf.get("conclusion") in ("success", "skipped", "neutral"):
            return None
        out = {"url": str(lauf.get("html_url") or ""), "abgebrochen": lauf.get("conclusion") == "cancelled", "version": ""}
    except github.GitHubError:
        return None
    try:
        datei, _ = gh._req("GET", f"/repos/{repo}/contents/kern/__init__.py?ref={lauf.get('head_sha')}")
        out["version"] = updater.version_in({"kern/__init__.py": base64.b64decode(datei["content"])}) or ""
    except (github.GitHubError, KeyError, TypeError, ValueError):
        pass                             # dann eben ohne Nummer
    return out


def _anhang(release: dict, name: str) -> dict | None:
    return next((a for a in release.get("assets") or [] if a.get("name") == name), None)


def _pruefen(gh: github.GitHub, repo: str, r: dict) -> dict:
    """Passt der Entwurf zum Quelltext auf GitHub? Vergleicht jede Programmdatei selbst mit den Prüfsummen."""
    version, commit = r["tag_name"].lstrip("v"), str(r.get("target_commitish") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise FreigabeError(sprache.t("Der Entwurf nennt keinen festen Stand."))
    info, _ = gh._req("GET", f"/repos/{repo}")
    zweig = info.get("default_branch") or "main"
    lage, _ = gh._req("GET", f"/repos/{repo}/compare/{zweig}...{commit}")
    if lage.get("status") not in ("identical", "behind"):
        raise FreigabeError(sprache.t("Der Stand des Entwurfs gehört nicht zum Zweig {0}.", zweig))
    anhang = _anhang(r, updater.PRUEFSUMMEN)
    if not anhang:
        raise FreigabeError(sprache.t("Dem Entwurf liegen keine Prüfsummen bei."))
    summen, _ = gh._req("GET", f"/repos/{repo}/releases/assets/{int(anhang['id'])}", accept="application/octet-stream")
    liste = updater.summen_lesen(summen)
    dateien = updater.programmdateien(updater._request(f"{gh.api}/repos/{repo}/zipball/{commit}", gh.token, timeout=120))
    if updater.version_in(dateien) != version or not updater.summen_passen(liste, dateien):
        raise FreigabeError(sprache.t("Der Entwurf passt nicht zum Quelltext auf GitHub. Gib ihn nicht frei."))
    for a in r.get("assets") or []:      # das Installationsprogramm: GitHub nennt die Prüfsumme der abgelegten Datei
        if str(a.get("name")).endswith(".exe") and a.get("digest") != f"sha256:{liste.get(a['name'])}":
            raise FreigabeError(sprache.t("Das Installationsprogramm passt nicht zu den Prüfsummen. Gib den Entwurf nicht frei."))
    return {"version": version, "commit": commit, "summen": summen, "pruefwert": hashlib.sha256(summen).hexdigest()}


def _letzte_freigabe(gh: github.GitHub, repo: str) -> tuple[str, str]:
    """(Version, Stand), ab dem die Übersicht vergleicht: die neueste veröffentlichte Version mit gültiger Unterschrift. Der
    Stand kommt aus der Unterschrift und nicht vom Tag, denn der lässt sich auf GitHub verschieben."""
    if not unterschrift.OEFFENTLICH:
        letzte, _ = updater.latest_release(repo, gh.token, gh.api)
        return letzte, letzte
    alle, _ = gh._req("GET", f"/repos/{repo}/releases?per_page=50")
    fertig = [r for r in alle if isinstance(r, dict) and not r.get("draft") and re.fullmatch(r"v\d+\.\d+\.\d+", str(r.get("tag_name")))]
    for r in sorted(fertig, key=lambda r: updater.parse_version(r["tag_name"]), reverse=True):
        summen, beleg = _anhang(r, updater.PRUEFSUMMEN), _anhang(r, unterschrift.DATEI)
        if not summen or not beleg:
            continue
        roh = [gh._req("GET", f"/repos/{repo}/releases/assets/{int(a['id'])}", accept="application/octet-stream")[0] for a in (beleg, summen)]
        roh = [x if isinstance(x, bytes) else json.dumps(x).encode() for x in roh]
        if commit := unterschrift.freigegeben(roh[0], r["tag_name"].lstrip("v"), roh[1]):
            return r["tag_name"], commit
    raise FreigabeError(sprache.t("Keine veröffentlichte Version trägt deine Unterschrift. AICA kann deshalb nicht zeigen, was sich "
                                  "seither geändert hat."))


def uebersicht(gh: github.GitHub, repo: str) -> dict:
    """Alles für die Karte in den Einstellungen."""
    if not darf(gh, repo):
        return {"darf": False}
    out: dict = {"darf": True, "schluessel": vorhanden(), "aktiv": bool(unterschrift.OEFFENTLICH), "entwurf": None,
                 "bau": bau_gescheitert(gh, repo)}
    try:
        if roh := _privat():
            out["oeffentlich"] = unterschrift.oeffentlich(roh).hex()
            out["bekannt"] = out["oeffentlich"] in unterschrift.OEFFENTLICH
    except FreigabeError as e:
        out["fehler"] = str(e)
    r = _entwurf(gh, repo)
    if not r:
        return out
    entwurf: dict = {"version": r["tag_name"].lstrip("v")}
    out["entwurf"] = entwurf
    try:
        p = _pruefen(gh, repo, r)
        entwurf |= {"commit": p["commit"], "pruefwert": p["pruefwert"]}
        letzte, ab = _letzte_freigabe(gh, repo)
        v, _ = gh._req("GET", f"/repos/{repo}/compare/{ab}...{p['commit']}")
        if v.get("status") not in ("ahead", "identical"):
            raise FreigabeError(sprache.t("Der Entwurf baut nicht auf der letzten freigegebenen Version auf. Gib ihn nicht frei."))
        commits = v.get("commits") or []
        entwurf |= {"seit": letzte, "anzahl": v.get("total_commits") or len(commits), "url": v.get("html_url") or "",
                    "aenderungen": [str((c.get("commit") or {}).get("message") or "").split("\n")[0][:160]
                                    for c in reversed(commits[-HOECHSTENS:])]}
    except (FreigabeError, updater.UpdateError) as e:
        entwurf["fehler"] = str(e)
    return out


def freigeben(gh: github.GitHub, repo: str, version: str, commit: str, pruefwert: str) -> str:
    """Genau den angezeigten Entwurf unterschreiben und veröffentlichen."""
    roh = _privat()
    if roh is None:
        raise FreigabeError(sprache.t("Auf diesem Rechner gibt es keinen Freigabe-Schlüssel."))
    if unterschrift.oeffentlich(roh).hex() not in unterschrift.OEFFENTLICH:
        raise FreigabeError(sprache.t("AICA kennt diesen Schlüssel noch nicht. Er muss erst in eine Version aufgenommen werden."))
    if not darf(gh, repo):
        raise FreigabeError(sprache.t("Dein GitHub-Konto darf hier nichts veröffentlichen."))
    r = _entwurf(gh, repo)
    p = _pruefen(gh, repo, r) if r else None
    if not p or (p["version"], p["commit"], p["pruefwert"]) != (version, commit, pruefwert):
        raise FreigabeError(sprache.t("Der Entwurf hat sich inzwischen geändert. Sieh ihn dir bitte noch einmal an."))
    if alt := _anhang(r, unterschrift.DATEI):            # Rest eines abgebrochenen Versuchs
        gh._req("DELETE", f"/repos/{repo}/releases/assets/{int(alt['id'])}")
    gh._req("POST", f"{gh.ablage}/repos/{repo}/releases/{int(r['id'])}/assets?name={unterschrift.DATEI}",
            unterschrift.freigabe(roh, version, commit, p["summen"]))
    gh._req("PATCH", f"/repos/{repo}/releases/{int(r['id'])}", {"draft": False, "make_latest": "true"})
    return version
