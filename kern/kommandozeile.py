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
import signal
import sys
import threading
from pathlib import Path

from . import __version__, programmpfad, protokoll, sprache
from .config import broad_folder

CODES = {"fertig": 0, "fehler": 1, "unvollstaendig": 3, "pruefung_rot": 4, "zeitgrenze": 124, "abgebrochen": 130}
MAX_TEXT = 200_000


def optionen(ap) -> None:
    ap.epilog = (sprache.t("Rückgabewerte mit -p: 0 fertig, 1 Fehler, 2 falscher Aufruf, 3 nicht fertig geworden, 4 fertig, aber die "
                 "Prüfung ist rot, 124 Zeitgrenze, 130 abgebrochen."))
    g = ap.add_argument_group(sprache.t("ohne Oberfläche"))
    g.add_argument("-p", "--prompt", nargs="?", const="-", metavar=sprache.t("AUFTRAG"),
                   help=sprache.t("einen Auftrag ohne Oberfläche ausführen; „-“ oder ohne Text: von der Standardeingabe lesen"))
    g.add_argument("--format", choices=("text", "json"), default="text", help=sprache.t("Form des Ergebnisses (Standard: text)"))
    g.add_argument("--write", action="store_true", help=sprache.t("Dateien im Projekt ändern erlauben (Standard: nur lesen)"))
    g.add_argument("--commands", action="store_true", help=sprache.t("Befehle ausführen erlauben, z. B. Tests"))
    g.add_argument("--no-protection", action="store_true", help=sprache.t("Windows: Befehle ohne Schreibschutz ausführen "
                   "(Standard mit --commands: sie dürfen nur im Projekt und im Temp-Ordner schreiben)"))
    g.add_argument("--model", help=sprache.t("anderes Modell als in der App eingestellt"))
    g.add_argument("--timeout", type=float, metavar=sprache.t("SEKUNDEN"), help=sprache.t("nach dieser Zeit abbrechen"))
    g.add_argument("--max-steps", type=int, metavar="N", help=sprache.t("höchstens so viele Schritte des Modells"))
    g.add_argument("--log-dir", metavar=sprache.t("ORDNER"), help=sprache.t("Messwerte und Verlauf dieses Laufs dort ablegen, z. B. für einen Vergleich"))
    g.add_argument("--quiet", action="store_true", help=sprache.t("keinen Fortschritt auf stderr zeigen"))


def aufrufordner(args, windows: bool | None = None) -> None:
    """Windows: Projekt aus dem Ordner des Aufrufers bestimmen und diesen Ordner dann verlassen. Bliebe er der aktuelle
    Ordner, suchte Windows dort nach git.exe, node.exe & Co., noch vor dem Suchpfad."""
    if not (os.name == "nt" if windows is None else windows):
        return
    if args.project or args.prompt is not None:
        voll = os.path.abspath(Path(args.project or os.getcwd()).expanduser())
        # auch für den Neustart nach einem Update, der die Angaben von hier übernimmt
        sys.argv[1:] = [voll if a == args.project and davor == "--project" else f"--project={voll}" if a == f"--project={args.project}"
                        else a for davor, a in zip(sys.argv, sys.argv[1:])]
        args.project = voll
    if os.environ.get("KERN_HOME"):
        os.environ["KERN_HOME"] = os.path.abspath(os.environ["KERN_HOME"])
    programmpfad.ordner_verlassen(Path(__file__).resolve().parent.parent, True)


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
            raise Falsch(sprache.t("Kein Auftrag: Text hinter -p angeben oder über die Standardeingabe schicken."))
        text = _entziffern(sys.stdin.buffer.read(4 * MAX_TEXT + 4))
    text = text.strip()
    if not text:
        raise Falsch(sprache.t("Der Auftrag ist leer."))
    if len(text) > MAX_TEXT:
        raise Falsch(sprache.t("Der Auftrag ist zu lang (höchstens {0} Zeichen).", MAX_TEXT))
    return text


