"use strict";
// Texte zur eingestellten Sprache holen, bevor app.js startet (dort stehen feste Texte auch außerhalb von Funktionen).
const SPRACHE = document.documentElement.lang === "en" ? "en" : "de";
const T = i18nMachen(SPRACHE === "de" ? null : (() => {
  const x = new XMLHttpRequest();
  x.open("GET", "/en.json", false);
  x.send();
  return x.status === 200 ? JSON.parse(x.responseText) : {};
})());
// Zahlen und Datum: auf Englisch in der Schreibweise des Rechners (12/24/2026 oder 24/12/2026)
const LOCALE = SPRACHE === "de" ? "de-DE" : /^en\b/.test(navigator.language) ? navigator.language : "en-US";
const KOMMA = SPRACHE === "de" ? "," : ".";
if (SPRACHE !== "de") i18nSeite(document.body, T);
