import java.util.List;

public class Order {
    public final String id;
    public final List<Line> lines;
    public boolean shipped = false;

    public Order(String id, List<Line> lines) {
        this.id = id;
        this.lines = lines;
    }
}
