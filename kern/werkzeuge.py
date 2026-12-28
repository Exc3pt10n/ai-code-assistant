"""Werkzeuge einrichten (Sprint 17, E1): fehlende Entwicklerwerkzeuge mit einem Klick in den Datenordner laden.

Auf einem frischen PC fehlen Node.js, Git, PHP, .NET und die Sprachserver. Statt Befehlszeilen abzutippen, lädt die
App sie nach Zustimmung in `<Datenordner>/werkzeuge/` – ohne Administratorrechte, ohne Änderung am System. Jede Datei
wird gegen die Prüfsumme des Herstellers geprüft. `activate()` setzt die Ordner vorne in den Suchpfad dieses
Prozesses; alle Prüfungen (`shutil.which`) und gestarteten Befehle finden die Werkzeuge damit sofort.
Vorhandene Installationen des Systems haben Vorrang: Was schon gefunden wird, wird nicht geladen.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from . import sprache

WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if WIN else 0
UA = {"User-Agent": "AI-Code-Assistant (Werkzeuge einrichten)"}
# Feste Fassungen, dieselben wie in den Tests: Eine frisch untergeschobene erreicht so niemanden
NPM_PACKAGES = ["pyright@1.1.414", "typescript-language-server@6.1.0", "typescript@5.9.3", "intelephense@1.18.5", "@abaplint/cli@2.120.138"]
NPM_SCHUTZ = ["--ignore-scripts"]          # keins der Pakete braucht ein Installationsskript
NPM_BINS = ["pyright-langserver", "typescript-language-server", "intelephense", "abaplint"]
NODE_INDEX = "https://nodejs.org/dist/index.json"
PHP_INDEX = "https://windows.php.net/downloads/releases/releases.json"
PHP_BASE = "https://windows.php.net/downloads/releases/"
GIT_RELEASE = "https://api.github.com/repos/git-for-windows/git/releases/latest"
DOTNET_INDEX = "https://builds.dotnet.microsoft.com/dotnet/release-metadata/releases-index.json"
PYTHON_INDEX = "https://api.nuget.org/v3-flatcontainer/python/index.json"
PYTHON_REG = "https://api.nuget.org/v3/registration5-semver1/python/{v}.json"
CSHARP_LS = "0.30.0"
CSHARP_LS_INDEX = "https://api.nuget.org/v3-flatcontainer/csharp-ls/index.json"
VCREDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
TIMEOUT = 60


class ToolError(Exception):
    pass


def base() -> Path:
    from .config import data_dir
    return data_dir() / "werkzeuge"


def _dirs(b: Path | None = None) -> dict[str, Path]:
    b = b or base()
    return {"node": b / "node" if WIN else b / "node" / "bin",
            "npm": b / "npm" if WIN else b / "npm" / "bin",
            "php": b / "php",
            "python": b / "python" / "tools",
            "python-scripts": b / "python" / "tools" / "Scripts",
            "git": b / "git" / "cmd",
            "dotnet": b / "dotnet",
            "dotnet-tools": b / "dotnet-tools"}


def activate(b: Path | None = None) -> list[str]:
    """Vorhandene Werkzeugordner vorne in PATH dieses Prozesses (und damit aller gestarteten Befehle)."""
    added = []
    parts = os.environ.get("PATH", "").split(os.pathsep)
    low = {p.lower().rstrip("\\/") for p in parts}
    for name, d in _dirs(b).items():
        if d.is_dir() and str(d).lower().rstrip("\\/") not in low:
            added.append(str(d))
    if added:
        os.environ["PATH"] = os.pathsep.join(added + parts)
    dn = _dirs(b)["dotnet"]
    if (dn / ("dotnet.exe" if WIN else "dotnet")).exists() and not os.environ.get("DOTNET_ROOT"):
        os.environ["DOTNET_ROOT"] = str(dn)        # csharp-ls und dotnet-Tools finden die Laufzeit
    return added


def _which(name: str) -> str | None:
    return shutil.which(name) or (shutil.which(name + ".cmd") if WIN else None)


def real_python() -> str | None:
    """Installiertes Python im Suchpfad; der Microsoft-Store-Platzhalter (WindowsApps) startet keins."""
    dirs = os.environ.get("PATH", "").split(os.pathsep)
    path = os.pathsep.join(p for p in dirs if "windowsapps" not in p.lower())
    found = shutil.which("python", path=path) or shutil.which("python3", path=path)
    if found:
        return found
    # In WindowsApps liegt entweder nur der Platzhalter oder ein echtes Python aus dem Store: ausprobieren.
    for d in (p for p in dirs if "windowsapps" in p.lower()):
        for name in ("python", "python3"):
            exe = shutil.which(name, path=d)
            if exe and _runs(exe):
                return exe
    return None


_runs_cache: dict[str, bool] = {}


def _runs(exe: str) -> bool:
    """Startet dieses Python wirklich? (Der Platzhalter endet mit einem Fehlercode.) Nur Erfolge merken –
    ein später installiertes Python soll ohne Neustart gefunden werden."""
    if _runs_cache.get(exe):
        return True
    try:
        r = subprocess.run([exe, "-c", "print('laeuft')"], capture_output=True, text=True, timeout=20,
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok = r.returncode == 0 and "laeuft" in r.stdout
    except (OSError, subprocess.SubprocessError):
        ok = False
    if ok:
        _runs_cache[exe] = True
    return ok


def _ours(path: str | None) -> bool:
    try:
        return bool(path) and Path(path).resolve().is_relative_to(base().resolve())
    except (OSError, ValueError):
        return False


# --------------------------------------------------------------------------------------------- Plan
COMPONENTS = [
    # id, Anzeige, ungefähre Größe in MB, nur Windows?
    ("node", "Node.js", 35, False),
    ("sprachserver", "Sprachserver (TypeScript, PHP, Python) und abaplint", 70, False),
    ("python", "Python", 60, True),
    ("php", "PHP", 32, True),
    ("git", "Git (MinGit)", 40, True),
    ("dotnet", ".NET SDK", 250, False),
    ("csharp-ls", "C#-Sprachserver (csharp-ls)", 30, False),
]


def _have(cid: str) -> bool:
    if cid == "node":
        return bool(_which("node") and _which("npm"))
    if cid == "sprachserver":
        return all(_which(b) for b in NPM_BINS)
    if cid == "python":
        return bool(real_python())
    if cid == "php":
        return bool(_which("php"))
    if cid == "git":
        return bool(_which("git"))
    if cid == "dotnet":
        return bool(_which("dotnet"))
    if cid == "csharp-ls":
        return bool(_which("csharp-ls"))
    return False


# Bausteine für einzelne Sprachen: nur vorausgewählt, wenn das geöffnete Projekt solche Dateien hat
NUR_FUER = {"php": (".php",), "dotnet": (".cs", ".csproj", ".sln"), "csharp-ls": (".cs", ".csproj", ".sln")}


# Nachschlagewerke, die auch ohne passendes Projekt angeboten werden, mit ungefährer Größe in MB (Plugins: 30)
WERKE = {"schema-org": 1, "wordpress": 30}
NACHSCHLAGEN = "nachschlagen:"        # Kennung mit den gewünschten Quelltexten, z. B. „nachschlagen:wordpress,woocommerce“


def plan(files=(), root=None, plugins_aus=frozenset()) -> list[dict]:
    """Je Baustein: vorhanden? (und ob aus dem Datenordner der App), Größe, vorausgewählt. files, root: geöffnetes Projekt.
    optional: Nachschlagewerk, das dieses Projekt nicht braucht. Es wird gezeigt, aber nie vorausgewählt."""
    out = []
    endungen = {Path(f).suffix.lower() for f in files}
    from . import nachschlagen, plugins
    for cid, label, mb, win_only in COMPONENTS:
        label = sprache.t(label)
        if win_only and not WIN:
            continue
        have = _have(cid)
        path = {"python": "python", "node": "node", "sprachserver": "typescript-language-server", "php": "php", "git": "git",
                "dotnet": "dotnet", "csharp-ls": "csharp-ls"}.get(cid)
        out.append({"id": cid, "label": label, "mb": mb, "have": have,
                    "ours": bool(have and path and _ours(_which(path))),
                    "checked": not have and (cid not in NUR_FUER or bool(endungen & set(NUR_FUER[cid])))})
    for b in plugins.bausteine(plugins_aus):        # liegen immer im Datenordner der App
        have = b.da()
        out.append({"id": b.id, "label": sprache.t(b.name), "mb": b.mb, "have": have, "ours": have,
                    "checked": not have and bool(endungen & set(b.endungen))})
    werke = {w.slug: w.mb for w in plugins.werke()} | WERKE
    soll = nachschlagen.bedarf(root, plugins_aus) if root is not None and files else []

    def werk(slugs: list[str], da: bool, **mehr) -> dict:
        namen = ", ".join(map(nachschlagen.anzeige, slugs))
        return {"id": NACHSCHLAGEN + ",".join(slugs), "label": sprache.t("Zum Nachschlagen: {0}", namen),
                "mb": sum(werke.get(s, 30) for s in slugs), "have": da, "ours": da, "checked": not da, **mehr}
    if soll:                                        # Plugins und Themes für WordPress, strukturierte Daten nach schema.org, UI5, ABAP
        fehlt = [s for s in soll if not nachschlagen.vorhanden(s)]
        out.append(werk(fehlt or soll, not fehlt))
    out += [{**werk([s], nachschlagen.vorhanden(s), optional=True), "checked": False} for s in werke if s not in soll]
    return out


# --------------------------------------------------------------------------------------------- Laden
def _get(url: str, timeout: int = TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download(url: str, sha256: str | None, progress=None, sha512_b64: str | None = None) -> Path:
    """In eine temporäre Datei laden; mit Prüfsumme vergleichen (falsch → Datei weg, Fehler).
    sha512_b64: Prüfsumme in der Form von NuGet (SHA-512, Base64)."""
    req = urllib.request.Request(url, headers=UA)
    h = hashlib.sha512() if sha512_b64 else hashlib.sha256()
    fd, tmp = tempfile.mkstemp(prefix="aica-", suffix="-" + url.rsplit("/", 1)[-1][:60])
    try:
        with os.fdopen(fd, "wb") as f, urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    bad = (sha512_b64 and base64.b64encode(h.digest()).decode() != sha512_b64.strip()) or \
        (not sha512_b64 and sha256 and h.hexdigest().lower() != sha256.lower())
    if bad:
        Path(tmp).unlink(missing_ok=True)
        raise ToolError(sprache.t("Prüfsumme stimmt nicht für {0} – Download verworfen.", url.rsplit('/', 1)[-1]))
    return Path(tmp)


def _safe_target(dest: Path, parts: tuple[str, ...]) -> Path | None:
    if not parts or ".." in parts or any(p.endswith(":") for p in parts):
        return None
    return dest.joinpath(*parts)


def extract(archive: Path, dest: Path, strip: int = 0) -> None:
    """Zip oder tar.* nach dest (vorher leer), optional obersten Ordner weglassen. Nur Pfade innerhalb von dest."""
    tmp = dest.with_name(dest.name + ".neu")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    name = archive.name.lower()
    if name.endswith((".zip", ".nupkg")):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                parts = Path(info.filename.replace("\\", "/")).parts[strip:]
                t = _safe_target(tmp, parts)
                if t is None or Path(info.filename).is_absolute():
                    continue
                if info.is_dir():
                    t.mkdir(parents=True, exist_ok=True)
                    continue
                t.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(t, "wb") as out:
                    shutil.copyfileobj(src, out)
    else:
        with tarfile.open(archive) as tf:
            for m in tf.getmembers():
                parts = Path(m.name).parts[strip:]
                t = _safe_target(tmp, parts)
                if t is None or m.name.startswith("/"):
                    continue
                if m.isdir():
                    t.mkdir(parents=True, exist_ok=True)
                elif m.issym():
                    # nur Verknüpfungen, die innerhalb des Zielordners bleiben (Node: bin/npm → ../lib/…)
                    if not os.path.isabs(m.linkname) and \
                            os.path.normpath(t.parent / m.linkname).startswith(str(tmp) + os.sep):
                        t.parent.mkdir(parents=True, exist_ok=True)
                        t.unlink(missing_ok=True)
                        os.symlink(m.linkname, t)
                elif m.isfile():
                    t.parent.mkdir(parents=True, exist_ok=True)
                    with tf.extractfile(m) as src, open(t, "wb") as out:
                        shutil.copyfileobj(src, out)
                    if m.mode & 0o111:
                        t.chmod(0o755)
    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)


def _run(cmd: list[str], timeout: int = 900, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW, **kw)


# --------------------------------------------------------------------------------------------- Bausteine
def node_source() -> tuple[str, str, str]:
    """(Version, URL, Dateiname) der aktuellen LTS-Version für dieses System."""
    idx = json.loads(_get(NODE_INDEX))
    lts = next(v for v in idx if v.get("lts"))
    ver = lts["version"]
    machine = os.environ.get("PROCESSOR_ARCHITECTURE", "") if WIN else os.uname().machine
    arch = "arm64" if machine.lower() in ("arm64", "aarch64") else "x64"
    fname = f"node-{ver}-win-{arch}.zip" if WIN else f"node-{ver}-linux-{arch}.tar.xz"
    return ver, f"https://nodejs.org/dist/{ver}/{fname}", fname


def node_sha(ver: str, fname: str) -> str:
    sums = _get(f"https://nodejs.org/dist/{ver}/SHASUMS256.txt").decode("utf-8", "replace")
    for line in sums.splitlines():
        p = line.split()
        if len(p) == 2 and p[1] == fname:
            return p[0]
    raise ToolError(sprache.t("Keine Prüfsumme für {0} gefunden.", fname))


def install_node(log, progress) -> str:
    ver, url, fname = node_source()
    sha = node_sha(ver, fname)
    log(sprache.t("Lade Node.js {0} …", ver))
    f = download(url, sha, progress)
    try:
        extract(f, base() / "node", strip=1)
    finally:
        f.unlink(missing_ok=True)
    return f"Node.js {ver}"


def install_npm(log, progress) -> str:
    npm = _which("npm")
    if not npm:
        raise ToolError(sprache.t("Node.js fehlt – zuerst Node.js einrichten."))
    log(sprache.t("Lade die Sprachserver und abaplint (npm) …"))
    prefix = base() / "npm"
    prefix.mkdir(parents=True, exist_ok=True)
    r = _run([npm, "install", "-g", "--prefix", str(prefix), "--no-audit", "--no-fund", "--loglevel=error",
              *NPM_SCHUTZ, *NPM_PACKAGES], shell=WIN)
    if r.returncode != 0:
        raise ToolError(sprache.t("npm install ist fehlgeschlagen: ") + (r.stderr or r.stdout).strip()[-500:])
    return sprache.t("Sprachserver und abaplint")


def php_source(index: dict) -> tuple[str, str, str]:
    """(Version, Dateiname, sha256) der neuesten PHP-Version (NTS, x64)."""
    def key(v):
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    for minor in sorted(index, key=key, reverse=True):
        rel = index[minor]
        for k, v in rel.items():
            if isinstance(v, dict) and k.startswith("nts-") and k.endswith("-x64") and v.get("zip"):
                return rel.get("version", minor), v["zip"]["path"], v["zip"].get("sha256", "")
    raise ToolError(sprache.t("Keine passende PHP-Version gefunden."))


PHP_EXTENSIONS = ["curl", "fileinfo", "mbstring", "openssl", "pdo_sqlite", "sqlite3", "zip"]


def php_ini(dest: Path) -> None:
    """php.ini aus der Vorlage: Erweiterungen aus ext/, die Composer und PHPUnit brauchen."""
    src = dest / "php.ini-development"
    text = src.read_text(encoding="utf-8", errors="replace") if src.exists() else ""
    text = re.sub(r'^;\s*extension_dir\s*=\s*"ext"', 'extension_dir = "ext"', text, flags=re.M)
    for ext in PHP_EXTENSIONS:
        text = re.sub(rf"^;\s*extension\s*=\s*{ext}\s*$", f"extension={ext}", text, flags=re.M)
    if 'extension_dir = "ext"' not in text:
        text += '\nextension_dir = "ext"\n' + "".join(f"extension={e}\n" for e in PHP_EXTENSIONS)
    (dest / "php.ini").write_text(text, encoding="utf-8")


def install_php(log, progress) -> str:
    ver, fname, sha = php_source(json.loads(_get(PHP_INDEX)))
    if not sha:
        raise ToolError(sprache.t("windows.php.net nennt keine Prüfsumme – abgebrochen."))
    log(sprache.t("Lade PHP {0} …", ver))
    f = download(PHP_BASE + fname, sha, progress)
    dest = base() / "php"
    try:
        extract(f, dest)
    finally:
        f.unlink(missing_ok=True)
    php_ini(dest)
    r = _run([str(dest / "php.exe"), "-v"], timeout=30)
    if r.returncode != 0:
        raise ToolError(sprache.t("PHP ist geladen, startet aber nicht – meist fehlt die Microsoft Visual C++ Laufzeit. "
                          "Bitte installieren: {0} – danach funktioniert PHP ohne neuen Download.", VCREDIST))
    return f"PHP {ver}"


def python_version(versions: list[str]) -> str:
    """Neueste stabile 3.x-Version aus dem NuGet-Verzeichnis."""
    stable = [v for v in versions if re.fullmatch(r"3\.\d+\.\d+", v)]
    if not stable:
        raise ToolError(sprache.t("Keine stabile Python-Version auf nuget.org gefunden."))
    return max(stable, key=lambda v: tuple(int(x) for x in v.split(".")))


def install_python(log, progress) -> str:
    ver = python_version(json.loads(_get(PYTHON_INDEX)).get("versions") or [])
    reg = json.loads(_get(PYTHON_REG.format(v=ver)))
    entry = json.loads(_get(reg["catalogEntry"]))
    sha = entry.get("packageHash") if (entry.get("packageHashAlgorithm") or "").upper() == "SHA512" else None
    if not sha:
        raise ToolError(sprache.t("nuget.org nennt keine Prüfsumme für Python – abgebrochen."))
    log(sprache.t("Lade Python {0} …", ver))
    f = download(reg["packageContent"], None, progress, sha512_b64=sha)
    dest = base() / "python"
    try:
        extract(f, dest)                        # .nupkg ist ein Zip-Archiv
    finally:
        f.unlink(missing_ok=True)
    exe = dest / "tools" / "python.exe"
    r = _run([str(exe), "-c", "import sys; print(sys.version.split()[0])"], timeout=60)
    if r.returncode != 0:
        raise ToolError(sprache.t("Python ist geladen, startet aber nicht: ") + (r.stderr or r.stdout).strip()[-300:])
    _run([str(exe), "-m", "ensurepip", "--default-pip"], timeout=300)    # pip dazu; Fehler hier sind nicht schlimm
    return f"Python {ver}"


def git_source(release: dict) -> tuple[str, str, str]:
    """(Version, URL, sha256) von MinGit 64 bit (ohne busybox)."""
    for a in release.get("assets") or []:
        n = a.get("name", "")
        if re.fullmatch(r"MinGit-[\d.]+(?:\.windows\.\d+)?-64-bit\.zip", n):
            sha = (a.get("digest") or "").removeprefix("sha256:")
            if not sha:
                m = re.search(re.escape(n) + r"\s*\|\s*([0-9a-f]{64})", release.get("body") or "")
                sha = m.group(1) if m else ""
            return release.get("tag_name", ""), a["browser_download_url"], sha
    raise ToolError(sprache.t("MinGit nicht in der aktuellen Git-for-Windows-Version gefunden."))


def install_git(log, progress) -> str:
    ver, url, sha = git_source(json.loads(_get(GIT_RELEASE)))
    if not sha:
        raise ToolError(sprache.t("GitHub nennt keine Prüfsumme für MinGit – abgebrochen."))
    log(sprache.t("Lade Git {0} …", ver))
    f = download(url, sha, progress)
    try:
        extract(f, base() / "git")
    finally:
        f.unlink(missing_ok=True)
    return f"Git {ver}"


def dotnet_channel(index: dict) -> str:
    """Adresse der Versionsliste zur neuesten unterstützten LTS-Fassung."""
    lts = [r for r in index.get("releases-index") or []
           if r.get("release-type") == "lts" and r.get("support-phase") in ("active", "maintenance")]
    if not lts:
        raise ToolError(sprache.t("Keine passende .NET-Version gefunden."))
    return max(lts, key=lambda r: [int(x) for x in re.findall(r"\d+", r["channel-version"])])["releases.json"]


def dotnet_source(releases: dict, rid: str) -> tuple[str, str, str]:
    """(Version, URL, SHA-512 in Base64) des neuesten SDK als Archiv."""
    ver = releases["latest-sdk"]
    for rel in releases.get("releases") or []:
        for sdk in [rel.get("sdk") or {}, *(rel.get("sdks") or [])]:
            if sdk.get("version") != ver:
                continue
            for f in sdk.get("files") or []:
                if f.get("rid") == rid and f.get("url", "").endswith((".zip", ".tar.gz")) and f.get("hash"):
                    return ver, f["url"], base64.b64encode(bytes.fromhex(f["hash"])).decode()
    raise ToolError(sprache.t("Kein .NET SDK mit Prüfsumme für dieses System ({0}) gefunden.", rid))


def install_dotnet(log, progress) -> str:
    machine = os.environ.get("PROCESSOR_ARCHITECTURE", "") if WIN else os.uname().machine
    system = "win" if WIN else "osx" if sys.platform == "darwin" else "linux"
    rid = f"{system}-{'arm64' if machine.lower() in ('arm64', 'aarch64') else 'x64'}"
    ver, url, sha = dotnet_source(json.loads(_get(dotnet_channel(json.loads(_get(DOTNET_INDEX))))), rid)
    log(sprache.t("Lade das .NET SDK {0} …", ver))
    f = download(url, None, progress, sha512_b64=sha)
    dest = base() / "dotnet"
    try:
        extract(f, dest)
    finally:
        f.unlink(missing_ok=True)
    exe = dest / ("dotnet.exe" if WIN else "dotnet")
    if not exe.exists():
        raise ToolError(sprache.t("Das .NET SDK ließ sich nicht einrichten: unerwarteter Inhalt im Archiv."))
    activate()
    r = _run([str(exe), "--version"], timeout=60)
    if r.returncode != 0:
        raise ToolError(sprache.t("Das .NET SDK ist geladen, startet aber nicht: ") + (r.stderr or r.stdout).strip()[-500:])
    return f".NET SDK {r.stdout.strip()}"


def install_csharp_ls(log, progress) -> str:
    dotnet = _which("dotnet")
    if not dotnet:
        raise ToolError(sprache.t(".NET SDK fehlt – zuerst .NET einrichten."))
    log(sprache.t("Lade den C#-Sprachserver (dotnet tool) …"))
    # Neue csharp-ls-Versionen verlangen oft ein neueres SDK als das installierte (LTS) – dann ältere probieren.
    try:
        versions = json.loads(_get(CSHARP_LS_INDEX)).get("versions") or []
    except (OSError, ValueError):
        versions = []
    def nr(v):
        return tuple(int(x) for x in re.findall(r"\d+", v))
    tries = [CSHARP_LS] + [v for v in reversed(versions) if "-" not in v and nr(v) < nr(CSHARP_LS)][:12]
    last = ""
    for v in tries:
        cmd = [dotnet, "tool", "install", "csharp-ls", "--tool-path", str(base() / "dotnet-tools")]
        r = _run([*cmd, "--version", v], timeout=900)
        out = r.stdout + r.stderr
        if r.returncode == 0 or "already installed" in out:
            return sprache.t("C#-Sprachserver") + f" {v}"
        last = out.strip()[-500:]
        if not re.search(r"DotnetToolSettings|not compatible|requires|framework|NETSDK", out, re.I):
            break                                   # anderer Fehler (z. B. kein Netz) – nicht weiter raten
    raise ToolError(sprache.t("csharp-ls ließ sich nicht installieren: ") + last)


INSTALLERS = {"node": install_node, "sprachserver": install_npm, "php": install_php, "python": install_python,
              "git": install_git, "dotnet": install_dotnet, "csharp-ls": install_csharp_ls}
ORDER = [c[0] for c in COMPONENTS]
NEEDS = {"sprachserver": "node", "csharp-ls": "dotnet"}


def install(ids: list[str], log=print, progress=None) -> list[dict]:
    """Bausteine der Reihe nach einrichten. Ein Fehler hält die anderen nicht auf (außer abhängige)."""
    base().mkdir(parents=True, exist_ok=True)
    from . import plugins
    vom_plugin = {b.id: b for b in plugins.bausteine()}
    todo = [c for c in (*ORDER, *vom_plugin) if c in set(ids)] + [c for c in ids if str(c).startswith(NACHSCHLAGEN)]
    results, failed = [], set()
    for i, cid in enumerate(todo):
        def prog(x, i=i):
            if progress:
                progress(cid, (i + max(0.0, min(1.0, x))) / len(todo))
        prog(0)
        if (vom_plugin[cid].braucht if cid in vom_plugin else NEEDS.get(cid)) in failed:
            results.append({"id": cid, "ok": False, "text": sprache.t("übersprungen – Voraussetzung fehlt")})
            failed.add(cid)
            continue
        t0 = time.time()
        try:
            if cid.startswith(NACHSCHLAGEN):
                from . import nachschlagen
                text = nachschlagen.laden(cid.removeprefix(NACHSCHLAGEN).split(","), log, prog)
            elif cid in vom_plugin:
                ok, text = vom_plugin[cid].laden(log)
                if not ok:
                    raise ToolError(text)
            else:
                text = INSTALLERS[cid](log, prog)
            activate()
            results.append({"id": cid, "ok": True, "text": text, "s": round(time.time() - t0)})
        except (ToolError, OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError,
                zipfile.BadZipFile, tarfile.TarError, json.JSONDecodeError) as e:
            failed.add(cid)
            msg = str(e) if isinstance(e, ToolError) else f"{type(e).__name__}: {e}"
            results.append({"id": cid, "ok": False, "text": msg[:600]})
            log(msg)
        prog(1)
    return results
