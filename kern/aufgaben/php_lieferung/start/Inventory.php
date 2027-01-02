<?php
declare(strict_types=1);

/** Stock per article. */
class Inventory
{
    private array $stock = [];

    public function available(string $sku): int
    {
        return $this->stock[$sku] ?? 0;
    }

    public function add(string $sku, int $quantity): void
    {
        if ($quantity < 1) {
            throw new InvalidArgumentException('quantity must be at least 1');
        }
        $this->stock[$sku] = $this->available($sku) + $quantity;
    }

    public function remove(string $sku, int $quantity): void
    {
        if ($quantity < 1) {
            throw new InvalidArgumentException('quantity must be at least 1');
        }
        if ($quantity > $this->available($sku)) {
            throw new RuntimeException("not enough $sku");
        }
        $this->stock[$sku] = $this->available($sku) - $quantity;
    }
}
