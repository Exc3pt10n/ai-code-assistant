namespace Shop;

public class Store
{
    private readonly List<Order> _orders = new();

    public Store(Inventory inventory) => Inventory = inventory;

    public Inventory Inventory { get; }

    /// <summary>All orders in the order in which they were created.</summary>
    public IReadOnlyList<Order> Orders => _orders;

    public void AddOrder(Order order) => _orders.Add(order);

    /// <summary>Ships the complete order. Returns false if something is missing.</summary>
    public bool Ship(string orderId)
    {
        var order = _orders.Find(o => o.Id == orderId) ?? throw new KeyNotFoundException(orderId);
        if (order.Shipped || order.Lines.Any(l => Inventory.Available(l.Sku) < l.Quantity)) return false;
        foreach (var line in order.Lines) Inventory.Remove(line.Sku, line.Quantity);
        order.Shipped = true;
        return true;
    }
}
