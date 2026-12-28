// Andere Unterhaltungen lesen, während ein Auftrag läuft. Der Server arbeitet weiter in seiner Unterhaltung (S.aktiv),
// dieses Fenster zeigt eine gespeicherte (S.session_id). Neue Aufträge kommen dort in die Warteschlange.
let sicht = "";                  // Kennung der gelesenen Unterhaltung, leer: die offene
let lesen = false;               // bestätigt der Server mit dem ersten Ereignis
let laufendWartet = false;       // der laufende Auftrag braucht eine Antwort
const lesenHinweise = [];        // nicht mehr angekommene Hinweise gehören ins Eingabefeld der laufenden Unterhaltung

// Antwort von /api/state auf die gelesene Unterhaltung umstellen
function lesenStand(st) {
  st.aktiv = st.session_id;
  laufendWartet = !!st.wartet;
  if (!sicht) return st;
  if (!st.sicht) {                                 // gelöscht, oder die Warteschlange arbeitet jetzt genau hier
    setTimeout(lesenEnde);
    return st;
  }
  if (st.sicht.id !== sicht) return st;            // Antwort auf eine ältere Abfrage
  st.session_id = sicht;
  st.settings.work_mode = st.sicht.work_mode;
  if (st.sicht.project) st.project = st.sicht.project;
  st.nachrichten = [];
  st.session_stats = null;
  if (!st.belegt) lesenUebernehmen();
  return st;
}

async function lesenBeginnen(id) {
  sicht = id;
  closeModal();
  if (eng(800)) setSidebar(false);
  await refresh();
  if (sicht === id) resetChat();
}

// Zurück zu der Unterhaltung, die beim Server offen ist
async function lesenEnde(stelle = null) {
  if (!sicht) return;
  sicht = ""; lesen = false;
  setBusy(false);                                  // der Verlauf sagt gleich, ob noch gearbeitet wird
  resetChat();
  renderLesen();
  await refresh();
  for (const t of lesenHinweise.splice(0)) steerBack(t);
  if (stelle != null) setTimeout(() => { stayAtEnd = false; $("chat").scrollTop = stelle; }, 250);
}

// Nichts läuft mehr: die gelesene Unterhaltung richtig öffnen, dann geht dort wieder alles
let lesenTimer = 0;
function lesenUebernehmen() {
  clearTimeout(lesenTimer);
  lesenTimer = setTimeout(async () => {
    const id = sicht;
    if (!id) return;
    try {
      if ((await api("/api/state")).belegt) return refresh();       // der nächste wartende Auftrag hat begonnen
      if (sicht !== id) return;
      await api("/api/session/open", { id });
    } catch (e) { toast(e.message, 6000); }
    if (sicht === id) lesenEnde(restBelow() < 180 ? null : $("chat").scrollTop);
  }, 1200);
}

function lesenEreignis(ev) {
  if (ev.type === "sicht") {
    lesen = ev.lesen;
    if (!lesen && sicht) { sicht = ""; refresh(); }
    if (lesen) { ctxLive = null; envReset(); renderCtxHint(); setBusy(true, true); }
  } else if (ev.type === "abgeloest") {            // die Warteschlange arbeitet in einer anderen Unterhaltung weiter
    if (lesen && ev.neu === sicht) return lesenEnde();
    if (!lesen) { sicht = ev.alt; lesen = true; setBusy(true, true); }
    refresh();
  } else {                                         // „laufend“: Zeichen vom laufenden Auftrag
    if (ev.art === "steer_lost") lesenHinweise.push(ev.text);
    refresh();
  }
  renderLesen();
}

let lesenBild = "";
function renderLesen() {
  const box = $("leseBar"), x = lesen && S && (S.sessions || []).find((s) => s.id === S.aktiv);
  frageZustand();
  $("accessBtn").disabled = lesen;
  box.hidden = !lesen;
  const bild = lesen ? `${laufendWartet}|${x ? x.title : ""}` : "";
  if (bild === lesenBild) return;                  // sonst verlöre der Knopf bei jeder Abfrage den Fokus
  lesenBild = bild;
  box.classList.toggle("weg-bar", laufendWartet);
  const titel = x ? esc(x.title) : T("Neuer Chat");
  box.innerHTML = !lesen ? "" : `${ic(laufendWartet ? "alert" : "chat")}<span>${laufendWartet ? T`„${titel}“ wartet auf deine Antwort.`
    : T`In „${titel}“ läuft gerade ein Auftrag. Hier kannst du lesen, neue Aufträge kommen in die Warteschlange.`}</span>
    <button type="button" class="btn small${laufendWartet ? " primary" : ""}" id="lesenZurueck">${T("Zur laufenden Unterhaltung")}</button>`;
  if (lesen) $("lesenZurueck").onclick = () => lesenEnde().then(() => $("input").focus());
}
