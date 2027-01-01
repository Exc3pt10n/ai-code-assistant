"""Handelt das Modell ohne Auftrag? Grundlage der zusätzlichen Rückfrage, auch bei „Alles ohne Nachfrage“.

Gesehen 25.12.2026: Das Modell löschte Zweige, obwohl die Rückfrage dazu übersprungen wurde, und pushte nach einer reinen
Frage zum Stand des Forks. Der Hinweis im Prompt allein reicht nicht, deshalb entscheidet hier die App:

* Reine Frage oder nur eine Suche („Suche nach Logikfehlern“): Git-Stand, Dateien und installierte Pakete ändern sich nur nach
  einer Rückfrage.
* Rückfrage übersprungen oder mit Nein beantwortet: Git-Befehle und Löschen nur nach einer Rückfrage.
* Sonst: Git-Befehle, die etwas verändern, laufen ohne Rückfrage nur, wenn der Auftrag davon spricht.

Es ist eine Heuristik wie guard.py: Skripte, die selbst git aufrufen, erkennt sie nicht. Im Zweifel wird einmal zu viel gefragt."""
from __future__ import annotations

import os
import re

from . import absicht, guard, sprache

_I = re.IGNORECASE

# git-Befehle, die Zweige, Commits, Tags oder Zwischenablagen verändern. Dateien zurückholen und „add“ gehören nicht dazu.
_IMMER = {"commit", "merge", "rebase", "cherry-pick", "revert", "reset", "pull", "push", "am", "filter-branch", "filter-repo",
          "update-ref", "symbolic-ref", "replace", "bisect", "gc", "prune", "send-pack", "switch", "clean"}
_MIT_WERT = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
_ZWEIG_LIEST = re.compile(r"(?:-[avrli]+|--(?:all|remotes|list|show-current|merged|no-merged|contains|no-contains|points-at|sort|"
                          r"format|column|no-column|verbose|color|no-color)(?:=.*)?)$")
_ZWEIG_WERT = {"--merged", "--no-merged", "--contains", "--no-contains", "--points-at", "--sort", "--format"}
_LOESCHT = {"-d", "-D", "--delete"}


def _git_teile(command: str):
    """[(Unterbefehl, weitere Wörter)] für jeden git-Aufruf im Befehl, auch in „cmd /c …“ und „bash -c …“."""
    for zeile in guard._zeilen(guard.normal(command or "")):
        for seg in guard._SPLIT.split(zeile):
            toks = [re.sub(r"[\"']", "", t) for t in guard._programm_ab(guard._tokens(seg.strip(" \t({@")))]
            if not toks:
                continue
            name = guard._name(toks[0])
            if name in ("cmd", "powershell", "pwsh", "bash", "sh"):
                innen = guard._inner(name, toks)
                if innen and innen != "?":
                    yield from _git_teile(innen)
                continue
            if name != "git":
                continue
            rest = [t.rstrip(")") for t in toks[1:]]
            while rest and rest[0].startswith("-"):
                rest = rest[2:] if rest[0] in _MIT_WERT else rest[1:]
            if rest:
                yield rest[0].lower(), rest[1:]


def git_tat(command: str) -> str:
    """Was der Befehl am Git-Stand ändert: "" (nichts), "aendert" oder "loescht" (Zweige, Tags, Zwischenablagen)."""
    tat = ""
    for sub, rest in _git_teile(command):
        worte = [r for r in rest if not r.startswith("-")]
        if "--help" in rest or "-h" in rest or "--dry-run" in rest:
            continue
        if sub == "branch":
            if _LOESCHT & set(rest):
                return "loescht"
            offen, i = [], 0
            while i < len(rest):
                if rest[i] in _ZWEIG_WERT:
                    i += 1
                elif not _ZWEIG_LIEST.match(rest[i]):
                    offen.append(rest[i])
                i += 1
            if offen and not {"-l", "--list"} & set(rest):
                tat = "aendert"
        elif sub == "tag":
            if _LOESCHT & set(rest):
                return "loescht"
            if worte and not re.search(r"(?:^|\s)(?:-l|--list|-n\d*|--contains|--points-at|--merged|--no-merged|-v|--sort)\b", " ".join(rest)):
                tat = "aendert"
        elif sub == "stash":
            if worte[:1] in (["drop"], ["clear"]):
                return "loescht"
            if worte[:1] not in (["list"], ["show"]):
                tat = "aendert"
        elif sub == "checkout":
            # „git checkout -- datei“ holt Dateien zurück, „git checkout zweig“ wechselt den Stand
            if "--" not in rest and not any(re.search(r"[^/]\.\w{1,5}$|^\.$", w) for w in worte):
                tat = "aendert"
        elif sub == "remote":
            if worte[:1] in (["add"], ["remove"], ["rm"], ["rename"], ["set-url"], ["prune"]):
                tat = "aendert"
        elif sub == "worktree":
            if worte[:1] in (["remove"], ["prune"]):
                return "loescht"
            if worte[:1] != ["list"]:
                tat = "aendert"
        elif sub == "reflog":
            if worte[:1] in (["delete"], ["expire"]):
                return "loescht"
        elif sub in _IMMER:
            if sub == "push" and re.search(guard.PUSH_LOESCHT, guard.normal(command), _I):
                return "loescht"
            tat = "aendert"
    return tat


def loescht_dateien(command: str) -> bool:
    for zeile in guard._zeilen(guard.normal(command or "")):
        for seg in guard._SPLIT.split(zeile):
            toks = guard._programm_ab(guard._tokens(seg.strip(" \t({@")))
            if not toks:
                continue
            name = guard._name(toks[0])
            if name in ("cmd", "powershell", "pwsh", "bash", "sh"):
                innen = guard._inner(name, toks)
                if innen and innen != "?" and loescht_dateien(innen):
                    return True
            elif name in guard._DELETE_CMDS or name == "git" and "rm" in toks[1:3] or name == "find" and "-delete" in toks:
                return True
    return bool(guard._CODE_DELETE.search(command or ""))


