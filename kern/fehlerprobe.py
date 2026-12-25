"""Eingebaute Fehler für Sprachen mit geschweiften Klammern (Beweisprüfung, Teil 3): JavaScript, TypeScript, PHP, C#, Go, Java.

Python zerlegt beweis.py mit ast. Hier genügt ein Zerleger in Wörter und Zeichen: Er weiß, was Text, Kommentar und regulärer
Ausdruck ist, und verfälscht nur einzelne Zeichen außerhalb davon. Ob das Ergebnis noch übersetzt, zeigt erst der Testlauf;
beweis.py zählt eine Verfälschung deshalb nur, wenn die Tests danach wirklich gelaufen sind.

Was sich nicht sicher zerlegen lässt, bleibt unverändert. Funktionen, die löschen, senden, Programme starten oder eine Datenbank
ansprechen, werden wie bei Python ausgelassen."""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass

SPRACHEN = {".js": "js", ".mjs": "js", ".cjs": "js", ".jsx": "js", ".ts": "js", ".mts": "js", ".cts": "js", ".tsx": "js",
            ".php": "php", ".cs": "cs", ".go": "go", ".java": "java"}
UEBERSETZT = {"cs", "go", "java"}           # vor jedem Testlauf wird neu gebaut

_SQL = r"\bDROP\s+TABLE|\bTRUNCATE\b|\bDELETE\s+FROM|\bINSERT\s+INTO|\bUPDATE\s+\S+\s+SET\b"
_HEIKEL = {k: re.compile(v + "|" + _SQL, re.I) for k, v in {
    "js": r"\b(unlink\w*|rm|rmSync|rmdir\w*|rimraf|truncate\w*|child_process|spawn\w*|fork|execSync|execFile\w*|execa)\b|"
          r"\bprocess\s*\.\s*(exit|kill)|\b(fetch|axios|XMLHttpRequest|WebSocket|sendBeacon|nodemailer|sendMail)\b|"
          r"\bhttps?\s*\.\s*(get|request)|\b(net|dgram|tls)\s*\.\s*\w+|\$\s*\.\s*(ajax|get|post)\b|"
          r"\b(mysql2?|mongoose|deleteMany|deleteOne|dropTable|dropDatabase)\b|\.\s*(query|destroy)\s*\(",
    "php": r"\b(unlink|rmdir|exec|shell_exec|system|passthru|proc_open|popen|pcntl_\w+|curl_\w+|fsockopen|stream_socket_\w+|"
           r"mail|wp_mail|wp_remote_\w+|wp_safe_remote_\w+|wp_delete_\w+|wp_trash_\w+|delete_\w+|mysqli\w*|PDO|wpdb|Guzzle\w*|"
           r"ftp_\w+|ssh2_\w+|WP_Filesystem|SoapClient)\b|https?://|->\s*(delete|query|exec|execute)\s*\(|`",
    "cs": r"\.\s*(Delete\w*|Kill)\s*\(|\bProcess\b|\b(HttpClient|WebRequest|WebClient|TcpClient|UdpClient|Socket|SmtpClient|"
          r"ExecuteNonQuery\w*|ExecuteDelete\w*|ExecuteUpdate\w*|SaveChanges\w*|Registry|RegistryKey|DllImport|LibraryImport)\b|"
          r"\b\w*(Connection|Command)\b\s*\(|\.\s*(Get|Post|Put|Send|Patch)Async\s*\(|\bEnvironment\s*\.\s*(Exit|FailFast)",
    "go": r"\bos\s*\.\s*(Remove\w*|Truncate|Exit|StartProcess)|\bexec\s*\.\s*\w+|\b(http|net|smtp|syscall|sql|rpc|grpc)\s*\.\s*\w+|"
          r"\.\s*(Exec|ExecContext|Truncate|Kill)\s*\(",
    "java": r"\bdelete\w*\s*\(|\b(ProcessBuilder|getRuntime|HttpClient|HttpURLConnection|openConnection|Socket|Transport|"
            r"DriverManager|executeUpdate|executeBatch|RestTemplate|WebClient|JdbcTemplate|EntityManager)\b|\.\s*execute\s*\(|"
            r"\bSystem\s*\.\s*exit"}.items()}
_MELDUNG = re.compile(r"\b(console|log\w*|warn\w*|debug|trace|info|print\w*|echo|error_log|Fprint\w*|Sprint\w*|WriteLine)\s*[.(]|"
                      r"\becho\b", re.I)
