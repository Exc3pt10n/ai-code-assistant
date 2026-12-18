namespace Lager;

/// <summary>Bestand je Artikel; Artikelnamen ohne Rücksicht auf Groß-/Kleinschreibung.</summary>
public class Lagerbestand
{
    private readonly Dictionary<string, int> _bestand = new(StringComparer.OrdinalIgnoreCase);

    public int Bestand(string artikel) => _bestand.TryGetValue(artikel, out var m) ? m : 0;

    public void Zugang(string artikel, int menge)
    {
        if (menge < 1) throw new ArgumentOutOfRangeException(nameof(menge), "Menge muss mindestens 1 sein");
        _bestand[artikel] = Bestand(artikel) + menge;
    }

    /// <summary>Bucht menge ab. Mehr als vorhanden geht nicht – dann ändert sich nichts.</summary>
    public void Abbuchen(string artikel, int menge)
    {
        if (menge < 1) throw new ArgumentOutOfRangeException(nameof(menge), "Menge muss mindestens 1 sein");
        var vorhanden = Bestand(artikel);
        if (menge >= vorhanden)
            throw new InvalidOperationException($"Nicht genug {artikel} auf Lager ({vorhanden})");
        _bestand[artikel] = vorhanden - menge;
    }

    /// <summary>Artikel, die schon einmal da waren und jetzt den Bestand 0 haben, alphabetisch.</summary>
    public List<string> Leer() => _bestand.Where(p => p.Value == 0).Select(p => p.Key).OrderBy(n => n).ToList();
}
