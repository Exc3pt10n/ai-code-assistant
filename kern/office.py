"""Excel und Word wirklich starten: Makros ausführen (`run_macro`) und Add-ins laden, was sonst nur ein Mensch vor dem Bildschirm prüft.

Nur unter Windows mit installiertem Office, und nur nach Zustimmung: Was dort läuft, hat alle Rechte des Nutzers und keinen Schreibschutz.
Darum gilt:
- Eine Arbeitsmappe wird kopiert, geöffnet wird nur die Kopie. Ihre Ereignisse (Workbook_Open) sind beim Öffnen aus.
- Office läuft unsichtbar in einem eigenen Prozess. Offene Fenster des Nutzers bleiben unberührt. Am Ende und bei Zeitablauf beendet die
  App nur den Prozess, den sie selbst gestartet hat; ist der nicht eindeutig, beendet sie keinen.
- Arbeitsmappen aus dem Internet führt sie nicht aus, so wie Office selbst, bis der Nutzer sie in Windows zulässt.
- Meldungen würden unsichtbar warten. Die App liest sie mit, bestätigt reine Hinweise mit OK, drückt sonst nur vorher genannte Knöpfe und
  bricht bei allem anderen ab.

Gesteuert wird Office mit Windows PowerShell, damit die App keine weiteren Pakete braucht. Einstellungen zur Makrosicherheit ändert sie nie."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import ocr, sprache

TOOL = "run_macro"
PROGRAMME = {"Excel": "EXCEL.EXE", "Word": "WINWORD.EXE"}
VBA = (".bas", ".cls", ".frm")
MAPPEN = (".xlsm", ".xlsx", ".xlsb", ".xls", ".xltm")
ZEIT_MAX = 900
MAX_ZELLEN = 2000
MAX_AUSGABE = 12_000
GEDULD = 5                                           # Sekunden, bis eine beantwortete Meldung geschlossen sein muss
ATTRAPPE = ""                                        # nur für Tests: ersetzt im Skript das echte Office

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$a = [IO.File]::ReadAllText($env:AICA_OFFICE) | ConvertFrom-Json
function Melde($o) { [IO.File]::AppendAllText($a.aus, (ConvertTo-Json $o -Compress -Depth 6) + "`n") }
function Grund($e) { while ($e.InnerException) { $e = $e.InnerException }; $e.Message }
function Neue { New-Object -ComObject ($a.programm + '.Application') }
function Starte($app, $werte) { $app.GetType().InvokeMember('Run', [Reflection.BindingFlags]::InvokeMethod, $null, $app, $werte) }
function Stelle($vbe) {
  $z = 0; $s = 0; $z2 = 0; $s2 = 0; $p = $vbe.ActiveCodePane
  $p.GetSelection([ref]$z, [ref]$s, [ref]$z2, [ref]$s2)
  @{ modul = $p.CodeModule.Parent.Name; zeile = $z; code = $p.CodeModule.Lines($z, 1) }
}
#ATTRAPPE
$app = $null; $wb = $null
try {
  Melde @{ schritt = 'start' }
  $app = Neue
  Melde @{ schritt = 'da' }
  $app.DisplayAlerts = 0
  if ($a.addin) {
    if ($a.programm -eq 'Excel') { $null = $app.Workbooks.Add() } else { $null = $app.Documents.Add() }
    $x = $null
    foreach ($c in $app.COMAddIns) { if ($c.ProgId -eq $a.addin) { $x = $c } }
    $grund = ''
    if ($x -and -not $x.Connect) { Melde @{ schritt = 'laden' }; try { $x.Connect = $true } catch { $grund = Grund $_.Exception } }
    if ($x) { Start-Sleep -Seconds 3 }
    Melde @{ ergebnis = 'addin'; da = [bool]$x; geladen = [bool]($x -and $x.Connect); grund = $grund }
  } else {
    $app.EnableEvents = $false
    $app.AutomationSecurity = 1
    Melde @{ schritt = 'oeffnen' }
    if ($a.mappe) { $wb = $app.Workbooks.Open($a.mappe, 0) } else { $wb = $app.Workbooks.Add(); $wb.SaveAs($a.ziel, 52) }
    $vb = $null
    try { $vb = $wb.VBProject; $null = $vb.VBComponents.Count } catch { $vb = $null }
    if ($a.module -and -not $vb) { Melde @{ ergebnis = 'kein_zugriff' }; return }
    foreach ($m in $a.module) {
      Melde @{ schritt = 'import'; name = $m.name }
      $alt = $null
      foreach ($k in $vb.VBComponents) { if ($k.Name -eq $m.name) { $alt = $k } }
      if ($alt -and $alt.Type -eq 100) {
        $cm = $alt.CodeModule
        if ($cm.CountOfLines -gt 0) { $cm.DeleteLines(1, $cm.CountOfLines) }
        $cm.AddFromString($m.code)
      } else {
        if ($alt) { $alt.Name = $m.name + '_alt'; $vb.VBComponents.Remove($alt) }
        $null = $vb.VBComponents.Import($m.pfad)
      }
    }
    if ($vb) {
      try { $app.VBE.ActiveVBProject = $vb; $knopf = $app.VBE.CommandBars.FindControl(1, 578) } catch { $knopf = $null }
      if ($knopf -and $knopf.Enabled) {
        Melde @{ schritt = 'uebersetzen' }
        $knopf.Execute()
        if ($knopf.Enabled) {
          $wo = @{}; try { $wo = Stelle $app.VBE } catch { }
          Melde @{ ergebnis = 'uebersetzt'; ok = $false; wo = $wo }; return
        }
        Melde @{ ergebnis = 'uebersetzt'; ok = $true }
      }
    }
    $app.EnableEvents = $true
    foreach ($m in $a.makros) {
      Melde @{ schritt = 'makro'; name = $m.name }
      $werte = @("'" + $wb.Name.Replace("'", "''") + "'!" + $m.name) + @($m.werte)
      try { $r = Starte $app $werte; Melde @{ ergebnis = 'makro'; name = $m.name; ok = $true; wert = "$r" } }
      catch { Melde @{ ergebnis = 'makro'; name = $m.name; ok = $false; grund = (Grund $_.Exception) }; break }
    }
    foreach ($l in $a.lesen) {
      Melde @{ schritt = 'lesen'; name = $l.name }
      try {
        $b = $wb.Worksheets.Item($l.blatt).Range($l.bereich)
        if ($b.Count -gt $a.zellen) { throw "more than $($a.zellen) cells" }
        $zeilen = @()
        for ($i = 1; $i -le $b.Rows.Count; $i++) {
          $z = @(); for ($j = 1; $j -le $b.Columns.Count; $j++) { $z += "$($b.Cells.Item($i, $j).Value2)" }
          $zeilen += ($z -join "`t")
        }
        Melde @{ ergebnis = 'lesen'; name = $l.name; ok = $true; text = ($zeilen -join "`n") }
      } catch { Melde @{ ergebnis = 'lesen'; name = $l.name; ok = $false; text = (Grund $_.Exception) } }
    }
  }
} catch { Melde @{ ergebnis = 'fehler'; grund = (Grund $_.Exception) } }
finally {
  Melde @{ schritt = 'ende' }
  if ($wb) { try { $wb.Close($false) } catch { } }
  if ($app) { try { $app.Quit(0) } catch { try { $app.Quit() } catch { } } }
}
"""


