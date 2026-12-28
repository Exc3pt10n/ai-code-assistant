"""Eine Seite in den Breiten von Handy, Tablet und PC ansehen."""
from __future__ import annotations

from ... import attachments, sprache, webansicht
from ..schnittstelle import App, ergebnis
from . import verbund

TOOL = "view_page_sizes"
BREITEN = ("phone", "tablet", "desktop")
HOECHSTENS = 20


def _name(art: str) -> str:
    return {"phone": sprache.t("Handy"), "tablet": sprache.t("Tablet"), "desktop": sprache.t("PC")}[art]


def ansehen(app: App, page: str):
    """Ändert nichts. Fragt wie view_page, bevor die Seite im Browser läuft."""
    fotos = []
    try:
        url, bereich = app.seite(page)
        exe = webansicht.find_browser()
        if not exe:
            raise webansicht.ViewError(sprache.t(webansicht.NO_BROWSER))
        if not app.seite_erlaubt(str(page).strip(), bereich):
            return ergebnis("The user did not allow opening this page. Continue without it.", sprache.t("abgelehnt"), ok=False)
        if url.startswith("http") and not webansicht.server_answers(url, should_stop=app.gestoppt):
            return ergebnis(f"Error: nothing answers at {url}. Start the server first (start_program) and use the address and port it prints "
                            "(read_output).", sprache.t("Unter dieser Adresse antwortet nichts"), ok=False)
        for art in BREITEN:
            fotos.append((art, webansicht.view(url, app.root, webansicht.window_width(art), True, app.gestoppt, exe)))
    except webansicht.ViewError as e:
        if not fotos:
            return ergebnis(f"Error: {e} Tell the user this reason if you cannot fix it.", str(e), ok=False)
        fehlt = f"\n\nNot viewed at the remaining sizes: {e}"
    else:
        fehlt = ""
    datei = webansicht.file_from_url(url, app.root) if url.startswith("file:") else None
    funde = verbund.zu_seite(app.root, datei.relative_to(app.root.resolve()).as_posix()) if datei and datei.suffix.lower() in verbund.HTML else []
    if funde:
        fehlt += "\n\nMistakes in the files of this page, also old ones (fix only what the task asks for):\n" + "\n".join(
            f"- {rel}:{zeile}: {text}" for rel, zeile, text in funde[:HOECHSTENS]) + (f"\n- … and {len(funde) - HOECHSTENS} more" if len(funde) > HOECHSTENS else "")
    return _bericht(app, fotos, fehlt, len(funde))


def _bericht(app: App, fotos: list, fehlt: str, funde: int):
    teile, ereignisse, breit = [], [], []
    for art, r in fotos:
        zeile = f"{art}, {r['width']} px: page {r['height']} px high, "
        if r["too_wide"]:
            breit.append(_name(art))
            zeile += f"content {r['too_wide']} px wide, so it scrolls sideways. This is a layout error." + webansicht.too_wide_from(r)
        else:
            zeile += "fits, no sideways scrolling."
        if art == "phone" and not r.get("viewport", True):
            zeile += (' The page has no <meta name="viewport" content="width=device-width, initial-scale=1">, so phones show it shrunk '
                      "and ignore the rules for small screens.")
        teile.append("- " + zeile)
        att = attachments.save(f"webseite-{art}.png", r["image"])
        kurz = f"{_name(art)} · " + (sprache.t("scrollt seitlich") if r["too_wide"] else webansicht.summary(r))
        ereignisse.append({"type": "page_view", "attachment": att["id"], "url": app.verdecken(r["url"]), "title": app.verdecken(r["title"]),
                           "width": r["width"], "summary": kurz})
    voll = app.verdecken(webansicht.report(fotos[-1][1], app.sieht_bilder()))
    text = "Sizes:\n" + app.verdecken("\n".join(teile)) + fehlt + "\n\nLast size in detail:\n" + voll
    kurz = sprache.t("scrollt seitlich: {0}", ", ".join(breit)) if breit else sprache.t("passt in {0} Breiten", len(fotos))
    if funde:
        kurz += " · " + (sprache.t("{0} Fehler in HTML und CSS", funde) if funde > 1 else sprache.t("1 Fehler in HTML und CSS"))
    return ergebnis(text, kurz, ok=len(fotos) == len(BREITEN), detail=text, event=ereignisse)
