"""
Endpoints de facturación: /api/billing/*
"""

from __future__ import annotations

import json

from flask import jsonify, request

from . import billing_bp
from ..services import paddle_service as paddle
from ..utils.logger import get_logger

logger = get_logger("mirofish.api.billing")


@billing_bp.route("/paddle-webhook", methods=["POST"])
def paddle_webhook():
    secret = paddle.webhook_secret()
    if not secret:
        logger.error("Webhook de Paddle recibido pero PADDLE_WEBHOOK_SECRET no está configurado")
        return jsonify({"success": False, "error": "Webhook no configurado"}), 503

    raw_body = request.get_data(cache=True)
    try:
        paddle.verify_signature(raw_body, request.headers.get("Paddle-Signature"), secret)
    except paddle.SignatureError as exc:
        logger.warning("Webhook de Paddle rechazado: %s", exc)
        return jsonify({"success": False, "error": "Firma inválida"}), 401

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"success": False, "error": "JSON inválido"}), 400
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON inválido"}), 400

    try:
        result = paddle.handle_event(payload)
    except Exception:
        logger.exception("Error procesando webhook de Paddle %s", payload.get("event_type"))
        return jsonify({"success": False, "error": "Error interno"}), 500

    return jsonify({"success": True, **result}), 200
