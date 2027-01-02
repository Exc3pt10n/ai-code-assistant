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

# Aufgaben der Stufe „sprachen“ (C#, PHP, T-SQL, ABAP)
LOESUNGEN.update({
    'cs_warenkorb': {
        'Warenkorb.cs': 'namespace Shop;\n\npublic record Position(string Artikel, decimal Einzelpreis, int Menge);\n\npublic class Warenkorb\n{\n    private readonly List<Position> _positionen = new();\n\n    public IReadOnlyList<Position> Positionen => _positionen;\n\n    public void Hinzufuegen(string artikel, decimal einzelpreis, int menge)\n    {\n        if (menge < 1) throw new ArgumentOutOfRangeException(nameof(menge));\n        if (einzelpreis < 0) throw new ArgumentOutOfRangeException(nameof(einzelpreis));\n        int i = _positionen.FindIndex(p => string.Equals(p.Artikel, artikel, StringComparison.OrdinalIgnoreCase));\n        if (i >= 0) _positionen[i] = _positionen[i] with { Menge = _positionen[i].Menge + menge };\n        else _positionen.Add(new Position(artikel, einzelpreis, menge));\n    }\n\n    public bool Entfernen(string artikel) =>\n        _positionen.RemoveAll(p => string.Equals(p.Artikel, artikel, StringComparison.OrdinalIgnoreCase)) > 0;\n\n    public decimal Summe() => _positionen.Sum(p => p.Einzelpreis * p.Menge);\n\n    public decimal Gesamt(string? gutschein)\n    {\n        decimal w = Summe();\n        if (w >= 100m) w *= 0.95m;\n        if (!string.IsNullOrEmpty(gutschein))\n        {\n            if (!string.Equals(gutschein, "SPAR10", StringComparison.OrdinalIgnoreCase))\n                throw new ArgumentException("unbekannter Gutschein", nameof(gutschein));\n            w -= 10m;\n        }\n        if (w < 0) w = 0;\n        return Math.Round(w, 2, MidpointRounding.AwayFromZero);\n    }\n}\n',
    },
    'php_rechnung': {
        'rechnung.php': '<?php\n// Rechnungsfunktionen für den Hofladen\n\nfunction netto_summe(array $positionen)\n{\n    $summe = 0;\n    foreach ($positionen as $p) {\n        $summe += $p[\'preis\'] * $p[\'menge\'];\n    }\n    return $summe;\n}\n\nfunction _pruefen(array $p): int\n{\n    $satz = $p[\'satz\'] ?? 19;\n    if (!in_array($satz, [7, 19], true) || $p[\'menge\'] < 1 || $p[\'preis\'] < 0) {\n        throw new InvalidArgumentException(\'ungültige Position\');\n    }\n    return $satz;\n}\n\nfunction mwst_aufteilen(array $positionen): array\n{\n    $netto = [];\n    foreach ($positionen as $p) {\n        $satz = _pruefen($p);\n        $netto[$satz] = ($netto[$satz] ?? 0) + $p[\'preis\'] * $p[\'menge\'];\n    }\n    ksort($netto);\n    $out = [];\n    foreach ($netto as $satz => $n) {\n        $out[$satz] = round($n * $satz / 100, 2);\n    }\n    return $out;\n}\n\nfunction _euro($b): string\n{\n    return number_format($b, 2, \',\', \'.\') . \' €\';\n}\n\nfunction rechnung_text(array $positionen): string\n{\n    $z = [];\n    foreach ($positionen as $p) {\n        $z[] = $p[\'artikel\'] . \' x \' . $p[\'menge\'] . \': \' . _euro($p[\'preis\'] * $p[\'menge\']);\n    }\n    $netto = netto_summe($positionen);\n    $mwst = mwst_aufteilen($positionen);\n    $z[] = \'Netto: \' . _euro($netto);\n    foreach ($mwst as $satz => $b) {\n        $z[] = "MwSt $satz %: " . _euro($b);\n    }\n    $z[] = \'Brutto: \' . _euro($netto + array_sum($mwst));\n    return implode("\\n", $z);\n}\n',
    },
    'php_kontakt': {
        'kontakt.php': '<?php\n$fehler = [];\n$werte = [\'name\' => \'\', \'email\' => \'\', \'nachricht\' => \'\'];\n$gesendet = $_SERVER[\'REQUEST_METHOD\'] === \'POST\';\nif ($gesendet) {\n    foreach ($werte as $k => $_) {\n        $werte[$k] = trim((string) ($_POST[$k] ?? \'\'));\n    }\n    if ($werte[\'name\'] === \'\') {\n        $fehler[] = \'Bitte gib deinen Namen an.\';\n    }\n    if (filter_var($werte[\'email\'], FILTER_VALIDATE_EMAIL) === false) {\n        $fehler[] = \'Bitte gib eine gültige E-Mail-Adresse an.\';\n    }\n    if (mb_strlen($werte[\'nachricht\']) < 10) {\n        $fehler[] = \'Die Nachricht muss mindestens 10 Zeichen lang sein.\';\n    }\n    if ($fehler) {\n        http_response_code(422);\n    }\n}\n$h = fn($s) => htmlspecialchars($s, ENT_QUOTES, \'UTF-8\');\n?>\n<!DOCTYPE html>\n<html lang="de">\n<head><meta charset="utf-8"><title>Kontakt</title></head>\n<body>\n<h1>Kontakt</h1>\n<?php if ($gesendet && !$fehler): ?>\n<p class="danke">Danke, <?= $h($werte[\'name\']) ?>!</p>\n<?php else: ?>\n<?php if ($fehler): ?>\n<ul class="fehler"><?php foreach ($fehler as $f): ?><li><?= $h($f) ?></li><?php endforeach; ?></ul>\n<?php endif; ?>\n<form method="post" action="kontakt.php">\n  <label>Name <input name="name" value="<?= $h($werte[\'name\']) ?>"></label>\n  <label>E-Mail <input name="email" type="email" value="<?= $h($werte[\'email\']) ?>"></label>\n  <label>Nachricht <textarea name="nachricht"><?= $h($werte[\'nachricht\']) ?></textarea></label>\n  <button>Senden</button>\n</form>\n<?php endif; ?>\n</body>\n</html>\n',
    },
    'tsql_umsatz': {
        'bericht.sql': "SELECT TOP (3) k.Name AS Kunde, ISNULL(k.Region, N'unbekannt') AS Region, SUM(b.Betrag) AS Umsatz\nFROM dbo.Kunden AS k\nJOIN dbo.Bestellungen AS b ON b.KundeId = k.Id\nWHERE YEAR(b.Datum) = 2026 AND b.Storniert = 0\nGROUP BY k.Name, k.Region\nORDER BY Umsatz DESC, Kunde ASC;\n",
    },
    'abap_mwst': {
        'zcl_mwst.clas.abap': 'CLASS zcl_mwst DEFINITION PUBLIC FINAL CREATE PUBLIC.\n  PUBLIC SECTION.\n    CLASS-METHODS brutto\n      IMPORTING iv_netto         TYPE decfloat34\n                iv_satz          TYPE i\n      RETURNING VALUE(rv_brutto) TYPE decfloat34\n      RAISING   cx_parameter_invalid_range.\nENDCLASS.\n\nCLASS zcl_mwst IMPLEMENTATION.\n  METHOD brutto.\n    IF iv_netto < 0 OR ( iv_satz <> 0 AND iv_satz <> 7 AND iv_satz <> 19 ).\n      RAISE EXCEPTION TYPE cx_parameter_invalid_range.\n    ENDIF.\n    rv_brutto = round( val = iv_netto * ( 100 + iv_satz ) / 100 dec = 2 mode = cl_abap_math=>round_half_up ).\n  ENDMETHOD.\nENDCLASS.\n',
        'zcl_mwst.clas.testclasses.abap': "CLASS ltcl_mwst DEFINITION FINAL FOR TESTING DURATION SHORT RISK LEVEL HARMLESS.\n  PRIVATE SECTION.\n    METHODS satz_19 FOR TESTING RAISING cx_static_check.\n    METHODS satz_7 FOR TESTING RAISING cx_static_check.\n    METHODS satz_0 FOR TESTING RAISING cx_static_check.\n    METHODS satz_16 FOR TESTING.\nENDCLASS.\n\nCLASS ltcl_mwst IMPLEMENTATION.\n  METHOD satz_19.\n    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = 100 iv_satz = 19 ) exp = 119 ).\n  ENDMETHOD.\n  METHOD satz_7.\n    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = '10.01' iv_satz = 7 ) exp = '10.71' ).\n  ENDMETHOD.\n  METHOD satz_0.\n    cl_abap_unit_assert=>assert_equals( act = zcl_mwst=>brutto( iv_netto = 5 iv_satz = 0 ) exp = 5 ).\n  ENDMETHOD.\n  METHOD satz_16.\n    TRY.\n        zcl_mwst=>brutto( iv_netto = 1 iv_satz = 16 ).\n        cl_abap_unit_assert=>fail( 'Ausnahme erwartet' ).\n      CATCH cx_parameter_invalid_range.\n    ENDTRY.\n  ENDMETHOD.\nENDCLASS.\n",
    },
})

