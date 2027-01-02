<?php
declare(strict_types=1);

/** One line of an order. */
class Line
{
    public function __construct(
        public readonly string $sku,
        public readonly int $quantity,
        public readonly int $unitCents,
    ) {
    }
}

class Order
{
    public bool $shipped = false;

    /** @param Line[] $lines */
    public function __construct(public readonly string $id, public readonly array $lines)
    {
    }
}
