"""Will der Nutzer eine Auskunft oder eine Änderung?

Gesehen 27.12.2026: „Der Bericht zeigt falsche Summen, bitte korrigieren.“ galt wegen des Wortes „Bericht“ als Bitte um einen
Bericht, und das Modell durfte nichts ändern. „Kannst du mir sagen, wo die Steuer berechnet wird?“ galt als Auftrag.

Hier wird Satz für Satz gelesen: Eine Auskunft ist es nur, wenn mindestens ein Satz fragt und keiner eine Tat verlangt.
Im Zweifel bleibt es ein Auftrag. Irrt sich die App in die andere Richtung, lehnt sie Änderungen nicht mehr ab, sondern fragt."""
from __future__ import annotations

import re

_I = re.IGNORECASE
_ZITAT = re.compile(r"```.*?```|`[^`\n]*`|„[^“\n]*“|\"[^\"\n]*\"", re.S)
_SATZ = re.compile(r"\n+|(?<=[.!?;:])\s+")
_VOR = r"^\W*(?:(?:bitte|und|aber|also|ok|okay|gut|dann|jetzt|nun|mal|erst(?:\s*mal)?|noch|hm+|please|and|but|so|now|then|first)\b[\s,]*)*"

# ---------- Fragen und Bitten um Auskunft ----------
_W = (r"(?:was|wer|wen|wem|wessen|wo|woher|wohin|wie|wieso|warum|weshalb|wann|wozu|wodurch|womit|wofür|woran|welche[rsnm]?|"
      r"what|who|whose|where|how|why|when|which)")
_W_FRAGE = re.compile(_VOR + r"(?:(?:in|an|auf|bei|mit|von|zu|aus|für|seit|bis|ab|unter|über|nach|for|in|at|from|with|by)\s+)?" + _W + r"\b", _I)
_SAGEN = (r"(?:sag\w*|erklär\w*|erläuter\w*|verrat\w*|beschreib\w*|schilder\w*|nenn\w*|zeig\w*|auflist\w*|zusammenfass\w*|vergleich\w*|bewert\w*|"
          r"einschätz\w*|beurteil\w*|nachsehen|nachschauen|schauen|gucken|sehen|herausfinden|rausfinden|prüfen|überprüfen|helfen,?\s+zu\s+verstehen|"
          r"tell|explain|describe|show|list|summari[sz]e|compare|check|see|find\s+out|look)")
_KANNST = re.compile(_VOR + r"(?:kannst|könntest|würdest|magst|können|könnten|würden|can|could|would|will)\s+(?:du|sie|you)\b[^.!?\n]*?\b" + _SAGEN + r"\b", _I)
_SAG_MIR = re.compile(
    _VOR + r"(?:sag\w*|erklär\w*|erläuter\w*|beschreib\w*|nenne?|vergleiche?|bewerte?|beurteile?|rate?\s+(?:mir|uns)|tell|explain|describe|summari[sz]e|"
    r"compare|suggest|recommend|empfiehl|(?:zeige?|gib|liste?|give|show|list)\s+(?:(?:mir|uns|me|us)\b)|"
    r"fasse?\b[^.!?\n]*\bzusammen|denke?\b[^.!?\n]*\bnach\b|lass\s+uns\s+(?:mal\s+)?(?:überlegen|besprechen|reden|darüber)|"
    r"let'?s\s+(?:think|discuss|talk)|(?:mache?|erstelle?|schreibe?|make|write|create)\s+(?:(?:mir|uns|mal|bitte|erst|me|us)\s+)*(?:einen?|a|the)\s+"
    r"(?:\w+\s+)?(?:vorschl\w+|plan\b|konzept\b|überblick\b|proposal\b))", _I)
_WISSEN = re.compile(
    _VOR + r"(?:(?:ich|wir)\s+(?:möchte\w*|will|wollen|würde\w*|muss|müssen)\b[^.!?\n]*\b(?:verstehen|wissen|erfahren|begreifen)\b|mich\s+(?:interessiert|wundert)|"
    r"(?:ich|wir)\s+(?:frage?n?\s+(?:mich|uns)|verstehe?n?\s+(?:\w+\s+)?nicht|weiß\s+nicht|bin\s+(?:mir\s+)?(?:nicht\s+sicher|unsicher))|"
    r"i(?:'m|\s+am)?\s+(?:wonder\w*|not\s+sure|don'?t\s+(?:understand|know)|(?:want|would\s+like|need)\s+to\s+(?:understand|know)|curious))", _I)
