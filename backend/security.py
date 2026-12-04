"""Sicurezza dell'API Ceramica Incontro (v1.3.0).

Contiene: IP del visitatore, limiti di richieste su MongoDB, protezione del login,
codici a due fattori (TOTP, RFC 6238), eventi di sicurezza con avviso email,
riepilogo giornaliero e un middleware che aggiunge intestazioni, limita la dimensione
delle richieste e registra gli errori 500. Nessuna dipendenza esterna.
"""
import asyncio
import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Optional

from fastapi import HTTPException, Request

logger = logging.getLogger("ceramica.security")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def client_ip(request: Request) -> str:
    """IP del visitatore. Dietro Render uvicorn lo ricava già dal proxy (nei log compare l'IP vero):
    NON si legge X-Forwarded-For a mano, perché la prima voce la può scrivere chi attacca."""
    return request.client.host if request.client else ""


# ---------------------------------------------------------------------------
# Eventi di sicurezza + avviso email
# ---------------------------------------------------------------------------
Notifier = Callable[[str, list], Awaitable[None]]


async def security_event(db, kind: str, detail: Optional[dict] = None, notify: Optional[Notifier] = None,
                         title: str = "", throttle_min: int = 10, throttle_key: str = ""):
    """Registra l'evento e, se richiesto, manda un'email a te (al massimo una ogni `throttle_min` minuti
    per la stessa chiave, così un attacco non ti riempie la posta)."""
    detail = detail or {}
    try:
        await db.security_events.insert_one({"kind": kind, "detail": detail, "at": now_utc()})
    except Exception as e:  # il log non deve mai bloccare la richiesta
        logger.error(f"security_event non registrato: {e}")
    if not notify:
        return
    key = f"{kind}:{throttle_key}"
    try:
        since = now_utc() - timedelta(minutes=throttle_min)
        res = await db.security_notify.find_one_and_update(
            {"key": key, "at": {"$lt": since}}, {"$set": {"at": now_utc()}})
        if res is None:
            try:
                await db.security_notify.insert_one({"key": key, "at": now_utc()})
            except Exception:
                return  # già avvisato da poco (chiave duplicata o aggiornata da un'altra richiesta)
        rows = [(k, str(v)) for k, v in detail.items()]
        rows.append(("Ora (UTC)", now_utc().strftime("%Y-%m-%d %H:%M:%S")))
        await notify(title or kind, rows)
    except Exception as e:
        logger.error(f"avviso di sicurezza non inviato: {e}")


# ---------------------------------------------------------------------------
# Limiti di richieste
# ---------------------------------------------------------------------------
async def rate_limit(db, request: Request, kind: str, max_hits: int, window_min: int,
                     key: Optional[str] = None, notify: Optional[Notifier] = None):
    ident = key or client_ip(request)
    since = now_utc() - timedelta(minutes=window_min)
    n = await db.rate_limits.count_documents({"kind": kind, "key": ident, "at": {"$gte": since}})
    if n >= max_hits:
        await security_event(db, "rate_limited", {"ip": client_ip(request), "rotta": kind,
                                                  "percorso": request.url.path})
        recent = await db.security_events.count_documents(
            {"kind": "rate_limited", "detail.ip": client_ip(request),
             "at": {"$gte": now_utc() - timedelta(minutes=10)}})
        if recent >= 30:
            await security_event(db, "flood", {"ip": client_ip(request), "richieste_bloccate_10min": recent},
                                 notify=notify, title="Raffica di richieste bloccate",
                                 throttle_min=60, throttle_key=client_ip(request))
        raise HTTPException(429, "Troppe richieste. Riprova più tardi.")
    await db.rate_limits.insert_one({"kind": kind, "key": ident, "at": now_utc()})


# ---------------------------------------------------------------------------
# Protezione del login
# ---------------------------------------------------------------------------
LOGIN_EMAIL_MAX_15M = 10   # errori per email, da qualsiasi IP, in 15 minuti
LOGIN_EMAIL_MAX_24H = 30   # errori per email in 24 ore
LOGIN_IP_MAX_15M = 20      # errori per IP, su qualsiasi email, in 15 minuti
LOGIN_DISTRIBUTED_10M = 30  # errori totali in 10 minuti = attacco distribuito


