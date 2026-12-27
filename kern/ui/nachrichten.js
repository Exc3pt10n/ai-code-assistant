"use strict";
// Nachrichten zwischen Unterhaltungen: Leiste über dem Eingabefeld, Karten im Chat, Rückfrage und Schalter.
// Nutzt $, api, el, esc, klar, ic, toast … aus app.js erst zur Laufzeit.

const postSchalter = (st) => setSwitch("sNachrichten", st.nachrichten !== false, { title: T("Nachrichten an andere Unterhaltungen"),
  short: T("Auf deine Bitte gibt das Modell ein Ergebnis an eine andere Unterhaltung weiter."),
  more: T("Zum Beispiel: „Schick das Ergebnis an die Unterhaltung Login-Fehler.“ Mit @ wählst du ein Projekt oder eine Unterhaltung aus. Die Nachricht wartet dort, bis du sie bearbeiten lässt; von allein startet nichts. In ein anderes Projekt geht sie erst, wenn du den Text gesehen und zugestimmt hast. Ausgeschaltet kann das Modell keine Nachrichten schicken; schon angekommene bleiben.") });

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

// Rückfrage vor dem Senden. Steht das Ziel nicht fest, wählt der Nutzer es hier aus; vorher lässt sich nichts senden.
function postFrage(ev) {
  const wohin = (z) => z.neu ? T("Neue Unterhaltung") : klar(z.titel);
  const ziel = ev.ziele
    ? `<div class="q-text">${ev.gefunden ? T`Welche Unterhaltung meinst du mit „${klar(ev.gesucht)}“?` : T`„${klar(ev.gesucht)}“ gibt es nicht. Welche Unterhaltung meinst du?`}</div>
      <div class="q-opts" role="radiogroup" aria-label="${T("Ziel der Nachricht")}">${ev.ziele.map((z, i) => `<button type="button" class="q-opt" role="radio" aria-checked="false" data-ziel="${i}">
        <span class="q-mark" aria-hidden="true"></span><span class="q-label">${wohin(z)}</span>
        <span class="q-desc">${[z.projekt ? T`Projekt ${klar(z.projekt)}` : T("Dieses Projekt"), z.zeit ? timeLabel(z.zeit) : ""].filter(Boolean).join(" · ")}</span></button>`).join("")}</div>`
    : `<div style="margin-top:6px">${ev.neu ? T`An eine neue Unterhaltung in einem anderen Projekt: <b>${klar(ev.projekt)}</b>`
      : ev.fremd ? T`An „${klar(ev.titel)}“ in einem anderen Projekt: <b>${klar(ev.projekt)}</b>` : T`An „${klar(ev.titel)}“`}</div>`;
  const fremd = ev.fremd || (ev.ziele || []).some((z) => z.projekt);
  return `<div class="card-title">${ic("send")} ${T("AI Code Assistant möchte einer anderen Unterhaltung eine Nachricht schicken")}</div>
  ${ziel}${postText(ev.text)}
  ${fremd ? `<div class="explain">${T("Steht etwas aus diesem Projekt darin, das nicht in ein anderes gehört, lehne ab.")}</div>` : ""}
  <div class="card-actions"><button class="btn primary" data-a="ja"${ev.ziele ? " disabled" : ""}>${T("Senden")}</button><button class="btn danger" data-a="nein">${T("Ablehnen")}</button></div>`;
}

function postWahl(c) {
  const opts = [...c.querySelectorAll("[data-ziel]")], los = c.querySelector(".btn.primary");
  opts.forEach((o) => (o.onclick = () => {
    opts.forEach((x) => { x.classList.toggle("on", x === o); x.setAttribute("aria-checked", String(x === o)); });
    los.dataset.a = `ziel:${o.dataset.ziel}`; los.disabled = false;
  }));
}

// „@“ im Eingabefeld: andere Projekte und Unterhaltungen stehen in derselben Liste wie die Dateien
const postVorschlag = (z) => ({ label: z.titel, path: z.ziel, badge: z.art === "projekt" ? T("Projekt") : T("Unterhaltung"),
  desc: [z.projekt, z.zeit ? timeLabel(z.zeit) : ""].filter(Boolean).join(" · ") });

// Nach der Auswahl steht im Text nur eine Kennung. Diese Zeile zeigt, welche Unterhaltung gemeint ist.
function postZiele() {
  const row = $("zielRow"), da = [];
  for (const m of $("input").value.matchAll(/(?<![\p{L}\p{N}_.@/\\])@[\p{L}\p{N}_.-]+#([\p{L}\p{N}_]+)/gu)) {
    const s = ((S && S.sessions) || []).find((x) => x.id.split("-").pop() === m[1]);
    if (s && !da.includes(s)) da.push(s);
  }
  row.hidden = !da.length;
  row.innerHTML = da.map((s) => `<div>${ic("chat")} <span>${s.free ? T`Gemeint ist „${esc(s.title)}“` : T`Gemeint ist „${esc(s.title)}“ (${esc(s.project_name)})`}</span></div>`).join("");
}