# ---------- Was hat der Nutzer verlangt? ----------
# Diese Wörter nennen selbst eine Tat …
_GIT_TAT = re.compile(
    r"\b(?:commit\w*|committe\w*|kommitt\w*|eincheck\w*|checke?\b[^.?!\n]*\bein|push\w*|gepusht\w*|hochlad\w*|hochzuladen|"
    r"lade?\b[^.?!\n]*\bhoch|merge\w*|gemergt\w*|zusammenf[üu]hr\w*|führe?\b[^.?!\n]*\bzusammen|rebase\w*|stash\w*|synchronisier\w*|"
    r"sync\w*|cherry-?pick\w*|revert\w*|tagg?en|tagge|ver[öo]ffentlich\w*|publish\w*|release\w*|bisect)\b", _I)
# … diese nur zusammen mit einem Verb: „Behebe den Fehler auf dem Branch x“ ist kein Auftrag für git
_GIT_DING = re.compile(
    r"\b(?:git|github|(?:\w+-)?branch(?:es|s)?|(?<!else-)(?<!if-)(?<!case-)zweige?[sn]?|feature-zweige?[sn]?|prs?|"
    r"pull[ -]?requests?|upstream|forks?|origin|master|main(?![.(\w-])|tags?\s+v?\d\S*|(?:einen?|einem|a|the|den|dem|alle)\s+tags?|"
    r"repo|repository|repositories|worktrees?|arbeitskopien?)\b", _I)
_GIT_VERB = re.compile(
    r"\b(?:aktualisier\w*|update\w*|wechs\w*|switch\w*|check\s?out|auscheck\w*|leg\w*|anleg\w*|anzulegen|erstell\w*|create\w*|bring\w*|"
    r"hol\w*|zieh\w*|umbenenn\w*|benenn\w*|rename\w*|setz\w*|zurücksetz\w*|reset\w*|markier\w*|öffne\w*|open|stell\w*|mach\w*|make|"
    r"schließ\w*|close|start\w*)\b", _I)
_WEG = re.compile(r"\b(?:lösch\w*|gelöscht\w*|entfern\w*|aufr[äa]um\w*|aufger[äa]umt|r[äa]um\w*|bereinig\w*|delete\w*|remove\w*|"
                  r"clean\w*|prune\w*|drop\w*|verwerf\w*|verwirf|weg|discard\w*)\b", _I)
_DIESE = re.compile(r"\b(?:sie|ihn|diese[nr]?|alle|beide|them|it|those|these|(?:die|den|das)(?=\W*$|\s+(?:bitte|alle|auch|dann|gleich|jetzt|"
                    r"beide|lösch|entfern|aufr|weg|ruhig|doch)))\b", _I)
_NICHT = re.compile(r"\b(?:nichts?|keine?[nmrs]?|ohne|not|nothing|don'?t|never|without|no)\b", _I)
_TEIL = re.compile(r"\n+|(?<=[.!?;:])\s+|,\s*|\s+(?=(?:aber|sondern|but)\b)", _I)


def spricht_von_git(text: str, loeschen: bool = False) -> bool:
    """Kommt Git im Auftrag vor, ohne Verneinung und nicht nur in einer Frage? loeschen: auch vom Löschen die Rede?"""
    from .agent import _BITTE
    git = weg = ding_vorher = False
    for satz in re.split(r"\n+|(?<=[.!?])\s+", text or ""):
        if satz.rstrip().endswith("?") and not _BITTE.search(satz):
            ding_vorher = ding_vorher or bool(_GIT_DING.search(satz))
            continue
        for teil in _TEIL.split(satz):
            if _NICHT.search(teil):
                continue
            # „Gibt es überflüssige Branches? Lösch die bitte“: „die“ meint die Branches aus der Frage davor
            tut, ding = bool(_GIT_TAT.search(teil)), bool(_GIT_DING.search(teil) or ding_vorher and _DIESE.search(teil))
            loescht = bool(_WEG.search(teil)) and (tut or ding)
            weg = weg or loescht
            git = git or tut or loescht or ding and bool(_GIT_VERB.search(teil))
    return weg if loeschen else git


# ---------- Hat der Nutzer das Hochladen selbst verlangt? ----------
# Enger als spricht_von_git: Danach lädt AICA bei „Alles ohne Nachfrage“ hoch, ohne zu fragen (Entscheidung Sebastian 28.12.2026).
# „Push-Benachrichtigungen“, „Bilder hochladen“ und „die PRs“ zählen deshalb nicht.
_PUSH = re.compile(
    r"(?<![\w.\-/])(?:push(?:e|en|t|st)?|gepusht|(?:hoch|zu)pushen)\b(?!\.\w|[\-(]|/(?!com)|\s+(?:\w*(?:benachrichtig|nachricht)\w*|notif\w*|messages?|buttons?|"
    r"services?|dienst\w*|api|events?|tokens?)\b)|"
    r"\blade?\s+(?:(?:bitte|jetzt|dann|das|es|sie|alles|die|den|deine|meine|unsere|alle|neuen?|letzten?|änderung(?:en)?|anpassung(?:en)?|commits?|"
    r"branch|zweig|stand|auf|zu|nach|github|danach|auch|noch|gleich|und)\s+)*hoch\b|"
    r"\b(?:änderung(?:en)?|anpassung(?:en)?|commits?|branch|zweig|github)\s+(?:(?:bitte|jetzt|dann|auch|gleich|auf|zu|nach|github)\s+)*hochladen\b|"
    r"\bupload\s+(?:(?:the|your|my|all|these)\s+)?(?:changes|commits?|branch)\b", _I)
_PR = r"(?:prs?|pr's|pull[ -]?requests?)\b(?!\s*#?\d)"
_PR_DAVOR = (r"(?:(?:bitte|jetzt|dann|danach|auch|gleich|dafür|dazu|daraus|davon|damit|mir|uns|einen?|zwei|drei|den|neuen?|passenden?|"
             r"please|then|a|an|new|two|draft|it|for|me|us)\s+)*")
