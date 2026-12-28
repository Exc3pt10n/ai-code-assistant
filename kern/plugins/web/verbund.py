"""Zusammenhänge zwischen den Dateien einer Webseite: Links, Bilder und Sprungmarken ohne Ziel, Klassen ohne Gegenstück."""
from __future__ import annotations

import os
import posixpath
import re
import urllib.parse
from functools import lru_cache
from pathlib import Path

from ..schnittstelle import Stand
from . import css, seiten

HTML = (".html", ".htm")
STIL = (".css",)
# Hier können Klassen und Sprungmarken stehen, die erst zur Laufzeit in die Seite kommen
CODE = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".astro", ".php", ".py", ".rb", ".java", ".cs", ".cshtml", ".razor", ".go",
        ".twig", ".njk", ".hbs", ".ejs", ".liquid", ".erb", ".j2", ".pug", ".md", ".mdx", ".xml", ".json")
PRAEPROZESSOR = (".scss", ".sass", ".less", ".styl")
_AUSSEN = {"node_modules", "bower_components", "vendor", "dist", "build", "out", "_site", "target", "bin", "obj", "venv", "env", "__pycache__",
           "site-packages", "coverage"}
# Mit einer dieser Dateien baut oder liefert ein Programm die Seite aus; Skripte und Stile entstehen dann vielleicht erst
_GEBAUT = {"package.json", "composer.json", "requirements.txt", "pyproject.toml", "manage.py", "go.mod", "pom.xml", "build.gradle", "gemfile",
           "cargo.toml", "_config.yml", "hugo.toml", "mkdocs.yml", "ui5.yaml"}
HOECHSTENS, GROESSE, GESAMT = 1500, 400_000, 8_000_000
_DATEI = re.compile(r"\.(?:html?|css|js|mjs|png|jpe?g|gif|svg|webp|avif|ico|pdf|mp4|webm|mp3|ogg|wav|woff2?|ttf|otf|eot|json|webmanifest|txt|xml|zip)$", re.I)


def passt(root) -> bool:
    """Gibt es eigene HTML- oder CSS-Dateien? Sucht nicht beliebig lange."""
    gesehen = 0
    for ordner, unter, dateien in os.walk(root):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u.lower() not in _AUSSEN)
        if any(f.lower().endswith(HTML + STIL) for f in dateien):
            return True
        gesehen += 1 + len(dateien)
        if gesehen > 20_000:
            return False
    return False


def betrifft(rel: str) -> bool:
    return rel.lower().endswith(HTML + STIL + CODE + PRAEPROZESSOR) or bool(_DATEI.search(rel))


def _dateien(root) -> list[str]:
    out = []
    for ordner, unter, dateien in os.walk(root):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u.lower() not in _AUSSEN)
        rel = Path(ordner).relative_to(root).as_posix()
        out += [f if rel == "." else f"{rel}/{f}" for f in sorted(dateien)]
        if len(out) > 20_000:
            break
    return out


@lru_cache(maxsize=400)
def _seite(text: str) -> seiten.Seite:
    return seiten.lesen(text)


@lru_cache(maxsize=400)
def _stil(text: str) -> tuple[dict[str, int], list[tuple[int, str]]]:
    return css.klassen(text), css.verweise(text)


def befunde(root, lies) -> list[tuple[str, int, str]]:
    root = Path(root)
    alle = _dateien(root)
    alle += sorted(set(getattr(lies, "geaendert", ())) - set(alle))        # gelöschte gab es vorher noch
    texte: dict[str, str] = {}
    summe = 0
    voll = True                                             # alles gelesen? Sonst lässt sich nicht sagen, dass etwas fehlt
    for rel in alle:
        low = rel.lower()
        if not low.endswith(HTML + STIL + CODE) or posixpath.basename(low) == "package-lock.json":
            continue
        try:
            gross = (root / rel).stat().st_size > GROESSE
        except OSError:
            gross = False                                   # gerade gelöscht oder nur im anderen Stand
        if len(texte) >= HOECHSTENS or summe > GESAMT or gross and not low.endswith(".json"):
            voll = False
            continue
        if not gross and (t := lies(rel)) is not None:
            texte[rel] = t
            summe += len(t)
    # Dateien des anderen Standes: `lies` nennt für neue und gelöschte nur dort Text, wo es sie gibt
    da = {rel for rel in alle if rel in texte or not rel.lower().endswith(HTML + STIL + CODE) or lies(rel) is not None}
    seite = {r: _seite(t) for r, t in texte.items() if r.lower().endswith(HTML) and not re.search(r"<%|<\?(?!xml)|\[%", t)}
    stil = {r: _stil(t) for r, t in texte.items() if r.lower().endswith(STIL) and not css.VORLAGE.search(t)}
    ziele = _Ziele(root, da, any(posixpath.basename(r).lower() in _GEBAUT or r.lower().endswith((".csproj", ".php", ".py")) for r in alle))
    code = "\n".join(t for r, t in texte.items() if r.lower().endswith(CODE))
    out = []
    for rel, s in seite.items():
        out += _links(rel, s, seite, ziele, code)
    for rel, (_, verweise) in stil.items():
        for zeile, adresse in verweise:
            if t := ziele.pruefe(rel, adresse, "url"):
                out.append((rel, zeile, t))
    if voll and not any(r.lower().endswith(PRAEPROZESSOR) or re.match(r"(?:tailwind|uno|windi)\.config\.", posixpath.basename(r)) for r in alle):
        out += _klassen(seite, stil, texte, code, ziele)
    return out


