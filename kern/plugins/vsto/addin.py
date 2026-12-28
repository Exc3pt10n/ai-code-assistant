"""VSTO-Projekte: Projektdateien lesen, Zusammenhänge prüfen, die der Compiler nicht meldet, und das MSBuild von Visual Studio finden.

Projektdateien werden mit Mustern gelesen, nicht mit MSBuild: Das geht auch ohne Visual Studio und führt nichts aus dem Projekt aus."""
from __future__ import annotations

import fnmatch
import html
import os
import posixpath
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

PROJEKT = (".csproj", ".vbproj")
CODE = (".cs", ".vb")
_WEG = {"bin", "obj", "packages", "node_modules", "TestResults"}
TIEFE = 4                               # so tief liegen Projektdateien höchstens: Die Suche läuft auch in riesigen fremden Projekten
MAX_CODE = 600                          # mehr Quelltexte liest die Prüfung des Menübands nicht

# Kennung der Projektart bzw. die Bauschritte von Visual Studio
_VSTO = re.compile(r"BAA0C2D2-18E2-41B9-852F-F413020CAA33|\\OfficeTools\\Microsoft\.VisualStudio\.Tools\.Office\.targets", re.I)
_SDK = re.compile(r"<Project\b[^>]*\bSdk\s*=|<Sdk\b|<Import\b[^>]*\bSdk\s*=", re.I)
_KOMMENTAR = re.compile(r"<!--.*?-->", re.S)
_EINTRAG = re.compile(r"<(\w+)\b[^>]*?\bInclude\s*=\s*[\"']([^\"']*)[\"'][^>]*?(/?)>", re.S)


# ---------------------------------------------------------------- Projekte finden
def _dateien(root: Path, endungen: tuple[str, ...], tiefe: int = 99):
    for ordner, unter, namen in os.walk(root):
        weit = len(Path(ordner).relative_to(root).parts) >= tiefe
        unter[:] = [] if weit else sorted(u for u in unter if u not in _WEG and not u.startswith("."))
        for n in sorted(namen):
            if n.lower().endswith(endungen):
                yield Path(ordner, n).relative_to(root).as_posix()


def vsto_projekte(root: Path) -> list[str]:
    out = []
    for rel in _dateien(Path(root), PROJEKT, TIEFE):
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if _VSTO.search(_KOMMENTAR.sub("", text)):
            out.append(rel)
    return out


def zustaendig(projekte, rel: str) -> str | None:
    """Projekt, in dessen Ordner die Datei liegt; bei mehreren ineinander das innerste."""
    passend = [p for p in projekte if not (d := posixpath.dirname(p)) or rel.startswith(d + "/")]
    return max(passend, key=lambda p: len(posixpath.dirname(p)), default=None)


# ---------------------------------------------------------------- Was in der Projektdatei steht
class Projekt:
    def __init__(self, rel: str, text: str):
        self.rel, self.ordner = rel, posixpath.dirname(rel)
        self.text = _KOMMENTAR.sub("", text)
        self.vsto = bool(_VSTO.search(self.text))
        self.sdk = bool(_SDK.search(self.text))
        # (Art, Pfad ab Projektordner von root, steht dort ein eigener Name?)
        self.eintraege: list[tuple[str, str, bool]] = []
        for m in _EINTRAG.finditer(self.text):
            ende = m.end() if m[3] else self.text.find(f"</{m[1]}>", m.end())
            for teil in html.unescape(m[2]).split(";"):
                if teil.strip():
                    pfad = posixpath.normpath(posixpath.join(self.ordner, unquote(teil.strip()).replace("\\", "/")))
                    self.eintraege.append((m[1], pfad, "<LogicalName" in self.text[m.end():ende]))

    def art(self, rel: str) -> str | None:
        """Als was die Datei eingetragen ist (Compile, EmbeddedResource, None …), None = gar nicht."""
        klein = rel.lower()
        for art, pfad, _ in self.eintraege:
            # „*“ gilt hier auch über Ordner hinweg: lieber eine Meldung zu wenig
            if klein == pfad.lower() or "*" in pfad and fnmatch.fnmatchcase(klein, pfad.lower().replace("**/", "*")):
                return art
        return None

    def eigener_name(self, rel: str) -> bool:
        return any(name for _, pfad, name in self.eintraege if pfad.lower() == rel.lower())

    def wert(self, name: str) -> str:
        m = re.search(rf"<{name}>\s*([^<]*?)\s*</{name}>", self.text)
        return m[1] if m else ""

    def fremde_listen(self, lies) -> bool:
        """Holt es Quelltexte über eine eingebundene Datei des Projekts dazu? Dann sagt die eigene Liste nicht alles."""
        for m in re.finditer(r"<Import\b[^>]*\bProject\s*=\s*[\"']([^\"'$]+)[\"']", self.text):
            if "<Compile" in (lies(posixpath.normpath(posixpath.join(self.ordner, m[1].replace("\\", "/")))) or ""):
                return True
        return False


