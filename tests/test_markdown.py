"""Antworten im Chat: Tabellen, Listen, Zitate und Farben im Code (kern/ui/markdown.js)."""
import json
import re

import pytest
from test_sicher_anzeige import _node


def md(text, offen=False):
    return _node(f"md({json.dumps(text)}, {json.dumps(offen)})")


def tabelle(h):
    """Zellen als Text, Zeile für Zeile."""
    return [[re.sub(r"<[^>]+>", "", z) for z in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r)] for r in re.findall(r"<tr>(.*?)</tr>", h)]


# ---------------------------------------------------------------- Tabellen
def test_table():
    h = md("Vorher\n| Bereich | Wert |\n|:--|--:|\n| **a** | `x` |\n| b | 2 |\nNachher")
    assert h.startswith("<p>Vorher</p>") and h.endswith("<p>Nachher</p>")
    assert tabelle(h) == [["Bereich", "Wert"], ["a", "x"], ["b", "2"]]
    assert '<td class="rechts"><code>x</code></td>' in h and "<strong>a</strong>" in h


@pytest.mark.parametrize("text, erwartet", [
    ("a | b\n---|---\n1 | 2", [["a", "b"], ["1", "2"]]),                                       # ohne Rand
    ("| a | b |\n|---|---|\n| `x | y` | c \\| d |", [["a", "b"], ["x | y", "c | d"]]),          # „|“ in Code und als \|
    ("| a | b |\n|---|---|\n| `x \\| y` | z |", [["a", "b"], ["x | y", "z"]]),
    ("| a | b |\n|---|---|\n| 1 |\n| 1 | 2 | 3 |", [["a", "b", ""], ["1", "", ""], ["1", "2", "3"]]),   # nichts geht verloren
    ("| a | b |\n\n|---|---|\n\n| 1 | 2 |\n\n| 3 | 4 |", [["a", "b"], ["1", "2"], ["3", "4"]]),        # Leerzeilen dazwischen
    ("| a | b |\n|---|---|\n| | 2 |", [["a", "b"], ["", "2"]]),                                 # leere erste Zelle
])
def test_table_cells(text, erwartet):
    assert tabelle(md(text)) == erwartet


def test_two_tables_stay_apart():
    assert md("| a |\n|---|\n| 1 |\n\n| b |\n|---|\n| 2 |").count("<table>") == 2


def test_line_break_in_cell_but_no_other_tags():
    h = md("| a | b |\n|---|---|\n| x<br>y | <img src=x onerror=alert(1)> |")
    assert "x<br>y" in h and "<img" not in h and "&lt;img" in h


def test_no_table_without_separator():
    assert "<table" not in md("| nur | Text |") and "<table" not in md("a | b\nc | d")


def test_unfinished_table_never_shows_raw_lines():
    """Beim Schreiben kommt die Tabelle Zeichen für Zeichen: Von der ersten Zelle an steht dort eine Tabelle."""
    text = "| Bereich | Wert |\n|---|:--:|\n| a | `x|y` |\n| b | 2 |"
    for n, h in enumerate(_node(f"[...{json.dumps(text)}].map((_, i, a) => md(a.slice(0, i + 1).join(''), true))"), 1):
        assert h.count("<table>") == 1 and "<p>" not in h and "---" not in h, (text[:n], h)


# ---------------------------------------------------------------- Listen, Überschriften, Zitate
def test_nested_lists():
    assert md("- a\n  - b\n    1. c\n    2. d\n  - e\n- f") == \
        "<ul><li>a<ul><li>b<ol><li>c</li><li>d</li></ol></li><li>e</li></ul></li><li>f</li></ul>"
    assert md("- a\n\t- b\n- c") == "<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>"


def test_code_and_text_belong_to_the_item():
    h = md("1. a\n\n   ```\n   x\n     y\n   ```\n\n   mehr\n2. b")
    assert h.startswith("<ol><li>a<div") and "<code>x\n  y</code>" in h and h.endswith("<p>mehr</p></li><li>b</li></ol>")
    assert "<code>- x\n2. y</code>" in md("- a\n  ```\n- x\n2. y\n  ```\n- b")                  # Code nicht eingerückt


def test_headings_rules_quotes_tasks():
    assert md("#### Titel ####\n# C#") == "<h4>Titel</h4><h1>C#</h1>"
    assert md("a\n\n---\n* * *\nb") == "<p>a</p><hr><hr><p>b</p>"
    assert md("> a\n> - b\n\nc") == "<blockquote><p>a</p><ul><li>b</li></ul></blockquote><p>c</p>"
    assert md("- [ ] a\n- [x] b") == '<ul><li class="haken">☐ a</li><li class="haken">☑ b</li></ul>'
    assert md("***a*** ~~b~~") == "<p><strong><em>a</em></strong> <del>b</del></p>"


# ---------------------------------------------------------------- Code
def code(text, lang):
    return re.search(r"<pre><code>(.*)</code></pre>", md(f"```{lang}\n{text}\n```"), re.S).group(1)


