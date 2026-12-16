"""Musterlösungen der Aufgabensammlung – nur für Tests: Jede versteckte Prüfung muss das Startprojekt
ablehnen und die Musterlösung annehmen."""

LOESUNGEN = {
    "py_median": {"statistik.py": '''def mittelwert(werte):
    if not werte:
        return 0.0
    return sum(werte) / len(werte)


def median(werte):
    if not werte:
        return None
    s = sorted(werte)
    mitte = len(s) // 2
    if len(s) % 2 == 0:
        return (s[mitte - 1] + s[mitte]) / 2
    return s[mitte]
'''},
    "py_roemisch": {"roemisch.py": '''def zu_roemisch(zahl: int) -> str:
    if not 1 <= zahl <= 3999:
        raise ValueError(zahl)
    out = ""
    for wert, z in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                    (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while zahl >= wert:
            out, zahl = out + z, zahl - wert
    return out
'''},
    "py_bestellungen": {"bestellungen.py": '''def lies_bestellungen(text):
    zeilen = [z for z in text.splitlines() if z.strip()][1:]
    out = []
    for z in zeilen:
        a, m, p = z.split(";")
        out.append({"artikel": a.strip(), "menge": int(m), "preis": float(p.replace(",", "."))})
    return out
'''},
    "py_warenkorb": {"warenkorb.py": '''class Warenkorb:
    def __init__(self):
        self.positionen = []

    def hinzufuegen(self, name, preis, menge=1):
        for p in self.positionen:
            if p[0] == name:
                p[2] += menge
                return
        self.positionen.append([name, preis, menge])

    def entfernen(self, name):
        vorher = len(self.positionen)
        self.positionen = [p for p in self.positionen if p[0] != name]
        return len(self.positionen) != vorher

    def anzahl(self):
        return sum(p[2] for p in self.positionen)

    def summe(self):
        return round(sum(p[1] * p[2] for p in self.positionen), 2)
'''},
    "py_slug": {"text.py": '''import re


def slug(text):
    text = text.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
'''},
    "js_datum": {"datum.js": '''function formatiereDatum(d) {
  const tag = String(d.getDate()).padStart(2, "0");
  const monat = String(d.getMonth() + 1).padStart(2, "0");
  return `${tag}.${monat}.${d.getFullYear()}`;
}
module.exports = { formatiereDatum };
'''},
    "js_isbn": {"isbn.js": '''function pruefeIsbn10(text) {
  const s = String(text).replace(/[-\\s]/g, "");
  if (!/^\\d{9}[\\dX]$/.test(s)) return false;
  let summe = 0;
  for (let i = 0; i < 10; i++) summe += (s[i] === "X" ? 10 : +s[i]) * (10 - i);
  return summe % 11 === 0;
}
module.exports = { pruefeIsbn10 };
'''},
    "js_gruppieren": {"listen.js": '''function gruppiereNach(liste, schluessel) {
  const f = typeof schluessel === "function" ? schluessel : (x) => x[schluessel];
  const out = {};
  for (const x of liste) (out[f(x)] = out[f(x)] || []).push(x);
  return out;
}
module.exports = { gruppiereNach };
'''},
    "js_laden": {"laden.js": '''async function ladeAlle(ids, lade) {
  return Promise.all(ids.map((id) => lade(id)));
}
module.exports = { ladeAlle };
'''},
    "js_warteschlange": {"warteschlange.js": '''class Warteschlange {
  constructor() { this.eintraege = []; this.zaehler = 0; }
  einreihen(wert, prioritaet) { this.eintraege.push({ wert, prioritaet, nr: this.zaehler++ }); }
  naechster() {
    if (!this.eintraege.length) return undefined;
    let best = 0;
    this.eintraege.forEach((e, i) => { if (e.prioritaet > this.eintraege[best].prioritaet) best = i; });
    return this.eintraege.splice(best, 1)[0].wert;
  }
  get laenge() { return this.eintraege.length; }
}
module.exports = { Warteschlange };
'''},
    "sql_umsatz": {"umsatz_je_kunde.sql": '''SELECT k.name, ROUND(SUM(b.menge * b.einzelpreis), 2) AS umsatz
FROM kunden k JOIN bestellungen b ON b.kunde_id = k.id
GROUP BY k.id
ORDER BY umsatz DESC;
'''},
    "sql_anzahl": {"bestellungen_je_kunde.sql": '''SELECT k.name, COUNT(b.id) AS anzahl
FROM kunden k
LEFT JOIN bestellungen b ON b.kunde_id = k.id
GROUP BY k.id
ORDER BY k.name;
'''},
    "sql_bewertungen": {"migration.sql": '''CREATE TABLE bewertungen (
    id INTEGER PRIMARY KEY,
    kunde_id INTEGER NOT NULL REFERENCES kunden(id),
    sterne INTEGER NOT NULL CHECK (sterne BETWEEN 1 AND 5),
    kommentar TEXT
);
ALTER TABLE kunden ADD COLUMN email TEXT;
'''},
}

