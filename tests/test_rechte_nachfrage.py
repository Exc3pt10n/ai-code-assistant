"""„Nur lesen“ und ein Auftrag, der Änderungen verlangt: vorher nachfragen."""
import pytest

from kern.agent import needs_write_access

KECONTACT = """Suche Logikfehler in der Laderegelung in main.js. Ändere noch nichts an main.js.

Für jeden Verdacht:
1. Lies alle Stellen. Nimm nichts an, was du nicht im Code gesehen hast.
3. Schreibe in main.test.js einen Test, der den echten Code aus main.js aufruft.
4. Führe den Test aus."""


@pytest.mark.parametrize("text", [
    KECONTACT, "Behebe den Fehler in a.py", "Bitte ändere die Farbe auf blau.", "Schreibe einen Test für rabatt()",
    "Lies main.js. Dann behebe die Fehler.", "- Führe npm test aus", "Fix the bug in a.py", "Run the tests"])
def test_needs_access(text):
    assert needs_write_access(text)


@pytest.mark.parametrize("text", [
    "Was macht main.js?", "Suche Logikfehler in main.js. Ändere nichts.", "Wie ändere ich die Farbe?",
    "Kannst du mir erklären, wie die Tests laufen?", "Schreibe mir eine kurze Zusammenfassung des Projekts.",
    "Erstelle eine Übersicht der Funktionsweise", "Welche Tests gibt es? Führe keine Befehle aus.",
    "Erkläre, warum der Fix nötig war.", "Erkläre den Code:\n```\ndelete x\n```", "Änderungen der letzten Woche zeigen"])
def test_reading_is_enough(text):
    assert not needs_write_access(text)
