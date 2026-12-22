# Baut das Windows-Installationsprogramm.
#   .\installer\build.ps1 -Version 0.1.5
# Ergebnis: dist\AI-Code-Assistant-Setup-<Version>.exe
#
# Ablauf: eingebettetes Python (python.org) + pywebview + Programmcode in build\app sammeln,
# eigene Programmdatei mit Symbol erzeugen, dann mit Inno Setup verpacken.
# Voraussetzung auf dem Bau-Rechner: Python 3.12 (für pip) und Inno Setup 6 (wird sonst per choco geholt).
param([Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$PyVersion = "3.12.10"
$root  = Split-Path $PSScriptRoot -Parent
$build = Join-Path $root "build"
$app   = Join-Path $build "app"
$py    = Join-Path $app "python"

Remove-Item $build -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $py | Out-Null

Write-Host "1/5 Eingebettetes Python $PyVersion"
Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile "$build\python.zip"
Expand-Archive "$build\python.zip" $py
# ._pth-Datei: Programmordner (..) und site-packages in den Suchpfad, "import site" aktivieren
$pth = Get-ChildItem $py -Filter "python*._pth" | Select-Object -First 1
$lines = Get-Content $pth.FullName | Where-Object { $_ -notmatch "import site" -and $_.Trim() -ne "" }
$lines += "Lib\site-packages", "..", "import site"
Set-Content $pth.FullName -Value $lines -Encoding ascii

Write-Host "2/5 Abhängigkeiten (pywebview)"
python -m pip install --disable-pip-version-check --no-compile --target "$py\Lib\site-packages" -r "$root\requirements.txt"
if ($LASTEXITCODE) { throw "pip install fehlgeschlagen" }
# Im eingebetteten Python müssen die Pakete wirklich starten (fehlende DLL fällt sonst erst beim Nutzer auf)
& "$py\python.exe" -c "import pyodbc, sqlglot, sqlite3; print('pyodbc', pyodbc.version, pyodbc.__file__, pyodbc.drivers())"
if ($LASTEXITCODE) { throw "Pakete starten im eingebetteten Python nicht" }

Write-Host "3/5 Programmcode"
Copy-Item "$root\kern" "$app\kern" -Recurse
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Copy-Item "$PSScriptRoot\app.ico" $app
Copy-Item "$PSScriptRoot\aica.cmd" $app          # Aufruf ohne Oberfläche (für Skripte)
Copy-Item "$root\LICENSE", "$root\THIRD-PARTY-NOTICES.md", "$root\CHANGELOG.md" $app

Write-Host "4/5 Programmdatei mit eigenem Namen und Symbol"
# Ohne diesen Schritt zeigen Taskleiste und Task-Manager "pythonw" mit Python-Symbol.
Copy-Item "$py\pythonw.exe" "$py\AI Code Assistant.exe"
Invoke-WebRequest "https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe" -OutFile "$build\rcedit.exe"
& "$build\rcedit.exe" "$py\AI Code Assistant.exe" --set-icon "$PSScriptRoot\app.ico" `
  --set-version-string "FileDescription" "AI Code Assistant" --set-version-string "ProductName" "AI Code Assistant" `
  --set-file-version $Version --set-product-version $Version
if ($LASTEXITCODE) { throw "rcedit fehlgeschlagen" }

Write-Host "5/5 Installationsprogramm (Inno Setup)"
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
  choco install innosetup -y --no-progress | Out-Null
}
& $iscc "/DAppVersion=$Version" "$PSScriptRoot\setup.iss"
if ($LASTEXITCODE) { throw "Inno Setup fehlgeschlagen" }
Write-Host "Fertig: dist\AI-Code-Assistant-Setup-$Version.exe"
