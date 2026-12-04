from dotenv import load_dotenv
from pathlib import Path
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, Depends, Query
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
import asyncio
import logging
import uuid
import secrets
import bcrypt
import jwt
import stripe
import httpx
import re
import ipaddress
import hashlib
import security as sec
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse
from datetime import datetime, timezone, timedelta

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

JWT_SECRET = os.environ['JWT_SECRET']
JWT_ALGORITHM = "HS256"
# Stripe: la chiave arriva SOLO dalle variabili d'ambiente (mai da codice o DB).
# Senza chiave valida il pagamento con carta resta disattivato e il checkout
# offre solo il bonifico.
_STRIPE_KEY = (os.environ.get("STRIPE_SECRET_KEY") or "").strip()
STRIPE_ENABLED = _STRIPE_KEY.startswith(("sk_test_", "sk_live_", "rk_test_", "rk_live_")) and "emergent" not in _STRIPE_KEY
stripe.api_key = _STRIPE_KEY if STRIPE_ENABLED else None
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
EMERGENT_SESSION_URL = "https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data"

# ---------------------------------------------------------------------------
# Email (SMTP — hosting mailbox on ceramicaincontro.it)
# ---------------------------------------------------------------------------
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
EMAIL_FROM_ADDRESS = os.environ.get("EMAIL_FROM_ADDRESS", SMTP_USER)
EMAIL_FROM_NAME = os.environ.get("EMAIL_FROM_NAME", "Ceramica Incontro")
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")
# Relay via WordPress (WP Mail SMTP): Render free blocca le porte SMTP 25/465/587,
# quindi, se configurato, l'email viene consegnata a un mu-plugin WordPress via HTTPS
# (richiesta firmata HMAC-SHA256) che la spedisce con wp_mail().
WP_MAIL_RELAY_URL = (os.environ.get("WP_MAIL_RELAY_URL") or "").strip()
WP_MAIL_RELAY_SECRET = (os.environ.get("WP_MAIL_RELAY_SECRET") or "").strip()
FRONTEND_URL = os.environ.get("FRONTEND_URL", "https://ceramicaincontro.it")
# The React SPA is served under the /store path (see frontend basename), so any link
# sent by email must point there, not at the bare domain root.
from urllib.parse import urlparse as _urlparse
_fu = _urlparse(FRONTEND_URL)
# Solo schema+dominio: eventuali path nella variabile (es. /shop) vengono ignorati,
# perché lo store sta SEMPRE sotto /store.
SITE_ROOT = f"{_fu.scheme}://{_fu.netloc}" if _fu.scheme and _fu.netloc else "https://ceramicaincontro.it"
STORE_URL = SITE_ROOT + "/store"


def _safe_origin(url: str) -> str:
    """Evita redirect aperti: success/cancel URL di Stripe devono restare sul nostro store."""
    url = (url or "").rstrip("/")
    allowed = (STORE_URL, "https://ceramicaincontro.it/store", "https://www.ceramicaincontro.it/store",
               "http://localhost:3000/store", "http://localhost:3000")
    return url if url in allowed else STORE_URL


def _require_card_enabled():
    if not STRIPE_ENABLED:
        raise HTTPException(400, "Il pagamento con carta non è al momento disponibile. Scegli il bonifico bancario.")

ORDER_STATUS_LABEL_IT = {
    "pending": "In attesa", "processing": "In lavorazione", "shipped": "Spedito",
    "delivered": "Consegnato", "invoiced": "Fatturato", "cancelled": "Annullato", "refunded": "Rimborsato",
}


def _order_track_url(order: dict) -> str:
    return f"{STORE_URL}/ordine/{order['order_number']}"

# Bank transfer / payment-provider details are admin-editable (see PaymentSettingsInput
# below) and stored in db.settings. These are only the defaults used until an admin sets them.
DEFAULT_BANK_TRANSFER_IBAN = "IT00 0000 0000 0000 0000 0000000"
DEFAULT_BANK_TRANSFER_HOLDER = "Ceramica Incontro S.r.l."
DEFAULT_BANK_TRANSFER_BIC = ""

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan()
    scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} != real link host {real!r} (G3)")


def _send_email_smtp_sync(*, to: str, subject: str, html: str, attachments: Optional[list] = None) -> str:
    import smtplib
    import ssl
    from email.mime.application import MIMEApplication
    from email.mime.image import MIMEImage
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.utils import formataddr, make_msgid

    msg = MIMEMultipart("mixed") if attachments else MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((EMAIL_FROM_NAME, EMAIL_FROM_ADDRESS))
    msg["To"] = to
    if EMAIL_REPLY_TO:
        msg["Reply-To"] = EMAIL_REPLY_TO
    msg_id = make_msgid()
    msg["Message-ID"] = msg_id
    msg.attach(MIMEText(html, "html", "utf-8"))
    for a in attachments or []:
        if a["mime"] == "application/pdf":
            part = MIMEApplication(a["data"], _subtype="pdf")
        else:
            part = MIMEImage(a["data"], _subtype=a["mime"].split("/")[-1])
        part.add_header("Content-Disposition", "attachment", filename=a["filename"])
        msg.attach(part)

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=20) as server:
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(EMAIL_FROM_ADDRESS, [to], msg.as_string())
    return msg_id


class EmailAttachmentMissing(RuntimeError):
    """L'email è partita ma senza (tutti) gli allegati richiesti."""


async def _send_email_wp_relay(*, to: str, subject: str, html: str, attachments: Optional[list] = None,
                               require_attachments: bool = False) -> str:
    import base64
    import hashlib
    import hmac
    import json
    import time

    payload = {
        "to": to,
        "subject_b64": base64.b64encode(subject.encode("utf-8")).decode("ascii"),
        "html_b64": base64.b64encode(html.encode("utf-8")).decode("ascii"),
        "reply_to": EMAIL_REPLY_TO or "",
        "ts": int(time.time()),
        "nonce": secrets.token_hex(16),
    }
    if attachments:
        # Foto lette dal modulo WordPress ci-store-mail.php dalla versione 1.1, PDF dalla 1.2
        # (le versioni precedenti li ignorano).
        payload["attachments"] = [{"filename": a["filename"], "mime": a["mime"],
                                   "data_b64": base64.b64encode(a["data"]).decode("ascii")} for a in attachments]
    body = json.dumps(payload, separators=(",", ":"))
    sig = hmac.new(WP_MAIL_RELAY_SECRET.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(timeout=60 if attachments else 20) as http:
        r = await http.post(WP_MAIL_RELAY_URL, content=body.encode("utf-8"), headers={
            "Content-Type": "application/json",
            "X-CI-Signature": sig,
            "User-Agent": "CeramicaIncontro-Store/1.0",
        })
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("ok"):
        detail = data.get("message") or data.get("code") or r.text[:200]
        raise RuntimeError(f"relay WordPress HTTP {r.status_code}: {detail}")
    if require_attachments and attachments:
        n = data.get("attachments")
        if n is None:
            raise EmailAttachmentMissing("email inviata SENZA allegato: aggiorna il modulo WordPress "
                                         "ci-store-mail.php alla versione 1.2")
        if int(n) < len(attachments):
            raise EmailAttachmentMissing(f"email inviata con {int(n)} allegati su {len(attachments)}")
    return str(data.get("id") or payload["nonce"])


async def send_email(*, to: str, subject: str, html: str, attachments: Optional[list] = None,
                     require_attachments: bool = False) -> Optional[str]:
    """attachments: lista di {"filename", "mime" (image/jpeg|png|webp|application/pdf), "data" (bytes)}.
    require_attachments: con il relay WordPress solleva EmailAttachmentMissing se il modulo non conferma gli allegati."""
    if WP_MAIL_RELAY_URL and WP_MAIL_RELAY_SECRET:
        _assert_safe_email(subject, html)
        msg_id = await _send_email_wp_relay(to=to, subject=subject, html=html, attachments=attachments,
                                            require_attachments=require_attachments)
        logger.info(f"Email inviata via WordPress a {to}")
        return msg_id
    if not (SMTP_HOST and SMTP_USER and SMTP_PASSWORD):
        logger.warning("SMTP not configured (SMTP_HOST/SMTP_USER/SMTP_PASSWORD) — skipping email send")
        return None
    _assert_safe_email(subject, html)
    return await asyncio.to_thread(_send_email_smtp_sync, to=to, subject=subject, html=html, attachments=attachments)


def _brand_wrap(inner: str) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:#F8F6F2;padding:32px 0;font-family:Arial,Helvetica,sans-serif">'
        '<tr><td align="center"><table role="presentation" width="560" cellpadding="0" cellspacing="0" '
        'style="background:#ffffff;border:1px solid #E2DDD5">'
        '<tr><td style="background:#1C1917;padding:24px 32px">'
        '<div style="color:#F8F6F2;font-size:22px;letter-spacing:0.5px">Ceramica Incontro</div>'
        '<div style="color:#C05A3E;font-size:11px;letter-spacing:2px;text-transform:uppercase;margin-top:4px">since 1976</div>'
        '</td></tr>'
        f'<tr><td style="padding:32px">{inner}</td></tr>'
        '<tr><td style="padding:20px 32px;border-top:1px solid #E2DDD5;color:#78716C;font-size:12px">'
        'Ceramica Incontro S.r.l. — S.P. 231, Km 34,200, 70033 Corato (BA), Italia. '
        'P.IVA 00669920720 — REA BA-167294 — Capitale sociale &euro; 516.460,00<br>'
        'PEC ceramicaincontro@pec-amt.com — info@ceramicaincontro.it — Tel. 080 898 4326<br>'
        f'<a href="{STORE_URL}/privacy" style="color:#78716C">Informativa privacy</a> · '
        f'<a href="{STORE_URL}/condizioni-di-vendita" style="color:#78716C">Condizioni di vendita</a> · '
        f'<a href="{STORE_URL}/recesso" style="color:#78716C">Diritto di recesso</a><br>'
        'Non chiediamo mai password o dati della carta via email.'
        '</td></tr></table></td></tr></table>')


def _vat_email_rows(order: dict) -> str:
    rate_p = order.get("vat_rate_products")
    rate_s = order.get("vat_rate_shipping")
    total_vat = order.get("vat_amount_total", 0)
    if rate_p is None or rate_s is None or total_vat <= 0:
        return ""
    if rate_p == rate_s:
        return (f'<tr><td style="padding:8px 0;color:#78716C">IVA ({rate_p:g}%)</td>'
                f'<td style="padding:8px 0;text-align:right;color:#78716C">&euro; {total_vat:.2f}</td></tr>')
    return (
        f'<tr><td style="padding:8px 0;color:#78716C">IVA prodotti ({rate_p:g}%)</td>'
        f'<td style="padding:8px 0;text-align:right;color:#78716C">&euro; {order.get("vat_amount_products", 0):.2f}</td></tr>'
        f'<tr><td style="padding:8px 0;color:#78716C">IVA trasporto ({rate_s:g}%)</td>'
        f'<td style="padding:8px 0;text-align:right;color:#78716C">&euro; {order.get("vat_amount_shipping", 0):.2f}</td></tr>')


async def _order_email_html(order: dict) -> str:
    pay = await get_payment_settings()
    rows = ""
    for it in order["items"]:
        rows += (f'<tr><td style="padding:8px 0;border-bottom:1px solid #eee;color:#1C1917">'
                 f'{escape(str(it["name"]))} &mdash; {it["quantity"]} conf.</td>'
                 f'<td style="padding:8px 0;border-bottom:1px solid #eee;text-align:right;color:#1C1917">'
                 f'&euro; {it["price"] * it["quantity"]:.2f}</td></tr>')
    addr = order.get("shipping_address", {})
    ship = order.get("shipping_option", {})
    track_url = _order_track_url(order)
    payment_method = order.get("payment_method", "card")

    if payment_method == "card":
        intro = (f'abbiamo ricevuto il tuo ordine <strong>{escape(str(order["order_number"]))}</strong> '
                  'e il pagamento &egrave; stato confermato.')
        payment_note = ""
    else:  # bank_transfer
        intro = (f'abbiamo ricevuto il tuo ordine <strong>{escape(str(order["order_number"]))}</strong>. '
                  'Per confermarlo, effettua il pagamento tramite bonifico bancario con i dati seguenti, '
                  'indicando il numero d&rsquo;ordine come causale.')
        payment_note = (
            f'<table role="presentation" width="100%" style="margin:16px 0;font-size:14px;background:#F8F6F2;padding:12px">'
            f'<tr><td style="padding:4px 0;color:#78716C">Beneficiario</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_holder"])}</td></tr>'
            f'<tr><td style="padding:4px 0;color:#78716C">IBAN</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_iban"])}</td></tr>'
            + (f'<tr><td style="padding:4px 0;color:#78716C">BIC/SWIFT</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_bic"])}</td></tr>' if pay["bank_transfer_bic"] else "")
            + f'<tr><td style="padding:4px 0;color:#78716C">Causale</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(str(order["order_number"]))}</td></tr>'
            f'</table>')

    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Grazie per il tuo ordine!</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(order.get("customer", {}).get("name", "")))}, '
        f'{intro}</p>'
        f'{payment_note}'
        f'<table role="presentation" width="100%" style="margin:20px 0;font-size:14px">{rows}'
        f'<tr><td style="padding:8px 0;color:#78716C">Spedizione ({escape(str(ship.get("name", "")))})</td>'
        f'<td style="padding:8px 0;text-align:right;color:#78716C">&euro; {order.get("shipping_cost", 0):.2f}</td></tr>'
        f'{_vat_email_rows(order)}'
        f'<tr><td style="padding:10px 0;font-weight:bold;color:#1C1917">Totale</td>'
        f'<td style="padding:10px 0;text-align:right;font-weight:bold;color:#1C1917">&euro; {order.get("total", 0):.2f}</td></tr>'
        f'</table>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6"><strong>Spedizione a:</strong><br>'
        f'{escape(str(addr.get("line1", "")))}<br>{escape(str(addr.get("postal_code", "")))} '
        f'{escape(str(addr.get("city", "")))} {escape(str(addr.get("province", "")))}</p>'
        f'<p style="margin:24px 0"><a href="{track_url}" '
        f'style="background:#C05A3E;color:#fff;text-decoration:none;padding:12px 24px;font-size:14px;display:inline-block">'
        f'Traccia il tuo ordine</a></p>')
    return _brand_wrap(inner)


def _order_status_email_html(order: dict, attachment_kind: str = "") -> str:
    """Generic status-change notification, sent for every status transition. Always
    includes a link to the public, no-login tracking page for this order."""
    tracking = order.get("tracking", "")
    status = order.get("status", "")
    label = ORDER_STATUS_LABEL_IT.get(status, status)
    track_url = _order_track_url(order)
    track_line = (f'<p style="color:#57534E;font-size:14px">Codice tracking: <strong>{escape(str(tracking))}</strong></p>'
                  if tracking else "")
    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Aggiornamento sul tuo ordine</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(order.get("customer", {}).get("name", "")))}, '
        f'l&rsquo;ordine <strong>{escape(str(order["order_number"]))}</strong> &egrave; ora: <strong>{escape(label)}</strong>.</p>'
        f'{track_line}'
        + (f'<p style="color:#57534E;font-size:14px;line-height:1.6">In allegato trovi '
           f'{"la ricevuta" if attachment_kind == "ricevuta" else "la fattura"}.</p>' if attachment_kind else "")
        + f'<p style="margin:24px 0"><a href="{track_url}" '
        f'style="background:#1C1917;color:#fff;text-decoration:none;padding:12px 24px;font-size:14px;display:inline-block">'
        f'Traccia il tuo ordine</a></p>')
    return _brand_wrap(inner)


async def _sample_email_html(req: dict) -> str:
    pay = await get_payment_settings()
    rows = "".join(
        f'<tr><td style="padding:8px 0;border-bottom:1px solid #eee;color:#1C1917">{escape(str(it["name"]))}</td></tr>'
        for it in req["items"]
    )
    addr = req.get("shipping_address", {})
    payment_method = req.get("payment_method", "card")
    fee = req.get("shipping_fee", SAMPLE_SHIPPING_FEE)

    if payment_method == "bank_transfer":
        intro = (f'abbiamo ricevuto la tua richiesta di campioni <strong>{escape(str(req["request_number"]))}</strong>. '
                  f'I campioni sono gratuiti, ma il contributo spese di spedizione forfettario di &euro; {fee:.2f} '
                  'va saldato tramite bonifico bancario con i dati seguenti, indicando il numero di richiesta come causale. '
                  'Spediremo i campioni non appena riceveremo il pagamento.')
        payment_note = (
            f'<table role="presentation" width="100%" style="margin:16px 0;font-size:14px;background:#F8F6F2;padding:12px">'
            f'<tr><td style="padding:4px 0;color:#78716C">Beneficiario</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_holder"])}</td></tr>'
            f'<tr><td style="padding:4px 0;color:#78716C">IBAN</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_iban"])}</td></tr>'
            + (f'<tr><td style="padding:4px 0;color:#78716C">BIC/SWIFT</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_bic"])}</td></tr>' if pay["bank_transfer_bic"] else "")
            + f'<tr><td style="padding:4px 0;color:#78716C">Importo</td><td style="padding:4px 0;text-align:right;color:#1C1917">&euro; {fee:.2f}</td></tr>'
            + f'<tr><td style="padding:4px 0;color:#78716C">Causale</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(str(req["request_number"]))}</td></tr>'
            f'</table>')
    else:
        intro = (f'abbiamo ricevuto la tua richiesta di campioni <strong>{escape(str(req["request_number"]))}</strong> '
                  f'e il pagamento del contributo spese di spedizione (&euro; {fee:.2f}) &egrave; stato confermato. '
                  'Ti contatteremo appena i campioni saranno pronti per la spedizione.')
        payment_note = ""

    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Richiesta campioni ricevuta</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(req.get("customer", {}).get("name", "")))}, '
        f'{intro}</p>'
        f'{payment_note}'
        f'<table role="presentation" width="100%" style="margin:20px 0;font-size:14px">{rows}</table>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6"><strong>Spedizione a:</strong><br>'
        f'{escape(str(addr.get("line1", "")))}<br>{escape(str(addr.get("postal_code", "")))} '
        f'{escape(str(addr.get("city", "")))} {escape(str(addr.get("province", "")))}</p>')
    return _brand_wrap(inner)


