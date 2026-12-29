"use strict";
// I2: Geplante Aufträge – Liste und Formular im Dialog. Nutzt $, api, el, esc, ic, toast … aus app.js.

const GP_TAGE = [T("Mo"), T("Di"), T("Mi"), T("Do"), T("Fr"), T("Sa"), T("So")];
let gp = null;            // letzter Stand vom Server

function gpZeit(sec) {
  const d = new Date(sec * 1000), uhr = d.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
  const tag = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((tag(d) - tag(new Date())) / 86400000);
  const wann = diff === 0 ? T("heute") : diff === 1 ? T("morgen") : diff === -1 ? T("gestern")
    : d.toLocaleDateString(LOCALE, { weekday: "short", day: "2-digit", month: "2-digit" });
  return T`${wann}, ${uhr} Uhr`;
}

const gpPlan = (j) => j.kind === "stunden" ? (j.hours === 1 ? T("jede Stunde") : T`alle ${j.hours} Stunden`)
  : j.kind === "einmal" ? T`einmal, ${j.time} bis ${j.until} Uhr`
  : j.kind === "taeglich" ? T`täglich um ${j.time} Uhr` : T`${j.days.map((d) => GP_TAGE[d]).join(", ")} um ${j.time} Uhr`;

// Bewusst ohne Farbe: Das bewertet die Tests, nicht die Lösung
const GP_TESTS = { belegt: T("Aussagekraft der Tests: hoch"), teilweise: T("Aussagekraft der Tests: mittel"), nicht: T("Aussagekraft der Tests: gering") };

// Morgenbericht: was ist herausgekommen, wie sicher ist das, was kann ich damit tun?
function gpBericht(l) {
  const vs = l.versuche || [], b = GP_TESTS[l.beweis];
  const min = (s) => (s < 90 ? T`${s} s` : T`${Math.round(s / 60)} min`);
  const zeile = (v) => T`<li>Versuch ${v.nr}: ${esc(v.status)}${GP_TESTS[v.beweis] ? ` · ${GP_TESTS[v.beweis]}` : ""} · ${min(v.sekunden)} · ${esc(v.modell)}${v.nr === l.gewaehlt ? T(" · <b>ausgewählt</b>") : ""} <button class="link-btn" data-gp-sid="${esc(v.sid)}">Ansehen</button></li>`;
  return `${b ? ` <span class="qr-st">${b}</span>` : ""}${vs.length > 1 ? `<ul class="gp-versuche">${vs.map(zeile).join("")}</ul>` : ""}
    ${b ? T`<div class="muted">Das bewertet nur die Tests, nicht ob die Lösung richtig ist. Bitte vor dem Übernehmen ansehen.</div>` : ""}
    ${vs.length > 1 && l.branch && l.gelungen === false ? T`<div class="muted">Kein Versuch ist ganz gelungen. Das ist der am weitesten gekommene.</div>` : ""}
    ${l.uebernommen ? `<div>${l.uebernommen === "zusammen" ? T("In deinen Projektordner übernommen.") : T("Übernommen: Dein Projekt steht jetzt auf diesem Zweig.")}</div>` : ""}
    ${l.verworfen ? T`<div class="muted">Verworfen (letzter Commit ${esc(l.verworfen)}).</div>` : ""}`;
}

