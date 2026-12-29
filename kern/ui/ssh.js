"use strict";
// Server per SSH: Seite in den Einstellungen und Rückfrage im Chat. Nutzt $, api, esc, toast, ic, fmtNum, klar und klarBox aus app.js erst zur Laufzeit.

const sshTeil = () => T`<div class="set-help">Hier trägst du deine eigenen Server ein. AICA erreicht nur Server aus dieser Liste. Status und Protokolle liest es dort
    <b>von selbst</b>. Vor allem anderen, etwa Installieren, Neustarten oder Kopieren, fragt es <b>jedes Mal</b>, auch bei „Alles ohne Nachfrage“.
    Was der Server ausgibt, steht danach in der Unterhaltung und geht bei einem Cloud-Modell auch an den Anbieter. Übliche Zugangsdaten verdeckt AICA vorher.</div>
  <div id="sshBox"><div class="set-help">Wird geladen …</div></div>`;

function sshFrage(ev) {
  const wo = `„${klar(ev.server)}“`;
  const kopf = ev.quelle ? T`Datei auf den Server ${wo} kopieren?` : ev.liest ? T`Auf dem Server ${wo} nachsehen?` : T`Befehl auf dem Server ${wo} ausführen?`;
  const groesse = (n) => n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${fmtNum(Math.round(n / 104857.6) / 10)} MB`;
  const was = ev.quelle
    ? T`<div style="margin-top:6px"><code>${klar(ev.quelle)}</code> (${groesse(ev.groesse)}) → <code>${klar(ev.nach)}</code></div>
      <div class="explain">${ev.ersetzt === null ? T("Dort gibt es diese Datei noch nicht.") : T`<b>Dort liegt schon eine Datei (${groesse(ev.ersetzt)}). Sie wird überschrieben.</b>`}</div>
      ${ev.verweis ? T`<div class="explain warn">${ic("alert")} Das Ziel ist eine Verknüpfung. Geändert wird die Datei dahinter: <code>${klar(ev.verweis)}</code></div>` : ""}
      ${ev.geheim ? T`<div class="explain warn">${ic("alert")} In dieser Datei stehen wahrscheinlich Zugangsdaten.</div>` : ""}`
    : klarBox(ev.command) + (ev.riskant ? `<div class="explain warn">${ic("alert")} <b>${klar(ev.riskant.charAt(0).toUpperCase() + ev.riskant.slice(1))}.</b></div>` : "");
  return T`<div class="card-title">${ic("server")} ${kopf}</div>${was}
    <div class="explain">${T`Angemeldet als <code>${klar(ev.ziel)}</code>.`} ${ev.liest ? "" : T("Auf dem Server kann AICA nichts rückgängig machen.")}</div>
    <div class="card-actions"><button class="btn${ev.riskant ? "" : " primary"}" data-a="ja">${ev.quelle ? T("Kopieren") : T("Ausführen")}</button>
    <button class="btn ${ev.riskant ? "primary" : "danger"}" data-a="nein">Ablehnen</button></div>`;
}

async function fillSsh() {
  const box = $("sshBox");
  let d;
  try { d = await api("/api/ssh"); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d) { box.innerHTML = T`<div class="set-help">Konnte nicht geladen werden.</div>`; return; }
  const karte = (s) => T`<div class="mcp-card" data-name="${esc(s.name)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-ssh-on ${s.enabled ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${s.fingerprint ? esc(s.system || "") : T`<span class="warn">Fingerabdruck noch nicht bestätigt</span>`}</span>
        <span class="mcp-acts"><button class="btn small" data-ssh-test>${s.fingerprint ? T("Testen") : T("Verbinden")}</button><button class="btn small" data-ssh-edit>Bearbeiten</button>
          <button class="btn small danger" data-ssh-del>Entfernen</button></span></div>
      <div class="mcp-cmd"><code>${esc(`${s.user}@${s.host}${s.port === 22 ? "" : ":" + s.port}`)}</code></div>
      <div class="set-help" data-ssh-msg></div></div>`;
  box.innerHTML = `${d.ssh ? "" : T`<div class="mcp-err">Auf diesem Rechner fehlt SSH. Windows: Einstellungen → System → Optionale Features → OpenSSH-Client. Linux: Paket openssh-client.</div>`}
    ${d.servers.map(karte).join("") || T`<div class="set-help">Noch kein Server eingetragen.</div>`}`
    + T`<details class="mcp-add" id="sshAdd"><summary>Server hinzufügen</summary>
      <div class="mcp-form">
        <label>Name <small>(so nennt ihn das Modell)</small><input class="set-input" id="sshName" placeholder="z. B. iobroker"></label>
        <label>Adresse<input class="set-input" id="sshHost" placeholder="z. B. 192.168.178.20" autocomplete="off"></label>
        <label>Port<input class="set-input" id="sshPort" inputmode="numeric" placeholder="22"></label>
        <label>Benutzer<input class="set-input" id="sshUser" autocomplete="off" placeholder="z. B. pi"></label>
        <label>Schlüsseldatei <small>(leer = Schlüssel von AICA, sonst dein üblicher)</small><input class="set-input" id="sshKey" autocomplete="off"></label>
        <div class="mcp-err" id="sshErr" hidden></div>
        <div class="card-actions"><button class="btn primary" id="sshSave">Speichern und verbinden</button></div>
      </div></details>
    <details class="mcp-add" id="sshKeyBox"><summary>Schlüssel für die Anmeldung</summary>
      <div class="set-help">Angemeldet wird nur mit einem SSH-Schlüssel, nie mit einem Passwort. AICA kann sich dafür einen eigenen anlegen. Er bleibt auf diesem Rechner,
        auf den Server kommt nur der öffentliche Teil.</div>
      ${d.schluessel ? T`<div class="set-help">Melde dich einmal selbst auf dem Server an und führe dort diesen Befehl aus:</div>
        <pre class="ssh-befehl" id="sshCmd">${esc(`mkdir -p ~/.ssh && chmod 700 ~/.ssh && echo '${d.schluessel}' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys`)}</pre>
        <div class="card-actions"><button class="btn" id="sshCopy">Befehl kopieren</button></div>`
      : T`<div class="card-actions"><button class="btn" id="sshMake">Schlüssel anlegen</button></div>`}</details>`;
  let alt = "";
  const meldung = (el, r) => { el.className = r.works ? "set-help db-ok" : "mcp-err"; el.textContent = (r.works ? "✓ " : "✗ ") + r.message; };
  const feld = (name) => [...box.querySelectorAll(".mcp-card")].find((c) => c.dataset.name === name)?.querySelector("[data-ssh-msg]");
  const versuch = async (el, fn) => { try { return await fn(); } catch (e) { meldung(el, { works: false, message: e.message }); return null; } };

  const testen = async (name) => {
    const m = feld(name);
    if (!m) return;
    m.className = "set-help"; m.textContent = T("Verbindung wird getestet …");
    const r = await versuch(m, () => api("/api/ssh/test", { name }));
    if (!r) return;
    await fillSsh();
    const neu = document.querySelector("#sshBox") && [...document.querySelectorAll("#sshBox .mcp-card")].find((c) => c.dataset.name === name);
    if (neu) meldung(neu.querySelector("[data-ssh-msg]"), r);
  };
  const abdruck = async (name) => {
    const m = feld(name);
    if (!m) return;
    m.className = "set-help"; m.textContent = T("Der Fingerabdruck wird geholt …");
    const r = await versuch(m, () => api("/api/ssh/look", { name }));
    if (!r) return;
    if (!r.works) { meldung(m, r); return; }
    if (r.bekannt) { testen(name); return; }
    m.className = "ssh-abdruck";
    m.innerHTML = T`${r.vorher ? T`<div class="mcp-err">Achtung: Bisher war hier ein anderer Schlüssel bestätigt (<code>${esc(r.vorher)}</code>). Bestätige nur, wenn der Server neu aufgesetzt wurde.</div>` : ""}
      <div>So meldet sich der Server: <code>${esc(r.fingerprint)}</code></div>
      <div class="set-help">Ist das wirklich deiner? Auf dem Server zeigt ihn dieser Befehl: <code>ssh-keygen -lf ${esc(r.datei)}</code></div>
      <div class="card-actions"><button class="btn primary" data-ssh-ja>Stimmt, bestätigen</button><button class="btn" data-ssh-nein>Abbrechen</button></div>`;
    m.querySelector("[data-ssh-nein]").onclick = () => { m.innerHTML = ""; };
    m.querySelector("[data-ssh-ja]").onclick = async () => { if (await versuch(m, () => api("/api/ssh/confirm", { name, fingerprint: r.fingerprint }))) testen(name); };
  };

  $("sshSave").onclick = async (e) => {
    const b = e.currentTarget, m = $("sshErr");
    m.hidden = true; b.disabled = true;
    try {
      const r = await api("/api/ssh/save", { old_name: alt, name: $("sshName").value.trim(), host: $("sshHost").value.trim(), port: $("sshPort").value.trim(),
        user: $("sshUser").value.trim(), key: $("sshKey").value.trim() });
      await fillSsh();
      sshVerbinden(r.name);
    } catch (er) { m.hidden = false; m.textContent = er.message; b.disabled = false; }
  };
  if ($("sshMake")) $("sshMake").onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { const r = await api("/api/ssh/key", {}); if (r.works === false) toast(r.message); } catch (er) { toast(er.message); }
    await fillSsh();
    if ($("sshKeyBox")) $("sshKeyBox").open = true;
  };
  if ($("sshCopy")) $("sshCopy").onclick = () => navigator.clipboard.writeText($("sshCmd").textContent).then(() => toast(T("Kopiert")), (er) => toast(er.message));
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const s = d.servers.find((x) => x.name === c.dataset.name);
    c.querySelector("[data-ssh-on]").onchange = (e) => api("/api/ssh/enable", { name: s.name, enabled: e.target.checked }).catch((er) => toast(er.message));
    c.querySelector("[data-ssh-del]").onclick = () => { if (confirm(T`Server „${s.name}“ aus AICA entfernen? Auf dem Server selbst ändert sich nichts.`)) api("/api/ssh/remove", { name: s.name }).then(fillSsh).catch((er) => toast(er.message)); };
    c.querySelector("[data-ssh-test]").onclick = () => abdruck(s.name);
    c.querySelector("[data-ssh-edit]").onclick = () => {
      alt = s.name; $("sshAdd").open = true; $("sshAdd").querySelector("summary").textContent = T`„${s.name}“ bearbeiten`;
      $("sshName").value = s.name; $("sshHost").value = s.host; $("sshPort").value = s.port; $("sshUser").value = s.user; $("sshKey").value = s.key;
      $("sshName").focus();
    };
  });
  sshVerbinden = abdruck;
}
let sshVerbinden = () => {};
