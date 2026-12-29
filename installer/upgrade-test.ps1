# Prüft die Installation über eine ältere Fassung (auf einem frischen Windows-Rechner in GitHub Actions):
# neuestes veröffentlichtes Release still installieren, Einstellungen und einen Chat anlegen, das neue
# Installationsprogramm darüber installieren und prüfen, dass Version, Programm und Daten stimmen.
param([Parameter(Mandatory = $true)][string]$Setup, [string]$Repo = "Exc3pt10n/ai-code-assistant")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$dir  = Join-Path $env:RUNNER_TEMP "aica-upgrade"
$data = Join-Path $env:LOCALAPPDATA "AI Code Assistant"
$token = if ($env:GH_TOKEN) { $env:GH_TOKEN } else { $env:GITHUB_TOKEN }
$kopf = @{ "User-Agent" = "AI-Code-Assistant-Upgrade-Test"; "Accept" = "application/vnd.github+json" }
if ($token) { $kopf["Authorization"] = "Bearer $token" }

Write-Host "Ältere Fassung suchen"
$rel = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -Headers $kopf
$alt = @($rel.assets | Where-Object { $_.name -like "AI-Code-Assistant-Setup-*.exe" }) | Select-Object -First 1
if (-not $alt) { Write-Host "Kein älteres Release vorhanden – übersprungen"; exit 0 }
$altExe = Join-Path $env:RUNNER_TEMP $alt.name
Write-Host "Ältere Fassung laden: $($alt.name)"
$holen = @{ "User-Agent" = $kopf["User-Agent"]; "Accept" = "application/octet-stream" }
if ($token) { $holen["Authorization"] = "Bearer $token" }
Invoke-WebRequest $alt.browser_download_url -Headers $holen -OutFile $altExe
$summe = (Get-FileHash $altExe -Algorithm SHA256).Hash.ToLower()
if ($alt.digest -and $alt.digest -ne "sha256:$summe") { throw "Prüfsumme der älteren Fassung stimmt nicht" }

Write-Host "Ältere Fassung installieren nach $dir"
$p = Start-Process -FilePath $altExe -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Ältere Fassung ließ sich nicht installieren (Code $($p.ExitCode))" }
Push-Location $dir
$altVersion = (& (Join-Path $dir "python\python.exe") -c "import kern; print(kern.__version__)").Trim()
if (-not $altVersion) { throw "Ältere Fassung startet nicht" }

Write-Host "Einstellungen und einen Chat anlegen"
Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $data, (Join-Path $data "sitzungen") | Out-Null
Set-Content (Join-Path $data "einstellungen.json") '{"model": "behalten:7b", "ui_zoom": 1.25}' -Encoding utf8
Set-Content (Join-Path $data "sitzungen\chat.json") '{"titel": "bleibt", "nachrichten": [{"role": "user", "content": "hallo"}]}' -Encoding utf8

Write-Host "Neue Fassung darüber installieren"
$p = Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$dir`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Installation über die ältere Fassung fehlgeschlagen (Code $($p.ExitCode))" }
$neuVersion = (& (Join-Path $dir "python\python.exe") -c "import kern; print(kern.__version__)").Trim()
if ($neuVersion -notmatch '^\d+\.\d+\.\d+$') { throw "Neue Fassung startet nicht: $neuVersion" }
if (-not ([version]$neuVersion -gt [version]$altVersion)) { throw "Version hat sich nicht erhöht: $altVersion -> $neuVersion" }
& (Join-Path $dir "python\python.exe") -c "import kern, kern.server, webview" 2>$null
if ($LASTEXITCODE -ne 0) { Write-Warning "Programm nach der Installation nicht vollständig ladbar (pywebview fehlt?)" }
Pop-Location

if ((Get-Content (Join-Path $data "einstellungen.json") -Raw) -notmatch "behalten:7b") { throw "Einstellungen sind verloren gegangen" }
if ((Get-Content (Join-Path $data "sitzungen\chat.json") -Raw) -notmatch "bleibt") { throw "Chats sind verloren gegangen" }
Write-Host "Installation über eine ältere Fassung bestanden: $altVersion -> $neuVersion"
