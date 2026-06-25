"""
licence_admin.py — INTERFACE ÉDITEUR de gestion des licences MNG e-Familia
═══════════════════════════════════════════════════════════════════════════
   ⚠️  OUTIL PRIVÉ — À NE JAMAIS DISTRIBUER AUX CLIENTS.
   Il contient (via cle_privee.txt) de quoi générer toutes les licences.
═══════════════════════════════════════════════════════════════════════════

Prérequis :
    pip install cryptography

LANCEMENT (interface web, recommandé) :
    python licence_admin.py
    → ouvre http://127.0.0.1:8765 dans le navigateur

LIGNE DE COMMANDE (secours) :
    python licence_admin.py --nouvelle-cle
    python licence_admin.py --client "Nom" --empreinte <EMPREINTE> --mois 12
═══════════════════════════════════════════════════════════════════════════
"""

import argparse
import base64
import html
import json
import sqlite3
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).parent
PRIVATE_KEY_FILE = BASE_DIR / "cle_privee.txt"
REGISTRY_DB = BASE_DIR / "licences.db"
HOST = "127.0.0.1"
PORT = 8765

# ─────────────────────────────────────────────────────────────────────────
# COHÉRENCE AVEC main.py
# Ces deux valeurs DOIVENT correspondre à celles de main.py :
#   APP_VERSION           : version applicative (informative)
#   LICENSE_FORMAT_VERSION : format des clés de licence (vérifié par l'app)
# Si vous changez le format de licence dans main.py, changez-le ici aussi.
# ─────────────────────────────────────────────────────────────────────────
APP_VERSION = "1.56"
LICENSE_FORMAT_VERSION = 1


# ═════════════════════════════════════════════════════════════════════════
# CRYPTO : paire de clés + génération de licence
# ═════════════════════════════════════════════════════════════════════════

def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def public_key_exists() -> bool:
    return PRIVATE_KEY_FILE.exists()


def get_public_key_b64() -> str:
    """Dérive la clé publique (base64) à partir de la clé privée enregistrée."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    priv_raw = base64.b64decode(PRIVATE_KEY_FILE.read_text(encoding="utf-8").strip())
    priv = Ed25519PrivateKey.from_private_bytes(priv_raw)
    pub_raw = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(pub_raw).decode()


def create_keypair(force: bool = False) -> str:
    """Crée une nouvelle paire de clés. Retourne la clé publique (base64)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    if PRIVATE_KEY_FILE.exists() and not force:
        raise FileExistsError("Une clé privée existe déjà.")

    priv = Ed25519PrivateKey.generate()
    priv_raw = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    PRIVATE_KEY_FILE.write_text(base64.b64encode(priv_raw).decode(), encoding="utf-8")
    return get_public_key_b64()


