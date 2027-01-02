/** One booking; times are minutes since midnight. */
public class Booking {
    public final int id;
    public final int start;
    public final int end;
    public final String title;

    public Booking(int id, int start, int end, String title) {
        this.id = id;
        this.start = start;
        this.end = end;
        this.title = title;
    }
}
