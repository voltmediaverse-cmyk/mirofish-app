"""
Procesamiento de webhooks de Paddle Billing (v1).

- Verificación de la firma `Paddle-Signature: ts=...;h1=...` (HMAC-SHA256 sobre "{ts}:{raw_body}").
- Mapeo de price IDs a planes (starter / pro).
- Upsert de usuarios y estado de suscripción, sin degradar nunca a un admin.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any, Optional

import httpx

from ..utils.logger import get_logger
from . import auth_service as auth

logger = get_logger("mirofish.paddle")

DEFAULT_STARTER_PRICE_ID = "pri_01mayjczac7d0bneqbxbvv04h4"
DEFAULT_PRO_PRICE_ID = "pri_01mayjdp917tz8f5s8zgmdgy5c"
DEFAULT_TOLERANCE_SECONDS = 300

ACTIVATING_EVENTS = {
    "subscription.activated",
    "subscription.created",
    "subscription.updated",
    "subscription.resumed",
    "transaction.completed",
}
STATUS_EVENTS = {
    "subscription.canceled": "canceled",
    "subscription.past_due": "past_due",
    "subscription.paused": "canceled",
}
CUSTOMER_EVENTS = {"customer.created", "customer.updated"}

# Estado de suscripción de Paddle -> subscription_status interno
PADDLE_STATUS_MAP = {
    "active": "active",
    "trialing": "active",
    "past_due": "past_due",
    "paused": "canceled",
    "canceled": "canceled",
}


class SignatureError(Exception):
    pass


def webhook_secret() -> Optional[str]:
    return os.environ.get("PADDLE_WEBHOOK_SECRET") or None


def _test_mode() -> bool:
    return os.environ.get("PADDLE_WEBHOOK_TEST_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


def price_plan_map() -> dict[str, str]:
    return {
        os.environ.get("PADDLE_STARTER_PRICE_ID") or DEFAULT_STARTER_PRICE_ID: "starter",
        os.environ.get("PADDLE_PRO_PRICE_ID") or DEFAULT_PRO_PRICE_ID: "pro",
    }


def parse_signature_header(header: str) -> tuple[str, list[str]]:
    ts = ""
    h1s: list[str] = []
    for part in (header or "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == "ts":
            ts = value.strip()
        elif key == "h1" and value.strip():
            h1s.append(value.strip())
    return ts, h1s


def compute_signature(secret: str, ts: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), ts.encode("utf-8") + b":" + raw_body, hashlib.sha256).hexdigest()


def verify_signature(raw_body: bytes, header: Optional[str], secret: str, now: Optional[float] = None) -> None:
    if not header:
        raise SignatureError("Falta el header Paddle-Signature")
    ts, h1s = parse_signature_header(header)
    if not ts or not h1s or not ts.isdigit():
        raise SignatureError("Header Paddle-Signature mal formado")
    if not _test_mode():
        tolerance = int(os.environ.get("PADDLE_WEBHOOK_TOLERANCE_SECONDS") or DEFAULT_TOLERANCE_SECONDS)
        current = time.time() if now is None else now
        if abs(current - int(ts)) > tolerance:
            raise SignatureError("Timestamp de la firma fuera de la ventana permitida")
    expected = compute_signature(secret, ts, raw_body)
    if not any(hmac.compare_digest(expected, h1) for h1 in h1s):
        raise SignatureError("Firma inválida")


# ------------------------------------------------------------------ extraction

def _get(d: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


def extract_plan(data: dict) -> Optional[str]:
    mapping = price_plan_map()
    plans: set[str] = set()
    for item in data.get("items") or []:
        price_id = _get(item, "price", "id") or item.get("price_id")
        if price_id in mapping:
            plans.add(mapping[price_id])
    if "pro" in plans:
        return "pro"
    if "starter" in plans:
        return "starter"
    return None


def _ids(event_type: str, data: dict) -> tuple[Optional[str], Optional[str]]:
    customer_id = data.get("customer_id") or _get(data, "customer", "id")
    if event_type.startswith("subscription."):
        subscription_id = data.get("id")
    else:
        subscription_id = data.get("subscription_id")
    return customer_id, subscription_id


def _fetch_customer_email_from_api(customer_id: str) -> Optional[str]:
    api_key = os.environ.get("PADDLE_API_KEY")
    if not api_key or not customer_id:
        return None
    base = "https://sandbox-api.paddle.com" if os.environ.get("PADDLE_ENV", "").lower() == "sandbox" else "https://api.paddle.com"
    try:
        resp = httpx.get(
            f"{base}/customers/{customer_id}",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return auth.normalize_email(_get(resp.json(), "data", "email")) or None
        logger.warning("Paddle API devolvió %s al buscar el cliente %s", resp.status_code, customer_id)
    except httpx.HTTPError as exc:
        logger.warning("No se pudo consultar el cliente %s en Paddle: %s", customer_id, exc)
    return None


def resolve_email(data: dict, customer_id: Optional[str], subscription_id: Optional[str]) -> tuple[Optional[str], Optional[dict]]:
    """Devuelve (email, usuario_existente)."""
    candidates = [
        _get(data, "customer", "email"),
        _get(data, "custom_data", "email"),
        data.get("customer_email"),
    ]
    for candidate in candidates:
        email = auth.normalize_email(candidate)
        if auth.is_valid_email(email):
            auth.remember_paddle_customer(customer_id, email)
            return email, auth.get_user_by_email(email)
    existing = auth.get_user_by_paddle(customer_id=customer_id, subscription_id=subscription_id)
    if existing:
        return existing["email"], existing
    email = auth.lookup_paddle_customer_email(customer_id)
    if not email and customer_id:
        email = _fetch_customer_email_from_api(customer_id)
        if email:
            auth.remember_paddle_customer(customer_id, email)
    if email:
        return email, auth.get_user_by_email(email)
    return None, None


# -------------------------------------------------------------------- handling

def _status_for(event_type: str, data: dict) -> str:
    if event_type in STATUS_EVENTS:
        return STATUS_EVENTS[event_type]
    if event_type in {"transaction.completed", "subscription.activated", "subscription.resumed"}:
        return "active"
    return PADDLE_STATUS_MAP.get(str(data.get("status") or "").lower(), "active")


def handle_event(payload: dict) -> dict:
    event_type = str(payload.get("event_type") or "")
    event_id = payload.get("event_id") or payload.get("notification_id")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        return {"handled": False, "reason": "payload sin data"}

    if event_type in CUSTOMER_EVENTS:
        auth.remember_paddle_customer(data.get("id"), data.get("email"))
        replayed = _replay_pending(customer_id=data.get("id"))
        result = {"handled": True, "event_type": event_type, "action": "customer_cached"}
        if replayed:
            result["replayed"] = replayed
        return result

    if event_type not in ACTIVATING_EVENTS and event_type not in STATUS_EVENTS:
        return {"handled": False, "event_type": event_type, "reason": "evento ignorado"}

    if not auth.mark_paddle_event(event_id, event_type):
        return {"handled": True, "event_type": event_type, "action": "duplicate"}

    try:
        return _apply_subscription_event(event_type, data, payload_event_id=event_id)
    except Exception:
        auth.unmark_paddle_event(event_id)  # permitir el reintento de Paddle
        raise


def _apply_subscription_event(event_type: str, data: dict, payload_event_id: Optional[str] = None, replaying: bool = False) -> dict:
    customer_id, subscription_id = _ids(event_type, data)
    email, user = resolve_email(data, customer_id, subscription_id)
    status = _status_for(event_type, data)
    plan = extract_plan(data)

    if not email:
        logger.warning("Webhook %s sin email resoluble (customer=%s, subscription=%s)", event_type, customer_id, subscription_id)
        if customer_id or subscription_id:
            # Puede llegar antes que customer.created: se guarda y se aplica cuando se conozca el email.
            auth.save_pending_paddle_event(payload_event_id, event_type, customer_id, subscription_id, data)
            return {"handled": False, "event_type": event_type, "reason": "email pendiente; se aplicará al conocer el cliente"}
        return {"handled": False, "event_type": event_type, "reason": "no se pudo determinar el email del cliente"}

    ids: dict[str, Any] = {}
    if customer_id:
        ids["paddle_customer_id"] = customer_id
    if subscription_id:
        ids["paddle_subscription_id"] = subscription_id

    # Aplicar primero los eventos pendientes anteriores de esta suscripción (en orden de llegada)
    # y después el evento actual, que queda como estado vigente.
    replayed_before = [] if replaying else _replay_pending(customer_id=customer_id, subscription_id=subscription_id)
    if replayed_before:
        user = auth.get_user_by_email(email)

    if user is None:
        if event_type not in ACTIVATING_EVENTS:
            return {"handled": False, "event_type": event_type, "reason": "usuario inexistente"}
        user = auth.create_user(
            email,
            role="user",
            plan=plan or "none",
            subscription_status=status,
            paddle_customer_id=customer_id,
            paddle_subscription_id=subscription_id,
        )
        logger.info("Suscriptor creado por webhook %s: %s (%s, %s)", event_type, email, user["plan"], status)
        return {"handled": True, "event_type": event_type, "action": "created", "email": email, "status": status}

    if user["role"] == "admin":
        # Nunca degradar ni cambiar el plan de un admin; solo guardar los IDs de Paddle.
        if ids:
            auth.update_user(user["id"], **ids)
        return {"handled": True, "event_type": event_type, "action": "admin_unchanged", "email": email}

    # Evitar que un evento de otra suscripción (vieja) pise el estado de la vigente.
    current_sub = user.get("paddle_subscription_id")
    if (
        subscription_id
        and current_sub
        and current_sub != subscription_id
        and status != "active"
        and user.get("subscription_status") == "active"
    ):
        return {"handled": True, "event_type": event_type, "action": "stale_subscription_ignored", "email": email}

    updates: dict[str, Any] = {**ids, "subscription_status": status}
    if plan:
        updates["plan"] = plan
    auth.update_user(user["id"], **updates)
    logger.info("Suscripción actualizada por %s: %s -> %s", event_type, email, status)
    return {"handled": True, "event_type": event_type, "action": "updated", "email": email, "status": status}


def _replay_pending(customer_id: Optional[str] = None, subscription_id: Optional[str] = None) -> list:
    """Aplica eventos de suscripción que llegaron antes de conocer el email del cliente."""
    results = []
    for pending in auth.pop_pending_paddle_events(customer_id=customer_id, subscription_id=subscription_id):
        try:
            res = _apply_subscription_event(pending["event_type"], pending["data"], payload_event_id=pending["event_id"], replaying=True)
            results.append({"event_type": pending["event_type"], "action": res.get("action"), "handled": res.get("handled")})
        except Exception:
            logger.exception("No se pudo aplicar el evento pendiente de Paddle %s", pending.get("event_id"))
    return results
