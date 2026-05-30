import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, Response, jsonify, redirect, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash


db = SQLAlchemy()
UTC = timezone.utc


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.Text, nullable=False)
    role = db.Column(db.String(20), nullable=False, default="admin")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    last_login_at = db.Column(db.DateTime(timezone=True))


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    user_email = db.Column(db.String(120), nullable=False)
    action = db.Column(db.String(180), nullable=False)
    ip_address = db.Column(db.String(45), nullable=False)
    user_agent = db.Column(db.Text)
    success = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True)

    user = db.relationship("User")


class NetworkDevice(db.Model):
    __tablename__ = "network_devices"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    device_type = db.Column(db.String(40), nullable=False, default="unknown")
    ip_address = db.Column(db.String(45), nullable=False, unique=True, index=True)
    mac_address = db.Column(db.String(40))
    vendor = db.Column(db.String(120))
    status = db.Column(db.String(20), nullable=False, default="unknown")
    open_ports = db.Column(db.JSON, nullable=False, default=list)
    last_seen_at = db.Column(db.DateTime(timezone=True), index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


class DeviceLog(db.Model):
    __tablename__ = "device_logs"

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey("network_devices.id"), nullable=True)
    ip_address = db.Column(db.String(45), nullable=False, index=True)
    event = db.Column(db.String(180), nullable=False)
    severity = db.Column(db.String(20), nullable=False, default="info")
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True)

    device = db.relationship("NetworkDevice")


FAILED_LOGINS = {}


def create_app():
    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    database_url = os.environ.get("DATABASE_URL", "postgresql://postgres:group5@localhost:5432/watchmewhip")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("FLASK_ENV") == "production" or bool(os.environ.get("RAILWAY_ENVIRONMENT"))
    )
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=int(os.environ.get("SESSION_MINUTES", "30")))
    app.config["MAX_CONTENT_LENGTH"] = 128 * 1024

    db.init_app(app)
    register_routes(app)
    register_cli(app)

    with app.app_context():
        db.create_all()
        seed_default_admin()

    return app


def now_iso(value):
    if not value:
        return None
    return value.astimezone(UTC).isoformat()


def get_real_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()


def log_activity(action, user=None, success=True):
    email = user.email if user else session.get("user_email", "anonymous")
    entry = ActivityLog(
        user_id=user.id if user else session.get("user_id"),
        user_email=email,
        action=action[:180],
        ip_address=get_real_ip(),
        user_agent=request.headers.get("User-Agent", "")[:500],
        success=success,
    )
    db.session.add(entry)
    db.session.commit()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"message": "Authentication required"}), 401
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"message": "Authentication required"}), 401
        if session.get("role") != "admin":
            return jsonify({"message": "Admin role required"}), 403
        return view(*args, **kwargs)

    return wrapped


def agent_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        expected = os.environ.get("AGENT_TOKEN")
        received = request.headers.get("X-Agent-Token", "")
        if not expected or not hmac.compare_digest(expected, received):
            return jsonify({"message": "Invalid agent token"}), 403
        return view(*args, **kwargs)

    return wrapped


def rate_limited(ip_address):
    window = datetime.now(UTC) - timedelta(minutes=10)
    attempts = [stamp for stamp in FAILED_LOGINS.get(ip_address, []) if stamp > window]
    FAILED_LOGINS[ip_address] = attempts
    return len(attempts) >= 5


def seed_default_admin():
    admin_email = os.environ.get("ADMIN_EMAIL")
    admin_password = os.environ.get("ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        return
    user = User.query.filter(func.lower(User.email) == admin_email.lower()).first()
    if user:
        return
    db.session.add(
        User(
            email=admin_email.lower(),
            password_hash=generate_password_hash(admin_password, method="pbkdf2:sha256", salt_length=16),
            role="admin",
        )
    )
    db.session.commit()


def register_cli(app):
    @app.cli.command("create-admin")
    def create_admin_command():
        email = os.environ.get("ADMIN_EMAIL")
        password = os.environ.get("ADMIN_PASSWORD")
        if not email or not password:
            raise SystemExit("Set ADMIN_EMAIL and ADMIN_PASSWORD first.")
        existing = User.query.filter(func.lower(User.email) == email.lower()).first()
        if existing:
            existing.password_hash = generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)
            existing.role = "admin"
            existing.is_active = True
        else:
            db.session.add(
                User(
                    email=email.lower(),
                    password_hash=generate_password_hash(password, method="pbkdf2:sha256", salt_length=16),
                    role="admin",
                )
            )
        db.session.commit()
        print(f"Admin account ready: {email.lower()}")


def serialize_device(device):
    return {
        "id": device.id,
        "name": device.name,
        "type": device.device_type,
        "ip": device.ip_address,
        "mac": device.mac_address,
        "vendor": device.vendor,
        "status": device.status,
        "openPorts": device.open_ports or [],
        "lastSeen": now_iso(device.last_seen_at),
    }


