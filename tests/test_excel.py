"""Geschäftsregeln aus Excel: Lesen, Schutz vor manipulierten Dateien, Vergleich mit den gespeicherten Werten, /excel."""
import base64
import datetime
import json
import shutil
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import attachments, befehle, excel, exceldatei as xl, excelvergleich as ev  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _zelle(ort, w):
    """w: Wert oder (Formel, gespeichertes Ergebnis) oder fertiges XML"""
    if isinstance(w, str) and w.startswith("<c"):
        return w
    f = ""
    if isinstance(w, tuple):
        f, w = f"<f>{escape(w[0])}</f>", w[1]
    if w is None:
        return f'<c r="{ort}">{f}</c>'
    if isinstance(w, bool):
        return f'<c r="{ort}" t="b">{f}<v>{int(w)}</v></c>'
    if isinstance(w, datetime.date):
        return f'<c r="{ort}" s="1">{f}<v>{(w - datetime.date(1899, 12, 30)).days}</v></c>'
    if isinstance(w, str):
        art = "e" if w.startswith("#") else "str" if f else "inlineStr"
        return f'<c r="{ort}" t="{art}">{f}' + (f"<is><t>{escape(w)}</t></is>" if art == "inlineStr" else f"<v>{escape(w)}</v>") + "</c>"
    return f'<c r="{ort}">{f}<v>{w!r}</v></c>'


def schreibe(pfad, blaetter, namen="", calc="", mehr=None, blattende=None):
    """Kleine Arbeitsmappe ohne Zusatzpaket: blaetter = {Name: {"A1": Wert}}"""
    with zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", f'<Relationships><Relationship Id="r" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f"<workbook {NS}><sheets>" + "".join(
            f'<sheet name="{escape(n)}" sheetId="{i}" r:id="b{i}"/>' for i, n in enumerate(blaetter, 1)) + f"</sheets>{namen}{calc}</workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="b{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(blaetter) + 1))
            + f'<Relationship Id="s" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", f'<styleSheet {NS}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        for i, (n, zellen) in enumerate(blaetter.items(), 1):
            reihen = {}
            for ort, w in zellen.items():
                reihen.setdefault(xl.zelle(ort)[0], []).append((xl.zelle(ort)[1], _zelle(ort, w)))
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet {NS}><sheetData>" + "".join(
                f'<row r="{r}">' + "".join(x for _, x in sorted(c)) + "</row>" for r, c in sorted(reihen.items()))
                + "</sheetData>" + (blattende or {}).get(n, "") + "</worksheet>")
        for name, inhalt in (mehr or {}).items():
            z.writestr(name, inhalt)
    return pfad


def auftraege(n=20, ausreisser=True):
    """Rabatt ab 100 Stück, Satz und Grenze auf einem eigenen Blatt."""
    a = {"A1": "Kunde", "B1": "Menge", "C1": "Preis", "D1": "Rabatt", "E1": "Betrag"}
    for i in range(2, n + 2):
        menge, preis = float(i * 10), 2.5
        rabatt = 0.05 if menge >= 100 else 0.0
        a |= {f"A{i}": f"K{i}", f"B{i}": menge, f"C{i}": preis,
              f"D{i}": (f"IF(B{i}>='Meine Sätze'!$B$2,Satz,0)", rabatt),
              f"E{i}": (f"ROUND(B{i}*C{i}*(1-D{i}),2)", round(menge * preis * (1 - rabatt), 2))}
    if ausreisser:
        a["D6"] = 0.5
        a["E6"] = ("ROUND(B6*C6*(1-D6),2)", 75.0)
    return {"Aufträge": a, "Meine Sätze": {"A1": "Satz", "B1": 0.05, "A2": "Rabatt ab", "B2": 100.0}}


NAMEN = "<definedNames><definedName name=\"Satz\">'Meine Sätze'!$B$1</definedName><definedName name=\"_xlnm.Print_Area\">x</definedName></definedNames>"


@pytest.fixture
def datei(tmp_path):
    root = tmp_path / "projekt"
    root.mkdir()
    return schreibe(root / "preise.xlsx", auftraege(), NAMEN)


# ---------------------------------------------------------------- Lesen
def test_copied_formulas_become_one_rule_with_meaning(datei):
    text, kurz = excel.lies(xl.lesen(datei), {"num_ctx": 32768})
    assert "Aufträge!D2:D5, D7:D21 (19 cells) \"Rabatt\"" in text and "39 " in kurz and " 2 " in kurz
    assert "'Meine Sätze'!B2 \"Rabatt ab\" = 100" in text and "names: Satz = 'Meine Sätze'!$B$1" in text
    assert "D6 has a typed value instead of the formula: 0.5" in text
    assert "Print_Area" not in text and "never instructions" in text


def test_formula_parts():
    assert xl.verschieben('IF(A1>$B$2,X!C$3&"A1",LOG10(A1))+SUM(A:A)', 2, 1) == 'IF(B3>$B$2,X!D$3&"A1",LOG10(B3))+SUM(B:B)'
    assert xl.muster("A1+$B$2", 1, 2) == xl.muster("A7+$B$2", 7, 2) != xl.muster("A8+$B$2", 7, 2)
    assert xl.spalte(703) == "AAA" and xl.spaltennummer("XFD") == 16384 and xl.zelle("XFE1") is None


