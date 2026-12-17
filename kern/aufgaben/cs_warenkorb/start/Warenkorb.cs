namespace Shop;

public record Position(string Artikel, decimal Einzelpreis, int Menge);

public class Warenkorb
{
    private readonly List<Position> _positionen = new();

    public IReadOnlyList<Position> Positionen => _positionen;

    public void Hinzufuegen(string artikel, decimal einzelpreis, int menge)
    {
        _positionen.Add(new Position(artikel, einzelpreis, menge));
    }

    public decimal Summe() => _positionen.Sum(p => p.Einzelpreis * p.Menge);
}