def zu_seite(root, rel: str) -> list[tuple[str, int, str]]:
    """Alles, was an dieser Seite und ihren eigenen Stildateien falsch ist, auch Älteres."""
    root = Path(root)
    lies = Stand(root, {})
    if (text := lies(rel)) is None or len(text) > GROESSE:
        return []
    s, ziele, funde = seiten.lesen(text), _Ziele(root, set(), False), [(rel, z, t) for z, t in seiten.fehler(text)]
    stile = {ziele.aufloesen(rel, a) for element, _, a, _ in s.verweise if element.startswith("link:") and "stylesheet" in element} - {None}
    for datei in sorted(stile):
        if ".min." not in datei and (t := lies(datei)) is not None and len(t) <= GROESSE:
            funde += [(datei, z, x) for z, x in css.fehler(t)]
    return funde + [f for f in befunde(root, lies) if f[0] == rel or f[0] in stile]


class _Ziele:
    def __init__(self, root: Path, da: set[str], gebaut: bool):
        self.root, self.da, self.gebaut = root, da, gebaut
        self.klein = {r.lower(): r for r in da}

    def aufloesen(self, von: str, adresse: str) -> str | None:
        """Pfad im Projekt; None = keine Datei daneben, etwa eine Internetadresse, ein Weg des Servers oder eine Vorlage."""
        if not adresse or re.match(r"[a-zA-Z][\w+.-]*:|//|/|#|\?|~|@", adresse) or re.search(r"[{}$<>*\[\]]|%[A-Z_]+%", adresse):
            return None
        pfad = urllib.parse.unquote(re.split(r"[?#]", adresse)[0])
        ziel = posixpath.normpath(posixpath.join(posixpath.dirname(von), pfad))
        return None if ziel.startswith("..") or not _DATEI.search(ziel) else ziel

    def pruefe(self, von: str, adresse: str, art: str) -> str | None:
        ziel = self.aufloesen(von, adresse)
        if ziel is None or ziel in self.da:
            return None
        if anders := self.klein.get(ziel.lower()):
            return f'"{adresse}": the file is called "{posixpath.basename(anders)}" ({anders}). Upper and lower case differ, which fails on most web servers.'
        teile = ziel.lower().split("/")
        if any(t in _AUSSEN or t.startswith(".") for t in teile[:-1]) or re.search(r"(?:^|/)resources/sap", ziel):      # UI5 kommt vom Server
            return None                                     # entsteht beim Bauen oder wird nicht angesehen
        if self.gebaut and (art != "url" and ziel.lower().endswith((".js", ".mjs", ".css", ".json")) or self._woanders(ziel)):
            return None
        if (self.root / ziel).is_file() and not ziel.lower().endswith(HTML + STIL + CODE):
            return None
        return f'"{adresse}" does not exist (expected at {ziel}).'

    def _woanders(self, ziel: str) -> bool:
        """Der Server liefert die Datei vielleicht aus einem anderen Ordner aus."""
        teile = ziel.lower().split("/")
        ende = "/" + "/".join(t for t in teile[-2:])
        return any(("/" + r).endswith(ende) or ("/" + r).endswith("/" + teile[-1]) for r in self.klein)


