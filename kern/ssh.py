"""Eigene Server per SSH: nachsehen, Befehle ausführen, Dateien hinkopieren.

AICA erreicht nur Server, die der Nutzer in den Einstellungen eingetragen hat. Die Verbindung macht das SSH des Systems (Windows bringt
es mit), angemeldet wird nur mit Schlüsseln: Ein Passwort fragt, speichert und kennt die App nicht. Die eigene SSH-Konfiguration des
Nutzers bleibt außen vor, weil sie Programme starten und Anschlüsse weiterleiten kann.

Den Schlüssel des Servers bestätigt der Nutzer einmal. Danach gilt nur dieser eine: Meldet sich unter der Adresse ein Rechner mit einem
anderen, bricht die Verbindung ab, bevor etwas gesendet ist.

Was ohne Rückfrage läuft, entscheidet sshlesen.py. Alles andere fragt jedes Mal (Entscheidung vom 29.12.2026).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import NamedTuple

from . import geheim, geheimdateien, programmpfad, protokoll, sprache
from .config import data_dir, privat_schreiben
from .project import NO_WINDOW

VERBINDEN = 10              # Sekunden für den Verbindungsaufbau
ZEIT_LESEN, ZEIT_TUN, ZEIT_MAX = 60, 300, 1800
AUSGABE_MAX = 1_000_000     # je Kanal, der Rest wird verworfen
DATEI_MAX = 500_000_000
BEFEHL_MAX = 6000           # mehr lässt sich auf der Rückfrage nicht mehr überblicken
FELDER = ("name", "host", "port", "user", "key", "enabled", "hostkey", "system", "shell")
UNIX = ("Linux", "Darwin", "FreeBSD", "OpenBSD", "NetBSD")
# Anmelde-Shells, für die sshlesen.py gilt. csh und tcsh ersetzen „!“ auch in Anführungszeichen und lesen „2>&1“ als Datei „1“
SHELLS = ("sh", "bash", "dash", "ash", "zsh", "ksh", "mksh")
_ALGORITHMEN = "ssh-ed25519,ecdsa-sha2-nistp256,ecdsa-sha2-nistp384,ecdsa-sha2-nistp521,rsa-sha2-512,rsa-sha2-256"

_lock = threading.RLock()


class SshError(Exception):
    pass


# ------------------------------------------------------------------------------------------- Einstellungen
def _file() -> Path:
    return data_dir() / "ssh_server.json"


def _ordner() -> Path:
    return data_dir() / "ssh"


def clean_name(name) -> str:
    return re.sub(r"[^\w.-]", "_", str(name or "").strip())[:40].strip("_.-")


def _norm(e: dict) -> dict:
    host = str(e.get("host") or "").strip().strip("[]")
    # Das erste Zeichen: ssh läse „-o…“ als Schalter
    if not re.fullmatch(r"[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9])?|[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*(?:%\w+)?", host):
        raise ValueError(sprache.t("Bitte die Adresse des Servers angeben, z. B. 192.168.178.20."))
    user = str(e.get("user") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_][\w.@\\-]*\$?", user):
        raise ValueError(sprache.t("Bitte den Benutzer angeben, mit dem du dich auf dem Server anmeldest."))
    try:
        port = int(e.get("port") or 22)
    except (TypeError, ValueError):
        raise ValueError(sprache.t("Der Port muss eine Zahl sein.")) from None
    if not 0 < port <= 65535:
        raise ValueError(sprache.t("Der Port muss zwischen 1 und 65535 liegen."))
    key = str(e.get("key") or "").strip().strip('"')
    if re.search(r'["\n\r\0]', key):
        raise ValueError(sprache.t("Der Pfad der Schlüsseldatei enthält unerlaubte Zeichen."))
    hostkey = str(e.get("hostkey") or "")
    if not re.fullmatch(r"[\w@.-]+ [A-Za-z0-9+/=]+", hostkey):
        hostkey = ""
    return {"name": clean_name(e.get("name")) or clean_name(host) or "server", "host": host, "port": port, "user": user, "key": key,
            "enabled": e.get("enabled", True) is not False, "hostkey": hostkey,
            "system": str(e.get("system") or "") if hostkey else "", "shell": clean_name(e.get("shell")) if hostkey else ""}


def load(streng: bool = False) -> list[dict]:
    """streng: vor dem Ändern. Eine unlesbare Datei gilt dann als Fehler und nicht als leer, sonst gingen alle Server verloren."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        if streng:
            raise ValueError(sprache.t("Die gespeicherten Server lassen sich nicht lesen: {0}", _file())) from e
        return []
    out = []
    for e in d if isinstance(d, list) else []:
        try:
            out.append(_norm(e))
        except (ValueError, AttributeError):
            continue
    return out


