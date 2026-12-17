"use strict";
// Artikelstamm: Preis in Cent, Gewicht in Gramm
const KATALOG = {
  A100: { name: "Tasse", preisCent: 899, gewichtGramm: 350 },
  A200: { name: "Teekanne", preisCent: 2999, gewichtGramm: 1200 },
  A300: { name: "Teedose", preisCent: 450, gewichtGramm: 150 },
  A400: { name: "Gusseisen-Kessel", preisCent: 6900, gewichtGramm: 4800 },
};

function artikel(nr) {
  const a = KATALOG[nr];
  if (!a) throw new Error("Unbekannter Artikel: " + nr);
  return a;
}

module.exports = { KATALOG, artikel };