def _sample_status_email_html(req: dict) -> str:
    status = req.get("status", "")
    label = {"shipped": "spedita", "delivered": "consegnata"}.get(status, status)
    tracking = req.get("tracking", "")
    track_line = (f'<p style="color:#57534E;font-size:14px">Codice tracking: <strong>{escape(str(tracking))}</strong></p>'
                  if tracking else "")
    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">La tua richiesta campioni &egrave; stata {label}</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(req.get("customer", {}).get("name", "")))}, '
        f'la richiesta <strong>{escape(str(req["request_number"]))}</strong> risulta ora <strong>{label}</strong>.</p>'
        f'{track_line}')
    return _brand_wrap(inner)


def _quote_email_html(q: dict) -> str:
    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Richiesta preventivo ricevuta</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(q.get("name", "")))}, '
        f'abbiamo ricevuto la tua richiesta di preventivo <strong>{escape(str(q["request_number"]))}</strong> per il progetto '
        f'&ldquo;{escape(str(q.get("project_type", "")))}&rdquo;. Il nostro team tecnico la valuter&agrave; e ti risponder&agrave; a breve '
        f'con una proposta dedicata.</p>'
        f'<table role="presentation" width="100%" style="margin:20px 0;font-size:14px">'
        f'<tr><td style="padding:6px 0;color:#78716C">Profilo</td><td style="padding:6px 0;text-align:right;color:#1C1917">{escape(str(q.get("profession", "")))}</td></tr>'
        f'<tr><td style="padding:6px 0;color:#78716C">Superficie stimata</td><td style="padding:6px 0;text-align:right;color:#1C1917">{escape(str(q.get("estimated_sqm", "")))} m&sup2;</td></tr>'
        f'<tr><td style="padding:6px 0;color:#78716C">Citt&agrave;</td><td style="padding:6px 0;text-align:right;color:#1C1917">{escape(str(q.get("city", "")))}</td></tr>'
        f'</table>')
    return _brand_wrap(inner)


def _admin_notify_email_html(title: str, rows: list) -> str:
    body = "".join(
        f'<tr><td style="padding:6px 0;color:#78716C">{escape(str(k))}</td>'
        f'<td style="padding:6px 0;text-align:right;color:#1C1917">{escape(str(v))}</td></tr>'
        for k, v in rows
    )
    inner = (f'<h1 style="font-size:20px;color:#1C1917;margin:0 0 12px">{escape(title)}</h1>'
             f'<table role="presentation" width="100%" style="font-size:14px">{body}</table>')
    return _brand_wrap(inner)


# ---------------------------------------------------------------------------
# Avvisi all'amministratore (ordini, recessi, campioni, preventivi, assistente)
# ---------------------------------------------------------------------------
ADMIN_NOTIFY_EMAIL = "contatto@ceramicaincontro.it"

# kind -> (titolo nell'email, oggetto, nota per l'amministratore)
ORDER_NOTICES = {
    "new_card": ("Nuovo ordine – in attesa di pagamento con carta",
                 "Nuovo ordine {n} — € {t} (carta, in attesa di pagamento)",
                 "Il cliente è stato mandato alla pagina di pagamento con carta (Stripe). "
                 "Riceverai un'altra email quando il pagamento è confermato, oppure se non viene completato."),
    "new_transfer": ("Nuovo ordine – in attesa di bonifico",
                     "Nuovo ordine {n} — € {t} (bonifico, in attesa di accredito)",
                     "Il cliente ha ricevuto i dati per il bonifico. Quando arriva l'accredito, metti l'ordine "
                     "\"In lavorazione\" nel pannello: vale come pagamento ricevuto."),
    "paid_card": ("Pagamento ricevuto – carta",
                  "Pagamento ricevuto {n} — € {t} (carta)",
                  "Stripe ha confermato il pagamento. Il cliente ha ricevuto l'email di conferma dell'ordine."),
    "paid_transfer": ("Pagamento ricevuto – bonifico",
                      "Pagamento ricevuto {n} — € {t} (bonifico)",
                      "L'ordine è stato messo \"{status}\" nel pannello, quindi il bonifico risulta ricevuto."),
    "unpaid_card": ("Ordine non pagato – carta",
                    "Ordine non pagato {n} — € {t} (carta)",
                    "Il cliente non ha completato il pagamento con carta e la sessione di pagamento è scaduta. "
                    "L'ordine risulta annullato; non è stato addebitato nulla."),
    "unpaid_transfer": ("Ordine non pagato – bonifico",
                        "Ordine non pagato {n} — € {t} (bonifico, 5 giorni lavorativi)",
                        "Sono passati 5 giorni lavorativi e l'ordine non è stato segnato come pagato. "
                        "Al cliente è stato mandato un promemoria con i dati del bonifico. "
                        "L'ordine NON è stato annullato: se serve, annullalo tu dal pannello."),
    "withdrawal": ("Richiesta di recesso",
                   "Richiesta di recesso {n} — {r}",
                   "Il cliente ha usato la funzione \"Recedere dal contratto qui\" del negozio e ha ricevuto la "
                   "ricevuta via email. Verifica i tempi (14 giorni dalla consegna) e concorda il reso."),
}

_PAY_STATUS_IT = {
    ("card", "pending"): "Carta – in attesa di pagamento",
    ("card", "paid"): "Carta – pagato",
    ("card", "expired"): "Carta – pagamento non completato",
    ("card", "refunded"): "Carta – rimborsato",
    ("bank_transfer", "awaiting_transfer"): "Bonifico – in attesa dell'accredito",
    ("bank_transfer", "paid"): "Bonifico – ricevuto",
}


def _rome_time(iso) -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(str(iso)).astimezone(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso or "")[:16].replace("T", " ")


def _admin_order_email_html(order: dict, kind: str = "new_transfer", extra_title: str = "",
                            extra_rows: Optional[list] = None, warning: str = "") -> str:
    """Email per l'amministratore su un ordine: stesso schema per nuovo ordine, pagamento,
    mancato pagamento e recesso, con tutti i dati del cliente (privato o azienda)."""
    def row(k, v, bold=False):
        w = "font-weight:bold;" if bold else ""
        return (f'<tr><td style="padding:6px 0;color:#78716C;vertical-align:top">{escape(str(k))}</td>'
                f'<td style="padding:6px 0;text-align:right;color:#1C1917;{w}">{escape(str(v))}</td></tr>')

    def table(rows_html):
        return f'<table role="presentation" width="100%" style="font-size:14px;margin:0 0 16px">{rows_html}</table>'

    def h2(t):
        return f'<h2 style="font-size:15px;color:#1C1917;margin:20px 0 6px;border-bottom:1px solid #E2DDD5;padding-bottom:4px">{escape(t)}</h2>'

    title, _subject, note = ORDER_NOTICES.get(kind, ORDER_NOTICES["new_transfer"])
    note = note.replace("{status}", ORDER_STATUS_LABEL_IT.get(order.get("status", ""), order.get("status", "")))
    cust = order.get("customer", {}) or {}
    bill = order.get("billing", {}) or {}
    addr = order.get("shipping_address", {}) or {}
    ship = order.get("shipping_option", {}) or {}
    method = order.get("payment_method", "card")
    pay_label = _PAY_STATUS_IT.get((method, order.get("payment_status")),
                                   ("Carta" if method == "card" else "Bonifico") + f" – {order.get('payment_status', '')}")

    head = (row("Numero ordine", order.get("order_number", ""), True)
            + row("Data ordine", _rome_time(order.get("created_at")))
            + row("Stato", ORDER_STATUS_LABEL_IT.get(order.get("status", ""), order.get("status", "")))
            + row("Pagamento", pay_label)
            + row("Totale", f"€ {order.get('total', 0):.2f}", True))

    client = row("Nome", cust.get("name", "")) + row("Email", cust.get("email", ""))
    if cust.get("phone"):
        client += row("Telefono", cust["phone"])

    if bill.get("is_business"):
        fatt = row("Tipo", "Azienda") + row("Ragione sociale", bill.get("company", "")) + row("Partita IVA", bill.get("vat_number", ""))
        if bill.get("codice_fiscale"):
            fatt += row("Codice fiscale", bill["codice_fiscale"])
        fatt += row("Codice SDI", bill.get("sdi_code") or "—") + row("PEC", bill.get("pec_address") or "—")
    else:
        fatt = row("Tipo", "Privato") + row("Codice fiscale", bill.get("codice_fiscale") or "—")

    place = " ".join(x for x in [str(addr.get("postal_code", "")), str(addr.get("city", "")),
                                 f"({addr['province']})" if addr.get("province") else ""] if x)
    dest = (row("Indirizzo", addr.get("line1", "")) + row("Località", place)
            + (row("Regione", addr["region"]) if addr.get("region") else "")
            + row("Metodo", ship.get("name", "")))
    if order.get("tracking"):
        dest += row("Tracking", order["tracking"])

    items = "".join(row(f"{it.get('name', '')} — {it.get('quantity', 0)} conf.",
                        f"€ {float(it.get('price', 0)) * int(it.get('quantity', 0)):.2f}")
                    for it in order.get("items", []))
    items += row("Subtotale (IVA esclusa)", f"€ {order.get('subtotal', 0):.2f}")
    items += row("Spedizione", f"€ {order.get('shipping_cost', 0):.2f}")
    if order.get("vat_amount_total", 0) > 0:
        items += row("IVA", f"€ {order.get('vat_amount_total', 0):.2f}")
    items += row("Totale", f"€ {order.get('total', 0):.2f}", True)

    warn_html = (f'<p style="background:#FBEAE5;color:#A64B32;font-size:14px;padding:10px 12px;margin:0 0 16px">'
                 f'{escape(warning)}</p>') if warning else ""
    extra_html = (h2(extra_title or "Dettagli") + table("".join(row(k, v) for k, v in extra_rows))) if extra_rows else ""
    admin_url = f"{STORE_URL}/admin/ordini/{order['id']}"
    inner = (f'<h1 style="font-size:20px;color:#1C1917;margin:0 0 8px">{escape(title)}</h1>'
             f'<p style="color:#57534E;font-size:14px;line-height:1.6;margin:0 0 16px">{escape(note)}</p>'
             + warn_html + extra_html
             + h2("Ordine") + table(head)
             + h2("Cliente") + table(client)
             + h2("Dati per la fattura") + table(fatt)
             + h2("Spedizione") + table(dest)
             + h2("Prodotti") + table(items)
             + f'<p style="margin:24px 0"><a href="{admin_url}" '
               'style="background:#C05A3E;color:#fff;text-decoration:none;padding:12px 24px;font-size:14px;display:inline-block">'
               'Apri l&rsquo;ordine nel pannello</a></p>')
    return _brand_wrap(inner)


async def _notify_admin_order(order: dict, kind: str, *, once: bool = True, request_number: str = "",
                              extra_title: str = "", extra_rows: Optional[list] = None, warning: str = "") -> bool:
    """Manda l'avviso `kind` all'amministratore. Con once=True parte una sola volta per ordine
    (segno messo in order.admin_notified prima dell'invio, così due eventi uguali non duplicano)."""
    if once:
        res = await db.orders.update_one(
            {"id": order["id"], f"admin_notified.{kind}": {"$exists": False}},
            {"$set": {f"admin_notified.{kind}": now_utc().isoformat()}})
        if not res.modified_count:
            return False
    _title, subject, _note = ORDER_NOTICES[kind]
    subject = (subject.replace("{n}", str(order.get("order_number", "")))
                      .replace("{t}", f"{order.get('total', 0):.2f}")
                      .replace("{r}", request_number))
    await _safe_send(ADMIN_NOTIFY_EMAIL, subject,
                     _admin_order_email_html(order, kind, extra_title=extra_title,
                                             extra_rows=extra_rows, warning=warning))
    return True


async def _safe_send(to: str, subject: str, html: str, attachments: Optional[list] = None):
    try:
        await send_email(to=to, subject=subject, html=html, attachments=attachments)
    except Exception as e:
        logger.error(f"Email non inviata a {to}: {e}")

# Documentazione automatica (/docs, /redoc, /openapi.json): spenta in produzione.
_DOCS_ON = os.environ.get("ENABLE_DOCS") == "1"
app = FastAPI(title="Ceramica Incontro Shop API",
              docs_url="/docs" if _DOCS_ON else None,
              redoc_url="/redoc" if _DOCS_ON else None,
              openapi_url="/openapi.json" if _DOCS_ON else None)
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("ceramica")


def now_utc():
    return datetime.now(timezone.utc)


async def _security_notify(title: str, rows: list):
    """Avviso di sicurezza: email a contatto@ceramicaincontro.it con tabella dei dati."""
    await _safe_send(ADMIN_NOTIFY_EMAIL, "[Sicurezza] " + title, _admin_notify_email_html(title, rows))


def limit(kind: str, max_hits: int, window_min: int):
    """Limite di richieste per IP su una rotta: Depends(limit("nome", massimo, minuti))."""
    async def _dep(request: Request):
        await sec.rate_limit(db, request, kind, max_hits, window_min, notify=_security_notify)
    return Depends(_dep)


MAX_SAMPLE_ITEMS = 3
SAMPLE_SHIPPING_FEE = 6.0


# ---------------------------------------------------------------------------
# Shipping configuration (weight-based, multiple options)
# ---------------------------------------------------------------------------
SHIPPING_OPTIONS = [
    {"id": "standard", "name": "Corriere Standard",
     "free_over": None, "eta": "4-5 giorni lavorativi",
     "description": "Consegna al piano strada in tutta Italia."},
    {"id": "pickup", "name": "Ritiro in sede — Corato",
     "free_over": None, "eta": "Su appuntamento",
     "description": "Ritiro gratuito presso la sede di Corato (BA), Sp 231 km 34,200."},
]

# Ids retired from SHIPPING_OPTIONS above (kept here only so old orphaned
# shipping_rates rows for them get cleaned up on startup).
_RETIRED_SHIPPING_OPTION_IDS = ["express", "pallet"]


# ---------------------------------------------------------------------------
# Regional shipping rates (region x weight-bracket x collection), admin-managed
# ---------------------------------------------------------------------------
ITALIAN_REGIONS = [
    "Abruzzo", "Basilicata", "Calabria", "Campania", "Emilia-Romagna",
    "Friuli-Venezia Giulia", "Lazio", "Liguria", "Lombardia", "Marche",
    "Molise", "Piemonte", "Puglia", "Sardegna", "Sicilia", "Toscana",
    "Trentino-Alto Adige", "Umbria", "Valle d'Aosta", "Veneto",
]

DEFAULT_UNLOADING_SERVICE_PRICE = 0.0
UNLOADING_SERVICE_SETTINGS_ID = "unloading_service"


class WeightBracketInput(BaseModel):
    label: str
    min_kg: float = Field(ge=0)
    max_kg: Optional[float] = None  # None = "oltre" / senza limite superiore
    order: int = 0


class ShippingRateInput(BaseModel):
    shipping_option_id: str
    region: str
    collection: str
    weight_bracket_id: str
    price: float = Field(ge=0)


class UnloadingServiceInput(BaseModel):
    price: float = Field(ge=0)
    label: str = "Consegna a piano strada"


# ---------------------------------------------------------------------------
# VAT (IVA) settings — admin-configurable, separate rate for products vs shipping
# ---------------------------------------------------------------------------
VAT_SETTINGS_ID = "vat_rates"
DEFAULT_VAT_RATE_PRODUCTS = 22.0
DEFAULT_VAT_RATE_SHIPPING = 22.0


class VatSettingsInput(BaseModel):
    vat_rate_products: float = Field(ge=0, le=100)
    vat_rate_shipping: float = Field(ge=0, le=100)


async def get_vat_rates():
    doc = await db.settings.find_one({"id": VAT_SETTINGS_ID}, {"_id": 0})
    if not doc:
        return DEFAULT_VAT_RATE_PRODUCTS, DEFAULT_VAT_RATE_SHIPPING
    return doc.get("vat_rate_products", DEFAULT_VAT_RATE_PRODUCTS), doc.get("vat_rate_shipping", DEFAULT_VAT_RATE_SHIPPING)


