"""Makros in echtem Excel und Add-ins in Office (kern/office.py, kern/plugins/vsto/probe.py).

Office selbst gibt es auf den Testrechnern nicht. Unter Windows laufen deshalb das echte PowerShell-Skript, echte Meldungsfenster, der echte
Build und die echte Registrierung, nur das Objekt „Excel“ ist nachgestellt."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import office  # noqa: E402
from kern.plugins.vsto import addin, probe  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402

windows = pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell")


# ---------------------------------------------------------------- Regeln (überall)
def _meldung(titel, *knoepfe, klasse="#32770"):
    return {"id": 1, "klasse": klasse, "titel": titel, "text": "x", "knoepfe": {k: 7 for k in knoepfe}}


def test_only_plain_notices_are_confirmed():
    assert office.antwort(_meldung("Fertig", "OK"), "makro", []) == "OK"
    assert office.antwort(_meldung("Frage", "Ja", "Nein"), "makro", []) is None
    wahl = ["ja"]
    assert office.antwort(_meldung("Frage", "Ja", "Nein"), "makro", wahl) == "Ja" and wahl == []       # gilt einmal
    assert office.antwort(_meldung("Frage", "Ja", "Nein"), "makro", wahl) is None
    assert office.antwort(_meldung("Maske", "OK", klasse="ThunderDFrame"), "makro", []) is None
    fehler = _meldung("Microsoft Visual Basic for Applications", "OK", "Hilfe")
    assert office.antwort(fehler, "uebersetzen", []) == "OK"                      # danach steht die Marke auf der Zeile
    assert office.antwort(_meldung("Microsoft Visual Basic", "Beenden", "Debuggen"), "makro", ["Beenden"]) is None


def test_vba_files_are_prepared_for_the_import(tmp_path):
    q = tmp_path / "q"
    q.mkdir()
    (q / "a.bas").write_bytes('Attribute VB_Name = "modA"\nSub Grüße()\nEnd Sub\n'.encode())
    m = office.vba_modul(q / "a.bas", tmp_path)
    assert m["name"] == "modA" and Path(m["pfad"]).read_bytes() == 'Attribute VB_Name = "modA"\r\nSub Grüße()\r\nEnd Sub\r\n'.encode("cp1252")
    (q / "ohne kopf.bas").write_text("Sub B()\nEnd Sub\n")
    assert office.vba_modul(q / "ohne kopf.bas", tmp_path)["name"] == "ohne_kopf"
    assert b'VB_Name = "ohne_kopf"' in (tmp_path / "ohne kopf.bas").read_bytes()
    (q / "DieseArbeitsmappe.cls").write_text('VERSION 1.0 CLASS\nBEGIN\n  MultiUse = -1\nEND\nAttribute VB_Name = "DieseArbeitsmappe"\n'
                                             'Attribute VB_Exposed = True\nOption Explicit\nSub X()\nEnd Sub\n')
    assert office.vba_modul(q / "DieseArbeitsmappe.cls", tmp_path)["code"] == "Option Explicit\r\nSub X()\r\nEnd Sub\r\n"


def test_arguments_from_the_model():
    assert office.makros_lesen(["modA.Los()", {"name": "Summe", "arguments": [1, "zwei"]}]) == [
        {"name": "modA.Los", "werte": []}, {"name": "Summe", "werte": [1, "zwei"]}]
    for falsch in ("Shell \"x\"", "a.b.c", "", {"name": "A", "arguments": [{"x": 1}]}):
        with pytest.raises(ValueError):
            office.makros_lesen([falsch])
    assert [(b["blatt"], b["bereich"]) for b in office.bereiche_lesen(["Test!A1:C3", "'Mein ''Blatt'!$B$2", "Test!Ergebnis"])] == [
        ("Test", "A1:C3"), ("Mein 'Blatt", "$B$2"), ("Test", "Ergebnis")]
    with pytest.raises(ValueError):
        office.bereiche_lesen(["A1"])


@pytest.fixture
def kasten(tmp_path, monkeypatch):
    root = tmp_path / "p"
    (root / "src").mkdir(parents=True)
    (root / "src" / "modA.bas").write_text('Attribute VB_Name = "modA"\nSub Los()\nEnd Sub\n')
    (root / "Mappe.xlsm").write_bytes(b"PK\x03\x04echt")
    monkeypatch.setattr(office, "installiert", lambda p: True)
    projekt = Project(str(root))
    projekt.refresh()
    fragen = []
    tb = Toolbox(projekt, settings(tmp_path, permission_mode="alles"), lambda art, d: fragen.append((art, d)) or tb.sagt, lambda: False)
    tb.sagt, tb.fragen = "ja", fragen
    return tb


def test_always_asks_and_works_on_a_copy(kasten, monkeypatch):
    laeufe = []

    def lauf(auftrag, sekunden, knoepfe, halt):
        laeufe.append((auftrag, Path(auftrag["mappe"]).read_bytes(), [Path(m["pfad"]).is_file() for m in auftrag["module"]]))
        Path(auftrag["mappe"]).write_bytes(b"vom Makro geaendert")
        return {"ergebnisse": [{"ergebnis": "makro", "name": "modA.Los", "ok": True, "wert": "3"}], "meldungen": [], "abbruch": "", "schritt": "ende"}
    monkeypatch.setattr(office, "lauf", lauf)
    a = {"macros": [{"name": "modA.Los"}], "workbook": "Mappe.xlsm", "modules": ["src"], "buttons": ["Ja"]}
    kasten.sagt = "nein"
    r = kasten.run("run_macro", a)
    assert not r.ok and "did not allow" in r.text and not laeufe
    kasten.sagt = "ja"
    r = kasten.run("run_macro", a)
    assert r.ok and "modA.Los: finished, returned 3" in r.text, r.text
    assert [f[0] for f in kasten.fragen] == ["macro", "macro"]                       # auch bei „Alles ohne Nachfrage“
    assert kasten.fragen[0][1]["modules"] == ["src/modA.bas"] and kasten.fragen[0][1]["buttons"] == ["Ja"]
    assert laeufe[0][1] == b"PK\x03\x04echt" and laeufe[0][2] == [True]
    assert (kasten.project.root / "Mappe.xlsm").read_bytes() == b"PK\x03\x04echt" and not Path(laeufe[0][0]["mappe"]).exists()
    kasten.settings.values["unattended"] = True
    assert not kasten.run("run_macro", a).ok and len(laeufe) == 1


def test_downloaded_workbooks_stay_blocked(kasten, monkeypatch):
    """Office sperrt Makros in Dateien mit dieser Markierung. In der Kopie fehlt sie, darum lehnt die App vorher ab."""
    laeufe = []
    monkeypatch.setattr(office, "lauf", lambda *a: laeufe.append(a) or {"ergebnisse": [], "meldungen": [], "abbruch": "", "schritt": "ende"})
    a = {"macros": ["modA.Los"], "workbook": "Mappe.xlsm"}
    marke = Path(f"{kasten.project.root / 'Mappe.xlsm'}:Zone.Identifier")       # unter Windows ein Datenstrom der Datei selbst
    for text in ("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://example.org/x\r\n", "[ZoneTransfer]\nZoneId=4\n", "?"):
        marke.write_text(text, encoding="utf-8", newline="")
        r = kasten.run("run_macro", a)
        assert not r.ok and "downloaded from the internet" in r.text and not laeufe and kasten.fragen == []
    marke.write_text("[ZoneTransfer]\nZoneId=1\n", encoding="utf-8")            # eigenes Netz
    kasten.run("run_macro", a)
    assert len(laeufe) == 1


def test_bad_files_are_refused_before_asking(kasten):
    for a in ({"macros": ["A"], "workbook": "src/modA.bas"}, {"macros": ["A"], "modules": ["Mappe.xlsm"]}, {"macros": []},
              {"macros": ["A"], "workbook": "../fremd.xlsm"}):
        assert not kasten.run("run_macro", a).ok
    assert kasten.fragen == []


def test_offered_only_with_excel_and_vba(kasten, tmp_path, monkeypatch):
    s = kasten.settings
    assert [t["function"]["name"] for t in office.specs(kasten.project, s)] == ["run_macro"]
    monkeypatch.setattr(office, "installiert", lambda p: False)
    assert office.specs(kasten.project, s) == []


def test_report_says_what_happened():
    text, ok, kurz = office.bericht({"ergebnisse": [{"ergebnis": "uebersetzt", "ok": False, "wo": {"modul": "modA", "zeile": 4, "code": " x = 1 +"}}],
                                     "meldungen": [{"titel": "Microsoft Visual Basic", "text": "Syntaxfehler", "knoepfe": ["OK", "Hilfe"], "gedrueckt": "OK"}],
                                     "abbruch": "", "schritt": "ende"}, 60)
    assert not ok and "module modA, line 4" in text and "Syntaxfehler" in text and kurz
    text, ok, _ = office.bericht({"ergebnisse": [], "meldungen": [{"titel": "Frage", "text": "Sicher?", "knoepfe": ["Ja", "Nein"], "gedrueckt": ""}],
                                  "abbruch": "meldung", "schritt": "makro", "name": "Los"}, 60)
    assert not ok and "during “Los”" in text and "Ja, Nein" in text


# ---------------------------------------------------------------- Windows: echtes Skript, echte Fenster
ATTRAPPE = r"""
Add-Type -AssemblyName System.Windows.Forms
function Objekt($werte, $methoden) {
  $o = New-Object PSObject -Property $werte
  foreach ($k in $methoden.Keys) { $o | Add-Member ScriptMethod $k $methoden[$k] }
  $o
}
function Neue {
  if ($a.addin) {
    $x = Objekt @{ ProgId = 'Demo'; Connect = $true } @{}
    return Objekt @{ DisplayAlerts = 1; Workbooks = (Objekt @{} @{ Add = { 1 } }); COMAddIns = @($x) } @{ Quit = { } }
  }
  $zelle = Objekt @{ Count = 1; Rows = @{ Count = 1 }; Columns = @{ Count = 1 }; Cells = (Objekt @{} @{ Item = { @{ Value2 = 'Gr' + [char]252 + 'n' } } }) } @{}
  $script:zelle = $zelle
  $blatt = Objekt @{} @{ Range = { $script:zelle } }
  $script:blatt = $blatt
  $komp = Objekt @{ Count = 0 } @{ Import = { param($p) [IO.File]::Copy($p, $p + '.da') } }
  $mappe = Objekt @{ Name = "Ma'ppe.xlsm"; VBProject = @{ VBComponents = $komp }; Worksheets = (Objekt @{} @{ Item = { $script:blatt } }) } @{ Close = { } ; SaveAs = { } }
  $script:mappe = $mappe
  Objekt @{ DisplayAlerts = 1; EnableEvents = $true; AutomationSecurity = 0; Workbooks = (Objekt @{} @{ Open = { $script:mappe }; Add = { $script:mappe } }) } @{ Quit = { } }
}
function Starte($app, $werte) {
  if ($werte[0] -like '*!Summe') { return $werte[1] + $werte[2] }
  if ($werte[0] -like '*!Hinweis') { $null = [Windows.Forms.MessageBox]::Show("Es wurden 3 Zeilen ge$([char]228)ndert.", 'Fertig'); return 'gelesen' }
  if ($werte[0] -like '*!Frage') { return [Windows.Forms.MessageBox]::Show('Wirklich?', 'Frage', 'YesNo') }
  if ($werte[0] -like '*!Lange') { Start-Sleep -Seconds 60 }
  throw 'Makro nicht gefunden'
}
"""


@pytest.fixture
def excel(monkeypatch):
    monkeypatch.setattr(office, "ATTRAPPE", ATTRAPPE)
    monkeypatch.setitem(office.PROGRAMME, "Excel", "POWERSHELL.EXE")
    monkeypatch.setattr(office, "_eigener", lambda exe, vorher: next(
        (p for p, (n, eltern) in office._prozesse().items() if n == exe and eltern == os.getpid()), None))


def _lauf(*makros, knoepfe=(), sekunden=60, **mehr):
    return office.lauf({"programm": "Excel", "mappe": "x.xlsm", "makros": office.makros_lesen(list(makros)), **mehr}, sekunden, knoepfe)


@windows
def test_script_runs_macros_and_reads_cells(excel, tmp_path):
    (tmp_path / "modA.bas").write_text("Sub A()\nEnd Sub\n")
    (tmp_path / "um").mkdir()
    modul = office.vba_modul(tmp_path / "modA.bas", tmp_path / "um")
    e = _lauf({"name": "Summe", "arguments": [2, 3]}, "Fehlt", "Summe", module=[modul], lesen=office.bereiche_lesen(["Test!A1"]))
    assert not e["abbruch"], e
    makros = [d for d in e["ergebnisse"] if d["ergebnis"] == "makro"]
    assert [(d["name"], d["ok"]) for d in makros] == [("Summe", True), ("Fehlt", False)], e         # nach einem Fehler ist Schluss
    assert makros[0]["wert"] == "5" and "nicht gefunden" in makros[1]["grund"]
    assert [d["text"] for d in e["ergebnisse"] if d["ergebnis"] == "lesen"] == ["Grün"]
    assert Path(modul["pfad"] + ".da").exists()


@windows
def test_message_windows_are_read_and_answered(excel):
    e = _lauf("Hinweis", "Frage", knoepfe=["Yes" if _englisch() else "Ja"])
    assert not e["abbruch"], e
    assert e["meldungen"][0]["titel"] == "Fertig" and "3 Zeilen geändert" in e["meldungen"][0]["text"], e
    assert [d["wert"] for d in e["ergebnisse"]] == ["gelesen", "Yes"], e


@windows
def test_unexpected_question_and_time_limit_end_the_run(excel):
    e = _lauf("Frage")
    assert e["abbruch"] == "meldung" and e["meldungen"][0]["text"] == "Wirklich?" and not e["ergebnisse"], e
    e = _lauf("Lange", sekunden=6)
    assert e["abbruch"] == "zeit" and e["name"] == "Lange", e
    assert not [p for p, (n, eltern) in office._prozesse().items() if n == "POWERSHELL.EXE" and eltern == os.getpid()]


@pytest.mark.skipif(os.name == "nt", reason="Shell-Skript statt PowerShell")
def test_a_lost_click_is_repeated_and_uses_no_second_answer(tmp_path, monkeypatch):
    """Gesehen 30.12.2026 auf GitHub: Die Meldung blieb nach dem Klick offen, und der Lauf brach ab, weil der genannte Knopf verbraucht war."""
    zu, ps, klicks = tmp_path / "zu", tmp_path / "ps", []
    ps.write_text(f"#!/bin/sh\nn=0\nwhile [ ! -e '{zu}' ] && [ $n -lt 100 ]; do sleep 0.1; n=$((n+1)); done\n")
    ps.chmod(0o755)
    monkeypatch.setattr(office.ocr, "_windows_ps", lambda: str(ps))
    monkeypatch.setattr(office, "_prozesse", dict)
    monkeypatch.setattr(office, "_eigener", lambda exe, vorher: 1)
    monkeypatch.setattr(office, "_meldungen", lambda pid: [] if zu.exists() else [_meldung("Frage", "Ja", "Nein")])
    monkeypatch.setattr(office, "_druecken", lambda k: klicks.append(k) or (zu.touch() if len(klicks) == 2 else None))
    monkeypatch.setattr(office, "GEDULD", 0.3)
    e = _lauf("Frage", knoepfe=["Ja"], sekunden=20)
    assert not e["abbruch"] and len(klicks) == 2 and [m["gedrueckt"] for m in e["meldungen"]] == ["Ja"], e
    zu.unlink()
    klicks[:] = [0] * 5                              # bleibt sie trotzdem offen, ist nach vier Klicks Schluss
    assert _lauf("Frage", knoepfe=["Ja"], sekunden=20)["abbruch"] == "meldung" and len(klicks) == 9


def _englisch():
    import ctypes
    return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 9


@windows
def test_own_process_is_not_the_one_of_the_user(monkeypatch):
    alle = {1: ("SVCHOST.EXE", 0), 2: ("EXPLORER.EXE", 0), 10: ("EXCEL.EXE", 1), 11: ("EXCEL.EXE", 2)}
    monkeypatch.setattr(office, "_prozesse", lambda: alle)
    assert office._eigener("EXCEL.EXE", set()) == 10
    assert office._eigener("EXCEL.EXE", {10}) is None
    alle[12] = ("EXCEL.EXE", 1)
    assert office._eigener("EXCEL.EXE", set()) is None                             # nicht eindeutig: keinen beenden


# ---------------------------------------------------------------- Add-in
@windows
def test_registry_is_restored_exactly():
    import winreg
    pfad = r"Software\AICA-Test\Addins\Demo"
    probe.loeschen(r"Software\AICA-Test")
    try:
        probe.herstellen(pfad, {"werte": [("Manifest", "https://x/Demo.vsto|vstolocal", winreg.REG_SZ), ("LoadBehavior", 3, winreg.REG_DWORD)],
                                "unter": {"U": {"werte": [("b", b"\x01\x02", winreg.REG_BINARY)], "unter": {}}}})
        vorher = probe.merken(pfad)
        probe.sichern(pfad, r"C:\gibt\es\nicht-aica")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pfad, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "Manifest", 0, winreg.REG_SZ, "file:///C:/temp/Demo.vsto")
            winreg.SetValueEx(k, "Neu", 0, winreg.REG_SZ, "x")
        probe.aufraeumen()                                                         # auch nach einem Absturz: Der Stand liegt auf der Platte
        assert probe.merken(pfad) == vorher and not probe._sicherung().exists()
        probe.sichern(pfad + "2", "x")
        probe.herstellen(pfad + "2", vorher)
        probe.aufraeumen()
        assert probe.merken(pfad + "2") is None                                    # gab es vorher nicht
        spuren = r"Software\AICA-Test\Spuren"
        probe.herstellen(spuren, {"werte": [("file:///C:/Temp/aica%201/Demo.vsto", "1", winreg.REG_SZ), ("anderes", "2", winreg.REG_SZ)], "unter": {
            "a": {"werte": [("Url", "file:///C:/Temp/aica%201/Demo.vsto", winreg.REG_SZ)], "unter": {}},
            "b": {"werte": [("Url", "file:///C:/Eigenes/Demo.vsto", winreg.REG_SZ)], "unter": {}}}})
        probe.spuren_weg(spuren, r"C:\temp\aica 1")
        rest = probe.merken(spuren)
        assert list(rest["unter"]) == ["b"] and [w[0] for w in rest["werte"]] == ["anderes"]
        beschreibung = {"werte": [("addInName", "Demo", winreg.REG_SZ)], "unter": {}}      # nennt den Ordner nicht, nur der Wert darüber
        probe.herstellen(spuren, {"werte": [("file:///C:/Temp/aica%201/Demo.vsto", "{A}", winreg.REG_SZ), ("file:///C:/Eigenes/Demo.vsto", "{B}", winreg.REG_SZ),
                                            ("file:///C:/Temp/aica%201/Zwei.vsto", "{B}", winreg.REG_SZ)], "unter": {"{A}": beschreibung, "{B}": beschreibung}})
        probe.spuren_weg(spuren, r"C:\temp\aica 1")
        rest = probe.merken(spuren)
        assert list(rest["unter"]) == ["{B}"] and [w[0] for w in rest["werte"]] == ["file:///C:/Eigenes/Demo.vsto"]
        probe.spuren_weg(spuren, r"C:\Eigenes")
        assert probe.merken(spuren) is None                                        # leer geworden: weg, wie vor der Probe
    finally:
        probe.loeschen(r"Software\AICA-Test")


class App:
    def __init__(self, root, ja=True):
        self.root, self.ja, self.gefragt = root, ja, []

    def office_da(self, programm):
        return True

    def office_erlaubt(self, *a):
        self.gefragt.append(a)
        return self.ja

    def verdecken(self, text):
        return text

    def im_office(self, programm, name, sekunden):
        self.eintrag = probe.merken(probe.EINTRAG.format(programm, name))
        return office.lauf({"programm": programm, "addin": name}, sekunden)


def test_answer_names_what_was_not_tried():
    e = {"ergebnisse": [{"ergebnis": "addin", "da": True, "geladen": True, "grund": ""}], "meldungen": [], "abbruch": "", "schritt": "ende"}
    r = probe.bericht("Excel", "Demo", e)
    assert r.ok and "not tried out" in r.text
    e["ergebnisse"][0].update(geladen=False, grund="Kein Zugriff")
    r = probe.bericht("Excel", "Demo", e)
    assert not r.ok and "Kein Zugriff" in r.text
    r = probe.bericht("Word", "Demo", {"ergebnisse": [{"ergebnis": "fehler", "grund": "kaputt"}], "meldungen": [], "abbruch": "", "schritt": "start"})
    assert not r.ok and "kaputt" in r.text


def test_missing_vsto_runtime_is_named(tmp_path, monkeypatch):
    aus = ("Office.targets(162,9): error MSB4018: System.IO.FileNotFoundException: Could not load file or assembly "
           "'Microsoft.VisualStudio.Tools.Applications.Hosting, Version=10.0.0.0'")
    monkeypatch.setattr("kern.lint._run", lambda *a, **k: aus)
    gut, text = probe.bauen("msbuild", tmp_path / "Demo.csproj", str(tmp_path))
    assert not gut and text.startswith("The Visual Studio Tools for Office Runtime is missing") and "MSB4018" in text
    monkeypatch.setattr("kern.lint._run", lambda *a, **k: "ThisAddIn.cs(1,1): error CS0116: kaputt")
    assert "Runtime" not in probe.bauen("msbuild", tmp_path / "Demo.csproj", str(tmp_path))[1]


@pytest.mark.skipif(addin.msbuild() is None, reason="Visual Studio mit Office-Entwicklung")
def test_real_build_leaves_no_trace(tmp_path, excel):
    from test_vsto import _vorlage
    root = _vorlage(tmp_path / "Mein Add-in")
    ps = ("$c = New-SelfSignedCertificate -Subject 'CN=AICA Test' -Type CodeSigningCert -CertStoreLocation Cert:\\CurrentUser\\My; $c.Thumbprint")
    daumen = subprocess.run([office.ocr._windows_ps(), "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
    assert len(daumen) == 40, daumen
    datei = root / "Demo.csproj"
    text = datei.read_text(encoding="utf-8-sig")
    signatur = f"<PropertyGroup><SignManifests>true</SignManifests><ManifestCertificateThumbprint>{daumen}</ManifestCertificateThumbprint></PropertyGroup>"
    text, n = re.subn(r"(?=<Import [^>]*OfficeTools)", signatur, text, count=1)      # wie Visual Studio: vor den Bausteinen, die es lesen
    assert n
    datei.write_text(text, encoding="utf-8-sig")
    try:
        vorher = {s: probe.merken(s) for s in (*probe.SPUREN, probe.EINTRAG.format("Excel", "Demo"))}
        app = App(root, ja=False)
        assert not probe.ausprobieren(app).ok and app.gefragt == [("Excel", "Demo", "Demo.csproj")]
        app.ja = True
        r = probe.ausprobieren(app)
        assert r.ok and "loaded the add-in Demo" in r.text, r.text
        assert app.eintrag and "aica-addin-" in json.dumps(app.eintrag["werte"]), app.eintrag      # beim Start war die Probe eingetragen
        assert {s: probe.merken(s) for s in vorher} == vorher and not (root / "bin").exists()
        (root / "ThisAddIn.cs").write_text("kaputt", encoding="utf-8")
        r = probe.ausprobieren(app)
        assert not r.ok and "CS" in r.text and probe.merken(probe.EINTRAG.format("Excel", "Demo")) == vorher[probe.EINTRAG.format("Excel", "Demo")]
    finally:
        subprocess.run([office.ocr._windows_ps(), "-NoProfile", "-Command", f"Remove-Item Cert:\\CurrentUser\\My\\{daumen}"], capture_output=True)