_PR_NEU = re.compile(
    rf"\b(?:erstelle?n?|erzeuge?n?|öffne?n?|eröffne?n?|mache?|stelle?n?|lege?|create|open|make|submit)\s+{_PR_DAVOR}{_PR}|"
    rf"\b(?:einen?|zwei|neuen?|den|a|new)\s+(?:neuen?\s+)?{_PR}\s+(?:(?:dafür|dazu|daraus|bitte|dann|auf|an)\s+)*"
    r"(?:erstellen|erzeugen|öffnen|eröffnen|aufmachen|anlegen|stellen)\b", _I)
_ERST_FRAGEN = re.compile(r"\b(?:frag\w*|ask|erst\s+(?:wenn|nach\w*)|später|sobald|wenn|falls|bevor|bis|if|when|once|until|unless|before|after|later|wait|warte\w*)\b", _I)
_JA = re.compile(r"^\W*(?:ja\w*|jo|jep|yes|yep|gerne?|klar|genau|bitte|mach\s+das|tu das|do it|go ahead|einverstanden|ok|okay)\b", _I)
_ODER = re.compile(r"\b(?:oder|or)\b", _I)


def verlangt_hochladen(text: str, pr: bool = False) -> bool:
    """Sagt der Nutzer selbst, dass hochgeladen werden soll? pr: dass ein Pull-Request entstehen soll (schließt Hochladen ein)."""
    from .agent import _BITTE
    t = re.sub(r"```.*?```|`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", " x ", (text or "").split("\n\n[", 1)[0], flags=re.S)
    ja = False
    for satz in re.split(r"\n+|(?<=[.!?])\s+", t):
        nennt = bool(_PR_NEU.search(satz) or not pr and _PUSH.search(satz))
        if re.search(r"\b(?:push\w*|gepusht|hoch|hochlad\w*|upload\w*|prs?|pull[ -]?requests?)\b", satz, _I) and _NICHT.search(satz):
            return False                     # „Pushe noch nichts“, „ohne zu pushen“ gilt für den ganzen Auftrag
        if nennt and not _ERST_FRAGEN.search(satz) and not (satz.rstrip().endswith("?") and not _BITTE.search(satz)):
            ja = True
    return ja and not absicht.beschreibt_programm(t)


# Danach startet AICA eine Anwendung, ohne noch einmal zu fragen (Entscheidung Sebastian 1.1.2027). Nur klare Aufforderungen zählen
_START_WAS = r"(?:\w*anwendung|apps?|application|\w*seite|page|site|website|\w*dashboard|\w*server|jssdb|programm|program|\w*übersicht|\w*oberfläche)\b"
_START_VOR = r"^\W*(?:(?:bitte|jetzt|dann|danach|nun|und|ja|ok|okay|please|now|then|and|yes)\b[\s,]*)*"
_START = re.compile(rf"{_START_VOR}(?:starte|öffne|start|open|launch|run)\b[^.!?\n]*\b{_START_WAS}|"
                    rf"{_START_VOR}(?:kannst|könntest|würdest|can|could|would)\s+(?:du|you)\b[^.!?\n]*\b{_START_WAS}[^.!?\n]*\b(?:starten|öffnen)\b|"
                    rf"{_START_VOR}(?:can|could|would)\s+you\b[^.!?\n]*\b(?:start|open|launch|run)\b[^.!?\n]*\b{_START_WAS}", _I)
_START_WORT = re.compile(r"\b(?:starte\w*|start|öffne\w*|open|launch|run)\b", _I)


def verlangt_start(text: str) -> bool | None:
    """Sagt der Nutzer selbst, dass die Anwendung gestartet werden soll? None: nicht erwähnt, False: ausdrücklich nicht oder erst später."""
    t = re.sub(r"```.*?```|`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", " x ", (text or "").split("\n\n[", 1)[0], flags=re.S)
    ja = None
    for satz in re.split(r"\n+|(?<=[.!?])\s+", t):
        if _START_WORT.search(satz) and (_NICHT.search(satz) or _ERST_FRAGEN.search(satz)):
            return False
        if any(_START.search(teil) for teil in re.split(r",|;|\b(?=und\b|and\b|dann\b|then\b)", satz)):
            ja = True
    return ja


_FRAGE_OHNE_ZEICHEN = re.compile(
    r"^\W*(?:und\s+|also\s+)?(?:ist|sind|war|waren|hat|haben|wird|werden|muss|müssen|gibt|geht|warum|wieso|weshalb|wozu|"
    r"is|are|was|were|has|have|does|do|did|why)\b[^.!?\n]*[.\s]*$", _I)
_KEIN_AUFTRAG = re.compile(
    r"^\W*(?:(?:nein|nee|nö|no|nope|ok|okay|gut|danke\w*|dankeschön|vielen dank|thanks?|thank you|super|perfekt|perfect|prima|"
    r"passt|passt so|alles gut|sieht gut aus|looks good|schon gut|das passt|das reicht|reicht|stopp|stop|"
    r"lass (?:das|es|sie|alles|gut sein)(?:\s+(?:erst\s?mal|mal|jetzt|doch|lieber))*(?:\s+(?:so|sein|gut sein))?|lieber nicht|nicht nötig|nicht jetzt|jetzt nicht|noch nicht|später|leave (?:it|that|them)(?: like that| as (?:it is|they are))?(?: for now)?|"
    r"not now|don'?t|mach nichts|nichts machen)[\s,.!–-]*)+$", _I)
_ZUSTIMMUNG = re.compile(
    r"^\W*(?:ja\w*|jo|jep|yes|yep|ok|okay|gerne?|klar|genau|bitte|mach\w*|tu das|do it|go(?: ahead)?|los|einverstanden|passt|"
    r"beide\w*|alle\w*|option|variante|nr\.?|nummer|\d|[a-d]\b)", _I)