_BEHAELTER = {"class", "interface", "namespace", "enum", "struct", "trait", "record", "module"}
_WORTE = {"return", "case", "typeof", "in", "of", "instanceof", "new", "delete", "void", "throw", "else", "do", "await", "yield",
          "is", "as", "and", "or", "not", "print", "echo", "if", "while", "for", "foreach", "switch", "goto", "break", "continue",
          "const", "let", "var", "using", "import", "export", "default", "package", "func", "function", "go", "defer", "range"}
_UMKEHR = {"===": "!==", "!==": "===", "==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}
_RECHNEN = {"+": "-", "-": "+", "*": "/", "/": "*"}
_OPS = sorted("=== !== **= <<= >>= &&= ||= ??= ... <=> => == != <= >= && || ?? ++ -- += -= *= /= %= .= -> :: ?. << := **".split(),
              key=len, reverse=True)
_OP = re.compile("|".join(map(re.escape, _OPS)) + r"|[^\w\s]")
_LEER = re.compile(r"\s+")
_KOMMENTAR = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_ZAHL = re.compile(r"\d[\w]*(?:\.\d\w*)?")
_NAME = re.compile(r"[^\W\d]\w*")
_REGEX = re.compile(r"/(?![/*])(?:[^\\/\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/\w*")
_EINFACH = {q: re.compile(rf"{q}(?:[^{q}\\\n]|\\.)*{q}") for q in "\"'"}
_MEHRZEILIG = {q: re.compile(rf"{q}(?:[^{q}\\]|\\.)*{q}", re.S) for q in "\"'"}


class Unklar(ValueError):
    """Hier kommt der Zerleger nicht sicher weiter: Die Datei bleibt, wie sie ist."""


@dataclass
class Zeichen:
    art: str                                # name | zahl | text | op
    text: str
    von: int
    bis: int
    zeile: int

    @property
    def operand(self) -> bool:
        """Kann links von einem Rechen- oder Vergleichszeichen stehen."""
        return self.art in ("zahl", "text") or (self.art == "name" and self.text.lower() not in _WORTE) or self.text in (")", "]")


def _treffer(muster: re.Pattern, s: str, i: int) -> int:
    m = muster.match(s, i)
    if not m:
        raise Unklar(i)
    return m.end()


def _ende(s: str, i: int, was: str) -> int:
    j = s.find(was, i)
    if j < 0:
        raise Unklar(i)
    return j + len(was)


def _vorlage_js(s: str, i: int) -> int:
    """Ende einer JavaScript-Vorlage `…${…}…`; i steht auf dem ersten Zeichen hinter dem Akzent."""
    while i < len(s):
        if s[i] == "\\":
            i += 2
        elif s[i] == "`":
            return i + 1
        elif s.startswith("${", i):
            tiefe, i = 1, i + 2
            while tiefe:
                if i >= len(s):
                    raise Unklar(i)
                if s[i] in "\"'":
                    i = _treffer(_EINFACH[s[i]], s, i)
                    continue
                if s[i] == "`":
                    i = _vorlage_js(s, i + 1)
                    continue
                tiefe += {"{": 1, "}": -1}.get(s[i], 0)
                i += 1
        else:
            i += 1
    raise Unklar(i)


def _text(s: str, i: int, sprache: str) -> int:
    """Ende eines Textes, der bei i beginnt; i selbst, wenn dort keiner beginnt."""
    c = s[i]
    if sprache == "cs":
        if m := re.compile(r'\$*("{3,})').match(s, i):
            return _ende(s, m.end(), m[1])
        if m := re.compile(r'(?:\$@|@\$)"').match(s, i):
            raise Unklar(i)
        if s.startswith('@"', i):
            return _treffer(re.compile(r'@"(?:[^"]|"")*"'), s, i)
        if s.startswith('$"', i):
            j = _treffer(_EINFACH['"'], s, i + 1)
            if s.count("{", i, j) != s.count("}", i, j):
                raise Unklar(i)                     # ein Text im eingesetzten Ausdruck
            return j
    if sprache == "java" and s.startswith('"""', i):
        return _ende(s, i + 3, '"""')
    if c == "`":
        return _vorlage_js(s, i + 1) if sprache == "js" else _ende(s, i + 1, "`") if sprache in ("go", "php") else i
    if c in "\"'":
        return _treffer((_MEHRZEILIG if sprache == "php" else _EINFACH)[c], s, i)
    return i


def zerlegen(s: str, sprache: str) -> list[Zeichen]:
    """Wörter und Zeichen ohne Leerraum und Kommentare (Unklar, wenn etwas nicht aufgeht)."""
    anfaenge, out, i = [0, *(m.end() for m in re.finditer("\n", s))], [], 0

    def dazu(art, bis):
        out.append(Zeichen(art, s[i:bis], i, bis, bisect_right(anfaenge, i)))
    if sprache == "php":
        i = _php_anfang(s, 0)
    while i < len(s):
        c = s[i]
        if m := _LEER.match(s, i):
            i = m.end()
        elif sprache == "php" and s.startswith("?>", i):
            i = _php_anfang(s, i + 2)
        elif sprache == "php" and c == "#" and not s.startswith("#[", i):
            i = _treffer(re.compile(r"#.*?(?=\?>|\n|\Z)"), s, i)
        elif sprache == "php" and s.startswith("//", i):
            i = _treffer(re.compile(r"//.*?(?=\?>|\n|\Z)"), s, i)
        elif sprache == "php" and s.startswith("<<<", i):
            m = re.compile(r"<<<[ \t]*([\"']?)(\w+)\1[ \t]*\n").match(s, i)
            schluss = m and re.compile(rf"^[ \t]*{m[2]}\b", re.M).search(s, m.end())
            if not schluss:
                raise Unklar(i)
            dazu("text", schluss.end())
            i = schluss.end()
        elif sprache in ("cs", "js") and c == "#" and s[anfaenge[bisect_right(anfaenge, i) - 1]:i].strip() == "":
            i = _treffer(re.compile(r"#[^\n]*"), s, i)                 # #if, #region, #!/usr/bin/env node
        elif s.startswith("/*", i) or s.startswith("//", i):
            i = _treffer(_KOMMENTAR, s, i)
        elif (j := _text(s, i, sprache)) > i:
            dazu("text", j)
            i = j
        elif m := _ZAHL.match(s, i):
            dazu("zahl", m.end())
            i = m.end()
        elif m := _NAME.match(s, i + (c in "$@")):
            dazu("name", m.end())
            i = m.end()
        elif sprache == "js" and c == "/" and not (out and out[-1].operand):
            j = _treffer(_REGEX, s, i)
            dazu("text", j)
            i = j
        else:
            m = _OP.match(s, i)
            dazu("op", m.end())
            i = m.end()
    return out


def _php_anfang(s: str, i: int) -> int:
    m = re.compile(r"<\?(?:php\b|=)", re.I).search(s, i)
    return m.end() if m else len(s)


# ---------------------------------------------------------------- was unberührt bleibt
def _bloecke(z: list[Zeichen]) -> list[tuple[int, int, bool]]:
    """(erstes, letztes Zeichen, Behälter?) je Paar geschweifter Klammern, der Kopf zählt mit. Behälter sind Klassen und
    Objekte: Ihr Inhalt besteht aus eigenen Funktionen."""
    out, offen, kopf = [], [], 0
    for i, t in enumerate(z):
        if t.art != "op":
            continue
        if t.text == "{":
            worte = [x.text for x in z[kopf:i]]
            vor_klammer = worte[:worte.index("(")] if "(" in worte else worte
            offen.append((kopf, bool(_BEHAELTER & set(vor_klammer)) or worte[-1:] in (["="], ["default"])))
            kopf = i + 1
        elif t.text == "}":
            if not offen:
                raise Unklar(t.von)
            von, behaelter = offen.pop()
            out.append((von, i, behaelter))
            kopf = i + 1
        elif t.text == ";":
            kopf = i + 1
    if offen:
        raise Unklar(z[-1].bis)
    return out


def _gesperrt(s: str, z: list[Zeichen], sprache: str) -> set[int]:
    """Zeilen in Funktionen, in denen ein Fehler außerhalb der Kopie etwas anrichten könnte. Steht so etwas außerhalb jeder
    Funktion, bleibt auch alles andere dort unberührt."""
    heikel = _HEIKEL[sprache]
    if sprache == "js" and "child_process" in s:
        heikel = re.compile(heikel.pattern + r"|\bexec\w*\s*\(", re.I)
    funktionen = [(z[a].von, z[b].bis, z[a].zeile, z[b].zeile) for a, b, behaelter in _bloecke(z) if not behaelter]
    zu: set[int] = set()
    rest = list(s)
    drin: set[int] = set()
    for von, bis, erste, letzte in funktionen:
        drin.update(range(erste, letzte + 1))
        if heikel.search(s, von, bis):
            zu.update(range(erste, letzte + 1))
        for i in range(von, bis):
            rest[i] = " " if rest[i] != "\n" else "\n"
    if heikel.search("".join(rest)):
        zu.update(set(range(1, s.count("\n") + 2)) - drin)
    return zu


# ---------------------------------------------------------------- mögliche Fehler
def stellen(s: str, zeilen: set[int], endung: str) -> list[tuple[int, str, int]]:
    """Wie beweis.stellen: (Zeile, neue Zeile, Rang)."""
    sprache = SPRACHEN.get(endung)
    if not sprache or "\r" in s.replace("\r\n", ""):
        return []
    try:
        z = zerlegen(s, sprache)
        zu = _gesperrt(s, z, sprache)
    except (Unklar, RecursionError):
        return []
    text, anfaenge = s.split("\n"), [0, *(m.end() for m in re.finditer("\n", s))]
    out, gesehen = [], set()

    def frei(n: int) -> bool:
        return n in zeilen and n not in zu and not _MELDUNG.search(text[n - 1])

    def dazu(t: Zeichen, bis: int, ersatz: str, rang: int = 0):
        a = anfaenge[t.zeile - 1]
        alt = text[t.zeile - 1]
        neu = alt[:t.von - a] + ersatz + alt[bis - a:]
        if neu != alt and bis - a <= len(alt) and (t.zeile, neu) not in gesehen:
            gesehen.add((t.zeile, neu))
            out.append((t.zeile, neu, rang))
    for i, t in enumerate(z):
        if not frei(t.zeile):
            continue
        vor, nach = z[i - 1] if i else None, z[i + 1] if i + 1 < len(z) else None
        beidseits = s[t.von - 1:t.von].isspace() and s[t.bis:t.bis + 1].isspace()
        if t.art == "op" and vor and nach and vor.operand:
            if t.text in _UMKEHR and (beidseits or t.text not in "<>"):
                dazu(t, t.bis, _UMKEHR[t.text])
                for k in (vor, nach):
                    if k.art == "zahl" and k.text.isdigit() and k.zeile == t.zeile:
                        dazu(k, k.bis, str(int(k.text) + 1))
            elif t.text in ("&&", "||"):
                dazu(t, t.bis, "||" if t.text == "&&" else "&&")
            elif t.text in _RECHNEN and beidseits and not any(x.art == "text" for x in z if x.zeile == t.zeile):
                dazu(t, t.bis, _RECHNEN[t.text])                       # neben Text hieße + Verketten
        elif t.text == "!" and nach and nach.text != "!" and (not vor or (not vor.operand and vor.text != "!")):
            dazu(t, nach.von if nach.zeile == t.zeile else t.bis, "")
        elif t.art == "name" and t.text.lower() in ("true", "false") and (sprache == "php" or t.text.islower()) \
                and not (vor and vor.text in (".", "->", "::", "?.")) and not (nach and nach.text == ":" and sprache == "js"):
            dazu(t, t.bis, "false" if t.text.lower() == "true" else "true")
        elif t.text == "return" and sprache in ("js", "php", "cs") and nach and not (vor and vor.text in (".", "yield")):
            if (ende := _anweisung(z, i, sprache)) and ende > i + 1 and nach.text.lower() not in ("null", "undefined", "default"):
                dazu(t, z[ende - 1].bis, "return default" if sprache == "cs" else "return null")
        if (not vor or vor.text in (";", "{", "}")) and nach and nach.art == "op" and t.art == "name" and nach.text not in (":", "{", "=>") \
                and (t.text not in _WORTE):
            ende = _anweisung(z, i, sprache)
            if ende and z[ende].text == ";":
                dazu(t, z[ende - 1].bis, "", 1)
        elif t.text == "throw" and sprache != "go" and (ende := _anweisung(z, i, sprache)) and z[ende].text == ";":
            dazu(t, z[ende - 1].bis, "", 1)
    return out


def _anweisung(z: list[Zeichen], i: int, sprache: str) -> int | None:
    """Stelle hinter der Anweisung, die bei i beginnt, wenn sie ganz in ihrer Zeile steht."""
    tiefe = 0
    for j in range(i, len(z)):
        t = z[j]
        if t.zeile != z[i].zeile:
            # Ohne Semikolon (JavaScript): Das nächste Zeichen darf die Anweisung nicht fortsetzen
            return j if tiefe == 0 and sprache == "js" and (t.art == "name" and t.text not in ("in", "instanceof", "of")
                                                            or t.text in ("}", "@")) and z[j - 1].text not in _OPS else None
        if t.text in ("(", "[", "{"):
            tiefe += 1
        elif t.text in (")", "]", "}"):
            if tiefe == 0:
                return j if t.text == "}" else None
            tiefe -= 1
        elif t.text == ";" and tiefe == 0:
            return j if s_ende_gleich(z, j) else None
    return None


def s_ende_gleich(z: list[Zeichen], j: int) -> bool:
    return "\n" not in z[j - 1].text                # ein mehrzeiliger Text davor hielte die Zeile nicht zusammen
