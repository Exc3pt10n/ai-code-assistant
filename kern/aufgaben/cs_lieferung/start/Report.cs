namespace Shop;

public static class Report
{
    /// <summary>Value of all orders that have not been shipped.</summary>
    public static long OpenValueCents(Store store) =>
        store.Orders.Where(o => !o.Shipped).Sum(o => o.Lines.Sum(l => (long)l.Quantity * l.UnitCents));

    public static List<string> Summary(Store store) =>
        store.Orders.Select(o => $"{o.Id}: {(o.Shipped ? "shipped" : "open")}").ToList();

    public static string Csv(Store store) =>
        "id;shipped\n" + string.Concat(store.Orders.Select(o => $"{o.Id};{(o.Shipped ? "yes" : "no")}\n"));
}
