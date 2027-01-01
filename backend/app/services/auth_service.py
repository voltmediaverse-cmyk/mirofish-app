"""
Autenticación, sesiones y usuarios de MiroFish (SQLite persistente).

La base vive por defecto en backend/uploads/auth.db (configurable con AUTH_DB_PATH)
para que quede dentro del volumen persistente junto con proyectos y simulaciones.
"""

from __future__ import annotations

import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from ..utils.logger import get_logger

logger = get_logger("mirofish.auth")

VALID_ROLES = {"admin", "user"}
VALID_PLANS = {"admin", "starter", "pro", "free", "none"}
VALID_STATUSES = {"active", "past_due", "canceled", "none"}

DEFAULT_ADMIN_EMAIL = "voltmediaverse@gmail.com"
SESSION_COOKIE_NAME = "mirofish_session"
SESSION_MAX_AGE_SECONDS = 7 * 24 * 3600
PASSWORD_MIN_LENGTH = 8
PASSWORD_HASH_METHOD = "pbkdf2:sha256:600000"

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_DEFAULT_DB_PATH = os.path.join(_BACKEND_DIR, "uploads", "auth.db")

_init_lock = threading.Lock()
_initialized_paths: set[str] = set()


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def is_production() -> bool:
    return os.environ.get("FLASK_ENV", "").strip().lower() == "production"


def cookie_secure() -> bool:
    return is_production() or _env_bool("COOKIE_SECURE")


def auth_disabled() -> bool:
    return _env_bool("AUTH_DISABLED", False)