def _projekt(args, st) -> Path:
    p = Path(args.project or os.getcwd()).expanduser()
    if not p.is_dir():
        raise Falsch(sprache.t("Projektordner nicht gefunden: {0}", p))
    p = p.resolve()
    art = broad_folder(p)
    if art and str(p) not in (st.get("broad_ok") or []):
        raise Falsch(sprache.t("{0} ist als Projekt zu allgemein ({1}). Bitte mit --project einen Projektordner angeben.", p, art))
    return p


def _ausgabe(res: dict, form: str) -> str:
    if form == "json":        # nur ASCII-Zeichen: So liest es jedes Skript richtig, egal welche Zeichentabelle gilt
        return json.dumps(res, ensure_ascii=True, indent=2)
    out = [res.get("antwort") or ""]
    if res.get("dateien"):
        out.append(sprache.t("Geänderte Dateien:\n") + "\n".join(
            f"- {f['path']} (+{f['added']} −{f['removed']})" for f in res["dateien"]))
    if res.get("abgelehnt"):
        out.append(sprache.t("Nicht erlaubt (niemand konnte zustimmen):\n") + "\n".join(
            f"- {a['schritt']}: {a['grund']}" for a in res["abgelehnt"]))
    if res.get("rueckfragen"):
        out.append(sprache.t("Offene Rückfragen des Modells:\n") + "\n".join(f"- {q}" for q in res["rueckfragen"]))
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
        # In der App steht daneben der Knopf zum Freigeben, hier der Weg dorthin
        weg = {"skills": sprache.t(" Freigeben in der App: Einstellungen › Erweiterungen › Skills."),
               "rollen": sprache.t(" Freigeben in der App: Einstellungen › Erweiterungen › Helfer-Rollen.")}.get(ev.get("act"), "")
        _fehlertext("  " + protokoll.redact(str(ev["text"])) + weg)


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


def _warten(lauf, text: str, zeitgrenze: float | None, abbruch: dict) -> dict:
    """Auftrag in einem eigenen Thread ausführen, damit Strg+C jederzeit ankommt."""
    box = {}

    def arbeit():
        try:
            box["res"] = lauf.ausfuehren(text, zeitgrenze)
        except Exception as e:  # noqa: BLE001 – als Ergebnis melden statt mit Traceback enden
            box["res"] = {**abbruch, "status": "fehler", "fehler": protokoll.redact(f"{type(e).__name__}: {e}")}
    th = threading.Thread(target=arbeit, daemon=True, name="lauf")
    th.start()
    try:
        while th.is_alive():                          # kurze Wartezeiten: unter Windows unterbricht nur das den Aufruf
            th.join(0.2)
    except KeyboardInterrupt:
        _fehlertext(sprache.t("Abgebrochen – laufende Befehle werden beendet …"))
        lauf.stoppen()
        th.join(15)
    return box.get("res") or abbruch


def _gedaechtnis(backend, st) -> None:
    """Gedächtnis wie in der App: das des geladenen Modells, sonst passend zum freien Grafikspeicher. Nur für diesen Lauf.
    Gesehen 23.12.2026: Ohne Oberfläche galten immer die eingestellten 24.576 Token, auch wenn das Dreifache frei war;
    später am selben Tag 32.768 statt über 81.920, weil ohne Messwerte nur die vorsichtige Schätzung blieb."""
    from . import hardware, kontext
    from .backends import is_cloud_model
    if getattr(backend, "name", "") != "ollama":
        return
    if is_cloud_model(st["model"]):
        st.values["num_ctx"] = kontext.cloud_ctx(backend, st["model"], st.get("ctx_cloud") or 0)
        return
    if st.get("ctx_auto", True) is False:
        return
    try:
        model, ctx = st["model"], int(st["num_ctx"])
        geladen = kontext._loaded(backend, model)
        if geladen and geladen.get("context"):
            ctx = int(geladen["context"])
        elif kontext.eingemessen(backend, model) or not kontext._usage() \
                or (hardware.detect().get("model_mem") or {}).get("kind") != "vram":
            ctx = kontext.before_turn(backend, model, ctx)
        else:                                          # wie in der App: einmal messen, danach gilt der gespeicherte Wert
            _fehlertext(sprache.t("Das Modell wird einmalig eingemessen, damit es genug Gedächtnis bekommt …"))
            ctx = kontext.fit(backend, model, ctx)[0]
        st.values["num_ctx"] = ctx
    except Exception:  # noqa: BLE001 – dann bleibt der eingestellte Wert
        pass


