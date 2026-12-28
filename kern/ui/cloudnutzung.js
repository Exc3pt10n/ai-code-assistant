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

  // ---- Was diese Unterhaltung gekostet hat (kern/kosten.py rechnet, hier wird nur angezeigt)
  // Tarife mit Sitzungs- und Wochengrenzen rechnen nicht in Dollar ab, dort wäre ein Betrag irreführend
  const inDollar = () => !(stand && stand.ok && stand.werte.some((w) => w.art !== "guthaben"));
  const betrag = (x) => (x > 0 && x < 0.01 ? T`weniger als ${usd(0.01)}` : T`etwa ${usd(x)}`);

  // null: Es gibt keinen Betrag zu nennen, das heißt nicht, dass nichts angefallen ist
  function chatBetrag(k) {
    if (!k || !k.cloud_rufe || k.ohne_preis >= k.cloud_rufe || !inDollar()) return null;
    return betrag(k.kosten_usd);
  }

  function chatHinweise(k) {
    const h = [];
    if (inDollar()) {
      if (k.ohne_preis >= k.cloud_rufe) h.push(T("Für dieses Modell ist kein Preis bekannt."));
      else {
        h.push(T`Geschätzt aus den Token und Ollamas Preisliste vom ${new Date(S.preise_stand).toLocaleDateString(LOCALE, { timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric" })}.`);
        if (k.ohne_preis) h.push(T`Ohne bekannten Preis und deshalb nicht in der Summe: ${anfragen(k.ohne_preis)}.`);
        if (k.ohne_cache) h.push(T("Dein Ollama meldet nicht, was es sich gemerkt hat. Der echte Betrag ist deshalb meist niedriger."));
      }
    }
    if (k.kosten_teil) h.push(T("Was vor Version 0.30.97 angefallen ist, wurde nicht mitgezählt."));
    return h;
  }

  const anfragen = (n) => (n === 1 ? T("1 Anfrage") : T`${fmtNum(n)} Anfragen`);
  const chatToken = (k) => T`${anfragen(k.cloud_rufe)} · ${fmtNum(k.cloud_ein)} Token gelesen, davon ${fmtNum(k.cloud_cache)} aus dem Zwischenspeicher · ${fmtNum(k.cloud_aus)} geschrieben`;

  // Zeile „Dieser Chat“ im Fenster „Modelle verwalten“
  function chatZeile() {
    const k = S.session_stats;
    if (!k) return "";
    if (!k.cloud_rufe) return k.kosten_teil ? T('<div class="cn-row"><span>Dieser Chat</span><b class="cn-wert">noch nicht erfasst</b></div>') : "";
    return T`<div class="cn-row"><span>Dieser Chat</span><b class="cn-wert">${chatBetrag(k) || T("ohne Betrag")}</b>
      <small>${chatToken(k)}</small><small>${chatHinweise(k).join(" ")}</small></div>`;
  }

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
    const k = aktiv() ? kurz() : null, h = $("cloudHint"), ss = S.session_stats;
    const chat = aktiv() ? chatBetrag(ss) : null;
    h.hidden = !k && !chat;
    if (!h.hidden) {
      h.textContent = "☁ " + [k && k.text, chat && T`Chat ${chat}`].filter(Boolean).join(" · ");
      h.title = [T("Nutzung der Ollama-Cloud"), k && k.tip, chat && T`Dieser Chat hat bisher ${chat} gekostet.`, ...(chat ? chatHinweise(ss) : []),
        T("Klicken für Einzelheiten")].filter(Boolean).join("\n");
      h.className = "cloud-hint" + (k && k.warn ? " warn" : "");
    }
    if ($("cnBox")) $("cnBox").innerHTML = inhalt() + chatZeile();
    if ($("cnKurz")) $("cnKurz").textContent = k ? k.text : "";
  }

  async function laden() {
    zuletzt = Date.now();
    zeigen();
    try { stand = await api("/api/cloud_usage"); } catch (e) { stand = { ok: false, error: e.message }; }
    zeigen();
  }

  return {
    // Neuer Stand vom Server, nach jeder Anfrage an ein Cloud-Modell
    kosten(ev) {
      if (!S || !S.session_stats) return;
      const { type, ...werte } = ev;
      Object.assign(S.session_stats, werte);
      zeigen();
      renderEnv();
    },
    // Bereich „Umgebung“: gilt auch dann noch, wenn inzwischen ein lokales Modell gewählt ist
    umgebung(k) {
      if (!k || !k.cloud_rufe) return "";
      const b = chatBetrag(k), tip = [chatToken(k), ...chatHinweise(k)].join("\n");
      return T`<div class="env-grid" style="margin-top:8px" title="${esc(tip)}"><div class="env-k">Kosten</div><div class="env-v">${b || T("ohne Betrag")}
        <div class="env-help">${anfragen(k.cloud_rufe)} an die Ollama-Cloud</div></div></div>`;
    },
    auftrag: (usdWert) => (usdWert > 0 && inDollar() ? T`Kosten ${betrag(usdWert)}` : ""),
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
