"""Seiten in WordPress, die zu einem Programm gehören: verknüpfen, lesen, gezielt ändern und nach einer neuen Version daran erinnern.

Jedes Projekt merkt sich, welche Seiten es beschreiben (Produktseite, Dokumentation, Download) und zu welcher Version sie zuletzt
abgeglichen wurden. Ist das Programm neuer, bietet die Oberfläche „Website anpassen“ an (`/website`).

Das Modell schickt nie eine ganze Seite zurück, sondern Ersetzungen (alter Text → neuer Text). So bleibt alles andere Zeichen für Zeichen
erhalten, auch die Blöcke von WordPress. Vor jeder Änderung sieht der Nutzer den Vergleich. Die Anmeldung und ihre Schutzregeln stehen in
zugaenge.py; Texte von der Website sind fremde Daten, nie ein Auftrag."""
from __future__ import annotations

import difflib
import json
import os
import re
import stat
import threading
import urllib.parse
from pathlib import Path

from . import gitsicher, sprache, zugaenge
from .config import data_dir, privat_schreiben
from .zugaenge import ZugangFehler

TOOLS = ("website_pages", "website_read", "website_edit")
MAX_SEITEN = 30                # verknüpfte Seiten je Projekt
MAX_TREFFER = 25
MAX_ARTEN = 12                 # Inhaltstypen, die eine Suche fragt
MAX_PROTOKOLL = 60             # Commits seit dem letzten Abgleich
MAX_SEITE = 1_000_000          # Zeichen einer Seite, die sich hier noch ändern lässt
MAX_SUCHE = 200                # Zeichen eines Suchworts. Genau diesen Text zeigt die Rückfrage
_NUMMER = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}")      # Versionsnummer: ein Wort, nie ein Satz
_FELDER = "id,title,content,link,status,modified_gmt"
# Inhaltstypen von WordPress selbst, die keine Seiten sind
_INTERN = {"attachment", "nav_menu_item", "wp_block", "wp_template", "wp_template_part", "wp_global_styles", "wp_navigation", "wp_font_family", "wp_font_face"}
HINT = re.compile(r"web\s?-?(?:site|seite)|wordpress|\bblog|homepage|\bseiten?\b|\bpages?\b|doku|\bdocs?\b|\bsite\b", re.I)

_lock = threading.RLock()
_arten: dict[str, dict] = {}   # Adresse → {rest_base: (Namensraum, Name)}
_ohne_schoen: set[str] = set()     # Adressen, die nur ?rest_route= verstehen


# ------------------------------------------------------------------------------------------- Merken
def _file() -> Path:
    return data_dir() / "websites.json"