def normalize_email(email: Any) -> str:
    return str(email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    if not email or len(email) > 254 or " " in email:
        return False
    local, sep, domain = email.partition("@")
    return bool(sep and local and "." in domain and not domain.startswith(".") and not domain.endswith("."))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- DB

def get_db_path() -> str:
    return os.path.abspath(os.environ.get("AUTH_DB_PATH") or _DEFAULT_DB_PATH)


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """Conexión de corta vida: commit al salir sin error, rollback si falla, y siempre close."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _connect() -> sqlite3.Connection:
    path = get_db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _ensure_schema(conn, path)
    return conn


_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    plan TEXT NOT NULL DEFAULT 'none' CHECK (plan IN ('admin', 'starter', 'pro', 'free', 'none')),
    subscription_status TEXT NOT NULL DEFAULT 'none'
        CHECK (subscription_status IN ('active', 'past_due', 'canceled', 'none')),
    paddle_customer_id TEXT,
    paddle_subscription_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_paddle_customer ON users (paddle_customer_id);
CREATE INDEX IF NOT EXISTS idx_users_paddle_subscription ON users (paddle_subscription_id);
CREATE TABLE IF NOT EXISTS paddle_customers (
    customer_id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paddle_pending_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    customer_id TEXT,
    subscription_id TEXT,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS paddle_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    processed_at TEXT NOT NULL
);
"""



_USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS simulation_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    simulation_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('simulation', 'reuse')),
    created_at TEXT NOT NULL,
    UNIQUE (user_id, simulation_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_simulation_usage_user ON simulation_usage (user_id, kind, created_at);
"""


def _migrate_plan_constraint(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    sql = (row[0] if row else "") or ""
    if "'free'" in sql:
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        """
        CREATE TABLE users_plan_migration (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT,
            role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
            plan TEXT NOT NULL DEFAULT 'none' CHECK (plan IN ('admin', 'starter', 'pro', 'free', 'none')),
            subscription_status TEXT NOT NULL DEFAULT 'none'
                CHECK (subscription_status IN ('active', 'past_due', 'canceled', 'none')),
            paddle_customer_id TEXT,
            paddle_subscription_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO users_plan_migration (
            id, email, password_hash, role, plan, subscription_status,
            paddle_customer_id, paddle_subscription_id, created_at, updated_at
        )
        SELECT id, email, password_hash, role, plan, subscription_status,
               paddle_customer_id, paddle_subscription_id, created_at, updated_at
        FROM users;
        DROP TABLE users;
        ALTER TABLE users_plan_migration RENAME TO users;
        CREATE INDEX IF NOT EXISTS idx_users_paddle_customer ON users (paddle_customer_id);
        CREATE INDEX IF NOT EXISTS idx_users_paddle_subscription ON users (paddle_subscription_id);
        """
    )
    conn.execute("PRAGMA foreign_keys = ON")

def _ensure_schema(conn: sqlite3.Connection, path: str) -> None:
    if path in _initialized_paths:
        return
    with _init_lock:
        if path in _initialized_paths:
            return
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.DatabaseError:
            pass
        conn.executescript(_SCHEMA)
        _migrate_plan_constraint(conn)
        conn.executescript(_USAGE_SCHEMA)
        from .llm_usage import LLM_USAGE_SCHEMA
        conn.executescript(LLM_USAGE_SCHEMA)
        conn.commit()
        _initialized_paths.add(path)


def init_db() -> str:
    conn = _connect()
    conn.close()
    return get_db_path()


def reset_schema_cache() -> None:
    """Solo para tests: fuerza re-crear el esquema cuando cambia AUTH_DB_PATH."""
    with _init_lock:
        _initialized_paths.clear()


# ------------------------------------------------------------------------ users

def _row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
    return dict(row) if row is not None else None


def public_user(user: Optional[dict]) -> Optional[dict]:
    if not user:
        return None
    return {
        "id": user["id"],
        "email": user["email"],
        "role": user["role"],
        "plan": user["plan"],
        "subscription_status": user["subscription_status"],
        "has_password": bool(user.get("password_hash")),
        "paddle_customer_id": user.get("paddle_customer_id"),
        "paddle_subscription_id": user.get("paddle_subscription_id"),
        "created_at": user.get("created_at"),
        "updated_at": user.get("updated_at"),
    }


def session_user(user: Optional[dict]) -> Optional[dict]:
    if not user:
        return None
    snapshot = plan_snapshot(user)
    return {
        "email": user["email"],
        "role": user["role"],
        "plan": snapshot["plan"],
        "subscription_status": user["subscription_status"],
        "simulations_used": snapshot["simulations_used"],
        "simulations_limit": snapshot["simulations_limit"],
        "features": snapshot["features"],
    }


def get_user_by_id(user_id: int) -> Optional[dict]:
    with _db() as conn:
        return _row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_user_by_email(email: str) -> Optional[dict]:
    email = normalize_email(email)
    if not email:
        return None
    with _db() as conn:
        return _row_to_dict(conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone())


def get_user_by_paddle(customer_id: Optional[str] = None, subscription_id: Optional[str] = None) -> Optional[dict]:
    with _db() as conn:
        if subscription_id:
            row = conn.execute(
                "SELECT * FROM users WHERE paddle_subscription_id = ? ORDER BY id LIMIT 1", (subscription_id,)
            ).fetchone()
            if row:
                return dict(row)
        if customer_id:
            row = conn.execute(
                "SELECT * FROM users WHERE paddle_customer_id = ? ORDER BY id LIMIT 1", (customer_id,)
            ).fetchone()
            if row:
                return dict(row)
    return None


def list_users() -> list[dict]:
    with _db() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY created_at, id").fetchall()
    return [dict(r) for r in rows]


def hash_password(password: str) -> str:
    return generate_password_hash(password, method=PASSWORD_HASH_METHOD)


def verify_password(user: Optional[dict], password: str) -> bool:
    if not user or not user.get("password_hash") or not password:
        return False
    try:
        return check_password_hash(user["password_hash"], password)
    except (ValueError, TypeError):
        return False


def create_user(
    email: str,
    *,
    password: Optional[str] = None,
    role: str = "user",
    plan: str = "none",
    subscription_status: str = "none",
    paddle_customer_id: Optional[str] = None,
    paddle_subscription_id: Optional[str] = None,
) -> dict:
    email = normalize_email(email)
    if not is_valid_email(email):
        raise ValueError("Email inválido")
    _validate_enums(role=role, plan=plan, subscription_status=subscription_status)
    now = _now()
    with _db() as conn:
        cur = conn.execute(
            """INSERT INTO users (email, password_hash, role, plan, subscription_status,
                                  paddle_customer_id, paddle_subscription_id, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                email,
                hash_password(password) if password else None,
                role,
                plan,
                subscription_status,
                paddle_customer_id,
                paddle_subscription_id,
                now,
                now,
            ),
        )
        user_id = cur.lastrowid
    return get_user_by_id(user_id)  # type: ignore[arg-type]


_UPDATABLE = {"role", "plan", "subscription_status", "paddle_customer_id", "paddle_subscription_id", "password_hash"}


def update_user(user_id: int, **fields: Any) -> dict:
    if "password" in fields:
        password = fields.pop("password")
        if password:
            fields["password_hash"] = hash_password(password)
    unknown = set(fields) - _UPDATABLE
    if unknown:
        raise ValueError(f"Campos no actualizables: {sorted(unknown)}")
    _validate_enums(**{k: v for k, v in fields.items() if k in {"role", "plan", "subscription_status"}})
    if fields:
        fields["updated_at"] = _now()
        assignments = ", ".join(f"{k} = ?" for k in fields)
        with _db() as conn:
            conn.execute(f"UPDATE users SET {assignments} WHERE id = ?", (*fields.values(), user_id))
    user = get_user_by_id(user_id)
    if user is None:
        raise LookupError("Usuario no encontrado")
    return user


def _validate_enums(role: Optional[str] = None, plan: Optional[str] = None, subscription_status: Optional[str] = None):
    if role is not None and role not in VALID_ROLES:
        raise ValueError(f"role inválido: {role}")
    if plan is not None and plan not in VALID_PLANS:
        raise ValueError(f"plan inválido: {plan}")
    if subscription_status is not None and subscription_status not in VALID_STATUSES:
        raise ValueError(f"subscription_status inválido: {subscription_status}")


def has_access(user: Optional[dict]) -> bool:
    if not user:
        return False
    return user.get("role") == "admin" or user.get("subscription_status") == "active"


def ensure_admin_from_env() -> Optional[dict]:
    """Bootstrap del admin gratis a partir de ADMIN_EMAIL / ADMIN_PASSWORD."""
    email = normalize_email(os.environ.get("ADMIN_EMAIL") or DEFAULT_ADMIN_EMAIL)
    password = os.environ.get("ADMIN_PASSWORD") or ""
    existing = get_user_by_email(email)
    if existing is None:
        if not password:
            logger.warning("ADMIN_PASSWORD no está configurado: no se creó el usuario admin %s", email)
            return None
        user = create_user(email, password=password, role="admin", plan="admin", subscription_status="active")
        logger.info("Usuario admin creado: %s", email)
        return user
    updates: dict[str, Any] = {"role": "admin", "plan": "admin", "subscription_status": "active"}
    if password:
        updates["password"] = password
    user = update_user(existing["id"], **updates)
    logger.info("Usuario admin verificado: %s", email)
    return user


# --------------------------------------------------------------------- sessions

_fallback_secret: Optional[str] = None


def get_secret_key() -> str:
    global _fallback_secret
    secret = os.environ.get("AUTH_SECRET_KEY")
    if secret:
        return secret
    if _fallback_secret is None:
        _fallback_secret = secrets.token_urlsafe(48)
        if is_production():
            logger.warning(
                "AUTH_SECRET_KEY no está configurado en producción: se usa una clave aleatoria temporal "
                "y las sesiones se pierden al reiniciar. Configurá AUTH_SECRET_KEY."
            )
        else:
            logger.info("AUTH_SECRET_KEY no configurado: usando clave aleatoria de desarrollo")
    return _fallback_secret


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_secret_key(), salt="mirofish-session-v1")


