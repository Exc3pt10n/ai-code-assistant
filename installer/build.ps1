# Baut das Windows-Installationsprogramm.
#   .\installer\build.ps1 -Version 0.1.5
# Ergebnis: dist\AI-Code-Assistant-Setup-<Version>.exe
#
# Ablauf: eingebettetes Python (python.org) + pywebview + Programmcode in build\app sammeln,
# eigene Programmdatei mit Symbol erzeugen, dann mit Inno Setup verpacken.
# Voraussetzung auf dem Bau-Rechner: Python 3.14 (für pip) und Inno Setup 6 (wird sonst geladen).
# Alles Heruntergeladene hat eine feste Fassung und wird gegen die Prüfsumme hier bzw. in requirements*.lock geprüft.
param([Parameter(Mandatory = $true)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Neue Fassung: danach „python .github/scripts/bausteine.py --liste“, bei einer neuen Reihe auch python-version in den Workflows
$PyVersion = "3.14.11"
$PySha     = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
$RceditSha = "3e7801db1a5edbec91b49a24a094aad776cb4515488ea5a4ca2289c400eade2a"
$InnoSha   = "4d11e8050b6185e0d49bd9e8cc661a7a59f44959a621d31d11033124c4e8a7b0"      # 6.7.1

function Get-Geprueft([string]$Url, [string]$Ziel, [string]$Sha256) {
  Invoke-WebRequest $Url -OutFile $Ziel
  $ist = (Get-FileHash $Ziel -Algorithm SHA256).Hash
  if ($ist -ne $Sha256) { Remove-Item $Ziel -Force; throw "Prüfsumme stimmt nicht: $Url ($ist)" }
}

$root  = Split-Path $PSScriptRoot -Parent
$build = Join-Path $root "build"
$app   = Join-Path $build "app"
$py    = Join-Path $app "python"

Remove-Item $build -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $py | Out-Null

Write-Host "1/5 Eingebettetes Python $PyVersion"
Get-Geprueft "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" "$build\python.zip" $PySha
Expand-Archive "$build\python.zip" $py
# ._pth-Datei: Programmordner (..) und site-packages in den Suchpfad, "import site" aktivieren
$pth = Get-ChildItem $py -Filter "python*._pth" | Select-Object -First 1
$lines = Get-Content $pth.FullName | Where-Object { $_ -notmatch "import site" -and $_.Trim() -ne "" }
$lines += "Lib\site-packages", "..", "import site"
Set-Content $pth.FullName -Value $lines -Encoding ascii

Write-Host "2/5 Abhängigkeiten (pywebview)"
python -m pip install --disable-pip-version-check --require-hashes -r "$PSScriptRoot\requirements-bau.lock"
if ($LASTEXITCODE) { throw "pip install (Bauwerkzeuge) fehlgeschlagen" }
python -m pip install --disable-pip-version-check --no-compile --no-build-isolation --require-hashes --only-binary=:all: --no-binary=proxy-tools `
  --target "$py\Lib\site-packages" -r "$PSScriptRoot\requirements.lock"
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
Get-Geprueft "https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe" "$build\rcedit.exe" $RceditSha
& "$build\rcedit.exe" "$py\AI Code Assistant.exe" --set-icon "$PSScriptRoot\app.ico" `
  --set-version-string "FileDescription" "AI Code Assistant" --set-version-string "ProductName" "AI Code Assistant" `
  --set-file-version $Version --set-product-version $Version
if ($LASTEXITCODE) { throw "rcedit fehlgeschlagen" }

Write-Host "5/5 Installationsprogramm (Inno Setup)"
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
  Get-Geprueft "https://github.com/jrsoftware/issrc/releases/download/is-6_7_1/innosetup-6.7.1.exe" "$build\innosetup.exe" $InnoSha
  Start-Process "$build\innosetup.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/ALLUSERS" -Wait
}
& $iscc "/DAppVersion=$Version" "$PSScriptRoot\setup.iss"
if ($LASTEXITCODE) { throw "Inno Setup fehlgeschlagen" }
Write-Host "Fertig: dist\AI-Code-Assistant-Setup-$Version.exe"
