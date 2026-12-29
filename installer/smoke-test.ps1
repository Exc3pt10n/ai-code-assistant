# Prüft das fertige Installationsprogramm auf einem Windows-Rechner (in GitHub Actions):
# still installieren, Programm starten und abfragen, wieder deinstallieren.
param([Parameter(Mandatory = $true)][string]$Setup)
$ErrorActionPreference = "Stop"

$dir  = Join-Path $env:RUNNER_TEMP "aica-test"
$data = Join-Path $env:RUNNER_TEMP "aica-data"

Write-Host "Ordner mit fremden Dateien wird abgelehnt"
$voll = Join-Path $env:RUNNER_TEMP "aica-fremd"
New-Item -ItemType Directory -Force $voll | Out-Null
Set-Content (Join-Path $voll "wichtig.txt") "bleibt"
$offenerOrdner = Join-Path $env:SystemDrive "aica-offen"
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$voll`"" -Wait -PassThru
if ($p.ExitCode -eq 0 -or (Test-Path (Join-Path $voll "kern"))) { throw "In einen Ordner mit fremden Dateien installiert" }

Write-Host "Installieren nach $dir"
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installation fehlgeschlagen (Code $($p.ExitCode))" }
# Der Ordner liegt außerhalb des Benutzerordners: Andere Benutzer dürfen dort nur lesen
function Assert-NurLesen([string]$Ordner) {
  $offen = (Get-Acl $Ordner).Access | Where-Object {
    $_.AccessControlType -eq "Allow" -and
    $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -in "S-1-1-0", "S-1-5-11", "S-1-5-32-545" -and
    ($_.FileSystemRights.ToString() -match "Write|Modify|FullControl|Create|Append") }
  if ($offen) { throw "Andere Benutzer dürfen in $Ordner schreiben: $($offen | Out-String)" }
}
Assert-NurLesen $dir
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

Write-Host "Aufruf ohne Oberfläche (aus einem fremden Ordner)"
$proj = Join-Path $env:RUNNER_TEMP "aica-projekt"
New-Item -ItemType Directory -Force $proj | Out-Null
Set-Content (Join-Path $proj "a.txt") "Hallo"
Push-Location $env:RUNNER_TEMP
$cmd = Join-Path $dir "aica.cmd"
& $cmd -p "Was steht in a.txt?" --project (Join-Path $proj "fehlt")
$code = $LASTEXITCODE
if ($code -ne 2) { throw "Falscher Aufruf: Rückgabewert $code statt 2" }
# Hier läuft kein Modell-Server: erwartet wird ein lesbares Ergebnis mit Rückgabewert 1
$json = & $cmd -p "Was steht in a.txt?" --project $proj --model m:latest --format json | Out-String
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 1 -or ($json | ConvertFrom-Json).status -ne "fehler") { throw "Aufruf ohne Oberfläche: Rückgabewert $code, Ausgabe $json" }
$global:LASTEXITCODE = 0      # die 1 war gewollt und darf nicht der Rückgabewert dieses Tests werden

Write-Host "Ordner, in den alle Benutzer schreiben dürfen"
New-Item -ItemType Directory -Force $offenerOrdner | Out-Null
icacls $offenerOrdner /grant "*S-1-5-11:(OI)(CI)M" | Out-Null
# so stehen die Rechte für „Benutzer“ üblicherweise an einem Laufwerk: Dateien und Ordner anlegen, je ein eigener Eintrag
icacls $offenerOrdner /grant "*S-1-5-32-545:(CI)(AD)" | Out-Null
icacls $offenerOrdner /grant "*S-1-5-32-545:(CI)(IO)(WD)" | Out-Null
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$offenerOrdner`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installation in offenen Ordner fehlgeschlagen (Code $($p.ExitCode))" }
Assert-NurLesen $offenerOrdner
Assert-NurLesen (Join-Path $offenerOrdner "python")
& (Join-Path $offenerOrdner "python\python.exe") -c "import sys; assert sys.version_info >= (3, 14); import kern"
if ($LASTEXITCODE) { throw "Programm startet im geschützten Ordner nicht" }
$p = Start-Process -FilePath (Join-Path $offenerOrdner "unins000.exe") -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
# Beide Installationen teilen sich Startmenü und Deinstallation: die erste wieder eintragen
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Erneute Installation fehlgeschlagen (Code $($p.ExitCode))" }

Write-Host "Deinstallieren"
Start-Sleep -Seconds 2
Set-Content (Join-Path $dir "eigene-notiz.txt") "bleibt"
$un = Join-Path $dir "unins000.exe"
$p = Start-Process -FilePath $un -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
Start-Sleep -Seconds 3
if (Test-Path (Join-Path $dir "kern")) { throw "Deinstallation unvollständig" }
if (Test-Path (Join-Path $dir "python")) { throw "Deinstallation hat die Python-Laufzeit übrig gelassen" }
if (-not (Test-Path (Join-Path $dir "eigene-notiz.txt"))) { throw "Deinstallation hat eine fremde Datei gelöscht" }
if (Test-Path $lnk) { throw "Startmenü-Eintrag nach Deinstallation noch vorhanden" }
Write-Host "Installer-Test bestanden."