def _password_fingerprint(user: dict) -> str:
    # Invalida sesiones viejas cuando cambia la contraseña.
    return (user.get("password_hash") or "")[-12:]


def make_session_token(user: dict) -> str:
    return _serializer().dumps({"uid": user["id"], "pf": _password_fingerprint(user)})


def load_session_user(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (SignatureExpired, BadSignature):
        return None
    if not isinstance(data, dict) or "uid" not in data:
        return None
    user = get_user_by_id(int(data["uid"]))
    if not user or data.get("pf") != _password_fingerprint(user):
        return None
    return user


def set_session_cookie(response, user: dict) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        make_session_token(user),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=cookie_secure(),
        samesite="Lax",
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", httponly=True, secure=cookie_secure(), samesite="Lax")


# ------------------------------------------------------------ login rate limit

class LoginRateLimiter:
    """Límite simple en memoria de intentos fallidos (por IP + email)."""

    def __init__(self, max_failures: int = 10, window_seconds: int = 15 * 60):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque:
        q = self._failures[key]
        while q and now - q[0] > self.window_seconds:
            q.popleft()
        return q

    def is_blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._failures.clear()
            else:
                self._failures.pop(key, None)


login_limiter = LoginRateLimiter()


# ---------------------------------------------------------- paddle helpers (DB)

def remember_paddle_customer(customer_id: Optional[str], email: Optional[str]) -> None:
    email = normalize_email(email)
    if not customer_id or not is_valid_email(email):
        return
    with _db() as conn:
        conn.execute(
            """INSERT INTO paddle_customers (customer_id, email, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(customer_id) DO UPDATE SET email = excluded.email, updated_at = excluded.updated_at""",
            (customer_id, email, _now()),
        )


def lookup_paddle_customer_email(customer_id: Optional[str]) -> Optional[str]:
    if not customer_id:
        return None
    with _db() as conn:
        row = conn.execute("SELECT email FROM paddle_customers WHERE customer_id = ?", (customer_id,)).fetchone()
    return row["email"] if row else None


def mark_paddle_event(event_id: Optional[str], event_type: str) -> bool:
    """Registra el evento. Devuelve False si ya había sido procesado (duplicado)."""
    if not event_id:
        return True
    with _db() as conn:
        try:
            conn.execute(
                "INSERT INTO paddle_events (event_id, event_type, processed_at) VALUES (?, ?, ?)",
                (event_id, event_type, _now()),
            )
        except sqlite3.IntegrityError:
            return False
    return True


def unmark_paddle_event(event_id: Optional[str]) -> None:
    if not event_id:
        return
    with _db() as conn:
        conn.execute("DELETE FROM paddle_events WHERE event_id = ?", (event_id,))


# ------------------------------------------------------------------- planes

PLAN_LIMITS = {
    "free": {
        "simulations_limit": 1,
        "period": "lifetime",
        "deep_mode": False,
        "interviews": False,
        "reuse_limit": 0,
        "max_rounds": 24,
    },
    "starter": {
        "simulations_limit": 5,
        "period": "month",
        "deep_mode": False,
        "interviews": False,
        "reuse_limit": 2,
        "max_rounds": 24,
    },
    "pro": {
        "simulations_limit": 15,
        "period": "month",
        "deep_mode": True,
        "interviews": True,
        "reuse_limit": None,
        "max_rounds": 60,
    },
    "admin": {
        "simulations_limit": None,
        "period": "unlimited",
        "deep_mode": True,
        "interviews": True,
        "reuse_limit": None,
        "max_rounds": None,
    },
}


def effective_plan(user: Optional[dict]) -> str:
    if not user:
        return "free"
    if user.get("role") == "admin" or user.get("plan") == "admin":
        return "admin"
    plan = user.get("plan") or "free"
    if plan in PLAN_LIMITS:
        return plan
    return "free"


def _month_prefix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def count_usage(user_id: int, kind: str, *, lifetime: bool = False) -> int:
    with _db() as conn:
        if lifetime:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM simulation_usage WHERE user_id = ? AND kind = ?",
                (user_id, kind),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT COUNT(*) AS n FROM simulation_usage
                   WHERE user_id = ? AND kind = ? AND substr(created_at, 1, 7) = ?""",
                (user_id, kind, _month_prefix()),
            ).fetchone()
    return int(row["n"] if row else 0)


def usage_exists(user_id: int, simulation_id: str, kind: str) -> bool:
    with _db() as conn:
        row = conn.execute(
            """SELECT 1 FROM simulation_usage
               WHERE user_id = ? AND simulation_id = ? AND kind = ? LIMIT 1""",
            (user_id, simulation_id, kind),
        ).fetchone()
    return row is not None


def record_usage(user_id: int, simulation_id: str, kind: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _db() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO simulation_usage (user_id, simulation_id, kind, created_at)
               VALUES (?, ?, ?, ?)""",
            (user_id, simulation_id, kind, now),
        )


