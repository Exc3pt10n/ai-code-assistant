"use strict";

/** Datum als TT.MM.JJJJ, z. B. 05.01.2024 */
function formatiereDatum(d) {
  const tag = String(d.getDate()).padStart(2, "0");
  const monat = String(d.getMonth()).padStart(2, "0");
  return `${tag}.${monat}.${d.getFullYear()}`;
}

module.exports = { formatiereDatum };
