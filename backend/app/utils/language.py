"""
Detección del idioma de salida para los prompts del backend (Ensayia).

Reglas:
- Si se pasa un idioma explícito ("language": es/en/zh), se respeta.
- Si el texto del escenario (simulation_requirement, documento, pregunta) tiene
  caracteres CJK, el idioma es chino.
- Si el texto está claramente en inglés, el idioma es inglés.
- Si está en español, o no se puede determinar, el idioma por defecto es español.
- Si no hay texto, se usa Accept-Language (normalizando "es-UY" -> "es") y, si
  tampoco ayuda, español.
"""

import re
from typing import Iterable, Optional

SUPPORTED_LANGUAGES = ("es", "en", "zh")
DEFAULT_LANGUAGE = "es"

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD_RE = re.compile(r"[a-záéíóúüñàèìòùâêîôûç]+", re.IGNORECASE)

_SPANISH_WORDS = {
    "el", "la", "los", "las", "de", "del", "que", "qué", "y", "en", "un", "una",
    "unos", "unas", "por", "para", "con", "como", "cómo", "es", "son", "su", "sus",
    "se", "al", "lo", "más", "pero", "si", "sí", "no", "este", "esta", "estos",
    "estas", "sobre", "entre", "cuando", "cuándo", "también", "hay", "muy",
    "desde", "hasta", "porque", "donde", "dónde", "cuál", "cuáles", "precio",
    "clientes", "producto", "empresa", "mercado", "usuarios", "personas",
    "cómo", "será", "sería", "puede", "pueden", "tiene", "tienen", "qué",
}
_ENGLISH_WORDS = {
    "the", "and", "of", "to", "in", "is", "for", "on", "with", "that", "this",
    "what", "how", "are", "from", "will", "would", "about", "their", "they",
    "have", "has", "be", "as", "at", "by", "an", "or", "it", "its", "which",
    "who", "can", "should", "customers", "price", "market", "product", "if",
    "was", "were", "been", "do", "does", "not", "but", "we", "you", "our",
}

LANGUAGE_NAMES = {
    "es": "Spanish (español)",
    "en": "English",
    "zh": "Chinese (中文)",
}

_DIRECTIVES = {
    "es": (
        "LANGUAGE REQUIREMENT / REQUISITO DE IDIOMA (MANDATORY):\n"
        "Write ALL output strictly in natural Spanish (español natural): every title, "
        "subtitle, summary, section heading, editorial quote, conclusion and answer.\n"
        "Redactá TODO el contenido estrictamente en español natural: títulos, subtítulos, "
        "resúmenes, encabezados, citas editoriales, conclusiones y respuestas.\n"
        "The instructions above may be written in Chinese; that does NOT change the output "
        "language. Do NOT write in Chinese. Está PROHIBIDO responder en chino: el escenario "
        "no está en chino. If source material or quotes are in another language, translate "
        "them into Spanish (keep proper names as they are).\n"
        "JSON keys and fixed enum values required by the instructions stay unchanged; only "
        "natural-language text must be in Spanish."
    ),
    "en": (
        "LANGUAGE REQUIREMENT (MANDATORY):\n"
        "Write ALL output strictly in natural English: every title, subtitle, summary, "
        "section heading, editorial quote, conclusion and answer.\n"
        "The instructions above may be written in Chinese; that does NOT change the output "
        "language. Do NOT write in Chinese. If source material or quotes are in another "
        "language, translate them into English (keep proper names as they are).\n"
        "JSON keys and fixed enum values required by the instructions stay unchanged; only "
        "natural-language text must be in English."
    ),
    "zh": "请使用中文回答。所有标题、摘要、引用和结论都应使用中文。",
}


def normalize_language(value: Optional[str]) -> Optional[str]:
    """'es-UY,es;q=0.9' -> 'es'. Devuelve None si no es un idioma soportado."""
    if not value or not isinstance(value, str):
        return None
    token = value.strip().lower().replace("_", "-")
    token = token.split(",")[0].split(";")[0].strip()
    primary = token.split("-")[0]
    if primary in ("cn", "zh"):
        return "zh"
    if primary in SUPPORTED_LANGUAGES:
        return primary
    return None


def _request_hints():
    """(language explícito del body/query, Accept-Language) si hay request Flask."""
    try:
        from flask import has_request_context, request
    except Exception:  # pragma: no cover
        return None, None
    if not has_request_context():
        return None, None
    explicit = None
    try:
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            explicit = body.get("language")
    except Exception:
        explicit = None
    if not explicit:
        explicit = request.args.get("language") if request.args else None
    return explicit, request.headers.get("Accept-Language")


def detect_content_language(
    *texts: Optional[str],
    explicit: Optional[str] = None,
    accept_language: Optional[str] = None,
    use_request: bool = True,
) -> str:
    """Detecta el idioma de salida ('es', 'en' o 'zh'). Por defecto 'es'."""
    req_explicit, req_accept = (None, None)
    if use_request:
        req_explicit, req_accept = _request_hints()

    explicit_norm = normalize_language(explicit) or normalize_language(req_explicit)
    if explicit_norm:
        return explicit_norm

    sample = "\n".join(t for t in texts if isinstance(t, str) and t.strip())
    if sample:
        cjk = len(_CJK_RE.findall(sample))
        words = [w.lower() for w in _WORD_RE.findall(sample)]
        latin_letters = sum(len(w) for w in words)
        if cjk and cjk >= 0.15 * max(cjk + latin_letters, 1):
            return "zh"
        es = sum(1 for w in words if w in _SPANISH_WORDS)
        en = sum(1 for w in words if w in _ENGLISH_WORDS)
        if re.search(r"[áéíóúñ¿¡]", sample.lower()):
            es += 2
        if es > en and es > 0:
            return "es"
        if en > es and en >= 2:
            return "en"
        if es > 0:
            return "es"
        if cjk:
            return "zh"
        # Texto latino sin señales claras: mirar cabecera, si no español.
        header = normalize_language(accept_language) or normalize_language(req_accept)
        return header or DEFAULT_LANGUAGE

    header = normalize_language(accept_language) or normalize_language(req_accept)
    return header or DEFAULT_LANGUAGE


def language_directive(language: Optional[str]) -> str:
    lang = normalize_language(language) or DEFAULT_LANGUAGE
    return _DIRECTIVES[lang]


def apply_language_directive(prompt: str, language: Optional[str]) -> str:
    """Pone la directiva de idioma al principio y al final del prompt."""
    directive = language_directive(language)
    return f"{directive}\n\n{prompt}\n\n{directive}"


def pick(language: Optional[str], es: str, en: str, zh: str) -> str:
    """Elige una variante de texto fijo según el idioma."""
    lang = normalize_language(language) or DEFAULT_LANGUAGE
    return {"es": es, "en": en, "zh": zh}[lang]