def save(entries: list[dict]) -> None:
    privat_schreiben(_file(), json.dumps([{k: e.get(k, "") for k in FELDER} for e in entries], indent=1, ensure_ascii=False))


def public(entries: list[dict]) -> list[dict]:
    return [{**{k: e[k] for k in FELDER if k != "hostkey"}, "fingerprint": fingerabdruck(e["hostkey"]) if e["hostkey"] else "",
             "liest_frei": liest_frei(e)} for e in entries]


def liest_frei(e: dict) -> bool:
    """Gilt auf diesem Server die Liste der lesenden Befehle?"""
    return e["system"] in UNIX and e.get("shell", "") in SHELLS


def _gleich(a: str, b: str) -> bool:
    return a.lower() == b.lower()


def upsert(entry: dict) -> dict:
    """Eintrag speichern. Der bestätigte Schlüssel des Servers bleibt nur bei gleicher Adresse gültig; von der Oberfläche kommt er nie."""
    neu = _norm({**entry, "hostkey": "", "system": "", "shell": ""})
    alt_name = clean_name(entry.get("old_name")) or neu["name"]
    with _lock:
        return _einsetzen(entry, neu, alt_name)


def _einsetzen(entry: dict, neu: dict, alt_name: str) -> dict:
    da = load(streng=True)
    alt = next((e for e in da if _gleich(e["name"], alt_name)), None)
    if any(_gleich(e["name"], neu["name"]) and e is not alt for e in da) or alt and not entry.get("old_name"):
        raise ValueError(sprache.t("Es gibt schon einen Server mit dem Namen „{0}“.", neu["name"]))
    if alt and (alt["host"], alt["port"]) == (neu["host"], neu["port"]):
        neu["hostkey"] = alt["hostkey"]
        if neu["user"] == alt["user"]:              # die Anmelde-Shell gehört zum Benutzer
            neu["system"], neu["shell"] = alt["system"], alt["shell"]
    if alt:
        neu["enabled"] = alt["enabled"]
    save([neu if e is alt else e for e in da] if alt else [*da, neu])
    return neu


def _aendern(name: str, **werte) -> None:
    with _lock:
        save([{**e, **werte} if _gleich(e["name"], name) else e for e in load(streng=True)])


def set_enabled(name: str, on: bool) -> None:
    _aendern(name, enabled=bool(on))


def remove(name: str) -> None:
    with _lock:
        save([e for e in load(streng=True) if not _gleich(e["name"], name)])


def eintrag(name: str) -> dict:
    e = next((e for e in load() if _gleich(e["name"], str(name))), None)
    if e is None:
        raise ValueError(sprache.t("Der Server „{0}“ ist nicht eingetragen.", name))
    return e


def bereit() -> list[dict]:
    """Server, die das Modell benutzen darf: eingeschaltet und mit bestätigtem Schlüssel."""
    return [e for e in load() if e["enabled"] and e["hostkey"]]


def find(name: str = "") -> dict:
    da = bereit()
    if not da:
        raise SshError("no server is set up. The user can add one in the settings under Server (SSH). Tell them; do not try another way.")
    hit = next((e for e in da if _gleich(e["name"], str(name or "").strip())), None)
    if hit:
        return hit
    if not name and len(da) == 1:
        return da[0]
    raise SshError(f"unknown server '{name}'. Available: " + ", ".join(e["name"] for e in da) +
                   ". Only servers from the user's settings can be reached.")


