; ============================================================
; MNG_eFamilia_Setup.nsi
; Installateur NSIS pour MNG e-Familia (Cabinet MNG)
;
; Ce script est PARAMETRE par le profil de paiement (TN / INTL).
; Il est appele automatiquement par build_TN.bat et build_INTL.bat
; via la ligne de commande NSIS, exemple :
;
;     makensis /DPROFILE=TN   MNG_eFamilia_Setup.nsi
;     makensis /DPROFILE=INTL MNG_eFamilia_Setup.nsi
;
; Resultat :
;     MNG_eFamilia_Setup_TN.exe
;     MNG_eFamilia_Setup_INTL.exe
;
; PREREQUIS (a placer a cote de ce .nsi avant compilation) :
;     - MNG_e-Familia_TN.exe  ou  MNG_e-Familia_INTL.exe (genere par build.bat)
;     - installer_sidebar.bmp (image laterale Bienvenue/Fin, 164x314)
;
; NOTE ICONE : aucun fichier .ico separe n'est requis. Les raccourcis et
; l'entree "Ajout/Suppression de programmes" reprennent l'icone deja
; integree dans l'exe (Nuitka embarque generalement une icone si elle a
; ete fournie a la compilation). Si l'exe n'a pas d'icone propre, Windows
; affichera l'icone generique .exe par defaut - ce n'est pas bloquant.
; ============================================================

!ifndef PROFILE
  !define PROFILE "TN"
!endif

; Version transmise depuis build_TN.bat / build_INTL.bat via /DAPPVERSION=...
; (synchronisee avec la variable VERSION de build.bat). Valeur par defaut
; ci-dessous si le script est compile manuellement sans ce parametre.
!ifndef APPVERSION
  !define APPVERSION "1.0"
!endif

!define APPNAME    "MNG e-Familia"
!define COMPANY    "Cabinet MNG"
!define EXEFILE    "MNG_e-Familia_${PROFILE}.exe"

Name "${APPNAME} (${PROFILE})"
OutFile "MNG_eFamilia_Setup_${PROFILE}.exe"
InstallDir "$PROGRAMFILES\${APPNAME}"
InstallDirRegKey HKLM "Software\${COMPANY}\${APPNAME}_${PROFILE}" "InstallDir"
RequestExecutionLevel admin
Unicode true

; ---- Interface moderne (Modern UI 2) ----
!include "MUI2.nsh"

!define MUI_ABORTWARNING
; Pas de MUI_ICON / MUI_UNICON : l'installateur utilise l'icone par defaut
; de NSIS (aucun fichier .ico requis). Pour personnaliser plus tard,
; ajoute un .ico et decommente les 2 lignes ci-dessous :
; !define MUI_ICON   "icone.ico"
; !define MUI_UNICON "icone.ico"

; Image laterale (pages Bienvenue + Fin), 164x314, format BMP requis par NSIS.
; Doit se trouver a cote de ce .nsi avant compilation.
!define MUI_WELCOMEFINISHPAGE_BITMAP   "installer_sidebar.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "installer_sidebar.bmp"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES

; ---- Page de fin : case "Lancer l'application" + case "Creer un raccourci Bureau" ----
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXEFILE}"
!define MUI_FINISHPAGE_RUN_TEXT "Lancer ${APPNAME} (${PROFILE})"

; On reutilise le slot "Afficher le readme" de la page de fin pour proposer
; la creation du raccourci Bureau (case a cocher, cochee par defaut).
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Creer un raccourci sur le Bureau"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION CreerRaccourciBureau

!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "French"

; ============================================================
; Fonction appelee par la case "Creer un raccourci sur le Bureau"
; de la page de fin (cochee = appelee a la fermeture de l'installateur)
; ============================================================
Function CreerRaccourciBureau
    CreateShortcut "$DESKTOP\${APPNAME} (${PROFILE}).lnk" "$INSTDIR\${EXEFILE}" "" "$INSTDIR\${EXEFILE}" 0
FunctionEnd

; ============================================================
; Section d'installation
; ============================================================
Section "Installation" SEC01
    SetOutPath "$INSTDIR"
    File "${EXEFILE}"

    ; Raccourci Menu Demarrer (toujours cree)
    ; Le raccourci Bureau est desormais optionnel : voir CreerRaccourciBureau,
    ; appelee depuis la case a cocher de la page de fin.
    ; (l'icone vient directement de l'exe : index 0 = icone principale embarquee)
    CreateDirectory "$SMPROGRAMS\${APPNAME}"
    CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME} (${PROFILE}).lnk" "$INSTDIR\${EXEFILE}" "" "$INSTDIR\${EXEFILE}" 0

    ; Desinstalleur
    WriteUninstaller "$INSTDIR\Uninstall_${PROFILE}.exe"

    ; Entree "Ajout/Suppression de programmes"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}" "DisplayName"     "${APPNAME} (${PROFILE})"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}" "UninstallString" "$INSTDIR\Uninstall_${PROFILE}.exe"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}" "DisplayIcon"     "$INSTDIR\${EXEFILE}"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}" "Publisher"       "${COMPANY}"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}" "DisplayVersion"  "${APPVERSION}"
    WriteRegStr HKLM "Software\${COMPANY}\${APPNAME}_${PROFILE}" "InstallDir" "$INSTDIR"
SectionEnd

; ============================================================
; Section de desinstallation
; ============================================================
Section "Uninstall"
    Delete "$INSTDIR\${EXEFILE}"
    Delete "$INSTDIR\Uninstall_${PROFILE}.exe"
    Delete "$SMPROGRAMS\${APPNAME}\${APPNAME} (${PROFILE}).lnk"
    RMDir  "$SMPROGRAMS\${APPNAME}"
    Delete "$DESKTOP\${APPNAME} (${PROFILE}).lnk"
    RMDir  "$INSTDIR"
    DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}_${PROFILE}"
    DeleteRegKey HKLM "Software\${COMPANY}\${APPNAME}_${PROFILE}"
SectionEnd
