"""SAP-Namen nachschlagen: Ohne SAP-System ist die Liste unvollständig. Die App gibt deshalb nur Hinweise."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aufgaben_loesungen import LOESUNGEN  # noqa: E402
from kern import abapleser, aufgaben, compare, nachschlagen as n, werkzeuge  # noqa: E402
from kern.plugins.sap import abapnamen as a, abapunit  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

KLASSEN = {
    "cl_salv_table.clas.abap": """CLASS cl_salv_table DEFINITION PUBLIC INHERITING FROM cl_salv_model.
  PUBLIC SECTION.
    CONSTANTS c_modus TYPE i VALUE 1.
    CLASS-METHODS factory
      IMPORTING list_display TYPE any OPTIONAL " Punkt. im Kommentar
      EXPORTING r_salv_table TYPE REF TO cl_salv_table
      CHANGING  t_table      TYPE any
      RAISING   cx_salv_msg.
    METHODS: display, get_columns RETURNING VALUE(value) TYPE REF TO cl_salv_columns,
      set_height IMPORTING !iv_a TYPE i DEFAULT 5 iv_b TYPE i.
  PRIVATE SECTION.
    METHODS geheim.
ENDCLASS.
CLASS cl_salv_table IMPLEMENTATION.
  METHOD display.
  ENDMETHOD.
ENDCLASS.""",
    "cl_salv_model.clas.abap": "CLASS cl_salv_model DEFINITION PUBLIC.\n  PUBLIC SECTION.\n    METHODS close_screen.\nENDCLASS.",
    "cl_salv_columns.clas.abap": """CLASS cl_salv_columns DEFINITION PUBLIC.
  PUBLIC SECTION.
    INTERFACES if_spalten.
    ALIASES anzahl FOR if_spalten~anzahl.
    DATA modell TYPE REF TO cl_salv_model READ-ONLY.
    METHODS set_optimize IMPORTING value TYPE abap_bool OPTIONAL.
