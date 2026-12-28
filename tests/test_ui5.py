"""UI5: Der Linter von SAP übersieht erfundene Controls und Ereignisse. Die App prüft sie gegen die Beschreibungen von OpenUI5."""
import base64
import hashlib
import io
import json
import shutil
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import compare, lint, nachschlagen as n, plugins, werkzeuge  # noqa: E402
from kern.agent import Agent  # noqa: E402
from kern.plugins.sap import ui5  # noqa: E402
from kern.project import Project  # noqa: E402
from test_core import FakeBackend, settings  # noqa: E402

DTS = '''declare module "sap/ui/core/library" {
  export enum ValueState {
    /** Fehler */
    Error = "Error",
    None = "None",
  }
}

declare module "sap/ui/core/Element" {
  export default class UI5Element {
    getId(): string;
  }
  export interface $ElementSettings {
    id?: string;
    tooltip?: string | PropertyBindingInfo;
  }
}

declare module "sap/ui/core/Control" {
  import { default as UI5Element, $ElementSettings } from "sap/ui/core/Element";

  export default class Control extends UI5Element {
    placeAt(sId: string): this;
  }
  export interface $ControlSettings extends $ElementSettings {
    visible?: boolean | PropertyBindingInfo | `{${string}}`;
  }
}

declare module "sap/m/library" {
  export enum ButtonType {
    Default = "Default",
    Emphasized = "Emphasized",
  }
}

declare module "sap/m/Button" {
  import { default as Control, $ControlSettings } from "sap/ui/core/Control";

  import { ButtonType } from "sap/m/library";

  /**
   * Enables users to trigger actions.
   */
  export default class Button extends Control {
    constructor(sId?: string);
    static extend(sName: string): Function;
    setText(
      sText: string
    ): this;
  }
  /**
   * Describes the settings.
   */
  export interface $ButtonSettings extends $ControlSettings {
    text?: string | PropertyBindingInfo;

    type?:
      | (ButtonType | keyof typeof ButtonType)
      | PropertyBindingInfo
      | `{${string}}`;

    /**
     * @deprecated As of version 1.20. Use press.
     */
    tap?: (oEvent: Event) => void;

    press?: (oEvent: Event) => void;

    /**
     * @since 1.132
     */
    badgeStyle?: string;
  }
}

declare module "sap/m/SearchField" {
  import { default as Control, $ControlSettings } from "sap/ui/core/Control";

  export default class SearchField extends Control {}
  export interface $SearchFieldSettings extends $ControlSettings {
    search?: (oEvent: Event) => void;
  }
}

declare module "sap/m/Page" {
  import { default as Control, $ControlSettings } from "sap/ui/core/Control";

  export default class Page extends Control {}
  export interface $PageSettings extends $ControlSettings {
    title?: string;
    content?: Control[] | Control;
  }
}

declare module "sap/m/Neuling" {
  import { default as Control, $ControlSettings } from "sap/ui/core/Control";

  /**
   * @since 1.140
   */
  export default class Neuling extends Control {}
  export interface $NeulingSettings extends $ControlSettings {}
}

declare module "sap/m/MessageToast" {
  interface MessageToast {
    show(sMessage: string): void;
  }
  const MessageToast: MessageToast;
  export default MessageToast;
}

declare module "sap/ui/model/FilterOperator" {
  enum FilterOperator {
    Contains = "Contains",
    EQ = "EQ",
  }
  export default FilterOperator;
}

declare namespace sap {
  interface IUI5DefineDependencyNames {
    "sap/m/Versteckt": undefined;
  }
}
'''
KOPF = '<mvc:View controllerName="a.C" xmlns="sap.m" xmlns:mvc="sap.ui.core.mvc" xmlns:c="sap.ui.core" xmlns:s="sap.ui.comp.smarttable">\n'
VIEW = KOPF + '  <Page title="A">\n  </Page>\n</mvc:View>\n'