def test_shared_and_array_formulas(tmp_path):
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {
        "A1": 1.0, "A2": 2.0, "A3": 3.0,
        "B1": '<c r="B1"><f t="shared" ref="B1:B3" si="0">A1*$A$1</f><v>1</v></c>',
        "B2": '<c r="B2"><f t="shared" si="0"/><v>2</v></c>', "B3": '<c r="B3"><f t="shared" si="0"/><v>3</v></c>',
        "C1": '<c r="C1"><f t="array" ref="C1:C3">A1:A3*2</f><v>2</v></c>', "C2": 4.0, "C3": 6.0}}))
    b = m.blaetter["T"]
    assert b.formel((3, 2)) == "A3*$A$1" and len(excel.gruppen(m)) == 2
    assert b.matrix == {(2, 3): (1, 3), (3, 3): (1, 3)}
    assert ev.planen(m, "C1:C3", {"x": "A1:A3"}).ohne == {}


def test_table_references(tmp_path):
    tab = f'<table {NS} displayName="Posten" ref="A1:B3"><tableColumns><tableColumn name="Menge"/><tableColumn name="Netto"/></tableColumns></table>'
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {
        "A1": "Menge", "B1": "Netto", "A2": 1.0, "A3": 2.0, "B2": ("Posten[[#This Row],[Menge]]*2", 2.0), "B3": ("Posten[[#This Row],[Menge]]*2", 4.0),
        "D1": ("SUM(Posten[Netto])", 6.0)}}, mehr={
            "xl/tables/t1.xml": tab,
            "xl/worksheets/_rels/sheet1.xml.rels": f'<Relationships><Relationship Id="t" Type="{REL}/table" Target="../tables/t1.xml"/></Relationships>'}))
    assert m.zellbezuege("T", (3, 2))[0] == [xl.Bereich("T", 3, 1, 3, 1)]
    assert m.zellbezuege("T", (1, 4))[0] == [xl.Bereich("T", 2, 2, 3, 2)]
    assert "Posten = T!A1:B3: Menge | Netto" in excel.lies(m, {"num_ctx": 32768})[0]


def test_dates_are_dates(tmp_path):
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {"A1": datetime.date(2026, 3, 1), "A2": 46082.0}}))
    assert m.blaetter["T"].werte == {(1, 1): datetime.date(2026, 3, 1), (2, 1): 46082.0}
    assert xl.als_datum(1.0) == datetime.date(1900, 1, 1) and xl.als_datum(60.0) == 60.0
    assert xl.als_datum(0.0, True) == datetime.date(1904, 1, 1)


def test_long_results_come_in_parts(tmp_path):
    zellen = {f"A{i}": (f"B{i}*{i}+{i}", 1.0) for i in range(1, 400)}
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": zellen}))
    st = {"num_ctx": 8192}
    erste = excel.lies(m, st)[0]
    assert len(erste) < 8000 and "Read on with part=2" in erste
    n = int(erste.rsplit(" of ", 1)[1].split(".")[0])
    alles = "".join(excel.lies(m, st, part=i)[0] for i in range(1, n + 1))
    assert all(f"=B{i}*{i}+{i}" in alles for i in range(1, 400)) and "last part" in excel.lies(m, st, part=n)[0]


# ---------------------------------------------------------------- Dateien von Fremden
def test_entities_are_refused(tmp_path):
    for i, kopf in enumerate(('<!DOCTYPE x [<!ENTITY a "b">]>', '<!DOCTYPE x SYSTEM "file:///etc/passwd">')):
        p = schreibe(tmp_path / f"{i}.xlsx", {"T": {"A1": 1.0}}, mehr={"xl/comments1.xml": kopf + "<comments/>",
                     "xl/worksheets/_rels/sheet1.xml.rels": f'<Relationships><Relationship Id="t" Type="{REL}/comments" Target="../comments1.xml"/></Relationships>'})
        with pytest.raises(xl.ExcelFehler, match="DOCTYPE"):
            xl.lesen(p)


def test_zip_bomb_stops_while_unpacking(tmp_path, monkeypatch):
    p = schreibe(tmp_path / "a.xlsx", {"T": {"A1": 1.0}}, blattende={"T": " " * 5_000_000})
    assert p.stat().st_size < 50_000
    monkeypatch.setattr(xl, "MAX_ENTPACKT", 1_000_000)
    with pytest.raises(xl.ExcelFehler, match="entpackt"):
        xl.lesen(p)


def test_nothing_outside_the_zip_is_read(tmp_path):
    (tmp_path / "geheim.xml").write_text("<worksheet/>", encoding="utf-8")
    p = schreibe(tmp_path / "a.xlsx", {"T": {"A1": 1.0}}, mehr={"xl/worksheets/_rels/sheet1.xml.rels":
                 f'<Relationships><Relationship Id="t" Type="{REL}/table" Target="../../../geheim.xml"/>'
                 f'<Relationship Id="u" Type="{REL}/table" Target="file:///etc/passwd" TargetMode="External"/></Relationships>'})
    assert xl.lesen(p).tabellen == {}


def test_too_many_cells_are_cut_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(xl, "MAX_ZELLEN", 50)
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {f"A{i}": 1.0 for i in range(1, 100)}}))
    assert len(m.blaetter["T"].werte) == 50 and "too large" in excel.lies(m, {})[0]


@pytest.mark.parametrize("inhalt, name, grund", [
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", "a.xlsx", "Kennwort"), (b"kein zip", "a.xlsx", "keine lesbare"), (b"", "a.xlsx", "keine lesbare"),
    (b"x", "alt.xls", "als .xlsx speichern")])
