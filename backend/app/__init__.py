"""
MiroFish Backend - Flask应用工厂
"""

import os
import warnings

# 抑制 multiprocessing resource_tracker 的警告（来自第三方库如 transformers）
# 需要在所有其他导入之前设置
warnings.filterwarnings("ignore", message=".*resource_tracker.*")

from flask import Flask, g, jsonify, request, send_from_directory
from flask_cors import CORS

from .config import Config
from .utils.logger import setup_logger, get_logger


DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,http://127.0.0.1:3000,https://mirofish-landing.vercel.app"
)

PUBLIC_API_PATHS = frozenset({
    '/api/auth/me',
    '/api/auth/login',
    '/api/auth/register',
    '/api/auth/activate',
    '/api/auth/logout',
    '/api/billing/paddle-webhook',
})

_DEFAULT_FRONTEND_DIST = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..', 'frontend', 'dist')
)


def _register_spa(app):
    """Sirve el frontend compilado (Vite) como SPA desde el mismo origen que la API."""
    dist_dir = os.path.abspath(os.environ.get('FRONTEND_DIST_DIR') or _DEFAULT_FRONTEND_DIST)

    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def spa(path):
        if path.startswith('api/') or path == 'api':
            return jsonify({"success": False, "error": "Not found"}), 404
        index_path = os.path.join(dist_dir, 'index.html')
        if not os.path.isfile(index_path):
            return jsonify({
                "success": False,
                "error": "Frontend no compilado. Ejecutá 'npm run build' en frontend/.",
            }), 404
        if path:
            candidate = os.path.abspath(os.path.join(dist_dir, path))
            if candidate.startswith(dist_dir + os.sep) and os.path.isfile(candidate):
                response = send_from_directory(dist_dir, path)
                if path.startswith('assets/'):
                    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
                return response
            if path.startswith('assets/'):
                return jsonify({"success": False, "error": "Not found"}), 404
        response = send_from_directory(dist_dir, 'index.html')
        response.headers['Cache-Control'] = 'no-cache'
        return response


def create_app(config_class=Config):
    """Flask应用工厂函数"""
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # 设置JSON编码：确保中文直接显示（而不是 \uXXXX 格式）
    # Flask >= 2.3 使用 app.json.ensure_ascii，旧版本使用 JSON_AS_ASCII 配置
    if hasattr(app, 'json') and hasattr(app.json, 'ensure_ascii'):
        app.json.ensure_ascii = False
    
    # 设置日志
    logger = setup_logger('mirofish')
    
    # 只在 reloader 子进程中打印启动信息（避免 debug 模式下打印两次）
    is_reloader_process = os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
    debug_mode = app.config.get('DEBUG', False)
    should_log_startup = not debug_mode or is_reloader_process
    
    if should_log_startup:
        logger.info("=" * 50)
        logger.info("MiroFish Backend 启动中...")
        logger.info("=" * 50)
    
    # CORS restringido a los orígenes configurados (con cookies de sesión)
    cors_origins = [
        o.strip()
        for o in os.environ.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
        if o.strip()
    ]
    CORS(app, resources={r"/api/*": {"origins": cors_origins}}, supports_credentials=True, expose_headers=["Content-Disposition"])

    # Autenticación: base SQLite persistente + bootstrap del admin gratis
    from .services import auth_service
    auth_service.get_secret_key()  # advierte en producción si falta AUTH_SECRET_KEY
    auth_service.init_db()
    try:
        auth_service.ensure_admin_from_env()
    except Exception as exc:  # no impedir el arranque por un error de bootstrap
        logger.error(f"No se pudo asegurar el usuario admin: {exc}")
    if auth_service.auth_disabled():
        logger.warning("AUTH_DISABLED=true: la API queda SIN autenticación. No usar en producción.")
    
    # 注册模拟进程清理函数（确保服务器关闭时终止所有模拟进程）
    from .services.simulation_runner import SimulationRunner
    SimulationRunner.register_cleanup()
    if should_log_startup:
        logger.info("已注册模拟进程清理函数")
    
    # 请求日志中间件
    @app.before_request
    def log_request():
        logger = get_logger('mirofish.request')
        logger.debug(f"请求: {request.method} {request.path}")
        # Nunca loguear cuerpos de auth/billing (contraseñas, datos de clientes)
        sensitive = request.path.startswith(('/api/auth', '/api/billing'))
        if not sensitive and request.content_type and 'json' in request.content_type:
            logger.debug(f"请求体: {request.get_json(silent=True)}")
    
    @app.before_request
    def reset_llm_usage_context():
        from .services.llm_usage import reset_usage_context
        reset_usage_context()
        return None

    @app.before_request
    def require_auth():
        path = request.path
        if request.method == 'OPTIONS' or not path.startswith('/api/'):
            return None
        if path in PUBLIC_API_PATHS:
            return None
        if auth_service.auth_disabled():
            g.current_user = None
            return None
        user = auth_service.load_session_user(request.cookies.get(auth_service.SESSION_COOKIE_NAME))
        if not user:
            return jsonify({"success": False, "error": "Unauthorized", "code": "unauthorized"}), 401
        if not auth_service.has_access(user):
            return jsonify({"success": False, "error": "Forbidden: suscripción inactiva", "code": "subscription_inactive"}), 403
        g.current_user = user
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        return response

    @app.after_request
    def log_response(response):
        logger = get_logger('mirofish.request')
        logger.debug(f"响应: {response.status_code}")
        return response
    
    # 注册蓝图
    from .api import graph_bp, simulation_bp, report_bp, auth_bp, billing_bp
    app.register_blueprint(graph_bp, url_prefix='/api/graph')
    app.register_blueprint(simulation_bp, url_prefix='/api/simulation')
    app.register_blueprint(report_bp, url_prefix='/api/report')
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(billing_bp, url_prefix='/api/billing')
    
    # 健康检查
    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'MiroFish Backend'}

    _register_spa(app)
    
    if should_log_startup:
        logger.info("MiroFish Backend 启动完成")
    
    return app