# ------------------------------------------------------------------------------------------- Programm und Schlüssel
def programm(name: str = "ssh") -> str | None:
    """Das SSH des Systems, unter Windows zuerst das mitgelieferte: Nur das kennt den Schlüsseldienst von Windows."""
    if os.name == "nt":
        w = Path(os.environ.get("SystemRoot") or r"C:\Windows")
        for sub in ("System32", "Sysnative"):
            p = w / sub / "OpenSSH" / f"{name}.exe"
            if p.is_file():
                return str(p)
    return programmpfad.finde(name)


def _ssh() -> str:
    p = programm()
    if not p:
        raise SshError(sprache.t("Auf diesem Rechner fehlt SSH. Windows: Einstellungen → System → Optionale Features → OpenSSH-Client. "
                                 "Linux: Paket openssh-client."))
    return p


def eigener_schluessel() -> tuple[Path, str]:
    """(Datei, öffentlicher Teil) des Schlüssels, den AICA selbst angelegt hat; „“, wenn es keinen gibt."""
    f = _ordner() / "aica_ed25519"
    try:
        return f, f.with_suffix(".pub").read_text(encoding="utf-8").strip() if f.is_file() else ""
    except OSError:
        return f, ""


_angemeldet: tuple = ()
_zeilen: set[str] = set()


def geheim_halten() -> None:
    """Der App den eigenen Schlüssel bekannt machen: Sie verdeckt ihn dann in jeder Ausgabe und lässt ihn in keine Internetadresse."""
    global _angemeldet
    f = _ordner() / "aica_ed25519"
    try:
        st = f.stat()
        stand = (str(f), st.st_mtime_ns, st.st_size)
        if stand == _angemeldet:
            return
        zeilen = f.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return
    for z in zeilen:
        if len(z.strip()) >= 12 and not z.startswith("-----"):
            protokoll.add_secret(z.strip())
            _zeilen.add(z.strip())
    _angemeldet = stand


def verbergen(text: str) -> str:
    """Den eigenen Schlüssel in der Ausgabe eines Befehls unkenntlich machen."""
    geheim_halten()
    for z in _zeilen:
        text = text.replace(z, "***")
    return text


def schluessel_anlegen() -> str:
    """Legt einen Schlüssel nur für AICA an und liefert den öffentlichen Teil. Einen vorhandenen lässt die App stehen."""
    f, da = eigener_schluessel()
    if da:
        return da
    keygen = programm("ssh-keygen")
    if not keygen:
        _ssh()
        raise SshError(sprache.t("ssh-keygen fehlt auf diesem Rechner."))
    f.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(f.parent, 0o700)
    for alt in (f, f.with_suffix(".pub")):
        alt.unlink(missing_ok=True)
    r = subprocess.run([keygen, "-q", "-t", "ed25519", "-N", "", "-C", "AICA", "-f", str(f)], stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=30, creationflags=NO_WINDOW, cwd=str(f.parent))
    pub = eigener_schluessel()[1]
    if r.returncode or not pub:
        raise SshError(sprache.t("Der Schlüssel ließ sich nicht anlegen: {0}", (r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300]))
    geheim_halten()
    return pub


def fingerabdruck(hostkey: str) -> str:
    """„SHA256:…“, wie ihn ssh und ssh-keygen anzeigen."""
    try:
        roh = base64.b64decode(hostkey.split()[1], validate=True)
    except (IndexError, ValueError):
        return ""
    return "SHA256:" + base64.b64encode(hashlib.sha256(roh).digest()).decode().rstrip("=")


# ------------------------------------------------------------------------------------------- Verbindung
def _wert(pfad) -> str:
    """Pfad als Wert von „-o“: in Anführungszeichen, unter Windows mit /, % verdoppelt."""
    p = str(pfad)
    return '"' + (p.replace("\\", "/") if os.name == "nt" else p.replace("\\", "\\\\")).replace("%", "%%") + '"'


