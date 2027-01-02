import { Shop } from "./shop.ts";

/** Value of all orders that have not been shipped. */
export function openValueCents(shop: Shop): number {
  let sum = 0;
  for (const order of shop.orders()) {
    if (!order.shipped) for (const l of order.lines) sum += l.quantity * l.unitCents;
  }
  return sum;
}

export function summary(shop: Shop): string[] {
  return shop.orders().map((o) => `${o.id}: ${o.shipped ? "shipped" : "open"}`);
}

export function csv(shop: Shop): string {
  return "id;shipped\n" + shop.orders().map((o) => `${o.id};${o.shipped ? "yes" : "no"}\n`).join("");
}
