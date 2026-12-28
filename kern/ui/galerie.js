"use strict";
// Bilder im Chat: Screenshots, die AICA von Webseiten macht, als Galerie, und jedes Bild groß mit Blättern.
// Wird vor app.js geladen und nutzt dessen Helfer (el, ic, esc, openModal …) erst zur Laufzeit.

const galerie = (() => {
  // Kurzname einer Seite: Der Seitentitel ist bei Apps überall gleich, unterscheiden lässt sie die Adresse
  function kurz(url) {
    let u;
    try { u = new URL(url); } catch { return url; }
    const lesbar = (s) => { try { return decodeURIComponent(s); } catch { return s; } };
    if (u.protocol === "file:") return lesbar(u.pathname.split("/").pop() + u.search + u.hash) || url;
    const rest = u.pathname + u.search + u.hash;
    return rest === "/" ? u.host : lesbar(rest);
  }

  // Der Platz, an dem es weitergeht. Eine Galerie am Ende zählt nicht: Der Arbeitsblock darüber läuft weiter,
  // und neue Screenshots kommen in dieselbe Galerie, bis eine Antwort oder eine andere Karte folgt.
  function letzter(t) {
    return amEnde(t) ? t.galerie.karte.previousElementSibling : t.el.lastElementChild;
  }

  // „Denkt nach …“ steht immer ganz unten und trennt nichts
  function amEnde(t) {
    const e = t.el.lastElementChild;
    return !!e && !!t.galerie && t.galerie.karte === (e === t.thinking ? e.previousElementSibling : e);
  }

  function oeffnen(t, foto) {
    const da = t.fotos.filter((f) => !f.weg);
    bildGross(da, da.indexOf(foto));
  }

  function knopf(t, foto, klasse) {
    const b = el("button", klasse), { ev } = foto;
    b.type = "button";
    b.title = T("Groß anzeigen");
    b.innerHTML = `<img src="${esc(foto.src)}" alt="${esc(foto.alt)}">`;
    const img = b.firstElementChild;
    img.onload = () => scrollDown();
    img.onerror = () => {
      foto.weg = true;
      b.replaceWith(el("div", "explain", T("Das Foto ist nicht mehr gespeichert.")));
    };
    b.onclick = () => oeffnen(t, foto);
    if (klasse === "pv-tile") {
      b.title = ev.url;
      b.insertAdjacentHTML("beforeend", T`<span class="pv-name">${esc(kurz(ev.url))}</span>
        <span class="pv-info">${esc(String(ev.width))} px · ${esc(ev.summary || "")}</span>`);
    }
    return b;
  }

  function kopf(g) {
    const titel = g.fotos.map((f) => f.titel), n = g.fotos.length;
    const name = titel.every((x) => x === titel[0]) ? titel[0] : "";
    return `<div class="card-title">${ic("globe")}<span class="pv-title">${esc(name)}</span>${
      n > 1 ? `<span class="pv-zahl">${T`${n} Screenshots`}</span>` : ""}</div>`;
  }

  function zeichnen(t, g) {
    const c = g.karte, neu = g.fotos.at(-1);
    if (g.fotos.length === 1) {
      c.innerHTML = kopf(g);
      c.append(knopf(t, neu, "pv-shot"), el("div", "explain", neu.info));
    } else if (g.fotos.length === 2) {
      c.innerHTML = kopf(g);
      const gitter = el("div", "pv-grid");
      gitter.append(...g.fotos.map((f) => knopf(t, f, "pv-tile")));
      c.append(gitter);
    } else {
      c.querySelector(".card-title").outerHTML = kopf(g);
      c.querySelector(".pv-grid").append(knopf(t, neu, "pv-tile"));
    }
  }

  // H4: Foto einer angesehenen Webseite. Eines steht für sich, mehrere hintereinander werden zur Galerie.
  function seite(t, ev) {
    const foto = {
      ev, src: attUrl(ev.attachment), titel: ev.title || ev.url, alt: T`Bildschirmfoto von ${ev.url}`,
      info: T`<code>${esc(ev.url)}</code> · ${esc(String(ev.width))} Pixel breit · ${esc(ev.summary || "")}`,
    };
    (t.fotos = t.fotos || []).push(foto);              // geblättert wird durch alle Screenshots des Auftrags
    if (!amEnde(t)) {
      t.galerie = { karte: el("div", "card page-view"), fotos: [] };
      t.el.appendChild(t.galerie.karte);
    }
    t.galerie.fotos.push(foto);
    zeichnen(t, t.galerie);
  }

  return { kurz, letzter, seite };
})();

