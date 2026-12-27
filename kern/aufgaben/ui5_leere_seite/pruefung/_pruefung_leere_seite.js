"use strict";
const { Buehne, alle, namenStimmen, starte } = require("./_pruefung_ui5.js");

const feld = (b, id) => { const k = alle(b.view).find((x) => x.attr.id === id); if (!k) throw new Error(`Die id ${id} fehlt`); return k; };
const suche = (text) => {
  const b = new Buehne("view/Kunden.view.xml"), k = feld(b, "suche");
  b.stub(k).setValue(text);
  b.ausloesen(k, "search", { query: text });
  return b.sichtbar().join();
};

starte([
  ["Alle Namen gibt es in UI5", namenStimmen],
  ["Suche mit Enter filtert nach dem Namen", () => { const s = suche("berg"); if (s !== "Bergmann GmbH") throw new Error(`sichtbar ist ${s || "nichts"}`); }],
  ["Leeres Feld zeigt alle", () => { if (suche("").split(",").length !== 4) throw new Error("nicht alle Kunden sichtbar"); }],
  ["Speichern meldet sich", () => {
    const b = new Buehne("view/Kunden.view.xml"), k = feld(b, "speichern");
    if (k.attr.type !== "Emphasized") throw new Error(`type ist ${k.attr.type}`);
    b.ausloesen(k, "press");
    if (b.toasts.join() !== "Gespeichert") throw new Error("Meldung fehlt");
  }],
  ["Text ohne Treffer", () => {
    const t = feld(new Buehne("view/Kunden.view.xml"), "tabelle");
    if (t.attr.noDataText !== "Keine Kunden gefunden" && !alle(t).some((k) => k.kurz === "noData")) throw new Error("noDataText fehlt");
  }],
  ["Status rot bei gesperrten Kunden", () => {
    const k = alle(new Buehne("view/Kunden.view.xml").view).find((x) => ["sap/m/ObjectStatus", "sap/m/ObjectNumber"].includes(x.control));
    if (!k || !/Error/.test(k.attr.state || "") || !/gesperrt/.test(k.attr.state)) throw new Error("ObjectStatus mit state fehlt");
  }],
]);
