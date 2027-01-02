/** One line of an order. */
public class Line {
    public final String sku;
    public final int quantity;
    public final int unitCents;

    public Line(String sku, int quantity, int unitCents) {
        this.sku = sku;
        this.quantity = quantity;
        this.unitCents = unitCents;
    }
}
