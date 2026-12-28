"""Die eine Stelle, über die AI Code Assistant git startet.

Ein Projektordner kann in seinen Git-Einstellungen (.git/config) und Hooks Programme nennen, die git nebenbei startet.
Wer einen heruntergeladenen Ordner nur öffnet, hat dem nie zugestimmt. Darum gilt für jeden Aufruf der App:

A. Was sich ohne Nachteil abschalten lässt, ist immer aus (`_FEST`, Hooks, Netz bei lokalen Befehlen).
B. Was sich nicht abschalten lässt, wird vorher nachgesehen (`pruefen`). Steht so etwas im Projekt, bleiben die
   Git-Funktionen aus, bis der Nutzer dem Ordner vertraut. Einstellungen, die der Nutzer global gemacht hat, zählen nicht.
C. Hooks laufen nur bei Commit und Hochladen, die der Nutzer auslöst, und erst nach einmaliger Zustimmung.
D. Der GitHub-Schlüssel geht nur an Netzbefehle zu GitHub, nie an Hooks, Filter oder andere Programme.

Zustimmungen stehen als Prüfsumme im Datenordner, nie im Projekt. Ändert sich ein Eintrag, wird neu gefragt."""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import re
import shlex
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

from . import programmpfad, sprache
from .config import data_dir, ersetzen

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_CONFIG = 2_000_000
_LOCK = threading.RLock()

# A: gilt bei jedem Aufruf
_FEST = {"core.fsmonitor": "false", "core.askPass": "", "core.alternateRefsCommand": "", "log.showSignature": "false",
         "safe.bareRepository": "explicit", "submodule.recurse": "false", "fetch.recurseSubmodules": "false",
         "push.recurseSubmodules": "no",
         # sonst startet git für Unterprojekte ein zweites git, für das --no-ext-diff nicht gilt
         "diff.submodule": "short", "status.submoduleSummary": "false"}
_NETZ = {"fetch", "push", "clone", "ls-remote", "lfs", "pull"}
_LESEN = {"status", "diff", "log", "show", "ls-files", "rev-parse", "rev-list", "for-each-ref", "cat-file", "merge-base",
          "symbolic-ref", "check-ignore"}
# holen in Teil-Klonen (--filter) fehlende Dateien nach
_NACHLADEN = {"switch", "checkout", "merge", "reset", "restore", "worktree", "diff"}
_OHNE_PROJEKT = {"init", "clone", "ls-remote", "version", "--version"}
PROTOKOLLE = "https:http:ssh:file"
# Umgebung, die git auf ein anderes Repository umlenkt (z. B. wenn die App aus einem Hook heraus gestartet wurde)
_UMLENKUNG = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG")

# B: startet Programme oder lenkt Verbindungen um und lässt sich nicht folgenlos abschalten
_STARTET = re.compile(r"""^(?:include(?:if\..*)?\.path|core\.(?:sshcommand|gitproxy)|filter\..*\.(?:clean|smudge|process)
    |gpg(?:\..*)?\.(?:program|defaultkeycommand)|credential(?:\..*)?\.helper|remote\..*\.(?:uploadpack|receivepack|vcs|proxy)
    |protocol\..*|hook\..*|gc\.recentobjectshook|alias\.lfs(?:\..*)?
    |lfs\.(?:.*\.)?(?:standalonetransferagent|customtransfer\..*|extension\..*))$""", re.X | re.S)
_HTTP_OK = re.compile(r"\.(?:postbuffer|lowspeedlimit|lowspeedtime|version|maxrequests|minsessions|sslversion|emptyauth|"
                      r"useragent)$")
_LFS_FILTER = re.compile(r"git[- ]lfs (?:clean|smudge(?: --skip)?|filter-process(?: --skip)?)(?: (?:-- )?\"?%f\"?)?")
# nur für Befehle, die das Modell selbst eintippt: Die App schaltet das mit --no-ext-diff und --no-textconv ab
_STARTET_BEFEHL = re.compile(r"^(?:diff\.external|diff\..*\.(?:command|textconv)|merge\..*\.driver|trailer\..*\.(?:command|cmd))$", re.S)
_UNC = re.compile(r"[\\/]{2}")
_EINBINDEN = re.compile(r"include(?:if\..*)?\.path", re.S)

GESPERRT = ("Git ist für diesen Ordner ausgeschaltet, weil seine Git-Einstellungen Programme starten oder Verbindungen "
            "umlenken können ({namen}). Im Hinweis über dem Chat kannst du dem Ordner vertrauen.")
KEIN_PROJEKT = "Hier gibt es kein Git-Projekt (kein Ordner .git)."


class Ergebnis(subprocess.CompletedProcess):
    """Wie CompletedProcess; gesperrt: Die App hat git gar nicht erst gestartet, stderr sagt auf Deutsch warum."""
    gesperrt = False


# ---------------------------------------------------------------- Programm finden
def finden(name: str, projekt=None) -> str | None:
    """Voller Pfad eines Programms, nie aus dem Projekt. Einzige Stelle der App, an der git, git-lfs und Co. gesucht werden."""
    return programmpfad.finde(name, projekt)


def verfuegbar() -> bool:
    return finden("git") is not None


