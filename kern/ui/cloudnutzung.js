"use strict";
// Nutzung der Ollama-Cloud: im Modell-Menü und unter „Modelle verwalten“, nur solange ein Cloud-Modell aktiv ist.
// Abgefragt wird erst beim Öffnen; der Server fragt Ollama höchstens einmal je Minute.
const cloudNutzung = (() => {
  const SEITE = "https://ollama.com/settings";
  const NAME = { sitzung: T("Sitzung"), woche: T("Woche"), guthaben: T("Guthaben") };
  let stand = null;                      // letzte Antwort, bleibt beim erneuten Abfragen stehen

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
    return stand.werte.map(zeile).join("")
      + (stand.gekauft_usd > 0 ? T`<div class="explain">Dazu gekauftes Guthaben: ${usd(stand.gekauft_usd)}</div>` : "");
  }

  function zeigen() {
    if ($("cnBox")) $("cnBox").innerHTML = inhalt();
    if ($("cnKurz")) $("cnKurz").textContent = stand && stand.ok
      ? stand.werte.map((w) => `${NAME[w.art]} ${prozent(w)}`).join(" · ") : "";
  }

  async function laden() {
    zeigen();
    try { stand = await api("/api/cloud_usage"); } catch (e) { stand = { ok: false, error: e.message }; }
    zeigen();
  }

  return {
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