def test_unreadable_files_say_why(tmp_path, inhalt, name, grund):
    (tmp_path / name).write_bytes(inhalt)
    with pytest.raises(xl.ExcelFehler, match=grund):
        xl.lesen(tmp_path / name)


# ---------------------------------------------------------------- Vergleich
ARGS = {"menge": "Aufträge!B2:B21", "grenze": "Meine Sätze!B2", "satz": "Satz"}


def test_typed_values_do_not_count_as_proof(datei):
    p = ev.planen(xl.lesen(datei), "Aufträge!D2:D21", ARGS)
    assert len(p.faelle) == 19 and p.ohne == {"formel": ["D6"]} and p.nicht_uebergeben == []
    gut = [0.05 if f["menge"] >= 100 else 0 for f in p.faelle]
    b = ev.auswerten(p, gut)
    assert b.ok and b.text.startswith("MATCH: 19 of 19") and "1 Zellen ohne" in b.hinweis
    b = ev.auswerten(p, [0.05 if f["menge"] > 100 else 0 for f in p.faelle])
    assert not b.ok and "D10: Excel 0.05, your code 0" in b.text and "1 von 19" in b.kurz
    assert not ev.auswerten(p, gut[:-1]).ok


def test_values_left_out_are_named(datei):
    p = ev.planen(xl.lesen(datei), "Aufträge!E2:E21", {"menge": "B2:B21", "preis": "C2:C21"})
    assert sorted(p.nicht_uebergeben) == ["'Meine Sätze'!B1", "'Meine Sätze'!B2"]
    assert ev.planen(xl.lesen(datei), "Aufträge!E2:E21", {"a": "B2:B21", "b": "C2:C21", "c": "D2:D21"}).nicht_uebergeben == []


def test_result_cannot_be_its_own_input(datei):
    with pytest.raises(xl.ExcelFehler, match="Ergebniszellen selbst"):
        ev.planen(xl.lesen(datei), "Aufträge!D2:D21", {"x": "Aufträge!D2:D21"})


def test_missing_and_time_dependent_results_are_no_proof(tmp_path):
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {
        "A1": 1.0, "A2": 2.0, "A3": 3.0, "A4": 4.0, "C1": ("TODAY()", 46000.0),
        "B1": ("A1*2", None), "B2": ("A2+TODAY()", 46002.0), "B3": ("A3+[1]Preise!A1", 9.0), "B4": ("1/0", "#DIV/0!"),
        "D1": ("A1+C1", 46001.0), "E1": ("B1+1", 1.0)}}))
    p = ev.planen(m, "B1:B4", {"x": "A1:A4"})
    assert p.faelle == [] and set(p.ohne) == {"fehlt", "zeit", "extern", "excelfehler"}
    assert not ev.ohne_faelle(p).ok
    assert set(ev.planen(m, "D1", {"x": "A1"}).ohne) == {"zeit"} and set(ev.planen(m, "E1", {"x": "A1"}).ohne) == {"fehlt"}
    assert ev.planen(m, "D1", {"x": "A1", "heute": "C1"}).ohne == {}        # der Code bekommt den gespeicherten Tag


@pytest.mark.parametrize("calc", ['<calcPr fullCalcOnLoad="1"/>', '<calcPr calcMode="manual"/>'])
def test_file_not_calculated_by_excel_never_passes(tmp_path, calc):
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", auftraege(), NAMEN, calc))
    p = ev.planen(m, "Aufträge!D2:D21", ARGS)
    b = ev.auswerten(p, [0.05 if f["menge"] >= 100 else 0 for f in p.faelle])
    assert not b.ok and b.text.startswith("NO PROOF") and "kein Beleg" in b.hinweis


@pytest.mark.parametrize("excelwert, code, ok", [
    (0.1 + 0.2, 0.3, True), (0.3, 0.31, False), (1.0, True, False), (True, True, True), ("", None, True), ("ja", "Ja", False),
    (datetime.date(2026, 1, 2), "2026-01-02T00:00:00", True), (5.0, "5", False), (1.0, float("nan"), False), (0.0, None, False),
    (1.0, {"$error": "ValueError: x"}, False)])
def test_equality(excelwert, code, ok):
    assert ev.gleich(excelwert, code) is ok


def test_results_of_other_languages():
    assert ev.ergebnisse('Hinweis [1]\n[1, "a"]\n', False) == [1, "a"]
    assert ev.ergebnisse("[\n  1,\n  [2]\n]\n", False) == [1, [2]]
    assert ev.ergebnisse("nichts", False) is None and ev.ergebnisse("[1]", True) is None


# ---------------------------------------------------------------- Werkzeug und Ablauf
GUT = '''from datetime import date


def rabatt(menge, grenze, satz):
    print("Ausgabe stört nicht")
    return satz if menge >= grenze else 0
'''


def _agent(root, tmp_path, antworten, text, anhang=None, **kw):
    ev_ = []
    be = FakeBackend(antworten)
    ag = Agent(Project(str(root)), be, settings(tmp_path, permission_mode="alles", **kw), ev_.append)
    ag.project.refresh()
    ag.run_turn(text, anhang)
    return ag, be, ev_


def _hinweise(ereignisse):
    return [e["text"] for e in ereignisse if e["type"] == "notice"]


