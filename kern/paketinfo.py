"""Ein Paket nachschlagen (`package_info`): Welche Fassung ist hier installiert, wer bringt sie mit, welche Lücken sind bekannt, welche
Fassung behebt sie und unter welcher Lizenz steht sie?

Gesehen 30.12.2026: Um die passende Fassung eines mitgebrachten Pakets zu finden, brauchte das Modell rund 17 Aufrufe im Internet.

Gefragt werden nur das Verzeichnis des Pakets und osv.dev, übertragen werden Name und Version. Die Lizenz ordnet eine feste Liste ein:
Was dort nicht steht, gilt als unklar, nie als erlaubt."""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

from . import sprache, web

TOOL = "package_info"
HINT = re.compile(r"(?i)\b(paket\w*|package\w*|npm|nuget|pip|composer|bun|dependenc\w*|abhängigkeit\w*|bibliothek\w*|librar\w*|lizenz\w*|licen[sc]e\w*|"
                  r"cve\S*|ghsa\S*|sicherheitslücke\w*|vulnerabilit\w*|dependabot|renovate|audit|osv\S*|updates?|aktualisier\w*)\b")
MAX_ORTE, MAX_LUECKEN, RUNDEN = 8, 12, 4
OSV = "https://api.osv.dev/v1/query"
# Verzeichnis → (Name bei osv.dev, Dateien, an denen man es im Projekt erkennt)
ARTEN = {"npm": ("npm", ("package.json",)),
         "nuget": ("NuGet", ()),                        # Projektdateien liegen meist in Unterordnern, siehe arten()
         "pypi": ("PyPI", ("requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile")),
         "composer": ("Packagist", ("composer.json",))}
_NAME = {"npm": r"(?:@[a-z0-9~][\w.~-]*/)?[a-z0-9~_][\w.~-]*", "nuget": r"\w[\w.-]*", "pypi": r"[A-Za-z0-9][\w.-]*",
         "composer": r"[a-z0-9][\w.-]*/[a-z0-9][\w.-]*"}
_VERSION = re.compile(r"v?\d[\w.+-]{0,60}")
FREI = {"mit", "mit-0", "isc", "0bsd", "bsd-2-clause", "bsd-3-clause", "bsd", "apache-2.0", "apache 2.0", "apache license 2.0", "zlib", "unlicense",
        "cc0-1.0", "bsl-1.0", "psf-2.0", "python-2.0", "ms-pl", "postgresql", "blueoak-1.0.0", "wtfpl", "mit license", "bsd license", "x11"}
_COPYLEFT = re.compile(r"(?i)\b(a?gpl|lgpl|mpl|epl|eupl|cddl|osl|cc-by-sa|ms-rl|gnu)\b")


class Fehler(Exception):
    pass


# ---------------------------------------------------------------- im Projekt
def arten(root: Path, dateien=()) -> list[str]:
    """Welche Paketverzeichnisse nutzt dieses Projekt? An den Dateien erkannt, auch in Unterordnern."""
    namen = {Path(d).name for d in dateien} | {n for _, merkmale in ARTEN.values() for n in merkmale if (Path(root) / n).is_file()}
    out = [a for a, (_, merkmale) in ARTEN.items() if namen & set(merkmale)]
    if any(n == "packages.config" or n.endswith((".csproj", ".vbproj", ".fsproj")) for n in namen):
        out.append("nuget")
    return out


