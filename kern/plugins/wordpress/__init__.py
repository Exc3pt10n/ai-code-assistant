"""WordPress: hilft bei Themes, Blöcken und Websites und beim Entwickeln von Plugins.

Das Nachschlagen von Funktionen und Hooks und der kurze Selbsttest bleiben im Kern (nachschlagen.py, selbsttest.py): Sie hängen an der
Prüfung von PHP und gelten auch, wenn dieses Plugin aus ist."""
from __future__ import annotations

from pathlib import Path

from ... import linux, sprache
from ...sprachserver import ist_wordpress
from ..schnittstelle import Lage, Plugin, Werkzeug
from . import dateien, lauf, sicherheit, werkzeuge

ALLGEMEIN = ("\nThis is a WordPress project. Use the WordPress functions instead of plain PHP: $wpdb->prepare() for SQL, wp_remote_get() for HTTP, "
             "wp_enqueue_script/style for assets, wp_date() for dates. Check input with sanitize_* when it comes in, escape output with esc_html, esc_attr, "
             "esc_url or wp_kses at the moment of printing.")
ENTWICKELN = (" Plugin rules: prefix functions, classes, options, hooks and handles with the plugin's own name. Every form, Ajax and REST handler that "
          "changes data checks a nonce and current_user_can(). Texts go through __() or esc_html__() with a literal text and the plugin's text domain. "
          "Load assets only on pages that need them. Remove own options and tables in uninstall.php, not on deactivation. When the version changes, "
          "change it in the plugin header, its version constant, 'Stable tag' and the changelog in readme.txt together.")
THEME = (" Theme rules: in a block theme change theme.json first, then templates/ and parts/, and write CSS only for what theme.json cannot do. "
         "Features that must survive a theme change (post types, shortcodes) belong into a plugin.")
KIND = " This is a child theme: override single templates or styles here, never change the parent theme."
BLOECKE = (" Block rules: block.json is the source of name, attributes, scripts and styles, register with register_block_type(). When save() or the "
           "attributes of a published block change, add a deprecated entry, otherwise existing posts show 'invalid content'. Edit src/, never build/.")
WEBSITE = (" The folder contains a whole website. Never edit wp-admin, wp-includes or plugins and themes from others, the next update overwrites it. "
           "Put changes into a child theme or an own small plugin and use hooks. Never print or repeat values from wp-config.php.")


class WordPress(Plugin):
    id = "wordpress"
    name = "WordPress"
    werkzeuge = (Werkzeug(lauf.TOOL, werkzeuge.in_wordpress_starten, lambda a: lauf.label(), testlauf=True),)

    def beschreibung(self) -> str:
        return sprache.t("Für Websites, Themes und Blöcke mit WordPress und für das Entwickeln von Plugins.")

    def kann(self) -> list[str]:
        return [sprache.t("Nach jeder Änderung unsichere Stellen melden: ungeschützte Ausgaben und SQL-Abfragen, Formulare ohne Nonce, offene REST-Routen"),
                sprache.t("Prüfen, ob Plugin-Kopf, readme.txt, Textdomain und Blöcke zusammenpassen"),
                sprache.t("Plugin oder Theme in einem echten WordPress starten, samt offiziellem Plugin Check (braucht das Linux zum Testen)"),
                sprache.t("Dem Modell die Regeln für Plugins, Themes, Blöcke und ganze Websites nennen")]

    def passt(self, root) -> bool:
        return bool(dateien.teile(root)) or dateien.ist_website(root) or ist_wordpress(Path(root))

    def angebot(self, root, settings) -> list[dict]:
        return [lauf.spec()] if linux.an(settings) and dateien.teile(root) else []

    def anweisung(self, lage: Lage) -> str:
        teile = dateien.teile(lage.root)
        website = dateien.ist_website(lage.root)
        themes = [t for t in teile if t.art == "theme"]
        out = ALLGEMEIN
        if website:
            out += WEBSITE
        elif any(t.art == "plugin" for t in teile) or not teile:
            out += ENTWICKELN
        if themes and not website:
            out += THEME + (KIND if any(t.kopf.get("template") for t in themes) else "")
        if not website and any(dateien.hat_bloecke(lage.root, t) for t in teile):
            out += BLOECKE
        return out + (lauf.REGEL if lauf.TOOL in lage.werkzeuge else "")

    def hinweis(self, lage: Lage, text: str) -> str:
        """Ohne den Hinweis liest das Modell bei „Teste es in WordPress“ nur Dateien, wie bei ioBroker gesehen."""
        if not lauf.gemeint(text) or not dateien.teile(lage.root):
            return ""
        return lauf.HINWEIS if lauf.TOOL in lage.werkzeuge else \
            lauf.OHNE_LINUX.format(sprache.t("Einstellungen › Arbeitsweise › Linux zum Testen"))

    def dateipruefung(self, root, rel: str, text: str) -> str | None:
        return sprache.t("WordPress-Prüfung") if rel.lower().endswith(".php") and sicherheit.ist_wordpress(text) else None

    def dateifehler(self, rel: str, text: str) -> list[tuple[int, str]]:
        return sicherheit.fehler(text)

    def betrifft(self, rel: str) -> bool:
        return dateien.betrifft(rel)

    def befunde(self, root, lies) -> list[tuple[str, int, str]]:
        return dateien.befunde(Path(root), lies)


PLUGIN = WordPress()