def compute_vat(subtotal: float, shipping_cost: float, vat_rate_products: float, vat_rate_shipping: float):
    vat_products = round(subtotal * vat_rate_products / 100, 2)
    vat_shipping = round(shipping_cost * vat_rate_shipping / 100, 2)
    return vat_products, vat_shipping, round(vat_products + vat_shipping, 2)


# ---------------------------------------------------------------------------
# Payment settings (IBAN bonifico + chiavi Stripe/PayPal) — admin-editable, stored in DB.
# Le chiavi Stripe/PayPal salvate qui NON sono usate: Stripe legge STRIPE_SECRET_KEY dall'ambiente.
# ---------------------------------------------------------------------------
PAYMENT_SETTINGS_ID = "payment_settings"


class PaymentSettingsInput(BaseModel):
    bank_transfer_iban: str = ""
    bank_transfer_holder: str = ""
    bank_transfer_bic: str = ""
    stripe_publishable_key: str = ""
    stripe_secret_key: str = ""
    paypal_client_id: str = ""
    paypal_secret: str = ""


async def get_payment_settings() -> dict:
    doc = await db.settings.find_one({"id": PAYMENT_SETTINGS_ID}, {"_id": 0})
    defaults = {
        "bank_transfer_iban": DEFAULT_BANK_TRANSFER_IBAN,
        "bank_transfer_holder": DEFAULT_BANK_TRANSFER_HOLDER,
        "bank_transfer_bic": DEFAULT_BANK_TRANSFER_BIC,
        "stripe_publishable_key": "", "stripe_secret_key": "",
        "paypal_client_id": "", "paypal_secret": "",
    }
    if not doc:
        return defaults
    defaults.update({k: v for k, v in doc.items() if k != "id"})
    return defaults


def _find_bracket_for_weight(brackets: List[dict], weight_kg: float) -> Optional[dict]:
    for b in sorted(brackets, key=lambda x: x["min_kg"]):
        if weight_kg >= b["min_kg"] and (b["max_kg"] is None or weight_kg <= b["max_kg"]):
            return b
    return None


async def compute_regional_shipping(shipping_option_id: str, region: str, lines: List[dict]):
    """Resolves the weight bracket once from the TOTAL weight of the whole cart (not
    per article/collection), then for each collection present in the cart looks up a
    rate for region + that single total-weight bracket + collection, and sums the results.
    Returns (total_cost, breakdown, all_available)."""
    brackets = await db.shipping_weight_brackets.find({}, {"_id": 0}).to_list(200)

    by_collection: dict = {}
    total_weight = 0.0
    for ln in lines:
        c = ln.get("collection", "")
        w = ln.get("weight_kg", 0) * ln.get("quantity", 1)
        by_collection.setdefault(c, 0.0)
        by_collection[c] += w
        total_weight += w

    bracket = _find_bracket_for_weight(brackets, total_weight)

    breakdown = []
    total = 0.0
    all_available = True
    for collection, weight in by_collection.items():
        entry = {"collection": collection, "weight_kg": round(weight, 2),
                  "cart_weight_kg": round(total_weight, 2),
                  "bracket_id": bracket["id"] if bracket else None,
                  "bracket_label": bracket["label"] if bracket else None,
                  "available": False, "price": 0.0}
        if bracket:
            rate = await db.shipping_rates.find_one(
                {"shipping_option_id": shipping_option_id, "region": region,
                 "collection": collection, "weight_bracket_id": bracket["id"]}, {"_id": 0})
            if rate:
                entry["available"] = True
                entry["price"] = rate["price"]
                total += rate["price"]
        if not entry["available"]:
            all_available = False
        breakdown.append(entry)
    return round(total, 2), breakdown, all_available


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
TERMS_VERSION = "2026-10-21"


def _consent_record(request: Request, kinds: List[str]) -> dict:
    """Prova di accettazione (GDPR art. 7): data/ora, versione testi, IP troncato."""
    ip = sec.client_ip(request)
    if ":" in ip:
        ip = ":".join(ip.split(":")[:3]) + "::"
    elif ip.count(".") == 3:
        ip = ".".join(ip.split(".")[:3]) + ".0"
    return {"accepted_at": now_utc().isoformat(), "terms_version": TERMS_VERSION,
            "kinds": kinds, "ip_truncated": ip}


def _require(flag: bool, msg: str):
    if not flag:
        raise HTTPException(400, msg)


class RegisterInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    accept_privacy: bool = False


class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    otp: Optional[str] = Field(default=None, max_length=12)  # codice a 6 cifre, solo se l'admin ha il 2FA attivo


class ForgotInput(BaseModel):
    email: EmailStr


class ResetInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=128)


class OtpInput(BaseModel):
    code: str = Field(max_length=12)


class SessionInput(BaseModel):
    session_id: str


class CartItem(BaseModel):
    product_id: str
    quantity: int = Field(ge=1, le=999)


class QuoteInput(BaseModel):
    items: List[CartItem] = Field(max_length=100)
    shipping_option_id: str
    region: Optional[str] = None


class CustomerInfo(BaseModel):
    email: EmailStr
    name: str = Field(max_length=120)
    phone: Optional[str] = Field(default="", max_length=40)


class ShippingAddress(BaseModel):
    line1: str = Field(max_length=200)
    city: str = Field(max_length=100)
    postal_code: str = Field(max_length=12)
    province: str = Field(default="", max_length=60)
    region: str = Field(default="", max_length=60)
    country: str = Field(default="IT", max_length=3)


class BillingInfo(BaseModel):
    is_business: bool = False
    vat_number: Optional[str] = ""
    codice_fiscale: Optional[str] = ""
    company: Optional[str] = ""
    sdi_code: Optional[str] = ""
    pec_address: Optional[str] = ""


class CheckoutInput(BaseModel):
    items: List[CartItem] = Field(min_length=1, max_length=100)
    shipping_option_id: str
    customer: CustomerInfo
    shipping_address: ShippingAddress
    billing: Optional[BillingInfo] = None
    origin_url: str
    payment_method: str = "bank_transfer"  # "bank_transfer" (bonifico) or "card" (Stripe, reserved for future launch).
    accept_terms: bool = False      # condizioni di vendita + presa visione informativa privacy
    accept_withdrawal_info: bool = False  # informativa sul diritto di recesso


class ProductInput(BaseModel):
    name: str
    collection: str
    description: str = ""
    price: float = Field(gt=0)
    format: str = ""
    finish: str = ""
    color: str = ""
    tipo: str = ""
    usage: str = ""
    weight_kg: float = Field(ge=0)
    coverage_sqm: float = Field(default=1.0, ge=0)
    stock: int = Field(default=100, ge=0)
    image: str = ""
    gallery: List[str] = []
    featured: bool = False


class OrderStatusInput(BaseModel):
    status: str
    tracking: Optional[str] = ""


class SampleItem(BaseModel):
    product_id: str


class SampleRequestInput(BaseModel):
    items: List[SampleItem] = Field(min_length=1, max_length=MAX_SAMPLE_ITEMS)
    customer: CustomerInfo
    shipping_address: ShippingAddress
    note: Optional[str] = Field(default="", max_length=1000)
    payment_method: str = "card"
    origin_url: str = ""
    accept_privacy: bool = False


class SampleStatusInput(BaseModel):
    status: str
    tracking: Optional[str] = ""


class QuoteRequestInput(BaseModel):
    name: str = Field(max_length=120)
    email: EmailStr
    phone: str = Field(default="", max_length=40)
    company: str = Field(default="", max_length=150)
    profession: str = Field(max_length=100)
    city: str = Field(default="", max_length=100)
    project_type: str = Field(max_length=100)
    estimated_sqm: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    budget_range: Optional[str] = Field(default="", max_length=60)
    message: str = Field(default="", max_length=3000)
    product_ids: List[str] = Field(default=[], max_length=50)
    accept_privacy: bool = False


class QuoteStatusInput(BaseModel):
    status: str
    quoted_amount: Optional[float] = None
    admin_note: Optional[str] = ""


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


ADMIN_TOKEN_HOURS = 8        # l'accesso dell'amministratore dura 8 ore
CUSTOMER_TOKEN_HOURS = 24 * 7


def token_hours(role: str) -> int:
    return ADMIN_TOKEN_HOURS if role == "admin" else CUSTOMER_TOKEN_HOURS


def create_access_token(user_id: str, email: str, role: str = "customer") -> str:
    t = now_utc()
    payload = {"sub": user_id, "email": email, "type": "access", "iat": int(t.timestamp()),
               "exp": t + timedelta(hours=token_hours(role))}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


# Hash finto: il login lo confronta quando l'email non esiste, così i tempi di risposta
# non rivelano quali email sono registrate.
_DUMMY_HASH = hash_password("password-finta-per-tempi-costanti")


def set_auth_cookie(response: Response, name: str, value: str, max_age: int):
    response.set_cookie(key=name, value=value, httponly=True, secure=True,
                        samesite="none", max_age=max_age, path="/")


STAFF_LEVELS = ("super", "admin", "manager")
LEVEL_LABEL = {"super": "Super amministratore", "admin": "Amministratore", "manager": "Gestore"}


def staff_level(user: dict) -> str:
    """Livello di chi lavora nel pannello. Gli account admin senza livello (creati prima della v1.4.0)
    valgono "admin": solo l'indirizzo ADMIN_EMAIL diventa "super" (vedi seed_admin)."""
    if user.get("role") != "admin":
        return ""
    return user.get("level") if user.get("level") in STAFF_LEVELS else "admin"


def public_user(user: dict) -> dict:
    d = {"id": user["id"], "email": user["email"], "name": user.get("name", ""),
         "role": user.get("role", "customer"), "picture": user.get("picture", "")}
    if d["role"] == "admin":
        d["level"] = staff_level(user)
    return d


async def resolve_user(request: Request) -> Optional[dict]:
    # 1) JWT access token cookie
    token = request.cookies.get("access_token")
    session_token = request.cookies.get("session_token")
    auth_header = request.headers.get("Authorization", "")
    bearer = auth_header[7:] if auth_header.startswith("Bearer ") else None

    # Try JWT (cookie or bearer)
    for candidate in [token, bearer]:
        if candidate:
            try:
                payload = jwt.decode(candidate, JWT_SECRET, algorithms=[JWT_ALGORITHM])
                if payload.get("type") == "access":
                    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
                    # Dopo un cambio/reset password i token emessi prima non valgono più.
                    pca = (user or {}).get("password_changed_at")
                    if user and pca and int(payload.get("iat", 0)) < int(datetime.fromisoformat(pca).timestamp()):
                        user = None
                    if user:
                        request.state.auth_via = "password"
                        return user
            except jwt.PyJWTError:
                pass

    # Try emergent session token (cookie or bearer)
    for candidate in [session_token, bearer]:
        if candidate:
            sess = await db.user_sessions.find_one({"session_token": candidate}, {"_id": 0})
            if sess:
                expires_at = sess["expires_at"]
                if isinstance(expires_at, str):
                    expires_at = datetime.fromisoformat(expires_at)
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at > now_utc():
                    user = await db.users.find_one({"id": sess["user_id"]}, {"_id": 0})
                    # Gli amministratori entrano solo con email e password: una sessione Google non vale.
                    if user and user.get("role") != "admin":
                        request.state.auth_via = "google"
                        return user
    return None


async def require_user(request: Request) -> dict:
    user = await resolve_user(request)
    if not user:
        raise HTTPException(401, "Non autenticato")
    return user


ADMIN_PASSWORD_ONLY_MSG = "Gli amministratori accedono solo con email e password."


async def require_admin(request: Request) -> dict:
    user = await require_user(request)
    if user.get("role") != "admin":
        raise HTTPException(403, "Accesso riservato agli amministratori")
    if getattr(request.state, "auth_via", "") != "password":
        raise HTTPException(403, ADMIN_PASSWORD_ONLY_MSG)
    return user


async def require_full_admin(request: Request) -> dict:
    """Super amministratore o amministratore: prodotti, spedizioni, IVA, pagamenti. Il gestore no."""
    user = await require_admin(request)
    if staff_level(user) not in ("super", "admin"):
        raise HTTPException(403, "Questa funzione è riservata agli amministratori.")
    return user


async def require_super(request: Request) -> dict:
    """Solo il super amministratore: gestione utenti."""
    user = await require_admin(request)
    if staff_level(user) != "super":
        raise HTTPException(403, "Solo il super amministratore può farlo.")
    return user


# ---------------------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------------------
@api_router.post("/auth/register", dependencies=[limit("register", 5, 60)])
async def register(data: RegisterInput, response: Response, request: Request):
    _require(data.accept_privacy, "Per registrarti devi confermare di aver letto l'informativa privacy.")
    email = data.email.lower()
    if await db.users.find_one({"email": email}):
        raise HTTPException(400, "Email già registrata")
    user = {"id": str(uuid.uuid4()), "email": email, "name": data.name,
            "password_hash": hash_password(data.password), "role": "customer",
            "picture": "", "auth_provider": "password", "created_at": now_utc().isoformat(),
            "consents": _consent_record(request, ["privacy"])}
    await db.users.insert_one(user)
    token = create_access_token(user["id"], email)
    set_auth_cookie(response, "access_token", token, token_hours("customer") * 3600)
    return {"user": public_user(user), "token": token}


@api_router.post("/auth/login")
async def login(data: LoginInput, response: Response, request: Request):
    email = data.email.lower()
    ip = sec.client_ip(request)
    user = await db.users.find_one({"email": email})
    known = (user or {}).get("known_ips", [])
    await sec.login_guard(db, request, email, known, _security_notify)
    if user and user.get("password_hash"):
        ok = verify_password(data.password, user["password_hash"])
    else:
        verify_password(data.password, _DUMMY_HASH)  # tempi di risposta uguali
        ok = False
    if not ok:
        await sec.login_failed(db, request, email, "password", _security_notify)
        raise HTTPException(401, "Email o password non validi")
    role = user.get("role", "customer")
    if role == "admin" and user.get("totp_enabled"):
        if not data.otp:
            raise HTTPException(401, "OTP_REQUIRED")
        if not sec.totp_verify(user.get("totp_secret", ""), data.otp):
            await sec.login_failed(db, request, email, "otp", _security_notify)
            raise HTTPException(401, "Codice di verifica non valido")
    if role == "admin" and ip not in known:
        await sec.security_event(db, "admin_login_new_ip", {"email": email, "ip": ip}, notify=_security_notify,
                                 title="Accesso amministratore da un indirizzo IP nuovo",
                                 throttle_min=1, throttle_key=ip)
    await db.users.update_one({"id": user["id"]},
                              {"$set": {"known_ips": ([ip] + [i for i in known if i != ip])[:10],
                                        "last_login_at": now_utc().isoformat()}})
    await db.login_fail.delete_many({"email": email})
    token = create_access_token(user["id"], email, role)
    set_auth_cookie(response, "access_token", token, token_hours(role) * 3600)
    return {"user": public_user(user), "token": token}


RESET_MINUTES = 30
RESET_GENERIC = "Se l'indirizzo è registrato, ti abbiamo inviato un'email con le istruzioni per scegliere una nuova password."


@api_router.post("/auth/forgot")
async def forgot_password(data: ForgotInput, request: Request):
    """Recupero password: la risposta è sempre la stessa, esista o no l'account."""
    await sec.rate_limit(db, request, "forgot_ip", 5, 60, notify=_security_notify)
    email = data.email.lower()
    await sec.rate_limit(db, request, "forgot_email", 3, 60, key=email, notify=_security_notify)
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if user:
        raw, hashed = sec.new_reset_token()
        await db.password_resets.delete_many({"user_id": user["id"]})
        await db.password_resets.insert_one({
            "user_id": user["id"], "token_hash": hashed,
            "expires_at": now_utc() + timedelta(minutes=RESET_MINUTES), "created_at": now_utc()})
        link = f"{STORE_URL}/reset-password?token={raw}"
        inner = (f'<h1 style="font-size:20px;color:#1C1917;margin:0 0 12px">Scegli una nuova password</h1>'
                 f'<p style="font-size:14px;color:#44403C">Abbiamo ricevuto una richiesta di recupero password per '
                 f'{escape(email)}. Il link vale {RESET_MINUTES} minuti e si può usare una sola volta.</p>'
                 f'<p><a href="{escape(link)}" style="background:#2E3192;color:#fff;text-decoration:none;'
                 f'padding:12px 24px;font-size:14px;display:inline-block">Scegli una nuova password</a></p>'
                 f'<p style="font-size:12px;color:#78716C">Se non l\'hai richiesto tu, ignora questa email: '
                 f'la tua password non cambia.</p>')
        await _safe_send(email, "Recupero password — Ceramica Incontro", _brand_wrap(inner))
        if user.get("role") == "admin":
            await sec.security_event(db, "admin_reset_requested", {"email": email, "ip": sec.client_ip(request)},
                                     notify=_security_notify,
                                     title="Richiesto il recupero password dell'amministratore",
                                     throttle_min=5, throttle_key=email)
    return {"ok": True, "message": RESET_GENERIC}


