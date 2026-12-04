import os, sys, time, asyncio
os.environ.update(JWT_SECRET="x"*40, ADMIN_EMAIL="admin@t.it", ADMIN_PASSWORD="Admin-pass-123", MONGO_URL="mongodb://localhost", DB_NAME="t")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from mongomock_motor import AsyncMongoMockClient
import server, security as sec
from httpx import AsyncClient, ASGITransport

sent = []

@pytest.fixture
async def c(monkeypatch):
    server.db = AsyncMongoMockClient()["t"]
    sent.clear()
    async def fake_send(to, subject, html, attachments=None):
        sent.append((to, subject, html))
    monkeypatch.setattr(server, "_safe_send", fake_send)
    await server.seed_admin()
    async with AsyncClient(transport=ASGITransport(app=server.app, client=("1.2.3.4", 5)), base_url="http://t") as cl:
        yield cl

def test_totp_rfc6238():
    # vettore RFC 6238 (SHA1, secret "12345678901234567890", t=59 -> 94287082 -> 6 cifre 287082)
    import base64
    sec_b32 = base64.b32encode(b"12345678901234567890").decode()
    assert sec._hotp(sec_b32, 59 // 30) == "287082"
    assert sec.totp_verify(sec_b32, "287082", at=59)
    assert not sec.totp_verify(sec_b32, "000000", at=59)

async def test_login_ok_and_headers(c):
    r = await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})
    assert r.status_code == 200 and r.json()["token"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"

async def test_bruteforce_lock(c):
    for _ in range(10):
        r = await c.post("/api/auth/login", json={"email": "nobody@t.it", "password": "wrong-password"})
        assert r.status_code == 401
    r = await c.post("/api/auth/login", json={"email": "nobody@t.it", "password": "wrong-password"})
    assert r.status_code == 429

async def test_known_ip_not_locked_by_email_attack(c):
    r = await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})
    assert r.status_code == 200
    # attaccante da un altro IP riempie i contatori per email
    for _ in range(12):
        await server.db.login_fail.insert_one({"ip": "9.9.9.9", "email": "admin@t.it", "at": sec.now_utc()})
    r = await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})
    assert r.status_code == 200  # il titolare, da IP noto, entra comunque

