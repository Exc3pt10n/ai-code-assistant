"""Große Sicherheitsprüfung (`/audit v1.2.3`): das ganze Projekt an einem festen Commit, mit Bericht im Projekt.

Baut auf review.py auf (suchen, dann jeden Verdacht am Code nachprüfen), aber ohne dessen Obergrenze: Hier wird jede Datei gelesen.
Das kann dauern und kosten, darum fragt die App vorher mit einer Schätzung. Antworten des Modells hebt sie je Commit auf, ein
Abbruch kostet also nur den laufenden Schritt.

Der Bericht folgt dem Aufbau, den Release-Prüfungen erwarten (geprüfter Stand, Ergebnis, offene Funde). „Bestanden“ schreibt die App
nie: Ob ein Release sicher genug ist, entscheidet ein Mensch."""
from __future__ import annotations

import hashlib
import json
import re
import time

from . import fremdtext, gitchat, kosten, projekttexte, review, sprache
from .backends import BackendError, ToolsUnsupported
from .config import data_dir
from .github import GitHubError

ORDNER = "security/audits"
VERSION = re.compile(r"v?\d+\.\d+\.\d+(?:-[\w.]+)?")
REGELDATEIEN = ("SECURITY.md", "AGENTS.md", "CLAUDE.md")
REGELN_MAX = 2500                                    # Zeichen Projektregeln je Aufruf, bei großen Cloud-Modellen das Fünffache
AUFHEBEN = 5                                         # so viele angefangene Prüfungen bleiben gespeichert
WORAUF = (review.LUECKEN + "; and business rules that can be bypassed: people approving or deciding their own requests, raising their own "
          "role, acting on people or tenants outside their scope, steps that can be skipped or repeated, checks that only the user "
          "interface makes, access that survives being locked, removed or expired (sessions, tokens, links, subscriptions), personal "
          "data that reaches people who must not see it")
STUFE = {"hoch": "HIGH", "mittel": "MEDIUM", "gering": "LOW"}
_FUNKTION = re.compile(r"\bcreate\s+or\s+replace\s+(?:function|procedure)\s+([\w.\"]+)\s*\(", re.I)
_EIGENE = ("umfang", "geschäftslogik", "technik", "findings")


def _nicht_hochladen() -> str:
    return sprache.t("Der Bericht beschreibt ungelöste Lücken. Lade ihn erst hoch, wenn sie behoben sind.")


def _regeln(project, platz: int) -> str:
    """Sicherheitsregeln des Projekts: Woran sich der Code halten soll, steht oft nur dort."""
    teile = [(n, projekttexte.lesen(project.root, n).strip()) for n in REGELDATEIEN]
    teile = [(n, t) for n, t in teile if t]
    out = ""
    for i, (n, t) in enumerate(teile):
        je = (platz - len(out)) // (len(teile) - i)
        out += f"--- {n}\n{t[:je]}\n"
    return fremdtext.neutral(out)


def _offen(root) -> str:
    """Offene Änderungen. Der eigene Bericht zählt nicht, sonst ließe sich eine unterbrochene Prüfung nicht fortsetzen."""
    return gitchat.git(root, "status", "--porcelain", "--untracked-files=all", "--", ".", f":(exclude){ORDNER}").strip()


def ersetzt(project, f: review.Fund) -> str:
    """Migrationen: Ersetzt eine spätere Datei die Funktion, in der der Fund steht? → diese Datei, sonst „“."""
    if not f.pfad.lower().endswith(".sql") or not f.zeile:
        return ""
    vorher = "\n".join((review._lesen(project, f.pfad) or [])[:f.zeile])
    namen = _FUNKTION.findall(vorher)
    if not namen:
        return ""
    rest = vorher[vorher.rfind(namen[-1]):]
    if len(re.findall(r"\$\w*\$", rest)) >= 2:       # der Rumpf ist schon zu Ende, der Fund steht dahinter
        return ""
    ordner, name = f.pfad.rpartition("/")[0], namen[-1].replace('"', "").lower()
    for rel in sorted((r for r in project.files if r.rpartition("/")[0] == ordner and r > f.pfad and r.endswith(".sql")), reverse=True):
        if name in (n.replace('"', "").lower() for n in _FUNKTION.findall("\n".join(review._lesen(project, rel) or []))):
            return rel
    return ""


