"""Webseite bedienen: Schritte (klicken, eingeben, auswählen, Taste, warten) in einer lokalen Seite ausführen.

Gehört zu webansicht.py: gleicher Browser, gleiche Sperren. Alle Schritte laufen in EINEM Aufruf, denn jeder Aufruf
beginnt mit einem leeren Browser.

- Elemente werden über Beschriftung, sichtbaren Text oder CSS-Auswahl gefunden. Passt nichts oder mehreres, bricht der
  Ablauf ab und nennt die vorhandenen Elemente – geraten wird nicht.
- Geklickt und getippt wird mit echten Maus- und Tastenereignissen; verdeckte oder gesperrte Elemente fallen so auf.
- Bedient wird nur die Seite, für die gefragt wurde. Führt ein Klick zu einer anderen lokalen Adresse (anderer Port),
  ist dort Schluss: Das braucht einen eigenen Aufruf und damit eine eigene Freigabe.
- Das Suchskript läuft in einer eigenen Umgebung im Browser, die Skripte der Seite kommen nicht daran.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

from . import sprache

MAX_STEPS = 20
MAX_INPUT = 5000               # Zeichen je Eingabe
FIND_LIMIT = 3.0               # so lange wird auf ein Element gewartet, das noch fehlt, gesperrt oder verdeckt ist
WAIT_LIMIT = 10.0              # höchstens so lange wartet ein „wait“
STEPS_LIMIT = 60.0             # alle Schritte zusammen
SETTLE = 0.3                   # so lange ohne neue Anfragen gilt ein Schritt als fertig
KEYWISE = 60                   # bis zu dieser Länge wird Zeichen für Zeichen getippt

USAGE = ('steps must be a list like [{"do":"type","target":"Name","text":"Anna"},{"do":"click","target":"Save"}]. '
         "do is one of: click, type, select, press, wait.")
_DO = {"click": "click", "tap": "click", "check": "click", "type": "type", "fill": "type", "input": "type", "enter": "type",
       "write": "type", "select": "select", "choose": "select", "press": "press", "key": "press", "wait": "wait",
       "wait_for": "wait", "waitfor": "wait"}
_TARGET = ("target", "selector", "element", "label", "into", "on", "field", "name")
_TEXT = ("text", "value", "key", "option")

# Name → (Taste, Code, Nummer, Text)
_KEYS = {"enter": ("Enter", "Enter", 13, "\r"), "tab": ("Tab", "Tab", 9, ""), "escape": ("Escape", "Escape", 27, ""),
         "backspace": ("Backspace", "Backspace", 8, ""), "delete": ("Delete", "Delete", 46, ""),
         "space": (" ", "Space", 32, " "), "arrowleft": ("ArrowLeft", "ArrowLeft", 37, ""),
         "arrowup": ("ArrowUp", "ArrowUp", 38, ""), "arrowright": ("ArrowRight", "ArrowRight", 39, ""),
         "arrowdown": ("ArrowDown", "ArrowDown", 40, ""), "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""),
         "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, "")}
_KEYS |= {f"f{n}": (f"F{n}", f"F{n}", 111 + n, "") for n in range(1, 13)}
_KEY_ALIAS = {"return": "enter", "esc": "escape", "del": "delete", "left": "arrowleft", "right": "arrowright",
              "up": "arrowup", "down": "arrowdown", "leertaste": "space", "eingabe": "enter"}
_MOD = {"alt": 1, "ctrl": 2, "control": 2, "strg": 2, "shift": 8, "umschalt": 8}
_CLIPBOARD = {"c", "v", "x", "insert", "delete"}       # mit Strg/Umschalt: Zwischenablage des Nutzers


# ---------------------------------------------------------------- Angaben des Modells
def key_of(text: str) -> dict:
    """„Enter“, „a“ oder „Ctrl+K“ → Angaben für den Browser. ValueError, wenn unbekannt."""
    raw = str(text)
    parts = [raw] if len(raw) == 1 else [p.strip() for p in re.split(r"\+(?=.)", raw.strip())]
    mods = 0
    for p in parts[:-1]:
        if p.lower() not in _MOD:
            raise ValueError(f"unknown key '{raw[:40]}'")
        mods |= _MOD[p.lower()]
    last = parts[-1]
    name = _KEY_ALIAS.get(last.lower(), last.lower())
    if mods & 10 and name in _CLIPBOARD and not (mods == 8 and len(name) == 1):
        raise ValueError(f"'{raw[:40]}' is not allowed (clipboard of the user)")
    if name in _KEYS:
        key, code, num, txt = _KEYS[name]
    elif len(last) == 1:
        key = last.upper() if mods & 8 else last
        code = f"Key{last.upper()}" if last.isascii() and last.isalpha() else f"Digit{last}" if last in "0123456789" else ""
        num, txt = ord(last.upper()) if code else 0, key
    else:
        raise ValueError(f"unknown key '{raw[:40]}' – use e.g. Enter, Tab, Escape, ArrowDown or a single character")
    return {"key": key, "code": code, "windowsVirtualKeyCode": num, "modifiers": mods, "text": "" if mods & 3 else txt}


def _pause(v) -> float | None:
    """{"do":"wait","target":"500ms"} oder eine nackte Zahl heißt: einfach warten. „42“ in Anführungszeichen ist Text."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = v / 1000 if v >= 20 else v
    else:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?)", str(v).strip(), re.I)
        if not m:
            return None
        s = float(m.group(1)) / (1000 if m.group(2).lower() == "ms" else 1)
    return min(WAIT_LIMIT, max(0.0, float(s)))