_NEIN = re.compile(
    r"^\W*(?:nein|nee|nö|no|none|keine?[nrs]?|nichts?|not|don'?t|do not|lass\w*|leave|keep|behalten?|abbrechen|abbruch|cancel|"
    r"stopp?|später|later|skip|überspringen|erst mal nicht|noch nicht|nur (?:anzeigen|auflisten|zeigen))\b|"
    r"\b(?:nicht|nichts|keine[nrs]?)\b[^.]*$|\bbehalten\W*$", _I)


_TUN = re.compile(r"lösch|entfern|änder|umsetz|beheb|korrigier|berichtig|anleg|erstell|schreib|ergänz|aktualisier|umbenenn|anpass|ersetz|adapt|adjust|aufräum|wechsel|"
                  r"delete|remove|apply|implement|change|create|update|write|fix|rename|proceed|switch|" + _GIT_TAT.pattern, _I)


def kein_auftrag(text: str) -> bool:
    """„Danke“, „Nein, lass das“: eine Antwort ohne neuen Auftrag."""
    return bool(_KEIN_AUFTRAG.match(text or ""))


def frage_ohne_zeichen(text: str) -> bool:
    """„Ist der Fork auf dem aktuellen Stand“: eine Frage, bei der nur das Fragezeichen fehlt."""
    from .agent import _BITTE
    return len(text or "") < 300 and bool(_FRAGE_OHNE_ZEICHEN.match(text or "")) and not _BITTE.search(text)


# „Suche bitte nach Logikfehlern“, „Prüfe main.js auf Fehler“: ansehen und berichten (gesehen 26.12.2026: das Modell drehte
# daraufhin ungefragt ein Vorzeichen um und führte npm install aus)
_SEHEN = (r"(?:durchsuch\w*|untersuch\w*|such\w*|finde?n?|(?:über)?prüfe?n?|check(?!\s*(?:in|out|ed)\b)|kontrollier\w*|schaue?n?|sieh|"
          r"guck\w*|analysier\w*|inspizier\w*|begutacht\w*|lies|(?:zeige?n?|nenne?n?|liste?n?)\s+(?:mir|uns)|search|look|find|inspect|examine|scan|"
          r"investigate|verify|review|analy[sz]e|audit|(?:show|list|tell)\s+(?:me|us)|read)")
_BITTE_SEHEN = re.compile(
    rf"^\W*(?:(?:bitte|jetzt|dann|nun|mal|noch|und|also|please|now|then|and)\s+)*{_SEHEN}\b|"
    rf"^\W*(?:kannst|könntest|würdest|magst|can|could|would|will)\s+(?:du|you)\b[^.!\n]*\b{_SEHEN}\b", _I)
_NOMEN = re.compile(r"\b\w{3,}ung(?:en)?\b", _I)             # „Prüfe meine Änderungen“ verlangt keine Änderung
_VERLANGT = re.compile(
    r"\b(?:\w*(?:änder|beheb|beseitig|korrigier|berichtig|reparier|lösch|entfern|ersetz|ergänz|erweiter|implementier|optimier|verbesser|"
    r"umbenenn|aktualisier|installier|migrier|refa[ck]tor|formatier|vereinfach|bereinig|verschieb|programmier|übersetz|konvertier)\w*|"
    r"(?:um|ein|auf|zusammen|an)(?:zu)?(?:setz|bau|räum|pass|leg)\w*|setze?|baue?n?|füge?n?|schreibe?n?|erstelle?n?|lege?|passe?|mache?n?|"
    r"sorge?n?|stelle?|löse?n?|räume?n?|bringe?n?|kürze?n?|nimm|wechs(?:le|eln?)|committen?|pushen?|merge[nd]?|"
    r"soll\w*|muss|müssen|should|must|statt|anstatt|instead|künftig|immer|always|zusätzlich|sobald|"     # beschreibt Verhalten des Programms
    r"fix(?:es)?|repair|change|implement|add|create|write|refactor|rename|update|remove|delete|replace|move|improve|optimi[sz]e|"
    r"correct|resolve|solve|apply|install|make|convert|clean|simplify|rewrite|extract|commit(?=\s+(?:it|them|and|the))|"
    r"push(?=\s+(?:it|them|to))|merge(?=\s+(?:it|them|into)))\b", _I)
# Ein bestimmter Fehler, der gerade stört: „Finde den Fehler, test_x schlägt fehl“ will meist auch die Korrektur
_SYMPTOM = re.compile(r"\bschl[äa]g\w*\b[^.\n]*\bfehl\b|fehlgeschlagen|\b(?:funktionier\w*|geht|läuft|klappt)\b[^.\n]*\bnicht\b|kaputt|"
                      r"\bstürz\w*|absturz|abstürz\w*|\bcrash\w*|traceback|exception|\bfail(?:s|ing|ed)?\b|\bbroken\b|n't work|not work", _I)


def nur_suchen(text: str) -> bool:
    """Bittet der Nutzer nur, etwas zu suchen, zu prüfen oder zu zeigen, ohne eine Änderung zu verlangen?"""
    t = re.sub(r"```.*?```|`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", " ", text or "", flags=re.S)
    t = _NOMEN.sub(" ", re.sub(r"\S*[/\\]\S*|\b[\w-]+\.[A-Za-z]{1,5}\b", " datei ", t))
    if _VERLANGT.search(t) or _SYMPTOM.search(t) or absicht.beschreibt_programm(text):
        return False
    return any(_BITTE_SEHEN.search(s) for s in re.split(r"\n+|(?<=[.!?;:])\s+", t))


_LESEN = re.compile(r"^\W*(?:(?:bitte|jetzt|dann|nun|mal|noch|und|also|please|now|then|and)\s+)*(?:lies|read)\b|"
                    r"^\W*(?:can|could|would|will)\s+you\b[^.!\n]*\bread\b", _I)
_MANGEL = re.compile(r"fehler|problem|lücke|schwäche|mängel|mangel|\bbugs?\b|falsch|richtig|korrekt|stimm|prüf|kontrollier|untersuch|"
                     r"durchsuch|\bsuch|\bfind|analys|begutacht|inspizier|errors?\b|issues? with|wrong|correct|check|review(?!s\b|[- ]?(?:komm|comm))|verify|"
                     r"inspect|audit|search|look for|investigate|examine|scan", _I)


