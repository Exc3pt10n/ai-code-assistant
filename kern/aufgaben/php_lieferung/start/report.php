<?php
declare(strict_types=1);

require_once __DIR__ . '/Shop.php';

/** Value of all orders that have not been shipped. */
function openValueCents(Shop $shop): int
{
    $sum = 0;
    foreach ($shop->orders() as $order) {
        if (!$order->shipped) {
            foreach ($order->lines as $line) {
                $sum += $line->quantity * $line->unitCents;
            }
        }
    }
    return $sum;
}

function summary(Shop $shop): array
{
    return array_map(fn (Order $o) => $o->id . ': ' . ($o->shipped ? 'shipped' : 'open'), $shop->orders());
}

function csv(Shop $shop): string
{
    $out = "id;shipped\n";
    foreach ($shop->orders() as $order) {
        $out .= $order->id . ';' . ($order->shipped ? 'yes' : 'no') . "\n";
    }
    return $out;
}