# Sprint 12, M1: Projekte ohne Tests mit einem Fehler
LOESUNGEN.update({
    'cs_lager_fehler': {'Lagerbestand.cs': 'namespace Lager;\n\n/// <summary>Bestand je Artikel; Artikelnamen ohne Rücksicht auf Groß-/Kleinschreibung.</summary>\npublic class Lagerbestand\n{\n    private readonly Dictionary<string, int> _bestand = new(StringComparer.OrdinalIgnoreCase);\n\n    public int Bestand(string artikel) => _bestand.TryGetValue(artikel, out var m) ? m : 0;\n\n    public void Zugang(string artikel, int menge)\n    {\n        if (menge < 1) throw new ArgumentOutOfRangeException(nameof(menge), "Menge muss mindestens 1 sein");\n        _bestand[artikel] = Bestand(artikel) + menge;\n    }\n\n    /// <summary>Bucht menge ab. Mehr als vorhanden geht nicht – dann ändert sich nichts.</summary>\n    public void Abbuchen(string artikel, int menge)\n    {\n        if (menge < 1) throw new ArgumentOutOfRangeException(nameof(menge), "Menge muss mindestens 1 sein");\n        var vorhanden = Bestand(artikel);\n        if (menge > vorhanden)\n            throw new InvalidOperationException($"Nicht genug {artikel} auf Lager ({vorhanden})");\n        _bestand[artikel] = vorhanden - menge;\n    }\n\n    /// <summary>Artikel, die schon einmal da waren und jetzt den Bestand 0 haben, alphabetisch.</summary>\n    public List<string> Leer() => _bestand.Where(p => p.Value == 0).Select(p => p.Key).OrderBy(n => n).ToList();\n}\n'},
    'php_kuerzel_fehler': {'namen.php': '<?php\n// Hilfsfunktionen für Namen in der Mitgliederliste.\n\n/** Anfangsbuchstaben aller Namensteile in Großbuchstaben, z. B. "Anna Maria Schmidt" → "AMS". */\nfunction kuerzel(string $name): string\n{\n    $teile = preg_split(\'/\\s+/\', trim($name), -1, PREG_SPLIT_NO_EMPTY);\n    $k = \'\';\n    foreach ($teile as $teil) {\n        $k .= strtoupper($teil[0]);\n    }\n    return $k;\n}\n\n/** "Schmidt, Anna" aus Vor- und Nachname; ohne Vorname nur der Nachname. */\nfunction listenname(string $vorname, string $nachname): string\n{\n    $vorname = trim($vorname);\n    $nachname = trim($nachname);\n    return $vorname === \'\' ? $nachname : $nachname . \', \' . $vorname;\n}\n'},
})


