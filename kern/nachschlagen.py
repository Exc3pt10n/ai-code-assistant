"""Nachschlagen statt erfinden: Gibt es diesen Hook, diese Funktion, diesen Schlüssel wirklich?

Im Vergleich vom 25.12.2026 benutzte das Modell zweimal einen WordPress-Hook, den es nicht gibt, und suchte vorher sogar
nach WordPress auf der Platte. Der Selbsttest baute den erfundenen Hook nach und bestand. Dieses Modul gibt dem Modell
etwas zum Nachsehen, ohne Internet:

* Pakete, die für das Projekt installiert sind (node_modules, vendor, .venv, NuGet samt .NET-Beschreibungen)
* für WordPress-Plugins und -Themes den Quelltext von WordPress und den verwendeten Plugins. Er liegt nie im Projekt;
  die App lädt ihn auf Wunsch unter „Werkzeuge einrichten“ nach `<Datenordner>/werkzeuge/nachschlagen/`.
* für Projekte mit strukturierten Daten die Typen und Angaben von schema.org (schemaorg.py), auf demselben Weg geladen
* was Plugins für ihr Gebiet beisteuern (schnittstelle.Nachschlagewerk), etwa OpenUI5, ebenso

`run_tool` beantwortet Fragen des Modells, `pruefe` sieht neu geschriebene PHP-Zeilen auf Namen durch, die es im Quelltext
von WordPress oder dem Plugin nicht gibt. Gemeldet wird nur, wozu es einen sehr ähnlichen echten Namen gibt.
Alles andere kann aus einem Plugin oder einer Version stammen, die hier nicht vorliegt.
"""
from __future__ import annotations

import bisect
import difflib
import hashlib
import json
import os
import re
import shutil
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import abapnamen, plugins, schemaorg, sprache

TOOL = "lookup_api"
FORMAT = 1                      # Aufbau von index.json
GRENZE_SEKUNDEN = 8.0           # eine Suche in installierten Paketen
GRENZE_DATEI = 3_000_000
ZEICHEN = 6000                  # Antwort an das Modell
ENDUNGEN = {"js": (".d.ts", ".d.mts", ".d.cts", ".js", ".mjs", ".cjs", ".ts"), "py": (".py", ".pyi"), "php": (".php",),
            "cs": (".xml",)}

# Verbreitete Plugins, an deren Funktionen, Klassen oder Hooks andere Plugins andocken: Kürzel auf wordpress.org → Merkmal
PLUGINS = {
    "woocommerce": r"\bWooCommerce\b|\bwc_get_\w+|\bWC\(\)|['\"]woocommerce_\w+",
    "elementor": r"\\?Elementor\\|['\"]elementor/",
    "advanced-custom-fields": r"\bget_field\s*\(|\bacf_\w+\s*\(|['\"]acf/",
    "contact-form-7": r"\bWPCF7_\w+|['\"]wpcf7_\w+",
    "wordpress-seo": r"\bWPSEO_\w+|['\"]wpseo_\w+",
    "seo-by-rank-math": r"\\?RankMath\\|['\"]rank_math/",
    "easy-digital-downloads": r"\bedd_get_\w+|['\"]edd_\w+",
    "buddypress": r"\bbp_get_\w+|\bbuddypress\(\)",
    "bbpress": r"\bbbp_get_\w+",
}
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,80}\Z")


@dataclass
class Quelle:
    name: str
    version: str
    ordner: Path
    art: str                                        # js, py, php, cs, „wp“ (Quelltext mit Index), „schema“, „abap“ oder „werk“ (Plugin)
    dateien: list[Path] | None = field(default=None, repr=False)
    werk: plugins.Nachschlagewerk | None = field(default=None, repr=False)

    @property
    def titel(self) -> str:
        return f"{self.name} {self.version}".strip()


# ------------------------------------------------------------------------------------------ WordPress: Bedarf und Ordner
def basis() -> Path:
    """Ordner der geladenen Quelltexte. KERN_NACHSCHLAGEN zeigt auf einen anderen, z. B. bei getrenntem Datenordner."""
    if os.environ.get("KERN_NACHSCHLAGEN"):
        return Path(os.environ["KERN_NACHSCHLAGEN"])
    from . import werkzeuge
    return werkzeuge.base() / "nachschlagen"


def bedarf(root, plugins_aus=frozenset()) -> list[str]:
    """Was braucht dieses Projekt zum Nachschlagen? WordPress samt verwendeten Plugins, schema.org, OpenUI5, SAP-Standard oder nichts."""
    if root is None:
        return []
    return _wp_bedarf(Path(root)) + [m.SLUG for m in (schemaorg,) if m.gebraucht(root)] \
        + [w.slug for w in plugins.werke(plugins_aus) if w.gebraucht(root)] + [m.SLUG for m in (abapnamen,) if m.gebraucht(root)]


def anzeige(slug: str) -> str:
    return {"wordpress": "WordPress", schemaorg.SLUG: "schema.org", abapnamen.SLUG: sprache.t("SAP-Standard (ABAP)"),
            **{w.slug: w.name for w in plugins.werke()}}.get(slug, slug)


def _wp_bedarf(root: Path) -> list[str]:
    from .sprachserver import ist_wordpress
    if not ist_wordpress(root):
        return []
    muster = {slug: re.compile(m) for slug, m in PLUGINS.items()}
    da: set[str] = set()
    gelesen = 0
    for p in _php_dateien(root):
        gelesen += 1
        if gelesen > 800:
            break
        text = _lesen(p)
        kopf = re.search(r"^[\s*#/]*Requires Plugins:\s*(.+)$", text[:8000], re.M | re.I)
        if kopf:
            da.update(s for s in (x.strip().lower() for x in kopf.group(1).split(",")) if _SLUG.match(s))
        da.update(slug for slug, m in muster.items() if slug not in da and m.search(text))
    return ["wordpress", *sorted(da - {"wordpress", schemaorg.SLUG, abapnamen.SLUG} - {w.slug for w in plugins.werke()})]


