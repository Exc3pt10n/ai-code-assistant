"""UI5 zum Nachschlagen: Gibt es dieses Control, und kennt es diese Eigenschaft oder dieses Ereignis?

Der UI5-Linter von SAP meldet veraltete Aufrufe, aber kein erfundenes `<SearchInput>` und kein `onPress` an einem Button.
Im Browser bleibt die Seite dann leer, oder der Knopf tut nichts.

Die App lädt die Beschreibungen auf Wunsch unter „Werkzeuge einrichten“, aus dem npm-Paket @openui5/types (SAP, Apache 2.0)
mit fester Prüfsumme. Mitgeliefert wird davon nichts, behalten nur ein Index, ausgeführt nichts. SmartTable, Fiori Elements
und andere Teile, die es nur in SAPUI5 gibt, stehen nicht darin: @sapui5/types hat eine eigene Lizenz von SAP. Namen daraus
meldet die Prüfung deshalb nie.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tarfile
from pathlib import Path
from xml.parsers import expat

from ... import sprache

SLUG = "openui5"
VERSION = "1.154.1"
URL = f"https://registry.npmjs.org/@openui5/types/-/types-{VERSION}.tgz"
SHA512 = "WgoF1oWrg0sFFP3hSr/yNBbHvKHIjxR+VBQboqhSa1zG/QEhFAnIVPTAYv1zMAOK000V1Ea4lMkPR9BKSEWYuQ=="
FORMAT = 1
XML = (".view.xml", ".fragment.xml")
JS = (".js", ".ts")
ENDUNGEN = XML + JS
_AUSSEN = {"node_modules", "vendor", "venv", "env", "dist", "build", "bin", "obj", "resources", "test-resources", "__pycache__"}
# Bibliotheken, deren Controls vollständig beschrieben sind. Nur dort heißt „nicht gefunden“ auch „gibt es nicht“.
GANZ = ("sap/m", "sap/f", "sap/tnt", "sap/uxap", "sap/ui/core", "sap/ui/layout", "sap/ui/table", "sap/ui/unified")
# In XML-Views erlaubt, ohne ein Control mit eigenen Einstellungen zu sein
_XML_EIGEN = {"sap/ui/core/FragmentDefinition", "sap/ui/core/Fragment", "sap/ui/core/ExtensionPoint"}

# Für das Modell, wenn das Projekt XML-Views hat: was es sonst gern aus React oder HTML übernimmt
HINWEIS = (" UI5 rules: in XML views events have the plain name (press=\".onSave\", not onPress), handlers are methods of the "
           "controller. Controls come from their library namespace, aggregations are lower-case child tags. Load modules with "
           "sap.ui.define, never through globals such as sap.m.MessageToast. Texts belong into i18n if the project uses it.")


def gebraucht(root) -> bool:
    """Ist das ein UI5-Projekt? manifest.json mit „sap.ui5“, eine XML-View mit UI5-Controls oder sap.ui.define."""
    gelesen = 0
    for ordner, unter, dateien in os.walk(root):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u not in _AUSSEN)
        for f in sorted(dateien):
            low = f.lower()
            if low != "manifest.json" and not low.endswith(ENDUNGEN) or ".min." in low or low.endswith(".d.ts"):
                continue
            gelesen += 1
            if gelesen > 1500:
                return False
            p = Path(ordner, f)
            try:
                if p.is_symlink() or p.stat().st_size > 1_000_000:
                    continue
                roh = p.read_bytes()
            except OSError:
                continue
            if low == "manifest.json":
                if b'"sap.ui5"' in roh:
                    return True
            elif low.endswith(XML):
                if re.search(rb"""xmlns(?::\w+)?\s*=\s*["']sap\.""", roh):
                    return True
            elif b"sap.ui.define(" in roh or re.search(rb"""\bfrom\s+["']sap/(?:ui|m|f)/""", roh):
                return True
    return False


