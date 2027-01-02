"""Musterlösungen für Java, Go, TypeScript, C# und PHP (Stufen Leicht, Mittel, Schwer), siehe aufgaben_loesungen.py."""

LOESUNGEN = {
    "java_woerter": {
        "Words.java": r'''import java.util.*;
import java.util.regex.*;

public class Words {
    public static List<WordCount> topWords(String text, int n) {
        Map<String, Integer> counts = new TreeMap<>();
        Matcher m = Pattern.compile("[\\p{L}\\p{N}]+").matcher(text.toLowerCase(Locale.ROOT));
        while (m.find()) counts.merge(m.group(), 1, Integer::sum);
        List<WordCount> out = new ArrayList<>();
        counts.forEach((w, c) -> out.add(new WordCount(w, c)));
        out.sort((a, b) -> b.count - a.count);
        return new ArrayList<>(out.subList(0, Math.max(0, Math.min(n, out.size()))));
    }
}
''',
    },
    "go_woerter": {
        "words.go": r'''package words

import (
	"sort"
	"strings"
	"unicode"
)

// WordCount is a word and how often it occurs.
type WordCount struct {
	Word  string
	Count int
}

// TopWords returns the n most frequent words of text.
func TopWords(text string, n int) []WordCount {
	counts := map[string]int{}
	for _, w := range strings.FieldsFunc(strings.ToLower(text), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) }) {
		counts[w]++
	}
	out := []WordCount{}
	for w, c := range counts {
		out = append(out, WordCount{w, c})
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Count != out[j].Count {
			return out[i].Count > out[j].Count
		}
		return out[i].Word < out[j].Word
	})
	if n < 1 {
		return []WordCount{}
	}
	if n < len(out) {
		out = out[:n]
	}
	return out
}
''',
    },
    "ts_woerter": {
        "words.ts": r'''/** A word and how often it occurs. */
export interface WordCount {
  word: string;
  count: number;
}

export function topWords(text: string, n: number): WordCount[] {
  const counts = new Map<string, number>();
  for (const w of text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []) counts.set(w, (counts.get(w) ?? 0) + 1);
  return [...counts].map(([word, count]) => ({ word, count }))
    .sort((a, b) => b.count - a.count || (a.word < b.word ? -1 : 1))
    .slice(0, Math.max(0, n));
}
''',
    },
    "java_kalender": {
        "RoomCalendar.java": r'''import java.util.*;

public class RoomCalendar {
    private static final int DAY = 1440;
    private final Map<Integer, Booking> entries = new HashMap<>();
    private int last = 0;

    private void check(int start, int end, int own) {
        if (start < 0 || end > DAY || start >= end) throw new IllegalArgumentException("invalid time");
        for (Booking b : entries.values())
            if (b.id != own && start < b.end && b.start < end) throw new IllegalStateException("overlap");
    }

    public int book(int start, int end, String title) {
        check(start, end, 0);
        entries.put(++last, new Booking(last, start, end, title));
        return last;
    }

    public boolean move(int id, int start, int end) {
        Booking b = entries.get(id);
        if (b == null) return false;
        check(start, end, id);
        entries.put(id, new Booking(id, start, end, b.title));
        return true;
    }

    public boolean cancel(int id) {
        return entries.remove(id) != null;
    }

    public List<Booking> bookings() {
        List<Booking> out = new ArrayList<>(entries.values());
        out.sort(Comparator.comparingInt(b -> b.start));
        return out;
    }

    public List<Slot> freeSlots(int from, int to, int minLength) {
        int pos = Math.max(0, from), stop = Math.min(DAY, to), min = Math.max(1, minLength);
        List<Slot> out = new ArrayList<>();
        for (Booking b : bookings()) {
            int end = Math.min(b.start, stop);
            if (end - pos >= min) out.add(new Slot(pos, end));
            pos = Math.max(pos, b.end);
        }
        if (stop - pos >= min) out.add(new Slot(pos, stop));
        return out;
    }
}
''',
    },
    "go_kalender": {
        "calendar.go": r'''package calendar

import (
	"errors"
	"sort"
)

// Errors returned by Book and Move.
var (
	ErrInvalid = errors.New("invalid time")
	ErrOverlap = errors.New("time is already booked")
)

// Booking is one booking; times are minutes since midnight.
type Booking struct {
	ID, Start, End int
	Title          string
}

// Slot is a free time slot.
type Slot struct {
	Start, End int
}

// Calendar holds the bookings of one room for one day. The zero value must be usable.
type Calendar struct {
	entries []Booking
	last    int
}

func (c *Calendar) check(start, end, own int) error {
	if start < 0 || end > 1440 || start >= end {
		return ErrInvalid
	}
	for _, b := range c.entries {
		if b.ID != own && start < b.End && b.Start < end {
			return ErrOverlap
		}
	}
	return nil
}

func (c *Calendar) Book(start, end int, title string) (int, error) {
	if err := c.check(start, end, 0); err != nil {
		return 0, err
	}
	c.last++
	c.entries = append(c.entries, Booking{c.last, start, end, title})
	return c.last, nil
}

func (c *Calendar) Move(id, start, end int) (bool, error) {
	for i := range c.entries {
		if c.entries[i].ID == id {
			if err := c.check(start, end, id); err != nil {
				return false, err
			}
			c.entries[i].Start, c.entries[i].End = start, end
			return true, nil
		}
	}
	return false, nil
}

func (c *Calendar) Cancel(id int) bool {
	for i, b := range c.entries {
		if b.ID == id {
			c.entries = append(c.entries[:i], c.entries[i+1:]...)
			return true
		}
	}
	return false
}

func (c *Calendar) Bookings() []Booking {
	out := append([]Booking{}, c.entries...)
	sort.Slice(out, func(i, j int) bool { return out[i].Start < out[j].Start })
	return out
}

func (c *Calendar) FreeSlots(from, to, minLength int) []Slot {
	pos, stop, least := max(0, from), min(1440, to), max(1, minLength)
	out := []Slot{}
	for _, b := range c.Bookings() {
		if end := min(b.Start, stop); end-pos >= least {
			out = append(out, Slot{pos, end})
		}
		pos = max(pos, b.End)
	}
	if stop-pos >= least {
		out = append(out, Slot{pos, stop})
	}
	return out
}
''',
    },
    "ts_kalender": {
        "calendar.ts": r'''export interface Booking {
  id: number;
  start: number;
  end: number;
  title: string;
}

export interface Slot {
  start: number;
  end: number;
}

export class OverlapError extends Error {}

export class RoomCalendar {
  private entries = new Map<number, Booking>();
  private last = 0;

  private check(start: number, end: number, own: number): void {
    if (start < 0 || end > 1440 || start >= end) throw new RangeError("invalid time");
    for (const b of this.entries.values()) if (b.id !== own && start < b.end && b.start < end) throw new OverlapError("overlap");
  }

  book(start: number, end: number, title: string): number {
    this.check(start, end, 0);
    this.entries.set(++this.last, { id: this.last, start, end, title });
    return this.last;
  }

  move(id: number, start: number, end: number): boolean {
    const b = this.entries.get(id);
    if (!b) return false;
    this.check(start, end, id);
    this.entries.set(id, { ...b, start, end });
    return true;
  }

  cancel(id: number): boolean {
    return this.entries.delete(id);
  }

  bookings(): Booking[] {
    return [...this.entries.values()].map((b) => ({ ...b })).sort((a, b) => a.start - b.start);
  }

  freeSlots(from: number, to: number, minLength: number): Slot[] {
    let pos = Math.max(0, from);
    const stop = Math.min(1440, to), min = Math.max(1, minLength), out: Slot[] = [];
    for (const b of this.bookings()) {
      const end = Math.min(b.start, stop);
      if (end - pos >= min) out.push({ start: pos, end });
      pos = Math.max(pos, b.end);
    }
    if (stop - pos >= min) out.push({ start: pos, end: stop });
    return out;
  }
}
''',
    },
    "java_lieferung": {
        "Line.java": r'''public class Line {
    public final String sku;
    public final int quantity;
    public final int unitCents;
    public int shipped = 0;

    public Line(String sku, int quantity, int unitCents) {
        this.sku = sku;
        this.quantity = quantity;
        this.unitCents = unitCents;
    }
}
''',
        "Order.java": r'''import java.util.List;

public class Order {
    public final String id;
    public final List<Line> lines;
    public boolean cancelled = false;

    public Order(String id, List<Line> lines) {
        this.id = id;
        this.lines = lines;
    }

    public int ordered() {
        return lines.stream().mapToInt(l -> l.quantity).sum();
    }

    public int delivered() {
        return lines.stream().mapToInt(l -> l.shipped).sum();
    }

    public String status() {
        if (cancelled) return "cancelled";
        if (delivered() == ordered()) return "done";
        return delivered() == 0 ? "open" : "partial";
    }
}
''',
        "Shop.java": r'''import java.util.*;

public class Shop {
    public final Inventory inventory;
    private final Map<String, Order> orders = new LinkedHashMap<>();

    public Shop(Inventory inventory) {
        this.inventory = inventory;
    }

    public void addOrder(Order order) {
        orders.put(order.id, order);
    }

    public List<Order> orders() {
        return new ArrayList<>(orders.values());
    }

    private Order active(String orderId) {
        Order order = orders.get(orderId);
        if (order == null) throw new IllegalArgumentException("unknown order " + orderId);
        if (order.cancelled) throw new IllegalStateException("order is cancelled");
        return order;
    }

    public int ship(String orderId) {
        int sum = 0;
        for (Line line : active(orderId).lines) {
            int n = Math.min(line.quantity - line.shipped, inventory.available(line.sku));
            if (n < 1) continue;
            inventory.remove(line.sku, n);
            line.shipped += n;
            sum += n;
        }
        return sum;
    }

    public void cancel(String orderId) {
        Order order = active(orderId);
        for (Line line : order.lines) {
            if (line.shipped > 0) inventory.add(line.sku, line.shipped);
            line.shipped = 0;
        }
        order.cancelled = true;
    }

    public List<String> restock(String sku, int quantity) {
        inventory.add(sku, quantity);
        List<String> out = new ArrayList<>();
        for (Order order : orders.values()) if (!order.cancelled && ship(order.id) > 0) out.add(order.id);
        return out;
    }
}
''',
        "Report.java": r'''import java.util.*;

public class Report {
    public static long openValueCents(Shop shop) {
        long sum = 0;
        for (Order order : shop.orders())
            if (!order.cancelled)
                for (Line line : order.lines) sum += (long) (line.quantity - line.shipped) * line.unitCents;
        return sum;
    }

    public static List<String> summary(Shop shop) {
        List<Order> orders = shop.orders();
        orders.sort(Comparator.comparing(o -> o.id));
        List<String> out = new ArrayList<>();
        for (Order o : orders) out.add(o.id + ": " + o.status() + (o.cancelled ? "" : " (" + o.delivered() + "/" + o.ordered() + ")"));
        return out;
    }

    public static String csv(Shop shop) {
        StringBuilder out = new StringBuilder("id;shipped\n");
        for (Order order : shop.orders()) out.append(order.id).append(';').append(order.status().equals("done") ? "yes" : "no").append('\n');
        return out.toString();
    }
}
''',
    },
    "go_lieferung": {
        "order.go": r'''package shop

// Line is one line of an order.
type Line struct {
	SKU       string
	Quantity  int
	UnitCents int
	Shipped   int
}

// Order is a customer order.
type Order struct {
	ID    string
	Lines []*Line
	Cancelled bool
}

func (o *Order) counts() (shipped, ordered int) {
	for _, l := range o.Lines {
		shipped += l.Shipped
		ordered += l.Quantity
	}
	return
}

// Status is open, partial, done or cancelled.
func (o *Order) Status() string {
	shipped, ordered := o.counts()
	switch {
	case o.Cancelled:
		return "cancelled"
	case shipped == ordered:
		return "done"
	case shipped == 0:
		return "open"
	}
	return "partial"
}
''',
        "shop.go": r'''package shop

// Shop holds the orders and the inventory.
type Shop struct {
	Inventory *Inventory
	orders    []*Order
}

func NewShop(inventory *Inventory) *Shop { return &Shop{Inventory: inventory} }

func (s *Shop) AddOrder(order *Order) { s.orders = append(s.orders, order) }

// Orders returns all orders in the order in which they were created.
func (s *Shop) Orders() []*Order { return append([]*Order{}, s.orders...) }

func (s *Shop) find(orderID string) *Order {
	for _, o := range s.orders {
		if o.ID == orderID {
			return o
		}
	}
	return nil
}

func (s *Shop) active(orderID string) (*Order, error) {
	order := s.find(orderID)
	if order == nil {
		return nil, ErrUnknown
	}
	if order.Cancelled {
		return nil, ErrCancelled
	}
	return order, nil
}

// Ship ships what is missing and in stock.
func (s *Shop) Ship(orderID string) (int, error) {
	order, err := s.active(orderID)
	if err != nil {
		return 0, err
	}
	sum := 0
	for _, line := range order.Lines {
		n := min(line.Quantity-line.Shipped, s.Inventory.Available(line.SKU))
		if n < 1 {
			continue
		}
		if err := s.Inventory.Remove(line.SKU, n); err != nil {
			return sum, err
		}
		line.Shipped += n
		sum += n
	}
	return sum, nil
}

// Cancel cancels an order and puts shipped pieces back.
func (s *Shop) Cancel(orderID string) error {
	order, err := s.active(orderID)
	if err != nil {
		return err
	}
	for _, line := range order.Lines {
		if line.Shipped > 0 {
			_ = s.Inventory.Add(line.SKU, line.Shipped)
		}
		line.Shipped = 0
	}
	order.Cancelled = true
	return nil
}

// Restock adds goods and supplies waiting orders.
func (s *Shop) Restock(sku string, quantity int) ([]string, error) {
	if err := s.Inventory.Add(sku, quantity); err != nil {
		return nil, err
	}
	out := []string{}
	for _, order := range s.orders {
		if n, err := s.Ship(order.ID); err == nil && n > 0 {
			out = append(out, order.ID)
		}
	}
	return out, nil
}
''',
        "report.go": r'''package shop

import (
	"fmt"
	"sort"
	"strings"
)

// OpenValueCents is the value of all pieces that have not been shipped.
func OpenValueCents(s *Shop) int {
	sum := 0
	for _, order := range s.Orders() {
		if !order.Cancelled {
			for _, line := range order.Lines {
				sum += (line.Quantity - line.Shipped) * line.UnitCents
			}
		}
	}
	return sum
}

// Summary returns one line per order.
func Summary(s *Shop) []string {
	orders := s.Orders()
	sort.Slice(orders, func(i, j int) bool { return orders[i].ID < orders[j].ID })
	out := []string{}
	for _, order := range orders {
		line := order.ID + ": " + order.Status()
		if !order.Cancelled {
			shipped, ordered := order.counts()
			line += fmt.Sprintf(" (%d/%d)", shipped, ordered)
		}
		out = append(out, line)
	}
	return out
}

// CSV exports all orders.
func CSV(s *Shop) string {
	var out strings.Builder
	out.WriteString("id;shipped\n")
	for _, order := range s.Orders() {
		shipped := "no"
		if order.Status() == "done" {
			shipped = "yes"
		}
		out.WriteString(order.ID + ";" + shipped + "\n")
	}
	return out.String()
}
''',
    },
    "ts_lieferung": {
        "order.ts": r'''export class UnknownOrderError extends Error {}
export class CancelledError extends Error {}

export class Line {
  sku: string;
  quantity: number;
  unitCents: number;
  shipped = 0;

  constructor(sku: string, quantity: number, unitCents: number) {
    this.sku = sku;
    this.quantity = quantity;
    this.unitCents = unitCents;
  }
}

export class Order {
  id: string;
  lines: Line[];
  cancelled = false;

  constructor(id: string, lines: Line[]) {
    this.id = id;
    this.lines = lines;
  }

  ordered(): number {
    return this.lines.reduce((a, l) => a + l.quantity, 0);
  }

  delivered(): number {
    return this.lines.reduce((a, l) => a + l.shipped, 0);
  }

  status(): "open" | "partial" | "done" | "cancelled" {
    if (this.cancelled) return "cancelled";
    if (this.delivered() === this.ordered()) return "done";
    return this.delivered() === 0 ? "open" : "partial";
  }
}
''',
        "shop.ts": r'''import { Inventory } from "./inventory.ts";
import { CancelledError, Order, UnknownOrderError } from "./order.ts";

export class Shop {
  inventory: Inventory;
  private byId = new Map<string, Order>();

  constructor(inventory: Inventory) {
    this.inventory = inventory;
  }

  addOrder(order: Order): void {
    this.byId.set(order.id, order);
  }

  orders(): Order[] {
    return [...this.byId.values()];
  }

  private active(orderId: string): Order {
    const order = this.byId.get(orderId);
    if (!order) throw new UnknownOrderError(orderId);
    if (order.cancelled) throw new CancelledError(orderId);
    return order;
  }

  ship(orderId: string): number {
    let sum = 0;
    for (const l of this.active(orderId).lines) {
      const n = Math.min(l.quantity - l.shipped, this.inventory.available(l.sku));
      if (n < 1) continue;
      this.inventory.remove(l.sku, n);
      l.shipped += n;
      sum += n;
    }
    return sum;
  }

  cancel(orderId: string): void {
    const order = this.active(orderId);
    for (const l of order.lines) {
      if (l.shipped > 0) this.inventory.add(l.sku, l.shipped);
      l.shipped = 0;
    }
    order.cancelled = true;
  }

  restock(sku: string, quantity: number): string[] {
    this.inventory.add(sku, quantity);
    return this.orders().filter((o) => !o.cancelled && this.ship(o.id) > 0).map((o) => o.id);
  }
}
''',
        "report.ts": r'''import { Shop } from "./shop.ts";

export function openValueCents(shop: Shop): number {
  let sum = 0;
  for (const order of shop.orders()) {
    if (!order.cancelled) for (const l of order.lines) sum += (l.quantity - l.shipped) * l.unitCents;
  }
  return sum;
}

export function summary(shop: Shop): string[] {
  return shop.orders().sort((a, b) => (a.id < b.id ? -1 : 1))
    .map((o) => `${o.id}: ${o.status()}` + (o.cancelled ? "" : ` (${o.delivered()}/${o.ordered()})`));
}

export function csv(shop: Shop): string {
  return "id;shipped\n" + shop.orders().map((o) => `${o.id};${o.status() === "done" ? "yes" : "no"}\n`).join("");
}
''',
    },
    "cs_lieferung": {
        "Order.cs": r'''namespace Shop;

public class Line
{
    public Line(string sku, int quantity, int unitCents) => (Sku, Quantity, UnitCents) = (sku, quantity, unitCents);

    public string Sku { get; }
    public int Quantity { get; }
    public int UnitCents { get; }
    public int Shipped { get; set; }
}

public class Order
{
    public Order(string id, IReadOnlyList<Line> lines) => (Id, Lines) = (id, lines);

    public string Id { get; }
    public IReadOnlyList<Line> Lines { get; }
    public bool Cancelled { get; set; }
    public int Ordered => Lines.Sum(l => l.Quantity);
    public int Delivered => Lines.Sum(l => l.Shipped);

    public string Status() => Cancelled ? "cancelled" : Delivered == Ordered ? "done" : Delivered == 0 ? "open" : "partial";
}
''',
        "Store.cs": r'''namespace Shop;

public class Store
{
    private readonly List<Order> _orders = new();

    public Store(Inventory inventory) => Inventory = inventory;

    public Inventory Inventory { get; }

    /// <summary>All orders in the order in which they were created.</summary>
    public IReadOnlyList<Order> Orders => _orders;

    public void AddOrder(Order order) => _orders.Add(order);

    private Order Active(string orderId)
    {
        var order = _orders.Find(o => o.Id == orderId) ?? throw new KeyNotFoundException(orderId);
        return order.Cancelled ? throw new InvalidOperationException("Order is cancelled") : order;
    }

    public int Ship(string orderId)
    {
        var sum = 0;
        foreach (var line in Active(orderId).Lines)
        {
            var n = Math.Min(line.Quantity - line.Shipped, Inventory.Available(line.Sku));
            if (n < 1) continue;
            Inventory.Remove(line.Sku, n);
            line.Shipped += n;
            sum += n;
        }
        return sum;
    }

    public void Cancel(string orderId)
    {
        var order = Active(orderId);
        foreach (var line in order.Lines)
        {
            if (line.Shipped > 0) Inventory.Add(line.Sku, line.Shipped);
            line.Shipped = 0;
        }
        order.Cancelled = true;
    }

    public List<string> Restock(string sku, int quantity)
    {
        Inventory.Add(sku, quantity);
        return _orders.Where(o => !o.Cancelled && Ship(o.Id) > 0).Select(o => o.Id).ToList();
    }
}
''',
        "Report.cs": r'''namespace Shop;

public static class Report
{
    public static long OpenValueCents(Store store) =>
        store.Orders.Where(o => !o.Cancelled).Sum(o => o.Lines.Sum(l => (long)(l.Quantity - l.Shipped) * l.UnitCents));

    public static List<string> Summary(Store store) =>
        store.Orders.OrderBy(o => o.Id, StringComparer.Ordinal)
            .Select(o => $"{o.Id}: {o.Status()}" + (o.Cancelled ? "" : $" ({o.Delivered}/{o.Ordered})")).ToList();

    public static string Csv(Store store) =>
        "id;shipped\n" + string.Concat(store.Orders.Select(o => $"{o.Id};{(o.Status() == "done" ? "yes" : "no")}\n"));
}
''',
    },
    "php_lieferung": {
        "Order.php": r'''<?php
declare(strict_types=1);

class Line
{
    public int $shipped = 0;

    public function __construct(
        public readonly string $sku,
        public readonly int $quantity,
        public readonly int $unitCents,
    ) {
    }
}

class Order
{
    public bool $cancelled = false;

    /** @param Line[] $lines */
    public function __construct(public readonly string $id, public readonly array $lines)
    {
    }

    public function ordered(): int
    {
        return array_sum(array_map(fn (Line $l) => $l->quantity, $this->lines));
    }

    public function delivered(): int
    {
        return array_sum(array_map(fn (Line $l) => $l->shipped, $this->lines));
    }

    public function status(): string
    {
        if ($this->cancelled) {
            return 'cancelled';
        }
        if ($this->delivered() === $this->ordered()) {
            return 'done';
        }
        return $this->delivered() === 0 ? 'open' : 'partial';
    }
}
''',
        "Shop.php": r'''<?php
declare(strict_types=1);

require_once __DIR__ . '/Inventory.php';
require_once __DIR__ . '/Order.php';

class Shop
{
    /** @var array<string, Order> */
    private array $orders = [];

    public function __construct(public readonly Inventory $inventory)
    {
    }

    public function addOrder(Order $order): void
    {
        $this->orders[$order->id] = $order;
    }

    /** All orders in the order in which they were created. */
    public function orders(): array
    {
        return array_values($this->orders);
    }

    private function active(string $orderId): Order
    {
        $order = $this->orders[$orderId] ?? throw new OutOfBoundsException("unknown order $orderId");
        return $order->cancelled ? throw new LogicException('order is cancelled') : $order;
    }

    public function ship(string $orderId): int
    {
        $sum = 0;
        foreach ($this->active($orderId)->lines as $line) {
            $n = min($line->quantity - $line->shipped, $this->inventory->available($line->sku));
            if ($n < 1) {
                continue;
            }
            $this->inventory->remove($line->sku, $n);
            $line->shipped += $n;
            $sum += $n;
        }
        return $sum;
    }

    public function cancel(string $orderId): void
    {
        $order = $this->active($orderId);
        foreach ($order->lines as $line) {
            if ($line->shipped > 0) {
                $this->inventory->add($line->sku, $line->shipped);
            }
            $line->shipped = 0;
        }
        $order->cancelled = true;
    }

    public function restock(string $sku, int $quantity): array
    {
        $this->inventory->add($sku, $quantity);
        $out = [];
        foreach ($this->orders() as $order) {
            if (!$order->cancelled && $this->ship($order->id) > 0) {
                $out[] = $order->id;
            }
        }
        return $out;
    }
}
''',
        "report.php": r'''<?php
declare(strict_types=1);

require_once __DIR__ . '/Shop.php';

function openValueCents(Shop $shop): int
{
    $sum = 0;
    foreach ($shop->orders() as $order) {
        if (!$order->cancelled) {
            foreach ($order->lines as $line) {
                $sum += ($line->quantity - $line->shipped) * $line->unitCents;
            }
        }
    }
    return $sum;
}

function summary(Shop $shop): array
{
    $orders = $shop->orders();
    usort($orders, fn (Order $a, Order $b) => strcmp($a->id, $b->id));
    return array_map(fn (Order $o) => $o->id . ': ' . $o->status()
        . ($o->cancelled ? '' : " ({$o->delivered()}/{$o->ordered()})"), $orders);
}

function csv(Shop $shop): string
{
    $out = "id;shipped\n";
    foreach ($shop->orders() as $order) {
        $out .= $order->id . ';' . ($order->status() === 'done' ? 'yes' : 'no') . "\n";
    }
    return $out;
}
''',
    },
}