@api_router.post("/auth/reset", dependencies=[limit("reset", 10, 60)])
async def reset_password(data: ResetInput, request: Request):
    bad = HTTPException(400, "Il link non è valido o è scaduto. Richiedine uno nuovo.")
    rec = await db.password_resets.find_one({"token_hash": sec.hash_reset_token(data.token)})
    if not rec:
        raise bad
    exp = rec["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now_utc():
        raise bad
    user = await db.users.find_one({"id": rec["user_id"]}, {"_id": 0})
    if not user:
        raise bad
    await db.users.update_one({"id": user["id"]}, {"$set": {
        "password_hash": hash_password(data.password), "password_changed_at": now_utc().isoformat()}})
    await db.password_resets.delete_many({"user_id": user["id"]})
    await db.user_sessions.delete_many({"user_id": user["id"]})
    await db.login_fail.delete_many({"email": user["email"]})
    await _safe_send(user["email"], "La tua password è stata cambiata — Ceramica Incontro", _brand_wrap(
        '<h1 style="font-size:20px;color:#1C1917;margin:0 0 12px">Password cambiata</h1>'
        '<p style="font-size:14px;color:#44403C">La password del tuo account è stata appena cambiata. '
        f'Se non sei stato tu, scrivici subito a {escape(PUBLIC_CONTACT_EMAIL)}.</p>'))
    if user.get("role") == "admin":
        await sec.security_event(db, "admin_password_reset", {"email": user["email"], "ip": sec.client_ip(request)},
                                 notify=_security_notify, title="La password dell'amministratore è stata cambiata",
                                 throttle_min=1, throttle_key=user["email"])
    return {"ok": True}


# --- Gestione utenti del pannello (solo super amministratore) --------------
INVITE_HOURS = 48


class StaffCreateInput(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    level: str = Field(pattern="^(admin|manager)$")


class StaffUpdateInput(BaseModel):
    level: str = Field(pattern="^(admin|manager)$")


def _staff_row(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u.get("name", ""), "level": staff_level(u),
            "level_label": LEVEL_LABEL.get(staff_level(u), ""), "totp_enabled": bool(u.get("totp_enabled")),
            "has_password": bool(u.get("password_hash")), "last_login_at": u.get("last_login_at"),
            "created_at": u.get("created_at")}


async def _send_invite(user: dict, level: str, inviter: str):
    raw, hashed = sec.new_reset_token()
    await db.password_resets.delete_many({"user_id": user["id"]})
    await db.password_resets.insert_one({
        "user_id": user["id"], "token_hash": hashed,
        "expires_at": now_utc() + timedelta(hours=INVITE_HOURS), "created_at": now_utc()})
    link = f"{STORE_URL}/reset-password?token={raw}"
    inner = (f'<h1 style="font-size:20px;color:#1C1917;margin:0 0 12px">Accesso al pannello di Ceramica Incontro</h1>'
             f'<p style="font-size:14px;color:#44403C">{escape(inviter)} ti ha dato accesso come '
             f'<strong>{escape(LEVEL_LABEL[level])}</strong>. Scegli la tua password (almeno 10 caratteri): '
             f'il link vale {INVITE_HOURS} ore e si usa una sola volta.</p>'
             f'<p><a href="{escape(link)}" style="background:#2E3192;color:#fff;text-decoration:none;'
             f'padding:12px 24px;font-size:14px;display:inline-block">Scegli la password</a></p>'
             f'<p style="font-size:13px;color:#44403C">Poi accedi da {escape(STORE_URL)}/login '
             f'e, nel pannello, apri la scheda &laquo;Sicurezza&raquo; per attivare il codice a due fattori.</p>')
    await _safe_send(user["email"], "Il tuo accesso al pannello — Ceramica Incontro", _brand_wrap(inner))


@api_router.get("/admin/users")
async def admin_users(admin: dict = Depends(require_super)):
    rows = await db.users.find({"role": "admin"}, {"_id": 0}).to_list(200)
    order = {"super": 0, "admin": 1, "manager": 2}
    return sorted([_staff_row(u) for u in rows], key=lambda r: (order.get(r["level"], 9), r["email"]))


@api_router.post("/admin/users")
async def admin_create_user(data: StaffCreateInput, request: Request, admin: dict = Depends(require_super)):
    email = data.email.lower()
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if user and staff_level(user) == "super":
        raise HTTPException(400, "Questo indirizzo è del super amministratore.")
    if user is None:
        user = {"id": str(uuid.uuid4()), "email": email, "name": data.name, "password_hash": "",
                "role": "admin", "level": data.level, "picture": "", "auth_provider": "password",
                "created_at": now_utc().isoformat()}
        await db.users.insert_one(dict(user))
    else:
        await db.users.update_one({"id": user["id"]}, {"$set": {"role": "admin", "level": data.level,
                                                               "name": user.get("name") or data.name}})
        user["role"], user["level"] = "admin", data.level
    await _send_invite(user, data.level, admin.get("name") or admin["email"])
    await sec.security_event(db, "staff_added", {"email": email, "livello": data.level, "da": admin["email"]},
                             notify=_security_notify, title="Aggiunto un utente al pannello",
                             throttle_min=1, throttle_key=email)
    return {"ok": True, "user": _staff_row(user)}


@api_router.post("/admin/users/{user_id}/invite")
async def admin_resend_invite(user_id: str, admin: dict = Depends(require_super)):
    u = await db.users.find_one({"id": user_id, "role": "admin"}, {"_id": 0})
    if not u:
        raise HTTPException(404, "Utente non trovato")
    if staff_level(u) == "super":
        raise HTTPException(400, "Per il super amministratore usa «Password dimenticata».")
    await _send_invite(u, staff_level(u), admin.get("name") or admin["email"])
    return {"ok": True}


@api_router.patch("/admin/users/{user_id}")
async def admin_update_user(user_id: str, data: StaffUpdateInput, admin: dict = Depends(require_super)):
    u = await db.users.find_one({"id": user_id, "role": "admin"}, {"_id": 0})
    if not u:
        raise HTTPException(404, "Utente non trovato")
    if staff_level(u) == "super":
        raise HTTPException(400, "Un super amministratore non si modifica: se serve, rimuovilo.")
    await db.users.update_one({"id": user_id}, {"$set": {"level": data.level}})
    return {"ok": True}


@api_router.delete("/admin/users/{user_id}")
async def admin_remove_user(user_id: str, request: Request, admin: dict = Depends(require_super)):
    u = await db.users.find_one({"id": user_id, "role": "admin"}, {"_id": 0})
    if not u:
        raise HTTPException(404, "Utente non trovato")
    if user_id == admin["id"]:
        raise HTTPException(400, "Non puoi rimuovere il tuo stesso accesso.")
    # Toglie l'accesso al pannello e invalida subito le sessioni aperte.
    has_orders = await db.orders.count_documents({"user_id": user_id}) > 0
    if has_orders:
        await db.users.update_one({"id": user_id}, {
            "$set": {"role": "customer", "password_hash": "", "password_changed_at": now_utc().isoformat()},
            "$unset": {"level": "", "totp_secret": "", "totp_enabled": "", "totp_pending_secret": ""}})
    else:
        await db.users.delete_one({"id": user_id})
    await db.user_sessions.delete_many({"user_id": user_id})
    await db.password_resets.delete_many({"user_id": user_id})
    await sec.security_event(db, "staff_removed", {"email": u["email"], "da": admin["email"]},
                             notify=_security_notify, title="Rimosso un utente dal pannello",
                             throttle_min=1, throttle_key=u["email"])
    return {"ok": True}


# --- Autenticazione a due fattori (solo amministratori) ---------------------
@api_router.get("/auth/2fa/status")
async def totp_status(admin: dict = Depends(require_admin)):
    return {"enabled": bool(admin.get("totp_enabled"))}


@api_router.post("/auth/2fa/setup")
async def totp_setup(admin: dict = Depends(require_admin)):
    if admin.get("totp_enabled"):
        raise HTTPException(400, "Il 2FA è già attivo.")
    secret = sec.new_totp_secret()
    await db.users.update_one({"id": admin["id"]}, {"$set": {"totp_pending_secret": secret}})
    return {"secret": secret, "uri": sec.totp_uri(secret, admin["email"])}


@api_router.post("/auth/2fa/enable")
async def totp_enable(data: OtpInput, request: Request, admin: dict = Depends(require_admin)):
    secret = admin.get("totp_pending_secret")
    if not secret or not sec.totp_verify(secret, data.code):
        raise HTTPException(400, "Codice non valido. Controlla l'ora del telefono e riprova.")
    await db.users.update_one({"id": admin["id"]}, {"$set": {"totp_secret": secret, "totp_enabled": True},
                                                    "$unset": {"totp_pending_secret": ""}})
    await sec.security_event(db, "admin_2fa_enabled", {"email": admin["email"], "ip": sec.client_ip(request)},
                             notify=_security_notify, title="Attivato il 2FA dell'amministratore", throttle_min=1)
    return {"enabled": True}


@api_router.post("/auth/2fa/disable")
async def totp_disable(data: OtpInput, request: Request, admin: dict = Depends(require_admin)):
    if not admin.get("totp_enabled") or not sec.totp_verify(admin.get("totp_secret", ""), data.code):
        raise HTTPException(400, "Codice non valido.")
    await db.users.update_one({"id": admin["id"]}, {"$set": {"totp_enabled": False},
                                                    "$unset": {"totp_secret": ""}})
    await sec.security_event(db, "admin_2fa_disabled", {"email": admin["email"], "ip": sec.client_ip(request)},
                             notify=_security_notify, title="Disattivato il 2FA dell'amministratore", throttle_min=1)
    return {"enabled": False}


@api_router.post("/auth/session", dependencies=[limit("gsession", 20, 10)])
async def google_session(data: SessionInput, response: Response):
    async with httpx.AsyncClient() as http:
        r = await http.get(EMERGENT_SESSION_URL, headers={"X-Session-ID": data.session_id})
    if r.status_code != 200:
        raise HTTPException(401, "Sessione non valida")
    info = r.json()
    email = info["email"].lower()
    user = await db.users.find_one({"email": email})
    if user and user.get("role") == "admin":
        raise HTTPException(403, ADMIN_PASSWORD_ONLY_MSG)
    if not user:
        user = {"id": str(uuid.uuid4()), "email": email, "name": info.get("name", ""),
                "password_hash": "", "role": "customer", "picture": info.get("picture", ""),
                "auth_provider": "google", "email_verified": True, "created_at": now_utc().isoformat()}
        await db.users.insert_one(user)
    else:
        # Google conferma che l'email è di chi accede: da qui l'account vede anche gli ordini fatti senza account.
        await db.users.update_one({"email": email},
                                  {"$set": {"picture": info.get("picture", user.get("picture", "")),
                                            "email_verified": True}})
    session_token = info["session_token"]
    await db.user_sessions.insert_one({
        "user_id": user["id"], "session_token": session_token,
        "expires_at": (now_utc() + timedelta(days=7)).isoformat(), "created_at": now_utc().isoformat()})
    set_auth_cookie(response, "session_token", session_token, 604800)
    return {"user": public_user(user), "token": session_token}


@api_router.get("/auth/me")
async def me(user: dict = Depends(require_user)):
    return public_user(user)


@api_router.post("/auth/logout")
async def logout(request: Request, response: Response):
    st = request.cookies.get("session_token")
    if st:
        await db.user_sessions.delete_one({"session_token": st})
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("session_token", path="/")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
@api_router.get("/collections")
async def get_collections():
    cols = await db.products.distinct("collection")
    return sorted(cols)


# Valori proposti nel pannello e ordine in cui i filtri li mostrano (i filtri mostrano solo quelli usati).
PRODUCT_TIPI = ["Pietra", "Legno", "Marmo", "Tinta unita", "Cemento"]
PRODUCT_COLORS = ["Bianco", "Avorio", "Beige", "Tortora", "Grigio", "Antracite", "Nero", "Marrone", "Cotto",
                  "Rosso", "Verde", "Blu"]
PRODUCT_FINISHES = ["Matt", "Lucido"]


def _in_order(values, order: list) -> list:
    vals = {v for v in values if v}
    return [v for v in order if v in vals] + sorted(v for v in vals if v not in order)


@api_router.get("/products")
async def list_products(collection: Optional[str] = None, finish: Optional[str] = None,
                        format: Optional[str] = None, search: Optional[str] = None,
                        tipo: Optional[str] = None, color: Optional[str] = None,
                        sort: str = "name"):
    q = {}
    if collection and collection != "all":
        q["collection"] = collection
    if finish and finish != "all":
        q["finish"] = finish
    if tipo and tipo != "all":
        q["tipo"] = tipo
    if color and color != "all":
        q["color"] = color
    if format and format != "all":
        q["format"] = format
    if search:
        q["name"] = {"$regex": re.escape(search[:60]), "$options": "i"}
    # "In evidenza" non esiste più: sort=featured (vecchi link) e valori sconosciuti -> nome A-Z.
    sort_map = {"price_asc": [("price", 1)], "price_desc": [("price", -1)], "name": [("name", 1)]}
    cursor = db.products.find(q, {"_id": 0}).sort(sort_map.get(sort, sort_map["name"]))
    return await cursor.to_list(500)


@api_router.get("/products/filters")
async def product_filters(collection: Optional[str] = None):
    """Tipi e colori davvero presenti (eventualmente nella collezione scelta), per i filtri del negozio."""
    q = {"collection": collection} if collection and collection != "all" else {}
    tipi = await db.products.distinct("tipo", q)
    colors = await db.products.distinct("color", q)
    return {"tipi": _in_order(tipi, PRODUCT_TIPI), "colors": _in_order(colors, PRODUCT_COLORS),
            "finishes": PRODUCT_FINISHES}


@api_router.get("/products/{product_id}")
async def get_product(product_id: str):
    p = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Prodotto non trovato")
    return p


# ---------------------------------------------------------------------------
# Admin products
# ---------------------------------------------------------------------------
@api_router.post("/admin/products")
async def create_product(data: ProductInput, admin: dict = Depends(require_full_admin)):
    p = data.model_dump()
    p["id"] = str(uuid.uuid4())
    p["created_at"] = now_utc().isoformat()
    await db.products.insert_one(p)
    p.pop("_id", None)
    return p


@api_router.put("/admin/products/{product_id}")
async def update_product(product_id: str, data: ProductInput, admin: dict = Depends(require_full_admin)):
    upd = data.model_dump()
    if "featured" not in data.model_fields_set:
        upd.pop("featured")  # campo non più usato dal pannello: resta com'è
    res = await db.products.update_one({"id": product_id}, {"$set": upd})
    if res.matched_count == 0:
        raise HTTPException(404, "Prodotto non trovato")
    return await db.products.find_one({"id": product_id}, {"_id": 0})


@api_router.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, admin: dict = Depends(require_full_admin)):
    await db.products.delete_one({"id": product_id})
    return {"ok": True}


# ---------------------------------------------------------------------------
# Shipping
# ---------------------------------------------------------------------------
@api_router.get("/shipping/options")
async def shipping_options():
    return SHIPPING_OPTIONS


@api_router.get("/shipping/regions")
async def shipping_regions():
    return ITALIAN_REGIONS


@api_router.get("/shipping/weight-brackets")
async def shipping_weight_brackets_public():
    return await db.shipping_weight_brackets.find({}, {"_id": 0}).sort("min_kg", 1).to_list(200)


@api_router.get("/shipping/unloading-service")
async def shipping_unloading_service_public():
    doc = await db.shipping_settings.find_one({"id": UNLOADING_SERVICE_SETTINGS_ID}, {"_id": 0})
    if not doc:
        return {"price": DEFAULT_UNLOADING_SERVICE_PRICE,
                "label": "Consegna a piano strada"}
    return doc


@api_router.get("/vat")
async def vat_rates_public():
    vat_rate_products, vat_rate_shipping = await get_vat_rates()
    return {"vat_rate_products": vat_rate_products, "vat_rate_shipping": vat_rate_shipping}


async def _price_cart(items: List[CartItem]):
    subtotal = 0.0
    weight = 0.0
    lines = []
    for item in items:
        p = await db.products.find_one({"id": item.product_id}, {"_id": 0})
        if not p:
            raise HTTPException(400, f"Prodotto {item.product_id} non trovato")
        line_total = p["price"] * item.quantity
        subtotal += line_total
        weight += p.get("weight_kg", 0) * item.quantity
        lines.append({"product_id": p["id"], "name": p["name"], "collection": p["collection"],
                      "price": p["price"], "quantity": item.quantity,
                      "weight_kg": p.get("weight_kg", 0), "image": p.get("image", "")})
    return round(subtotal, 2), round(weight, 2), lines


async def _quote_shipping(shipping_option_id: str, region: Optional[str],
                           subtotal: float, weight: float, lines: List[dict]):
    """Full shipping quote: region+weight+collection matrix, with fallback contact info
    when a rate is missing, plus the "Consegna a piano strada" surcharge — always included
    in the transport cost, no longer an optional add-on."""
    contact_email = EMAIL_REPLY_TO or os.environ.get("ADMIN_EMAIL", "")
    if not region:
        return {"available": False, "shipping_cost": 0.0, "breakdown": [],
                "contact_email": contact_email,
                "message": "Seleziona la tua regione per calcolare la spedizione."}

    cost, breakdown, available = await compute_regional_shipping(shipping_option_id, region, lines)

    settings = await db.shipping_settings.find_one({"id": UNLOADING_SERVICE_SETTINGS_ID}, {"_id": 0})
    unloading_price = settings["price"] if settings else DEFAULT_UNLOADING_SERVICE_PRICE
    cost = round(cost + unloading_price, 2)

    opt = next((o for o in SHIPPING_OPTIONS if o["id"] == shipping_option_id), None)
    if opt and opt.get("free_over") is not None and subtotal >= opt["free_over"]:
        cost = round(unloading_price, 2)

    result = {"available": available, "shipping_cost": cost if available else 0.0,
              "breakdown": breakdown, "unloading_service_price": unloading_price}
    if not available:
        result["contact_email"] = contact_email
        result["message"] = ("Non abbiamo una tariffa di spedizione disponibile per questa "
                              "combinazione di regione, peso e categoria. Contatta il nostro "
                              "ufficio spedizioni: ti risponderemo con un preventivo dedicato.")
    return result


@api_router.post("/shipping/quote", dependencies=[limit("shipquote", 60, 10)])
async def shipping_quote(data: QuoteInput):
    subtotal, weight, lines = await _price_cart(data.items)
    quote = await _quote_shipping(data.shipping_option_id, data.region, subtotal, weight, lines)
    cost = quote["shipping_cost"] if quote["available"] else 0.0
    vat_rate_products, vat_rate_shipping = await get_vat_rates()
    vat_products, vat_shipping, vat_total = compute_vat(subtotal, cost, vat_rate_products, vat_rate_shipping)
    return {"subtotal": subtotal, "weight_kg": weight, "shipping_cost": cost,
            "vat_rate_products": vat_rate_products, "vat_rate_shipping": vat_rate_shipping,
            "vat_amount_products": vat_products, "vat_amount_shipping": vat_shipping,
            "vat_amount_total": vat_total,
            "total": round(subtotal + cost + vat_total, 2), **quote}


# ---------------------------------------------------------------------------
# Admin: shipping weight brackets, rates, unloading service
# ---------------------------------------------------------------------------
@api_router.get("/admin/shipping/weight-brackets")
async def admin_list_weight_brackets(admin: dict = Depends(require_full_admin)):
    return await db.shipping_weight_brackets.find({}, {"_id": 0}).sort("min_kg", 1).to_list(200)


@api_router.post("/admin/shipping/weight-brackets")
async def admin_create_weight_bracket(data: WeightBracketInput, admin: dict = Depends(require_full_admin)):
    doc = data.model_dump()
    doc["id"] = str(uuid.uuid4())
    await db.shipping_weight_brackets.insert_one(doc)
    doc.pop("_id", None)
    return doc


@api_router.put("/admin/shipping/weight-brackets/{bracket_id}")
async def admin_update_weight_bracket(bracket_id: str, data: WeightBracketInput,
                                      admin: dict = Depends(require_full_admin)):
    res = await db.shipping_weight_brackets.update_one({"id": bracket_id}, {"$set": data.model_dump()})
    if res.matched_count == 0:
        raise HTTPException(404, "Fascia di peso non trovata")
    return await db.shipping_weight_brackets.find_one({"id": bracket_id}, {"_id": 0})


@api_router.delete("/admin/shipping/weight-brackets/{bracket_id}")
async def admin_delete_weight_bracket(bracket_id: str, admin: dict = Depends(require_full_admin)):
    await db.shipping_weight_brackets.delete_one({"id": bracket_id})
    await db.shipping_rates.delete_many({"weight_bracket_id": bracket_id})
    return {"ok": True}


@api_router.get("/admin/shipping/rates")
async def admin_list_rates(admin: dict = Depends(require_full_admin)):
    return await db.shipping_rates.find({}, {"_id": 0}).to_list(5000)


@api_router.post("/admin/shipping/rates")
async def admin_upsert_rate(data: ShippingRateInput, admin: dict = Depends(require_full_admin)):
    key = {"shipping_option_id": data.shipping_option_id, "region": data.region,
           "collection": data.collection, "weight_bracket_id": data.weight_bracket_id}
    existing = await db.shipping_rates.find_one(key, {"_id": 0})
    if existing:
        await db.shipping_rates.update_one(key, {"$set": {"price": data.price}})
        existing["price"] = data.price
        return existing
    doc = data.model_dump()
    doc["id"] = str(uuid.uuid4())
    await db.shipping_rates.insert_one(doc)
    doc.pop("_id", None)
    return doc


@api_router.delete("/admin/shipping/rates/{rate_id}")
async def admin_delete_rate(rate_id: str, admin: dict = Depends(require_full_admin)):
    await db.shipping_rates.delete_one({"id": rate_id})
    return {"ok": True}


@api_router.get("/admin/shipping/unloading-service")
async def admin_get_unloading_service(admin: dict = Depends(require_full_admin)):
    doc = await db.shipping_settings.find_one({"id": UNLOADING_SERVICE_SETTINGS_ID}, {"_id": 0})
    return doc or {"id": UNLOADING_SERVICE_SETTINGS_ID, "price": DEFAULT_UNLOADING_SERVICE_PRICE,
                   "label": "Consegna a piano strada"}


@api_router.put("/admin/shipping/unloading-service")
async def admin_set_unloading_service(data: UnloadingServiceInput, admin: dict = Depends(require_full_admin)):
    doc = {"id": UNLOADING_SERVICE_SETTINGS_ID, "price": data.price, "label": data.label}
    await db.shipping_settings.update_one({"id": UNLOADING_SERVICE_SETTINGS_ID}, {"$set": doc}, upsert=True)
    return doc


@api_router.get("/admin/shipping/regions")
async def admin_list_regions(admin: dict = Depends(require_full_admin)):
    return ITALIAN_REGIONS


@api_router.get("/admin/vat")
async def admin_get_vat(admin: dict = Depends(require_full_admin)):
    vat_rate_products, vat_rate_shipping = await get_vat_rates()
    return {"vat_rate_products": vat_rate_products, "vat_rate_shipping": vat_rate_shipping}


@api_router.put("/admin/vat")
async def admin_set_vat(data: VatSettingsInput, admin: dict = Depends(require_full_admin)):
    doc = {"id": VAT_SETTINGS_ID, "vat_rate_products": data.vat_rate_products,
           "vat_rate_shipping": data.vat_rate_shipping}
    await db.settings.update_one({"id": VAT_SETTINGS_ID}, {"$set": doc}, upsert=True)
    return {"vat_rate_products": doc["vat_rate_products"], "vat_rate_shipping": doc["vat_rate_shipping"]}


@api_router.get("/admin/payment-settings")
async def admin_get_payment_settings(admin: dict = Depends(require_full_admin)):
    return await get_payment_settings()


@api_router.put("/admin/payment-settings")
async def admin_set_payment_settings(data: PaymentSettingsInput, admin: dict = Depends(require_full_admin)):
    doc = {"id": PAYMENT_SETTINGS_ID, **data.model_dump()}
    await db.settings.update_one({"id": PAYMENT_SETTINGS_ID}, {"$set": doc}, upsert=True)
    doc.pop("id", None)
    return doc


# ---------------------------------------------------------------------------
# Checkout / Payments
# ---------------------------------------------------------------------------
@api_router.post("/checkout", dependencies=[limit("checkout", 10, 60)])
async def create_checkout(data: CheckoutInput, request: Request):
    _require(data.accept_terms, "Per procedere devi accettare le Condizioni di vendita e confermare di aver letto l'informativa privacy.")
    _require(data.accept_withdrawal_info, "Per procedere devi confermare di aver letto l'informativa sul diritto di recesso.")
    subtotal, weight, lines = await _price_cart(data.items)
    if not lines:
        raise HTTPException(400, "Carrello vuoto")
    if data.billing and data.billing.is_business and not (data.billing.sdi_code or "").strip() and not (data.billing.pec_address or "").strip():
        raise HTTPException(400, "Per la fatturazione azienda indica il Codice SDI oppure l'indirizzo PEC.")
    quote = await _quote_shipping(data.shipping_option_id, data.shipping_address.region,
                                   subtotal, weight, lines)
    if not quote["available"]:
        raise HTTPException(400, "Spedizione non disponibile per questa regione/categoria/peso. "
                                  "Contatta il nostro ufficio spedizioni.")
    shipping_cost = quote["shipping_cost"]
    shipping_opt = next(o for o in SHIPPING_OPTIONS if o["id"] == data.shipping_option_id)
    vat_rate_products, vat_rate_shipping = await get_vat_rates()
    vat_amount_products, vat_amount_shipping, vat_amount_total = compute_vat(
        subtotal, shipping_cost, vat_rate_products, vat_rate_shipping)
    total = round(subtotal + shipping_cost + vat_amount_total, 2)

    user = await resolve_user(request)
    order_id = str(uuid.uuid4())
    order_number = "CI-" + datetime.now().strftime("%y%m%d") + "-" + order_id[:6].upper()

    payment_method = data.payment_method if data.payment_method in ("bank_transfer", "card") else "bank_transfer"

    base_order = {
        "id": order_id, "order_number": order_number,
        "user_id": user["id"] if user else None,
        "customer": data.customer.model_dump(),
        "shipping_address": data.shipping_address.model_dump(),
        "billing": data.billing.model_dump() if data.billing else {},
        "items": lines, "subtotal": subtotal, "weight_kg": weight,
        "shipping_option": {"id": shipping_opt["id"], "name": shipping_opt["name"]},
        "shipping_cost": shipping_cost, "shipping_breakdown": quote["breakdown"],
        "unloading_service_price": quote.get("unloading_service_price", 0.0),
        "vat_rate_products": vat_rate_products, "vat_rate_shipping": vat_rate_shipping,
        "vat_amount_products": vat_amount_products, "vat_amount_shipping": vat_amount_shipping,
        "vat_amount_total": vat_amount_total,
        "total": total, "payment_method": payment_method,
        "tracking": "",
        "consents": _consent_record(request, ["terms", "privacy", "withdrawal_info"]),
        "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat()}

    if payment_method == "card":
        _require_card_enabled()
        origin_url = _safe_origin(data.origin_url)
        stripe_lines = []
        for ln in lines:
            stripe_lines.append({
                "price_data": {"currency": "eur",
                               "product_data": {"name": f"{ln['collection']} — {ln['name']}"},
                               "unit_amount": int(round(ln["price"] * 100))},
                "quantity": ln["quantity"]})
        if shipping_cost > 0:
            stripe_lines.append({
                "price_data": {"currency": "eur",
                               "product_data": {"name": f"Spedizione — {shipping_opt['name']}"},
                               "unit_amount": int(round(shipping_cost * 100))},
                "quantity": 1})
        if vat_amount_total > 0:
            vat_label = (f"IVA {vat_rate_products:g}%" if vat_rate_products == vat_rate_shipping
                         else f"IVA {vat_rate_products:g}% prodotti / {vat_rate_shipping:g}% trasporto")
            stripe_lines.append({
                "price_data": {"currency": "eur",
                               "product_data": {"name": vat_label},
                               "unit_amount": int(round(vat_amount_total * 100))},
                "quantity": 1})

        session = stripe.checkout.Session.create(
            line_items=stripe_lines,
            mode="payment",
            customer_email=data.customer.email,
            locale="it",
            payment_intent_data={"description": f"Ordine {order_number} — Ceramica Incontro",
                                 "metadata": {"order_number": order_number}},
            success_url=f"{origin_url}/payment/success?sid={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{origin_url}/payment/cancel",
            metadata={"order_id": order_id, "order_number": order_number})

        order = {**base_order, "status": "pending", "payment_status": "pending",
                 "session_id": session.id}
        await db.orders.insert_one(order)
        await db.payment_transactions.insert_one({
            "session_id": session.id, "order_id": order_id, "user_id": user["id"] if user else None,
            "amount": total, "currency": "eur", "status": "initiated", "payment_status": "pending",
            "created_at": now_utc(), "updated_at": now_utc()})
        await _notify_admin_order(order, "new_card")

        return {"checkout_url": session.url, "session_id": session.id, "order_number": order_number,
                "payment_method": payment_method}

    # Bank transfer ("bonifico"): no Stripe involved. Order is confirmed immediately;
    # payment is settled offline once the transfer arrives.
    order = {**base_order,
             "status": "pending",
             "payment_status": "awaiting_transfer",
             "session_id": None}
    await db.orders.insert_one(order)

    if not order.get("email_sent"):
        await db.orders.update_one({"id": order_id}, {"$set": {"email_sent": True}})
        await _safe_send(data.customer.email,
                         f"Ordine confermato {order_number} — Ceramica Incontro",
                         await _order_email_html(order))
    await _notify_admin_order(order, "new_transfer")

    return {"checkout_url": f"{_safe_origin(data.origin_url)}/payment/confirmation?order={order_number}&method={payment_method}",
            "session_id": None, "order_number": order_number, "payment_method": payment_method}


async def _mark_paid(session_id: str, payment_intent=None):
    tx = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    await db.payment_transactions.update_one(
        {"session_id": session_id, "payment_status": {"$ne": "paid"}},
        {"$set": {"status": "completed", "payment_status": "paid",
                  "stripe_payment_intent_id": payment_intent, "updated_at": now_utc()}})

    if tx and tx.get("kind") == "sample":
        res = await db.sample_requests.update_one(
            {"session_id": session_id, "payment_status": {"$ne": "paid"}},
            {"$set": {"payment_status": "paid", "status": "requested", "updated_at": now_utc().isoformat()}})
        if res.modified_count:
            req = await db.sample_requests.find_one({"session_id": session_id}, {"_id": 0})
            if req and not req.get("email_sent"):
                await db.sample_requests.update_one({"id": req["id"]}, {"$set": {"email_sent": True}})
                await _safe_send(req["customer"]["email"],
                                 f"Richiesta campioni confermata {req['request_number']} — Ceramica Incontro",
                                 await _sample_email_html(req))
                if ADMIN_NOTIFY_EMAIL:
                    await _safe_send(ADMIN_NOTIFY_EMAIL,
                                     f"Nuova richiesta campioni {req['request_number']}",
                                     _admin_notify_email_html("Nuova richiesta campioni (pagata)", [
                                         ("Numero", req["request_number"]), ("Cliente", req["customer"]["name"]),
                                         ("Email", req["customer"]["email"]),
                                         ("Campioni", ", ".join(i["name"] for i in req["items"])),
                                         ("Pagamento", "Carta (confermato)"),
                                     ]))
        return

    res = await db.orders.update_one(
        {"session_id": session_id, "payment_status": {"$ne": "paid"}},
        {"$set": {"payment_status": "paid", "status": "processing", "updated_at": now_utc().isoformat()}})
    if res.modified_count:
        order = await db.orders.find_one({"session_id": session_id}, {"_id": 0})
        if order and not order.get("email_sent"):
            await db.orders.update_one({"id": order["id"]}, {"$set": {"email_sent": True}})
            await _safe_send(order["customer"]["email"],
                             f"Ordine confermato {order['order_number']} — Ceramica Incontro",
                             await _order_email_html(order))
        if order:
            await _notify_admin_order(order, "paid_card")


async def _mark_card_expired(session_id: str):
    """Sessione di pagamento Stripe scaduta senza pagamento: ordine annullato + avviso admin."""
    await db.orders.update_one({"session_id": session_id, "payment_status": {"$ne": "paid"}},
                               {"$set": {"status": "cancelled", "payment_status": "expired",
                                         "updated_at": now_utc().isoformat()}})
    await db.payment_transactions.update_one({"session_id": session_id, "payment_status": {"$ne": "paid"}},
                                             {"$set": {"status": "expired", "payment_status": "expired",
                                                       "updated_at": now_utc()}})
    order = await db.orders.find_one({"session_id": session_id}, {"_id": 0})
    if order and order.get("payment_status") == "expired":
        await _notify_admin_order(order, "unpaid_card")


# ---------------------------------------------------------------------------
# Controllo periodico dei pagamenti non arrivati (bonifico dopo 5 giorni lavorativi,
# carta con sessione Stripe scaduta). Gira all'avvio e poi ogni ora finché il server è acceso.
# ---------------------------------------------------------------------------
TRANSFER_WORKING_DAYS = 5
PAYMENT_WATCH_INTERVAL_S = 3600


def _easter(year: int):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime(year, month, day).date()


def _is_working_day(d) -> bool:
    if d.weekday() >= 5:
        return False
    fixed = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26)}
    if (d.month, d.day) in fixed:
        return False
    return d != _easter(d.year) + timedelta(days=1)  # Lunedì dell'Angelo