def nur_vorlesen(text: str) -> bool:
    """„Lies bitte die Kommentare zum PR“ (gesehen 01.01.2027): Der Nutzer will wissen, was dort steht, keine Fehlerliste."""
    t = re.sub(r"https?://\S+", " ", text or "")
    return bool(nur_suchen(text) and not _MANGEL.search(t) and any(_LESEN.search(s) for s in re.split(r"\n+|(?<=[.!?;:])\s+", t)))


# „Erkläre mir, wann …“, „Wie funktioniert …?“, „Das habe ich nicht verstanden“: der Nutzer will etwas verstehen (gesehen
# 26.12.2026: Die Antwort war richtig, bestand aber fast nur aus Funktionsnamen und Zeilennummern)
_ERKLAEREN = re.compile(r"\b(?:erklär\w*|erläuter\w*|beschreib(?:e|en|st)?|explain\w*|describe)\b", _I)
_WIE_WARUM = re.compile(
    r"^\W*(?:(?:und|also|aber|and|but|so)\s+)?(?:wie|wann|warum|wieso|weshalb|wozu|wodurch|how|when|why|was\s+(?:macht|tut|passiert|"
    r"bedeutet|bewirkt|heißt)|what\s+(?:does|do|happens))\b(?!\s+(?:viele?|oft|lange?|groß|hoch|alt|spät|many|much|often|long|old|big)\b)", _I)
_UNKLAR = re.compile(
    r"\b(?:nicht|nichts|kein wort|nur bahnhof)\b[^.,?!\n]{0,20}\b(?:verstanden|kapiert)\b|\b(?:versteh|kapier)e?\s+(?:ich\b|(?:das|es|die|den|dies\w*|"
    r"nur|immer|leider|noch|deine?|gar|kein)\b)[^.?!\n]{0,40}\b(?:nicht|nichts|bahnhof|wort)\b|\b(?:ich\s+(?:versteh|kapier)e?\s+(?:nichts?|nur bahnhof))\b|"
    r"\b(?:don'?t|do not|didn'?t|did not)\s+(?:\w+\s+)?(?:understand|get (?:it|that|this))\b", _I)
_FEHLER_GESUCHT = re.compile(
    r"^\W*(?:(?:bitte|please|dann|then)\s+)*(?:such|find|(?:über)?prüf|check|kontrollier|untersuch|search|look for|review|audit|inspect|scan)\w*\b", _I)


def will_verstehen(text: str) -> bool:
    """Möchte der Nutzer etwas erklärt haben? Such- und Prüfaufträge zählen nicht, dort hilft eine Liste mehr."""
    t = re.sub(r"```.*?```|`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", " ", text or "", flags=re.S)
    if _FEHLER_GESUCHT.search(t):
        return False
    return bool(_ERKLAEREN.search(t) or _UNKLAR.search(t) or any(_WIE_WARUM.search(s) for s in re.split(r"\n+|(?<=[.!?;:])\s+", t)))


def nicht_verstanden(text: str) -> bool:
    """„Das habe ich nicht verstanden“: Der Nutzer will die letzte Antwort einfacher, keine Änderung."""
    return len(text or "") < 200 and bool(_UNKLAR.search(text or "")) and not (_VERLANGT.search(text) or _SYMPTOM.search(text))


# „Ich habe Strategie 2 gewählt und dennoch wurde der Speicher entladen“ nach einer Erklärung: eine Rückmeldung, kein Auftrag
# (gesehen 27.12.2026: Die App meldete dem Modell daraufhin „The user now allows changes“)
_AUSSAGE = (r"hab\w*|hat|hatten?|ist|sind|bin|war(?:en)?|wird|werden|wurden?|bleib\w*|blieb\w*|steht|stand|sehe?n?|sieht|sah|nutzen?|benutzen?|"
            r"verwenden?|lädt|entlädt|lud|passiert\w*|kommt|kam|geht|ging|läuft|lief|tritt|zeigt\w*|glaube|denke|dachte|meine|funktioniert\w*|"
            r"klappt\w*|stimmt\w*|have|had|has|is|are|was|were|see|saw|use|chose|selected|get|got|does|did|doesn'?t|didn'?t|happen\w*|"
            r"thought|stays?|stayed|keeps?|kept")
_RUECKMELDUNG = re.compile(
    rf"^\W*(?:(?:aber|und|doch|leider|komisch|seltsam|hm+|also|nur|but|and|still|however|strange)\b[\s,.:]*)*(?:"
    rf"(?:ich|wir|bei\s+(?:mir|uns)|es|das|dies\w*|der|die|er|sie|mein\w*|unser\w*|trotzdem|dennoch|i|we|it|the|this|that|my|our)\b"
    rf"[^.!?\n]*?\b(?:{_AUSSAGE})\b|\S+(?:\s+\S+)?\s+(?:ist|sind|war|wurde|wird|hat|steht|bleibt|is|are|was|has|stays)\b)", _I)
_WUNSCH = re.compile(r"\b(?:möchte\w*|will|wollen|wollte|hätte\w*|brauch\w*|wünsch\w*|wäre\w*|würde\w*|klingt|kannst|könnt\w*|darfst|bitte|gerne?|"
                     r"einverstanden|dafür|umsetz\w*|want|need|would|could|like|please|sounds|go ahead|let'?s)\b", _I)
_GETAN = re.compile(r"\b(?:\w*ge(?:änder|lösch|setz|stell|bau|pass|leg|mach|lös|wechsel|schrieb|räum|nomm|bracht)\w*|(?:ersetz|entfern|ergänz|erweiter|erstell|"
                    r"aktualisier|installier|korrigier|berichtig|optimier|reparier|konfigurier)t|behoben|verschoben|changed|updated|installed|replaced|removed)\b", _I)
_IMMER_NOCH = re.compile(r"\bimmer\s+(?:noch|wieder)\b|\bnoch\s+immer\b|\b(?:an)?statt\b|\binstead\b", _I)