_GRUSS = re.compile(
    r"^\W*(?:(?:hallo|hi|hey|moin|servus|guten?\s+(?:morgen|tag|abend)|hello|good\s+(?:morning|evening|afternoon)|danke\w*|vielen\s+dank|thanks?|thank\s+you|"
    r"super|toll|klasse|prima|perfekt|genial|sehr\s+gut|gut\s+gemacht|great|nice|awesome|perfect|well\s+done|good\s+job|verstehe|verstanden|aha|ach\s+so|"
    r"alles\s+klar|interessant|i\s+see|got\s+it|understood|interesting|test|testing)\b[\s,.!]*)+"
    r"(?:(?:zusammen|aica|there|dir|again|(?:das|es|jetzt|nun|that|it)\s[^.!?\n]*\b(?:funktioniert|geklappt|klappt|geht|läuft|works|worked)\b(?:\s+(?:jetzt|nun|wieder|now))?)\W*)?$", _I)

# ---------- Verlangt der Satz eine Tat? ----------
_TAT_STAMM = (r"änder|beheb|behoben|beseitig|korrigier|berichtig|reparier|lösch|entfern|ersetz|ergänz|erweiter|implementier|optimier|verbesser|umbenenn|aktualisier|installier|"
              r"migrier|refa[ck]tor|formatier|vereinfach|bereinig|verschieb|programmier|übersetz|konvertier|umbau|einbau|umsetz|einfüg|hinzufüg|anleg|anpass|"
              r"aufräum|aufteil|umstell|entwickl|entwickel|generier")
_TAT_EN = (r"fix|repair|change|implement|add|create|write|refactor|rename|update|remove|delete|replace|move|improve|optimi[sz]e|correct|resolve|solve|apply|"
           r"install|make|convert|clean|simplify|rewrite|extract|commit|push|merge|build|extend|increase|decrease|hide|use|set|put|disable|enable|turn")
_TAT_IMPERATIV = (r"(?:(?:" + _TAT_STAMM + r")e?|baue?|füge?|setze?|stelle?|mache?|lege?|passe?|räume?|bringe?|schreibe?|erstelle?|kürze?|nimm|verwende|benutze|nutze|"
                  r"sorge|löse?|wechsle|teile|benenne?|schalte?|färbe?|blende?|dokumentiere?|erzeuge?|committe?|pushe?|merge)")
# „Ändere …“, „Add …“: am Satzanfang, auch nach Komma oder „und“
_BEFEHL = re.compile(rf"(?:{_VOR}|[,;–-]\s*(?:(?:und|dann|bitte|and|then|please)\s+)*|\b(?:und|and|then|dann|danach|bitte|please)\s+)(?:{_TAT_IMPERATIV}|{_TAT_EN})\b", _I)
# „bitte korrigieren“, „Dokumentation ergänzen“, „und lösche sie“, „soll … bekommen“
_AM_ENDE = re.compile(rf"\b\w*(?:{_TAT_STAMM})\w*en\b[^\w]*$|\b(?:bitte|please)\b[^.!?\n]*\b\w*(?:{_TAT_STAMM})\w*\b|"
                      rf"\b(?:please|just|can you|could you)\s+(?:{_TAT_EN})\b", _I)
_SOLL = re.compile(r"\b(?:soll(?:en|te|ten)?|muss|müssen|should|must|needs?\s+to|has\s+to|have\s+to)\b", _I)
_WUNSCH = re.compile(r"\b(?:hätte\w*\s+(?:ich\s+)?gerne?|(?:ich|wir)\s+brauche?n?|i\s+need|we\s+need|i'?d\s+like|wäre\s+(?:schön|gut|toll|super|praktisch)|would\s+be\s+(?:nice|good|great)|"
                     r"wünsche?)\b", _I)
