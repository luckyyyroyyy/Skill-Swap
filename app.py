import os
import sys
import socket
import logging
from flask import Flask, send_from_directory, make_response, jsonify, request
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv
from sqlalchemy import inspect, text
from werkzeug.middleware.proxy_fix import ProxyFix

# Load environment variables BEFORE importing config
load_dotenv()

from extensions import db, login_manager, migrate, mail, cache
from flask_socketio import SocketIO, join_room  # noqa: F401
from flask_login import current_user
from config import config

# Configure logging (stdout always; file log when writable)
_log_handlers = [logging.StreamHandler()]
try:
    _log_handlers.append(logging.FileHandler("skillswap.log"))
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=_log_handlers,
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Load configuration based on environment
env = os.getenv("FLASK_ENV", "development")
cfg = config.get(env, config["default"])
app.config.from_object(cfg)
if hasattr(cfg, "init_app"):
    cfg.init_app(app)

# Respect reverse-proxy headers (Render / Nginx HTTPS + real client IP)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

# Limit file uploads to 2MB and guarantee upload folders exist
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
for _folder in (
    os.path.join(app.root_path, "static", "profile_pics"),
    os.path.join(app.root_path, "static", "portfolio_pics"),
):
    os.makedirs(_folder, exist_ok=True)

db.init_app(app)
migrate.init_app(app, db, render_as_batch=True)
mail.init_app(app)
login_manager.init_app(app)
login_manager.login_view = "auth.login"
cache.init_app(app)

# CSRF Protection
csrf = CSRFProtect(app)

# Rate Limiter
from extensions import limiter, socketio  # noqa: E402

limiter.init_app(app)

# SocketIO (supports Redis message_queue for multi-instance load balancing)
_cors_raw = os.getenv("CORS_ALLOWED_ORIGINS", "*").strip()
_cors_origins = (
    "*"
    if _cors_raw == "*"
    else [origin.strip() for origin in _cors_raw.split(",") if origin.strip()]
)
_sio_kwargs = {"cors_allowed_origins": _cors_origins}
if app.config.get("SOCKETIO_MESSAGE_QUEUE"):
    _sio_kwargs["message_queue"] = app.config["SOCKETIO_MESSAGE_QUEUE"]
socketio.init_app(app, **_sio_kwargs)

# Import models and routes AFTER initializing app
import models  # noqa: E402, F401
import events  # noqa: E402, F401
from routes import main_bp, auth_bp, user_bp, swap_bp, chat_bp, adv_bp  # noqa: E402

app.register_blueprint(main_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(user_bp)
app.register_blueprint(swap_bp)
app.register_blueprint(chat_bp)
app.register_blueprint(adv_bp)


# ----------------------------
# HEALTHCHECK & SECURITY HEADERS
# ----------------------------
@app.route("/health")
@limiter.exempt
def healthcheck():
    """Lightweight liveness/readiness endpoint for load balancers & cache monitoring."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({
            "status": "ok",
            "database": "ok",
            "cache": app.config.get("CACHE_TYPE", "SimpleCache"),
            "pubsub": "redis" if app.config.get("SOCKETIO_MESSAGE_QUEUE") else "local",
            "instance": os.getenv("RENDER_INSTANCE_ID", socket.gethostname()),
            "worker_pid": os.getpid(),
        }), 200
    except Exception as e:
        logger.error(f"Healthcheck database failure: {e}")
        return jsonify({"status": "error", "database": "unavailable"}), 503


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "public, max-age=86400")
    elif request.path == "/sw.js":
        response.headers["Cache-Control"] = "no-cache"
    return response


# ----------------------------
# PWA ROOT ENDPOINTS (Service Worker & Manifest)
# ----------------------------
@app.route("/sw.js")
def service_worker():
    response = make_response(send_from_directory("static", "sw.js"))
    response.headers["Content-Type"] = "application/javascript"
    response.headers["Service-Worker-Allowed"] = "/"
    return response


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json")


from models import ChatMessage, SwapRequest, Badge, utc_now  # noqa: E402

# ----------------------------
# DATABASE INITIALIZATION (Safe with `flask db upgrade` on fresh Postgres)
# ----------------------------
_is_db_cli = len(sys.argv) > 1 and sys.argv[1] in ("db", "migrate", "upgrade")
_db_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")

with app.app_context():
    if _db_uri.startswith("sqlite") and not _is_db_cli:
        db.create_all()

    try:
        inspector = inspect(db.engine)
        if inspector.has_table("badge"):
            from seed import seed_badges

            seed_badges()
    except Exception as e:
        logger.warning(f"Badge seeding skipped: {e}")


# ----------------------------
# UNREAD COUNT CONTEXT
# ----------------------------
@app.context_processor
def inject_unread_count():
    if current_user.is_authenticated:
        unread_count = (
            ChatMessage.query.join(SwapRequest)
            .filter(
                ChatMessage.sender_id != current_user.id,
                ChatMessage.is_read == False,
                (SwapRequest.sender_id == current_user.id)
                | (SwapRequest.receiver_id == current_user.id),
            )
            .count()
        )
    else:
        unread_count = 0

    return dict(unread_count=unread_count)


# ----------------------------
# SOCKET.IO EVENTS
# ----------------------------
@socketio.on("join_room")
def handle_join_room(room):
    join_room(str(room))


@socketio.on("send_message")
def handle_send_message(data):
    if not current_user.is_authenticated:
        return

    message = ChatMessage(
        swap_id=data["swap_id"],
        sender_id=current_user.id,
        message=data["message"],
        created_at=utc_now(),
        is_read=False,
    )

    db.session.add(message)
    db.session.commit()

    socketio.emit(
        "receive_message",
        {"message": data["message"], "sender_id": current_user.id},
        room=str(data["swap_id"]),
    )


if __name__ == "__main__":
    is_dev = os.getenv("FLASK_ENV", "development") != "production"
    socketio.run(app, debug=is_dev, allow_unsafe_werkzeug=is_dev)
