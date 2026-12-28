"""WordPress-Projekte erkennen (Plugin, Theme oder ganze Website) und prüfen, ob ihre Dateien zueinander passen."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..schnittstelle import lies_datei

_AUSSEN = {"node_modules", "vendor", "vendor-prefixed", "wp-admin", "wp-includes", "tests", "test"}
MAX_PHP = 400                   # mehr PHP-Dateien liest die Prüfung der Textdomain nicht
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,80}")
_EIGENE_ORDNER = ("wp-content/plugins", "wp-content/themes", "plugins", "themes")


# ---------------------------------------------------------------- Erkennen
def kopf(text: str | None) -> dict[str, str]:
    """Angaben im Kopf eines Plugins oder Themes, Namen klein. WordPress liest dafür die ersten 8 KB."""
    out: dict[str, str] = {}
    for m in re.finditer(r"^[ \t/*#@]*([A-Z][A-Za-z ]{2,24}):[ \t]*(.*?)[ \t]*(?:\*/|\?>|$)", (text or "")[:8192].replace("\r", "\n"), re.M):
        out.setdefault(m[1].lower(), m[2])
    return out


@dataclass(frozen=True)
class Teil:
    """Ein Plugin oder Theme im Projekt."""
    art: str                    # „plugin“ oder „theme“
    ordner: str                 # im Projekt, „“ = das Projekt selbst
    datei: str                  # Hauptdatei oder style.css, bezogen auf ordner
    slug: str                   # so heißt sein Ordner in WordPress
    kopf: dict

    @property
    def pfad(self) -> str:
        return self.unter(self.datei)

    def unter(self, rel: str) -> str:
        return f"{self.ordner}/{rel}" if self.ordner else rel


def _teil(root: Path, ordner: str) -> Teil | None:
    d = root / ordner
    try:
        namen = sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".php")[:40]
    except OSError:
        return None
    ordnername = d.name if ordner else ""
    if (k := kopf(lies_datei(d, "style.css"))).get("theme name"):
        return Teil("theme", ordner, "style.css", _slug(ordnername, k, root.name), k)
    # Liegen mehrere Dateien mit Kopf im Ordner, zählt die mit dem Namen des Ordners
    namen.sort(key=lambda n: n[:-4] != d.name)
    for n in namen:
        if (k := kopf(lies_datei(d, n))).get("plugin name"):
            return Teil("plugin", ordner, n, _slug(ordnername, k, n[:-4]), k)
    return None


def _slug(ordnername: str, k: dict, sonst: str) -> str:
    """In WordPress zählt der Ordnername. Das Projekt selbst heißt auf der Platte oft anders, darum dort zuerst die Textdomain."""
    for n in (ordnername, k.get("text domain", ""), sonst):
        if SLUG.fullmatch(n.lower()):
            return n.lower()
    return re.sub(r"[^a-z0-9]+", "-", sonst.lower()).strip("-") or "projekt"


def teile(root) -> list[Teil]:
    """Plugins und Themes: das Projekt selbst, sonst seine Unterordner und die üblichen Orte einer Website."""
    root = Path(root)
    if t := _teil(root, ""):
        return [t]
    ordner = [""] + [o for o in _EIGENE_ORDNER if (root / o).is_dir()]
    out = []
    for o in ordner:
        try:
            unter = sorted(p.name for p in (root / o).iterdir() if p.is_dir() and not p.name.startswith(".") and p.name not in _AUSSEN)
        except OSError:
            continue
        out += [t for u in unter[:60] if (t := _teil(root, f"{o}/{u}" if o else u))]
    return out


def ist_website(root) -> bool:
    return (Path(root) / "wp-includes" / "version.php").is_file()


def hat_bloecke(root, t: Teil) -> bool:
    return next(_finde(Path(root), t.ordner, "block.json"), None) is not None


def _finde(root: Path, ordner: str, endung: str):
    """Dateien eines Plugins oder Themes, deren Name so endet."""
    for d, unter, dateien in os.walk(root / ordner):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and u not in _AUSSEN)
        for f in sorted(dateien):
            if f.lower().endswith(endung):
                yield Path(d, f).relative_to(root).as_posix()


# ---------------------------------------------------------------- Passen die Dateien zusammen?
def betrifft(rel: str) -> bool:
    low = rel.lower()
    return low.endswith((".php", "readme.txt", "style.css", "block.json"))


def _version(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def _zeile(text: str, muster: str) -> int:
    m = re.search(muster, text, re.M | re.I)
    return text.count("\n", 0, m.start()) + 1 if m else 0


# Erste Angabe ist der Text, letzte die Domain. Nur wo beide als fester Text dastehen.
_DOMAIN = re.compile(r"(?<![\w>:$])(?:__|_e|esc_html__|esc_html_e|esc_attr__|esc_attr_e)\(\s*(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\$]|\\.)*\")\s*,\s*(['\"])([\w.-]+)\1\s*\)")
_KONSTANTE = re.compile(r"(?:\bdefine\(\s*['\"](\w*VERSION)['\"]\s*,|\bconst\s+(\w*VERSION)\s*=)\s*['\"](\d[\w.-]*)['\"]")
_FREMDE_VERSION = re.compile(r"MIN|MAX|REQUIRE|PHP|^WP_$|WORDPRESS|DB|SCHEMA|API|TESTED|UPGRADE|LAST|PREV", re.I)


def befunde(root: Path, lies) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    alle = teile(root)
    for t in alle if len(alle) <= 5 else []:                  # eine ganze Website voller fremder Plugins ist nicht gemeint
        text = lies(t.pfad)
        if text is None:
            continue
        k = kopf(text)
        if t.art == "plugin" and "plugin name" not in k:
            continue                                           # Stand vor der Änderung, da war es noch keins
        out += _versionen(t, text, k, lies)
        out += _textdomain(root, t, k, lies)
        out += _bloecke(root, t, lies)
    return out


def _versionen(t: Teil, text: str, k: dict, lies) -> list[tuple[str, int, str]]:
    out, v = [], k.get("version", "")
    if t.art == "plugin" and v:
        for m in _KONSTANTE.finditer(text):
            name = m[1] or m[2]
            if m[3] != v and not _FREMDE_VERSION.search(name.removesuffix("VERSION")):
                out.append((t.pfad, text.count("\n", 0, m.start()) + 1, f"{name} is {m[3]}, but the plugin header says version {v}. Keep both the same."))
    rel = t.unter("readme.txt")
    liesmich = lies(rel)
    if not liesmich or not (r := kopf(liesmich)):
        return out
    stabil = r.get("stable tag", "")
    if v and stabil and stabil.lower() != "trunk" and stabil != v:
        out.append((rel, _zeile(liesmich, r"^\s*Stable tag:"), f"Stable tag is {stabil}, but {t.datei} says version {v}. WordPress.org delivers the stable tag, so both must be the same."))
    if v and (log := re.search(r"^==\s*Changelog\s*==[^\n]*\n(.*?)(?=^==[^=]|\Z)", liesmich, re.M | re.S | re.I)) \
            and re.search(r"^=\s*v?\d", log[1], re.M) and not re.search(rf"^=[^\n=]*(?<![\d.]){re.escape(v)}(?![\d.]*\d)", log[1], re.M):
        out.append((rel, _zeile(liesmich, r"^==\s*Changelog"), f"The changelog has no entry for version {v}."))
    for feld in ("requires at least", "requires php"):
        a, b = k.get(feld, ""), r.get(feld, "")
        if a and b and _auffuellen(a) != _auffuellen(b):
            out.append((rel, _zeile(liesmich, rf"^\s*{feld}:"), f"'{feld.capitalize().replace('php', 'PHP')}' is {b} here, but {a} in {t.datei}."))
    return out


def _auffuellen(v: str) -> tuple:
    z = _version(v)
    return z + (0,) * (4 - len(z))


def _textdomain(root: Path, t: Teil, k: dict, lies) -> list[tuple[str, int, str]]:
    """Texte mit der Domain eines anderen Plugins bleiben unübersetzt. Zählt nur, wenn die meisten Texte die eigene benutzen."""
    soll = k.get("text domain", "")
    if not soll:
        return []
    fremd, eigene = [], 0
    for i, rel in enumerate(_finde(root, t.ordner, ".php")):
        if i >= MAX_PHP:
            return []
        text = lies(rel) or ""
        for m in _DOMAIN.finditer(text):
            if m[2] == soll:
                eigene += 1
            elif m[2] != "default":
                fremd.append((rel, text.count("\n", 0, m.start()) + 1, f"Text domain '{m[2]}', but this {t.art} uses '{soll}'. The text would never be translated."))
    return fremd if eigene > len(fremd) else []


def _bloecke(root: Path, t: Teil, lies) -> list[tuple[str, int, str]]:
    out = []
    for rel in _finde(root, t.ordner, "block.json"):
        try:
            b = json.loads(lies(rel) or "")
        except (ValueError, RecursionError):
            continue                                           # kaputtes JSON meldet der Kern
        if not isinstance(b, dict) or "name" not in b:
            continue
        if not re.fullmatch(r"[a-z][a-z0-9-]*/[a-z][a-z0-9-]*", str(b["name"])):
            out.append((rel, 0, f"Block name '{b['name']}' is not valid. It needs the form namespace/block-name in lower case."))
        render = b.get("render")
        # Skripte und Stile entstehen erst beim Bauen, render.php schreibt man selbst
        if isinstance(render, str) and render.startswith("file:"):
            ziel = os.path.normpath(os.path.join(os.path.dirname(rel), render[5:])).replace(os.sep, "/")
            if ziel.startswith("..") or lies(ziel) is None:
                out.append((rel, 0, f"'render' points to {render[5:]}, but this file does not exist."))
    return out
