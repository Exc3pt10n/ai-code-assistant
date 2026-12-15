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
