"use strict";
// Breite der beiden Seitenleisten: Unterhaltungen links, Umgebung rechts. Ziehen am Rand, Pfeiltasten, Doppelklick = Standard.
// Wird nach app.js geladen. Gemerkt wird die gewählte Breite; ist das Fenster zu schmal dafür, verkleinert erst
// style.css die Leisten (der Chat behält CHAT_MIN), und beim Aufziehen ist die gewählte Breite wieder da.

const leisten = (() => {
  const CHAT_MIN = 400;                  // wie .workspace in style.css
  const RAND = 48;                       // als Überlagerung im schmalen Fenster bleibt so viel vom Chat sichtbar
  // Die Umgebung hat zwei Breiten: einspaltig und zweispaltig („Erweitert“)
  const ARTEN = {
    sb: { key: "aca.sidebar.breite", css: "--sb-w", std: 272, min: 220, max: 640 },
    env: { key: "aca.env.breite", css: "--env-w", std: 300, min: 240, max: 800 },
    env2: { key: "aca.env.breite2", css: "--env-w2", std: 600, min: 480, max: 1200 },
  };

  const passt = (w, min, max) => Math.round(Math.max(min, Math.min(Math.max(min, max), w)));

  // Gespeicherter Wert; Unlesbares zählt als „keine eigene Breite“
  function gelesen(art, roh) {
    const n = roh === null || roh === "" ? NaN : Number(roh);
    return Number.isFinite(n) ? passt(n, art.min, art.max) : art.std;
  }

  function einrichten() {
    const wurzel = document.documentElement;
    const seiten = [
      { griff: $("sbGriff"), leiste: $("sidebar"), richtung: 1, art: () => ARTEN.sb, ueber: () => eng(800) },
      { griff: $("envGriff"), leiste: $("envPanel"), richtung: -1, ueber: () => eng(1100),
        art: () => ($("envPanel").classList.contains("wide") ? ARTEN.env2 : ARTEN.env) },
    ];
    const setze = (art, w) => wurzel.style.setProperty(art.css, w + "px");
    for (const art of Object.values(ARTEN)) setze(art, gelesen(art, prefs.get(art.key)));

    for (const s of seiten) {
      const { griff, leiste } = s;
      const breite = () => leiste.offsetWidth;
      const grenze = () => Math.min(s.art().max, s.ueber() ? window.innerWidth / uiZoom - RAND
        : breite() + document.querySelector(".workspace").offsetWidth - CHAT_MIN);
      function werte() {
        if (!breite()) return;           // ausgeblendet
        griff.setAttribute("aria-valuemin", s.art().min);
        griff.setAttribute("aria-valuemax", Math.max(breite(), Math.round(grenze())));
        griff.setAttribute("aria-valuenow", breite());
      }
      const waehle = (w) => { const art = s.art(); setze(art, w); prefs.set(art.key, w); werte(); };
      const standard = () => { const art = s.art(); setze(art, art.std); prefs.del(art.key); werte(); };

      let zug = null, bild = 0;
      function zeichne() {
        bild = 0;
        if (zug) setze(zug.art, zug.w);
      }
      function ende(behalten) {
        if (!zug) return;
        const z = zug;
        zug = null;
        cancelAnimationFrame(bild); bild = 0;
        document.body.classList.remove("zieht");
        griff.classList.remove("aktiv");
        if (behalten && z.w !== z.start) waehle(z.w);
        else setze(z.art, gelesen(z.art, prefs.get(z.art.key)));
      }
      griff.addEventListener("pointerdown", (e) => {
        if (e.button || zug) return;
        e.preventDefault();              // sonst markiert das Ziehen Text
        griff.focus({ focusVisible: false });
        griff.setPointerCapture(e.pointerId);
        const start = breite();
        zug = { x: e.clientX, start, w: start, art: s.art(), max: grenze() };
        document.body.classList.add("zieht");
        griff.classList.add("aktiv");
      });
      griff.addEventListener("pointermove", (e) => {
        if (!zug) return;
        zug.w = passt(zug.start + s.richtung * (e.clientX - zug.x) / uiZoom, zug.art.min, zug.max);
        if (!bild) bild = requestAnimationFrame(zeichne);
      });
      griff.addEventListener("pointerup", () => ende(true));
      griff.addEventListener("pointercancel", () => ende(false));
      griff.addEventListener("lostpointercapture", () => ende(true));
      griff.addEventListener("dblclick", standard);
      griff.addEventListener("keydown", (e) => {
        if (e.ctrlKey || e.altKey || e.metaKey) return;
        if (e.key === "Escape" && zug) { e.preventDefault(); e.stopPropagation(); return ende(false); }
        const schritt = (e.shiftKey ? 64 : 16) * s.richtung;
        const ziel = { ArrowLeft: breite() - schritt, ArrowRight: breite() + schritt, Home: s.art().min, End: Infinity }[e.key];
        if (e.key === "Enter") standard();
        else if (ziel === undefined) return;
        else waehle(passt(ziel, s.art().min, grenze()));
        e.preventDefault();
      });
      new ResizeObserver(werte).observe(leiste);
    }
  }

  return { ARTEN, passt, gelesen, einrichten };
})();

if (typeof module !== "undefined") module.exports = leisten;
else leisten.einrichten();