_NEGIERT = re.compile(r"\b(?:nichts?|keine?[nmrs]?|ohne|not|nothing|don'?t|never|without|no)\b", _I)
# Wovon ist bei „wie man das umbauen könnte“ die Rede? Der Nebensatz verlangt nichts.
_NEBENSATZ = re.compile(rf"(?:^|,\s*|\s)(?:{_W}|ob|whether|if|dass|wenn)\b[^.!?\n]*$", _I)


def _saetze(text: str) -> list[str]:
    t = _ZITAT.sub(" x ", text or "")
    t = re.sub(r"\S*[/\\]\S*|\b[\w-]+\.[A-Za-z]{1,5}\b", " datei ", t)
    return [s.strip() for s in _SATZ.split(t) if re.search(r"\w", s)]


def _verlangt(s: str) -> bool:
    """Verlangt dieser Satz eine Tat? Nebensätze („wie man das umbauen könnte“) zählen nicht."""
    teil = _NEBENSATZ.sub("", s)
    if _NEGIERT.search(teil) and not re.search(r"[,;]|\bund\b|\band\b", teil):
        return False
    return bool(_BEFEHL.search(teil) or _AM_ENDE.search(teil) and not s.rstrip().endswith("?") or _WUNSCH.search(teil))


def _fragt(s: str) -> bool:
    if _GRUSS.match(s) or _WISSEN.search(s) or _SAG_MIR.search(s) or _KANNST.search(s):
        return True
    if _W_FRAGE.search(s):                           # „Wenn …“ ist keine Frage, „Was …“ auch ohne Fragezeichen
        return True
    return False


def nur_auskunft(text: str) -> bool:
    """Fragt der Nutzer nur etwas (auch ohne Fragezeichen), grüßt oder dankt er? Verlangt ein Satz eine Tat, nein."""
    from .agent import _BITTE                        # „Behebst du den Fehler?“ ist eine Bitte
    fragt = False
    for s in _saetze(text):
        # „Zeig mir …“ und „Mach mir einen Plan“ beginnen selbst mit einem Tatwort
        frage = _fragt(s) and not _ORT.search(s)
        ende = s.rstrip().endswith("?")
        if frage or ende and not _BITTE.search(s):
            rest = re.split(r",\s*(?:und\s+|and\s+)?|\s+(?:und|and)\s+", s)[1:]
            if any(_BEFEHL.search(r) and not _fragt(r) for r in rest):      # „Sag mir, woran es liegt, und behebe es“
                return False
            fragt = True
        elif _verlangt(s) or _SOLL.search(s) or _BITTE.search(s) and ende:
            return False
        elif re.search(r"\b(?:bitte|please)\b", s, _I) and not _NEGIERT.search(s):
            return False
    return fragt


# ---------- Ist „Bericht“, „Übersicht“, „Read …“ Teil des Programms? ----------
_ORT = re.compile(
    r"\b(?:auf|in|im|unter|über|neben|on|in|at|to|into)\s+(?:(?:der|dem|die|den|das|the|a|an|jeder|each|every)\s+)?(?:\w+\s+)?"
    r"(?:\w*(?:startseite|seite|dashboard|kopfbereich|kopf|kopfzeile|fußzeile|menü|navigation|seitenleiste|dialog|formular|tabelle|oberfläche)|"
    r"(?:start|home|landing|product|main)\s*page|page|header|footer|sidebar|menu|navbar|form|table|toolbar|ui)\b", _I)
_BAUTEIL = re.compile(
    r"\b(?:übersichts|berichts|bewertungs|beschreibungs|dokumentations|zusammenfassungs|analyse)\w{3,}|"
    r"\b(?:reports?|overview|summary|reviews?|analysis|description|audit)\s+(?:page|section|form|button|view|screen|table|column|field|tab|component|widget|"
    r"endpoint|class|function|module|log|link|card|list)s?\b", _I)