def stand() -> tuple:
    """Welche Quelltexte sind geladen? Ändert sich das, bekommt das Modell eine neue Werkzeugliste."""
    try:
        return tuple(sorted((d.name, (d / "quelle.json").stat().st_mtime) for d in basis().iterdir() if vorhanden(d.name)))
    except OSError:
        return ()


def vorhanden(slug: str) -> bool:
    return bool(_SLUG.match(slug)) and (basis() / slug / "quelle.json").is_file()


def fehlend(root, plugins_aus=frozenset()) -> list[str]:
    return [s for s in bedarf(root, plugins_aus) if not vorhanden(s)]


def _php_dateien(root: Path):
    for ordner, unter, dateien in os.walk(root):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u not in ("node_modules", "vendor"))
        for f in sorted(dateien):
            if f.lower().endswith(".php"):
                yield Path(ordner, f)


def _lesen(p: Path) -> str:
    try:
        if p.is_symlink() or p.stat().st_size > GRENZE_DATEI:
            return ""
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


# ------------------------------------------------------------------------------------------ Quelltexte laden
WP_VERSION = "https://api.wordpress.org/core/version-check/1.7/"
WP_ZIP = "https://wordpress.org/wordpress-{0}.zip"
PLUGIN_INFO = "https://api.wordpress.org/plugins/info/1.2/?action=plugin_information&request[slug]={0}"
PLUGIN_SUMMEN = "https://downloads.wordpress.org/plugin-checksums/{0}/{1}.json"
GRENZE_ENTPACKT = 400_000_000
_FASSUNG = re.compile(r"\d[\w.\-]{0,30}\Z")


def laden(slugs: list[str], log=print, progress=None) -> str:
    """Quelltexte von wordpress.org holen, prüfen und nur die PHP-Dateien behalten. Ausgeführt wird davon nichts."""
    fertig = []
    for i, slug in enumerate(slugs):
        if not _SLUG.match(slug):
            continue
        fort = lambda x, i=i: progress((i + x) / len(slugs)) if progress else None  # noqa: E731
        if holen := {**{m.SLUG: m.laden for m in (schemaorg, abapnamen)}, **{w.slug: w.laden for w in plugins.werke()}}.get(slug):
            fertig.append(holen(basis() / slug, log, fort))
        else:
            fertig.append(_core_laden(log, fort) if slug == "wordpress" else _plugin_laden(slug, log, fort))
    return ", ".join(fertig)


def _core_laden(log, progress) -> str:
    from .werkzeuge import ToolError, _get, download
    v = str(json.loads(_get(WP_VERSION))["offers"][0]["version"])
    if not _FASSUNG.match(v):
        raise ToolError(sprache.t("wordpress.org nennt keine gültige Version – abgebrochen."))
    url = WP_ZIP.format(v)
    soll = _get(url + ".sha1").decode("ascii", "replace").split()
    log(sprache.t("Lade {0} zum Nachschlagen …", f"WordPress {v}"))
    f = download(url, None, progress)
    try:
        if not soll or hashlib.sha1(f.read_bytes()).hexdigest() != soll[0].lower():
            raise ToolError(sprache.t("Prüfsumme stimmt nicht für {0} – Download verworfen.", url.rsplit("/", 1)[-1]))
        _entpacken(f, "wordpress", "WordPress", v, None, ohne=("wp-content",))
    finally:
        f.unlink(missing_ok=True)
    return f"WordPress {v}"


def _plugin_laden(slug: str, log, progress) -> str:
    from .werkzeuge import ToolError, _get, download
    info = json.loads(_get(PLUGIN_INFO.format(slug)))
    v, url = str(info.get("version") or ""), str(info.get("download_link") or "")
    if not _FASSUNG.match(v) or not url.startswith("https://downloads.wordpress.org/plugin/"):
        raise ToolError(sprache.t("wordpress.org nennt keine gültige Version – abgebrochen."))
    name = re.sub(r"\s+", " ", re.split(r"&\S+;| [–|-] ", str(info.get("name") or slug))[0]).strip()[:40] or slug
    summen = {}
    for rel, d in (json.loads(_get(PLUGIN_SUMMEN.format(slug, v))).get("files") or {}).items():
        wert = d.get("sha256") if isinstance(d, dict) else None
        summen[rel] = {wert} if isinstance(wert, str) else set(wert or ())
    if not summen:
        raise ToolError(sprache.t("wordpress.org nennt keine Prüfsummen für {0} – abgebrochen.", name))
    log(sprache.t("Lade {0} zum Nachschlagen …", f"{name} {v}"))
    f = download(url, None, progress)
    try:
        _entpacken(f, slug, name, v, summen)
    finally:
        f.unlink(missing_ok=True)
    return f"{name} {v}"


