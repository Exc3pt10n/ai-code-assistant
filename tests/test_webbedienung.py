"""Webseite bedienen (view_page mit Schritten): Angaben, Freigaben, Schutzregeln, echter Browser."""
import base64
import http.server
import json
import os
import struct
import subprocess
import sys
import threading
import time
import types

import pytest

from kern import webansicht, webbedienung
from kern.tools import TOOL_SPECS, Toolbox, tool_label, tool_specs
from tests.test_core import _mkproj, settings
from tests.test_webansicht import _box, _result, browser, fake_view, server  # noqa: F401 – Vorrichtungen

S = webbedienung.steps_from


def step(do, target="", text=""):
    return {"do": do, "target": target, "text": text}


# ---------------------------------------------------------------- Angaben des Modells
@pytest.mark.parametrize("raw, want", [
    ({"do": "click", "target": "Save"}, step("click", "Save")),
    ('[{"do":"click","target":"Save"}]', step("click", "Save")),
    ("click Speichern", step("click", "Speichern")),
    ("type Name: Anna B", step("type", "Name", "Anna B")),
    ("type input[name=x] = Anna", step("type", "input[name=x]", "Anna")),
    ({"action": "fill", "selector": "#a", "value": 5}, step("type", "#a", "5")),
    ({"type": "click", "element": "Save"}, step("click", "Save")),
    ({"click": "Save"}, step("click", "Save")),
    ({"type": "Anna", "into": "Name"}, step("type", "Name", "Anna")),
    ({"do": "press", "text": "Enter"}, step("press", "", "Enter")),
    ({"do": "press", "target": "Enter"}, step("press", "", "Enter")),
    ({"press": "Enter"}, step("press", "", "Enter")),
    ({"do": "press", "target": "Name", "key": "Enter"}, step("press", "Name", "Enter")),
    ({"do": "wait", "text": "42"}, step("wait", "42")),
    ({"do": "wait", "target": 500}, {**step("wait"), "pause": 0.5}),
    ({"do": "wait", "target": "2 s"}, {**step("wait"), "pause": 2.0})])
def test_steps_from(raw, want):
    assert S(raw) == [want]


@pytest.mark.parametrize("raw", [
    7, "quatsch", "[kaputt", [{"do": "goto", "target": "x"}], [{"do": "click"}], [{"do": "type", "text": "x"}], [3],
    [{"do": "select", "target": "Land"}], [{"do": "press", "text": "Foo"}], [{"do": "press", "text": "Ctrl+V"}],
    [{"do": "press", "text": "Shift+Insert"}], [{"do": "click", "target": {"a": 1}}],
    [{"do": "type", "target": "a", "text": "x" * 5001}], [{"do": "click", "target": "a"}] * 21])
def test_bad_steps(raw):
    with pytest.raises(ValueError):
        S(raw)


def test_no_steps():
    assert S(None) == S([]) == S("") == []


def test_keys():
    k = webbedienung.key_of
    assert k("Enter")["text"] == "\r" and k("esc")["key"] == "Escape" and k("+")["text"] == "+" and k("ü")["text"] == "ü"
    assert k("Ctrl+K")["modifiers"] == 2 and k("Ctrl+K")["text"] == "" and k("Shift+a")["key"] == "A"
    assert k("Shift+C")["text"] == "C"                       # nur mit Strg ist es die Zwischenablage


def test_labels():
    assert [webbedienung.label(s) for s in S([
        {"do": "click", "target": "Weg", "text": "ok"}, {"do": "type", "target": "Name", "text": "Anna"},
        {"do": "press", "text": "Enter"}, {"do": "wait", "target": "Da"}])] == [
        "Klicke auf „Weg“ und bestätige die Rückfrage der Seite", "Schreibe „Anna“ in „Name“", "Drücke Enter",
        "Warte auf „Da“"]


def test_width():
    w = webansicht.window_width
    assert [w(x) for x in (None, "", "handy", "phone", "desktop", "390px", 390, 5, 99999, "breit")] == \
        [1280, 1280, 390, 390, 1280, 390, 390, 320, 1920, 1280]


