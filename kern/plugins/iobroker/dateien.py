"""ioBroker-Adapter: Version eintragen, Adapter-Dateien prüfen, Ausgabe des Repository-Checkers lesen.

Gesehen 28.12.2026 in den App-Berichten: kaputtes JSON in io-package.json, News in elf Sprachen von Hand, eine Version, die
schon ein anderer Pull-Request hatte.

Geschrieben wird im Text der JSON-Dateien, nicht über json.dumps: Was sich nicht ändert, behält seine Form."""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from ... import gitchat
from ..schnittstelle import lies_datei as _lies

SPRACHEN = ("en", "de", "ru", "pt", "nl", "fr", "it", "es", "pl", "uk", "zh-cn")
MAX_NEWS = 7                    # mehr kürzt der ioBroker-Repository-Builder (Meldung W1032 des Checkers)
MAX_PRS = 20                    # so viele offene Pull-Requests werden nach ihrer Version gefragt
CHECKER = "@iobroker/repochecker@latest"
WORKFLOW = "test-and-release.yml"           # auf Läufe dieses Workflows wartet der Checker


# ---------------------------------------------------------------- Erkennen
def _json(text: str | None) -> dict:
    try:
        d = json.loads(text or "")
    except (ValueError, RecursionError):
        return {}
    return d if isinstance(d, dict) else {}


def ist_adapter(root) -> bool:
    """io-package.json und package.json mit dem Namen „iobroker.…“. Ein gerade kaputtes io-package.json zählt auch."""
    root = Path(root)
    if not (root / "io-package.json").is_file():
        return False
    return str(_json(_lies(root, "package.json")).get("name") or "").lower().startswith("iobroker.")


# ---------------------------------------------------------------- JSON im Text ändern
_WS = re.compile(r"\s*")
_DEC = json.JSONDecoder()


def _glieder(text: str, pos: int) -> list[tuple[str, int, int, int]]:
    """Einträge des Objekts, das bei pos beginnt: (Schlüssel, Beginn, Beginn des Werts, Ende)."""
    if text[pos:pos + 1] != "{":
        raise ValueError("no object")
    out, i = [], _WS.match(text, pos + 1).end()
    while text[i:i + 1] != "}":
        key, j = _DEC.raw_decode(text, i)
        j = _WS.match(text, j).end()
        if text[j:j + 1] != ":":
            raise ValueError("':' expected")
        j = _WS.match(text, j + 1).end()
        _, k = _DEC.raw_decode(text, j)
        out.append((key, i, j, k))
        i = _WS.match(text, k).end()
        if text[i:i + 1] == ",":
            i = _WS.match(text, i + 1).end()
    return out


def _stelle(text: str, *pfad: str) -> tuple[int, int] | None:
    """Beginn und Ende des Werts unter diesem Pfad."""
    pos = _WS.match(text).end()
    ende = len(text)
    for teil in pfad:
        treffer = [g for g in _glieder(text, pos) if g[0] == teil] if text[pos:pos + 1] == "{" else []
        if not treffer:
            return None
        pos, ende = treffer[-1][2], treffer[-1][3]
    return pos, ende


def setzen(text: str, wert: str, *pfad: str) -> str:
    """Vorhandenen Wert ersetzen; fehlt er, bleibt der Text, wie er ist."""
    s = _stelle(text, *pfad)
    return text if s is None else text[:s[0]] + json.dumps(wert, ensure_ascii=False) + text[s[1]:]


def news_eintragen(text: str, version: str, news: dict[str, str], ersetzt: str | None = None) -> tuple[str, int]:
    """Neuer Eintrag in common.news, ersetzt fällt weg, höchstens MAX_NEWS bleiben → (Text, Zahl der entfernten alten)."""
    m = re.search(r"\n([ \t]+)\"", text)
    stufe = m[1] if m else "    "
    ort = _stelle(text, "common", "news")
    if ort is None:
        v = _stelle(text, "common", "version")
        if v is None:
            raise ValueError("common.version is missing")
        text = text[:v[1]] + f',\n{stufe * 2}"news": {{}}' + text[v[1]:]
        ort = _stelle(text, "common", "news")
    alt = [g for g in _glieder(text, ort[0]) if g[0] not in (version, ersetzt)]
    ein = stufe * 3
    neu = f"{json.dumps(version)}: {{\n" + ",\n".join(
        f"{ein}{stufe}{json.dumps(s)}: {json.dumps(news[s], ensure_ascii=False)}" for s in SPRACHEN) + f"\n{ein}}}"
    # Die meisten Adapter führen die neueste Version oben, manche unten
    unten = len(alt) > 1 and _zahl(alt[0][0]) < _zahl(alt[-1][0])
    behalten = {g[0] for g in sorted(alt, key=lambda g: _zahl(g[0]), reverse=True)[:MAX_NEWS - 1]}
    stuecke = [text[g[1]:g[3]] for g in alt if g[0] in behalten]
    stuecke = stuecke + [neu] if unten else [neu] + stuecke
    block = "{\n" + ",\n".join(ein + s for s in stuecke) + f"\n{stufe * 2}}}"
    return text[:ort[0]] + block + text[ort[1]:], len(alt) - len(behalten)