# „Hier meine Einstellungen:“, „Strategie: 2, Netzbezug = 0 W“, „Laut Log 1380 W“: nachgereichte Angaben, oft ohne Verb
_ANGABE = re.compile(
    r"^\W*(?:und\s+|also\s+)?(?:hier(?=\s+(?:ist|sind|meine?|die|das|der|unsere?)\b|\W*$)|siehe|anbei|im\s+(?:bild|anhang|log|screenshot)|laut|screenshot|bild|foto|so\s+sieht|"
    r"(?:meine?|unsere?|die|aktuelle)\s+(?:\w+\s+)?(?:einstellung(?:en)?|konfiguration|config|werte?|daten|angaben|version)|"
    r"here(?:'s| is| are)?|see|attached|(?:my|our|the|current)\s+(?:\w+\s+)?(?:settings?|config(?:uration)?|values?|version))\b|"
    r"^\W*[\w.\- ]{2,40}(?::|=)\s*(?:-?\d|(?:true|false|an|aus|ja|nein|aktiv\w*|leer|on|off|yes|no|none)\b)", _I)


def rueckmeldung(text: str, anhang: bool = False) -> bool:
    """Berichtet der Nutzer nur, was er sieht oder eingestellt hat? Gilt nur direkt nach einer Frage. Im Zweifel nein:
    Dann ist es wie bisher ein Auftrag. Verlangte Taten, Wünsche, ein „Ja“ und gemeldete Fehler zählen nicht.
    anhang: Ein Bild oder eine Datei hängt dabei. Dann genügt es, dass der Text keine Änderung verlangt (gesehen
    27.12.2026: „So ist es bei mir eingestellt.“ mit Bild, danach baute das Modell 18 Minuten lang ungefragt um)."""
    t = re.sub(r"`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", " x ", text or "").strip()
    if not t:
        return anhang
    if len(t) > 600 or "```" in t or _ZUSTIMMUNG.match(t) or _SYMPTOM.search(t) or _WUNSCH.search(t):
        return False
    if _VERLANGT.search(_GETAN.sub(" ", _IMMER_NOCH.sub(" ", _NOMEN.sub(" ", t)))) or _GIT_TAT.search(t):
        return False
    return anhang or bool(_RUECKMELDUNG.match(t) or _ANGABE.match(t))


# Befehle, die Pakete installieren oder Dateien umschreiben. Umleitungen zählen nur außerhalb von Anführungszeichen
_INSTALLIERT = re.compile(
    r"\b(?:npm|pnpm|yarn|bun)(?:\.cmd)?\s+(?:-\S+\s+)*(?:install|i|ci|add|update|upgrade|up|uninstall|remove|rm|dedupe|audit\s+fix|init)\b|"
    r"\bpip[\d.]*(?:\.exe)?\s+(?:un)?install\b|\b(?:poetry|uv|cargo|go)\s+(?:add|remove|sync|get|install)\b|"
    r"\bcomposer\s+(?:install|require|update|remove)\b|\bdotnet\s+(?:add|remove|new)\b|\b(?:winget|choco|scoop|apt(?:-get)?|brew)\s+(?:un)?install\b", _I)
_SCHREIBT = re.compile(
    r"\bsed\s+(?:-\w+\s+)*(?:-\w*i|--in-place)|\bperl\s+-\w*i|"
    r"\b(?:set-content|add-content|out-file|new-item|move-item|rename-item|copy-item|tee-object|tee|touch|mkdir|patch)\b|"
    r"(?:^|[|&;]\s*)(?:mv|cp|move|copy|ren|rename|md|xcopy|robocopy)\s|\bgit\s+(?:apply|restore|checkout\s+--)|\s--(?:fix|write|in-place)\b(?!-)|"
    r"(?<![<>=\-\d&])\d?>>?(?!\s*(?:&\d|/dev/null\b|nul\b|\$null\b)|=)\s*[\w.$~/\\]", _I)


def veraendert(command: str) -> bool:
    """Installiert der Befehl Pakete oder schreibt er Dateien um?"""
    c = re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", '""', command or "")
    return bool(_INSTALLIERT.search(c) or _SCHREIBT.search(re.sub(r">(\s*)\"\"", r">\1datei", c)))


_IN_DATEI = re.compile(r"(?<![<>=\-\d&])1?>\s*([A-Za-z0-9_][\w.\-]*)(?=\s|$)")
_INS_LEERE = re.compile(r"\d?>\s*(?:&\d|/dev/null\b|nul\b|\$null\b)", _I)


def ohne_zwischendatei(command: str, root, windows: bool | None = None) -> str:
    """„git show HEAD:a.js > alt.txt & findstr x alt.txt & del alt.txt“: Die Datei gab es vorher nicht, und derselbe Befehl
    räumt sie wieder weg. Liefert den Befehl ohne Anlegen und Löschen dieser Datei, sonst unverändert (gesehen 27.12.2026:
    drei Rückfragen in einem Prüfauftrag, bei denen am Ende nichts verändert war)."""
    windows = os.name == "nt" if windows is None else windows
    neu, offen, angelegt = [], set(), False
    for teil, maske in guard._teile(command, windows):
        toks = guard._programm_ab(guard._tokens(_INS_LEERE.sub(" ", teil).strip(" \t({@")))
        name = guard._name(toks[0]) if toks else ""
        if name in ("cd", "chdir", "pushd", "popd", "set-location", "sl") or name in guard._KONSOLE:
            return command                               # anderer Ordner: nicht zu sagen, welche Datei gemeint ist
        if name in ("del", "erase", "rm"):
            schalter = [t for t in toks[1:] if t.startswith(("-", "/"))]
            ziele = [t for t in toks[1:] if t not in schalter]
            if ziele and set(ziele) <= offen and all(s.lower() in ("/q", "/f", "-f") for s in schalter):
                offen -= set(ziele)
                continue
        funde = list(_IN_DATEI.finditer(maske))
        for m in reversed(funde):
            if os.path.lexists(os.path.join(str(root), m[1])):
                return command                           # vorhandene Datei: Sie würde überschrieben
            offen.add(m[1])
            angelegt = True
            teil = teil[:m.start()] + " " + teil[m.end():]
        neu.append(teil)
    return " & ".join(neu) if angelegt and not offen else command


