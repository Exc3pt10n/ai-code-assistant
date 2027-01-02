"use strict";
// Modelle von Ollama durchsuchen: Lokal und Cloud getrennt, dazu Filter und Sortierungen wie auf ollama.com/search.
// Die Liste holt der Server (kern/modellsuche.py), hier wird sie nur angezeigt, in Ollamas Reihenfolge und ohne eigene
// Bewertung. Sie steht in der Ersteinrichtung und unter „Modelle verwalten“; beide teilen sich Filter und Ergebnis.
const modellSuche = (() => {
  const WO = [["", T("Alle")], ["local", T("Lokal"), "cpu"], ["cloud", "Cloud", "globe"]];
  const KANN = [["tools", T("Werkzeuge")], ["thinking", T("Nachdenken")], ["vision", T("Bilder")], ["embedding", "Embedding"], ["decision", T("Entscheidung")]];
  const SORT = [["popular", T("Beliebteste")], ["newest", T("Neueste")], ["name", "Name"], ["price", T("Preis")], ["context", T("Kontextgröße")]];
  const GB = [["", T("Alle Größen")], ["8", T("bis 8 GB")], ["16", T("bis 16 GB")], ["32", T("bis 32 GB")], ["64", T("bis 64 GB")], ["over64", T("über 64 GB")]];
  const NAMEN = { ...Object.fromEntries(KANN), audio: "Audio" };
  const VERBRAUCH = ["", T("gering"), T("mittel"), T("hoch"), T("sehr hoch")];
  const ERST = 6;                        // so viele Fassungen eines Modells stehen sofort da
  const wahl = { q: "", wo: "local", f: new Set(), o: "popular", s: "" };
  let liste = null, weiter = false, seite = 1, laedt = false, fehler = "", nr = 0, tippt = 0;
  let offen = "", alle = false;          // aufgeklapptes Modell; alle seine Fassungen zeigen?
  const fassungen = new Map();           // Modell → Fassungen, {fehler} oder null, solange geladen wird

  const gb = (n) => `${String(n >= 10 ? Math.round(n) : n).replace(".", KOMMA)} GB`;
  const kurz = (n) => Number(n).toLocaleString(LOCALE, { notation: "compact", maximumFractionDigits: 1 });
  const datum = (d) => new Date(d).toLocaleDateString(LOCALE, { timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric" });
  const seiteUrl = (name) => `https://ollama.com/${name.includes("/") ? "" : "library/"}${name}`;
  const keinChat = (m) => m.faehigkeiten.some((f) => f === "embedding" || f === "decision");
  const option = (gewaehlt) => ([wert, text]) => `<option value="${wert}" ${wert === gewaehlt ? "selected" : ""}>${text}</option>`;

  function adresse() {
    const p = new URLSearchParams({ q: wahl.q, wo: wahl.wo, o: wahl.o, s: wahl.wo === "cloud" ? "" : wahl.s, page: seite });
    wahl.f.forEach((f) => p.append("f", f));
    return "/api/model_search?" + p;
  }

  async function laden(mehr = false) {
    const meine = ++nr;
    seite = mehr ? seite + 1 : 1;
    laedt = true; fehler = "";
    if (!mehr) { weiter = false; offen = ""; }
    zeichnen();
    try {
      const r = await api(adresse());
      if (meine !== nr) return;          // inzwischen wurde anders gefiltert
      const da = new Set(mehr ? liste.map((m) => m.name) : []);
      liste = [...(mehr ? liste : []), ...r.modelle.filter((m) => !da.has(m.name))];
      weiter = r.weiter;
    } catch (e) {
      if (meine !== nr) return;
      fehler = e.message;
      if (mehr) seite--; else liste = null;
    }
    laedt = false;
    zeichnen();
  }

  async function aufklappen(name) {
    offen = offen === name ? "" : name;
    alle = false;
    const alt = fassungen.get(name);
    if (offen && (alt === undefined || (alt && alt.fehler))) {
      fassungen.set(name, null);
      zeichnen();
      try { fassungen.set(name, (await api("/api/model_tags?name=" + encodeURIComponent(name))).varianten); }
      catch (e) { fassungen.set(name, { fehler: e.message }); }
    }
    zeichnen();
  }

  function fassungHtml(m, v) {
    const belegt = S.pulling && !S.pulling.done, da = modelInstalled(v.name);
    const aktiv = da && (v.name === S.settings.model || v.name + ":latest" === S.settings.model);
    const groesse = v.cloud ? "☁ Cloud" : v.gb == null ? "" : v.gb_ab < v.gb ? T`${gb(v.gb_ab)} bis ${gb(v.gb)}` : gb(v.gb);
    const knopf = aktiv ? T('<span class="tag accent">aktiv</span>')
      : da ? (keinChat(m) ? T('<span class="tag good">installiert ✓</span>') : T`<button class="btn" data-ms-use="${esc(v.name)}">Verwenden</button>`)
      // Ohne aktives Modell würde der Server das geladene gleich benutzen, das geht mit diesen nicht
      : keinChat(m) ? T`<button class="btn" data-ms-pull="${esc(v.name)}" ${belegt || !S.settings.model ? "disabled" : ""}>Herunterladen</button>`
      : T`${S.settings.model ? T`<button class="btn" data-ms-pull="${esc(v.name)}" ${belegt ? "disabled" : ""}>Nur herunterladen</button>` : ""}
        <button class="btn primary" data-ms-pulluse="${esc(v.name)}" ${belegt ? "disabled" : ""}>Installieren &amp; verwenden</button>`;
    return `<div class="ms-fassung"><div class="mg-info"><code>${esc(v.name)}</code>
        <div class="mg-sub">${[groesse, v.kontext && T`${esc(v.kontext)} Kontext`].filter(Boolean).join(" · ")} ${v.cloud ? "" : fitText(v.gb)}</div></div>
      <div class="mg-actions">${knopf}</div></div>`;
  }

  function fassungenHtml(m) {
    const f = fassungen.get(m.name);
    if (!f) return T('<div class="explain">Fassungen werden geladen …</div>');
    if (f.fehler) return T`<div class="error">${esc(f.fehler)}</div>`;
    const passend = f.filter((v) => !wahl.wo || v.cloud === (wahl.wo === "cloud"));
    return (keinChat(m) ? T('<div class="explain">Kein Modell zum Chatten oder Programmieren. AI Code Assistant kann es nur herunterladen.</div>') : "")
      + (alle ? passend : passend.slice(0, ERST)).map((v) => fassungHtml(m, v)).join("")
      + (alle || passend.length <= ERST ? "" : T`<button class="link-btn" data-ms-alle="1">Alle ${passend.length} Fassungen zeigen</button>`);
  }

  function modellHtml(m, i) {
    const auf = offen === m.name;
    const da = S.models.some((x) => x.name.startsWith(m.name + ":"));
    const zahlen = [m.downloads != null && T`${kurz(m.downloads)} Downloads`, m.kontext && T`${esc(m.kontext)} Kontext`,
      m.verbrauch && T`Cloud-Verbrauch ${VERBRAUCH[m.verbrauch]}`, m.stand && T`Stand ${datum(m.stand)}`].filter(Boolean).join(" · ");
    return T`<div class="ms-modell${auf ? " auf" : ""}"><div class="ms-kopf">
        <div class="mg-info"><div class="mg-title">${esc(m.name)}${da ? T(' <span class="tag good">installiert ✓</span>') : ""}
            ${m.faehigkeiten.map((f) => `<span class="tag">${esc(NAMEN[f] || f)}</span>`).join("")}${m.cloud ? '<span class="tag accent">☁ Cloud</span>' : ""}</div>
          <div class="mg-sub ms-text" lang="en">${esc(m.text)}</div>
          <div class="mg-sub">${zahlen}${m.groessen.map((g) => ` <span class="tag">${esc(g)}</span>`).join("")}</div></div>
        <div class="mg-actions"><button class="btn ghost ms-link" data-ms-url="${esc(seiteUrl(m.name))}" title="Auf ollama.com ansehen" aria-label="${esc(m.name)} auf ollama.com ansehen">${ic("external")}</button>
          <button class="btn" data-ms-auf="${i}" aria-expanded="${auf}" aria-label="${esc(m.name)}: Fassungen">${auf ? T("Schließen") : T("Auswählen")}</button></div></div>
      ${auf ? `<div class="ms-fassungen">${fassungenHtml(m)}</div>` : ""}</div>`;
  }

  function listeHtml() {
    const hinweis = fehler ? T`<div class="error">Ollamas Modellliste ist gerade nicht erreichbar: ${esc(fehler)}</div>
      <div class="card-actions"><button class="btn" data-ms-neu="1">Erneut versuchen</button><button class="btn" data-ms-url="https://ollama.com/search">Auf ollama.com öffnen</button></div>` : "";
    if (!liste) return hinweis || T('<div class="explain">Modelle werden geladen …</div>');
    return (liste.map(modellHtml).join("") || T('<div class="explain">Kein Modell passt zu dieser Auswahl.</div>')) + hinweis
      + (weiter && !fehler ? T`<button class="btn ms-mehr" data-ms-mehr="1" ${laedt ? "disabled" : ""}>${laedt ? T("Lädt …") : T("Weitere Modelle anzeigen")}</button>` : "");
  }

  function filterHtml() {
    const cloud = wahl.wo === "cloud";
    return T`<div class="ms-zeile"><div class="seg" role="group" aria-label="Wo das Modell läuft">${WO.map(([w, t, i]) =>
        `<button type="button" class="seg-btn${w === wahl.wo ? " on" : ""}" data-ms-wo="${w}" aria-pressed="${w === wahl.wo}">${i ? ic(i) : ""}${t}</button>`).join("")}</div>
        <label class="ms-feld">Sortieren <select data-ms-o>${SORT.map(option(wahl.o)).join("")}</select></label>
        <label class="ms-feld"${cloud ? T(' title="Cloud-Modelle werden nicht heruntergeladen."') : ""}>Download <select data-ms-s ${cloud ? "disabled" : ""}>${GB.map(option(cloud ? "" : wahl.s)).join("")}</select></label></div>
      <div class="seg" role="group" aria-label="Fähigkeiten">${KANN.map(([w, t]) =>
        `<button type="button" class="seg-btn${wahl.f.has(w) ? " on" : ""}" data-ms-f="${w}" aria-pressed="${wahl.f.has(w)}">${t}</button>`).join("")}</div>
      ${cloud ? T`<div class="explain">Cloud-Modelle laufen auf den Servern von Ollama und brauchen keinen Grafikspeicher. Dafür gehen deine Aufträge und die
        gelesenen Projektdateien an ollama.com. Voraussetzung: in Ollama anmelden (Ollama-Programm oder <code>ollama signin</code>). Ein kostenloses Konto hat Nutzungsgrenzen.</div>` : ""}`;
  }

  const html = () => T`<div class="ms"><input type="search" class="ms-suche" aria-label="Modelle suchen" placeholder="Modelle suchen" value="${esc(wahl.q)}" autocomplete="off" spellcheck="false">
      <div class="ms-filter">${filterHtml()}</div><div class="ms-liste">${listeHtml()}</div>
      <div class="explain">Liste, Reihenfolge und Beschreibungen kommen von ollama.com.</div></div>`;

  // Nach jedem Klick wird neu gezeichnet; der Knopf soll für die Tastatur trotzdem der aktive bleiben
  function ersetzen(box, neu) {
    const a = box.contains(document.activeElement) ? [...document.activeElement.attributes].find((x) => x.name.startsWith("data-ms-")) : null;
    box.innerHTML = neu;
    const ziel = a && [...box.querySelectorAll(`[${a.name}]`)].find((e) => e.getAttribute(a.name) === a.value);
    if (ziel) ziel.focus({ preventScroll: true });
  }

  function zeichnen() {
    document.querySelectorAll(".ms").forEach((w) => {
      ersetzen(w.querySelector(".ms-filter"), filterHtml());
      ersetzen(w.querySelector(".ms-liste"), listeHtml());
      w.querySelector(".ms-liste").setAttribute("aria-busy", laedt);
    });
  }

  function klick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    const d = b.dataset;
    if ("msWo" in d) { if (wahl.wo !== d.msWo) { wahl.wo = d.msWo; laden(); } }
    else if (d.msF) { if (!wahl.f.delete(d.msF)) wahl.f.add(d.msF); laden(); }
    else if (d.msAuf) aufklappen(liste[+d.msAuf].name);
    else if (d.msAlle) { alle = true; zeichnen(); }
    else if (d.msMehr) laden(true);
    else if (d.msNeu) laden(!!liste);
    else if (d.msUrl) openUrl(d.msUrl);
    else if (d.msUse) switchModel(d.msUse);
    else if (d.msPull) startPull(d.msPull);
    else if (d.msPulluse) startPull(d.msPulluse, true);
  }

  // wurzel: der Bereich, in den html() gerade eingesetzt wurde
  function binden(wurzel) {
    const w = wurzel.querySelector(".ms");
    if (!w) return;
    w.onclick = klick;
    w.onchange = (e) => {
      if ("msO" in e.target.dataset) { wahl.o = e.target.value; laden(); }
      if ("msS" in e.target.dataset) { wahl.s = e.target.value; laden(); }
    };
    w.querySelector(".ms-suche").oninput = (e) => {
      const q = e.target.value;
      document.querySelectorAll(".ms-suche").forEach((x) => { if (x !== e.target) x.value = q; });
      clearTimeout(tippt);
      tippt = setTimeout(() => { if (q.trim() !== wahl.q) { wahl.q = q.trim(); laden(); } }, 350);
    };
    if (!liste && !laedt && !fehler) laden();
  }

  return { html, binden };
})();
