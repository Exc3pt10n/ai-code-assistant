"""Pull-Requests beobachten: AICA behält sie im Hintergrund im Blick und meldet sich in der Unterhaltung.

Anders als prwache.py, das nur den Pull-Request des geöffneten Zweigs zeigt, geht das mit jedem Pull-Request, auch in fremden
Repositorys (vom Fork zum Original). Gemeldet werden grüne und rote Prüfungen, Prüfungen, die auf eine Freigabe warten,
Kommentare, Reviews, Konflikte mit dem Zielzweig und das Ende. Nach Merge oder Schließen hört die Beobachtung von selbst auf;
einen Neustart der App übersteht sie.

Je Pull-Request gibt es in der Unterhaltung eine Kachel mit dem aktuellen Stand (_kachel); neue Kommentare bekommen eine eigene.

Das Beobachten braucht kein Modell und liest nur (siehe _Leser). Geschrieben wird allein beim Mergen, wenn der Nutzer den Knopf in
der Kachel drückt und den angezeigten Stand bestätigt (mergen). Kommentare sind fremder Text: Sie werden angezeigt und lösen
nichts aus. „Beheben“ macht daraus einen Auftrag, mit allem Fremden im Anhang (prwache.auftrag).
Rote Prüfungen an eigenen Pull-Requests behebt die App von selbst (Einstellung „pr_beheben“, siehe _nachbessern): je Stand des
Pull-Requests einmal, mit den Rechten, die der Nutzer eingestellt hat, und ohne hochzuladen.
Unveränderte Antworten holt die App mit „If-None-Match“; die zählen bei GitHub nicht zu den Abfragen je Stunde."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
import urllib.parse
from collections import OrderedDict

from . import befehle, github, protokoll, prwache, sprache, zweig
from .config import data_dir, ersetzen, is_free_dir
from .gitchat import GitError, git

ERST_NACH = 15                 # Sekunden nach dem Start der App
TAKT = 10                      # so oft wird nachgesehen, ob eine Beobachtung an der Reihe ist
MAX_AKTIV = 20
MAX_ENDE = 20                  # beendete bleiben so lange in der Liste
MAX_ITEMS = 10                 # Kommentare je Meldung
MAX_ROT = 40                   # rote Prüfungen je Meldung (gleiche mit mehreren Varianten fasst die Oberfläche zusammen)
MAX_TEXT = 700                 # Zeichen je Kommentar in der Meldung
MAX_SELBST = 3                 # so oft bessert die App nach, ohne dass die Prüfungen dazwischen grün waren
MAX_404 = 3                    # so oft hintereinander „nicht gefunden“, dann ist der Pull-Request weg
WENIG_REST = 300               # so wenige Abfragen übrig: seltener fragen
OHNE_PRUEFUNG = 180            # Sekunden: Erst danach gilt ein Stand ohne Prüfungen als „hat keine“, vorher könnten sie noch kommen
NAME = r"[\w.-]+/[\w.-]+"
KACHEL = {"rot", "gruen", "freigabe", "konflikt", "merged", "closed", "weg"}       # steht in der Kachel, alles andere in eigenen Karten


class _Leser(github.GitHub):
    """GitHub nur zum Lesen. Merkt sich Antworten und fragt nur nach Änderungen."""

    def __init__(self, *a):
        super().__init__(*a)
        self.antworten: OrderedDict[str, tuple] = OrderedDict()
        self.rest: int | None = None

    def _req(self, method: str, path: str, body=None, accept: str = "application/vnd.github+json", etag: str = ""):
        if method != "GET":
            raise github.GitHubError("read only")
        alt = self.antworten.get(path)
        try:
            data, h = super()._req("GET", path, accept=accept, etag=alt[0] if alt else "")
            if h.get("ETag"):
                self.antworten[path] = (h["ETag"], data, h)
        except github.Unveraendert as e:
            (_, data, h), kopf = alt, e.headers
        else:
            kopf = h
        if path in self.antworten:
            self.antworten.move_to_end(path)
            while len(self.antworten) > 200:
                self.antworten.popitem(last=False)
        rest = str(kopf.get("X-RateLimit-Remaining") or "")
        self.rest = int(rest) if rest.isdigit() else None
        return data, h


# ---------------------------------------------------------------- Eingaben verstehen
_WAS = r"(?:den |das |the |my |meinen )?(?:pr|pull[ -]?requests?)"
_NR = r"(?:nr\.?|no\.?|nummer|number)"
_REF = rf"(?:https?://\S+|{NAME}#\d+|(?:#|{_NR} ?)?\d+)"
_SAETZE = [re.compile(p, re.I) for p in (
    rf"(?:bitte )?(?:beobachte|überwache)(?: bitte)?(?: {_WAS})?(?: (?P<ref>{_REF}))?(?: bitte)?",
    rf"(?:bitte )?behalte(?: bitte)? {_WAS}(?: (?P<ref>{_REF}))? im (?:auge|blick)",
    rf"(?:please )?(?:watch|monitor)(?: {_WAS})?(?: (?P<ref>{_REF}))?(?: please)?",
    rf"(?:please )?keep an eye on {_WAS}(?: (?P<ref>{_REF}))?",
    rf"(?:kannst|könntest|würdest) du (?:bitte )?{_WAS}(?: (?P<ref>{_REF}))? (?:bitte )?(?:beobachten|überwachen)",
    rf"(?:can|could) you (?:please )?(?:watch|monitor) {_WAS}(?: (?P<ref>{_REF}))?")]
_STOPP = [re.compile(p, re.I) for p in (
    rf"(?:bitte )?(?:beobachte|überwache)(?: bitte)? {_WAS}(?: (?P<ref>{_REF}))? (?:bitte )?nicht (?:mehr|länger|weiter)",
    rf"(?:bitte )?hör(?:e)?(?: bitte)? auf,? {_WAS}(?: (?P<ref>{_REF}))? zu (?:beobachten|überwachen)",
    rf"(?:please )?stop (?:watching|monitoring) {_WAS}(?: (?P<ref>{_REF}))?")]


def verstehen(text: str, root=None) -> dict | None:
    """„/watch 12“ oder „Beobachte PR 12“ → {tun: start|stop|liste, ref}; None, wenn etwas anderes gemeint ist.
    Nur ganze, kurze Sätze: Alles, was mehr verlangt, geht wie bisher an das Modell."""
    text = " ".join((text or "").split())
    if m := re.fullmatch(r"/watch(?: (.*))?", text, re.I):
        if next((c for c in befehle.all_commands(root) if c["name"] == "watch"), {}).get("quelle") != "eingebaut":
            return None                      # der Nutzer hat einen eigenen Befehl mit diesem Namen
        rest = re.sub(r"(?:^| )(?:bitte|please)$|[.!]+$", "", (m.group(1) or "").strip(), flags=re.I)
        if rest.lower() in ("list", "liste"):
            return {"tun": "liste", "ref": ""}
        if s := re.fullmatch(r"(?:stop|stopp|ende|off|aus)(?: (.*))?", rest, re.I):
            return {"tun": "stop", "ref": (s.group(1) or "").strip()}
        return {"tun": "start", "ref": rest}
    satz = text.rstrip(".!? ")
    for r in _STOPP:
        if m := r.fullmatch(satz):
            return {"tun": "stop", "ref": _nummer(m.group("ref"))}
    for r in _SAETZE:
        m = r.fullmatch(satz)
        if m and (m.group("ref") or re.search(r"\b(?:pr|pull[ -]?request)\b", satz, re.I)):
            ref = m.group("ref") or ""
            if not re.search(r"\b(?:pr|pull)\b|#", satz, re.I):
                return None                  # „Beobachte 12“ oder eine andere Adresse meint etwas anderes
            return {"tun": "start", "ref": _nummer(ref)}
    return None


def _nummer(ref: str | None) -> str:
    return re.sub(rf"^{_NR} ?", "", ref or "", flags=re.I)


def zerlegen(ref: str, web: str = "https://github.com") -> tuple[str, int]:
    """(Repository oder "", Nummer oder 0) aus „12“, „#12“, „besitzer/name#12“ oder der Adresse."""
    ref = ref.strip()
    if not ref:
        return "", 0
    m = re.fullmatch(rf"{re.escape(web)}/({NAME})/pull/(\d{{1,9}})(?:[/?#]\S*)?", ref, re.I) \
        or re.fullmatch(rf"({NAME})#(\d{{1,9}})", ref) or re.fullmatch(r"()#?(\d{1,9})", ref)
    if not m or any(t in (".", "..") for t in m.group(1).split("/")) or int(m.group(2)) == 0:
        raise ValueError(sprache.t("Das ist kein Pull-Request. Gib seine Nummer an, zum Beispiel 12, oder seine Adresse auf GitHub."))
    return m.group(1), int(m.group(2))


