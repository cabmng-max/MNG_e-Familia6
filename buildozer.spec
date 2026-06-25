[app]

# ─────────────────────────────────────────────────────────────────
# Identité de l'application
# ─────────────────────────────────────────────────────────────────
title           = MNG e-Familia
package.name    = mngefamilia
package.domain  = org.mng

# Version — à incrémenter à chaque release
version         = 1.0
# Code interne Google Play (entier croissant obligatoire)
android.numeric_version = 1

# ─────────────────────────────────────────────────────────────────
# Fichiers de l'application
# ─────────────────────────────────────────────────────────────────
# Dossier source (là où sont MB_*.py)
source.dir      = .

# Fichier principal lancé par Kivy
source.main      = MB_main.py

# Inclure TOUS les fichiers Python MB_* + la base de données
source.include_exts = py,png,jpg,jpeg,webp,db,kv,ttf

# Inclure explicitement les modules locaux
source.include_patterns = MB_db.py,MB_stats.py,MB_arbre.py,MB_main.py

# Exclure les fichiers inutiles (réduit la taille de l'APK)
source.exclude_patterns = __pycache__/*,*.pyc,*.pyo,*.spec,*.bat

# ─────────────────────────────────────────────────────────────────
# Dépendances Python (pip)
# ─────────────────────────────────────────────────────────────────
	requirements = python3,kivy


# openpyxl uniquement si tu veux export/import Excel sur mobile


# ─────────────────────────────────────────────────────────────────
# Android — cible et permissions
# ─────────────────────────────────────────────────────────────────
# SDK cible recommandé (Google Play exige >= 33 depuis août 2024)
android.api              = 34
android.minapi           = 24
android.ndk              = 25b
android.sdk              = 34

# Architecture(s) : arm64-v8a couvre 95 % des appareils modernes
android.archs            = arm64-v8a

# Permissions nécessaires
android.permissions = \
    INTERNET,\
    READ_EXTERNAL_STORAGE,\
    WRITE_EXTERNAL_STORAGE,\
    READ_MEDIA_IMAGES

# Accès au stockage (Android 11+)
android.allow_backup        = True
android.manage_space        = False
android.wakelock            = False

# ─────────────────────────────────────────────────────────────────
# Interface Android
# ─────────────────────────────────────────────────────────────────
# Orientation portrait uniquement (smartphone)
orientation             = portrait

# Plein écran (masque la barre de statut Android)
fullscreen              = 0

# Couleur de fond au démarrage (hex)
android.window_soft_input_mode = adjustResize

# Icône et splash screen (placer les fichiers dans le dossier source)
# icon.filename       = icon.png
# presplash.filename  = splash.png
# presplash.lottie_file = splash.json

# ─────────────────────────────────────────────────────────────────
# Build
# ─────────────────────────────────────────────────────────────────
# Mode debug (pour tester) ou release (pour distribuer)
# Lancer : buildozer android debug
#       ou buildozer android release
android.release_artifact = apk

# Gradle version compatible avec le NDK choisi
# android.gradle_dependencies =

# Java version
android.add_compile_options = "sourceCompatibility = JavaVersion.VERSION_11"

# Garder les logs Kivy dans l'APK debug
log_level = 2

# ─────────────────────────────────────────────────────────────────
# iOS (non ciblé pour l'instant)
# ─────────────────────────────────────────────────────────────────
# ios.kivy_ios_url = https://github.com/kivy/kivy-ios
# ios.kivy_ios_branch = master

# ─────────────────────────────────────────────────────────────────
# Buildozer interne
# ─────────────────────────────────────────────────────────────────
[buildozer]
# Dossier de travail buildozer (temporaire, peut être supprimé)
buildozer_dir = .buildozer

# Niveau de log : 0=erreur, 1=info, 2=debug
log_level = 2
warn_on_root = 1
android.ndk_api          = 21
