"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { Warteschlange } = require("./warteschlange.js");
pruefe("leer", () => { const w = new Warteschlange(); assert.strictEqual(w.laenge, 0); assert.strictEqual(w.naechster(), undefined); });
pruefe("höchste Priorität zuerst", () => {
  const w = new Warteschlange();
  w.einreihen("normal", 1); w.einreihen("dringend", 5); w.einreihen("egal", 0);
  assert.strictEqual(w.laenge, 3);
  assert.deepStrictEqual([w.naechster(), w.naechster(), w.naechster()], ["dringend", "normal", "egal"]);
  assert.strictEqual(w.laenge, 0);
});
pruefe("gleiche Priorität: zuerst eingereiht zuerst heraus", () => {
  const w = new Warteschlange();
  ["a", "b", "c", "d"].forEach((x) => w.einreihen(x, 2));
  w.einreihen("z", 3);
  assert.deepStrictEqual([w.naechster(), w.naechster(), w.naechster(), w.naechster(), w.naechster()], ["z", "a", "b", "c", "d"]);
});
pruefe("negative Prioritäten und falsy-Werte", () => {
  const w = new Warteschlange();
  w.einreihen(0, -1); w.einreihen("", -5); w.einreihen(null, 2);
  assert.deepStrictEqual([w.naechster(), w.naechster(), w.naechster()], [null, 0, ""]);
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
