"""Schreibt AICA-LAUFZEIT.json: welches Python und welche Pakete ein Release braucht.

Aufruf im Projektordner: python3 .github/scripts/laufzeit.py > AICA-LAUFZEIT.json
Die Datei liegt jedem Release bei und steht in SHA256SUMS.txt, ist also von der Unterschrift des Herausgebers
mit abgedeckt. AICA vergleicht sie mit der eigenen Installation; passt etwas nicht, bietet die App das
Installationsprogramm an, statt nur den Programmcode zu tauschen.
"""
import json
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]


def _nr(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v))


def laufzeit(root: Path = WURZEL) -> dict:
    ps1 = (root / "installer" / "build.ps1").read_text(encoding="utf-8")
    m = re.search(r'\$PyVersion\s*=\s*"([\d.]+)"', ps1)
    if not m:
        raise SystemExit("installer/build.ps1 nennt keine $PyVersion")
    python = m.group(1)
    pakete: dict[str, str] = {}
    lock = (root / "installer" / "requirements.lock").read_text(encoding="utf-8")
    for name, ver in re.findall(r"^([A-Za-z0-9_.-]+)==([\w.]+)", lock, re.M):
        if name not in pakete or _nr(ver) > _nr(pakete[name]):
            pakete[name] = ver
    return {"python": python, "reihe": ".".join(python.split(".")[:2]), "pakete": dict(sorted(pakete.items()))}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(json.dumps(laufzeit(), ensure_ascii=False, indent=1))
