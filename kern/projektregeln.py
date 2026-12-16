"""Projektregeln (Sprint 5, P2): Datei `.aica/regeln.md` im Projekt.

Darin stehen Konventionen, Befehle und Verbote des Projekts in normaler Sprache. AI Code Assistant gibt sie bei jedem
Auftrag mit. Die Datei gehört dem Nutzer (sie kann mit ins Git); AI Code Assistant schlägt nur Regeln vor –
gespeichert wird erst, wenn der Nutzer zustimmt.
"""
from __future__ import annotations

import re
from pathlib import Path

REL_PATH = ".aica/regeln.md"
MAX_PROMPT_CHARS = 4000       # so viel geht ins Modell – Regeln sollen kurz sein
MAX_FILE_CHARS = 20000

TEMPLATE = """# Projektregeln

AI Code Assistant gibt diese Regeln bei jedem Auftrag in diesem Projekt mit.
Schreib sie kurz, eine Regel pro Zeile, z. B. „Tests mit `pytest -q` ausführen“ oder „Keine neuen Abhängigkeiten“.

## Regeln
"""

# Sätze im Auftrag, die nach einer dauerhaften Regel klingen
_RULE_RE = re.compile(r"\b(immer|nie|niemals|grundsätzlich|stets|ab jetzt|ab sofort|künftig|in zukunft|"
                      r"always|never|from now on)\b", re.IGNORECASE)
_NOT_RULE_RE = re.compile(r"\b(immer noch|noch immer|immer wieder|immer mehr|wie immer|fast nie|nie wieder)\b",
                          re.IGNORECASE)


def path(root) -> Path:
    return Path(root) / REL_PATH


def read(root) -> str:
    try:
        return path(root).read_text(encoding="utf-8", errors="replace")[:MAX_FILE_CHARS]
    except OSError:
        return ""


def signature(root) -> tuple[float, int] | None:
    try:
        st = path(root).stat()
        return (st.st_mtime, st.st_size)
    except OSError:
        return None


def write(root, text: str) -> None:
    text = (text or "").replace("\r\n", "\n")
    if len(text) > MAX_FILE_CHARS:
        raise ValueError(f"Die Regeln sind zu lang (höchstens {MAX_FILE_CHARS} Zeichen).")
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text.endswith("\n") or not text else text + "\n", encoding="utf-8")


def rules(text: str) -> list[str]:
    """Die eigentlichen Regeln (Aufzählungspunkte bzw. Zeilen außerhalb von Überschriften und der Erklärung)."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^(?:[-*•]|\d{1,3}[.)])\s+(.+)$", s)
        if m:
            out.append(m.group(1).strip())
    return out


def count(root) -> int:
    return len(rules(read(root)))


def prompt_block(root) -> str:
    """Abschnitt für den Systemprompt – leer, wenn es keine Regeln gibt."""
    text = read(root).strip()
    if not rules(text):
        return ""
    if len(text) > MAX_PROMPT_CHARS:
        text = text[:MAX_PROMPT_CHARS].rsplit("\n", 1)[0] + "\n[… gekürzt]"
    return ("\n\nProject rules written by the user in .aica/regeln.md. Follow them; they take precedence over your "
            "defaults (but never over safety):\n" + text)


def add(root, new_rules: list[str]) -> int:
    """Regeln anhängen (doppelte überspringen). Legt die Datei mit Vorlage an. Liefert die Zahl neuer Regeln."""
    text = read(root) or TEMPLATE
    have = {r.lower() for r in rules(text)}
    added = [r.strip() for r in new_rules if r.strip() and r.strip().lower() not in have]
    if not added:
        return 0
    if not text.endswith("\n"):
        text += "\n"
    text += "".join(f"- {r}\n" for r in added)
    write(root, text)
    return len(added)


def suggest(user_text: str, existing: str = "") -> list[str]:
    """Sätze aus dem Auftrag, die wie eine dauerhafte Regel klingen („Benutze immer Typangaben.“).

    Nur Vorschläge – der Nutzer entscheidet. Höchstens zwei, keine Fragen, keine schon vorhandenen."""
    have = {r.lower() for r in rules(existing)}
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+|\n+", user_text or ""):
        s = sent.strip().strip("-*• ").strip()
        if not (12 <= len(s) <= 200) or s.endswith("?") or "```" in s:
            continue
        if not _RULE_RE.search(s) or _NOT_RULE_RE.search(s):
            continue
        s = re.sub(r"^(bitte|und|außerdem|also)\s+", "", s, flags=re.IGNORECASE)
        s = s[0].upper() + s[1:]
        if not s.endswith((".", "!")):
            s += "."
        if s.lower() not in have and s not in out:
            out.append(s)
        if len(out) == 2:
            break
    return out
