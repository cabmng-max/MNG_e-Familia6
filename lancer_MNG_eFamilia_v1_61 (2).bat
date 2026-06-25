@echo off
title MNG e-Familia v1.61

set SCRIPT=%~dp0main.py
set CACHE=%~dp0__pycache__
set PORT=8001

if not exist "%SCRIPT%" (
    echo [ERREUR] main.py introuvable dans %~dp0
    pause
    exit /b 1
)

echo.
echo ==========================================
echo   MNG e-Familia  v1.61
echo ==========================================
echo.

echo Arret des instances precedentes sur le port %PORT%...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":%PORT% " ^| findstr LISTENING') do (
    taskkill /PID %%P /F >nul 2>&1
)
echo OK
echo.

if exist "%CACHE%" (
    rmdir /s /q "%CACHE%"
)

echo   Fichier : %SCRIPT%
echo.
echo Lancement en cours...
echo L'interface s'ouvrira dans votre navigateur.
echo Pour arreter l'application : Ctrl+C
echo.

python "%SCRIPT%"

echo.
if errorlevel 1 (
    echo [ERREUR] Verifiez que les dependances sont installees :
    echo    pip install cryptography
) else (
    echo Application arretee normalement.
)
echo.
pause
