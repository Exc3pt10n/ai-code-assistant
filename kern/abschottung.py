"""Befehle unter Windows abschotten: Schreiben nur im Projekt (Sprint 21, I1 – Prototyp).

NOCH NICHT IN DIE APP EINGEBAUT. Ergebnis der Messungen und Empfehlung: docs/ABSCHOTTUNG.md.

So funktioniert es, ohne Administratorrechte und ohne Zusatzpakete:
1. Jedes Projekt bekommt eine erfundene Kennung (SID), die sonst niemand auf dem PC hat.
2. Der Projektordner erlaubt dieser Kennung das Schreiben – ein zusätzlicher Eintrag in den Zugriffsrechten.
3. Befehle laufen mit einem „schreib-beschränkten“ Token. Windows prüft beim Schreiben dann zweimal: Darf der Nutzer?
   Und darf zusätzlich die Kennung (oder „Jeder“ oder die Anmeldesitzung)? Außerhalb des Projekts scheitert die zweite
   Prüfung. Lesen wird nur einmal geprüft und geht wie bisher.
4. Alle Unterprozesse erben das Token und stecken in einem Job; mit ihm endet der ganze Prozessbaum.

Was das NICHT leistet: Lesen und Netz bleiben offen, und fremde Dienste auf dem PC können im Auftrag eines Befehls
trotzdem draußen schreiben (gemessen, siehe Doku). Es schützt vor Versehen, nicht vor gezielten Angriffen.

Die Änderungen an Zugriffsrechten stehen in <Datenordner>/abschottung/rechte.json, BEVOR sie gemacht werden.
`entfernen()` nimmt sie zurück, `aufraeumen()` holt das nach einem Absturz nach.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import broad_folder, data_dir

# Lesen, Schreiben, Ausführen, Löschen – aber nicht: Rechte ändern, Besitz übernehmen, „Unterordner und Dateien
# löschen“ (sonst ließen sich die geschützten Teile unten trotz Verbot löschen).
RECHTE = 0x1301BF
# Schreiben und Löschen, für die Verbote
VERBOT = 0x10156
LOESCHEN = 0x10000
# Bleibt auch im Projekt gesperrt: Von hier aus würden später Programme OHNE Abschottung gestartet
SCHUTZ = (".git/hooks", ".git/config", ".aica")

_JEDER = "S-1-1-0"
_LOCK = threading.RLock()


class AbschottungFehler(RuntimeError):
    """Abschottung geht hier nicht. Der Befehl wurde nicht gestartet."""


def verfuegbar() -> bool:
    return sys.platform == "win32"


# ---------- Reine Textarbeit (Kennung und Rechte-Text) ----------

def kennung(ordner) -> str:
    """Erfundene Kennung für einen Projektordner. Immer gleich für denselben Pfad: So lässt sie sich auch
    ohne gespeicherte Angaben wieder entfernen."""
    text = os.path.normcase(str(Path(ordner).resolve()))
    h = hashlib.sha256(b"AI Code Assistant Abschottung\0" + text.encode("utf-8", "surrogatepass")).digest()
    return "S-1-5-21-" + "-".join(str(int.from_bytes(h[i:i + 4], "little")) for i in range(0, 16, 4))


def _ohne(sddl: str, sid: str) -> str:
    """Rechte-Text ohne die Einträge unserer Kennung."""
    return re.sub(r"\([AD];[^()]*;;;" + re.escape(sid) + r"\)", "", sddl)


def _mit(sddl: str, eintrag: str) -> str:
    """Eintrag einfügen. Windows erwartet die Reihenfolge: eigene Verbote, eigene Erlaubnisse, geerbte Einträge."""
    kopf = re.match(r"D:[A-Z]*", sddl)
    if not kopf or "NO_ACCESS_CONTROL" in sddl:
        raise AbschottungFehler("Dieser Ordner hat keine Zugriffsrechte, die sich ergänzen lassen.")
    pos = kopf.end()
    if eintrag.startswith("(A;"):
        while True:
            m = re.match(r"\(X?D;([A-Z]*);[^()]*\)", sddl[pos:])
            if not m or "ID" in m.group(1):
                break
            pos += m.end()
    return sddl[:pos] + eintrag + sddl[pos:]


# ---------- Windows-Aufrufe ----------

class _Win:
    """Die benötigten Windows-Funktionen über ctypes (erst beim ersten Gebrauch geladen)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w = ctypes, w
        self.k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.a = a = ctypes.WinDLL("advapi32", use_last_error=True)
        P, D, H, B, S = ctypes.c_void_p, w.DWORD, w.HANDLE, w.BOOL, w.LPCWSTR
        PP, PD, PH = ctypes.POINTER(P), ctypes.POINTER(D), ctypes.POINTER(H)

        class SidAttr(ctypes.Structure):
            _fields_ = [("Sid", P), ("Attributes", D)]

        class StartupInfo(ctypes.Structure):
            _fields_ = [("cb", D), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                        ("dwX", D), ("dwY", D), ("dwXSize", D), ("dwYSize", D), ("dwXCountChars", D),
                        ("dwYCountChars", D), ("dwFillAttribute", D), ("dwFlags", D), ("wShowWindow", w.WORD),
                        ("cbReserved2", w.WORD), ("lpReserved2", P), ("hStdInput", H), ("hStdOutput", H),
                        ("hStdError", H)]

        class StartupInfoEx(ctypes.Structure):
            _fields_ = [("StartupInfo", StartupInfo), ("lpAttributeList", P)]

        class ProcessInfo(ctypes.Structure):
            _fields_ = [("hProcess", H), ("hThread", H), ("dwProcessId", D), ("dwThreadId", D)]

        class JobBasic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", D), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", D),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", D), ("SchedulingClass", D)]

        class JobExt(ctypes.Structure):
            _fields_ = [("Basic", JobBasic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        self.SidAttr, self.StartupInfo, self.StartupInfoEx = SidAttr, StartupInfo, StartupInfoEx
        self.ProcessInfo, self.JobExt = ProcessInfo, JobExt

        def sig(dll, name, res, *args):
            f = getattr(dll, name)
            f.restype, f.argtypes = res, args
        sig(k, "GetCurrentProcess", H)
        sig(k, "CloseHandle", B, H)
        sig(k, "LocalFree", P, P)
        sig(k, "ResumeThread", D, H)
        sig(k, "TerminateProcess", B, H, w.UINT)
        sig(k, "WaitForSingleObject", D, H, D)
        sig(k, "GetExitCodeProcess", B, H, PD)
        sig(k, "CreateJobObjectW", H, P, S)
        sig(k, "SetInformationJobObject", B, H, ctypes.c_int, P, D)
        sig(k, "AssignProcessToJobObject", B, H, H)
        sig(k, "TerminateJobObject", B, H, w.UINT)
        sig(k, "InitializeProcThreadAttributeList", B, P, D, D, ctypes.POINTER(ctypes.c_size_t))
        sig(k, "UpdateProcThreadAttribute", B, P, D, ctypes.c_size_t, P, ctypes.c_size_t, P, P)
        sig(k, "DeleteProcThreadAttributeList", None, P)
        sig(k, "GetVolumePathNameW", B, S, w.LPWSTR, D)
        sig(k, "GetVolumeInformationW", B, S, w.LPWSTR, D, PD, PD, PD, w.LPWSTR, D)
        sig(a, "OpenProcessToken", B, H, D, PH)
        sig(a, "GetTokenInformation", B, H, ctypes.c_int, P, D, PD)
        sig(a, "SetTokenInformation", B, H, ctypes.c_int, P, D)
        sig(a, "CreateRestrictedToken", B, H, D, D, P, D, P, D, P, PH)
        sig(a, "GetLengthSid", D, P)
        sig(a, "GetSidSubAuthority", PD, P, D)
        sig(a, "GetSidSubAuthorityCount", ctypes.POINTER(ctypes.c_ubyte), P)
        sig(a, "ConvertStringSidToSidW", B, S, PP)
        sig(a, "ConvertSidToStringSidW", B, P, PP)
        sig(a, "ConvertStringSecurityDescriptorToSecurityDescriptorW", B, S, D, PP, PD)
        sig(a, "ConvertSecurityDescriptorToStringSecurityDescriptorW", B, P, D, D, PP, PD)
        sig(a, "GetSecurityDescriptorDacl", B, P, ctypes.POINTER(B), PP, ctypes.POINTER(B))
        sig(a, "GetNamedSecurityInfoW", D, S, ctypes.c_int, D, PP, PP, PP, PP, PP)
        sig(a, "SetNamedSecurityInfoW", D, S, ctypes.c_int, D, P, P, P, P)
        sig(a, "CreateProcessAsUserW", B, H, S, w.LPWSTR, P, P, B, D, P, S, P, P)

    def fehler(self, was: str, code: int | None = None) -> AbschottungFehler:
        code = self.c.get_last_error() if code is None else code
        return AbschottungFehler(f"{was} (Windows-Fehler {code}: {self.c.FormatError(code).strip()})")

    def ok(self, ergebnis, was: str):
        if not ergebnis:
            raise self.fehler(was)
        return ergebnis

    # ---- Zugriffsrechte als Text lesen und schreiben ----
    def rechte(self, pfad) -> str:
        sd, text = self.c.c_void_p(), self.c.c_void_p()
        r = self.a.GetNamedSecurityInfoW(str(pfad), 1, 4, None, None, None, None, self.c.byref(sd))
        if r:
            raise self.fehler(f"Zugriffsrechte von {pfad} nicht lesbar", r)
        try:
            self.ok(self.a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 4, self.c.byref(text), None),
                    "Zugriffsrechte nicht lesbar")
            try:
                return self.c.wstring_at(text)
            finally:
                self.k.LocalFree(text)
        finally:
            self.k.LocalFree(sd)

    def _dacl(self, sddl: str):
        """(Speicher zum Freigeben, Zeiger auf die Rechte-Liste)"""
        sd, acl = self.c.c_void_p(), self.c.c_void_p()
        da, standard = self.w.BOOL(), self.w.BOOL()
        self.ok(self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, self.c.byref(sd), None),
                "Zugriffsrechte nicht verstanden")
        self.a.GetSecurityDescriptorDacl(sd, self.c.byref(da), self.c.byref(acl), self.c.byref(standard))
        return sd, acl

    def setze_rechte(self, pfad, sddl: str):
        """Rechte eines Ordners setzen; Windows gibt vererbbare Einträge an vorhandene Dateien darin weiter."""
        sd, acl = self._dacl(sddl)
        try:
            r = self.a.SetNamedSecurityInfoW(str(pfad), 1, 4, None, None, acl, None)
        finally:
            self.k.LocalFree(sd)
        if r:
            raise self.fehler(f"Zugriffsrechte von {pfad} nicht änderbar", r)

    def kennt_rechte(self, pfad) -> bool:
        """Kann das Laufwerk Zugriffsrechte speichern? (NTFS ja, FAT/exFAT auf USB-Sticks nein)"""
        root, flags = self.c.create_unicode_buffer(1024), self.w.DWORD()
        self.ok(self.k.GetVolumePathNameW(str(pfad), root, 1024), "Laufwerk nicht gefunden")
        self.ok(self.k.GetVolumeInformationW(root.value, None, 0, None, None, self.c.byref(flags), None, 0),
                "Laufwerk nicht lesbar")
        return bool(flags.value & 0x8)

    # ---- Token ----
    def _info(self, token, klasse: int):
        n = self.w.DWORD()
        self.a.GetTokenInformation(token, klasse, None, 0, self.c.byref(n))
        buf = self.c.create_string_buffer(max(1, n.value))
        self.ok(self.a.GetTokenInformation(token, klasse, buf, n, self.c.byref(n)), "Token nicht lesbar")
        return buf

    def _sid_text(self, sid) -> str:
        p = self.c.c_void_p()
        self.ok(self.a.ConvertSidToStringSidW(sid, self.c.byref(p)), "Kennung nicht lesbar")
        try:
            return self.c.wstring_at(p)
        finally:
            self.k.LocalFree(p)

    def token(self, sid: str | None, niedrig: bool = False):
        """Eingeschränkte Kopie des eigenen Tokens. `sid` = Kennung des Projekts; None = ohne Schreib-Beschränkung
        (nur für den Vergleich mit der niedrigen Integritätsstufe)."""
        c, a = self.c, self.a
        eigen, neu, frei = self.w.HANDLE(), self.w.HANDLE(), []
        # ASSIGN_PRIMARY | DUPLICATE | QUERY | ADJUST_DEFAULT
        self.ok(a.OpenProcessToken(self.k.GetCurrentProcess(), 0x1 | 0x2 | 0x8 | 0x80, c.byref(eigen)),
                "Eigenes Token nicht lesbar")
        try:
            nutzer_buf = self._info(eigen, 1)
            nutzer = self._sid_text(c.cast(nutzer_buf, c.POINTER(self.SidAttr))[0].Sid)
            gruppen = self._info(eigen, 2)
            anzahl = c.cast(gruppen, c.POINTER(self.w.DWORD))[0]
            liste = (self.SidAttr * anzahl).from_buffer(gruppen, c.alignment(self.SidAttr))
            sitzung = [self._sid_text(g.Sid) for g in liste if g.Attributes & 0xC0000000 == 0xC0000000]

            texte = [_JEDER, *sitzung[:1], sid] if sid else []
            felder = (self.SidAttr * max(1, len(texte)))()
            for feld, text in zip(felder, texte):
                p = c.c_void_p()
                self.ok(a.ConvertStringSidToSidW(text, c.byref(p)), "Kennung ungültig")
                frei.append(p)
                feld.Sid = p.value
            # DISABLE_MAX_PRIVILEGE | LUA_TOKEN (Administrator-Gruppe zählt nicht) | WRITE_RESTRICTED
            self.ok(a.CreateRestrictedToken(eigen, 0x1 | 0x4 | (0x8 if sid else 0), 0, None, 0, None, len(texte),
                                            felder if texte else None, c.byref(neu)),
                    "Eingeschränktes Token nicht möglich")
            # Neue Prozesse, Pipes usw. müssen für die Befehle selbst beschreibbar sein (sonst scheitern Unterprozesse)
            sd, acl = self._dacl(f"D:(A;;GA;;;{nutzer})(A;;GA;;;SY)" + (f"(A;;GA;;;{sid})" if sid else ""))
            frei.append(sd)
            self.ok(a.SetTokenInformation(neu, 6, c.byref(acl), c.sizeof(acl)), "Token nicht anpassbar")
            # Läuft die App als Administrator, bekommen die Befehle trotzdem nur die normale Stufe
            stufe_buf = self._info(eigen, 25)
            stufe_sid = c.cast(stufe_buf, c.POINTER(self.SidAttr))[0].Sid
            stufe = a.GetSidSubAuthority(stufe_sid, a.GetSidSubAuthorityCount(stufe_sid)[0] - 1)[0]
            ziel = 0x1000 if niedrig else 0x2000
            if stufe > ziel:
                p = c.c_void_p()
                self.ok(a.ConvertStringSidToSidW(f"S-1-16-{ziel}", c.byref(p)), "Stufe ungültig")
                frei.append(p)
                marke = self.SidAttr(p.value, 0x20)
                self.ok(a.SetTokenInformation(neu, 25, c.byref(marke), c.sizeof(marke) + a.GetLengthSid(p)),
                        "Integritätsstufe nicht änderbar")
            return neu
        except BaseException:
            if neu:
                self.k.CloseHandle(neu)
            raise
        finally:
            for p in frei:
                self.k.LocalFree(p)
            self.k.CloseHandle(eigen)

    def job(self):
        """Job, mit dem alle Prozesse darin enden – auch wenn die App selbst abstürzt."""
        j = self.w.HANDLE(self.ok(self.k.CreateJobObjectW(None, None), "Job nicht möglich"))
        info = self.JobExt()
        info.Basic.LimitFlags = 0x2000                       # KILL_ON_JOB_CLOSE
        self.ok(self.k.SetInformationJobObject(j, 9, self.c.byref(info), self.c.sizeof(info)), "Job nicht einstellbar")
        # Kein Zugriff auf fremde Fenster, kein Abmelden/Herunterfahren, keine System- und Bildschirmeinstellungen
        ui = self.w.DWORD(0x1 | 0x8 | 0x10 | 0x80)
        self.ok(self.k.SetInformationJobObject(j, 4, self.c.byref(ui), self.c.sizeof(ui)), "Job nicht einstellbar")
        return j


