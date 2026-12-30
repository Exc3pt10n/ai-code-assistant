"""Wie die Tests eines Projekts starten: vom Nutzer festgelegt oder in Unterordnern gefunden.

Der festgelegte Befehl steht im Datenordner der App und nicht im Projekt. Ein heruntergeladenes Projekt kann ihn darum nicht
selbst mitbringen. Er gilt vor allem, was die App erkennt.

Gesehen 30.12.2026: Ein Repository mit fünf Go-Modulen unter `backend/` und drei WordPress-Plugins mit PHPUnit im Unterordner
galten als Projekte ohne Tests, weil nur der Hauptordner zählte.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import threading
from pathlib import Path

from . import sprache
from .config import data_dir, privat_schreiben
from .programmpfad import finde

MAX_ZEICHEN = 500
MAX_TEILE = 12                 # so viele Unterordner kommen höchstens in einen Befehl
_lock = threading.RLock()


# ---------------------------------------------------------------- vom Nutzer festgelegt
def _datei() -> Path:
    return data_dir() / "testbefehle.json"


def _alle(streng: bool = False) -> dict:
    """streng: vor dem Ändern. Eine unlesbare Datei ist dann ein Fehler, sonst gingen die Befehle anderer Projekte verloren."""
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if streng:
            raise ValueError(sprache.t("Die gespeicherten Testbefehle lassen sich nicht lesen: {0}", _datei())) from e
        return {}
    return d if isinstance(d, dict) else {}


def _key(root) -> str:
    return os.path.normcase(str(Path(root).resolve()))


def eigener(root) -> str:
    """Testbefehl, den der Nutzer für dieses Projekt festgelegt hat, sonst "" (dann gilt die Erkennung)."""
    b = _alle().get(_key(root))
    return b if isinstance(b, str) else ""


def festlegen(root, befehl: str) -> str:
    """Leer: wieder selbst erkennen."""
    befehl = str(befehl or "").strip()
    if len(befehl.splitlines()) > 1 or any(ord(c) < 32 for c in befehl):
        raise ValueError(sprache.t("Bitte nur eine Zeile angeben. Mehrere Befehle lassen sich mit && verbinden."))
    if len(befehl) > MAX_ZEICHEN:
        raise ValueError(sprache.t("Der Testbefehl ist zu lang (höchstens {0} Zeichen).", MAX_ZEICHEN))
    with _lock:
        d = _alle(streng=True)
        if befehl:
            d[_key(root)] = befehl
        else:
            d.pop(_key(root), None)
        privat_schreiben(_datei(), json.dumps(d, indent=1, ensure_ascii=False))
    return befehl


# ---------------------------------------------------------------- in Unterordnern gefunden
_BEISPIEL = {"example", "examples", "beispiel", "beispiele", "testdata", "fixtures", "third_party", "vendor", "node_modules"}


# Das wertet die Konsole auch in Anführungszeichen aus. Ordner mit solchen Zeichen im Namen kommen in keinen Befehl
UNSICHER = re.compile(r"[\"$`%\\\x00-\x1f\x7f]")


def _ordner(files, *namen: str) -> list[str]:
    """Unterordner, in denen eine dieser Dateien liegt; ohne Beispiele, fremden Code und Namen, die im Befehl etwas auslösen könnten."""
    out = {posixpath.dirname(p) for p in files if posixpath.basename(p) in namen}
    return sorted(o for o in out if o and not UNSICHER.search(o) and not _BEISPIEL & set(o.lower().split("/")))


def _aussen(ordner: list[str]) -> list[str]:
    """Nur die äußersten: Der Aufruf dort nimmt Unterordner schon mit."""
    return [o for o in ordner if not any(o.startswith(a + "/") for a in ordner)]


def _q(pfad: str) -> str:
    return f'"{pfad}"' if any(not (c.isalnum() or c in "/._-") for c in pfad) else pfad


def _hat(files, ordner: str, endung: tuple[str, ...], andere: list[str] = ()) -> bool:
    """Liegt darin eine Datei mit dieser Endung, die nicht zu einem tieferen Modul gehört?"""
    tiefer = tuple(a + "/" for a in andere if a.startswith(ordner + "/"))
    return any(p.startswith(ordner + "/") and p.endswith(endung) and not (tiefer and p.startswith(tiefer)) for p in files)


def _go(files) -> list[str]:
    return _ordner(files, "go.mod")


def _php(root: Path, files, vorhanden: bool) -> list[str]:
    """vorhanden: nur Tests, deren PHPUnit schon installiert ist."""
    out = []
    for o in _aussen(_ordner(files, "phpunit.xml", "phpunit.xml.dist")):
        cfg = next(n for n in ("phpunit.xml", "phpunit.xml.dist") if f"{o}/{n}" in files)
        bin_ = root / o / "vendor" / "bin" / "phpunit"
        if bin_.is_file() and finde("php", root):
            # über php gestartet läuft es unter Windows und Linux gleich
            ziel = root / o / "vendor" / "phpunit" / "phpunit" / "phpunit"
            pfad = f"{o}/vendor/phpunit/phpunit/phpunit" if ziel.is_file() else f"{o}/vendor/bin/phpunit"
            out.append(f"php {_q(pfad)} -c {_q(f'{o}/{cfg}')}")
        elif not vorhanden:
            out.append(f"phpunit -c {_q(f'{o}/{cfg}')}")
    return out


def _npm(root: Path, files) -> list[str]:
    out = []
    for o in _aussen(_ordner(files, "package.json")):
        try:
            skript = (json.loads((root / o / "package.json").read_text(encoding="utf-8")).get("scripts") or {}).get("test", "")
        except (OSError, ValueError, AttributeError):
            continue
        if skript and "no test specified" not in skript:
            out.append(f"npm --prefix {_q(o)} test")
    return out


def tests_in_unterordnern(root: Path, files, rust_tests, zusaetzlich: bool = False) -> list[str]:
    """Befehle für Teile eines Projekts, die ihre Tests im Unterordner haben. rust_tests(ordner): gibt es dort Rust-Tests?
    zusaetzlich: Der Hauptordner hat schon Tests. Dann zählen nur Sprachen, deren Werkzeug da ist, sonst stünde statt des
    Ergebnisses „Testwerkzeug fehlt“ da. npm bleibt dann weg: `npm test` im Hauptordner startet die Teile meist selbst."""
    da = (lambda n: bool(finde(n, root))) if zusaetzlich else (lambda n: True)
    out: list[str] = []
    if "go.mod" not in files and da("go"):
        module = _go(files)
        out += [f"go test -C {_q(o)} ./..." for o in module if _hat(files, o, ("_test.go",), module)]
    if "Cargo.toml" not in files and da("cargo"):
        out += [f"cargo test --manifest-path {_q(o + '/Cargo.toml')}" for o in _aussen(_ordner(files, "Cargo.toml")) if rust_tests(o)]
    if not {"phpunit.xml", "phpunit.xml.dist", "composer.json"} & set(files):
        out += _php(root, files, zusaetzlich)
    if not zusaetzlich and "package.json" not in files:
        out += _npm(root, files)
    return out[:MAX_TEILE]


def pruefen_in_unterordnern(files) -> list[str]:
    """Übersetzen ohne Tests, wenn die Module nur in Unterordnern liegen."""
    out = [f"go vet -C {_q(o)} ./..." for o in _go(files)]
    out += [f"cargo check -q --manifest-path {_q(o + '/Cargo.toml')}" for o in _aussen(_ordner(files, "Cargo.toml"))]
    return out[:MAX_TEILE]


def go_modul(root: Path, rel: str) -> str | None:
    """Ordner des Go-Moduls, zu dem eine Datei gehört ("" = Hauptordner, None = keins)."""
    o = posixpath.dirname(rel)
    while True:
        if (root / o / "go.mod").is_file():
            return o
        if not o:
            return None
        o = posixpath.dirname(o)
