"""
Endpoints de autenticación: /api/auth/*
"""

from __future__ import annotations

from flask import g, jsonify, make_response, request

from . import auth_bp
from ..services import auth_service as auth
from ..utils.logger import get_logger

logger = get_logger("mirofish.api.auth")


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _error(message: str, status: int, code: str | None = None):
    payload = {"success": False, "error": message}
    if code:
        payload["code"] = code
    return jsonify(payload), status


def _client_key(email: str) -> str:
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return f"{forwarded or request.remote_addr or '?'}|{email}"


def _login_response(user: dict, status: int = 200):
    response = make_response(
        jsonify({"success": True, "authenticated": True, "user": auth.session_user(user)}), status
    )
    auth.set_session_cookie(response, user)
    return response


@auth_bp.route("/me", methods=["GET"])
def me():
    if auth.auth_disabled():
        return jsonify({"success": True, "authenticated": True, "auth_disabled": True, "user": None})
    user = auth.load_session_user(request.cookies.get(auth.SESSION_COOKIE_NAME))
    if not user:
        return jsonify({"success": True, "authenticated": False, "user": None})
    snapshot = auth.plan_snapshot(user)
    return jsonify(
        {
            "success": True,
            "authenticated": True,
            "has_access": auth.has_access(user),
            "user": auth.session_user(user),
            "plan": snapshot["plan"],
            "simulations_used": snapshot["simulations_used"],
            "simulations_limit": snapshot["simulations_limit"],
            "features": snapshot["features"],
        }
    )


@auth_bp.route("/login", methods=["POST"])
def login():
    body = _json_body()
    email = auth.normalize_email(body.get("email"))
    password = str(body.get("password") or "")
    if not email or not password:
        return _error("Ingresá email y contraseña", 400, "missing_fields")

    key = _client_key(email)
    if auth.login_limiter.is_blocked(key):
        return _error("Demasiados intentos. Probá de nuevo en unos minutos.", 429, "rate_limited")

    user = auth.get_user_by_email(email)
    if not auth.verify_password(user, password):
        auth.login_limiter.record_failure(key)
        if user and not user.get("password_hash") and user.get("subscription_status") == "active":
            return _error(
                "Tu suscripción está activa pero todavía no elegiste contraseña. Usá 'Activar suscripción'.",
                401,
                "activation_required",
            )
        return _error("Email o contraseña incorrectos", 401, "invalid_credentials")

    if not auth.has_access(user):
        return _error("Tu suscripción no está activa. Renovála para volver a entrar.", 403, "subscription_inactive")

    auth.login_limiter.reset(key)
    logger.info("Login correcto: %s", email)
    return _login_response(user)



@auth_bp.route("/register", methods=["POST"])
def register():
    """Alta gratuita: crea una cuenta con plan free y 1 simulación de prueba."""
    body = _json_body()
    email = auth.normalize_email(body.get("email"))
    password = str(body.get("password") or "")
    if not auth.is_valid_email(email):
        return _error("Ingresá un email válido", 400, "invalid_email")
    if len(password) < auth.PASSWORD_MIN_LENGTH:
        return _error(
            f"La contraseña debe tener al menos {auth.PASSWORD_MIN_LENGTH} caracteres",
            400,
            "weak_password",
        )

    key = _client_key(email)
    if auth.login_limiter.is_blocked(key):
        return _error("Demasiados intentos. Probá de nuevo en unos minutos.", 429, "rate_limited")

    existing = auth.get_user_by_email(email)
    if existing:
        auth.login_limiter.record_failure(key)
        return _error("Ya existe una cuenta con ese email. Iniciá sesión.", 409, "email_taken")

    user = auth.create_user(
        email,
        password=password,
        role="user",
        plan="free",
        subscription_status="active",
    )
    logger.info("Registro gratuito: %s", email)
    return _login_response(user, 201)


