@rem Aufruf ohne Oberflaeche, z. B.: aica.cmd -p "Pruefe das Projekt" --project C:\Pfad --format json
@setlocal DisableDelayedExpansion
@rem Programme nie aus dem Ordner des Aufrufers starten; er bleibt aber das Projekt, wenn --project fehlt
@set "NoDefaultCurrentDirectoryInExePath=1"
@call :ordner
@"%AICA_ORDNER%python\python.exe" -m kern %*
@exit /b %errorlevel%
:ordner
@rem %~dp0 stimmt nur hier drin immer, auch wenn "aica.cmd" in Anfuehrungszeichen ueber den Suchpfad aufgerufen wurde
@set "AICA_ORDNER=%~dp0"
@exit /b 0
