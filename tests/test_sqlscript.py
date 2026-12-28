"""SQLScript (SAP HANA) und AMDP: Was HANA sicher ablehnt, meldet die App. Richtiger Code bleibt ohne Meldung."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aufgaben_loesungen import LOESUNGEN  # noqa: E402
from kern import aufgaben, compare, plugins  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.plugins.sap import sqlscript as s  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

KOPF = ("CREATE OR REPLACE PROCEDURE \"P\" (IN iv_id INTEGER, OUT et TABLE (id INTEGER, summe DECIMAL(15,2)))\n"
        "LANGUAGE SQLSCRIPT SQL SECURITY INVOKER %sAS\nBEGIN\n%s\nEND;")


def p(rumpf: str, lesen: str = "") -> str:
    return "\n".join(m for _, m in s.pruefe(KOPF % (lesen, rumpf)))


ET = "et = SELECT 1 AS id, 2 AS summe FROM DUMMY;"


@pytest.mark.parametrize("rumpf", [
    "lt = SELECT id, SUM(b) AS summe FROM t WHERE id = :iv_id GROUP BY id;\net = SELECT * FROM :lt;",
    "DECLARE i INTEGER;\nDECLARE n INTEGER := 0;\nFOR i IN 1..10 DO\n IF :i > 5 THEN n = :n + 1; ELSEIF :i = 2 THEN n = 0; ELSE n = 1; "
    "END IF;\nEND FOR;\n" + ET,
    "DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN SELECT ::SQL_ERROR_CODE FROM DUMMY; END;\n" + ET,
    "DECLARE EXIT HANDLER FOR SQL_ERROR_CODE 301 SELECT 1 FROM DUMMY;\n" + ET,
    "DECLARE CURSOR c FOR SELECT id FROM t;\nFOR r AS c DO\n INSERT INTO x VALUES (:r.id);\nEND FOR;\n" + ET,
    "USING sqlscript_string AS lib;\ntv = lib:split_to_table(:iv_id, ',');\net = SELECT * FROM :tv;",      # Bibliothek
    "WITH a (x) AS (SELECT 1 FROM DUMMY) SELECT x FROM a;\n" + ET,
    "LOOP\n IF 1 = 1 THEN BREAK; END IF;\nEND LOOP;\n" + ET,
    "CALL q(:iv_id, lt_neu);\net = SELECT * FROM :lt_neu;",                         # Ausgabe eines Aufrufs
    "DECLARE a, b INTEGER;\n(a, b) = f(:iv_id);\net = SELECT :a AS id, :b AS summe FROM DUMMY;",
    "et = SELECT EXTRACT(MONTH FROM d) AS id, TRIM(BOTH ' ' FROM x) AS summe FROM t;",
    "et = SELECT id, SUM(b) OVER (PARTITION BY id) AS summe FROM t;",                 # Fensterfunktion braucht kein GROUP BY
    "MERGE INTO x USING :et AS e ON x.id = e.id WHEN MATCHED THEN UPDATE SET x.s = e.summe WHEN NOT MATCHED THEN INSERT VALUES (1);\n" + ET,
])
def test_richtiges_sqlscript_bleibt_ohne_meldung(rumpf):
    assert p(rumpf) == ""


@pytest.mark.parametrize("rumpf, meldung", [
    ("lt = SELECT id FROM t\net = SELECT * FROM :lt;", "Semikolon vor „et“ in Zeile 5 fehlt"),
    ("lt = SELECT id FROM t;\net = SELECT * FROM lt;", "Tabellenvariable lt ohne Doppelpunkt"),
    ("et = SELECT id, SUM(b) AS summe FROM t;", "GROUP BY fehlt"),
    ("DECLARE @x INT;\n" + ET, "Variablen mit @"),
    ("et = SELECT id, (1 + 2 AS summe FROM t;", "Klammer ( wird nicht geschlossen"),
    ("et = SELEKT id, summe FROM t;", "Gemeint ist wohl SELECT"),
    ("et = SELECT id, summe FORM t;", "Gemeint ist wohl FROM"),
    ("et = SELECT id, summe FROM t WHER id = 1;", "Gemeint ist wohl WHERE"),
    ("et = SELECT id, summe, FROM t;", "Komma zu viel vor FROM"),
    ("IF 1 = 1 THEN\n" + ET, "fehlt END IF"),
    ("IF 1 = 1\n" + ET + "\nEND IF;", "IF ohne THEN"),
    ("IF 1 = 1 THEN\n" + ET + "\nEND IF\n" + ET, "Semikolon nach END IF fehlt"),
    ("et = SELECT 1 AS id, :zz AS summe FROM DUMMY;", ":zz wird benutzt"),
    ("et = SELECT id, ISNULL(b, 0) AS summe FROM t;", "Dort heißt es IFNULL"),
    ("et = SELECT 1 AS id, 2 AS summe;", "SELECT ohne FROM"),
    ("lt = SELECT 1 AS a FROM DUMMY;", "Ausgabeparameter et bekommt nirgends einen Wert"),
    ("et = SELECT 'a AS id FROM t;", "Zeichenkette wird nicht geschlossen"),
    ("GIBTESNICHT foo bar;\n" + ET, "keine gültige SQLScript-Anweisung"),
])
def test_fehler_werden_gemeldet(rumpf, meldung):
    assert meldung in p(rumpf)


def test_nur_lesend_und_ohne_return():
    assert "INSERT ist hier nicht erlaubt" in p("INSERT INTO t VALUES (1);\n" + ET, "READS SQL DATA ")
    assert p("INSERT INTO t VALUES (1);\n" + ET) == ""
    f = "FUNCTION f (a INTEGER) RETURNS TABLE (x INTEGER) LANGUAGE SQLSCRIPT AS\nBEGIN\n%s\nEND;"
    assert s.pruefe(f % "RETURN SELECT :a AS x FROM DUMMY;") == []
    assert "Tabellenfunktion ohne RETURN" in str(s.pruefe(f % "lt = SELECT :a AS x FROM DUMMY;"))


def test_andere_sprachen_werden_uebersprungen():
    graph = "CREATE PROCEDURE g (IN i INTEGER) LANGUAGE GRAPH AS\nBEGIN\n GRAPH g = Graph(\"X\");\n { foo } :v;\nEND;\n"
    assert s.pruefe(graph) == []
    assert "Gemeint ist wohl FROM" in str(s.pruefe(graph + "CREATE PROCEDURE p AS\nBEGIN\n a = SELECT x FORM t;\nEND;"))


KLASSE = LOESUNGEN["sqlscript_amdp"]["src/zcl_rechnungen_amdp.clas.abap"]


def test_amdp():
    assert s.pruefe_amdp(KLASSE) == []
    ohne = s.pruefe_amdp(KLASSE.replace("USING zrechnungen zkunden", "USING zrechnungen"))
    assert len(ohne) == 1 and "zkunden fehlt hinter USING" in ohne[0][1]
    assert "zkunden" in KLASSE.splitlines()[ohne[0][0] - 1]                          # Zeile in der ABAP-Datei
    assert "VALUE(iv_stichtag)" in str(s.pruefe_amdp(KLASSE.replace("VALUE(iv_stichtag)", "iv_stichtag")))
    assert "if_amdp_marker_hdb" in str(s.pruefe_amdp(KLASSE.replace("    INTERFACES if_amdp_marker_hdb.\n", "")))
    assert "Punkt" in str(s.pruefe_amdp(KLASSE.replace("k.kunde = s.kunde;", "k.kunde = s.kunde.")))
    assert ":iv_datum" in str(s.pruefe_amdp(KLASSE.replace(":iv_stichtag", ":iv_datum")))
    assert "~ ist ABAP SQL" in str(s.pruefe_amdp(KLASSE.replace("s.betrag", "s~betrag")))
    assert "INSERT ist hier nicht" in str(s.pruefe_amdp(KLASSE.replace("    lt_summe =", "    INSERT INTO zkunden VALUES (1);\n    lt_summe =")))


def test_amdp_kommentare_und_interface():
    text = KLASSE.replace("    lt_summe = SELECT kunde", '* Kommentar mit \' und "\n    lt_summe = SELECT kunde').replace(
        "GROUP BY kunde;\n    et_faellig", 'GROUP BY kunde; " je Kunde\n    et_faellig').replace(
        "USING zrechnungen zkunden.", 'USING zrechnungen zkunden.  " Tabellen')
    assert s.pruefe_amdp(text) == []
    # Das Kennzeichen kann aus einem anderen Interface kommen, das hier nicht zu sehen ist
    assert s.pruefe_amdp(KLASSE.replace("INTERFACES if_amdp_marker_hdb", "INTERFACES zif_rechnungen")) == []


def test_lint_auch_in_abap_klassen(tmp_path):
    kaputt = KLASSE.replace("FROM :lt_summe", "FROM lt_summe")
    pruefe = lambda rel, *v: dict(plugins.pruefer(tmp_path, {rel: v}, {}, False)).get("SQLScript-Prüfung")  # noqa: E731
    funde = pruefe("zcl_x.clas.abap", KLASSE, kaputt)
    assert [f.path for f in funde] == ["zcl_x.clas.abap"] and "lt_summe" in funde[0].msg
    assert pruefe("zcl_x.clas.abap", kaputt, kaputt + "\n") == []          # alter Fehler
    assert pruefe("zcl_y.clas.abap", None, "CLASS zcl_y DEFINITION.\nENDCLASS.\n") is None


@pytest.mark.parametrize("datei, text, sql, amdp", [
    ("p.hdbprocedure", "PROCEDURE p AS BEGIN END", True, False),
    ("zcl_x.clas.abap", KLASSE, True, True),
    ("zcl_y.clas.abap", "CLASS zcl_y DEFINITION.\nENDCLASS.\n", False, False)], ids=["hdi", "amdp", "abap"])
def test_hinweise_fuer_das_modell(tmp_path, datei, text, sql, amdp):
    (tmp_path / datei).write_text(text, encoding="utf-8")
    projekt = Project(tmp_path)
    projekt.refresh()
    note = Agent(projekt, FakeBackend([]), settings(tmp_path), lambda e: None)._language_note()
    assert ("SQLScript rules" in note, "AMDP rules" in note) == (sql, amdp)


# ---------------------------------------------------------------- Aufgaben
AUFGABEN = {t["id"]: t for t in aufgaben.load("sqlscript")}


def bewerte(tmp_path, tid, *ersetzen):
    t, d = AUFGABEN[tid], tmp_path / tid
    compare.write_project(d, aufgaben.start_files(t))
    for rel, text in LOESUNGEN[tid].items():
        for a, b in ersetzen:
            assert a in text, a
            text = text.replace(a, b)
        (d / rel).write_text(text, encoding="utf-8")
    return aufgaben.grade(t, d, compare.python_cmd())


@pytest.mark.parametrize("tid", sorted(AUFGABEN))
def test_musterloesungen_ohne_meldung(tid):
    for rel, text in LOESUNGEN[tid].items():
        assert s.fehler(text) == [], rel


def test_kaputte_prozedur_wird_erkannt():
    text = aufgaben.start_files(AUFGABEN["sqlscript_reparieren"])["db/src/offene_betraege.hdbprocedure"]
    assert "fehlt END IF" in str(s.pruefe(text))


@pytest.mark.parametrize("tid, ersetzen", [
    # andere richtige Wege: CTE, Datumsgrenzen statt YEAR, Zuweisung mit :=, Bezeichner in Anführungszeichen
    ("sqlscript_umsatz", [("YEAR(DATUM) = :iv_jahr", "DATUM BETWEEN TO_DATE(:iv_jahr || '-01-01') AND TO_DATE(:iv_jahr || '-12-31')")]),
    ("sqlscript_umsatz", [("FROM BESTELLUNGEN", 'FROM "BESTELLUNGEN" AS B'), ("IFNULL(", "COALESCE(")]),
    ("sqlscript_reparieren", [("lv_tage = 30", "lv_tage := 30"), ("IFNULL(SUM(OFFEN), 0) INTO", "COALESCE(SUM(OFFEN), 0) INTO")]),
    ("sqlscript_reparieren", [("DAYS_BETWEEN(DATUM, :iv_stichtag) >= :lv_tage", "DATUM <= ADD_DAYS(:iv_stichtag, -:lv_tage)")]),
])
def test_andere_richtige_loesungen(tmp_path, tid, ersetzen):
    ok, detail = bewerte(tmp_path, tid, *ersetzen)
    assert ok, detail


@pytest.mark.parametrize("tid, ersetzen, grund", [
    ("sqlscript_umsatz", [("RANK()", "DENSE_RANK()")], "Lücke"),
    ("sqlscript_umsatz", [(">= :iv_mindestumsatz", "> :iv_mindestumsatz")], "Mindestumsatz"),
    ("sqlscript_umsatz", [("FROM :lt_summe", "FROM lt_summe")], "lt_summe"),
    ("sqlscript_umsatz", [("    GROUP BY KUNDE_ID\n", "")], "GROUP BY"),
    ("sqlscript_reparieren", [(">= :lv_tage", "> :lv_tage")], "30 Tage"),
    ("sqlscript_bestand", [("TAG <= :iv_bis", "TAG BETWEEN :iv_von AND :iv_bis")], "vor dem Zeitraum"),
    ("sqlscript_amdp", [("USING zrechnungen zkunden", "USING zrechnungen")], "USING"),
    ("sqlscript_amdp", [("VALUE(iv_stichtag)", "iv_stichtag")], "VALUE"),
])
def test_falsche_loesungen(tmp_path, tid, ersetzen, grund):
    ok, detail = bewerte(tmp_path, tid, *ersetzen)
    assert not ok and grund in detail, detail
