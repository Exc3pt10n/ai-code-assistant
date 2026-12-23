"use strict";
// Notizen zum Projekt: Hinweis im Chat, wenn sich das Modell etwas gemerkt hat, und der Dialog zum Ansehen und Ändern.
// Nutzt $, api, el, esc, ic, toast … aus app.js erst zur Laufzeit.

const notizSchalter = (st) => `<label class="set-toggle"><input type="checkbox" id="sNotizen" ${st.notizen !== false ? "checked" : ""}>
  <span><b>Notizen zum Projekt</b><small>Das Modell merkt sich je Projekt kurze Erkenntnisse, zum Beispiel welcher Testbefehl funktioniert, und kennt sie im nächsten Chat. Du siehst jede neue Notiz im Chat und findest alle unter „Projekt“ in der Umgebung. Ausgeschaltet wird nichts gespeichert und nichts mitgegeben; vorhandene Notizen bleiben liegen.</small></span></label>`;

const notizDatum = (d) => (/^\d{4}-\d\d-\d\d$/.test(d) ? d.split("-").reverse().join(".") : "ohne Datum");

function notizZeigen(ev) {
  const t = turnCtx(ev.turn), n = ev.notiz, alt = ev.vorher, c = el("div", "rule-sug");
  const kopf = n.wartet ? "Das Modell möchte sich etwas merken. Übernehmen?"
    : { neu: "Gemerkt für dieses Projekt", geaendert: "Notiz berichtigt", geloescht: "Notiz gelöscht" }[ev.was];
  const knopf = (act, text) => `<button class="btn small${act === "ja" ? "" : " ghost"}" data-act="${act}">${text}</button>`;
  c.innerHTML = `<div class="rs-head">${ic("info")} <span>${kopf}</span></div>
    <div class="rs-row"><span class="rs-text">„${esc(n.text)}“${ev.was === "geaendert" && alt ? `<div class="set-help">Bisher: „${esc(alt.text)}“</div>` : ""}
      ${n.wartet ? `<div class="set-help">${esc(n.wartet)} Das Modell benutzt die Notiz erst, wenn du zustimmst.</div>` : ""}</span>
      ${n.wartet ? knopf("ja", "Übernehmen") + knopf("weg", "Verwerfen") : ev.was === "neu" ? knopf("weg", "Löschen") : knopf("zurueck", "Rückgängig")}
      ${knopf("alle", "Alle Notizen")}</div>`;
  const fertig = (path, body, text) => api("/api/notizen/" + path, body).then(() => {
    c.querySelector(".rs-row").innerHTML = `<span class="rs-text">${ic("check")} ${text}</span>`;
    refresh();
  }).catch((e) => toast(e.message));
  const tun = {
    ja: () => fertig("annehmen", { id: n.id }, "Übernommen – gilt ab dem nächsten Chat."),
    weg: () => fertig("loeschen", { id: n.id }, n.wartet ? "Verworfen." : "Notiz gelöscht."),
    zurueck: () => fertig("zurueck", { vorher: alt, jetzt: ev.was === "geaendert" ? n.text : "" }, "Rückgängig gemacht."),
    alle: openNotizen,
  };
  c.querySelectorAll("[data-act]").forEach((b) => (b.onclick = tun[b.dataset.act]));
  workClose(t);
  t.el.appendChild(c);
}

async function openNotizen(daten) {
  let d = daten && daten.notizen ? daten : null;
  try { d = d || await api("/api/notizen", {}); } catch (e) { return toast(e.message); }
  const an = S.settings.notizen !== false;
  const zeile = (n) => `<div class="mcp-card" data-notiz="${n.id}">
      <div class="nz-row"><textarea class="set-input" rows="2" maxlength="${d.max_text}" aria-label="Notiz ${n.id}">${esc(n.text)}</textarea></div>
      <div class="mcp-head"><span class="set-help">${notizDatum(n.datum)} · ${n.von === "nutzer" ? "von dir" : "vom Modell"}</span>
        ${n.wartet ? `<span class="mcp-state"><span class="warn">wartet auf deine Zustimmung</span></span>` : ""}
        <span class="mcp-acts">${n.wartet ? `<button class="btn small primary" data-nz="annehmen">Übernehmen</button>` : ""}<button class="btn small" data-nz="speichern" disabled>Speichern</button><button class="btn small danger" data-nz="loeschen">${n.wartet ? "Verwerfen" : "Löschen"}</button></span></div>
      ${n.wartet ? `<div class="set-help">${esc(n.wartet)}${n.ersetzt ? ` Ersetzt Notiz ${n.ersetzt}.` : ""}</div>` : ""}</div>`;
  openModal(`<h2>Notizen zum Projekt</h2>
    <div class="set-help" style="margin-bottom:8px">Kurze Erkenntnisse zu <b>${esc(S.project ? S.project.name : "")}</b>, die das Modell im nächsten Chat wieder kennt.
      Änderungen gelten ab dem nächsten Chat. Bitte keine Zugangsdaten eintragen. Feste Vorgaben gehören in die Projektregeln.</div>
    ${an ? "" : `<div class="mcp-err">Notizen sind ausgeschaltet (Einstellungen › Allgemein). Das Modell sieht sie nicht.</div>`}
    <div id="nzList">${d.notizen.map(zeile).join("") || `<div class="set-help">Noch keine Notizen.</div>`}</div>
    <div class="set-label">Neue Notiz</div>
    <div class="nz-row"><textarea id="nzNeu" class="set-input" rows="2" maxlength="${d.max_text}" placeholder="z. B. Tests laufen mit npm run test:js" aria-label="Neue Notiz"></textarea></div>
    <div class="set-help">${d.notizen.length} von ${d.max} Notizen, je höchstens ${d.max_text} Zeichen. Gespeichert auf diesem Rechner, nicht im Projekt.</div>
    <div class="modal-actions">${d.notizen.length ? `<button class="btn danger" id="nzLeeren">Alle löschen</button>` : ""}<button class="btn" id="nzAdd">Hinzufügen</button><button class="btn primary" id="nzClose">Schließen</button></div>`);
  $("modalCard").classList.add("wide");
  const senden = (was, body) => api("/api/notizen/" + was, body).then((r) => { openNotizen(r); refresh(); }).catch((e) => toast(e.message, 6000));
  $("nzClose").onclick = closeModal;
  $("nzAdd").onclick = () => senden("speichern", { text: $("nzNeu").value });
  if ($("nzLeeren")) $("nzLeeren").onclick = () => { if (confirm("Alle Notizen zu diesem Projekt löschen?")) senden("leeren", {}); };
  $("nzList").querySelectorAll("[data-notiz]").forEach((c) => {
    const id = +c.dataset.notiz, ta = c.querySelector("textarea"), alt = ta.value, sp = c.querySelector('[data-nz="speichern"]');
    ta.oninput = () => { sp.disabled = ta.value.trim() === alt || !ta.value.trim(); };
    c.querySelectorAll("[data-nz]").forEach((b) => (b.onclick = () => senden(b.dataset.nz, { id, text: ta.value })));
  });
}
