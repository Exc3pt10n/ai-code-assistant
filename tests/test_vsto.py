"""Plugin VSTO (kern/plugins/vsto): Office-Add-ins erkennen, übersetzen und das Menüband prüfen.

Die letzten Tests übersetzen die Vorlagen von Visual Studio mit dem echten MSBuild. Sie laufen nur, wo es mit der Office-Entwicklung
installiert ist (GitHub: windows-2025). Die Vorlagen gehören Microsoft und liegen darum nicht im Repository."""
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, plugins, selbsttest  # noqa: E402
from kern.plugins.schnittstelle import Lage, Pruefung  # noqa: E402
from kern.plugins.vsto import PLUGIN, addin  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import FakeBackend, run_agent, settings  # noqa: E402

CSPROJ = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="15.0" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">\n'
          "  <PropertyGroup><RootNamespace>Demo</RootNamespace></PropertyGroup>\n  <ItemGroup>\n{0}  </ItemGroup>\n"
          '  <Import Project="$(VSToolsPath)\\OfficeTools\\Microsoft.VisualStudio.Tools.Office.targets" />\n</Project>\n')
SDK = '<Project Sdk="Microsoft.NET.Sdk">\n</Project>\n'
ADDIN = ("namespace Demo {\n  public partial class ThisAddIn {\n    protected override Office.IRibbonExtensibility CreateRibbonExtensibilityObject()\n"
         "    { return new Band(); }\n  }\n}\n")
BAND = ("namespace Demo {\n  [ComVisible(true)]\n  public class Band : Office.IRibbonExtensibility {\n"
        '    public string GetCustomUI(string id) { return GetResourceText("Demo.Band.xml"); }\n'
        "    public void Geladen(Office.IRibbonUI b) { }\n    public void Klick(Office.IRibbonControl c) { }\n"
        "    public void Um(Office.IRibbonControl c, bool an) { }\n    public string Text(Office.IRibbonControl c, int nr) => \"x\";\n"
        "    private void Geheim(Office.IRibbonControl c) { }\n  }\n}\n")
XML = ('<customUI xmlns="http://schemas.microsoft.com/office/2009/07/customui" onLoad="Geladen">\n  <ribbon>\n'
       '    <button id="a" label="1 > 0" onAction="Klick" />\n    <toggleButton id="b" onAction="Um" />\n'
       '    <dropDown id="c" getItemLabel="Text" />\n    <!-- <button id="d" onAction="Alt" /> -->\n  </ribbon>\n</customUI>\n')


def _liste(*eintraege):
    return CSPROJ.format("".join(f'    <{a} Include="{p}" />\n' for a, p in eintraege))


GUT = {"X.sln": "", "Demo/Demo.csproj": _liste(("Compile", "ThisAddIn.cs"), ("Compile", "Band.cs"), ("EmbeddedResource", "Band.xml")),
       "Demo/ThisAddIn.cs": ADDIN, "Demo/Band.cs": BAND, "Demo/Band.xml": XML}


def _projekt(root, dateien=GUT):
    for rel, text in dateien.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


def _neu(root, changes):
    """Neue Probleme einer Änderung {Datei: neuer Text oder None}, wie nach einem Schritt des Modells."""
    vorher = {rel: (root / rel).read_text(encoding="utf-8") if (root / rel).is_file() else None for rel in changes}
    for rel, t in changes.items():
        if t is None:
            (root / rel).unlink()
        else:
            _projekt(root, {rel: t})
    return [(i.path, i.line, i.msg) for name, funde in plugins.pruefen(root, {r: (vorher[r], t) for r, t in changes.items()}) if name == PLUGIN.name for i in funde]


# ---------------------------------------------------------------- Erkennen
def test_only_office_projects_are_recognized(tmp_path):
    assert PLUGIN.passt(_projekt(tmp_path / "a"))
    guid = "<Project><PropertyGroup><ProjectTypeGuids>{baa0c2d2-18e2-41b9-852f-f413020caa33}</ProjectTypeGuids></PropertyGroup></Project>"
    assert PLUGIN.passt(_projekt(tmp_path / "b", {"tief/im/Baum/A.vbproj": guid}))
    assert not PLUGIN.passt(_projekt(tmp_path / "c", {"A.csproj": SDK, "B.csproj": f"<Project><!-- {guid[9:-10]} --></Project>", "bin/C.csproj": guid}))


