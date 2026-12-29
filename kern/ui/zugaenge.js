"use strict";
// Anmeldedaten in den Einstellungen und die Rückfrage vor einer Anfrage damit. Das Passwort kommt nie vom Kern zurück.
// Nutzt $, api, esc, toast, ic, klar und openUrl aus app.js erst zur Laufzeit.

const zugaengeTeil = () => T`<div class="set-help">Hier trägst du Zugänge zu Websites und Schnittstellen ein, zum Beispiel zu deinem WordPress. Das Modell kann damit
    Inhalte lesen und ändern. <b>Es sieht nur Name und Adresse, nie das Passwort</b>: Die App setzt es selbst ein und schickt es nur an die eingetragene
    Adresse. Vor jeder Anfrage wirst du gefragt, auch bei „Alles ohne Nachfrage“.</div>
  <div id="zugangBox"><div class="set-help">Wird geladen …</div></div>`;

async function fillZugaenge() {
  const box = $("zugangBox");
  let d;
  try { d = await api("/api/logins"); } catch (e) { d = null; }
  if (!box || !box.isConnected) return;
  if (!d || d.error) { box.innerHTML = `<div class="mcp-err">${d ? esc(d.error) : T("Konnte nicht geladen werden.")}</div>`; return; }
  box.innerHTML = T`${d.logins.length ? d.logins.map((s) => T`<div class="mcp-card" data-name="${esc(s.name)}">
      <div class="mcp-head"><label class="mcp-on"><input type="checkbox" data-zu-on ${s.enabled ? "checked" : ""}> <b>${esc(s.name)}</b></label>
        <span class="mcp-state">${esc(s.label)}</span>
        <span class="mcp-acts"><button class="btn small" data-zu-test>Testen</button><button class="btn small" data-zu-edit>Bearbeiten</button>
          <button class="btn small danger" data-zu-del>Entfernen</button></span></div>
      <div class="mcp-cmd"><code>${esc(s.url)}</code>${s.user ? ` · ${esc(s.user)}` : ""}</div>
      ${s.password_ok ? "" : T`<div class="mcp-err">Das Passwort lässt sich hier nicht entschlüsseln – bitte neu eingeben.</div>`}
      <div class="set-help" role="status" data-zu-msg></div></div>`).join("") : T`<div class="set-help">Noch keine Anmeldedaten eingetragen.</div>`}
    <details class="mcp-add" id="zuAdd"><summary>Anmeldedaten hinzufügen</summary>
      <div class="mcp-form">
        <label>Art<select class="set-input" id="zuType">${d.types.map((t) => `<option value="${t.id}">${esc(t.label)}</option>`).join("")}</select></label>
        <label>Name <small>(so nennt sie das Modell)</small><input class="set-input" id="zuName" placeholder="z. B. mein_blog"></label>
        <label>Adresse<input class="set-input" id="zuUrl" inputmode="url" placeholder="https://…"></label>
        <label data-zu-user>Benutzer<input class="set-input" id="zuUser" autocomplete="off"></label>
        <label data-zu-header>Name der Kopfzeile<input class="set-input" id="zuHeader" placeholder="X-API-Key"></label>
        <div class="set-help" data-zu-wp>WordPress braucht dafür ein eigenes Anwendungspasswort. Dein normales Passwort bleibt geheim, und du kannst den Zugang in
          WordPress jederzeit widerrufen. <button class="btn small" type="button" id="zuWp">In WordPress anlegen</button></div>
        <label><span id="zuPassLabel"></span><input class="set-input" id="zuPass" type="password" autocomplete="new-password"></label>
        <div class="set-help">${d.encrypted ? T("Windows verschlüsselt das Passwort. Nur dein Windows-Konto auf diesem PC kann es wieder lesen.")
          : T("Auf diesem System liegt das Passwort unverschlüsselt im Datenordner. Die Datei kann nur dein Benutzerkonto lesen.")}</div>
        <div class="set-help" id="zuMsg" role="status"></div>
        <div class="card-actions"><button class="btn primary" id="zuSave">Speichern und testen</button></div>
      </div></details>`;
  let oldName = "";
  const sync = () => {
    const id = $("zuType").value, show = (sel, on) => box.querySelectorAll(sel).forEach((e) => { e.hidden = !on; });
    show("[data-zu-user]", id === "wordpress" || id === "basic"); show("[data-zu-header]", id === "kopfzeile"); show("[data-zu-wp]", id === "wordpress");
    $("zuPassLabel").textContent = id === "wordpress" ? T("Anwendungspasswort") : id === "basic" ? T("Passwort") : T("Schlüssel");
  };
  $("zuType").onchange = sync; sync();
  $("zuWp").onclick = () => {
    const url = $("zuUrl").value.trim().replace(/[?#].*$/, "").replace(/\/(wp-admin|wp-login\.php|wp-json)(\/.*)?$/, "").replace(/\/+$/, "");
    if (!/^https?:\/\/[^/]/i.test(url)) { toast(T("Bitte zuerst die Adresse deiner WordPress-Seite eintragen.")); $("zuUrl").focus(); return; }
    openUrl(url + "/wp-admin/authorize-application.php?app_name=AI%20Code%20Assistant");
  };
  const say = (el, r) => { if (el) { el.className = r.works ? "set-help db-ok" : "mcp-err"; el.textContent = (r.works ? "✓ " : "✗ ") + r.message; } };
  const karte = (name) => [...box.querySelectorAll(".mcp-card")].find((c) => c.dataset.name === name);
  $("zuSave").onclick = async (e) => {
    const m = $("zuMsg"), b = e.currentTarget;
    m.className = "set-help"; m.textContent = T("Anmeldung wird geprüft …"); b.disabled = true;
    try {
      const r = await api("/api/logins/save", { old_name: oldName, type: $("zuType").value, name: $("zuName").value.trim(), url: $("zuUrl").value.trim(),
        user: $("zuUser").value.trim(), header: $("zuHeader").value.trim(), password: $("zuPass").value });
      await fillZugaenge();
      toast(r.works ? T("Gespeichert") : T("Gespeichert, aber die Anmeldung klappt noch nicht"));
      const c = karte(r.name);
      if (c) say(c.querySelector("[data-zu-msg]"), r);
    } catch (er) { m.className = "mcp-err"; m.textContent = er.message; }
    b.disabled = false;
  };
  box.querySelectorAll(".mcp-card").forEach((c) => {
    const s = d.logins.find((x) => x.name === c.dataset.name), msg = c.querySelector("[data-zu-msg]");
    c.querySelector("[data-zu-on]").onchange = (e) => api("/api/logins/enable", { name: s.name, enabled: e.target.checked }).catch((er) => toast(er.message));
    c.querySelector("[data-zu-del]").onclick = () => {
      if (confirm(T`Anmeldedaten „${s.name}“ aus der App löschen? Auf der Website bleibt der Zugang bestehen, dort kannst du ihn widerrufen.`))
        api("/api/logins/remove", { name: s.name }).then(fillZugaenge).catch((er) => toast(er.message));
    };
    c.querySelector("[data-zu-test]").onclick = async (e) => {
      const b = e.currentTarget; b.disabled = true; msg.className = "set-help"; msg.textContent = T("Anmeldung wird geprüft …");
      try { say(msg, await api("/api/logins/test", { name: s.name })); } catch (er) { say(msg, { works: false, message: er.message }); }
      b.disabled = false;
    };
    c.querySelector("[data-zu-edit]").onclick = () => {
      oldName = s.name; $("zuAdd").open = true; $("zuAdd").querySelector("summary").textContent = T`„${s.name}“ bearbeiten`;
      $("zuType").value = s.type; $("zuName").value = s.name; $("zuUrl").value = s.url; $("zuUser").value = s.user; $("zuHeader").value = s.header;
      $("zuPass").value = ""; $("zuPass").placeholder = s.has_password ? T("gespeichert – leer lassen = unverändert") : "";
      sync(); $("zuName").focus();
    };
  });
  websiteSeiten(box, d.pages);         // erst nach den Knöpfen oben: gleiche Karten
}

// Rückfrage: Was genau geht wohin?
const zugangFrage = (ev) => {
  const liest = ev.method === "GET" || ev.method === "HEAD";
  return T`<div class="card-title">${ic("key")} AI Code Assistant möchte mit „${klar(ev.login)}“ ${liest ? T("etwas abrufen") : ev.file ? T("eine Datei hochladen") : ev.method === "DELETE" ? T("etwas löschen") : T("etwas ändern")}</div>
    <div style="margin-top:6px"><code>${klar(ev.method)} ${klar(ev.url)}</code></div>
    ${ev.file ? T`<div class="explain">Datei <b>${klar(ev.file)}</b> (${fmtSize(ev.size)}) wird hochgeladen${ev.body ? ":" : "."}</div>` : ""}
    ${ev.unlesbar ? T`<div class="explain warn">${ic("alert")} Den Inhalt dieser Datei kann die App nicht anzeigen. Erlaube das nur, wenn du die Datei kennst.</div>` : ""}
    ${ev.suche ? T`<div class="explain">Gesucht wird in allen Arten von Seiten und Beiträgen nach: <b>${klar(ev.suche)}</b></div>` : ""}
    ${ev.seiten ? T`<div class="explain">Abgerufen werden ${ev.seiten.length} Seiten:</div>${klarBox(ev.seiten.join("\n"))}` : ""}
    ${ev.bild ? `<img src="${esc(attUrl(ev.bild))}" alt="" style="max-width:100%;max-height:320px;margin-top:6px;border-radius:6px">` : ""}
    ${ev.body ? klarBox(ev.body) : ""}
    ${ev.heikel ? T`<div class="explain warn">${ic("alert")} Diese Adresse klingt danach, dass schon das Abrufen etwas ändert.</div>` : ""}
    <div class="explain">${liest ? T("Die App meldet sich mit deinen gespeicherten Daten an. Das Passwort bekommt das Modell nicht.")
      : T("<b>Das wirkt sofort auf dem Server, und die App kann es nicht rückgängig machen.</b> Das Passwort bekommt das Modell nicht.")} ${ev.cloud
      ? T("<b>Du nutzt ein Cloud-Modell: Die Antwort des Servers geht an den Anbieter.</b>") : T("Die Antwort des Servers geht an dein Modell und steht danach in der Unterhaltung.")}</div>
    <div class="card-actions"><button class="btn primary" data-a="ja">Erlauben</button>
    ${ev.immer ? `<button class="btn" data-a="immer">${ev.nur_pfad ? T`Nur diese Seite immer abrufen lassen: ${klar(ev.nur_pfad)} (bis zum Neustart)` : T`Abrufen mit „${klar(ev.login)}“ immer erlauben (bis zum Neustart)`}</button>` : ""}
    <button class="btn danger" data-a="nein">Ablehnen</button></div>`;
};