def _argumente(e: dict, bekannt: Path, pruefen: str = "yes", anmelden: bool = True) -> list[str]:
    """Alles Nötige steht hier, nichts kommt aus ~/.ssh/config. Die Angaben gelten in der Reihenfolge, die erste gewinnt."""
    o = {"BatchMode": "yes", "StrictHostKeyChecking": pruefen, "UserKnownHostsFile": _wert(bekannt),
         "GlobalKnownHostsFile": "none", "HostKeyAlias": "aica", "CheckHostIP": "no", "UpdateHostKeys": "no", "VerifyHostKeyDNS": "no",
         "HashKnownHosts": "no", "HostKeyAlgorithms": _ALGORITHMEN, "ConnectTimeout": VERBINDEN, "ConnectionAttempts": 1,
         "ServerAliveInterval": 15, "ServerAliveCountMax": 4, "ForwardAgent": "no", "ForwardX11": "no", "ClearAllForwardings": "yes",
         "PermitLocalCommand": "no", "ControlMaster": "no", "ControlPath": "none", "Tunnel": "no", "EscapeChar": "none", "RequestTTY": "no",
         "PasswordAuthentication": "no", "KbdInteractiveAuthentication": "no", "GSSAPIAuthentication": "no", "HostbasedAuthentication": "no",
         "PreferredAuthentications": "publickey" if anmelden else "none", "LogLevel": "ERROR"}
    if not anmelden:
        o["PubkeyAuthentication"] = "no"
    elif e["key"] or eigener_schluessel()[1]:
        pfad = Path(e["key"]).expanduser() if e["key"] else eigener_schluessel()[0]
        o["IdentityFile"], o["IdentitiesOnly"] = _wert(pfad), "yes"
    return [_ssh(), "-F", "none", "-T", *(x for k, v in o.items() for x in ("-o", f"{k}={v}")), "-p", str(e["port"]), "-l", e["user"], "--", e["host"]]


def _umgebung() -> dict[str, str]:
    """Ohne Fenster für Passwörter und ohne die Schlüssel, die andere Programme in der Umgebung ablegen."""
    behalten = re.compile(r"PATH|HOME|USER|LOGNAME|USERNAME|USERPROFILE|HOMEDRIVE|HOMEPATH|SYSTEMROOT|WINDIR|SYSTEMDRIVE|TEMP|TMP|TMPDIR|"
                          r"APPDATA|LOCALAPPDATA|PROGRAMDATA|COMSPEC|PATHEXT|SSH_AUTH_SOCK|NODEFAULTCURRENTDIRECTORYINEXEPATH", re.I)
    return {**{k: v for k, v in os.environ.items() if behalten.fullmatch(k)}, "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C.UTF-8"}


class Lauf(NamedTuple):
    code: int
    aus: str
    fehler: str
    status: str                 # „“, „zeit“ oder „stopp“


