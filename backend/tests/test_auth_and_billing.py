"""
Tests de autenticación, control de acceso, admin y webhook de Paddle.
"""

import hashlib
import hmac
import json
import os
import time

import pytest

from app import create_app
from app.models.project import ProjectManager
from app.services import auth_service
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager

ADMIN_EMAIL = "voltmediaverse@gmail.com"
ADMIN_PASSWORD = "admin-test-password-123"
WEBHOOK_SECRET = "pdl_ntfset_test_secret"
STARTER_PRICE = "pri_01mayjczac7d0bneqbxbvv04h4"
PRO_PRICE = "pri_01mayjdp917tz8f5s8zgmdgy5c"


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("AUTH_DISABLED", "COOKIE_SECURE", "FLASK_ENV", "PADDLE_WEBHOOK_TEST_MODE", "PADDLE_API_KEY",
                 "PADDLE_STARTER_PRICE_ID", "PADDLE_PRO_PRICE_ID", "PADDLE_WEBHOOK_TOLERANCE_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AUTH_DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("ADMIN_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("PADDLE_WEBHOOK_SECRET", WEBHOOK_SECRET)
    for sub in ("projects", "simulations", "reports"):
        (tmp_path / sub).mkdir()
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(SimulationManager, "SIMULATION_DATA_DIR", str(tmp_path / "simulations"))
    monkeypatch.setattr(ReportManager, "REPORTS_DIR", str(tmp_path / "reports"))
    auth_service.reset_schema_cache()
    auth_service.login_limiter.reset()
    application = create_app()
    application.config.update(TESTING=True)
    yield application
    auth_service.reset_schema_cache()
    auth_service.login_limiter.reset()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email=ADMIN_EMAIL, password=ADMIN_PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def sign(body: bytes, ts=None, secret=WEBHOOK_SECRET):
    ts = str(int(time.time()) if ts is None else ts)
    h1 = hmac.new(secret.encode(), f"{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return f"ts={ts};h1={h1}"


def send_webhook(client, payload, signature=None, ts=None):
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if signature is not False:
        headers["Paddle-Signature"] = signature or sign(body, ts=ts)
    return client.post("/api/billing/paddle-webhook", data=body, headers=headers)


def subscription_event(event_type, email="cliente@example.com", status="active", price=STARTER_PRICE,
                       sub_id="sub_01test", ctm_id="ctm_01test", event_id=None, include_email=True):
    data = {
        "id": sub_id,
        "status": status,
        "customer_id": ctm_id,
        "items": [{"price": {"id": price}, "quantity": 1}],
    }
    if include_email:
        data["customer"] = {"id": ctm_id, "email": email}
    return {
        "event_id": event_id or f"evt_{event_type}_{time.time_ns()}",
        "event_type": event_type,
        "occurred_at": "2026-12-28T12:00:00Z",
        "data": data,
    }


PROTECTED = ["/api/graph/project/list", "/api/simulation/list", "/api/report/list"]


# --------------------------------------------------------------- access control

@pytest.mark.parametrize("path", PROTECTED + ["/api/auth/admin/users", "/api/graph/project/abc"])
def test_protected_routes_return_401_without_login(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.json["success"] is False


def test_public_routes_do_not_require_login(client):
    assert client.get("/health").status_code == 200
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json["authenticated"] is False
    assert client.post("/api/auth/logout").status_code == 200


def test_invalid_session_cookie_is_rejected(client):
    client.set_cookie(auth_service.SESSION_COOKIE_NAME, "tampered.cookie.value")
    assert client.get("/api/graph/project/list").status_code == 401


def test_auth_disabled_flag_opens_api(app, monkeypatch):
    monkeypatch.setenv("AUTH_DISABLED", "true")
    assert app.test_client().get("/api/graph/project/list").status_code == 200


# ---------------------------------------------------------------- admin

def test_admin_bootstrap_and_login(client):
    user = auth_service.get_user_by_email(ADMIN_EMAIL)
    assert user["role"] == "admin"
    assert user["plan"] == "admin"
    assert user["subscription_status"] == "active"
    assert user["password_hash"].startswith("pbkdf2:sha256")

    response = login(client)
    assert response.status_code == 200
    cookie = response.headers.get("Set-Cookie", "")
    assert auth_service.SESSION_COOKIE_NAME in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" not in cookie  # dev

    me = client.get("/api/auth/me").json
    assert me["authenticated"] is True
    assert me["user"]["email"] == ADMIN_EMAIL
    assert me["user"]["role"] == "admin"
    assert me["user"]["plan"] == "admin"
    assert me["user"]["subscription_status"] == "active"
    assert me["user"]["simulations_limit"] is None

    for path in PROTECTED:
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.json["success"] is True


def test_admin_bootstrap_repairs_existing_admin(app, monkeypatch):
    user = auth_service.get_user_by_email(ADMIN_EMAIL)
    auth_service.update_user(user["id"], role="user", subscription_status="canceled", plan="none")
    monkeypatch.setenv("ADMIN_PASSWORD", "otra-clave-segura-456")
    auth_service.ensure_admin_from_env()
    repaired = auth_service.get_user_by_email(ADMIN_EMAIL)
    assert (repaired["role"], repaired["plan"], repaired["subscription_status"]) == ("admin", "admin", "active")
    client = app.test_client()
    assert login(client).status_code == 401
    assert login(client, password="otra-clave-segura-456").status_code == 200


def test_secure_cookie_in_production(client, monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "production")
    response = login(client)
    assert response.status_code == 200
    assert "Secure" in response.headers.get("Set-Cookie", "")


def test_wrong_password_and_logout(client):
    assert login(client, password="incorrecta").status_code == 401
    assert login(client).status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/graph/project/list").status_code == 401


def test_login_rate_limit(client):
    for _ in range(auth_service.login_limiter.max_failures):
        assert login(client, password="incorrecta").status_code == 401
    assert login(client).status_code == 429


def test_admin_creates_and_disables_user(client):
    assert login(client).status_code == 200
    created = client.post(
        "/api/auth/admin/users",
        json={"email": "Socio@Example.com", "password": "socio-clave-123", "plan": "pro"},
    )
    assert created.status_code == 201
    assert created.json["user"]["email"] == "socio@example.com"
    assert created.json["user"]["subscription_status"] == "active"

    listed = client.get("/api/auth/admin/users")
    assert listed.status_code == 200
    emails = {u["email"] for u in listed.json["data"]}
    assert {ADMIN_EMAIL, "socio@example.com"} <= emails
    assert all("password_hash" not in u for u in listed.json["data"])

    socio = auth_service.get_user_by_email("socio@example.com")
    partner = client.application.test_client()
    assert login(partner, "socio@example.com", "socio-clave-123").status_code == 200
    assert partner.get("/api/simulation/list").status_code == 200
    # El socio no es admin
    assert partner.get("/api/auth/admin/users").status_code == 403

    disabled = client.post("/api/auth/admin/users", json={"email": "socio@example.com", "enabled": False})
    assert disabled.status_code == 200
    assert disabled.json["user"]["subscription_status"] == "canceled"
    assert partner.get("/api/simulation/list").status_code == 403
    assert login(client.application.test_client(), "socio@example.com", "socio-clave-123").status_code == 403
    assert socio["id"] == auth_service.get_user_by_email("socio@example.com")["id"]


def test_admin_cannot_lock_himself_out(client):
    assert login(client).status_code == 200
    r = client.post("/api/auth/admin/users", json={"email": ADMIN_EMAIL, "enabled": False})
    assert r.status_code == 400


# ---------------------------------------------------------------- paddle

def test_webhook_returns_503_without_secret(client, monkeypatch):
    monkeypatch.delenv("PADDLE_WEBHOOK_SECRET")
    assert send_webhook(client, subscription_event("subscription.activated")).status_code == 503


def test_webhook_rejects_invalid_or_missing_signature(client):
    payload = subscription_event("subscription.activated")
    assert send_webhook(client, payload, signature=False).status_code == 401
    bad = f"ts={int(time.time())};h1={'0' * 64}"
    assert send_webhook(client, payload, signature=bad).status_code == 401
    body = json.dumps(payload).encode()
    assert send_webhook(client, payload, signature=sign(body, secret="otro-secreto")).status_code == 401
    assert auth_service.get_user_by_email("cliente@example.com") is None


def test_webhook_rejects_stale_timestamp(client, monkeypatch):
    payload = subscription_event("subscription.activated")
    assert send_webhook(client, payload, ts=int(time.time()) - 3600).status_code == 401
    monkeypatch.setenv("PADDLE_WEBHOOK_TEST_MODE", "true")
    assert send_webhook(client, payload, ts=int(time.time()) - 3600).status_code == 200


def test_full_subscription_lifecycle(client):
    # 1) Paddle avisa que la suscripción se activó
    r = send_webhook(client, subscription_event("subscription.activated", email="Cliente@Example.com"))
    assert r.status_code == 200
    assert r.json["action"] == "created"
    user = auth_service.get_user_by_email("cliente@example.com")
    assert user["plan"] == "starter"
    assert user["subscription_status"] == "active"
    assert user["password_hash"] is None
    assert user["paddle_subscription_id"] == "sub_01test"

    # Sin contraseña no puede hacer login (debe activar)
    no_pass = login(client, "cliente@example.com", "loquesea123")
    assert no_pass.status_code == 401
    assert no_pass.json["code"] == "activation_required"

    # 2) El cliente activa su cuenta eligiendo contraseña
    weak = client.post("/api/auth/activate", json={"email": "cliente@example.com", "password": "corta"})
    assert weak.status_code == 400
    act = client.post("/api/auth/activate", json={"email": "cliente@example.com", "password": "mi-clave-segura"})
    assert act.status_code == 200
    assert act.json["user"]["plan"] == "starter"

    # 3) Accede a la API
    for path in PROTECTED:
        assert client.get(path).status_code == 200, path

    # Activar de nuevo -> 409 (debe usar login)
    again = client.post("/api/auth/activate", json={"email": "cliente@example.com", "password": "otra-clave-123"})
    assert again.status_code == 409

    # Upgrade a Pro via subscription.updated (sin email: se resuelve por subscription_id)
    up = send_webhook(client, subscription_event("subscription.updated", price=PRO_PRICE, include_email=False))
    assert up.status_code == 200
    assert auth_service.get_user_by_email("cliente@example.com")["plan"] == "pro"

    # 4) Paddle avisa la cancelación -> acceso bloqueado
    cancel = send_webhook(client, subscription_event("subscription.canceled", status="canceled", include_email=False))
    assert cancel.status_code == 200
    assert auth_service.get_user_by_email("cliente@example.com")["subscription_status"] == "canceled"
    assert client.get("/api/graph/project/list").status_code == 403
    assert login(client.application.test_client(), "cliente@example.com", "mi-clave-segura").status_code == 403


def test_activate_requires_active_subscription(client):
    r = client.post("/api/auth/activate", json={"email": "nadie@example.com", "password": "clave-segura-1"})
    assert r.status_code == 403


def test_past_due_blocks_and_transaction_completed_restores(client):
    send_webhook(client, subscription_event("subscription.created", email="moroso@example.com", sub_id="sub_2", ctm_id="ctm_2"))
    assert client.post("/api/auth/activate", json={"email": "moroso@example.com", "password": "clave-segura-2"}).status_code == 200
    send_webhook(client, subscription_event("subscription.past_due", status="past_due", sub_id="sub_2", ctm_id="ctm_2", include_email=False))
    assert client.get("/api/report/list").status_code == 403
    txn = {
        "event_id": "evt_txn_1",
        "event_type": "transaction.completed",
        "data": {"id": "txn_1", "status": "completed", "customer_id": "ctm_2", "subscription_id": "sub_2",
                 "items": [{"price": {"id": STARTER_PRICE}}]},
    }
    assert send_webhook(client, txn).status_code == 200
    assert client.get("/api/report/list").status_code == 200


def test_customer_event_email_is_used_for_later_subscription(client):
    cust = {"event_id": "evt_c1", "event_type": "customer.created", "data": {"id": "ctm_9", "email": "nuevo@example.com"}}
    assert send_webhook(client, cust).status_code == 200
    sub = subscription_event("subscription.activated", sub_id="sub_9", ctm_id="ctm_9", price=PRO_PRICE, include_email=False)
    assert send_webhook(client, sub).json["action"] == "created"
    user = auth_service.get_user_by_email("nuevo@example.com")
    assert (user["plan"], user["subscription_status"]) == ("pro", "active")


def test_duplicate_event_is_ignored(client):
    payload = subscription_event("subscription.activated", email="dup@example.com", event_id="evt_dup")
    assert send_webhook(client, payload).json["action"] == "created"
    assert send_webhook(client, payload).json["action"] == "duplicate"


def test_admin_not_affected_by_cancellation_webhook(client):
    act = subscription_event("subscription.activated", email=ADMIN_EMAIL, sub_id="sub_admin", ctm_id="ctm_admin")
    assert send_webhook(client, act).status_code == 200
    cancel = subscription_event("subscription.canceled", email=ADMIN_EMAIL, status="canceled",
                                sub_id="sub_admin", ctm_id="ctm_admin")
    r = send_webhook(client, cancel)
    assert r.status_code == 200
    assert r.json["action"] == "admin_unchanged"
    admin = auth_service.get_user_by_email(ADMIN_EMAIL)
    assert (admin["role"], admin["plan"], admin["subscription_status"]) == ("admin", "admin", "active")
    assert login(client).status_code == 200
    assert client.get("/api/graph/project/list").status_code == 200


def test_cors_allows_configured_origin_with_credentials(client):
    ok = client.get("/api/auth/me", headers={"Origin": "http://localhost:3000"})
    assert ok.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"
    assert ok.headers.get("Access-Control-Allow-Credentials") == "true"
    bad = client.get("/api/auth/me", headers={"Origin": "https://evil.example.com"})
    assert bad.headers.get("Access-Control-Allow-Origin") is None


def test_spa_fallback_serves_index(tmp_path, monkeypatch, client):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>mirofish-spa</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist))
    from app import create_app as factory
    c = factory().test_client()
    assert b"mirofish-spa" in c.get("/").data
    assert b"mirofish-spa" in c.get("/simulation/abc/start").data
    assert c.get("/assets/app.js").status_code == 200
    assert c.get("/assets/missing.js").status_code == 404
    assert c.get("/api/nope").status_code in (401, 404)


def test_subscription_before_customer_event_is_applied_later(client):
    sub = subscription_event("subscription.created", sub_id="sub_late", ctm_id="ctm_late", price=PRO_PRICE, include_email=False)
    r = send_webhook(client, sub)
    assert r.status_code == 200
    assert r.json["handled"] is False
    cust = {"event_id": "evt_c_late", "event_type": "customer.created", "data": {"id": "ctm_late", "email": "tarde@example.com"}}
    assert send_webhook(client, cust).status_code == 200
    user = auth_service.get_user_by_email("tarde@example.com")
    assert user is not None
    assert (user["plan"], user["subscription_status"]) == ("pro", "active")
