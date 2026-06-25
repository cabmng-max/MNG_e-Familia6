@echo off
REM ============================================================
REM  MNG e-Familia - Build profil TUNISIE (Konnect/Flouci/D17)
REM  - Force PAYMENT_PROFILE = "TN" dans main.py (via set_profile.ps1)
REM  - Lance build.bat (compilation Nuitka)
REM  - Renomme le resultat en MNG_e-Familia_TN.exe
REM  - Genere l'installateur NSIS : MNG_eFamilia_Setup_TN.exe
REM ============================================================

cd /d "%~dp0"

echo ============================================================
echo   Build profil TUNISIE (paiement local Konnect/Flouci/D17)
echo ============================================================
echo.

REM --- Verifier la presence des fichiers requis ---
if not exist "%~dp0main.py" (
    echo [ERREUR] main.py introuvable a cote de ce .bat.
    goto :fin
)
if not exist "%~dp0set_profile.ps1" (
    echo [ERREUR] set_profile.ps1 introuvable a cote de ce .bat.
    goto :fin
)
if not exist "%~dp0build.bat" (
    echo [ERREUR] build.bat introuvable a cote de ce .bat.
    goto :fin
)

REM --- Forcer le profil TN dans main.py ---
echo Reglage du profil de paiement : TN...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0set_profile.ps1" -Profile TN
if errorlevel 1 (
    echo [ERREUR] Impossible de regler le profil dans main.py.
    goto :fin
)

REM --- Compiler via build.bat ---
echo.
echo Lancement de la compilation...
call "%~dp0build.bat"
if errorlevel 1 (
    echo [ERREUR] La compilation a echoue.
    goto :fin
)

REM --- Renommer l'exe avec le suffixe du profil ---
if exist "%~dp0MNG_e-Familia.exe" (
    if exist "%~dp0MNG_e-Familia_TN.exe" del /f /q "%~dp0MNG_e-Familia_TN.exe" 2>nul
    ren "%~dp0MNG_e-Familia.exe" "MNG_e-Familia_TN.exe"
    echo.
    echo ============================================================
    echo   OK : MNG_e-Familia_TN.exe   ^(paiement Tunisie^)
    echo ============================================================
) else (
    echo [ATTENTION] MNG_e-Familia.exe introuvable apres compilation.
    goto :fin
)

REM --- Creer l'installateur NSIS (profil TN) ---
echo.
echo Creation de l'installateur NSIS ^(profil TN^)...
if not exist "%~dp0MNG_eFamilia_Setup.nsi" (
    echo [ATTENTION] MNG_eFamilia_Setup.nsi introuvable a cote de ce .bat - installateur non genere.
    goto :fin
)
if not exist "C:\Program Files (x86)\NSIS\makensis.exe" (
    echo [ATTENTION] NSIS introuvable ^(C:\Program Files ^(x86^)\NSIS\makensis.exe^) - installateur non genere.
    goto :fin
)
"C:\Program Files (x86)\NSIS\makensis.exe" /DPROFILE=TN /DAPPVERSION=%VERSION% "%~dp0MNG_eFamilia_Setup.nsi"
if errorlevel 1 (
    echo [ERREUR] NSIS - creation de l'installateur echouee.
    goto :fin
)

echo.
echo ============================================================
echo   OK : MNG_eFamilia_Setup_TN.exe   ^(installateur Tunisie^)
echo ============================================================

:fin
echo.
pause