_EINBAUEN = re.compile(
    rf"\b(?:füge?|baue?|binde|add|insert|include)\b[^.!?\n]*\b(?:hinzu|ein|to|into|section)\b|"
    rf"\bals\s+(?:kommentar|docstring|javadoc|jsdoc)\w*|\bas\s+(?:a\s+)?(?:comments?|docstrings?)\b", _I)
_FALSCH = re.compile(
    r"\b(?:zeigt|rechnet|liefert|enthält|lädt|ist|sind|stimmt|stimmen|fehlt|fehlen|shows?|is|are|returns?|calculates?|loads?)\b[^.!?\n]*\b"
    r"(?:falsch\w*|zu\s+(?:langsam|klein|groß|lang|kurz|spät)|nicht|leer|kaputt|wrong|incorrect|too\s+(?:slow|small|big|long)|empty|missing|broken)\b", _I)
_BISHERIGE = re.compile(r"\b(?:deine[nmrs]?|obige[nrs]?|letzte[nr]?\s+(?:antwort|bericht)|your|above|previous)\b", _I)
_PROGRAMM = re.compile(
    r"\b(?:bevor|before\s+\w+ing|before\s+(?:it|the)|beim\s+(?!code)\w+en|beim\s+(?:start|login|import|export)|on\s+(?:start\w*|save|load|login)|"
    r"(?:as\s+well|too)(?=\W*$)|falls\s+nicht|sonst|otherwise)\b|\b(?:read|lies|load|lade)\b[^.!?\n]*\b(?:from|aus)\s+(?:an?|the|einer?|einem|der|dem)\s+(?:\w+\s+)?"
    r"(?:environment|env|variable|umgebungsvariable|datei|file|config\w*|datenbank|database)\b", _I)


# „Ich brauche einen neuen Bericht“, „Wir brauchen eine Übersicht, die …“: ein Bericht, den es im Programm geben soll (gesehen
# 31.12.2026 in einem JSSDB-Projekt: Das galt als Frage, „Bitte lege einen neuen Bericht an“ als Auftrag)
_BERICHT_DING = r"(?:\w{0,30}berichte?n?|reports?|\w{0,30}übersicht(?:en)?|overviews?)"
_WILL_HABEN = (r"(?:(?:ich|wir)\s+(?:brauche?n?|benötige?n?|möchten?|will|wollen|hätten?\s+gerne?)|(?:i|we)\s+(?:need|want|would\s+like)|(?:i|we)'d\s+like|"
               r"erstelle?|schreibe?|mache?|create|write|make)")
_EIN = r"(?:(?:einen?|ein|zwei|drei|mehrere|an?|two|three|some)\s+)"
_HALLO = r"^\W*(?:(?:hallo|hi|hey|moin|hello|guten\s+(?:morgen|tag|abend))\b(?:\s+(?:zusammen|aica))?[\s,!]*)?" + _VOR[1:]
_FUELL = r"(?:(?:bitte|noch|gerne?|jetzt|dringend|mir|uns|me|us|also|still|please)\s+)*"
_NEU = r"(?:(?:ganz\s+|komplett\s+)?(?:neue[nrs]?|weitere[nrs]?|zusätzliche[nrs]?|new|another|additional|further)\s+)"
_BERICHT_NEU = re.compile(
    _HALLO + _WILL_HABEN + r"\s+" + _FUELL + rf"(?:{_EIN}?{_NEU}(?:\w+\s+)?|(?:noch|another)\s+{_EIN}?(?:\w+\s+)?)" + _BERICHT_DING + r"\b", _I)
_BERICHT_MIT = re.compile(
    _HALLO + _WILL_HABEN + r"\s+" + _FUELL + _EIN + r"(?:\w+\s+)?" + _BERICHT_DING + r"\b(?:,\s*(?:der|die|das|den|in\s+de[rm]|which|that|where)\b|"
    r"\s+(?:showing|listing|that|which|with|mit)\b|[^.!?\n]*\b(?:je|pro|per|by|nach)\s+(?:\w+\s+)?"
    r"(?:tag|woche|monat|quartal|jahr|kunde|produkt|artikel|filiale|region|land|day|week|month|quarter|year|customer|product|region|country)\w*)", _I)
