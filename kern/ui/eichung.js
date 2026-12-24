"use strict";
// Projekt-Eichung: Aufgaben aus der Git-Historie suchen und bestätigen, Empfehlung und Projektprofil (kern/eichung.py).
// Gemessen wird im Modellvergleich (app.js) mit dem Umfang „Mein Projekt“.

let calOpen = null;                 // aufgeklappte Aufgabe
let calDraft = {};                  // angefangene Änderungen am Auftragstext, überstehen das Neuzeichnen
let calHintKey = "";

const cal = () => (S && S.eichung) || { aufgaben: [] };
const ownCode = (suite) => suite === "projekt" || suite === "eigene";
const calBlocked = () => cmpSuite === "projekt" && (!!cal().laeuft || !cal().aufgaben.some((t) => t.bestaetigt));

function calProgressText(l) {
  return T`${l.geprueft} von ${l.von || "?"} Commits geprüft, ${l.gefunden} ${l.gefunden === 1 ? T("Aufgabe") : T("Aufgaben")} gefunden`;
}

function calHtml() {
  const c = cal(), n = c.aufgaben.length, ok = c.aufgaben.filter((t) => t.bestaetigt).length;
  if (!S.project || S.project.free) return T`<p class="explain cmp-warn">${ic("info")} Öffne zuerst ein Projekt mit Git-Historie.</p>`;
  if (!c.moeglich) return T`<p class="explain cmp-warn">${ic("info")} Dieses Projekt hat kein eigenes Git-Verzeichnis. Ohne Historie gibt es nichts zu messen.</p>`;
  if (c.laeuft) return T`<div class="cal-box"><b id="calStand">${calProgressText(c.laeuft)}</b>
      <p class="explain" id="calTitel">${esc(c.laeuft.titel || "")}</p>
      <p class="explain">Das kann bis zu 40 Minuten dauern. Du kannst dieses Fenster schließen.</p>
      <button class="btn small" id="calStop">Suche beenden</button></div>`;
  const err = c.fehler ? `<p class="explain warn">${esc(c.fehler)}</p>` : "";
  if (!n) return T`<div class="cal-box">${err}<p class="explain">AI Code Assistant sucht in deinen Commits nach Änderungen mit Tests und macht daraus Aufgaben.
      Dafür führt es die Tests früherer Stände in einer Kopie aus. Dein Projektordner bleibt unverändert, und alles bleibt auf diesem PC${isCloudModel(S.settings.model) ? T(" (nur die Aufträge formuliert dein eingestelltes Cloud-Modell)") : ""}.</p>
      <button class="btn small primary" id="calFind">Aufgaben suchen</button></div>`;
  return T`<div class="cal-box">${err}
    <p class="explain">${ok} von ${n} Aufgaben bestätigt. Lies jeden Auftrag kurz: Steht alles drin, was die Tests verlangen, und verrät er nicht die Lösung?</p>
    <div class="cal-list">${c.aufgaben.map((t) => T`<div class="cal-task"><div class="cal-head">
        <label class="check"><input type="checkbox" data-calok="${esc(t.nr)}" ${t.bestaetigt ? "checked" : ""}> ${esc(t.titel)}</label>
        <small>${esc(t.sprache)}</small><button class="btn small ghost" data-calopen="${esc(t.nr)}">${calOpen === t.nr ? T("Zuklappen") : T("Auftrag lesen")}</button></div>
      ${calOpen === t.nr ? T`<textarea class="cal-text" data-caltext="${esc(t.nr)}" rows="9" spellcheck="false">${esc(calDraft[t.nr] ?? t.auftrag)}</textarea>
        ${t.quelle === "commit" ? T('<p class="explain">Dieser Text stammt direkt aus dem Commit und ist oft zu knapp. Ergänze ihn bei Bedarf.</p>') : ""}
        <button class="btn small" data-calsave="${esc(t.nr)}">Speichern und bestätigen</button>` : ""}</div>`).join("")}</div>
    ${n < 5 ? T`<p class="explain cmp-warn">${ic("info")} Für eine Empfehlung braucht es mindestens 5 Aufgaben. Messen kannst du trotzdem.</p>` : ""}
    ${c.fertig ? T`<p class="explain">${ic("info")} Von der letzten, abgebrochenen Messung sind ${c.fertig} Läufe fertig. Mit denselben Modellen geht es dort weiter.</p>` : ""}
    <div class="cal-actions">${ok < n ? T`<button class="btn small" id="calAll">Alle bestätigen</button>` : ""}
      <button class="btn small ghost" id="calFind">Neu suchen</button><button class="btn small ghost danger" id="calDrop">Aufgaben löschen</button></div>
    ${calResultHtml(c)}</div>`;
}