# ---------------------------------------------------------------- GitHub fragen
def _laeufe(gh, full: str, sha: str) -> tuple[int, int]:
    """(laufende, auf Freigabe wartende) GitHub-Actions-Läufe. Bei Beiträgen aus Forks gibt es vor der Freigabe durch einen
    Betreuer noch keine Prüfung, nur den wartenden Lauf. Und zwischen zwei Jobs eines Laufs ist kurz keine Prüfung offen."""
    try:
        data, _ = gh._req("GET", f"/repos/{full}/actions/runs?head_sha={sha}&per_page=100")
    except github.RateLimited:
        raise
    except github.GitHubError as e:
        if e.status in (403, 404):
            return 0, 0
        raise
    laeuft = wartet = 0
    for r in (data.get("workflow_runs") or []) if isinstance(data, dict) else []:
        if r.get("conclusion") == "action_required" or r.get("status") == "waiting":
            wartet += 1
        elif r.get("status") != "completed":
            laeuft += 1
    return laeuft, wartet


def abfragen(gh, full: str, number: int, alt: dict | None = None) -> dict:
    """Stand eines Pull-Requests. alt: voriger Stand; ohne Änderung daran werden die Kommentare nicht neu geholt."""
    p, _ = gh._req("GET", f"/repos/{full}/pulls/{number}")
    if not isinstance(p, dict) or "number" not in p:
        raise github.GitHubError(sprache.t("Nicht gefunden (oder der Schlüssel hat keinen Zugriff darauf)."), 404)
    kopf, ziel = p.get("head") or {}, p.get("base") or {}
    name = str((ziel.get("repo") or {}).get("full_name") or full)
    d = {"repo": name if re.fullmatch(NAME, name) else full, "number": int(p["number"]), "title": prwache._line(p.get("title")),
         "url": prwache._url(gh, p.get("html_url")), "sha": str(kopf.get("sha") or ""), "updated": p.get("updated_at") or "",
         "kopf": {"repo": str((kopf.get("repo") or {}).get("full_name") or ""), "ref": str(kopf.get("ref") or "")},
         "ende": "merged" if p.get("merged") or p.get("merged_at") else "closed" if p.get("state") == "closed" else None,
         "entwurf": bool(p.get("draft")), "autor": str((p.get("user") or {}).get("login") or ""),
         "von": prwache._line((p.get("merged_by") or {}).get("login"), 60),
         # None: GitHub rechnet noch
         "konflikt": True if p.get("mergeable_state") == "dirty" else False if p.get("mergeable") else None}
    if alt and alt["updated"] == d["updated"] and alt["sha"] == d["sha"] and alt["runde"] % prwache.FULL_EVERY:
        d["comments"] = alt["comments"]
    else:
        d["comments"] = prwache.comments(gh, full, number, urteile=True)
    d["runde"] = alt["runde"] + 1 if alt else 1
    d["checks"] = [] if d["ende"] else prwache.pruefungen(gh, full, d["sha"])
    d["laeufe"] = (0, 0) if d["ende"] else _laeufe(gh, full, d["sha"])
    return d


