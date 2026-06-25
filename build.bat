@echo off
REM ============================================================
REM  MNG e-Familia - Compilation Nuitka en executable Windows
REM ============================================================
REM  Produit : MNG_e-Familia.exe (dans ce meme dossier)
REM  Prerequis : pip install nuitka openpyxl cryptography
REM              + un compilateur C (Nuitka propose MinGW64 au 1er lancement)
REM ============================================================

echo.
echo ============================================================
echo   MNG e-Familia - Build Nuitka
echo ============================================================
echo.

cd /d "%~dp0"

REM --- Version unique de l'application (source de verite) ---
REM     Utilisee ici pour Nuitka (--file-version / --product-version) ET
REM     transmise a NSIS (/DAPPVERSION=...) par build_TN.bat / build_INTL.bat
REM     pour que l'exe et l'installateur affichent toujours la meme version.
set VERSION=1.58

REM --- Verifier que Python 64-bit est utilise ---
python -c "import struct; bits=struct.calcsize('P')*8; exit(0 if bits==64 else 1)" >nul 2>&1
if errorlevel 1 (
    echo [ERREUR] Python 32-bit detecte. Utilisez Python 64-bit pour compiler.
    echo Telechargez Python 64-bit sur https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python 64-bit confirme.

REM --- Verifier Nuitka ---
python -m nuitka --version >nul 2>&1
if errorlevel 1 (
    echo [ERREUR] Nuitka n'est pas installe.
    echo Lancez : pip install nuitka openpyxl cryptography
    pause
    exit /b 1
)

REM --- Fermer toute instance en cours d'execution (evite WinError 5) ---
echo Fermeture des instances en cours...
taskkill /f /im MNG_e-Familia.exe 2>nul
taskkill /f /im python.exe 2>nul
taskkill /f /im pythonw.exe 2>nul
REM Laisser le temps a Windows de liberer les verrous fichiers
timeout /t 2 /nobreak >nul

REM --- Nettoyage des anciens builds ---
echo Nettoyage des anciens builds...
if exist "main.build"          rmdir /s /q "main.build"
if exist "main.dist"           rmdir /s /q "main.dist"
if exist "main.onefile-build"  rmdir /s /q "main.onefile-build"
if exist "main.exe"            del /q "main.exe"

REM --- Supprimer l'ancien .exe (avec verification du verrou) ---
if exist "MNG_e-Familia.exe" (
    del /f /q "MNG_e-Familia.exe" 2>nul
)
if exist "MNG_e-Familia.exe" (
    echo.
    echo [ERREUR] Impossible de supprimer l'ancien MNG_e-Familia.exe.
    echo          Le fichier est encore VERROUILLE par Windows.
    echo.
    echo   Causes possibles :
    echo     - l'application est encore ouverte ^(fermez-la^)
    echo     - une fenetre Explorateur affiche/previsualise le fichier
    echo     - l'antivirus scanne le fichier
    echo.
    echo   Solutions :
    echo     1. Fermez l'application et les fenetres Explorateur
    echo     2. Ajoutez ce dossier aux exclusions de l'antivirus
    echo     3. Relancez build.bat
    echo.
    pause
    exit /b 1
)

echo.
echo Compilation en cours (peut prendre plusieurs minutes)...
echo.

REM --onefile            : un seul .exe autonome (embarque Python + dependances)
REM                        NE PAS combiner avec --standalone (redondant et source
REM                        d'incompatibilite sur Windows 11 64-bit).
REM --onefile-tempdir-spec : decompresser dans un dossier PERMANENT (cache
REM   utilisateur) au lieu de Temp. Evite que Windows/antivirus nettoie le
REM   dossier ONEFILE pendant l'execution.
REM   {CACHE_DIR} = AppData\Local de l'utilisateur.
REM --include-package    : forcer l'inclusion des dependances tierces
REM --windows-console-mode=disable : pas de fenetre console noire
REM --assume-yes-for-downloads : telecharge MinGW64 sans demander
REM --nofollow-import-to : exclure les modules NON utilises par l'app
REM   (openpyxl peut tirer pandas/numpy/pytz, mais on ne s'en sert pas).
REM   Cela allege le .exe et accelere fortement la compilation.

python -m nuitka ^
    --onefile ^
    --onefile-tempdir-spec="{CACHE_DIR}/MNG_e-Familia/{VERSION}" ^
    --include-package=openpyxl ^
    --include-package=cryptography ^
    --nofollow-import-to=pandas ^
    --nofollow-import-to=numpy ^
    --nofollow-import-to=pytz ^
    --nofollow-import-to=matplotlib ^
    --nofollow-import-to=PIL ^
    --nofollow-import-to=scipy ^
    --nofollow-import-to=tkinter ^
    --nofollow-import-to=pytest ^
    --nofollow-import-to=setuptools ^
    --windows-console-mode=disable ^
    --assume-yes-for-downloads ^
    --company-name="MNG" ^
    --product-name="MNG e-Familia" ^
    --file-version=%VERSION%.0.0 ^
    --product-version=%VERSION%.0.0 ^
    --output-filename="MNG_e-Familia.exe" ^
    main.py

if errorlevel 1 (
    echo.
    echo [ERREUR] La compilation a echoue.
    echo   Si l'erreur est "Acces refuse" / "WinError 5" :
    echo     - fermez l'application si elle tourne
    echo     - desactivez temporairement l'antivirus
    echo     - relancez build.bat
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Compilation terminee : MNG_e-Familia.exe
echo ============================================================
echo.
echo ETAPE SUIVANTE (IMPORTANTE) :
echo   La licence et l'integrite sont generees SUR LE PC FINAL,
echo   apres avoir copie le .exe. Sur ce PC :
echo.
echo       1. Lancez MNG_e-Familia.exe
echo       2. Ouvrez http://127.0.0.1:8001 dans le navigateur
echo       3. Envoyez l'empreinte affichee a l'editeur
echo       4. Collez la cle d'activation recue
echo.
pause
