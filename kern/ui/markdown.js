"use strict";
// Antworten des Modells darstellen: Markdown und Farben im Code. Der Text ist nicht vertrauenswürdig – jedes Stück geht
// durch esc(), eigene Tags setzt nur dieser Code. Alles läuft beim Schreiben mehrmals je Sekunde über die ganze Antwort,
// die Ausdrücke müssen deshalb auch bei unsinnigem Text in einem Durchgang fertig werden.
// Wird vor app.js geladen und nutzt dessen Helfer (esc, ic) erst zur Laufzeit.

// ------------------------------------------------------------------ Farben im Code
const farben = (() => {
  // Zeichenketten enden spätestens am Zeilenende. Ohne Schlusszeichen (Apostroph im Text) bleiben sie ohne Farbe.
  const STR = /"(?:[^"\\\n]+|\\.)*"?|'(?:[^'\\\n]+|\\.)*'?/, STR_ROH = /"[^"\n]*"?|'[^'\n]*'?/;
  const BLOCK = /\/\*[\s\S]*?(?:\*\/|$)/, ZEILE = /\/\/.*/, RAUTE = /#.*/, VORLAGE = /`(?:[^`\\]+|\\[\s\S])*`?/;
  const C = [BLOCK, ZEILE];
  const wort = (s) => new Set(s.split(" "));
  const sprache = (com, str, kw, mehr = {}) => ({ com, str, kw: wort(kw), ...mehr });
  const js = sprache(C, [VORLAGE, STR], "abstract any as async await boolean break case catch class const continue debugger declare default delete do else enum export extends false finally for from function get if implements import in instanceof interface keyof let namespace new null number of private protected public readonly return satisfies set static string super switch this throw true try type typeof undefined unknown var void while with yield");
  const cs = "abstract as async await base bool break byte case catch char class const continue decimal default delegate do double else enum event explicit extends extern false final finally fixed float for foreach get goto if implements import implicit in instanceof int interface internal is lock long namespace native new null object operator out override package params partial private protected public readonly record ref return sbyte sealed set short sizeof static string struct super switch synchronized this throw throws transient true try typeof uint ulong using var virtual void volatile when where while yield";
  const c = "alignas auto bool break case catch char class const constexpr const_cast continue default delete do double dynamic_cast else enum explicit extern false final float for friend goto if inline int long mutable namespace new noexcept nullptr operator override private protected public register return short signed sizeof static static_cast struct switch template this throw true try typedef typename union unsigned using virtual void volatile while NULL";
  const sql = "add all alter and any array as asc begin between by call case cast check column commit condition constraint create cross cursor database declare default delete desc deterministic distinct do drop else elseif end except exception execute exists exit explain false fetch for foreign from full function grant group handler having if in index inner inout insert intersect into invoker is join key language left like limit loop merge not null offset on or order out outer over partition primary procedure raise reads references replace return returns revoke right rollback row rows schema security select sequence set signal sql sqlscript start table then to top transaction trigger true truncate union unique update upsert using values view when where while with bigint boolean char date decimal double int integer nvarchar text timestamp varchar";
  const abap = "abstract add alias alias and any append as ascending assign assigning at authority-check begin between binary boolean break-point by call case catch changing check class class-data class-methods clear close cond conv collect commit concatenate constants continue controls conversion corresponding create data default define definition delete descending describe display do else elseif empty end endat endcase endcatch endclass enddo endform endfunction endif endinterface endloop endmethod endmodule endon endprovide endselect endtry endwhile eq events exception exceptions exit exporting extended field-symbols filter final find first for form free from function ge generate get group gt handle hashed hide id if implementation importing in include increment index inheriting initial inner insert instance interface interfaces into is join key le leave left let like line lines loop lt message method methods mod modify module move ne new next no not object obligatory occurs of on open optional or order others outer parameter-table parameters perform pool private program protected public raise raising range ranges read receiving redefinition reduce ref reference refresh report resume return returning rollback rows screen section select select-options selection-screen separated set shift sort sorted split standard start-of-selection static statics step sy-subrc submit super switch table tables then times to transfer transporting try type type-pools types unique up update using value values when where while with work write";
  const L = {
    js, py: sprache([RAUTE], [/"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)/, STR], "False None True and as assert async await break case class continue def del elif else except finally for from global if import in is lambda match nonlocal not or pass raise return self try while with yield"),
    json: sprache(C, [STR], "true false null", { feld: /^[ \t]*:/ }),
    yaml: sprache([RAUTE], [STR], "true false null yes no on off", { feld: /^:(?:\s|$)/, frei: true, strich: true }),
    toml: sprache([RAUTE], [STR], "true false", { frei: true }),
    css: sprache(C, [STR], "important from to", { feld: /^[ \t]*:/, strich: true, zusatz: /#[\da-fA-F]{3,8}\b|@[\w-]+/ }),
    php: sprache([...C, RAUTE], [STR], "abstract and array as bool break callable case catch class clone const continue declare default do echo else elseif empty enum extends false final finally float fn for foreach function global if implements include include_once instanceof int interface isset match mixed namespace new null or parent private protected public readonly require require_once return self static string switch this throw trait true try unset use var void while xor yield"),
    java: sprache(C, [STR], cs), c: sprache(C, [STR], c, { zusatz: /#[ \t]*[a-z]+/ }),
    go: sprache(C, [/`[^`]*`?/, STR], "any bool break byte case chan const continue default defer else error fallthrough false float64 for func go goto if import int int64 interface map nil package range return rune select string struct switch true type var"),
    rust: sprache(C, [/"(?:[^"\\]+|\\[\s\S])*"?|'(?:[^'\\\n]|\\.)'/], "as async await bool break const continue crate dyn else enum extern false fn for i32 i64 if impl in let loop match mod move mut pub ref return self Self static str String struct super trait true type u32 u64 u8 unsafe use usize where while"),
    kt: sprache(C, [/"""[\s\S]*?(?:"""|$)/, STR], "abstract as break by case catch class companion const continue data default defer do else enum extension false final finally for fun func guard if import in init inner interface internal is it let nil null object open operator out override package private protocol public return sealed self static struct super suspend switch this throw true try typealias val var when where while"),
    ruby: sprache([RAUTE], [STR], "alias and begin break case class def do else elsif end ensure false for if in module next nil not or private raise redo require rescue retry return self super then true undef unless until when while yield"),
    sh: sprache([RAUTE], [/"(?:[^"\\]+|\\[\s\S])*"?|'[^']*'?/], "case do done elif else esac exit export fi for function if in local return set shift source then until while", { frei: true, zusatz: /\$\{?[\w@*?!-]+\}?/ }),
    ps: sprache([/<#[\s\S]*?(?:#>|$)/, RAUTE], [STR_ROH], "begin break catch class continue do else elseif end exit filter finally for foreach function if in param process return switch throw trap try until while", { klein: true, frei: true, zusatz: /\$[\w:]+/ }),
    sql: sprache([/--.*/, BLOCK], [STR_ROH], sql, { klein: true }),
    abap: sprache([/".*/], [/'[^'\n]*'?|`[^`\n]*`?|\|[^|\n]*\|?/], abap, { klein: true, strich: true, stern: true }),
  };
  const NAMEN = { javascript: "js", jsx: "js", ts: "js", tsx: "js", typescript: "js", mjs: "js", cjs: "js", node: "js", python: "py", python3: "py",
    jsonc: "json", json5: "json", yml: "yaml", ini: "toml", scss: "css", less: "css", cs: "java", csharp: "java", "c#": "java", cpp: "c", "c++": "c", h: "c", hpp: "c",
    golang: "go", rs: "rust", kotlin: "kt", swift: "kt", rb: "ruby", bash: "sh", shell: "sh", zsh: "sh", dockerfile: "sh",
    powershell: "ps", ps1: "ps", sqlscript: "sql", hana: "sql", mysql: "sql", postgresql: "sql", tsql: "sql", plsql: "sql", amdp: "abap",
    html: "xml", svg: "xml", vue: "xml", xhtml: "xml", patch: "diff" };
  const LIMIT = 60000;                            // längerer Code bleibt einfarbig, damit das Mitschreiben flüssig bleibt
  const span = (k, t) => `<span class="c-${k}">${esc(t)}</span>`;

  // Text an den Treffern von re zerlegen; art(m) gibt das fertige HTML eines Treffers oder null (ohne Farbe)
  function faerben(text, re, art) {
    let html = "", last = 0;
    for (const m of text.matchAll(re)) {
      html += esc(text.slice(last, m.index)) + (art(m) ?? esc(m[0]));
      last = m.index + m[0].length;
    }
    return html + esc(text.slice(last));
  }

  function normal(code, l) {
    l.re ||= new RegExp([l.com, l.str, [l.zusatz || /(?!)/], [/\d[\w.]*/], [l.strich ? /[\p{L}_][\p{L}\w-]*/u : l.frei ? /[\p{L}_$][\p{L}\w$#]*/u : /[\p{L}_$][\p{L}\w$]*/u]]
      .map((g) => `(${g.map((r) => r.source).join("|")})`).join("|"), "gu");
    return faerben(code, l.re, (m) => {
      const [t, com, str, zusatz, zahl] = m, danach = code[m.index + t.length];
      if (com) return l.frei && com[0] === "#" && /\S/.test(code[m.index - 1] || " ") ? null : span("com", t);   // „a#b“ ist kein Kommentar
      const feld = l.feld?.test(code.slice(m.index + t.length, m.index + t.length + 9));
      if (str) return t.length > 1 && t.at(-1) === t[0] ? span(feld ? "feld" : "str", t) : null;
      if (zusatz) return span("feld", t);
      if (zahl) return span("num", t);
      if (feld) return span("feld", t);
      if (l.kw.has(l.klein ? t.toLowerCase() : t)) return span("kw", t);
      return danach === "(" ? span("fn", t) : null;
    });
  }

  // HTML und XML: Kommentare und Tags, im Tag der Name, die Attribute und ihre Werte
  const xml = (code) => faerben(code, /<!--[\s\S]*?(?:-->|$)|<[\/?!]?[a-zA-Z][^<>]*>?/g, (m) => {
    if (m[0].startsWith("<!--")) return span("com", m[0]);
    const name = m[0].match(/^<[\/?!]?[\w:.-]+/)[0];
    return span("kw", name) + faerben(m[0].slice(name.length), /"[^"]*"|'[^']*'|[\w:@.-]+/g, (a) => span(/^["']/.test(a[0]) ? "str" : "feld", a[0]));
  });
  const jeZeile = (code, fn) => code.split("\n").map(fn).join("\n");
  const diff = (code) => jeZeile(code, (z) => z[0] === "+" ? span("add", z) : z[0] === "-" ? span("del", z) : z.startsWith("@@") ? span("com", z) : esc(z));

  return (code, name) => {
    const n = name.toLowerCase(), art = Object.hasOwn(NAMEN, n) ? NAMEN[n] : n;
    if (code.length > LIMIT) return esc(code);
    if (art === "xml") return xml(code);
    if (art === "diff") return diff(code);
    if (!Object.hasOwn(L, art)) return esc(code);
    const l = L[art];
    if (!l.stern) return normal(code, l);
    return jeZeile(code, (z) => z[0] === "*" ? span("com", z) : normal(z, l));      // ABAP: Stern am Zeilenanfang
  };
})();

// ------------------------------------------------------------------ Markdown (klein und sicher)
const markdown = (() => {
  const TIEFE = 12;                               // Listen und Zitate ineinander; darunter bleibt es einfacher Text
  const PUNKT = /^( *)([-*+•]|\d{1,9}[.)])( +)(.*)$/;
  const LINIE = /^ {0,3}(?:-[ -]*-[ -]*-|\*[ *]*\*[ *]*\*|_[ _]*_[ _]*_)[ ]*$/;
  const leer = (z) => !z.trim();
  const istLinie = (z) => z.length < 200 && LINIE.test(z);

  // Text in Stücke teilen: [Text, Code, Text, Code, …]. Code steht zwischen gleich vielen Gravis-Zeichen.
  function codeTeile(t) {
    const lauf = [...t.matchAll(/`+/g)], naechster = [], zuletzt = new Map();
    for (let i = lauf.length - 1; i >= 0; i--) { naechster[i] = zuletzt.get(lauf[i][0].length); zuletzt.set(lauf[i][0].length, i); }
    const out = [];
    let pos = 0;
    for (let i = 0; i < lauf.length; i++) {
      const j = naechster[i];
      if (j === undefined) continue;
      const ende = lauf[j].index + lauf[j][0].length;
      out.push(t.slice(pos, lauf[i].index), t.slice(lauf[i].index, ende));
      pos = ende; i = j;
    }
    out.push(t.slice(pos));
    return out;
  }

  // Adresse mitten im Text. Klammern gehören dazu, wenn sie aufgehen (…/wiki/A_(B)), Satzzeichen am Ende nicht.
  function nackterLink(ganz, vor, t) {
    const url = t.split(/&(?:lt|gt|quot|#39);/, 1)[0];
    let zu = 0, ende = url.length;
    for (const c of url) zu += c === ")" ? 1 : c === "(" ? -1 : 0;
    for (; ende > 0; ende--) {
      if (url.slice(ende - 5, ende) === "&amp;") ende -= 4;
      else if (url[ende - 1] === ")" && zu > 0) zu--;
      else if (!".,;:!?".includes(url[ende - 1])) break;
    }
    const u = url.slice(0, ende);
    return /^https?:\/\/./.test(u) ? `${vor}<a href="#" class="ext" data-url="${u}">${u}</a>${t.slice(ende)}` : ganz;
  }

  // Code zuerst herausnehmen: Sternchen darin (a * b * c) sind Rechenzeichen, keine Auszeichnung
  function inline(text) {
    const codes = [];
    const t = codeTeile(text).map((s, i) => {
      if (!(i % 2)) return esc(s);
      const n = s.match(/^`+/)[0].length, roh = s.slice(n, -n);
      return `\u0001${codes.push(`<code>${esc(n > 1 ? roh.trim() : roh)}</code>`) - 1}\u0001`;
    }).join("");
    return t
      .replace(/\*\*\*(?!\s)([^*\n]+)\*\*\*/g, "<strong><em>$1</em></strong>")
      .replace(/\*\*(?!\s)([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[\s(])\*(?!\s)([^*\n]*[^*\s])\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>")
      .replace(/~~([^~\n]+)~~/g, "<del>$1</del>")
      .replace(/\[([^\]\n]+)\]\((https?:\/\/(?:[^\s()<\u0001]|\([^\s()<\u0001]*\))+)\)/g, '<a href="#" class="ext" data-url="$2" title="$2">$1</a>')
      .replace(/(^|[\s(]|&(?:lt|quot|#39);|<(?:strong|em)>)(https?:\/\/[^\s<"\u0001]+)/g, nackterLink)
      .replace(/\u0001(\d+)\u0001/g, (_, i) => codes[+i]);
  }

  // ---- Codeblöcke
  // Beginn eines Codeblocks. „Text: ```js“ mitten in der Zeile zählt auch, das schreiben kleine Modelle.
  function zaun(z) {
    let m = z.match(/^(\s*)(`{3,}|~{3,})(.*)$/);
    if (m) return m[2][0] === "`" && m[3].includes("`") ? null : { vor: "", ein: m[1].length, marke: m[2], info: m[3].trim() };
    const i = z.indexOf("```");
    return i > 0 && (m = z.slice(i).match(/^(`{3,})([\w+#-]+)\s*$/)) ? { vor: z.slice(0, i), ein: 0, marke: m[1], info: m[2] } : null;
  }

  // Schließende Zeile eines Markdown-Blocks: Der Text darin kann selbst Codeblöcke enthalten, etwa ein PR-Text zum Kopieren.
  // Dieselbe Regel gilt beim Speichern (kern/antwortcode.py), damit Anzeige und Datei übereinstimmen.
  function markdownEnde(zeilen, i, zu, marke) {
    let letzte = zeilen.length - 1, innen = 0, j = i + 1;
    while (letzte > i && !zu(zeilen[letzte])) letzte--;
    for (; j < zeilen.length; j++) {
      const s = zeilen[j].trim();
      if (!zu(s)) {
        if (s.startsWith(marke) && zaun(s)) innen++;                 // mit Sprache: innerer Block beginnt
      } else if (innen) innen--;
      else if ((leer(zeilen[j - 1]) || zeilen[j - 1].trimEnd().endsWith(":")) && j > i + 1 && j + 1 < letzte && !leer(zeilen[j + 1]) && !zu(zeilen[j + 1])) innen++;
      else break;
    }
    return j;
  }

  // Letzte Zeile des Blocks und sein Inhalt. Fehlt die schließende Zeile, gilt auch „code```“, sonst reicht er bis zum Ende.
  function zaunInhalt(zeilen, i, z) {
    const zu = (t) => { const s = t.trim(); return s.length >= z.marke.length && s === z.marke[0].repeat(s.length); };
    const ohne = (t) => { let n = 0; while (n < z.ein && (t[n] === " " || t[n] === "\t")) n++; return t.slice(n); };
    const istMd = /^(?:markdown|mdx?)(?:\s|$)/i.test(z.info);
    let j = i + 1;
    if (istMd) j = markdownEnde(zeilen, i, zu, z.marke);
    else while (j < zeilen.length && !zu(zeilen[j])) j++;
    const code = zeilen.slice(i + 1, j);
    if (j === zeilen.length && !istMd) {
      const k = code.findIndex((t) => t.trimEnd().endsWith(z.marke));
      if (k >= 0) { j = i + 1 + k; code.length = k + 1; code[k] = code[k].trimEnd().slice(0, -z.marke.length); }
    }
    return { ende: Math.min(j, zeilen.length - 1), code: code.map(ohne).join("\n") };
  }

  const codeblock = (code, info) => `<div class="codeblock"><div class="cb-head"><span>${esc(info || "Code")}</span>`
    + T`<button class="cb-copy" type="button" title="Code kopieren" data-label="1">${ic("copy")} Kopieren</button></div>`
    + `<pre><code>${farben(code, info.split(/\s/)[0])}</code></pre></div>`;

  // ---- Tabellen
  // Zellen einer Zeile. Ein „|“ im Code oder als „\|“ trennt nicht.
  function zellen(z) {
    const out = [""];
    codeTeile(z.trim()).forEach((s, i) => {
      if (i % 2) { out[out.length - 1] += s.replaceAll("\\|", "|"); return; }
      s.replaceAll("\\|", "\u0001").split("|").forEach((t, k) => { if (k) out.push(""); out[out.length - 1] += t.replaceAll("\u0001", "|"); });
    });
    if (out.length > 1 && !out[0].trim()) out.shift();
    if (out.length > 1 && !out.at(-1).trim()) out.pop();
    return out.map((t) => t.trim());
  }
  const trennzeile = (z) => z !== undefined && z.includes("|") && z.includes("-") && !/[^\s|:-]/.test(z) && zellen(z).every((t) => /^:?-+:?$/.test(t));
  const zeileMit = (z) => z !== undefined && z.includes("|") && !zaun(z) && !/^\s*(?:#{1,6}\s|>|[-*+•]\s)/.test(z);
  const mitRand = (z) => z !== undefined && z.trimStart()[0] === "|";
  const weiter = (zeilen, i) => { while (i < zeilen.length && leer(zeilen[i])) i++; return i; };

  // Tabelle ab Zeile i oder null. offen: Die Antwort wird noch geschrieben – dann gilt schon der Kopf allein als Tabelle.
  function tabelle(zeilen, i, offen) {
    if (!zeileMit(zeilen[i])) return null;
    const t = mitRand(zeilen[i]) ? weiter(zeilen, i + 1) : i + 1;
    const unfertig = offen && mitRand(zeilen[i]) && (t >= zeilen.length || (t === zeilen.length - 1 && !/[^\s|:-]/.test(zeilen[t])));
    if (!unfertig && !trennzeile(zeilen[t])) return null;
    const kopf = zellen(zeilen[i]), reihen = [];
    const lage = t < zeilen.length ? zellen(zeilen[t]).map((c) => (/^:-+:$/.test(c) ? "mitte" : /-:$/.test(c) ? "rechts" : "")) : [];
    let ende = Math.min(t, zeilen.length - 1);
    for (let j = t + 1; j < zeilen.length; j++) {
      if (leer(zeilen[j])) {                      // Leerzeilen zwischen den Zeilen einer Tabelle überspringen
        j = weiter(zeilen, j);
        if (!mitRand(zeilen[j]) || trennzeile(zeilen[weiter(zeilen, j + 1)])) break;
      }
      if (!zeileMit(zeilen[j])) break;
      reihen.push(zellen(zeilen[j])); ende = j;
    }
    // Hat eine Zeile mehr Zellen als der Kopf, wird die Tabelle breiter: Es darf nichts verschwinden
    const breite = reihen.reduce((n, r) => Math.max(n, r.length), kopf.length);
    const reihe = (r, tag) => `<tr>${Array.from({ length: breite }, (_, k) =>
      `<${tag}${lage[k] ? ` class="${lage[k]}"` : ""}>${inline(r[k] || "").replace(/&lt;br ?\/?&gt;/gi, "<br>")}</${tag}>`).join("")}</tr>`;
    return { ende, html: `<div class="md-tabelle"><table><thead>${reihe(kopf, "th")}</thead><tbody>${reihen.map((r) => reihe(r, "td")).join("")}</tbody></table></div>` };
  }

  // ---- Listen
  // Liste ab Zeile i. Was weiter eingerückt ist als der Punkt, gehört zu ihm: Unterpunkte, Text und Code.
  function liste(zeilen, i, tiefe, offen) {
    const art = (m) => (/\d/.test(m[2]) ? "ol" : "ul");
    const typ = art(zeilen[i].match(PUNKT));
    let html = "", zahl = 0, roh = 0, ende = i;   // zahl: zuletzt angezeigte Nummer, roh: zuletzt geschriebene
    for (let m; i < zeilen.length && (m = zeilen[i].match(PUNKT)) && art(m) === typ && !istLinie(zeilen[i]);) {
      const ein = m[1].length, innen = ein + m[2].length + 1, teil = [m[4]];
      const ohne = (z) => z.slice(Math.min(innen, z.length - z.trimStart().length));
      let j = i, luecke = 0;
      for (let z = m[4]; ;) {
        const f = zaun(z);
        if (f) {                                  // Code im Punkt ganz mitnehmen, auch wenn er nicht eingerückt ist
          const bis = zaunInhalt(zeilen, j, f).ende;
          while (j < bis) teil.push(ohne(zeilen[++j]));
        }
        ende = j;
        luecke = 0;
        while (j + 1 + luecke < zeilen.length && leer(zeilen[j + 1 + luecke])) luecke++;
        const n = zeilen[j + 1 + luecke];
        if (n === undefined || n.length - n.trimStart().length < ein + 2) break;
        for (let k = 0; k < luecke; k++) teil.push("");
        j += luecke + 1;
        teil.push(z = ohne(n));
      }
      let nummer = "";
      if (typ === "ol") {
        // Es gilt die geschriebene Nummer. Nur bei „1. 1. 1.“ (in Markdown üblich) wird weitergezählt.
        const n = parseInt(m[2], 10), neu = !html, soll = neu || n !== roh ? n : zahl + 1;
        if (neu) html = n === 1 ? "<ol>" : `<ol start="${n}">`;
        else if (soll !== zahl + 1) nummer = ` value="${soll}"`;
        zahl = soll; roh = n;
      } else html ||= "<ul>";
      const haken = teil[0].match(/^\[([ xX])\] +(?=\S)/);
      if (haken) teil[0] = teil[0].slice(haken[0].length);
      const inhalt = bloecke(teil, tiefe + 1, offen && ende === zeilen.length - 1).replace(/^<p>([\s\S]*?)<\/p>/, "$1");
      html += `<li${nummer}${haken ? ' class="haken"' : ""}>${haken ? (haken[1] === " " ? "☐ " : "☑ ") : ""}${inhalt}</li>`;
      i = ende + 1 + luecke;                      // eine Leerzeile zwischen zwei Punkten beendet die Liste nicht
    }
    return { ende, html: `${html}</${typ}>` };
  }

  // ---- alles zusammen
  function bloecke(zeilen, tiefe, offen) {
    const out = [];
    for (let i = 0; i < zeilen.length; i++) {
      const z = zeilen[i];
      let m;
      if (leer(z)) continue;
      const f = zaun(z);
      if (f) {
        if (!leer(f.vor)) out.push(bloecke([f.vor], tiefe, false));
        const { ende, code } = zaunInhalt(zeilen, i, f);
        out.push(codeblock(code, f.info));
        i = ende;
        continue;
      }
      if ((m = z.match(/^ {0,3}(#{1,6})\s+(.*)$/))) { out.push(`<h${m[1].length}>${inline(m[2].trim().replace(/ #+$/, ""))}</h${m[1].length}>`); continue; }
      if (istLinie(z)) { out.push("<hr>"); continue; }
      if (tiefe < TIEFE && /^ {0,3}>/.test(z)) {
        const innen = [];
        for (; i < zeilen.length && /^ {0,3}>/.test(zeilen[i]); i++) innen.push(zeilen[i].replace(/^ *> ?/, ""));
        i--;
        out.push(`<blockquote>${bloecke(innen, tiefe + 1, offen && i === zeilen.length - 1)}</blockquote>`);
        continue;
      }
      const block = tiefe < TIEFE && PUNKT.test(z) ? liste(zeilen, i, tiefe, offen) : tabelle(zeilen, i, offen);
      if (block) { out.push(block.html); i = block.ende; continue; }
      out.push(`<p>${inline(z)}</p>`);
    }
    return out.join("");
  }

  return (src, offen) => {
    const s = String(src || "").replace(/[\u0000\u0001]/g, "").replace(/\r\n?/g, "\n");
    const zeilen = s.split("\n");
    for (let i = 0; i < zeilen.length; i++) {      // Einrückung mit Tabs vereinheitlichen, außer im Code
      zeilen[i] = zeilen[i].replace(/^[ \t]+/, (e) => e.replaceAll("\t", "    "));
      const f = zaun(zeilen[i].replace(/^ *(?:[-*+•]|\d{1,9}[.)]) +/, ""));
      if (f) i = zaunInhalt(zeilen, i, f).ende;
    }
    return bloecke(zeilen, 0, !!offen);
  };
})();

// offen: Die Antwort wird gerade noch geschrieben
function md(src, offen = false) { return markdown(src, offen); }
