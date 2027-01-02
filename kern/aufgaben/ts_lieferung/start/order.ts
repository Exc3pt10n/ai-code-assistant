export class UnknownOrderError extends Error {}
export class CancelledError extends Error {}

/** One line of an order. */
export class Line {
  sku: string;
  quantity: number;
  unitCents: number;

  constructor(sku: string, quantity: number, unitCents: number) {
    this.sku = sku;
    this.quantity = quantity;
    this.unitCents = unitCents;
  }
}

export class Order {
  id: string;
  lines: Line[];
  shipped = false;

  constructor(id: string, lines: Line[]) {
    this.id = id;
    this.lines = lines;
  }
}