# ---------------------------------------------------------------- UI5
def _ui5(tid: str, datei: str) -> str:
    from pathlib import Path
    return (Path(__file__).parent.parent / "kern/aufgaben" / tid / "start/webapp" / datei).read_text(encoding="utf-8")


_V, _C = "webapp/view/Kunden.view.xml", "webapp/controller/Kunden.controller.js"
_CTRL = '''sap.ui.define([%s], function (%s) {
  "use strict";
  return Controller.extend("demo.kunden.controller.Kunden", {
%s
  });
});
'''
LOESUNGEN.update({
    "ui5_suche": {
        _V: _ui5("ui5_suche", "view/Kunden.view.xml").replace(
            "      <Table", '      <SearchField liveChange=".onSuche" search=".onSuche"/>\n      <Table'),
        _C: _CTRL % ('"sap/ui/core/mvc/Controller", "sap/ui/model/Filter", "sap/ui/model/FilterOperator"',
                     "Controller, Filter, FilterOperator", '''    onSuche: function (oEvent) {
      const s = oEvent.getSource().getValue().trim();
      const f = s ? [new Filter({ and: false, filters: [new Filter("name", FilterOperator.Contains, s),
        new Filter("ort", FilterOperator.Contains, s)] })] : [];
      this.byId("tabelle").getBinding("items").filter(f);
    }''')},
    "ui5_loeschen": {
        _V: _ui5("ui5_loeschen", "view/Kunden.view.xml").replace(
            "        </columns>", '          <Column/>\n        </columns>').replace(
            "            </cells>", '              <Button icon="sap-icon://delete" type="Reject" tooltip="Löschen" press=".onLoeschen"/>\n'
                               "            </cells>"),
        _C: _CTRL % ('"sap/ui/core/mvc/Controller", "sap/m/MessageBox", "sap/m/MessageToast"', "Controller, MessageBox, MessageToast",
                     '''    onLoeschen: function (oEvent) {
      const ctx = oEvent.getSource().getBindingContext(), kunde = ctx.getObject(), modell = ctx.getModel();
      MessageBox.confirm(kunde.name + " löschen?", { onClose: (aktion) => {
        if (aktion !== MessageBox.Action.OK) { return; }
        modell.setProperty("/kunden", modell.getProperty("/kunden").filter((k) => k !== kunde));
        MessageToast.show(kunde.name + " gelöscht");
      } });
    }''')},
    "ui5_leere_seite": {
        _V: _ui5("ui5_leere_seite", "view/Kunden.view.xml").replace('"Primary" onPress', '"Emphasized" press').replace(
            "SearchInput", "SearchField").replace("onSearch=", "search=").replace("emptyText", "noDataText").replace("StatusText", "ObjectStatus"),
        _C: _ui5("ui5_leere_seite", "controller/Kunden.controller.js").replace("sap/m/Toast", "sap/m/MessageToast").replace(
            "Includes", "Contains").replace('"value"', '"query"')},
    "ui5_dialog": {
        _V: _ui5("ui5_dialog", "view/Kunden.view.xml").replace(
            "    <content>", '    <headerContent><Button id="neu" text="Neu" press=".onNeu"/></headerContent>\n    <content>'),
        "webapp/view/NeuerKunde.fragment.xml": '''<core:FragmentDefinition xmlns="sap.m" xmlns:core="sap.ui.core">
  <Dialog id="neuDialog" title="Neuer Kunde">
    <Label text="Name" labelFor="neuName" required="true"/>
    <Input id="neuName"/>
    <Label text="Ort" labelFor="neuOrt"/>
    <Input id="neuOrt"/>
    <beginButton><Button id="neuAnlegen" text="Anlegen" type="Emphasized" press=".onAnlegen"/></beginButton>
    <endButton><Button id="neuAbbrechen" text="Abbrechen" press=".onAbbrechen"/></endButton>
  </Dialog>
</core:FragmentDefinition>
''',
        _C: _CTRL % ('"sap/ui/core/mvc/Controller"', "Controller", '''    onNeu: async function () {
      this._dialog = this._dialog || this.loadFragment({ name: "demo.kunden.view.NeuerKunde" });
      const dialog = await this._dialog;
      this.byId("neuName").setValue("").setValueState("None");
      this.byId("neuOrt").setValue("");
      dialog.open();
    },
    onAnlegen: function () {
      const feld = this.byId("neuName"), name = feld.getValue().trim(), modell = this.getView().getModel();
      if (!name) {
        feld.setValueState("Error").setValueStateText("Bitte einen Namen eingeben");
        return;
      }
      modell.setProperty("/kunden", modell.getProperty("/kunden").concat({ name, ort: this.byId("neuOrt").getValue().trim(), status: "neu" }));
      this.byId("neuDialog").close();
    },
    onAbbrechen: function () {
      this.byId("neuDialog").close();
    }''')},
})


