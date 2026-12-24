"use strict";
// Sprache der Oberfläche. Der deutsche Text im Code ist zugleich der Schlüssel; die Übersetzungen stehen in en.json.
// Übersetzt wird nur der feste Text: T`Zweig ${name}` schlägt „Zweig {0}“ nach und setzt den Wert danach ein. Was von
// außen kommt (Projektnamen, Code, Antworten des Modells), geht dadurch nie durch die Übersetzung.
// Vorlagen mit HTML zerfallen an den Tags in einzelne Texte; title, placeholder, aria-label und alt zählen mit.
// Mehrzahl in der Übersetzung: „{0} {0|file|files}“ wählt nach dem Wert von {0}.

const I18N_TAG = /(<\/?(?!\/?(?:b|code|strong|em|kbd|i)>)[a-zA-Z!][^>]*>)/;
const I18N_ATTR = /\b(title|placeholder|aria-label|alt|data-tip)="([^"]*)"/g;
// Platzhalter stehen intern zwischen zwei Zeichen, die in keinem Text vorkommen („{datei}“ ist normaler Text)
const I18N_PH = /\uE000(\d+)\uE001/g;

function i18nMachen(texte) {
  const fertig = new Map();             // Vorlage → übersetzte Vorlage

  // Ein Text ohne Tags; Leerraum am Rand bleibt stehen, Zeilenumbrüche innen zählen als ein Leerzeichen
  function stueck(roh) {
    const nummern = [];
    const key = roh.replace(I18N_PH, (_, n) => {
      if (!nummern.includes(n)) nummern.push(n);
      return `{${nummern.indexOf(n)}}`;
    }).replace(/\s+/g, " ").trim();
    if (!key || !Object.hasOwn(texte, key)) return roh;
    const neu = texte[key].replace(/\{(\d+)(\|[^{}]*)?\}/g, (_, i, wahl) => `\uE000${nummern[+i]}${wahl || ""}\uE001`);
    return roh.match(/^\s*/)[0] + neu + roh.match(/\s*$/)[0];
  }

  function vorlage(roh) {
    let v = fertig.get(roh);
    if (v === undefined) {
      v = roh.replace(I18N_ATTR, (_, name, wert) => `${name}="${stueck(wert)}"`)
        .split(I18N_TAG).map((t, i) => (i % 2 ? t : stueck(t))).join("");
      fertig.set(roh, v);
    }
    return v;
  }

  const eins = (wert) => /^\D*0*1$/.test(String(wert).trim());

  // T("Text") oder T`Text mit ${wert}`
  return function T(text, ...werte) {
    const teile = typeof text === "string" ? [text] : text;
    if (!texte) return teile.reduce((a, t, i) => a + String(werte[i - 1]) + t);
    const roh = teile.reduce((a, t, i) => `${a}\uE000${i - 1}\uE001${t}`);
    return vorlage(roh).replace(/\uE000(\d+)(?:\|([^|\uE001]*)\|([^\uE001]*))?\uE001/g,
      (_, i, ein, viele) => (ein === undefined ? String(werte[+i]) : eins(werte[+i]) ? ein : viele));
  };
}

// index.html: feste Texte einmal beim Start übersetzen
function i18nSeite(wurzel, T) {
  const lauf = document.createTreeWalker(wurzel, NodeFilter.SHOW_TEXT);
  while (lauf.nextNode()) lauf.currentNode.data = T(lauf.currentNode.data);
  for (const name of ["title", "placeholder", "aria-label"])
    wurzel.querySelectorAll(`[${name}]`).forEach((e) => e.setAttribute(name, T(e.getAttribute(name))));
}

if (typeof document === "undefined") module.exports = { i18nMachen, I18N_TAG, I18N_ATTR };   // für die Tests (node)