async def test_forgot_reset_flow(c):
    r1 = await c.post("/api/auth/forgot", json={"email": "admin@t.it"})
    r2 = await c.post("/api/auth/forgot", json={"email": "non@esiste.it"})
    assert r1.json() == r2.json()
    mails = [m for m in sent if "Recupero" in m[1]]
    assert len(mails) == 1
    import re
    tok = re.search(r"token=([\w\-]+)", mails[0][2]).group(1)
    old = (await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})).json()["token"]
    time.sleep(1.1)
    r = await c.post("/api/auth/reset", json={"token": tok, "password": "Nuova-password-456"})
    assert r.status_code == 200
    assert (await c.post("/api/auth/reset", json={"token": tok, "password": "Altra-password-789"})).status_code == 400  # monouso
    assert (await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})).status_code == 401
    assert (await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Nuova-password-456"})).status_code == 200
    me = await c.get("/api/auth/me", headers={"Authorization": f"Bearer {old}"})
    assert me.status_code == 401  # il vecchio token non vale più
    # il nuovo seed_admin non annulla il reset
    await server.seed_admin()
    assert (await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Nuova-password-456"})).status_code == 200

async def test_reset_short_password_rejected(c):
    r = await c.post("/api/auth/reset", json={"token": "a"*30, "password": "corta"})
    assert r.status_code == 422

async def test_2fa_flow(c):
    tok = (await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    s = (await c.post("/api/auth/2fa/setup", headers=h)).json()
    assert (await c.post("/api/auth/2fa/enable", headers=h, json={"code": "000000"})).status_code == 400
    code = sec._hotp(s["secret"], int(time.time() // 30))
    assert (await c.post("/api/auth/2fa/enable", headers=h, json={"code": code})).status_code == 200
    r = await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123"})
    assert r.status_code == 401 and r.json()["detail"] == "OTP_REQUIRED"
    code = sec._hotp(s["secret"], int(time.time() // 30))
    r = await c.post("/api/auth/login", json={"email": "admin@t.it", "password": "Admin-pass-123", "otp": code})
    assert r.status_code == 200

async def test_rate_limit_contact_and_register(c):
    for i in range(5):
        r = await c.post("/api/auth/register", json={"email": f"u{i}@t.it", "password": "Password-lunga-1", "name": "U", "accept_privacy": True})
        assert r.status_code == 200, r.text
    r = await c.post("/api/auth/register", json={"email": "u9@t.it", "password": "Password-lunga-1", "name": "U", "accept_privacy": True})
    assert r.status_code == 429

async def test_register_short_password(c):
    r = await c.post("/api/auth/register", json={"email": "x@t.it", "password": "123456", "name": "U", "accept_privacy": True})
    assert r.status_code == 422

async def test_body_too_large(c):
    r = await c.post("/api/auth/login", content=b"x" * 1_200_000, headers={"content-type": "application/json"})
    assert r.status_code == 413

async def test_docs_hidden_and_cors(c):
    assert (await c.get("/docs")).status_code == 404
    assert (await c.get("/openapi.json")).status_code == 404
    r = await c.options("/api/auth/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers
    r = await c.options("/api/auth/login", headers={"Origin": "https://ceramicaincontro.it", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "https://ceramicaincontro.it"

async def test_search_regex_safe(c):
    r = await c.get("/api/products", params={"search": "(((a+)+)+)+$[" })
    assert r.status_code in (200,)


async def _login(c, email, pw):
    r = await c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

async def test_staff_levels(c):
    import re
    sup = await _login(c, "admin@t.it", "Admin-pass-123")
    assert (await c.get("/api/auth/me", headers=sup)).json()["level"] == "super"
    for em, lv in (("gestore@t.it", "manager"), ("amm@t.it", "admin")):
        r = await c.post("/api/admin/users", headers=sup, json={"email": em, "name": "Tizio", "level": lv})
        assert r.status_code == 200, r.text
    invites = [m for m in sent if "accesso al pannello" in m[1]]
    assert len(invites) == 2
    tok = re.search(r"token=([\w\-]+)", invites[0][2]).group(1)
    assert (await c.post("/api/auth/reset", json={"token": tok, "password": "Password-gestore-1"})).status_code == 200
    mgr = await _login(c, "gestore@t.it", "Password-gestore-1")
    assert (await c.get("/api/admin/orders", headers=mgr)).status_code == 200      # gestore: ordini sì
    assert (await c.get("/api/admin/shipping/rates", headers=mgr)).status_code == 403  # spedizioni no
    assert (await c.get("/api/admin/users", headers=mgr)).status_code == 403          # utenti no
    # livello di chi non ha ancora la password: non può entrare
    assert (await c.post("/api/auth/login", json={"email": "amm@t.it", "password": "qualsiasi-cosa"})).status_code == 401
    # super: lista, cambio livello, rimozione
    rows = (await c.get("/api/admin/users", headers=sup)).json()
    assert [r["level"] for r in rows][0] == "super" and len(rows) == 3
    uid = next(r["id"] for r in rows if r["email"] == "gestore@t.it")
    assert (await c.patch(f"/api/admin/users/{uid}", headers=sup, json={"level": "admin"})).status_code == 200
    assert (await c.get("/api/admin/shipping/rates", headers=mgr)).status_code == 200
    assert (await c.delete(f"/api/admin/users/{uid}", headers=sup)).status_code == 200
    assert (await c.get("/api/admin/orders", headers=mgr)).status_code == 401
    sid = next(r["id"] for r in rows if r["level"] == "super")
    assert (await c.delete(f"/api/admin/users/{sid}", headers=sup)).status_code == 400  # non te stesso
    # un secondo super (es. indirizzo finto rimasto dal seed) si può rimuovere
    await server.db.users.insert_one({"id": "fake1", "email": "finto@t.it", "name": "F", "role": "admin", "level": "super",
                                      "password_hash": "x", "created_at": "2026-01-01"})
    assert (await c.delete("/api/admin/users/fake1", headers=sup)).status_code == 200

async def test_old_admin_becomes_plain_admin(c, monkeypatch):
    # vecchio admin con email finta (senza livello) + nuovo ADMIN_EMAIL reale
    await server.db.users.update_one({"email": "admin@t.it"}, {"$unset": {"level": ""}})
    monkeypatch.setenv("ADMIN_EMAIL", "vero@t.it")
    await server.seed_admin()
    old = await _login(c, "admin@t.it", "Admin-pass-123")
    assert (await c.get("/api/auth/me", headers=old)).json()["level"] == "admin"
    assert (await c.get("/api/admin/users", headers=old)).status_code == 403
    new = await _login(c, "vero@t.it", "Admin-pass-123")
    assert (await c.get("/api/admin/users", headers=new)).status_code == 200