def _entpacken(archiv: Path, slug: str, name: str, version: str, summen: dict[str, set] | None, ohne=()) -> None:
    """PHP-Dateien aus dem Archiv nach basis()/slug, ohne den obersten Ordner. summen: SHA-256 je Datei."""
    from .werkzeuge import ToolError, _safe_target
    ziel = basis() / slug
    tmp = ziel.with_name(slug + ".neu")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        gesamt = 0
        with zipfile.ZipFile(archiv) as z:
            for info in z.infolist():
                teile = tuple(info.filename.replace("\\", "/").split("/"))[1:]
                if info.is_dir() or not info.filename.lower().endswith(".php") or not teile or teile[0] in ohne \
                        or info.file_size > GRENZE_DATEI:
                    continue
                t = _safe_target(tmp, teile)
                gesamt += info.file_size
                if t is None or "" in teile:
                    continue
                if gesamt > GRENZE_ENTPACKT:
                    raise ToolError(sprache.t("Das Archiv von {0} ist unerwartet groß – abgebrochen.", name))
                inhalt = z.read(info)
                if summen is not None and hashlib.sha256(inhalt).hexdigest() not in summen.get("/".join(teile), ()):
                    raise ToolError(sprache.t("Prüfsumme stimmt nicht für {0} – Download verworfen.", "/".join(teile)))
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(inhalt)
        if not gesamt:
            raise ToolError(sprache.t("Das Archiv von {0} enthält keinen Quelltext – abgebrochen.", name))
        idx = index_bauen(tmp)
        (tmp / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (tmp / "quelle.json").write_text(json.dumps({"name": name, "version": version}, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(ziel, ignore_errors=True)
        tmp.rename(ziel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------------------------------ Index für PHP-Quelltext
_BLOCK = re.compile(r"/\*(?=[\s*]).*?\*/", re.S)
_ZEILENKOMMENTAR = re.compile(r"^[ \t]*(?://|#(?!\[))[^\n]*", re.M)
_DEF = re.compile(r"\b(function|class|interface|trait)\s+&?\s*([A-Za-z_]\w*)")
_AUSLOESER = re.compile(r"\b(apply_filters|do_action)(?:_ref_array|_deprecated)?\s*\(\s*")
_AUFRUF = re.compile(r"(?<![>:\w$\\])([a-z_]\w+)\s*\(\s*(['\"])([A-Za-z][\w-]{1,60})\2\s*[,)]")
_LITERAL = re.compile(r"(['\"])([A-Za-z_][\w-]{2,80})\1")
_KEIN_AUFRUF = re.compile(r"\b(?:function|new)\s+$")
VIELE = 60              # so viele verschiedene Werte: der Schlüssel ist frei wählbar, keine feste Auswahl


def _ohne_kommentare(text: str) -> str:
    """Kommentare leeren, Zeilennummern bleiben gleich."""
    leer = lambda m: re.sub(r"[^\n]+", "", m.group())  # noqa: E731
    return _ZEILENKOMMENTAR.sub("", _BLOCK.sub(leer, text))


def _hook_muster(text: str, i: int) -> str | None:
    """Erstes Argument ab Stelle i als Muster, Variables als „*“: "save_post_{$x}" und 'a_' . $b → save_post_* und a_*."""
    out, ende = "", min(len(text), i + 400)
    while i < ende:
        c = text[i]
        if c in "'\"":
            j = i + 1
            while j < ende and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            teil = text[i + 1:j]
            out += re.sub(r"\{\$[^}]*\}|\$\w+(?:->\w+|\[[^\]]*\])?", "*", teil) if c == '"' else teil
            i = j + 1
        elif c in ",)":
            break
        elif c.isspace() or c == ".":
            i += 1
        else:                                       # Variable, Methodenaufruf … bis zum nächsten Punkt, Komma oder Ende
            tiefe = 0
            while i < ende and (tiefe or text[i] not in ",)" and not (text[i] == "." and text[i - 1].isspace())):
                tiefe += (text[i] in "([") - (text[i] in ")]")
                i += 1
            out += "*"
    out = re.sub(r"\*+", "*", out)
    return out if re.fullmatch(r"[\w*/.:\-]{3,120}", out) and out != "*" else None


def index_bauen(ordner: Path) -> dict:
    """Funktionen, Hooks, feste Werte und Aufrufe mit festem ersten Wert aus dem Quelltext unter `ordner`."""
    dateien: list[str] = []
    defs: dict[str, list] = {}
    hooks: dict[str, list] = {}
    werte: dict[str, list] = {}
    rufe: dict[str, list] = {}
    for p in _php_dateien(ordner):
        roh = _lesen(p)
        if not roh:
            continue
        text = _ohne_kommentare(roh)
        nr = len(dateien)
        dateien.append(p.relative_to(ordner).as_posix())
        umbrueche = [m.start() for m in re.finditer("\n", text)]
        zeile = lambda pos, u=umbrueche: bisect.bisect_left(u, pos) + 1  # noqa: E731
        for m in _DEF.finditer(text):
            defs.setdefault(m.group(2), []).append([m.group(1), nr, zeile(m.start())])
        for m in _AUSLOESER.finditer(text):
            name = _hook_muster(text, m.end())
            if name:
                art = "filter" if m.group(1) == "apply_filters" else "action"
                hooks.setdefault(name, []).append([art, nr, zeile(m.start())])
        for m in _AUFRUF.finditer(text):
            if not _KEIN_AUFRUF.search(text[max(0, m.start() - 12):m.start()]):
                liste = rufe.setdefault(m.group(1), [])
                if len(liste) < VIELE and m.group(3) not in liste:
                    liste.append(m.group(3))
        for m in _LITERAL.finditer(text):
            werte.setdefault(m.group(2), [nr, zeile(m.start())])
    return {"format": FORMAT, "dateien": dateien, "defs": defs, "hooks": hooks, "werte": werte, "rufe": rufe}


_indexe: dict[str, tuple[float, dict]] = {}
_sperre = threading.Lock()


def index(q: Quelle) -> dict:
    """Index der Quelle, aus dem Speicher, von der Platte oder neu gebaut."""
    datei = q.ordner / "index.json"
    with _sperre:
        try:
            stand = (q.ordner / "quelle.json").stat().st_mtime
        except OSError:
            stand = 0.0
        alt = _indexe.get(str(q.ordner))
        if alt and alt[0] == stand:
            return alt[1]
        idx = None
        try:
            idx = json.loads(datei.read_text(encoding="utf-8"))
            if idx.get("format") != FORMAT:
                idx = None
        except (OSError, ValueError, AttributeError):
            pass
        if idx is None:
            idx = index_bauen(q.ordner)
            try:
                tmp = datei.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                tmp.replace(datei)
            except OSError:
                pass                                # ohne gespeicherten Index dauert nur der nächste Start länger
        _indexe[str(q.ordner)] = (stand, idx)
        return idx


# ------------------------------------------------------------------------------------------ Quellen eines Projekts
def quellen(root, plugins_aus=frozenset()) -> list[Quelle]:
    """Was liegt für dieses Projekt zum Nachschlagen auf dem PC? Nur unmittelbar eingetragene Pakete."""
    root = Path(root)
    out: list[Quelle] = []
    werke = [lambda r, w=w: werk_quelle(w, r) for w in plugins.werke(plugins_aus)]
    for f in (_wp_quellen, _schema_quellen, *werke, abap_quellen, _js_quellen, _php_quellen, _py_quellen, _cs_quellen):
        try:
            out += f(root)
        except (OSError, ValueError, AttributeError, TypeError):
            continue                                # kaputte package.json o. Ä.: diese Sprache fehlt dann eben
    return out


def _json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _innen(p: Path, oben: Path) -> bool:
    """Paketnamen stammen aus dem Projekt: „../..“ und Verknüpfungen dürfen nicht hinausführen."""
    try:
        return p.is_dir() and p.resolve().is_relative_to(oben.resolve())
    except (OSError, ValueError):
        return False


def _wp_quellen(root: Path) -> list[Quelle]:
    b = basis()
    if not b.is_dir():
        return []
    out = []
    for slug in _wp_bedarf(root):
        if vorhanden(slug):
            d = _json(b / slug / "quelle.json")
            out.append(Quelle(str(d.get("name") or slug), str(d.get("version") or ""), b / slug, "wp"))
    return out


def _schema_quellen(root: Path) -> list[Quelle]:
    if not vorhanden(schemaorg.SLUG) or not schemaorg.gebraucht(root):
        return []
    d = basis() / schemaorg.SLUG
    return [Quelle("schema.org", str(_json(d / "quelle.json").get("version") or ""), d, "schema")]


def werk_quelle(werk: plugins.Nachschlagewerk, root: Path) -> list[Quelle]:
    if not vorhanden(werk.slug) or not werk.gebraucht(root):
        return []
    d = basis() / werk.slug
    return [Quelle(werk.name, str(_json(d / "quelle.json").get("version") or ""), d, "werk", werk=werk)]


def abap_quellen(root: Path) -> list[Quelle]:
    if not vorhanden(abapnamen.SLUG) or not abapnamen.gebraucht(root):
        return []
    d = basis() / abapnamen.SLUG
    return [Quelle("SAP standard (ABAP)", str(_json(d / "quelle.json").get("version") or ""), d, "abap")]


def _js_quellen(root: Path) -> list[Quelle]:
    pk = _json(root / "package.json")
    namen: list[str] = []
    for teil in ("dependencies", "devDependencies", "peerDependencies"):
        d = pk.get(teil)
        namen += [n for n in d if n not in namen] if isinstance(d, dict) else []
    out = []
    for n in namen:
        p = root / "node_modules" / n
        if _innen(p, root):
            out.append(Quelle(n, str(_json(p / "package.json").get("version") or ""), p, "js"))
    return out


def _php_quellen(root: Path) -> list[Quelle]:
    c = _json(root / "composer.json")
    out = []
    for teil in ("require", "require-dev"):
        d = c.get(teil)
        for n in d if isinstance(d, dict) else ():
            p = root / "vendor" / n
            if "/" in n and _innen(p, root):
                out.append(Quelle(n, "", p, "php"))
    return out


def _py_quellen(root: Path) -> list[Quelle]:
    out = []
    for venv in (".venv", "venv", "env"):
        orte = [root / venv / "Lib" / "site-packages", *sorted((root / venv).glob("lib/python3*/site-packages"))]
        for ort in orte:
            if not _innen(ort, root):
                continue
            for info in sorted(ort.glob("*.dist-info")):
                name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
                oben = info / "top_level.txt"
                pakete = _lesen(oben).split() if oben.is_file() else [name]
                for pkg in pakete:
                    if name.lower() not in ("pip", "setuptools", "wheel") and _innen(ort / pkg, root):
                        out.append(Quelle(name, version, ort / pkg, "py"))
            if out:
                return out
    return out


def _cs_quellen(root: Path) -> list[Quelle]:
    pakete: dict[str, str] = {}
    gefunden = False
    for i, p in enumerate(root.rglob("*.csproj")):
        if i >= 30:
            break
        gefunden = True
        for m in re.finditer(r"<PackageReference\b([^>]*)>", _lesen(p)):
            n, v = re.search(r'Include="([\w.\-]+)"', m.group(1)), re.search(r'Version="([\w.\-]+)"', m.group(1))
            if n:
                pakete.setdefault(n.group(1), v.group(1) if v else "")
    if not gefunden:
        return []
    out = []
    lager = Path(os.environ.get("NUGET_PACKAGES") or Path.home() / ".nuget" / "packages")
    for n, v in pakete.items():
        ort = lager / n.lower()
        if not _innen(ort, lager):
            continue
        if not v or not _innen(ort / v, lager):
            v = max((d.name for d in ort.iterdir() if d.is_dir()), key=_versionsschluessel, default="")
        if v:
            out.append(Quelle(n, v, ort / v, "cs"))
    dotnet = shutil.which("dotnet")
    if dotnet:
        ref = Path(dotnet).resolve().parent / "packs" / "Microsoft.NETCore.App.Ref"
        v = max((d.name for d in ref.iterdir()), key=_versionsschluessel, default="") if ref.is_dir() else ""
        if v:
            out.append(Quelle(".NET", v, ref / v / "ref", "cs"))
    return out


def _versionsschluessel(v: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", v)] or [0]


# ------------------------------------------------------------------------------------------ Ähnliche Namen
def _teile(name: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()) if t]


def _nah(a: list[str], b: list[str]) -> bool:
    """Enthält der längere Name den kürzeren in gleicher Reihenfolge, mit höchstens zwei Teilen mehr?"""
    kurz, lang = sorted((a, b), key=len)
    rest = iter(lang)
    return len(lang) - len(kurz) <= 2 and all(t in rest for t in kurz)


def aehnlich(name: str, namen, anzahl: int = 8, streng: bool = False) -> list[str]:
    """Echte Namen, die dem gesuchten ähneln, beste zuerst. streng: nur solche, bei denen eine Verwechslung naheliegt."""
    ziel = _teile(name)
    if not ziel:
        return []
    menge, treffer = set(ziel), []
    for n in namen:
        if n == name or "*" in n:
            continue
        t = _teile(n)
        gemeinsam = menge & set(t)
        if not gemeinsam or len(t) == 1 < len(ziel):
            continue                                # „get“ ähnelt nicht „wc_get_page“
        if _nah(ziel, t) and not (streng and len(t) < 3 and len(t) < len(ziel)):
            wert = 1.0 - 0.05 * abs(len(t) - len(ziel))
        else:
            jaccard = len(gemeinsam) / len(menge | set(t))
            if jaccard < (0.5 if streng else 0.34):
                continue
            wert = 0.5 * jaccard + 0.5 * difflib.SequenceMatcher(None, name.lower(), n.lower()).ratio()
            if streng and wert < 0.72:
                continue
        treffer.append((-wert, len(n), n))
    return [n for _, _, n in sorted(treffer)[:anzahl]]


# ------------------------------------------------------------------------------------------ Werkzeug für das Modell
def specs(da: list[Quelle]) -> list[dict]:
    if not da:
        return []
    kurz = ", ".join(q.titel for q in da[:6]) + (f" and {len(da) - 6} more" if len(da) > 6 else "")
    return [{"type": "function", "function": {
        "name": TOOL,
        "description": "Check in the installed source code or docs whether a name from a library really exists and how it is "
                       "used: function, class, hook, event, option key, schema.org type or property, UI5 control with its "
                       "properties and events, SAP class with its methods and parameters (cl_salv_table=>factory), SAP table or CDS "
                       "view. Offline. Use it before you use such a name from "
                       f"memory. Available: {kurz}.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "One exact name, e.g. a function or hook. A part of a name lists similar ones."},
            "library": {"type": "string", "description": "Optional: only this library"}}, "required": ["name"]}}}]


def label(args: dict) -> str:
    return sprache.t("Schlage „{0}“ nach", args.get("name", ""))


def run_tool(da: list[Quelle], args: dict, stop=lambda: False):
    from .tools import ToolResult
    name = str(args.get("name") or "").strip().strip("'\"`").removesuffix("()")
    if not name or len(name) > 200:
        return ToolResult("Error: 'name' must be one name, e.g. a function or a hook.", sprache.t("leerer Name"), ok=False)
    wahl = str(args.get("library") or "").strip().lower()
    aktiv = [q for q in da if wahl in q.name.lower()] or da if wahl else da
    kern = re.split(r"::|->|\\|\.(?=\w+$)", name)[-1] or name
    funde: list[str] = []
    ahn: list[str] = []
    zeit = time.monotonic() + GRENZE_SEKUNDEN
    unvollstaendig = False
    for q in aktiv:
        if stop():
            break
        if q.art == "wp":
            f, a = _wp_nachsehen(q, name if name in index(q)["hooks"] else kern)
        elif q.art == "schema":
            f, a = schemaorg.nachsehen(q.ordner, q.titel, re.split(r"[/:.#]", kern)[-1] or kern)
        elif q.werk:
            f, a = q.werk.nachsehen(q.ordner, q.titel, name)
        elif q.art == "abap":
            f, a = abapnamen.nachsehen(q.ordner, q.titel, name)
        else:
            f, a, ganz = _paket_nachsehen(q, kern, zeit, stop)
            unvollstaendig |= not ganz
        funde += f
        ahn += [f"{n} ({q.name}{', ' + wo if wo else ''})" for n, wo in a]
    wo = ", ".join(q.titel for q in aktiv[:10]) + (" …" if len(aktiv) > 10 else "")
    grenze = "\n[Search stopped at the time limit; give 'library' to narrow it.]" if unvollstaendig else ""
    if funde:
        text = "\n\n".join(funde)
        if len(text) > ZEICHEN:
            text = text[:ZEICHEN].rsplit("\n", 1)[0] + "\n[… cut]"
        mehr = f"\n\nSimilar names: {'; '.join(ahn[:6])}" if ahn else ""
        return ToolResult(text + mehr + grenze, sprache.t("gefunden in {0}", ", ".join(dict.fromkeys(
            x.split("]", 1)[0].lstrip("[") for x in funde))[:120]))
    if any(q.art == "abap" for q in aktiv):
        nah = "\nSimilar names that do exist: " + "; ".join(ahn[:12]) if ahn else ""
        return ToolResult(f"'{name}' is not in: {wo}. {abapnamen.UNVOLLSTAENDIG}{nah}\nPrefer a listed name if it does the same. If you "
                          "keep this one, say in your final answer that it is unconfirmed.", sprache.t("nicht nachprüfbar"))
    text = f"'{name}' does NOT exist in: {wo}." if not unvollstaendig else f"'{name}' was not found in the part searched of: {wo}."
    if ahn:
        text += "\nSimilar names that do exist: " + "; ".join(ahn[:12])
    text += ("\nDo not use the name unless this project defines it itself. If it belongs to something not listed here, you "
             "cannot verify it: say so in your final answer.")
    return ToolResult(text + grenze, sprache.t("gibt es nicht") if not unvollstaendig else sprache.t("nichts gefunden"))


def _stelle(q: Quelle, rel: str, zeile: int, nach: int) -> str:
    """Zeilen ab `zeile` samt Beschreibung darüber. Bei Funktionen höchstens bis zur nächsten auf gleicher Ebene."""
    zeilen = _lesen(q.ordner / rel).splitlines()
    i = zeile - 1
    if not 0 <= i < len(zeilen):
        return ""
    oben = i
    while oben > 0 and i - oben < 40 and re.match(r"\s*(?:\*|/\*\*|#\[|@)", zeilen[oben - 1]):
        oben -= 1
    unten = min(len(zeilen), i + nach)
    if nach > 5:
        einzug = re.match(r"\s*", zeilen[i]).group()
        for j in range(i + 1, unten):
            if zeilen[j].rstrip() in (einzug + "}", einzug + "};"):
                unten = j + 1
                break
    return "\n".join(z[:400] for z in zeilen[oben:unten])


def _wp_nachsehen(q: Quelle, name: str) -> tuple[list[str], list[tuple[str, str]]]:
    idx = index(q)
    ort = lambda nr, z: f"{idx['dateien'][nr]}:{z}"  # noqa: E731
    out: list[str] = []
    for art, nr, z in idx["hooks"].get(name, [])[:2]:
        merke = " (its callback must return the first value)" if art == "filter" else ""
        out.append(f"[{q.titel}] {art} hook '{name}'{merke}, fired at {ort(nr, z)}:\n{_stelle(q, idx['dateien'][nr], z, 3)}")
    for art, nr, z in idx["defs"].get(name, [])[:3]:
        out.append(f"[{q.titel}] {art} {name}, {ort(nr, z)}:\n{_stelle(q, idx['dateien'][nr], z, 60 if art == 'function' else 25)}")
    rufe = idx["rufe"].get(name) or []
    if out and 1 < len(rufe) < VIELE:
        out.append(f"[{q.titel}] first values that {q.name} itself passes to {name}(): " + ", ".join(rufe[:40]))
    if not out:
        for m in _passende_muster(idx, name)[:2]:
            art, nr, z = idx["hooks"][m][0]
            out.append(f"[{q.titel}] no hook has exactly this name, but it fits the dynamic {art} hook '{m}' (* = variable part). It "
                       f"fires only if the variable part can have that value, check {ort(nr, z)}:\n"
                       f"{_stelle(q, idx['dateien'][nr], z, 3)}")
        if name in idx["werte"]:
            nr, z = idx["werte"][name]
            out.append(f"[{q.titel}] '{name}' is used as a text value, e.g. {ort(nr, z)}:\n{_stelle(q, idx['dateien'][nr], z, 2)}")
    ahn: list[tuple[str, str]] = [(n, idx["hooks"][n][0][0]) for n in aehnlich(name, idx["hooks"], 5)]
    ahn += [(n, idx["defs"][n][0][0]) for n in aehnlich(name, idx["defs"], 5)]
    ahn += [(n, "text value") for n in aehnlich(name, idx["werte"], 8) if n not in {a for a, _ in ahn}][:5]
    return out, ahn


_WORT = re.compile(r"[A-Za-z_$][\w$]{3,80}")


def _dateien(q: Quelle) -> list[Path]:
    if q.dateien is None:
        alle = []
        for ordner, unter, dateien in os.walk(q.ordner):
            unter[:] = sorted(u for u in unter if u not in ("node_modules", ".git", "test", "tests", "__tests__", "__pycache__"))
            alle += [Path(ordner, f) for f in sorted(dateien) if f.endswith(ENDUNGEN[q.art]) and ".min." not in f]
            if len(alle) > 6000:
                break
        # Beschreibungen (.d.ts, .pyi) zuerst: kürzer und genauer als der Programmcode
        q.dateien = sorted(alle, key=lambda p: not p.name.endswith((".d.ts", ".d.mts", ".d.cts", ".pyi")))
    return q.dateien


def _paket_nachsehen(q: Quelle, name: str, bis: float, stop) -> tuple[list[str], list[tuple[str, str]], bool]:
    """Volltextsuche in einem installierten Paket → (Fundstellen, ähnliche Namen, vollständig durchsucht?)"""
    wort = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
    definiert = re.compile(rf"\b(?:function|class|interface|type|enum|const|let|var|def|trait|namespace)\s+&?{re.escape(name)}(?![\w$])|"
                           rf"^\s*(?:(?:public|static|readonly|async|abstract|declare|export)\s+)*{re.escape(name)}\??\s*[(:<]|"
                           rf"<member name=\"\w:[^\"]*\b{re.escape(name)}(?=[\"(`.])", re.M)
    teile = [t for t in _teile(name) if len(t) > 3]
    lang = max(teile, key=len, default="").encode()
    gut: list[str] = []
    sonst: list[str] = []
    nachbarn: set[str] = set()
    for p in _dateien(q):
        if time.monotonic() > bis or stop():
            return (gut or sonst)[:3], [], False
        try:
            if p.is_symlink() or p.stat().st_size > GRENZE_DATEI:
                continue
            roh = p.read_bytes()
        except OSError:
            continue
        if name.encode() not in roh:
            if lang and len(nachbarn) < 4000 and lang in roh.lower():
                nachbarn.update(w for w in _WORT.findall(roh.decode("utf-8", "replace")) if lang.decode() in w.lower())
            continue
        text = roh.decode("utf-8", "replace")
        m = definiert.search(text) or (None if len(sonst) >= 3 else wort.search(text))
        if not m:
            continue
        rel = p.relative_to(q.ordner).as_posix()
        z = text.count("\n", 0, m.start() + len(m.group()) - len(m.group().lstrip())) + 1
        ist_def = bool(definiert.search(text))
        (gut if ist_def else sonst).append(
            f"[{q.titel}] {'declared' if ist_def else 'used'} in {rel}:{z}:\n" + _stelle(q, rel, z, 12 if ist_def else 2))
        if len(gut) >= 3:
            break
    funde = gut or sonst[:3]
    return funde, [] if funde else [(n, "") for n in aehnlich(name, nachbarn, 6)], True


# ------------------------------------------------------------------------------------------ Neue Zeilen prüfen
_EINHAENGEN = re.compile(r"\b(add_action|add_filter|remove_action|remove_filter|has_action|has_filter|did_action|did_filter|"
                         r"doing_action|doing_filter)\s*\(\s*(['\"])([\w/.:\-]{3,120})\2\s*[,)]")
_FUNKTION = re.compile(r"(?<![>:\w$\\])([a-z_][a-z0-9_]*)\s*\(")
_ABFRAGE = re.compile(r"(?:^|_)(?:get|is|has|find|fetch|load|locate)(?:_|$)")
_STATUS = re.compile(r"(?:new|publish|future|draft|pending|private|trash|auto-draft|inherit)_\w+\Z")
_EINFACH = {"wp", "get", "the", "is", "has", "add", "register", "update", "delete", "set", "remove", "do"}


@dataclass(frozen=True)
class Fund:
    path: str
    line: int
    name: str
    msg: str
    weich: bool = False                             # nur ein Hinweis: Die Quelle ist unvollständig

    def text(self) -> str:
        return f"{self.path}:{self.line}: {self.msg}"


def _passende_muster(idx: dict, name: str) -> list[str]:
    """Dynamische Hooks, auf die der Name passt, genaueste zuerst: update_{$typ}_metadata passt auf update_post_metadata."""
    tabelle = idx.get("_muster")
    if tabelle is None:
        tabelle = idx["_muster"] = [
            (m, re.compile(re.escape(m).replace(r"\*", r"[\w/.:\-]+") + r"\Z"))
            for m in idx["hooks"] if "*" in m and len(re.sub(r"[^A-Za-z]", "", m)) >= 4]
    return sorted((m for m, rx in tabelle if rx.match(name)), key=lambda m: -len(m))


def _neue_zeilen(alt: str | None, neu: str) -> set[int]:
    if alt is None:
        return set(range(1, neu.count("\n") + 2))
    a, b = alt.splitlines(), neu.splitlines()
    out: set[int] = set()
    for art, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if art in ("insert", "replace"):
            out.update(range(j1 + 1, j2 + 1))
    return out


def _kuerzel(indexe: list[dict]) -> dict[str, int]:
    """Anfänge, die eindeutig zu einer Bibliothek gehören: wc_, wp_, woocommerce_ …"""
    zahl: dict[str, int] = {}
    for idx in indexe:
        if "_kuerzel" not in idx:
            z: dict[str, int] = {}
            for n in [*(k for k, v in idx["defs"].items() if v[0][0] == "function"), *idx["hooks"]]:
                kopf = n.split("_", 1)[0]
                if "_" in n and "*" not in kopf:
                    z[kopf] = z.get(kopf, 0) + 1
            idx["_kuerzel"] = {k: n for k, n in z.items() if n >= 40 and k not in _EINFACH - {"wp"}}
        zahl.update(idx["_kuerzel"])
    return zahl


def pruefe(aenderungen: dict[str, tuple[str | None, str]], da: list[Quelle], projekt: dict[str, str], root=None) -> list[Fund]:
    """Neue Zeilen gegen das, was zum Nachschlagen vorliegt: schema.org, Werke der Plugins, SAP-Standard und, bei PHP, WordPress samt Plugins."""
    return _wp_pruefe(aenderungen, da, projekt) + [
        f for q in da if q.art == "schema" for f in schemaorg.pruefe(aenderungen, q.ordner)] + [
        f for q in da if q.werk for f in q.werk.pruefe(aenderungen, q.ordner, root)] + [
        f for q in da if q.art == "abap" for f in abapnamen.pruefe(aenderungen, q.ordner, root)]


def _wp_pruefe(aenderungen: dict[str, tuple[str | None, str]], da: list[Quelle], projekt: dict[str, str]) -> list[Fund]:
    """Neue PHP-Zeilen gegen den Quelltext von WordPress und Plugins.

    aenderungen: Pfad → (vorher, jetzt). projekt: Pfad → Inhalt der übrigen PHP-Dateien; was das Projekt selbst
    auslöst, definiert oder vorher schon benutzte, gilt als bekannt."""
    wp = [q for q in da if q.art == "wp"]
    php = {p: v for p, v in aenderungen.items() if p.lower().endswith(".php")}
    if not php or not any(q.ordner.name == "wordpress" for q in wp):
        return []
    indexe = [index(q) for q in wp]
    wer = ", ".join(q.titel for q in wp)
    kuerzel = _kuerzel(indexe)
    neu = {p: _ohne_kommentare(n) for p, (_a, n) in php.items()}
    vorher = "\n".join(_ohne_kommentare(t) for t in [*(a for a, _n in php.values() if a),
                                                    *(t for p, t in projekt.items() if p not in php)])
    alles = vorher + "\n" + "\n".join(neu.values())
    eigene_hooks = {m for x in _AUSLOESER.finditer(alles) if (m := _hook_muster(alles, x.end()))}
    eigene_muster = [re.compile(re.escape(m).replace(r"\*", r"[\w/.:\-]+") + r"\Z") for m in eigene_hooks if "*" in m]
    eigene_defs = {m.group(2) for m in _DEF.finditer(alles)}
    hooks = {n: v[0][0] for idx in reversed(indexe) for n, v in idx["hooks"].items()}
    funde: list[Fund] = []
    for rel, text in neu.items():
        zeilen = _neue_zeilen(php[rel][0] and _ohne_kommentare(php[rel][0]), text)
        nr = lambda m, t=text: t.count("\n", 0, m.start()) + 1  # noqa: E731
        for m in _EINHAENGEN.finditer(text):
            name, z = m.group(3), nr(m)
            if z not in zeilen or re.search(rf"['\"]{re.escape(name)}['\"]", vorher) or name in eigene_hooks \
                    or any(r.match(name) for r in eigene_muster):
                continue
            if name in hooks:
                if m.group(1) == "add_action" and all(v[0] == "filter" for idx in indexe for v in idx["hooks"].get(name, [])):
                    funde.append(Fund(rel, z, name, f"'{name}' is a filter, not an action: register it with add_filter, and the "
                                                    "callback must return its first argument, otherwise the value is lost."))
                continue
            nah = aehnlich(name, hooks, 4, streng=True)
            muster = [x for idx in indexe for x in _passende_muster(idx, name)]
            if muster or _STATUS.match(name):
                # Passt auf einen dynamischen Hook. Nur melden, wenn ein fester Hook fast genauso heißt.
                nah = [n for n in nah if _nah(_teile(n), _teile(name)) and len(_teile(name)) > 2 and n.endswith(name)]
                if not nah:
                    continue
            elif not nah:
                continue                            # kann aus einem anderen Plugin oder einer neueren Version stammen
            msg = f"the hook '{name}' does not exist in {wer}, so this code would never run."
            if muster:
                msg = (f"no hook in {wer} is called '{name}'. It only fits the dynamic hook '{muster[0]}', which may never have "
                       "this value.")
            if nah:
                msg += " Existing hooks: " + ", ".join(f"'{n}' ({hooks[n]})" for n in nah) + "."
            funde.append(Fund(rel, z, name, msg))
        for m in _FUNKTION.finditer(text):
            name, z = m.group(1), nr(m)
            if z not in zeilen or "_" not in name or name.split("_", 1)[0] not in kuerzel or name in eigene_defs \
                    or _KEIN_AUFRUF.search(text[max(0, m.start() - 12):m.start()]) \
                    or any(name in idx["defs"] for idx in indexe) or re.search(rf"\b{re.escape(name)}\b", vorher) \
                    or re.search(rf"function_exists\s*\(\s*['\"]{re.escape(name)}['\"]", alles):
                continue                            # mit function_exists abgesichert: darf in einer Version fehlen
            nah = aehnlich(name, [n for idx in indexe for n, v in idx["defs"].items() if v[0][0] == "function"], 4, streng=True)
            if nah:
                funde.append(Fund(rel, z, name, f"the function {name}() does not exist in {wer}. Existing functions: "
                                                + ", ".join(f"{n}()" for n in nah) + "."))
        for m in _AUFRUF.finditer(text):
            fn, wert, z = m.group(1), m.group(3), nr(m)
            if z not in zeilen or not _ABFRAGE.search(fn):
                continue
            f = _unbekannter_wert(fn, wert, indexe, alles)
            if f:
                bekannt, nah = f
                funde.append(Fund(rel, z, f"{fn}:{wert}",
                                  f"{fn}() is called with '{wert}', but {wer} never uses that value there. Values it uses: "
                                  + ", ".join(bekannt[:20]) + (". Similar values: " + ", ".join(nah) if nah else "") + "."))
    einmal: dict[str, Fund] = {}
    for f in funde:
        einmal.setdefault(f.name, f)
    return list(einmal.values())


def _unbekannter_wert(fn: str, wert: str, indexe: list[dict], alles: str) -> tuple[list[str], list[str]] | None:
    """Nimmt die Funktion nur wenige feste Werte und ist dieser keiner davon? → (bekannte, ähnliche) oder None.

    Beispiel: wc_get_page_id( 'returns' ) liefert still -1, weil der Schlüssel refund_returns heißt."""
    if not any(fn in idx["defs"] for idx in indexe):
        return None
    bekannt = list(dict.fromkeys(w for idx in indexe for w in idx["rufe"].get(fn, [])))
    if not 3 <= len(bekannt) < 40 or wert in bekannt:
        return None
    if len(_teile(wert)) > 1 and any(wert in idx["werte"] for idx in indexe):
        return None                                 # zusammengesetzter Name, den die Bibliothek kennt: wird stimmen
    ohne_abfragen = _AUFRUF.sub(lambda m: "" if _ABFRAGE.search(m.group(1)) else m.group(), alles)
    if re.search(rf"['\"]{re.escape(wert)}['\"]", ohne_abfragen):
        return None                                 # das Projekt legt den Wert selbst an oder benutzt ihn auch sonst
    nah = [n for n in aehnlich(wert, {w for idx in indexe for w in idx["werte"]}, 12) if _nah(_teile(n), _teile(wert))][:6]
    return (bekannt, nah) if nah else None


REGEL = ("\n- Names from a library or framework that you do not see in this project (function, hook, event, option key): check them "
         "with " + TOOL + " before you use them, do not trust your memory. A wrong hook or key fails silently.")
SELBSTTEST = ("\n[If the test has to replace functions of the framework, look up with " + TOOL + " what they really do and which "
              "hooks they fire. A replacement that fires a hook you assumed proves nothing.]")
HINWEIS = ("[AI Code Assistant checked new names against the source code of the library:\n{funde}\nFix this now. If you are "
           "sure the name comes from another plugin that is not listed, keep it and say in your final answer that it is "
           "unverified. " + TOOL + " shows how a name is used.]")