# ---------------------------------------------------------------- SQLScript
def _lies(tid: str, datei: str) -> str:
    from pathlib import Path
    return (Path(__file__).parent.parent / "kern/aufgaben" / tid / "start" / datei).read_text(encoding="utf-8")


LOESUNGEN.update({
    "sqlscript_umsatz": {"db/src/umsatz_je_kunde.hdbprocedure": """PROCEDURE UMSATZ_JE_KUNDE (
  IN IV_JAHR INTEGER,
  IN IV_MINDESTUMSATZ DECIMAL(15,2),
  OUT ET_UMSATZ TABLE (KUNDE_ID INTEGER, NAME NVARCHAR(80), REGION NVARCHAR(20), UMSATZ DECIMAL(15,2), RANG INTEGER)
)
LANGUAGE SQLSCRIPT
SQL SECURITY INVOKER
READS SQL DATA AS
BEGIN
  lt_summe = SELECT KUNDE_ID, SUM(BETRAG) AS UMSATZ
    FROM BESTELLUNGEN
    WHERE YEAR(DATUM) = :iv_jahr AND STATUS <> 'STORNO'
    GROUP BY KUNDE_ID
    HAVING SUM(BETRAG) >= :iv_mindestumsatz;

  et_umsatz = SELECT K.ID AS KUNDE_ID, K.NAME, IFNULL(K.REGION, 'unbekannt') AS REGION, S.UMSATZ,
                     RANK() OVER (ORDER BY S.UMSATZ DESC) AS RANG
    FROM :lt_summe AS S
    INNER JOIN KUNDEN AS K ON K.ID = S.KUNDE_ID;
END
"""},
    "sqlscript_reparieren": {"db/src/offene_betraege.hdbprocedure": _lies("sqlscript_reparieren",
                                                                         "db/src/offene_betraege.hdbprocedure")
                             .replace("    lv_tage = 30;\n", "    lv_tage = 30;\n  END IF;\n")
                             .replace("DATEDIFF(DAY, DATUM, :iv_stichtag) > :lv_tage", "DAYS_BETWEEN(DATUM, :iv_stichtag) >= :lv_tage")
                             .replace("ISNULL(", "IFNULL(").replace("JOIN lt_offen", "JOIN :lt_offen")
                             .replace("GROUP BY K.ID, K.NAME;", "GROUP BY K.ID, K.NAME, K.REGION;")
                             .replace("SELECT SUM(OFFEN) INTO", "SELECT IFNULL(SUM(OFFEN), 0) INTO")},
    "sqlscript_bestand": {"db/src/bestandsverlauf.hdbfunction": """FUNCTION BESTANDSVERLAUF (
  IV_ARTIKEL NVARCHAR(20), IV_VON DATE, IV_BIS DATE
)
RETURNS TABLE (TAG DATE, ZUGANG INTEGER, ABGANG INTEGER, BESTAND INTEGER)
LANGUAGE SQLSCRIPT
SQL SECURITY INVOKER AS
BEGIN
  lt_tage = SELECT TAG, SUM(CASE WHEN ART = 'Z' THEN MENGE ELSE 0 END) AS ZUGANG,
                   SUM(CASE WHEN ART = 'A' THEN MENGE ELSE 0 END) AS ABGANG
    FROM LAGERBEWEGUNGEN
    WHERE ARTIKEL = :iv_artikel AND TAG <= :iv_bis
    GROUP BY TAG;
  lt_verlauf = SELECT TAG, ZUGANG, ABGANG, SUM(ZUGANG - ABGANG) OVER (ORDER BY TAG) AS BESTAND FROM :lt_tage;
  RETURN SELECT TAG, ZUGANG, ABGANG, BESTAND FROM :lt_verlauf WHERE TAG >= :iv_von;
END
"""},
    "sqlscript_amdp": {"src/zcl_rechnungen_amdp.clas.abap": _lies("sqlscript_amdp", "src/zcl_rechnungen_amdp.clas.abap")
                       .replace("        VALUE(et_offen) TYPE tt_offen.\n", """        VALUE(et_offen) TYPE tt_offen.

    METHODS ueberfaellig
      IMPORTING
        VALUE(iv_mandt)    TYPE mandt
        VALUE(iv_stichtag) TYPE d
      EXPORTING
        VALUE(et_faellig)  TYPE tt_faellig.
""").replace("  ENDMETHOD.\n\nENDCLASS.", """  ENDMETHOD.

  METHOD ueberfaellig BY DATABASE PROCEDURE FOR HDB
                      LANGUAGE SQLSCRIPT
                      OPTIONS READ-ONLY
                      USING zrechnungen zkunden.
    lt_summe = SELECT kunde, SUM( betrag ) AS betrag, COUNT( * ) AS anzahl
                 FROM zrechnungen
                WHERE mandt = :iv_mandt AND bezahlt = '' AND faellig_am < :iv_stichtag
                GROUP BY kunde;
    et_faellig = SELECT s.kunde, IFNULL( k.name, '' ) AS name, s.betrag, s.anzahl
                   FROM :lt_summe AS s
                   LEFT OUTER JOIN zkunden AS k ON k.mandt = :iv_mandt AND k.kunde = s.kunde;
  ENDMETHOD.

ENDCLASS.""")},
})


