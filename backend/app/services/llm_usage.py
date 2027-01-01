"""
Medidor de uso y costo de LLM por simulación (solo visible para admin).

Cada llamada exitosa a un modelo se registra en la tabla `llm_usage` de auth.db
con la etapa, el proyecto, la simulación y el usuario tomados de un contexto
liviano (contextvars). El registro es tolerante a errores: nunca debe romper
una simulación.
"""

from __future__ import annotations

import contextvars
import threading
from typing import Any, Optional

from ..utils.logger import get_logger

logger = get_logger("mirofish.llm_usage")

LLM_USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    user_id INTEGER,
    project_id TEXT,
    simulation_id TEXT,
    stage TEXT,
    model TEXT,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_llm_usage_created ON llm_usage (created_at);
CREATE INDEX IF NOT EXISTS idx_llm_usage_sim ON llm_usage (simulation_id);
CREATE INDEX IF NOT EXISTS idx_llm_usage_project ON llm_usage (project_id);
"""

# Tarifas conocidas en USD por 1.000.000 de tokens: (entrada, salida).
MODEL_PRICES_PER_MILLION: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "openai/gpt-6-luna": (0.10, 0.50),
    "gpt-4o-mini": (0.15, 0.60),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "deepseek/deepseek-chat": (0.27, 1.10),
    "deepseek-chat": (0.27, 1.10),
    "google/gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "anthropic/claude-sonnet-4": (3.00, 15.00),
    "claude-sonnet-4": (3.00, 15.00),
}

_usage_context: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    "mirofish_llm_usage_context", default=None
)
_write_lock = threading.Lock()


def set_usage_context(
    stage: Optional[str] = None,
    project_id: Optional[str] = None,
    simulation_id: Optional[str] = None,
    user_id: Optional[int] = None,
) -> None:
    """Actualiza el contexto de uso del hilo actual (solo pisa los campos dados)."""
    try:
        current = dict(_usage_context.get() or {})
        for key, value in (
            ("stage", stage),
            ("project_id", project_id),
            ("simulation_id", simulation_id),
            ("user_id", user_id),
        ):
            if value is not None:
                current[key] = value
        _usage_context.set(current)
    except Exception:  # pragma: no cover - defensivo
        logger.debug("No se pudo fijar el contexto de uso de LLM", exc_info=True)


def reset_usage_context() -> None:
    """Limpia el contexto (los hilos de Werkzeug se reutilizan entre requests)."""
    try:
        _usage_context.set({})
    except Exception:  # pragma: no cover
        pass


def get_usage_context() -> dict:
    return dict(_usage_context.get() or {})


def current_request_user_id() -> Optional[int]:
    """Id del usuario autenticado si estamos dentro de una request Flask."""
    try:
        from flask import g, has_request_context

        if has_request_context():
            user = getattr(g, "current_user", None)
            if user:
                return user.get("id")
    except Exception:
        pass
    return None


def _price_for(model: Optional[str]) -> Optional[tuple[float, float]]:
    if not model:
        return None
    name = str(model).strip().lower()
    if name in MODEL_PRICES_PER_MILLION:
        return MODEL_PRICES_PER_MILLION[name]
    # Variantes con sufijo de fecha o snapshot (p. ej. gpt-4o-mini-2024-07-18)
    best = None
    for key, price in MODEL_PRICES_PER_MILLION.items():
        if name.startswith(key) and (best is None or len(key) > len(best[0])):
            best = (key, price)
    return best[1] if best else None


def _usage_field(usage: Any, name: str) -> Any:
    if usage is None:
        return None
    if isinstance(usage, dict):
        return usage.get(name)
    value = getattr(usage, name, None)
    if value is None:
        extra = getattr(usage, "model_extra", None)
        if isinstance(extra, dict):
            value = extra.get(name)
    return value


def extract_usage(response: Any) -> tuple[int, int, int, Optional[float]]:
    """Devuelve (prompt, completion, total, costo_directo_o_None) de una respuesta."""
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    prompt = int(_usage_field(usage, "prompt_tokens") or 0)
    completion = int(_usage_field(usage, "completion_tokens") or 0)
    total = int(_usage_field(usage, "total_tokens") or (prompt + completion))
    direct_cost = _usage_field(usage, "cost")
    try:
        direct_cost = float(direct_cost) if direct_cost is not None else None
    except (TypeError, ValueError):
        direct_cost = None
    return prompt, completion, total, direct_cost


def estimate_cost_usd(
    model: Optional[str],
    prompt_tokens: int,
    completion_tokens: int,
    direct_cost: Optional[float] = None,
) -> float:
    if direct_cost is not None:
        return round(float(direct_cost), 8)
    price = _price_for(model)
    if not price:
        return 0.0
    return round((prompt_tokens * price[0] + completion_tokens * price[1]) / 1_000_000, 8)


def record_response(response: Any, model: Optional[str], stage: Optional[str] = None) -> None:
    """Registra el uso de una respuesta exitosa. Nunca lanza excepciones."""
    try:
        from . import auth_service as auth

        prompt, completion, total, direct_cost = extract_usage(response)
        if prompt == 0 and completion == 0 and total == 0 and direct_cost is None:
            return
        ctx = get_usage_context()
        user_id = ctx.get("user_id")
        if user_id is None:
            user_id = current_request_user_id()
        response_model = getattr(response, "model", None) or model
        cost = estimate_cost_usd(model or response_model, prompt, completion, direct_cost)
        with _write_lock:
            with auth._db() as conn:
                conn.execute(
                    """INSERT INTO llm_usage
                       (created_at, user_id, project_id, simulation_id, stage, model,
                        prompt_tokens, completion_tokens, total_tokens, estimated_cost_usd)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        auth._now(),
                        user_id,
                        ctx.get("project_id"),
                        ctx.get("simulation_id"),
                        stage or ctx.get("stage") or "other",
                        model or response_model,
                        prompt,
                        completion,
                        total,
                        cost,
                    ),
                )
    except Exception:
        logger.warning("No se pudo registrar el uso de LLM", exc_info=True)