def generate_license_key(client: str, empreinte: str, mois: int) -> dict:
    """
    Génère une clé de licence signée. Retourne un dict avec la clé et ses infos.
    Lève ValueError si les entrées sont invalides.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    client = (client or "").strip()
    empreinte = (empreinte or "").strip().replace(" ", "").replace("\n", "")
    if not client:
        raise ValueError("Le nom du client est obligatoire.")
    if len(empreinte) < 16:
        raise ValueError("Empreinte invalide (trop courte). Vérifiez le copier-coller.")
    if mois < 1:
        raise ValueError("La durée doit être d'au moins 1 mois.")

    if not PRIVATE_KEY_FILE.exists():
        raise ValueError("Aucune clé privée. Créez d'abord votre paire de clés.")

    priv_raw = base64.b64decode(PRIVATE_KEY_FILE.read_text(encoding="utf-8").strip())
    priv = Ed25519PrivateKey.from_private_bytes(priv_raw)

    expire = (date.today() + timedelta(days=int(mois * 30.5))).isoformat()
    payload = {"client": client, "fingerprint": empreinte, "expire": expire,
               "version": LICENSE_FORMAT_VERSION}
    payload_raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    signature = priv.sign(payload_raw)
    cle = _b64url_encode(payload_raw) + "." + _b64url_encode(signature)

    return {"key": cle, "client": client, "fingerprint": empreinte, "expire": expire}


# ═════════════════════════════════════════════════════════════════════════
# REGISTRE : base SQLite des licences émises
# ═════════════════════════════════════════════════════════════════════════

class Registry:
    def __init__(self, db_file=REGISTRY_DB):
        self.conn = sqlite3.connect(str(db_file), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS licences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                expire TEXT NOT NULL,
                mois INTEGER,
                cle TEXT NOT NULL,
                note TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                mode_paiement TEXT,
                montant TEXT,
                date_paiement TEXT
            )
        """)
        self.conn.commit()
        # Migration : ajouter les colonnes si elles n'existent pas (base existante)
        existing = {r[1] for r in self.conn.execute("PRAGMA table_info(licences)").fetchall()}
        for col, typedef in [
            ("mode_paiement", "TEXT"),
            ("montant", "TEXT"),
            ("date_paiement", "TEXT"),
        ]:
            if col not in existing:
                self.conn.execute(f"ALTER TABLE licences ADD COLUMN {col} {typedef}")
        self.conn.commit()

    def add(self, client, fingerprint, expire, mois, cle, note="",
            mode_paiement="", montant="", date_paiement=""):
        self.conn.execute(
            "INSERT INTO licences (client, fingerprint, expire, mois, cle, note, "
            "mode_paiement, montant, date_paiement) VALUES (?,?,?,?,?,?,?,?,?)",
            (client, fingerprint, expire, mois, cle, note,
             mode_paiement, montant, date_paiement),
        )
        self.conn.commit()

    def all(self):
        return self.conn.execute(
            "SELECT * FROM licences ORDER BY created_at DESC, id DESC"
        ).fetchall()

    def get(self, lic_id):
        return self.conn.execute(
            "SELECT * FROM licences WHERE id = ?", (lic_id,)
        ).fetchone()

    def delete(self, lic_id):
        self.conn.execute("DELETE FROM licences WHERE id = ?", (lic_id,))
        self.conn.commit()

    def delete_all(self):
        self.conn.execute("DELETE FROM licences")
        self.conn.commit()


REG = None  # initialisé au lancement du serveur


# ═════════════════════════════════════════════════════════════════════════
# INTERFACE WEB
# ═════════════════════════════════════════════════════════════════════════

PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gestion des licences — MNG e-Familia</title>
<style>
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:'Segoe UI',system-ui,sans-serif; background:#eef2f7;
    color:#1e3a5f; padding:24px; }}
  .wrap {{ max-width:1000px; margin:0 auto; }}
  h1 {{ font-size:24px; margin:0 0 4px; }}
  .lead {{ color:#5a7184; margin-bottom:24px; font-size:14px; }}
  .card {{ background:#fff; border-radius:14px; padding:24px; margin-bottom:20px;
    box-shadow:0 4px 16px rgba(30,58,95,.08); }}
  .card h2 {{ font-size:17px; margin:0 0 16px; display:flex; align-items:center; gap:8px; }}
  label {{ display:block; font-size:13px; font-weight:600; margin:12px 0 5px; color:#37475a; }}
  input, textarea {{ width:100%; padding:10px 12px; border:1px solid #d8e0ea;
    border-radius:8px; font-size:14px; font-family:inherit; }}
  textarea {{ font-family:monospace; font-size:12px; resize:vertical; min-height:64px; }}
  .row {{ display:flex; gap:14px; flex-wrap:wrap; }}
  .row > div {{ flex:1; min-width:180px; }}
  button {{ padding:11px 18px; border:0; border-radius:9px; font-size:14px; font-weight:600;
    cursor:pointer; background:#2d5a8a; color:#fff; transition:.15s; margin-top:14px; }}
  button:hover {{ background:#1e3a5f; }}
  button.sec {{ background:#5a7184; }} button.sec:hover {{ background:#465a6e; }}
  button.danger {{ background:#c0392b; }} button.danger:hover {{ background:#922b21; }}
  button.mini {{ padding:6px 12px; font-size:12px; margin-top:0; }}
  .msg {{ padding:12px 14px; border-radius:9px; font-size:14px; margin-top:14px; display:none; }}
  .msg.show {{ display:block; }}
  .msg.ok {{ background:#e6f7ee; color:#1a7a47; }}
  .msg.err {{ background:#fde8e8; color:#b32424; }}
  .keybox {{ background:#f4f7fb; border:1px solid #d8e0ea; border-radius:8px; padding:12px;
    font-family:monospace; font-size:12px; word-break:break-all; margin-top:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ text-align:left; padding:9px 10px; border-bottom:1px solid #eef2f7; }}
  th {{ color:#5a7184; font-size:12px; text-transform:uppercase; letter-spacing:.3px; }}
  tr:hover td {{ background:#f9fbfd; }}
  .badge {{ display:inline-block; padding:2px 9px; border-radius:20px; font-size:11px; font-weight:600; }}
  .badge.active {{ background:#e6f7ee; color:#1a7a47; }}
  .badge.soon {{ background:#fff4e5; color:#9a5b00; }}
  .badge.expired {{ background:#fde8e8; color:#b32424; }}
  .fp {{ font-family:monospace; font-size:11px; color:#8595a8; }}
  .warn {{ background:#fff4e5; color:#9a5b00; padding:14px 16px; border-radius:10px;
    font-size:13px; line-height:1.5; margin-bottom:20px; }}
  .empty {{ text-align:center; color:#8595a8; padding:30px; font-size:14px; }}
  .actions {{ display:flex; gap:6px; }}
</style></head>
<body><div class="wrap">
  <h1>🔑 Gestion des licences</h1>
  <div class="lead">MNG e-Familia v{app_version} — outil éditeur (format de licence v{fmt_version}).
    Générez et suivez les licences clients.</div>

  {key_section}

  <div class="card">
    <h2>➕ Générer une licence</h2>
    <div class="row">
      <div>
        <label>Nom du client</label>
        <input id="client" placeholder="Ex : Ahmed Ayari">
      </div>
      <div>
        <label>Durée (mois)</label>
        <input id="mois" type="number" value="12" min="1">
      </div>
    </div>
    <div class="row">
      <div>
        <label>Mode de paiement</label>
        <select id="mode_paiement" style="width:100%;padding:10px 12px;border:1px solid #d8e0ea;border-radius:8px;font-size:14px;font-family:inherit;">
          <option value="">— choisir —</option>
          <option value="Espèces">Espèces</option>
          <option value="Virement">Virement bancaire</option>
          <option value="Chèque">Chèque</option>
          <option value="D17">D17</option>
          <option value="Flouci">Flouci</option>
          <option value="Konnect">Konnect</option>
          <option value="WhatsApp Pay">WhatsApp Pay</option>
          <option value="Autre">Autre</option>
        </select>
      </div>
      <div>
        <label>Montant payé (TND)</label>
        <input id="montant" type="number" step="0.001" min="0" placeholder="Ex : 150.000">
      </div>
      <div>
        <label>Date de paiement</label>
        <input id="date_paiement" type="date">
      </div>
    </div>
    <label>Empreinte du PC (envoyée par le client)</label>
    <textarea id="empreinte" placeholder="Collez ici l'empreinte reçue du client..."></textarea>
    <label>Note (facultatif)</label>
    <input id="note" placeholder="Ex : contact WhatsApp, remise accordée...">
    <button onclick="genLicense()" {gen_disabled}>Générer la licence</button>
    <div id="genmsg" class="msg"></div>
    <div id="keyresult" style="display:none;">
      <label>Clé d'activation — à envoyer au client :</label>
      <div class="keybox" id="keytext"></div>
      <button class="sec mini" onclick="copyKey()" style="margin-top:10px;">📋 Copier la clé</button>
    </div>
  </div>

  <div class="card">
    <h2 style="justify-content:space-between;">
      <span>📋 Licences émises ({count})</span>
      <button class="danger mini" onclick="deleteAllLicences()" style="margin-top:0;" {del_all_disabled}>🗑 Supprimer tout</button>
    </h2>
    {registry_table}
  </div>
</div>
<script>
async function post(url, data) {{
  const r = await fetch(url, {{ method:'POST', headers:{{'Content-Type':'application/json'}},
    body: JSON.stringify(data || {{}}) }});
  return r.json();
}}
function show(id, ok, txt) {{
  const m = document.getElementById(id);
  m.className = 'msg show ' + (ok ? 'ok' : 'err');
  m.textContent = (ok ? '✅ ' : '❌ ') + txt;
}}
async function genLicense() {{
  const client = document.getElementById('client').value.trim();
  const empreinte = document.getElementById('empreinte').value.trim();
  const mois = parseInt(document.getElementById('mois').value) || 12;
  const note = document.getElementById('note').value.trim();
  const mode_paiement = document.getElementById('mode_paiement').value.trim();
  const montant = document.getElementById('montant').value.trim();
  const date_paiement = document.getElementById('date_paiement').value.trim();
  if (!client || !empreinte) {{ show('genmsg', false, 'Nom du client et empreinte obligatoires.'); return; }}
  const d = await post('/api/generate', {{ client, empreinte, mois, note, mode_paiement, montant, date_paiement }});
  if (d.ok) {{
    document.getElementById('keytext').textContent = d.key;
    document.getElementById('keyresult').style.display = 'block';
    show('genmsg', true, 'Licence pour ' + d.client + ', expire le ' + d.expire + '.');
    setTimeout(function() {{ location.reload(); }}, 1800);
  }} else {{
    show('genmsg', false, d.error || 'Erreur.');
  }}
}}
function copyKey() {{
  const k = document.getElementById('keytext').textContent.trim();
  navigator.clipboard.writeText(k).then(function() {{
    const b = event.target; const t = b.textContent;
    b.textContent = '✅ Copié !'; setTimeout(function() {{ b.textContent = t; }}, 1500);
  }});
}}
async function renew(id) {{
  const mois = prompt('Renouveler pour combien de mois ?', '12');
  if (!mois) return;
  const d = await post('/api/renew', {{ id: id, mois: parseInt(mois) || 12 }});
  if (d.ok) {{
    prompt('Nouvelle clé pour ' + d.client + ' (copiez-la) :', d.key);
    location.reload();
  }} else {{ alert('Erreur : ' + (d.error || '')); }}
}}
async function copyLicKey(id) {{
  const d = await post('/api/getkey', {{ id: id }});
  if (d.ok) {{ navigator.clipboard.writeText(d.key); alert('Clé copiée pour ' + d.client); }}
}}
async function delLic(id, client) {{
  if (!confirm('Supprimer la licence de ' + client + ' du registre ?\\n(La clé déjà envoyée restera valide jusqu\\'à son expiration.)')) return;
  const d = await post('/api/delete', {{ id: id }});
  if (d.ok) location.reload();
}}
async function newKey() {{
  if (!confirm('Créer une NOUVELLE paire de clés ?\\n\\nATTENTION : cela invalidera TOUTES les licences déjà émises. À ne faire qu\\'au tout début, avant la première vente.')) return;
  const d = await post('/api/newkey', {{}});
  if (d.ok) {{
    prompt('Clé PUBLIQUE — collez-la dans main.py (LICENSE_PUBLIC_KEY_B64) :', d.pubkey);
    location.reload();
  }} else {{ alert('Erreur : ' + (d.error || '')); }}
}}
async function showPubKey() {{
  const d = await post('/api/pubkey', {{}});
  if (d.ok) prompt('Clé PUBLIQUE (à coller dans main.py) :', d.pubkey);
}}
async function deleteAllLicences() {{
  if (!confirm('⚠️ Supprimer TOUTES les licences du registre ?\\n\\nAttention : les clés déjà envoyées aux clients resteront valides jusqu\\'à leur expiration.\\nCette action est irréversible.')) return;
  const d = await post('/api/delete_all', {{}});
  if (d.ok) location.reload();
  else alert('Erreur : ' + (d.error || ''));
}}
</script>
</body></html>"""


def _key_section_html() -> str:
    if public_key_exists():
        return ("""<div class="card">
          <h2>🔐 Clé de signature</h2>
          <p style="font-size:13px;color:#5a7184;margin:0;">Une paire de clés est active.
          La clé privée est dans <b>cle_privee.txt</b> (gardez-la secrète et sauvegardée).</p>
          <button class="sec mini" onclick="showPubKey()" style="margin-top:12px;">Voir la clé publique</button>
        </div>""")
    return ("""<div class="card">
      <div class="warn">⚠️ <b>Aucune clé de signature.</b> Avant de générer des licences,
      créez votre paire de clés. La clé publique sera à coller dans main.py.</div>
      <button onclick="newKey()">Créer ma paire de clés</button>
    </div>""")


def _status_badge(expire: str) -> str:
    try:
        d = date.fromisoformat(expire)
    except ValueError:
        return '<span class="badge">?</span>'
    today = date.today()
    if d < today:
        return '<span class="badge expired">Expirée</span>'
    if (d - today).days <= 30:
        return '<span class="badge soon">Expire bientôt</span>'
    return '<span class="badge active">Active</span>'


def _registry_table_html() -> str:
    rows = REG.all() if REG else []
    if not rows:
        return '<div class="empty">Aucune licence émise pour l\'instant.</div>'
    out = ["<table><thead><tr><th>Client</th><th>Empreinte</th>"
           "<th>Période</th><th>Expiration</th><th>Statut</th>"
           "<th>Paiement</th><th>Montant</th><th>Note</th><th>Actions</th>"
           "</tr></thead><tbody>"]
    for r in rows:
        client = html.escape(r["client"])
        fp = html.escape((r["fingerprint"] or "")[:16]) + "…"
        expire = html.escape(r["expire"] or "")
        note = html.escape(r["note"] or "")
        badge = _status_badge(r["expire"] or "")
        mois = r["mois"] or ""
        periode = f"{mois} mois" if mois else "—"
        mode = html.escape(r["mode_paiement"] or "—")
        montant_val = r["montant"] or ""
        date_p = html.escape(r["date_paiement"] or "")
        if montant_val:
            try:
                montant_disp = f"{float(montant_val):,.3f} TND"
            except (ValueError, TypeError):
                montant_disp = html.escape(montant_val)
        else:
            montant_disp = "—"
        paiement_cell = f"{mode}"
        if date_p:
            paiement_cell += f"<br><small style='color:#8595a8'>{date_p}</small>"
        out.append(
            f"<tr><td><b>{client}</b></td><td class='fp'>{fp}</td>"
            f"<td style='text-align:center'>{periode}</td>"
            f"<td>{expire}</td>"
            f"<td>{badge}</td>"
            f"<td>{paiement_cell}</td>"
            f"<td style='white-space:nowrap'>{montant_disp}</td>"
            f"<td>{note}</td>"
            f"<td><div class='actions'>"
            f"<button class='sec mini' onclick='copyLicKey({r['id']})'>📋 Clé</button>"
            f"<button class='mini' onclick='renew({r['id']})'>🔄 Renouveler</button>"
            f"<button class='danger mini' onclick='delLic({r['id']}, \"{client}\")'>🗑</button>"
            f"</div></td></tr>"
        )
    out.append("</tbody></table>")
    return "".join(out)


def render_page() -> str:
    has_key = public_key_exists()
    rows = REG.all() if REG else []
    return PAGE.format(
        key_section=_key_section_html(),
        registry_table=_registry_table_html(),
        count=len(rows),
        gen_disabled="" if has_key else "disabled",
        del_all_disabled="" if rows else "disabled",
        app_version=APP_VERSION,
        fmt_version=LICENSE_FORMAT_VERSION,
    )


class AdminHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # silencieux

    def _send_html(self, content, status=200):
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send_html(render_page())
        elif path == "/favicon.ico":
            self._send_json({})
        else:
            self._send_html("<h1>404</h1>", 404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/newkey":
                pub = create_keypair(force=True)
                self._send_json({"ok": True, "pubkey": pub})
                return

            if path == "/api/pubkey":
                if not public_key_exists():
                    self._send_json({"ok": False, "error": "Aucune clé."})
                else:
                    self._send_json({"ok": True, "pubkey": get_public_key_b64()})
                return

            if path == "/api/generate":
                d = self._read_json()
                try:
                    res = generate_license_key(d.get("client", ""), d.get("empreinte", ""),
                                               int(d.get("mois", 12)))
                except ValueError as e:
                    self._send_json({"ok": False, "error": str(e)})
                    return
                REG.add(res["client"], res["fingerprint"], res["expire"],
                        int(d.get("mois", 12)), res["key"], d.get("note", ""),
                        d.get("mode_paiement", ""), d.get("montant", ""),
                        d.get("date_paiement", ""))
                self._send_json({"ok": True, **res})
                return

            if path == "/api/renew":
                d = self._read_json()
                row = REG.get(int(d.get("id")))
                if not row:
                    self._send_json({"ok": False, "error": "Licence introuvable."})
                    return
                mois = int(d.get("mois", 12))
                res = generate_license_key(row["client"], row["fingerprint"], mois)
                REG.add(res["client"], res["fingerprint"], res["expire"], mois,
                        res["key"], f"Renouvellement de #{row['id']}")
                self._send_json({"ok": True, **res})
                return

            if path == "/api/getkey":
                d = self._read_json()
                row = REG.get(int(d.get("id")))
                if not row:
                    self._send_json({"ok": False, "error": "Introuvable."})
                else:
                    self._send_json({"ok": True, "key": row["cle"], "client": row["client"]})
                return

            if path == "/api/delete":
                d = self._read_json()
                REG.delete(int(d.get("id")))
                self._send_json({"ok": True})
                return

            if path == "/api/delete_all":
                REG.delete_all()
                self._send_json({"ok": True})
                return

            self._send_json({"ok": False, "error": "Route inconnue."}, 404)
        except Exception as ex:
            self._send_json({"ok": False, "error": str(ex)}, 500)


def run_web():
    global REG
    REG = Registry()
    server = None
    actual = PORT
    for p in range(PORT, PORT + 10):
        try:
            server = HTTPServer((HOST, p), AdminHandler)
            actual = p
            break
        except OSError:
            continue
    if server is None:
        print("Impossible de démarrer : aucun port libre.")
        return
    url = f"http://{HOST}:{actual}"
    print("═" * 60)
    print("  Gestion des licences MNG e-Familia")
    print("═" * 60)
    print(f"  Interface : {url}")
    print("  Arrêter   : Ctrl + C")
    print("═" * 60)

    def _open():
        time.sleep(1)
        webbrowser.open_new_tab(url)
    threading.Thread(target=_open, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêté.")
    finally:
        server.server_close()


# ═════════════════════════════════════════════════════════════════════════
# LIGNE DE COMMANDE (secours)
# ═════════════════════════════════════════════════════════════════════════

def verifier_coherence(main_path: Path = None) -> bool:
    """
    Vérifie que APP_VERSION et LICENSE_FORMAT_VERSION de main.py
    correspondent à ceux de cet outil. Retourne True si cohérent.
    """
    import re
    if main_path is None:
        main_path = BASE_DIR / "main.py"
    if not main_path.exists():
        print(f"❌ main.py introuvable à côté de cet outil ({main_path}).")
        print("   Placez licence_admin.py dans le même dossier que main.py.")
        return False

    src = main_path.read_text(encoding="utf-8")
    m_app = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', src)
    m_fmt = re.search(r'LICENSE_FORMAT_VERSION\s*=\s*(\d+)', src)
    m_pub = re.search(r'LICENSE_PUBLIC_KEY_B64\s*=\s*["\']([^"\']+)["\']', src)

    main_app = m_app.group(1) if m_app else "(absent)"
    main_fmt = int(m_fmt.group(1)) if m_fmt else None
    main_pub = m_pub.group(1) if m_pub else "(absent)"

    print("═" * 60)
    print("  Vérification de cohérence admin ↔ main.py")
    print("═" * 60)
    ok = True

    # Version applicative
    if main_app == APP_VERSION:
        print(f"  ✅ Version applicative   : {APP_VERSION} (identique)")
    else:
        print(f"  ⚠️  Version applicative  : admin={APP_VERSION}, main.py={main_app}")
        print("      (informatif : n'empêche pas les licences de fonctionner)")

    # Format de licence (critique)
    if main_fmt == LICENSE_FORMAT_VERSION:
        print(f"  ✅ Format de licence     : v{LICENSE_FORMAT_VERSION} (compatible)")
    else:
        print(f"  ❌ Format de licence     : admin=v{LICENSE_FORMAT_VERSION}, main.py=v{main_fmt}")
        print("      LES LICENCES GÉNÉRÉES SERONT REFUSÉES PAR L'APPLICATION.")
        ok = False

    # Clé publique
    if public_key_exists():
        try:
            my_pub = get_public_key_b64()
            if my_pub == main_pub:
                print(f"  ✅ Clé publique          : identique")
            else:
                print(f"  ❌ Clé publique          : DIFFÉRENTE de celle de main.py")
                print("      Collez votre clé publique dans main.py (LICENSE_PUBLIC_KEY_B64).")
                print(f"      Votre clé : {my_pub}")
                ok = False
        except Exception as e:
            print(f"  ⚠️  Clé publique : impossible à lire ({e})")
    else:
        print("  ⚠️  Aucune clé privée : créez votre paire (--nouvelle-cle).")

    print("═" * 60)
    print("  ✅ TOUT EST COHÉRENT." if ok else "  ❌ INCOHÉRENCE DÉTECTÉE — corrigez avant de vendre.")
    print("═" * 60)
    return ok


def _cli():
    parser = argparse.ArgumentParser(description="Générateur de licences MNG e-Familia.")
    parser.add_argument("--nouvelle-cle", action="store_true",
                        help="Créer une nouvelle paire de clés")
    parser.add_argument("--verifier-coherence", action="store_true",
                        help="Vérifier que main.py et cet outil sont cohérents")
    parser.add_argument("--client", help="Nom du client")
    parser.add_argument("--empreinte", help="Empreinte du PC du client")
    parser.add_argument("--mois", type=int, default=12, help="Durée en mois (défaut 12)")
    args = parser.parse_args()

    if args.verifier_coherence:
        ok = verifier_coherence()
        sys.exit(0 if ok else 1)
    elif args.nouvelle_cle:
        if PRIVATE_KEY_FILE.exists():
            rep = input("⚠️  Une clé existe déjà. La remplacer invalidera les licences "
                        "émises. Continuer ? (oui/non) : ").strip().lower()
            if rep not in ("oui", "o", "yes", "y"):
                print("Annulé.")
                return
        pub = create_keypair(force=True)
        print(f"\n✅ Clé privée : {PRIVATE_KEY_FILE}")
        print("   ⚠️  GARDEZ-LA SECRÈTE.")
        print(f'\n📋 À coller dans main.py :\n   LICENSE_PUBLIC_KEY_B64 = "{pub}"\n')
    elif args.client and args.empreinte:
        global REG
        REG = Registry()
        res = generate_license_key(args.client, args.empreinte, args.mois)
        REG.add(res["client"], res["fingerprint"], res["expire"], args.mois, res["key"], "")
        print(f"\n✅ Licence pour {res['client']}, expire le {res['expire']}.")
        print(f"\n📋 Clé d'activation :\n\n{res['key']}\n")
    else:
        parser.print_help()


if __name__ == "__main__":
    # Si un argument CLI est fourni, on l'exécute ; sinon, interface web.
    if len(sys.argv) > 1:
        _cli()
    else:
        run_web()
