"""Sprint 21, I3: Aufruf ohne Oberfläche, zum Beispiel für Skripte.

    python -m kern -p "Prüfe die Fehlerbehandlung" --project PFAD --format json
    type auftrag.txt | python -m kern -p - --project PFAD

Ergebnis auf der Standardausgabe, Fortschritt auf stderr. Ohne --write und --commands liest das Modell nur.
Rückgabewerte: 0 fertig · 1 Fehler (z. B. Modell-Server nicht erreichbar) · 2 falscher Aufruf · 3 nicht fertig geworden
(Schrittgrenze, Modell kam nicht weiter) · 4 fertig, aber die Prüfung ist rot · 124 Zeitgrenze · 130 abgebrochen."""
from __future__ import annotations

import json
import locale
import logging
import os
import shutil
import signal
import sys
import tempfile
import threading
from pathlib import Path

from . import __version__, protokoll
from .config import broad_folder

CODES = {"fertig": 0, "fehler": 1, "unvollstaendig": 3, "pruefung_rot": 4, "zeitgrenze": 124, "abgebrochen": 130}
MAX_TEXT = 200_000


def optionen(ap) -> None:
    g = ap.add_argument_group("ohne Oberfläche")
    g.add_argument("-p", "--prompt", nargs="?", const="-", metavar="AUFTRAG",
                   help="einen Auftrag ohne Oberfläche ausführen; „-“ oder ohne Text: von der Standardeingabe lesen")
    g.add_argument("--format", choices=("text", "json"), default="text", help="Form des Ergebnisses (Standard: text)")
    g.add_argument("--write", action="store_true", help="Dateien im Projekt ändern erlauben (Standard: nur lesen)")
    g.add_argument("--commands", action="store_true", help="Befehle ausführen erlauben, z. B. Tests")
    g.add_argument("--model", help="anderes Modell als in der App eingestellt")
    g.add_argument("--timeout", type=float, metavar="SEKUNDEN", help="nach dieser Zeit abbrechen")
    g.add_argument("--max-steps", type=int, metavar="N", help="höchstens so viele Schritte des Modells")
    g.add_argument("--quiet", action="store_true", help="keinen Fortschritt auf stderr zeigen")


class Falsch(ValueError):
    """Falscher Aufruf (Rückgabewert 2)."""


