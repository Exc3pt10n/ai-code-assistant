"use strict";
// Nutzung der Ollama-Cloud: unter dem Eingabefeld, im Modell-Menü und unter „Modelle verwalten“, nur solange ein
// Cloud-Modell aktiv ist. Der Server fragt Ollama höchstens einmal je Minute, egal wie oft die Seite nachfragt.
const cloudNutzung = (() => {
  const SEITE = "https://ollama.com/settings";
  const NAME = { sitzung: T("Sitzung"), woche: T("Woche"), guthaben: T("Guthaben") };
  const TAKT = 65000;                    // etwas mehr als die Pause des Servers, damit jede Abfrage neue Werte bringt
  let stand = null;                      // letzte Antwort, bleibt beim erneuten Abfragen stehen
  let zuletzt = 0, spaeter = 0;

  const aktiv = () => S.backend.name === "ollama" && isCloudModel(S.settings.model);
  const prozent = (w) => `${Math.round(w.verbraucht)} %`;
  const usd = (x) => Number(x).toLocaleString(LOCALE, { style: "currency", currency: "USD" });

  function wann(w) {
    const d = new Date(w.bis);
    if (!w.bis || isNaN(d)) return "";
    if (w.art === "guthaben") return T`erneuert sich am ${d.toLocaleDateString(LOCALE, { day: "2-digit", month: "2-digit", year: "numeric" })}`;
    const heute = d.toDateString() === new Date().toDateString();
    return T`beginnt neu: ${d.toLocaleString(LOCALE, { ...(heute ? {} : { weekday: "short", day: "2-digit", month: "2-digit" }), hour: "2-digit", minute: "2-digit" })}`;
  }

  function zeile(w) {
    const rest = w.art === "guthaben" ? T`noch ${usd(w.rest_usd)} von ${usd(w.gesamt_usd)}` : "";
    return `<div class="cn-row${w.verbraucht >= 80 ? " warn" : ""}"><span>${NAME[w.art]}</span>
      <div class="progress"><div style="width:${+w.verbraucht}%"></div></div>
      <b>${T`${prozent(w)} verbraucht`}</b><small>${esc([rest, wann(w)].filter(Boolean).join(" · "))}</small></div>`;
  }

  function inhalt() {
    if (!stand) return T('<div class="explain">Nutzung wird abgefragt …</div>');
    if (!stand.ok) return `<div class="explain">${esc(stand.error)}</div>`;
    // Tarif ohne enthaltenes Guthaben: nur das gekaufte zählt, ein Balken hätte keinen Bezug
    if (!stand.werte.length) return T`<div class="cn-row${stand.gekauft_usd < 1 ? " warn" : ""}"><span>Guthaben</span><b class="cn-wert">${usd(stand.gekauft_usd)}</b></div>`;
    return stand.werte.map(zeile).join("")
      + (stand.gekauft_usd > 0 ? T`<div class="explain">Dazu gekauftes Guthaben: ${usd(stand.gekauft_usd)}</div>` : "");
  }

  // Kurze Angabe: bei Tarifen mit Guthaben zählt, was insgesamt noch da ist
  function kurz() {
    if (!stand || !stand.ok) return null;
    const grenzen = stand.werte.filter((w) => w.art !== "guthaben");
    if (grenzen.length) return { text: grenzen.map((w) => `${NAME[w.art]} ${prozent(w)}`).join(" · "),
      tip: grenzen.map((w) => `${NAME[w.art]}: ${T`${prozent(w)} verbraucht`}${wann(w) ? ` (${wann(w)})` : ""}`).join("\n"), warn: grenzen.some((w) => w.verbraucht >= 80) };
    const rest = stand.werte.reduce((a, w) => a + w.rest_usd, stand.gekauft_usd);
    return { text: `${NAME.guthaben} ${usd(rest)}`, tip: T`So viel Guthaben hast du noch: ${usd(rest)}`, warn: rest < 1 };
  }

  function zeigen() {
    const k = aktiv() ? kurz() : null, h = $("cloudHint");
    h.hidden = !k;
    if (k) {
      h.textContent = `☁ ${k.text}`;
      h.title = T("Nutzung der Ollama-Cloud") + `\n${k.tip}\n` + T("Klicken für Einzelheiten");
      h.className = "cloud-hint" + (k.warn ? " warn" : "");
    }
    if ($("cnBox")) $("cnBox").innerHTML = inhalt();
    if ($("cnKurz")) $("cnKurz").textContent = k ? k.text : "";
  }

  async function laden() {
    zuletzt = Date.now();
    zeigen();
    try { stand = await api("/api/cloud_usage"); } catch (e) { stand = { ok: false, error: e.message }; }
    zeigen();
  }

  return {
    // Bei jeder Auffrischung der Seite und nach jedem Schritt des Modells: anzeigen, höchstens einmal je Minute neu holen
    takt() {
      if (aktiv() && Date.now() - zuletzt > TAKT) laden();
      else zeigen();
    },
    // Ein Auftrag ist fertig: gleich nachfragen und noch einmal, wenn der Server wieder fragen darf. Ollama zählt
    // außerdem manchmal erst kurz danach.
    nachAuftrag() {
      if (!S || !aktiv()) return;
      laden();
      clearTimeout(spaeter);
      spaeter = setTimeout(() => { if (aktiv()) laden(); }, TAKT);
    },
    // Abschnitt im Fenster „Modelle verwalten“
    html: () => (aktiv() ? T`<div class="cn"><div class="cn-head"><span>Nutzung der Ollama-Cloud</span>
      <button class="btn" id="cnSeite">Auf ollama.com öffnen</button></div><div id="cnBox"></div></div>` : ""),
    // Zeile im Modell-Menü; ein Klick öffnet die Nutzungsseite von Ollama
    menu: () => (aktiv() ? T`<button class="mm-item" id="cnMenu" title="Nutzungsseite von Ollama im Browser öffnen"><span class="mm-check">☁</span><span>Cloud-Nutzung</span><small id="cnKurz"></small></button>` : ""),
    binden() {
      if (!aktiv()) return;
      if ($("cnSeite")) $("cnSeite").onclick = () => openUrl(SEITE);
      if ($("cnMenu")) $("cnMenu").onclick = () => { closePops(); openUrl(SEITE); };
      laden();
    },
  };
})();
