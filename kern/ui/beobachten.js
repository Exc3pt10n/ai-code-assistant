"use strict";
// Pull-Requests beobachten: Meldungen in der Unterhaltung, Liste in der Seitenleiste. Nutzt $, api, el, esc, ic, toast … aus app.js.
// Titel, Namen und Kommentare schreiben Fremde: immer durch esc().

let beo = { liste: [], verbunden: false };
const beoAktiv = () => beo.liste.filter((w) => !w.ende);

async function beoLaden() {
  try { beo = await api("/api/beobachten"); } catch (e) { return; }
  beoKnopf();
  if ($("beoBox") && !$("modal").hidden) beoListe();
  if ($("hubPr")) { $("hubPr")._html = null; prDraw(); }
}

function beoKnopf() {
  const n = beoAktiv().length;
  $("watchBtn").hidden = !beo.liste.length && !((S && S.github) || {}).token_set;
  $("watchDot").hidden = !n;
  $("watchDot").textContent = n;
}

// Eingabe wie „/watch 12“ oder „Beobachte PR 12“ → true, wenn sie erledigt ist. Der Server entscheidet, was gemeint ist.
async function beoBefehl(text) {
  if (text.length > 200 || !/^\/watch(\s|$)|\b(pr|pull|beobachte|überwache|watch|monitor)\b/i.test(text)) return false;
  let r;
  try { r = await api("/api/beobachten/befehl", { text }); } catch (e) { toast(e.message, 8000); return "fehler"; }
  if (!r.tun) return false;
  if (r.tun === "liste") openWatched();
  if (r.tun === "stop") toast(T`Pull-Request #${r.number} wird nicht mehr beobachtet.`);
  return r.tun;
}

// Aus dem Eingabefeld: nach einem Fehler bleibt der Text zum Verbessern stehen
async function beoEingabe(text) {
  const r = await beoBefehl(text);
  if (r && r !== "fehler" && $("input").value.trim() === text) { $("input").value = ""; autosize(); renderSteer(); }
  return !!r;
}

const beoOrt = (w) => `${esc(w.repo)}#${w.number}`;

function beoStand(w) {
  const s = w.stand || {}, ende = { merged: T("zusammengeführt"), closed: T("geschlossen"), weg: T("nicht mehr erreichbar"), beendet: T("Beobachtung beendet") };
  if (w.ende) return ende[w.ende] || "";
  return [s.rot ? prCount(s.rot, T("rote Prüfung"), T("rote Prüfungen")) : "",
    s.laeuft ? T("Prüfungen laufen noch") : "",
    s.wartet ? T("Prüfungen warten auf Freigabe") : "",
    !s.rot && !s.laeuft && !s.wartet ? (s.gruen ? (s.abgebrochen ? T("Prüfungen beendet") : T("Prüfungen grün")) : T("noch keine Prüfungen")) : "",
    s.konflikt ? T("Konflikt mit dem Zielzweig") : "", prCount(s.kommentare, T("Kommentar"), T("Kommentare"))].filter(Boolean).join(" · ");
}

// ---------- Meldung in der Unterhaltung
function beoPunkt(p) {
  const zeile = (icon, cls, text, mehr = "") => `<div class="gh-state ${cls}">${ic(icon)} <div>${text}${mehr}</div></div>`;
  const items = () => beoGruppen(p.items).map((g) => (g.length > 1 ? beoGruppe(g) : beoItem(g[0]))).join("") + (p.mehr ? T`<div class="form-help">… und ${p.mehr} weitere auf GitHub</div>` : "");
  const von = p.von ? T` von @${esc(p.von)}` : "";
  switch (p.art) {
    case "gruen": return p.abgebrochen ? zeile("info", "", T`Prüfungen beendet: ${p.n} grün, ${p.abgebrochen} abgebrochen.`)
      : zeile("check", "ok", p.n === 1 ? T("Die Prüfung ist grün.") : T`Alle ${p.n} Prüfungen sind grün.`);
    case "rot": return !p.n ? zeile("info", "", T("Keine Prüfung ist mehr rot."), p.laeuft ? T(" Andere laufen noch.") : "") : zeile("alert", "warn", p.n === 1 ? T("Eine Prüfung ist rot.") : T`${p.n} Prüfungen sind rot.`, p.laeuft ? T(" Andere laufen noch.") : "") + items()
      + (p.selbst ? T`<div class="form-help">Das behebt AI Code Assistant von selbst, sobald alle Prüfungen fertig sind. Dafür muss diese Unterhaltung auf dem Zweig des Pull-Requests offen sein, ohne offene Änderungen und auf demselben Stand wie GitHub. Hochgeladen wird nichts.</div>` : "");
    case "selbst": return zeile("info", "", T("AI Code Assistant bessert jetzt von selbst nach. Hochgeladen wird nichts: Sieh dir das Ergebnis an und lade es dann hoch."));
    case "freigabe": return zeile("info", "", T("Prüfungen warten auf die Freigabe durch einen Betreuer des Repositorys. Erst danach laufen sie."));
    case "kommentar": return zeile("chat", "", p.n === 1 ? T("Neuer Kommentar") : T`${p.n} neue Kommentare`) + items();
    case "konflikt": return zeile("alert", "warn", T("Der Pull-Request lässt sich nicht mehr zusammenführen: Er steht im Konflikt mit dem Zielzweig."));
    case "merged": return zeile("check", "ok", T`Zusammengeführt${von}. Die Beobachtung ist beendet.`);
    case "closed": return zeile("info", "", T("Geschlossen, ohne zusammenzuführen. Die Beobachtung ist beendet."));
    case "beendet": return zeile("info", "", T("Die Beobachtung ist beendet. Der Stand hier wird nicht mehr aktualisiert."));
    case "weg": return zeile("alert", "warn", T("GitHub findet den Pull-Request nicht mehr, oder dein Konto hat keinen Zugriff mehr. Die Beobachtung ist beendet."));
  }
  return "";
}