function gpCard(j) {
  const l = j.last, st = j.running ? T`<span class="gp-dot">läuft …</span>`
    : j.verpasst ? T("verpasst – die App war in dieser Zeit nicht geöffnet oder beschäftigt")
    : !j.enabled ? (j.kind === "einmal" && l ? T("erledigt") : T("ausgeschaltet"))
    : j.waiting ? T("fällig – startet, sobald nichts anderes läuft")
    : j.next ? T`nächster Lauf ${gpZeit(j.next)}` : "";
  const cls = !l ? "" : l.status === "fertig" ? "fertig" : l.status === "läuft" ? "" : l.status === "fehler" || l.status === "pruefung_rot" ? "fehler" : "gestoppt";
  return `<div class="mcp-card gp-card" data-gp="${esc(j.id)}">
    <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-gp-on ${j.enabled ? "checked" : ""} ${j.running ? "disabled" : ""}> <b>${esc(j.title)}</b></label></div>
    <div class="set-help">${ic(j.mode === "zweig" ? "branch" : "folder")} ${esc(j.project_name)} · ${esc(gpPlan(j))} · ${j.mode === "zweig" ? T("auf eigenem Zweig") : T("nur lesen")}${j.versuche > 1 ? T` · bis zu ${j.versuche} Versuche` : ""}</div>
    ${j.missing ? T`<div class="mcp-err">Der Projektordner ist nicht mehr da: ${esc(j.project)}</div>` : ""}
    <div class="set-help">${st}</div>
    ${l && !j.running ? `<div class="gp-last"><span class="qr-st ${cls}">${esc(l.label)}</span> <span>${gpZeit(l.start)}${l.branch ? T` · Zweig <code>${esc(l.branch)}</code>` : ""}${l.text ? `<br>${esc(l.text)}` : ""}${l.note ? `<br><span class="muted">${esc(l.note)}</span>` : ""}${gpBericht(l)}</span></div>` : ""}
    <div class="card-actions">
      ${j.running ? T`<button class="btn small danger" data-gp-stop>Stoppen</button>` : T`<button class="btn small" data-gp-run>Jetzt ausführen</button>`}
      ${l && l.da && !j.running && !l.uebernommen ? T`<button class="btn small primary" data-gp-take>Übernehmen</button><button class="btn small" data-gp-drop>Verwerfen</button>` : ""}
      ${l && l.sid && !j.running ? T`<button class="btn small" data-gp-chat>Chat öffnen</button>` : ""}
      ${j.running ? "" : T`<button class="btn small" data-gp-edit>Bearbeiten</button><button class="btn small danger" data-gp-del>Löschen</button>`}
    </div></div>`;
}

async function openPlanned() {
  try { gp = await api("/api/geplant"); } catch (e) { return toast(e.message); }
  gpDot(gp.running);
  openModal(T`<div id="gpBox"><h2>Geplante Aufträge</h2>
    <div class="set-help">Aufträge, die von selbst laufen, solange AI Code Assistant geöffnet ist – zum Beispiel jede Nacht Tests und Prüfung.
      Jeder Lauf erscheint links als eigener Chat. Verpasste Zeiten werden einmal nachgeholt. Hochgeladen wird nie etwas.</div>
    ${gp.jobs.length ? gp.jobs.map(gpCard).join("") : T`<div class="gp-empty">Noch kein Auftrag geplant.</div>`}
    <div class="modal-actions"><button class="btn" id="gpClose">Schließen</button><button class="btn primary" id="gpNew">${ic("plus")} Neuer Auftrag</button></div></div>`);
  $("gpClose").onclick = closeModal;
  $("gpNew").onclick = () => gpForm();
  $("gpBox").querySelectorAll("[data-gp]").forEach((c) => {
    const j = gp.jobs.find((x) => x.id === c.dataset.gp);
    const on = (sel, fn) => { const b = c.querySelector(sel); if (b) b.onclick = fn; };
    const send = (path, body = {}) => api(path, { id: j.id, ...body }).then(openPlanned).catch((e) => { toast(e.message, 6000); openPlanned(); });
    c.querySelector("[data-gp-on]").onchange = (e) => send("/api/geplant/enable", { enabled: e.target.checked });
    on("[data-gp-run]", () => send("/api/geplant/run"));
    on("[data-gp-stop]", () => send("/api/geplant/stop"));
    on("[data-gp-take]", () => api("/api/geplant/uebernehmen", { id: j.id }).then((r) => {
      toast(r.art === "zusammen" ? T`Übernommen in den Zweig ${r.zweig}. Hochgeladen wurde nichts.` : T`Dein Projekt steht jetzt auf dem Zweig ${r.zweig}. Von dort kannst du einen Pull-Request erstellen.`, 7000);
      refresh(); openPlanned();
    }).catch((e) => toast(e.message, 8000)));
    on("[data-gp-drop]", () => { if (confirm(T`Ergebnis verwerfen? Der Zweig ${j.last.branch} wird gelöscht, der Chat bleibt.`)) send("/api/geplant/verwerfen"); });
    c.querySelectorAll("[data-gp-sid]").forEach((b) => (b.onclick = () => openSession(b.dataset.gpSid)));
    on("[data-gp-chat]", () => openSession(j.last.sid));
    on("[data-gp-edit]", () => gpForm(j));
    on("[data-gp-del]", () => { if (confirm(T`Geplanten Auftrag „${j.title}“ löschen? Bisherige Chats und Zweige bleiben erhalten.`)) send("/api/geplant/delete"); });
  });
}

