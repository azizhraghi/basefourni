@echo off
chcp 65001 > nul
title Agent Audit Entreprises - Evoriel

echo.
echo  -------------------------------------------------------
echo    AGENT IA - AUDIT ENTREPRISES - EVORIEL
echo  -------------------------------------------------------
echo.

:: Verifier Python
python --version > nul 2>&1
IF %ERRORLEVEL% NEQ 0 (
    echo  [ERREUR] Python non trouve. Installation requise :
    echo  https://www.python.org/downloads/
    pause
    exit /b 1
)
FOR /F "tokens=*" %%i IN ('python --version 2^>^&1') DO SET PYVER=%%i
echo  [OK] %PYVER%

:: Se placer dans le repertoire du script
SET SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

:: Installer les dependances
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

:: Installer Playwright Chromium
echo.
echo  Verification navigateur Chromium...
python -c "from playwright.sync_api import sync_playwright; p = sync_playwright().start(); p.stop()" > nul 2>&1
python -m playwright install chromium 2>nul
echo  [OK] Navigateur pret

:: Arreter tout processus Streamlit existant (evite conflit de port)
echo  Arret des anciennes instances...
taskkill /F /IM streamlit.exe 2>nul >nul
timeout /t 1 /nobreak >nul
echo  [OK]

:: Detection auto de la derniere version (app.py en priorite, puis Vxx decroissant)
echo.
echo  Recherche de la derniere version...
SET LATEST_APP=
IF EXIST app.py SET LATEST_APP=app.py
IF NOT DEFINED LATEST_APP (
    FOR %%F IN (app_V17.py app_V16.py app_V15.py app_V14.py app_V13.py app_V12.py app_V11.py app_V10.py app_V09.py app_V08.py app_V07.py app_V06.py app_V05.py app_V04.py app_V3.py app_V2.py app_V1.py) DO (
        IF EXIST %%F IF NOT DEFINED LATEST_APP SET LATEST_APP=%%F
    )
)
IF "%LATEST_APP%"=="" (
    echo  [ERREUR] Aucun fichier app.py ou app_V*.py trouve.
    pause
    exit /b 1
)
echo  [OK] Version detectee : %LATEST_APP%

:: Lancement
echo.
echo  Lancement de l'agent Streamlit...
echo.
echo  -------------------------------------------------------
echo   URL locale : http://localhost:8501
echo  -------------------------------------------------------
echo.

:: Demarrer Streamlit en arriere-plan (ne pas bloquer le script)
start /B "" streamlit run %LATEST_APP% --server.headless false --server.port 8501 >nul 2>&1

:: Attendre que le serveur soit pret (max 30s)
echo  Attente du demarrage du serveur...
set WAIT_COUNT=0
:WAIT_LOOP
timeout /t 1 /nobreak >nul
set /a WAIT_COUNT+=1
if %WAIT_COUNT% geq 30 (
    echo  [AVERTISSEMENT] Delai depasse, ouverture du navigateur quand-meme...
    goto OPEN_BROWSER
)
powershell -Command "try { $r = Invoke-WebRequest -Uri 'http://localhost:8501' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if %ERRORLEVEL% NEQ 0 goto WAIT_LOOP

:OPEN_BROWSER
echo  Ouverture du navigateur...
start "" "http://localhost:8501"
echo.
echo  [OK] Application lancee ! Vous pouvez fermer cette console.
echo.

:: Garder la console ouverte (le processus streamlit tourne en fond)
echo  Appuyez sur Ctrl+C pour arreter l'application.
echo.
:WAIT_FOREVER
timeout /t 3600 /nobreak >nul
goto WAIT_FOREVER
