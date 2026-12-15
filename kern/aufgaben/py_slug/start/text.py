"""Text-Hilfen."""
import re


def slug(text: str) -> str:
    """URL-tauglicher Kurzname: Kleinbuchstaben, Ziffern, Wörter mit - verbunden."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
