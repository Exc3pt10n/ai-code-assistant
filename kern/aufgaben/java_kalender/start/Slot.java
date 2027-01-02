/** A free time slot; times are minutes since midnight. */
public class Slot {
    public final int start;
    public final int end;

    public Slot(int start, int end) {
        this.start = start;
        this.end = end;
    }
}
