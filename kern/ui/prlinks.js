"use strict";
// Genannte Pull-Requests als Link: „PR 12“, „PRs #12 und #13“, „besitzer/name#12“. Das macht die App, nicht das Modell.
// Zu welchem Repository eine Nummer gehört, sagt das Projekt oder der Auftrag. Kommen mehrere in Frage, bleibt es Text:
// Kein Link ist besser als ein falscher.
// Wird vor app.js geladen und nutzt dessen Helfer (el, openUrl, S) erst zur Laufzeit.

const prLinks = (() => {
  const NAME = "[\\w-][\\w.-]*/[\\w-][\\w.-]*";
  const NR = "\\d{1,6}(?![\\p{L}\\p{N}_]|[.,:]\\d|\\s?%)";
  const WORT = "(?:PRs?|prs?|Prs?|[Pp]ull[- ]?[Rr]equests?)";
  const ADRESSE = new RegExp(`github\\.com/(?:repos/)?(${NAME})(?:/(pulls?|issues)(?:/(\\d{1,6}))?)?(?![\\w-])`, "g");
  const VOLL = new RegExp(`(?<![\\w./-])(${NAME})(?<!\\.(?:md|html?|txt|py|ts|css|json|ya?ml))#(${NR})`, "gu");   // nicht „docs/x.md#3“
  const EINER = new RegExp(`(?<![\\p{L}\\p{N}_-])${WORT}(?:[- ]?(?:Nr\\.|Nummer|number|no\\.))?(?:\\s?:)?\\s*#(${NR})|(?<![\\p{L}\\p{N}_-])(?:PR|pr|Pr|[Pp]ull[- ]?[Rr]equest)(?:[- ]?(?:Nr\\.|Nummer|number|no\\.))?\\s+(${NR})`, "gu");
  const MEHRERE = new RegExp(`(?<![\\p{L}\\p{N}_-])(?:PRs|prs|Prs|[Pp]ull[- ]?[Rr]equests)\\s+#?${NR}(?:\\s*(?:,|/|&|–|-|und|oder|bis|sowie|and|or|to)\\s*(?:(?:und|oder|and|or)\\s+)?#?${NR})*`, "gu");
  const BLOSS = new RegExp(`(?<![^\\s(\\[,;/–-])#(?!\\d{6})(${NR})`, "gu");       // sechs Ziffern sind eine Farbe
  // Vor einer bloßen „#12“ darf ein Bindewort stehen, aber kein Hauptwort: „Schritt #3“ und „Issue #9“ sind keine Pull-Requests
  const BINDEWORT = /^(?:und|oder|bis|sowie|in|im|mit|von|vom|aus|zu|zum|auf|für|durch|nach|vor|wie|als|siehe|ist|sind|war|and|or|to|with|from|of|by|for|see|via|is|are|was|merged|gemergt)$/i;
  const DANACH = new RegExp(`^\\)?\\s+(?:in|im|von|aus|of|from|at|on)\\s+(?:(?:dem|the)\\s+)?(?:[Rr]epo(?:sitory)?\\s+)?(?!(?:feat|feature|fix|bugfix|hotfix|release|chore|docs|refactor|ai|claude|dependabot|renovate)/)(${NAME})`);   // Zweige zählen nicht
  const KOPF = new RegExp(`^${WORT}(?:[- ]?(?:Nr\\.?|Nummer|number|no\\.?|#))?$`);
  const gleich = (a, b) => a.toLowerCase() === b.toLowerCase();
  const sauber = (r) => r.replace(/\.+$/, "").replace(/\.git$/, "");
  const adresse = (repo, nr) => `https://github.com/${repo}/pull/${nr}`;

  // Repositorys in einem Text. nurPr: Nur Adressen von Pull-Requests und Issues zählen, nicht jede erwähnte Seite.
  function quellen(text, nurPr) {
    const repos = [], paare = [], neu = (r) => { if (!repos.some((x) => gleich(x, r))) repos.push(r); };
    for (const m of text.matchAll(ADRESSE)) {
      if (nurPr && !m[2]) continue;
      neu(sauber(m[1]));
      if (m[3]) paare.push([sauber(m[1]), +m[3]]);
    }
    for (const m of text.matchAll(VOLL)) { neu(m[1]); paare.push([m[1], +m[2]]); }
    for (const m of text.matchAll(new RegExp(`(?:-R|--repo)[ =]["']?(${NAME})`, "g"))) neu(m[1]);
    return { repos, paare };
  }

  // Aus Projekt, Auftrag, Schritten und Antwort: Adresse einer Nummer oder null.
  // fest: Paare [Repository, Nummer], die von GitHub selbst kommen, etwa der eben geöffnete Pull-Request
  function kontext({ projekt = "", auftrag = "", schritte = "", antwort = "", vorher = [], fest = [] }) {
    const a = quellen(antwort, true), u = quellen(auftrag, false), s = quellen(schritte, true), alle = [];
    const dazu = (rs) => { for (const r of rs) if (!alle.some((x) => gleich(x, r))) alle.push(r); };
    dazu([...u.repos, ...s.repos, ...fest.map((p) => p[0]), ...a.repos]);
    const genannt = alle.length ? [...alle] : [...vorher];       // Nachfrage ohne Adresse: es geht weiter um dasselbe
    if (!alle.length) dazu(vorher);
    if (projekt) dazu([projekt]);
    const paare = [...a.paare, ...u.paare, ...fest];
    return {
      genannt, bekannt: (name) => alle.find((r) => gleich(r, name)),
      viele: new RegExp(`(?<![\\p{L}\\p{N}_])${WORT}(?![\\p{L}\\p{N}_])`, "u").test(`${auftrag}\n${antwort}`),
      zu: (nr) => {
        const treffer = paare.filter((p) => p[1] === nr).map((p) => p[0]).filter((r, i, l) => l.findIndex((x) => gleich(x, r)) === i);
        const r = treffer.length ? treffer : alle;
        return r.length === 1 ? adresse(r[0], nr) : null;
      },
    };
  }

  // Nennungen in einem Absatz: [{von, bis, url}]. spalte: Der Absatz ist eine Zelle unter der Überschrift „PR“.
  function finden(text, k, spalte = false) {
    const out = [], belegt = new Set();
    const nimm = (von, bis, url) => {
      if (belegt.has(bis)) return;                // dieselbe Nummer endet an derselben Stelle
      belegt.add(bis);
      if (url) out.push({ von, bis, url });
    };
    const normal = (von, bis, nr) => {
      const m = text.slice(bis, bis + 200).match(DANACH), r = m && k.bekannt(sauber(m[1]));
      nimm(von, bis, m ? r && adresse(r, nr) : k.zu(nr));     // „PR 12 in anderer/name“: nur, wenn das Repository bekannt ist
    };
    for (const m of text.matchAll(VOLL)) nimm(m.index, m.index + m[0].length, adresse(m[1], +m[2]));
    for (const m of text.matchAll(MEHRERE)) for (const z of m[0].matchAll(/#?(\d+)/g)) normal(m.index + z.index, m.index + z.index + z[0].length, +z[1]);
    for (const m of text.matchAll(EINER)) normal(m.index, m.index + m[0].length, +(m[1] || m[2]));
    if (k.viele || spalte) {
      for (const m of text.matchAll(BLOSS)) {
        const wort = text.slice(Math.max(0, m.index - 40), m.index).match(/([\p{L}\p{N}_]+)\s+$/u);
        if (!wort || BINDEWORT.test(wort[1])) normal(m.index, m.index + m[0].length, +m[1]);
      }
    }
    const zelle = spalte && text.match(/^\s*(#?(\d{1,6}))\s*$/);
    if (zelle) normal(text.indexOf(zelle[1]), text.indexOf(zelle[1]) + zelle[1].length, +zelle[2]);
    return out.sort((a, b) => a.von - b.von);
  }

  // ---- im Fenster
  const BLOCK = "p, li, td, th, h1, h2, h3, h4, h5, h6, blockquote";
  function link(url, text) {
    const a = document.createElement("a");
    a.href = "#"; a.className = "ext pr-link"; a.dataset.url = url; a.title = url; a.textContent = text;
    a.onclick = (e) => { e.preventDefault(); e.stopPropagation(); openUrl(url); };
    return a;
  }

  function setzen(wurzel, k) {
    const absaetze = new Map(), w = document.createTreeWalker(wurzel, NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode());) {
      if (n.parentElement.closest("pre, button, summary")) continue;
      const b = n.parentElement.closest(BLOCK), key = b && wurzel.contains(b) ? b : wurzel;
      if (!absaetze.has(key)) absaetze.set(key, []);
      absaetze.get(key).push(n);
    }
    for (const [block, knoten] of absaetze) {
      const kopf = block.tagName === "TD" && block.closest("table").querySelectorAll("thead th")[block.cellIndex];
      const treffer = finden(knoten.map((n) => n.data).join(""), k, !!kopf && KOPF.test(kopf.textContent.trim()));
      if (!treffer.length) continue;
      let pos = 0;
      for (const n of knoten) {
        const von = pos, text = n.data;
        pos += text.length;
        if (n.parentElement.closest("a, code")) continue;
        // Die Nummer entscheidet, in welchem Stück der Link sitzt („PR **#12**“ sind zwei Stücke)
        const hier = treffer.filter((t) => t.bis > von && t.bis <= pos);
        if (!hier.length) continue;
        const neu = document.createDocumentFragment();
        let ab = 0;
        for (const t of hier) {
          const a = Math.max(t.von - von, ab), z = t.bis - von;
          neu.append(text.slice(ab, a), link(t.url, text.slice(a, z)));
          ab = z;
        }
        neu.append(text.slice(ab));
        n.replaceWith(neu);
      }
    }
  }

  const loesen = (wurzel) => { for (const a of wurzel.querySelectorAll("a.pr-link")) a.replaceWith(a.textContent); wurzel.normalize(); };
  const projekt = () => { const p = S && S.project; return (p && !p.free && p.git && !p.git.upstream && p.git.github) || ""; };

  // Antwort eines Auftrags (t aus turnCtx). roh: der Text, wie ihn das Modell geschrieben hat
  function antwort(t, box, roh) {
    box._roh = roh; box._fuer = projekt();       // für welches Projekt die Links gelten
    if (!/\d/.test(roh)) return;
    const k = kontext({ projekt: projekt(), auftrag: t.userText || "", schritte: t.prSchritte || "", antwort: roh, vorher: t.prVorher || [], fest: t.prFest || [] });
    t.prGenannt = k.genannt;
    setzen(box, k);
  }

  return {
    quellen, kontext, finden, antwort,
    // Neuer Auftrag: Um welche Repositorys ging es zuletzt?
    beginn(t, davor) {
      const k = kontext({ auftrag: t.userText || "", vorher: davor ? davor.prGenannt || [] : [] });
      t.prVorher = davor ? davor.prGenannt || [] : [];
      t.prGenannt = k.genannt;
    },
    schritt(t, text) { t.prSchritte = `${t.prSchritte || ""}\n${text}`; },
    bestaetigt(t, repo, nr) { (t.prFest ||= []).push([repo, +nr]); },
    bestaetigteAdresse(t, url) { for (const p of quellen(url, true).paare) (t.prFest ||= []).push(p); },
    // Meldungen der App: Das Repository steht fest
    meldung(box, repo) { if (box && repo) setzen(box, kontext({ fest: [[repo, 0]] })); },
    // Das Repository des Projekts steht manchmal erst nach der Antwort fest (Verlauf geladen, gerade veröffentlicht)
    auffrischen() {
      const p = projekt();
      for (const t of turns.values()) for (const box of t.el.querySelectorAll(".md")) if (box._roh && box._fuer !== p) { loesen(box); antwort(t, box, box._roh); }
    },
  };
})();
if (typeof module !== "undefined") module.exports = prLinks;
