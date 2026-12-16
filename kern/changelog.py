"""Änderungsliste (CHANGELOG.md) lesen – für „Was ist neu“ und die Release-Notizen auf GitHub."""
from __future__ import annotations

import re
from pathlib import Path

# Im Quellcode und in der Installation liegt CHANGELOG.md neben dem Paketordner „kern“
PATH = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEAD = re.compile(r"^## \d+(?:\.\d+)*\b")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_DATE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$")


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:3]) or (0,)


def sections(text: str | None = None) -> list[dict]:
    """[{"version", "bis", "datum", "text"}], neueste zuerst. „## 0.1.30 – 0.1.41“ ist ein Bereich."""
    if text is None:
        try:
            text = PATH.read_text(encoding="utf-8")
        except OSError:
            return []
    out: list[dict] = []
    cur = None
    for line in text.splitlines():
        m = _HEAD.match(line.strip())
        if m:
            parts = [x.strip() for x in line.strip()[3:].split("–")]
            first = parts[0]
            rest = parts[1:]
            if rest and _VERSION.match(rest[0]) and not _DATE.match(rest[0]):   # Bereich „0.1.30 – 0.1.41“
                cur = {"version": rest[0], "von": first, "datum": " – ".join(rest[1:]), "lines": []}
            else:                                                              # „0.2.0 – 16.12.2026“
                cur = {"version": first, "von": first, "datum": " – ".join(rest), "lines": []}
            out.append(cur)
        elif cur is not None:
            if line.startswith("  ") and line.strip() and cur["lines"] and cur["lines"][-1].lstrip().startswith("- "):
                cur["lines"][-1] += " " + line.strip()       # umbrochener Listenpunkt → eine Zeile
            else:
                cur["lines"].append(line)
    return [{"version": s["version"], "von": s["von"], "datum": s["datum"],
             "text": "\n".join(s["lines"]).strip()} for s in out]


def newer_than(seen: str, current: str, text: str | None = None, limit: int = 3) -> list[dict]:
    """Abschnitte nach Version `seen` bis einschließlich `current` (für „Was ist neu“)."""
    out = [s for s in sections(text) if _key(seen) < _key(s["version"]) <= _key(current)]
    return out[:limit]


def notes_for(version: str, text: str | None = None) -> str:
    """Text des Abschnitts einer Version (für die Release-Notizen); leer, wenn es keinen gibt."""
    for s in sections(text):
        if s["version"] == version and s["von"] == version:
            return s["text"]
    return ""


if __name__ == "__main__":      # python -m kern.changelog 0.2.0 → Release-Notizen
    import sys
    print(notes_for(sys.argv[1]))