def _add_working_days(start: datetime, n: int) -> datetime:
    """start + n giorni lavorativi (lun-ven, escluse le festività nazionali), stessa ora del giorno."""
    from zoneinfo import ZoneInfo
    local = start.astimezone(ZoneInfo("Europe/Rome"))
    added = 0
    while added < n:
        local = local + timedelta(days=1)
        if _is_working_day(local.date()):
            added += 1
    return local.astimezone(timezone.utc)


async def _transfer_reminder_email_html(order: dict) -> str:
    pay = await get_payment_settings()
    n = escape(str(order["order_number"]))
    inner = (
        f'<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Promemoria: ordine in attesa di bonifico</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(order.get("customer", {}).get("name", "")))}, '
        f'non risulta ancora arrivato il bonifico per l&rsquo;ordine <strong>{n}</strong> '
        f'(totale <strong>&euro; {order.get("total", 0):.2f}</strong>). Ti ricordiamo i dati per il pagamento:</p>'
        f'<table role="presentation" width="100%" style="margin:16px 0;font-size:14px;background:#F8F6F2;padding:12px">'
        f'<tr><td style="padding:4px 0;color:#78716C">Beneficiario</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_holder"])}</td></tr>'
        f'<tr><td style="padding:4px 0;color:#78716C">IBAN</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_iban"])}</td></tr>'
        + (f'<tr><td style="padding:4px 0;color:#78716C">BIC/SWIFT</td><td style="padding:4px 0;text-align:right;color:#1C1917">{escape(pay["bank_transfer_bic"])}</td></tr>' if pay["bank_transfer_bic"] else "")
        + f'<tr><td style="padding:4px 0;color:#78716C">Importo</td><td style="padding:4px 0;text-align:right;color:#1C1917">&euro; {order.get("total", 0):.2f}</td></tr>'
        f'<tr><td style="padding:4px 0;color:#78716C">Causale</td><td style="padding:4px 0;text-align:right;color:#1C1917">{n}</td></tr>'
        f'</table>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Se hai gi&agrave; fatto il bonifico, non serve fare nulla: '
        f'l&rsquo;accredito pu&ograve; richiedere qualche giorno. Senza pagamento l&rsquo;ordine pu&ograve; essere annullato. '
        f'Per qualsiasi dubbio rispondi a questa email.</p>'
        f'<p style="margin:24px 0"><a href="{_order_track_url(order)}" '
        f'style="background:#C05A3E;color:#fff;text-decoration:none;padding:12px 24px;font-size:14px;display:inline-block">'
        f'Vedi lo stato dell&rsquo;ordine</a></p>')
    return _brand_wrap(inner)


