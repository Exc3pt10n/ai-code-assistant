"""Kleine Statistik-Hilfen."""


def mittelwert(werte):
    """Arithmetisches Mittel; leere Liste ergibt 0.0."""
    if not werte:
        return 0.0
    return sum(werte) / len(werte)


def median(werte):
    """Median einer Liste von Zahlen; leere Liste ergibt None. Die Liste wird nicht verändert."""
    if not werte:
        return None
    s = sorted(werte)
    mitte = len(s) // 2
    if len(s) % 2 == 0:
        return s[mitte]
    return s[mitte]
