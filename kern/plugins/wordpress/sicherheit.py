"""Unsichere und falsche Aufrufe in PHP-Dateien für WordPress, ohne PHP und ohne fremde Werkzeuge.

Gemeldet wird nur, was sich an der Stelle selbst zeigt. Alles Weitere (Escaping jeder Ausgabe, Namen, readme.txt …) prüft das
offizielle Plugin Check im echten WordPress, siehe lauf.py."""
from __future__ import annotations

import re

_STUECK = re.compile(r"""
    (?P<kommentar> /\*.*?(?:\*/|\Z) | //(?:(?!\?>)[^\n])* | \#(?!\[)(?:(?!\?>)[^\n])* )
  | (?P<html> \?>.*?(?:<\?(?:php\b|=)|\Z) )
  | (?P<heredoc> <<<[ \t]*(?P<q>['"]?)(?P<marke>[A-Za-z_]\w*)(?P=q)\r?\n.*?\n[ \t]*(?P=marke)\b )
  | (?P<text> '(?:[^'\\]|\\.)*' | "(?:[^"\\]|\\.)*" )
""", re.S | re.X)
_AUSGABE_TAG = "\x01"           # steht in der Maske für „<?=“

_WP = re.compile(r"\bABSPATH\b|\$wpdb\b|\b(?:add_action|add_filter|add_shortcode|register_rest_route|wp_enqueue_\w+|get_header|the_content)\s*\(|"
                 r"^[ \t*#/]*(?:Plugin|Theme) Name:", re.M)
_ANFRAGE = re.compile(r"\$_(?:GET|POST|REQUEST|COOKIE)\b")
_SICHER = re.compile(r"\b(?:esc_\w+|wp_kses\w*|sanitize_\w+|absint|intval|floatval|count|isset|empty|wp_json_encode|json_encode|checked|selected|disabled|"
                     r"number_format\w*|urlencode|rawurlencode|htmlspecialchars|htmlentities|md5|wp_verify_nonce|in_array|array_key_exists)\s*\(|\(\s*(?:int|float|bool)\s*\)", re.I)
_SCHREIBT = re.compile(r"\b(?:update_\w+|delete_\w+|add_(?:option|post_meta|user_meta|term_meta)|wp_(?:insert|update|delete|trash|create|set)_\w+|"
                       r"file_put_contents|unlink|move_uploaded_file)\s*\(|\$wpdb\s*->\s*(?:insert|update|delete|replace|query)\s*\(")
# Diese Namen lassen vermuten, dass eine eigene Hilfsfunktion prüft
_GEPRUEFT = re.compile(r"nonce|referer|verify|permission|authori[sz]e|check_ajax|check_access|security", re.I)


def ist_wordpress(text: str) -> bool:
    return bool(_WP.search(text))


def masken(text: str) -> tuple[str, str]:
    """→ (ohne Kommentare und HTML, zusätzlich ohne Textinhalte). Beide so lang wie das Original, Zeilen bleiben stehen."""
    leer = lambda s: re.sub(r"[^\n]", " ", s)  # noqa: E731
    start = re.search(r"<\?(?:php\b|=)", text)
    if not start:
        return leer(text), leer(text)
    a, b, i = [leer(text[:start.end() - 1]) + (_AUSGABE_TAG if start[0] == "<?=" else " ")], [], start.end()
    b.append(a[0])
    for m in _STUECK.finditer(text, start.end()):
        a.append(text[i:m.start()])
        b.append(text[i:m.start()])
        s, i = m[0], m.end()
        if m["text"] or m["heredoc"]:
            a.append(s)
            b.append(s[0] + leer(s[1:-1]) + s[-1] if m["text"] else leer(s))
        elif m["html"]:
            ende = _AUSGABE_TAG if s.endswith("<?=") else " "
            s = ";" + leer(s[1:-1]) + ende if len(s) > 1 else ";"         # „?>“ beendet die Anweisung
            a.append(s)
            b.append(s)
        else:
            a.append(leer(s))
            b.append(leer(s))
    a.append(text[i:])
    b.append(text[i:])
    return "".join(a), "".join(b)


def _ende(code: str, i: int, zeichen: str = ";") -> int:
    """Ende der Anweisung ab i oder, wenn i direkt hinter einer Klammer steht, die Stelle der schließenden."""
    tiefe = 0
    while i < len(code):
        c = code[i]
        if c in "([{":
            tiefe += 1
        elif c in ")]}":
            if not tiefe:
                return i
            tiefe -= 1
        elif c in zeichen and not tiefe:
            return i
        i += 1
    return i


def _angaben(code: str, i: int) -> list[tuple[int, int]]:
    """Angaben eines Aufrufs, i steht hinter der öffnenden Klammer."""
    out, ende = [], _ende(code, i, "")
    while i < ende:
        j = min(_ende(code, i, ","), ende)
        out.append((i, j))
        i = j + 1
    return out


def fehler(text: str) -> list[tuple[int, str]]:
    klar, code = masken(text)
    zeilen = text.split("\n")
    out: list[tuple[int, str]] = []

    def melde(pos: int, was: str) -> None:
        z = text.count("\n", 0, pos) + 1
        # Wer die Regel bewusst übergeht, hat das für PHP_CodeSniffer schon vermerkt
        if not any("phpcs:ignore" in s or "phpcs:disable" in s for s in zeilen[max(0, z - 2):z]):
            out.append((z, was))

    _ausgabe(code, melde)
    _datenbank(klar, code, melde)
    _rest(klar, code, melde)
    _handler(klar, code, melde)
    _texte(code, melde)
    return sorted(out)


