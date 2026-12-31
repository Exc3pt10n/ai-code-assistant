"""Zugangsdaten aus dem Projekt nicht an fremde Rechner schicken.

Gesehen 27.12.2026: In kleinen Projekten gehen alle Textdateien mit der ersten Frage mit. Lag eine .env darin, bekam ein
Cloud-Modell die Passwörter, ohne dass es jemand merkte. Liest das Modell die Datei selbst oder gibt ein Befehl sie aus,
ist es dasselbe. Deshalb greift der Schutz an der einen Stelle, durch die alles muss: kurz vor dem Senden.

Die Werte aus Dateien wie .env werden dort durch ******** ersetzt, die Namen bleiben stehen. Das Modell sieht also, dass
es DB_PASSWORD gibt, aber nicht den Wert. Modelle auf dem eigenen Rechner oder im eigenen Netz bekommen alles wie bisher.

Es ist eine Heuristik: Ein Passwort, das nur im Quelltext steht, erkennt sie nicht."""
from __future__ import annotations

import html
import ipaddress
import os
import re
import stat
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import geheim, sperre
from .backends import is_cloud_model

MASKE = geheim.MASKE
MAX_BYTES = 2_000_000
NICHT_HINEIN = {"node_modules", ".git", "vendor", ".venv", "venv", "__pycache__"}      # was das Modell dort liest, meldet `_gelesene`
_BINAER = re.compile(r".+\.(?:pfx|p12|kdbx?|jks|keystore)", re.I)                     # Schlüsselspeicher: darin steht kein lesbarer Text
_SICHERUNG = re.compile(r"(?:\.(?:bak|backup|old|orig|save|sav|swp|swo|tmp|copy|kopie|\d{1,8})|~)$", re.I)
_VORLAGE = re.compile(r"(?:^|[._-])(?:example|sample|template|dist|beispiel|vorlage|muster)(?:[._-]|$)", re.I)
_NAME = re.compile(
    r"\.env(?:rc|[._-][\w.-]+)?|[\w-]+\.env|[\w.-]+\.tfvars(?:\.json)?|appsettings(?:\.[\w-]+)?\.json|wp-config\.php|"
    r"\.(?:npmrc|pypirc|netrc|pgpass|htpasswd|git-credentials)|_netrc|id_(?:rsa|dsa|ecdsa|ed25519)|"
    r".+\.(?:pem|key|ppk|pfx|p12|kdbx?|jks|keystore|ovpn)|"
    r"(?:[\w.-]*[._-])?(?:credentials?|secrets?|zugang(?:sdaten)?|zugaenge|passw[oö]e?rt(?:er)?|passwords?|service[-_]?account|"
    r"tokens?|api[-_]?keys?)(?:[._-][\w.-]*)?\.(?:json|ya?ml|toml|ini|conf|cfg|txt|properties|xml|php)", re.I)
_ZEILE = re.compile(r"""^[\s,{]*(?:export\s+|set\s+|-\s+)?["'$]?([\w.\-/:@]+?)["']?\s*(?:=>|[=:])\s*(.+)$""")
_PFAD = re.compile(r"(?:^|/)(?:\.aws/(?:credentials|config)|\.docker/config\.json)$", re.I)
# <password>…</password>, password="…", <add key="ApiKey" value="…"/>, define('DB_PASSWORD', '…')
_WEITERE = [re.compile(r"<([\w.:-]{1,80})(?:\s[^<>]{0,200})?>\s{0,50}([^<>\s][^<>]{0,500})</"), re.compile(r"""\b([\w.:-]{1,80})\s?=\s?"([^"\n]{1,500})\""""),
            re.compile(r"""\b(?:key|name)\s?=\s?"([^"\n]{1,80})"\s{1,20}value\s?=\s?"([^"\n]{1,500})\"""", re.I),
            re.compile(r"""\bdefine\s{0,5}\(\s{0,5}["']([\w.-]{1,80})["']\s{0,5},\s{0,5}["']([^"'\n]{1,500})["']""", re.I)]
_KURZNAME = re.compile(r"(?i)(?:.*[^a-z])?(?:pw|pin|dsn|salt|webhook)(?:[^a-z].*)?")
_JSON = re.compile(r'"([\w.\- ]+)"\s*:\s*"((?:\\.|[^"\\])+)"')
_NICHTS = re.compile(r"(?i)true|false|null|none|yes|no|on|off|ja|nein|an|aus|localhost|\$\{?\w+\}?|<[^>]*>|\*+|x+|\.\.\.|\d{1,5}")


