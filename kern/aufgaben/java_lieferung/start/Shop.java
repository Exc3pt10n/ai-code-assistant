import java.util.*;

public class Shop {
    public final Inventory inventory;
    private final Map<String, Order> orders = new LinkedHashMap<>();

    public Shop(Inventory inventory) {
        this.inventory = inventory;
    }

    public void addOrder(Order order) {
        orders.put(order.id, order);
    }

    /** All orders in the order in which they were created. */
    public List<Order> orders() {
        return new ArrayList<>(orders.values());
    }

    /** Ships the complete order. Returns false if something is missing. */
    public boolean ship(String orderId) {
        Order order = orders.get(orderId);
        if (order == null) throw new IllegalArgumentException("unknown order " + orderId);
        if (order.shipped) return false;
        for (Line line : order.lines)
            if (inventory.available(line.sku) < line.quantity) return false;
        for (Line line : order.lines) inventory.remove(line.sku, line.quantity);
        order.shipped = true;
        return true;
    }
}
