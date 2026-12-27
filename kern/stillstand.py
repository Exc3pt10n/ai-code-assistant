"""Stillstand erkennen: Die Tests bleiben trotz mehrerer Änderungen genau gleich rot.

Gesehen 26.12.2026 (0.30.28): 50 Minuten an einem Integrationstest, zehn Läufe hintereinander mit „1 passing, 2 failing“,
dazwischen jedes Mal ein Umbau derselben Hilfsfunktion. Die vorhandenen Bremsen griffen nicht: Der Testbefehl schrieb
seine Ausgabe in eine Datei (`mocha … > strategy2.log 2>&1`), am Befehl selbst war nur „exit code 2“ zu sehen, und beim
Nachlesen der Datei suchte niemand nach einem Testergebnis. Jede Lesestelle galt außerdem als etwas Neues.

Deshalb gehört hier zu jedem Testlauf auch, was das Modell danach aus seiner Ausgabedatei liest. Gezählt werden nur Läufe
nach einer Änderung mit einem Ergebnis, das es so schon gab. Weniger rote oder andere rote Tests beginnen neu.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HINWEIS_AB = 4       # so viele gleiche rote Läufe: zum Wechsel des Ansatzes auffordern
STOPP_AB = 7         # … und so viele: anhalten

# Das eigene Prüfskript (_selbsttest.py) gehört nicht dazu: Dafür gibt es eine eigene Bremse mit eigenem Budget
_TEST = re.compile(r"\btests?\b|\btest[_:]\w|\w_test\.\w+|\.(?:test|spec)\.\w+|"
                   r"\b(?:pytest|unittest|jest|vitest|phpunit|mocha)\b", re.I)
_BAU = re.compile(r"\b(?:tsc|build|compileall)\b", re.I)
# Befehle, die eine Testdatei nur ansehen, und Einzeiler zum Ausprobieren sind keine Testläufe
_KEIN_LAUF = re.compile(r"^\s*(?:git|gh|findstr|grep|rg|find|type|cat|head|tail|more|less|sed|awk|dir|ls|cd|echo|del|rm|cp|copy|mv|move|mkdir|"
                        r"md|touch|wc|diff|fc|get-content|gc|select-string|remove-item|eslint|(?:npx|npm|pnpm|yarn)\s+(?:i|ci|install|add|eslint|run\s+lint\S*)|"
                        r"pip\S*|(?:python\S*|py)\s+-m\s+pip)\b|\s(?:-e|-c|-r|--eval|--check)\s+[\"']|\bnode\s+--check\b", re.I)
_SKRIPT = re.compile(r"\s-[cer]\s+[\"']|^\s*(?:import|from|const|let|var|def)\s", re.M)
_TEILE = re.compile(r"(?:\"[^\"\n]*\"|'[^'\n]*'|&\d|[^|;&\n\"'])+")
_ZIEL = re.compile(r"(?:(?<![<>=\-&\d])[12&]?>>?\s*|\b(?:tee|tee-object|out-file)\s+(?:-(?!filepath)\w+\s+)*(?:-filepath\s+)?)"
                   r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s&|;<>\"']+)", re.I)
_UMLEITUNG = re.compile(r"\s*[12&]?>>?\s*(?:&\d|\"[^\"\n]+\"|[^\s&|;<>]+)")

_FARBE = re.compile(r"\x1b?\[\d+(?:;\d+)*m")
_ZEILENNR = re.compile(r"^\s*\d+[|:]\s?")             # read_file, findstr /N, grep -n
_PROTOKOLL = re.compile(r"^\s*\[?\d{4}-\d\d-\d\d[T ]\d\d:\d\d")      # Zeile eines Programmprotokolls, kein Testergebnis
_ROT = re.compile(r"\w*(?:Error|Exception)\b.*:|^\s*E\s{2,}\S|^\s*(?:FAILED|FAIL|ERROR|FEHLT)\b|^\s*(?:●|✕|✖|×|✗)\s|^\s*not ok\b|"
                  r"^\s*(?:Expected|Received|Actual|Erwartet)\b.*:|\berror (?:TS|CS)\d+|^--- FAIL", re.I)
_MOCHA = re.compile(r"^\s*\d+\) .+\n(?:\s+.*\n){0,6}?\s+(\S.*?):[ \t]*\n[ \t]*\n", re.M)

_ZEIGT_AUF_FEHLER = re.compile(r"fix|beheb|repar|korrig|fehl|\bbug|\brot(?:e[nrs]?)?\b|tests?\b|funktionier|kaputt|error|fail|absturz|crash|"
                               r"weiter|continue|ansatz|approach|nochmal|noch einmal|again", re.I)


def _glatt(zeile: str) -> str:
    """Ohne Zahlen: Zeilennummern, Zeiten und Messwerte ändern sich, auch wenn derselbe Fehler bleibt."""
    return re.sub(r"\s+", " ", re.sub(r"0x[0-9a-f]+|\d+(?:[.,]\d+)*", "0", zeile, flags=re.I)).strip()[:240]


def testbefehl(command: str) -> str | None:
    """Der Teil des Befehls, der Tests startet, ohne Umleitung und Filter. None: kein Testlauf."""
    zeilen = (command or "").strip().split("<<")[0].splitlines()
    if len(zeilen) > 1 and _SKRIPT.search(command):
        zeilen = zeilen[:1]                              # mitgegebenes Skript: Sein Text ist kein Befehl
    teile = [t.strip() for t in _TEILE.findall("\n".join(zeilen))]
    laeufe = [t for t in teile if t and not _KEIN_LAUF.search(t) and (_TEST.search(ohne := _UMLEITUNG.sub("", t)) or _BAU.search(ohne))]
    return " & ".join(" ".join(_UMLEITUNG.sub("", t).split()) for t in laeufe) or None


def ausgabedateien(command: str) -> list[str]:
    """Namen der Dateien, in die der Befehl schreibt."""
    namen = [m.strip("\"'").replace("\\", "/").rsplit("/", 1)[-1] for m in _ZIEL.findall(command or "")]
    return [n for n in namen if n and n.lower() not in ("nul", "null", "$null") and not n.startswith("&")]


@dataclass
class Lauf:
    befehl: str
    stand: str                    # Fingerabdruck der geänderten Dateien beim Start
    vorher: bool                  # noch vor der ersten Änderung
    code: str                     # Exit-Code oder „Zeitgrenze“
    dateien: list[str]
    gut: int | None = None
    schlecht: int | None = None
    zeilen: dict = field(default_factory=dict)     # geglättet → wie gelesen
    namen: list = field(default_factory=list)

    @property
    def rot(self) -> bool:
        return self.code != "0" or bool(self.schlecht)

    @property
    def bekannt(self) -> bool:
        return self.schlecht is not None or bool(self.zeilen)

    def lesen(self, text: str, zaehlen, testnamen) -> None:
        zeilen = [_ZEILENNR.sub("", _FARBE.sub("", z)) for z in (text or "").splitlines()]
        zeilen = [z for z in zeilen if not _PROTOKOLL.match(z) and not z.startswith(("$ ", "(adapted from", "[exit code"))]
        sauber = "\n".join(zeilen) + "\n"
        stand = zaehlen(sauber)
        if stand:
            if stand[0] or stand[1]:
                self.gut = stand[0] if stand[0] or self.gut is None else self.gut
            if stand[1]:                       # „1 passing“ allein sagt nichts über die roten
                self.schlecht = stand[1]
        for z in zeilen:
            if _ROT.search(z) and len(self.zeilen) < 200:
                self.zeilen.setdefault(_glatt(z), z.strip()[:240])
        for n in [m.group(1).strip() for m in _MOCHA.finditer(sauber)] + testnamen(sauber, 20):
            if n not in self.namen:
                self.namen.append(n)

    def gleicht(self, alt: "Lauf") -> bool:
        """Dasselbe rote Ergebnis? Verglichen wird nur, was von beiden Läufen bekannt ist."""
        for a, b in ((self.schlecht, alt.schlecht), (self.gut, alt.gut)):
            if a is not None and b is not None and a != b:
                return False
        if self.zeilen and alt.zeilen:
            if self.schlecht is not None and alt.schlecht is not None:
                return set(self.zeilen) <= set(alt.zeilen) or set(alt.zeilen) <= set(self.zeilen)
            return set(self.zeilen) == set(alt.zeilen)      # ohne Anzahl ist jede verschwundene Meldung ein Fortschritt
        if self.schlecht is not None and alt.schlecht is not None:
            return True
        return self.code == alt.code

    def schlechter(self, alt: "Lauf") -> bool:
        if None in (self.gut, self.schlecht, alt.gut, alt.schlecht):
            return False
        return self.gut <= alt.gut and self.schlecht >= alt.schlecht


class Stillstand:
    """Testläufe eines Auftrags. `lauf` und `gelesen` füttern, `pruefen` sagt, ob es nicht vorangeht."""

    def __init__(self, auftrag: str = "", umbau: bool = False, zaehlen=lambda t: None, testnamen=lambda t, n: []):
        self._zaehlen, self._testnamen = zaehlen, testnamen
        # Umbau: Tests, die schon vorher rot waren, bleiben oft über viele Schritte rot, ohne dass es am Umbau liegt
        self._alt_egal = umbau or not _ZEIGT_AUF_FEHLER.search(auftrag or "")
        self._faktor = 2 if umbau else 1
        self.neu()

    def neu(self) -> None:
        """Von vorn zählen, z. B. weil der Nutzer einen Hinweis gegeben hat."""
        self.laeufe: list[Lauf] = []
        self._gewarnt = False

    def lauf(self, command: str, text: str, ok: bool, stand: str, vorher: bool) -> bool:
        """Ausgeführter Befehl. True, wenn es ein Testlauf war."""
        befehl = testbefehl(command)
        if not befehl:
            return False
        m = re.search(r"^\[exit code (-?\w+)", text or "", re.M)
        code = m.group(1) if m else "0" if ok else "Zeitgrenze"
        letzter = self.laeufe[-1] if self.laeufe else None
        if letzter and letzter.befehl == befehl and letzter.stand == stand and letzter.code == code:
            letzter.dateien = ausgabedateien(command) or letzter.dateien      # nur wiederholt, nichts geändert
        else:
            letzter = Lauf(befehl, stand, vorher, code, ausgabedateien(command))
            self.laeufe.append(letzter)
            del self.laeufe[:-60]
        letzter.lesen(text, self._zaehlen, self._testnamen)
        return True

    def gelesen(self, argumente: str, text: str) -> None:
        """Werkzeug, das vielleicht die Ausgabedatei des letzten Testlaufs gelesen hat."""
        if self.laeufe and any(re.search(r"(?<![\w.-])" + re.escape(d) + r"(?![\w-])", argumente) for d in self.laeufe[-1].dateien):
            self.laeufe[-1].lesen(text, self._zaehlen, self._testnamen)

    def gleiche(self) -> list[Lauf]:
        """Die Läufe seit dem letzten Fortschritt, die dasselbe rote Ergebnis hatten (jeder nach einer Änderung)."""
        reihe: list[Lauf] = []
        gesehen: dict[str, list[Lauf]] = {}
        alt = {z for l in self.laeufe if l.vorher for z in l.zeilen} if self._alt_egal else set()
        for i, l in enumerate(self.laeufe):
            if not l.rot:
                if _TEST.search(l.befehl) or l.befehl in gesehen:
                    reihe, gesehen = [], {}
                continue
            if not l.bekannt and l.dateien and i == len(self.laeufe) - 1:
                break                                    # das Modell hat das Ergebnis noch nicht gelesen
            if l.zeilen and set(l.zeilen) <= alt:
                continue
            bisher = gesehen.setdefault(l.befehl, [])
            if not bisher:
                bekannte = {z for ls in gesehen.values() for g in ls for z in g.zeilen}
                schon = bool(l.zeilen) and set(l.zeilen) <= bekannte     # anderer Aufruf, dieselben Fehler
            else:
                schon = any(l.gleicht(g) for g in (bisher if l.bekannt else bisher[-1:]))
                if not schon and not any(l.schlechter(g) for g in bisher):
                    reihe = []                           # besser oder ein anderer Fehler: Es bewegt sich etwas
            bisher.append(l)
            if not reihe:
                reihe = [l]
            elif schon and l.stand != reihe[-1].stand:
                reihe.append(l)
        return reihe

    def pruefen(self) -> str | None:
        """„hinweis“ (einmal je Stillstand), „stopp“ oder None."""
        n = len(self.gleiche())
        if n < HINWEIS_AB * self._faktor:
            self._gewarnt = False
            return None
        if not self._gewarnt:
            self._gewarnt = True
            return "hinweis"
        return "stopp" if n >= STOPP_AB * self._faktor else None

    def fakten(self) -> dict:
        """Was rot ist, für Hinweis und Zusammenfassung."""
        reihe = self.gleiche()
        bestes = next((l for l in reversed(reihe) if l.schlecht is not None), None)
        namen = next((l.namen for l in reversed(reihe) if l.namen), [])
        zeilen = next((list(l.zeilen.values()) for l in reversed(reihe) if l.zeilen), [])
        return {"anzahl": len(reihe), "befehl": reihe[-1].befehl if reihe else "", "gut": bestes.gut if bestes else None,
                "schlecht": bestes.schlecht if bestes else None, "namen": namen[:6], "zeilen": zeilen[:8]}


def _belege(f: dict) -> str:
    teile = [f"Command: {f['befehl']}"]
    if f["schlecht"] is not None:
        teile.append(f"Result every time: {f['gut'] or 0} passed, {f['schlecht']} failed")
    teile += [f"Still failing: {n}" for n in f["namen"]] + ["  " + z for z in f["zeilen"]]
    return "\n".join(teile)


def hinweis(f: dict, dateien: list[str], fremd=lambda t: t) -> str:
    """Aufforderung ans Modell, den Ansatz zu wechseln."""
    wo = f" All your changes so far went into: {', '.join(dateien[:5])}." if dateien else ""
    return (f"[AI Code Assistant: the last {f['anzahl']} test runs ended with the same failures, although you changed the code before "
            f"each run.\n{fremd(_belege(f))}\nThe cause is most likely not where you are looking.{wo} Do not make another variation of the "
            "same change. Before the next edit:\n"
            "1. Name the assumption that all your attempts share, and check it with real output.\n"
            "2. Check which input values the code under test really receives at that moment (also from your own test helpers and "
            "fakes), not only when it runs.\n"
            "3. If the test setup itself is the obstacle (timing, processes, network), test the logic directly with a smaller test.\n"
            "Do not change expected values just to match the result. If these tests already failed before your changes and are not "
            "part of the task, leave them and say so. If you cannot find the cause, stop and tell the user what you know.]")


def abschluss(f: dict) -> str:
    """Bitte um die Zusammenfassung, bevor der Auftrag anhält."""
    return (f"[AI Code Assistant stops here: {f['anzahl']} test runs in a row ended with the same failures despite your changes. Do not call "
            "any more tools. Write a short summary for the user, in the language of the user's task, in simple words:\n"
            "1. What you tried (one short line per attempt that was really different).\n"
            "2. What still fails, and what works.\n"
            "3. What you think the cause is, and clearly mark it as a guess.\n"
            "4. What you would try next, or what you need from the user.\n"
            "Also name every expected value in a test that you changed. Do not claim that the task is done.]")