# ---------------------------------------------------------------- Versionen
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(-[0-9A-Za-z.-]+)?")
ARTEN = ("patch", "minor", "major")


def _zahl(v: str) -> tuple:
    m = _VERSION.fullmatch(str(v or "").strip())
    if not m:
        return (-1, 0, 0, True, ())
    zusatz = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in (m[4] or "")[1:].split(".") if x)
    return (int(m[1]), int(m[2]), int(m[3]), not m[4], zusatz)


def erhoehen(v: str, art: str) -> str:
    a, b, c, fertig, _ = _zahl(v)
    if art == "major":
        return f"{a + 1}.0.0"
    if art == "minor":
        return f"{a}.{b + 1}.0"
    return f"{a}.{b}.{c + 1 if fertig else c}"      # 1.2.3-beta.1 → 1.2.3


def ziel(wunsch: str, aktuell: str, basis: str | None, vergeben: set[str]) -> tuple[str, bool]:
    """(neue Version, hat dieser Zweig schon erhöht?). Wer schon erhöht hat, bekommt keine zweite Erhöhung."""
    schon = basis is not None and _zahl(aktuell) > _zahl(basis) and _zahl(basis)[0] >= 0
    if wunsch not in ARTEN:
        return wunsch, schon
    neu = erhoehen(basis if schon else aktuell, wunsch)
    if schon and _zahl(neu) < _zahl(aktuell):
        neu = aktuell
    while neu in vergeben:
        neu = erhoehen(neu, wunsch)
    return neu, schon


def _git_datei(root: Path, ref: str, rel: str) -> str | None:
    try:
        return gitchat.git(root, "show", f"{ref}:./{rel}")
    except (gitchat.GitError, OSError):
        return None


def basis_version(root: Path) -> str | None:
    """Version im Hauptzweig (Stand des letzten Abrufs); None ohne Git."""
    from ... import github as gh
    if not gitchat.is_repo(root):
        return None
    zweig = gh.default_branch(root) or "main"
    for ref in (f"origin/{zweig}", zweig):
        if v := _json(_git_datei(root, ref, "package.json")).get("version"):
            return str(v)
    return None


def tags(root: Path) -> set[str]:
    try:
        return {t.strip().removeprefix("v") for t in gitchat.git(root, "tag", "--list").splitlines() if t.strip()}
    except (gitchat.GitError, OSError):
        return set()


def pr_versionen(g, repo: str, zweig: str, basis: str | None) -> dict[str, int]:
    """Versionen, die andere offene Pull-Requests eintragen → Nummer des Pull-Requests."""
    data, _ = g._req("GET", f"/repos/{repo}/pulls?state=open&per_page={MAX_PRS}")
    out: dict[str, int] = {}
    for p in data or []:
        kopf = p.get("head") or {}
        if kopf.get("ref") == zweig and ((kopf.get("repo") or {}).get("full_name") or "").lower() == repo.lower():
            continue
        v = str(_json(g.read(repo, "package.json", kopf.get("sha") or "").get("text")).get("version") or "")
        if v and _zahl(v) > _zahl(basis or ""):
            out.setdefault(v, p["number"])
    return out


def von_hand(root: Path, rel: str, vorher: str, nachher: str) -> str | None:
    """Neue Version, die diese Änderung von Hand einträgt, sonst None. Gesehen 29.12.2026: dreimal von Hand in vier Dateien, mit 27
    Schritten statt drei. Angleichen an eine Version, die schon in einer anderen Datei steht, zählt nicht."""
    if "<<<<<<<" in vorher:                         # Konflikt beim Zusammenführen auflösen
        return None
    da = {n: _json(_lies(root, n)) for n in ("package.json", "io-package.json", "package-lock.json") if n != rel}
    schon = {str((d.get("common") or {}).get("version") if n == "io-package.json" else d.get("version")) for n, d in da.items()}
    if rel in ("package.json", "package-lock.json"):
        neu = {str(_json(nachher).get("version") or "")} - {str(_json(vorher).get("version") or "")}
    elif rel == "io-package.json":
        a, b = (_json(t).get("common") for t in (vorher, nachher))
        a, b = a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}
        neu = {str(b.get("version") or "")} - {str(a.get("version") or "")}
        if isinstance(b.get("news"), dict):
            neu |= set(b["news"]) - set(a.get("news") or {})
    elif rel.lower() == "readme.md":
        a, b = ({t[0] for t in (_changelog(x) or ([],))[0]} for x in (vorher, nachher))
        neu = b - a
    else:
        return None
    return max((v for v in neu if v and v not in schon and _zahl(v)[0] >= 0), key=_zahl, default=None)


