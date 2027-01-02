namespace Shop;

/// <summary>One line of an order.</summary>
public class Line
{
    public Line(string sku, int quantity, int unitCents) => (Sku, Quantity, UnitCents) = (sku, quantity, unitCents);

    public string Sku { get; }
    public int Quantity { get; }
    public int UnitCents { get; }
}

public class Order
{
    public Order(string id, IReadOnlyList<Line> lines) => (Id, Lines) = (id, lines);

    public string Id { get; }
    public IReadOnlyList<Line> Lines { get; }
    public bool Shipped { get; set; }
}
