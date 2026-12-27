"""Was aus einer Antwort darf die App selbst in eine Datei übernehmen?

Kleine Modelle zeigen Code oft nur im Chat, statt ihn zu schreiben; dann speichert die App ihn. Gesehen 27.12.2026: Ein
Nutzer wollte einen Text zum Kopieren, und die App überschrieb mit dem Markdown-Block der Antwort eine JavaScript-Datei.

Darum gilt hier:
* Text zum Lesen oder Kopieren kommt nur in eine Datei, wenn der Auftrag eine Textdatei verlangt.
* Ein Block kommt nur in eine Datei seiner eigenen Sprache. Ohne Angabe der Sprache muss der Inhalt zur Datei passen."""
from __future__ import annotations

import re
from typing import NamedTuple

_I = re.IGNORECASE


# ---------- Codeblöcke finden ----------
class Block(NamedTuple):
    start: int      # Stelle der öffnenden Zeichen ```
    ende: int       # Stelle hinter den schließenden
    lang: str
    code: str


MARKDOWN = {"markdown", "md", "mdx"}
_AUF = re.compile(r"(?P<vor>[^`\n]*)(?P<marke>`{3,})(?P<info>[^`\n]*)$")
_NUR_ZAUN = re.compile(r"\s*(`{3,})\s*$")


def _innen_auf(zeilen: list[str], j: int) -> bool:
    """Öffnet die Zeile ``` ohne Sprache in einem Markdown-Block einen inneren Block (statt den äußeren zu schließen)?

    Davor steht dann eine Leerzeile oder ein Doppelpunkt, dahinter gleich der Inhalt, und es folgt noch ein Ende."""
    davor, danach = zeilen[j - 1].strip(), zeilen[j + 1].strip() if j + 1 < len(zeilen) else ""
    return ((not davor or davor.endswith(":")) and bool(danach) and not _NUR_ZAUN.match(danach)
            and any(_NUR_ZAUN.match(z) for z in zeilen[j + 2:]))


def bloecke(text: str) -> list[Block]:
    """Abgeschlossene Codeblöcke. Ein Markdown-Block darf selbst Codeblöcke enthalten und endet erst mit seinem eigenen Ende."""
    zeilen = text.split("\n")
    ab, n = [], 0
    for z in zeilen:
        ab.append(n)
        n += len(z) + 1
    out, i = [], 0
    while i < len(zeilen):
        m = _AUF.match(zeilen[i].rstrip("\r"))
        # „Text: ```js“ mitten in der Zeile zählt nur mit Sprache
        if not m or m["vor"].strip() and not re.match(r"[\w+#.-]+\s*$", m["info"]):
            i += 1
            continue
        lang = re.match(r"[\w+#.-]*", m["info"].strip()).group(0).lower()
        marke, innen, zu = len(m["marke"]), 0, None
        for j in range(i + 1, len(zeilen)):
            z = zeilen[j].rstrip()
            nur = _NUR_ZAUN.match(z)
            if lang in MARKDOWN:
                # Dieselbe Regel wie markdownEnde() in ui/markdown.js: Anzeige und Speichern müssen dasselbe sehen
                zaun = nur or re.match(r"\s*(`{3,})[^`]+$", z)
                if not zaun or len(zaun[1]) < marke:
                    continue
                if not nur or not innen and _innen_auf(zeilen, j):
                    innen += 1
                elif innen:
                    innen -= 1
                else:
                    zu = (j, ab[j] + nur.end(1), "")
                    break
            elif nur and len(nur[1]) >= marke:
                zu = (j, ab[j] + nur.end(1), "")
                break
            elif z.endswith("`" * marke) and "`" not in (rest := z[:-marke]):
                zu = (j, ab[j] + len(z), rest + "\n")        # „}```“: Ende direkt hinter dem Code
                break
        if zu is None:
            if lang in MARKDOWN:
                break                   # noch nicht fertig: Codeblöcke darin sind Teil des Textes
            i += 1
            continue
        j, ende, rest = zu
        code = "".join(z + "\n" for z in zeilen[i + 1:j]) + rest
        out.append(Block(ab[i] + m.start("marke"), ende, lang, code))
        i = j + 1
    return out


def ohne_bloecke(text: str) -> str:
    out, prev = [], 0
    for b in bloecke(text):
        out.append(text[prev:b.start])
        prev = b.ende
    return " ".join(out + [text[prev:]])


# ---------- Passt der Block zur Datei? ----------
_TEXT_SPRACHEN = MARKDOWN | {"text", "txt", "plain", "plaintext", "rst", "asciidoc", "adoc"}
_TEXT_ENDUNGEN = {".md", ".markdown", ".mdx", ".txt", ".rst", ".adoc"}
_TEXT_NAMEN = {"readme", "changelog", "license", "licence", "notice", "authors", "contributing", "todo"}
_LISTEN = re.compile(r"(?:requirements[\w.-]*|constraints|robots|cmakelists)\.txt", _I)      # .txt, aber kein Text zum Lesen