@pytest.fixture
def lager(tmp_path, monkeypatch):
    d = tmp_path / "lager" / ui5.SLUG
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps(ui5.index_bauen(DTS)), encoding="utf-8")
    (d / "quelle.json").write_text(json.dumps({"name": "OpenUI5", "version": "1"}), encoding="utf-8")
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(d.parent))
    return d


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "app"
    (root / "webapp").mkdir(parents=True)
    (root / "webapp" / "A.view.xml").write_text(VIEW, encoding="utf-8")
    (root / "webapp" / "manifest.json").write_text(
        json.dumps({"sap.ui5": {"dependencies": {"minUI5Version": "1.120.0"}}}), encoding="utf-8")
    return root


def _view(root, zeile):
    return n.pruefe({"webapp/A.view.xml": (VIEW, VIEW.replace("  </Page>", f"    {zeile}\n  </Page>"))}, n.quellen(root), {}, root)


def _js(root, text):
    return n.pruefe({"webapp/C.controller.js": (None, text)}, n.quellen(root), {}, root)


@pytest.mark.parametrize("zeile, teil", [
    ("<SearchInput/>", "no control sap/m/SearchInput"),
    ("<SearchInput/>", "Similar: sap/m/SearchField"),
    ('<Button text="A" onPress=".onA"/>', "'onPress'. Did you mean 'press'?"),
    ('<Button type="Primary"/>', "Allowed: Default, Emphasized"),
    ("<Button><inhalt/></Button>", "no property, aggregation or event 'inhalt'"),
    ("<Neuling/>", "only since UI5 1.140, but the minUI5Version of this app is 1.120.0"),
    ('<Button badgeStyle="x"/>', "only since UI5 1.132"),
    ("<Button>", "XML is broken")])
def test_invented_names_in_a_view(lager, app, zeile, teil):
    f, = _view(app, zeile)
    assert teil in f.msg and f.path == "webapp/A.view.xml" and f.line >= 3


@pytest.mark.parametrize("zeile", [
    '<Button id="a" class="x" text="{name}" type="{= ${a} ? \'Default\' : \'Emphasized\'}" press=".onA" tooltip="T" visible="false"/>',
    '<Button type="Emphasized" c:require="{ x: \'a/b\' }"/>',
    "<s:SmartTable entitySet=\"X\"/>",
    '<c:Fragment fragmentName="a.B" type="XML"/>',
    "<Versteckt egal=\"1\"/>",
    '<html:div xmlns:html="http://www.w3.org/1999/xhtml" onPress="x"/>',
    '<!-- <SearchInput onPress="x"/> -->',
    "<Page><content><Button/></content></Page>"])
def test_no_false_alarm_in_a_view(lager, app, zeile):
    assert _view(app, zeile) == []


def test_line_of_the_attribute_and_old_lines_stay_quiet(lager, app):
    f, = _view(app, '<Button\n      text="A"\n      onPress=".a"/>')
    assert f.line == 5
    alt = VIEW.replace("  </Page>", "    <SearchInput/>\n  </Page>")
    assert n.pruefe({"webapp/A.view.xml": (alt, alt.replace('"A"', '"B"'))}, n.quellen(app), {}, app) == []


@pytest.mark.parametrize("text, teil", [
    ('sap.ui.define(["sap/m/ConfirmDialog"], function (D) {});', "no module sap/m/ConfirmDialog"),
    ('sap.ui.define(["sap/m/MessageToast"], function (MessageToast) {\n  MessageToast.success("a");\n});', "no function 'success'. It has: show"),
    ('sap.ui.define(["sap/ui/model/FilterOperator"], (FilterOperator) => {\n  f(FilterOperator.Includes);\n});', "Allowed: Contains, EQ"),
    ('sap.ui.define(["sap/m/library"], function (library) {\n  f(library.ButtonType.Primary);\n});', "ButtonType in sap/m/library has no value 'Primary'"),
    ('import Button from "sap/m/Button";\nnew Button("id", { text: "a, b: c", onPress: () => {} });', "'onPress'")])
def test_invented_names_in_a_controller(lager, app, text, teil):
    f, = _js(app, text)
    assert teil in f.msg