def _ausgabe(code: str, melde) -> None:
    for m in re.finditer(rf"\b(?:echo|print)\b|{_AUSGABE_TAG}", code):
        satz = code[m.end():_ende(code, m.end())]
        if (a := _ANFRAGE.search(satz)) and not _SICHER.search(satz):
            melde(m.end() + a.start(), f"{a[0]} is printed without escaping (cross-site scripting). Wrap it in esc_html(), esc_attr() or esc_url().")


def _datenbank(klar: str, code: str, melde) -> None:
    for m in re.finditer(r"\$(?:this\s*->\s*)?wpdb\s*->\s*(query|get_results|get_row|get_var|get_col|prepare)\s*\(", code):
        teile = _angaben(code, m.end())
        if not teile:
            continue
        a, b = teile[0]
        sql, roh = klar[a:b], code[a:b]
        if "prepare" in roh:                                    # steht als eigener Treffer an
            continue
        if q := _ANFRAGE.search(sql):
            if m[1] == "prepare" or not _SICHER.search(roh):
                melde(a + q.start(), f"{q[0]} goes directly into the SQL text (SQL injection). Use $wpdb->prepare() with placeholders and pass the value separately.")
        # '$name' im SQL-Text ist ein Wert. {$wpdb->posts} und $tabelle ohne Anführungszeichen sind keine.
        elif q := re.search(r"""'%?\{?(\$(?!wpdb\b)\w+)[^'"]*'""", sql) if '"' in sql else None:
            melde(a + q.start(), f"{q[1]} is put into the SQL text as a value (SQL injection). Use $wpdb->prepare() with a placeholder.")
        if m[1] == "prepare":
            if len(teile) == 1 and re.fullmatch(r"""\s*(?:'[^']*'|"[^"$]*")\s*""", sql):
                melde(a, "$wpdb->prepare() gets no values, so it protects nothing and WordPress logs a notice. Pass the values or call the query directly.")


def _rest(klar: str, code: str, melde) -> None:
    for m in re.finditer(r"(?<![\w>:$])register_rest_route\s*\(", code):
        teile = _angaben(code, m.end())
        if len(teile) < 3:
            continue
        a, b = teile[2]
        arg = klar[a:b]
        # Nur fest hingeschriebene Angaben; mit einer Variablen darin kann die Erlaubnis von dort kommen
        if re.match(r"\s*(?:array\s*\(|\[)", arg) and re.search(r"['\"]callback['\"]", arg) and not re.search(r"['\"]permission_callback['\"]", arg) \
                and "..." not in code[a:b] and not re.search(r"^\s*(?:array\s*\(|\[)\s*(?:\$|array_merge)", code[a:b]):
            melde(m.start(), "register_rest_route() has no permission_callback. WordPress logs an error and the route is open to everyone. "
                             "Check a capability there, or use '__return_true' if it is meant to be public.")


def _rumpf(code: str, name: str) -> str | None:
    """Code einer Funktion oder Methode dieser Datei."""
    m = re.search(rf"\bfunction\s+&?\s*{re.escape(name)}\s*\(", code)
    return _block(code, m.end()) if m else None


def _block(code: str, i: int) -> str | None:
    auf = code.find("{", _ende(code, i, ""))
    return code[auf + 1:_ende(code, auf + 1, "")] if auf >= 0 else None


def _handler(klar: str, code: str, melde) -> None:
    """Formulare und Ajax: Schreibt der Handler etwas, ohne die Herkunft der Anfrage zu prüfen, genügt ein fremder Link zum Auslösen."""
    for m in re.finditer(r"(?<![\w>:$])add_action\s*\(", code):
        teile = _angaben(code, m.end())
        if len(teile) < 2:
            continue
        hook = re.fullmatch(r"\s*['\"]((?:wp_ajax|admin_post)_[\w-]+)['\"].*", klar[slice(*teile[0])], re.S)
        if not hook:
            continue
        ruf = klar[slice(*teile[1])]
        if f := re.match(r"\s*(?:static\s+)?function\s*\(", code[slice(*teile[1])]):
            rumpf = _block(code, teile[1][0] + f.end())
        elif n := re.fullmatch(r"\s*(?:['\"](\w+)['\"]|(?:array\s*\(|\[)\s*(?:\$this|__CLASS__|self::class|static::class)\s*,\s*['\"](\w+)['\"]\s*,?\s*[)\]])\s*", ruf):
            rumpf = _rumpf(code, n[1] or n[2])
        else:
            rumpf = None
        if rumpf and _SCHREIBT.search(rumpf) and not _GEPRUEFT.search(rumpf):
            melde(m.start(), f"The handler for {hook[1]} changes data without checking a nonce (cross-site request forgery). Call check_ajax_referer() or "
                             "check_admin_referer() first, and current_user_can() for the right to do it.")


def _texte(code: str, melde) -> None:
    for m in re.finditer(r"(?<![\w>:$])(?:__|_e|esc_html__|esc_html_e|esc_attr__|esc_attr_e)\s*\(\s*(\$\w+)", code):
        melde(m.start(), f"{m[1]} is passed to a translation function. Translation tools only find fixed texts, so use a literal text with placeholders and sprintf().")
