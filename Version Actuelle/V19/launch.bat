@echo off
chcp 65001 > nul
title Agent Audit Entreprises - Evoriel

echo.
echo  -------------------------------------------------------
echo    AGENT IA - AUDIT ENTREPRISES - EVORIEL
echo  -------------------------------------------------------
echo.

python --version > nul 2>&1
IF %ERRORLEVEL% NEQ 0 (
    echo  [ERREUR] Python non trouve. Installation requise :
    echo  https://www.python.org/downloads/
    pause
    exit /b 1
)
FOR /F "tokens=*" %%i IN ('python --version 2^>^&1') DO SET PYVER=%%i
echo  [OK] %PYVER%

cd /d "%~dp0"

echo.
echo  Installation des bibliotheques Python...
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements.txt --quiet
IF %ERRORLEVEL% NEQ 0 (
    echo  [ERREUR] Echec installation dependances.
    pause
    exit /b 1
)
echo  [OK] Bibliotheques installees

echo.
echo  Verification navigateur Chromium...
python -c "from playwright.sync_api import sync_playwright; p = sync_playwright().start(); p.stop()" >nul 2>&1
python -m playwright install chromium >nul 2>&1
echo  [OK] Navigateur pret

echo.
echo  -------------------------------------------------------
echo   URL locale : http://localhost:8501
echo  -------------------------------------------------------
echo.

:: Delegate to PowerShell script for launch and monitoring
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch.ps1"

echo.
echo  Appuyez sur Ctrl+C pour arreter l'application.
echo.

:WAIT_FOREVER
ping -n 3600 localhost >nul
goto WAIT_FOREVER