# ---------------------------------------------------------------- Prüfen
def befunde(root: Path, lies) -> list[tuple[str, int, str]]:
    root = Path(root)
    projekte, out = {}, []
    for rel in _dateien(root, PROJEKT, TIEFE):
        text = lies(rel)
        if text is None:
            continue
        try:
            ET.fromstring(text.encode("utf-8"), ET.XMLParser(encoding="utf-8"))
        except ET.ParseError as e:
            out.append((rel, e.position[0], f"The project file is not valid XML ({e}). Visual Studio cannot open it."))
        projekte[rel] = Projekt(rel, text)
    code = list(_dateien(root, CODE))
    out += _nicht_eingetragen(projekte, code, lies)
    if any(p.vsto for p in projekte.values()):
        out += _menueband(projekte, code[:MAX_CODE], list(_dateien(root, (".xml",))), lies)
    return out


def _nicht_eingetragen(projekte: dict[str, Projekt], code: list[str], lies) -> list[tuple[str, int, str]]:
    out = []
    listen = {rel: p.fremde_listen(lies) for rel, p in projekte.items() if not p.sdk}
    for rel in code:
        p = projekte.get(zustaendig(projekte, rel) or "")
        # Ein anderes Projekt kann die Datei als Verweis enthalten
        if p is None or p.sdk or listen[p.rel] or posixpath.basename(rel).startswith("_selbsttest") \
                or any(q.art(rel) for q in projekte.values()) or lies(rel) is None:
            continue
        hier = posixpath.relpath(rel, p.ordner or ".").replace("/", "\\")
        out.append((rel, 1, f"This file is not compiled: {p.rel} is an old-style project and only compiles the files it lists. "
                            f'Add <Compile Include="{html.escape(hier)}" /> to an ItemGroup there.'))
    da = {c.lower() for c in code}
    for p in projekte.values():
        for art, pfad, _ in p.eintraege:
            if art == "Compile" and not re.search(r"[*?$@%]", pfad) and pfad.lower() not in da and lies(pfad) is None:
                zeile = _zeile(lies(p.rel) or "", posixpath.basename(pfad))
                out.append((p.rel, zeile, f"The project lists {pfad}, but this file does not exist, so the build fails."))
    return out


def _zeile(text: str, wort: str) -> int:
    ort = text.find(wort)
    return text.count("\n", 0, ort) + 1 if ort >= 0 else 1


