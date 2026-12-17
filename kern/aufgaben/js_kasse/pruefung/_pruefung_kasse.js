"use strict";
const path = require("path");
const assert = require("assert");
const { Warenkorb } = require(path.join(process.cwd(), "warenkorb.js"));
const { abrechnen } = require(path.join(process.cwd(), "kasse.js"));

const pruefungen = [];
const pruefe = (name, fn) => pruefungen.push([name, fn]);
const korb = (...paare) => { const k = new Warenkorb(); for (const [nr, m] of paare) k.add(nr, m); return k; };

pruefe("ohne Gutschein wie bisher", () => {
  assert.deepStrictEqual(abrechnen(korb(["A100", 2])), { warenwert: 1798, rabatt: 0, versand: 490, gesamt: 2288 });
  assert.deepStrictEqual(abrechnen(korb(["A100", 2]), ""), { warenwert: 1798, rabatt: 0, versand: 490, gesamt: 2288 });
  assert.deepStrictEqual(abrechnen(korb(["A400", 1]), null), { warenwert: 6900, rabatt: 0, versand: 0, gesamt: 6900 });
});
pruefe("PROZENT10 und Schreibweise", () => {
  assert.deepStrictEqual(abrechnen(korb(["A200", 1], ["A300", 1]), " prozent10 "),
    { warenwert: 3449, rabatt: 345, versand: 690, gesamt: 3794 });
});
pruefe("FEST5 nie mehr als der Warenwert", () => {
  assert.deepStrictEqual(abrechnen(korb(["A100", 1]), "FEST5"), { warenwert: 899, rabatt: 500, versand: 490, gesamt: 889 });
  assert.deepStrictEqual(abrechnen(korb(["A300", 1]), "Fest5"), { warenwert: 450, rabatt: 450, versand: 490, gesamt: 490 });
});
pruefe("VERSANDFREI", () => {
  assert.deepStrictEqual(abrechnen(korb(["A200", 2]), "versandfrei"), { warenwert: 5998, rabatt: 0, versand: 0, gesamt: 5998 });
  assert.deepStrictEqual(abrechnen(korb(["A300", 1]), "VERSANDFREI"), { warenwert: 450, rabatt: 0, versand: 0, gesamt: 450 });
});
pruefe("versandfrei ab 50 € nach Abzug des Rabatts", () => {
  // 52,47 € Warenwert, nach Rabatt unter 50 € -> Versand nach Gewicht (2050 g -> 6,90 €)
  assert.deepStrictEqual(abrechnen(korb(["A200", 1], ["A100", 2], ["A300", 1]), "PROZENT10"),
    { warenwert: 5247, rabatt: 525, versand: 690, gesamt: 5412 });
  assert.deepStrictEqual(abrechnen(korb(["A200", 1], ["A100", 2], ["A300", 1]), "FEST5"),
    { warenwert: 5247, rabatt: 500, versand: 690, gesamt: 5437 });
  assert.deepStrictEqual(abrechnen(korb(["A200", 2]), "FEST5"), { warenwert: 5998, rabatt: 500, versand: 0, gesamt: 5498 });
  assert.deepStrictEqual(abrechnen(korb(["A400", 1]), "FEST5"), { warenwert: 6900, rabatt: 500, versand: 0, gesamt: 6400 });
});
pruefe("unbekannter Gutschein", () => {
  assert.throws(() => abrechnen(korb(["A100", 1]), "  Sommer24 "), (e) => e instanceof Error && e.message === "Unbekannter Gutschein: Sommer24");
});
pruefe("leerer Warenkorb kostet nichts", () => {
  assert.deepStrictEqual(abrechnen(new Warenkorb()), { warenwert: 0, rabatt: 0, versand: 0, gesamt: 0 });
  assert.deepStrictEqual(abrechnen(new Warenkorb(), "FEST5"), { warenwert: 0, rabatt: 0, versand: 0, gesamt: 0 });
});
pruefe("gleicher Artikel zweimal = eine Position", () => {
  const k = korb(["A100", 1], ["A300", 2], ["A100", 3]);
  assert.strictEqual(k.positionen.length, 2, "A100 sollte nur eine Position sein");
  const a = k.positionen.find((p) => p.nr === "A100");
  assert.strictEqual(a.menge, 4);
  assert.strictEqual(k.warenwert(), 4 * 899 + 2 * 450);
});

let ok = 0, erster = null;
for (const [name, fn] of pruefungen) {
  try { fn(); ok += 1; } catch (e) { if (!erster) erster = `${name}: ${e.message}`.split("\n")[0]; }
}
console.log(`TEILPUNKTE: ${ok}/${pruefungen.length}`);
if (erster) { console.log(`FEHLER: ${erster}`.slice(0, 400)); process.exit(1); }
console.log(`OK: ${ok} Prüfungen bestanden`);