// „Tests (22, ubuntu)“ und „Tests (24, macos)“ sind dieselbe Prüfung in mehreren Varianten: eine Zeile, je Variante ein Link
const beoVariante = (i) => (i.kind === "check" && /^(.+?) \((.+)\)$/.exec(i.title)) || null;
function beoGruppen(items) {
  const g = new Map();
  for (const i of items) {
    const v = beoVariante(i), k = v ? JSON.stringify([v[1], i.text || ""]) : i.id;
    g.set(k, [...(g.get(k) || []), i]);
  }
  return [...g.values()];
}
function beoGruppe(g) {
  const link = (i) => { const v = esc(beoVariante(i)[2]); return i.url ? `<a href="#" data-url="${esc(i.url)}">${v}</a>` : v; };
  return `<div class="pr-item bad">${ic("x")}<div><b>${esc(beoVariante(g[0])[1])}</b> <small>${T`${g.length} Varianten`}</small>
      ${g[0].text ? `<div class="pr-text">${esc(g[0].text)}</div>` : ""}<div class="pr-varianten">${g.map(link).join(" · ")}</div></div></div>`;
}

function beoItem(i) {
  const check = i.kind === "check";
  const note = check ? "" : [i.kind === "review" ? "Review" : "", { CHANGES_REQUESTED: T("verlangt Änderungen"), APPROVED: T("stimmt zu") }[i.state],
    i.bot ? T("Programm") : i.outsider ? T("gehört nicht zum Projekt") : ""].filter(Boolean).join(" · ");
  return T`<div class="pr-item${check ? " bad" : ""}">${ic(check ? "x" : "info")}<div><b>${esc(prName(i))}</b>${note ? ` <small>${esc(note)}</small>` : ""}
      ${i.text ? `<div class="pr-text">${esc(i.text)}</div>` : ""}</div>
    ${i.url ? `<span class="pr-acts"><a href="#" data-url="${esc(i.url)}">GitHub</a></span>` : ""}</div>`;
}

// Läuft ein Auftrag, warten neue Karten bis zu seinem Ende. Gesehen 29.12.2026: Während AICA am nächsten Pull-Request arbeitete,
// standen drei Karten zu den vorigen unter dem laufenden Schritt. Eine vorhandene Kachel zeigt den neuen Stand trotzdem sofort.
let beoWartend = [];
const beoEnde = (ev) => ev.punkte.some((p) => ["merged", "closed", "weg", "beendet"].includes(p.art));
const beoIstKachel = (ev) => !!ev.karte || ev.art === "start" || beoEnde(ev);
// Nur die Anzeige hat sich geändert, zum Beispiel laufen keine anderen Prüfungen mehr
const beoStill = (ev) => ev.art !== "start" && (ev.neu ? !ev.neu.length : ev.punkte.every((p) => p.still));
function beoZurueck(ev, da) {
  beoWartend.push(ev);
  if (ev.art !== "start" && !beoStill(ev) && Date.now() / 1000 - ev.zeit < 60) toast(da ? T`Neues zu Pull-Request #${ev.number}. Seine Kachel ist aktualisiert.`
    : T`Neues zu Pull-Request #${ev.number}. Die Karte erscheint, sobald der Auftrag fertig ist.`, 7000);
}