def ausfuehren(args, backend=None) -> int:
    """Auftrag ausführen und Ergebnis ausgeben → Rückgabewert."""
    from . import werkzeuge
    from .backends import make_backend
    from .lauf import Lauf, LaufSettings, projekt
    programmpfad.schuetzen()
    _einrichten()
    try:
        if args.timeout is not None and not args.timeout > 0:
            raise Falsch(sprache.t("--timeout braucht eine Zahl größer als 0."))
        if args.max_steps is not None and args.max_steps < 1:
            raise Falsch(sprache.t("--max-steps braucht eine Zahl ab 1."))
        st = LaufSettings()
        root, text = _projekt(args, st), _auftrag(args)
        log_dir = getattr(args, "log_dir", None)
        if log_dir:
            log_dir = Path(log_dir).expanduser().resolve()
            try:
                log_dir.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise Falsch(sprache.t("--log-dir: Der Ordner lässt sich nicht anlegen ({0}).", e.strerror or e)) from None
        if args.model:
            st.values["model"] = args.model
        if not st["model"]:
            raise Falsch(sprache.t("Kein Modell eingestellt. Bitte in der App eines wählen oder --model angeben."))
    except Falsch as e:
        _fehlertext(sprache.t("Fehler: {0}", e))
        if args.format == "json":
            _schreiben(_ausgabe({"status": "falscher_aufruf", "ok": False, "fehler": str(e)}, "json"))
        return 2
    if args.max_steps:
        st.values.update(max_steps=args.max_steps, steps_hard=True)
    st.values["direkt"] = True                        # ein einzelner Auftrag prüft wie im Fenster, nicht wie die Nachtschicht
    werkzeuge.activate()
    alt = {}
    for name in ("SIGTERM", "SIGBREAK"):              # wie Strg+C behandeln: Befehle beenden, Ergebnis ausgeben
        if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
            alt[name] = signal.signal(getattr(signal, name), signal.default_int_handler)
    if not args.quiet:
        recht = sprache.t(" und ").join([sprache.t("Dateien ändern")] * args.write + [sprache.t("Befehle ausführen")] * args.commands) or sprache.t("nur lesen")
        _fehlertext(f"AI Code Assistant {__version__} · {root} · {st['model']} · {recht}")
    res = {"status": "abgebrochen", "ok": False, "antwort": "", "fehler": "abgebrochen"}
    try:
        backend = backend or make_backend(st)
        _gedaechtnis(backend, st)
        with projekt(root) as proj:
            res = _warten(Lauf(proj, backend, st, None if args.quiet else _fortschritt,
                               schreiben=args.write, befehle=args.commands,
                               schutz=not getattr(args, "no_protection", False), log_dir=log_dir), text, args.timeout, res)
    except KeyboardInterrupt:                         # beim Einlesen oder ein zweites Mal Strg+C: sofort Schluss
        pass
    except (OSError, ValueError) as e:
        res = {"status": "fehler", "ok": False, "antwort": "", "fehler": protokoll.redact(str(e))}
    finally:
        for name, h in alt.items():
            signal.signal(getattr(signal, name), h)
    res = {**res, "projekt": str(root), "rechte": {"schreiben": args.write, "befehle": args.commands}}
    _schreiben(_ausgabe(res, args.format))
    texte = {"zeitgrenze": sprache.t("Zeitgrenze erreicht – nicht fertig."), "abgebrochen": sprache.t("Abgebrochen."),
             "unvollstaendig": sprache.t("Nicht fertig geworden (Schrittgrenze erreicht oder das Modell kam nicht weiter)."),
             "pruefung_rot": sprache.t("Fertig, aber die Prüfung ist nicht bestanden.")}
    if any("Schreibschutz" in a["grund"] for a in res.get("abgelehnt") or []):
        _fehlertext(sprache.t("Hinweis: Der Schreibschutz hat etwas verhindert. Mit --no-protection laufen Befehle ohne ihn."))
    if res["status"] != "fertig":
        _fehlertext(texte.get(res["status"]) or sprache.t("Fehler: {0}", res.get('fehler')))
    return CODES.get(res["status"], 1)
