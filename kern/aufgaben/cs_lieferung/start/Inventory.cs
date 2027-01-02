namespace Shop;

/// <summary>Stock per article.</summary>
public class Inventory
{
    private readonly Dictionary<string, int> _stock = new();

    public int Available(string sku) => _stock.GetValueOrDefault(sku);

    public void Add(string sku, int quantity)
    {
        if (quantity < 1) throw new ArgumentOutOfRangeException(nameof(quantity));
        _stock[sku] = Available(sku) + quantity;
    }

    public void Remove(string sku, int quantity)
    {
        if (quantity < 1) throw new ArgumentOutOfRangeException(nameof(quantity));
        if (quantity > Available(sku)) throw new InvalidOperationException($"Not enough {sku}");
        _stock[sku] = Available(sku) - quantity;
    }
}