def installiert(programm: str) -> bool:
    if ATTRAPPE:
        return True
    if os.name != "nt" or not ocr._windows_ps():
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, programm + r".Application\CLSID"))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- Windows: Prozesse und Meldungen
def _prozesse() -> dict[int, tuple[str, int]]:
    """Laufende Prozesse: Nummer → (Programm in Großbuchstaben, Nummer des Elternprozesses)."""
    import ctypes
    from ctypes import wintypes

    class Eintrag(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                    ("modul", wintypes.DWORD), ("faeden", wintypes.DWORD), ("eltern", wintypes.DWORD), ("prio", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("exe", wintypes.WCHAR * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Eintrag)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateToolhelp32Snapshot(2, 0)
    if h in (None, wintypes.HANDLE(-1).value):
        return {}
    out, e = {}, Eintrag()
    e.dwSize = ctypes.sizeof(Eintrag)
    try:
        weiter = k.Process32FirstW(h, ctypes.byref(e))
        while weiter:
            out[e.pid] = (e.exe.upper(), e.eltern)
            weiter = k.Process32NextW(h, ctypes.byref(e))
    finally:
        k.CloseHandle(h)
    return out


def _eigener(exe: str, vorher: set[int]) -> int | None:
    """Der Office-Prozess dieses Laufs: neu und vom Dienst gestartet, der Programme für andere Programme startet. Öffnet der Nutzer
    Office selbst, ist der Elternprozess ein anderer. None = nicht (eindeutig) da."""
    alle = _prozesse()
    neu = [p for p, (name, eltern) in alle.items() if name == exe and p not in vorher and alle.get(eltern, ("", 0))[0] == "SVCHOST.EXE"]
    return neu[0] if len(neu) == 1 else None


# Meldung von Office und VBA, Maske eines Makros, Fenster aus .NET. Hauptfenster haben andere Klassen
_FENSTER = re.compile(r"#32770|ThunderDFrame|ThunderXFrame|NUIDialog|WindowsForms10\.Window\..*|HwndWrapper\[.*")


def _meldungen(pid: int) -> list[dict]:
    """Sichtbare Meldungen des Prozesses → [{id, klasse, titel, text, knoepfe: {Beschriftung: Nummer des Fensters}}]."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    rueck = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u.EnumWindows.argtypes = [rueck, wintypes.LPARAM]
    u.EnumChildWindows.argtypes = [wintypes.HWND, rueck, wintypes.LPARAM]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPVOID, wintypes.UINT, wintypes.UINT, wintypes.LPVOID]

    def klasse(h) -> str:
        p = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, p, 256)
        return p.value

    def text(h) -> str:                              # GetWindowText liest Felder fremder Prozesse nicht
        p = ctypes.create_unicode_buffer(4096)
        u.SendMessageTimeoutW(h, 0x000D, 4096, p, 2, 1000, None)
        return p.value

    def sammeln(auflisten) -> list:
        alle = []
        fn = rueck(lambda h, _: alle.append(h) or True)
        auflisten(fn)
        return alle
    out = []
    for h in sammeln(lambda fn: u.EnumWindows(fn, 0)):
        nr = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(nr))
        if nr.value != pid or not u.IsWindowVisible(h) or not _FENSTER.fullmatch(k := klasse(h)):
            continue
        texte, knoepfe = [], {}
        for c in sammeln(lambda fn, h=h: u.EnumChildWindows(h, fn, 0)):
            t = text(c).strip()
            if t and "button" in klasse(c).lower():
                knoepfe[t.replace("&", "")] = c
            elif t:
                texte.append(t)
        out.append({"id": h, "klasse": k, "titel": text(h).strip(), "text": "\n".join(dict.fromkeys(texte))[:2000], "knoepfe": knoepfe})
    return out


def _druecken(knopf: int) -> None:
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.PostMessageW(knopf, 0x00F5, 0, 0)              # BM_CLICK


def _beenden(pid: int, exe: str) -> None:
    if _prozesse().get(pid, ("", 0))[0] == exe:      # die Nummer könnte schon neu vergeben sein
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def antwort(m: dict, schritt: str, knoepfe: list[str]) -> str | None:
    """Welcher Knopf wird gedrückt? None = Abbruch. knoepfe: vom Modell genannt und vom Nutzer gesehen, jeder gilt einmal."""
    da = {k.casefold(): k for k in m["knoepfe"]}
    if m["titel"].startswith("Microsoft Visual Basic"):     # Fehler im Makro. Beim Übersetzen zeigt OK die Stelle
        return da.get("ok") if schritt == "uebersetzen" else None
    if m["klasse"] == "#32770" and list(da) == ["ok"]:
        return da["ok"]
    if knoepfe and knoepfe[0].casefold() in da:
        return da[knoepfe.pop(0).casefold()]
    return None


# ---------------------------------------------------------------- Lauf
def lauf(auftrag: dict, sekunden: int, knoepfe=(), halt=lambda: False) -> dict:
    """Office starten und den Auftrag ausführen → {ergebnisse, meldungen, abbruch, schritt}. Kehrt immer zurück."""
    exe, knoepfe = PROGRAMME[auftrag["programm"]], list(knoepfe)
    ordner = Path(tempfile.mkdtemp(prefix="aica-office-"))
    aus, ein = ordner / "aus.jsonl", ordner / "ein.json"
    aus.touch()
    ein.write_text(json.dumps({"module": [], "makros": [], "lesen": [], "mappe": "", "ziel": "", "addin": "", "zellen": MAX_ZELLEN,
                               **auftrag, "aus": str(aus)}), encoding="utf-8")
    vorher = {p for p, (name, _) in _prozesse().items() if name == exe}
    out = {"ergebnisse": [], "meldungen": [], "abbruch": "", "schritt": ""}
    ps = subprocess.Popen([ocr._windows_ps(), "-NoProfile", "-NonInteractive", "-Sta", "-ExecutionPolicy", "Bypass", "-Command",
                           SCRIPT.replace("#ATTRAPPE", ATTRAPPE)], env={**os.environ, "AICA_OFFICE": str(ein)}, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=0x08000000 if os.name == "nt" else 0)
    fehler: list[bytes] = []
    leser = threading.Thread(target=lambda: fehler.append(ps.stderr.read()), daemon=True)
    leser.start()
    ende, gelesen, eigener, gesehen = time.time() + sekunden, 0, None, {}

    def lesen() -> None:
        nonlocal gelesen
        zeilen = aus.read_text(encoding="utf-8").split("\n")[:-1]
        for z in zeilen[gelesen:]:
            d = json.loads(z)
            if "schritt" in d:
                out["schritt"] = d["schritt"]
                out["name"] = d.get("name", "")
            else:
                out["ergebnisse"].append(d)
        gelesen = len(zeilen)
    try:
        while ps.poll() is None and not out["abbruch"]:
            time.sleep(0.25)
            lesen()
            eigener = eigener or _eigener(exe, vorher)
            if halt():
                out["abbruch"] = "gestoppt"
            elif time.time() > ende:
                out["abbruch"] = "zeit"
            for m in _meldungen(eigener) if eigener else []:
                alt = gesehen.get(m["id"])
                if alt and time.time() - alt["zeit"] < GEDULD:
                    continue                         # schon beantwortet, schließt sich gerade
                if alt and alt["knopf"] in m["knoepfe"] and alt["mal"] < 4 and alt["was"] == (m["titel"], m["text"], list(m["knoepfe"])):
                    # Windows verwirft den Klick manchmal, solange das Fenster nicht aktiv ist: derselbe Knopf noch einmal, keine neue Antwort
                    alt.update(zeit=time.time(), mal=alt["mal"] + 1)
                    _druecken(m["knoepfe"][alt["knopf"]])
                    continue
                if m["id"] not in gesehen:           # Texte sind erst einen Moment nach dem Fenster da
                    time.sleep(0.3)
                    m = next((x for x in _meldungen(eigener) if x["id"] == m["id"]), None)
                    if m is None:
                        continue
                k = antwort(m, out["schritt"], knoepfe) if len(out["meldungen"]) < 40 else None
                gesehen[m["id"]] = {"zeit": time.time(), "knopf": k, "mal": 1, "was": (m["titel"], m["text"], list(m["knoepfe"]))}
                out["meldungen"].append({"titel": m["titel"], "text": m["text"], "knoepfe": list(m["knoepfe"]), "gedrueckt": k or ""})
                if k is None:
                    out["abbruch"] = "meldung"
                    break
                _druecken(m["knoepfe"][k])
        lesen()
    finally:
        eigener = eigener or _eigener(exe, vorher)
        try:                                         # nach Quit braucht Office einen Moment
            ps.wait(0.1 if out["abbruch"] else 20)
        except subprocess.TimeoutExpired:
            pass
        bis = time.time() + (0 if out["abbruch"] else 10)
        while eigener and eigener in _prozesse() and time.time() < bis:
            time.sleep(0.25)
        if eigener:
            _beenden(eigener, exe)
        try:
            ps.wait(5)
        except subprocess.TimeoutExpired:
            ps.kill()
        leser.join(2)
        shutil.rmtree(ordner, ignore_errors=True)
    if not out["ergebnisse"] and not out["abbruch"] and fehler and fehler[0]:
        out["ergebnisse"].append({"ergebnis": "fehler", "grund": fehler[0].decode("utf-8", "replace").strip()[:500]})
    return out


# ---------------------------------------------------------------- Herkunft
def aus_dem_internet(pfad: Path) -> bool:
    """Trägt die Datei die Markierung, mit der Windows Heruntergeladenes kennzeichnet? Office sperrt dann ihre Makros. Beim Kopieren
    ginge sie verloren, also sieht die App vorher nach."""
    try:
        text = Path(f"{pfad}:Zone.Identifier").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    m = re.search(r"(?mi)^\s*ZoneId\s*=\s*(\d+)", text)
    return not m or int(m[1]) >= 3                    # unlesbar: vorsichtshalber ja


# ---------------------------------------------------------------- VBA-Dateien
def vba_modul(pfad: Path, ordner: Path) -> dict:
    """Quelltext für den Import vorbereiten: Excel erwartet die Zeichentabelle von Windows und Windows-Zeilenenden."""
    roh = pfad.read_bytes()
    try:
        text = roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = roh.decode("cp1252", "replace")
    text = re.sub(r"\r\n?|\n", "\r\n", text)
    m = re.search(r'(?m)^Attribute VB_Name = "(\w+)"', text)
    name = m[1] if m else re.sub(r"\W", "_", pfad.stem)
    ziel = ordner / pfad.name
    ziel.write_bytes((text if m or pfad.suffix.lower() != ".bas" else f'Attribute VB_Name = "{name}"\r\n{text}').encode("cp1252", "replace"))
    maske = pfad.with_suffix(".frx")
    if pfad.suffix.lower() == ".frm" and maske.is_file():
        shutil.copyfile(maske, ordner / maske.name)
    # Für „DieseArbeitsmappe“ und Blätter, die sich nicht ersetzen lassen: nur der Code ohne Kopf
    code = re.sub(r"\AVERSION [^\r\n]*\r\n(?:BEGIN\b.*?^END\r\n)?", "", text, flags=re.S | re.M | re.I)
    code = re.sub(r"(?m)^Attribute VB_[^\r\n]*\r\n", "", code)
    return {"name": name, "pfad": str(ziel), "code": code}


_MAKRO = re.compile(r"[^\W\d]\w*(?:\.[^\W\d]\w*)?")
_BEREICH = re.compile(r"(?:'((?:[^']|'')+)'|([^'!]+))!(\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?|[^\W\d]\w*)")


def makros_lesen(liste) -> list[dict]:
    """Angaben des Modells: „Modul.Makro“ oder {"name", "arguments"}."""
    out = []
    for m in liste if isinstance(liste, list) else [liste]:
        name, werte = (m.get("name"), m.get("arguments") or []) if isinstance(m, dict) else (m, [])
        name = str(name or "").strip().removesuffix("()")
        if not _MAKRO.fullmatch(name):
            raise ValueError(f"no macro name: {name[:60]!r}. Use Module.Macro or Macro.")
        if not isinstance(werte, list) or len(werte) > 30 or not all(isinstance(w, (str, int, float, bool)) for w in werte):
            raise ValueError("arguments is a list of plain values.")
        out.append({"name": name, "werte": werte})
    return out


def bereiche_lesen(liste) -> list[dict]:
    out = []
    for b in liste or [] if isinstance(liste, list) or not liste else [liste]:
        m = _BEREICH.fullmatch(str(b).strip())
        if not m:
            raise ValueError(f"no range: {str(b)[:60]!r}. Use Sheet!A1:C20.")
        out.append({"name": str(b).strip(), "blatt": (m[1] or "").replace("''", "'") or m[2], "bereich": m[3]})
    return out


def bericht(e: dict, sekunden: int) -> tuple[str, bool, str]:
    """(englischer Text fürs Modell, gelungen?, Kurztext)."""
    zeilen, ok, kurz = [], not e["abbruch"], ""
    for d in e["ergebnisse"]:
        art, gut = d["ergebnis"], d.get("ok", False)
        if art == "uebersetzt":
            wo = d.get("wo") or {}
            zeilen.append("VBA project compiled without errors." if gut else "VBA does not compile"
                          + (f": module {wo.get('modul')}, line {wo.get('zeile')} (counted without the hidden Attribute lines): {str(wo.get('code')).strip()}" if wo.get("modul") else "."))
            kurz = kurz or ("" if gut else sprache.t("VBA lässt sich nicht übersetzen"))
        elif art == "makro":
            zeilen.append(f"{d['name']}: " + (("finished" + (f", returned {d['wert']}" if d.get("wert") else "")) if gut else f"FAILED: {d.get('grund')}"))
            kurz = kurz or ("" if gut else sprache.t("{0} ist gescheitert", d["name"]))
        elif art == "lesen":
            zeilen.append(f"{d['name']}:\n{d['text']}" if gut else f"{d['name']}: could not be read: {d['text']}")
            continue
        elif art == "kein_zugriff":
            zeilen.append("Excel does not let programs change VBA code. The user has to allow it once: File > Options > Trust Center > Trust Center "
                          "Settings > Macro Settings > “Trust access to the VBA project object model”. Never change this setting yourself. Tell the user.")
            kurz = kurz or sprache.t("Excel erlaubt keinen Zugriff auf den VBA-Code")
        elif art == "fehler":
            zeilen.append(f"Error from Office: {d.get('grund')}")
            kurz = kurz or str(d.get("grund"))[:150]
        ok = ok and gut
    for m in e["meldungen"]:
        zeilen.append(f"Message window “{m['titel']}”: {m['text'] or '(no readable text)'} [buttons: {', '.join(m['knoepfe']) or 'none'}"
                      + (f"; pressed {m['gedrueckt']}]" if m["gedrueckt"] else "; not answered, so Office was closed]"))
    if e["abbruch"]:
        bei = f" during “{e.get('name') or e['schritt']}”"
        zeilen.append({"zeit": f"Stopped after {sekunden} s{bei}. The macro may run too long or wait for something invisible.",
                       "gestoppt": f"The user stopped it{bei}.",
                       "meldung": f"Stopped{bei}: this window needs a person. If one of its buttons is right, name it in 'buttons'. A form or a file "
                                  "dialog cannot be operated: call a macro behind it that takes its values as arguments."}[e["abbruch"]])
        kurz = {"zeit": sprache.t("Zeitlimit {0} s", sekunden), "gestoppt": sprache.t("gestoppt"),
                "meldung": sprache.t("Eine Meldung wartet auf eine Antwort")}[e["abbruch"]]
    text = "\n".join(zeilen)
    return text if len(text) <= MAX_AUSGABE else text[:MAX_AUSGABE] + "\n… (cut)", ok, kurz or sprache.t("gelaufen")


# ---------------------------------------------------------------- Werkzeug für das Modell
def specs(project, settings) -> list[dict]:
    """Nur mit Excel auf diesem PC und VBA im Projekt."""
    if settings.get("work_mode") == "chat" or settings.get("unattended") or settings.get("keine_befehle"):
        return []
    if not any(str(f).lower().endswith((*VBA, ".xlsm", ".xlsb", ".xltm")) for f in (*project.files, *project.mappen)) or not installiert("Excel"):
        return []
    liste = {"type": "array", "items": {"type": "string"}}
    return [{"type": "function", "function": {
        "name": TOOL,
        "description": "Run VBA macros in the real Excel of this computer, on a copy of a workbook. The user confirms each run. The app first imports the "
                       "VBA files you name, compiles the project and reports the failing line. Use it to test macros after a change. Message windows "
                       "are read out; plain notices are confirmed. The original workbook is never changed, the copy is deleted afterwards.",
        "parameters": {"type": "object", "properties": {
            "macros": {"type": "array", "description": "Run in this order in the same workbook",
                       "items": {"type": "object", "properties": {"name": {"type": "string", "description": "Module.Macro"},
                                                                  "arguments": {"type": "array", "items": {}}}, "required": ["name"]}},
            "workbook": {"type": "string", "description": "Workbook in the project. Leave out for a new empty one"},
            "modules": {**liste, "description": "Changed .bas, .cls, .frm files or folders of the project to import first"},
            "buttons": {**liste, "description": "Buttons to press in message windows with a choice, in this order, e.g. Ja"},
            "read": {**liste, "description": "Ranges to read afterwards, e.g. Results!A1:C20"},
            "timeout": {"type": "integer", "description": f"Seconds, default 120, at most {ZEIT_MAX}"}}, "required": ["macros"]}}}]


def label(a: dict) -> str:
    namen = [str(m.get("name") if isinstance(m, dict) else m) for m in (a.get("macros") if isinstance(a.get("macros"), list) else [a.get("macros")])]
    return sprache.t("Makros in Excel ausführen: {0}", ", ".join(namen)[:120])


def ausfuehren(project, ask, macros, workbook="", modules=None, buttons=None, read=None, timeout=120, halt=lambda: False):
    from .tools import ToolResult
    if not installiert("Excel"):
        return ToolResult("Error: Excel is not installed on this computer.", sprache.t("Excel ist nicht installiert"), ok=False)
    makros, lesen = makros_lesen(macros or []), bereiche_lesen(read)
    sekunden = max(10, min(ZEIT_MAX, int(timeout or 120)))
    knoepfe = [str(b).replace("&", "").strip()[:40] for b in (buttons if isinstance(buttons, list) else [buttons] if buttons else [])][:20]
    mappe = project.resolve(workbook) if workbook else None
    if mappe is not None and (not mappe.is_file() or mappe.suffix.lower() not in MAPPEN):
        return ToolResult(f"Error: {workbook} is no Excel workbook in this project.", sprache.t("Arbeitsmappe nicht gefunden"), ok=False)
    if mappe is not None and aus_dem_internet(mappe):
        return ToolResult(f"Not run: Windows marks {workbook} as downloaded from the internet, and Office blocks macros in such files. Only the user "
                          "can lift this, if they trust the source: File Explorer > Properties > Unblock. Never remove the mark or copy the "
                          "file to get around it. Tell the user.", sprache.t("Die Arbeitsmappe stammt aus dem Internet, ihre Makros sind gesperrt"), ok=False)
    dateien: list[Path] = []
    for m in modules if isinstance(modules, list) else [modules] if modules else []:
        p = project.resolve(str(m))
        neu = sorted(x for x in p.rglob("*") if x.suffix.lower() in VBA) if p.is_dir() else [p]
        if not neu or not all(x.is_file() and x.suffix.lower() in VBA for x in neu):
            return ToolResult(f"Error: {m} is no .bas, .cls or .frm file or folder with such files.", sprache.t("Keine VBA-Datei"), ok=False)
        dateien += [x for x in neu if x not in dateien]
    if not makros and not dateien:
        return ToolResult("Error: name at least one macro.", sprache.t("Kein Makro genannt"), ok=False)
    if ask("macro", {"macros": [f"{m['name']}({', '.join(map(str, m['werte']))})"[:300] for m in makros],
                     "workbook": project.rel(mappe) if mappe else "", "modules": [project.rel(p) for p in dateien],
                     "buttons": knoepfe, "timeout": sekunden}) != "ja":
        return ToolResult("The user did not allow this. Nothing was run. Go on without it and say that the macros were not tried out.",
                          sprache.t("abgelehnt"), ok=False)
    ordner = Path(tempfile.mkdtemp(prefix="aica-makro-"))
    try:
        (ordner / "vba").mkdir()
        module = [vba_modul(p, ordner / "vba") for p in dateien]
        kopie = ""
        if mappe:
            kopie = str(ordner / mappe.name)
            shutil.copyfile(mappe, kopie)
        t0 = time.time()
        e = lauf({"programm": "Excel", "mappe": kopie, "ziel": str(ordner / "Mappe.xlsm"), "module": module, "makros": makros, "lesen": lesen},
                 sekunden, knoepfe, halt)
    finally:
        shutil.rmtree(ordner, ignore_errors=True)
    text, ok, kurz = bericht(e, sekunden)
    return ToolResult(f"[Excel, {time.time() - t0:.0f} s]\n{text}", kurz, ok=ok, detail=text)
