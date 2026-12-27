"""Zugangsdaten aus dem Projekt nicht an fremde Rechner schicken.

Gesehen 27.12.2026: In kleinen Projekten gehen alle Textdateien mit der ersten Frage mit. Lag eine .env darin, bekam ein
Cloud-Modell die Passwörter, ohne dass es jemand merkte. Liest das Modell die Datei selbst oder gibt ein Befehl sie aus,
ist es dasselbe. Deshalb greift der Schutz an der einen Stelle, durch die alles muss: kurz vor dem Senden.

Die Werte aus Dateien wie .env werden dort durch ******** ersetzt, die Namen bleiben stehen. Das Modell sieht also, dass
es DB_PASSWORD gibt, aber nicht den Wert. Modelle auf dem eigenen Rechner oder im eigenen Netz bekommen alles wie bisher.

Es ist eine Heuristik: Ein Passwort, das nur im Quelltext steht, erkennt sie nicht."""
from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import geheim
from .backends import is_cloud_model

MASKE = geheim.MASKE
MAX_BYTES = 200_000
_VORLAGE = re.compile(r"(?:^|[._-])(?:example|sample|template|dist|beispiel|vorlage|muster)(?:[._-]|$)", re.I)
_NAME = re.compile(
    r"\.env(?:[._-][\w.-]+)?|[\w-]+\.env|\.(?:npmrc|pypirc|netrc|pgpass|htpasswd|git-credentials)|_netrc|id_(?:rsa|dsa|ecdsa|ed25519)|"
    r".+\.(?:pem|key|ppk)|"
    r"(?:[\w.-]*[._-])?(?:credentials?|secrets?|zugang(?:sdaten)?|zugaenge|passw[oö]e?rt(?:er)?|passwords?|service[-_]?account|"
    r"tokens?|api[-_]?keys?)(?:[._-][\w.-]*)?\.(?:json|ya?ml|toml|ini|conf|cfg|txt|properties|xml|php)", re.I)
_ZEILE = re.compile(r"""^[\s,{]*(?:export\s+|set\s+|-\s+)?["']?([\w.\-/:@]+?)["']?\s*(?:=>|[=:])\s*(.+?)[\s,;}]*$""")
_JSON = re.compile(r'"([\w.\- ]+)"\s*:\s*"((?:\\.|[^"\\])+)"')
_NICHTS = re.compile(r"(?i)true|false|null|none|yes|no|on|off|ja|nein|an|aus|localhost|\$\{?\w+\}?|<[^>]*>|\*+|x+|\.\.\.|\d{1,5}")


def ist_geheimdatei(rel: str) -> bool:
    name = rel.replace("\\", "/").rsplit("/", 1)[-1]
    return bool(_NAME.fullmatch(name)) and not _VORLAGE.search(name)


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


def _aus_text(name: str, text: str) -> tuple[set[str], set[tuple[str, str]]]:
    """(Werte, die überall verdeckt werden, (Name, Wert) nur hinter ihrem Namen)."""
    stark: set[str] = set()
    schwach: set[tuple[str, str]] = set()
    if "PRIVATE KEY" in text or name.lower().endswith((".pem", ".key", ".ppk")) or name.startswith("id_"):
        stark |= {z.strip() for z in text.splitlines() if len(z.strip()) >= 20 and not z.lstrip().startswith("-----") and ": " not in z}
    paare = [(m[1], m[2]) for m in _JSON.finditer(text)]
    for z in text.splitlines():
        if not z.lstrip().startswith(("#", ";", "//")) and (m := _ZEILE.match(z)):
            paare.append((m[1], m[2]))
    env = ".env" in name.lower()
    for k, v in paare:
        v = v.strip().strip("\"'")
        if v[:1] in "{[" or not v or _NICHTS.fullmatch(v):
            continue
        teile = geheim.verdecken(v)[1]                     # postgres://nutzer:passwort@…, ghp_…
        klingt = bool(geheim.NAME.fullmatch(k.rsplit("/", 1)[-1].lstrip("_:")))
        if not klingt:
            stark |= {t for t in teile if len(t) >= 6 and ":" not in t}
            if not env or geheim._HARMLOS.fullmatch(v) or len(v) < 16 or re.search(r"\s", v) or "://" in v:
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
        self.getroffen: set[str] = set()              # Dateien, aus denen schon etwas verdeckt wurde

    def _dateien(self, bekannt) -> list[str]:
        out = {r for r in bekannt if ist_geheimdatei(r)}
        try:                                          # von Git ignorierte Dateien stehen nicht in der Projektliste
            for p in [*self.root.iterdir(), *(q for d in self.root.iterdir() if d.is_dir() and not d.is_symlink()
                                              and d.name not in ("node_modules", ".git", "vendor", ".venv") for q in d.iterdir())]:
                if ist_geheimdatei(p.name) and p.is_file():
                    out.add(p.relative_to(self.root).as_posix())
        except OSError:
            pass
        return sorted(out)

    def _werte(self, bekannt) -> dict[str, tuple[set, set]]:
        neu = {}
        for rel in self._dateien(bekannt):
            p = self.root / rel
            try:
                st = p.stat()
                key = (st.st_mtime_ns, st.st_size)
                alt = self._stand.get(rel)
                if alt and alt[0] == key:
                    neu[rel] = alt
                elif st.st_size <= MAX_BYTES:
                    werte = _aus_text(p.name, p.read_bytes().decode("utf-8", "replace"))
                    if alt:                           # der alte Wert steht noch im Verlauf
                        werte = (werte[0] | alt[1][0], werte[1] | alt[1][1])
                    neu[rel] = (key, werte)
            except OSError:
                continue
        self._stand = {**self._stand, **neu}          # gelöschte Datei: Werte bleiben verdeckt
        return {r: s[1] for r, s in self._stand.items()}

    def nachrichten(self, messages: list[dict], bekannt=()) -> list[dict]:
        """Die Nachrichten mit ******** statt der Werte. Die übergebenen bleiben unverändert."""
        regeln = []
        for rel, (stark, schwach) in self._werte(bekannt).items():
            for v in stark:
                roh = {v, v.replace("\\", "\\\\").replace('"', '\\"')}
                regeln += [(rel, r, re.compile(re.escape(r)), MASKE) for r in roh]
            for k, v in schwach:
                regeln.append((rel, v, re.compile(rf"({re.escape(k)}[\"']?\s*(?:=>|[=:])\s*[\"']?){re.escape(v)}(?![\w-])"), r"\1" + MASKE))
        if not regeln:
            return messages
        regeln.sort(key=lambda r: -len(r[1]))         # das längste zuerst

        def sauber(wert):
            if isinstance(wert, str):
                for rel, roh, rx, ersatz in regeln:
                    if roh in wert:
                        wert, n = rx.subn(ersatz, wert)
                        if n:
                            self.getroffen.add(rel)
                return wert
            if isinstance(wert, dict):
                return {k: sauber(v) if k not in ("images", "_images") else v for k, v in wert.items()}
            return [sauber(v) for v in wert] if isinstance(wert, list) else wert
        return [sauber(m) for m in messages]
