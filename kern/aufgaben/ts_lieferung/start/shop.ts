import { Inventory } from "./inventory.ts";
import { Order, UnknownOrderError } from "./order.ts";

export class Shop {
  inventory: Inventory;
  private byId = new Map<string, Order>();

  constructor(inventory: Inventory) {
    this.inventory = inventory;
  }

  addOrder(order: Order): void {
    this.byId.set(order.id, order);
  }

  /** All orders in the order in which they were created. */
  orders(): Order[] {
    return [...this.byId.values()];
  }

  /** Ships the complete order. Returns false if something is missing. */
  ship(orderId: string): boolean {
    const order = this.byId.get(orderId);
    if (!order) throw new UnknownOrderError(orderId);
    if (order.shipped) return false;
    if (order.lines.some((l) => this.inventory.available(l.sku) < l.quantity)) return false;
    for (const l of order.lines) this.inventory.remove(l.sku, l.quantity);
    order.shipped = true;
    return true;
  }
}
