/** Stock per article. */
export class Inventory {
  private stock = new Map<string, number>();

  available(sku: string): number {
    return this.stock.get(sku) ?? 0;
  }

  add(sku: string, quantity: number): void {
    if (quantity < 1) throw new RangeError("quantity must be at least 1");
    this.stock.set(sku, this.available(sku) + quantity);
  }

  remove(sku: string, quantity: number): void {
    if (quantity < 1) throw new RangeError("quantity must be at least 1");
    if (quantity > this.available(sku)) throw new Error("not enough " + sku);
    this.stock.set(sku, this.available(sku) - quantity);
  }
}
