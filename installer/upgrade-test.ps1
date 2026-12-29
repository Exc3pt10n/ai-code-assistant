# Prüft auf einem Windows-Rechner (in GitHub Actions), ob sich das Installationsprogramm sicher über eine vorhandene Fassung legt:
# über die älteste veröffentlichte Version, aus der laufenden App heraus, bei gesperrten Dateien und nach einem Abbruch.
param([Parameter(Mandatory = $true)][string]$Setup, [string]$Repo = $env:GITHUB_REPOSITORY)
$ErrorActionPreference = "Stop"

$Setup = (Resolve-Path $Setup).Path
$dir   = Join-Path $env:RUNNER_TEMP "aica über alt"          # Leerzeichen und Umlaut wie in echten Benutzerordnern
$daten = Join-Path $env:RUNNER_TEMP "aica-upgrade-daten"
$py    = Join-Path $dir "python\python.exe"
$merker = Join-Path $dir "python\alt.txt"                    # liegt nur in der alten Fassung
$env:KERN_HOME = $daten

$log = Join-Path $env:RUNNER_TEMP "aica-installation.log"
function Install([string]$Programm) {
  (Start-Process -FilePath $Programm -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"", "/LOG=`"$log`"" -Wait -PassThru).ExitCode
}
function Get-Version {
  $v = & $py -c "import kern, kern.server, webview, sqlglot, pyodbc; print(kern.__version__)"
  if ($LASTEXITCODE) { throw "Das installierte Programm startet nicht" }
  $v
}
function Assert-Aufgeraeumt {
  $rest = Get-ChildItem $dir -Directory | Where-Object { $_.Name -match '\.(alt|weg)$' }
  if ($rest) { throw "Übrig geblieben: $($rest.Name)" }
}
function Assert-Daten {
  if ((Get-Content "$daten\settings.json" -Raw) -notmatch "behalten:7b") { throw "Einstellungen verloren" }
  if ((Get-Content "$daten\sessions\probe.json" -Raw) -notmatch "bleibt") { throw "Chat verloren" }
}

$neu = [regex]::Match($Setup, '(\d+\.\d+\.\d+)\.exe$').Groups[1].Value
Write-Host "Älteste veröffentlichte Version installieren"
$tag = gh release list --repo $Repo --exclude-drafts --exclude-pre-releases --limit 50 --json tagName --jq '.[].tagName' |
  Sort-Object { [version]$_.TrimStart("v") } | Select-Object -First 1
gh release download $tag --repo $Repo --pattern "AI-Code-Assistant-Setup-*.exe" --dir "$env:RUNNER_TEMP\alt"
if ($LASTEXITCODE) { throw "Ältere Version ließ sich nicht laden" }
if (Install (Get-ChildItem "$env:RUNNER_TEMP\alt\*.exe").FullName) { throw "Ältere Version ließ sich nicht installieren" }
$alt = & $py -c "import kern, sys; print(kern.__version__, 'mit Python', sys.version.split()[0])"
Set-Content $merker "alt"
New-Item -ItemType Directory -Force "$daten\sessions" | Out-Null
Set-Content "$daten\settings.json" '{"model": "behalten:7b", "auto_update": false}'
Set-Content "$daten\sessions\probe.json" '{"titel": "bleibt"}'

Write-Host "1. Neue Version über $alt"
if (Install $Setup) { Get-Content $log -Tail 40; throw "Installation über $alt fehlgeschlagen" }
if ((Get-Version) -ne $neu) { throw "Falsche Version: $(Get-Version) statt $neu" }
$python = Select-String -Path "$PSScriptRoot\build.ps1" -Pattern '^\$PyVersion = "(.+)"' | ForEach-Object { $_.Matches[0].Groups[1].Value }
if ((& $py -c "import sys; print(sys.version.split()[0])") -ne $python) { throw "Python wurde nicht ausgetauscht" }
if ($off = & $py -c "from kern import updater; print(*updater.fehlt())") { throw "Der Updater vermisst noch: $off" }
if (Test-Path $merker) { throw "Dateien der alten Fassung sind noch da" }
Assert-Aufgeraeumt; Assert-Daten

Write-Host "2. Aus der laufenden App heraus: warten, installieren, neu starten"
Set-Content $merker "alt"
New-Item -ItemType Directory -Force "$daten\update" | Out-Null
Copy-Item $Setup "$daten\update\setup.exe"
# Der Aufruf der App; danach läuft sie noch fünf Sekunden und hält ihren Ordner fest
& $py -c "import sys, time, pathlib; from kern import updater; updater.installer_starten(pathlib.Path(sys.argv[1]), sys.argv[2]); time.sleep(5)" "$daten\update\setup.exe" $neu
if ($LASTEXITCODE) { throw "Start des Installationsprogramms fehlgeschlagen" }
$app = $null
for ($i = 0; $i -lt 90 -and -not ($app -and -not (Test-Path "$daten\update")); $i++) {
  Start-Sleep -Seconds 1
  $app = Get-Process "AI Code Assistant" -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $dir "python\AI Code Assistant.exe") }
}
if (-not $app -or (Test-Path "$daten\update")) {
  Get-Content "$daten\update\installation.log" -Tail 60 -ErrorAction SilentlyContinue
  throw "Die App kam nach der Installation nicht zurück"
}
if (Test-Path $merker) { throw "Aus der App heraus wurde nichts ausgetauscht" }
Assert-Daten

Write-Host "3. App läuft noch: nichts ändert sich"
Set-Content $merker "alt"
if (-not (Install $Setup)) { throw "Trotz laufender App installiert" }
if (-not (Test-Path $merker)) { throw "Die laufende Fassung wurde angefasst" }
$app | Stop-Process -Force
Start-Sleep -Seconds 3
Assert-Aufgeraeumt
if ((Get-Version) -ne $neu) { throw "Die bisherige Fassung läuft nicht mehr" }

Write-Host "4. Fehler mitten in der Installation: die alte Fassung kommt zurück"
$sperre = [IO.File]::Open((Join-Path $dir "THIRD-PARTY-NOTICES.md"), "Open", "Read", "None")
try { $code = Install $Setup } finally { $sperre.Close() }
if (-not $code) { throw "Trotz gesperrter Datei als gelungen gemeldet" }
if (-not (Test-Path $merker)) { throw "Die alte Fassung kam nicht zurück" }
Assert-Aufgeraeumt
if ((Get-Version) -ne $neu) { throw "Die bisherige Fassung läuft nicht mehr" }

Write-Host "5. Rechner ging mittendrin aus: der nächste Versuch gelingt"
Rename-Item (Join-Path $dir "python") "python.alt"
New-Item -ItemType Directory (Join-Path $dir "python") | Out-Null
Set-Content (Join-Path $dir "python\halb.txt") "halb"
if (Install $Setup) { Get-Content $log -Tail 40; throw "Installation nach einem Abbruch fehlgeschlagen" }
if ((Get-Version) -ne $neu -or (Test-Path (Join-Path $dir "python\halb.txt")) -or (Test-Path $merker)) { throw "Reste der abgebrochenen Installation" }
Assert-Aufgeraeumt; Assert-Daten

Start-Process -FilePath (Join-Path $dir "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
$global:LASTEXITCODE = 0
Write-Host "Installation über eine vorhandene Fassung bestanden: $alt -> $neu"