def _starten(argv: list[str], eingabe=None, zeit: float = ZEIT_LESEN, stop=None) -> Lauf:
    """eingabe: offene Datei, deren Inhalt zum Server geht."""
    kw = {"creationflags": NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    ort = _ordner()
    ort.mkdir(parents=True, exist_ok=True)
    try:
        p = subprocess.Popen(argv, stdin=eingabe or subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(ort),
                             env=_umgebung(), **kw)
    except OSError as x:
        raise SshError(sprache.t("SSH ließ sich nicht starten: {0}", x)) from x
    puffer: list[bytearray] = [bytearray(), bytearray()]

    def lesen(strom, b: bytearray) -> None:
        while stueck := strom.read1(65536):
            if len(b) < AUSGABE_MAX:
                b += stueck[:AUSGABE_MAX - len(b)]
    faeden = [threading.Thread(target=lesen, args=(s, b), daemon=True) for s, b in zip((p.stdout, p.stderr), puffer)]
    for f in faeden:
        f.start()
    ende, status = time.monotonic() + zeit, ""
    while p.poll() is None:
        if stop and stop():
            status = "stopp"
        elif time.monotonic() > ende:
            status = "zeit"
        if status:
            p.kill()
            p.wait()
            break
        time.sleep(0.05)
    for f in faeden:
        f.join(3)
    aus, fehler = (bytes(b).decode("utf-8", "replace").replace("\r\n", "\n") for b in puffer)
    return Lauf(p.returncode, aus, fehler, status)


def _grund(fehler: str, e: dict) -> str:
    """Meldung von ssh → ein Satz, der sagt, was zu tun ist. „“: Die Verbindung stand, der Befehl selbst endete mit 255."""
    f = fehler.lower()
    wer = f"{e['user']}@{e['host']}"
    if "host key verification failed" in f or "identification has changed" in f or "no matching host key" in f or "no hostkey alg" in f:
        return sprache.t("Angehalten: Unter {0} meldet sich ein Rechner mit einem anderen Schlüssel als dem bestätigten. Wurde der Server neu "
                         "aufgesetzt? Dann bestätige den neuen Fingerabdruck in den Einstellungen unter „Server (SSH)“. Sonst könnte sich "
                         "jemand dazwischengeschaltet haben.", e["host"])
    if "unprotected private key" in f or "bad permissions" in f:
        return sprache.t("SSH lehnt die Schlüsseldatei ab, weil andere Benutzer dieses Rechners sie lesen dürfen.")
    if "permission denied" in f and "(" in f or "too many authentication failures" in f:
        return sprache.t("{0} nimmt den Schlüssel nicht an. Entweder steht er dort noch nicht in ~/.ssh/authorized_keys, oder er hat ein "
                         "Passwort und ist im Schlüsseldienst (ssh-agent) dieses Rechners nicht geladen.", wer)
    if "could not resolve" in f:
        return sprache.t("Die Adresse {0} ist nicht bekannt.", e["host"])
    if "timed out" in f or "no route" in f or "unreachable" in f:
        return sprache.t("{0} antwortet nicht. Ist der Server an und im selben Netz?", f"{e['host']}:{e['port']}")
    if "connection refused" in f:
        return sprache.t("{0} nimmt keine SSH-Verbindung an. Läuft dort der SSH-Dienst, und stimmt der Port?", f"{e['host']}:{e['port']}")
    if re.search(r"(?m)^(?:ssh:|kex_exchange|connection (?:closed|reset)|client_loop|ssh_|bad configuration|command-line|unable to negotiate|"
                 r"no such identity|load key|banner exchange)", f):
        return sprache.t("Die SSH-Verbindung klappt nicht: {0}", " ".join(fehler.split())[:300])
    return ""


def _bekannt(e: dict) -> Path:
    """Datei mit genau dem bestätigten Schlüssel dieses Servers. Je Schlüssel eine eigene, sie ändert sich nie."""
    f = _ordner() / ("server_" + hashlib.sha256(e["hostkey"].encode()).hexdigest()[:24])
    text = f"aica {e['hostkey']}\n"
    try:
        if f.read_text(encoding="utf-8") == text:
            return f
    except OSError:
        pass
    privat_schreiben(f, text)
    return f


def ausfuehren(e: dict, befehl: str, zeit: float = ZEIT_LESEN, stop=None, eingabe=None) -> Lauf:
    """Befehl auf dem Server. SshError, wenn die Verbindung nicht zustande kam oder abriss."""
    if not e["hostkey"]:
        raise SshError(sprache.t("Der Fingerabdruck dieses Servers ist noch nicht bestätigt."))
    r = _starten([*_argumente(e, _bekannt(e)), befehl], eingabe, zeit, stop)
    if r.code == 255 and not r.status and (grund := _grund(r.fehler, e)):
        raise SshError(grund)
    return r


# ------------------------------------------------------------------------------------------- Einrichten
_gesehen: dict[str, tuple[str, int, str]] = {}      # Name → (Adresse, Port, Schlüssel), zuletzt gezeigt


def nachsehen(name: str) -> dict:
    """Schlüssel holen, mit dem sich der Server gerade meldet – ohne Anmeldung, der eigene Schlüssel kommt dabei nicht zum Einsatz."""
    e = eintrag(name)
    with tempfile.TemporaryDirectory(prefix="aica-ssh-") as d:
        f = Path(d) / "neu"
        r = _starten([*_argumente(e, f, "accept-new", anmelden=False), "exit"], zeit=VERBINDEN + 10)
        try:
            zeile = next(z for z in f.read_text(encoding="utf-8").splitlines() if z.startswith("aica "))
        except (OSError, StopIteration):
            raise SshError(_grund(r.fehler, e) or sprache.t("{0} antwortet nicht. Ist der Server an und im selben Netz?", f"{e['host']}:{e['port']}")) from None
    schluessel = " ".join(zeile.split()[1:3])
    _gesehen[e["name"].lower()] = (e["host"], e["port"], schluessel)
    art = schluessel.split()[0].removeprefix("ssh-").split("-")[0]
    return {"name": e["name"], "fingerprint": fingerabdruck(schluessel), "art": art, "datei": f"/etc/ssh/ssh_host_{art}_key.pub",
            "bekannt": schluessel == e["hostkey"], "vorher": fingerabdruck(e["hostkey"]) if e["hostkey"] else ""}


def bestaetigen(name: str, abdruck: str) -> None:
    """Der Nutzer hat genau diesen Fingerabdruck gesehen und bestätigt."""
    e = eintrag(name)
    host, port, schluessel = _gesehen.get(e["name"].lower(), ("", 0, ""))
    if not schluessel or (host, port) != (e["host"], e["port"]) or fingerabdruck(schluessel) != abdruck:
        raise ValueError(sprache.t("Bitte den Fingerabdruck noch einmal abrufen."))
    _aendern(e["name"], hostkey=schluessel, system="", shell="")


_KENNEN = "uname -s; echo shell=$SHELL"             # läuft in jeder Shell und ändert nichts


def _erkannt(aus: str) -> tuple[str, str]:
    zeilen = [z.strip() for z in aus.splitlines()]
    shell = next((z[6:].rsplit("/", 1)[-1] for z in zeilen if z.startswith("shell=")), "")
    return next((z for z in zeilen if z in UNIX), ""), clean_name(shell)


def kennen(e: dict, stop=None) -> dict:
    """Server, die vor 0.47.1 eingetragen wurden, haben noch keine Shell: einmal nachsehen."""
    if e["system"] not in UNIX or e.get("shell"):
        return e
    r = ausfuehren(e, _KENNEN, 20, stop)
    system, shell = _erkannt(r.aus)
    if r.status or not system:                      # keine brauchbare Antwort: jetzt fragen, beim nächsten Mal wieder nachsehen
        return {**e, "shell": "unknown"}
    neu = {"system": system, "shell": shell or "unknown"}
    _aendern(e["name"], **neu)
    return {**e, **neu}


def test(name: str) -> str:
    """Anmelden und nachsehen, welches System dort läuft: Nur auf Unix gilt die Liste der lesenden Befehle."""
    e = eintrag(name)
    r = ausfuehren(e, _KENNEN, 20)
    if r.status:
        raise SshError(sprache.t("{0} antwortet nicht. Ist der Server an und im selben Netz?", f"{e['host']}:{e['port']}"))
    system, shell = _erkannt(r.aus)
    _aendern(e["name"], system=system, shell=shell)
    if system and shell not in SHELLS:
        return sprache.t("Verbindung klappt ({0}). Dieser Benutzer hat dort eine Shell, für die AICA nicht sicher sagen kann, was ein Befehl tut ({1}). "
                         "Deshalb fragt es vor jedem Befehl.", system, shell or "?")
    if system:
        return sprache.t("Verbindung klappt ({0}).", system)
    return sprache.t("Verbindung klappt. Das System dort ist kein Linux oder macOS, deshalb fragt AICA vor jedem Befehl.")


# ------------------------------------------------------------------------------------------- Ausgabe
# Längen begrenzt: Sonst wächst die Zeit bei „tokentokentoken…“ quadratisch, und eine lange Protokollzeile hielte die App an
_GEHEIM_NAME = r"[\w.-]{0,60}?(?:passwor[dt]|passwd|passphrase|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credentials?)[\w-]{0,60}"
_PAAR = re.compile(rf"(?i)(?<![\w.-])({_GEHEIM_NAME}\\?[\"']?\s*(?:=>|[=:])\s*)(\\?\"(?:[^\"\\\n]|\\[^\"\n])*\\?\"|'[^'\n]*'|[^\s\"',;&}}]+)")
_SCHALTER = re.compile(r"(?i)(\s--?(?:password|passwd|pass|token|secret|api-?key|auth)[= ])(?!-)(\S+)")
_KOPF = re.compile(r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?(?:basic|bearer|token|digest)\s+)[^\s\"']+")
_PRIVAT = re.compile(r"(-----BEGIN [A-Z ]*PRIVATE KEY-----).*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)


def verdecken(text: str) -> str:
    """Zugangsdaten in der Ausgabe eines Servers unkenntlich machen, bevor das Modell sie sieht. Eine Heuristik: Sie erkennt übliche
    Namen und Formen, kein Passwort, das irgendwo allein steht."""
    def paar(m):
        kern = m[2].strip("\\\"'")
        return m[0] if not kern or geheimdateien._NICHTS.fullmatch(kern) else m[1] + geheim.MASKE
    text = _PRIVAT.sub(rf"\1 {geheim.MASKE} \2", protokoll.redact(text))
    text = _KOPF.sub(rf"\1{geheim.MASKE}", text)
    return geheim._FORM.sub(geheim.MASKE, _SCHALTER.sub(rf"\1{geheim.MASKE}", _PAAR.sub(paar, text)))


# ------------------------------------------------------------------------------------------- Kopieren
def ziel_pruefen(ziel: str, dateiname: str) -> str:
    """Vollständiger Zielpfad auf dem Server; ein / am Ende heißt „in diesen Ordner“."""
    z = str(ziel or "").strip()
    if re.match(r"~/", z):
        z = z[2:] or "./"                           # SSH beginnt im eigenen Ordner des Benutzers
    if not z or z == "~":
        z = "./"
    if re.search(r"[\x00-\x1f\x7f]", z) or z.startswith("~"):
        raise SshError("invalid target path")
    if z.endswith("/") or z in (".", ".."):
        z = posixpath.join(z, dateiname)
    return z if z.startswith("/") else "./" + z.removeprefix("./")


def _q(text: str) -> str:
    return "'" + text.replace("'", "'\"'\"'") + "'"


def verweist(e: dict, ziel: str, stop=None) -> str:
    """Ist das Ziel eine Verknüpfung? Dann der Pfad, auf den sie zeigt, sonst „“. Liest nur."""
    q = _q(ziel)
    r = ausfuehren(e, f"if [ -L {q} ]; then echo 'link:'; readlink {q}; fi", 20, stop)
    if r.status or r.code:
        raise SshError(sprache.t("Das Ziel auf dem Server ließ sich nicht prüfen: {0}", verdecken(r.fehler.strip())[:300] or r.status))
    return (r.aus.partition("link:\n")[2].strip("\n")[:500] or "?") if "link:\n" in r.aus else ""


def vorhanden(e: dict, ziel: str, stop=None) -> str:
    """„“: gibt es noch nicht, „ordner“, sonst Größe in Byte. Liest nur."""
    q = _q(ziel)
    r = ausfuehren(e, f"if [ -d {q} ]; then echo ordner; elif [ -f {q} ]; then wc -c < {q}; elif [ -e {q} ]; then echo sonder; else echo neu; fi", 20, stop)
    t = r.aus.strip()
    if r.status or r.code or not re.fullmatch(r"ordner|neu|\d+", t):
        raise SshError(sprache.t("Das Ziel auf dem Server ließ sich nicht prüfen: {0}", verdecken((r.fehler or r.aus).strip())[:300] or r.status))
    return "" if t == "neu" else t


def kopieren(e: dict, quelle: Path, ziel: str, zeit: float = ZEIT_MAX, stop=None, vertraulich: bool = False) -> None:
    """Datei erst vollständig neben das Ziel legen und prüfen, dann übernehmen. Eine vorhandene behält Besitzer und Rechte.
    vertraulich: Eine neue Datei darf auf dem Server nur der angemeldete Benutzer lesen."""
    with tempfile.TemporaryFile() as f:             # fester Stand: Ändert sich die Datei währenddessen, stimmt die Prüfsumme trotzdem
        summe = hashlib.sha256()
        with open(quelle, "rb") as h:
            while stueck := h.read(1 << 20):
                summe.update(stueck)
                f.write(stueck)
        groesse = f.tell()
        f.seek(0)
        z, t, o = _q(ziel), _q(f"{ziel}.aica-{os.urandom(4).hex()}"), _q(posixpath.dirname(ziel) or "/")
        skript = (f"[ -d {o} ] || {{ echo ordner fehlt; exit 3; }}; umask 077; cat > {t} && [ \"$(wc -c < {t} | tr -d ' ')\" = {groesse} ] && "
                  f"{{ ! command -v sha256sum >/dev/null 2>&1 || [ \"$(sha256sum < {t} | cut -c1-64)\" = {summe.hexdigest()} ]; }} && "
                  f"if [ -e {z} ]; then cat {t} > {z} && rm -f {t}; else chmod {600 if vertraulich else 644} {t} && mv {t} {z}; fi || {{ rm -f {t} 2>/dev/null; exit 1; }}")
        r = ausfuehren(e, skript, zeit, stop, eingabe=f)
    if r.status:
        raise SshError(sprache.t("abgebrochen") if r.status == "stopp" else sprache.t("Zeitlimit {0} s überschritten", int(zeit)))
    if r.code == 3 and "ordner fehlt" in r.aus:
        raise SshError(sprache.t("Den Ordner {0} gibt es auf dem Server nicht.", posixpath.dirname(ziel) or "/"))
    if r.code:
        raise SshError(sprache.t("Kopieren fehlgeschlagen: {0}", verdecken(r.fehler.strip())[:300] or f"Exit {r.code}"))


# ------------------------------------------------------------------------------------------- Werkzeuge
TOOLS = ("server_run", "server_copy")


def specs(aendern: bool) -> list[dict]:
    """Werkzeugbeschreibungen, nur wenn ein Server eingetragen und bestätigt ist. aendern False: „Nur lesen“."""
    da = bereit()
    if not da:
        return []
    namen = ", ".join(f"'{e['name']}' ({e['user']}@{e['host']}, {e['system'] or 'unknown system'})" for e in da)
    server = {"type": "string", "description": f"One of: {namen}"}
    pflicht = ["server"] if len(da) > 1 else []

    def fn(name, desc, props, req):
        return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
            "type": "object", "properties": props, "required": req}}}
    out = [fn("server_run", f"Run a command on the user's own server over SSH. Set up: {namen}. This is the only way to reach a server; ssh and scp "
              "in run_command are refused. Plain commands that only read (systemctl status, journalctl -n 100 --no-pager, tail -n, ls, df, ps, "
              "docker ps, also joined with | && ;) run right away. " +
              ("Everything else, also sudo, $variables, $(…) and output into files, asks the user every time, so keep reading and changing in "
               "separate calls, and explain what a change does before you make it. " if aendern else "Only such reading commands are possible in this chat. ") +
              "Every call starts in the home folder. No interactive programs, no `tail -f`.",
              {"server": server, "command": {"type": "string"},
               "timeout": {"type": "integer", "description": f"Seconds, default {ZEIT_LESEN} for reading and {ZEIT_TUN} otherwise"}}, [*pflicht, "command"])]
    if aendern:
        out.append(fn("server_copy", "Copy ONE file from the project to the user's server over SSH. The user is asked every time.",
                      {"server": server, "path": {"type": "string", "description": "File in the project, or the path of a built package from run_command"},
                       "target": {"type": "string", "description": "Path on the server; with / at the end: into this folder"}}, [*pflicht, "path", "target"]))
    return out


def label(name: str, a: dict) -> str:
    wo = f" ({a['server']})" if a.get("server") else ""
    if name == "server_copy":
        return sprache.t("Kopiere {0} auf den Server", a.get("path", "")) + wo
    c = " ".join(str(a.get("command", "")).split())
    return sprache.t("Auf dem Server{0}: ", wo) + (c[:80] + "…" if len(c) > 80 else c)
