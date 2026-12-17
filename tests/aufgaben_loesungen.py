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

# Umfang „sehr schwer“
LOESUNGEN.update({
    'js_kasse': {'gutscheine.js': '"use strict";\n\n// Liefert { rabatt, versandfrei } für einen Gutscheincode (ohne Code: kein Rabatt).\nfunction gutscheinAnwenden(code, warenwert) {\n  if (code === undefined || code === null || String(code).trim() === "") return { rabatt: 0, versandfrei: false };\n  const roh = String(code).trim();\n  switch (roh.toUpperCase()) {\n    case "PROZENT10": return { rabatt: Math.round(warenwert * 0.1), versandfrei: false };\n    case "FEST5": return { rabatt: Math.min(500, warenwert), versandfrei: false };\n    case "VERSANDFREI": return { rabatt: 0, versandfrei: true };\n    default: throw new Error("Unbekannter Gutschein: " + roh);\n  }\n}\n\nmodule.exports = { gutscheinAnwenden };\n', 'kasse.js': '"use strict";\nconst { versandkosten } = require("./versand");\nconst { gutscheinAnwenden } = require("./gutscheine");\n\nconst VERSANDFREI_AB = 5000; // Cent, nach Abzug des Rabatts\n\nfunction abrechnen(korb, gutschein) {\n  const warenwert = korb.warenwert();\n  const { rabatt, versandfrei } = gutscheinAnwenden(gutschein, warenwert);\n  let versand = 0;\n  if (warenwert > 0 && !versandfrei && warenwert - rabatt < VERSANDFREI_AB) versand = versandkosten(korb.gewicht());\n  return { warenwert, rabatt, versand, gesamt: warenwert - rabatt + versand };\n}\n\nmodule.exports = { abrechnen };\n', 'warenkorb.js': '"use strict";\nconst { artikel } = require("./artikel");\n\nclass Warenkorb {\n  constructor() {\n    this.positionen = [];\n  }\n\n  add(nr, menge = 1) {\n    artikel(nr); // prüft, ob es den Artikel gibt\n    const vorhanden = this.positionen.find((p) => p.nr === nr);\n    if (vorhanden) vorhanden.menge += menge;\n    else this.positionen.push({ nr, menge });\n    return this;\n  }\n\n  warenwert() {\n    return this.positionen.reduce((s, p) => s + artikel(p.nr).preisCent * p.menge, 0);\n  }\n\n  gewicht() {\n    return this.positionen.reduce((s, p) => s + artikel(p.nr).gewichtGramm * p.menge, 0);\n  }\n}\n\nmodule.exports = { Warenkorb };\n'},
    'py_absturz': {'auswertung.py': '"""Summen je Konto."""\nfrom kontenplan import KONTEN\n\n\ndef auswerten(buchungen):\n    summen = {}\n    for buchung in buchungen:\n        name = KONTEN.get(buchung.konto, "Unbekannt")\n        summen[name] = summen.get(name, 0.0) + buchung.betrag\n    return {name: round(wert, 2) for name, wert in summen.items() if wert}\n', 'zeilen.py': '"""Einlesen der CSV-Datei aus der Buchhaltung (Trennzeichen Semikolon)."""\nfrom buchung import Buchung\n\n\ndef betrag_lesen(text):\n    """Deutsches Zahlenformat: 1.234,50 -> 1234.5"""\n    return float(text.strip().replace(".", "").replace(",", "."))\n\n\ndef zerlege(zeile):\n    datum, konto, text, betrag = (t.strip() for t in zeile.rstrip("\\r\\n").split(";"))\n    return Buchung(datum, konto, text, betrag_lesen(betrag))\n\n\ndef lese_buchungen(pfad):\n    with open(pfad, encoding="utf-8") as f:\n        f.readline()          # Kopfzeile\n        return [zerlege(z) for z in f if z.strip()]\n'},
    'py_cent': {'beispiel.py': '"""Beispiel: python beispiel.py"""\nfrom posten import Posten\nfrom rabatt import mit_rabatt\nfrom rechnung import drucke\n\nif __name__ == "__main__":\n    korb = [Posten("Kabel", 250, 3), Posten("Stecker", 5, 7)]\n    print(drucke(korb))\n    print()\n    print(drucke(mit_rabatt(korb, 10)))\n', 'geld.py': '"""Geldbeträge in Cent."""\n\n\ndef formatiere(cent):\n    euro, rest = divmod(int(cent), 100)\n    return f"{euro:,}".replace(",", ".") + f",{rest:02d} €"\n\n\ndef kaufmaennisch(zaehler, nenner):\n    """zaehler / nenner auf ganze Zahl, ab ,5 aufgerundet (nur nicht negative Werte)."""\n    return (2 * zaehler + nenner) // (2 * nenner)\n', 'posten.py': '"""Ein Posten einer Rechnung."""\nfrom dataclasses import dataclass\n\n\n@dataclass\nclass Posten:\n    name: str\n    preis_cent: int\n    menge: int = 1\n\n    def summe(self):\n        return self.preis_cent * self.menge\n', 'rabatt.py': '"""Rabatt auf alle Posten."""\nfrom geld import kaufmaennisch\nfrom posten import Posten\n\n\ndef mit_rabatt(posten_liste, prozent):\n    return [Posten(p.name, kaufmaennisch(p.preis_cent * (100 - prozent), 100), p.menge) for p in posten_liste]\n', 'rechnung.py': '"""Rechnungsbeträge und Ausdruck."""\nfrom geld import formatiere, kaufmaennisch\n\nMWST_PROZENT = 19\n\n\ndef netto(posten):\n    return sum(p.summe() for p in posten)\n\n\ndef steuer(posten):\n    return kaufmaennisch(netto(posten) * MWST_PROZENT, 100)\n\n\ndef brutto(posten):\n    return netto(posten) + steuer(posten)\n\n\ndef drucke(posten):\n    zeilen = [f"{p.name}: {p.menge} x {formatiere(p.preis_cent)} = {formatiere(p.summe())}" for p in posten]\n    zeilen.append(f"Netto: {formatiere(netto(posten))}")\n    zeilen.append(f"MwSt: {formatiere(steuer(posten))}")\n    zeilen.append(f"Brutto: {formatiere(brutto(posten))}")\n    return "\\n".join(zeilen)\n'},
    'py_export': {'export_csv.py': '"""Bestellung als CSV (Semikolon, deutsches Zahlenformat)."""\nfrom summen import berechne_summen\n\n\ndef _zahl(x):\n    return f"{x:.2f}".replace(".", ",")\n\n\ndef als_csv(bestellnr, posten):\n    zeilen = ["bestellung;name;preis;menge;rabatt_prozent"]\n    for p in posten:\n        zeilen.append(f"{bestellnr};{p[\'name\']};{_zahl(p[\'preis\'])};{p[\'menge\']};{p[\'rabatt_prozent\']}")\n    s = berechne_summen(posten)\n    zeilen.append(f"{bestellnr};SUMME netto;{_zahl(s[\'netto\'])};;")\n    zeilen.append(f"{bestellnr};SUMME rabatt;{_zahl(s[\'rabatt\'])};;")\n    zeilen.append(f"{bestellnr};SUMME gesamt;{_zahl(s[\'gesamt\'])};;")\n    return "\\n".join(zeilen)\n', 'export_json.py': '"""Bestellung als JSON."""\nimport json\n\nfrom summen import berechne_summen\n\n\ndef als_json(bestellnr, posten):\n    return json.dumps({"bestellung": bestellnr, "posten": posten, "summen": berechne_summen(posten)}, ensure_ascii=False)\n', 'export_text.py': '"""Bestellung als lesbarer Text."""\nfrom summen import berechne_summen\n\n\ndef als_text(bestellnr, posten):\n    zeilen = [f"Bestellung {bestellnr}"]\n    for p in posten:\n        zeilen.append(f"  {p[\'menge\']} x {p[\'name\']}: {round(p[\'preis\'] * p[\'menge\'], 2):.2f} EUR")\n    s = berechne_summen(posten)\n    zeilen.append(f"Netto:  {s[\'netto\']:.2f} EUR")\n    zeilen.append(f"Rabatt: {s[\'rabatt\']:.2f} EUR")\n    zeilen.append(f"Gesamt: {s[\'gesamt\']:.2f} EUR")\n    return "\\n".join(zeilen)\n', 'summen.py': '"""Summen einer Bestellung – die eine Stelle, an der gerechnet wird."""\n\n\ndef berechne_summen(posten):\n    netto = sum(p["preis"] * p["menge"] for p in posten)\n    rabatt = sum(p["preis"] * p["menge"] * p["rabatt_prozent"] / 100 for p in posten)\n    return {"netto": round(netto, 2), "rabatt": round(rabatt, 2), "gesamt": round(netto - rabatt, 2)}\n'},
    'sql_migration': {'migration.sql': '-- Migration: Vor- und Nachname aus kunden.name (läuft nach schema.sql und daten.sql)\nALTER TABLE kunden ADD COLUMN vorname TEXT;\nALTER TABLE kunden ADD COLUMN nachname TEXT;\n\n-- "Nachname, Vorname"\nUPDATE kunden\nSET nachname = trim(substr(name, 1, instr(name, \',\') - 1)),\n    vorname  = trim(substr(name, instr(name, \',\') + 1))\nWHERE instr(name, \',\') > 0;\n\n-- "Vorname(n) Nachname": rtrim mit allen Zeichen außer Leerzeichen schneidet das letzte Wort ab\nUPDATE kunden\nSET vorname  = trim(rtrim(trim(name), replace(trim(name), \' \', \'\'))),\n    nachname = trim(substr(trim(name), length(rtrim(trim(name), replace(trim(name), \' \', \'\'))) + 1))\nWHERE instr(name, \',\') = 0;\n\nDROP VIEW kunden_umsatz;\nCREATE VIEW kunden_umsatz AS\nSELECT k.nachname, k.vorname, COALESCE(SUM(b.betrag_cent), 0) AS umsatz\nFROM kunden k\nLEFT JOIN bestellungen b ON b.kunde_id = k.id\nGROUP BY k.id;\n', 'top_kunden.sql': 'SELECT nachname, vorname, umsatz\nFROM kunden_umsatz\nORDER BY umsatz DESC, nachname, vorname\nLIMIT 3;\n'},
})
