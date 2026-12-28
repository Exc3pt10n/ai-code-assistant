"""Kleine vbaProject.bin zum Testen bauen: Verbunddatei (MS-CFB) mit gepackten Modulen (MS-OVBA), ohne Zusatzpaket."""
import struct

ENDE, FREI, FAT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD


def packen(d: bytes) -> bytes:
    """Gültig gepackt, mit einfachen Rückverweisen."""
    out = bytearray(b"\1")
    for i in range(0, len(d), 4096):
        stueck, teil, pos = d[i:i + 4096], bytearray(), 0
        while pos < len(stueck):
            marke, acht = 0, bytearray()
            for bit in range(8):
                if pos >= len(stueck):
                    break
                weite = max(4, (pos - 1).bit_length()) if pos else 4
                bester, wo = 0, 0
                for n in range(min(0xFFFF >> weite, 40) + 3, 2, -1):
                    if pos + n <= len(stueck) and (j := stueck.rfind(stueck[pos:pos + n], max(0, pos - (1 << weite)), pos)) >= 0:
                        bester, wo = n, pos - j
                        break
                if bester:
                    marke |= 1 << bit
                    acht += struct.pack("<H", (wo - 1) << 16 - weite | bester - 3)
                    pos += bester
                else:
                    acht.append(stueck[pos])
                    pos += 1
            teil += bytes([marke]) + acht
        out += struct.pack("<H", 0xB000 | len(teil) - 1) + teil
    return bytes(out)


def satz(art: int, d: bytes) -> bytes:
    return struct.pack("<HI", art, len(d)) + d


def projekt(module: dict, dokumente=(), seite=1252, vorspann=b"p-code") -> bytes:
    """module = {Name: Quelltext}; dokumente: Namen von Blatt-, Mappen- und Formularmodulen"""
    code = f"cp{seite}"
    v = satz(1, struct.pack("<I", 3)) + satz(3, struct.pack("<H", seite)) + struct.pack("<HIIH", 9, 4, 1, 2) + satz(0x0F, struct.pack("<H", len(module)))
    for n in module:
        v += satz(0x19, n.encode(code)) + satz(0x47, n.encode("utf-16-le")) + satz(0x1A, n.encode(code)) + satz(0x32, n.encode("utf-16-le"))
        v += satz(0x31, struct.pack("<I", len(vorspann))) + satz(0x22 if n in dokumente else 0x21, b"") + satz(0x2B, b"")
    return verbund({"dir": packen(v + satz(0x10, b"")), **{
        n: vorspann + packen((f'Attribute VB_Name = "{n}"\n' + t).replace("\n", "\r\n").encode(code)) for n, t in module.items()}})


def verbund(dateien: dict) -> bytes:
    """Wurzel -> Ordner VBA -> Dateien. Kleine Dateien liegen wie bei Excel im Mini-Bereich zu 64 Zeichen."""
    mini, minifat, gross, eintraege = b"", [], [], []
    for n, d in dateien.items():
        if len(d) < 4096:
            k = (len(d) + 63) // 64
            eintraege.append([n, 2, len(minifat) if k else ENDE, len(d)])
            minifat += [len(minifat) + i + 1 for i in range(k - 1)] + [ENDE] * bool(k)
            mini += d.ljust(k * 64, b"\0")
        else:
            eintraege.append([n, 2, ("gross", len(gross)), len(d)])
            gross.append(d)
    alle = [["Root Entry", 5, None, len(mini)], ["VBA", 1, 0, 0], *eintraege]
    sektoren, fat = [], []

    def ablegen(d: bytes) -> int:
        if not d:
            return ENDE
        start, k = len(sektoren), (len(d) + 511) // 512
        sektoren.extend(d[i * 512:(i + 1) * 512].ljust(512, b"\0") for i in range(k))
        fat.extend([start + i + 1 for i in range(k - 1)] + [ENDE])
        return start
    orte = [ablegen(d) for d in gross]
    alle[0][2] = ablegen(mini)
    s_minifat = ablegen(struct.pack(f"<{len(minifat)}I", *minifat).ljust(-(-len(minifat) // 128) * 512, b"\xff"))
    verz = b""
    for i, (n, art, start, groesse) in enumerate(alle):
        name = n.encode("utf-16-le")
        kind = 1 if i == 0 else 2 if i == 1 else FREI
        rechts = i + 1 if 2 <= i < len(alle) - 1 else FREI
        start = orte[start[1]] if isinstance(start, tuple) else start
        verz += name.ljust(64, b"\0") + struct.pack("<HBBIII", len(name) + 2, art, 1, FREI, rechts, kind) + b"\0" * 36 + struct.pack("<IQ", start, groesse)
    s_verz = ablegen(verz)
    k = 1
    while (len(fat) + k) > k * 128:
        k += 1
    s_fat = len(sektoren)
    fat += [FAT] * k
    fat += [FREI] * (k * 128 - len(fat))
    sektoren += [struct.pack("<128I", *fat[i * 128:(i + 1) * 128]) for i in range(k)]
    kopf = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 6
    kopf += struct.pack("<IIIIIIIII", 0, k, s_verz, 0, 4096, s_minifat, -(-len(minifat) // 128), ENDE, 0)
    kopf += struct.pack("<109I", *([s_fat + i for i in range(k)] + [FREI] * (109 - k)))
    return kopf + b"".join(sektoren)
