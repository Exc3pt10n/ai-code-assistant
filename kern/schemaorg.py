"""Wortschatz von schema.org zum Nachschlagen: Gibt es diesen Typ, und kennt er diese Angabe?

Im Vergleich vom 27.12.2026 schrieb das Modell in vier von vier Läufen den Typ „ShippingDetails“, den es nicht gibt
(richtig: OfferShippingDetails). Suchmaschinen übergehen so etwas still, und der Selbsttest wiederholte den Irrtum.

Die App lädt die Typen auf Wunsch unter „Werkzeuge einrichten“, aus dem npm-Paket schema-dts (Google, Apache 2.0) mit fester
Prüfsumme. Mitgeliefert wird davon nichts. Behalten wird nur ein Index, ausgeführt wird nichts.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tarfile
from pathlib import Path

from . import sprache

SLUG = "schema-org"
VERSION = "2.1.0"
URL = f"https://registry.npmjs.org/schema-dts/-/schema-dts-{VERSION}.tgz"
SHA512 = "Y/NvOvuJUZwrm+EmNqJF3M+bRufERJs1h5GJPLilUuK5D5b53ttU+XZgIjEFaAVRToh+ib+cQawFmxKC5Jt9ow=="
FORMAT = 1
ENDUNGEN = (".php", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".astro", ".py", ".rb", ".cs", ".html", ".htm",
            ".twig", ".liquid")
_AUSSEN = {"node_modules", "vendor", "venv", "env", "dist", "build", "bin", "obj", "__pycache__"}


def gebraucht(root) -> bool:
    """Schreibt das Projekt selbst strukturierte Daten nach schema.org?"""
    gelesen = 0
    for ordner, unter, dateien in os.walk(root):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u not in _AUSSEN)
        for f in sorted(dateien):
            if not f.lower().endswith(ENDUNGEN) or ".min." in f:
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
            if b"schema.org" in roh and b"@type" in roh:
                return True
    return False


# ------------------------------------------------------------------------------------------ Laden und Index
def laden(ziel: Path, log, progress) -> str:
    from .werkzeuge import ToolError, download
    log(sprache.t("Lade {0} zum Nachschlagen …", "schema.org"))
    f = download(URL, None, progress, sha512_b64=SHA512)
    tmp = ziel.with_name(ziel.name + ".neu")
    try:
        with tarfile.open(f, "r:gz") as t:
            datei = t.extractfile("package/dist/schema.d.ts")
            idx = index_bauen(datei.read().decode("utf-8") if datei else "")
        if len(idx["typen"]) < 500:
            raise ToolError(sprache.t("Das Archiv von {0} enthält keinen Quelltext – abgebrochen.", "schema.org"))
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        (tmp / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (tmp / "quelle.json").write_text(json.dumps({"name": "schema.org", "version": VERSION}), encoding="utf-8")
        shutil.rmtree(ziel, ignore_errors=True)
        tmp.rename(ziel)
    finally:
        f.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return f"schema.org {VERSION}"


_KOPF = re.compile(r"^(?:export )?interface (\w+?)(Base|Leaf) extends ([^{]+)\{")
_ANGABE = re.compile(r'^    "([\w-]+)"\?: SchemaValue<(.+), "[\w-]+">;')
_ART = re.compile(r'^    "@type": "([\w:./#-]+)";')
_WERTE = re.compile(r"^export type (\w+) = (.*https?://schema\.org/.*)")
_LINK = re.compile(r"\{@link \S+ ([^}]*)\}")


def index_bauen(text: str) -> dict:
    """typen: Name → [Eltern], angaben: Typ → {Angabe: Wertetypen}, werte: fester Wert → Aufzählung, text: Beschreibungen."""
    eltern: dict[str, list[str]] = {}
    angaben: dict[str, dict[str, str]] = {}
    werte: dict[str, str] = {}
    texte: dict[str, str] = {}
    typen: dict[str, str] = {}
    jetzt, doku = "", ""
    offen: list[str] | None = None
    for z in text.splitlines():
        s = z.strip()
        if s.startswith("/**"):
            offen = []
        if offen is not None:
            offen.append(re.sub(r"^/?\*+/?|\*/$", "", s).strip())
            if s.endswith("*/"):
                doku, offen = _LINK.sub(r"\1", " ".join(x for x in offen if x))[:300], None
            continue
        if m := _KOPF.match(z):
            jetzt = m.group(1) + m.group(2)
            eltern[jetzt] = re.findall(r"\b(\w+Base)\b", m.group(3))
        elif (m := _ANGABE.match(z)) and jetzt:
            angaben.setdefault(jetzt, {})[m.group(1)] = " | ".join(
                t for t in m.group(2).split(" | ") if t != "IdReference")
            texte.setdefault(m.group(1), doku)
        elif (m := _ART.match(z)) and jetzt:
            if ":" not in m.group(1):               # andere Wortschätze (gs1:…) gehören nicht hierher
                typen[m.group(1)] = jetzt
        elif s == "}":
            jetzt = ""
        elif m := re.match(r"export type (\w+)\b", z):
            texte[m.group(1)] = doku
            if w := _WERTE.match(z):
                for n in re.findall(r'"https?://schema\.org/(\w+)"', w.group(2)):
                    werte.setdefault(n, m.group(1))
        if s and not s.startswith("/"):
            doku = ""
    return {"format": FORMAT, "typen": typen, "eltern": eltern, "angaben": angaben, "werte": werte, "text": texte}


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
    _geladen[str(ordner)] = (stand, idx)
    return idx


def _angaben(idx: dict, typ: str) -> dict[str, str]:
    """Alle Angaben eines Typs, eigene zuerst, dann geerbte."""
    out: dict[str, str] = {}
    offen, gesehen = [idx["typen"][typ]], set()
    while offen:
        b = offen.pop(0)
        if b not in gesehen:
            gesehen.add(b)
            for k, v in idx["angaben"].get(b, {}).items():
                out.setdefault(k, v)
            offen += idx["eltern"].get(b, [])
    return out


def _traeger(idx: dict, angabe: str) -> list[str]:
    return [b.removesuffix("Base").removesuffix("Leaf") for b, a in idx["angaben"].items() if angabe in a]


# ------------------------------------------------------------------------------------------ Werkzeug für das Modell
def nachsehen(ordner: Path, titel: str, name: str) -> tuple[list[str], list[tuple[str, str]]]:
    from .nachschlagen import aehnlich
    idx = index(ordner)
    out = []
    if name in idx["typen"]:
        alle, thing = _angaben(idx, name), set(idx["angaben"].get("ThingBase", {}))
        eigene = [f"{k}: {v}" for k, v in alle.items() if k not in thing or name == "Thing"]
        out.append(f"[{titel}] type {name}: {idx['text'].get(name, '')}\nProperties (expected type of the value):\n"
                   + "\n".join(eigene[:90]) + (f"\n… and {len(eigene) - 90} more" if len(eigene) > 90 else "")
                   + "\nplus those of every Thing: " + ", ".join(sorted(thing)))
    traeger = _traeger(idx, name)
    if traeger:
        arten = dict.fromkeys(a[name] for a in idx["angaben"].values() if name in a)
        out.append(f"[{titel}] property {name}: {idx['text'].get(name, '')}\nUsed on: {', '.join(traeger[:15])} (and their subtypes)\n"
                   f"Expected type of the value: {'; '.join(arten)}")
    if name in idx["werte"]:
        out.append(f"[{titel}] '{name}' is a fixed value of {idx['werte'][name]}, write it as https://schema.org/{name}")
    alle_angaben = dict.fromkeys(k for a in idx["angaben"].values() for k in a)
    ahn = [(n, "type") for n in aehnlich(name, idx["typen"], 6)] + [(n, "property") for n in aehnlich(name, alle_angaben, 6)]
    return out, ahn + [(n, "value") for n in aehnlich(name, idx["werte"], 4)]


# ------------------------------------------------------------------------------------------ Neue Zeilen prüfen
_TEIL = re.compile(r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|[(\[{]|[)\]}]|(?<![\w$>.])[A-Za-z_]\w*(?=\s*:(?!:))|\n|\S""")
_NACH = re.compile(r"\s*(=>|:(?!:))\s*")
_TEXTWERT = re.compile(r"""(['"])([A-Za-z]\w{1,60})\1\s*(?=[,)\]}\n]|$)""")