# Zusammengehörige Endungen: Modelle nennen TypeScript oft „js“ und eine .yml „yaml“
_FAMILIEN = [set(f.split()) for f in (
    ".py .pyi .pyw", ".js .mjs .cjs .jsx .ts .mts .cts .tsx", ".html .htm .xhtml .vue .svelte", ".css .scss .sass .less",
    ".json .jsonc .json5 .webmanifest", ".yaml .yml", ".toml .ini .cfg .conf .properties .env", ".sh .bash .zsh",
    ".ps1 .psm1 .psd1", ".bat .cmd", ".vba .bas .cls .frm .vbs .vb", ".c .h .cc .cpp .cxx .hpp .hh", ".php .phtml .inc",
    ".kt .kts", ".cs .csx", ".abap .asddls .asbdef .asdcls",
    ".sql .hdbprocedure .hdbfunction .hdbtablefunction .hdbview .hdbtable",
    ".xml .svg .xsd .xsl .xslt .xaml .csproj .vbproj .props .targets .config .resx .plist")]
_WEITERE = {"python3": ".py", "py3": ".py", "node": ".js", "nodejs": ".js", "ecmascript": ".js", "javascriptreact": ".jsx",
            "typescriptreact": ".tsx", "pwsh": ".ps1", "golang": ".go", "zsh": ".sh", "dosbatch": ".bat", "visualbasic": ".vb",
            "tsql": ".sql", "t-sql": ".sql", "plsql": ".sql", "pl/sql": ".sql", "mysql": ".sql", "postgresql": ".sql",
            "postgres": ".sql", "pgsql": ".sql", "sqlite": ".sql", "sqlscript": ".sql", "hana": ".sql", "h": ".h", "dotenv": ".env"}


def _endung(rel: str) -> str:
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return "." + name.rsplit(".", 1)[-1] if "." in name else ""


def ist_textdatei(rel: str) -> bool:
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if _LISTEN.fullmatch(name):
        return False
    return _endung(name) in _TEXT_ENDUNGEN or name in _TEXT_NAMEN


_FUELLWORT = re.compile(r"\b(?:der|die|das|den|dem|und|ist|sind|nicht|ein|eine|einen|einer|wird|werden|mit|für|auf|zu|von|sich|"
                        r"the|this|that|of|are|to|be|which|an|it)\b", _I)


def ist_fliesstext(code: str) -> bool:
    """Liest sich der Block ohne Sprachangabe wie ein Text und nicht wie Code?"""
    zeilen = [z.strip() for z in code.splitlines() if z.strip()]
    if any(re.fullmatch(r"\|?(?:\s*:?-{3,}:?\s*\|)+(?:\s*:?-{3,}:?\s*)?", z) for z in zeilen):
        return True         # Markdown-Tabelle
    saetze = 0
    for z in zeilen:
        rein = re.sub(r"`[^`]*`|\([^()]*\)", " ", z)
        if not re.match(r"#(?!#)|//|/\*|\*(?!\*|\s)|--|['\"]", z) and not re.search(r"[{};=<>]", rein) \
                and len(re.findall(r"[^\W\d_]{2,}", rein)) >= 5 \
                and len({w.lower() for w in _FUELLWORT.findall(rein)}) >= 2:
            saetze += 1
    return bool(zeilen) and saetze >= 0.4 * len(zeilen)


def ist_text(lang: str, code: str) -> bool:
    return lang in _TEXT_SPRACHEN or not lang and ist_fliesstext(code)


def _verwandt(alt: str, code: str) -> bool:
    """Ist der Block eine Fassung dieser Datei? Gleicher Anfang oder ein Viertel gemeinsame Zeilen."""
    a, b = ([z.strip() for z in t.splitlines() if z.strip()] for t in (alt, code))
    if not a or not b or a[0].lower() == b[0].lower():
        return True
    kurz = min(len(set(a)), len(set(b)))
    return len(set(a) & set(b)) >= max(1, 0.25 * kurz)