_TEIL_DAVON = re.compile(
    _HALLO + r"(?:(?:ich|wir)\s+(?:brauche?n?|benötige?n?|möchten?|will|wollen|hätten?\s+gerne?)|(?:i|we)\s+(?:need|want|would\s+like)|(?:i|we)'d\s+like)\s+"
    + _FUELL + _EIN + rf"(?:(?!{_BERICHT_DING}\b)[\w-]{{1,40}}\s+){{1,4}}(?:im|in|on)\s+(?:(?:dem|der|den|diesem|dieser|jedem|jeder|the|this|every)\s+)?(?:\w+\s+)?"
    + _BERICHT_DING + r"\b", _I)
# Handelt er vom Code, vom Stand der Arbeit oder von einer früheren Antwort, gehört er in den Chat
_UEBER_CODE = re.compile(
    r"\b(?:\w*code\w*|quelltext\w*|projekt(?:s|es|stand\w*|struktur\w*)?|project|codebase|repo(?:s|sitor\w*)?|architektur|architecture|struktur|structure|datei(?:en)?|files?|ordner\w*|"
    r"funktion(?:en)?|functions?|klassen?|class(?:es)?|methoden?|methods?|modulen?|modules?|abhängigkeit\w*|dependenc\w*|tests?|testabdeckung|coverage|"
    r"\w*fehler\w*|bugs?|\w*lücken?|schwach\w*|schwäche\w*|mängel\w*|problem\w*|issues?|findings?|risik\w*|risks?|vulnerabilit\w*|sicherheit\w*|security|qualität|quality|"
    r"änderung(?:en)?|changes?|commits?|branch\w*|prs?|pull|stand|zustand|status|fortschritt|progress|audit\w*|analys\w*|analyz\w*|review\w*|"
    r"untersuch\w*|prüf\w*|geprüft\w*|check\w*|letzte[nrs]?|vorige[nrs]?|vorherige[nrs]?|bisherige[nrs]?|alte[nrs]?|last|old|chat|kürzer\w*|ausführlicher\w*|"
    r"einfacher\w*|shorter|simpler|erklär\w*|explain\w*)\b", _I)
_IM_PROJEKT = re.compile(r"\b(?:im|in\s+(?:diesem|dem|the|this|my)|fürs|zum)\s+(?:projekt|project)\b", _I)


def _neuer_bericht(text: str) -> bool:
    """Wünscht sich der Nutzer einen Bericht oder eine Übersicht als Teil des Programms? Im Zweifel nein: Dann antwortet
    das Modell im Chat."""
    if _UEBER_CODE.search(_IM_PROJEKT.sub(" ", " ".join(_saetze(text)).replace("datei ", " "))):
        return False
    return any(_BERICHT_NEU.search(s) or _BERICHT_MIT.search(s) for s in _saetze(text) if not s.rstrip().endswith("?"))


def baut_ein(text: str) -> bool:
    """Meint „Bericht“, „Übersicht“ und Ähnliches etwas im Programm statt einer Antwort im Chat?"""
    if _neuer_bericht(text) or any(_TEIL_DAVON.search(s) for s in _saetze(text)):
        return True
    for s in _saetze(text):
        if _BISHERIGE.search(s) or _fragt(s) and not _ORT.search(s):
            continue
        if _EINBAUEN.search(s) or _BAUTEIL.search(s) or _ORT.search(s) and not re.search(r"\?\W*$", s):
            return True
        if (_AM_ENDE.search(s) or _NUR_AENDERN.search(s)) and not _NEGIERT.search(s):
            return True
        if _FALSCH.search(s) and not s.rstrip().endswith("?"):
            return True
        if re.search(r"\b(?:sollen|soll|should|must|muss)\b[^.!?\n]*\b(?:können|kann|be able|haben|zeigen|show|enthalten|include)\b", s, _I):
            return True
    return False