_win: _Win | None = None


def _w() -> _Win:
    global _win
    if not verfuegbar():
        raise AbschottungFehler("Die Abschottung gibt es nur unter Windows.")
    with _LOCK:
        if _win is None:
            _win = _Win()
        return _win


# ---------- Prozess ----------

class Prozess:
    """Abgeschotteter Prozess. Bietet die Teile von subprocess.Popen, die tools.py und programme.py benutzen."""

    def __init__(self, befehl: str | list[str], cwd, env: dict, sid: str | None, stdin=subprocess.DEVNULL,
                 niedrig: bool = False):
        import msvcrt
        x = _w()
        c, k = x.c, x.k
        self.args, self.returncode, self.stdin, self.stdout = befehl, None, None, None
        self._h = self._job = None
        if isinstance(befehl, str):                          # wie Popen(shell=True)
            zeile = f'{env.get("COMSPEC") or os.environ.get("COMSPEC", "cmd.exe")} /c "{befehl}"'
        else:
            zeile = subprocess.list2cmdline(befehl)
        aus_lesen, aus_schreiben = os.pipe()
        ein_schreiben = None
        if stdin == subprocess.PIPE:
            ein_lesen, ein_schreiben = os.pipe()
        else:
            ein_lesen = os.open(os.devnull, os.O_RDONLY)
        eigene = [aus_lesen] + ([ein_schreiben] if ein_schreiben is not None else [])
        token = attr = None
        pi = x.ProcessInfo()
        try:
            h_aus, h_ein = msvcrt.get_osfhandle(aus_schreiben), msvcrt.get_osfhandle(ein_lesen)
            for h in (h_aus, h_ein):
                os.set_handle_inheritable(h, True)
            # Nur genau diese beiden Verbindungen vererben, nichts anderes aus der App
            n = c.c_size_t()
            k.InitializeProcThreadAttributeList(None, 1, 0, c.byref(n))
            attr = c.create_string_buffer(n.value)
            x.ok(k.InitializeProcThreadAttributeList(attr, 1, 0, c.byref(n)), "Start nicht vorbereitet")
            erben = (x.w.HANDLE * 2)(h_aus, h_ein)
            x.ok(k.UpdateProcThreadAttribute(attr, 0, 0x20002, erben, c.sizeof(erben), None, None),
                 "Start nicht vorbereitet")
            si = x.StartupInfoEx()
            si.StartupInfo.cb = c.sizeof(si)
            si.StartupInfo.dwFlags = 0x100 | (0x1 if isinstance(befehl, str) else 0)   # Ein-/Ausgabe; Shell versteckt
            si.StartupInfo.hStdInput, si.StartupInfo.hStdOutput, si.StartupInfo.hStdError = h_ein, h_aus, h_aus
            si.lpAttributeList = c.cast(attr, c.c_void_p)
            block = c.create_unicode_buffer(
                "".join(f"{n}={v}\0" for n, v in sorted(env.items(), key=lambda e: e[0].upper())) + "\0")
            token = x.token(sid, niedrig)
            self._job = x.job()
            # angehalten | eigene Gruppe | Umgebung in Unicode | erweiterte Startangaben | kein Konsolenfenster
            flags = 0x4 | 0x200 | 0x400 | 0x80000 | 0x08000000
            if not x.a.CreateProcessAsUserW(token, None, c.create_unicode_buffer(zeile), None, None, True, flags,
                                            block, str(cwd), c.byref(si), c.byref(pi)):
                raise x.fehler("Befehl ließ sich nicht abgeschottet starten")
            self._h, self.pid = pi.hProcess, pi.dwProcessId
            # Erst in den Job, dann loslaufen: So entkommt kein Unterprozess
            if not k.AssignProcessToJobObject(self._job, pi.hProcess):
                err = x.fehler("Befehl ließ sich nicht überwachen")
                k.TerminateProcess(pi.hProcess, 1)
                raise err
            k.ResumeThread(pi.hThread)
        except BaseException:
            for fd in eigene:
                os.close(fd)
            self._schliessen()
            raise
        finally:
            os.close(aus_schreiben)
            os.close(ein_lesen)
            if pi.hThread:
                k.CloseHandle(pi.hThread)
            if token:
                k.CloseHandle(token)
            if attr is not None:
                k.DeleteProcThreadAttributeList(attr)
        self.stdout = os.fdopen(aus_lesen, "rb")
        if ein_schreiben is not None:
            self.stdin = os.fdopen(ein_schreiben, "wb")

    def _schliessen(self):
        for name in ("_h", "_job"):
            h = getattr(self, name, None)
            if h:
                setattr(self, name, None)
                _w().k.CloseHandle(h)

    def poll(self) -> int | None:
        if self.returncode is None and self._h and _w().k.WaitForSingleObject(self._h, 0) == 0:
            code = _w().w.DWORD()
            _w().k.GetExitCodeProcess(self._h, _w().c.byref(code))
            self.returncode = code.value
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None and self._h:
            ms = 0xFFFFFFFF if timeout is None else max(0, int(timeout * 1000))
            if _w().k.WaitForSingleObject(self._h, ms) != 0:
                raise subprocess.TimeoutExpired(self.args, timeout)
        return self.poll()

    def kill(self):
        """Den ganzen Prozessbaum beenden – auch Unterprozesse, deren Elternprozess schon weg ist."""
        if self._job:
            _w().k.TerminateJobObject(self._job, 1)

    terminate = kill

    def __del__(self):
        try:
            self._schliessen()                               # schließt den Job und beendet damit übrige Prozesse
        except Exception:  # noqa: BLE001 – beim Aufräumen nichts mehr melden
            pass


