"""Befehle unter Windows abschotten: Schreiben nur im Projekt (Sprint 21, I1).

In der App eine Option, anfangs aus (Einstellung „sandbox“). Messungen und Grenzen: docs/ABSCHOTTUNG.md.
Benutzt wird sie in tools.py für run_command und start_program; am Ende jedes Auftrags ruft der Agent `freigeben`.

So funktioniert es, ohne Administratorrechte und ohne Zusatzpakete:
1. Befehle laufen mit einem Token der Integritätsstufe „niedrig“. Windows verbietet ihnen damit jede Änderung an allem,
   was „mittel“ ist – und das ist alles, was keine eigene Markierung hat. Lesen geht wie bisher.
2. Der Projektordner, ein eigener Temp-Ordner und eigene Paket-Zwischenspeicher bekommen die Markierung „niedrig“.
   Nur dort (und an den wenigen Orten, die Windows selbst so markiert, z. B. AppData\\LocalLow) geht Schreiben.
3. Alle Unterprozesse erben das Token und stecken in einem Job; mit ihm endet der ganze Prozessbaum.

Was das NICHT leistet: Lesen und Netz bleiben offen. Grenzen und Messwerte stehen in der Doku. Es schützt vor
Versehen und ist kein Versprechen gegen gezielte Angriffe.

Die Markierungen stehen in <Datenordner>/abschottung/rechte.json, BEVOR sie gesetzt werden. `entfernen()` nimmt sie
zurück, `aufraeumen()` holt das nach einem Absturz nach.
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

NIEDRIG, MITTEL = "LW", "ME"
# Bleibt auch im Projekt „mittel“: Von hier aus würden später Programme OHNE Abschottung gestartet
SCHUTZ = (".git/hooks", ".git/config", ".aica")

_JEDER = "S-1-1-0"
_LOCK = threading.RLock()


class AbschottungFehler(RuntimeError):
    """Abschottung geht hier nicht. Der Befehl wurde nicht gestartet."""


def verfuegbar() -> bool:
    return sys.platform == "win32"


def _eigene_marke(sddl: str) -> str | None:
    """Stufe aus dem Rechte-Text, falls sie direkt am Ordner hängt (geerbte zählen nicht)."""
    m = re.search(r"\(ML;([A-Z]*);[^;]*;;;(\w+)\)", sddl)
    return m.group(2) if m and "ID" not in m.group(1) else None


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
        sig(a, "GetSecurityDescriptorSacl", B, P, ctypes.POINTER(B), PP, ctypes.POINTER(B))
        sig(a, "InitializeAcl", B, P, D, D)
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

    # ---- Zugriffsrechte und Markierung als Text lesen und schreiben ----
    def rechte(self, pfad) -> str:
        sd, text = self.c.c_void_p(), self.c.c_void_p()
        r = self.a.GetNamedSecurityInfoW(str(pfad), 1, 0x14, None, None, None, None, self.c.byref(sd))
        if r:
            raise self.fehler(f"Zugriffsrechte von {pfad} nicht lesbar", r)
        try:
            self.ok(self.a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 0x14, self.c.byref(text), None),
                    "Zugriffsrechte nicht lesbar")
            try:
                return self.c.wstring_at(text)
            finally:
                self.k.LocalFree(text)
        finally:
            self.k.LocalFree(sd)

    def _acl(self, sddl: str, lesen):
        """(Speicher zum Freigeben, Zeiger auf die Liste)"""
        sd, acl = self.c.c_void_p(), self.c.c_void_p()
        da, standard = self.w.BOOL(), self.w.BOOL()
        self.ok(self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, self.c.byref(sd), None),
                "Zugriffsrechte nicht verstanden")
        lesen(sd, self.c.byref(da), self.c.byref(acl), self.c.byref(standard))
        return sd, acl

    def markiere(self, pfad, stufe: str | None):
        """Markierung setzen (None = entfernen). Windows gibt sie an vorhandene Dateien im Ordner weiter; die
        übrigen Zugriffsrechte bleiben unberührt."""
        if stufe:
            erbe = "OICI" if os.path.isdir(pfad) else ""
            sd, acl = self._acl(f"S:(ML;{erbe};NW;;;{stufe})", self.a.GetSecurityDescriptorSacl)
        else:
            sd, acl = None, self.c.create_string_buffer(8)       # leere Liste
            self.ok(self.a.InitializeAcl(acl, 8, 2), "Markierung nicht entfernbar")
        try:
            r = self.a.SetNamedSecurityInfoW(str(pfad), 1, 0x10, None, None, None, acl)
        finally:
            if sd:
                self.k.LocalFree(sd)
        if r:
            raise self.fehler(f"Markierung von {pfad} nicht änderbar", r)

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

    def token(self, vergleich_sid: str | None = None):
        """Eingeschränkte Kopie des eigenen Tokens mit Stufe „niedrig“.
        `vergleich_sid` baut stattdessen das „schreib-beschränkte“ Token nach (der ältere Weg von Codex). Es dient nur
        dem Vergleich in tests/abschottung_messen.py und wurde nach den Messungen verworfen."""
        sid = vergleich_sid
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
            sd, acl = self._acl(f"D:(A;;GA;;;{nutzer})(A;;GA;;;SY)" + (f"(A;;GA;;;{sid})" if sid else ""),
                                a.GetSecurityDescriptorDacl)
            frei.append(sd)
            self.ok(a.SetTokenInformation(neu, 6, c.byref(acl), c.sizeof(acl)), "Token nicht anpassbar")
            # 0x1000 = niedrig, 0x2000 = mittel (normale Programme)
            stufe_buf = self._info(eigen, 25)
            stufe_sid = c.cast(stufe_buf, c.POINTER(self.SidAttr))[0].Sid
            stufe = a.GetSidSubAuthority(stufe_sid, a.GetSidSubAuthorityCount(stufe_sid)[0] - 1)[0]
            ziel = 0x2000 if sid else 0x1000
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

    def __init__(self, befehl: str | list[str], cwd, env: dict, stdin=subprocess.DEVNULL,
                 vergleich_sid: str | None = None):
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
            token = x.token(vergleich_sid)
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
    beendet_baum = True                                      # Kennzeichen für kill_tree in tools.py und programme.py

    def __del__(self):
        try:
            self._schliessen()                               # schließt den Job und beendet damit übrige Prozesse
        except Exception:  # noqa: BLE001 – beim Aufräumen nichts mehr melden
            pass


# ---------- Buchführung über Markierungen ----------

def _ablage(daten=None) -> Path:
    p = Path(daten or data_dir()) / "abschottung"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _liste(daten=None) -> list[dict]:
    try:
        d = json.loads((_ablage(daten) / "rechte.json").read_text(encoding="utf-8"))
        return [e for e in d if isinstance(e, dict) and e.get("pfad") and e.get("projekt")]
    except (OSError, ValueError, TypeError):
        return []


def _speichern(eintraege: list[dict], daten=None):
    ziel = _ablage(daten) / "rechte.json"
    neu = ziel.with_suffix(".neu")
    neu.write_text(json.dumps(eintraege, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(neu, ziel)


def _zuruecknehmen(eintraege: list[dict], daten=None) -> list[str]:
    """Markierungen auf den alten Stand setzen. Liefert Fehlertexte; was nicht klappt, bleibt in der Liste stehen."""
    fehler = []
    # erst die Teile im Projekt, dann den Projektordner selbst
    for e in sorted(eintraege, key=lambda e: -len(e["pfad"])):
        try:
            if os.path.lexists(e["pfad"]) and _eigene_marke(_w().rechte(e["pfad"])) != e.get("vorher"):
                _w().markiere(e["pfad"], e.get("vorher"))
        except AbschottungFehler as err:
            fehler.append(str(err))
            continue
        _speichern([o for o in _liste(daten) if o["pfad"] != e["pfad"]], daten)
    return fehler


def aufraeumen(daten=None) -> list[str]:
    """Nach einem Absturz: alle noch verzeichneten Markierungen zurücknehmen."""
    with _LOCK:
        return _zuruecknehmen(_liste(daten), daten)


# ---------- Abschottung eines Projekts ----------

class Abschottung:
    def __init__(self, projekt, daten=None, schutz=SCHUTZ):
        self.projekt = Path(projekt).resolve()
        self.daten = daten
        self.schutz = tuple(schutz)
        name = hashlib.sha256(os.path.normcase(str(self.projekt)).encode("utf-8", "surrogatepass")).hexdigest()[:12]
        self.ordner = _ablage(daten) / name                  # Temp-Ordner und Zwischenspeicher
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

    def _markieren(self, pfad: Path, stufe: str) -> bool:
        """Markierung setzen, falls sie noch fehlt. Vorher in die Liste schreiben."""
        alt = _eigene_marke(_w().rechte(pfad))
        if alt == stufe:
            return False
        liste = _liste(self.daten)
        if not any(e["pfad"] == str(pfad) for e in liste):
            liste.append({"pfad": str(pfad), "projekt": str(self.projekt), "vorher": alt,
                          "seit": time.strftime("%Y-%m-%d %H:%M:%S")})
            _speichern(liste, self.daten)
        _w().markiere(pfad, stufe)
        return True

    def einrichten(self) -> bool:
        """Markierungen setzen; True, wenn etwas geändert wurde. Vor jedem Befehl aufrufen: Ist alles schon
        eingetragen, werden nur wenige Rechte gelesen."""
        with _LOCK:
            self._pruefen()
            for p in (self.temp, self.speicher):
                p.mkdir(parents=True, exist_ok=True)
            neu = False
            # Schutz zuerst, damit nie ein ungeschützter Moment entsteht
            for rel in self.schutz:
                p = self.projekt / rel
                if p.exists() and not p.is_symlink():
                    neu |= self._markieren(p, MITTEL)
            for p in (self.ordner, self.projekt):
                neu |= self._markieren(p, NIEDRIG)
            return neu

    def umgebung(self, env: dict | None = None, zwischenspeicher: bool = True) -> dict:
        """Temp-Ordner und (falls gewünscht) die Paket-Zwischenspeicher in den beschreibbaren Ordner umlenken."""
        env = dict(os.environ if env is None else env)

        def setze(**kw):
            for n, v in kw.items():
                for alt in [a for a in env if a.upper() == n.upper()]:
                    del env[alt]
                env[n] = str(v)
        if "PYTHONPYCACHEPREFIX" in env:              # der allgemeine Temp-Ordner ist für den Befehl gesperrt
            setze(PYTHONPYCACHEPREFIX=self.temp / "pyc")
        setze(TEMP=self.temp, TMP=self.temp, TMPDIR=self.temp)
        if zwischenspeicher:
            s = self.speicher
            setze(PIP_CACHE_DIR=s / "pip", PYTHONUSERBASE=s / "python", UV_CACHE_DIR=s / "uv",
                  npm_config_cache=s / "npm", YARN_CACHE_FOLDER=s / "yarn",
                  NUGET_PACKAGES=s / "nuget", NUGET_HTTP_CACHE_PATH=s / "nuget-http", DOTNET_CLI_HOME=s / "dotnet",
                  COMPOSER_HOME=s / "composer", COMPOSER_CACHE_DIR=s / "composer-cache")
        # Kein Weitergeben von Arbeit an Hintergrunddienste, die nach dem Befehl weiterlaufen
        setze(MSBUILDDISABLENODEREUSE="1", DOTNET_CLI_USE_MSBUILD_SERVER="0", UseSharedCompilation="false")
        return env

    def starten(self, befehl: str | list[str], env: dict | None = None, cwd=None, stdin=subprocess.DEVNULL) -> Prozess:
        self.einrichten()
        return Prozess(befehl, cwd or self.projekt, self.umgebung() if env is None else env, stdin)

    def entfernen(self, ordner_loeschen: bool = True) -> list[str]:
        """Alle Markierungen dieses Projekts zurücknehmen, Temp-Ordner und Zwischenspeicher löschen."""
        with _LOCK:
            fehler = _zuruecknehmen([e for e in _liste(self.daten) if e["projekt"] == str(self.projekt)], self.daten)
            if ordner_loeschen:
                shutil.rmtree(self.ordner, ignore_errors=True)
            return fehler


# ---------- Für die App ----------

_AKTIV: dict[str, Abschottung] = {}
_GESPERRT = re.compile(r"access is denied|zugriff verweigert|permission denied|permissionerror|\bEPERM\b|\bEACCES\b|"
                       r"0xC0000022|UnauthorizedAccessException|is denied\.", re.I)
# Einträge in .git/config, über die git (auch das der App) später selbst Programme startet
_GIT_STARTET = re.compile(r"(?im)^\s*(?:hookspath|fsmonitor|sshcommand|pager|editor|askpass|helper|textconv|clean|smudge|"
                          r"process|external|command|driver|path)\s*=.*$|^\s*\[(?:alias|include)[^\]]*\]")


def gesperrt(ausgabe: str) -> bool:
    """Sieht die Ausgabe eines gescheiterten Befehls danach aus, dass ihm ein Zugriff verweigert wurde?"""
    return bool(_GESPERRT.search(ausgabe or ""))


def verlinkt(projekt: Path) -> str | None:
    """Erste fest verlinkte Datei (Hardlink, z. B. von pnpm oder uv): Ihr Original draußen würde mit beschreibbar."""
    for d, dirs, files in os.walk(projekt):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))
                   and not getattr(os.path, "isjunction", lambda p: False)(os.path.join(d, x))]
        for f in files:
            p = os.path.join(d, f)
            try:
                if os.lstat(p).st_nlink > 1:
                    return os.path.relpath(p, projekt)
            except OSError:
                pass
    return None


def fuer(projekt) -> Abschottung:
    """Abschottung dieses Projekts für den laufenden Auftrag (AbschottungFehler, wenn es hier nicht geht)."""
    key = os.path.normcase(str(Path(projekt).resolve()))
    with _LOCK:
        a = _AKTIV.get(key)
        if a is None:
            a = Abschottung(projekt)
            datei = verlinkt(a.projekt)
            if datei:
                raise AbschottungFehler(f"{datei} ist fest mit einer Datei außerhalb verknüpft (z. B. von pnpm oder uv) – "
                                        "die wäre dann nicht geschützt.")
            _AKTIV[key] = a
        return a


def freigeben(projekt) -> list[str]:
    """Auftrag zu Ende: Markierungen zurücknehmen, Zwischenspeicher behalten. → Fehlertexte"""
    with _LOCK:
        a = _AKTIV.pop(os.path.normcase(str(Path(projekt).resolve())), None)
        return a.entfernen(ordner_loeschen=False) if a else []


def git_stand(projekt) -> str:
    """Was git später ohne Abschottung starten würde (Hooks und Einträge in .git/config) als Vergleichswert."""
    g = Path(projekt) / ".git"
    h = hashlib.sha256()
    try:
        h.update("\n".join(_GIT_STARTET.findall((g / "config").read_text(encoding="utf-8", errors="replace"))).encode())
    except OSError:
        pass
    try:
        for f in sorted((g / "hooks").iterdir()):
            if f.is_file() and not f.name.endswith(".sample"):
                h.update(f.name.encode("utf-8", "replace") + b"\0" + f.read_bytes() + b"\0")
    except OSError:
        pass
    return h.hexdigest()