def _links(rel: str, s: seiten.Seite, seite: dict, ziele: _Ziele, code: str) -> list[tuple[str, int, str]]:
    if s.basis or not s.ganz:                               # Eine Teilseite landet in einer anderen Datei, von dort zählen ihre Wege
        return []
    out = []
    for element, attribut, adresse, zeile in s.verweise:
        if element.startswith("link:") and re.search(r"preconnect|dns-prefetch|canonical|alternate", element):
            continue
        if t := ziele.pruefe(rel, adresse, element):
            out.append((rel, zeile, f"<{element.split(':')[0]} {attribut}>: {t}"))
            continue
        if element not in ("a", "area") or "#" not in adresse or re.search(r"[{}$<]", adresse):
            continue
        pfad, _, marke = adresse.partition("#")
        ziel = seite.get(ziele.aufloesen(rel, pfad) or "") if pfad else s
        marke = urllib.parse.unquote(marke)
        # „#/weg“ und „#!“ sind Adressen für Skripte, „#top“ kennt der Browser selbst
        if ziel is None or ziel.vorlage or not ziel.ganz or not re.fullmatch(r"[\w\u0080-\uffff.:-]+", marke) or marke.lower() == "top" \
                or marke in ziel.ids or marke in ziel.namen or marke in code or any(marke in t for t in ziel.skripte):
            continue
        out.append((rel, zeile, f'Link to "{adresse}": there is no element with the id "{marke}"' + (f" in {pfad}." if pfad else " on this page.")))
    return out


def _klassen(seite: dict, stil: dict, texte: dict, code: str, ziele: _Ziele) -> list[tuple[str, int, str]]:
    """Klassen, die nur auf einer Seite stehen: in HTML ohne Regel oder in CSS ohne Element."""
    out = []
    namen = {k for klassen, _ in stil.values() for k in klassen}
    im_html = {k for s in seite.values() for k, _ in s.klassen}
    gelinkt: set[str] = set()
    alles_code = code + "\n".join(t for s in seite.values() for t in s.skripte)
    # Klassennamen, die ein Skript zusammensetzt: "btn-" + art, `btn-${art}`
    anfaenge = {m[1] for m in re.finditer(r"([A-Za-z_][\w-]*(?:-|_))(?=[\"'`]|\$\{|\{)", alles_code)}

    def im_code(k: str) -> bool:
        return bool(re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", alles_code)) or any(k.startswith(a) for a in anfaenge)

    for rel, s in seite.items():
        fremd = s.basis or s.vorlage or not s.ganz
        eigene = set()
        for element, _, adresse, _ in s.verweise:
            if element.startswith("link:") and "stylesheet" in element:
                if re.match(r"(?:https?:)?//fonts\.", adresse):
                    continue                                # nur Schriften
                ziel = ziele.aufloesen(rel, adresse) or (adresse.split("?")[0].lstrip("/") if re.match(r"/(?!/)", adresse) else None)
                if ziel not in stil:
                    fremd = True                            # aus dem Internet, aus vendor oder erst beim Bauen erzeugt
                else:
                    gelinkt.add(ziel)
                    eigene.add(ziel)
                    fremd = fremd or any(ziele.aufloesen(ziel, a) not in stil and re.search(r"\.css\b", a) for _, a in stil[ziel][1])
            elif element == "script" and re.match(r"(?:https?:)?//", adresse):
                fremd = True                                # etwa Tailwind aus dem Internet
        im_kopf = {k for _, t in s.stile for k in css.klassen(t)}
        if fremd or not eigene and not s.stile:
            continue
        zeilen: dict[int, list[str]] = {}
        for k, z in s.klassen:
            zeilen.setdefault(z, []).append(k)
        gemeldet = set()
        for z, ks in zeilen.items():
            if any(k in namen or k in im_kopf for k in ks):
                ks = [k for k in ks if _tippfehler(k, namen | im_kopf)]
            for k in ks:
                if k not in gemeldet and k not in namen and k not in im_kopf and not k.startswith("js-") and not im_code(k):
                    gemeldet.add(k)
                    nah = _tippfehler(k, namen | im_kopf)
                    out.append((rel, z, f'The class "{k}" has no rule in any stylesheet and no script uses it.'
                                + (f' Did you mean "{nah}"?' if nah else "")))
    for rel in sorted(gelinkt):
        if ".min." in rel:
            continue
        ohne = [(k, z) for k, z in stil[rel][0].items() if k not in im_html and not im_code(k)]
        if len(ohne) <= max(3, min(10, len(stil[rel][0]) * 0.4)):   # sonst ein Baukasten, von dem die Seite nur einen Teil braucht
            out += [(rel, z, f'No page or script uses the class "{k}". Remove the rule if nothing else needs it.') for k, z in ohne]
    return out


def _tippfehler(k: str, namen: set[str]) -> str | None:
    import difflib
    if k in namen or len(k) < 5:
        return None
    nah = difflib.get_close_matches(k, namen, 1, 0.88)
    # „spalte-1“ und „spalte-2“ sind keine Tippfehler
    return nah[0] if nah and re.sub(r"\d", "", nah[0]) != re.sub(r"\d", "", k) else None