COVERAGE_NOTE = (
    "Este medidor registra las llamadas a IA hechas por el backend: condensado del modo rápido, "
    "ontología, perfiles, configuración de la simulación, informe y chat con el informe. "
    "Las rondas de la simulación y las entrevistas corren en un proceso aparte (OASIS) que no "
    "informa tokens, así que su costo no está incluido."
)


def costs_summary(recent_limit: int = 30) -> dict:
    from . import auth_service as auth

    month = auth._month_prefix()
    with auth._db() as conn:
        totals = conn.execute(
            """SELECT
                 COALESCE(SUM(CASE WHEN substr(created_at, 1, 7) = ? THEN estimated_cost_usd END), 0) AS month_total,
                 COALESCE(SUM(estimated_cost_usd), 0) AS all_total,
                 COALESCE(SUM(total_tokens), 0) AS tokens,
                 COUNT(*) AS calls
               FROM llm_usage""",
            (month,),
        ).fetchone()
        stages = conn.execute(
            """SELECT COALESCE(stage, 'other') AS stage,
                      COUNT(*) AS calls,
                      COALESCE(SUM(total_tokens), 0) AS tokens,
                      COALESCE(SUM(estimated_cost_usd), 0) AS cost,
                      COALESCE(SUM(CASE WHEN substr(created_at, 1, 7) = ? THEN estimated_cost_usd END), 0) AS month_cost
               FROM llm_usage
               GROUP BY COALESCE(stage, 'other')
               ORDER BY cost DESC, calls DESC""",
            (month,),
        ).fetchall()
        runs = conn.execute(
            """SELECT COALESCE(u.simulation_id, u.project_id, 'sin-id') AS run_key,
                      MAX(u.simulation_id) AS simulation_id,
                      MAX(u.project_id) AS project_id,
                      MIN(u.created_at) AS started_at,
                      MAX(u.created_at) AS last_at,
                      MAX(u.user_id) AS user_id,
                      MAX(usr.email) AS user_email,
                      GROUP_CONCAT(DISTINCT COALESCE(u.stage, 'other')) AS stages,
                      COUNT(*) AS calls,
                      COALESCE(SUM(u.total_tokens), 0) AS tokens,
                      COALESCE(SUM(u.prompt_tokens), 0) AS prompt_tokens,
                      COALESCE(SUM(u.completion_tokens), 0) AS completion_tokens,
                      COALESCE(SUM(u.estimated_cost_usd), 0) AS cost
               FROM llm_usage u
               LEFT JOIN users usr ON usr.id = u.user_id
               GROUP BY COALESCE(u.simulation_id, u.project_id, 'sin-id')
               ORDER BY MAX(u.created_at) DESC
               LIMIT ?""",
            (int(recent_limit),),
        ).fetchall()

    return {
        "month": month,
        "month_total_usd": round(float(totals["month_total"]), 6),
        "all_time_total_usd": round(float(totals["all_total"]), 6),
        "total_tokens": int(totals["tokens"]),
        "total_calls": int(totals["calls"]),
        "by_stage": [
            {
                "stage": row["stage"],
                "calls": int(row["calls"]),
                "tokens": int(row["tokens"]),
                "cost_usd": round(float(row["cost"]), 6),
                "month_cost_usd": round(float(row["month_cost"]), 6),
            }
            for row in stages
        ],
        "recent_runs": [
            {
                "key": row["run_key"],
                "simulation_id": row["simulation_id"],
                "project_id": row["project_id"],
                "started_at": row["started_at"],
                "last_at": row["last_at"],
                "user_id": row["user_id"],
                "user_email": row["user_email"],
                "stages": sorted((row["stages"] or "").split(",")) if row["stages"] else [],
                "calls": int(row["calls"]),
                "tokens": int(row["tokens"]),
                "prompt_tokens": int(row["prompt_tokens"]),
                "completion_tokens": int(row["completion_tokens"]),
                "cost_usd": round(float(row["cost"]), 6),
            }
            for row in runs
        ],
        "coverage_note": COVERAGE_NOTE,
        "simulation_rounds_included": False,
    }
