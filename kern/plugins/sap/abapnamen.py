"""Namen aus dem SAP-Standard zum Nachschlagen: Gibt es diese Klasse, diese Methode, diesen Parameter?

abaplint findet Syntaxfehler, aber keine erfundenen SAP-Klassen: Was es nicht kennt, könnte ja im System stehen. Ohne
SAP-System gibt es zwei frei nutzbare Quellen, und beide sind unvollständig:

* die Objektliste von SAP für Clean Core (Apache 2.0): gut 70.000 Namen von Klassen, Tabellen, CDS-Views … samt Nachfolgern
* die Nachbildungen von open-abap und abaplint (MIT): einige hundert Klassen und Interfaces mit Methoden und Parametern

Deshalb sagt die App nie „gibt es nicht“, sondern „steht nicht darin“. Die Quellen lädt sie auf Wunsch unter „Werkzeuge
einrichten“, in einem festen Stand mit Prüfsumme. Behalten wird nur ein Index mit Namen, ausgeführt wird nichts.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import zipfile
from functools import lru_cache
from pathlib import Path

from ... import sprache
from ...abapleser import ARTEN, RICHTUNG, Index, Pruefung, klassen_lesen, zeig_methode
from ...abapleser import werte as _werte

SLUG = "sap-abap"
VERSION = "2026-12"
FORMAT = 1
MB = 15
_ZIP = "https://codeload.github.com/{0}/zip/{1}"
# (Projekt, Stand, Prüfsumme über den Inhalt)
QUELLEN = (
    ("SAP/abap-atc-cr-cv-s4hc", "f5ca7597fdc36e7bfa909f32c7d5bdec935bf437",
     "10a5f0db5858200a4903c9ca21689abd45ecad821c54dd2f99827e58b8796b2f"),
    ("abaplint/deps", "a3620e7afd8066683cd3b50c212fb685146e4cc1",
     "5154ab239f8db8d5eb4e1475c3ae1eb50328f7c763c7fe0849c9965e55b7d9bd"),
    ("open-abap/open-abap-core", "84cd297ed4403619e848e9b2552beed47215ae72",
     "65562e8c87e4339aac21d4447d4b5a094bedf3e54827027b2936d031e02bf89c"),
    ("open-abap/open-abap-gui", "afe9591304dc8517c6cacb314ffbe22840affa84",
     "9f010e5146b0aece561531c17d2a2bda6523bf67e73ee506c7c15156e81b88b3"),
)
_LISTEN = ("objectReleaseInfoLatest.json", "objectReleaseInfo_PCELatest.json", "objectClassifications_SAP.json")
_SAPNAME = re.compile(r"(?:CL|IF|CX|CF|CA|CB)_\w+\Z", re.I)


def gebraucht(root) -> bool:
    import os
    gelesen = 0
    for _ordner, unter, dateien in os.walk(root):
        unter[:] = [u for u in unter if not u.startswith(".") and u != "node_modules"]
        if any(f.lower().endswith(".abap") for f in dateien):
            return True
        gelesen += len(dateien)
        if gelesen > 20000:
            break
    return False


# ------------------------------------------------------------------------------------------ Laden und Index
def laden(ziel: Path, log, progress) -> str:
    from .abapunit import _inhalt_sha256
    from ...werkzeuge import ToolError, download
    log(sprache.t("Lade {0} zum Nachschlagen …", "SAP-Standard (ABAP)"))
    tmp = ziel.with_name(ziel.name + ".neu")
    archive = []
    try:
        for i, (projekt, stand, soll) in enumerate(QUELLEN):
            fort = (lambda x, i=i: progress((i + x) / len(QUELLEN))) if progress else None
            f = download(_ZIP.format(projekt, stand), None, fort)
            try:
                roh = f.read_bytes()
            finally:
                f.unlink(missing_ok=True)
            if _inhalt_sha256(roh) != soll:
                raise ToolError(sprache.t("Prüfsumme stimmt nicht für {0} – Download verworfen.", projekt))
            archive.append(roh)
        idx = index_bauen(archive)
        if len(idx["klassen"]) < 200 or len(idx["namen"].get("CLAS", "")) < 10000:
            raise ToolError(sprache.t("Das Archiv von {0} enthält keinen Quelltext – abgebrochen.", "SAP-Standard (ABAP)"))
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        (tmp / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (tmp / "quelle.json").write_text(json.dumps({"name": "SAP-Standard (ABAP)", "version": VERSION}, ensure_ascii=False),
                                         encoding="utf-8")
        shutil.rmtree(ziel, ignore_errors=True)
        tmp.rename(ziel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return f"SAP-Standard (ABAP) {VERSION}"


def index_bauen(archive: list[bytes]) -> dict:
    """namen: Art → Namen, veraltet: Name → Nachfolger, klassen: Name → Aufbau (siehe _klasse)."""
    namen: dict[str, set] = {}
    veraltet: dict[str, list] = {}
    klassen: dict[str, dict] = {}
    for roh in archive:
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            for info in z.infolist():
                datei = info.filename.rsplit("/", 1)[-1]
                if info.file_size > 40_000_000:
                    continue
                if datei in _LISTEN:
                    d = json.loads(z.read(info))
                    for o in d.get("objectReleaseInfo") or d.get("objectClassifications") or []:
                        art, name = o.get("objectType"), str(o.get("objectKey") or "").upper()
                        if art not in ARTEN or not re.fullmatch(r"[\w/]{2,60}", name):
                            continue
                        namen.setdefault(art, set()).add(name)
                        nach = [str(s.get("objectKey") or "").upper() for s in o.get("successors") or []]
                        if o.get("state") == "deprecated" or nach:
                            alt = veraltet.setdefault(name, [])
                            alt += [n for n in nach if n and n not in alt and n != name]
                elif "/src/" in info.filename and re.search(r"\.(?:clas|intf)\.abap$", datei):
                    for name, k in klassen_lesen(z.read(info).decode("utf-8", "replace")).items():
                        if _SAPNAME.match(name):
                            _vereinen(klassen, name, k)
    return {"format": FORMAT, "namen": {a: " ".join(sorted(n)) for a, n in sorted(namen.items())}, "veraltet": veraltet,
            "klassen": klassen}


def _vereinen(klassen: dict, name: str, k: dict) -> None:
    """Dieselbe Klasse steht in mehreren Nachbildungen: alles behalten, was eine davon kennt."""
    da = klassen.setdefault(name, k)
    if da is k:
        return
    da["ober"] = da["ober"] or k["ober"]
    da["intf"] = list(dict.fromkeys(da["intf"] + k["intf"]))
    da["werte"] = {**k["werte"], **da["werte"]}
    for m, v in k["meth"].items():
        alt = da["meth"].get(m)
        if alt is None:
            da["meth"][m] = v
        else:
            alt["p"] = {**v["p"], **alt["p"]}
            alt["ex"] = list(dict.fromkeys(alt["ex"] + v["ex"]))


@lru_cache(maxsize=2)
def _index(datei: str, _stand: float) -> Index:
    return Index(json.loads(Path(datei).read_text(encoding="utf-8")))


def index(ordner: Path) -> Index:
    f = ordner / "index.json"
    return _index(str(f), f.stat().st_mtime)


# ------------------------------------------------------------------------------------------ Nachsehen
UNVOLLSTAENDIG = "These sources are incomplete: a name missing here may still exist in a real SAP system."


def _beschreibung(idx: Index, titel: str, name: str) -> str:
    kopf = f"[{titel}] {name.lower()}: " + (" / ".join(idx.arten(name)) or ("interface" if name.startswith("IF_") else "class"))
    if name in idx.veraltet:
        nach = ", ".join(n.lower() for n in idx.veraltet[name][:5])
        kopf += ", not released for ABAP Cloud" + (f", SAP names as successor: {nach}" if nach else "")
    k = idx.klassen.get(name)
    if not k:
        return kopf + (". Its methods and parameters are not known here: say that they are unverified." if name in idx.oo else "")
    if k["ober"]:
        kopf += f", inherits from {k['ober'].lower()}"
    if k["intf"]:
        kopf += ", implements " + ", ".join(i.lower() for i in k["intf"])
    meth = idx.methoden(name) or k["meth"]
    zeilen = [zeig_methode(m, v) for m, v in meth.items()]
    if len(zeilen) > 30:
        zeilen = zeilen[:12] + ["other methods: " + ", ".join(m.lower() for m in list(meth)[12:140])]
    werte = [w.lower() for w in k["werte"]]
    return "\n  ".join([kopf, *zeilen, *(["constants, attributes, types, events: " + ", ".join(werte[:60])] if werte else [])])


def nachsehen(ordner: Path, titel: str, name: str) -> tuple[list[str], list[tuple[str, str]]]:
    from ...nachschlagen import aehnlich
    idx = index(ordner)
    teile = [t for t in re.split(r"=>|->|::|\.|\s+", name.upper().strip("() ")) if t]
    if not teile:
        return [], []
    klasse, glied = teile[0], teile[1] if len(teile) > 1 else ""
    if "~" in klasse and not glied:
        klasse, glied = klasse.split("~", 1)
    if glied and klasse in idx.klassen:
        meth, werte = idx.methoden(klasse) or idx.klassen[klasse]["meth"], _werte(idx, klasse)
        if glied in meth:
            return [f"[{titel}] {klasse.lower()}: {zeig_methode(glied, meth[glied])}"], []
        if glied in werte:
            return [f"[{titel}] {klasse.lower()} has '{glied.lower()}' ({werte[glied].lower()})"], []
        return [], [(f"{klasse.lower()}=>{n.lower()}", "") for n in aehnlich(glied, [*meth, *werte], 8)] or [
            (klasse.lower(), "known, but not this member")]
    if idx.arten(klasse) or klasse in idx.klassen:
        return [_beschreibung(idx, titel, klasse)], []
    traeger = [k for k, v in idx.klassen.items() if klasse in v["meth"]]
    if traeger:
        return [f"[{titel}] {k.lower()}: {zeig_methode(klasse, idx.klassen[k]['meth'][klasse])}" for k in traeger[:6]], []
    vorrat = idx.oo if _SAPNAME.match(klasse) else set().union(*idx.namen.values())
    return [], [(n.lower(), "") for n in aehnlich(klasse, vorrat, 8)]


# ------------------------------------------------------------------------------------------ Neue Zeilen prüfen
HINWEIS = ("[AI Code Assistant could not confirm these SAP names. This is a hint, not an error: there is no SAP system here and the "
           "open-source lists are incomplete.\n{funde}\nDid you write one of them from memory? Check it with lookup_api and use a "
           "listed name if it does the same. If you know that the name exists, keep it and do not rewrite working code. Name what "
           "stays unconfirmed in your final answer.]")
_EIGENE = re.compile(r"^\s*(?:CLASS|INTERFACE):?\s+(\w+)", re.I | re.M)


def _text(idx: Index, b: list) -> str:
    """Befunde zu einer Klasse und Art als ein Hinweis."""
    from ...nachschlagen import aehnlich
    k, erster = b[0].klasse, b[0]
    if erster.art == "klasse":
        nah = aehnlich(k, idx.oo, 4, streng=True)
        return f"{k.lower()} is not in SAP's object lists available here." + (
            " Similar names: " + ", ".join(n.lower() for n in nah) + "." if nah else "")
    meth = idx.methoden(k) or {}
    if erster.art == "methode":
        namen = list(dict.fromkeys(x.methode for x in b))
        nah = list(dict.fromkeys(n for x in namen for n in aehnlich(x, meth, 4) if n != "CONSTRUCTOR"))
        return (f"{k.lower()}: method {', '.join(n.lower() + '()' for n in namen[:8])} not known. " + (
            "Similar methods: " + ", ".join(n.lower() for n in nah[:8]) if nah else
            "Known methods: " + ", ".join(n.lower() for n in list(meth)[:25])) + ".")
    if erster.art == "wert":
        alle = [n for n in _werte(idx, k) if not n.startswith(k + "~")]
        nah = list(dict.fromkeys(n for x in b for n in aehnlich(x.methode, alle, 4)))
        return (f"{k.lower()}: {', '.join(dict.fromkeys(x.methode.lower() for x in b))} not known as constant, attribute or type. " + (
            "Similar: " + ", ".join(n.lower() for n in nah[:8]) if nah else "Known: " + ", ".join(n.lower() for n in list(alle)[:25])) + ".")
    ziel, da = f"{k.lower()}=>{erster.methode.lower()}()", meth[erster.methode]["p"]
    if erster.art == "richtung":
        return f"{ziel}: {erster.parameter.lower()} is declared as {RICHTUNG[da[erster.parameter][0]]}, so the caller passes it after " \
               f"{erster.soll}, not after {erster.ist}."
    kennt = ", ".join(f"{n.lower()} ({RICHTUNG[v[0]]})" for n, v in da.items()) or "none"
    return f"{ziel}: parameter {', '.join(dict.fromkeys(x.parameter.lower() for x in b))} not known. Known parameters: {kennt}."


def pruefe(aenderungen: dict[str, tuple[str | None, str]], ordner: Path, root: Path | None = None) -> list:
    """Neue Zeilen in ABAP-Dateien gegen die bekannten SAP-Namen. Was das Projekt selbst definiert oder schon vorher benutzt
    hat, gilt als bekannt. Je Klasse und Art gibt es einen Hinweis."""
    from ...nachschlagen import Fund, _neue_zeilen
    abap = {p: v for p, v in aenderungen.items() if p.lower().endswith(".abap")}
    if not abap:
        return []
    idx = index(ordner)
    eigene = {n.upper() for _a, neu in abap.values() for n in _EIGENE.findall(neu)}
    offen = []
    for rel, (alt, neu) in abap.items():
        zeilen = _neue_zeilen(alt, neu)
        offen += [(rel, b) for b in Pruefung(idx, neu, eigene).lauf() if b.zeile in zeilen]
    if not offen:
        return []
    vorher = [a for a, _n in abap.values() if a]
    if root is not None:
        vorher += _andere(Path(root), set(abap))
    text = "\n".join(vorher).upper()
    eigene, worte = {n.upper() for n in _EIGENE.findall(text)}, set(re.findall(r"\w+", text))
    gruppen: dict[tuple, list] = {}
    for rel, b in offen:
        benutzt = b.art != "richtung" and {b.klasse, *re.split("~", b.methode), b.parameter} - {""} <= worte
        if b.klasse not in eigene and not benutzt:
            gruppen.setdefault((b.art, b.klasse, *((b.methode,) if b.parameter else ()), *((b.parameter,) if b.soll else ())),
                               []).append((rel, b))
    return [Fund(g[0][0], g[0][1].zeile, g[0][1].name, _text(idx, [b for _r, b in g]), weich=True) for g in gruppen.values()]


def _andere(root: Path, ohne: set[str]) -> list[str]:
    import os
    out, gross = [], 0
    for ordner, unter, dateien in os.walk(root):
        unter[:] = [u for u in unter if not u.startswith(".") and u != "node_modules"]
        for f in dateien:
            p = Path(ordner, f)
            if not f.lower().endswith(".abap") or p.relative_to(root).as_posix() in ohne or p.is_symlink():
                continue
            try:
                out.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            gross += len(out[-1])
            if gross > 30_000_000:
                return out
    return out