# ---------------------------------------------------------------- B: Einstellungen des Projekts ansehen
@functools.lru_cache(maxsize=256)
def _zerlegen(daten: bytes) -> tuple[tuple[str, str], ...]:
    """Einträge einer Git-Einstellungsdatei. git bekommt nur den Inhalt, läuft außerhalb des Projekts und folgt keinem include."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(leer().parent)
    r = subprocess.run([finden("git") or "git", "config", "--file", "-", "--no-includes", "--list", "-z"], input=daten,
                       cwd=str(leer()), env=env, capture_output=True, timeout=20, creationflags=NO_WINDOW)
    if r.returncode:
        raise ValueError("git config: unlesbar")
    out = []
    for z in r.stdout.decode("utf-8", "replace").split("\0"):
        if z:
            k, _, v = z.partition("\n")
            out.append((k.lower(), v))
    return tuple(out)


def _eintraege(datei: Path) -> tuple[tuple[str, str], ...]:
    with open(datei, "rb") as f:
        daten = f.read(MAX_CONFIG + 1)
    if len(daten) > MAX_CONFIG:
        raise ValueError(sprache.t("zu groß"))
    return _zerlegen(daten)


def _verweis(daten: bytes) -> str | None:
    """Ziel aus einer Verweisdatei (.git, commondir), genau wie git es liest: nur Zeilenenden am Schluss fallen weg.
    None: Netzwerkpfad oder ungewöhnliche Zeichen. Dort könnte git einen anderen Ordner meinen als die App."""
    daten = daten.rstrip(b"\r\n")
    try:
        t = daten.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not t or len(daten) > 8000 or t != t.strip() or not t.isprintable() or _UNC.match(t.removeprefix("\\\\?\\")):
        return None
    return None if os.name == "nt" and any(x != x.rstrip(". ") for x in re.split(r"[\\/]", t) if x not in (".", "..")) else t


def _git_dateien(ordner: Path) -> Path | None | str:
    """Git-Ordner zu `ordner/.git` (Ordner oder Verweisdatei); None = keiner, "netz" = Netzwerkpfad oder unklarer Verweis."""
    g = ordner / ".git"
    try:
        if g.is_symlink() and _UNC.match(os.readlink(g).removeprefix("\\\\?\\")):
            return "netz"
        if g.is_dir():
            return g
        if not g.is_file():
            return None
        with open(g, "rb") as f:
            daten = f.read(8300)
        if not daten.startswith(b"gitdir:"):
            return None                                    # git bricht hier ab
        t = _verweis(daten[8:]) if daten.startswith(b"gitdir: ") else None
        return "netz" if t is None else (ordner / t).resolve()
    except OSError:
        return None


def _gemeinsam(g: Path) -> Path | None:
    """Bei weiteren Arbeitsordnern (git worktree) liegen die Einstellungen im Hauptordner; None = Netzwerkpfad."""
    try:
        t = _verweis((g / "commondir").read_bytes())
    except FileNotFoundError:
        return g
    except OSError:
        return None
    return None if t is None else (g / t).resolve()


def _gueltig(g: Path) -> bool:
    return (g / "HEAD").exists() and ((g / "objects").is_dir() or (g / "commondir").is_file())


def ist_speicher(d: Path) -> bool:
    """Ist der Ordner selbst ein Git-Speicher (ohne .git darin)?"""
    return _git_dateien(Path(d)) is None and _gueltig(Path(d))


def git_orte(root: Path, speicher: bool = False) -> list[tuple[Path, Path | str]]:
    """Alle .git, die git von hier aus benutzen könnte: aufwärts bis zum ersten, das vollständig aussieht.
    speicher: auch Ordner, die selbst ein Git-Speicher sind. Die Aufrufe der App lehnen sie ab (safe.bareRepository)."""
    out = []
    start = Path(root).resolve()
    for d in (start, *start.parents):
        g = _git_dateien(d)
        if speicher and (g is None or g != "netz" and not _gueltig(g)) and _gueltig(d):
            out += [(d, g)] if g else []
            g = d
        if g is None:
            continue
        out.append((d, g))
        if g == "netz" or _gueltig(g):
            break
    return out


def _bedenklich(k: str, v: str, d: Path, g: Path) -> bool:
    if k.startswith("filter.lfs.") and _LFS_FILTER.fullmatch(v.strip()):
        return False
    if k == "protocol.version" or (k.startswith("http.") and k.endswith(".sslverify") and v.lower() == "true"):
        return False
    if _UNC.match(v) and not k.startswith(("remote.", "url.")):
        return True                                        # Netzwerkpfad: Windows meldete sich dort von selbst an
    if k == "core.worktree":
        return (g / v).resolve() != d.resolve()
    if k.startswith("submodule.") and k.endswith(".update"):
        return v.startswith("!")
    return bool(_STARTET.match(k)) or (k.startswith("http.") and not _HTTP_OK.search(k))


def _eingebunden(datei: Path, v: str, stand: list, tiefe: int = 0) -> list[tuple[str, str]]:
    """Einträge einer mit include eingebundenen Datei (auch verschachtelt). stand: ihr Inhalt zählt zur Prüfsumme, denn sie
    kann im Projekt liegen und sich ändern, ohne dass sich .git/config ändert."""
    if _UNC.match(v) or v.startswith("%(") or not v:
        return []
    ziel = Path(os.path.expanduser(v)) if v.startswith("~") else datei.parent / v
    try:
        with open(ziel, "rb") as f:
            daten = f.read(MAX_CONFIG + 1)
    except OSError:
        stand.append([str(ziel), ""])                      # entsteht sie später, wird neu gefragt
        return []
    stand.append([str(ziel), hashlib.sha256(daten).hexdigest()])
    if tiefe > 10 or len(stand) > 50 or len(daten) > MAX_CONFIG:
        raise ValueError(sprache.t("zu viele oder zu große eingebundene Dateien"))
    out = []
    for k, w in _zerlegen(daten):
        out.append((k, w))
        if _EINBINDEN.match(k):
            out += _eingebunden(ziel, w, stand, tiefe + 1)
    return out


def _ansehen(d: Path, g: Path | str, gemeinsam: Path | None) -> dict | None:
    """Ein Git-Ordner → {ordner, eintraege, befehl, hash} oder None, wenn nichts auffällt."""
    funde: list[tuple[str, str]] = []
    befehl: list[tuple[str, str]] = []
    stand: list = []
    if g == "netz" or gemeinsam is None:
        funde.append(("gitdir", "Netzwerkpfad oder unklarer Verweis"))
        gemeinsam = d
    else:
        for f in dict.fromkeys((gemeinsam / "config", gemeinsam / "config.worktree", g / "config.worktree")):
            if not f.is_file():
                continue
            try:
                alle = list(_eintraege(f))
                alle += [e for k, v in alle if _EINBINDEN.fullmatch(k) for e in _eingebunden(f, v, stand)]
            except (OSError, ValueError, subprocess.SubprocessError):
                funde.append((f.name, sprache.t("nicht lesbar")))
                continue
            for k, v in alle:
                if _bedenklich(k, v, d, g):
                    funde.append((k, v))
                elif _STARTET_BEFEHL.match(k) and v.strip() not in ("", "true", ":") or k.startswith("alias.") and v.lstrip().startswith("!"):
                    befehl.append((k, v))
        for n in ("alternates", "http-alternates"):
            try:
                text = (gemeinsam / "objects" / "info" / n).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            funde += [("objects/info/" + n, z) for z in text.splitlines() if _UNC.match(z.strip('" '))]
    if not funde and not befehl:
        return None
    h = hashlib.sha256(json.dumps([os.path.normcase(str(gemeinsam)), sorted(funde), sorted(befehl),
                                   *([stand] if stand else [])]).encode()).hexdigest()
    return {"ordner": d, "eintraege": funde, "befehl": befehl, "hash": h}


def pruefen(root: Path, befehl: bool = False) -> list[dict]:
    """Einträge, über die git Programme starten oder Verbindungen umlenken könnte (leer = unbedenklich).
    befehl: strenger, für git-Befehle, die nicht von der App selbst stammen."""
    if not verfuegbar():
        return []
    out = []
    for d, g in git_orte(root, speicher=befehl):
        e = _ansehen(d, g, None if g == "netz" else _gemeinsam(g))
        if e and (e["eintraege"] or befehl):
            out.append(e)
    return out


# ---------------------------------------------------------------- Zustimmungen (im Datenordner)
def _datei() -> Path:
    return data_dir() / "git-vertrauen.json"


def _lesen() -> dict:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _merken(h: str, antwort: str) -> None:
    with _LOCK:
        d = _lesen()
        d.pop(h, None)
        d[h] = antwort
        f = _datei()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".neu")
        tmp.write_text(json.dumps(dict(list(d.items())[-1000:]), indent=1), encoding="utf-8")
        ersetzen(tmp, f)


def gesperrt(root: Path, befehl: bool = False) -> list[dict]:
    """Wie pruefen, ohne das, dem der Nutzer schon zugestimmt hat."""
    funde = pruefen(root, befehl)
    if not funde:
        return []
    d = _lesen()
    return [e for e in funde if d.get(e["hash"]) != "ja"]


ZEIGEN = 200_000          # mehr Zeichen zeigt keine Karte; dann lässt sich auch nicht zustimmen


def _wert(k: str, v: str) -> str:
    """Der ganze Wert, nur ohne Zugangsdaten."""
    return "…" if "extraheader" in k else re.sub(r"//[^/@\s]+@", "//…@", v)


def zeilen(funde: list[dict]) -> tuple[list[tuple[str, str, str]], int]:
    """→ (alle Einträge als (Name, Wert, Unterordner), wie viele nicht auf die Karte passen). Ist die zweite Zahl nicht 0,
    darf die App nicht um Vertrauen bitten: Der Nutzer sähe nicht, wozu er zustimmt."""
    alle = [(k, _wert(k, v), e.get("unter", "")) for e in funde for k, v in [*e["eintraege"], *e["befehl"]]]
    out, platz = [], ZEIGEN
    for x in alle:
        platz -= len(x[0]) + len(x[1]) + 20
        if platz < 0:
            break
        out.append(x)
    return out, len(alle) - len(out)


def _verdaechtige_unterprojekte(root: Path) -> list[tuple[str, dict]]:
    return [(rel, e) for rel, liste in schlechte_unterprojekte(root) for e in liste]


def karte(root: Path) -> dict | None:
    """Was die Oberfläche zeigt: Einträge, Prüfsumme und ob der Nutzer schon „Ohne Git arbeiten“ gewählt hat."""
    root = Path(root)
    funde, unter = gesperrt(root), False
    if not funde and verfuegbar() and git_orte(root):
        funde, unter = [{**e, "unter": rel} for rel, e in _verdaechtige_unterprojekte(root)], True
    if not funde:
        return None
    d = _lesen()
    liste, fehlt = zeilen(funde)
    return {"hash": hashlib.sha256("".join(e["hash"] for e in funde).encode()).hexdigest(),
            "eintraege": [{"name": k, "wert": v, "ort": ort} for k, v, ort in liste], "fehlt": fehlt,
            "unterordner": unter, "ohne": all(d.get(e["hash"]) == "ohne" for e in funde)}


def antworten(root: Path, h: str, antwort: str) -> None:
    """Antwort auf die Karte. h: Prüfsumme des Gezeigten; hat sich inzwischen etwas geändert, gilt die Antwort nicht."""
    if antwort not in ("ja", "ohne"):
        raise ValueError(sprache.t("Diese Antwort gibt es nicht."))
    k = karte(root)
    if not k or k["hash"] != h:
        raise ValueError(sprache.t("Die Git-Einstellungen haben sich inzwischen geändert. Bitte noch einmal ansehen."))
    if antwort == "ja" and k["fehlt"]:
        raise ValueError(sprache.t("Es sind zu viele Einträge, um sie alle anzuzeigen. Git bleibt für diesen Ordner aus."))
    for e in gesperrt(root) or [e for _rel, e in _verdaechtige_unterprojekte(root)]:
        _merken(e["hash"], antwort)


def vertrauen(funde: list[dict]) -> None:
    for e in funde:
        _merken(e["hash"], "ja")


def namen(funde: list[dict]) -> str:
    """Nur die Namen der Einträge. Die Werte stammen aus dem Projekt und gehören nicht in Meldungen ans Modell."""
    alle = list(dict.fromkeys(k if len(k) < 80 else k[:80] + "…" for e in funde for k, _ in [*e["eintraege"], *e["befehl"]]))
    return ", ".join(alle[:5]) + (sprache.t(" und {0} weitere", len(alle) - 5) if len(alle) > 5 else "")


# ---------------------------------------------------------------- A: der Aufruf selbst
def leer() -> Path:
    """Eigener, leerer Ordner als Ersatz für die Hooks des Projekts. Git LFS legt dort gern eigene ab: jedes Mal leeren."""
    p = data_dir() / "keine-hooks"
    p.mkdir(parents=True, exist_ok=True)
    for f in p.iterdir():
        try:
            f.unlink()
        except OSError:
            pass
    return p.resolve()


def unterbefehl(args: list[str]) -> int:
    """Stelle des Unterbefehls hinter den Schaltern -c/-C/--…"""
    i = 0
    while i < len(args) and args[i].startswith("-") and args[i] != "--version":
        i += 2 if args[i] in ("-c", "-C") else 1
    return i


def _config_env(env: dict, paare: list[tuple[str, str]]) -> None:
    try:
        n = int(env.get("GIT_CONFIG_COUNT") or 0)
    except ValueError:
        n = 0
    for k, v in paare:
        env[f"GIT_CONFIG_KEY_{n}"], env[f"GIT_CONFIG_VALUE_{n}"] = k, v
        n += 1
    env["GIT_CONFIG_COUNT"] = str(n)


def _abgelehnt(cmd: list[str], grund: str, text: bool) -> Ergebnis:
    r = Ergebnis(cmd, 128, "" if text else b"", grund if text else grund.encode("utf-8"))
    r.gesperrt = True
    return r


def run(args: list[str], cwd, *, timeout: float = 60, input=None, text: bool = False,  # noqa: A002 – wie subprocess.run
        umgebung: dict | None = None, hooks: bool = False, anmeldung: list[tuple[str, str]] | None = None,
        protokolle: str = PROTOKOLLE, speicher: Path | None = None, vertraut: bool = False) -> Ergebnis:
    """git mit diesen Argumenten starten (ohne „git“ davor, nie über eine Shell).

    hooks: Hooks des Projekts dürfen laufen (nur, wenn `haken_stand` „ja“ sagt). anmeldung: siehe `anmelden`.
    speicher: eigener Git-Speicher der App für den Ordner cwd (Sicherungspunkte); die Einstellungen des Projekts zählen
    dann nicht. vertraut: Prüfung B auslassen (nur für den Programmordner der App selbst)."""
    args, cwd = [str(a) for a in args], Path(cwd)
    programm = finden("git", cwd)
    if not programm:
        raise FileNotFoundError("git")
    i = unterbefehl(args)
    sub = args[i] if i < len(args) else ""
    decke = None
    if sub in _OHNE_PROJEKT:
        if sub != "init":
            decke = leer().parent
            if sub != "clone" or os.path.isabs(args[-1]):
                cwd = leer()                               # Einstellungen eines umgebenden Projekts zählen nicht
    elif speicher is None:
        orte = git_orte(cwd)
        if not orte:
            return _abgelehnt([programm, *args], sprache.t(KEIN_PROJEKT), text)
        if not vertraut and (funde := gesperrt(cwd)):
            return _abgelehnt([programm, *args], sprache.t(GESPERRT).format(namen=namen(funde)), text)
        decke = orte[-1][0].parent

    env = {k: v for k, v in os.environ.items() if k.upper() not in _UMLENKUNG}
    env.update(umgebung or {})
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        env.pop(k, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    if decke:
        env["GIT_CEILING_DIRECTORIES"] = str(decke)
    if speicher is not None:
        env.update(GIT_DIR=str(speicher), GIT_WORK_TREE=str(cwd.resolve()))
    if sub in _LESEN:
        env["GIT_OPTIONAL_LOCKS"] = "0"
    fest = dict(_FEST)
    if hooks:
        fest.pop("safe.bareRepository")                    # Tests im Hook dürfen eigene Repositories benutzen
    else:
        fest["core.hooksPath"] = leer().as_posix()
        if sub not in _NACHLADEN:
            env["GIT_NO_LAZY_FETCH"] = "1"
        env["GIT_ALLOW_PROTOCOL"] = protokolle if sub in _NETZ | _NACHLADEN else "keins"
    if anmeldung:
        fest.update({"gc.auto": "0", "maintenance.auto": "false"})      # Aufräumen erbt sonst den Schlüssel
        _config_env(env, anmeldung)
    zusatz = ["--no-ext-diff", "--no-textconv"] if sub in ("diff", "log", "show") else []
    if sub in ("diff", "status"):
        zusatz.append("--ignore-submodules=dirty")
    if sub == "add" and (aus := [rel for rel, _ in schlechte_unterprojekte(cwd, speicher, umgebung=umgebung)]):
        if "--pathspec-from-file=-" in args and input is not None:
            weg = tuple(p + r for r in aus for p in ("", ":(literal)"))
            input = b"\0".join(z for z in input.split(b"\0") if z.decode("utf-8", "replace").rstrip("/") not in weg)
            if not input:
                return Ergebnis([programm, *args], 0, "" if text else b"", "" if text else b"")
        else:
            args += ([] if "--" in args else ["--", "."]) + [":(exclude,literal)" + r for r in aus]
    cmd = [programm, *(x for k, v in fest.items() for x in ("-c", f"{k}={v}")), *args[:i + 1], *zusatz, *args[i + 1:]]
    kw = {"text": True, "encoding": "utf-8", "errors": "replace"} if text else {}
    r = subprocess.run(cmd, cwd=str(cwd), env=env, input=input, capture_output=True, timeout=timeout,
                       creationflags=NO_WINDOW, **kw)
    return Ergebnis(r.args, r.returncode, r.stdout, r.stderr)


def schlechte_unterprojekte(root: Path, speicher: Path | None = None, tiefe: int = 0,
                            umgebung: dict | None = None, befehl: bool = False) -> list[tuple[str, list[dict]]]:
    """Vorgemerkte Unterordner mit eigenem Git-Projekt, in denen „git add“ Programme starten würde → (Pfad, Funde)."""
    if speicher is None and gesperrt(root):
        return []
    r = run(["ls-files", "-s", "-z"], root, speicher=speicher, umgebung=umgebung)       # umgebung: anderer Index
    if r.returncode:
        return []
    out = []
    for z in r.stdout.split(b"\0"):
        if not z.startswith(b"160000 "):
            continue
        rel = z.split(b"\t", 1)[1].decode("utf-8", "replace")
        d = Path(root) / rel
        g = _git_dateien(d)
        if g is None:
            continue
        funde = gesperrt(d, befehl)
        if not funde and tiefe < 8:
            funde = [e for _r, liste in schlechte_unterprojekte(d, tiefe=tiefe + 1, befehl=befehl) for e in liste]
        if funde:
            out.append((rel, funde))
    return out


# ---------------------------------------------------------------- C: Hooks
COMMIT_HOOKS = {"pre-commit", "prepare-commit-msg", "commit-msg", "post-commit"}
PUSH_HOOKS = {"pre-push"}
_HOOKS = COMMIT_HOOKS | PUSH_HOOKS | {
    "applypatch-msg", "pre-applypatch", "post-applypatch", "pre-merge-commit", "pre-rebase", "post-checkout", "post-merge",
    "post-rewrite", "reference-transaction", "post-index-change", "pre-auto-gc", "push-to-checkout"}
# welche Hooks ein getippter git-Befehl auslösen kann (reference-transaction gilt überall)
_AUSLOESER = {"commit": COMMIT_HOOKS, "push": PUSH_HOOKS, "switch": {"post-checkout"}, "checkout": {"post-checkout"},
              "worktree": {"post-checkout"}, "merge": COMMIT_HOOKS | {"pre-merge-commit", "post-merge"},
              "pull": COMMIT_HOOKS | {"pre-merge-commit", "post-merge", "pre-rebase", "post-rewrite", "post-checkout"},
              "rebase": COMMIT_HOOKS | {"pre-rebase", "post-rewrite", "post-checkout"},
              "am": COMMIT_HOOKS | {"applypatch-msg", "pre-applypatch", "post-applypatch"},
              "cherry-pick": COMMIT_HOOKS, "revert": COMMIT_HOOKS}
# Nur der Wortlaut, den Git LFS selbst anlegt. In den Meldungstexten ist nichts erlaubt, was die Shell auswerten würde
_LFS_ZEILE = re.compile(r"""(?!\#!)\#.*|[ \t]*|git\ lfs\ (?:pre-push|post-checkout|post-commit|post-merge)\ "\$@"
    |command\ -v\ git-lfs\ >/dev/null\ 2>&1\ \|\|\ \{\ (?:echo|printf)\ >&2(?:\ "(?:[^"$`\\]|\\n)*")+;\ exit\ 2;\ ?\}""", re.X)
_SHEBANG = re.compile(r"#! ?/(?:usr/)?bin/(?:env )?(?:ba|da)?sh(?: -e)?[ \t]*")
_haken_nein: set[str] = set()                              # bis zum Neustart ohne Hooks


def _shellzeilen(text: str) -> list[str]:
    """Zeilen, wie die Shell sie sieht. str.splitlines() trennt auch an Zeichen, die für sie mitten in der Zeile stehen."""
    return [z.removesuffix("\r") for z in text.split("\n")]


def _lfs_haken(text: str) -> bool:
    erste, *rest = _shellzeilen(text)
    return "git lfs " in text and bool(_SHEBANG.fullmatch(erste)) and all(_LFS_ZEILE.fullmatch(z) for z in rest)


def _sichtbar(text: str) -> str:
    """Steuerzeichen und unsichtbare Zeichen ausschreiben: Die Karte muss alles zeigen, was laufen würde."""
    return "".join(c if c.isprintable() or c in "\n\t" else f"\\x{ord(c):02x}" for c in "\n".join(_shellzeilen(text)))


def haken(root: Path) -> dict | None:
    """Aktive Hooks des Projekts → {ordner, namen, zeilen, hash, lfs, eigene}. Die von Git LFS zählen nicht, sie sind immer
    gleich. eigene: Der Ordner liegt außerhalb und steht in den globalen Einstellungen des Nutzers."""
    orte = git_orte(root)
    if not orte or orte[-1][1] == "netz" or gesperrt(root):
        return None
    d, g = orte[-1]
    gem = _gemeinsam(g)
    r = run(["config", "--type=path", "--get", "core.hooksPath"], d, text=True, hooks=True)
    wert = r.stdout.strip() if r.returncode == 0 else ""
    ordner = Path(os.path.abspath(d / wert)) if wert else gem / "hooks"
    try:
        projekt = {v for f in (gem / "config", g / "config.worktree") if f.is_file() for k, v in _eintraege(f)
                   if k == "core.hookspath"}
    except (OSError, ValueError):
        projekt = {wert}
    dateien, lfs = [], False
    try:
        kandidaten = sorted(p for p in ordner.iterdir() if p.name in _HOOKS and p.is_file()
                            and (os.name == "nt" or os.access(p, os.X_OK)))
    except OSError:
        return None
    for p in kandidaten:
        inhalt = p.read_bytes()
        if _lfs_haken(inhalt.decode("utf-8", "replace")):
            lfs = True
        else:
            dateien.append((p, inhalt))
    if ordner.name == "_":                                 # husky: Die eigentlichen Befehle stehen eine Ebene höher
        echte = [ordner.parent / p.name for p, _ in dateien]
        dateien = [(p, p.read_bytes()) for p in (*echte, ordner / "h", ordner / "husky.sh") if p.is_file()] + dateien
    if not dateien and not lfs:
        return None
    h = hashlib.sha256(os.path.normcase(str(ordner)).encode())
    zeigen: list[str] = []
    aktiv = {p.name for p, _ in dateien} & _HOOKS
    for p, b in dateien:
        h.update(b"\0" + str(p).encode("utf-8", "replace") + b"\0" + hashlib.sha256(b).digest())
        if p.name in _HOOKS:
            text = _sichtbar(b.decode("utf-8", "replace")).strip(" \t\n")
            alle = [z.strip(" \t") for z in text.split("\n") if z.strip(" \t")]
            wirksam = [z for z in alle if not z.startswith("#")]
            # Nur Kommentare davor weglassen: Danach könnten sie zu einer fortgesetzten Zeile oder einem Text gehören
            einfach = len(wirksam) <= 1 and wirksam == alle[len(alle) - len(wirksam):] and (
                not text.startswith("#!") or _SHEBANG.fullmatch(alle[0]))
            if not (einfach and wirksam and re.fullmatch(r'\. "\$\(dirname (?:-- )?"\$0"\)/h"', wirksam[0])):  # Verweis von husky
                zeigen.append(f"{p.name}: {''.join(wirksam)}" if einfach else f"{p.name}:\n{text}")
        else:
            zeigen.append(f"{p.name}:\n" + _sichtbar(b.decode("utf-8", "replace")).strip(" \t\n"))
    try:
        ordner.resolve().relative_to(d.resolve())
        innen = True
    except ValueError:
        innen = gem in ordner.resolve().parents
    try:
        anzeige = ordner.relative_to(d).as_posix()
    except ValueError:
        anzeige = str(ordner)
    return {"ordner": ordner, "anzeige": anzeige, "namen": aktiv, "zeilen": zeigen,
            "hash": h.hexdigest(), "lfs": lfs, "eigene": not innen and wert not in projekt}


def haken_stand(root: Path, welche: set[str] | None = None) -> tuple[str, dict | None]:
    """Dürfen die Hooks laufen? → („keine“ | „lfs“ | „ja“ | „nein“ | „offen“, Angaben für die Rückfrage)."""
    h = haken(root)
    if not h or not (h["namen"] & ((_HOOKS if welche is None else welche) | {"reference-transaction", "post-index-change"})):
        return ("lfs" if h and h["lfs"] else "keine"), h
    if h["eigene"] or _lesen().get(h["hash"]) == "ja":
        return "ja", h
    zu_lang = sum(map(len, h["zeilen"])) > ZEIGEN           # nicht ganz anzuzeigen: dann laufen sie nicht mit
    return ("nein" if zu_lang or h["hash"] in _haken_nein else "offen"), h


def haken_antwort(h: dict, ja: bool) -> None:
    """„Ja“ gilt, bis sich eine der Dateien ändert; „nein“ bis zum Neustart (danach wird wieder gefragt)."""
    if ja:
        _haken_nein.discard(h["hash"])
        _merken(h["hash"], "ja")
    else:
        _haken_nein.add(h["hash"])


def ziel_hooks(root: Path, urls: list[str]) -> list[str]:
    """Hochladen in einen Ordner auf diesem Rechner startet dessen Hooks. → Namen, falls das Ziel im Projekt selbst liegt
    (also mitgeliefert sein kann); fremde Ablagen des Nutzers haben ihre Hooks zu Recht."""
    out, root = [], Path(root).resolve()
    for u in urls:
        if re.match(r"[a-z][a-z0-9+.-]+://", u, re.I) and not u.lower().startswith("file://"):
            continue
        if re.match(r"[^/\\]{2,}:", u) and not u.lower().startswith("file://"):
            continue                                       # rechner:pfad (ssh)
        p = Path(urllib.parse.unquote(re.sub(r"^file://", "", u, flags=re.I)))
        z = (root / p).resolve()
        if z != root and root not in z.parents:
            continue
        g = _git_dateien(z)
        for o in ([g] if isinstance(g, Path) else []) + [z]:
            if (o / "hooks").is_dir():
                out += [f.name for f in (o / "hooks").iterdir() if f.is_file() and not f.name.endswith(".sample")]
            if (o / "config").is_file() and _ansehen(z, o, o):
                out.append("config")
    return out


# ---------------------------------------------------------------- D: Anmeldung bei GitHub
def anmelden(token: str, web: str = "https://github.com") -> list[tuple[str, str]]:
    """Git-Einstellung mit dem Schlüssel. git schickt sie nur an diese Adresse."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return [(f"http.{web.rstrip('/')}/.extraheader", f"AUTHORIZATION: basic {basic}")]


def bei_github(url: str, web: str = "https://github.com") -> bool:
    try:
        a, b = urllib.parse.urlsplit(url.strip()), urllib.parse.urlsplit(web)
        return bool(a.hostname) and (a.scheme.lower(), a.hostname, a.port) == (b.scheme, b.hostname, b.port)
    except ValueError:
        return False


def verbindung_eigen(root: Path, alle: bool = False) -> list[dict]:
    """Eigene Verbindungs-Einstellungen des Projekts, bei denen der Schlüssel nicht mitgeht – auch wenn der Nutzer dem Ordner
    vertraut. Filter und Signaturen stören nur, wenn sie im selben Aufruf laufen (alle=True)."""
    harmlos = re.compile(r"^(?:filter\..*|gpg\..*|core\.(?:worktree|sshcommand))$", re.S)
    return [e for e in pruefen(root, befehl=alle)
            if alle or any(not harmlos.match(k) for k, _ in e["eintraege"])]


def _config(root: Path, name: str) -> str:
    r = run(["config", "--get", name], root, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def fern(root: Path, branch: str = "", hochladen: bool = False) -> str:
    """Name des Remotes, das git ohne weitere Angaben benutzt."""
    if hochladen and (r := (_config(root, f"branch.{branch}.pushRemote") if branch else "") or _config(root, "remote.pushDefault")):
        return r
    return (_config(root, f"branch.{branch}.remote") if branch else "") or "origin"


def adressen(root: Path, remote: str, hochladen: bool = False) -> list[str]:
    """Echte Adressen eines Remotes, so wie git sie benutzt (mit pushurl, insteadOf …)."""
    r = run(["remote", "get-url", *(["--push"] if hochladen else []), "--all", remote], root, text=True)
    return [z.strip() for z in r.stdout.splitlines() if z.strip()] if r.returncode == 0 else [remote]


def ohne_zugang(url: str) -> str:
    return re.sub(r"^([a-z][a-z0-9+.-]*://)[^/@]+@", r"\1", url or "", flags=re.I)


def push_anzeige(root: Path, branch: str = "", remote: str = "") -> dict:
    """Wohin ein Hochladen wirklich geht → {ziele, abruf, anders}; anders: nicht dieselbe Adresse wie beim Abrufen."""
    remote = remote or fern(root, branch, hochladen=True)
    ziele = [ohne_zugang(u) for u in adressen(root, remote, hochladen=True)]
    abruf = [ohne_zugang(u) for u in adressen(root, "origin")]

    def gleich(u: str) -> str:
        u = re.sub(r"^(?:[a-z][a-z0-9+.-]*://)?(?:[^/@]+@)?", "", u, flags=re.I).replace("\\", "/")
        return re.sub(r"(?:\.git)?/*$", "", u).replace(":", "/").lower()
    return {"ziele": ziele, "abruf": abruf[0] if abruf else "",
            "anders": {gleich(u) for u in ziele} != {gleich(u) for u in abruf[:1]}}


def lfs_benutzt(root: Path) -> bool:
    orte = git_orte(root)
    g = orte[-1][1] if orte else "netz"
    gem = _gemeinsam(g) if g != "netz" else None
    return bool(gem and (gem / "lfs").is_dir())


def vor_push(root: Path, remote: str, url: str, refs: list[str], anmeldung=None, haken_an: bool = False,
             alles: bool = False) -> tuple[bool, str]:
    """Was der Hook „pre-push“ sonst erledigt, aber getrennt: zuerst der Hook des Projekts ohne Schlüssel, dann lädt
    Git LFS die großen Dateien mit Schlüssel hoch. → (darf hochladen, Ausgabe)"""
    stand, h = haken_stand(root, PUSH_HOOKS)
    d = git_orte(root)[-1][0]
    if haken_an and stand == "ja" and "pre-push" in h["namen"]:
        zeilen = []
        for ref in refs:
            voll = run(["rev-parse", "--symbolic-full-name", ref], root, text=True).stdout.strip() or ref
            sha = run(["rev-parse", "--verify", "-q", ref], root, text=True).stdout.strip()
            alt = run(["rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{ref}"], root, text=True).stdout.strip()
            if sha:
                zeilen.append(f"{voll} {sha} {voll} {alt or '0' * len(sha)}\n")
        # git startet den Hook über seine eigene Shell (unter Windows gibt es sonst keine)
        r = run(["-c", 'alias.aica-hook=!f() { "$@"; }; f', "aica-hook", (h["ordner"] / "pre-push").as_posix(), remote,
                 ohne_zugang(url)], d, text=True, input="".join(zeilen), hooks=True, timeout=1800)
        if r.returncode:
            return False, sprache.t("Der Hook „pre-push“ dieses Projekts hat das Hochladen abgelehnt: ") + (r.stdout + r.stderr).strip()[-1500:]
    if (h and h["lfs"]) or lfs_benutzt(root):
        if not finden("git-lfs"):
            return False, (sprache.t("Dieses Projekt benutzt Git LFS für große Dateien, das Programm „git-lfs“ fehlt aber. "
                           "Bitte installieren: https://git-lfs.com"))
        r = run(["lfs", "push", *(["--all"] if alles else []), remote, *([] if alles else refs)], root, text=True,
                anmeldung=anmeldung, timeout=1800)
        if r.returncode:
            return False, sprache.t("Git LFS konnte die großen Dateien nicht hochladen: ") + (r.stderr or r.stdout).strip()[-600:]
    return True, ""


def lfs_holen(root: Path, remote: str, stand: str, anmeldung=None) -> None:
    """Große Dateien vorab mit Schlüssel laden; das Eintragen danach braucht ihn nicht mehr."""
    if finden("git-lfs") and lfs_benutzt(root):
        run(["lfs", "fetch", remote, stand], root, text=True, anmeldung=anmeldung, timeout=1800)


def lfs_einrichten(root: Path) -> None:
    """Nach dem Klonen: die üblichen LFS-Hooks ins Projekt legen, damit „git push“ im Terminal große Dateien mitnimmt."""
    if finden("git-lfs") and lfs_benutzt(root) and not gesperrt(root):
        run(["lfs", "update"], root, text=True, hooks=True)


# ---------------------------------------------------------------- git-Befehle, die das Modell eintippt
_GIT_WORT = re.compile(r"(?:^|[\s;&|(\"'`\\/])(?:git|gh)(?:\.exe)?[\"']?(?=\s|$)", re.I)
_GIT_ALLEIN = re.compile(r"(?:^|[\s;&|(\"'`/\\])git(?:\.exe)?[\"']?(?=\s+(?!-(?:h|v|-help|-version|-exec-path)\b)\S)", re.I)
_GIT_SUB = re.compile(r"(?:^|[\s;&|(\"'`\\/])git(?:\.exe)?[\"']?((?:\s+(?:-C|-c|--git-dir|--work-tree)[\s=]+(?:\"[^\"]*\"|\S+)"
                      r"|\s+--?[\w-]+(?:=\S+)?)*)\s+[\"']?([a-z][a-z-]*)", re.I)
_ORT = re.compile(r"(?:\s-C\s+|--work-tree[=\s]+|(?:^|[;&|]\s*)cd\s+(?:/d\s+)?)(\"[^\"]*\"|'[^']*'|[^\s;&|]+)", re.I)
# Wechselt der Befehl den Ordner oder nennt er git einen anderen? Auch in Klammern, „bash -c“ und Schreibweisen, die _ORT nicht liest
_WECHSEL = re.compile(r"(?<![\w.-])(?:cd|chdir|pushd|sl|set-location|push-location)(?![\w.-])|\s-C(?=[\s=\"'])|--(?:git-dir|work-tree|chdir)\b|"
                      r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR)\b", re.I)
_OHNE_HOOKS = {"status", "diff", "log", "show", "add", "stash", "branch", "tag", "fetch", "clone", "init", "config", "remote", "rev-parse",
               "rev-list", "ls-files", "ls-tree", "ls-remote", "cat-file", "blame", "grep", "describe", "reflog", "shortlog", "restore",
               "reset", "rm", "mv", "clean", "apply", "archive", "bisect", "submodule", "symbolic-ref", "for-each-ref", "merge-base",
               "check-ignore", "check-attr", "show-ref", "diff-tree", "diff-index", "diff-files", "format-patch", "lfs", "help", "version",
               "gc", "fsck", "prune", "notes", "sparse-checkout", "update-index", "write-tree", "hash-object", "count-objects", "var",
               "range-diff", "name-rev", "whatchanged", "difftool", "mergetool", "maintenance", "bundle", "send-pack"}
_GH_LESEN = {"pr": {"list", "view", "status", "checks", "diff", "checkout"}, "issue": {"list", "view", "status"},
             "repo": {"view", "list", "clone"}, "run": {"list", "view", "watch", "download"}, "workflow": {"list", "view"},
             "release": {"list", "view", "download"}, "search": None, "status": None}
_GH_NIE = {"extension", "alias", "auth", "config", "codespace", "copilot", "secret", "ssh-key", "gpg-key"}
_ANMELDEFEHLER = re.compile(r"could not read (?:username|password)|authentication failed|terminal prompts disabled|"
                            r"gh auth login|populate the GH_TOKEN|repository not found|requires authentication|"
                            r"http 401|status code 401|npm err! code 128|invalid username or (?:password|token)", re.I)


def ist_git_befehl(command: str) -> bool:
    return bool(_GIT_WORT.search(command or ""))


def eingebettete(root: Path, command: str = "", frist: float = 3.0) -> list[Path]:
    """Ordner im Projekt mit eigenem .git und solche, die selbst ein Git-Speicher sind."""
    out, ende = [], time.monotonic() + frist
    for dp, dirs, _files in os.walk(root):
        d = Path(dp)
        if d != Path(root) and ((d / ".git").exists() or _gueltig(d)):
            out.append(d)
        dirs[:] = [x for x in dirs if not ist_git_teil(x) and (x not in ("node_modules", ".venv", "venv") or x in command)]
        if time.monotonic() > ende:
            break
    return out


def befehl_orte(command: str, root: Path) -> list[Path]:
    """Projektordner und alles, wohin der Befehl mit „-C“ oder „cd“ wechselt. Ist das Ziel nicht sicher zu lesen, zählen alle
    Git-Projekte darin."""
    out = [Path(root)]
    klar = 0
    for m in _ORT.finditer(command):
        t = m.group(1).strip("\"'")
        if _UNC.match(t):
            continue
        try:
            p = (Path(root) / t).resolve()
            klar += p.is_dir()
            if p.is_dir() and p not in out:
                out.append(p)
        except (OSError, ValueError):
            pass
    wechsel = len(_WECHSEL.findall(command))
    if wechsel > 1 or wechsel > klar:
        out += [p for p in eingebettete(Path(root).resolve(), command) if p not in out]
    return out


def befehl_funde(command: str, root: Path) -> list[dict]:
    """Prüfung B vor einem getippten git-Befehl, auch für die Unterprojekte, in denen „git status“ nachsieht."""
    out: dict[str, dict] = {}
    for p in befehl_orte(command, root):
        funde = gesperrt(p, befehl=True)
        if not funde and git_orte(p):
            funde = [e for _rel, liste in schlechte_unterprojekte(p, befehl=True) for e in liste]
        out.update({e["hash"]: e for e in funde})
    return list(out.values())


def befehl_hooks(command: str) -> set[str]:
    """Welche Hooks dieser Befehl auslösen kann."""
    out: set[str] = set()
    n = 0
    for m in _GIT_SUB.finditer(command or ""):
        n, sub = n + 1, m.group(2).lower()
        # unbekannt: Das kann ein eigener Kurzname sein („git ci“)
        out |= _AUSLOESER.get(sub, set() if sub in _OHNE_HOOKS else _HOOKS)
    if n < len(_GIT_ALLEIN.findall(command or "")):        # der Unterbefehl ist nicht zu erkennen
        out |= _HOOKS
    return out


def _woerter(command: str) -> list[str] | None:
    c = command.strip()
    if re.search(r"[`$\n\r]|%\w+%", c) or re.search(r"&&|\|\||[;|&<>^]", re.sub(r'"[^"]*"' if os.name == "nt"
                                                                               else r'"[^"]*"|\'[^\']*\'', "x", c)):
        return None                                        # verkettet oder mit Platzhaltern: nicht sicher zu deuten
    try:
        w = shlex.split(c, posix="\\" not in c)
    except ValueError:
        return None
    return [x[1:-1] if len(x) > 1 and x[0] == x[-1] == '"' else x for x in w]


def netzbefehl(command: str) -> dict | None:
    """Ein einzelner, unverketteter Netzbefehl von git oder gh? → {programm, art, worte, ordner}; art: lesen | schreiben.
    Nur solche Befehle bekommen den GitHub-Schlüssel."""
    w = _woerter(command or "")
    if not w:
        return None
    prog = w[0].lower().removesuffix(".exe")
    if prog == "gh":
        rest = [x for x in w[1:] if not x.startswith("-")]
        if not rest or rest[0].lower() in _GH_NIE:
            return None
        gruppe, sub = rest[0].lower(), rest[1].lower() if len(rest) > 1 else ""
        if gruppe == "api":
            lesen = not any(re.match(r"(?:-X|--method|-f|-F|--field|--raw-field|--input)", x) for x in w[1:])
        else:
            erlaubt = _GH_LESEN.get(gruppe, set())
            lesen = erlaubt is None or sub in erlaubt
        return {"programm": "gh", "art": "lesen" if lesen else "schreiben", "worte": w, "ordner": ""}
    if prog != "git":
        return None
    i, ordner = 1, ""
    while i < len(w) and w[i].startswith("-"):
        if w[i] == "-C" and i + 1 < len(w):
            ordner, i = w[i + 1], i + 2
        elif w[i] in ("--no-pager", "-P"):
            i += 1
        else:
            return None                                    # -c, --exec-path … könnten das Ziel oder Programme ändern
    r = w[i:]
    if not r or any("::" in x or re.match(r"--(?:upload-pack|receive-pack|exec|config|template|recurse-submodules)", x) for x in r[1:]):
        return None
    if r[0] in ("clone", "ls-remote", "fetch", "pull") and any(re.match(r"-[a-zA-Z]*[cu]$", x) for x in r[1:]):
        return None
    if r[0] == "push" or r[:2] == ["lfs", "push"]:
        art = "schreiben"
    elif r[0] in ("pull", "fetch", "clone", "ls-remote") or r[:2] in (["submodule", "update"], ["submodule", "add"],
                                                                     ["remote", "update"], ["lfs", "pull"], ["lfs", "fetch"]):
        art = "lesen"
    else:
        return None
    return {"programm": "git", "art": art, "worte": r, "ordner": ordner}


def befehl_ziel(n: dict, root: Path) -> tuple[Path, str, list[str]]:
    """(Ordner, Remote, Adressen) eines git-Netzbefehls."""
    ort = (Path(root) / n["ordner"]).resolve() if n["ordner"] else Path(root)
    r = n["worte"]
    rest, i = [], 1
    while i < len(r):
        if r[i] in ("-b", "--branch", "--depth", "-o", "--origin", "--push-option", "-j", "--jobs", "--reference"):
            i += 1
        elif not r[i].startswith("-"):
            rest.append(r[i])
        i += 1
    if r[0] in ("submodule", "remote", "lfs"):
        rest = rest[1:] if r[0] == "lfs" else []
    if r[0] in ("clone", "ls-remote") and rest:
        return ort, rest[0], [rest[0]] if r[0] == "clone" or not git_orte(ort) else adressen(ort, rest[0])
    if not git_orte(ort):
        return ort, "", []
    zweig = run(["branch", "--show-current"], ort, text=True).stdout.strip()
    remote = rest[0] if rest else fern(ort, zweig, hochladen=r[0] == "push")
    return ort, remote, adressen(ort, remote, hochladen=r[0] == "push")


def _editor_im_projekt(root: Path) -> bool:
    for _d, g in git_orte(root):
        gem = None if g == "netz" else _gemeinsam(g)
        try:
            if gem and any(k in ("core.editor", "sequence.editor") for k, _ in _eintraege(gem / "config")):
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return False


def befehl_umgebung(env: dict, root: Path, hooks_aus: bool = False, getippt: bool = False) -> dict:
    """Schutz für alle Befehle: git darf darin kein Programm aus der Einstellung „fsmonitor“ starten und keinen Editor,
    den das Projekt vorgibt. getippt: Der Befehl ruft selbst git auf. Dann gelten Ordner, die nur wie ein Git-Speicher aussehen,
    nicht als Projekt; Testläufen bleibt das erlaubt."""
    paare = [("core.fsmonitor", "false"), ("diff.submodule", "short"), ("status.submoduleSummary", "false")]
    if "GIT_EDITOR" not in env and verfuegbar() and _editor_im_projekt(root):
        env.update(GIT_EDITOR=":", GIT_SEQUENCE_EDITOR=":")
    if getippt:
        paare.append(("safe.bareRepository", "explicit"))
    if hooks_aus:
        paare.append(("core.hooksPath", leer().as_posix()))
    _config_env(env, paare)
    return env


def im_ordner(root: Path) -> bool:
    """Liegt im Projekt ein Programm namens git oder gh? Windows nähme es statt des echten; dann keinen Schlüssel."""
    return any((Path(root) / f"{n}{e}").exists() for n in ("git", "gh") for e in (".exe", ".bat", ".cmd", ".com", ".ps1"))


def anmelde_hinweis(ausgabe: str) -> bool:
    """Klingt die Fehlermeldung nach fehlender Anmeldung bei GitHub?"""
    return bool(_ANMELDEFEHLER.search(ausgabe or ""))


# ---------------------------------------------------------------- Schreiben in .git
_UNSICHTBAR = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


def ist_git_teil(name: str) -> bool:
    """Meint dieser Pfadteil den Ordner .git? Auch in den Schreibweisen, die Windows und macOS gleich behandeln:
    .GIT, „.git.“, „.git “, git~1, .git::$INDEX_ALLOCATION. „.gitignore“, „.gitattributes“ und „.github“ sind frei."""
    n = _UNSICHTBAR.sub("", name).split(":", 1)[0].rstrip(". ").lower()
    return n == ".git" or bool(re.fullmatch(r"git~\d+", n))


def im_git_ordner(pfad: str | Path) -> bool:
    return any(ist_git_teil(t) for t in re.split(r"[\\/]+", str(pfad)))