function gpForm(j) {
  const v = j || { project: gp.project || gp.projects[0] || "", text: "", mode: "lesen", kind: "taeglich", time: "02:00", until: "06:00", versuche: 1, days: [0, 1, 2, 3, 4], hours: 6, enabled: true };
  const days = v.days && v.days.length ? v.days : [0, 1, 2, 3, 4];
  const radio = (val, t, d) => `<label class="set-option"><input type="radio" name="gpMode" value="${val}" ${v.mode === val ? "checked" : ""}><span><b>${t}</b><small>${d}</small></span></label>`;
  openModal(T`<div class="gp-form"><h2>${j ? T("Auftrag bearbeiten") : T("Neuer geplanter Auftrag")}</h2>
    <label>Was soll getan werden?<textarea class="set-input" id="gpText" rows="4" aria-describedby="gpTextErr" placeholder="z. B. Führe alle Tests aus und behebe, was fehlschlägt."></textarea></label>
    <div class="mcp-err" id="gpTextErr" role="alert"></div>
    <label>Projektordner<input class="set-input" id="gpProject" list="gpProjects" spellcheck="false"></label>
    <datalist id="gpProjects">${gp.projects.map((p) => `<option value="${esc(p)}">`).join("")}</datalist>
    <div class="set-label">Was darf der Auftrag?</div>
    <div class="set-options">
      ${radio("lesen", T("Nur lesen"), T("Liest das Projekt und schreibt eine Antwort. Ändert nichts und führt nichts aus, auch keine Tests, und geht nicht ins Internet."))}
      ${radio("zweig", T("Tests ausführen und ändern – auf eigenem Zweig"), T("Arbeitet in einer getrennten Kopie des letzten Commits. Die Änderungen landen auf einem eigenen Zweig, nicht in deinem Projektordner. Braucht Git."))}
    </div>
    <div class="set-help" id="gpRisk">Befehle laufen ohne Rückfrage mit deinen Benutzerrechten. Riskante Befehle, <code>git push</code> und bekannte Hochlade-Befehle werden abgelehnt. Befehle des Modells und Skripte des Projekts können trotzdem auf andere Ordner und das Netz zugreifen und dabei Daten verschicken. Unter Windows läuft alles mit dem Schreibschutz für andere Ordner. Wähle das nur für Projekte, denen du vertraust.</div>
    <div id="gpTriesBox"><div class="set-label">Versuche</div>
      <div class="gp-when"><select id="gpTries" class="set-input" aria-label="Versuche">${[1, 2, 3].map((n) => `<option value="${n}" ${n === (v.versuche || 1) ? "selected" : ""}>${n === 1 ? T("ein Versuch") : T`bis zu ${n} Versuche`}</option>`).join("")}</select></div>
      <div class="set-help">Ein weiterer Versuch beginnt frisch, wenn der vorige abbricht, seine Tests scheitern, er nichts ändert oder seine Tests auch ohne die Änderung bestehen. Sonst gilt der erste. Ob eine fertige Lösung richtig ist, erkennt die App nicht. Jeder Versuch dauert höchstens zwei Stunden.</div></div>
    <div class="set-label">Wann?</div>
    <div class="gp-when"><select id="gpKind" class="set-input" aria-label="Zeitplan">
        <option value="einmal">Einmal, in der nächsten Nacht</option><option value="taeglich">Täglich</option><option value="wochentage">An bestimmten Tagen</option><option value="stunden">Alle x Stunden</option></select>
      <span id="gpTimeBox">um <input type="time" id="gpTime" class="set-input" aria-label="Uhrzeit" value="${esc(v.time || "02:00")}"> Uhr</span>
      <span id="gpUntilBox">spätestens fertig um <input type="time" id="gpUntil" class="set-input" aria-label="Spätestens fertig um" value="${esc(v.until || "06:00")}"> Uhr</span>
      <span id="gpHoursBox">alle <input type="number" id="gpHours" class="set-input" aria-label="Stunden" min="1" max="168" value="${v.hours || 6}"> Stunden</span></div>
    <div class="gp-days" id="gpDays">${GP_TAGE.map((t, i) => `<label><input type="checkbox" value="${i}" ${days.includes(i) ? "checked" : ""}> ${t}</label>`).join("")}</div>
    <div class="mcp-err" id="gpErr" role="alert"></div>
    <div class="modal-actions"><button class="btn" id="gpBack">Abbrechen</button><button class="btn primary" id="gpSave">Speichern</button></div></div>`);
  $("gpText").value = v.text; $("gpProject").value = v.project; $("gpKind").value = v.kind;
  const mode = () => document.querySelector('input[name="gpMode"]:checked').value;
  const sync = () => {
    const k = $("gpKind").value;
    $("gpTimeBox").hidden = k === "stunden"; $("gpHoursBox").hidden = k !== "stunden"; $("gpUntilBox").hidden = k !== "einmal"; $("gpDays").hidden = k !== "wochentage";
    $("gpTriesBox").hidden = mode() !== "zweig";
    $("gpRisk").hidden = mode() !== "zweig";
    document.querySelectorAll('input[name="gpMode"]').forEach((r) => r.closest(".set-option").classList.toggle("on", r.checked));
  };
  $("gpKind").onchange = sync;
  document.querySelectorAll('input[name="gpMode"]').forEach((r) => (r.onchange = sync));
  sync(); $("gpText").focus();
  $("gpBack").onclick = openPlanned;
  $("gpSave").onclick = async () => {
    $("gpErr").textContent = "";
    $("gpTextErr").textContent = "";
    if (!$("gpText").value.trim()) {
      $("gpTextErr").textContent = T("Bitte beschreibe, was die App tun soll.");
      return $("gpText").focus();
    }
    try {
      await api("/api/geplant/save", { id: j ? j.id : "", text: $("gpText").value, project: $("gpProject").value, mode: mode(),
        kind: $("gpKind").value, time: $("gpTime").value, until: $("gpUntil").value, versuche: +$("gpTries").value, hours: +$("gpHours").value,
        enabled: v.enabled || $("gpKind").value === "einmal",
        days: [...document.querySelectorAll("#gpDays input:checked")].map((x) => +x.value) });
      openPlanned();
    } catch (e) { $("gpErr").textContent = e.message; }
  };
}