def _one(raw) -> dict:
    if isinstance(raw, str):                                   # „click Speichern“, „type Name: Anna“
        do, _, rest = raw.strip().partition(" ")
        raw = {"do": do, "target": rest.strip()}
        kind = _DO.get(do.lower())
        if kind == "press":
            raw = {"do": do, "text": rest.strip()}
        elif kind in ("type", "select"):
            m = re.match(r"(.+?)(?:\s+=\s+|:\s+)(.*)$", rest, re.S)
            if not m:
                raise ValueError(USAGE)
            raw = {"do": do, "target": m.group(1), "text": m.group(2)}
    if not isinstance(raw, dict):
        raise ValueError(USAGE)
    raw = {str(k).lower(): v for k, v in raw.items()}
    do = next((raw[k] for k in ("do", "action", "type") if str(raw.get(k, "")).lower() in _DO), None)
    if do is None:                                             # {"click": "Speichern"}
        hit = next((k for k in raw if k in _DO), None)
        if hit is None or raw.keys() & {"do", "action"}:
            raise ValueError(USAGE)
        do = hit
        raw = {**raw, ("text" if _DO[hit] == "press" else "target"): raw[hit]} \
            if not any(k in raw for k in _TARGET) or _DO[hit] == "press" else {**raw, "text": raw[hit]}
    do = _DO[str(do).lower()]
    target = next((raw[k] for k in _TARGET if raw.get(k) not in (None, "")), "")
    text = next((raw[k] for k in _TEXT if raw.get(k) is not None), None)
    if do == "wait":
        what = target if target != "" else text if text is not None else ""
        pause = _pause(what)
        if pause is not None:
            return {"do": do, "target": "", "text": "", "pause": pause}
        target, text = what, ""
    elif do == "press" and text is None:
        target, text = "", target
    if isinstance(target, (dict, list)) or isinstance(text, (dict, list)):
        raise ValueError(USAGE)
    target, text = str(target).strip()[:300], ("true" if text is True else str(text if text is not None else ""))
    if do != "press" and not target:
        raise ValueError(f"The step '{do}' needs a target. " + USAGE)
    if do == "select" and not text.strip():
        raise ValueError("The step 'select' needs text (the option to choose).")
    if len(text) > MAX_INPUT:
        raise ValueError(f"The text of a step can have at most {MAX_INPUT} characters.")
    if do == "press":
        key_of(text)
    return {"do": do, "target": target, "text": text}


def steps_from(raw) -> list[dict]:
    """Schritte prüfen und vereinheitlichen, BEVOR gefragt oder ein Browser gestartet wird. ValueError bei Fehlern."""
    if isinstance(raw, str) and raw.strip()[:1] in ("[", "{"):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ValueError(USAGE) from None
    if raw is None or raw == "":
        return []
    if isinstance(raw, (dict, str)):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError(USAGE)
    if len(raw) > MAX_STEPS:
        raise ValueError(f"At most {MAX_STEPS} steps per call.")
    return [_one(s) for s in raw]