def test_model_gets_rules_and_the_honest_state_of_the_computer(tmp_path, monkeypatch):
    root, s = _projekt(tmp_path / "p"), settings(tmp_path)
    monkeypatch.setattr(addin, "msbuild", lambda: None)
    assert "cannot be compiled here" in plugins.anweisungen(root, s) and "C# 7.3" in PLUGIN.anweisung(Lage(root, s))
    monkeypatch.setattr(addin, "msbuild", lambda: "C:\\VS\\MSBuild.exe")
    assert "`\"C:\\VS\\MSBuild.exe\"" in plugins.anweisungen(root, s) and "-t:Compile" in plugins.anweisungen(root, s)
    s.update(plugins_aus=["vsto"])
    assert not plugins.anweisungen(root, s)


# ---------------------------------------------------------------- Projektdatei
def test_complete_project_has_no_findings(tmp_path):
    root = _projekt(tmp_path)
    assert PLUGIN.befunde(root, lambda r: plugins.lies_datei(root, r)) == []


def test_new_file_missing_in_the_project_file(tmp_path):
    root = _projekt(tmp_path)
    funde = _neu(root, {"Demo/Dienste/Preis & Co.cs": "class Preis { }\n"})
    assert len(funde) == 1 and funde[0][0] == "Demo/Dienste/Preis & Co.cs" and '<Compile Include="Dienste\\Preis &amp; Co.cs" />' in funde[0][2]
    assert not _neu(root, {"Demo/Dienste/Preis & Co.cs": "class Preis { int a; }\n"})          # schon gemeldet
    assert not _neu(root, {"Demo/Demo.csproj": GUT["Demo/Demo.csproj"].replace("  </ItemGroup>", '    <Compile Include="Dienste\\Preis%20&amp; Co.cs" />\n  </ItemGroup>')})
    assert not _neu(root, {"Demo/_selbsttest.cs": "", "Demo/obj/Debug/A.cs": "", "werkzeug/B.cs": ""})


@pytest.mark.parametrize("dateien, neu", [
    ({"A/A.csproj": CSPROJ.format('    <Compile Include="**\\*.cs" />\n')}, "A/Unter/Neu.cs"),
    ({"A/A.csproj": _liste(), "A/Kern/K.csproj": SDK}, "A/Kern/Neu.cs"),
    ({"A/A.csproj": _liste(), "B/B.csproj": _liste(("Compile", "..\\A\\Neu.cs"))}, "A/Neu.cs"),
    ({"A/A.csproj": _liste(("None", "Neu.cs"))}, "A/Neu.cs"),
    ({"A/A.csproj": _liste().replace("</Project>", '<Import Project="..\\teile.targets" /></Project>'), "teile.targets": '<Project><ItemGroup><Compile Include="x" /></ItemGroup></Project>'}, "A/Neu.cs"),
])
def test_no_false_alarm_for_other_ways_to_include(tmp_path, dateien, neu):
    assert not _neu(_projekt(tmp_path, dateien), {neu: "class Neu { }\n"})


def test_listed_file_that_does_not_exist_and_broken_xml(tmp_path):
    root = _projekt(tmp_path)
    funde = _neu(root, {"Demo/ThisAddIn.cs": None})
    assert ("Demo/Demo.csproj", 5) in {f[:2] for f in funde} and any("does not exist" in f[2] for f in funde)
    funde = _neu(root, {"Demo/Demo.csproj": GUT["Demo/Demo.csproj"].replace("  </ItemGroup>\n", "")})
    assert any("not valid XML" in f[2] for f in funde)


# ---------------------------------------------------------------- Menüband
@pytest.mark.parametrize("alt, neu, zeile, teil", [
    ('onAction="Klick"', 'onAction="Klik"', 3, "there is no such method"),
    ('onAction="Klick"', 'onAction="Geheim"', 3, "must be public"),
    ('onAction="Um"', 'onAction="Klick"', 4, "needs 2 parameters (IRibbonControl control, bool pressed), but the method has 1"),
    ('onAction="Klick"', 'onAction="Um"', 3, "needs 1 parameter (IRibbonControl control), but the method has 2"),
    ('onLoad="Geladen"', 'onLoad="Laden"', 1, "Expected: public Laden(IRibbonUI ribbon)"),
    ('getItemLabel="Text"', 'getItemLabel="Klick"', 5, "(IRibbonControl control, int index)"),
])
def test_ribbon_callbacks_that_would_silently_do_nothing(tmp_path, alt, neu, zeile, teil):
    funde = _neu(_projekt(tmp_path), {"Demo/Band.xml": XML.replace(alt, neu)})
    assert [f[:2] for f in funde] == [("Demo/Band.xml", zeile)] and teil in funde[0][2]