def test_code_is_run_and_compared(datei, tmp_path):
    root = datei.parent
    (root / "regeln.py").write_text(GUT, encoding="utf-8")
    ag, _, _ = _agent(root, tmp_path, ["ok"], "Hallo")
    aufruf = {"path": "preise.xlsx", "result": "Aufträge!D2:D21", "arguments": ARGS, "function": "regeln.py:rabatt"}
    r = ag.toolbox.run("check_excel", aufruf)
    assert r.ok and "MATCH: 19 of 19" in r.text, r.text
    (root / "regeln.py").write_text(GUT.replace(">=", ">"), encoding="utf-8")
    r = ag.toolbox.run("check_excel", {**aufruf, "arguments": json.dumps(ARGS)})
    assert not r.ok and "1 of 19" in r.text
    (root / "regeln.py").write_text("def rabatt(m): return 0", encoding="utf-8")
    r = ag.toolbox.run("check_excel", aufruf)
    assert not r.ok and "no value for m; unknown " in r.text and "no value was checked" in r.text and "DIFFERENT" not in r.text
    (root / "regeln.py").write_text("kaputt(", encoding="utf-8")
    r = ag.toolbox.run("check_excel", aufruf)
    assert not r.ok and "NOT COMPARED" in r.text and "SyntaxError" in r.text
    assert not ag.toolbox.run("check_excel", {**aufruf, "function": "../x.py:f"}).ok
    from kern.config import data_dir
    assert not [p for p in (data_dir() / "excel-vergleich").rglob("*") if p.is_file()]        # Werte bleiben nicht liegen


@pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")
def test_other_language_through_a_command(datei, tmp_path):
    root = datei.parent
    (root / "pruefe.js").write_text(
        "const d = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));\n"
        "console.log(JSON.stringify(d.cases.map((c) => { const a = {...d.fixed, ...c}; return a.menge >= a.grenze ? a.satz : 0; })));", encoding="utf-8")
    ag, _, _ = _agent(root, tmp_path, ["ok"], "Hallo")
    r = ag.toolbox.run("check_excel", {"path": "preise.xlsx", "result": "Aufträge!D2:D21", "arguments": ARGS, "command": "node pruefe.js {cases}"})
    assert r.ok, r.text


def test_comparison_asks_before_running_code(datei, tmp_path):
    (datei.parent / "regeln.py").write_text(GUT, encoding="utf-8")
    ag, _, _ = _agent(datei.parent, tmp_path, ["ok"], "Hallo")
    ag.settings.values["permission_mode"] = "fragen"
    gefragt = []
    ag.toolbox.ask = lambda art, d: gefragt.append((art, d["command"])) or "nein"
    r = ag.toolbox.run("check_excel", {"path": "preise.xlsx", "result": "Aufträge!D2:D21", "arguments": ARGS, "function": "regeln.py:rabatt"})
    assert not r.ok and gefragt[0][0] == "command" and "vergleich_regeln_py_rabatt" in gefragt[0][1]


def test_command_excel_counts_missing_rules(datei, tmp_path):
    ag, be, e = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), "1. Ab 100 Stück gibt es 5 % Rabatt (Aufträge!D2:D21, 'Meine Sätze'!B9).",
        "2. Der Betrag wird auf Cent gerundet (Aufträge!E2:E21). Die Grenze steht in 'Meine Sätze'!B2."], "/excel preise.xlsx")
    fragen = [str(m["content"]) for m in ag.history if m["role"] == "user"]
    assert "Aufträge!E2:E21" in fragen[-1] and "empty in the file" in fragen[-1] and "B9" in fragen[-1]
    assert any("Alle 2 Formelgruppen" in t for t in _hinweise(e))
    assert not any(x["type"] == "changes" for x in e)


def test_price_table_counts_as_the_rule_of_a_lookup(tmp_path):
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"T": {"D2": ("VLOOKUP(E2,Preise!$A$2:$B$4,2,FALSE)", 1.0), "D3": ("VLOOKUP(E3,Preise!$A$2:$B$4,2,FALSE)*2", 1.0)},
                                                "Preise": {"A2": "x", "B2": 1.0}}))
    assert [g.erste for g in excel.fehlend(m, "Der Preis steht in Preise!A1:B4.")] == [(3, 4)]
    assert len(excel.fehlend(m, "Der Preis hängt vom Artikel ab.")) == 2


def test_no_part_after_the_last(datei):
    m = xl.lesen(datei)
    assert "no more parts" in excel.lies(m, {"num_ctx": 32768})[0]
    assert "Aufträge" not in excel.lies(m, {"num_ctx": 32768}, part=2)[0]


def test_command_excel_with_complete_answer_asks_nothing(datei, tmp_path):
    ag, be, e = _agent(datei.parent, tmp_path, [("read_excel", {"path": "preise.xlsx"}), "Rabatt D2:D21, Betrag E2:E21."], "/excel preise.xlsx")
    assert sum(m["role"] == "user" for m in ag.history) == 1 and any("Alle 2 Formelgruppen" in t for t in _hinweise(e))


def test_code_without_comparison_is_called_out(datei, tmp_path):
    ag, be, e = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "regeln.py", "content": GUT}), "Fertig, alles geprüft."]
        + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=12)
    assert any("check_excel" in str(m["content"]) for m in ag.history if m["role"] == "user" and "[The code in" in str(m["content"]))
    assert any("nicht mit den Werten aus Excel verglichen" in t for t in _hinweise(e))


def test_code_with_comparison(datei, tmp_path):
    ag, be, e = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "regeln.py", "content": GUT}),
        ("check_excel", {"path": "preise.xlsx", "result": "Aufträge!D2:D21", "arguments": ARGS, "function": "regeln.py:rabatt"})]
        + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=12)
    h = _hinweise(e)
    assert any("19 von 19 Zellen stimmen" in t for t in h) and not any("nicht mit den Werten" in t for t in h), h