# ---------- Buchführung über geänderte Rechte ----------

def _ablage(daten=None) -> Path:
    p = Path(daten or data_dir()) / "abschottung"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _liste(daten=None) -> list[dict]:
    try:
        d = json.loads((_ablage(daten) / "rechte.json").read_text(encoding="utf-8"))
        return [e for e in d if isinstance(e, dict) and e.get("pfad") and e.get("sid")]
    except (OSError, ValueError, TypeError):
        return []


def _speichern(eintraege: list[dict], daten=None):
    ziel = _ablage(daten) / "rechte.json"
    neu = ziel.with_suffix(".neu")
    neu.write_text(json.dumps(eintraege, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(neu, ziel)


def _zuruecknehmen(eintraege: list[dict], daten=None) -> list[str]:
    """Nur unsere eigenen Einträge herausnehmen (nicht die alten Rechte zurückschreiben: Der Nutzer könnte
    sie inzwischen geändert haben). Liefert Fehlertexte; was nicht klappt, bleibt in der Liste stehen."""
    fehler = []
    # erst die Teile im Projekt, dann den Projektordner selbst
    for e in sorted(eintraege, key=lambda e: -len(e["pfad"])):
        try:
            if os.path.lexists(e["pfad"]):
                alt = _w().rechte(e["pfad"])
                neu = _ohne(alt, e["sid"])
                if neu != alt:
                    _w().setze_rechte(e["pfad"], neu)
        except AbschottungFehler as err:
            fehler.append(str(err))
            continue
        _speichern([o for o in _liste(daten) if (o["pfad"], o["sid"]) != (e["pfad"], e["sid"])], daten)
    return fehler


def aufraeumen(daten=None) -> list[str]:
    """Nach einem Absturz: alle noch verzeichneten Rechte-Änderungen zurücknehmen."""
    with _LOCK:
        return _zuruecknehmen(_liste(daten), daten)


# ---------- Abschottung eines Projekts ----------

class Abschottung:
    def __init__(self, projekt, daten=None, schutz=SCHUTZ):
        self.projekt = Path(projekt).resolve()
        self.daten = daten
        self.schutz = tuple(schutz)
        self.sid = kennung(self.projekt)
        self.ordner = _ablage(daten) / self.sid.rsplit("-", 1)[-1]     # Temp-Ordner und Zwischenspeicher
        self.temp = self.ordner / "temp"
        self.speicher = self.ordner / "speicher"

    def _pruefen(self):
        breit = broad_folder(self.projekt)
        if breit or self.projekt in Path.home().resolve().parents:
            raise AbschottungFehler(f"Zu allgemeiner Ordner ({breit or self.projekt}): Schreibrechte für "
                                    "den ganzen Ordner wären kein Schutz mehr.")
        if not self.projekt.is_dir():
            raise AbschottungFehler(f"Ordner {self.projekt} gibt es nicht.")
        if not _w().kennt_rechte(self.projekt):
            raise AbschottungFehler("Das Laufwerk kennt keine Zugriffsrechte (z. B. FAT oder exFAT).")

    def _eintragen(self, pfad: Path, eintrag: str) -> bool:
        """Einen Rechte-Eintrag setzen, falls er noch fehlt. Vorher in die Liste schreiben."""
        alt = _w().rechte(pfad)
        # genau dieser Eintrag schon da? Windows schreibt Zahlen selbst um, darum Art und Kennung vergleichen
        art = eintrag[1]
        if re.search(r"\(" + art + r";(?:(?!ID)[A-Z]{2})*;[^()]*;;;" + re.escape(self.sid) + r"\)", alt):
            return False
        liste = _liste(self.daten)
        if not any((e["pfad"], e["sid"]) == (str(pfad), self.sid) for e in liste):
            liste.append({"pfad": str(pfad), "sid": self.sid, "seit": time.strftime("%Y-%m-%d %H:%M:%S"),
                          "vorher": alt})
            _speichern(liste, self.daten)
        _w().setze_rechte(pfad, _mit(alt, eintrag))
        return True

    def einrichten(self) -> bool:
        """Schreibrechte für die Projekt-Kennung eintragen; True, wenn etwas geändert wurde. Vor jedem Befehl
        aufrufen: Ist alles schon eingetragen, werden nur wenige Rechte gelesen."""
        with _LOCK:
            self._pruefen()
            for p in (self.temp, self.speicher):
                p.mkdir(parents=True, exist_ok=True)
            neu = False
            # Verbote zuerst, damit nie ein ungeschützter Moment entsteht
            for rel in self.schutz:
                p = self.projekt / rel
                if p.is_symlink() or not p.exists():
                    continue
                erbe = "OICI" if p.is_dir() else ""
                neu |= self._eintragen(p, f"(D;{erbe};{VERBOT:#x};;;{self.sid})")
                eltern = p.parent
                if eltern != self.projekt:                   # .git selbst nicht umbenennen oder löschen
                    neu |= self._eintragen(eltern, f"(D;;{LOESCHEN:#x};;;{self.sid})")
            for p in (self.ordner, self.projekt):
                neu |= self._eintragen(p, f"(A;OICI;{RECHTE:#x};;;{self.sid})")
            return neu

    def umgebung(self, env: dict | None = None, zwischenspeicher: bool = True) -> dict:
        """Temp-Ordner und (falls gewünscht) die Paket-Zwischenspeicher in den beschreibbaren Ordner umlenken."""
        env = dict(os.environ if env is None else env)

        def setze(**kw):
            for n, v in kw.items():
                for alt in [a for a in env if a.upper() == n.upper()]:
                    del env[alt]
                env[n] = str(v)
        setze(TEMP=self.temp, TMP=self.temp, TMPDIR=self.temp)
        if zwischenspeicher:
            s = self.speicher
            setze(PIP_CACHE_DIR=s / "pip", PYTHONUSERBASE=s / "python", UV_CACHE_DIR=s / "uv",
                  npm_config_cache=s / "npm", npm_config_prefix=s / "npm-global", YARN_CACHE_FOLDER=s / "yarn",
                  NUGET_PACKAGES=s / "nuget", NUGET_HTTP_CACHE_PATH=s / "nuget-http", DOTNET_CLI_HOME=s / "dotnet",
                  COMPOSER_HOME=s / "composer", COMPOSER_CACHE_DIR=s / "composer-cache")
        # Kein Weitergeben von Arbeit an Hintergrunddienste, die nach dem Befehl weiterlaufen
        setze(MSBUILDDISABLENODEREUSE="1", DOTNET_CLI_USE_MSBUILD_SERVER="0", UseSharedCompilation="false")
        return env

    def starten(self, befehl: str | list[str], env: dict | None = None, cwd=None, stdin=subprocess.DEVNULL) -> Prozess:
        self.einrichten()
        return Prozess(befehl, cwd or self.projekt, self.umgebung() if env is None else env, self.sid, stdin)

    def entfernen(self, ordner_loeschen: bool = True) -> list[str]:
        """Alle Rechte-Einträge dieses Projekts zurücknehmen, Temp-Ordner und Zwischenspeicher löschen."""
        with _LOCK:
            fehler = _zuruecknehmen([e for e in _liste(self.daten) if e["sid"] == self.sid], self.daten)
            if ordner_loeschen:
                shutil.rmtree(self.ordner, ignore_errors=True)
            return fehler
