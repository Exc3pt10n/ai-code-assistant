<?php
// Hilfsfunktionen für Namen in der Mitgliederliste.

/** Anfangsbuchstaben aller Namensteile in Großbuchstaben, z. B. "Anna Maria Schmidt" → "AMS". */
function kuerzel(string $name): string
{
    $teile = explode(' ', trim($name));
    $k = '';
    foreach ($teile as $teil) {
        $k .= strtoupper($teil[0]);
    }
    return $k;
}

/** "Schmidt, Anna" aus Vor- und Nachname; ohne Vorname nur der Nachname. */
function listenname(string $vorname, string $nachname): string
{
    $vorname = trim($vorname);
    $nachname = trim($nachname);
    return $vorname === '' ? $nachname : $nachname . ', ' . $vorname;
}