# ---------------------------------------------------------------- Beschreibung und Freigaben
def test_description_is_short_and_missing_in_read_only():
    def spec(**kw):
        return next(t for t in tool_specs(kw) if t["function"]["name"] == "view_page")
    full, read = spec(work_mode="code"), spec(work_mode="chat", chat_project=True)
    assert len(json.dumps(full)) - len(json.dumps(read)) < 330           # steht in jeder Anfrage
    assert "steps" not in json.dumps(read) and "steps" in json.dumps(full)
    assert full in TOOL_SPECS                                # das Original bleibt unverändert
    assert tool_label("view_page", {"page": "a.html", "steps": ["x"]}) == "Bediene Webseite: a.html"


@pytest.fixture
def seen(monkeypatch, fake_view):  # noqa: F811
    calls = []

    def view(url, root, width=None, full_page=False, should_stop=None, exe=None, steps=None):
        calls.append(steps)
        return _result()
    monkeypatch.setattr(webansicht, "view", view)
    return calls


CLICK = {"page": "index.html", "steps": [{"do": "click", "target": "Löschen"}]}
LOOK = {"page": "index.html"}


def test_viewing_permission_does_not_cover_operating(tmp_path, seen):
    box, asked = _box(tmp_path, "immer", permission_mode="fragen")
    assert box.run("view_page", LOOK).ok and box.run("view_page", LOOK).ok and len(asked) == 1
    assert "steps" not in asked[0][1]
    assert box.run("view_page", CLICK).ok and len(asked) == 2 and asked[1][1]["steps"] == ["Klicke auf „Löschen“"]
    assert box.run("view_page", CLICK).ok and len(asked) == 2            # jetzt auch dafür „Immer“
    assert box.run("view_page", {"page": "localhost:3000", "steps": CLICK["steps"]}).ok and len(asked) == 3
    box, asked = _box(tmp_path, "immer", permission_mode="dateien")
    assert box.run("view_page", CLICK).ok and box.run("view_page", LOOK).ok and len(asked) == 1    # Bedienen schließt Ansehen ein


def test_operating_refused_or_free(tmp_path, seen):
    box, asked = _box(tmp_path, "nein", permission_mode="fragen")
    assert not box.run("view_page", CLICK).ok and asked and not seen
    box, asked = _box(tmp_path, "nein", permission_mode="alles")
    assert box.run("view_page", CLICK).ok and not asked


@pytest.mark.parametrize("mode", ["alles", "fragen"])
def test_read_only_never_operates(tmp_path, seen, mode):
    box, asked = _box(tmp_path, "ja", permission_mode=mode, work_mode="chat", chat_project=True)
    r = box.run("view_page", CLICK)
    assert not r.ok and "read-only" in r.text and not asked and not seen
    assert box.run("view_page", {**LOOK, "steps": [{"do": "wait", "target": "x"}]}).ok        # nur warten ist Ansehen


def test_bad_steps_are_not_asked(tmp_path, seen):
    box, asked = _box(tmp_path, "ja", permission_mode="fragen")
    r = box.run("view_page", {**LOOK, "steps": [{"do": "fliegen"}]})
    assert not r.ok and '"do":"click"' in r.text and not asked and not seen


# ---------------------------------------------------------------- Echter Browser: bedienen
def go(browser, server, tmp_path, steps, path="/", **kw):  # noqa: F811
    r = webansicht.view(server.local + path, tmp_path, exe=browser, steps=S(steps), **kw)
    return r, webansicht.report(r, False)


FORM = """<!doctype html><title>Kunde</title><h1>Kunde</h1>
<label for=n>Name</label><input id=n value=alt>
<label>Land <select id=l><option value=de>Deutschland<option value=at>Österreich</select></label>
<label><input type=checkbox id=c> Newsletter</label>
<p>Geboren: <input type=date id=d></p> <input type=password id=pw placeholder=Passwort>
<textarea aria-label=Notiz id=t></textarea>
<button id=s disabled>Speichern</button><div id=aus></div>
<script>
const $ = (i) => document.getElementById(i), ev = [];
$("n").onkeyup = (e) => ev.push(e.key);
$("l").onchange = () => setTimeout(() => { $("s").disabled = false; }, 400);
$("s").onclick = (e) => setTimeout(() => {
  $("aus").textContent = ["Gespeichert", $("n").value, $("l").value, $("c").checked, $("d").value, $("t").value.length,
    ev.length, e.isTrusted].join(" | ");
  console.error("Lager leer"); }, 300);
</script>"""


