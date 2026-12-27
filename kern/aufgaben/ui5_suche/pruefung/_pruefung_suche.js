"use strict";
const { Buehne, alle, namenStimmen, starte } = require("./_pruefung_ui5.js");

const suche = (b) => {
  const k = alle(b.view).find((x) => x.control === "sap/m/SearchField");
  if (!k) throw new Error("Kein sap.m.SearchField in der View");
  return k;
};
const tippe = (b, text) => { const k = suche(b); b.stub(k).setValue(text); b.ausloesen(k, "liveChange", { newValue: text, value: text }); return b.sichtbar(); };
const enter = (b, text) => { const k = suche(b); b.stub(k).setValue(text); b.ausloesen(k, "search", { query: text }); return b.sichtbar(); };
const gleich = (ist, soll) => { if (ist.join() !== soll.join()) throw new Error(`sichtbar ist ${ist.join(", ") || "nichts"} statt ${soll.join(", ") || "nichts"}`); };
const ALLE = ["Bergmann GmbH", "Hansen KG", "Maler Lorenz", "Otto Brandt"];

starte([
  ["Alle Namen gibt es in UI5", namenStimmen],
  ["Suche beim Tippen in Name oder Ort", () => gleich(tippe(new Buehne("view/Kunden.view.xml"), "berg"), ["Bergmann GmbH", "Hansen KG"])],
  ["Suche mit Enter", () => gleich(enter(new Buehne("view/Kunden.view.xml"), "ess"), ["Otto Brandt"])],
  ["Leerzeichen am Rand zählen nicht", () => gleich(enter(new Buehne("view/Kunden.view.xml"), "  hamburg "), ["Maler Lorenz"])],
  ["Leeres Feld zeigt alle", () => { const b = new Buehne("view/Kunden.view.xml"); tippe(b, "xyz"); gleich(b.sichtbar(), []); gleich(tippe(b, ""), ALLE); }],
  ["Das Modell bleibt unverändert", () => { const b = new Buehne("view/Kunden.view.xml"); tippe(b, "berg"); gleich(b.modell().getProperty("/kunden").map((z) => z.name), ALLE); }],
]);