def _knoten(text: str):
    """Fest geschriebene Listen und Objekte mit '@type' → (Typ, Zeile des Typs, [(Angabe, Zeile)])."""
    stapel: list[list] = [[None, 0, []]]
    zeile, davor = 1, ""
    fertig = []
    for m in _TEIL.finditer(text):
        t = m.group()
        if t == "\n":
            zeile += 1
            continue
        if t in "([{":
            stapel.append([None, 0, []])
        elif t in ")]}":
            if len(stapel) > 1:
                fertig.append(stapel.pop())
        elif len(t) > 1 and davor in ("(", "[", "{", ","):
            nach = _NACH.match(text, m.end())
            if nach:
                schluessel = t.strip("'\"")
                if schluessel == "@type":
                    w = _TEXTWERT.match(text, nach.end())
                    stapel[-1][:2] = [w.group(2) if w else None, zeile]
                else:
                    stapel[-1][2].append((schluessel, zeile))
        davor = t
    return [k for k in fertig if k[0]]


def pruefe(aenderungen: dict[str, tuple[str | None, str]], ordner: Path) -> list:
    """Neue Zeilen gegen schema.org: erfundene Typen, Angaben, die der Typ nicht hat, und unbekannte feste Werte.

    Gemeldet wird ein unbekannter Typ oder Wert nur, wenn es einen sehr ähnlichen echten gibt."""
    from .nachschlagen import Fund, _neue_zeilen, _ohne_kommentare, aehnlich
    idx = index(ordner)
    if not idx["typen"]:
        return []
    vorher = "\n".join(a for a, _n in aenderungen.values() if a)
    bekannt = {*idx["typen"], *idx["werte"], *(k for a in idx["angaben"].values() for k in a)}
    funde: dict[str, Fund] = {}
    for rel, (alt, neu) in aenderungen.items():
        if not rel.lower().endswith(ENDUNGEN) or "@type" not in neu and "schema.org/" not in neu:
            continue
        text = _ohne_kommentare(neu)
        zeilen = _neue_zeilen(alt and _ohne_kommentare(alt), text)
        for typ, z, angaben in _knoten(text):
            if typ not in idx["typen"]:
                nah = aehnlich(typ, idx["typen"], 4, streng=True)
                if z in zeilen and nah and not re.search(rf"['\"]{typ}['\"]", vorher):
                    funde.setdefault(typ, Fund(rel, z, typ, f"schema.org has no type '{typ}', search engines ignore it. Similar types: "
                                               + "; ".join(_kurz(idx, n) for n in nah) + "."))
                continue
            erlaubt = _angaben(idx, typ)
            for k, kz in angaben:
                if kz not in zeilen or k in erlaubt or not re.fullmatch(r"[a-z][A-Za-z0-9]+", k) \
                        or k not in bekannt and re.search(rf"['\"]{k}['\"]", vorher):
                    continue
                name = f"{typ}.{k}"
                wo = _traeger(idx, k)
                funde.setdefault(name, Fund(rel, kz, name, f"the schema.org type {typ} has no property '{k}'"
                                            + (f" (it belongs to {', '.join(wo[:4])})" if wo else "")
                                            + f". {_kurz(idx, typ)}."))
        for m in re.finditer(r"https?://schema\.org/(\w+)", text):
            w, z = m.group(1), text.count("\n", 0, m.start()) + 1
            if z in zeilen and w not in bekannt and w not in vorher and (nah := aehnlich(w, [*idx["werte"], *idx["typen"]], 4, streng=True)):
                funde.setdefault(w, Fund(rel, z, w, f"schema.org has no '{w}'. Similar: {', '.join(nah)}."))
    return list(funde.values())


def _kurz(idx: dict, typ: str) -> str:
    """Typ mit seinen eigenen Angaben, damit der nächste Schritt gleich stimmt."""
    eigene = [f"{k}: {v}" for k, v in _angaben(idx, typ).items() if k not in idx["angaben"].get("ThingBase", {})]
    return f"{typ} ({', '.join(eigene[:16])}{', …' if len(eigene) > 16 else ''})"