// Von mehreren Ständen je Pull-Request zählt nur der letzte. Steckte darunter etwas Neues, gilt auch er als neu.
function beoZusammenfassen(evs) {
  const letzte = new Map(), neu = new Set();
  for (const ev of evs) if (beoIstKachel(ev)) { letzte.set(ev.watch, ev); if (!beoStill(ev)) neu.add(ev.watch); }
  return evs.filter((ev) => !beoIstKachel(ev) || letzte.get(ev.watch) === ev)
    .map((ev) => (beoIstKachel(ev) && beoStill(ev) && neu.has(ev.watch) ? { ...ev, neu: ["stand"] } : ev));
}
function beoNachholen() {
  const evs = beoZusammenfassen(beoWartend);
  beoWartend = [];
  evs.forEach(onWatchEvent);
}

function onWatchEvent(ev) {
  if (ev.type === "beobachtung") { prAt = 0; prTick(); return beoLaden(); }        // die Seitenleiste soll dasselbe sagen
  // Je Pull-Request eine Kachel mit dem aktuellen Stand: Neues ersetzt sie und steht unten, sonst ändert sie sich an ihrem Platz
  const karten = [...$("messages").querySelectorAll(".pr-meldung")].filter((k) => k._watch === ev.watch);
  const kachel = beoIstKachel(ev), vorige = kachel && karten.filter((k) => k._kachel).pop(), still = beoStill(ev), warten = busy && !lesen;
  if (warten && !(vorige && still)) beoZurueck(ev, !!vorige);
  if (warten && !vorige) return;
  const empty = $("messages").querySelector(".empty"); if (empty) empty.remove();
  const ids = ev.punkte.flatMap((p) => (p.items || []).filter((i) => i.kind === "check" || i.text).filter((i) => i.state !== "APPROVED").map((i) => i.id));
  const ende = beoEnde(ev), offen = !ev.punkte.some((p) => ["rot", "gruen", "freigabe"].includes(p.art));
  if (ev.punkte.some((p) => p.art === "merged")) gemergtMerken(ev.number);       // uebergabe.js
  const c = el("div", "card pr-meldung");
  c._watch = ev.watch; c._kachel = kachel; c._ids = ids;
  c.innerHTML = T`<div class="card-title">${ic("eye")}<span>${kachel && !ende ? T`Pull-Request #${ev.number} wird beobachtet` : T`Pull-Request #${ev.number}`}</span>
      <time class="muted">${gpZeit(ev.zeit)}</time></div>
    <div class="explain">${esc(ev.title)} <span class="muted">· ${esc(ev.repo)}</span></div>
    ${kachel && !ende && offen ? T`<div class="explain">Stand jetzt: ${ev.stand.laeuft ? T("Prüfungen laufen noch") : T("noch keine Prüfungen")}.</div>` : ""}
    ${ev.punkte.map(beoPunkt).join("")}
    ${ev.art === "start" ? T`<div class="explain">Diese Kachel zeigt immer den aktuellen Stand, solange AI Code Assistant geöffnet ist. Verpasstes kommt nach dem nächsten Start.</div>` : ""}
    <div class="card-actions">${ev.mergen ? T`<button type="button" class="btn small primary" data-beo="mergen" title="Zeigt erst, was gemergt wird, und fragt dann noch einmal.">Mergen</button>` : ""}
      ${ids.length && !ende ? T`<button type="button" class="btn small primary" data-beo="fix" title="Macht daraus einen Auftrag im Chat. Hochgeladen wird nichts.">Beheben</button>` : ""}
      ${ev.url ? T`<button type="button" class="btn small" data-url="${esc(ev.url)}">${ic("external")} Auf GitHub ansehen</button>` : ""}
      ${kachel && !ende ? T`<button type="button" class="btn ghost small" data-beo="stop">Beobachtung beenden</button>` : ""}</div>`;
  prLinks.meldung(c.querySelector(".card-title span"), ev.repo);
  c.querySelectorAll("[data-url]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openUrl(a.dataset.url); }));
  const on = (k, fn) => { const b = c.querySelector(`[data-beo="${k}"]`); if (b) b.onclick = () => fn(b); };
  on("mergen", (b) => beoMergen(ev, c, b));
  on("fix", (b) => beoFix(ev.watch, c._ids, b));
  on("stop", (b) => api("/api/beobachten/stop", { id: ev.watch }).then(() => { b.remove(); toast(T`Pull-Request #${ev.number} wird nicht mehr beobachtet.`); }).catch((e) => toast(e.message)));
  if (kachel) karten.forEach((k) => (k._kachel ? k !== vorige && k.remove() : beoAbloesen(k)));
  if (vorige && (still || warten)) return vorige.replaceWith(c);
  if (vorige) vorige.remove();
  $("messages").appendChild(c);
  scrollDown();
}