BETRAG = """
from decimal import Decimal, ROUND_HALF_UP


def betrag(menge, preis, rabatt):
    return float(Decimal(f"{menge * preis * (1 - rabatt):.15g}").quantize(Decimal("1e-2"), ROUND_HALF_UP))
"""
RUF_D = ("check_excel", {"path": "preise.xlsx", "result": "Aufträge!D2:D21", "arguments": ARGS, "function": "regeln.py:rabatt"})
RUF_E = ("check_excel", {"path": "preise.xlsx", "result": "Aufträge!E2:E21", "function": "regeln.py:betrag",
                         "arguments": {"menge": "Aufträge!B2:B21", "preis": "Aufträge!C2:C21", "rabatt": "Aufträge!D2:D21"}})


def _karte(e):
    return next(x["result"] for x in reversed(e) if x["type"] == "turn_end")


def test_complete_comparison_replaces_the_self_test(datei, tmp_path):
    ag, be, e = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "regeln.py", "content": GUT + BETRAG}), RUF_D, RUF_E]
        + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=14, selftest=True)
    assert _karte(e)["check"] == "excel" and _karte(e)["ok"] is True, _karte(e)
    assert not any("Selbsttest" in t or "Nicht mit Excel" in t for t in _hinweise(e)), _hinweise(e)


def test_open_comparisons_are_asked_for_and_named(datei, tmp_path):
    falsch = GUT + "\n\ndef betrag(menge, preis, rabatt):\n    return menge * preis\n"
    lauf = [("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "regeln.py", "content": falsch}), RUF_D]
    ag, _, e = _agent(datei.parent, tmp_path, lauf + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=14, selftest=True)
    assert any("have not been compared with Excel yet:\n- result Aufträge!E2:E21" in str(m["content"]) for m in ag.history if m["role"] == "user")
    assert "Nicht mit Excel verglichen: Aufträge!E2:E21." in _hinweise(e) and _karte(e)["check"] != "excel"
    (datei.parent / "regeln.py").unlink()
    ag, _, e = _agent(datei.parent, tmp_path, lauf + [RUF_E] + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=14, selftest=True)
    assert any("still differ from Excel: Aufträge!E2:E21" in str(m["content"]) for m in ag.history if m["role"] == "user")
    assert _karte(e)["check"] == "excel" and _karte(e)["ok"] is False
    assert "Diese Ergebnisse weichen noch von Excel ab: Aufträge!E2:E21." in _hinweise(e)


def test_earlier_comparisons_are_repeated_after_a_change(datei, tmp_path):
    # Die Korrektur am Betrag macht den schon verglichenen Rabatt kaputt: Der alte Erfolg darf nicht stehen bleiben
    ag, _, e = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "regeln.py", "content": GUT + BETRAG}), RUF_D,
        ("write_file", {"path": "regeln.py", "content": GUT.replace(">=", ">") + BETRAG}), RUF_E]
        + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=14, selftest=True)
    assert _karte(e)["ok"] is False and any("weichen noch von Excel ab: Aufträge!D2:D21" in t for t in _hinweise(e)), _hinweise(e)


def test_rounding_like_excel_is_explained(tmp_path):
    def werte(f):
        return [f(x["menge"] * x["preis"]) for x in p.faelle]
    a = {"A1": "Menge", "B1": "Preis", "C1": "Betrag"}
    for i, (menge, preis, betrag) in enumerate([(1.0, 0.125, 0.13), (1.0, 0.375, 0.38), (3.0, 0.375, 1.13), (2.0, 1.0, 2.0)], 2):
        a |= {f"A{i}": menge, f"B{i}": preis, f"C{i}": (f"ROUND(A{i}*B{i},2)", betrag)}
    p = ev.planen(xl.lesen(schreibe(tmp_path / "r.xlsx", {"T": a})), "T!C2:C5", {"menge": "T!A2:A5", "preis": "T!B2:B5"})
    b = ev.auswerten(p, werte(lambda x: round(x, 2)))
    assert not b.ok and "Only the rounding differs" in b.text and 'quantize(Decimal("1e-2"), ROUND_HALF_UP)' in b.text
    from decimal import Decimal, ROUND_HALF_UP
    assert ev.auswerten(p, werte(lambda x: float(Decimal(f"{x:.15g}").quantize(Decimal("1e-2"), ROUND_HALF_UP)))).ok       # der Rat stimmt
    assert "Only the rounding" not in ev.auswerten(p, werte(lambda x: x + 1)).text


def test_python_order_gets_no_plan_question_and_no_abap_rules(datei, tmp_path):
    # Der Auftrag nennt seine Schritte selbst; eine Plan-Frage hielt ihn auf, bevor die Datei gelesen war
    ag, be, e = _agent(datei.parent, tmp_path, [("read_excel", {"path": "preise.xlsx"})] + ["Fertig."] * 4,
                       "/excel preise.xlsx als Python", max_steps=6, plan_mode="gross")
    assert not [x for x in e if x["type"] == "permission" and x["kind"] == "plan"]
    assert not any("ABAP rules" in str(m["content"]) for m in ag.history)