def verlangt_version(ablaeufe: list[str]) -> bool:
    """Scheitert auf GitHub ein Pull-Request ohne neue Version? Erkennbar am Namen der Prüfung oder am Vergleich mit dem Zielzweig."""
    return any(re.search(r"release[-_ ]?guard|version[-_ ]?(?:check|bump|guard)|(?:check|require)[-_ ]version", t, re.I)
               or ("package.json" in t and re.search(r"version", t, re.I)
                   and re.search(r"github\.base_ref|GITHUB_BASE_REF|pull_request\.base", t)) for t in ablaeufe)


def version_fehlt(root: Path) -> tuple[str, bool] | None:
    """(Version im Hauptzweig, steht eine höhere schon ohne Commit da?), wenn die Commits des Zweigs die Version nicht erhöhen."""
    basis = basis_version(root)
    if not basis or release_skript(root):
        return None
    kopf = str(_json(_git_datei(root, "HEAD", "package.json")).get("version") or "")
    if not kopf or _zahl(kopf) > _zahl(basis):
        return None
    return basis, _zahl(str(_json(_lies(root, "package.json")).get("version") or "")) > _zahl(basis)


def release_skript(root: Path) -> bool:
    """Setzt das Release-Skript von AlCalzone die Version? Dann gehört nur der Changelog von Hand gepflegt."""
    p = _json(_lies(root, "package.json"))
    return "@alcalzone/release-script" in {**(p.get("devDependencies") or {}), **(p.get("dependencies") or {})} \
        or (Path(root) / ".releaseconfig.json").is_file()


# ---------------------------------------------------------------- README
_KOPF = re.compile(r"^(#{2,4}) +(?:\*\*)?(?:v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)|WORK IN PROGRESS)\b.*$", re.M | re.I)
_PUNKT = re.compile(r"^([*-]) +(\([^)\n]+\) +)?\S", re.M)
_DATUM = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}")


def _changelog(text: str) -> tuple[list[tuple[str | None, int, int]], int, int] | None:
    """Abschnitte des Changelogs: ([(Version oder None für „WORK IN PROGRESS“, Beginn, Ende)], Beginn, Ende des Changelogs).
    Die Vorlage von ioBroker enthält „### **WORK IN PROGRESS**“ als Kommentar, der zählt nicht."""
    ohne = re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    kopf = re.search(r"^(#{1,3}) +changelog\b.*$", ohne, re.M | re.I)
    if not kopf:
        return None
    weiter = re.compile(rf"^#{{1,{len(kopf[1])}}} ", re.M).search(ohne, kopf.end())
    ende = weiter.start() if weiter else len(text)
    m = [k for k in _KOPF.finditer(ohne, kopf.end(), ende) if len(k[1]) > len(kopf[1])]
    return [(k[2], k.start(), m[i + 1].start() if i + 1 < len(m) else ende) for i, k in enumerate(m)], kopf.end(), ende


def _datum(wie: str) -> str:
    h = datetime.date.today()
    return h.isoformat() if "-" in wie else f"{h.day:02}.{h.month:02}.{h.year}"


