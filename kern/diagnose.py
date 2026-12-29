"""Diagnosepaket: alle Verläufe und Messwerte in einer ZIP-Datei – ohne Schlüssel.

Statt einzelne Dateien aus dem Datenordner herauszusuchen, legt ein Knopf ein Paket an, das man weitergeben
kann. Schlüssel und Passwörter, die die App kennt (GitHub, Websuche, Datenbanken, MCP-Server), werden in allen
Dateien unkenntlich gemacht, ebenso Werte aus .env und Ähnlichem und was an Form oder Namen als Schlüssel zu erkennen ist. Sehr kurze lassen sich nicht zuverlässig ersetzen – dann steht ein Hinweis im Bericht. Dateipfade und Code aus den eigenen Projekten bleiben enthalten – darauf weist die Oberfläche hin.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import __version__, geheim, geheimdateien, github, programmpfad, protokoll, sprache
from .config import data_dir

SECRET_KEY = re.compile(r"token|key|secret|password|passwort", re.I)
MAX_CMP_FILES = 80
MAX_BYTES = 25 * 1024 * 1024


def _tail(path: Path, lines: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:]) + "\n"


def _clean_settings(values: dict) -> tuple[dict, list[str]]:
    out, secrets = {}, []
    for k, v in values.items():
        if SECRET_KEY.search(k) and isinstance(v, str):
            if v:
                secrets.append(geheim.unprotect(v)[0])      # unter Windows steht hier nur die verschlüsselte Form
            out[k] = "***" if v else ""
        else:
            out[k] = v
    return out, secrets


# Zugangsdaten, die nur in den Verläufen stehen, weil das Modell eine Datei gelesen hat: an der Form oder am Namen davor
# erkannt. Verläufe sind JSON, teils in JSON: Vor Anführungszeichen und statt Zeilenumbrüchen steht dort „\\“.
_FORMEN = [re.compile(r"(?:(?<![A-Za-z0-9_])|(?<=\\[nrt]))" + rx.pattern.removeprefix(r"\b")) for name, rx in github.SECRET_RULES
           if "schlüssel" in name.lower() and name not in ("Privater Schlüssel", "Passwort/Schlüssel im Code")]
# Formen weiterer Anbieter. Nur hier: Beim Prüfen vor einem Commit wären Beispiele in Tests sonst ständig ein Fund.
_WEITERE = [re.compile(r"(?:(?<![A-Za-z0-9_])|(?<=\\[nrt]))(?:" + x + ")") for x in (
    r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?",                 # JWT
    r"SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}", r"pypi-[A-Za-z0-9_-]{30,}", r"hv[sbr]\.[A-Za-z0-9_-]{20,}",
    r"do[opr]_v1_[a-f0-9]{40,}", r"dapi[a-f0-9]{32}(?:-\d)?", r"gsk_[A-Za-z0-9]{30,}", r"xai-[A-Za-z0-9]{30,}",
    r"AT[AC]TT3[A-Za-z0-9_=-]{30,}", r"\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])",      # Atlassian, Telegram
    r"xapp-[A-Za-z0-9-]{20,}", r"[sr]k_test_[A-Za-z0-9]{16,}", r"whsec_[A-Za-z0-9+/=]{20,}",
    r"[A-Za-z0-9+/]{86}==")]                                                             # Azure-Speicherkonto
_WEBHOOK = re.compile(r"(?P<vor>https://hooks\.slack\.com/(?:services|workflows)/)[A-Za-z0-9/_-]{10,}")
_ANMELDUNG = re.compile(r"""(?P<vor>\b(?i:Bearer|Basic)\s{1,3})(?=\S*(?:\d|[a-z][A-Z]))(?P<wert>[A-Za-z0-9._~+/=-]{12,})""")
# --password WERT, define('DB_PASSWORD', 'WERT'), <password>WERT</password>
_GEHEIM = r"(?:passwor[dt]|passwd|passphrase|secret|(?<!max[_-])token|api[_-]?key|access[_-]?key|private[_-]?key)"
_WEITERE_STELLEN = [re.compile(x) for x in (
    rf"""(?i)(?P<vor>(?<!\S)--?[\w-]{{0,40}}{_GEHEIM}[ ]{{1,3}}\\*["']?)(?P<wert>[^\s"'\\-][^\s"'\\]{{3,}})""",
    rf"""(?i)(?P<vor>\bdefine\s{{0,3}}\(\s{{0,3}}\\*["'][\w.-]{{0,40}}{_GEHEIM}[\w.-]{{0,40}}\\*["']\s{{0,3}},\s{{0,3}}\\*["'])(?P<wert>[^"'\\\n]{{4,}})""",
    rf"""(?i)(?P<vor><[\w:.-]{{0,40}}{_GEHEIM}[\w.-]{{0,40}}(?:\s[^<>\n]{{0,200}})?>)(?P<wert>[^<>\s]{{4,}})(?=</)""")]
_KEIN_WERT = re.compile(rf"(?i){geheimdateien._NICHTS.pattern}|[\d.]+|str(?:ing)?|bytes|any|object")
_PEM = re.compile(r"""-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----[^"']*?(?:-----END[^"'-]*-----|(?=["'])|\Z)""")
_WORT = (r"[\w.-]{0,40}?(?:passwor[dt]|passwd|pwd|passphrase|secret|(?<!max_)token|api[_-]?key|access[_-]?key|"
         r"private[_-]?key)[\w.-]{0,40}")
_IN_ANFUEHRUNG = re.compile(rf"""(?i)(?P<vor>(?<![\w.-]){_WORT}\\*["']?\s{{0,3}}(?:=>|[=:])\s{{0,3}}\\*["'])(?P<wert>[^\s"'\\]{{4,}})(?=\\*["'])""")
_IN_ZEILE = re.compile(rf"""(?im)(?P<vor>(?:^|\\n|["'|])\s{{0,20}}(?:export\s+)?{_WORT}\s{{0,3}}[=:]\s{{0,3}})"""
                       r"""(?P<wert>[^\s"'\\(){}\[\],]{4,})(?=\s|\\|["']|$)""")


def _redact(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if len(s) >= 6:
            text = text.replace(s, "***")
    text = _PEM.sub("***", protokoll.redact(text))
    for rx in _FORMEN + _WEITERE:
        text = rx.sub("***", text)
    text = _WEBHOOK.sub(lambda m: m["vor"] + "***", text)
    for rx in (_IN_ANFUEHRUNG, _IN_ZEILE, _ANMELDUNG, *_WEITERE_STELLEN):
        text = rx.sub(lambda m: m[0] if _KEIN_WERT.fullmatch(m["wert"]) else m["vor"] + "***", text)
    return text


def target_dir() -> Path:
    dl = Path.home() / "Downloads"
    if dl.is_dir() and os.access(dl, os.W_OK):
        return dl
    d = data_dir() / "berichte"
    d.mkdir(parents=True, exist_ok=True)
    return d


def hinweis() -> str:
    """Was der Bericht nicht leisten kann (nach `build`)."""
    n = protokoll.kurze()
    return "" if not n else (sprache.t("{0} gespeicherte Passwörter sind", n) if n > 1 else sprache.t("Ein gespeichertes Passwort ist")) + \
        sprache.t(" kürzer als {0} Zeichen und wird im Bericht nicht ersetzt. Bitte vor dem Weitergeben "
          "nachsehen.", protokoll.MIN_LEN)


def build(dest: Path | None = None, extra: dict | None = None, laufend: dict | None = None,
          projekt: Path | None = None) -> Path:
    """Legt das Paket an und gibt seinen Pfad zurück. laufend: Zwischenstand eines Auftrags, der noch arbeitet."""
    base = data_dir()
    dest = dest or target_dir()
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / time.strftime("AI-Code-Assistant-Bericht-%Y%m%d-%H%M%S.zip")
    try:
        settings = json.loads((base / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    clean, secrets = _clean_settings(settings if isinstance(settings, dict) else {})
    from . import datenbank, mcp, mcp_oauth, ssh, zugaenge
    secrets += mcp_oauth.geheimnisse()                         # Token der MCP-Anmeldungen, falls sie doch wo auftauchen
    for laden in (datenbank.load, mcp.load, zugaenge.load, ssh.geheim_halten):                   # meldet ihre Passwörter und Schlüssel beim Protokoll an
        try:
            laden()
        except Exception as e:  # noqa: BLE001 – Bericht soll trotzdem entstehen
            protokoll.error("Fehlerbericht: Zugangsdaten lesen", e)
    for s in secrets:
        protokoll.add_secret(s)
    if projekt:                                                # Werte aus .env und Ähnlichem des offenen Projekts
        try:
            for stark, _ in geheimdateien.Verdecker(projekt)._werte(()).values():
                secrets += [f for w in sorted(stark, key=len, reverse=True) for f in dict.fromkeys(
                    (json.dumps(json.dumps(w, ensure_ascii=False)[1:-1], ensure_ascii=False)[1:-1], json.dumps(w, ensure_ascii=False)[1:-1], w))]
        except (OSError, ValueError) as e:
            protokoll.error("Fehlerbericht: Zugangsdaten des Projekts lesen", e)
    info = {"version": __version__, "zeit": time.strftime("%Y-%m-%d %H:%M:%S"),
            "system": platform.platform(), "python": sys.version.split()[0], **(extra or {})}
    if hinweis():
        info["hinweis"] = hinweis()
    try:
        from . import hardware
        info["hardware"] = hardware.detect()
    except Exception as e:  # noqa: BLE001 – Bericht soll trotzdem entstehen
        info["hardware"] = sprache.t("nicht ermittelbar: {0}", e)
    files: list[tuple[str, str]] = [
        ("info.json", json.dumps(info, ensure_ascii=False, indent=1, default=str)),
        ("einstellungen.json", json.dumps(clean, ensure_ascii=False, indent=1)),
    ]
    if laufend:
        files.append(("laufender_auftrag.json", json.dumps(laufend, ensure_ascii=False, indent=1, default=str)))
    for name in ("letzter_verlauf.json", "fehler_verlauf.json", "gedaechtnis_messwerte.json"):
        p = base / name
        if p.is_file():
            files.append((name, p.read_text(encoding="utf-8", errors="replace")))
    for name, lines in (("messungen.jsonl", 300), ("modellvergleich.jsonl", 30)):
        p = base / name
        if p.is_file():
            files.append((name, _tail(p, lines)))
    try:
        log = protokoll.tail(2000)
        if log:
            files.append(("fehlerprotokoll.log", log))
    except Exception:  # noqa: BLE001 – Bericht soll trotzdem entstehen
        pass
    cmp_dir = base / "modellvergleich"
    if cmp_dir.is_dir():
        logs = sorted(cmp_dir.rglob("*_verlauf.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in logs[:MAX_CMP_FILES]:
            files.append(("modellvergleich/" + f.relative_to(cmp_dir).as_posix(),
                          f.read_text(encoding="utf-8", errors="replace")))
    total = 0
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))        # Verläufe und Code: nur für diesen Benutzer
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files:
            data = _redact(text, secrets).encode("utf-8")
            if total + len(data) > MAX_BYTES:
                break
            total += len(data)
            z.writestr(name, data)
    return path


def reveal(path: Path) -> None:
    """Datei im Explorer markieren (Windows), sonst Ordner öffnen, wenn möglich."""
    try:
        if os.name == "nt":
            subprocess.Popen([programmpfad.programm("explorer"), "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(path.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