def test_renamed_method_is_noticed_from_the_code_side(tmp_path):
    funde = _neu(_projekt(tmp_path), {"Demo/Band.cs": BAND.replace("void Klick(", "void Start(") + "// public void Klick(IRibbonControl c) {\n"})
    assert len(funde) == 1 and funde[0][0] == "Demo/Band.xml" and 'onAction="Klick"' in funde[0][2]


def test_ribbon_that_office_never_shows(tmp_path):
    root = _projekt(tmp_path)
    assert "CreateRibbonExtensibilityObject" in _neu(root, {"Demo/ThisAddIn.cs": "class ThisAddIn { }\n"})[0][2]
    root = _projekt(tmp_path / "b")
    assert "not embedded" in _neu(root, {"Demo/Demo.csproj": GUT["Demo/Demo.csproj"].replace("EmbeddedResource", "None")})[0][2]
    root = _projekt(tmp_path / "c")
    funde = _neu(root, {"Demo/Band.cs": BAND.replace('"Demo.Band.xml"', '"Demo.Ui.Band.xml"')})
    assert funde and 'called "Demo.Band.xml", not "Demo.Ui.Band.xml"' in funde[0][2] and funde[0][:2] == ("Demo/Band.cs", 4)


def test_visual_basic_ribbon_and_foreign_xml(tmp_path):
    vb = ("Public Class Band\n  Implements Office.IRibbonExtensibility\n  Public Sub Klick(ByVal c As Office.IRibbonControl)\n  End Sub\n"
          "  Function CreateRibbonExtensibilityObject() As Object\n  End Function\n  ' Public Sub Alt(c As Object)\nEnd Class\n")
    root = _projekt(tmp_path, {"D.vbproj": _liste(("Compile", "Band.vb")), "Band.vb": vb, "daten.xml": '<a onAction="Nichts" />'})
    klick = '<customUI xmlns="http://schemas.microsoft.com/office/2006/01/customui"><button onAction="{0}" /></customUI>'
    assert not _neu(root, {"Band.xml": klick.format("klick")})
    assert "no such method" in _neu(root, {"Band.xml": klick.format("Alt")})[0][2]


# ---------------------------------------------------------------- Übersetzen
def test_output_of_msbuild_is_read_only_when_it_says_something():
    fehler = "A.cs(3,5): error CS0103: Der Name \"x\" ist nicht vorhanden. [C:\\p (1)\\D.csproj]\r\n"
    assert addin.fehler_lesen(fehler + fehler) == [("A.cs", 3, "CS0103", 'Der Name "x" ist nicht vorhanden.')]
    assert addin.fehler_lesen("") == []
    assert addin.fehler_lesen(fehler + "D.csproj : warning MSB3284: Typbibliothek fehlt") is None
    assert addin.fehler_lesen("ThisAddIn.Designer.vb(27,9): error BC30002: Type 'Microsoft.Office.Interop.Excel.Application' is not defined.") is None
    assert addin.fehler_lesen("Neu.cs(2,9): error CS0234: 'Exel' does not exist in the namespace 'Microsoft.Office.Interop'")
    assert addin.fehler_lesen('D.csproj(9,3): error MSB4019: "x.targets" fehlt') is None


def test_compiler_runs_only_in_trusted_projects(tmp_path, monkeypatch):
    root, rufe = _projekt(tmp_path), []
    monkeypatch.setattr(addin, "msbuild", lambda: "msbuild")
    monkeypatch.setattr(lint, "_run", lambda cmd, cwd, **k: rufe.append(cmd) or "ThisAddIn.cs(2,1): error CS1002: ; erwartet [D.csproj]\n")
    assert PLUGIN.pruefprogramm(Pruefung(root, ("Demo/ThisAddIn.cs",), False)) is None and not rufe
    assert PLUGIN.pruefprogramm(Pruefung(root, ("README.md",), True)) is None and not rufe
    assert PLUGIN.pruefprogramm(Pruefung(root, ("Demo/ThisAddIn.cs",), True)) == ("MSBuild", [("Demo/ThisAddIn.cs", 2, "CS1002", "; erwartet")])
    assert rufe[0][0] == "msbuild" and "-t:Compile" in rufe[0]


