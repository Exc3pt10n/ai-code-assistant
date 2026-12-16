"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { Verteiler } = require("./verteiler.js");
pruefe("on und emit mit Argumenten, Reihenfolge", () => {
  const v = new Verteiler(); const log = [];
  v.on("a", (x, y) => log.push(["1", x, y])); v.on("a", (x) => log.push(["2", x]));
  assert.strictEqual(v.emit("a", 5, 6), true);
  assert.deepStrictEqual(log, [["1", 5, 6], ["2", 5]]);
  assert.strictEqual(v.emit("b"), false);
});
pruefe("Rückgabe von on meldet ab", () => {
  const v = new Verteiler(); let n = 0;
  const ab = v.on("a", () => n++); v.emit("a"); ab(); assert.strictEqual(v.emit("a"), false); assert.strictEqual(n, 1);
});
pruefe("once nur einmal", () => {
  const v = new Verteiler(); let n = 0;
  v.once("a", () => n++); v.emit("a"); v.emit("a"); assert.strictEqual(n, 1);
});
pruefe("off entfernt eine von zwei Anmeldungen", () => {
  const v = new Verteiler(); let n = 0; const f = () => n++;
  v.on("a", f); v.on("a", f); v.emit("a"); assert.strictEqual(n, 2);
  v.off("a", f); v.emit("a"); assert.strictEqual(n, 3);
});
pruefe("Anmelden/Abmelden während emit wirkt erst beim nächsten Mal", () => {
  const v = new Verteiler(); const log = [];
  const b = () => log.push("b");
  v.on("a", () => { log.push("a"); v.on("a", () => log.push("neu")); v.off("a", b); });
  v.on("a", b);
  v.emit("a"); assert.deepStrictEqual(log, ["a", "b"]);
});
pruefe("Fehler: übrige laufen, dann AggregateError", () => {
  const v = new Verteiler(); const log = [];
  v.on("a", () => { throw new Error("eins"); }); v.on("a", () => log.push("ok")); v.on("a", () => { throw new Error("zwei"); });
  let fehler = null;
  try { v.emit("a"); } catch (e) { fehler = e; }
  assert.ok(fehler instanceof AggregateError, "AggregateError erwartet");
  assert.deepStrictEqual(fehler.errors.map((e) => e.message), ["eins", "zwei"]);
  assert.deepStrictEqual(log, ["ok"]);
});
pruefe("once und Fehler", () => {
  const v = new Verteiler(); let n = 0;
  v.once("a", () => { n++; throw new Error("x"); });
  assert.throws(() => v.emit("a")); assert.strictEqual(v.emit("a"), false); assert.strictEqual(n, 1);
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
