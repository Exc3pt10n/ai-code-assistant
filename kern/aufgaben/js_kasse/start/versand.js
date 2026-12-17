"use strict";
// Versandstaffel nach Gewicht (Cent)
function versandkosten(gewichtGramm) {
  if (gewichtGramm <= 1000) return 490;
  if (gewichtGramm <= 5000) return 690;
  return 1290;
}

module.exports = { versandkosten };
