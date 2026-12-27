"""Vergleich vom 27.12.2026: In vier von vier Läufen schrieb das Modell einen Typ, den schema.org nicht kennt."""
import base64
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import nachschlagen as n, schemaorg as s, werkzeuge  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

DTS = '''interface ThingBase extends Partial<IdReference> {
    /** The name of the item. */
    "name"?: SchemaValue<Text, "name">;
}
interface OfferBase extends ThingBase {
    /**
     * Indicates information about the shipping policies and options associated with an {@link https://schema.org/Offer Offer}.
     */
    "shippingDetails"?: SchemaValue<OfferShippingDetails | IdReference, "shippingDetails">;
    "price"?: SchemaValue<Number | Text, "price">;
}
interface OfferLeaf extends OfferBase {
    "@type": "Offer";
}
/** An offer to transfer some rights to an item. */
export type Offer = OfferLeaf;

interface OfferShippingDetailsBase extends ThingBase {
    "deliveryTime"?: SchemaValue<ShippingDeliveryTime | IdReference, "deliveryTime">;
}
interface OfferShippingDetailsLeaf extends OfferShippingDetailsBase {
    "@type": "OfferShippingDetails";
}
interface ShippingDeliveryTimeBase extends ThingBase {
    "transitTime"?: SchemaValue<QuantitativeValue | IdReference, "transitTime">;
}
interface ShippingDeliveryTimeLeaf extends ShippingDeliveryTimeBase {
    "@type": "ShippingDeliveryTime";
}
export type ItemAvailability = "https://schema.org/InStock" | "InStock" | "https://schema.org/OutOfStock" | "OutOfStock";
'''
KOPF = "<?php\n$url = 'https://schema.org';\n$a = array( '@type' => 'Offer', 'price' => 1 );\n"


@pytest.fixture
def lager(tmp_path, monkeypatch):
    d = tmp_path / "lager" / s.SLUG
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps(s.index_bauen(DTS)), encoding="utf-8")
    (d / "quelle.json").write_text(json.dumps({"name": "schema.org", "version": "1"}), encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(d.parent))
    return d


@pytest.fixture
def seite(tmp_path):
    root = tmp_path / "seite"
    root.mkdir()
    (root / "daten.php").write_text(KOPF, encoding="utf-8")
    return root


def _pruefe(root, zeile, datei="daten.php"):
    return n.pruefe({datei: (KOPF, KOPF + zeile + "\n")}, n.quellen(root), {})


def test_invented_type_is_reported_with_the_real_one(lager, seite):
    f, = _pruefe(seite, "$b = [ '@type' => 'ShippingDetails', 'shippingTime' => 1 ];")
    assert f.line == 4 and "no type 'ShippingDetails'" in f.msg and "OfferShippingDetails (deliveryTime: ShippingDeliveryTime)" in f.msg


def test_property_of_another_type_is_reported(lager, seite):
    f, = _pruefe(seite, "$b = [ '@type' => 'OfferShippingDetails',\n  'transitTime' => [ '@type' => 'ShippingDeliveryTime' ] ];")
    assert f.line == 5 and "no property 'transitTime' (it belongs to ShippingDeliveryTime)" in f.msg


@pytest.mark.parametrize("zeile, datei", [
    ('const b = {"@type": "Offer", shippingTime: 1};', "daten.js"),
    ("$b = array( '@type' => 'Offer', 'shippingTime' => 1 );", "daten.php")])
def test_unknown_property_in_php_and_javascript(lager, seite, zeile, datei):
    f, = _pruefe(seite, zeile, datei)
    assert f.name == "Offer.shippingTime"


@pytest.mark.parametrize("zeile", [
    "$b = [ '@type' => 'Offer', '@id' => '#x', 'name' => 'x', 'shippingDetails' => [ '@type' => 'OfferShippingDetails' ] ];",
    "$b = [ '@type' => $typ, 'shippingTime' => 1 ];",
    "$b = [ '@type' => 'Quux' ];",
    "// '@type' => 'ShippingDetails'",
    "$b = [ 'type' => 'ShippingDetails', 'shippingTime' => 1 ];",
    "$b = [ '@type' => 'Offer', 'price' => rechne( [ 'shippingTime' => 1 ] ) ];",
    "$b = [ '@type' => 'Offer', 'price' => $x ? 'name' : 'shippingTime' ];",
    "$b = 'https://schema.org/InStock';"])
def test_no_false_alarm(lager, seite, zeile):
    assert _pruefe(seite, zeile) == []


def test_lookup_shows_properties_with_expected_types(lager, seite):
    da = n.quellen(seite)
    t = n.run_tool(da, {"name": "OfferShippingDetails"}).text
    assert "deliveryTime: ShippingDeliveryTime" in t and "name" in t
    assert "Used on: Offer" in n.run_tool(da, {"name": "shippingDetails"}).text
    assert "fixed value of ItemAvailability" in n.run_tool(da, {"name": "https://schema.org/InStock"}).text
    t = n.run_tool(da, {"name": "ShippingDetails"}).text
    assert "does NOT exist" in t and "OfferShippingDetails" in t