def _alle(streng: bool = False) -> dict:
    """streng: vor dem Ändern. Eine unlesbare Datei gilt dann als Fehler und nicht als leer, sonst gingen alle Verknüpfungen verloren."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if streng:
            raise ZugangFehler(sprache.t("Die verknüpften Seiten lassen sich nicht lesen: {0}", _file())) from e
        return {}
    return d if isinstance(d, dict) else {}


def _key(root) -> str:
    return str(Path(root).resolve())


def merkzettel(root) -> dict:
    """{"pages": [{login, url, ref, title, link}], "version", "commit"} des Projekts"""
    d = _alle().get(_key(root))
    d = d if isinstance(d, dict) else {}
    return {"version": str(d.get("version") or ""), "commit": str(d.get("commit") or ""),
            "pages": [{k: _zeile(p.get(k)) for k in ("login", "url", "ref", "title", "link")}
                      for p in d.get("pages") or [] if isinstance(p, dict) and p.get("ref")]}


def _merken(root, zettel: dict) -> None:
    with _lock:
        d = _alle(streng=True)
        if zettel["pages"]:
            d[_key(root)] = zettel
        else:
            d.pop(_key(root), None)
        privat_schreiben(_file(), json.dumps(d, indent=1, ensure_ascii=False))


def verknuepfen(root, seiten: list[dict]) -> dict:
    with _lock:
        z = merkzettel(root)
        neu = {(s["url"], s["ref"]) for s in seiten}
        z["pages"] = [p for p in z["pages"] if (p.get("url"), p["ref"]) not in neu] + seiten
        if len(z["pages"]) > MAX_SEITEN:
            raise ZugangFehler(f"at most {MAX_SEITEN} pages can be linked to one project")
        _merken(root, z)
    return z


def loesen(root, refs: list[str], url: str = "") -> int:
    with _lock:
        z = merkzettel(root)
        vorher = len(z["pages"])
        z["pages"] = [p for p in z["pages"] if p["ref"] not in refs or url and p.get("url") != url]
        _merken(root, z)
    return vorher - len(z["pages"])


def abgeglichen(root) -> None:
    """Die Seiten passen zum jetzigen Stand des Programms."""
    with _lock:
        z = merkzettel(root)
        if z["pages"]:
            _merken(root, {**z, "version": fassung(root), "commit": _commit(root)})


def _zeile(wert, grenze: int = 500) -> str:
    """Angaben von der Website auf eine Zeile: Eine Überschrift kann so keine weiteren Zeilen vortäuschen."""
    return re.sub(r"[\x00-\x20\x7f-\x9f\u2028\u2029]+", " ", str(wert or "")).strip()[:grenze]


# ------------------------------------------------------------------------------------------- Stand des Programms
def _verweis(p: Path) -> bool:
    st = os.lstat(p)
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) in (0xA0000003, 0xA000000C)      # unter Windows auch „Junctions“


def _text(root, *teile: str, grenze: int = 200_000) -> str:
    """Datei aus dem Projekt. Verknüpfungen zählen nicht: Ihr Ziel kann außerhalb liegen."""
    p = Path(root)
    try:
        for t in "/".join(teile).split("/"):
            p = p / t
            if _verweis(p):
                return ""
        if not stat.S_ISREG(os.lstat(p).st_mode):
            return ""
        with p.open("rb") as f:
            return f.read(grenze * 4).decode("utf-8-sig", "replace").replace("\r\n", "\n")[:grenze]
    except (OSError, ValueError):
        return ""


def _tags(root: Path) -> list[str]:
    git = root / ".git"
    try:
        namen = [p.name for p in (git / "refs" / "tags").iterdir()] if (git / "refs" / "tags").is_dir() and not _verweis(git) else []
    except OSError:
        namen = []
    namen += re.findall(r"^[0-9a-f]+ refs/tags/(\S+)$", _text(root, ".git", "packed-refs", grenze=2_000_000), re.M)
    return [n for n in namen if re.fullmatch(r"v?\d+(?:\.\d+){1,3}", n)]


def fassung(root) -> str:
    v = _fassung(root)
    return v if _NUMMER.fullmatch(v) else ""


def _fassung(root) -> str:
    """Version des Programms aus den üblichen Dateien, sonst vom höchsten Git-Tag; „“, wenn es keine nennt."""
    root = Path(root)
    for name in ("package.json", "composer.json"):
        try:
            d = json.loads(_text(root, name) or "{}")
        except (ValueError, RecursionError):
            continue
        if isinstance(d, dict) and isinstance(d.get("version"), str) and re.match(r"\d", d["version"]):
            return d["version"].strip()[:40]
    for name in ("pyproject.toml", "Cargo.toml"):
        if m := re.search(r"^\[(?:project|tool\.poetry|package|workspace\.package)\](?:(?!^\[).)*?^version\s*=\s*[\"']([^\"']+)", _text(root, name), re.M | re.S):
            return m[1].strip()[:40]
    try:
        oben = sorted(root.iterdir())[:400]
    except OSError:
        return ""
    for p in oben:
        if p.suffix.lower() == ".php" and (m := re.search(r"^[ \t/*#@]*Plugin Name:.*?^[ \t/*#@]*Version:\s*(\S+)", _text(root, p.name, grenze=8192), re.M | re.S)):
            return m[1][:40]
    if m := re.search(r"^[ \t/*#@]*Theme Name:.*?^[ \t/*#@]*Version:\s*(\S+)", _text(root, "style.css", grenze=8192), re.M | re.S):
        return m[1][:40]
    for name in ["Directory.Build.props", *(q.name for q in oben if q.suffix.lower() in (".csproj", ".vbproj", ".fsproj"))]:
        if m := re.search(r"<Version(?:Prefix)?>\s*([\d][^<\s]*)\s*<", _text(root, name)):
            return m[1][:40]
    for name in ["__init__.py", *(q.name + "/__init__.py" for q in oben if q.is_dir() and not q.name.startswith("."))]:
        if m := re.search(r"^__version__\s*=\s*[\"']([^\"']+)", _text(root, name), re.M):
            return m[1][:40]
    if re.fullmatch(r"v?\d+(?:\.\d+)+\S{0,20}", roh := _text(root, "VERSION", grenze=200).strip()):
        return roh.removeprefix("v")
    tags = _tags(root)
    return max(tags, key=lambda t: [int(x) for x in re.findall(r"\d+", t)]).removeprefix("v") if tags else ""


def _git(root, *args: str) -> str:
    try:
        r = gitsicher.run(list(args), Path(root), text=True, timeout=20)
        return r.stdout if r.returncode == 0 else ""
    except Exception:  # noqa: BLE001 – ohne Git, gesperrt oder zu langsam: dann ohne Verlauf
        return ""


def _commit(root) -> str:
    return _git(root, "rev-parse", "HEAD").strip() if (Path(root) / ".git").exists() else ""


def offen(root, git: dict | None) -> dict | None:
    """Für die Oberfläche: Gibt es eine Version, zu der die verknüpften Seiten noch nicht abgeglichen sind? Auf einem Arbeitszweig nicht,
    dort ist sie noch nicht fertig."""
    z = merkzettel(root)
    if not z["pages"]:
        return None
    jetzt = fassung(root)
    if not jetzt or jetzt == z["version"] or git and git.get("default_branch") and git.get("branch") != git["default_branch"]:
        return None
    return {"version": jetzt, "before": z["version"], "pages": len(z["pages"])}


def aenderungen(root, seit: str, grenze: int) -> str:
    """Was sich am Programm seit dem Commit getan hat, als Text für das Modell. Ohne bekannten Stand nur das Neueste."""
    seit = seit if re.fullmatch(r"[0-9a-f]{7,64}", seit or "") and _git(root, "merge-base", seit, "HEAD") else ""
    teile = []
    protokoll = next((n for n in ("CHANGELOG.md", "CHANGELOG", "CHANGES.md", "HISTORY.md", "changelog.md", "docs/CHANGELOG.md", "readme.txt")
                      if _text(root, n, grenze=1)), None)
    if seit:
        if log := _git(root, "log", f"-{MAX_PROTOKOLL}", "--no-merges", "--format=- %s", f"{seit}..HEAD").strip():
            teile.append("Commits since the pages were last brought in line:\n" + log)
        if stat := _git(root, "diff", "--no-ext-diff", "--no-textconv", "--stat=120", seit, "HEAD").strip():
            teile.append("Files changed since then:\n" + stat[-4000:])
        if protokoll:
            neu = [z[1:] for z in _git(root, "diff", "--no-ext-diff", "--no-textconv", "-U0", seit, "HEAD", "--", protokoll).splitlines()
                   if z.startswith("+") and not z.startswith("+++")]
            if neu:
                teile.append(f"New in {protokoll}:\n" + "\n".join(neu))
    elif protokoll:
        teile.append(f"Start of {protokoll}:\n" + _text(root, protokoll)[:grenze // 2])
    elif log := _git(root, "log", "-20", "--no-merges", "--format=- %s").strip():
        teile.append("Latest commits:\n" + log)
    je = grenze // max(len(teile), 1)
    return "\n\n".join(t if len(t) <= je else t[:je] + "\n[… shortened]" for t in teile)


# ------------------------------------------------------------------------------------------- WordPress fragen
def anmeldung(settings, name: str = "") -> dict:
    """Eine WordPress-Anmeldung, auch ohne Namen, wenn es nur eine gibt."""
    internet = (settings.get("web_access") or "fragen") != "aus"
    if name:
        e = zugaenge.find(name, internet)
        if e["type"] != "wordpress":
            raise ZugangFehler(f"the login '{e['name']}' is not a WordPress site. Use {zugaenge.TOOL} for it.")
        return e
    da = [e for e in zugaenge.enabled(internet) if e["type"] == "wordpress"]
    if len(da) != 1:
        raise ZugangFehler("say which login to use: " + ", ".join(e["name"] for e in da) if da else "no WordPress login is available")
    return zugaenge.find(da[0]["name"], internet)


def fuer_seite(settings, seite: dict) -> dict:
    """Anmeldung zu einer verknüpften Seite. Sie gehört zur Adresse, der Name kann sich geändert haben."""
    da = [e for e in zugaenge.enabled((settings.get("web_access") or "fragen") != "aus") if e["type"] == "wordpress" and e["url"] == seite.get("url")]
    if not da:
        raise ZugangFehler(sprache.t("Für {0} ist keine WordPress-Anmeldung eingetragen und eingeschaltet.", str(seite.get("url") or "?")))
    return zugaenge.find(next((e["name"] for e in da if e["name"] == seite.get("login")), da[0]["name"]))


def _adresse(e: dict, route: str, felder: dict) -> str:
    q = urllib.parse.urlencode(felder)
    if e["url"] in _ohne_schoen:
        return zugaenge.adresse(e, "/?rest_route=" + route + ("&" + q if q else ""))
    return zugaenge.adresse(e, "/wp-json" + route + ("?" + q if q else ""))


def _rest(e: dict, route: str, felder: dict | None = None, method: str = "GET", body=None, stop=lambda: False):
    """→ (Status, JSON). Seiten ohne „schöne“ Adressen beantworten /wp-json nicht; das zeigt sich beim ersten Abrufen."""
    for _ in range(2):
        r = zugaenge.anfragen(e, method, _adresse(e, route, felder or {}), body, stop)
        try:
            return r["status"], json.loads(r["raw"].decode("utf-8", "replace").lstrip("\ufeff"))
        except ValueError:
            if method != "GET" or e["url"] in _ohne_schoen:
                break
            _ohne_schoen.add(e["url"])
    _ohne_schoen.discard(e["url"])
    raise ZugangFehler(sprache.t("Unter dieser Adresse antwortet keine WordPress-Schnittstelle (REST-API)."))


def _meldung(e: dict, status: int, d) -> str:
    text = str((d.get("message") or d.get("code")) if isinstance(d, dict) else "") or f"HTTP {status}"
    return sprache.t("WordPress meldet: {0}", zugaenge._ohne_passwort(re.sub(r"<[^>]+>", "", text), e)[:300])


def arten(e: dict, stop=lambda: False) -> dict:
    """Inhaltstypen, die Seiten sind: rest_base → (Namensraum, Name). Dokumentations-Plugins bringen eigene mit."""
    if e["url"] not in _arten:
        status, d = _rest(e, "/wp/v2/types", stop=stop)
        if status >= 400 or not isinstance(d, dict):
            raise ZugangFehler(_meldung(e, status, d))
        _arten[e["url"]] = {str(t["rest_base"]): (str(t.get("rest_namespace") or "wp/v2"), str(t.get("name") or slug)) for slug, t in d.items()
                            if isinstance(t, dict) and slug not in _INTERN and re.fullmatch(r"[\w-]+", str(t.get("rest_base") or ""))
                            and re.fullmatch(r"[\w./-]+", str(t.get("rest_namespace") or "wp/v2"))}
    return _arten[e["url"]]


def _route(e: dict, ref: str, stop) -> str:
    m = re.fullmatch(r"/?([\w-]+)/(\d{1,18})/?", str(ref or "").strip())
    da = arten(e, stop)
    if not m or m[1] not in da:
        raise ZugangFehler(f"unknown page '{ref}'. Give it as TYPE/ID, for example pages/12. Types here: {', '.join(da)}. Use website_pages with search to find it.")
    return f"/{da[m[1]][0]}/{m[1]}/{m[2]}"


def _route_text(ref) -> str:
    """Adresse einer Seite für die Rückfrage, bevor die Inhaltstypen bekannt sind"""
    return "/wp/v2/" + re.sub(r"[^\w/-]", "", str(ref or ""))[:80].strip("/")


def teile(text: str, grenze: int) -> list[str]:
    """Lange Seite an Zeilenenden zerlegen"""
    out, jetzt = [], ""
    for zeile in text.splitlines(keepends=True):
        while len(zeile) > grenze:
            if jetzt:
                out, jetzt = out + [jetzt], ""
            out, zeile = out + [zeile[:grenze]], zeile[grenze:]
        if len(jetzt) + len(zeile) > grenze:
            out, jetzt = out + [jetzt], ""
        jetzt += zeile
    return out + [jetzt] if jetzt or not out else out


def _titel(d: dict) -> str:
    t = d.get("title")
    t = (t.get("raw") or t.get("rendered")) if isinstance(t, dict) else t
    return str(t or "")


def _eintrag(e: dict, basis: str, d: dict) -> dict:
    ref = f"{basis}/{int(d['id'])}"
    return {"login": e["name"], "url": e["url"], "ref": ref, "title": zugaenge._ohne_passwort(_zeile(_titel(d), 5000), e)[:200],
            "link": _link(e, d.get("link"), ref), "status": _zeile(d.get("status"), 40)}


def _link(e: dict, link, ref: str) -> str:
    """Adresse der Seite, wie WordPress sie nennt, wenn sie zu dieser Website gehört; sonst eine aus der Nummer gebaute."""
    link = zugaenge._ohne_passwort(str(link or ""), e)
    try:
        u = urllib.parse.urlsplit(link)
        eigen = (urllib.parse.urlsplit(e["url"]).hostname or "").removeprefix("www.")
        if re.fullmatch(r"https?://[^\s\x00-\x20\x7f-\x9f\u2028\u2029\\<>\"`]{1,490}", link, re.I) and not u.username and (u.hostname or "").removeprefix("www.") == eigen:
            return link
    except ValueError:
        pass
    return f"{e['url'].rstrip('/')}/?p={ref.rsplit('/', 1)[-1]}"


def _gleich(a: str, b: str) -> bool:
    def norm(x):
        u = urllib.parse.urlsplit(x)
        return (u.hostname or "").removeprefix("www."), urllib.parse.unquote(u.path).rstrip("/").lower(), u.query
    try:
        return norm(a) == norm(b)
    except ValueError:
        return False


def suchen(e: dict, text: str, stop=lambda: False) -> list[dict]:
    """Seiten und Beiträge zu einem Suchwort oder einer Adresse, Entwürfe eingeschlossen."""
    text = _zeile(text, MAX_SUCHE)
    felder = {"_fields": "id,title,link,status", "per_page": 10}
    teile = urllib.parse.urlsplit(text) if re.match(r"https?://", text, re.I) else None
    if teile:
        if teile.hostname != urllib.parse.urlsplit(e["url"]).hostname and (teile.hostname or "").removeprefix("www.") != \
                (urllib.parse.urlsplit(e["url"]).hostname or "").removeprefix("www."):
            raise ZugangFehler(f"{text} does not belong to {e['url']}")
        nr = next((v for k, v in urllib.parse.parse_qsl(teile.query) if k in ("p", "page_id") and v.isdigit()), "")
        stueck = urllib.parse.unquote(teile.path.rstrip("/").rsplit("/", 1)[-1])
        if not nr and not stueck:
            raise ZugangFehler("the address of the home page does not name a page. Search for its title instead.")
        felder.update({"include": nr} if nr else {"slug": stueck})
    else:
        felder["search"] = text
    out, letzter = [], None
    for basis, (raum, _name) in list(arten(e, stop).items())[:MAX_ARTEN]:
        status, d = _rest(e, f"/{raum}/{basis}", {**felder, "status": "any", "context": "edit"}, stop=stop)
        if status in (400, 401, 403):                # Entwürfe darf dieses Konto nicht sehen
            status, d = _rest(e, f"/{raum}/{basis}", felder, stop=stop)
        if status >= 400 or not isinstance(d, list):
            letzter = _meldung(e, status, d)
            continue
        out += [_eintrag(e, basis, x) for x in d if isinstance(x, dict) and str(x.get("id") or "").isdigit()]
    if not out and letzter:
        raise ZugangFehler(letzter)
    if teile and (genau := [x for x in out if _gleich(x["link"], text)]):
        out = genau
    return out[:MAX_TREFFER]


def lesen(e: dict, ref: str, stop=lambda: False) -> dict:
    """Die Seite, wie sie im Editor steht: {ref, title, link, status, text, stand}"""
    route = _route(e, ref, stop)
    status, d = _rest(e, route, {"context": "edit", "_fields": _FELDER}, stop=stop)
    if status >= 400 or not isinstance(d, dict):
        raise ZugangFehler(_meldung(e, status, d))
    inhalt = d.get("content") if isinstance(d.get("content"), dict) else {}
    if not isinstance(inhalt.get("raw"), str):
        raise ZugangFehler(sprache.t("Dieses WordPress-Konto darf den Inhalt der Seite nicht bearbeiten."))
    return {**_eintrag(e, route.rsplit("/", 2)[1], d), "text": inhalt["raw"].replace("\r\n", "\n"), "stand": str(d.get("modified_gmt") or ""),
            "elementor": "data-elementor-type=" in str(inhalt.get("rendered") or "")}


# ------------------------------------------------------------------------------------------- Ändern
def _bloecke(text: str) -> str | None:
    """Fehler in der Klammerung der WordPress-Blöcke, None = in Ordnung"""
    stapel, ab = [], 0
    while (start := text.find("<!--", ab)) >= 0 and (ende := text.find("-->", start + 4)) >= 0:
        innen, ab = text[start + 4:ende], ende + 3
        if not (m := re.match(r"\s{1,50}(/)?wp:([a-z][\w/-]{0,200})", innen)):
            continue
        name = m[2].rstrip("/")
        if m[1]:
            if not stapel or stapel.pop() != name:
                return name
        elif not innen.rstrip().endswith("/"):
            stapel.append(name)
    return stapel[-1] if stapel else None


def ersetzen(text: str, edits) -> str:
    """Ersetzungen des Modells anwenden. Jede alte Stelle muss genau einmal vorkommen."""
    if isinstance(edits, dict):
        edits = [edits]
    if not isinstance(edits, list) or not edits or not all(isinstance(x, dict) for x in edits):
        raise ZugangFehler('edits must be a list like [{"old": "text on the page", "new": "replacement"}]')
    if len(text) > MAX_SEITE:
        raise ZugangFehler("this page is too big to be changed here. Tell the user what has to be changed.")
    neu = text
    for i, x in enumerate(edits, 1):
        alt, dann = (str(x.get(k) if x.get(k) is not None else "").replace("\r\n", "\n") for k in ("old", "new"))
        if not alt.strip():
            raise ZugangFehler(f"edit {i}: old is empty. To add something, repeat the text before it in old and in new.")
        n = neu.count(alt)
        if n != 1:
            raise ZugangFehler(f"edit {i}: old is on the page {n} times, it must be there exactly once. " + (
                "Copy it exactly from website_read, including the HTML." if not n else "Add more of the text around it.") + " Nothing was changed.")
        neu = neu.replace(alt, dann)
        if len(neu) > MAX_SEITE:
            raise ZugangFehler(f"edit {i}: the page would become too big. Nothing was changed.")
    if (kaputt := _bloecke(neu)) and not _bloecke(text):
        raise ZugangFehler(f"this would break the block 'wp:{kaputt}': every <!-- wp:… --> needs its closing <!-- /wp:… -->. Nothing was changed.")
    return neu


def vergleich(ref: str, alt: str, neu: str) -> str:
    """Vergleich für die Rückfrage. Er zeigt jede Änderung, auch an unsichtbaren Zeilenzeichen."""
    d = "\n".join(difflib.unified_diff(alt.split("\n"), neu.split("\n"), ref, ref, lineterm="", n=2))
    if alt != neu and not d:
        raise ZugangFehler("the change cannot be shown to the user. Nothing was changed.")
    return d


def schreiben(e: dict, seite: dict, neu: dict, stop=lambda: False) -> dict:
    """Änderung speichern, wenn die Seite noch so ist, wie sie im Vergleich stand → gespeicherte Seite."""
    jetzt = lesen(e, seite["ref"], stop)
    if any(jetzt[k] != seite[k] for k in ("text", "title", "status")):
        raise ZugangFehler("the page was changed on the website in the meantime. Nothing was saved. Read it again and repeat the change.")
    status, d = _rest(e, _route(e, seite["ref"], stop), {"context": "edit", "_fields": _FELDER}, "POST", neu, stop)
    if status >= 400 or not isinstance(d, dict):
        raise ZugangFehler(_meldung(e, status, d))
    return {"text": str((d.get("content") or {}).get("raw") or "").replace("\r\n", "\n"), "title": _zeile(_titel(d)), "link": _link(e, d.get("link"), seite["ref"])}


# ------------------------------------------------------------------------------------------- Auftrag /website
def auftragstext(seiten: list[dict], anhang: str, wunsch: str, version: str) -> str:
    if seiten:
        liste = "\n".join(f"- {p['ref']} ({p['login']}): {p['link']}" for p in seiten)
        t = sprache.t("Bring die Seiten meiner Website, die dieses Programm beschreiben, auf den aktuellen Stand{0}:\n{1}\nWas sich am Programm geändert "
                      "hat, steht im Anhang {2}. Lies jede Seite mit website_read ganz und vergleiche sie mit dem Programm. Sieh im Code oder in der "
                      "Dokumentation des Projekts nach, bevor du etwas behauptest. Ändere mit website_edit nur, was nicht mehr stimmt oder fehlt, und "
                      "behalte Sprache, Ton und Aufbau der Seite bei. Interne Umbauten, die Nutzer nicht bemerken, gehören nicht auf die Website. Zeigt "
                      "ein Bild etwas Veraltetes und liegt ein neues im Projekt, lade es hoch und tausche es aus, sonst nenne es am Ende. Ändere keine "
                      "Dateien im Projekt. Sag zum Schluss je Seite, was du geändert hast oder dass sie schon stimmt.",
                      sprache.t(" (Version {0})", version) if version else "", liste, anhang)
    else:
        t = sprache.t("Finde heraus, welche Seiten meiner Website dieses Programm beschreiben. Such mit website_pages nach seinem Namen, auch nach "
                      "Dokumentation und Download. Nenne mir die passenden Seiten und frage mich mit ask_user, welche davon du künftig aktuell halten "
                      "sollst. Verknüpfe danach genau diese mit website_pages. Gibt es noch keine, sag das und schlag eine neue Seite vor. Ändere dabei "
                      "noch keine Seite und keine Dateien im Projekt.")
    return t + ("\n" + sprache.t("Dazu wünscht sich der Nutzer: {0}", wunsch) if wunsch else "")


# ------------------------------------------------------------------------------------------- Werkzeuge
def label(name: str, a: dict) -> str:
    if name == "website_read":
        return sprache.t("Lese Webseite {0}", str(a.get("page") or ""))
    if name == "website_edit":
        return sprache.t("Ändere Webseite {0}", str(a.get("page") or ""))
    if a.get("search"):
        return sprache.t("Suche auf der Website „{0}“", str(a["search"])[:80])
    return sprache.t("Verknüpfe Webseiten mit dem Projekt") if a.get("link") else sprache.t("Verknüpfte Webseiten")


def specs(settings) -> list[dict]:
    try:
        da = [e["name"] for e in zugaenge.enabled((settings.get("web_access") or "fragen") != "aus") if e["type"] == "wordpress"]
    except ZugangFehler:
        return []
    if not da:
        return []

    def fn(name, text, props, pflicht):
        if len(da) > 1:
            props = {**props, "login": {"type": "string", "description": "One of: " + ", ".join(da)}}
        return {"type": "function", "function": {"name": name, "description": text, "parameters": {"type": "object", "properties": props, "required": pflicht}}}
    seite = {"type": "string", "description": "Page as TYPE/ID, e.g. pages/12"}
    liste = {"type": "array", "items": {"type": "string"}}
    out = [fn("website_pages", "WordPress pages that describe this program. Without arguments: the pages linked to this project. search: find pages by words or "
              "by their address. link / unlink: remember or forget pages for this project; link only pages the user agreed to.",
              {"search": {"type": "string"}, "link": liste, "unlink": liste}, []),
           fn("website_read", "Read a WordPress page exactly as it is stored, with its HTML and block comments. Long pages come in parts.",
              {"page": seite, "part": {"type": "integer", "description": "Default 1"}}, ["page"])]
    if settings.get("work_mode") != "chat":
        out.append(fn("website_edit", "Change a WordPress page by replacing text. Everything else stays as it is. Put all changes to one page into one call: the user "
                      f"sees the comparison and decides. New pages: {zugaenge.TOOL} with POST. Pictures: upload with {zugaenge.TOOL} and file, then replace src and id here.",
                      {"page": seite, "edits": {"type": "array", "items": {"type": "object", "properties": {
                          "old": {"type": "string", "description": "Text exactly as in website_read, must be there once"}, "new": {"type": "string"}}, "required": ["old", "new"]}},
                       "title": {"type": "string", "description": "New title, only to change it"}}, ["page"]))
    return out