async def _check_unpaid_orders():
    now = now_utc()
    # Bonifici: solo ordini creati con questa funzione attiva (hanno già avuto l'avviso "new_transfer").
    cursor = db.orders.find({"payment_method": "bank_transfer", "payment_status": "awaiting_transfer",
                             "status": "pending", "admin_notified.new_transfer": {"$exists": True},
                             "admin_notified.unpaid_transfer": {"$exists": False}}, {"_id": 0})
    async for o in cursor:
        try:
            due = _add_working_days(datetime.fromisoformat(o["created_at"]), TRANSFER_WORKING_DAYS)
        except Exception:
            continue
        if due > now:
            continue
        if await _notify_admin_order(o, "unpaid_transfer"):
            await _safe_send(o["customer"]["email"],
                             f"Promemoria bonifico — ordine {o['order_number']} — Ceramica Incontro",
                             await _transfer_reminder_email_html(o))
    # Carta: sessione Stripe ancora "in attesa" dopo 24 ore -> chiedo a Stripe com'è finita
    # (rimedia anche a un webhook non arrivato).
    if not STRIPE_ENABLED:
        return
    cutoff = now - timedelta(hours=25)
    cursor = db.orders.find({"payment_method": "card", "payment_status": "pending", "status": "pending",
                             "session_id": {"$ne": None}, "admin_notified.new_card": {"$exists": True},
                             "admin_notified.unpaid_card": {"$exists": False}}, {"_id": 0})
    async for o in cursor:
        try:
            if datetime.fromisoformat(o["created_at"]) > cutoff:
                continue
            sess = await asyncio.to_thread(stripe.checkout.Session.retrieve, o["session_id"])
        except Exception as e:
            logger.warning(f"Controllo pagamento {o.get('order_number')}: {e}")
            continue
        if sess.payment_status == "paid" or sess.status == "complete":
            await _mark_paid(o["session_id"], sess.payment_intent)
        elif sess.status == "expired":
            await _mark_card_expired(o["session_id"])


async def _payment_watch_loop():
    await asyncio.sleep(60)
    while True:
        try:
            await _check_unpaid_orders()
        except Exception as e:
            logger.error(f"Controllo pagamenti non riuscito: {e}")
        await asyncio.sleep(PAYMENT_WATCH_INTERVAL_S)


@api_router.get("/payments/config")
async def payments_config():
    return {"card_enabled": STRIPE_ENABLED, "bank_transfer_enabled": True}


@api_router.get("/payments/status/{session_id}", dependencies=[limit("paystatus", 120, 10)])
async def payment_status(session_id: str):
    record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    if not record:
        raise HTTPException(404, "Transazione non trovata")
    if record.get("payment_status") != "paid":
        try:
            s = stripe.checkout.Session.retrieve(session_id)
            if s.payment_status == "paid" or s.status == "complete":
                await _mark_paid(session_id, s.payment_intent)
                record = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
        except stripe.StripeError:
            pass
    order = await db.orders.find_one({"session_id": session_id}, {"_id": 0})
    sample = await db.sample_requests.find_one({"session_id": session_id}, {"_id": 0})
    return {"session_id": record["session_id"], "status": record["status"],
            "payment_status": record["payment_status"],
            "order_number": order["order_number"] if order else (sample["request_number"] if sample else None),
            "kind": record.get("kind", "order")}


@api_router.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(400, "Firma non valida")
    obj, t = event["data"]["object"], event["type"]
    if t == "checkout.session.completed":
        await _mark_paid(obj["id"], obj.get("payment_intent"))
    elif t == "checkout.session.expired":
        await _mark_card_expired(obj["id"])
        await db.sample_requests.update_one({"session_id": obj["id"]},
                                   {"$set": {"status": "cancelled", "payment_status": "expired"}})
    elif t == "charge.refunded":
        pi = obj.get("payment_intent")
        tx = await db.payment_transactions.find_one({"stripe_payment_intent_id": pi}, {"_id": 0})
        if tx and tx.get("order_id"):
            await db.payment_transactions.update_one(
                {"stripe_payment_intent_id": pi},
                {"$set": {"status": "refunded", "payment_status": "refunded", "updated_at": now_utc()}})
            await db.orders.update_one(
                {"id": tx["order_id"]},
                {"$set": {"status": "refunded", "payment_status": "refunded", "updated_at": now_utc().isoformat()}})
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
_CUSTOMER_HIDDEN = {"invoice": 0, "invoice_email": 0}  # fattura/ricevuta: solo nel pannello admin


@api_router.get("/orders")
async def my_orders(user: dict = Depends(require_user)):
    q = {"user_id": user["id"]}
    if user.get("email_verified"):
        q = {"$or": [q, {"user_id": None,
                         "customer.email": {"$regex": f"^{re.escape(user['email'])}$", "$options": "i"}}]}
    cursor = db.orders.find(q, {"_id": 0, **_CUSTOMER_HIDDEN}).sort("created_at", -1)
    return await cursor.to_list(200)


@api_router.get("/orders/{order_id}")
async def get_order(order_id: str, user: dict = Depends(require_user)):
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o or (o.get("user_id") != user["id"] and user.get("role") != "admin"):
        raise HTTPException(404, "Ordine non trovato")
    if user.get("role") != "admin":
        for k in _CUSTOMER_HIDDEN:
            o.pop(k, None)
    return o


class OrderLookupInput(BaseModel):
    order_number: str = Field(min_length=3, max_length=40)
    email: EmailStr


@api_router.post("/orders/lookup")
async def order_lookup(data: OrderLookupInput, request: Request):
    """Trova il tuo ordine: il cliente indica numero ordine ed email usata; se coincidono
    restituisce il numero per aprire la pagina Stato ordine. Tentativi limitati per IP."""
    await _withdrawal_rate_limit(request)
    number = data.order_number.strip().upper()
    o = await db.orders.find_one({"order_number": number}, {"_id": 0, "order_number": 1, "customer": 1})
    if not o or str((o.get("customer") or {}).get("email", "")).strip().lower() != data.email.strip().lower():
        raise HTTPException(404, "Ordine non trovato o email non corrispondente. Controlla i dati e riprova.")
    return {"order_number": o["order_number"]}


@api_router.get("/track/{order_number}", dependencies=[limit("track", 60, 60)])
async def track_order(order_number: str):
    """Public, no-login order status lookup — the link sent by email to the customer
    for every status change. Only exposes what the customer needs to see, not full
    billing/financial detail."""
    o = await db.orders.find_one({"order_number": order_number}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Ordine non trovato")
    return {
        "order_number": o["order_number"],
        "status": o.get("status", "pending"),
        "status_label": ORDER_STATUS_LABEL_IT.get(o.get("status", "pending"), o.get("status")),
        "tracking": o.get("tracking", ""),
        "created_at": o.get("created_at"),
        "updated_at": o.get("updated_at"),
        "customer_name": " ".join((w[0] + ".") for w in str(o.get("customer", {}).get("name", "")).split()[:3]),
        "shipping_option": o.get("shipping_option", {}).get("name", ""),
        "total": o.get("total", 0),
        "items": [
            {"name": it.get("name"), "quantity": it.get("quantity"), "image": it.get("image")}
            for it in o.get("items", [])
        ],
    }


@api_router.get("/admin/orders")
async def admin_orders(admin: dict = Depends(require_admin), status: Optional[str] = None):
    q = {}
    if status and status != "all":
        q["status"] = status
    cursor = db.orders.find(q, {"_id": 0}).sort("created_at", -1)
    return await cursor.to_list(500)


@api_router.put("/admin/orders/{order_id}/status")
async def update_order_status(order_id: str, data: OrderStatusInput, admin: dict = Depends(require_admin)):
    before = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not before:
        raise HTTPException(404, "Ordine non trovato")
    if data.status == "invoiced" and not await db.order_invoices.find_one({"order_id": order_id}, {"_id": 1}):
        raise HTTPException(400, "Allega prima la fattura o la ricevuta")
    res = await db.orders.update_one(
        {"id": order_id},
        {"$set": {"status": data.status, "tracking": data.tracking, "updated_at": now_utc().isoformat()}})
    if res.matched_count == 0:
        raise HTTPException(404, "Ordine non trovato")
    # Bonifico: quando l'amministratore mette l'ordine "In lavorazione" (o spedito/consegnato)
    # il bonifico vale come ricevuto -> pagamento segnato "paid" + avviso "Pagamento ricevuto".
    if (data.status in ("processing", "shipped", "delivered", "invoiced")
            and before.get("payment_method") == "bank_transfer"
            and before.get("payment_status") == "awaiting_transfer"):
        paid = await db.orders.update_one(
            {"id": order_id, "payment_status": "awaiting_transfer"},
            {"$set": {"payment_status": "paid", "paid_at": now_utc().isoformat()}})
        if paid.modified_count:
            order = await db.orders.find_one({"id": order_id}, {"_id": 0})
            await _notify_admin_order(order, "paid_transfer")
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    # Notify the customer by email on every status change, with a link to the public
    # order-tracking page (no login required).
    if before.get("status") != data.status and order.get("customer", {}).get("email"):
        if data.status == "invoiced":
            # Fatturato: email con il PDF allegato; esito salvato nell'ordine (invoice_email).
            await _send_invoice_email(order)
            order = await db.orders.find_one({"id": order_id}, {"_id": 0})
        else:
            label = ORDER_STATUS_LABEL_IT.get(data.status, data.status)
            await _safe_send(order["customer"]["email"],
                             f"Ordine {order['order_number']} — {label} — Ceramica Incontro",
                             _order_status_email_html(order))
    return order


# ---------------------------------------------------------------------------
# Fattura / ricevuta dell'ordine (PDF caricato dall'amministratore, solo admin può scaricarlo)
# ---------------------------------------------------------------------------
INVOICE_MAX_BYTES = 4 * 1024 * 1024
INVOICE_KINDS = {"fattura": "Fattura", "ricevuta": "Ricevuta"}


class InvoiceInput(BaseModel):
    kind: str
    filename: str = ""
    data_b64: str = ""  # PDF in base64 (anche "data:application/pdf;base64,..."); vuoto = cambia solo il tipo


def _invoice_meta(doc: dict) -> dict:
    return {"kind": doc["kind"], "filename": doc["filename"], "size": doc["size"], "uploaded_at": doc["uploaded_at"]}


def _invoice_filename(name: str, kind: str, order: dict) -> str:
    base = re.sub(r"\.pdf$", "", (name or "").strip(), flags=re.I)
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-._")[:80]
    if not base:
        base = f"{INVOICE_KINDS[kind]}-{order['order_number']}"
    return base + ".pdf"


async def _admin_order(order_id: str) -> dict:
    o = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Ordine non trovato")
    return o


async def _send_invoice_email(order: dict) -> dict:
    """Email "Fatturato" con il PDF allegato. Salva l'esito in order.invoice_email e lo restituisce."""
    inv = await db.order_invoices.find_one({"order_id": order["id"]}, {"_id": 0})
    to = order.get("customer", {}).get("email", "")
    rec = {"at": now_utc().isoformat(), "to": to, "ok": False, "attachment": False, "error": ""}
    if not inv:
        rec["error"] = "Nessun PDF allegato all'ordine"
    elif not to:
        rec["error"] = "L'ordine non ha un indirizzo email"
    else:
        shown = dict(order, status="invoiced")
        label = ORDER_STATUS_LABEL_IT["invoiced"]
        try:
            msg_id = await send_email(
                to=to, subject=f"Ordine {order['order_number']} — {label} — Ceramica Incontro",
                html=_order_status_email_html(shown, attachment_kind=inv["kind"]),
                attachments=[{"filename": inv["filename"], "mime": "application/pdf", "data": bytes(inv["data"])}],
                require_attachments=True)
            if msg_id is None:
                rec["error"] = "Email non configurata sul server: nessuna email inviata"
            else:
                rec.update(ok=True, attachment=True)
        except EmailAttachmentMissing as e:
            rec.update(ok=True, attachment=False, error=str(e))
        except Exception as e:
            rec["error"] = f"Email non inviata: {e}"
    if rec["error"]:
        logger.error(f"Email fattura ordine {order.get('order_number')}: {rec['error']}")
    await db.orders.update_one({"id": order["id"]}, {"$set": {"invoice_email": rec}})
    return rec


@api_router.put("/admin/orders/{order_id}/invoice")
async def admin_upload_invoice(order_id: str, data: InvoiceInput, admin: dict = Depends(require_admin)):
    import base64
    import binascii
    order = await _admin_order(order_id)
    kind = (data.kind or "").strip().lower()
    if kind not in INVOICE_KINDS:
        raise HTTPException(400, "Scegli Fattura o Ricevuta")
    existing = await db.order_invoices.find_one({"order_id": order_id}, {"_id": 0, "data": 0})
    raw_b64 = (data.data_b64 or "").strip()
    if not raw_b64:
        if not existing:
            raise HTTPException(400, "Scegli il file PDF da allegare")
        await db.order_invoices.update_one({"order_id": order_id}, {"$set": {"kind": kind}})
        existing["kind"] = kind
        meta = _invoice_meta(existing)
    else:
        if raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[-1]
        if len(raw_b64) > (INVOICE_MAX_BYTES * 4) // 3 + 8:
            raise HTTPException(400, "Il PDF supera i 4 MB")
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, "File non valido")
        if len(raw) > INVOICE_MAX_BYTES:
            raise HTTPException(400, "Il PDF supera i 4 MB")
        if not raw.startswith(b"%PDF-"):
            raise HTTPException(400, "Il file non è un PDF valido")
        doc = {"order_id": order_id, "kind": kind, "filename": _invoice_filename(data.filename, kind, order),
               "size": len(raw), "data": raw, "uploaded_at": now_utc().isoformat(), "uploaded_by": admin.get("email", "")}
        await db.order_invoices.replace_one({"order_id": order_id}, doc, upsert=True)
        meta = _invoice_meta(doc)
    await db.orders.update_one({"id": order_id}, {"$set": {"invoice": meta}})
    return meta