def plan_snapshot(user: Optional[dict]) -> dict:
    plan = effective_plan(user)
    limits = PLAN_LIMITS[plan]
    used = 0
    reuse_used = 0
    if user and user.get("id") is not None and plan != "admin":
        used = count_usage(user["id"], "simulation", lifetime=(limits["period"] == "lifetime"))
        reuse_used = count_usage(user["id"], "reuse", lifetime=False)
    return {
        "plan": plan,
        "simulations_used": used,
        "simulations_limit": limits["simulations_limit"],
        "features": {
            "deep_mode": limits["deep_mode"],
            "interviews": limits["interviews"],
            "reuse_limit": limits["reuse_limit"],
            "reuse_used": reuse_used,
            "max_rounds": limits["max_rounds"],
            "report_download": True,
        },
    }


def save_pending_paddle_event(event_id, event_type, customer_id, subscription_id, data) -> None:
    """Guarda un evento de suscripción cuyo email todavía no se pudo resolver."""
    import json as _json
    if not event_id:
        return
    with _connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO paddle_pending_events
               (event_id, event_type, customer_id, subscription_id, payload, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (event_id, event_type, customer_id, subscription_id, _json.dumps(data), _now()),
        )


def pop_pending_paddle_events(customer_id=None, subscription_id=None) -> list:
    """Devuelve y borra los eventos pendientes asociados a un cliente o suscripción."""
    import json as _json
    clauses, params = [], []
    if customer_id:
        clauses.append("customer_id = ?")
        params.append(customer_id)
    if subscription_id:
        clauses.append("subscription_id = ?")
        params.append(subscription_id)
    if not clauses:
        return []
    with _connect() as conn:
        rows = conn.execute(
            "SELECT event_id, event_type, payload FROM paddle_pending_events WHERE "
            + " OR ".join(clauses) + " ORDER BY created_at",
            params,
        ).fetchall()
        for row in rows:
            conn.execute("DELETE FROM paddle_pending_events WHERE event_id = ?", (row["event_id"],))
    out = []
    for row in rows:
        try:
            out.append({"event_id": row["event_id"], "event_type": row["event_type"], "data": _json.loads(row["payload"])})
        except ValueError:
            continue
    return out
