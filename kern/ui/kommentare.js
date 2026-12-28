"use strict";
// G5: Kommentare an Zeilen der Änderungsansicht. Zeile anklicken, Kommentar schreiben, mehrere sammeln und zusammen als
// ein Auftrag abschicken. Den Auftragstext baut der Server (zeilenkommentar.py) aus dem dann aktuellen Dateistand.
// Wird vor app.js geladen und nutzt dessen Helfer (el, esc, ic, api, toast …) erst zur Laufzeit.
const kommentare = (() => {
  // turn, path, side „neu“/„alt“, row = Nummer in der eigenen Änderungskarte, line = Nummer in der Datei jetzt,
  // hunk + k = Abschnitt und Zeile darin beim Kommentieren, gone = Abschnitt abgelehnt, draft = Feld noch offen
  let items = [], nr = 0, sending = false;
  const seen = new Set();                         // schon verrechnete Ablehnungen (der Verlauf wird auch wiederholt)
  const here = () => items.filter((c) => c.session === S?.session_id);
  const done = () => here().filter((c) => !c.draft);

  // Zeilen eines Abschnitts mit ihren Nummern: Kontext und „+“ zählen in der neuen Fassung, „−“ in der alten
  function rows(hunk) {
    const lines = hunk.split("\n"), m = /^@@ -(\d+),(\d+) \+(\d+),(\d+) @@/.exec(lines[0]);
    if (!m) return [];
    let a = +m[1] + (+m[2] ? 0 : 1), b = +m[3] + (+m[4] ? 0 : 1);
    return lines.map((l, k) => {
      if (!k) return null;
      if (l[0] === "-") return { k, side: "alt", line: a++, at: b, kind: "-" };
      if (l[0] === "+") return { k, side: "neu", line: b++, kind: "+" };
      a++;
      return { k, side: "neu", line: b++, kind: " " };
    });
  }

  // Abgelehnter Abschnitt: seine Zeilen verschwinden, alles darunter rückt um den Unterschied
  function abgelehnt(ev) {
    if (!ev.rid || !ev.hunk || seen.has(ev.rid)) return;
    seen.add(ev.rid);
    const rs = rows(ev.hunk).filter(Boolean);
    const add = rs.filter((r) => r.kind === "+"), del = rs.filter((r) => r.kind === "-");
    if (!add.length && !del.length) return;
    const from = add.length ? add[0].line : del[0].at, to = from + add.length, diff = del.length - add.length;
    const move = (n) => (n >= to ? n + diff : n), inside = (n) => n >= from && n < to;
    for (const c of here()) {
      if (c.path !== ev.path || c.gone) continue;
      const own = c.turn === ev.turn;
      if (c.side === "alt") {
        if (own && del.some((r) => r.line === c.row)) c.gone = true;
      } else if (own ? inside(c.row) : inside(c.line)) c.gone = true;
      else { c.line = move(c.line); if (own) c.row = move(c.row); }
    }
    for (const c of here()) if (c.gone && c.draft) c.draft = false;      // die Zeile mit dem Eingabefeld gibt es nicht mehr
    items = items.filter((c) => !c.gone || c.text.trim());
    render();
  }

  const where = (c) => `${c.side === "alt" ? T("gelöschte Zeile") : T("Zeile")} ${c.side === "alt" ? c.row : c.line}${c.gone ? T(" (abgelehnt)") : ""}`;

  // Zeilen einer aufgeklappten Datei bedienbar machen
  function binden(box, turn, file) {
    const hunks = splitHunks(file.diff);
    box.querySelectorAll(".hunk-box").forEach((hb) => {
      const h = +hb.dataset.h, diff = hb.querySelector(".diff"), spans = [...diff.children], rs = rows(hunks[h]);
      const texts = hunks[h].split("\n"), list = [];
      diff.setAttribute("role", "group");
      diff.setAttribute("aria-label", T("Geänderte Zeilen. Pfeiltasten wählen eine Zeile, Enter schreibt einen Kommentar."));
      rs.forEach((r, k) => {
        const sp = spans[k];
        if (!r || !sp) return;
        list.push(sp);
        sp.classList.add("lk-line");
        sp.setAttribute("role", "button");
        sp.setAttribute("aria-label", `${r.side === "alt" ? T("Gelöschte Zeile") : T("Zeile")} ${r.line}: ${texts[k].slice(1).trim() || T("leer")}`);
        sp.title = T`${r.side === "alt" ? T("Gelöschte Zeile") : T("Zeile")} ${r.line} kommentieren`;
        sp.tabIndex = -1;
        const open = () => {
          const at = (c) => c.turn === turn && c.path === file.path && c.side === r.side && c.row === r.line && !c.gone;
          let c = here().find((x) => x.draft && at(x));
          if (!c) {
            c = { id: ++nr, session: S?.session_id, turn, path: file.path, side: r.side, row: r.line, line: r.line,
              hunk: hunks[h], k, text: "", draft: true };
            items.push(c);
          }
          show(sp, c, true);
        };
        sp.onclick = () => { if (!String(getSelection())) open(); };         // Text markieren bleibt möglich
        sp.onfocus = () => { list.forEach((x) => (x.tabIndex = -1)); sp.tabIndex = 0; };
        sp.onkeydown = (e) => {
          const i = list.indexOf(sp), to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: list.length - 1 }[e.key];
          if (e.ctrlKey || e.metaKey || e.altKey) return;
          if (to !== undefined) { e.preventDefault(); list[to]?.focus(); }
          else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
        };
        here().filter((c) => c.turn === turn && c.path === file.path && c.side === r.side && c.row === r.line && !c.gone)
          .forEach((c) => show(sp, c, false));
      });
      if (list.length) list[Math.max(0, list.findIndex((x) => x.matches(".add, .del")))].tabIndex = 0;
    });
  }

  // Kommentar (oder sein Eingabefeld) unter der Zeile zeigen
  function show(line, c, focus) {
    document.querySelectorAll(`[data-lk="${c.id}"]`).forEach((x) => x.remove());
    const n = el("div", "lk-note");
    n.dataset.lk = c.id;
    let last = line;                              // unter schon vorhandene Kommentare derselben Zeile
    while (last.nextElementSibling?.classList.contains("lk-note")) last = last.nextElementSibling;
    last.after(n);
    const remove = () => { items = items.filter((x) => x !== c); n.remove(); render(); line.focus(); };
    if (!c.draft) {
      n.innerHTML = T`<span class="lk-text"></span><button type="button" class="btn ghost small" data-lk-edit>Ändern</button>
        <button type="button" class="btn ghost small danger" data-lk-del>Entfernen</button>`;
      n.querySelector(".lk-text").textContent = c.text;
      n.querySelector("[data-lk-edit]").onclick = () => { c.before = c.text; c.draft = true; render(); show(line, c, true); };
      n.querySelector("[data-lk-del]").onclick = remove;
      return;
    }
    n.innerHTML = T`<textarea rows="2" maxlength="2000" aria-label="Kommentar zu ${where(c)}" placeholder="Was soll hier anders sein?"></textarea>
      <div class="lk-act"><button type="button" class="btn primary small" data-lk-ok title="Enter">Kommentar merken</button>
        <button type="button" class="btn ghost small" data-lk-no title="Esc">Abbrechen</button></div>`;
    const ta = n.querySelector("textarea");
    ta.value = c.text;
    ta.oninput = () => { c.text = ta.value; };
    const ok = () => {
      if (!ta.value.trim()) return ta.focus();
      c.text = ta.value.trim(); c.draft = false; delete c.before;
      show(line, c, false); render(); line.focus();
    };
    const cancel = () => {
      if (c.before === undefined) return remove();
      c.text = c.before; c.draft = false; delete c.before;
      show(line, c, false); render(); line.focus();
    };
    n.querySelector("[data-lk-ok]").onclick = ok;
    n.querySelector("[data-lk-no]").onclick = cancel;
    ta.onkeydown = (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ok(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
    };
    if (focus) ta.focus();
  }

  function drop(list) {
    items = items.filter((c) => !list.includes(c));
    list.forEach((c) => document.querySelectorAll(`[data-lk="${c.id}"]`).forEach((x) => x.remove()));
    render();
  }

  // Zur kommentierten Zeile springen; die Datei wird dafür aufgeklappt
  function jump(c) {
    const card = document.getElementById("changes-" + c.turn), i = card?._files ? card._files.findIndex((f) => f.path === c.path) : -1;
    if (i < 0) return;
    if (card.querySelector(`.file-row[data-i="${i}"]`).getAttribute("aria-expanded") !== "true") card._show(i);
    const n = card.querySelector(`[data-lk="${c.id}"]`);
    if (!n) return toast(T("Diese Zeile steht nicht mehr in der Änderungsansicht."));
    stayAtEnd = false;
    n.scrollIntoView({ block: "center" });
    n.querySelector("button, textarea").focus();
  }

  // Sammelleiste über dem Eingabefeld
  function render() {
    const row = $("commentRow"), list = done();
    row.hidden = lesen || !list.length;                // beim Lesen bleiben sie gesammelt, bis hier wieder gearbeitet wird
    if (row.hidden) { row.innerHTML = ""; return; }
    row.innerHTML = T`<div class="q-head">${ic("chat")}<span>${list.length === 1 ? T("1 Kommentar") : T`${list.length} Kommentare`} gesammelt</span>
        <span class="lk-send">${busy
          ? T`<button type="button" class="btn primary small" data-lk-send="steer" title="Das Modell bekommt die Kommentare vor seinem nächsten Schritt">Jetzt mitgeben</button>
             ${queueAllowed() ? T('<button type="button" class="btn small" data-lk-send="queue" title="Als eigener Auftrag, sobald der laufende fertig ist">Danach</button>') : ""}`
          : `<button type="button" class="btn primary small" data-lk-send="chat">${list.length === 1 ? T("Abschicken") : T("Zusammen abschicken")}</button>`}
          <button type="button" class="btn ghost small" data-lk-clear>Verwerfen</button></span></div>
      <div class="lk-list">${list.map((c) => T`<div class="q-item"><button type="button" class="lk-go" data-lk-go="${c.id}" title="${esc(c.path)} – zur Zeile springen">${esc(c.path.split("/").pop())}, ${where(c)}</button>
        <span class="q-title" title="${esc(c.text)}">${esc(c.text)}</span>
        <button type="button" class="q-x" data-lk-x="${c.id}" title="Kommentar entfernen" aria-label="Kommentar entfernen">×</button></div>`).join("")}</div>`;
    const find = (id) => items.find((c) => c.id === +id);
    row.querySelectorAll("[data-lk-send]").forEach((b) => (b.onclick = () => send(b.dataset.lkSend)));
    row.querySelectorAll("[data-lk-go]").forEach((b) => (b.onclick = () => jump(find(b.dataset.lkGo))));
    row.querySelectorAll("[data-lk-x]").forEach((b) => (b.onclick = () => drop([find(b.dataset.lkX)])));
    row.querySelector("[data-lk-clear]").onclick = () => {
      if (list.length < 2 || confirm(T`Alle ${list.length} Kommentare verwerfen?`)) drop(list);
    };
  }

  async function send(how) {
    if (sending) return;
    const list = here().filter((c) => c.text.trim());         // auch ein begonnener Kommentar in einem offenen Feld
    if (!list.length) return;
    sending = true;
    try {
      const { text } = await api("/api/kommentare", { items: list, steer: how === "steer" });
      let ok = true;
      if (how === "steer") steerMine.add((await api("/api/steer", { text })).id);
      else if (how === "queue") await api("/api/queue/add", { text });
      else ok = await sendText(text);
      if (ok) { drop(list); $("input").focus(); }
    } catch (e) { toast(e.message, 6000); }
    sending = false;
  }

  return { binden, abgelehnt, render };
})();
