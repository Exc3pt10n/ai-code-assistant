"""Vergleich vom 25.12.2026: Das Modell hängte sich an einen erfundenen WordPress-Hook, sein Selbsttest baute ihn nach."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import nachschlagen as n, werkzeuge  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

CORE = r"""<?php
/**
 * Updates metadata for an attachment.
 *
 * @param int   $id   Attachment ID.
 * @param array $data Metadata.
 */
function wp_update_attachment_metadata( $id, $data ) {
	/** Filters the updated attachment meta data. do_action( 'only_in_a_comment' ) */
	$data = apply_filters( 'wp_update_attachment_metadata', $data, $id );
	return update_post_meta( $id, '_wp_attachment_metadata', $data );
}
function update_metadata( $meta_type, $id ) {
	$check = apply_filters( "update_{$meta_type}_metadata", null, $id );
	do_action( 'save_post_' . $post->post_type, $id );
	do_action( 'save_post', $id );
	do_action( 'init' );
	do_action( "{$new_status}_{$post->post_type}", $id );
}
class WP_Query {
	public function get( $key ) {}
}
"""
SHOP = r"""<?php
/** Page id, -1 if no page is found. */
function shop_get_page_id( $page ) { return get_option( 'shop_' . $page . '_page_id' ); }
$ids = array( shop_get_page_id( 'cart' ), shop_get_page_id( 'terms' ), shop_get_page_id( 'myaccount' ) );
$pages = array( 'refund_returns' => array( 'name' => 'x' ) );
do_action( 'woocommerce_loaded' );
"""
KOPF = "<?php\n/*\nPlugin Name: Probe\n*/\nadd_action( 'init', 'probe_start' );\nfunction probe_start() { return class_exists( 'WooCommerce' ); }\n"


@pytest.fixture
def lager(tmp_path, monkeypatch):
    ziel = tmp_path / "lager"
    for slug, name, text in (("wordpress", "WordPress", CORE), ("woocommerce", "WooCommerce", SHOP)):
        (ziel / slug / "inc").mkdir(parents=True)
        (ziel / slug / "inc" / "a.php").write_text(text, encoding="utf-8")
        (ziel / slug / "quelle.json").write_text(json.dumps({"name": name, "version": "9.9"}), encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(ziel))
    return ziel


@pytest.fixture
def plugin(tmp_path):
    root = tmp_path / "probe"
    root.mkdir()
    (root / "probe.php").write_text(KOPF, encoding="utf-8")
    return root


def _pruefe(root, zeile, rest=None):
    return n.pruefe({"probe.php": (KOPF, KOPF + zeile + "\n")}, n.quellen(root), rest or {})


def test_invented_hook_is_reported_with_the_real_one(lager, plugin):
    f, = _pruefe(plugin, "add_action( 'update_attachment_metadata', 'x', 10, 2 );")
    assert f.line == KOPF.count("\n") + 1 and "'wp_update_attachment_metadata' (filter)" in f.msg


@pytest.mark.parametrize("zeile", [
    "add_filter( 'wp_update_attachment_metadata', 'x', 10, 2 );",       # gibt es
    "add_action( 'save_post_event', 'x' );",                            # dynamischer Hook, eigener Inhaltstyp
    "add_action( 'save_post_' . TYP, 'x' );",                           # zusammengesetzt
    "add_action( 'publish_event', 'x' );",
    "add_filter( 'rank_math/frontend/title', 'x' );",                   # anderes Plugin: nicht belegbar, also still
    "do_action( 'probe_attachment_metadata' ); add_action( 'probe_attachment_metadata', 'x' );",
    "// add_action( 'update_attachment_metadata', 'x' );",
    "$x = shop_get_page_id( 'refund_returns' );",
    "$x = $this->shop_get_page_id( 'returns' );",
    "if ( function_exists( 'wp_update_attachment_meta' ) ) { wp_update_attachment_meta( 1 ); }",
])
def test_no_false_alarm(lager, plugin, zeile):
    assert _pruefe(plugin, zeile) == []


def test_filter_used_as_action_is_reported(lager, plugin):
    f, = _pruefe(plugin, "add_action( 'wp_update_attachment_metadata', 'x', 10, 2 );")
    assert "add_filter" in f.msg


def test_unknown_key_of_a_fixed_choice(lager, plugin):
    f, = _pruefe(plugin, "$id = shop_get_page_id( 'returns' );")
    assert "cart, terms, myaccount" in f.msg and "refund_returns" in f.msg


def test_names_the_project_used_before_stay_quiet(lager, plugin):
    assert _pruefe(plugin, "add_action( 'update_attachment_metadata', 'x' );",
                   {"alt.php": "<?php add_action( 'update_attachment_metadata', 'y' );"}) == []


def test_without_source_nothing_is_claimed(plugin, tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "leer"))
    assert n.quellen(plugin) == [] and n.fehlend(plugin) == ["wordpress", "woocommerce"]
    assert _pruefe(plugin, "add_action( 'update_attachment_metadata', 'x' );") == []


def test_tool_shows_source_and_similar_names(lager, plugin):
    da = n.quellen(plugin)
    r = n.run_tool(da, {"name": "wp_update_attachment_metadata"})
    assert "filter hook" in r.text and "@param array $data" in r.text and "must return" in r.text
    r = n.run_tool(da, {"name": "update_attachment_metadata"})
    assert "no hook has exactly this name" in r.text and "wp_update_attachment_metadata" in r.text
    r = n.run_tool(da, {"name": "returns", "library": "woocommerce"})
    assert "does NOT exist" in r.text and "refund_returns" in r.text
    assert "does NOT exist" in n.run_tool(da, {"name": "only_in_a_comment"}).text
    assert not n.run_tool(da, {}).ok


def test_installed_packages(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "leer"))
    root, geheim = tmp_path / "p", tmp_path / "geheim"
    paket = root / "node_modules" / "leser"
    paket.mkdir(parents=True)
    geheim.mkdir()
    (geheim / "a.js").write_text("function geheimnis() {}", encoding="utf-8")
    (root / "package.json").write_text(json.dumps({"dependencies": {"leser": "1", "../../geheim": "1", "fehlt": "1"}}), encoding="utf-8")
    (paket / "package.json").write_text('{"version": "1.2.3"}', encoding="utf-8")
    (paket / "index.d.ts").write_text("/**\n * Reads one file.\n */\nexport function readOneFile(path: string): string;\n", encoding="utf-8")
    da = n.quellen(root)
    assert [q.titel for q in da] == ["leser 1.2.3"]                     # nichts außerhalb des Projekts
    r = n.run_tool(da, {"name": "readOneFile"})
    assert "declared in index.d.ts:4" in r.text and "Reads one file" in r.text
    r = n.run_tool(da, {"name": "readFile"})
    assert "does NOT exist" in r.text and "readOneFile" in r.text


def test_nuget_docs(tmp_path, monkeypatch):
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "leer"))
    monkeypatch.setenv("NUGET_PACKAGES", str(tmp_path / "nuget"))
    lib = tmp_path / "nuget" / "lib.x" / "2.0.0" / "lib"
    lib.mkdir(parents=True)
    (lib / "Lib.X.xml").write_text('<doc><member name="M:Lib.X.Buch.SetzeWert(System.String)">\n<summary>Setzt.</summary></member></doc>', encoding="utf-8")
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.csproj").write_text('<PackageReference Include="Lib.X" Version="2.0.0" />', encoding="utf-8")
    da = [q for q in n.quellen(tmp_path / "p") if q.name != ".NET"]
    assert "declared in lib/Lib.X.xml" in n.run_tool(da, {"name": "Buch.SetzeWert"}).text


# ---------------------------------------------------------------- Laden
def _netz(monkeypatch, tmp_path, inhalt=CORE, falsch=False):
    archiv = tmp_path / "x.zip"

    def download(url, sha, progress=None, **k):
        with zipfile.ZipFile(archiv, "w") as z:
            for f, t in (("a.php", inhalt), ("wp-content/b.php", "<?php"), ("../../boese.php", "<?php"), ("c.js", "x")):
                z.writestr("oben/" + f, t)
        return archiv

    def get(url, timeout=0):
        if "version-check" in url:
            return b'{"offers": [{"version": "9.9"}]}'
        if url.endswith(".sha1"):
            download("", None)
            return b"0" * 40 if falsch else hashlib.sha1(archiv.read_bytes()).hexdigest().encode()
        if "plugins/info" in url:
            return b'{"name": "Shop &#8211; Plugin", "version": "1.0", "download_link": "https://downloads.wordpress.org/plugin/shop.1.0.zip"}'
        summe = "0" * 64 if falsch else hashlib.sha256(inhalt.encode()).hexdigest()
        return json.dumps({"files": {"a.php": {"sha256": summe}, "wp-content/b.php": {"sha256": [hashlib.sha256(b"<?php").hexdigest()]}}}).encode()

    monkeypatch.setattr(werkzeuge, "download", download)
    monkeypatch.setattr(werkzeuge, "_get", get)
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "ziel"))


def test_download_keeps_only_checked_php(tmp_path, monkeypatch):
    _netz(monkeypatch, tmp_path)
    # Zip-Zeitstempel: zweimal in derselben Sekunde gepackt ist gleich; sonst würde die Prüfsumme zu Recht abweichen
    monkeypatch.setattr(zipfile.time, "time", lambda: 1_800_000_000.0)
    r, = werkzeuge.install(["nachschlagen:wordpress,shop,../x"], log=lambda m: None)
    assert r["ok"], r["text"]
    assert r["text"] == "WordPress 9.9, Shop 1.0"
    assert sorted(p.relative_to(tmp_path / "ziel").as_posix() for p in (tmp_path / "ziel").rglob("*.php")) == \
        ["shop/a.php", "shop/wp-content/b.php", "wordpress/a.php"]
    assert not list(tmp_path.rglob("boese.php"))


@pytest.mark.parametrize("slug", ["wordpress", "shop"])
def test_wrong_checksum_installs_nothing(tmp_path, monkeypatch, slug):
    _netz(monkeypatch, tmp_path, falsch=True)
    r, = werkzeuge.install([f"nachschlagen:{slug}"], log=lambda m: None)
    assert not r["ok"] and not n.vorhanden(slug)


def test_offered_only_for_wordpress_projects(lager, plugin, tmp_path):
    def eintrag(root, files):
        return [t for t in werkzeuge.plan(files, root) if t["id"].startswith("nachschlagen:") and not t.get("optional")]
    assert eintrag(plugin, ["probe.php"])[0]["have"]
    (lager / "woocommerce" / "quelle.json").unlink()
    assert eintrag(plugin, ["probe.php"])[0]["id"] == "nachschlagen:woocommerce"
    (tmp_path / "andere").mkdir()
    (tmp_path / "andere" / "a.php").write_text("<?php echo 1;", encoding="utf-8")
    assert eintrag(tmp_path / "andere", ["a.php"]) == []


# ---------------------------------------------------------------- Ablauf im Agenten
def _agent(root, tmp_path, script, **kw):
    ev = []
    a = Agent(Project(str(root)), FakeBackend(script), settings(tmp_path, permission_mode="alles", rule_review=False, **kw), ev.append)
    a.run_turn("Ergänze in probe.php den Hook für geänderte Metadaten von Anhängen")
    return a, ev


FALSCH = ("edit_file", {"path": "probe.php", "old_text": "function probe_start() {",
                        "new_text": "add_action( 'update_attachment_metadata', 'probe_start' );\nfunction probe_start() {"})
RICHTIG = ("edit_file", {"path": "probe.php", "old_text": "add_action( 'update_attachment_metadata'",
                         "new_text": "add_filter( 'wp_update_attachment_metadata'"})


def test_model_hears_about_the_wrong_hook_right_after_the_edit(lager, plugin, tmp_path):
    a, ev = _agent(plugin, tmp_path, [("read_file", {"path": "probe.php"}), FALSCH,
                                      ("lookup_api", {"name": "wp_update_attachment_metadata"}), RICHTIG, *["Fertig."] * 12])
    werkzeug = [m["content"] for m in a.full_log() if m["role"] == "tool"]
    assert "Existing hooks: 'wp_update_attachment_metadata'" in werkzeug[1]
    assert "filter hook" in werkzeug[2]
    assert "Existing hooks" not in werkzeug[3]
    assert "lookup_api" in a.system and any(t["function"]["name"] == "lookup_api" for t in a._tools())
    assert not [e for e in ev if e["type"] == "notice" and "vor dem Abschluss" in e["text"]]


def test_ignored_hint_is_repeated_once_before_the_end(lager, plugin, tmp_path):
    a, ev = _agent(plugin, tmp_path, [("read_file", {"path": "probe.php"}), FALSCH, *["Fertig."] * 12])
    assert len([e for e in ev if e["type"] == "notice" and "vor dem Abschluss" in e["text"]]) == 1


def test_model_comparison_stays_without_lookup(lager, plugin, tmp_path):
    st = settings(tmp_path)
    st.values["unattended"] = True
    a = Agent(Project(str(plugin)), FakeBackend([]), st, lambda e: None)
    a._build_system()
    assert "lookup_api" not in a.system and a._quellen == []


def test_references_are_offered_without_a_matching_project(tmp_path, monkeypatch):
    """Gesehen 27.12.2026: „Alle Werkzeuge sind da“, obwohl OpenUI5 und der SAP-Standard fehlten."""
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "lager"))
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "a.abap").write_text("REPORT z.", encoding="utf-8")
    werke = lambda *a: {t["id"].split(":")[1]: t for t in werkzeuge.plan(*a) if t["id"].startswith("nachschlagen:")}  # noqa: E731
    ohne = werke()
    assert set(ohne) == {"openui5", "sap-abap", "schema-org", "wordpress"}
    assert all(t["optional"] and not t["have"] and not t["checked"] for t in ohne.values())
    mit = werke(["a.abap"], tmp_path / "p")
    assert set(mit) == set(ohne) and mit["sap-abap"]["checked"] and "optional" not in mit["sap-abap"]
    (tmp_path / "lager" / "openui5").mkdir(parents=True)
    (tmp_path / "lager" / "openui5" / "quelle.json").write_text("{}", encoding="utf-8")
    assert werke()["openui5"]["have"]