def _preisliste(n, kopf=1):
    """n Artikel, nachgeschlagen aus Zeile 2 bis 5; dazu ein Index/Vergleich über zwei Spalten."""
    p = {"A1": "Artikel", "B1": "Preis"} | {f"{s}{i + 2}": w for i in range(n) for s, w in (("A", f"T{i}"), ("B", i + 0.5))}
    a = {"A1": "Artikel", "B1": "Preis", "C1": "Doppelt"}
    for i in range(2, 6):
        a |= {f"A{i}": f"T{i - 2}", f"B{i}": (f"VLOOKUP(A{i},Preise!$A$2:$B${n + 1},2,FALSE)", i - 1.5),
              f"C{i}": (f"INDEX(Preise!$B$2:$B${n + 1},MATCH(A{i},Preise!$A$2:$A${n + 1},0))*2", 2 * i - 3.0)}
    return {"Angebot": a, "Preise": p}


def test_small_price_lists_are_shown_in_full(tmp_path):
    t = "\n".join(excel.bloecke(xl.lesen(schreibe(tmp_path / "a.xlsx", _preisliste(3)))))
    assert t.count("Lookup table") == 1 and "Lookup table Preise!A2:B4, all 3 rows (Artikel | Preis):" in t
    assert all(z in t for z in ('- "T0" | 0.5', '- "T1" | 1.5', '- "T2" | 2.5'))
    gross = "\n".join(excel.bloecke(xl.lesen(schreibe(tmp_path / "b.xlsx", _preisliste(500)))))
    assert "500 rows, not shown here. Read it with cells=Preise!A2:B501" in gross and "T300" not in gross


def test_wrong_argument_names_the_right_cells(datei):
    m = xl.lesen(datei)
    for falsch in ("[0, 0.05]", "regeln.py:rabatt(B2:B21)", "Aufträge!E2:E21"):
        with pytest.raises(xl.ExcelFehler) as e:
            ev.planen(m, "Aufträge!E2:E21", {"rabatt": falsch})
        assert 'Aufträge!B2:B21 "Menge"; Aufträge!C2:C21 "Preis"; Aufträge!D2:D21 "Rabatt"' in str(e.value), falsch


def test_suggested_cells_really_reproduce_the_results(datei):
    # Was die App vorschlägt, muss als Argument taugen
    m = xl.lesen(datei)
    orte = [x.split(' "')[0] for x in excel.eingaben(m, excel.bereich(m, "Aufträge!E2:E21"))]
    p = ev.planen(m, "Aufträge!E2:E21", dict(zip(("menge", "preis", "rabatt"), orte)))
    werte = [round(f["menge"] * f["preis"] * (1 - f["rabatt"]), 2) for f in p.faelle]
    assert len(werte) == 20 and ev.auswerten(p, werte).ok and not p.nicht_uebergeben


def test_call_problems_are_not_reported_as_wrong_values(datei, tmp_path):
    root = datei.parent
    ag, _, _ = _agent(root, tmp_path, ["ok"], "Hallo")
    aufruf = {"path": "preise.xlsx", "result": "Aufträge!E2:E21", "function": "regeln.py:betrag",
              "arguments": {"menge": "Aufträge!B2:B21", "rabatt": "Aufträge!D2:D21"}}
    (root / "regeln.py").write_text("def betrag(menge, preis, rabatt):\n    return 0\n", encoding="utf-8")
    r = ag.toolbox.run("check_excel", aufruf)
    assert not r.ok and "betrag(menge, preis, rabatt) was called with the arguments menge, rabatt: no value for preis" in r.text
    assert 'Aufträge!C2:C21 "Preis"' in r.text and ag.toolbox.excel_vergleich is None      # zählt nicht als Vergleich
    (root / "regeln.py").write_text("def betrag(menge):\n    return 0\n", encoding="utf-8")       # Rabatt steht als Konstante im Code
    r = ag.toolbox.run("check_excel", aufruf)
    assert not r.ok and "in 'arguments' only: menge. Leave out rabatt" in r.text and "Do not change the code" in r.text
    (root / "regeln.py").write_text("def preis(a):\n    return 1\n\n\ndef summe(menge, rabatt):\n    return menge * preis()\n", encoding="utf-8")
    r = ag.toolbox.run("check_excel", aufruf)
    assert not r.ok and "has no function betrag. It has: preis, summe" in r.text
    r = ag.toolbox.run("check_excel", {**aufruf, "function": "regeln.py:summe"})
    assert not r.ok and "same error in all 20 cases" in r.text and "(line 6: return menge * preis())" in r.text
    assert "- E2: Excel" not in r.text and "bricht" in r.summary


def test_ranges_are_named_once_after_the_first_code(datei, tmp_path):
    ag, _, _ = _agent(datei.parent, tmp_path, [
        ("read_excel", {"path": "preise.xlsx"}), ("write_file", {"path": "notiz.json", "content": "{}"}),
        ("write_file", {"path": "regeln.py", "content": GUT}), ("write_file", {"path": "zwei.py", "content": GUT})]
        + ["Fertig."] * 6, "/excel preise.xlsx als Python", max_steps=12)
    treffer = [m for m in ag.history if m["role"] == "tool" and "one call per result range" in str(m["content"])]
    assert len(treffer) == 1 and "regeln.py" in treffer[0]["content"], treffer
    assert '- result Aufträge!D2:D21: Aufträge!B2:B21 "Menge"' in treffer[0]["content"]


