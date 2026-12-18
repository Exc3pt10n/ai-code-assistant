<?php
require_once __DIR__ . '/namen.php';

$mitglieder = [['Anna', 'Schmidt'], ['Jan', 'Peters']];
foreach ($mitglieder as [$v, $n]) {
    echo kuerzel("$v $n") . "  " . listenname($v, $n) . "\n";
}
