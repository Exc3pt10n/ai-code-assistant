"use strict";
const { versandkosten } = require("./versand");
const { rabattFuer } = require("./gutscheine");

const VERSANDFREI_AB = 5000; // Cent

function abrechnen(korb, gutschein) {
  const warenwert = korb.warenwert();
  const rabatt = rabattFuer(gutschein, warenwert);
  const versand = warenwert >= VERSANDFREI_AB ? 0 : versandkosten(korb.gewicht());
  return { warenwert, rabatt, versand, gesamt: warenwert - rabatt + versand };
}

module.exports = { abrechnen };