def ist_geheimdatei(rel: str) -> bool:
    rel = rel.replace("\\", "/").rstrip(" .")
    for _ in range(4):                                    # .env.bak, id_rsa.old~ sind so geheim wie das Original
        name = rel.rsplit("/", 1)[-1]
        if _NAME.fullmatch(name) or _PFAD.search(rel) or name.startswith(".") and name.endswith(".swp") and ist_geheimdatei(name[1:-4]):
            return not _VORLAGE.search(name)
        kurz = _SICHERUNG.sub("", rel)
        if kurz == rel:
            return False
        rel = kurz
    return False


def _zufaellig(v: str) -> bool:
    """Sieht der Wert in einer .env nach einem Schlüssel oder Passwort aus? Rechner, Pfade, Zahlen und Wörter nicht."""
    if re.search(r"\s", v):
        return False
    if "://" in v:                                         # Webhook-Adresse: Der lange Teil am Ende ist das Geheimnis
        return any(len(t) >= 16 and re.search(r"\d", t) and re.search(r"[A-Za-z]", t) for t in re.split(r"[/?&=:@.]", v.split("://", 1)[1]))
    if geheim._HARMLOS.fullmatch(v):
        return False
    arten = sum(bool(re.search(m, v)) for m in ("[a-z]", "[A-Z]", r"\d", r"[^\w.:/\\,@-]"))
    return len(v) >= 16 or len(v) >= 8 and arten >= 3