async def login_guard(db, request: Request, email: str, known_ips: list, notify: Optional[Notifier] = None):
    """Blocca il login se ci sono troppi errori. Un IP già usato con successo dal titolare
    dell'account non viene bloccato dal contatore "per email" (così un attacco non ti chiude fuori)."""
    ip = client_ip(request)
    t = now_utc()
    by_ip = await db.login_fail.count_documents({"ip": ip, "at": {"$gte": t - timedelta(minutes=15)}})
    if by_ip >= LOGIN_IP_MAX_15M:
        raise HTTPException(429, "Troppi tentativi. Riprova tra 15 minuti.")
    if ip in (known_ips or []):
        return
    by_email_15 = await db.login_fail.count_documents({"email": email, "at": {"$gte": t - timedelta(minutes=15)}})
    by_email_24 = await db.login_fail.count_documents({"email": email, "at": {"$gte": t - timedelta(hours=24)}})
    if by_email_15 >= LOGIN_EMAIL_MAX_15M or by_email_24 >= LOGIN_EMAIL_MAX_24H:
        await security_event(db, "account_locked", {"email": email, "ip": ip}, notify=notify,
                             title="Account bloccato per troppi tentativi di accesso",
                             throttle_min=60, throttle_key=email)
        raise HTTPException(429, "Troppi tentativi. Riprova più tardi.")


async def login_failed(db, request: Request, email: str, reason: str, notify: Optional[Notifier] = None):
    ip = client_ip(request)
    await db.login_fail.insert_one({"ip": ip, "email": email, "reason": reason, "at": now_utc()})
    total = await db.login_fail.count_documents({"at": {"$gte": now_utc() - timedelta(minutes=10)}})
    if total >= LOGIN_DISTRIBUTED_10M:
        await security_event(db, "distributed_attack", {"tentativi_falliti_10min": total, "ultimo_ip": ip},
                             notify=notify, title="Possibile attacco al login (molti tentativi falliti)",
                             throttle_min=30, throttle_key="all")


# ---------------------------------------------------------------------------
# TOTP (codici a 6 cifre di Google Authenticator, Microsoft Authenticator, 1Password, ...)
# ---------------------------------------------------------------------------
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret_b32: str, counter: int, digits: int = 6) -> str:
    pad = "=" * (-len(secret_b32) % 8)
    key = base64.b32decode(secret_b32.upper() + pad)
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp_verify(secret_b32: str, code: str, at: Optional[float] = None, window: int = 1) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return False
    counter = int((at if at is not None else time.time()) // 30)
    return any(hmac.compare_digest(_hotp(secret_b32, counter + d), code) for d in range(-window, window + 1))


def totp_uri(secret_b32: str, account: str, issuer: str = "Ceramica Incontro") -> str:
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret_b32}&issuer={quote(issuer)}&digits=6&period=30"


# ---------------------------------------------------------------------------
# Token monouso (recupero password)
# ---------------------------------------------------------------------------
def new_reset_token() -> tuple:
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_reset_token(raw: str) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Middleware: intestazioni di sicurezza, tetto alla dimensione delle richieste, errori 500
# ---------------------------------------------------------------------------
class _TooLarge(Exception):
    pass