def register_routes(app):
    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        return response

    @app.get("/")
    def home():
        return render_template("index.html", cctv_stream_url=os.environ.get("CCTV_STREAM_URL", ""))

    @app.get("/api/auth/session")
    def auth_session():
        if not session.get("user_id"):
            return jsonify({"authenticated": False})
        return jsonify({"authenticated": True, "email": session["user_email"], "role": session["role"]})

    @app.post("/api/auth/login")
    def api_auth_login():
        data = request.get_json(silent=True) or {}
        email = (data.get("user") or "").strip().lower()
        password = data.get("password") or ""
        ip_address = get_real_ip()

        if rate_limited(ip_address):
            log_activity(f"Blocked login after too many attempts for {email or 'blank user'}", success=False)
            return jsonify({"message": "Too many failed attempts. Try again later."}), 429

        user = User.query.filter(func.lower(User.email) == email).first()
        if not user or not user.is_active or not check_password_hash(user.password_hash, password):
            FAILED_LOGINS.setdefault(ip_address, []).append(datetime.now(UTC))
            log_activity(f"Failed admin login for {email or 'blank user'}", success=False)
            return jsonify({"message": "Invalid credentials"}), 401

        session.clear()
        session.permanent = True
        session["user_id"] = user.id
        session["user_email"] = user.email
        session["role"] = user.role
        user.last_login_at = datetime.now(UTC)
        FAILED_LOGINS.pop(ip_address, None)
        db.session.commit()
        log_activity("Logged in", user=user)
        return jsonify({"status": "success", "user": {"email": user.email, "role": user.role}})

    @app.post("/api/auth/logout")
    @login_required
    def api_auth_logout():
        log_activity("Logged out")
        session.clear()
        return jsonify({"status": "success"})

    @app.post("/api/auth/track_action")
    @login_required
    def api_track_action():
        data = request.get_json(silent=True) or {}
        action = (data.get("action") or "Dashboard action").strip()
        log_activity(action)
        return jsonify({"status": "success"})

    @app.get("/api/logs")
    @admin_required
    def api_get_logs():
        logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(250).all()
        return jsonify(
            [
                {
                    "user": log.user_email,
                    "time": now_iso(log.created_at),
                    "ip": log.ip_address,
                    "action": log.action,
                    "success": log.success,
                }
                for log in logs
            ]
        )

    @app.get("/api/devices")
    @admin_required
    def api_get_devices():
        devices = NetworkDevice.query.order_by(NetworkDevice.device_type, NetworkDevice.ip_address).all()
        return jsonify([serialize_device(device) for device in devices])

    @app.get("/api/device-logs")
    @admin_required
    def api_get_device_logs():
        logs = DeviceLog.query.order_by(DeviceLog.created_at.desc()).limit(250).all()
        return jsonify(
            [
                {
                    "device": log.device.name if log.device else log.ip_address,
                    "ip": log.ip_address,
                    "event": log.event,
                    "severity": log.severity,
                    "details": log.details,
                    "time": now_iso(log.created_at),
                }
                for log in logs
            ]
        )

    @app.get("/api/stream/verify")
    @login_required
    def verify_stream_access():
        return jsonify({"status": "allowed", "streamConfigured": bool(os.environ.get("CCTV_STREAM_URL"))})

    @app.get("/stream/cctv")
    @login_required
    def cctv_stream():
        stream_url = os.environ.get("CCTV_STREAM_URL")
        if not stream_url:
            return Response("CCTV_STREAM_URL is not configured.", status=404)
        return redirect(stream_url, code=302)

    @app.post("/api/agent/ingest")
    @agent_required
    def api_agent_ingest():
        data = request.get_json(silent=True) or {}
        devices = data.get("devices", [])
        events = data.get("events", [])
        now = datetime.now(UTC)

        indexed = {}
        for item in devices:
            ip_address = (item.get("ip") or "").strip()
            if not ip_address:
                continue
            device = NetworkDevice.query.filter_by(ip_address=ip_address).first()
            if not device:
                device = NetworkDevice(ip_address=ip_address, name=item.get("name") or ip_address)
                db.session.add(device)
            device.name = (item.get("name") or device.name or ip_address)[:120]
            device.device_type = (item.get("type") or device.device_type or "unknown")[:40]
            device.mac_address = (item.get("mac") or "")[:40] or None
            device.vendor = (item.get("vendor") or "")[:120] or None
            device.status = (item.get("status") or "online")[:20]
            device.open_ports = item.get("open_ports") or []
            device.last_seen_at = now if device.status == "online" else device.last_seen_at
            indexed[ip_address] = device

        db.session.flush()

        for event in events:
            ip_address = (event.get("ip") or "").strip()
            if not ip_address:
                continue
            db.session.add(
                DeviceLog(
                    device=indexed.get(ip_address) or NetworkDevice.query.filter_by(ip_address=ip_address).first(),
                    ip_address=ip_address,
                    event=(event.get("event") or "Device event")[:180],
                    severity=(event.get("severity") or "info")[:20],
                    details=event.get("details") or {},
                )
            )

        db.session.commit()
        return jsonify({"status": "accepted", "devices": len(devices), "events": len(events)})


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