@api_router.get("/admin/orders/{order_id}/invoice")
async def admin_get_invoice(order_id: str, admin: dict = Depends(require_admin)):
    inv = await db.order_invoices.find_one({"order_id": order_id}, {"_id": 0})
    if not inv:
        raise HTTPException(404, "Nessun PDF allegato")
    return Response(content=bytes(inv["data"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{inv["filename"]}"',
                             "Cache-Control": "no-store"})


@api_router.delete("/admin/orders/{order_id}/invoice")
async def admin_delete_invoice(order_id: str, admin: dict = Depends(require_admin)):
    await _admin_order(order_id)
    await db.order_invoices.delete_one({"order_id": order_id})
    await db.orders.update_one({"id": order_id}, {"$unset": {"invoice": ""}})
    return {"ok": True}


@api_router.post("/admin/orders/{order_id}/invoice/send")
async def admin_resend_invoice(order_id: str, admin: dict = Depends(require_admin)):
    order = await _admin_order(order_id)
    if not await db.order_invoices.find_one({"order_id": order_id}, {"_id": 1}):
        raise HTTPException(400, "Allega prima la fattura o la ricevuta")
    await _send_invoice_email(order)
    return await db.orders.find_one({"id": order_id}, {"_id": 0})


# ---------------------------------------------------------------------------
# Recesso online ("Recedere dal contratto qui") — Direttiva (UE) 2023/2673, art. 11 bis
# Passo 1: numero ordine + email -> prodotti dell'ordine. Passo 2: "Conferma il recesso"
# -> richiesta salvata, ricevuta al cliente (data/ora, contenuto) e avviso all'amministratore.
# ---------------------------------------------------------------------------
WITHDRAWAL_RL_MAX = 15  # tentativi per IP all'ora (anti abuso/indovinare numeri ordine)
PUBLIC_CONTACT_EMAIL = "info@ceramicaincontro.it"  # indirizzo mostrato ai clienti


class WithdrawalLookupInput(BaseModel):
    order_number: str = Field(min_length=3, max_length=40)
    email: EmailStr


class WithdrawalItemInput(BaseModel):
    index: int = Field(ge=0, le=500)
    quantity: int = Field(ge=1, le=100000)


class WithdrawalInput(WithdrawalLookupInput):
    items: List[WithdrawalItemInput] = Field(min_length=1, max_length=200)
    note: Optional[str] = Field(default="", max_length=1000)


async def _withdrawal_rate_limit(request: Request):
    ip = sec.client_ip(request)
    since = now_utc() - timedelta(hours=1)
    if await db.withdrawal_rl.count_documents({"ip": ip, "at": {"$gte": since}}) >= WITHDRAWAL_RL_MAX:
        raise HTTPException(429, "Troppi tentativi. Riprova tra un'ora oppure scrivici a " + PUBLIC_CONTACT_EMAIL + ".")
    await db.withdrawal_rl.insert_one({"ip": ip, "at": now_utc()})


async def _withdrawal_order(data: WithdrawalLookupInput) -> dict:
    number = data.order_number.strip().upper()
    if number.startswith("CS-"):  # richieste di campioni: gratuiti, fuori dal recesso
        raise HTTPException(400, "Il recesso vale per gli ordini di acquisto (numero che inizia con CI-). "
                                 "Le richieste di campioni sono gratuite e non rientrano nel recesso.")
    o = await db.orders.find_one({"order_number": number}, {"_id": 0})
    if not o or str(o.get("customer", {}).get("email", "")).strip().lower() != str(data.email).strip().lower():
        raise HTTPException(404, "Non troviamo un ordine con questo numero e questa email. "
                                 "Controlla i dati nell'email di conferma dell'ordine.")
    if o.get("status") in ("cancelled", "refunded"):
        raise HTTPException(400, "Questo ordine risulta già " +
                            ORDER_STATUS_LABEL_IT.get(o["status"], o["status"]).lower() +
                            ". Per dubbi scrivici a " + PUBLIC_CONTACT_EMAIL + ".")
    return o


def _withdrawal_receipt_html(order: dict, w: dict) -> str:
    rows = "".join(
        f'<tr><td style="padding:6px 0;color:#1C1917">{escape(str(it["name"]))}</td>'
        f'<td style="padding:6px 0;text-align:right;color:#1C1917">{int(it["quantity"])} conf.</td></tr>'
        for it in w["items"])
    def kv(k, v):
        return (f'<tr><td style="padding:4px 0;color:#78716C">{escape(k)}</td>'
                f'<td style="padding:4px 0;text-align:right;color:#1C1917">{escape(str(v))}</td></tr>')
    note = (f'<p style="color:#57534E;font-size:14px;line-height:1.6"><strong>Tua nota:</strong> {escape(w["note"])}</p>'
            if w.get("note") else "")
    inner = (
        '<h1 style="font-size:22px;color:#1C1917;margin:0 0 8px">Ricevuta della richiesta di recesso</h1>'
        f'<p style="color:#57534E;font-size:14px;line-height:1.6">Ciao {escape(str(order.get("customer", {}).get("name", "")))}, '
        'abbiamo ricevuto la tua dichiarazione di recesso dal contratto. Conserva questa email: è la ricevuta, '
        'con il contenuto e la data e ora in cui l&rsquo;abbiamo ricevuta.</p>'
        '<table role="presentation" width="100%" style="margin:16px 0;font-size:14px;background:#F8F6F2;padding:12px">'
        + kv("Numero richiesta", w["request_number"])
        + kv("Ricevuta il", w["received_at_local"] + " (ora italiana)")
        + kv("Numero ordine", order["order_number"])
        + kv("Data ordine", _rome_time(order.get("created_at")))
        + kv("Nome", order.get("customer", {}).get("name", ""))
        + kv("Email", order.get("customer", {}).get("email", ""))
        + '</table>'
        '<h2 style="font-size:15px;color:#1C1917;margin:20px 0 6px">Prodotti per cui recedi</h2>'
        f'<table role="presentation" width="100%" style="font-size:14px;margin:0 0 16px">{rows}</table>'
        + note +
        '<h2 style="font-size:15px;color:#1C1917;margin:20px 0 6px">Cosa succede ora</h2>'
        '<p style="color:#57534E;font-size:14px;line-height:1.6">Ti contatteremo per concordare il ritiro o la '
        'spedizione del reso. Devi restituire i beni entro 14 giorni da oggi, integri e nell&rsquo;imballo originale.</p>'
        '<p style="color:#57534E;font-size:14px;line-height:1.6">Rimborsiamo tutti i pagamenti ricevuti, comprese le '
        'spese di consegna standard; le spese di restituzione sono a carico dell&rsquo;acquirente. Il rimborso avviene '
        'una volta ricevuta la merce e verificata la sua integrit&agrave;. Il rimborso arriva entro 14 giorni da oggi, '
        'con lo stesso mezzo di pagamento (o bonifico). Se un prodotto è arrivato danneggiato o non conforme, la '
        'spedizione del reso è a carico nostro. Il diritto di recesso spetta ai consumatori e non si applica ai prodotti '
        'su misura o realizzati apposta per il cliente.</p>'
        f'<p style="margin:24px 0"><a href="{STORE_URL}/recesso" '
        'style="background:#C05A3E;color:#fff;text-decoration:none;padding:12px 24px;font-size:14px;display:inline-block">'
        'Condizioni di recesso</a></p>'
        '<p style="color:#78716C;font-size:13px;line-height:1.6">Per qualsiasi dubbio rispondi a questa email.</p>')
    return _brand_wrap(inner)


@api_router.post("/withdrawals/lookup")
async def withdrawal_lookup(data: WithdrawalLookupInput, request: Request):
    await _withdrawal_rate_limit(request)
    o = await _withdrawal_order(data)
    return {
        "order_number": o["order_number"],
        "created_at": o.get("created_at"),
        "status_label": ORDER_STATUS_LABEL_IT.get(o.get("status", "pending"), o.get("status")),
        "customer_name": o.get("customer", {}).get("name", ""),
        "is_business": bool((o.get("billing") or {}).get("is_business")),
        "items": [{"index": i, "name": it.get("name"), "quantity": it.get("quantity"), "image": it.get("image")}
                  for i, it in enumerate(o.get("items", []))],
        "previous_requests": [{"request_number": w.get("request_number"), "received_at": w.get("received_at")}
                              for w in (o.get("withdrawals") or [])],
    }


@api_router.post("/withdrawals")
async def create_withdrawal(data: WithdrawalInput, request: Request):
    await _withdrawal_rate_limit(request)
    o = await _withdrawal_order(data)
    order_items = o.get("items", [])
    chosen, seen = [], set()
    for it in data.items:
        if it.index in seen:
            continue
        seen.add(it.index)
        if it.index >= len(order_items):
            raise HTTPException(400, "Prodotto non presente nell'ordine")
        src = order_items[it.index]
        if it.quantity > int(src.get("quantity", 0)):
            raise HTTPException(400, f"Quantità non valida per {src.get('name')}")
        chosen.append({"index": it.index, "product_id": src.get("product_id"), "name": src.get("name"),
                       "quantity": it.quantity, "ordered_quantity": int(src.get("quantity", 0))})
    received = now_utc()
    wid = str(uuid.uuid4())
    w = {"id": wid,
         "request_number": "RC-" + datetime.now().strftime("%y%m%d") + "-" + wid[:6].upper(),
         "order_id": o["id"], "order_number": o["order_number"],
         "customer": {"name": o.get("customer", {}).get("name", ""), "email": o.get("customer", {}).get("email", "")},
         "items": chosen, "note": (data.note or "").strip(),
         "received_at": received.isoformat(), "received_at_local": _rome_time(received.isoformat()),
         "source": "online_form", "consent": _consent_record(request, ["withdrawal"]),
         "receipt_sent": False}
    await db.withdrawals.insert_one(dict(w))
    await db.orders.update_one({"id": o["id"]}, {"$push": {"withdrawals": {
        k: w[k] for k in ("id", "request_number", "items", "note", "received_at")}},
        "$set": {"updated_at": received.isoformat()}})
    try:
        await send_email(to=w["customer"]["email"],
                         subject=f"Ricevuta recesso {w['request_number']} — ordine {o['order_number']} — Ceramica Incontro",
                         html=_withdrawal_receipt_html(o, w))
        await db.withdrawals.update_one({"id": wid}, {"$set": {"receipt_sent": True}})
        w["receipt_sent"] = True
    except Exception as e:
        logger.error(f"Ricevuta recesso non inviata a {w['customer']['email']}: {e}")
    warning = ("Cliente con dati da AZIENDA: per legge il recesso spetta solo ai consumatori."
               if (o.get("billing") or {}).get("is_business") else "")
    if not w["receipt_sent"]:
        warning = (warning + " " if warning else "") + "ATTENZIONE: la ricevuta al cliente NON è partita, mandala a mano."
    await _notify_admin_order(
        o, "withdrawal", once=False, request_number=w["request_number"], extra_title="Recesso richiesto",
        extra_rows=[("Numero richiesta", w["request_number"]), ("Ricevuta il", w["received_at_local"])]
        + [(f"{it['name']}", f"{it['quantity']} conf. (su {it['ordered_quantity']} conf.)") for it in chosen]
        + ([("Nota del cliente", w["note"])] if w["note"] else []),
        warning=warning)
    return {"request_number": w["request_number"], "received_at": w["received_at"],
            "received_at_local": w["received_at_local"], "order_number": o["order_number"],
            "items": [{"name": it["name"], "quantity": it["quantity"]} for it in chosen],
            "receipt_sent": w["receipt_sent"], "email": w["customer"]["email"]}


# ---------------------------------------------------------------------------
# Richiesta Campioni (free tile samples before purchase)
# ---------------------------------------------------------------------------
SAMPLE_STATUS_OPTS = ["requested", "preparing", "shipped", "delivered"]


@api_router.post("/samples/request", dependencies=[limit("samples", 10, 60)])
async def request_samples(data: SampleRequestInput, request: Request):
    _require(data.accept_privacy, "Per richiedere i campioni devi confermare di aver letto l'informativa privacy.")
    seen = set()
    items = []
    for it in data.items:
        if it.product_id in seen:
            continue
        seen.add(it.product_id)
        p = await db.products.find_one({"id": it.product_id}, {"_id": 0})
        if not p:
            raise HTTPException(400, f"Prodotto {it.product_id} non trovato")
        items.append({"product_id": p["id"], "name": p["name"], "collection": p["collection"], "image": p.get("image", "")})
    if not items:
        raise HTTPException(400, "Seleziona almeno un campione")
    if len(items) > MAX_SAMPLE_ITEMS:
        raise HTTPException(400, f"Puoi richiedere al massimo {MAX_SAMPLE_ITEMS} campioni")

    payment_method = data.payment_method if data.payment_method in ("card", "bank_transfer") else "card"
    origin_url = _safe_origin(data.origin_url)

    user = await resolve_user(request)
    req_id = str(uuid.uuid4())
    req_number = "CS-" + datetime.now().strftime("%y%m%d") + "-" + req_id[:6].upper()
    req = {
        "id": req_id, "request_number": req_number,
        "user_id": user["id"] if user else None,
        "customer": data.customer.model_dump(),
        "shipping_address": data.shipping_address.model_dump(),
        "note": data.note or "", "items": items,
        "payment_method": payment_method, "shipping_fee": SAMPLE_SHIPPING_FEE,
        "tracking": "",
        "consents": _consent_record(request, ["privacy"]),
        "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat()}

    if payment_method == "card":
        _require_card_enabled()
        session = stripe.checkout.Session.create(
            locale="it",
            line_items=[{
                "price_data": {"currency": "eur",
                               "product_data": {"name": "Spedizione campioni (forfait) — Ceramica Incontro"},
                               "unit_amount": int(round(SAMPLE_SHIPPING_FEE * 100))},
                "quantity": 1}],
            mode="payment",
            customer_email=data.customer.email,
            success_url=f"{origin_url}/payment/success?sid={{CHECKOUT_SESSION_ID}}&kind=sample",
            cancel_url=f"{origin_url}/payment/cancel",
            metadata={"sample_request_id": req_id, "request_number": req_number, "kind": "sample"})

        req.update({"status": "pending_payment", "payment_status": "pending", "session_id": session.id})
        await db.sample_requests.insert_one(req)
        await db.payment_transactions.insert_one({
            "session_id": session.id, "kind": "sample", "sample_request_id": req_id,
            "user_id": user["id"] if user else None,
            "amount": SAMPLE_SHIPPING_FEE, "currency": "eur", "status": "initiated", "payment_status": "pending",
            "created_at": now_utc(), "updated_at": now_utc()})

        return {"checkout_url": session.url, "session_id": session.id, "request_number": req_number,
                "payment_method": payment_method}

    # Bank transfer: request registered immediately, awaiting payment offline.
    req.update({"status": "requested", "payment_status": "awaiting_transfer", "session_id": None})
    await db.sample_requests.insert_one(req)

    if not req.get("email_sent"):
        await db.sample_requests.update_one({"id": req_id}, {"$set": {"email_sent": True}})
        await _safe_send(data.customer.email,
                         f"Richiesta campioni ricevuta {req_number} — Ceramica Incontro",
                         await _sample_email_html(req))
    if ADMIN_NOTIFY_EMAIL:
        await _safe_send(ADMIN_NOTIFY_EMAIL,
                         f"Nuova richiesta campioni {req_number}",
                         _admin_notify_email_html("Nuova richiesta campioni", [
                             ("Numero", req_number), ("Cliente", data.customer.name),
                             ("Email", data.customer.email), ("Telefono", data.customer.phone or "-"),
                             ("Campioni", ", ".join(i["name"] for i in items)),
                             ("Pagamento", "Bonifico bancario (in attesa)"),
                         ]))
    return {"checkout_url": f"{origin_url}/payment/confirmation?order={req_number}&method=bank_transfer&kind=sample",
            "session_id": None, "request_number": req_number, "payment_method": payment_method}


@api_router.get("/admin/samples")
async def admin_samples(admin: dict = Depends(require_admin), status: Optional[str] = None):
    q = {}
    if status and status != "all":
        q["status"] = status
    cursor = db.sample_requests.find(q, {"_id": 0}).sort("created_at", -1)
    return await cursor.to_list(500)


@api_router.put("/admin/samples/{request_id}/status")
async def update_sample_status(request_id: str, data: SampleStatusInput, admin: dict = Depends(require_admin)):
    if data.status not in SAMPLE_STATUS_OPTS:
        raise HTTPException(400, "Stato non valido")
    before = await db.sample_requests.find_one({"id": request_id}, {"_id": 0})
    if not before:
        raise HTTPException(404, "Richiesta non trovata")
    await db.sample_requests.update_one(
        {"id": request_id},
        {"$set": {"status": data.status, "tracking": data.tracking, "updated_at": now_utc().isoformat()}})
    req = await db.sample_requests.find_one({"id": request_id}, {"_id": 0})
    sent_flag = f"{data.status}_email_sent"
    if data.status in ("shipped", "delivered") and before.get("status") != data.status and not req.get(sent_flag) \
            and req.get("customer", {}).get("email"):
        await db.sample_requests.update_one({"id": request_id}, {"$set": {sent_flag: True}})
        await _safe_send(req["customer"]["email"],
                         f"Richiesta campioni {req['request_number']} — aggiornamento",
                         _sample_status_email_html(req))
        req[sent_flag] = True
    return req


# ---------------------------------------------------------------------------
# Preventivi Progetto (custom quotes for architects/designers on large supplies)
# ---------------------------------------------------------------------------
QUOTE_STATUS_OPTS = ["new", "in_review", "quoted", "won", "lost"]


@api_router.post("/quotes/request", dependencies=[limit("quotes", 10, 60)])
async def request_quote(data: QuoteRequestInput, request: Request):
    _require(data.accept_privacy, "Per inviare la richiesta devi confermare di aver letto l'informativa privacy.")
    products = []
    for pid in data.product_ids[:20]:
        p = await db.products.find_one({"id": pid}, {"_id": 0})
        if p:
            products.append({"product_id": p["id"], "name": p["name"], "collection": p["collection"]})

    req_id = str(uuid.uuid4())
    req_number = "CQ-" + datetime.now().strftime("%y%m%d") + "-" + req_id[:6].upper()
    q = {
        "id": req_id, "request_number": req_number,
        "name": data.name, "email": data.email, "phone": data.phone, "company": data.company,
        "profession": data.profession, "city": data.city, "project_type": data.project_type,
        "estimated_sqm": data.estimated_sqm, "budget_range": data.budget_range or "",
        "message": data.message, "products": products,
        "status": "new", "quoted_amount": None, "admin_note": "",
        "consents": _consent_record(request, ["privacy"]),
        "created_at": now_utc().isoformat(), "updated_at": now_utc().isoformat()}
    await db.quote_requests.insert_one(q)

    await _safe_send(data.email,
                     f"Richiesta preventivo ricevuta {req_number} — Ceramica Incontro",
                     _quote_email_html(q))
    if ADMIN_NOTIFY_EMAIL:
        await _safe_send(ADMIN_NOTIFY_EMAIL,
                         f"Nuova richiesta preventivo {req_number} ({data.profession})",
                         _admin_notify_email_html("Nuova richiesta preventivo progetto", [
                             ("Numero", req_number), ("Nome", data.name), ("Email", data.email),
                             ("Telefono", data.phone or "-"), ("Azienda", data.company or "-"),
                             ("Profilo", data.profession), ("Progetto", data.project_type),
                             ("Città", data.city or "-"),
                             ("Superficie stimata", f"{data.estimated_sqm} m²" if data.estimated_sqm else "-"),
                         ]))
    return {"request_number": req_number, "id": req_id}


class ContactInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    message: str = Field(default="", max_length=3000)
    accept_privacy: bool = False
    website: str = ""  # trappola antispam: i visitatori veri la lasciano vuota


@api_router.post("/contact", dependencies=[limit("contact", 5, 60)])
async def contact_form(data: ContactInput, request: Request):
    """Modulo "Contattaci" della pagina Contatti del sito aziendale."""
    _require(data.accept_privacy, "Per inviare il messaggio devi acconsentire al trattamento dei dati.")
    if data.website.strip():  # robot: finge di aver inviato, senza mandare nulla
        return {"ok": True}
    doc = {"id": str(uuid.uuid4()), "name": data.name.strip(), "email": data.email,
           "message": data.message.strip(), "consents": _consent_record(request, ["privacy"]),
           "created_at": now_utc().isoformat()}
    await db.contact_requests.insert_one(doc)

    if ADMIN_NOTIFY_EMAIL:
        await _safe_send(ADMIN_NOTIFY_EMAIL, "Richiesta contatto dal sito",
                         _admin_notify_email_html("Richiesta contatto", [
                             ("Da", doc["name"]), ("Email", doc["email"]),
                             ("Messaggio", doc["message"] or "-")]))
    await _safe_send(data.email, "Abbiamo ricevuto il tuo messaggio — Ceramica Incontro",
                     _admin_notify_email_html("Grazie per averci contattato. Ti ricontatteremo al più presto.", [
                         ("Nome", doc["name"]), ("Messaggio", doc["message"] or "-")]))
    return {"ok": True}


@api_router.get("/admin/quotes")
async def admin_quotes(admin: dict = Depends(require_admin), status: Optional[str] = None):
    q = {}
    if status and status != "all":
        q["status"] = status
    cursor = db.quote_requests.find(q, {"_id": 0}).sort("created_at", -1)
    return await cursor.to_list(500)


@api_router.get("/admin/quotes/{quote_id}")
async def admin_quote_detail(quote_id: str, admin: dict = Depends(require_admin)):
    q = await db.quote_requests.find_one({"id": quote_id}, {"_id": 0})
    if not q:
        raise HTTPException(404, "Richiesta non trovata")
    return q


@api_router.put("/admin/quotes/{quote_id}/status")
async def update_quote_status(quote_id: str, data: QuoteStatusInput, admin: dict = Depends(require_admin)):
    if data.status not in QUOTE_STATUS_OPTS:
        raise HTTPException(400, "Stato non valido")
    res = await db.quote_requests.update_one(
        {"id": quote_id},
        {"$set": {"status": data.status, "quoted_amount": data.quoted_amount,
                  "admin_note": data.admin_note or "", "updated_at": now_utc().isoformat()}})
    if res.matched_count == 0:
        raise HTTPException(404, "Richiesta non trovata")
    return await db.quote_requests.find_one({"id": quote_id}, {"_id": 0})


@api_router.get("/admin/stats")
async def admin_stats(admin: dict = Depends(require_admin)):
    # Confirmed = paid by card, or a placed cash/bank_transfer order (settled offline/on delivery).
    confirmed_filter = {"payment_status": {"$in": ["paid", "cod_pending", "awaiting_transfer"]}}
    orders = await db.orders.find(confirmed_filter, {"_id": 0}).to_list(1000)
    revenue = round(sum(o["total"] for o in orders), 2)
    total_orders = await db.orders.count_documents({})
    pending = await db.orders.count_documents({"status": "processing"})
    products = await db.products.count_documents({})
    sample_requests = await db.sample_requests.count_documents({})
    quote_requests = await db.quote_requests.count_documents({"status": {"$in": ["new", "in_review"]}})
    return {"revenue": revenue, "paid_orders": len(orders), "total_orders": total_orders,
            "processing_orders": pending, "products": products,
            "sample_requests": sample_requests, "open_quote_requests": quote_requests}


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------
SEED_PRODUCTS = [
    {"name": "SMUSSO Bianco 7cm", "collection": "SMUSSO", "price": 8.90, "format": "7x60 cm",
     "finish": "Matt", "color": "Bianco", "usage": "Battiscopa", "weight_kg": 0.9, "coverage_sqm": 0.6,
     "featured": True, "description": "Battiscopa innovativo alto solo 7 cm con moderno taglio a 30°. La linea SMUSSO reinventa il profilo classico con un'estetica minimale e contemporanea."},
    {"name": "SMUSSO Grigio Cemento 7cm", "collection": "SMUSSO", "price": 9.40, "format": "7x60 cm",
     "finish": "Matt", "color": "Grigio", "usage": "Battiscopa", "weight_kg": 0.95, "coverage_sqm": 0.6,
     "featured": True, "description": "Il taglio a 30° in tonalità cemento per ambienti dal carattere urbano e deciso."},
    {"name": "Battiscopa Classico 8x33", "collection": "Battiscopa", "price": 4.50, "format": "8x33 cm",
     "finish": "Lucido", "color": "Bianco", "usage": "Battiscopa", "weight_kg": 0.55, "coverage_sqm": 0.33,
     "featured": False, "description": "Il battiscopa in ceramica smaltata, resistente e facile da pulire. Formato compatto per ogni tipo di pavimento."},
    {"name": "Battiscopa Digitale 60cm Rovere", "collection": "Battiscopa", "price": 11.20, "format": "10x60 cm",
     "finish": "Matt", "color": "Legno", "usage": "Battiscopa", "weight_kg": 1.2, "coverage_sqm": 0.6,
     "featured": True, "description": "Stampa digitale ad altissima definizione effetto rovere, per abbinarsi perfettamente ai pavimenti in gres effetto legno."},
    {"name": "Moon Spots Pierre Brown", "collection": "Moon Spots", "price": 46.00, "format": "9x60 cm",
     "finish": "Strutturato", "color": "Marrone", "usage": "Rivestimento", "weight_kg": 1.4, "coverage_sqm": 0.54,
     "featured": True, "description": "Rivestimento in ceramica basato su moduli 9x60 cm con taglio a ritroso. Sfumature intense che evocano il fascino lunare. Prezzo al m²."},
    {"name": "Moon Spots Black", "collection": "Moon Spots", "price": 46.00, "format": "9x60 cm",
     "finish": "Strutturato", "color": "Nero", "usage": "Rivestimento", "weight_kg": 1.4, "coverage_sqm": 0.54,
     "featured": True, "description": "L'eleganza del nero profondo con superfici materiche. Ideale per pareti d'accento dal carattere deciso. Prezzo al m²."},
    {"name": "Paper Glass Aquamarine", "collection": "Paper Glass", "price": 38.50, "format": "30x60 cm",
     "finish": "Lucido", "color": "Acquamarina", "usage": "Rivestimento", "weight_kg": 1.6, "coverage_sqm": 0.72,
     "featured": True, "description": "Gres porcellanato ispirato al fascino del vetro: chiaroscuro, riflessi e colori intensi. Prezzo al m²."},
    {"name": "Paper Glass Ocher", "collection": "Paper Glass", "price": 38.50, "format": "30x60 cm",
     "finish": "Lucido", "color": "Ocra", "usage": "Rivestimento", "weight_kg": 1.6, "coverage_sqm": 0.72,
     "featured": False, "description": "Tonalità calda e avvolgente per dare personalità e carattere ad ogni ambiente. Prezzo al m²."},
    {"name": "Stony Grey Naturale", "collection": "Stony", "price": 42.00, "format": "60x60 cm",
     "finish": "Naturale", "color": "Grigio", "usage": "Pavimento", "weight_kg": 2.1, "coverage_sqm": 0.72,
     "featured": True, "description": "Gres porcellanato effetto pietra naturale. Texture moderne e dettagli di classe per un look urbano inconfondibile. Prezzo al m²."},
    {"name": "Stony Beige Antislip", "collection": "Stony", "price": 44.00, "format": "60x60 cm",
     "finish": "Antiscivolo R11", "color": "Beige", "usage": "Pavimento", "weight_kg": 2.2, "coverage_sqm": 0.72,
     "featured": False, "description": "Superficie antiscivolo R11 per esterni e ambienti umidi. Resistenza e sicurezza senza rinunciare all'estetica. Prezzo al m²."},
]

SEED_IMAGES = {
    "SMUSSO": "https://images.unsplash.com/photo-1489272889853-8093472c6f42?crop=entropy&cs=srgb&fm=jpg&q=85&w=1000",
    "Battiscopa": "https://images.unsplash.com/photo-1710762797203-707c26233cee?crop=entropy&cs=srgb&fm=jpg&q=85&w=1000",
    "Moon Spots": "https://images.unsplash.com/photo-1512119706465-5f60cf4d3e2d?crop=entropy&cs=srgb&fm=jpg&q=85&w=1000",
    "Paper Glass": "https://images.unsplash.com/photo-1673731535556-665e8b8041fe?crop=entropy&cs=srgb&fm=jpg&q=85&w=1000",
    "Stony": "https://images.unsplash.com/photo-1763485955425-a61e722832ca?crop=entropy&cs=srgb&fm=jpg&q=85&w=1000",
}


async def seed_admin():
    """Crea l'amministratore se manca. NON riscrive più la password a ogni avvio (altrimenti il
    recupero password verrebbe annullato al deploy successivo). ADMIN_PASSWORD serve solo la
    prima volta: dopo si può togliere da Render."""
    admin_email = os.environ["ADMIN_EMAIL"].lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    existing = await db.users.find_one({"email": admin_email})
    if existing is None:
        if not admin_password:
            logger.warning("Nessun account admin e ADMIN_PASSWORD assente: admin non creato.")
            return
        await db.users.insert_one({"id": str(uuid.uuid4()), "email": admin_email, "name": "Ceramica Incontro",
                                   "password_hash": hash_password(admin_password), "role": "admin", "level": "super",
                                   "picture": "", "auth_provider": "password", "created_at": now_utc().isoformat()})
    else:
        updates = {"role": "admin", "level": "super"}
        if not existing.get("password_hash") and admin_password:
            updates["password_hash"] = hash_password(admin_password)
        await db.users.update_one({"email": admin_email}, {"$set": updates})


async def seed_products():
    if await db.products.count_documents({}) > 0:
        return
    for p in SEED_PRODUCTS:
        doc = dict(p)
        doc["id"] = str(uuid.uuid4())
        doc["stock"] = 200
        doc["image"] = SEED_IMAGES.get(p["collection"], "")
        doc["gallery"] = []
        doc["created_at"] = now_utc().isoformat()
        await db.products.insert_one(doc)


PRODUCT_ATTRS_FILE = ROOT_DIR / "product_attributes.json"
_CODE_AT_END = re.compile(r"(\d{2}[A-Z]{1,2}\d{3,})\s*$")


async def autofill_product_attributes() -> int:
    """Tipo e colore dalla tabella approvata (product_attributes.json). Riempie solo i campi vuoti e
    lavora una sola volta per prodotto (segno attrs_autofill): non tocca mai i valori scelti nel pannello."""
    import json
    try:
        rows = json.loads(PRODUCT_ATTRS_FILE.read_text(encoding="utf-8")).get("products", [])
    except FileNotFoundError:
        return 0
    by_id = {r["id"]: r for r in rows if r.get("id")}
    by_code = {r["code"].upper(): r for r in rows if r.get("code")}
    done = 0
    async for p in db.products.find({"attrs_autofill": {"$exists": False}},
                                    {"_id": 0, "id": 1, "name": 1, "tipo": 1, "color": 1}):
        m = _CODE_AT_END.search(p.get("name") or "")
        r = by_id.get(p.get("id")) or (by_code.get(m.group(1).upper()) if m else None)
        if not r:
            continue
        upd = {"attrs_autofill": now_utc().isoformat()}
        if not (p.get("tipo") or "").strip() and r.get("tipo"):
            upd["tipo"] = r["tipo"]
        if not (p.get("color") or "").strip() and r.get("color"):
            upd["color"] = r["color"]
        await db.products.update_one({"id": p["id"], "attrs_autofill": {"$exists": False}}, {"$set": upd})
        done += 1
    if done:
        logger.info(f"Tipo/colore compilati automaticamente su {done} prodotti.")
    return done


@app.on_event("startup")
async def startup():
    await sec.ensure_indexes(db)
    asyncio.create_task(sec.digest_loop(db, _security_notify))
    await db.users.create_index("email", unique=True)
    await db.products.create_index("collection")
    await db.orders.create_index("user_id")
    await db.assistant_rl.create_index("at", expireAfterSeconds=7200)
    await db.user_sessions.create_index("session_token")
    await db.sample_requests.create_index("user_id")
    await db.quote_requests.create_index("status")
    await db.shipping_rates.create_index(
        [("shipping_option_id", 1), ("region", 1), ("collection", 1), ("weight_bracket_id", 1)],
        unique=True)
    await db.shipping_weight_brackets.create_index("min_kg")
    if _RETIRED_SHIPPING_OPTION_IDS:
        removed = await db.shipping_rates.delete_many(
            {"shipping_option_id": {"$in": _RETIRED_SHIPPING_OPTION_IDS}})
        if removed.deleted_count:
            logger.info(f"Rimosse {removed.deleted_count} tariffe orfane per metodi di spedizione ritirati.")
    await db.withdrawal_rl.create_index("at", expireAfterSeconds=3600)
    await db.withdrawals.create_index("order_id")
    # Chat di Glaze e foto: cancellate in automatico alla data expires_at (6 mesi dall'ultimo messaggio).
    await db.assistant_chats.create_index("expires_at", expireAfterSeconds=0)
    await db.assistant_chats.create_index("updated_at")
    await db.assistant_photos.create_index("expires_at", expireAfterSeconds=0)
    await db.assistant_photos.create_index("chat_id")
    await db.order_invoices.create_index("order_id", unique=True)
    await seed_admin()
    await seed_products()
    try:
        await autofill_product_attributes()
    except Exception as e:
        logger.error(f"Compilazione automatica tipo/colore non riuscita: {e}")
    asyncio.create_task(_payment_watch_loop())
    logger.info("Ceramica Incontro shop ready.")


import assistant as _assistant
_assistant.register(api_router, {
    "db": db, "logger": logger, "Depends": Depends, "require_admin": require_admin,
    "price_cart": _price_cart, "quote_shipping": _quote_shipping, "get_vat_rates": get_vat_rates,
    "compute_vat": compute_vat, "CartItem": CartItem, "order_status_labels": ORDER_STATUS_LABEL_IT,
    "safe_send": _safe_send, "brand_wrap": _brand_wrap, "consent_record": _consent_record,
    "require": _require, "jwt_secret": JWT_SECRET, "store_url": STORE_URL, "site_root": SITE_ROOT,
})

app.include_router(api_router)

async def _on_server_error(path: str, kind: str):
    await sec.security_event(db, "server_error", {"percorso": path, "errore": kind})
    n = await db.security_events.count_documents(
        {"kind": "server_error", "at": {"$gte": now_utc() - timedelta(minutes=1)}})
    if n >= 5:
        await sec.security_event(db, "server_error_burst", {"errori_ultimo_minuto": n, "ultimo_percorso": path},
                                 notify=_security_notify, title="Molti errori 500 in un minuto",
                                 throttle_min=30, throttle_key="burst")


app.add_middleware(sec.SecurityMiddleware, on_error=_on_server_error)

# CORS: solo il nostro sito. Se CORS_ORIGINS manca o contiene "*" si usa l'elenco sicuro
# (con "*" e cookie, qualunque sito potrebbe chiamare l'API a nome dell'utente).
_cors_default = [SITE_ROOT]
if "://www." not in SITE_ROOT:
    _cors_default.append(SITE_ROOT.replace("://", "://www.", 1))
_cors_env = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if not _cors_env or "*" in _cors_env:
    if "*" in _cors_env:
        logger.warning("CORS_ORIGINS contiene '*': ignorato, uso %s", _cors_default)
    _cors_env = _cors_default
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_cors_env,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept"],
)


@app.on_event("shutdown")
async def shutdown():
    client.close()
