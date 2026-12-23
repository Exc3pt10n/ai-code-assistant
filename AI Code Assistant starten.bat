@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python wurde nicht gefunden.
  echo Bitte Python 3.10 oder neuer installieren und dabei "Add python.exe to PATH" anhaken.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo Erster Start: AI Code Assistant wird eingerichtet. Das dauert etwa eine Minute ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Einrichtung fehlgeschlagen.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check --require-hashes -r installer\requirements-bau.lock
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check --no-build-isolation --require-hashes -r installer\start.lock
)
start "" ".venv\Scripts\pythonw.exe" -m kern