def zaehlen(d: dict) -> dict:
    n = {k: sum(c["stand"] == k for c in d["checks"]) for k in ("rot", "gruen", "laeuft", "wartet", "abgebrochen")}
    # Prüfung und Lauf zählen dasselbe verschieden fein: das Größere gilt
    return {**n, "laeuft": max(n["laeuft"], d["laeufe"][0]), "wartet": max(n["wartet"], d["laeufe"][1])}


def _zeigen(items: list[dict], hoechstens: int = MAX_ITEMS) -> dict:
    """Prüfungen oder Kommentare für die Meldung, gekürzt."""
    felder = ("id", "kind", "title", "text", "url", "author", "bot", "outsider", "path", "line", "state")
    return {"items": [{**{k: i[k] for k in felder if k in i}, "text": prwache.clean(i.get("text"), MAX_TEXT, code=True)}
                      for i in items[:hoechstens]], "mehr": max(0, len(items) - hoechstens)}


def vergleichen(w: dict, d: dict, ich: str = "", erst: bool = False) -> list[dict]:
    """Was ist seit dem letzten Mal neu? Merkt es in w als gemeldet. erst: Beginn der Beobachtung, Kommentare gelten als bekannt.
    Den ganzen Stand für die Kachel stellt Beobachtung._kachel zusammen."""
    n, out = zaehlen(d), []
    if d["sha"] != w.get("sha"):
        w.update(sha=d["sha"], rot=[], sha_seit=time.time(), fertig="", freigabe=False)
    gesehen = set(w.get("gesehen") or [])
    neu = [c for c in d["comments"] if c["id"] not in gesehen]
    w["gesehen"] = [*(w.get("gesehen") or []), *(c["id"] for c in neu)][-prwache.MAX_SEEN:]
    neu = [c for c in neu if not (ich and c["author"].lower() == ich.lower())]        # eigene sind keine Neuigkeit
    if neu and not erst:
        out.append({"art": "kommentar", "n": len(neu), **_zeigen(neu)})
    w["stand"] = {**n, "kommentare": len(d["comments"]), "konflikt": bool(d["konflikt"])}
    if d["ende"]:
        return [*out, {"art": d["ende"], "von": d["von"]}]
    rot = [c for c in d["checks"] if c["stand"] == "rot"]
    frisch = any(c["id"] not in w["rot"] for c in rot)
    w["rot"] = [c["id"] for c in rot]
    if frisch:
        w["fertig"] = ""
    if n["wartet"] and not w["freigabe"]:
        out.append({"art": "freigabe", "n": n["wartet"]})
    w["freigabe"] = bool(n["wartet"])
    if n["gruen"] and not (rot or n["laeuft"] or n["wartet"]):
        if w["fertig"] != (stand := f"{n['gruen']}/{n['abgebrochen']}"):
            w["fertig"], w["versuche"] = stand, 0
            out.append({"art": "gruen", "n": n["gruen"], "abgebrochen": n["abgebrochen"]})
    if frisch:
        out.append({"art": "rot", "n": len(rot)})
    if d["konflikt"] is not None:
        if d["konflikt"] and not w.get("konflikt"):
            out.append({"art": "konflikt"})
        w["konflikt"] = d["konflikt"]
    return out


def kurz(p: dict) -> str:
    """Ein Punkt der Meldung in wenigen Worten, ohne fremden Text (für Hinweis und Windows-Meldung)."""
    n = p.get("n", 0)
    return {"kommentar": lambda: sprache.t("1 neuer Kommentar") if n == 1 else sprache.t("{0} neue Kommentare", n),
            "rot": lambda: sprache.t("{0} rote Prüfung{1}", n, "" if n == 1 else "en"),
            "gruen": lambda: sprache.t("Prüfungen grün") if not p.get("abgebrochen") else sprache.t("Prüfungen beendet"),
            "freigabe": lambda: sprache.t("Prüfungen warten auf Freigabe"),
            "konflikt": lambda: sprache.t("Konflikt mit dem Zielzweig"),
            "merged": lambda: sprache.t("zusammengeführt"), "closed": lambda: sprache.t("geschlossen"),
            "selbst": lambda: sprache.t("wird nachgebessert"),
            "weg": lambda: sprache.t("nicht mehr erreichbar")}[p["art"]]()