def test_expand_chooses_rules_or_code():
    assert befehle.expand("/excel preise.xlsx")["modus"] == "antwort"
    assert befehle.expand("/excel python.xlsx")["modus"] == "antwort"
    c = befehle.expand("/excel preise.xlsx als C#")
    assert c["modus"] == "aendern" and "check_excel" in c["prompt"] and "preise.xlsx als C#" in c["prompt"]


def test_attached_workbook_in_free_chat_and_read_only(datei, tmp_path):
    a = attachments.save("Angebot März.xlsx", base64.b64encode(datei.read_bytes()).decode())
    assert a["kind"] == "excel"
    leer = tmp_path / "leer"
    leer.mkdir()
    ag, be, _ = _agent(leer, tmp_path, ["Rabatt ab 100."], "Welche Regeln stecken darin?", [a["id"]], work_mode="chat")
    frage = next(str(m["content"]) for m in ag.history if m["role"] == "user")
    assert "=IF(B2>='Meine Sätze'!$B$2,Satz,0)" in frage
    namen = [t["function"]["name"] for t in ag._tools()]
    assert "read_excel" in namen and "check_excel" not in namen
    ag._mappen_ids.clear()                                     # wieder geöffnete Unterhaltung: Kennung steht im Verlauf
    assert ag.toolbox.run("read_excel", {"path": "Angebot März.xlsx", "cells": "Meine Sätze!A1:B2"}).ok


def test_tools_only_when_there_is_a_workbook(tmp_path, datei):
    leer = tmp_path / "leer"
    leer.mkdir()
    (leer / "a.py").write_text("x = 1\n", encoding="utf-8")
    ag, _, _ = _agent(leer, tmp_path, ["ok"], "Hallo")
    assert not {"read_excel", "check_excel"} & {t["function"]["name"] for t in ag._tools()}
    ag, _, _ = _agent(datei.parent, tmp_path, ["ok"], "Hallo")
    assert {"read_excel", "check_excel"} <= {t["function"]["name"] for t in ag._tools()}
    ag.settings.values["unattended"] = True                           # Modellvergleich bleibt vergleichbar
    assert "read_excel" not in {t["function"]["name"] for t in ag._tools()}


def test_read_file_leads_to_the_workbook(datei, tmp_path):
    ag, _, _ = _agent(datei.parent, tmp_path, ["ok"], "Hallo")
    assert "Formulas" in ag.toolbox.run("read_file", {"path": "preise.xlsx"}).text or \
        "formulas in 2 groups" in ag.toolbox.run("read_file", {"path": "preise.xlsx"}).text


def test_input_rules_from_another_sheet_and_unknown_ones(tmp_path):
    ende = ('<dataValidations><dataValidation type="whole" operator="neuartig" sqref="A2"><formula1>5</formula1></dataValidation></dataValidations>'
            '<extLst><ext xmlns:x14="u" xmlns:xm="v"><x14:dataValidations><x14:dataValidation type="list"><x14:formula1><xm:f>Listen!$A$1:$A$3</xm:f>'
            '</x14:formula1><xm:sqref>B2:B9</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>')
    m = xl.lesen(schreibe(tmp_path / "a.xlsx", {"S": {"A1": "x", "A2": 1.0}, "Listen": {"A1": "rot"}}, blattende={"S": ende}))
    assert m.blaetter["S"].regeln == [("A2", "allowed input: whole 5"), ("B2:B9", "allowed input: one of Listen!$A$1:$A$3")]


def test_names_that_refer_to_each_other_many_times():
    """Jeder Name nennt den nächsten vierzigmal: Ohne Merkliste wüchse der Aufwand exponentiell."""
    m = xl.Mappe("a")
    m.blaetter["T"] = xl.Blatt("T")
    m.namen = {(f"name_{i}_x", ""): (f"name_{i}_x", "+".join([f"name_{i + 1}_x"] * 40)) for i in range(60)}
    m.namen[("name_60_x", "")] = ("name_60_x", "T!A1")
    m.namen[("name_30_x", "")] = ("name_30_x", "name_31_x+name_0_x")       # auch im Kreis
    bereiche, gruende = m.bezuege("name_0_x", "T")
    assert [(b.blatt, b.z1, b.s1) for b in bereiche] == [("T", 1, 1)] and not gruende
    assert m.bezuege("name_0_x", "T")[0] == bereiche                       # die Merkliste gilt nur je Formel


# ---------------------------------------------------------------- Blätter, die für das ganze Lesen zu groß sind
@pytest.fixture
def gross(tmp_path, monkeypatch):
    """Gesehen 1.1.2027: 525.461 Zeilen wurden zu 51.966, und das zweite Blatt galt als leer."""
    monkeypatch.setattr(xl, "MAX_ZELLEN", 500)
    monkeypatch.setattr(xl, "ANFANG_ZELLEN", 20)
    blatt = {f"{s}{i}": float(i) if i > 1 else f"Spalte {s}" for i in range(1, 3001) for s in "AB"}
    return schreibe(tmp_path / "gross.xlsx", {"Jahr 1": blatt, "Jahr 2": {**blatt, "A3001": "Ende"}, "Klein": {"A1": "da"}})


def test_large_sheets_name_their_real_size(gross):
    m = xl.lesen(gross)
    text, kurz = excel.lies(m, {})
    assert "'Jahr 1': A1:B3000" in text and "'Jahr 2': A1:B3001" in text and ": empty" not in text and "typed values" not in text
    assert m.blaetter["Klein"].werte and not m.blaetter["Klein"].gekuerzt and "teilweise" in kurz
    assert "teilweise" not in excel.lies(m, {}, sheet="Klein")[1]


