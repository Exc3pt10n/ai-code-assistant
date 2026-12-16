"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { formatiereDatum } = require("./datum.js");
pruefe("5. Januar", () => assert.strictEqual(formatiereDatum(new Date(2024, 0, 5)), "05.01.2024"));
pruefe("31. Dezember", () => assert.strictEqual(formatiereDatum(new Date(2023, 11, 31)), "31.12.2023"));
pruefe("1. Oktober", () => assert.strictEqual(formatiereDatum(new Date(2026, 9, 1)), "01.10.2026"));
pruefe("29. Februar", () => assert.strictEqual(formatiereDatum(new Date(2028, 1, 29)), "29.02.2028"));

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