@pytest.mark.parametrize("text", [
    'sap.ui.define(["sap/m/Button", "a/b/C", "sap/ui/comp/X", "sap/m/Versteckt"], function (Button, C) {\n'
    '  new Button({ text: "x", press: function () { return { onPress: 1 }; }, // onPress: alt\n    ...rest });\n  C.egal(); Button.extend("x");\n});',
    '// new Button({ onPress: 1 }) aus "sap/m/Button"\nconst Button = 1;',
    'sap.ui.define(["sap/m/MessageToast"], function (e) { e.egal(); });'])
def test_no_false_alarm_in_a_controller(lager, app, text):
    assert _js(app, text) == []


def test_lookup(lager, app):
    da = n.quellen(app)
    frage = lambda name: n.run_tool(da, {"name": name}).text  # noqa: E731
    for name in ("sap.m.Button", "sap/m/Button", "Button"):
        t = frage(name)
        assert "press: event" in t and "type: Default | Emphasized" in t and "tap: event (deprecated)" in t and "tooltip" in t, name
    assert "'press': event" in frage("Button.press") and "Contains" in frage("FilterOperator")
    assert "event of: sap/m/Button" in frage("press")
    t = frage("sap.m.SearchInput")
    assert "does NOT exist" in t and "sap/m/SearchField" in t


def test_offered_only_for_ui5_projects(lager, app, tmp_path):
    def kennung(root):
        return [t["id"] for t in werkzeuge.plan(["x.js"], root) if t["id"].startswith("nachschlagen:") and not t.get("optional")]
    assert n.bedarf(app) == ["openui5"] and n.fehlend(app) == []
    (lager / "quelle.json").unlink()
    assert kennung(app) == ["nachschlagen:openui5"] and n.anzeige("openui5") == "OpenUI5" and n.quellen(app) == []
    andere = tmp_path / "andere"
    andere.mkdir()
    (andere / "manifest.json").write_text('{"name": "Web-App"}', encoding="utf-8")
    (andere / "a.js").write_text("const a = 1;", encoding="utf-8")
    assert kennung(andere) == []


@pytest.mark.parametrize("falsch", [False, True])
def test_download_is_checked_and_keeps_only_the_index(tmp_path, monkeypatch, falsch):
    viele = DTS + "".join(f'declare module "sap/m/T{i}" {{\n  export default class T{i} {{}}\n}}\n' for i in range(600))
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:gz") as t:
        info = tarfile.TarInfo("package/types/sap.m.d.ts")
        info.size = len(viele.encode())
        t.addfile(info, io.BytesIO(viele.encode()))
    archiv = tmp_path / "a.tgz"
    archiv.write_bytes(puffer.getvalue())
    monkeypatch.setattr(ui5, "URL", archiv.as_uri())
    monkeypatch.setattr(ui5, "SHA512", "x" if falsch else base64.b64encode(hashlib.sha512(puffer.getvalue()).digest()).decode())
    monkeypatch.setenv("KERN_NACHSCHLAGEN", str(tmp_path / "ziel"))
    r, = werkzeuge.install(["nachschlagen:openui5"], log=lambda m: None)
    assert r["ok"] is not falsch and n.vorhanden("openui5") is not falsch
    if not falsch:
        assert sorted(p.name for p in (tmp_path / "ziel").rglob("*") if p.is_file()) == ["index.json", "quelle.json"]


# ---------------------------------------------------------------- Ablauf
def test_model_hears_about_it_right_after_the_edit(lager, app, tmp_path):
    a = Agent(Project(str(app)), FakeBackend([
        ("read_file", {"path": "webapp/A.view.xml"}),
        ("edit_file", {"path": "webapp/A.view.xml", "old_text": '  <Page title="A">', "new_text": '  <Page title="A">\n    <SearchInput/>'}),
        *["Fertig."] * 12]), settings(tmp_path, permission_mode="alles", rule_review=False), lambda e: None)
    a.run_turn("Baue in webapp/A.view.xml ein Suchfeld ein")
    assert "sap/m/SearchField" in [m["content"] for m in a.full_log() if m["role"] == "tool"][1]
    assert "press=\".onSave\"" in a._language_note()