// Erst zeigen, was gemergt wird (frisch von GitHub), dann genau diesen Stand mergen
async function beoMergen(ev, c, btn) {
  const alt = btn.innerHTML, akt = c.querySelector(".card-actions");
  btn.disabled = true; btn.textContent = T("Frage GitHub …");
  let m;
  try { m = await api("/api/beobachten/mergen", { id: ev.watch }); } catch (e) { toast(e.message, 9000); }
  btn.disabled = false; btn.innerHTML = alt;
  if (!m || !c.isConnected) return;
  const heikel = mergeHeikel(m);
  const f = el("div", "pr-mergen", `<b>${T`Pull-Request #${ev.number} mergen?`}</b>${mergeHtml(m)}
    <div class="card-actions"><button type="button" class="btn small${heikel ? "" : " primary"}" data-m="ja">${heikel ? T("Trotzdem mergen") : T("Jetzt mergen")}</button>
      <button type="button" class="btn small${heikel ? " primary" : ""}" data-m="nein">${T("Abbrechen")}</button></div>`);
  const [ja, nein] = f.querySelectorAll("[data-m]");
  nein.onclick = () => { f.remove(); akt.hidden = false; btn.focus(); };
  ja.onclick = async () => {
    ja.disabled = nein.disabled = true; ja.textContent = T("Mergt …");
    try {
      await api("/api/beobachten/mergen", { id: ev.watch, sha: m.sha, art: m.art });
      toast(T`Pull-Request #${ev.number} ist zusammengeführt.`);
      taskCheck.at = 0; checkMerged(); prTick(true);        // „Aufräumen“ und die Seitenleiste sofort, nicht erst in zwei Minuten
    } catch (e) { toast(e.message, 9000); if (f.isConnected) nein.onclick(); }
  };
  akt.hidden = true;
  c.appendChild(f);
  nein.focus({ preventScroll: true });
  f.scrollIntoView({ block: "nearest" });
}

// Ältere Karten nennen überholte Prüfungen: „Beheben“ steht dort nur noch, wenn es auch um Kommentare geht
function beoAbloesen(c) {
  c._ids = c._ids.filter((id) => !/^[ks]\d+$/.test(id));
  const b = c.querySelector('[data-beo="fix"]');
  if (b && !c._ids.length) b.remove();
}

// Wie „Beheben“ in der Leiste: Der Server stellt den Auftrag zusammen, alles Fremde steht im Anhang.
async function beoFix(id, ids, btn) {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  const alt = btn.innerHTML;
  btn.disabled = true; btn.textContent = T("Hole Protokoll …");
  try {
    const r = await api("/api/beobachten/auftrag", { id, ids });
    if (await sendText(r.text, [r.attachment.id])) {
      await api("/api/beobachten/gesehen", { id, ids: r.ids });
      if (r.rest) toast(T`${r.ids.length} Punkte sind beauftragt, ${r.rest} weitere nicht. Für sie danach noch einmal „Beheben“ wählen.`, 7000);
    }
  } catch (e) { toast(e.message, 9000); }
  btn.disabled = false; btn.innerHTML = alt;
}

// ---------- Liste
function beoKarte(w) {
  return T`<div class="mcp-card" data-beo-id="${esc(w.id)}">
    <div class="mcp-head"><b>${beoOrt(w)}</b> <span class="muted">${esc(w.title)}</span></div>
    <div class="set-help">${esc(beoStand(w))}</div>
    ${w.fehler && !w.ende ? T`<div class="mcp-err">${esc(w.fehler)} Es wird weiter versucht.</div>` : ""}
    <div class="set-help">${w.ende ? T`beendet ${gpZeit(w.ende_zeit)}` : T`zuletzt geprüft ${gpZeit(w.geprueft)}`}</div>
    <div class="card-actions">
      ${w.url ? T`<button class="btn small" data-act="url">Auf GitHub ansehen</button>` : ""}
      ${w.sid ? T`<button class="btn small" data-act="chat">Unterhaltung öffnen</button>` : ""}
      ${w.ende ? T`<button class="btn small" data-act="entfernen">Aus der Liste nehmen</button>`
        : T`<button class="btn small" data-act="jetzt">Jetzt prüfen</button><button class="btn small danger" data-act="stop">Beobachtung beenden</button>`}
    </div></div>`;
}