function gpDot(title) {
  $("plannedDot").hidden = !title;
  $("plannedBtn").title = title ? T`Läuft gerade: ${title}` : T("Aufträge zu festen Zeiten ausführen");
}

function onPlannedEvent(ev) {
  if (ev.type === "geplant") {
    gpDot(ev.running);
    if ($("gpBox") && !$("modal").hidden) openPlanned();       // offene Liste nachführen, ein Formular nicht
    return;
  }
  // Die Dateien liegen auf dem Zweig, nicht im Projektordner: „Rückgängig“ und „Ablehnen“ gibt es hier nicht
  if (ev.mode === "zweig") $("messages").querySelectorAll('[data-act="undo"]').forEach((b) => { b.closest(".card, .changes")?.classList.add("gp-fern"); b.remove(); });
  const c = el("div", "card queue-report");
  c.innerHTML = T`<div class="ch-head">${ic("list")}<span class="ch-title">Geplanter Auftrag: ${esc(ev.status)}</span></div>
    ${ev.versuche > 1 ? `<div class="explain">${ev.nr === ev.gewaehlt ? T`Versuch ${ev.nr} von ${ev.versuche}, dieser gilt.` : T`Versuch ${ev.nr} von ${ev.versuche}, nicht ausgewählt. Es gilt Versuch ${ev.gewaehlt}.`}</div>` : ""}
    <div class="explain">${ev.branch ? T`Die Änderungen liegen auf dem lokalen Zweig <code>${esc(ev.branch)}</code>${ev.commit ? ` (Commit <code>${esc(ev.commit)}</code>)` : ""}, ausgehend von <code>${esc(ev.base)}</code>. Dein Projektordner ist unverändert, hochgeladen wurde nichts. Zum Ansehen oben beim Projekt auf diesen Zweig wechseln.`
      : ev.mode === "zweig" && ev.versuche > 1 && ev.nr !== ev.gewaehlt ? T("Die Änderungen dieses Versuchs wurden verworfen.")
      : ev.mode === "zweig" ? T("Keine Änderungen – der Zweig wurde wieder entfernt.") : T("Nur gelesen, nichts geändert.")}${ev.note ? `<br>${esc(ev.note)}` : ""}</div>
    ${(ev.abgelehnt || []).length ? T`<div class="explain" style="margin-top:6px">Nicht erlaubt, weil niemand zustimmen konnte:<ul>${ev.abgelehnt.map((a) => `<li>${klar(a.schritt)} – ${klar(a.grund)}</li>`).join("")}${ev.mehr ? T`<li>… und ${ev.mehr} weitere</li>` : ""}</ul></div>` : ""}`;
  $("messages").appendChild(c);
}

$("plannedBtn").onclick = openPlanned;
api("/api/geplant").then((d) => gpDot(d.running)).catch(() => {});