# ------------------------------------------------------------------------------------------ Laden und Index
def laden(ziel: Path, log, progress) -> str:
    from ...werkzeuge import ToolError, download
    log(sprache.t("Lade {0} zum Nachschlagen …", f"OpenUI5 {VERSION}"))
    f = download(URL, None, progress, sha512_b64=SHA512)
    tmp = ziel.with_name(ziel.name + ".neu")
    try:
        texte = []
        with tarfile.open(f, "r:gz") as t:
            for m in t:
                if m.isfile() and re.fullmatch(r"package/types/[\w.]+\.d\.ts", m.name) and m.size < 30_000_000:
                    texte.append(t.extractfile(m).read().decode("utf-8", "replace"))
        idx = index_bauen("\n".join(texte))
        if len(idx["module"]) < 500:
            raise ToolError(sprache.t("Das Archiv von {0} enthält keinen Quelltext – abgebrochen.", "OpenUI5"))
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        (tmp / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (tmp / "quelle.json").write_text(json.dumps({"name": "OpenUI5", "version": VERSION}), encoding="utf-8")
        shutil.rmtree(ziel, ignore_errors=True)
        tmp.rename(ziel)
    finally:
        f.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return f"OpenUI5 {VERSION}"


_MODUL = re.compile(r'^declare module "([^"]+)" \{')
_IMPORT = re.compile(r'^  import (.+?) from "([^"]+)";', re.M | re.S)
_KLASSE = re.compile(r"^  export default (?:abstract )?class (\w+)\b(?:<.*?>)?(?:\s+extends (\w+))?")
_EINST = re.compile(r"^  (?:export )?interface \$(\w+)Settings\b(?:\s+extends \$(\w+)Settings)?")
_AUFZAEHLUNG = re.compile(r"^  (?:export )?enum (\w+)")
_BLOCK = re.compile(r"^  (?:export )?interface (\w+)")
_STANDARD = re.compile(r"^  export default (\w+);")
_GLIED = re.compile(r"^    ((?:static |readonly |abstract |protected |public )*)\"?(\w+)\"?\??\s*([(:<])")
_WERT = re.compile(r'^    "?(\w+)"? = (?:"(\w+)")?')
_VERWEIS = re.compile(r"\{@link \S+?(?: ([^}]*))?\}")
_ENUM_TYP = re.compile(r"\((\w+) \| keyof typeof \1\)")


def index_bauen(text: str) -> dict:
    """module: Pfad → {e: Oberklasse, s: Einstellungen, m: Methoden, w: feste Werte, t: Text, seit, alt}, namen: weitere Modulpfade.

    s: Name → [Typ, seit, veraltet], m: Name → „s“ (statisch) oder „“, w: Aufzählung → Werte."""
    module: dict[str, dict] = {}
    for m in re.finditer(r'^declare module "[^"]+" \{\n.*?^\}', text, re.M | re.S):
        block = m.group()
        name = _MODUL.match(block).group(1)
        _modul_lesen(module.setdefault(name, {}), block, name)
    namen = sorted(set(re.findall(r'^    "([\w./-]+)": undefined;', text, re.M)) - set(module))
    return {"format": FORMAT, "module": module, "namen": namen}


def _importe(block: str) -> dict[str, tuple[str, str]]:
    """Name in dieser Datei → (Modul, Name dort)"""
    out = {}
    for m in _IMPORT.finditer(block):
        was, modul = m.groups()
        klammer = re.search(r"\{(.*)\}", was, re.S)
        for teil in klammer.group(1).split(",") if klammer else ():
            w = teil.split()
            if w:
                out[w[-1]] = (modul, w[0])
        vorn = was.split("{")[0].strip(" ,\n")
        if re.fullmatch(r"\w+", vorn):
            out[vorn] = (modul, "default")
    return out


def _modul_lesen(e: dict, block: str, name: str) -> None:
    importe = _importe(block)
    zeilen = block.splitlines()
    doku: tuple[str, str, str] = ("", "", "")
    art, ziel = "", ""
    standard = next((m.group(1) for z in zeilen if (m := _STANDARD.match(z))), "")
    i = 1
    while i < len(zeilen):
        z = zeilen[i]
        if z.lstrip().startswith("/**"):
            j = i
            while "*/" not in zeilen[j]:
                j += 1
            doku = _doku(zeilen[i:j + 1])
            i = j + 1
            continue
        if z.startswith("  ") and z[2:3] not in (" ", "", "}"):
            kopf = z
            while "{" not in kopf and ";" not in kopf and i + 1 < len(zeilen) and re.search(r"\b(?:class|interface)\b", z):
                i += 1
                kopf += " " + zeilen[i].strip()
            art = ""
            if m := _KLASSE.match(kopf):
                art = "klasse"
                if m.group(2) in importe:
                    e["e"] = importe[m.group(2)][0]
                _doku_dazu(e, doku)
            elif m := _EINST.match(kopf):
                # Einstellungen eines fremden Typs (selten) gehören nicht zu dieser Klasse
                if m.group(1).lower() == name.rsplit("/", 1)[-1].lower() or "s" not in e:
                    art, e["s"] = "einst", {}
            elif m := _AUFZAEHLUNG.match(kopf):
                art, ziel = "werte", m.group(1)
                e.setdefault("w", {})[ziel] = []
                if ziel == standard:
                    e["d"] = ziel
                    _doku_dazu(e, doku)
            elif (m := _BLOCK.match(kopf)) and m.group(1) == standard:
                art = "klasse"
                _doku_dazu(e, doku)
            elif m := re.match(r"  export (?:default )?(?:function|const) (\w+)", kopf):
                e.setdefault("m", {})[m.group(1)] = "s"
            if kopf.rstrip().endswith("}"):
                art = ""
            doku = ("", "", "")
        elif z == "  }":
            art = ""
        elif art == "werte" and (m := _WERT.match(z)):
            e["w"][ziel] += dict.fromkeys(w for w in m.groups() if w)   # Public = "public": beides ist erlaubt
        elif art and (m := _GLIED.match(z)):
            if art == "einst":
                typ = z[m.end():]
                while ";" not in typ and i + 1 < len(zeilen):
                    i += 1
                    typ += " " + zeilen[i].strip()
                e["s"][m.group(2)] = [_typ(typ.split(";")[0], importe, name), doku[1], doku[2]]
            elif m.group(2) != "constructor":
                e.setdefault("m", {})[m.group(2)] = "s" if "static" in m.group(1) or standard else ""
        if z.strip() and not z.lstrip().startswith("*"):
            doku = ("", "", "")
        i += 1


def _doku(zeilen: list[str]) -> tuple[str, str, str]:
    """Kommentar → (erster Absatz, seit Version, Hinweis bei „veraltet“)"""
    text = [re.sub(r"^\s*/?\*+/?|\*/\s*$", "", z).strip() for z in zeilen]
    kopf: list[str] = []
    for z in text:
        if z.startswith("@") or not z and kopf:
            break
        if z:
            kopf.append(z)
    ganz = " ".join(text)
    seit = re.search(r"@since (\d[\d.]*)", ganz)
    alt = re.search(r"@deprecated (.*?)(?: @|$)", ganz)
    sauber = lambda s: _VERWEIS.sub(lambda m: m.group(1) or "", s).strip()  # noqa: E731
    return sauber(" ".join(kopf))[:240], seit.group(1).rstrip(".") if seit else "", (sauber(alt.group(1))[:200] or "deprecated") if alt else ""


def _doku_dazu(e: dict, doku: tuple[str, str, str]) -> None:
    for k, v in zip(("t", "seit", "alt"), doku):
        if v:
            e[k] = v


def _typ(typ: str, importe: dict, modul: str) -> str:
    """Kurzfassung des Typs. Feste Werte stehen als „=Modul#Aufzählung“ darin."""
    typ = re.sub(r"\s+", " ", typ).strip().lstrip("| ")
    if typ.startswith("("):
        if m := re.fullmatch(r"\((\w+) \| keyof typeof \1\)((?: \| (?:PropertyBindingInfo|`\{\$\{string\}\}`))*)", typ):
            wo, was = importe.get(m.group(1), (modul, m.group(1)))
            return f"={wo}#{was}"
        if re.match(r"\(\w+: [\w$]+\) => void", typ):
            return "event"
    typ = _ENUM_TYP.sub(r"\1", typ)
    typ = re.sub(r" \| (?:PropertyBindingInfo|AggregationBindingInfo|`\{\$\{string\}\}`)", "", typ)
    return typ[:80]


_geladen: dict[str, tuple[float, dict]] = {}


def index(ordner: Path) -> dict:
    datei = ordner / "index.json"
    try:
        stand = datei.stat().st_mtime
        alt = _geladen.get(str(ordner))
        if alt and alt[0] == stand:
            return alt[1]
        idx = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idx, stand = {}, 0.0
    if not isinstance(idx, dict) or idx.get("format") != FORMAT:
        idx = index_bauen("")
    idx["_namen"] = set(idx["namen"])
    _geladen[str(ordner)] = (stand, idx)
    return idx


def _kette(idx: dict, modul: str):
    """Die Klasse und ihre Oberklassen."""
    gesehen = set()
    while modul in idx["module"] and modul not in gesehen:
        gesehen.add(modul)
        yield modul, idx["module"][modul]
        modul = idx["module"][modul].get("e", "")


def einstellungen(idx: dict, modul: str) -> dict[str, list]:
    out: dict[str, list] = {}
    for _n, e in _kette(idx, modul):
        for k, v in e.get("s", {}).items():
            out.setdefault(k, v)
    return out


def _werte(idx: dict, typ: str) -> list[str]:
    if not typ.startswith("="):
        return []
    modul, _, name = typ[1:].partition("#")
    e = idx["module"].get(modul, {})
    return e.get("w", {}).get(e.get("d", "") if name == "default" else name, [])


def _zeig_typ(idx: dict, typ: str) -> str:
    if not typ.startswith("="):
        return typ
    werte = _werte(idx, typ)
    return " | ".join(werte[:25]) if werte else typ.rsplit("#", 1)[-1]


# ------------------------------------------------------------------------------------------ Werkzeug für das Modell
_BASIS = ("sap/ui/core/Control", "sap/ui/core/Element", "sap/ui/base/ManagedObject")


_OBJEKT = {"call", "apply", "bind", "toString", "hasOwnProperty", "extend", "getMetadata", "defineClass", "isA", "isObjectA"}


def _beschreibung(idx: dict, titel: str, modul: str) -> str:
    e = idx["module"][modul]
    kopf = f"[{titel}] {modul} (XML namespace {modul.rsplit('/', 1)[0].replace('/', '.')})" if "s" in e else f"[{titel}] module {modul}"
    kopf += f": {e.get('t', '')}"
    if e.get("seit"):
        kopf += f"\nAvailable since UI5 {e['seit']}."
    if e.get("alt"):
        kopf += f"\nDEPRECATED: {e['alt']}"
    out = [kopf]
    if "s" in e:
        eigene, geerbt = [], []
        for n, x in _kette(idx, modul):
            for k, (typ, seit, alt) in x.get("s", {}).items():
                if n in _BASIS:
                    geerbt.append(k)
                else:
                    eigene.append(f"{k}: {_zeig_typ(idx, typ)}" + (f" (since {seit})" if seit else "") + (" (deprecated)" if alt else ""))
        out.append("Properties, aggregations and events. In XML views they are attributes with exactly these names, aggregations "
                   "with several controls are child tags:\n" + "\n".join(eigene[:80]))
        out.append("plus those of every control: " + ", ".join(k for k in geerbt if k not in ("models", "bindingContexts", "objectBindings",
                                                                                              "metadataContexts")))
    for name, werte in list(e.get("w", {}).items())[:40 if len(e.get("w", {})) < 5 else 0]:
        out.append(f"Values of {name}: {', '.join(werte)}")
    if len(e.get("w", {})) >= 5:
        out.append("Contains these enumerations: " + ", ".join(e["w"]))
    methoden = {k: v for _n, x in _kette(idx, modul) if _n not in _BASIS for k, v in x.get("m", {}).items()}
    if methoden:
        zugriff = re.compile(r"(?:get|set|add|insert|remove|removeAll|destroy|indexOf|attach|detach|bind|unbind)[A-Z]")
        wichtig = [k for k in methoden if not k.startswith("__") and k not in _OBJEKT and k not in e.get("w", {})
                   and ("s" not in e or not zugriff.match(k))]
        out.append("Methods: " + ", ".join(wichtig[:60]) + (" and the usual get…/set…/add…/attach… for the settings above" if "s" in e else ""))
    return "\n".join(out)


def nachsehen(ordner: Path, titel: str, name: str) -> tuple[list[str], list[tuple[str, str]]]:
    from ...nachschlagen import aehnlich
    idx = index(ordner)
    pfad = re.sub(r"[.#]|->|::", "/", name).strip("/")
    treffer = _module(idx, pfad)
    glied = ""
    if not treffer and "/" in pfad:                        # sap.m.Button.press oder Button.press
        vorn, glied = pfad.rsplit("/", 1)
        treffer = _module(idx, vorn)
    if treffer and glied:
        out = []
        for m in treffer[:3]:
            e = einstellungen(idx, m)
            if glied in e:
                typ, seit, alt = e[glied]
                out.append(f"[{titel}] {m} has '{glied}': {_zeig_typ(idx, typ)}" + (f", since UI5 {seit}" if seit else "")
                           + (f". DEPRECATED: {alt}" if alt else ""))
            elif any(glied in x.get("m", {}) for _n, x in _kette(idx, m)):
                out.append(f"[{titel}] {m} has the method {glied}()")
            elif werte := idx["module"][m].get("w", {}).get(glied):
                out.append(f"[{titel}] {m} contains the enumeration {glied}: {', '.join(werte)}")
            elif any(glied in w for w in idx["module"][m].get("w", {}).values()):
                out.append(f"[{titel}] '{glied}' is a fixed value in {m}")
        if out:
            return out, []
        m = treffer[0]
        namen = {**einstellungen(idx, m), **{k: "" for _n, x in _kette(idx, m) for k in x.get("m", {})}}
        return [], [(f"{m}.{n}", "") for n in aehnlich(glied, namen, 8)] or [(m, "exists, but not this member")]
    if treffer:
        return [_beschreibung(idx, titel, m) for m in treffer[:3]], []
    kurz = pfad.rsplit("/", 1)[-1]
    out = []
    traeger = [m for m, e in idx["module"].items() if kurz in e.get("s", {}) and "sap/ui/commons" not in m and "sap/ui/ux3" not in m]
    if traeger:
        out.append(f"[{titel}] '{kurz}' is a property, aggregation or event of: {', '.join(traeger[:20])}")
    enum = [(m, w[kurz]) for m, e in idx["module"].items() if kurz in (w := e.get("w", {}))]
    out += [f"[{titel}] enumeration {kurz} in {m}: {', '.join(w)}" for m, w in enum[:3]]
    if out:
        return out, []
    return [], [(m, "") for m in _aehnliche_module(idx, pfad, 8)]


def _module(idx: dict, pfad: str) -> list[str]:
    if pfad in idx["module"]:
        return [pfad]
    if not pfad or not pfad.rsplit("/", 1)[-1][:1].isupper():
        return []
    ende = "/" + pfad
    alle = [m for m in idx["module"] if m.endswith(ende)]
    # veraltete Bibliotheken nur, wenn es sonst nichts gibt
    return sorted([m for m in alle if not re.match(r"sap/ui/(?:commons|ux3|suite)/", m)] or alle, key=lambda m: (not m.startswith("sap/m/"), len(m)))


def _aehnliche_module(idx: dict, pfad: str, anzahl: int) -> list[str]:
    """Ähnliche Controls: gleicher Name in anderer Bibliothek, sonst mit gemeinsamem Wortteil (SearchInput → SearchField)."""
    import difflib
    from ...nachschlagen import _teile
    ordner, _, kurz = pfad.rpartition("/")
    teile = {t for t in _teile(kurz) if len(t) > 2}
    out = []
    for m in idx["module"]:
        o, _, k = m.rpartition("/")
        if m == pfad or re.match(r"sap/ui/(?:commons|ux3|suite|mdc)/", m) or not (k.lower() == kurz.lower() or teile & set(_teile(k))):
            continue
        wert = difflib.SequenceMatcher(None, kurz.lower(), k.lower()).ratio() + (0.2 if o == ordner else 0)
        if wert >= 0.6:
            out.append((-wert, m))
    return [m for _w, m in sorted(out)[:anzahl]]


# ------------------------------------------------------------------------------------------ Neue Zeilen prüfen
def _nummer(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:2])


