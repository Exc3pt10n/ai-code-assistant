"use strict";
const { Buehne, Kontext, alle, namenStimmen, starte, warte } = require("./_pruefung_ui5.js");

const knopf = (b) => {
  const k = alle(b.view).find((x) => x.control === "sap/m/Button" && x.attr.icon === "sap-icon://delete");
  if (!k) throw new Error("Kein Button mit sap-icon://delete in der View");
  return k;
};
const klick = async (zeile) => {
  const b = new Buehne("view/Kunden.view.xml");
  b.ausloesen(knopf(b), "press", {}, new Kontext(b.modell(), `/kunden/${zeile}`));
  await warte();
  if (b.fragen.length !== 1) throw new Error("Es kam keine Rückfrage");
  return b;
};
const namen = (b) => b.modell().getProperty("/kunden").map((z) => z.name).join();
const NEIN = ["CANCEL", "NO", "CLOSE", "ABORT", "Abbrechen", "Nein"];

starte([
  ["Alle Namen gibt es in UI5", namenStimmen],
  ["Vier Spalten, vier Zellen", () => {
    const t = new Buehne("view/Kunden.view.xml").tabelle();
    const zeile = alle(t).find((k) => k.control === "sap/m/ColumnListItem");
    const zellen = zeile.kinder.flatMap((k) => (k.kurz === "cells" ? k.kinder : k.control ? [k] : []));
    if (alle(t).filter((k) => k.control === "sap/m/Column").length !== 4 || zellen.length !== 4) throw new Error("Spalten und Zellen passen nicht zusammen");
  }],
  ["Button rot mit Tooltip", () => {
    const a = knopf(new Buehne("view/Kunden.view.xml")).attr;
    if (!["Reject", "Negative"].includes(a.type) || !a.tooltip) throw new Error(`type ist ${a.type}, tooltip ist ${a.tooltip}`);
  }],
  ["Rückfrage nennt den Kunden, vorher ändert sich nichts", async () => {
    const b = await klick(1);
    if (!b.fragen[0].text.includes("Hansen KG")) throw new Error(`Text ist ${b.fragen[0].text}`);
    if (!namen(b).includes("Hansen KG") || b.toasts.length) throw new Error("schon vor der Bestätigung gelöscht");
  }],
  ["Bestätigen löscht genau diesen Kunden", async () => {
    const b = await klick(1), f = b.fragen[0];
    f.schluss(f.aktionen.find((a) => !NEIN.includes(a)));
    await warte();
    if (namen(b) !== "Bergmann GmbH,Maler Lorenz,Otto Brandt") throw new Error(`übrig ist ${namen(b)}`);
    if (b.toasts.join() !== "Hansen KG gelöscht") throw new Error(`Meldung ist ${b.toasts.join() || "leer"}`);
  }],
  ["Abbrechen ändert nichts", async () => {
    const b = await klick(0), f = b.fragen[0];
    f.schluss(f.aktionen.find((a) => NEIN.includes(a)) || "CLOSE");
    await warte();
    if (namen(b).split(",").length !== 4 || b.toasts.length) throw new Error("trotz Abbrechen gelöscht oder gemeldet");
  }],
]);
