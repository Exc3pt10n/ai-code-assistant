import java.util.*;

/** Stock per article. */
public class Inventory {
    private final Map<String, Integer> stock = new HashMap<>();

    public int available(String sku) {
        return stock.getOrDefault(sku, 0);
    }

    public void add(String sku, int quantity) {
        if (quantity < 1) throw new IllegalArgumentException("quantity must be at least 1");
        stock.put(sku, available(sku) + quantity);
    }

    public void remove(String sku, int quantity) {
        if (quantity < 1) throw new IllegalArgumentException("quantity must be at least 1");
        if (quantity > available(sku)) throw new IllegalStateException("not enough " + sku);
        stock.put(sku, available(sku) - quantity);
    }
}