def readme_eintragen(text: str, version: str | None, zeilen: list[str], autor: str = "", ersetzt: str | None = None) -> str | None:
    """Abschnitt für die Version anlegen oder ersetzen, geschrieben wie der letzte. version None: unter „WORK IN PROGRESS“
    ergänzen. None, wenn die README keinen Changelog hat."""
    teile = _changelog(text)
    if teile is None:
        return None
    liste, anfang, ende = teile
    fertige = [t for t in liste if t[0]]
    muster = text[fertige[0][1]:fertige[0][2]] if fertige else "### 0.0.1 (2000-01-01)\n- x\n"
    kopf, _, rest = muster.partition("\n")
    p = _PUNKT.search(rest)
    strich, wer = (p[1], (p[2] or "").strip()) if p else ("-", "")
    if wer and autor:
        wer = f"({autor})"
    if wer:                                          # das Modell schreibt den Namen manchmal schon davor
        zeilen = [re.sub(rf"^{re.escape(wer)}\s*", "", z, flags=re.I) or z for z in zeilen]
    punkte = "\n".join(f"{strich} {wer + ' ' if wer else ''}{z}" for z in zeilen)
    if version is None:
        offen = next((t for t in liste if t[0] is None), None)
        if offen:
            block = text[offen[1]:offen[2]]
            kern = block.rstrip()
            return text[:offen[1]] + kern + "\n" + punkte + (block[len(kern):] or "\n") + text[offen[2]:]
        neu_kopf = re.match(r"#+", kopf)[0] + " **WORK IN PROGRESS**"
    else:
        neu_kopf = _DATUM.sub(lambda m: _datum(m[0]), kopf.replace(_KOPF.match(kopf)[2], version, 1), count=1)
    luft = "\n\n" if rest.startswith("\n") else "\n"
    alt = next((t for t in fertige if t[0] in (version, ersetzt)), None) if version else None
    if alt:
        block = text[alt[1]:alt[2]]
        return text[:alt[1]] + neu_kopf + luft + punkte + (block[len(block.rstrip()):] or "\n") + text[alt[2]:]
    if liste:
        return text[:liste[0][1]] + neu_kopf + luft + punkte + "\n\n" + text[liste[0][1]:]
    return text[:ende].rstrip() + "\n\n" + neu_kopf + luft + punkte + "\n\n" + text[ende:].lstrip("\n")


# ---------------------------------------------------------------- Eingaben des Modells
def news_lesen(news) -> dict[str, str]:
    if isinstance(news, str):
        news = _json(news) or {"en": news}
    out = {}
    for k, v in (news or {}).items() if isinstance(news, dict) else ():
        k = str(k).strip().lower().replace("_", "-")
        k = "zh-cn" if k in ("zh", "cn", "zh-hans") else k
        if isinstance(v, (list, tuple)):
            v = "\n".join(str(x) for x in v)
        if k in SPRACHEN and str(v or "").strip():
            out[k] = str(v).strip()
    return out


def news_fehler(news: dict[str, str]) -> str:
    fehlt = [s for s in SPRACHEN if s not in news]
    if fehlt:
        return f"news is missing the languages {', '.join(fehlt)}. Translate the English text yourself and send all {len(SPRACHEN)} languages"
    gleich = [s for s in SPRACHEN if s not in ("en", "zh-cn") and news[s] == news["en"]]
    if gleich:
        return f"news is not translated for {', '.join(gleich)} (same text as English, the repository checker rejects that)"
    return ""


def zeilen_lesen(changelog, news: dict[str, str]) -> list[str]:
    roh = changelog if isinstance(changelog, (list, tuple)) else str(changelog or "").splitlines()
    out = [re.sub(r"^\s*[*-]\s+", "", " ".join(str(z).split())) for z in roh]
    return [z for z in out if z] or [z.strip() for z in news.get("en", "").splitlines() if z.strip()]


# ---------------------------------------------------------------- Adapter-Dateien prüfen
_I18N = re.compile(r"admin/(?:src/)?i18n/(?:([a-z-]+)\.json|([a-z-]+)/translations\.json)")
_WICHTIG = ("package.json", "package-lock.json", "io-package.json", "README.md")


def betrifft(rel: str) -> bool:
    return rel in _WICHTIG or bool(_I18N.fullmatch(rel))


def _zeile(text: str, *pfad: str) -> int:
    while pfad:
        try:
            if s := _stelle(text, *pfad):
                return text.count("\n", 0, s[0]) + 1
        except (ValueError, RecursionError):
            break
        pfad = pfad[:-1]
    return 1


