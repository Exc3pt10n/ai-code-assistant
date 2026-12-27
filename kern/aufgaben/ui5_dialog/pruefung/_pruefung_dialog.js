"use strict";
const { Buehne, alle, namenStimmen, starte, warte } = require("./_pruefung_ui5.js");

const da = (b, id) => { if (!b.ids[id]) throw new Error(`Die id ${id} fehlt`); return b.ids[id]; };
const druecke = async (b, id) => { b.ausloesen(da(b, id).knoten, "press"); await warte(); };
const oeffne = async (b = new Buehne("view/Kunden.view.xml")) => {
  await druecke(b, "neu");
  if (!da(b, "neuDialog").isOpen()) throw new Error("Der Dialog ist nicht offen");
  return b;
};
const tippe = (b, id, text) => da(b, id).setzen("value", text);
const zahl = (b) => b.modell().getProperty("/kunden").length;

starte([
  ["Alle Namen gibt es in UI5", namenStimmen],
  ["Neu öffnet den Dialog, geladen nur einmal", async () => {
    const b = await oeffne();
    await druecke(b, "neuAbbrechen");
    if (b.ids.neuDialog.isOpen()) throw new Error("Abbrechen schließt nicht");
    await oeffne(b);
    if (b.fragmente.length !== 1) throw new Error("Das Fragment wurde mehrfach geladen");
  }],
  ["Anlegen hängt den Kunden an", async () => {
    const b = await oeffne();
    tippe(b, "neuName", "  Neu AG ");
    tippe(b, "neuOrt", "Bonn");
    await druecke(b, "neuAnlegen");
    const k = b.modell().getProperty("/kunden")[4] || {};
    if (zahl(b) !== 5 || k.name !== "Neu AG" || k.ort !== "Bonn" || k.status !== "neu") throw new Error(`angelegt ist ${JSON.stringify(k)}`);
    if (b.ids.neuDialog.isOpen()) throw new Error("Der Dialog bleibt offen");
  }],
  ["Leerer Name wird rot", async () => {
    const b = await oeffne();
    tippe(b, "neuName", "   ");
    await druecke(b, "neuAnlegen");
    if (zahl(b) !== 4 || !b.ids.neuDialog.isOpen()) throw new Error("trotzdem angelegt oder geschlossen");
    if (b.ids.neuName.getValueState() !== "Error" || !b.ids.neuName.getValueStateText()) throw new Error("Fehlerzustand oder Hinweistext fehlt");
  }],
  ["Nächstes Öffnen beginnt leer", async () => {
    const b = await oeffne();
    await druecke(b, "neuAnlegen");
    tippe(b, "neuOrt", "Ulm");
    await druecke(b, "neuAbbrechen");
    await oeffne(b);
    if (b.ids.neuName.getValue() || b.ids.neuOrt.getValue() || (b.ids.neuName.getValueState() || "None") !== "None") throw new Error("alte Eingaben sind noch da");
    if (zahl(b) !== 4) throw new Error("Abbrechen hat etwas geändert");
  }],
]);
