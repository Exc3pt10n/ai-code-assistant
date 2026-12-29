"use strict";
// Seiten in WordPress, die zum Programm gehören (kern/website.py): Hinweis nach einer neuen Version, Rückfrage vor einer Änderung und
// die Liste in den Einstellungen. Nutzt $, S, api, esc, ic, klar, klarBox, diffHtml, sendText, toast und refresh aus app.js erst zur Laufzeit.

// Leiste über dem Eingabefeld: Das Programm hat eine Version, zu der die Seiten noch nicht abgeglichen sind
function renderWebRow() {
  const row = $("webRow"), w = !busy && S && S.project && !S.project.free ? S.project.website : null;
  row.hidden = !w;
  if (!w) return;
  row.innerHTML = T`${ic("globe")}<div>Version <b>${esc(w.version)}</b> ist da. Passt die Website noch?<small>${w.pages === 1 ? T("1 verknüpfte Seite") : T`${w.pages} verknüpfte Seiten`}${w.before
    ? T`, zuletzt abgeglichen mit ${esc(w.before)}` : T(", noch nie abgeglichen")}. Jede Änderung siehst du vorher.</small></div>
    <button type="button" class="btn primary small" data-web="los">Website anpassen</button>
    <button type="button" class="q-x" data-web="weg" title="Für diese Version nicht mehr anzeigen" aria-label="Für diese Version nicht mehr anzeigen">×</button>`;
  row.querySelector('[data-web="los"]').onclick = (e) => { e.currentTarget.disabled = true; sendText("/website").then((ok) => { if (!ok) renderWebRow(); }); };
  row.querySelector('[data-web="weg"]').onclick = () => api("/api/website/done", {}).then(refresh).catch((er) => toast(er.message));
}

// Rückfrage: Was genau ändert sich auf welcher Seite?
const websiteFrage = (ev) => {
  const live = ev.status === "publish", stand = { future: T("Die Seite ist geplant und wird zum eingestellten Zeitpunkt von selbst öffentlich."),
    private: T("Die Seite ist privat: Nur angemeldete Nutzer mit entsprechenden Rechten sehen sie.") }[ev.status];
  return T`<div class="card-title">${ic("globe")} AI Code Assistant möchte die Webseite „${klar(ev.title)}“ ändern</div>
    <div style="margin-top:6px"><code>${klar(ev.url)}</code></div>
    ${ev.verknuepft ? "" : T`<div class="explain warn">${ic("alert")} Diese Seite ist nicht mit dem Projekt verknüpft.</div>`}
    ${ev.new_title ? T`<div class="explain">Neuer Titel: <b>${klar(ev.new_title)}</b></div>` : ""}
    ${ev.diff ? `<div class="step-detail voll" style="margin-left:0">${diffHtml(ev.diff, klar)}</div>` : ""}
    <div class="explain">${live ? T("<b>Die Seite ist veröffentlicht: Besucher sehen die Änderung sofort.</b>") : stand || T("Die Seite ist noch nicht öffentlich.")}
      WordPress hebt die vorige Fassung normalerweise unter „Revisionen“ auf.${ev.cloud ? T(" Du nutzt ein Cloud-Modell: Der Inhalt der Seite geht an den Anbieter.") : ""}</div>
    <div class="card-actions"><button class="btn primary" data-a="ja">Ändern</button>
    <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
};

// Einstellungen → Anmeldedaten: Seiten des offenen Projekts
function websiteSeiten(box, pages) {
  if (!pages) return;
  const d = document.createElement("div");
  d.innerHTML = T`<h4 class="set-label">Seiten zu diesem Projekt</h4>
    <div class="set-help">AICA erinnert dich nach einer neuen Version daran, diese WordPress-Seiten anzupassen. ${pages.length ? "" : T("Noch keine verknüpft. Schreib im Chat <b>/website</b>, dann sucht AICA sie mit dir zusammen.")}</div>
    ${pages.map((p, i) => T`<div class="mcp-card"><div class="mcp-head"><b>${esc(p.title || p.ref)}</b><span class="mcp-acts"><button class="btn small danger" data-ws="${i}">Lösen</button></span></div>
      <div class="mcp-cmd"><code>${esc(p.link)}</code></div></div>`).join("")}`;
  d.querySelectorAll("[data-ws]").forEach((b) => (b.onclick = () => {
    const p = pages[+b.dataset.ws];
    api("/api/website/unlink", { ref: p.ref, url: p.url }).then(() => { fillZugaenge(); refresh(); }).catch((er) => toast(er.message));
  }));
  box.appendChild(d);
}
