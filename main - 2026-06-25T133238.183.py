# -*- coding: utf-8 -*-
"""
MNG e-Familia
Version avec interface web locale.

Lancement normal :
    python main.py

Puis l'interface s'ouvre dans le navigateur à l'adresse :
    http://127.0.0.1:8000

Tests :
    python main.py --test

Mode console de secours :
    python main.py --console

Fonctions :
- ajouter un membre depuis l'interface
- modifier un membre
- supprimer un membre
- choisir père, mère, conjoint(e)
- associer une photo par chemin de fichier
- sauvegarde SQLite
- arbre familial HTML avec scroll
- arbre Graphviz SVG si Graphviz est installé
"""

from email import policy
from email.parser import BytesParser
import hashlib
import hmac
import html
import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Sécurité encodage : sous Windows, la console/sortie peut être en CP1252,
# ce qui corrompt l'affichage des accents, de l'arabe et des emojis. On force
# l'UTF-8 quand c'est possible (sans effet néfaste sur les autres plateformes).
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def _real_executable_path() -> Path:
    """
    Chemin RÉEL de l'exécutable, robuste pour Nuitka --onefile.

    En mode onefile, le .exe se décompresse dans un dossier temporaire et
    sys.executable pointe vers un python.exe temporaire INEXISTANT comme
    fichier. Le vrai chemin du .exe lancé par l'utilisateur est exposé par :
      - la variable d'environnement NUITKA_ONEFILE_BINARY (Nuitka onefile), ou
      - sys.argv[0] (chemin du programme lancé).
    On essaie ces sources dans l'ordre et on garde le premier fichier existant.
    """
    import os
    candidates = []
    env_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
    if env_bin:
        candidates.append(Path(env_bin))
    # sys.argv[0] = le programme réellement lancé (le .exe côté utilisateur)
    if sys.argv and sys.argv[0]:
        candidates.append(Path(sys.argv[0]))
    # sys.executable en dernier recours
    candidates.append(Path(sys.executable))

    for c in candidates:
        try:
            rc = c.resolve()
            if rc.exists() and rc.is_file():
                return rc
        except (OSError, RuntimeError):
            continue
    # Si rien n'existe (cas très rare), renvoyer argv[0] non résolu
    return Path(sys.argv[0]) if (sys.argv and sys.argv[0]) else Path(sys.executable)


def _app_base_dir() -> Path:
    """
    Dossier où ranger les données (DB, licence, photos).
    - En .py : dossier du script.
    - En .exe (Nuitka/PyInstaller) : dossier de l'exécutable RÉEL.

    GARANTIE : retourne toujours un dossier EXISTANT et accessible en
    écriture. Si le chemin de l'exécutable n'est pas résoluble (cas onefile
    problématique), on se rabat sur le dossier de travail courant, puis sur
    le dossier personnel de l'utilisateur. Cela évite tout crash du type
    "No such file or directory" à la création de famille.db / photos / licence.
    """
    candidates = []
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        # 1) Le vrai .exe lancé par l'utilisateur (hors dossier Temp).
        import os
        tempdir = os.environ.get("TEMP", "") or os.environ.get("TMP", "")
        exe_candidates = []
        env_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
        if env_bin:
            exe_candidates.append(Path(env_bin))
        if sys.argv and sys.argv[0]:
            exe_candidates.append(Path(sys.argv[0]))
        for exe in exe_candidates:
            try:
                d = exe.resolve().parent
                # Rejeter le dossier temporaire onefile (éphémère) : la DB y
                # serait perdue au redémarrage.
                if tempdir and str(d).lower().startswith(tempdir.lower()):
                    continue
                if d.exists():
                    candidates.append(d)
            except Exception:
                continue
        # 2) Replis sûrs et PERSISTANTS
        try:
            candidates.append(Path.cwd())
        except Exception:
            pass
        candidates.append(Path.home() / "MNG_e-Familia")
    else:
        candidates.append(Path(__file__).resolve().parent)

    for d in candidates:
        try:
            d.mkdir(parents=True, exist_ok=True)
            testfile = d / ".write_test"
            testfile.write_text("ok", encoding="utf-8")
            testfile.unlink()
            return d
        except Exception:
            continue

    return Path(".")


_BASE_DIR = _app_base_dir()

APP_VERSION = "1.60"
# Version du FORMAT de licence. Doit être identique dans licence_admin.py.
# Une licence dont le format ne correspond pas est refusée (message clair).
LICENSE_FORMAT_VERSION = 1
DB_FILE = str(_BASE_DIR / "famille.db")
PHOTOS_DIR = _BASE_DIR / "photos"
OUTPUT_DOT = "arbre_familial.dot"
OUTPUT_SVG = "arbre_familial.svg"
HOST = "127.0.0.1"
PORT = 8001
WORKFLOW_STATE_FILE = "codex_workflow.json"

# ─────────────────────────────────────────────────────────────────────────────
# PROTECTION : Licence liée au PC + Contrôle d'intégrité
# ─────────────────────────────────────────────────────────────────────────────

LICENSE_FILE = _BASE_DIR / "mng.lic"
LICENSE_SECRET = b"MNG-eFamilia-SECRET-2026"   # HMAC : sert UNIQUEMENT au contrôle d'intégrité local
INTEGRITY_FILE = _BASE_DIR / "mng.integrity"

# ─────────────────────────────────────────────────────────────────────────────
# CLÉ PUBLIQUE de licence (Ed25519, base64).
# La clé PRIVÉE correspondante reste chez l'éditeur (jamais dans le .exe) et
# sert à générer les licences via licence_admin.py.
# Pour mettre VOTRE propre clé : lancez `python licence_admin.py --nouvelle-cle`
# puis collez ici la clé publique affichée.
# ─────────────────────────────────────────────────────────────────────────────
LICENSE_PUBLIC_KEY_B64 = "sY5UFB3tefeOWxilXOL67H8cdYmmXNYOP+9yMzHGV3s="

# ─────────────────────────────────────────────────────────────────────────────
# PROFIL DE PAIEMENT
# Définit le circuit de paiement affiché au client sur la page d'activation.
#   "TN"   -> paiement local Tunisie (Konnect / Flouci / D17...)
#   "INTL" -> paiement international (Payoneer / virement structure étrangère...)
# Cette valeur est FIGÉE à la compilation : l'éditeur produit un .exe par profil
# (voir build_TN.bat / build_INTL.bat). C'est purement informatif : la sécurité
# repose toujours sur la clé d'activation générée manuellement par l'éditeur.
#
# REMPLACEZ les deux liens ci-dessous par VOS vrais liens de paiement.
# ─────────────────────────────────────────────────────────────────────────────
PAYMENT_PROFILE = "TN"   # "TN" ou "INTL"

PAYMENT_URL_TN = "https://exemple-konnect.tn/pay/REMPLACER"      # lien de paiement Tunisie
PAYMENT_URL_INTL = "https://pay.payoneer.com/REMPLACER"          # lien de paiement Payoneer / international


def _compute_raw_fingerprint() -> str:
    """
    Calcule l'empreinte à partir du matériel. Peut varier si le matériel
    se lit mal (d'où la mise en cache dans _get_machine_fingerprint).
    """
    import platform
    parts = []

    def _run(cmd):
        try:
            kwargs = {"stderr": subprocess.DEVNULL, "timeout": 8}
            if platform.system() == "Windows":
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                kwargs["startupinfo"] = si
                kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            out = subprocess.check_output(cmd, **kwargs).decode(errors="ignore")
            return out
        except Exception:
            return ""

    if platform.system() == "Windows":
        def _ps(query):
            return _run(["powershell", "-NoProfile", "-Command", query])

        # 1) UUID de la carte mère (le plus fixe)
        board = ""
        out = _ps("(Get-CimInstance Win32_ComputerSystemProduct).UUID")
        for line in out.splitlines():
            line = line.strip()
            if line and "FFFFFFFF" not in line.upper():
                board = line
                break
        if not board:
            out = _run(["wmic", "csproduct", "get", "UUID"])
            for line in out.splitlines():
                line = line.strip()
                if line and line.upper() != "UUID" and "FFFFFFFF" not in line.upper():
                    board = line
                    break
        if board:
            parts.append("BOARD:" + board)

        # 2) Numéro de série du BIOS (fixe, lié à la machine)
        bios = ""
        out = _ps("(Get-CimInstance Win32_BIOS).SerialNumber")
        for line in out.splitlines():
            line = line.strip()
            if line:
                bios = line
                break
        if not bios:
            out = _run(["wmic", "bios", "get", "SerialNumber"])
            for line in out.splitlines():
                line = line.strip()
                if line and line.upper() != "SERIALNUMBER":
                    bios = line
                    break
        if bios:
            parts.append("BIOS:" + bios)

        # NOTE : on n'utilise PLUS le numéro de série du disque comme
        # composant, car il peut varier (disque USB branché, ordre des
        # disques). BOARD + BIOS suffisent et sont stables.
    else:
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                mid = Path(path).read_text(encoding="utf-8").strip()
                if mid:
                    parts.append("MID:" + mid)
                    break
            except Exception:
                pass

    # Nom de machine (stable, en complément)
    try:
        import socket
        host = socket.gethostname().strip()
        if host:
            parts.append("HOST:" + host)
    except Exception:
        pass

    raw = "|".join(parts)
    return raw


def _get_machine_fingerprint() -> str:
    """
    Empreinte STABLE du PC, avec mise en cache PERMANENTE.

    Stratégie anti-instabilité (cruciale) :
    1. Si un fichier 'mng.machine' existe à côté de l'app, on réutilise
       l'empreinte qu'il contient. => empreinte FIXE à vie sur ce PC.
    2. Sinon (premier lancement), on calcule l'empreinte à partir du
       matériel, on l'enregistre dans 'mng.machine', et on la renvoie.

    Ainsi, même si le matériel se lit différemment d'un lancement à l'autre
    (cas observé sur certains PC), l'empreinte ne change JAMAIS après le
    premier calcul. C'est ce qui garantit qu'une licence reste valable.
    """
    cache_file = _BASE_DIR / "mng.machine"

    # 1) Réutiliser l'empreinte déjà enregistrée
    try:
        if cache_file.exists():
            cached = cache_file.read_text(encoding="utf-8").strip()
            if len(cached) == 64 and all(c in "0123456789abcdef" for c in cached):
                return cached
    except Exception:
        pass

    # 2) Premier calcul
    raw = _compute_raw_fingerprint()
    if not raw:
        # Aucun composant matériel lisible : identifiant aléatoire unique,
        # qui sera figé par le cache ci-dessous.
        raw = "RANDOM:" + uuid.uuid4().hex
    fp = hashlib.sha256(raw.encode()).hexdigest()

    # Enregistrer pour que l'empreinte soit FIXE aux prochains lancements
    try:
        cache_file.write_text(fp, encoding="utf-8")
    except Exception:
        pass

    return fp


def _sign(data: str) -> str:
    """Signe une chaîne avec HMAC-SHA256 (utilisé pour l'intégrité locale)."""
    return hmac.new(LICENSE_SECRET, data.encode(), hashlib.sha256).hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# LICENCE Ed25519 : signée par l'éditeur, liée au PC, avec date d'expiration.
# Format d'une clé de licence (ce que le client colle) :
#   <payload_base64url>.<signature_base64url>
# où payload = JSON {"client","fingerprint","expire","version"}.
# ─────────────────────────────────────────────────────────────────────────────

def _b64url_encode(raw: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64url_decode(s: str) -> bytes:
    import base64
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _verify_license_key(key: str) -> dict:
    """
    Vérifie une clé de licence avec la clé PUBLIQUE.
    Retourne le payload (dict) si la signature est valide, sinon lève ValueError.
    Ne vérifie PAS encore l'empreinte ni l'expiration (fait par check_license).
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature
    import base64 as _b64

    key = (key or "").strip().replace("\n", "").replace(" ", "")
    if "." not in key:
        raise ValueError("Format de clé invalide.")
    payload_b64, sig_b64 = key.rsplit(".", 1)
    payload_raw = _b64url_decode(payload_b64)
    signature = _b64url_decode(sig_b64)

    pub = Ed25519PublicKey.from_public_bytes(_b64.b64decode(LICENSE_PUBLIC_KEY_B64))
    try:
        pub.verify(signature, payload_raw)
    except InvalidSignature:
        raise ValueError("Signature de licence invalide (clé non authentique).")

    return json.loads(payload_raw.decode("utf-8"))


def apply_license_key(key: str) -> tuple:
    """
    Installe une clé de licence fournie par l'éditeur.
    Vérifie signature + empreinte PC + expiration AVANT d'enregistrer.
    Retourne (True, message) si OK, (False, message d'erreur) sinon.
    """
    from datetime import date

    try:
        payload = _verify_license_key(key)
    except ValueError as e:
        return False, str(e)
    except Exception:
        return False, "Clé illisible. Vérifiez le copier-coller."

    # Format de licence : doit correspondre à la version comprise par l'app.
    fmt = payload.get("version")
    if fmt != LICENSE_FORMAT_VERSION:
        return False, (
            f"Cette clé utilise un format de licence (v{fmt}) incompatible avec "
            f"cette version de l'application (v{LICENSE_FORMAT_VERSION}). "
            "Mettez à jour l'application ou demandez une clé au bon format."
        )

    # Empreinte : la licence doit correspondre à CE PC.
    fp_current = _get_machine_fingerprint()
    if payload.get("fingerprint") != fp_current:
        return False, ("Cette clé a été émise pour un autre PC. "
                       "Vérifiez l'empreinte envoyée à l'éditeur.")

    # Expiration
    expire = payload.get("expire", "")
    try:
        if expire and date.fromisoformat(expire) < date.today():
            return False, f"Cette licence a expiré le {expire}."
    except ValueError:
        return False, "Date d'expiration illisible dans la licence."

    # Tout est bon : on enregistre la clé telle quelle.
    LICENSE_FILE.write_text(key.strip(), encoding="utf-8")
    client = payload.get("client", "")
    msg = f"Licence activée pour « {client} »"
    if expire:
        msg += f", valable jusqu'au {expire}."
    return True, msg


def check_license() -> bool:
    """
    Vérifie la licence enregistrée : signature éditeur + empreinte PC + non expirée.
    """
    from datetime import date

    if not LICENSE_FILE.exists():
        return False
    try:
        key = LICENSE_FILE.read_text(encoding="utf-8")
        payload = _verify_license_key(key)
    except Exception:
        return False

    # Format de licence
    if payload.get("version") != LICENSE_FORMAT_VERSION:
        return False

    # Empreinte de ce PC
    if payload.get("fingerprint") != _get_machine_fingerprint():
        return False

    # Expiration
    expire = payload.get("expire", "")
    if expire:
        try:
            if date.fromisoformat(expire) < date.today():
                return False
        except ValueError:
            return False

    return True


def license_info() -> dict:
    """Retourne les infos de la licence installée (client, expiration), ou {}."""
    if not LICENSE_FILE.exists():
        return {}
    try:
        return _verify_license_key(LICENSE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _is_frozen() -> bool:
    """Vrai si l'application tourne en exécutable compilé (Nuitka/PyInstaller)."""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def _integrity_target() -> Path:
    """
    Fichier à hasher pour le contrôle d'intégrité.
    - En .py (développement) : main.py lui-même.
    - En .exe (Nuitka/PyInstaller, y compris --onefile) : l'exécutable RÉEL
      lancé par l'utilisateur (pas le python.exe temporaire du dossier onefile).
    """
    if _is_frozen():
        return _real_executable_path()
    return Path(__file__)


def generate_integrity(target: Path = None) -> str:
    """
    Calcule et sauvegarde le hash SHA-256 de la cible (main.py ou .exe).

    ROBUSTE en mode compilé : si l'exécutable n'est pas lisible (cas Nuitka
    --onefile où le chemin réel n'est pas toujours accessible), on n'échoue
    PAS — on enregistre un marqueur neutre. L'activation ne doit jamais
    planter à cause de l'intégrité.
    """
    target = target or _integrity_target()
    try:
        h = hashlib.sha256(target.read_bytes()).hexdigest()
    except Exception:
        if _is_frozen():
            # En .exe : impossible de hasher le binaire -> intégrité neutre.
            # On marque "frozen" pour que check_integrity l'accepte.
            h = "frozen-no-hash"
        else:
            raise
    sig = _sign(h)
    data = {"hash": h, "signature": sig}
    INTEGRITY_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"✅ Intégrité enregistrée : {INTEGRITY_FILE}")
    return h


def check_integrity(target: Path = None) -> bool:
    """
    Vérifie que la cible n'a pas été modifiée.
    ROBUSTE : en mode compilé, si le hash enregistré est le marqueur neutre
    'frozen-no-hash' (binaire non lisible), on valide sur la seule base de la
    signature HMAC, sans relire le binaire.
    """
    target = target or _integrity_target()
    if not INTEGRITY_FILE.exists():
        return False
    try:
        data = json.loads(INTEGRITY_FILE.read_text(encoding="utf-8"))
        h_stored  = data.get("hash", "")
        sig_stored = data.get("signature", "")
        # Signature HMAC valide ?
        if not hmac.compare_digest(_sign(h_stored), sig_stored):
            return False
        # Cas binaire non hashable (onefile) : la signature suffit.
        if h_stored == "frozen-no-hash":
            return True
        # Cas normal : comparer le hash actuel du fichier.
        try:
            h_current = hashlib.sha256(target.read_bytes()).hexdigest()
        except Exception:
            # Si on ne peut plus lire la cible en .exe, ne pas bloquer.
            return True if _is_frozen() else False
        return hmac.compare_digest(h_stored, h_current)
    except Exception:
        return False


def _protection_status() -> dict:
    """
    Retourne l'état de la protection sans arrêter le programme.
    Clés : 'license_ok', 'integrity_ok', 'ok'.
    """
    lic_ok = check_license()
    integ_ok = check_integrity()
    return {
        "license_ok": lic_ok,
        "integrity_ok": integ_ok,
        "ok": lic_ok and integ_ok,
    }


# Page HTML d'activation (servie quand la licence est absente/invalide)
ACTIVATION_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title data-i18n-title="activation_title">Activation — MNG e-Familia</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:'Segoe UI',system-ui,sans-serif;
    background:linear-gradient(135deg,#1e3a5f 0%,#2d5a8a 100%);
    min-height:100vh; display:flex; align-items:center; justify-content:center; padding:20px; }}
  .card {{ background:rgba(255,255,255,.96); border-radius:20px; padding:38px 36px;
    max-width:560px; width:100%; box-shadow:0 20px 60px rgba(0,0,0,.3); }}
  h1 {{ margin:0 0 6px; font-size:25px; color:#1e3a5f; }}
  .sub {{ color:#5a7184; margin-bottom:24px; font-size:15px; }}
  .step {{ background:#f4f7fb; border-radius:12px; padding:16px 18px; margin-bottom:18px; }}
  .step-title {{ font-weight:600; color:#1e3a5f; margin-bottom:8px; font-size:15px; }}
  .step-desc {{ font-size:13px; color:#5a7184; margin-bottom:10px; line-height:1.5; }}
  .fp-box {{ font-family:monospace; font-size:12px; color:#37475a; word-break:break-all;
    background:#fff; border:1px solid #d8e0ea; padding:10px 12px; border-radius:8px; }}
  textarea {{ width:100%; min-height:80px; font-family:monospace; font-size:12px;
    border:1px solid #d8e0ea; border-radius:8px; padding:10px 12px; resize:vertical; }}
  button {{ width:100%; padding:14px; border:0; border-radius:12px; font-size:15px;
    font-weight:600; cursor:pointer; background:#2d5a8a; color:#fff; transition:.2s; margin-top:10px; }}
  button:hover {{ background:#1e3a5f; }}
  button:disabled {{ opacity:.5; cursor:not-allowed; }}
  button.copy {{ background:#5a7184; padding:10px; font-size:13px; margin-top:8px; }}
  button.copy:hover {{ background:#465a6e; }}
  .pay-step {{ background:#eef6ee; border:1px solid #cfe6cf; }}
  .pay-btn {{ display:block; width:100%; box-sizing:border-box; text-align:center;
    text-decoration:none; padding:14px; border-radius:12px; font-size:15px; font-weight:600;
    background:#1a7a47; color:#fff; margin-top:10px; transition:.2s; }}
  .pay-btn:hover {{ background:#136138; }}
  .msg {{ margin-top:16px; padding:14px; border-radius:10px; font-size:14px; display:none; }}
  .msg.show {{ display:block; }}
  .msg.success {{ background:#e6f7ee; color:#1a7a47; }}
  .msg.error {{ background:#fde8e8; color:#b32424; }}
  .integ-warn {{ background:#fff4e5; color:#9a5b00; padding:12px 14px; border-radius:10px;
    font-size:13px; margin-bottom:18px; line-height:1.5; }}
  .lang-bar {{ display:flex; gap:8px; justify-content:flex-end; margin-bottom:14px; }}
  .lang-bar button {{ width:auto; margin:0; padding:7px 16px; font-size:13px; background:#e8eef5;
    color:#1e3a5f; border-radius:8px; }}
  .lang-bar button.active {{ background:#2d5a8a; color:#fff; }}
  .lang-bar button:hover {{ background:#cfdcea; }}
  .lang-bar button.active:hover {{ background:#1e3a5f; }}
  body[dir="rtl"] .lang-bar {{ justify-content:flex-start; }}
  body[dir="rtl"] .fp-box, body[dir="rtl"] textarea {{ direction:ltr; text-align:left; }}
</style></head>
<body>
  <div class="card">
    <div class="lang-bar">
      <button id="lang-fr" onclick="setActLang('fr')">Français</button>
      <button id="lang-ar" onclick="setActLang('ar')">العربية</button>
      <button id="lang-en" onclick="setActLang('en')">English</button>
      <button id="lang-es" onclick="setActLang('es')">Español</button>
      <button id="lang-tr" onclick="setActLang('tr')">Türkçe</button>
    </div>
    <h1>🔐 <span data-fr="Activation de la licence" data-ar="تفعيل الترخيص" data-en="License activation" data-es="Activación de la licencia" data-tr="Lisans aktivasyonu">Activation de la licence</span></h1>
    <div class="sub"><span data-fr="MNG e-Familia doit être activé sur ce PC avant utilisation."
      data-ar="يجب تفعيل MNG e-Familia على هذا الجهاز قبل الاستخدام." data-en="MNG e-Familia must be activated on this PC before use." data-es="MNG e-Familia debe activarse en este PC antes de usarlo." data-tr="MNG e-Familia kullanılmadan önce bu bilgisayarda etkinleştirilmelidir.">MNG e-Familia doit être activé sur ce PC avant utilisation.</span></div>
    {integ_block}
    {payment_block}
    <div class="step">
      <div class="step-title">1. <span data-fr="Envoyez cette empreinte à l'éditeur" data-ar="أرسل هذه البصمة إلى الناشر" data-en="Send this fingerprint to the publisher" data-es="Envíe esta huella al editor" data-tr="Bu parmak izini yayıncıya gönderin">Envoyez cette empreinte à l'éditeur</span></div>
      <div class="step-desc"><span data-fr="Copiez le code ci-dessous et transmettez-le à l'éditeur avec votre commande. Il vous renverra une clé d'activation."
        data-ar="انسخ الرمز أدناه وأرسله إلى الناشر مع طلبك. سيرسل لك مفتاح تفعيل." data-en="Copy the code below and send it to the publisher with your order. They will send you back an activation key." data-es="Copie el código de abajo y envíelo al editor con su pedido. Le enviará una clave de activación." data-tr="Aşağıdaki kodu kopyalayıp siparişinizle birlikte yayıncıya gönderin. Size bir aktivasyon anahtarı geri gönderecekler.">Copiez le code ci-dessous et transmettez-le à l'éditeur avec votre commande.</span></div>
      <div class="fp-box" id="fp">{fp_full}</div>
      <button class="copy" onclick="copyFp()"><span data-fr="📋 Copier l'empreinte" data-ar="📋 نسخ البصمة" data-en="📋 Copy the fingerprint" data-es="📋 Copiar la huella" data-tr="📋 Parmak izini kopyala">📋 Copier l'empreinte</span></button>
    </div>
    <div class="step">
      <div class="step-title">2. <span data-fr="Collez la clé d'activation reçue" data-ar="ألصق مفتاح التفعيل المستلَم" data-en="Paste the activation key you received" data-es="Pegue la clave de activación recibida" data-tr="Alınan etkinleştirme anahtarını yapıştırın">Collez la clé d'activation reçue</span></div>
      <div class="step-desc"><span data-fr="Une fois la clé reçue de l'éditeur, collez-la ici et validez."
        data-ar="بمجرد استلام المفتاح من الناشر، ألصقه هنا وأكّد." data-en="Once you receive the key from the publisher, paste it here and confirm." data-es="Una vez recibida la clave del editor, péguela aquí y confirme." data-tr="Yayıncıdan anahtarı aldıktan sonra buraya yapıştırın ve onaylayın.">Une fois la clé reçue de l'éditeur, collez-la ici et validez.</span></div>
      <textarea id="key" data-ph-fr="Collez ici la clé d'activation..." data-ph-ar="ألصق مفتاح التفعيل هنا..." data-ph-en="Paste the activation key here..." data-ph-es="Pegue aquí la clave de activación..." data-ph-tr="Aktivasyon anahtarını buraya yapıştırın..." placeholder="Collez ici la clé d'activation..."></textarea>
      <button id="btn" onclick="activate()"><span data-fr="Activer ce PC" data-ar="تفعيل هذا الجهاز" data-en="Activate this PC" data-es="Activar este PC" data-tr="Bu bilgisayarı etkinleştir">Activer ce PC</span></button>
    </div>
    <div id="msg" class="msg"></div>
    <div style="margin-top:14px; text-align:center; font-size:11px; color:#aab6c2;">MNG e-Familia v{app_version}</div>
  </div>
<script>
var ACT_I18N = {{
  fr: {{
    title:'Activation — MNG e-Familia', copied:'✅ Copié !', missing_key:'❌ Veuillez coller la clé d\\'activation.',
    checking:'Vérification...', success_suffix:' Démarrage...', success_default:'Activation réussie.', failed:'Échec de l\\'activation.', retry:'Réessayer', error_prefix:'Erreur : '
  }},
  ar: {{
    title:'التفعيل — MNG e-Familia', copied:'✅ تم النسخ!', missing_key:'❌ يرجى لصق مفتاح التفعيل.',
    checking:'جارٍ التحقّق...', success_suffix:' جارٍ البدء...', success_default:'تم التفعيل بنجاح.', failed:'فشل التفعيل.', retry:'إعادة المحاولة', error_prefix:'خطأ : '
  }},
  en: {{
    title:'Activation — MNG e-Familia', copied:'✅ Copied!', missing_key:'❌ Please paste the activation key.',
    checking:'Checking...', success_suffix:' Starting...', success_default:'Activation successful.', failed:'Activation failed.', retry:'Try again', error_prefix:'Error: '
  }},
  es: {{
    title:'Activación — MNG e-Familia', copied:'✅ ¡Copiado!', missing_key:'❌ Pegue la clave de activación.',
    checking:'Comprobando...', success_suffix:' Iniciando...', success_default:'Activación realizada correctamente.', failed:'Error de activación.', retry:'Reintentar', error_prefix:'Error: '
  }},
  tr: {{
    title:'Aktivasyon — MNG e-Familia', copied:'✅ Kopyalandı!', missing_key:'❌ Lütfen aktivasyon anahtarını yapıştırın.',
    checking:'Kontrol ediliyor...', success_suffix:' Başlatılıyor...', success_default:'Aktivasyon başarılı.', failed:'Aktivasyon başarısız.', retry:'Tekrar dene', error_prefix:'Hata: '
  }}
}};
function actTr(key) {{
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  return (ACT_I18N[lang] && ACT_I18N[lang][key]) || ACT_I18N.fr[key] || key;
}}
function applyActLang(lang) {{
  var ar = (lang === 'ar');
  document.documentElement.setAttribute('lang', lang);
  document.body.setAttribute('dir', ar ? 'rtl' : 'ltr');
  var attrMap = {{fr:'data-fr',ar:'data-ar',en:'data-en',es:'data-es',tr:'data-tr'}};
  var attr = attrMap[lang] || 'data-fr';
  document.querySelectorAll('[data-fr]').forEach(function(el){{
    var v = el.getAttribute(attr) || el.getAttribute('data-fr'); if (v) el.textContent = v;
  }});
  var ta = document.getElementById('key');
  if (ta) ta.setAttribute('placeholder', ta.getAttribute('data-ph-' + lang) || ta.getAttribute('data-ph-fr') || '');
  document.title = actTr('title');
  document.querySelectorAll('[data-act-key]').forEach(function(el){{
    var key = el.getAttribute('data-act-key');
    if (key) el.textContent = actTr(key);
  }});
  ['fr','ar','en','es','tr'].forEach(function(l){{
    var b = document.getElementById('lang-'+l);
    if (b) b.classList.toggle('active', l === lang);
  }});
}}
function setActLang(lang) {{
  try {{ localStorage.setItem('mng_lang', lang); }} catch(e) {{}}
  applyActLang(lang);
}}
(function(){{
  var lang = 'fr'; try {{ lang = localStorage.getItem('mng_lang') || 'fr'; }} catch(e) {{}}
  applyActLang(lang);
}})();
function copyFp() {{
  const fp = document.getElementById('fp').textContent.trim();
  const b = document.querySelector('button.copy');
  navigator.clipboard.writeText(fp).then(function() {{
    const inner = b.querySelector('span') || b;
    const t = inner.textContent;
    inner.textContent = actTr('copied');
    setTimeout(function() {{ inner.textContent = t; }}, 1500);
  }});
}}
async function activate() {{
  const btn = document.getElementById('btn');
  const msg = document.getElementById('msg');
  const key = document.getElementById('key').value.trim();
  if (!key) {{
    msg.className = 'msg error show';
    msg.textContent = actTr('missing_key');
    return;
  }}
  btn.disabled = true;
  btn.setAttribute('data-act-key', 'checking');
  btn.textContent = actTr('checking');
  try {{
    const r = await fetch('/activate', {{
      method:'POST', headers:{{'Content-Type':'application/json'}},
      body: JSON.stringify({{ key: key, lang: document.documentElement.getAttribute('lang') || 'fr' }})
    }});
    const d = await r.json();
    if (d.ok) {{
      msg.className = 'msg success show';
      msg.textContent = "✅ " + actTr('success_default') + actTr('success_suffix');
      setTimeout(function() {{ location.href = '/'; }}, 2500);
    }} else {{
      msg.className = 'msg error show';
      msg.textContent = "❌ " + actTr('failed');
      btn.disabled = false;
      btn.setAttribute('data-act-key', 'retry');
      btn.textContent = actTr('retry');
    }}
  }} catch (e) {{
    msg.className = 'msg error show';
    msg.textContent = "❌ " + actTr('error_prefix') + e;
    btn.disabled = false;
    btn.setAttribute('data-act-key', 'retry');
    btn.textContent = actTr('retry');
  }}
}}
</script>
</body></html>"""


def _render_nat_tags(val):
    """Renders nationality tags for the form (pills with × button)."""
    if not val:
        return ""
    items = [n.strip() for n in val.split(",") if n.strip()]
    html = ""
    for n in items:
        en = escape(n)
        html += (f'<span class="nat-tag" data-val="{en}" style="display:inline-flex;align-items:center;'
                 f'gap:4px;padding:3px 8px;background:var(--blue-50,#eff6ff);border:1px solid var(--blue-200,#bfdbfe);'
                 f'border-radius:12px;font-size:12px;">{en}'
                 f'<button type="button" onclick="removeNat(this)" style="border:0;background:transparent;'
                 f'cursor:pointer;color:#6b7280;font-size:14px;line-height:1;padding:0 2px;">×</button></span>')
    return html


def render_activation_page() -> str:
    st = _protection_status()
    fp = _get_machine_fingerprint()
    # Avertissement intégrité séparé (cas rare : fichier modifié/corrompu)
    if not st["integrity_ok"]:
        integ_block = ('<div class="integ-warn"><span '
                       'data-fr="⚠️ Le contrôle d\'intégrité n\'est pas validé. Si vous venez d\'installer l\'application, c\'est normal — il sera régénéré à l\'activation." '
                       'data-ar="⚠️ لم يتم التحقّق من سلامة الملف. إذا كنت قد ثبّت التطبيق للتو، فهذا طبيعي — ستتم إعادة إنشائه عند التفعيل." '
                       'data-en="⚠️ The integrity check has not been validated. If you just installed the application, this is normal — it will be regenerated upon activation." '
                       'data-es="⚠️ El control de integridad no está validado. Si acaba de instalar la aplicación, es normal — se regenerará en la activación." '
                       'data-tr="⚠️ Bütünlük denetimi doğrulanmadı. Uygulamayı yeni kurduysanız bu normaldir — aktivasyon sırasında yeniden oluşturulacaktır.">'
                       '⚠️ Le contrôle d\'intégrité n\'est pas validé.</span></div>')
    else:
        integ_block = ""

    # Bloc paiement (étape 0) selon le profil figé à la compilation.
    if PAYMENT_PROFILE == "TN":
        pay_url = PAYMENT_URL_TN
    else:
        pay_url = PAYMENT_URL_INTL
    pay_href = escape(pay_url)
    payment_block = (
        '<div class="step pay-step">'
        '<div class="step-title">0. '
        '<span data-fr="Payez la licence" data-ar="ادفع ثمن الترخيص" '
        'data-en="Pay for the license" data-es="Pague la licencia" '
        'data-tr="Lisans ücretini ödeyin">Payez la licence</span></div>'
        '<div class="step-desc">'
        '<span data-fr="Cliquez sur le bouton ci-dessous pour régler votre licence. '
        'Une fois le paiement effectué, passez à l\'étape 1 et envoyez votre empreinte à l\'éditeur." '
        'data-ar="انقر على الزر أدناه لدفع ثمن الترخيص. بعد إتمام الدفع، انتقل إلى الخطوة 1 وأرسل بصمتك إلى الناشر." '
        'data-en="Click the button below to pay for your license. Once paid, go to step 1 and send your fingerprint to the publisher." '
        'data-es="Haga clic en el botón de abajo para pagar su licencia. Una vez pagado, vaya al paso 1 y envíe su huella al editor." '
        'data-tr="Lisansınızı ödemek için aşağıdaki düğmeye tıklayın. Ödeme sonrası 1. adıma geçip parmak izinizi yayıncıya gönderin.">'
        'Cliquez sur le bouton ci-dessous pour régler votre licence. '
        'Une fois le paiement effectué, passez à l\'étape 1 et envoyez votre empreinte à l\'éditeur.</span></div>'
        f'<a class="pay-btn" href="{pay_href}" target="_blank" rel="noopener">'
        '<span data-fr="💳 Payer la licence" data-ar="💳 ادفع ثمن الترخيص" '
        'data-en="💳 Pay for the license" data-es="💳 Pagar la licencia" '
        'data-tr="💳 Lisansı öde">💳 Payer la licence</span></a>'
        '</div>'
    )
    return ACTIVATION_PAGE.format(fp_full=fp, integ_block=integ_block, payment_block=payment_block, app_version=APP_VERSION)

# ─────────────────────────────────────────────────────────────────────────────


class Database:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.recovery_message = None  # rempli si une base corrompue a été écartée
        self.conn = self._connect_safe(db_file)
        self.conn.row_factory = sqlite3.Row
        self.create_tables()
        self.upgrade_tables()

    def _connect_safe(self, db_file):
        """
        Ouvre la base en détectant la corruption. Si la base existe et est
        endommagée, elle est mise de côté (renommée) et une base saine est
        recréée. Les bases en mémoire (:memory:) ne sont jamais touchées.
        """
        if db_file == ":memory:":
            return sqlite3.connect(db_file, check_same_thread=False)

        path = Path(db_file)

        def _open_and_check():
            conn = sqlite3.connect(db_file, check_same_thread=False)
            # PRAGMA integrity_check renvoie 'ok' si la base est saine.
            result = conn.execute("PRAGMA integrity_check").fetchone()
            if not result or (result[0] or "").lower() != "ok":
                conn.close()
                raise sqlite3.DatabaseError("integrity_check a échoué")
            return conn

        # Base inexistante : sera créée proprement, rien à vérifier.
        if not path.exists():
            return sqlite3.connect(db_file, check_same_thread=False)

        try:
            return _open_and_check()
        except sqlite3.DatabaseError:
            # Base corrompue : on l'écarte sans la détruire, puis on repart sain.
            from datetime import datetime as _dt
            stamp = _dt.now().strftime("%Y%m%d-%H%M%S")
            corrupt_path = path.with_name(path.name + f".corrompue-{stamp}")
            try:
                path.rename(corrupt_path)
                self.recovery_message = (
                    "La base de données était endommagée et a été mise de côté "
                    f"sous « {corrupt_path.name} ». Une base vide a été recréée. "
                    "Si vous avez une sauvegarde récente, vous pouvez la restaurer."
                )
            except OSError:
                self.recovery_message = (
                    "La base de données semble endommagée mais n'a pas pu être "
                    "déplacée (fichier verrouillé ?). Fermez les autres fenêtres "
                    "et relancez l'application."
                )
            # Nouvelle base saine
            return sqlite3.connect(db_file, check_same_thread=False)

    def create_tables(self):
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS membres (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prenom TEXT,
                nom TEXT,
                sexe TEXT,
                naissance TEXT,
                deces TEXT,
                pere_id INTEGER,
                mere_id INTEGER,
                conjoint_id INTEGER,
                notes TEXT,
                photo_path TEXT,
                gsm TEXT,
                profession TEXT
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS relations_conjoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                membre_id INTEGER NOT NULL,
                conjoint_id INTEGER NOT NULL,
                type_relation TEXT DEFAULT 'mariage',
                statut TEXT DEFAULT 'actif',
                date_mariage TEXT,
                date_fin TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                CHECK (membre_id <> conjoint_id),
                UNIQUE (membre_id, conjoint_id)
            )
            """
        )
        self.conn.commit()

    def upgrade_tables(self):
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(membres)").fetchall()]
        if "photo_path" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN photo_path TEXT")
            self.conn.commit()

        if "gsm" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN gsm TEXT")
            self.conn.commit()

        if "profession" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN profession TEXT")
            self.conn.commit()

        if "deces_conjoint" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN deces_conjoint TEXT")
            self.conn.commit()

        if "etat_civil" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN etat_civil TEXT")
            self.conn.commit()

        for col in ("prenom_ar", "nom_ar", "profession_ar", "notes_ar"):
            if col not in columns:
                self.conn.execute(f"ALTER TABLE membres ADD COLUMN {col} TEXT")
                self.conn.commit()

        # Statut vital distinct de l'état civil
        if "est_decede" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN est_decede INTEGER DEFAULT 0")
            self.conn.commit()
            # Migration : les membres marqués "Décédé/Décédée" en état civil
            # ou ayant une date de décès deviennent décédés (statut vital),
            # et leur état civil est remis à automatique (donc "Marié"/"Veuf" si conjoint).
            for r in self.conn.execute("SELECT id, etat_civil, deces FROM membres").fetchall():
                ec = (r["etat_civil"] or "").strip()
                deces = (r["deces"] or "").strip()
                if ec in ("Décédé", "Décédée") or deces:
                    self.conn.execute("UPDATE membres SET est_decede = 1 WHERE id = ?", (r["id"],))
                    if ec in ("Décédé", "Décédée"):
                        self.conn.execute("UPDATE membres SET etat_civil = '' WHERE id = ?", (r["id"],))
            self.conn.commit()

        # Nouveaux champs : contact / localisation / études / travail
        for col in ("email", "ville", "pays", "universite", "organisme"):
            if col not in columns:
                self.conn.execute(f"ALTER TABLE membres ADD COLUMN {col} TEXT")
                self.conn.commit()

        # Versions arabes des champs localisation / études / travail
        for col in ("ville_ar", "pays_ar", "universite_ar", "organisme_ar"):
            if col not in columns:
                self.conn.execute(f"ALTER TABLE membres ADD COLUMN {col} TEXT")
                self.conn.commit()

        if "nationalites" not in columns:
            self.conn.execute("ALTER TABLE membres ADD COLUMN nationalites TEXT")
            self.conn.commit()

        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS relations_conjoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                membre_id INTEGER NOT NULL,
                conjoint_id INTEGER NOT NULL,
                type_relation TEXT DEFAULT 'mariage',
                statut TEXT DEFAULT 'actif',
                date_mariage TEXT,
                date_fin TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                CHECK (membre_id <> conjoint_id),
                UNIQUE (membre_id, conjoint_id)
            )
            """
        )
        self.migrate_legacy_spouses()
        self.conn.commit()

    @staticmethod
    def spouse_pair(member_id, spouse_id):
        if member_id is None or spouse_id is None:
            return None
        member_id = int(member_id)
        spouse_id = int(spouse_id)
        if member_id == spouse_id:
            return None
        return tuple(sorted((member_id, spouse_id)))

    def normalize_spouse_ids(self, member_id, spouse_ids=None, legacy_spouse_id=None):
        normalized = []
        seen = set()
        if spouse_ids is None:
            raw_ids = []
        elif isinstance(spouse_ids, (list, tuple, set)):
            raw_ids = list(spouse_ids)
        else:
            raw_ids = [spouse_ids]
        if legacy_spouse_id:
            raw_ids.append(legacy_spouse_id)
        for spouse_id in raw_ids:
            spouse_id = to_int_or_none(spouse_id)
            if not spouse_id or spouse_id == member_id or spouse_id in seen:
                continue
            if not self.get_member(spouse_id):
                continue
            normalized.append(spouse_id)
            seen.add(spouse_id)
        return normalized

    def migrate_legacy_spouses(self):
        rows = self.conn.execute(
            """
            SELECT m.id, m.conjoint_id
            FROM membres m
            JOIN membres c ON c.id = m.conjoint_id
            WHERE m.conjoint_id IS NOT NULL AND m.conjoint_id != m.id
            """
        ).fetchall()
        for row in rows:
            pair = self.spouse_pair(row["id"], row["conjoint_id"])
            if pair:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO relations_conjoints
                    (membre_id, conjoint_id, type_relation, statut)
                    VALUES (?, ?, 'mariage', 'actif')
                    """,
                    pair,
                )

    def add_spouse_relation(self, member_id, spouse_id):
        pair = self.spouse_pair(member_id, spouse_id)
        if not pair:
            return
        self.conn.execute(
            """
            INSERT OR IGNORE INTO relations_conjoints
            (membre_id, conjoint_id, type_relation, statut)
            VALUES (?, ?, 'mariage', 'actif')
            """,
            pair,
        )

    def set_spouses(self, member_id, spouse_ids):
        previous_spouse_ids = set(self.get_spouse_ids(member_id))
        # Préserver les dates de mariage existantes avant suppression
        existing_dates = {}
        for row in self.conn.execute(
            "SELECT membre_id, conjoint_id, date_mariage FROM relations_conjoints WHERE membre_id = ? OR conjoint_id = ?",
            (member_id, member_id),
        ).fetchall():
            other = row["conjoint_id"] if row["membre_id"] == member_id else row["membre_id"]
            if row["date_mariage"]:
                existing_dates[other] = row["date_mariage"]
        self.conn.execute(
            "DELETE FROM relations_conjoints WHERE membre_id = ? OR conjoint_id = ?",
            (member_id, member_id),
        )
        normalized = self.normalize_spouse_ids(member_id, spouse_ids)
        normalized_set = set(normalized)
        for old_spouse_id in previous_spouse_ids - normalized_set:
            self.conn.execute(
                "UPDATE membres SET conjoint_id = NULL WHERE id = ? AND conjoint_id = ?",
                (old_spouse_id, member_id),
            )
        for spouse_id in normalized:
            self.add_spouse_relation(member_id, spouse_id)
            # Restaurer la date de mariage si elle existait
            if spouse_id in existing_dates:
                self.set_marriage_date(member_id, spouse_id, existing_dates[spouse_id])
        first_spouse = normalized[0] if normalized else None
        self.conn.execute("UPDATE membres SET conjoint_id = ? WHERE id = ?", (first_spouse, member_id))
        for spouse_id in normalized:
            current = self.conn.execute("SELECT conjoint_id FROM membres WHERE id = ?", (spouse_id,)).fetchone()
            if current and not current["conjoint_id"]:
                self.conn.execute("UPDATE membres SET conjoint_id = ? WHERE id = ?", (member_id, spouse_id))
        self.conn.commit()

    def set_marriage_date(self, member_id, spouse_id, date_mariage):
        """Définit la date de mariage pour le couple (member_id, spouse_id)."""
        pair = self.spouse_pair(member_id, spouse_id)
        if not pair:
            return
        self.conn.execute(
            "UPDATE relations_conjoints SET date_mariage = ? WHERE membre_id = ? AND conjoint_id = ?",
            (date_mariage or "", pair[0], pair[1]),
        )
        self.conn.commit()

    def get_marriage_date(self, member_id, spouse_id):
        """Retourne la date de mariage du couple, ou '' si absente."""
        pair = self.spouse_pair(member_id, spouse_id)
        if not pair:
            return ""
        row = self.conn.execute(
            "SELECT date_mariage FROM relations_conjoints WHERE membre_id = ? AND conjoint_id = ?",
            (pair[0], pair[1]),
        ).fetchone()
        return (row["date_mariage"] or "") if row and row["date_mariage"] else ""

    def get_spouse_ids(self, member_id):
        rows = self.conn.execute(
            """
            SELECT membre_id, conjoint_id
            FROM relations_conjoints
            WHERE membre_id = ? OR conjoint_id = ?
            ORDER BY id
            """,
            (member_id, member_id),
        ).fetchall()
        spouse_ids = []
        for row in rows:
            spouse_ids.append(row["conjoint_id"] if row["membre_id"] == member_id else row["membre_id"])
        return spouse_ids

    def get_spouses(self, member_id):
        spouse_ids = self.get_spouse_ids(member_id)
        if not spouse_ids:
            return []
        placeholders = ",".join("?" for _ in spouse_ids)
        return self.conn.execute(
            f"SELECT * FROM membres WHERE id IN ({placeholders}) ORDER BY nom, prenom, id",
            spouse_ids,
        ).fetchall()

    def spouse_relations(self):
        return self.conn.execute(
            "SELECT * FROM relations_conjoints ORDER BY membre_id, conjoint_id, id"
        ).fetchall()

    def replace_exact_prenom(self, old_value, new_value):
        """Remplace le mot old_value (ex: « MOH ») par new_value (ex: « Mohamed »)
        à l'intérieur du prénom, en tant que mot entier — insensible à la casse.
        Exemples : « MOH » → « Mohamed », « MOH NACEUR » → « Mohamed NACEUR ».
        Ne touche pas aux mots qui contiennent simplement old_value (MOHAMED, MOHSEN),
        ni aux noms de famille."""
        import re as _re
        target = (old_value or "").strip()
        if not target:
            return []
        pattern = _re.compile(r'\b' + _re.escape(target) + r'\b', _re.IGNORECASE)
        changed = []
        for m in self.conn.execute("SELECT id, prenom FROM membres").fetchall():
            current = m["prenom"] or ""
            updated = pattern.sub(new_value, current)
            if updated != current:
                self.conn.execute(
                    "UPDATE membres SET prenom = ? WHERE id = ?", (updated, m["id"])
                )
                changed.append((m["id"], current, updated))
        self.conn.commit()
        return changed

    def add_member(self, data):
        cursor = self.conn.execute(
            """
            INSERT INTO membres
            (prenom, nom, sexe, naissance, deces, pere_id, mere_id, conjoint_id, notes, photo_path, gsm, profession, deces_conjoint, etat_civil, prenom_ar, nom_ar, profession_ar, notes_ar, est_decede, email, ville, pays, universite, organisme, ville_ar, pays_ar, universite_ar, organisme_ar, nationalites)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("prenom", ""),
                data.get("nom", ""),
                data.get("sexe", ""),
                data.get("naissance", ""),
                data.get("deces", ""),
                data.get("pere_id"),
                data.get("mere_id"),
                data.get("conjoint_id"),
                data.get("notes", ""),
                data.get("photo_path", ""),
                data.get("gsm", ""),
                data.get("profession", ""),
                data.get("deces_conjoint", ""),
                data.get("etat_civil", ""),
                data.get("prenom_ar", ""),
                data.get("nom_ar", ""),
                data.get("profession_ar", ""),
                data.get("notes_ar", ""),
                1 if data.get("est_decede") else 0,
                data.get("email", ""),
                data.get("ville", ""),
                data.get("pays", ""),
                data.get("universite", ""),
                data.get("organisme", ""),
                data.get("ville_ar", ""),
                data.get("pays_ar", ""),
                data.get("universite_ar", ""),
                data.get("organisme_ar", ""),
                data.get("nationalites", ""),
            ),
        )
        member_id = cursor.lastrowid
        spouse_ids = data.get("spouse_ids") or []
        if spouse_ids:
            self.set_spouses(member_id, spouse_ids)
        else:
            self.conn.commit()
        return member_id

    def update_member(self, member_id, data):
        self.conn.execute(
            """
            UPDATE membres
            SET prenom = ?, nom = ?, sexe = ?, naissance = ?, deces = ?,
                pere_id = ?, mere_id = ?, conjoint_id = ?, notes = ?, photo_path = ?, gsm = ?, profession = ?,
                deces_conjoint = ?,
                etat_civil = ?,
                prenom_ar = ?, nom_ar = ?, profession_ar = ?, notes_ar = ?,
                est_decede = ?,
                email = ?, ville = ?, pays = ?, universite = ?, organisme = ?,
                ville_ar = ?, pays_ar = ?, universite_ar = ?, organisme_ar = ?,
                nationalites = ?
            WHERE id = ?
            """,
            (
                data.get("prenom", ""),
                data.get("nom", ""),
                data.get("sexe", ""),
                data.get("naissance", ""),
                data.get("deces", ""),
                data.get("pere_id"),
                data.get("mere_id"),
                data.get("conjoint_id"),
                data.get("notes", ""),
                data.get("photo_path", ""),
                data.get("gsm", ""),
                data.get("profession", ""),
                data.get("deces_conjoint", ""),
                data.get("etat_civil", ""),
                data.get("prenom_ar", ""),
                data.get("nom_ar", ""),
                data.get("profession_ar", ""),
                data.get("notes_ar", ""),
                1 if data.get("est_decede") else 0,
                data.get("email", ""),
                data.get("ville", ""),
                data.get("pays", ""),
                data.get("universite", ""),
                data.get("organisme", ""),
                data.get("ville_ar", ""),
                data.get("pays_ar", ""),
                data.get("universite_ar", ""),
                data.get("organisme_ar", ""),
                data.get("nationalites", ""),
                member_id,
            ),
        )
        spouse_ids = self.normalize_spouse_ids(member_id, data.get("spouse_ids"), data.get("conjoint_id"))
        self.set_spouses(member_id, spouse_ids)
        # Appliquer les dates de mariage saisies
        for sid, mdate in (data.get("marriage_dates") or {}).items():
            if sid in spouse_ids:
                self.set_marriage_date(member_id, sid, mdate)
        self.conn.commit()

    def delete_member(self, member_id):
        self.conn.execute("DELETE FROM membres WHERE id = ?", (member_id,))
        self.conn.execute("UPDATE membres SET pere_id = NULL WHERE pere_id = ?", (member_id,))
        self.conn.execute("UPDATE membres SET mere_id = NULL WHERE mere_id = ?", (member_id,))
        self.conn.execute("UPDATE membres SET conjoint_id = NULL WHERE conjoint_id = ?", (member_id,))
        self.conn.execute(
            "DELETE FROM relations_conjoints WHERE membre_id = ? OR conjoint_id = ?",
            (member_id, member_id),
        )
        self.conn.commit()

    def backup(self) -> Path:
        """
        Crée une copie datée de la base à côté du fichier original.
        Utilise l'API de sauvegarde SQLite (cohérente même si des écritures
        sont en cours). Retourne le chemin de la sauvegarde.
        Lève une exception si la base est en mémoire.
        """
        if self.db_file == ":memory:":
            raise RuntimeError("La base en mémoire ne peut pas être sauvegardée.")
        from datetime import datetime as _dt
        src = Path(self.db_file)
        stamp = _dt.now().strftime("%Y%m%d-%H%M%S")
        dest = src.with_name(src.stem + f"_sauvegarde-{stamp}" + src.suffix)
        # S'assurer que tout est écrit sur disque avant la copie.
        self.conn.commit()
        dest_conn = sqlite3.connect(str(dest))
        try:
            self.conn.backup(dest_conn)
        finally:
            dest_conn.close()
        return dest

    def members(self):
        return self.conn.execute("SELECT * FROM membres ORDER BY nom, prenom, id").fetchall()

    def get_member(self, member_id):
        return self.conn.execute("SELECT * FROM membres WHERE id = ?", (member_id,)).fetchone()

    # ──────────────────────────────────────────────────────────────────────
    #  PARTAGE : export / import de contributions (.mngf)
    # ──────────────────────────────────────────────────────────────────────

    # Champs d'un membre exportés (hors id et photo_path qui est un chemin local).
    SHARE_FIELDS = [
        "prenom", "nom", "sexe", "naissance", "deces", "notes",
        "gsm", "profession", "prenom_ar", "nom_ar", "profession_ar",
        "notes_ar", "est_decede", "etat_civil",
        "email", "ville", "pays", "universite", "organisme",
        "ville_ar", "pays_ar", "universite_ar", "organisme_ar",
        "nationalites",
    ]

    def export_contributions(self) -> dict:
        """
        Sérialise toute la base en un dict portable (pour .mngf).
        Les liens (père/mère/conjoint) sont exprimés par INDEX dans la liste
        des membres exportés, pas par id, afin de permettre le remapping à
        l'import. Inclut les mariages avec leurs dates.
        """
        members = self.members()
        # id réel -> index dans la liste exportée
        id_to_idx = {m["id"]: i for i, m in enumerate(members)}

        def col(m, name):
            try:
                return m[name]
            except (KeyError, IndexError):
                return ""

        exported = []
        for m in members:
            entry = {f: col(m, f) for f in self.SHARE_FIELDS}
            # Liens par index (ou None)
            entry["_pere"] = id_to_idx.get(col(m, "pere_id"))
            entry["_mere"] = id_to_idx.get(col(m, "mere_id"))
            exported.append(entry)

        # Mariages : (index1, index2, date)
        mariages = []
        seen = set()
        for m in members:
            for sp_id in self.get_spouse_ids(m["id"]):
                a, b = m["id"], sp_id
                key = tuple(sorted((a, b)))
                if key in seen:
                    continue
                seen.add(key)
                if a in id_to_idx and b in id_to_idx:
                    mariages.append({
                        "a": id_to_idx[a], "b": id_to_idx[b],
                        "date": self.get_marriage_date(a, b) or "",
                    })

        return {
            "format": "MNG-eFamilia-contributions",
            "version": 1,
            "membres": exported,
            "mariages": mariages,
        }

    def analyze_import(self, data: dict) -> dict:
        """
        Analyse un fichier de contributions SANS rien modifier.
        Classe chaque membre entrant en 'nouveau' ou 'doublon' (même nom +
        prénom, insensible à la casse/espaces) avec un membre existant.
        Retourne un rapport pour que l'utilisateur décide.
        """
        if not isinstance(data, dict) or "membres" not in data:
            raise ValueError("Fichier de contributions invalide.")

        def norm(s):
            return (s or "").strip().lower()

        # Index des membres existants par (prenom, nom)
        existing = {}
        for m in self.members():
            existing.setdefault((norm(m["prenom"]), norm(m["nom"])), []).append(m)

        nouveaux, doublons = [], []
        for idx, entry in enumerate(data["membres"]):
            key = (norm(entry.get("prenom")), norm(entry.get("nom")))
            label = f"{entry.get('prenom','')} {entry.get('nom','')}".strip() or "(sans nom)"
            if key in existing and key != ("", ""):
                doublons.append({
                    "index": idx,
                    "label": label,
                    "existing_id": existing[key][0]["id"],
                    "entry": entry,
                })
            else:
                nouveaux.append({"index": idx, "label": label, "entry": entry})

        return {
            "total": len(data["membres"]),
            "nouveaux": nouveaux,
            "doublons": doublons,
            "mariages": data.get("mariages", []),
        }

    def apply_import(self, data: dict, decisions: dict) -> dict:
        """
        Applique l'import selon les décisions de l'utilisateur.
        decisions : { index (str) -> 'ignorer' | 'ajouter' | 'remplacer' }
        - 'ignorer'   : ne pas importer ce membre (doublon)
        - 'ajouter'   : créer un nouveau membre (même si doublon = garder les 2)
        - 'remplacer' : mettre à jour le membre existant avec les infos entrantes
        Les nouveaux membres sont toujours ajoutés. Liens et mariages remappés.
        Retourne un récapitulatif.
        """
        def norm(s):
            return (s or "").strip().lower()

        existing_by_key = {}
        for m in self.members():
            existing_by_key.setdefault((norm(m["prenom"]), norm(m["nom"])), m["id"])

        membres = data.get("membres", [])
        # index entrant -> id réel dans CETTE base (après import)
        idx_to_real = {}
        added = updated = ignored = 0

        # Passe 1 : créer / mettre à jour / mapper les membres (sans liens encore)
        for idx, entry in enumerate(membres):
            key = (norm(entry.get("prenom")), norm(entry.get("nom")))
            decision = decisions.get(str(idx), "ajouter")
            payload = {f: entry.get(f, "") for f in self.SHARE_FIELDS}

            is_dup = key in existing_by_key and key != ("", "")

            if is_dup and decision == "ignorer":
                idx_to_real[idx] = existing_by_key[key]  # pointer vers l'existant
                ignored += 1
            elif is_dup and decision == "remplacer":
                real_id = existing_by_key[key]
                self.update_member(real_id, payload)
                idx_to_real[idx] = real_id
                updated += 1
            else:
                # 'ajouter' (nouveau, ou doublon qu'on garde en double)
                new_id = self.add_member(payload)
                idx_to_real[idx] = new_id
                existing_by_key.setdefault(key, new_id)
                added += 1

        # Passe 2 : remapper les liens père/mère
        for idx, entry in enumerate(membres):
            real_id = idx_to_real.get(idx)
            if real_id is None:
                continue
            updates = {}
            if entry.get("_pere") is not None:
                p = idx_to_real.get(entry["_pere"])
                if p:
                    updates["pere_id"] = p
            if entry.get("_mere") is not None:
                mm = idx_to_real.get(entry["_mere"])
                if mm:
                    updates["mere_id"] = mm
            if updates:
                cur = self.get_member(real_id)
                full = {f: (cur[f] if f in cur.keys() else "") for f in self.SHARE_FIELDS}
                full["pere_id"] = updates.get("pere_id", cur["pere_id"])
                full["mere_id"] = updates.get("mere_id", cur["mere_id"])
                self.update_member(real_id, full)

        # Passe 3 : mariages
        for mar in data.get("mariages", []):
            a = idx_to_real.get(mar.get("a"))
            b = idx_to_real.get(mar.get("b"))
            if a and b and a != b:
                try:
                    self.add_spouse_relation(a, b)
                    if mar.get("date"):
                        self.set_marriage_date(a, b, mar["date"])
                except Exception:
                    pass

        return {"ajoutes": added, "mis_a_jour": updated, "ignores": ignored}


    # ──────────────────────────────────────────────────────────────────────
    #  Import / Export Excel des membres
    # ──────────────────────────────────────────────────────────────────────

    # Colonnes exportées/importées, dans l'ordre. Première colonne = id.
    EXCEL_COLUMNS = [
        "id", "prenom", "nom", "prenom_ar", "nom_ar", "sexe",
        "naissance", "deces", "est_decede", "etat_civil",
        "pere_id", "mere_id", "conjoint_ids",
        "gsm", "profession", "profession_ar",
        "notes", "notes_ar", "photo_path",
    ]

    def charger_exemple(self):
        """
        Ajoute un arbre de démonstration (famille FOULEN, 3 générations,
        bilingue FR/AR) à la base. Retourne le nombre de membres ajoutés.
        Sert à montrer le logiciel à un nouvel utilisateur.
        """
        db = self
        gp = db.add_member({
            "prenom": "Ahmed", "nom": "FOULEN", "prenom_ar": "أحمد", "nom_ar": "فولان",
            "sexe": "Homme", "naissance": "1940-03-12", "deces": "2015-11-08",
            "est_decede": 1, "profession": "Instituteur", "profession_ar": "معلّم",
            "notes": "Exemple de démonstration.", "notes_ar": "مثال توضيحي.",
        })
        gm = db.add_member({
            "prenom": "Fatma", "nom": "BENNANI", "prenom_ar": "فاطمة", "nom_ar": "البناني",
            "sexe": "Femme", "naissance": "1943-07-25", "deces": "", "est_decede": 0,
            "profession": "Couturière", "profession_ar": "خيّاطة",
        })
        db.set_spouses(gp, [gm]); db.set_marriage_date(gp, gm, "1965-06-19")

        moh = db.add_member({
            "prenom": "Mohamed", "nom": "FOULEN", "prenom_ar": "محمد", "nom_ar": "فولان",
            "sexe": "Homme", "naissance": "1968-02-14", "deces": "", "est_decede": 0,
            "profession": "Ingénieur", "profession_ar": "مهندس", "pere_id": gp, "mere_id": gm,
        })
        leila = db.add_member({
            "prenom": "Leïla", "nom": "TRABELSI", "prenom_ar": "ليلى", "nom_ar": "الطرابلسي",
            "sexe": "Femme", "naissance": "1971-09-03", "deces": "", "est_decede": 0,
            "profession": "Médecin", "profession_ar": "طبيبة",
        })
        db.set_spouses(moh, [leila]); db.set_marriage_date(moh, leila, "1994-08-27")

        amira = db.add_member({
            "prenom": "Amira", "nom": "FOULEN", "prenom_ar": "أميرة", "nom_ar": "فولان",
            "sexe": "Femme", "naissance": "1972-12-30", "deces": "", "est_decede": 0,
            "profession": "Avocate", "profession_ar": "محامية", "pere_id": gp, "mere_id": gm,
        })
        karim = db.add_member({
            "prenom": "Karim", "nom": "JEBALI", "prenom_ar": "كريم", "nom_ar": "الجبالي",
            "sexe": "Homme", "naissance": "1969-05-18", "deces": "", "est_decede": 0,
            "profession": "Architecte", "profession_ar": "مهندس معماري",
        })
        db.set_spouses(amira, [karim]); db.set_marriage_date(amira, karim, "1998-05-09")

        db.add_member({
            "prenom": "Youssef", "nom": "FOULEN", "prenom_ar": "يوسف", "nom_ar": "فولان",
            "sexe": "Homme", "naissance": "1996-04-22", "deces": "", "est_decede": 0,
            "profession": "Étudiant", "profession_ar": "طالب", "pere_id": moh, "mere_id": leila,
        })
        db.add_member({
            "prenom": "Sarra", "nom": "FOULEN", "prenom_ar": "سارة", "nom_ar": "فولان",
            "sexe": "Femme", "naissance": "1999-10-11", "deces": "", "est_decede": 0,
            "profession": "Infirmière", "profession_ar": "ممرّضة", "pere_id": moh, "mere_id": leila,
        })
        db.add_member({
            "prenom": "Hamza", "nom": "JEBALI", "prenom_ar": "حمزة", "nom_ar": "الجبالي",
            "sexe": "Homme", "naissance": "2001-01-07", "deces": "", "est_decede": 0,
            "profession": "Lycéen", "profession_ar": "تلميذ", "pere_id": amira, "mere_id": karim,
        })
        return 9

    def supprimer_exemple(self):
        """
        Supprime tous les membres ajoutés par charger_exemple
        (familles FOULEN, BENNANI, TRABELSI, JEBALI dont les notes
        contiennent la marque de démonstration, ou dont le nom fait
        partie des noms de la démo si aucune autre note n'est présente).
        Retourne le nombre de membres supprimés.
        """
        # Identifier par la note de démonstration (marqueur fiable)
        # ou, à défaut, par le nom de famille de démonstration.
        DEMO_NOMS = ("FOULEN", "BENNANI", "TRABELSI", "JEBALI")
        cur = self.conn.execute(
            "SELECT id FROM membres WHERE notes = 'Exemple de démonstration.' "
            "OR nom IN ({})".format(",".join("?" * len(DEMO_NOMS))),
            DEMO_NOMS,
        )
        ids = [row[0] for row in cur.fetchall()]
        for mid in ids:
            self.delete_member(mid)
        return len(ids)

    def export_to_excel(self):
        """Exporte tous les membres dans un classeur Excel et renvoie les octets (.xlsx)."""
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        ws = wb.active
        ws.title = "Membres"

        # En-tête
        ws.append(self.EXCEL_COLUMNS)
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="2563EB")
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for m in self.members():
            keys = m.keys()
            spouse_ids = self.get_spouse_ids(m["id"])
            row = []
            for col in self.EXCEL_COLUMNS:
                if col == "conjoint_ids":
                    row.append(",".join(str(s) for s in spouse_ids))
                elif col == "est_decede":
                    row.append(1 if (m["est_decede"] if "est_decede" in keys else 0) else 0)
                else:
                    row.append(m[col] if col in keys else "")
            ws.append(row)

        # Forcer le format texte sur certaines colonnes (GSM, dates, ids) pour
        # éviter qu'Excel ne reformate les numéros / dates.
        text_cols = {self.EXCEL_COLUMNS.index(c) + 1 for c in
                     ("gsm", "naissance", "deces", "conjoint_ids") if c in self.EXCEL_COLUMNS}
        for r in range(2, ws.max_row + 1):
            for c in text_cols:
                ws.cell(row=r, column=c).number_format = "@"

        # Largeurs de colonnes lisibles
        widths = {
            "prenom": 16, "nom": 16, "prenom_ar": 16, "nom_ar": 16,
            "notes": 30, "notes_ar": 30, "photo_path": 24,
            "profession": 18, "profession_ar": 18, "etat_civil": 14,
        }
        for idx, col in enumerate(self.EXCEL_COLUMNS, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = widths.get(col, 11)
        ws.freeze_panes = "A2"

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    def import_from_excel(self, content):
        """Importe des membres depuis un classeur Excel (.xlsx).

        - Une ligne avec un id existant met à jour le membre correspondant.
        - Une ligne sans id (ou id inconnu) crée un nouveau membre.
        - Les liens (pere_id, mere_id, conjoint_ids) sont résolus en deux passes :
          d'abord toutes les lignes sont créées/mises à jour, puis les liens
          sont appliqués (en tenant compte du mappage des nouveaux id).

        Renvoie un dict de statistiques.
        """
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), data_only=True)
        ws = wb["Membres"] if "Membres" in wb.sheetnames else wb.active

        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return {"crees": 0, "maj": 0, "ignores": 0, "erreurs": ["Fichier vide."]}

        header = [str(h).strip() if h is not None else "" for h in rows[0]]
        col_index = {name: i for i, name in enumerate(header)}

        def cell(row, name):
            i = col_index.get(name)
            if i is None or i >= len(row):
                return ""
            value = row[i]
            return "" if value is None else str(value).strip()

        existing_ids = {r["id"] for r in self.members()}
        id_map = {}          # id du fichier -> id réel en base
        pending_links = []   # (real_id, pere_src, mere_src, conjoints_src)
        crees = maj = ignores = 0
        erreurs = []

        for line_no, row in enumerate(rows[1:], start=2):
            if row is None or all(c is None or str(c).strip() == "" for c in row):
                continue

            prenom = cell(row, "prenom")
            nom = cell(row, "nom")
            prenom_ar = cell(row, "prenom_ar")
            nom_ar = cell(row, "nom_ar")
            if not (prenom or nom or prenom_ar or nom_ar):
                ignores += 1
                continue

            est_decede_raw = cell(row, "est_decede").lower()
            est_decede = est_decede_raw in ("1", "oui", "yes", "true", "vrai", "x") or bool(cell(row, "deces"))

            data = {
                "prenom": prenom, "nom": nom,
                "prenom_ar": prenom_ar, "nom_ar": nom_ar,
                "sexe": cell(row, "sexe"),
                "naissance": cell(row, "naissance"),
                "deces": cell(row, "deces"),
                "est_decede": est_decede,
                "etat_civil": cell(row, "etat_civil"),
                "gsm": cell(row, "gsm"),
                "profession": cell(row, "profession"),
                "profession_ar": cell(row, "profession_ar"),
                "notes": cell(row, "notes"),
                "notes_ar": cell(row, "notes_ar"),
                "photo_path": cell(row, "photo_path"),
                # Les liens sont volontairement omis ici (résolus en 2e passe)
                "pere_id": None, "mere_id": None,
                "conjoint_id": None, "spouse_ids": [],
            }

            src_id = to_int_or_none(cell(row, "id"))
            try:
                if src_id and src_id in existing_ids:
                    self.update_member(src_id, data)
                    real_id = src_id
                    maj += 1
                else:
                    real_id = self.add_member(data)
                    crees += 1
                if src_id:
                    id_map[src_id] = real_id
                pending_links.append((
                    real_id,
                    cell(row, "pere_id"),
                    cell(row, "mere_id"),
                    cell(row, "conjoint_ids"),
                ))
            except Exception as ex:
                erreurs.append(f"Ligne {line_no} : {ex}")

        def resolve(src):
            """Convertit un id du fichier en id réel en base."""
            sid = to_int_or_none(src)
            if not sid:
                return None
            mapped = id_map.get(sid, sid)
            return mapped if self.get_member(mapped) else None

        # 2e passe : appliquer les liens parents / conjoints
        for real_id, pere_src, mere_src, conjoints_src in pending_links:
            pere_id = resolve(pere_src)
            mere_id = resolve(mere_src)
            spouse_ids = []
            for token in str(conjoints_src).replace(";", ",").split(","):
                rid = resolve(token)
                if rid and rid != real_id and rid not in spouse_ids:
                    spouse_ids.append(rid)
            self.conn.execute(
                "UPDATE membres SET pere_id = ?, mere_id = ? WHERE id = ?",
                (pere_id, mere_id, real_id),
            )
            self.set_spouses(real_id, spouse_ids)
        self.conn.commit()

        return {"crees": crees, "maj": maj, "ignores": ignores, "erreurs": erreurs}


class FamilyTreeGraph:
    def __init__(self, db, dot_file=OUTPUT_DOT, svg_file=OUTPUT_SVG, name_filter=None):
        self.db = db
        self.dot_file = dot_file
        self.svg_file = svg_file
        self.name_filter = set(name_filter or [])

    def set_name_filter(self, name_filter=None):
        self.name_filter = set(name_filter or [])

    def members_for_tree(self):
        members = self.db.members()
        if not self.name_filter:
            return members
        return [m for m in members if (m["nom"] or "") in self.name_filter]

    @staticmethod
    def full_name(member, lang="fr"):
        """Nom complet en texte brut. lang='ar' privilégie l'arabe, repli sur le français (et inversement)."""
        if not member:
            return ""
        keys = member.keys() if hasattr(member, "keys") else []
        def pick(fr_key, ar_key):
            fr = (member[fr_key] or "").strip() if fr_key in keys else ""
            ar = (member[ar_key] or "").strip() if ar_key in keys else ""
            if lang == "ar":
                return ar or fr
            return fr or ar
        prenom = pick("prenom", "prenom_ar")
        nom = pick("nom", "nom_ar")
        name = f"{prenom} {nom}".strip()
        return name or f"Membre {member['id']}"

    @staticmethod
    def full_name_bilingual(member):
        """Rend un span contenant les deux versions (FR/AR) ; le JS i18n affiche la bonne."""
        if not member:
            return ""
        fr = escape(FamilyTreeGraph.full_name(member, "fr"))
        ar = escape(FamilyTreeGraph.full_name(member, "ar"))
        if fr == ar:
            return fr
        return (f'<span class="bi-name" data-fr="{fr}" data-ar="{ar}">{fr}</span>')

    @staticmethod
    def safe_graphviz_path(path):
        return str(Path(path).resolve()).replace("\\", "/")

    def generate_dot_file(self):
        members = sorted(self.members_for_tree(), key=birth_sort_key)
        if not members:
            return False

        lines = [
            "digraph FamilyTree {",
            "rankdir=TB;",
            "graph [splines=ortho, nodesep=0.6, ranksep=1.0];",
            "node [shape=box, style=rounded, fontname=Arial, fontsize=11];",
            "edge [fontname=Arial, fontsize=9];",
        ]

        for m in members:
            label_parts = [self.full_name(m), f"État civil: {civil_status(m, self.db.get_spouses(m['id']))}"]
            if m["profession"]:
                label_parts.append(f"Profession: {m['profession']}")
            if m["gsm"]:
                label_parts.append(f"GSM: {m['gsm']}")
            if m["naissance"]:
                label_parts.append(f"<DATE_NAISSANCE>Né(e): {m['naissance']}")
            if m["deces"]:
                label_parts.append(f"Décès: {m['deces']}")
            if m["deces_conjoint"]:
                label_parts.append(f"Décès conjoint(e): {m['deces_conjoint']}")
            label = "\\n".join(label_parts).replace('"', "'")
            color = "#DDEBFF" if m["sexe"] == "Homme" else "#FFE1EF" if m["sexe"] == "Femme" else "#EEEEEE"
            photo = m["photo_path"]

            if photo and Path(photo).exists():
                image_path = self.safe_graphviz_path(photo)
                lines.append(
                    f'm{m["id"]} [label="{label}", image="{image_path}", labelloc="b", imagescale="true", '
                    f'fixedsize="true", width="1.6", height="2.1", fillcolor="{color}", style="rounded,filled"];'
                )
            else:
                lines.append(f'm{m["id"]} [label="{label}", fillcolor="{color}", style="rounded,filled"];')

        spouse_edges = set()
        visible_ids = {m["id"] for m in members}

        for relation in self.db.spouse_relations():
            if relation["membre_id"] in visible_ids and relation["conjoint_id"] in visible_ids:
                a, b = sorted([relation["membre_id"], relation["conjoint_id"]])
                if (a, b) not in spouse_edges:
                    lines.append(f"m{a} -> m{b} [dir=none, color=gray, label=\"conjoint\"];")
                    spouse_edges.add((a, b))

        for m in members:
            if m["pere_id"] and m["pere_id"] in visible_ids:
                lines.append(f'm{m["pere_id"]} -> m{m["id"]};')
            if m["mere_id"] and m["mere_id"] in visible_ids:
                lines.append(f'm{m["mere_id"]} -> m{m["id"]};')

        lines.append("}")
        Path(self.dot_file).write_text("\n".join(lines), encoding="utf-8")
        return True

    def generate_svg(self):
        if not self.generate_dot_file():
            return False
        subprocess.run(["dot", "-Tsvg", self.dot_file, "-o", self.svg_file], check=True, capture_output=True, text=True)
        return True


def to_int_or_none(value):
    if value in (None, "", "None"):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def escape(value):
    return html.escape(str(value or ""), quote=True)


def file_url(path):
    return Path(path).resolve().as_uri()


def photo_web_url(path):
    if not path:
        return ""
    normalized = str(path).replace("\\", "/")
    return "/photo/" + urllib.parse.quote(normalized, safe="")


def default_avatar_svg(sexe):
    """Retourne un avatar SVG intégré selon le sexe, sans fichier externe."""
    if sexe == "Homme":
        bg = "%23DBEAFE"
        fg = "%231D4ED8"
        symbol = "M"
    elif sexe == "Femme":
        bg = "%23FCE7F3"
        fg = "%23BE185D"
        symbol = "F"
    else:
        bg = "%23E5E7EB"
        fg = "%23374151"
        symbol = "?"

    svg = (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'>"
        f"<rect width='120' height='120' rx='60' fill='{bg}'/>"
        f"<circle cx='60' cy='42' r='22' fill='{fg}' opacity='0.9'/>"
        f"<path d='M25 104c6-28 64-28 70 0' fill='{fg}' opacity='0.9'/>"
        f"<text x='60' y='70' text-anchor='middle' font-family='Arial' font-size='24' fill='white'>{symbol}</text>"
        f"</svg>"
    )
    import base64
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode()


def member_image_src(member):
    if member["photo_path"] and Path(member["photo_path"]).exists():
        return photo_web_url(member["photo_path"])
    return default_avatar_svg(member["sexe"])


def birth_sort_key(member):
    """Trie du plus âgé au plus jeune. Les dates vides passent à la fin."""
    naissance = member["naissance"] or "9999-12-31"
    return naissance, (member["prenom"] or ""), (member["nom"] or ""), member["id"]


def is_deceased(member):
    """Décédé si date de décès valide YYYY-MM-DD OU case 'est_decede' activée."""
    import re as _re
    try:
        if "est_decede" in member.keys() and member["est_decede"]:
            return True
    except Exception:
        pass
    try:
        val = (member["deces"] or "").strip()
    except Exception:
        return False
    return bool(val and _re.fullmatch(r'\d{4}-\d{2}-\d{2}', val))


def is_deceased_any(member):
    """Retourne True si décédé via date OU via etat_civil manuel."""
    if is_deceased(member):
        return True
    try:
        ec = (member["etat_civil"] or "").strip() if "etat_civil" in member.keys() else ""
    except Exception:
        ec = ""
    return ec in ("Décédé", "Décédée")


def _death_date(member):
    """Retourne la date de décès (datetime.date) si valide, sinon None."""
    import re as _re, datetime
    try:
        val = (member["deces"] or "").strip()
    except Exception:
        return None
    if val and _re.fullmatch(r'\d{4}-\d{2}-\d{2}', val):
        try:
            return datetime.date.fromisoformat(val)
        except Exception:
            return None
    return None


def civil_status(member, spouses):
    """Calcule l'ÉTAT CIVIL réel (jamais 'Décédé' — le décès est un statut vital distinct).

    Règle de veuvage (basée sur les dates) :
    - Une personne est veuve si un conjoint est décédé AVANT elle (ou pendant qu'elle est vivante).
    - Si la personne est décédée AVANT son conjoint, elle est morte mariée → 'Marié(e)', pas veuve.
    - Si les dates manquent pour conclure, on reste sur 'Marié(e)'.
    """
    import re as _re
    sex = (member["sexe"] or "").strip()

    def feminine(m_label, f_label, n_label):
        return f_label if sex == "Femme" else (m_label if sex == "Homme" else n_label)

    # 1. État civil saisi manuellement (on ignore l'ancien "Décédé")
    try:
        ec = (member["etat_civil"] or "").strip() if "etat_civil" in member.keys() else ""
    except Exception:
        ec = ""
    if ec and ec not in ("Décédé", "Décédée"):
        return ec

    spouses = list(spouses or [])

    # 2. Veuvage explicite via deces_conjoint (date du décès du conjoint)
    try:
        deces_conjoint_val = (member["deces_conjoint"] or "").strip() if "deces_conjoint" in member.keys() else ""
    except Exception:
        deces_conjoint_val = ""
    member_death = _death_date(member)
    if deces_conjoint_val and _re.fullmatch(r'\d{4}-\d{2}-\d{2}', deces_conjoint_val):
        import datetime
        try:
            dc = datetime.date.fromisoformat(deces_conjoint_val)
        except Exception:
            dc = None
        # Veuf seulement si le conjoint est mort avant le membre (ou membre vivant)
        if dc and (member_death is None or dc <= member_death):
            return feminine("Veuf", "Veuve", "Veuf/Veuve")

    # 3. Calcul automatique via conjoints liés
    if not spouses:
        return "Célibataire"

    # Veuf si AU MOINS un conjoint est décédé avant le membre (par dates),
    # ou décédé alors que le membre est vivant.
    member_alive = not is_deceased(member)
    is_widowed = False
    for spouse in spouses:
        spouse_dead = is_deceased(spouse)
        if not spouse_dead:
            continue
        sp_death = _death_date(spouse)
        if member_alive:
            # Membre vivant + conjoint décédé → veuf (même si date du conjoint manquante)
            is_widowed = True
            break
        # Membre décédé : comparer les dates si possible
        if sp_death is not None and member_death is not None and sp_death <= member_death:
            is_widowed = True
            break

    if is_widowed:
        return feminine("Veuf", "Veuve", "Veuf/Veuve")

    return feminine("Marié", "Mariée", "Marié(e)")


# ── Traductions de valeurs générées (sexe, état civil) ──
SEXE_AR = {"Homme": "ذكر", "Femme": "أنثى"}
CIVIL_AR = {
    "Célibataire": "أعزب", "Célibataire_F": "عزباء", "Marié": "متزوج", "Mariée": "متزوجة", "Marié(e)": "متزوج/ة",
    "Divorcé": "مطلّق", "Divorcée": "مطلّقة", "Veuf": "أرمل", "Veuve": "أرملة",
    "Veuf/Veuve": "أرمل/ة", "Séparé": "منفصل", "Séparée": "منفصلة",
    "Décédé": "متوفى", "Décédée": "متوفاة",
}

CIVIL_EN = {
    "Célibataire": "Single", "Marié": "Married", "Mariée": "Married", "Marié(e)": "Married",
    "Divorcé": "Divorced", "Divorcée": "Divorced", "Veuf": "Widower", "Veuve": "Widow",
    "Veuf/Veuve": "Widowed", "Séparé": "Separated", "Séparée": "Separated",
    "Décédé": "Deceased", "Décédée": "Deceased",
}

CIVIL_ES = {
    "Célibataire": "Soltero/a", "Marié": "Casado", "Mariée": "Casada", "Marié(e)": "Casado/a",
    "Divorcé": "Divorciado", "Divorcée": "Divorciada", "Veuf": "Viudo", "Veuve": "Viuda",
    "Veuf/Veuve": "Viudo/a", "Séparé": "Separado", "Séparée": "Separada",
    "Décédé": "Fallecido", "Décédée": "Fallecida",
}

CIVIL_TR = {
    "Célibataire": "Bekâr", "Marié": "Evli", "Mariée": "Evli", "Marié(e)": "Evli",
    "Divorcé": "Boşanmış", "Divorcée": "Boşanmış", "Veuf": "Dul", "Veuve": "Dul",
    "Veuf/Veuve": "Dul", "Séparé": "Ayrı", "Séparée": "Ayrı",
    "Décédé": "Vefat etmiş", "Décédée": "Vefat etmiş",
}

def bi_value3(fr_value, ar_value, en_value, es_value=None, tr_value=None):
    """Span multi-lingue (FR/AR/EN/ES/TR) ; le JS i18n affiche la bonne langue."""
    fr = escape(fr_value or "")
    ar = escape(ar_value or fr_value or "")
    en = escape(en_value or fr_value or "")
    es = escape(es_value or en_value or fr_value or "")
    tr = escape(tr_value or en_value or fr_value or "")
    if not fr:
        return "—"
    if fr == ar and fr == en and fr == es and fr == tr:
        return fr
    return f'<span class="bi-name" data-fr="{fr}" data-ar="{ar}" data-en="{en}" data-es="{es}" data-tr="{tr}">{fr}</span>'


def bi_value(fr_value, ar_value):
    """Rend un span bilingue pour une valeur générée (le JS i18n affiche la bonne langue)."""
    fr = escape(fr_value or "")
    ar = escape(ar_value or fr_value or "")
    if not fr:
        return "—"
    if fr == ar:
        return fr
    return f'<span class="bi-name" data-fr="{fr}" data-ar="{ar}">{fr}</span>'

def sexe_bilingual(sexe):
    return bi_value(sexe, SEXE_AR.get((sexe or "").strip(), sexe))

def civil_bilingual(cs, sexe=None):
    """Traduit l'état civil en tenant compte du sexe pour l'arabe (أعزب / عزباء)."""
    k = (cs or "").strip()
    # Pour le célibat en arabe : distinction masculine / féminine
    if k == "Célibataire" and sexe == "Femme":
        ar_val = CIVIL_AR.get("Célibataire_F", "عزباء")
    else:
        ar_val = CIVIL_AR.get(k, cs)
    return bi_value3(cs, ar_val, CIVIL_EN.get(k, cs),
                     CIVIL_ES.get(k, cs), CIVIL_TR.get(k, cs))


# ── Liste des pays (label FR, code ISO 2) ──────────────────────────────────
COUNTRIES = [
    ("AF","Afghanistan"),("ZA","Afrique du Sud"),("AL","Albanie"),("DZ","Algérie"),
    ("DE","Allemagne"),("AD","Andorre"),("AO","Angola"),("AG","Antigua-et-Barbuda"),
    ("SA","Arabie saoudite"),("AR","Argentine"),("AM","Arménie"),("AU","Australie"),
    ("AT","Autriche"),("AZ","Azerbaïdjan"),("BS","Bahamas"),("BH","Bahreïn"),
    ("BD","Bangladesh"),("BB","Barbade"),("BY","Biélorussie"),("BE","Belgique"),
    ("BZ","Belize"),("BJ","Bénin"),("BT","Bhoutan"),("BO","Bolivie"),
    ("BA","Bosnie-Herzégovine"),("BW","Botswana"),("BR","Brésil"),("BN","Brunei"),
    ("BG","Bulgarie"),("BF","Burkina Faso"),("BI","Burundi"),("KH","Cambodge"),
    ("CM","Cameroun"),("CA","Canada"),("CV","Cap-Vert"),("CF","Centrafrique"),
    ("CL","Chili"),("CN","Chine"),("CY","Chypre"),("CO","Colombie"),
    ("KM","Comores"),("CG","Congo"),("CD","Congo (RDC)"),("KR","Corée du Sud"),
    ("KP","Corée du Nord"),("CR","Costa Rica"),("CI","Côte d'Ivoire"),("HR","Croatie"),
    ("CU","Cuba"),("DK","Danemark"),("DJ","Djibouti"),("DM","Dominique"),
    ("EG","Égypte"),("AE","Émirats arabes unis"),("EC","Équateur"),("ER","Érythrée"),
    ("ES","Espagne"),("EE","Estonie"),("SZ","Eswatini"),("ET","Éthiopie"),
    ("FJ","Fidji"),("FI","Finlande"),("FR","France"),("GA","Gabon"),
    ("GM","Gambie"),("GE","Géorgie"),("GH","Ghana"),("GR","Grèce"),
    ("GD","Grenade"),("GT","Guatemala"),("GN","Guinée"),("GW","Guinée-Bissau"),
    ("GQ","Guinée équatoriale"),("GY","Guyana"),("HT","Haïti"),("HN","Honduras"),
    ("HU","Hongrie"),("IN","Inde"),("ID","Indonésie"),("IQ","Irak"),
    ("IR","Iran"),("IE","Irlande"),("IS","Islande"),("IL","Israël"),
    ("IT","Italie"),("JM","Jamaïque"),("JP","Japon"),("JO","Jordanie"),
    ("KZ","Kazakhstan"),("KE","Kenya"),("KG","Kirghizistan"),("KI","Kiribati"),
    ("KW","Koweït"),("LA","Laos"),("LS","Lesotho"),("LV","Lettonie"),
    ("LB","Liban"),("LR","Libéria"),("LY","Libye"),("LI","Liechtenstein"),
    ("LT","Lituanie"),("LU","Luxembourg"),("MK","Macédoine du Nord"),("MG","Madagascar"),
    ("MY","Malaisie"),("MW","Malawi"),("MV","Maldives"),("ML","Mali"),
    ("MT","Malte"),("MA","Maroc"),("MH","Marshall"),("MR","Mauritanie"),
    ("MU","Maurice"),("MX","Mexique"),("FM","Micronésie"),("MD","Moldavie"),
    ("MC","Monaco"),("MN","Mongolie"),("ME","Monténégro"),("MZ","Mozambique"),
    ("MM","Myanmar"),("NA","Namibie"),("NR","Nauru"),("NP","Népal"),
    ("NI","Nicaragua"),("NE","Niger"),("NG","Nigéria"),("NO","Norvège"),
    ("NZ","Nouvelle-Zélande"),("OM","Oman"),("UG","Ouganda"),("UZ","Ouzbékistan"),
    ("PK","Pakistan"),("PW","Palaos"),("PA","Panama"),("PG","Papouasie-Nouvelle-Guinée"),
    ("PY","Paraguay"),("NL","Pays-Bas"),("PE","Pérou"),("PH","Philippines"),
    ("PL","Pologne"),("PT","Portugal"),("QA","Qatar"),("RO","Roumanie"),
    ("GB","Royaume-Uni"),("RU","Russie"),("RW","Rwanda"),("KN","Saint-Kitts-et-Nevis"),
    ("LC","Sainte-Lucie"),("VC","Saint-Vincent-et-les-Grenadines"),("WS","Samoa"),
    ("SM","Saint-Marin"),("ST","São Tomé-et-Príncipe"),("SN","Sénégal"),
    ("RS","Serbie"),("SC","Seychelles"),("SL","Sierra Leone"),("SG","Singapour"),
    ("SK","Slovaquie"),("SI","Slovénie"),("SO","Somalie"),("SD","Soudan"),
    ("SS","Soudan du Sud"),("LK","Sri Lanka"),("SE","Suède"),("CH","Suisse"),
    ("SR","Suriname"),("SY","Syrie"),("TJ","Tadjikistan"),("TZ","Tanzanie"),
    ("TD","Tchad"),("CZ","Tchéquie"),("TH","Thaïlande"),("TL","Timor oriental"),
    ("TG","Togo"),("TO","Tonga"),("TT","Trinité-et-Tobago"),("TN","Tunisie"),
    ("TM","Turkménistan"),("TR","Turquie"),("TV","Tuvalu"),("UA","Ukraine"),
    ("UY","Uruguay"),("VU","Vanuatu"),("VE","Venezuela"),("VN","Viêt Nam"),
    ("YE","Yémen"),("ZM","Zambie"),("ZW","Zimbabwe"),
]
COUNTRIES_OPTS = "".join(f'<option value="{escape(name)}">{escape(name)}</option>' for code, name in COUNTRIES)

# ── Nationalités (gentilés) multilingues FR / AR / EN / ES / TR ───────────────
# Clé de normalisation = forme française masculine en minuscules, sans accents,
# sans le « e » final du féminin. Permet de reconnaître « Tunisienne »,
# « Tunisien », « tunisien », « TUNISIENNE » comme une seule entrée.
# Chaque valeur = (FR, AR, EN, ES, TR). Le FR affiché reprend la forme féminine
# usuelle (la plus fréquente pour une « nationalité »).
NATIONALITIES = {
    "tunisien":     ("Tunisienne",      "تونسية",      "Tunisian",      "Tunecina",       "Tunuslu"),
    "algerien":     ("Algérienne",      "جزائرية",     "Algerian",      "Argelina",       "Cezayirli"),
    "marocain":     ("Marocaine",       "مغربية",      "Moroccan",      "Marroquí",       "Faslı"),
    "libyen":       ("Libyenne",        "ليبية",       "Libyan",        "Libia",          "Libyalı"),
    "egyptien":     ("Égyptienne",      "مصرية",       "Egyptian",      "Egipcia",        "Mısırlı"),
    "mauritanien":  ("Mauritanienne",   "موريتانية",   "Mauritanian",   "Mauritana",      "Moritanyalı"),
    "saoudien":     ("Saoudienne",      "سعودية",      "Saudi",         "Saudí",          "Suudi"),
    "emirati":      ("Émiratie",        "إماراتية",    "Emirati",       "Emiratí",        "BAE'li"),
    "qatari":       ("Qatarie",         "قطرية",       "Qatari",        "Catarí",         "Katarlı"),
    "koweitien":    ("Koweïtienne",     "كويتية",      "Kuwaiti",       "Kuwaití",        "Kuveytli"),
    "bahreini":     ("Bahreïnie",       "بحرينية",     "Bahraini",      "Bareiní",        "Bahreynli"),
    "omanais":      ("Omanaise",        "عُمانية",     "Omani",         "Omaní",          "Ummanlı"),
    "yemenite":     ("Yéménite",        "يمنية",       "Yemeni",        "Yemení",         "Yemenli"),
    "jordanien":    ("Jordanienne",     "أردنية",      "Jordanian",     "Jordana",        "Ürdünlü"),
    "libanais":     ("Libanaise",       "لبنانية",     "Lebanese",      "Libanesa",       "Lübnanlı"),
    "syrien":       ("Syrienne",        "سورية",       "Syrian",        "Siria",          "Suriyeli"),
    "irakien":      ("Irakienne",       "عراقية",      "Iraqi",         "Iraquí",         "Iraklı"),
    "palestinien":  ("Palestinienne",   "فلسطينية",    "Palestinian",   "Palestina",      "Filistinli"),
    "soudanais":    ("Soudanaise",      "سودانية",     "Sudanese",      "Sudanesa",       "Sudanlı"),
    "francais":     ("Française",       "فرنسية",      "French",        "Francesa",       "Fransız"),
    "italien":      ("Italienne",       "إيطالية",     "Italian",       "Italiana",       "İtalyan"),
    "espagnol":     ("Espagnole",       "إسبانية",     "Spanish",       "Española",       "İspanyol"),
    "allemand":     ("Allemande",       "ألمانية",     "German",        "Alemana",        "Alman"),
    "belge":        ("Belge",           "بلجيكية",     "Belgian",       "Belga",          "Belçikalı"),
    "suisse":       ("Suisse",          "سويسرية",     "Swiss",         "Suiza",          "İsviçreli"),
    "britannique":  ("Britannique",     "بريطانية",    "British",       "Británica",      "İngiliz"),
    "anglais":      ("Anglaise",        "إنجليزية",    "English",       "Inglesa",        "İngiliz"),
    "portugais":    ("Portugaise",      "برتغالية",    "Portuguese",    "Portuguesa",     "Portekizli"),
    "neerlandais":  ("Néerlandaise",    "هولندية",     "Dutch",         "Neerlandesa",    "Hollandalı"),
    "americain":    ("Américaine",      "أمريكية",     "American",      "Estadounidense", "Amerikalı"),
    "canadien":     ("Canadienne",      "كندية",       "Canadian",      "Canadiense",     "Kanadalı"),
    "turc":         ("Turque",          "تركية",       "Turkish",       "Turca",          "Türk"),
    "russe":        ("Russe",           "روسية",       "Russian",       "Rusa",           "Rus"),
    "chinois":      ("Chinoise",        "صينية",       "Chinese",       "China",          "Çinli"),
    "japonais":     ("Japonaise",       "يابانية",     "Japanese",      "Japonesa",       "Japon"),
    "indien":       ("Indienne",        "هندية",       "Indian",        "India",          "Hintli"),
    "senegalais":   ("Sénégalaise",     "سنغالية",     "Senegalese",    "Senegalesa",     "Senegalli"),
    "ivoirien":     ("Ivoirienne",      "إيفوارية",    "Ivorian",       "Marfileña",      "Fildişili"),
    "malien":       ("Malienne",        "مالية",       "Malian",        "Maliense",       "Malili"),
    "nigerien":     ("Nigérienne",      "نيجرية",      "Nigerien",      "Nigerina",       "Nijerli"),
    "camerounais":  ("Camerounaise",    "كاميرونية",   "Cameroonian",   "Camerunesa",     "Kamerunlu"),
    "ethiopien":    ("Éthiopienne",     "إثيوبية",     "Ethiopian",     "Etíope",         "Etiyopyalı"),
    "grec":         ("Grecque",         "يونانية",     "Greek",         "Griega",         "Yunan"),
    "polonais":     ("Polonaise",       "بولندية",     "Polish",        "Polaca",         "Polonyalı"),
    "suedois":      ("Suédoise",        "سويدية",      "Swedish",       "Sueca",          "İsveçli"),
    "bresilien":    ("Brésilienne",     "برازيلية",    "Brazilian",     "Brasileña",      "Brezilyalı"),
    "argentin":     ("Argentine",       "أرجنتينية",   "Argentine",     "Argentina",      "Arjantinli"),
    "mexicain":     ("Mexicaine",       "مكسيكية",     "Mexican",       "Mexicana",       "Meksikalı"),
    "australien":   ("Australienne",    "أسترالية",    "Australian",    "Australiana",    "Avustralyalı"),
}

# Synonymes / variantes orthographiques → clé canonique ci-dessus.
_NATIONALITY_ALIASES = {
    "tunisie": "tunisien", "tunisian": "tunisien", "tunecino": "tunisien", "تونسي": "tunisien",
    "algerie": "algerien", "algerian": "algerien", "جزائري": "algerien",
    "maroc": "marocain", "moroccan": "marocain", "مغربي": "marocain",
    "egypte": "egyptien", "egyptian": "egyptien", "مصري": "egyptien",
    "france": "francais", "french": "francais", "francaise": "francais", "فرنسي": "francais",
    "uae": "emirati", "emirien": "emirati", "emirienne": "emirati",
    "anglaise": "anglais", "uk": "britannique", "english": "anglais",
    "usa": "americain", "etats-unis": "americain", "american": "americain", "أمريكي": "americain",
    "turquie": "turc", "turque": "turc", "türk": "turc", "تركي": "turc",
    "espagne": "espagnol", "espagnole": "espagnol", "spanish": "espagnol",
    "italie": "italien", "italian": "italien",
    "allemagne": "allemand", "german": "allemand",
    "palestine": "palestinien", "فلسطيني": "palestinien",
    "liban": "libanais", "لبناني": "libanais",
    "syrie": "syrien", "سوري": "syrien",
}


def _norm_nat_text(value):
    """Normalise une saisie : minuscules + suppression des accents/diacritiques.
    Pour l'arabe (pas de casse), retire aussi les marques de voyelles courtes."""
    import unicodedata
    raw = " ".join(str(value or "").split()).strip()
    if not raw:
        return ""
    return "".join(
        c for c in unicodedata.normalize("NFD", raw.casefold())
        if unicodedata.category(c) != "Mn"
    )


# Index inverse : toute forme connue (FR masc./fém., AR, EN, ES, TR + alias)
# -> clé canonique. Construit une seule fois au chargement du module.
_NATIONALITY_INDEX = {}
for _ck, _vals in NATIONALITIES.items():
    _NATIONALITY_INDEX[_ck] = _ck                       # clé canonique elle-même
    for _form in _vals:                                  # FR, AR, EN, ES, TR affichés
        _NATIONALITY_INDEX[_norm_nat_text(_form)] = _ck
for _alias, _ck in _NATIONALITY_ALIASES.items():
    _NATIONALITY_INDEX[_norm_nat_text(_alias)] = _ck


def _nationality_key(value):
    """Réduit une saisie de nationalité à sa clé canonique. Reconnaît les formes
    masculines/féminines françaises, ainsi que les libellés AR/EN/ES/TR.
    Renvoie None si non reconnue."""
    folded = _norm_nat_text(value)
    if not folded:
        return None
    # 1) Correspondance directe (clé, libellé d'une langue, ou alias).
    if folded in _NATIONALITY_INDEX:
        return _NATIONALITY_INDEX[folded]
    # 2) Dérivations féminin -> masculin pour le français.
    #    Ordre important : du suffixe le plus spécifique au plus général.
    fem_rules = [
        ("ienne", "ien"),   # tunisienne -> tunisien
        ("aine", "ain"),    # marocaine -> marocain, americaine -> americain
        ("ine", "in"),      # argentine -> argentin
        ("aise", "ais"),    # libanaise -> libanais, senegalaise -> senegalais
        ("oise", "ois"),    # chinoise -> chinois, suedoise -> suedois
        ("ole", "ol"),      # espagnole -> espagnol
        (" enne", "en"),    # (sécurité)
        ("que", "c"),       # grecque -> grec, turque -> turc
        ("e", ""),          # belge/russe/suisse (déjà gérés) + repli générique
    ]
    for suf, repl in fem_rules:
        if folded.endswith(suf):
            cand = folded[:-len(suf)] + repl
            if cand in _NATIONALITY_INDEX:
                return _NATIONALITY_INDEX[cand]
    return None


def nationality_bilingual(value):
    """Rend un span .bi-name multilingue pour une nationalité saisie.
    Si la nationalité est reconnue, elle se traduit automatiquement au
    changement de langue. Sinon, la saisie d'origine est conservée telle quelle."""
    key = _nationality_key(value)
    if key is None:
        # Non reconnue : afficher la valeur brute (pas de traduction possible).
        return escape(" ".join(str(value or "").split()).strip())
    fr, ar, en, es, tr = NATIONALITIES[key]
    return bi_value3(fr, ar, en, es, tr)


# Libellés de nationalités par langue (pour la liste déroulante de saisie).
# Triés alphabétiquement dans chaque langue.
NATIONALITY_LABELS = {
    "fr": sorted({v[0] for v in NATIONALITIES.values()}),
    "ar": sorted({v[1] for v in NATIONALITIES.values()}),
    "en": sorted({v[2] for v in NATIONALITIES.values()}),
    "es": sorted({v[3] for v in NATIONALITIES.values()}),
    "tr": sorted({v[4] for v in NATIONALITIES.values()}),
}
import json as _json_nat
NATIONALITY_LABELS_JSON = _json_nat.dumps(NATIONALITY_LABELS, ensure_ascii=False)


# ── Noms de pays en arabe (nom FR exact de COUNTRIES -> nom AR) ───────────────
# Couvre le Maghreb, le monde arabe, l'Europe et les principaux pays. Pour les
# pays absents, on retombe sur la translittération phonétique.
COUNTRIES_AR = {
    "Tunisie": "تونس", "Algérie": "الجزائر", "Maroc": "المغرب", "Libye": "ليبيا",
    "Égypte": "مصر", "Mauritanie": "موريتانيا", "Arabie saoudite": "السعودية",
    "Émirats arabes unis": "الإمارات العربية المتحدة", "Qatar": "قطر", "Koweït": "الكويت",
    "Bahreïn": "البحرين", "Oman": "عُمان", "Yémen": "اليمن", "Jordanie": "الأردن",
    "Liban": "لبنان", "Syrie": "سوريا", "Irak": "العراق", "Soudan": "السودان",
    "Soudan du Sud": "جنوب السودان", "Comores": "جزر القمر", "Djibouti": "جيبوتي",
    "Somalie": "الصومال", "France": "فرنسا", "Italie": "إيطاليا", "Espagne": "إسبانيا",
    "Allemagne": "ألمانيا", "Belgique": "بلجيكا", "Suisse": "سويسرا", "Pays-Bas": "هولندا",
    "Royaume-Uni": "المملكة المتحدة", "Portugal": "البرتغال", "Grèce": "اليونان",
    "Autriche": "النمسا", "Suède": "السويد", "Norvège": "النرويج", "Danemark": "الدنمارك",
    "Finlande": "فنلندا", "Irlande": "أيرلندا", "Pologne": "بولندا", "Russie": "روسيا",
    "Ukraine": "أوكرانيا", "Turquie": "تركيا", "Chypre": "قبرص", "Malte": "مالطا",
    "États-Unis": "الولايات المتحدة", "Canada": "كندا", "Mexique": "المكسيك",
    "Brésil": "البرازيل", "Argentine": "الأرجنتين", "Chili": "تشيلي", "Chine": "الصين",
    "Japon": "اليابان", "Corée du Sud": "كوريا الجنوبية", "Inde": "الهند",
    "Pakistan": "باكستان", "Indonésie": "إندونيسيا", "Malaisie": "ماليزيا",
    "Iran": "إيران", "Afghanistan": "أفغانستان", "Sénégal": "السنغال",
    "Côte d'Ivoire": "ساحل العاج", "Mali": "مالي", "Niger": "النيجر", "Tchad": "تشاد",
    "Cameroun": "الكاميرون", "Nigéria": "نيجيريا", "Ghana": "غانا", "Kenya": "كينيا",
    "Éthiopie": "إثيوبيا", "Tanzanie": "تنزانيا", "Afrique du Sud": "جنوب أفريقيا",
    "Australie": "أستراليا", "Nouvelle-Zélande": "نيوزيلندا",
}
# Index inverse (nom AR normalisé -> nom FR exact) pour le sens arabe -> français.
_COUNTRIES_FR_FROM_AR = {ar.strip(): fr for fr, ar in COUNTRIES_AR.items()}


# ── Noms de villes en arabe (ville FR -> ville AR) ────────────────────────────
# Principales villes tunisiennes + quelques capitales. Repli phonétique sinon.
CITIES_AR = {
    "tunis": "تونس", "ariana": "أريانة", "ben arous": "بن عروس", "manouba": "منوبة",
    "nabeul": "نابل", "hammamet": "الحمامات", "zaghouan": "زغوان", "bizerte": "بنزرت",
    "beja": "باجة", "béja": "باجة", "jendouba": "جندوبة", "kef": "الكاف", "le kef": "الكاف",
    "siliana": "سليانة", "sousse": "سوسة", "monastir": "المنستير", "mahdia": "المهدية",
    "sfax": "صفاقس", "kairouan": "القيروان", "kasserine": "القصرين",
    "sidi bouzid": "سيدي بوزيد", "gabes": "قابس", "gabès": "قابس", "medenine": "مدنين",
    "tataouine": "تطاوين", "gafsa": "قفصة", "tozeur": "توزر", "kebili": "قبلي",
    "la marsa": "المرسى", "carthage": "قرطاج", "marsa": "المرسى", "rades": "رادس",
    "rades": "رادس", "djerba": "جربة", "houmt souk": "حومة السوق", "douz": "دوز",
    "paris": "باريس", "marseille": "مرسيليا", "lyon": "ليون", "rome": "روما",
    "madrid": "مدريد", "le caire": "القاهرة", "alger": "الجزائر", "casablanca": "الدار البيضاء",
    "rabat": "الرباط", "tripoli": "طرابلس", "londres": "لندن", "berlin": "برلين",
}
_CITIES_FR_FROM_AR = {ar.strip(): fr for fr, ar in CITIES_AR.items()}


def country_to_arabic(name_fr):
    """Nom de pays français -> arabe. Dictionnaire puis translittération."""
    n = " ".join(str(name_fr or "").split()).strip()
    if not n:
        return ""
    if n in COUNTRIES_AR:
        return COUNTRIES_AR[n]
    return transliterate_to_arabic(n)


def country_to_french(name_ar):
    """Nom de pays arabe -> français (nom officiel de la liste si reconnu)."""
    n = " ".join(str(name_ar or "").split()).strip()
    if not n:
        return ""
    if n in _COUNTRIES_FR_FROM_AR:
        return _COUNTRIES_FR_FROM_AR[n]
    return transliterate_to_french(n)


def city_to_arabic(name_fr):
    """Nom de ville français -> arabe. Dictionnaire puis translittération."""
    n = " ".join(str(name_fr or "").split()).strip()
    if not n:
        return ""
    if n.casefold() in CITIES_AR:
        return CITIES_AR[n.casefold()]
    return transliterate_to_arabic(n)


def city_to_french(name_ar):
    """Nom de ville arabe -> français. Dictionnaire (avec casse Titre) puis phonétique."""
    n = " ".join(str(name_ar or "").split()).strip()
    if not n:
        return ""
    if n in _CITIES_FR_FROM_AR:
        return _CITIES_FR_FROM_AR[n].title()
    return transliterate_to_french(n)


def nationality_to_lang(value, lang):
    """Convertit une nationalité saisie vers la forme d'une langue cible
    ('fr' ou 'ar'). Si non reconnue : translittération (ar) ou valeur brute (fr)."""
    key = _nationality_key(value)
    idx = {"fr": 0, "ar": 1, "en": 2, "es": 3, "tr": 4}.get(lang, 0)
    if key is not None:
        return NATIONALITIES[key][idx]
    raw = " ".join(str(value or "").split()).strip()
    if lang == "ar":
        return transliterate_to_arabic(raw)
    if lang == "fr":
        return transliterate_to_french(raw) if any('\u0600' <= c <= '\u06FF' for c in raw) else raw
    return raw


# ── Translittération français → arabe (proposition modifiable) ──
# Dictionnaire de prénoms/noms tunisiens courants, puis translittération
# lettre-à-lettre en secours. Le résultat reste une suggestion à corriger.
NAME_AR_DICT = {
    "mohamed": "محمد", "mohammed": "محمد", "moh": "محمد", "mohamad": "محمد",
    "ahmed": "أحمد", "ali": "علي", "naceur": "الناصر", "nasser": "الناصر",
    "abdelaziz": "عبد العزيز", "abdel": "عبد", "abdallah": "عبد الله",
    "belgacem": "بلقاسم", "sami": "سامي", "anas": "أنس", "iheb": "إيهاب",
    "amine": "أمين", "yosra": "يسرى", "ferdaous": "فردوس", "cherifa": "شريفة",
    "raja": "رجاء", "asma": "أسماء", "feten": "فاتن", "nejia": "نجية",
    "zohra": "زهرة", "fatma": "فاطمة", "leila": "ليلى", "salma": "سلمى",
    "ben": "بن", "amor": "عمر", "omar": "عمر", "ghedamsi": "الغدامسي",
    "ayari": "العياري", "bchir": "بشير", "dridi": "الدريدي", "trabelsi": "الطرابلسي",
    "dahani": "دهاني", "larnaout": "الأرناؤوط",
    "triaa": "تريعة", "neitrahou": "نايت راحو", "rouached": "رواشد",
    "khaled": "خالد", "youssef": "يوسف", "ridha": "رضا", "habib": "الحبيب",
    "monia": "منية", "sonia": "سنية", "rim": "ريم", "ines": "إيناس",
    "hedi": "الهادي", "taoufik": "توفيق", "mongi": "المنجي", "slim": "سليم",
    "kamel": "كمال", "lotfi": "لطفي", "hichem": "هشام", "fethi": "فتحي",
    "imed": "عماد", "walid": "وليد", "wassim": "وسيم", "nidhal": "نضال",
    "sabri": "صبري", "karim": "كريم", "amira": "أميرة", "hela": "هالة",
    "olfa": "ألفة", "samira": "سميرة", "najwa": "نجوى", "wafa": "وفاء",
}

# Digraphes (à tester avant les lettres simples)
_TRANSLIT_DIGRAPHS = [
    ("tch", "تش"), ("sch", "ش"), ("kh", "خ"), ("gh", "غ"), ("ch", "ش"),
    ("sh", "ش"), ("th", "ث"), ("dh", "ذ"), ("ph", "ف"), ("ou", "و"),
    ("ai", "اي"), ("ei", "اي"), ("au", "و"), ("eau", "و"),
]
_TRANSLIT_SINGLE = {
    "a": "ا", "b": "ب", "c": "ك", "d": "د", "e": "", "f": "ف", "g": "ق",
    "h": "ه", "i": "ي", "j": "ج", "k": "ك", "l": "ل", "m": "م", "n": "ن",
    "o": "و", "p": "ب", "q": "ق", "r": "ر", "s": "س", "t": "ت", "u": "و",
    "v": "ف", "w": "و", "x": "كس", "y": "ي", "z": "ز",
}

def normalize_name(value):
    """Clé de regroupement d'un nom de famille, insensible à la casse et aux
    espaces multiples, pour que « BEN AMOR », « Ben Amor » et « ben  amor »
    soient traités comme un seul et même nom dans le filtre de l'arbre."""
    return " ".join(str(value or "").split()).casefold()


def transliterate_word_to_arabic(word):
    """Translittère un mot latin en arabe (approximation). Utilise d'abord le
    dictionnaire, puis une conversion lettre-à-lettre."""
    w = (word or "").strip()
    if not w:
        return ""
    key = w.casefold()
    if key in NAME_AR_DICT:
        return NAME_AR_DICT[key]
    s = key
    out = []
    i = 0
    while i < len(s):
        matched = False
        for dg, ar in _TRANSLIT_DIGRAPHS:
            if s.startswith(dg, i):
                out.append(ar)
                i += len(dg)
                matched = True
                break
        if matched:
            continue
        ch = s[i]
        out.append(_TRANSLIT_SINGLE.get(ch, ch if not ch.isalpha() else ""))
        i += 1
    return "".join(out)

def transliterate_to_arabic(text):
    """Translittère une expression (plusieurs mots) en arabe.
    Gère d'abord les noms composés connus (ex: « BEN AMOR » → « بن عمر »)."""
    if not text:
        return ""
    # Noms composés (clé = expression entière en minuscules)
    composite = {
        "ben amor": "بن عمر",
        "ben amar": "بن عمر",
    }
    whole = " ".join(str(text).split()).casefold()
    if whole in composite:
        return composite[whole]
    parts = [transliterate_word_to_arabic(p) for p in str(text).split()]
    return " ".join(p for p in parts if p)


# ── Translittération arabe → français (proposition modifiable) ──
# Dictionnaire inverse construit à partir de NAME_AR_DICT, complété par une
# conversion lettre-à-lettre de secours. Le résultat reste une suggestion.
def _build_ar_fr_dict():
    d = {}
    for fr, ar in NAME_AR_DICT.items():
        # On garde la première graphie française rencontrée pour chaque mot arabe.
        d.setdefault(ar, fr.capitalize())
    return d

_AR_FR_DICT = _build_ar_fr_dict()

# Digraphes arabes (à tester avant les lettres simples)
_TRANSLIT_AR_DIGRAPHS = [
    ("تش", "tch"), ("اي", "ai"),
]
_TRANSLIT_AR_SINGLE = {
    "ا": "a", "أ": "a", "إ": "i", "آ": "a", "ء": "", "ؤ": "ou", "ئ": "i",
    "ب": "b", "ت": "t", "ث": "th", "ج": "j", "ح": "h", "خ": "kh",
    "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "ch",
    "ص": "s", "ض": "dh", "ط": "t", "ظ": "dh", "ع": "a", "غ": "gh",
    "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n",
    "ه": "h", "ة": "a", "و": "ou", "ي": "i", "ى": "a",
    # Diacritiques (voyelles courtes) : ignorés
    "َ": "", "ُ": "", "ِ": "", "ّ": "", "ْ": "", "ً": "", "ٌ": "", "ٍ": "",
    "ـ": "",
}

def transliterate_word_to_french(word):
    """Translittère un mot arabe en français (approximation). Utilise d'abord le
    dictionnaire inverse, puis une conversion lettre-à-lettre."""
    w = (word or "").strip()
    if not w:
        return ""
    if w in _AR_FR_DICT:
        return _AR_FR_DICT[w]
    out = []
    i = 0
    while i < len(w):
        matched = False
        for dg, fr in _TRANSLIT_AR_DIGRAPHS:
            if w.startswith(dg, i):
                out.append(fr)
                i += len(dg)
                matched = True
                break
        if matched:
            continue
        ch = w[i]
        out.append(_TRANSLIT_AR_SINGLE.get(ch, ch if not _is_arabic_letter(ch) else ""))
        i += 1
    res = "".join(out)
    return res.capitalize() if res else ""

def _is_arabic_letter(ch):
    return "\u0600" <= ch <= "\u06FF"

def transliterate_to_french(text):
    """Translittère une expression arabe (plusieurs mots) en français.
    Gère d'abord les noms composés connus (ex: « بن عمر » → « Ben Amor »)."""
    if not text:
        return ""
    composite = {
        "بن عمر": "Ben Amor",
        "عبد العزيز": "Abdelaziz",
        "عبد الله": "Abdallah",
    }
    whole = " ".join(str(text).split())
    if whole in composite:
        return composite[whole]
    parts = [transliterate_word_to_french(p) for p in str(text).split()]
    return " ".join(p for p in parts if p)


def copy_photo_if_exists(source_path):
    if not source_path:
        return ""
    source = Path(source_path.strip().strip('"'))
    if not source.exists() or not source.is_file():
        return ""
    PHOTOS_DIR.mkdir(exist_ok=True)
    suffix = source.suffix.lower() or ".jpg"
    safe_stem = "".join(ch for ch in source.stem if ch.isalnum() or ch in "-_")[:40] or "photo"
    destination = PHOTOS_DIR / f"{int(time.time() * 1000)}_{safe_stem}{suffix}"
    shutil.copy2(source, destination)
    return str(destination)


class WebApp:
    def __init__(self, db_file=DB_FILE):
        PHOTOS_DIR.mkdir(exist_ok=True)
        self.db = Database(db_file)
        self.graph = FamilyTreeGraph(self.db)
        self.active_name_filter = []
        self.tree_view = "html"
        self.tree_scope = "all"
        self.focus_member_id = None
        self.include_spouses_in_tree = True
        self.show_civil_status = True
        self.show_deceased = True
        # État de la protection (licence + intégrité). Recalculé au démarrage
        # dans run_web_interface ; permet l'écran d'activation web.
        self.protection_ok = True
        # Imports en attente de validation : token -> data du fichier .mngf
        self._pending_imports = {}

    def set_active_name_filter(self, names=None):
        self.active_name_filter = [name for name in (names or []) if name]
        self.graph.set_name_filter(self.active_name_filter)

    def set_tree_view(self, tree_view=None):
        # L'application conserve le paramètre historique mais affiche l'arbre HTML
        # comme vue principale afin d'éviter tout doublon visuel.
        self.tree_view = "html"

    def set_tree_scope(self, scope=None, focus_member_id=None):
        self.tree_scope = scope if scope in {"all", "ancestors", "descendants", "both", "siblings", "connected"} else "all"
        self.focus_member_id = to_int_or_none(focus_member_id)
        if self.tree_scope != "all" and not self.focus_member_id:
            self.tree_scope = "all"

    def set_include_spouses_in_tree(self, include_spouses=True):
        self.include_spouses_in_tree = str(include_spouses).lower() not in {"0", "false", "non", "no"}

    def set_show_civil_status(self, show=True):
        self.show_civil_status = str(show).lower() not in {"0", "false", "non", "no"}

    def set_show_deceased(self, show=True):
        self.show_deceased = str(show).lower() not in {"0", "false", "non", "no"}

    def tree_query_params(self, scope=None, member_id=None, include_spouses=None, show_civil=None):
        params = []
        for name in self.active_name_filter:
            params.append(("nom", name))
        params.append(("view", "html"))
        params.append(("scope", scope or self.tree_scope))
        if member_id:
            params.append(("focus", str(member_id)))
        elif self.focus_member_id:
            params.append(("focus", str(self.focus_member_id)))
        if include_spouses is None:
            include_spouses = self.include_spouses_in_tree
        params.append(("spouses", "1" if include_spouses else "0"))
        if show_civil is None:
            show_civil = self.show_civil_status
        params.append(("civil", "1" if show_civil else "0"))
        params.append(("deceased", "1" if self.show_deceased else "0"))
        return params

    def tree_scope_link(self, scope, label, member_id=None, i18n_key=None, tooltip=None, tooltip_key=None):
        active = " is-active" if self.tree_scope == scope else ""
        extra = " both-btn" if scope == "both" else ""
        if scope == "siblings":
            extra += " siblings-btn"
        i18n_attr = f' data-i18n="{i18n_key}"' if i18n_key else ""
        title_attr = ""
        if tooltip:
            title_attr = f' title="{escape(tooltip)}"'
            if tooltip_key:
                title_attr += f' data-i18n-title="{tooltip_key}"'
        # Disabled uniquement s'il n'y a aucun membre du tout dans la base
        if scope != "all" and not member_id and not self.db.members():
            return f'<span class="tree-scope-btn is-disabled"{i18n_attr}{title_attr}>{escape(label)}</span>'
        href = "/?" + urllib.parse.urlencode(self.tree_query_params(scope, member_id))
        # Pour Ascendants / Descendants / Asc.+Desc. : si aucun membre n'est en
        # focus, le JS lit le membre choisi dans le sélecteur au clic.
        # Si le sélecteur est vide, applyTreeScope illumine le sélecteur (sans alert)
        # et navigue en 'all' pour ne jamais bloquer l'interface.
        if scope != "all" and not member_id:
            # Ajouter un tooltip invitant à choisir un membre si pas déjà un tooltip
            if not title_attr:
                tip = "Sélectionnez d'abord un membre dans la liste déroulante"
                title_attr = f' title="{escape(tip)}"'
            return (
                f'<a class="tree-scope-btn{extra}{active}"{i18n_attr}{title_attr} href="{href}" '
                f'onclick="return applyTreeScope(event, \'{scope}\')">{escape(label)}</a>'
            )
        return f'<a class="tree-scope-btn{extra}{active}"{i18n_attr}{title_attr} href="{href}">{escape(label)}</a>'

    def tree_spouse_link(self, include_spouses, label, i18n_key):
        href = "/?" + urllib.parse.urlencode(self.tree_query_params(include_spouses=include_spouses))
        active = " is-active" if self.include_spouses_in_tree == include_spouses else ""
        return f'<a class="tree-scope-btn spouse-toggle{active}" data-i18n="{i18n_key}" href="{href}">{escape(label)}</a>'

    def tree_spouse_toggle_link(self):
        return "".join([
            self.tree_spouse_link(True, "Afficher conjoints", "with_spouses"),
            self.tree_spouse_link(False, "Masquer conjoints", "without_spouses"),
        ])

    def tree_civil_toggle_link(self):
        href_show = "/?" + urllib.parse.urlencode(self.tree_query_params(show_civil=True))
        href_hide = "/?" + urllib.parse.urlencode(self.tree_query_params(show_civil=False))
        active_show = " is-active" if self.show_civil_status else ""
        active_hide = " is-active" if not self.show_civil_status else ""
        return (
            f'<a class="tree-scope-btn civil-toggle{active_show}" data-i18n="civil_on" href="{href_show}">Etat civil ON</a>'
            f'<a class="tree-scope-btn civil-toggle{active_hide}" data-i18n="civil_off" href="{href_hide}">Etat civil OFF</a>'
        )

    def tree_deceased_toggle_link(self):
        nb = sum(1 for m in self.db.members() if is_deceased_any(m))
        label_show = f"&#x2020; Décédés ({nb})"
        label_hide = f"&#x2020; Masquer décédés"
        href_show = "/?" + urllib.parse.urlencode(self.tree_query_params()) + "&deceased=1"
        href_hide = "/?" + urllib.parse.urlencode(self.tree_query_params()) + "&deceased=0"
        # Reconstruire proprement sans dupliquer deceased
        base = self.tree_query_params()
        base_no_dec = [(k, v) for k, v in base if k != "deceased"]
        href_show = "/?" + urllib.parse.urlencode(base_no_dec + [("deceased", "1")])
        href_hide = "/?" + urllib.parse.urlencode(base_no_dec + [("deceased", "0")])
        active_show = " is-active" if self.show_deceased else ""
        active_hide = " is-active" if not self.show_deceased else ""
        return (
            f'<a class="tree-scope-btn deceased-toggle{active_show}" data-i18n-deceased-count="{nb}" href="{href_show}">{label_show}</a>'
            f'<a class="tree-scope-btn deceased-toggle{active_hide}" data-i18n="hide_deceased" href="{href_hide}">{label_hide}</a>'
        )

    def scoped_member_ids(self, members):
        member_by_id = {m["id"]: m for m in members}
        if self.tree_scope == "all" or not self.focus_member_id or self.focus_member_id not in member_by_id:
            return set(member_by_id)

        ids = {self.focus_member_id}

        # Arbre du membre, limité en profondeur : nsab dموي (آباء/أبناء) sur
        # MAX_GEN générations vers le haut ET vers le bas, autour du membre choisi.
        # On ne saute PAS par les conjoints vers leurs propres familles : seuls
        # les liens parent <-> enfant propagent le parcours. Les conjoints directs
        # des membres retenus sont ajoutés en fin (sans propagation) si l'option
        # « afficher conjoints » est active.
        if self.tree_scope == "connected":
            MAX_GEN = 3  # 3 générations vers le haut et 3 vers le bas
            children_by_parent = {}
            for member in members:
                for parent_id in (member["pere_id"], member["mere_id"]):
                    if parent_id:
                        children_by_parent.setdefault(parent_id, []).append(member["id"])

            # Ascendants (jusqu'à MAX_GEN niveaux au-dessus)
            anc_frontier = {self.focus_member_id}
            for _ in range(MAX_GEN):
                next_frontier = set()
                for cur_id in anc_frontier:
                    cur = member_by_id.get(cur_id)
                    if not cur:
                        continue
                    for parent_id in (cur["pere_id"], cur["mere_id"]):
                        if parent_id in member_by_id and parent_id not in ids:
                            ids.add(parent_id)
                            next_frontier.add(parent_id)
                anc_frontier = next_frontier
                if not anc_frontier:
                    break

            # Descendants (jusqu'à MAX_GEN niveaux en dessous)
            desc_frontier = {self.focus_member_id}
            for _ in range(MAX_GEN):
                next_frontier = set()
                for cur_id in desc_frontier:
                    for child_id in children_by_parent.get(cur_id, []):
                        if child_id not in ids:
                            ids.add(child_id)
                            next_frontier.add(child_id)
                desc_frontier = next_frontier
                if not desc_frontier:
                    break

            # Frères et sœurs du membre (enfants de ses parents) — même niveau
            focus = member_by_id.get(self.focus_member_id)
            if focus:
                for parent_id in (focus["pere_id"], focus["mere_id"]):
                    for sib_id in children_by_parent.get(parent_id, []):
                        ids.add(sib_id)

            # Conjoints DIRECTS des membres retenus (sans propager vers leur
            # propre famille), uniquement si l'option est active.
            if self.include_spouses_in_tree:
                spouse_ids = set()
                for relation in self.db.spouse_relations():
                    a, b = relation["membre_id"], relation["conjoint_id"]
                    if a in ids and b in member_by_id:
                        spouse_ids.add(b)
                    if b in ids and a in member_by_id:
                        spouse_ids.add(a)
                ids |= spouse_ids
            return ids

        # Ancestors
        if self.tree_scope in ("ancestors", "both"):
            stack = [self.focus_member_id]
            while stack:
                current = member_by_id.get(stack.pop())
                if not current:
                    continue
                for parent_id in (current["pere_id"], current["mere_id"]):
                    if parent_id in member_by_id and parent_id not in ids:
                        ids.add(parent_id)
                        stack.append(parent_id)

        # Descendants
        if self.tree_scope in ("descendants", "both"):
            children_by_parent = {}
            for member in members:
                for parent_id in (member["pere_id"], member["mere_id"]):
                    if parent_id:
                        children_by_parent.setdefault(parent_id, []).append(member["id"])
            stack = [self.focus_member_id]
            while stack:
                current_id = stack.pop()
                for child_id in children_by_parent.get(current_id, []):
                    if child_id not in ids:
                        ids.add(child_id)
                        stack.append(child_id)

        # Frères et sœurs (membres partageant au moins un parent avec le focus)
        if self.tree_scope == "siblings":
            focus = member_by_id.get(self.focus_member_id)
            f_pere = focus["pere_id"] if focus else None
            f_mere = focus["mere_id"] if focus else None
            # On montre aussi les parents pour situer la fratrie dans l'arbre.
            for parent_id in (f_pere, f_mere):
                if parent_id in member_by_id:
                    ids.add(parent_id)
            if f_pere or f_mere:
                for member in members:
                    if member["id"] == self.focus_member_id:
                        continue
                    if (f_pere and member["pere_id"] == f_pere) or \
                       (f_mere and member["mere_id"] == f_mere):
                        ids.add(member["id"])

        # En mode « frères et sœurs », on n'ajoute PAS automatiquement les
        # conjoints : sinon les époux/épouses des frères et sœurs apparaîtraient
        # à tort comme membres de la fratrie. La fratrie = mêmes parents, point.
        if self.include_spouses_in_tree and self.tree_scope != "siblings":
            for relation in self.db.spouse_relations():
                if relation["membre_id"] in ids and relation["conjoint_id"] in member_by_id:
                    ids.add(relation["conjoint_id"])
                if relation["conjoint_id"] in ids and relation["membre_id"] in member_by_id:
                    ids.add(relation["membre_id"])
        return ids

    def members_for_tree(self):
        all_members = self.db.members()
        members = all_members
        # Le focus sur un membre (Ascendants/Descendants/Asc.+Desc.) et le filtre
        # par nom sont deux modes distincts : si un focus est actif, il prime et
        # le filtre par nom est ignoré, pour éviter une intersection vide qui
        # afficherait l'arbre d'un membre absent du nom filtré.
        focus_active = self.tree_scope != "all" and self.focus_member_id
        if self.active_name_filter and not focus_active:
            wanted = {normalize_name(n) for n in self.active_name_filter}
            members = [m for m in members if normalize_name(m["nom"]) in wanted]
        scoped_ids = self.scoped_member_ids(members)
        result = [m for m in members if m["id"] in scoped_ids]
        # Ajouter les conjoints depuis toute la base (pas seulement les membres
        # filtrés par nom) pour ne pas perdre FAOUZIA BEN AMOR conjoint de
        # MONDHER BEN ROMDHANE quand le filtre nom = "BEN ROMDHANE".
        if self.include_spouses_in_tree and self.active_name_filter and not focus_active:
            all_by_id = {m["id"]: m for m in all_members}
            result_ids = {m["id"] for m in result}
            extra = []
            for relation in self.db.spouse_relations():
                a, b = relation["membre_id"], relation["conjoint_id"]
                if a in result_ids and b not in result_ids and b in all_by_id:
                    extra.append(all_by_id[b])
                    result_ids.add(b)
                if b in result_ids and a not in result_ids and a in all_by_id:
                    extra.append(all_by_id[a])
                    result_ids.add(a)
            result = result + extra
        # Filtrer les décédés APRÈS l'inclusion des conjoints pour ne pas
        # perdre un conjoint vivant dont le partenaire aurait été filtré,
        # ni masquer un conjoint décédé qui serait affiché en mini-carte.
        if not self.show_deceased:
            living_ids = {m["id"] for m in result if not is_deceased_any(m)}
            spouse_ids_to_keep = set()
            if self.include_spouses_in_tree:
                for relation in self.db.spouse_relations():
                    a, b = relation["membre_id"], relation["conjoint_id"]
                    if a in living_ids:
                        spouse_ids_to_keep.add(b)
                    if b in living_ids:
                        spouse_ids_to_keep.add(a)
            result = [m for m in result if not is_deceased_any(m) or m["id"] in spouse_ids_to_keep]
        return result

    def save_uploaded_photo_bytes(self, filename, content):
        if not filename or not content:
            return ""

        original_name = Path(filename).name
        suffix = Path(original_name).suffix.lower() or ".jpg"
        safe_stem = "".join(ch for ch in Path(original_name).stem if ch.isalnum() or ch in "-_")[:40] or "photo"
        destination = PHOTOS_DIR / f"{int(time.time() * 1000)}_{safe_stem}{suffix}"

        PHOTOS_DIR.mkdir(exist_ok=True)
        destination.write_bytes(content)

        return str(destination)

    def parse_multipart_form(self, handler, content_type):
        length = int(handler.headers.get("Content-Length", 0))
        raw_body = handler.rfile.read(length)
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + raw_body
        )
        fields = {}
        files = {}

        for part in message.iter_parts():
            disposition = part.get_content_disposition()
            if disposition != "form-data":
                continue

            name = part.get_param("name", header="content-disposition")
            if not name:
                continue

            filename = part.get_filename()
            content = part.get_payload(decode=True) or b""
            if filename:
                files[name] = {"filename": filename, "content": content}
                continue

            charset = part.get_content_charset() or "utf-8"
            fields.setdefault(name, []).append(content.decode(charset, errors="replace").strip())

        return fields, files

    def parse_post(self, handler):
        content_type = handler.headers.get("Content-Type", "")

        if content_type.startswith("multipart/form-data"):
            data, files = self.parse_multipart_form(handler, content_type)

            def get(key):
                values = data.get(key, [])
                return (values[0] if values else "").strip()

            def get_all(key):
                return [value.strip() for value in data.get(key, []) if value.strip()]

            old_photo = get("old_photo_path")
            photo_path = old_photo

            uploaded_file = files.get("photo_file")
            if uploaded_file:
                uploaded = self.save_uploaded_photo_bytes(uploaded_file["filename"], uploaded_file["content"])
                if uploaded:
                    photo_path = uploaded

            # Ancienne méthode conservée comme secours : chemin texte vers une photo locale.
            fallback_photo = copy_photo_if_exists(get("photo_source"))
            if fallback_photo:
                photo_path = fallback_photo

        else:
            length = int(handler.headers.get("Content-Length", 0))
            raw = handler.rfile.read(length).decode("utf-8")
            data = urllib.parse.parse_qs(raw)

            def get(key):
                return data.get(key, [""])[0].strip()

            def get_all(key):
                return [value.strip() for value in data.get(key, []) if value.strip()]

            old_photo = get("old_photo_path")
            new_photo = copy_photo_if_exists(get("photo_source"))
            photo_path = new_photo or old_photo

        if get("remove_photo") == "1":
            photo_path = ""

        return {
            "prenom": get("prenom"),
            "nom": get("nom"),
            "sexe": get("sexe"),
            "naissance": get("naissance"),
            "deces": get("deces"),
            "deces_conjoint": get("deces_conjoint"),
            "etat_civil": get("etat_civil"),
            "est_decede": (get("est_decede") == "1") or bool(get("deces")),
            "pere_id": to_int_or_none(get("pere_id")),
            "mere_id": to_int_or_none(get("mere_id")),
            "conjoint_id": to_int_or_none(get("conjoint_id")),
            "spouse_ids": [to_int_or_none(value) for value in get_all("conjoint_ids") if to_int_or_none(value)],
            "notes": get("notes"),
            "photo_path": photo_path,
            "gsm": get("gsm"),
            "profession": get("profession"),
            "prenom_ar": get("prenom_ar"),
            "nom_ar": get("nom_ar"),
            "profession_ar": get("profession_ar"),
            "notes_ar": get("notes_ar"),
            "email": get("email"),
            "ville": get("ville"),
            "pays": get("pays"),
            "universite": get("universite"),
            "organisme": get("organisme"),
            "ville_ar": get("ville_ar"),
            "pays_ar": get("pays_ar"),
            "universite_ar": get("universite_ar"),
            "organisme_ar": get("organisme_ar"),
            "nationalites": ",".join(filter(None, get_all("nationalites"))),
            "marriage_dates": {
                to_int_or_none(key[len("mariage_"):]): get(key)
                for key in data.keys()
                if key.startswith("mariage_") and to_int_or_none(key[len("mariage_"):])
            },
        }

    def options(self, selected_id=None, excluded_id=None):
        rows = ['<option value="">—</option>']
        for m in self.db.members():
            if excluded_id and m["id"] == excluded_id:
                continue
            selected = " selected" if selected_id and int(selected_id) == int(m["id"]) else ""
            name_fr = escape(FamilyTreeGraph.full_name(m, "fr"))
            name_ar = escape(FamilyTreeGraph.full_name(m, "ar"))
            rows.append(f'<option value="{m["id"]}"{selected} data-fr="{name_fr} — ID {m["id"]}" data-ar="{name_ar} — ID {m["id"]}">{name_fr} — ID {m["id"]}</option>')
        return "".join(rows)

    def multiple_options(self, selected_ids=None, excluded_id=None):
        selected_ids = {int(value) for value in (selected_ids or []) if value}
        rows = []
        for m in self.db.members():
            if excluded_id and m["id"] == excluded_id:
                continue
            selected = " selected" if int(m["id"]) in selected_ids else ""
            name_fr = escape(FamilyTreeGraph.full_name(m, "fr"))
            name_ar = escape(FamilyTreeGraph.full_name(m, "ar"))
            rows.append(f'<option class="spouse-option" value="{m["id"]}"{selected} data-fr="{name_fr} — ID {m["id"]}" data-ar="{name_ar} — ID {m["id"]}">{name_fr} — ID {m["id"]}</option>')
        return "".join(rows)

    def member_civil_status(self, member):
        return civil_status(member, self.db.get_spouses(member["id"]))

    def render_name_filter(self):
        # Regrouper les variantes d'un même nom (casse / espaces) sous une seule
        # entrée : on garde la première forme d'affichage rencontrée par clé.
        display_by_key = {}
        ar_by_key = {}
        for mm in self.db.members():
            nom = (mm["nom"] or "").strip()
            if not nom:
                continue
            key = normalize_name(nom)
            if key not in display_by_key:
                # Affichage : on normalise les espaces mais on garde la casse saisie.
                display_by_key[key] = " ".join(nom.split())
            if key not in ar_by_key:
                nom_ar = (mm["nom_ar"] or "").strip() if "nom_ar" in mm.keys() else ""
                if nom_ar:
                    ar_by_key[key] = nom_ar
        names = sorted(display_by_key.values(), key=lambda n: n.casefold())
        options = []
        selected_keys = {normalize_name(n) for n in self.active_name_filter}
        for name in names:
            key = normalize_name(name)
            selected = " selected" if key in selected_keys else ""
            ar = ar_by_key.get(key) or transliterate_to_arabic(name) or name
            options.append(
                f'<option value="{escape(name)}"{selected} class="bi-opt" '
                f'data-fr="{escape(name)}" data-ar="{escape(ar)}">{escape(name)}</option>'
            )

        active_text_key = "filter_current_all" if not self.active_name_filter else None
        active_text = "Tous les noms" if not self.active_name_filter else ", ".join(self.active_name_filter)
        return f"""
        <section class="card filter-card">
            <h2 data-i18n="filter_by_name">Filtre de l’arbre par nom</h2>
            <form method="get" action="/">
                <input type="hidden" name="view" value="html">
                <input type="hidden" name="scope" value="all">
                <input type="hidden" name="spouses" value="{'1' if self.include_spouses_in_tree else '0'}">
                <input type="hidden" name="civil" value="{'1' if self.show_civil_status else '0'}">
                <input type="hidden" name="deceased" value="{'1' if self.show_deceased else '0'}">
                <label data-i18n="names_to_show">Noms à afficher dans l’arbre</label>
                <select name="nom" multiple size="6">
                    {''.join(options)}
                </select>
                <p class="filter-help" data-i18n-help="filter_help">Maintenez Ctrl pour sélectionner plusieurs noms.</p>
                <button type="submit" data-i18n="apply_filter">Appliquer le filtre</button>
                <a class="action-btn new-btn" href="/" data-i18n="show_all">Afficher tous</a>
            </form>
            <p><strong data-i18n="current_filter">Filtre actuel</strong><span class="filter-sep"> : </span><span {"data-i18n=\"filter_current_all\"" if active_text_key else ""}>{escape(active_text)}</span></p>
        </section>
        """

    def render_member_selector(self, selected_id=None):
        members = self.db.members()
        options = ['<option value="" data-i18n="select_member">Sélectionner un membre...</option>']
        for m in members:
            selected = " selected" if selected_id and int(selected_id) == int(m["id"]) else ""
            name_fr = escape(FamilyTreeGraph.full_name(m, "fr"))
            name_ar = escape(FamilyTreeGraph.full_name(m, "ar"))
            options.append(
                f'<option value="{m["id"]}"{selected} data-fr="{name_fr} — ID {m["id"]}" data-ar="{name_ar} — ID {m["id"]}">'
                f'{name_fr} — ID {m["id"]}'
                f'</option>'
            )

        modify_button = f'<button class="action-btn edit-btn selector-edit" id="btn-modifier" onclick="goEditMember(document.getElementById(\'member-selector\').value)" data-i18n="modify" {"" if selected_id else "disabled"}>✏ Modifier</button>'
        delete_button = f'<button type="button" class="action-btn delete-btn selector-delete" id="btn-supprimer" onclick="askDeleteMember(document.getElementById(\'member-selector\').value)" data-i18n="delete" {"" if selected_id else "disabled"}>🗑 Supprimer</button>'

        return f"""
        <section class="card selector-card">
            <h2 data-i18n="quick_select">Sélection rapide d'un membre</h2>
            <select id="member-selector" onchange="selectMemberForEdit(this.value)">
                {''.join(options)}
            </select>
            <div class="selector-actions">
                {modify_button}
                {delete_button}
                <a class="action-btn new-btn" href="/" onclick="goNewMember(event)" data-i18n="new_member">Nouveau membre</a>
                <button type="button" class="admin-date-btn" onclick="adminToggleBirthDates()" data-i18n="birth_dates">Dates naiss.</button>
            </div>
        </section>
        """

    def render_form(self, member=None):
        member_id = member["id"] if member else None
        action = f"/update/{member_id}" if member else "/add"
        title = "Modifier un membre" if member else "Ajouter un membre"
        old_photo = member["photo_path"] if member else ""
        spouse_ids = self.db.get_spouse_ids(member_id) if member else []
        preview = ""
        if old_photo and Path(old_photo).exists():
            preview = f'<img class="form-avatar" src="{photo_web_url(old_photo)}" alt="photo">'
        else:
            preview = f'<img class="form-avatar" src="{member_image_src(member) if member else default_avatar_svg("")}" alt="photo">'

        def mv(key):
            if member and key in member.keys():
                return escape(member[key] or "")
            return ""

        sexe_cls = ""
        if member:
            sexe_cls = "male" if member["sexe"] == "Homme" else "female" if member["sexe"] == "Femme" else ""

        # En-tête « fiche » : avatar + nom + badges (uniquement en modification)
        if member:
            cs = escape(self.member_civil_status(member))
            sexe_badge = ""
            if member["sexe"] == "Homme":
                sexe_badge = '<span class="fbadge fbadge-h" data-i18n="sex_male">Homme</span>'
            elif member["sexe"] == "Femme":
                sexe_badge = '<span class="fbadge fbadge-f" data-i18n="sex_female">Femme</span>'
            dead_badge = '<span class="fbadge fbadge-dead" data-i18n="is_deceased">Décédé(e)</span>' if is_deceased_any(member) else ""
            hero = f"""
                <div class="form-hero {sexe_cls}">
                    <img class="form-hero-photo" src="{member_image_src(member)}" alt="photo">
                    <div class="form-hero-body">
                        <div class="form-hero-name">{FamilyTreeGraph.full_name_bilingual(member)}</div>
                        <div class="form-hero-badges">
                            <span class="fbadge fbadge-id">ID {member_id}</span>
                            <span class="fbadge fbadge-status">{cs}</span>
                            {sexe_badge}
                            {dead_badge}
                        </div>
                    </div>
                </div>"""
            delete_section = f"""
                <div class="form-danger">
                    <button type="button" class="del-btn-styled" onclick="askDeleteMember({member_id})">🗑 <span data-i18n="delete">Supprimer</span></button>
                </div>"""
        else:
            hero = f"""
                <div class="form-hero new">
                    <img class="form-hero-photo" src="{default_avatar_svg("")}" alt="">
                    <div class="form-hero-body">
                        <div class="form-hero-name" data-i18n="add_member">{title}</div>
                        <div class="form-hero-badges"><span class="fbadge fbadge-id" data-i18n="new_member">Nouveau membre</span></div>
                    </div>
                </div>"""
            delete_section = ""

        return f"""
        <section class="card form-card detail-like" id="member-form">
            {hero}
            <form method="post" action="{action}" enctype="multipart/form-data">
                <input type="hidden" name="old_photo_path" value="{escape(old_photo)}">

                <fieldset class="form-section sec-identity">
                    <legend><span class="sec-ic">👤</span> <span data-i18n="section_identity">Identité</span></legend>
                    <div class="translit-toolbar">
                        <button type="button" class="propose-ar-btn" onclick="proposeArabic()">🔤 <span data-i18n="propose_ar">Proposer l'arabe</span></button>
                        <button type="button" class="propose-fr-btn" onclick="proposeFrench()">🔤 <span data-i18n="propose_fr">Proposer le français</span></button>
                    </div>
                    <div class="grid">
                        <label><span data-i18n="first_name">Prénom</span><input name="prenom" value="{escape(member['prenom'] if member else '')}"></label>
                        <label dir="rtl"><span data-i18n="first_name_ar">الاسم (عربي)</span><input name="prenom_ar" dir="rtl" value="{mv('prenom_ar')}"></label>
                        <label><span data-i18n="last_name">Nom</span><input name="nom" value="{escape(member['nom'] if member else '')}"></label>
                        <label dir="rtl"><span data-i18n="last_name_ar">اللقب (عربي)</span><input name="nom_ar" dir="rtl" value="{mv('nom_ar')}"></label>
                        <label><span data-i18n="profession">Profession</span><input name="profession" value="{escape(member['profession'] if member else '')}"></label>
                        <label dir="rtl"><span data-i18n="profession_ar">المهنة (عربي)</span><input name="profession_ar" dir="rtl" value="{mv('profession_ar')}"></label>
                        <label><span data-i18n="city">Ville</span><input name="ville" value="{mv('ville')}"></label>
                        <label dir="rtl"><span data-i18n="city_ar">المدينة (عربي)</span><input name="ville_ar" dir="rtl" value="{mv('ville_ar')}"></label>
                        <label><span data-i18n="country">Pays de résidence</span>
                            <select name="pays">
                                <option value=""></option>
                                {"".join(f'<option value="{escape(name)}" {"selected" if mv("pays")==name else ""}>{escape(name)}</option>' for code, name in COUNTRIES)}
                            </select>
                        </label>
                        <label dir="rtl"><span data-i18n="country_ar">البلد (عربي)</span><input name="pays_ar" dir="rtl" value="{mv('pays_ar')}"></label>
                        <label style="grid-column:1/-1;">
                          <span data-i18n="nationalities">Nationalité(s)</span>
                          <div id="nat-container" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:4px;">
                            {_render_nat_tags(mv("nationalites"))}
                            <button type="button" onclick="addNationalite()" style="padding:4px 10px;font-size:12px;border:1px dashed var(--blue-300,#93c5fd);border-radius:6px;background:transparent;cursor:pointer;color:var(--blue-600,#2563eb);">+ <span data-i18n="add_nationality">Ajouter</span></button>
                          </div>
                          <input type="hidden" name="nationalites" id="nat-hidden" value="{mv('nationalites')}">
                        </label>
                        <label><span data-i18n="university">Université / Faculté</span><input name="universite" value="{mv('universite')}"></label>
                        <label dir="rtl"><span data-i18n="university_ar">الجامعة (عربي)</span><input name="universite_ar" dir="rtl" value="{mv('universite_ar')}"></label>
                        <label><span data-i18n="organization">Organisme de travail</span><input name="organisme" value="{mv('organisme')}"></label>
                        <label dir="rtl"><span data-i18n="organization_ar">جهة العمل (عربي)</span><input name="organisme_ar" dir="rtl" value="{mv('organisme_ar')}"></label>
                        <label><span data-i18n="sex">Sexe</span>
                            <select name="sexe">
                                <option value=""></option>
                                <option value="Homme" data-i18n-opt="sex_male" {'selected' if member and member['sexe'] == 'Homme' else ''}>Homme</option>
                                <option value="Femme" data-i18n-opt="sex_female" {'selected' if member and member['sexe'] == 'Femme' else ''}>Femme</option>
                            </select>
                        </label>
                        <label><span data-i18n="gsm">GSM</span><input name="gsm" value="{escape(member['gsm'] if member else '')}"></label>
                        <label><span data-i18n="email">Email</span><input type="email" name="email" value="{mv('email')}"></label>
                    </div>
                </fieldset>

                <fieldset class="form-section sec-civil">
                    <legend><span class="sec-ic">📅</span> <span data-i18n="section_civil">État civil &amp; dates</span></legend>
                    <div class="grid">
                        <button type="button" class="form-birthdate-btn" onclick="unlockBirthDateInForm(this)"
                            style="display:{'none' if not member else 'inline-flex'};align-self:end;gap:6px;align-items:center;padding:8px 14px;border:1px solid var(--blue-300,#93c5fd);border-radius:8px;background:rgba(147,51,234,.12);color:#7c3aed;font-weight:600;cursor:pointer;font-size:13px;"
                            data-i18n-title="unlock_birth_title" title="Saisir le mot de passe pour modifier la date de naissance">🔒 <span data-i18n="unlock_birth">Modifier date de naissance</span></button>
                        <label class="birth-date-control birth-date-new-member" style="display:{'block' if not member else 'none'};"><span data-i18n="birth">Naissance</span><input type="date" name="naissance" value="{escape(member['naissance'] if member else '')}"></label>
                        <label class="deceased-field"><span data-i18n="death">Décès</span>
                            <span class="deceased-inline">
                                <label class="deceased-check"><input type="checkbox" name="est_decede" value="1" {'checked' if member and 'est_decede' in member.keys() and member['est_decede'] else ''}> <span data-i18n="is_deceased">Décédé(e)</span></label>
                                <input type="date" name="deces" value="{escape(member['deces'] if member else '')}">
                            </span>
                        </label>
                        <label><span data-i18n="spouse_death">Décès conjoint(e)</span><input type="date" name="deces_conjoint" value="{escape((member['deces_conjoint'] or '') if member and 'deces_conjoint' in member.keys() else '')}"></label>
                        <label><span data-i18n="civil_status">État civil</span>
                            <select name="etat_civil">
                                <option value="">— automatique —</option>
                                {''.join(
                                    f'<option value="{v}" {"selected" if member and "etat_civil" in member.keys() and (member["etat_civil"] or "") == v else ""}>{v}</option>'
                                    for v in ["Célibataire","Marié","Mariée","Divorcé","Divorcée","Veuf","Veuve","Séparé","Séparée"]
                                )}
                            </select>
                            <span class="field-help" data-i18n-help="civil_auto_help">Laisser vide pour calcul automatique selon les conjoints.</span>
                        </label>
                    </div>
                </fieldset>

                <fieldset class="form-section sec-family">
                    <legend><span class="sec-ic">🌳</span> <span data-i18n="section_family">Liens familiaux</span></legend>
                    <div class="grid">
                        <label><span data-i18n="father">Père</span><select name="pere_id">{self.options(member['pere_id'] if member else None, member_id)}</select></label>
                        <label><span data-i18n="mother">Mère</span><select name="mere_id">{self.options(member['mere_id'] if member else None, member_id)}</select></label>
                    </div>
                    <label class="spouses-field"><span data-i18n="spouses">Conjoint(e)s</span>
                        <select class="spouses-select" name="conjoint_ids" multiple size="8">{self.multiple_options(spouse_ids, member_id)}</select>
                        <span class="field-help" data-i18n-help="ctrl_help">Maintenez Ctrl pour sélectionner plusieurs conjoints.</span>
                        <button type="button" class="quick-spouse-btn" onclick="openQuickSpouse()">
                          + <span data-i18n="quick_spouse_add">Créer un nouveau membre</span>
                        </button>
                    </label>
                    {self.render_marriage_dates(member, member_id, spouse_ids)}
                </fieldset>

                <fieldset class="form-section sec-extra">
                    <legend><span class="sec-ic">📝</span> <span data-i18n="section_extra">Notes &amp; photo</span></legend>
                    <div class="photo-row">
                        <div class="photo-avatar-wrap">{preview}</div>
                        <div class="photo-fields">
                            <label><span data-i18n="member_photo">Photo du membre</span><input type="file" name="photo_file" accept="image/*"></label>
                            <label class="photo-path-fallback" data-i18n="photo_fallback_label">Ou chemin de la photo sur votre PC<input name="photo_source" data-i18n-ph="photo_path_example" placeholder="Exemple : C:\\Users\\Admin\\Pictures\\photo.jpg"></label>
                            <label class="inline"><input type="checkbox" name="remove_photo" value="1"> <span data-i18n="remove_photo">Retirer la photo</span></label>
                        </div>
                    </div>
                    <label><span data-i18n="notes">Notes</span><textarea name="notes">{escape(member['notes'] if member else '')}</textarea></label>
                    <label dir="rtl"><span data-i18n="notes_ar">ملاحظات (عربي)</span><textarea name="notes_ar" dir="rtl">{mv('notes_ar')}</textarea></label>
                </fieldset>

                <div class="form-actions">
                    <button type="submit" class="save-btn-styled" data-i18n="save">Enregistrer</button>
                    <a class="button secondary" href="/" onclick="goNewMember(event)" data-i18n="new">Nouveau</a>
                    <a class="cancel-btn-styled" href="/">✕ Annuler</a>
                    {delete_section}
                </div>
            </form>
        </section>
        """

    def render_marriage_dates(self, member, member_id, spouse_ids):
        """Champs de date de mariage, un par conjoint existant."""
        if not member or not spouse_ids:
            return ""
        rows = []
        for sid in spouse_ids:
            spouse = self.db.get_member(sid)
            if not spouse:
                continue
            current = self.db.get_marriage_date(member_id, sid)
            name = escape(FamilyTreeGraph.full_name(spouse))
            rows.append(
                f'<label class="marriage-date-row" data-i18n-marriage="1" data-spouse-name="{name}">💍 <span class="marriage-with-label">Mariage avec</span> {name}'
                f'<input type="date" name="mariage_{sid}" value="{escape(current)}"></label>'
            )
        if not rows:
            return ""
        return (
            '<div class="marriage-dates-block"><div class="marriage-dates-title" data-i18n="marriage_dates">Dates de mariage</div>'
            '<div class="grid">' + "".join(rows) + "</div></div>"
        )

    def render_members_table(self):
        rows = []
        for m in self.db.members():
            status = self.member_civil_status(m)
            dead = "deceased-row" if is_deceased_any(m) else ""
            rows.append(f"""
            <tr class="{dead}" data-name="{escape(FamilyTreeGraph.full_name(m))}" data-id="{m['id']}" data-sexe="{escape(m['sexe'] or '')}" data-dead="{'1' if is_deceased_any(m) else '0'}" onclick="adminRowToggle(event,this)">
                <td class="td-check" style="display:none;"><input type="checkbox" class="admin-row-check" value="{m['id']}" onchange="updateAdminDeleteBtn()"></td>
                <td class="td-id">{m['id']}</td>
                <td class="td-photo"><a href="/membre/{m['id']}"><img class="table-avatar" src="{member_image_src(m)}" alt="photo"></a></td>
                <td class="td-name"><a href="/membre/{m['id']}" class="name-link"><strong>{FamilyTreeGraph.full_name_bilingual(m)}</strong></a></td>
                <td class="td-status">{civil_bilingual(status, m["sexe"] if "sexe" in m.keys() else None)}</td>
                <td class="td-birth"><span class="birth-date" style="display:none;">{escape(m['naissance'])}</span></td>
                <td class="td-gsm">{escape(m['gsm'] or '')}</td>
                <td class="td-prof">{escape(m['profession'] or '')}</td>
                <td class="td-actions">
                    <a class="action-btn edit-btn" href="/edit-form/{m['id']}">✏ Modifier</a>
                    <button type="button" class="action-btn delete-btn" onclick="event.stopPropagation();askDeleteMember({m['id']})">🗑</button>
                </td>
            </tr>
            """)
        body = "".join(rows) if rows else '<tr><td colspan="9" style="text-align:center;padding:20px;color:#94a3b8;" data-i18n="no_member">Aucun membre enregistré.</td></tr>'
        return f"""
        <section class="card members-table-card">
            <h2><span data-i18n="members_registered">Membres enregistrés</span>
                <span class="result-count" id="result-count"></span>
                <input id="table-search" type="search" placeholder="🔍 Rechercher nom, profession, GSM..." data-i18n-ph="search_ph"
                    oninput="applyTableFilters()"
                    style="margin-left:auto;font-weight:400;width:220px;padding:5px 10px;font-size:12px;">
            </h2>
            <div class="table-filters">
                <button type="button" class="tfilter is-active" data-filter="all" onclick="setTableFilter('all',this)" data-i18n="all">Tous</button>
                <button type="button" class="tfilter" data-filter="alive" onclick="setTableFilter('alive',this)">🌿 <span data-i18n="alive">Vivants</span></button>
                <button type="button" class="tfilter" data-filter="dead" onclick="setTableFilter('dead',this)">🕊️ <span data-i18n="deceased">Décédés</span></button>
                <button type="button" class="tfilter" data-filter="Homme" onclick="setTableFilter('Homme',this)">♂ <span data-i18n="men">Hommes</span></button>
                <button type="button" class="tfilter" data-filter="Femme" onclick="setTableFilter('Femme',this)">♀ <span data-i18n="women">Femmes</span></button>
                <span class="tfilter-sep"></span>
                <button type="button" id="btn-admin-mode" class="tfilter admin-mode-btn" onclick="toggleAdminMode()">🔐 Mode Admin</button>
                <span id="admin-multi-actions" style="display:none;">
                    <button type="button" class="tfilter admin-check-all-btn" onclick="adminCheckAll()">☑ Tout sélect.</button>
                    <button type="button" class="tfilter admin-uncheck-btn" onclick="adminUncheckAll()">☐ Désélect.</button>
                    <button type="button" id="btn-admin-delete" class="tfilter admin-delete-multi-btn" onclick="adminDeleteSelected()" disabled>🗑 Supprimer (<span id="admin-sel-count">0</span>)</button>
                </span>
                <span class="tfilter-sep"></span>
                <a href="/export/excel" class="tfilter" style="text-decoration:none;background:rgba(13,148,136,.25);border-color:rgba(13,148,136,.45);" data-i18n-title="export_excel_title" title="Télécharger tous les membres au format Excel">📥 <span data-i18n="export_excel">Exporter Excel</span></a>
                <button type="button" class="tfilter" style="background:rgba(37,99,235,.25);border-color:rgba(37,99,235,.45);" onclick="document.getElementById('excel-import-input').click()" data-i18n-title="import_excel_title" title="Importer des membres depuis un fichier Excel">📤 <span data-i18n="import_excel">Importer Excel</span></button>
                <form id="excel-import-form" method="post" action="/import/excel" enctype="multipart/form-data" style="display:none;">
                    <input id="excel-import-input" type="file" name="excel_file" accept=".xlsx,.xlsm"
                        onchange="confirmExcelImport(this)">
                </form>
            </div>
            <div class="table-scroll-top" id="table-scroll-top"><div class="table-scroll-top-inner" id="table-scroll-top-inner"></div></div>
            <div class="table-scroll" id="table-scroll">
                <table id="members-table">
                    <thead>
                        <tr>
                            <th id="th-check" style="display:none;width:32px;"></th>
                            <th onclick="sortTable(1)" class="sortable">ID ⇅</th>
                            <th data-i18n="th_photo">Photo</th>
                            <th onclick="sortTable(3)" class="sortable"><span data-i18n="last_name">Nom</span> ⇅</th>
                            <th onclick="sortTable(4)" class="sortable"><span data-i18n="th_civil">État civil</span> ⇅</th>
                            <th><span class="birth-date-control" style="display:none;">Naissance</span></th>
                            <th data-i18n="gsm">GSM</th>
                            <th data-i18n="profession">Profession</th>
                            <th data-i18n="th_actions">Actions</th>
                        </tr>
                    </thead>
                    <tbody id="members-tbody">{body}</tbody>
                </table>
            </div>
        </section>
        """

    def render_spouse_mini_card(self, spouse, show_civil=True):
        """Mini-carte conjoint(e) rattachée à droite de la carte principale."""
        sexe_class = "male" if spouse["sexe"] == "Homme" else "female" if spouse["sexe"] == "Femme" else ""
        dead_class = " deceased-member" if is_deceased_any(spouse) else ""
        photo = f'<img class="small-photo spouse-photo" src="{member_image_src(spouse)}" alt="photo">'
        name_html = f'<div class="person-name">{FamilyTreeGraph.full_name_bilingual(spouse)}</div>'
        cs_html = ""
        if show_civil:
            deceased_cls = ' deceased' if is_deceased_any(spouse) else ''
            cs = civil_status(spouse, self.db.get_spouses(spouse["id"]))
            cs_html = f'<span class="civil-status{deceased_cls}">{civil_bilingual(cs, spouse["sexe"] if "sexe" in spouse.keys() else None)}</span>'
        return f'<div class="person spouse-card {sexe_class}{dead_class}" data-member-id="{spouse["id"]}">{photo}{name_html}{cs_html}</div>'

    def render_html_tree_node(self, member, children_by_parent, visible_ids, visited=None, rendered_ids=None, show_civil=True):
        visited = visited or set()
        rendered_ids = rendered_ids if rendered_ids is not None else set()
        if member["id"] in visited or member["id"] in rendered_ids:
            return ""
        visited.add(member["id"])
        rendered_ids.add(member["id"])
        children = sorted(children_by_parent.get(member["id"], []), key=birth_sort_key)
        photo = f'<img class="small-photo" src="{member_image_src(member)}" alt="photo">'
        spouses = [spouse for spouse in self.db.get_spouses(member["id"]) if spouse["id"] in visible_ids]
        cs = civil_status(member, self.db.get_spouses(member["id"]))
        deceased_cls = ' deceased' if is_deceased_any(member) else ''
        if show_civil:
            status_html = f'<br><span class="civil-status{deceased_cls}">{civil_bilingual(cs, member["sexe"] if "sexe" in member.keys() else None)}</span>'
        else:
            status_html = ""
        child_html = "".join(
            self.render_html_tree_node(child, children_by_parent, visible_ids, visited.copy(), rendered_ids, show_civil)
            for child in children
        )
        sexe_class = "male" if member["sexe"] == "Homme" else "female" if member["sexe"] == "Femme" else ""
        dead_class = " deceased-member" if is_deceased_any(member) else ""
        person_class = f"person {sexe_class}{dead_class}".strip()
        name_html = f'<div class="person-name">{FamilyTreeGraph.full_name_bilingual(member)}</div>'
        birth_html = f'<span class="birth-date" style="display:none;">{escape(member["naissance"])}</span>'

        # Mini-cartes conjoints rattachées, marquer comme rendus
        spouse_cards_html = ""
        for spouse in spouses:
            if spouse["id"] not in rendered_ids:
                rendered_ids.add(spouse["id"])
                spouse_cards_html += self.render_spouse_mini_card(spouse, show_civil)

        couple_html = f"""<div class="couple-group">
            <div class="{person_class}" data-member-id="{member["id"]}">{photo}{name_html}{status_html}{birth_html}</div>
            {spouse_cards_html}
        </div>"""

        return f"""
        <li>
            {couple_html}
            {'<ul>' + child_html + '</ul>' if child_html else ''}
        </li>
        """

    def render_html_tree(self):
        members = self.members_for_tree()
        if not members:
            return '<section class="card"><h2 data-i18n="family_tree">Arbre familial</h2><p data-i18n="no_filter_match">Aucun membre ne correspond au filtre sélectionné.</p></section>'

        member_by_id = {m["id"]: m for m in members}
        visible_ids = {m["id"] for m in members}
        scope = self.tree_scope
        focus_id = self.focus_member_id
        show_civil = self.show_civil_status

        # --- Mode ALL / CONNECTED ou pas de focus : rendu top-down classique ---
        # « connected » (arbre entier du membre) montre toute la composante
        # familiale, on la rend comme un arbre top-down normal.
        if scope in ("all", "connected") or not focus_id or focus_id not in member_by_id:
            return self._render_topdown(members, visible_ids, show_civil)

        # --- Mode ANCESTORS : ancêtres au-dessus, focus en bas ---
        if scope == "ancestors":
            anc_html = self._render_ancestors_up(focus_id, member_by_id, visible_ids, show_civil)
            focus_m = member_by_id[focus_id]
            focus_html = self._render_focus_card(focus_m, show_civil)
            return f'''<section class="card">
              <h2 data-i18n="family_tree">Arbre familial</h2>
              <div id="family-html-tree" class="tree tree-ancestors-mode">
                <div class="ancestors-section">{anc_html}</div>
                <div class="focus-section">{focus_html}</div>
              </div>
            </section>'''

        # --- Mode DESCENDANTS : focus en haut, descendants en bas ---
        if scope == "descendants":
            children_by_parent = {}
            child_ids = set()
            for m in members:
                for pid in [m["pere_id"], m["mere_id"]]:
                    if pid and pid in visible_ids:
                        children_by_parent.setdefault(pid, []).append(m)
                        child_ids.add(m["id"])
            rendered_ids = set()
            focus_m = member_by_id[focus_id]
            tree_html = self._render_node_down(focus_m, children_by_parent, visible_ids, rendered_ids, show_civil)
            return f'<section class="card"><h2 data-i18n="family_tree">Arbre familial</h2><div id="family-html-tree" class="tree"><ul>{tree_html}</ul></div></section>'

        # --- Mode BOTH : ancêtres + focus + descendants ---
        if scope == "both":
            # Descendants
            children_by_parent = {}
            child_ids = set()
            for m in members:
                for pid in [m["pere_id"], m["mere_id"]]:
                    if pid and pid in visible_ids:
                        children_by_parent.setdefault(pid, []).append(m)
                        child_ids.add(m["id"])

            # Ancêtres (membres visibles qui sont ancêtres du focus)
            anc_ids = set()
            stack = [focus_id]
            focus_m = member_by_id[focus_id]
            while stack:
                cur = member_by_id.get(stack.pop())
                if not cur:
                    continue
                for pid in (cur["pere_id"], cur["mere_id"]):
                    if pid and pid in member_by_id and pid not in anc_ids:
                        anc_ids.add(pid)
                        stack.append(pid)

            anc_members = {aid: member_by_id[aid] for aid in anc_ids if aid in member_by_id}
            anc_html = self._render_ancestors_up(focus_id, member_by_id, visible_ids, show_civil) if anc_ids else ""

            # Focus card avec ses conjoints
            rendered_ids = {focus_id}
            focus_html = self._render_focus_card(focus_m, show_civil)

            # Descendants (enfants du focus uniquement comme racines)
            desc_html = ""
            desc_roots = sorted(
                [m for m in children_by_parent.get(focus_id, []) if m["id"] not in anc_ids],
                key=birth_sort_key
            )
            for root in desc_roots:
                desc_html += self._render_node_down(root, children_by_parent, visible_ids, rendered_ids, show_civil)

            desc_section = f'<ul class="desc-root-list">{desc_html}</ul>' if desc_html else ""

            return f'''<section class="card">
              <h2 data-i18n="family_tree">Arbre familial</h2>
              <div id="family-html-tree" class="tree tree-both-mode">
                <div class="ancestors-section">{anc_html}</div>
                <div class="focus-section">{focus_html}</div>
                <div class="descendants-section">{desc_section}</div>
              </div>
            </section>'''

        # --- Mode FRÈRES & SŒURS : parent(s) en haut, fratrie en ligne ---
        if scope == "siblings":
            focus_m = member_by_id[focus_id]
            pere_id = focus_m["pere_id"]
            mere_id = focus_m["mere_id"]
            # Rendre le couple parental UNE SEULE FOIS. _render_focus_card affiche
            # déjà le conjoint en mini-carte, donc on part d'un seul parent pour
            # éviter d'afficher chaque parent deux fois (carte pleine + mini-carte).
            parent_cards = ""
            rendered_parents = set()
            anchor_pid = pere_id if (pere_id and pere_id in member_by_id) else (mere_id if (mere_id and mere_id in member_by_id) else None)
            if anchor_pid:
                anchor = member_by_id[anchor_pid]
                parent_cards += self._render_focus_card(anchor, show_civil)
                rendered_parents.add(anchor_pid)
                # Les conjoints déjà affichés en mini-carte par la carte d'ancrage
                for sp in self.db.get_spouses(anchor_pid):
                    rendered_parents.add(sp["id"])
            # Si l'autre parent existe mais n'est pas conjoint de l'ancre
            # (familles recomposées), on l'ajoute séparément.
            for pid in (pere_id, mere_id):
                if pid and pid in member_by_id and pid not in rendered_parents:
                    parent_cards += self._render_focus_card(member_by_id[pid], show_civil)
                    rendered_parents.add(pid)
            # Fratrie : tous les membres visibles sauf les parents (focus inclus)
            parent_ids = {pere_id, mere_id}
            siblings = [m for m in members if m["id"] not in parent_ids]
            siblings.sort(key=birth_sort_key)
            sib_cards = ""
            for s in siblings:
                is_focus = " focus-person" if s["id"] == focus_id else ""
                sexe_class = "male" if s["sexe"] == "Homme" else "female" if s["sexe"] == "Femme" else ""
                dead_class = " deceased-member" if is_deceased_any(s) else ""
                deceased_cls = ' deceased' if is_deceased_any(s) else ''
                photo = f'<img class="small-photo" src="{member_image_src(s)}" alt="photo">'
                cs = civil_status(s, self.db.get_spouses(s["id"]))
                status_html = f'<br><span class="civil-status{deceased_cls}">{civil_bilingual(cs, s["sexe"] if "sexe" in s.keys() else None)}</span>' if show_civil else ""
                sib_cards += (
                    f'<a class="person{is_focus} {sexe_class}{dead_class}" '
                    f'href="/membre/{s["id"]}" data-member-id="{s["id"]}">'
                    f'{photo}<div class="person-name">{FamilyTreeGraph.full_name_bilingual(s)}</div>{status_html}</a>'
                )
            parent_section = f'<div class="ancestors-section">{parent_cards}</div>' if parent_cards else ""
            return f'''<section class="card">
              <h2 data-i18n="family_tree">Arbre familial</h2>
              <div id="family-html-tree" class="tree tree-siblings-mode">
                {parent_section}
                <div class="siblings-section"><div class="siblings-row">{sib_cards}</div></div>
              </div>
            </section>'''

        # Fallback
        return self._render_topdown(members, visible_ids, show_civil)

    def _render_focus_card(self, member, show_civil=True):
        """Carte du membre central (focus)."""
        spouses = [s for s in self.db.get_spouses(member["id"])]
        cs = civil_status(member, spouses)
        deceased_cls = ' deceased' if is_deceased_any(member) else ''
        sexe_class = "male" if member["sexe"] == "Homme" else "female" if member["sexe"] == "Femme" else ""
        dead_class = " deceased-member" if is_deceased_any(member) else ""
        photo = f'<img class="small-photo" src="{member_image_src(member)}" alt="photo">'
        name_html = f'<div class="person-name">{FamilyTreeGraph.full_name_bilingual(member)}</div>'
        status_html = f'<br><span class="civil-status{deceased_cls} focus-status">{civil_bilingual(cs, member["sexe"] if "sexe" in member.keys() else None)}</span>' if show_civil else ""
        # Respecter le filtre conjoints (bouton Afficher/Masquer conjoints)
        spouse_cards = ""
        if self.include_spouses_in_tree:
            spouse_cards = "".join(self.render_spouse_mini_card(s, show_civil) for s in spouses)
        return f'<div class="focus-couple"><div class="person focus-person {sexe_class}{dead_class}" data-member-id="{member["id"]}">{photo}{name_html}{status_html}</div>{spouse_cards}</div>'

    def _render_ancestors_up(self, focus_id, member_by_id, visible_ids, show_civil):
        """Rendu récursif des ancêtres en pyramide inversée (grands-parents en haut)."""
        focus = member_by_id.get(focus_id)
        if not focus:
            return ""

        # Pré-calculer tous les IDs d'ancêtres à rendre en "carte complète"
        all_anc_ids = set()
        def collect_anc_ids(mid):
            if mid in all_anc_ids or mid not in member_by_id:
                return
            all_anc_ids.add(mid)
            m = member_by_id[mid]
            for pid in (m["pere_id"], m["mere_id"]):
                if pid and pid in member_by_id:
                    collect_anc_ids(pid)
        pere_id_focus = focus["pere_id"] if focus["pere_id"] and focus["pere_id"] in member_by_id else None
        mere_id_focus = focus["mere_id"] if focus["mere_id"] and focus["mere_id"] in member_by_id else None
        if pere_id_focus:
            collect_anc_ids(pere_id_focus)
        if mere_id_focus:
            collect_anc_ids(mere_id_focus)

        # Ensemble des paires de parents déjà rendus ensemble (pour éviter les doublons)
        rendered_as_couple = set()   # IDs rendus comme mini-carte d'un autre ancêtre
        rendered_anc_ids = set()

        def _are_spouses(id_a, id_b):
            """Vérifie si id_a et id_b sont conjoints via la table relations_conjoints."""
            pair = self.db.spouse_pair(id_a, id_b)
            if not pair:
                return False
            row = self.db.conn.execute(
                "SELECT 1 FROM relations_conjoints WHERE membre_id=? AND conjoint_id=?",
                (pair[0], pair[1])
            ).fetchone()
            return row is not None

        def build_anc_html(member_id, depth=0, couple_partner_id=None):
            """Rend un ancêtre et ses parents récursivement.
            couple_partner_id : si fourni, ce partenaire sera affiché en mini-carte
            et ne sera PAS rendu séparément.
            """
            if member_id in rendered_anc_ids:
                return ""
            rendered_anc_ids.add(member_id)
            m = member_by_id.get(member_id)
            if not m:
                return ""

            # Parents du membre courant
            m_pere_id = m["pere_id"] if m["pere_id"] and m["pere_id"] in member_by_id else None
            m_mere_id = m["mere_id"] if m["mere_id"] and m["mere_id"] in member_by_id else None
            parents_html = ""
            if m_pere_id or m_mere_id:
                p_cards = ""
                # Vérifier si les deux parents sont conjoints → les grouper
                if m_pere_id and m_mere_id and _are_spouses(m_pere_id, m_mere_id):
                    # Choisir l'ordre : père principal, mère en mini-carte
                    rendered_as_couple.add(m_mere_id)
                    p_cards += build_anc_html(m_pere_id, depth + 1, couple_partner_id=m_mere_id)
                else:
                    if m_pere_id:
                        p_cards += build_anc_html(m_pere_id, depth + 1)
                    if m_mere_id:
                        p_cards += build_anc_html(m_mere_id, depth + 1)
                parents_html = f'<div class="anc-parents-row">{p_cards}</div>'

            # Conjoints à afficher en mini-carte :
            # - le couple_partner_id (passé explicitement) s'il est dans visible_ids
            # - les autres conjoints qui ne sont pas ancêtres eux-mêmes
            all_spouses = self.db.get_spouses(m["id"])
            mini_spouses = []
            if self.include_spouses_in_tree:
                # D'abord le partenaire de couple explicite
                if couple_partner_id and couple_partner_id in member_by_id:
                    partner = member_by_id[couple_partner_id]
                    mini_spouses.append(partner)
                # Puis les autres conjoints qui ne sont pas ancêtres
                for s in all_spouses:
                    if s["id"] == couple_partner_id:
                        continue
                    if s["id"] in all_anc_ids:
                        continue
                    if s["id"] in visible_ids and s["id"] != focus_id:
                        mini_spouses.append(s)

            cs = civil_status(m, all_spouses)
            deceased_cls = ' deceased' if is_deceased_any(m) else ''
            sexe_class = "male" if m["sexe"] == "Homme" else "female" if m["sexe"] == "Femme" else ""
            dead_class = " deceased-member" if is_deceased_any(m) else ""
            photo = f'<img class="small-photo" src="{member_image_src(m)}" alt="photo">'
            name_html = f'<div class="person-name">{FamilyTreeGraph.full_name_bilingual(m)}</div>'
            status_html = f'<span class="civil-status{deceased_cls}">{civil_bilingual(cs, m["sexe"] if "sexe" in m.keys() else None)}</span>' if show_civil else ""
            spouse_cards = "".join(self.render_spouse_mini_card(s, show_civil) for s in mini_spouses)
            card = f'<div class="anc-card-wrap"><div class="person {sexe_class}{dead_class}" data-member-id="{m["id"]}">{photo}{name_html}{status_html}</div>{spouse_cards}</div>'
            return f'<div class="anc-node">{parents_html}{card}</div>'

        # Rendu des parents directs du focus
        if not pere_id_focus and not mere_id_focus:
            return ""

        parts = ""
        # Si père ET mère sont tous deux présents ET conjoints → les grouper en couple
        if pere_id_focus and mere_id_focus and _are_spouses(pere_id_focus, mere_id_focus):
            rendered_as_couple.add(mere_id_focus)
            parts += build_anc_html(pere_id_focus, couple_partner_id=mere_id_focus)
        else:
            if pere_id_focus:
                parts += build_anc_html(pere_id_focus)
            if mere_id_focus and mere_id_focus not in rendered_as_couple:
                parts += build_anc_html(mere_id_focus)

        return f'<div class="anc-parents-row anc-top">{parts}</div>'

    def _render_node_down(self, member, children_by_parent, visible_ids, rendered_ids, show_civil):
        """Rendu top-down d'un nœud et ses descendants, avec regroupement des enfants par conjoint."""
        if member["id"] in rendered_ids:
            return ""
        rendered_ids.add(member["id"])
        spouses = [s for s in self.db.get_spouses(member["id"]) if s["id"] in visible_ids]
        cs = civil_status(member, self.db.get_spouses(member["id"]))
        deceased_cls = ' deceased' if is_deceased_any(member) else ''
        sexe_class = "male" if member["sexe"] == "Homme" else "female" if member["sexe"] == "Femme" else ""
        dead_class = " deceased-member" if is_deceased_any(member) else ""
        photo = f'<img class="small-photo" src="{member_image_src(member)}" alt="photo">'
        name_html = f'<div class="person-name">{FamilyTreeGraph.full_name_bilingual(member)}</div>'
        birth_html = f'<span class="birth-date" style="display:none;">{escape(member["naissance"])}</span>'
        status_html = f'<br><span class="civil-status{deceased_cls}">{civil_bilingual(cs, member["sexe"] if "sexe" in member.keys() else None)}</span>' if show_civil else ""

        # Rendre les mini-cartes conjoints et enregistrer lesquels ont été rendus
        rendered_spouse_ids = []
        spouse_cards = ""
        for s in spouses:
            if s["id"] not in rendered_ids:
                rendered_ids.add(s["id"])
                rendered_spouse_ids.append(s["id"])
                spouse_cards += self.render_spouse_mini_card(s, show_civil)

        couple_html = f'<div class="couple-group"><div class="person {sexe_class}{dead_class}" data-member-id="{member["id"]}">{photo}{name_html}{status_html}{birth_html}</div>{spouse_cards}</div>'

        # Regrouper les enfants par conjoint co-parent
        # Un enfant appartient à un "sous-groupe" si l'un de ses parents est un conjoint connu
        children_all = sorted(children_by_parent.get(member["id"], []), key=birth_sort_key)

        if len(rendered_spouse_ids) <= 1:
            # Cas simple : 0 ou 1 conjoint — pas de sous-groupement nécessaire
            child_html = "".join(
                self._render_node_down(c, children_by_parent, visible_ids, rendered_ids, show_civil)
                for c in children_all
            )
            children_section = "<ul>" + child_html + "</ul>" if child_html else ""
        else:
            # Plusieurs conjoints : regrouper les enfants par co-parent
            # Groupe par conjoint (via pere_id/mere_id de l'enfant)
            groups = {}  # spouse_id -> [children]
            no_group = []
            for child in children_all:
                matched = None
                for sid in rendered_spouse_ids:
                    if child["pere_id"] == sid or child["mere_id"] == sid:
                        matched = sid
                        break
                if matched is not None:
                    groups.setdefault(matched, []).append(child)
                else:
                    no_group.append(child)

            # Enfants sans conjoint identifié : groupe neutre
            if no_group:
                groups[None] = groups.get(None, []) + no_group

            sections = []
            for sid, group_children in groups.items():
                child_html = "".join(
                    self._render_node_down(c, children_by_parent, visible_ids, rendered_ids, show_civil)
                    for c in group_children
                )
                if not child_html:
                    continue
                if sid is not None:
                    spouse_obj = next((s for s in spouses if s["id"] == sid), None)
                    spouse_name = escape(FamilyTreeGraph.full_name(spouse_obj)) if spouse_obj else ""
                    label = f'<div class="children-group-label">Enfants avec {spouse_name}</div>'
                else:
                    label = ''
                sections.append(f'<li class="children-group-cell">{label}<ul class="children-group-row">{child_html}</ul></li>')

            children_section = f'<ul class="children-group">{"".join(sections)}</ul>' if sections else ""

        return f'<li>{couple_html}{children_section}</li>'

    def _render_topdown(self, members, visible_ids, show_civil):
        """Rendu top-down classique (mode all)."""
        children_by_parent = {}
        child_ids = set()
        for m in members:
            for parent_id in [m["pere_id"], m["mere_id"]]:
                if parent_id and parent_id in visible_ids:
                    children_by_parent.setdefault(parent_id, []).append(m)
                    child_ids.add(m["id"])
        parent_ids_visible = set()
        for m in members:
            for pid in [m["pere_id"], m["mere_id"]]:
                if pid and pid in visible_ids:
                    parent_ids_visible.add(pid)

        # Candidats racines : pas enfant dans l'arbre visible
        candidate_roots = [m for m in members if m["id"] not in child_ids]
        candidate_root_ids = {m["id"] for m in candidate_roots}

        # Identifier les conjoints à masquer comme racines séparées :
        # Un conjoint B est masqué comme racine si :
        #   1. B est conjoint d'un candidat racine A
        #   2. B n'a PAS d'enfants propres (enfants dont A n'est pas co-parent)
        # Ainsi, B sera rendu uniquement comme mini-carte de A.
        # Si B a ses propres enfants, il doit rester racine indépendante.
        spouses_to_hide = set()
        if self.include_spouses_in_tree:
            for relation in self.db.spouse_relations():
                a, b = relation["membre_id"], relation["conjoint_id"]
                # Les deux doivent être candidats racines
                if a not in candidate_root_ids or b not in candidate_root_ids:
                    continue
                # Calculer les enfants propres de b (dont a n'est pas parent)
                children_of_b = set(c["id"] for c in children_by_parent.get(b, []))
                children_of_a = set(c["id"] for c in children_by_parent.get(a, []))
                b_exclusive_children = children_of_b - children_of_a
                # Calculer les enfants propres de a (dont b n'est pas parent)
                a_exclusive_children = children_of_a - children_of_b
                # Si b n'a pas d'enfants exclusifs, il peut être masqué comme racine
                if not b_exclusive_children:
                    # Masquer le membre avec le plus grand id (arbitraire mais stable)
                    spouses_to_hide.add(b)
                elif not a_exclusive_children:
                    spouses_to_hide.add(a)
                # Si les deux ont des enfants exclusifs : les deux restent racines

        # Parmi les candidats, les conjoints sans enfants propres sont cachés
        # (ils seront rendus comme mini-carte de leur partenaire)
        # Mais si un conjoint caché est le SEUL candidat restant, ne pas le cacher
        effective_roots = [m for m in candidate_roots if m["id"] not in spouses_to_hide]
        if not effective_roots:
            effective_roots = candidate_roots

        # Cacher aussi les conjoints candidats-racines dont le partenaire
        # n'est PAS racine (ils seront rendus en mini-carte lors du rendu du partenaire)
        effective_ids = {m["id"] for m in effective_roots}
        extra_hide = set()
        for relation in self.db.spouse_relations():
            a, b = relation["membre_id"], relation["conjoint_id"]
            # Si a est dans les membres visibles mais pas racine (il sera rendu ailleurs)
            # et b est candidat racine -> cacher b
            if a in visible_ids and a not in effective_ids and b in candidate_root_ids and b not in spouses_to_hide:
                # b sera rendu comme mini-carte de a quand a sera rendu
                extra_hide.add(b)
            if b in visible_ids and b not in effective_ids and a in candidate_root_ids and a not in spouses_to_hide:
                extra_hide.add(a)

        effective_roots = [m for m in effective_roots if m["id"] not in extra_hide]
        if not effective_roots:
            effective_roots = candidate_roots

        roots = sorted(effective_roots or candidate_roots or members, key=birth_sort_key)
        rendered_ids = set()
        tree = "".join(self._render_node_down(root, children_by_parent, visible_ids, rendered_ids, show_civil) for root in roots)
        return f'<section class="card"><h2 data-i18n="family_tree">Arbre familial</h2><div id="family-html-tree" class="tree"><ul>{tree}</ul></div></section>'



    def render_graphviz_svg(self):
        try:
            ok = self.graph.generate_svg()
            if ok and Path(self.graph.svg_file).exists():
                svg = Path(self.graph.svg_file).read_text(encoding="utf-8", errors="ignore")
                return f'''
                <section class="card">
                    <h2>Arbre graphique Graphviz</h2>
                    <div class="zoom-controls">
                        <button type="button" onclick="adminToggleBirthDates()">Admin : Afficher / Cacher dates naissance</button>
                    </div>
                    <div class="svg-box">
                        <div id="graphviz-content" class="graphviz-content">{svg}</div>
                    </div>
                </section>
                '''
            return '<section class="card"><h2>Arbre graphique Graphviz</h2><p>Aucun membre à afficher.</p></section>'
        except FileNotFoundError:
            return '<section class="card warning"><h2>Graphviz non trouvé</h2><p>Installez Graphviz si vous souhaitez le graphique SVG. L’arbre HTML reste disponible.</p></section>'
        except subprocess.CalledProcessError as e:
            return f'<section class="card warning"><h2>Erreur Graphviz</h2><pre>{escape(e.stderr or str(e))}</pre></section>'

    def graphviz_available(self):
        return shutil.which("dot") is not None

    def render_tree_display(self):
        scope_labels = {
            "all": "Arbre complet",
            "ancestors": "Ascendants",
            "descendants": "Enfants et petits-enfants",
            "both": "Asc. + Desc.",
            "siblings": "Frères et sœurs",
            "connected": "Arbre entier du membre",
        }
        focus = self.db.get_member(self.focus_member_id) if self.focus_member_id else None
        focus_text = f" — {FamilyTreeGraph.full_name(focus)}" if focus and self.tree_scope != "all" else ""
        spouse_text = "avec conjoints" if self.include_spouses_in_tree else "sans conjoints"
        scope_member_id = self.focus_member_id
        tree_content = self.render_html_tree()
        all_members = self.db.members()
        total_membres = len(all_members)
        membres_affiches = len(self.members_for_tree())
        nb_decedes = sum(1 for m in all_members if is_deceased_any(m))
        focus_options = ['<option value="">Sélectionner un membre...</option>']
        for m in self.db.members():
            selected = " selected" if scope_member_id and int(scope_member_id) == int(m["id"]) else ""
            name_fr = escape(FamilyTreeGraph.full_name(m, "fr"))
            name_ar = escape(FamilyTreeGraph.full_name(m, "ar"))
            focus_options.append(
                f'<option value="{m["id"]}"{selected} data-fr="{name_fr} — ID {m["id"]}" data-ar="{name_ar} — ID {m["id"]}">{name_fr} — ID {m["id"]}</option>'
            )

        return f"""
        <section class="card tree-view-card tree-view-selector" aria-labelledby="tree-view-title">
            <div class="tree-view-header">
                <div>
                    <p class="eyebrow" data-i18n="filter_tree">Filtrer l'arbre</p>
                    <h2 id="tree-view-title"><span data-i18n="family_tree">Arbre familial</span>
                        <span class="member-count-badge">{membres_affiches} / {total_membres} <span data-i18n="members">membres</span></span>
                        {f'<span class="deceased-count-badge" id="deceased-badge" data-i18n-deceased-nb="{nb_decedes}">&#x2020; {nb_decedes} décédé{"s" if nb_decedes>1 else ""}</span>' if nb_decedes else ''}
                    </h2>
                </div>
                <span class="current-tree-mode" data-scope="{escape(self.tree_scope)}" data-spouses="{'1' if self.include_spouses_in_tree else '0'}">{escape(scope_labels.get(self.tree_scope, "Arbre complet"))}{escape(focus_text)} — {escape(spouse_text)}</span>
            </div>
            <div class="tree-branch-controls">
                <select id="tree-focus-selector" onchange="selectTreeFocusMember(this.value)">
                    {"".join(focus_options)}
                </select>
                <div class="tree-scope-actions">
                    {self.tree_scope_link("all", "Arbre complet", scope_member_id, "complete_tree", "Afficher l'arbre généalogique entier", "tip_complete")}
                    {self.tree_scope_link("ancestors", "Ascendants", scope_member_id, "ancestors", "Parents, grands-parents et lignée ascendante du membre choisi", "tip_ancestors")}
                    {self.tree_scope_link("descendants", "Enfants et petits-enfants", scope_member_id, "descendants", "Enfants, petits-enfants et toute la descendance du membre choisi", "tip_descendants")}
                    {self.tree_scope_link("both", "Asc. + Desc.", scope_member_id, "asc_desc", "Ascendants et descendants réunis autour du membre choisi", "tip_both")}
                    {self.tree_scope_link("siblings", "Frères et sœurs", scope_member_id, "siblings", "Frères et sœurs (mêmes parents) du membre choisi", "tip_siblings")}
                    {self.tree_scope_link("connected", "Arbre entier du membre", scope_member_id, "connected", "Famille proche du membre choisi : 3 générations d'ascendants et de descendants", "tip_connected")}
                    <span class="scope-sep"></span>
                    {self.tree_spouse_toggle_link()}
                    <span class="scope-sep"></span>
                    {self.tree_civil_toggle_link()}
                    <span class="scope-sep"></span>
                    {self.tree_deceased_toggle_link()}
                </div>
            </div>
        </section>
        <div id="tree-print-area" class="tree-print-area">
            {tree_content}
        </div>
        """

    def render_prophet_page(self):
        """Page autonome lecture seule : arbre du Prophète Mohamed ﷺ.
        Utilise une WebApp en mémoire — ne touche jamais à la base principale."""
        v = APP_VERSION
        tree_content = self.render_html_tree()
        all_members = self.db.members()
        total = len(all_members)

        # CSS minimal réutilisant les mêmes variables que render_page
        css_shared = """
:root{--blue-900:#1e3a8a;--blue-700:#1d4ed8;--blue-600:#2563eb;--blue-100:#dbeafe;
  --teal-700:#0f766e;--teal-600:#0d9488;--red-600:#dc2626;--green-600:#059669;
  --slate-900:#0f172a;--slate-800:#1e293b;--slate-700:#334155;--slate-500:#64748b;
  --slate-400:#94a3b8;--slate-300:#cbd5e1;--slate-200:#e2e8f0;--slate-100:#f1f5f9;
  --male-bg:#dbeafe;--male-border:#93c5fd;--male-text:#1e3a8a;
  --female-bg:#fce7f3;--female-border:#f9a8d4;--female-text:#831843;
  --radius-sm:8px;--radius-md:12px;--radius-lg:16px;
  --shadow-sm:0 1px 3px rgba(0,0,0,.08);--shadow-md:0 4px 12px rgba(0,0,0,.08);
  --app-bg:linear-gradient(135deg,#eef2ff 0%,#dbeafe 45%,#f0f9ff 100%);
  --card-bg:rgba(255,255,255,.97);--card-border:rgba(255,255,255,.6);
  --text-main:#1e293b;--text-strong:#0f172a;--text-muted:#64748b;
  --node-bg:#ffffff;--node-border:#cbd5e1;--node-name:#0f172a;
  --input-bg:#ffffff;--input-border:#cbd5e1;--tree-bg:#fafbfc;
  --line-color:#cbd5e1;--header-bg:rgba(15,23,42,.92);}
html[data-theme="dark"]{
  --app-bg:linear-gradient(135deg,#0b1120 0%,#0f172a 50%,#020617 100%);
  --card-bg:rgba(30,41,59,.92);--card-border:rgba(148,163,184,.12);
  --text-main:#e2e8f0;--text-strong:#f8fafc;--text-muted:#94a3b8;
  --node-bg:#1e293b;--node-border:#334155;--node-name:#f1f5f9;
  --input-bg:#0f172a;--input-border:#334155;--tree-bg:#111827;--line-color:#334155;
  --header-bg:rgba(15,23,42,.97);}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0;}
body{font-family:'Segoe UI',system-ui,sans-serif;background:var(--app-bg);
  color:var(--text-main);min-height:100vh;}
header{background:var(--header-bg);color:#fff;padding:12px 24px;
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  position:sticky;top:0;z-index:100;backdrop-filter:blur(8px);}
.brand{display:flex;align-items:center;gap:12px;}
.brand-mark{font-size:28px;}
.brand-text h1{font-size:1.15rem;font-weight:700;letter-spacing:-.01em;}
.brand-text .sub{font-size:.78rem;opacity:.7;margin-top:1px;}
.badge-readonly{background:rgba(245,158,11,.25);color:#fbbf24;border:1px solid rgba(245,158,11,.4);
  border-radius:20px;font-size:.72rem;font-weight:600;padding:3px 10px;letter-spacing:.03em;}
.tb-right{display:flex;align-items:center;gap:8px;}
.btn-back{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.2);
  color:#fff;border-radius:8px;padding:7px 14px;font-size:.85rem;cursor:pointer;
  text-decoration:none;display:inline-flex;align-items:center;gap:5px;}
.btn-back:hover{background:rgba(255,255,255,.2);}
.btn-theme-small{background:rgba(245,158,11,.2);border:1px solid rgba(245,158,11,.35);
  color:#fff;border-radius:8px;padding:7px 12px;font-size:.9rem;cursor:pointer;}
.page-wrap{max-width:1400px;margin:0 auto;padding:24px 20px;}
.prophet-hero{background:var(--card-bg);border:1px solid var(--card-border);
  border-radius:16px;padding:28px 32px;margin-bottom:24px;
  display:flex;align-items:center;gap:20px;
  box-shadow:0 4px 20px rgba(0,0,0,.07);}
.hero-icon{font-size:52px;flex-shrink:0;}
.hero-body h2{font-size:1.35rem;font-weight:700;color:var(--text-strong);margin-bottom:6px;}
.hero-body p{color:var(--text-muted);font-size:.9rem;line-height:1.6;}
.hero-badge{display:inline-block;background:rgba(5,150,105,.15);color:#059669;
  border:1px solid rgba(5,150,105,.3);border-radius:20px;
  font-size:.75rem;font-weight:600;padding:3px 10px;margin-top:8px;}
.section-card{background:var(--card-bg);border:1px solid var(--card-border);
  border-radius:14px;padding:20px;margin-bottom:20px;
  box-shadow:0 2px 12px rgba(0,0,0,.05);}
.section-card h2{font-size:1rem;font-weight:700;color:var(--text-strong);
  margin-bottom:16px;padding-bottom:10px;border-bottom:1px solid var(--node-border);
  display:flex;align-items:center;gap:8px;}
/* Arbre */
.tree{overflow-x:auto;padding:12px 0;}
.tree ul{list-style:none;padding-left:0;display:flex;flex-wrap:wrap;
  gap:10px;justify-content:center;}
.tree>ul{justify-content:flex-start;}
.tree li{position:relative;padding:0;}
.person{background:var(--node-bg);border:1.5px solid var(--node-border);
  border-radius:10px;padding:8px 10px;min-width:120px;max-width:160px;
  font-size:.78rem;text-align:center;cursor:default;
  box-shadow:var(--shadow-sm);transition:box-shadow .15s;}
.person.male{background:var(--male-bg);border-color:var(--male-border);color:var(--male-text);}
.person.female{background:var(--female-bg);border-color:var(--female-border);color:var(--female-text);}
/* Décédés : on atténue légèrement la carte mais le texte reste pleinement lisible. */
.person.deceased-member{opacity:1;}
.person.deceased-member .small-photo{opacity:.7;}
.person-name{font-weight:700;font-size:.82rem;color:var(--node-name);margin-top:4px;line-height:1.25;}
.person.male .person-name{color:#0b2e6b;}
.person.female .person-name{color:#7a1340;}
.civil-status{font-size:.7rem;color:var(--text-muted);}
.civil-status.deceased{color:var(--red-600,#dc2626);}
.small-photo{width:44px;height:44px;border-radius:50%;object-fit:cover;}
.spouse-card{border-style:dashed;font-size:.72rem;min-width:100px;}
.focus-person{border-width:2.5px;border-color:#059669 !important;
  box-shadow:0 0 0 3px rgba(5,150,105,.2),var(--shadow-md);}
.couple-wrap,.focus-couple{display:flex;align-items:flex-start;gap:6px;flex-wrap:wrap;}
.tree ul ul{padding-left:20px;border-left:2px solid var(--line-color);
  margin-top:10px;margin-left:10px;}
.anc-node{text-align:center;}
.anc-parents-row{display:flex;gap:12px;justify-content:center;margin-bottom:8px;}
.ancestors-section,.focus-section,.descendants-section{margin-bottom:16px;}
.focus-section{border-top:2px dashed var(--line-color);
  border-bottom:2px dashed var(--line-color);padding:12px 0;}
/* Stats rapides */
.quick-stats{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:24px;}
.qs-card{background:var(--card-bg);border:1px solid var(--card-border);
  border-radius:12px;padding:14px 18px;flex:1;min-width:120px;text-align:center;
  box-shadow:var(--shadow-sm);}
.qs-val{font-size:1.6rem;font-weight:800;color:var(--blue-600);}
.qs-label{font-size:.75rem;color:var(--text-muted);margin-top:2px;}
/* Legend */
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:.78rem;margin-bottom:16px;}
.leg-item{display:flex;align-items:center;gap:5px;}
.leg-dot{width:12px;height:12px;border-radius:3px;flex-shrink:0;}

select#lang-select{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:115px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; vertical-align:middle !important;
}
select#lang-select option{ background:#ffffff; color:#1e3a5f; }
"""

        nb_hommes = sum(1 for m in all_members if m["sexe"] == "Homme")
        nb_femmes = sum(1 for m in all_members if m["sexe"] == "Femme")
        nb_epouses = sum(1 for m in all_members if m["sexe"] == "Femme" and
                         any(s["prenom"] and "Mohamed" in s["prenom"]
                             for s in self.db.get_spouses(m["id"])))

        quick_stats = f"""
        <div class="quick-stats">
            <div class="qs-card"><div class="qs-val">{total}</div><div class="qs-label" data-i18n="stat_members">Membres</div></div>
            <div class="qs-card"><div class="qs-val">{nb_hommes}</div><div class="qs-label" data-i18n="stat_men">Hommes</div></div>
            <div class="qs-card"><div class="qs-val">{nb_femmes}</div><div class="qs-label" data-i18n="stat_women">Femmes</div></div>
        </div>"""

        legend = """
        <div class="legend">
            <div class="leg-item"><div class="leg-dot" style="background:#dbeafe;border:1.5px solid #93c5fd;"></div><span data-i18n="leg_man">Homme</span></div>
            <div class="leg-item"><div class="leg-dot" style="background:#fce7f3;border:1.5px solid #f9a8d4;"></div><span data-i18n="leg_woman">Femme</span></div>
            <div class="leg-item"><div class="leg-dot" style="background:#fff;border:2.5px solid #059669;"></div><span data-i18n="leg_focus">Membre central</span></div>
            <div class="leg-item"><div class="leg-dot" style="background:#fff;border:1.5px dashed #94a3b8;"></div><span data-i18n="leg_spouse">Conjoint(e)</span></div>
        </div>"""

        # Préparer le contenu de l'arbre AVANT le f-string final
        _members = self.members_for_tree()
        _visible_ids = {m["id"] for m in _members}
        _raw_tree = self._render_topdown(_members, _visible_ids, True)
        # _render_topdown retourne une <section> complète ; on en extrait juste les <li>
        _start = _raw_tree.find('<ul>') + 4
        _end   = _raw_tree.rfind('</ul>')
        tree_inner = _raw_tree[_start:_end] if _start > 4 and _end > 0 else ""

        js = """
function toggleTheme(){
  var t=document.documentElement.getAttribute('data-theme')||'light';
  document.documentElement.setAttribute('data-theme',t==='dark'?'light':'dark');
  document.getElementById('theme-btn').textContent=t==='dark'?'🌙':'☀️';
  localStorage.setItem('theme',t==='dark'?'light':'dark');
}
(function(){
  var t=localStorage.getItem('theme')||'light';
  document.documentElement.setAttribute('data-theme',t);
  var b=document.getElementById('theme-btn');
  if(b) b.textContent=t==='dark'?'☀️':'🌙';
})();

/* ── Internationalisation FR / AR (partagée avec la page principale) ── */
var PROPHET_I18N = {
  fr: {
    page_title:"Arbre du Prophète Mohamed ﷺ",
    hero_sub:"Exemple de démonstration · MNG e-Familia",
    readonly:"👁 Lecture seule — données non enregistrées",
    back:"← Retour à ma famille",
    hero_h2:"Arbre généalogique du Prophète Mohamed ﷺ",
    hero_p:"Lignée depuis Adnan jusqu'au Prophète ﷺ (20 générations), ses 11 épouses (Ummahât al-Mu'minîn), ses 7 enfants et ses petits-enfants de Fatima az-Zahra et Ali.",
    hero_badge:"☪ Cet arbre est un exemple de démonstration — il n'affecte pas vos données",
    tree_h2:"🌳 Arbre familial interactif",
    stat_members:"Membres", stat_men:"Hommes", stat_women:"Femmes",
    leg_man:"Homme", leg_woman:"Femme", leg_focus:"Membre central", leg_spouse:"Conjoint(e)"
  },
  en: {
    page_title:"Tree of Prophet Mohamed ﷺ",
    hero_sub:"Demo example · MNG e-Familia",
    readonly:"👁 Read-only — data not saved",
    back:"← Back to my family",
    hero_h2:"Family tree of Prophet Mohamed ﷺ",
    hero_p:"Lineage from Adnan to the Prophet ﷺ (20 generations), his 11 wives (Ummahāt al-Mu'minīn), his 7 children and his grandchildren from Fatima az-Zahra and Ali.",
    hero_badge:"☪ This tree is a demo example — it does not affect your data",
    tree_h2:"🌳 Interactive family tree",
    stat_members:"Members", stat_men:"Men", stat_women:"Women",
    leg_man:"Man", leg_woman:"Woman", leg_focus:"Central member", leg_spouse:"Spouse"
  },
  es: {
    page_title:"Árbol del Profeta Mahoma ﷺ",
    hero_sub:"Ejemplo de demostración · MNG e-Familia",
    readonly:"👁 Solo lectura — datos no guardados",
    back:"← Volver a mi familia",
    hero_h2:"Árbol genealógico del Profeta Mahoma ﷺ",
    hero_p:"Linaje desde Adnán hasta el Profeta ﷺ (20 generaciones), sus 11 esposas (Ummahāt al-Mu'minīn), sus 7 hijos y sus nietos de Fátima az-Zahra y Alí.",
    hero_badge:"☪ Este árbol es un ejemplo de demostración — no afecta a tus datos",
    tree_h2:"🌳 Árbol genealógico interactivo",
    stat_members:"Miembros", stat_men:"Hombres", stat_women:"Mujeres",
    leg_man:"Hombre", leg_woman:"Mujer", leg_focus:"Miembro central", leg_spouse:"Cónyuge"
  },
  tr: {
    page_title:"Hz. Muhammed'in ﷺ soy ağacı",
    hero_sub:"Demo örneği · MNG e-Familia",
    readonly:"👁 Salt okunur — veriler kaydedilmedi",
    back:"← Aileme dön",
    hero_h2:"Hz. Muhammed'in ﷺ soy ağacı",
    hero_p:"Adnan'dan Peygamber'e ﷺ (20 nesil), 11 eşi (Ümmühâtü'l-Mü'minîn), 7 çocuğu ve Fatıma ez-Zehra ile Ali'den torunları.",
    hero_badge:"☪ Bu ağaç bir demo örneğidir — verilerinizi etkilemez",
    tree_h2:"🌳 Etkileşimli soy ağacı",
    stat_members:"Üyeler", stat_men:"Erkekler", stat_women:"Kadınlar",
    leg_man:"Erkek", leg_woman:"Kadın", leg_focus:"Merkez üye", leg_spouse:"Eş"
  },
  ar: {
    page_title:"شجرة النبي محمد ﷺ",
    hero_sub:"مثال توضيحي · MNG e-Familia",
    readonly:"👁 للقراءة فقط — البيانات غير محفوظة",
    back:"← العودة إلى عائلتي",
    hero_h2:"شجرة نسب النبي محمد ﷺ",
    hero_p:"النسب من عدنان إلى النبي ﷺ (20 جيلاً)، وزوجاته الإحدى عشرة (أمهات المؤمنين)، وأبناؤه السبعة وأحفاده من فاطمة الزهراء وعلي.",
    hero_badge:"☪ هذه الشجرة مثال توضيحي — لا تؤثر على بياناتك",
    tree_h2:"🌳 شجرة العائلة التفاعلية",
    stat_members:"الأعضاء", stat_men:"الذكور", stat_women:"الإناث",
    leg_man:"رجل", leg_woman:"امرأة", leg_focus:"العضو المحوري", leg_spouse:"الزوج/الزوجة"
  }
};
function applyProphetLang(lang){
  var dict = PROPHET_I18N[lang] || PROPHET_I18N.fr;
  document.documentElement.setAttribute('lang', lang);
  document.documentElement.setAttribute('dir', lang==='ar' ? 'rtl' : 'ltr');
  document.querySelectorAll('[data-i18n]').forEach(function(el){
    var k = el.getAttribute('data-i18n');
    if (dict[k]) el.textContent = dict[k];
  });
  // Noms des membres : rendus en bilingue (data-fr / data-ar / data-en / data-es / data-tr)
  document.querySelectorAll('.bi-name, .bi-opt').forEach(function(el){
    var attr = lang==='ar' ? 'data-ar' : (lang==='en' ? 'data-en' : (lang==='es' ? 'data-es' : (lang==='tr' ? 'data-tr' : 'data-fr')));
    var v = el.getAttribute(attr) || el.getAttribute('data-fr');
    if (v) el.textContent = v;
  });
  var lb = document.getElementById('lang-btn');
  if (lb) { var L=['fr','ar','en','es','tr'],LB={fr:'FR',ar:'ع',en:'EN',es:'ES',tr:'TR'}; var ix=L.indexOf(lang); lb.textContent=LB[L[(ix+1)%L.length]]; }
  var ls = document.getElementById('lang-select'); if (ls) ls.value = lang;
}
function toggleProphetLang(){
  var L=['fr','ar','en','es','tr'];
  var cur = document.documentElement.getAttribute('lang') || 'fr';
  var ix = L.indexOf(cur);
  var next = L[(ix+1)%L.length];
  try { localStorage.setItem('mng_lang', next); } catch(e){}
  applyProphetLang(next);
}
function setProphetLang(lang){
  if(!lang) return;
  try { localStorage.setItem('mng_lang', lang); } catch(e){}
  applyProphetLang(lang);
}
(function(){
  var saved = 'fr';
  try { saved = localStorage.getItem('mng_lang') || 'fr'; } catch(e){}
  applyProphetLang(saved);
})();
"""

        return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Arbre du Prophète Mohamed ﷺ — MNG e-Familia</title>
<style>{css_shared}</style>
</head>
<body>

<header>
  <div class="brand">
    <div class="brand-mark">☪</div>
    <div class="brand-text">
      <h1 data-i18n="page_title">Arbre du Prophète Mohamed ﷺ</h1>
      <span class="sub"><span data-i18n="hero_sub">Exemple de démonstration · MNG e-Familia</span> V{v} — © 2026</span>
    </div>
  </div>
  <div class="tb-right">
    <span class="badge-readonly" data-i18n="readonly">👁 Lecture seule — données non enregistrées</span>
    <select id="lang-select" onchange="setProphetLang(this.value)" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
    <button class="btn-theme-small" id="theme-btn" onclick="toggleTheme()">🌙</button>
    <a class="btn-back" href="/" data-i18n="back">← Retour à ma famille</a>
  </div>
</header>

<div class="page-wrap">

  <div class="prophet-hero">
    <div class="hero-icon">🕌</div>
    <div class="hero-body">
      <h2 data-i18n="hero_h2">Arbre généalogique du Prophète Mohamed ﷺ</h2>
      <p data-i18n="hero_p">
        Lignée depuis <strong>Adnan</strong> jusqu'au Prophète ﷺ (20 générations),
        ses <strong>11 épouses</strong> (Ummahât al-Mu'minîn),
        ses <strong>7 enfants</strong> et ses petits-enfants de <strong>Fatima az-Zahra</strong> et Ali.
      </p>
      <span class="hero-badge" data-i18n="hero_badge">☪ Cet arbre est un exemple de démonstration — il n'affecte pas vos données</span>
    </div>
  </div>

  {quick_stats}

  <div class="section-card">
    <h2 data-i18n="tree_h2">🌳 Arbre familial interactif</h2>
    {legend}
    <div class="tree">
      {tree_inner}
    </div>
  </div>

</div>

<script>{js}</script>
</body>
</html>"""


    def render_pyramide(self):
        """Génère une page HTML autonome avec la pyramide des âges SVG."""
        import datetime, math
        v = APP_VERSION
        members = self.db.members()
        today = datetime.date.today()

        # Calculer l'âge de chaque membre vivant avec date de naissance valide
        import re as _re
        data_h = {}  # tranche -> count hommes
        data_f = {}  # tranche -> count femmes
        tranches = list(range(0, 100, 5))  # 0-4, 5-9, ..., 95-99, 100+

        for m in members:
            if is_deceased_any(m):
                continue
            naissance = (m["naissance"] or "").strip()
            if not _re.fullmatch(r'\d{4}-\d{2}-\d{2}', naissance):
                continue
            try:
                dn = datetime.date.fromisoformat(naissance)
                age = (today - dn).days // 365
            except Exception:
                continue
            tranche = min((age // 5) * 5, 95)
            sexe = (m["sexe"] or "").strip()
            if sexe == "Homme":
                data_h[tranche] = data_h.get(tranche, 0) + 1
            elif sexe == "Femme":
                data_f[tranche] = data_f.get(tranche, 0) + 1

        # SVG pyramid
        bar_h = 22
        gap = 4
        margin_left = 60
        margin_right = 60
        label_w = 40
        chart_w = 320
        total_h = len(tranches) * (bar_h + gap) + 80
        max_val = max([max(data_h.values(), default=0), max(data_f.values(), default=0), 1])

        bars_svg = []
        for i, t in enumerate(reversed(tranches)):
            y = 50 + i * (bar_h + gap)
            label = f"{t}–{t+4}" if t < 95 else "95+"
            vh = data_h.get(t, 0)
            vf = data_f.get(t, 0)
            bw_h = int(vh / max_val * chart_w)
            bw_f = int(vf / max_val * chart_w)
            cx = margin_left + label_w + chart_w  # centre

            # barre hommes (gauche)
            bars_svg.append(
                f'<rect x="{cx - bw_h}" y="{y}" width="{bw_h}" height="{bar_h}" fill="#3b82f6" rx="3"/>'
            )
            if vh:
                bars_svg.append(
                    f'<text x="{cx - bw_h - 4}" y="{y + bar_h//2 + 5}" text-anchor="end" font-size="11" fill="#1e40af">{vh}</text>'
                )
            # barre femmes (droite)
            bars_svg.append(
                f'<rect x="{cx + 2}" y="{y}" width="{bw_f}" height="{bar_h}" fill="#ec4899" rx="3"/>'
            )
            if vf:
                bars_svg.append(
                    f'<text x="{cx + bw_f + 6}" y="{y + bar_h//2 + 5}" text-anchor="start" font-size="11" fill="#9d174d">{vf}</text>'
                )
            # label tranche centrale
            bars_svg.append(
                f'<text x="{cx}" y="{y + bar_h//2 + 5}" text-anchor="middle" font-size="10" fill="#475569">{label}</text>'
            )

        svg_w = margin_left + label_w + chart_w * 2 + margin_right
        svg_content = f"""<svg viewBox="0 0 {svg_w} {total_h}" xmlns="http://www.w3.org/2000/svg" style="width:100%;max-width:{svg_w}px">
  <rect width="{svg_w}" height="{total_h}" fill="#f8fafc" rx="12"/>
  <text x="{margin_left + label_w + chart_w//2}" y="28" text-anchor="middle" font-size="13" fill="#3b82f6" font-weight="600" data-i18n="pyr_men_arrow">◀ Hommes</text>
  <text x="{margin_left + label_w + chart_w + chart_w//2}" y="28" text-anchor="middle" font-size="13" fill="#ec4899" font-weight="600" data-i18n="pyr_women_arrow">Femmes ▶</text>
  <line x1="{margin_left + label_w + chart_w}" y1="36" x2="{margin_left + label_w + chart_w}" y2="{total_h - 20}" stroke="#cbd5e1" stroke-width="1.5"/>
  {''.join(bars_svg)}
</svg>"""

        nb_h = sum(data_h.values())
        nb_f = sum(data_f.values())
        nb_total = nb_h + nb_f

        return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pyramide des âges — MNG e-Familia</title>
<style>
  body{{font-family:'Segoe UI',system-ui,Arial,sans-serif;background:#0f172a;margin:0;padding:20px;color:#1e293b;}}
select#lang-select{{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:115px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; vertical-align:middle !important;
}}
select#lang-select option{{ background:#ffffff; color:#1e3a5f; }}

  .card{{background:white;border-radius:16px;padding:24px;max-width:820px;margin:0 auto;box-shadow:0 10px 40px rgba(0,0,0,.3);}}
  h1{{font-size:1.3rem;color:#1e3a8a;margin-bottom:4px;}}
  .sub{{font-size:13px;color:#64748b;margin-bottom:20px;}}
  .stats{{display:flex;gap:16px;margin-bottom:20px;flex-wrap:wrap;}}
  .stat{{background:#f1f5f9;border-radius:10px;padding:10px 18px;text-align:center;}}
  .stat-n{{font-size:1.5rem;font-weight:700;}}
  .stat-l{{font-size:12px;color:#64748b;}}
  .h-color{{color:#3b82f6;}}.f-color{{color:#ec4899;}}.t-color{{color:#0f172a;}}
  a.back{{display:inline-block;margin-top:20px;color:#2563eb;font-size:13px;text-decoration:none;}}
  a.back:hover{{text-decoration:underline;}}
</style>
</head>
<body>
<div class="card">
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
    <a class="back" href="/" data-i18n="back_to_tree" style="white-space:nowrap;">← Retour à l'arbre</a>
    <h1 data-i18n="pyr_title" style="margin:0;flex:1;text-align:center;">📊 Pyramide des âges</h1>
    <select id="lang-select" onchange="setLang(this.value)" data-i18n-title="language_title" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
  </div>
  <p class="sub"><span data-i18n="pyr_sub">Membres vivants avec date de naissance renseignée</span> · MNG e-Familia V{v} — © 2026</p>
  <div class="stats">
    <div class="stat"><div class="stat-n t-color">{nb_total}</div><div class="stat-l" data-i18n="pyr_total">Total</div></div>
    <div class="stat"><div class="stat-n h-color">{nb_h}</div><div class="stat-l" data-i18n="pyr_men">Hommes</div></div>
    <div class="stat"><div class="stat-n f-color">{nb_f}</div><div class="stat-l" data-i18n="pyr_women">Femmes</div></div>
  </div>
  {svg_content}
</div>
{self._standalone_i18n_script()}
</body>
</html>"""

    def _collect_events(self):
        """Rassemble tous les événements (naissances, mariages, décès) avec mois/jour."""
        import re as _re
        members = self.db.members()
        by_id = {m["id"]: m for m in members}
        events = []

        def valid(d):
            return bool(d and _re.fullmatch(r'\d{4}-\d{2}-\d{2}', d.strip()))

        for m in members:
            name = FamilyTreeGraph.full_name(m)
            name_ar = FamilyTreeGraph.full_name(m, "ar")
            naissance = (m["naissance"] or "").strip()
            if valid(naissance):
                y, mo, d = naissance.split("-")
                events.append({"type": "naissance", "month": int(mo), "day": int(d),
                               "year": int(y), "date": naissance, "label": name,
                               "label_fr": name, "label_ar": name_ar, "member_id": m["id"]})
            deces = (m["deces"] or "").strip()
            if valid(deces):
                y, mo, d = deces.split("-")
                events.append({"type": "deces", "month": int(mo), "day": int(d),
                               "year": int(y), "date": deces, "label": name,
                               "label_fr": name, "label_ar": name_ar, "member_id": m["id"]})

        # Mariages (une seule fois par couple)
        seen_pairs = set()
        for rel in self.db.spouse_relations():
            md = (rel["date_mariage"] or "").strip() if "date_mariage" in rel.keys() else ""
            if not valid(md):
                continue
            a, b = rel["membre_id"], rel["conjoint_id"]
            pair = tuple(sorted((a, b)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            na = FamilyTreeGraph.full_name(by_id[a]) if a in by_id else "?"
            nb = FamilyTreeGraph.full_name(by_id[b]) if b in by_id else "?"
            na_ar = FamilyTreeGraph.full_name(by_id[a], "ar") if a in by_id else "?"
            nb_ar = FamilyTreeGraph.full_name(by_id[b], "ar") if b in by_id else "?"
            y, mo, d = md.split("-")
            events.append({"type": "mariage", "month": int(mo), "day": int(d),
                           "year": int(y), "date": md, "label": f"{na} & {nb}",
                           "label_fr": f"{na} & {nb}", "label_ar": f"{na_ar} & {nb_ar}",
                           "member_id": a})
        return events

    def render_calendar(self, selected_noms=None):
        """Page autonome : calendrier mémorial des événements familiaux."""
        import datetime
        all_noms = sorted({m["nom"] for m in self.db.members() if m["nom"]})
        selected_noms = [n for n in (selected_noms or []) if n in all_noms]
        events_all = self._collect_events()
        if selected_noms:
            sel_set = set(selected_noms)
            sel_ids = {m["id"] for m in self.db.members() if (m["nom"] or "") in sel_set}
            events = [e for e in events_all if e["member_id"] in sel_ids]
        else:
            events = events_all
        today = datetime.date.today()
        v = APP_VERSION
        nom_options = "".join(
            f'<option value="{escape(n)}"{"  selected" if n in selected_noms else ""}>{escape(n)}</option>'
            for n in all_noms
        )
        filtre_badge = (
            f'<span style="font-size:12px;font-weight:700;color:#fff;background:#2563eb;'
            f'padding:3px 12px;border-radius:999px;">'
            f'Filtre : {escape(", ".join(selected_noms))}</span>'
        ) if selected_noms else ""

        mois_noms = ["", "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
                     "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
        mois_ar = ["", "جانفي", "فيفري", "مارس", "أفريل", "ماي", "جوان",
                   "جويلية", "أوت", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
        mois_en = ["", "January", "February", "March", "April", "May", "June",
                   "July", "August", "September", "October", "November", "December"]
        type_meta = {
            "naissance": ("🎂", "Naissance", "#2563eb", "ولادة", "Birth"),
            "mariage": ("💍", "Mariage", "#7c3aed", "زواج", "Marriage"),
            "deces": ("🕊️", "Décès", "#6b7280", "وفاة", "Death"),
        }

        # Prochains événements (anniversaires à venir dans l'année)
        def next_occurrence(ev):
            try:
                d = datetime.date(today.year, ev["month"], ev["day"])
            except ValueError:
                return None
            if d < today:
                try:
                    d = datetime.date(today.year + 1, ev["month"], ev["day"])
                except ValueError:
                    return None
            return d

        upcoming = []
        for ev in events:
            nxt = next_occurrence(ev)
            if nxt:
                days = (nxt - today).days
                upcoming.append((days, nxt, ev))
        upcoming.sort(key=lambda x: x[0])
        next_html = ""
        for days, nxt, ev in upcoming[:6]:
            emoji, tlabel, color, tlabel_ar, tlabel_en = type_meta[ev["type"]]
            when_fr = "Aujourd'hui !" if days == 0 else ("Demain" if days == 1 else f"dans {days} jours")
            when_ar = "اليوم !" if days == 0 else ("غداً" if days == 1 else f"بعد {days} يوم")
            when_en = "Today!" if days == 0 else ("Tomorrow" if days == 1 else f"in {days} days")
            ann_fr = ann_ar = ann_en = ""
            if ev["type"] == "naissance":
                ann_fr = f"{nxt.year - ev['year']} ans"; ann_ar = f"{nxt.year - ev['year']} سنة"; ann_en = f"{nxt.year - ev['year']} yrs"
            elif ev["type"] == "mariage":
                ann_fr = f"{nxt.year - ev['year']}e anniversaire"; ann_ar = f"الذكرى {nxt.year - ev['year']}"; ann_en = f"{nxt.year - ev['year']}th anniversary"
            label_bi = bi_value(ev.get("label_fr", ev["label"]), ev.get("label_ar", ev["label"]))
            meta_bi = bi_value3(tlabel + (' · ' + ann_fr if ann_fr else ''),
                               tlabel_ar + (' · ' + ann_ar if ann_ar else ''),
                               tlabel_en + (' · ' + ann_en if ann_en else ''))
            next_html += f"""<div class="next-event" style="border-left-color:{color}">
                <span class="next-emoji">{emoji}</span>
                <div class="next-body">
                    <div class="next-label"><a href="/membre/{ev['member_id']}">{label_bi}</a></div>
                    <div class="next-meta">{meta_bi}</div>
                </div>
                <div class="next-when">{bi_value3(when_fr, when_ar, when_en)}<br><span class="next-date">{nxt.strftime('%d/%m')}</span></div>
            </div>"""
        if not next_html:
            next_html = '<p class="cal-empty">' + bi_value3("Aucune date renseignée pour le moment.", "لا توجد تواريخ مسجلة حالياً.", "No dates recorded yet.") + '</p>'

        # Grille par mois
        months_html = ""
        for mo in range(1, 13):
            month_events = sorted([e for e in events if e["month"] == mo], key=lambda e: (e["day"], e["label"]))
            is_current = (mo == today.month)
            if not month_events:
                items = '<p class="cal-empty-mini">—</p>'
            else:
                items = ""
                for e in month_events:
                    emoji, tlabel, color, tlabel_ar, tlabel_en = type_meta[e["type"]]
                    label_bi = bi_value(e.get("label_fr", e["label"]), e.get("label_ar", e["label"]))
                    items += f"""<div class="cal-event">
                        <span class="cal-day" style="background:{color}1f;color:{color}">{e['day']:02d}</span>
                        <span class="cal-emoji">{emoji}</span>
                        <a href="/membre/{e['member_id']}" class="cal-name">{label_bi}</a>
                        <span class="cal-year">{e['year']}</span>
                    </div>"""
            now_badge = (' <span class="cal-now">' + bi_value3('ce mois-ci', 'هذا الشهر', 'this month') + '</span>') if is_current else ''
            months_html += f"""<div class="cal-month{' current' if is_current else ''}">
                <div class="cal-month-head">{bi_value3(mois_noms[mo], mois_ar[mo], mois_en[mo])}{now_badge}</div>
                <div class="cal-month-body">{items}</div>
            </div>"""

        n_naiss = sum(1 for e in events if e["type"] == "naissance")
        n_mar = sum(1 for e in events if e["type"] == "mariage")
        n_dec = sum(1 for e in events if e["type"] == "deces")

        return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Calendrier familial — MNG e-Familia</title>
<style>
:root{{
/* Liste deroulante langue - compacte */
select#lang-select{{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:115px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; vertical-align:middle !important;
}}
select#lang-select option{{ background:#ffffff; color:#1e3a5f; }}

  --bg:linear-gradient(135deg,#eef2ff 0%,#dbeafe 45%,#f0f9ff 100%);
  --card:rgba(255,255,255,.96);--text:#1e293b;--strong:#0f172a;--muted:#64748b;
  --border:rgba(255,255,255,.6);--line:#e2e8f0;
}}
html[data-theme="dark"]{{
  --bg:linear-gradient(135deg,#0b1120 0%,#0f172a 50%,#020617 100%);
  --card:rgba(30,41,59,.92);--text:#e2e8f0;--strong:#f8fafc;--muted:#94a3b8;
  --border:rgba(148,163,184,.12);--line:#334155;
}}
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:'Segoe UI',system-ui,Arial,sans-serif;background:var(--bg);
  background-attachment:fixed;color:var(--text);min-height:100vh;padding:24px;transition:background .3s;}}
.cal-head{{max-width:1200px;margin:0 auto 18px;display:flex;align-items:center;gap:14px;flex-wrap:wrap;}}
.cal-head h1{{font-size:1.5rem;color:var(--strong);font-weight:800;}}
.cal-head .sub{{color:var(--muted);font-size:13px;}}
.cal-actions{{margin-left:auto;display:flex;gap:8px;}}
.cal-btn{{display:inline-flex;align-items:center;gap:6px;background:#2563eb;color:white;
  padding:9px 16px;border-radius:9px;font-size:13px;font-weight:600;text-decoration:none;border:0;cursor:pointer;}}
.cal-btn:hover{{transform:translateY(-1px);box-shadow:0 4px 14px rgba(37,99,235,.35);}}
.cal-btn.ghost{{background:rgba(124,58,237,.15);color:#7c3aed;}}
.cal-legend{{max-width:1200px;margin:0 auto 16px;display:flex;gap:14px;flex-wrap:wrap;font-size:13px;color:var(--muted);}}
.cal-legend b{{color:var(--text);}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:middle;}}
.next-panel{{max-width:1200px;margin:0 auto 18px;background:var(--card);border:1px solid var(--border);
  border-radius:16px;padding:20px;box-shadow:0 4px 14px rgba(0,0,0,.06);backdrop-filter:blur(8px);}}
.next-panel h2{{font-size:1.05rem;color:var(--strong);margin-bottom:14px;display:flex;align-items:center;gap:8px;}}
.next-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px;}}
.next-event{{display:flex;align-items:center;gap:12px;background:rgba(99,102,241,.05);
  border-left:4px solid;border-radius:10px;padding:12px;}}
.next-emoji{{font-size:24px;}}
.next-body{{flex:1;min-width:0;}}
.next-label a{{font-weight:700;color:var(--strong);text-decoration:none;font-size:14px;}}
.next-label a:hover{{text-decoration:underline;}}
.next-meta{{font-size:12px;color:var(--muted);margin-top:2px;}}
.next-when{{text-align:right;font-size:12px;font-weight:700;color:#2563eb;white-space:nowrap;}}
.next-date{{font-size:13px;color:var(--strong);}}
.cal-grid{{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}}
.cal-month{{background:var(--card);border:1px solid var(--border);border-radius:14px;
  padding:14px;box-shadow:0 2px 10px rgba(0,0,0,.05);backdrop-filter:blur(8px);}}
.cal-month.current{{border:2px solid #2563eb;box-shadow:0 4px 18px rgba(37,99,235,.2);}}
.cal-month-head{{font-size:1rem;font-weight:800;color:var(--strong);margin-bottom:10px;
  padding-bottom:8px;border-bottom:2px solid var(--line);display:flex;align-items:center;justify-content:space-between;}}
.cal-now{{font-size:10px;font-weight:700;color:#fff;background:#2563eb;padding:2px 8px;border-radius:999px;}}
.cal-event{{display:flex;align-items:center;gap:8px;padding:5px 0;font-size:13px;border-bottom:1px solid var(--line);}}
.cal-event:last-child{{border-bottom:0;}}
.cal-day{{font-weight:800;font-size:11px;border-radius:6px;padding:2px 6px;min-width:26px;text-align:center;}}
.cal-emoji{{font-size:14px;}}
.cal-name{{flex:1;color:var(--text);text-decoration:none;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.cal-name:hover{{color:#2563eb;text-decoration:underline;}}
.cal-year{{font-size:11px;color:var(--muted);}}
.cal-empty,.cal-empty-mini{{color:var(--muted);font-size:13px;}}
.cal-empty-mini{{text-align:center;padding:8px 0;}}
@media(max-width:980px){{.cal-grid{{grid-template-columns:repeat(2,1fr);}}}}
@media(max-width:640px){{.cal-grid{{grid-template-columns:1fr;}}}}
</style>
</head>
<body>
  <div class="cal-head">
    <div>
      <h1 data-i18n="cal_title">📅 Calendrier familial</h1>
      <div class="sub"><span data-i18n="cal_sub">Naissances, mariages et décès</span> · MNG e-Familia V{v} — © 2026</div>
    </div>
    <div class="cal-actions">
      <select id="lang-select" onchange="setLang(this.value)" data-i18n-title="language_title" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
      <button class="cal-btn ghost" onclick="toggleTheme()" id="theme-btn" data-i18n="theme">🌙 Thème</button>
      <a class="cal-btn" href="/" data-i18n="back_to_tree">← Retour à l'arbre</a>
    </div>
  </div>

  <form method="get" action="/calendrier" style="max-width:1200px;margin:0 auto 14px;">
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--card);border:1px solid var(--border);border-radius:12px;padding:12px 18px;box-shadow:0 2px 8px rgba(0,0,0,.06);">
      <span style="font-weight:700;font-size:13px;color:var(--strong);white-space:nowrap;">🏠 <span data-i18n="cal_families">Familles</span> :</span>
      <select name="nom" multiple size="4" style="min-width:200px;max-width:380px;padding:6px 10px;border:1.5px solid var(--line);border-radius:8px;font-size:13px;background:var(--card);color:var(--text);">{nom_options}</select>
      <button type="submit" class="cal-btn" style="padding:7px 16px;" data-i18n="cal_apply">Appliquer</button>
      <a href="/calendrier" class="cal-btn ghost" style="padding:7px 16px;" data-i18n="cal_all">Tous</a>
      {filtre_badge}
    </div>
  </form>
  <div class="cal-legend">
    <span><span class="dot" style="background:#2563eb"></span><span data-i18n="cal_births">🎂 Naissances</span> <b>{n_naiss}</b></span>
    <span><span class="dot" style="background:#7c3aed"></span><span data-i18n="cal_marriages">💍 Mariages</span> <b>{n_mar}</b></span>
    <span><span class="dot" style="background:#6b7280"></span><span data-i18n="cal_deaths">🕊️ Décès</span> <b>{n_dec}</b></span>
  </div>

  <div class="next-panel">
    <h2 data-i18n="cal_next">⏳ Prochains événements</h2>
    <div class="next-grid">{next_html}</div>
  </div>

  <div class="cal-grid">{months_html}</div>

{self._standalone_i18n_script()}
</body>
</html>"""

    def _compute_stats(self):
        """Calcule les statistiques globales de la base."""
        import datetime, re as _re
        members = self.db.members()
        today = datetime.date.today()
        total = len(members)
        hommes = sum(1 for m in members if (m["sexe"] or "") == "Homme")
        femmes = sum(1 for m in members if (m["sexe"] or "") == "Femme")
        decedes = sum(1 for m in members if is_deceased_any(m))
        vivants = total - decedes
        avec_photo = sum(1 for m in members if m["photo_path"] and Path(m["photo_path"]).exists())
        couples = len(self.db.spouse_relations())

        ages = []
        oldest = None
        youngest = None
        for m in members:
            naissance = (m["naissance"] or "").strip()
            if not _re.fullmatch(r'\d{4}-\d{2}-\d{2}', naissance):
                continue
            try:
                dn = datetime.date.fromisoformat(naissance)
            except Exception:
                continue
            ref = today
            if is_deceased(m):
                dval = (m["deces"] or "").strip()
                if _re.fullmatch(r'\d{4}-\d{2}-\d{2}', dval):
                    try:
                        ref = datetime.date.fromisoformat(dval)
                    except Exception:
                        ref = today
            age = (ref - dn).days // 365
            if age < 0 or age > 130:
                continue
            ages.append(age)
            # Records : vivants uniquement
            if not is_deceased_any(m):
                if oldest is None or age > oldest[1]:
                    oldest = (m, age)
                if youngest is None or age < youngest[1]:
                    youngest = (m, age)
        age_moyen = round(sum(ages) / len(ages)) if ages else 0

        statuts = {}
        for m in members:
            cs = civil_status(m, self.db.get_spouses(m["id"]))
            statuts[cs] = statuts.get(cs, 0) + 1

        noms = {}
        for m in members:
            n = (m["nom"] or "").strip()
            if n:
                noms[n] = noms.get(n, 0) + 1
        top_noms = sorted(noms.items(), key=lambda kv: (-kv[1], kv[0]))[:6]

        generations = self._count_generations(members)

        # Répartition par nationalité (regroupée par clé canonique : « Tunisienne »
        # et « Tunisien » comptent ensemble ; une personne multi-nationalités est
        # comptée dans chacune de ses nationalités).
        nat_counts = {}        # clé canonique (ou brut) -> compteur
        nat_display = {}       # clé canonique (ou brut) -> libellé d'origine pour le repli
        for m in members:
            brut = (m["nationalites"] if "nationalites" in m.keys() else "") or ""
            for raw in brut.split(","):
                val = raw.strip()
                if not val:
                    continue
                key = _nationality_key(val)
                group = key if key is not None else ("~" + val.casefold())
                nat_counts[group] = nat_counts.get(group, 0) + 1
                if group not in nat_display:
                    nat_display[group] = (key, val)
        nationalites = sorted(
            ((grp, c) for grp, c in nat_counts.items()),
            key=lambda kv: (-kv[1], nat_display[kv[0]][1].casefold())
        )

        return {
            "total": total, "hommes": hommes, "femmes": femmes,
            "decedes": decedes, "vivants": vivants, "avec_photo": avec_photo,
            "couples": couples, "age_moyen": age_moyen,
            "oldest": oldest, "youngest": youngest,
            "statuts": statuts, "top_noms": top_noms,
            "generations": generations,
            "nationalites": nationalites, "nat_display": nat_display,
        }

    def _count_generations(self, members):
        """Profondeur maximale de l'arbre (nb de générations)."""
        by_id = {m["id"]: m for m in members}
        depth_cache = {}

        def depth(mid, seen):
            if mid in depth_cache:
                return depth_cache[mid]
            if mid in seen:
                return 1
            m = by_id.get(mid)
            if not m:
                return 0
            parents = [p for p in (m["pere_id"], m["mere_id"]) if p in by_id]
            if not parents:
                d = 1
            else:
                d = 1 + max(depth(p, seen | {mid}) for p in parents)
            depth_cache[mid] = d
            return d

        return max((depth(m["id"], set()) for m in members), default=0)

    def render_import_page(self, message=""):
        """Page d'import : formulaire de sélection d'un fichier .mngf. Bilingue FR/AR."""
        msg_html = ""
        if message:
            msg_html = f'<div class="imp-msg">{escape(message)}</div>'
        return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Importer des contributions — MNG e-Familia</title>
<style>
  body {{ font-family:'Segoe UI',system-ui,sans-serif; background:#eef2f7; color:#1e3a5f;
    margin:0; padding:30px; }}
  body[dir="rtl"] {{ text-align:right; }}
  .box {{ max-width:640px; margin:0 auto; background:#fff; border-radius:16px;
    padding:32px; box-shadow:0 6px 24px rgba(30,58,95,.1); }}
  h1 {{ font-size:22px; margin:0 0 8px; }}
  p {{ color:#5a7184; font-size:14px; line-height:1.6; }}
  .drop {{ border:2px dashed #b9c6d6; border-radius:12px; padding:28px; text-align:center;
    margin:20px 0; background:#f8fafc; }}
  input[type=file] {{ font-size:14px; }}
  button {{ padding:12px 22px; border:0; border-radius:10px; font-size:15px; font-weight:600;
    background:#2d5a8a; color:#fff; cursor:pointer; }}
  button:hover {{ background:#1e3a5f; }}
  a.back {{ color:#5a7184; font-size:14px; text-decoration:none; }}
  .imp-msg {{ background:#fde8e8; color:#b32424; padding:12px; border-radius:8px; margin-bottom:16px; }}
  .info {{ background:#eaf3ff; color:#1e3a5f; padding:14px; border-radius:10px; font-size:13px; }}
</style></head>
<body><div class="box">
  <p style="margin:0 0 16px;"><a class="back" href="/"><span data-fr="← Retour à l'arbre" data-ar="← العودة إلى الشجرة" data-en="← Back to tree" data-es="← Volver al árbol" data-tr="← Ağaca dön">← Retour à l'arbre</span></a></p>
  <h1><span data-fr="📥 Importer des contributions" data-ar="📥 استيراد المساهمات" data-en="📥 Import contributions" data-es="📥 Importar contribuciones" data-tr="📥 Katkıları içe aktar">📥 Importer des contributions</span></h1>
  <p><span data-fr="Importez un fichier .mngf envoyé par un proche. L'application comparera avec votre arbre et vous laissera décider quoi faire pour chaque personne déjà présente."
           data-ar="استورد ملف ‎.mngf‎ أرسله أحد الأقارب. سيقارنه التطبيق بشجرتك ويتركك تقرّر ما يجب فعله لكل شخص موجود مسبقًا."
           data-en="Import a .mngf file sent by a relative. The app will compare it with your tree and let you decide what to do for each person already present."
           data-es="Importe un archivo .mngf enviado por un familiar. La aplicación lo comparará con su árbol y le permitirá decidir qué hacer con cada persona ya presente."
           data-tr="Bir akrabanızın gönderdiği .mngf dosyasını içe aktarın. Uygulama bunu ağacınızla karşılaştıracak ve halihazırda mevcut olan her kişi için ne yapılacağına karar vermenizi sağlayacaktır.">Importez un fichier .mngf envoyé par un proche.</span></p>
  {msg_html}
  <form method="post" action="/import/mngf/analyser" enctype="multipart/form-data">
    <div class="drop">
      <p style="margin:0 0 12px;"><span data-fr="Choisissez le fichier de contributions (.mngf)" data-ar="اختر ملف المساهمات ‎(.mngf)‎" data-en="Choose the contributions file (.mngf)" data-es="Elija el archivo de contribuciones (.mngf)" data-tr="Katkı dosyasını seçin (.mngf)">Choisissez le fichier de contributions (.mngf)</span></p>
      <input type="file" name="fichier" accept=".mngf,application/octet-stream" required>
    </div>
    <button type="submit"><span data-fr="Analyser le fichier" data-ar="تحليل الملف" data-en="Analyze the file" data-es="Analizar el archivo" data-tr="Dosyayı analiz et">Analyser le fichier</span></button>
  </form>
  <div class="info"><span data-fr="ℹ️ Rien ne sera modifié tant que vous n'avez pas validé vos choix à l'étape suivante."
                          data-ar="ℹ️ لن يتم تعديل أي شيء حتى تؤكّد اختياراتك في الخطوة التالية."
                          data-en="ℹ️ Nothing will be changed until you confirm your choices in the next step."
                          data-es="ℹ️ No se modificará nada hasta que confirme sus elecciones en el siguiente paso."
                          data-tr="ℹ️ Bir sonraki adımda seçimlerinizi onaylamadan hiçbir şey değiştirilmeyecektir.">ℹ️ Rien ne sera modifié...</span></div>
</div>
<script>
  (function(){{
    var lang='fr'; try{{ lang=localStorage.getItem('mng_lang')||'fr'; }}catch(e){{}}
    var ar=(lang==='ar');
    document.documentElement.setAttribute('lang',lang);
    document.body.setAttribute('dir', ar?'rtl':'ltr');
    document.querySelectorAll('[data-fr]').forEach(function(el){{
      var attr = ar?'data-ar':(lang==='en'?'data-en':(lang==='es'?'data-es':(lang==='tr'?'data-tr':'data-fr')));
      var v=el.getAttribute(attr) || el.getAttribute('data-fr'); if(v) el.textContent=v;
    }});
    document.title = ar ? 'استيراد المساهمات — MNG e-Familia' : (lang==='en' ? 'Import contributions — MNG e-Familia' : 'Importer des contributions — MNG e-Familia');
  }})();
</script>
</body></html>"""

    def render_import_review(self, report: dict, token: str):
        """Page de décision : liste nouveaux + doublons, choix par doublon."""
        nb_new = len(report["nouveaux"])
        doublons = report["doublons"]

        new_list = ""
        if nb_new:
            items = "".join(f"<li>{escape(n['label'])}</li>" for n in report["nouveaux"][:50])
            extra = (f'<li><span data-fr="… et {nb_new-50} autres" data-ar="… و{nb_new-50} آخرون" data-en="… and {nb_new-50} more" data-es="… y {nb_new-50} más" data-tr="… ve {nb_new-50} diğer">… et {nb_new-50} autres</span></li>'
                     if nb_new > 50 else "")
            new_list = f"<ul>{items}{extra}</ul>"
        else:
            new_list = '<p style="color:#8595a8;"><span data-fr="Aucun nouveau membre." data-ar="لا يوجد عضو جديد." data-en="No new member." data-es="Ningún miembro nuevo." data-tr="Yeni üye yok.">Aucun nouveau membre.</span></p>'

        dup_rows = ""
        for d in doublons:
            idx = d["index"]
            lbl = escape(d["label"])
            dup_rows += f"""
            <tr>
              <td><b>{lbl}</b></td>
              <td>
                <label><input type="radio" name="dec_{idx}" value="ignorer" checked> <span data-fr="Ignorer (garder le mien)" data-ar="تجاهل (الاحتفاظ بنسختي)" data-en="Ignore (keep mine)" data-es="Ignorar (conservar el mío)" data-tr="Yoksay (benimkini koru)">Ignorer (garder le mien)</span></label><br>
                <label><input type="radio" name="dec_{idx}" value="remplacer"> <span data-fr="Remplacer par l'entrant" data-ar="استبدال بالوارد" data-en="Replace with incoming" data-es="Reemplazar por el entrante" data-tr="Gelenle değiştir">Remplacer par l'entrant</span></label><br>
                <label><input type="radio" name="dec_{idx}" value="ajouter"> <span data-fr="Garder les deux" data-ar="الاحتفاظ بالاثنين" data-en="Keep both" data-es="Conservar ambos" data-tr="İkisini de tut">Garder les deux</span></label>
              </td>
            </tr>"""
        dup_section = ""
        if doublons:
            dup_section = f"""
            <h2>⚠️ <span data-fr="{len(doublons)} personne(s) déjà présente(s)" data-ar="{len(doublons)} شخص موجود مسبقًا" data-en="{len(doublons)} person(s) already present" data-es="{len(doublons)} persona(s) ya presente(s)" data-tr="{len(doublons)} kişi zaten mevcut">{len(doublons)} personne(s) déjà présente(s)</span></h2>
            <p><span data-fr="Choisissez quoi faire pour chacune :" data-ar="اختر ما يجب فعله لكل واحد:" data-en="Choose what to do for each:" data-es="Elija qué hacer para cada una:" data-tr="Her biri için ne yapılacağını seçin:">Choisissez quoi faire pour chacune :</span></p>
            <table>{dup_rows}</table>"""
        else:
            dup_section = '<p style="color:#1a7a47;"><span data-fr="✅ Aucun doublon détecté." data-ar="✅ لم يتم اكتشاف أي تكرار." data-en="✅ No duplicates detected." data-es="✅ No se detectó ningún duplicado." data-tr="✅ Hiçbir kopya tespit edilmedi.">✅ Aucun doublon détecté.</span></p>'

        return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vérifier l'import — MNG e-Familia</title>
<style>
  body {{ font-family:'Segoe UI',system-ui,sans-serif; background:#eef2f7; color:#1e3a5f;
    margin:0; padding:30px; }}
  body[dir="rtl"] {{ text-align:right; }}
  .box {{ max-width:760px; margin:0 auto; background:#fff; border-radius:16px;
    padding:32px; box-shadow:0 6px 24px rgba(30,58,95,.1); }}
  h1 {{ font-size:22px; margin:0 0 6px; }}
  h2 {{ font-size:17px; margin:24px 0 8px; }}
  p {{ color:#5a7184; font-size:14px; }}
  ul {{ columns:2; font-size:14px; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  td {{ padding:10px; border-bottom:1px solid #eef2f7; vertical-align:top; }}
  td label {{ font-size:13px; color:#37475a; }}
  .summary {{ background:#eaf3ff; padding:14px; border-radius:10px; margin-bottom:18px; }}
  button {{ padding:13px 26px; border:0; border-radius:10px; font-size:15px; font-weight:600;
    background:#1a9e5c; color:#fff; cursor:pointer; margin-top:18px; }}
  button:hover {{ background:#15824b; }}
  a.back {{ color:#5a7184; font-size:14px; text-decoration:none; }}
</style></head>
<body><div class="box">
  <h1><span data-fr="Vérifier avant d'importer" data-ar="التحقّق قبل الاستيراد" data-en="Review before importing" data-es="Verificar antes de importar" data-tr="İçe aktarmadan önce kontrol et">Vérifier avant d'importer</span></h1>
  <div class="summary">
    <span data-fr="Le fichier contient {report['total']} personne(s) : {nb_new} nouvelle(s), {len(doublons)} déjà présente(s)."
          data-ar="يحتوي الملف على {report['total']} شخص: {nb_new} جديد، {len(doublons)} موجود مسبقًا."
          data-en="The file contains {report['total']} person(s): {nb_new} new, {len(doublons)} already present."
          data-es="El archivo contiene {report['total']} persona(s): {nb_new} nueva(s), {len(doublons)} ya presente(s)."
          data-tr="Dosya {report['total']} kişi içeriyor: {nb_new} yeni, {len(doublons)} zaten mevcut.">Le fichier contient {report['total']} personne(s) : {nb_new} nouvelle(s), {len(doublons)} déjà présente(s).</span>
  </div>

  <form method="post" action="/import/mngf/appliquer">
    <input type="hidden" name="token" value="{escape(token)}">

    <h2>➕ <span data-fr="{nb_new} nouveau(x) membre(s) — seront ajoutés" data-ar="{nb_new} عضو جديد — ستتم إضافتهم" data-en="{nb_new} new member(s) — will be added" data-es="{nb_new} nuevo(s) miembro(s) — se añadirán" data-tr="{nb_new} yeni üye — eklenecek">{nb_new} nouveau(x) membre(s) — seront ajoutés</span></h2>
    {new_list}

    {dup_section}

    <button type="submit"><span data-fr="✅ Appliquer l'import" data-ar="✅ تطبيق الاستيراد" data-en="✅ Apply import" data-es="✅ Aplicar la importación" data-tr="✅ İçe aktarmayı uygula">✅ Appliquer l'import</span></button>
    &nbsp;&nbsp;<a class="back" href="/"><span data-fr="Annuler" data-ar="إلغاء" data-en="Cancel" data-es="Cancelar" data-tr="İptal">Annuler</span></a>
  </form>
</div>
<script>
  (function(){{
    var lang='fr'; try{{ lang=localStorage.getItem('mng_lang')||'fr'; }}catch(e){{}}
    var ar=(lang==='ar');
    document.documentElement.setAttribute('lang',lang);
    document.body.setAttribute('dir', ar?'rtl':'ltr');
    document.querySelectorAll('[data-fr]').forEach(function(el){{
      var attr = ar?'data-ar':(lang==='en'?'data-en':(lang==='es'?'data-es':(lang==='tr'?'data-tr':'data-fr')));
      var v=el.getAttribute(attr) || el.getAttribute('data-fr'); if(v) el.textContent=v;
    }});
    document.title = ar ? 'التحقّق من الاستيراد — MNG e-Familia' : (lang==='en' ? 'Review import — MNG e-Familia' : "Vérifier l'import — MNG e-Familia");
  }})();
</script>
</body></html>"""

    def render_dashboard(self):
        """Page autonome : tableau de bord statistique."""
        s = self._compute_stats()
        v = APP_VERSION

        def stat_card(icon, value, label, accent, key=""):
            attr = f' data-i18n="{key}"' if key else ""
            return f"""<div class="dash-stat">
                <div class="dash-stat-icon" style="background:{accent}1f;color:{accent};">{icon}</div>
                <div class="dash-stat-body">
                    <div class="dash-stat-value">{value}</div>
                    <div class="dash-stat-label"{attr}>{label}</div>
                </div>
            </div>"""

        cards = "".join([
            stat_card("👪", s["total"], "Membres au total", "#2563eb", "db_total"),
            stat_card("💙", s["hommes"], "Hommes", "#3b82f6", "db_men"),
            stat_card("💗", s["femmes"], "Femmes", "#ec4899", "db_women"),
            stat_card("🌿", s["vivants"], "Vivants", "#059669", "db_alive"),
            stat_card("🕊️", s["decedes"], "Décédés", "#6b7280", "db_deceased"),
            stat_card("💍", s["couples"], "Couples", "#7c3aed", "db_couples"),
            stat_card("📅", f'{s["age_moyen"]} ans', "Âge moyen", "#0d9488", "db_avg_age"),
            stat_card("🧬", s["generations"], "Générations", "#f59e0b", "db_generations"),
        ])

        # Répartition H/F en barre
        tot_hf = max(s["hommes"] + s["femmes"], 1)
        pct_h = round(s["hommes"] / tot_hf * 100)
        pct_f = 100 - pct_h

        # Vivants/décédés
        tot_vd = max(s["vivants"] + s["decedes"], 1)
        pct_v = round(s["vivants"] / tot_vd * 100)

        # États civils (barres)
        max_st = max(s["statuts"].values(), default=1)
        statut_rows = "".join(
            f"""<div class="bar-row">
                <span class="bar-label">{civil_bilingual(k)}</span>
                <div class="bar-track"><div class="bar-fill" style="width:{round(c/max_st*100)}%"></div></div>
                <span class="bar-val">{c}</span>
            </div>"""
            for k, c in sorted(s["statuts"].items(), key=lambda kv: -kv[1])
        ) or '<p class="dash-empty">Aucune donnée.</p>'

        # Top noms de famille
        max_n = max((c for _, c in s["top_noms"]), default=1)
        noms_rows = "".join(
            f"""<div class="bar-row">
                <span class="bar-label">{bi_value(n, transliterate_to_arabic(n) or n)}</span>
                <div class="bar-track"><div class="bar-fill nom" style="width:{round(c/max_n*100)}%"></div></div>
                <span class="bar-val">{c}</span>
            </div>"""
            for n, c in s["top_noms"]
        ) or '<p class="dash-empty">Aucun nom de famille renseigné.</p>'

        # Répartition par nationalité (barres) — libellés traduits via .bi-name.
        nat_list = s.get("nationalites", [])
        nat_disp = s.get("nat_display", {})
        max_nat = max((c for _, c in nat_list), default=1)
        nat_rows = "".join(
            f"""<div class="bar-row">
                <span class="bar-label">{nationality_bilingual(nat_disp[grp][1])}</span>
                <div class="bar-track"><div class="bar-fill nat" style="width:{round(c/max_nat*100)}%"></div></div>
                <span class="bar-val">{c}</span>
            </div>"""
            for grp, c in nat_list[:10]
        ) or '<p class="dash-empty" data-i18n="db_no_nat">Aucune nationalité renseignée.</p>'

        def doyen_card(entry, title, emoji, key):
            if not entry:
                return f'<div class="record-card"><span class="record-emoji">{emoji}</span><div><div class="record-title" data-i18n="{key}">{title}</div><div class="record-empty">—</div></div></div>'
            m, age = entry
            return f"""<div class="record-card">
                <img class="record-photo" src="{member_image_src(m)}" alt="">
                <div>
                    <div class="record-title" data-i18n="{key}">{title}</div>
                    <div class="record-name">{FamilyTreeGraph.full_name_bilingual(m)}</div>
                    <div class="record-age">{bi_value(f"{age} ans", f"{age} سنة")}</div>
                </div>
            </div>"""

        return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tableau de bord — MNG e-Familia</title>
<style>
:root{{
/* Liste deroulante langue - compacte */
select#lang-select{{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:115px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; vertical-align:middle !important;
}}
select#lang-select option{{ background:#ffffff; color:#1e3a5f; }}

  --bg:linear-gradient(135deg,#eef2ff 0%,#dbeafe 45%,#f0f9ff 100%);
  --card:rgba(255,255,255,.95);--text:#1e293b;--strong:#0f172a;--muted:#64748b;
  --track:#e2e8f0;--border:rgba(255,255,255,.6);
}}
html[data-theme="dark"]{{
  --bg:linear-gradient(135deg,#0b1120 0%,#0f172a 50%,#020617 100%);
  --card:rgba(30,41,59,.92);--text:#e2e8f0;--strong:#f8fafc;--muted:#94a3b8;
  --track:#334155;--border:rgba(148,163,184,.12);
}}
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:'Segoe UI',system-ui,Arial,sans-serif;background:var(--bg);
  background-attachment:fixed;color:var(--text);min-height:100vh;padding:24px;transition:background .3s;}}
.dash-head{{max-width:1200px;margin:0 auto 20px;display:flex;align-items:center;gap:14px;flex-wrap:wrap;}}
.dash-head h1{{font-size:1.5rem;color:var(--strong);font-weight:800;letter-spacing:-.01em;}}
.dash-head .sub{{color:var(--muted);font-size:13px;}}
.dash-actions{{margin-left:auto;display:flex;gap:8px;}}
.dash-btn{{display:inline-flex;align-items:center;gap:6px;background:#2563eb;color:white;
  padding:9px 16px;border-radius:9px;font-size:13px;font-weight:600;text-decoration:none;border:0;cursor:pointer;
  transition:transform .1s,box-shadow .15s;}}
.dash-btn:hover{{transform:translateY(-1px);box-shadow:0 4px 14px rgba(37,99,235,.35);}}
.dash-btn.ghost{{background:rgba(124,58,237,.15);color:#7c3aed;}}
.dash-grid{{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:repeat(4,1fr);gap:14px;}}
.dash-stat{{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:18px;
  display:flex;align-items:center;gap:14px;box-shadow:0 4px 14px rgba(0,0,0,.06);backdrop-filter:blur(8px);}}
.dash-stat-icon{{width:46px;height:46px;border-radius:13px;display:flex;align-items:center;
  justify-content:center;font-size:22px;flex-shrink:0;}}
.dash-stat-value{{font-size:1.6rem;font-weight:800;color:var(--strong);line-height:1;}}
.dash-stat-label{{font-size:12px;color:var(--muted);margin-top:3px;}}
.dash-panels{{max-width:1200px;margin:16px auto 0;display:grid;grid-template-columns:1fr 1fr;gap:14px;}}
.panel{{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:20px;
  box-shadow:0 4px 14px rgba(0,0,0,.06);backdrop-filter:blur(8px);}}
.panel h2{{font-size:1rem;color:var(--strong);margin-bottom:14px;display:flex;align-items:center;gap:8px;}}
.split-bar{{display:flex;height:30px;border-radius:9px;overflow:hidden;margin-bottom:8px;}}
.split-h{{background:linear-gradient(90deg,#3b82f6,#2563eb);}}
.split-f{{background:linear-gradient(90deg,#ec4899,#db2777);}}
.split-v{{background:linear-gradient(90deg,#10b981,#059669);}}
.split-d{{background:linear-gradient(90deg,#9ca3af,#6b7280);}}
.split-seg{{display:flex;align-items:center;justify-content:center;color:white;font-size:12px;font-weight:700;min-width:0;}}
.split-legend{{display:flex;gap:16px;font-size:12px;color:var(--muted);flex-wrap:wrap;}}
.split-legend b{{color:var(--text);}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:middle;}}
.bar-row{{display:flex;align-items:center;gap:10px;margin-bottom:9px;}}
.bar-label{{width:110px;font-size:12px;color:var(--text);text-align:right;flex-shrink:0;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.bar-track{{flex:1;background:var(--track);border-radius:999px;height:14px;overflow:hidden;}}
.bar-fill{{height:100%;background:linear-gradient(90deg,#60a5fa,#2563eb);border-radius:999px;
  transition:width .6s cubic-bezier(.2,.8,.2,1);}}
.bar-fill.nom{{background:linear-gradient(90deg,#a78bfa,#7c3aed);}}
.bar-fill.nat{{background:linear-gradient(90deg,#34d399,#0d9488);}}
.bar-val{{width:32px;font-size:12px;font-weight:700;color:var(--strong);text-align:left;flex-shrink:0;}}
.dash-empty{{color:var(--muted);font-size:13px;}}
.records{{display:flex;gap:14px;flex-wrap:wrap;}}
.record-card{{flex:1;min-width:180px;display:flex;align-items:center;gap:12px;
  background:rgba(99,102,241,.06);border-radius:12px;padding:12px;}}
.record-photo{{width:52px;height:52px;border-radius:50%;object-fit:cover;border:2px solid #c7d2fe;flex-shrink:0;}}
.record-emoji{{font-size:32px;}}
.record-title{{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:700;}}
.record-name{{font-size:14px;font-weight:700;color:var(--strong);}}
.record-age{{font-size:12px;color:#7c3aed;font-weight:600;}}
.record-empty{{color:var(--muted);}}
@media(max-width:900px){{.dash-grid{{grid-template-columns:repeat(2,1fr);}}.dash-panels{{grid-template-columns:1fr;}}}}
</style>
</head>
<body>
  <div class="dash-head">
    <div>
      <h1 data-i18n="db_title">📊 Tableau de bord</h1>
      <div class="sub"><span data-i18n="db_sub">Vue d'ensemble de votre arbre familial</span> — MNG e-Familia V{v} — © 2026</div>
    </div>
    <div class="dash-actions">
      <select id="lang-select" onchange="setLang(this.value)" data-i18n-title="language_title" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
      <button class="dash-btn ghost" onclick="toggleTheme()" id="theme-btn" data-i18n="theme">🌙 Thème</button>
      <a class="dash-btn" href="/" data-i18n="back_to_tree">← Retour à l'arbre</a>
    </div>
  </div>

  <div class="dash-grid">{cards}</div>

  <div class="dash-panels">
    <div class="panel">
      <h2 data-i18n="db_hf">⚖️ Répartition hommes / femmes</h2>
      <div class="split-bar">
        <div class="split-seg split-h" style="width:{pct_h}%">{f'{pct_h}%' if pct_h>=10 else ''}</div>
        <div class="split-seg split-f" style="width:{pct_f}%">{f'{pct_f}%' if pct_f>=10 else ''}</div>
      </div>
      <div class="split-legend">
        <span><span class="dot" style="background:#2563eb"></span><span data-i18n="db_men">Hommes</span> <b>{s["hommes"]}</b></span>
        <span><span class="dot" style="background:#db2777"></span><span data-i18n="db_women">Femmes</span> <b>{s["femmes"]}</b></span>
      </div>
      <h2 style="margin-top:22px;" data-i18n="db_alive_dead">🌿 Vivants / décédés</h2>
      <div class="split-bar">
        <div class="split-seg split-v" style="width:{pct_v}%">{f'{pct_v}%' if pct_v>=10 else ''}</div>
        <div class="split-seg split-d" style="width:{100-pct_v}%">{f'{100-pct_v}%' if (100-pct_v)>=10 else ''}</div>
      </div>
      <div class="split-legend">
        <span><span class="dot" style="background:#059669"></span><span data-i18n="db_alive">Vivants</span> <b>{s["vivants"]}</b></span>
        <span><span class="dot" style="background:#6b7280"></span><span data-i18n="db_deceased">Décédés</span> <b>{s["decedes"]}</b></span>
      </div>
    </div>

    <div class="panel">
      <h2 data-i18n="db_civil">🏷️ État civil</h2>
      {statut_rows}
    </div>

    <div class="panel">
      <h2 data-i18n="db_names">👨‍👩‍👧 Principaux noms de famille</h2>
      {noms_rows}
    </div>

    <div class="panel">
      <h2 data-i18n="db_nationalities">🌍 Répartition par nationalité</h2>
      {nat_rows}
    </div>

    <div class="panel">
      <h2 data-i18n="db_records">🏆 Records</h2>
      <div class="records">
        {doyen_card(s["oldest"], "Doyen·ne", "👴", "db_oldest")}
        {doyen_card(s["youngest"], "Plus jeune", "👶", "db_youngest")}
      </div>
    </div>
  </div>

{self._standalone_i18n_script()}
</body>
</html>"""

    def _spouse_chips_with_dates(self, member_id, spouses, person_chip):
        """Affiche chaque conjoint avec sa date de mariage si renseignée."""
        if not spouses:
            return '<span class="chip chip-empty">Aucun</span>'
        out = []
        for sp in spouses:
            mdate = self.db.get_marriage_date(member_id, sp["id"])
            chip = person_chip(sp)
            if mdate:
                out.append(
                    f'<span class="spouse-with-date">{chip}'
                    f'<span class="marriage-badge">💍 {escape(mdate)}</span></span>'
                )
            else:
                out.append(chip)
        return "".join(out)

    def _standalone_i18n_script(self):
        """Script JS commun (thème + langue/RTL) pour les pages autonomes
        (fiche détaillée, tableau de bord, calendrier)."""
        return """
<script>
var I18N = {
  tr: {
    nav_back_tree:"← Ağaç",
    nav_dashboard:"📊 Panel",
    nav_calendar:"📅 Takvim",
    back_to_tree:"← Ağaca dön",
    theme:"🌙 Tema",
    export_pdf:"🖨 PDF'e aktar",
    modify:"✏ Düzenle",
    d_information:"📋 Bilgiler",
    d_relations:"🌳 Aile ilişkileri",
    d_first_name:"Ad",
    d_last_name:"Soyad",
    d_sex:"Cinsiyet",
    d_birth:"Doğum tarihi",
    d_death:"Ölüm tarihi",
    d_profession:"Meslek",
    d_gsm:"Telefon",
    d_civil:"Medeni durum",
    d_parents:"Ebeveynler",
    d_spouses:"Eşler",
    d_children:"Çocuklar",
    d_siblings:"Kardeşler",
    d_notes:"📝 Notlar",
    d_none:"Yok",
    db_title:"📊 Panel",
    db_sub:"Soy ağacınıza genel bakış",
    db_total:"Toplam üye",
    db_men:"Erkekler",
    db_women:"Kadınlar",
    db_alive:"Yaşayan",
    db_deceased:"Vefat edenler",
    db_couples:"Çiftler",
    db_avg_age:"Ortalama yaş",
    db_generations:"Nesiller",
    db_hf:"⚖️ Erkek / kadın dağılımı",
    db_alive_dead:"🌿 Yaşayan / vefat eden",
    db_civil:"🏷️ Medeni durum",
    db_names:"👨‍👩‍👧 Başlıca soyadları",
    db_records:"🏆 Rekorlar",
    db_oldest:"En yaşlı",
    db_youngest:"En genç",
    db_nationalities:"🌍 Uyruğa göre dağılım",
    db_no_nat:"Uyruk belirtilmemiş.",
    cal_title:"📅 Aile takvimi",
    cal_sub:"Doğumlar, evlilikler ve ölümler",
    cal_births:"🎂 Doğumlar",
    cal_marriages:"💍 Evlilikler",
    cal_deaths:"🕊️ Ölümler",
    cal_next:"⏳ Yaklaşan etkinlikler",
    cal_families:"Aileler",
    cal_apply:"Uygula",
    cal_all:"Tümü",
    pyr_title:"📊 Yaş piramidi",
    pyr_sub:"Doğum tarihi kayıtlı yaşayan üyeler",
    pyr_total:"Toplam",
    pyr_men:"Erkekler",
    pyr_women:"Kadınlar",
    pyr_men_arrow:"◀ Erkekler",
    pyr_women_arrow:"Kadınlar ▶"
  },
  es: {
    nav_back_tree:"← Árbol",
    nav_dashboard:"📊 Panel",
    nav_calendar:"📅 Calendario",
    back_to_tree:"← Volver al árbol",
    theme:"🌙 Tema",
    export_pdf:"🖨 Exportar PDF",
    modify:"✏ Editar",
    d_information:"📋 Información",
    d_relations:"🌳 Relaciones familiares",
    d_first_name:"Nombre",
    d_last_name:"Apellido",
    d_sex:"Sexo",
    d_birth:"Fecha de nacimiento",
    d_death:"Fecha de defunción",
    d_profession:"Profesión",
    d_gsm:"Teléfono",
    d_civil:"Estado civil",
    d_parents:"Padres",
    d_spouses:"Cónyuges",
    d_children:"Hijos",
    d_siblings:"Hermanos",
    d_notes:"📝 Notas",
    d_none:"Ninguno",
    db_title:"📊 Panel",
    db_sub:"Resumen de tu árbol genealógico",
    db_total:"Total de miembros",
    db_men:"Hombres",
    db_women:"Mujeres",
    db_alive:"Vivos",
    db_deceased:"Fallecidos",
    db_couples:"Parejas",
    db_avg_age:"Edad media",
    db_generations:"Generaciones",
    db_hf:"⚖️ Reparto hombres / mujeres",
    db_alive_dead:"🌿 Vivos / fallecidos",
    db_civil:"🏷️ Estado civil",
    db_names:"👨‍👩‍👧 Apellidos principales",
    db_records:"🏆 Récords",
    db_oldest:"El mayor",
    db_youngest:"El menor",
    db_nationalities:"🌍 Reparto por nacionalidad",
    db_no_nat:"Ninguna nacionalidad indicada.",
    cal_title:"📅 Calendario familiar",
    cal_sub:"Nacimientos, bodas y defunciones",
    cal_births:"🎂 Nacimientos",
    cal_marriages:"💍 Bodas",
    cal_deaths:"🕊️ Defunciones",
    cal_next:"⏳ Próximos eventos",
    cal_families:"Familias",
    cal_apply:"Aplicar",
    cal_all:"Todos",
    pyr_title:"📊 Pirámide de edades",
    pyr_sub:"Miembros vivos con fecha de nacimiento registrada",
    pyr_total:"Total",
    pyr_men:"Hombres",
    pyr_women:"Mujeres",
    pyr_men_arrow:"◀ Hombres",
    pyr_women_arrow:"Mujeres ▶"
  },
  en: {
    nav_back_tree:"← Tree",
    nav_dashboard:"📊 Dashboard",
    nav_calendar:"📅 Calendar",
    back_to_tree:"← Back to tree",
    theme:"🌙 Theme",
    export_pdf:"🖨 Export PDF",
    modify:"✏ Edit",
    d_information:"📋 Information",
    d_relations:"🌳 Family relations",
    d_first_name:"First name",
    d_last_name:"Last name",
    d_sex:"Sex",
    d_birth:"Date of birth",
    d_death:"Date of death",
    d_profession:"Profession",
    d_gsm:"Phone",
    d_civil:"Marital status",
    d_parents:"Parents",
    d_spouses:"Spouses",
    d_children:"Children",
    d_siblings:"Siblings",
    d_notes:"📝 Notes",
    d_none:"None",
    db_title:"📊 Dashboard",
    db_sub:"Overview of your family tree",
    db_total:"Total members",
    db_men:"Men",
    db_women:"Women",
    db_alive:"Alive",
    db_deceased:"Deceased",
    db_couples:"Couples",
    db_avg_age:"Average age",
    db_generations:"Generations",
    db_hf:"⚖️ Men / women split",
    db_alive_dead:"🌿 Alive / deceased",
    db_civil:"🏷️ Marital status",
    db_names:"👨‍👩‍👧 Main family names",
    db_records:"🏆 Records",
    db_oldest:"Eldest",
    db_youngest:"Youngest",
    db_nationalities:"🌍 Breakdown by nationality",
    db_no_nat:"No nationality recorded.",
    cal_title:"📅 Family calendar",
    cal_sub:"Births, marriages and deaths",
    cal_births:"🎂 Births", cal_families:"Families", cal_apply:"Apply", cal_all:"All",
    cal_marriages:"💍 Marriages",
    cal_deaths:"🕊️ Deaths",
    cal_next:"⏳ Upcoming events",
    pyr_title:"📊 Age pyramid",
    pyr_sub:"Living members with a recorded birth date",
    pyr_total:"Total",
    pyr_men:"Men",
    pyr_women:"Women",
    pyr_men_arrow:"◀ Men",
    pyr_women_arrow:"Women ▶"
  },
  fr: {
    nav_back_tree:"← Arbre", nav_dashboard:"📊 Tableau de bord", nav_calendar:"📅 Calendrier",
    back_to_tree:"← Retour à l'arbre", theme:"🌙 Thème", export_pdf:"🖨 Exporter PDF",
    modify:"✏ Modifier",
    d_information:"📋 Informations", d_relations:"🌳 Relations familiales",
    d_first_name:"Prénom", d_last_name:"Nom", d_sex:"Sexe", d_birth:"Date de naissance",
    d_death:"Date de décès", d_profession:"Profession", d_gsm:"GSM", d_civil:"État civil",
    d_parents:"Parents", d_spouses:"Conjoint·e·s", d_children:"Enfants", d_siblings:"Frères et sœurs",
    d_notes:"📝 Notes", d_none:"Aucun",
    db_title:"📊 Tableau de bord", db_sub:"Vue d'ensemble de votre arbre familial",
    db_total:"Membres au total", db_men:"Hommes", db_women:"Femmes", db_alive:"Vivants",
    db_deceased:"Décédés", db_couples:"Couples", db_avg_age:"Âge moyen", db_generations:"Générations",
    db_hf:"⚖️ Répartition hommes / femmes", db_alive_dead:"🌿 Vivants / décédés",
    db_civil:"🏷️ État civil", db_names:"👨‍👩‍👧 Principaux noms de famille", db_records:"🏆 Records",
    db_oldest:"Doyen·ne", db_youngest:"Plus jeune",
    db_nationalities:"🌍 Répartition par nationalité", db_no_nat:"Aucune nationalité renseignée.",
    cal_title:"📅 Calendrier familial", cal_sub:"Naissances, mariages et décès",
    cal_births:"🎂 Naissances", cal_marriages:"💍 Mariages", cal_deaths:"🕊️ Décès", cal_families:"Familles", cal_apply:"Appliquer", cal_all:"Tous",
    cal_next:"⏳ Prochains événements",
    pyr_title:"📊 Pyramide des âges", pyr_sub:"Membres vivants avec date de naissance renseignée",
    pyr_total:"Total", pyr_men:"Hommes", pyr_women:"Femmes",
    pyr_men_arrow:"◀ Hommes", pyr_women_arrow:"Femmes ▶",
  },
  ar: {
    nav_back_tree:"← الشجرة", nav_dashboard:"📊 لوحة القيادة", nav_calendar:"📅 التقويم",
    back_to_tree:"← العودة إلى الشجرة", theme:"🌙 السمة", export_pdf:"🖨 تصدير PDF",
    modify:"✏ تعديل",
    d_information:"📋 المعلومات", d_relations:"🌳 العلاقات العائلية",
    d_first_name:"الاسم", d_last_name:"اللقب", d_sex:"الجنس", d_birth:"تاريخ الميلاد",
    d_death:"تاريخ الوفاة", d_profession:"المهنة", d_gsm:"الهاتف", d_civil:"الحالة المدنية",
    d_parents:"الوالدان", d_spouses:"الأزواج", d_children:"الأبناء", d_siblings:"الإخوة والأخوات",
    d_notes:"📝 ملاحظات", d_none:"لا أحد",
    db_title:"📊 لوحة القيادة", db_sub:"نظرة عامة على شجرة عائلتك",
    db_total:"إجمالي الأعضاء", db_men:"الرجال", db_women:"النساء", db_alive:"الأحياء",
    db_deceased:"المتوفون", db_couples:"الأزواج", db_avg_age:"متوسط العمر", db_generations:"الأجيال",
    db_hf:"⚖️ توزيع الرجال / النساء", db_alive_dead:"🌿 الأحياء / المتوفون",
    db_civil:"🏷️ الحالة المدنية", db_names:"👨‍👩‍👧 أهم الألقاب العائلية", db_records:"🏆 الأرقام القياسية",
    db_oldest:"الأكبر سناً", db_youngest:"الأصغر سناً",
    db_nationalities:"🌍 التوزيع حسب الجنسية", db_no_nat:"لا توجد جنسية مسجّلة.",
    cal_title:"📅 التقويم العائلي", cal_sub:"الولادات والزيجات والوفيات",
    cal_births:"🎂 الولادات", cal_marriages:"💍 الزيجات", cal_deaths:"🕊️ الوفيات", cal_families:"العائلات", cal_apply:"تطبيق", cal_all:"الكل",
    cal_next:"⏳ الأحداث القادمة",
    pyr_title:"📊 الهرم السكاني", pyr_sub:"الأعضاء الأحياء مع تاريخ ميلاد مسجّل",
    pyr_total:"المجموع", pyr_men:"الرجال", pyr_women:"النساء",
    pyr_men_arrow:"الرجال ▶", pyr_women_arrow:"◀ النساء",
  }
};
function applyTheme(t){document.documentElement.setAttribute('data-theme',t);
  var b=document.getElementById('theme-btn'); if(b){var lang=document.documentElement.getAttribute('lang')||'fr';
    var lbl=(I18N[lang]&&I18N[lang].theme)||'🌙 Thème';
    b.textContent=(t==='dark'?lbl.replace('🌙','☀️'):lbl);}}
function toggleTheme(){var c=document.documentElement.getAttribute('data-theme')||'light';
  var n=c==='dark'?'light':'dark'; try{localStorage.setItem('mng_theme',n);}catch(e){} applyTheme(n);}
function applyLang(lang){
  var dict=I18N[lang]||I18N.fr;
  document.documentElement.setAttribute('lang',lang);
  document.documentElement.setAttribute('dir', lang==='ar'?'rtl':'ltr');
  document.querySelectorAll('[data-i18n]').forEach(function(el){
    var k=el.getAttribute('data-i18n'); if(dict[k]) el.textContent=dict[k];});
  document.querySelectorAll('.bi-name').forEach(function(el){
    var attr = lang==='ar'?'data-ar':(lang==='en'?'data-en':(lang==='es'?'data-es':(lang==='tr'?'data-tr':'data-fr')));
    var v=el.getAttribute(attr) || el.getAttribute('data-fr'); if(v) el.textContent=v;});
  document.querySelectorAll('[data-fr]:not(.bi-name)').forEach(function(el){
    var attr = lang==='ar'?'data-ar':(lang==='en'?'data-en':(lang==='es'?'data-es':(lang==='tr'?'data-tr':'data-fr')));
    var v=el.getAttribute(attr) || el.getAttribute('data-fr');
    if(v) el.textContent=v;});
  var lb=document.getElementById('lang-btn'); if(lb){var L=['fr','ar','en','es','tr'],LB={fr:'FR',ar:'ع',en:'EN',es:'ES',tr:'TR'};var ix=L.indexOf(lang);lb.textContent=LB[L[(ix+1)%L.length]];}
  var ls=document.getElementById('lang-select'); if(ls) ls.value=lang;
}
function toggleLang(){var c=document.documentElement.getAttribute('lang')||'fr';
  var L=['fr','ar','en','es','tr'];var ix=L.indexOf(c);var n=L[(ix+1)%L.length]; try{localStorage.setItem('mng_lang',n);}catch(e){} applyLang(n);
  var th=document.documentElement.getAttribute('data-theme')||'light'; applyTheme(th);}
function setLang(lang){if(!lang)return; try{localStorage.setItem('mng_lang',lang);}catch(e){} applyLang(lang);
  var th=document.documentElement.getAttribute('data-theme')||'light'; applyTheme(th);}
(function(){var t='light',l='fr';
  try{t=localStorage.getItem('mng_theme')||'light';}catch(e){}
  try{l=localStorage.getItem('mng_lang')||'fr';}catch(e){}
  applyLang(l); applyTheme(t);})();
</script>"""

    def render_member_detail(self, member):
        """Page autonome : fiche détaillée d'un membre."""
        if not member:
            return "<h1>Membre introuvable</h1><a href='/'>← Retour</a>"
        mid = member["id"]
        spouses = self.db.get_spouses(mid)
        cs = civil_status(member, spouses)
        pere = self.db.get_member(member["pere_id"]) if member["pere_id"] else None
        mere = self.db.get_member(member["mere_id"]) if member["mere_id"] else None
        all_members = self.db.members()
        enfants = [m for m in all_members if mid in (m["pere_id"], m["mere_id"])]
        enfants.sort(key=birth_sort_key)
        freres = []
        if member["pere_id"] or member["mere_id"]:
            for m in all_members:
                if m["id"] == mid:
                    continue
                if (member["pere_id"] and m["pere_id"] == member["pere_id"]) or \
                   (member["mere_id"] and m["mere_id"] == member["mere_id"]):
                    freres.append(m)
            freres.sort(key=birth_sort_key)

        def person_chip(m, link=True):
            if not m:
                return '<span class="chip chip-empty">—</span>'
            sexe_cls = "male" if m["sexe"] == "Homme" else "female" if m["sexe"] == "Femme" else ""
            inner = f'<img class="chip-photo" src="{member_image_src(m)}" alt=""><span>{FamilyTreeGraph.full_name_bilingual(m)}</span>'
            if link:
                return f'<a class="chip {sexe_cls}" href="/membre/{m["id"]}">{inner}</a>'
            return f'<span class="chip {sexe_cls}">{inner}</span>'

        def chip_list(items):
            if not items:
                return '<span class="chip chip-empty">Aucun</span>'
            return "".join(person_chip(m) for m in items)

        def info_row(label, value, i18n_key=""):
            attr = f' data-i18n="{i18n_key}"' if i18n_key else ""
            return f'<div class="info-row"><span class="info-k"{attr}>{label}</span><span class="info-v">{value or "—"}</span></div>'

        naissance = escape(member["naissance"] or "")
        deces = escape(member["deces"] or "")
        gsm = escape(member["gsm"] or "")
        prof = escape(member["profession"] or "")
        notes = escape(member["notes"] or "")
        sexe = escape(member["sexe"] or "")
        dead = is_deceased_any(member)
        sexe_cls = "male" if member["sexe"] == "Homme" else "female" if member["sexe"] == "Femme" else ""

        return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(FamilyTreeGraph.full_name(member))} — Fiche</title>
<style>
:root{{
/* Liste deroulante langue - compacte */
select#lang-select{{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:115px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; vertical-align:middle !important;
}}
select#lang-select option{{ background:#ffffff; color:#1e3a5f; }}

  --bg:linear-gradient(135deg,#eef2ff 0%,#dbeafe 45%,#f0f9ff 100%);
  --card:rgba(255,255,255,.96);--text:#1e293b;--strong:#0f172a;--muted:#64748b;
  --border:rgba(255,255,255,.6);--line:#e2e8f0;
}}
html[data-theme="dark"]{{
  --bg:linear-gradient(135deg,#0b1120 0%,#0f172a 50%,#020617 100%);
  --card:rgba(30,41,59,.92);--text:#e2e8f0;--strong:#f8fafc;--muted:#94a3b8;
  --border:rgba(148,163,184,.12);--line:#334155;
}}
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:'Segoe UI',system-ui,Arial,sans-serif;background:var(--bg);
  background-attachment:fixed;color:var(--text);min-height:100vh;padding:24px;transition:background .3s;}}
.wrap{{max-width:920px;margin:0 auto;}}
.topbar{{display:flex;gap:8px;margin-bottom:16px;flex-wrap:wrap;align-items:center;}}
.btn{{display:inline-flex;align-items:center;gap:6px;background:#2563eb;color:white;
  padding:9px 16px;border-radius:9px;font-size:13px;font-weight:600;text-decoration:none;border:0;cursor:pointer;
  transition:transform .1s,box-shadow .15s;}}
.btn:hover{{transform:translateY(-1px);box-shadow:0 4px 14px rgba(37,99,235,.35);}}
.btn.ghost{{background:rgba(124,58,237,.15);color:#7c3aed;}}
.btn.edit{{background:#059669;}}
.topbar .sp{{margin-left:auto;}}
.hero{{background:var(--card);border:1px solid var(--border);border-radius:20px;padding:26px;
  display:flex;gap:24px;align-items:center;box-shadow:0 8px 26px rgba(0,0,0,.08);backdrop-filter:blur(8px);
  flex-wrap:wrap;}}
.hero-photo{{width:120px;height:120px;border-radius:50%;object-fit:cover;flex-shrink:0;
  border:4px solid #fff;box-shadow:0 0 0 4px #c7d2fe;}}
.male .hero-photo{{box-shadow:0 0 0 4px #93c5fd;}}
.female .hero-photo{{box-shadow:0 0 0 4px #f9a8d4;}}
.hero-name{{font-size:1.9rem;font-weight:800;color:var(--strong);letter-spacing:-.02em;}}
.hero-badges{{margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;}}
.badge{{font-size:12px;font-weight:700;padding:5px 13px;border-radius:999px;}}
.badge-status{{background:#dbeafe;color:#1e40af;}}
.badge-sexe-h{{background:#dbeafe;color:#1e3a8a;}}
.badge-sexe-f{{background:#fce7f3;color:#831843;}}
.badge-dead{{background:#e5e7eb;color:#374151;}}
.badge-id{{background:rgba(124,58,237,.12);color:#6d28d9;}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px;}}
.card{{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:20px;
  box-shadow:0 4px 14px rgba(0,0,0,.06);backdrop-filter:blur(8px);}}
.card h2{{font-size:1rem;color:var(--strong);margin-bottom:14px;display:flex;align-items:center;gap:8px;
  padding-bottom:8px;border-bottom:2px solid var(--line);}}
.info-row{{display:flex;justify-content:space-between;gap:12px;padding:7px 0;border-bottom:1px solid var(--line);font-size:14px;}}
.info-row:last-child{{border-bottom:0;}}
.info-k{{color:var(--muted);font-weight:600;}}
.info-v{{color:var(--strong);font-weight:600;text-align:right;}}
.relations h2{{margin-top:0;}}
.rel-block{{margin-bottom:16px;}}
.rel-block:last-child{{margin-bottom:0;}}
.rel-label{{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);
  font-weight:700;margin-bottom:7px;}}
.chips{{display:flex;gap:8px;flex-wrap:wrap;}}
.chip{{display:inline-flex;align-items:center;gap:7px;background:rgba(99,102,241,.08);
  border-radius:999px;padding:4px 12px 4px 4px;font-size:13px;font-weight:600;color:var(--text);
  text-decoration:none;transition:transform .1s,background .15s;}}
.chip:hover{{transform:translateY(-1px);background:rgba(99,102,241,.16);}}
.chip.male{{background:rgba(59,130,246,.12);}}
.chip.female{{background:rgba(236,72,153,.12);}}
.chip-photo{{width:28px;height:28px;border-radius:50%;object-fit:cover;}}
.chip-empty{{color:var(--muted);background:transparent;padding:4px 0;}}
.notes-box{{font-size:14px;line-height:1.6;color:var(--text);white-space:pre-wrap;}}
.full{{grid-column:1/-1;}}
@media(max-width:760px){{.grid2{{grid-template-columns:1fr;}}.hero{{flex-direction:column;text-align:center;}}}}
@page{{size:A4;margin:12mm;}}
@media print{{
  *{{-webkit-print-color-adjust:exact !important;print-color-adjust:exact !important;}}
  body{{background:white !important;padding:0 !important;}}
  .topbar{{display:none !important;}}
  .hero,.card{{box-shadow:none !important;border:1px solid #ddd !important;break-inside:avoid;}}
  .chip{{border:1px solid #ddd;}}
}}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <a class="btn" href="/" data-i18n="nav_back_tree">← Arbre</a>
    <a class="btn ghost" href="/dashboard" data-i18n="nav_dashboard">📊 Tableau de bord</a>
    <span class="sp"></span>
    <button class="btn" onclick="window.print()" style="background:#0d9488;" data-i18n="export_pdf">🖨 Exporter PDF</button>
    <a class="btn edit" href="/edit-form/{mid}" data-i18n="modify">✏ Modifier</a>
    <select id="lang-select" onchange="setLang(this.value)" data-i18n-title="language_title" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
    <button class="btn ghost" onclick="toggleTheme()" id="theme-btn">🌙</button>
  </div>

  <div class="hero {sexe_cls}">
    <img class="hero-photo" src="{member_image_src(member)}" alt="photo">
    <div>
      <div class="hero-name">{FamilyTreeGraph.full_name_bilingual(member)}</div>
      <div class="hero-badges">
        <span class="badge badge-status">{civil_bilingual(cs, sexe)}</span>
        {f'<span class="badge badge-sexe-h">♂ {sexe_bilingual("Homme")}</span>' if sexe=='Homme' else f'<span class="badge badge-sexe-f">♀ {sexe_bilingual("Femme")}</span>' if sexe=='Femme' else ''}
        {f'<span class="badge badge-dead">🕊️ {bi_value("Décédé·e", "متوفى")}</span>' if dead else ''}
        <span class="badge badge-id">ID {mid}</span>
      </div>
    </div>
  </div>

  <div class="grid2">
    <div class="card">
      <h2 data-i18n="d_information">📋 Informations</h2>
      {info_row("Prénom", bi_value(member["prenom"], member["prenom_ar"] if "prenom_ar" in member.keys() else ""), "d_first_name")}
      {info_row("Nom", bi_value(member["nom"], member["nom_ar"] if "nom_ar" in member.keys() else ""), "d_last_name")}
      {info_row("Sexe", sexe_bilingual(sexe), "d_sex")}
      {info_row("Date de naissance", naissance, "d_birth")}
      {info_row("Date de décès", deces, "d_death")}
      {info_row("Profession", bi_value(member["profession"], member["profession_ar"] if "profession_ar" in member.keys() else ""), "d_profession")}
      {info_row("GSM", gsm, "d_gsm")}
      {info_row("État civil", civil_bilingual(cs, sexe), "d_civil")}
      {(lambda nats: info_row("Nationalité(s)", ", ".join(nationality_bilingual(n) for n in nats), "d_nationalities") if nats else "")([ n.strip() for n in (member["nationalites"] or "").split(",") if n.strip()] if "nationalites" in member.keys() and member["nationalites"] else [])}
    </div>

    <div class="card relations">
      <h2 data-i18n="d_relations">🌳 Relations familiales</h2>
      <div class="rel-block">
        <div class="rel-label" data-i18n="d_parents">Parents</div>
        <div class="chips">{person_chip(pere)}{person_chip(mere)}</div>
      </div>
      <div class="rel-block">
        <div class="rel-label" data-i18n="d_spouses">Conjoint·e·s</div>
        <div class="chips">{self._spouse_chips_with_dates(mid, spouses, person_chip)}</div>
      </div>
      <div class="rel-block">
        <div class="rel-label"><span data-i18n="d_children">Enfants</span> ({len(enfants)})</div>
        <div class="chips">{chip_list(enfants)}</div>
      </div>
      <div class="rel-block">
        <div class="rel-label"><span data-i18n="d_siblings">Frères et sœurs</span> ({len(freres)})</div>
        <div class="chips">{chip_list(freres)}</div>
      </div>
    </div>

    {f'<div class="card full"><h2 data-i18n="d_notes">📝 Notes</h2><div class="notes-box">{notes}</div></div>' if notes else ''}
  </div>
</div>
{self._standalone_i18n_script()}
</body>
</html>"""

    def render_mini_stats(self):
        """Carte compacte de statistiques en haut du panneau gauche."""
        s = self._compute_stats()
        def pill(icon, val, label, color, key):
            return f"""<a class="mini-stat" href="/dashboard" title="{label}">
                <span class="mini-ic" style="color:{color}">{icon}</span>
                <span class="mini-val">{val}</span>
                <span class="mini-lbl" data-i18n="{key}">{label}</span>
            </a>"""
        return f"""
        <section class="card mini-stats-card">
            <h2><span data-i18n="overview">Aperçu</span>
                <a href="/dashboard" class="mini-more" data-i18n="see_all">Tout voir →</a>
            </h2>
            <div class="mini-stats-grid">
                {pill("👪", s["total"], "Membres", "#2563eb", "members")}
                {pill("🌿", s["vivants"], "Vivants", "#059669", "alive")}
                {pill("💍", s["couples"], "Couples", "#7c3aed", "couples")}
                {pill("🧬", s["generations"], "Générations", "#f59e0b", "generations")}
            </div>
        </section>
        """

    def render_page(self, member=None, message="", scroll_to_form=False):
        name_filter = self.render_name_filter()
        selector = self.render_member_selector(member["id"] if member else None)
        form = self.render_form(member)
        tree_display = self.render_tree_display()
        table = self.render_members_table()
        mini_stats = self.render_mini_stats()
        msg = f'<div class="message">{escape(message)}</div>' if message else ""
        # Bouton CTA "Nouveau membre" — visible uniquement sur l'accueil (pas quand le formulaire est ouvert)
        cta_add = "" if member else """
        <div class="cta-add-bar">
          <a class="cta-add-btn" href="/" onclick="goNewMember(event)" data-i18n="new_member">
            ➕ <span data-fr="Nouveau membre" data-ar="عضو جديد" data-en="New member" data-es="Nuevo miembro" data-tr="Yeni üye">Nouveau membre</span>
          </a>
        </div>"""
        v = APP_VERSION
        scroll_script = """<script>
(function(){
  // Masquer tout sauf le formulaire pour la page d'ajout
  var toHide = ['#left-panel .mini-stats-card','#left-panel .filter-card',
                '#left-panel .selector-card','#left-panel .members-table-card',
                '#left-panel .cta-add-bar'];
  toHide.forEach(function(sel){
    var el = document.querySelector(sel);
    if (el) { el.style.display = 'none'; el.style.height = '0'; el.style.overflow = 'hidden'; el.style.margin = '0'; el.style.padding = '0'; }
  });
  // Masquer le handle et le panneau arbre
  var handle = document.getElementById('resize-handle');
  if (handle) handle.style.display = 'none';
  var tree = document.getElementById('tree-display-panel');
  if (tree) tree.style.display = 'none';
  // Main : une seule colonne, scroll naturel de la page
  var main = document.getElementById('main-layout');
  if (main) {
    main.style.display = 'block';
    main.style.padding = '12px 16px';
    main.style.overflowY = 'visible';
  }
  // Panneau gauche : hauteur auto, pas de scroll interne
  var lp = document.getElementById('left-panel');
  if (lp) {
    lp.style.height = 'auto';
    lp.style.maxHeight = 'none';
    lp.style.overflow = 'visible';
    lp.style.position = 'static';
    lp.style.maxWidth = '100%';
    lp.style.width = '100%';
  }
  // Body et html : scroll libre pour le formulaire plein écran
  document.body.style.overflow = 'auto';
  document.body.style.height = 'auto';
  document.body.style.display = 'block';
  document.documentElement.style.overflow = 'auto';
  document.documentElement.style.height = 'auto';
  // Neutraliser le CSS fixe du header sticky
  var header = document.querySelector('header');
  if (header) header.style.position = 'relative';
  // Formulaire pleine largeur
  var form = document.getElementById('member-form');
  if (form) {
    form.style.width = '100%';
    form.style.maxWidth = '100%';
    form.style.boxSizing = 'border-box';
  }
  var form = document.getElementById('member-form');
  if (form) {
    form.style.transition = 'box-shadow .3s';
    form.style.boxShadow = '0 0 0 3px #6366f1';
    setTimeout(function(){ form.style.boxShadow = ''; }, 1200);
  }
  var panel = document.getElementById('left-panel');
  if (panel) panel.scrollTop = 0;
  var inp = form && form.querySelector('input[name="prenom"]');
  if (inp) setTimeout(function(){ try{ inp.focus({preventScroll:true}); }catch(e){ inp.focus(); } }, 100);
})();
</script>""" if scroll_to_form else ""

        css = """
:root {
  --blue-900:#1e3a8a;--blue-800:#1e40af;--blue-700:#1d4ed8;
  --blue-600:#2563eb;--blue-100:#dbeafe;--blue-50:#eff6ff;
  --teal-700:#0f766e;--teal-600:#0d9488;
  --purple-700:#6d28d9;--purple-600:#7c3aed;
  --red-600:#dc2626;--green-600:#059669;--amber-500:#f59e0b;
  --slate-900:#0f172a;--slate-800:#1e293b;--slate-700:#334155;
  --slate-500:#64748b;--slate-400:#94a3b8;--slate-300:#cbd5e1;
  --slate-200:#e2e8f0;--slate-100:#f1f5f9;--slate-50:#f8fafc;
  --male-bg:#dbeafe;--male-border:#93c5fd;--male-text:#1e3a8a;
  --female-bg:#fce7f3;--female-border:#f9a8d4;--female-text:#831843;
  --radius-sm:8px;--radius-md:12px;--radius-lg:16px;
  --shadow-sm:0 1px 3px rgba(0,0,0,.08),0 1px 2px rgba(0,0,0,.05);
  --shadow-md:0 4px 12px rgba(0,0,0,.08),0 2px 4px rgba(0,0,0,.05);
  --shadow-lg:0 10px 30px rgba(0,0,0,.1),0 4px 8px rgba(0,0,0,.06);

  /* ── Tokens thématisables (clair par défaut) ── */
  --app-bg:linear-gradient(135deg,#eef2ff 0%,#dbeafe 45%,#f0f9ff 100%);
  --card-bg:rgba(255,255,255,.97);
  --card-border:rgba(255,255,255,.6);
  --text-main:var(--slate-800);
  --text-strong:var(--slate-900);
  --text-muted:var(--slate-500);
  --node-bg:#ffffff;
  --node-border:var(--slate-300);
  --node-name:var(--slate-900);
  --input-bg:#ffffff;
  --input-border:var(--slate-300);
  --tree-bg:#fafbfc;
  --line-color:var(--slate-300);
  --header-bg:rgba(15,23,42,.92);
}
/* ── Thème sombre ── */
html[data-theme="dark"]{
  --app-bg:linear-gradient(135deg,#0b1120 0%,#0f172a 50%,#020617 100%);
  --card-bg:rgba(30,41,59,.92);
  --card-border:rgba(148,163,184,.12);
  --text-main:#e2e8f0;
  --text-strong:#f8fafc;
  --text-muted:#94a3b8;
  --node-bg:#1e293b;
  --node-border:#334155;
  --node-name:#f1f5f9;
  --input-bg:#0f172a;
  --input-border:#334155;
  --tree-bg:#111827;
  --line-color:#334155;
  --header-bg:rgba(2,6,23,.94);
  --male-bg:#1a3560;--male-border:#3b82f6;
  --female-bg:#3b0f4e;--female-border:#ec4899;
  --blue-50:#1e293b;--blue-100:#1e3a5f;
  --slate-100:#1e293b;--slate-50:#0f172a;
}
html{height:100%;overflow:hidden;}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0;}
body{font-family:'Segoe UI',system-ui,-apple-system,Arial,sans-serif;
  background:var(--app-bg);
  background-attachment:fixed;color:var(--text-main);
  height:100%;display:flex;flex-direction:column;overflow:hidden;
  transition:background .3s,color .3s;}
a{color:var(--blue-600);text-decoration:none;}
a:hover{text-decoration:underline;}

/* Header */
header{background:var(--header-bg);backdrop-filter:blur(14px);color:white;
  position:sticky;top:0;padding:0 20px;z-index:1000;
  border-bottom:1px solid rgba(255,255,255,.08);
  box-shadow:0 4px 24px rgba(0,0,0,.25);
  display:flex;align-items:center;gap:16px;flex-wrap:nowrap;
  height:58px;flex-shrink:0;}
.brand{display:flex;align-items:center;gap:11px;flex-shrink:0;}
.brand-mark{width:36px;height:36px;border-radius:11px;flex-shrink:0;
  background:linear-gradient(135deg,#60a5fa,#a78bfa);
  display:flex;align-items:center;justify-content:center;font-size:19px;
  box-shadow:0 4px 14px rgba(99,102,241,.45);}
.brand-text{display:flex;flex-direction:column;line-height:1.1;}
header h1{font-size:1.12rem;font-weight:800;letter-spacing:-.01em;
  background:linear-gradient(90deg,#93c5fd,#c4b5fd);
  -webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;white-space:nowrap;}
.header-version{font-size:10.5px;color:var(--slate-400);font-weight:600;letter-spacing:.04em;}
.top-toolbar{margin-left:auto;display:flex;gap:6px;flex-wrap:nowrap;align-items:center;overflow:visible;scrollbar-width:none;-ms-overflow-style:none;flex-shrink:1;min-width:0;position:relative;z-index:201;}
.top-toolbar::-webkit-scrollbar{display:none;}
.tb-group{display:flex;gap:4px;align-items:center;
  background:rgba(255,255,255,.06);padding:4px;border-radius:10px;
  border:1px solid rgba(255,255,255,.08);}
.top-toolbar button,.top-toolbar .tb-link{display:inline-flex;align-items:center;gap:5px;
  background:rgba(255,255,255,.1);color:white;
  border:1px solid rgba(255,255,255,.16);border-radius:7px;
  padding:6px 12px;font-size:12px;font-weight:600;cursor:pointer;text-decoration:none;
  transition:background .15s,transform .1s,box-shadow .15s;white-space:nowrap;}
.top-toolbar button:hover,.top-toolbar .tb-link:hover{background:rgba(255,255,255,.22);transform:translateY(-1px);text-decoration:none;}
.btn-fullscreen{background:linear-gradient(135deg,#7c3aed,#2563eb) !important;
  border-color:transparent !important;font-weight:700 !important;
  box-shadow:0 3px 12px rgba(124,58,237,.4) !important;}
.btn-print{background:rgba(15,118,110,.7) !important;border-color:rgba(13,148,136,.4) !important;}
.btn-del-exemple{background:rgba(185,28,28,.55) !important;border-color:rgba(220,38,38,.3) !important;}
.btn-del-exemple:hover{background:rgba(220,38,38,.8) !important;}
/* ── Menu Plus ── */
.tb-more-wrap{position:relative;flex-shrink:0;}
.btn-more{font-size:18px;font-weight:900;letter-spacing:1px;padding:4px 10px !important;}
.tb-more-menu{display:none;position:absolute;top:calc(100% + 6px);right:0;
  background:var(--header-bg,rgba(15,23,42,.97));border:1px solid rgba(255,255,255,.15);
  border-radius:10px;box-shadow:0 8px 32px rgba(0,0,0,.4);padding:8px;min-width:180px;
  z-index:9999;backdrop-filter:blur(14px);}
.tb-more-menu.open{display:block;}
.tb-more-menu .tb-link{width:100%;justify-content:flex-start;margin-bottom:3px;}
.btn-zoom{background:rgba(37,99,235,.55) !important;border-color:rgba(37,99,235,.3) !important;min-width:34px;justify-content:center;}
.btn-pyramide{background:rgba(109,40,217,.6) !important;border-color:rgba(124,58,237,.4) !important;}
.btn-dashboard{background:linear-gradient(135deg,#0d9488,#2563eb) !important;border-color:transparent !important;font-weight:700 !important;}
.btn-calendar{background:linear-gradient(135deg,#f59e0b,#d97706) !important;border-color:transparent !important;font-weight:700 !important;}
.btn-lang{font-size:15px !important;font-weight:800 !important;min-width:38px;justify-content:center;
  background:rgba(13,148,136,.22) !important;border-color:rgba(13,148,136,.4) !important;}
/* Liste déroulante de langue : compacte, lisible, ne s'étire jamais */
select#lang-select{
  font-size:13px !important; font-weight:600 !important;
  width:auto !important; max-width:150px !important; min-width:120px !important;
  flex:0 0 auto !important; display:inline-block !important;
  padding:7px 12px !important; border-radius:8px !important; cursor:pointer !important;
  -webkit-appearance:menulist !important; appearance:menulist !important;
  background:#ffffff !important; color:#1e3a5f !important;
  border:1px solid rgba(13,148,136,.45) !important; box-shadow:none !important;
  line-height:1.2 !important; height:auto !important; text-align:left !important;
}
select#lang-select option{ background:#ffffff; color:#1e3a5f; }
[data-theme="dark"] select#lang-select{ background:#1e293b !important; color:#e2e8f0 !important; border-color:rgba(13,148,136,.5) !important; }
[data-theme="dark"] select#lang-select option{ background:#1e293b; color:#e2e8f0; }
html[dir="rtl"] select#lang-select{ text-align:right !important; }

/* ── Support RTL (arabe) ── */
[dir="rtl"] body{font-family:'Segoe UI','Tahoma','Arial',sans-serif;}
[dir="rtl"] .top-toolbar{margin-left:0;margin-right:auto;}
[dir="rtl"] .data-panel{padding-right:0;padding-left:4px;}
[dir="rtl"] .tree-display-panel{padding-left:0;padding-right:14px;}
[dir="rtl"] .card h2{flex-direction:row-reverse;}
[dir="rtl"] .card h2::before{margin-left:0;}
[dir="rtl"] label{text-align:right;}
[dir="rtl"] .result-count{margin-left:0;margin-right:auto;}
[dir="rtl"] #table-search{margin-left:0 !important;margin-right:auto !important;}
[dir="rtl"] .info-row{flex-direction:row-reverse;}
[dir="rtl"] .next-when{text-align:left;}
[dir="rtl"] .brand{flex-direction:row-reverse;}
[dir="rtl"] .brand-text{text-align:right;}
.btn-theme{font-size:15px !important;min-width:38px;justify-content:center;
  background:rgba(245,158,11,.18) !important;border-color:rgba(245,158,11,.35) !important;}
.btn-help{font-size:15px !important;font-weight:800 !important;min-width:38px;justify-content:center;
  background:rgba(99,102,241,.22) !important;border-color:rgba(99,102,241,.4) !important;}
.btn-prophet{font-size:18px !important;min-width:38px;justify-content:center;
  background:rgba(5,150,105,.22) !important;border-color:rgba(5,150,105,.45) !important;
  color:var(--text) !important;transition:transform .15s,box-shadow .15s;}
.btn-prophet:hover{transform:scale(1.12);box-shadow:0 0 0 3px rgba(5,150,105,.3);}
.tree-zoom-sep{width:1px;background:rgba(255,255,255,.18);height:22px;margin:0 2px;}

/* ── Modale Aide ── */
#help-overlay{position:fixed;inset:0;z-index:99999;display:none;align-items:center;justify-content:center;
  background:rgba(0,0,0,.55);backdrop-filter:blur(4px);}
#help-overlay.open{display:flex;}
#help-modal{background:var(--card-bg,#fff);color:var(--text,#1e293b);border-radius:16px;
  box-shadow:0 20px 60px rgba(0,0,0,.35);width:min(680px,95vw);max-height:85vh;
  display:flex;flex-direction:column;overflow:hidden;}
#help-modal-header{display:flex;align-items:center;gap:10px;padding:16px 20px;
  background:linear-gradient(135deg,#2563eb,#7c3aed);color:#fff;flex-shrink:0;}
#help-modal-header h2{margin:0;font-size:1.1rem;font-weight:800;flex:1;text-align:center;}
#help-modal-header .help-close-btn{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.3);
  color:#fff;border-radius:8px;padding:5px 14px;font-size:13px;font-weight:700;cursor:pointer;
  white-space:nowrap;margin-left:auto;}
#help-modal-header .help-close-btn:hover{background:rgba(255,255,255,.32);}
#help-modal-body{overflow-y:auto;padding:20px 24px;display:flex;flex-direction:column;gap:6px;}
.help-section{margin-bottom:4px;}
.help-section-title{font-size:11px;text-transform:uppercase;letter-spacing:.08em;font-weight:800;
  color:var(--blue-600,#2563eb);margin:14px 0 6px;display:flex;align-items:center;gap:6px;}
.help-section-title::before{content:'';flex:1;height:1px;background:var(--blue-600,#2563eb);opacity:.25;}
details.help-item{border:1px solid var(--line,#e2e8f0);border-radius:10px;overflow:visible;
  transition:box-shadow .15s;}
details.help-item[open]{box-shadow:0 2px 12px rgba(37,99,235,.1);}
details.help-item summary{display:flex;align-items:center;gap:10px;padding:11px 14px;
  cursor:pointer;font-weight:600;font-size:13.5px;list-style:none;user-select:none;
  background:var(--slate-50,#f8fafc);transition:background .15s;}
details.help-item summary::-webkit-details-marker{display:none;}
details.help-item summary::after{content:'▸';margin-left:auto;font-size:11px;
  color:var(--blue-600,#2563eb);transition:transform .2s;}
details.help-item[open] summary::after{transform:rotate(90deg);}
details.help-item summary:hover{background:var(--slate-100,#f1f5f9);}
.help-answer{padding:10px 14px 13px 38px;font-size:13px;line-height:1.65;
  color:var(--text,#334155);border-top:1px solid var(--line,#e2e8f0);
  background:var(--card-bg,#fff);}
.help-answer kbd{display:inline-block;background:var(--slate-100,#f1f5f9);
  border:1px solid var(--line,#e2e8f0);border-radius:5px;padding:1px 6px;
  font-size:11px;font-family:monospace;}
[dir="rtl"] .help-answer{padding:10px 38px 13px 14px;}
[dir="rtl"] details.help-item summary::after{margin-left:0;margin-right:auto;}
html[data-theme="dark"] #help-modal{background:#1e293b;color:#e2e8f0;}
html[data-theme="dark"] details.help-item{border-color:#334155;}
html[data-theme="dark"] details.help-item summary{background:#0f172a;}
html[data-theme="dark"] details.help-item summary:hover{background:#1e293b;}
html[data-theme="dark"] .help-answer{background:#1e293b;border-color:#334155;color:#cbd5e1;}
html[data-theme="dark"] .help-answer kbd{background:#334155;border-color:#475569;color:#e2e8f0;}

/* Layout */
main{padding:14px;display:grid;grid-template-columns:var(--left-panel-w,390px) 6px 1fr;gap:0;
  max-width:1800px;margin:0 auto;align-items:start;
  flex:1;overflow:hidden;min-height:0;}
.data-panel{display:flex;flex-direction:column;height:100%;overflow-y:auto;padding-right:4px;min-width:220px;max-width:700px;}
.tree-display-panel{min-width:0;display:flex;flex-direction:column;padding-left:14px;height:100%;overflow-y:auto;}

/* ── Resize handle ── */
#resize-handle {
  width: 6px;
  cursor: col-resize;
  background: transparent;
  height: 100%;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: background .15s;
}
#resize-handle::after {
  content: '';
  width: 3px;
  height: 48px;
  background: var(--slate-300);
  border-radius: 3px;
  transition: background .15s, height .15s;
}
#resize-handle:hover::after,
#resize-handle.dragging::after {
  background: var(--blue-600);
  height: 72px;
}

/* Cards */
.card{background:var(--card-bg);border-radius:var(--radius-lg);
  padding:14px;margin-bottom:12px;box-shadow:var(--shadow-md);
  border:1px solid var(--card-border);
  backdrop-filter:blur(8px);
  transition:background .3s,border-color .3s;}
.card h2{font-size:.9rem;font-weight:700;color:var(--text-strong);
  margin-bottom:10px;padding-bottom:7px;
  border-bottom:2px solid var(--slate-100);
  display:flex;align-items:center;gap:7px;}
.card h2::before{content:'';display:block;width:4px;height:14px;
  background:var(--blue-600);border-radius:2px;}

/* Mini-stats card */
.mini-stats-card{background:linear-gradient(135deg,rgba(37,99,235,.10),rgba(124,58,237,.10));
  border:1.5px solid rgba(99,102,241,.18);}
.mini-stats-card h2{justify-content:space-between;}
.mini-more{font-size:11px;font-weight:600;color:var(--blue-600);margin-left:auto;}
.mini-stats-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;}
.mini-stat{display:flex;flex-direction:column;align-items:center;gap:1px;
  background:var(--card-bg);border-radius:var(--radius-md);padding:10px 4px;
  text-decoration:none;border:1px solid var(--card-border);
  transition:transform .12s,box-shadow .15s;}
.mini-stat:hover{transform:translateY(-2px);box-shadow:var(--shadow-md);text-decoration:none;}
.mini-ic{font-size:18px;}
.mini-val{font-size:1.15rem;font-weight:800;color:var(--text-strong);line-height:1;}
.mini-lbl{font-size:10px;color:var(--text-muted);font-weight:600;}

/* Forms */
.grid{display:grid;grid-template-columns:1fr 1fr;gap:9px;}

/* Sections groupées du formulaire */
.form-section{border:1.5px solid var(--card-border);border-radius:var(--radius-md);
  padding:12px 14px 14px;margin:0 0 16px;background:rgba(148,163,184,.04);}
.form-section legend{font-size:13px;font-weight:800;color:var(--blue-600);
  padding:2px 10px;background:var(--card-bg);border:1.5px solid var(--card-border);
  border-radius:999px;letter-spacing:.2px;}
.translit-toolbar{display:flex;flex-wrap:wrap;gap:8px;margin:2px 0 6px;}
.form-actions{display:flex;gap:8px;align-items:center;margin-top:6px;}

/* Liste des conjoints — plus grande et lisible */
.spouses-field{grid-column:1 / -1;}
.spouses-select{min-height:200px;font-size:14px;line-height:1.4;padding:6px;}
.spouses-select .spouse-option{padding:7px 10px;border-radius:6px;margin:1px 0;
  border-bottom:1px solid rgba(148,163,184,.18);}
.spouses-select .spouse-option:checked{background:linear-gradient(135deg,#2563eb,#7c3aed);
  color:#fff;font-weight:700;}
.spouses-select option{white-space:normal;}

/* Bouton « Créer un nouveau membre » sous la liste des conjoints */
.quick-spouse-btn{margin-top:8px;align-self:flex-start;padding:7px 14px;font-size:13px;
  font-weight:600;border:1px dashed var(--blue-300,#93c5fd);border-radius:8px;
  background:rgba(37,99,235,.06);color:var(--blue-600,#2563eb);cursor:pointer;
  transition:background .15s,transform .1s;}
.quick-spouse-btn:hover{background:rgba(37,99,235,.14);transform:translateY(-1px);}
/* Modale de création rapide */
.qs-overlay{position:fixed;inset:0;background:rgba(15,23,42,.45);display:flex;
  align-items:center;justify-content:center;z-index:10000;}
.qs-modal{background:var(--card,#fff);border:1px solid var(--card-border,rgba(0,0,0,.08));
  border-radius:14px;padding:22px;max-width:420px;width:92%;
  box-shadow:0 14px 44px rgba(15,23,42,.28);}
.qs-modal h3{margin:0 0 14px;font-size:16px;color:var(--strong,#0f172a);
  display:flex;align-items:center;gap:8px;}
.qs-modal label{display:block;font-size:12px;font-weight:600;color:var(--muted,#64748b);
  margin:10px 0 4px;}
.qs-modal input,.qs-modal select{width:100%;padding:9px 11px;border:1px solid #cbd5e1;
  border-radius:9px;font-size:14px;box-sizing:border-box;background:#fff;color:#1e293b;}
.qs-row{display:flex;gap:10px;}
.qs-row > div{flex:1;}
.qs-err{color:#b91c1c;font-size:12.5px;margin-top:10px;min-height:1em;}
.qs-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:18px;}
.qs-cancel{padding:8px 14px;border:1px solid #cbd5e1;background:#f1f5f9;border-radius:8px;
  cursor:pointer;font-size:13px;}
.qs-ok{padding:8px 16px;border:0;background:#2563eb;color:#fff;border-radius:8px;
  cursor:pointer;font-size:13px;font-weight:600;}
.qs-ok:disabled{opacity:.6;cursor:default;}

/* ── Formulaire « style fiche » ── */
.form-card.detail-like{padding:0;overflow:hidden;}
#member-form{scroll-margin-top:70px;}
.form-card.detail-like > form{padding:0 20px 20px;}
.form-hero{display:flex;gap:18px;align-items:center;flex-wrap:wrap;
  padding:22px 22px;margin:0 0 6px;
  background:linear-gradient(135deg,rgba(37,99,235,.10),rgba(124,58,237,.10));
  border-bottom:1px solid var(--card-border);}
.form-hero-photo{width:84px;height:84px;border-radius:50%;object-fit:cover;flex-shrink:0;
  border:4px solid #fff;box-shadow:0 0 0 4px #c7d2fe;}
.form-hero.male .form-hero-photo{box-shadow:0 0 0 4px #93c5fd;}
.form-hero.female .form-hero-photo{box-shadow:0 0 0 4px #f9a8d4;}
.form-hero-name{font-size:1.5rem;font-weight:800;color:var(--text-strong);letter-spacing:-.02em;}
.form-hero-badges{margin-top:9px;display:flex;gap:7px;flex-wrap:wrap;}
.fbadge{font-size:11px;font-weight:700;padding:4px 12px;border-radius:999px;}
.fbadge-status{background:#dbeafe;color:#1e40af;}
.fbadge-h{background:#dbeafe;color:#1e3a8a;}
.fbadge-f{background:#fce7f3;color:#831843;}
.fbadge-dead{background:#e5e7eb;color:#374151;}
.fbadge-id{background:rgba(124,58,237,.12);color:#6d28d9;}

/* Sections façon cartes de la fiche */
.form-section{border:1px solid var(--card-border);border-radius:16px;
  padding:16px 18px 18px;margin:16px 0 0;background:var(--card-bg);
  box-shadow:0 4px 14px rgba(0,0,0,.05);}
.form-section legend{display:inline-flex;align-items:center;gap:7px;
  font-size:14px;font-weight:800;color:var(--text-strong);
  padding:4px 14px;background:var(--card-bg);
  border:1px solid var(--card-border);border-radius:999px;}
.form-section .sec-ic{font-size:15px;}
.sec-identity legend{color:#1d4ed8;}
.sec-civil legend{color:#0d9488;}
.sec-family legend{color:#7c3aed;}
.sec-extra legend{color:#b45309;}
.form-section.sec-identity{border-left:4px solid #1d4ed8;}
.form-section.sec-civil{border-left:4px solid #0d9488;}
.form-section.sec-family{border-left:4px solid #7c3aed;}
.form-section.sec-extra{border-left:4px solid #f59e0b;}

/* Bloc photo aligné avec avatar */
.photo-row{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap;margin-bottom:4px;}
.photo-avatar-wrap{flex-shrink:0;}
.form-avatar{width:96px;height:96px;border-radius:18px;object-fit:cover;
  border:3px solid #fff;box-shadow:0 2px 10px rgba(0,0,0,.12);}
.photo-fields{flex:1;min-width:230px;}

/* Boutons d'action principaux */
.form-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:18px;}
.cancel-btn-styled{display:inline-flex;align-items:center;padding:10px 20px;border-radius:8px;border:1.5px solid var(--slate-300,#cbd5e1);background:transparent;color:var(--text-main);font:600 14px system-ui,Arial,sans-serif;cursor:pointer;text-decoration:none;transition:background .15s,border-color .15s;}
.cancel-btn-styled:hover{background:var(--slate-100,#f1f5f9);border-color:var(--slate-400,#94a3b8);}
.save-btn-styled{background:linear-gradient(135deg,#059669,#10b981);font-size:14px;padding:10px 22px;font-weight:700;}
.save-btn-styled:hover{background:linear-gradient(135deg,#047857,#059669);}
.form-danger{margin-left:auto;}
.del-btn-styled{background:linear-gradient(135deg,#dc2626,#ef4444);color:#fff;border:0;
  border-radius:8px;padding:10px 18px;font-size:13px;font-weight:700;cursor:pointer;
  transition:transform .1s,box-shadow .15s;}
.del-btn-styled:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(220,38,38,.4);}

/* Overlay de confirmation de suppression */
.del-overlay{position:fixed;inset:0;background:rgba(15,23,42,.55);
  display:none;align-items:center;justify-content:center;z-index:9999;
  backdrop-filter:blur(3px);padding:20px;}
.del-overlay.show{display:flex;}
.del-modal{background:var(--card-bg,#fff);border-radius:18px;padding:26px 26px 22px;
  max-width:380px;width:100%;text-align:center;
  box-shadow:0 18px 50px rgba(0,0,0,.35);animation:delpop .18s ease;}
@keyframes delpop{from{transform:scale(.9);opacity:0;}to{transform:scale(1);opacity:1;}}
.del-ic{font-size:34px;margin-bottom:8px;}
.del-title{font-size:1.15rem;font-weight:800;color:var(--text-strong,#0f172a);margin-bottom:6px;}
.del-text{font-size:13px;color:var(--text-muted,#64748b);margin-bottom:18px;}
.del-actions{display:flex;gap:10px;justify-content:center;}
.del-cancel{background:var(--slate-300,#cbd5e1);color:#0f172a;border:0;border-radius:9px;
  padding:9px 20px;font-size:13px;font-weight:700;cursor:pointer;}
.del-cancel:hover{background:var(--slate-400,#94a3b8);}
.del-confirm{background:linear-gradient(135deg,#dc2626,#ef4444);color:#fff !important;
  border-radius:9px;padding:9px 22px;font-size:13px;font-weight:700;text-decoration:none;
  display:inline-flex;align-items:center;}
.del-confirm:hover{background:linear-gradient(135deg,#b91c1c,#dc2626);text-decoration:none;}


label{display:block;font-weight:600;font-size:13px;color:var(--text-main);margin:7px 0 2px;}
input,select,textarea{width:100%;padding:7px 10px;margin-top:2px;
  border:1.5px solid var(--input-border);border-radius:var(--radius-sm);
  font-size:13px;color:var(--text-main);
  transition:border-color .15s,box-shadow .15s,background .3s;background:var(--input-bg);}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--blue-600);
  box-shadow:0 0 0 3px rgba(37,99,235,.12);}
textarea{min-height:56px;resize:vertical;}
button,.button{display:inline-flex;align-items:center;justify-content:center;gap:5px;
  background:var(--blue-600);color:white;border:0;
  padding:8px 14px;border-radius:var(--radius-sm);
  font-size:13px;font-weight:600;cursor:pointer;margin-top:7px;
  transition:background .15s,transform .1s,box-shadow .15s;text-decoration:none;}
button:hover,.button:hover{background:var(--blue-800);transform:translateY(-1px);
  box-shadow:0 4px 12px rgba(37,99,235,.3);}
.secondary{background:var(--slate-500);}
.secondary:hover{background:var(--slate-700);}

/* Action buttons */
.action-btn{display:inline-flex;align-items:center;justify-content:center;gap:4px;
  padding:5px 11px;border-radius:var(--radius-sm);
  color:white !important;font-weight:600;font-size:12px;
  margin:2px;min-width:80px;text-align:center;
  transition:opacity .15s,transform .1s;}
.action-btn:hover{opacity:.85;transform:translateY(-1px);text-decoration:none;}
.action-btn:disabled{opacity:.4;cursor:not-allowed;pointer-events:none;}
.edit-btn{background:var(--blue-600);}
.delete-btn{background:var(--red-600);}
.new-btn{background:var(--green-600);}
/* ── Bouton CTA Nouveau membre ── */
.cta-add-bar{padding:10px 0 4px 0;}
.cta-add-btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;padding:13px 16px;border-radius:12px;background:linear-gradient(135deg,#059669,#10b981);color:#fff;font-size:15px;font-weight:700;text-decoration:none;border:none;cursor:pointer;box-shadow:0 3px 10px rgba(5,150,105,.35);transition:transform .15s,box-shadow .15s;}
.cta-add-btn:hover{transform:translateY(-2px);box-shadow:0 6px 18px rgba(5,150,105,.45);color:#fff;text-decoration:none;}
.cta-add-btn:active{transform:translateY(0);}
html[data-theme="dark"] .cta-add-btn{background:linear-gradient(135deg,#047857,#059669);}
.admin-date-btn{background:var(--purple-700);font-size:12px;padding:5px 9px;}

/* Table */
.table-scroll{overflow-x:auto;border-radius:var(--radius-sm);}
/* Barre de défilement horizontale dupliquée en haut du tableau */
.table-scroll-top{overflow-x:auto;overflow-y:hidden;height:14px;margin-bottom:4px;}
.table-scroll-top-inner{height:1px;}
table{width:100%;border-collapse:collapse;white-space:nowrap;min-width:700px;font-size:13px;}
thead tr{background:linear-gradient(135deg,var(--blue-900),var(--blue-800));}
th{padding:9px 11px;color:white;font-weight:600;text-align:left;font-size:11px;
  letter-spacing:.04em;text-transform:uppercase;}
th.sortable{cursor:pointer;user-select:none;}
th.sortable:hover{background:rgba(255,255,255,.15);}
th.sort-asc::after{content:" ▲";}
th.sort-desc::after{content:" ▼";}
td{padding:7px 11px;border-bottom:1px solid var(--slate-100);vertical-align:middle;color:var(--text-main);}
tbody tr:hover{background:var(--blue-50);}
tbody tr.deceased-row{opacity:.7;}
tbody tr.hidden-row{display:none;}
.table-avatar{width:34px;height:34px;object-fit:cover;border-radius:50%;
  border:2px solid var(--slate-300);display:block;margin:auto;}
.td-actions{white-space:nowrap;}
.td-name strong{color:var(--text-strong);}
.name-link{color:inherit;text-decoration:none;}
.name-link:hover strong{color:var(--blue-600);text-decoration:underline;}
.members-table-card h2{display:flex;align-items:center;gap:8px;}
.result-count{font-size:11px;font-weight:600;color:var(--text-muted);
  background:var(--slate-100);padding:2px 9px;border-radius:999px;}
.table-filters{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;}
.tfilter{background:var(--slate-100);color:var(--text-main);
  border:1.5px solid var(--input-border);border-radius:999px;
  padding:5px 12px;font-size:12px;font-weight:600;cursor:pointer;margin-top:0;
  transition:all .15s;}
.tfilter:hover{border-color:var(--blue-600);color:var(--blue-600);transform:none;box-shadow:none;background:var(--slate-100);}
.tfilter.is-active{background:var(--blue-600);color:white;border-color:var(--blue-700);}

/* Messages / warnings */
.message{background:linear-gradient(135deg,#d1fae5,#a7f3d0);
  border:1px solid #6ee7b7;padding:9px 13px;
  border-radius:var(--radius-sm);margin-bottom:10px;
  font-size:13px;font-weight:500;color:#065f46;}
.warning{border-left:4px solid var(--amber-500);background:#fffbeb;}

/* Filter / selector */
.selector-card select,.filter-card select{font-size:14px;}
.filter-card select{min-height:110px;}
.filter-help,.field-help{color:var(--slate-500);font-size:12px;margin:4px 0;display:block;}
.selector-actions{margin-top:9px;display:flex;gap:5px;flex-wrap:wrap;align-items:center;}
.scope-btn-label{font-size:11px;font-weight:700;color:var(--slate-500);
  text-transform:uppercase;letter-spacing:.06em;margin:10px 0 4px;}
.scope-sep{display:inline-block;width:1px;height:20px;background:var(--slate-300);
  margin:0 4px;vertical-align:middle;}
.tree-scope-btn.both-btn{background:linear-gradient(135deg,rgba(37,99,235,.12),rgba(109,40,217,.12));
  color:var(--slate-700);border-color:var(--slate-300);}
.tree-scope-btn.both-btn.is-active{background:linear-gradient(135deg,var(--blue-600),var(--purple-600));
  color:white;border-color:transparent;}
.tree-scope-btn.siblings-btn{background:rgba(13,148,136,.10);color:#0f766e;border-color:rgba(13,148,136,.35);}
.tree-scope-btn.siblings-btn:hover{background:rgba(13,148,136,.22);border-color:#0d9488;color:#0f766e;}
.tree-scope-btn.siblings-btn.is-active{background:linear-gradient(135deg,#0d9488,#14b8a6);color:#fff;border-color:transparent;box-shadow:0 2px 8px rgba(13,148,136,.4);}
html[data-theme="dark"] .tree-scope-btn.siblings-btn{color:#5eead4;background:rgba(13,148,136,.18);border-color:rgba(13,148,136,.4);}

/* Mode frères & sœurs : parents au-dessus, fratrie en ligne */
.tree-siblings-mode{display:flex;flex-direction:column;align-items:center;gap:18px;padding:10px 0;}
.tree-siblings-mode .ancestors-section{display:flex;justify-content:center;}
.tree-siblings-mode .siblings-section{position:relative;width:100%;display:flex;justify-content:center;}
.tree-siblings-mode .siblings-row{display:flex;flex-wrap:wrap;gap:14px;justify-content:center;align-items:flex-start;}
.tree-siblings-mode .ancestors-section + .siblings-section::before{content:"";position:absolute;top:-18px;left:50%;width:2px;height:18px;background:var(--slate-300);}

/* Scope buttons */
.tree-scope-actions{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px;align-items:center;}
.tree-scope-btn{display:inline-flex;align-items:center;gap:4px;
  background:var(--slate-100);color:var(--text-main);
  border:1.5px solid var(--input-border);
  border-radius:999px;padding:6px 13px;
  font-size:12px;font-weight:600;
  transition:all .15s;cursor:pointer;text-decoration:none;}
.tree-scope-btn:hover{background:var(--blue-100);border-color:var(--blue-600);
  color:var(--blue-800);text-decoration:none;}
.tree-scope-btn.is-active{background:var(--blue-600);color:white;
  border-color:var(--blue-700);box-shadow:0 2px 8px rgba(37,99,235,.35);}
/* Lisibilité des boutons de portée en mode sombre (texte clair sur fond translucide sombre) */
html[data-theme="dark"] .tree-scope-btn{color:#e2e8f0;background:rgba(148,163,184,.10);border-color:rgba(148,163,184,.25);}
html[data-theme="dark"] .tree-scope-btn:hover{color:#fff;background:rgba(59,130,246,.30);border-color:#3b82f6;}
html[data-theme="dark"] .spouse-toggle{color:#c4b5fd;background:rgba(124,58,237,.18);border-color:rgba(124,58,237,.4);}
html[data-theme="dark"] .civil-toggle{color:#5eead4;background:rgba(13,148,136,.18);border-color:rgba(13,148,136,.4);}
html[data-theme="dark"] .deceased-toggle{color:#cbd5e1;background:rgba(148,163,184,.15);border-color:rgba(148,163,184,.3);}
html[data-theme="dark"] .tree-scope-btn.is-active{color:#fff;}
html[data-theme="dark"] .tree-scope-btn.is-disabled{color:#64748b;background:rgba(148,163,184,.06);}
.tree-scope-btn.is-disabled{background:var(--slate-100);color:var(--slate-400);
  border-color:var(--slate-200);cursor:not-allowed;opacity:.65;}
.spouse-toggle{background:rgba(109,40,217,.08);color:var(--purple-700);
  border-color:rgba(109,40,217,.25);}
.spouse-toggle:hover{background:rgba(109,40,217,.15);border-color:var(--purple-700);}
.spouse-toggle.is-active{background:var(--purple-700);color:white;border-color:var(--purple-700);}
.civil-toggle{background:rgba(15,118,110,.08);color:var(--teal-700);
  border-color:rgba(15,118,110,.25);}
.civil-toggle:hover{background:rgba(15,118,110,.15);border-color:var(--teal-700);}
.civil-toggle.is-active{background:var(--teal-700);color:white;border-color:var(--teal-700);}
.civil-toggle{background:rgba(15,118,110,.08);color:var(--teal-700);border-color:rgba(15,118,110,.25);}
.civil-toggle:hover{background:rgba(15,118,110,.15);border-color:var(--teal-700);}
.civil-toggle.is-active{background:var(--teal-700);color:white;border-color:var(--teal-700);}

/* Tree view card */
.tree-view-card{border:1.5px solid var(--blue-100);
  background:linear-gradient(180deg,#fff 0%,var(--blue-50) 100%);}
.tree-view-header{display:flex;justify-content:space-between;gap:9px;
  align-items:center;margin-bottom:9px;flex-wrap:wrap;}
.eyebrow{color:var(--blue-700);font-size:11px;font-weight:700;
  letter-spacing:.1em;text-transform:uppercase;margin-bottom:2px;}
.member-count-badge{
  display:inline-block;margin-left:8px;
  background:var(--blue-600);color:white;
  font-size:10px;font-weight:700;
  padding:2px 9px;border-radius:999px;
  vertical-align:middle;letter-spacing:0;}
.deceased-count-badge{
  display:inline-block;margin-left:6px;
  background:#6b7280;color:white;
  font-size:10px;font-weight:700;
  padding:2px 9px;border-radius:999px;
  vertical-align:middle;letter-spacing:0;}
.deceased-toggle{background:rgba(107,114,128,.1);color:#6b7280;border-color:rgba(107,114,128,.3);}
.deceased-toggle:hover{background:rgba(107,114,128,.2);border-color:#6b7280;}
.deceased-toggle.is-active{background:#6b7280;color:white;border-color:#6b7280;}
.current-tree-mode{background:var(--blue-100);color:var(--blue-900);
  border-radius:999px;font-size:11px;font-weight:600;
  padding:4px 11px;white-space:nowrap;border:1px solid var(--blue-700);}
.tree-branch-controls{display:grid;gap:7px;}
.tree-branch-controls select{max-width:400px;}

/* HTML Tree — org-chart style */
.tree{overflow:auto;max-height:680px;
  border:1.5px solid var(--slate-200);border-radius:var(--radius-md);
  padding:24px 16px 16px;background:var(--tree-bg);transition:background .3s;}
.tree>ul{padding-top:0;display:flex;justify-content:flex-start;min-width:max-content;margin:0 auto;}

/* Ancestors / Both mode layout */
.tree-ancestors-mode, .tree-both-mode {
  display: flex; flex-direction: column; align-items: center; gap: 0;
}
.ancestors-section {
  display: flex; flex-direction: column; align-items: center;
  padding-bottom: 8px; border-bottom: 2px solid var(--slate-300);
  width: 100%;
}
.focus-section {
  display: flex; justify-content: center; padding: 12px 0;
  position: relative;
}
.focus-section::before {
  content: ""; position: absolute; top: 0; left: 50%;
  transform: translateX(-50%);
  width: 2px; height: 12px; background: var(--slate-400);
}
.focus-couple { display: flex; gap: 8px; align-items: center; }
.focus-person { outline: 3px solid var(--blue-600) !important; outline-offset: 2px; }
.descendants-section {
  border-top: 2px solid var(--slate-300); width: 100%; padding-top: 8px;
  display: flex; justify-content: center;
}
.desc-root-list { display: flex; justify-content: center; padding: 0; }

/* Ancestor nodes — pyramid going up */
.anc-parents-row {
  display: flex; justify-content: center; gap: 32px;
  padding-bottom: 4px;
}
.anc-parents-row.anc-top { padding-bottom: 0; }
.anc-node {
  display: flex; flex-direction: column; align-items: center; gap: 4px;
  position: relative;
}
.anc-node::after {
  content: ""; position: absolute; bottom: -8px; left: 50%;
  transform: translateX(-50%);
  width: 2px; height: 8px; background: var(--slate-400);
}
.anc-card-wrap { display: flex; gap: 6px; align-items: center; }

.tree ul{padding:28px 8px 0;display:flex;justify-content:center;
  position:relative;min-width:max-content;}
.tree li{list-style:none;text-align:center;padding:0 8px;
  position:relative;display:flex;flex-direction:column;align-items:center;}
/* vertical line down from parent connector */
.tree li::before{content:'';position:absolute;top:0;left:50%;
  transform:translateX(-50%);width:2px;height:28px;background:var(--line-color);}
.tree>ul>li::before{display:none;}
/* horizontal bar connecting siblings */
.tree ul li::after{content:'';position:absolute;top:0;left:0;right:0;
  height:2px;background:var(--line-color);}
.tree ul li:first-child::after{left:50%;}
.tree ul li:last-child::after{right:50%;}
.tree ul li:only-child::after{display:none;}
.tree>ul>li::after{display:none;}
/* Person card */
.person{display:inline-block;position:relative;
  background:var(--node-bg);border:2px solid var(--node-border);
  padding:9px 11px 7px;border-radius:var(--radius-md);
  min-width:124px;max-width:170px;
  box-shadow:var(--shadow-sm);
  transition:box-shadow .2s,transform .2s,background .3s,border-color .3s;cursor:pointer;}
.person:hover{box-shadow:var(--shadow-lg);transform:translateY(-3px) scale(1.02);z-index:2;border-color:var(--blue-600);}
.person.male{background:var(--male-bg);border-color:var(--male-border);}
.person.female{background:var(--female-bg);border-color:var(--female-border);}
.person-name{font-weight:700;font-size:12px;color:var(--node-name);line-height:1.25;margin-top:3px;}
.civil-status{color:var(--text-muted);font-size:10px;margin-top:2px;display:block;}
.civil-status.deceased{color:#dc2626;font-weight:600;}
.person.deceased-member{opacity:1;background:#eef1f5 !important;border-color:#b9c2cf !important;}
.person.deceased-member .small-photo{opacity:.7;}
.person.deceased-member .person-name{color:#1f2937 !important;}
html[data-theme="dark"] .person.deceased-member{background:#1e293b !important;border-color:#475569 !important;}
html[data-theme="dark"] .person.deceased-member .person-name{color:#e2e8f0 !important;}
.spouse-list{color:var(--purple-700);font-size:10px;margin-top:1px;display:block;}

/* ── Couple group : membre principal + conjoint(e)s accolés ── */
.couple-group {
  display: inline-flex;
  align-items: flex-start;
  gap: 4px;
  position: relative;
}
.couple-group::after {
  content: '♥';
  position: absolute;
  top: 50%; left: 50%;
  transform: translate(-50%, -50%);
  font-size: 9px;
  color: #e879a0;
  background: white;
  border-radius: 50%;
  width: 14px; height: 14px;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 0 0 1px #e879a0;
  z-index: 1;
  pointer-events: none;
}
/* Mini-carte conjoint : plus petite, légèrement transparente */
.spouse-card {
  min-width: 90px !important;
  max-width: 120px !important;
  padding: 6px 8px 5px !important;
  opacity: 0.88;
  transform: scale(0.88);
  transform-origin: top left;
  border-style: dashed !important;
}
.spouse-card .small-photo {
  width: 32px !important;
  height: 32px !important;
}
.spouse-card .person-name {
  font-size: 10px !important;
}
.spouse-card .civil-status {
  font-size: 9px !important;
}
/* Sous-groupes d'enfants par conjoint */
.children-group {
  position: relative;
}
.children-group-cell {
  position: relative;
}
.children-group-cell > .children-group-label + .children-group-row {
  margin-top: 0;
}
.children-group-row {
  padding-top: 0 !important;
}
.children-group-label {
  list-style: none;
  display: block !important;
  height: auto !important;
  text-align: center;
  font-size: 11px;
  font-weight: 700;
  color: #ffffff;
  background: linear-gradient(135deg, #7c3aed, #6d28d9);
  border: none;
  border-radius: 999px;
  padding: 4px 14px !important;
  margin: 4px auto 6px !important;
  width: max-content;
  max-width: 240px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  box-shadow: 0 2px 8px rgba(109,40,217,.35);
  position: relative;
  z-index: 2;
}
.children-group-label::before, .children-group-label::after {
  display: none !important;
}
/* Dates de mariage dans le formulaire */
.propose-ar-btn{margin:8px 0;background:linear-gradient(135deg,#0d9488,#2563eb);color:#fff;border:0;border-radius:8px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer;transition:transform .1s,box-shadow .15s;}
.propose-fr-btn{margin:8px 0;background:linear-gradient(135deg,#7c3aed,#2563eb);color:#fff;border:0;border-radius:8px;padding:8px 16px;font-size:13px;font-weight:700;cursor:pointer;transition:transform .1s,box-shadow .15s;}
.propose-fr-btn:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(124,58,237,.35);}
.deceased-inline{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:2px;}
.deceased-inline input[type="date"]{flex:1;min-width:130px;}
.deceased-check{display:inline-flex;align-items:center;gap:5px;font-weight:600;font-size:12px;white-space:nowrap;margin:0;color:var(--red-600);background:rgba(220,38,38,.08);padding:5px 10px;border-radius:8px;cursor:pointer;}
.deceased-check input{width:auto;margin:0;}
.propose-ar-btn:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(13,148,136,.35);}
.marriage-dates-block{margin:10px 0;padding:12px;border-radius:var(--radius-md);
  background:linear-gradient(135deg,rgba(124,58,237,.06),rgba(37,99,235,.06));
  border:1px solid rgba(124,58,237,.15);}
.marriage-dates-title{font-size:13px;font-weight:700;color:var(--purple-600);margin-bottom:8px;}
.marriage-date-row{font-size:12px;}
/* Badge date de mariage dans la fiche */
.spouse-with-date{display:inline-flex;flex-direction:column;gap:3px;align-items:flex-start;}
.marriage-badge{font-size:10px;font-weight:700;color:#fff;
  background:linear-gradient(135deg,#7c3aed,#6d28d9);
  padding:2px 9px;border-radius:999px;white-space:nowrap;
  box-shadow:0 1px 4px rgba(109,40,217,.3);}
.small-photo{width:44px;height:44px;object-fit:cover;
  border-radius:50%;display:block;margin:0 auto 3px;
  border:2px solid white;box-shadow:0 0 0 2px var(--slate-300);}
.person.male .small-photo{box-shadow:0 0 0 2px var(--male-border);}
.person.female .small-photo{box-shadow:0 0 0 2px var(--female-border);}
.birth-date{font-size:10px;color:var(--slate-400);display:none;}
.preview{width:68px;height:68px;border-radius:var(--radius-md);object-fit:cover;}

/* SVG / Graphviz */
.svg-box{overflow:auto;max-width:100%;max-height:680px;
  border:1.5px solid var(--slate-200);border-radius:var(--radius-md);padding:10px;}
.graphviz-content{transform-origin:top left;display:inline-block;transition:transform .15s ease;}

/* Misc */
/* ── Mode admin suppression multiple ── */
.tfilter-sep{display:inline-block;width:1px;height:20px;background:var(--slate-300);margin:0 4px;vertical-align:middle;}
.admin-mode-btn{background:linear-gradient(135deg,#7c3aed,#6d28d9)!important;color:#fff!important;border-color:transparent!important;font-weight:700;}
.admin-mode-btn.active{background:linear-gradient(135deg,#059669,#0d9488)!important;box-shadow:0 0 0 2px rgba(5,150,105,.4);}
.admin-check-all-btn,.admin-uncheck-btn{background:rgba(124,58,237,.12)!important;color:#7c3aed!important;border-color:rgba(124,58,237,.3)!important;}
.admin-delete-multi-btn{background:linear-gradient(135deg,#dc2626,#b91c1c)!important;color:#fff!important;border-color:transparent!important;font-weight:700;transition:opacity .2s;}
.admin-delete-multi-btn:disabled{opacity:.4;cursor:not-allowed;}
.admin-delete-multi-btn:not(:disabled):hover{box-shadow:0 2px 8px rgba(220,38,38,.4);}
.td-check{width:32px;text-align:center;}
#members-table.admin-on tbody tr{cursor:pointer;}
.admin-row-check{width:16px;height:16px;accent-color:#7c3aed;cursor:pointer;}
tr.admin-selected{background:rgba(124,58,237,.08)!important;}
.photo-path-fallback{display:none;}
.inline{font-weight:normal;display:flex;gap:7px;align-items:center;}
.inline input{width:auto;}
::-webkit-scrollbar{width:8px;height:8px;}
::-webkit-scrollbar-thumb{background:var(--slate-400);border-radius:8px;border:2px solid transparent;background-clip:content-box;}
::-webkit-scrollbar-track{background:rgba(0,0,0,.15);border-radius:8px;}
* { scrollbar-width:thin; scrollbar-color:var(--slate-400) rgba(0,0,0,.1); }

/* ── Fullscreen overlay ── */

#fs-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  z-index: 2147483647;
  background: var(--app-bg); background-attachment: fixed;
  flex-direction: column;
  display: none;
  pointer-events: none;
}
#fs-overlay.fs-open {
  display: flex;
  pointer-events: auto;
}
#fs-toolbar { position: relative; z-index: 2147483647; pointer-events: auto; }
#fs-toolbar button { position: relative; z-index: 2147483647; cursor: pointer; pointer-events: auto; }

/* Toolbar */
#fs-toolbar {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  padding: 8px 18px;
  background: var(--header-bg); backdrop-filter: blur(14px);
  border-bottom: 1px solid rgba(255,255,255,.1);
  flex-shrink: 0; min-height: 48px;
}
#fs-title {
  font-size: 14px; color: #e2e8f0; margin-right: auto;
  font-weight: 700; display: flex; align-items: center; gap: 10px;
}
#fs-scope-badge {
  background: var(--blue-600); color: white;
  border-radius: 999px; font-size: 11px; font-weight: 700;
  padding: 3px 11px;
}
#fs-toolbar button {
  display: inline-flex; align-items: center; gap: 5px;
  background: rgba(255,255,255,.1); color: white;
  border: 1px solid rgba(255,255,255,.2);
  border-radius: var(--radius-sm);
  padding: 6px 13px; font-size: 13px; cursor: pointer;
  transition: background .15s, transform .1s;
}
#fs-toolbar button:hover { background: rgba(255,255,255,.22); transform: translateY(-1px); }
#fs-toolbar .btn-close-fs {
  background: #dc2626 !important; border-color: transparent !important;
  font-weight: 700; margin-left: 8px; font-size: 13px;
  padding: 6px 16px !important;
}
#fs-toolbar .btn-close-fs:hover { background: #b91c1c !important; }

/* Tree area */
#fs-tree-container {
  flex: 1; overflow: auto; padding: 24px;
  background: transparent;
}
#fs-tree-container .tree {
  max-height: none !important;
  overflow: visible !important;
  border: 1.5px solid var(--slate-200) !important;
  background: var(--tree-bg) !important;
  border-radius: var(--radius-md);
  padding: 28px 20px;
  width: max-content;
  min-width: 100%;
}
/* Tree nodes follow the active theme */
#fs-tree-container .person {
  background: var(--node-bg) !important; border-color: var(--node-border) !important; }
#fs-tree-container .person.male {
  background: var(--male-bg) !important; border-color: var(--male-border) !important; }
#fs-tree-container .person.female {
  background: var(--female-bg) !important; border-color: var(--female-border) !important; }
#fs-tree-container .person-name { color: var(--node-name) !important; }
#fs-tree-container .civil-status { color: var(--text-muted) !important; }
#fs-tree-container .spouse-list { color: var(--purple-600) !important; }
#fs-tree-container .tree li::before,
#fs-tree-container .tree ul li::after { background: var(--line-color) !important; }

/* Print */
@page { size: A4 landscape; margin: 5mm; }
@media print {
  * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
  /* Hide everything */
  header, .data-panel, .tree-view-card, #fs-overlay,
  .filter-card, .selector-card, .form-card, .members-table-card,
  .top-toolbar { display: none !important; }
  /* Show only the tree print area */
  html, body {
    background: white !important; margin: 0 !important; padding: 0 !important;
  }
  main {
    display: block !important; padding: 0 !important; margin: 0 !important;
    grid-template-columns: 1fr !important;
  }
  .tree-display-panel {
    display: block !important; width: 100% !important;
    margin: 0 !important; padding: 0 !important;
  }
  #tree-print-area {
    display: block !important; width: 100% !important;
    margin: 0 !important; padding: 0 !important;
  }
  .card {
    box-shadow: none !important; border: none !important;
    margin: 0 !important; padding: 0 !important;
  }
  .tree {
    max-height: none !important; overflow: visible !important;
    border: none !important; padding: 4mm !important;
    width: 100% !important; background: white !important;
  }
  .tree > ul { transform: none !important; justify-content: center !important; }
  .svg-box { max-height: none !important; overflow: visible !important; border: none !important; }
  .graphviz-content { transform: none !important; }
}
@media(max-width:1100px){
  main{grid-template-columns:1fr;flex:none;overflow:visible;}
  #resize-handle{display:none;}
  .data-panel{height:auto;position:static;max-width:none;overflow-y:visible;}
  .tree-display-panel{padding-left:0;height:auto;position:static;overflow-y:visible;}
  html,body{overflow:auto;height:auto;display:block;}
}
@media(max-width:640px){
  .tree-view-header{flex-direction:column;align-items:flex-start;}
  .current-tree-mode{white-space:normal;}
}
"""

        js = """
let graphZoom = 1;
let birthDatesVisible = false;

/* ═══════════════════════════════════════════════════════════════════
   MOT DE PASSE ADMINISTRATEUR (UNIFIÉ)
   Utilisé pour : afficher/modifier les dates de naissance ET la
   suppression de membres (Mode Admin). Changez-le ici une seule fois.
   ═══════════════════════════════════════════════════════════════════ */
var ADMIN_PASSWORD = 'admin1234';

/* ── Thème clair / sombre ── */
function applyTheme(theme){
  document.documentElement.setAttribute('data-theme', theme);
  var btn = document.getElementById('theme-btn');
  if (btn) btn.textContent = theme === 'dark' ? '☀️' : '🌙';
}
function toggleTheme(){
  var cur = document.documentElement.getAttribute('data-theme') || 'light';
  var next = cur === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('mng_theme', next); } catch(e){}
  applyTheme(next);
}
(function(){
  var saved = 'light';
  try { saved = localStorage.getItem('mng_theme') || 'light'; } catch(e){}
  applyTheme(saved);
})();

/* ── Internationalisation FR / AR ── */
var I18N = {
  tr: {
    nav_dashboard:"Panel",
    nav_calendar:"Takvim",
    nav_print:"Yazdır",
    nav_backup:"Yedekle",
    nav_licence:"Lisans",
    licence_info_title:"Lisans bilgilerini görüntüle",
    nav_example:"Örnek",
    nav_export_share:"Dışa aktar",
    nav_import_share:"İçe aktar",
    nav_fullscreen:"Tam ekran",
    nav_pyramid:"Piramit",
    filter_tree:"Ağacı filtrele",
    family_tree:"Soy ağacı",
    filter_by_name:"Ağacı ada göre filtrele",
    names_to_show:"Ağaçta gösterilecek adlar",
    apply_filter:"Filtreyi uygula",
    show_all:"Tümünü göster",
    current_filter:"Geçerli filtre",
    quick_select:"Hızlı seçim",
    select_member:"Bir üye seçin",
    new_member:"Yeni üye",
    birth_dates:"Doğum tarihleri",
    modify:"Düzenle",
    delete:"Sil",
    unlock_birth:"Doğum tarihini düzenle",
    add_member:"Üye ekle",
    first_name:"Ad",
    last_name:"Soyad",
    gsm:"Telefon",
    email:"E-posta",
    city:"Şehir",
    country:"İkamet ülkesi", nationalities:"Uyruk(lar)", add_nationality:"Ekle", d_nationalities:"Uyruk(lar)",
    university:"Üniversite / Fakülte",
    organization:"İş yeri",
    city_ar:"Şehir (Arapça)",
    country_ar:"Ülke (Arapça)",
    university_ar:"Üniversite (Arapça)",
    organization_ar:"İş yeri (Arapça)",
    profession:"Meslek",
    sex:"Cinsiyet",
    birth:"Doğum",
    death:"Ölüm",
    spouse_death:"Eşin ölümü",
    civil_status:"Medeni durum",
    father:"Baba",
    mother:"Anne",
    spouses:"Eşler",
    notes:"Notlar",
    member_photo:"Üye fotoğrafı",
    remove_photo:"Fotoğrafı kaldır",
    save:"Kaydet",
    new:"Yeni",
    members_registered:"Kayıtlı üyeler",
    overview:"Genel bakış",
    see_all:"Tümünü gör",
    members:"Üyeler",
    alive:"Yaşayan",
    couples:"Çiftler",
    generations:"Nesiller",
    search_ph:"Ad, meslek, telefon ara...",
    all:"Tümü",
    deceased:"Vefat edenler",
    men:"Erkekler",
    women:"Kadınlar",
    export_excel:"Excel'e aktar",
    import_excel:"Excel'den al",
    th_photo:"Fotoğraf",
    th_civil:"Medeni durum",
    th_actions:"İşlemler",
    marriage_dates:"Evlilik tarihleri",
    complete_tree:"Tam ağaç",
    ancestors:"Atalar",
    descendants:"Torunlar",
    asc_desc:"Atalar ve torunlar",
    siblings:"Kardeşler",
    connected:"Bağlantılı",
    tip_complete:"Tam ağacı göster",
    tip_ancestors:"Yalnızca ataları göster",
    tip_descendants:"Yalnızca torunları göster",
    tip_both:"Ataları ve torunları göster",
    tip_siblings:"Kardeşleri göster",
    tip_connected:"Tüm bağlantılı üyeleri göster",
    with_spouses:"Eşlerle",
    without_spouses:"Eşsiz",
    civil_on:"Medeni durum AÇIK",
    civil_off:"Medeni durum KAPALI",
    hide_deceased:"Vefat edenleri gizle",
    propose_ar:"Arapça öner",
    propose_fr:"Fransızca öner",
    first_name_ar:"Ad (Arapça)",
    last_name_ar:"Soyad (Arapça)",
    is_deceased:"Vefat etti",
    section_identity:"Kimlik",
    section_civil:"Medeni durum ve tarihler",
    section_family:"Aile",
    section_extra:"Ek bilgiler",
    profession_ar:"Meslek (Arapça)",
    notes_ar:"Notlar (Arapça)",
    tree_subtitle:"Etkileşimli soy ağacı",
    fs_title:"Soy ağacı",
    fs_reduce:"Küçült",
    fs_enlarge:"Büyüt",
    fs_normal:"Normal boyut",
    fs_print:"Yazdır",
    fs_close:"Kapat",
    admin_pwd_prompt:"Yönetici parolası:",
    admin_denied:"Erişim reddedildi",
    no_member:"Üye yok",
    children_with:"Şu eşten çocuklar:",
    filter_help:"Birden çok ad seçmek için Ctrl tuşunu basılı tutun.",
    ctrl_help:"Birden çok seçmek için Ctrl basılı tutun.",
    quick_spouse_add:"Yeni üye oluştur",
    auto_civil:"Otomatik",
    civil_auto_help:"Durumu evlilik/dulluktan çıkarmak için otomatik bırakın.",
    photo_fallback_label:"Fotoğraf",
    edit_action:"Düzenle",
    overview_link:"Genel bakış",
    resize_title:"Yeniden boyutlandır",
    result_count_suffix_one:"sonuç",
    result_count_suffix_many:"sonuç",
    filter_current_all:"Tümü",
    no_filter_match:"Eşleşen üye yok",
    etat_civil_celibataire:"Bekâr",
    etat_civil_marie:"Evli",
    etat_civil_mariee:"Evli",
    etat_civil_divorce:"Boşanmış",
    etat_civil_divorcee:"Boşanmış",
    etat_civil_veuf:"Dul",
    etat_civil_veuve:"Dul",
    etat_civil_separe:"Ayrı",
    etat_civil_separee:"Ayrı",
    etat_civil_decede:"Vefat etti",
    etat_civil_decedee:"Vefat etti",
    sex_male:"Erkek",
    sex_female:"Kadın",
    marriage_with:"Şununla evlilik:",
    members_lbl:"Üyeler",
    select_focus_member:"Bir üye seçin",
    scope_all_spouses:"Tam ağaç (eşlerle)",
    scope_all_no_spouses:"Tam ağaç (eşsiz)",
    scope_ancestors_spouses:"Atalar (eşlerle)",
    scope_ancestors_no_spouses:"Atalar (eşsiz)",
    scope_descendants_spouses:"Torunlar (eşlerle)",
    scope_descendants_no_spouses:"Torunlar (eşsiz)",
    scope_both_spouses:"Atalar ve torunlar (eşlerle)",
    scope_both_no_spouses:"Atalar ve torunlar (eşsiz)",
    deceased_show_label:"Vefat edenleri göster",
    with_spouses_lbl:"Eşlerle",
    without_spouses_lbl:"Eşsiz",
    help_title:"Yardım",
    help_sec_zoom:"🔍 Yakınlaştırma ve yazdırma",
    help_q_zoom_inout:"− ve + düğmeleri ne işe yarar?",
    help_a_zoom_inout:"− ve + düğmeleri ağaç görünümünü küçültür veya büyütür. Her tıklama yakınlaştırmayı 0,8 (küçült) veya 1,25 (büyüt) ile çarpar. Yakınlaştırma %20 ile %500 arasında sınırlıdır.",
    help_q_zoom_normal:"Normal / ⟲ düğmesi ne yapar?",
    help_a_zoom_normal:"Bu düğme ağacı orijinal boyutuna (%100 yakınlaştırma) sıfırlar. Yakınlaştırdıktan sonra varsayılan görünüme dönmek için kullanışlıdır.",
    help_q_print:"Ağacı nasıl yazdırırım?",
    help_a_print:"Çubuktaki Yazdır'a tıklayın. Yazdırma penceresi açılır. En iyi sonuç için Yatay yönü seçin ve arka plan yazdırmayı etkinleştirin.",
    help_sec_member:"👤 Üye ekleme / düzenleme",
    help_q_add:"Yeni bir üyeyi nasıl eklerim?",
    help_a_add:"Sol paneldeki Yeni üye'ye tıklayın. En az adı doldurup kaydedin. Ardından bir baba, anne ve bir veya birden çok eş atayabilirsiniz.",
    help_q_edit:"Mevcut bir üyeyi nasıl düzenlerim?",
    help_a_edit:"Açılır menüden üyeyi seçin veya ağaçtaki kartına tıklayın. Form otomatik dolar. İstediğiniz alanları düzenleyip Kaydet'e tıklayın.",
    help_q_photo:"Nasıl fotoğraf eklerim?",
    help_a_photo:"Üye formunda yükleme düğmesini kullanın veya görüntü dosyası yolunu girin. JPG, PNG ve WebP biçimleri kabul edilir.",
    help_q_spouse:"Birden çok eşi nasıl ilişkilendiririm?",
    help_a_spouse:"Formda, Eşler listesinde birden çok seçmek için Ctrl tuşunu basılı tutarak tıklayın. Her ilişki ağaçta mini bir kartla görünür.",
    help_q_delete:"Bir üyeyi nasıl silerim?",
    help_a_delete:"Üyeyi seçin ve Sil (🗑) düğmesine tıklayın. Onay istenir. Silme, ilişkili tüm bağlantıları otomatik olarak kaldırır.",
    help_sec_tree:"🌳 Soy ağacı",
    help_q_fullscreen:"Ağacı tam ekranda nasıl gösteririm?",
    help_a_fullscreen:"Çubuktaki Tam ekran (⛶) düğmesine tıklayın. Yakınlaştırabilir, yazdırabilir veya ✕ Kapat ya da Esc tuşuyla kapatabilirsiniz.",
    help_q_filter:"Ağacı soyada göre nasıl filtrelerim?",
    help_a_filter:"Sol sütundaki Ağacı filtrele panelini kullanın. Birden çok ad seçmek için Ctrl basılı tutun ve Filtreyi uygula'ya tıklayın.",
    help_q_scope:"Atalar, Torunlar, Ata+Torun ne demek?",
    help_a_scope:"Bu modlar ağacı bir üye etrafında merkezler. Atalar; ebeveynlerini ve büyükanne-büyükbabalarını gösterir. Torunlar; çocuklarını ve torunlarını gösterir. Ata+Torun ikisini birleştirir.",
    help_q_spouses_tree:"Ağaçta eşleri nasıl gösterir/gizlerim?",
    help_a_spouses_tree:"Görünüm modlarının altındaki Eşleri göster / Eşleri gizle düğmelerini kullanın. Eşler, partnerinin yanında mini kartlar olarak görünür.",
    help_sec_nav:"🗺 Gezinme",
    help_q_dashboard:"Panel nedir?",
    help_a_dashboard:"Panel genel istatistikleri gösterir: üyeler, erkek/kadın dağılımı, çiftler, nesiller, yaş piramidi ve aile rekorları.",
    help_q_calendar:"Takvim ne işe yarar?",
    help_a_calendar:"Takvim yaklaşan doğum günlerini ve evlilik yıldönümlerini listeler. İçinde bulunulan ayın etkinlikleri vurgulanır.",
    help_q_pyramid:"Yaş piramidi ne işe yarar?",
    help_a_pyramid:"Piramit, üyelerin yaş grubuna ve cinsiyete göre dağılımını yatay çubuklar halinde gösterir.",
    help_q_lang:"Dili nasıl değiştiririm?",
    help_a_lang:"Sağ üstteki dil menüsünü kullanın. Arayüz Fransızca, Arapça ve İngilizce arasında geçiş yapar. Arapça için sağdan sola moduna geçer.",
    help_q_theme:"Karanlık modu nasıl açarım?",
    help_a_theme:"Çubuktaki 🌙 düğmesine tıklayın. Uygulama açık ve koyu tema arasında geçiş yapar. Tercihiniz hatırlanır."
  },
  es: {
    nav_dashboard:"Panel",
    nav_calendar:"Calendario",
    nav_print:"Imprimir",
    nav_backup:"Copia de seguridad",
    nav_licence:"Licencia",
    licence_info_title:"Ver información de la licencia",
    nav_example:"Ejemplo",
    nav_export_share:"Exportar",
    nav_import_share:"Importar",
    nav_fullscreen:"Pantalla completa",
    nav_pyramid:"Pirámide",
    filter_tree:"Filtrar árbol",
    family_tree:"Árbol genealógico",
    filter_by_name:"Filtrar árbol por nombre",
    names_to_show:"Nombres a mostrar en el árbol",
    apply_filter:"Aplicar filtro",
    show_all:"Mostrar todo",
    current_filter:"Filtro actual",
    quick_select:"Selección rápida",
    select_member:"Seleccionar un miembro",
    new_member:"Nuevo miembro",
    birth_dates:"Fechas de nacimiento",
    modify:"Editar",
    delete:"Eliminar",
    unlock_birth:"Editar fecha de nacimiento",
    add_member:"Añadir un miembro",
    first_name:"Nombre",
    last_name:"Apellido",
    gsm:"Teléfono",
    email:"Correo electrónico",
    city:"Ciudad",
    country:"País de residencia", nationalities:"Nacionalidad(es)", add_nationality:"Agregar", d_nationalities:"Nacionalidad(es)",
    university:"Universidad / Facultad",
    organization:"Lugar de trabajo",
    city_ar:"Ciudad (árabe)",
    country_ar:"País (árabe)",
    university_ar:"Universidad (árabe)",
    organization_ar:"Trabajo (árabe)",
    profession:"Profesión",
    sex:"Sexo",
    birth:"Nacimiento",
    death:"Defunción",
    spouse_death:"Defunción del cónyuge",
    civil_status:"Estado civil",
    father:"Padre",
    mother:"Madre",
    spouses:"Cónyuges",
    notes:"Notas",
    member_photo:"Foto del miembro",
    remove_photo:"Quitar foto",
    save:"Guardar",
    new:"Nuevo",
    members_registered:"Miembros registrados",
    overview:"Resumen",
    see_all:"Ver todo",
    members:"Miembros",
    alive:"Vivos",
    couples:"Parejas",
    generations:"Generaciones",
    search_ph:"Buscar nombre, profesión, teléfono...",
    all:"Todos",
    deceased:"Fallecidos",
    men:"Hombres",
    women:"Mujeres",
    export_excel:"Exportar Excel",
    import_excel:"Importar Excel",
    th_photo:"Foto",
    th_civil:"Estado civil",
    th_actions:"Acciones",
    marriage_dates:"Fechas de matrimonio",
    complete_tree:"Árbol completo",
    ancestors:"Ascendientes",
    descendants:"Descendientes",
    asc_desc:"Ascendientes y descendientes",
    siblings:"Hermanos",
    connected:"Conectados",
    tip_complete:"Mostrar el árbol completo",
    tip_ancestors:"Mostrar solo ascendientes",
    tip_descendants:"Mostrar solo descendientes",
    tip_both:"Mostrar ascendientes y descendientes",
    tip_siblings:"Mostrar hermanos",
    tip_connected:"Mostrar todos los miembros conectados",
    with_spouses:"Con cónyuges",
    without_spouses:"Sin cónyuges",
    civil_on:"Estado civil SÍ",
    civil_off:"Estado civil NO",
    hide_deceased:"Ocultar fallecidos",
    propose_ar:"Sugerir árabe",
    propose_fr:"Sugerir francés",
    first_name_ar:"Nombre (árabe)",
    last_name_ar:"Apellido (árabe)",
    is_deceased:"Fallecido",
    section_identity:"Identidad",
    section_civil:"Estado civil y fechas",
    section_family:"Familia",
    section_extra:"Información adicional",
    profession_ar:"Profesión (árabe)",
    notes_ar:"Notas (árabe)",
    tree_subtitle:"Árbol genealógico interactivo",
    fs_title:"Árbol genealógico",
    fs_reduce:"Reducir",
    fs_enlarge:"Ampliar",
    fs_normal:"Tamaño normal",
    fs_print:"Imprimir",
    fs_close:"Cerrar",
    admin_pwd_prompt:"Contraseña de administrador:",
    admin_denied:"Acceso denegado",
    no_member:"Ningún miembro",
    children_with:"Hijos con",
    filter_help:"Mantén Ctrl para seleccionar varios nombres.",
    ctrl_help:"Mantén Ctrl para seleccionar varios.",
    quick_spouse_add:"Crear un nuevo miembro",
    auto_civil:"Automático",
    civil_auto_help:"Deja en automático para deducir el estado del matrimonio/viudez.",
    photo_fallback_label:"Foto",
    edit_action:"Editar",
    overview_link:"Resumen",
    resize_title:"Redimensionar",
    result_count_suffix_one:"resultado",
    result_count_suffix_many:"resultados",
    filter_current_all:"Todos",
    no_filter_match:"Ningún miembro coincide",
    etat_civil_celibataire:"Soltero/a",
    etat_civil_marie:"Casado",
    etat_civil_mariee:"Casada",
    etat_civil_divorce:"Divorciado",
    etat_civil_divorcee:"Divorciada",
    etat_civil_veuf:"Viudo",
    etat_civil_veuve:"Viuda",
    etat_civil_separe:"Separado",
    etat_civil_separee:"Separada",
    etat_civil_decede:"Fallecido",
    etat_civil_decedee:"Fallecida",
    sex_male:"Hombre",
    sex_female:"Mujer",
    marriage_with:"Matrimonio con",
    members_lbl:"Miembros",
    select_focus_member:"Seleccionar un miembro",
    scope_all_spouses:"Árbol completo (con cónyuges)",
    scope_all_no_spouses:"Árbol completo (sin cónyuges)",
    scope_ancestors_spouses:"Ascendientes (con cónyuges)",
    scope_ancestors_no_spouses:"Ascendientes (sin cónyuges)",
    scope_descendants_spouses:"Descendientes (con cónyuges)",
    scope_descendants_no_spouses:"Descendientes (sin cónyuges)",
    scope_both_spouses:"Ascendientes y descendientes (con cónyuges)",
    scope_both_no_spouses:"Ascendientes y descendientes (sin cónyuges)",
    deceased_show_label:"Mostrar fallecidos",
    with_spouses_lbl:"Con cónyuges",
    without_spouses_lbl:"Sin cónyuges",
    help_title:"Ayuda",
    help_sec_zoom:"🔍 Zoom e impresión",
    help_q_zoom_inout:"¿Para qué sirven los botones − y +?",
    help_a_zoom_inout:"Los botones − y + permiten reducir o ampliar la vista del árbol. Cada clic multiplica el zoom por 0,8 (reducir) o 1,25 (ampliar). El zoom está limitado entre 20% y 500%.",
    help_q_zoom_normal:"¿Qué hace el botón Normal / ⟲?",
    help_a_zoom_normal:"Este botón restablece el árbol a su tamaño original (zoom 100%). Útil tras acercar o alejar para volver a la vista predeterminada.",
    help_q_print:"¿Cómo imprimo el árbol?",
    help_a_print:"Haz clic en Imprimir en la barra. Se abre el cuadro de impresión. Para un mejor resultado, elige orientación Horizontal y activa la impresión de fondos.",
    help_sec_member:"👤 Añadir / editar un miembro",
    help_q_add:"¿Cómo añado un nuevo miembro?",
    help_a_add:"Haz clic en Nuevo miembro en el panel izquierdo. Rellena al menos el nombre y guarda. Luego podrás asignarle un padre, una madre y uno o varios cónyuges.",
    help_q_edit:"¿Cómo edito un miembro existente?",
    help_a_edit:"Selecciona el miembro en el menú desplegable o haz clic en su tarjeta del árbol. El formulario se rellena automáticamente. Edita los campos y haz clic en Guardar.",
    help_q_photo:"¿Cómo añado una foto?",
    help_a_photo:"En el formulario del miembro, usa el botón de carga o introduce la ruta del archivo de imagen. Se aceptan formatos JPG, PNG y WebP.",
    help_q_spouse:"¿Cómo asocio varios cónyuges?",
    help_a_spouse:"En el formulario, mantén Ctrl al hacer clic en la lista Cónyuges para seleccionar varios. Cada relación aparecerá en el árbol con una mini-tarjeta.",
    help_q_delete:"¿Cómo elimino un miembro?",
    help_a_delete:"Selecciona el miembro y haz clic en Eliminar (🗑). Se pedirá confirmación. Al eliminar se quitan automáticamente todas las relaciones asociadas.",
    help_sec_tree:"🌳 Árbol genealógico",
    help_q_fullscreen:"¿Cómo muestro el árbol en pantalla completa?",
    help_a_fullscreen:"Haz clic en el botón Pantalla completa (⛶) en la barra. Puedes hacer zoom, imprimir o cerrar con ✕ Cerrar o la tecla Esc.",
    help_q_filter:"¿Cómo filtro el árbol por apellido?",
    help_a_filter:"Usa el panel Filtrar árbol en la columna izquierda. Mantén Ctrl para seleccionar varios nombres y haz clic en Aplicar filtro.",
    help_q_scope:"¿Qué significan Ascendientes, Descendientes, Asc.+Desc.?",
    help_a_scope:"Estos modos centran el árbol en un miembro. Ascendientes muestra sus padres y abuelos. Descendientes muestra sus hijos y nietos. Asc.+Desc. combina ambos.",
    help_q_spouses_tree:"¿Cómo muestro u oculto los cónyuges en el árbol?",
    help_a_spouses_tree:"Usa los botones Mostrar cónyuges / Ocultar cónyuges bajo los modos de vista. Los cónyuges aparecen como mini-tarjetas junto a su pareja.",
    help_sec_nav:"🗺 Navegación",
    help_q_dashboard:"¿Qué es el Panel?",
    help_a_dashboard:"El panel muestra estadísticas globales: miembros, reparto hombres/mujeres, parejas, generaciones, pirámide de edades y récords familiares.",
    help_q_calendar:"¿Para qué sirve el Calendario?",
    help_a_calendar:"El calendario muestra los próximos cumpleaños y aniversarios de boda. Los eventos del mes actual se destacan.",
    help_q_pyramid:"¿Para qué sirve la Pirámide de edades?",
    help_a_pyramid:"La pirámide muestra la distribución de miembros por grupo de edad y sexo en barras horizontales.",
    help_q_lang:"¿Cómo cambio el idioma?",
    help_a_lang:"Usa el menú de idioma en la parte superior derecha. La interfaz cambia entre francés, árabe e inglés. Pasa a modo derecha-a-izquierda para el árabe.",
    help_q_theme:"¿Cómo activo el modo oscuro?",
    help_a_theme:"Haz clic en el botón 🌙 de la barra. La aplicación cambia entre tema claro y oscuro. Tu preferencia se guarda."
  },
  en: {
    help_title:"Help — Frequently asked questions",
    help_sec_zoom:"🔍 Zoom & Printing",
    help_q_zoom_inout:"What are the − and + buttons for?",
    help_a_zoom_inout:"The − and + buttons let you shrink or enlarge the tree display. Each click multiplies the zoom by 0.8 (shrink) or 1.25 (enlarge). Zoom is limited between 20% and 500%.",
    help_q_zoom_normal:"What does the Normal / ⟲ button do?",
    help_a_zoom_normal:"This button resets the tree to its original size (100% zoom). Useful after zooming in or out to return to the default view.",
    help_q_print:"How do I print the tree?",
    help_a_print:"Click Print in the toolbar. The print dialog opens. For best results, choose Landscape orientation and enable background printing.",
    help_sec_member:"👤 Adding / editing a member",
    help_q_add:"How do I add a new member?",
    help_a_add:"Click New member in the left panel. Fill in at least the first name, then save. You can then assign a father, a mother and one or more spouses.",
    help_q_edit:"How do I edit an existing member?",
    help_a_edit:"Select the member from the dropdown or click their card in the tree. The form fills in automatically. Edit the desired fields and click Save.",
    help_q_photo:"How do I add a photo?",
    help_a_photo:"In the member form, use the upload button or enter the image file path. JPG, PNG and WebP formats are accepted.",
    help_q_spouse:"How do I link several spouses?",
    help_a_spouse:"In the form, hold Ctrl while clicking in the Spouses list to select several. Each relationship will appear in the tree with a mini-card.",
    help_q_delete:"How do I delete a member?",
    help_a_delete:"Select the member, then click Delete (🗑). A confirmation will be requested. Deleting automatically removes all associated relationships.",
    help_sec_tree:"🌳 Family tree",
    help_q_fullscreen:"How do I show the tree in fullscreen?",
    help_a_fullscreen:"Click the Fullscreen button (⛶) in the toolbar. You can zoom, print or close with ✕ Close or the Esc key.",
    help_q_filter:"How do I filter the tree by family name?",
    help_a_filter:"Use the Filter tree panel in the left column. Hold Ctrl to select several names, then click Apply filter.",
    help_q_scope:"What do Ancestors, Descendants, Anc.+Desc. mean?",
    help_a_scope:"These modes center the tree on a member. Ancestors shows their parents and grandparents. Descendants shows their children and grandchildren. Anc.+Desc. combines both.",
    help_q_spouses_tree:"How do I show or hide spouses in the tree?",
    help_a_spouses_tree:"Use the Show spouses / Hide spouses buttons below the display modes. Spouses appear as mini-cards next to their partner.",
    help_sec_nav:"🗺 Navigation",
    help_q_dashboard:"What is the Dashboard?",
    help_a_dashboard:"The dashboard shows overall statistics: members, men/women split, couples, generations, age pyramid and family records.",
    help_q_calendar:"What is the Calendar for?",
    help_a_calendar:"The calendar lists upcoming birthdays and wedding anniversaries. Events of the current month are highlighted.",
    help_q_pyramid:"What is the Age pyramid for?",
    help_a_pyramid:"The pyramid shows the distribution of members by age group and sex as horizontal bars.",
    help_q_lang:"How do I change the language?",
    help_a_lang:"Use the language dropdown at the top right. The interface switches between French, Arabic and English. It switches to right-to-left mode for Arabic.",
    help_q_theme:"How do I enable dark mode?",
    help_a_theme:"Click the 🌙 button in the toolbar. The app switches between light and dark theme. Your preference is remembered.",
    nav_dashboard:"Dashboard",
    nav_calendar:"Calendar",
    nav_print:"Print",
    nav_backup:"Backup",
    nav_licence:"License",
    licence_info_title:"View license information",
    nav_example:"Example",
    nav_export_share:"Export",
    nav_import_share:"Import",
    nav_fullscreen:"Fullscreen",
    nav_pyramid:"Pyramid",
    filter_tree:"Filter tree",
    family_tree:"Family tree",
    filter_by_name:"Filter tree by name",
    names_to_show:"Names to show in the tree",
    apply_filter:"Apply filter",
    show_all:"Show all",
    current_filter:"Current filter",
    quick_select:"Quick select",
    select_member:"Select a member",
    new_member:"New member",
    birth_dates:"Birth dates",
    modify:"Edit",
    delete:"Delete",
    unlock_birth:"Edit birth date",
    add_member:"Add a member",
    first_name:"First name",
    last_name:"Last name",
    gsm:"Phone",
    email:"Email",
    city:"City",
    country:"Country of residence", nationalities:"Nationality(ies)", add_nationality:"Add", d_nationalities:"Nationality(ies)",
    university:"University / Faculty",
    organization:"Workplace",
    city_ar:"City (Arabic)",
    country_ar:"Country (Arabic)",
    university_ar:"University (Arabic)",
    organization_ar:"Workplace (Arabic)",
    profession:"Profession",
    sex:"Sex",
    birth:"Birth",
    death:"Death",
    spouse_death:"Spouse's death",
    civil_status:"Marital status",
    father:"Father",
    mother:"Mother",
    spouses:"Spouses",
    notes:"Notes",
    member_photo:"Member photo",
    remove_photo:"Remove photo",
    save:"Save",
    new:"New",
    members_registered:"Registered members",
    overview:"Overview",
    see_all:"See all",
    members:"Members",
    alive:"Alive",
    couples:"Couples",
    generations:"Generations",
    search_ph:"Search name, profession, phone...",
    all:"All",
    deceased:"Deceased",
    men:"Men",
    women:"Women",
    export_excel:"Export Excel",
    import_excel:"Import Excel",
    th_photo:"Photo",
    th_civil:"Marital status",
    th_actions:"Actions",
    marriage_dates:"Marriage dates",
    complete_tree:"Full tree",
    ancestors:"Ancestors",
    descendants:"Descendants",
    asc_desc:"Ancestors & descendants",
    siblings:"Siblings",
    connected:"Connected",
    tip_complete:"Show the full tree",
    tip_ancestors:"Show ancestors only",
    tip_descendants:"Show descendants only",
    tip_both:"Show ancestors and descendants",
    tip_siblings:"Show siblings",
    tip_connected:"Show all connected members",
    with_spouses:"With spouses",
    without_spouses:"Without spouses",
    civil_on:"Status ON",
    civil_off:"Status OFF",
    hide_deceased:"Hide deceased",
    propose_ar:"Suggest Arabic",
    propose_fr:"Suggest French",
    first_name_ar:"First name (Arabic)",
    last_name_ar:"Last name (Arabic)",
    is_deceased:"Deceased",
    section_identity:"Identity",
    section_civil:"Marital status & dates",
    section_family:"Family",
    section_extra:"Additional information",
    profession_ar:"Profession (Arabic)",
    notes_ar:"Notes (Arabic)",
    tree_subtitle:"Interactive family tree",
    fs_title:"Family tree",
    fs_reduce:"Reduce",
    fs_enlarge:"Enlarge",
    fs_normal:"Normal size",
    fs_print:"Print",
    fs_close:"Close",
    admin_pwd_prompt:"Administrator password:",
    admin_denied:"Access denied",
    no_member:"No member",
    children_with:"Children with",
    filter_help:"Hold Ctrl to select multiple names.",
    ctrl_help:"Hold Ctrl to select several.",
    quick_spouse_add:"Create a new member",
    auto_civil:"Automatic",
    civil_auto_help:"Leave on automatic to deduce status from marriage/widowhood.",
    photo_fallback_label:"Photo",
    edit_action:"Edit",
    overview_link:"Overview",
    resize_title:"Resize",
    result_count_suffix_one:"result",
    result_count_suffix_many:"results",
    filter_current_all:"All",
    no_filter_match:"No member matches",
    etat_civil_celibataire:"Single",
    etat_civil_marie:"Married",
    etat_civil_mariee:"Married",
    etat_civil_divorce:"Divorced",
    etat_civil_divorcee:"Divorced",
    etat_civil_veuf:"Widower",
    etat_civil_veuve:"Widow",
    etat_civil_separe:"Separated",
    etat_civil_separee:"Separated",
    etat_civil_decede:"Deceased",
    etat_civil_decedee:"Deceased",
    sex_male:"Male",
    sex_female:"Female",
    marriage_with:"Marriage with",
    members_lbl:"Members",
    select_focus_member:"Select a member",
    scope_all_spouses:"Full tree (with spouses)",
    scope_all_no_spouses:"Full tree (without spouses)",
    scope_ancestors_spouses:"Ancestors (with spouses)",
    scope_ancestors_no_spouses:"Ancestors (without spouses)",
    scope_descendants_spouses:"Descendants (with spouses)",
    scope_descendants_no_spouses:"Descendants (without spouses)",
    scope_both_spouses:"Ancestors & descendants (with spouses)",
    scope_both_no_spouses:"Ancestors & descendants (without spouses)",
    deceased_show_label:"Show deceased",
    with_spouses_lbl:"With spouses",
    without_spouses_lbl:"Without spouses",
    help_title:"Help"
  },
  fr: {
    nav_dashboard:"Tableau de bord", nav_calendar:"Calendrier", nav_print:"Imprimer",
    nav_backup:"Sauvegarder",
    nav_licence:"Licence", licence_info_title:"Voir les informations de licence", nav_example:"Exemple",
    nav_export_share:"Exporter", nav_import_share:"Importer",
    nav_fullscreen:"Plein écran", nav_pyramid:"Pyramide",
    filter_tree:"Filtrer l'arbre", family_tree:"Arbre familial",
    filter_by_name:"Filtre de l'arbre par nom", names_to_show:"Noms à afficher dans l'arbre",
    apply_filter:"Appliquer le filtre", show_all:"Afficher tous", current_filter:"Filtre actuel",
    quick_select:"Sélection rapide d'un membre", select_member:"Sélectionner un membre...",
    new_member:"Nouveau membre", birth_dates:"Dates naiss.", modify:"Modifier", delete:"Supprimer",
    unlock_birth:"Modifier date de naissance",
    add_member:"Ajouter un membre", first_name:"Prénom", last_name:"Nom", gsm:"GSM",
    email:"Email", city:"Ville", country:"Pays", university:"Université / Faculté", organization:"Organisme de travail",
    city_ar:"Ville (arabe)", country_ar:"Pays (arabe)", university_ar:"Université (arabe)", organization_ar:"Organisme (arabe)",
    profession:"Profession", sex:"Sexe", birth:"Naissance", death:"Décès",
    spouse_death:"Décès conjoint(e)", civil_status:"État civil", father:"Père", mother:"Mère",
    nationalities:"Nationalité(s)", add_nationality:"Ajouter", d_nationalities:"Nationalité(s)", country:"Pays de résidence",
    spouses:"Conjoint(e)s", notes:"Notes", member_photo:"Photo du membre",
    remove_photo:"Retirer la photo", save:"Enregistrer", new:"Nouveau",
    members_registered:"Membres enregistrés", overview:"Aperçu", see_all:"Tout voir →",
    members:"Membres", alive:"Vivants", couples:"Couples", generations:"Générations",
    search_ph:"🔍 Rechercher nom, profession, GSM...",
    all:"Tous", deceased:"Décédés", men:"Hommes", women:"Femmes",
    export_excel:"Exporter Excel", import_excel:"Importer Excel",
    th_photo:"Photo", th_civil:"État civil", th_actions:"Actions",
    marriage_dates:"Dates de mariage", complete_tree:"Arbre complet",
    ancestors:"Ascendants", descendants:"Enfants et petits-enfants", asc_desc:"Asc. + Desc.",
    siblings:"Frères et sœurs",
    connected:"Arbre entier du membre",
    tip_complete:"Afficher l'arbre généalogique entier",
    tip_ancestors:"Parents, grands-parents et lignée ascendante du membre choisi",
    tip_descendants:"Enfants, petits-enfants et toute la descendance du membre choisi",
    tip_both:"Ascendants et descendants réunis autour du membre choisi",
    tip_siblings:"Frères et sœurs (mêmes parents) du membre choisi",
    tip_connected:"Famille proche du membre choisi : 3 générations d'ascendants et de descendants",
    with_spouses:"Afficher conjoints", without_spouses:"Masquer conjoints",
    civil_on:"Etat civil ON", civil_off:"Etat civil OFF", hide_deceased:"Masquer décédés",
    propose_ar:"Proposer l'arabe", propose_fr:"Proposer le français", first_name_ar:"Prénom (arabe)", last_name_ar:"Nom (arabe)",
    is_deceased:"Décédé(e)",
    section_identity:"Identité", section_civil:"État civil & dates", section_family:"Liens familiaux", section_extra:"Notes & photo",
    profession_ar:"Profession (arabe)", notes_ar:"Notes (arabe)",
    /* Clés supplémentaires */
    tree_subtitle:"Arbre généalogique",
    fs_title:"Arbre familial",
    fs_reduce:"Réduire", fs_enlarge:"Agrandir", fs_normal:"Taille normale",
    fs_print:"Imprimer", fs_close:"✕ Fermer",
    admin_pwd_prompt:"Mot de passe administrateur :", admin_denied:"Accès refusé",
    no_member:"Aucun membre enregistré.",
    children_with:"Enfants avec",
    filter_help:"Maintenez Ctrl pour sélectionner plusieurs noms.",
    ctrl_help:"Maintenez Ctrl pour sélectionner plusieurs conjoints.",
    quick_spouse_add:"Créer un nouveau membre",
    auto_civil:"— Automatique —",
    civil_auto_help:"Laisser vide pour calcul automatique selon les conjoints.",
    photo_fallback_label:"Ou chemin de la photo sur votre PC",
    edit_action:"✏ Modifier",
    overview_link:"Tout voir →",
    resize_title:"Glisser pour redimensionner",
    result_count_suffix_one:"résultat", result_count_suffix_many:"résultats",
    filter_current_all:"Tous les noms",
    no_filter_match:"Aucun membre ne correspond au filtre sélectionné.",
    etat_civil_celibataire:"Célibataire",
    etat_civil_marie:"Marié", etat_civil_mariee:"Mariée",
    etat_civil_divorce:"Divorcé", etat_civil_divorcee:"Divorcée",
    etat_civil_veuf:"Veuf", etat_civil_veuve:"Veuve",
    etat_civil_separe:"Séparé", etat_civil_separee:"Séparée",
    etat_civil_decede:"Décédé", etat_civil_decedee:"Décédée",
    sex_male:"Homme", sex_female:"Femme",
    marriage_with:"Mariage avec",
    members_lbl:"membres",
    select_focus_member:"Choisir un membre pour le focus...",
    scope_all_spouses:"Arbre complet — avec conjoints",
    scope_all_no_spouses:"Arbre complet — sans conjoints",
    scope_ancestors_spouses:"Ascendants — avec conjoints",
    scope_ancestors_no_spouses:"Ascendants — sans conjoints",
    scope_descendants_spouses:"Descendants — avec conjoints",
    scope_descendants_no_spouses:"Descendants — sans conjoints",
    scope_both_spouses:"Asc. + Desc. — avec conjoints",
    scope_both_no_spouses:"Asc. + Desc. — sans conjoints",
    deceased_show_label:"† Décédés",
    with_spouses_lbl:"avec conjoints",
    without_spouses_lbl:"sans conjoints",
    /* Aide Q/R */
    help_title:"Aide — Questions fréquentes",
    help_sec_zoom:"🔍 Zoom & Impression",
    help_q_zoom_inout:"À quoi servent les boutons − et + ?",
    help_a_zoom_inout:"Les boutons − et + permettent de réduire ou d'agrandir l'affichage de l'arbre. Chaque clic multiplie le zoom par 0,8 (réduction) ou 1,25 (agrandissement). Le zoom est limité entre 20 % et 500 %.",
    help_q_zoom_normal:"À quoi sert le bouton Normal / ⟲ ?",
    help_a_zoom_normal:"Ce bouton remet l'arbre à sa taille d'origine (zoom 100 %). Utile après avoir zoomé ou dézoomé pour retrouver l'affichage par défaut.",
    help_q_print:"Comment imprimer l'arbre ?",
    help_a_print:"Cliquez sur Imprimer dans la barre. La boîte de dialogue d'impression s'ouvre. Pour un meilleur résultat, choisissez l'orientation Paysage et activez l'impression des arrière-plans.",
    help_sec_member:"👤 Ajouter / Modifier un membre",
    help_q_add:"Comment ajouter un nouveau membre ?",
    help_a_add:"Cliquez sur Nouveau membre dans le panneau gauche. Remplissez au minimum le prénom, puis enregistrez. Vous pourrez ensuite lui associer un père, une mère et un ou plusieurs conjoints.",
    help_q_edit:"Comment modifier un membre existant ?",
    help_a_edit:"Sélectionnez le membre dans le menu déroulant ou cliquez sur sa carte dans l'arbre. Le formulaire se remplit automatiquement. Modifiez les champs souhaités et cliquez sur Enregistrer.",
    help_q_photo:"Comment ajouter une photo ?",
    help_a_photo:"Dans le formulaire du membre, utilisez le bouton de téléversement ou saisissez le chemin du fichier image. Les formats JPG, PNG et WebP sont acceptés.",
    help_q_spouse:"Comment associer plusieurs conjoints ?",
    help_a_spouse:"Dans le formulaire, maintenez Ctrl en cliquant dans la liste Conjoint(e)s pour en sélectionner plusieurs. Chaque relation apparaîtra dans l'arbre avec une mini-carte.",
    help_q_delete:"Comment supprimer un membre ?",
    help_a_delete:"Sélectionnez le membre, puis cliquez sur Supprimer (🗑). Une confirmation vous sera demandée. La suppression retire automatiquement toutes les relations associées.",
    help_sec_tree:"🌳 Arbre généalogique",
    help_q_fullscreen:"Comment afficher l'arbre en plein écran ?",
    help_a_fullscreen:"Cliquez sur le bouton Plein écran (⛶) dans la barre. Vous pouvez zoomer, imprimer ou fermer avec ✕ Fermer ou la touche Échap.",
    help_q_filter:"Comment filtrer l'arbre par nom de famille ?",
    help_a_filter:"Utilisez le panneau Filtrer l'arbre dans la colonne gauche. Maintenez Ctrl pour sélectionner plusieurs noms, puis cliquez sur Appliquer le filtre.",
    help_q_scope:"Que signifient Ascendants, Descendants, Asc.+Desc. ?",
    help_a_scope:"Ces modes centrent l'arbre sur un membre. Ascendants affiche ses parents et grands-parents. Descendants affiche ses enfants et petits-enfants. Asc.+Desc. combine les deux.",
    help_q_spouses_tree:"Comment afficher ou masquer les conjoints dans l'arbre ?",
    help_a_spouses_tree:"Utilisez les boutons Afficher conjoints / Masquer conjoints sous les modes d'affichage. Les conjoints apparaissent en mini-cartes accolées à leur partenaire.",
    help_sec_nav:"🗺 Navigation",
    help_q_dashboard:"Qu'est-ce que le Tableau de bord ?",
    help_a_dashboard:"Le tableau de bord affiche des statistiques globales : membres, répartition hommes/femmes, couples, générations, pyramide des âges et records familiaux.",
    help_q_calendar:"À quoi sert le Calendrier ?",
    help_a_calendar:"Le calendrier liste les anniversaires et anniversaires de mariage à venir. Les événements du mois en cours sont mis en avant.",
    help_q_pyramid:"À quoi sert la Pyramide des âges ?",
    help_a_pyramid:"La pyramide affiche la distribution des membres par tranche d'âge et par sexe sous forme de barres horizontales.",
    help_q_lang:"Comment changer la langue (Français / Arabe) ?",
    help_a_lang:"Cliquez sur le bouton ع (ou FR) dans la barre en haut à droite pour basculer entre le français et l'arabe. L'interface passe en mode droite-à-gauche pour l'arabe.",
    help_q_theme:"Comment activer le mode sombre ?",
    help_a_theme:"Cliquez sur le bouton 🌙 dans la barre. L'application bascule entre le thème clair et sombre. Votre préférence est mémorisée.",
  },
  ar: {
    nav_dashboard:"لوحة القيادة", nav_calendar:"التقويم", nav_print:"طباعة",
    nav_backup:"نسخ احتياطي",
    nav_licence:"الترخيص", licence_info_title:"عرض معلومات الترخيص", nav_example:"مثال",
    nav_export_share:"تصدير", nav_import_share:"استيراد",
    nav_fullscreen:"ملء الشاشة", nav_pyramid:"الهرم السكاني",
    filter_tree:"تصفية الشجرة", family_tree:"شجرة العائلة",
    filter_by_name:"تصفية الشجرة حسب اللقب", names_to_show:"الألقاب المراد عرضها في الشجرة",
    apply_filter:"تطبيق التصفية", show_all:"عرض الجميع", current_filter:"التصفية الحالية",
    quick_select:"اختيار سريع لعضو", select_member:"اختر عضواً...",
    new_member:"عضو جديد", birth_dates:"تواريخ الميلاد", modify:"تعديل", delete:"حذف",
    unlock_birth:"تعديل تاريخ الميلاد",
    add_member:"إضافة عضو", first_name:"الاسم", last_name:"اللقب", gsm:"الهاتف",
    email:"البريد الإلكتروني", city:"المدينة", country:"البلد", university:"الجامعة / الكلية", organization:"جهة العمل",
    city_ar:"المدينة (عربي)", country_ar:"البلد (عربي)", university_ar:"الجامعة (عربي)", organization_ar:"جهة العمل (عربي)",
    profession:"المهنة", sex:"الجنس", birth:"تاريخ الميلاد", death:"تاريخ الوفاة",
    spouse_death:"وفاة الزوج/ة", civil_status:"الحالة المدنية", father:"الأب", mother:"الأم",
    nationalities:"الجنسية (الجنسيات)", add_nationality:"إضافة", d_nationalities:"الجنسية", country:"بلد الإقامة",
    spouses:"الزوج/ة (الأزواج)", notes:"ملاحظات", member_photo:"صورة العضو",
    remove_photo:"إزالة الصورة", save:"حفظ", new:"جديد",
    members_registered:"الأعضاء المسجلون", overview:"نظرة عامة", see_all:"عرض الكل ←",
    members:"الأعضاء", alive:"الأحياء", couples:"الأزواج", generations:"الأجيال",
    search_ph:"🔍 ابحث بالاسم، المهنة، الهاتف...",
    all:"الكل", deceased:"المتوفون", men:"الرجال", women:"النساء",
    export_excel:"تصدير Excel", import_excel:"استيراد Excel",
    th_photo:"الصورة", th_civil:"الحالة المدنية", th_actions:"إجراءات",
    marriage_dates:"تواريخ الزواج", complete_tree:"الشجرة الكاملة",
    ancestors:"الأجداد", descendants:"الأبناء والأحفاد", asc_desc:"أجداد + أحفاد",
    siblings:"الإخوة والأخوات",
    connected:"شجرة العضو كاملة",
    tip_complete:"عرض شجرة الأنساب كاملة",
    tip_ancestors:"الآباء والأجداد وسلسلة النسب الصاعدة للعضو المختار",
    tip_descendants:"الأبناء والأحفاد وكل ذرية العضو المختار",
    tip_both:"الأجداد والأحفاد مجتمعين حول العضو المختار",
    tip_siblings:"إخوة وأخوات العضو المختار (نفس الوالدين)",
    tip_connected:"العائلة القريبة للعضو المختار: ٣ أجيال صعوداً ونزولاً",
    with_spouses:"إظهار الأزواج", without_spouses:"إخفاء الأزواج",
    civil_on:"الحالة المدنية مفعّلة", civil_off:"الحالة المدنية معطّلة",
    hide_deceased:"إخفاء المتوفين",
    propose_ar:"اقتراح العربية", propose_fr:"اقتراح الفرنسية", first_name_ar:"الاسم (عربي)", last_name_ar:"اللقب (عربي)",
    is_deceased:"متوفى/ة",
    section_identity:"الهوية", section_civil:"الحالة المدنية والتواريخ", section_family:"الروابط العائلية", section_extra:"ملاحظات وصورة",
    profession_ar:"المهنة (عربي)", notes_ar:"ملاحظات (عربي)",
    /* Clés supplémentaires */
    tree_subtitle:"شجرة الأنساب",
    fs_title:"شجرة العائلة",
    fs_reduce:"تصغير", fs_enlarge:"تكبير", fs_normal:"الحجم الأصلي",
    fs_print:"طباعة", fs_close:"✕ إغلاق",
    admin_pwd_prompt:"كلمة مرور المدير:", admin_denied:"وصول مرفوض",
    no_member:"لا يوجد عضو مسجل.",
    children_with:"أبناء مع",
    filter_help:"اضغط Ctrl لاختيار عدة ألقاب.",
    ctrl_help:"اضغط Ctrl لاختيار عدة أزواج.",
    quick_spouse_add:"إنشاء عضو جديد",
    auto_civil:"— تلقائي —",
    civil_auto_help:"اتركه فارغاً للحساب التلقائي حسب الأزواج.",
    photo_fallback_label:"أو مسار الصورة على حاسوبك",
    edit_action:"✏ تعديل",
    overview_link:"عرض الكل ←",
    resize_title:"اسحب لتغيير الحجم",
    result_count_suffix_one:"نتيجة", result_count_suffix_many:"نتائج",
    filter_current_all:"كل الألقاب",
    no_filter_match:"لا يوجد عضو يطابق التصفية المختارة.",
    etat_civil_celibataire:"أعزب/عزباء",
    etat_civil_marie:"متزوج", etat_civil_mariee:"متزوجة",
    etat_civil_divorce:"مطلق", etat_civil_divorcee:"مطلقة",
    etat_civil_veuf:"أرمل", etat_civil_veuve:"أرملة",
    etat_civil_separe:"منفصل", etat_civil_separee:"منفصلة",
    etat_civil_decede:"متوفى", etat_civil_decedee:"متوفاة",
    sex_male:"ذكر", sex_female:"أنثى",
    marriage_with:"زواج مع",
    members_lbl:"أعضاء",
    select_focus_member:"اختر عضواً للتركيز...",
    scope_all_spouses:"الشجرة الكاملة — مع الأزواج",
    scope_all_no_spouses:"الشجرة الكاملة — بدون أزواج",
    scope_ancestors_spouses:"الأجداد — مع الأزواج",
    scope_ancestors_no_spouses:"الأجداد — بدون أزواج",
    scope_descendants_spouses:"الأحفاد — مع الأزواج",
    scope_descendants_no_spouses:"الأحفاد — بدون أزواج",
    scope_both_spouses:"أجداد + أحفاد — مع الأزواج",
    scope_both_no_spouses:"أجداد + أحفاد — بدون أزواج",
    deceased_show_label:"† المتوفون",
    with_spouses_lbl:"مع الأزواج",
    without_spouses_lbl:"بدون أزواج",
    /* Aide Q/R */
    help_title:"المساعدة — الأسئلة الشائعة",
    help_sec_zoom:"🔍 التكبير والطباعة",
    help_q_zoom_inout:"ما فائدة زري − و+ ؟",
    help_a_zoom_inout:"زر − يصغّر الشجرة والزر + يكبّرها. كل نقرة تضرب التكبير في 0.8 (تصغير) أو 1.25 (تكبير). يتراوح التكبير بين 20% و500%.",
    help_q_zoom_normal:"ما فائدة زر أصلي / ⟲ ؟",
    help_a_zoom_normal:"يعيد هذا الزر الشجرة إلى حجمها الأصلي (100%). مفيد بعد التكبير أو التصغير للعودة إلى العرض الافتراضي.",
    help_q_print:"كيف أطبع الشجرة ؟",
    help_a_print:"انقر على زر الطباعة في الشريط. تفتح نافذة الطباعة. للحصول على أفضل نتيجة، اختر الاتجاه الأفقي وفعّل طباعة الخلفيات.",
    help_sec_member:"👤 إضافة / تعديل عضو",
    help_q_add:"كيف أضيف عضواً جديداً ؟",
    help_a_add:"انقر على زر عضو جديد في اللوحة اليسرى. أدخل الاسم على الأقل ثم احفظ. يمكنك بعد ذلك إضافة الأب والأم والأزواج.",
    help_q_edit:"كيف أعدّل عضواً موجوداً ؟",
    help_a_edit:"اختر العضو من القائمة المنسدلة أو انقر على بطاقته في الشجرة. يمتلئ النموذج تلقائياً. عدّل الحقول المطلوبة وانقر على حفظ.",
    help_q_photo:"كيف أضيف صورة ؟",
    help_a_photo:"في نموذج العضو، استخدم زر الرفع أو أدخل مسار الصورة على جهازك. الصيغ المقبولة: JPG وPNG وWebP.",
    help_q_spouse:"كيف أضيف أكثر من زوج/زوجة ؟",
    help_a_spouse:"في النموذج، اضغط Ctrl أثناء النقر في قائمة الأزواج لاختيار أكثر من واحد. تظهر كل علاقة في الشجرة ببطاقة صغيرة.",
    help_q_delete:"كيف أحذف عضواً ؟",
    help_a_delete:"اختر العضو ثم انقر على زر الحذف (🗑). ستُطلب منك تأكيد الحذف. تُزال تلقائياً جميع علاقات القرابة المرتبطة.",
    help_sec_tree:"🌳 شجرة العائلة",
    help_q_fullscreen:"كيف أعرض الشجرة على كامل الشاشة ؟",
    help_a_fullscreen:"انقر على زر ملء الشاشة (⛶) في الشريط. يمكنك التكبير والطباعة أو الإغلاق بالزر ✕ إغلاق أو بمفتاح Échap.",
    help_q_filter:"كيف أصفّي الشجرة حسب اللقب ؟",
    help_a_filter:"استخدم لوحة تصفية الشجرة في العمود الأيسر. اضغط Ctrl لاختيار عدة ألقاب ثم انقر على تطبيق التصفية.",
    help_q_scope:"ما معنى أجداد / أحفاد / أجداد+أحفاد ؟",
    help_a_scope:"هذه الأوضاع تمركز الشجرة على عضو محدد. الأجداد يعرض والديه وأجداده. الأحفاد يعرض أبناءه وأحفاده. أجداد+أحفاد يجمع الاثنين.",
    help_q_spouses_tree:"كيف أظهر أو أخفي الأزواج في الشجرة ؟",
    help_a_spouses_tree:"استخدم زري إظهار الأزواج / إخفاء الأزواج. يظهر الأزواج ببطاقات صغيرة ملاصقة لشريكهم.",
    help_sec_nav:"🗺 التنقل",
    help_q_dashboard:"ما هي لوحة القيادة ؟",
    help_a_dashboard:"تعرض لوحة القيادة إحصاءات عامة: الأعضاء، توزيع الذكور والإناث، الأزواج، الأجيال، هرم الأعمار والأرقام القياسية العائلية.",
    help_q_calendar:"ما فائدة التقويم ؟",
    help_a_calendar:"يعرض التقويم أعياد الميلاد وذكريات الزواج القادمة لجميع الأعضاء. تُبرز أحداث الشهر الحالي.",
    help_q_pyramid:"ما فائدة هرم الأعمار ؟",
    help_a_pyramid:"يعرض الهرم توزيع الأعضاء حسب الفئة العمرية والجنس على شكل أشرطة أفقية.",
    help_q_lang:"كيف أغيّر اللغة (فرنسية / عربية) ؟",
    help_a_lang:"انقر على الزر ع (أو FR) في الشريط العلوي للتبديل بين الفرنسية والعربية. تنتقل الواجهة تلقائياً إلى الاتجاه من اليمين لليسار في العربية.",
    help_q_theme:"كيف أفعّل الوضع الداكن ؟",
    help_a_theme:"انقر على الزر 🌙 في الشريط. تتبدل التطبيق بين المظهر الفاتح والداكن وتُحفظ تفضيلاتك.",
  }
};
var UI_I18N = {
  fr:{
    unlock_birth_title:"Saisir le mot de passe pour modifier la date de naissance", photo_path_example:"Exemple : C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Télécharger tous les membres au format Excel", import_excel_title:"Importer des membres depuis un fichier Excel",
    fs_close_title:"Fermer (Échap)", backup_title:"Créer une copie de sauvegarde de la base", demo_title:"Démonstration",
    export_share_title:"Exporter mes contributions pour les partager", import_share_title:"Importer les contributions d'un proche", more_options:"Plus d'options",
    prophet_tree_title:"Arbre du Prophète Mohamed ﷺ", language_title:"Langue", theme_title:"Basculer clair / sombre",
    admin_access:"Accès administrateur", admin_active:"Admin actif", admin_pwd_placeholder:"Mot de passe admin...", admin_pwd_incorrect:"Mot de passe incorrect.", cancel:"Annuler", confirm:"Confirmer",
    backup_confirm:"Créer une sauvegarde de la base de données maintenant ?",
    excel_import_confirm_prefix:"Importer le fichier « ", excel_import_confirm_suffix:" » ? Les membres existants ayant le même ID seront mis à jour.",
    demo_load_confirm:"Charger l'arbre de DÉMONSTRATION ?\n\n⚠️ Cela AJOUTE des membres fictifs (famille FOULEN) à votre base. Utile pour découvrir le logiciel. Vous pourrez les supprimer ensuite.",
    demo_load_success_suffix:" membres de démonstration (famille FOULEN) ajoutés.", demo_load_failed:"Échec du chargement.",
    demo_delete_confirm:"Supprimer les membres de démonstration (FOULEN, BENNANI, TRABELSI, JEBALI) ?\n\nSeuls les membres ajoutés via le bouton Exemple seront supprimés.",
    demo_delete_success_suffix:" membre(s) de démonstration supprimé(s).", demo_delete_failed:"Échec de la suppression.",
    js_error_prefix:"Erreur : ", admin_delete_prefix:"⚠️ Supprimer définitivement ", admin_delete_suffix:" membre(s) ?\n\n  • ", admin_delete_final:"\n\nCette action est irréversible.", delete_error:"Erreur lors de la suppression.", network_error:"Erreur réseau.", select_member_first:"Sélectionnez d’abord un membre dans la liste déroulante."
  },
  ar:{
    unlock_birth_title:"أدخل كلمة المرور لتعديل تاريخ الميلاد", photo_path_example:"مثال: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"تنزيل جميع الأعضاء بتنسيق Excel", import_excel_title:"استيراد الأعضاء من ملف Excel",
    fs_close_title:"إغلاق (Esc)", backup_title:"إنشاء نسخة احتياطية من قاعدة البيانات", demo_title:"عرض تجريبي",
    export_share_title:"تصدير مساهماتي لمشاركتها", import_share_title:"استيراد مساهمات أحد الأقارب", more_options:"خيارات إضافية",
    prophet_tree_title:"شجرة النبي محمد ﷺ", language_title:"اللغة", theme_title:"التبديل بين الفاتح والداكن",
    admin_access:"وصول المدير", admin_active:"المدير مفعل", admin_pwd_placeholder:"كلمة مرور المدير...", admin_pwd_incorrect:"كلمة المرور غير صحيحة.", cancel:"إلغاء", confirm:"تأكيد",
    backup_confirm:"إنشاء نسخة احتياطية من قاعدة البيانات الآن؟",
    excel_import_confirm_prefix:"استيراد الملف « ", excel_import_confirm_suffix:" » ؟ سيتم تحديث الأعضاء الموجودين الذين لديهم نفس المعرّف.",
    demo_load_confirm:"تحميل شجرة تجريبية؟\n\n⚠️ سيؤدي ذلك إلى إضافة أفراد وهميين (عائلة فولان) إلى قاعدتك. مفيد لاكتشاف البرنامج. يمكنك حذفهم لاحقًا.",
    demo_load_success_suffix:" فردًا تجريبيًا (عائلة فولان) تمت إضافتهم.", demo_load_failed:"فشل التحميل.",
    demo_delete_confirm:"حذف أفراد المثال التجريبي (فولان، بناني، الطرابلسي، الجبالي)؟\n\nسيتم حذف جميع الأفراد الذين أُضيفوا عبر زر «مثال» فقط.",
    demo_delete_success_suffix:" فرد(أفراد) من المثال التجريبي تم حذفهم.", demo_delete_failed:"فشل الحذف.",
    js_error_prefix:"خطأ : ", admin_delete_prefix:"⚠️ حذف نهائي لـ ", admin_delete_suffix:" عضو(أعضاء)؟\n\n  • ", admin_delete_final:"\n\nهذا الإجراء غير قابل للتراجع.", delete_error:"خطأ أثناء الحذف.", network_error:"خطأ في الشبكة.", select_member_first:"اختر عضواً أولاً من القائمة."
  },
  en:{
    unlock_birth_title:"Enter the password to edit the birth date", photo_path_example:"Example: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Download all members as an Excel file", import_excel_title:"Import members from an Excel file",
    fs_close_title:"Close (Esc)", backup_title:"Create a database backup", demo_title:"Demo",
    export_share_title:"Export my contributions to share them", import_share_title:"Import contributions from a relative", more_options:"More options",
    prophet_tree_title:"Prophet Muhammad ﷺ tree", language_title:"Language", theme_title:"Toggle light / dark",
    admin_access:"Administrator access", admin_active:"Admin active", admin_pwd_placeholder:"Admin password...", admin_pwd_incorrect:"Incorrect password.", cancel:"Cancel", confirm:"Confirm",
    backup_confirm:"Create a database backup now?",
    excel_import_confirm_prefix:"Import the file “", excel_import_confirm_suffix:"”? Existing members with the same ID will be updated.",
    demo_load_confirm:"Load the DEMO tree?\n\n⚠️ This ADDS fictional members (FOULEN family) to your database. Useful to explore the software. You can delete them afterwards.",
    demo_load_success_suffix:" demo members (FOULEN family) added.", demo_load_failed:"Loading failed.",
    demo_delete_confirm:"Delete all DEMO members (FOULEN, BENNANI, TRABELSI, JEBALI)?\n\nOnly members added via the demo button will be removed.",
    demo_delete_success_suffix:" demo member(s) deleted.", demo_delete_failed:"Deletion failed.",
    js_error_prefix:"Error: ", admin_delete_prefix:"⚠️ Permanently delete ", admin_delete_suffix:" member(s)?\n\n  • ", admin_delete_final:"\n\nThis action cannot be undone.", delete_error:"Error while deleting.", network_error:"Network error.", select_member_first:"Select a member first from the drop-down list."
  },
  es:{
    unlock_birth_title:"Introduzca la contraseña para modificar la fecha de nacimiento", photo_path_example:"Ejemplo: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Descargar todos los miembros en formato Excel", import_excel_title:"Importar miembros desde un archivo Excel",
    fs_close_title:"Cerrar (Esc)", backup_title:"Crear una copia de seguridad de la base de datos", demo_title:"Demostración",
    export_share_title:"Exportar mis contribuciones para compartirlas", import_share_title:"Importar las contribuciones de un familiar", more_options:"Más opciones",
    prophet_tree_title:"Árbol del Profeta Mohamed ﷺ", language_title:"Idioma", theme_title:"Cambiar claro / oscuro",
    admin_access:"Acceso de administrador", admin_active:"Admin activo", admin_pwd_placeholder:"Contraseña de administrador...", admin_pwd_incorrect:"Contraseña incorrecta.", cancel:"Cancelar", confirm:"Confirmar",
    backup_confirm:"¿Crear ahora una copia de seguridad de la base de datos?",
    excel_import_confirm_prefix:"¿Importar el archivo « ", excel_import_confirm_suffix:" »? Se actualizarán los miembros existentes con el mismo ID.",
    demo_load_confirm:"¿Cargar el árbol de DEMOSTRACIÓN?\n\n⚠️ Esto AÑADE miembros ficticios (familia FOULEN) a su base. Es útil para descubrir el programa. Puede eliminarlos después.",
    demo_load_success_suffix:" miembros de demostración (familia FOULEN) añadidos.", demo_load_failed:"Error al cargar.",
    demo_delete_confirm:"¿Eliminar los miembros de demostración (FOULEN, BENNANI, TRABELSI, JEBALI)?\n\nSolo se eliminarán los miembros añadidos mediante el botón Demo.",
    demo_delete_success_suffix:" miembro(s) de demostración eliminado(s).", demo_delete_failed:"Error al eliminar.",
    js_error_prefix:"Error: ", admin_delete_prefix:"⚠️ ¿Eliminar definitivamente ", admin_delete_suffix:" miembro(s)?\n\n  • ", admin_delete_final:"\n\nEsta acción es irreversible.", delete_error:"Error al eliminar.", network_error:"Error de red.", select_member_first:"Seleccione primero un miembro en la lista desplegable."
  },
  tr:{
    unlock_birth_title:"Doğum tarihini değiştirmek için parolayı girin", photo_path_example:"Örnek: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Tüm üyeleri Excel biçiminde indir", import_excel_title:"Excel dosyasından üye içe aktar",
    fs_close_title:"Kapat (Esc)", backup_title:"Veritabanı yedeği oluştur", demo_title:"Demo",
    export_share_title:"Katkılarımı paylaşmak için dışa aktar", import_share_title:"Bir yakının katkılarını içe aktar", more_options:"Daha fazla seçenek",
    prophet_tree_title:"Hz. Muhammed ﷺ ağacı", language_title:"Dil", theme_title:"Açık / koyu tema değiştir",
    admin_access:"Yönetici erişimi", admin_active:"Yönetici etkin", admin_pwd_placeholder:"Yönetici parolası...", admin_pwd_incorrect:"Parola yanlış.", cancel:"İptal", confirm:"Onayla",
    backup_confirm:"Veritabanı yedeği şimdi oluşturulsun mu?",
    excel_import_confirm_prefix:"« ", excel_import_confirm_suffix:" » dosyası içe aktarılsın mı? Aynı ID'ye sahip mevcut üyeler güncellenecek.",
    demo_load_confirm:"DEMO ağacı yüklensin mi?\n\n⚠️ Bu işlem veritabanınıza kurgusal üyeler (FOULEN ailesi) EKLER. Programı keşfetmek için kullanışlıdır. Daha sonra silebilirsiniz.",
    demo_load_success_suffix:" demo üyesi (FOULEN ailesi) eklendi.", demo_load_failed:"Yükleme başarısız.",
    demo_delete_confirm:"Demo üyeleri (FOULEN, BENNANI, TRABELSI, JEBALI) silinsin mi?\n\nYalnızca Demo düğmesiyle eklenen üyeler silinir.",
    demo_delete_success_suffix:" demo üyesi silindi.", demo_delete_failed:"Silme başarısız.",
    js_error_prefix:"Hata: ", admin_delete_prefix:"⚠️ Kalıcı olarak ", admin_delete_suffix:" üye silinsin mi?\n\n  • ", admin_delete_final:"\n\nBu işlem geri alınamaz.", delete_error:"Silme sırasında hata.", network_error:"Ağ hatası.", select_member_first:"Önce açılır listeden bir üye seçin."
  }
};
function tr(key){
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var dict = I18N[lang] || I18N.fr;
  var ui = UI_I18N[lang] || UI_I18N.fr;
  return (dict && dict[key]) || (ui && ui[key]) || (I18N.fr && I18N.fr[key]) || UI_I18N.fr[key] || key;
}

function applyLang(lang){
  var dict = I18N[lang] || I18N.fr;
  var isAr = lang === 'ar';
  document.documentElement.setAttribute('lang', lang);
  document.documentElement.setAttribute('dir', isAr ? 'rtl' : 'ltr');

  /* Éléments avec data-i18n */
  document.querySelectorAll('[data-i18n]').forEach(function(el){
    var key = el.getAttribute('data-i18n');
    el.textContent = tr(key);
  });
  /* Placeholders */
  document.querySelectorAll('[data-i18n-ph]').forEach(function(el){
    var key = el.getAttribute('data-i18n-ph');
    el.setAttribute('placeholder', tr(key));
  });
  /* Infobulles (tooltips) */
  document.querySelectorAll('[data-i18n-title]').forEach(function(el){
    var key = el.getAttribute('data-i18n-title');
    el.setAttribute('title', tr(key));
  });
  /* Noms bilingues */
  document.querySelectorAll('.bi-name').forEach(function(el){
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    var attr = lng==='ar' ? 'data-ar' : (lng==='en' ? 'data-en' : (lng==='es' ? 'data-es' : (lng==='tr' ? 'data-tr' : 'data-fr')));
    var v = el.getAttribute(attr) || el.getAttribute('data-fr');
    if (v) el.textContent = v;
  });
  /* Boutons toolbar avec data-fr/data-ar (ex: bouton Exemple) */
  var _attr = isAr ? 'data-ar' : (lang==='en' ? 'data-en' : (lang==='es' ? 'data-es' : (lang==='tr' ? 'data-tr' : 'data-fr')));
  document.querySelectorAll('[data-fr]:not(.bi-name)').forEach(function(el){
    var v = el.getAttribute(_attr) || el.getAttribute('data-fr');
    if (v) el.textContent = v;
  });
  /* Options du filtre par nom (label arabe, valeur inchangée) — robuste */
  var NAME_AR = {
    "AYARI":"العياري","BCHIR":"بشير","BEN AMOR":"بن عمر","BEN AMAR":"بن عمر",
    "DAHANI":"دهاني","DRIDI":"الدريدي","GHEDAMSI":"الغدامسي","LARNAOUT":"الأرناؤوط",
    "TRABELSI":"الطرابلسي","ROUACHED":"رواشد","TRIAA":"تريعة","NEITRAHOU":"نايت راحو",
    "BEN AMOR ":"بن عمر"
  };
  document.querySelectorAll('select[name="nom"] option').forEach(function(el){
    var fr = el.getAttribute('data-fr') || el.value || el.textContent;
    var ar = el.getAttribute('data-ar') || NAME_AR[(fr||'').trim().toUpperCase()] || fr;
    el.textContent = isAr ? ar : fr;
  });

  /* Sélecteur de langue : refléter la langue courante */
  var ls = document.getElementById('lang-select');
  if (ls) ls.value = lang;
  var lb = document.getElementById('lang-btn');
  if (lb) {
    var langs = ['fr','ar','en','es','tr'];
    var labels = {fr:'FR', ar:'ع', en:'EN', es:'ES', tr:'TR'};
    var i = langs.indexOf(lang);
    var nxt = langs[(i + 1) % langs.length];
    lb.textContent = labels[nxt];
    lb.title = tr('language_title');
  }

  /* Contenu modale aide (data-i18n sur les éléments internes) */
  document.querySelectorAll('#help-modal [data-i18n]').forEach(function(el){
    var key = el.getAttribute('data-i18n');
    el.textContent = tr(key);
  });

  /* Summaries aide : data-i18n-summary → ne remplace que le texte, garde l'émoji */
  document.querySelectorAll('#help-modal-body summary[data-i18n-summary]').forEach(function(el){
    var key = el.getAttribute('data-i18n-summary');
    if (!dict[key]) return;
    // Extraire l'émoji (1er char non-espace) et remplacer le reste
    var full = el.textContent.trim();
    var emojiMatch = full.match(/^([^\\w\\u0600-\\u06FF\\u00C0-\\u024F\\s][\\/\\s]*)+/);
    var prefix = emojiMatch ? emojiMatch[1].trimEnd() : '';
    el.textContent = prefix + '  ' + dict[key];
  });

  /* Bouton fermer de la modale aide */
  var hcBtn = document.querySelector('#help-modal-header .help-close-btn');
  if (hcBtn) hcBtn.innerHTML = '✕ <span>' + tr('fs_close') + '</span>';

  /* Sous-titre header */
  var hv = document.querySelector('.header-version');
  if (hv) {
    var verMatch = hv.textContent.match(/V?[\\d.]+/i);
    var ver = verMatch ? verMatch[0] : '';
    hv.textContent = tr('tree_subtitle') + ' · MNG e-Familia ' + ver + ' — © 2026';
  }

  /* Overlay plein écran */
  var fsTitle = document.getElementById('fs-title');
  if (fsTitle) {
    var badge = document.getElementById('fs-scope-badge');
    var badgeHtml = badge ? badge.outerHTML : '';
    fsTitle.innerHTML = tr('fs_title') + badgeHtml;
  }
  var fsBtns = document.querySelectorAll('#fs-toolbar button');
  if (fsBtns.length >= 5) {
    fsBtns[0].title = tr('fs_reduce');
    fsBtns[1].title = tr('fs_enlarge');
    fsBtns[2].textContent = tr('fs_normal');
    fsBtns[2].title = tr('fs_normal');
    fsBtns[3].textContent = tr('fs_print');
    fsBtns[4].innerHTML = '✕ ' + tr('fs_close');
    fsBtns[4].title = tr('fs_close_title');
  }

  /* Compteur de résultats */
  var counter = document.getElementById('result-count');
  if (counter && isAr) {
    var n = parseInt(counter.textContent) || 0;
    counter.textContent = n + ' ' + (n <= 1 ? 'نتيجة' : 'نتائج');
  }

  /* Sélect état civil : remapper les valeurs affichées */
  var _cm = {
    'Célibataire': {ar:'أعزب/عزباء', en:'Single',    es:'Soltero/a',  tr:'Bekâr'},
    'Marié':       {ar:'متزوج',       en:'Married',   es:'Casado',     tr:'Evli'},
    'Mariée':      {ar:'متزوجة',      en:'Married',   es:'Casada',     tr:'Evli'},
    'Divorcé':     {ar:'مطلق',        en:'Divorced',  es:'Divorciado', tr:'Boşanmış'},
    'Divorcée':    {ar:'مطلقة',       en:'Divorced',  es:'Divorciada', tr:'Boşanmış'},
    'Veuf':        {ar:'أرمل',        en:'Widower',   es:'Viudo',      tr:'Dul'},
    'Veuve':       {ar:'أرملة',       en:'Widow',     es:'Viuda',      tr:'Dul'},
    'Séparé':      {ar:'منفصل',       en:'Separated', es:'Separado',   tr:'Ayrı'},
    'Séparée':     {ar:'منفصلة',      en:'Separated', es:'Separada',   tr:'Ayrı'},
    'Décédé':      {ar:'متوفى',       en:'Deceased',  es:'Fallecido',  tr:'Vefat etmiş'},
    'Décédée':     {ar:'متوفاة',      en:'Deceased',  es:'Fallecida',  tr:'Vefat etmiş'},
  };
  var _autoLabel = {fr:'— automatique —',ar:'— تلقائي —',en:'— automatic —',es:'— automático —',tr:'— otomatik —'};
  document.querySelectorAll('select[name="etat_civil"] option').forEach(function(opt){
    if (!opt.value) {
      opt.textContent = _autoLabel[lang] || '— automatique —';
    } else if (_cm[opt.value]) {
      opt.textContent = (lang==='fr') ? opt.value : (_cm[opt.value][lang] || opt.value);
    }
  });

  /* Labels d'aide (field-help, filter-help) avec data-i18n-help */
  document.querySelectorAll('[data-i18n-help]').forEach(function(el){
    var key = el.getAttribute('data-i18n-help');
    el.textContent = tr(key);
  });

  /* Options Sexe */
  document.querySelectorAll('[data-i18n-opt]').forEach(function(el){
    var key = el.getAttribute('data-i18n-opt');
    el.textContent = tr(key);
  });

  /* Labels "Mariage avec X" */
  document.querySelectorAll('.marriage-with-label').forEach(function(el){
    el.textContent = isAr ? 'زواج مع' : 'Mariage avec';
  });

  /* Civil status badge value (affiche "Marié", "Veuf", etc.) */
  var csBadge = document.querySelector('.civil-status-badge');
  if (csBadge && isAr) {
    var strong = csBadge.querySelector('strong');
    if (strong) strong.textContent = dict['civil_status'] || 'الحالة المدنية';
  }

  /* Séparateur ":" après "Filtre actuel" */
  document.querySelectorAll('.filter-sep').forEach(function(el){
    el.textContent = isAr ? ' : ' : ' : ';
  });

  /* Badge décédés dans le h2 : "† N décédé(s)" */
  document.querySelectorAll('[data-i18n-deceased-nb]').forEach(function(el){
    var nb = parseInt(el.getAttribute('data-i18n-deceased-nb')) || 0;
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    el.textContent = lng==='ar'
      ? ('† ' + nb + ' متوف' + (nb > 1 ? 'ون' : ''))
      : (lng==='en'
         ? ('† ' + nb + ' deceased')
         : ('† ' + nb + ' décédé' + (nb > 1 ? 's' : '')));
  });

  /* Bouton toggle décédés : "† Décédés (N)" */
  document.querySelectorAll('[data-i18n-deceased-count]').forEach(function(el){
    var nb = el.getAttribute('data-i18n-deceased-count');
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    el.textContent = lng==='ar' ? ('† المتوفون (' + nb + ')')
                   : (lng==='en' ? ('† Deceased (' + nb + ')')
                   : (lng==='es' ? ('† Fallecidos (' + nb + ')')
                   : (lng==='tr' ? ('† Vefat edenler (' + nb + ')')
                   : ('† Décédés (' + nb + ')'))));
  });

  /* current-tree-mode badge */
  var modeEl = document.querySelector('.current-tree-mode');
  if (modeEl) {
    var scope = modeEl.getAttribute('data-scope') || 'all';
    var withSp = modeEl.getAttribute('data-spouses') === '1';
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    var scopeMap = {
      all:         lng==='ar' ? 'الشجرة الكاملة' : (lng==='en' ? 'Full tree'     : (lng==='es' ? 'Árbol completo'      : (lng==='tr' ? 'Tüm ağaç'           : 'Arbre complet'))),
      ancestors:   lng==='ar' ? 'الأجداد'         : (lng==='en' ? 'Ancestors'     : (lng==='es' ? 'Ascendientes'        : (lng==='tr' ? 'Atalar'             : 'Ascendants'))),
      descendants: lng==='ar' ? 'الأحفاد'         : (lng==='en' ? 'Descendants'   : (lng==='es' ? 'Descendientes'       : (lng==='tr' ? 'Soyundan gelenler'  : 'Descendants'))),
      both:        lng==='ar' ? 'أجداد + أحفاد'   : (lng==='en' ? 'Anc. + Desc.'  : (lng==='es' ? 'Asc. + Desc.'        : (lng==='tr' ? 'Ata + Soy'          : 'Asc. + Desc.'))),
      siblings:    lng==='ar' ? 'الإخوة والأخوات' : (lng==='en' ? 'Siblings'      : (lng==='es' ? 'Hermanos'            : (lng==='tr' ? 'Kardeşler'          : 'Frères et sœurs'))),
      connected:   lng==='ar' ? 'شجرة العضو كاملة' : (lng==='en' ? "Member's full tree" : (lng==='es' ? 'Árbol completo del miembro' : (lng==='tr' ? 'Üyenin tüm ağacı'   : 'Arbre entier du membre'))),
    };
    var spousesTxt = withSp
      ? (lng==='ar' ? 'مع الأزواج' : (lng==='en' ? 'with spouses'    : (lng==='es' ? 'con cónyuges' : (lng==='tr' ? 'eşlerle'    : 'avec conjoints'))))
      : (lng==='ar' ? 'بدون أزواج' : (lng==='en' ? 'without spouses' : (lng==='es' ? 'sin cónyuges' : (lng==='tr' ? 'eşsiz'      : 'sans conjoints'))));
    /* Conserver le nom du membre focus si présent (après " — ") */
    var existing = modeEl.textContent;
    var focusPart = '';
    var dashIdx = existing.indexOf(' — ');
    if (dashIdx !== -1) {
      var afterDash = existing.slice(dashIdx + 3);
      /* Si c'est "avec/sans conjoints" ou traduction, ne pas conserver */
      var spouseWords = ['avec conjoints','sans conjoints','مع الأزواج','بدون أزواج','with spouses','without spouses','con cónyuges','sin cónyuges','eşlerle','eşsiz'];
      var isSpouseWord = spouseWords.some(function(w){ return afterDash.trim() === w; });
      if (!isSpouseWord) {
        var secondDash = afterDash.indexOf(' — ');
        var memberName = secondDash !== -1 ? afterDash.slice(0, secondDash) : afterDash;
        focusPart = ' — ' + memberName.trim();
      }
    }
    modeEl.textContent = (scopeMap[scope] || scopeMap['all']) + focusPart + ' — ' + spousesTxt;
  }

  /* Texte "Enfants avec X" dans l'arbre */
  document.querySelectorAll('.children-group-label').forEach(function(el){
    var allPrefixes = ['Enfants avec','Children with','أبناء مع','Hijos con','Şu eşten çocuklar:'];
    var newPrefix = (I18N[lng] && I18N[lng].children_with) || 'Enfants avec';
    var text = el.textContent;
    for (var i = 0; i < allPrefixes.length; i++) {
      var p = allPrefixes[i];
      if (text.indexOf(p) === 0) {
        text = newPrefix + text.slice(p.length);
        break;
      }
    }
    el.textContent = text;
  });

  /* Option par défaut du sélecteur focus arbre */
  var focusSel = document.getElementById('tree-focus-selector');
  if (focusSel && focusSel.options.length > 0 && !focusSel.options[0].value) {
    var lngF = document.documentElement.getAttribute('lang') || 'fr';
    focusSel.options[0].textContent = lngF==='ar' ? 'اختر عضواً للتركيز...' : (lngF==='en' ? 'Select a member...' : (lngF==='es' ? 'Seleccionar un miembro...' : (lngF==='tr' ? 'Bir üye seçin...' : 'Sélectionner un membre...')));
  }

  /* Option par défaut du sélecteur rapide */
  var memberSel = document.getElementById('member-selector');
  if (memberSel && memberSel.options.length > 0 && !memberSel.options[0].value) {
    var lngM = document.documentElement.getAttribute('lang') || 'fr';
    memberSel.options[0].textContent = lngM==='ar' ? 'اختر عضواً...' : (lngM==='en' ? 'Select a member...' : (lngM==='es' ? 'Seleccionar un miembro...' : (lngM==='tr' ? 'Bir üye seçin...' : 'Sélectionner un membre...')));
  }

  /* Options génériques avec data-i18n */
  document.querySelectorAll('option[data-i18n]').forEach(function(opt){
    var key = opt.getAttribute('data-i18n');
    if (dict[key]) opt.textContent = dict[key];
  });

  /* Options membres bilingues : data-fr / data-ar / data-en */
  document.querySelectorAll('option[data-fr][data-ar]').forEach(function(opt){
    var lngO = document.documentElement.getAttribute('lang') || 'fr';
    var a = lngO==='ar' ? opt.getAttribute('data-ar')
          : (lngO==='en' ? (opt.getAttribute('data-en') || opt.getAttribute('data-fr'))
          : opt.getAttribute('data-fr'));
    opt.textContent = a;
  });
}
function toggleLang(){
  // Cycle entre les langues disponibles
  var langs = ['fr','ar','en','es','tr'];
  var cur = document.documentElement.getAttribute('lang') || 'fr';
  var i = langs.indexOf(cur);
  var next = langs[(i + 1) % langs.length];
  try { localStorage.setItem('mng_lang', next); } catch(e){}
  applyLang(next);
}
function setLang(lang){
  if(!lang) return;
  try { localStorage.setItem('mng_lang', lang); } catch(e){}
  applyLang(lang);
}
(function(){
  var saved = 'fr';
  try { saved = localStorage.getItem('mng_lang') || 'fr'; } catch(e){}
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function(){ applyLang(saved); });
  } else {
    applyLang(saved);
  }
})();


/* ── Nationalités : widget multi-valeur ── */
function _natSync() {
  var container = document.getElementById('nat-container');
  var hidden = document.getElementById('nat-hidden');
  if (!container || !hidden) return;
  var tags = container.querySelectorAll('.nat-tag');
  var vals = [];
  tags.forEach(function(t){ var v = t.getAttribute('data-val'); if(v) vals.push(v); });
  hidden.value = vals.join(',');
}
function removeNat(btn) {
  var tag = btn.closest('.nat-tag');
  if (tag) { tag.remove(); _natSync(); }
}
/* Liste des nationalités par langue (injectée par le serveur). */
var NAT_LABELS = NAT_LABELS_PLACEHOLDER;

function _natAddTag(val) {
  val = (val || '').trim();
  if (!val) return;
  var container = document.getElementById('nat-container');
  if (!container) return;
  var existing = container.querySelectorAll('.nat-tag');
  for (var i=0; i<existing.length; i++) {
    if (existing[i].getAttribute('data-val') === val) return; // doublon
  }
  var span = document.createElement('span');
  span.className = 'nat-tag';
  span.setAttribute('data-val', val);
  span.style.cssText = 'display:inline-flex;align-items:center;gap:4px;padding:3px 8px;background:var(--blue-50,#eff6ff);border:1px solid var(--blue-200,#bfdbfe);border-radius:12px;font-size:12px;';
  span.innerHTML = val + '<button type="button" onclick="removeNat(this)" style="border:0;background:transparent;cursor:pointer;color:#6b7280;font-size:14px;line-height:1;padding:0 2px;">×</button>';
  var addBtn = container.querySelector('button[onclick="addNationalite()"]');
  container.insertBefore(span, addBtn);
  _natSync();
}

function addNationalite() {
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var isAr = lang === 'ar';
  var label  = {fr:'Nationalité', ar:'الجنسية', en:'Nationality', es:'Nacionalidad', tr:'Uyruk'}[lang] || 'Nationalité';
  var addLbl = {fr:'Ajouter', ar:'إضافة', en:'Add', es:'Agregar', tr:'Ekle'}[lang] || 'Ajouter';
  var cancelLbl = {fr:'Annuler', ar:'إلغاء', en:'Cancel', es:'Cancelar', tr:'İptal'}[lang] || 'Annuler';
  var ph = {fr:'Choisir ou saisir…', ar:'اختر أو اكتب…', en:'Choose or type…', es:'Elegir o escribir…', tr:'Seçin veya yazın…'}[lang] || 'Choisir ou saisir…';

  // Options dans la langue courante (repli FR), dédoublonnées et triées.
  var opts = (NAT_LABELS && NAT_LABELS[lang]) ? NAT_LABELS[lang] : (NAT_LABELS ? NAT_LABELS.fr : []);

  // Construire la modale.
  var ov = document.createElement('div');
  ov.className = 'del-overlay show';
  ov.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,.45);display:flex;align-items:center;justify-content:center;z-index:9999;';
  var optsHtml = '';
  for (var i=0; i<opts.length; i++) {
    var o = String(opts[i]).replace(/"/g,'&quot;');
    optsHtml += '<option value="' + o + '"></option>';
  }
  ov.innerHTML =
    '<div role="dialog" aria-modal="true" dir="' + (isAr?'rtl':'ltr') + '" style="background:#fff;border-radius:14px;padding:22px;max-width:340px;width:90%;box-shadow:0 12px 40px rgba(15,23,42,.25);">'
    + '<div style="font-size:15px;font-weight:700;color:#1e3a5f;margin-bottom:12px;">🌍 ' + label + '</div>'
    + '<input id="nat-input-modal" list="nat-datalist-modal" placeholder="' + ph + '" autocomplete="off" '
    + 'style="width:100%;padding:9px 11px;border:1px solid #cbd5e1;border-radius:9px;font-size:14px;box-sizing:border-box;' + (isAr?'text-align:right;':'') + '">'
    + '<datalist id="nat-datalist-modal">' + optsHtml + '</datalist>'
    + '<div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px;">'
    + '<button type="button" id="nat-cancel-modal" style="padding:8px 14px;border:1px solid #cbd5e1;background:#f1f5f9;border-radius:8px;cursor:pointer;font-size:13px;">' + cancelLbl + '</button>'
    + '<button type="button" id="nat-ok-modal" style="padding:8px 14px;border:0;background:#2563eb;color:#fff;border-radius:8px;cursor:pointer;font-size:13px;font-weight:600;">' + addLbl + '</button>'
    + '</div></div>';
  document.body.appendChild(ov);

  var input = document.getElementById('nat-input-modal');
  if (input) input.focus();

  function close() { if (ov && ov.parentNode) ov.parentNode.removeChild(ov); }
  function confirm() {
    var v = input ? input.value.trim() : '';
    if (v) _natAddTag(v);
    close();
  }
  ov.addEventListener('click', function(e){ if (e.target === ov) close(); });
  document.getElementById('nat-cancel-modal').addEventListener('click', close);
  document.getElementById('nat-ok-modal').addEventListener('click', confirm);
  if (input) input.addEventListener('keydown', function(e){
    if (e.key === 'Enter') { e.preventDefault(); confirm(); }
    else if (e.key === 'Escape') { close(); }
  });
}

/* Proposer une translittération arabe (modifiable) pour les champs du formulaire */
function proposeArabic(){
  var form = document.querySelector('form[action^="/update/"], form[action^="/add"]');
  if (!form) return;
  function val(n){ var e=form.querySelector('[name="'+n+'"]'); return e?e.value:''; }
  function setIfEmpty(n,v){ var e=form.querySelector('[name="'+n+'"]'); if(e && !e.value.trim() && v) e.value=v; }
  var q = new URLSearchParams();
  q.set('prenom', val('prenom'));
  q.set('nom', val('nom'));
  q.set('profession', val('profession'));
  q.set('notes', val('notes'));
  q.set('ville', val('ville'));
  q.set('pays', val('pays'));
  q.set('nationalites', val('nationalites'));   // depuis le champ caché du widget
  fetch('/translit?' + q.toString())
    .then(function(r){ return r.json(); })
    .then(function(d){
      setIfEmpty('prenom_ar', d.prenom_ar);
      setIfEmpty('nom_ar', d.nom_ar);
      setIfEmpty('profession_ar', d.profession_ar);
      setIfEmpty('notes_ar', d.notes_ar);
      setIfEmpty('ville_ar', d.ville_ar);
      setIfEmpty('pays_ar', d.pays_ar);
      // Nationalités : remplacer les tags par leur forme arabe.
      _natReplaceAll(d.nationalites_ar);
    })
    .catch(function(e){ console.error('translit', e); });
}

/* Proposer une translittération française (modifiable) depuis les champs arabes */
function proposeFrench(){
  var form = document.querySelector('form[action^="/update/"], form[action^="/add"]');
  if (!form) return;
  function val(n){ var e=form.querySelector('[name="'+n+'"]'); return e?e.value:''; }
  function setIfEmpty(n,v){ var e=form.querySelector('[name="'+n+'"]'); if(e && !e.value.trim() && v) e.value=v; }
  function setSelectIfEmpty(n,v){
    var e=form.querySelector('[name="'+n+'"]');
    if(e && e.tagName==='SELECT' && !e.value && v){
      for(var i=0;i<e.options.length;i++){ if(e.options[i].value===v){ e.selectedIndex=i; break; } }
    }
  }
  var q = new URLSearchParams();
  q.set('prenom_ar', val('prenom_ar'));
  q.set('nom_ar', val('nom_ar'));
  q.set('profession_ar', val('profession_ar'));
  q.set('notes_ar', val('notes_ar'));
  q.set('ville_ar', val('ville_ar'));
  q.set('pays_ar', val('pays_ar'));
  q.set('nationalites', val('nationalites'));   // formes actuelles (souvent arabes)
  fetch('/translit-fr?' + q.toString())
    .then(function(r){ return r.json(); })
    .then(function(d){
      setIfEmpty('prenom', d.prenom);
      setIfEmpty('nom', d.nom);
      setIfEmpty('profession', d.profession);
      setIfEmpty('notes', d.notes);
      setIfEmpty('ville', d.ville);
      setSelectIfEmpty('pays', d.pays);         // « pays » est une liste déroulante
      // Nationalités : remplacer les tags par leur forme française.
      _natReplaceAll(d.nationalites_fr);
    })
    .catch(function(e){ console.error('translit-fr', e); });
}

/* Remplace tous les tags de nationalité par la liste fournie (CSV). */
function _natReplaceAll(csv){
  var container = document.getElementById('nat-container');
  if (!container || csv === undefined || csv === null) return;
  var newVals = String(csv).split(',').map(function(s){ return s.trim(); }).filter(Boolean);
  if (!newVals.length) return;
  // Retirer les tags existants (conserver le bouton + Ajouter).
  container.querySelectorAll('.nat-tag').forEach(function(t){ t.remove(); });
  newVals.forEach(function(v){ _natAddTag(v); });
}

/* ── Création rapide d'un nouveau membre comme conjoint ── */
function openQuickSpouse(){
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var isAr = lang === 'ar';
  var L = {
    fr:{title:'Nouveau membre (conjoint)', fn:'Prénom', ln:'Nom', fnAr:'Prénom (arabe)', lnAr:'Nom (arabe)',
        sex:'Sexe', male:'Homme', female:'Femme', none:'—', cancel:'Annuler', create:'Créer et ajouter',
        need:'Veuillez saisir au moins un prénom ou un nom.', err:'Erreur lors de la création.'},
    ar:{title:'عضو جديد (زوج/ة)', fn:'الاسم', ln:'اللقب', fnAr:'الاسم (عربي)', lnAr:'اللقب (عربي)',
        sex:'الجنس', male:'ذكر', female:'أنثى', none:'—', cancel:'إلغاء', create:'إنشاء وإضافة',
        need:'يرجى إدخال الاسم أو اللقب على الأقل.', err:'خطأ أثناء الإنشاء.'},
    en:{title:'New member (spouse)', fn:'First name', ln:'Last name', fnAr:'First name (Arabic)', lnAr:'Last name (Arabic)',
        sex:'Sex', male:'Male', female:'Female', none:'—', cancel:'Cancel', create:'Create and add',
        need:'Please enter at least a first or last name.', err:'Error while creating.'},
    es:{title:'Nuevo miembro (cónyuge)', fn:'Nombre', ln:'Apellido', fnAr:'Nombre (árabe)', lnAr:'Apellido (árabe)',
        sex:'Sexo', male:'Hombre', female:'Mujer', none:'—', cancel:'Cancelar', create:'Crear y añadir',
        need:'Introduzca al menos un nombre o apellido.', err:'Error al crear.'},
    tr:{title:'Yeni üye (eş)', fn:'Ad', ln:'Soyad', fnAr:'Ad (Arapça)', lnAr:'Soyad (Arapça)',
        sex:'Cinsiyet', male:'Erkek', female:'Kadın', none:'—', cancel:'İptal', create:'Oluştur ve ekle',
        need:'Lütfen en az bir ad veya soyad girin.', err:'Oluşturma hatası.'}
  };
  var t = L[lang] || L.fr;

  var ov = document.createElement('div');
  ov.className = 'qs-overlay';
  ov.innerHTML =
    '<div class="qs-modal" role="dialog" aria-modal="true" dir="' + (isAr?'rtl':'ltr') + '">'
    + '<h3>👤 ' + t.title + '</h3>'
    + '<div class="qs-row">'
    +   '<div><label>' + t.fn + '</label><input id="qs-prenom" autocomplete="off"></div>'
    +   '<div><label>' + t.ln + '</label><input id="qs-nom" autocomplete="off"></div>'
    + '</div>'
    + '<div class="qs-row">'
    +   '<div><label>' + t.fnAr + '</label><input id="qs-prenom-ar" dir="rtl" autocomplete="off"></div>'
    +   '<div><label>' + t.lnAr + '</label><input id="qs-nom-ar" dir="rtl" autocomplete="off"></div>'
    + '</div>'
    + '<label>' + t.sex + '</label>'
    + '<select id="qs-sexe">'
    +   '<option value="">' + t.none + '</option>'
    +   '<option value="Homme">' + t.male + '</option>'
    +   '<option value="Femme">' + t.female + '</option>'
    + '</select>'
    + '<div class="qs-err" id="qs-err"></div>'
    + '<div class="qs-actions">'
    +   '<button type="button" class="qs-cancel" id="qs-cancel">' + t.cancel + '</button>'
    +   '<button type="button" class="qs-ok" id="qs-ok">' + t.create + '</button>'
    + '</div>'
    + '</div>';
  document.body.appendChild(ov);

  var pIn = document.getElementById('qs-prenom');
  if (pIn) pIn.focus();

  function close(){ if (ov && ov.parentNode) ov.parentNode.removeChild(ov); }
  ov.addEventListener('click', function(e){ if (e.target === ov) close(); });
  document.getElementById('qs-cancel').addEventListener('click', close);

  var okBtn = document.getElementById('qs-ok');
  okBtn.addEventListener('click', function(){
    var errEl = document.getElementById('qs-err');
    errEl.textContent = '';
    var body = {
      prenom: document.getElementById('qs-prenom').value.trim(),
      nom: document.getElementById('qs-nom').value.trim(),
      prenom_ar: document.getElementById('qs-prenom-ar').value.trim(),
      nom_ar: document.getElementById('qs-nom-ar').value.trim(),
      sexe: document.getElementById('qs-sexe').value
    };
    if (!body.prenom && !body.nom){ errEl.textContent = t.need; return; }
    okBtn.disabled = true;
    fetch('/add-quick-spouse', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body)
    }).then(function(r){ return r.json(); })
      .then(function(d){
        if (!d || !d.ok){ errEl.textContent = (d && d.error) ? d.error : t.err; okBtn.disabled = false; return; }
        var sel = document.querySelector('.spouses-select');
        if (sel){
          var opt = document.createElement('option');
          opt.className = 'spouse-option';
          opt.value = d.id;
          opt.setAttribute('data-fr', d.name_fr + ' — ID ' + d.id);
          opt.setAttribute('data-ar', d.name_ar + ' — ID ' + d.id);
          var curLang = document.documentElement.getAttribute('lang') || 'fr';
          opt.textContent = (curLang === 'ar' ? d.name_ar : d.name_fr) + ' — ID ' + d.id;
          opt.selected = true;            // sélectionner automatiquement le nouveau conjoint
          sel.appendChild(opt);
          // Rafraîchir les dates de mariage si la fonction existe.
          if (typeof refreshMarriageDates === 'function'){ try { refreshMarriageDates(); } catch(e){} }
        }
        close();
      })
      .catch(function(e){ console.error('quick-spouse', e); errEl.textContent = t.err; okBtn.disabled = false; });
  });

  // Entrée = valider, Échap = fermer
  ov.addEventListener('keydown', function(e){
    if (e.key === 'Enter'){ e.preventDefault(); okBtn.click(); }
    else if (e.key === 'Escape'){ close(); }
  });
}

/* Boîte de confirmation de suppression stylée (dans la page) */
function askDeleteMember(id){
  var ov = document.getElementById('del-overlay');
  if(!ov){
    ov = document.createElement('div');
    ov.id = 'del-overlay';
    ov.className = 'del-overlay';
    var isAr = document.documentElement.getAttribute('lang') === 'ar';
    ov.innerHTML =
      '<div class="del-modal" role="dialog" aria-modal="true">'
      + '<div class="del-ic">🗑</div>'
      + '<div class="del-title" data-del-title>' + (isAr ? 'حذف هذا العضو؟' : 'Supprimer ce membre ?') + '</div>'
      + '<div class="del-text" data-del-text>' + (isAr ? 'لا يمكن التراجع عن هذا الإجراء.' : 'Cette action est irréversible.') + '</div>'
      + '<div class="del-actions">'
      + '<button type="button" class="del-cancel" onclick="closeDeleteMember()">' + (isAr ? 'إلغاء' : 'Annuler') + '</button>'
      + '<a class="del-confirm" id="del-confirm-link" href="#">' + (isAr ? 'حذف' : 'Supprimer') + '</a>'
      + '</div></div>';
    document.body.appendChild(ov);
    ov.addEventListener('click', function(e){ if(e.target===ov) closeDeleteMember(); });
  }
  document.getElementById('del-confirm-link').setAttribute('href', '/delete/' + id);
  ov.classList.add('show');
}
function closeDeleteMember(){
  var ov = document.getElementById('del-overlay');
  if(ov) ov.classList.remove('show');
}

function selectMemberForEdit(memberId) {
  var btnMod = document.getElementById('btn-modifier');
  var btnDel = document.getElementById('btn-supprimer');
  if (btnMod) btnMod.disabled = !memberId;
  if (btnDel) btnDel.disabled = !memberId;
  if (!memberId) return;
  // Charger directement le formulaire de modification du membre choisi,
  // en conservant le filtre par nom et le mode d'affichage courants.
  const p = new URLSearchParams(window.location.search);
  const qs = [];
  (p.getAll('nom') || []).forEach(n => qs.push('nom=' + encodeURIComponent(n)));
  const view = p.get('view'); if (view) qs.push('view=' + encodeURIComponent(view));
  window.location.href = '/edit-form/' + memberId;
}
function goEditMember(memberId) {
  if (!memberId) {
    alert(tr('select_member_first'));
    return;
  }
  window.location.href = '/edit-form/' + memberId;
}
function goNewMember(e) {
  if (e) e.preventDefault();
  window.location.href = '/add-form';
}
function selectTreeFocusMember(memberId) {
  const p = new URLSearchParams(window.location.search);
  p.set('view','html');
  p.delete('nom');               // focus et filtre par nom sont exclusifs
  if (memberId) {
    // Filtrer l'arbre sur la famille du membre choisi (ascendants + descendants)
    p.set('focus', memberId);
    // Garder le scope courant si déjà filtré, sinon passer en 'both'
    if (!p.get('scope') || p.get('scope') === 'all') {
      p.set('scope','both');
    }
  } else {
    p.delete('focus');
    p.set('scope','all');
  }
  window.location.href = '/?' + p.toString();
}
/* Boutons Ascendants / Descendants / Asc.+Desc. sans membre déjà ciblé :
   on applique le scope au membre choisi dans le sélecteur. */
function applyTreeScope(e, scope) {
  if (e) e.preventDefault();
  const sel = document.getElementById('tree-focus-selector');
  const fid = sel ? sel.value : '';
  const p = new URLSearchParams(window.location.search);
  p.set('view','html');
  p.delete('nom');               // focus et filtre par nom sont exclusifs
  if (!fid) {
    // Aucun membre sélectionné : on met en surbrillance le sélecteur
    // et on navigue en scope "all" sans bloquer l'interface.
    if (sel) {
      sel.style.outline = '2px solid #f59e0b';
      sel.style.boxShadow = '0 0 0 3px rgba(245,158,11,.35)';
      setTimeout(() => { sel.style.outline = ''; sel.style.boxShadow = ''; }, 1800);
      sel.focus();
    }
    // Naviguer quand même en "all" pour ne pas rester bloqué
    p.set('scope', 'all');
    p.delete('focus');
  } else {
    p.set('focus', fid);
    p.set('scope', scope);
  }
  window.location.href = '/?' + p.toString();
  return false;
}
function applyGraphZoom() {
  // Graphviz SVG
  const gv = document.getElementById('graphviz-content');
  if (gv) {
    gv.style.transform = graphZoom === 1 ? '' : 'scale(' + graphZoom + ')';
    gv.style.transformOrigin = 'top left';
  }
  // Main page tree
  const mainUl = document.querySelector('#tree-print-area .tree > ul');
  if (mainUl) {
    mainUl.style.transform = graphZoom === 1 ? '' : 'scale(' + graphZoom + ')';
    mainUl.style.transformOrigin = 'top center';
  }
  // Fullscreen: scale with corrected logical size so container scrolls properly
  const fsUl = document.querySelector('#fs-tree-container .tree > ul');
  if (fsUl) {
    if (graphZoom === 1) {
      fsUl.style.transform = '';
      fsUl.style.transformOrigin = '';
      fsUl.style.width = '';
      fsUl.style.height = '';
    } else {
      const origW = fsUl.scrollWidth;
      const origH = fsUl.scrollHeight;
      fsUl.style.transformOrigin = 'top left';
      fsUl.style.transform = 'scale(' + graphZoom + ')';
      fsUl.style.width  = (origW * graphZoom) + 'px';
      fsUl.style.height = (origH * graphZoom) + 'px';
    }
  }
}
function zoomGraph(factor) {
  graphZoom = Math.max(0.2, Math.min(5, graphZoom * factor));
  applyGraphZoom();
}
function resetGraphZoom() {
  graphZoom = 1; applyGraphZoom();
}

// ── Bouton Licence : affiche les infos de la licence installée ──
async function showLicenceInfo() {
  var lng = document.documentElement.getAttribute('lang') || 'fr';
  var L = {
    fr:{none:'Aucune licence active sur ce PC.', licence:'Licence : ', type:'Type : liée à ce PC', expires:'Expire le : ', left:'Jours restants : ', expired:'EXPIRÉE depuis ', days:' jour(s)', read:'Impossible de lire la licence : '},
    ar:{none:'لا يوجد ترخيص مُفعّل على هذا الجهاز.', licence:'الترخيص : ', type:'النوع : مرتبط بهذا الجهاز', expires:'ينتهي في : ', left:'الأيام المتبقية : ', expired:'منتهٍ منذ ', days:' يوم', read:'تعذّرت قراءة الترخيص : '},
    en:{none:'No active license on this PC.', licence:'License: ', type:'Type: linked to this PC', expires:'Expires on: ', left:'Days remaining: ', expired:'EXPIRED for ', days:' day(s)', read:'Unable to read the license: '},
    es:{none:'No hay ninguna licencia activa en este PC.', licence:'Licencia: ', type:'Tipo: vinculada a este PC', expires:'Expira el: ', left:'Días restantes: ', expired:'EXPIRADA desde hace ', days:' día(s)', read:'No se pudo leer la licencia: '},
    tr:{none:'Bu bilgisayarda etkin lisans yok.', licence:'Lisans: ', type:'Tür: bu bilgisayara bağlı', expires:'Bitiş tarihi: ', left:'Kalan gün: ', expired:'Süresi dolalı ', days:' gün', read:'Lisans okunamadı: '}
  };
  var t = L[lng] || L.fr;
  try {
    const r = await fetch('/licence-info');
    const d = await r.json();
    let msg;
    if (!d.active) {
      msg = t.none;
    } else {
      msg  = t.licence + (d.client || '—') + "\n";
      msg += t.type + "\n";
      msg += t.expires + (d.expire || '—') + "\n";
      if (d.jours_restants !== null && d.jours_restants !== undefined) {
        msg += (d.jours_restants >= 0) ? (t.left + d.jours_restants) : (t.expired + (-d.jours_restants) + t.days);
      }
    }
    alert(msg);
  } catch (e) {
    alert(t.read + e);
  }
}

// ── Bouton Exemple : charge l'arbre de démonstration ──
function confirmBackup() {
  return confirm(tr('backup_confirm'));
}
function confirmExcelImport(input) {
  if (!input.files.length) return;
  if (confirm(tr('excel_import_confirm_prefix') + input.files[0].name + tr('excel_import_confirm_suffix'))) {
    document.getElementById('excel-import-form').submit();
  } else {
    input.value = '';
  }
}

// ── Bouton Exemple : charge l'arbre de démonstration ──
async function loadExample() {
  if (!confirm(tr('demo_load_confirm'))) { return; }
  try {
    const r = await fetch('/charger-exemple', { method: 'POST' });
    const d = await r.json();
    if (d.ok) {
      alert("✅ " + d.count + tr('demo_load_success_suffix'));
      location.reload();
    } else {
      alert("❌ " + (d.error || tr('demo_load_failed')));
    }
  } catch (e) {
    alert(tr('js_error_prefix') + e);
  }
}
async function deleteExample() {
  if (!confirm(tr('demo_delete_confirm'))) return;
  try {
    const r = await fetch('/supprimer-exemple', { method: 'POST' });
    const d = await r.json();
    if (d.ok) {
      alert("✅ " + d.count + tr('demo_delete_success_suffix'));
      location.reload();
    } else {
      alert("❌ " + (d.error || tr('demo_delete_failed')));
    }
  } catch (e) {
    alert(tr('js_error_prefix') + e);
  }
}
function toggleMoreMenu(e) {
  if (e) e.stopPropagation();
  var menu = document.getElementById('tb-more-menu');
  if (!menu) return;
  menu.classList.toggle('open');
}
function toggleExempleMenu(e) {
  if (e) e.stopPropagation();
  var menu = document.getElementById('tb-exemple-menu');
  if (!menu) return;
  menu.classList.toggle('open');
}
function closeExempleMenu() {
  var menu = document.getElementById('tb-exemple-menu');
  if (menu) menu.classList.remove('open');
}
document.addEventListener('click', function(e) {
  var wrap = document.getElementById('tb-more-wrap');
  if (wrap && !wrap.contains(e.target)) {
    var menu = document.getElementById('tb-more-menu');
    if (menu) menu.classList.remove('open');
  }
  var exWrap = document.getElementById('tb-exemple-wrap');
  if (exWrap && !exWrap.contains(e.target)) {
    var exMenu = document.getElementById('tb-exemple-menu');
    if (exMenu) exMenu.classList.remove('open');
  }
});
function enterFullscreen() {
  const src = document.getElementById('tree-print-area');
  const dst = document.getElementById('fs-tree-container');
  if (!src) return;

  const treeSrc = src.querySelector('.tree');
  dst.innerHTML = '';
  if (treeSrc) {
    const clone = treeSrc.cloneNode(true);
    clone.style.maxHeight = 'none';
    clone.style.overflow = 'visible';
    dst.appendChild(clone);
  } else {
    dst.appendChild(src.cloneNode(true));
  }

  const modeEl = document.querySelector('.current-tree-mode');
  const badge = document.getElementById('fs-scope-badge');
  if (modeEl && badge) {
    badge.textContent = modeEl.textContent.trim();
    badge.style.display = 'inline-block';
  }

  const ov = document.getElementById('fs-overlay');
  ov.style.display = 'flex';
  ov.style.pointerEvents = 'auto';
  ov.classList.add('fs-open');

  // Auto-fit: laisser le DOM se calculer puis ajuster le zoom
  // Double rAF pour s'assurer que le layout est stabilise
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const ul = dst.querySelector('ul');
    if (!ul) return;
    // Mesurer l'arbre SANS zoom (reset d'abord)
    ul.style.transform = '';
    ul.style.width = '';
    ul.style.height = '';
    const treeW = ul.scrollWidth;
    const treeH = ul.scrollHeight;
    const availW = dst.clientWidth  - 40;
    const availH = dst.clientHeight - 40;
    if (treeW > 0 && treeH > 0 && availW > 0 && availH > 0) {
      const scaleX = availW / treeW;
      const scaleY = availH / treeH;
      graphZoom = Math.min(scaleX, scaleY, 0.99); // jamais > 100%
      applyGraphZoom();
    }
  }));
}
function exitFullscreen() {
  var ov = document.getElementById('fs-overlay');
  ov.classList.remove('fs-open');
  ov.style.display = 'none';
  ov.style.pointerEvents = 'none';
  setTimeout(function(){ document.getElementById('fs-tree-container').innerHTML = ''; }, 50);
  graphZoom = 1;
}
function openHelp() {
  var ov = document.getElementById('help-overlay');
  if (ov) { ov.classList.add('open'); }
}
function closeHelp() {
  var ov = document.getElementById('help-overlay');
  if (ov) { ov.classList.remove('open'); }
}
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape') closeHelp();
});

function fsPrint() {
  const overlay = document.getElementById('fs-overlay');
  overlay.classList.remove('fs-open');
  overlay.style.display = 'none';
  setTimeout(function(){
    window.print();
    setTimeout(function(){
      overlay.classList.add('fs-open');
      overlay.style.display = 'flex';
    }, 500);
  }, 100);
}
document.addEventListener('keydown', e => { if (e.key === 'Escape') window.exitFullscreen(); });
function updateBirthDatesVisibility() {
  document.querySelectorAll('.birth-date').forEach(el => {
    el.style.display = birthDatesVisible ? 'inline' : 'none';
  });
  document.querySelectorAll('.birth-date-control').forEach(el => {
    if (el.classList.contains('birth-date-new-member') && !document.getElementById('member-selector')?.value)
      el.style.display = 'block';
    else
      el.style.display = birthDatesVisible ? 'block' : 'none';
  });
  document.querySelectorAll('#graphviz-content text').forEach(el => {
    if (el.textContent.includes('<DATE_NAISSANCE>')) {
      el.dataset.birthDate = '1';
      el.textContent = el.textContent.replace('<DATE_NAISSANCE>','');
    }
    if (el.dataset.birthDate === '1') el.style.display = birthDatesVisible ? 'block' : 'none';
  });
}
function adminToggleBirthDates() {
  const pwd = prompt(tr('admin_pwd_prompt'));
  if (pwd !== ADMIN_PASSWORD) { alert(tr('admin_denied')); return; }
  birthDatesVisible = !birthDatesVisible;
  updateBirthDatesVisibility();
}

/* Débloque le champ date de naissance DANS le formulaire de modification */
function unlockBirthDateInForm(btn) {
  var pwd = prompt(tr('admin_pwd_prompt'));
  if (pwd !== ADMIN_PASSWORD) { alert(tr('admin_denied')); return; }
  // Afficher le champ date de naissance du formulaire
  var form = document.getElementById('member-form');
  if (form) {
    var input = form.querySelector('input[name="naissance"]');
    if (input) {
      var label = input.closest('label');
      if (label) label.style.display = 'block';
      else input.style.display = 'inline';
    }
  }
  // Cacher le bouton (déverrouillé)
  if (btn) btn.style.display = 'none';
}

window.addEventListener('DOMContentLoaded', () => {
  birthDatesVisible = false;
  updateBirthDatesVisibility();
  // Scroll l'arbre au début (haut-gauche) au chargement
  const tree = document.getElementById('family-html-tree');
  if (tree) {
    tree.scrollLeft = 0;
    tree.scrollTop = 0;
  }
  // Clic sur une carte de l'arbre → ouvrir la fiche détaillée
  document.querySelectorAll('#tree-print-area .person[data-member-id]').forEach(el => {
    el.addEventListener('click', ev => {
      ev.stopPropagation();
      const id = el.getAttribute('data-member-id');
      if (id) window.location.href = '/membre/' + id;
    });
  });
  if (typeof applyTableFilters === 'function') applyTableFilters();
  setupTopScrollbar();
});

/* Barre de défilement horizontale en haut du tableau, synchronisée */
function setupTopScrollbar(){
  const top = document.getElementById('table-scroll-top');
  const inner = document.getElementById('table-scroll-top-inner');
  const bottom = document.getElementById('table-scroll');
  const table = document.getElementById('members-table');
  if (!top || !inner || !bottom || !table) return;
  function sync(){ inner.style.width = table.scrollWidth + 'px'; }
  sync();
  let lock = false;
  top.addEventListener('scroll', () => {
    if (lock) return; lock = true;
    bottom.scrollLeft = top.scrollLeft; lock = false;
  });
  bottom.addEventListener('scroll', () => {
    if (lock) return; lock = true;
    top.scrollLeft = bottom.scrollLeft; lock = false;
  });
  window.addEventListener('resize', sync);
  // Re-sync après un éventuel reflow (polices, images)
  setTimeout(sync, 200);
}

/* ── Table sort ── */
let sortDir = {};
function sortTable(col) {
  const tbody = document.getElementById('members-tbody');
  if (!tbody) return;
  // Trie TOUTES les lignes de membres (y compris celles masquées par un filtre)
  // pour ne pas mélanger lignes visibles et cachées.
  const rows = Array.from(tbody.querySelectorAll('tr')).filter(r => r.dataset.id);
  if (rows.length === 0) return;
  const asc = !sortDir[col];
  sortDir = {};
  sortDir[col] = asc;
  // Update header arrows
  document.querySelectorAll('#members-table th').forEach((th,i) => {
    th.classList.remove('sort-asc','sort-desc');
    if (i === col) th.classList.add(asc ? 'sort-asc' : 'sort-desc');
  });
  rows.sort((a, b) => {
    const ta = a.cells[col]?.innerText.trim() || '';
    const tb = b.cells[col]?.innerText.trim() || '';
    const na = parseFloat(ta), nb = parseFloat(tb);
    if (!isNaN(na) && !isNaN(nb)) return asc ? na - nb : nb - na;
    return asc ? ta.localeCompare(tb, 'fr') : tb.localeCompare(ta, 'fr');
  });
  rows.forEach(r => tbody.appendChild(r));
  // Le tri déplace les <tr> : on resynchronise l'affichage des sélections admin.
  if (typeof updateAdminDeleteBtn === 'function') updateAdminDeleteBtn();
}

/* ── Table search + quick filters ── */
let currentTableFilter = 'all';
function setTableFilter(f, btn){
  currentTableFilter = f;
  document.querySelectorAll('.tfilter').forEach(b => b.classList.remove('is-active'));
  if (btn) btn.classList.add('is-active');
  applyTableFilters();
}
function applyTableFilters(){
  const q = (document.getElementById('table-search')?.value || '').toLowerCase();
  let shown = 0;
  document.querySelectorAll('#members-tbody tr').forEach(row => {
    if (!row.dataset.id) return; // skip "aucun membre" row
    const text = row.innerText.toLowerCase();
    const matchText = q.length === 0 || text.includes(q);
    let matchFilter = true;
    if (currentTableFilter === 'alive') matchFilter = row.dataset.dead === '0';
    else if (currentTableFilter === 'dead') matchFilter = row.dataset.dead === '1';
    else if (currentTableFilter === 'Homme') matchFilter = row.dataset.sexe === 'Homme';
    else if (currentTableFilter === 'Femme') matchFilter = row.dataset.sexe === 'Femme';
    const visible = matchText && matchFilter;
    row.classList.toggle('hidden-row', !visible);
    if (visible) shown++;
  });
  const counter = document.getElementById('result-count');
  if (counter) counter.textContent = shown + ' résultat' + (shown > 1 ? 's' : '');
}
/* compat : ancien appel */
function filterTable(query){
  const inp = document.getElementById('table-search');
  if (inp) inp.value = query;
  applyTableFilters();
}

/* ── Mode Admin : suppression multiple ── */
var _adminActive = false;

function toggleAdminMode(){
  if(!_adminActive){
    document.getElementById('admin-pwd-overlay').style.display='flex';
    setTimeout(function(){ var i=document.getElementById('admin-pwd-input'); if(i){i.value='';i.focus();} },80);
  } else {
    _adminActive = false;
    document.getElementById('btn-admin-mode').classList.remove('active');
    document.getElementById('btn-admin-mode').textContent = '🔐 Mode Admin';
    document.getElementById('admin-multi-actions').style.display = 'none';
    document.querySelectorAll('.td-check').forEach(td => td.style.display = 'none');
    document.getElementById('th-check').style.display = 'none';
    document.getElementById('members-table').classList.remove('admin-on');
    adminUncheckAll();
  }
}
function adminPwdConfirm(){
  var pwd = document.getElementById('admin-pwd-input').value;
  document.getElementById('admin-pwd-overlay').style.display='none';
  if(pwd !== ADMIN_PASSWORD){
    document.getElementById('admin-pwd-err').style.display='block';
    setTimeout(function(){ document.getElementById('admin-pwd-err').style.display='none'; },2500);
    return;
  }
  _adminActive = true;
  document.getElementById('btn-admin-mode').classList.add('active');
  document.getElementById('btn-admin-mode').textContent = '🔓 ' + tr('admin_active');
  document.getElementById('admin-multi-actions').style.display = '';
  document.querySelectorAll('.td-check').forEach(td => td.style.display = '');
  document.getElementById('th-check').style.display = '';
  document.getElementById('members-table').classList.add('admin-on');
}
/* En mode Admin : un clic n'importe où sur la ligne coche/décoche le membre. */
function adminRowToggle(e, row){
  if(!_adminActive) return;                 // hors mode admin : comportement normal
  if(e.target.closest('a')) return;         // laisser les liens (Modifier, photo, nom) fonctionner
  const cb = row.querySelector('.admin-row-check');
  if(!cb) return;
  if(e.target !== cb){                       // si on a cliqué sur la case, ne pas inverser deux fois
    cb.checked = !cb.checked;
  }
  updateAdminDeleteBtn();
}
function adminPwdCancel(){
  document.getElementById('admin-pwd-overlay').style.display='none';
}
document.addEventListener('keydown', function(e){
  if(document.getElementById('admin-pwd-overlay').style.display==='flex'){
    if(e.key==='Enter') adminPwdConfirm();
    if(e.key==='Escape') adminPwdCancel();
  }
});
function adminCheckAll(){
  document.querySelectorAll('#members-tbody tr:not(.hidden-row) .admin-row-check').forEach(cb => {
    cb.checked = true;
    cb.closest('tr').classList.add('admin-selected');
  });
  updateAdminDeleteBtn();
}
function adminUncheckAll(){
  document.querySelectorAll('.admin-row-check').forEach(cb => {
    cb.checked = false;
    cb.closest('tr').classList.remove('admin-selected');
  });
  updateAdminDeleteBtn();
}
function updateAdminDeleteBtn(){
  const checked = document.querySelectorAll('.admin-row-check:checked');
  const btn = document.getElementById('btn-admin-delete');
  const ctr = document.getElementById('admin-sel-count');
  if(ctr) ctr.textContent = checked.length;
  if(btn) btn.disabled = checked.length === 0;
  checked.forEach(cb => cb.closest('tr').classList.add('admin-selected'));
  document.querySelectorAll('.admin-row-check:not(:checked)').forEach(cb => cb.closest('tr').classList.remove('admin-selected'));
}
function adminDeleteSelected(){
  const checked = Array.from(document.querySelectorAll('.admin-row-check:checked'));
  if(checked.length === 0) return;
  const names = checked.map(cb => cb.closest('tr').querySelector('.name-link')?.innerText || 'ID '+cb.value).join('\\n  • ');
  const ok = confirm(tr('admin_delete_prefix') + checked.length + tr('admin_delete_suffix') + names + tr('admin_delete_final'));
  if(!ok) return;
  const ids = checked.map(cb => cb.value);
  fetch('/admin/delete-multiple', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ids: ids})
  }).then(r => {
    if(r.ok){ window.location.href = '/'; }
    else { alert(tr('delete_error')); }
  }).catch(() => alert(tr('network_error')));
}


/* ── Resize left panel ── */
(function() {
  var handle = document.getElementById('resize-handle');
  var main   = document.getElementById('main-layout');
  if (!handle || !main) return;
  var dragging = false, startX = 0, startW = 0;

  handle.addEventListener('mousedown', function(e) {
    dragging = true;
    startX = e.clientX;
    startW = document.getElementById('left-panel').getBoundingClientRect().width;
    handle.classList.add('dragging');
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
  });

  document.addEventListener('mousemove', function(e) {
    if (!dragging) return;
    var delta = e.clientX - startX;
    var newW  = Math.min(Math.max(startW + delta, 220), 700);
    main.style.gridTemplateColumns = newW + 'px 6px 1fr';
    document.documentElement.style.setProperty('--left-panel-w', newW + 'px');
  });

  document.addEventListener('mouseup', function() {
    if (!dragging) return;
    dragging = false;
    handle.classList.remove('dragging');
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
  });
})();

/* ── Arrivée sur l'accueil via « Nouveau membre » ──
   On empêche le navigateur de restaurer l'ancien défilement, et si on vient
   de cliquer « Nouveau membre » depuis une page d'édition, on se positionne en
   haut du formulaire vierge avec le curseur dans Prénom. */
(function(){
  try { if ('scrollRestoration' in history) history.scrollRestoration = 'manual'; } catch(e){}
  var isNewForm = new URLSearchParams(window.location.search).get('new') === '1';
  var innerForm = document.querySelector('#member-form form');
  var isAddForm = innerForm && innerForm.getAttribute('action') === '/add';
  if (!(isNewForm && isAddForm)) return;
  // Scroll du panneau gauche vers le formulaire (maintenant en bas du panneau)
  var panel = document.getElementById('left-panel');
  var form = document.getElementById('member-form');
  if (panel && form) {
    setTimeout(function(){
      panel.scrollTop = form.offsetTop;
    }, 50);
    setTimeout(function(){
      panel.scrollTop = form.offsetTop;
    }, 200);
    form.style.transition = 'box-shadow .25s ease';
    form.style.boxShadow = '0 0 0 3px rgba(99,102,241,.6)';
    setTimeout(function(){ form.style.boxShadow = ''; }, 1100);
  }
  var inp = innerForm.querySelector('input[name="prenom"]');
  if (inp) setTimeout(function(){
    try { inp.focus({preventScroll: true}); } catch(e){ inp.focus(); }
  }, 80);
})();
"""

        # Injecter la liste des nationalités par langue dans le widget de saisie.
        js = js.replace("NAT_LABELS_PLACEHOLDER", NATIONALITY_LABELS_JSON)

        return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MNG e-Familia {v}</title>
<style>{css}</style>
</head>
<body>

<div id="fs-overlay">
  <div id="fs-toolbar">
    <span id="fs-title">Arbre familial<span id="fs-scope-badge" style="display:none"></span></span>
    <button onclick="zoomGraph(0.8)" data-i18n-title="fs_reduce" title="Réduire">-</button>
    <button onclick="zoomGraph(1.25)" data-i18n-title="fs_enlarge" title="Agrandir">+</button>
    <button onclick="resetGraphZoom()" data-i18n-title="fs_normal" title="Taille normale"><span data-i18n="fs_normal">Normal</span></button>
    <button onclick="fsPrint()" data-i18n="fs_print">Imprimer</button>
    <button class="btn-close-fs" onclick="event.stopPropagation();window.exitFullscreen();" data-i18n-title="fs_close_title" title="Fermer (Echap)">✕ <span data-i18n="fs_close">Fermer</span></button>
  </div>
  <div id="fs-tree-container"></div>
</div>

<header>
  <div class="brand">
    <div class="brand-mark">🌳</div>
    <div class="brand-text">
      <h1>MNG e-Familia</h1>
      <span class="header-version"><span data-i18n="tree_subtitle">Arbre généalogique</span> · MNG e-Familia V{v} — © 2026</span>
    </div>
  </div>
  <div class="top-toolbar">
    <a class="tb-link btn-dashboard" href="/dashboard">📊 <span data-i18n="nav_dashboard">Tableau de bord</span></a>
    <a class="tb-link btn-calendar" href="/calendrier">📅 <span data-i18n="nav_calendar">Calendrier</span></a>
    <a class="tb-link btn-backup" href="/backup" data-i18n-title="backup_title" title="Créer une copie de sauvegarde de la base"
       onclick="return confirmBackup();">💾 <span data-i18n="nav_backup">Sauvegarder</span></a>
    <button class="tb-link btn-licence" onclick="showLicenceInfo()" data-i18n-title="licence_info_title" title="Voir les informations de licence">🔑 <span data-i18n="nav_licence">Licence</span></button>
    <!-- Menu Exemple groupé -->
    <div class="tb-more-wrap" id="tb-exemple-wrap">
      <button class="tb-link btn-exemple" onclick="toggleExempleMenu(event)" data-i18n-title="demo_title" title="Démonstration">🎬 <span data-fr="Exemple ▾" data-ar="مثال ▾" data-en="Demo ▾" data-es="Demo ▾" data-tr="Demo ▾">Exemple ▾</span></button>
      <div class="tb-more-menu" id="tb-exemple-menu">
        <button class="tb-link" onclick="loadExample();closeExempleMenu()" style="width:100%;justify-content:flex-start;margin-bottom:3px;">🎬 <span data-fr="Charger l'exemple" data-ar="تحميل المثال" data-en="Load demo" data-es="Cargar demo" data-tr="Demo yükle">Charger l'exemple</span></button>
        <button class="tb-link btn-del-exemple" onclick="deleteExample();closeExempleMenu()" style="width:100%;justify-content:flex-start;">🗑 <span data-fr="Supprimer l'exemple" data-ar="حذف المثال" data-en="Delete demo" data-es="Borrar demo" data-tr="Demo sil">Supprimer l'exemple</span></button>
      </div>
    </div>
    <a class="tb-link btn-export-share" href="/export/mngf" data-i18n-title="export_share_title" title="Exporter mes contributions pour les partager">📤 <span data-i18n="nav_export_share">Exporter</span></a>
    <a class="tb-link btn-import-share" href="/import/mngf" data-i18n-title="import_share_title" title="Importer les contributions d'un proche">📥 <span data-i18n="nav_import_share">Importer</span></a>
    <!-- Menu "Plus" pour les boutons secondaires -->
    <div class="tb-more-wrap" id="tb-more-wrap">
      <button class="tb-link btn-more" onclick="toggleMoreMenu(event)" data-i18n-title="more_options" title="Plus d'options">⋯</button>
      <div class="tb-more-menu" id="tb-more-menu">
        <div class="tb-group" style="background:transparent;border:none;padding:0;gap:4px;flex-direction:column;align-items:stretch;">
          <button class="tb-link" onclick="zoomGraph(0.8)">− <span data-fr="Réduire" data-ar="تصغير" data-en="Zoom out" data-es="Reducir" data-tr="Küçült">Réduire</span></button>
          <button class="tb-link" onclick="zoomGraph(1.25)">+ <span data-fr="Agrandir" data-ar="تكبير" data-en="Zoom in" data-es="Ampliar" data-tr="Büyüt">Agrandir</span></button>
          <button class="tb-link" onclick="resetGraphZoom()">⟲ <span data-fr="Taille normale" data-ar="الحجم الطبيعي" data-en="Reset zoom" data-es="Tamaño normal" data-tr="Normal boyut">Normal</span></button>
          <button class="tb-link btn-print" onclick="window.print()">🖨 <span data-i18n="nav_print">Imprimer</span></button>
          <button class="tb-link btn-fullscreen" onclick="window.enterFullscreen()">⛶ <span data-i18n="nav_fullscreen">Plein écran</span></button>
          <a class="tb-link btn-pyramide" href="/pyramide" target="_blank">📈 <span data-i18n="nav_pyramid">Pyramide</span></a>
          <a class="btn-prophet tb-link" href="/prophet" data-i18n-title="prophet_tree_title" title="Arbre du Prophète Mohamed ﷺ" target="_blank">☪ <span data-fr="Prophète" data-ar="النبي" data-en="Prophet" data-es="Profeta" data-tr="Peygamber">Prophète</span></a>
        </div>
      </div>
    </div>
    <select id="lang-select" onchange="setLang(this.value)" data-i18n-title="language_title" title="Langue / Language / اللغة">
      <option value="fr">Français</option>
      <option value="ar">العربية</option>
      <option value="en">English</option>
      <option value="es">Español</option>
      <option value="tr">Türkçe</option>
    </select>
    <button class="btn-theme" id="theme-btn" onclick="toggleTheme()" data-i18n-title="theme_title" title="Basculer clair / sombre">🌙</button>
    <button class="btn-help" id="help-btn" onclick="openHelp()" data-i18n-title="help_title" title="Aide">?</button>
  </div>
</header>

<main id="main-layout">
  <div class="data-panel" id="left-panel">{msg}{cta_add}{form}{mini_stats}{name_filter}{selector}{table}</div>
  <div id="resize-handle" data-i18n-title="resize_title" title="Glisser pour redimensionner"></div>
  <div id="tree-display-panel" class="tree-display-panel">{tree_display}</div>
</main>

<script>{js}</script>

<!-- ══════════ MODALE MOT DE PASSE ADMIN ══════════ -->
<div id="admin-pwd-overlay" style="display:none;position:fixed;inset:0;z-index:199999;background:rgba(0,0,0,.55);backdrop-filter:blur(4px);align-items:center;justify-content:center;">
  <div style="background:var(--card-bg,#fff);border-radius:16px;padding:28px 32px;width:min(380px,92vw);box-shadow:0 20px 60px rgba(0,0,0,.35);display:flex;flex-direction:column;gap:14px;">
    <div style="font-size:1.1rem;font-weight:800;color:var(--text-strong,#0f172a);display:flex;align-items:center;gap:10px;">🔐 <span data-i18n="admin_access">Accès administrateur</span></div>
    <input id="admin-pwd-input" type="password" data-i18n-ph="admin_pwd_placeholder" placeholder="Mot de passe admin..." style="padding:10px 14px;border:1.5px solid var(--input-border,#cbd5e1);border-radius:9px;font-size:14px;background:var(--input-bg,#fff);color:var(--text-main,#1e293b);outline:none;">
    <div id="admin-pwd-err" style="display:none;color:#dc2626;font-size:13px;font-weight:600;">❌ <span data-i18n="admin_pwd_incorrect">Mot de passe incorrect.</span></div>
    <div style="display:flex;gap:10px;justify-content:flex-end;">
      <button onclick="adminPwdCancel()" style="padding:8px 18px;border-radius:8px;border:1.5px solid var(--input-border,#cbd5e1);background:transparent;cursor:pointer;font-size:13px;font-weight:600;" data-i18n="cancel">Annuler</button>
      <button onclick="adminPwdConfirm()" style="padding:8px 18px;border-radius:8px;border:none;background:linear-gradient(135deg,#7c3aed,#6d28d9);color:#fff;cursor:pointer;font-size:13px;font-weight:700;" data-i18n="confirm">Confirmer</button>
    </div>
  </div>
</div>

<!-- ══════════ MODALE AIDE ══════════ -->
<div id="help-overlay" onclick="if(event.target===this)closeHelp()">
  <div id="help-modal" role="dialog" aria-modal="true" aria-labelledby="help-modal-title">
    <div id="help-modal-header">
      <span style="font-size:20px">❓</span>
      <h2 id="help-modal-title" data-i18n="help_title">Aide — Questions fréquentes</h2>
      <button class="help-close-btn" onclick="closeHelp()">✕ <span data-i18n="fs_close">Fermer</span></button>
    </div>
    <div id="help-modal-body">

      <!-- SECTION : Zoom & Impression -->
      <div class="help-section-title" data-i18n="help_sec_zoom">🔍 Zoom &amp; Impression</div>

      <details class="help-item">
        <summary data-i18n-summary="help_q_zoom_inout">➕ / ➖  À quoi servent les boutons − et + ?</summary>
        <div class="help-answer" data-i18n="help_a_zoom_inout">Les boutons − et + permettent de réduire ou d'agrandir l'affichage de l'arbre. Chaque clic multiplie le zoom par 0,8 (réduction) ou 1,25 (agrandissement). Le zoom est limité entre 20 % et 500 %.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_zoom_normal">⟲  À quoi sert le bouton Normal / ⟲ ?</summary>
        <div class="help-answer" data-i18n="help_a_zoom_normal">Ce bouton remet l'arbre à sa taille d'origine (zoom 100 %). Utile après avoir zoomé ou dézoomé pour retrouver l'affichage par défaut.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_print">🖨  Comment imprimer l'arbre ?</summary>
        <div class="help-answer" data-i18n="help_a_print">Cliquez sur le bouton Imprimer dans la barre. La boîte de dialogue d'impression de votre navigateur s'ouvre. Pour un meilleur résultat, choisissez l'orientation Paysage et activez l'impression des arrière-plans.</div>
      </details>

      <!-- SECTION : Ajouter / Modifier un membre -->
      <div class="help-section-title" data-i18n="help_sec_member">👤 Ajouter / Modifier un membre</div>

      <details class="help-item">
        <summary data-i18n-summary="help_q_add">➕  Comment ajouter un nouveau membre ?</summary>
        <div class="help-answer" data-i18n="help_a_add">Cliquez sur Nouveau membre dans le panneau gauche. Remplissez au minimum le prénom, puis enregistrez. Vous pourrez ensuite lui associer un père, une mère et un ou plusieurs conjoints.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_edit">✏  Comment modifier un membre existant ?</summary>
        <div class="help-answer" data-i18n="help_a_edit">Sélectionnez le membre dans le menu déroulant ou cliquez directement sur sa carte dans l'arbre. Le formulaire se remplit automatiquement. Modifiez les champs souhaités et cliquez sur Enregistrer.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_photo">📷  Comment ajouter une photo ?</summary>
        <div class="help-answer" data-i18n="help_a_photo">Dans le formulaire du membre, utilisez le bouton de téléversement ou saisissez le chemin complet du fichier image. Les formats JPG, PNG et WebP sont acceptés.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_spouse">💑  Comment associer plusieurs conjoints ?</summary>
        <div class="help-answer" data-i18n="help_a_spouse">Dans le formulaire, maintenez Ctrl (ou Cmd sur Mac) en cliquant dans la liste Conjoint(e)s pour en sélectionner plusieurs. Chaque relation apparaîtra dans l'arbre avec une mini-carte.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_delete">🗑  Comment supprimer un membre ?</summary>
        <div class="help-answer" data-i18n="help_a_delete">Sélectionnez le membre, puis cliquez sur Supprimer (🗑). Une confirmation vous sera demandée. La suppression retire automatiquement toutes les relations associées.</div>
      </details>

      <!-- SECTION : Arbre généalogique -->
      <div class="help-section-title" data-i18n="help_sec_tree">🌳 Arbre généalogique</div>

      <details class="help-item">
        <summary data-i18n-summary="help_q_fullscreen">⛶  Comment afficher l'arbre en plein écran ?</summary>
        <div class="help-answer" data-i18n="help_a_fullscreen">Cliquez sur le bouton Plein écran (⛶) dans la barre. Vous pouvez zoomer, imprimer ou fermer avec ✕ Fermer ou la touche Échap.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_filter">🔎  Comment filtrer l'arbre par nom de famille ?</summary>
        <div class="help-answer" data-i18n="help_a_filter">Utilisez le panneau Filtrer l'arbre dans la colonne gauche. Maintenez Ctrl pour sélectionner plusieurs noms, puis cliquez sur Appliquer le filtre. Pour revenir à l'arbre complet, cliquez sur Afficher tous.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_scope">🧭  Que signifient Ascendants, Descendants, Asc.+Desc. ?</summary>
        <div class="help-answer" data-i18n="help_a_scope">Ces modes centrent l'arbre sur un membre sélectionné. Ascendants affiche ses parents et grands-parents. Descendants affiche ses enfants et petits-enfants. Asc.+Desc. combine les deux.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_spouses_tree">💍  Comment afficher ou masquer les conjoints dans l'arbre ?</summary>
        <div class="help-answer" data-i18n="help_a_spouses_tree">Utilisez les boutons Afficher conjoints / Masquer conjoints sous les modes d'affichage. Les conjoints apparaissent en mini-cartes accolées à leur partenaire.</div>
      </details>

      <!-- SECTION : Navigation -->
      <div class="help-section-title" data-i18n="help_sec_nav">🗺 Navigation</div>

      <details class="help-item">
        <summary data-i18n-summary="help_q_dashboard">📊  Qu'est-ce que le Tableau de bord ?</summary>
        <div class="help-answer" data-i18n="help_a_dashboard">Le tableau de bord affiche des statistiques globales : membres, répartition hommes/femmes, couples, générations, pyramide des âges et records familiaux.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_calendar">📅  À quoi sert le Calendrier ?</summary>
        <div class="help-answer" data-i18n="help_a_calendar">Le calendrier liste les anniversaires et anniversaires de mariage à venir. Les événements du mois en cours sont mis en avant.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_pyramid">📈  À quoi sert la Pyramide des âges ?</summary>
        <div class="help-answer" data-i18n="help_a_pyramid">La pyramide affiche la distribution des membres par tranche d'âge et par sexe, sous forme de graphique en barres horizontales.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_lang">🌐  Comment changer la langue (Français / Arabe) ?</summary>
        <div class="help-answer" data-i18n="help_a_lang">Cliquez sur le bouton ع (ou FR) dans la barre en haut à droite pour basculer entre le français et l'arabe. L'interface passe en mode droite-à-gauche pour l'arabe.</div>
      </details>

      <details class="help-item">
        <summary data-i18n-summary="help_q_theme">🌙  Comment activer le mode sombre ?</summary>
        <div class="help-answer" data-i18n="help_a_theme">Cliquez sur le bouton 🌙 dans la barre. L'application bascule entre le thème clair et sombre. Votre préférence est mémorisée.</div>
      </details>

    </div>
  </div>
</div>
<!-- ══════════ FIN MODALE AIDE ══════════ -->

{scroll_script}
</body>
</html>"""

APP = WebApp()


class RequestHandler(BaseHTTPRequestHandler):
    _first_request_time = None  # Horodatage de la première requête reçue

    def send_html(self, content, status=200):
        data = content.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # Navigateur déconnecté avant la fin de l'envoi (préconnexion
            # Chrome, rechargement en cours, onglet fermé...). Sans gravité :
            # la requête suivante repartira proprement.
            pass

    def redirect(self, location="/"):
        try:
            self.send_response(303)
            self.send_header("Location", location)
            self.end_headers()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def do_GET(self):
        try:
            if RequestHandler._first_request_time is None:
                import time as _t
                RequestHandler._first_request_time = _t.monotonic()
            path = urllib.parse.urlparse(self.path).path

            # ── Gardien de licence ───────────────────────────────────────────
            # Si la protection n'est pas valide, toute page renvoie l'écran
            # d'activation. Les requêtes /activate (POST) restent autorisées.
            if not APP.protection_ok and path not in ("/favicon.ico",):
                self.send_html(render_activation_page())
                return
            # ─────────────────────────────────────────────────────────────────

            if path == "/":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                APP.set_active_name_filter(query.get("nom", []))
                APP.set_tree_view((query.get("view") or ["html"])[0])
                APP.set_tree_scope((query.get("scope") or ["all"])[0], (query.get("focus") or [None])[0])
                APP.set_include_spouses_in_tree((query.get("spouses") or ["1"])[0])
                APP.set_show_civil_status((query.get("civil") or ["1"])[0])
                APP.set_show_deceased((query.get("deceased") or ["1"])[0])
                # Message de récupération si une base corrompue a été écartée
                # au démarrage (affiché une seule fois puis effacé).
                recovery = getattr(APP.db, "recovery_message", None)
                if recovery:
                    APP.db.recovery_message = None
                # Avertissement d'expiration de licence (une seule fois par session)
                expiry_warn = ""
                if not getattr(APP, "_expiry_warned", False):
                    APP._expiry_warned = True
                    try:
                        from datetime import date as _d
                        info = license_info()
                        exp = info.get("expire", "") if info else ""
                        if exp:
                            jours = (_d.fromisoformat(exp) - _d.today()).days
                            if jours < 0:
                                expiry_warn = f"⚠️ Votre licence a expiré le {exp}. Contactez l'éditeur pour la renouveler."
                            elif jours <= 30:
                                expiry_warn = f"⏳ Votre licence expire dans {jours} jour(s) (le {exp}). Pensez à la renouveler."
                    except Exception:
                        pass
                combined = " ".join(x for x in (recovery, expiry_warn) if x)
                # ?new=1 : formulaire vierge garanti (ignore le dernier membre en mémoire)
                if query.get("new", ["0"])[0] == "1":
                    self.send_html(APP.render_page(member=None, message=combined))
                else:
                    self.send_html(APP.render_page(message=combined))
                return

            if path == "/translit":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                # Nationalités : liste séparée par des virgules -> formes arabes.
                nats_in = (query.get("nationalites") or [""])[0]
                nats_ar = ",".join(
                    nationality_to_lang(n.strip(), "ar")
                    for n in nats_in.split(",") if n.strip()
                )
                payload = {
                    "prenom_ar": transliterate_to_arabic((query.get("prenom") or [""])[0]),
                    "nom_ar": transliterate_to_arabic((query.get("nom") or [""])[0]),
                    "profession_ar": transliterate_to_arabic((query.get("profession") or [""])[0]),
                    "notes_ar": transliterate_to_arabic((query.get("notes") or [""])[0]),
                    "ville_ar": city_to_arabic((query.get("ville") or [""])[0]),
                    "pays_ar": country_to_arabic((query.get("pays") or [""])[0]),
                    "nationalites_ar": nats_ar,
                }
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/translit-fr":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                # Nationalités : liste séparée par des virgules -> formes françaises.
                nats_in = (query.get("nationalites") or [""])[0]
                nats_fr = ",".join(
                    nationality_to_lang(n.strip(), "fr")
                    for n in nats_in.split(",") if n.strip()
                )
                payload = {
                    "prenom": transliterate_to_french((query.get("prenom_ar") or [""])[0]),
                    "nom": transliterate_to_french((query.get("nom_ar") or [""])[0]),
                    "profession": transliterate_to_french((query.get("profession_ar") or [""])[0]),
                    "notes": transliterate_to_french((query.get("notes_ar") or [""])[0]),
                    "ville": city_to_french((query.get("ville_ar") or [""])[0]),
                    "pays": country_to_french((query.get("pays_ar") or [""])[0]),
                    "nationalites_fr": nats_fr,
                }
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/pyramide":
                self.send_html(APP.render_pyramide())
                return

            if path == "/prophet":
                prophet_app = WebApp(":memory:")
                load_prophet_tree(prophet_app.db)
                prophet_app.set_include_spouses_in_tree(True)
                self.send_html(prophet_app.render_prophet_page())
                return

            if path == "/dashboard":
                self.send_html(APP.render_dashboard())
                return

            if path == "/backup":
                try:
                    dest = APP.db.backup()
                    self.send_html(APP.render_page(
                        message=f"✅ Sauvegarde créée : {dest.name}"
                    ))
                except Exception as ex:
                    self.send_html(APP.render_page(
                        message=f"❌ Échec de la sauvegarde : {ex}"
                    ))
                return

            if path == "/licence-info":
                from datetime import date as _date
                info = license_info()
                if not info:
                    payload = {"active": False}
                else:
                    expire = info.get("expire", "")
                    jours = None
                    if expire:
                        try:
                            jours = (_date.fromisoformat(expire) - _date.today()).days
                        except ValueError:
                            jours = None
                    payload = {
                        "active": True,
                        "client": info.get("client", ""),
                        "expire": expire,
                        "jours_restants": jours,
                    }
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/calendrier":
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                selected_noms = query.get("nom", [])
                self.send_html(APP.render_calendar(selected_noms))
                return

            if path.startswith("/membre/"):
                member_id = to_int_or_none(path.split("/")[-1])
                member = APP.db.get_member(member_id) if member_id else None
                self.send_html(APP.render_member_detail(member))
                return

            if path == "/add-form":
                self.send_html(APP.render_page(member=None, scroll_to_form=True))
                return

            if path.startswith("/edit-form/"):
                member_id = to_int_or_none(path.split("/")[-1])
                member = APP.db.get_member(member_id) if member_id else None
                self.send_html(APP.render_page(member=member, scroll_to_form=True))
                return

            if path.startswith("/edit/"):
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                APP.set_active_name_filter(query.get("nom", []))
                APP.set_tree_view((query.get("view") or ["html"])[0])
                member_id = to_int_or_none(path.split("/")[-1])
                APP.set_tree_scope((query.get("scope") or ["all"])[0], (query.get("focus") or [member_id])[0])
                APP.set_include_spouses_in_tree((query.get("spouses") or ["1"])[0])
                APP.set_show_civil_status((query.get("civil") or ["1"])[0])
                APP.set_show_deceased((query.get("deceased") or ["1"])[0])
                member = APP.db.get_member(member_id) if member_id else None
                self.send_html(APP.render_page(member=member))
                return

            if path.startswith("/delete/"):
                member_id = to_int_or_none(path.split("/")[-1])
                if member_id:
                    APP.db.delete_member(member_id)
                self.redirect("/")
                return

            if path == "/export/excel":
                try:
                    data = APP.db.export_to_excel()
                except Exception as ex:
                    self.send_html(f"<h1>Erreur export Excel</h1><pre>{escape(ex)}</pre>", status=500)
                    return
                from datetime import datetime as _dt
                filename = f"membres_familia_{_dt.now():%Y%m%d_%H%M}.xlsx"
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/export/mngf":
                try:
                    payload = APP.db.export_contributions()
                    data = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
                except Exception as ex:
                    self.send_html(f"<h1>Erreur export</h1><pre>{escape(ex)}</pre>", status=500)
                    return
                from datetime import datetime as _dt
                filename = f"contributions_familia_{_dt.now():%Y%m%d_%H%M}.mngf"
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/import/mngf":
                # Page d'import : formulaire de sélection de fichier .mngf
                self.send_html(APP.render_import_page())
                return

            if path.startswith("/photo/"):
                raw = path[len("/photo/"):]
                decoded = urllib.parse.unquote(raw)
                if sys.platform == "win32":
                    decoded = decoded.replace("/", "\\")
                photo_path = Path(decoded)
                if photo_path.exists() and photo_path.is_file():
                    data = photo_path.read_bytes()
                    suffix = photo_path.suffix.lower()
                    content_type = {
                        ".png": "image/png",
                        ".gif": "image/gif",
                        ".bmp": "image/bmp",
                        ".svg": "image/svg+xml",
                    }.get(suffix, "image/jpeg")
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_error(404)
                return

            self.send_error(404)

        except Exception as e:
            self.send_html(
                f"<h1>Erreur application</h1><pre>{escape(e)}</pre>",
                status=500,
            )

    def do_POST(self):
        try:
            path = urllib.parse.urlparse(self.path).path

            # ── Activation : applique une clé de licence fournie par l'éditeur ─
            if path == "/activate":
                def _json(payload, status=200):
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                    key = json.loads(raw).get("key", "")
                    ok, message = apply_license_key(key)
                    if not ok:
                        _json({"ok": False, "error": message})
                        return
                    # Licence valide : on (re)génère l'intégrité du fichier/exe.
                    generate_integrity()
                    if _protection_status()["ok"]:
                        APP.protection_ok = True
                        _json({"ok": True, "message": message})
                    else:
                        _json({"ok": False, "error": "Vérification post-activation échouée."})
                except Exception as ex:
                    _json({"ok": False, "error": str(ex)})
                return
            # ─────────────────────────────────────────────────────────────────

            # Tant que non activé, aucune autre action POST n'est permise.
            if not APP.protection_ok:
                self.send_html(render_activation_page())
                return

            if path == "/charger-exemple":
                def _json_ex(payload, status=200):
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                try:
                    n = APP.db.charger_exemple()
                    _json_ex({"ok": True, "count": n})
                except Exception as ex:
                    _json_ex({"ok": False, "error": str(ex)})
                return

            if path == "/supprimer-exemple":
                def _json_del(payload, status=200):
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                try:
                    n = APP.db.supprimer_exemple()
                    _json_del({"ok": True, "count": n})
                except Exception as ex:
                    _json_del({"ok": False, "error": str(ex)})
                return

            if path == "/add":
                data = APP.parse_post(self)
                if not data["prenom"] and not data["nom"]:
                    self.send_html(APP.render_page(message="Veuillez saisir au moins un prénom ou un nom."))
                    return
                APP.db.add_member(data)
                self.redirect("/")
                return

            if path == "/add-quick-spouse":
                # Création AJAX d'un nouveau membre destiné à être ajouté comme
                # conjoint, sans quitter le formulaire en cours. Renvoie l'id et
                # les noms FR/AR pour insertion immédiate dans la liste déroulante.
                def _json_qs(payload, status=200):
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                    payload = json.loads(raw)
                    prenom = (payload.get("prenom") or "").strip()
                    nom = (payload.get("nom") or "").strip()
                    sexe = (payload.get("sexe") or "").strip()
                    prenom_ar = (payload.get("prenom_ar") or "").strip()
                    nom_ar = (payload.get("nom_ar") or "").strip()
                    if not prenom and not nom:
                        _json_qs({"ok": False, "error": "Veuillez saisir au moins un prénom ou un nom."})
                        return
                    if sexe not in ("Homme", "Femme", ""):
                        sexe = ""
                    new_id = APP.db.add_member({
                        "prenom": prenom, "nom": nom, "sexe": sexe,
                        "prenom_ar": prenom_ar, "nom_ar": nom_ar,
                    })
                    created = APP.db.get_member(new_id)
                    name_fr = FamilyTreeGraph.full_name(created, "fr")
                    name_ar = FamilyTreeGraph.full_name(created, "ar")
                    _json_qs({
                        "ok": True, "id": new_id,
                        "name_fr": name_fr, "name_ar": name_ar,
                    })
                except Exception as ex:
                    _json_qs({"ok": False, "error": str(ex)})
                return

            if path.startswith("/update/"):
                member_id = to_int_or_none(path.split("/")[-1])
                if member_id:
                    APP.db.update_member(member_id, APP.parse_post(self))
                self.redirect("/")
                return

            if path == "/admin/delete-multiple":
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8")
                try:
                    payload = json.loads(raw)
                    ids = [to_int_or_none(i) for i in payload.get("ids", [])]
                    ids = [i for i in ids if i]
                    for mid in ids:
                        APP.db.delete_member(mid)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"deleted": len(ids)}).encode())
                except Exception as ex:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": str(ex)}).encode())
                return

            if path == "/import/mngf/analyser":
                content_type = self.headers.get("Content-Type", "")
                fichier = None
                if content_type.startswith("multipart/form-data"):
                    _fields, files = APP.parse_multipart_form(self, content_type)
                    fichier = files.get("fichier")
                if not fichier or not fichier.get("content"):
                    self.send_html(APP.render_import_page(message="Aucun fichier reçu."))
                    return
                try:
                    raw = fichier["content"]
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8")
                    data = json.loads(raw)
                    report = APP.db.analyze_import(data)
                except Exception as ex:
                    self.send_html(APP.render_import_page(
                        message=f"Fichier illisible ou invalide : {ex}"))
                    return
                # Stocker les données pour l'étape de validation
                import uuid as _uuid
                token = _uuid.uuid4().hex
                APP._pending_imports[token] = data
                self.send_html(APP.render_import_review(report, token))
                return

            if path == "/import/mngf/appliquer":
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                fields_raw = urllib.parse.parse_qs(raw)
                def f1(k):
                    return (fields_raw.get(k, [""])[0]).strip()
                token = f1("token")
                data = APP._pending_imports.get(token)
                if not data:
                    self.send_html(APP.render_page(
                        message="Session d'import expirée. Recommencez l'import."))
                    return
                # Récupérer les décisions dec_<index>
                decisions = {}
                for k, v in fields_raw.items():
                    if k.startswith("dec_") and v:
                        decisions[k[4:]] = v[0]
                try:
                    res = APP.db.apply_import(data, decisions)
                finally:
                    APP._pending_imports.pop(token, None)
                msg = (f"Import terminé : {res['ajoutes']} ajouté(s), "
                       f"{res['mis_a_jour']} mis à jour, {res['ignores']} ignoré(s).")
                self.send_html(APP.render_page(message=msg))
                return

            if path == "/import/excel":
                content_type = self.headers.get("Content-Type", "")
                fichier = None
                if content_type.startswith("multipart/form-data"):
                    _fields, files = APP.parse_multipart_form(self, content_type)
                    fichier = files.get("excel_file")
                if not fichier or not fichier.get("content"):
                    self.send_html(APP.render_page(message="Aucun fichier Excel reçu."))
                    return
                try:
                    stats = APP.db.import_from_excel(fichier["content"])
                except Exception as ex:
                    self.send_html(APP.render_page(message=f"Échec de l'import Excel : {ex}"))
                    return
                msg = (
                    f"Import terminé : {stats['crees']} créé(s), {stats['maj']} mis à jour, "
                    f"{stats['ignores']} ignoré(s)."
                )
                if stats["erreurs"]:
                    msg += f" {len(stats['erreurs'])} erreur(s) : " + " | ".join(stats["erreurs"][:5])
                self.send_html(APP.render_page(message=msg))
                return

            self.send_error(404)

        except Exception as e:
            self.send_html(
                f"<h1>Erreur application</h1><pre>{escape(e)}</pre>",
                status=500,
            )

    def log_message(self, format, *args):
        return


def run_web_interface(port=PORT):
    import socket as _socket

    # État de la protection : si invalide, l'app démarre quand même mais
    # n'affiche que l'écran d'activation jusqu'à génération de mng.lic.
    APP.protection_ok = _protection_status()["ok"]

    # Essayer le port demande, puis les suivants si occupe (TIME_WAIT Windows)
    server = None
    for try_port in range(port, port + 10):
        try:
            server = HTTPServer((HOST, try_port), RequestHandler)
            server.socket.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
            port = try_port
            break
        except OSError:
            server = None
            continue

    if server is None:
        print("Impossible de lancer l'interface web locale.")
        print(f"Aucun port disponible entre {port} et {port + 9}.")
        print("Fermez les autres fenetres Python et reessayez.")
        return

    url = f"http://{HOST}:{port}"
    if APP.protection_ok:
        print(f"Interface lancee : {url}")
    else:
        print(f"⚠️  Ce PC n'est pas encore activé.")
        print(f"   Ouvrez {url} et cliquez sur « Activer ce PC ».")
    print("Pour arreter l'application : Ctrl + C")

    import threading
    import time as _time_mod

    def _open_browser():
        # Attendre 5s : laisser le temps a installer.bat d'ouvrir Chrome.
        # Si aucune requete n'arrive dans ce delai (lancement direct sans installer.bat),
        # on ouvre le navigateur automatiquement.
        _time_mod.sleep(5)
        if RequestHandler._first_request_time is None:
            webbrowser.open_new_tab(url)

    threading.Thread(target=_open_browser, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nApplication arrêtée.")
    finally:
        server.server_close()


class ConsoleApp:
    def __init__(self, db_file=DB_FILE):
        self.db = Database(db_file)
        PHOTOS_DIR.mkdir(exist_ok=True)

    def list_members(self):
        members = self.db.members()
        if not members:
            print("Aucun membre enregistré.")
            return
        for m in members:
            print(f"{m['id']} - {FamilyTreeGraph.full_name(m)}")

    def menu(self):
        while True:
            print("\nMode console minimal")
            print("1 - Lister les membres")
            print("0 - Quitter")
            choice = input("Votre choix : ").strip()
            if choice == "1":
                self.list_members()
            elif choice == "0":
                break


class CodexWorkflowAssistant:
    DEFAULT_STEPS = [
        "1) Ouvrir le dossier projet dans Codex.",
        "2) Lire le fichier principal (ex: main.py) et noter les objectifs.",
        "3) Faire une petite modification ciblée.",
        "4) Lancer les tests/checks.",
        "5) Commit + résumé des changements.",
    ]

    def __init__(self, state_file=WORKFLOW_STATE_FILE):
        self.state_file = Path(state_file)

    def load_state(self):
        if not self.state_file.exists():
            return {"current_step": 0, "steps": self.DEFAULT_STEPS, "history": []}
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"current_step": 0, "steps": self.DEFAULT_STEPS, "history": []}

    def save_state(self, state):
        self.state_file.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def status(self):
        state = self.load_state()
        steps = state["steps"]
        current = state["current_step"]
        print("\n=== Suivi Codex ===")
        for idx, step in enumerate(steps):
            marker = "✅" if idx < current else "➡️" if idx == current else "•"
            print(f"{marker} {step}")
        if current >= len(steps):
            print("\nParcours terminé. Vous pouvez relancer un cycle.")

    def next_step(self):
        state = self.load_state()
        if state["current_step"] < len(state["steps"]):
            done_step = state["steps"][state["current_step"]]
            state["history"].append(done_step)
            state["current_step"] += 1
            self.save_state(state)
            print(f"Étape validée : {done_step}")
        else:
            print("Tout est déjà terminé.")
        self.status()

    def reset(self):
        self.save_state({"current_step": 0, "steps": self.DEFAULT_STEPS, "history": []})
        print("Suivi réinitialisé.")
        self.status()

    def menu(self):
        while True:
            print("\nAssistant Codex")
            print("1 - Voir où j'en suis")
            print("2 - Valider l'étape en cours")
            print("3 - Recommencer le parcours")
            print("0 - Quitter")
            choice = input("Votre choix : ").strip()
            if choice == "1":
                self.status()
            elif choice == "2":
                self.next_step()
            elif choice == "3":
                self.reset()
            elif choice == "0":
                break
            else:
                print("Choix invalide.")


class DatabaseTests(unittest.TestCase):
    def test_add_update_delete_member(self):
        db = Database(":memory:")
        member_id = db.add_member({
            "prenom": "Ali", "nom": "Ben Salem", "sexe": "Homme", "naissance": "1950-01-01",
            "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "test", "photo_path": "", "gsm": "99111222", "profession": "Ingénieur",
        })
        self.assertEqual(db.get_member(member_id)["prenom"], "Ali")
        db.update_member(member_id, {
            "prenom": "Mohamed Ali", "nom": "Ben Salem", "sexe": "Homme", "naissance": "1950-01-01",
            "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "modifié", "photo_path": "photo.jpg", "gsm": "22333444", "profession": "Médecin",
        })
        self.assertEqual(db.get_member(member_id)["prenom"], "Mohamed Ali")
        self.assertEqual(db.get_member(member_id)["photo_path"], "photo.jpg")
        self.assertEqual(db.get_member(member_id)["gsm"], "22333444")
        self.assertEqual(db.get_member(member_id)["profession"], "Médecin")
        db.delete_member(member_id)
        self.assertIsNone(db.get_member(member_id))

    def test_parent_links_are_cleared_after_delete(self):
        db = Database(":memory:")
        father_id = db.add_member({"prenom": "Père", "nom": "", "sexe": "Homme", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        child_id = db.add_member({"prenom": "Enfant", "nom": "", "sexe": "", "naissance": "", "deces": "", "pere_id": father_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        db.delete_member(father_id)
        self.assertIsNone(db.get_member(child_id)["pere_id"])

    def test_dot_file_contains_family_links(self):
        db = Database(":memory:")
        father_id = db.add_member({"prenom": "Père", "nom": "Famille", "sexe": "Homme", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        child_id = db.add_member({"prenom": "Enfant", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": father_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        with tempfile.TemporaryDirectory() as tmp:
            dot_file = str(Path(tmp) / "test.dot")
            graph = FamilyTreeGraph(db, dot_file=dot_file, svg_file=str(Path(tmp) / "test.svg"))
            self.assertTrue(graph.generate_dot_file())
            content = Path(dot_file).read_text(encoding="utf-8")
            self.assertIn("Père Famille", content)
            self.assertIn("Enfant Famille", content)
            self.assertIn(f"m{father_id} -> m{child_id}", content)

    def test_to_int_or_none(self):
        self.assertIsNone(to_int_or_none(""))
        self.assertIsNone(to_int_or_none(None))
        self.assertEqual(to_int_or_none("12"), 12)

    def test_copy_photo_if_exists_returns_empty_for_missing_file(self):
        self.assertEqual(copy_photo_if_exists("fichier_inexistant_123456.jpg"), "")

    def test_page_contains_form_and_tree(self):
        db = Database(":memory:")
        db.add_member({"prenom": "Test", "nom": "Export", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        app = WebApp(":memory:")
        app.db = db
        app.graph = FamilyTreeGraph(db)
        page = app.render_page()
        self.assertIn("Ajouter un membre", page)
        self.assertIn("Test Export", page)
        self.assertIn("Arbre familial", page)
        self.assertIn("MNG e-Familia", page)
        # release note removed in redesign
        self.assertIn("Arbre familial", page)

    def test_page_has_single_global_print_and_fullscreen_controls(self):
        app = WebApp(":memory:")
        page = app.render_page()
        tree_selector = page[page.index('class="card tree-view-card tree-view-selector"'):page.index('</section>', page.index('class="card tree-view-card tree-view-selector"'))]

        self.assertGreaterEqual(page.count("Imprimer"), 1)
        self.assertGreaterEqual(page.count("Plein écran"), 1)
        self.assertIn("zoomGraph", page)  # zoom functions present
        self.assertIn('class="top-toolbar"', page)
        self.assertIn('function enterFullscreen', page)
        self.assertIn('function exitFullscreen', page)
        self.assertNotIn("Imprimer", tree_selector)
        self.assertNotIn("Plein écran", tree_selector)
        self.assertNotIn("Réduire", tree_selector)
        self.assertNotIn("Agrandir", tree_selector)
        self.assertNotIn("Appliquer l’affichage", tree_selector)

    def test_print_css_keeps_only_active_tree_visible(self):
        app = WebApp(":memory:")
        page = app.render_page()
        self.assertIn("@page", page)
        self.assertIn("@media print", page)
        self.assertIn(".tree-view-card", page)
        self.assertIn("#tree-print-area", page)
        self.assertIn("max-height: none !important", page)
        self.assertIn("overflow: visible !important", page)
        self.assertIn(".tree-display-panel", page)
        self.assertIn(".data-panel", page)  # data panel hidden in print
        self.assertIn("#fs-tree-container", page)

    def test_tree_branch_buttons_are_visible_above_tree_with_spouse_toggle(self):
        db = Database(":memory:")
        parent_id = db.add_member({"prenom": "Parent", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        app = WebApp(":memory:")
        app.db = db
        app.graph = FamilyTreeGraph(db)
        app.set_tree_scope("all", parent_id)

        page = app.render_page()
        tree_selector = page[page.index('class="card tree-view-card tree-view-selector"'):page.index('</section>', page.index('class="card tree-view-card tree-view-selector"'))]

        self.assertIn('id="tree-focus-selector"', tree_selector)
        self.assertIn("Ascendants", tree_selector)
        self.assertIn("Enfants et petits-enfants", tree_selector)
        self.assertIn("Frères et sœurs", tree_selector)
        self.assertIn('data-i18n="descendants"', tree_selector)
        self.assertIn("Afficher conjoints", tree_selector)
        self.assertIn("Masquer conjoints", tree_selector)
        self.assertIn("spouses=1", tree_selector)
        self.assertIn("spouses=0", tree_selector)


    def test_html_tree_renders_each_member_once_with_two_parents(self):
        db = Database(":memory:")
        father_id = db.add_member({"prenom": "Père", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        mother_id = db.add_member({"prenom": "Mère", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        db.add_member({"prenom": "Enfant", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": father_id, "mere_id": mother_id, "conjoint_id": None, "notes": "", "photo_path": ""})
        app = WebApp(":memory:")
        app.db = db
        app.graph = FamilyTreeGraph(db)

        html_tree = app.render_html_tree()

        self.assertEqual(html_tree.count("Père Famille"), 1)
        self.assertEqual(html_tree.count("Mère Famille"), 1)
        self.assertEqual(html_tree.count("Enfant Famille"), 1)

    def test_spouse_toggle_can_exclude_spouses_from_scoped_tree(self):
        db = Database(":memory:")
        parent_id = db.add_member({"prenom": "Parent", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        spouse_id = db.add_member({"prenom": "Conjoint", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        child_id = db.add_member({"prenom": "Enfant", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": parent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        db.set_spouses(parent_id, [spouse_id])
        app = WebApp(":memory:")
        app.db = db
        app.graph = FamilyTreeGraph(db)

        app.set_tree_scope("descendants", parent_id)
        app.set_include_spouses_in_tree("1")
        with_spouse = app.render_html_tree()
        self.assertIn("Conjoint Famille", with_spouse)
        self.assertIn("Enfant Famille", with_spouse)

        app.set_include_spouses_in_tree("0")
        without_spouse = app.render_html_tree()
        self.assertNotIn("Conjoint Famille", without_spouse)
        self.assertIn("Enfant Famille", without_spouse)

    def test_ancestor_and_descendant_buttons_filter_html_tree(self):
        db = Database(":memory:")
        grandparent_id = db.add_member({"prenom": "Grand", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        parent_id = db.add_member({"prenom": "Parent", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": grandparent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        child_id = db.add_member({"prenom": "Enfant", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": parent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        cousin_id = db.add_member({"prenom": "Cousin", "nom": "Famille", "sexe": "", "naissance": "", "deces": "", "pere_id": grandparent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        app = WebApp(":memory:")
        app.db = db
        app.graph = FamilyTreeGraph(db)

        all_page = app.render_page(member=db.get_member(parent_id))
        self.assertIn("Ascendants", all_page)
        self.assertIn("Descendants", all_page)

        app.set_tree_scope("ancestors", parent_id)
        ancestor_tree = app.render_html_tree()
        self.assertIn("Grand Famille", ancestor_tree)
        self.assertIn("Parent Famille", ancestor_tree)
        self.assertNotIn("Enfant Famille", ancestor_tree)
        self.assertNotIn("Cousin Famille", ancestor_tree)

        app.set_tree_scope("descendants", parent_id)
        descendant_tree = app.render_html_tree()
        self.assertIn("Parent Famille", descendant_tree)
        self.assertIn("Enfant Famille", descendant_tree)
        self.assertNotIn("Grand Famille", descendant_tree)
        self.assertNotIn("Cousin Famille", descendant_tree)

    def test_multipart_form_is_parsed_without_cgi(self):
        global PHOTOS_DIR
        old_photos_dir = PHOTOS_DIR
        try:
            with tempfile.TemporaryDirectory() as tmp:
                PHOTOS_DIR = Path(tmp) / "photos"
                app = WebApp(":memory:")
                boundary = "----MNGTestBoundary"
                body = (
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="prenom"\r\n\r\n'
                    "Fatima\r\n"
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="nom"\r\n\r\n'
                    "MNG\r\n"
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="photo_file"; filename="portrait.png"\r\n'
                    "Content-Type: image/png\r\n\r\n"
                ).encode("utf-8") + b"PNGDATA" + f"\r\n--{boundary}--\r\n".encode("utf-8")
                handler = type("Handler", (), {})()
                handler.headers = {
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Content-Length": str(len(body)),
                }
                handler.rfile = io.BytesIO(body)

                data = app.parse_post(handler)
                self.assertEqual(data["prenom"], "Fatima")
                self.assertEqual(data["nom"], "MNG")
                self.assertTrue(data["photo_path"].endswith("_portrait.png"))
                self.assertTrue(Path(data["photo_path"]).exists())
        finally:
            PHOTOS_DIR = old_photos_dir

    def test_no_external_gui_imports(self):
        content = Path(__file__).read_text(encoding="utf-8")
        import_lines = "\n".join(line.strip() for line in content.splitlines() if line.strip().startswith(("import ", "from ")))
        self.assertNotIn("tkinter", import_lines)
        self.assertNotIn("PyQt6", import_lines)
        self.assertNotIn("cgi", import_lines)

    def test_options_excludes_current_member(self):
        app = WebApp(":memory:")

        first = app.db.add_member({
            "prenom": "A",
            "nom": "",
            "sexe": "",
            "naissance": "",
            "deces": "",
            "pere_id": None,
            "mere_id": None,
            "conjoint_id": None,
            "notes": "",
            "photo_path": "",
            "gsm": "",
            "profession": "",
        })

        second = app.db.add_member({
            "prenom": "B",
            "nom": "",
            "sexe": "",
            "naissance": "",
            "deces": "",
            "pere_id": None,
            "mere_id": None,
            "conjoint_id": None,
            "notes": "",
            "photo_path": "",
            "gsm": "",
            "profession": "",
        })

        opts = app.options(excluded_id=first)
        self.assertNotIn(f"ID {first}", opts)
        self.assertIn(f"ID {second}", opts)

    def test_children_are_sorted_by_age_oldest_first(self):
        db = Database(":memory:")
        parent_id = db.add_member({"prenom": "Parent", "nom": "", "sexe": "", "naissance": "1960-01-01", "deces": "", "pere_id": None, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        younger_id = db.add_member({"prenom": "Jeune", "nom": "", "sexe": "", "naissance": "2010-01-01", "deces": "", "pere_id": parent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        older_id = db.add_member({"prenom": "Aine", "nom": "", "sexe": "", "naissance": "2000-01-01", "deces": "", "pere_id": parent_id, "mere_id": None, "conjoint_id": None, "notes": "", "photo_path": ""})
        app = WebApp(":memory:")
        app.db = db
        html_tree = app.render_html_tree()
        self.assertLess(html_tree.index("Aine"), html_tree.index("Jeune"))

    def member_data(self, prenom, sexe="", deces="", conjoint_id=None, spouse_ids=None):
        return {
            "prenom": prenom,
            "nom": "",
            "sexe": sexe,
            "naissance": "",
            "deces": deces,
            "pere_id": None,
            "mere_id": None,
            "conjoint_id": conjoint_id,
            "spouse_ids": spouse_ids or [],
            "notes": "",
            "photo_path": "",
            "gsm": "",
            "profession": "",
        }

    def test_civil_status_without_spouse_is_single(self):
        db = Database(":memory:")
        member_id = db.add_member(self.member_data("Solo", "Homme"))
        member = db.get_member(member_id)

        self.assertEqual(civil_status(member, db.get_spouses(member_id)), "Célibataire")

    def test_civil_status_man_with_living_spouse_is_married(self):
        db = Database(":memory:")
        spouse_id = db.add_member(self.member_data("Amina", "Femme"))
        member_id = db.add_member(self.member_data("Ali", "Homme", spouse_ids=[spouse_id]))

        self.assertEqual(civil_status(db.get_member(member_id), db.get_spouses(member_id)), "Marié")

    def test_civil_status_woman_with_living_spouse_is_married(self):
        db = Database(":memory:")
        spouse_id = db.add_member(self.member_data("Ali", "Homme"))
        member_id = db.add_member(self.member_data("Amina", "Femme", spouse_ids=[spouse_id]))

        self.assertEqual(civil_status(db.get_member(member_id), db.get_spouses(member_id)), "Mariée")

    def test_civil_status_man_with_deceased_spouse_is_widower(self):
        db = Database(":memory:")
        spouse_id = db.add_member(self.member_data("Amina", "Femme", deces="2020-01-01"))
        member_id = db.add_member(self.member_data("Ali", "Homme", spouse_ids=[spouse_id]))

        self.assertEqual(civil_status(db.get_member(member_id), db.get_spouses(member_id)), "Veuf")

    def test_civil_status_woman_with_deceased_spouse_is_widow(self):
        db = Database(":memory:")
        spouse_id = db.add_member(self.member_data("Ali", "Homme", deces="2020-01-01"))
        member_id = db.add_member(self.member_data("Amina", "Femme", spouse_ids=[spouse_id]))

        self.assertEqual(civil_status(db.get_member(member_id), db.get_spouses(member_id)), "Veuve")

    def test_mother_shown_as_couple_with_father_in_ancestors_mode(self):
        """Régression : quand père et mère sont conjoints, la mère doit apparaître
        comme mini-carte du père dans la section ancêtres, pas comme nœud séparé isolé."""
        db = Database(":memory:")
        mere_id = db.add_member(self.member_data("ASMA DRIDI", "Femme"))
        pere_id = db.add_member(self.member_data("MOH NACEUR", "Homme", spouse_ids=[mere_id]))
        focus_id = db.add_member({
            "prenom": "MOH IHEB", "nom": "", "sexe": "Homme",
            "naissance": "", "deces": "", "pere_id": pere_id, "mere_id": mere_id,
            "conjoint_id": None, "spouse_ids": [],
            "notes": "", "photo_path": "", "gsm": "", "profession": "",
        })

        app = WebApp(":memory:")
        app.db = db
        app.set_tree_scope("both", focus_id)
        app.set_include_spouses_in_tree(True)

        html_tree = app.render_html_tree()

        # Chacun doit apparaître exactement une fois
        self.assertEqual(html_tree.count("MOH NACEUR"), 1, "MOH NACEUR en double")
        self.assertEqual(html_tree.count("ASMA DRIDI"), 1, "ASMA DRIDI en double")

        # La mère doit être une mini-carte (spouse-card) attachée au père,
        # pas un anc-node indépendant contenant "ASMA DRIDI" sans être dans un spouse-card
        # → vérifier que ASMA DRIDI se trouve dans un spouse-card
        import re as _re
        spouse_card_blocks = _re.findall(
            r'<div class="person spouse-card[^"]*"[^>]*>.*?</div>', html_tree, _re.DOTALL
        )
        self.assertTrue(
            any("ASMA DRIDI" in b for b in spouse_card_blocks),
            "ASMA DRIDI devrait être dans une spouse-card (mini-carte) accolée au père"
        )

    def test_member_can_have_multiple_spouses(self):
        db = Database(":memory:")
        first_spouse_id = db.add_member(self.member_data("Amina", "Femme"))
        second_spouse_id = db.add_member(self.member_data("Leila", "Femme"))
        member_id = db.add_member(self.member_data("Ali", "Homme", spouse_ids=[first_spouse_id, second_spouse_id]))

        self.assertEqual(set(db.get_spouse_ids(member_id)), {first_spouse_id, second_spouse_id})
        self.assertEqual(len(db.spouse_relations()), 2)

    def test_legacy_conjoint_id_is_migrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE membres (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    prenom TEXT,
                    nom TEXT,
                    sexe TEXT,
                    naissance TEXT,
                    deces TEXT,
                    pere_id INTEGER,
                    mere_id INTEGER,
                    conjoint_id INTEGER,
                    notes TEXT,
                    photo_path TEXT,
                    gsm TEXT,
                    profession TEXT
                )
                """
            )
            conn.execute("INSERT INTO membres (id, prenom, conjoint_id) VALUES (1, 'Ali', 2)")
            conn.execute("INSERT INTO membres (id, prenom, conjoint_id) VALUES (2, 'Amina', NULL)")
            conn.commit()
            conn.close()

            db = Database(db_path)
            self.assertEqual(db.get_spouse_ids(1), [2])
            self.assertEqual(db.get_spouse_ids(2), [1])

    def test_delete_member_cleans_spouse_relations(self):
        db = Database(":memory:")
        spouse_id = db.add_member(self.member_data("Amina", "Femme"))
        member_id = db.add_member(self.member_data("Ali", "Homme", spouse_ids=[spouse_id]))

        db.delete_member(spouse_id)

        self.assertEqual(db.get_spouse_ids(member_id), [])
        self.assertEqual(len(db.spouse_relations()), 0)
        self.assertIsNone(db.get_member(member_id)["conjoint_id"])

    def test_graphviz_and_html_trees_work_with_multiple_spouses(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(":memory:")
            first_spouse_id = db.add_member(self.member_data("Amina", "Femme"))
            second_spouse_id = db.add_member(self.member_data("Leila", "Femme"))
            member_id = db.add_member(self.member_data("Ali", "Homme", spouse_ids=[first_spouse_id, second_spouse_id]))
            graph = FamilyTreeGraph(db, dot_file=str(Path(tmp) / "tree.dot"), svg_file=str(Path(tmp) / "tree.svg"))

            self.assertTrue(graph.generate_dot_file())
            dot = Path(graph.dot_file).read_text(encoding="utf-8")
            self.assertEqual(dot.count('label="conjoint"'), 2)

            app = WebApp(":memory:")
            app.db = db
            app.graph = graph
            html_tree = app.render_html_tree()
            self.assertIn("Ali", html_tree)
            self.assertIn("spouse-card", html_tree)

    def test_codex_assistant_creates_and_updates_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "assistant_state.json"
            assistant = CodexWorkflowAssistant(state_file=state_file)
            state = assistant.load_state()
            self.assertEqual(state["current_step"], 0)
            assistant.next_step()
            updated = assistant.load_state()
            self.assertEqual(updated["current_step"], 1)
            self.assertEqual(len(updated["history"]), 1)


def parse_port_argument():
    if "--port" in sys.argv:
        index = sys.argv.index("--port")
        if index + 1 < len(sys.argv):
            return int(sys.argv[index + 1])
    return PORT


def load_prophet_tree(db=None):
    """
    Charge l'arbre généalogique du Prophète Mohamed ﷺ — uniquement comme EXEMPLE.

    IMPORTANT : cet arbre ne doit JAMAIS être mélangé aux familles réelles de
    l'utilisateur. Il est donc chargé dans une base en mémoire isolée et n'écrit
    jamais dans famille.db. La consultation se fait via la page /prophet.
    """
    if db is None:
        # Base isolée en mémoire : on ne touche pas à la base de production.
        db = Database(":memory:")

    print("Chargement de l'arbre du Prophète Mohamed ﷺ…")

    # ── Ancêtres (de haut en bas) ───────────────────────────────────────────
    # Chaque entrée : (variable_name, prenom_fr, prenom_ar, nom_fr, nom_ar, naissance, deces, sexe, notes_fr)
    adnan_id = db.add_member({
        "prenom": "Adnan", "prenom_ar": "عدنان",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Ancêtre commun des tribus arabes du nord (Arabes adnanites).",
        "notes_ar": "جدّ القبائل العربية الشمالية (العرب العدنانيون).",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    maad_id = db.add_member({
        "prenom": "Maad", "prenom_ar": "معد",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": adnan_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils d'Adnan.", "notes_ar": "ابن عدنان.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    nizar_id = db.add_member({
        "prenom": "Nizar", "prenom_ar": "نزار",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": maad_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Maad ibn Adnan.", "notes_ar": "ابن معد بن عدنان.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    mudar_id = db.add_member({
        "prenom": "Mudar", "prenom_ar": "مضر",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": nizar_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Nizar.", "notes_ar": "ابن نزار.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    ilyas_id = db.add_member({
        "prenom": "Ilyas", "prenom_ar": "إلياس",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": mudar_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Mudar.", "notes_ar": "ابن مضر.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    mudrika_id = db.add_member({
        "prenom": "Mudrika", "prenom_ar": "مدركة",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": ilyas_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils d'Ilyas.", "notes_ar": "ابن إلياس.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    khuzayma_id = db.add_member({
        "prenom": "Khuzayma", "prenom_ar": "خزيمة",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": mudrika_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Mudrika.", "notes_ar": "ابن مدركة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    kinana_id = db.add_member({
        "prenom": "Kinana", "prenom_ar": "كنانة",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": khuzayma_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Khuzayma.", "notes_ar": "ابن خزيمة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    nadr_id = db.add_member({
        "prenom": "An-Nadr", "prenom_ar": "النضر",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": kinana_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Kinana.", "notes_ar": "ابن كنانة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    malik_id = db.add_member({
        "prenom": "Malik", "prenom_ar": "مالك",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": nadr_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils d'An-Nadr.", "notes_ar": "ابن النضر.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    fihr_id = db.add_member({
        "prenom": "Fihr (Quraysh)", "prenom_ar": "فهر (قريش)",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": malik_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Malik. Ancêtre éponyme de la tribu Quraysh.",
        "notes_ar": "ابن مالك. الجدّ الأعلى لقبيلة قريش.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    ghalib_id = db.add_member({
        "prenom": "Ghalib", "prenom_ar": "غالب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": fihr_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Fihr.", "notes_ar": "ابن فهر.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    luwayy_id = db.add_member({
        "prenom": "Luwayy", "prenom_ar": "لؤي",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": ghalib_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Ghalib.", "notes_ar": "ابن غالب.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    kab_id = db.add_member({
        "prenom": "Kaab", "prenom_ar": "كعب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": luwayy_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Luwayy.", "notes_ar": "ابن لؤي.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    murra_id = db.add_member({
        "prenom": "Murra", "prenom_ar": "مرة",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": kab_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Kaab.", "notes_ar": "ابن كعب.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    kilab_id = db.add_member({
        "prenom": "Kilab", "prenom_ar": "كلاب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": murra_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Murra.", "notes_ar": "ابن مرة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    qusayy_id = db.add_member({
        "prenom": "Qusayy", "prenom_ar": "قصي",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": kilab_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Kilab. Unificateur de la tribu Quraysh à La Mecque.",
        "notes_ar": "ابن كلاب. موحّد قبيلة قريش في مكة المكرمة.",
        "photo_path": "", "gsm": "", "profession": "Dirigeant de La Mecque",
        "est_decede": 1,
    })

    abd_manaf_id = db.add_member({
        "prenom": "Abd Manaf", "prenom_ar": "عبد مناف",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": qusayy_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Qusayy.", "notes_ar": "ابن قصي.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    hashim_id = db.add_member({
        "prenom": "Hashim", "prenom_ar": "هاشم",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": abd_manaf_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils d'Abd Manaf. Fondateur du clan Banu Hashim, connu pour sa générosité.",
        "notes_ar": "ابن عبد مناف. مؤسس بني هاشم، اشتهر بكرمه.",
        "photo_path": "", "gsm": "", "profession": "Chef du clan Banu Hashim",
        "est_decede": 1,
    })

    abd_muttalib_id = db.add_member({
        "prenom": "Abd al-Muttalib", "prenom_ar": "عبد المطلب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": hashim_id, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils de Hashim. Grand-père du Prophète ﷺ. Gardien de la Kaaba.",
        "notes_ar": "ابن هاشم. جدّ النبي ﷺ. سادن الكعبة المشرفة.",
        "photo_path": "", "gsm": "", "profession": "Gardien de la Kaaba",
        "est_decede": 1,
    })

    # ── Père et mère du Prophète ﷺ ──────────────────────────────────────────
    amina_id = db.add_member({
        "prenom": "Amina bint Wahb", "prenom_ar": "آمنة بنت وهب",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "ca. 549", "deces": "ca. 577",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Mère du Prophète Mohamed ﷺ. Décédée quand il avait 6 ans, à Al-Abwa.",
        "notes_ar": "والدة النبي محمد ﷺ. توفيت وهو في السادسة من عمره في الأبواء.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    abdallah_id = db.add_member({
        "prenom": "Abdullah ibn Abd al-Muttalib", "prenom_ar": "عبد الله بن عبد المطلب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "ca. 545", "deces": "ca. 570",
        "pere_id": abd_muttalib_id, "mere_id": None, "conjoint_id": None,
        "spouse_ids": [amina_id],
        "notes": "Père du Prophète Mohamed ﷺ. Décédé avant la naissance du Prophète, à Médine.",
        "notes_ar": "والد النبي محمد ﷺ. توفي قبل مولد النبي في المدينة المنورة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    # ── Le Prophète Mohamed ﷺ ───────────────────────────────────────────────
    prophet_id = db.add_member({
        "prenom": "Mohamed ﷺ", "prenom_ar": "محمد ﷺ",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "0570-04-22", "deces": "0632-06-08",
        "pere_id": abdallah_id, "mere_id": amina_id, "conjoint_id": None, "spouse_ids": [],
        "notes": (
            "Le Prophète de l'Islam. Né à La Mecque (570 apr. J.-C.), "
            "reçut la révélation à 40 ans, émigra à Médine en 622 (Hégire), "
            "décédé à Médine en 632. Surnommé Al-Amin (le fidèle)."
        ),
        "notes_ar": (
            "نبي الإسلام. وُلد في مكة المكرمة عام 570م، "
            "بُعث نبياً في الأربعين من عمره، هاجر إلى المدينة عام 622م (الهجرة النبوية)، "
            "وتوفي في المدينة المنورة عام 632م. لُقِّب بالأمين."
        ),
        "photo_path": "", "gsm": "", "profession": "Prophète de l'Islam",
        "est_decede": 1,
    })

    # ── Épouses du Prophète ﷺ ───────────────────────────────────────────────
    khadija_id = db.add_member({
        "prenom": "Khadija bint Khuwaylid", "prenom_ar": "خديجة بنت خويلد",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "0555-01-01", "deces": "0620-01-01",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": (
            "Première épouse du Prophète ﷺ. Première croyante de l'Islam. "
            "Marchande prospère de La Mecque. Mère de la plupart de ses enfants."
        ),
        "notes_ar": (
            "أول زوجات النبي ﷺ. أول من آمن بالإسلام. "
            "تاجرة ناجحة في مكة. أم أكثر أبنائه."
        ),
        "photo_path": "", "gsm": "", "profession": "Marchande",
        "est_decede": 1,
    })

    sawda_id = db.add_member({
        "prenom": "Sawda bint Zamaa", "prenom_ar": "سودة بنت زمعة",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Deuxième épouse du Prophète ﷺ.",
        "notes_ar": "الزوجة الثانية للنبي ﷺ.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    aisha_id = db.add_member({
        "prenom": "Aïcha bint Abi Bakr", "prenom_ar": "عائشة بنت أبي بكر",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "0614-01-01", "deces": "0678-01-01",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": (
            "Troisième épouse du Prophète ﷺ, fille d'Abu Bakr As-Siddiq. "
            "Savante de l'Islam, source de nombreux hadiths."
        ),
        "notes_ar": (
            "الزوجة الثالثة للنبي ﷺ، ابنة أبي بكر الصديق. "
            "عالمة بارزة في الإسلام، روت عدداً كبيراً من الأحاديث."
        ),
        "photo_path": "", "gsm": "", "profession": "Savante, enseignante",
        "est_decede": 1,
    })

    hafsa_id = db.add_member({
        "prenom": "Hafsa bint Omar", "prenom_ar": "حفصة بنت عمر",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Quatrième épouse du Prophète ﷺ, fille d'Omar ibn al-Khattab. Gardienne du premier Coran écrit.",
        "notes_ar": "الزوجة الرابعة للنبي ﷺ، ابنة عمر بن الخطاب. حافظة أول مصحف مكتوب.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    zaynab_bint_khuzayma_id = db.add_member({
        "prenom": "Zaynab bint Khuzayma", "prenom_ar": "زينب بنت خزيمة",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Cinquième épouse du Prophète ﷺ. Surnommée « Mère des pauvres » pour sa générosité.",
        "notes_ar": "الزوجة الخامسة للنبي ﷺ. لُقِّبت بـ«أم المساكين» لكرمها.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    umm_salama_id = db.add_member({
        "prenom": "Umm Salama", "prenom_ar": "أم سلمة",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Sixième épouse du Prophète ﷺ. Sage conseillère, source de nombreux hadiths.",
        "notes_ar": "الزوجة السادسة للنبي ﷺ. مستشارة حكيمة وراوية كثير من الأحاديث.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    zaynab_bint_jahsh_id = db.add_member({
        "prenom": "Zaynab bint Jahsh", "prenom_ar": "زينب بنت جحش",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Septième épouse du Prophète ﷺ. Cousine du Prophète.",
        "notes_ar": "الزوجة السابعة للنبي ﷺ. ابنة عمة النبي.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    juwayriya_id = db.add_member({
        "prenom": "Juwayriya bint al-Harith", "prenom_ar": "جويرية بنت الحارث",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Huitième épouse du Prophète ﷺ.",
        "notes_ar": "الزوجة الثامنة للنبي ﷺ.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    umm_habiba_id = db.add_member({
        "prenom": "Umm Habiba", "prenom_ar": "أم حبيبة",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Neuvième épouse du Prophète ﷺ. Fille d'Abu Sufyan.",
        "notes_ar": "الزوجة التاسعة للنبي ﷺ. ابنة أبي سفيان.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    safiyya_id = db.add_member({
        "prenom": "Safiyya bint Huyayy", "prenom_ar": "صفية بنت حيي",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Dixième épouse du Prophète ﷺ. D'origine juive, issue des Banu Nadir.",
        "notes_ar": "الزوجة العاشرة للنبي ﷺ. من أصل يهودي، من بني النضير.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    maymuna_id = db.add_member({
        "prenom": "Maymuna bint al-Harith", "prenom_ar": "ميمونة بنت الحارث",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Onzième épouse du Prophète ﷺ. Dernière femme qu'il épousa.",
        "notes_ar": "الزوجة الحادية عشرة للنبي ﷺ. آخر من تزوجها.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    # Associer toutes les épouses au Prophète
    all_wives = [
        khadija_id, sawda_id, aisha_id, hafsa_id,
        zaynab_bint_khuzayma_id, umm_salama_id, zaynab_bint_jahsh_id,
        juwayriya_id, umm_habiba_id, safiyya_id, maymuna_id,
    ]
    db.set_spouses(prophet_id, all_wives)

    # ── Enfants du Prophète ﷺ ───────────────────────────────────────────────
    # Tous nés de Khadija, sauf Ibrahim (né de Maria al-Qibtiyya)

    qasim_id = db.add_member({
        "prenom": "Al-Qasim", "prenom_ar": "القاسم",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Premier fils du Prophète ﷺ et Khadija. Décédé en bas âge.",
        "notes_ar": "أول أبناء النبي ﷺ من خديجة. توفي صغيراً.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    zaynab_bint_prophet_id = db.add_member({
        "prenom": "Zaynab", "prenom_ar": "زينب",
        "nom": "bint Muhammad", "nom_ar": "بنت محمد",
        "sexe": "Femme", "naissance": "", "deces": "0629-01-01",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fille aînée du Prophète ﷺ et Khadija.",
        "notes_ar": "أكبر بنات النبي ﷺ من خديجة.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    ruqayya_id = db.add_member({
        "prenom": "Ruqayya", "prenom_ar": "رقية",
        "nom": "bint Muhammad", "nom_ar": "بنت محمد",
        "sexe": "Femme", "naissance": "", "deces": "0624-01-01",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fille du Prophète ﷺ et Khadija. Épouse d'Uthman ibn Affan.",
        "notes_ar": "بنت النبي ﷺ من خديجة. زوجة عثمان بن عفان.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    umm_kulthum_id = db.add_member({
        "prenom": "Umm Kulthum", "prenom_ar": "أم كلثوم",
        "nom": "bint Muhammad", "nom_ar": "بنت محمد",
        "sexe": "Femme", "naissance": "", "deces": "0630-01-01",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fille du Prophète ﷺ et Khadija. Épouse d'Uthman ibn Affan après le décès de Ruqayya.",
        "notes_ar": "بنت النبي ﷺ من خديجة. تزوجها عثمان بن عفان بعد وفاة رقية.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    fatima_id = db.add_member({
        "prenom": "Fatima az-Zahra", "prenom_ar": "فاطمة الزهراء",
        "nom": "bint Muhammad", "nom_ar": "بنت محمد",
        "sexe": "Femme", "naissance": "0606-01-01", "deces": "0632-01-01",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": (
            "Fille bien-aimée du Prophète ﷺ et Khadija. Épouse d'Ali ibn Abi Talib. "
            "Mère d'Al-Hassan et Al-Hussayn. Surnommée Az-Zahra (la resplendissante)."
        ),
        "notes_ar": (
            "الابنة المحبوبة للنبي ﷺ من خديجة. زوجة علي بن أبي طالب. "
            "أم الحسن والحسين. لُقِّبت بالزهراء."
        ),
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    abdullah_ibn_prophet_id = db.add_member({
        "prenom": "Abdullah (At-Tayyib)", "prenom_ar": "عبد الله (الطيب)",
        "nom": "ibn Muhammad", "nom_ar": "ابن محمد",
        "sexe": "Homme", "naissance": "", "deces": "",
        "pere_id": prophet_id, "mere_id": khadija_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils du Prophète ﷺ et Khadija, surnommé At-Tayyib et At-Tahir. Décédé en bas âge.",
        "notes_ar": "ابن النبي ﷺ من خديجة، لُقِّب بالطيب والطاهر. توفي صغيراً.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    # Ibrahim : né de Maria al-Qibtiyya
    maria_id = db.add_member({
        "prenom": "Maria al-Qibtiyya", "prenom_ar": "مارية القبطية",
        "nom": "", "nom_ar": "",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [],
        "notes": "Mère d'Ibrahim, fils du Prophète ﷺ. Originaire d'Égypte.",
        "notes_ar": "أم إبراهيم ابن النبي ﷺ. أصلها من مصر.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    ibrahim_id = db.add_member({
        "prenom": "Ibrahim", "prenom_ar": "إبراهيم",
        "nom": "ibn Muhammad", "nom_ar": "ابن محمد",
        "sexe": "Homme", "naissance": "0630-01-01", "deces": "0632-01-01",
        "pere_id": prophet_id, "mere_id": maria_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Fils du Prophète ﷺ et de Maria al-Qibtiyya. Décédé à 18 mois.",
        "notes_ar": "ابن النبي ﷺ من مارية القبطية. توفي وعمره 18 شهراً.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    # ── Petits-enfants : enfants de Fatima et Ali ───────────────────────────
    ali_id = db.add_member({
        "prenom": "Ali ibn Abi Talib", "prenom_ar": "علي بن أبي طالب",
        "nom": "", "nom_ar": "",
        "sexe": "Homme", "naissance": "0600-01-01", "deces": "0661-01-01",
        "pere_id": None, "mere_id": None, "conjoint_id": None, "spouse_ids": [fatima_id],
        "notes": (
            "Cousin et gendre du Prophète ﷺ. Quatrième calife de l'Islam. "
            "Époux de Fatima az-Zahra."
        ),
        "notes_ar": (
            "ابن عم النبي ﷺ وصهره. الخليفة الرابع في الإسلام. "
            "زوج فاطمة الزهراء."
        ),
        "photo_path": "", "gsm": "", "profession": "Calife, guerrier",
        "est_decede": 1,
    })

    hasan_id = db.add_member({
        "prenom": "Al-Hassan", "prenom_ar": "الحسن",
        "nom": "ibn Ali", "nom_ar": "بن علي",
        "sexe": "Homme", "naissance": "0624-01-01", "deces": "0670-01-01",
        "pere_id": ali_id, "mere_id": fatima_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Petit-fils du Prophète ﷺ. Fils de Fatima et Ali. Cinquième calife.",
        "notes_ar": "حفيد النبي ﷺ. ابن فاطمة وعلي. الخليفة الخامس.",
        "photo_path": "", "gsm": "", "profession": "Calife",
        "est_decede": 1,
    })

    hussayn_id = db.add_member({
        "prenom": "Al-Hussayn", "prenom_ar": "الحسين",
        "nom": "ibn Ali", "nom_ar": "بن علي",
        "sexe": "Homme", "naissance": "0626-01-01", "deces": "0680-10-10",
        "pere_id": ali_id, "mere_id": fatima_id, "conjoint_id": None, "spouse_ids": [],
        "notes": (
            "Petit-fils du Prophète ﷺ. Fils de Fatima et Ali. "
            "Martyr de Karbala (680 apr. J.-C.), vénéré dans tout l'Islam."
        ),
        "notes_ar": (
            "حفيد النبي ﷺ. ابن فاطمة وعلي. "
            "شهيد كربلاء (680م)، يُعظَّم في كل أرجاء العالم الإسلامي."
        ),
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    zaynab_bint_ali_id = db.add_member({
        "prenom": "Zaynab", "prenom_ar": "زينب",
        "nom": "bint Ali", "nom_ar": "بنت علي",
        "sexe": "Femme", "naissance": "0626-01-01", "deces": "0682-01-01",
        "pere_id": ali_id, "mere_id": fatima_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Petite-fille du Prophète ﷺ. Témoin de la bataille de Karbala.",
        "notes_ar": "حفيدة النبي ﷺ. شاهدة على معركة كربلاء.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    umm_kulthum_bint_ali_id = db.add_member({
        "prenom": "Umm Kulthum", "prenom_ar": "أم كلثوم",
        "nom": "bint Ali", "nom_ar": "بنت علي",
        "sexe": "Femme", "naissance": "", "deces": "",
        "pere_id": ali_id, "mere_id": fatima_id, "conjoint_id": None, "spouse_ids": [],
        "notes": "Petite-fille du Prophète ﷺ. Fille de Fatima et Ali.",
        "notes_ar": "حفيدة النبي ﷺ. ابنة فاطمة وعلي.",
        "photo_path": "", "gsm": "", "profession": "",
        "est_decede": 1,
    })

    # ── Cohérence état civil : toute personne ayant une descendance a forcément
    # été mariée. On marque donc "Marié(e)" tout membre qui a au moins un enfant
    # et dont l'état civil n'est pas déjà renseigné (évite le "Célibataire" absurde
    # sur les ascendants/descendants).
    parents_ids = set()
    for row in db.conn.execute(
        "SELECT pere_id FROM membres WHERE pere_id IS NOT NULL"
    ).fetchall():
        parents_ids.add(row[0])
    for row in db.conn.execute(
        "SELECT mere_id FROM membres WHERE mere_id IS NOT NULL"
    ).fetchall():
        parents_ids.add(row[0])
    for pid in parents_ids:
        m = db.get_member(pid)
        if not m:
            continue
        try:
            ec = (m["etat_civil"] or "").strip() if "etat_civil" in m.keys() else ""
        except Exception:
            ec = ""
        if ec and ec not in ("Décédé", "Décédée"):
            continue  # déjà un état civil pertinent
        sexe = (m["sexe"] or "").strip()
        statut = "Mariée" if sexe == "Femme" else "Marié"
        db.conn.execute(
            "UPDATE membres SET etat_civil = ? WHERE id = ?", (statut, pid)
        )
    db.conn.commit()

    total = db.conn.execute("SELECT COUNT(*) FROM membres").fetchone()[0]
    print(f"✅ Arbre du Prophète Mohamed ﷺ chargé avec succès.")
    print(f"   {total} membre(s) au total dans la base de données.")
    print(f"   Couvre : Adnan → Hashim → Abd al-Muttalib → le Prophète ﷺ,")
    print(f"   ses 11 épouses, ses 7 enfants et 4 petits-enfants de Fatima.")
    return db


if __name__ == "__main__":
    if "--test" in sys.argv:
        unittest.main(argv=[sys.argv[0]])
    elif "--version" in sys.argv:
        # Sortie simple, lisible par un script (installer.bat).
        print(f"MNG_E_FAMILIA_VERSION={APP_VERSION}")
    elif "--empreinte" in sys.argv:
        print("Empreinte de ce PC (à envoyer à l'éditeur pour obtenir une licence) :")
        print(_get_machine_fingerprint())
    elif "--genintegrity" in sys.argv:
        generate_integrity()
        print("Hash d'intégrité mis à jour.")
    elif "--purge-prophet" in sys.argv:
        import shutil as _shutil
        from datetime import datetime as _dt
        db = Database()
        ms = db.members()
        by_id = {m["id"]: m for m in ms}

        # Racine non ambiguë : le prénom de l'exemple est littéralement « Mohamed ﷺ ».
        root = next(
            (m["id"] for m in ms if "ﷺ" in (m["prenom"] or "") and "Mohamed" in (m["prenom"] or "")),
            None,
        )
        candidates = []
        if root is not None:
            # Composant connexe : tous les membres reliés au Prophète par
            # filiation (père/mère/enfants) ou mariage. Les familles réelles,
            # non reliées au Prophète, ne sont jamais touchées.
            children = {}
            for m in ms:
                for pid in (m["pere_id"], m["mere_id"]):
                    if pid:
                        children.setdefault(pid, []).append(m["id"])
            spouses = {}
            for r in db.spouse_relations():
                spouses.setdefault(r["membre_id"], []).append(r["conjoint_id"])
                spouses.setdefault(r["conjoint_id"], []).append(r["membre_id"])
            seen = {root}
            stack = [root]
            while stack:
                cur = stack.pop()
                m = by_id.get(cur)
                if not m:
                    continue
                voisins = [m["pere_id"], m["mere_id"]] + children.get(cur, []) + spouses.get(cur, [])
                for v in voisins:
                    if v and v not in seen:
                        seen.add(v)
                        stack.append(v)
            candidates = [by_id[i] for i in seen if i in by_id]

        if not candidates:
            print("Aucun membre de l'exemple (Prophète ﷺ) trouvé dans famille.db. Rien à faire.")
        else:
            print(f"{len(candidates)} membre(s) identifié(s) comme appartenant à l'exemple du Prophète ﷺ :")
            for m in sorted(candidates, key=lambda x: x["id"]):
                print(f"  - ID {m['id']} : {FamilyTreeGraph.full_name(m)}")
            backup = f"famille.db.backup-{_dt.now().strftime('%Y%m%d-%H%M%S')}"
            try:
                _shutil.copyfile(DB_FILE, backup)
                print(f"\nSauvegarde créée : {backup}")
            except Exception as e:
                print(f"\n⚠️ Impossible de créer la sauvegarde ({e}). Abandon par sécurité.")
                sys.exit(1)
            rep = input(f"\nSupprimer ces {len(candidates)} membre(s) de famille.db ? (oui/non) : ").strip().lower()
            if rep in ("oui", "o", "yes", "y"):
                for m in candidates:
                    db.delete_member(m["id"])
                print(f"✅ {len(candidates)} membre(s) supprimé(s). Sauvegarde conservée dans {backup}.")
            else:
                print("Annulé. Aucune suppression effectuée.")
    elif "--demo-prophet" in sys.argv:
        print(
            "L'arbre du Prophète Mohamed ﷺ est un EXEMPLE et n'est PAS ajouté à "
            "vos familles.\n"
            "Pour le consulter, lancez l'application puis ouvrez la page /prophet "
            "(bouton ☪ dans la barre du haut) :\n"
            "    python main.py   →   http://127.0.0.1:8000/prophet"
        )
    elif "--fix-moh" in sys.argv:
        db = Database()
        changed = db.replace_exact_prenom("MOH", "Mohamed")
        if changed:
            print(f"{len(changed)} prénom(s) corrigé(s) :")
            for mid, old, new in changed:
                print(f"  - ID {mid} : « {old} » → « {new} »")
        else:
            print("Aucun prénom contenant le mot « MOH » trouvé.")
    elif "--console" in sys.argv:
        ConsoleApp().menu()
    elif "--assistant" in sys.argv:
        CodexWorkflowAssistant().menu()
    else:
        run_web_interface(parse_port_argument())