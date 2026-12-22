# Prüft das fertige Installationsprogramm auf einem Windows-Rechner (in GitHub Actions):
# still installieren, Programm starten und abfragen, wieder deinstallieren.
param([Parameter(Mandatory = $true)][string]$Setup)
$ErrorActionPreference = "Stop"

$dir  = Join-Path $env:RUNNER_TEMP "aica-test"
$data = Join-Path $env:RUNNER_TEMP "aica-data"

Write-Host "Installieren nach $dir"
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installation fehlgeschlagen (Code $($p.ExitCode))" }
$exe = Join-Path $dir "python\AI Code Assistant.exe"
if (-not (Test-Path $exe)) { throw "Programmdatei fehlt: $exe" }
$lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\AI Code Assistant.lnk"
if (-not (Test-Path $lnk)) { throw "Startmenü-Eintrag fehlt" }

Write-Host "Module laden (Programm, Fenster-Bibliothek, Verschlüsselung)"
$py = Join-Path $dir "python\python.exe"
& $py -c "import kern, kern.server, webview, ssl; print('Version', kern.__version__)"
if ($LASTEXITCODE) { throw "Import im installierten Programm fehlgeschlagen" }
# Natives Fenster braucht pythonnet/.NET; fehlt es, nutzt das Programm Edge im App-Modus.
& $py -c "import clr; print('pythonnet ok')"
if ($LASTEXITCODE) { Write-Warning "pythonnet nicht ladbar – Programm nutzt dann Edge im App-Modus" }

Write-Host "Server starten und abfragen"
$env:KERN_HOME = $data
$srv = Start-Process -FilePath $exe -ArgumentList "-m", "kern", "--headless", "--port", "8799" -WorkingDirectory $dir -PassThru
if (-not (Test-Path (Join-Path $dir "kern\ui\index.html"))) { throw "Oberfläche fehlt" }
# Die Startseite selbst gibt es nur mit Zugang, den nur das eigene Fenster kennt
$ok = $false
for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
  Start-Sleep -Milliseconds 500
  try {
    $r = Invoke-WebRequest "http://127.0.0.1:8799/app.js" -UseBasicParsing -TimeoutSec 3
    $ok = ($r.StatusCode -eq 200 -and $r.Content -match "kern-token")
  } catch { }
}
Stop-Process -Id $srv.Id -Force -ErrorAction SilentlyContinue
if (-not $ok) { throw "Das installierte Programm antwortet nicht" }

Write-Host "Deinstallieren"
Start-Sleep -Seconds 2
$un = Join-Path $dir "unins000.exe"
$p = Start-Process -FilePath $un -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
Start-Sleep -Seconds 3
if (Test-Path (Join-Path $dir "kern")) { throw "Deinstallation unvollständig" }
if (Test-Path $lnk) { throw "Startmenü-Eintrag nach Deinstallation noch vorhanden" }
Write-Host "Installer-Test bestanden."