def acts(steps: list[dict]) -> bool:
    """Bedienen die Schritte die Seite? Nur warten ändert nichts und zählt als Ansehen."""
    return any(s["do"] != "wait" for s in steps)


def label(s: dict) -> str:
    """Ein Schritt auf Deutsch, für die Rückfrage."""
    t, x = s["target"], s["text"]
    if s["do"] == "click":
        return sprache.t("Klicke auf „{0}“", t) + (sprache.t(" und bestätige die Rückfrage der Seite") if _accept(s) else "")
    if s["do"] == "type":
        return sprache.t("Schreibe „{0}“ in „{1}“", x, t) if x else sprache.t("Leere „{0}“", t)
    if s["do"] == "select":
        return sprache.t("Wähle „{0}“ in „{1}“", x, t)
    if s["do"] == "press":
        return sprache.t("Drücke {0}", 'Leertaste' if x == ' ' else x) + (sprache.t(" in „{0}“", t) if t else "")
    return sprache.t("Warte {0} s", f"{s['pause']:g}") if "pause" in s else sprache.t("Warte auf „{0}“", t)


def _accept(s: dict) -> bool:
    return s["do"] == "click" and s["text"].strip().lower() in ("ok", "yes", "ja", "accept")


# ---------------------------------------------------------------- Suche in der Seite
_JS = r"""(a) => {
  const here = location.protocol === "file:" ? "file:" : location.protocol + "//" + location.port;
  if (a.from !== here && a.do !== "wait") return {state: "elsewhere", url: String(location.href)};
  const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const cmp = (s) => { const n = norm(s).toLowerCase(); return n.replace(/[\s:*]+$/, "") || n; };
  const clip = (s, n) => { s = norm(s).replace(/"/g, "'"); return s.length > n ? s.slice(0, n) + "…" : s; };
  const roots = [document];                                   // samt offener Shadow-Bereiche
  for (let i = 0; i < roots.length; i++)
    for (const e of roots[i].querySelectorAll("*")) if (e.shadowRoot) roots.push(e.shadowRoot);
  const all = (sel) => roots.flatMap((r) => [...r.querySelectorAll(sel)]);
  const seen = (e) => {
    const r = e.getBoundingClientRect();
    return r.width >= 1 && r.height >= 1 && (!e.checkVisibility || e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}));
  };
  const EDIT = "input:not([type=hidden],[type=button],[type=submit],[type=reset],[type=image],[type=checkbox],[type=radio])," +
    "textarea,[contenteditable='']:not(body),[contenteditable=true]:not(body),[contenteditable=plaintext-only]";
  const CONTROL = "a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=''],[contenteditable=true]," +
    "[contenteditable=plaintext-only],[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab]," +
    "[role=menuitem],[role=option],[role=combobox],[onclick],[tabindex]:not([tabindex='-1'])";
  const FRAME = "iframe,frame,object,embed";
  const pool = {type: EDIT, select: "select"}[a.do] || CONTROL;
  const usable = (e) => seen(e) || [...(e.labels || [])].some(seen);
  const words = (n) => [...n.childNodes].map((c) => c.nodeType === 3 ? c.data :
    c.nodeType === 1 && !c.matches("select,textarea,script,style,button") ? words(c) : "").join("");
  const tick = (e) => e.matches("input[type=checkbox],input[type=radio]");
  const beside = (e) => {                                     // Feld ohne Beschriftung: Text davor (Häkchen: dahinter)
    const go = tick(e) ? "nextSibling" : "previousSibling";
    let p = e[go], t = "";
    while (p && p.nodeType === 3 && !norm(p.data)) p = p[go];
    if (p && (p.nodeType === 3 || p.nodeType === 1 && !p.matches(CONTROL + ",br,script,style"))) t = norm(p.textContent);
    const cell = e.closest("td");
    if (!t && cell && cell.previousElementSibling) t = norm(cell.previousElementSibling.textContent);
    return t.length > 80 ? "" : t;
  };
  const names = (e) => {
    const field = e.matches("input,select,textarea") || e.isContentEditable, out = [];
    for (const l of e.labels || []) out.push(words(l));
    for (const id of (e.getAttribute("aria-labelledby") || "").split(/\s+/)) {
      const l = id && e.getRootNode().getElementById(id);
      if (l) out.push(l.textContent);
    }
    out.push(e.getAttribute("aria-label"));
    if (e.matches("input[type=submit],input[type=button],input[type=reset]")) out.push(e.value || {submit: "Submit", reset: "Reset"}[e.type]);
    if (!field) out.push(e.innerText || e.textContent);
    out.push(e.placeholder, e.title, e.getAttribute("alt"));
    for (const i of field ? [] : e.querySelectorAll("img[alt],svg title,[aria-label],[title]"))
      out.push(i.alt || i.getAttribute("aria-label") || i.getAttribute("title") || i.textContent);
    if (field && !out.some(norm)) out.push(beside(e));
    out.push(e.getAttribute("name"), e.id);
    return out.map(norm).filter(Boolean);
  };
  const path = (e) => {                                       // kürzeste eindeutige CSS-Auswahl
    const one = (s) => all(s).length === 1;
    if (e.id && one("#" + CSS.escape(e.id))) return "#" + CSS.escape(e.id);
    const tag = e.localName, nm = e.getAttribute("name");
    if (nm && one(`${tag}[name=${JSON.stringify(nm)}]`)) return `${tag}[name=${JSON.stringify(nm)}]`;
    let sel = "";
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) {
      if (n !== e && n.id && one("#" + CSS.escape(n.id))) { sel = "#" + CSS.escape(n.id) + " > " + sel; break; }
      const same = n.parentNode ? [...n.parentNode.children].filter((x) => x.localName === n.localName) : [n];
      sel = n.localName + (same.length > 1 ? `:nth-of-type(${same.indexOf(n) + 1})` : "") + (sel ? " > " + sel : "");
      if (one(sel)) break;
    }
    return sel;
  };
  const kind = (e) => e.localName === "a" ? "link" : e.localName === "input" ? (e.type === "submit" ? "button" : e.type === "text" ?
    "text field" : e.type) : e.localName === "textarea" ? "text field" : e.getAttribute("role") || e.localName;
  const show = (e, sel) => {
    const n = names(e)[0] || "";
    let s = `${kind(e)} "${clip(n, 40)}"`;
    if (e.localName === "select") s += ` (options: ${clip([...e.options].slice(0, 8).map((o) => o.text).join(" | "), 100)})`;
    if (e.matches(":disabled")) s += " (disabled)";
    if (sel) {
      const box = e.closest("tr,li,article,fieldset,form,section");
      const near = box ? clip(box.innerText, 50) : "";
      if (near && near !== clip(n, 50)) s += ` in "${near}"`;
      s += ` → ${path(e)}`;
    }
    return s;
  };
  const listed = (els, always) => {
    const n = {};
    for (const e of els) { const k = cmp(names(e)[0]); n[k] = (n[k] || 0) + 1; }
    return {list: els.slice(0, a.max).map((e) => show(e, always || !names(e)[0] || n[cmp(names(e)[0])] > 1)), total: els.length};
  };
  const css = (sel) => { try { return all(sel); } catch { return []; } };
  const looksCss = (t) => /^[#.\[]|^[\w-]*[#.\[][\w-]|[>\]]|:(nth|first|last|not|has)/.test(t);
  const inner = (m) => m.filter((e) => !m.some((o) => o !== e && e.contains(o)));
  const byText = (els, want) => {
    const w = cmp(want);
    const named = els.map((e) => [e, names(e).map(cmp)]);
    // Genauer Treffer zuerst; Teile nur bei längeren Angaben, sonst träfe „1“ auch „10“
    for (const hit of [(n) => n === w, (n) => w.length > 2 && n.length < 400 && n.includes(w)]) {
      const m = named.filter(([, ns]) => ns.some(hit)).map(([e]) => e);
      const open = m.filter(usable);
      if (open.length) return inner(open);
      if (m.length) return m;
    }
    return [];
  };
  const locate = () => {
    let t = a.target.replace(/^(text|label)=/i, "").replace(/^(["'„“])(.+)["'“”]$/, "$2");
    const has = /^(.*?):(?:has-text|contains|text|text-is)\((["']?)(.*)\2\)$/i.exec(t);
    if (has) return byText(has[1] ? css(has[1]) : all(pool), has[3]);
    const fits = (els) => a.do === "type" || a.do === "select" ? els.filter((e) => e.matches(pool)) : els;
    if (looksCss(t)) { const m = fits(css(t)); if (m.length) return m; }
    let m = byText(all(pool), t);
    if (!m.length && a.do === "click")                        // z. B. <div> mit Klick-Funktion aus einem Skript
      m = inner(all("body *").filter((e) => !e.matches("script,style,option") && !e.querySelector("*:not(b,i,span,em,strong,small,br,svg,svg *)") &&
        cmp(e.innerText) === cmp(t)));
    return m.length ? m : fits(css(t));
  };
  const deep = (x, y) => {
    let h = document.elementFromPoint(x, y);
    while (h && h.shadowRoot) { const n = h.shadowRoot.elementFromPoint(x, y); if (!n || n === h) break; h = n; }
    return h;
  };
  const shadowed = (outer, e) => { for (let n = e; n; n = n.getRootNode().host) if (outer.contains(n)) return true; return false; };
  const fire = (e) => { for (const t of ["input", "change"]) e.dispatchEvent(new Event(t, {bubbles: true, composed: true})); };

  if (a.do === "value") {
    const e = roots.map((r) => r.activeElement).filter((e) => e && !e.shadowRoot).pop();
    return {state: "ok", value: !e || e.type === "password" ? null : "value" in e ? e.value : null};
  }
  if (a.do === "fields") {
    return {state: "ok", list: all("input,textarea").filter((e) => seen(e) && e.value && !tick(e) && !["password", "hidden", "submit",
      "button", "reset", "image", "file"].includes(e.type)).slice(0, 8).map((e) => `${clip(names(e)[0], 40) || path(e)} = "${clip(e.value, 60)}"`)};
  }
  if (a.do === "wait") {
    const w = cmp(a.target.replace(/^text=/i, ""));
    const text = roots.map((r) => r === document ? (document.body ? document.body.innerText : document.documentElement.textContent) :
      [...r.children].map((c) => c.innerText || "").join(" ")).join(" ");
    return {state: norm(text).toLowerCase().includes(w) || all("input,textarea").some((e) => seen(e) && e.type !== "password" &&
      norm(e.value).toLowerCase().includes(w)) || looksCss(a.target) && css(a.target).some(seen) ? "ok" : "none"};
  }
  let e = null;
  if (a.target) {
    const m = locate(), open = m.filter(usable);
    if (!m.length) return {state: "none", ...listed(all(pool).filter(usable), false)};
    if (!open.length) return {state: "hidden"};
    if (open.length > 1) return {state: "many", ...listed(open, true)};
    e = open[0];
    if (e.matches(":disabled") || e.getAttribute("aria-disabled") === "true") return {state: "disabled", what: show(e)};
    if (e.matches(FRAME)) return {state: "frame"};
    if (e.type === "file") return {state: "file"};
  }
  if (a.do === "press") {
    if (e) e.focus();
    return document.activeElement && document.activeElement.matches(FRAME) ? {state: "frame"} : {state: "ok"};
  }
  if (a.do === "select") {
    const w = cmp(a.text), opts = [...e.options];
    let o = opts.filter((o) => cmp(o.text) === w || cmp(o.value) === w);
    if (!o.length) o = opts.filter((o) => cmp(o.text).includes(w));
    if (o.length !== 1) return {state: "option", list: opts.slice(0, a.max).map((o) => `"${clip(o.text, 40)}"`), total: opts.length};
    if (o[0].disabled) return {state: "disabled", what: `option "${clip(o[0].text, 40)}"`};
    e.focus();
    if (e.multiple) o[0].selected = true; else e.selectedIndex = o[0].index;
    fire(e);
    return {state: "ok"};
  }
  if (a.do === "type") {
    if (e.readOnly) return {state: "readonly"};
    e.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
    e.focus();
    if (["date", "time", "datetime-local", "month", "week", "range", "color"].includes(e.type)) {
      const old = e.value;
      e.value = a.text;
      if (a.text && !e.value) { e.value = old; return {state: "format", what: e.type}; }
      fire(e);
      return {state: "done", value: e.value};
    }
    if ("value" in e) e.select();
    else { const s = getSelection(); s.removeAllRanges(); const r = document.createRange(); r.selectNodeContents(e); s.addRange(r); }
    return {state: "ok"};
  }
  if (e.localName === "select") return {state: "useselect"};
  const c = seen(e) ? e : [...e.labels].find(seen);
  c.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
  const r = [...c.getClientRects()].find((r) => r.width >= 1 && r.height >= 1) || c.getBoundingClientRect();
  const x = Math.min(innerWidth - 1, Math.max(0, r.x + r.width / 2)), y = Math.min(innerHeight - 1, Math.max(0, r.y + r.height / 2));
  const h = deep(x, y);
  if (h && h.matches(FRAME)) return {state: "frame"};
  if (!h || !(shadowed(c, h) || h.contains(c) || [...(e.labels || [])].some((l) => l.contains(h))))
    return {state: "covered", what: h ? show(h, false) : "nothing"};
  return {state: "ok", x, y};
}"""