LOESUNGEN.update({
    "abap_sap_alv": {"src/zumsatz_liste.prog.abap": _lies("abap_sap_alv", "src/zumsatz_liste.prog.abap").replace(
        """    LOOP AT ct_umsaetze INTO DATA(ls_umsatz).
      WRITE: / ls_umsatz-kunde, ls_umsatz-name, ls_umsatz-umsatz, ls_umsatz-waehrung.
    ENDLOOP.
""", """    TRY.
        cl_salv_table=>factory(
          IMPORTING r_salv_table = DATA(lo_alv)
          CHANGING  t_table      = ct_umsaetze ).
        lo_alv->get_functions( )->set_all( abap_true ).
        DATA(lo_anzeige) = lo_alv->get_display_settings( ).
        lo_anzeige->set_striped_pattern( abap_true ).
        lo_anzeige->set_list_header( 'Umsatz je Kunde' ).
        DATA(lo_spalten) = lo_alv->get_columns( ).
        lo_spalten->set_optimize( abap_true ).
        lo_spalten->get_column( 'MANDT' )->set_technical( abap_true ).
        lo_alv->get_aggregations( )->add_aggregation( columnname  = 'UMSATZ'
                                                      aggregation = if_salv_c_aggregation=>total ).
        lo_alv->get_sorts( )->add_sort( 'NAME' ).
        lo_alv->display( ).
      CATCH cx_salv_msg cx_salv_not_found cx_salv_data_error cx_salv_existing INTO DATA(lx_fehler).
        MESSAGE lx_fehler->get_text( ) TYPE 'I'.
    ENDTRY.
""")},
    "abap_sap_reparieren": {"src/zbestand_alv.prog.abap": _lies("abap_sap_reparieren", "src/zbestand_alv.prog.abap")
                            .replace("EXPORTING r_salv_table", "IMPORTING r_salv_table")
                            .replace("set_all_functions(", "set_all(").replace("set_zebra(", "set_striped_pattern(")
                            .replace("set_title(", "set_list_header(")
                            .replace("lo_spalten->get_column( 'MATERIAL' )->set_key(",
                                     "CAST cl_salv_column_table( lo_spalten->get_column( 'MATERIAL' ) )->set_key(")
                            .replace("set_column_text(", "set_medium_text(")
                            .replace("column = 'MENGE' descending = abap_true",
                                     "columnname = 'MENGE' sequence = if_salv_c_sort=>sort_down")
                            .replace("cx_salv_message", "cx_salv_msg cx_salv_not_found cx_salv_data_error cx_salv_existing")},
    "abap_sap_mail": {"src/zcl_rechnung_mail.clas.abap": _lies("abap_sap_mail", "src/zcl_rechnung_mail.clas.abap").replace(
        "  METHOD sende.\n", """  METHOD sende.
    TRY.
        DATA(lo_mail) = cl_bcs=>create_persistent( ).
        DATA(lo_dokument) = cl_document_bcs=>create_document(
          i_type    = 'HTM'
          i_text    = it_html
          i_subject = CONV so_obj_des( iv_betreff ) ).
        lo_dokument->add_attachment(
          i_attachment_type    = 'PDF'
          i_attachment_subject = CONV so_obj_des( iv_dateiname )
          i_attachment_size    = CONV so_obj_len( xstrlen( ix_pdf ) )
          i_att_content_hex    = cl_document_bcs=>xstring_to_solix( ix_pdf ) ).
        lo_mail->set_document( lo_dokument ).
        lo_mail->set_message_subject( iv_betreff ).
        lo_mail->add_recipient( cl_cam_address_bcs=>create_internet_address( CONV #( iv_empfaenger ) ) ).
        lo_mail->set_send_immediately( abap_true ).
        lo_mail->send( ).
        COMMIT WORK.
      CATCH cx_bcs INTO DATA(lx_fehler).
        RAISE EXCEPTION TYPE zcx_rechnung_mail
          EXPORTING
            previous = lx_fehler.
    ENDTRY.
""")},
    "abap_sap_http": {"src/zcl_kurs_abruf.clas.abap": _lies("abap_sap_http", "src/zcl_kurs_abruf.clas.abap").replace(
        "  METHOD lies_json.\n", """  METHOD lies_json.
    DATA lv_status TYPE i.

    cl_http_client=>create_by_url(
      EXPORTING
        url                = iv_url
      IMPORTING
        client             = DATA(lo_client)
      EXCEPTIONS
        argument_not_found = 1
        plugin_not_active  = 2
        internal_error     = 3
        OTHERS             = 4 ).
    IF sy-subrc <> 0.
      RAISE EXCEPTION TYPE zcx_kurs_abruf.
    ENDIF.

    lo_client->request->set_method( if_http_request=>co_request_method_get ).
    lo_client->request->set_header_field( name = 'Accept' value = 'application/json' ).

    lo_client->send( EXCEPTIONS http_communication_failure = 1 http_invalid_state = 2 http_processing_failed = 3 OTHERS = 4 ).
    IF sy-subrc = 0.
      lo_client->receive( EXCEPTIONS http_communication_failure = 1 http_invalid_state = 2 http_processing_failed = 3 OTHERS = 4 ).
    ENDIF.
    IF sy-subrc <> 0.
      lo_client->close( ).
      RAISE EXCEPTION TYPE zcx_kurs_abruf.
    ENDIF.

    lo_client->response->get_status( IMPORTING code = lv_status ).
    rv_json = lo_client->response->get_cdata( ).
    lo_client->close( ).
    IF lv_status <> 200.
      RAISE EXCEPTION TYPE zcx_kurs_abruf.
    ENDIF.
""")},
})

from aufgaben_loesungen_weitere import LOESUNGEN as _WEITERE  # noqa: E402

LOESUNGEN.update(_WEITERE)