# ---------------------------------------------------------------- schwere Aufgaben
LOESUNGEN.update({
    "py_lager": {
        "preise.py": '''"""Preise und Mengenrabatt."""

PREISE = {"Schraube": 0.10, "Dübel": 0.05, "Bohrer": 4.50, "Hammer": 12.00}


def rabatt(menge: int) -> float:
    if menge >= 50:
        return 0.2
    if menge >= 10:
        return 0.1
    return 0.0


def positionspreis(artikel: str, menge: int) -> float:
    return round(PREISE[artikel] * menge * (1 - rabatt(menge)), 2)
''',
        "bestellung.py": '''"""Bestellungen verarbeiten."""
from lager import BestandFehler, Lager
from preise import positionspreis


def bestellen(lager: Lager, positionen: list[tuple[str, int]]) -> float:
    bedarf: dict[str, int] = {}
    for artikel, menge in positionen:
        bedarf[artikel] = bedarf.get(artikel, 0) + menge
    for artikel, menge in bedarf.items():
        if menge > lager.verfuegbar(artikel):
            raise BestandFehler(f"{artikel}: nur {lager.verfuegbar(artikel)} vorrätig")
    summe = 0.0
    for artikel, menge in positionen:
        lager.abbuchen(artikel, menge)
        summe += positionspreis(artikel, menge)
    return round(summe, 2)
'''},
    "py_ini": {"konfig.py": '''import re


def _wert(w):
    if len(w) >= 2 and w[0] == w[-1] == '"':
        return w[1:-1]
    if re.fullmatch(r"[+-]?\\d+", w):
        return int(w)
    if re.fullmatch(r"[+-]?\\d+\\.\\d+", w):
        return float(w)
    if w.lower() in ("true", "ja"):
        return True
    if w.lower() in ("false", "nein"):
        return False
    return w


def lies_konfig(text: str) -> dict:
    out = {}
    abschnitt = ""
    for nr, zeile in enumerate(text.splitlines(), 1):
        z = zeile.strip()
        if not z or z[0] in ";#":
            continue
        if z.startswith("[") and z.endswith("]"):
            abschnitt = z[1:-1].strip()
            out.setdefault(abschnitt, {})
            continue
        if "=" not in z:
            raise ValueError(f"Zeile {nr}: ungültig: {zeile}")
        k, w = z.split("=", 1)
        k = k.strip().lower()
        if not k:
            raise ValueError(f"Zeile {nr}: Schlüssel fehlt")
        out.setdefault(abschnitt, {})[k] = _wert(w.strip())
    return out
'''},
    "js_ereignisse": {"verteiler.js": '''"use strict";

class Verteiler {
  constructor() {
    this.empfaenger = new Map();
  }

  _liste(name) {
    if (!this.empfaenger.has(name)) this.empfaenger.set(name, []);
    return this.empfaenger.get(name);
  }

  on(name, fn) {
    const eintrag = { fn };
    this._liste(name).push(eintrag);
    return () => this._entferne(name, eintrag);
  }

  once(name, fn) {
    const eintrag = { fn, einmal: true };
    this._liste(name).push(eintrag);
    return () => this._entferne(name, eintrag);
  }

  _entferne(name, eintrag) {
    const l = this.empfaenger.get(name);
    if (!l) return;
    const i = l.indexOf(eintrag);
    if (i >= 0) l.splice(i, 1);
  }

  off(name, fn) {
    const l = this.empfaenger.get(name);
    if (!l) return;
    const i = l.findIndex((e) => e.fn === fn);
    if (i >= 0) l.splice(i, 1);
  }

  emit(name, ...args) {
    const l = (this.empfaenger.get(name) || []).slice();
    const fehler = [];
    for (const e of l) {
      if (e.einmal) this._entferne(name, e);
      try {
        e.fn(...args);
      } catch (err) {
        fehler.push(err);
      }
    }
    if (fehler.length) throw new AggregateError(fehler, `${fehler.length} Empfänger fehlgeschlagen`);
    return l.length > 0;
  }
}

module.exports = { Verteiler };
'''},
    "js_lru": {"speicher.js": '''"use strict";

class Speicher {
  constructor({ kapazitaet, lebensdauer, jetzt } = {}) {
    this.kapazitaet = kapazitaet;
    this.lebensdauer = lebensdauer;
    this.jetzt = jetzt || Date.now;
    this.daten = new Map();
  }

  _abgelaufen(e) {
    return this.lebensdauer !== undefined && this.jetzt() - e.zeit >= this.lebensdauer;
  }

  _aufraeumen() {
    for (const [k, e] of this.daten) if (this._abgelaufen(e)) this.daten.delete(k);
  }

  set(schluessel, wert) {
    this.daten.delete(schluessel);
    this._aufraeumen();
    while (this.kapazitaet !== undefined && this.daten.size >= this.kapazitaet) {
      this.daten.delete(this.daten.keys().next().value);
    }
    this.daten.set(schluessel, { wert, zeit: this.jetzt() });
    return this;
  }

  get(schluessel) {
    const e = this.daten.get(schluessel);
    if (!e) return undefined;
    this.daten.delete(schluessel);
    if (this._abgelaufen(e)) return undefined;
    this.daten.set(schluessel, e);
    return e.wert;
  }

  has(schluessel) {
    const e = this.daten.get(schluessel);
    return !!e && !this._abgelaufen(e);
  }

  delete(schluessel) {
    const e = this.daten.get(schluessel);
    this.daten.delete(schluessel);
    return !!e && !this._abgelaufen(e);
  }

  get size() {
    this._aufraeumen();
    return this.daten.size;
  }
}

module.exports = { Speicher };
'''},
    "sql_bericht": {"bericht.sql": '''SELECT substr(b.datum, 1, 7) AS monat,
       COALESCE(k.stadt, 'unbekannt') AS stadt,
       COUNT(DISTINCT b.id) AS bestellungen,
       ROUND(SUM(p.menge * p.einzelpreis * (1 - b.rabatt_prozent / 100.0)), 2) AS umsatz
FROM bestellungen b
JOIN kunden k ON k.id = b.kunde_id
JOIN positionen p ON p.bestellung_id = b.id
WHERE b.status <> 'storniert' AND b.datum >= '2026-01-01' AND b.datum < '2027-01-01'
GROUP BY monat, COALESCE(k.stadt, 'unbekannt')
ORDER BY monat, umsatz DESC;
'''},
})