function calResultHtml(c) {
  const a = c.auswertung;
  if (!a) return "";
  const p = c.profil, aktiv = p && p.modell === a.modell;
  return T`<div class="cal-result"><b>Empfehlung für dieses Projekt</b><p>${esc(a.text)}</p>
    <div class="cal-actions">${a.modell ? (aktiv ? T`<span class="muted">${ic("check")} Als Projektprofil gespeichert</span>`
      : T`<button class="btn small primary" id="calUse">Für dieses Projekt einstellen</button>`) : ""}
      <button class="btn small ghost" id="calShare">Ergebnis teilen …</button></div>
    <div id="calShareBox" hidden><p class="explain">Der Text enthält weder Code noch Namen, Pfade oder Aufträge aus deinem Projekt.</p>
      <textarea class="cal-text" rows="9" readonly>${esc(a.teilen)}</textarea><button class="btn small" id="calCopy">Kopieren</button></div></div>`;
}

function bindCal() {
  const call = async (path, body) => {
    try { await api("/api/eichung/" + path, body || {}); await refresh(); rerenderCompare(); return true; }
    catch (e) { toast(e.message, 7000); return false; }
  };
  const on = (id, fn) => { const b = $(id); if (b) b.onclick = fn; };
  const each = (sel, fn) => document.querySelectorAll(`#cmpBox [${sel}]`).forEach((x) => fn(x, x.getAttribute(sel)));
  on("calFind", () => {
    if (cal().aufgaben.length && !confirm(T("Neu suchen? Die bisherigen Aufgaben, deine Änderungen daran und das Ergebnis werden dabei ersetzt."))) return;
    calDraft = {}; calOpen = null; call("suchen");
  });
  on("calStop", (e) => { e.target.disabled = true; e.target.textContent = T("Wird beendet …"); call("stop"); });
  on("calDrop", () => { if (confirm(T("Alle Aufgaben aus diesem Projekt und ihr Ergebnis löschen? Dein Projekt bleibt unverändert."))) { calDraft = {}; call("loeschen"); } });
  on("calAll", async () => {
    for (const t of cal().aufgaben.filter((x) => !x.bestaetigt)) {
      try { await api("/api/eichung/aufgabe", { nr: t.nr, bestaetigt: true }); } catch (e) { toast(e.message, 7000); break; }
    }
    await refresh(); rerenderCompare();
  });
  each("data-calok", (x, nr) => (x.onchange = () => call("aufgabe", { nr, bestaetigt: x.checked })));
  each("data-calopen", (x, nr) => (x.onclick = () => { calOpen = calOpen === nr ? null : nr; rerenderCompare(); }));
  each("data-caltext", (x, nr) => (x.oninput = () => { calDraft[nr] = x.value; }));
  each("data-calsave", (x, nr) => (x.onclick = async () => {
    const box = document.querySelector(`#cmpBox [data-caltext="${nr}"]`);
    if (await call("aufgabe", { nr, auftrag: box.value, bestaetigt: true })) { delete calDraft[nr]; calOpen = null; rerenderCompare(); }
  }));
  on("calUse", async () => { if (await call("uebernehmen")) toast(T("Eingestellt. Beim Öffnen dieses Projekts wird das Modell künftig vorgeschlagen.")); });
  on("calShare", () => { $("calShareBox").hidden = !$("calShareBox").hidden; });
  on("calCopy", (e) => copyText(cal().auswertung.teilen, e.target));
}

async function onCalEvent(ev) {
  if (ev.stand) {                                 // Fortschritt: nur die zwei Zeilen, nicht das ganze Fenster
    if (S && S.eichung) S.eichung.laeuft = ev.stand;
    if ($("calStand")) { $("calStand").textContent = calProgressText(ev.stand); $("calTitel").textContent = ev.stand.titel || ""; }
    else if (cmpSuite === "projekt") rerenderCompare();
    return;
  }
  await refresh();
  rerenderCompare();
}

// Hinweis im Projekt, wenn ein anderes Modell eingestellt ist als im Projektprofil
function renderCalHint() {
  const box = $("calHint"), a = view === "chat" && S && S.project && !busy && cal().angebot;
  if (!a) { box.hidden = true; calHintKey = ""; return; }
  const key = `${S.project.path}|${a.modell}|${S.settings.model}`;
  if (key === calHintKey) return;
  calHintKey = key;
  box.innerHTML = T`<div class="bh-icon">${ic("chart")}</div><div class="bh-body">
      <div class="bh-text"><b>${esc(a.modell)}</b> schnitt bei der Eichung dieses Projekts am besten ab (${a.geloest} von ${a.laeufe} gelöst). Eingestellt ist ${esc(S.settings.model || "–")}.</div>
      <div class="bh-actions"><button class="btn small primary" id="calHintUse">Umstellen</button>
        <button class="btn small ghost" id="calHintNo">Nicht mehr fragen</button></div></div>`;
  box.hidden = false;
  const go = (path) => async () => { try { await api("/api/eichung/" + path, {}); await refresh(); } catch (e) { toast(e.message, 7000); } };
  $("calHintUse").onclick = go("anwenden");
  $("calHintNo").onclick = go("still");
}
