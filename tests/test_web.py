"""Web-Plugin (kern/plugins/web): HTML, CSS, Zusammenhänge zwischen Dateien und die Ansicht in drei Breiten."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, webansicht  # noqa: E402
from kern.plugins.schnittstelle import Stand  # noqa: E402
from kern.plugins.web import PLUGIN, css, seiten, verbund  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import run_agent, settings  # noqa: E402
from test_webansicht import SeeingBackend, _result  # noqa: E402

KOPF = '<!doctype html>\n<html lang="de"><head><title>x</title><link rel="stylesheet" href="stil.css"></head><body>\n'


def _html(rumpf: str, kopf: str = KOPF) -> list[str]:
    return [t for _, t in seiten.fehler(kopf + rumpf + "\n</body></html>")]


# ---------------------------------------------------------------- CSS
@pytest.mark.parametrize("text,teil", [
    (".a { colr: red; }", 'mean "color"'), (".a { magrin: 3px; }", 'mean "margin"'), (".a { color: red\n  width: 3px; }", '";" is missing after "color"'),
    (".a { width: 20; }", "no unit"), (".a { width: 20 px }", "space before the unit"), (".a { color: #ggg }", "not a valid color"),
    (".a { .b { color: red }", 'block ".a" is never closed'), (".a {} } .b {}", "closes nothing"), ('.a { content: "x\n}', "string is never closed"),
    (".a { color red; }", '":" is missing'), ("/* offen", "comment is never closed"), (".a { width: calc(1px + 2px }", '"(" is never closed'),
    (".a { color: }", "has no value"), (".a { color: #777; background: #888 }", "hard to read")])
def test_css_mistakes(text, teil):
    funde = css.fehler(text)
    assert len(funde) == 1 and teil in funde[0][1]


@pytest.mark.parametrize("text", [
    ".a { background: url(a;b.png) no-repeat; }", '.a::after { content: "\\"}"; margin: 0 5px }', ".a { --x: { a: b }; --Eigenes: 20 }",
    "@media (min-width: 3px) { a:hover { color: red } }", ".a { color: red; &:hover { color: blue } .b { top: 0 } }", ".a { *zoom: 1; -webkit-foo: 1; neuartig: 1 }",
    ".a { line-height: 1.5; z-index: 3; flex: 1 }", "a { width: {{ breite }} px }", ".a { color: white; background: linear-gradient(red, blue) }",
    ".a:disabled { color: #aaa; background: #ccc }", ".a { background: url('data:image/svg+xml;utf8,<svg fill=\"#ggg\">') }",
    '@import url("x.css"); @charset "utf-8"; .a { grid-template-areas: "a b"\n "c d" }'])
def test_css_without_false_alarm(text):
    assert css.fehler(text) == []


def test_css_line_numbers_and_classes():
    text = "/* x\n y */\n.a,\n.b.c > .d:hover {\n  colr: red;\n}\n@keyframes k { 0% { top: 0 } }\n.w-1\\/2 { top: 0 }"
    assert css.fehler(text)[0][0] == 5
    assert css.klassen(text) == {"a": 3, "b": 3, "c": 3, "d": 3, "w-1/2": 8}


# ---------------------------------------------------------------- HTML
@pytest.mark.parametrize("text,teil", [
    ("<div><section>x</div></section>", "<section> is still open when </div>"), ("<div>x", "<div> is still open when </body>"), ("x</div>", "</div> has no matching"),
    ("<p><div>x</div></p>", "<div> cannot be inside <p>"), ('<i id="a"></i><b id="a"></b>', 'id "a" is used twice'),
    ('<div class="a" class="b"></div>', '"class" twice'), ("<div />", "does not close"), ('<img src="a.png">', "no alt text"),
    ('<input name="n" placeholder="Name">', "has no label"), ('<button class="x"><i class="icon"></i></button>', "button with class"),
    ('<a href="x"><img src="a" alt=""></a>', "link to"), ('<b style="colr: red">x</b>', 'mean "color"'), ("<style>\n.a { colr: red }</style>", 'mean "color"')])
def test_html_mistakes(text, teil):
    funde = _html(text)
    assert len(funde) == 1 and teil in funde[0]


@pytest.mark.parametrize("text", [
    "<ul><li>a<li>b</ul><table><tr><td>1<td>2<tr><td>3</table><dl><dt>a<dd>b</dl><p>a<p>b", "<ul><li>a<ul><li>b</ul><li>c</ul>",
    '<svg viewBox="0 0 1 1"><g><path d="M0"/></g><title>x</title></svg><br/><img src="a" alt="">', '<label>Name <input name="n"></label>',
    '<label for="n">Name</label><input id="n"><input type="hidden" name="x"><input type="submit">', '<button aria-label="Zu"><i class="icon"></i></button>',
    '<button id="fuellt-ein-skript"></button><a href="x"><span id="auch"></span></a>', "<script>if (a < b) { x = '</div>' }</script>",
    '<template><i id="a"></i></template><i id="a"></i>', "<mein-teil />", '<select aria-label="Art"><option>a<option>b</select>',
    '<a href="x"><svg aria-label="Start"></svg></a>', "<button><p>Text</p></button>"])
def test_html_without_false_alarm(text):
    assert _html(text) == []


@pytest.mark.parametrize("text", [
    "{% if a %}<div>{% else %}<div class='b'>{% endif %}</div>", "<?php if ($a): ?><div><?php endif ?>", "{{#if a}}<div>{{/if}}", "<% if a %></div><% end %>",
    "</main></body></html>", "<header><nav>x</nav>"])
def test_templates_and_partial_pages_are_left_alone(text):
    assert seiten.fehler(text) == []


def test_page_without_language():
    assert "lang" in _html("x", "<!doctype html><html><body>")[0]


# ---------------------------------------------------------------- Zusammenhänge
def _seite(root: Path, rumpf: str, stil: str = ".kopf { top: 0 }\n", **mehr):
    (root / "index.html").write_text(KOPF + rumpf + "</body></html>", encoding="utf-8")
    (root / "stil.css").write_text(stil, encoding="utf-8")
    for name, text in mehr.items():
        (root / name.replace("__", ".")).write_text(text, encoding="utf-8")
    return [t for _, _, t in verbund.befunde(root, Stand(root, {}))]


@pytest.mark.parametrize("rumpf,teil", [
    ('<a class="kopf" href="fehlt.html">x</a>', '"fehlt.html" does not exist'), ('<img class="kopf" src="bilder/a.png">', "expected at bilder/a.png"),
    ('<a class="kopf" href="#weg">x</a>', 'no element with the id "weg"'), ('<a class="kopf" href="zwei.html#weg">x</a>', "in zwei.html"),
    ('<img class="kopf" src="logo.PNG">', "Upper and lower case"), ('<i class="kopf"></i><i class="kopff"></i>', 'mean "kopf"'),
    ("<i></i>", 'uses the class "kopf"')])
def test_links_and_classes(tmp_path, rumpf, teil):
    (tmp_path / "logo.png").write_bytes(b"x")
    funde = _seite(tmp_path, rumpf, zwei__html="<!doctype html><html lang=de><title>x</title>")
    assert len(funde) == 1 and teil in funde[0]


@pytest.mark.parametrize("rumpf", [
    '<a class="kopf" href="https://a.b/c.html">x</a><a href="/weg/x.html">x</a><a href="mailto:a@b.c">m</a><a href="#">o</a><a href="#top">o</a><a href="#/weg">r</a>',
    '<a class="kopf" href="#ziel">x</a><b id="ziel"></b>', '<a class="kopf" href="ueber">Weg des Servers</a>', '<img class="kopf" src="dist/a.png">',
    '<i class="kopf js-klapp aus-skript stufe-rot"></i><script>x.classList.add("aus-skript"); y.className = `stufe-${art}`</script>'])
def test_no_false_alarm_between_files(tmp_path, rumpf):
    assert _seite(tmp_path, rumpf) == []


def test_foreign_styles_and_built_projects_are_not_judged(tmp_path):
    fremd = '<link rel="stylesheet" href="https://cdn.example/x.css"><i class="btn btn-gross"></i><i class="kopf"></i>'
    assert _seite(tmp_path, fremd) == []
    assert _seite(tmp_path, '<i class="kopf"></i><script src="app.js"></script>', package__json="{}") == []
    assert _seite(tmp_path, '<i class="kopf"></i><i class="mt-4"></i>', tailwind__config__js="") == []


def test_deleted_page_breaks_links(tmp_path):
    _seite(tmp_path, '<a class="kopf" href="zwei.html">x</a>')
    used, funde = lint.check(tmp_path, {"zwei.html": ("<!doctype html><html lang=de>", None)})
    assert PLUGIN.name in used and ['"zwei.html" does not exist' in i.msg for i in funde] == [True]


def test_only_new_problems_and_switch(tmp_path):
    alt = KOPF + '<img class="kopf" src="https://a.b/c.png"></body></html>'
    neu = alt.replace("</body>", "<div></body>").replace("<img", "\n<img")
    _seite(tmp_path, "")
    (tmp_path / "index.html").write_text(neu, encoding="utf-8")
    _, funde = lint.check(tmp_path, {"index.html": (alt, neu)})
    assert [(i.tool, i.msg[:19]) for i in funde] == [("HTML", "<div> is still open")]
    assert lint.check(tmp_path, {"index.html": (alt, neu)}, plugins_aus=frozenset({"web"}))[1] == []
    assert lint.vorher_schon({"index.html": (alt, alt)}) == []          # alte Mängel lösen keinen Auftrag aus


def test_matches_only_projects_with_own_pages(tmp_path):
    assert not PLUGIN.passt(tmp_path)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "a.css").write_text("")
    assert not PLUGIN.passt(tmp_path)
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "a.css").write_text("")
    assert PLUGIN.passt(tmp_path)


# ---------------------------------------------------------------- Ansicht
def _kasten(root, tmp_path, ask=lambda *a, **k: "ja"):
    p = Project(str(root))
    p.refresh()
    return Toolbox(p, settings(tmp_path), ask, lambda: False)


@pytest.fixture
def breiten(monkeypatch):
    gesehen = []

    def view(url, root, width=None, full_page=False, should_stop=None, exe=None):
        gesehen.append(width)
        return _result(width=width, too_wide=700 if width == 390 else 0, wider=["div.karte (700 px wide, ends at 708 px)"], viewport=False)
    monkeypatch.setattr(webansicht, "view", view)
    monkeypatch.setattr(webansicht, "find_browser", lambda: "browser")
    return gesehen


def test_three_sizes_in_one_step(tmp_path, breiten):
    root = tmp_path / "p"
    root.mkdir()
    _seite(root, '<i class="kopf"></i><div>')
    r = _kasten(root, tmp_path).run("view_page_sizes", {"page": "index.html"})
    assert r.ok and breiten == [390, 820, 1280] and [e["width"] for e in r.ereignisse()] == breiten
    assert "div.karte" in r.text and 'name="viewport"' in r.text and "<div> is still open" in r.text


def test_view_asks_first(tmp_path, breiten):
    root = tmp_path / "p"
    root.mkdir()
    _seite(root, "")
    r = _kasten(root, tmp_path, lambda *a, **k: "nein").run("view_page_sizes", {"page": "index.html"})
    assert not r.ok and not breiten and "did not allow" in r.text
    assert not _kasten(root, tmp_path).run("view_page_sizes", {"page": "https://example.org/"}).ok and not breiten


def test_all_pictures_reach_chat_and_model(tmp_path, breiten):
    root = tmp_path / "p"
    root.mkdir()
    _seite(root, "")

    p = Project(str(root))
    p.refresh()
    b = SeeingBackend([("view_page_sizes", {"page": "index.html"}), "Fertig."])
    _, ev = run_agent(p, tmp_path, b, text="Passt die Seite aufs Handy?")
    assert [e["width"] for e in ev if e["type"] == "page_view"] == [390, 820, 1280]
    letzte = b.seen[-1][0][-1]
    assert len(letzte["images"]) == 3 and "(390 px wide)" in letzte["content"]


ANSEHEN = "Sieh dir die Seite auf Handy, Tablet und PC an und sag mir, ob alles passt."


def _ansehen(tmp_path, schritte, text=ANSEHEN):
    root = tmp_path / "p"
    root.mkdir()
    _seite(root, "")
    p = Project(str(root))
    p.refresh()
    b = SeeingBackend(schritte)
    ag, ev = run_agent(p, tmp_path, b, text=text)
    return b, ev, sum("have not opened the page" in str(m["content"]) for m in ag.history)


def test_claim_without_opening_the_page_is_sent_back_once(tmp_path, breiten):
    """Gesehen 29.12.2026 mit qwen3.5:4b: „Ja, alles passt“ für drei Breiten, ohne die Seite in diesem Auftrag zu öffnen."""
    b, ev, erinnert = _ansehen(tmp_path, ["Ja, alles passt.", ("view_page_sizes", {"page": "index.html"}), "Am Handy ist sie zu breit.", "zu viel"])
    assert b.script == ["zu viel"] and erinnert == 1 and breiten == [390, 820, 1280]


def test_stubborn_claim_is_not_sent_back_again(tmp_path, breiten):
    b, _, erinnert = _ansehen(tmp_path, ["Ja, alles passt.", "Ich habe sie nicht angesehen.", "zu viel"])
    assert b.script == ["zu viel"] and erinnert == 1 and not breiten


def test_no_reminder_after_a_look_or_without_the_request(tmp_path, breiten):
    b, _, erinnert = _ansehen(tmp_path, [("view_page_sizes", {"page": "index.html"}), "Passt.", "zu viel"])
    assert b.script == ["zu viel"] and not erinnert


def test_look_with_the_plugin_counts_as_checked(tmp_path, breiten):
    b, ev, _ = _ansehen(tmp_path, [("view_page_sizes", {"page": "index.html"}), "Nichts zu beheben, die Seite ist in Ordnung.", "zu viel"],
                        "Behebe die Fehler in der Darstellung")
    assert b.script == ["zu viel"] and not any(e["type"] == "notice" and "nachgesehen" in e["text"] for e in ev)


@pytest.mark.parametrize("text, ja", [
    (ANSEHEN, True), ("Bitte schau dir die Webseite im Browser an.", True), ("Look at the page on a phone and tell me if it fits.", True),
    ("Fertig? Dann sieh dir die Startseite am PC an.", True),
    ("Sieh dir index.html an.", False), ("Wie sieht die Seite auf dem Handy aus?", False), ("Sieh nicht auf die Seite am Handy.", False),
    ("Ergänze eine Seite für Handy und PC.", False), ("Check the page count.", False), ("Schau dir das Projekt an. Die Seite ist fürs Handy.", False)])
def test_what_asks_for_a_look(text, ja):
    assert webansicht.soll_ansehen(text) == ja


@pytest.mark.skipif(not webansicht.find_browser(), reason="kein Browser")
def test_real_browser_finds_what_is_too_wide(tmp_path):
    (tmp_path / "a.html").write_text('<!doctype html><html lang="de"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>'
                                     '<body><div class="karte" style="width:700px"><p>Text</p></div><div style="overflow:auto"><p style="width:900px">ok</p></div>',
                                     encoding="utf-8")
    url, exe = (tmp_path / "a.html").as_uri(), webansicht.find_browser()
    handy = webansicht.view(url, tmp_path, 390, True, lambda: False, exe)
    assert handy["too_wide"] >= 700 and len(handy["wider"]) == 1 and handy["wider"][0].startswith("div.karte (700 px")
    assert handy["viewport"] and handy["height"] <= webansicht.HEIGHT
    assert not webansicht.view(url, tmp_path, 1280, True, lambda: False, exe)["too_wide"]