# Zahl der Angaben je Rückruf: „Customizing the 2007 Office Fluent Ribbon for Developers (Part 3 of 3)“, Tabelle 4 (Microsoft Learn).
# Passt sie nicht, übersetzt das Add-in, aber beim Klick geschieht nichts.
_CUSTOMUI = re.compile(r"<(?:\w+:)?customUI\b[^>]*schemas\.microsoft\.com/office/(?:2006/01|2009/07)/customui", re.I)
_ELEMENT = re.compile(r"<(?:\w+:)?(\w+)\b((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
_RUECKRUF = re.compile(r"\b(onLoad|loadImage|onAction|onChange|get[A-Z]\w*)\s*=\s*[\"'](\w+)[\"']")
_ON_ACTION = {"button": 1, "checkBox": 2, "toggleButton": 2, "dropDown": 3, "gallery": 3}
_JE_EINTRAG = {"getItemID", "getItemImage", "getItemLabel", "getItemScreentip", "getItemSupertip"}
_FORM = {("onAction", 1): "(IRibbonControl control)", ("onAction", 2): "(IRibbonControl control, bool pressed)",
         ("onAction", 3): "(IRibbonControl control, string selectedId, int selectedIndex)", ("onChange", 2): "(IRibbonControl control, string text)",
         ("onLoad", 1): "(IRibbonUI ribbon)", ("loadImage", 1): "(string imageId)"}


def _angaben(element: str, attribut: str) -> int | None:
    if attribut == "onAction":
        return _ON_ACTION.get(element)
    if attribut == "onChange" or attribut in _JE_EINTRAG:
        return 2
    return 1


def _methoden(texte: dict[str, str]) -> dict[str, list[tuple[bool, int]]]:
    """Methoden aller Quelltexte: Name → [(öffentlich?, Zahl der Angaben)]."""
    out: dict[str, list[tuple[bool, int]]] = {}
    cs = re.compile(r"^[ \t]*((?:(?:public|private|protected|internal|static|virtual|override|async|new|sealed|partial|unsafe)\s+)*)"
                    r"[\w.<>\[\],?:]+[ \t]+(\w+)[ \t]*\(([^()]*)\)\s*(?:\{|=>)", re.M)
    vb = re.compile(r"^[ \t]*((?:\w+[ \t]+)*)(?:Sub|Function)[ \t]+(\w+)[ \t]*\(((?:[^()]|\(\))*)\)", re.M | re.I)
    for rel, text in texte.items():
        for m in (vb if rel.lower().endswith(".vb") else cs).finditer(text):
            zahl = len(re.sub(r"<[^<>]*>|\[[^\[\]]*\]", "", m[3]).split(",")) if m[3].strip() else 0
            out.setdefault(m[2].lower(), []).append(("public" in m[1].lower().split(), zahl))
    return out


def _menueband(projekte: dict[str, Projekt], code: list[str], xml: list[str], lies) -> list[tuple[str, int, str]]:
    """Menüband aus XML: Tippfehler und falsche Angaben meldet weder der Compiler noch Office, der Knopf tut einfach nichts."""
    from ... import lint
    baender = {rel: t for rel in xml if (p := projekte.get(zustaendig(projekte, rel) or "")) and p.vsto and _CUSTOMUI.search(t := lies(rel) or "")}
    if not baender:
        return []
    texte = {rel: lint._strip_comments("cs", t) if rel.lower().endswith(".cs") else re.sub(r"(?m)^\s*'.*$", "", t)
             for rel in code if (t := lies(rel)) is not None}
    klassen = [rel for rel, t in texte.items() if re.search(r"(?::|,|\bImplements\b)\s*(?:[\w.]+\.)?IRibbonExtensibility\b", t)]
    if not klassen:
        return []
    out = []
    if not any(re.search(r"\bCreateRibbonExtensibilityObject\b|\bRequestService\b", t) for t in texte.values()):
        out.append((klassen[0], 1, "Office never loads this ribbon: override CreateRibbonExtensibilityObject() in ThisAddIn (or ThisWorkbook, "
                                   "ThisDocument) and return a new instance of this class."))
    methoden = _methoden(texte)
    for rel, text in baender.items():
        ohne = _KOMMENTAR.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
        for e in _ELEMENT.finditer(ohne):
            for m in _RUECKRUF.finditer(e[2]):
                attribut, name = m[1], m[2]
                zeile = ohne.count("\n", 0, e.start(2) + m.start()) + 1
                alle = methoden.get(name.lower(), [])
                offen = [zahl for oeffentlich, zahl in alle if oeffentlich]
                soll = _angaben(e[1], attribut)
                form = _FORM.get((attribut, soll), "(IRibbonControl control, int index)" if soll == 2 else "(IRibbonControl control)") if soll else ""
                if not offen:
                    out.append((rel, zeile, f'{attribut}="{name}": ' + ("the method must be public" if alle else "there is no such method in the ribbon class")
                                + f", so nothing happens in Office. Expected: public {name}{form}."))
                elif soll and soll not in offen:
                    out.append((rel, zeile, f'{attribut}="{name}" on <{e[1]}> needs {soll} parameter{"s" if soll > 1 else ""} {form}, but the method has '
                                            f"{offen[0]}. It compiles, but nothing happens in Office."))
        out += _eingebettet(projekte[zustaendig(projekte, rel)], rel, texte)
    return out


def _eingebettet(p: Projekt, rel: str, texte: dict[str, str]) -> list[tuple[str, int, str]]:
    """GetResourceText("Name.Raum.Ribbon.xml") aus der Vorlage von Visual Studio: Die Datei muss eingebettet sein und genau so heißen."""
    datei = posixpath.basename(rel)
    genannt = [(c, m) for c, t in texte.items() for m in re.finditer(r"\"([\w.]*\b" + re.escape(datei) + r")\"", t, re.I)
               if zustaendig([p.rel], c) and "GetResourceText" in t]
    if not genannt:
        return []
    if p.art(rel) != "EmbeddedResource":
        hier = posixpath.relpath(rel, p.ordner or ".").replace("/", "\\")
        return [(rel, 1, f"The code loads this file as a resource, but it is not embedded, so Office shows no ribbon. In {p.rel} use "
                         f'<EmbeddedResource Include="{html.escape(hier)}" />.')]
    raum, innen = p.wert("RootNamespace"), posixpath.relpath(rel, p.ordner or ".")
    if p.eigener_name(rel) or not p.rel.lower().endswith(".csproj") or not raum or re.search(r"[^\w./]|(?:^|/)\d|\.\.", innen):
        return []                               # Name nicht sicher vorherzusagen
    soll = f"{raum}.{innen.replace('/', '.')}"
    return [(c, texte[c].count("\n", 0, m.start()) + 1, f'The resource is called "{soll}", not "{m[1]}", so Office shows no ribbon.')
            for c, m in genannt if m[1].lower() != soll.lower()]


# ---------------------------------------------------------------- Visual Studio
_gefunden: str | None = None


def msbuild() -> str | None:
    """MSBuild einer Installation, die auch die Office-Bausteine hat. Nur aus dem Verzeichnis, das Visual Studio selbst führt, nie aus
    dem Suchpfad oder dem Projekt."""
    global _gefunden
    if os.name != "nt" or (_gefunden and os.path.isfile(_gefunden)):
        return _gefunden
    vswhere = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)") / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    try:
        r = subprocess.run([str(vswhere), "-products", "*", "-sort", "-utf8", "-find", r"MSBuild\**\OfficeTools\Microsoft.VisualStudio.Tools.Office.targets"],
                           capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    for zeile in r.stdout.decode("utf-8", "replace").splitlines():
        basis = re.split(r"\\MSBuild\\", zeile.strip(), maxsplit=1, flags=re.I)[0]
        for fassung in ("Current", "15.0"):
            exe = Path(basis, "MSBuild", fassung, "Bin", "MSBuild.exe")
            if basis and exe.is_file():
                _gefunden = str(exe)
                return _gefunden
    return None


# Nur übersetzen: Ein voller Build signiert das Add-in und trägt es in der Registrierung für Office ein
SCHALTER = ("-t:Compile", "-nologo", "-v:q", "-nr:false")
_FEHLER = re.compile(r"^\s*(.+?)\((\d+),\d+(?:,\d+,\d+)?\): error ((?:CS|BC)\d+): (.*?)(?:\s+\[[^\]]*\])?\s*$", re.M)
# Verweise fehlen (Office nicht installiert, NuGet-Pakete nicht geladen) oder das Projekt lädt nicht: Der Compiler meldet dann Folgefehler
# (bei Office ohne eigene Warnung, weil die Vorlagen ResolveComReferenceSilent setzen; dann scheitert schon der erzeugte Code).
_UNVOLLSTAENDIG = re.compile(r"\b(?:warning|error) MSB3(?:245|28\d|290)\b|\.Designer\.\w+\(\d+,\d+\): error (?:CS|BC)\d+: [^\n]*\b(?:Office|Interop)\b")
_ANDERE = re.compile(r": error (?!CS|BC)[A-Z]+\d+")


def fehler_lesen(ausgabe: str) -> list[tuple[str, int, str, str]] | None:
    """Übersetzungsfehler als (Datei, Zeile, Regel, Text); None = die Ausgabe sagt nichts über den Code."""
    if _UNVOLLSTAENDIG.search(ausgabe):
        return None
    funde = list(dict.fromkeys((m[1], int(m[2]), m[3], " ".join(m[4].split())) for m in _FEHLER.finditer(ausgabe)))
    return None if not funde and _ANDERE.search(ausgabe) else funde