class SecurityMiddleware:
    """Middleware ASGI puro (non rompe le risposte in streaming)."""

    DEFAULT_LIMIT = 1_000_000          # 1 MB
    BIG_LIMITS = (("/api/assistant/", 6_000_000), ("/api/admin/", 8_000_000))

    def __init__(self, app, on_error: Optional[Callable[[str, str], Awaitable[None]]] = None):
        self.app = app
        self.on_error = on_error

    def _limit(self, path: str) -> int:
        for prefix, lim in self.BIG_LIMITS:
            if path.startswith(prefix):
                return lim
        return self.DEFAULT_LIMIT

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        limit = self._limit(path)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        started = {"v": False}

        async def send_413():
            body = b'{"detail":"Richiesta troppo grande"}'
            await send({"type": "http.response.start", "status": 413,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        try:
            if int(headers.get("content-length", "0") or 0) > limit:
                return await send_413()
        except ValueError:
            return await send_413()

        seen = {"n": 0}

        async def limited_receive():
            msg = await receive()
            if msg["type"] == "http.request":
                seen["n"] += len(msg.get("body", b""))
                if seen["n"] > limit:
                    raise _TooLarge()
            return msg

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                started["v"] = True
                hdrs = list(message.get("headers", []))
                existing = {k.lower() for k, _ in hdrs}
                extra = {
                    b"x-content-type-options": b"nosniff",
                    b"x-frame-options": b"DENY",
                    b"referrer-policy": b"no-referrer",
                    b"strict-transport-security": b"max-age=31536000; includeSubDomains",
                    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
                    b"cross-origin-resource-policy": b"same-site",
                }
                if path.startswith("/api/auth") or path.startswith("/api/admin"):
                    extra[b"cache-control"] = b"no-store"
                for k, v in extra.items():
                    if k not in existing:
                        hdrs.append((k, v))
                message = {**message, "headers": hdrs}
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except _TooLarge:
            if not started["v"]:
                await send_413()
        except Exception as e:
            if self.on_error:
                try:
                    await self.on_error(path, type(e).__name__)
                except Exception:
                    pass
            raise


# ---------------------------------------------------------------------------
# Riepilogo giornaliero
# ---------------------------------------------------------------------------
async def build_digest(db, hours: int = 24) -> Optional[list]:
    since = now_utc() - timedelta(hours=hours)
    kinds = {}
    async for d in db.security_events.aggregate([
        {"$match": {"at": {"$gte": since}}}, {"$group": {"_id": "$kind", "n": {"$sum": 1}}}]):
        kinds[d["_id"]] = d["n"]
    if not kinds:
        return None
    rows = [(k, str(n)) for k, n in sorted(kinds.items(), key=lambda x: -x[1])]
    top = []
    async for d in db.login_fail.aggregate([
        {"$match": {"at": {"$gte": since}}}, {"$group": {"_id": "$ip", "n": {"$sum": 1}}},
        {"$sort": {"n": -1}}, {"$limit": 5}]):
        top.append(f'{d["_id"]} ({d["n"]})')
    if top:
        rows.append(("IP con più login falliti", ", ".join(top)))
    return rows


async def digest_loop(db, notify: Notifier, hour_utc: int = 6):
    """Una email al giorno (verso le 7:00 italiane) se nelle ultime 24 ore è successo qualcosa."""
    while True:
        try:
            t = now_utc()
            state = await db.security_state.find_one({"id": "digest"}) or {}
            last = state.get("last_date")
            today = t.strftime("%Y-%m-%d")
            if t.hour >= hour_utc and last != today:
                await db.security_state.update_one({"id": "digest"}, {"$set": {"last_date": today}}, upsert=True)
                rows = await build_digest(db)
                if rows:
                    await notify("Riepilogo sicurezza delle ultime 24 ore", rows)
        except Exception as e:
            logger.error(f"digest non inviato: {e}")
        await asyncio.sleep(1800)


async def ensure_indexes(db):
    await db.rate_limits.create_index("at", expireAfterSeconds=86400)
    await db.rate_limits.create_index([("kind", 1), ("key", 1), ("at", 1)])
    await db.login_fail.create_index("at", expireAfterSeconds=172800)
    await db.login_fail.create_index([("email", 1), ("at", 1)])
    await db.login_fail.create_index([("ip", 1), ("at", 1)])
    await db.security_events.create_index("at", expireAfterSeconds=60 * 60 * 24 * 90)
    await db.security_notify.create_index("key", unique=True)
    await db.security_notify.create_index("at", expireAfterSeconds=86400 * 7)
    await db.password_resets.create_index("expires_at", expireAfterSeconds=0)
    await db.password_resets.create_index("token_hash")
    await db.contact_rl.create_index("at", expireAfterSeconds=3600)