def test_real_form(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = FORM
    r, text = go(browser, server, tmp_path, [
        {"do": "type", "target": "Name", "text": "Jörg"}, {"do": "select", "target": "Land", "text": "Österreich"},
        {"do": "click", "target": "Newsletter"}, {"do": "type", "target": "Geboren", "text": "2001-02-03"},
        {"do": "type", "target": "Passwort", "text": "geheim7"}, {"do": "type", "target": "Notiz", "text": "x" * 200},
        {"do": "click", "target": "speichern"}, {"do": "wait", "target": "Gespeichert"}], width="handy")
    assert "Gespeichert | Jörg | at | true | 2001-02-03 | 200 | 4 | true" in r["text"], text
    assert "Steps: all 8 done." in text and any("Lager leer" in c for c in r["console"])
    assert 'Name = "Jörg"' in text and "geheim7" not in text and r["width"] == 390
    assert struct.unpack(">I", base64.b64decode(r["image"])[16:20]) == (390,)
    assert webansicht.summary(r) == "8 Schritte ausgeführt, 1 Konsolenmeldung" and len(text) < 2000


def test_real_not_found_and_ambiguous(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = ("<table><tr><td>Anna<td><button onclick=\"aus.textContent='weg: Anna'\">Löschen</button>"
                         "<tr><td>Bert<td><button onclick=\"aus.textContent='weg: Bert'\">Löschen</button></table>"
                         "<a href='/x'>Hilfe</a><button style='display:none'>Geheim</button><p id=aus></p>")
    r, text = go(browser, server, tmp_path, ["click Speichern", "click Hilfe"])
    assert "Steps: 0 of 2 done. Step 1" in text and "not found" in text and '- link "Hilfe"' in text
    assert "mehr" not in text and webansicht.summary(r).startswith("Schritt 1 von 2 nicht möglich: nicht gefunden")
    r, text = go(browser, server, tmp_path, ["click Löschen"])
    assert "2 elements match" in text and "Bert" in text and "weg:" not in r["text"]
    sel = next(i for i in r["steps"]["items"] if "Bert" in i).split(" → ")[1]
    r, text = go(browser, server, tmp_path, [{"do": "click", "target": sel}])
    assert "weg: Bert" in r["text"], text
    assert "not visible" in go(browser, server, tmp_path, ["click Geheim"])[1]


def test_real_reasons(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = ("<button disabled>Aus</button><button id=u>Unten</button>"
                         "<div style='position:fixed;inset:0;background:#fff8' id=davor>Bitte warten</div>"
                         "<select title=Farbe><option>rot<option>blau</select><input type=file title=Bild>"
                         "<input type=date title=Tag><input readonly title=Fest>")
    for s, want in (("click Aus", "is disabled"), ("click Unten", 'covered by: div "Bitte warten"'),
                    ("select Farbe: grün", '"blau"'), ("type Bild: x", "file fields"),
                    ("type Tag: morgen", "2026-12-31"), ("type Fest: x", "read-only"), ("click Farbe", "do=select")):
        assert want in go(browser, server, tmp_path, [s])[1], s


def test_real_targets(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = """<div class=karte>Karte</div><button>1</button><button>10</button><button>×</button>
      <button aria-label=Menü><svg width=9 height=9></svg></button><x-y></x-y><input id=zahl><p id=aus></p>
      <script>const aus = document.getElementById("aus"), s = (t) => () => { aus.textContent += t + ";"; };
      document.querySelector(".karte").onclick = s("karte");
      document.querySelectorAll("button").forEach((b) => b.onclick = s(b.textContent.trim() || "menü"));
      const r = document.querySelector("x-y").attachShadow({mode: "open"}); r.innerHTML = "<button>Schatten</button>";
      r.firstChild.onclick = s("schatten");
      document.getElementById("zahl").onkeydown = (e) => { if (e.key === "Enter") s("enter")(); };
      document.onkeydown = (e) => { if (e.ctrlKey && e.key === "k") s("strg-k")(); };</script>"""
    r, text = go(browser, server, tmp_path, [
        "click Karte", "click 1", "click ×", "click Menü", "click Schatten", 'click button:has-text("10")',
        "type #zahl: 12", "press Enter", "press Ctrl+k", "click .karte"])
    assert "karte;1;×;menü;schatten;10;enter;strg-k;karte;" in r["text"], text


def test_real_late_element_and_new_text(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = ("<p>" + "Zeile<br>" * 400 + "<script>setTimeout(() => document.body.insertAdjacentHTML('afterbegin',"
                         "`<button onclick=\"document.body.append('Ergebnis 42')\">Los</button>`), 1200)</script>")
    r, text = go(browser, server, tmp_path, ["click Los"])
    assert "New text after the steps:\nErgebnis 42" in text.replace("Los\n", "") and len(text) < 3500


def test_real_confirm(browser, server, tmp_path):  # noqa: F811
    server.pages["/"] = "<button onclick=\"document.body.append(confirm('Wirklich?') ? 'gelöscht' : 'behalten')\">Weg</button>"
    r, text = go(browser, server, tmp_path, ["click Weg"])
    assert "behalten" in r["text"] and '"text":"ok"' in text
    r, text = go(browser, server, tmp_path, [{"do": "click", "target": "Weg", "text": "ok"}])
    assert "gelöscht" in r["text"] and '"text":"ok"' not in text


def test_real_navigation(browser, server, tmp_path):  # noqa: F811
    server.pages.update({"/": "<form action=/suche><input name=q aria-label=Suche></form>",
                         "/suche?q=abc": "<title>Treffer</title><a href='/zwei'>weiter</a>", "/zwei": "<h1>Zwei</h1>"})
    r, text = go(browser, server, tmp_path, ["type Suche: abc", "press Enter", "click weiter", "wait Zwei"])
    assert r["url"].endswith("/zwei") and r["text"] == "Zwei" and "all 4 done" in text


def test_real_project_file(browser, tmp_path):  # noqa: F811
    p = _mkproj(tmp_path / "p", {"a.html": "<a href=b.html>zu B</a>", "b.html": "<button onclick=\"this.textContent='an'\">aus</button>"})
    box = Toolbox(p, settings(tmp_path, permission_mode="alles"), lambda *a: "nein", lambda: False)
    r = box.run("view_page", {"page": "a.html", "steps": ["click zu B", "click aus"]})
    assert r.ok and "Visible text:\nan" in r.text and r.event["url"] == "b.html", r.text
    r = box.run("view_page", {"page": "a.html", "steps": ["click C"]})
    assert not r.ok and r.event and "nicht gefunden" in r.summary


# ---------------------------------------------------------------- Echter Browser: Schutzregeln
def test_real_no_way_out(browser, server, tmp_path, monkeypatch):  # noqa: F811
    def do_POST(self):
        server.hits.append((self.headers.get("Host") or "", self.path))
        self.send_response(307)                              # Weiterleitung samt Formulardaten
        self.send_header("Location", server.outside + "/post")
        self.end_headers()
    monkeypatch.setattr(server.RequestHandlerClass, "do_POST", do_POST, raising=False)
    out = server.outside
    server.pages.update({"/um": "->" + out + "/ziel", "/": f"""<h1>innen</h1><a href='{out}/link'>Link</a>
      <a href='/um'>Umleitung</a> <a href='{out}/neu' target=_blank>Neu</a> <a href='{out}/dl' download>Laden</a>
      <button onclick="window.open('{out}/popup')">Popup</button> <a href='/innen' target=_blank>Innen neu</a>
      <form action='{out}/form' method=post><button>Senden</button></form>
      <form action='/lokal' method=post><button>Lokal</button></form>
      <form action='{out}/form2' target=_blank><button>Fenster</button></form>
      <a href='#' ping='{out}/ping'>Ping</a>
      <button onclick="navigator.sendBeacon('{out}/beacon', 'x'); fetch('{out}/fetch', {{method: 'POST', body: 'x'}}).catch(() => 0)">Funk</button>"""})
    names = ["Link", "Umleitung", "Neu", "Laden", "Popup", "Innen neu", "Senden", "Lokal", "Fenster", "Ping", "Funk"]
    r, text = go(browser, server, tmp_path, [f"click {n}" for n in names])
    assert "all 11 done" in text and not server.leaked(), (text, server.leaked())
    assert r["text"].startswith("innen") and ("localhost" in server.hits[-1][0])
    assert out + "/link, which is blocked" in text and "new window" in text


def test_real_other_local_address_needs_own_call(browser, server, tmp_path):  # noqa: F811
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h1>Verwaltung</h1><a href='/loeschen'>Löschen</a>".encode())

        def log_message(self, *a):
            pass
    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    other.daemon_threads = True
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        server.pages["/"] = (f"<a href='http://localhost:{other.server_port}/'>rüber</a>"
                             f"<iframe title=Rahmen src='http://localhost:{other.server_port}/r'></iframe>")
        r, text = go(browser, server, tmp_path, ["click rüber", "wait Verwaltung", "click Löschen"])
        assert "2 of 3 done" in text and "call view_page with that address" in text and "/loeschen" not in hits
        assert "embedded frames" in go(browser, server, tmp_path, ["click iframe"])[1]
    finally:
        other.shutdown()
        other.server_close()


@pytest.fixture
def app_server():
    """Server der App nachgestellt: gleicher Eintrag wie in server.serve, zählt jeden Zugriff."""
    from kern import server as app_mod
    app = types.SimpleNamespace(token="x")
    httpd = app_mod.serve(app)
    hits, orig = [], httpd.process_request
    httpd.process_request = lambda req, addr: (hits.append(addr), orig(req, addr))
    yield httpd.server_port, hits
    httpd.shutdown()
    httpd.server_close()
    assert httpd.server_port not in webansicht.own_ports()


def test_own_app_is_refused(app_server, tmp_path):
    port, _ = app_server
    p = _mkproj(tmp_path / "p", {"index.html": "x"})
    for page in (f"localhost:{port}", f"http://127.0.0.1:{port}/api/state", f"0.0.0.0:{port}/?token=x", f"http://[::1]:{port}/"):
        with pytest.raises(webansicht.ViewError, match="AI Code Assistant selbst"):
            webansicht.target(page, p)
        assert not webansicht.allowed(page if "://" in page else "http://" + page, None)


def test_real_own_app_is_unreachable(browser, server, app_server, tmp_path):  # noqa: F811
    port, hits = app_server
    a, b = f"http://localhost:{port}", f"127.0.0.1:{port}"
    server.pages.update({
        "/sw.js": f"self.oninstall = () => {{ fetch('{a}/sw').catch(() => 0); new WebSocket('ws://{b}/sw'); }}",
        "/sh.js": f"fetch('{a}/shared').catch(() => 0); new WebSocket('ws://{b}/shared');",
        "/um": f"->{a}/um",
        "/": f"""<a href='{a}/?token=x'>App</a> <a href='/um'>Umweg</a> <img src='{a}/app.js'> <iframe src='http://{b}/'></iframe>
          <form method=post action='http://{b}/api/permission'><button>Los</button></form>
          <script>new WebSocket('ws://{b}/ws'); new WebSocket('ws://localhost:{port}/ws');
          navigator.serviceWorker.register('/sw.js'); new SharedWorker('/sh.js');
          fetch('{a}/api/state').catch(() => 0);</script>"""})
    r, text = go(browser, server, tmp_path, ["click App", "click Umweg", "click Los", {"do": "wait", "target": "1 s"}])
    assert "all 4 done" in text and not hits, (text, hits)
    assert ("/sw.js" in str(server.hits)) and ("/sh.js" in str(server.hits))      # die Umwege wurden wirklich versucht


# So lange braucht der Browser, bis er den Start meldet; Windows sucht erst das zuständige Programm
STARTZEIT = "4 s" if sys.platform == "win32" else "1 s"
OUTWARD = {
    "link": "<a href='mailto:a@example.org'>Los</a>",
    "skript": "<button onclick=\"location.href='mailto:a@example.org'\">Los</button>",
    "fenster": "<a target=_blank href='mailto:a@example.org'>Los</a>",
    "formular": "<form action='mailto:a@example.org' method=post><button>Los</button></form>",
    "umleitung": "<a href='/um'>Los</a>",
    "rahmen": "<button onclick=\"document.body.insertAdjacentHTML('beforeend', '<iframe src=mailto:a@example.org></iframe>')\">Los</button>",
    "stoerer": "<script>navigation.addEventListener('navigate', (e) => e.stopImmediatePropagation(), true)</script>"
               "<a href='mailto:a@example.org'>Los</a>",
    "laden": "<button>Los</button><script>location.href = 'mailto:a@example.org'</script>"}


@pytest.fixture
def launched(tmp_path, monkeypatch):
    """Meldungen des Browsers, dass er ein anderes Programm gestartet hat. Als Mailprogramm steht ein Platzhalter bereit –
    unter Windows nur auf den Testrechnern (bleibt dort stehen: mehrere Tests laufen gleichzeitig)."""
    if sys.platform == "linux":
        d = tmp_path / "bin"
        d.mkdir()
        for n in ("xdg-open", "xdg-email", "gio"):
            (d / n).write_text("#!/bin/sh\n")
            (d / n).chmod(0o755)
        monkeypatch.setenv("PATH", f"{d}{os.pathsep}{os.environ['PATH']}")
    elif sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS"):
        import winreg
        base = r"Software\Classes\mailto"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as k:
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, r'"C:\Windows\System32\whoami.exe" "%1"')
    out, orig = [], webansicht._Watch.on_Log_entryAdded

    def entry(self, session, p):
        if "external handler" in p["entry"].get("text", ""):
            out.append(p["entry"]["text"])
        orig(self, session, p)
    monkeypatch.setattr(webansicht._Watch, "on_Log_entryAdded", entry)
    return out


@pytest.mark.parametrize("way", OUTWARD)
def test_real_no_other_program_starts(browser, server, tmp_path, launched, way):  # noqa: F811
    server.pages.update({"/": OUTWARD[way], "/um": "->mailto:a@example.org"})
    r, text = go(browser, server, tmp_path, ["click Los", {"do": "wait", "target": STARTZEIT}])
    assert "all 2 done" in text and not any("Launched" in x for x in launched), (launched, text)
    if way in ("link", "skript", "formular"):
        assert "go to mailto:a@example.org" in text and "which is blocked" in text and r["text"] == "Los"


def test_real_other_program_would_start_without_guard(browser, server, tmp_path, monkeypatch, launched):  # noqa: F811
    """Gegenprobe: Ohne die Sperren meldet der Browser den Start wirklich – sonst bewiese der Test oben nichts."""
    if sys.platform != "linux" and not os.environ.get("GITHUB_ACTIONS"):
        pytest.skip("würde das echte Mailprogramm öffnen")
    monkeypatch.setattr(webansicht, "PREFERENCES", {})
    monkeypatch.setattr(webansicht, "_STAY_JS", "")
    server.pages["/"] = OUTWARD["link"]
    go(browser, server, tmp_path, ["click Los", {"do": "wait", "target": STARTZEIT}])
    assert any("Launched external handler for 'mailto:'" in x for x in launched), launched


@pytest.mark.parametrize("way", ["link", "rahmen"])
def test_real_profile_guard_alone_is_enough(browser, server, tmp_path, monkeypatch, launched, way):  # noqa: F811
    monkeypatch.setattr(webansicht, "_STAY_JS", "")
    server.pages["/"] = OUTWARD[way]
    go(browser, server, tmp_path, ["click Los", {"do": "wait", "target": STARTZEIT}])
    assert not any("Launched" in x for x in launched), launched


@pytest.mark.skipif(sys.platform != "win32", reason="Zwischenablage von Windows")
def test_real_clipboard_of_user_stays(browser, server, tmp_path):  # noqa: F811
    def ps(cmd):
        return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60).stdout.strip()
    ps("Set-Clipboard -Value 'gehoert dem Nutzer'")
    if ps("Get-Clipboard") != "gehoert dem Nutzer":
        pytest.skip("keine Zwischenablage")
    server.pages["/"] = ("<input id=i value=ueberschrieben><button onclick=\"i.select(); document.execCommand('copy');"
                         "navigator.clipboard.writeText('ueberschrieben').catch(() => 0)\">Kopieren</button>")
    r, text = go(browser, server, tmp_path, ["click Kopieren", {"do": "wait", "target": "1 s"}])
    assert "all 2 done" in text and ps("Get-Clipboard") == "gehoert dem Nutzer"


def test_real_endless_loop_and_stop(browser, server, tmp_path, monkeypatch):  # noqa: F811
    server.pages["/"] = "<button onclick='for(;;);'>Hängt</button>"
    t0 = time.monotonic()
    with pytest.raises(webansicht.ViewError, match="Nach Schritt 1"):
        go(browser, server, tmp_path, ["click Hängt"])
    assert time.monotonic() - t0 < 70                        # Laden bis 40 s, danach endet die Schleife von selbst
    stop = time.monotonic() + 6
    with pytest.raises(webansicht.ViewError, match="abgebrochen"):
        go(browser, server, tmp_path, ["wait kommt nie"] * 3, should_stop=lambda: time.monotonic() > stop)
    assert time.monotonic() - stop < 10
    monkeypatch.setattr(webbedienung, "STEPS_LIMIT", 2.0)
    assert "within" in go(browser, server, tmp_path, ["wait kommt nie", "wait kommt nie"])[1]
