"""Feste Fassungen aller Bausteine: eine Liste (kern/bausteine.json), die Code, Tests und der wöchentliche
Workflow lesen.

Im Code stehen feste Fassungen an vielen Stellen: eingebettetes Python und die Pakete im Installationsprogramm,
die Werkzeuge, die AICA selbst lädt, die Nachschlagewerke der Plugins, das Wegwerf-Linux und die Bausteine der
GitHub-Workflows. Damit keine davon unbemerkt alt wird, steht jede in `bausteine.json` mit Fassung, Fundstelle
(Datei im Projekt), Quelle (wo es neue Fassungen gibt) und Wartezeit.

`sammeln()` liest die festen Fassungen aus dem Code, `laden()` die Liste. Der Test `test_bausteine.py` schlägt
fehl, sobald beide auseinanderlaufen. Neue Fassungen übernimmt der Workflow „Bausteine“ (`.github/workflows/
bausteine.yml`) frühestens nach `WARTEN` Tagen, dringende Sicherheitskorrekturen sofort.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

LISTE = Path(__file__).with_name("bausteine.json")
WARTEN = 14                     # Tage: so lange muss eine neue Fassung alt sein, bevor sie übernommen wird
WURZEL = Path(__file__).resolve().parent.parent

# Bausteine, die mit dem Installationsprogramm auf den Rechner kommen, stehen in THIRD-PARTY-NOTICES.md.
# GPL und LGPL sind dort nur erlaubt, wenn der Nutzer den Baustein ausdrücklich anfordert (nur_auf_wunsch).
FREIE_LIZENZEN = ("MIT", "BSD", "Apache", "PSF", "Python Software Foundation", "ISC", "CC0", "MIT-0", "MPL")

# Lizenz je Baustein, soweit bekannt (für die Prüfung gegen THIRD-PARTY-NOTICES.md)
LIZENZEN = {
    "python (eingebettet)": "PSF-2.0", "python (update-sperre)": "PSF-2.0", "python (test-linux)": "PSF-2.0",
    "python (github actions)": "PSF-2.0", "inno setup": "Inno Setup License", "rcedit": "MIT",
    "pywebview": "BSD-3-Clause", "sqlglot": "MIT", "pyodbc": "MIT-0", "pycparser": "BSD-3-Clause",
    "cffi": "MIT-0", "clr-loader": "MIT", "proxy-tools": "BSD-3-Clause", "pythonnet": "MIT",
    "bottle": "MIT", "typing-extensions": "PSF-2.0", "packaging": "Apache-2.0 OR BSD-2-Clause",
    "setuptools": "MIT", "wheel": "MIT",
    "pyright": "MIT", "typescript-language-server": "Apache-2.0", "typescript": "Apache-2.0",
    "intelephense": "eigene Lizenz (Grundfunktionen frei)", "@abaplint/cli": "MIT",
    "@abaplint/transpiler-cli": "MIT", "@openui5/types": "Apache-2.0", "@wp-playground/cli": "GPL-2.0-or-later",
    "csharp-ls": "MIT", "pytest": "MIT", "node.js": "MIT", "node.js (github actions)": "MIT",
    "php": "PHP License 3.01", "php (github actions)": "PHP License 3.01",
    ".net sdk": "MIT", ".net sdk (github actions)": "MIT", "git (mingit)": "GPL-2.0",
    "open-abap-core": "MIT", "open-abap-gui": "MIT", "abaplint/deps": "MIT",
    "sap/abap-atc-cr-cv-s4hc": "Apache-2.0", "abap-namensindex": "MIT",
    "actions/cache": "MIT", "actions/checkout": "MIT", "actions/setup-python": "MIT", "actions/setup-node": "MIT",
    "actions/upload-artifact": "MIT", "actions/download-artifact": "MIT", "actions/setup-dotnet": "MIT",
    "shivammathur/setup-php": "MIT",
}

# Bausteine, die nicht mitgeliefert werden, sondern auf ausdrücklichen Wunsch geladen werden (oder nur im Test).
NUR_AUF_WUNSCH = {"git (mingit)", "@wp-playground/cli", "node.js", "php", ".net sdk", "csharp-ls", "pyright",
                  "typescript-language-server", "typescript", "intelephense", "@abaplint/cli",
                  "@abaplint/transpiler-cli", "@openui5/types", "open-abap-core", "open-abap-gui", "abaplint/deps",
                  "sap/abap-atc-cr-cv-s4hc", "python (test-linux)", "pytest", "rcedit", "inno setup"}


def laden(pfad: Path | None = None) -> list[dict]:
    """Die Liste der Bausteine (kern/bausteine.json)."""
    import json
    d = json.loads((pfad or LISTE).read_text(encoding="utf-8"))
    return d["bausteine"] if isinstance(d, dict) else d


def _text(root: Path, rel: str) -> str:
    p = root / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def _e(name: str, version: str, stelle: str, quelle: str, mitgeliefert: bool = False, **mehr) -> dict:
    e = {"name": name, "version": version, "stelle": stelle, "quelle": quelle,
         "lizenz": LIZENZEN.get(name.lower(), "siehe PyPI"), "mitgeliefert": mitgeliefert,
         "nur_auf_wunsch": not mitgeliefert and name.lower() in NUR_AUF_WUNSCH, "warten": WARTEN}
    e.update(mehr)
    return e


def _build_ps1(root: Path) -> list[dict]:
    rel, t = "installer/build.ps1", _text(root, "installer/build.ps1")
    out = []
    if m := re.search(r'\$PyVersion\s*=\s*"([\d.]+)"', t):
        out.append(_e("Python (eingebettet)", m.group(1), rel, "python-org", True, art="python"))
    if m := re.search(r'\$InnoSha\s*=\s*"[0-9a-f]{64}"\s*#\s*([\d.]+)', t):
        out.append(_e("Inno Setup", m.group(1), rel, "github:jrsoftware/issrc"))
    if m := re.search(r"electron/rcedit/releases/download/v([\d.]+)/", t):
        out.append(_e("rcedit", m.group(1), rel, "github:electron/rcedit"))
    return out


def _updater(root: Path) -> list[dict]:
    rel, t = "kern/updater.py", _text(root, "kern/updater.py")
    out = []
    if m := re.search(r"PYTHON_INSTALLER\s*=\s*\((\d+),\s*(\d+)\)", t):
        out.append(_e("Python (Update-Sperre)", f"{m.group(1)}.{m.group(2)}", rel, "python-org", True, art="python"))
    block = re.search(r"FESTE_PAKETE\s*=\s*\{(.*?)\}", t, re.S)
    for name, ver in re.findall(r'"([A-Za-z0-9_.-]+)":\s*\("([\w.]+)"', block.group(1) if block else ""):
        out.append(_e(name, ver, rel, f"pypi:{name}", True, art="pip"))
    return out


def _werkzeuge(root: Path) -> list[dict]:
    rel, t = "kern/werkzeuge.py", _text(root, "kern/werkzeuge.py")
    out = []
    block = re.search(r"NPM_PACKAGES\s*=\s*\[(.*?)\]", t, re.S)
    for name, ver in re.findall(r'"(@?[A-Za-z0-9_./-]+)@(\d[\w.]*)"', block.group(1) if block else ""):
        out.append(_e(name, ver, rel, f"npm:{name}", art="npm"))
    if m := re.search(r'CSHARP_LS\s*=\s*"([\d.]+)"', t):
        out.append(_e("csharp-ls", m.group(1), rel, "nuget:csharp-ls", art="nuget"))
    return out


def _linux(root: Path) -> list[dict]:
    rel, t = "kern/linux.py", _text(root, "kern/linux.py")
    out = []
    if m := re.search(r"docker\.io/library/python:([\d.]+)-trixie", t):
        out.append(_e("Python (Test-Linux)", m.group(1), rel, "docker:library/python", art="docker"))
    if m := re.search(r"pytest==([\d.]+)", t):
        out.append(_e("pytest", m.group(1), rel, "pypi:pytest", art="pip"))
    return out


def _plugins(root: Path) -> list[dict]:
    out = []
    rel, t = "kern/plugins/sap/ui5.py", _text(root, "kern/plugins/sap/ui5.py")
    if m := re.search(r'^VERSION\s*=\s*"([\d.]+)"', t, re.M):
        out.append(_e("@openui5/types", m.group(1), rel, "npm:@openui5/types", art="npm"))
    rel, t = "kern/plugins/sap/abapunit.py", _text(root, "kern/plugins/sap/abapunit.py")
    if m := re.search(r'^VERSION\s*=\s*"([\d.]+)"', t, re.M):
        out.append(_e("@abaplint/transpiler-cli", m.group(1), rel, "npm:@abaplint/transpiler-cli", art="npm",
                      teile=["@abaplint/transpiler-cli", "@abaplint/runtime"]))
    if m := re.search(r'OAC_COMMIT\s*=\s*"([0-9a-f]{40})"', t):
        out.append(_e("open-abap-core", m.group(1), rel, "github:open-abap/open-abap-core", art="commit"))
    rel, t = "kern/plugins/sap/abapnamen.py", _text(root, "kern/plugins/sap/abapnamen.py")
    if m := re.search(r'^VERSION\s*=\s*"([\w.-]+)"', t, re.M):
        out.append(_e("ABAP-Namensindex", m.group(1), rel, "manuell", art="intern"))
    block = re.search(r"QUELLEN\s*=\s*\((.*?)\n\)", t, re.S)
    for repo, commit in re.findall(r'\("([\w.-]+/[\w.-]+)",\s*"([0-9a-f]{40})"', block.group(1) if block else ""):
        name = repo.split("/", 1)[1] if repo.startswith("open-abap/") or repo.startswith("abaplint/") else repo
        name = "open-abap-core" if name == "open-abap-core" else name
        out.append(_e(name, commit, rel, f"github:{repo}", art="commit"))
    rel, t = "kern/plugins/wordpress/lauf.py", _text(root, "kern/plugins/wordpress/lauf.py")
    if m := re.search(r'PLAYGROUND\s*=\s*"(@wp-playground/cli)@([\d.]+)"', t):
        out.append(_e(m.group(1), m.group(2), rel, f"npm:{m.group(1)}", art="npm"))
    return out


def _npm_zeilen(t: str) -> list[tuple[str, str]]:
    """Feste npm-Pakete in einer Workflow-Datei (Zeilen, die npm aufrufen oder ihm Pakete nennen)."""
    out = []
    for line in t.splitlines():
        if "npm" not in line:
            continue
        out += re.findall(r"(@?[A-Za-z0-9_./-]+)@(\d[\w.]*)", line)
    return out


def _github(root: Path) -> list[dict]:
    out = []
    dateien = sorted((root / ".github" / "workflows").glob("*.yml"))
    dateien += sorted(root.glob(".github/actions/*/action.yml"))
    for p in dateien:
        rel = p.relative_to(root).as_posix()
        t = p.read_text(encoding="utf-8", errors="replace")
        for action, _sha, ver in re.findall(r"uses:\s*([\w.-]+/[\w./-]+)@([0-9a-f]{40})\s*#\s*(\S+)", t):
            out.append(_e(action, ver.lstrip("v"), rel, f"github-action:{action}", art="action"))
        for m in re.finditer(r'python-version:\s*"([\d.]+)"', t):
            out.append(_e("Python (GitHub Actions)", m.group(1), rel, "python-org", art="python"))
        for m in re.finditer(r'node-version:\s*"([\d.]+)"', t):
            out.append(_e("Node.js (GitHub Actions)", m.group(1), rel, "nodejs", art="node"))
        for m in re.finditer(r'dotnet-version:\s*"([\d.]+)(\.x)?"', t):
            out.append(_e(".NET SDK (GitHub Actions)", m.group(1), rel, "dotnet", art="dotnet"))
        for m in re.finditer(r'php-version:\s*"([\d.]+)"', t):
            out.append(_e("PHP (GitHub Actions)", m.group(1), rel, "php-windows", art="php"))
        for name, ver in _npm_zeilen(t):
            out.append(_e(name, ver, rel, f"npm:{name}", art="npm"))
    return out


def _locks(root: Path) -> list[dict]:
    out = []
    for p in sorted((root / "installer").glob("*.lock")):
        rel = p.relative_to(root).as_posix()
        for name, ver in re.findall(r"^([A-Za-z0-9_.-]+)==([\w.]+)", p.read_text(encoding="utf-8", errors="replace"), re.M):
            out.append(_e(name, ver, rel, f"pypi:{name}", rel == "installer/requirements.lock", art="pip"))
    return out


def sammeln(root: Path | None = None) -> list[dict]:
    """Alle festen Fassungen, die im Code stehen (in der Reihenfolge der Dateien, ohne Doppelungen)."""
    root = Path(root or WURZEL)
    roh = _build_ps1(root) + _updater(root) + _werkzeuge(root) + _linux(root) + _plugins(root) \
        + _github(root) + _locks(root)
    gesehen, out = set(), []
    for e in roh:
        k = (e["name"].lower(), e["version"], e["stelle"])
        if k not in gesehen:
            gesehen.add(k)
            out.append(e)
    return sorted(out, key=lambda e: (e["stelle"], e["name"].lower(), e["version"]))


def _schluessel(e: dict) -> tuple[str, str, str]:
    return (e["name"].lower(), e["version"], e["stelle"])


def pruefen(root: Path | None = None, liste: list[dict] | None = None) -> dict:
    """Vergleicht Code und Liste. Fehlt eine Fassung in der Liste oder steht dort eine, die der Code nicht hat,
    ist das Ergebnis nicht leer."""
    soll = {_schluessel(e) for e in sammeln(root)}
    ist = {_schluessel(e) for e in (liste if liste is not None else laden())}
    return {"fehlt": sorted(soll - ist), "ueberzaehlig": sorted(ist - soll)}


def darf_uebernehmen(erschienen: datetime.date | None, heute: datetime.date | None = None,
                     dringend: bool = False, warten: int = WARTEN) -> bool:
    """Neue Fassung übernehmen? Dringende Sicherheitskorrekturen sofort, sonst erst nach der Wartezeit.
    Ohne bekanntes Erscheinungsdatum: nein."""
    if dringend:
        return True
    if erschienen is None:
        return False
    heute = heute or datetime.date.today()
    return (heute - erschienen).days >= warten
