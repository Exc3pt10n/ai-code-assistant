"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { ladeAlle } = require("./laden.js");
const warte = (ms, wert) => new Promise((ok) => setTimeout(() => ok(wert), ms));
pruefe("Reihenfolge trotz unterschiedlicher Dauer", async () => {
  const r = await ladeAlle([1, 2, 3], (id) => warte(40 - id * 10, `E${id}`));
  assert.deepStrictEqual(r, ["E1", "E2", "E3"]);
});
pruefe("leere Liste", async () => assert.deepStrictEqual(await ladeAlle([], () => warte(1, 0)), []));
pruefe("Fehler wird weitergegeben", async () => {
  await assert.rejects(ladeAlle([1, 2], (id) => (id === 2 ? Promise.reject(new Error("kaputt")) : warte(5, id))), /kaputt/);
});
pruefe("jede id genau einmal", async () => {
  const gesehen = [];
  await ladeAlle([5, 6, 7], (id) => { gesehen.push(id); return warte(1, id); });
  assert.deepStrictEqual(gesehen.sort(), [5, 6, 7]);
});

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