def _lesen(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig", errors="replace") if p.stat().st_size < 30_000_000 else ""
    except OSError:
        return ""


def _json(text: str) -> dict:
    try:
        d = json.loads(text)
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _npm_orte(ordner: Path, name: str) -> tuple[set[str], list[str]]:
    """(installierte Fassungen, wer das Paket verlangt) aus package-lock.json oder bun.lock."""
    da, wer = set(), []
    pakete = _json(_lesen(ordner / "package-lock.json")).get("packages") or {}
    for ort, p in pakete.items():
        if not isinstance(p, dict):
            continue
        if ort.endswith("node_modules/" + name):
            da.add(str(p.get("version") or ""))
        for feld in ("dependencies", "optionalDependencies", "peerDependencies") if ort else ():
            if name in (p.get(feld) or {}):
                wer.append(f"{ort.rpartition('node_modules/')[2]}@{p.get('version')} needs {p[feld][name]}")
    if not pakete:
        for m in re.finditer(r'(?m)^\s+"[^"\n]+": \["((?:@[^"@/]+/)?[^"@]+)@([^"]+)"(.*)$', _lesen(ordner / "bun.lock")):
            if m[1] == name:
                da.add(m[2])
            elif bereich := re.search(rf'"{re.escape(name)}": "([^"]+)"', m[3]):
                wer.append(f"{m[1]}@{m[2]} needs {bereich[1]}")
    pkg = _json(_lesen(ordner / "package.json"))
    for feld in ("dependencies", "devDependencies", "optionalDependencies", "overrides", "resolutions"):
        if isinstance(pkg.get(feld), dict) and name in pkg[feld]:
            wer.insert(0, f"package.json itself ({feld}): {pkg[feld][name]}")
    return da - {""}, wer


def installiert(root: Path, art: str, name: str, dateien=()) -> tuple[list[str], list[str]]:
    """(Fassungen in diesem Projekt, wer das Paket verlangt)."""
    root, da, wer = Path(root), set(), []
    if art == "npm":
        ordner = {root} | {(root / d).parent for d in dateien if Path(d).name in ("package.json", "package-lock.json", "bun.lock")}
        for o in sorted(ordner)[:20]:
            a, b = _npm_orte(o, name)
            da |= a
            vorn = "" if o == root else f"{o.relative_to(root).as_posix()}: "
            wer += [vorn + x for x in b]
        return _sortiert(da), list(dict.fromkeys(wer))
    muster = re.escape(name)
    for d in dateien:
        n = Path(d).name
        if art == "nuget" and (n == "packages.config" or n.endswith(("proj", "Directory.Packages.props"))):
            treffer = re.findall(rf'(?i)<(?:package|PackageReference|PackageVersion)\s[^>]*(?:id|Include)="{muster}"[^>]*?\sversion="([^"]+)"', _lesen(root / d))
        elif art == "pypi" and (re.fullmatch(r"requirements.*\.txt|.*\.lock|pyproject\.toml", n)):
            treffer = re.findall(rf"(?im)^\W*{re.sub(r'[-_.]+', '[-_.]+', name)}(?:\[[^\]]*\])?\s*==\s*([\w.]+)", _lesen(root / d))
        elif art == "composer" and n == "composer.lock":
            lock = _json(_lesen(root / d))
            treffer = [str(p.get("version") or "").lstrip("v") for p in (lock.get("packages") or []) + (lock.get("packages-dev") or []) if p.get("name") == name]
            wer += [f"{p.get('name')}@{p.get('version')} needs {p['require'][name]}" for p in lock.get("packages") or [] if name in (p.get("require") or {})]
        else:
            continue
        da |= set(treffer)
        if treffer and art != "composer":
            wer.append(f"{d}: {', '.join(sorted(set(treffer)))}")
    return _sortiert(da), wer


# ---------------------------------------------------------------- Fassungen vergleichen
def nr(v: str) -> tuple:
    """Vergleichbar; Vorabfassungen stehen vor der fertigen."""
    haupt, _, vorab = v.lstrip("v").partition("+")[0].partition("-")
    zahlen = [int(x) for x in re.findall(r"\d+", haupt)[:4]]
    if not vorab and (m := re.search(r"\d(a|b|rc|\.dev)\d", haupt)):
        vorab = m[1]
    return (*zahlen, *[0] * (4 - len(zahlen)), 0 if vorab else 1, vorab)


def _sortiert(fassungen) -> list[str]:
    return sorted(fassungen, key=nr)


def behoben_in(luecken: list[dict], name: str, version: str) -> tuple[str, list[str]]:
    """(kleinste Fassung, die alle behebt, soweit eine bekannt ist; Kennungen ohne Behebung)."""
    ziel, offen = "", []
    for v in luecken:
        fest = [e["fixed"] for a in v.get("affected") or [] if str((a.get("package") or {}).get("name", "")).lower() == name.lower()
                for r in a.get("ranges") or [] if r.get("type") != "GIT" for e in r.get("events") or [] if e.get("fixed")]
        if fest := [f for f in fest if nr(f) > nr(version)]:
            ziel = max(ziel, min(fest, key=nr), key=lambda x: nr(x) if x else ())
        else:
            offen.append(str(v.get("id")))
    return ziel, offen


# ---------------------------------------------------------------- im Internet
def adresse(art: str, name: str, version: str = "") -> str:
    q = urllib.parse.quote
    if art == "npm":
        return f"https://registry.npmjs.org/{q(name, safe='@')}/{q(version or 'latest')}"
    if art == "nuget":
        return f"https://api.nuget.org/v3-flatcontainer/{q(name.lower())}/" + (f"{q(version.lower())}/{q(name.lower())}.nuspec" if version else "index.json")
    if art == "pypi":
        return f"https://pypi.org/pypi/{q(name)}/" + (f"{q(version)}/json" if version else "json")
    return f"https://repo.packagist.org/p2/{q(name)}.json"


def _holen(url: str, stop, daten: dict | None = None) -> str:
    return web.fetch(url, max_chars=web.MAX_BYTES, should_stop=stop, roh=True, daten=daten)["text"]


def _lizenz(roh) -> str:
    if isinstance(roh, dict):
        roh = roh.get("type") or roh.get("name")
    if isinstance(roh, list):
        roh = " OR ".join(filter(None, map(_lizenz, roh)))
    return re.sub(r"[^\w .,:/()+-]", " ", str(roh or "")).strip().split("\n")[0][:100]


def verzeichnis(art: str, name: str, version: str, stop) -> dict:
    """{version, lizenz, neueste}. version leer: die neueste."""
    neueste = ""
    if art == "nuget":
        if not version:
            alle = _json(_holen(adresse(art, name), stop)).get("versions") or []
            fertig = [v for v in alle if "-" not in v] or alle
            if not fertig:
                raise Fehler("no versions found")
            version = neueste = max(fertig, key=nr)
        x = _holen(adresse(art, name, version), stop)
        m = re.search(r'<license type="expression">([^<]+)<', x) or re.search(r"<licenseUrl>https://licenses\.nuget\.org/([^<]+)<", x)
        sonst = re.search(r"<licenseUrl>([^<]+)<", x)
        datei = re.search(r'<license type="file">([^<]+)<', x)
        return {"version": version, "neueste": neueste, "lizenz": _lizenz(m[1] if m else ""),
                "wo": "" if m else f"file {datei[1]} in the package"[:120] if datei else sonst[1][:120] if sonst else ""}
    d = _json(_holen(adresse(art, name, version), stop))
    if art == "npm":
        return {"version": str(d.get("version") or version), "neueste": "" if version else str(d.get("version") or ""),
                "lizenz": _lizenz(d.get("license") or d.get("licenses")), "wo": ""}
    if art == "pypi":
        i = d.get("info") or {}
        klassen = [c.rpartition(" :: ")[2] for c in i.get("classifiers") or [] if c.startswith("License :: ") and c.count(" :: ") > 1]
        frei = i.get("license") if len(str(i.get("license") or "")) < 60 else ""
        return {"version": str(i.get("version") or version), "neueste": "" if version else str(i.get("version") or ""),
                "lizenz": _lizenz(i.get("license_expression") or frei or klassen), "wo": ""}
    fassungen = (d.get("packages") or {}).get(name) or []
    fertig = [f for f in fassungen if re.fullmatch(r"v?[\d.]+", str(f.get("version")))]
    da = next((f for f in fassungen if version and str(f.get("version")).lstrip("v") == version.lstrip("v")), None) if version else fertig[0] if fertig else None
    if not da:
        raise Fehler(f"version {version} not found" if version else "no versions found")
    lizenz = next((f["license"] for f in fassungen[fassungen.index(da)::-1] if f.get("license")), "")      # gekürzte Liste: Gleiches fehlt
    return {"version": da["version"].lstrip("v"), "neueste": fertig[0]["version"].lstrip("v") if fertig else "", "lizenz": _lizenz(lizenz), "wo": ""}


def urteil(lizenz: str) -> str:
    """Was die Lizenz für ein kommerzielles Programm heißt. Unbekanntes ist nie „erlaubt“."""
    teile = [t.strip(" ()") for t in re.split(r"(?i)\s+or\s+", lizenz) if t.strip(" ()")]
    def frei(t):
        return all(u.strip(" ()").lower() in FREI for u in re.split(r"(?i)\s+and\s+|,", t))
    if any(map(frei, teile)):
        return "commercial use allowed. Keep the licence text and copyright notice"
    if _COPYLEFT.search(lizenz):
        return "copyleft: it puts conditions on distributed programs. Ask the user before adding it"
    return "UNCLEAR. Read the licence of the package and ask the user before adding it"


def luecken(art: str, name: str, version: str, stop) -> list[dict]:
    d = _json(_holen(OSV, stop, {"package": {"name": name, "ecosystem": ARTEN[art][0]}, "version": version}))
    return [v for v in d.get("vulns") or [] if isinstance(v, dict) and not v.get("withdrawn")]


def _zeile(v: dict) -> str:
    ids = [str(v.get("id"))] + [str(a) for a in v.get("aliases") or [] if str(a).startswith("CVE-")]
    stufe = str((v.get("database_specific") or {}).get("severity") or "").lower()
    return f"- {', '.join(ids)}" + (f" ({stufe})" if stufe else "") + f": {' '.join(str(v.get('summary') or '').split())[:160]}"


def nachsehen(root: Path, dateien, art: str, name: str, version: str, erlaubt, stop=lambda: False) -> tuple[str, str]:
    """(Text fürs Modell, Kurztext). erlaubt(url) → None oder der Grund, warum die Adresse nicht abgerufen werden darf."""
    da, wer = installiert(root, art, name, dateien)
    geprueft = [version] if version else da[:MAX_ORTE]
    out = [f"{name} ({ARTEN[art][0]})", "In this project: " + (", ".join(da) if da else "not installed")]
    out += ["Required by:"] + [f"- {w}" for w in wer[:MAX_ORTE]] + ([f"- … and {len(wer) - MAX_ORTE} more"] if len(wer) > MAX_ORTE else []) if wer else []
    if nein := erlaubt(adresse(art, name)):
        return "\n".join([*out, nein]), sprache.t("nur im Projekt nachgesehen")
    neu = verzeichnis(art, name, "", stop)
    out.append(f"Newest version: {neu['version']}")
    kurz, ziele = [], []
    for v in geprueft or [neu["version"]]:
        hier = neu if v == neu["version"] else verzeichnis(art, name, v, stop)
        out.append(f"\n{name} {v}\nLicence: {hier['lizenz'] or 'not stated'}" + (f" ({hier['wo']})" if hier["wo"] else "") + f" – {urteil(hier['lizenz'])}.")
        if nein := erlaubt(f"{OSV}?{urllib.parse.urlencode({'package': name, 'version': v})}"):
            out.append("Known vulnerabilities: not checked. " + nein)
            continue
        try:
            funde = luecken(art, name, v, stop)
        except web.WebError as e:
            out.append(f"Known vulnerabilities: could not be checked ({e}). Do not say that there are none.")
            kurz.append(sprache.t("{0}: Lücken nicht prüfbar", v))
            continue
        if not funde:
            out.append("Known vulnerabilities: none at osv.dev.")
            kurz.append(sprache.t("{0}: keine bekannten Lücken", v))
            continue
        out += [f"Known vulnerabilities: {len(funde)}", *map(_zeile, funde[:MAX_LUECKEN])]
        ziel, offen = v, []
        for _ in range(RUNDEN):                     # auch die Fassung mit der Behebung kann Lücken haben
            naechstes, offen = behoben_in(funde, name, ziel)
            if not naechstes:
                break
            ziel, funde = naechstes, luecken(art, name, naechstes, stop)
            if not funde:
                break
        if ziel != v and not funde:
            verzeichnis(art, name, ziel, stop)      # gibt es sie wirklich?
            haupt = nr(ziel)[0] != nr(v)[0]
            out.append(f"Lowest version without known vulnerabilities: {ziel}" + (" (new major version, check the changelog for breaking changes)" if haupt else "") + ".")
            ziele.append(ziel)
            kurz.append(sprache.t("{0}: Lücken, behoben in {1}", v, ziel))
        else:
            out.append("No version that fixes all of them is known" + (f" (open: {', '.join(offen[:6])})" if offen else "") + ". Tell the user.")
            kurz.append(sprache.t("{0}: Lücken ohne Behebung", v))
    if ziele and art == "npm" and any(" needs " in w for w in wer):
        out.append("\nIf a range above does not allow the fixed version, first look for a newer version of the package that requires it. "
                   "An entry in `overrides` is the last resort and needs a test run.")
    return "\n".join(out), "; ".join(kurz) or sprache.t("Lizenz: {0}", neu["lizenz"] or "?")


# ---------------------------------------------------------------- Werkzeug
def specs(root, dateien, settings) -> list[dict]:
    """Nur in Projekten mit Paketen und nur, wenn das Internet nicht aus ist."""
    if settings.get("unattended") or settings.get("messlauf") or (settings.get("web_access") or "fragen") == "aus" or not (da := arten(root, dateien)):
        return []
    from .tools import _fn
    return [_fn(TOOL, "Look up a package in one step: the version installed in this project and which packages require it, the newest version, its "
                "licence (is commercial use allowed?), known vulnerabilities and the lowest version that fixes them. Use it before adding or "
                "updating a dependency and for security alerts, instead of web_search.",
                {"name": {"type": "string", "description": "Package name, e.g. axios or vendor/package"},
                 "version": {"type": "string", "description": "Version to check. Default: the installed one, otherwise the newest"},
                 "registry": {"type": "string", "enum": da}}, ["name"])]


def pruefen(root, dateien, name: str, version: str, registry: str) -> tuple[str, str, str]:
    """Angaben des Modells → (Verzeichnis, Name, Version) oder ein Fehler, der sagt, was fehlt."""
    da = arten(root, dateien)
    art = str(registry or "").strip().lower() or (da[0] if len(da) == 1 else "composer" if "composer" in da and re.fullmatch(_NAME["composer"], name) else "")
    if not art and len(da) > 1:
        art = next((a for a in da if re.fullmatch(_NAME[a], name) and installiert(root, a, name, dateien)[0]), "")
    if art not in ARTEN:
        raise Fehler(f"give `registry`: {', '.join(da or ARTEN)}")
    if not re.fullmatch(_NAME[art], name) or len(name) > 214:
        raise Fehler(f"'{name[:60]}' is not a valid {ARTEN[art][0]} package name")
    if version and not _VERSION.fullmatch(version):
        raise Fehler(f"'{version[:40]}' is not a version. Give an exact one such as 1.2.3")
    return art, name, version
