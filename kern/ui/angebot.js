"use strict";
// Dateien, die das Modell im Chat anbietet: Karte mit „Speichern unter …“ und „Im Ordner zeigen“ (kern/angebot.py).
// Nutzt api, el, esc, ic, fmtSize, toast, TOKEN und sicht aus den anderen Skripten erst zur Laufzeit.

const angebot = (() => {
  // Im eigenen Fenster öffnet Python den Dialog, denn dort gibt es keine Downloads. Im Browser lädt er die Datei herunter.
  async function speichern(frage) {
    const fenster = window.pywebview && window.pywebview.api;
    if (fenster && fenster.save_file) {
      const r = await fenster.save_file(frage.id, frage.nr, frage.sicht);
      if (!r) return "";                                              // abgebrochen
      if (r.error) throw new Error(r.error);
      return T`Gespeichert: ${r.path}`;
    }
    await api("/api/angebot/pruefen", frage);                         // sonst lüde der Browser eine Fehlerseite herunter
    const a = el("a");
    a.href = `/api/angebot?id=${encodeURIComponent(frage.id)}&nr=${frage.nr}&sicht=${encodeURIComponent(frage.sicht)}&token=${encodeURIComponent(TOKEN)}`;
    a.download = "";
    document.body.appendChild(a);
    a.click();
    a.remove();
    return T("Der Browser lädt die Datei herunter.");
  }

  function zeile(ev, d, nr) {
    const z = el("div", "of-row");
    z.innerHTML = T`${ic("file")}<span class="of-meta"><span class="of-name">${esc(d.name)}</span>
      <span class="of-info">${d.path === d.name ? "" : esc(d.path) + " · "}${fmtSize(d.size || 0)}</span><span class="of-stand" role="status" hidden></span></span>
      <span class="of-acts"><button type="button" class="btn small primary" data-save>${ic("download")} Speichern unter …</button>
      <button type="button" class="btn small" data-show>${ic("folder")} Im Ordner zeigen</button></span>`;
    const stand = z.querySelector(".of-stand");
    const klick = (wahl, tun) => {
      const b = z.querySelector(wahl);
      b.onclick = async () => {
        b.disabled = true;
        try {
          const text = await tun({ id: ev.id, nr, sicht });
          if (text) { stand.textContent = text; stand.hidden = false; }
        } catch (e) { toast(e.message, 6000); }
        b.disabled = false;
      };
    };
    klick("[data-save]", speichern);
    klick("[data-show]", async (frage) => { await api("/api/angebot/zeigen", frage); });
    return z;
  }

  function karte(ev) {
    const c = el("div", "card offer"), n = ev.dateien.length;
    if (n > 1) c.innerHTML = `<div class="card-title">${T`${n} Dateien für dich`}</div>`;
    c.append(...ev.dateien.map((d, i) => zeile(ev, d, i)));
    return c;
  }

  return { karte };
})();
