"use strict";
const { artikel } = require("./artikel");

class Warenkorb {
  constructor() {
    this.positionen = [];
  }

  add(nr, menge = 1) {
    artikel(nr); // prüft, ob es den Artikel gibt
    this.positionen.push({ nr, menge });
    return this;
  }

  warenwert() {
    return this.positionen.reduce((s, p) => s + artikel(p.nr).preisCent * p.menge, 0);
  }

  gewicht() {
    return this.positionen.reduce((s, p) => s + artikel(p.nr).gewichtGramm * p.menge, 0);
  }
}

module.exports = { Warenkorb };
