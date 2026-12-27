"use strict";
// Nachrichten zwischen Unterhaltungen: Leiste über dem Eingabefeld, Karten im Chat, Rückfrage und Schalter.
// Nutzt $, api, el, esc, klar, ic, toast … aus app.js erst zur Laufzeit.

const postSchalter = (st) => setSwitch("sNachrichten", st.nachrichten !== false, { title: T("Nachrichten an andere Unterhaltungen"),
  short: T("Auf deine Bitte gibt das Modell ein Ergebnis an eine andere Unterhaltung weiter."),
  more: T("Zum Beispiel: „Schick das Ergebnis an die Unterhaltung Login-Fehler.“ Die Nachricht wartet dort, bis du sie bearbeiten lässt; von allein startet nichts. In ein anderes Projekt geht sie erst, wenn du den Text gesehen und zugestimmt hast. Ausgeschaltet kann das Modell keine Nachrichten schicken; schon angekommene bleiben.") });

const postText = (text) => `<div class="post-text">${klar(text)}</div>`;
const postVon = (n) => n.projekt ? T`Aus „${esc(n.von_titel)}“ (${esc(n.projekt)})` : T`Aus „${esc(n.von_titel)}“`;

// Leiste über dem Eingabefeld: angekommen, aber dem Modell noch nicht gezeigt
function renderPost() {
  const row = $("postRow"), items = (S && S.nachrichten) || [];
  row.hidden = busy || !items.length;
  if (row.hidden) return;
  const html = `<div class="q-head">${ic("chat")} <b>${items.length === 1 ? T("Nachricht aus einer anderen Unterhaltung") : T`${items.length} Nachrichten aus anderen Unterhaltungen`}</b></div>
    <div class="post-list">${items.map((n) => `<div class="post-item"><div class="post-von">${postVon(n)}
      <button type="button" class="q-x" data-post="${esc(n.id)}" title="${T("Verwerfen")}" aria-label="${T("Nachricht verwerfen")}">×</button></div>${postText(n.text)}</div>`).join("")}</div>
    <div class="post-acts"><span class="set-help">${T("Vom Modell geschrieben, nicht von dir. Das Modell liest sie auch mit, wenn du selbst etwas schreibst.")}</span>
      <button type="button" class="btn primary small" data-post-go>${T("Bearbeiten lassen")}</button></div>`;
  if (row._html === html) return;
  row._html = html; row.innerHTML = html;
  row.querySelector("[data-post-go]").onclick = async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    // Fester Text ohne Titel: Aus dem Auftragstext leitet die App ab, was erlaubt ist
    if (!await sendText(T("Bearbeite die Nachricht aus der anderen Unterhaltung."), [])) b.disabled = false;
  };
  row.querySelectorAll("[data-post]").forEach((b) => (b.onclick = () => api("/api/nachrichten/verwerfen", { id: b.dataset.post })
    .then(refresh).catch((e) => toast(e.message))));
}

// Karte im Chat: gesendet (richtung „aus“) oder vom Modell gelesen („ein“)
function postZeigen(ev) {
  const t = turnCtx(ev.turn), c = el("div", "card post-card");
  if (ev.richtung === "aus") {
    c.innerHTML = `<div class="card-title">${ic("send")} <span>${ev.projekt ? T`Nachricht an „${esc(ev.titel)}“ (${esc(ev.projekt)})` : T`Nachricht an „${esc(ev.titel)}“`}</span></div>${postText(ev.text)}
      <div class="explain">${T("Sie wartet dort, bis du sie bearbeiten lässt.")}</div>
      <div class="card-actions"><button type="button" class="btn small">${T("Unterhaltung öffnen")}</button></div>`;
    c.querySelector("button").onclick = () => openSession(ev.an);
  } else {
    c.innerHTML = (ev.items || []).map((n) => `<div class="card-title">${ic("chat")} <span>${postVon(n)}</span></div>${postText(n.text)}`).join("");
  }
  workClose(t);
  t.el.appendChild(c);
}

const postFrage = (ev) => `<div class="card-title">${ic("send")} ${T("AI Code Assistant möchte einer anderen Unterhaltung eine Nachricht schicken")}</div>
  <div style="margin-top:6px">${ev.fremd ? T`An „${klar(ev.titel)}“ in einem anderen Projekt: <b>${klar(ev.projekt)}</b>` : T`An „${klar(ev.titel)}“`}</div>${postText(ev.text)}
  ${ev.fremd ? `<div class="explain">${T("Steht etwas aus diesem Projekt darin, das dort nicht hingehört, lehne ab.")}</div>` : ""}
  <div class="card-actions"><button class="btn primary" data-a="ja">${T("Senden")}</button><button class="btn danger" data-a="nein">${T("Ablehnen")}</button></div>`;
