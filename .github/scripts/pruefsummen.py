"""Prüfsummen für ein Release (SHA256SUMS.txt): das Installationsprogramm und jede Datei, die der Updater ersetzt.

Aufruf im Projektordner: python3 .github/scripts/pruefsummen.py dist/AI-Code-Assistant-Setup-X.Y.Z.exe
Die Programmdateien kommen aus `git archive`, also genau so, wie GitHub sie im Quellarchiv des Tags ausliefert
(unabhängig von Zeilenenden im Arbeitsordner).
"""
import hashlib
import io
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kern.updater import _wird_aktualisiert  # noqa: E402


def zeilen(dateien: list[str], stand: str = "HEAD") -> list[str]:
    out = [f"{hashlib.sha256(Path(d).read_bytes()).hexdigest()}  {Path(d).name}" for d in dateien]
    archiv = subprocess.run(["git", "archive", "--format=zip", stand], check=True, capture_output=True).stdout
    with zipfile.ZipFile(io.BytesIO(archiv)) as z:
        out += [f"{hashlib.sha256(z.read(n)).hexdigest()}  {n}" for n in sorted(z.namelist())
                if not n.endswith("/") and _wird_aktualisiert(n)]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print("\n".join(zeilen(sys.argv[1:])))
