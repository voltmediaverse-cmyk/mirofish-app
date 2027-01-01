"""Cupos y permisos por plan (free, starter, pro, admin)."""

from __future__ import annotations

from flask import g, jsonify

from . import auth_service as auth

UPGRADE_URL = "https://ensayia.com/#precios"


def current_user():
    return getattr(g, "current_user", None)


def auth_skipped() -> bool:
    return auth.auth_disabled() or current_user() is None


def _deny(message: str, code: str):
    return jsonify({
        "success": False,
        "error": message,
        "code": code,
        "upgrade_url": UPGRADE_URL,
    }), 403


def check_simulation_quota(user=None):
    if auth_skipped():
        return None
    user = user or current_user()
    plan = auth.effective_plan(user)
    if plan == "admin":
        return None
    limits = auth.PLAN_LIMITS[plan]
    limit = limits["simulations_limit"]
    if limit is None:
        return None
    used = auth.count_usage(
        user["id"],
        "simulation",
        lifetime=(limits["period"] == "lifetime"),
    )
    if used >= limit:
        if plan == "free":
            message = (
                "Ya usaste tu simulación gratuita. "
                "Subí de plan para seguir simulando: " + UPGRADE_URL
            )
            code = "free_quota_exceeded"
        elif plan == "starter":
            message = (
                "Llegaste al límite de 5 simulaciones de este mes en Starter. "
                "Pasate a Pro para tener 15 simulaciones por mes: " + UPGRADE_URL
            )
            code = "starter_quota_exceeded"
        else:
            message = (
                "Llegaste al límite de 15 simulaciones de este mes en Pro. "
                "Si necesitás más volumen, escribinos o mirá los planes: " + UPGRADE_URL
            )
            code = "pro_quota_exceeded"
        return _deny(message, code)
    return None


def record_simulation_start(simulation_id: str) -> None:
    if auth_skipped():
        return
    user = current_user()
    if not user or auth.effective_plan(user) == "admin":
        return
    auth.record_usage(user["id"], simulation_id, "simulation")


def already_counted(simulation_id: str) -> bool:
    if auth_skipped():
        return False
    user = current_user()
    if not user:
        return False
    return auth.usage_exists(user["id"], simulation_id, "simulation")


def check_reuse_quota():
    if auth_skipped():
        return None
    user = current_user()
    plan = auth.effective_plan(user)
    if plan == "admin":
        return None
    limits = auth.PLAN_LIMITS[plan]
    reuse_limit = limits["reuse_limit"]
    if reuse_limit is None:
        return None
    if reuse_limit <= 0:
        return _deny(
            "Reutilizar audiencias está disponible desde Starter. "
            "Mirá los planes: " + UPGRADE_URL,
            "reuse_requires_starter",
        )
    used = auth.count_usage(user["id"], "reuse", lifetime=False)
    if used >= reuse_limit:
        return _deny(
            "Llegaste al límite de 2 audiencias reutilizables de este mes en Starter. "
            "Pasate a Pro para reutilizar audiencias sin límite: " + UPGRADE_URL,
            "starter_reuse_exceeded",
        )
    return None


def record_reuse(simulation_id: str) -> None:
    if auth_skipped():
        return
    user = current_user()
    if not user or auth.effective_plan(user) == "admin":
        return
    auth.record_usage(user["id"], simulation_id, "reuse")


def allows_deep_mode(user=None) -> bool:
    if auth_skipped():
        return True
    user = user or current_user()
    return bool(auth.PLAN_LIMITS[auth.effective_plan(user)]["deep_mode"])


def check_deep_mode(max_rounds=None, *, explicit_deep: bool = False):
    if allows_deep_mode():
        return None
    if explicit_deep or (max_rounds is not None and int(max_rounds) > 24):
        return _deny(
            "El modo profundo está disponible solo en Pro. "
            "Tu plan usa el modo rápido, de hasta 24 rondas. "
            "Mirá los planes: " + UPGRADE_URL,
            "deep_mode_requires_pro",
        )
    return None


def enforce_fast_rounds(max_rounds, project_fast_mode: bool):
    """Devuelve el tope de rondas que corresponde al plan."""
    if allows_deep_mode():
        return max_rounds
    if max_rounds is None:
        return 24
    return min(int(max_rounds), 24)


def check_interviews():
    if auth_skipped():
        return None
    user = current_user()
    if auth.PLAN_LIMITS[auth.effective_plan(user)]["interviews"]:
        return None
    return _deny(
        "Las entrevistas del Paso 5 están disponibles solo en Pro. "
        "Mirá los planes: " + UPGRADE_URL,
        "interviews_require_pro",
    )


def plan_max_rounds(user=None):
    """Tope de rondas del plan actual (None = sin tope, p. ej. admin)."""
    if auth_skipped():
        return None
    user = user or current_user()
    return auth.PLAN_LIMITS[auth.effective_plan(user)]["max_rounds"]


def apply_plan_round_cap(max_rounds):
    """
    Aplica el tope de rondas del plan (Pro: 60). Si no se pidió un tope o se pidió
    uno mayor al permitido, se acota al máximo del plan. Admin no tiene tope.
    """
    cap = plan_max_rounds()
    if cap is None:
        return max_rounds
    if max_rounds is None:
        return int(cap)
    return min(int(max_rounds), int(cap))
