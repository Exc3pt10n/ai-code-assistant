<?php
// Rechnungsfunktionen für den Hofladen

function netto_summe(array $positionen)
{
    $summe = 0;
    foreach ($positionen as $p) {
        $summe += $p['preis'] * $p['menge'];
    }
    return $summe;
}
