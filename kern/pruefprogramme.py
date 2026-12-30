"""Prüfprogramme, die viele Projekte auf GitHub laufen lassen: shellcheck, actionlint, osv-scanner und gitleaks.

Läuft eins davon bei Pull-Requests, prüft AICA dasselbe vorher auf diesem PC. Aus dem Workflow stammen nur bekannte Angaben (Stufe,
ausgelassene Regeln, Dateimuster innerhalb des Projekts, Paketliste); den Aufruf setzt die App selbst zusammen. Fehlt ein Programm,
lädt es der Baustein „pruefer“ auf Klick (kern/werkzeuge.py): feste Fassungen mit Prüfsumme."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import sprache
from .programmpfad import finde

# (Fassung, {System-Prozessor: (Datei, SHA-256)}). Windows auf ARM führt auch Programme für x64 aus.
FASSUNGEN = {
    "koalaman/shellcheck": ("0.11.0", {
        "windows-x64": ("shellcheck-v{0}.zip", "8a4e35ab0b331c85d73567b12f2a444df187f483e5079ceffa6bda1faa2e740e"),
        "linux-x64": ("shellcheck-v{0}.linux.x86_64.tar.xz", "8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198"),
        "linux-arm64": ("shellcheck-v{0}.linux.aarch64.tar.xz", "12b331c1d2db6b9eb13cfca64306b1b157a86eb69db83023e261eaa7e7c14588"),
        "darwin-x64": ("shellcheck-v{0}.darwin.x86_64.tar.xz", "3c89db4edcab7cf1c27bff178882e0f6f27f7afdf54e859fa041fca10febe4c6"),
        "darwin-arm64": ("shellcheck-v{0}.darwin.aarch64.tar.xz", "56affdd8de5527894dca6dc3d7e0a99a873b0f004d7aabc30ae407d3f48b0a79")}),
    "rhysd/actionlint": ("1.7.12", {
        "windows-x64": ("actionlint_{0}_windows_amd64.zip", "6e7241b51e6817ea6a047693d8e6fed13b31819c9a0dd6c5a726e1592d22f6e9"),
        "linux-x64": ("actionlint_{0}_linux_amd64.tar.gz", "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"),
        "linux-arm64": ("actionlint_{0}_linux_arm64.tar.gz", "325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6"),
        "darwin-x64": ("actionlint_{0}_darwin_amd64.tar.gz", "5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644"),
        "darwin-arm64": ("actionlint_{0}_darwin_arm64.tar.gz", "aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f")}),
    "google/osv-scanner": ("2.2.2", {
        "windows-x64": ("osv-scanner_windows_amd64.exe", "5cce6a9b96b88d0620bfdb22da72497c444948e56c64d3508f054cded13fb49f"),
        "linux-x64": ("osv-scanner_linux_amd64", "c799274b682e0437c802d4714a136ad09b39c65547c460049ba5358d28afa576"),
        "linux-arm64": ("osv-scanner_linux_arm64", "62004a8b3c84d5041e6565113cc98af17da8d5ef9ebd070d355f1522bcd1d383"),
        "darwin-x64": ("osv-scanner_darwin_amd64", "5c2a2e2a686e34c0674e0a463aa626467df5d9fba0ed06870a2eb684dc434de3"),
        "darwin-arm64": ("osv-scanner_darwin_arm64", "f1e1cc84b6e365b79b874cb9028a4f74ac64666094b542f1eb196b10f44b505e")}),
    "gitleaks/gitleaks": ("8.28.0", {
        "windows-x64": ("gitleaks_{0}_windows_x64.zip", "da6458e8864af553807de1c46a7a8eac0880bd6b99ba56288e87e86a45af884f"),
        "linux-x64": ("gitleaks_{0}_linux_x64.tar.gz", "a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb"),
        "linux-arm64": ("gitleaks_{0}_linux_arm64.tar.gz", "eff65261156100e5d94a6b3dec313d532fddfe19ae1590bf7a2b4f2699128356"),
        "darwin-x64": ("gitleaks_{0}_darwin_x64.tar.gz", "edf5a507008b0d2ef4959575772772770586409c1f6f74dabf19cbe7ec341ced"),
        "darwin-arm64": ("gitleaks_{0}_darwin_arm64.tar.gz", "d942f3ad147250c9edbaab3fed9e482f98d3b59ba10ae97b8d75647e3ade492c")}),
}
NAMEN = tuple(r.split("/")[1] for r in FASSUNGEN)
FASSUNG = " ".join(f"{r.split('/')[1]} {v[0]}" for r, v in FASSUNGEN.items())
MB = 60
SCHWELLE = 7.0                  # CVSS „hoch“: Wertet ein eigenes Skript den Bericht aus, ist das die übliche Grenze
MAX_DATEIEN = 200
MAX_FUNDE = 20
_STUFEN = ("error", "warning", "info", "style")
_PAKETLISTEN = ("bun.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "composer.lock", "Cargo.lock", "go.mod", "poetry.lock",
                "uv.lock", "Gemfile.lock", "requirements.txt")


def system() -> str:
    if os.name == "nt":
        return "windows-x64"
    arm = os.uname().machine.lower() in ("arm64", "aarch64")
    return ("darwin" if sys.platform == "darwin" else "linux") + ("-arm64" if arm else "-x64")


def quelle(repo: str) -> tuple[str, str, str]:
    """(Fassung, Adresse, SHA-256) für dieses System."""
    v, dateien = FASSUNGEN[repo]
    datei, summe = dateien[system()]
    return v, f"https://github.com/{repo}/releases/download/v{v}/{datei.format(v)}", summe


# ---------------------------------------------------------------- Was läuft auf GitHub?
@dataclass
class Lauf:
    """Angaben zu den Programmen aus den Workflows."""
    programme: set[str] = field(default_factory=set)
    stufe: str = "style"
    ohne: set[str] = field(default_factory=set)            # Regeln, die shellcheck auslässt
    muster: list[str] = field(default_factory=list)        # Dateien für shellcheck; leer: nicht erkennbar
    listen: list[str] = field(default_factory=list)        # Paketlisten für osv-scanner
    schwelle: float = 0.0


def _befehle(schritt: str) -> list[list[str]]:
    """Die Befehle eines Schritts in Wörtern, ohne seinen Namen. Fortgesetzte Zeilen gehören zusammen."""
    zeilen = [z for z in re.sub(r"\\\n\s*", " ", schritt).splitlines() if not re.match(r"\s*(?:- )?name:", z)]
    out = []
    for z in zeilen:
        z = re.sub(r"^\s*(?:- )?(?:run:\s*)?[|>]?[-+]?\s*", "", z)
        out += [[w.strip("\"'") for w in teil.split()] for teil in re.split(r"&&|\|\||[;|]", z) if teil.strip()]
    return out


def _aufruf(worte: list[str]) -> tuple[str, list[str]] | None:
    """(Programm, Angaben), wenn dieser Befehl eins startet: selbst, über docker, xargs oder als Action."""
    for i, w in enumerate(worte):
        name = re.sub(r"[:@].*$", "", w).rsplit("/", 1)[-1].removeprefix("action-").removesuffix("-action").removesuffix(".exe")
        if name not in NAMEN or {"install", "pull"} & set(worte[:i]):
            continue
        if worte[0].startswith("uses:") or i == 0 or worte[0] in ("docker", "podman", "sudo", "xargs", "find", "npx", "bunx", "uvx") \
                or any(re.fullmatch(r"\w+=\S*", x) for x in worte[:i]):
            return name, worte[i + 1:]
    return None


def _im_projekt(pfad: str) -> str | None:
    """Pfad oder Muster innerhalb des Projekts, auch wenn der Container es unter /src, /repo oder /mnt sieht."""
    p = re.sub(r"^(?:\$\{?PWD\}?|\$\{?GITHUB_WORKSPACE\}?|/(?:src|repo|mnt|work|app))/", "", pfad).removeprefix("./")
    return p if p and re.fullmatch(r"[\w.*?/-]+", p) and not p.startswith(("/", "-")) and ".." not in p.split("/") else None


def lesen(texte: list[str]) -> Lauf:
    """Welche der Programme laufen bei Pull-Requests und mit welchen Angaben? texte: siehe ghpruefung.ablaeufe."""
    lauf = Lauf()
    for text in texte:
        for schritt in re.split(r"^(?=\s*- )", text, flags=re.M):
            if re.search(r"continue-on-error:\s*true", schritt):
                continue
            for worte in _befehle(schritt):
                if not (a := _aufruf(worte)):
                    continue
                name, angaben = a
                egal = re.search(re.escape(name) + r"[^\n]*(?:\\\n[^\n]*)*\|\|\s*(?:true|:)", schritt)
                if name == "osv-scanner":
                    _osv(lauf, angaben, " ".join(angaben), bool(egal), schritt)
                elif egal:
                    continue
                elif name == "shellcheck":
                    _shellcheck(lauf, angaben)
                else:
                    lauf.programme.add(name)
    return lauf


def _shellcheck(lauf: Lauf, angaben: list[str]) -> None:
    text = " ".join(angaben)
    stufe = re.search(r"(?:-S|--severity)[ =]?(\w+)", text)
    stufe = stufe[1] if stufe and stufe[1] in _STUFEN else "style"
    # Mehrere Aufrufe: die mildere Stufe und alle ausgelassenen Regeln, sonst meldete die App, was GitHub durchlässt
    regeln = {x if x.startswith("SC") else "SC" + x for m in re.findall(r"(?:-e|--exclude)[ =]?([SC\d,]+)", text) for x in m.split(",") if x}
    erster = "shellcheck" not in lauf.programme
    lauf.stufe = stufe if erster else min(lauf.stufe, stufe, key=_STUFEN.index)
    lauf.ohne |= regeln
    lauf.programme.add("shellcheck")
    lauf.muster += [p for w in angaben if not w.startswith("-") and ("*" in w or w.endswith((".sh", ".bash"))) and (p := _im_projekt(w))
                    and p not in lauf.muster]


def _osv(lauf: Lauf, angaben: list[str], text: str, egal: bool, schritt: str) -> None:
    bericht = re.search(r"--(?:format|output)\b", text)
    if egal and not bericht:
        return                                          # Ergebnis zählt nirgends
    schwelle = SCHWELLE if egal else 0.0                # der Bericht geht an ein eigenes Skript
    lauf.schwelle = min(lauf.schwelle, schwelle) if "osv-scanner" in lauf.programme else schwelle
    lauf.programme.add("osv-scanner")
    for w in re.findall(r"(?:--lockfile|-L)[ =]?(\S+)", text):
        if (p := _im_projekt(w.split(":")[-1])) and "*" not in p and p not in lauf.listen:
            lauf.listen.append(p)


# ---------------------------------------------------------------- Prüfen
def _start(cmd: list[str], cwd: Path, eingabe: str | None = None, env: dict | None = None, timeout: int = 90) -> str | None:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), input=(eingabe or "").encode("utf-8"), capture_output=True, timeout=timeout, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return r.stdout.decode("utf-8", "replace")


def _json(text: str | None):
    """Erster JSON-Wert in der Ausgabe; None, wenn keiner da ist."""
    for m in re.finditer(r"^[\[{]", text or "", re.M):
        try:
            return json.JSONDecoder().raw_decode(text[m.start():])[0]
        except ValueError:
            continue
    return None


def shellcheck(root: Path, rel: str, text: str, stufe: str = "warning", ohne=()) -> list[tuple[int, str, str]] | None:
    """(Zeile, Regel, Text) je Fund; None: Programm fehlt oder läuft nicht. Der Text kommt über die Eingabe, mit Zeilenenden
    wie im Repository: Unter Windows liegen Dateien oft mit CRLF da, und shellcheck meldete sonst jede Zeile."""
    exe = finde("shellcheck", root)
    ordner = (root / rel).parent
    if not exe or not ordner.is_dir():
        return None
    angaben = ["-f", "json1", "-S", stufe if stufe in _STUFEN else "warning", *(["-e", ",".join(sorted(ohne))] if ohne else [])]
    if not re.match(r"#!|# *shellcheck +shell=", text):
        angaben += ["-s", "bash" if rel.endswith(".bash") else "sh"] if rel.endswith((".sh", ".bash")) else []
    d = _json(_start([exe, *angaben, "-"], ordner, text.replace("\r\n", "\n")))
    if not isinstance(d, dict):
        return None
    return [(int(c.get("line") or 1), f"SC{c.get('code')}", str(c.get("message") or "")) for c in d.get("comments") or []]


def actionlint(root: Path, rel: str, text: str) -> list[tuple[int, str, str]] | None:
    """Ein Workflow. Ohne pyflakes (stünde sonst irgendeins im Suchpfad); shellcheck prüft die Befehle darin mit, wenn es da ist."""
    exe = finde("actionlint", root)
    if not exe:
        return None
    d = _json(_start([exe, "-no-color", "-pyflakes=", "-shellcheck=" + (finde("shellcheck", root) or ""), "-format", "{{json .}}",
                      "-stdin-filename", rel, "-"], root, text.replace("\r\n", "\n")))
    return [(int(c.get("line") or 1), str(c.get("kind") or ""), str(c.get("message") or "")) for c in d] if isinstance(d, list) else None


def _lies(p: Path) -> str | None:
    try:
        return p.read_text(encoding="utf-8", errors="replace") if p.stat().st_size < 1_000_000 else None
    except OSError:
        return None


def _dateien(root: Path, muster: list[str], geaendert: list[str]) -> list[str]:
    if not muster:                                      # nicht erkennbar, welche GitHub nimmt: nur die eigenen
        return [r for r in geaendert if r.endswith((".sh", ".bash")) and (root / r).is_file()]
    fest = root.resolve()
    out = {p.relative_to(root).as_posix() for m in muster for p in root.glob(m)
           if p.is_file() and p.resolve().is_relative_to(fest) and ".git" not in p.relative_to(root).parts}
    return sorted(out)


def _zeilen(funde: list[tuple[str, int, str, str]]) -> str:
    mehr = f"\n… {len(funde) - MAX_FUNDE} more" if len(funde) > MAX_FUNDE else ""
    return "\n".join(f"{rel}:{z}: {r} {t[:300]}" for rel, z, r, t in funde[:MAX_FUNDE]) + mehr


def _je_datei(root: Path, dateien: list[str], pruefe) -> list[tuple[str, int, str, str]] | None:
    out, lief = [], False
    for rel in dateien[:MAX_DATEIEN]:
        text = _lies(root / rel)
        if text is None or (funde := pruefe(rel, text)) is None:
            continue
        lief = True
        out += [(rel, *f) for f in funde]
    return out if lief or not dateien else None


def gitleaks(root: Path, basis: str) -> list[tuple[str, int, str, str]] | None:
    """Zugangsdaten in den Commits, die der Pull-Request neu bringt. Werte stehen nie im Ergebnis."""
    from . import gitsicher
    exe = finde("gitleaks", root)
    if not exe or not re.fullmatch(r"[0-9a-f]{40,64}", basis) or gitsicher.gesperrt(root):
        return None
    ignoriert = root / ".gitleaksignore"
    env = {k: v for k, v in gitsicher.befehl_umgebung(dict(os.environ), root, hooks_aus=True).items() if not k.startswith("GITLEAKS_")}
    d = _json(_start([exe, "git", str(root), "--redact", "--no-banner", "--no-color", "--log-level", "error", "--exit-code", "0",
                      f"--log-opts=--no-ext-diff --no-textconv {basis}..HEAD", "--report-format", "json", "--report-path", "-",
                      *(["--gitleaks-ignore-path", str(ignoriert)] if ignoriert.is_file() else [])], root, env=env, timeout=120))
    if not isinstance(d, list):
        return None
    return [(str(f.get("File")), int(f.get("StartLine") or 1), str(f.get("RuleID")), f"(commit {str(f.get('Commit'))[:9]})") for f in d]


def osv_befehl(root: Path, lauf: Lauf) -> str | None:
    listen = [p for p in lauf.listen if (root / p).is_file()] or [n for n in _PAKETLISTEN if not lauf.listen and (root / n).is_file()]
    return "osv-scanner scan source " + " ".join(f"--lockfile {p}" for p in listen[:10]) + " --format json" if listen else None


def osv_funde(root: Path, ausgabe: str, schwelle: float) -> list[str] | None:
    """Pakete mit bekannten Lücken ab dieser Schwere, ohne die angenommenen. None: kein Ergebnis (ohne Netz etwa)."""
    d = _json(ausgabe)
    if not isinstance(d, dict) or not isinstance(d.get("results"), list):
        return None
    text = _lies(root / "security" / "osv-accepted.txt") or ""
    erlaubt = {x for z in text.splitlines() if (x := z.split("#", 1)[0].strip())}
    out = []
    for r in d["results"]:
        for p in r.get("packages") or []:
            for g in p.get("groups") or []:
                ids = [str(x) for x in g.get("ids") or []]
                try:
                    schwere = float(g.get("max_severity") or 0)
                except ValueError:
                    schwere = 0.0
                if schwere >= schwelle and not erlaubt & set(ids):
                    fest = sorted({e["fixed"] for v in p.get("vulnerabilities") or [] if v.get("id") in ids for a in v.get("affected") or []
                                   if (a.get("package") or {}).get("name") == p["package"].get("name")
                                   for x in a.get("ranges") or [] for e in x.get("events") or [] if e.get("fixed")})
                    out.append(f"{p['package'].get('name')}@{p['package'].get('version')}: CVSS {schwere:g}, {', '.join(ids)}"
                               + (f", fixed in {', '.join(fest[:6])}" if fest else ", no fixed version known"))
    return out


def pruefen(root: Path, lauf: Lauf, basis: str, geaendert: list[str], osv=None) -> tuple[list[tuple[str, str]], list[str]]:
    """(Funde wie in tools._vor_pull_request: Text fürs Modell und Kurztext; Programme, die nicht prüfen konnten).
    osv: startet den Befehl mit Rückfrage und liefert seine Ausgabe, denn osv-scanner fragt im Internet nach."""
    funde, offen = [], []

    def nimm(name: str, ergebnis, vorweg: str, rat: str = "") -> None:
        if ergebnis is None:
            offen.append(name)
        elif ergebnis:
            text = "\n".join(ergebnis[:MAX_FUNDE]) if isinstance(ergebnis[0], str) else _zeilen(ergebnis)
            funde.append((f"{vorweg}\n{text}{rat}", sprache.t("Funde von {0}: {1}", name, len(ergebnis))))

    if "shellcheck" in lauf.programme:
        nimm("shellcheck", _je_datei(root, _dateien(root, lauf.muster, geaendert),
                                     lambda rel, t: shellcheck(root, rel, t, lauf.stufe, lauf.ohne)),
             "GitHub runs shellcheck on pull requests, and it reports here too:")
    if "actionlint" in lauf.programme:
        ordner = root / ".github" / "workflows"
        dateien = sorted(p.relative_to(root).as_posix() for m in ("*.yml", "*.yaml") for p in ordner.glob(m) if p.is_file())
        nimm("actionlint", _je_datei(root, dateien, lambda rel, t: actionlint(root, rel, t)),
             "GitHub runs actionlint on pull requests, and it reports here too:")
    if "gitleaks" in lauf.programme:
        nimm("gitleaks", gitleaks(root, basis), "GitHub runs gitleaks on pull requests. These new commits contain something that looks like "
             "a secret (value hidden):", "\nRemoving it in a new commit is not enough, because the old commit still contains it. Tell the user "
             "what was found and where. If it is real, it has to be replaced where it was issued. If it is a harmless example, add its "
             "fingerprint to .gitleaksignore only after the user agreed.")
    if "osv-scanner" in lauf.programme and (befehl := osv_befehl(root, lauf)):
        if not finde("osv-scanner", root):
            offen.append("osv-scanner")
        else:
            nimm("osv-scanner", osv_funde(root, osv(befehl) if osv else "", lauf.schwelle),
                 "GitHub checks the packages with osv-scanner on pull requests, and known vulnerabilities are reported here too:",
                 "\nUpdate to the fixed version, run the tests and commit the change. If there is no fix, leave it and tell the user.")
    return funde, offen