ENDCLASS.""",
    "if_spalten.intf.abap": "INTERFACE if_spalten PUBLIC.\n  METHODS anzahl RETURNING VALUE(rv) TYPE i.\nENDINTERFACE.",
    "cl_offen.clas.abap": "CLASS cl_offen DEFINITION PUBLIC INHERITING FROM cl_nicht_da.\n  PUBLIC SECTION.\n    METHODS eins.\nENDCLASS.",
}
LISTE = {"objectReleaseInfo": [
    {"objectType": "TABL", "objectKey": "MARA", "state": "notToBeReleased", "successors": [{"objectKey": "I_PRODUCT"}]},
    {"objectType": "CDS_STOB", "objectKey": "I_PRODUCT", "state": "released"},
    {"objectType": "CLAS", "objectKey": "CL_SALV_MSG_LISTE", "state": "released"},
    {"objectType": "CLAS", "objectKey": "CX_SALV_MSG", "state": "released"}]}


def _zip(dateien: dict) -> bytes:
    p = io.BytesIO()
    with zipfile.ZipFile(p, "w") as z:
        for name, text in dateien.items():
            z.writestr(name, text)
    return p.getvalue()


ARCHIVE = [_zip({"x/src/objectReleaseInfoLatest.json": json.dumps(LISTE)}), _zip({f"y/src/{k}": v for k, v in KLASSEN.items()})]


@pytest.fixture
def lager(tmp_path, monkeypatch):
    d = tmp_path / "lager" / a.SLUG
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps(a.index_bauen(ARCHIVE)), encoding="utf-8")
    (d / "quelle.json").write_text(json.dumps({"name": "SAP", "version": "1"}), encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(d.parent))
    return d


@pytest.fixture
def projekt(tmp_path):
    root = tmp_path / "projekt"
    root.mkdir()
    (root / "z.prog.abap").write_text("REPORT z.\n", encoding="utf-8")
    return root


def _funde(root, *zeilen, alt=""):
    neu = "\n".join(["REPORT z.", "DATA lo_alv TYPE REF TO cl_salv_table.", *zeilen]) + "\n"
    return [f.msg for f in n.pruefe({"z.prog.abap": ("REPORT z.\n" + alt, neu + alt)}, n.quellen(root), {}, root)]


@pytest.mark.parametrize("zeile, teil", [
    ("cl_salv_table=>factory( EXPORTING r_salv_table = lo_alv CHANGING t_table = lt ).", "after IMPORTING, not after EXPORTING"),
    ("cl_salv_table=>factory( IMPORTING r_alv = lo_alv CHANGING t_table = lt ).", "parameter r_alv not known"),
    ("lo_alv->show( ).", "method show() not known"),
    ("lo_alv->geheim( ).", "method geheim() not known"),
    ("lo_alv->get_columns( )->set_optimized( abap_true ).", "methods: set_optimize"),
    ("DATA(lo_sp) = lo_alv->get_columns( ).\nlo_sp->optimiere( ).", "cl_salv_columns: method optimiere()"),
    ("lo_alv->get_columns( )->modell->schliesse( ).", "cl_salv_model: method schliesse()"),
    ("cl_salv_table=>factory( IMPORTING r_salv_table = DATA(lo_neu) CHANGING t_table = lt ).\nlo_neu->show( ).", "show()"),
    ("CALL METHOD lo_alv->set_height EXPORTING iv_c = 1.", "parameter iv_c not known"),
    ("DATA(x) = cl_salv_table=>c_modell.", "c_modell not known as constant"),
    ("DATA lo TYPE REF TO cl_salv_tabelle.", "cl_salv_tabelle is not in SAP's object lists"),
    ("TRY.\n  CATCH cx_salv_message.\nENDTRY.", "cx_salv_message is not in"),
])
def test_unbekannte_namen(lager, projekt, zeile, teil):
    f = _funde(projekt, zeile)
    assert len(f) == 1 and teil in f[0], f


@pytest.mark.parametrize("zeile", [
    "cl_salv_table=>factory( IMPORTING r_salv_table = lo_alv CHANGING t_table = lt ).",
    "lo_alv->close_screen( ).",                                                     # geerbt
    "lo_alv->set_height( iv_a = COND #( WHEN a = b THEN c ) iv_b = 2 ).",            # Vergleich in der Klammer
    "lo_alv->get_columns( )->anzahl( ).\nlo_alv->get_columns( )->if_spalten~anzahl( ).",
    "\" lo_alv->show( ).\n* lo_alv->show( ).\nWRITE 'lo_alv->show( )'.",
    "DATA lo TYPE REF TO cl_offen.\nlo->zwei( ).",                                   # Oberklasse unbekannt: nichts ist sicher
    "DATA(lo_x) = a.\nlo_x = b.\nlo_x->show( ).",
    "DATA(x) = cl_salv_table=>c_modus.",
    "DATA lo TYPE REF TO zcl_eigen.\nlo->egal( ).",
    "TRY.\n  CATCH cx_salv_msg.\nENDTRY.",
])
def test_kein_falscher_hinweis(lager, projekt, zeile):
    assert _funde(projekt, zeile) == []


def test_zwei_typen_fuer_einen_namen_gelten_als_unbekannt(lager, projekt):
    assert _funde(projekt, "lo_alv->show( ).", "DATA lo_alv TYPE REF TO zcl_a.") == []


def test_bekanntes_aus_dem_projekt_wird_nicht_gemeldet(lager, projekt):
    assert _funde(projekt, "lo_alv->show( ).", alt="lo_b->show( ). \" cl_salv_table\nDATA b TYPE REF TO cl_salv_table.\n") == []
    assert _funde(projekt, "DATA lo TYPE REF TO cl_eigen.")
    (projekt / "cl_eigen.clas.abap").write_text("CLASS cl_eigen DEFINITION PUBLIC.\nENDCLASS.\n", encoding="utf-8")
    assert _funde(projekt, "DATA lo TYPE REF TO cl_eigen.") == []


def test_werkzeug_fuer_das_modell(lager, projekt):
    da = n.quellen(projekt)
    frage = lambda name: n.run_tool(da, {"name": name}).text  # noqa: E731
    assert "importing iv_a type i optional, iv_b type i" in frage("cl_salv_table->set_height")
    assert "class-method factory" in frage("CL_SALV_TABLE") and "inherits from cl_salv_model" in frage("cl_salv_table")
    assert "successor: i_product" in frage("mara") and "CDS view" in frage("I_Product")
    assert "methods and parameters are not known" in frage("cl_salv_msg_liste")
    assert "cl_salv_table: class-method factory" in frage("factory")
    t = frage("cl_salv_tables")
    assert "does NOT exist" not in t and "may still exist in a real SAP system" in t and "cl_salv_table" in t
    assert "cl_salv_table=>display" in frage("cl_salv_table=>display_list")


def test_nur_fuer_abap_projekte(lager, projekt, tmp_path):
    kennung = lambda root: [t["id"] for t in werkzeuge.plan(["x"], root) if t["id"].startswith("nachschlagen:") and not t.get("optional")]  # noqa: E731
    assert n.bedarf(projekt) == [a.SLUG] and n.fehlend(projekt) == []
    (lager / "quelle.json").unlink()
    assert kennung(projekt) == [f"nachschlagen:{a.SLUG}"] and n.quellen(projekt) == []
    (tmp_path / "leer").mkdir()
    assert kennung(tmp_path / "leer") == []


@pytest.mark.parametrize("falsch", [False, True])
def test_download_wird_geprueft_und_behaelt_nur_den_index(tmp_path, monkeypatch, falsch):
    viele = {"objectReleaseInfo": [{"objectType": "CLAS", "objectKey": f"CL_T{i}"} for i in range(10001)]}
    klassen = {f"y/src/cl_k{i}.clas.abap": f"CLASS cl_k{i} DEFINITION PUBLIC.\n  PUBLIC SECTION.\n    METHODS m.\nENDCLASS." for i in range(201)}
    quellen = []
    for i, roh in enumerate([_zip({"x/objectReleaseInfoLatest.json": json.dumps(viele)}), _zip(klassen)]):
        (tmp_path / f"{i}.zip").write_bytes(roh)
        quellen.append((f"{i}.zip", "x", "0" if falsch else abapunit._inhalt_sha256(roh)))
    monkeypatch.setattr(a, "QUELLEN", quellen)
    monkeypatch.setattr(a, "_ZIP", tmp_path.as_uri() + "/{0}")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "ziel"))
    r, = werkzeuge.install([f"nachschlagen:{a.SLUG}"], log=lambda m: None)
    assert r["ok"] is not falsch and n.vorhanden(a.SLUG) is not falsch
    if not falsch:
        assert sorted(p.name for p in (tmp_path / "ziel").rglob("*") if p.is_file()) == ["index.json", "quelle.json"]


def test_modell_bekommt_einen_hinweis_und_wird_nicht_aufgehalten(lager, tmp_path):
    root = tmp_path / "leer"
    root.mkdir()
    ereignisse = []
    ag = Agent(Project(str(root)), FakeBackend([
        ("write_file", {"path": "z.prog.abap", "content": "REPORT z.\nDATA lo TYPE REF TO cl_salv_table.\nlo->show( ).\n"}),
        *["Fertig."] * 12]), settings(tmp_path, permission_mode="alles", rule_review=False), ereignisse.append)
    ag.run_turn("Lege z.prog.abap mit einer ALV-Liste an")
    antwort = [m["content"] for m in ag.full_log() if m["role"] == "tool"][0]
    assert "This is a hint, not an error" in antwort and "method show() not known" in antwort
    assert ag._unbekannte_namen(nur_neue=False) == []            # kein zweites Nachfragen vor dem Abschluss
    assert any("nicht nachprüfbar" in str(e.get("text")) for e in ereignisse)


# ---------------------------------------------------------------- Aufgaben
AUFGABEN = {t["id"]: t for t in aufgaben.load("abap")}


def bewerte(tmp_path, tid, *ersetzen):
    t, d = AUFGABEN[tid], tmp_path / tid
    compare.write_project(d, aufgaben.start_files(t))
    for rel, text in LOESUNGEN[tid].items():
        for alt, neu in ersetzen:
            assert alt in text, alt
            text = text.replace(alt, neu)
        (d / rel).write_text(text, encoding="utf-8")
    return aufgaben.grade(t, d, compare.python_cmd())


@pytest.mark.parametrize("tid, ersetzen", [
    ("abap_sap_alv", [("cx_salv_msg cx_salv_not_found cx_salv_data_error cx_salv_existing", "cx_root")]),
    ("abap_sap_alv", [("lo_spalten->get_column( 'MANDT' )->set_technical( abap_true ).",
                       "DATA lo_sp TYPE REF TO cl_salv_column.\nlo_sp = lo_spalten->get_column( columnname = 'MANDT' ).\n"
                       "lo_sp->set_technical( value = if_salv_c_bool_sap=>true ).")]),
    ("abap_sap_alv", [("lo_alv->get_functions( )->set_all( abap_true ).", "DATA(lo_f) = lo_alv->get_functions( ).\nlo_f->set_all( ).")]),
    ("abap_sap_reparieren", [("CAST cl_salv_column_table( lo_spalten->get_column( 'MATERIAL' ) )->set_key(",
                              "lo_spalte ?= lo_spalten->get_column( 'MATERIAL' ).\nlo_spalte->set_key(")]),
    ("abap_sap_mail", [("i_type    = 'HTM'", "i_type    = `HTM`"), ("CATCH cx_bcs", "CATCH cx_send_req_bcs cx_document_bcs cx_address_bcs cx_bcs")]),
    ("abap_sap_http", [("lo_client->response->get_status(", "DATA(lo_antwort) = lo_client->response.\n    lo_antwort->get_status("),
                       ("lo_client->response->get_cdata(", "lo_antwort->get_cdata(")]),
])
def test_andere_richtige_loesungen(tmp_path, tid, ersetzen):
    ok, detail = bewerte(tmp_path, tid, *ersetzen)
    assert ok, detail


@pytest.mark.parametrize("tid, ersetzen, grund", [
    ("abap_sap_alv", [("set_striped_pattern(", "set_zebra(")], "set_zebra"),
    ("abap_sap_alv", [("'NAME'", "'KUNDE'")], "NAME"),
    ("abap_sap_alv", [("IMPORTING r_salv_table", "EXPORTING r_salv_table")], "hinter IMPORTING"),
    ("abap_sap_reparieren", [("sort_down", "sort_up")], "absteigend"),
    ("abap_sap_reparieren", [("cx_salv_msg", "cx_salv_message")], "cx_salv_message"),
    ("abap_sap_mail", [("        COMMIT WORK.\n", "")], "COMMIT WORK"),
    ("abap_sap_mail", [("i_att_content_hex ", "i_content_hex ")], "i_content_hex"),
    ("abap_sap_http", [("    IF sy-subrc <> 0.\n      lo_client->close( ).", "    IF sy-subrc <> 0.")], "offen"),
    ("abap_sap_http", [("get_cdata(", "get_text(")], "get_text"),
])
def test_falsche_loesungen(tmp_path, tid, ersetzen, grund):
    ok, detail = bewerte(tmp_path, tid, *ersetzen)
    assert not ok and grund in detail, detail


def test_leser_steht_ohne_die_app():
    """Die Prüfungen laufen ohne die App: abapleser.py darf nichts aus ihr einbinden."""
    text = Path(abapleser.__file__).read_text(encoding="utf-8")
    assert "from ." not in text and "import kern" not in text
