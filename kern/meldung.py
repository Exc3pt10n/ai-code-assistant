"""G6: Windows-Meldung, wenn ein Auftrag fertig ist oder eine Rückfrage wartet.

Nur, wenn das Fenster im Hintergrund ist, und nur unter Windows 10/11 – überall sonst passiert nichts. Ohne
Zusatzpakete: über Windows PowerShell 5.1 wie die Texterkennung (ocr.py). In der Meldung steht außer dem Anlass
nur der kurze Titel des Chats, nie Inhalt aus Projekt, Code oder Fehlertexten.
"""
from __future__ import annotations

import os
import subprocess
import threading

from . import protokoll, sprache

APP_ID = "AICodeAssistant.App"
TIMEOUT = 30
MAX_TITEL = 80

FERTIG = "Auftrag fertig"
FEHLER = "Auftrag mit Fehler beendet"
FRAGE = "Eine Rückfrage wartet auf dich"
REIHE = "Warteschlange abgearbeitet"
HALT = "Warteschlange angehalten"

# Texte kommen über Umgebungsvariablen und CreateTextNode: Sonderzeichen werden nie als Befehl oder XML gelesen.
# Der feste Tag ersetzt die vorige Meldung, damit sich im Info-Center nichts ansammelt.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] | Out-Null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(
  [Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$texts = $xml.GetElementsByTagName('text')
$texts.Item(0).AppendChild($xml.CreateTextNode($env:KERN_MELDUNG_KOPF)) | Out-Null
$texts.Item(1).AppendChild($xml.CreateTextNode($env:KERN_MELDUNG_TEXT)) | Out-Null
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
$toast.Tag = 'auftrag'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:KERN_MELDUNG_APP).Show($toast)
"""


def verfuegbar() -> bool:
    if os.name != "nt":
        return False
    from .ocr import _windows_ps
    return _windows_ps() is not None


def _anmelden():
    """Absender bei Windows eintragen (nur für dieses Konto) – ohne Eintrag zeigt Windows die Meldung nicht an."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "AI Code Assistant")


def _sauber(text: str) -> str:
    text = protokoll.redact("".join(c if c.isprintable() else " " for c in str(text or "")))
    text = " ".join(text.split())
    return text[:MAX_TITEL - 1] + "…" if len(text) > MAX_TITEL else text


def senden(kopf: str, text: str) -> bool:
    """Meldung zeigen. Klappt es nicht (Meldungen gesperrt, PowerShell eingeschränkt), steht es nur im Protokoll."""
    if not verfuegbar():
        return False
    from .ocr import _windows_ps
    env = {**os.environ, "KERN_MELDUNG_APP": APP_ID, "KERN_MELDUNG_KOPF": _sauber(kopf),
           "KERN_MELDUNG_TEXT": _sauber(text) or "AI Code Assistant"}
    try:
        _anmelden()
        r = subprocess.run([_windows_ps(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", _PS_SCRIPT], env=env, capture_output=True, timeout=TIMEOUT,
                           creationflags=0x08000000)        # CREATE_NO_WINDOW
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        protokoll.LOG.warning("Windows-Meldung nicht möglich: %s", type(e).__name__)
        return False
    if r.returncode:
        protokoll.LOG.warning("Windows-Meldung nicht möglich: %s", r.stderr.decode("utf-8", "replace").strip()[:300])
    return r.returncode == 0


def _eigenes_fenster_vorn() -> bool:
    """Gehört das Fenster im Vordergrund zu diesem Programm?"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    pid = wintypes.DWORD()
    hwnd = user32.GetForegroundWindow()
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


class Melder:
    """Entscheidet, ob ein Ereignis eine Meldung wert ist. Fehler hier dürfen nie einen Auftrag stören."""

    def __init__(self, app):
        self.app = app
        self.fenster: dict[str, bool] = {}      # Browserfenster → hat gerade den Fokus

    def fokus(self, wer: str, aktiv: bool):
        self.fenster.pop(wer, None)
        if aktiv:
            self.fenster = {**dict(list(self.fenster.items())[-20:]), wer: True}

    def im_hintergrund(self) -> bool:
        if self.app.native_window and os.name == "nt":
            return not _eigenes_fenster_vorn()
        return not self.app.bus.clients or not self.fenster

    def anlass(self, ev: dict) -> str | None:
        """Überschrift der Meldung zu einem Ereignis – oder None, wenn es keine gibt."""
        if ev.get("type") == "permission":
            return sprache.t(FRAGE)
        if ev.get("type") != "turn_end" or ev.get("stopped") or ev.get("follow"):
            return None                         # selbst gestoppt, oder es geht gleich weiter
        if any(q["status"] == "wartet" for q in self.app.queue) and not self.app.queue_paused:
            return None                         # erst melden, wenn die ganze Warteschlange fertig ist
        if ev.get("error"):
            return sprache.t(FEHLER)
        cur = self.app.queue_cur
        return sprache.t(REIHE if cur is not None and cur.get("nr", 1) > 1 else FERTIG)

    def ereignis(self, ev: dict):
        if ev.get("type") in ("permission", "turn_end"):
            kopf = self.anlass(ev)
            if kopf:
                self.melden(kopf)

    def melden(self, kopf: str, sid: str = ""):
        if self.app.settings.get("notify_done", True) is not False and verfuegbar():
            threading.Thread(target=self._los, args=(kopf, sid or self.app.session_id), daemon=True).start()

    def _los(self, kopf: str, sid: str):
        try:
            if self.im_hintergrund():
                titel = next((m.get("title") for m in self.app.sessions.list() if m.get("id") == sid), "")
                senden(kopf, titel or "")
        except Exception as e:  # noqa: BLE001 – eine fehlende Meldung ist kein Grund für einen Abbruch
            protokoll.LOG.warning("Windows-Meldung nicht möglich: %s", type(e).__name__)
