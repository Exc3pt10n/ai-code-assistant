"use strict";
// AI Code Assistant – Oberfläche. Kein Framework, keine Abhängigkeiten.

// Im eigenen Fenster steht der Zugang in der Seite. Im Browser holt sie ihn mit dem Code aus der Adresse, der nur einmal
// gilt; beim Neuladen kennt ihn noch dieser Tab.
const START = (() => {
  const token = document.querySelector('meta[name="kern-token"]').content;
  if (token) return { token };
  const code = new URLSearchParams(location.search).get("code") || "";
  history.replaceState(null, "", "/start");
  const x = new XMLHttpRequest();
  x.open("POST", "/api/start", false);          // muss fertig sein, bevor der Rest der Oberfläche startet
  x.setRequestHeader("X-Kern-Token", sessionStorage.getItem("kern-token") || "");
  x.send(JSON.stringify({ code }));
  if (x.status !== 200) {
    document.body.textContent = T("Bitte AI Code Assistant neu starten: Diese Adresse gilt nur für das Fenster, das die App selbst geöffnet hat.");
    throw new Error(T("kein Zugang"));
  }
  const d = JSON.parse(x.responseText);
  sessionStorage.setItem("kern-token", d.token);
  return d;
})();
const TOKEN = START.token;
const $ = (id) => document.getElementById(id);
let S = null;            // letzter Zustand vom Server
let view = "";           // "setup" | "chat"
let es = null;           // EventSource
const turns = new Map(); // turn-id -> {el, body, text, textRaw, steps, thinking}
let busy = false;
let uiZoom = 1;          // Größe der Oberfläche, siehe applyZoom
let setupTimer = null;

// ------------------------------------------------------------------ API
async function api(path, body) {
  const opt = { headers: { "X-Kern-Token": TOKEN } };
  if (body !== undefined) {
    opt.method = "POST";
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok || data.ok === false) throw new Error(data.error || T`Fehler ${r.status}`);
  return data;
}

// Anzeige-Einstellungen (was offen ist, Reihenfolge …). Sie liegen beim Server in settings.json: Die App bekommt bei
// jedem Start einen anderen Port, und localStorage gilt nur je Adresse – dort wäre nach dem Neustart alles weg.
const prefs = {
  v: START.prefs || (() => { try { return JSON.parse(document.querySelector('meta[name="ui-prefs"]').content) || {}; } catch (e) { return {}; } })(),
  wait: {}, timer: 0,
  get(k) { return Object.hasOwn(this.v, k) ? this.v[k] : null; },
  set(k, val) { this.v[k] = this.wait[k] = String(val); this.save(); },
  del(k) { if (Object.hasOwn(this.v, k)) { delete this.v[k]; this.wait[k] = null; this.save(); } },
  save() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => { const w = this.wait; this.wait = {}; api("/api/settings", { ui_prefs: w }).catch(() => { this.wait = { ...w, ...this.wait }; }); }, 150);
  },
};

// Lange Pfade: der Ordner wird gekürzt, der Dateiname bleibt lesbar
function pfadHtml(p) {
  const i = p.lastIndexOf("/") + 1;
  return `<span class="path" title="${esc(p)}">${i ? `<span class="p-dir">${esc(p.slice(0, i))}</span>` : ""}<span class="p-name">${esc(p.slice(i))}</span></span>`;
}
function toast(msg, ms = 3200) {
  const t = $("toast");
  t.textContent = msg;
  t.hidden = false;
  toastPlatz();
  ansagen(msg);
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

// Über dem ganzen Eingabebereich und mittig zum Chat; ist ein Dialog offen, unten in der Fenstermitte
function toastPlatz() {
  const t = $("toast"), c = $("composer"), m = $("main").getBoundingClientRect(), frei = $("modal").hidden && $("drawer").hidden;
  t.style.left = `${(frei ? m.left + m.width / 2 : window.innerWidth / 2) / uiZoom}px`;
  t.style.bottom = `${(frei && !c.hidden ? window.innerHeight - c.getBoundingClientRect().top : 16) / uiZoom + 8}px`;
}
// Für Vorleseprogramme; beim Aufbau eines Verlaufs zählt nur das Letzte
function ansagen(text) {
  clearTimeout(ansagen._t);
  ansagen._t = setTimeout(() => { $("ansage").textContent = text; }, 200);
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtMs = (ms) => (ms == null ? "–" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1).replace(".", KOMMA)} s`);
const fmtNum = (n) => (n == null ? "–" : Number(n).toLocaleString(LOCALE));
const fmtGB = (b) => `${(b / 1e9).toFixed(1).replace(".", KOMMA)} GB`;

// ------------------------------------------------------------------ Symbole (Linien-Icons, 24er Raster)
const ICONS = {
  code: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  folder: '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9L9.6 3.9A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 15v3M12 10v8M17 6v12"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
  sidebar: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
  panel: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M15 3v18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  clip: '<path d="m21.4 11.1-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  send: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/>',
  puzzle: '<path d="M10 4a2 2 0 1 1 4 0v2h4v4h1a2 2 0 1 1 0 4h-1v6H5v-6h1a2 2 0 1 0 0-4H5V6h5z"/>',
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  plug: '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0V8ZM12 18v4"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 0 20M12 2a15 15 0 0 0 0 20"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  down: '<path d="M12 5v14M5 12l7 7 7-7"/>',
  retry: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/>',
  branch: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="8" r="2.5"/><path d="M6 8.5v7M18 10.5c0 4-6 3-11 5.5"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/>',
  dot: '<circle cx="12" cy="12" r="3" fill="currentColor"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  repo: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M9 7h6"/>',
  upload: '<path d="M12 15V3M7 8l5-5 5 5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.3-9.3M16 7l3 3M13 10l2 2"/>',
  external: '<path d="M15 3h6v6M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
};
const ic = (name, cls = "") => `<svg class="ic ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
function fillIcons(root = document) {
  root.querySelectorAll("[data-ic]").forEach((e) => { e.innerHTML = ic(e.dataset.ic); e.removeAttribute("data-ic"); });
}

async function copyText(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const ta = Object.assign(document.createElement("textarea"), { value: text });
    document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  if (btn) {
    const old = btn.innerHTML;
    btn.innerHTML = ic("check") + (btn.dataset.label ? T(" Kopiert") : "");
    btn.classList.add("done");
    setTimeout(() => { btn.innerHTML = old; btn.classList.remove("done"); }, 1400);
  }
}

function el(tag, cls, html) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html != null) e.innerHTML = html;
  return e;
}

// ------------------------------------------------------------------ Rückfragen zeigen alles
// Zeichen, die man nicht sieht oder die die Leserichtung umdrehen: Sie könnten in einer Rückfrage etwas verbergen.
const UNSICHTBAR = /[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}\p{DI}]|[^\S \n\t]/gu;
function klarTeile(text) {
  const s = String(text ?? "").replace(/\r\n/g, "\n");
  let html = "", last = 0, warn = false;
  for (const m of s.matchAll(UNSICHTBAR)) {
    const z = m[0], i = m.index;
    if (z === "\n" || z === "\t") continue;
    // Teile von Emojis (❤️, 👩‍💻) sind harmlos
    const vor = /[\p{Extended_Pictographic}\u{1F3FB}-\u{1F3FF}\uFE0F]$/u.test(s.slice(Math.max(0, i - 2), i));
    if (vor && (z === "\uFE0F" || (z === "\u200D" && /^\p{Extended_Pictographic}/u.test(s.slice(i + 1, i + 3))))) continue;
    // geschützte Leerzeichen und die Kennung am Dateianfang (BOM) zeigen, aber nicht davor warnen
    const bom = z === "\uFEFF" && /(^|\n[ +-])$/.test(s.slice(Math.max(0, i - 2), i));
    if (!bom && z !== "\u00A0" && z !== "\u202F") warn = true;
    html += esc(s.slice(last, i)) + T`<span class="uz" title="Dieses Zeichen ist sonst nicht zu sehen">⟨U+${z.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}⟩</span>`;
    last = i + z.length;
  }
  return { html: html + esc(s.slice(last)), warn };
}
const klar = (text) => klarTeile(text).html;
const klarBox = (text) => `<pre class="klartext">${klar(text)}</pre>`;
const verdeckt = (v) => typeof v === "string" ? klarTeile(v).warn : !!v && typeof v === "object" && Object.values(v).some(verdeckt);

// Nach dem Einfügen einer Rückfrage: vor verborgenen Zeichen warnen, Fehlendes nennen, auf langen Text hinweisen
function klarHinweise(c, ev) {
  const nach = (e, html) => e && e.insertAdjacentHTML("afterend", html);
  if (ev.fehlt) {
    c.querySelector('[data-a="immer"]')?.remove();
    nach(c.querySelector(".card-title"), T`<div class="klar-warn">${ic("alert")}<span>Der Text ist zu lang für die Anzeige: Die letzten ${fmtNum(ev.fehlt)} Zeichen fehlen hier, werden aber mit ausgeführt. Im Zweifel ablehnen.</span></div>`);
  }
  if (verdeckt(ev)) nach(c.querySelector(".card-title"), T`<div class="klar-warn">${ic("alert")}<span>Hier stehen Zeichen, die man sonst nicht sieht oder die den Text anders aussehen lassen. Sie sind als <span class="uz">⟨U+…⟩</span> markiert. Stimme nur zu, wenn du weißt, warum sie da sind.</span></div>`);
  c.querySelectorAll(".klartext, .step-detail.voll, .commit-files").forEach((e) => {
    const zeilen = e.querySelectorAll(".diff > span, li").length || e.textContent.split("\n").length;
    if (e.clientHeight ? e.scrollHeight > e.clientHeight + 4 : zeilen > 15)
      nach(e, T`<div class="explain klar-lang">Nicht alles ist zu sehen${zeilen > 9 ? ` (${fmtNum(zeilen)} ${e.tagName === "UL" ? T("Einträge") : T("Zeilen")})` : ""}. Zum Lesen im Feld nach unten scrollen.</div>`);
  });
}
// ------------------------------------------------------------------ Ende Rückfragen

function diffHtml(diff, zeig = esc) {
  return `<div class="diff">${String(diff || "").split("\n").map((l) => {
    const c = l.startsWith("+++") || l.startsWith("---") ? "hunk" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : l.startsWith("@@") ? "hunk" : "ctx";
    return `<span class="${c}">${zeig(l) || " "}</span>`;
  }).join("")}</div>`;
}

// A1: Unterschied einer Datei in Abschnitte („@@ … @@“) teilen – je Abschnitt Annehmen / Ablehnen.
function splitHunks(diff) {
  const head = [], hunks = [];
  for (const l of String(diff || "").split("\n")) {
    if (l.startsWith("@@")) hunks.push([l]);
    else if (hunks.length) hunks[hunks.length - 1].push(l);
    else head.push(l);
  }
  return hunks.map((h) => h.join("\n"));
}

function hunkDiffHtml(f) {
  const hunks = splitHunks(f.diff);
  if (!hunks.length) return f.reverted ? T('<div class="explain">Alle Abschnitte abgelehnt – die Datei ist wieder im Originalzustand.</div>') : diffHtml(f.diff);
  const several = hunks.length > 1;
  return hunks.map((h, i) => T`<div class="hunk-box" data-h="${i}">
      <div class="hunk-bar"><span class="hunk-no">${several ? T`Abschnitt ${i + 1} von ${hunks.length}` : T("Änderung")}</span>
        <span class="hunk-state"></span>
        <button type="button" class="btn ghost small" data-hunk="ok" title="Diesen Abschnitt behalten">${ic("check")} Annehmen</button>
        <button type="button" class="btn ghost small danger" data-hunk="no" title="Diesen Abschnitt sofort zurücknehmen – das Modell erfährt es in der nächsten Runde">${ic("undo")} Ablehnen</button></div>
      ${diffHtml(h)}</div>`).join("");
}

// ------------------------------------------------------------------ Zustand & Ansichten
const shownNotices = new Set();
let refreshNr = 0, refreshLast = null;
function refresh() { return (refreshLast = doRefresh(++refreshNr)); }
async function doRefresh(nr) {
  try {
    const neu = await api("/api/state" + (sicht ? `?sicht=${encodeURIComponent(sicht)}` : ""));
    if (nr !== refreshNr) return refreshLast;   // eine neuere Abfrage läuft schon: auf sie warten, nichts überschreiben
    S = lesenStand(neu);
    setProgs(S.programs);
  } catch (e) {
    return;
  }
  applyZoom(S.settings.ui_zoom);
  for (const n of S.notices || []) {                       // R3/R4: z. B. beschädigte Einstellungen gesichert
    if (shownNotices.has(n)) continue;
    shownNotices.add(n); toast(n, 12000);
  }
  queueItems = S.queue || []; queuePaused = !!S.queue_paused;
  renderQueue();
  prLinks.auffrischen();
  kommentare.render();
  renderTaskRow();
  renderWebRow();
  renderPost();
  prTick();
  zeigeHochladen();
  zeigeNeuerChat();
  renderTop();
  renderUpdate();
  renderSidebar();
  beoKnopf();
  renderEnv();
  renderCtxHint();
  const st = S.settings;
  const modelOk = st.model && (S.backend.name !== "ollama" || S.models.some((m) => m.name === st.model || m.name === st.model + ":latest"));
  const weg = !S.backend.running && !!st.model && !!S.project;       // schon eingerichtet, nur gerade nicht erreichbar
  const needSetup = !weg && (!S.backend.running || !modelOk || !S.project);
  if (needSetup) showSetup(); else showChat();
  renderWeg(weg);
  renderLesen();
  syncEmpty();
  renderGitHint();
  renderBroadHint();
  renderCalHint();
  if (S.whats_new && S.whats_new.length && !whatsNewShown) showWhatsNew();
}

// Modell-Server nicht erreichbar: Die Unterhaltungen bleiben lesbar, eine Leiste sagt, was fehlt
let wegTimer = 0;
function renderWeg(weg) {
  const box = $("wegBar"), ollama = S.backend.name === "ollama";
  clearTimeout(wegTimer);
  if (weg) wegTimer = setTimeout(refresh, 5000);
  if (box.hidden === !weg) return;
  box.hidden = !weg;
  if (!weg) return;
  box.innerHTML = T`${ic("alert")}<span>${ollama ? T("Ollama antwortet nicht. Starte es, dann geht es hier von selbst weiter.")
    : T("Der Modell-Server antwortet nicht. Starte ihn, dann geht es hier von selbst weiter.")}</span>
    <button type="button" class="btn small" id="wegNeu">Erneut versuchen</button><button type="button" class="btn small" id="wegEin">Einstellungen</button>`;
  $("wegNeu").onclick = () => refresh().then(() => { if (!$("wegBar").hidden) toast(T("Noch nicht erreichbar.")); });
  $("wegEin").onclick = () => openSettings("server");
}

// ---- „Was ist neu“: einmal nach einem Update, Abschnitte aus CHANGELOG.md
let whatsNewShown = false;
function showWhatsNew() {
  whatsNewShown = true;
  if (!$("modal").hidden) return;           // anderes Fenster offen: beim nächsten Start wieder
  const secs = S.whats_new;
  openModal(T`<h2>Was ist neu in Version ${esc(S.version)}</h2>
    <div class="whats-new">${secs.map((s) => `<h3>Version ${esc(s.von !== s.version ? s.von + " – " + s.version : s.version)}${s.datum ? ` <small class="muted">${esc(s.datum)}</small>` : ""}</h3>
      <div class="md">${md(s.text)}</div>`).join("")}</div>
    <div class="modal-actions"><button class="btn primary" id="wnOk">Verstanden</button></div>`);
  $("modalCard").classList.add("wide");
  $("wnOk").onclick = async () => { closeModal(); try { await api("/api/whats_new/seen", {}); S.whats_new = []; } catch (e) { /* beim nächsten Start erneut */ } };
}

// ---- Größe der Oberfläche: Strg + Mausrad, Strg + Plus/Minus, Strg + 0 (wirkt auf alles, wird gespeichert)
let zoomSaveT = null, zoomPending = false;
const ZOOM_STEPS = [0.5, 0.67, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
function applyZoom(z) {
  if (zoomPending) return;                              // gerade selbst geändert: Server-Stand noch alt
  z = Number(z) || 1;
  if (z === uiZoom) return;
  uiZoom = z;
  document.documentElement.style.zoom = String(z);
  document.documentElement.style.setProperty("--ui-zoom", String(z));
  breiten();
}
// Umbrüche nach der wirksamen Breite: Bei 200 % ist ein Fenster mit 1280 Pixeln so eng wie eins mit 640.
// Media-Queries kennen nur das Fenster, deshalb tragen <html> und die Eingabe Klassen (style.css: .w800, .h560, .eng).
const eng = (px) => window.innerWidth / uiZoom <= px;
let warEng = null;
function breiten() {
  const c = document.documentElement.classList;
  for (const px of [1100, 860, 800, 700, 640, 560]) c.toggle("w" + px, eng(px));
  c.toggle("h560", window.innerHeight / uiZoom <= 560);
  const jetzt = { sb: eng(800), env: eng(1100) };
  // Beim Schmalziehen einklappen statt den Chat zu verdecken, beim Aufziehen wieder wie gewählt
  if (warEng && warEng.sb !== jetzt.sb) setSidebar(!jetzt.sb && prefs.get(SB_KEY) !== "0");
  if (warEng && warEng.env !== jetzt.env) setEnvPanel(!jetzt.env && envGewollt(), false);
  warEng = jetzt;
}
window.addEventListener("resize", breiten);
function setZoom(z) {
  z = Math.min(2, Math.max(0.5, Math.round(z * 100) / 100));
  if (z === uiZoom) return;
  zoomPending = false;
  applyZoom(z);
  zoomPending = true;
  toast(T`Größe ${Math.round(z * 100)} % · Strg + 0 setzt zurück`, 1500);
  const lbl = $("sZoomVal");
  if (lbl) lbl.textContent = Math.round(z * 100) + " %";
  clearTimeout(zoomSaveT);
  zoomSaveT = setTimeout(async () => {
    try { await api("/api/settings", { ui_zoom: z }); if (S) S.settings.ui_zoom = z; } catch (e) { /* beim nächsten Mal */ }
    zoomPending = false;
  }, 500);
}
function zoomStep(dir) {
  const i = ZOOM_STEPS.findIndex((s) => s >= uiZoom - 0.001);
  const cur = i < 0 ? ZOOM_STEPS.length - 1 : i;
  const exact = ZOOM_STEPS[cur] === uiZoom;
  const next = dir > 0 ? (exact ? cur + 1 : cur) : cur - 1;
  setZoom(ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, next))]);
}
window.addEventListener("wheel", (e) => {
  if (!e.ctrlKey) return;
  e.preventDefault();                                   // nicht zusätzlich die eingebaute Browser-Vergrößerung
  zoomStep(e.deltaY < 0 ? 1 : -1);
}, { passive: false });
document.addEventListener("keydown", (e) => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
  if (e.key === "+" || e.key === "=" || e.code === "NumpadAdd") { e.preventDefault(); zoomStep(1); }
  else if (e.key === "-" || e.code === "NumpadSubtract") { e.preventDefault(); zoomStep(-1); }
  else if (e.key === "0" || e.code === "Numpad0") { e.preventDefault(); setZoom(1); }
});

// ---- Verständliche Begriffe: Fachwörter (Kontext, GPU-Anteil) nur noch im Tooltip
function memLevel(n) {
  n = +n || 0;
  return n < 16384 ? T("klein") : n < 32768 ? T("mittel") : n <= 49152 ? T("groß") : T("sehr groß");
}
const MEM_TIP = T("Gedächtnis: wie viel vom Projekt und vom Gespräch das Modell gleichzeitig im Blick behält (Fachwort: Kontext). ")
  + T("Größer merkt sich mehr, braucht aber mehr Grafikspeicher.");
function memTitle(n) { return T`${MEM_TIP} Aktuell ${fmtNum(+n)} Token.`; }
function gpuWord(p, langsam) {
  return langsam ? T("gerade langsam") : p == null ? "" : p >= 100 ? T("schnell") : T("langsamer (teils im Arbeitsspeicher)");
}
function gpuTitle(p, langsam) {
  return langsam ? T("Das Modell schreibt gerade viel langsamer als beim Einmessen. Meist ist der Grafikspeicher knapp, weil andere Programme ihn mitnutzen.") : p == null ? T("Wie viel des Modells im Grafikspeicher liegt, ist unbekannt.")
    : T`${p} % des Modells liegen im Grafikspeicher (GPU)` + (p < 100 ? T(" – der Rest läuft über den Prozessor und ist deutlich langsamer.") : ".");
}
// ---- Zwei Fragen, je genau eine Stelle: „Wo?“ = Projekt-Menü oben links, „Was darf sie?“ = Auswahl am Eingabefeld
const ACCESS = {
  lesen: { ic: "search", t: T("Nur lesen"), d: T("Beantwortet Fragen zum Projekt und ändert nichts.") },
  fragen: { ic: "shield", t: T("Vor Änderungen fragen"), d: T("Zeigt jede Änderung und jeden Befehl und wartet auf dein OK.") },
  dateien: { ic: "code", t: T("Dateien ändern"), d: T("Ändert Dateien direkt (lässt sich rückgängig machen). Fragt vor Befehlen.") },
  alles: { ic: "alert", t: T("Alles ohne Nachfrage"), d: T("Auch Befehle, Internet und verlangtes Hochladen laufen sofort. Vor Riskantem wie Löschen ganzer Ordner, Force-Push oder Mergen fragt AICA weiter. Nur für Projekte, denen du vertraust.") },
};
const inProject = () => !!(S && S.project && !S.project.free);
const readOnly = () => !inProject() || S.settings.work_mode === "chat";
const access = () => (readOnly() ? "lesen" : S.settings.permission_mode || "fragen");
const pathName = (p) => String(p).split(/[\\/]/).filter(Boolean).pop() || String(p);

function renderTop() {
  const st = S.settings;
  $("modelName").textContent = st.model ? st.model : T("kein Modell");
  $("modelDot").title = busy ? wartet ? T("Wartet auf dich") : T("Arbeitet") : S.backend.running ? "" : T("Nicht erreichbar");
  $("modelDot").className = "dot " + (busy ? wartet ? "wartet" : "busy" : S.backend.running ? (st.model ? "ok" : "") : "err");
  const real = inProject();
  const pb = $("projectBtn");
  pb.hidden = false;
  pb.classList.toggle("no-proj", !real);
  $("projectIcon").innerHTML = ic(real || !S.project ? "folder" : "chat");
  $("projectName").textContent = real ? S.project.name : S.project ? T("Ohne Projekt") : T("Projekt wählen");
  pb.title = real ? S.project.path + T("\nKlicken, um das Projekt zu wechseln") : T("Klicken, um ein Projekt zu wählen");
  renderGhChip();
  updateStatusLine();
}

function renderAccess() {
  if (!S) return;
  const real = inProject(), a = access(), b = $("accessBtn");
  b.className = "access-btn a-" + (real ? a : "frei");
  b.innerHTML = real ? `${ic(ACCESS[a].ic)}<span>${ACCESS[a].t}</span>${ic("chevron", "caret")}`
    : T`${ic("chat")}<span>Nur Chat</span>${ic("chevron", "caret")}`;
  b.title = real ? T`${ACCESS[a].d}\nKlicken zum Ändern (Strg+Umschalt+M: Nur lesen ein/aus)` : T("Ohne Projekt gibt es keine Dateien zu lesen oder zu ändern.");
  $("composer").classList.toggle("chat-mode", readOnly());
  const name = real ? S.project.name : "";
  $("input").placeholder = lesen ? T("Auftrag für diese Unterhaltung, startet nach dem laufenden …") : busy ? T("Hinweis für den laufenden Auftrag …") : !real ? T("Frag mich etwas …") : a === "lesen" ? T`Frag etwas zu ${name} …`
    : T`Was soll in ${name} gemacht werden?`;
}

function openAccessMenu() {
  const m = $("accessMenu"), real = inProject();
  m.innerHTML = real ? T`<span class="pm-head">Was darf die App in ${esc(S.project.name)}?</span>` + Object.entries(ACCESS).map(([k, x]) =>
      `<button type="button" role="menuitemradio" aria-checked="${k === access()}" class="pm-item" data-access="${k}">${ic(x.ic)}
        <span><b>${x.t}</b><small>${x.d}</small></span>${k === access() ? ic("check", "pm-check") : ""}</button>`).join("")
    : T`<span class="pm-head">Nur Chat</span><span class="pm-note">Ohne Projekt sieht die App keine Dateien. Wähle ein Projekt, um Fragen zum Code zu stellen oder ihn ändern zu lassen.</span>
      <button type="button" class="pm-item" data-pick>${ic("folder")}<span><b>Projekt wählen …</b></span></button>`;
  m.querySelectorAll("[data-access]").forEach((b) => (b.onclick = () => { closePops(); setAccess(b.dataset.access); }));
  const p = m.querySelector("[data-pick]"); if (p) p.onclick = (e) => { e.stopPropagation(); closePops(); openProjMenu(); };
  m.hidden = false;
  $("accessBtn").setAttribute("aria-expanded", "true");
  popAuf($("accessBtn"), m);
}

async function setAccess(a) {
  if (!S || !inProject() || a === access()) return;
  try { await api("/api/access", { access: a }); } catch (e) { return toast(e.message); }
  S.settings.work_mode = a === "lesen" ? "chat" : "code";
  if (a !== "lesen") S.settings.permission_mode = a;
  renderAccess();
  syncEmpty();
  $("input").focus();
  await refresh();
}

function openProjMenu() {
  if (!S) return;
  const m = $("projMenu"), real = inProject(), cur = real ? S.project.path : "";
  const recent = (S.settings.recent_projects || []).filter((x) => x !== cur).slice(0, 7);
  const list = real ? [cur, ...recent] : recent;
  const off = busy ? T(' disabled title="Geht, sobald AI Code Assistant mit dem Auftrag fertig ist."') : "";
  const item = (attr, icon, title, sub, on) => `<button type="button" role="menuitem" class="pm-item${on ? " on" : ""}" ${attr}${on ? "" : off}>${ic(icon)}
    <span><b>${esc(title)}</b>${sub ? `<small class="pm-path">${esc(sub)}</small>` : ""}</span>${on ? ic("check", "pm-check") : ""}</button>`;
  m.innerHTML = T`<div class="pm-head">Woran möchtest du arbeiten?</div>
    <div class="pm-scroll">${list.map((p) => item(`data-open="${esc(p)}"`, "folder", pathName(p), p, p === cur)).join("")}
    ${item("data-none", "chat", T("Ohne Projekt"), T("Einfach chatten. Die App sieht keine Dateien."), !!(S.project && !real))}</div>
    <hr>${item("data-folder", "folder", T("Ordner öffnen …"))}${item("data-hub", "download", T("Von GitHub holen …"))}${item("data-new", "plus", T("Neues leeres Projekt …"))}
    ${real && S.project.git ? `<hr>${item("data-branch", "branch", T("Zweig wechseln …"), T`Jetzt: ${S.project.git.branch || "?"}`)}` : ""}
    ${real ? T`${S.project.git ? "" : "<hr>"}<button type="button" role="menuitem" class="pm-item" data-details>${ic("settings")}<span><b>Projektdetails und GitHub …</b></span></button>` : ""}
    ${turns.size ? T('<div class="pm-note">Ein anderes Projekt beginnt einen neuen Chat. Der jetzige bleibt links in der Liste.</div>') : ""}`;
  const on = (sel, fn) => m.querySelectorAll(sel).forEach((b) => (b.onclick = () => { closePops(); fn(b); }));
  on("[data-open]", (b) => { if (b.dataset.open !== cur) openProject(b.dataset.open); });
  on("[data-none]", () => { if (!S.project || real) startFreeChat(); });
  on("[data-folder]", chooseFolder);
  on("[data-hub]", githubPicker);
  on("[data-new]", newProjectDialog);
  on("[data-details]", () => openProjectPanel());
  on("[data-branch]", () => openBranchMenu($("projectBtn")));
  m.hidden = false;
  $("projectBtn").setAttribute("aria-expanded", "true");
  popAuf($("projectBtn"), m);
}

// Git-Zweig wechseln: aus dem Projektmenü oder rechts in der Umgebung
const fmtDay = (t) => (t ? new Date(t * 1000).toLocaleDateString(LOCALE, { day: "2-digit", month: "2-digit", year: "numeric" }) : "");
async function openBranchMenu(anchor) {
  const m = $("branchMenu"), g = S.project && S.project.git;
  if (!g) return;
  if (busy) return toast(T("Den Zweig kannst du wechseln, sobald AI Code Assistant mit dem Auftrag fertig ist."));
  const r = anchor.getBoundingClientRect();
  let list;
  try { list = (await api("/api/git/branches", {})).branches; } catch (e) { return toast(e.message, 7000); }
  closePops();
  const dirty = g.changed > 0;
  m.innerHTML = T`<div class="pm-head">Zweig wechseln</div>
    ${dirty ? T`<div class="pm-note warn">Es gibt ${g.changed} offene Änderung${g.changed === 1 ? "" : "en"}. Lade sie zuerst hoch oder mach sie rückgängig, dann kannst du wechseln.</div>` : ""}
    <div class="pm-scroll">${list.map((b) => { const on = b.name === g.branch; return `<button type="button" role="menuitemradio" aria-checked="${on}" class="pm-item" data-b="${esc(b.name)}"${dirty && !on ? " disabled" : ""}>${ic("branch")}
      <span><b>${esc(b.name)}</b><small class="pm-path">${[b.default ? T("Hauptzweig") : "", b.local ? "" : T("nur auf GitHub"), fmtDay(b.time), esc(b.subject)].filter(Boolean).join(" · ")}</small></span>${on ? ic("check", "pm-check") : ""}</button>`; }).join("")}</div>`;
  m.querySelectorAll("[data-b]").forEach((b) => (b.onclick = () => { closePops(); if (b.dataset.b !== g.branch) switchBranch(b.dataset.b); }));
  m.hidden = false;
  const z = m.offsetWidth ? m.getBoundingClientRect().width / m.offsetWidth : 1;      // Zoom der Oberfläche
  m.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - m.getBoundingClientRect().width - 12)) / z}px`;
  m.style.top = `${Math.max(8, Math.min(r.bottom + 4, window.innerHeight - m.getBoundingClientRect().height - 12)) / z}px`;
  popAuf(anchor, m);
}
let switching = false;
async function switchBranch(name) {
  if (switching) return;
  switching = true;
  toast(T`Wechsle zu ${name} …`);
  try {
    await api("/api/git/switch", { branch: name });
    await refresh();
    toast(T`Du arbeitest jetzt auf dem Zweig ${name}.`);
  } catch (e) { toast(e.message, 8000); }
  switching = false;
}

// Geht ein Menü mit Esc zu, steht der Fokus wieder auf seinem Knopf
let popVon = null;
const popAuf = (knopf, menue) => { popVon = knopf; (menue.querySelector('[aria-checked="true"], .on') || menue.querySelector("button:not([disabled])"))?.focus({ preventScroll: true }); };

$("projectBtn").onclick = (e) => {
  e.stopPropagation();
  const open = $("projMenu").hidden;
  closePops();
  if (open) openProjMenu();
};
$("projectGhBtn").onclick = () => refresh().then(() => openProjectPanel());
$("accessBtn").onclick = (e) => {
  e.stopPropagation();
  const open = $("accessMenu").hidden;
  closePops();
  if (open) openAccessMenu();
};
// Pfeiltasten in den Menüs
document.addEventListener("keydown", (e) => {
  const m = e.target.closest && e.target.closest(".pop-menu, .model-menu, .sb-pop");
  if (m && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const all = [...m.querySelectorAll("button:not([disabled])")], i = all.indexOf(e.target.closest("button"));
    all[(i + (e.key === "ArrowDown" ? 1 : all.length - 1)) % all.length].focus();
  } else if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === "M" || e.key === "m")) {
    e.preventDefault();
    if (inProject()) setAccess(readOnly() ? S.settings.permission_mode || "fragen" : "lesen");
  }
});

function updateStatusLine() {
  renderAccess();
  if (!S || !S.project) return;
  const p = S.project;
  const parts = [];
  if (p.indexing) parts.push(T("Projekt wird eingelesen …"));
  $("statusLine").textContent = parts.join(" · ");
}

// ---------------- Einrichtung
function showSetup() {
  view = "setup";
  $("setup").hidden = false;
  $("chat").hidden = true;
  $("composer").hidden = true;
  const st = S.settings;
  const ollama = S.backend.name === "ollama";
  const modelOk = st.model && (!ollama || S.models.some((m) => m.name === st.model || m.name === st.model + ":latest"));
  const step = !S.backend.running ? 1 : !modelOk ? 2 : 3;
  let body = "";
  if (step === 1) {
    body = ollama
      ? T`<p class="cl-more">Ollama ist ein kostenloses Programm, das Sprachmodelle auf deiner Grafikkarte ausführt.
          Einmal installieren und starten – AI Code Assistant erkennt es dann von selbst.</p>
        <div class="card-actions">
          <a class="btn primary" href="https://ollama.com/download" target="_blank" rel="noopener">Ollama herunterladen</a>
          <button class="btn" id="otherServer">Ich nutze einen anderen Modell-Server</button>
        </div>
        <div class="waiting">Warte auf Ollama unter ${esc(st.ollama_url)} …</div>`
      : T`<p class="cl-more">AI Code Assistant erreicht den Server unter <code>${esc(st.openai_url)}</code> nicht. Bitte starte ihn oder ändere die Adresse.</p>
        <div class="card-actions"><button class="btn primary" id="otherServer">Einstellungen öffnen</button></div>
        <div class="waiting">Prüfe erneut …</div>`;
  } else if (step === 2) {
    const hw = S.hardware;
    const hwText = hw ? [hw.gpu ? (hw.gpu.integrated ? T`${hw.gpu.name} (Grafik im Prozessor)` : hw.gpu.unified
      ? T`${hw.gpu.name} · gemeinsamer Speicher` : T`${hw.gpu.name} · ${String(hw.gpu.vram_gb).replace(".", KOMMA)} GB Grafikspeicher`) : T("Keine Grafikkarte erkannt"),
      hw.ram_gb ? T`${String(hw.ram_gb).replace(".", KOMMA)} GB Arbeitsspeicher` : ""].filter(Boolean).join(" · ") : T("Hardware wird erkannt …");
    const installed = S.models.map((m) => m.name);
    const pulling = S.pulling && !S.pulling.done ? S.pulling : null;
    body = T`<div class="hw">${hw && !hw.gpu ? "" : T("Erkannt:") + " "}${esc(hwText)}</div>${hw && hw.gpu_note ? `<div class="env-help">${esc(hw.gpu_note)}</div>` : ""}
      <div class="profiles">${[...S.profiles].sort((a, b) => (hw ? (b.id === hw.recommended_profile) - (a.id === hw.recommended_profile) : 0)).map((p) => {
        const has = installed.includes(p.model) || installed.includes(p.model + ":latest");
        const rec = hw && hw.recommended_profile === p.id;
        return `<button class="profile${rec ? " rec" : ""}" data-model="${esc(p.model)}" ${pulling ? "disabled" : ""}>
          <div class="p-title">${esc(p.label)} ${rec ? T('<span class="badge">empfohlen</span>') : ""}</div>
          <div class="p-meta">${esc(p.text)}</div>
          <div class="p-meta"><code>${esc(p.model)}</code> · ${has ? T("installiert ✓") : `${String(p.size_gb).replace(".", KOMMA)} GB Download`}</div>
          ${rec || !hw ? "" : `<div class="p-meta">${fitText(p.size_gb)}</div>`}
        </button>`;
      }).join("")}</div>
      ${pulling ? T`<div class="card"><div class="card-title">Lade ${esc(pulling.model)} …</div>
        <div class="progress"><div id="pullBar" style="width:${pulling.total ? (100 * pulling.completed / pulling.total).toFixed(1) : 0}%"></div></div>
        <div class="explain" id="pullText">${esc(pulling.status)}</div></div>` : ""}
      ${S.pulling && S.pulling.error ? T`<div class="error">Download fehlgeschlagen: ${esc(S.pulling.error)}</div>` : ""}
      ${installed.length ? T`<div class="recent"><b>Bereits installiert</b>${installed.map((m) => T`<button data-use="${esc(m)}">${esc(m)}<small>verwenden</small></button>`).join("")}</div>` : ""}`;
  } else {
    // Drei Wege zu einem Projekt (immer ein Ordner auf diesem PC) – oder ohne Projekt chatten
    body = T`<div class="start-ways">
        <button class="start-way primary" id="chooseFolder">${ic("folder")}<b>Ordner auf diesem PC öffnen</b>
          <small>Du hast schon ein Programm in einem Ordner.</small></button>
        <button class="start-way" id="fromGithub">${ic("download")}<b>Projekt von GitHub holen</b>
          <small>Wird als Ordner auf diesen PC geladen.</small></button>
        <button class="start-way" id="newProject">${ic("plus")}<b>Neues leeres Projekt</b>
          <small>Legt einen neuen Ordner an.</small></button>
        <button class="start-way" id="freeChat">${ic("chat")}<b>Ohne Projekt chatten</b>
          <small>Fragen stellen. Die App sieht keine Dateien.</small></button></div>
      <p class="cl-more">Ein Projekt ist immer ein Ordner auf diesem PC. GitHub ist nur ein optionaler Anschluss zum
        Sichern und Teilen.</p>
      ${st.recent_projects.length ? T`<div class="recent"><b>Zuletzt verwendet</b>${st.recent_projects.map((p) => `<button data-open="${esc(p)}">${esc(p.split(/[\\/]/).filter(Boolean).pop() || p)}<small>${esc(p)}</small></button>`).join("")}</div>` : ""}`;
  }
  const items = [
    { title: ollama ? T("Ollama starten") : T("Modell-Server erreichen"),
      done: ollama ? T`Ollama läuft${S.backend.version ? ` (Version ${esc(S.backend.version)})` : ""}.` : T("Der Modell-Server ist erreichbar."),
      todo: ollama ? T("Ollama führt die Sprachmodelle auf deinem Rechner aus – nichts verlässt deinen PC.")
        : T("AI Code Assistant braucht einen laufenden Modell-Server.") },
    { title: T("Modell auswählen"),
      done: T`Modell: <b>${esc(st.model || "")}</b>.`,
      todo: T("Das Modell ist das „Gehirn“. Es wird einmal heruntergeladen und läuft danach offline.") },
    { title: T("Projekt öffnen oder einfach chatten"),
      done: "",
      todo: T("Wähle den Ordner deines Programms. AI Code Assistant liest ihn einmal ein – oder du chattest ohne Projekt.") },
  ];
  const list = items.map((it, k) => {
    const n = k + 1, state = n < step ? "done" : n === step ? "current" : "todo";
    return `<li class="cl-step ${state}"${state === "current" ? ' aria-current="step"' : ""}>
      <span class="cl-mark" aria-hidden="true">${state === "done" ? ic("check") : n}</span>
      <div class="cl-body"><div class="cl-title">${esc(it.title)}${state === "done" ? T('<span class="sr-only"> – erledigt</span>') : ""}</div>
        <div class="cl-text">${state === "done" ? it.done : it.todo}</div>
        ${state === "current" ? `<div class="cl-detail">${body}</div>` : ""}</div></li>`;
  }).join("");
  const first = step < 3 || !st.recent_projects.length;
  if (first) {
    $("setup").innerHTML = T`<div class="setup-inner">
      <h1>Willkommen bei AI Code Assistant</h1>
      <p class="lead">In drei Schritten startklar – ${step === 1 ? T("los geht's mit Schritt 1") : T`Schritt ${step} von 3`}.</p>
      <ol class="checklist">${list}</ol></div>`;
  } else {
    // Alles eingerichtet: keine Checkliste mehr, zuletzt benutzte Projekte zuerst – das ist der häufigste Weg
    const recent = st.recent_projects.slice(0, 6);
    $("setup").innerHTML = T`<div class="setup-inner">
      <h1>Woran möchtest du arbeiten?</h1>
      <p class="lead ready">${ic("check")} ${ollama ? T("Ollama läuft") : T("Modell-Server erreichbar")} · Modell <b>${esc(st.model || "")}</b>
        · <button class="link-btn" id="setupModels">ändern</button></p>
      <div class="recent recent-top"><b>Zuletzt verwendet</b>${recent.map((p) => `<button data-open="${esc(p)}">${ic("folder")}<span>${esc(p.split(/[\\/]/).filter(Boolean).pop() || p)}<small>${esc(p)}</small></span></button>`).join("")}</div>
      <h3 class="setup-sub">Oder</h3>
      ${body.replace(/<div class="recent">[\s\S]*$/, "")}</div>`;
    const sm = $("setupModels"); if (sm) sm.onclick = openModels;
  }
  const other = $("otherServer"); if (other) other.onclick = () => openSettings("server");
  const cf = $("chooseFolder"); if (cf) cf.onclick = chooseFolder;
  const fg = $("fromGithub"); if (fg) fg.onclick = githubPicker;
  const fc = $("freeChat"); if (fc) fc.onclick = startFreeChat;
  const np = $("newProject"); if (np) np.onclick = newProjectDialog;
  $("setup").querySelectorAll("[data-model]").forEach((b) => (b.onclick = () => pickProfile(b.dataset.model)));
  $("setup").querySelectorAll("[data-use]").forEach((b) => (b.onclick = () => useModel(b.dataset.use)));
  $("setup").querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openProject(b.dataset.open)));
  clearTimeout(setupTimer);
  if (step === 1) setupTimer = setTimeout(refresh, 2500);
}

// ---- Hinweis, wenn das Projekt ein sehr allgemeiner Ordner ist (Desktop, Downloads …) oder sehr viele Dateien hat
let broadKey = "";
function renderBroadHint() {
  const box = $("broadHint");
  const p = S && S.project;
  const show = view === "chat" && p && p.broad;
  if (!show) { box.hidden = true; broadKey = ""; return; }
  const key = `${p.path}|${p.broad.kind}`;
  if (key === broadKey && !box.hidden) return;          // nicht neu zeichnen – sonst geht eine angefangene Eingabe verloren
  broadKey = key;
  const what = p.broad.kind === "folder"
    ? T`Das ist ein sehr allgemeiner Ordner (${esc(p.broad.label)}).`
    : T`Dieser Ordner enthält sehr viele Dateien (${fmtNum(p.broad.files)}).`;
  box.innerHTML = T`<div class="bh-icon">${ic("folder")}</div><div class="bh-body">
      <div class="bh-text"><b>${what}</b> Besser: ein eigener Ordner pro Programm – dann arbeitet AI Code Assistant schneller und genauer.</div>
      <div class="bh-actions"><button class="btn small primary" id="bhNew">Neuen Projektordner anlegen …</button>
        <button class="btn small ghost" id="bhOk">Trotzdem hier arbeiten</button></div>
      <form class="bh-form" id="bhForm" hidden>
        <label for="bhName">Name des neuen Ordners in ${esc(p.name)}</label>
        <div class="bh-row"><input id="bhName" type="text" maxlength="100" placeholder="z. B. mein-rechner" autocomplete="off">
          <button class="btn small primary" type="submit">Anlegen und öffnen</button>
          <button class="btn small ghost" type="button" id="bhCancel">Abbrechen</button></div>
      </form></div>`;
  box.hidden = false;
  $("bhNew").onclick = () => { $("bhForm").hidden = false; $("bhName").focus(); };
  $("bhCancel").onclick = () => { $("bhForm").hidden = true; };
  $("bhOk").onclick = async () => {
    try { await api("/api/project/broad_ok", {}); await refresh(); } catch (e) { toast(e.message); }
  };
  $("bhForm").onsubmit = async (e) => {
    e.preventDefault();
    const name = $("bhName").value.trim();
    if (!name) return $("bhName").focus();
    try {
      await api("/api/project/subfolder", { name });
      resetChat();
      await refresh();
      toast(T`Projektordner „${name}“ angelegt und geöffnet.`);
    } catch (er) { toast(er.message); }
  };
}

// ---- Hinweis, wenn die Git-Einstellungen des Ordners Programme starten könnten: Git bleibt aus, bis der Nutzer zustimmt
let gitHintKey = "", gitHintShow = false;
function renderGitHint() {
  const box = $("gitHint"), k = S && S.project && S.project.git_karte;
  const show = view === "chat" && k && (!k.ohne || gitHintShow);
  if (!show) { box.hidden = true; gitHintKey = ""; if (!k) gitHintShow = false; return; }
  if (gitHintKey === k.hash && !box.hidden) return;      // nicht neu zeichnen – sonst klappt die Liste wieder zu
  gitHintKey = k.hash;
  const rows = k.eintraege.map((e) => `<li><code>${klar(e.name)} = ${klar(e.wert)}</code>${e.ort ? ` <span class="muted">in ${klar(e.ort)}</span>` : ""}</li>`).join("");
  box.innerHTML = T`<div class="bh-icon">${ic("shield")}</div><div class="bh-body">
      <div class="bh-text"><b>${k.unterordner ? T("Ein Unterordner bleibt bei Git außen vor.") : T("Git ist für diesen Ordner ausgeschaltet.")}</b>
        Seine Git-Einstellungen können Programme starten oder Verbindungen umlenken. Das ist bei heruntergeladenen Ordnern ein Risiko. Alles andere funktioniert wie gewohnt.</div>
      <ul class="commit-files git-hint-list">${rows}</ul>
      <div class="bh-text">${k.fehlt ? T`<b>${fmtNum(k.fehlt)} weitere Einträge passen nicht in die Anzeige.</b> Deshalb kannst du diesem Ordner hier nicht vertrauen.`
        : T`${k.eintraege.length > 5 ? T`Es sind ${fmtNum(k.eintraege.length)} Einträge, zum Lesen im Feld nach unten scrollen. ` : ""}Nur vertrauen, wenn du sie kennst. Ändern sie sich, fragt AI Code Assistant wieder.`}</div>
      <div class="bh-actions"><button class="btn small primary" id="ghOhne">Ohne Git arbeiten</button>
        ${k.fehlt ? "" : T('<button class="btn small ghost" id="ghVertrauen">Diesem Ordner vertrauen</button>')}</div></div>`;
  box.hidden = false;
  const send = async (answer) => {
    try { await api("/api/project/git_trust", { hash: k.hash, answer }); gitHintShow = false; } catch (e) { toast(e.message); }
    gitHintKey = "";
    await refresh();
  };
  $("ghOhne").onclick = () => send("ohne");
  if ($("ghVertrauen")) $("ghVertrauen").onclick = () => send("ja");
}

// „Ohne Projekt“: der Server öffnet dafür einen leeren Arbeitsordner
async function startFreeChat() {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  try {
    await api("/api/project/none", {});
    resetChat();
    await refresh();
    $("input").focus();
  } catch (e) { toast(e.message); }
}

async function pickProfile(model) {
  const installed = S.models.map((m) => m.name);
  if (installed.includes(model) || installed.includes(model + ":latest")) return useModel(model);
  try { await api("/api/pull", { model }); await refresh(); } catch (e) { toast(e.message); }
}

async function useModel(model) {
  const prof = S.profiles.find((p) => p.model === model || p.model + ":latest" === model);
  const upd = { model };
  if (prof && S.settings.ctx_auto === false) upd.num_ctx = prof.num_ctx;
  await api("/api/settings", upd);
  await refresh();
}

// onPick: was mit dem gewählten Ordner passiert (Standard: als Projekt öffnen)
async function chooseFolder(onPick) {
  const pick = typeof onPick === "function" ? onPick : openProject;
  if (window.pywebview && window.pywebview.api && window.pywebview.api.choose_folder) {
    const p = await window.pywebview.api.choose_folder();
    if (p) pick(p);
    return;
  }
  folderBrowser("", pick);
}

// Ordner für neue und von GitHub geholte Projekte ändern; danach after() aufrufen
function changeProjectsDir(after) {
  chooseFolder(async (p) => {
    try { await api("/api/projects_dir", { path: p }); await refresh(); toast(T("Neue Projekte landen jetzt in ") + p); }
    catch (e) { toast(e.message); }
    if (after) after();
  });
}

function newProjectDialog() {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  openModal(T`<h2>Neues leeres Projekt</h2>
    <p class="explain">Legt einen neuen, leeren Ordner auf diesem PC an und öffnet ihn. Danach beschreibst du einfach,
      was AI Code Assistant bauen soll.</p>
    <div class="form-row"><label for="npName">Name des Projekts</label>
      <input id="npName" class="set-input" placeholder="z. B. Haushaltsbuch" autocomplete="off"></div>
    <div class="form-help">Wird angelegt in <code>${esc(S.projects_dir || "")}</code> ·
      <a href="#" id="npDir">anderen Ort wählen</a></div>
    <div class="modal-actions"><button class="btn" id="npCancel">Abbrechen</button>
      <button class="btn primary" id="npCreate">Anlegen und öffnen</button></div>`);
  const go = async () => {
    const name = $("npName").value.trim();
    if (!name) return $("npName").focus();
    try { await api("/api/project/new", { name }); closeModal(); resetChat(); await refresh(); toast(T`Projekt „${name}“ angelegt.`); }
    catch (e) { toast(e.message, 6000); }
  };
  $("npCreate").onclick = go;
  $("npName").onkeydown = (e) => { if (e.key === "Enter") go(); };
  $("npCancel").onclick = closeModal;
  $("npDir").onclick = (e) => { e.preventDefault(); changeProjectsDir(newProjectDialog); };
  $("npName").focus();
}

async function openProject(path) {
  try {
    await api("/api/project", { path });
    closeModal();
    resetChat();
    await refresh();
  } catch (e) { toast(e.message); }
}

// ---------------- Ordnerauswahl im Fenster (Ausweichlösung ohne natives Fenster)
async function folderBrowser(path = "", pick = openProject) {
  let d;
  try { d = await api("/api/browse?path=" + encodeURIComponent(path)); } catch (e) { return toast(e.message); }
  const asProject = pick === openProject;
  openModal(T`<h2>${asProject ? T("Projektordner wählen") : T("Ordner wählen")}</h2>
    <div class="browser-path"><input id="bpPath" aria-label="Pfad des Ordners" value="${esc(d.path)}" placeholder="Pfad eingeben">
      <button class="btn" id="bpGo">Öffnen</button></div>
    <div class="dir-list">
      ${d.parent !== null ? T`<button data-dir="${esc(d.parent)}">⬆ <span>übergeordneter Ordner</span></button>` : ""}
      ${d.dirs.map((x) => `<button data-dir="${esc(x.path)}">${ic("folder")} <span>${esc(x.name)}</span>${x.git ? ' <span class="badge">git</span>' : ""}</button>`).join("") || T('<div class="explain" style="padding:10px">keine Unterordner</div>')}
    </div>
    <div class="modal-actions"><button class="btn" id="bpCancel">Abbrechen</button>
      <button class="btn primary" id="bpChoose" ${d.path ? "" : "disabled"}>${asProject ? T("Diesen Ordner öffnen") : T("Diesen Ordner wählen")}</button></div>`);
  $("modalCard").querySelectorAll("[data-dir]").forEach((b) => (b.onclick = () => folderBrowser(b.dataset.dir, pick)));
  $("bpGo").onclick = () => folderBrowser($("bpPath").value, pick);
  $("bpPath").onkeydown = (e) => { if (e.key === "Enter") folderBrowser($("bpPath").value, pick); };
  $("bpCancel").onclick = closeModal;
  $("bpChoose").onclick = () => pick(d.path);
}

// Geänderte Zeilen; eine Null sagt nichts und entfällt
const plusMinus = (a, r) => [a || !r ? `<span class="plus">+${a}</span>` : "", r ? `<span class="minus">−${r}</span>` : ""].filter(Boolean).join(" ");

// ---------------- Dialoge
let modalFrom = null, modalWarned = 0;
function openModal(html) {
  if ($("modal").hidden) modalFrom = document.activeElement;
  const c = $("modalCard");
  c.innerHTML = html;
  $("modal").hidden = false;
  const h = c.querySelector("h2");
  c.setAttribute("aria-label", h ? h.textContent : "Dialog");
  if (!c.contains(document.activeElement)) c.focus({ preventScroll: true });
}
function closeModal() {
  if ($("modal").hidden) return;
  $("modal").hidden = true;
  $("modalCard").classList.remove("wide", "shot", "mehrere");
  if (toast._warnung) $("toast").hidden = true;         // „Noch nicht gespeichert“ gilt nicht mehr
  toast._warnung = false;
  // Aus einem Menü geöffnet: Der Eintrag ist weg, sein Knopf nicht
  const ziel = [modalFrom, popVon, $("input")].find((x) => x && x !== document.body && x.isConnected && x.getClientRects().length);
  if (ziel) ziel.focus({ preventScroll: true });
  modalFrom = null;
}
// Esc, × und Klick daneben: geschriebenen Text nicht beim ersten Mal wegwerfen
function dismissModal() {
  if ($("modal").hidden) return true;
  const dirty = [...$("modalCard").querySelectorAll("textarea")].some((t) => !t.readOnly && t.value !== t.defaultValue && t.value.trim());
  if (dirty && Date.now() - modalWarned > 4000) {
    modalWarned = Date.now();
    toast(T("Noch nicht gespeichert. Zum Verwerfen noch einmal schließen."));
    toast._warnung = true;
    return false;
  }
  modalWarned = 0;
  closeModal();
  return true;
}
$("modal").addEventListener("mousedown", (e) => { if (!e.target.closest(".modal-box")) dismissModal(); });
$("modalX").onclick = dismissModal;
const fokusHalten = (box) => (e) => {      // Tab bleibt im Dialog
  if (e.key !== "Tab") return;
  const f = [...$(box).querySelectorAll("button, a[href], input, select, textarea, summary, [tabindex='0']")]
    .filter((x) => !x.disabled && x.getClientRects().length);
  if (!f.length) return;
  const a = document.activeElement, first = f[0], last = f[f.length - 1];
  if (e.shiftKey ? a === first || a === $("modalCard") || a === $("drawer") : a === last) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
};
$("modal").addEventListener("keydown", fokusHalten("modal"));
$("drawer").addEventListener("keydown", fokusHalten("drawer"));
let drawerFrom = null;
function closeDrawer() {
  if ($("drawer").hidden) return;
  $("drawer").hidden = $("drawerBackdrop").hidden = true;
  if (drawerFrom && drawerFrom.isConnected) drawerFrom.focus({ preventScroll: true });
}
$("drawerBackdrop").onclick = closeDrawer;
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    const offen = [...document.querySelectorAll(".pop-menu, .model-menu, .sb-pop")].some((m) => !m.hidden);
    if (offen) { closePops(); if (popVon && popVon.isConnected) popVon.focus({ preventScroll: true }); return; }
    if (!$("modal").hidden) return void dismissModal();
    closeDrawer();
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") { e.preventDefault(); $("newChatBtn").click(); }
});
document.addEventListener("click", (e) => {
  if (!e.target.closest(".sb-pop, .sb-more, .pop-menu, #modelMenu, #modelBtn")) closePops();
});

// ---------------- Updates
const UPDATE_TEXT = {
  idle: "", checking: T("Suche nach Updates …"), current: T("AI Code Assistant ist aktuell."),
  available: T("Eine neue Version ist verfügbar."), installing: T("Update wird installiert …"),
  installed: T("Update installiert – aktiv nach einem Neustart."),
  loading: T("Installationsprogramm wird geladen und geprüft …"), closing: T("AI Code Assistant wird beendet …"),
};
const INSTALLER_KNOPF = () => T("Installieren und neu starten");
const installerStarten = () => api("/api/update/installer", {}).catch((e) => toast(e.message));

// Ohne fertigen Bau gibt es keinen Entwurf. bau.version fehlt, wenn GitHub die Nummer nicht nennt.
const bauText = (b) => b.version
  ? (b.abgebrochen ? T`Der Bau von Version <b>${esc(b.version)}</b> wurde abgebrochen.` : T`Der Bau von Version <b>${esc(b.version)}</b> ist gescheitert.`)
  : (b.abgebrochen ? T("Der Bau der neuen Version wurde abgebrochen.") : T("Der Bau der neuen Version ist gescheitert."));

function renderUpdate() {
  const u = S && S.update;
  const bar = $("updateBar");
  if (!u) return (bar.hidden = true);
  if (u.status === "installed") {
    bar.innerHTML = T`<span>AI Code Assistant wurde auf Version <b>${esc(u.latest)}</b> aktualisiert.</span>
      <button class="btn primary" id="uRestart">Jetzt neu starten</button>`;
  } else if (u.status === "available") {
    bar.innerHTML = T`<span>Version <b>${esc(u.latest)}</b> ist verfügbar (du hast ${esc(u.current)}).</span>
      <button class="btn primary" id="uInstall">Installieren</button>`;
  } else if (u.status === "installer") {
    bar.innerHTML = `<span>${installerText(u)}${u.message ? " " + esc(u.message) : ""}</span>
      <button class="btn primary" id="uSetup">${INSTALLER_KNOPF()}</button>`;
  } else if (u.status === "loading") {
    bar.innerHTML = `<span>${UPDATE_TEXT.loading}</span>`;
  } else if (u.status === "installing") {
    bar.innerHTML = T`<span>Update auf Version ${esc(u.latest || "")} wird installiert …</span>`;
  } else if (u.freigabe) {                    // nur beim Herausgeber
    bar.innerHTML = T`<span>Version <b>${esc(u.freigabe)}</b> wartet auf deine Freigabe.</span>
      <button class="btn primary" id="uFreigabe">Ansehen</button>`;
  } else if (u.bau) {
    bar.innerHTML = `<span>${bauText(u.bau)}</span>
      <button class="btn" id="uBau">${T("Auf GitHub ansehen")}</button>`;
  } else {
    return (bar.hidden = true);
  }
  bar.hidden = false;
  if ($("uRestart")) $("uRestart").onclick = restartApp;
  if ($("uSetup")) $("uSetup").onclick = installerStarten;
  if ($("uFreigabe")) $("uFreigabe").onclick = () => openSettings("updates");
  if ($("uBau")) $("uBau").onclick = () => openUrl(u.bau.url);
  if ($("uInstall")) $("uInstall").onclick = () => api("/api/update/install", {}).catch((e) => toast(e.message));
}

function onUpdateEvent(ev) {
  if (!S) return;
  S.update = { ...S.update, ...ev };
  for (const k of ["latest", "message", "fehlt"]) if (!(k in ev)) delete S.update[k];
  if (ev.status === "closing") return neustartSeite(T("AI Code Assistant wird aktualisiert …"),
    T("Die Installation dauert etwa eine Minute. Danach öffnet sich das neue Fenster. Dieses Fenster kann geschlossen werden."));
  renderUpdate();
  const box = $("updBox");
  if (box) box.innerHTML = updateStatusHtml();
  const acts = $("updActions");
  if (acts) { acts.innerHTML = updateActionsHtml(); bindUpdateActions(); }
}

// Neustart direkt im Einstellungsfenster anbieten – ohne erst den Dialog schließen zu müssen
function updateActionsHtml() {
  const u = (S && S.update) || {};
  if (u.status === "installer") return ` <button class="btn primary" id="sSetup">${INSTALLER_KNOPF()}</button>`;
  return u.status === "installed" ? T` <button class="btn primary" id="sRestart">Jetzt neu starten</button>` : "";
}
function bindUpdateActions() {
  if ($("sSetup")) $("sSetup").onclick = installerStarten;
  if ($("sRestart")) $("sRestart").onclick = () => { closeModal(); restartApp(); };
}

const installerText = (u) => T`Version <b>${esc(u.latest)}</b> braucht ${esc((u.fehlt || []).join(", "))}. Das bringt nur das Installationsprogramm mit. AI Code Assistant lädt es, beendet sich und startet danach neu. Einstellungen und Chats bleiben.`;

function updateStatusHtml() {
  const u = S.update || {};
  let t = UPDATE_TEXT[u.status] || "";
  if (u.status === "current" && u.latest) t = T`AI Code Assistant ist aktuell (Version ${esc(u.latest)}).`;
  if (u.status === "available") t = T`Version ${esc(u.latest)} ist verfügbar.`;
  if (u.status === "installed") t = T`Version ${esc(u.latest)} installiert – aktiv nach einem Neustart.`;
  if (u.status === "installer") t = installerText(u);
  if (u.message) t = (u.status === "installer" ? t + " " : "") + esc(u.message);
  return T`<b>Installiert:</b> Version ${esc(u.current)}${t ? " · " + t : ""}`;
}

// Versionen freigeben: Der Server meldet „darf“ nur, wenn das GitHub-Konto in das Update-Repository schreiben darf.
// Alle anderen sehen hier nichts.
async function fillFreigabe(daten) {
  const box = $("freigabeBox");
  let d = daten;
  if (!d && S.update && S.update.token_set) d = await api("/api/freigabe", {}).catch(() => null);
  if (!box || !box.isConnected) return;
  if (!d || !d.darf) { box.innerHTML = ""; return; }
  const e = d.entwurf, bereit = d.bekannt && e && !e.fehler;
  const schluessel = !d.schluessel ? T`
      <div class="set-help">${d.aktiv ? T("Auf diesem Rechner liegt kein Freigabe-Schlüssel. Stelle ihn mit deinem Sicherungscode wieder her.")
        : T("Mit einem Schlüssel auf diesem PC unterschreibst du jede Version. AICA installiert dann nur noch Versionen, die du freigegeben hast.")}</div>
      <div class="set-line">${d.aktiv ? "" : T`<button class="btn primary" id="fgAnlegen">Schlüssel anlegen</button>`}
        <input class="set-input" id="fgCode" placeholder="${T("Sicherungscode")}" autocomplete="off" spellcheck="false">
        <button class="btn" id="fgHolen">Wiederherstellen</button></div>`
    : T`${d.fehler ? `<div class="mcp-err">${esc(d.fehler)}</div>
        <div class="set-line"><input class="set-input" id="fgCode" placeholder="${T("Sicherungscode")}" autocomplete="off" spellcheck="false">
        <button class="btn" id="fgHolen">${T("Wiederherstellen")}</button></div>` : T`
      <div class="set-help">${d.bekannt ? T("Dein Schlüssel ist aktiv. AICA installiert nur Versionen, die du freigegeben hast.")
        : T("Dein Schlüssel ist angelegt, aber noch nicht aktiv. Sichere zuerst den Sicherungscode und gib dann den öffentlichen Schlüssel weiter, damit er in die nächste Version kommt.")}</div>
      <div class="set-line"><button class="btn" id="fgSichern">Sicherungscode zeigen</button>
        <button class="btn" id="fgOeff">Öffentlichen Schlüssel kopieren</button></div>
      <div id="fgCodeBox"></div>`}`;
  const bau = d.bau ? `<div class="mcp-err">${bauText(d.bau)} ${T("Deshalb gibt es dafür keinen Entwurf zum Freigeben.")}</div>
      <div class="set-line"><button class="btn" id="fgBau">${T("Lauf auf GitHub ansehen")}</button></div>` : "";
  const entwurf = !e ? T`<div class="set-help">Zurzeit wartet keine Version auf eine Freigabe.</div>` : T`
      <div class="set-label">Version ${esc(e.version)} wartet</div>
      ${e.fehler ? `<div class="mcp-err">${esc(e.fehler)}</div>` : T`
      <div class="set-help">Der Entwurf passt zum Quelltext auf GitHub. Er enthält ${e.anzahl} Änderungen seit ${esc(e.seit)}. Gib ihn nur frei, wenn du sie alle kennst. Beim Installationsprogramm vergleicht die App nur die Prüfsumme im Entwurf, nicht den Quelltext.</div>
      <ul class="set-help">${e.aenderungen.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
      <div class="set-line"><button class="btn" id="fgAnsehen">Auf GitHub ansehen</button>
        ${bereit ? T`<button class="btn primary" id="fgFrei">Unterschreiben und veröffentlichen</button>` : ""}</div>`}`;
  box.innerHTML = T`<div class="mcp-card"><div class="mcp-head"><b>Versionen freigeben</b></div>${schluessel}${bau}${entwurf}</div>`;

  const sende = (was, body) => api("/api/freigabe/" + was, body || {}).catch((er) => { toast(er.message); return null; });
  const an = (id, f) => { if ($(id)) $(id).onclick = f; };
  an("fgAnlegen", async () => { const r = await sende("anlegen"); if (r) { await fillFreigabe(r); zeigeSicherungscode(); } });
  an("fgHolen", async () => { const r = await sende("wiederherstellen", { code: $("fgCode").value }); if (r) fillFreigabe(r); });
  an("fgSichern", zeigeSicherungscode);
  an("fgOeff", () => navigator.clipboard.writeText(d.oeffentlich).then(() => toast(T("Öffentlicher Schlüssel kopiert.")), () => toast(d.oeffentlich)));
  an("fgBau", () => openUrl(d.bau.url));
  an("fgAnsehen", () => openUrl(e.url));
  an("fgFrei", async () => {
    $("fgFrei").disabled = true;
    const r = await sende("freigeben", { version: e.version, commit: e.commit, pruefwert: e.pruefwert });
    if (r) toast(T`Version ${r.version} ist veröffentlicht.`);
    fillFreigabe();
  });
}

async function zeigeSicherungscode() {
  const r = await api("/api/freigabe/sicherungscode", {}).catch((er) => { toast(er.message); return null; });
  const box = $("fgCodeBox");
  if (!r || !box) return;
  box.innerHTML = T`<div class="set-help">Bewahre diesen Code sicher auf, am besten in einem Passwortmanager und nicht nur auf diesem PC. Geht der PC kaputt, stellst du damit den Schlüssel auf einem anderen wieder her. Ohne ihn bekommen deine Nutzer keine Updates mehr. Zeig ihn niemandem.</div>
    <div class="mcp-cmd"><code style="user-select:all;overflow-wrap:anywhere">${esc(r.code)}</code></div>
    <div class="set-line"><button class="btn" id="fgKopieren">Sicherungscode kopieren</button></div>`;
  $("fgKopieren").onclick = () => navigator.clipboard.writeText(r.code).then(() => toast(T("Sicherungscode kopiert.")), () => toast(T("Bitte von Hand markieren und kopieren.")));
}

async function restartApp() {
  try {
    await api("/api/restart", {});
  } catch (e) { return toast(e.message); }
  neustartSeite(T("AI Code Assistant startet neu …"), T("Gleich öffnet sich das neue Fenster. Dieses Fenster kann geschlossen werden."));
}

function neustartSeite(titel, text) {
  document.body.innerHTML = `<div class="restart-note"><img src="/logo.svg" width="40" height="40" alt=""><h2>${titel}</h2><p>${text}</p></div>`;
  setTimeout(() => window.close(), 2500);
}

// ---------------- GitHub
const openUrl = (url) => api("/api/open_url", { url }).catch((e) => toast(e.message));

// Wie api(), aber bei Rückfragen (ok:false mit need) bleiben need/findings am Fehler hängen
async function ghApi(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "X-Kern-Token": TOKEN, "Content-Type": "application/json" },
                                body: JSON.stringify(body || {}) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok || data.ok === false) { const e = new Error(data.error || T`Fehler ${r.status}`); e.data = data; throw e; }
  return data;
}

function ghFindingsHtml(list) {
  return `<ul class="gh-findings">${list.map((f) => `<li><div><code>${klar(f.file)}${f.line ? ":" + f.line : ""}</code>
      <b>${klar(f.kind)}</b> <span class="muted">${klar(f.preview)}</span></div>
      <div class="gh-where">${(f.where || []).includes("datei") ? T`<span class="gh-tag">in den Dateien</span>` : ""}
      ${(f.where || []).includes("geschichte") ? T`<span class="gh-tag">in der Geschichte${f.commit ? ` (Commit ${klar(f.commit)})` : ""}</span>` : ""}</div></li>`).join("")}</ul>`;
}

// Rückfrage im GitHub-Fenster (statt eines Browser-Dialogs): zeigt Text und ggf. Fundstellen, liefert true/false
function ghAsk(box, { title, text, findings, yes, no = T("Abbrechen") }) {
  return new Promise((resolve) => {
    box.innerHTML = `<div class="gh-ask"><div class="gh-ask-title">${ic("alert")} ${esc(title)}</div>
      <div class="gh-ask-text">${text}</div>${findings && findings.length ? ghFindingsHtml(findings) : ""}
      <div class="card-actions"><button class="btn" id="ghAskNo">${esc(no)}</button>
        <button class="btn danger" id="ghAskYes">${esc(yes)}</button></div></div>`;
    $("ghAskNo").onclick = () => resolve(false);
    $("ghAskYes").onclick = () => resolve(true);
    $("ghAskNo").focus();
  });
}

const GH_SECRETS_TEXT = T`Schlüssel und Passwörter in einem öffentlichen Repository kann jeder finden und missbrauchen.
  <b>Besser:</b> Werte aus dem Code entfernen (z. B. in eine <code>.env</code>-Datei, die nicht hochgeladen wird) und
  Schlüssel, die schon in der Geschichte stehen, beim Anbieter sperren und neu erstellen. Nur wenn du sicher bist,
  dass es keine echten Zugangsdaten sind: trotzdem hochladen.`;

// Führt eine GitHub-Aktion aus und fragt bei Bedarf nach (Zugangsdaten, öffentliches Ziel, Überschreiben).
// Liefert das Ergebnis oder null, wenn der Nutzer abgebrochen hat.
async function ghConfirmed(box, call) {
  const flags = {};
  for (let i = 0; i < 5; i++) {
    try { return await call(flags); }
    catch (e) {
      const d = e.data || {};
      let ok = false;
      if (d.need === "secrets" && !flags.secrets_ok) {
        const n = (d.findings || []).length;
        ok = await ghAsk(box, { title: T`Mögliche Zugangsdaten gefunden (${n} Fundstelle${n === 1 ? "" : "n"})`, text: GH_SECRETS_TEXT,
                                findings: d.findings, yes: T("Trotzdem hochladen"), no: T("Abbrechen und prüfen") });
        flags.secrets_ok = true;
      } else if (d.need === "public" && !flags.public_ok) {
        ok = await ghAsk(box, { title: T("Das Ziel-Repository ist ÖFFENTLICH"),
          text: T`<b>${esc((d.info && d.info.target) || "")}</b> ist für alle sichtbar: Jeder kann danach den Code
            <b>und die komplette Geschichte</b> (alle früheren Stände) ansehen und herunterladen. Wirklich dorthin umziehen?`,
          yes: T("Ja, öffentlich umziehen") });
        flags.public_ok = true;
      } else if (d.need === "overwrite" && !flags.overwrite) {
        ok = await ghAsk(box, { title: T("Es gibt schon eine Lizenz"), text: esc(e.message), yes: T("Ersetzen") });
        flags.overwrite = true;
      } else if (d.need === "hooks" && !flags.hooks) {
        const h = d.info || {};
        const ja = await ghAsk(box, { title: T("Dieses Projekt hat eigene Git-Hooks"),
          text: T`Beim Speichern und Hochladen starten sie diese Programme aus <code>${esc(h.ordner || "")}</code>:
            <ul class="commit-files">${(h.befehle || []).map((b) => `<li><code>${klar(b)}</code></li>`).join("")}</ul>
            Kennst du das Projekt, lass sie mitlaufen. Ändern sie sich, wird wieder gefragt. Deinen GitHub-Schlüssel bekommen sie nie.`,
          yes: T("Mitlaufen lassen"), no: T("Ohne Hooks weiter") });
        flags.hooks = ja ? "ja" : "nein";
        ok = true;
      } else throw e;
      if (!ok) return null;
    }
  }
  return null;
}

function ghWhen(iso) {
  if (!iso) return "";
  const t = new Date(iso), min = Math.round((Date.now() - t) / 60000);
  if (isNaN(min)) return "";
  if (min < 1) return T("gerade eben");
  if (min < 60) return T`vor ${min} Min.`;
  if (min < 24 * 60) return T`vor ${Math.round(min / 60)} Std.`;
  return T`am ${t.toLocaleDateString(LOCALE)}`;
}

// Was für dieses Projekt auf GitHub ansteht (für Knopf oben, Umgebung und GitHub-Fenster)
function ghStatus() {
  const p = S && S.project, g = p && p.git, gh = (S && S.github) || {};
  const st = { connected: !!gh.connected, git: gh.git !== false, project: !!p, repo: g && g.github, remote: g && g.remote,
               isGit: !!g, changed: g ? g.changed : 0, ahead: g ? g.ahead || 0 : 0, behind: g ? g.behind || 0 : 0,
               branch: g && g.branch, base: (g && g.default_branch) || "main" };
  st.onFeature = !!(st.branch && st.branch !== st.base && st.remote);
  st.url = st.repo ? `https://github.com/${st.repo}` : null;
  st.toUpload = st.changed + st.ahead;
  return st;
}

// Dateien ohne Commit und Commits, die GitHub noch nicht hat, sind zweierlei: nie zusammenzählen
const ghOffen = (st) => [st.changed ? T`${st.changed} Datei${st.changed === 1 ? "" : "en"} ohne Commit` : "",
  st.ahead ? T`↑ ${st.ahead} Commit${st.ahead === 1 ? "" : "s"} nicht hochgeladen` : ""].filter(Boolean);

function renderGhChip() {
  const st = ghStatus();
  const seg = $("projectGh"), real = !!(S.project && !S.project.free);
  const badge = $("ghBadge"), parts = [];
  $("projectGhBtn").hidden = !real;
  if (!real) { seg.textContent = ""; badge.hidden = true; return; }
  // Zweiter Teil der Projekt-Anzeige: liegt der Ordner auch auf GitHub?
  seg.innerHTML = st.remote ? `${ic("repo")}<span>${esc(st.repo || "GitHub")}</span>` : T`<span class="muted">nicht auf GitHub</span>`;
  seg.classList.toggle("linked", !!st.remote);
  if (st.remote && st.changed) parts.push(`±${st.changed}`);
  if (st.remote && st.ahead) parts.push(`↑${st.ahead}`);
  if (st.remote && st.behind) parts.push(`↓${st.behind}`);
  badge.hidden = !parts.length; badge.textContent = parts.join(" ");
  $("projectGhBtn").title = !st.remote ? T("Dieses Projekt liegt nur auf diesem PC. Klicken für Details und GitHub.") : T`GitHub: ${st.repo || st.remote} · ${ghOffen(st).join(" · ") || T("alles hochgeladen")}${st.behind ? T` · ${st.behind} neue(r) Stand/Stände auf GitHub` : ""}\nKlicken für Details`;
}

function ghProjectHtml(st, checking) {
  if (!st.project) return T`<div class="form-help">Öffne ein Projekt, um es hochzuladen oder zu aktualisieren.</div>`;
  if (!st.remote) {
    const name = S.project.name.replace(/[^\w.-]+/g, "-");
    return T`<div class="gh-state">${ic("info")} „${esc(S.project.name)}“ liegt nur auf diesem PC.</div>
      <div class="form-help">Optional: als Repository in dein GitHub-Konto hochladen – als Sicherung oder zum Teilen.
        Gearbeitet wird weiter im Ordner auf diesem PC. Dateien wie <code>.env</code> oder Schlüsseldateien bleiben hier.</div>
      <div class="gh-publish-form" ${st.connected ? "" : "hidden"}>
        <label for="hubName">Name auf GitHub</label>
        <input id="hubName" value="${esc(name)}">
        <label class="check"><input type="checkbox" id="hubPrivate" checked> privat – nur du siehst es</label>
        <div><button class="btn primary" id="hubPublish" ${st.connected ? "" : "disabled"}>${ic("upload")} Auf GitHub veröffentlichen</button></div></div>`;
  }
  const lines = [];
  lines.push(st.changed ? T`<div class="gh-state warn">${ic("upload")} ${st.changed} geänderte Datei${st.changed === 1 ? "" : "en"} noch nicht hochgeladen</div>` : "");
  lines.push(st.ahead ? T`<div class="gh-state warn">${ic("upload")} ${st.ahead} gespeicherte${st.ahead === 1 ? "r Stand wartet" : " Stände warten"} aufs Hochladen</div>` : "");
  lines.push(st.behind ? T`<div class="gh-state warn">${ic("download")} ${st.behind} neue${st.behind === 1 ? "r Stand" : " Stände"} auf GitHub</div>` : "");
  if (!st.toUpload && !st.behind) lines.push(T`<div class="gh-state ok">${ic("check")} Alles auf dem neuesten Stand${checking ? T(" … (prüfe GitHub)") : ""}</div>`);
  else if (checking) lines.push(T`<div class="form-help">prüfe GitHub …</div>`);
  const prChoice = prefs.get(PR_KEY) !== "0";
  const branchBox = st.onFeature ? T`<div class="gh-branch">${ic("branch")} <div>Du arbeitest auf dem Zweig <b>${esc(st.branch)}</b>, nicht auf ${esc(st.base)}.
      ${hubPr ? T`<div><a href="#" data-url="${esc(hubPr.html_url)}">Pull-Request #${hubPr.number} ansehen</a> – dort prüfen und zusammenführen.</div>` : ""}</div>
      <button class="btn small" id="hubSwitch">Zurück zu ${esc(st.base)}</button></div>` : "";
  const merged = st.onFeature && !hubPr ? mergedNow(hubMerged) : null;
  const mergedBox = merged ? T`<div class="gh-branch">${ic("check")} <div>Pull-Request #${merged.number} ist zusammengeführt.</div>
      <button class="btn small primary" id="hubCleanup">Aufräumen</button></div>` : "";
  const target = st.onFeature
    ? T`<div class="form-help">Wird auf den Zweig <b>${esc(st.branch)}</b> hochgeladen.</div>
       ${hubPr ? "" : T`<label class="check"><input type="checkbox" id="hubAsPr" checked> Pull-Request erstellen</label>`}`
    : T`<div class="gh-choice">
        <label><input type="radio" name="hubMode" value="pr" ${prChoice ? "checked" : ""}> <span><span><b>Als Pull-Request</b> (empfohlen)</span><small>eigener Zweig, ${esc(st.base)} bleibt unverändert, bis du auf GitHub zusammenführst</small></span></label>
        <label><input type="radio" name="hubMode" value="direct" ${prChoice ? "" : "checked"}> <span><span><b>Direkt auf ${esc(st.base)}</b></span><small>schnell, ohne Prüfschritt</small></span></label></div>`;
  const push = (S.project.git && S.project.git.push) || [];
  return T`<div class="gh-repo">${ic("repo")} ${st.url ? `<a href="#" data-url="${esc(st.url)}">${esc(st.repo)}</a>` : esc(st.remote)}
      <span class="muted">· ${ic("branch")} ${esc(st.branch || "?")}</span></div>
    ${push.length ? T`<div class="gh-state warn">${ic("alert")} <div>Hochgeladen wird an eine andere Adresse als beim Abrufen: ${push.map((u) => `<b>${esc(u)}</b>`).join(", ")}</div></div>` : ""}
    ${mergedBox || branchBox}
    <div id="hubPr" class="pr-box">${prHtml()}</div>
    ${lines.join("")}
    ${st.changed ? T`<details class="env-details"><summary>Welche Dateien?</summary>${S.project.git.files.map((f) => `<div class="env-file">${esc(f)}</div>`).join("")}${st.changed > S.project.git.files.length ? T`<div class="form-help">… und ${st.changed - S.project.git.files.length} weitere</div>` : ""}</details>` : ""}
    <div id="hubCommit" class="gh-commit" hidden>
      <label for="hubMsg">Kurze Beschreibung der Änderung</label>
      <input id="hubMsg" placeholder="z. B. Fehler bei der Fälligkeit behoben">
      ${target}
      ${S.settings.herkunft !== false ? T`<div class="form-help">Hat ein KI-Modell daran gearbeitet, steht darunter ein Hinweis auf AI Code Assistant und das Modell. Abschalten: Einstellungen → Git und GitHub.</div>` : ""}
      <div class="card-actions"><button class="btn primary" id="hubPushNow">${ic("upload")} Jetzt hochladen</button>
        <button class="btn ghost" id="hubPushCancel">Abbrechen</button></div></div>
    <div class="card-actions" id="hubActions">
      <button class="btn ${st.toUpload ? "primary" : ""}" id="hubPush" ${st.toUpload ? "" : "disabled"}>${ic("upload")} Hochladen</button>
      <button class="btn" id="hubPull">${ic("download")} Neuesten Stand holen</button>
      ${st.url ? T`<button class="btn ghost" data-url="${esc(st.url)}">${ic("external")} Auf GitHub ansehen</button>` : ""}
    </div>`;
}

let hubChecking = false, hubPr = null, hubMerged = null;
const PR_KEY = "aca.gh.pr";
function ghOtherHtml(st) {
  // „Anderes Repo öffnen“ steht im Abschnitt „Ort“ des Projekt-Fensters; hier bleibt nur der Umzug
  if (!(st.remote && st.connected)) return "";
  return T`<h3>Umziehen</h3>
    <div class="card-actions"><button class="btn" id="hubMove">${ic("repo")} Projekt in ein anderes Repository umziehen …</button></div>
    <div id="hubMoveBox" class="gh-panel" hidden></div>`;
}

function renderGithubHub() {
  const st = ghStatus(), g = S.github || {};
  const box = $("hubBox");
  if (!box) return;
  // Das Konto selbst wird in den Einstellungen verwaltet – hier nur, mit welchem Konto gearbeitet wird
  const account = st.connected
    ? T`<div class="gh-acct">${g.user.avatar_url ? `<img src="${esc(g.user.avatar_url)}" alt="">` : ""}
        <span>Konto: <b>@${esc(g.user.login)}</b></span><button class="btn ghost small" id="hubAccount">ändern</button></div>`
    : T`<div class="gh-connect-cta">${ic("info")} <div><b>Kein GitHub-Konto verbunden.</b>
        <small>Nur nötig, wenn du das Projekt hochladen oder von GitHub holen willst. Anmelden geht in den Einstellungen.</small></div>
        <button class="btn" id="hubConnect">Zu den Einstellungen</button></div>`;
  box.innerHTML = T`${st.project ? ghProjectHtml(st, hubChecking) : ""}
    ${!st.git ? T`<div class="error">Git ist nicht installiert. Bitte <a href="#" data-url="https://git-scm.com/downloads">Git</a> installieren.</div>` : ""}
    ${account}
    ${st.project ? T`<details class="mg-more gh-more" data-key="gh-more"><summary>Mehr: ${[st.repo && st.connected ? T("Bau-Status") : "", T("Lizenz &amp; Sicherheit"), T("anderes Repository")].filter(Boolean).join(", ")}</summary>
      ${st.repo && st.connected ? T`<h3>Bau-Status</h3><div id="hubBuild">${ghBuildHtml()}</div>` : ""}
      <h3>Lizenz &amp; Sicherheit</h3>${ghLicenseHtml()}
      ${ghOtherHtml(st)}
    </details>` : ""}
    <div class="form-help hub-tip">Tipp: Das geht auch im Chat, z. B. „Lade die Änderungen auf GitHub hoch“.</div>`;
  box.querySelectorAll("details[data-key]").forEach((d) => {
    const k = "aca." + d.dataset.key;
    if (sessionStorage.getItem(k) === "1") d.open = true;
    d.ontoggle = () => sessionStorage.setItem(k, d.open ? "1" : "0");
  });
  box.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
  const on = (id, fn) => { if ($(id)) $(id).onclick = fn; };
  on("hubAccount", () => openSettings("github"));
  on("hubConnect", () => openSettings("github"));
  on("hubOpen", githubPicker);
  on("hubPush", () => { $("hubCommit").hidden = false; $("hubActions").hidden = true; $("hubMsg").focus(); });
  on("hubPushCancel", () => { $("hubCommit").hidden = true; $("hubActions").hidden = false; });
  if ($("hubMsg")) $("hubMsg").onkeydown = (e) => { if (e.key === "Enter") $("hubPushNow").click(); };
  bindPr();
  on("hubCleanup", () => ghRun($("hubCleanup"), T("Räume auf …"), cleanupBranch));
  on("hubSwitch", () => ghRun($("hubSwitch"), T("Wechsle …"), async () => {
    await api("/api/git/switch", { branch: ghStatus().base });
    hubPr = null;
    toast(T`Zurück auf ${ghStatus().base} – mit dem neuesten Stand von GitHub.`);
  }));
  on("hubPushNow", () => ghRun($("hubPushNow"), T("Lade hoch …"), async () => {
    const mode = document.querySelector('input[name="hubMode"]:checked');
    const asPr = mode ? mode.value === "pr" : !!($("hubAsPr") && $("hubAsPr").checked);
    if (mode) prefs.set(PR_KEY, asPr ? "1" : "0");
    const message = $("hubMsg").value;
    const r = await ghConfirmed($("hubBox"), (f) => ghApi("/api/git/push", { message, as_pr: asPr, ...f }));
    if (!r) return toast(T("Nicht hochgeladen. Deine Änderungen sind unverändert da."));
    if (r.result.pr) hubPr = r.result.pr;
    toast(r.result.pr ? T`Hochgeladen – Pull-Request #${r.result.pr.number} ist bereit zum Prüfen.`
      : r.result.committed ? T`${r.result.committed} Datei(en) hochgeladen.` : T("Hochgeladen."));
    if (r.result.pr_error) toast(T`Hochgeladen, aber der Pull-Request konnte nicht angelegt werden: ${r.result.pr_error}`, 9000);
    if (r.result.skipped && r.result.skipped.length) toast(T`Nicht hochgeladen (Zugangsdaten oder gesperrter Ordner): ${r.result.skipped.join(", ")}`, 8000);
  }));
  on("hubPull", () => ghRun($("hubPull"), T("Hole …"), async () => {
    const r = await api("/api/git/pull", {});
    toast(r.result.updated ? T`Aktualisiert: ${r.result.count} Datei(en) geändert.` : T("Schon auf dem neuesten Stand."));
  }));
  on("hubPublish", () => ghRun($("hubPublish"), T("Lade hoch …"), async () => {
    const name = $("hubName").value.trim(), priv = $("hubPrivate").checked;
    if (!name) throw new Error(T("Bitte einen Namen angeben."));
    if (!priv && !confirm(T`Wirklich ein ÖFFENTLICHES Repository „${name}“ anlegen? Jeder kann den Code dann sehen.`)) return;
    const r = await ghConfirmed($("hubBox"), (f) => ghApi("/api/github/publish", { name, private: priv, ...f }));
    if (!r) return toast(T("Nicht veröffentlicht."));
    toast(T("Auf GitHub veröffentlicht."));
    if (r.repo.skipped && r.repo.skipped.length) toast(T`Nicht hochgeladen (Zugangsdaten oder gesperrter Ordner): ${r.repo.skipped.join(", ")}`, 8000);
  }));
  bindGhLicense();
  on("hubScan", () => ghRun($("hubScan"), T("Prüfe …"), async () => {
    const r = (await ghApi("/api/github/scan", {})).result;
    if (!r.findings.length) return toast(T`Keine Zugangsdaten gefunden (${r.scanned_files} Dateien, ${r.scanned_blobs} gespeicherte Versionen geprüft).`, 6000);
    await ghAsk($("hubBox"), { title: T`Mögliche Zugangsdaten gefunden (${r.total} Fundstelle${r.total === 1 ? "" : "n"})`,
      text: T`Geprüft: ${r.scanned_files} Dateien und ${r.scanned_blobs} gespeicherte Versionen aus der Geschichte.
        Vor dem Hochladen in ein öffentliches Repository fragt AI Code Assistant deshalb nach.`,
      findings: r.findings, yes: T("Verstanden"), no: T("Schließen") });
  }));
  on("hubMove", ghMoveForm);
}

// ---- Bau-Status (letzter GitHub-Actions-Lauf, neuestes Release)
let hubOverview = null, hubOverviewLoading = false;
function ghBuildHtml() {
  if (hubOverviewLoading && !hubOverview) return T`<div class="form-help">lade …</div>`;
  const o = hubOverview;
  if (!o) return `<div class="form-help">–</div>`;
  if (o.build_error) return T`<div class="gh-state warn">${ic("alert")} Bau-Status nicht abrufbar: ${esc(o.build_error)}</div>`;
  const b = o.build;
  if (!b) return `<div class="form-help">–</div>`;
  const run = b.run;
  const cls = !run ? "" : run.conclusion === "success" ? "ok" : run.status !== "completed" ? "" : ["failure", "timed_out", "startup_failure"].includes(run.conclusion) ? "bad" : "warn";
  const icon = !run ? "info" : run.conclusion === "success" ? "check" : run.status !== "completed" ? "retry" : cls === "bad" ? "x" : "alert";
  const runLine = run
    ? `<div class="gh-build ${cls}">${ic(icon)} <div><b>${esc(run.name)}: ${esc(run.text)}</b>
        <small>${esc([run.title, run.branch && T`Zweig ${run.branch}`, run.sha, ghWhen(run.time)].filter(Boolean).join(" · "))}</small></div>
        ${run.html_url ? T`<a href="#" data-url="${esc(run.html_url)}">ansehen</a>` : ""}</div>`
    : T`<div class="gh-build">${ic("info")} <div>Noch kein GitHub-Actions-Lauf.<small>Automatische Tests richtest du im Ordner <code>.github/workflows</code> ein.</small></div></div>`;
  const rel = b.release;
  const relLine = rel
    ? T`<div class="gh-build">${ic("download")} <div><b>Neuestes Release: ${esc(rel.tag)}</b>
        <small>${esc([rel.name !== rel.tag ? rel.name : "", rel.prerelease ? T("Vorabversion") : "", ghWhen(rel.time)].filter(Boolean).join(" · "))}</small></div>
        ${rel.html_url ? T`<a href="#" data-url="${esc(rel.html_url)}">ansehen</a>` : ""}</div>`
    : T`<div class="gh-build">${ic("download")} <div>Noch kein Release veröffentlicht.</div></div>`;
  return runLine + relLine;
}

async function loadGhOverview() {
  if (!S.project) return;
  hubOverviewLoading = true;
  try { hubOverview = await ghApi("/api/github/overview", {}); } catch (e) { hubOverview = { license: { file: null }, build_error: e.message }; }
  hubOverviewLoading = false;
  if (!$("hubBox") || $("hubBox").querySelector(".gh-ask")) return;
  if (!ghFormOpen()) return renderGithubHub();
  const b = $("hubBuild");                     // Formular offen: nur den Bau-Status nachtragen
  if (b) { b.innerHTML = ghBuildHtml(); b.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); })); }
}
const ghFormOpen = () => ($("hubLicBox") && !$("hubLicBox").hidden) || ($("hubMoveBox") && !$("hubMoveBox").hidden)
  || ($("hubCommit") && !$("hubCommit").hidden);

// ---- Lizenz
function ghLicenseHtml() {
  const lic = hubOverview && hubOverview.license;
  const line = !lic ? T`<div class="form-help">prüfe Lizenz …</div>`
    : lic.file ? T`<div class="gh-state ok">${ic("check")} Lizenz: ${esc(lic.titel)} <span class="muted">(${esc(lic.file)}${lic.holder ? ", " + esc(lic.year || "") + " " + esc(lic.holder) : ""})</span></div>`
    : T`<div class="gh-state warn">${ic("info")} Noch keine Lizenz. Ohne Lizenz darf niemand außer dir den Code nutzen – sag es lieber ausdrücklich.</div>`;
  const opts = (hubOverview && hubOverview.licenses) || {};
  return T`${line}
    <div class="card-actions"><button class="btn" id="hubLic">${ic("file")} ${lic && lic.file ? T("Lizenz ändern …") : T("Lizenz hinzufügen …")}</button>
      <button class="btn" id="hubScan">${ic("shield")} Auf Zugangsdaten prüfen</button></div>
    <div id="hubLicBox" class="gh-panel" hidden>
      <div class="gh-choice">${Object.entries(opts).map(([k, v]) => `<label><input type="radio" name="hubLicKind" value="${esc(k)}" ${lic && lic.kind === k ? "checked" : ""}>
        <span><span><b>${esc(v.titel)}</b></span><small>${esc(v.hinweis)}</small></span></label>`).join("")}</div>
      <div class="gh-lic-row"><label>Rechteinhaber<input id="hubLicName" placeholder="Vor- und Nachname oder Firma" autocomplete="name"></label>
        <label>Jahr<input id="hubLicYear" value="${new Date().getFullYear()}" inputmode="numeric" maxlength="11"></label></div>
      <div class="form-help">Wird als Datei <code>LICENSE</code> ins Projekt geschrieben (geprüfte Vorlage) und beim nächsten Hochladen mitgenommen.
        Keine Rechtsberatung – bei Fragen zu deinem Fall frag eine Fachperson.</div>
      <div class="card-actions"><button class="btn primary" id="hubLicSave">Lizenzdatei anlegen</button>
        <button class="btn ghost" id="hubLicCancel">Abbrechen</button></div></div>`;
}

function bindGhLicense() {
  const box = $("hubLicBox");
  if (!box) return;
  if ($("hubLic")) $("hubLic").onclick = () => { box.hidden = false; $("hubLic").disabled = true; $("hubLicName").focus(); };
  $("hubLicCancel").onclick = () => { box.hidden = true; $("hubLic").disabled = false; };
  $("hubLicSave").onclick = () => {
    const kind = (document.querySelector('input[name="hubLicKind"]:checked') || {}).value;
    const name = $("hubLicName").value.trim(), year = $("hubLicYear").value.trim();
    if (!kind) return toast(T("Bitte eine Lizenz auswählen."));
    if (!name) { $("hubLicName").focus(); return toast(T("Bitte den Rechteinhaber angeben (du selbst oder deine Firma).")); }
    ghSaveLicense(kind, name, year);
  };
}

function ghSaveLicense(kind, name, year) {
  return ghRun($("hubLicSave"), T("Lege an …"), async () => {
    const r = await ghConfirmed($("hubBox"), (f) => ghApi("/api/github/license", { kind, name, year, ...f }));
    if (!r) return;
    hubOverview = null;
    toast(T`Lizenz „${r.result.titel}“ als LICENSE angelegt – wird beim nächsten Hochladen mitgenommen.`, 6000);
    await loadGhOverview();
  });
}

// ---- Projekt umziehen
async function ghMoveForm() {
  const box = $("hubMoveBox"), st = ghStatus();
  box.hidden = false; $("hubMove").disabled = true;
  box.innerHTML = T`<div class="form-help">Lade deine Repositories …</div>`;
  let repos = [];
  try { repos = (await api("/api/github/repos")).repos; } catch (e) { box.innerHTML = `<div class="error">${esc(e.message)}</div>`; return; }
  const cands = repos.filter((r) => r.full_name !== st.repo);
  box.innerHTML = T`<div class="gh-ask-text">Kopiert das Projekt <b>mit kompletter Geschichte</b> (alle Zweige und Versionsmarken)
      in ein anderes, <b>leeres</b> Repository. Danach wird dorthin hochgeladen. Das bisherige Repository bleibt
      unverändert erhalten und heißt im Projekt künftig „alt“ – es wird nichts gelöscht oder archiviert.</div>
    <label class="gh-lic-row"><span>Ziel</span><select id="hubMoveTarget">
      <option value="">– Repository wählen –</option>
      ${cands.map((r) => `<option value="${esc(r.full_name)}">${esc(r.full_name)}${r.private ? T(" (privat)") : T(" (öffentlich)")}</option>`).join("")}</select></label>
    <div class="form-help">Noch kein leeres Repository? <a href="#" data-url="https://github.com/new">Auf GitHub neu anlegen</a>
      (ohne README, Lizenz oder .gitignore), dann dieses Fenster neu öffnen.</div>
    <div class="card-actions"><button class="btn primary" id="hubMoveGo" disabled>${ic("upload")} Umziehen</button>
      <button class="btn ghost" id="hubMoveCancel">Abbrechen</button></div>`;
  box.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
  $("hubMoveTarget").onchange = () => { $("hubMoveGo").disabled = !$("hubMoveTarget").value; };
  $("hubMoveCancel").onclick = () => { box.hidden = true; $("hubMove").disabled = false; };
  $("hubMoveGo").onclick = () => ghRun($("hubMoveGo"), T("Ziehe um …"), async () => {
    const target = $("hubMoveTarget").value;
    const r = await ghConfirmed($("hubBox"), (f) => ghApi("/api/github/move", { target, ...f }));
    if (!r) return toast(T("Nicht umgezogen. Es hat sich nichts geändert."));
    const m = r.result;
    hubPr = null; hubOverview = null;
    toast(T`Umgezogen nach ${m.target}: ${m.branches} Zweig(e)${m.tags ? T`, ${m.tags} Versionsmarke(n)` : ""}. Das alte Repository bleibt als „${m.old_remote}“ erhalten.${m.uncommitted ? T(" Offene Änderungen sind noch lokal – beim nächsten Hochladen gehen sie ins neue Repository.") : ""}`, 10000);
    loadGhOverview();
  });
}

async function ghRun(btn, label, fn) {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  const old = btn.innerHTML; btn.disabled = true; btn.textContent = label;
  try { await fn(); } catch (e) { toast(e.message, 9000); }
  await refresh();
  if ($("hubBox")) renderGithubHub(); else if (btn.isConnected) { btn.disabled = false; btn.innerHTML = old; }
}

// ---------------- Projekt-Fenster: Ort (Ordner auf dem PC) · GitHub (optionaler Anschluss)
function projOrtHtml() {
  const p = S.project, real = !!(p && !p.free);
  const recent = (S.settings.recent_projects || []).filter((x) => !real || x !== p.path).slice(0, 6);
  const here = real
    ? T`<div class="proj-where">${ic("folder")}<div><b>${esc(p.name)}</b><code>${esc(p.path)}</code>
         <small>Hier liest und ändert AI Code Assistant die Dateien.</small></div></div>`
    : T`<div class="gh-state">${ic("info")} Noch kein Projekt geöffnet. Ein Projekt ist immer ein Ordner auf diesem PC.</div>`;
  return T`${here}
    <div class="card-actions">
      ${real ? T`<button class="btn" id="pjReveal">${ic("external")} Im Explorer öffnen</button>` : ""}
      <button class="btn ${real ? "" : "primary"}" id="pjChoose">${ic("folder")} ${real ? T("Anderen Ordner öffnen …") : T("Ordner auf diesem PC öffnen …")}</button>
      <button class="btn" id="pjGithub">${ic("download")} Von GitHub holen …</button>
      <button class="btn ghost" id="pjNew">${ic("plus")} Neues leeres Projekt …</button></div>
    ${recent.length ? T`<details class="mg-more"><summary>Zuletzt benutzt (${recent.length})</summary><div class="recent">${recent.map((x) =>
      `<button data-open="${esc(x)}">${esc(x.split(/[\\/]/).filter(Boolean).pop() || x)}<small>${esc(x)}</small></button>`).join("")}</div></details>` : ""}`;
}

function bindProjectPanel() {
  const on = (id, fn) => { if ($(id)) $(id).onclick = fn; };
  on("pjReveal", () => api("/api/project/reveal", {}).catch((e) => toast(e.message)));
  on("pjChoose", chooseFolder);
  on("pjGithub", githubPicker);
  on("pjNew", newProjectDialog);
  $("modalCard").querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openProject(b.dataset.open)));
  if (busy) {
    $("modalCard").querySelectorAll("#pjChoose, #pjGithub, #pjNew, [data-open]").forEach((b) => {
      b.disabled = true; b.title = T("Geht, sobald AI Code Assistant mit dem Auftrag fertig ist.");
    });
    const o = $("pjOrt");
    if (o && !o.querySelector(".busy-note")) o.appendChild(el("div", "form-help busy-note",
      T("Während AI Code Assistant arbeitet, bleibt der Ordner gleich. Wechseln geht danach.")));
  }
}

async function openGithub(action) { return openProjectPanel(action); }

async function openProjectPanel(action) {
  if (!S) return;
  const real = !!(S.project && !S.project.free);
  openModal(T`<h2>Projekt</h2>
    <div class="proj-panel">
      <section><h3>${ic("folder")} Ort</h3><div id="pjOrt">${projOrtHtml()}</div></section>
      ${real ? `<section><h3>${ic("repo")} GitHub <small>optional</small></h3><div id="hubBox" class="gh-hub"></div></section>` : ""}
    </div>
    <div class="modal-actions"><button class="btn" id="hubClose">Schließen</button></div>`);
  $("modalCard").classList.add("wide");
  $("hubClose").onclick = closeModal;
  bindProjectPanel();
  if (!real) return;
  const st = ghStatus();
  hubChecking = st.connected && !!st.remote && action !== "push";
  hubOverview = null;
  renderGithubHub();
  loadGhOverview();
  if (action === "push" && $("hubPush") && !$("hubPush").disabled) $("hubPush").click();
  if (hubChecking) {
    try { const r = await api("/api/git/fetch", {}); hubPr = r.git.pr || null; hubMerged = mergedFrom(r.git); } catch (e) { /* offline o. Ä.: Stand ohne Abgleich zeigen */ }
    hubChecking = false;
    await refresh();
    if ($("hubBox") && !$("hubBox").querySelector(".gh-ask") && !ghFormOpen()) renderGithubHub();
  }
}

function githubSettingsHtml() {
  const g = S.github || {};
  if (g.connected) {
    const u = g.user;
    const proj = S.project;
    return T`<div class="gh-user">${u.avatar_url ? `<img src="${esc(u.avatar_url)}" alt="">` : ""}
        <div><b>${esc(u.name || u.login)}</b><small>verbunden als @${esc(u.login)}</small></div>
        <button class="btn" id="ghDisconnect">Trennen</button></div>
      ${g.limited_token ? T`<div class="error">Dieser Schlüssel sieht keine privaten Repos (bzw. nur ausgewählte).
        Für private Repos: <a href="#" data-url="${esc(g.token_url)}">neuen Schlüssel erstellen</a>, dann „Trennen“
        und den neuen Schlüssel einfügen.</div>` : ""}
      ${!g.git ? T`<div class="error">Git ist nicht installiert. Zum Herunterladen und Hochladen von Repositories wird es gebraucht:
        <a href="#" data-url="https://git-scm.com/downloads">Git</a></div>` : ""}
      <div class="form-help">AI Code Assistant kann jetzt deine Repositories auflisten, lesen, herunterladen und neue anlegen –
        auch im Chat, z. B. „Lade mein Repo xyz herunter“ oder „Erstelle ein privates Repo für dieses Projekt“.
        Neue Repositories legt AI Code Assistant nie ohne Rückfrage an.</div>
      <div class="form-help">Ein Projekt hochladen oder aktualisieren: oben auf den Projektnamen klicken → Abschnitt „GitHub“.</div>`;
  }
  const lg = g.login || {};
  const tokenSteps = T`<ol class="gh-steps">
      <li><button class="btn" id="ghToken">Schlüssel bei GitHub erstellen</button>
        <span class="form-help">öffnet GitHub mit den passenden Rechten (<i>repo</i>). Unten auf „Generate token“ klicken.</span></li>
      <li>Schlüssel kopieren und hier einfügen:
        <div class="gh-connect"><input id="ghTokenInput" aria-label="GitHub-Schlüssel" type="password" autocomplete="off" placeholder="ghp_… oder github_pat_…">
        <button class="btn primary" id="ghConnect">Verbinden</button></div></li>
    </ol>
    <div class="form-help">Der Schlüssel bleibt auf deinem Rechner (Datenordner des Programms) und wird nur an GitHub geschickt.</div>`;
  const loginBox = lg.state === "waiting"
    ? T`<div class="gh-login-code">
        <div class="form-help">Im Browser hat sich GitHub geöffnet. Gib dort diesen Code ein und bestätige mit „Authorize“:</div>
        <div class="gh-code" id="ghCode">${esc(lg.user_code)}</div>
        <div class="card-actions"><button class="btn" id="ghCopyCode">Code kopieren</button>
          <button class="btn" id="ghOpenLogin">GitHub erneut öffnen</button>
          <button class="btn ghost" id="ghLoginCancel">Abbrechen</button></div>
        <div class="form-help">Warte auf die Bestätigung bei GitHub …</div></div>`
    : T`${lg.state === "error" ? `<div class="error">${esc(lg.error)}</div>` : ""}
       <button class="btn primary gh-login-btn" id="ghLogin">${ic("repo")} Mit GitHub anmelden</button>
       <div class="form-help">Öffnet GitHub im Browser. Dort meldest du dich wie gewohnt an und bestätigst einen kurzen Code –
         keinen Schlüssel kopieren. AI Code Assistant bekommt Zugriff auf deine Repositories (auch private) und speichert ihn nur auf diesem Rechner.
         Widerrufen kannst du das jederzeit hier mit „Trennen“ oder bei GitHub unter Settings → Applications.</div>`;
  return T`${g.error ? `<div class="error">${esc(g.error)}</div>` : ""}
    <div class="form-help">Verbinde dein GitHub-Konto, damit AI Code Assistant deine Repositories lesen, herunterladen und neue anlegen kann.</div>
    ${g.login_available ? T`${loginBox}
      <details class="gh-alt"><summary>Stattdessen mit einem Zugangsschlüssel verbinden</summary>${tokenSteps}</details>` : tokenSteps}`;
}

function bindGithubSettings() {
  const box = $("ghBox");
  if (!box) return;
  box.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
  const rerender = async () => { await refresh(); if ($("ghBox")) { $("ghBox").innerHTML = githubSettingsHtml(); bindGithubSettings(); } };
  if ($("ghToken")) $("ghToken").onclick = () => openUrl(S.github.token_url);
  if ($("ghLogin")) $("ghLogin").onclick = async () => {
    const btn = $("ghLogin"); btn.disabled = true; btn.textContent = T("Verbinde mit GitHub …");
    try {
      const r = await api("/api/github/login", {});
      S.github.login = r;
      openUrl(r.verification_uri);
      try { await navigator.clipboard.writeText(r.user_code); toast(T("Code kopiert – bei GitHub einfügen.")); } catch (e) { /* egal */ }
    } catch (e) { toast(e.message, 8000); }
    rerender();
  };
  if ($("ghCopyCode")) $("ghCopyCode").onclick = async () => {
    try { await navigator.clipboard.writeText(S.github.login.user_code); toast(T("Code kopiert.")); }
    catch (e) { toast(T("Kopieren nicht möglich – bitte abtippen.")); }
  };
  if ($("ghOpenLogin")) $("ghOpenLogin").onclick = () => openUrl(S.github.login.verification_uri);
  if ($("ghLoginCancel")) $("ghLoginCancel").onclick = async () => { await api("/api/github/login/cancel", {}); rerender(); };
  if ($("ghConnect")) $("ghConnect").onclick = async () => {
    const btn = $("ghConnect"); btn.disabled = true; btn.textContent = T("Prüfe …");
    try {
      const r = await api("/api/github/connect", { token: $("ghTokenInput").value });
      toast(T`Mit GitHub verbunden: @${r.user.login}`);
    } catch (e) { toast(e.message, 6000); }
    rerender();
  };
  if ($("ghDisconnect")) $("ghDisconnect").onclick = async () => { await api("/api/github/disconnect", {}); rerender(); };
  if ($("ghPublish")) $("ghPublish").onclick = async () => {
    const name = $("ghRepoName").value.trim(), priv = $("ghPrivate").checked;
    if (!name) return toast(T("Bitte einen Namen angeben."));
    if (!confirm(T`Neues ${priv ? T("privates") : T("ÖFFENTLICHES")} GitHub-Repository „${name}“ anlegen und das Projekt hochladen?`)) return;
    const btn = $("ghPublish"); btn.disabled = true; btn.textContent = T("Lade hoch …");
    try {
      const r = await ghConfirmed(box, (f) => ghApi("/api/github/publish", { name, private: priv, ...f }));
      if (!r) { toast(T("Nicht veröffentlicht.")); return rerender(); }
      closeModal();
      showGithubCreated(r.repo.html_url, r.repo.skipped);
    } catch (e) { toast(e.message, 8000); if (box.querySelector(".gh-ask")) return rerender(); btn.disabled = false; btn.textContent = T("Als neues Repo hochladen"); }
  };
}

function showGithubCreated(url, skipped, turn) {
  const c = el("div", "card");
  c.innerHTML = T`<div class="card-title">${ic("check")} Auf GitHub hochgeladen</div>
    <div style="margin-top:6px"><a href="#" class="gh-link">${esc(url)}</a></div>
    ${skipped && skipped.length ? T`<div class="explain">Nicht hochgeladen (Zugangsdaten oder gesperrter Ordner): ${skipped.map(esc).join(", ")}</div>` : ""}`;
  c.querySelector(".gh-link").onclick = (e) => { e.preventDefault(); openUrl(url); };
  (turn ? turnCtx(turn).el : $("messages")).appendChild(c);
  scrollDown(true);
}

let holenNachAnmeldung = 0;           // angemeldet wird, um ein Projekt zu holen: danach geht es damit weiter
async function githubPicker() {
  if (!S.github || !S.github.connected) {
    openModal(T`<h2>Von GitHub öffnen</h2>
      <p>Dafür meldest du dich einmal mit deinem GitHub-Konto an. Danach wählst du hier das Projekt aus.</p>
      <div class="modal-actions"><button class="btn" id="ghpNein">Abbrechen</button><button class="btn primary" id="ghpJa">Bei GitHub anmelden …</button></div>`);
    $("ghpNein").onclick = closeModal;
    $("ghpJa").onclick = () => { holenNachAnmeldung = Date.now(); openSettings("github"); };
    $("ghpJa").focus();
    return;
  }
  openModal(T`<h2>Von GitHub öffnen</h2>
    <input id="ghFilter" aria-label="Repositories durchsuchen" class="gh-filter" placeholder="Suchen …">
    <div id="ghList" class="recent gh-list"><div class="explain">Lade Repositories …</div></div>
    <div class="form-help">Wird als Ordner auf diesem PC angelegt in <code>${esc(S.projects_dir || S.github.projects_dir)}</code>
      (gibt es ihn schon, wird er aktualisiert) und geöffnet. <a href="#" id="ghDestChange">Anderen Ort wählen</a></div>
    <div id="ghHint" class="form-help gh-hint" ${S.github.limited_token ? "" : "hidden"}>Private Repos fehlen?
      Dein GitHub-Schlüssel darf nur öffentliche oder einzelne ausgewählte Repos sehen.
      Erstelle einen neuen Schlüssel (Häkchen bei „repo“ ist schon gesetzt) und kopiere ihn. Dann unter Einstellungen → Git und GitHub
      auf „Trennen“ klicken und den neuen Schlüssel einfügen.
      <button class="btn small" id="ghNewToken">Neuen Schlüssel bei GitHub erstellen</button></div>
    <div class="modal-actions"><button class="btn" id="ghCancel">Abbrechen</button></div>`);
  $("ghCancel").onclick = closeModal;
  if ($("ghDestChange")) $("ghDestChange").onclick = (e) => { e.preventDefault(); changeProjectsDir(githubPicker); };
  const nt = $("ghNewToken");
  if (nt) nt.onclick = () => { openUrl(S.github.token_url); closeModal(); openSettings(); };
  let repos = [];
  try { repos = (await api("/api/github/repos")).repos; } catch (e) { $("ghList").innerHTML = `<div class="error">${esc(e.message)}</div>`; return; }
  if (!repos.some((r) => r.private)) $("ghHint").hidden = false;   // kein einziges privates Repo sichtbar
  const render = () => {
    const f = $("ghFilter").value.toLowerCase();
    const list = repos.filter((r) => r.full_name.toLowerCase().includes(f));
    $("ghList").innerHTML = list.map((r) => `<button data-repo="${esc(r.full_name)}">${esc(r.full_name)} ${r.private ? "🔒" : ""}
      <small>${esc(r.description || "")}</small></button>`).join("") || T`<div class="explain">Keine Treffer.</div>`;
    $("ghList").querySelectorAll("[data-repo]").forEach((b) => (b.onclick = async () => {
      $("ghList").innerHTML = T`<div class="explain">Lade ${esc(b.dataset.repo)} herunter …</div>`;
      try {
        await api("/api/github/open", { full_name: b.dataset.repo });
        closeModal(); resetChat(); await refresh();
      } catch (e) { toast(e.message, 8000); render(); }
    }));
  };
  $("ghFilter").oninput = render;
  render();
  $("ghFilter").focus();
}

// Seiten der Einstellungen, in Gruppen für die Navigation. Texte in der App nennen diese Namen („Einstellungen → Modell“).
const SETTINGS_NAV = [
  ["", [["allgemein", T("Allgemein"), "settings"], ["modell", T("Modell"), "cpu"], ["arbeitsweise", T("Arbeitsweise"), "list"],
    ["internet", T("Internet"), "globe"], ["github", T("Git und GitHub"), "branch"], ["sprachen", T("Programmiersprachen"), "code"]]],
  [T("Erweiterungen"), [["plugins", T("Plugins"), "puzzle"], ["skills", T("Skills"), "file"], ["rollen", T("Helfer-Rollen"), "search"], ["datenbank", T("Datenbank"), "database"], ["ssh", T("Server (SSH)"), "server"], ["mcp", T("MCP-Server"), "plug"], ["zugaenge", T("Anmeldedaten"), "key"]]],
  ["", [["info", T("Über und Hilfe"), "info"]]],
];
const SETTINGS_PAGES = SETTINGS_NAV.flatMap(([, pages]) => pages);
const SETTINGS_JUMP = { updates: "allgemein", server: "modell" };   // Abschnitte, zu denen andere Stellen der App springen
let settingsJump = "";
let settingsTab = "allgemein";

// Eine Zeile: links Name und kurzer Satz, rechts das Bedienelement, Einzelheiten zum Aufklappen. Alle Texte kommen übersetzt an.
const setRow = ({ id = "", title, short = "", more = "", control }) => `<div class="set-row">
    <${id ? `label for="${id}"` : "div"} class="set-text"><b>${title}</b>${short ? `<small>${short}</small>` : ""}</${id ? "label" : "div"}>
    <div class="set-ctl">${control}</div>${more ? T`<details class="set-more"><summary>Mehr dazu</summary><div>${more}</div></details>` : ""}</div>`;
const setSwitch = (id, on, row, off = false) => setRow({ id, ...row,
  control: `<input type="checkbox" role="switch" class="switch" id="${id}" ${on ? "checked" : ""} ${off ? "disabled" : ""}>` });
const setSelect = (id, value, options, row) => setRow({ id, ...row, control: `<select id="${id}" class="set-input">${options.map(([v, t]) =>
  `<option value="${v}" ${v === value ? "selected" : ""}>${t}</option>`).join("")}</select>` });
const setBlock = (title, rows, id = "") => `<section class="set-block"${id ? ` id="setp-${id}"` : ""}>${title ? `<h4 class="set-label">${title}</h4>` : ""}<div class="set-group">${rows}</div></section>`;
const setChoice = (name, value, options) => `<div class="set-options">${options.map(([v, t, d]) =>
  `<label class="set-option"><input type="radio" name="${name}" value="${v}" ${v === value ? "checked" : ""}><span><b>${t}</b><small>${d}</small></span></label>`).join("")}</div>`;

function settingsPage(tab) {
  const st = S.settings;
  if (tab === "allgemein") {
    return setBlock(T("Darstellung"),
        setSelect("sLanguage", st.language || "auto", [["auto", T("Automatisch (wie Windows)")], ["de", "Deutsch"], ["en", "English"]],
          { title: T("Sprache der Oberfläche") })
        + setRow({ title: T("Größe der Oberfläche"), short: T("Geht überall auch mit <b>Strg + Mausrad</b>."),
          control: T`<button class="btn" id="sZoomOut" title="Kleiner (Strg + Minus)" aria-label="Kleiner">−</button><b id="sZoomVal" class="set-zoom">${Math.round(uiZoom * 100)} %</b>
            <button class="btn" id="sZoomIn" title="Größer (Strg + Plus)" aria-label="Größer">+</button><button class="btn" id="sZoomReset" title="Normale Größe (Strg + 0)">Zurücksetzen</button>` }))
      + setBlock(T("Meldungen"), meldung.html(st))
      + setBlock(T("Updates"),
        setRow({ title: "AI Code Assistant", short: `<span id="updBox">${updateStatusHtml()}</span>`,
          control: T`<span id="updActions">${updateActionsHtml()}</span><button class="btn" id="sCheck">Jetzt nach Updates suchen</button>`,
          more: S.update && S.update.git ? T("Der Programmordner ist ein Git-Klon: Updates kommen per <code>git pull</code>.")
            : T`Updates kommen von GitHub aus <code>${esc(S.update ? S.update.repo : "")}</code>.` })
        + setSwitch("sAuto", st.auto_update, { title: T("Automatisch aktualisieren"),
          short: T("Beim Start nach einer neuen Version suchen und sie installieren. Aktiv nach dem nächsten Neustart.") }), "updates")
      + '<div id="freigabeBox"></div>';
  }
  if (tab === "modell") {
    const run = S.backend.running, ollama = st.backend === "ollama";
    return setBlock(T("Aktives Modell"),
        setRow({ title: esc(st.model || T("keins ausgewählt")),
          short: T`<span title="${esc(memTitle(st.num_ctx))}">Gedächtnis ${memLevel(st.num_ctx)} (${fmtNum(st.num_ctx)} Token)</span>${st.think === false ? T(" · schnell statt gründlich") : ""}`,
          control: T`<button class="btn" id="sModels">Modelle verwalten …</button>` })
        + (ollama ? setSwitch("sUnload", st.unload_on_exit !== false, { title: T("Modell beim Schließen entladen"),
          short: T("Gibt Grafik- und Arbeitsspeicher sofort frei. Aus: Ollama behält das Modell noch 30 Minuten, der nächste Start geht dann schneller.") }) : ""))
      + setBlock(T("Modell-Server"), T`<div class="set-pad"><div class="set-status ${run ? "ok" : "err"}">${run ? T`● Verbunden${S.backend.version ? ` · Ollama ${esc(S.backend.version)}` : ""}` : T("● Nicht erreichbar")}</div>
        ${setChoice("sBackend", st.backend, [["ollama", "Ollama", T("Empfohlen. Läuft im Hintergrund und lädt Modelle auf Knopfdruck.")],
          ["openai", T("Anderer lokaler Server"), T("OpenAI-kompatibel, z. B. llama-server aus llama.cpp oder LM Studio.")]])}
        <label class="set-sub" for="sUrl">Adresse</label>
        <div class="set-line"><input id="sUrl" class="set-input" value="${esc(ollama ? st.ollama_url : st.openai_url)}">
          <button class="btn" id="sUrlSave">Übernehmen</button></div>
        ${ollama ? T`<div class="set-help">Standard: http://127.0.0.1:11434</div>` : ""}</div>`, "server")
      + setBlock(T("Feineinstellungen"),
        setSelect("sTools", st.tool_mode, [["auto", T("automatisch (empfohlen)")], ["native", T("immer eingebaut")], ["text", T("immer als Text")]],
          { title: T("Werkzeug-Aufrufe"), short: T("Wie das Modell Dateien liest und Befehle startet. „Immer als Text“ geht mit jedem Modell.") })
        + (ollama ? setSelect("sMmap", st.ollama_no_mmap === true ? "aus" : st.ollama_no_mmap === false ? "an" : "auto",
          [["auto", T("automatisch (empfohlen)")], ["aus", T("nie zusätzlich")], ["an", T("immer (Ollama-Standard)")]],
          { title: T("Modelldatei im Arbeitsspeicher"), short: T("Gilt ab dem nächsten Laden des Modells."),
            more: T("Automatisch: Passt das Modell ganz in den Grafikspeicher, hält Ollama die Modelldatei nicht zusätzlich im Arbeitsspeicher. Gemessen mit einem 31B-Modell auf 24 GB: 1,9 statt 18,4 GB Arbeitsspeicher, Laden 10 statt 19 Sekunden, Antworten gleich schnell.") })
          + `<div class="set-pad" id="sTune"><b>${T("Speichersparmodus")}</b>${tuningHtml() || T('<div class="set-help">Nur unter Windows verfügbar.</div>')}</div>` : ""));
  }
  if (tab === "arbeitsweise") {
    return setBlock(T("Ablauf"),
        setSelect("sPlan", st.plan_mode || "gross", [["gross", T("bei größeren Aufträgen")], ["immer", T("bei jedem Änderungsauftrag")], ["nie", T("nie")]],
          { title: T("Plan zuerst"), short: T("Vor der Arbeit schlägt das Modell einen nummerierten Plan vor. Du kannst „Los“ sagen, ihn ändern oder ohne Plan weitermachen.") })
        + notizSchalter(st)
        + postSchalter(st)
        + setSwitch("sOcr", st.ocr !== false, { title: T("Text in Bildern erkennen"), short: T("Für Modelle, die selbst keine Bilder sehen."),
          more: T("Kann das Modell keine Bilder sehen, liest AI Code Assistant den Text aus angehängten Screenshots (Texterkennung von Windows, alles bleibt auf deinem Rechner) und gibt ihn dem Modell.") }))
      + setBlock(T("Ergebnis prüfen"),
        setSwitch("sLint", st.lint !== false, { title: T("Linter und Typprüfer nach jeder Änderung"), short: T("Neue Fehler gehen gleich ans Modell zurück."),
          more: T("Nutzt, was im Projekt oder auf deinem PC schon vorhanden ist (z. B. ruff, mypy, tsc, eslint, go vet, cargo check). Nur neue Fehler gehen ans Modell zurück, alte Warnungen im Projekt bleiben unberührt.") })
        + setSwitch("sSelftest", st.selftest !== false, { title: T("Selbsttest, wenn das Projekt keine Tests hat"), short: T("Das Modell probiert sein Ergebnis aus, bevor es „fertig“ meldet."),
          more: T("Bevor das Modell „fertig“ meldet, schreibt es einen kurzen Selbsttest zu deinem Auftrag (mit Randfällen), führt ihn aus und bessert nach. Der Selbsttest wird danach gelöscht. Dauert etwas länger, findet aber viele Fehler.") })
        + setSwitch("sReview", st.rule_review !== false, { title: T("Zweiter Blick auf die Regeln"), short: T("Das Modell vergleicht den fertigen Code noch einmal mit deinem Auftrag."),
          more: T("Nach einem bestandenen Selbsttest liest das Modell den fertigen Code noch einmal mit frischem Kopf und prüft ihn Regel für Regel gegen den Auftrag. Findet es eine Lücke, bessert es nach. Kostet einen zusätzlichen Modellaufruf.") })
        + setSwitch("sBeweis", st.beweis !== false, { title: T("Aussagekraft der Tests prüfen"), short: T("Kontrolliert im Hintergrund, ob die Tests Fehler überhaupt bemerken."),
          more: T("Prüft im Hintergrund, ob die Tests ohne die Änderung scheitern und absichtlich eingebaute Fehler bemerken. Ob das Modell den Auftrag richtig verstanden hat, zeigt das nicht. Läuft in einer Kopie und ohne Modell. Die eingebauten Fehler gibt es bisher nur für Python unter Windows.") }))
      + setBlock(T("Schutz für deinen PC"), (S.sandbox_possible ? setSwitch("sSandbox", st.sandbox, { title: T("Befehle nur im Projekt schreiben lassen (Versuch)"),
          short: T("Befehle des Modells können dann außerhalb des Projektordners nichts ändern oder löschen. Lesen und Internet bleiben offen."),
          more: T("Git-Hooks, <code>git submodule</code> und Git Bash laufen damit nicht; in solchen Fällen fragt die App, ob der Befehl einmal ohne Schutz laufen darf. Bei großen Projekten dauert der erste Befehl je Auftrag einige Sekunden länger.") }) : "")
        + '<div id="linuxBox"></div>')
      + setBlock(T("Grenzen"),
        setRow({ id: "sSteps", title: T("Max. Schritte pro Aufgabe"), control: `<input id="sSteps" class="set-input" type="number" min="1" max="200" value="${st.max_steps}">` })
        + setSwitch("sStepsAuto", st.steps_auto !== false, { title: T("Bei Fortschritt von selbst weiterarbeiten"),
          short: T("Höchstens bis zum Achtfachen der Schritte. Dreht sich das Modell im Kreis, hört es auf und fragt dich.") })
        + setRow({ id: "sTimeout", title: T("Zeitlimit für Befehle"), short: T("z. B. für Tests; länger laufende Befehle werden abgebrochen."),
          control: T`<input id="sTimeout" class="set-input" type="number" min="5" max="3600" value="${st.command_timeout}"> Sekunden` }));
  }
  if (tab === "internet") {
    const key = S.web && S.web.key_set;
    return setBlock(T("Internet-Recherche"), `<div class="set-pad">${setChoice("sWeb", st.web_access || "fragen",
        [["aus", T("Aus"), T("Das Modell arbeitet nur mit deinem Projekt.")],
          ["fragen", T("Nachfragen (empfohlen)"), T("Vor jeder Suche und jedem Seitenabruf siehst du, was abgerufen wird. Bei „Alles ohne Nachfrage“ nur bei sehr langen Angaben.")],
          ["erlaubt", T("Erlaubt"), T("Suchen und Seiten lesen ohne Rückfrage. Hat das Modell im selben Chat etwas von einem Server, einer Website mit Anmeldung oder aus einer Datenbank gelesen, fragt die App einmal je Adresse.")]])}
        <div class="set-help">${T("Ins Internet gehen nur Suchbegriffe und Adressen. Die formuliert das Modell; bei „Nachfragen“ siehst du sie vorher. Enthalten sie einen in der App gespeicherten Schlüssel, sendet die App sie nicht. Adressen im lokalen Netz sind gesperrt.")}</div></div>`)
      + setBlock(T("Suchdienst"),
        setSelect("sEngine", st.web_engine || "bing", [["bing", T("Bing (Standard)")], ["google", "Google"], ["duckduckgo", "DuckDuckGo"], ["ecosia", "Ecosia"], ["aus", T("DuckDuckGo ohne Browserfenster")]],
          { title: T("Suchmaschine"), short: S.web && S.web.browser === false ? T("Das Browserfenster gibt es nur im App-Fenster unter Windows. Hier wird direkt bei DuckDuckGo gesucht.") : T("Kostenlos und ohne Anmeldung, in einem unsichtbaren Browserfenster."),
            more: T("Fragt die Suchmaschine „Bist du ein Mensch?“ oder nach Cookies, erscheint das Fenster kurz zum Bestätigen. Die Suchmaschinen erlauben automatische Abfragen in ihren Nutzungsbedingungen eigentlich nicht. Bei gelegentlichen Suchen fällt das kaum auf; für viele Suchen ist ein eigener SearXNG-Server oder ein Ollama-Schlüssel die saubere Lösung.") })
        + setRow({ id: "sSearx", title: T("Eigene SearXNG-Suche"), short: T("Optional. Wird vor allen anderen Suchdiensten benutzt."),
          control: T`<input id="sSearx" class="set-input" placeholder="z. B. http://192.168.1.10:8888" value="${esc(st.web_searxng_url || "")}">` })
        + setRow({ id: key ? "" : "sWebKey", title: T("Ollama-Websuche"), short: key ? T("● Eingerichtet. Wird vor der Suchmaschine benutzt.") : T("Optional und kostenpflichtig, braucht einen Schlüssel von Ollama."),
          control: key ? T`<button class="btn" id="sWebKeyDel">Schlüssel entfernen</button>`
            : T`<input id="sWebKey" class="set-input" type="password" autocomplete="off" placeholder="Ollama-API-Schlüssel">
              <button class="btn" id="sWebKeySave">Speichern</button><button class="btn ghost" id="sWebKeyGet">Schlüssel erstellen …</button>` }));
  }
  if (tab === "github") {
    return setBlock(T("Konto"), `<div class="set-pad" id="ghBox">${githubSettingsHtml()}</div>`)
      + setBlock(T("Beim Arbeiten"),
        setSwitch("sTaskBranch", st.task_branch !== false, { title: T("Eigener Zweig für jede Aufgabe"), short: T("Der Hauptzweig bleibt unverändert, bis du den Pull-Request zusammenführst."),
          more: T("In Projekten mit GitHub legt AI Code Assistant vor der ersten Änderung einen Zweig an (ai/…). Aus: Änderungen landen direkt auf dem geöffneten Zweig.") })
        + setSwitch("sHerkunft", st.herkunft !== false, { title: T("Hinweis auf AI Code Assistant und das KI-Modell"),
          short: T("Eine Zeile unter Commits und Pull-Requests, an denen ein Modell gearbeitet hat."),
          more: T("Unter Commits und Pull-Requests, an denen ein Modell gearbeitet hat, steht eine Zeile mit dem Namen des Modells und einem Link zu AI Code Assistant. Aus: Es steht nichts darunter.") })
        + setSwitch("sPrWatch", st.pr_beobachten !== false, { title: T("Eigene Pull-Requests beobachten"),
          short: T("Legt AI Code Assistant einen Pull-Request an, meldet es danach Prüfungen, Kommentare und das Zusammenführen."),
          more: T("Die Meldungen erscheinen in der Unterhaltung. Das Beobachten braucht kein KI-Modell. Andere Pull-Requests beobachtest du mit /watch und der Nummer oder Adresse.") })
        + setSwitch("sPrFix", st.pr_beheben !== false, { title: T("Rote Prüfungen selbst beheben"),
          short: T("Wird eine Prüfung an deinem beobachteten Pull-Request rot, startet ein Auftrag. Hochgeladen wird nichts."),
          more: T("Nur an eigenen Pull-Requests und je hochgeladenem Stand einmal. Die Unterhaltung muss auf dem Zweig des Pull-Requests offen sein. Das gilt in deinen eigenen Repositorys; in anderen zeigt die App nur „Beheben“. Vor jedem Befehl fragt AICA dabei nach, auch bei „Alles ohne Nachfrage“. Bei „Nur lesen“ startet nichts. Kommentare lösen nie einen Auftrag aus.") }));
  }
  if (tab === "sprachen") {
    return T`<div class="set-help">Was AI Code Assistant pro Sprache prüft. Geprüft wird nur mit Werkzeugen, die auf diesem
        Rechner installiert sind – fehlende kannst du nachinstallieren.</div>
      <div id="langBox" class="lang-box"><div class="set-help">Wird geprüft …</div></div>`;
  }
  if (tab === "plugins") {
    return T`<div class="set-help">Ein Plugin bringt Wissen, Werkzeuge und Prüfungen für ein Fachgebiet mit. Es arbeitet nur in passenden
        Projekten mit und bleibt überall sonst im Hintergrund. Alle Plugins gehören zu AI Code Assistant und werden mit der App aktualisiert.</div>
      <div id="pluginBox"><div class="set-help">Wird geladen …</div></div>`;
  }
  if (tab === "skills") {
    return T`<div class="set-help">Ein Skill ist ein Ordner mit einer Anleitung (<code>SKILL.md</code>). Das Modell sieht Name und
        Beschreibung und lädt den Rest nur, wenn er zur Aufgabe passt. Mit <code>/name</code> rufst du ihn selbst auf.
        Skills aus einem Projekt gelten erst, wenn du sie freigegeben hast – nach jeder Änderung erneut.</div>
      <div id="skillBox"><div class="set-help">Wird geladen …</div></div>`;
  }
  if (tab === "rollen") return rollenTeil();        // rollen.js
  if (tab === "ssh") return sshTeil();              // ssh.js
  if (tab === "zugaenge") return zugaengeTeil();    // zugaenge.js
  if (tab === "datenbank") {
    return T`<div class="set-help">Das Modell kann hier Tabellen nachsehen und SQL in deiner Datenbank ausprobieren – <b>nur lesend</b>,
        und du wirst <b>vor jedem Zugriff gefragt</b>, auch bei „Alles ohne Nachfrage“. Am sichersten ist ein
        Datenbank-Benutzer, der nur lesen darf. Gelesene Zeilen stehen danach in der Unterhaltung und bei einem
        Cloud-Modell auch beim Anbieter – nimm für den Anfang eine Testdatenbank.</div>
      <div id="dbBox"><div class="set-help">Wird geladen …</div></div>`;
  }
  if (tab === "mcp") {
    return T`<div class="set-help">Über das Model Context Protocol bekommt das Modell Werkzeuge anderer Programme – z. B. Jira,
        eine Datenbank oder interne Dienste. AI Code Assistant startet sie auf diesem Rechner oder verbindet sich mit einem Server im Netz und fragt
        <b>vor jedem Aufruf</b> nach, auch bei „Alles ohne Nachfrage“. Trage nur Server ein, denen du vertraust.</div>
      <div id="mcpBox"><div class="set-help">Wird geladen …</div></div>`;
  }
  const hw = S.hardware || {};
  return setBlock("", T`<div class="set-pad"><div class="set-grid">
      <span>Version</span><span>${esc(S.version)}</span>
      <span>Grafikkarte</span><span>${hw.gpu ? `${esc(hw.gpu.name)} · ${hw.gpu.integrated ? T("im Prozessor") : hw.gpu.unified ? T("gemeinsamer Speicher") : String(hw.gpu.vram_gb).replace(".", KOMMA) + " GB"}` : T("nicht erkannt")}</span>
      <span>Arbeitsspeicher</span><span>${hw.ram_gb ? String(hw.ram_gb).replace(".", KOMMA) + " GB" : "–"}</span>
      <span>Unterhaltungen</span><span>${fmtNum((S.sessions || []).length)}</span>
      <span>Datenordner</span><span><code class="set-path">${esc(S.data_dir || "")}</code>
        <button class="btn small" id="sCopyDir">Kopieren</button></span>
    </div>
    <div class="set-help">Im Datenordner liegen Einstellungen, Unterhaltungen (<code>sitzungen</code>),
      Messwerte (<code>messungen.jsonl</code>), der Modellvergleich und das Fehlerprotokoll (<code>logs</code>).
      Alles bleibt auf deinem Rechner. Schlüssel und Passwörter liegen unter Windows verschlüsselt darin.</div></div>`)
    + setBlock(T("Fehlerbericht"), `<div class="set-pad">${diagnoseHtml()}</div>`)
    + setBlock(T("Tastenkürzel"), `<div class="set-pad set-grid set-keys">${[["Enter", T("Senden")], [T("Shift+Enter"), T("Neue Zeile")], [T("Strg+N"), T("Neuer Chat")],
      ["Esc", T("Dialog schließen")], [T("Strg+Mausrad"), T("Oberfläche größer/kleiner")], [T("Strg+0"), T("Normale Größe")], [T("Strg+Umschalt+M"), T("Code/Chat umschalten")]]
      .map(([k, t]) => `<kbd>${k}</kbd><span>${t}</span>`).join("")}</div>`)
    + setBlock(T("Lizenz"), T`<div class="set-pad"><div class="set-help">© 2026 Sebastian Jansen. Kostenlos und Open Source unter der GNU AGPL, Version 3. Du darfst die App unter dieser Lizenz weitergeben, ohne Gewährleistung.
      <a href="https://github.com/Exc3pt10n/ai-code-assistant" target="_blank" rel="noopener">Quelltext und Einzelheiten auf GitHub</a>.
      Enthaltene Fremdbausteine stehen unter ihren eigenen Lizenzen.</div>
      <div class="diag-row"><button class="btn small" data-notice="license">Lizenz zeigen</button>
        <button class="btn small" data-notice="third">Bestandteile Dritter</button></div></div>`);
}

// ---------------------------------------------------------------- Werkzeuge einrichten (E1)
const toolRowHtml = (t) => T`<label class="tools-row"><input type="checkbox" data-tool="${esc(t.id)}" ${t.checked ? "checked" : ""}>
      <span>${esc(t.label)}</span><span class="tools-mb">ca. ${fmtNum(t.mb)} MB</span></label>`;

function toolsCardHtml(tools, job) {
  const missing = tools.filter((t) => !t.have && !t.optional);
  // Nachschlagewerke, die das geöffnete Projekt nicht braucht: sichtbar und ladbar, aber nicht vorausgewählt
  const optional = tools.filter((t) => !t.have && t.optional);
  const mehr = optional.length ? T`<div class="set-label">Freiwillig: weitere Nachschlagewerke</div>
    <div class="set-help">Das geöffnete Projekt braucht sie nicht. In passenden Projekten und im Modellvergleich kann das Modell darin nachsehen, ob es einen Namen wirklich gibt.</div>
    <div class="tools-list">${optional.map(toolRowHtml).join("")}</div>` : "";
  const go = T`<div class="tools-actions"><button class="btn primary" id="toolsGo">Einrichten</button><span class="set-help" id="toolsSum"></span></div>`;
  if (job.running) {
    const pct = Math.round((job.pct || 0) * 100);
    return T`<div class="tools-card"><b>${ic("download")} Werkzeuge werden eingerichtet …</b>
      <div class="tools-bar"><div style="width:${pct}%"></div></div>
      <div class="set-help">${esc(job.step || T("Startet …"))} · ${pct} %</div></div>`;
  }
  const res = (job.results || []).length ? `<ul class="tools-res">${job.results.map((r) =>
    `<li class="${r.ok ? "ok" : "no"}"><span>${r.ok ? "✓" : "✗"}</span>${esc(r.text)}</li>`).join("")}</ul>` : "";
  if (!missing.length) {
    const ours = tools.filter((t) => t.ours).map((t) => t.label);
    return T`<div class="tools-card done"><b>${ic("check")} Alle Werkzeuge sind da.</b>${ours.length
      ? T`<div class="set-help">Von AI Code Assistant eingerichtet: ${esc(ours.join(", "))}.</div>` : ""}${res + (mehr && mehr + go)}</div>`;
  }
  return T`<div class="tools-card"><b>${ic("download")} Werkzeuge einrichten</b>
    <div class="set-help">Damit AI Code Assistant Code prüfen und ausführen kann, fehlen noch Werkzeuge. Die App lädt sie in
      ihren Datenordner – ohne Administratorrechte, ohne Änderung an Windows, ohne Neustart – und prüft jede Datei gegen die
      Prüfsumme des Herstellers.</div>
    <div class="tools-list">${missing.map(toolRowHtml).join("")}</div>
    ${mehr}${res}${go}</div>`;
}

function wireToolsCard(box, tools) {
  const go = box.querySelector("#toolsGo");
  const boxes = [...box.querySelectorAll("[data-tool]")];
  const sum = () => {
    const mb = boxes.filter((b) => b.checked).reduce((n, b) => n + ((tools.find((t) => t.id === b.dataset.tool) || {}).mb || 0), 0);
    if (go) go.disabled = !mb;
    const s = box.querySelector("#toolsSum");
    if (s) s.textContent = mb ? T`Download zusammen ca. ${fmtNum(mb)} MB` : T("Nichts ausgewählt");
  };
  boxes.forEach((b) => (b.onchange = sum));
  sum();
  if (go) go.onclick = async () => {
    go.disabled = true;
    try { await api("/api/tools/install", { ids: boxes.filter((b) => b.checked).map((b) => b.dataset.tool) }); }
    catch (e) { toast(e.message); }
    pollTools();
  };
  if (box.querySelector(".tools-bar")) pollTools();
}

// Neuere Fassungen der Werkzeuge, die die App selbst geladen hat. Die Hersteller zu fragen dauert, deshalb kommt der Kasten später dazu.
async function fillToolsAlt() {
  let d;
  try { d = await api("/api/tools/veraltet"); } catch (e) { return; }
  const box = $("toolsAlt");
  if (!box || !box.isConnected) return;
  const offen = d.offen.length ? T`<div class="set-help">Nicht geprüft, keine Antwort vom Hersteller: ${esc(d.offen.join(", "))}.</div>` : "";
  box.innerHTML = !d.alt.length ? offen : T`<div class="tools-card"><b>${ic("download")} Neuere Fassungen</b>
    <div class="set-help">Diese Werkzeuge hat AI Code Assistant selbst geladen. Die alte Fassung bleibt, bis die neue geprüft ist und startet. Was du selbst installiert hast, bleibt unberührt.</div>
    <div class="tools-list">${d.alt.map((t) => T`<label class="tools-row"><input type="checkbox" data-alt="${esc(t.id)}" checked>
      <span>${esc(t.label)}${t.neu ? ` <span class="muted">${t.version ? T`${esc(t.version)} auf ${esc(t.neu)}` : T`auf ${esc(t.neu)}`}</span>` : ""}</span><span class="tools-mb">ca. ${fmtNum(t.mb)} MB</span></label>`).join("")}</div>
    ${offen}<div class="tools-actions"><button class="btn primary" id="toolsNeu">Erneuern</button></div></div>`;
  const go = $("toolsNeu"), boxes = [...box.querySelectorAll("[data-alt]")];
  if (!go) return;
  boxes.forEach((b) => (b.onchange = () => { go.disabled = !boxes.some((x) => x.checked); }));
  go.onclick = async () => {
    go.disabled = true;
    try { await api("/api/tools/install", { neu: true, ids: boxes.filter((b) => b.checked).map((b) => b.dataset.alt) }); }
    catch (e) { go.disabled = false; return toast(e.message); }
    box.innerHTML = "";
    pollTools();
  };
}

let toolsPoll = null;
function pollTools() {
  clearTimeout(toolsPoll);
  toolsPoll = setTimeout(async () => {
    const box = $("langBox");
    if (!box || !box.isConnected) return;
    let j;
    try { j = await api("/api/tools/job"); } catch (e) { return; }
    if (j.running) {
      const card = box.querySelector(".tools-card");
      if (card) card.outerHTML = toolsCardHtml([], j);
      pollTools();
    } else {
      fillLanguages();
      refresh();
    }
  }, 800);
}

// ---------------------------------------------------------------- Wegwerf-Linux zum Testen
function linuxHtml(d) {
  const j = d.job || {};
  const msg = j.text ? `<div class="${j.ok ? "set-help" : "mcp-err"}" role="status">${esc(j.text)}</div>` : "";
  if (j.running) return setRow({ title: T("Linux zum Testen"), short: T`<span role="status">${esc(j.step || T("Einen Moment …"))} Du kannst dabei weiterarbeiten.</span>`, control: "" });
  if (d.ready) return setSwitch("sLinux", d.on, { title: T("Programme in einem Linux testen"),
      short: T("Das Modell arbeitet dort nur mit einer Kopie. Dein PC und dein Projekt bleiben unberührt."),
      more: T("Das Modell probiert Programme und Tests in einem abgeschotteten Linux aus. Es sieht dort nur eine Kopie des Projekts, ohne Zugangsdaten wie <code>.env</code>. Dein PC und dein Projekt bleiben unberührt, darum fragt die App vor diesen Befehlen nicht. Ins Internet kommt das Linux nur, wenn du es jedes Mal erlaubst. Eine Datei daraus kommt nur ins Projekt, wenn du die Änderung gesehen und bestätigt hast.") })
    + setRow({ title: T("Datenbanken und PHP im Linux"),
      short: d.db ? T("PostgreSQL mit Supabase, MariaDB und PHP sind da. Das Modell startet sie bei Bedarf frisch, mit deinen echten Datenbanken hat das nichts zu tun.")
        : T("Für Projekte, deren Tests PostgreSQL, Supabase, MariaDB oder WordPress brauchen. Der Download ist etwa 1 GB groß, auf der Platte werden daraus rund 4 GB."),
      control: d.db ? T`<button class="btn small danger" id="linuxDbWeg">Löschen</button>` : T`<button class="btn" id="linuxDb">Einrichten</button>` })
    + `<div class="set-pad">${msg}${T`<button class="btn small danger" id="linuxWeg">Linux löschen</button>`}</div>`;
  return setRow({ title: T("Linux zum Testen (freiwillig)"),
      short: T`Das Modell kann Programme und Tests dann in einem abgeschotteten Linux ausprobieren statt direkt auf deinem PC. Der Download ist etwa 500 MB groß, auf der Platte werden daraus rund 2 GB. ${d.wsl || d.docker ? ""
        : T("Dafür richtet Windows zuerst WSL ein, den Linux-Teil von Microsoft. Das braucht einmal Administratorrechte und einen Neustart.")}`,
      control: T`<button class="btn" id="linuxGo">Einrichten</button>` })
    + (msg && `<div class="set-pad">${msg}</div>`);
}

let linuxPoll = null;
async function fillLinux() {
  clearTimeout(linuxPoll);
  const box = $("linuxBox");
  let d;
  try { d = await api("/api/linux"); } catch (e) { return; }
  if (!box || !box.isConnected || !d.possible) return;
  box.innerHTML = linuxHtml(d);
  const start = async (e, art) => {
    e.target.disabled = true;
    try { await api("/api/linux/" + art, {}); } catch (err) { toast(err.message); }
    fillLinux();
  };
  if ($("linuxGo")) $("linuxGo").onclick = (e) => start(e, "install");
  if ($("linuxWeg")) $("linuxWeg").onclick = (e) => start(e, "remove");
  if ($("linuxDb")) $("linuxDb").onclick = (e) => start(e, "db/install");
  if ($("linuxDbWeg")) $("linuxDbWeg").onclick = (e) => start(e, "db/remove");
  if ($("sLinux")) $("sLinux").onchange = (e) => saveSetting({ linux: e.target.checked });
  if (d.job.running) linuxPoll = setTimeout(fillLinux, 1000);
}

async function fillDb() {
  const box = $("dbBox");
  let d;
  try { d = await api("/api/db"); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  const where = (s) => s.type === "sqlite" || s.type === "odbc" ? s.database
    : [s.server + (s.port ? ":" + s.port : ""), s.database].filter(Boolean).join(" · ") + (s.windows_login ? T(" · Windows-Anmeldung") : s.user ? " · " + s.user : "");
  box.innerHTML = T`${d.databases.length ? d.databases.map((s) => T`<div class="mcp-card" data-name="${esc(s.name)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-db-on ${s.enabled ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${esc(s.label)}</span>
        <span class="mcp-acts"><button class="btn small" data-db-test>Testen</button><button class="btn small" data-db-edit>Bearbeiten</button>
          <button class="btn small danger" data-db-del>Entfernen</button></span></div>
      <div class="mcp-cmd"><code>${esc(where(s))}</code></div>
      ${s.password_ok ? "" : T`<div class="mcp-err">Das Passwort lässt sich hier nicht entschlüsseln – bitte neu eingeben.</div>`}
      <div class="set-help" data-db-msg></div></div>`).join("") : T`<div class="set-help">Noch keine Datenbank eingetragen.</div>`}
    <details class="mcp-add" id="dbAdd"><summary>Datenbank hinzufügen</summary>
      <div class="mcp-form">
        <label>Art<select class="set-input" id="dbType">${d.types.map((t) => `<option value="${t.id}">${esc(t.label)}</option>`).join("")}</select></label>
        <div class="set-help" id="dbDriver"></div>
        <label>Name <small>(so nennt sie das Modell)</small><input class="set-input" id="dbName" placeholder="z. B. shop_test"></label>
        <label data-net>Server<input class="set-input" id="dbServer"></label>
        <label data-net>Port <small>(leer = Standard)</small><input class="set-input" id="dbPort" inputmode="numeric"></label>
        <label><span id="dbDbLabel">Datenbank</span><input class="set-input" id="dbDatabase"></label>
        <label class="db-check" data-ms><input type="checkbox" id="dbWin"> Mit Windows-Konto anmelden</label>
        <label data-login>Benutzer<input class="set-input" id="dbUser" autocomplete="off"></label>
        <label data-login>Passwort<input class="set-input" id="dbPass" type="password" autocomplete="new-password"></label>
        <label class="db-check" data-ms><input type="checkbox" id="dbCert"> Zertifikat des Servers nicht prüfen (nur für eigene Testserver)</label>
        <label data-extra>Weitere Angaben <small>(optional, z. B. <code>encrypt=true</code>)</small><input class="set-input" id="dbExtra"></label>
        <div class="set-help" id="dbMsg"></div>
        <div class="card-actions"><button class="btn primary" id="dbSave">Speichern und testen</button><button class="btn" id="dbTry">Nur testen</button></div>
      </div></details>`;
  let oldName = "";
  const sync = () => {
    const id = $("dbType").value, t = d.types.find((x) => x.id === id);
    const file = id === "sqlite", net = !file && id !== "odbc", win = id === "mssql" && $("dbWin").checked;
    const show = (sel, on) => box.querySelectorAll(sel).forEach((e) => { e.hidden = !on; });
    show("[data-net]", net); show("[data-ms]", id === "mssql"); show("[data-login]", !file && !win); show("[data-extra]", !file);
    $("dbPort").placeholder = t.port || "";
    $("dbServer").placeholder = id === "mssql" ? T("z. B. localhost oder RECHNER\\SQLEXPRESS") : T("z. B. localhost");
    $("dbDbLabel").textContent = file ? T("Datei") : id === "odbc" ? T("Name der Datenquelle (DSN)") : T("Datenbank");
    $("dbDatabase").placeholder = file ? T("C:\\Daten\\shop.db") : "";
    $("dbDriver").innerHTML = t.driver === "" ? T`<span class="mcp-err">Der ODBC-Treiber für ${esc(t.label)} fehlt noch.</span> Installieren: <code>${esc(t.install)}</code> – danach diese Seite neu öffnen.`
      : t.driver ? T`Treiber gefunden: ${esc(t.driver)}` : "";
  };
  $("dbType").onchange = sync; $("dbWin").onchange = sync; sync();
  const entry = () => ({ old_name: oldName, name: $("dbName").value.trim(), type: $("dbType").value, server: $("dbServer").value.trim(),
    port: $("dbPort").value.trim(), database: $("dbDatabase").value.trim(), user: $("dbUser").value.trim(), password: $("dbPass").value,
    windows_login: $("dbWin").checked, trust_cert: $("dbCert").checked, extra: $("dbExtra").value.trim(), enabled: true });
  const say = (el, r) => { if (el) { el.className = r.works ? "set-help db-ok" : "mcp-err"; el.textContent = (r.works ? "✓ " : "✗ ") + r.message; } };
  const send = async (path, btn) => {
    const m = $("dbMsg"); m.className = "set-help"; m.textContent = T("Verbindung wird getestet …"); btn.disabled = true;
    try {
      const e = entry(), r = await api(path, e);
      if (path.endsWith("save")) { await fillDb(); toast(r.works ? T("Gespeichert – Verbindung klappt") : T("Gespeichert, aber die Verbindung klappt noch nicht"));
        const names = [...document.querySelectorAll("#dbBox .mcp-card")]; say(names.length ? names[names.length - 1].querySelector("[data-db-msg]") : null, r); }
      else say(m, r);
    } catch (e) { m.className = "mcp-err"; m.textContent = e.message; }
    btn.disabled = false;
  };
  $("dbSave").onclick = (e) => send("/api/db/save", e.currentTarget);
  $("dbTry").onclick = (e) => send("/api/db/test", e.currentTarget);
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const s = d.databases.find((x) => x.name === c.dataset.name), msg = c.querySelector("[data-db-msg]");
    c.querySelector("[data-db-on]").onchange = (e) => api("/api/db/enable", { name: s.name, enabled: e.target.checked }).catch((er) => toast(er.message));
    c.querySelector("[data-db-del]").onclick = () => { if (confirm(T`Datenbank „${s.name}“ aus der App entfernen? Die Datenbank selbst bleibt unverändert.`)) api("/api/db/remove", { name: s.name }).then(fillDb).catch((er) => toast(er.message)); };
    c.querySelector("[data-db-test]").onclick = async (e) => {
      const b = e.currentTarget; b.disabled = true; msg.className = "set-help"; msg.textContent = T("Verbindung wird getestet …");
      try { say(msg, await api("/api/db/test", { saved: s.name })); } catch (er) { say(msg, { works: false, message: er.message }); }
      b.disabled = false;
    };
    c.querySelector("[data-db-edit]").onclick = () => {
      oldName = s.name; $("dbAdd").open = true; $("dbAdd").querySelector("summary").textContent = T`„${s.name}“ bearbeiten`;
      $("dbType").value = s.type; $("dbName").value = s.name; $("dbServer").value = s.server; $("dbPort").value = s.port || "";
      $("dbDatabase").value = s.database; $("dbUser").value = s.user; $("dbExtra").value = s.extra; $("dbWin").checked = s.windows_login;
      $("dbCert").checked = s.trust_cert; $("dbPass").value = ""; $("dbPass").placeholder = s.has_password ? T("gespeichert – leer lassen = unverändert") : "";
      sync(); $("dbName").focus();
    };
  });
}

// Plugins (kern/plugins): was sie können, ob sie im offenen Projekt mitarbeiten, An/Aus. Namen und Texte kommen übersetzt vom Kern.
async function fillPlugins(data) {
  const box = $("pluginBox");
  let d = data;
  try { d = d || await api("/api/plugins", {}); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  const stand = (p) => !p.an ? T("ausgeschaltet") : !d.projekt ? "" : p.passt ? T`<span class="ok">in diesem Projekt aktiv</span>` : T("passt nicht zu diesem Projekt");
  box.innerHTML = d.plugins.map((p) => `<div class="mcp-card" data-id="${esc(p.id)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" ${p.an ? "checked" : ""}> <b>${esc(p.name)}</b></label>
        <span class="mcp-state">${stand(p)}</span></div>
      <div class="set-help">${esc(p.beschreibung)}<ul>${p.kann.map((k) => `<li>${esc(k)}</li>`).join("")}</ul></div>
      ${p.auswahl.map((a) => `<label class="plug-wahl"><span>${esc(a.name)}</span><select class="set-input" data-wahl="${esc(a.id)}">${a.werte.map(([w, t]) => `<option value="${esc(w)}" ${w === a.wert ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
        ${a.hilfe ? `<div class="set-help">${esc(a.hilfe)}</div>` : ""}`).join("")}</div>`).join("");
  box.querySelectorAll("[data-wahl]").forEach((s) => (s.onchange = async () => {
    try { await api("/api/plugins/choose", { id: s.closest(".mcp-card").dataset.id, auswahl: s.dataset.wahl, wert: s.value }); } catch (e) { toast(e.message); await fillPlugins(); }
  }));
  box.querySelectorAll(".mcp-card input").forEach((i) => (i.onchange = async () => {
    const id = i.closest(".mcp-card").dataset.id;
    try { await fillPlugins(await api("/api/plugins/switch", { id, on: i.checked })); } catch (e) { toast(e.message); await fillPlugins(); }
    const neu = [...$("pluginBox").querySelectorAll(".mcp-card")].find((c) => c.dataset.id === id);
    if (neu) neu.querySelector("input").focus();
  }));
}

// H1: Skills – Übersicht mit An/Aus und Freigabe
const skillText = (text, files) => `<pre class="mcp-args skill-text klartext">${klar(text)}</pre>
  ${files.length ? T`<div class="set-help">Weitere Dateien: ${files.map((f) => `<code>${klar(f)}</code>`).join(", ")}</div>` : ""}`;
async function fillSkills(data) {
  const box = $("skillBox");
  let d = data;
  try { d = d || await api("/api/skills", {}); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  const card = (s) => {
    const state = !s.frei ? `<span class="warn">${s.geaendert ? T("geändert – neue Freigabe nötig") : T("wartet auf Freigabe")}</span>`
      : !s.an ? T("ausgeschaltet") : s.verdeckt ? T`verdeckt durch ${esc(s.verdeckt)}` : T`<span class="ok">aktiv</span>`;
    return `<div class="mcp-card" data-id="${esc(s.id)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-sk-on ${s.an ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${state}</span>
        <span class="mcp-acts"><button class="btn small" data-sk-show>${s.frei ? T("Ansehen") : T("Ansehen und freigeben")}</button>${s.quelle === "projekt" && s.frei ? T`<button class="btn small" data-sk-untrust>Freigabe zurücknehmen</button>` : ""}</span></div>
      <div class="set-help">${esc(s.beschreibung) || T("Keine Beschreibung")}</div>
      <div class="mcp-cmd"><code>${esc(s.id)}</code>${s.befehl ? T` · Aufruf: <code>/${esc(s.befehl)}</code>` : ""}${s.dateien ? T` · ${s.dateien} weitere Datei${s.dateien === 1 ? "" : "en"}` : ""}${s.auto ? "" : T(" · nur auf deinen Aufruf")}</div>
      <div data-sk-view></div></div>`;
  };
  const group = (title, list, none) => `<div class="set-label">${title}</div>${list.map(card).join("") || `<div class="set-help">${none}</div>`}`;
  box.innerHTML = (d.projektordner.length ? group(T("Aus diesem Projekt"), d.skills.filter((s) => s.quelle === "projekt"),
      T`Keine gefunden. Gesucht wird in ${d.projektordner.map((p) => `<code>${esc(p)}</code>`).join(", ")}.`) : "")
    + group(T("Für alle Projekte"), d.skills.filter((s) => s.quelle === "eigene"), T("Noch keine."))
    + T`<div class="card-actions"><button class="btn" id="skFolder">Ordner öffnen</button></div>
       <div class="set-help">Je Skill ein Unterordner in <code>${esc(d.ordner)}</code></div>`;
  const act = (what, body) => api("/api/skills/" + what, body).then((r) => { sug.cmds = null; fillSkills(r); }).catch((e) => { toast(e.message); fillSkills(); });
  $("skFolder").onclick = () => act("folder", {});
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const id = c.dataset.id, s = d.skills.find((x) => x.id === id), view = c.querySelector("[data-sk-view]");
    c.querySelector("[data-sk-on]").onchange = (e) => act("switch", { id, on: e.target.checked });
    const u = c.querySelector("[data-sk-untrust]"); if (u) u.onclick = () => act("untrust", { id });
    c.querySelector("[data-sk-show]").onclick = async () => {
      if (view.innerHTML) { view.innerHTML = ""; return; }
      try {
        const r = await api("/api/skills/show", { id });
        view.innerHTML = skillText(r.text, r.dateien) + (s.frei ? "" : T`<div class="set-help">Der Skill stammt aus dem Projektordner. Das Modell befolgt diese Anleitung – nur freigeben, wenn du ihr vertraust.</div>
          <div class="card-actions"><button class="btn primary" data-sk-trust>Freigeben</button></div>`);
        const t = view.querySelector("[data-sk-trust]"); if (t) t.onclick = () => act("trust", { id, digest: r.digest });
      } catch (e) { toast(e.message); }
    };
  });
}

/* Anmeldung im Browser (OAuth) je Server im Netz; Token kommen nie hierher */
const mcpLogin = (s) => {
  const l = s.login_lauf || {}, acts = [];
  if (l.stand === "laeuft") return T`<div class="set-help" role="status">${l.host ? T`Bitte im Browser bei <b>${esc(l.host)}</b> anmelden …` : T("Anmeldung wird vorbereitet …")} <button class="btn small" data-mcp-login="login/cancel">Abbrechen</button></div>`;
  const text = { angemeldet: T`<span class="ok">Angemeldet</span>${s.login_bei ? T` bei ${esc(s.login_bei)}` : ""}`, rechte: T("Dem Server fehlen Rechte für einen Aufruf."),
    abgelaufen: T("Die Anmeldung ist abgelaufen."), unlesbar: T("Die Anmeldung lässt sich hier nicht entschlüsseln.") }[s.login] || "";
  if (s.login !== "angemeldet") acts.push(`<button class="btn small primary" data-mcp-login="login">${s.login ? T("Neu anmelden") : T("Anmelden")}</button>`);
  if (s.login) acts.push(T`<button class="btn small" data-mcp-login="logout">Abmelden</button>`);
  return `<div class="set-help mcp-state">${text} ${acts.join(" ")}</div>${l.stand === "fehler" ? `<div class="mcp-err" role="alert">${esc(l.fehler)}</div>` : ""}`;
};

let mcpPoll = null, mcpSeen = "";
async function fillMcp(poll) {
  const box = $("mcpBox");
  let d;
  try { d = await api("/api/mcp"); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  clearTimeout(mcpPoll);
  if (d.starting || d.servers.some((s) => (s.login_lauf || {}).stand === "laeuft")) mcpPoll = setTimeout(() => { if ($("mcpBox")) fillMcp(true); }, 1200);
  /* beim Nachsehen nur neu zeichnen, wenn sich etwas geändert hat und niemand gerade etwas einträgt */
  if (poll && (($("mcpAdd") || {}).open || mcpSeen === JSON.stringify(d))) return;
  mcpSeen = JSON.stringify(d);
  const have = new Set(d.servers.map((s) => s.name));
  const cmdline = (s) => s.url || [s.command, ...(s.args || [])].map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(" ");
  const card = (s) => {
    const state = !s.enabled ? T`<span class="muted">ausgeschaltet</span>`
      : s.running ? T`<span class="ok">läuft</span> · ${s.tools.length} Werkzeug${s.tools.length === 1 ? "" : "e"}`
      : s.error ? T`<span class="warn">Fehler</span>` : d.starting ? T("startet …") : T`<span class="muted">startet beim nächsten Auftrag</span>`;
    return T`<div class="mcp-card" data-name="${esc(s.name)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-mcp-on ${s.enabled ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${state}</span>
        <span class="mcp-acts"><button class="btn small" data-mcp-edit>Bearbeiten</button><button class="btn small danger" data-mcp-del>Entfernen</button></span></div>
      <div class="mcp-cmd"><code>${esc(cmdline(s))}</code></div>
      ${s.im_projekt ? T`<div class="set-help">Startet im Ordner dieses Projekts</div>` : ""}
      ${s.env_names.length ? T`<div class="set-help">Umgebungswerte: ${s.env_names.map((n) => `<code>${esc(n)}</code>`).join(", ")} (verschlüsselt gespeichert)</div>` : ""}
      ${s.url ? (s.key_ok === false ? T`<div class="mcp-err">Der Schlüssel lässt sich hier nicht entschlüsseln – bitte neu eingeben.</div>`
        : T`<div class="set-help">Server im Netz · ${s.has_key ? T("Schlüssel gespeichert") : T("ohne Schlüssel")}</div>${s.has_key ? "" : mcpLogin(s)}`) : ""}
      ${s.hinweis ? `<div class="set-help">${esc(s.hinweis)}</div>` : ""}
      ${s.error ? T`<div class="mcp-err">${esc(s.error)} <a href="#" data-mcp-retry>Erneut versuchen</a></div>` : ""}
      ${s.running && s.tools.length ? T`<div class="set-help">Werkzeuge: ${s.tools.map((t) => `<code>${esc(t)}</code>`).join(" ")}</div>` : ""}</div>`;
  };
  const fromProject = (d.project || []).filter((s) => !have.has(s.name));
  box.innerHTML = T`${d.servers.length ? d.servers.map(card).join("") : T`<div class="set-help">Noch kein Server eingetragen.</div>`}
    ${fromProject.length ? T`<div class="mcp-project"><div class="set-label">Aus diesem Projekt (<code>.mcp.json</code>)</div>
      <div class="set-help">Das Projekt schlägt diese Server vor. Sie starten erst, wenn du sie übernimmst – sieh dir Befehl oder Adresse vorher an. Programme starten im Ordner dieses Projekts.
        Platzhalter wie <code>\${TOKEN}</code> trägst du danach über „Bearbeiten“ selbst ein.</div>
      ${fromProject.map((s) => `<div class="mcp-cmd"><b>${klar(s.name)}</b> <code>${klar(cmdline(s))}</code>${s.env_names.length ? ` <span class="set-help">· ${s.env_names.map((n) => `<code>${klar(`${n}=${s.env[n]}`)}</code>`).join(", ")}</span>` : ""}</div>`).join("")}
      <div class="card-actions"><button class="btn" id="mcpImport">Übernehmen</button></div></div>` : ""}
    <details class="mcp-add" id="mcpAdd"><summary>Server hinzufügen</summary>
      <div class="mcp-form">
        <label>Name<input class="set-input" id="mcpName" placeholder="z. B. jira"></label>
        <label>Art<select class="set-input" id="mcpKind"><option value="lokal">Programm auf diesem Rechner</option><option value="netz">Server im Netz (HTTP)</option></select></label>
        <div id="mcpNet" class="mcp-form" hidden>
        <label>Adresse<input class="set-input" id="mcpUrl" placeholder="https://mcp.beispiel.de/mcp"></label>
        <label>Schlüssel <small id="mcpKeyHint">(falls der Server einen verlangt)</small><input class="set-input" id="mcpKey" type="password" autocomplete="off" spellcheck="false"></label>
        <label class="db-check" id="mcpKeyDelRow" hidden><input type="checkbox" id="mcpKeyDel"> Gespeicherten Schlüssel löschen</label>
        <div class="set-help">Der Schlüssel wird als Kopfzeile <code>Authorization</code> geschickt und nur an diese Adresse.
          Verlangt der Server eine Anmeldung im Browser (OAuth), lass das Feld leer, speichere und klicke dann beim Server auf „Anmelden“.</div>
        <details id="mcpClientBox"><summary>Eigene Client-ID</summary><div class="mcp-form">
        <div class="set-help">Nur nötig, wenn die Anmeldung eine verlangt. Als Rückruf-Adresse trägst du beim Anbieter <code>http://127.0.0.1/callback</code> ein; der Port wechselt bei jeder Anmeldung.</div>
        <label>Client-ID<input class="set-input" id="mcpClient" autocomplete="off" spellcheck="false"></label>
        <label>Client-Secret <small id="mcpSecretHint">(falls der Anbieter eines ausgibt)</small><input class="set-input" id="mcpSecret" type="password" autocomplete="off" spellcheck="false"></label></div></details></div>
        <div id="mcpLocal" class="mcp-form">
        <label>Befehl<input class="set-input" id="mcpCmd" placeholder="z. B. npx oder C:\\Tools\\server.exe"></label>
        <label>Argumente<input class="set-input" id="mcpArgs" placeholder='z. B. -y @modelcontextprotocol/server-filesystem "C:\\Daten"'></label>
        <label>Umgebungswerte <small>(eine Zeile je Wert: NAME=wert; leer lassen = unverändert)</small><textarea class="set-input" id="mcpEnv" rows="3" placeholder="JIRA_URL=https://firma.atlassian.net&#10;JIRA_TOKEN=…"></textarea></label>
        <label class="db-check" ${d.open ? "" : "hidden"}><input type="checkbox" id="mcpHere"> Im Ordner dieses Projekts starten <small>(nur wenn der Server das braucht: Programme aus diesem Projekt können dabei ohne Rückfrage laufen)</small></label></div>
        <div class="card-actions"><button class="btn primary" id="mcpSave">Speichern und starten</button></div>
      </div></details>`;
  const reload = () => fillMcp();
  const mcpKind = (net) => { $("mcpKind").value = net ? "netz" : "lokal"; $("mcpNet").hidden = !net; $("mcpLocal").hidden = net; };
  $("mcpKind").onchange = () => mcpKind($("mcpKind").value === "netz");
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const s = d.servers.find((x) => x.name === c.dataset.name);
    c.querySelector("[data-mcp-on]").onchange = (e) => api("/api/mcp/save", { ...s, args: s.args, enabled: e.target.checked }).then(reload).catch((er) => toast(er.message));
    c.querySelector("[data-mcp-del]").onclick = () => { if (confirm(T`MCP-Server „${s.name}“ entfernen?`)) api("/api/mcp/remove", { name: s.name }).then(reload).catch((er) => toast(er.message)); };
    const r = c.querySelector("[data-mcp-retry]"); if (r) r.onclick = (e) => { e.preventDefault(); api("/api/mcp/retry", {}).then(reload).catch((er) => toast(er.message)); };
    c.querySelectorAll("[data-mcp-login]").forEach((b) => { b.onclick = () => { b.disabled = true; api("/api/mcp/" + b.dataset.mcpLogin, { name: s.name }).then(reload).catch((er) => { b.disabled = false; toast(er.message); }); }; });
    c.querySelector("[data-mcp-edit]").onclick = () => {
      $("mcpAdd").open = true; $("mcpName").value = s.name; $("mcpCmd").value = s.command; $("mcpHere").checked = !!s.im_projekt;
      mcpKind(!!s.url); $("mcpUrl").value = s.url || ""; $("mcpKey").value = ""; $("mcpKeyDel").checked = false;
      $("mcpKeyDelRow").hidden = !s.has_key;
      $("mcpClient").value = s.client_id || ""; $("mcpSecret").value = ""; $("mcpClientBox").open = !!s.client_id;
      $("mcpSecretHint").textContent = s.has_client_secret ? T("(gespeichert; leer lassen = unverändert)") : T("(falls der Anbieter eines ausgibt)");
      $("mcpKeyHint").textContent = s.has_key ? T("(gespeichert; leer lassen = unverändert)") : T("(falls der Server einen verlangt)");
      $("mcpArgs").value = s.args.map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(" ");
      $("mcpEnv").value = s.env_names.map((n) => n + "=").join("\n"); $("mcpName").focus();
    };
  });
  if ($("mcpImport")) $("mcpImport").onclick = () => api("/api/mcp/import", { summen: fromProject.map((s) => s.summe) }).then(reload).catch((e) => { toast(e.message); reload(); });
  $("mcpSave").onclick = () => {
    if ($("mcpKind").value === "netz") {
      if (!$("mcpUrl").value.trim()) return toast(T("Bitte eine Adresse angeben, die mit https:// beginnt."));
      return api("/api/mcp/save", { name: $("mcpName").value.trim() || "server", url: $("mcpUrl").value.trim(), key: $("mcpKey").value, key_remove: $("mcpKeyDel").checked, client_id: $("mcpClient").value, client_secret: $("mcpSecret").value, enabled: true })
        .then(reload).catch((e) => toast(e.message));
    }
    const env = {};
    $("mcpEnv").value.split("\n").forEach((l) => { const i = l.indexOf("="); if (i > 0) env[l.slice(0, i).trim()] = l.slice(i + 1).trim(); });
    api("/api/mcp/save", { name: $("mcpName").value.trim() || "server", command: $("mcpCmd").value.trim(), args: $("mcpArgs").value, env, im_projekt: $("mcpHere").checked, enabled: true })
      .then(reload).catch((e) => toast(e.message));
  };
}

async function fillLanguages() {
  const box = $("langBox");
  let d;
  try { d = await api("/api/languages"); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d || !d.languages) { box.innerHTML = T`<div class="set-help">Konnte nicht geprüft werden.</div>`; return; }
  const rows = d.languages.map((l) => `<div class="lang-card"><b>${esc(l.name)}</b><ul>${l.items.map((it) =>
    `<li class="${it.ok ? "ok" : "no"}"><span>${it.ok ? "✓" : "–"}</span>${esc(it.text)}</li>`).join("")}</ul>${l.action
    ? `<div class="lang-action"><button class="btn primary" data-langact="${esc(l.action.id)}">${esc(l.action.label)}</button>
       <div class="set-help">${esc(l.action.help)}</div></div>` : ""}</div>`).join("");
  const miss = d.missing.length ? T`<details class="lang-manual"><summary>Lieber selbst installieren</summary>
    <div class="set-help">Danach AI Code Assistant neu starten, damit es die Werkzeuge findet.</div>
    <div class="lang-missing">${d.missing.map((m) => {
      const cmd = !/^https?:/.test(m.install) && !m.install.includes(" (");
      return `<div class="lang-miss"><span>${esc(m.name)}</span>${cmd
        ? T`<code>${esc(m.install)}</code><button class="btn" data-copy="${esc(m.install)}" style="padding:2px 8px;font-size:12px">Kopieren</button>`
        : `<span class="set-help">${esc(m.install)}</span>`}</div>`;
    }).join("")}</div></details>` : "";
  box.innerHTML = `${toolsCardHtml(d.tools || [], d.tools_job || {})}<div id="toolsAlt"></div><div class="lang-grid">${rows}</div>${miss}`;
  wireToolsCard(box, d.tools || []);
  if (!(d.tools_job || {}).running) fillToolsAlt();
  box.querySelectorAll("[data-langact]").forEach((b) => b.onclick = async () => {
    b.disabled = true; b.textContent = T("Wird eingerichtet … (kann eine Minute dauern)");
    try {
      const r = await api("/api/" + b.dataset.langact + "/install", {});
      toast(r.message);
    } catch (e) { toast(e.message); }
    fillLanguages();
  });
  box.querySelectorAll("[data-copy]").forEach((b) => b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); toast(T("Kopiert")); } catch (e) { toast(b.dataset.copy); }
  });
}

function openSettings(tab) {
  if (typeof tab === "string") {
    settingsTab = SETTINGS_JUMP[tab] || (SETTINGS_PAGES.some(([k]) => k === tab) ? tab : "allgemein");
    settingsJump = SETTINGS_JUMP[tab] ? tab : "";
  }
  closeDrawer();
  const show = (k) => { settingsTab = k; renderSettingsTab(); $("setBody").scrollTop = 0; };
  openModal(T`<div class="settings">
    <nav class="set-nav" aria-label="Einstellungen"><h2>Einstellungen</h2>${SETTINGS_NAV.map(([name, pages]) =>
      `<div class="set-navgroup">${name ? `<div class="set-navhead">${name}</div>` : ""}${pages.map(([k, t, icon]) => `<button type="button" data-tab="${k}">${ic(icon)}<span>${t}</span></button>`).join("")}</div>`).join("")}
      <select id="setPick" aria-label="Bereich">${SETTINGS_NAV.map(([name, pages]) => {
        const o = pages.map(([k, t]) => `<option value="${k}">${t}</option>`).join("");
        return name ? `<optgroup label="${name}">${o}</optgroup>` : o;
      }).join("")}</select></nav>
    <div class="set-main"><h3 id="setTitle"></h3><div id="setBody"></div>
      <div class="set-foot"><span class="set-saved" id="setSaved" role="status"></span><button class="btn" id="sClose">Fertig</button></div></div></div>`);
  $("modalCard").querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => show(b.dataset.tab)));
  $("setPick").onchange = (e) => show(e.target.value);
  $("sClose").onclick = closeModal;
  renderSettingsTab();
}

// Speichert nur gültige Werte; sonst steht der Grund direkt unter dem Feld
function pruefeFeld(inp, grund) {
  const box = inp.closest(".set-row, .set-pad");
  box.querySelector(".set-fehler")?.remove();
  inp.toggleAttribute("aria-invalid", !!grund);
  if (grund) {
    box.appendChild(el("div", "set-fehler", esc(grund))).id = inp.id + "Fehler";
    inp.setAttribute("aria-describedby", inp.id + "Fehler");
    ansagen(grund);
  }
  return !grund;
}
const zahlGueltig = (inp) => pruefeFeld(inp, inp.value !== "" && inp.checkValidity() ? "" : T`Nicht gespeichert: Bitte eine ganze Zahl von ${inp.min} bis ${inp.max} eintragen.`);
const adresseGueltig = (inp, leer) => {
  const v = inp.value.trim();
  let ok = !v && leer;
  try { ok = ok || /^https?:$/.test(new URL(v).protocol); } catch { /* keine Adresse */ }
  return pruefeFeld(inp, ok ? "" : T("Nicht gespeichert: Bitte eine vollständige Adresse eintragen, die mit http:// oder https:// beginnt."));
};

async function saveSetting(values, rerender = false) {
  try {
    await api("/api/settings", values);
    await refresh();
    const s = $("setSaved");
    if (s) { s.textContent = T("✓ Gespeichert"); clearTimeout(s._t); s._t = setTimeout(() => (s.textContent = ""), 1800); }
    if (rerender) renderSettingsTab();
  } catch (e) { toast(e.message); }
}

function renderSettingsTab() {
  const body = $("setBody");
  if (!body) return;
  $("modalCard").querySelectorAll("[data-tab]").forEach((b) => {
    b.classList.toggle("on", b.dataset.tab === settingsTab);
    if (b.dataset.tab === settingsTab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  $("setPick").value = settingsTab;
  $("setTitle").textContent = SETTINGS_PAGES.find(([k]) => k === settingsTab)[1];
  body.innerHTML = settingsPage(settingsTab);
  if (settingsJump) { const t = $("setp-" + settingsJump); settingsJump = ""; if (t) requestAnimationFrame(() => t.scrollIntoView({ block: "start" })); }
  body.querySelectorAll('input[name="sBackend"]').forEach((r) => (r.onchange = () => saveSetting({ backend: r.value }, true)));
  if ($("sModels")) $("sModels").onclick = () => { closeModal(); openModels(); };
  if ($("langBox")) fillLanguages();
  if ($("linuxBox")) fillLinux();
  if ($("pluginBox")) fillPlugins();
  if ($("skillBox")) fillSkills();
  if ($("rollenBox")) fillRollen();
  if ($("dbBox")) fillDb();
  if ($("sshBox")) fillSsh();
  if ($("zugangBox")) fillZugaenge();
  if ($("freigabeBox")) fillFreigabe();
  if ($("mcpBox")) fillMcp();
  bindDiagnose();
  if ($("sUrlSave")) {
    const save = () => adresseGueltig($("sUrl")) && saveSetting(S.settings.backend === "ollama" ? { ollama_url: $("sUrl").value.trim() } : { openai_url: $("sUrl").value.trim() }, true);
    $("sUrlSave").onclick = save;
    $("sUrl").onkeydown = (e) => { if (e.key === "Enter") save(); };
  }
  if ($("sTune")) {
    bindTuning();
    const b = $("tuneBtn");
    if (b) { const orig = b.onclick; b.onclick = async () => { await orig(); renderSettingsTab(); }; }
  }
  if ($("ghBox")) bindGithubSettings();
  if ($("sUnload")) $("sUnload").onchange = (e) => saveSetting({ unload_on_exit: e.target.checked });
  if ($("sAuto")) $("sAuto").onchange = (e) => saveSetting({ auto_update: e.target.checked });
  if ($("sZoomIn")) {
    $("sZoomIn").onclick = () => zoomStep(1);
    $("sZoomOut").onclick = () => zoomStep(-1);
    $("sZoomReset").onclick = () => setZoom(1);
  }
  if ($("sLanguage")) {
    $("sLanguage").onchange = async (e) => { await saveSetting({ language: e.target.value }); location.reload(); };   // feste Texte entstehen beim Laden
  }
  if ($("sPlan")) $("sPlan").onchange = (e) => saveSetting({ plan_mode: e.target.value });
  if ($("sLint")) $("sLint").onchange = (e) => saveSetting({ lint: e.target.checked });
  if ($("sTaskBranch")) $("sTaskBranch").onchange = (e) => saveSetting({ task_branch: e.target.checked });
  if ($("sPrFix")) $("sPrFix").onchange = (e) => saveSetting({ pr_beheben: e.target.checked });
  if ($("sPrWatch")) $("sPrWatch").onchange = (e) => saveSetting({ pr_beobachten: e.target.checked });
  if ($("sHerkunft")) $("sHerkunft").onchange = (e) => saveSetting({ herkunft: e.target.checked });
  if ($("sNotify")) $("sNotify").onchange = (e) => saveSetting({ notify_done: e.target.checked });
  if ($("sNachrichten")) $("sNachrichten").onchange = (e) => saveSetting({ nachrichten: e.target.checked });
  if ($("sNotizen")) $("sNotizen").onchange = (e) => saveSetting({ notizen: e.target.checked });
  if ($("sSandbox")) $("sSandbox").onchange = (e) => saveSetting({ sandbox: e.target.checked });
  if ($("sReview")) $("sReview").onchange = (e) => saveSetting({ rule_review: e.target.checked });
  if ($("sSelftest")) $("sSelftest").onchange = (e) => saveSetting({ selftest: e.target.checked });
  if ($("sBeweis")) $("sBeweis").onchange = (e) => saveSetting({ beweis: e.target.checked });
  if ($("sOcr")) $("sOcr").onchange = (e) => saveSetting({ ocr: e.target.checked });
  document.querySelectorAll('input[name="sWeb"]').forEach((r) => (r.onchange = () => saveSetting({ web_access: r.value })));
  if ($("sWebKeySave")) $("sWebKeySave").onclick = () => { const k = $("sWebKey").value.trim(); if (k) saveSetting({ web_ollama_key: k }, true); };
  if ($("sWebKeyDel")) $("sWebKeyDel").onclick = () => saveSetting({ web_ollama_key: "" }, true);
  if ($("sWebKeyGet")) $("sWebKeyGet").onclick = () => openUrl("https://ollama.com/settings/keys");
  if ($("sEngine")) $("sEngine").onchange = (e) => saveSetting({ web_engine: e.target.value });
  if ($("sSearx")) $("sSearx").onchange = (e) => adresseGueltig(e.target, true) && saveSetting({ web_searxng_url: e.target.value.trim() });
  if ($("sCheck")) $("sCheck").onclick = () => api("/api/update/check", {}).catch((e) => toast(e.message));
  bindUpdateActions();
  if ($("sTools")) $("sTools").onchange = (e) => saveSetting({ tool_mode: e.target.value });
  if ($("sMmap")) {
    $("sMmap").onchange = (e) => saveSetting({ ollama_no_mmap: { auto: "auto", aus: true, an: false }[e.target.value] });
  }
  if ($("sStepsAuto")) $("sStepsAuto").onchange = (e) => saveSetting({ steps_auto: e.target.checked });
  if ($("sSteps")) $("sSteps").onchange = (e) => zahlGueltig(e.target) && saveSetting({ max_steps: +e.target.value });
  if ($("sTimeout")) $("sTimeout").onchange = (e) => zahlGueltig(e.target) && saveSetting({ command_timeout: +e.target.value });
  if ($("sCopyDir")) $("sCopyDir").onclick = () => navigator.clipboard.writeText(S.data_dir || "").then(() => toast(T("Pfad kopiert.")), () => toast(S.data_dir));
}

let speedRows = null;   // laufender Geschwindigkeitstest: Liste der Schritte
let lastSpeed = null;   // letztes Testergebnis

// ---- Diagnosepaket: alle Verläufe und Messwerte als eine ZIP-Datei (ohne Schlüssel)
function diagnoseHtml() {
  return T`<p class="explain">Klappt etwas nicht, legt dieser Knopf alles Nötige für die Fehlersuche als ZIP-Datei in „Downloads“ ab: Verläufe,
      Messwerte, Vergleichsprotokolle, Einstellungen, Angaben zu deinem Rechner und das Fehlerprotokoll. Verschickt wird nichts.</p>
    <div class="verdict"><b>Vor dem Weitergeben hineinsehen:</b> Schlüssel und Passwörter, die die App kennt oder an Form und Namen erkennt, sind entfernt. Einzelne können trotzdem stehen bleiben. Dateipfade und Code aus
      deinen Aufgaben stehen aber drin. Häng den Bericht deshalb nicht an öffentliche Beiträge an.</div>
    <p class="explain">Fehler melden: <a href="https://github.com/Exc3pt10n/ai-code-assistant/issues" target="_blank" rel="noopener">Issues auf GitHub</a>. Dort genügt eine Beschreibung ohne den Bericht.</p>
    <div class="diag-row"><button class="btn diag-btn">${ic("file")} Fehlerbericht speichern</button>
      <button class="btn ghost diag-log" title="Zeigt die Datei app.log im Explorer – technische Fehlermeldungen mit Ablauf. Bekannte Schlüssel sind entfernt, sieh vor dem Weitergeben trotzdem nach">Fehlerprotokoll zeigen</button>
      <span class="diag-out muted"></span></div>`;
}

function bindDiagnose() {
  document.querySelectorAll("[data-notice]").forEach((b) => {
    b.onclick = async () => {
      try { await api("/api/notices/reveal", { which: b.dataset.notice }); }
      catch (e) { toast(e.message, 5000); }
    };
  });
  document.querySelectorAll(".diag-log").forEach((b) => {
    b.onclick = async () => {
      try { const r = await api("/api/log/reveal", {}); toast(T("Fehlerprotokoll: ") + r.path, 6000); }
      catch (e) { toast(e.message, 5000); }
    };
  });
  document.querySelectorAll(".diag-btn").forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      try {
        const r = await api("/api/diagnose", {});
        const out = b.parentElement.querySelector(".diag-out");
        if (out) out.innerHTML = T`Gespeichert: <code class="set-path">${esc(r.path)}</code>${r.hinweis ? `<div>${esc(r.hinweis)}</div>` : ""}`;
        toast(T("Fehlerbericht gespeichert: ") + r.path, 8000);
      } catch (e) { toast(e.message, 6000); }
      b.disabled = false;
    };
  });
}

// Messwerte & Vergleich: Seitenleiste mit drei Reitern
const STATS_TABS = [["vergleich", T("Modellvergleich")], ["tempo", T("Tempo")], ["bericht", T("Fehlerbericht")]];
let statsTab = prefs.get("aica.statsTab") || "vergleich";

function sessionStatsHtml() {
  const s = S && S.session_stats;
  if (!s || !s.turns) {
    return T`<h3>Diese Sitzung</h3><p class="explain">Noch keine Aufgaben. Nach jeder Aufgabe misst AI Code Assistant, wofür die
      Zeit gebraucht wurde (auch in <code>messungen.jsonl</code> im Datenordner).</p>`;
  }
  const load = s.load_ms || 0, wait = s.wait_ms || 0;
  const other = Math.max(0, s.total_ms - s.prompt_ms - s.gen_ms - s.tool_ms - load - wait);
  const parts = [[T("Lesen (Eingabe verarbeiten)"), s.prompt_ms, "#6366f1"], [T("Schreiben (Antwort erzeugen)"), s.gen_ms, "#22c55e"],
    [T("Werkzeuge (Suche, Tests …)"), s.tool_ms, "#f59e0b"], [T("Modell laden"), load, "#ef4444"],
    [T("Warten auf deine Antwort"), wait, "#0ea5e9"], [T("Sonstiges"), other, "#94a3b8"]]
    .filter((p, i) => i < 3 || p[1] > 0);
  const tot = parts.reduce((a, p) => a + p[1], 0) || 1;
  const reread = s.read_chars ? Math.round((100 * s.reread_chars) / s.read_chars) : 0;
  return T`<h3>Diese Sitzung</h3>
    <div class="bar">${parts.map((p) => `<div style="width:${(100 * p[1]) / tot}%;background:${p[2]}" title="${p[0]}"></div>`).join("")}</div>
    <div class="legend">${parts.map((p) => `<span style="--c:${p[2]}">${p[0]}: ${fmtMs(p[1])}</span>`).join("")}</div>
    <table>
      <tr><td>Aufgaben</td><td>${s.turns}</td></tr>
      <tr><td>Gesamtzeit</td><td>${fmtMs(s.total_ms)}</td></tr>
      <tr><td>Eingabe-Token (inkl. Zwischenspeicher)</td><td>${fmtNum(s.prompt_tokens)}</td></tr>
      <tr><td>Token geschrieben</td><td>${fmtNum(s.completion_tokens)}</td></tr>
      <tr><td>Schreibtempo</td><td>${s.gen_ms ? (s.completion_tokens / (s.gen_ms / 1000)).toFixed(1).replace(".", KOMMA) + T(" Token/s") : "–"}</td></tr>
      <tr><td title="Wie viel Lesearbeit ein Vorab-Speicher einsparen könnte">Unveränderten Code erneut gelesen</td><td>${reread} %</td></tr>
    </table>`;
}

function openStats(tab) {
  if (tab) statsTab = tab;
  if (!STATS_TABS.some(([k]) => k === statsTab)) statsTab = "vergleich";
  prefs.set("aica.statsTab", statsTab);
  const d = $("drawer");
  let body;
  if (statsTab === "tempo") {
    body = T`<h3>Geschwindigkeitstest</h3>
      <p class="explain">Misst in etwa 30 Sekunden, wie schnell ${esc((S && S.settings.model) || T("dein Modell"))} liest und schreibt. Jede Zeile kommt den
        Anfragen der App einen Schritt näher. Fällt eine stark ab, steckt dort die Bremse.</p>
      <div id="speedBox">${renderSpeed()}</div>
      <div class="modal-actions"><button class="btn" id="speedBtn" ${speedRows ? "disabled" : ""}>Geschwindigkeit testen</button></div>
      ${tuningHtml()}
      ${sessionStatsHtml()}`;
  } else if (statsTab === "bericht") {
    body = diagnoseHtml();
  } else {
    body = T`<p class="explain">Welches Modell taugt auf deinem Rechner zum Programmieren? Alle gewählten Modelle lösen dieselben Aufgaben.
      Bewertet wird mit automatischen Prüfungen, die das Modell nicht sieht. Dein Projekt bleibt unverändert.</p><div id="cmpBox">${renderCompare()}</div>`;
  }
  d.innerHTML = T`<div class="drawer-head"><h2>Messwerte &amp; Vergleich</h2>
      <button class="icon-btn" id="dClose" title="Schließen (Esc)" aria-label="Schließen">✕</button></div>
    <nav class="drawer-tabs" aria-label="Bereich">${STATS_TABS.map(([k, t]) => `<button data-stab="${k}" class="${k === statsTab ? "on" : ""}"${k === statsTab ? ' aria-current="true"' : ""}>${esc(t)}</button>`).join("")}</nav>
    <div class="drawer-body">${body}</div>`;
  if (d.hidden) drawerFrom = document.activeElement;
  d.hidden = $("drawerBackdrop").hidden = false;
  if (!d.contains(document.activeElement)) d.focus({ preventScroll: true });
  $("dClose").onclick = closeDrawer;
  d.querySelectorAll("[data-stab]").forEach((b) => (b.onclick = () => { openStats(b.dataset.stab); d.scrollTop = 0; }));
  if (statsTab === "tempo") { $("speedBtn").onclick = runSpeedtest; bindTuning(); }
  else if (statsTab === "bericht") bindDiagnose();
  else bindCompare();
}

// ------------------------------------------------------------------ Speichersparmodus (Ollama)
function tuningHtml() {
  const t = S && S.ollama_tuning;
  if (!t || !t.supported) return "";
  if (t.active && t.effective !== false) return T`<p class="explain">✓ Speichersparmodus für Ollama ist eingeschaltet${t.effective ? T(" und laut Ollama-Protokoll aktiv") : ""}.</p>`;
  if (t.active) return T`<div class="verdict"><b>Speichersparmodus eingestellt, aber Ollama nutzt ihn noch nicht</b> (laut Ollama-Protokoll).
    Bitte Ollama von Hand neu starten: unten rechts in der Taskleiste auf das Lama-Symbol (evtl. erst auf ^) →
    „Quit Ollama“, dann Ollama über das Startmenü wieder öffnen. Danach diese Ansicht schließen und wieder öffnen.</div>`;
  return T`<div class="verdict"><b>Tipp für 8-GB-Grafikkarten:</b> Im Speichersparmodus legt Ollama seinen Zwischenspeicher
    mit halber Größe ab. Dann passt etwa doppelt so viel Kontext in den Grafikspeicher – z. B. bei qwen3:8b. Die Qualität
    leidet dabei kaum. Setzt zwei Einstellungen für deinen Windows-Benutzer und startet Ollama neu.
    <div class="modal-actions"><button class="btn" id="tuneBtn">Speichersparmodus einschalten</button></div></div>`;
}

function bindTuning() {
  const b = $("tuneBtn");
  if (!b) return;
  b.onclick = async () => {
    b.disabled = true;
    b.textContent = T("wird eingerichtet …");
    try { const r = await api("/api/ollama_tuning", {}); toast(r.message, 8000); }
    catch (e) { toast(e.message, 8000); }
    await refresh();
    if (!$("drawer").hidden) openStats();
  };
}

// ------------------------------------------------------------------ Modellvergleich
const cmpSel = new Set();
const NOTHINK = "|ohne-nachdenken";
let cmpQuality = false;
let cmpRepeats = 3;
let cmpCloudCtx = 0;      // 0 = groß (wie in der Cloud)
let cmpSuite = "";            // gewählter Umfang; leer = passend zum Rechner (cmpFit)
let cmpLangs = null;          // gewählte Programmiersprachen; null = Grundsprachen
let cmpLive = null;      // {status, rows:[{model, task, ok, detail, seconds, out_tokens, tps}]} während des Laufs
let cmpTimer = null;

function fmtDur(sec) {
  sec = Math.max(0, Math.round(sec));
  const m = Math.floor(sec / 60), s = sec % 60;
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(s).padStart(2, "0")} h`
    : `${m}:${String(s).padStart(2, "0")} min`;
}

// Fortschritt des laufenden Vergleichs: Gesamtbalken, aktuelle Aufgabe, letzter Schritt, Laufzeit
function cmpProgressHtml(c) {
  const p = (cmpLive && cmpLive.prog) || (c && c.progress) || {};
  const status = (cmpLive && cmpLive.status) || T("läuft …");
  const done = p.done || 0, total = p.total || 0;
  let h = "";
  if (total) {
    h += T`<div class="cmp-bar" title="${done} von ${total} Aufgaben fertig"><span style="width:${Math.round(100 * done / total)}%"></span></div>
      <div class="cmp-prog-head"><b>${done} von ${total} Aufgaben fertig</b></div>`;
  }
  if (p.task && !(cmpLive && cmpLive.loading)) {
    h += T`<div class="cmp-prog-task">${esc(p.model || "")} · Aufgabe ${p.index || done + 1}${total ? T` von ${total}` : ""}: <b>${esc(p.task)}</b></div>
      <div class="cmp-prog-step muted">${p.steps ? T`Schritt ${p.steps}` : T("Modell überlegt")} · ${p.calls || 0} ${p.calls === 1 ? T("Modellaufruf") : T("Modellaufrufe")} ·
        <span id="cmpElapsed" data-start="${p.started || 0}">${p.started ? fmtDur(Date.now() / 1000 - p.started) : ""}</span>
        ${p.label ? T`<br>zuletzt: ${esc(p.label)}` : ""}</div>`;
  } else {
    h += `<div class="muted">${esc(status)}</div>`;
  }
  if (cmpLive && cmpLive.loaded) h += `<small class="muted">${esc(cmpLive.loaded)}</small>`;
  return h;
}

function tickCompare() {
  const el = document.getElementById("cmpElapsed");
  if (!el) { clearInterval(cmpTimer); cmpTimer = null; return; }
  const st = Number(el.dataset.start);
  if (st) el.textContent = fmtDur(Date.now() / 1000 - st);
}

// Umfang, der zu Rechner und Modell passt: ohne Grafikkarte der Kurztest, sonst nach Speicher (Grenzen wie in config.PROFILES)
function cmpFit() {
  if (S && isCloudModel(S.settings.model)) return "sehrschwer";
  const mem = S && modelMem();
  if (!mem) return "sammlung";
  return mem.kind === "ram" ? "standard" : mem.gb >= 22 ? "sehrschwer" : mem.gb >= 15 ? "schwer" : "sammlung";
}
const cmpNow = () => cmpSuite || cmpFit();

const isLevel = (s) => !!s && s.gruppe === "stufe";
const cmpFound = () => ((S && S.compare && S.compare.suites) || []).find((x) => x.id === cmpNow());
// Programmiersprachen einer Stufe. ABAP erscheint nur, wenn das Werkzeug dafür da ist: Die meisten brauchen es nicht
const levelLangs = (s) => Object.keys(s.sprachen || {}).filter((l) => l !== "ABAP" || !(S.compare.fehlt || {})[l]);
const pickedLangs = (s) => levelLangs(s).filter((l) => (cmpLangs || S.compare.grundsprachen || []).includes(l) && !(S.compare.fehlt || {})[l]);
const cmpCount = (s) => !s ? 0 : s.id === "projekt" ? cal().aufgaben.filter((t) => t.bestaetigt).length
  : isLevel(s) ? pickedLangs(s).reduce((n, l) => n + s.sprachen[l], 0) : s.anzahl;

// Schritt 1: drei Stufen als Karten, dazu die Programmiersprachen; alles andere darunter zum Aufklappen
function cmpTasksHtml(c, suites, cur) {
  const fit = cmpFit(), fehlt = c.fehlt || {}, langs = (x) => Object.entries(x.sprachen || {}).map(([k, n]) => `${n} ${k}`).join(", ");
  const cards = suites.filter(isLevel).map((x) => `<label class="cmp-level${x.id === cur.id ? " on" : ""}">
      <span class="cmp-level-head"><input type="radio" name="cmpLevel" value="${esc(x.id)}" ${x.id === cur.id ? "checked" : ""}> <b>${esc(x.kurz)}</b></span>
      <span>${esc(x.hinweis)}</span><small>${esc(x.fuer)}</small>${x.id === fit ? T('<small class="cmp-fit">Empfohlen für dich</small>') : ""}</label>`).join("");
  let h = T`<h3 class="cmp-step">1. Aufgaben</h3><div class="cmp-levels" role="radiogroup" aria-label="Schwierigkeit">${cards}</div>`;
  if (isLevel(cur)) {
    const da = levelLangs(cur).filter((l) => !fehlt[l]), weg = levelLangs(cur).filter((l) => fehlt[l]), an = pickedLangs(cur);
    h += T`<div class="cmp-langs" role="group" aria-label="Programmiersprachen"><span>Programmiersprachen</span>${da.map((l) =>
      `<label class="chip"><input type="checkbox" data-cmplang="${esc(l)}" ${an.includes(l) ? "checked" : ""}> ${esc(l)} <small>${cur.sprachen[l]}</small></label>`).join("")}</div>
      <p class="explain">Wähle, womit du arbeitest. Die Zahl sagt, wie viele Aufgaben es in dieser Stufe gibt.${weg.length ? " " + T`Nicht wählbar: ${esc(weg.map((l) => `${l} (${fehlt[l]})`).join(", "))}.` : ""}</p>
      ${an.length ? "" : T`<p class="explain cmp-warn">${ic("info")} Bitte mindestens eine Programmiersprache auswählen.</p>`}`;
  }
  const gruppen = [["kurz", T("Kurz und Besonderes")], ["code", T("Mit deinem Code")], ["sap", "SAP"]];
  h += T`<details class="cmp-more"${isLevel(cur) ? "" : " open"}><summary>Etwas anderes messen …</summary>
    <select id="cmpSuite" aria-label="Andere Aufgaben" class="cmp-wide">${isLevel(cur) ? T('<option value="" selected>Bitte auswählen</option>') : ""}${gruppen.map(([g, name]) =>
      `<optgroup label="${esc(name)}">${suites.filter((x) => x.gruppe === g).map((x) => `<option value="${esc(x.id)}" ${x.id === cur.id ? "selected" : ""}>${esc(x.titel)} (${x.anzahl})</option>`).join("")}</optgroup>`).join("")}</select>
    ${isLevel(cur) ? "" : `<p class="explain">${esc(cur.hinweis)}${isColl(cur.id) && langs(cur) ? ` · ${esc(langs(cur))}` : ""}</p>`}
    ${cur.id === fit ? T`<p class="explain">${ic("info")} Empfohlen für dich: Ohne Grafikkarte dauert jede Aufgabe viele Minuten. Löst das Modell den Kurztest, nimm als Nächstes die leichten Aufgaben.</p>` : ""}
    ${cur.id === "ui5" && fehlt.JavaScript ? T`<p class="explain cmp-warn">${ic("info")} node ist nicht installiert: Diese Aufgaben werden übersprungen (nicht als Fehler gezählt).</p>` : ""}
    ${cur.id === "eigene" ? ownTasksHtml(cur.tasks || []) : ""}
    ${cur.id === "projekt" ? calHtml() : ""}
    ${cur.id === "gross" ? T`<p class="explain">${ic("info")} Ohne Internetverbindung beim ersten Lauf werden die Aufgaben übersprungen (nicht als Fehler gezählt).</p>` : ""}</details>`;
  return h;
}

function renderCompare() {
  const c = (S && S.compare) || {};
  const running = c.running || cmpLive;
  if (running && !cmpTimer) cmpTimer = setInterval(tickCompare, 1000);
  const installed = (S && S.models) || [];
  if (!cmpSel.size && S && S.settings.model) cmpSel.add(S.settings.model);
  const names = installed.map((m) => m.name);
  const sugg = (c.suggestions || []).filter((g) => !names.includes(g.name));
  const pull = S && S.pulling && !S.pulling.done ? S.pulling : null;
  const entries = [];
  installed.forEach((m) => {
    entries.push({ key: m.name, size: m.size_gb, think: m.thinking });
  });
  const ready = [...cmpSel].filter((m) => names.includes(m.replace(NOTHINK, "")));
  const calBlock = calBlocked();                    // Eichung: noch keine bestätigte Aufgabe oder die Suche läuft
  const suites = c.suites || [];
  let h = "";
  // 1. Aufgaben
  if (!running && suites.length) {
    h += cmpTasksHtml(c, suites, cmpFound() || suites[0]);
  }
  // 2. Modelle
  if (!running) h += T`<h3 class="cmp-step">2. Modelle</h3>`;
  const pick = (key) => `data-model="${esc(key)}" ${cmpSel.has(key) ? "checked" : ""} ${running ? "disabled" : ""}`;
  h += `<div class="cmp-models">${entries.map((e) => `<div class="cmp-model"><label><input type="checkbox" ${pick(e.key)}> <span>${esc(e.key)}</span></label>
      ${e.think ? T`<label class="cmp-nothink" title="Dasselbe Modell ohne Nachdenken vor der Antwort: schneller, aber oft schlechter. Beides gewählt zeigt den Unterschied."><input type="checkbox" ${pick(e.key + NOTHINK)} aria-label="${esc(e.key)} ohne Nachdenken"> ohne Nachdenken</label>` : ""}
      ${isCloudModel(e.key) ? T('<small title="Läuft auf den Servern von Ollama">☁ Cloud</small>') : e.size ? `<small>${String(e.size).replace(".", KOMMA)} GB</small>` : ""}</div>`).join("")
      || T('<p class="explain">Noch keine Modelle installiert.</p>')}</div>`;
  if (!running) {
    h += T`<details class="cmp-more"${pull ? " open" : ""}><summary>Weiteres Modell herunterladen …</summary>
      <p class="explain">Vorschläge (Verfügbarkeit bei Ollama kann sich ändern). Modelle, die größer sind als dein
        Grafikspeicher, laufen teilweise auf dem Prozessor – deutlich langsamer.</p>
      <div class="cmp-sugg">${sugg.map((g) => `<button class="chip" data-pull="${esc(g.name)}" title="${esc(g.hint)}">
        ${esc(g.name)} · ${g.gb ? String(g.gb).replace(".", KOMMA) + " GB" : T("Größe unbekannt")}</button>`).join("")}</div>
      <div class="cmp-pullrow"><input id="cmpPullName" aria-label="Modellname" placeholder="Modellname, z. B. qwen3:8b">
        <button class="btn" id="cmpPullBtn" ${pull ? "disabled" : ""}>Herunterladen</button></div>
      ${pull ? `<p class="explain" id="cmpPullText">${esc(pull.model)}: ${esc(pull.status)}${pull.total ? T` · ${fmtGB(pull.completed)} von ${fmtGB(pull.total)}` : ""}</p>` : ""}
    </details>`;
  }
  // 3. Ablauf
  if (!running) {
    const cloud = ready.some((m) => isCloudModel(m.replace(NOTHINK, "")));
    h += T`<h3 class="cmp-step">3. Ablauf</h3>
    <div class="cmp-opts">
      <label title="Ein einzelner Lauf ist bei kleinen Modellen oft Zufall">Durchläufe
        <select id="cmpRepeats">${[1, 2, 3, 5].map((n) => `<option ${n === cmpRepeats ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      ${cloud ? T`<label title="Zeigt, was dasselbe Modell auf einem eigenen Rechner schaffen würde. 24/16 GB sind Schätzungen; lokal rechnet das Modell außerdem meist ungenauer (4 Bit).">Kontext (Cloud)
        <select id="cmpCloudCtx">${[[0, T("groß · 65.536")], [-1, T("wie in der App")], [32768, T("wie 24 GB · 32.768")], [16384, T("wie 16 GB · 16.384")]].map(([v, t]) => `<option value="${v}" ${v === cmpCloudCtx ? "selected" : ""}>${t}</option>`).join("")}</select></label>` : ""}
    </div>
    <details class="cmp-more"${cmpQuality ? " open" : ""}><summary>Qualitätstest …</summary>
      <label class="check cmp-quality"><input type="checkbox" id="cmpQuality" ${cmpQuality ? "checked" : ""}>
        Voller Kontext und kein Zeitlimit je Aufgabe</label>
      <p class="explain">Zeigt, was ein lokales Modell mit mehr Grafikspeicher lösen würde. Läuft teilweise auf dem
        Prozessor und dauert sehr lange (pro Modell bis zu einigen Stunden) – am besten über Nacht.</p>
    </details>`;
  }
  const cur = cmpFound(), count = cmpCount(cur);
  if (!running && ready.length && count) {
    const n = count * cmpRepeats * ready.length;
    h += T`<p class="explain" id="cmpEffort">Versuche: ${n} (Aufgaben × Durchläufe × Modelle)${cmpQuality ? "" : T`, jeder höchstens ${Math.round(Math.max(420, cur.zeitlimit || 0) / 60)} Minuten`}. Solange nimmt die App keine Aufträge an.</p>`;
  }
  h += `<div class="modal-actions">${running
    ? T`<div class="cmp-progress">${cmpProgressHtml(c)}</div><button class="btn" id="cmpStop">Abbrechen</button>`
    : pull ? T`<span class="muted">Bitte warten, bis der Download fertig ist.</span>`
    : T`<button class="btn primary" id="cmpStart" ${ready.length && !calBlock && !(isLevel(cur) && !count) ? "" : "disabled"}>Vergleich starten (${ready.length} Modell${ready.length === 1 ? "" : "e"})</button>`}</div>`;
  if (cmpLive && cmpLive.rows.length) {
    // Eine Spalte „Modell“ nur, wenn mehrere Modelle laufen; lange Fehlertexte gekürzt (voller Text beim Darüberfahren)
    const many = new Set(cmpLive.rows.map((r) => r.model)).size > 1;
    const runs = cmpLive.rows.some((r) => r.run > 1);
    const short = (t) => (t && t.length > 170 ? t.slice(0, 167) + " …" : t || "");
    h += T`<table class="cmp-table cmp-live"><tr>${many ? T("<th>Modell</th>") : ""}<th>Aufgabe</th><th>Ergebnis</th><th class="cmp-time">Zeit</th></tr>${cmpLive.rows.map((r) =>
      `<tr>${many ? `<td>${esc(r.model)}</td>` : ""}<td>${isColl(cmpLive.suite) && r.sprache ? `<small>${esc(r.sprache)}</small> ` : ""}${esc(r.task)}${runs && r.run ? T` <small>· Lauf ${r.run}</small>` : ""}</td><td class="${r.skipped ? "" : r.ok ? "good" : "warn"}" title="${esc(r.detail || "")}">${r.skipped ? "–" : r.ok ? "✓" : "✗"} ${esc(short(r.detail))}</td>
       <td class="cmp-time">${r.seconds ? (r.seconds >= 90 ? fmtDur(r.seconds) : String(r.seconds).replace(".", KOMMA) + " s") : "–"}</td></tr>`).join("")}</table>`;
  } else if (!running && c.last) {
    h += `<h3 class="cmp-step">${c.last.gegenprobe ? T("Gegenprobe") : T("Letztes Ergebnis")}</h3>` + crossVerdictHtml(c.last)
      + renderCompareResult(c.last) + crossOfferHtml(c.last);
  }
  return h;
}

// Titel einer Aufgabe in der heutigen Sprache; gelöschte eigene Aufgaben behalten den gespeicherten
function cmpTitle(t) {
  for (const s of (S.compare && S.compare.suites) || []) {
    const x = (s.tasks || []).find((y) => y.id === t.id);
    if (x) return x.titel;
  }
  return t.task;
}

// „22.12.2026, 01:32“ oder „Dec 22, 2026, 1:32 AM“: Tag und Monat dürfen nicht verwechselt werden
function fmtStand(zeit, uhr = true) {
  const d = new Date(String(zeit || "").replace(" ", "T"));
  return isNaN(d) ? String(zeit || "–") : d.toLocaleString(LOCALE, uhr ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" });
}

const cmpTimeout = (t) => !!t.zeitlimit || /^(Zeitlimit|Time limit) \(/.test(t.detail || "");
const cmpCounted = (r) => (r.tasks || []).filter((t) => !t.skipped);
const cmpPts = (t) => (t.score != null ? t.score : t.ok ? 1 : 0);
const cmpSec = (v) => (v == null ? "–" : v >= 90 ? fmtDur(v) : `${Math.round(v)} s`);
const cmpRate = (r) => (r.error || !r.attempts ? -1 : r.solved / r.attempts);

function cmpMedian(xs) {
  const a = xs.slice().sort((x, y) => x - y), m = a.length >> 1;
  return !a.length ? null : a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}

// Ergebnis: eine Zeile je Modell, die Aussage dazu, darunter aufklappbar je Sprache, je Aufgabe und das Protokoll
function renderCompareResult(last) {
  const res = (last.results || []).map((r) => (r.attempts == null && !r.error ? { ...r, attempts: cmpCounted(r).length } : r))
    .sort((a, b) => cmpRate(b) - cmpRate(a));
  if (!res.length) return last.error ? T`<div class="verdict">Fehler: ${esc(last.error)}</div>` : "";
  const num = (v, suf = "") => (v == null ? "–" : String(v).replace(".", KOMMA) + suf);
  const ok = res.filter((r) => !r.error);
  const suite = ((S.compare && S.compare.suites) || []).find((x) => x.id === (last.suite || "standard"));
  const hasPts = ok.some((r) => r.points != null && r.points !== r.solved);
  const hasLimit = ok.some((r) => cmpCounted(r).some(cmpTimeout));
  const cols = 4 + hasPts + hasLimit;
  const head = T`<tr><th>Modell</th><th>Gelöst</th>${hasPts ? T('<th title="Je Aufgabe der Anteil bestandener Teilprüfungen. Eine halb gelöste Aufgabe zählt 0,5.">Teilpunkte</th>') : ""}${hasLimit ? T('<th title="So oft lief die Zeit ab, bevor das Modell fertig war. Zählt als nicht gelöst.">Zeitlimit</th>') : ""}<th title="Median: Die Hälfte der Aufgaben ging schneller, die andere Hälfte dauerte länger.">Zeit je Aufgabe</th><th title="So schnell schreibt das Modell">Token/s</th></tr>`;
  const rows = res.map((r) => {
    if (r.error) return `<tr><td><b>${esc(r.model)}</b></td><td colspan="${cols - 1}" class="warn">${esc(r.error)}</td></tr>`;
    const ts = cmpCounted(r), cloud = isCloudModel((r.model || "").split(" ")[0]);
    const where = [cloud ? T("läuft in der Cloud") : r.gpu_percent == null ? "" : r.gpu_percent + T(" % im Grafikspeicher"),
      r.num_ctx ? T`Kontext ${fmtNum(r.num_ctx)}` : "", r.quality ? T("Qualitätstest") : ""].filter(Boolean).join(" · ");
    return `<tr><td class="cmp-name"><b>${esc(r.model)}</b><small>${esc(where)}</small></td><td><b>${r.solved} / ${r.attempts}</b></td>${hasPts ? `<td>${num(r.points)}</td>` : ""}${hasLimit
      ? `<td>${ts.filter(cmpTimeout).length || "–"}</td>` : ""}<td title="${esc(T`Zusammen ${cmpSec(r.seconds)}`)}">${cmpSec(cmpMedian(ts.map((t) => t.seconds || 0)))}</td><td>${num(r.tps)}</td></tr>`;
  }).join("");
  const late = ok.map((r) => [r, cmpCounted(r).filter((t) => !t.ok && cmpTimeout(t) && cmpPts(t) >= 1).length]).filter((x) => x[1])
    .map(([r, n]) => T`${esc(r.model)}: ${n} von ${r.attempts}`).join(" · ");
  const lateHtml = late ? T`<p class="explain">Am Zeitlimit schon richtig, das Modell war aber noch nicht fertig (zählt als nicht gelöst): ${late}</p>` : "";
  const skipped = ok.some((r) => (r.tasks || []).some((t) => t.skipped)) ? T('<p class="explain">Übersprungene Aufgaben zählen nicht mit.</p>') : "";
  const runs = Math.max(1, ...ok.map((r) => r.repeats || 1));
  const once = runs === 1 && !last.stopped && ok.length ? T('<p class="explain">Nur ein Durchlauf: Modelle antworten nicht jedes Mal gleich. Drei Durchläufe zeigen, ob das Ergebnis hält.</p>') : "";
  const about = [T`Durchläufe je Aufgabe: ${runs}`, last.version ? `Version ${esc(last.version)}` : "", esc(last.karte || "")].filter(Boolean).join(" · ");
  return T`<p class="explain"><b>${esc((suite && suite.titel) || T("Modellvergleich"))}</b>${last.sprachen ? ` (${esc(last.sprachen.join(", "))})` : ""}, ${esc(last.zeit ? fmtStand(last.zeit) : last.time)}${last.stopped ? T(" (abgebrochen)") : ""}<br>${about}</p>
    ${last.fazit ? `<div class="verdict">${esc(last.fazit)}</div>` : ""}
    <div class="cmp-scroll"><table class="cmp-table cmp-main">${head}${rows}</table></div>${lateHtml}${skipped}${once}${prevHtml(res)}${beweisHtml(res)}
    ${last.teilen ? T`<button class="btn small" id="cmpShare">Ergebnis teilen …</button>
      <div id="cmpShareBox" hidden><p class="explain">Als Tabelle für Reddit, GitHub oder Foren. Der Text enthält weder Code noch Pfade, Aufgabentitel oder Aufträge.</p>
      <textarea class="cal-text" rows="11" readonly aria-label="Text zum Teilen">${esc(last.teilen)}</textarea><button class="btn small" id="cmpCopy">Kopieren</button></div>` : ""}
    ${cmpTablesHtml(ok, hasPts)}`;
}

function cmpTablesHtml(ok, hasPts) {
  if (!ok.length) return "";
  const lang = (t) => t.sprache || "Python", names = ok.map((r) => `<th>${esc(r.model)}</th>`).join("");
  const all = ok.flatMap((r) => r.tasks || []), langs = [...new Set(all.map(lang))];
  const tasks = [...new Map(all.map((t) => [t.id || t.task, t])).values()];
  const cls = (n, of) => (n === of ? "good" : n ? "" : "warn");
  const perLang = langs.map((l) => `<tr><td>${esc(l)}</td>${ok.map((r) => {
    const xs = cmpCounted(r).filter((t) => lang(t) === l), n = xs.filter((t) => t.ok).length;
    return xs.length ? `<td class="${cls(n, xs.length)}">${n} / ${xs.length}</td>` : T('<td class="muted">übersprungen</td>');
  }).join("")}</tr>`).join("");
  const perTask = tasks.map((t) => `<tr><td>${langs.length > 1 ? `<small>${esc(lang(t))}</small> ` : ""}${esc(cmpTitle(t))}</td>${ok.map((r) => {
    const xs = (r.tasks || []).filter((x) => (x.id || x.task) === (t.id || t.task)), ys = xs.filter((x) => !x.skipped);
    if (!xs.length) return "<td>–</td>";
    if (!ys.length) return T`<td class="muted" title="${esc(xs[0].detail)}">übersprungen</td>`;
    const n = ys.filter((x) => x.ok).length, avg = ys.reduce((a, x) => a + cmpPts(x), 0) / ys.length;
    return `<td class="${cls(n, ys.length)}" title="${esc(ys.map((x) => x.detail).join(" | "))}">${xs.map((x) => (x.skipped ? "–" : x.ok ? "✓" : cmpTimeout(x) ? "⏱" : "✗")).join(" ")}${n < ys.length && hasPts ? ` <small>${Math.round(avg * 100)} %</small>` : ""}</td>`;
  }).join("")}</tr>`).join("");
  const log = ok.map((r) => T`<li><b>${esc(r.model)}</b> · ${fmtNum(r.out_tokens)} Token geschrieben · Laden ${r.load_s == null ? "–" : String(r.load_s).replace(".", KOMMA) + " s"}<br>${(r.tasks || []).map((t) =>
    `${t.skipped ? "–" : t.ok ? "✓" : cmpTimeout(t) ? "⏱" : "✗"} ${esc(cmpTitle(t))}${(r.repeats || 1) > 1 ? T` (Lauf ${t.run})` : ""}: ${esc(t.detail)}`).join("<br>")}</li>`).join("");
  return T`${langs.length > 1 ? T`<details class="cmp-more"><summary>Ergebnis je Sprache</summary><div class="cmp-scroll"><table class="cmp-table"><tr><th>Sprache</th>${names}</tr>${perLang}</table></div></details>` : ""}
    <details class="cmp-more" open><summary>Ergebnis je Aufgabe</summary><div class="cmp-scroll"><table class="cmp-table cmp-pertask"><tr><th>Aufgabe</th>${names}</tr>${perTask}</table></div>
      <p class="explain">✓ gelöst · ✗ nicht gelöst · ⏱ Zeitlimit${hasPts ? T(" · % = Anteil bestandener Teilprüfungen") : ""}</p></details>
    <details class="cmp-more"><summary>Begründung zu jedem Lauf</summary><ul class="cmp-details">${log}</ul></details>`;
}

const isColl = (id) => !!id && id !== "standard";      // Aufgabensammlung mit versteckten Prüfungen

// Vergleich mit dem letzten früheren Lauf (gleiches Modell, gleicher Umfang, gleich viele Durchläufe)
function prevHtml(res) {
  const num = (v) => String(Math.round(v * 100) / 100).replace(".", KOMMA);
  const sign = (v, unit) => (v > 0 ? `+${num(v)} ${unit}` : v < 0 ? `−${num(-v)} ${unit}` : `± 0 ${unit}`);
  const items = res.filter((r) => !r.error && r.prev).map((r) => {
    const p = r.prev;
    const parts = [sign(r.solved - p.solved, T("gelöst"))];
    if (isColl(r.suite) && r.points != null && p.points != null) parts.push(sign(r.points - p.points, T("Punkte")));
    if (r.seconds && p.seconds) parts.push(T`Zeit ${Math.round((100 * (r.seconds - p.seconds)) / p.seconds) >= 0 ? "+" : "−"}${Math.abs(Math.round((100 * (r.seconds - p.seconds)) / p.seconds))} %`);
    const cls = r.solved > p.solved || (r.solved === p.solved && (r.points || 0) > (p.points || 0)) ? "good"
      : r.solved < p.solved ? "warn" : "";
    const ctx = p.num_ctx && r.num_ctx && p.num_ctx !== r.num_ctx ? T`, damals Kontext ${fmtNum(p.num_ctx)}` : "";
    return T`<li><b>${esc(r.model)}</b>: <span class="${cls}">${parts.join(" · ")}</span>
      <small class="muted">gegenüber dem Lauf vom ${esc(fmtStand(p.zeit))}${p.version ? ` (Version ${esc(p.version)})` : ""}: ${p.solved} / ${p.attempts} gelöst${ctx}</small></li>`;
  });
  return items.length ? `<ul class="cmp-prev">${items.join("")}</ul>` : "";
}

// Aussagekraft der Tests gegen die verdeckte Prüfung: Wie viele Lösungen waren je Stufe richtig?
function beweisHtml(res) {
  const stufen = { belegt: T("hoch"), teilweise: T("mittel"), nicht: T("gering") };
  const items = res.filter((r) => !r.error && r.beweis).map((r) => `<li><b>${esc(r.model)}</b>: ${Object.keys(stufen).filter((k) => r.beweis[k])
    .map((k) => T`${stufen[k]}: ${r.beweis[k][0]} von ${r.beweis[k][1]} richtig gelöst`).join(" · ")}</li>`);
  return items.length ? T`<p class="explain">Aussagekraft der Tests: So viele Lösungen waren je Stufe nach der versteckten Prüfung wirklich richtig.</p><ul class="cmp-prev">${items.join("")}</ul>` : "";
}

function rerenderCompare() {
  const box = $("cmpBox");
  if (box) { box.innerHTML = renderCompare(); bindCompare(); }
}

// Q4: Gegenprobe – trennt „Modell zu schwach“ von „Aufgabe oder App fehlerhaft“
const failedOf = (r) => [...new Set((r.tasks || []).filter((t) => !t.ok && !t.skipped).map((t) => t.id || t.task))];

function crossOfferHtml(last) {
  if (!last || last.gegenprobe || last.stopped) return "";
  const cands = (last.results || []).filter((r) => !r.error && !isCloudModel(r.model) && failedOf(r).length);
  if (!cands.length) return "";
  const models = (S.models || []).map((m) => m.name);
  const strong = [...models.filter(isCloudModel), ...models.filter((m) => !isCloudModel(m))];
  const pick = (r) => {
    const cat = (S.catalog || []).find((c) => c.name === r.model || c.name + ":latest" === r.model);
    return cat && cat.probe && models.includes(cat.probe) ? cat.probe : strong.find((m) => m !== r.model) || "";
  };
  return T`<details class="cmp-more cmp-cross"><summary>Gegenprobe: Liegt es am Modell oder an der Aufgabe?</summary>
    <p class="explain">Ein anderes, möglichst starkes Modell löst die gescheiterten Aufgaben einmal. Schafft es sie, liegt es eher am
      ersten Modell. Scheitert es auch, kann es an der Aufgabe oder der App liegen. Das Ergebnis oben wird dabei ersetzt.</p>
    ${models.some(isCloudModel) ? "" : T`<p class="explain">Noch kein Cloud-Modell installiert – z. B. <code>gemma4:31b-cloud</code> unter Modelle → „Weitere Modelle herunterladen“ eingeben.</p>`}
    ${cands.map((r, i) => T`<div class="cmp-cross-row"><span><b>${esc(r.model)}</b>: ${failedOf(r).length} gescheitert</span>
      <select data-crossmodel="${i}">${strong.filter((m) => m !== r.model).map((m) => `<option ${m === pick(r) ? "selected" : ""}>${esc(m)}</option>`).join("")}</select>
      <button class="btn small" data-cross="${i}" data-of="${esc(r.model)}" ${strong.some((m) => m !== r.model) ? "" : "disabled"}>Gegenprüfen</button></div>`).join("")}
  </details>`;
}

function crossVerdictHtml(last) {
  const g = last && last.gegenprobe;
  if (!g) return "";
  const rows = (g.urteil || []).map((u) => `<tr><td>${esc(u.task)}</td><td class="warn">${esc(u.lokal)}</td>
    <td class="${u.art === "modell" ? "good" : u.art === "app" ? "warn" : ""}">${esc(u.cloud)}</td>
    <td class="${u.art === "app" ? "warn" : ""}" title="${esc(u.detail || "")}">${esc(u.fazit)}</td></tr>`).join("");
  const n = (k) => (g.urteil || []).filter((u) => u.art === k).length;
  return T`<p class="explain">Die gescheiterten Aufgaben von <b>${esc(g.von)}</b>, einmal gelöst mit <b>${esc(g.modell)}</b>:
      ${n("modell")} dort gelöst${n("app") ? T`, <span class="warn">${n("app")} auch dort gescheitert</span>` : ""}.</p>
    ${rows ? T`<div class="cmp-scroll"><table class="cmp-table"><tr><th>Aufgabe</th><th>${esc(g.von)}</th><th>${esc(g.modell)}</th><th>Fazit</th></tr>${rows}</table></div>` : ""}
    <p class="explain">Ein einzelner Lauf ist eine Stichprobe und zählt nicht als Messung des Modells.</p>`;
}

// B4: eigene Prüfaufgaben verwalten (Umbenennen, Löschen)
let ownOpen = false;
function ownTasksHtml(tasks) {
  if (!tasks.length) return T`<p class="explain">Noch keine eigenen Aufgaben. Nach einem gelösten Auftrag auf „Als Prüfaufgabe speichern“ klicken.</p>`;
  const art = (a) => a === "tests" ? T("Projekttests") : a === "selbsttest" ? T("Selbsttest") : a || "–";
  return T`<details class="cmp-more own-tasks"${ownOpen ? " open" : ""}><summary>Eigene Aufgaben verwalten (${tasks.length})</summary>
    <div class="cmp-scroll"><table class="cmp-table"><tr><th>Titel</th><th>Gespeichert</th><th>Prüfung</th><th></th></tr>
    ${tasks.map((t) => T`<tr><td>${esc(t.titel)}${t.projekt ? ` <small>· ${esc(t.projekt)}</small>` : ""}${t.fehlt ? T`<br><small class="warn">${esc(t.fehlt)} – wird übersprungen</small>` : ""}</td>
      <td class="cmp-time">${esc(fmtStand(t.erstellt, false))}</td><td class="cmp-time">${esc(art(t.pruefung))}</td>
      <td class="cmp-time"><button class="btn small ghost" data-own-rename="${esc(t.id)}">Umbenennen</button>
        <button class="btn small ghost danger" data-own-delete="${esc(t.id)}">Löschen</button></td></tr>`).join("")}
    </table></div></details>`;
}

function bindOwnTasks() {
  const tasks = (((S.compare || {}).suites || []).find((x) => x.id === "eigene") || {}).tasks || [];
  const find = (id) => tasks.find((t) => t.id === id) || {};
  const det = document.querySelector("#cmpBox .own-tasks");
  if (det) det.ontoggle = () => { ownOpen = det.open; };
  document.querySelectorAll("#cmpBox [data-own-rename]").forEach((b) => (b.onclick = async () => {
    const t = find(b.dataset.ownRename);
    const titel = prompt(T("Neuer Titel der Prüfaufgabe:"), t.titel || "");
    if (!titel || !titel.trim() || titel.trim() === t.titel) return;
    try { await api("/api/eigene/rename", { id: b.dataset.ownRename, titel }); await refresh(); rerenderCompare(); }
    catch (e) { toast(e.message, 6000); }
  }));
  document.querySelectorAll("#cmpBox [data-own-delete]").forEach((b) => (b.onclick = async () => {
    const t = find(b.dataset.ownDelete);
    if (!confirm(T`Prüfaufgabe „${t.titel || ""}“ löschen? Gespeicherter Startstand und Prüfung werden entfernt. Dein Projekt bleibt unverändert.`)) return;
    try { await api("/api/eigene/delete", { id: b.dataset.ownDelete }); await refresh(); rerenderCompare(); }
    catch (e) { toast(e.message, 6000); }
  }));
}

function bindCompare() {
  bindOwnTasks();
  bindCal();
  document.querySelectorAll("#cmpBox [data-cross]").forEach((b) => (b.onclick = async () => {
    const sel = document.querySelector(`#cmpBox [data-crossmodel="${b.dataset.cross}"]`);
    const model = sel ? sel.value : "";
    if (!model) return;
    const last = (S.compare || {}).last || {};
    const r = (last.results || []).find((x) => x.model === b.dataset.of);
    const n = r ? failedOf(r).length : 0;
    if (!confirm(T`${n} gescheiterte ${n === 1 ? T("Aufgabe wird") : T("Aufgaben werden")} einmal mit ${model} gelöst.` +
      (isCloudModel(model) ? (ownCode(last.suite) ? T("\n\nDabei geht Code aus deinem Projekt an die Server von Ollama (ollama.com).")
        : T("\n\nDabei gehen die Prüfaufgaben (Beispielcode, nicht dein Projekt) an die Server von Ollama (ollama.com).")) : "") +
      T("\n\nFortfahren?"))) return;
    cmpLive = { status: T("Gegenprobe startet …"), rows: [], suite: last.suite };
    rerenderCompare();
    try { await api("/api/compare/crosscheck", { model, of: b.dataset.of }); }
    catch (e) { cmpLive = null; toast(e.message, 6000); rerenderCompare(); }
  }));
  document.querySelectorAll("#cmpBox input[data-model]").forEach((cb) => {
    cb.onchange = () => { cb.checked ? cmpSel.add(cb.dataset.model) : cmpSel.delete(cb.dataset.model); rerenderCompare(); };
  });
  document.querySelectorAll("#cmpBox [data-pull]").forEach((b) => (b.onclick = () => cmpPull(b.dataset.pull)));
  const sh = $("cmpShare");
  if (sh) {
    sh.onclick = () => { $("cmpShareBox").hidden = !$("cmpShareBox").hidden; };
    $("cmpCopy").onclick = (e) => copyText(S.compare.last.teilen, e.target);
  }
  const q = $("cmpQuality");
  if (q) q.onchange = () => { cmpQuality = q.checked; rerenderCompare(); };
  const rp = $("cmpRepeats");
  if (rp) rp.onchange = () => { cmpRepeats = +rp.value; rerenderCompare(); };
  const cc = $("cmpCloudCtx");
  if (cc) cc.onchange = () => { cmpCloudCtx = +cc.value; };
  const su = $("cmpSuite");
  if (su) su.onchange = () => { cmpSuite = su.value; if (cmpSuite === "projekt") cmpRepeats = 2; rerenderCompare(); $("cmpSuite").focus(); };
  document.querySelectorAll('#cmpBox input[name="cmpLevel"]').forEach((r) => (r.onchange = () => {
    cmpSuite = r.value; rerenderCompare();
    const neu = document.querySelector('#cmpBox input[name="cmpLevel"]:checked');       // Pfeiltasten sollen weiter gehen
    if (neu) neu.focus();
  }));
  document.querySelectorAll("#cmpBox [data-cmplang]").forEach((b) => (b.onchange = () => {
    const l = b.dataset.cmplang, alt = cmpLangs || S.compare.grundsprachen || [];
    cmpLangs = b.checked ? [...alt, l] : alt.filter((x) => x !== l);
    rerenderCompare();
    const neu = document.querySelector(`#cmpBox [data-cmplang="${l}"]`);
    if (neu) neu.focus();
  }));
  const pb = $("cmpPullBtn");
  if (pb) pb.onclick = () => cmpPull($("cmpPullName").value.trim());
  const st = $("cmpStart");
  if (st) st.onclick = async () => {
    const cloud = [...cmpSel].filter((m) => isCloudModel(m.replace(NOTHINK, "")));
    if (cloud.length && ownCode(cmpNow()) && !confirm(T`Diese Aufgaben enthalten Code aus deinem Projekt. Er geht dabei an die Server von Ollama (ollama.com): ${cloud.map((m) => m.replace(NOTHINK, "")).join(", ")}.\n\nFortfahren?`)) return;
    cmpLive = { status: T("startet …"), rows: [], suite: cmpNow() };
    rerenderCompare();
    try { await api("/api/compare", { quality: cmpQuality, repeats: cmpRepeats, suite: cmpNow(), ...(isLevel(cmpFound()) ? { sprachen: pickedLangs(cmpFound()) } : {}), cloud_ctx: cmpCloudCtx || 0, models: [...cmpSel].filter((m) => (S.models || []).some((x) => x.name === m.replace(NOTHINK, ""))) }); }
    catch (e) { cmpLive = null; toast(e.message, 6000); rerenderCompare(); }
  };
  const sp = $("cmpStop");
  if (sp) sp.onclick = async () => {
    if (cmpLive) cmpLive.status = T("wird abgebrochen (nach dem laufenden Schritt) …");
    rerenderCompare();
    try { await api("/api/compare/stop", {}); } catch (e) { toast(e.message); }
  };
}

async function cmpPull(name) {
  if (!name) return;
  try {
    await api("/api/pull", { model: name });
    cmpSel.add(name.includes(":") ? name : name + ":latest");
    S.pulling = { model: name, status: "startet", completed: 0, total: 0, done: false };
    rerenderCompare();
  } catch (e) { toast(e.message, 6000); }
}

async function onCompareEvent(ev) {
  if (!cmpLive) cmpLive = { status: "", rows: [], suite: cmpNow() };
  const prog = cmpLive.prog || (cmpLive.prog = {});
  if (ev.phase === "testprojekt") {          // großes Projekt: Download beim ersten Lauf
    cmpLive.status = ev.text; cmpLive.loading = true;
    const box = document.querySelector(".cmp-progress");
    if (box) { box.innerHTML = cmpProgressHtml(S && S.compare); return; }
  } else if (ev.phase === "laden") { cmpLive.status = T`${ev.model}: Modell wird geladen …`; cmpLive.loading = true; }
  else if (ev.phase === "geladen") { cmpLive.loading = false; cmpLive.loaded = T`${ev.model}: Kontext ${fmtNum(ev.num_ctx)} Token · ${/[:-]cloud$/.test(ev.model || "") ? T("läuft in der Cloud") : ev.gpu_percent == null ? T("Grafikspeicher unbekannt") : ev.gpu_percent + T(" % im Grafikspeicher")}`; }
  else if (ev.phase === "aufgabe") {
    cmpLive.status = `${ev.model}: ${ev.task} …`;
    Object.assign(prog, { model: ev.model, task: ev.task, index: ev.index, total: ev.total || prog.total,
      started: Date.now() / 1000, steps: 0, calls: 0, label: "" });
  } else if (ev.phase === "schritt") {
    for (const k of ["steps", "calls", "label"]) if (k in ev) prog[k] = ev[k];
    const box = document.querySelector(".cmp-progress");
    if (box) { box.innerHTML = cmpProgressHtml(S && S.compare); return; }   // nur die Anzeige, nicht das ganze Fenster
  } else if (ev.phase === "aufgabe_fertig") {
    cmpLive.rows.push(ev);
    if ("done" in ev) { prog.done = ev.done; prog.total = ev.total; }
  }
  else if (ev.phase === "modell_fertig" && ev.result && ev.result.error) cmpLive.rows.push({ model: ev.model || ev.result.model, task: "–", ok: false, detail: ev.result.error });
  else if (ev.phase === "ende") {
    cmpLive = null;
    await refresh();
    if (ev.error) toast(T("Modellvergleich: ") + ev.error, 8000);
    else toast(ev.stopped ? T("Modellvergleich abgebrochen") : T("Modellvergleich fertig"), 4000);
  }
  rerenderCompare();
}

function renderSpeed() {
  const res = speedRows ? { schritte: speedRows } : lastSpeed;
  if (!res) return "";
  const rows = res.schritte.map((r) => r.running
    ? T`<tr><td>${esc(r.label)}</td><td colspan="2" class="muted">läuft …</td></tr>`
    : r.fehler ? `<tr><td>${esc(r.label)}</td><td colspan="2" class="warn">${esc(r.fehler)}</td></tr>`
    : `<tr><td>${esc(r.label)}</td><td>${fmtNum(r.lesen_tps)}</td><td>${r.schreiben_tps == null ? "–" : String(r.schreiben_tps).replace(".", KOMMA)}</td></tr>`).join("");
  let foot = "";
  if (!speedRows && lastSpeed) {
    const g = lastSpeed.gpu_prozent;
    foot = T`<p class="explain">${esc(lastSpeed.modell || "")} · Grafikkarte: ${g == null ? T("unbekannt") : g + T(" % des Modells im Grafikspeicher")}
      · Kontext ${fmtNum(lastSpeed.num_ctx)}</p><div class="verdict">${esc(lastSpeed.urteil)}</div>`;
  }
  return T`<table><tr><th>Anfrage</th><th>Lesen (Token/s)</th><th>Schreiben (Token/s)</th></tr>${rows}</table>${foot}`;
}

async function runSpeedtest() {
  speedRows = [];
  openStats("tempo");
  try {
    const r = await api("/api/speedtest", {});
    lastSpeed = r.result;
  } catch (e) { toast(e.message, 6000); }
  speedRows = null;
  if (!$("drawer").hidden) openStats();
}

function onSpeedEvent(ev) {
  if (!speedRows) return;
  const i = speedRows.findIndex((r) => r.label === ev.label);
  if (i >= 0) speedRows[i] = ev; else speedRows.push(ev);
  const box = $("speedBox");
  if (box) box.innerHTML = renderSpeed();
}

// ---------------- Chat
function showChat() {
  clearTimeout(setupTimer);
  if (view !== "chat") {
    view = "chat";
    $("setup").hidden = true;
    $("chat").hidden = false;
    $("composer").hidden = false;
    connectEvents();
    $("input").focus();
  }
  if (!turns.size && !$("messages").querySelector(".empty, .pr-meldung, .uebergabe")) renderEmpty();
}

const SUGGEST_CHAT = [T("Erkläre mir den Aufbau dieses Projekts"), T("Wo könnten hier Bugs stecken?"),
  T("Mach ein Code-Audit"), T("Welche Teile sind schwer zu warten?")];
const SUGGEST_FREE = [T("Erkläre mir einen Begriff"), T("Hilf mir beim Formulieren einer E-Mail"),
  T("Vergleiche zwei Technologien"), T("Erkläre mir einen Fehler")];
const SUGGEST_CODE = [T("Führe die Tests aus und repariere Fehler"), T("Schreibe fehlende Tests für das wichtigste Modul"),
  T("Räume die unübersichtlichste Funktion auf"), T("Erkläre mir den Aufbau dieses Projekts")];

// Leerer Chat: Text passt zu Projekt und Rechten. Nach jedem neuen Stand prüfen, ob er noch stimmt.
let emptyKey = "";
const emptyNow = () => `${S && S.project ? S.project.path : ""}|${S ? access() : ""}|${inProject()}`;
function syncEmpty() {
  if (!turns.size && $("messages").querySelector(".empty") && emptyKey !== emptyNow()) renderEmpty();
}

function renderEmpty() {
  const free = !inProject(), read = !free && readOnly();
  const name = free ? "" : S.project.name;
  emptyKey = emptyNow();
  $("messages").innerHTML = `<div class="empty"><div class="empty-logo"><img src="/logo.svg" alt="" width="40" height="40"></div>
    <h2>${free ? T("Worüber möchtest du sprechen?") : read ? T`Was möchtest du über ${esc(name)} wissen?` : T`Woran arbeiten wir in ${esc(name)}?`}</h2>
    <div class="empty-lead">${free
      ? T('Dieser Chat hat kein Projekt, die App sieht also keine Dateien. <button type="button" class="link-btn" data-pick>Projekt wählen</button>')
      : read ? T("Die App liest dein Projekt und antwortet. Geändert wird nichts, bis du unten am Eingabefeld etwas anderes auswählst.")
      : T("Die App kennt dein Projekt und arbeitet direkt in den Dateien. Jede Änderung kannst du ansehen und rückgängig machen.")}</div>
    <div class="suggestions">${(free ? SUGGEST_FREE : read ? SUGGEST_CHAT : SUGGEST_CODE).map((t) => `<button class="suggestion">${esc(t)}</button>`).join("")}</div></div>`;
  const pick = $("messages").querySelector("[data-pick]");
  if (pick) pick.onclick = (e) => { e.stopPropagation(); closePops(); openProjMenu(); };
  $("messages").querySelectorAll(".suggestion").forEach((b) => (b.onclick = () => { $("input").value = b.textContent; send(); }));
}

function clearChat() {
  turns.clear();
  beoWartend = [];
  $("messages").innerHTML = "";
  stayAtEnd = true;
}

function resetChat() {
  clearChat();
  if (es) { es.close(); es = null; }
  if (view === "chat") { connectEvents(); renderEmpty(); }
}

function connectEvents() {
  if (es) return;
  es = new EventSource(`/api/events?replay=1${sicht ? `&sicht=${encodeURIComponent(sicht)}` : ""}&token=${encodeURIComponent(TOKEN)}`);
  es.onmessage = (m) => handle(JSON.parse(m.data));
  es.onerror = () => {
    // Bei Verbindungsabbruch neu verbinden und Verlauf neu aufbauen
    es.close(); es = null;
    setTimeout(() => { clearChat(); connectEvents(); }, 1500);
  };
}

// Beim Öffnen einer Unterhaltung bleibt die Ansicht am Ende, auch wenn Texte und Bilder erst später fertig werden.
// Das endet, sobald der Nutzer im Verlauf scrollt, klickt oder eine Taste drückt.
let stayAtEnd = true;
const restBelow = () => { const c = $("chat"); return c.scrollHeight - c.scrollTop - c.clientHeight; };
const updateToBottom = () => { $("toBottom").hidden = !turns.size || restBelow() < 240; };

function scrollDown(force) {
  const c = $("chat");
  // Ohne Animation: Sie zielt auf das Ende von vorhin, und neuer Inhalt hängt sie ab
  if (force || stayAtEnd || restBelow() < 180) c.scrollTo({ top: c.scrollHeight, behavior: "instant" });
}

let busySince = 0;
function setBusy(b, fest) {
  if (lesen && !fest) return;               // der gelesene Verlauf sagt nichts über den laufenden Auftrag
  if (b && !busy) busySince = Date.now();
  if (!b && busy) cloudNutzung.nachAuftrag();
  const fertig = busy && !b;
  busy = b;
  if (fertig) beoNachholen();
  frageZustand();
  const btn = $("sendBtn"), stopp = b && !lesen;
  btn.classList.toggle("stop", stopp);
  btn.innerHTML = ic(stopp ? "stop" : "send");
  btn.title = stopp ? T("Stoppen") : lesen ? T("In die Warteschlange stellen (Enter)") : T("Senden (Enter)");
  btn.setAttribute("aria-label", btn.title);
  if (S) { renderTop(); renderSidebar(); renderQueue(); renderTaskRow(); renderPost(); renderPrRow(); zeigeHochladen(); zeigeNeuerChat(); renderWebRow(); renderSteer(); kommentare.render(); }
}

// Ein laufender Auftrag arbeitet entweder oder er wartet auf eine Antwort. Das zeigen Liste, Modell-Punkt und Fenstertitel.
let wartet = false;
function frageZustand() {
  const neu = lesen ? laufendWartet : busy && !!$("messages").querySelector(".card.permission:not(.done)");
  if (neu === wartet) return;
  wartet = neu;
  document.title = (wartet ? T("Wartet auf dich") + " – " : "") + "AI Code Assistant";
  if (S) { renderTop(); renderSidebar(); }
}
function frageDa(c) {
  const titel = c.querySelector(".card-title")?.textContent.trim() || "";
  c.setAttribute("role", "group");
  c.setAttribute("aria-label", titel);
  ansagen(T`Rückfrage: ${titel}`);
  frageZustand();
}

function turnCtx(id) {
  let t = turns.get(id);
  if (!t) {
    const wrap = el("div", "msg-assistant");
    $("messages").appendChild(wrap);
    t = { el: wrap, text: null, textRaw: "", steps: null, thinking: null, raf: 0 };
    turns.set(id, t);
  }
  return t;
}

function zeigeAntwort(t, offen = false) {
  t.text.innerHTML = md(t.textRaw, offen);
  prLinks.antwort(t, t.text, t.textRaw);
}

// ---------- Arbeitsblock: alle Schritte eines Abschnitts zusammengeklappt, oben eine Live-Statuszeile ----------
const READ_TOOLS = /^(read_file|github_read)$/;
const CHANGE_TOOLS_UI = /^(write_file|edit_file|rename_symbol|move_file|rename_parameter|move_symbol|extract_function|restore_file|copy_from_linux)$/;

function workOpen(t) {
  if (t.work && !t.work.done) return t.work;
  // Steht nichts zwischen dem letzten Block und jetzt, geht es darin weiter – kein zweiter Block direkt darunter
  const again = workReopen(t);
  if (again) return again;
  const box = el("div", "work running");
  box.innerHTML = T`<button type="button" class="work-head" aria-expanded="false">
      <span class="work-icon"></span><span class="work-status">Arbeitet …</span>
      <span class="work-meta"></span>${ic("chevron", "chev")}</button>
    <div class="work-body steps" hidden></div>`;
  const w = { box, body: box.querySelector(".work-body"), status: box.querySelector(".work-status"),
              meta: box.querySelector(".work-meta"), steps: 0, failed: 0, read: new Set(), changed: new Set(),
              cmds: 0, t0: Date.now(), done: false, afterText: !!(t.lastText || (t.text && t.textRaw.trim())) };
  box.querySelector(".work-head").onclick = (e) => {
    const open = w.body.hidden;
    w.body.hidden = !open;
    e.currentTarget.setAttribute("aria-expanded", String(open));
    box.classList.toggle("open", open);
  };
  t.el.appendChild(box);
  t.work = w;
  t.steps = w.body;
  return w;
}

function workReopen(t) {
  // Ist der letzte Block direkt darüber, geht es darin weiter (statt eines neuen Blocks pro Rückfrage)
  const w = t.work;
  if (!w || !w.done || w.box !== galerie.letzter(t)) return null;
  w.done = false;
  w.box.classList.add("running");
  w.box.querySelector(".work-icon").innerHTML = "";
  t.steps = w.body;
  workStatus(w, T("Arbeitet …"));
  return w;
}

function workStatus(w, text) {
  w.status.textContent = text;
  w.meta.textContent = w.steps ? T`${w.steps} Schritt${w.steps === 1 ? "" : "e"}` : "";
}

function workClose(t) {
  const w = t.work;
  t.steps = null;
  if (!w || w.done) return;
  w.done = true;
  w.box.classList.remove("running");
  w.box.querySelector(".work-icon").innerHTML = ic(w.failed && !w.changed.size && !w.read.size && !w.cmds ? "alert" : "check");
  if (!w.steps && !w.body.childElementCount) { w.box.remove(); t.work = null; return; }
  const parts = [];
  if (w.read.size) parts.push(T`${w.read.size} Datei${w.read.size === 1 ? "" : "en"} angesehen`);
  if (w.changed.size) parts.push(T`${w.changed.size} geändert`);
  if (w.cmds) parts.push(T`${w.cmds} Befehl${w.cmds === 1 ? "" : "e"}`);
  if (w.page) parts.push(T("Webseite ansehen"));
  // Nach der Antwort ohne gelesene/geänderte Dateien: das ist die eigene Prüfung der App
  const check = w.afterText && !w.read.size && !w.changed.size && !w.page;
  w.status.textContent = check ? T("Prüfung durch AI Code Assistant") + (w.cmds ? T` · ${w.cmds} Befehl${w.cmds === 1 ? "" : "e"}` : "")
    : parts.length ? parts.join(" · ") : (w.steps ? T("Arbeitsschritte") : T("Hinweise"));
  const ms = Date.now() - w.t0;
  w.meta.textContent = [w.steps ? T`${w.steps} Schritt${w.steps === 1 ? "" : "e"}` : "",
    w.failed ? T`${w.failed} mit Fehler` : "", ms > 1500 ? fmtMs(ms) : ""].filter(Boolean).join(" · ");
  w.box.classList.toggle("had-errors", w.failed > 0);
}

function setThinking(t, on, label = T("Denkt nach …")) {
  // Läuft ein Arbeitsblock, zeigt seine Statuszeile das Nachdenken – keine zweite Anzeige darunter.
  if (on && t.work && !t.work.done && t.work.box === t.el.lastElementChild) {
    if (t.thinking) { t.thinking.remove(); t.thinking = null; }
    return workStatus(t.work, label);
  }
  if (on && !t.thinking) { t.thinking = el("div", "thinking", esc(label)); t.el.appendChild(t.thinking); }
  else if (on) { t.thinking.textContent = label; t.el.appendChild(t.thinking); }
  else if (!on && t.thinking) { t.thinking.remove(); t.thinking = null; }
}

function handle(ev) {
  envOnEvent(ev);
  switch (ev.type) {
    case "sicht": case "abgeloest": case "laufend":      // lesen.js
      lesenEreignis(ev);
      break;
    case "open_suggestion": {
      const c = el("div", "card");
      c.innerHTML = T`<div class="card-title">${ic("folder")} ${esc(ev.name)} liegt jetzt auf deinem Rechner</div>
        <div class="explain">${esc(ev.path)}</div>
        <div class="card-actions"><button class="btn primary">Als Projekt öffnen</button></div>`;
      c.querySelector("button").onclick = () => { if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist.")); openProject(ev.path); };
      turnCtx(ev.turn).el.appendChild(c);
      scrollDown(true);
      break;
    }
    case "mentions": {
      const ok = (ev.files || []).filter((f) => !f.skipped);
      const skip = (ev.files || []).filter((f) => f.skipped);
      if (!ok.length && !skip.length) break;
      const t = turnCtx(ev.turn);
      const w = workReopen(t) || workOpen(t);
      w.body.appendChild(el("div", "notice", T`${ic("file")}<span>Mitgegeben: ${ok.map((f) => T`<code>${esc(f.path)}</code> (${f.lines} Zeilen${f.cut ? T(", gekürzt") : ""})`).join(", ")}${skip.length ? T` · nicht mitgegeben: ${skip.map((f) => `${esc(f.path)} (${esc(f.skipped)})`).join(", ")}` : ""}</span>`));
      break;
    }
    case "github_created":
      showGithubCreated(ev.url, ev.skipped, ev.turn);
      break;
    case "github_pr": {
      if (!ev.url) break;
      prLinks.bestaetigteAdresse(turnCtx(ev.turn), ev.url);
      const c = el("div", "card");
      c.innerHTML = T`<div class="card-title">${ic("upload")} Pull-Request geöffnet</div>
        <div class="explain">Zweig <code>${esc(ev.branch)}</code> ist auf GitHub. Prüfe die Änderungen dort, bevor du zusammenführst.</div>
        <div class="card-actions"><button class="btn primary">${ic("external")} Auf GitHub ansehen</button></div>`;
      c.querySelector("button").onclick = () => openUrl(ev.url);
      turnCtx(ev.turn).el.appendChild(c);
      scrollDown(true);
      refresh();
      break;
    }
    case "github_login":
      if (ev.state === "done") toast(T`Mit GitHub verbunden: @${ev.login}`);
      else if (ev.state === "error") toast(ev.error, 8000);
      refresh().then(() => {
        if ($("ghBox")) { $("ghBox").innerHTML = githubSettingsHtml(); bindGithubSettings(); }
        if ($("hubBox")) renderGithubHub();
        if (ev.state === "done" && Date.now() - holenNachAnmeldung < 900000 && !busy) { holenNachAnmeldung = 0; githubPicker(); }
      });
      break;
    case "update":
      onUpdateEvent(ev);
      break;
    case "speed":
      onSpeedEvent(ev);
      break;
    case "compare":
      onCompareEvent(ev);
      break;
    case "eichung":                              // Projekt-Eichung: eichung.js
      onCalEvent(ev);
      break;
    case "notice_global":
      toast(ev.text, 9000);
      break;
    case "queue":
      queueItems = ev.items || []; queuePaused = !!ev.paused; renderQueue();
      break;
    case "geplant": case "geplant_bericht":      // I2: geplant.js
      onPlannedEvent(ev);
      break;
    case "beobachtung": case "pr_meldung":       // beobachten.js
      onWatchEvent(ev);
      break;
    case "queue_report": {
      const c = el("div", "card queue-report");
      const lbl = { fertig: T("fertig"), fehler: T("Fehler"), gestoppt: T("gestoppt") };
      const chk = (i) => i.check ? (i.ok ? T(" · geprüft ✓") : i.ok === false ? T(" · Prüfung fehlgeschlagen") : "") : "";
      c.innerHTML = T`<div class="ch-head">${ic("list")}<span class="ch-title">Warteschlange abgearbeitet: ${ev.items.length} ${ev.items.length === 1 ? T("Auftrag") : T("Aufträge")}</span></div>
        <div class="qr-list">${ev.items.map((i) => T`<div class="qr-item"><span class="qr-st ${esc(i.status)}">${lbl[i.status] || esc(i.status)}</span>
          <div class="qr-body"><div class="qr-title">${i.nr}. ${esc(i.title)}</div>${i.chat ? `<div class="explain">${T`in „${esc(i.chat)}“`}</div>` : ""}
          <div class="explain">${i.changed || 0} Datei(en) geändert${chk(i)}${i.branch ? T` · Zweig <code>${esc(i.branch)}</code>${i.commit ? ` (Commit <code>${esc(i.commit)}</code>)` : ""}` : ""}${i.note ? ` · ${esc(i.note)}` : ""}${i.error ? ` · ${esc(i.error)}` : ""}</div></div></div>`).join("")}</div>
        <div class="explain" style="margin-top:6px">${ev.items.some((i) => i.branch)
          ? T`Jeder Auftrag mit Änderungen liegt auf einem eigenen lokalen Zweig, ausgehend von <code>${esc((ev.items.find((i) => i.base) || {}).base || "")}</code>, auf dem du jetzt wieder bist. Nichts wurde hochgeladen – prüfen und zusammenführen kannst du die Zweige z. B. mit Git oder über „Projekt“ → GitHub.`
          : ev.items.some((i) => i.changed) ? T("Die Aufträge liefen direkt im Projektordner (ohne eigene Git-Zweige).") : ""}</div>`;
      $("messages").appendChild(c);
      break;
    }
    case "project":
      clearChat(); setBusy(false); ctxLive = null; envReset(); renderCtxHint();
      if (S) { S.project = { ...(S.project || {}), name: ev.name, path: ev.path, free: !!ev.free }; renderTop(); }
      if (view === "chat") renderEmpty();
      break;
    case "steer": {
      const id = "steer-" + ev.id;
      let u = $(id);
      if (ev.status === "late" || ev.status === "returned") {
        if (u) u.remove();
        if (ev.status === "returned" && steerMine.delete(ev.id)) {
          steerBack(ev.text);
          toast(T("Dein Hinweis kam nicht mehr an. Er steht wieder im Eingabefeld."), 7000);
        }
        break;
      }
      const t = turnCtx(ev.turn);
      if (ev.status === "delivered") {                 // dorthin rücken, wo das Modell ihn wirklich bekommt
        if (u) u.remove();
        workClose(t);
      }
      u = el("div", "msg-user steer"); u.id = id;
      u.appendChild(el("div", "bubble")).textContent = ev.text;
      u.appendChild(el("div", "steer-st")).textContent = ev.status === "delivered" ? T("an das Modell weitergegeben") : T("wird nach dem laufenden Schritt mitgegeben …");
      t.el.appendChild(u);
      scrollDown(true);
      break;
    }
    case "rewound": {
      const c = el("div", "explain rewound"); c.id = "rw-" + ev.id;
      c.innerHTML = T`<span>${ic("undo")} ${ev.files.length} Datei${ev.files.length === 1 ? "" : "en"} zurückgesetzt.</span> <button type="button" class="btn ghost small">Doch wiederherstellen</button>`;
      c.title = ev.files.slice(0, 30).join("\n");
      c.querySelector("button").onclick = async (e) => {
        const b = e.currentTarget; b.disabled = true;
        try { const r = await api("/api/rewind/undo", { id: ev.id }); toast(T`${r.files.length} Datei(en) wiederhergestellt.`); refresh(); }
        catch (err) { b.disabled = false; toast(err.message, 7000); }
      };
      $("messages").appendChild(c);
      scrollDown(true);
      break;
    }
    case "rewound_undone": {
      const c = $("rw-" + ev.id);
      if (c) c.innerHTML = T`<span>${ic("undo")} Zurücksetzen aufgehoben, die Dateien sind wieder da.</span>`;
      const k = document.querySelector(`.card.checkpoint[data-sicher="${CSS.escape(ev.id)}"]`);      // die Karte gilt wieder
      if (k) { k.classList.remove("undone"); k.querySelectorAll("[data-cp]").forEach((b) => (b.hidden = false)); k.querySelectorAll(".cp-done").forEach((x) => x.remove()); }
      break;
    }
    case "steer_lost":
      steerBack(ev.text);
      break;
    case "task_branch": {
      const n = el("div", "notice");
      n.innerHTML = ev.dropped ? T`${ic("branch")} <span>Keine Änderungen – zurück auf <b>${esc(ev.base)}</b>, der leere Zweig ist entfernt.</span>`
        : T`${ic("branch")} <span>Neuer Zweig <b>${esc(ev.branch)}</b> für diese Aufgabe. <b>${esc(ev.base)}</b> bleibt unverändert.</span>`;
      const t = turnCtx(ev.turn);
      workClose(t); t.el.appendChild(n);
      clearTimeout(taskRefresh);                       // beim Wiederaufbau des Verlaufs nur einmal nachladen
      taskRefresh = setTimeout(refresh, 300);
      break;
    }
    case "sessions":
      onSessionsEvent();
      break;
    case "context":
      ctxLive = { used: ev.used, max: ev.max, tps: ev.tps, calls: ev.calls, read: ev.read, written: ev.written };
      renderCtxHint(); renderEnv();
      break;
    case "kosten":
      cloudNutzung.kosten(ev);
      break;
    case "models":
      refresh().then(rerenderModels);
      break;
    case "index":
      if (S && S.project) { S.project.indexing = ev.status === "running"; if (ev.files != null) S.project.files = ev.files; updateStatusLine(); }
      break;
    case "pull":
      if (S) S.pulling = ev;
      onPullForModels(ev);
      if ($("cmpBox")) {
        const t = $("cmpPullText");
        if (ev.done) { if (ev.error) toast(T`Download fehlgeschlagen: ${ev.error}`, 8000); refresh().then(rerenderCompare); }
        else if (t) t.textContent = `${ev.model}: ${ev.status}${ev.total ? T` · ${fmtGB(ev.completed)} von ${fmtGB(ev.total)}` : ""}`;
        else rerenderCompare();
      }
      if (view === "setup") {
        S.pulling = ev;
        const bar = $("pullBar");
        if (ev.done) refresh();
        else if (bar) { bar.style.width = ev.total ? `${(100 * ev.completed / ev.total).toFixed(1)}%` : "0%";
          $("pullText").textContent = ev.total ? T`${ev.status} · ${fmtGB(ev.completed)} von ${fmtGB(ev.total)}` : ev.status; }
        // Nur zeichnen: Eine Abfrage je Meldung überholte sich auf langsamen Rechnern selbst, der Balken kam dann nie
        else if ($("setup").querySelector("[data-model]")) showSetup();
      }
      break;
    case "turn_start": {
      if (ctxLive) ctxLive = { ...ctxLive, calls: 0, read: 0, written: 0 };      // Schritte des vorigen Auftrags
      const empty = $("messages").querySelector(".empty"); if (empty) empty.remove();
      const u = el("div", "msg-user");
      if (ev.attachments && ev.attachments.length) {
        const r = el("div", "att-row sent"); r.innerHTML = ev.attachments.map((a) => attChip(a, false)).join("");
        r.querySelectorAll("img").forEach((im) => im.onerror = () => { im.closest("button").replaceWith(Object.assign(el("span", "att-ic"), { innerHTML: ic("file") })); });
        attKlick(r);
        u.appendChild(r);
      }
      u.appendChild(el("div", "bubble")).textContent = ev.text;
      const rw = u.appendChild(el("button", "btn ghost small msg-rewind", T`${ic("undo")} Ab hier neu`));
      rw.type = "button";
      rw.title = T("Unterhaltung oder Code auf den Stand vor dieser Nachricht zurücksetzen, oder hier abzweigen");
      rw.onclick = () => rewindDialog(ev.turn);
      $("messages").appendChild(u);
      const davor = [...turns.values()].at(-1), t = turnCtx(ev.turn);
      t.userText = ev.text;
      prLinks.beginn(t, davor === t ? null : davor);
      setThinking(t, true);
      setBusy(true);
      scrollDown(true);
      break;
    }
    case "text": {
      const t = turnCtx(ev.turn);
      if (!t.text) { workClose(t); t.text = el("div", "md"); t.textRaw = ""; t.el.appendChild(t.text); }
      t.textRaw += ev.delta;
      if (!t.raf) t.raf = requestAnimationFrame(() => { t.raf = 0; if (t.text) zeigeAntwort(t, true); scrollDown(); });
      setThinking(t, false);
      break;
    }
    case "text_replace": {
      const t = turnCtx(ev.turn);
      if (t.text) { t.textRaw = ev.text; zeigeAntwort(t); }
      break;
    }
    case "text_end": {
      const t = turnCtx(ev.turn);
      if (t.text) {
        if (t.textRaw.trim()) { zeigeAntwort(t); workClose(t); t.lastText = t.textRaw; }
        else t.text.remove();
      }
      t.text = null;
      break;
    }
    case "step_start": {
      const t = turnCtx(ev.turn);
      setThinking(t, false);
      prLinks.schritt(t, ev.label);
      const w = workOpen(t);
      w.steps += 1;
      w.tools = w.tools || {};
      w.tools[ev.step] = ev.tool || "";
      if (ev.aendert) (w.aendert = w.aendert || new Set()).add(ev.step);      // Werkzeug eines Plugins, das Dateien ändert
      if (ev.tool === "view_page") w.page = true;
      workStatus(w, ev.label + " …");
      const s = el("div", "step");
      // Erster Testlauf der App vor der Arbeit: ein Fehlschlag ist hier die Ausgangslage, kein Fehler
      if (w.baselineNext && ev.tool === "run_command") { s.dataset.baseline = "1"; w.baselineNext = false; }
      s.id = "step-" + ev.step;
      s.innerHTML = `<div class="step-row"><span class="step-icon run"></span><span class="step-label">${esc(ev.label)}</span>
        <span class="step-summary"></span><span class="step-ms"></span></div>`;
      t.steps.appendChild(s);
      scrollDown();
      break;
    }
    case "step_progress": {
      // C4: Helfer arbeitet – letzter Schritt erscheint hinter dem Eintrag
      const s = document.getElementById("step-" + ev.step);
      if (!s) break;
      s.dataset.sub = String(Number(s.dataset.sub || 0) + 1);
      s.querySelector(".step-summary").textContent = `· ${s.dataset.sub}: ${ev.text}`;
      const tw = turnCtx(ev.turn).work;
      if (tw) workStatus(tw, T("Helfer: ") + ev.text + " …");
      break;
    }
    case "step_end": {
      const s = document.getElementById("step-" + ev.step);
      if (!s) break;
      const base = s.dataset.baseline === "1" && !ev.ok;
      s.querySelector(".step-icon").className = "step-icon " + (base ? "base" : ev.ok ? "ok" : "err");
      s.classList.toggle("failed", !ev.ok && !base);
      s.querySelector(".step-summary").title = ev.summary || "";
      s.querySelector(".step-summary").textContent = base ? T("· Ausgangslage: Tests schlagen fehl")
        : ev.summary ? "· " + ev.summary : "";
      s.querySelector(".step-ms").textContent = fmtMs(ev.ms);
      const tw = turnCtx(ev.turn).work;
      if (tw && tw.tools && ev.step in tw.tools) {
        const tool = tw.tools[ev.step], label = s.querySelector(".step-label").textContent;
        if (!ev.ok && !base) tw.failed += 1;
        if (CHANGE_TOOLS_UI.test(tool) || (tw.aendert && tw.aendert.has(ev.step))) { if (ev.ok) tw.changed.add(label); }      // abgelehnt: nichts geändert
        else if (tool === "run_command") tw.cmds += 1;
        else if (READ_TOOLS.test(tool)) tw.read.add(label);
        gitStandNachholen(tool);
      }
      const content = ev.diff || ev.detail;
      if (content) {
        s.querySelector(".step-row").onclick = () => {
          const ex = s.querySelector(".step-detail");
          if (ex) return ex.remove();
          const d = el("div", "step-detail", ev.diff ? diffHtml(ev.diff) : esc(ev.detail));
          s.appendChild(d);
        };
      }
      setThinking(turnCtx(ev.turn), true);
      break;
    }
    case "program": {
      // A2: Programm im Hintergrund – Eintrag im Arbeitsblock mit „Beenden“ und aufklappbarer Ausgabe
      const t = turnCtx(ev.turn);
      let p = document.getElementById(`prog-${ev.turn}-${ev.id}`);
      if (!p) {
        p = el("div", "step prog");
        p.id = `prog-${ev.turn}-${ev.id}`;
        p.dataset.key = ev.key || "";
        p.innerHTML = T`<div class="prog-row"><span class="step-icon run"></span><span class="prog-label"></span>
            <button type="button" class="btn small ghost prog-stop">Beenden</button></div>
          <details class="prog-more"><summary>Ausgabe</summary><pre class="step-detail prog-out">(noch keine Ausgabe)</pre></details>`;
        p.querySelector(".prog-stop").onclick = async (e) => {
          e.target.disabled = true;
          try { await api("/api/program/stop", { id: ev.id, key: ev.key }); } catch (err) { toast(err.message); e.target.disabled = false; }
        };
        (t.steps || workOpen(t).body).appendChild(p);
        scrollDown();
      }
      const cmd = `<code>${esc(ev.command || "")}</code>`;
      const label = p.querySelector(".prog-label"), icon = p.querySelector(".step-icon");
      if (ev.running) {
        label.innerHTML = T`Programm läuft: ${cmd}`; icon.className = "step-icon run";
        p.dataset.cmd = ev.command || "";
        setTimeout(progAbgleich, 1500);                  // aus einer gespeicherten Unterhaltung: läuft es noch?
      }
      else {
        const why = ev.stopped_by === "user" ? T("von dir beendet") : ev.stopped_by === "model" ? T("beendet")
          : ev.stopped_by ? T("beendet (Auftrag zu Ende)") : ev.code === 0 ? T("beendet") : T`abgestürzt (Exit-Code ${ev.code})`;
        label.innerHTML = T`Programm ${why}: ${cmd}`;
        icon.className = "step-icon " + (ev.crashed || (ev.code && !ev.stopped_by) ? "err" : "ok");
        const b = p.querySelector(".prog-stop"); if (b) b.remove();
      }
      if (ev.crashed) p.classList.add("failed");
      break;
    }
    case "program_output": {
      const p = document.getElementById(`prog-${ev.turn}-${ev.id}`);
      if (!p) break;
      const out = p.querySelector(".prog-out");
      const old = out.dataset.has ? out.textContent + "\n" : "";
      out.dataset.has = "1";
      out.textContent = (old + ev.text).split("\n").slice(-400).join("\n");
      if (p.querySelector(".prog-more").open) out.scrollTop = out.scrollHeight;
      break;
    }
    case "page_view": {
      // H4: Foto der angesehenen Webseite – im Chat klein, mehrere als Galerie, per Klick groß (galerie.js)
      const t = turnCtx(ev.turn);
      workClose(t);
      galerie.seite(t, ev);
      setThinking(t, true);
      scrollDown();
      break;
    }
    case "angebot": {                                 // angebot.js
      const t = turnCtx(ev.turn), unten = restBelow() < 180;      // vorher messen: Die Karte ist oft höher
      workClose(t);
      t.el.appendChild(angebot.karte(ev));
      setThinking(t, true);
      scrollDown(unten);
      break;
    }
    case "permission": {
      const t = turnCtx(ev.turn);
      setThinking(t, false);
      const c = el("div", "card permission");
      c.id = "perm-" + ev.id;
      c.dataset.kind = ev.kind;
      c.dataset.turn = ev.turn || "";
      c.dataset.what = ev.command || ev.path || "";
      if (ev.kind === "plan") {
        planCard(c, ev);
        t.planCard = c;
        workClose(t);
        t.el.appendChild(c);
        klarHinweise(c, ev);
        frageDa(c);
        scrollDown(true);
        break;
      }
      if (ev.kind === "question") {
        questionCard(c, ev);
        workClose(t);
        t.el.appendChild(c);
        klarHinweise(c, ev);
        frageDa(c);
        scrollDown(true);
        break;
      }
      if (ev.kind === "github_create") {
        c.innerHTML = T`<div class="card-title">${ic("alert")} AI Code Assistant möchte ein neues GitHub-Repository anlegen</div>
          <div style="margin-top:6px"><b>${klar(ev.name)}</b> · ${ev.private ? T("privat 🔒") : T("<b>öffentlich – für alle sichtbar</b>")}</div>
          <div class="explain">und den Ordner <code>${klar(ev.path)}</code> dorthin hochladen.</div>
          ${ev.description ? T`<div class="explain">Beschreibung auf GitHub: ${klar(ev.description)}</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">Anlegen und hochladen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "git_commit") {
        c.dataset.what = (ev.message || "").split("\n")[0];
        const files = (ev.files || []).map((f) => `<li><code>${klar(f)}</code></li>`).join("");
        const more = ev.count > (ev.files || []).length ? T`<li>… und ${ev.count - ev.files.length} weitere</li>` : "";
        const skip = (ev.skipped || []).length ? T`<div class="explain">Bleibt draußen: ${ev.skipped.map(klar).join(", ")}</div>` : "";
        c.innerHTML = T`<div class="card-title">${ic("check")} Commit auf <code>${klar(ev.branch)}</code> anlegen?</div>
          ${klarBox(ev.message)}
          <div class="explain">${ev.count} Datei${ev.count === 1 ? "" : "en"} – nur auf deinem Rechner, es wird nichts hochgeladen.</div>
          <ul class="commit-files">${files}${more}</ul>${skip}
          <div class="card-actions"><button class="btn primary" data-a="ja">Committen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "git_branch") {
        c.dataset.what = ev.name;
        c.innerHTML = T`<div class="card-title">${ic("branch")} Neuen Zweig <code>${klar(ev.name)}</code> anlegen?</div>
          <div class="explain">Abgezweigt von <code>${klar(ev.from)}</code>. Offene Änderungen wandern mit – nichts geht verloren.</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Anlegen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "hook_trust") {
        c.dataset.what = ev.path;
        const cmds = (ev.commands || []).map((m) => `<li><code>${klar(m)}</code></li>`).join("");
        const git = { git: [T("Git-Einstellungen dieses Ordners"), T("git diese Programme startet oder Verbindungen umlenkt")],
          githooks: [T("Git-Hooks"), T("git dabei diese Befehle startet (deinen GitHub-Schlüssel bekommen sie nicht)")] }[ev.event];
        const wann = { vor: [T("Prüfungen vor Befehlen"), T("vor bestimmten Befehlen des Modells diese Prüfungen laufen. Sie können Befehle ablehnen")],
          ende: [T("Befehle bei Auftragsende"), T("am Ende eines Auftrags diese Befehle laufen")] }[ev.event] || git || [T("Befehle nach Änderungen"), T("nach jeder Änderung diese Befehle laufen")];
        c.innerHTML = T`<div class="card-title">${ic("info")} ${wann[0]} freigeben?</div>
          <div class="explain">Dieses Projekt legt in <code>${klar(ev.path)}</code> fest, dass ${wann[1]}. Sie stammen aus dem Projektordner – nur freigeben, wenn du ihnen vertraust. Ändert sich die Datei, fragt AI Code Assistant wieder.</div>
          <ul class="commit-files">${cmds}</ul>
          ${(ev.skripte || []).length ? T`<div class="explain">Seit deiner Freigabe geändert: ${ev.skripte.map((s) => `<code>${klar(s)}</code>`).join(", ")}. Bitte ansehen, ob die Prüfung noch tut, was sie soll. Ohne Freigabe laufen geprüfte Befehle in diesem Auftrag nicht.</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">Freigeben</button>
          <button class="btn danger" data-a="nein">Nicht ausführen</button></div>`;
      } else if (ev.kind === "befehl_trust") {
        c.dataset.what = ev.path;
        c.innerHTML = T`<div class="card-title">${ic("info")} Befehl „/${klar(ev.name)}“ aus dem Projekt freigeben?</div>
          <div class="explain">${ev.geaendert ? T("Der Befehl hat sich seit deiner Freigabe geändert. ") : ""}Der Text stammt aus dem Projektordner (<code>${klar(ev.path)}</code>) und wird zu deinem Auftrag – nur freigeben, wenn du ihm vertraust. Ändert er sich, fragt AI Code Assistant wieder.</div>
          ${skillText(ev.text, [])}
          <div class="card-actions"><button class="btn primary" data-a="ja">Freigeben und ausführen</button>
          <button class="btn danger" data-a="nein">Nicht ausführen</button></div>`;
      } else if (ev.kind === "skill_trust") {
        c.dataset.what = ev.path;
        c.innerHTML = T`<div class="card-title">${ic("info")} Skill „${klar(ev.name)}“ freigeben?</div>
          ${ev.neu ? T`<div class="explain">Ein Befehl in diesem Auftrag hat ihn gerade angelegt. Mit deiner Freigabe nutzt das Modell ihn gleich, sonst arbeitet es ohne ihn weiter.</div>` : ""}
          <div class="explain">${ev.geaendert ? T("Der Skill hat sich seit deiner Freigabe geändert. ") : ""}Er stammt aus dem Projektordner (<code>${klar(ev.path)}</code>). Das Modell befolgt diese Anleitung – nur freigeben, wenn du ihr vertraust. Ändert sich etwas daran, fragt AI Code Assistant wieder.</div>
          ${skillText(ev.text, ev.files || [])}${ev.more ? T`<div class="explain">und ${ev.more} weitere Dateien</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">${ev.neu ? T("Freigeben") : T("Freigeben und ausführen")}</button>
          <button class="btn danger" data-a="nein">${ev.neu ? T("Nicht freigeben") : T("Nicht ausführen")}</button></div>`;
      } else if (ev.kind === "github_pr") {
        c.dataset.what = ev.title;
        const commits = (ev.commits || []).map((m) => `<li><code>${klar(m)}</code></li>`).join("");
        c.innerHTML = T`<div class="card-title">${ic("upload")} Hochladen und Pull-Request öffnen?</div>
          <div style="margin-top:6px"><b>${klar(ev.title)}</b></div>
          <div class="explain">Zweig <code>${klar(ev.branch)}</code> → <code>${klar(ev.base)}</code> in <b>${klar(ev.repo)}</b> · ${ev.count} Commit${ev.count === 1 ? "" : "s"}. Danach ist der Stand auf GitHub sichtbar.</div>
          ${(ev.ziele || []).length ? T`<div class="explain">Hochgeladen wird nach ${ev.ziele.map((u) => `<code>${klar(u)}</code>`).join(", ")}</div>` : ""}
          ${ev.anders ? T`<div class="explain warn">${ic("alert")} <b>Achtung:</b> Das ist eine andere Adresse als beim Abrufen (<code>${klar(ev.abruf)}</code>).</div>` : ""}
          <ul class="commit-files">${commits}${ev.count > (ev.commits || []).length ? T`<li>… und ${ev.count - ev.commits.length} weitere</li>` : ""}</ul>
          ${(ev.uncommitted || []).length ? T`<div class="explain">Nicht dabei (nicht committet, bleibt lokal): ${ev.uncommitted.map(klar).join(", ")}</div>` : ""}
          ${ev.body ? T`<div class="explain">Beschreibung:</div>${klarBox(ev.body)}` : ""}
          ${(ev.vorlage || []).length ? T`<div class="explain warn">${ic("alert")} Aus der Vorlage des Projekts fehlt: ${ev.vorlage.map(klar).join(", ")}</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">Hochladen und öffnen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "github_action") {
        const m = ev.action === "merge", art = ev.pr ? T("Pull-Request") : "Issue";
        const heikel = m && mergeHeikel(ev);
        c.dataset.what = `#${ev.number}`;
        if (heikel) c.classList.add("risky");
        const kopf = m ? T`Pull-Request #${ev.number} mergen?` : ev.action === "close" ? T`${art} #${ev.number} schließen?` : ev.action === "label" ? T`Labels von ${art} #${ev.number} setzen?` : T`${art} #${ev.number} kommentieren?`;
        c.innerHTML = T`<div class="card-title">${ic(m ? "upload" : "info")} ${kopf}</div>
          <div style="margin-top:6px"><b>${klar(ev.title)}</b></div>
          <div class="explain">In <b>${klar(ev.repo)}</b>, mit deinem GitHub-Konto. ${m ? "" : T("Auf GitHub sehen das alle, die das Repository sehen.")}</div>
          ${m ? mergeHtml(ev) : ""}
          ${(ev.dazu || []).length ? T`<div class="explain">Kommt dazu: ${ev.dazu.map((l) => `<code>${klar(l)}</code>`).join(", ")}</div>` : ""}
          ${(ev.weg || []).length ? T`<div class="explain">Wird entfernt: ${ev.weg.map((l) => `<code>${klar(l)}</code>`).join(", ")}</div>` : ""}
          ${ev.text ? klarBox(ev.text) : ""}
          <div class="card-actions"><button class="btn ${heikel ? "" : "primary"}" data-a="ja">${m ? (heikel ? T("Trotzdem mergen") : T("Mergen")) : ev.action === "close" ? T("Schließen") : ev.action === "label" ? T("Labels setzen") : T("Kommentar senden")}</button>
          <button class="btn ${heikel ? "primary" : "danger"}" data-a="nein">Ablehnen</button></div>`;
        prLinks.bestaetigt(turnCtx(ev.turn), ev.repo, ev.number);
        prLinks.meldung(c.querySelector(".card-title"), ev.repo);
      } else if (ev.kind === "pr_text") {
        c.dataset.what = `#${ev.number}`;
        c.innerHTML = T`<div class="card-title">${ic("info")} Beschreibung von Pull-Request #${ev.number} ändern?</div>
          <div style="margin-top:6px"><b>${klar(ev.title)}</b></div>
          <div class="explain">In <b>${klar(ev.repo)}</b>, mit deinem GitHub-Konto. Auf GitHub sehen das alle, die das Repository sehen.</div>
          <div class="explain">So steht es danach dort:</div>${klarBox(ev.text)}
          ${ev.diff ? T`<div class="explain">Das ändert sich:</div><div class="step-detail voll" style="margin-left:0">${diffHtml(ev.diff, klar)}</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">Beschreibung ändern</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
        prLinks.bestaetigt(turnCtx(ev.turn), ev.repo, ev.number);
        prLinks.meldung(c.querySelector(".card-title"), ev.repo);
      } else if (ev.kind === "vorschlag") {
        c.dataset.what = ev.title;
        c.innerHTML = T`<div class="card-title">${ic("upload")} Pull-Request an <b>${klar(ev.repo)}</b> öffnen?</div>
          <div style="margin-top:6px"><b>${klar(ev.title)}</b></div>
          <div class="explain">Mit deinem GitHub-Konto. AICA legt dafür eine Kopie (Fork) des Repositorys in deinem Konto an, falls es noch keine gibt. Der Pull-Request ist öffentlich, wenn das Repository es ist.</div>
          <div class="explain">Änderung in <code>${klar(ev.file)}</code>:</div>${klarBox(ev.aenderung)}
          <div class="explain">Beschreibung:</div>${klarBox(ev.body)}
          ${ev.comment ? T`<div class="explain">Danach als Kommentar:</div>${klarBox(ev.comment)}` : ""}
          <div class="card-actions"><button class="btn primary" data-a="ja">Pull-Request öffnen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "github_secrets") {
        c.classList.add("risky");
        c.innerHTML = T`<div class="card-title">${ic("shield")} Mögliche Zugangsdaten gefunden – öffentliches Repo <b>${klar(ev.name)}</b></div>
          <div class="explain">${ev.count} Fundstelle${ev.count === 1 ? "" : "n"}. Alles, was hochgeladen wird, kann jeder sehen. Prüfe die Stellen, bevor du fortfährst.</div>
          ${ghFindingsHtml(ev.findings || [])}${ev.count > (ev.findings || []).length ? T`<div class="explain">und ${ev.count - ev.findings.length} weitere Fundstellen</div>` : ""}
          <div class="card-actions"><button class="btn primary" data-a="nein">Abbrechen</button>
          <button class="btn danger" data-a="ja">Trotzdem hochladen</button></div>`;
      } else if (ev.kind === "repo") {
        const mb = ev.size_kb ? T` · etwa ${Math.max(1, Math.round(ev.size_kb / 1024))} MB` : "";
        c.innerHTML = T`<div class="card-title">${ic("download")} AI Code Assistant möchte ein GitHub-Projekt ${ev.into ? T("in dein Projekt") : T("zum Lesen")} herunterladen</div>
          <div style="margin-top:6px"><code>${klar(ev.name)}</code>${klar(mb)}</div>
          ${ev.description ? `<div class="explain">${klar(ev.description)}</div>` : ""}
          <div class="explain">${ev.into
            ? T`Nur der aktuelle Stand, in deinen (leeren) Projektordner „${klar(ev.into)}“. Danach ist es dein Projekt: Das Modell kann den Code durchsuchen, lesen und – wenn du es beauftragst – ändern.`
            : T("Nur der aktuelle Stand, in den Datenordner der App. Das Modell kann den Code dann durchsuchen und lesen, aber nichts daran ändern.")}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Herunterladen</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "github_private") {
        const was = { list: T("die Liste deiner privaten Repositories sehen"), read: T("in einem privaten Repository lesen"), clone: T("ein privates Repository herunterladen") }[ev.action];
        c.innerHTML = T`<div class="card-title">${ic("shield")} AI Code Assistant möchte ${was}</div>
          ${ev.name ? `<div style="margin-top:6px"><code>${klar(ev.name)}</code></div>` : ""}
          <div class="explain">${ev.action === "list" ? T("Das Modell bekommt die Namen und Beschreibungen. Lehnst du ab, sieht es nur die öffentlichen.") : T("Es gehört nicht zum offenen Projekt. Das Modell bekommt, was es dort liest. Stimme zu, wenn das zu deinem Auftrag passt.")}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn" data-a="immer">Für alle meine Repositories erlauben (bis zum Neustart)</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "nachricht") {
        c.innerHTML = postFrage(ev);
        postWahl(c);
      } else if (ev.kind === "web") {
        const search = ev.action === "search";
        c.innerHTML = T`<div class="card-title">${ic("globe")} AI Code Assistant möchte ${search ? T("im Internet suchen") : T("eine Webseite lesen")}</div>
          <div style="margin-top:6px">${search ? T`„${klar(ev.what)}“` : `<code>${klar(ev.what)}</code>`}</div>
          <div class="explain">${search ? T("Nur dieser Suchbegriff geht an die Suchmaschine. Das Modell hat ihn formuliert: Steht etwas aus deinem Projekt darin, das nicht hinaus soll, lehne ab.") : T("Die Seite wird abgerufen und dem Modell als Text gegeben. Der Server sieht dabei die ganze Adresse.")}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn" data-a="immer">${search ? T("Suchen immer erlauben (bis zum Neustart)") : T`<code>${klar(ev.host)}</code> immer erlauben (bis zum Neustart)`}</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "page") {
        c.innerHTML = T`<div class="card-title">${ic("globe")} AI Code Assistant möchte eine Seite ${ev.steps ? T("bedienen") : T("ansehen")}</div>
          <div style="margin-top:6px"><code>${klar(ev.what)}</code></div>
          ${ev.steps ? T`<ol>${ev.steps.map((s) => `<li>${klar(s)}</li>`).join("")}</ol>
          <div class="explain"><b>Klicks und Eingaben können in deiner Anwendung Daten ändern.</b></div>` : ""}
          <div class="explain">Die Seite öffnet sich kurz in einem unsichtbaren Browser mit leerem Profil. Ihre Skripte laufen dabei. Internet und Dateien außerhalb des Projekts sind gesperrt. ${ev.cloud
            ? T("<b>Du nutzt ein Cloud-Modell: Text, Fehler und Foto gehen an den Anbieter.</b>") : T("Text und Fehler gehen an dein Modell, das Foto nur, wenn es Bilder sieht.")}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn" data-a="immer">${ev.steps ? T`Bedienen für „${klar(ev.scope)}“ immer erlauben (bis zum Neustart)` : T`Ansehen für „${klar(ev.scope)}“ immer erlauben (bis zum Neustart)`}</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "db") {
        const q = ev.what === "query";
        c.innerHTML = T`<div class="card-title">${ic("search")} ${q ? T("Abfrage in deiner Datenbank") : T("Tabellen und Spalten nachsehen in")} „${klar(ev.database)}“</div>
          ${q ? `${klarBox(ev.sql)}` : ""}
          <div class="explain">${ev.immer === false ? `<b>${klar(ev.hinweis)}</b>` : klar(ev.hinweis || T("Nur lesend, es wird nichts geändert."))} ${ev.cloud ? T`<b>Du nutzt ein Cloud-Modell: ${q ? T("Die gelesenen Zeilen") : T("Tabellen- und Spaltennamen")} gehen an den Anbieter.</b>`
            : T`${q ? T("Die gelesenen Zeilen") : T("Tabellen- und Spaltennamen")} gehen an dein Modell und stehen danach in der Unterhaltung.`}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          ${ev.immer === false ? "" : T`<button class="btn" data-a="immer">Für diese Datenbank immer erlauben (bis zum Neustart)</button>`}
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "login") {
        if (ev.method === "DELETE") c.classList.add("risky");
        c.innerHTML = zugangFrage(ev);
      } else if (ev.kind === "website") {
        c.innerHTML = websiteFrage(ev);
      } else if (ev.kind === "mcp") {
        c.innerHTML = T`<div class="card-title">${ic("plug")} Externes Werkzeug: <code>${klar(ev.tool)}</code> vom MCP-Server „${klar(ev.server)}“</div>
          ${klarBox(ev.args)}
          <div class="explain">Diese Angaben gehen an den Server${ev.url ? T` im Netz: <code>${klar(ev.url)}</code>` : ""}. Was er damit macht (lesen, ändern, senden), bestimmt der Server.</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn" data-a="immer">Immer erlauben (bis zum Neustart)</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "server") {
        c.innerHTML = sshFrage(ev);           // ssh.js
        if (ev.riskant || ev.geheim) c.classList.add("risky");
      } else if (ev.kind === "git_mail") {
        c.innerHTML = T`<div class="card-title">${ic("shield")} Neutrale E-Mail-Adresse für Commits verwenden?</div>
          ${klarBox(ev.neu)}
          <div class="explain">GitHub hat das Hochladen abgelehnt, weil deine private E-Mail-Adresse in einem Commit steht. Mit dieser Adresse ordnet GitHub die Commits weiter deinem Konto zu. Sie gilt nur für dieses Projekt. Bereits hochgeladene Commits ändern sich nicht.</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Verwenden</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "linux_netz") {
        c.innerHTML = T`<div class="card-title">${ic("search")} Darf dieser Befehl im Linux ins Internet?</div>
          ${klarBox(ev.command)}
          <div class="explain">Meist geht es darum, Pakete zu laden. Der Befehl kennt die Kopie deines Projekts und erreicht in dieser Zeit auch dein Heimnetz. Danach ist das Netz wieder zu.${ev.zusatz ? " " + klar(ev.zusatz) : ""}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Einmal erlauben</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "macro") {
        c.classList.add("risky");
        c.innerHTML = T`<div class="card-title">${ic("alert")} ${ev.macros.length ? T("Diese Makros in Excel ausführen?") : T("Dieses VBA in Excel übersetzen?")}</div>
          ${klarBox([...ev.macros, ...(ev.workbook ? [T`Arbeitsmappe: ${ev.workbook} (als Kopie)`] : [T("Neue leere Arbeitsmappe")]),
            ...(ev.modules.length ? [T`Vorher importieren: ${ev.modules.join(", ")}`] : []),
            ...(ev.buttons.length ? [T`In Meldungen drücken: ${ev.buttons.join(", ")}`] : [])].join("\n"))}
          <div class="explain">Excel läuft unsichtbar und höchstens ${ev.timeout} Sekunden. Deine Arbeitsmappe bleibt, wie sie ist. Makros haben aber alle deine Rechte: Sie können Dateien ändern, Mails senden und Daten abrufen.</div>
          <div class="card-actions"><button class="btn" data-a="ja">Einmal ausführen</button>
          <button class="btn primary" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "addin") {
        c.classList.add("risky");
        c.innerHTML = T`<div class="card-title">${ic("alert")} Add-in „${klar(ev.addin)}“ in ${klar(ev.programm)} laden?</div>
          ${klarBox(ev.projekt)}
          <div class="explain">AI Code Assistant baut und signiert es in einem eigenen Ordner, startet ${klar(ev.programm)} unsichtbar und sieht nach, ob es geladen wird. Das Add-in läuft dabei wirklich, mit deinen Rechten und seinen Verbindungen ins Internet. Ein installiertes Add-in mit diesem Namen ist danach wieder eingetragen.</div>
          <div class="card-actions"><button class="btn" data-a="ja">Einmal laden</button>
          <button class="btn primary" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "sandbox") {
        c.classList.add("risky");
        c.dataset.what = ev.command;
        c.innerHTML = T`<div class="card-title">${ic("shield")} Einmal ohne Schreibschutz ausführen?</div>
          ${klarBox(ev.command)}
          <div class="explain">${klar(ev.reason)}</div>
          <div class="card-actions"><button class="btn" data-a="ja">Einmal ohne Schutz</button>
          <button class="btn primary" data-a="nein">Nicht ausführen</button></div>`;
      } else if (ev.kind === "command" && ev.program && !ev.reason) {
        c.innerHTML = T`<div class="card-title">${ic("alert")} Eingabe an das laufende Programm <code>${klar(ev.program)}</code></div>
          ${klarBox(ev.command)}
          <div class="explain">${ev.console ? T("Diese Eingabe wird dort als Befehl ausgeführt. Jede Zeile wird einzeln gefragt.")
            : T("Gilt für alle weiteren Eingaben an dieses Programm, bis es endet.")}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "command" && ev.reason) {
        c.classList.add("risky");
        c.innerHTML = T`<div class="card-title">${ic("shield")} Riskanter Befehl – bitte prüfen</div>
          ${klarBox(ev.command)}
          <div class="explain">${klar(ev.reason.charAt(0).toUpperCase() + ev.reason.slice(1))}. Solche Befehle fragt AI Code Assistant immer nach – auch bei „Alles ohne Nachfrage“.</div>
          <div class="card-actions"><button class="btn" data-a="ja">Trotzdem ausführen</button>
          <button class="btn primary" data-a="nein">Ablehnen</button></div>`;
      } else if (ev.kind === "command") {
        c.innerHTML = T`<div class="card-title">${ic("alert")} AI Code Assistant möchte einen Befehl ausführen</div>
          ${klarBox(ev.command)}
          <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
          <button class="btn" data-a="immer" title="${ev.remember ? T("Gilt dauerhaft für dieses Projekt. In der Projektumgebung (Freigaben) wieder löschbar.") : T("Gilt bis zum Neustart der App.")}">${ev.key === ev.command ? T("Genau diesen Befehl immer erlauben") : T`Immer erlauben für „${klar(ev.key)}“`}${ev.remember ? T(" in diesem Projekt") : T(" (bis zum Neustart)")}</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      } else {
        c.innerHTML = T`<div class="card-title">${ic("file")} ${ev.linux ? T`<code>${klar(ev.path)}</code> aus dem Linux ins Projekt übernehmen?` : T`AI Code Assistant möchte <code>${klar(ev.path)}</code> ändern`}</div>
          ${ev.linux ? T('<div class="explain">Die Datei hat ein Programm im Linux zum Testen erzeugt.</div>') : ""}
          <div class="step-detail voll" style="margin-left:0">${diffHtml(ev.diff, klar)}</div>
          <div class="card-actions"><button class="btn primary" data-a="ja">${ev.linux ? T("Übernehmen") : T("Ändern")}</button>
          <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
      }
      if (ev.anlass) {                       // darf es eigentlich, aber niemand hat es verlangt
        c.classList.add("risky");
        c.querySelector(".card-title").insertAdjacentElement("afterend", el("div", "explain", `<b>${klar(ev.anlass)}</b>`));
      }
      c.querySelectorAll("[data-a]").forEach((b) => (b.onclick = () => api("/api/permission", { id: ev.id, answer: b.dataset.a }).catch((e) => toast(e.message))));
      workClose(t);
      t.el.appendChild(c);
      klarHinweise(c, ev);
      frageDa(c);
      scrollDown(true);
      break;
    }
    case "permission_done": {
      setTimeout(frageZustand);
      const c = document.getElementById("perm-" + ev.id);
      if (c && c.dataset.kind === "question") { questionDone(c, ev.answer); break; }
      if (c && c.dataset.kind === "plan") { planDone(c, ev.answer); break; }
      // Internet-Rückfragen nach der Antwort ausblenden: der Schritt darüber zeigt das Ergebnis schon
      if (c && ["web", "page"].includes(c.dataset.kind) && ev.answer !== "nein") { c.remove(); break; }
      // Erlaubte Befehle/Dateiänderungen: Karte wird zu einer Zeile im Arbeitsblock (der Schritt zeigt das Ergebnis)
      if (c && ["command", "file", "edit", "git_commit", "git_branch"].includes(c.dataset.kind) && ev.answer !== "nein") {
        const t = turns.get(c.dataset.turn);
        c.remove();
        if (t) {
          const w = workReopen(t) || workOpen(t);
          const what = { command: T("Befehl"), git_commit: "Commit", git_branch: T("Zweig") }[c.dataset.kind] || T("Änderung");
          w.body.appendChild(el("div", "notice", T`${ic("shield")}<span>${what} erlaubt${ev.answer === "immer" ? T(" (ab jetzt immer)") : ""}: <code>${klar(c.dataset.what)}</code></span>`));
        }
        break;
      }
      if (c) c.classList.add("done");
      if (c) { const a = c.querySelector(".card-actions"); if (a && a.contains(document.activeElement)) $("input").focus({ preventScroll: true }); if (a) a.outerHTML = `<div class="explain" style="margin-top:8px">${ev.answer === "nein" ? T("Abgelehnt") : T("Erlaubt")}</div>`; }
      break;
    }
    case "changes": {
      const t = turnCtx(ev.turn);
      const add = ev.files.reduce((a, f) => a + f.added, 0), rem = ev.files.reduce((a, f) => a + f.removed, 0);
      const c = el("div", "card");
      c.id = "changes-" + ev.turn;
      c.classList.add("changes");
      const tests = ev.files.some((f) => isTestFile(f.path));
      c.innerHTML = T`<div class="ch-head"><button type="button" class="ab-auf" aria-expanded="false">${ic("chevron", "chev")}<span class="ch-title">${ev.files.length} Datei${ev.files.length === 1 ? "" : "en"} geändert</span>
          <span class="ch-num">${plusMinus(add, rem)}</span>
          ${tests ? T('<span class="badge warn" title="AI Code Assistant hat eine Testdatei geändert – bitte prüfen, ob der Test noch das Richtige prüft.">Testdatei</span>') : ""}
          <span class="ch-namen">${esc(ev.files.map((f) => f.path.split("/").pop()).join(", "))}</span></button>
          <span class="card-actions"><button class="btn ghost" data-act="show" hidden>Alle anzeigen</button>
          <button class="btn ghost danger" data-act="undo" title="Alle Änderungen dieses Auftrags zurücknehmen">${ic("undo")} Rückgängig</button></span></div>
        <div class="files" hidden>${ev.files.map((f, i) => `<button type="button" class="file-row" data-i="${i}" aria-expanded="false">${ic("chevron", "chev")}${pfadHtml(f.path)}
          ${f.created ? T('<span class="badge">neu</span>') : ""}${f.deleted ? T('<span class="badge">gelöscht</span>') : ""}
          ${isTestFile(f.path) ? T('<span class="badge warn" title="AI Code Assistant hat eine Testdatei geändert – bitte prüfen, ob der Test noch das Richtige prüft.">Testdatei</span>') : ""}
          <span class="fr-num">${plusMinus(f.added, f.removed)}</span></button>`).join("")}</div>`;
      const liste = (auf) => {
        c.querySelector(".ab-auf").setAttribute("aria-expanded", auf);
        c.querySelector(".files").hidden = !auf;
        c.querySelector('[data-act="show"]').hidden = !auf || ev.files.length < 2;
      };
      const showDiff = (i) => {
        liste(true);                         // auch der Sprung aus einem Kommentar klappt die Liste auf
        const row = c.querySelector(`.file-row[data-i="${i}"]`);
        const nx = row.nextElementSibling;
        if (nx && nx.classList.contains("step-detail")) { row.setAttribute("aria-expanded", "false"); return nx.remove(); }
        row.setAttribute("aria-expanded", "true");
        const box = el("div", "step-detail", hunkDiffHtml(ev.files[i]));
        if (c.classList.contains("undone")) box.querySelectorAll(".hunk-bar .btn").forEach((b) => b.remove());
        // eine Ablehnung verschiebt die Zeilennummern der folgenden Abschnitte – angenommen bleibt angenommen
        const texts = splitHunks(ev.files[i].diff);
        const key = (h) => ev.files[i].path + "\u0000" + texts[h].split("\n").slice(1).join("\n");   // ohne @@-Kopf (Zeilennummern verschieben sich)
        const mark = (hb) => { hb.classList.add("accepted"); hb.querySelector(".hunk-state").textContent = T("angenommen"); };
        box.querySelectorAll(".hunk-box").forEach((hb) => {
          const h = +hb.dataset.h;
          if (c._acc.has(key(h))) mark(hb);
          hb.querySelector('[data-hunk="ok"]')?.addEventListener("click", () => {
            c._acc.add(key(h)); mark(hb);
          });
          hb.querySelector('[data-hunk="no"]')?.addEventListener("click", async (e) => {
            if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
            e.currentTarget.disabled = true;
            try {
              await api("/api/reject_hunk", { turn: ev.turn, path: ev.files[i].path, hunk: h, text: splitHunks(ev.files[i].diff)[h] });
            } catch (err) { e.currentTarget.disabled = false; toast(err.message); }
          });
        });
        if (!c.classList.contains("undone")) kommentare.binden(box, ev.turn, ev.files[i]);   // G5
        row.insertAdjacentElement("afterend", box);
      };
      c._files = ev.files;
      c._show = showDiff;
      c._acc = new Set();   // angenommene Abschnitte (nur Anzeige)
      c.querySelectorAll(".file-row").forEach((r) => (r.onclick = () => showDiff(+r.dataset.i)));
      c.querySelector(".ab-auf").onclick = () => {
        const auf = c.querySelector(".files").hidden;
        liste(auf);
        if (auf && ev.files.length === 1 && c.querySelector(".file-row").getAttribute("aria-expanded") !== "true") showDiff(0);   // eine Datei: gleich der Unterschied
      };
      c.querySelector('[data-act="show"]').onclick = (e) => {
        const open = c.querySelectorAll('.file-row[aria-expanded="true"]').length === ev.files.length;
        ev.files.forEach((_, i) => { const r = c.querySelector(`.file-row[data-i="${i}"]`); if ((r.getAttribute("aria-expanded") === "true") === open) showDiff(i); });
        e.currentTarget.textContent = open ? T("Alle anzeigen") : T("Alle ausblenden");
      };
      c.querySelector('[data-act="undo"]').onclick = async () => {
        if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
        try {
          const r = await api("/api/undo", { turn: ev.turn });
          if (r.frage) resetDialog({ title: T("Rückgängig machen"), files: r.frage.length === ev.files.length ? [] : ev.files.map((f) => f.path).filter((f) => !r.frage.includes(f)), later: r.frage,
            unclear: r.unbekannt, go: async () => { if ((await api("/api/undo", { turn: ev.turn, gesehen: r.frage })).frage) throw new Error(T("Inzwischen haben sich weitere Dateien geändert. Bitte noch einmal versuchen.")); } });
        } catch (e) { toast(e.message, 7000); }
      };
      workClose(t);
      abschluss(t, c);
      break;
    }
    case "hunk_rejected": {
      setTimeout(() => ergebnisAlt(ev.turn));
      kommentare.abgelehnt(ev);
      const c = document.getElementById("changes-" + ev.turn);
      if (!c || !c._files) break;
      const i = c._files.findIndex((f) => f.path === ev.path);
      if (i < 0) break;
      c._files[i] = Object.assign({}, c._files[i], ev.file);
      const row = c.querySelector(`.file-row[data-i="${i}"]`);
      row.querySelector(".fr-num").innerHTML = `${plusMinus(ev.file.added, ev.file.removed)}`;
      if (ev.file.reverted) row.classList.add("reverted");
      const add = c._files.reduce((a, f) => a + f.added, 0), rem = c._files.reduce((a, f) => a + f.removed, 0);
      c.querySelector(".ch-num").innerHTML = plusMinus(add, rem);
      c.classList.toggle("undone", c._files.every((f) => f.reverted));
      c.querySelector('[data-act="undo"]').hidden = c.classList.contains("undone");
      if (row.getAttribute("aria-expanded") === "true") {      // neu aufbauen; der Knopf mit dem Fokus fällt dabei weg
        const da = row.nextElementSibling.contains(document.activeElement) || document.activeElement === document.body;
        c._show(i); c._show(i);
        if (da) row.focus({ preventScroll: true });
      }
      break;
    }
    case "undone": {
      const c = document.getElementById("changes-" + ev.turn);
      if (!c) break;
      const rest = (ev.fehler || []).length;                       // teilweise: „Rückgängig“ bleibt für einen neuen Versuch
      c.classList.toggle("undone", !rest);
      const da = c.contains(document.activeElement);
      c.querySelector(".card-actions").hidden = !rest;
      diffsNeu(c);
      ergebnisAlt(ev.turn);
      document.getElementById("undo-" + ev.turn)?.remove();
      const n = el("div", "explain rewound"); n.id = "undo-" + ev.turn;
      n.innerHTML = `<span>${ic("undo")} ${rest ? T`${ev.files.length} Datei${ev.files.length === 1 ? "" : "en"} zurückgesetzt, nicht möglich bei: ${esc(ev.fehler.join("; "))}` : T("Rückgängig gemacht – Dateien wiederhergestellt.")}</span>${ev.zurueck ? T(' <button type="button" class="btn ghost small">Doch wiederherstellen</button>') : ""}`;
      const b = n.querySelector("button");
      if (b) b.onclick = async () => {
        if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
        b.disabled = true;
        try { await api("/api/undo/zurueck", { turn: ev.turn }); refresh(); } catch (e) { b.disabled = false; toast(e.message, 7000); }
      };
      c.after(n);
      if (da) b?.focus({ preventScroll: true });
      break;
    }
    case "undone_zurueck": {
      const n = document.getElementById("undo-" + ev.turn), c = document.getElementById("changes-" + ev.turn);
      if (n) n.innerHTML = T`<span>${ic("undo")} Rückgängig aufgehoben, ${ev.files.length} Datei${ev.files.length === 1 ? " ist" : "en sind"} wieder da.${(ev.fehler || []).length ? T` Nicht wiederhergestellt: ${esc(ev.fehler.join("; "))}` : ""}</span>`;
      if (c) { c.classList.remove("undone"); c.querySelector(".card-actions").hidden = false; diffsNeu(c); }
      ergebnisAlt(ev.turn, false);
      break;
    }
    case "checkpoint": {
      const t = turnCtx(ev.turn);
      const c = el("div", "card checkpoint");
      c.id = "cp-" + ev.id;
      const n = ev.count;
      c.innerHTML = T`<div class="ch-head"><button type="button" class="ab-auf" aria-expanded="false">${ic("chevron", "chev")}<span class="ch-title">Befehle haben ${ev.extra.length} weitere Datei${ev.extra.length === 1 ? "" : "en"} verändert</span></button>
          <span class="card-actions"><button class="btn ghost small" data-cp>${ic("undo")} Stand vor dieser Aufgabe</button></span></div>
        <div class="cp-body" hidden>${ev.extra.map((f) => `<div class="env-file">${esc(f)}</div>`).join("")}
        <div class="explain">„Stand vor dieser Aufgabe“ setzt die ${n} Datei${n === 1 ? "" : "en"} zurück, die dieser Auftrag geändert hat – auch die, die das Modell selbst geändert hat. Alles andere bleibt.</div></div>`;
      c.querySelector(".ab-auf").onclick = (e) => {
        const b = c.querySelector(".cp-body");
        b.hidden = !b.hidden;
        e.currentTarget.setAttribute("aria-expanded", !b.hidden);
      };
      c.querySelector("[data-cp]").onclick = async (e) => {
        if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
        const b = e.currentTarget; b.disabled = true;
        try {
          const p = (await api("/api/checkpoint/restore", { id: ev.id })).plan;
          resetDialog({ title: T("Stand vor dieser Aufgabe"), files: p.files.filter((f) => !p.spaeter.includes(f)), later: p.spaeter, other: p.bleibt, go: async () => {
            const r = await api("/api/checkpoint/restore", { id: ev.id, gesehen: p });
            toast(r.offen.length ? T`${r.files.length} Datei(en) zurückgesetzt, nicht möglich bei: ${r.offen.slice(0, 5).join(", ")}` : T`${r.files.length} Datei(en) zurückgesetzt.`, r.offen.length ? 9000 : 3200);
            refresh();
          } });
        } catch (err) { toast(err.message, 8000); }
        b.disabled = false;
      };
      workClose(t);
      abschluss(t, c);
      break;
    }
    case "checkpoint_restored": {
      const c = document.getElementById("cp-" + ev.id) || document.getElementById("changes-" + ev.turn);
      if (c) {
        c.classList.add("undone");
        c.dataset.sicher = ev.sicher || "";
        c.querySelectorAll("[data-cp]").forEach((b) => (b.hidden = true));
        ergebnisAlt(ev.turn);
        c.insertAdjacentHTML("beforeend", T`<div class="explain cp-done">Auf den Stand vor dieser Aufgabe zurückgesetzt (${ev.files.length} Datei${ev.files.length === 1 ? "" : "en"}).</div>`);
      }
      break;
    }
    case "verified": {
      // Zwischenprüfungen gehören zum Ablauf (Arbeitsblock); das Endergebnis zeigt die Ergebnis-Karte.
      // Ist der Block schon abgeschlossen (Antwort steht darunter), kommt die Prüfung in diesen Block –
      // kein neuer, fast leerer Block.
      const t = turnCtx(ev.turn), w = t.work && t.work.done ? t.work : workOpen(t);
      const what = CHECK_TEXT[ev.kind || "tests"] || CHECK_TEXT.tests;
      // U1: derselbe Lauf steht schon als Schritt direkt darüber – dort ergänzen statt eine zweite Zeile
      const prev = (t.steps && t.steps.lastElementChild) || w.body.lastElementChild;
      const pSum = prev && prev.classList.contains("step") && prev.querySelector(".step-summary");
      const pIcon = pSum && prev.querySelector(".step-icon");
      if (pSum && pIcon.classList.contains(ev.ok ? "ok" : "err")
          && pSum.textContent === (ev.summary ? "· " + ev.summary : "")) {
        pSum.textContent = `· ${ev.ok ? what.ok : what.bad}${ev.summary ? " · " + ev.summary : ""}`;
        if (!w.done) workStatus(w, ev.ok ? what.ok : what.bad);
        break;
      }
      const v = el("div", "notice", `${ic(ev.ok ? "check" : "x")}<span>${esc(ev.ok ? what.ok : what.bad)}${ev.summary ? ` · ${esc(ev.summary)}` : ""}</span>`);
      w.body.appendChild(v);
      if (!w.done) workStatus(w, ev.ok ? what.ok : what.bad);
      break;
    }
    case "notice": {
      // Fortschritts-Hinweise gehören in den Arbeitsblock, Warnungen bleiben sichtbar im Verlauf.
      const t = turnCtx(ev.turn), n = noticeEl(ev.text);
      if (["projekttexte", "skills", "rollen"].includes(ev.act)) {      // bleibt sichtbar im Verlauf, mit Weg zur Freigabe
        const b = el("button", "btn small", T("Ansehen und freigeben"));
        b.style.cssText = "flex:none;white-space:nowrap";
        b.onclick = ev.act === "projekttexte" ? openProjekttexte : () => openFreigaben(ev.act);
        n.appendChild(b);
        workClose(t); t.el.appendChild(n);
      }
      else if (ev.act === "programm" || n.classList.contains("warn")) { workClose(t); t.el.appendChild(n); }
      else if (t.lastText && t.work && t.work.done && !t.text) t.work.body.appendChild(n);   // nach der Antwort: in den letzten Block
      else {
        const w = workOpen(t); w.body.appendChild(n); workStatus(w, ev.text.replace(/\s*…$/, "") + " …");
        if (/führt zuerst die Tests aus/.test(ev.text)) w.baselineNext = true;
      }
      break;
    }
    case "plan": {
      // Endgültige Schritte (ggf. vom Nutzer geändert) für die Fortschrittsanzeige merken
      const c = turnCtx(ev.turn).planCard;
      if (c) { c.dataset.steps = JSON.stringify(ev.steps || []); planDone(c, "los"); }
      break;
    }
    case "todos": {
      // D3: Aufgabenliste des Modells – eine Karte je Auftrag, wird bei jeder Änderung neu gefüllt
      const t = turnCtx(ev.turn);
      if (!t.todoCard) {
        t.todoCard = el("div", "card todo-card");
        workClose(t);
        t.el.appendChild(t.todoCard);
      }
      const items = ev.items || [];
      const done = items.filter((i) => i.status === "done").length;
      const mark = { done: ic("check"), in_progress: "▶", pending: "○" };
      t.todoCard.innerHTML = T`<div class="card-title">${ic("list")} Aufgabenliste · ${done} von ${items.length} erledigt</div>
        <ul class="todo-list">${items.map((i) => `<li class="${i.status}"><span class="todo-mark">${mark[i.status] || "○"}</span>${esc(i.text)}</li>`).join("")}</ul>`;
      scrollDown();
      break;
    }
    case "plan_progress": {
      const c = turnCtx(ev.turn).planCard;
      if (c) planProgress(c, ev.done || [], ev.current);
      break;
    }
    case "error_locations": {
      // Stellen aus einer eingefügten Fehlermeldung: als Kästchen direkt unter der Nachricht, Code zum Aufklappen
      const t = turnCtx(ev.turn);
      const box = el("div", "err-locs");
      box.innerHTML = T`<span class="el-head">${ic("alert")} Fehlerstelle${ev.items.length === 1 ? "" : "n"} im Projekt:</span>
        ${ev.items.map((it, i) => T`<button type="button" class="el-chip" data-i="${i}" aria-expanded="false" title="Code an dieser Stelle zeigen">${pfadHtml(it.path)}:${it.line}</button>`).join("")}
        <pre class="el-code" hidden></pre>`;
      const pre = box.querySelector(".el-code");
      box.querySelectorAll(".el-chip").forEach((b) => (b.onclick = () => {
        const open = b.getAttribute("aria-expanded") === "true";
        box.querySelectorAll(".el-chip").forEach((x) => x.setAttribute("aria-expanded", "false"));
        if (open) { pre.hidden = true; return; }
        b.setAttribute("aria-expanded", "true");
        pre.textContent = ev.items[+b.dataset.i].snippet;
        pre.hidden = false;
      }));
      t.el.appendChild(box);
      scrollDown();
      break;
    }
    case "nachricht":                                // nachrichten.js
      postZeigen(ev);
      break;
    case "notiz":                                    // notizen.js
      notizZeigen(ev);
      break;
    case "rule_suggest": {
      turnCtx(ev.turn).ruleSug = ev.rules || [];
      break;
    }
    case "suggest_project": {
      turnCtx(ev.turn).projSug = { text: ev.text };
      break;
    }
    case "choices": {
      // Auswahl, die das Modell nur als Text geschrieben hat – Knöpfe erscheinen mit dem Ende des Auftrags
      turnCtx(ev.turn).choices = { question: ev.question, options: ev.options || [] };
      break;
    }
    case "beweis": {
      const t = turnCtx(ev.turn), neu = beweisCard(ev);
      if (t.beweis) t.beweis.replaceWith(neu);
      else abschluss(t, neu);
      t.beweis = neu;
      if (t.rc) t.rc.querySelectorAll(".rc-beweis").forEach((b) => b.remove());
      zeigeHochladen();
      scrollDown();
      break;
    }
    case "gemergt":                                  // uebergabe.js
      turnCtx(ev.turn).gemergt = ev.number;
      break;
    case "uebergabe":
      uebergabeZeigen(ev);
      break;
    case "turn_end": {
      const t = turnCtx(ev.turn);
      setThinking(t, false);
      workClose(t);
      if (t.text) { zeigeAntwort(t); t.text = null; }
      if (t.text && t.textRaw.trim()) t.lastText = t.textRaw;
      if (!ev.error && ev.result) { const rc = resultCard(ev.result); if (rc) { abschluss(t, rc, true); t.rc = rc; } }
      if (t.ab && t.ab !== t.el.lastElementChild) t.el.appendChild(t.ab);      // Warteschlange: der Befund kam schon vor dem Ende
      if (!ev.error && t.choices) { t.el.appendChild(choiceCard(t.choices)); t.choices = null; }
      if (!ev.error && t.ruleSug && t.ruleSug.length) { t.el.appendChild(ruleSuggestCard(t.ruleSug)); t.ruleSug = null; }
      if (!ev.error && t.projSug) { t.el.appendChild(projSuggestCard(t.projSug)); t.projSug = null; }
      ansagen(ev.error ? ev.error === "abgebrochen" ? T("Gestoppt") : friendlyError(ev.error)
        : t.rc ? t.rc.querySelector("b").textContent : T("Antwort fertig"));
      if (ev.error) t.el.appendChild(ev.error === "abgebrochen"
        ? el("div", "notice", T`${ic("stop")}<span>Gestoppt</span>`)
        : el("div", "error", `${ic("alert")}<span>${esc(friendlyError(ev.error))}</span>`));
      const foot = el("div", "turn-foot");
      if (ev.error && t.userText) {
        // Fortsetzen: Hat das Modell schon etwas getan, geht es mit „weiter“ an derselben Stelle weiter,
        // sonst wird der ursprüngliche Auftrag noch einmal geschickt.
        const did = t.el.querySelector(".md, .card");
        const b = el("button", "btn small", `${ic("retry")} ${did ? T("Fortsetzen") : T("Erneut senden")}`);
        b.title = did ? T("Das Modell macht an der Stelle weiter, an der es gestoppt wurde") : T("Den Auftrag noch einmal schicken");
        b.onclick = () => sendText(did ? T("Bitte mach dort weiter, wo du aufgehört hast.") : t.userText);
        foot.appendChild(b);
      }
      if (t.lastText) {
        const cb = el("button", "icon-btn sm", ic("copy"));
        cb.title = T("Antwort kopieren"); cb.setAttribute("aria-label", cb.title);
        cb.onclick = () => copyText(t.lastText, cb);
        foot.appendChild(cb);
      }
      const s = ev.stats;
      if (s) {
        const short = [fmtMs(s.total_ms - (s.wait_ms || 0))];     // ohne die Zeit, in der eine Rückfrage offen war
        if (s.tokens_per_s) short.push(T`${String(s.tokens_per_s).replace(".", KOMMA)} Token/s`);
        const full = [T`Gesamt ${fmtMs(s.total_ms)}`];
        if (s.model_ms) full.push(T`Modell ${fmtMs(s.model_ms)}`);
        if (s.tool_ms) full.push(T`Werkzeuge ${fmtMs(s.tool_ms)}`);
        if (s.wait_ms > 1000) full.push(T`Warten auf deine Antwort ${fmtMs(s.wait_ms)}`);
        if (s.prompt_tokens) full.push(T`${fmtNum(s.prompt_tokens)} Token gelesen`);
        if (s.completion_tokens) full.push(T`${fmtNum(s.completion_tokens)} Token geschrieben`);
        const kostet = cloudNutzung.auftrag(s.kosten_usd);
        if (kostet) full.push(kostet);
        const st = el("span", "turn-stats", short.join(" · "));
        st.title = full.join("\n");
        foot.appendChild(st);
      }
      if (foot.childElementCount) t.el.appendChild(foot);
      setBusy(false);
      scrollDown();
      break;
    }
  }
}

const CHECK_TEXT = {
  tests: { ok: T("Tests bestanden"), bad: T("Tests schlagen fehl"), name: "Tests" },
  build: { ok: T("Projekt lässt sich fehlerfrei übersetzen"), bad: T("Projekt lässt sich nicht übersetzen"), name: T("Übersetzen") },
  manual: { ok: "", bad: "", name: T("selbst ausprobieren") },
  static: { ok: "", bad: "", name: T("statisch geprüft") },
  excel: { ok: T("Alle verglichenen Werte stimmen mit Excel überein"), bad: T("Werte weichen noch von Excel ab"), name: T("Vergleich mit Excel") },
  selftest: { ok: T("Selbsttest bestanden"), bad: T("Selbsttest schlägt fehl"), name: T("Selbsttest") },
};

// Alles nach dem Auftrag steht in einem Kasten, eine Zeile je Punkt: Ergebnis, Änderungen, Dateien aus Befehlen, Aussagekraft der Tests
function abschluss(t, zeile, vorn) {
  if (!t.ab) t.el.appendChild(t.ab = el("div", "abschluss"));
  if (vorn) t.ab.prepend(zeile); else t.ab.appendChild(zeile);
}

// Letzte Zeile im Kasten: Die Änderung liegt nur auf diesem PC, während auf GitHub ein Pull-Request offen ist. Gesehen 29.12.2026:
// „Fertig und geprüft“, der Pull-Request blieb rot, und offen blieb, ob noch etwas passiert. Hochladen startet nur der Nutzer.
let hochZeile = null;
function zeigeHochladen() {
  const t = [...turns.values()].pop(), pr = S && !busy ? prNow() : null, st = pr && ghStatus();
  const da = !!(pr && t && t.rc && !t.rc.hidden && !t.rc.classList.contains("bad") && st.connected && st.toUpload);
  if (hochZeile && (!da || hochZeile.parentElement !== t.ab)) { hochZeile.remove(); hochZeile = null; }
  if (!da) return;
  const rot = pr.checks.length, key = `${pr.number}|${!!rot}`;
  if (hochZeile && hochZeile._key === key) { if (hochZeile !== t.ab.lastElementChild) t.ab.appendChild(hochZeile); return; }
  const c = el("div", "result-card info hochladen", `<span class="rc-icon">${ic("upload")}</span>
    <div class="rc-text"><b>${T("Noch nicht hochgeladen")}</b> <span>${rot ? T`Pull-Request #${pr.number} bleibt rot, bis du die Änderungen hochlädst.`
      : T`Pull-Request #${pr.number} hat die Änderungen noch nicht.`}</span></div><div class="rc-actions"></div>`);
  c._key = key;
  const b = el("button", "btn small primary", `${ic("upload")} ${T("Hochladen …")}`);
  b.onclick = () => openGithub("push");
  c.querySelector(".rc-actions").appendChild(b);
  if (hochZeile) hochZeile.remove();
  t.ab.appendChild(hochZeile = c);
}

// Aussagekraft der Tests (Sprint 24): Scheitern die Tests ohne die Änderung, und bemerken sie eingebaute Fehler?
function beweisCard(b) {
  if (b.status === "läuft") {
    const c = el("div", "result-card info beweis", `<span class="rc-icon"><span class="step-icon run"></span></span>
      <div class="rc-text" title="${T("Läuft im Hintergrund, du kannst weiterarbeiten. Ein neuer Auftrag beendet die Prüfung.")}">${T("Prüft, wie aussagekräftig die Tests sind …")}</div>
      <div class="rc-actions"></div>`);
    const stop = el("button", "btn small", `${ic("stop")} ${T("Stoppen")}`);
    stop.onclick = () => { stop.disabled = true; api("/api/beweis/stop", {}).catch((e) => toast(e.message)); };
    c.querySelector(".rc-actions").appendChild(stop);
    return c;
  }
  if (b.status === "abgebrochen") return el("div", "notice", `${ic("info")}<span>${T("Prüfung der Tests beendet, kein Befund.")}</span>`);
  if (b.status === "unpruefbar")
    return el("div", "notice", `${ic("info")}<span>${T("Prüfung der Tests nicht möglich:")} ${esc(b.grund)}</span>`);
  const v = b.vorher, g = b.gegenprobe, alt = b.alte_tests || [], anf = b.anforderungen || [];
  const zeile = (ok, text) => `<li class="${ok === true ? "good" : ok === false ? "warn" : ""}">${ok === true ? "✓" : ok === false ? "✗" : "–"} ${text}</li>`;
  // Kein grüner Haken: „hoch“ sagt nicht, dass die Lösung stimmt
  const kopf = { belegt: T("Aussagekraft der Tests: hoch"), teilweise: T("Aussagekraft der Tests: mittel"), nicht: T("Aussagekraft der Tests: gering") }[b.status];
  const n = v.rot + v.fehlt, liste = [];
  if (n) liste.push(zeile(v.rot ? true : null, v.rot
    ? (v.rot === 1 ? T("Ohne die Änderung scheitert eine Prüfung, mit ihr besteht sie.")
      : T`Ohne die Änderung scheitern ${v.rot} Prüfungen, mit ihr bestehen sie.`)
    : T("Ohne die Änderung scheitern Prüfungen nur, weil es die neue Funktion noch nicht gab. Das ist ein schwacher Beleg.")));
  else liste.push(zeile(b.umbau ? null : false, b.umbau
    ? T("Kein Test scheitert ohne die Änderung. Bei einem Umbau ist das zu erwarten.")
    : T("Kein Test scheitert ohne die Änderung. Die Tests wären also auch ohne sie grün.")));
  if (g.geprueft) liste.push(zeile(!g.offen.length ? true : b.status === "belegt" ? null : false,
    T`Fehlerprobe: Die Tests bemerken ${g.erkannt} von ${g.geprueft} absichtlich eingebauten Fehlern.`));
  if (g.grund) liste.push(zeile(null, `${g.geprueft ? "" : T("Ohne Fehlerprobe:") + " "}${esc(g.grund)}`));
  if (alt.length) liste.push(zeile(null, T`Frühere Tests wurden angepasst oder entfernt. Bitte ansehen, ob das gewollt ist: ${esc(alt.slice(0, 3).join(", "))}${alt.length > 3 ? " …" : ""}`));
  const ohne = anf.filter((a) => !a.ok);
  if (anf.length) liste.push(zeile(!ohne.length, ohne.length
    ? T`Ohne eigene Prüfung: ${esc(ohne.map((a) => a.text).slice(0, 3).join("; "))}${ohne.length > 3 ? " …" : ""}`
    : anf.length >= 20 ? T("Das Modell nennt zu jeder der ersten 20 Regeln im Auftrag eine Prüfung.")     // MAX_RULES in kern/regeln.py
      : T("Das Modell nennt zu jeder Regel im Auftrag eine Prüfung.")));
  const stellen = g.offen.map((o) => `<li><b>${esc(o.datei)}:${o.zeile}</b><code class="weg">${esc(o.alt)}</code><code class="neu">${esc(o.neu)}</code></li>`).join("");
  // Zugeklappt bleibt sichtbar, was man sich ansehen sollte
  const kurz = [];
  if (!n && !b.umbau) kurz.push(T("kein Test scheitert ohne die Änderung"));
  if (g.offen.length) kurz.push(T`${g.geprueft - g.erkannt} von ${g.geprueft} eingebauten Fehlern nicht bemerkt`);
  if (alt.length) kurz.push(T("frühere Tests angepasst oder entfernt"));
  if (ohne.length) kurz.push(T("nicht jede Regel hat eine Prüfung"));
  const c = el("div", "result-card info beweis", `<details class="rc-text"><summary>${ic("chevron", "chev")}<span><span class="bw-kopf">${kopf}</span>${kurz.length ? ` <span class="bw-kurz">${kurz.join(" · ")}</span>` : ""}</span></summary>
    <div class="bw-mehr"><span>${T("Ob der Auftrag richtig verstanden wurde, zeigt das nicht, denn meist hat das Modell die Tests selbst geschrieben.")}</span><ul class="bw-liste">${liste.join("")}</ul>
    ${stellen ? `<details><summary>${T("Diese Fehler bemerkt kein Test")}</summary><ul class="bw-stellen">${stellen}</ul></details>` : ""}</div></details><div class="rc-actions"></div>`);
  if (b.status !== "belegt" && (g.offen.length || (!n && !b.umbau))) {
    const k = el("button", "btn small", `${ic("check")} ${T("Tests ergänzen")}`);
    k.onclick = () => {
      if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
      const orte = g.offen.map((o) => T`- ${o.datei}, Zeile ${o.zeile}: „${o.alt}“ statt „${o.neu}“`).join("\n");
      sendText(orte ? T("Ergänze Tests, die diese Fehler bemerken würden. Ändere dabei nur Tests, nicht den Programmcode. Richtig ist jeweils die erste Fassung:") + "\n" + orte
        : T("Ergänze einen Test, der ohne deine letzte Änderung scheitert und mit ihr besteht. Ändere dabei nur Tests, nicht den Programmcode."));
    };
    c.querySelector(".rc-actions").appendChild(k);
  }
  return c;
}

// Die Tests liefen nicht, weil ein Programm fehlt: sagen welches, und den Weg anbieten, der hilft
function fehltText(f) {
  const kopf = T`Die Tests liefen nicht: „${f.name}“ fehlt auf diesem Rechner.`;
  if (f.baustein) return kopf + " " + T`Die App kann ${f.baustein.label} in ihren Datenordner laden (ca. ${fmtNum(f.baustein.mb)} MB), ohne Administratorrechte.`;
  if (f.pakete) return kopf + " " + T`Vermutlich fehlen nur die Pakete des Projekts, „${f.befehl}“ holt sie.`;
  if (f.selbst) return kopf + " " + T`So installierst du es: ${f.selbst}. Starte AI Code Assistant danach neu.`;
  return kopf;
}

function fehltAuftrag(f) {
  return T`Führe „${f.befehl}“ aus und danach die Tests des Projekts. Behebe Fehler aus deiner Änderung.`;
}

function fehltKnopf(f, text) {
  const name = f.baustein.label, b = el("button", "btn small", T`${ic("download")} ${esc(name)} einrichten und testen`);
  const zeige = (s) => { text.textContent = s; };
  const schluss = (s) => { zeige(s); b.disabled = false; };
  const testen = () => {
    b.disabled = false;
    const los = f.name === "bun" ? T("Führe die Tests des Projekts aus. Fehlen dafür Pakete, hole sie vorher mit „bun install“. Behebe Fehler aus deiner Änderung.")
      : T("Führe die Tests des Projekts aus und behebe Fehler aus deiner Änderung.");
    zeige(T`${name} ist eingerichtet.`);
    b.innerHTML = `${ic("check")} ${T("Tests ausführen")}`;
    b.onclick = () => { if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist.")); sendText(los); };
    // Hat der Nutzer inzwischen etwas anderes gestartet oder geöffnet, wartet der Test auf seinen Klick
    if (!busy && b.isConnected) sendText(los);
  };
  const warte = async () => {
    let j;
    try { j = await api("/api/tools/job"); } catch (e) { return schluss(e.message); }
    if (j.running) {
      zeige(`${j.step || T("Startet …")} · ${Math.round((j.pct || 0) * 100)} %`);
      return setTimeout(warte, 800);
    }
    const r = (j.results || []).find((x) => x.id === f.baustein.id);
    if (r && r.ok) return testen();
    schluss(T`${name} ließ sich nicht einrichten: ${r ? r.text : T("unbekannter Fehler")}`);
  };
  b.onclick = async () => {
    if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
    b.disabled = true;
    try {
      const d = await api("/api/tools/install", { ids: [f.baustein.id], nur_fehlende: true });
      if (d.da) return testen();
    } catch (e) { return schluss(e.message); }
    warte();
  };
  return b;
}

function resultCard(r) {
  // Ergebnis eines Auftrags in einem Satz: was ist passiert, ist es geprüft, was kann ich jetzt tun?
  if (r.mode === "chat" || (!r.changed && !r.check)) return null;
  const what = CHECK_TEXT[r.check] || null;
  let kind, title, sub;
  if (r.check === "manual") {
    kind = "info"; title = T("Bitte selbst ausprobieren");
    sub = T("Das Programm öffnet ein Fenster oder wartet auf Eingaben – das kann AI Code Assistant nicht automatisch prüfen. Starte es und sag Bescheid, wenn etwas nicht passt.");
  } else if (r.check === "static") {
    // ABAP, SQLScript, T-SQL …: lassen sich hier nicht ausführen – ehrlich sagen, was noch zu tun ist
    const langs = r.langs || [];
    const steps = [];
    if (langs.includes("abap")) steps.push(T("ABAP im SAP-System: Syntaxprüfung (Strg+F2), aktivieren (Strg+F3), ABAP-Unit-Tests ausführen (Strg+Umschalt+F10)"));
    if (langs.includes("hana")) steps.push(T("SQLScript in HANA: Objekt anlegen bzw. aktivieren und mit Testdaten aufrufen"));
    const other = langs.filter(l => l !== "abap" && l !== "hana");
    if (other.length) steps.push(T("SQL in deiner Datenbank ausführen – am besten zuerst in einer Testumgebung"));
    kind = r.ok === false ? "bad" : "info";
    title = r.ok === false ? T("Statische Prüfung meldet noch Fehler") : T("Statisch geprüft, nicht ausgeführt");
    sub = (r.ok === false ? T("Die Offline-Prüfung findet noch Fehler. ") :
      r.ok ? T("Die Offline-Prüfung findet keine Fehler. ") : T("Für diese Sprache ist hier keine Prüfung installiert. "))
      + T("Ausführen lässt sich der Code hier nicht. Bitte noch: ") + steps.join("; ") + ".";
  } else if (what && r.ok) {
    kind = "ok"; title = T("Fertig und geprüft");
    sub = what.ok + (r.check === "build" ? T(" – Tests gibt es keine, das Verhalten ist also nicht geprüft.")
      : r.local === "abap" ? T(" – mit ABAP-Unit, lokal nachgebildet (ohne SAP-System). Im SAP-System noch aktivieren und dort die Tests laufen lassen.")
      : ".");
    if (r.check === "build") kind = "info";
  } else if (what) {
    kind = "bad"; title = T("Noch nicht fertig"); sub = what.bad + T(". AI Code Assistant kann weiter nachbessern.");
  } else {
    kind = "info"; title = T("Geändert, aber nicht geprüft");
    sub = r.limit ? T("Der Auftrag endete am Schrittlimit, bevor AI Code Assistant prüfen konnte. Mit „Weiter“ macht das Modell fertig.")
      : r.fehlt ? fehltText(r.fehlt)
      : r.has_tests ? T("Das Projekt hat Tests, sie liefen nach der letzten Änderung aber nicht.")
      : T("Für dieses Projekt gibt es keine automatische Prüfung. Sieh dir die Änderungen an oder lass einen Test schreiben.");
  }
  const c = el("div", `result-card ${kind}`);
  const lintLine = r.lint ? `<span class="rc-lint" title="${esc(r.lint.tools.join(", "))}">${r.lint.ok ? "✓" : "⚠"} Linter: ${r.lint.ok
    ? T("keine neuen Probleme") : T`${r.lint.count} Problem${r.lint.count === 1 ? "" : "e"} noch offen`}</span>` : "";
  c.innerHTML = `<span class="rc-icon">${ic(kind === "ok" ? "check" : kind === "bad" ? "alert" : "info")}</span>
    <div class="rc-text"><b>${title}</b> <span>${esc(sub)}</span> ${lintLine}</div><div class="rc-actions"></div>`;
  const acts = c.querySelector(".rc-actions");
  const add = (label, icon, text, primary) => {
    const b = el("button", "btn small" + (primary ? " primary" : ""), `${ic(icon)} ${T(label)}`);
    b.onclick = () => { if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist.")); sendText(T(text)); };
    acts.appendChild(b);
  };
  if (kind === "bad") add("Weiter verbessern", "retry", "weiter", true);
  else if (r.check === "static" && (r.langs || []).includes("abap"))
    add("ABAP-Unit-Test schreiben lassen", "check", "Schreibe ABAP-Unit-Tests (lokale Testklasse FOR TESTING) für deine Änderung. Bei einer globalen Klasse zcl_x gehören sie in die Datei zcl_x.clas.testclasses.abap.");
  else if (!what && r.limit) add("Weiter", "retry", "weiter", true);
  else if (!what && r.fehlt && r.fehlt.baustein) acts.appendChild(fehltKnopf(r.fehlt, c.querySelector(".rc-text span")));
  else if (!what && r.fehlt && r.fehlt.befehl) add(r.fehlt.pakete ? "Pakete holen und testen" : "Installieren und testen", "download", fehltAuftrag(r.fehlt));
  else if (!what && r.has_tests) add("Tests ausführen", "check", "Führe die Tests des Projekts aus und behebe Fehler aus deiner Änderung.");
  else if (!what || r.check === "build") add("Test schreiben lassen", "check", "Schreibe einen kurzen Test für deine Änderung und führe ihn aus.");
  if (r.beweis_angebot && r.turn) {
    // Der Testbefehl ist nicht dauerhaft erlaubt: noch einmal ausführen nur auf Wunsch
    const b = el("button", "btn small rc-beweis", `${ic("search")} ${T("Aussagekraft der Tests prüfen")}`);
    b.title = T("Führt die Tests noch einmal in einer Kopie aus: mit dem alten Code und mit absichtlich eingebauten Fehlern");
    b.onclick = async () => {
      if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
      b.disabled = true;
      try { await api("/api/beweis", { turn: r.turn }); } catch (e) { b.disabled = false; toast(e.message, 6000); }
    };
    acts.appendChild(b);
  }
  if (r.keep_offer && r.turn) {
    // T2: grüner Selbsttest bleibt als Prüfung im Projekt, statt gelöscht zu werden
    const b = el("button", "btn small", T`${ic("check")} Als bleibende Prüfung übernehmen`);
    b.title = T("Die Prüfungen des Selbsttests kommen als eigene Datei in dein Projekt und laufen künftig als Test mit");
    b.onclick = async () => {
      if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
      b.disabled = true;
      try {
        const res = await api("/api/pruefungen/keep", { turn: r.turn });
        b.innerHTML = T`${ic("check")} Übernommen`;
        refresh();
        toast(T`Übernommen in ${res.files.join(", ")}. Diese Prüfungen laufen ab jetzt als Test mit.`, 6000);
      } catch (e) { b.disabled = false; toast(e.message, 6000); }
    };
    acts.appendChild(b);
  }
  if (!r.keep_offer && (r.check === "static" || r.check === "build" || r.check === "none" || !r.check)
      && r.mode !== "chat" && (S || {}).project && !S.project.test_command) {
    // T1: Projekt ohne Tests – bleibende Prüfungen nur auf Wunsch anlegen
    const b = el("button", "btn small", T`${ic("plus")} Bleibende Prüfungen anlegen`);
    b.title = T("Legt eine Prüfdatei in deinem Projekt an und lässt das Modell Prüfungen für das wichtigste Verhalten schreiben");
    b.onclick = async () => { b.disabled = true; if (!(await makePermanentChecks())) b.disabled = false; };
    acts.appendChild(b);
  }
  if (r.pruefaufgabe && r.turn) {
    // V3: gelösten Auftrag als eigene Prüfaufgabe für den Modellvergleich aufheben
    const b = el("button", "btn small ghost", T`${ic("plus")} Als Prüfaufgabe speichern`);
    b.title = T("Startstand, Auftrag und Prüfung werden im Modellvergleich unter „Eigene Aufgaben“ gespeichert (bleibt auf diesem PC)");
    b.onclick = async () => {
      if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
      b.disabled = true;
      try {
        await api("/api/pruefaufgabe", { turn: r.turn });
        b.innerHTML = T`${ic("check")} Gespeichert`;
        refresh();                       // Anzahl „Eigene Aufgaben“ im Modellvergleich aktualisieren
        toast(T("Gespeichert. Du findest die Aufgabe im Modellvergleich unter „Eigene Aufgaben“."), 5000);
      } catch (e) { b.disabled = false; toast(e.message, 5000); }
    };
    acts.appendChild(b);
  }
  return c;
}

// Änderungen zurückgenommen: Die Prüfung galt dem Stand davor. „alt = false“: wiederhergestellt, sie gilt wieder.
function ergebnisAlt(turn, alt = true) {
  const t = turns.get(turn);
  if (!t) return;
  if (t.beweis) t.beweis.hidden = alt;
  if (!t.rc) return;
  t.rcNeu?.remove();
  t.rcNeu = null;
  t.rc.hidden = alt;
  if (!alt) return;
  const c = document.getElementById("changes-" + turn), ganz = !c || c.classList.contains("undone");
  t.rcNeu = el("div", "result-card info", `<span class="rc-icon">${ic("undo")}</span><div class="rc-text"><b>${ganz ? T("Änderungen zurückgenommen") : T("Zum Teil zurückgenommen")}</b>
    <span>${ganz ? T("Das Prüfergebnis galt für den Stand davor.") : T("Das Prüfergebnis galt für den Stand davor. Lass die Tests noch einmal laufen, wenn du sicher sein willst.")}</span></div>`);
  t.rc.after(t.rcNeu);
}
// Offene Abschnitte neu aufbauen: mit oder ohne „Annehmen“ und „Ablehnen“
const diffsNeu = (c) => c._files.forEach((f, i) => {
  if (c.querySelector(`.file-row[data-i="${i}"]`).getAttribute("aria-expanded") === "true") { c._show(i); c._show(i); }
});

async function makePermanentChecks() {
  // T1: Prüfdatei anlegen, dann das Modell die Prüfungen schreiben lassen
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  try {
    const res = await api("/api/pruefungen/create", {});
    toast(T`Angelegt: ${res.files.join(", ")}`, 5000);
    sendText(res.task);
    return true;
  } catch (e) { toast(e.message, 6000); return false; }
}

// ---------------------------------------------------------------- Rückfragen als Auswahl
function questionCard(c, ev) {
  const qs = ev.questions || [];
  const picked = qs.map(() => new Set());
  const own = qs.map(() => "");
  const instant = qs.length === 1 && !qs[0].multi;
  c.classList.add("question");
  c.innerHTML = T`<div class="card-title">${ic("info")} ${qs.length > 1 ? T("AI Code Assistant hat ein paar Fragen") : T("AI Code Assistant fragt nach")}</div>
    ${qs.map((q, qi) => T`<div class="q-block" data-q="${qi}">
      <div class="q-text">${klar(q.question)}${q.multi ? T(' <span class="q-hint">(mehrere möglich)</span>') : ""}</div>
      <div class="q-opts" role="${q.multi ? "group" : "radiogroup"}" aria-label="${esc(q.question)}">
        ${q.options.map((o, oi) => `<button type="button" class="q-opt" data-o="${oi}" role="${q.multi ? "checkbox" : "radio"}" aria-checked="false">
          <span class="q-mark"></span><span class="q-label">${klar(o.label)}${oi === 0 && q.options.length > 1 ? T(' <span class="q-rec">empfohlen</span>') : ""}</span>
          ${o.description ? `<span class="q-desc">${klar(o.description)}</span>` : ""}</button>`).join("")}
      </div>
      <input class="q-own" type="text" placeholder="${q.options.length ? T("Oder eigene Antwort …") : T("Deine Antwort …")}" aria-label="Eigene Antwort">
    </div>`).join("")}
    <div class="card-actions">${instant ? "" : T('<button class="btn primary" data-q-send disabled>Antworten</button>')}
      <button class="btn ghost" data-q-skip title="Das Modell entscheidet selbst und sagt, was es angenommen hat">Überspringen</button></div>`;
  const answer = (a) => api("/api/permission", { id: ev.id, answer: a }).catch((e) => toast(e.message));
  const collect = () => qs.map((q, qi) => {
    const sel = [...picked[qi]].map((oi) => q.options[oi].label);
    if (own[qi].trim()) sel.push(own[qi].trim());
    return q.multi ? sel : (own[qi].trim() || sel[0] || "");
  });
  const ready = () => collect().every((a) => (Array.isArray(a) ? a.length : a));
  const sendBtn = c.querySelector("[data-q-send]");
  const update = () => {
    c.querySelectorAll(".q-block").forEach((b) => {
      const qi = +b.dataset.q;
      b.querySelectorAll(".q-opt").forEach((o) => {
        const on = picked[qi].has(+o.dataset.o);
        o.classList.toggle("on", on); o.setAttribute("aria-checked", on ? "true" : "false");
      });
    });
    if (sendBtn) sendBtn.disabled = !ready();
  };
  c.querySelectorAll(".q-block").forEach((b) => {
    const qi = +b.dataset.q, q = qs[qi];
    b.querySelectorAll(".q-opt").forEach((o) => (o.onclick = () => {
      const oi = +o.dataset.o;
      if (q.multi) { picked[qi].has(oi) ? picked[qi].delete(oi) : picked[qi].add(oi); }
      else { picked[qi] = new Set([oi]); own[qi] = ""; b.querySelector(".q-own").value = ""; }
      update();
      if (instant) answer(JSON.stringify(collect()));
    }));
    const inp = b.querySelector(".q-own");
    inp.oninput = () => { own[qi] = inp.value; if (!q.multi && inp.value.trim()) picked[qi].clear(); update(); };
    inp.onkeydown = (e) => {
      if (e.key !== "Enter" || !inp.value.trim()) return;
      e.preventDefault();
      if (instant || ready()) answer(JSON.stringify(collect()));
    };
  });
  if (sendBtn) sendBtn.onclick = () => answer(JSON.stringify(collect()));
  c.querySelector("[data-q-skip]").onclick = () => answer("skip");
  cardKeys(c, () => answer("skip"));
  kartenFokus(c, () => c.querySelector(".q-opt") || c.querySelector(".q-own"));
}

function planCard(c, ev) {
  const steps = ev.steps || [];
  c.classList.add("question", "plan");
  const listHtml = (st) => `<ol class="plan-steps">${st.map((s) => `<li>${klar(s)}</li>`).join("")}</ol>`;
  c.innerHTML = T`<div class="card-title">${ic("check")} Vorschlag: so geht AI Code Assistant vor</div>
    <div class="plan-body">${listHtml(steps)}</div>
    <div class="explain">Passt das? Du kannst den Plan auch ändern – das Modell arbeitet ihn danach Schritt für Schritt ab.</div>
    <div class="card-actions"><button class="btn primary" data-p="los">Los</button>
      <button class="btn" data-p="edit">Ändern</button>
      <button class="btn ghost" data-p="ohne" title="Ohne Plan direkt loslegen">Ohne Plan</button></div>`;
  c.dataset.steps = JSON.stringify(steps);
  const answer = (a) => api("/api/permission", { id: ev.id, answer: a }).catch((e) => toast(e.message));
  c.querySelector('[data-p="los"]').onclick = () => answer("los");
  c.querySelector('[data-p="ohne"]').onclick = () => answer(T("ohne"));
  c.querySelector('[data-p="edit"]').onclick = () => {
    const body = c.querySelector(".plan-body");
    body.innerHTML = T`<textarea class="plan-edit" rows="${Math.min(12, steps.length + 2)}" aria-label="Plan bearbeiten">${esc(steps.map((s, i) => `${i + 1}. ${s}`).join("\n"))}</textarea>
      <div class="set-help">Eine Zeile pro Schritt, jeweils mit Nummer („1. …“).</div>`;
    const ta = body.querySelector("textarea");
    ta.focus();
    const acts = c.querySelector(".card-actions");
    acts.innerHTML = T`<button class="btn primary" data-p="go">Mit diesem Plan los</button>
      <button class="btn ghost" data-p="ohne">Ohne Plan</button>`;
    acts.querySelector('[data-p="go"]').onclick = () => {
      // Zeilen ohne Nummer bekommen eine – so kommt auch ein frei getippter Plan an
      const lines = ta.value.split("\n").map((l) => l.trim()).filter(Boolean)
        .map((l, i) => (/^\d{1,2}[.)]/.test(l) ? l : `${i + 1}. ${l}`));
      c.dataset.steps = JSON.stringify(lines.map((l) => l.replace(/^\d{1,2}[.)]\s*/, "")));
      answer("los\n" + lines.join("\n"));
    };
    acts.querySelector('[data-p="ohne"]').onclick = () => answer(T("ohne"));
  };
  kartenFokus(c, () => c.querySelector('[data-p="los"]'));
}

function planDone(c, ans) {
  const steps = JSON.parse(c.dataset.steps || "[]");
  const ok = typeof ans === "string" && ans.startsWith("los");
  c.classList.add("done");
  c.querySelectorAll(".card-actions, .explain").forEach((x) => x.remove());
  const body = c.querySelector(".plan-body");
  if (!ok) {
    body.remove();
    c.querySelector(".card-title").innerHTML = T`${ic("info")} Ohne Plan – das Modell legt direkt los.`;
    return;
  }
  body.innerHTML = T`<details class="plan-done"><summary>Plan angenommen · ${steps.length} Schritte</summary>
    <ol class="plan-steps">${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></details>`;
  c.querySelector(".card-title")?.remove();
}

function planProgress(c, done, current) {
  const steps = JSON.parse(c.dataset.steps || "[]");
  const box = c.querySelector(".plan-done");
  if (!box || !steps.length) return;
  const set = new Set(done);
  box.querySelectorAll(".plan-steps li").forEach((li, i) => {
    li.classList.toggle("ok", set.has(i));
    li.classList.toggle("cur", i === current);
  });
  const n = set.size;
  box.querySelector("summary").textContent = n >= steps.length
    ? T`Plan erledigt · ${steps.length} von ${steps.length} Schritten`
    : T`Plan · ${n} von ${steps.length} Schritten erledigt${current != null ? T` · jetzt: Schritt ${current + 1}` : ""}`;
}

function questionDone(c, ans) {
  let list = null;
  try { list = JSON.parse(ans); } catch { /* skip / nein */ }
  const qs = [...c.querySelectorAll(".q-text")].map((q) => q.firstChild.textContent);
  const txt = Array.isArray(list)
    ? list.map((a, i) => `${qs.length > 1 ? esc(qs[i] || "") + " → " : ""}<b>${esc(Array.isArray(a) ? a.join(", ") : a)}</b>`).join("<br>")
    : T("Übersprungen – das Modell entscheidet selbst.");
  c.querySelectorAll(".q-opts, .q-own, .card-actions").forEach((x) => x.remove());
  // Bei mehreren Fragen nennt die Antwortzeile die Frage schon
  if (qs.length > 1 && Array.isArray(list)) c.querySelectorAll(".q-text").forEach((x) => x.remove());
  c.appendChild(el("div", "q-answer", `${ic("check")}<span>${Array.isArray(list) ? T("Deine Antwort: ") : ""}${txt}</span>`));
  c.classList.add("done");
}

// ---------------------------------------------------------------- Projektregeln
function ruleSuggestCard(rules) {
  const c = el("div", "rule-sug");
  c.innerHTML = T`<div class="rs-head">${ic("info")} <span>Als <b>Projektregel</b> merken? Dann gilt das bei jedem Auftrag in diesem Projekt.</span></div>
    ${rules.map((r, i) => T`<div class="rs-row" data-i="${i}"><span class="rs-text">„${esc(r)}“</span>
      <button class="btn small" data-act="keep">Merken</button><button class="btn small ghost" data-act="no">Nein danke</button></div>`).join("")}`;
  c.querySelectorAll(".rs-row").forEach((row) => {
    const r = rules[+row.dataset.i];
    row.querySelector('[data-act="keep"]').onclick = async () => {
      try {
        await api("/api/project/rules/add", { rules: [r] });
        row.innerHTML = T`<span class="rs-text">${ic("check")} Gemerkt: „${esc(r)}“</span><button class="btn small ghost" data-rules>Regeln ansehen</button>`;
        row.querySelector("[data-rules]").onclick = openRules;
        refresh();
      } catch (e) { toast(e.message); }
    };
    row.querySelector('[data-act="no"]').onclick = () => {
      api("/api/project/rules/dismiss", { rules: [r] }).catch(() => {});
      row.remove();
      if (!c.querySelector(".rs-row")) c.remove();
    };
  });
  return c;
}

async function openProjekttexte(data) {
  // Regeln und Befehle aus dem Projektordner: ansehen und genau diesen Inhalt freigeben
  let r = data && data.texte ? data : null;
  try { r = r || await api("/api/projekttexte", {}); } catch (e) { return toast(e.message); }
  openModal(T`<h2>Texte aus diesem Projekt</h2>
    <div class="set-help" style="margin-bottom:8px">Projektregeln und eigene Befehle liegen im Projektordner und können auch aus einem fremden Projekt stammen. Als deine Worte gelten sie erst nach deiner Freigabe. Was du in der App selbst schreibst, ist sofort freigegeben. Ändert sich eine Datei, wird eine neue Freigabe nötig.</div>
    ${r.texte.map((t, i) => T`<div class="mcp-card"><div class="mcp-head"><b>${esc(t.name)}</b>
      <span class="mcp-state">${t.frei ? T`<span class="ok">freigegeben</span>` : `<span class="warn">${t.geaendert ? T("geändert – neue Freigabe nötig") : T("wartet auf Freigabe")}</span>`}</span></div>
      <div class="mcp-cmd"><code>${esc(t.id)}</code>${!t.frei && t.ersetzt ? T` · bis zur Freigabe läuft der ${esc(t.ersetzt)}` : ""}</div>
      <details${t.frei ? "" : " open"}><summary>Inhalt</summary>${skillText(t.text, [])}</details>
      <div class="card-actions">${t.frei ? T`<button class="btn small" data-pt="untrust" data-i="${i}">Freigabe zurücknehmen</button>` : T`<button class="btn small primary" data-pt="trust" data-i="${i}">Freigeben</button>`}</div></div>`).join("")
      || T`<div class="set-help">Dieses Projekt hat keine eigenen Regeln oder Befehle.</div>`}
    <div class="card-actions modal-foot"><button class="btn ghost" id="ptClose">Schließen</button></div>`);
  $("modalCard").classList.add("wide");
  $("ptClose").onclick = closeModal;
  $("modalCard").querySelectorAll("[data-pt]").forEach((b) => {
    b.onclick = async () => {
      const t = r.texte[+b.dataset.i];
      try { const n = await api("/api/projekttexte/" + b.dataset.pt, { id: t.id, digest: t.digest }); sug.cmds = null; openProjekttexte(n); refresh(); }
      catch (e) { toast(e.message); openProjekttexte(); }
    };
  });
}

// Skills und Helfer-Rollen aus dem Projekt gleich aus dem Chat ansehen und freigeben. Der Knopf zum Freigeben kommt
// erst mit dem Inhalt: Freigegeben wird genau das, was hier zu sehen war.
async function openFreigaben(art, fertig = false) {
  const skill = art === "skills";
  let liste;
  try { liste = (await api("/api/" + art, {}))[art].filter((s) => s.an && !s.frei); } catch (e) { return toast(e.message); }
  if (!liste.length) {
    closeModal();
    return toast(fertig ? T("Freigegeben. Gilt ab deinem nächsten Auftrag.") : T("Hier wartet nichts mehr auf deine Freigabe."));
  }
  openModal(T`<h2>${skill ? T("Skills aus diesem Projekt") : T("Helfer-Rollen aus diesem Projekt")}</h2>
    <div class="set-help" style="margin-bottom:8px">Sie stammen aus dem Projektordner <b>${esc(S.project ? S.project.name : "")}</b>. Das Modell befolgt diese Texte – nur freigeben, wenn du ihnen vertraust. Die Freigabe gilt ab deinem nächsten Auftrag. Ändert sich etwas daran, fragt AI Code Assistant wieder.</div>
    ${liste.map((s) => `<div class="mcp-card"><div class="mcp-head"><b>${klar(s.name)}</b>
      <span class="mcp-state"><span class="warn">${s.geaendert ? T("geändert – neue Freigabe nötig") : T("wartet auf Freigabe")}</span></span></div>
      <div class="set-help">${klar(s.beschreibung) || T("Keine Beschreibung")}</div>
      <div class="mcp-cmd"><code>${klar(s.id)}</code></div>
      <details><summary>${T("Inhalt")}</summary><div data-fg-view></div></details></div>`).join("")}
    <div class="card-actions modal-foot"><button class="btn ghost" id="fgClose">Schließen</button></div>`);
  $("modalCard").classList.add("wide");
  $("fgClose").onclick = closeModal;
  $("modalCard").querySelectorAll(".mcp-card").forEach((c, i) => {
    const { id } = liste[i], d = c.querySelector("details"), view = c.querySelector("[data-fg-view]");
    d.ontoggle = async () => {
      if (!d.open || view.innerHTML) return;
      view.innerHTML = T`<div class="set-help">Wird geladen …</div>`;
      try {
        const r = await api(`/api/${art}/show`, { id });
        view.innerHTML = skillText(r.text, r.dateien || [])
          + (r.angaben && r.angaben.length ? T`<div class="set-help">Hier ohne Wirkung: ${r.angaben.map((a) => `<code>${esc(a)}</code>`).join(", ")}. Der Helfer benutzt das geladene Modell und liest nur.</div>` : "")
          + T`<div class="card-actions"><button class="btn small primary">Freigeben</button></div>`;
        view.querySelector("button").onclick = async (e) => {
          e.target.disabled = true;
          try { await api(`/api/${art}/trust`, { id, digest: r.digest }); sug.cmds = null; openFreigaben(art, true); }
          catch (x) { toast(x.message); openFreigaben(art); }       // inzwischen geändert: neu zeigen
        };
      } catch (e) { view.innerHTML = ""; d.open = false; toast(e.message); }
    };
    if (!i) d.open = true;
  });
}

async function openRules() {
  let r;
  try { r = await api("/api/project/rules", {}); } catch (e) { return toast(e.message); }
  openModal(T`<h2>Projektregeln</h2>
    <div class="set-help" style="margin-bottom:8px">Gelten bei jedem Auftrag in <b>${esc(S.project ? S.project.name : "")}</b>. Kurz halten, eine Regel pro Zeile mit „- “ davor – z. B. Befehle, Namenskonventionen oder Verbote. Gespeichert in <code>${esc(r.path)}</code> im Projekt (kann mit ins Git).</div>
    ${r.wartet ? T`<div class="set-help" style="margin-bottom:8px"><span class="warn">Wartet auf deine Freigabe.</span> Diese Regeln stehen im Projektordner, du hast sie hier aber noch nicht bestätigt. Bis dahin liest das Modell sie nur als Hinweise ohne Vorrang. Lies sie durch; mit „Speichern und freigeben“ gelten sie als deine.</div>` : ""}
    <textarea id="rulesText" class="rules-edit" rows="14" spellcheck="false" aria-label="Projektregeln">${esc(r.text)}</textarea>
    <div class="modal-actions"><button class="btn" id="rulesCancel">Abbrechen</button><button class="btn primary" id="rulesSave">${r.wartet ? T("Speichern und freigeben") : T("Speichern")}</button></div>`);
  $("modalCard").classList.add("wide");
  const ta = $("rulesText");
  ta.focus();
  $("rulesCancel").onclick = closeModal;
  $("rulesSave").onclick = async () => {
    try { await api("/api/project/rules/save", { text: ta.value }); closeModal(); toast(T("Projektregeln gespeichert – gelten ab dem nächsten Auftrag.")); refresh(); }
    catch (e) { toast(e.message); }
  };
}

async function openTestbefehl() {
  let r;
  try { r = await api("/api/project/testbefehl", {}); } catch (e) { return toast(e.message); }
  openModal(T`<h2>Testbefehl</h2>
    <div class="set-help" style="margin-bottom:8px">Mit diesem Befehl prüft AI Code Assistant <b>${esc(S.project ? S.project.name : "")}</b> nach jeder Änderung. Er startet im Projektordner, mehrere verbindest du mit <code>&amp;&amp;</code>. Er wird auf diesem PC gespeichert, nicht im Projekt.</div>
    <input id="testCmd" type="text" class="rules-edit" spellcheck="false" autocomplete="off" aria-label="Testbefehl" value="${esc(r.eigen)}" placeholder="${esc(r.erkannt)}">
    <div class="set-help" style="margin-top:8px">${r.erkannt ? T`Leer lassen: Dann gilt der erkannte Befehl <code>${esc(r.erkannt)}</code>.` : T("Leer lassen: Dann sucht AI Code Assistant selbst. Bisher ist kein Test erkannt.")}</div>
    <div class="modal-actions"><button class="btn" id="testCancel">Abbrechen</button><button class="btn primary" id="testSave">Speichern</button></div>`);
  const feld = $("testCmd");
  feld.focus();
  $("testCancel").onclick = closeModal;
  const speichern = async () => {
    try { await api("/api/project/testbefehl/save", { befehl: feld.value }); closeModal(); toast(feld.value.trim() ? T("Testbefehl gespeichert – gilt ab dem nächsten Auftrag.") : T("AI Code Assistant erkennt den Testbefehl wieder selbst.")); refresh(); }
    catch (e) { toast(e.message); }
  };
  $("testSave").onclick = speichern;
  feld.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); speichern(); } };
}

async function openHooks() {
  // C5/I5: eigene Befehle nach jeder Änderung, vor einem Befehl und bei Auftragsende
  let r;
  try { r = await api("/api/project/hooks", {}); } catch (e) { return toast(e.message); }
  const part = (id, title, help, d) => T`<div class="set-label" style="margin-top:12px">${title}</div>
    <div class="set-help" style="margin-bottom:6px">${help} Gespeichert in <code>${esc(d.path)}</code>.</div>
    <textarea id="${id}" class="rules-edit" rows="7" spellcheck="false" aria-label="${title}">${esc(d.text)}</textarea>`;
  openModal(T`<h2>Automatische Befehle</h2>
    ${part("hooksText", T("Nach jeder Änderung"), T("Zum Beispiel ein Formatierer oder Linter. Eine Zeile pro Befehl: <code>Dateimuster: Befehl</code>, <code>{datei}</code> ist die geänderte Datei. Meldet der Befehl einen Fehler, behebt ihn das Modell."), r)}
    ${part("hooksVor", T("Vor einem Befehl"), T("Prüft, was das Modell ausführen will: <code>Muster: Prüfbefehl</code>, z. B. <code>git push*: python pruefe.py</code>. Endet die Prüfung nicht mit 0, läuft der Befehl nicht und das Modell bekommt die Ausgabe als Begründung."), r.vor)}
    ${part("hooksEnde", T("Bei Auftragsende"), T("<code>geändert: Befehl</code> läuft nur, wenn Dateien geändert wurden, <code>immer: Befehl</code> nach jedem Auftrag. Nicht nach „Stopp“."), r.ende)}
    <div class="modal-actions modal-foot"><button class="btn" id="hooksCancel">Abbrechen</button><button class="btn primary" id="hooksSave">Speichern</button></div>`);
  $("modalCard").classList.add("wide");
  $("hooksText").focus();
  $("hooksCancel").onclick = closeModal;
  $("hooksSave").onclick = async () => {
    try {
      const s = await api("/api/project/hooks/save", { text: $("hooksText").value, vor: $("hooksVor").value, ende: $("hooksEnde").value });
      closeModal();
      toast(s.count ? T`${s.count} Befehl${s.count === 1 ? "" : "e"} gespeichert – gelten ab dem nächsten Auftrag.` : T("Gespeichert – keine aktiven Befehle."));
      refresh();
    } catch (e) { toast(e.message); }
  };
}

function cardKeys(c, onEsc) {
  // U1: Karten mit der Tastatur – Pfeiltasten wandern zwischen den Knöpfen, Esc schließt bzw. überspringt
  c.addEventListener("keydown", (e) => {
    if (e.target.matches("input, textarea")) { if (e.key === "Escape" && onEsc) { e.preventDefault(); onEsc(); } return; }
    const bs = [...c.querySelectorAll("button:not([disabled])")];
    const i = bs.indexOf(document.activeElement);
    if (["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(e.key) && i >= 0) {
      e.preventDefault();
      const d = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1;
      bs[(i + d + bs.length) % bs.length].focus();
    } else if (e.key === "Escape" && onEsc) { e.preventDefault(); onEsc(); }
  });
}

// Neue Karte: ihr Knopf bekommt den Fokus nur, wenn gerade niemand schreibt. Wer dann doch lostippt, landet im
// Eingabefeld, statt mit dem nächsten Leerzeichen den Knopf auszulösen.
let getippt = 0;
$("input").addEventListener("keydown", () => { getippt = Date.now(); });
function kartenFokus(c, finden) {
  c.addEventListener("keydown", (e) => {
    if (e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey && e.target.closest("button")) $("input").focus();
  });
  setTimeout(() => {
    const a = document.activeElement, frei = a === document.body || a === $("input") && !a.value.trim() && Date.now() - getippt > 1500;
    if (frei) finden()?.focus({ preventScroll: true });
  }, 50);
}

function choiceCard(ch) {
  const c = el("div", "choice-card");
  // Die Frage steht direkt darüber in der Antwort – hier nur die Knöpfe
  c.setAttribute("aria-label", ch.question);
  c.innerHTML = `<div class="ch-opts">${ch.options.map((o, i) =>
    `<button class="btn small${i === 0 ? " primary" : ""}" data-i="${i}">${esc(o)}</button>`).join("")}
    ${(ch.actions || []).map((a) => `<button class="btn small" data-act="${esc(a.act)}">${esc(a.label)}</button>`).join("")}
    <button class="btn small ghost" data-own>${esc(ch.own_label || T("Eigene Antwort …"))}</button></div>`;
  // K2: Aktionen ohne Nachricht ans Modell – anderes Modell wählen oder einfach hier aufhören
  c.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => {
    if (b.dataset.act === "model") { $("modelBtn").click(); toast(T("Modell wählen, dann „Mach weiter …“ klicken.")); return; }
    c.querySelectorAll("button").forEach((x) => (x.disabled = true));
    b.classList.add("chosen");
    toast(T("Angehalten – die bisherigen Änderungen bleiben, du kannst sie oben ansehen oder rückgängig machen."));
  }));
  c.querySelectorAll("[data-i]").forEach((b) => (b.onclick = async () => {
    if (await sendText(ch.options[+b.dataset.i])) { c.querySelectorAll("button").forEach((x) => (x.disabled = true)); b.classList.add("chosen"); }
  }));
  c.querySelector("[data-own]").onclick = () => { $("input").focus(); };
  cardKeys(c, () => $("input").focus());
  // Nur wenn gerade nichts getippt wird: erster Vorschlag hat den Fokus, Enter wählt ihn
  kartenFokus(c, () => c.querySelector("[data-i]"));
  return c;
}

function noticeEl(text) {
  // Fortschritt („führt zuerst die Tests aus …“) neutral, echte Warnungen in Warnfarbe
  const warn = /^(Achtung|Hinweis|Schrittlimit|Laut Aufgabenliste|Still open according)|wiederholt|kommt .* nicht weiter|abgebrochen|schlagen .*fehl/i.test(text);
  return el("div", "notice" + (warn ? " warn" : ""), `${ic(warn ? "alert" : "dot")}<span>${esc(text)}</span>`);
}

const isTestFile = (p) => /(^|\/)(tests?\/|test_[^/]*$|[^/]*_test\.\w+$|[^/]*\.(test|spec)\.\w+$)/i.test(p);

function friendlyError(e) {
  // „HTTP 500: {"error": "model requires more system memory …"}“: nur der Satz darin hilft weiter
  const m = /^HTTP (\d+): *(\{[^]*)$/.exec(e);
  let kern = e;
  if (m) {
    try { const j = JSON.parse(m[2]), x = j.error; kern = String((x && x.message) || x || m[2]); } catch (_) { kern = (/"error": *"((?:\\.|[^"\\])*)/.exec(m[2]) || [])[1] || m[2]; }
  }
  const rest = T` (Meldung des Modell-Servers: ${kern})`;
  if (/nicht erreichbar|Connection refused|URLError/i.test(e)) return T("Der Modell-Server antwortet nicht. Läuft Ollama noch? ") + e;
  if (/not found|nicht gefunden/i.test(kern) && /model/i.test(kern)) return T("Das Modell ist nicht installiert. Lade es unter „Modelle“ oder wähle oben ein anderes.") + rest;
  if (/more system memory|out of memory|not enough memory|insufficient memory|unable to allocate|cudaMalloc|ErrorOutOfDeviceMemory/i.test(kern))
    return T("Der Speicher reicht für dieses Modell nicht. Schließe andere Programme, stelle unter „Modelle“ ein kleineres Gedächtnis ein oder wähle ein kleineres Modell.") + rest;
  if (/runner (process )?(has )?(terminated|stopped|no longer running)|llama-server|unexpected EOF/i.test(kern))
    return T("Das Modell ist abgestürzt. Oft reicht der Speicher nicht. Versuche es noch einmal oder wähle ein kleineres Modell.") + rest;
  if (m && +m[1] >= 500) return T("Der Modell-Server hat einen Fehler gemeldet. Versuche es noch einmal. Hilft das nicht, starte Ollama neu.") + rest;
  return m ? T("Der Modell-Server hat die Anfrage abgelehnt.") + rest : e;
}

// ---------------------------------------------------------------- A3: Aufgaben-Warteschlange
// ---------- G1/G2: Zweig der Aufgabe – im neuen Chat weitermachen oder neu beginnen, nach dem Zusammenführen aufräumen
let taskMerged = null, taskCheck = { key: "", at: 0 }, taskKeep = "", taskRefresh = 0;
const chatEmpty = () => !$("messages").querySelector(".msg-user");
const taskKey = () => `${S.project.path}|${S.project.git.branch}`;
// „Zusammengeführt“ gilt nur für den Commit, zu dem GitHub gefragt wurde: Danach kann auf dem Zweig weitergearbeitet worden sein
const mergeKey = (g = S.project.git) => `${S.project.path}|${g.branch}|${(g.last || {}).hash || ""}`;
const mergedFrom = (g) => (g.merged ? { key: mergeKey(g), pr: g.merged } : null);
function mergedNow(m) {
  const offen = prNow();
  return m && m.key === mergeKey() && !(offen && offen.number !== m.pr.number) ? m.pr : null;
}
const onTaskBranch = () => !!(S && S.project && !S.project.free && S.project.git && /^ai\//.test(S.project.git.branch || ""));

function renderTaskRow() {
  const row = $("taskRow");
  if (!onTaskBranch() || busy) { row.hidden = true; return; }
  if (chatEmpty()) checkMerged();
  const g = S.project.git, key = taskKey(), base = g.default_branch || "main";
  const pr = mergedNow(taskMerged);
  if (!pr && (!chatEmpty() || taskKeep === key)) { row.hidden = true; return; }
  row.innerHTML = pr
    ? T`${ic("check")}<div>Pull-Request #${pr.number} ist zusammengeführt.<small>Aufräumen holt ${esc(base)} auf den neuesten Stand und löscht den Zweig ${esc(g.branch)} auf diesem PC.</small></div>
       <button type="button" class="btn primary small" data-task="cleanup">Aufräumen</button>`
    : T`${ic("branch")}<div>Du bist noch auf dem Zweig <b>${esc(g.branch)}</b>.<small>${g.changed ? T("Beim Neubeginn werden offene Änderungen dort als Commit gesichert, nur auf diesem PC.") : T("Beim Neubeginn bleibt sein Stand erhalten.")}</small></div>
       <button type="button" class="btn small" data-task="keep">Hier weitermachen</button>
       <button type="button" class="btn small" data-task="new">Neu von ${esc(base)}</button>`;
  prLinks.meldung(row, g.github);
  row.hidden = false;
  row.querySelectorAll("[data-task]").forEach((b) => (b.onclick = () => taskAction(b)));
}

async function taskAction(b) {
  const what = b.dataset.task;
  if (what === "keep") { taskKeep = taskKey(); renderTaskRow(); $("input").focus(); return; }
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  $("taskRow").querySelectorAll("button").forEach((x) => (x.disabled = true));
  try {
    if (what === "cleanup") await cleanupBranch();
    else {
      const r = (await api("/api/git/task_new", {})).result;
      toast(T`Du bist auf ${r.base}.` + (r.deleted ? "" : T` Der Zweig ${r.branch} bleibt erhalten${r.saved ? T`, ${r.saved} Datei${r.saved === 1 ? "" : "en"} gesichert` : ""}.`), 7000);
    }
  } catch (e) { toast(e.message, 9000); }
  await refresh();
  renderTaskRow();
}

async function cleanupBranch() {
  const r = (await api("/api/git/cleanup", {})).result;
  taskMerged = null; hubPr = null; hubMerged = null;
  toast(T`Aufgeräumt: Du bist auf ${r.base} mit dem neuesten Stand, der Zweig ${r.branch} ist gelöscht.`, 7000);
}

// Ist der Pull-Request inzwischen zusammengeführt? Höchstens alle 2 Minuten bei GitHub nachsehen
async function checkMerged() {
  if (!onTaskBranch() || busy || !(S.github || {}).connected) return;
  const key = mergeKey();
  if (taskCheck.key === key && Date.now() - taskCheck.at < 120000) return;
  taskCheck = { key, at: Date.now() };
  try {
    const r = await api("/api/git/fetch", {});
    taskMerged = mergedFrom(r.git);
    if (mergedNow(taskMerged)) gemergtMerken(taskMerged.pr.number);
    renderTaskRow();
  } catch (e) { /* offline: beim nächsten Mal */ }
}
window.addEventListener("focus", checkMerged);

// Was gemergt wird: für die Rückfrage des Modells (github_action) und den Knopf in der Kachel (beobachten.js)
const mergeHeikel = (m) => !!((m.rot || []).length || (m.offen || []).length || !m.bekannt || m.gesperrt || (m.aenderungen || []).length || m.workflows);
function mergeHtml(m) {
  const pruef = !m.bekannt ? T("Die Prüfungen ließen sich nicht abrufen.")
    : (m.rot || []).length ? T`Rote Prüfungen: ${m.rot.map(klar).join(", ")}`
    : (m.offen || []).length ? T`Noch nicht fertige Prüfungen: ${m.offen.map(klar).join(", ")}`
    : (m.gruen ? T`Alle ${m.gruen} Prüfungen sind grün.` : T("Für diesen Stand gibt es keine Prüfungen."))
      + (m.egal ? " " + T`${m.egal} weitere wurden übersprungen.` : "");
  const mehr = [m.gesperrt && T("GitHub sperrt diesen Pull-Request: Eine Pflichtprüfung oder ein Review fehlt. Mit Sonderrechten könnte er trotzdem durchgehen."),
    (m.aenderungen || []).length && T`Änderungen verlangt: ${m.aenderungen.map(klar).join(", ")}`,
    m.workflows && T("Der Beitrag kommt aus einem Fork und ändert Dateien unter .github. Damit kann der Autor bestimmen, was die Prüfungen tun.")].filter(Boolean);
  return T`<div class="explain">${m.autor ? T`Von <b>${klar(m.autor)}</b>${m.commits ? T`, ${m.commits} Commits` : ""}. ` : ""}Zweig <code>${m.fork ? klar(m.fork) + ":" : ""}${klar(m.head)}</code>${m.fork ? T(" (Fork)") : ""} → <code>${klar(m.base)}</code>, Stand <code>${klar(m.sha.slice(0, 7))}</code>, Art: ${klar(m.art)}. Das lässt sich nicht einfach zurücknehmen und kann eine Veröffentlichung auslösen.</div>
          <div class="explain${mergeHeikel(m) ? " warn" : ""}">${mergeHeikel(m) ? ic("alert") : ""} ${pruef}</div>${mehr.map((x) => `<div class="explain warn">${ic("alert")} ${x}</div>`).join("")}`;
}

// ---------- H3: Pull-Request beobachten – rote Prüfungen und neue Kommentare. Wie oft GitHub gefragt wird, entscheidet der Server
let prInfo = null, prBusy = false, prAt = 0, prPrep = false;
const prNow = () => (prInfo && S && S.project && !S.project.free && S.project.git && prInfo.key === taskKey() ? prInfo.pr : null);
const prCount = (n, one, many) => (n ? `${n} ${n === 1 ? one : many}` : "");
const prSum = (pr) => [prCount(pr.checks.length, T("rote Prüfung"), T("rote Prüfungen")),
  prCount(pr.new_comments, T("neuer Kommentar"), T("neue Kommentare"))].filter(Boolean).join(" · ");
const prOpen = (pr) => [...pr.checks, ...pr.comments].filter((i) => i.new && i.state !== "APPROVED");

async function prTick(force) {
  const g = S && S.project && !S.project.free && S.project.git;
  if (!g || !g.remote || !(S.github || {}).token_set) { if (prInfo) { prInfo = null; prDraw(); } return; }
  const key = taskKey();
  if (prBusy || document.hidden || (!force && prInfo && prInfo.key === key && Date.now() - prAt < 14000)) return;
  prBusy = true; prAt = Date.now();
  try {
    const r = await api("/api/pr", { force: !!force });
    prInfo = { key, pr: r.pr };
    if (force && r.offline) toast(T("GitHub ist gerade nicht erreichbar. Angezeigt wird der letzte bekannte Stand."));
  } catch (e) { /* still: beim nächsten Mal */ }
  prBusy = false;
  prDraw();
}

function prDraw() {
  zeigeHochladen();
  renderPrRow();
  if (taskMerged && !mergedNow(taskMerged)) renderTaskRow();       // inzwischen ist ein neuer Pull-Request offen
  renderEnv();
  const box = $("hubPr"), html = prHtml();
  if (box && box._html !== html) { box.innerHTML = html; bindPr(); }
}

// Leiste über dem Eingabefeld: nur, wenn etwas Neues ansteht
function renderPrRow() {
  const row = $("prRow"), pr = prNow(), items = pr && !busy ? prOpen(pr) : [];
  const fresh = pr ? [...pr.checks, ...pr.comments].filter((i) => i.new) : [];
  row.hidden = busy || !fresh.length;
  if (row.hidden) return;
  const red = fresh.filter((i) => i.kind === "check"), sum = [prCount(red.length, T("rote Prüfung"), T("rote Prüfungen")),
    prCount(pr.new_comments, T("neuer Kommentar"), T("neue Kommentare"))].filter(Boolean).join(" · ");
  const html = T`${ic(red.length ? "alert" : "info")}<div>Pull-Request #${pr.number}: <b>${esc(sum)}</b><small>${esc(fresh.slice(0, 3).map(prName).join(", "))}${fresh.length > 3 ? " …" : ""}</small></div>
    <button type="button" class="btn small" data-pr="show">Ansehen</button>
    ${items.length ? T('<button type="button" class="btn primary small" data-pr="fix" title="Macht daraus einen Auftrag im Chat. Hochgeladen wird nichts.">Beheben</button>') : ""}
    <button type="button" class="q-x" data-pr="seen" title="Gesehen: nicht mehr anzeigen" aria-label="Als gesehen ablegen">×</button>`;
  if (row._html === html) return;
  row._html = html; row.innerHTML = html;
  prLinks.meldung(row.querySelector("div"), S.project.git.github);
  const on = (k, fn) => { const b = row.querySelector(`[data-pr="${k}"]`); if (b) b.onclick = () => fn(b); };
  on("show", () => openGithub());
  on("fix", (b) => prFix(prOpen(prNow()).map((i) => i.id), b));
  on("seen", () => prSeen(fresh.map((i) => i.id), true));
}

const prName = (i) => i.kind === "check" ? i.title : i.kind === "zeile" ? T`@${i.author} zu ${i.path}${i.line ? `:${i.line}` : ""}` : `@${i.author}`;

function prItemHtml(i) {
  const check = i.kind === "check";
  const note = check ? (i.new ? "" : T("schon beauftragt oder abgelegt"))
    : [{ review: "Review", zeile: i.outdated ? T("Zeile inzwischen geändert") : "", kommentar: "" }[i.kind],
       { CHANGES_REQUESTED: T("verlangt Änderungen"), APPROVED: T("stimmt zu") }[i.state], i.bot ? T("Programm") : i.outsider ? T("gehört nicht zum Projekt") : "", ghWhen(i.time)].filter(Boolean).join(" · ");
  return T`<div class="pr-item${check ? " bad" : ""}">${ic(check ? "x" : "info")}<div><b>${esc(prName(i))}</b>${note ? ` <small>${esc(note)}</small>` : ""}
      ${i.text ? `<div class="pr-text">${esc(i.text)}</div>` : ""}</div>
    <span class="pr-acts">${i.url ? `<a href="#" data-url="${esc(i.url)}">GitHub</a>` : ""}<button type="button" class="btn small" data-prfix="${esc(i.id)}">Beheben</button></span></div>`;
}

function prHtml() {
  const pr = prNow();
  if (!pr) return "";
  const fresh = pr.comments.filter((c) => c.new), old = pr.comments.filter((c) => !c.new), open = prOpen(pr);
  return T`<div class="pr-head"><b>Pull-Request #${pr.number}</b> <span class="muted">${esc(pr.title)}</span>
      <button type="button" class="btn ghost small" data-pr="again">Neu prüfen</button>${beoHubHtml(pr)}</div>
    ${pr.checks.length ? "" : T`<div class="gh-state ${pr.running || !pr.total ? "" : "ok"}">${ic(pr.running || !pr.total ? "info" : "check")} ${pr.running ? T("Prüfungen laufen noch") : pr.total ? T("Keine rote Prüfung") : T("Noch keine Prüfungen")} <span class="muted">(Stand ${esc(pr.sha)})</span></div>`}
    ${pr.checks.map(prItemHtml).join("")}
    ${fresh.map(prItemHtml).join("")}${pr.new_comments > fresh.length ? T`<div class="form-help">… und ${pr.new_comments - fresh.length} weitere auf GitHub</div>` : ""}
    ${open.length || fresh.length ? T`<div class="card-actions">${open.length > 1 ? T`<button type="button" class="btn primary small" data-pr="all">Alles beheben (${open.length})</button>` : ""}
      ${fresh.length ? T('<button type="button" class="btn ghost small" data-pr="read">Kommentare gesehen</button>') : ""}</div>
      <div class="form-help">„Beheben“ macht daraus einen Auftrag im Chat. Hochladen und antworten musst du selbst.</div>` : ""}
    ${old.length ? T`<details class="env-details"><summary>Schon gesehene Kommentare (${old.length})</summary>${old.map(prItemHtml).join("")}</details>` : ""}`;
}

function bindPr() {
  const box = $("hubPr");
  if (!box) return;
  box._html = prHtml();
  prLinks.meldung(box.querySelector(".pr-head b"), S.project && S.project.git && S.project.git.github);
  box.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
  box.querySelectorAll("[data-prfix]").forEach((b) => (b.onclick = () => prFix([b.dataset.prfix], b)));
  const on = (k, fn) => { const b = box.querySelector(`[data-pr="${k}"]`); if (b) b.onclick = () => fn(b); };
  on("again", (b) => { b.disabled = true; prTick(true).then(() => { b.disabled = false; }); });
  for (const k of ["watch", "unwatch"]) on(k, (b) => beoHub(prNow(), b));
  on("all", (b) => prFix(prOpen(prNow()).map((i) => i.id), b));
  on("read", () => prSeen([], true));
}

async function prSeen(ids, all) {
  const pr = prNow(), key = taskKey();
  if (!pr) return;
  try { prInfo = { key, pr: (await api("/api/pr/gesehen", { number: pr.number, ids, all: !!all })).pr }; } catch (e) { toast(e.message); }
  prDraw();
}

// Der Server stellt den Auftrag zusammen: Text von uns, alles Fremde als Anhang. Gestartet wird er wie jeder andere.
async function prFix(ids, btn) {
  const pr = prNow();
  if (!pr || prPrep) return;
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  prPrep = true;
  const old = btn.innerHTML;
  btn.disabled = true; btn.textContent = T("Hole Protokoll …");
  try {
    const r = await api("/api/pr/auftrag", { number: pr.number, ids });
    closeModal();
    if (await sendText(r.text, [r.attachment.id])) {
      await prSeen(r.ids);
      if (r.rest) toast(T`${r.ids.length} Punkte sind beauftragt, ${r.rest} weitere bleiben für danach stehen.`, 7000);
    }
  } catch (e) { toast(e.message, 7000); }
  prPrep = false;
  if (btn.isConnected) { btn.disabled = false; btn.innerHTML = old; }
}

let queueItems = [], queuePaused = false;
const queueAllowed = () => !!S && !readOnly();

function renderQueue() {
  const row = $("queueRow");
  $("queueBtn").hidden = lesen || !queueAllowed();
  const show = queueItems.length || queuePaused;
  row.hidden = !show;
  if (!show) { row.innerHTML = ""; return; }
  const st = { wartet: T("wartet"), "läuft": T("läuft") }, fremd = (q) => !!(q.chat && S && q.sid !== S.session_id);
  row.innerHTML = T`<div class="q-head">${ic("list")}<span>Warteschlange</span>${queuePaused
      ? T('<span class="q-paused">angehalten</span><button type="button" class="btn ghost small" data-q="resume">Fortsetzen</button>') : ""}</div>`
    + queueItems.map((q, i) => `<div class="q-item ${q.status === "läuft" ? "running" : ""}"><span class="q-nr">${i + 1}.</span>
        <span class="q-title" title="${esc(q.title)}">${esc(q.title)}</span>
        ${fremd(q) ? `<span class="q-chat" title="${esc(q.chat)}">${T`in „${esc(q.chat)}“`}</span>` : queueItems.some(fremd) ? `<span class="q-chat">${T("in dieser Unterhaltung")}</span>` : ""}
        ${q.branch ? T`<span class="q-branch" title="Eigener Git-Zweig">${ic("branch")} ${esc(q.branch)}</span>` : ""}
        <span class="q-st">${st[q.status] || esc(q.status)}</span>
        ${q.status === "wartet" ? T`<button type="button" class="q-x" data-qx="${esc(q.id)}" title="Aus der Warteschlange nehmen" aria-label="Entfernen">×</button>` : ""}</div>`).join("");
  row.querySelectorAll("[data-qx]").forEach((b) => (b.onclick = () => api("/api/queue/remove", { id: b.dataset.qx }).catch((e) => toast(e.message))));
  const r = row.querySelector('[data-q="resume"]');
  if (r) r.onclick = () => api("/api/queue/resume", {}).catch((e) => toast(e.message));
}

// ---------- G4: „Ab hier neu“
function fileList(title, files, cls) {
  if (!files.length) return "";
  return `<details class="env-details ${cls || ""}" ${files.length <= 6 ? "open" : ""}><summary>${title} (${files.length})</summary>${files.slice(0, 60).map((f) => `<div class="env-file">${esc(f)}</div>`).join("")}${files.length > 60 ? T`<div class="env-file">… und ${files.length - 60} weitere</div>` : ""}</details>`;
}

// Rückfrage vor „Rückgängig“ und „Stand vor dieser Aufgabe“: genau, welche Dateien betroffen sind
function resetDialog({ title, files, later, other = [], unclear, go }) {
  const n = files.length + later.length;
  openModal(T`<h2>${title}</h2>
    <div class="explain">${n === 1 ? T("Eine Datei wird") : T`${n} Dateien werden`} auf den Stand vor diesem Auftrag zurückgesetzt. Mit „Doch wiederherstellen“ lässt sich das danach aufheben.</div>
    ${later.length ? `<div class="error rw-warn">${unclear ? T("Der Stand am Ende dieses Auftrags ist nicht mehr bekannt. Falls hier danach noch etwas geändert wurde, geht das mit verloren.")
      : T`Achtung: ${later.length === 1 ? T("Diese Datei wurde") : T("Diese Dateien wurden")} nach dem Auftrag noch geändert, zum Beispiel von dir oder von einem späteren Auftrag. Auch diese Änderungen gehen mit verloren.`}${fileList(unclear ? T("Vielleicht später geändert") : T("Später geändert"), later)}</div>` : ""}
    ${fileList(T("Wird zurückgesetzt"), files)}
    ${fileList(T("Bleibt unverändert (nicht von diesem Auftrag)"), other)}
    <div class="modal-actions"><button class="btn" id="rsCancel">Abbrechen</button><button class="btn primary" id="rsGo">Zurücksetzen</button></div>`);
  $("rsCancel").onclick = closeModal;
  $("rsGo").onclick = async () => {
    if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
    $("rsGo").disabled = true;
    try { await go(); closeModal(); } catch (e) { closeModal(); toast(e.message, 8000); }
  };
}

async function rewindDialog(turn) {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist (oder stoppen)."));
  let d;
  try { d = await api("/api/rewind/info", { turn }); } catch (e) { return toast(e.message, 6000); }
  const n = d.later === 1 ? T("Diese Nachricht und die Antwort werden") : T`Diese und ${d.later - 1} spätere Nachricht${d.later === 2 ? "" : "en"} samt Antworten werden`;
  const opt = (id, title, text, on = true) => `<button type="button" class="rw-opt" data-rw="${id}" ${on ? "" : "disabled"}><b>${title}</b><span>${text}</span></button>`;
  openModal(T`<h2>Ab hier neu</h2>
    <div class="explain">Der Text der Nachricht steht danach wieder im Eingabefeld.</div>
    <div class="rw-opts">
      ${d.free ? "" : opt("both", T("Unterhaltung und Code"), T`${n} entfernt, ${d.files.length} Datei${d.files.length === 1 ? "" : "en"} zurückgesetzt.`, d.code)}
      ${opt("chat", T("Nur Unterhaltung"), T`${n} entfernt.${d.free ? "" : T(" Deine Dateien bleiben, wie sie sind.")}`)}
      ${d.free ? "" : opt("code", T("Nur Code"), d.code ? T("Die Dateien werden zurückgesetzt, die Unterhaltung bleibt.") : esc(d.reason), d.code)}
      ${opt("fork", T("Als neuen Chat abzweigen"), T("Neuer Chat mit allem vor dieser Nachricht. Dieser Chat und deine Dateien bleiben unverändert."))}
    </div>
    ${d.mixed.length ? T`<div class="error rw-warn">Achtung: Diese Dateien wurden auch außerhalb der Aufträge geändert, zum Beispiel von dir. Beim Zurücksetzen des Codes gehen diese Änderungen mit verloren.${fileList(T("Auch anderweitig geändert"), d.mixed)}</div>` : ""}
    ${fileList(T("Wird beim Code zurückgesetzt"), d.files)}
    ${fileList(T("Bleibt unverändert (nicht von Aufträgen geändert)"), d.other)}
    ${d.code && d.git ? T('<div class="explain">Commits und schon Hochgeladenes bleiben bestehen. Zurückgesetzt werden nur die Dateien im Ordner.</div>') : ""}
    <div class="modal-actions"><button class="btn" id="rwCancel">Abbrechen</button></div>`);
  $("rwCancel").onclick = closeModal;
  $("modalCard").querySelectorAll("[data-rw]").forEach((b) => (b.onclick = async () => {
    const k = b.dataset.rw;
    $("modalCard").querySelectorAll("[data-rw]").forEach((x) => (x.disabled = true));
    try {
      const r = await api("/api/rewind", { turn, code: k === "both" || k === "code", chat: k === "both" || k === "chat", fork: k === "fork", files: d.files });
      closeModal();
      await refresh();
      if (k !== "code") {
        if (r.attachments.length) { pendingAtt = r.attachments.map((a) => ({ ...a })); renderAtt(); }
        steerBack(r.text);
        $("input").focus();
      }
      if ((r.offen || []).length) toast(T`${r.files.length} Datei(en) zurückgesetzt, nicht möglich bei: ${r.offen.slice(0, 5).join(", ")}`, 9000);
      else toast(k === "fork" ? T("Neuer Chat abgezweigt.") : k === "chat" ? T("Unterhaltung zurückgesetzt.") : T`${r.files.length} Datei(en) zurückgesetzt.`);
    } catch (e) { closeModal(); toast(e.message, 7000); }
  }));
}

// ---------- G3: laufenden Auftrag lenken
const steerMine = new Set();
function renderSteer() {
  const row = $("steerRow"), show = busy && !lesen && !!$("input").value.trim();
  if (row.hidden === !show) return;
  row.hidden = !show;
  if (!show) return;
  row.innerHTML = T`<span>AI Code Assistant arbeitet gerade.</span>
    <button type="button" class="btn primary small" data-st="now" title="Das Modell bekommt den Hinweis vor seinem nächsten Schritt (Enter)">Jetzt mitgeben</button>
    ${queueAllowed() ? T`<button type="button" class="btn small" data-st="later" title="Als eigener Auftrag, sobald der laufende fertig ist">Danach</button>` : ""}`;
  row.querySelector('[data-st="now"]').onclick = steerNow;
  const l = row.querySelector('[data-st="later"]');
  if (l) l.onclick = queueAdd;
}

let steering = false;
async function steerNow() {
  const inp = $("input"), text = inp.value.trim();
  if (!text || steering) return;
  if (pendingAtt.length) return toast(T("Anhänge kannst du erst nach dem laufenden Auftrag mitschicken."));
  steering = true;
  try {
    steerMine.add((await api("/api/steer", { text })).id);
    if (inp.value.trim() === text) { inp.value = ""; autosize(); }
  } catch (e) { toast(e.message, 6000); }
  steering = false;
  renderSteer();
}

let zurueck = "";                                  // zuletzt zurückgekommene Hinweise: der nächste gehört dahinter
function steerBack(text) {
  const inp = $("input"), vorn = zurueck && inp.value.startsWith(zurueck) ? zurueck : "";
  const rest = inp.value.slice(vorn.length).replace(/^\n/, "");
  zurueck = vorn ? `${vorn}\n${text}` : text;
  inp.value = rest.trim() ? `${zurueck}\n${rest}` : zurueck;
  autosize(); renderSteer();
}

async function queueAdd() {
  const inp = $("input");
  const text = inp.value.trim();
  if (!text) { toast(T("Erst den Auftrag eingeben, dann in die Warteschlange stellen.")); inp.focus(); return; }
  if (lesen ? /^\/watch(\s|$)/i.test(text) : await beoEingabe(text)) {              // „/watch 12“ ist kein Auftrag für das Modell
    if (lesen) toast(T("/watch geht hier, sobald der laufende Auftrag fertig ist."));
    return;
  }
  if (pendingAtt.length) { toast(lesen ? T("Anhänge kannst du hier erst mitschicken, wenn der laufende Auftrag fertig ist.") : T("Anhänge gehen nicht mit der Warteschlange – bitte direkt senden.")); return; }
  try {
    const r = await api("/api/queue/add", { text, sid: sicht });
    if (inp.value.trim() === text) inp.value = "";
    autosize(); renderSteer();
    if (busy) toast(T`In die Warteschlange gestellt (${r.item.title}). Er startet, sobald der laufende Auftrag fertig ist.`);
  } catch (e) { toast(e.message); }
}

async function send(fromKey) {
  if (lesen) return queueAdd();
  const eingabe = $("input").value.trim();         // „/watch 12“ geht auch, während ein Auftrag läuft
  if ((!busy || fromKey === true) && eingabe && (!pendingAtt.length || /^\/watch(\s|$)/i.test(eingabe)) && await beoEingabe(eingabe)) return;
  if (busy && fromKey === true && $("input").value.trim()) return steerNow();    // G3: Enter gibt dem laufenden Auftrag den Hinweis mit
  if (busy) {
    // Enter stoppt nie (doppeltes Enter hat Aufträge sofort abgebrochen); der ■-Knopf erst nach
    // einer kurzen Schonfrist, damit ein Doppelklick auf „Senden“ nicht gleich wieder stoppt.
    if (fromKey === true || Date.now() - busySince < 800) return;
    api("/api/stop", {}).catch(() => {});
    return;
  }
  const inp = $("input");
  const text = inp.value.trim();
  if (pendingAtt.some((a) => a.uploading)) { toast(T("Der Anhang wird noch hochgeladen …")); return; }
  const ids = pendingAtt.filter((a) => a.id).map((a) => a.id);
  if (!text && !ids.length) return;
  if (await sendText(text, ids)) {                 // was inzwischen dazukam, bleibt stehen
    if (inp.value.trim() === text) inp.value = "";
    autosize(); renderSteer();
    pendingAtt = pendingAtt.filter((a) => !ids.includes(a.id)); renderAtt();
  }
}

// Chat ohne Projekt, aber die Frage klingt nach einem: gleich die passenden Projekte anbieten
function projSuggestCard(s) {
  const c = el("div", "card proj-suggest"), recent = (S.settings.recent_projects || []).slice(0, 3);
  c.innerHTML = T`<div class="card-title">${ic("folder")} Geht es um ein Projekt?</div>
    <div class="explain">Dieser Chat hat kein Projekt, das Modell sieht keine Dateien. Wähle eins, dann steht deine Frage dort schon im Eingabefeld.</div>
    <div class="card-actions">${recent.map((p) => `<button class="btn" data-go="${esc(p)}" title="${esc(p)}">${ic("folder")} ${esc(pathName(p))}</button>`).join("")}
      <button class="btn ghost" data-more>${recent.length ? T("Anderes …") : T("Projekt wählen …")}</button></div>`;
  c.querySelectorAll("[data-go]").forEach((b) => (b.onclick = async () => {
    if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
    await openProject(b.dataset.go);
    if (!inProject()) return;
    $("input").value = s.text;
    $("input").dispatchEvent(new Event("input"));
    $("input").focus();
  }));
  c.querySelector("[data-more]").onclick = (e) => { e.stopPropagation(); closePops(); openProjMenu(); };
  return c;
}

let sendet = false;          // der Server nimmt den Auftrag erst an, wenn das Projekt eingelesen ist
async function sendText(text, attachments) {
  if (sendet) return false;
  if (S && S.project && S.project.indexing) toast(T("Das Projekt wird noch eingelesen. Dein Auftrag startet gleich danach."));
  sendet = true;
  try { return await sendTextJetzt(text, attachments); } finally { sendet = false; }
}

async function sendTextJetzt(text, attachments) {
  if (busy) { toast(T("Bitte warten, bis die aktuelle Aufgabe fertig ist.")); return false; }
  const body = { text, attachments: attachments || [] };
  try {
    const r = await api("/api/chat", body);
    if (!r.need_access) return true;
    const pick = await askAccess();
    if (!pick) return false;
    if (pick !== "lesen") {
      await setAccess(pick);
      if (access() !== pick) return false;
    }
    await api("/api/chat", { ...body, read_ok: true });
    return true;
  } catch (e) { toast(e.message); return false; }
}

// „Nur lesen“ ist eingestellt, der Auftrag verlangt aber Änderungen oder Tests: vor dem Start fragen
function askAccess() {
  return new Promise((done) => {
    openModal(T`<h2>Dieser Auftrag braucht mehr Rechte</h2>
      <p class="explain">Eingestellt ist „Nur lesen“. Damit kann die App keine Dateien ändern, keine Tests schreiben und nichts ausführen.</p>
      <div class="card-actions"><button class="btn primary" data-a="fragen">${ACCESS.fragen.t}</button>
        <button class="btn" data-a="dateien">${ACCESS.dateien.t}</button><button class="btn ghost" data-a="lesen">Trotzdem nur lesen</button></div>`);
    const modal = $("modal"), end = (v) => { watch.disconnect(); done(v); };
    const watch = new MutationObserver(() => { if (modal.hidden) end(null); });      // Esc oder Klick daneben
    watch.observe(modal, { attributes: true, attributeFilter: ["hidden"] });
    $("modalCard").querySelectorAll("[data-a]").forEach((b) => (b.onclick = () => { end(b.dataset.a); closeModal(); }));
    $("modalCard").querySelector("[data-a]").focus();
  });
}

// ---------------------------------------------------------------- Anhänge (Screenshots und Dateien)
let pendingAtt = [];
const fmtSize = (n) => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1).replace(".", KOMMA)} MB`;
const attUrl = (id) => `/api/attachment?id=${encodeURIComponent(id)}&token=${encodeURIComponent(TOKEN)}`;

function attChip(a, removable) {
  const img = a.kind === "image" && (a.preview || a.id);
  return `<div class="att-chip${a.uploading ? " busy" : ""}" data-key="${esc(a.key || a.id)}" title="${esc(a.name)}">
    ${img ? T`<button type="button" class="att-shot" title="Groß anzeigen" aria-label="${esc(a.name)} groß anzeigen"><img src="${esc(a.preview || attUrl(a.id))}" alt=""></button>` : `<span class="att-ic">${ic("file")}</span>`}
    <span class="att-meta"><span class="att-name">${esc(a.name)}</span><span class="att-size">${a.uploading ? T("lädt …") : fmtSize(a.size || 0)}</span></span>
    ${removable ? T`<button class="att-x" aria-label="Anhang entfernen" title="Entfernen">×</button>` : ""}</div>`;
}

function attKlick(row) {
  row.querySelectorAll(".att-shot").forEach((b) => b.onclick = () => {
    const alle = [...row.querySelectorAll(".att-shot")];      // erst jetzt: nicht ladbare Bilder sind schon ersetzt
    bildGross(alle.map((x) => { const name = x.closest(".att-chip").title; return { titel: name, alt: name, src: x.querySelector("img").src }; }), alle.indexOf(b));
  });
}

function renderAtt() {
  const row = $("attRow");
  row.hidden = !pendingAtt.length;
  row.innerHTML = pendingAtt.map((a) => attChip(a, true)).join("");
  attKlick(row);
  row.querySelectorAll(".att-x").forEach((b) => b.onclick = () => {
    const key = b.closest(".att-chip").dataset.key;
    pendingAtt = pendingAtt.filter((a) => (a.key || a.id) !== key);
    renderAtt();
  });
}

async function addFiles(files) {
  for (const f of files) {
    if (pendingAtt.length >= 10) { toast(T("Höchstens 10 Anhänge pro Nachricht.")); break; }
    if (f.size > 10 * 1048576) { toast(T`${f.name} ist zu groß (höchstens 10 MB).`); continue; }
    const name = f.name && f.name !== "image.png" ? f.name : `Screenshot ${new Date().toLocaleTimeString(LOCALE).replace(/:/g, "-")}.png`;
    const a = { key: Math.random().toString(36).slice(2), name, size: f.size, uploading: true,
      kind: f.type.startsWith("image/") ? "image" : "file", preview: f.type.startsWith("image/") ? URL.createObjectURL(f) : "" };
    pendingAtt.push(a); renderAtt();
    try {
      const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
      const out = await api("/api/attach", { name, data });
      Object.assign(a, out.attachment, { uploading: false });
    } catch (e) {
      toast(e.message || T("Anhang fehlgeschlagen"));
      pendingAtt = pendingAtt.filter((x) => x !== a);
    }
    renderAtt();
  }
}

function autosize() {
  const t = $("input");
  t.style.height = "auto";
  t.style.height = Math.min(220, t.scrollHeight) + "px";
  postZiele();
}


// ------------------------------------------------------------------ Seitenleiste (Unterhaltungen)
const SB_KEY = "aca.sidebar";
let sbFilter = "";

function sidebarHidden() { return document.body.classList.contains("sb-hidden"); }
function setSidebar(show) {
  const narrow = eng(800);
  document.body.classList.toggle("sb-hidden", !show);
  $("sbOpen").hidden = show;
  $("sbBackdrop").hidden = !(show && narrow);
  if (!narrow) prefs.set(SB_KEY, show ? "1" : "0");
}

function timeLabel(ts) {
  const d = new Date(ts * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString(LOCALE, { day: "2-digit", month: "2-digit" });
}

const SB_FOLD_KEY = "aca.sidebar.zu";
const SB_SHOW = 5;                       // so viele Unterhaltungen je Projekt ohne „mehr anzeigen“
let sbFold = new Set();
try { sbFold = new Set(JSON.parse(prefs.get(SB_FOLD_KEY) || "[]")); } catch (e) { /* unlesbar: alles offen */ }
const sbMore = new Set();
const samePath = (a, b) => String(a).replace(/[\\/]+$/, "").toLowerCase() === String(b).replace(/[\\/]+$/, "").toLowerCase();

// Alle Unterhaltungen, geordnet nach Projekt; das zuletzt benutzte zuerst
function sbGroups(q) {
  const groups = new Map();
  const add = (free, path, name) => {
    const key = free ? "" : String(path).replace(/[\\/]+$/, "").toLowerCase();
    if (!groups.has(key)) groups.set(key, { key, free, path, name: free ? T("Ohne Projekt") : name || pathName(path), items: [] });
    return groups.get(key);
  };
  const saved = S.sessions || [];
  if (S.project && !q && !saved.some((x) => x.id === S.session_id)) add(S.project.free, S.project.path, S.project.name).fresh = true;
  for (const x of saved) {
    if (q && !`${x.title} ${x.free ? T("Ohne Projekt") : x.project_name}`.toLowerCase().includes(q)) continue;
    add(!!x.free, x.project, x.project_name).items.push(x);
  }
  return [...groups.values()];
}

function renderSidebar() {
  if (!S) return;
  $("sbVersion").textContent = `Version ${S.version}`;
  const q = sbFilter.trim().toLowerCase();
  const list = $("sbList"), groups = sbGroups(q);
  if (!groups.length) {
    list.innerHTML = `<div class="sb-empty">${q ? T`Nichts gefunden für „${esc(sbFilter.trim())}“.` : T("Noch keine Unterhaltungen. Wähle ein Projekt und schreib eine Aufgabe. Der Chat erscheint dann hier unter dem Projekt.")}
      <button class="btn small sb-empty-act">${q ? T("Suche löschen") : T("Projekt wählen …")}</button></div>`;
    list.querySelector("button").onclick = q ? () => { sbFilter = ""; $("sbSearch").value = ""; renderSidebar(); $("sbSearch").focus(); }
      : (e) => { e.stopPropagation(); closePops(); openProjMenu(); };
    return;
  }
  // Neu gezeichnet wird oft, der Fokus soll dabei auf derselben Zeile bleiben
  const akt = list.contains(document.activeElement) ? document.activeElement : null, zeile = akt && akt.closest("[data-id]"), art = akt && akt.classList[0];
  const names = groups.map((g) => g.name.toLowerCase());
  const here = (g) => !!S.project && (g.free ? !!S.project.free : !S.project.free && samePath(g.path, S.project.path));
  list.innerHTML = groups.map((g, n) => {
    const cur = here(g), fold = !q && sbFold.has(g.key);
    const twin = !g.free && names.filter((x) => x === g.name.toLowerCase()).length > 1;      // gleicher Name: Elternordner dazu
    let show = q || sbMore.has(g.key) ? g.items : g.items.slice(0, SB_SHOW);
    for (const x of g.items) if ((x.id === S.session_id || (busy && x.id === S.aktiv)) && !show.includes(x)) show = [...show, x];
    const rest = g.items.length - show.length;
    const rows = (g.fresh ? T`<div class="sb-item active"><button class="sb-open" title="Noch leer. Wird mit der ersten Nachricht gespeichert."><span class="sb-title">Neuer Chat</span></button></div>` : "")
      + show.map((x) => {
        const on = x.id === S.session_id, dran = busy && x.id === S.aktiv;
        return T`<div class="sb-item${on ? " active" : ""}" data-id="${esc(x.id)}">
          <button class="sb-open" title="${esc(x.title)}"${on ? ' aria-current="true"' : ""}><span class="sb-title">${dran ? `<span class="${wartet ? "sb-wartet" : "sb-running"}" title="${wartet ? T("Wartet auf dich") : T("Arbeitet")}"></span>` : ""}${esc(x.title)}</span>${x.post ? `<span class="sb-post" title="${T("Neue Nachricht aus einer anderen Unterhaltung")}">${x.post}</span>` : ""}<span class="sb-time${dran && wartet ? " warn" : ""}">${dran && wartet ? T("wartet auf dich") : esc(timeLabel(x.updated))}</span></button>
          <button class="sb-more" title="Mehr: umbenennen, löschen …" aria-label="Weitere Aktionen für „${esc(x.title)}“" aria-haspopup="menu" aria-expanded="false">⋯</button></div>`;
      }).join("")
      + (rest > 0 ? T`<button class="sb-rest" data-more="${n}">${rest} weitere anzeigen</button>` : "");
    return `<section class="sb-proj${cur ? " cur" : ""}"><div class="sb-proj-head">
        <button class="sb-fold" data-fold="${n}" aria-expanded="${!fold}" title="${g.free ? T("Chats ohne Projekt") : esc(g.path)}">${ic("chevron", "chev")}${ic(g.free ? "chat" : "folder")}
          <span class="sb-proj-name">${esc(g.name)}${twin ? ` <small>${esc(pathName(String(g.path).replace(/[\\/][^\\/]*[\\/]*$/, "")))}</small>` : ""}</span></button>
        <button class="sb-add" data-add="${n}" title="${g.free ? T("Neuer Chat ohne Projekt") : T`Neuer Chat in ${esc(g.name)}`}" aria-label="${g.free ? T("Neuer Chat ohne Projekt") : T`Neuer Chat in ${esc(g.name)}`}">${ic("plus")}</button></div>
      <div class="sb-proj-items"${fold ? " hidden" : ""}>${rows}</div></section>`;
  }).join("");
  list.querySelectorAll("[data-fold]").forEach((b) => (b.onclick = () => {
    const k = groups[b.dataset.fold].key;
    if (!sbFold.delete(k)) sbFold.add(k);
    prefs.set(SB_FOLD_KEY, JSON.stringify([...sbFold]));
    renderSidebar();
  }));
  list.querySelectorAll("[data-more]").forEach((b) => (b.onclick = () => { sbMore.add(groups[b.dataset.more].key); renderSidebar(); }));
  list.querySelectorAll("[data-add]").forEach((b) => (b.onclick = () => {
    const g = groups[b.dataset.add];
    if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist (oder stoppen)."));
    if (here(g)) return $("newChatBtn").click();
    return g.free ? startFreeChat() : openProject(g.path);
  }));
  if (zeile && !zeile.isConnected) list.querySelector(`[data-id="${CSS.escape(zeile.dataset.id)}"] .${art === "sb-more" ? art : "sb-open"}`)?.focus({ preventScroll: true });
  list.querySelectorAll(".sb-item[data-id]").forEach((it) => {
    const id = it.dataset.id;
    it.querySelector(".sb-open").onclick = () => openSession(id);
    it.querySelector(".sb-more").onclick = (e) => { e.stopPropagation(); sessionMenu(it, id); };
  });
}

function closePops() {
  document.querySelectorAll(".sb-pop").forEach((p) => p.remove());
  document.querySelectorAll('.sb-more[aria-expanded="true"]').forEach((b) => b.setAttribute("aria-expanded", "false"));
  for (const [m, b] of [["modelMenu", "modelBtn"], ["projMenu", "projectBtn"], ["accessMenu", "accessBtn"], ["branchMenu"]]) {
    $(m).hidden = true;
    if (b) $(b).setAttribute("aria-expanded", "false");
  }
}

function sessionMenu(item, id) {
  const open = item.querySelector(".sb-pop");
  closePops();
  if (open) return;
  const x = (S.sessions || []).find((s) => s.id === id);
  const pop = el("div", "sb-pop");
  pop.setAttribute("role", "menu");
  pop.innerHTML = T`<button role="menuitem" data-a="rename">Umbenennen</button><button role="menuitem" data-a="delete" class="danger">Löschen</button>`;
  item.appendChild(pop);
  pop.scrollIntoView({ block: "nearest" });
  popAuf(item.querySelector(".sb-more"), pop);
  const zurueck = () => ($("sbList").querySelector(`[data-id="${CSS.escape(id)}"] .sb-open`) || $("newChatBtn")).focus({ preventScroll: true });
  item.querySelector(".sb-more").setAttribute("aria-expanded", "true");
  pop.querySelector('[data-a="rename"]').onclick = async () => {
    closePops();
    const t = prompt(T("Neuer Name der Unterhaltung:"), x ? x.title : "");
    if (!t) return;
    try { await api("/api/session/rename", { id, title: t }); await refresh(); zurueck(); } catch (e) { toast(e.message); }
  };
  pop.querySelector('[data-a="delete"]').onclick = async () => {
    closePops();
    if (!confirm(T`Unterhaltung „${x ? x.title : ""}“ löschen? Deine Projektdateien bleiben unverändert.`)) return;
    try { await api("/api/session/delete", { id }); await refresh(); zurueck(); } catch (e) { toast(e.message); }
  };
}

async function openSession(id) {
  if (S && id === S.session_id) return;
  if (busy) return id === S.aktiv ? lesenEnde() : lesenBeginnen(id);
  try {
    await api("/api/session/open", { id });
    closeModal();
    if (eng(800)) setSidebar(false);
    await refresh();
  } catch (e) {
    await refresh();
    if (S.belegt && id !== S.session_id) return lesenBeginnen(id);       // gerade hat ein Auftrag begonnen
    toast(e.message, 6000);
  }
}

// Während eines Auftrags fragt die Oberfläche den Stand sonst nicht ab: nach Git-Schritten und Befehlen nachholen
let gitTimer = 0;
function gitStandNachholen(tool) {
  if (!busy || lesen || !/^(git_commit|git_branch|create_pull_request|run_command)$/.test(tool || "")) return;
  clearTimeout(gitTimer);
  gitTimer = setTimeout(onSessionsEvent, 1500);
}

let sessionsTimer = 0;
function onSessionsEvent() {
  clearTimeout(sessionsTimer);
  sessionsTimer = setTimeout(async () => {
    try { const st = await api("/api/state" + (sicht ? `?sicht=${encodeURIComponent(sicht)}` : "")); S = lesenStand(st); setProgs(S.programs); prLinks.auffrischen(); renderSidebar(); renderLesen(); renderPost(); renderTop(); renderEnv(); renderCtxHint(); } catch (e) { /* später erneut */ }
  }, 150);
}

// ------------------------------------------------------------------ Modell-Schnellwahl
const modelInstalled = (name) => S.models.some((m) => m.name === name || m.name === name + ":latest");
const loadedInfo = (name) => (S.loaded || []).find((m) => m.name === name || m.name === name + ":latest");

// Ollama-Cloud-Modelle („kimi-k2.6:cloud“, „gpt-oss:120b-cloud“) laufen auf Ollamas Servern, nicht hier
function isCloudModel(name) {
  const n = String(name || "").trim().toLowerCase();
  const tag = n.includes(":") ? n.split(":")[1] : "";
  return tag === "cloud" || tag.endsWith("-cloud") || n.endsWith("-cloud");
}
const CLOUD_OK_KEY = "aca.cloud.ok";
function confirmCloud(name) {
  if (!isCloudModel(name) || prefs.get(CLOUD_OK_KEY)) return true;
  const ok = confirm(T`${name} ist ein Cloud-Modell von Ollama.\n\nDeine Aufträge und alle Projektdateien, die das Modell liest, ` +
    T("werden dann an die Server von Ollama (ollama.com) geschickt und dort verarbeitet – sie bleiben nicht nur auf deinem Rechner.\n\n") +
    T("Voraussetzung: In Ollama angemeldet sein (Ollama-Programm oder `ollama signin`). Je nach Konto gibt es Nutzungsgrenzen.\n\nFortfahren?"));
  if (ok) prefs.set(CLOUD_OK_KEY, "1");
  return ok;
}

function modelTags(m) {
  const caps = m.caps || [];
  const tags = [];
  if (isCloudModel(m.name)) tags.push(T('<span class="tag accent" title="Läuft auf den Servern von Ollama – dein Code wird dorthin geschickt.">☁ Cloud</span>'));
  if (caps.includes("thinking")) tags.push(T('<span class="tag accent" title="Kann vor der Antwort gründlich nachdenken: langsamer, aber oft besser.">gründlich</span>'));
  if (caps.includes("vision")) tags.push(T('<span class="tag good" title="Das Modell kann Screenshots und Bilder auswerten.">sieht Bilder</span>'));
  if (S.backend.name === "ollama" && caps.length && !caps.includes("tools")) tags.push(T('<span class="tag warn" title="Das Modell meldet keine Werkzeugaufrufe; AI Code Assistant nutzt dann ein Textprotokoll.">ohne Werkzeuge</span>'));
  return tags.join("");
}

function renderModelMenu() {
  const st = S.settings;
  const items = S.models.map((m) => `<button class="mm-item${m.name === st.model ? " on" : ""}" data-m="${esc(m.name)}">
      <span class="mm-check">${m.name === st.model ? ic("check") : ""}</span><span class="mm-name" title="${esc(m.name)}">${esc(m.name)}</span>
      <small>${[m.params && esc(m.params), isCloudModel(m.name) ? "☁ Cloud" : m.size_gb && String(m.size_gb).replace(".", KOMMA) + " GB"].filter(Boolean).join(" · ")}</small></button>`).join("");
  $("modelMenu").innerHTML = T`${items || T('<div class="sb-empty">Noch kein Modell installiert.</div>')}<hr>${cloudNutzung.menu()}
    <button class="mm-item" data-manage="1"><span class="mm-check">${ic("settings")}</span><span>Modelle verwalten …</span></button>`;
  $("modelMenu").querySelectorAll("[data-m]").forEach((b) => (b.onclick = () => { closePops(); switchModel(b.dataset.m); }));
  $("modelMenu").querySelector("[data-manage]").onclick = () => { closePops(); openModels(); };
  cloudNutzung.binden();
}

async function switchModel(name) {
  if (S.settings.model === name) return;
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  if (!confirmCloud(name)) return;
  try {
    await api("/api/settings", { model: name });
    toast(isCloudModel(name) ? T`Modell: ${name} (Cloud)` : T`Modell: ${name} – wird geladen …`);
    await refresh();
    rerenderModels();
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ Modellverwaltung
const CTX_CHOICES = [8192, 12288, 16384, 24576, 32768, 49152, 65536, 98304, 131072, 196608, 262144, 524288, 1048576];

// Speicher für Modelle: eigene Grafikkarte, gemeinsamer Speicher (Apple) oder nur Prozessor/Arbeitsspeicher
function modelMem() {
  const hw = S.hardware || {};
  if (hw.model_mem) return hw.model_mem;
  return hw.gpu && hw.gpu.vram_gb ? { kind: "vram", gb: hw.gpu.vram_gb } : null;
}
const MEM_WHERE = { vram: T("deine Grafikkarte"), unified: T("deinen gemeinsamen Speicher"), ram: T("deinen Arbeitsspeicher") };

function fitText(gb, minGb) {
  const m = modelMem();
  if (!gb) return T('<span class="tag">Größe unbekannt</span>');
  if (!m) return "";
  if (m.kind === "ram") return gb <= m.gb ? T('<span class="tag good">läuft auf dem Prozessor</span>')
    : T('<span class="tag warn">ohne Grafikkarte sehr langsam</span>');
  if (gb + 1.5 <= m.gb) return T`<span class="tag good">passt in ${MEM_WHERE[m.kind]}</span>`;
  if (gb <= m.gb) return T('<span class="tag warn">knapp – kleineres Gedächtnis</span>');
  if (minGb && minGb <= m.gb) return T('<span class="tag warn">teils im Arbeitsspeicher – läuft trotzdem flüssig</span>');
  return T`<span class="tag warn">größer als ${MEM_WHERE[m.kind]} – deutlich langsamer</span>`;
}

function pullHtml() {
  const p = S.pulling;
  if (!p) return "";
  if (p.done) {
    if (p.error) return T`<div class="error">Download von ${esc(p.model)} fehlgeschlagen: ${esc(p.error)}</div>`;
    return "";
  }
  const pct = p.total ? (100 * p.completed / p.total) : 0;
  return T`<div class="mg-progress"><div class="card-title">Lade ${esc(p.model)} …</div>
    <div class="row"><div class="progress"><div id="mgBar" style="width:${pct.toFixed(1)}%"></div></div>
      <button class="btn" id="mgCancel">Abbrechen</button></div>
    <div class="explain" id="mgPullText">${esc(p.status)}${p.total ? T` · ${fmtGB(p.completed)} von ${fmtGB(p.total)}` : ""}</div></div>`;
}

// Automatisches Gedächtnis: nur bei lokalen Modellen auf einer eigenen Grafikkarte
function canAutoCtx() {
  return S.backend.name === "ollama" && !isCloudModel(S.settings.model) && ((S.hardware || {}).model_mem || {}).kind === "vram";
}

function modelsHtml() {
  const st = S.settings;
  const cur = S.models.find((m) => m.name === st.model || m.name === st.model + ":latest");
  const ld = st.model ? loadedInfo(st.model) : null;
  const ctxMax = S.model_ctx_max || 65536;       // so viel kann das Modell selbst
  const cloud = isCloudModel(st.model), autoCtx = cloud ? !st.ctx_cloud : canAutoCtx() && st.ctx_auto !== false;
  const ctxs = [...new Set([...CTX_CHOICES.filter((c) => c <= ctxMax), ctxMax, +st.num_ctx])].sort((a, b) => a - b);
  const pulling = S.pulling && !S.pulling.done;
  const vramGb = ((S.hardware || {}).model_mem || {}).gb || 0, frei = st.vram_frei === undefined ? "auto" : st.vram_frei;
  const freiWahl = [...new Set([2, 3, 4, 6, 8].filter((g) => g <= vramGb / 2).concat(frei === "auto" ? [] : [+frei]))].sort((a, b) => a - b);
  const active = st.model ? T`<div class="mg-active">
      <div class="explain">Aktives Modell</div>
      <div class="mg-name">${esc(st.model)} ${cur ? modelTags(cur) : T('<span class="tag warn">nicht installiert</span>')}</div>
      <div class="explain">${isCloudModel(st.model) ? T("Läuft in der Ollama-Cloud – braucht keinen Grafikspeicher auf diesem Rechner. Aufträge und gelesene Dateien gehen an ollama.com.")
        : ld ? T`<span title="${esc(gpuTitle(ld.gpu_percent))}">Geladen${ld.gpu_percent != null ? " · " + gpuWord(ld.gpu_percent) : ""}</span>${ld.context ? T` · <span title="${esc(memTitle(ld.context))}">Gedächtnis ${memLevel(ld.context)}</span>` : ""}`
        : T("Nicht geladen – wird beim nächsten Auftrag geladen.")}</div>
      <div class="mg-controls">
        <label title="${esc(MEM_TIP)}">Gedächtnis <select id="mgCtx">${cloud || canAutoCtx() ? T`<option value="auto" ${autoCtx ? "selected" : ""}>automatisch${autoCtx ? T` · ${fmtNum(+st.num_ctx)} Token` : ""}</option>` : ""}${ctxs.map((c) => T`<option value="${c}" ${c === +st.num_ctx && !autoCtx ? "selected" : ""}>${memLevel(c)} · ${fmtNum(c)} Token</option>`).join("")}</select></label>
        ${canAutoCtx() && st.ctx_auto !== false ? T`<label title="So viel Grafikspeicher bleibt beim Laden für andere Programme frei, zum Beispiel für Browser, CAD oder Spiele.">Grafikspeicher frei lassen <select id="mgFrei"><option value="auto" ${frei === "auto" ? "selected" : ""}>automatisch · ${de1(S.vram_auto)} GB</option>${freiWahl.map((g) => `<option value="${g}" ${g === +frei ? "selected" : ""}>${de1(g)} GB</option>`).join("")}</select></label>` : ""}
        ${cur && (cur.caps || []).includes("thinking") ? T`<label class="check"><input type="checkbox" id="mgThink" ${st.think !== false ? "checked" : ""}> gründlich nachdenken (langsamer, oft besser)</label>` : ""}
        ${ld ? T('<button class="btn" id="mgUnload">Aus dem Speicher nehmen</button>') : ""}
      </div>
      ${cloud ? T`<div class="explain" style="margin-top:6px">Automatisch: so viel, wie das Modell kann. In langen Unterhaltungen verbraucht ein großes Gedächtnis mehr von deinem Ollama-Kontingent, weil jeder Schritt den ganzen Verlauf mitschickt. Dann hilft ein neuer Chat oder ein kleinerer Wert.</div>` : `<div class="explain" style="margin-top:6px">${autoCtx
        ? T("Automatisch: AI Code Assistant nimmt beim Laden so viel Gedächtnis, wie in den freien Grafikspeicher passt") + (S.model_ctx_max ? T` (dieses Modell kann höchstens ${fmtNum(S.model_ctx_max)} Token).` : ".")
          + T(" Öffnest du während eines Auftrags Programme, die viel Grafikspeicher brauchen, lass mehr frei. Das Gedächtnis wird dann kleiner, aber nicht kleiner als die Standardgröße.")
        : T("Passt das Modell mit diesem Gedächtnis nicht ganz in den Grafikspeicher, verkleinert AI Code Assistant das Gedächtnis automatisch.")
          + (canAutoCtx() ? T(" Ein zu großer Wert kann das Modell stark bremsen, auch wenn Ollama „100 % Grafikkarte“ meldet.")
            + (S.model_ctx_ok ? T` Auf diesem PC lief es bisher mit bis zu ${fmtNum(S.model_ctx_ok)} Token mit vollem Tempo.` : T(" Im Zweifel „automatisch“ wählen.")) : "")}</div>`}
      ${cloudNutzung.html()}
    </div>` : T`<div class="mg-active"><div class="mg-name">Kein Modell ausgewählt</div><div class="explain">Wähle unten ein installiertes Modell oder lade eines herunter.</div></div>`;

  const recs = S.backend.name === "ollama" ? recommendedModels() : [];
  const recNames = new Set(recs.map((c) => c.name));
  const isRec = (name) => recNames.has(name) || recNames.has(name.replace(/:latest$/, ""));
  const installed = S.models.length ? S.models.map((m) => {
    const l = loadedInfo(m.name);
    const isCur = m.name === st.model;
    const sub = [m.params, m.quant, m.size_gb ? String(m.size_gb).replace(".", KOMMA) + " GB" : "", m.family].filter(Boolean).join(" · ");
    return `<div class="mg-row${isCur ? " current" : ""}">
      <div class="mg-info"><div class="mg-title">${esc(m.name)} ${isRec(m.name) ? T('<span class="tag good">empfohlen</span>') : ""}${modelTags(m)}${l ? T`<span class="tag ${l.gpu_percent != null && l.gpu_percent < 100 ? "warn" : "good"}" title="${esc(gpuTitle(l.gpu_percent))}">geladen${l.gpu_percent != null ? " · " + gpuWord(l.gpu_percent) : ""}</span>` : ""}</div>
        <div class="mg-sub">${esc(sub)}</div></div>
      <div class="mg-actions">
        ${isCur ? T('<span class="tag accent">aktiv</span>') : T`<button class="btn primary" data-use="${esc(m.name)}">Verwenden</button>`}
        ${l && !isCur ? T`<button class="btn" data-unload="${esc(m.name)}" title="Aus dem Grafikspeicher nehmen">Entladen</button>` : ""}
        ${S.backend.name === "ollama" ? T`<button class="btn danger" data-del="${esc(m.name)}" title="Von der Festplatte löschen">Löschen</button>` : ""}
      </div></div>`;
  }).join("") : T('<div class="explain">Noch keine Modelle installiert.</div>');

  const recHtml = recs.map((c) => {
    const has = modelInstalled(c.name), isCur = has && (c.name === st.model || c.name + ":latest" === st.model);
    return `<div class="mg-rec${isCur ? " current" : ""}">
      <div class="mg-title">${esc(c.name)} ${has ? T('<span class="tag good">installiert ✓</span>') : ""}${fitText(c.gb, c.min_gb)}</div>
      <div class="mg-sub">${esc(c.hint)}</div>
      ${measureHtml(c)}
      <div class="mg-rec-act">${isCur ? T('<span class="tag accent">aktiv</span>')
        : has ? T`<button class="btn primary" data-use="${esc(c.name)}">Verwenden</button>`
        : T`<button class="btn primary" data-pulluse="${esc(c.name)}" ${pulling ? "disabled" : ""}>Installieren &amp; verwenden</button><span class="muted-num">${c.gb ? String(c.gb).replace(".", KOMMA) + " GB" : ""}</span>`}</div>
    </div>`;
  }).join("");
  const mem = modelMem();
  const why = recs.length && isMeasured(recs[0]) ? T("Das beste Ergebnis unserer Messungen steht vorn.")
    : T("Nach Größe und Bauart ausgewählt, das erste Modell ist noch nicht gemessen.");

  const catalog = S.backend.name === "ollama" ? (S.catalog || []).filter((c) => !recNames.has(c.name)).map((c) => {
    const has = modelInstalled(c.name);
    return `<div class="mg-row">
      <div class="mg-info"><div class="mg-title">${esc(c.name)} <span class="tag">${esc(c.kind)}</span>${fitText(c.gb, c.min_gb)}</div>
        <div class="mg-sub">${c.gb ? String(c.gb).replace(".", KOMMA) + " GB · " : ""}${esc(c.hint)}</div></div>
      <div class="mg-actions">${has ? T('<span class="tag good">installiert ✓</span>')
        : T`<button class="btn" data-pull="${esc(c.name)}" ${pulling ? "disabled" : ""}>Herunterladen</button>`}</div></div>`;
  }).join("") : "";

  return T`<h2>Modelle</h2>
    ${active}
    ${recs.length ? T`<h3 class="form-section">Empfohlen für deinen PC</h3>
    <div class="explain" style="margin-bottom:8px">${!mem ? T("Grafikspeicher unbekannt – diese Modelle laufen auf den meisten Rechnern.")
      : mem.kind === "vram" ? T`Passend zu deiner Grafikkarte (${String(mem.gb).replace(".", KOMMA)} GB Grafikspeicher). ${why}`
      : mem.kind === "unified" ? T`Passend zu deinem gemeinsamen Speicher (rund ${String(mem.gb).replace(".", KOMMA)} GB für Modelle nutzbar). ${why}`
      : T("Keine eigene Grafikkarte erkannt – kleine Modelle, die auf dem Prozessor laufen, aber langsam.")}</div>
    <div class="mg-recs">${recHtml}</div>
    <div id="mgPull">${pullHtml()}</div>` : ""}
    <h3 class="form-section">Installiert</h3>
    <div class="mg-list">${installed}</div>
    ${S.backend.name === "ollama" ? T`
    <details class="mg-more"><summary>Weitere Modelle herunterladen</summary>
      ${recs.length ? "" : `<div id="mgPull">${pullHtml()}</div>`}
      <div class="mg-pullrow"><input id="mgName" aria-label="Modellname" placeholder="Beliebiges Ollama-Modell, z. B. qwen3.5:9b" ${pulling ? "disabled" : ""}>
        <button class="btn primary" id="mgPullBtn" ${pulling ? "disabled" : ""}>Herunterladen</button></div>
      <div class="explain">Namen findest du unter ollama.com/library. Mit dem Modellvergleich (Messwerte &amp; Vergleich) prüfst du, welches Modell deine Aufgaben am besten löst.</div>
      <div class="mg-list">${catalog}</div>
    </details>
    <details class="mg-more"><summary>☁ Cloud-Modelle von Ollama</summary>
      <div class="explain">Große Modelle wie Kimi, GLM oder Qwen3-Coder laufen auf den Servern von Ollama statt auf deinem Rechner –
        viel stärker als lokale Modelle, ohne Grafikspeicher. Dafür gehen deine Aufträge und die gelesenen Projektdateien an ollama.com.
        So geht's: in Ollama anmelden (Ollama-Programm oder <code>ollama signin</code>), dann unter „Weitere Modelle herunterladen“ den Namen mit <code>:cloud</code> eingeben,
        z. B. <code>kimi-k2.6:cloud</code> (dauert nur Sekunden). Ein kostenloses Konto hat Nutzungsgrenzen.</div>
      <div class="card-actions"><button class="btn" id="mgCloudList">Aktuelle Cloud-Modelle ansehen …</button></div>
    </details>` : T`<div class="explain">Modelle werden auf dem verbundenen Server verwaltet (${esc(st.openai_url)}).</div>`}
    <div class="modal-actions"><button class="btn" id="mgClose">Schließen</button></div>`;
}

const SUITE_SHORT = { standard: T("Kurztest"), sammlung: T("leicht"), schwer: T("mittel"), sehrschwer: T("schwer"), sprachen: T("Weitere Sprachen"), gross: T("großes Projekt"), ui5: "UI5", sqlscript: "SQLScript", abap: "ABAP" };

function measureLine(res) {
  return ["standard", "sammlung", "schwer", "sehrschwer", "sprachen", "ui5", "sqlscript", "abap", "gross"].filter((k) => res[k])
    .map((k) => `${SUITE_SHORT[k]} ${res[k].solved}/${res[k].attempts}`).join(" · ");
}

function measureHtml(c) {
  // Q3: Messwerte zur Empfehlung – eigene Messung zuerst, dann eigene Cloud-Gegenprobe, dann die des Entwicklers
  const own = (S.measured || {})[c.name], probe = c.probe && (S.measured || {})[c.probe];
  let src = "", line = "", title = "";
  if (own && measureLine(own)) { src = T("gemessen auf deinem PC"); line = measureLine(own); }
  else if (probe && measureLine(probe)) { src = T("deine Cloud-Gegenprobe"); line = measureLine(probe); title = T`Gemessen mit ${c.probe}; lokal (4-Bit) eher etwas schwächer.`; }
  else if (c.messung) { src = c.messung.quelle === "gemessen" ? T("Messung des Entwicklers") : T("Cloud-Gegenprobe des Entwicklers"); line = c.messung.text; title = c.messung.detail || ""; }
  if (!line) return "";
  return `<div class="mg-measure" title="${esc(title)}"><span class="tag">${esc(src)}</span> ${esc(line)}</div>`;
}

function recommendedModels() {
  // Welche Modelle zu welcher Speichergröße passen, steht im Katalog („fuer_gb“, ohne Grafikkarte „fuer_ram“). Ob sie schon installiert sind, spielt
  // keine Rolle: Sonst rückt ein schwächeres Modell nach und sieht wie die beste Wahl aus.
  const m = modelMem() || { kind: "vram", gb: 8 };        // unbekannt: Modelle, die auf den meisten Rechnern laufen
  const cat = (S.catalog || []).filter((c) => c.gb && !isCloudModel(c.name));
  const best = (a, b) => (b.tier || 0) - (a.tier || 0) || b.gb - a.gb;
  const feld = m.kind === "ram" ? "fuer_ram" : "fuer_gb";
  return cat.filter((c) => c[feld] && m.gb >= c[feld][0] && (c[feld][1] == null || m.gb < c[feld][1])).sort(best).slice(0, 3);
}

const isMeasured = (c) => !!(c.messung || measureLine((S.measured || {})[c.name] || {}));

function openModels() {
  refresh().then(() => {
    openModal(`<div id="mgBox">${modelsHtml()}</div>`);
    $("modalCard").classList.add("wide");
    bindModels();
  });
}

function rerenderModels() {
  const box = $("mgBox");
  if (!box || $("modal").hidden) return;
  const name = $("mgName") ? $("mgName").value : "";
  box.innerHTML = modelsHtml();
  if ($("mgName") && name) $("mgName").value = name;
  bindModels();
}

function bindModels() {
  const box = $("mgBox");
  if (!box) return;
  $("mgClose").onclick = closeModal;
  cloudNutzung.binden();
  box.querySelectorAll("[data-use]").forEach((b) => (b.onclick = () => switchModel(b.dataset.use)));
  box.querySelectorAll("[data-unload]").forEach((b) => (b.onclick = () => unloadModel(b.dataset.unload)));
  box.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
    const m = b.dataset.del;
    const info = S.models.find((x) => x.name === m);
    if (!confirm(T`${m} löschen?${info && info.size_gb ? T` Das gibt ${String(info.size_gb).replace(".", KOMMA)} GB frei.` : ""} Du kannst es später wieder herunterladen.`)) return;
    try { await api("/api/models/delete", { model: m }); toast(T`${m} gelöscht.`); await refresh(); rerenderModels(); } catch (e) { toast(e.message, 6000); }
  }));
  box.querySelectorAll("[data-pull]").forEach((b) => (b.onclick = () => startPull(b.dataset.pull)));
  box.querySelectorAll("[data-pulluse]").forEach((b) => (b.onclick = () => startPull(b.dataset.pulluse, true)));
  box.querySelectorAll("details.mg-more").forEach((d) => {
    const k = "aca.mg." + d.querySelector("summary").textContent;
    if (sessionStorage.getItem(k) === "1") d.open = true;
    d.ontoggle = () => sessionStorage.setItem(k, d.open ? "1" : "0");
  });
  if ($("mgPullBtn")) $("mgPullBtn").onclick = () => startPull($("mgName").value.trim());
  if ($("mgCloudList")) $("mgCloudList").onclick = () => openUrl("https://ollama.com/search?c=cloud");
  if ($("mgName")) $("mgName").onkeydown = (e) => { if (e.key === "Enter") startPull($("mgName").value.trim()); };
  if ($("mgCancel")) $("mgCancel").onclick = () => api("/api/pull/cancel", {}).catch((e) => toast(e.message));
  if ($("mgUnload")) $("mgUnload").onclick = () => unloadModel(S.settings.model);
  if ($("mgCtx")) $("mgCtx").onchange = async (e) => {
    const auto = e.target.value === "auto", n = auto ? 0 : +e.target.value;
    try { await api("/api/settings", isCloudModel(S.settings.model) ? { ctx_cloud: n } : auto ? { ctx_auto: true } : { num_ctx: n, ctx_auto: false }); await refresh(); rerenderModels(); } catch (er) { toast(er.message); }
  };
  if ($("mgFrei")) $("mgFrei").onchange = async (e) => {
    try { await api("/api/settings", { vram_frei: e.target.value === "auto" ? "auto" : +e.target.value }); await refresh(); rerenderModels(); } catch (er) { toast(er.message); }
  };
  if ($("mgThink")) $("mgThink").onchange = async (e) => {
    try { await api("/api/settings", { think: e.target.checked }); await refresh(); } catch (er) { toast(er.message); }
  };
}

async function unloadModel(m) {
  try { await api("/api/models/unload", { model: m }); await refresh(); rerenderModels(); } catch (e) { toast(e.message); }
}

async function startPull(name, use = false) {
  if (!name) return toast(T("Bitte einen Modellnamen eingeben."));
  if ((use || !S.settings.model) && !confirmCloud(name)) return;
  // Ein weiteres Modell nur herunterladen; das aktive bleibt – außer „Installieren & verwenden“ oder es gibt noch keins
  try { await api("/api/pull", { model: name, use: use || !S.settings.model }); await refresh(); rerenderModels(); } catch (e) { toast(e.message); }
}

function onPullForModels(ev) {
  if (!$("mgBox") || $("modal").hidden) return;
  const bar = $("mgBar");
  if (ev.done) {
    if (ev.cancelled) toast(T("Download abgebrochen."));
    else if (!ev.error) toast(T`${ev.model} ist installiert.`);
    refresh().then(rerenderModels);
  } else if (bar) {
    bar.style.width = ev.total ? `${(100 * ev.completed / ev.total).toFixed(1)}%` : "0%";
    $("mgPullText").textContent = `${ev.status}${ev.total ? T` · ${fmtGB(ev.completed)} von ${fmtGB(ev.total)}` : ""}`;
  } else {
    S.pulling = ev;
    rerenderModels();
  }
}


// ------------------------------------------------------------------ Umgebung (rechte Leiste)
const ENV_KEY = "aca.env", SYS_KEY = "aca.sys";
let envLive = [];               // geänderte Dateien des laufenden Auftrags
const envTurns = new Map();     // Auftrag -> Map(Pfad -> {added, removed, created, deleted, undone})
const envTexte = new Map();     // Auftrag -> erste Zeile, für die Ansicht einer Änderung
let envTurn = null;             // laufender oder letzter Auftrag; was davor war, steht eingeklappt darunter
let envTest = null;             // letztes Testergebnis {ok, summary}
let sysData = null, sysTimer = 0;
let envEdit = false;            // „Umgebung anpassen“ offen?
let envTodos = [];              // Plan des Modells (update_todos)
let envTodosAlt = false;        // … aus einem früheren Auftrag
const envProgs = new Map();     // laufende Programme im Hintergrund, aus allen Unterhaltungen
function setProgs(items) {
  envProgs.clear();
  for (const p of items || []) envProgs.set(p.key, p);
  progAbgleich();
}
// Endete ein Programm, während eine andere Unterhaltung offen war, steht im Chat noch „läuft“
function progAbgleich() {
  document.querySelectorAll(".step.prog").forEach((p) => {
    const b = p.querySelector(".prog-stop");
    if (!b || envProgs.has(p.dataset.key)) return;
    b.remove();
    p.querySelector(".step-icon").className = "step-icon ok";
    p.querySelector(".prog-label").innerHTML = T`Programm ${T("beendet")}: ${`<code>${esc(p.dataset.cmd || "")}</code>`}`;
  });
}
// Bereiche auf- und zuklappen; gemerkt wird nur, was vom Standard abweicht
const SEC_KEY = "aca.envsec", SEC_DEFAULT = { plan: true, bg: true, files: true, chat: true, proj: true, more: false, model: true, sys: true, frueher: false, altplan: false };
let envSec = {};
try { envSec = JSON.parse(prefs.get(SEC_KEY) || "{}") || {}; } catch (e) { /* Standard */ }
if (prefs.get(SYS_KEY) === "1") { envSec.sys = true; prefs.set(SEC_KEY, JSON.stringify(envSec)); prefs.del(SYS_KEY); }  // bis 0.21
const secOpen = (id) => (id in envSec ? !!envSec[id] : SEC_DEFAULT[id]);
function setSec(id, open) {
  envSec[id] = open;
  prefs.set(SEC_KEY, JSON.stringify(envSec));
  renderEnv();
  const b = $("envPanel").querySelector(`[data-sec="${id}"]`); if (b) b.focus();
  if (id === "sys") syncSysPolling();
}


function envOpen() { return !$("envPanel").hidden; }
function setEnvPanel(show, save = true) {
  envEdit = false;
  $("envPanel").hidden = !show;
  $("envBackdrop").hidden = !(show && eng(1100));
  document.body.classList.toggle("env-open", show);
  $("envBtn").classList.toggle("on", show);
  if (save) prefs.set(ENV_KEY, show ? "1" : "0");       // nur eine echte Wahl merken, nicht den App-Start
  if (show) { envLayout(); renderEnv(); }
  syncSysPolling();
}
// Zweite Stufe „Erweitert“ (Modell, Gedächtnis, System): eigene Spalte bzw. im schmalen Fenster darunter
const EXT_KEY = "aca.envext";
// Ohne eigene Wahl: beide Spalten offen, wenn neben dem Chat genug Platz ist
const ROOMY = window.innerWidth >= 1690;
const envGewollt = () => (prefs.get(ENV_KEY) ?? (ROOMY ? "1" : "0")) === "1";
const extOpen = () => (prefs.get(EXT_KEY) ?? (ROOMY ? "1" : "0")) === "1";
function setExt(show) {
  prefs.set(EXT_KEY, show ? "1" : "0");
  renderEnv(); syncSysPolling();
  const b = $("envExt"); if (b) b.focus();
}
// Zwei Spalten, sobald der Chat daneben noch seine volle Breite (820 px) behält – hängt auch an
// Seitenleiste links und Zoom, deshalb gemessen statt über eine feste Fensterbreite.
function envLayout() {
  const panel = $("envPanel"), side = document.querySelector(".sidebar");
  if (panel.hidden) return;
  const free = panel.parentElement.offsetWidth - (side ? side.offsetWidth : 0);
  panel.classList.toggle("wide", !envEdit && extOpen() && envLay.e.length > 0 && free - 600 >= 820);
}
new ResizeObserver(envLayout).observe(document.querySelector(".sidebar"));
window.addEventListener("resize", envLayout);
// Aufteilung der Bereiche: u = Umgebung, e = Erweitert, x = ausgeblendet; Reihenfolge wie in der Liste
const LAY_KEY = "aca.envlay";
const SEC_NAMES = { plan: "Plan", bg: T("Hintergrund"), files: T("Änderungen"), chat: T("Gedächtnis"), proj: T("Projekt"), model: T("Modell"), sys: "System" };
const LAY_GROUPS = { u: T("Umgebung"), e: T("Erweitert"), x: T("Ausgeblendet") };
const LAY_DEFAULT = { u: ["proj", "plan", "files", "bg"], e: ["model", "chat", "sys"], x: [] };
function cleanLay(raw) {
  const out = { u: [], e: [], x: [] }, seen = new Set();
  for (const g of Object.keys(out)) for (const id of Array.isArray((raw || {})[g]) ? raw[g] : []) if (Object.hasOwn(SEC_NAMES, id) && !seen.has(id)) { seen.add(id); out[g].push(id); }
  // Bereiche, die es beim Speichern noch nicht gab, an ihren Standardplatz
  for (const g of Object.keys(out)) for (const id of LAY_DEFAULT[g]) if (!seen.has(id)) out[g].push(id);
  return out;
}
let envLay = cleanLay(null);
try { envLay = cleanLay(JSON.parse(prefs.get(LAY_KEY) || "null")); } catch (e) { /* Standard */ }
function moveSec(id, group, index) {
  for (const g of Object.keys(envLay)) envLay[g] = envLay[g].filter((x) => x !== id);
  envLay[group].splice(index, 0, id);
  prefs.set(LAY_KEY, JSON.stringify(envLay));
  renderEnv(true); syncSysPolling();
}
function stepSec(id, dir) {                 // über die Grenze hinweg: in die nächste Gruppe
  const gs = Object.keys(envLay), g = gs.find((x) => envLay[x].includes(id)), i = envLay[g].indexOf(id), j = i + dir;
  if (j >= 0 && j < envLay[g].length) return moveSec(id, g, j);
  const to = gs[gs.indexOf(g) + dir];
  if (to) moveSec(id, to, dir > 0 ? 0 : envLay[to].length);
}
function renderEnvEdit() {
  $("envPanel").innerHTML = T`<div class="env-head"><b>Umgebung anpassen</b><button type="button" class="btn small primary" id="envDone">Fertig</button></div>
    <div class="env-edit">${Object.entries(LAY_GROUPS).map(([g, name]) => `<div class="env-egroup">${name}</div>${envLay[g].map((id) => T`<div class="env-erow">
      <span>${SEC_NAMES[id]}</span>
      <select data-place="${id}" aria-label="${SEC_NAMES[id]}: Platz">${Object.entries(LAY_GROUPS).map(([k, n]) => `<option value="${k}"${k === g ? " selected" : ""}>${n}</option>`).join("")}</select>
      <button type="button" class="icon-btn" data-step="${id}:-1" aria-label="${SEC_NAMES[id]} nach oben" title="Nach oben"${id === envLay.u[0] ? " disabled" : ""}>${ic("up")}</button>
      <button type="button" class="icon-btn" data-step="${id}:1" aria-label="${SEC_NAMES[id]} nach unten" title="Nach unten"${id === envLay.x[envLay.x.length - 1] ? " disabled" : ""}>${ic("down")}</button></div>`).join("") || T('<div class="env-help">leer</div>')}`).join("")}
    <button type="button" class="btn small ghost" id="envLayReset">Standard wiederherstellen</button></div>`;
  const p = $("envPanel");
  const focus = (sel) => { const b = p.querySelector(sel); if (b) b.focus(); };
  $("envDone").onclick = () => { envEdit = false; renderEnv(); syncSysPolling(); if ($("envEditBtn")) $("envEditBtn").focus(); };
  $("envLayReset").onclick = () => { envLay = cleanLay(null); envSec = {}; prefs.del(LAY_KEY); prefs.del(SEC_KEY); renderEnv(true); syncSysPolling(); };
  p.querySelectorAll("[data-place]").forEach((x) => (x.onchange = () => { moveSec(x.dataset.place, x.value, envLay[x.value].length); focus(`[data-place="${x.dataset.place}"]`); }));
  p.querySelectorAll("[data-step]").forEach((x) => (x.onclick = () => { const [id, d] = x.dataset.step.split(":"); stepSec(id, +d); focus(p.querySelector(`[data-step="${id}:${d}"]:not(:disabled)`) ? `[data-step="${id}:${d}"]` : `[data-place="${id}"]`); }));
}
const sysEnabled = () => !envEdit && secOpen("sys") && (envLay.u.includes("sys") || (extOpen() && envLay.e.includes("sys")));

function envReset() { envTurns.clear(); envTexte.clear(); envTurn = null; envLive = []; envTest = null; envTodos = []; envTodosAlt = false; renderEnv(); }

// Letztes Prüfergebnis, nach Art benannt. Aus einem früheren Auftrag: grau und mit Hinweis, es muss nicht mehr stimmen.
// „Danach geändert“ steht nur da, wenn die App es weiß: Nach reinem Hochladen gilt das Ergebnis weiter
function envTestHtml(e) {
  const what = CHECK_TEXT[e.kind || "tests"] || CHECK_TEXT.tests;
  const small = [e.summary && esc(e.summary), e.alt && (e.alt === "zurueck" ? T("galt vor dem Zurücknehmen") : e.geaendert ? T("aus einem früheren Auftrag, danach wurden Dateien geändert") : T("aus einem früheren Auftrag"))].filter(Boolean).join(" · ");
  return `<div class="env-test ${e.alt ? "alt" : e.ok ? "ok" : "bad"}">${ic(e.ok ? "check" : "x")} <span>${e.ok ? what.ok : what.bad}</span>${small ? `<small>${small}</small>` : ""}</div>`;
}

// Dateien mehrerer Aufträge zusammengezählt. Zurückgenommenes zählt nur, wenn von der Datei sonst nichts übrig ist
function envSumme(auftraege) {
  const out = new Map();
  for (const dateien of auftraege) for (const [path, f] of dateien) {
    const o = out.get(path);
    if (!o || (o.undone && !f.undone)) out.set(path, { ...f });
    else if (o.undone === f.undone) out.set(path, { added: o.added + f.added, removed: o.removed + f.removed, created: o.created || f.created, deleted: f.deleted, undone: o.undone });
  }
  return out;
}

// Klick auf eine Datei: was sich geändert hat, je Auftrag ein Abschnitt, der neueste zuerst
async function envDiffZeigen(path, frueher) {
  let teile = [...envTurns].filter(([t, d]) => (t !== envTurn) === frueher && d.has(path)).map(([t, d]) => ({ t, f: d.get(path) })).reverse();
  if (!frueher && envLive.length) {                      // Auftrag läuft: den jetzigen Stand holen, er kommt sonst erst am Ende
    try { teile = [{ t: envTurn, f: (await api("/api/changes/diff", { turn: envTurn, path })).file }]; } catch (e) { return toast(e.message); }
  }
  if (!teile.length) return;
  openModal(`<h2 class="env-dt">${esc(path)}</h2>` + teile.map(({ t, f }) => `<section class="env-diff">
      <div class="env-dk">${envTexte.get(t) ? `<span class="env-ell" title="${esc(envTexte.get(t))}">${T`Auftrag: ${esc(envTexte.get(t))}`}</span>` : ""}
        ${f.created ? T('<span class="badge">neu</span>') : ""}${f.deleted ? T('<span class="badge">gelöscht</span>') : ""}${f.undone ? T('<span class="badge">rückgängig</span>') : ""}
        <span class="fr-num">${plusMinus(f.added, f.removed)}</span></div>
      ${splitHunks(f.diff).map((h) => diffHtml(h, klar)).join("") || `<div class="set-help">${T("Kein Textunterschied zum Anzeigen.")}</div>`}</section>`).join("")
    + T`<div class="modal-foot card-actions"><button type="button" class="btn" id="envDiffZu">Schließen</button></div>`);
  $("modalCard").classList.add("wide");
  $("envDiffZu").onclick = closeModal;
}
const envFrueher = () => envSumme([...envTurns].filter(([t]) => t !== envTurn).map(([, d]) => d));

// Zurücksetzen trifft den Auftrag und alles, was später an denselben Dateien geschah
function envUndone(turn, files, undone) {
  let ab = !envTurns.has(turn);
  for (const [t, dateien] of envTurns) {
    ab = ab || t === turn;
    if (ab) for (const p of files || []) if (dateien.has(p)) dateien.get(p).undone = undone;
  }
}

function envOnEvent(ev) {
  if ((ev.type === "changes_live" || ev.type === "changes") && (ev.files || []).length && envTest && envTest.alt) envTest.geaendert = true;
  if (ev.type === "changes_live") {
    envLive = ev.files || [];           // Zwischenstand des laufenden Auftrags; „changes“ am Ende ersetzt ihn
  } else if (ev.type === "changes") {
    envLive = [];
    envTurns.set(ev.turn, new Map((ev.files || []).map((f) => [f.path, { added: f.added, removed: f.removed, created: f.created, deleted: f.deleted, undone: false, diff: f.diff }])));
  } else if (ev.type === "hunk_rejected") {
    const o = (envTurns.get(ev.turn) || new Map()).get(ev.path);
    if (o) Object.assign(o, { added: ev.file.added, removed: ev.file.removed, diff: ev.file.diff, undone: !!ev.file.reverted || (!ev.file.added && !ev.file.removed) });
    if (envTest) envTest.alt = "zurueck";
  } else if (ev.type === "undone" || ev.type === "checkpoint_restored") {
    if (envTest) envTest.alt = "zurueck";
    envUndone(ev.turn, ev.files, true);
  } else if (ev.type === "undone_zurueck") {
    envUndone(ev.turn, ev.files, false);
  } else if (ev.type === "verified" || ev.type === "testlauf") {      // von der App geprüft oder vom Modell gestartet
    envTest = { ok: ev.ok, summary: ev.summary, kind: ev.kind };
  } else if (ev.type === "todos") {
    envTodos = ev.items || [];
    envTodosAlt = false;
  } else if (ev.type === "programs") {
    S.anwendungen = ev.anwendungen || [];
    setProgs(ev.items);
  } else if (ev.type === "queue" || ev.type === "pull" || ev.type === "turn_start" || ev.type === "turn_end") {
    if (ev.type === "turn_start" && (ev.command || {}).name !== "compact") {      // Test und Plan gelten für den Auftrag davor
      envTurn = ev.turn;
      envTexte.set(ev.turn, String(ev.text || "").trim().split("\n")[0]);
      if (envTest) envTest.alt = envTest.alt || "frueher";
      envTodosAlt = true;
    }
    if (ev.type === "turn_end") envLive = [];
    // nur neu zeichnen (erst nach der Verarbeitung dieses Ereignisses)
    return void setTimeout(renderEnv);
  } else return;
  renderEnv();
}

const meter = (pct, warn = 85) => `<div class="meter"><div class="${pct >= warn ? "hot" : ""}" style="width:${Math.max(0, Math.min(100, pct || 0))}%"></div></div>`;
const de1 = (x) => (x == null ? "–" : String(Math.round(x * 10) / 10).replace(".", KOMMA));

function sysHtml() {
  const d = sysData;
  if (!d) return T`<div class="env-help">Messe …</div>`;
  const rows = [], ci = d.cpu_info || {}, ol = d.ollama;
  const row = (k, v, pct, hot, help, tip) => rows.push(`<div class="env-k"${tip ? ` title="${esc(tip)}"` : ""}>${k}</div><div class="env-v"${tip ? ` title="${esc(tip)}"` : ""}>${v}${pct == null ? "" : meter(pct, hot)}${help ? `<div class="env-help">${help}</div>` : ""}</div>`);
  row(T("Prozessor"), d.cpu == null ? T("misst …") : `${Math.round(d.cpu)} %${ci.ghz ? ` · ${de1(ci.ghz)} GHz` : ""}`, d.cpu, 85, "",
    T`${ci.name || T("Prozessor")}${ci.threads ? T` · ${ci.threads} Threads` : ""}\nDie Temperatur gibt Windows ohne Zusatzprogramm nicht zuverlässig heraus.`);
  if (d.ram) row(T("Arbeitsspeicher"), T`${de1(d.ram.used_gb)} von ${de1(d.ram.total_gb)} GB`, 100 * d.ram.used_gb / d.ram.total_gb, 90, ol ? T`davon Ollama ${de1(ol.ram_gb)} GB` : "",
    T`${de1(d.ram.total_gb - d.ram.used_gb)} GB frei`);
  const g = d.gpu;
  if (g) {
    row(T("Grafikkarte"), `${g.util == null ? "–" : Math.round(g.util) + " %"}${g.clock ? ` · ${g.clock < 1000 ? `${Math.round(g.clock)} MHz` : `${de1(g.clock / 1000)} GHz`}` : ""}`, g.util, 101, "", g.name || "");
    if (g.mem_total_gb) {
      const ld = S && S.settings.model ? loadedInfo(S.settings.model) : null;
      row(T("Grafikspeicher"), T`${de1(g.mem_used_gb)} von ${de1(g.mem_total_gb)} GB`, 100 * g.mem_used_gb / g.mem_total_gb, 95,
        ol && ol.vram_gb ? T`davon Ollama ${de1(ol.vram_gb)} GB` : ld && ld.size_vram ? T`davon Modell ${fmtGB(ld.size_vram)}` : "",
        T`${de1(Math.max(0, g.mem_total_gb - g.mem_used_gb))} GB frei`);
    }
    const fan = g.fan_rpm != null ? (g.fan_rpm ? T`Lüfter ${fmtNum(g.fan_rpm)} U/min` : T("Lüfter steht")) : g.fan_percent != null ? T`Lüfter ${Math.round(g.fan_percent)} %` : "";
    const hot = [g.hotspot ? T`heißeste Stelle ${g.hotspot} °C` : "", g.mem_temp ? T`Speicher ${g.mem_temp} °C` : ""].filter(Boolean).join(" · ");
    if (g.temp != null || g.power != null || fan) row(T("GPU-Zustand"), [g.temp != null ? `<span class="${g.temp >= 85 || g.hotspot >= 105 ? "warn" : ""}">${Math.round(g.temp)} °C</span>` : "", g.power != null ? `${Math.round(g.power)} W` : ""].filter(Boolean).join(" · ") || "–",
      null, 0, fan, hot);
  } else row(T("Grafikkarte"), T("keine Messwerte verfügbar"));
  if (d.disk) row(T("Festplatte"), T`<span class="${d.disk.free_gb < 30 ? "warn" : ""}">${fmtNum(d.disk.free_gb)} GB frei</span>`, null, 0, "", T`${d.disk.drive} – hier speichert Ollama die Modelle`);
  return `<div class="env-grid">${rows.join("")}</div>`;
}

// Bereich mit Überschrift zum Auf- und Zuklappen; „info“ steht zugeklappt (und kurz auch offen) rechts
function envSection(id, title, info, body, emptyTip = "") {
  if (emptyTip) return `<section class="env-sec"><div class="env-toggle empty" title="${esc(emptyTip)}"><span class="env-title">${title}</span><span class="env-info">${info}</span></div></section>`;
  const open = secOpen(id);
  return `<section class="env-sec${open ? " open" : ""}"><button type="button" class="env-toggle" data-sec="${id}" aria-expanded="${open}">
      ${ic("chevron", "env-chev")}<span class="env-title">${title}</span><span class="env-info">${info || ""}</span></button>
    ${open ? `<div class="env-body"${id === "sys" ? ' id="sysBox"' : ""}>${body()}</div>` : ""}</section>`;
}

function planHtml() {
  const mark = { done: ic("check"), in_progress: "▶", pending: "○" };
  return envTodos.length ? `<ul class="todo-list">${envTodos.map((i) => `<li class="${esc(i.status)}"><span class="todo-mark">${mark[i.status] || "○"}</span>${esc(i.text)}</li>`).join("")}</ul>${envTodosAlt && !planErledigt() ? `<div class="env-help">${T("aus einem früheren Auftrag")}</div>` : ""}` : "";
}
const envKlapp = (id, titel, info = "") => `<button type="button" class="env-more" data-sec="${id}" aria-expanded="${secOpen(id)}">${ic("chevron", "env-chev")}<span>${titel}</span><span class="env-info">${info}</span></button>`;
const planErledigt = () => envTodosAlt && envTodos.length > 0 && envTodos.every((i) => i.status === "done");

// Anwendungen der Plugins zum Projekt, z. B. das Dashboard von JSSDB: öffnen (startet sie, wenn nötig) und beenden
const appStart = new Set();     // warten gerade auf den Start
function envApps() {
  return (S.anwendungen || []).map((a) => {
    const wartet = appStart.has(a.id) || (a.key && !a.adresse);
    return `<div class="env-app"><div class="env-task">${ic("play")}<span><span class="env-tt">${esc(a.name)}</span><small>${wartet ? T("startet …") : a.key ? `${T("läuft")} · ${esc(a.adresse.replace(/^https?:\/\/|[/?#].*$/g, ""))}` : T("läuft nicht, startet beim Öffnen")}</small></span></div>
      <div class="card-actions"><button type="button" class="btn small" data-app-open="${esc(a.id)}"${wartet ? " disabled" : ""}>${ic("external")} ${esc(a.knopf)}</button>${a.key ? T`<button type="button" class="btn small" data-prog-stop="${esc(a.key)}" title="${esc(a.name)} beenden">${ic("stop")} Beenden</button>` : ""}</div></div>`;
  }).join("");
}
async function appOeffnen(id) {
  appStart.add(id); renderEnv(true);
  try { await api("/api/program/open", { anwendung: id }); } catch (e) { toast(e.message); }
  appStart.delete(id); renderEnv(true);
}

function bgItems() {
  const out = [...envProgs.values()].map((p) => ({ ic: "play", t: `<code>${esc(p.command || T("Programm"))}</code>`, sub: T("Programm läuft") + (p.projekt && S.project && p.projekt !== S.project.path.split(/[\\/]/).pop() ? ` · ${esc(p.projekt)}` : ""), btn: (p.adresse && !(S.anwendungen || []).some((a) => a.key === p.key) ? T`<button type="button" class="btn small ghost" data-prog-open="${esc(p.key)}" title="${esc(p.adresse)} im Browser öffnen">Öffnen</button>` : "") + T`<button type="button" class="btn small ghost" data-prog-stop="${esc(p.key)}">Beenden</button>` }));
  for (const q of queueItems) if (q.status !== "läuft") out.push({ ic: "list", t: esc(q.title), sub: queuePaused ? T("Warteschlange angehalten") : T("wartet in der Warteschlange") });
  const pl = S.pulling && !S.pulling.done && !S.pulling.error ? S.pulling : null;
  if (pl) out.push({ ic: "download", t: esc(pl.model || T("Modell")), sub: pl.total ? T`lädt · ${Math.round(100 * pl.completed / pl.total)} %` : T("wird geladen") });
  if (S.compare && S.compare.running) out.push({ ic: "chart", t: T("Modellvergleich"), sub: T("läuft") });
  return out;
}

function renderEnv(force) {
  if (!envOpen() || !S) return;
  // Beim Anpassen nicht bei jedem Ereignis neu zeichnen – sonst klappt die Auswahl mittendrin zu
  if (envEdit) { if (force || !$("envDone")) { envLayout(); renderEnvEdit(); } return; }
  const st = S.settings, p = S.project;
  const ld = st.model ? loadedInfo(st.model) : null;
  const m = S.models.find((x) => x.name === st.model);
  let proj = T`<div class="env-help">Kein Projekt geöffnet. Öffne den Ordner deines Programms, damit AI Code Assistant darin arbeiten kann.</div>
    <div class="card-actions"><button class="btn small" id="envOpenProj">${ic("folder")} Projekt öffnen …</button></div>`;
  if (p && p.free) {
    proj = T`<div class="env-help">Chat ohne Projekt. Für Fragen zu deinem Code oder um Dateien zu ändern, wähle ein Projekt.</div>
      <div class="card-actions"><button class="btn small" id="envOpenProj">${ic("folder")} Projekt öffnen …</button></div>`;
  } else if (p) {
    const g = p.git;
    proj = `<div class="env-name">${ic("folder")} ${esc(p.name)}</div>
      <div class="env-path" title="${esc(p.path)}"><bdi dir="ltr">${esc(p.path)}</bdi></div>${envApps()}
      <div class="env-grid">
        <div class="env-k">Git</div><div class="env-v">${!g && !p.indexed ? T("wird geprüft …") : g ? T`<button type="button" class="env-pick" id="envBranch" title="Zweig ${esc(g.branch || "?")} – wechseln">${ic("branch")} <span class="env-ell">${esc(g.branch || "?")}</span> ${ic("chevron")}</button>${`<div>${envLive.length ? T`<span class="warn">wird gerade geändert</span>` : g.changed ? T`<span class="warn">${g.changed} offene Änderung${g.changed === 1 ? "" : "en"}</span>` : T("sauber")}</div>`}${g.default_branch && g.branch && g.branch !== g.default_branch ? T`<div class="env-help">Nicht der Hauptzweig (${esc(g.default_branch)})</div>` : ""}` : p.git_karte && !p.git_karte.unterordner ? T`ausgeschaltet<div class="env-help">Die Git-Einstellungen des Ordners sind nicht freigegeben. <a href="#" id="envGitHint">Ansehen</a></div>` : T`kein Git<div class="env-help">Ohne Git gibt es keine Versionsgeschichte. „Rückgängig“ für Änderungen von AI Code Assistant funktioniert trotzdem.</div>`}</div>
        <div class="env-k">GitHub</div><div class="env-v">${envGhHtml()}</div>
      </div>${envGhActions()}
      <button type="button" class="env-more" data-sec="more" aria-expanded="${secOpen("more")}">${ic("chevron", "env-chev")}${secOpen("more") ? T("Weniger") : T("Dateien, Tests, Regeln …")}</button>
      ${secOpen("more") ? T`<div class="env-grid">
        <div class="env-k">Dateien</div><div class="env-v">${p.indexing ? T("wird eingelesen …") : fmtNum(p.files)}</div>
        <div class="env-k">Tests</div><div class="env-v">${p.test_command ? `<code>${esc(p.test_command)}</code>${/dotnet run --project "\.pruefungen/.test(p.test_command) ? T` · <a href="#" id="envXunit" title="Macht aus den bleibenden C#-Prüfungen ein xUnit-Testprojekt (lädt beim ersten Lauf die xUnit-Pakete von NuGet)">in xUnit umwandeln</a>` : ""}` : T`keine erkannt${p.free ? "" : T` · <a href="#" id="envMakeChecks">bleibende Prüfungen anlegen</a>`}`}${p.free ? "" : T` · <a href="#" id="envTestcmd">${p.test_eigen ? T("festgelegt, ändern") : T("festlegen")}</a>`}</div>
        ${g && g.last ? T`<div class="env-k">Letzter Commit</div><div class="env-v">${esc(g.last.subject)}<div class="env-help">${esc(g.last.hash)} · ${new Date(g.last.time * 1000).toLocaleString(LOCALE, { dateStyle: "short", timeStyle: "short" })}</div></div>` : ""}
        <div class="env-k">Regeln</div><div class="env-v">${p.rules ? T`${p.rules} Regel${p.rules === 1 ? "" : "n"}` : T("keine")} · <a href="#" id="envRules">${p.rules ? T("bearbeiten") : T("anlegen")}</a>${p.rules && p.rules_frei === false ? T`<div class="env-help"><span class="warn">Wartet auf deine Freigabe</span> · <a href="#" id="envTexte">ansehen</a></div>` : ""}${(p.rule_files || []).length ? T`<div class="env-help">Liest auch ${p.rule_files.map((f) => T`<code title="${f.cut ? T("zu lang – der Anfang geht ans Modell, den Rest liest es bei Bedarf nach") : T("geht vollständig ans Modell")}">${esc(f.name)}</code> (${fmtNum(f.chars)} Zeichen${f.cut ? T(", gekürzt") : ""})`).join(", ")}</div>` : ""}</div>
        ${p.free ? "" : T`<div class="env-k">Notizen</div><div class="env-v">${st.notizen === false ? T("ausgeschaltet") : p.notes ? fmtNum(p.notes) : T("keine")} · <a href="#" id="envNotizen">ansehen</a></div>`}
        ${p.free ? "" : T`<div class="env-k">Freigaben</div><div class="env-v">${(p.approvals || []).length ? T`<div class="env-approvals">${p.approvals.map((a) => T`<span class="env-approval"><code title="${esc(a)}">${esc(a)}</code><button class="icon-btn" data-approval="${esc(a)}" title="Freigabe löschen – danach fragt AI Code Assistant wieder nach">${ic("x")}</button></span>`).join("")}</div><div class="env-help">Diese Befehle laufen in diesem Projekt ohne Nachfrage.</div>` : T`keine<div class="env-help">„Immer erlauben“ bei einem Befehl merkt ihn sich hier.</div>`}</div>`}
        ${p.free ? "" : T`<div class="env-k">Automatische Befehle</div><div class="env-v">${p.hooks ? T`${p.hooks} Befehl${p.hooks === 1 ? "" : "e"}` : T("nichts")} · <a href="#" id="envHooks">${p.hooks ? T("bearbeiten") : T("einrichten")}</a></div>`}
        <div class="env-k">Skills</div><div class="env-v"><a href="#" id="envSkills">ansehen</a></div>
      </div>` : ""}
      ${g && g.changed ? T`<details class="env-details"><summary>Offene Änderungen</summary>${g.files.map((f) => `<div class="env-file">${esc(f)}</div>`).join("")}${g.changed > g.files.length ? T`<div class="env-help">… und ${g.changed - g.files.length} weitere</div>` : ""}</details>` : ""}`;
  }
  const tps = ctxLive ? ctxLive.tps : (S.session_stats || {}).last_tps;
  const model = st.model ? T`<div class="env-name">${ic("cpu")} ${esc(st.model)}</div>
    <div class="env-grid">
      <div class="env-k">Status</div><div class="env-v">${ld ? T`geladen${ld.gpu_percent != null || S.langsam ? ` · <span class="${S.langsam || ld.gpu_percent < 100 ? "warn" : "ok"}" title="${esc(gpuTitle(ld.gpu_percent, S.langsam))}">${gpuWord(ld.gpu_percent, S.langsam)}</span>` : ""}` : T("nicht geladen")}</div>
      <div class="env-k">Gedächtnis</div><div class="env-v" title="${esc(memTitle(ld && ld.context ? ld.context : st.num_ctx))}">${memLevel(ld && ld.context ? ld.context : st.num_ctx)} · ${fmtNum(ld && ld.context ? ld.context : st.num_ctx)} Token</div>
      ${m && (m.params || m.size_gb) ? T`<div class="env-k">Größe</div><div class="env-v">${[m.params, m.quant, m.size_gb ? de1(m.size_gb) + " GB" : ""].filter(Boolean).map(esc).join(" · ")}</div>` : ""}
      ${tps ? T`<div class="env-k">Tempo</div><div class="env-v" title="Schreibtempo beim letzten Schritt">${de1(tps)} Token/s</div>` : ""}
      ${m && (m.caps || []).includes("thinking") ? T`<div class="env-k">Gründlich</div><div class="env-v">${st.think !== false ? "an" : "aus"}</div>` : ""}
      <div class="env-k">Erlaubt</div><div class="env-v">${inProject() ? ACCESS[access()].t : T("Nur Chat")}</div>
    </div>` : T`<div class="env-help">Kein Modell ausgewählt.</div>`;
  const files = [...(envLive.length ? new Map(envLive.map((f) => [f.path, { ...f, undone: false }])) : envTurns.get(envTurn) || new Map())];
  const davor = [...envFrueher()], summe = (l, k) => l.reduce((n, [, f]) => n + (f.undone ? 0 : f[k]), 0);
  const anzahl = (l) => l.every(([, f]) => f.undone) ? T("zurückgenommen") : T`${l.length} Datei${l.length === 1 ? "" : "en"} ${plusMinus(summe(l, "added"), summe(l, "removed"))}`;
  const ss = S.session_stats;
  const cx = ctxState();
  const chat = `${cx.used ? T`<div class="env-v" title="${esc(MEM_TIP)}">${meter(cx.pct, 80)}
      <div class="env-help">${fmtNum(cx.used)} von ${fmtNum(cx.max)} Token belegt</div>
      ${cx.pct >= 80 ? T`<div class="env-help warn">Fast voll – ältere Teile des Verlaufs werden gekürzt. Für ein neues Thema besser einen neuen Chat beginnen.</div>` : ""}</div>`
      : T`<div class="env-help">Wird nach der ersten Antwort angezeigt.</div>`}
    ${ctxLive && ctxLive.calls ? T`<div class="env-grid" style="margin-top:8px"><div class="env-k">${busy ? T("Läuft gerade") : T("Letzter Auftrag")}</div><div class="env-v">${ctxLive.calls} Schritt${ctxLive.calls === 1 ? "" : "e"}<div class="env-help">${fmtNum(ctxLive.read)} Token gelesen · ${fmtNum(ctxLive.written)} geschrieben</div></div></div>` : ""}
    ${ss && (ss.turns > 1 || (ss.turns && !(ctxLive && ctxLive.calls))) ? T`<div class="env-grid" style="margin-top:8px">
      <div class="env-k">Aufgaben</div><div class="env-v">${fmtNum(ss.turns)}</div>
      <div class="env-k">Token</div><div class="env-v">${fmtNum(ss.prompt_tokens)} gelesen · ${fmtNum(ss.completion_tokens)} geschrieben</div>
      <div class="env-k">Zeit</div><div class="env-v">${fmtMs(ss.total_ms)}</div></div>` : ""}
    ${cloudNutzung.umgebung(ss)}`;
  const liste = (l, alt = "") => `<div class="env-files">${l.map(([path, f]) => `<button type="button" class="env-file env-klick${f.undone ? " undone" : ""}" data-envdiff="${esc(path)}" data-alt="${alt}" title="${esc(path)} – ${T("ansehen, was sich geändert hat")}">
      <span class="env-fname">${esc(path)}</span>${f.created ? T('<span class="badge">neu</span>') : ""}${f.undone ? T('<span class="badge">rückgängig</span>') : ""}
      ${plusMinus(f.added, f.removed)}</button>`).join("")}</div>`;
  const changed = `${files.length ? liste(files) : `<div class="env-help">${davor.length ? T("In diesem Auftrag noch nichts geändert.") : T("Noch keine Dateien geändert.")}</div>`}
    ${envTest ? envTestHtml(envTest) : ""}
    ${davor.length ? envKlapp("frueher", T("Frühere Aufträge"), anzahl(davor)) + (secOpen("frueher") ? liste(davor, "1") : "") : ""}`;
  const doneN = envTodos.filter((i) => i.status === "done").length, bg = bgItems();
  const panel = $("envPanel"), tops = [panel, ...panel.querySelectorAll(".env-col")].map((e) => e.scrollTop);
  const ext = extOpen() && envLay.e.length > 0;
  const build = {
    plan: () => envSection("plan", "Plan", envTodos.length ? T`${doneN} von ${envTodos.length}` : T("keiner"), () => planErledigt() ? envKlapp("altplan", T("Aus einem früheren Auftrag, erledigt")) + (secOpen("altplan") ? planHtml() : "") : planHtml(), envTodos.length ? "" : T("Bei größeren Aufträgen schreibt das Modell hier seine Schritte auf und hakt sie ab.")),
    bg: () => envSection("bg", T("Hintergrund"), bg.length ? String(bg.length) : T("nichts aktiv"), () => bg.map((x) => `<div class="env-task">${ic(x.ic)}<span><span class="env-tt">${x.t}</span><small>${x.sub}</small></span>${x.btn || ""}</div>`).join(""),
      bg.length ? "" : T("Laufende Programme, wartende Aufträge und Downloads erscheinen hier.")),
    files: () => envSection("files", T("Änderungen"), files.length ? anzahl(files) : envTest || davor.length ? "" : T("keine"), () => changed,
      files.length || davor.length || envTest ? "" : T("Dateien, die in diesem Chat geändert wurden, und das letzte Testergebnis.")),
    chat: () => envSection("chat", T("Gedächtnis"), cx.used ? `<span class="${cx.pct >= 80 ? "warn" : ""}">${Math.round(cx.pct)} %</span>` : T("leer"), () => chat),
    proj: () => envSection("proj", T("Projekt"), p && !p.free ? esc(p.git && !secOpen("proj") ? `${p.name} · ${p.git.branch || "?"}` : "") : T("ohne"), () => proj),
    model: () => envSection("model", T("Modell"), st.model ? `${esc(st.model.replace(/:latest$/, ""))}${tps ? T` · ${Math.round(tps)} Token/s` : ""}` : T("keins"), () => model),
    sys: () => envSection("sys", "System", "", sysHtml),
  };
  const names = envLay.e.map((id) => SEC_NAMES[id]).join(", ");
  panel.innerHTML = T`<div class="env-cols"><div class="env-col"><div class="env-head"><b>Umgebung</b>
      ${envLay.e.length ? T`<button type="button" class="env-ext${ext ? " on" : ""}" id="envExt" aria-expanded="${ext}" title="${names} ${ext ? T("ausblenden") : T("einblenden")}">Erweitert ${ic("chevron", "env-chev")}</button>` : ""}
      <button type="button" class="icon-btn" id="envEditBtn" title="Anpassen: Bereiche verschieben oder ausblenden" aria-label="Umgebung anpassen">${ic("settings")}</button>
      <button type="button" class="icon-btn" id="envClose" title="Umgebung ausblenden" aria-label="Umgebung ausblenden">${ic("x")}</button></div>`
    + (envLay.u.map((id) => build[id]()).join("") || T('<div class="env-body env-help">Hier ist nichts eingeblendet. Über das Zahnrad holst du Bereiche zurück.</div>')) + "</div>"
    + (!ext ? "" : T`<div class="env-col"><div class="env-head"><b>Erweitert</b><button type="button" class="icon-btn" id="extClose" title="Erweitert ausblenden" aria-label="Erweitert ausblenden">${ic("x")}</button></div>${envLay.e.map((id) => build[id]()).join("")}</div>`)
    + "</div>";
  envLayout();
  [panel, ...panel.querySelectorAll(".env-col")].forEach((e, i) => { e.scrollTop = tops[i] || 0; });
  panel.querySelectorAll("[data-sec]").forEach((b) => (b.onclick = () => setSec(b.dataset.sec, !secOpen(b.dataset.sec))));
  panel.querySelectorAll("[data-envdiff]").forEach((b) => (b.onclick = () => envDiffZeigen(b.dataset.envdiff, !!b.dataset.alt)));
  panel.querySelectorAll("[data-prog-stop]").forEach((b) => (b.onclick = async () => {
    b.disabled = true;
    try { await api("/api/program/stop", { key: b.dataset.progStop }); } catch (e) { toast(e.message); b.disabled = false; }
  }));
  panel.querySelectorAll("[data-prog-open]").forEach((b) => (b.onclick = () => api("/api/program/open", { key: b.dataset.progOpen }).catch((e) => toast(e.message))));
  panel.querySelectorAll("[data-app-open]").forEach((b) => (b.onclick = () => appOeffnen(b.dataset.appOpen)));
  $("envClose").onclick = () => setEnvPanel(false);
  if ($("envExt")) $("envExt").onclick = () => setExt(!extOpen());
  $("envEditBtn").onclick = () => { envEdit = true; envLayout(); renderEnv(true); syncSysPolling(); $("envDone").focus(); };
  if ($("extClose")) $("extClose").onclick = () => setExt(false);
  const eo = $("envOpenProj"); if (eo) eo.onclick = chooseFolder;
  const eb = $("envBranch"); if (eb) eb.onclick = (e) => { e.stopPropagation(); openBranchMenu(eb); };
  const gi = $("envGitHint"); if (gi) gi.onclick = (e) => { e.preventDefault(); gitHintShow = true; showChat(); renderGitHint(); };
  const er = $("envRules"); if (er) er.onclick = (e) => { e.preventDefault(); openRules(); };
  document.querySelectorAll("[data-approval]").forEach((b) => (b.onclick = () =>
    api("/api/approvals/remove", { entry: b.dataset.approval }).then(refresh).catch((e) => toast(e.message))));
  const en = $("envNotizen"); if (en) en.onclick = (e) => { e.preventDefault(); openNotizen(); };
  const es = $("envSkills"); if (es) es.onclick = (e) => { e.preventDefault(); openSettings("skills"); };
  const et = $("envTexte"); if (et) et.onclick = (e) => { e.preventDefault(); openProjekttexte(); };
  const tc = $("envTestcmd"); if (tc) tc.onclick = (e) => { e.preventDefault(); openTestbefehl(); };
  const eh = $("envHooks"); if (eh) eh.onclick = (e) => { e.preventDefault(); openHooks(); };
  const mc = $("envMakeChecks"); if (mc) mc.onclick = (e) => { e.preventDefault(); makePermanentChecks(); };
  const xu = $("envXunit"); if (xu) xu.onclick = async (e) => {
    e.preventDefault();
    if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
    try {
      const res = await api("/api/pruefungen/xunit", {});
      toast(T`Umgewandelt: ${res.files.join(", ")}. Die Prüfungen laufen jetzt mit dotnet test – auch im Test-Explorer von Visual Studio.`, 7000);
      refresh();
    } catch (err) { toast(err.message, 6000); }
  };
  $("envPanel").querySelectorAll("[data-gh]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); openGithub(b.dataset.gh); }));
  $("envPanel").querySelectorAll("[data-gh-pull]").forEach((b) => (b.onclick = () => ghRun(b, T("Hole …"), async () => {
    const r = await api("/api/git/pull", {});
    toast(r.result.updated ? T`Aktualisiert: ${r.result.count} Datei(en) geändert.` : T("Schon auf dem neuesten Stand."));
  })));
  prLinks.meldung($("envPanel").querySelector("[data-pr-nr]"), ghStatus().repo);
  $("envPanel").querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
}

function syncSysPolling() {
  clearInterval(sysTimer);
  sysTimer = 0;
  if (!envOpen() || !sysEnabled() || document.hidden) return;
  const tick = async () => {
    try { sysData = await api("/api/system"); } catch (e) { return; }
    const box = $("sysBox");
    if (box) box.innerHTML = sysHtml();
  };
  tick();
  sysTimer = setInterval(tick, 2500);
}
document.addEventListener("visibilitychange", syncSysPolling);

// ------------------------------------------------------------------ Kontextanzeige
let ctxLive = null;   // {used, max} vom letzten Modellaufruf
function ctxState() {
  const ss = S && S.session_stats;
  const used = ctxLive ? ctxLive.used : (ss && ss.ctx_used) || 0;
  // Es zählt das Gedächtnis, das jetzt gilt – nicht das beim letzten Schritt (vielleicht vor einem Neustart)
  const max = (S ? +S.settings.num_ctx : 0) || (ctxLive ? ctxLive.max : (ss && ss.ctx_max)) || 1;
  return { used, max, pct: Math.min(100, 100 * used / max) };
}
function renderCtxHint() {
  const h = $("ctxHint");
  if (!h) return;
  if (S) cloudNutzung.takt();
  const cx = ctxState();
  if (!cx.used) { h.textContent = ""; h.className = "ctx-hint"; return; }
  const pct = Math.round(cx.pct);
  h.innerHTML = T`<span class="ring" style="--p:${Math.min(100, pct)}"></span>Gedächtnis ${pct} %`;
  h.title = T`Gedächtnis zu ${pct} % belegt (${fmtNum(cx.used)} von ${fmtNum(cx.max)} Token beim letzten Schritt)`;
  h.className = "ctx-hint" + (cx.pct >= 80 ? " warn" : "");
}

// ------------------------------------------------------------------ Vorschlagsliste (C2: „/“-Befehle)
const sug = { items: [], sel: 0, pick: null, cmds: null, cmdsFor: null };
function suggestHide() { $("suggest").hidden = true; sug.items = []; sug.pick = null; }
function suggestShow(items, pick, footer) {
  const box = $("suggest");
  if (!items.length && !footer) return suggestHide();
  sug.items = items; sug.pick = pick; sug.sel = Math.min(sug.sel, Math.max(0, items.length - 1));
  box.innerHTML = items.map((it, i) => `<div class="sug-row${i === sug.sel ? " sel" : ""}" role="option" data-i="${i}" aria-selected="${i === sug.sel}">
      <span class="sug-name">${esc(it.label)}</span>${it.hint ? `<span class="sug-args">${esc(it.hint)}</span>` : ""}
      <span class="sug-desc" title="${esc(it.desc || "")}">${esc(it.desc || "")}</span>${it.badge ? `<span class="sug-badge${it.plugin ? " plugin" : ""}">${esc(it.badge)}</span>` : ""}</div>`).join("")
    + (footer ? `<div class="sug-foot">${footer}</div>` : "");
  box.hidden = false;
  box.querySelectorAll(".sug-row").forEach((r) => {
    r.onmousedown = (e) => { e.preventDefault(); sug.sel = +r.dataset.i; suggestPick(); };
  });
  const ex = box.querySelector("[data-cmd-example]");
  if (ex) ex.onmousedown = (e) => {
    e.preventDefault();
    api("/api/commands/example", {}).then((r) => { sug.cmds = null; toast(T`Beispiel angelegt: ${r.path}`, 6000); suggestHide(); })
      .catch((err) => toast(err.message));
  };
  const s = box.querySelector(".sug-row.sel"); if (s) s.scrollIntoView({ block: "nearest" });
}
function suggestPick() {
  const it = sug.items[sug.sel];
  if (it && sug.pick) sug.pick(it);
  suggestHide();
}
function suggestKey(e) {
  if ($("suggest").hidden) return false;
  if (e.key === "Escape") { suggestHide(); e.preventDefault(); return true; }
  if (!sug.items.length) return false;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    sug.sel = (sug.sel + (e.key === "ArrowDown" ? 1 : sug.items.length - 1)) % sug.items.length;
    suggestShow(sug.items, sug.pick, $("suggest").querySelector(".sug-foot")?.innerHTML || "");
    return true;
  }
  if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") { e.preventDefault(); suggestPick(); return true; }
  return false;
}
const QUELLE = { projekt: T("Projekt"), eigene: T("eigener"), eingebaut: "", skill: "Skill" };
async function commandSuggest() {
  const inp = $("input");
  const m = /^\/([\wäöüÄÖÜß-]*)$/.exec(inp.value.slice(0, inp.selectionStart));
  if (!m || inp.value.includes("\n")) return suggestHide();
  const key = ((S && S.project && S.project.path) || "") + "|" + ((S && S.settings && S.settings.work_mode) || "");
  if (!sug.cmds || sug.cmdsFor !== key || inp.value === "/") {   // neu angelegte Befehlsdateien sofort sehen
    try { const r = await api("/api/commands", {}); sug.cmds = r.commands; sug.cmdsDir = r.dir; sug.cmdsFor = key; }
    catch { return suggestHide(); }
  }
  const q = m[1].toLowerCase();
  const items = sug.cmds.filter((c) => c.name.startsWith(q)).map((c) => ({
    label: "/" + c.name, hint: c.argumente, desc: c.beschreibung + (c.modus === "antwort" ? T(" · ändert nichts") : ""),
    badge: c.plugin ? T`Plugin: ${c.plugin}` : QUELLE[c.quelle] || "", plugin: !!c.plugin, name: c.name }));
  if (!items.length && q) return suggestHide();
  sug.sel = 0;
  const foot = sug.cmdsDir ? T`Eigene Befehle: Textdatei <code>${esc(sug.cmdsDir)}/name.md</code> im Projekt · <a href="#" data-cmd-example>Beispiel anlegen</a>` : "";
  suggestShow(items, (it) => { inp.value = `/${it.name} `; inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); autosize(); }, foot);
}

// C3: „@datei“ – Datei gezielt mitgeben; dazu andere Projekte und Unterhaltungen als Ziel einer Nachricht
let fileSugT = null;
function fileSuggest() {
  const inp = $("input");
  const before = inp.value.slice(0, inp.selectionStart);
  const m = /(^|[\s(„"'])@([\p{L}\p{N}_.\-\/\\]*)$/u.exec(before);
  if (!m || (lesen && S.sicht && S.sicht.project)) return false;       // Dateien kennt der Server nur vom offenen Projekt
  clearTimeout(fileSugT);
  fileSugT = setTimeout(async () => {
    let r;
    try { r = await api("/api/files/find", { q: m[2] }); } catch { return suggestHide(); }
    const ziele = (r.ziele || []).map(postVorschlag), max = ziele.length ? (m[2] ? 12 : 6) : 30;
    if (!r.files.length && !ziele.length) return suggestHide();
    sug.sel = 0;
    const dateien = r.files.slice(0, max).map((f) => {
      const i = f.lastIndexOf("/");
      return { label: "@" + f.slice(i + 1), desc: i > 0 ? f.slice(0, i + 1) : "", path: f };
    });
    // Fängt ein Dateiname so an, ist wohl die Datei gemeint, sonst das Projekt oder die Unterhaltung
    const zuerst = !ziele.length || dateien.some((d) => d.label.slice(1).toLowerCase().startsWith(m[2].toLowerCase()));
    suggestShow(zuerst ? [...dateien, ...ziele] : [...ziele, ...dateien], (it) => {
      const start = inp.selectionStart - m[2].length - 1;
      const after = inp.value.slice(inp.selectionStart);
      inp.value = inp.value.slice(0, start) + "@" + it.path + " " + after.replace(/^\S*/, "").replace(/^ /, "");
      const pos = start + it.path.length + 2;
      inp.focus(); inp.setSelectionRange(pos, pos); autosize();
    }, r.files.length >= max ? T("Weitertippen, um die Liste einzugrenzen") : "");
  }, 80);
  return true;
}

// ------------------------------------------------------------------ Ereignisse der Bedienelemente
$("input").addEventListener("input", autosize);
$("input").addEventListener("input", renderSteer);
$("input").addEventListener("input", () => { if (!fileSuggest()) commandSuggest(); });
$("input").addEventListener("blur", () => setTimeout(suggestHide, 150));
$("input").addEventListener("keydown", (e) => {
  if (suggestKey(e)) return;
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(true); }
});
$("sendBtn").onclick = () => send(false);
$("queueBtn").onclick = () => queueAdd();
$("attachBtn").onclick = () => $("fileInput").click();
$("fileInput").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
$("input").addEventListener("paste", (e) => {
  const files = [...(e.clipboardData ? e.clipboardData.files : [])];
  if (files.length) { e.preventDefault(); addFiles(files); }
});
let dragDepth = 0;
const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
document.addEventListener("dragenter", (e) => { if (!hasFiles(e) || $("composer").hidden) return; dragDepth++; $("dropZone").hidden = false; });
document.addEventListener("dragleave", (e) => { if (!hasFiles(e)) return; if (--dragDepth <= 0) { dragDepth = 0; $("dropZone").hidden = true; } });
document.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
document.addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault(); dragDepth = 0; $("dropZone").hidden = true;
  if (!$("composer").hidden) addFiles([...e.dataTransfer.files]);
});
fillIcons();
setBusy(false);
$("envBackdrop").onclick = () => setEnvPanel(false);
window.addEventListener("resize", () => {
  $("envBackdrop").hidden = !(envOpen() && eng(1100));
});
$("messages").addEventListener("click", (e) => {
  const a = e.target.closest("a[data-url]");
  if (a) { e.preventDefault(); openUrl(a.dataset.url); return; }
  const b = e.target.closest(".cb-copy");
  if (b) copyText(b.closest(".codeblock").querySelector("code").textContent, b);
});
$("chat").addEventListener("scroll", updateToBottom, { passive: true });
for (const e of ["wheel", "touchstart", "pointerdown", "keydown"])
  $("chat").addEventListener(e, () => { stayAtEnd = false; }, { passive: true, capture: true });
const chatSize = new ResizeObserver(() => { if (stayAtEnd && turns.size) scrollDown(); updateToBottom(); });   // die Startseite bleibt oben
chatSize.observe($("chat"));
chatSize.observe($("messages"));
$("toBottom").onclick = () => { $("chat").scrollTo({ top: $("chat").scrollHeight, behavior: "smooth" }); };
$("settingsBtn").onclick = () => S && openSettings();
$("modelBtn").onclick = (e) => {
  e.stopPropagation();
  if (!S) return;
  const open = $("modelMenu").hidden;
  closePops();
  if (open) {
    renderModelMenu();
    $("modelMenu").hidden = false;
    $("modelBtn").setAttribute("aria-expanded", "true");
    popAuf($("modelBtn"), $("modelMenu"));
  }
};
$("modelsBtn").onclick = () => S && openModels();
$("cloudHint").onclick = () => S && openModels();
function envGhHtml() {
  const st = ghStatus();
  if (!st.connected) return T`<button class="btn small" data-gh>GitHub verbinden</button>`;
  if (!st.remote) return T`nicht veröffentlicht<div><button class="btn small" data-gh>${ic("upload")} Veröffentlichen …</button></div>`;
  const state = [...ghOffen(st).map((x) => `<span class="warn">${x}</span>`), st.behind ? T`<span class="warn">↓ ${st.behind} neu</span>` : ""]
    .filter(Boolean).join(" · ") || T`<span class="ok">aktuell</span>`;
  const pr = prNow();
  return `${st.url ? `<a href="#" data-url="${esc(st.url)}">${esc(st.repo).replace("/", "/<wbr>")}</a>` : esc(st.remote)}<br>${state}${pr
    ? `<div data-pr-nr>${T`Pull-Request #${pr.number}`}: <a href="#" data-gh>${esc(prSum(pr) || (pr.running ? T("Prüfungen laufen") : pr.total ? T("nichts offen") : T("noch keine Prüfungen")))}</a></div>` : ""}`;
}
function envGhActions() {
  const st = ghStatus();
  if (!st.connected || !st.remote) return "";
  return T`<div class="env-gh-actions"><button class="btn small ${st.toUpload ? "primary" : ""}" data-gh="push" ${st.toUpload ? "" : "disabled"}>${ic("upload")} Hochladen …</button>
      <button class="btn small" data-gh-pull>${ic("download")} Holen</button></div>`;
}
$("envBtn").onclick = () => setEnvPanel(!envOpen());
$("sbClose").onclick = () => setSidebar(false);
$("sbOpen").onclick = () => setSidebar(true);
$("sbBackdrop").onclick = () => setSidebar(false);
$("sbSearch").oninput = (e) => { sbFilter = e.target.value; renderSidebar(); };
$("statsBtn").onclick = () => refresh().then(openStats);
$("newChatBtn").onclick = async () => {
  if (busy) return toast(T("Ein neuer Chat geht, sobald der laufende Auftrag fertig ist. Andere Unterhaltungen kannst du schon öffnen."), 6000);
  if (!S) return;
  if (view === "setup") {        // ohne Modell oder Projekt gibt es noch keinen Chat: sagen, was fehlt
    toast(!S.backend.running ? T("Zuerst muss der Modell-Server laufen. Die Schritte stehen hier.") : !S.settings.model ? T("Wähle zuerst ein Modell aus.") : T("Wähle zuerst ein Projekt aus oder chatte ohne Projekt."));
    if (S.backend.running && S.settings.model && !S.project) openProjMenu();
    return;
  }
  if (!S.project) return openProjMenu();
  try { await api("/api/new_chat", {}); resetChat(); await refresh(); $("input").focus(); } catch (e) { toast(e.message); }
};

setSidebar(prefs.get(SB_KEY) !== "0" && !eng(800));
setEnvPanel(envGewollt() && !eng(1100), false);
breiten();
new ResizeObserver(() => $("composer").classList.toggle("eng", $("composer").offsetWidth < 760)).observe($("composer"));
// Erst wenn auch geplant.js, eichung.js und die anderen geladen sind: refresh() ruft Funktionen daraus auf
document.addEventListener("DOMContentLoaded", () => { connectEvents(); refresh(); });
setInterval(() => { if (view === "chat" && (!busy || lesen)) refresh(); }, 15000);