_BERICHT_VERLANGT = re.compile(
    _VOR + r"(?:(?:erstelle?|schreibe?|mache?|gib|liefere?|verfasse?|starte?|führe?|prüfe?|überprüfe?|lies|schaue?|sieh|geh|suche?|finde?|untersuche?|"
    r"create|write|make|give|do|run|perform|prepare|provide|produce|generate|generiere?|start|check|read|look|go|find|search|ich\s+(?:brauche|möchte|will|hätte)|"
    r"i\s+(?:need|want|would\s+like)|we\s+need|wir\s+brauchen)\b(?![^.!?\n]*\b(?:dass|that)\b))", _I)


def bittet_um_bericht(text: str, woerter: re.Pattern) -> bool:
    """Wird der Bericht verlangt, oder kommt das Wort nur vor („In der Übersicht fehlt das Datum“)?"""
    for s in _saetze(text):
        m = woerter.search(s)
        if m and not und_dann(s) and (s.rstrip().endswith("?") or any(map(_fragt, re.split(r",\s*", s))) or _BERICHT_VERLANGT.search(s) or not re.search(r"\w", s[:m.start()])
                                      or re.fullmatch(_VOR[1:] + r"(?:\w+\s+){1,2}", s[:m.start()], _I) and not re.match(
                                          rf"\W*(?:die|der|das|den|the|in|im|on|let|{_TAT_IMPERATIV}|{_TAT_EN})\b", s, _I)):
            return True
    return False


def und_dann(text: str) -> bool:
    """„Prüfe, ob …, und lege ihn sonst an“: Folgt auf das Nachsehen oder Erklären noch eine Tat?"""
    for s in _saetze(text):
        for t in re.split(r",\s*(?:(?:und|and)\s+)?|\s+(?:und|and)\s+", s)[1:]:
            if not _fragt(t) and (_BEFEHL.search(t) or re.match(r"(?:(?:dann|then|sonst)\s+)*(?:zeige?|blende?|show|display)\b(?!\s+(?:mir|uns|me|us)\b)", t, _I)):
                return True
    return False


_NUR_AENDERN = re.compile(_VOR + r"(?:ändere?|korrigiere?|berichtige?|beseitige?|behebe?|repariere?|verbessere?|aktualisiere?|ergänze?|erweitere?|entferne?|lösche?|ersetze?|"
                          r"change|fix|correct|improve|update|extend|remove|delete|replace)\b", _I)


def beschreibt_programm(text: str) -> bool:
    """„Read the config from an environment variable“, „Prüfe die Eingabe, bevor gespeichert wird“: So soll das Programm werden."""
    return any(_PROGRAMM.search(s) or _ORT.search(s) for s in _saetze(text) if not s.rstrip().endswith("?"))


# ---------- „Führe die Tests aus.“ ----------
_TESTS_LAUFEN = re.compile(
    _VOR + r"(?:(?:kannst|könntest|can|could|would)\s+(?:du|you)\s+(?:bitte\s+|mal\s+|please\s+)*)?(?!.*\bbitte\s+\w*(?:beschleunig|beheb|korrigier))(?:(?:führe?|lass|lasse)\b[^.!?\n]*\btests?\b[^.!?\n]*\b(?:aus|durch|laufen|ausführen)\b|"
    r"(?:starte?|teste|run|execute|start)\b[^.!?\n]*\b(?:tests?|testsuite|test\s+suite|pytest)\b|(?:die\s+|alle\s+)?tests?\b[^.!?\n]*\b(?:ausführen|starten|laufen\s+lassen)\b)", _I)


def nur_tests(text: str) -> bool:
    """Sollen nur die Tests laufen, ohne dass etwas behoben werden soll?"""
    saetze = _saetze(text)
    lauf = [bool(_TESTS_LAUFEN.search(s)) for s in saetze]
    if not any(lauf):
        return False
    for s, l in zip(saetze, lauf):
        rest = re.split(r"\b(?:und|and|then|dann|danach|,)\b|,", _TESTS_LAUFEN.sub(" ", s))[0 if not l else 0:]
        if any((_verlangt(r) or re.search(rf"\b(?:{_TAT_EN}|{_TAT_IMPERATIV}|\w*(?:{_TAT_STAMM})\w*)\b", r, _I)) and not _fragt(r) for r in rest):
            return False
        if not l and not _fragt(s) and _SOLL.search(s):
            return False
    return True