def test_new_app_in_an_empty_folder_is_checked_too(lager, tmp_path):
    root = tmp_path / "leer"
    root.mkdir()
    a = Agent(Project(str(root)), FakeBackend([
        ("write_file", {"path": "A.view.xml", "content": VIEW.replace("  </Page>", "    <SearchInput/>\n  </Page>")}),
        *["Fertig."] * 12]), settings(tmp_path, permission_mode="alles", rule_review=False), lambda e: None)
    a.run_turn("Lege A.view.xml mit einem Suchfeld an")
    assert "sap/m/SearchField" in [m["content"] for m in a.full_log() if m["role"] == "tool"][0]


@pytest.mark.parametrize("messen", [True, False])
def test_only_the_ui5_tasks_of_the_comparison_may_look_things_up(lager, app, tmp_path, messen):
    st = settings(tmp_path)
    st.values.update(unattended=True, nachschlagen_messen=messen)
    a = Agent(Project(str(app)), FakeBackend(["Fertig."]), st, lambda e: None)
    assert bool(a._find_quellen()) is messen
    assert all(t["stufe"] == "ui5" for t in compare.tasks_for("ui5")) and len(compare.tasks_for("ui5")) == 4


def test_linter_of_the_project_needs_trust(app, monkeypatch):
    exe = app / "node_modules" / ".bin" / ("ui5lint.cmd" if sys.platform == "win32" else "ui5lint")
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(lint, "_run", lambda cmd, *a, **k: json.dumps([{"filePath": "webapp/C.controller.js", "messages": [
        {"ruleId": "no-globals", "severity": 2, "line": 1, "message": "neu"}, {"ruleId": "no-globals", "severity": 2, "line": 9, "message": "alt"},
        {"ruleId": "x", "severity": 1, "line": 1, "message": "Warnung"}]}]))
    aend = {"webapp/C.controller.js": (None, "a\n")}
    zeilen = {"webapp/C.controller.js": {1}}
    assert plugins.pruefer(app, aend, zeilen, False) == [] and plugins.pruefer(app, aend, zeilen, True, {"sap"}) == []
    (name, funde), = plugins.pruefer(app, aend, zeilen, True)
    assert name == "ui5lint" and [f.msg for f in funde] == ["neu"]


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_hidden_checks_accept_another_correct_way(tmp_path):
    """Andere richtige Lösungen dürfen nicht durchfallen: hier getrennte Handler und ein Filter mit eigener Funktion."""
    from kern import aufgaben
    t = next(t for t in aufgaben.load("ui5") if t["id"] == "ui5_suche")
    compare.write_project(tmp_path, aufgaben.start_files(t))
    v, c = tmp_path / "webapp/view/Kunden.view.xml", tmp_path / "webapp/controller/Kunden.controller.js"
    v.write_text(v.read_text(encoding="utf-8").replace("    <content>", '''    <subHeader><Toolbar><SearchField id="s" width="100%"
      liveChange=".onTippen" search=".onEnter"/></Toolbar></subHeader>\n    <content>'''), encoding="utf-8")
    c.write_text('''sap.ui.define(["./BaseController", "sap/ui/model/Filter"], (Base, Filter) => Base.extend("demo.kunden.controller.Kunden", {
  onTippen(e) { this.filtern(e.getParameter("newValue")); },
  onEnter(e) { this.filtern(e.getParameter("query")); },
  filtern(t) {
    const s = t.trim().toLowerCase(), passt = (w) => w.toLowerCase().includes(s);
    this.getView().byId("tabelle").getBinding("items").filter(s ? new Filter([new Filter({ path: "name", test: passt }),
      new Filter({ path: "ort", test: passt })], false) : null);
  }
}));''', encoding="utf-8")
    (c.parent / "BaseController.js").write_text(
        'sap.ui.define(["sap/ui/core/mvc/Controller"], (Controller) => Controller.extend("demo.kunden.controller.BaseController", {}));', encoding="utf-8")
    ok, detail = aufgaben.grade(t, tmp_path, [])
    assert ok, detail