_WHY = {
    "hidden": ("the element exists but is not visible", "nicht sichtbar"),
    "file": ("file fields cannot be filled here", "Dateiauswahl geht hier nicht"),
    "frame": ("content of embedded frames cannot be operated; open the frame's own URL instead", "eingebetteter Rahmen"),
    "readonly": ("the field is read-only", "Feld ist schreibgeschützt"),
    "useselect": ("this is a selection list; use do=select with text=option", "Auswahlliste"),
}


class _Failed(Exception):
    """Ein Schritt geht nicht: (Text für das Modell, kurz auf Deutsch, Elemente)."""

    def __init__(self, text: str, short: str, items: list | None = None, total: int = 0):
        super().__init__(text)
        self.short, self.items, self.total = short, items or [], total


def _origin(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    if u.scheme == "file":
        return "file:"
    port = u.port
    return f"{u.scheme}://" + ("" if port in (None, {"http": 80, "https": 443}.get(u.scheme)) else ":" + str(port)).lstrip(":")


class _Run:
    def __init__(self, br, w, session: str, url: str):
        self.br, self.w, self.session, self.origin = br, w, session, _origin(url)
        self.end = time.monotonic() + STEPS_LIMIT

    # ---- Seite fragen ----
    def ask(self, do: str, target: str = "", text: str = "", limit: float = 5.0) -> dict:
        """Skript in eigener Umgebung ausführen. Wechselt die Seite gerade, wird es kurz darauf noch einmal versucht."""
        from .webansicht import ViewError
        arg = json.dumps({"do": do, "target": target, "text": text, "from": self.origin, "max": 25 if do != "select" else 15})
        end = time.monotonic() + limit
        while True:
            try:
                ctx = self.br.call("Page.createIsolatedWorld", {"frameId": self.w.frame, "worldName": "aica"},
                                   self.session)["executionContextId"]
                r = self.br.call("Runtime.evaluate", {"expression": f"({_JS})({arg})", "returnByValue": True,
                                                      "contextId": ctx}, self.session)
                if "exceptionDetails" not in r:
                    return r["result"]["value"]
                why = (r["exceptionDetails"].get("exception") or {}).get("description") or sprache.t("Fehler")
                if time.monotonic() > end:
                    raise ViewError(sprache.t("Die Suche in der Seite ist fehlgeschlagen ({0}).", why[:200]))
            except ViewError:
                if self.br.should_stop() or self.w.crashed or time.monotonic() > end:
                    raise
            self.pump(0.1)

    def pump(self, seconds: float):
        self.br.pump(lambda: self.w.crashed, time.monotonic() + seconds)

    def settle(self):
        """Nach einem Schritt warten, bis die Seite wieder ruhig ist; ein Seitenwechsel darf länger dauern."""
        from . import webansicht
        w, start = self.w, time.monotonic()
        w.quiet_since = max(w.quiet_since, start)
        self.br.pump(lambda: w.crashed or (not w.loading and (time.monotonic() - start > webansicht.QUIET_LIMIT or (
            not w.open and time.monotonic() - w.quiet_since >= SETTLE))), min(self.end, start + webansicht.LOAD_LIMIT))

    # ---- Schritte ----
    def find(self, s: dict) -> dict:
        """Element suchen; fehlt es noch, ist es gesperrt oder verdeckt, kurz warten – Seiten bauen sich oft nach und nach auf."""
        end, last = min(self.end, time.monotonic() + FIND_LIMIT), None
        while True:
            r = self.ask(s["do"], s["target"], s["text"])
            state, late = r["state"], time.monotonic() >= end
            if state == "done" or state == "ok" and (s["do"] != "click" or (r["x"], r["y"]) == last or late):
                return r                                      # Klick erst, wenn das Element stillsteht
            last = (r.get("x"), r.get("y"))
            if state not in ("ok", "none", "hidden", "disabled", "covered") or late:
                break
            self.pump(0.06 if state == "ok" else 0.2)
        items, total = r.get("list") or [], r.get("total") or 0
        if state == "none":
            raise _Failed("not found. " + ({"type": "Fields", "select": "Selection lists"}.get(s["do"], "Elements")
                                           + " on the page" if items else "The page has no such elements."),
                          sprache.t("nicht gefunden"), items, total)
        if state == "many":
            raise _Failed(f"{total} elements match. Repeat with one of these CSS selectors as target", "mehrdeutig", items, total)
        if state == "option":
            raise _Failed("no single option matches. Options", sprache.t("Auswahl nicht gefunden"), items, total)
        if state == "elsewhere":
            raise _Failed(f"the page is now at {r['url'][:200]}. The steps are only allowed for the address they started at; "
                          "call view_page with that address to continue there", sprache.t("andere Adresse, braucht eigenen Aufruf"))
        if state == "disabled":
            raise _Failed(f"{r['what']} is disabled", sprache.t("gesperrt"))
        if state == "covered":
            raise _Failed(f"the element is covered by: {r['what']}", sprache.t("verdeckt"))
        if state == "format":
            how = {"date": "2026-12-31", "time": "14:30", "datetime-local": "2026-12-31T14:30", "month": "2026-12",
                   "week": "2026-W52", "color": "#ff0000"}.get(r["what"], "a number")
            raise _Failed(f"a {r['what']} field needs a value like {how}", sprache.t("Wert passt nicht"))
        raise _Failed(_WHY[state][0], sprache.t(_WHY[state][1]))

    def key(self, k: dict, wait: bool = True):
        base = {x: k[x] for x in ("key", "code", "windowsVirtualKeyCode", "modifiers")}
        down = {**base, "type": "keyDown" if k["text"] else "rawKeyDown"} | ({"text": k["text"]} if k["text"] else {})
        self.br.send("Input.dispatchKeyEvent", down, self.session)
        up = {**base, "type": "keyUp"}
        if wait:
            self.br.call("Input.dispatchKeyEvent", up, self.session, 10)
        else:
            self.br.send("Input.dispatchKeyEvent", up, self.session)

    def step(self, s: dict) -> str:
        """Einen Schritt ausführen; liefert einen Hinweis für den Bericht oder „“."""
        do = s["do"]
        if "pause" in s:
            self.pump(min(s["pause"], max(0.0, self.end - time.monotonic())))
            return ""
        if do == "wait":
            end = min(self.end, time.monotonic() + WAIT_LIMIT)
            while self.ask("wait", s["target"])["state"] != "ok":
                if time.monotonic() >= end:
                    raise _Failed(f"did not appear within {WAIT_LIMIT:.0f} seconds", sprache.t("nicht erschienen"))
                self.pump(0.2)
            return ""
        r = self.find(s)
        note = ""
        if do == "click":
            mouse = {"x": r["x"], "y": r["y"], "button": "left", "clickCount": 1}
            self.br.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": r["x"], "y": r["y"]}, self.session)
            self.br.send("Input.dispatchMouseEvent", {**mouse, "type": "mousePressed", "buttons": 1}, self.session)
            self.br.call("Input.dispatchMouseEvent", {**mouse, "type": "mouseReleased"}, self.session, 10)
        elif do == "press":
            self.key(key_of(s["text"]))
        elif do == "type":
            if r["state"] == "ok":
                self.write(s["text"])
                r = self.ask("value")
            got = r.get("value")
            if got is not None and got.replace("\r\n", "\n") != s["text"]:
                note = f"the field now contains \"{got[:60]}\""
        self.settle()
        return note

    def write(self, text: str):
        if not text:
            return self.key(key_of("Delete"))
        if len(text) > KEYWISE:                               # langer Text auf einmal, das letzte Zeichen als Taste
            self.br.call("Input.insertText", {"text": text[:-1]}, self.session, 10)
            text = text[-1]
        for i, c in enumerate(text):
            k = key_of("Enter") if c == "\n" else key_of("Tab") if c == "\t" else key_of(c)
            self.key(k, wait=i == len(text) - 1)


def run(br, w, session: str, url: str, steps: list[dict]) -> dict:
    """Alle Schritte ausführen. Liefert {"total", "done", "notes", "failed", "short", "items", "more", "fields"}."""
    from .webansicht import ViewError
    out: dict = {"total": len(steps), "done": 0, "notes": [], "failed": "", "short": "", "items": [], "more": 0, "fields": []}
    r = _Run(br, w, session, url)
    br.send("Emulation.setFocusEmulationEnabled", {"enabled": True}, session)
    br.send("Page.setInterceptFileChooserDialog", {"enabled": True}, session)      # nie ein Dateifenster öffnen
    for n, s in enumerate(steps, 1):
        name = s["do"] + (f' "{s["target"]}"' if s["target"] else f' {s["text"]}' if s["do"] == "press" else "")
        w.accept, w.left_page, before = _accept(s), "", (len(w.dialogs), len(w.windows))
        try:
            if time.monotonic() >= r.end:
                raise _Failed(f"the time limit of {STEPS_LIMIT:.0f} seconds for all steps is over", sprache.t("Zeit abgelaufen"))
            note = r.step(s)
        except _Failed as e:
            out.update(failed=f"Step {n} ({name}) failed: {e}", short=e.short, items=e.items, more=e.total - len(e.items))
            break
        except TimeoutError:
            raise ViewError(sprache.t("Nach Schritt {0} ({1}) reagiert die Seite nicht mehr, vielleicht wegen einer "
                              "Endlosschleife in ihrem Skript.", n, name)) from None
        if w.crashed:
            raise ViewError(sprache.t("Die Seite ist nach Schritt {0} ({1}) abgestürzt.", n, name))
        out["done"] = n
        notes = [note] if note else []
        if w.left_page:
            notes.append(f"the page wanted to go to {w.left_page}, which is blocked")
        if len(w.windows) > before[1]:
            notes.append(f"it wanted to open a new window ({w.windows[-1]}), which is blocked; open that URL with view_page")
        if len(w.dialogs) > before[0] and w.dialogs[-1].startswith(("confirm", "beforeunload")) and not w.accept:
            notes.append('the page asked for confirmation and got "Cancel"; to accept, add "text":"ok" to this click')
        out["notes"] += [f"Step {n} ({name}): {x}." for x in notes]
    w.accept = False
    try:
        out["fields"] = r.ask("fields").get("list") or []
    except TimeoutError:
        raise ViewError(sprache.t("Nach den Schritten reagiert die Seite nicht mehr.")) from None
    return out


def report(b: dict) -> str:
    """Abschnitt für das Modell: Ergebnis der Schritte."""
    out = [f"Steps: all {b['total']} done." if not b["failed"] else
           f"Steps: {b['done']} of {b['total']} done. {b['failed']}" + (":" if b["items"] else "")]
    out += ["- " + i for i in b["items"]] + ([f"- … and {b['more']} more"] if b["items"] and b["more"] > 0 else [])
    return "\n".join(out + b["notes"] + (["Field values now: " + "; ".join(b["fields"])] if b["fields"] else []))


def summary(b: dict) -> str:
    if b["failed"]:
        return sprache.t("Schritt {0} von {1} nicht möglich: {2}", b['done'] + 1, b['total'], b['short'])
    return sprache.t("1 Schritt ausgeführt") if b["total"] == 1 else sprache.t("{0} Schritte ausgeführt", b['total'])
