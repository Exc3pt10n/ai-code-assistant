"""VBA-Quelltext aus einer vbaProject.bin lesen. Nur lesen: Hier wird nie etwas ausgeführt.

Der Aufbau ist von Microsoft veröffentlicht: außen eine Verbunddatei (MS-CFB, ein kleines Dateisystem aus Sektoren), innen
der Ordner „VBA“ mit dem Verzeichnis „dir“ und je Modul einem gepackten Text (MS-OVBA). Die Datei kann von Fremden stammen:
Ketten dürfen nicht im Kreis laufen, und entpackt wird höchstens MAX_TEXT.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

MAX_PROJEKT = 40 * 1024 * 1024
MAX_TEXT = 8 * 1024 * 1024             # Quelltext aller Module zusammen
MAX_MODULE = 1000
_FREI = 0xFFFFFFFA                     # ab hier sind Sektornummern Kennzeichen: Ende der Kette, frei, FAT
KENNUNG = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class VbaFehler(ValueError):
    pass


@dataclass
class Modul:
    name: str
    text: str
    dokument: bool = False             # gehört zu einem Blatt, zur Arbeitsmappe, zu einem Formular oder ist eine Klasse


# ------------------------------------------------------------------------------------------- Verbunddatei
class _Verbund:
    def __init__(self, d: bytes):
        if len(d) < 512 or d[:8] != KENNUNG:
            raise VbaFehler("no compound file")
        self.d = d
        sektor, mini = struct.unpack_from("<HH", d, 30)
        if sektor not in (9, 12) or mini != 6:
            raise VbaFehler("sector size")
        self.gross = 1 << sektor
        erste_dir, _, self.grenze, erste_mini, _, erste_difat, _ = struct.unpack_from("<7I", d, 48)
        self.anzahl = max(0, len(d) // self.gross - 1) + 1
        fat_sektoren = [s for s in struct.unpack_from("<109I", d, 76) if s < _FREI]
        gesehen = set()
        while erste_difat < _FREI and erste_difat not in gesehen:
            gesehen.add(erste_difat)
            teil = self._zahlen(self._sektor(erste_difat))
            fat_sektoren += [s for s in teil[:-1] if s < _FREI]
            erste_difat = teil[-1]
        if len(fat_sektoren) > self.anzahl:
            raise VbaFehler("allocation table")
        self.fat = [x for s in fat_sektoren for x in self._zahlen(self._sektor(s))]
        self.eintraege = self._verzeichnis(self._kette(erste_dir))
        self.minifat = self._zahlen(self._kette(erste_mini)) if erste_mini < _FREI else ()
        wurzel = self.eintraege[0] if self.eintraege else None
        if not wurzel or wurzel[1] != 5:
            raise VbaFehler("no root entry")
        self.mini = self._kette(wurzel[5]) if wurzel[5] < _FREI else b""

    @staticmethod
    def _zahlen(b: bytes) -> tuple[int, ...]:
        return struct.unpack(f"<{len(b) // 4}I", b[:len(b) // 4 * 4])

    def _sektor(self, n: int) -> bytes:
        s = self.d[(n + 1) * self.gross:(n + 2) * self.gross]
        if not s:
            raise VbaFehler("sector outside the file")
        return s.ljust(self.gross, b"\0")

    def _kette(self, n: int) -> bytes:
        out, gesehen = [], set()
        while n < _FREI:
            if n in gesehen or n >= len(self.fat):
                raise VbaFehler("broken sector chain")
            gesehen.add(n)
            out.append(self._sektor(n))
            n = self.fat[n]
        return b"".join(out)

    def _verzeichnis(self, d: bytes) -> list[tuple]:
        """(Name, Art, links, rechts, Kind, erster Sektor, Größe); Art 1 = Ordner, 2 = Datei, 5 = Wurzel"""
        out = []
        for i in range(0, len(d) - 127, 128):
            laenge = struct.unpack_from("<H", d, i + 64)[0]
            links, rechts, kind = struct.unpack_from("<3I", d, i + 68)
            sektor, groesse = struct.unpack_from("<2I", d, i + 116)
            out.append((d[i:i + max(0, min(laenge, 64) - 2)].decode("utf-16-le", "replace"), d[i + 66], links, rechts, kind, sektor, groesse))
        return out

    def kinder(self, nr: int) -> dict[str, int]:
        out, offen, gesehen = {}, [self.eintraege[nr][4]], set()
        while offen:
            n = offen.pop()
            if n >= len(self.eintraege) or n in gesehen:
                continue
            gesehen.add(n)
            e = self.eintraege[n]
            out[e[0].lower()] = n
            offen += [e[2], e[3]]
        return out

    def ordner(self, name: str) -> dict[str, int] | None:
        """Der erste Ordner dieses Namens, egal wie tief (in einer vbaProject.bin liegt „VBA“ ganz oben)."""
        return next((self.kinder(i) for i, e in enumerate(self.eintraege) if e[1] == 1 and e[0].lower() == name), None)

    def datei(self, nr: int) -> bytes:
        _, art, _, _, _, sektor, groesse = self.eintraege[nr]
        if art != 2:
            raise VbaFehler("not a stream")
        if groesse >= self.grenze:
            return self._kette(sektor)[:groesse]
        out, gesehen = [], set()
        while sektor < _FREI:
            if sektor in gesehen or sektor >= len(self.minifat):
                raise VbaFehler("broken sector chain")
            gesehen.add(sektor)
            out.append(self.mini[sektor * 64:(sektor + 1) * 64])
            sektor = self.minifat[sektor]
        return b"".join(out)[:groesse]


# ------------------------------------------------------------------------------------------- Gepackter Text
def entpacken(d: bytes, hoechstens: int = MAX_TEXT) -> bytes:
    """MS-OVBA 2.4.1: Stücke zu 4096 Zeichen, darin Rückverweise innerhalb desselben Stücks."""
    if not d or d[0] != 1:
        raise VbaFehler("compressed text")
    out, pos = bytearray(), 1
    while pos + 2 <= len(d):
        kopf = d[pos] | d[pos + 1] << 8
        ende = min(len(d), pos + (kopf & 0x0FFF) + 3)
        if kopf >> 12 & 7 != 3:
            raise VbaFehler("compressed text")
        pos += 2
        if not kopf & 0x8000:                        # Stück liegt ungepackt da
            out += d[pos:pos + 4096]
            pos = min(len(d), pos + 4096)
        else:
            anfang = len(out)
            while pos < ende:
                marken = d[pos]
                pos += 1
                for bit in range(8):
                    if pos >= ende:
                        break
                    if not marken >> bit & 1:
                        out.append(d[pos])
                        pos += 1
                        continue
                    if pos + 2 > ende:
                        raise VbaFehler("compressed text")
                    wert = d[pos] | d[pos + 1] << 8
                    pos += 2
                    weite = max(4, (len(out) - anfang - 1).bit_length())
                    laenge, zurueck = (wert & 0xFFFF >> weite) + 3, (wert >> 16 - weite) + 1
                    if zurueck > len(out) - anfang or len(out) - anfang + laenge > 4096:
                        raise VbaFehler("compressed text")
                    for _ in range(laenge):          # darf sich mit dem eigenen Ergebnis überlappen
                        out.append(out[-zurueck])
        if len(out) > hoechstens:
            raise VbaFehler("too much text")
    return bytes(out)


def _codierung(seite: int) -> str:
    name = {10000: "mac_roman", 65001: "utf-8"}.get(seite, f"cp{seite}")
    try:
        "".encode(name)
        return name
    except LookupError:
        return "cp1252"


def _saetze(d: bytes):
    """Das Verzeichnis „dir“: Kennung, Länge, Inhalt. Nur PROJECTVERSION (9) nennt eine falsche Länge."""
    pos = 0
    while pos + 6 <= len(d):
        art, n = struct.unpack_from("<HI", d, pos)
        if art == 9:
            n = 6
        yield art, d[pos + 6:pos + 6 + n]
        pos += 6 + n


def lesen(d: bytes) -> list[Modul]:
    """Alle Module mit Quelltext, in der Reihenfolge des Projekts. VbaFehler, wenn die Datei nicht lesbar ist."""
    try:
        return _lesen(d)
    except (struct.error, IndexError) as e:
        raise VbaFehler(str(e)) from None


def _lesen(d: bytes) -> list[Modul]:
    v = _Verbund(d)
    dateien = v.ordner("vba")
    if not dateien or "dir" not in dateien:
        raise VbaFehler("no VBA project")
    code, module = "cp1252", []
    for art, inhalt in _saetze(entpacken(v.datei(dateien["dir"]))):
        if art == 0x03 and len(inhalt) >= 2:
            code = _codierung(struct.unpack_from("<H", inhalt)[0])
        elif art == 0x19:
            module.append({"name": inhalt.decode(code, "replace")})
        elif not module:
            continue
        elif art == 0x47:
            module[-1]["name"] = inhalt.decode("utf-16-le", "replace")
        elif art == 0x1A:
            module[-1].setdefault("datei", inhalt.decode(code, "replace"))
        elif art == 0x32:
            module[-1]["datei"] = inhalt.decode("utf-16-le", "replace")
        elif art == 0x31 and len(inhalt) >= 4:
            module[-1]["ab"] = struct.unpack_from("<I", inhalt)[0]
        elif art == 0x22:
            module[-1]["dokument"] = True
    out, frei = [], MAX_TEXT
    for m in module[:MAX_MODULE]:
        nr = dateien.get(m.get("datei", m["name"]).lower())
        if nr is None:
            raise VbaFehler(f"module {m['name'][:40]} is missing")
        roh = entpacken(v.datei(nr)[m.get("ab", 0):], frei)
        frei -= len(roh)
        # „Attribute …“ zeigt der VBA-Editor nicht an; ohne diese Zeilen stimmt auch die Zählung mit ihm überein
        zeilen = [z.rstrip() for z in roh.decode(code, "replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        out.append(Modul(m["name"], "\n".join(z for z in zeilen if not z.startswith("Attribute ")).strip("\n"), m.get("dokument", False)))
    return out
