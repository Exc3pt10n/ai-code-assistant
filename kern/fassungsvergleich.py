"""Prüft GitHub dieses Projekt mit einer anderen Fassung von PHP, Node.js, Python, Go oder Bun, als hier läuft? Dann kann ein Test hier grün
und dort rot sein. Verglichen werden nur Haupt- und Unternummer (bei Node.js nur die Hauptnummer), denn kleinere Unterschiede sind selten der Grund.

Aus den Workflows liest die App nur Zahlen, sie führt nichts daraus aus."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import ghpruefung
from .programmpfad import finde

NAMEN = {"node": "Node.js", "bun": "Bun", "php": "PHP", "python": "Python", "go": "Go"}
_DATEIEN = {"node": (".nvmrc", ".node-version"), "bun": (".bun-version",), "php": (".php-version",), "python": (".python-version",), "go": ()}
_BEFEHL = {"node": ["--version"], "bun": ["--version"], "php": ["-v"], "python": ["--version"], "go": ["version"]}
_stand: dict[tuple, str] = {}


def _werte(roh: str, text: str) -> list[str]:
    """Angabe hinter „php-version:“ → Nummern. Verweise auf env und matrix werden im selben Workflow nachgesehen."""
    if m := re.search(r"\$\{\{\s*(env|matrix)\.([\w-]+)\s*\}\}", roh):
        out = []
        for z in re.finditer(rf"^[ \t-]*{re.escape(m[2])}:[ \t]*(.*(?:\n[ \t]+- .*)*)", text, re.M):
            out += [] if "${{" in z[1] else re.findall(r"\d+(?:\.\d+)*", z[1].split(" #")[0])
        return out
    return [] if "${{" in roh or re.search(r"[<>^~*]", roh) else re.findall(r"\d+(?:\.\d+)*", roh.split(" #")[0])


def verlangt(root: Path) -> dict[str, list[str]]:
    """Programm → Fassungen, mit denen GitHub Pull-Requests prüft; ohne Angabe dort die festgelegte des Projekts."""
    root, out = Path(root), {}
    for text in ghpruefung.ablaeufe(root, None):
        for m in re.finditer(r"^[ \t-]*(node|bun|php|python|go)-version:[ \t]*(.*(?:\n[ \t]+- .*)*)", text, re.M):
            out.setdefault(m[1], []).extend(_werte(m[2], text))
    for name, dateien in _DATEIEN.items():
        for d in dateien if not out.get(name) else ():
            try:
                out[name] = re.findall(r"^v?(\d+(?:\.\d+)*)", (root / d).read_text(encoding="utf-8")[:50])
            except (OSError, UnicodeDecodeError):
                continue
    if not out.get("bun"):
        try:
            pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
            out["bun"] = re.findall(r"^bun@(\d+(?:\.\d+)*)", str(pkg.get("packageManager") or "")) if isinstance(pkg, dict) else []
        except (OSError, ValueError):
            pass
    return {n: list(dict.fromkeys(v)) for n, v in out.items() if v}


def hier(name: str, root: Path) -> str:
    """Fassung auf diesem Rechner, „“ wenn das Programm fehlt. Je Programmdatei einmal gefragt."""
    exe = finde(name, root)
    if not exe:
        return ""
    try:
        s = Path(exe).stat()
        key = (exe, s.st_mtime_ns, s.st_size)
        if key not in _stand:
            r = subprocess.run([exe, *_BEFEHL[name]], capture_output=True, text=True, errors="replace", timeout=10, stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), cwd=Path(exe).parent)
            m = re.search(r"\d+\.\d+(?:\.\d+)?", r.stdout) if r.returncode == 0 else None
            _stand[key] = m[0] if m else ""
        return _stand[key]
    except (OSError, subprocess.SubprocessError):
        return ""


def _gleich(name: str, soll: str, ist: str) -> bool:
    n = 1 if name == "node" else 2
    a, b = soll.split(".")[:n], ist.split(".")[:n]
    return b[:len(a)] == a


def abweichungen(root: Path) -> list[tuple[str, str, str]]:
    """[(Programm, hier, auf GitHub)], nur wenn keine der Fassungen von GitHub hier läuft."""
    out = []
    for name, soll in verlangt(root).items():
        if (ist := hier(name, root)) and not any(_gleich(name, s, ist) for s in soll):
            out.append((NAMEN[name], ist, ", ".join(soll[:5])))
    return out


def hinweis(root: Path) -> str:
    """Zeile für die Anweisungen ans Modell; „“, wenn alles zusammenpasst."""
    if not (da := abweichungen(root)):
        return ""
    return ("\nVersions differ from GitHub: " + "; ".join(f"{n} {ist} here, {soll} there" for n, ist, soll in da)
            + ". Do not use features the version on GitHub lacks. If a check is red only on GitHub, think of this first.")
