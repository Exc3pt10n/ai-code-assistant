"""Texterkennung (OCR) für Bilder – für Modelle, die keine Bilder sehen können.

Windows 10/11: die eingebaute Texterkennung von Windows (Windows.Media.Ocr, dieselbe wie im Snipping Tool),
ohne Zusatzinstallation, über Windows PowerShell 5.1. Andere Systeme: Tesseract, falls installiert.
Das Bild verlässt den Rechner dabei nie.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

TIMEOUT = 45
MAX_CHARS = 20000

# Windows PowerShell 5.1 kann WinRT-Klassen direkt laden (PowerShell 7 nicht). Asynchrone WinRT-Aufrufe
# werden über AsTask() in .NET-Tasks verwandelt. Der Bildpfad kommt über eine Umgebungsvariable, damit
# Sonderzeichen im Pfad nie als Befehl gelesen werden.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) {
  $task = $asTaskGeneric.MakeGenericMethod($t).Invoke($null, @($op))
  $task.Wait(-1) | Out-Null
  $task.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { Write-Output '__NO_ENGINE__'; exit 0 }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:KERN_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
# Kleine Bilder vergrößern: Die Erkennung liest Satzzeichen wie _ deutlich zuverlässiger bei größerer Schrift.
$w = $decoder.PixelWidth; $h = $decoder.PixelHeight
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$scale = [Math]::Min(3.0, [Math]::Min($max / $w, $max / $h))
if ($w -ge 1800 -or $scale -lt 1.5) { $scale = 1.0 } elseif ($scale -gt 2.5) { $scale = 2.5 }
$transform = New-Object Windows.Graphics.Imaging.BitmapTransform
$transform.ScaledWidth = [uint32]($w * $scale); $transform.ScaledHeight = [uint32]($h * $scale)
$transform.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Fant
$bitmap = Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
  [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $transform,
  [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
  [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $result.Lines) { Write-Output $line.Text }
"""


def _windows_ps() -> str | None:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    p = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    return str(p) if p.exists() else shutil.which("powershell.exe")


def _run(cmd: list[str], env: dict | None = None) -> tuple[int, str]:
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT, env=env, creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return r.returncode, r.stdout.decode("utf-8", errors="replace")


def engine() -> str | None:
    """Welche Texterkennung verfügbar ist: "windows", "tesseract" oder None."""
    if os.name == "nt" and _windows_ps():
        return "windows"
    if shutil.which("tesseract"):
        return "tesseract"
    return None


def extract(image: Path) -> str | None:
    """Erkannter Text (Zeilen) oder None, wenn keine Texterkennung verfügbar ist oder sie scheitert."""
    which = engine()
    if which == "windows":
        env = {**os.environ, "KERN_OCR_IMAGE": str(Path(image).resolve())}
        code, out = _run([_windows_ps(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                          "-Command", _PS_SCRIPT], env)
        if code != 0 or "__NO_ENGINE__" in out:
            return None
    elif which == "tesseract":
        code, listing = _run(["tesseract", "--list-langs"])
        have = set(listing.split())
        langs = "+".join(x for x in ("deu", "eng") if x in have) or "eng"
        code, out = _run(["tesseract", str(image), "-", "-l", langs])
        if code != 0:
            return None
    else:
        return None
    lines = [ln.rstrip() for ln in out.replace("\r\n", "\n").split("\n")]
    text = "\n".join(ln for ln in lines if ln.strip()).strip()
    return text[:MAX_CHARS]