def geht_nach_aussen(model: str | None, url: str = "") -> bool:
    """Verlassen Anfragen an dieses Modell das eigene Netz?"""
    if is_cloud_model(model):
        return True
    host = (urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    if not host or "." not in host and ":" not in host or host.endswith((".local", ".lan", ".home", ".internal", ".box", ".localhost")):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return True


def _lesen(p: Path) -> str:
    """Auch UTF-16 und UTF-8 mit Kennung am Anfang, wie Windows-Programme es schreiben."""
    b = p.read_bytes()
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        return b.decode("utf-16", "replace")
    if b[1:2] == b"\0" or b[:1] == b"\0":
        return b.decode("utf-16-le" if b[1:2] == b"\0" else "utf-16-be", "replace")
    return b.decode("utf-8-sig", "replace")


def _aus_text(name: str, text: str) -> tuple[set[str], set[tuple[str, str]]]:
    """(Werte, die überall verdeckt werden, (Name, Wert) nur hinter ihrem Namen)."""
    stark: set[str] = set()
    schwach: set[tuple[str, str]] = set()
    if "PRIVATE KEY" in text or name.lower().endswith((".pem", ".key", ".ppk")) or name.startswith("id_"):
        stark |= {z.strip() for z in text.splitlines() if len(z.strip()) >= 20 and not z.lstrip().startswith("-----") and ": " not in z}
    paare = [(m[1], m[2]) for m in _JSON.finditer(text)]
    endung = name.lower().rsplit(".", 1)[-1]
    if endung in ("xml", "php", "json"):
        paare += [(m[1], html.unescape(m[2]).strip()) for rx in _WEITERE for m in rx.finditer(text) if geheim.NAME.fullmatch(m[1]) or _KURZNAME.fullmatch(m[1])]
    for z in text.splitlines():
        if not z.lstrip().startswith(("#", ";", "//")) and (m := _ZEILE.match(z.rstrip(" \t\r,;}"))):
            paare.append((m[1], m[2]))
    env = ".env" in name.lower()
    for k, v in paare:
        v = v.strip().strip("\"'")
        if v[:1] in "{[" or not v or _NICHTS.fullmatch(v):
            continue
        teile = geheim.verdecken(v)[1]                     # postgres://nutzer:passwort@…, ghp_…
        kurz = k.rsplit("/", 1)[-1].lstrip("_:")
        klingt = bool(geheim.NAME.fullmatch(kurz) or _KURZNAME.fullmatch(kurz))
        if not klingt:
            stark |= {t for t in teile if len(t) >= 6 and ":" not in t}
            if not env or not _zufaellig(v):
                continue
        # „PASSWORD=secret“: Das Wort kommt auch im Quelltext vor, dort muss es stehen bleiben
        if len(v) < 8 or re.fullmatch(r"[a-zäöüß]+|[A-ZÄÖÜ]?[a-zäöüß]+|[\d.]+", v):
            schwach.add((k, v))
        else:
            stark.add(v)
    return stark, schwach


class Verdecker:
    """Kennt die geheimen Werte eines Projekts. Liest die Dateien nur neu, wenn sie sich geändert haben."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._stand: dict[str, tuple] = {}
        self._gefunden: tuple[float, set[str]] = (0.0, set())
        self._genannt: set[str] = set()               # Dateien, die ein Werkzeug des Modells ausdrücklich nennt
        self.getroffen: set[str] = set()              # Dateien, aus denen schon etwas verdeckt wurde

    def _suchen(self) -> set[str]:
        """Geheimdateien im ganzen Projekt. Von Git ignorierte stehen nicht in der Projektliste. Der Durchgang gilt kurz weiter,
        in großen Projekten länger; was das Modell inzwischen selbst liest, meldet `_gelesene`."""
        bis, out = self._gefunden
        if time.monotonic() < bis:
            return out
        start, out = time.monotonic(), set()
        for dp, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in NICHT_HINEIN]
            for f in files:
                rel = os.path.relpath(os.path.join(dp, f), self.root).replace("\\", "/")
                if ist_geheimdatei(rel):
                    out.add(rel)
            if time.monotonic() - start > 5:          # riesiger Ordner: Rest nur über `_gelesene`
                break
        dauer = time.monotonic() - start
        self._gefunden = (time.monotonic() + (20 * dauer if dauer > 0.05 else 0), out)
        return out

    def _gelesene(self, messages: list[dict]) -> None:
        """Dateien, die das Modell mit einem Werkzeug oder Befehl anspricht, egal wo sie liegen."""
        for m in messages:
            for c in m.get("tool_calls") or [] if isinstance(m, dict) else []:
                f = c.get("function") if isinstance(c.get("function"), dict) else c
                args = f.get("arguments")
                werte = args.values() if isinstance(args, dict) else [args]
                for w in werte:
                    if isinstance(w, str) and len(w) <= 4000:
                        for t in re.split(r"[\s\"'=;|&<>(),{}]+", w):
                            t = t.replace("\\", "/").removeprefix("./")
                            if ist_geheimdatei(t):
                                self._genannt.add(t)

    def _dateien(self, bekannt) -> list[str]:
        return sorted({r for r in bekannt if ist_geheimdatei(r)} | self._suchen() | self._genannt | set(sperre.textdateien(self.root)))

    def _werte(self, bekannt) -> dict[str, tuple[set, set]]:
        neu = {}
        for rel in self._dateien(bekannt):
            p = self.root / rel
            try:
                st = p.stat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                key = (st.st_mtime_ns, st.st_size)
                alt = self._stand.get(rel)
                if alt and alt[0] == key:
                    neu[rel] = alt
                elif st.st_size <= MAX_BYTES and not _BINAER.fullmatch(_SICHERUNG.sub("", p.name)):
                    werte = _aus_text(p.name, _lesen(p))
                    if alt:                           # der alte Wert steht noch im Verlauf
                        werte = (werte[0] | alt[1][0], werte[1] | alt[1][1])
                    neu[rel] = (key, werte)
            except OSError:
                continue
        self._stand = {**self._stand, **neu}          # gelöschte Datei: Werte bleiben verdeckt
        return {r: s[1] for r, s in self._stand.items()}

    def nachrichten(self, messages: list[dict], bekannt=()) -> list[dict]:
        """Die Nachrichten mit ******** statt der Werte. Die übergebenen bleiben unverändert."""
        self._gelesene(messages)
        regeln = []
        for rel, (stark, schwach) in self._werte(bekannt).items():
            for v in stark:
                roh = {v, v.replace("\\", "\\\\").replace('"', '\\"')}
                regeln += [(rel, r, re.compile(re.escape(r)), MASKE) for r in roh]
            for k, v in schwach:
                regeln.append((rel, v, re.compile(rf"({re.escape(k)}[\"']?\s*(?:=>|[=:])\s*[\"']?){re.escape(v)}(?![\w-])"), r"\1" + MASKE))
        zu = bool(sperre.finden(self.root))
        if not regeln and not zu:
            return messages
        regeln.sort(key=lambda r: -len(r[1]))         # das längste zuerst

        def sauber(wert):
            if isinstance(wert, str):
                for rel, roh, rx, ersatz in regeln:
                    if roh in wert:
                        wert, n = rx.subn(ersatz, wert)
                        if n:
                            self.getroffen.add(rel)
                return sperre.verdecke(self.root, wert) if zu else wert
            if isinstance(wert, dict):
                return {k: sauber(v) if k not in ("images", "_images") else v for k, v in wert.items()}
            return [sauber(v) for v in wert] if isinstance(wert, list) else wert
        return [sauber(m) for m in messages]