// Bild groß im Dialog: ganz sichtbar, sehr hohe auf Fensterbreite zum Scrollen; größere per Klick oder Knopf in Originalgröße.
// bilder: [{titel, src, alt, info}], info ist fertiges HTML. Bei mehreren blättern Knöpfe und Pfeiltasten.
function bildGross(bilder, start = 0) {
  const mehrere = bilder.length > 1;
  let i = Math.max(0, start);
  openModal(T`<h2></h2><div class="shot-info explain" hidden></div><div class="shot-box"><img alt=""></div>
    <div class="modal-actions">${mehrere ? T`<span class="shot-nav"><button type="button" class="btn" id="pvPrev" title="Vorheriges Bild (Pfeil links)" aria-label="Vorheriges Bild">${ic("chevron")}</button>
      <span id="pvPos" role="status"></span><button type="button" class="btn" id="pvNext" title="Nächstes Bild (Pfeil rechts)" aria-label="Nächstes Bild">${ic("chevron")}</button></span>` : ""}
      <button class="btn" id="pvZoom" hidden>Originalgröße</button><button class="btn primary" id="pvClose">Schließen</button></div>`);
  const card = $("modalCard"), box = card.querySelector(".shot-box"), img = box.querySelector("img"), zoom = $("pvZoom");
  card.classList.add("shot");
  card.classList.toggle("mehrere", mehrere);
  const pruefen = () => {
    box.classList.toggle("ganz", img.clientHeight < 1.5 * box.clientHeight);
    zoom.hidden = !img.naturalWidth || img.naturalWidth <= img.clientWidth + 1; box.classList.toggle("zoombar", !zoom.hidden);
  };
  const zeigen = () => {
    const b = bilder[i], info = card.querySelector(".shot-info");
    box.classList.remove("ganz", "voll", "zoombar");
    zoom.textContent = T("Originalgröße");
    zoom.hidden = true;
    card.querySelector("h2").textContent = b.titel;
    card.setAttribute("aria-label", b.titel);
    info.hidden = !b.info;
    info.innerHTML = b.info || "";
    img.alt = b.alt;
    img.onload = pruefen;
    img.src = b.src;
    if (img.complete) pruefen();
    box.scrollTo(0, 0);
    if (mehrere) $("pvPos").textContent = T`${i + 1} von ${bilder.length}`;
  };
  const blaettern = (d) => { i = (i + d + bilder.length) % bilder.length; zeigen(); };
  const umschalten = (x, y) => {
    const voll = box.classList.toggle("voll");
    zoom.textContent = voll ? T("An Fenster anpassen") : T("Originalgröße");
    if (voll) {      // die angeklickte Stelle in die Mitte holen
      box.scrollLeft = x * img.clientWidth - box.clientWidth / 2;
      box.scrollTop = y * img.clientHeight - box.clientHeight / 2;
    }
  };
  zoom.onclick = () => umschalten(0, 0);
  img.onclick = (e) => { if (!zoom.hidden) umschalten(e.offsetX / img.clientWidth, e.offsetY / img.clientHeight); };
  $("pvClose").onclick = closeModal;
  if (mehrere) {
    $("pvPrev").onclick = () => blaettern(-1);
    $("pvNext").onclick = () => blaettern(1);
    // In Originalgröße schieben die Pfeiltasten das Bild
    const taste = (e) => {
      if (!card.contains(box) || $("modal").hidden) return document.removeEventListener("keydown", taste);
      const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!d || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || box.classList.contains("voll")) return;
      e.preventDefault();
      blaettern(d);
    };
    document.addEventListener("keydown", taste);
  }
  zeigen();
  $("pvClose").focus({ preventScroll: true });
}
if (typeof module !== "undefined") module.exports = galerie;