def darf_in_datei(lang: str, code: str, rel: str, endungen: dict[str, str], textdatei: bool, alt: str | None = None) -> bool:
    """Darf die App den Block selbst nach rel schreiben? alt: bisheriger Inhalt, textdatei: verlangt der Auftrag eine?"""
    text = ist_text(lang, code)
    if ist_textdatei(rel):
        return textdatei and (text or not lang) and (alt is None or _verwandt(alt, code))
    ext = _endung(rel)
    if _LISTEN.fullmatch(rel.replace("\\", "/").rsplit("/", 1)[-1]):
        return lang in _TEXT_SPRACHEN | {"", "cmake", "ini"} - MARKDOWN and not ist_fliesstext(code)
    if text:
        return False
    if not lang:
        return alt is None or len(alt.strip().splitlines()) <= 3 or _verwandt(alt, code)
    if not ext:
        return lang in endungen or lang in _WEITERE or lang == rel.rsplit("/", 1)[-1].lower()
    von = endungen.get(lang) or _WEITERE.get(lang) or "." + lang
    return von == ext or any(von in f and ext in f for f in _FAMILIEN)


# ---------- Was verlangt der Auftrag? ----------
_KOPIEREN = re.compile(
    r"\b(?:zum\s+(?:raus|heraus)?kopieren(?=\s*(?:[.!?,)]|$|\n))|(?:heraus|raus)?kopieren\s+(?:kann|könnte|können|möchte|will)\b|"
    r"kopierbar\w*|copy[- ]?(?:and[- ]?)?paste\w*|copy[- ]?pastable|copyable|"
    r"(?:so\s+(?:that\s+)?|can\s+|could\s+)i\s+(?:can\s+)?copy|for\s+me\s+to\s+copy|to\s+copy(?=\s*(?:[.!?,)]|$|\n)))", _I)
_IN_DATEI = re.compile(
    r"\b[\w-]+\.(?:md|markdown|mdx|txt|rst|adoc)\b|\b(?:readme|changelog|contributing)\b|\bspeicher\w*|\bsave\b|"
    r"\b(?:als|in|into|as|to)\s+(?:(?:eine?r?|die|der|a|the|new|neue\w*)\s+){0,2}(?:[\w-]+[- ])?(?:datei|file)\b|"
    r"\b(?:erstell\w*|leg\w*|schreib\w*|create|write|add|make)\s+(?:(?:mir|bitte|eine?|neue|me|a|new)\s+){0,3}(?:[\w-]+[- ])?(?:datei|file)\b", _I)
_TEXT_WUNSCH = re.compile(
    r"\b(?:schreib\w*|erstell\w*|formulier\w*|verfass\w*|entwirf\w*|generier\w*|mach\w*|gib|write|draft|compose|create|generate|give)\b"
    r"[^.?!\n]{0,60}?(?<![\w-])(?:(?:pr|pull[- ]?request|commit|issue|release|reddit|begleit)[- ]?)?"
    r"(?:texte?s?|beschreibung|nachricht|e?-?mail|anschreiben|beitrag|post|ankündigung|message|description|announcement|notes)\b", _I)
_IM_PROGRAMM = re.compile(
    r"\b\w*(?:funktion|methode|klasse|skript|programm|seite|formular|feld|button|knopf|tabelle|komponente|dialog|fenster|menü|endpunkt|"
    r"oberfläche|modul)\w*|\b(?:functions?|methods?|class(?:es)?|scripts?|programs?|apps?|pages?|forms?|fields?|tables?|components?|"
    r"windows?|endpoints?|api|tests?|code|handler|server|client|report)\b", _I)
_CODEDATEI = re.compile(r"\b[\w-]+\.(?!(?:md|markdown|mdx|txt|rst|adoc)\b)[a-z][a-z0-9]{0,4}\b", _I)


def will_kopieren(auftrag: str) -> bool:
    """„So, dass ich es kopieren kann“: Die Antwort gehört in den Chat, was auch immer darin steht."""
    return bool(_KOPIEREN.search(auftrag)) and not _IN_DATEI.search(auftrag)


def will_textdatei(auftrag: str) -> bool:
    return bool(_IN_DATEI.search(auftrag)) and not _KOPIEREN.search(auftrag)


def textdatei_name(auftrag: str) -> str | None:
    """Name der Textdatei, die der Auftrag nennt („README“ ohne Endung heißt README.md)."""
    m = re.search(r"(?<![\w./\\-])((?:[\w-]+/)*[\w-]+\.(?:md|markdown|mdx|txt|rst|adoc))\b", auftrag, _I)
    if m:
        return m.group(1)
    m = re.search(r"\b(readme|changelog|contributing)\b", auftrag, _I)
    return m.group(1).upper() + ".md" if m else None


def will_nur_text(auftrag: str) -> bool:
    """Ein Text für den Nutzer selbst („Text für den Pull Request“): kein Code und keine Datei?"""
    if will_kopieren(auftrag):
        return True
    return bool(_TEXT_WUNSCH.search(auftrag)) and not (
        _IN_DATEI.search(auftrag) or _IM_PROGRAMM.search(auftrag) or _CODEDATEI.search(auftrag))
