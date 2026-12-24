"""Eigene Befehle zu weiteren Ereignissen (I5): vor einem Befehl und bei Auftragsende. Nach einer Änderung: hooks.py.

`.aica/vor_befehl.txt` – läuft, bevor das Modell einen Befehl ausführt, und darf ihn ablehnen:

    git push*: python .aica/push_erlaubt.py
    *: python .aica/pruefe_befehl.py

  Vor dem Doppelpunkt stehen Muster für den Befehl (mehrere mit Komma, * steht für beliebigen Text), danach der
  Prüfbefehl. Er bekommt den geplanten Befehl in der Umgebungsvariablen AICA_BEFEHL – nicht als Text in der
  Befehlszeile, dort ließen sich sonst weitere Befehle einschmuggeln. Exit 0 = erlaubt; alles andere = der Befehl
  läuft nicht, und das Modell bekommt die Ausgabe als Begründung. Auch ein kaputter Prüfbefehl lässt nichts durch.

`.aica/auftragsende.txt` – läuft einmal, wenn ein Auftrag zu Ende ist:

    geändert: python -m pytest -q
    immer: python .aica/melden.py

  „geändert“ = nur wenn Dateien geändert wurden. Das Ergebnis siehst du im Chat; schlägt der Befehl fehl, steht es
  auch im Verlauf, damit „weiter“ genügt. Von selbst geht kein neuer Auftrag los – sonst drehte sich alles im Kreis.

Beide Dateien brauchen dieselbe Freigabe wie die Befehle nach einer Änderung. Während eines Auftrags gilt der Stand
von seinem Beginn: Das Modell kann eine Prüfung nicht mitten im Auftrag umschreiben oder löschen. Das gilt auch für die
Skripte, die `vor_befehl.txt` aufruft: Ändern sie sich im Auftrag, läuft bis zu dessen Ende kein geprüfter Befehl mehr;
beim nächsten Auftrag fragt die App, ob das geänderte Skript gelten soll.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path

from . import hooks, projekttexte, sprache
from .config import is_free_dir

VOR = ".aica/vor_befehl.txt"
ENDE = ".aica/auftragsende.txt"
NAME = {VOR: "Prüfungen vor einem Befehl", ENDE: "Befehle bei Auftragsende"}

VORLAGE = {
    VOR: """# Läuft, bevor das Modell einen Befehl ausführt, und darf ihn ablehnen.
# Eine Zeile pro Prüfung:  Muster für den Befehl: Prüfbefehl
# Der geplante Befehl steht in der Umgebungsvariablen AICA_BEFEHL.
# Exit 0 = erlaubt. Sonst läuft der Befehl nicht; die Ausgabe geht als Begründung an das Modell.
# Beispiele (Raute am Anfang entfernen, um sie einzuschalten):
# git push*, git reset*: python .aica/pruefe_git.py
# *: python .aica/pruefe_befehl.py
""",
    ENDE: """# Läuft einmal, wenn ein Auftrag zu Ende ist.