def mindestversion(root: Path | None) -> str:
    """Kleinste UI5-Version, auf der die App laufen soll (manifest.json), „“ wenn unbekannt."""
    for rel in ("webapp/manifest.json", "manifest.json", "src/manifest.json", "app/webapp/manifest.json"):
        try:
            d = json.loads((Path(root or ".") / rel).read_text(encoding="utf-8-sig"))
            v = d["sap.ui5"]["dependencies"]["minUI5Version"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        v = min(v, key=_nummer) if isinstance(v, list) and v else v
        return v if isinstance(v, str) and re.match(r"\d+\.\d+", v) else ""
    return ""


class _Pruefung:
    def __init__(self, idx: dict, ab: str):
        self.idx, self.ab = idx, ab
        self.funde: dict[tuple[str, str], object] = {}
        self.rel, self.zeilen, self.vorher = "", set(), ""

    def melden(self, zeile: int, name: str, text: str) -> None:
        from ...nachschlagen import Fund
        if zeile in self.zeilen:
            self.funde.setdefault((self.rel, name), Fund(self.rel, zeile, name, text))

    def zu_neu(self, seit: str) -> bool:
        return bool(seit and self.ab) and _nummer(seit) > _nummer(self.ab)

    def modul(self, pfad: str, zeile: int, tag: bool = False) -> bool:
        """Gibt es das Modul? Meldet, wenn es sicher fehlt."""
        e = self.idx["module"].get(pfad)
        if e is not None:
            if self.zu_neu(e.get("seit", "")):
                self.melden(zeile, pfad, f"{pfad} exists only since UI5 {e['seit']}, but the minUI5Version of this app is {self.ab}.")
            return True
        ordner, _, kurz = pfad.rpartition("/")
        if pfad in self.idx["_namen"] or not kurz[:1].isupper() or not any(ordner == g or ordner.startswith(g + "/") for g in GANZ) \
                or not any(m.rpartition("/")[0] == ordner for m in self.idx["module"]):
            return False
        nah = _aehnliche_module(self.idx, pfad, 4)
        self.melden(zeile, pfad, f"OpenUI5 {VERSION} has no {'control' if tag else 'module'} {pfad}, the page will not load."
                    + (f" Similar: {', '.join(nah)}." if nah else ""))
        return False

    def einstellung(self, modul: str, name: str, zeile: int, wert: str | None) -> None:
        alle = einstellungen(self.idx, modul)
        if name not in alle:
            self.melden(zeile, f"{modul}.{name}", f"{modul} has no property, aggregation or event '{name}'. "
                        + _naechste(name, alle) + f"It has: {', '.join(_eigene(self.idx, modul)[:45])}.")
            return
        typ, seit, _alt = alle[name]
        if self.zu_neu(seit):
            self.melden(zeile, f"{modul}.{name}", f"'{name}' of {modul} exists only since UI5 {seit}, but the minUI5Version of this app "
                        f"is {self.ab}.")
        werte = _werte(self.idx, typ)
        if wert and werte and re.fullmatch(r"\w+", wert) and wert not in werte:
            self.melden(zeile, f"{modul}.{name}={wert}", f"'{wert}' is not a valid value for '{name}' of {modul}. Allowed: "
                        f"{', '.join(werte)}.")


def _eigene(idx: dict, modul: str) -> list[str]:
    return [k for n, e in _kette(idx, modul) if n not in _BASIS for k, v in e.get("s", {}).items() if not v[2]]


def _naechste(name: str, alle) -> str:
    """onPress → press, colour → color: der gemeinte Name, wenn er naheliegt."""
    import difflib
    ohne = re.sub(r"^on(?=[A-Z])", "", name)
    ohne = ohne[:1].lower() + ohne[1:]
    nah = [ohne] if ohne in alle else difflib.get_close_matches(name, list(alle), 2, 0.75)
    return f"Did you mean {' or '.join(repr(n) for n in nah)}? " if nah else ""


def pruefe(aenderungen: dict[str, tuple[str | None, str]], ordner: Path, root: Path | None = None) -> list:
    """Neue Zeilen in XML-Views, Fragmenten und Controllern gegen die Beschreibungen von OpenUI5."""
    from ...nachschlagen import _neue_zeilen
    idx = index(ordner)
    if not idx["module"]:
        return []
    p = _Pruefung(idx, mindestversion(root))
    for rel, (alt, neu) in aenderungen.items():
        low = rel.lower()
        if not low.endswith(ENDUNGEN) or low.endswith(".d.ts"):
            continue
        p.rel, p.zeilen = rel, _neue_zeilen(alt, neu)
        if low.endswith(XML):
            _xml(p, neu, alt)
        elif "sap/" in neu:
            _js(p, neu)
    return list(p.funde.values())


def _xml_fehler(text: str) -> expat.ExpatError | None:
    try:
        expat.ParserCreate().Parse(text.encode("utf-8"), True)
    except expat.ExpatError as e:
        return e
    return None


def _xml(p: _Pruefung, text: str, alt: str | None) -> None:
    kaputt = _xml_fehler(text)
    if kaputt:
        if "<%" in text:                                  # Vorlage eines Generators, noch kein XML
            return
        if alt is None or not _xml_fehler(alt):          # die Fehlerzeile liegt oft hinter der geänderten Zeile
            p.zeilen = p.zeilen | {kaputt.lineno}
            p.melden(kaputt.lineno, p.rel, f"the XML is broken, UI5 cannot load this file: {expat.ErrorString(kaputt.code)}.")
        return
    stapel: list[tuple[dict, str]] = []                 # (Namensräume, Modul des Controls oder „“)
    zeilen = text.splitlines()
    parser = expat.ParserCreate()
    parser.ordered_attributes = True

    def start(tag, attribute):
        z = parser.CurrentLineNumber
        paare = list(zip(attribute[::2], attribute[1::2]))
        raum = dict(stapel[-1][0]) if stapel else {}
        for k, v in paare:
            if k == "xmlns" or k.startswith("xmlns:"):
                raum[k[6:]] = v
        vor, _, kurz = tag.rpartition(":")
        lib = raum.get(vor, "")
        eltern = stapel[-1][1] if stapel else ""
        modul = ""
        if lib.startswith("sap."):
            pfad = lib.replace(".", "/") + "/" + kurz.replace(".", "/")
            if not kurz[:1].isupper():                  # Aggregation des umgebenden Controls
                modul = ""
                if eltern and raum.get(vor) == raum.get(stapel[-1][2]):
                    p.einstellung(eltern, kurz, z, None)
            elif pfad not in _XML_EIGEN and p.modul(pfad, z, tag=True) and "s" in p.idx["module"][pfad]:
                modul = pfad
                ende = z
                for k, v in paare:
                    if ":" in k or k in ("xmlns", "class", "binding", "controllerName", "resourceBundleName", "resourceBundleUrl",
                                         "resourceBundleLocale", "resourceBundleAlias", "displayBlock", "async", "viewName", "stashed"):
                        continue
                    ende = _attributzeile(zeilen, k, ende)
                    p.einstellung(modul, k, ende, v)
        stapel.append((raum, modul, vor))

    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _t: stapel.pop()
    parser.Parse(text.encode("utf-8"), True)


def _attributzeile(zeilen: list[str], name: str, ab: int) -> int:
    """Attribute stehen oft einzeln in Zeilen. expat nennt nur die des Tags."""
    muster = re.compile(rf"(?<![\w:.-]){re.escape(name)}\s*=")
    for i in range(ab - 1, min(len(zeilen), ab + 60)):
        if muster.search(zeilen[i]):
            return i + 1
    return ab


_DEFINE = re.compile(r"\bsap\.ui\.(?:define|require)\(\s*(?:(['\"])[^'\"]*\1\s*,\s*)?\[([^\]]*)\]\s*(?:,\s*(?:async\s*)?(?:function\s*\w*\s*)?"
                     r"\(?([^){=]*))?")
_VON = re.compile(r"\bimport\s+(?:type\s+)?(?:(\w+)\s*,?\s*)?(?:\{[^}]*\}\s*)?(?:from\s*)?(['\"])(sap/[\w/.-]+)\2")
_JS_TEIL = re.compile(r"""//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`|[A-Za-z_$][\w$]*|\n|\S""", re.S)


def _js(p: _Pruefung, roh: str) -> None:
    # Kommentare leeren, Zeichenketten und Zeilen bleiben stehen
    text = _JS_TEIL.sub(lambda m: re.sub(r"[^\n]", " ", m.group()) if m.group().startswith(("//", "/*")) else m.group(), roh)
    nr = lambda pos: text.count("\n", 0, pos) + 1  # noqa: E731
    lokal: dict[str, str] = {}
    for m in _DEFINE.finditer(text):
        namen = [n.strip() for n in (m.group(3) or "").split(",")]
        for i, d in enumerate(re.finditer(r"(['\"])([^'\"]+)\1", m.group(2))):
            pfad = d.group(2)
            if p.modul(pfad, nr(m.start(2) + d.start())) and i < len(namen) and re.fullmatch(r"\w+", namen[i]):
                lokal[namen[i]] = pfad
    for m in _VON.finditer(text):
        if p.modul(m.group(3), nr(m.start(3))) and m.group(1):
            lokal[m.group(1)] = m.group(3)
    for name, modul in lokal.items():
        if len(name) < 3:                                  # gebündelter, verkleinerter Code verwendet „e“ und „t“ vielfach
            continue
        e = p.idx["module"][modul]
        for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}\.(\w+)(?:\.(\w+))?(\s*\()?", text):
            _mitglied(p, e, modul, m.group(1), m.group(2), bool(m.group(3)), nr(m.start()))
        if "s" not in e:
            continue
        for m in re.finditer(rf"\bnew\s+{re.escape(name)}\s*\(", text):
            for k, wert, pos in _schluessel(text, m.end()):
                p.einstellung(modul, k, nr(pos), wert)


def _mitglied(p: _Pruefung, e: dict, modul: str, eins: str, zwei: str | None, ruf: bool, zeile: int) -> None:
    aufz = e.get("w", {})
    if "d" in e:                                           # FilterOperator.Contains
        if eins not in aufz[e["d"]] and not ruf and zwei is None:
            p.melden(zeile, f"{modul}.{eins}", f"{modul} has no value '{eins}'. Allowed: {', '.join(aufz[e['d']])}.")
    elif eins in aufz:                                     # library.ButtonType.Emphasized, MessageBox.Action.OK
        if zwei and not ruf and zwei not in aufz[eins]:
            p.melden(zeile, f"{modul}.{eins}.{zwei}", f"{eins} in {modul} has no value '{zwei}'. Allowed: {', '.join(aufz[eins])}.")
    elif ruf and zwei is None and e.get("m") and "e" not in e and eins not in e["m"] and "s" not in e \
            and not modul.endswith("library") and eins not in _OBJEKT:
        p.melden(zeile, f"{modul}.{eins}", f"{modul} has no function '{eins}'. It has: {', '.join(list(e['m'])[:40])}.")


def _schluessel(text: str, ab: int):
    """new X("id", { text: "a", press: … }) → (Name, fester Text oder None, Stelle) der obersten Ebene."""
    m = re.compile(r"\s*(?:(?:this\.\w+\([^()]*\)|['\"][^'\"\n]*['\"]|\w+)\s*,\s*)?\{").match(text, ab)
    if not m:
        return
    tiefe, davor = 1, "{"
    for t in _JS_TEIL.finditer(text, m.end()):
        w = t.group()
        if w.isspace():
            continue
        if tiefe == 1 and davor in "{,":
            nach = re.compile(r"\s*(:|\()\s*(?:(['\"])([^'\"\n]*)\2\s*[,}\n])?").match(text, t.end())
            if nach and re.fullmatch(r"['\"]?[A-Za-z_]\w*['\"]?", w):
                yield w.strip("'\""), nach.group(3) if nach.group(1) == ":" else None, t.start()
        if w in ("{", "(", "["):
            tiefe += 1
        elif w in ("}", ")", "]"):
            tiefe -= 1
            if not tiefe:
                return
        davor = w
