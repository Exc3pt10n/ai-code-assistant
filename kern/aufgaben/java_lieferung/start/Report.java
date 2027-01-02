import java.util.*;

public class Report {
    /** Value of all orders that have not been shipped. */
    public static long openValueCents(Shop shop) {
        long sum = 0;
        for (Order order : shop.orders())
            if (!order.shipped)
                for (Line line : order.lines) sum += (long) line.quantity * line.unitCents;
        return sum;
    }

    public static List<String> summary(Shop shop) {
        List<String> out = new ArrayList<>();
        for (Order order : shop.orders()) out.add(order.id + ": " + (order.shipped ? "shipped" : "open"));
        return out;
    }

    public static String csv(Shop shop) {
        StringBuilder out = new StringBuilder("id;shipped\n");
        for (Order order : shop.orders()) out.append(order.id).append(';').append(order.shipped ? "yes" : "no").append('\n');
        return out.toString();
    }
}