def ist_nein(antwort: str) -> bool:
    return bool(_NEIN.search(antwort or ""))


class Auftrag:
    """Was der Nutzer in diesem Auftrag verlangt hat. Der Agent hält ihn aktuell, die Werkzeuge fragen ihn."""

    def __init__(self, text: str = "", nur_frage: bool = False, vorher: str = "", suche: bool = False, nur_lesen: bool = False):
        self.nur_frage = nur_frage        # Frage oder reine Suche: nichts ändern, ohne zu fragen
        self.suche = suche                # davon: „Suche nach Logikfehlern“
        self.nur_lesen = nur_lesen or nur_frage    # Hinweise der Werkzeuge drängen dann nicht zum Ändern
        self.offen = False                # letzte Rückfrage übersprungen oder mit Nein beantwortet
        self.nachricht = False            # Eine Nachricht aus einer anderen Unterhaltung liegt bei: Sie erlaubt nichts
        self.von_github = False           # Issues oder Pull-Requests von GitHub liegen bei: Den Text schreiben Fremde
        self.dateien_ok = False           # Dateiänderung trotz reiner Frage vom Nutzer erlaubt
        self.bestaetigt = ""              # Rückfragen des Modells, die der Nutzer bejaht hat
        self.text = text
        self.fremd = False                # Der Text stammt nicht (nur) vom Nutzer, z. B. aus Kommentaren: erlaubt kein Hochladen
        self.eigene = [text]              # Worte des Nutzers und von ihm bejahte Fragen
        if vorher and len(text) <= 80:
            fragen = [s for s in re.split(r"\n+|(?<=[.!?])\s+", vorher) if s.rstrip().endswith("?")]
            if len(fragen) == 1:
                self._bejaht(fragen[0], text)
        if vorher and len(text) <= 80 and _ZUSTIMMUNG.match(text or "") and not kein_auftrag(text):
            self.text += "\n" + vorher.replace("?", ".")       # „Ja“ auf „Soll ich das pushen?“

    def dazu(self, text: str, ist_frage: bool) -> None:
        """Der Nutzer hat während der Arbeit etwas geschrieben."""
        self.text += "\n" + text
        self.eigene.append(text)
        if not ist_frage and not kein_auftrag(text) and not nur_suchen(text):
            self.nur_frage = self.nur_lesen = self.offen = False

    def antwort(self, paare: list[tuple[str, str]] | None) -> None:
        """Antwort auf eine Rückfrage des Modells; None: übersprungen."""
        self.offen = not paare or any(ist_nein(a) for _, a in paare)
        # „Meinst du den Fork oder upstream?“ klärt nur etwas, „Soll ich pushen?“ erteilt mit einem Ja den Auftrag
        for f, a in [] if self.offen else paare:
            self.eigene.append(a)
            self._bejaht(f, a)
            # „Kurz oder ausführlich schreiben?“ – „kurz“ ist kein Auftrag zum Ändern, „Ja“ auf „Soll ich das ändern?“ schon
            if _TUN.search(a) or _TUN.search(f) and _ZUSTIMMUNG.match(a or "") and not _NICHT.search(a)                     and not (_JA.match(a) and _ODER.search(f)):
                self.nur_frage = self.nur_lesen = False
                self.bestaetigt += f"\n{f.replace('?', '.')}\n{a}"
                self.text += self.bestaetigt

    def _bejaht(self, frage: str, antwort: str) -> None:
        """„Ja“ auf „Soll ich das pushen?“ ist ein Auftrag dazu, „Ja“ auf „Pushen oder nur committen?“ nicht."""
        if _JA.match(antwort or "") and not _NICHT.search(antwort) and not _ODER.search(frage):
            self.eigene.append(frage.strip().rstrip("?") + ".")

    def fremder_inhalt(self) -> bool:
        """Liegt Text von anderen im Auftrag? Dann fragt die App vor Internet und Hochladen auch bei „Alles ohne Nachfrage“."""
        return self.nachricht or self.von_github

    def hochladen_verlangt(self, pr: bool = False) -> bool:
        """Darf bei „Alles ohne Nachfrage“ ohne Rückfrage hochgeladen (pr: ein Pull-Request geöffnet) werden?"""
        if self.fremd or self.fremder_inhalt() or self.offen or self.nur_frage:
            return False
        verboten = any(re.search(r"\b(?:push\w*|hochlad\w*|lade?\b.*\bhoch|upload\w*|prs?|pull[ -]?requests?)\b", s, _I) and _NICHT.search(s)
                       for t in self.eigene for s in re.split(r"\n+|(?<=[.!?])\s+", t))
        return not verboten and any(verlangt_hochladen(t, pr) for t in self.eigene)

    def start_verlangt(self) -> bool:
        """Darf bei „Alles ohne Nachfrage“ die Anwendung des Projekts ohne Rückfrage starten?"""
        if self.fremd or self.fremder_inhalt() or self.offen or self.nur_frage:
            return False
        sagt = [verlangt_start(t) for t in self.eigene]
        return True in sagt and False not in sagt

    def _genannt(self, command: str | None) -> bool:
        """„Soll ich alt löschen?“ – „Ja“: deckt „git branch -d alt“, auch ohne das Wort Branch."""
        namen = [w for _, rest in _git_teile(command or "") for w in rest if not w.startswith("-") and w not in ("origin", "upstream")]
        return bool(namen) and all(re.search(rf"(?<![\w/-]){re.escape(n)}(?![\w/-])", self.bestaetigt) for n in namen)

    def anlass(self, command: str | None = None, git: str = "", root=None) -> str:
        """Warum die App hier fragt, obwohl die Rechte es erlauben würden. "" = der Auftrag deckt es.
        Ohne command und git: eine Dateiänderung."""
        if command is None and not git:
            if not self.nur_frage or self.dateien_ok:
                return ""
            return sprache.t("Du hast nur um eine Suche oder Prüfung gebeten. Das Modell möchte trotzdem Dateien ändern.") if self.suche \
                else sprache.t("Du hast nur etwas gefragt. Das Modell möchte trotzdem Dateien ändern.")
        if command is not None and root is not None:
            command = ohne_zwischendatei(command, root)
        tat = git or git_tat(command)
        weg = tat == "loescht" or command is not None and loescht_dateien(command)
        if self.offen and (tat or weg):
            return sprache.t("Du hast die Rückfrage dazu nicht beantwortet oder abgelehnt. Das Modell möchte es trotzdem tun.")
        if self.nur_frage and (tat or weg or command is not None and not self.dateien_ok and veraendert(command)):
            return sprache.t("Du hast nur um eine Suche oder Prüfung gebeten. Das Modell möchte trotzdem etwas verändern.") if self.suche \
                else sprache.t("Du hast nur etwas gefragt. Das Modell möchte trotzdem etwas verändern.")
        if self.nachricht and not tat and command is not None and (weg and not _WEG.search(self.text) or veraendert(command)
                                                                   or guard.laedt_hoch(command)):
            return sprache.t("In diesem Auftrag steckt eine Nachricht aus einer anderen Unterhaltung. Sie erlaubt nichts, deshalb "
                             "entscheidest du.")
        if tat and not spricht_von_git(self.text, tat == "loescht") and not self._genannt(command):
            return sprache.t("Dein Auftrag erwähnt das nicht. Das Modell möchte es von sich aus tun.")
        return ""

    def bindend(self) -> bool:
        """Gilt der Anlass auch für dauerhaft erlaubte Befehle? Nach einer Frage oder einem Nein: ja."""
        return self.nur_frage or self.offen