def test_app_compiles_after_a_change_instead_of_asking_for_a_self_test(tmp_path, monkeypatch):
    root = _projekt(tmp_path / "p")
    p = Project(str(root))
    p.refresh()
    monkeypatch.setattr(addin, "msbuild", lambda: "MSBuild.exe")
    befehl, art = p.verify_command()
    assert art == "build" and befehl == f'"MSBuild.exe" "Demo{os.sep}Demo.csproj" -t:Compile -nologo -v:q -nr:false'
    assert p.verify_command({"plugins_aus": ["vsto"]}) is None
    assert selbsttest.nur_visual_studio(root, ["Demo/ThisAddIn.cs"]) and not selbsttest.nur_visual_studio(root, ["README.md"])
    monkeypatch.setattr("kern.agent.shutil.which", lambda name, *a, **k: "/usr/bin/" + name)
    befehle = []
    monkeypatch.setattr(Toolbox, "_ausfuehren", lambda self, command, *a, **k: befehle.append(command) or (0, "", "", 0.1))
    be = FakeBackend([("edit_file", {"path": "Demo/ThisAddIn.cs", "old_text": "return new Band();", "new_text": "return new Band(1);"}), "Fertig."])
    _, ev = run_agent(p, tmp_path, be, "Übergib dem Menüband in ThisAddIn.cs eine 1.")
    assert any("-t:Compile" in b for b in befehle) and not any("Selbsttest" in str(e.get("text")) for e in ev)


def test_core_no_longer_reports_dotnet_build_as_done_when_it_never_compiled(tmp_path, monkeypatch):
    rufe = []
    monkeypatch.setattr(lint.shutil, "which", lambda name: name)
    monkeypatch.setattr(lint, "_run", lambda *a, **k: rufe.append(a) or "A.csproj(3,3): error MSB4019: Import fehlt\n")
    root = _projekt(tmp_path, {**GUT, "Alt/Alt.csproj": "<Project></Project>"})
    assert lint.lint_dotnet(root, {"Demo/ThisAddIn.cs": ("", ADDIN)}, True) is None and not rufe
    assert lint.lint_dotnet(root, {"Alt/A.cs": ("", "class A { }")}, True) is None and rufe


# ---------------------------------------------------------------- Echt: Vorlagen von Visual Studio
echt = pytest.mark.skipif(not addin.msbuild(), reason="Visual Studio mit Office-Entwicklung fehlt")


def _vorlage(root, app="Excel", sprache="CSharp", interop=True):
    """Neues Projekt wie aus Visual Studio. UseOfficeInterop: Verweise auf die mitgelieferten Bibliotheken statt auf ein installiertes Office."""
    end = "cs" if sprache == "CSharp" else "vb"
    quelle = Path(addin.msbuild()).parents[3] / f"Common7/IDE/ProjectTemplates/{sprache}/Office/Addins/1033/VSTO{app}15AddInV4"
    werte = {"targetframeworkversion": "4.8", "guid1": "1" * 8 + "-2222-3333-4444-" + "5" * 12, "guid2": "1" * 8 + "-2222-3333-4444-" + "6" * 12,
             "year": "2026", "registeredorganization": "", "clrversion": "4.0.30319.42000"}
    for q in quelle.iterdir():
        if not q.is_file() or q.suffix == ".vstemplate":
            continue
        text = re.sub(r"\$(?:safe)?projectname\$", "Demo", q.read_text(encoding="utf-8-sig"))
        text = re.sub(r"(?s)\$if\$\s*\([^)]*\)(.*?)(?:\$else\$.*?)?\$endif\$", lambda m: m[1] if ">=" in m[0].split(")")[0] else "", text)
        text = re.sub(r"\$(\w+)\$", lambda m: werte.get(m[1], m[0]), text)
        if interop:
            text = re.sub(r"(VSTO40(?:=\w+)?)", r"\1;UseOfficeInterop" if end == "cs" else r"\1,UseOfficeInterop", text, count=1)
        eigen = q.stem.split(".")[0] in ("AssemblyInfo", "Resources", "Settings")
        name = q.name if not eigen or q.suffix != ".cs" or q.stem == "AssemblyInfo" else f"{q.stem}.Designer.cs"
        name = "Demo" + q.suffix if q.suffix.endswith("proj") else ("Properties/" if end == "cs" else "My Project/") + name if eigen else name
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8-sig")
    return root