@auth_bp.route("/activate", methods=["POST"])
def activate():
    body = _json_body()
    email = auth.normalize_email(body.get("email"))
    password = str(body.get("password") or "")
    if not auth.is_valid_email(email):
        return _error("Ingresá un email válido", 400, "invalid_email")
    if len(password) < auth.PASSWORD_MIN_LENGTH:
        return _error(f"La contraseña debe tener al menos {auth.PASSWORD_MIN_LENGTH} caracteres", 400, "weak_password")

    key = _client_key(email)
    if auth.login_limiter.is_blocked(key):
        return _error("Demasiados intentos. Probá de nuevo en unos minutos.", 429, "rate_limited")

    user = auth.get_user_by_email(email)
    if not user or user.get("subscription_status") != "active":
        auth.login_limiter.record_failure(key)
        return _error(
            "No encontramos una suscripción activa para ese email. Usá el mismo email con el que pagaste.",
            403,
            "no_active_subscription",
        )
    if user.get("password_hash"):
        return _error("Esta cuenta ya tiene contraseña. Iniciá sesión.", 409, "already_activated")

    user = auth.update_user(user["id"], password=password)
    logger.info("Cuenta activada: %s", email)
    return _login_response(user)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    response = make_response(jsonify({"success": True, "authenticated": False}))
    auth.clear_session_cookie(response)
    return response


# ----------------------------------------------------------------------- admin

def _require_admin():
    user = getattr(g, "current_user", None)
    if not user or user.get("role") != "admin":
        return _error("Solo administradores", 403, "admin_only")
    return None


@auth_bp.route("/admin/users", methods=["GET"])
def admin_list_users():
    denied = _require_admin()
    if denied:
        return denied
    users = [auth.public_user(u) for u in auth.list_users()]
    return jsonify({"success": True, "data": users, "count": len(users)})


@auth_bp.route("/admin/users", methods=["POST"])
def admin_upsert_user():
    """
    Crear o modificar un usuario manualmente.

    Body: { email, password?, plan? ('starter'|'pro', default 'pro'), role? ('user'|'admin'),
            enabled? (bool, default true) | subscription_status? }
    - Usuario nuevo -> 201. Usuario existente -> 200.
    - enabled=false -> subscription_status='canceled' (bloquea el acceso).
    """
    denied = _require_admin()
    if denied:
        return denied
    body = _json_body()
    email = auth.normalize_email(body.get("email"))
    if not auth.is_valid_email(email):
        return _error("Email inválido", 400, "invalid_email")

    password = body.get("password")
    if password is not None:
        password = str(password)
        if password and len(password) < auth.PASSWORD_MIN_LENGTH:
            return _error(f"La contraseña debe tener al menos {auth.PASSWORD_MIN_LENGTH} caracteres", 400, "weak_password")

    role = body.get("role")
    plan = body.get("plan")
    status = body.get("subscription_status")
    if "enabled" in body and status is None:
        status = "active" if bool(body.get("enabled")) else "canceled"

    if role is not None and role not in auth.VALID_ROLES:
        return _error("role inválido", 400, "invalid_role")
    if plan is not None and plan not in auth.VALID_PLANS:
        return _error("plan inválido", 400, "invalid_plan")
    if status is not None and status not in auth.VALID_STATUSES:
        return _error("subscription_status inválido", 400, "invalid_status")

    current = g.current_user
    existing = auth.get_user_by_email(email)
    try:
        if existing is None:
            new_role = role or "user"
            user = auth.create_user(
                email,
                password=password or None,
                role=new_role,
                plan=plan or ("admin" if new_role == "admin" else "pro"),
                subscription_status=status or "active",
            )
            logger.info("Admin %s creó el usuario %s", current["email"], email)
            return jsonify({"success": True, "created": True, "user": auth.public_user(user)}), 201

        if existing["id"] == current["id"] and (
            (role is not None and role != "admin") or (status is not None and status != "active")
        ):
            return _error("No podés quitarte el acceso de admin a vos mismo", 400, "self_lockout")

        updates: dict = {}
        if role is not None:
            updates["role"] = role
        if plan is not None:
            updates["plan"] = plan
        if status is not None:
            updates["subscription_status"] = status
        if password:
            updates["password"] = password
        user = auth.update_user(existing["id"], **updates)
        logger.info("Admin %s actualizó el usuario %s", current["email"], email)
        return jsonify({"success": True, "created": False, "user": auth.public_user(user)}), 200
    except ValueError as exc:
        return _error(str(exc), 400, "invalid_request")


@auth_bp.route("/admin/costs", methods=["GET"])
def admin_costs():
    """Medidor de tokens y costo USD de IA por simulación (solo admin)."""
    denied = _require_admin()
    if denied:
        return denied
    from ..services import llm_usage

    try:
        summary = llm_usage.costs_summary(recent_limit=30)
    except Exception:
        logger.exception("No se pudo calcular el resumen de costos")
        return _error("No se pudo calcular el resumen de costos", 500, "costs_unavailable")
    return jsonify({"success": True, **summary})
