"use strict";
// Gemeinsames Prüfwerkzeug der UI5-Aufgaben: liest XML-Views, prüft alle Namen gegen die Liste von OpenUI5 und führt
// Controller mit nachgestellten Controls aus. Ohne npm-Pakete und ohne Browser.
const fs = require("fs");
const path = require("path");
const LISTE = JSON.parse(fs.readFileSync(path.join(__dirname, "_pruefung_ui5.json"), "utf8"));
const MODULE = new Set(LISTE.module);
const WEBAPP = path.join(process.cwd(), "webapp");
const EIGEN = "demo.kunden.";
const SONDER = new Set(["sap/ui/core/FragmentDefinition", "sap/ui/core/Fragment", "sap/ui/core/ExtensionPoint"]);

function dateien(ende, ordner = WEBAPP) {
  return fs.readdirSync(ordner, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(ordner, e.name);
    return e.isDirectory() ? dateien(ende, p) : p.endsWith(ende) ? [p] : [];
  });
}

// ---------------------------------------------------------------- XML
const zeichen = (s) => s.replace(/&(lt|gt|quot|apos|amp|#\d+|#x[\da-f]+);/gi, (_m, n) => ({ lt: "<", gt: ">", quot: '"', apos: "'", amp: "&" })[n]
  || String.fromCodePoint(n[1] === "x" ? parseInt(n.slice(2), 16) : Number(n.slice(1))));

function lies(datei) {
  const text = fs.readFileSync(datei, "utf8").replace(/<!--[\s\S]*?-->/g, "");
  const name = path.basename(datei);
  const wurzel = { kinder: [], raum: {} };
  let knoten = wurzel;
  const rx = /<\?[\s\S]*?\?>|<\/([\w:.-]+)\s*>|<([\w:.-]+)((?:\s+[\w:.-]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(\/?)>|[^<]+|</g;
  for (const m of text.matchAll(rx)) {
    if (m[1]) {
      if (knoten.tag !== m[1]) throw new Error(`${name}: </${m[1]}> passt nicht zu <${knoten.tag || "?"}>`);
      knoten = knoten.eltern;
    } else if (m[2]) {
      const k = { tag: m[2], attr: {}, kinder: [], eltern: knoten, raum: { ...knoten.raum }, datei: name };
      for (const a of m[3].matchAll(/([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) {
        const wert = zeichen(a[2] ?? a[3]);
        if (a[1] === "xmlns") k.raum[""] = wert;
        else if (a[1].startsWith("xmlns:")) k.raum[a[1].slice(6)] = wert;
        else k.attr[a[1]] = wert;
      }
      const [vor, kurz] = k.tag.includes(":") ? k.tag.split(":") : ["", k.tag];
      k.kurz = kurz;
      k.lib = k.raum[vor] || "";
      k.control = k.lib.startsWith("sap.") && /^[A-Z]/.test(kurz) ? `${k.lib.replace(/\./g, "/")}/${kurz}` : "";
      knoten.kinder.push(k);
      if (!m[4]) knoten = k;
    } else if (m[0] === "<") {
      throw new Error(`${name}: ungültiges XML`);
    }
  }
  if (knoten !== wurzel || !wurzel.kinder.length) throw new Error(`${name}: <${knoten.tag || "?"}> ist nicht geschlossen`);
  return wurzel.kinder[0];
}

const alle = (k) => [k, ...k.kinder.flatMap(alle)];

function einstellungen(modul) {
  const out = {};
  for (let m = modul; LISTE.klassen[m]; m = LISTE.klassen[m].e) for (const [k, v] of Object.entries(LISTE.klassen[m].s)) if (!(k in out)) out[k] = v;
  return out;
}

const FREI = new Set(["class", "binding", "controllerName", "viewName", "async", "stashed"]);

/** Wirft beim ersten Namen, den UI5 nicht kennt. */
function pruefeNamen(k) {
  if (k.control && !SONDER.has(k.control)) {
    if (!LISTE.klassen[k.control]) throw new Error(`${k.datei}: ${k.lib}.${k.kurz} gibt es in UI5 nicht`);
    const da = einstellungen(k.control);
    for (const [a, wert] of Object.entries(k.attr)) {
      if (a.includes(":") || FREI.has(a)) continue;
      if (!(a in da)) throw new Error(`${k.datei}: ${k.kurz} kennt „${a}“ nicht`);
      if (da[a] && /^\w+$/.test(wert) && !da[a].includes(wert)) throw new Error(`${k.datei}: ${k.kurz} ${a}="${wert}" ist kein gültiger Wert`);
    }
    for (const c of k.kinder) if (!c.control && c.lib === k.lib && !(c.kurz in da)) throw new Error(`${k.datei}: ${k.kurz} kennt „${c.kurz}“ nicht`);
  }
  k.kinder.forEach(pruefeNamen);
}

// ---------------------------------------------------------------- Nachgestellte Laufzeit
class Modell {
  constructor(daten) { this.daten = daten === undefined ? {} : daten; }
  teile(p) { return p.replace(/^\//, "").split("/").filter(Boolean); }
  getProperty(p, ctx) {
    const voll = p.startsWith("/") || !ctx ? p : `${ctx.getPath()}/${p}`;
    return this.teile(voll).reduce((o, t) => (o === undefined || o === null ? undefined : o[t]), this.daten);
  }
  getObject(p, ctx) { return this.getProperty(p, ctx); }
  setProperty(p, wert, ctx) {
    const t = this.teile(p.startsWith("/") || !ctx ? p : `${ctx.getPath()}/${p}`);
    const letzter = t.pop();
    const ziel = t.reduce((o, x) => (o[x] === undefined ? (o[x] = {}) : o[x]), this.daten);
    ziel[letzter] = wert;
    return true;
  }
  getData() { return this.daten; }
  setData(d, mischen) { this.daten = mischen ? { ...this.daten, ...d } : d; }
  refresh() {}
  updateBindings() {}
  setDefaultBindingMode() {}
  attachRequestCompleted() {}
  createBindingContext(p) { return new Kontext(this, p); }
}
class Kontext {
  constructor(modell, pfad) { this.modell = modell; this.pfad = pfad; }
  getPath(rest) { return rest ? `${this.pfad}/${rest}` : this.pfad; }
  getModel() { return this.modell; }
  getObject(p) { return this.modell.getProperty(p ? `${this.pfad}/${p}` : this.pfad); }
  getProperty(p) { return this.modell.getProperty(`${this.pfad}/${p}`); }
}
const OPERATOREN = ["All", "Any", "BT", "Contains", "EndsWith", "EQ", "GE", "GT", "LE", "LT", "NB", "NE", "NotAll", "NotAny", "NotContains",
  "NotEndsWith", "NotStartsWith", "StartsWith"];
class Filter {
  constructor(a, b, c) {
    if (Array.isArray(a)) Object.assign(this, { filters: a, and: b === true });
    else if (a && typeof a === "object") Object.assign(this, a);
    else Object.assign(this, { path: a, operator: b, value1: c });
    if (!this.filters && !this.test && !OPERATOREN.includes(this.operator)) throw new Error(`Filter: Operator „${this.operator}“ gibt es nicht`);
  }
  passt(zeile) {
    if (this.filters) return this.and ? passen(this.filters, zeile, true) : this.filters.some((f) => f.passt(zeile));
    const wert = zeile[this.path];
    if (this.test) return this.test(wert);
    const klein = (x) => (typeof x === "string" && !this.caseSensitive ? x.toUpperCase() : x);
    const w = klein(wert), v = klein(this.value1);
    return { Contains: () => String(w ?? "").includes(v), StartsWith: () => String(w ?? "").startsWith(v), EndsWith: () => String(w ?? "").endsWith(v),
      EQ: () => w === v, NE: () => w !== v }[this.operator]?.() ?? false;
  }
}
/** Mehrere Filter nebeneinander: gleicher Pfad heißt oder, verschiedene Pfade heißen und (so macht es UI5). */
function passen(filter, zeile, und = false) {
  if (und) return filter.every((f) => f.passt(zeile));
  const gruppen = {};
  filter.forEach((f, i) => (gruppen[f.path || `#${i}`] ||= []).push(f));
  return Object.values(gruppen).every((g) => g.some((f) => f.passt(zeile)));
}

/** Objekt, das auf unbekannte Methoden mit einer verständlichen Meldung antwortet. */
function streng(name, da) {
  return new Proxy(da, { get: (o, k) => {
    if (k in o || typeof k === "symbol" || k === "then") return o[k];
    throw new Error(`${name}.${String(k)} gibt es nicht`);
  } });
}

/** Controller-Klasse, auch über eine eigene Basisklasse. */
function klasse(prototype) {
  return { prototype, extend: (_name, p) => klasse(Object.assign(Object.create(prototype), p)) };
}

class Buehne {
  constructor(viewDatei) {
    this.modelle = {};
    this.ids = {};
    this.toasts = [];
    this.fragen = [];
    this.offen = new Set();
    this.view = lies(path.join(WEBAPP, viewDatei));
    this.modelle[""] = new Modell(JSON.parse(fs.readFileSync(path.join(WEBAPP, "model", "kunden.json"), "utf8")));
    this.registriere(this.view);
    this.controller = this.ladeController(this.view.attr.controllerName);
  }
  registriere(k) { for (const x of alle(k)) if (x.attr.id) this.ids[x.attr.id] = this.stub(x); }
  modell(name) { return this.modelle[name || ""]; }
  bindung(text) {
    const m = /^\{\s*(?:(\w+)>)?([\w/]+)\s*\}$/.exec(text || "") || /^\{[^}]*path\s*:\s*['"](?:(\w+)>)?([\w/]+)['"]/.exec(text || "");
    return m ? { modell: m[1] || "", pfad: m[2] } : null;
  }
  stub(k) {
    if (k.stub) return k.stub;
    const b = this, werte = {};
    const lesen = (n) => {
      if (n in werte) return werte[n];
      const bind = b.bindung(k.attr[n]);
      return bind ? b.modell(bind.modell)?.getProperty(bind.pfad, k.kontext) : k.attr[n] ?? (n === "value" ? "" : undefined);
    };
    const setzen = (n, w) => {
      const bind = b.bindung(k.attr[n]);
      if (bind && b.modell(bind.modell)) b.modell(bind.modell).setProperty(bind.pfad, w, k.kontext);
      else werte[n] = w;
    };
    const fest = {
      knoten: k, lesen, setzen, getId: () => k.attr.id || "", getProperty: lesen, isOpen: () => b.offen.has(k), getParent: () => (k.eltern?.tag ? b.stub(k.eltern) : null),
      setProperty: (n, w) => { setzen(n, w); return k.stub; },
      open: () => { b.offen.add(k); return k.stub; }, close: () => { b.offen.delete(k); return k.stub; }, destroy: () => b.offen.delete(k),
      getBinding: () => (k.liste ||= { filters: [], filter(f) { this.filters = f ? [].concat(f) : []; return this; }, sort() { return this; }, refresh() {} }),
      getBindingContext: (n) => (k.kontext && (n || "") === k.kontext.name ? k.kontext : undefined),
      setBindingContext: (c) => { k.kontext = c; return k.stub; }, bindElement: () => k.stub, addDependent: () => k.stub, addStyleClass: () => k.stub,
      getModel: (n) => b.modell(n), setModel: (m, n) => { b.modelle[n || ""] = m; return k.stub; }, focus() {},
      attachEventOnce: () => k.stub, attachAfterClose: () => k.stub, getMetadata: () => ({ getName: () => k.control.replace(/\//g, ".") }),
    };
    fest.getObjectBinding = () => null;
    k.stub = new Proxy(fest, { get: (o, n) => {
      if (n in o || typeof n === "symbol" || n === "then") return o[n];
      const m = /^(get|set|is)([A-Z]\w*)$/.exec(n);
      const eig = m && m[2][0].toLowerCase() + m[2].slice(1);
      if (!m || !(eig in einstellungen(k.control))) throw new Error(`${k.kurz}.${n}() gibt es nicht`);
      return m[1] === "set" ? (w) => { setzen(eig, w); return k.stub; } : () => lesen(eig);
    } });
    return k.stub;
  }
  fragment(name) {
    const wurzel = lies(path.join(WEBAPP, `${name.replace(EIGEN, "").replace(/\./g, "/")}.fragment.xml`));
    const teile = wurzel.kurz === "FragmentDefinition" ? wurzel.kinder : [wurzel];
    teile.forEach((t) => this.registriere(t));
    this.fragmente = [...(this.fragmente || []), wurzel];
    return this.stub(teile[0]);
  }
  modul(name) {
    const b = this;
    const fertig = {
      "sap/ui/core/mvc/Controller": klasse({}),
      "sap/ui/model/json/JSONModel": Modell,
      "sap/ui/model/Filter": Filter,
      "sap/ui/model/FilterOperator": streng("FilterOperator", Object.fromEntries(OPERATOREN.map((o) => [o, o]))),
      "sap/m/MessageToast": streng("MessageToast", { show: (t) => { b.toasts.push(String(t)); } }),
      "sap/ui/core/Fragment": streng("Fragment", { load: async (o) => b.fragment(o.name), byId: (_v, id) => b.ids[id] }),
      "sap/ui/core/library": { ValueState: streng("ValueState", { Error: "Error", None: "None", Success: "Success", Warning: "Warning", Information: "Information" }) },
      "sap/m/MessageBox": streng("MessageBox", {
        Action: streng("MessageBox.Action", Object.fromEntries(["ABORT", "CANCEL", "CLOSE", "DELETE", "IGNORE", "NO", "OK", "RETRY", "YES"].map((x) => [x, x]))),
        Icon: streng("MessageBox.Icon", Object.fromEntries(["ERROR", "INFORMATION", "NONE", "QUESTION", "SUCCESS", "WARNING"].map((x) => [x, x]))),
        ...Object.fromEntries(["alert", "confirm", "error", "information", "show", "success", "warning"].map((art) => [art, (text, o) => {
          b.fragen.push({ art, text: String(text), aktionen: (o && o.actions && [].concat(o.actions)) || (art === "confirm" ? ["OK", "CANCEL"] : ["OK"]),
            schluss: (o && o.onClose) || (() => {}) });
        }])),
      }),
    };
    if (name in fertig) return fertig[name];
    if (name.startsWith(EIGEN.replace(/\./g, "/")) || name.startsWith("./") || name.startsWith("../")) {
      return this.lade(path.join(WEBAPP, `${name.replace(EIGEN.replace(/\./g, "/"), "").replace(/^\.\.?\//, name.startsWith("./") ? "controller/" : "")}.js`));
    }
    if (!MODULE.has(name)) throw new Error(`Das Modul ${name} gibt es in UI5 nicht`);
    return function Platzhalter() { return this; };
  }
  lade(datei) {
    let wert;
    const define = (...a) => {
      const f = a.find((x) => typeof x === "function"), deps = a.find(Array.isArray) || [];
      wert = f ? f(...deps.map((d) => this.modul(d))) : a[a.length - 1];
    };
    const sap = { ui: { define, require: define } };
    new Function("sap", "jQuery", fs.readFileSync(datei, "utf8"))(sap, undefined);
    return wert;
  }
  ladeController(name) {
    const b = this;
    const proto = this.lade(path.join(WEBAPP, `${name.replace(EIGEN, "").replace(/\./g, "/")}.controller.js`)).prototype;
    const c = Object.create({
      byId: (id) => b.ids[id], getView: () => ansicht, createId: (id) => id,
      loadFragment: async (o) => b.fragment(o.name),
      getOwnerComponent: () => ({ getModel: (n) => b.modell(n), setModel: (m, n) => { b.modelle[n || ""] = m; } }),
    });
    const ansicht = streng("View", {
      byId: (id) => b.ids[id], getId: () => "ansicht", createId: (id) => id, getController: () => c, addDependent: () => ansicht,
      getModel: (n) => b.modell(n), setModel: (m, n) => { b.modelle[n || ""] = m; return ansicht; }, addStyleClass: () => ansicht,
      getBindingContext: () => undefined, bindElement: () => ansicht, setBusy: () => ansicht,
    });
    for (const n in proto) c[n] = proto[n];
    if (c.onInit) c.onInit();
    return c;
  }
  /** Ereignis auslösen, so wie es in der View steht. */
  ausloesen(k, ereignis, parameter = {}, kontext = null) {
    const wert = k.attr[ereignis] || "";
    const m = /^\.?([\w.]+)(?:\((.*)\))?$/.exec(wert.trim());
    const name = m && m[1].split(".").pop();
    if (!name) throw new Error(`${k.kurz}: ${ereignis} ist nicht belegt`);
    if (typeof this.controller[name] !== "function") throw new Error(`Der Controller hat keine Methode ${name}`);
    if (kontext) { kontext.name = ""; k.kontext = kontext; }
    const quelle = this.stub(k);
    const e = streng("Event", { getSource: () => quelle, getParameter: (n) => parameter[n], getParameters: () => parameter, getId: () => ereignis,
      preventDefault() {}, cancelBubble() {} });
    if (m[2] === undefined || m[2].trim() === "$event" || !m[2].trim()) return this.controller[name](e);
    const argumente = m[2].split(",").map((a) => a.trim()).map((a) => (a === "$event" ? e : /^['"].*['"]$/.test(a) ? a.slice(1, -1)
      : /^\$\{(\w*>)?([\w/]+)\}$/.test(a) && kontext ? kontext.getProperty(/([\w/]+)\}$/.exec(a)[1]) : a === "$controller" ? this.controller : undefined));
    return this.controller[name](...argumente);
  }
  tabelle() {
    const t = alle(this.view).find((k) => ["sap/m/Table", "sap/m/List"].includes(k.control));
    if (!t) throw new Error("Die Tabelle fehlt");
    return t;
  }
  sichtbar() {
    const filter = this.tabelle().liste?.filters || [];
    return this.modell().getProperty("/kunden").filter((z) => passen(filter, z)).map((z) => z.name);
  }
}

const warte = () => new Promise((r) => setTimeout(r, 5));

/** Prüfungen der Reihe nach ausführen und das Ergebnis so melden, wie es die Aufgabensammlung erwartet. */
async function starte(pruefungen) {
  let ok = 0, erster = null;
  for (const [name, fn] of pruefungen) {
    try { await fn(); ok += 1; } catch (e) { erster ||= `${name}: ${e.message}`.split("\n")[0]; }
  }
  console.log(`TEILPUNKTE: ${ok}/${pruefungen.length}`);
  if (erster) { console.log(`FEHLER: ${erster}`.slice(0, 400)); process.exit(1); }
  console.log(`OK: ${ok} Prüfungen bestanden`);
}

const namenStimmen = () => [...dateien(".view.xml"), ...dateien(".fragment.xml")].forEach((d) => pruefeNamen(lies(d)));
module.exports = { Buehne, Kontext, Modell, alle, dateien, lies, namenStimmen, starte, warte };
