"use strict";
// Eigene Helfer-Rollen in den Einstellungen: Übersicht mit An/Aus und Freigabe, wie bei den Skills.
// Nutzt $, api, esc, toast und skillText aus app.js erst zur Laufzeit.

const rollenTeil = () => T`<h3>Helfer-Rollen</h3>
  <div class="set-help">Für Suchen und Analysen kann das Modell einen Helfer mit eigenem Gedächtnis losschicken. Eine Rolle gibt ihm einen
    festen Auftrag, zum Beispiel „auf Sicherheitslücken prüfen“: eine Markdown-Datei mit <code>name</code>, <code>description</code> und dem Auftrag darunter.
    Das Modell wählt eine passende Rolle selbst, oder du nennst sie im Auftrag. Helfer lesen nur und laufen nacheinander.
    Rollen aus einem Projekt gelten erst, wenn du sie freigegeben hast – nach jeder Änderung erneut.</div>
  <div id="rollenBox"><div class="set-help">Wird geladen …</div></div>`;

async function fillRollen(daten) {
  const box = $("rollenBox");
  let d = daten;
  try { d = d || await api("/api/rollen", {}); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  const card = (s) => {
    const state = !s.frei ? `<span class="warn">${s.geaendert ? T("geändert – neue Freigabe nötig") : T("wartet auf Freigabe")}</span>`
      : !s.an ? T("ausgeschaltet") : s.verdeckt ? T`verdeckt durch ${esc(s.verdeckt)}` : T`<span class="ok">aktiv</span>`;
    return `<div class="mcp-card" data-id="${esc(s.id)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-ro-on ${s.an ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${state}</span>
        <span class="mcp-acts"><button class="btn small" data-ro-show>${s.frei ? T("Ansehen") : T("Ansehen und freigeben")}</button>${s.quelle === "projekt" && s.frei ? T`<button class="btn small" data-ro-untrust>Freigabe zurücknehmen</button>` : ""}</span></div>
      <div class="set-help">${esc(s.beschreibung) || T("Keine Beschreibung")}</div>
      <div class="mcp-cmd"><code>${esc(s.id)}</code></div>
      <div data-ro-view></div></div>`;
  };
  const group = (title, list, none) => `<div class="set-label">${title}</div>${list.map(card).join("") || `<div class="set-help">${none}</div>`}`;
  box.innerHTML = (d.projektordner.length ? group(T("Aus diesem Projekt"), d.rollen.filter((s) => s.quelle === "projekt"),
      T`Keine gefunden. Gesucht wird in ${d.projektordner.map((p) => `<code>${esc(p)}</code>`).join(", ")}.`) : "")
    + group(T("Für alle Projekte"), d.rollen.filter((s) => s.quelle === "eigene"), T("Noch keine."))
    + T`<div class="card-actions"><button class="btn" id="roFolder">Ordner öffnen</button></div>
       <div class="set-help">Je Rolle eine Datei in <code>${esc(d.ordner)}</code></div>`;
  const act = (what, body) => api("/api/rollen/" + what, body).then(fillRollen).catch((e) => { toast(e.message); fillRollen(); });
  $("roFolder").onclick = () => act("folder", {});
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const id = c.dataset.id, s = d.rollen.find((x) => x.id === id), view = c.querySelector("[data-ro-view]");
    c.querySelector("[data-ro-on]").onchange = (e) => act("switch", { id, on: e.target.checked });
    const u = c.querySelector("[data-ro-untrust]"); if (u) u.onclick = () => act("untrust", { id });
    c.querySelector("[data-ro-show]").onclick = async () => {
      if (view.innerHTML) { view.innerHTML = ""; return; }
      try {
        const r = await api("/api/rollen/show", { id });
        view.innerHTML = skillText(r.text, [])
          + (r.angaben.length ? T`<div class="set-help">Hier ohne Wirkung: ${r.angaben.map((a) => `<code>${esc(a)}</code>`).join(", ")}. Der Helfer benutzt das geladene Modell und liest nur.</div>` : "")
          + (s.frei ? "" : T`<div class="set-help">Die Rolle stammt aus dem Projektordner. Der Helfer befolgt diesen Text – nur freigeben, wenn du ihm vertraust.</div>
          <div class="card-actions"><button class="btn primary" data-ro-trust>Freigeben</button></div>`);
        const t = view.querySelector("[data-ro-trust]"); if (t) t.onclick = () => act("trust", { id, digest: r.digest });
      } catch (e) { toast(e.message); }
    };
  });
}
