"""Das Werkzeug des WordPress-Plugins: Plugin oder Theme in einem echten WordPress ausprobieren."""
from __future__ import annotations

import subprocess
import time

from ... import attachments, linux, sprache, webansicht
from ..schnittstelle import App, ergebnis
from . import dateien, lauf


def _waehle(root, path: str | None):
    """→ (Teil, None) oder (None, Fehler für das Modell)"""
    alle = dateien.teile(root)
    if path and str(path).strip(" ./"):
        p = str(path).replace("\\", "/").removeprefix("./").strip("/")
        alle = [t for t in alle if p == t.ordner or p == t.slug or t.ordner and p.startswith(t.ordner + "/")] or (alle if len(alle) == 1 and not alle[0].ordner else [])
    if len(alle) == 1:
        return alle[0], None
    if alle:
        return None, "Error: the project has several plugins or themes. Call wordpress_run again with path set to one of: " + ", ".join(t.ordner for t in alle[:40])
    return None, "Error: no plugin (PHP file with 'Plugin Name:') or theme (style.css with 'Theme Name:') found" + (f" in {path}." if path else ".")


def in_wordpress_starten(app: App, path=None, pages=None, content=None, code=None):
    """Kein Fragen vor dem Lauf selbst, er ändert nichts am Projekt. Vor dem Internet immer, vor der Seite wie bei view_page."""
    if not linux.an(app.settings):
        return ergebnis("Error: the Linux for testing is not available. Tell the user.", sprache.t("Linux ist ausgeschaltet"), ok=False)
    t, fehler = _waehle(app.root, path)
    if not t:
        return ergebnis(fehler, sprache.t("kein Plugin oder Theme gewählt"), ok=False)
    wege = lauf.seiten(pages)
    inhalt, code = str(content or "").strip(), str(code or "").strip().removeprefix("<?php").removesuffix("?>").strip()
    if len(inhalt) + len(code) > lauf.MAX_ZEICHEN:
        return ergebnis(f"Error: content and code may have at most {lauf.MAX_ZEICHEN} characters together.", sprache.t("zu lang"), ok=False)
    t0 = time.perf_counter()
    php = lauf.php_version(t)
    plugins, themes = lauf.abhaengig(t, set())

    def gescheitert(was: str, kurz: str, aus: str):
        aus = app.kuerzen(aus)
        return ergebnis(f"The test did not get to the point of trying the {t.art}: {was}\n{aus}\nDo not claim that it was tested in WordPress.", kurz, ok=False, detail=aus)

    foto: tuple[str, dict | None] = ("", None)
    try:
        if app.im_linux(f'cat "{lauf.HEIM}/stand"', 60)[1].strip() != lauf.stand(plugins, themes):
            befehl = lauf.laden(plugins, themes)
            if not app.netz_erlaubt(befehl, sprache.t("Danach startet WordPress ohne Netz, und die App fotografiert eine Seite in einem unsichtbaren Browser.")):
                return ergebnis("Not run: the user did not allow downloading WordPress. Do not ask for the same thing again and do not claim that anything "
                                "was tested in WordPress.", sprache.t("abgelehnt: kein Internet im Linux"), ok=False)
            app.daten["seite_ok"] = True                # die Rückfrage hat das Foto schon genannt
            app.im_linux(f'rm -rf "{lauf.HEIM}"', 60)
            c, aus = app.im_linux(befehl, linux.ZEIT_MAX, True)
            if c:
                return gescheitert(f"downloading WordPress failed (exit code {c}).", sprache.t("WordPress ließ sich nicht laden"), aus)
        c, aus = app.im_linux(lauf.einrichten(t, php), 180)
        if c:
            return gescheitert(f"setting up WordPress failed (exit code {c}).", sprache.t("WordPress startet nicht"), aus)
        r = lauf.abschnitte(app.im_linux(lauf.ausprobieren(t, php, plugins, inhalt, code), linux.ZEIT_MAX)[1])
        nummer = r.get("beitrag", "").split("\n")[-1].strip()
        wege = ([f"/?p={nummer}"] if nummer.isdigit() else []) + wege or ["/"]
        with app.tunnel(lauf.PORT) as tunnel:           # vor dem Start, denn WordPress braucht seine Adresse samt Port
            c, aus = app.im_linux(lauf.starten(php, tunnel.port, wege), 480)
            if c:
                return gescheitert(f"the web server of WordPress did not start (exit code {c}).", sprache.t("WordPress startet nicht"), aus)
            aufgerufen = lauf.seiten_lesen(aus)
            foto = _foto(app, f"http://127.0.0.1:{tunnel.port}{wege[0]}", wege[0])
        ende = lauf.abschnitte(app.im_linux(lauf.beenden(t, php), 180)[1])
    except linux.Abgebrochen:
        return ergebnis("[stopped by the user]", sprache.t("abgebrochen"), ok=False)
    except (linux.LinuxFehler, subprocess.SubprocessError, OSError) as e:
        return ergebnis(f"Error: the Linux cannot be used right now: {e}\nNothing was tested in WordPress. Tell the user.",
                        sprache.t("Linux geht gerade nicht: {0}", str(e)[:150]), ok=False)
    gut, text, kurz = lauf.bericht(t, r, wege, aufgerufen, ende, php)
    text_seite, res = foto
    event = None
    if res:
        att = attachments.save("wordpress.png", res["image"])
        text_seite = app.verdecken(webansicht.report(res, app.sieht_bilder()))
        event = {"type": "page_view", "attachment": att["id"], "url": sprache.t("Test-WordPress: {0}", wege[0]),
                 "title": app.verdecken(res["title"]), "width": res["width"], "summary": webansicht.summary(res)}
    text += f"\n\nFirst page ({wege[0]}) in the browser:\n{text_seite}"
    return ergebnis(text, f"{kurz} · {time.perf_counter() - t0:.0f} s", ok=gut, detail=text, event=event)


def _foto(app: App, adresse: str, weg: str) -> tuple[str, dict | None]:
    """→ (Grund, falls es keins gibt, Ergebnis von webansicht.view). Der Lauf zählt auch ohne."""
    exe = webansicht.find_browser()
    if not exe:
        return "No screenshot: " + sprache.t(webansicht.NO_BROWSER), None
    if not app.daten.pop("seite_ok", False) and not app.seite_erlaubt(sprache.t("Test-WordPress: {0}", weg), sprache.t("Seiten im Test-WordPress")):
        return "No screenshot: the user did not allow opening the page.", None
    try:
        return "", webansicht.view(adresse, app.root, should_stop=app.gestoppt, exe=exe)
    except webansicht.ViewError as e:
        if app.gestoppt():
            raise linux.Abgebrochen from None
        return f"No screenshot: {e}", None
