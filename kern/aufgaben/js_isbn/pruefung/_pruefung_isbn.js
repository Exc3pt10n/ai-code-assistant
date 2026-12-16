"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { pruefeIsbn10 } = require("./isbn.js");
const faelle = [["3-598-21508-8", true], ["3-598-21508-9", false], ["3-598-21507-X", true], ["3598215088", true],
  ["3 598 21508 8", true], ["359821508", false], ["3-598-21508-88", false], ["3-598-2X508-8", false],
  ["X-598-21508-8", false], ["", false], ["0-306-40615-2", true], ["0-306-40615-3", false]];
for (const [text, erwartet] of faelle) {
  pruefe(`pruefeIsbn10(${JSON.stringify(text)})`, () => assert.strictEqual(pruefeIsbn10(text), erwartet,
    `pruefeIsbn10(${JSON.stringify(text)}) sollte ${erwartet} sein`));
}

(async () => {
  let ok = 0, erster = null;
  for (const [name, fn] of pruefungen) {
    try { await fn(); ok++; } catch (e) {
      const knapp = (v) => { const t = JSON.stringify(v); return t && t.length > 120 ? t.slice(0, 117) + "..." : t; };
      const text = e && e.generatedMessage && "expected" in e
        ? `ist ${knapp(e.actual)}, erwartet ${knapp(e.expected)}` : String((e && e.message) || e).split("\n")[0];
      if (erster === null) erster = `${name}: ${text}`;
    }
  }
  console.log(`TEILPUNKTE: ${ok}/${pruefungen.length}`);
  if (erster !== null) { console.log(`FEHLER: ${erster}`); process.exit(1); }
  console.log(`OK: ${pruefungen.length} Prüfungen bestanden`);
})();