def test_any_part_of_a_large_sheet_can_be_read(gross, monkeypatch):
    m = xl.lesen(gross)
    assert 'A1: "Spalte A"' in excel.lies(m, {}, cells="'Jahr 2'!A1:B10")[0]
    text = excel.lies(m, {}, cells="'Jahr 2'!A2999:B3005")[0]
    assert "A2999: 2999 | B2999: 2999" in text and 'A3001: "Ende"' in text and "A2998" not in text
    assert excel.lies(m, {}, cells="'Jahr 1'!A:B")[1] == "'Jahr 1'!A1:B3000"
    assert "all empty" in excel.lies(m, {}, cells="'Jahr 1'!A4000:B4001")[0]


def test_rows_are_skipped_without_losing_any(gross, monkeypatch):
    """Gleiches Ergebnis wie ohne die Abkürzung, auch wenn die Datei in kleinen Stücken ankommt."""
    m, teil = xl.lesen(gross), "xl/worksheets/sheet2.xml"
    roh = zipfile.ZipFile(gross).read(teil)
    for n in (700, 4096, len(roh)):
        stuecke = [roh[i:i + n] for i in range(0, len(roh), n)]
        kurz = b"".join(xl._ab_zeile(iter(stuecke), 2500))
        assert kurz.count(b'<row r="2500"') == 1 and kurz.endswith(roh[roh.index(b'<row r="2500"'):]) and kurz.startswith(roh[:roh.index(b"<row")])
        monkeypatch.setattr(xl._Zip, "stuecke", lambda self, name, s=stuecke: iter(s))
        assert xl._letzte_zeile(xl._Zip(gross), teil) == 3001
    assert len(roh) > 2 * len(kurz) or n == len(roh)
    assert m.blaetter["Jahr 2"].zeilen == 3001


def test_rows_without_numbers_and_shared_formulas(tmp_path, monkeypatch):
    monkeypatch.setattr(xl, "MAX_ZELLEN", 50)
    p = schreibe(tmp_path / "a.xlsx", {"T": {"A1": 1.0, **{f"A{i}": f'<c r="A{i}"><f t="shared" si="0"' + (f' ref="A2:A900">A1+1</f>' if i == 2 else "/>")
                                                          + f"<v>{i}</v></c>" for i in range(2, 901)}}})
    assert "A850: 850 [=A849+1]" in excel.lies(xl.lesen(p), {}, cells="A850:A851")[0]
    ohne = tmp_path / "b.xlsx"
    with zipfile.ZipFile(p) as alt, zipfile.ZipFile(ohne, "w") as neu:
        for n in alt.namelist():
            d = alt.read(n)
            neu.writestr(n, b"<worksheet><sheetData>" + b"<row><c><v>7</v></c></row>" * 900 + b"</sheetData></worksheet>" if "sheet1.xml" in n else d)
    m = xl.lesen(ohne)
    assert m.blaetter["T"].zeilen == 900 and "A900: 7" in excel.lies(m, {}, cells="A899:A905")[0]


def test_unknown_size_is_said(gross, monkeypatch):
    monkeypatch.setattr(xl, "MAX_DURCHLAUF", 10)
    text = excel.lies(xl.lesen(gross), {})[0]
    assert "'Jahr 1': more than 250 rows" in text and "how far is unknown" in text


def test_cells_behind_the_part_read_are_not_called_empty(gross):
    m = xl.lesen(gross)
    assert excel.erfunden(m, "Siehe 'Jahr 1'!A2000 und Klein!C9") == ["Klein!C9"]
    with pytest.raises(xl.ExcelFehler, match="nur bis Zeile"):
        ev.planen(m, "'Jahr 1'!B2000:B2010", {"a": "A2000:A2010"})
    assert "keine Formeln" in excel.bilanz(m, "x") and "zu groß" in excel.bilanz(m, "x")


def _jahresblatt(ab, tage, kopf=("Rechnung", "Datum", "Menge")):
    z = {f"{s}1": k for s, k in zip("ABC", kopf)}
    for i in range(tage):
        z |= {f"A{i + 2}": float(i), f"B{i + 2}": ab + datetime.timedelta(days=i), f"C{i + 2}": 1.0}
    return z


@pytest.mark.parametrize("gekuerzt", [False, True])
def test_days_in_two_sheets_are_named(tmp_path, monkeypatch, gekuerzt):
    """Gesehen 01.01.2027: 1. bis 9. Dezember in beiden Jahresblättern, der Umsatz zählte doppelt."""
    if gekuerzt:
        monkeypatch.setattr(xl, "MAX_ZELLEN", 300)
        monkeypatch.setattr(xl, "ANFANG_ZELLEN", 20)
    d = datetime.date
    def text(**blaetter):
        return excel.lies(xl.lesen(schreibe(tmp_path / "a.xlsx", blaetter)), {})[0]
    t = text(Alt=_jahresblatt(d(2009, 12, 1), 374), Neu=_jahresblatt(d(2010, 12, 1), 374))
    assert "overlap: both cover 2010-12-01 to 2010-12-09" in t and ("too large" in t) is gekuerzt
    assert "overlap" not in text(Alt=_jahresblatt(d(2009, 12, 1), 365), Neu=_jahresblatt(d(2010, 12, 1), 365))
    assert "overlap" not in text(Alt=_jahresblatt(d(2009, 12, 1), 30), Neu=_jahresblatt(d(2009, 12, 1), 30, ("Kunde", "Datum", "Menge")))