def test_offered_where_structured_data_is_written(lager, seite, tmp_path):
    def kennung(root, dateien):
        return [t["id"] for t in werkzeuge.plan(dateien, root) if t["id"].startswith("nachschlagen:") and not t.get("optional")]
    assert n.bedarf(seite) == ["schema-org"] and n.fehlend(seite) == []
    (lager / "quelle.json").unlink()
    assert kennung(seite, ["daten.php"]) == ["nachschlagen:schema-org"] and n.quellen(seite) == []
    (tmp_path / "andere").mkdir()
    (tmp_path / "andere" / "a.js").write_text("const a = 1;", encoding="utf-8")
    assert kennung(tmp_path / "andere", ["a.js"]) == []


@pytest.mark.parametrize("falsch", [False, True])
def test_download_is_checked_and_keeps_only_the_index(tmp_path, monkeypatch, falsch):
    viele = DTS + "".join(f'interface T{i}Leaf extends ThingBase {{\n    "@type": "T{i}";\n}}\n' for i in range(600))
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:gz") as t:
        info = tarfile.TarInfo("package/dist/schema.d.ts")
        info.size = len(viele.encode())
        t.addfile(info, io.BytesIO(viele.encode()))
    archiv = tmp_path / "a.tgz"
    archiv.write_bytes(puffer.getvalue())
    monkeypatch.setattr(s, "URL", archiv.as_uri())
    monkeypatch.setattr(s, "SHA512", "x" if falsch else base64.b64encode(hashlib.sha512(puffer.getvalue()).digest()).decode())
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "ziel"))
    r, = werkzeuge.install(["nachschlagen:schema-org"], log=lambda m: None)
    assert r["ok"] is not falsch and n.vorhanden("schema-org") is not falsch
    if not falsch:
        assert sorted(p.name for p in (tmp_path / "ziel").rglob("*") if p.is_file()) == ["index.json", "quelle.json"]


# ---------------------------------------------------------------- Ablauf im Agenten
def test_model_hears_about_the_wrong_type_right_after_the_edit(lager, seite, tmp_path):
    a = Agent(Project(str(seite)), FakeBackend([
        ("read_file", {"path": "daten.php"}),
        ("edit_file", {"path": "daten.php", "old_text": "'price' => 1", "new_text": "'shippingDetails' => [ '@type' => 'ShippingDetails' ]"}),
        *["Fertig."] * 12]), settings(tmp_path, permission_mode="alles", rule_review=False), lambda e: None)
    a.run_turn("Ergänze in daten.php den Versand")
    assert "Similar types: OfferShippingDetails" in [m["content"] for m in a.full_log() if m["role"] == "tool"][1]


def _selbsttest_auftrag(tmp_path, monkeypatch, sperre=True, **kw):
    lager = tmp_path / "wp" / "wordpress"
    lager.mkdir(parents=True)
    (lager / "a.php").write_text("<?php\nfunction add_action( $h, $c ) {}\n", encoding="utf-8")
    (lager / "quelle.json").write_text('{"name": "WordPress", "version": "9.9"}', encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(lager.parent))
    root = tmp_path / "plugin"
    root.mkdir()
    (root / "probe.php").write_text("<?php\n/*\nPlugin Name: Probe\n*/\n" + ("defined( 'ABSPATH' ) || exit;\n" if sperre else "")
                                    + "function probe_preis( $x ) { return $x; }\n", encoding="utf-8")
    monkeypatch.setattr(Agent, "_selftest_lang", lambda self, changed=None: "php")
    ev = []
    st = settings(tmp_path, permission_mode="alles", rule_review=False, selftest_frame=True)
    st.values.update(kw)                            # unattended und lauf sind interne Schlüssel, update() übergeht sie
    a = Agent(Project(str(root)), FakeBackend([
        ("read_file", {"path": "probe.php"}),
        ("edit_file", {"path": "probe.php", "old_text": "return $x;", "new_text": "return 2 * $x;"}), *["Fertig."] * 20]), st, ev.append)
    a.run_turn("Ändere probe.php:\n- Der Preis wird verdoppelt.\n- Bei 0 bleibt er 0.\n- Negative Preise bleiben negativ.")
    return next(m["content"] for m in a.full_log() if m["role"] == "user" and "_selbsttest.php" in str(m["content"])), ev


def test_short_selftest_for_code_that_only_runs_in_wordpress(tmp_path, monkeypatch):
    auftrag, ev = _selbsttest_auftrag(tmp_path, monkeypatch)
    assert "at most 6 checks" in auftrag and "Rules of the task" not in auftrag
    assert any("nicht das Zusammenspiel mit WordPress" in e.get("text", "") for e in ev if e["type"] == "notice")


@pytest.mark.parametrize("sperre, kw", [(False, {}), (True, {"unattended": True, "lauf": "x"})])
def test_full_selftest_stays_for_loadable_code_and_the_night_shift(tmp_path, monkeypatch, sperre, kw):
    auftrag, _ = _selbsttest_auftrag(tmp_path, monkeypatch, sperre, **kw)
    assert "Rules of the task" in auftrag and "at most 6 checks" not in auftrag
