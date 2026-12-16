"use strict";
const assert = require("assert");
const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const { Speicher } = require("./speicher.js");
pruefe("einfaches set/get/has/delete/size", () => {
  const s = new Speicher({ kapazitaet: 3 });
  assert.strictEqual(s.set("a", 1), s); s.set("b", 2);
  assert.strictEqual(s.get("a"), 1); assert.strictEqual(s.has("b"), true); assert.strictEqual(s.size, 2);
  assert.strictEqual(s.delete("a"), true); assert.strictEqual(s.delete("a"), false); assert.strictEqual(s.get("a"), undefined);
});
pruefe("am längsten nicht benutzt fliegt raus", () => {
  const s = new Speicher({ kapazitaet: 2 });
  s.set("a", 1); s.set("b", 2); s.get("a"); s.set("c", 3);
  assert.strictEqual(s.has("b"), false, "b hätte entfernt werden müssen"); assert.strictEqual(s.get("a"), 1); assert.strictEqual(s.get("c"), 3);
  assert.strictEqual(s.size, 2);
});
pruefe("has zählt nicht als Benutzung", () => {
  const s = new Speicher({ kapazitaet: 2 });
  s.set("a", 1); s.set("b", 2); s.has("a"); s.set("c", 3);
  assert.strictEqual(s.has("a"), false, "a hätte entfernt werden müssen");
});
pruefe("set auf vorhandenen Schlüssel zählt als Benutzung, nicht als neuer Eintrag", () => {
  const s = new Speicher({ kapazitaet: 2 });
  s.set("a", 1); s.set("b", 2); s.set("a", 10); s.set("c", 3);
  assert.strictEqual(s.get("a"), 10); assert.strictEqual(s.has("b"), false); assert.strictEqual(s.size, 2);
});
pruefe("Ablaufzeit mit eigener Uhr", () => {
  let t = 1000; const s = new Speicher({ kapazitaet: 5, lebensdauer: 100, jetzt: () => t });
  s.set("a", 1); t = 1050; s.set("b", 2);
  t = 1099; assert.strictEqual(s.get("a"), 1);
  t = 1100; assert.strictEqual(s.get("a"), undefined, "a ist nach 100 ms abgelaufen"); assert.strictEqual(s.has("a"), false);
  assert.strictEqual(s.size, 1, "abgelaufene Einträge zählen nicht");
  t = 1120; s.set("b", 3); t = 1200; assert.strictEqual(s.get("b"), 3, "set startet die Lebensdauer neu");
  t = 1220; assert.strictEqual(s.get("b"), undefined);
});
pruefe("ohne Lebensdauer läuft nichts ab", () => {
  let t = 0; const s = new Speicher({ kapazitaet: 1, jetzt: () => t });
  s.set("a", 1); t = 1e12; assert.strictEqual(s.get("a"), 1);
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
