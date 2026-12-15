"use strict";

/**
 * Lädt alle Einträge.
 * @param {Array<number>} ids
 * @param {(id: number) => Promise<any>} lade
 * @returns {Promise<Array<any>>} Ergebnisse in der Reihenfolge der ids
 */
async function ladeAlle(ids, lade) {
  const ergebnisse = [];
  ids.forEach(async (id) => {
    ergebnisse.push(await lade(id));
  });
  return ergebnisse;
}

module.exports = { ladeAlle };
