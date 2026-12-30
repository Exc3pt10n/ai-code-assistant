"""Vor einem Pull-Request prüfen, was GitHub gleich prüft.

Gesehen 29.12.2026: Ein Pull-Request wurde rot, weil die neue Version fehlte, ein anderer wegen einer Sicherheitslücke in einem Paket.
Beides war vorher auf dem PC erkennbar, kostete aber je eine Runde Nachbessern.

Aus den Workflows liest die App nur, OB etwas geprüft wird. Ein Befehl daraus läuft nie: `npm audit` setzt sie aus bekannten Angaben
selbst zusammen."""
from __future__ import annotations

import re
from pathlib import Path

from . import github as gh

MAX_ABLAEUFE = 20
MAX_FREMDE = 5                  # wiederverwendete Workflows aus anderen Repositorys
_NUTZT = re.compile(r"^\s*uses:\s*['\"]?(?:\./|([\w.-]+/[\w.-]+)/)(\.github/workflows/[\w.-]+\.ya?ml)(?:@([\w./-]+))?", re.M)
_AUDIT = re.compile(r"\bnpm audit\b(?! +(?:fix|signatures))([^\n|&;]*)([^\n]*)")
_ANGABE = re.compile(r"--(?:omit[= ](?:dev|optional|peer)|production|only[= ]prod(?:uction)?|audit-level[= ](?:low|moderate|high|critical))(?![\w-])")


def _ohne_kommentare(text: str) -> str:
    return "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))


def ablaeufe(root: Path, g) -> list[str]:
    """Texte der Workflows, die bei Pull-Requests laufen, samt den wiederverwendeten. g None: nur die aus diesem Projekt."""
    ordner = Path(root) / ".github" / "workflows"
    out: list[str] = []
    try:
        dateien = sorted(p for p in ordner.iterdir() if p.suffix in (".yml", ".yaml") and p.is_file())[:MAX_ABLAEUFE]
    except OSError:
        return out

    def lies(p: Path) -> str:
        try:
            return _ohne_kommentare(p.read_text(encoding="utf-8", errors="replace")[:200_000])
        except OSError:
            return ""
    offen = [t for p in dateien if re.search(r"\bpull_request\b", t := lies(p))]
    gesehen: set[tuple] = set()
    while offen:
        text = offen.pop(0)
        out.append(text)
        for repo, pfad, ref in _NUTZT.findall(text):
            if (repo, pfad) in gesehen or len(gesehen) >= MAX_FREMDE:
                continue
            gesehen.add((repo, pfad))
            if not repo:
                if len(out) <= MAX_ABLAEUFE and (t := lies(Path(root) / pfad)) and t not in out + offen:
                    offen.append(t)
                continue
            if g is None:
                continue
            try:
                out.append(_ohne_kommentare(g.read(repo, pfad, ref).get("text") or ""))
            except (gh.GitHubError, OSError, ValueError):
                continue                    # nicht lesbar: dann prüft eben erst GitHub
    return out


def _schritt(text: str, stelle: int) -> str:
    """Der Schritt des Workflows („- name: …“), in dem diese Stelle steht."""
    anfang = max((m.start() for m in re.finditer(r"^\s*- ", text[:stelle + 1], re.M)), default=0)
    ende = re.search(r"^\s*- ", text[stelle:], re.M)
    return text[anfang:stelle + ende.start() if ende else len(text)]


def audit_befehl(root: Path, texte: list[str]) -> str | None:
    """`npm audit` mit den Angaben aus dem Workflow, wenn ein Pull-Request daran scheitern kann."""
    if not (Path(root) / "package-lock.json").is_file():
        return None
    for text in texte:
        for m in _AUDIT.finditer(text):
            schritt = _schritt(text, m.start())
            if "|| true" in m[2] or "||true" in m[2] or re.search(r"continue-on-error:\s*true", schritt):
                continue
            angaben = [x[0].replace(" ", "=") for x in _ANGABE.finditer(m[1])]
            if "--audit-level" in m[1] and not any(x.startswith("--audit-level") for x in angaben):
                angaben.append("--audit-level=high")            # Stufe steht in einer Variablen
            return " ".join(["npm audit", *angaben])
    return None


def luecken(ausgabe: str) -> bool:
    """Hat `npm audit` Lücken gemeldet? Ohne Netz oder ohne npm scheitert der Befehl auch, das zählt nicht."""
    return bool(re.search(r"\b[1-9]\d* (?:[\w,() ]+ )?vulnerabilit", ausgabe))
