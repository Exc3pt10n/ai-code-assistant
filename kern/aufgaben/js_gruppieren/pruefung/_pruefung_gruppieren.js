"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { gruppiereNach } = require("./listen.js");
const leute = [{ name: "Anna", stadt: "Köln", alter: 31 }, { name: "Ben", stadt: "Bonn", alter: 17 },
  { name: "Cem", stadt: "Köln", alter: 45 }, { name: "Dora", stadt: "Aachen", alter: 17 }];
const kopie = JSON.stringify(leute);
pruefe("nach Eigenschaft", () => assert.deepStrictEqual(gruppiereNach(leute, "stadt"),
  { "Köln": [leute[0], leute[2]], Bonn: [leute[1]], Aachen: [leute[3]] }));
pruefe("Reihenfolge der Elemente", () => assert.deepStrictEqual(gruppiereNach(leute, "stadt")["Köln"].map((p) => p.name), ["Anna", "Cem"]));
pruefe("mit Funktion", () => assert.deepStrictEqual(gruppiereNach(leute, (p) => (p.alter >= 18 ? "erwachsen" : "jung")),
  { erwachsen: [leute[0], leute[2]], jung: [leute[1], leute[3]] }));
pruefe("leere Liste", () => assert.deepStrictEqual(gruppiereNach([], "x"), {}));
pruefe("Eingabe unverändert", () => assert.strictEqual(JSON.stringify(leute), kopie));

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