class Audit(review.Pruefung):
    def __init__(self, agent, tid, cmd, calls_stats, tool_stats):
        super().__init__(agent, tid, cmd, calls_stats, tool_stats)
        self.sicherheit, self.worauf = True, WORAUF
        self.hoechstens = 0
        self.fassung = next(iter(VERSION.findall(self.args)), "")
        self.commit, self.neu, self.warnung = "", 0, ""
        self.antworten: dict[str, str] = {}

    # -- Antworten je Commit aufheben
    def _laden(self) -> None:
        d = data_dir() / "audit"
        d.mkdir(parents=True, exist_ok=True)
        wer = hashlib.sha256(f"{self.a.project.root}\n{self.a.settings['model']}".encode()).hexdigest()[:12]
        self.datei = d / f"{wer}-{self.commit[:12]}.jsonl"
        try:
            for z in self.datei.read_text(encoding="utf-8").splitlines():
                try:
                    k, v = json.loads(z)
                    self.antworten[k] = v            # „“: war nicht auswertbar, beim nächsten Mal neu fragen
                except ValueError:                   # beim Abbruch halb geschrieben
                    continue
        except OSError:
            pass
        for alt in sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[AUFHEBEN:]:
            alt.unlink(missing_ok=True)

    def _fragen(self, prompt: str, suche: bool = False) -> str:
        k = self.letzter = hashlib.sha256(prompt.encode()).hexdigest()[:24]
        if self.antworten.get(k):
            return self.antworten[k]
        antwort = super()._fragen(prompt, suche)
        self.neu += 1
        if antwort:
            self._merken(k, antwort)
        return antwort

    def _merken(self, k: str, antwort: str) -> None:
        self.antworten[k] = antwort
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write(json.dumps([k, antwort], ensure_ascii=False) + "\n")

    # -- Ablauf
    def _hindernis(self) -> str:
        root = self.a.project.root
        if not self.fassung:
            return sprache.t("Nenne die Version, für die der Bericht gilt, zum Beispiel `/audit v1.2.3`.")
        if not gitchat.is_repo(root) or not gitchat.has_commits(root):
            return sprache.t("Die große Sicherheitsprüfung gilt immer für einen festen Commit. Dieses Projekt hat noch keinen.")
        if _offen(root):
            return sprache.t("Es gibt offene Änderungen. Der Bericht gilt für einen festen Commit, also bitte erst committen oder verwerfen.")
        alt = projekttexte.lesen(root, self.ziel)
        if alt and re.search(r"^(Ergebnis|Result):\s*(bestanden|passed)\s*$", alt, re.M):
            return sprache.t("`{0}` gibt es schon, mit dem Ergebnis „bestanden“. AICA überschreibt ihn nicht.", self.ziel)
        return ""

    def _erlaubt(self, dateien: int, zeichen: int, rufe: int) -> bool:
        """Vor dem Start fragen: Bei großen Projekten sind das hunderte Aufrufe."""
        offen = max(0, rufe - sum(map(bool, self.antworten.values())))
        text = sprache.t("Große Sicherheitsprüfung für {0} mit {3}. Dateien: {1}, Anfragen: mindestens {2}.", self.fassung, dateien, offen, self.a.settings["model"])
        if offen < rufe:
            text += " " + sprache.t("{0} sind vom letzten Mal schon beantwortet.", rufe - offen)
        preis = kosten.preis(self.a.settings["model"])
        if preis:
            text += " " + sprache.t("Allein das Lesen kostet etwa {0} $, Nachdenken und Nachprüfen kommen dazu.",
                                    sprache.zahl(f"{zeichen / 3.2 / 1e6 * preis[0] * offen / max(1, rufe):.2f}"))
        if (self.a.project.root / self.ziel).exists():
            text += " " + sprache.t("Der vorhandene Bericht `{0}` wird dabei ersetzt.", self.ziel)
        self.warnung = self._oeffentlich()
        if self.warnung:
            text += " " + self.warnung
        ja = sprache.t("Prüfung starten")
        a = self.a.toolbox.ask("question", {"questions": [{"question": text, "multi": False, "options": [
            {"label": ja, "description": sprache.t("Du kannst jederzeit anhalten. Dieselbe Prüfung macht später dort weiter.")},
            {"label": sprache.t("Nicht jetzt"), "description": ""}]}]})
        from .tools import parse_answers
        return (parse_answers(a, 1) or [""])[0] == ja

    def _oeffentlich(self) -> str:
        """Der Bericht nennt offene Lücken: Warnen, wenn ihn nach dem Hochladen jeder lesen könnte oder die App es nicht weiß."""
        g = self.a.toolbox._github()
        if not gitchat.git(self.a.project.root, "remote", check=False).strip():
            return ""
        try:
            voll = g.repo_name(self.a.project.root)
            info = g.repo_info(voll) if voll else None
        except GitHubError:
            info = None
        if info and info["private"]:
            return ""
        return sprache.t("Das Repository ist öffentlich.") + " " + _nicht_hochladen() if info else \
            sprache.t("Ob das Repository öffentlich ist, ließ sich nicht feststellen.") + " " + _nicht_hochladen()

    def laufen(self) -> str:
        self.ziel = f"{ORDNER}/{self.fassung}.md"
        titel = f"## {sprache.t('Große Sicherheitsprüfung')} {self.fassung}".rstrip()
        if grund := self._hindernis():
            return f"{titel}\n\n{grund}"
        root, project = self.a.project.root, self.a.project
        self.commit = gitchat.git(root, "rev-parse", "HEAD").strip()
        u = self._schritt(sprache.t("Umfang bestimmen"), self._ganzes)
        # Eigene Berichte zitieren alte Lücken, daran soll sich die Suche nicht festbeißen
        u.abschnitte = [a for a in u.abschnitte if not a.pfad.startswith(ORDNER + "/")]
        if not u.abschnitte:
            return f"{titel}\n\n" + sprache.t("Darin gibt es keinen Code zu prüfen.")
        platz = int(int(self.a.settings["num_ctx"]) * 3.2 * 0.45)
        self.regeln = _regeln(project, min(REGELN_MAX * self.mal, platz // 4))
        teile = review.portionen(u.abschnitte, max(2500, min(review.PORTION * self.mal, platz) - len(self.regeln)))
        self.hoechstens = 10 * len(teile) + 200          # nur gegen Endlosschleifen
        self.dateien = len({a.pfad for a in u.abschnitte})
        self._laden()
        if not self._erlaubt(self.dateien, sum(len(a.text) for a in u.abschnitte), len(teile)):
            return f"{titel}\n\n" + sprache.t("Nicht gestartet. Es wurde nichts geprüft und nichts geändert.")
        t0, funde, rest = time.time(), [], []
        for i, t in enumerate(teile):
            vorher = len(self.roh)
            try:
                funde += self._suchen(t, u, "")
                if len(self.roh) > vorher or self.leer:
                    self._merken(self.letzter, "")
                    rest += [a.pfad for a in t]          # nicht auswertbar heißt nicht geprüft
            except (BackendError, ToolsUnsupported) as e:
                if not self.neu:
                    raise                                # Modell gar nicht erreichbar
                self.fehler.append(str(e)[:200])
                rest += [a.pfad for x in teile[i:] for a in x]
                break                                    # Rest später: Die Antworten bis hier sind aufgehoben
        funde = self._ohne_doppelte(funde)
        for f in funde:
            self._vorab(f, u)
            if f.stand == "offen" and (neuer := ersetzt(project, f)):
                f.stand, f.grund = "verworfen", sprache.t("{0} ersetzt diese Funktion später", neuer)
        for f in sorted((f for f in funde if f.stand == "offen"), key=lambda f: review.RANG[f.schwere]):
            try:
                self._nachpruefen(f, u)
            except (BackendError, ToolsUnsupported) as e:
                self.fehler.append(str(e)[:200])
                break
        funde = self._ohne_doppelte(funde)
        rest = list(dict.fromkeys(rest))
        if gitchat.git(root, "rev-parse", "HEAD").strip() != self.commit or _offen(root):
            return f"{titel}\n\n" + sprache.t("Während der Prüfung hat sich das Projekt geändert. Der Bericht würde für keinen festen Stand gelten, darum gibt es keinen. "
                                              "Starte die Prüfung noch einmal, beim selben Commit geht das schon Beantwortete schnell.")
        text = bericht(self, funde, u.ausgelassen, rest)
        self.a.toolbox.seen_files.add(self.ziel)         # „erst lesen“ gilt für das Modell, geschrieben hat die App
        r = self.a._run_step(self.tid, "write_file", {"path": self.ziel, "content": text}, self.tools)
        return self._antwort(titel, funde, rest, r.ok, time.time() - t0)

    def _ganzes(self):
        self.a.project.refresh()
        u = review._projekt(self.a.project)
        n = len({a.pfad for a in u.abschnitte})
        return u, f"{n} {sprache.t('Dateien')}, Commit {self.commit[:7]}", ""

    def _antwort(self, titel: str, funde, rest, geschrieben: bool, dauer: float) -> str:
        gut, offen = _sortiert(funde, "bestaetigt"), _sortiert(funde, "offen")
        schwer = [f for f in gut if f.schwere != "gering"]
        t = [titel, sprache.t("**{0} bestätigte Funde**, davon {1} mit Schwere hoch oder mittel. {2} Hinweise blieben unklar.", len(gut), len(schwer), len(offen))]
        if rest:
            t.append(sprache.t("**Nicht vollständig:** {0} von {1} Dateien fehlen ganz oder teilweise. Starte `/audit {2}` noch einmal, dann macht die Prüfung dort weiter.",
                               len(rest), self.dateien, self.fassung))
        if self.fehler:
            t.append(sprache.t("Fehler des Modells: {0}", "; ".join(dict.fromkeys(self.fehler))[:300]))
        t += [f"{i}. **{sprache.t(f.schwere)}** · `{f.pfad}:{f.zeile}` – {f.problem}" for i, f in enumerate(schwer[:15], 1)]
        t.append(sprache.t("Der Bericht steht in `{0}`.", self.ziel) if geschrieben else sprache.t("Der Bericht wurde nicht gespeichert."))
        if geschrieben and self.warnung:
            t.append(f"**{self.warnung}**")
        t.append(sprache.t("Das Ergebnis steht dort auf „offen“. Auf „bestanden“ setzt es ein Mensch, wenn die Funde behoben und die Punkte unter „Nicht geprüft“ "
                           "erledigt sind. Ein Sprachmodell übersieht Lücken, eine Prüfung ohne Funde beweist keine Sicherheit."))
        return "\n\n".join(t)


def _sortiert(funde, stand):
    return sorted((f for f in funde if f.stand == stand), key=lambda f: (review.RANG[f.schwere], f.pfad, f.zeile or 0))


def _zelle(text: str) -> str:
    return re.sub(r"\s+", " ", text).replace("|", "\\|").strip()


def bericht(p: Audit, funde, ausgelassen, rest) -> str:
    """Feste deutsche Feldnamen: Freigabe-Skripte lesen sie. Der Text dahinter folgt der Sprache der App."""
    root = p.a.project.root
    gut, offen = _sortiert(funde, "bestaetigt"), _sortiert(funde, "offen")
    schwer = sum(f.schwere != "gering" for f in gut + offen)     # Unklares zählt als offen, bis es jemand entscheidet
    t = [f"# {sprache.t('Sicherheitsprüfung')} {p.fassung}", "",
         f"Geprüfter Stand: {p.commit}", "Ergebnis: offen", f"Offene Findings (HIGH/MEDIUM): {schwer}", "",
         sprache.t("Datum: {0} · Durchgeführt von: AI Code Assistant (`/audit`, Modell {1})", time.strftime("%Y-%m-%d"), p.a.settings["model"]), "",
         "## Umfang", "",
         sprache.t("- {0} von {1} Quelldateien vollständig gelesen, in Abschnitten und jeden Abschnitt für sich", p.dateien - len(rest), p.dateien),
         sprache.t("- jeder Verdacht in einem zweiten Durchgang an der Stelle im Code nachgeprüft: {0} bestätigt, {1} unklar, {2} verworfen",
                   len(gut), len(offen), sum(f.stand == "verworfen" for f in funde))]
    fehlt = [sprache.t("- das laufende System und der tatsächliche Stand der Datenbank (nur der Quelltext)"),
             sprache.t("- Zusammenhänge, die sich erst über viele Dateien ergeben")]
    if rest:
        fehlt.append(sprache.t("- ganz oder teilweise nicht gelesen: ") + ", ".join(f"`{x}`" for x in rest))
    if ausgelassen:
        fehlt.append(sprache.t("- ausgelassen (Zugangsdaten, Erzeugtes oder nicht lesbar): ") + ", ".join(f"`{x}`" for x in dict.fromkeys(ausgelassen)))
    t += ["", f"### {sprache.t('Nicht geprüft')}", "", *fehlt, "", "## Geschäftslogik", "",
          sprache.t("Gesucht wurde auch nach umgehbaren Geschäftsregeln (eigene Anträge entscheiden, fremde Bereiche, übersprungene Schritte, Zugriff nach dem "
                    "Entzug von Rechten). Eine Bestätigung je Regel ist das nicht. Bitte die wichtigsten Regeln einzeln ergänzen."),
          "", "## Technik", "", sprache.t("Gesucht wurde nach eingeschleusten Befehlen, fehlenden Prüfungen von Anmeldung und Rechten, Zugangsdaten im Code, unsicherer "
                                          "Verschlüsselung und unsicheren Uploads.")]
    vorlage = projekttexte.lesen(root, f"{ORDNER}/TEMPLATE.md")
    for ueberschrift in re.findall(r"^## +(.+?)\s*$", vorlage, re.M):
        if ueberschrift.lower() not in _EIGENE:
            t += ["", f"## {ueberschrift}", "", sprache.t("Von AI Code Assistant nicht bewertet, bitte ergänzen.")]
    t += ["", "## Findings", "", "| # | Schwere | Bereich | Kurzbeschreibung | Status |", "|---|---|---|---|---|"]
    for i, f in enumerate(gut + offen, 1):
        t.append(f"| {i} | {STUFE[f.schwere]} | `{_zelle(f.pfad)}{':' + str(f.zeile) if f.zeile else ''}` | {_zelle(f.problem)} | "
                 + (sprache.t("offen") if f in gut else sprache.t("offen, unklar: {0}", _zelle(f.grund or sprache.t("nicht nachgeprüft")))) + " |")
    if not gut + offen:
        t.append(f"| – | – | – | {sprache.t('keine')} | – |")
    if gut and any(f.vorschlag for f in gut):
        t += ["", f"### {sprache.t('Vorschläge')}", "", *(f"{i}. {_zelle(f.vorschlag)}" for i, f in enumerate(gut, 1) if f.vorschlag)]
    return "\n".join(t) + "\n"