# ---------------------------------------------------------------- Verwaltung
class Beobachtung:
    """Gehört zur App: Liste der beobachteten Pull-Requests und die Uhr dazu."""

    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()             # Liste und Datei; nie während einer Abfrage halten
        self.netz = threading.Lock()              # immer nur eine Abfragerunde
        self.stand: dict[str, dict] = {}          # Kennung → letzte Antwort von GitHub (nur im Speicher)
        self.dran: dict[str, float] = {}          # Kennung → nächste Abfrage
        self.fehl: dict[str, int] = {}
        self.limit = 0.0
        self.rechte: dict[str, bool] = {}         # Repository → darf das Konto dort mergen?
        self.gezeigt: dict[str, dict] = {}        # Kennung → was die Rückfrage zum Mergen zuletzt gezeigt hat
        self._gh: _Leser | None = None
        self._ich = ""
        self._liste: list[dict] | None = None

    # ---------- Ablage ----------
    @staticmethod
    def _datei():
        return data_dir() / "pr_beobachtung.json"

    def _laden(self) -> list[dict]:
        if self._liste is None:
            f = self._datei()
            try:
                rows = json.loads(f.read_text(encoding="utf-8"))["pull_requests"]
                self._liste = [w for w in rows if w["id"] and w["number"] and re.fullmatch(NAME, w["repo"])]
            except FileNotFoundError:
                self._liste = []
            except (OSError, ValueError, KeyError, TypeError):     # beschädigt: nicht überschreiben, sondern beiseitelegen
                try:
                    f.replace(f.with_name(f"{f.name}.defekt-{time.strftime('%Y%m%d-%H%M%S')}"))
                except OSError:
                    pass
                self._liste = []
        return self._liste

    def _speichern(self) -> None:
        aktiv = [w for w in self._laden() if not w["ende"]]
        alt = sorted((w for w in self._laden() if w["ende"]), key=lambda w: w["ende_zeit"])[-MAX_ENDE:]
        self._liste = aktiv + alt
        f = self._datei()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pull_requests": self._liste}, ensure_ascii=False, indent=1), encoding="utf-8")
        ersetzen(tmp, f)

    def _finden(self, wid: str) -> dict:
        w = next((w for w in self._laden() if w["id"] == wid), None)
        if not w:
            raise ValueError(sprache.t("Diese Beobachtung gibt es nicht mehr."))
        return w

    def _aktiv(self, repo: str, number: int) -> dict | None:
        return next((w for w in self._laden() if not w["ende"] and w["number"] == number and w["repo"].lower() == repo.lower()), None)

    def _geaendert(self) -> None:
        self.app.bus.publish({"type": "beobachtung"})

    # ---------- GitHub ----------
    def _leser(self) -> _Leser:
        token, api = self.app.settings.get("github_token") or "", self.app.settings.get("update_api")
        if self._gh is None or self._gh.token != token.strip() or self._gh.api != api.rstrip("/"):
            self._gh, self._ich = _Leser(token, api), ""
            self.dran.clear(), self.fehl.clear(), self.rechte.clear()                   # neu angemeldet: gleich wieder nachsehen
        return self._gh

    def _wer(self, gh) -> str:
        if not self._ich:
            self._ich = str((self.app.gh_user or {}).get("login") or gh.user().get("login") or "")
        return self._ich

    def _abfragen(self, gh, full: str, number: int, alt: dict | None = None) -> dict:
        """Stand holen, dazu das Recht zum Mergen, sobald es darauf ankommt (je Repository einmal gefragt)."""
        d = abfragen(gh, full, number, alt)
        n = zaehlen(d)
        if not (d["ende"] or n["rot"] or n["laeuft"] or n["wartet"]) and d["repo"] not in self.rechte:
            try:
                info, _ = gh._req("GET", f"/repos/{d['repo']}")
                self.rechte[d["repo"]] = bool((info.get("permissions") or {}).get("push"))
            except github.RateLimited:
                raise
            except github.GitHubError as e:                # nur der Knopf fehlt, der Stand ist trotzdem richtig
                if e.status in (403, 404):
                    self.rechte[d["repo"]] = False
        return d

    def _projekt(self):
        proj = self.app.project
        return proj.root if proj is not None and not is_free_dir(proj.root) else None

    def _suchen(self, gh, ref: str) -> tuple[str, int]:
        """Welcher Pull-Request ist gemeint? Ohne Repository: der des Projekts, bei einem Fork auch der im Original."""
        full, number = zerlegen(ref, gh.web)
        if full:
            return full, number
        root = self._projekt()
        eigen = gh.repo_name(root) if root is not None and (root / ".git").exists() else None
        if not eigen:
            raise ValueError(sprache.t("Dieses Projekt ist nicht mit GitHub verbunden. Gib die Adresse des Pull-Requests an."))
        repos, zweig = [eigen], git(root, "branch", "--show-current", check=False).strip()
        info, _ = gh._req("GET", f"/repos/{eigen}")
        if isinstance(info, dict) and (eltern := (info.get("parent") or {}).get("full_name")):
            repos.append(str(eltern))
        for repo in repos:
            if number:
                try:
                    gh._req("GET", f"/repos/{repo}/pulls/{number}")
                    return repo, number
                except github.GitHubError as e:
                    if e.status != 404:
                        raise
            elif zweig:
                rows, _ = gh._req("GET", f"/repos/{repo}/pulls?state=open&head="
                                         + urllib.parse.quote(f"{eigen.split('/')[0]}:{zweig}"))
                if isinstance(rows, list) and rows:
                    return repo, int(rows[0]["number"])
        if number:
            raise ValueError(sprache.t("Den Pull-Request #{0} gibt es in {1} nicht.", number, sprache.t(" und ").join(repos)))
        raise ValueError(sprache.t("Zum geöffneten Zweig gibt es keinen offenen Pull-Request. Gib seine Nummer oder Adresse an."))

    # ---------- Beginnen und Beenden ----------
    def start(self, ref: str = "", auto: bool = False) -> dict:
        """Beobachtung in der offenen Unterhaltung beginnen. auto: nach dem Anlegen durch die App; dann ohne Doppeltes."""
        if self.app.project is None:
            raise ValueError(sprache.t("Bitte zuerst ein Projekt öffnen."))
        sid = self.app.session_id
        with self.netz:
            gh = self._leser()
            if not gh.token:
                raise ValueError(sprache.t("Dafür muss GitHub verbunden sein: Einstellungen → Git und GitHub."))
            try:
                full, number = self._suchen(gh, ref)
                d, ich = self._abfragen(gh, full, number), self._wer(gh)
            except github.GitHubError as e:
                raise ValueError(str(e)) from None
            if d["ende"]:
                raise ValueError(sprache.t("Der Pull-Request #{0} ist schon zusammengeführt.", number) if d["ende"] == "merged"
                                 else sprache.t("Der Pull-Request #{0} ist schon geschlossen.", number))
            with self.lock:
                w = self._aktiv(d["repo"], number)
                if w and auto:
                    return w
                if not w:
                    if sum(not x["ende"] for x in self._laden()) >= MAX_AKTIV:
                        raise ValueError(sprache.t("Höchstens {0} Pull-Requests auf einmal. Beende zuerst eine Beobachtung.", MAX_AKTIV))
                    w = {"id": secrets.token_hex(4), "seit": time.time(), "ende": None, "ende_zeit": 0, "fehler": ""}
                    self._laden().append(w)
                w.update({k: d[k] for k in ("repo", "number", "title", "url", "kopf")}, sid=sid, fehler="",
                         geprueft=time.time(), wechsel=time.time(), sha="")      # sha leer: heutigen Stand noch einmal nennen
                w.pop("konflikt", None)
                punkte = vergleichen(w, d, ich, erst=True)
                self._vormerken(w, d, ich, punkte)
                self.stand[w["id"]] = d
                self.app.pr_wache.uebernehmen(w["repo"], w["number"], d["sha"], d["checks"], w["stand"]["laeuft"])
                self._planen(w, gh)
                self._liefern(w, punkte, d, start=True)
                self._speichern()
        self._geaendert()
        return w

    def nach_upload(self, url: str) -> None:
        """Die App hat gerade einen Pull-Request angelegt: beobachten, wenn die Einstellung an ist. Fehler stören nicht."""
        if not url or self.app.settings.get("pr_beobachten", True) is False:
            return

        def los():
            try:
                self.start(url, auto=True)
            except Exception as e:  # noqa: BLE001 – der Pull-Request ist angelegt, das zählt
                protokoll.LOG.warning("Pull-Request nicht beobachtet: %s", protokoll.redact(str(e)))
        threading.Thread(target=los, daemon=True).start()

    def _beenden(self, w: dict, grund: str) -> None:
        w.update(ende=grund, ende_zeit=time.time())
        for d in (self.stand, self.dran, self.fehl):
            d.pop(w["id"], None)

    def stop(self, wid: str) -> dict:
        with self.lock:
            w = self._finden(wid)
            if not w["ende"]:
                self._beenden(w, "beendet")
                self._liefern(w, [])
                self._speichern()
        self._geaendert()
        return w

    def stop_ref(self, ref: str) -> dict:
        """„/watch stop 12“; ohne Angabe die Beobachtung dieser Unterhaltung oder die einzige."""
        full, number = zerlegen(ref)
        with self.lock:
            alle = [w for w in self._laden() if not w["ende"]]
            if number:
                passt = [w for w in alle if w["number"] == number and full.lower() in ("", w["repo"].lower())]
            else:
                passt = [w for w in alle if w["sid"] == self.app.session_id] or alle
            if len(passt) != 1:
                raise ValueError(sprache.t("Dazu läuft keine Beobachtung.") if not passt else
                                 sprache.t("Das passt auf mehrere Pull-Requests. Bitte in der Liste beenden."))
            return self.stop(passt[0]["id"])

    def entfernen(self, wid: str) -> None:
        with self.lock:
            w = self._finden(wid)
            self._beenden(w, "beendet")
            self._laden().remove(w)
            self._speichern()
        self._geaendert()

    def chat_geloescht(self, sid: str) -> int:
        """Mit der Unterhaltung enden ihre Beobachtungen: Es gäbe keinen Ort mehr für die Meldungen."""
        with self.lock:
            weg = [w for w in self._laden() if w["sid"] == sid and not w["ende"]]
            for w in weg:
                self._beenden(w, "beendet")
            if weg:
                self._speichern()
        if weg:
            self._geaendert()
        return len(weg)

    # ---------- Uhr ----------
    def starten(self) -> None:
        """Uhr laufen lassen (nur im echten Programm, nicht in Tests)."""
        def uhr():
            time.sleep(ERST_NACH)
            while True:
                try:
                    self.tick()
                except Exception as e:  # noqa: BLE001 – ein Fehler darf die Uhr nicht anhalten
                    protokoll.error("Pull-Requests beobachten", e)
                time.sleep(TAKT)
        threading.Thread(target=uhr, daemon=True, name="pr-beobachtung").start()

    def _planen(self, w: dict, gh, wait: float = 0) -> None:
        """Nächste Abfrage: oft, solange Prüfungen laufen, und immer seltener, je länger sich nichts tut."""
        ruhe = time.time() - w["wechsel"]
        if not wait:
            wait = prwache.EVERY_RUNNING if w["stand"]["laeuft"] and ruhe < 7200 else \
                prwache.EVERY if ruhe < 3600 else 300 if ruhe < 86400 else prwache.EVERY_LOW
            if gh.rest is not None and gh.rest < WENIG_REST:
                wait = max(wait, prwache.EVERY_LOW)
        self.dran[w["id"]] = time.time() + wait

    def tick(self) -> int:
        """Alle Beobachtungen abfragen, die an der Reihe sind → Zahl der Abfragen."""
        with self.netz:
            with self.lock:
                if not any(not w["ende"] for w in self._laden()):
                    return 0
                gh = self._leser()
                if not gh.token:
                    return 0
                now = time.time()
                dran = [w["id"] for w in self._laden() if not w["ende"] and self.dran.get(w["id"], 0) <= now]
            n = 0
            for wid in dran:
                if time.time() < max(self.limit, self.app.pr_wache.limit_until):
                    break
                n += 1
                self._pruefen(gh, wid)
            self._nachbessern()
            return n

    def jetzt(self, wid: str) -> None:
        """Auf Knopfdruck, aber nicht öfter als alle paar Sekunden und nie über das Limit von GitHub."""
        with self.netz:
            with self.lock:
                w, gh = self._finden(wid), self._leser()
                if w["ende"] or time.time() < w.get("geprueft", 0) + prwache.MIN_GAP:
                    return
            if time.time() < max(self.limit, self.app.pr_wache.limit_until):
                raise ValueError(sprache.t("GitHub nimmt gerade keine weiteren Abfragen an (Limit erreicht)."))
            self._pruefen(gh, wid)
            if w["fehler"]:
                raise ValueError(w["fehler"])

    def _pruefen(self, gh, wid: str) -> None:
        with self.lock:
            w = next((w for w in self._laden() if w["id"] == wid and not w["ende"]), None)
            if not w:
                return
            repo, number, alt = w["repo"], w["number"], self.stand.get(wid)
        d, fehler, wait, ich = None, "", 0.0, ""
        try:
            d, ich = self._abfragen(gh, repo, number, alt), self._wer(gh)
        except github.RateLimited as e:
            self.limit, fehler, wait = time.time() + e.wait, str(e), e.wait
        except (github.GitHubError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.fehl[wid] = self.fehl.get(wid, 0) + 1
            fehler = str(e) if isinstance(e, github.GitHubError) else sprache.t("Unerwartete Antwort von GitHub.")
            status = getattr(e, "status", None)
            wait = prwache.MAX_WAIT if status == 401 else min(prwache.MAX_WAIT, prwache.EVERY * 2 ** min(self.fehl[wid], 6))
            if status == 404 and self.fehl[wid] >= MAX_404:
                d = {"weg": True}
        with self.lock:
            if w["ende"] or w not in self._laden():         # inzwischen beendet
                return
            w["geprueft"], vorher = time.time(), w["fehler"]
            w["fehler"] = fehler
            punkte: list[dict] = []
            if d and d.get("weg"):
                punkte = [{"art": "weg"}]
                self._beenden(w, "weg")
            elif d:
                self.fehl.pop(wid, None)
                w.update({k: d[k] for k in ("repo", "title", "url", "kopf")})
                sha, davor = w["sha"], w["stand"]
                punkte = vergleichen(w, d, ich)
                self._vormerken(w, d, ich, punkte)
                if punkte or sha != w["sha"] or davor != w["stand"]:
                    w["wechsel"] = time.time()
                self.stand[wid] = d
                self.app.pr_wache.uebernehmen(w["repo"], w["number"], d["sha"], d["checks"], w["stand"]["laeuft"])
                if d["ende"]:
                    self._beenden(w, d["ende"])
            if not w["ende"]:
                self._planen(w, gh, wait)
            if d:
                self._liefern(w, punkte, d)
            self._speichern()
        if punkte or vorher != fehler:
            self._geaendert()

    # ---------- Rote Prüfungen selbst beheben ----------
    def _vormerken(self, w: dict, d: dict, ich: str, punkte: list[dict]) -> None:
        """Neue rote Prüfungen zum Nachbessern vormerken. Nur an eigenen Pull-Requests: Bei fremden liefe sonst der Code
        anderer ungefragt auf diesem Rechner. Und nur in eigenen Repositorys: Den Text der Prüfungen, den das Modell liest,
        bestimmt sonst deren Betreiber. Dort bleibt der Knopf „Beheben“."""
        rot = next((p for p in punkte if p["art"] == "rot"), None)
        if rot and self.app.settings.get("pr_beheben", True) is not False and ich and d["autor"].lower() == ich.lower() \
                and str(w["repo"]).split("/")[0].lower() == ich.lower() \
                and w.get("selbst") != d["sha"] and w.get("versuche", 0) < MAX_SELBST:
            w["vor"] = d["sha"]

    def _bereit(self, w: dict) -> bool:
        """Darf jetzt nachgebessert werden? Nur in der offenen Unterhaltung, auf genau dem geprüften Stand, ohne offene Änderungen."""
        app, root = self.app, self._projekt()
        if app.session_id != w["sid"] or root is None or not app.agent or app.indexing or app.geplant.cur or app.geplant.beschaeftigt() \
                or app.settings.get("work_mode") == "chat" or not app.settings["model"]:
            return False
        try:
            return self._passt(w, root) and git(root, "rev-parse", "HEAD").strip() == w["sha"] and not zweig.changed(root)
        except (GitError, OSError):
            return False

    def _nachbessern(self) -> None:
        """Vorgemerktes beheben, sobald alle Prüfungen fertig sind (sonst käme für jede ein eigener Auftrag)."""
        with self.lock:
            vor = [w for w in self._laden() if not w["ende"] and w.get("vor")]
        for w in vor:
            if self.app.settings.get("pr_beheben", True) is False or w["vor"] != w["sha"] or not w["rot"]:
                with self.lock:                            # ausgeschaltet, neuer Commit oder inzwischen grün
                    w["vor"] = ""
                    self._speichern()
                continue
            if w["id"] not in self.stand or w["stand"]["laeuft"] or w["stand"]["wartet"] or not self._bereit(w):
                continue
            try:
                res = self.auftrag(w["id"], w["rot"], neu=False)
            except ValueError as e:
                protokoll.LOG.warning("Pull-Request nicht nachgebessert: %s", protokoll.redact(str(e)))
                with self.lock:
                    w["vor"] = ""
                    self._speichern()
                continue
            with self.lock, self.app.wechsel:              # das Holen der Protokolle hat gedauert: noch einmal prüfen
                if w["ende"] or not w["vor"] or not self._bereit(w):
                    continue
                w.update(vor="", selbst=w["sha"], versuche=w.get("versuche", 0) + 1)
                self._liefern(w, [{"art": "selbst"}], self.stand[w["id"]])
                self._speichern()
                try:
                    self.app.chat(res["text"], [res["attachment"]["id"]], selbst=True)
                    prwache.mark(w["repo"], w["number"], res["ids"])
                except ValueError as e:                    # „Beheben“ in der Meldung davor geht weiterhin
                    self.app.bus.publish({"type": "notice_global", "text": str(e)})

    # ---------- Meldung in die Unterhaltung ----------
    def _kachel(self, w: dict, d: dict | None) -> dict:
        """Der ganze Stand eines Pull-Requests: {punkte, mergen}. mergen: Hier bietet die Oberfläche „Mergen“ an."""
        if w["ende"]:
            return {"punkte": [{"art": w["ende"], "von": (d or {}).get("von", "")}], "mergen": False}
        n, rot, punkte = w["stand"], [c for c in d["checks"] if c["stand"] == "rot"], []
        if rot:
            punkte.append({"art": "rot", "n": len(rot), "laeuft": n["laeuft"], "selbst": w.get("vor") == d["sha"], **_zeigen(rot, MAX_ROT)})
        if n["wartet"]:
            punkte.append({"art": "freigabe", "n": n["wartet"]})
        fertig = not (rot or n["laeuft"] or n["wartet"])
        if fertig and n["gruen"]:
            punkte.append({"art": "gruen", "n": n["gruen"], "abgebrochen": n["abgebrochen"]})
        if w.get("konflikt"):
            punkte.append({"art": "konflikt"})
        return {"punkte": punkte, "mergen": bool(
            fertig and not w.get("konflikt") and not d["entwurf"] and self.rechte.get(d["repo"])
            and (n["gruen"] or time.time() - w.get("sha_seit", 0) >= OHNE_PRUEFUNG))}

    def _liefern(self, w: dict, punkte: list[dict], d: dict | None = None, start: bool = False) -> None:
        """Neues in die Unterhaltung. Je Pull-Request gibt es eine Kachel: „karte“ ist ihre Kennung, die Oberfläche ersetzt damit
        die vorige. „neu“ nennt, was sich daran getan hat; ist es leer, hat sich nur die Anzeige geändert."""
        app = self.app
        teile = []
        if rest := [p for p in punkte if p["art"] not in KACHEL]:
            teile.append({"art": "stand", "punkte": rest})
        kachel = self._kachel(w, d)
        neu = [p["art"] for p in punkte if p["art"] in KACHEL]
        zeigt = [w["title"], bool(w["stand"]["laeuft"]), kachel["mergen"], [
            [p["art"], p.get("n"), bool(p.get("laeuft")), p.get("selbst"), [i["id"] for i in p.get("items") or []]] for p in kachel["punkte"]]]
        abdruck = hashlib.sha1(json.dumps(zeigt).encode()).hexdigest()
        if start or neu or abdruck != w.get("kachel"):
            w["kachel"] = abdruck
            teile.append({"art": "start" if start else "stand", **kachel, "karte": w["id"], "neu": [] if start else neu})
        for teil in teile:
            offen = app.ereignis_in(w["sid"], {"type": "pr_meldung", "id": secrets.token_hex(4), "watch": w["id"], "repo": w["repo"],
                                               "number": w["number"], "title": w["title"], "url": w["url"], "zeit": time.time(),
                                               "stand": w["stand"], **teil})
            if offen is None:                              # Unterhaltung ist weg
                if not w["ende"]:
                    self._beenden(w, "beendet")
                return
        if start or not punkte:
            return
        text = sprache.t("Pull-Request #{0}: {1}", w["number"], ", ".join(kurz(p) for p in punkte))
        if not offen:
            app.bus.publish({"type": "notice_global", "text": f"{text} ({w['repo']})"})
        app.melder.melden(text, w["sid"])

    # ---------- Mergen ----------
    def mergen(self, wid: str, sha: str = "", art: str = "") -> dict:
        """„Mergen“ in der Kachel, in zwei Schritten. Ohne sha: was gemergt würde, frisch von GitHub. Mit sha: genau diesen Stand
        mergen, den der Nutzer gesehen und bestätigt hat. Davor sieht die App noch einmal nach: Den Zielzweig und die Prüfungen
        kennt der Aufruf von GitHub nicht, nur den Commit."""
        with self.lock:
            w = dict(self._finden(wid))
        gh, repo, number = self.app._gh(), w["repo"], w["number"]
        if w["ende"]:
            raise ValueError(sprache.t("Der Pull-Request #{0} wird nicht mehr beobachtet.", number))
        if not gh.token:
            raise ValueError(sprache.t("Dafür muss GitHub verbunden sein: Einstellungen → Git und GitHub."))
        try:
            if not sha:
                s = gh.pr_stand(repo, number)
                if s["state"] == "closed":
                    raise ValueError(sprache.t("Der Pull-Request #{0} ist schon zusammengeführt.", number) if s["merged"]
                                     else sprache.t("Der Pull-Request #{0} ist schon geschlossen.", number))
                if s["draft"]:
                    raise ValueError(sprache.t("#{0} ist noch ein Entwurf", number))
                if s["konflikt"]:
                    raise ValueError(sprache.t("#{0} hat Konflikte", number))
                if w["sha"] and s["sha"] != w["sha"]:       # die Kachel sprach von einem anderen Commit
                    with self.lock:
                        self.dran[wid] = 0
                    raise ValueError(sprache.t("Inzwischen ist ein neuer Commit dazugekommen. Die Kachel zeigt gleich seinen Stand, dann kannst du neu entscheiden."))
                self.gezeigt[wid] = s
                return {**s, "rot": s["rot"][:10], "offen": s["offen"][:10], "repo": repo, "number": number}
            if not re.fullmatch(r"[0-9a-f]{40,64}", sha) or art not in ("merge", "squash", "rebase"):
                raise ValueError(sprache.t("Unbekannter Aufruf."))
            alt = self.gezeigt.pop(wid, None)
            if not alt or (alt["sha"], alt["art"]) != (sha, art):
                raise ValueError(sprache.t("Bitte noch einmal auf „Mergen“ drücken."))
            if was := gh.merge_abweichung(alt, gh.pr_stand(repo, number)):
                raise ValueError(sprache.t("Nicht gemergt: Inzwischen hat sich etwas geändert ({0}). Bitte noch einmal ansehen.", was))
            gh.mergen(repo, number, sha, art)
        except github.GitHubError as e:
            if e.status == 409:
                raise ValueError(sprache.t("Nicht gemergt: Inzwischen ist ein neuer Commit dazugekommen. Bitte noch einmal ansehen.")) from None
            raise ValueError(str(e)) from None
        with self.lock:
            w = next((x for x in self._laden() if x["id"] == wid and not x["ende"]), None)
            if w:                                          # nicht erst bei der nächsten Abfrage
                self._beenden(w, "merged")
                self._liefern(w, [], {"von": self._ich})
                self._speichern()
        self._geaendert()
        return {"gemergt": True}

    # ---------- für die Oberfläche ----------
    def ansicht(self) -> dict:
        titel = {s["id"]: s["title"] for s in self.app.sessions.list(100000)}
        with self.lock:
            rows = [{**{k: w.get(k) for k in ("id", "repo", "number", "title", "url", "seit", "ende", "ende_zeit", "fehler", "stand", "geprueft")},
                     "sid": w["sid"] if w["sid"] in titel or w["sid"] == self.app.session_id else None,
                     "chat": titel.get(w["sid"], "")} for w in self._laden()]
        rows.sort(key=lambda w: (bool(w["ende"]), -(w["ende_zeit"] or w["seit"])))
        return {"liste": rows, "verbunden": bool(self.app.settings.get("github_token"))}

    def _passt(self, w: dict, root) -> bool:
        """Ist in root der Zweig des Pull-Requests geöffnet?"""
        ort = self.app._gh().repo_name(root) if root is not None and (root / ".git").exists() else None
        return bool(ort) and ort.lower() == w["kopf"]["repo"].lower() \
            and git(root, "branch", "--show-current", check=False).strip() == w["kopf"]["ref"]

    def auftrag(self, wid: str, ids: list, neu: bool = True) -> dict:
        """„Beheben“ in einer Meldung: nur im passenden Projekt auf dem Zweig des Pull-Requests.
        neu: fehlt der Stand (Neustart, beendet), GitHub fragen."""
        with self.lock:
            w = dict(self._finden(wid))
        gh, kopf = self.app._gh(), w["kopf"]
        if not self._passt(w, self._projekt()):
            raise ValueError(sprache.t("Zum Beheben bitte das Projekt {0} öffnen und dort den Zweig {1}.", kopf["repo"] or w["repo"],
                                       prwache._line(kopf["ref"], 120)))
        d = self.stand.get(wid)
        try:
            if not d and neu:                              # nach einem Neustart oder nach dem Ende
                with self.netz:
                    d = abfragen(self._leser(), w["repo"], w["number"])
            ids = {str(i) for i in ids}
            items = [c for c in d["checks"] if c["stand"] == "rot" and c["id"] in ids] + [c for c in d["comments"] if c["id"] in ids and c["text"]]
            if not items:
                raise ValueError(sprache.t("Diese Punkte gibt es nicht mehr, zum Beispiel weil die Prüfung neu gestartet wurde."))
            res = prwache.auftrag(self.app, gh, w["repo"], w["number"], items)
        except github.GitHubError as e:
            raise ValueError(str(e)) from None
        return {**res, "repo": w["repo"], "number": w["number"]}

    def api(self, path: str, b: dict) -> dict:
        was, wid = path.removeprefix("/api/beobachten").strip("/"), str(b.get("id", ""))
        if was == "befehl":
            c = verstehen(str(b.get("text", "")), self._projekt())
            if not c:
                return {"tun": None}
            w = self.start(c["ref"]) if c["tun"] == "start" else self.stop_ref(c["ref"]) if c["tun"] == "stop" else {}
            return {"tun": c["tun"], "number": w.get("number"), "repo": w.get("repo")}
        if was == "start":
            w = self.start(str(b.get("ref", "")))
            return {"number": w["number"], "repo": w["repo"]}
        if was == "gesehen":                               # „Beheben“ wurde gestartet: die Leiste über dem Eingabefeld ist erledigt
            with self.lock:
                w = self._finden(wid)
                w.update(vor="", selbst=w["sha"])          # von Hand gestartet: nicht noch einmal von selbst
                self._speichern()
            prwache.mark(w["repo"], w["number"], [str(i) for i in b.get("ids") or []][:100])
            return {}
        if was == "auftrag":
            return self.auftrag(wid, b.get("ids") or [])
        if was == "mergen":
            return self.mergen(wid, str(b.get("sha") or ""), str(b.get("art") or ""))
        if was in ("stop", "jetzt", "entfernen"):
            getattr(self, was)(wid)
            return self.ansicht()
        raise ValueError(sprache.t("Unbekannter Aufruf."))