# Eine Zeile pro Befehl:  geändert: Befehl   (nur wenn Dateien geändert wurden)   oder   immer: Befehl
# {dateien} sind die geänderten Dateien. In der Umgebung: AICA_STATUS (fertig, unvollständig, fehler), AICA_DATEIEN.
# Beispiele (Raute am Anfang entfernen, um sie einzuschalten):
# geändert: python -m pytest -q
# geändert: ruff check {dateien}
# immer: python .aica/melden.py
""",
}
_ANLASS = {"geändert": "geändert", "geaendert": "geändert", "änderung": "geändert", "immer": "immer"}
# Daran erkennt man, dass der Prüfbefehl selbst nicht läuft (und nicht etwa ablehnt)
_KAPUTT = re.compile(r"not recognized as|falsch geschrieben oder|command not found|: not found\s*$|"
                     r"no such file or directory|can't open file|Traceback \(most recent call last\)|"
                     r"cannot find the path|Pfad nicht finden|permission denied", re.I | re.M)


# ------------------------------------------------------------------------------------------- Dateien
def text_von(root: Path, rel: str) -> str | None:
    """Inhalt der Datei, "" wenn es sie nicht gibt, None wenn sie da ist, sich aber nicht lesen lässt."""
    try:
        return (Path(root) / rel).read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
    except FileNotFoundError:
        return ""
    except OSError:
        return None


def lesen(text: str, rel: str) -> tuple[list[tuple[list[str], str]], list[str]]:
    """→ ([(Muster, Befehl)], unverständliche Zeilen)."""
    regeln, unklar = [], []
    for nr, zeile in enumerate((text or "").splitlines(), 1):
        z = zeile.strip()
        if not z or z.startswith("#"):
            continue
        # „npm run test:unit: …“: Muster dürfen einen Doppelpunkt enthalten, getrennt wird an „: “
        links, trenner, befehl = z.partition(": ") if ": " in z else z.partition(":")
        muster = [m.strip() for m in links.split(",") if m.strip()]
        if rel == ENDE:
            muster = [_ANLASS.get(m.lower(), "") for m in muster]
        if trenner and befehl.strip() and muster and all(muster):
            regeln.append((muster, befehl.strip()))
        else:
            unklar.append(sprache.t("Zeile {0}: {1}", nr, z[:120]))
    return regeln, unklar


def anzahl(root: Path) -> int:
    return sum(len(lesen(text_von(root, rel) or "", rel)[0]) for rel in (VOR, ENDE))


def fuer_oberflaeche(root: Path) -> dict:
    return {k: {"text": text_von(root, rel) or sprache.t(VORLAGE[rel]), "path": rel} for k, rel in (("vor", VOR), ("ende", ENDE))}


def pruefen(text: str, rel: str) -> str:
    """Vor dem Speichern in der App: Tippfehler gleich melden statt später Befehle zu blockieren."""
    text = str(text or "").replace("\r\n", "\n")[:20000]
    unklar = lesen(text, rel)[1]
    if unklar:
        raise ValueError(sprache.t("{0}: {1} – erwartet wird ", sprache.t(NAME[rel]), unklar[0])
                         + (sprache.t("„geändert: Befehl“ oder „immer: Befehl“.") if rel == ENDE else sprache.t("„Muster: Prüfbefehl“.")))
    return text


def speichern(root: Path, rel: str, text: str) -> None:
    """Vom Nutzer in der App geschrieben – damit freigegeben. Eine unbenutzte Vorlage wird nicht angelegt."""
    p = Path(root) / rel
    aktiv = bool(lesen(text, rel)[0])
    if aktiv or p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    hooks.trust_text(root, rel, text if aktiv else None)
    if rel == VOR and aktiv:
        hooks.merke(root, VOR + "|skripte", json.dumps(skriptstand(root, [cmd for _m, cmd in lesen(text, rel)[0]])))


# ------------------------------------------------------------------------------------------- Muster
def _teile(befehl: str) -> list[str]:
    """Der ganze Befehl und jeder Teil einer Kette („cd x && git push“)."""
    b = re.sub(r"[ \t]+", " ", befehl.strip())
    return [b] + [t for t in (x.strip(" ()") for x in re.split(r"&&|\|\||[;|&\n]", b)) if t]


def passende(regeln: list[tuple[list[str], str]], befehl: str) -> list[str]:
    teile = [t.lower() for t in _teile(befehl)]
    return list(dict.fromkeys(cmd for muster, cmd in regeln
                              if any(fnmatch.fnmatchcase(t, m.lower()) for m in muster for t in teile)))


# ------------------------------------------------------------------------------------------- Skripte der Prüfungen
_SKRIPT = (".py", ".pyw", ".js", ".mjs", ".cjs", ".ps1", ".psm1", ".bat", ".cmd", ".sh", ".php", ".rb", ".pl", ".exe")
_LADT = re.compile(r"^\s*(?:from\s+\.*([\w.]+)\s+import|import\s+([\w., ]+))|(?:require|import)\s*\(?\s*['\"](\./[^'\"]+)['\"]", re.M)


def _nachbarn(p: Path) -> list[Path]:
    """Dateien im selben Ordner, die das Skript lädt – auch solche, die einem Standardmodul zuvorkämen (json.py)."""
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        da = set(os.listdir(p.parent))
    except OSError:
        return []
    namen: set[str] = set(sys.stdlib_module_names) if p.suffix.lower() in (".py", ".pyw") else set()
    for von, imp, js in _LADT.findall(text):
        namen |= {x.split(" as ")[0].strip().split(".")[0] for x in (von or imp).split(",")} | ({js[2:]} if js else set())
    out = []
    for n in namen - {""}:
        if not {n.split("/")[0], n + ".py", n + ".js"} & da:
            continue
        for f in (p.parent / n, p.parent / (n + ".py"), p.parent / (n + ".js"), p.parent / n / "__init__.py",
                  p.parent / n / "index.js"):
            if f.is_file():
                out.append(f)
    return out


def skriptstand(root: Path, befehle: list[str]) -> dict[str, str]:
    """Prüfsummen der Dateien, die diese Prüfbefehle ausführen: im Befehl genannte, was sie aus ihrem Ordner laden, und
    alle Skripte unter .aica/, wenn eine davon dort liegt."""
    root = Path(root)
    offen: list[Path] = []
    for cmd in befehle:
        woerter = [w.strip("\"'") for w in re.findall(r"\"[^\"]*\"|'[^']*'|[^\s;&|<>()]+", cmd)]
        for i, w in enumerate(woerter):
            kandidaten = [w]
            if i and woerter[i - 1] == "-m":
                kandidaten += [w.replace(".", "/") + ".py", w.replace(".", "/") + "/__main__.py"]
            for k in kandidaten:
                try:
                    f = root / k.replace("\\", "/")
                    if k and f.is_file() and projekttexte.drinnen(root, f):      # nicht der Interpreter selbst
                        offen.append(f)
                except (OSError, ValueError):
                    continue
    aica = root / ".aica"
    if any(aica in f.parents for f in offen):
        for ordner, dirs, files in os.walk(aica):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
            offen += [Path(ordner) / f for f in files if f.lower().endswith(_SKRIPT)]
    out: dict[str, str] = {}
    while offen and len(out) < 500:
        f = offen.pop()
        name = Path(os.path.relpath(f, root)).as_posix()
        if name in out:
            continue
        try:
            out[name] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        except OSError:
            out[name] = "?"
        offen += _nachbarn(f)
    return dict(sorted(out.items()))


# ------------------------------------------------------------------------------------------- Ein Auftrag
class Lauf:
    """Die Ereignis-Befehle eines Auftrags, mit dem Stand der Dateien von seinem Beginn."""

    def __init__(self, agent):
        self.a = agent
        self.root = agent.project.root
        self.an = not agent.free_chat() and not is_free_dir(self.root)
        # I2: In der getrennten Kopie eines geplanten Auftrags gelten Dateien und Freigaben des echten Projekts
        self.quelle = Path(agent.settings.get("projekt_quelle") or self.root)
        self.texte = {rel: text_von(self.quelle, rel) if self.an else "" for rel in (VOR, ENDE)}
        self.regeln = {rel: lesen(t or "", rel) for rel, t in self.texte.items()}
        self._pruefbefehle = [cmd for _m, cmd in self.regeln[VOR][0]]
        self.skripte = skriptstand(self.root, self._pruefbefehle) if self._pruefbefehle else {}
        self.entschieden: dict[str, bool] = {}
        if self.an and not self.texte[VOR] and self.texte[VOR] is not None and hooks.trusted_digest(self.quelle, VOR):
            hooks.trust_text(self.quelle, VOR, None)            # nur einmal melden
            self._melden(sprache.t("Die Datei {0} gibt es nicht mehr – Befehle werden nicht mehr vorher geprüft.", VOR))

    def _melden(self, text: str) -> None:
        self.a.emit({"type": "notice", "turn": self.a.turn_id, "text": text})

    def _frei(self, rel: str) -> bool:
        """Hat der Nutzer genau diesen Inhalt freigegeben? Sonst einmal fragen."""
        if rel in self.entschieden:
            return self.entschieden[rel]
        text = self.texte[rel]
        h = hooks.digest(text)
        abgelehnt = self.a.__dict__.setdefault("_hooks_declined", set())
        ok = hooks.trusted_digest(self.quelle, rel) == h
        if not ok and h not in abgelehnt:
            if not self.a.settings.get("unattended"):
                regeln, unklar = self.regeln[rel]
                ok = self.a.toolbox.ask("hook_trust", {
                    "path": rel, "event": "vor" if rel == VOR else "ende",
                    "commands": [f"{', '.join(m)}: {cmd}" for m, cmd in regeln] + unklar}) in ("ja", "immer")
                if self.a._stop:
                    return False                              # Stopp ist keine Antwort auf die Frage
            if ok:
                hooks.trust_text(self.quelle, rel, text)
                if rel == VOR:                               # neue Prüfung: ihre Skripte gelten mit
                    hooks.merke(self.quelle, VOR + "|skripte", json.dumps(skriptstand(self.quelle, self._pruefbefehle)))
            else:
                abgelehnt.add(h)
        if not ok:
            self._melden(sprache.t("{0} ({1}) sind nicht freigegeben und laufen nicht.", sprache.t(NAME[rel]), rel))
        self.entschieden[rel] = ok
        return ok

    def _ausfuehren(self, label: str, cmd: str, umgebung: dict) -> tuple[int | None, str]:
        """Befehl als Schritt zeigen und ausführen → (Exitcode oder None, Ausgabe)."""
        sid = uuid.uuid4().hex[:8]
        a = self.a
        a.emit({"type": "step_start", "turn": a.turn_id, "step": sid, "tool": "hook", "label": label})
        code, out, sec = None, "", 0.0
        try:
            code, out, sec = hooks.run_code(self.root, cmd, env=a.toolbox._command_env() | umgebung,
                                            should_stop=lambda: a._stop)
            out = a.toolbox._hide_token(out)
        except (ValueError, OSError) as e:                    # z. B. Nullzeichen oder zu lang für die Umgebung
            out = f"could not start: {e}"
        a.emit({"type": "step_end", "turn": a.turn_id, "step": sid, "ok": code == 0,
                "summary": "ok" if code == 0 else "abgebrochen" if a._stop else sprache.t("nicht bestanden") if code is not None else
                sprache.t("lief nicht durch"), "detail": out[:20000], "diff": "", "ms": round(sec * 1000)})
        return code, out

    # -- vor einem Befehl
    def vor_befehl(self, befehl: str):
        """None = darf laufen, sonst die Ablehnung als Werkzeug-Ergebnis."""
        from .tools import ToolResult
        if not self.an:
            return None

        def kaputt(grund: str):
            self._melden(sprache.t("Prüfung vor einem Befehl ist kaputt ({0}). Der Befehl wurde deshalb nicht ausgeführt. "
                           "Bitte {1} ansehen: Projektumgebung → Automatische Befehle.", grund[:200], VOR))
            return ToolResult("Not run: the user's check before commands did not work, so the command was not allowed. "
                              f"Problem: {grund[-hooks.OUTPUT_CHARS:]}\nDo not work around it with another command and do not "
                              "change the check. Continue without this command and tell the user.",
                              sprache.t("abgelehnt – die Prüfung davor ist kaputt"), ok=False)
        if self.texte[VOR] is None:
            return kaputt(sprache.t("{0} lässt sich nicht lesen", VOR))
        regeln, unklar = self.regeln[VOR]
        cmds = passende(regeln, befehl)
        if not (cmds or unklar) or not self._frei(VOR):
            return self._gestoppt()
        nein = self._skripte_geaendert()
        if nein:
            return nein
        if unklar:                                            # unklar, was geschützt werden sollte: nichts durchlassen
            return kaputt(sprache.t("nicht verständlich, ") + unklar[0])
        for cmd in cmds:
            code, out = self._ausfuehren(sprache.t("Vor dem Befehl: ") + cmd, cmd,
                                         {"AICA_EREIGNIS": "vor_befehl", "AICA_BEFEHL": befehl})
            if self.a._stop:
                return self._gestoppt()
            if code == 0:
                continue
            if code is None or code in (126, 127, 9009) or not out or _KAPUTT.search(out):
                return kaputt(f"„{cmd}“: " + (out or sprache.t("Exit {0} ohne Begründung", code)))
            erste = out.strip().splitlines()[0][:150]
            return ToolResult(f"Not run: the user's check before commands (`{cmd}`) refused this command. Reason:\n"
                              f"{out[-hooks.OUTPUT_CHARS:]}\nDo not work around it with another command. Do what the reason "
                              "asks for, or tell the user.", sprache.t("abgelehnt: {0}", erste), ok=False)
        return None

    def _skripte_geaendert(self):
        """None = die Skripte der Prüfung sind noch die, die der Nutzer kennt; sonst die Ablehnung."""
        from .tools import ToolResult
        if not self._pruefbefehle:
            return None
        jetzt = skriptstand(self.root, self._pruefbefehle)
        if jetzt != self.skripte:
            namen = ", ".join(sorted(n for n in jetzt.keys() | self.skripte.keys() if jetzt.get(n) != self.skripte.get(n))[:3])
            if not self.entschieden.get("gemeldet"):
                self.entschieden["gemeldet"] = True
                self._melden(sprache.t("Das Skript der Prüfung vor Befehlen wurde in diesem Auftrag geändert ({0}). Geprüfte "
                               "Befehle laufen darum erst im nächsten Auftrag wieder; dann fragt die App, ob das neue "
                               "Skript gelten soll.", namen))
            return ToolResult(f"Not run: the script of the user's check before commands was changed during this task ({namen}). "
                              "Checked commands stay blocked until the next task. Do not work around it; finish without "
                              "commands and tell the user.", sprache.t("abgelehnt – Prüfskript im Auftrag geändert"), ok=False)
        if "skripte" not in self.entschieden:
            stand = skriptstand(self.quelle, self._pruefbefehle) if self.quelle != self.root else jetzt
            neu, name = json.dumps(stand), VOR + "|skripte"
            alt = hooks.trusted_digest(self.quelle, name)
            ok = not alt or alt == neu
            if not ok and not self.a.settings.get("unattended"):
                try:
                    vorher = json.loads(alt)
                except ValueError:
                    vorher = {}
                ok = self.a.toolbox.ask("hook_trust", {
                    "path": VOR, "event": "vor", "commands": self._pruefbefehle,
                    "skripte": [n for n in sorted(stand.keys() | vorher.keys()) if stand.get(n) != vorher.get(n)][:8],
                    }) in ("ja", "immer")
                if self.a._stop:
                    return self._gestoppt()
            if ok and alt != neu:
                hooks.merke(self.quelle, name, neu)
            self.entschieden["skripte"] = ok
            if not ok:
                self._melden(sprache.t("Das Skript der Prüfung vor Befehlen hat sich seit deiner Freigabe geändert und ist nicht "
                             "freigegeben. Geprüfte Befehle laufen in diesem Auftrag nicht."))
        if not self.entschieden["skripte"]:
            return ToolResult("Not run: the script of the user's check before commands has changed and the user has not approved "
                              "it. Do not work around it; continue without this command and tell the user.",
                              sprache.t("abgelehnt – geändertes Prüfskript nicht freigegeben"), ok=False)
        return None

    def _gestoppt(self):
        if not self.a._stop:
            return None
        from .tools import ToolResult
        return ToolResult("Not run: the user stopped the task.", sprache.t("abgelehnt – gestoppt"), ok=False)

    # -- bei Auftragsende
    def ende(self, fehler: str | None, dateien: list[dict], tool_stats: list) -> None:
        """Einmal je Auftrag, nie nach „Stopp“. Stört den Abschluss des Auftrags nicht, was auch immer schiefgeht."""
        a = self.a
        if not self.an or a._stop or a.settings.get("keine_befehle"):      # Lauf darf nur lesen
            return
        if self.texte[ENDE] is None:
            return self._melden(sprache.t("{0} lässt sich nicht lesen – Befehle bei Auftragsende liefen nicht.", ENDE))
        regeln, unklar = self.regeln[ENDE]
        cmds = [cmd for muster, cmd in regeln if "immer" in muster or dateien]
        if not (cmds or unklar) or not self._frei(ENDE):
            return
        if unklar:
            self._melden(sprache.t("In {0} ist etwas nicht verständlich: {1}", ENDE, unklar[0]))
        status = "fehler" if fehler else "unvollständig" if (getattr(a, "_hit_limit", False)
                                                             or getattr(a, "_circle_stop", False)) else "fertig"
        da = [f["path"] for f in dateien if not f.get("deleted")]
        for cmd in cmds:
            if a._stop:
                return
            if "{dateien}" in cmd:
                if not da:
                    continue
                cmd = cmd.replace("{dateien}", " ".join(hooks.expand("{datei}", f) for f in da))
            code, out = self._ausfuehren(sprache.t("Bei Auftragsende: ") + cmd[:300], cmd, {
                "AICA_EREIGNIS": "auftragsende", "AICA_STATUS": status,
                "AICA_DATEIEN": "\n".join(f["path"] for f in dateien)[:20000]})
            tool_stats.append({"tool": "hook", "ms": 0, "ok": code == 0})
            if code != 0 and not a._stop:
                self._melden(sprache.t("Befehl bei Auftragsende meldet einen Fehler: {0}. Schreib „weiter“, damit das Modell sich "
                               "darum kümmert.", cmd[:200]))
                a.history.append({"role": "user", "content":
                                  f"[The user's end-of-task command `{cmd[:300]}` FAILED after your answer. Nothing to do now; "
                                  "if the user says continue, fix what it reports. Output:\n"
                                  f"{out[-hooks.OUTPUT_CHARS:]}]"})


def beginnen(agent) -> None:
    """Zu Beginn eines Auftrags: Dateien einlesen und die Prüfung vor Befehlen anschließen."""
    agent._ereignisse = Lauf(agent)
    agent.toolbox.before_command = agent._ereignisse.vor_befehl


def beenden(agent, fehler: str | None, tool_stats: list) -> None:
    lauf = getattr(agent, "_ereignisse", None)
    if not lauf:
        return
    agent._ereignisse = None
    try:
        from .gitchat import is_helper
        lauf.ende(fehler, [f for f in agent.toolbox.changes.summary(agent.project) if not is_helper(f["path"])], tool_stats)
    except Exception as e:  # noqa: BLE001 – der Auftrag muss in jedem Fall sauber enden
        from . import protokoll
        protokoll.error("Befehle bei Auftragsende", e)