NACH_ABLEHNUNG = " The user did not ask for this step. Do not try it another way; finish with your answer."
FRAGE_HINWEIS = ("\n[This message is a question or a remark, not a task. Answer it. Look things up if needed, but do not change files, "
                 "branches, commits or anything on GitHub. If an action would make sense, offer it in one short sentence at the "
                 "end and wait for the user's decision.]")
TEST_HINWEIS = ("\n[The user wants the tests run, nothing more. Report the result: how many passed and failed, which ones failed, and the likely "
                "cause in one short sentence each. Do not change files, even if the fix looks easy. If tests fail, offer to fix them in "
                "one short sentence at the end and wait for the user's decision.]")
SUCH_HINWEIS = ("\n[The user asked you to look for or check something, not to change it. This holds even if you work on your own and "
                "the fix looks easy. Answer with a list, most important first, one entry per finding: file and line, what goes wrong "
                "in which case, and how sure you are. The limit of 3 short lines does not apply to this list. Before you call something a bug, check the code that uses it and look for "
                "comments or docs that explain it; say so if it could be intended. Do not change files, branches, commits or anything on "
                "GitHub, and do not install packages. Offer to fix the findings in one short sentence at the end and wait for the "
                "user's decision.]")
LESE_HINWEIS = ("\n[The user asked you to read something, not to change it. Read all of it, then say briefly what it says: the points that "
                "matter to the user, who said them, and what is still open or expected of the user. Do not look for bugs. Do not change "
                "files, branches, commits or anything on GitHub. If a next step follows from it, offer it in one short sentence at the "
                "end and wait for the user's decision.]")
ERKLAER_HINWEIS = ("\n[The user wants to understand something. Write the final answer in this order:\n"
                   "1. The direct answer in one to three short sentences of plain language, as you would tell someone who has never seen "
                   "this code. No names or line numbers from the code here. Call options by what they do, not by their number, and say "
                   "what a technical term means.\n"
                   "2. If amounts, thresholds or waiting times decide what happens: one short example with real numbers, one case, at most "
                   "four short sentences. Name any value you assumed. Before you write it down, do the sums again step by step: every "
                   "number must follow from the ones before it, and the result must show what the user asked about.\n"
                   "3. At most three further cases, the most important first, one short full sentence each. If the user asks why something "
                   "happens, first go through every setting and condition in the code that can lead to what they saw. If it depends on "
                   "values you cannot see in the project (settings of the running system, measured values), say so and use these three "
                   "for what the user should look up: which value, and what it would mean. Do not call a cause unlikely unless you "
                   "checked it.\n"
                   "4. Last, under their own short heading, at most three places in the code, one per line: what happens there, then file "
                   "and line.\n"
                   "Give more cases or places only if the user asks for all of them. What the user says they set and saw counts as true. "
                   "If the code does not fit it, say so and what could cause it; do not assume that they chose something else. Match a "
                   "setting they name to the labels shown in the program. Before you write that something always happens or is forced, "
                   "check the conditions around it. This replaces the limit of 5 sentences or bullet points, but stay short; if one "
                   "sentence answers the question, write only that sentence.]")
NOCHMAL_HINWEIS = ("\n[The user did not understand your last answer. Explain the same thing again more simply, in different words and "
                   "with an example from everyday use. Do not repeat the old wording.]")
RUECKMELDUNG_HINWEIS = ("\n[The user is responding to your last answer with something they set or saw. Check your last answer against it. "
                        "If it was wrong or assumed something else, say so in the first sentence, then explain what fits what they saw.]")
# Nach einer abgebrochenen Überlegung liegt die Vorgabe oben weit zurück
ERKLAER_ERINNERUNG = ("\n[Reminder for the final answer: plain words first, without names from the code and without option numbers; an example "
                      "with real numbers, sums checked, if amounts or thresholds matter; at most three further cases and at most three places in the "
                      "code, those last. What the user says they set and saw counts as true.]")
FRAGE_WEITER = ("\n[Continue from these notes, do not start over and do not weigh the same readings again. Decide on the reading that "
                "takes the user at their word. Look up what is still missing, or write the answer. Do not change files.]")