def befunde(root: Path, lies) -> list[tuple[str, int, str]]:
    """(Datei, Zeile, Text) für einen Stand des Projekts; lies(rel) liefert den Inhalt oder None."""
    out: list[tuple[str, int, str]] = []
    texte = {rel: lies(rel) for rel in _WICHTIG}
    for rel in ("package.json", "io-package.json"):
        if texte[rel] is None:
            return out
        try:
            json.loads(texte[rel])
        except json.JSONDecodeError as e:
            out.append((rel, e.lineno, f"not valid JSON: {e.msg}"))
        except (ValueError, RecursionError):
            return out
    if out:
        return out
    p, io = _json(texte["package.json"]), _json(texte["io-package.json"])
    common = io.get("common") if isinstance(io.get("common"), dict) else {}
    io_text = texte["io-package.json"]
    v = str(p.get("version") or "")

    def io_fund(text: str, *pfad: str):
        out.append(("io-package.json", _zeile(io_text, *pfad), text))
    werkzeug = " Set versions with adapter_version, it changes all places together."
    if v != str(common.get("version") or ""):
        io_fund(f"common.version is {common.get('version')}, but package.json has version {v}." + werkzeug, "common", "version")
    if common.get("name") and str(p.get("name") or "") != f"iobroker.{common['name']}":
        io_fund(f"common.name is {common['name']}, but the package is named {p.get('name')}.", "common", "name")
    lock = _json(texte["package-lock.json"])
    if lock:
        wurzel = ((lock.get("packages") or {}).get("") or {}) if isinstance(lock.get("packages"), dict) else {}
        falsch = sorted({str(x) for x in (lock.get("version"), wurzel.get("version")) if x and str(x) != v})
        if falsch:
            out.append(("package-lock.json", 1, f"version is {', '.join(falsch)}, but package.json has version {v}." + werkzeug))
    news = common.get("news")
    if isinstance(news, dict):
        if v not in news and v == str(common.get("version") or ""):
            io_fund(f"common.news has no entry for version {v} (repository checker E1036)." + werkzeug, "common", "news")
        if len(news) > MAX_NEWS:
            io_fund(f"common.news has more than {MAX_NEWS} entries. Remove the oldest ones (repository checker W1032).", "common", "news")
        for ver, eintrag in news.items():
            _sprachen(io_fund, eintrag, "common", "news", ver)
    for feld in ("titleLang", "desc"):
        if isinstance(common.get(feld), dict):
            _sprachen(io_fund, common[feld], "common", feld)
    if texte["README.md"] is not None and (teile := _changelog(texte["README.md"])) and teile[0] \
            and v not in {t[0] for t in teile[0]}:
        out.append(("README.md", texte["README.md"].count("\n", 0, teile[1]) + 1, f"the changelog has no entry for version {v}." + werkzeug))
    return out + _uebersetzungen(root, lies)


def _sprachen(fund, eintrag, *pfad: str) -> None:
    if isinstance(eintrag, dict):
        fehlt = [s for s in SPRACHEN if not str(eintrag.get(s) or "").strip()]
        if fehlt:
            fund(f"{'.'.join(pfad)} is missing the languages {', '.join(fehlt)}.", *pfad)


def _uebersetzungen(root: Path, lies) -> list[tuple[str, int, str]]:
    """Texte der Einstellungsseite, die es auf Englisch gibt, aber in einer vorhandenen anderen Sprache nicht."""
    out = []
    for ordner in ("admin/i18n", "admin/src/i18n"):
        for form in ("{}/translations.json", "{}.json"):
            en = _json(lies(f"{ordner}/{form.format('en')}"))
            if not en:
                continue
            for s in SPRACHEN[1:]:
                rel = f"{ordner}/{form.format(s)}"
                text = lies(rel)
                if text is None:
                    continue
                try:
                    da = json.loads(text)
                except (ValueError, RecursionError) as e:
                    out.append((rel, getattr(e, "lineno", 1), f"not valid JSON: {getattr(e, 'msg', e)}"))
                    continue
                fehlt = [k for k in en if k not in da] if isinstance(da, dict) else []
                if fehlt:
                    out.append((rel, 1, f"{len(fehlt)} text(s) from {form.format('en')} are missing: "
                                        + ", ".join(json.dumps(k, ensure_ascii=False) for k in fehlt[:8]) + (" …" if len(fehlt) > 8 else "")))
    return out


# ---------------------------------------------------------------- Repository-Checker
def checker_befehl(repo: str, zweig: str) -> str | None:
    """None, wenn Repository oder Zweig Zeichen enthalten, die in einer Befehlszeile nichts zu suchen haben."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"\w[\w./-]*", zweig, re.A):
        return None
    return f"npx --yes {CHECKER} https://github.com/{repo} {zweig}"


def checker_lesen(ausgabe: str) -> dict[str, list[str]] | None:
    """Meldungen nach Art (E, W, S); None, wenn die Prüfung nicht durchlief."""
    teil = ausgabe.partition("SUMMARY of ISSUES")[2]
    if not teil or re.search(r"\[E(?:0000|9999)\]", teil):
        return None
    out: dict[str, list[str]] = {"E": [], "W": [], "S": []}
    for z in teil.splitlines():
        if (m := re.match(r"\s*\[([EWS])\d{4}\]", z)) and z.strip() not in out[m[1]]:
            out[m[1]].append(z.strip()[:400])
    return out