def _office_da():
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"TypeLib\{00020813-0000-0000-C000-000000000046}"))
        return True
    except OSError:
        return False


def _eingetragen():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Office\Excel\Addins\Demo"):
            return True
    except OSError:
        return False


@echt
def test_real_excel_addin_with_ribbon(tmp_path):
    root = _vorlage(tmp_path / "Prüf Ordner (1)")
    band = BAND.replace("namespace Demo {", "using System.Runtime.InteropServices;\nusing Office = Microsoft.Office.Core;\nnamespace Demo {").replace(
        "    private void", "    static string GetResourceText(string n) { return n; }\n    private void")
    start = (root / "ThisAddIn.cs").read_text(encoding="utf-8-sig")
    csproj = (root / "Demo.csproj").read_text(encoding="utf-8-sig")
    neu = {"Band.cs": band, "Band.xml": XML,
           "ThisAddIn.cs": start.replace("private void ThisAddIn_Startup", "protected override Office.IRibbonExtensibility CreateRibbonExtensibilityObject() { return new Band(); }\n"
                                         "        private void ThisAddIn_Startup", 1),
           "Demo.csproj": csproj.replace('<Compile Include="ThisAddIn.cs">', '<Compile Include="Band.cs" /><EmbeddedResource Include="Band.xml" />\n<Compile Include="ThisAddIn.cs">')}
    alt = {r: (root / r).read_text(encoding="utf-8-sig") if (root / r).is_file() else None for r in neu}
    _projekt(root, neu)
    changes = {r: (alt[r], t) for r, t in neu.items()}
    namen, funde = lint.check(root, changes, trust_project=True)
    assert "MSBuild" in namen and "dotnet build" not in namen and not funde, [f.text() for f in funde]
    # Fehler im Code: die App nennt Datei und Zeile
    kaputt = neu["ThisAddIn.cs"].replace("return new Band();", "return new Bund();")
    _projekt(root, {"ThisAddIn.cs": kaputt})
    funde = lint.check(root, {"ThisAddIn.cs": (neu["ThisAddIn.cs"], kaputt)}, trust_project=True)[1]
    assert [(f.path, f.code) for f in funde] == [("ThisAddIn.cs", "CS0246")], [f.text() for f in funde]
    # Derselbe Befehl über die Eingabeaufforderung, wie ihn die App nach einer Änderung startet
    p = Project(str(root))
    p.refresh()
    tb = Toolbox(p, settings(tmp_path), lambda *a, **k: "ja", lambda: False)
    befehl = p.verify_command()[0]
    r = tb.run("run_command", {"command": befehl})
    assert not r.ok and "CS0246" in r.text, r.text
    _projekt(root, {"ThisAddIn.cs": neu["ThisAddIn.cs"]})
    r = tb.run("run_command", {"command": befehl})
    assert r.ok, r.text
    assert not _eingetragen() and not list(root.glob("bin/**/*.dll"))


@echt
@pytest.mark.skipif(sys.platform == "win32" and _office_da(), reason="Office ist installiert")
def test_real_project_without_office_gives_no_verdict_instead_of_wrong_errors(tmp_path):
    root = _vorlage(tmp_path, interop=False)
    assert PLUGIN.pruefprogramm(Pruefung(root, ("ThisAddIn.cs",), True)) is None


@echt
@pytest.mark.parametrize("app, sprache", [("Word", "CSharp"), ("Outlook", "CSharp"), ("PowerPoint", "CSharp"), ("Excel", "VisualBasic")])
def test_real_templates_compile_without_findings(tmp_path, app, sprache):
    root = _vorlage(tmp_path, app, sprache)
    datei = "ThisAddIn.cs" if sprache == "CSharp" else "ThisAddIn.vb"
    assert PLUGIN.befunde(root, lambda r: plugins.lies_datei(root, r)) == []
    text = (root / datei).read_text(encoding="utf-8-sig")
    assert PLUGIN.pruefprogramm(Pruefung(root, (datei,), True)) == ("MSBuild", [])
    (root / datei).write_text(text + "\nfehler\n", encoding="utf-8-sig")
    assert PLUGIN.pruefprogramm(Pruefung(root, (datei,), True))[1]
