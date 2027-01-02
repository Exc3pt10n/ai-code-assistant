<?php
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

    /** Ships the complete order. Returns false if something is missing. */
    public function ship(string $orderId): bool
    {
        $order = $this->orders[$orderId] ?? throw new OutOfBoundsException("unknown order $orderId");
        if ($order->shipped) {
            return false;
        }
        foreach ($order->lines as $line) {
            if ($this->inventory->available($line->sku) < $line->quantity) {
                return false;
            }
        }
        foreach ($order->lines as $line) {
            $this->inventory->remove($line->sku, $line->quantity);
        }
        $order->shipped = true;
        return true;
    }
}