@pytest.mark.parametrize("lang, text, erwartet", [
    ("python", "def f(x):  # 'a\n    return \"b\"", ['<span class="c-kw">def</span>', '<span class="c-fn">f</span>', '<span class="c-com"># &#39;a</span>|<span class="c-com"># \'a</span>', "c-str"]),
    ("c#", "int x = 1; // y", ['<span class="c-kw">int</span>', '<span class="c-num">1</span>', '<span class="c-com">// y</span>']),
    ("abap", "* Kopf\nSELECT * FROM mara. \" Ende\nWRITE 'x'.", ['<span class="c-com">\\* Kopf</span>', '<span class="c-kw">SELECT</span> \\*', "c-com\">(\"|&quot;) Ende", "c-str"]),
    ("sql", "select 'C:\\' as x -- y", ['c-str">(\'|&#39;)C:\\\\(\'|&#39;)</span> <span class="c-kw">as', "c-com"]),
    ("json", '{"a": "b"}', ['c-feld">("|&quot;)a', 'c-str">("|&quot;)b']),
    ("html", '<a href="x">t</a>', ['<span class="c-kw">&lt;a</span>', '<span class="c-feld">href</span>']),
    ("diff", "+a\n-b\n c", ['<span class="c-add">\\+a</span>', '<span class="c-del">-b</span>']),
    ("bash", "echo a#b # c", ["a#b", '<span class="c-com"># c</span>']),
])
def test_code_colours(lang, text, erwartet):
    h = code(text, lang)
    for e in erwartet:
        assert re.search(e, h), (e, h)


@pytest.mark.parametrize("lang", ["js", "py", "html", "css", "yaml", "json", "abap", "sql", "bash", "powershell", "php", "rust", "diff", "gibtsnicht", "constructor", ""])
def test_code_keeps_its_text_and_stays_escaped(lang):
    import html
    text = "<script>alert(\"x\")</script> 'don't' `a${b}` /* x\n\t# \"offen\n* <!-- c --> {k: 1} \\ $x |a| ä 😀 @@ -1\n-- <#"
    h = code(text, lang)
    assert html.unescape(re.sub(r'</?span(?: class="c-\w+")?>', "", h)) == text
    assert not re.search(r"<(?!/?span)", h)


def test_code_fences():
    assert "<code>\tx\n```\ny</code>" in md("````\n\tx\n```\ny\n````")                            # Tab und innerer Zaun bleiben
    assert md("So: ```js\nx\n```\nEnde").startswith("<p>So: </p><div") and md("So: ```js\nx\n```\nEnde").endswith("<p>Ende</p>")
    assert md("```\nx();```\nEnde").endswith("<p>Ende</p>")
    assert "<code>x</code></pre></div>" in md("```js\nx", True)                                  # noch offen


@pytest.mark.parametrize("lang", ["markdown", "md", "MDX"])
def test_markdown_block_keeps_inner_code(lang):
    innen = "Fehler:\n\n```\nTypeError\n```\n\n```js\na();\n```\n\nEnde."
    h = md(f"```{lang}\n{innen}\n```\nDanach")
    assert h.count('class="codeblock"') == 1 and f"<code>{innen}</code>" in h and h.endswith("<p>Danach</p>")
    h = md(f"```{lang}\nText\n```\n\n```\nls\n```")
    assert re.findall(r"<code>(.*?)</code>", h, re.S) == ["Text", "ls"]


def test_other_blocks_end_at_the_first_fence():
    assert re.findall(r"<code>(.*?)</code>", md("```text\na:\n```\nb\n```\nc\n```"), re.S) == ["a:", "c"]


def test_nothing_freezes():
    n = 20000
    boese = ["|" * n, "`" * n, "*" * n, "- " * n, "> " * n, "-" * n + "x", " " * n + "x", "| a " * n, "|---" * n, "```\nx```\n" * 4000, "- a\n" * n,
             "| a |\n" * n, "| a |\n|---|\n\n" * 5000, "\n" * n, "```js x`" + "a" * n, "~" * n, "- - " * n + "x", "#" * n, "# " + " #" * n,
             "".join("  " * i + "- a\n" for i in range(150)), "```js\n" + "'" * n + "\\" * n + "/*" * 5000, "```html\n" + "<a " * n, "```md\n" + "\n```\nx\n" * n, "```md\n" + "```js\n" * n, "```md\n```\n" * n, "```css\n" + "a-" * n]
    for i, ms in enumerate(_node(f"{json.dumps(boese)}.map((b) => {{ const t = performance.now(); md(b); md(b, true); return performance.now() - t; }})")):
        assert ms < 3000, (i, boese[i][:20], ms)


def test_asterisks_with_spaces_are_no_markup():
    assert md("2 * 3 * 4 und 2 ** 3 ** 4") == "<p>2 * 3 * 4 und 2 ** 3 ** 4</p>"
    assert md("*a b* **c** **Titel: **") == "<p><em>a b</em> <strong>c</strong> <strong>Titel: </strong></p>"


@pytest.mark.parametrize("text, adresse", [
    ("[x](https://a.de/B_(C))", "https://a.de/B_(C)"), ("siehe https://a.de/B_(C).", "https://a.de/B_(C)"), ("(https://a.de/b)", "https://a.de/b"),
    ("(siehe https://a.de/B_(C)).", "https://a.de/B_(C)"), ("<https://a.de/b>", "https://a.de/b"), ("\"https://a.de/b\"", "https://a.de/b"),
    ("https://a.de/'><b>", "https://a.de/"), ("https://a.de/?a=1&b=2, dann", "https://a.de/?a=1&amp;b=2"), ("**https://a.de/b**", "https://a.de/b")])
def test_addresses_end_where_they_should(text, adresse):
    h = md(text)
    assert re.findall(r'data-url="([^"]*)"', h) == [adresse], h
    assert "<b>" not in h


def test_long_addresses_do_not_freeze():
    n = 20000
    for ms in _node(f"{json.dumps(['https://a.de/' + z * n for z in ('.', ')', '(', '()', '&', '&amp;')] + ['[x](https://a.de/' + '(' * n])}"
                    ".map((b) => { const t = performance.now(); md(b); return performance.now() - t; })"):
        assert ms < 1500