function beoListe() {
  const box = $("beoList"), aktiv = beoAktiv(), erledigt = beo.liste.filter((w) => w.ende);
  const offen = !!box.querySelector("details[open]");          // beim Neuzeichnen offen lassen, was der Nutzer aufgeklappt hat
  box.innerHTML = (aktiv.length ? aktiv.map(beoKarte).join("")
    : `<div class="gp-empty">${erledigt.length ? T("Zurzeit wird kein Pull-Request beobachtet.") : T("Noch kein Pull-Request in der Liste.")}</div>`)
    + (erledigt.length ? T`<details class="mg-more"${offen ? " open" : ""}><summary>Erledigte (${erledigt.length})</summary>${erledigt.map(beoKarte).join("")}</details>` : "");
  box.querySelectorAll("[data-beo-id]").forEach((c) => {
    const w = beo.liste.find((x) => x.id === c.dataset.beoId);
    c.querySelectorAll("[data-act]").forEach((b) => (b.onclick = async () => {
      const a = b.dataset.act;
      if (a === "url") return openUrl(w.url);
      if (a === "chat") { closeModal(); return openSession(w.sid); }
      b.disabled = true;
      try { beo = await api("/api/beobachten/" + a, { id: w.id }); } catch (e) { toast(e.message, 7000); }
      beoLaden();
    }));
  });
}

async function openWatched() {
  await beoLaden();
  openModal(T`<div id="beoBox"><h2>Beobachtete Pull-Requests</h2>
    <div class="set-help">AI Code Assistant meldet sich in der Unterhaltung, wenn Prüfungen fertig sind, Kommentare kommen oder der Pull-Request zusammengeführt wird.
      Das Beobachten braucht kein KI-Modell. Auf GitHub geändert wird nur etwas, wenn du „Mergen“ drückst und bestätigst. Es geht auch mit Pull-Requests in fremden Repositorys.</div>
    ${beo.verbunden ? "" : T`<div class="mcp-err">GitHub ist nicht verbunden: Einstellungen → Git und GitHub.</div>`}
    <div class="gh-connect"><input id="beoRef" class="set-input" spellcheck="false" aria-label="Nummer oder Adresse des Pull-Requests" placeholder="Nummer oder Adresse, z. B. 12">
      <button class="btn primary" id="beoStart">Beobachten</button></div>
    <div class="mcp-err" id="beoErr" role="alert"></div>
    <div id="beoList"></div>
    <div class="modal-actions"><button class="btn" id="beoClose">Schließen</button></div></div>`);
  beoListe();
  $("beoClose").onclick = closeModal;
  $("beoStart").onclick = async () => {
    const b = $("beoStart");
    b.disabled = true; $("beoErr").textContent = "";
    try { await beoStart($("beoRef").value); if ($("beoRef")) $("beoRef").value = ""; } catch (e) { if ($("beoErr")) $("beoErr").textContent = e.message; }
    b.disabled = false;
  };
  $("beoRef").onkeydown = (e) => { if (e.key === "Enter") $("beoStart").click(); };
}

async function beoStart(ref) {
  const r = await api("/api/beobachten/start", { ref });
  toast(T`Pull-Request #${r.number} wird beobachtet. Meldungen erscheinen in der geöffneten Unterhaltung.`, 6000);
  await beoLaden();
}

// Knopf im GitHub-Fenster neben dem Pull-Request des geöffneten Zweigs
const beoZu = (pr) => pr.url && beoAktiv().find((w) => w.url === pr.url);
const beoHubHtml = (pr) => beoZu(pr) ? T`<button type="button" class="btn ghost small" data-pr="unwatch">Beobachtung beenden</button>`
  : T`<button type="button" class="btn ghost small" data-pr="watch" title="Neues in dieser Unterhaltung melden, auch wenn ein anderes Projekt offen ist">Beobachten</button>`;
async function beoHub(pr, b) {
  const w = beoZu(pr);
  b.disabled = true;
  try { if (w) { beo = await api("/api/beobachten/stop", { id: w.id }); await beoLaden(); } else await beoStart(pr.url || String(pr.number)); }
  catch (e) { toast(e.message, 7000); b.disabled = false; }
}

$("watchBtn").onclick = openWatched;
beoLaden();
