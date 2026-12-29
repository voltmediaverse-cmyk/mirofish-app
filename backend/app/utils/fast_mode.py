"""
Modo rápido: condensa documentos largos antes de generar la ontología y el grafo.

Si el texto combinado supera FAST_MODE_THRESHOLD caracteres, se le pide al LLM
configurado (vía LLMClient, que respeta la compatibilidad de modelos) un resumen
Markdown estructurado y conciso que conserve entidades, cifras, actores y
condiciones clave. Ante cualquier fallo se devuelve el texto original.
"""

from typing import Optional

from .logger import get_logger

logger = get_logger('mirofish.fast_mode')

FAST_MODE_THRESHOLD = 6000
# Límite de entrada al LLM para no exceder la ventana de contexto con documentos enormes
FAST_MODE_MAX_INPUT_CHARS = 120_000
FAST_MODE_MIN_SUMMARY_CHARS = 300

_SYSTEM_PROMPT = (
    "Sos un analista que condensa documentos para una simulación de audiencias. "
    "Devolvé únicamente Markdown estructurado y conciso, sin comentarios adicionales."
)


def parse_bool(value) -> bool:
    """Interpreta 'true'/'false' (y variantes) enviados desde un formulario."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "1", "yes", "on", "si", "sí"}


def condense_text(text: str, simulation_requirement: str = "", llm_client=None) -> Optional[str]:
    """
    Devuelve un Markdown condensado (~2.500–3.500 caracteres) o None si falla.
    """
    source = text
    if len(source) > FAST_MODE_MAX_INPUT_CHARS:
        source = source[:FAST_MODE_MAX_INPUT_CHARS]

    user_prompt = (
        "Condensá el siguiente documento a un Markdown estructurado de entre 2.500 y 3.500 "
        "caracteres. Conservá todas las entidades (personas, organizaciones, productos, lugares), "
        "cifras, precios, fechas, actores, relaciones y condiciones clave. Usá títulos y listas. "
        "Mantené el idioma original del documento. No inventes datos.\n\n"
    )
    if simulation_requirement:
        user_prompt += f"Pregunta o escenario de la simulación (priorizá lo relevante para esto):\n{simulation_requirement}\n\n"
    user_prompt += f"Documento:\n{source}"

    try:
        if llm_client is None:
            from .llm_client import LLMClient
            llm_client = LLMClient()
        summary = llm_client.chat(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=4096,
        )
    except Exception as exc:
        logger.warning("Modo rápido: falló el resumen, se usa el texto original (%s)", type(exc).__name__)
        return None

    summary = (summary or "").strip()
    if len(summary) < FAST_MODE_MIN_SUMMARY_CHARS or len(summary) >= len(text):
        logger.warning("Modo rápido: resumen inutilizable (%d caracteres), se usa el texto original", len(summary))
        return None
    return summary


def maybe_condense(text: str, fast_mode: bool, simulation_requirement: str = "", llm_client=None) -> tuple[str, bool]:
    """
    Aplica el modo rápido si corresponde.

    Returns:
        (texto_resultante, se_condenso)
    """
    if not fast_mode or len(text) <= FAST_MODE_THRESHOLD:
        return text, False
    summary = condense_text(text, simulation_requirement, llm_client)
    if not summary:
        return text, False
    return summary, True