def _entziffern(raw: bytes) -> str:
    """Standardeingabe lesen: UTF-8, UTF-16 mit Kennung (PowerShell) oder die Zeichentabelle des Rechners."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode(locale.getpreferredencoding(False) or "latin-1", "replace")


def _auftrag(args) -> str:
    text = args.prompt
    if text == "-":
        if sys.stdin is None or sys.stdin.isatty():
            raise Falsch("Kein Auftrag: Text hinter -p angeben oder über die Standardeingabe schicken.")
        text = _entziffern(sys.stdin.buffer.read(MAX_TEXT + 1))
    text = text.strip()
    if not text:
        raise Falsch("Der Auftrag ist leer.")
    if len(text) > MAX_TEXT:
        raise Falsch(f"Der Auftrag ist zu lang (höchstens {MAX_TEXT} Zeichen).")
    return text


def _projekt(args, st) -> Path:
    p = Path(args.project or os.getcwd()).expanduser()
    if not p.is_dir():
        raise Falsch(f"Projektordner nicht gefunden: {p}")
    p = p.resolve()
    art = broad_folder(p)
    if art and str(p) not in (st.get("broad_ok") or []):
        raise Falsch(f"{p} ist als Projekt zu allgemein ({art}). Bitte mit --project einen Projektordner angeben.")
    return p


def _ausgabe(res: dict, form: str) -> str:
    if form == "json":        # nur ASCII-Zeichen: So liest es jedes Skript richtig, egal welche Zeichentabelle gilt
        return json.dumps(res, ensure_ascii=True, indent=2)
    out = [res.get("antwort") or ""]
    if res.get("dateien"):
        out.append("Geänderte Dateien:\n" + "\n".join(
            f"- {f['path']} (+{f['added']} −{f['removed']})" for f in res["dateien"]))
    if res.get("abgelehnt"):
        out.append("Nicht erlaubt (niemand konnte zustimmen):\n" + "\n".join(
            f"- {a['schritt']}: {a['grund']}" for a in res["abgelehnt"]))
    if res.get("rueckfragen"):
        out.append("Offene Rückfragen des Modells:\n" + "\n".join(f"- {q}" for q in res["rueckfragen"]))
    return "\n\n".join(x for x in out if x)


def _schreiben(text: str) -> None:
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except (OSError, ValueError, AttributeError):     # Empfänger schon weg (z. B. „| head“)
        pass


def _fehlertext(text: str) -> None:
    try:
        print(text, file=sys.stderr, flush=True)
    except (OSError, ValueError, AttributeError):
        pass


def _fortschritt(ev: dict) -> None:
    t = ev.get("type")
    if t == "step_start":
        _fehlertext("· " + protokoll.redact(str(ev.get("label") or ev.get("tool") or "")))
    elif t == "step_end" and not ev.get("ok"):
        _fehlertext("  → " + protokoll.redact(str(ev.get("summary") or "")))
    elif t == "notice" and ev.get("text"):
        _fehlertext("  " + protokoll.redact(str(ev["text"])))


def _einrichten() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    # Nicht ins Fehlerprotokoll der App schreiben (sie könnte gerade laufen), sondern ohne Schlüssel auf stderr
    if not protokoll.LOG.handlers:
        h = logging.StreamHandler()
        h.setLevel(logging.ERROR)
        h.addFilter(protokoll._Redact())
        protokoll.LOG.addHandler(h)
        protokoll.LOG.propagate = False


def ausfuehren(args, backend=None) -> int:
    """Auftrag ausführen und Ergebnis ausgeben → Rückgabewert."""
    from . import sprachserver, werkzeuge
    from .backends import make_backend
    from .lauf import Lauf, LaufSettings
    from .project import Project
    _einrichten()
    try:
        if args.timeout is not None and not args.timeout > 0:
            raise Falsch("--timeout braucht eine Zahl größer als 0.")
        if args.max_steps is not None and args.max_steps < 1:
            raise Falsch("--max-steps braucht eine Zahl ab 1.")
        st = LaufSettings()
        root, text = _projekt(args, st), _auftrag(args)
        if args.model:
            st.values["model"] = args.model
        if not st["model"]:
            raise Falsch("Kein Modell eingestellt. Bitte in der App eines wählen oder --model angeben.")
    except Falsch as e:
        _fehlertext(f"Fehler: {e}")
        if args.format == "json":
            _schreiben(_ausgabe({"status": "falscher_aufruf", "ok": False, "fehler": str(e)}, "json"))
        return 2
    if args.max_steps:
        st.values.update(max_steps=args.max_steps, steps_hard=True)
    werkzeuge.activate()
    cache = tempfile.mkdtemp(prefix="aica-lauf-")
    lauf, box = None, {}
    alt = {}
    try:
        for name in ("SIGTERM", "SIGBREAK"):          # wie Strg+C behandeln: Befehle beenden, Ergebnis ausgeben
            if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
                alt[name] = signal.signal(getattr(signal, name), signal.default_int_handler)
        try:
            proj = Project(str(root))
            proj.cache_dir = Path(cache)              # Zwischenspeicher der offenen App nicht überschreiben
            proj.refresh()
            if not args.quiet:
                recht = " und ".join(["Dateien ändern"] * args.write + ["Befehle ausführen"] * args.commands) or "nur lesen"
                _fehlertext(f"AI Code Assistant {__version__} · {root} · {st['model']} · {recht}")
            lauf = Lauf(proj, backend or make_backend(st), st, None if args.quiet else _fortschritt,
                        schreiben=args.write, befehle=args.commands)

            def arbeit():
                try:
                    box["res"] = lauf.ausfuehren(text, args.timeout)
                except Exception as e:  # noqa: BLE001 – als Ergebnis melden statt mit Traceback enden
                    box["res"] = {**lauf.ergebnis(), "status": "fehler", "ok": False,
                                  "fehler": protokoll.redact(f"{type(e).__name__}: {e}")}
            th = threading.Thread(target=arbeit, daemon=True, name="lauf")
            th.start()
            while th.is_alive():                      # kurze Wartezeiten, damit Strg+C auch unter Windows ankommt
                th.join(0.2)
        except KeyboardInterrupt:
            _fehlertext("Abgebrochen – laufende Befehle werden beendet …")
            if lauf is not None:
                lauf.stoppen()
                th.join(15)
        res = box.get("res") or ({**lauf.ergebnis(), "status": "abgebrochen", "ok": False} if lauf else
                                 {"status": "abgebrochen", "ok": False, "antwort": "", "fehler": "abgebrochen"})
    except KeyboardInterrupt:                         # zweites Strg+C: sofort Schluss
        res = {"status": "abgebrochen", "ok": False, "antwort": "", "fehler": "abgebrochen"}
    except (OSError, ValueError) as e:
        res = {"status": "fehler", "ok": False, "antwort": "", "fehler": protokoll.redact(str(e))}
    finally:
        sprachserver.close_root(root)
        shutil.rmtree(cache, ignore_errors=True)
        for name, h in alt.items():
            signal.signal(getattr(signal, name), h)
    res = {**res, "projekt": str(root), "rechte": {"schreiben": args.write, "befehle": args.commands}}
    _schreiben(_ausgabe(res, args.format))
    texte = {"zeitgrenze": "Zeitgrenze erreicht – nicht fertig.", "abgebrochen": "Abgebrochen.",
             "unvollstaendig": "Nicht fertig geworden (Schrittgrenze erreicht oder das Modell kam nicht weiter).",
             "pruefung_rot": "Fertig, aber die Prüfung ist nicht bestanden."}
    if res["status"] != "fertig":
        _fehlertext(texte.get(res["status"]) or f"Fehler: {res.get('fehler')}")
    return CODES.get(res["status"], 1)
