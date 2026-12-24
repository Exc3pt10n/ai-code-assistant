"use strict";
// G6: Windows-Meldung, wenn ein Auftrag fertig ist. Die Meldung schickt der Server; er muss dafür nur wissen,
// ob dieses Fenster gerade vorn ist. Wird vor app.js geladen und nutzt dessen Helfer erst zur Laufzeit.
const meldung = (() => {
  const id = Math.random().toString(36).slice(2);
  let last = null;
  const report = (on) => {
    if (on === last) return;
    last = on;
    fetch("/api/fenster", { method: "POST", keepalive: true, body: JSON.stringify({ id, aktiv: on }),
      headers: { "X-Kern-Token": TOKEN, "Content-Type": "application/json" } }).catch(() => { last = null; });
  };
  const check = () => report(document.visibilityState === "visible" && document.hasFocus());
  window.addEventListener("focus", check);
  window.addEventListener("blur", check);
  document.addEventListener("visibilitychange", check);
  window.addEventListener("pagehide", () => report(false));
  window.addEventListener("load", check);

  return {
    html: (st) => T`<div class="set-label">Meldungen</div>
      <label class="set-toggle"><input type="checkbox" id="sNotify" ${S.notify_available && st.notify_done !== false ? "checked" : ""} ${S.notify_available ? "" : "disabled"}>
        <span><b>Windows-Meldung, wenn ein Auftrag fertig ist</b><small>Auch wenn eine Rückfrage auf dich wartet. Nur, solange das Fenster im Hintergrund ist. In der Meldung steht der Titel des Chats, sonst nichts aus deinem Projekt.${S.notify_available ? "" : T(" Nur unter Windows verfügbar.")}</small></span></label>`,
  };
})();
