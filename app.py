"""FitNetics Flask backend: auth, multi-device sync, global+Indian nutrition search, recipe builder & analytics."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import random
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import requests
from flask import Flask, Response, g, jsonify, render_template, request, send_from_directory

import db

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv_file() -> None:
    """Load simple KEY=VALUE lines from .env if present."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv_file()
db.init_db()

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.config["JSON_SORT_KEYS"] = False
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB cap

_AUTH_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
AUTH_RATE_WINDOW_SEC = 300
AUTH_RATE_MAX_ATTEMPTS = 20
SESSION_TTL_DAYS = 30
APP_VERSION = "5.1.0"
APP_BUILD = 20
GITHUB_RELEASE_API = "https://api.github.com/repos/rokan27/aurafit/releases/latest"

ROLE_HIERARCHY = {
    "user": 0,
    "support": 1,
    "admin": 2,
    "super_admin": 3,
}


def get_client_ip() -> str:
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "unknown").split(",")[0].strip()


def validate_safe_image_data_url(raw: Any, max_len: int = 420_000) -> str:
    """Allow only bounded PNG/JPEG/WebP data URLs to prevent SVG/script XSS payloads."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if len(s) > max_len:
        return ""
    if re.match(r"^data:image/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+$", s, re.IGNORECASE):
        return s
    return ""


def get_app_setting(conn: Any, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value_json"])
    except ValueError:
        return default

DEFAULT_PREFERENCES: dict[str, Any] = {
    "theme_mode": "system",
    "color_palette": "sage",
    "logo_style": "sage",
    "logo_mode": "auto",
    "sidebar_collapsed": False,
    "compact_mode": False,
    "show_equation_bar": True,
    "show_favorites_strip": True,
    "show_hero_deck": True,
    "show_vibe_strip": True,
    "show_tools_grid": True,
    "unit_system": "metric",
    "calorie_display": "remaining",
    "macro_display_mode": "grams",
    "fasting_enabled": True,
    "hydration_reminders": False,
    "online_search_enabled": True,
    "show_verification_badges": True,
}


def normalize_preferences(raw: Any) -> dict[str, Any]:
    """Parse and sanitize persisted UI & nutrition preferences safely."""
    parsed: dict[str, Any] = {}
    if isinstance(raw, dict):
        parsed = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                parsed = obj
        except ValueError:
            parsed = {}
    out = dict(DEFAULT_PREFERENCES)
    if parsed.get("theme_mode") in ("light", "dark", "system"):
        out["theme_mode"] = parsed["theme_mode"]
    if parsed.get("color_palette") in ("paper", "cream", "oled", "sage"):
        out["color_palette"] = parsed["color_palette"]
    if parsed.get("logo_style") in ("sage", "paper", "cream", "oled"):
        out["logo_style"] = parsed["logo_style"]
    if parsed.get("logo_mode") in ("auto", "light", "dark"):
        out["logo_mode"] = parsed["logo_mode"]
    if parsed.get("unit_system") in ("metric", "imperial"):
        out["unit_system"] = parsed["unit_system"]
    if parsed.get("calorie_display") in ("remaining", "consumed"):
        out["calorie_display"] = parsed["calorie_display"]
    if parsed.get("macro_display_mode") in ("grams", "percent"):
        out["macro_display_mode"] = parsed["macro_display_mode"]
    for bkey in (
        "sidebar_collapsed",
        "compact_mode",
        "show_equation_bar",
        "show_favorites_strip",
        "show_hero_deck",
        "show_vibe_strip",
        "show_tools_grid",
        "fasting_enabled",
        "hydration_reminders",
        "online_search_enabled",
        "show_verification_badges",
    ):
        if bkey in parsed:
            out[bkey] = bool(parsed[bkey])
    return out


def check_auth_rate_limit(scope: str) -> bool:
    """Return True if client IP is allowed, False when rate-limited."""
    import time

    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "unknown").split(",")[0].strip()
    key = f"{scope}:{ip}"
    now = time.monotonic()
    bucket = _AUTH_RATE_BUCKETS[key]
    while bucket and (now - bucket[0]) > AUTH_RATE_WINDOW_SEC:
        bucket.popleft()
    if len(bucket) >= AUTH_RATE_MAX_ATTEMPTS:
        return False
    bucket.append(now)
    return True


def clamp_float(val: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return max(low, min(high, num))


def safe_csv_cell(val: Any) -> Any:
    """Prevent spreadsheet formula injection in exported CSV cells."""
    if isinstance(val, str) and val.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + val
    return val


@app.after_request
def add_security_headers(resp: Response) -> Response:
    """Apply hardened HTTP security headers across HTML and API responses."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), bluetooth=(self), geolocation=()")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self' https://fonts.googleapis.com https://fonts.gstatic.com; "
        "object-src 'none'; frame-ancestors 'none'; "
        "img-src 'self' data: blob:; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "connect-src 'self' https://api.nal.usda.gov https://world.openfoodfacts.org https://in.openfoodfacts.org https://api.github.com;",
    )
    if request.path.startswith("/api/") or request.path.startswith("/admin"):
        resp.headers["Cache-Control"] = "no-store, private"
    return resp


@app.errorhandler(413)
def handle_payload_too_large(_err: Any) -> Any:
    return jsonify({"error": "Request payload exceeds 8 MB limit"}), 413


@app.errorhandler(500)
def handle_server_error(_err: Any) -> Any:
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error"}), 500
    return "Internal server error", 500


def get_bearer_token() -> str | None:
    """Extract bearer token strictly from Authorization header (never URL query)."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def require_auth(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect API routes, enforce active status, MFA session check, 30-day session TTL & heartbeat."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        token = get_bearer_token()
        if not token:
            return jsonify({"error": "Authentication required"}), 401
        with db.get_conn() as conn:
            row = conn.execute(
                """
                SELECT s.token, s.user_id, s.device_name, s.platform, s.mfa_verified, s.created_at,
                       u.email, u.name, u.is_admin, u.role, u.is_guest,
                       u.account_status, u.email_verified, u.mfa_enabled
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if not row:
                return jsonify({"error": "Invalid or expired session"}), 401
            if row["account_status"] == "suspended":
                return jsonify({"error": "Account suspended by administrator"}), 403
            if row["account_status"] not in ("active",):
                return jsonify({"error": "Account inactive"}), 403
            if row["mfa_enabled"] and not row["mfa_verified"]:
                return jsonify({"error": "Multi-factor verification required", "mfa_required": True}), 403
            try:
                created_dt = datetime.fromisoformat(row["created_at"])
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=timezone.utc)
                max_age = timedelta(hours=24) if row["is_guest"] else timedelta(days=SESSION_TTL_DAYS)
                if (datetime.now(timezone.utc) - created_dt) > max_age:
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    conn.commit()
                    return jsonify({"error": "Session expired; please sign in again"}), 401
            except ValueError:
                pass
            now_iso = db.utc_now_iso()
            conn.execute(
                "UPDATE sessions SET last_seen = ? WHERE token = ?",
                (now_iso, token),
            )
            conn.execute(
                "UPDATE users SET last_active_at = ? WHERE id = ?",
                (now_iso, row["user_id"]),
            )
            conn.commit()
        user_dict = dict(row)
        if user_dict.get("is_admin") and user_dict.get("role", "user") == "user":
            user_dict["role"] = "super_admin"
        g.user = user_dict
        return fn(*args, **kwargs)

    return wrapper


def require_roles(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Server-side Role-Based Access Control enforcement decorator."""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(fn)
        @require_auth
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if g.user.get("is_guest"):
                return jsonify({"error": "Admin/support roles are not available to guest sessions"}), 403
            role = g.user.get("role") or ("super_admin" if g.user.get("is_admin") else "user")
            if role not in allowed_roles:
                return jsonify({"error": f"Insufficient permissions ({role})"}), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_admin(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect standard admin endpoints (admin + super_admin)."""
    return require_roles("admin", "super_admin")(fn)


def detect_platform(user_agent: str, explicit_platform: str | None) -> str:
    """Infer client platform label for multi-device sync UI."""
    if explicit_platform in ("web", "android", "desktop"):
        return explicit_platform
    ua = user_agent.lower()
    if "electron" in ua or "aurafit-desktop" in ua or "fitnetics-desktop" in ua:
        return "desktop"
    if "android" in ua or "mobile" in ua:
        return "android"
    return "web"


def sanitize_profile(row: dict[str, Any]) -> dict[str, Any]:
    """Return clean profile dictionary with normalized BMI, dietary personalization & preferences."""
    allowed_fields = (
        "user_id", "age", "gender", "height_cm", "weight_kg", "target_weight_kg",
        "activity_level", "goal", "daily_calories", "protein_g", "carbs_g", "fat_g",
        "water_ml_target", "steps_target", "fasting_start_iso", "fasting_goal_hours",
        "onboarding_completed", "avatar_data", "dietary_preference", "allergies",
        "consent_analytics", "consent_notifications", "updated_at",
    )
    result = {k: row.get(k) for k in allowed_fields if k in row}
    prefs = normalize_preferences(row.get("preferences_json", "{}"))
    result["preferences"] = prefs
    result["units"] = prefs["unit_system"]
    result["onboarding_completed"] = bool(result.get("onboarding_completed", 1))
    result["consent_analytics"] = bool(result.get("consent_analytics", 1))
    result["consent_notifications"] = bool(result.get("consent_notifications", 1))
    result["dietary_preference"] = result.get("dietary_preference") or "omnivore"
    result["allergies"] = result.get("allergies") or ""
    result["avatar_data"] = result.get("avatar_data") or ""
    result.update(
        db.calculate_bmi(
            float(result.get("height_cm") or 170.0),
            float(result.get("weight_kg") or 70.0),
        )
    )
    return result


# -------------------------
# Static & App Entry Routes
# -------------------------


@app.route("/")
def index() -> Any:
    """Serve main FitNetics single-page app."""
    return render_template("index.html")


@app.route("/admin")
def admin_console_page() -> Any:
    """Serve dedicated Admin Console UI (all data requires RBAC server authorization)."""
    return render_template("admin.html")


@app.route("/privacy")
def privacy_policy_page() -> Any:
    """Serve public Privacy Policy & Google Play Data Safety disclosure page."""
    return render_template("privacy.html")


@app.route("/sw.js")
def service_worker() -> Any:
    """Serve service worker from root scope for Android/Desktop PWA."""
    return send_from_directory(
        app.static_folder, "sw.js", mimetype="application/javascript"
    )


@app.route("/manifest.json")
def pwa_manifest() -> Any:
    """Serve PWA manifest from root scope."""
    return send_from_directory(
        app.static_folder, "manifest.json", mimetype="application/manifest+json"
    )


# -------------------------
# Auth & Multi-Device Sync
# -------------------------


@app.route("/api/auth/register", methods=["POST"])
def register() -> Any:
    if not check_auth_rate_limit("register"):
        return jsonify({"error": "Too many registration attempts. Please wait a few minutes."}), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()[:60] or "Athlete"
    password = data.get("password") or ""
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return jsonify({"error": "Valid email is required"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    now_iso = db.utc_now_iso()
    pw_hash, salt = db.hash_password(password)
    targets = db.calculate_targets(22, "male", 172, 70.0, "moderate", "maintain")

    with db.get_conn() as conn:
        exists = conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()
        if exists:
            return jsonify({"error": "An account with this email already exists"}), 409

        admin_email = os.environ.get("AURAFIT_ADMIN_EMAIL", "").strip().lower()
        has_admin = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE (is_admin = 1 OR role = 'super_admin') AND is_guest = 0"
        ).fetchone()["c"] > 0
        is_admin = 1 if ((admin_email and email == admin_email) or (not admin_email and not has_admin)) else 0
        user_role = "super_admin" if is_admin else "user"

        cur = conn.execute(
            """
            INSERT INTO users (
                email, name, password_hash, salt, is_admin, role, is_guest,
                account_status, email_verified, last_login_at, last_active_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 'active', 0, ?, ?, ?)
            """,
            (email, name, pw_hash, salt, is_admin, user_role, now_iso, now_iso, now_iso),
        )
        user_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO profiles (
                user_id, age, gender, height_cm, weight_kg, target_weight_kg,
                activity_level, goal, daily_calories, protein_g, carbs_g, fat_g,
                water_ml_target, steps_target, onboarding_completed, updated_at
            ) VALUES (?, 22, 'male', 172, 70.0, 68.0, 'moderate', 'maintain', ?, ?, ?, ?, ?, 9000, 0, ?)
            """,
            (
                user_id,
                targets["daily_calories"],
                targets["protein_g"],
                targets["carbs_g"],
                targets["fat_g"],
                targets["water_ml_target"],
                now_iso,
            ),
        )

        token = secrets.token_urlsafe(32)
        platform = detect_platform(
            request.headers.get("User-Agent", ""), data.get("platform")
        )
        device_name = (data.get("device_name") or f"FitNetics {platform.title()}").strip()[:60]
        conn.execute(
            "INSERT INTO sessions (token, user_id, device_name, platform, mfa_verified, last_seen, created_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (token, user_id, device_name, platform, now_iso, now_iso),
        )
        db.record_login_event(
            conn, user_id, email, "register", get_client_ip(),
            request.headers.get("User-Agent", ""), platform, f"Registered ({user_role})"
        )
        conn.commit()

    return jsonify(
        {
            "token": token,
            "user": {
                "id": user_id,
                "email": email,
                "name": name,
                "is_admin": bool(is_admin),
                "role": user_role,
                "is_guest": False,
                "email_verified": False,
                "mfa_enabled": False,
            },
            "platform": platform,
            "device_name": device_name,
            "onboarding_completed": False,
        }
    ), 201


@app.route("/api/auth/guest", methods=["POST"])
def guest_signin() -> Any:
    """Create a temporary 24-hour guest account so anyone can try FitNetics cleanly."""
    if not check_auth_rate_limit("guest"):
        return jsonify({"error": "Too many guest sessions requested. Please wait."}), 429
    data = request.get_json(silent=True) or {}
    now_iso = db.utc_now_iso()
    tag = secrets.token_hex(3).upper()
    guest_email = f"guest_{tag.lower()}@guest.aurafit.local"
    guest_name = f"Guest {tag}"
    pw_hash, salt = db.hash_password(secrets.token_urlsafe(16))
    targets = db.calculate_targets(22, "male", 172, 70.0, "moderate", "maintain")

    with db.get_conn() as conn:
        if get_app_setting(conn, "allow_guest_mode", True) is False:
            return jsonify({"error": "Guest mode is currently disabled by administrator"}), 403
        cur = conn.execute(
            "INSERT INTO users (email, name, password_hash, salt, is_admin, role, is_guest, account_status, last_login_at, last_active_at, created_at) VALUES (?, ?, ?, ?, 0, 'user', 1, 'active', ?, ?, ?)",
            (guest_email, guest_name, pw_hash, salt, now_iso, now_iso, now_iso),
        )
        user_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO profiles (
                user_id, age, gender, height_cm, weight_kg, target_weight_kg,
                activity_level, goal, daily_calories, protein_g, carbs_g, fat_g,
                water_ml_target, steps_target, onboarding_completed, updated_at
            ) VALUES (?, 22, 'male', 172, 70.0, 68.0, 'moderate', 'maintain', ?, ?, ?, ?, ?, 9000, 0, ?)
            """,
            (
                user_id,
                targets["daily_calories"],
                targets["protein_g"],
                targets["carbs_g"],
                targets["fat_g"],
                targets["water_ml_target"],
                now_iso,
            ),
        )
        token = secrets.token_urlsafe(32)
        platform = detect_platform(
            request.headers.get("User-Agent", ""), data.get("platform")
        )
        device_name = (data.get("device_name") or f"Guest {platform.title()}").strip()[:60]
        conn.execute(
            "INSERT INTO sessions (token, user_id, device_name, platform, mfa_verified, last_seen, created_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (token, user_id, device_name, platform, now_iso, now_iso),
        )
        conn.commit()

    return jsonify(
        {
            "token": token,
            "user": {
                "id": user_id,
                "email": guest_email,
                "name": guest_name,
                "is_admin": False,
                "role": "user",
                "is_guest": True,
                "email_verified": False,
                "mfa_enabled": False,
            },
            "platform": platform,
            "device_name": device_name,
            "onboarding_completed": False,
            "guest_expires_hours": 24,
        }
    ), 201


@app.route("/api/auth/upgrade-guest", methods=["POST"])
@require_auth
def upgrade_guest() -> Any:
    """Convert an active temporary guest session into a permanent user account."""
    if not g.user.get("is_guest"):
        return jsonify({"error": "Account is already permanent"}), 400
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()[:60] or "Athlete"
    password = data.get("password") or ""
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return jsonify({"error": "Valid email is required"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400
    pw_hash, salt = db.hash_password(password)

    with db.get_conn() as conn:
        clash = conn.execute(
            "SELECT id FROM users WHERE email = ? AND id != ?", (email, g.user["user_id"])
        ).fetchone()
        if clash:
            return jsonify({"error": "An account with this email already exists"}), 409
        has_admin = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE is_admin = 1 AND is_guest = 0"
        ).fetchone()["c"] > 0
        admin_email = os.environ.get("AURAFIT_ADMIN_EMAIL", "").strip().lower()
        is_admin = 1 if ((admin_email and email == admin_email) or (not admin_email and not has_admin)) else 0
        user_role = "super_admin" if is_admin else "user"
        conn.execute(
            """
            UPDATE users SET email = ?, name = ?, password_hash = ?, salt = ?,
                             is_guest = 0, is_admin = ?, role = ?
            WHERE id = ?
            """,
            (email, name, pw_hash, salt, is_admin, user_role, g.user["user_id"]),
        )
        conn.commit()
    return jsonify(
        {
            "user": {
                "id": g.user["user_id"],
                "email": email,
                "name": name,
                "is_admin": bool(is_admin),
                "role": user_role,
                "is_guest": False,
                "email_verified": False,
                "mfa_enabled": False,
            }
        }
    )


@app.route("/api/auth/login", methods=["POST"])
def login() -> Any:
    if not check_auth_rate_limit("login"):
        return jsonify({"error": "Too many sign-in attempts from this network. Please wait a few minutes."}), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    totp_code = str(data.get("totp_code") or "").strip()
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    ip = get_client_ip()
    ua = request.headers.get("User-Agent", "")
    platform = detect_platform(ua, data.get("platform"))
    now_iso = db.utc_now_iso()

    with db.get_conn() as conn:
        user = conn.execute(
            """
            SELECT id, email, name, password_hash, salt, is_admin, role, is_guest,
                   account_status, email_verified, mfa_enabled, mfa_secret,
                   failed_login_attempts, locked_until, suspended_reason
            FROM users WHERE email = ?
            """,
            (email,),
        ).fetchone()
        if not user or user["is_guest"] or user["account_status"] == "system_peer":
            db.record_login_event(conn, None, email, "login_failed", ip, ua, platform, "Unknown email")
            conn.commit()
            return jsonify({"error": "Invalid email or password"}), 401

        if user["account_status"] == "suspended":
            reason = user["suspended_reason"] or "Account suspended by administrator"
            db.record_login_event(conn, user["id"], email, "login_failed", ip, ua, platform, "Suspended")
            conn.commit()
            return jsonify({"error": reason}), 403

        if user["locked_until"]:
            try:
                lock_dt = datetime.fromisoformat(user["locked_until"])
                if lock_dt.tzinfo is None:
                    lock_dt = lock_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) < lock_dt:
                    mins = max(1, int((lock_dt - datetime.now(timezone.utc)).total_seconds() // 60) + 1)
                    return jsonify({"error": f"Account temporarily locked due to failed logins. Try again in {mins} min."}), 429
            except ValueError:
                pass

        if not db.verify_password(password, user["password_hash"], user["salt"]):
            max_attempts = int(get_app_setting(conn, "max_failed_logins", 5) or 5)
            lock_mins = int(get_app_setting(conn, "lockout_minutes", 10) or 10)
            fails = int(user["failed_login_attempts"] or 0) + 1
            locked_until = ""
            if fails >= max_attempts:
                locked_until = (datetime.now(timezone.utc) + timedelta(minutes=lock_mins)).replace(microsecond=0).isoformat()
            conn.execute(
                "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?",
                (fails, locked_until, user["id"]),
            )
            db.record_login_event(conn, user["id"], email, "login_failed", ip, ua, platform, f"Wrong password ({fails}/{max_attempts})")
            conn.commit()
            return jsonify({"error": "Invalid email or password"}), 401

        # Password verified -> reset failure counter
        mfa_ok = True
        if user["mfa_enabled"]:
            if not totp_code:
                mfa_tok = secrets.token_urlsafe(32)
                device_name = (data.get("device_name") or f"FitNetics {platform.title()}").strip()[:60]
                conn.execute(
                    "INSERT INTO sessions (token, user_id, device_name, platform, mfa_verified, last_seen, created_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
                    (mfa_tok, user["id"], device_name, platform, now_iso, now_iso),
                )
                conn.commit()
                return jsonify({"mfa_required": True, "mfa_session_token": mfa_tok, "message": "Enter your 6-digit authenticator code"}), 200
            mfa_ok = db.verify_totp_code(user["mfa_secret"], totp_code)
            if not mfa_ok:
                db.record_login_event(conn, user["id"], email, "login_failed", ip, ua, platform, "Invalid MFA code")
                conn.commit()
                return jsonify({"error": "Invalid authenticator MFA code"}), 401

        token = secrets.token_urlsafe(32)
        device_name = (data.get("device_name") or f"FitNetics {platform.title()}").strip()[:60]
        conn.execute(
            "INSERT INTO sessions (token, user_id, device_name, platform, mfa_verified, last_seen, created_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (token, user["id"], device_name, platform, now_iso, now_iso),
        )
        conn.execute(
            "UPDATE users SET failed_login_attempts = 0, locked_until = '', last_login_at = ?, last_active_at = ? WHERE id = ?",
            (now_iso, now_iso, user["id"]),
        )
        db.record_login_event(conn, user["id"], email, "login_success", ip, ua, platform, "Authenticated")
        prof_row = conn.execute(
            "SELECT onboarding_completed FROM profiles WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        conn.commit()

    role_val = user["role"] or ("super_admin" if user["is_admin"] else "user")
    return jsonify(
        {
            "token": token,
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"],
                "is_admin": role_val in ("admin", "super_admin", "support"),
                "role": role_val,
                "is_guest": False,
                "email_verified": bool(user["email_verified"]),
                "mfa_enabled": bool(user["mfa_enabled"]),
            },
            "platform": platform,
            "device_name": device_name,
            "onboarding_completed": bool(prof_row["onboarding_completed"]) if prof_row else True,
        }
    )


@app.route("/api/auth/mfa/verify-login", methods=["POST"])
def verify_mfa_login() -> Any:
    """Complete sign-in for MFA-enabled accounts using a 6-digit TOTP code."""
    if not check_auth_rate_limit("mfa_verify"):
        return jsonify({"error": "Too many MFA attempts. Wait a few minutes."}), 429
    data = request.get_json(silent=True) or {}
    mfa_token = str(data.get("mfa_session_token") or "").strip()
    code = str(data.get("totp_code") or data.get("code") or "").strip()
    if not mfa_token or not code:
        return jsonify({"error": "MFA token and 6-digit code required"}), 400
    now_iso = db.utc_now_iso()
    ip = get_client_ip()
    ua = request.headers.get("User-Agent", "")
    with db.get_conn() as conn:
        row = conn.execute(
            """
            SELECT s.token, s.user_id, s.platform, s.device_name, u.email, u.name, u.role, u.is_admin, u.email_verified, u.mfa_secret
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.mfa_verified = 0
            """,
            (mfa_token,),
        ).fetchone()
        if not row or not db.verify_totp_code(row["mfa_secret"], code):
            if row:
                db.record_login_event(conn, row["user_id"], row["email"], "login_failed", ip, ua, row["platform"], "MFA code failed")
                conn.commit()
            return jsonify({"error": "Invalid verification code"}), 401
        conn.execute("UPDATE sessions SET mfa_verified = 1, last_seen = ? WHERE token = ?", (now_iso, mfa_token))
        conn.execute("UPDATE users SET failed_login_attempts = 0, locked_until = '', last_login_at = ?, last_active_at = ? WHERE id = ?", (now_iso, now_iso, row["user_id"]))
        db.record_login_event(conn, row["user_id"], row["email"], "mfa_verified", ip, ua, row["platform"], "MFA completed")
        prof_row = conn.execute("SELECT onboarding_completed FROM profiles WHERE user_id = ?", (row["user_id"],)).fetchone()
        conn.commit()
    role_val = row["role"] or ("super_admin" if row["is_admin"] else "user")
    return jsonify({
        "token": mfa_token,
        "user": {
            "id": row["user_id"], "email": row["email"], "name": row["name"],
            "is_admin": role_val in ("admin", "super_admin", "support"),
            "role": role_val, "is_guest": False,
            "email_verified": bool(row["email_verified"]), "mfa_enabled": True,
        },
        "onboarding_completed": bool(prof_row["onboarding_completed"]) if prof_row else True,
    })


@app.route("/api/auth/mfa/setup", methods=["POST"])
@require_auth
def setup_mfa() -> Any:
    """Generate a TOTP secret for enabling 2FA on the authenticated account."""
    if g.user.get("is_guest"):
        return jsonify({"error": "Create a permanent account before enabling MFA"}), 400
    secret = db.generate_totp_secret()
    with db.get_conn() as conn:
        conn.execute("UPDATE users SET mfa_secret = ?, mfa_enabled = 0 WHERE id = ?", (secret, g.user["user_id"]))
        conn.commit()
    issuer = "FitNetics"
    otpauth_uri = f"otpauth://totp/{issuer}:{g.user['email']}?secret={secret}&issuer={issuer}&digits=6&period=30"
    return jsonify({"secret": secret, "otpauth_uri": otpauth_uri})


@app.route("/api/auth/mfa/enable", methods=["POST"])
@require_auth
def enable_mfa() -> Any:
    """Verify the first TOTP code and activate MFA permanently."""
    code = str((request.get_json(silent=True) or {}).get("code") or "").strip()
    with db.get_conn() as conn:
        u = conn.execute("SELECT mfa_secret FROM users WHERE id = ?", (g.user["user_id"],)).fetchone()
        if not u or not u["mfa_secret"]:
            return jsonify({"error": "Run MFA setup first"}), 400
        if not db.verify_totp_code(u["mfa_secret"], code):
            return jsonify({"error": "Invalid 6-digit authenticator code"}), 400
        conn.execute("UPDATE users SET mfa_enabled = 1 WHERE id = ?", (g.user["user_id"],))
        conn.commit()
    return jsonify({"mfa_enabled": True})


@app.route("/api/auth/mfa/disable", methods=["POST"])
@require_auth
def disable_mfa() -> Any:
    password = (request.get_json(silent=True) or {}).get("password") or ""
    with db.get_conn() as conn:
        u = conn.execute("SELECT password_hash, salt FROM users WHERE id = ?", (g.user["user_id"],)).fetchone()
        if not u or not db.verify_password(password, u["password_hash"], u["salt"]):
            return jsonify({"error": "Password confirmation failed"}), 401
        conn.execute("UPDATE users SET mfa_enabled = 0, mfa_secret = '' WHERE id = ?", (g.user["user_id"],))
        conn.commit()
    return jsonify({"mfa_enabled": False})


@app.route("/api/auth/verify-email/request", methods=["POST"])
@require_auth
def request_email_verification() -> Any:
    if g.user.get("is_guest"):
        return jsonify({"error": "Upgrade guest account first"}), 400
    raw_token = secrets.token_urlsafe(24)
    tok_hash = db.hash_token(raw_token)
    expires = (datetime.now(timezone.utc) + timedelta(hours=24)).replace(microsecond=0).isoformat()
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO email_verification_tokens (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (tok_hash, g.user["user_id"], expires, db.utc_now_iso()),
        )
        conn.commit()
    return jsonify({
        "ok": True,
        "verification_token": raw_token,
        "message": "Verification token generated cleanly. Confirm below to mark email verified.",
    })


@app.route("/api/auth/verify-email/confirm", methods=["POST"])
@require_auth
def confirm_email_verification() -> Any:
    raw_token = str((request.get_json(silent=True) or {}).get("token") or "").strip()
    if not raw_token:
        return jsonify({"error": "Verification token required"}), 400
    tok_hash = db.hash_token(raw_token)
    now_iso = db.utc_now_iso()
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM email_verification_tokens WHERE token_hash = ? AND user_id = ?",
            (tok_hash, g.user["user_id"]),
        ).fetchone()
        if not row or row["used_at"]:
            return jsonify({"error": "Invalid or already used verification token"}), 400
        if row["expires_at"] < now_iso:
            return jsonify({"error": "Verification token expired"}), 400
        conn.execute("UPDATE email_verification_tokens SET used_at = ? WHERE token_hash = ?", (now_iso, tok_hash))
        conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (g.user["user_id"],))
        conn.commit()
    return jsonify({"email_verified": True})


@app.route("/api/auth/request-reset", methods=["POST"])
def request_password_reset() -> Any:
    if not check_auth_rate_limit("pwd_reset"):
        return jsonify({"error": "Too many reset requests. Please wait."}), 429
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Email address required"}), 400
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email, is_guest, account_status FROM users WHERE email = ?", (email,)).fetchone()
        if u and not u["is_guest"] and u["account_status"] == "active":
            raw_tok = secrets.token_urlsafe(24)
            tok_hash = db.hash_token(raw_tok)
            exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).replace(microsecond=0).isoformat()
            conn.execute(
                "INSERT INTO password_reset_tokens (token_hash, user_id, email, initiated_by_admin, expires_at, created_at) VALUES (?, ?, ?, 0, ?, ?)",
                (tok_hash, u["id"], email, exp, db.utc_now_iso()),
            )
            conn.commit()
            return jsonify({"ok": True, "reset_token": raw_tok, "message": "Password reset token issued (30-minute expiry)."})
    return jsonify({"ok": True, "message": "If an active account exists for that email, reset instructions were generated."})


@app.route("/api/auth/confirm-reset", methods=["POST"])
def confirm_password_reset() -> Any:
    if not check_auth_rate_limit("pwd_confirm"):
        return jsonify({"error": "Too many attempts"}), 429
    data = request.get_json(silent=True) or {}
    raw_tok = str(data.get("token") or "").strip()
    new_pw = str(data.get("new_password") or "")
    if not raw_tok or len(new_pw) < 6:
        return jsonify({"error": "Valid reset token and new password (min 6 chars) are required"}), 400
    tok_hash = db.hash_token(raw_tok)
    now_iso = db.utc_now_iso()
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM password_reset_tokens WHERE token_hash = ?", (tok_hash,)).fetchone()
        if not row or row["used_at"] or row["expires_at"] < now_iso:
            return jsonify({"error": "Invalid or expired reset token"}), 400
        pw_hash, salt = db.hash_password(new_pw)
        conn.execute(
            "UPDATE users SET password_hash = ?, salt = ?, failed_login_attempts = 0, locked_until = '' WHERE id = ?",
            (pw_hash, salt, row["user_id"]),
        )
        conn.execute("UPDATE password_reset_tokens SET used_at = ? WHERE token_hash = ?", (now_iso, tok_hash))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))
        db.record_login_event(conn, row["user_id"], row["email"], "password_reset", get_client_ip(), request.headers.get("User-Agent", ""), "web", "Password reset completed")
        conn.commit()
    return jsonify({"ok": True, "message": "Password updated cleanly across all sessions."})


@app.route("/api/auth/account", methods=["DELETE"])
@require_auth
def delete_own_account() -> Any:
    """Self-service GDPR/Play Store data & account deletion."""
    data = request.get_json(silent=True) or {}
    confirm_text = str(data.get("confirm") or "").strip()
    password = str(data.get("password") or "")
    if confirm_text != "DELETE":
        return jsonify({"error": 'Type "DELETE" to confirm account deletion'}), 400
    with db.get_conn() as conn:
        u = conn.execute("SELECT password_hash, salt, is_guest FROM users WHERE id = ?", (g.user["user_id"],)).fetchone()
        if u and not u["is_guest"]:
            if not password or not db.verify_password(password, u["password_hash"], u["salt"]):
                return jsonify({"error": "Incorrect password confirmation"}), 401
        conn.execute("DELETE FROM users WHERE id = ?", (g.user["user_id"],))
        conn.commit()
    return jsonify({"ok": True, "deleted": True})


@app.route("/api/auth/logout", methods=["POST"])
@require_auth
def logout() -> Any:
    with db.get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (g.user["token"],))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/auth/logout-all", methods=["POST"])
@require_auth
def logout_all() -> Any:
    """Revoke every active session token for the signed-in account."""
    with db.get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (g.user["user_id"],))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/auth/me", methods=["GET"])
@require_auth
def me() -> Any:
    with db.get_conn() as conn:
        prof_row = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?",
            (g.user["user_id"],),
        ).fetchone()
        maint = str(get_app_setting(conn, "maintenance_banner", "") or "")
    role_val = g.user.get("role") or ("super_admin" if g.user.get("is_admin") else "user")
    return jsonify(
        {
            "user": {
                "id": g.user["user_id"],
                "email": g.user["email"],
                "name": g.user["name"],
                "is_admin": role_val in ("admin", "super_admin", "support"),
                "role": role_val,
                "is_guest": bool(g.user.get("is_guest")),
                "email_verified": bool(g.user.get("email_verified")),
                "mfa_enabled": bool(g.user.get("mfa_enabled")),
            },
            "profile": sanitize_profile(dict(prof_row)) if prof_row else None,
            "device": {
                "device_name": g.user["device_name"],
                "platform": g.user["platform"],
            },
            "maintenance_banner": maint,
            "onboarding_completed": bool(prof_row["onboarding_completed"]) if prof_row else True,
        }
    )


@app.route("/api/devices", methods=["GET"])
@require_auth
def list_devices() -> Any:
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT device_name, platform, last_seen, created_at,
                   CASE WHEN token = ? THEN 1 ELSE 0 END AS is_current
            FROM sessions
            WHERE user_id = ?
            ORDER BY last_seen DESC
            LIMIT 10
            """,
            (g.user["token"], g.user["user_id"]),
        ).fetchall()
    return jsonify({"devices": [dict(r) for r in rows]})


@app.route("/api/sync/status", methods=["GET"])
@require_auth
def sync_status() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        row = conn.execute(
            """
            SELECT MAX(ts) AS last_updated FROM (
                SELECT MAX(updated_at) AS ts FROM food_logs WHERE user_id = ?
                UNION ALL
                SELECT MAX(synced_at) AS ts FROM wearable_logs WHERE user_id = ?
                UNION ALL
                SELECT MAX(updated_at) AS ts FROM daily_metrics WHERE user_id = ?
                UNION ALL
                SELECT MAX(updated_at) AS ts FROM profiles WHERE user_id = ?
            )
            """,
            (user_id, user_id, user_id, user_id),
        ).fetchone()
        devices = conn.execute(
            "SELECT COUNT(*) AS cnt FROM sessions WHERE user_id = ?", (user_id,)
        ).fetchone()
    return jsonify(
        {
            "server_time": db.utc_now_iso(),
            "last_updated": row["last_updated"] if row else db.utc_now_iso(),
            "connected_devices": devices["cnt"] if devices else 1,
        }
    )


# -------------------------
# Profile & Goal Settings
# -------------------------


@app.route("/api/profile", methods=["GET", "PUT"])
@require_auth
def profile_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "GET":
            row = conn.execute(
                "SELECT * FROM profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
            return jsonify({"profile": sanitize_profile(dict(row))})

        data = request.get_json(silent=True) or {}
        existing = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )

        age = int(round(clamp_float(data.get("age", existing["age"]), 10, 120, float(existing["age"]))))
        gender = data.get("gender", existing["gender"])
        if gender not in ("male", "female", "other"):
            gender = existing["gender"]
        height_cm = round(clamp_float(data.get("height_cm", existing["height_cm"]), 80, 260, float(existing["height_cm"])), 1)
        weight_kg = round(clamp_float(data.get("weight_kg", existing["weight_kg"]), 20, 350, float(existing["weight_kg"])), 1)
        target_weight_kg = round(clamp_float(data.get("target_weight_kg", existing["target_weight_kg"]), 20, 350, float(existing["target_weight_kg"])), 1)
        activity_level = data.get("activity_level", existing["activity_level"])
        if activity_level not in ("sedentary", "light", "moderate", "active", "athlete"):
            activity_level = existing["activity_level"]
        goal = data.get("goal", existing["goal"])
        if goal not in ("lose", "lean_lose", "maintain", "gain"):
            goal = existing["goal"]
        steps_target = int(round(clamp_float(data.get("steps_target", existing["steps_target"]), 500, 100000, float(existing["steps_target"]))))

        if data.get("recalculate", True):
            calc = db.calculate_targets(
                age, gender, height_cm, weight_kg, activity_level, goal
            )
            daily_calories = calc["daily_calories"]
            protein_g = calc["protein_g"]
            carbs_g = calc["carbs_g"]
            fat_g = calc["fat_g"]
            water_ml_target = calc["water_ml_target"]
        else:
            daily_calories = int(round(clamp_float(data.get("daily_calories", existing["daily_calories"]), 800, 12000, float(existing["daily_calories"]))))
            protein_g = int(round(clamp_float(data.get("protein_g", existing["protein_g"]), 20, 600, float(existing["protein_g"]))))
            carbs_g = int(round(clamp_float(data.get("carbs_g", existing["carbs_g"]), 0, 1200, float(existing["carbs_g"]))))
            fat_g = int(round(clamp_float(data.get("fat_g", existing["fat_g"]), 10, 400, float(existing["fat_g"]))))
            water_ml_target = int(round(clamp_float(data.get("water_ml_target", existing["water_ml_target"]), 500, 10000, float(existing["water_ml_target"]))))

        if data.get("name"):
            conn.execute(
                "UPDATE users SET name = ? WHERE id = ?",
                (str(data["name"]).strip()[:60], user_id),
            )

        existing_prefs = normalize_preferences(existing.get("preferences_json", "{}"))
        if isinstance(data.get("preferences"), dict):
            existing_prefs = normalize_preferences({**existing_prefs, **data["preferences"]})

        fasting_goal_hours = int(
            round(clamp_float(data.get("fasting_goal_hours", existing.get("fasting_goal_hours", 16)), 10, 22, 16))
        )
        dietary_pref = str(data.get("dietary_preference") or existing.get("dietary_preference") or "omnivore").strip().lower()
        if dietary_pref not in ("omnivore", "vegetarian", "vegan", "eggetarian", "pescatarian"):
            dietary_pref = existing.get("dietary_preference") or "omnivore"
        allergies = str(data.get("allergies") if "allergies" in data else (existing.get("allergies") or "")).strip()[:200]
        raw_avatar = data.get("avatar_data")
        if "avatar_data" in data:
            if str(raw_avatar or "").strip():
                avatar_data = validate_safe_image_data_url(raw_avatar)
                if not avatar_data:
                    return jsonify({"error": "Only PNG, JPEG, or WebP images under 400KB are allowed"}), 400
            else:
                avatar_data = ""
        else:
            avatar_data = str(existing.get("avatar_data") or "")
        consent_analytics = 1 if data.get("consent_analytics", existing.get("consent_analytics", 1)) else 0
        consent_notifications = 1 if data.get("consent_notifications", existing.get("consent_notifications", 1)) else 0

        onboarding_completed = (
            1
            if data.get("onboarding_completed", True)
            else int(existing.get("onboarding_completed", 0))
        )
        now_iso = db.utc_now_iso()
        conn.execute(
            """
            UPDATE profiles SET
                age = ?, gender = ?, height_cm = ?, weight_kg = ?, target_weight_kg = ?,
                activity_level = ?, goal = ?, daily_calories = ?, protein_g = ?, carbs_g = ?,
                fat_g = ?, water_ml_target = ?, steps_target = ?, fasting_goal_hours = ?,
                onboarding_completed = ?, preferences_json = ?, avatar_data = ?,
                dietary_preference = ?, allergies = ?, consent_analytics = ?,
                consent_notifications = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (
                age,
                gender,
                height_cm,
                weight_kg,
                target_weight_kg,
                activity_level,
                goal,
                daily_calories,
                protein_g,
                carbs_g,
                fat_g,
                water_ml_target,
                steps_target,
                fasting_goal_hours,
                onboarding_completed,
                json.dumps(existing_prefs),
                avatar_data,
                dietary_pref,
                allergies,
                consent_analytics,
                consent_notifications,
                now_iso,
                user_id,
            ),
        )
        if data.get("log_initial_weight"):
            today_iso = date.today().isoformat()
            conn.execute(
                """
                INSERT INTO daily_metrics (user_id, log_date, water_ml, weight_kg, updated_at)
                VALUES (?, ?, 0, ?, ?)
                ON CONFLICT(user_id, log_date) DO UPDATE SET
                    weight_kg = COALESCE(daily_metrics.weight_kg, excluded.weight_kg),
                    updated_at = excluded.updated_at
                """,
                (user_id, today_iso, weight_kg, now_iso),
            )
        conn.commit()
        updated = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        return jsonify({"profile": sanitize_profile(updated)})


@app.route("/api/settings", methods=["GET", "PUT"])
@require_auth
def settings_endpoint() -> Any:
    """Dedicated endpoint to read and update UI, notification, unit, and goal preferences."""
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        existing = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        if request.method == "GET":
            prof = sanitize_profile(existing)
            return jsonify({"preferences": prof["preferences"], "profile": prof})

        data = request.get_json(silent=True) or {}
        prefs = normalize_preferences(existing.get("preferences_json", "{}"))
        incoming_prefs = data.get("preferences") if isinstance(data.get("preferences"), dict) else data
        prefs = normalize_preferences({**prefs, **incoming_prefs})

        now_iso = db.utc_now_iso()
        conn.execute(
            "UPDATE profiles SET preferences_json = ?, updated_at = ? WHERE user_id = ?",
            (json.dumps(prefs), now_iso, user_id),
        )
        conn.commit()
        updated = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
    return jsonify({"preferences": prefs, "profile": sanitize_profile(updated)})


# -------------------------
# Dashboard & Analytics
# -------------------------


def parse_iso_date(raw: str | None) -> str:
    """Validate YYYY-MM-DD or return today's ISO date."""
    if raw:
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    return date.today().isoformat()


@app.route("/api/dashboard", methods=["GET"])
@require_auth
def dashboard() -> Any:
    user_id = g.user["user_id"]
    selected_date = parse_iso_date(request.args.get("date"))
    range_days = max(7, min(30, int(request.args.get("days", 14))))

    end_d = date.fromisoformat(selected_date)
    start_d = end_d - timedelta(days=range_days - 1)
    heatmap_start = end_d - timedelta(days=27)

    with db.get_conn() as conn:
        profile_row = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        foods = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM food_logs
                WHERE user_id = ? AND log_date = ?
                ORDER BY id DESC
                """,
                (user_id, selected_date),
            ).fetchall()
        ]
        favorites = [
            dict(r)
            for r in conn.execute(
                """
                SELECT food_name, serving, calories, protein_g, carbs_g, fat_g, fiber_g, meal_type
                FROM food_logs
                WHERE user_id = ? AND is_favorite = 1
                GROUP BY food_name
                ORDER BY MAX(id) DESC
                LIMIT 10
                """,
                (user_id,),
            ).fetchall()
        ]
        wearable_row = conn.execute(
            "SELECT * FROM wearable_logs WHERE user_id = ? AND log_date = ?",
            (user_id, selected_date),
        ).fetchone()
        metrics_row = conn.execute(
            "SELECT * FROM daily_metrics WHERE user_id = ? AND log_date = ?",
            (user_id, selected_date),
        ).fetchone()

        food_series = conn.execute(
            """
            SELECT log_date,
                   COALESCE(SUM(calories), 0) AS calories,
                   COALESCE(SUM(protein_g), 0) AS protein_g,
                   COALESCE(SUM(carbs_g), 0) AS carbs_g,
                   COALESCE(SUM(fat_g), 0) AS fat_g
            FROM food_logs
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            GROUP BY log_date
            """,
            (user_id, heatmap_start.isoformat(), end_d.isoformat()),
        ).fetchall()
        food_by_date = {r["log_date"]: dict(r) for r in food_series}

        wearable_series = conn.execute(
            """
            SELECT log_date, steps, active_calories, avg_hr, resting_hr, sleep_hours, workout_minutes, workout_type
            FROM wearable_logs
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            """,
            (user_id, heatmap_start.isoformat(), end_d.isoformat()),
        ).fetchall()
        wearable_by_date = {r["log_date"]: dict(r) for r in wearable_series}

        metrics_series = conn.execute(
            """
            SELECT log_date, water_ml, weight_kg
            FROM daily_metrics
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            """,
            (user_id, heatmap_start.isoformat(), end_d.isoformat()),
        ).fetchall()
        metrics_by_date = {r["log_date"]: dict(r) for r in metrics_series}

        devices = [
            dict(r)
            for r in conn.execute(
                """
                SELECT device_name, platform, last_seen,
                       CASE WHEN token = ? THEN 1 ELSE 0 END AS is_current
                FROM sessions WHERE user_id = ?
                ORDER BY last_seen DESC LIMIT 6
                """,
                (g.user["token"], user_id),
            ).fetchall()
        ]

    # Build chart timeline
    timeline = []
    last_weight = profile_row["weight_kg"]
    for i in range(range_days):
        d_str = (start_d + timedelta(days=i)).isoformat()
        f_day = food_by_date.get(d_str, {})
        w_day = wearable_by_date.get(d_str, {})
        m_day = metrics_by_date.get(d_str, {})
        if m_day.get("weight_kg"):
            last_weight = m_day["weight_kg"]
        timeline.append(
            {
                "date": d_str,
                "label": date.fromisoformat(d_str).strftime("%d %b"),
                "calories_in": int(f_day.get("calories", 0)),
                "protein_g": round(float(f_day.get("protein_g", 0)), 1),
                "carbs_g": round(float(f_day.get("carbs_g", 0)), 1),
                "fat_g": round(float(f_day.get("fat_g", 0)), 1),
                "active_calories": int(w_day.get("active_calories", 0)),
                "steps": int(w_day.get("steps", 0)),
                "avg_hr": int(w_day.get("avg_hr", 0)),
                "sleep_hours": float(w_day.get("sleep_hours", 0)),
                "weight_kg": m_day.get("weight_kg") or last_weight,
                "water_ml": int(m_day.get("water_ml", 0)),
            }
        )

    # 28-day consistency heatmap + streak
    heatmap = []
    target_kcal = profile_row["daily_calories"]
    for i in range(28):
        d_str = (heatmap_start + timedelta(days=i)).isoformat()
        kcal = int(food_by_date.get(d_str, {}).get("calories", 0))
        steps = int(wearable_by_date.get(d_str, {}).get("steps", 0))
        if kcal == 0 and steps == 0:
            level = 0
        elif abs(kcal - target_kcal) <= 250 or steps >= profile_row["steps_target"]:
            level = 3
        elif kcal > 0:
            level = 2
        else:
            level = 1
        heatmap.append({"date": d_str, "calories": kcal, "steps": steps, "level": level})

    streak = 0
    for cell in reversed(heatmap):
        if cell["level"] > 0:
            streak += 1
        else:
            break

    totals = {
        "calories": sum(x["calories"] for x in foods),
        "protein_g": round(sum(x["protein_g"] for x in foods), 1),
        "carbs_g": round(sum(x["carbs_g"] for x in foods), 1),
        "fat_g": round(sum(x["fat_g"] for x in foods), 1),
        "fiber_g": round(sum(x["fiber_g"] for x in foods), 1),
    }
    for col in db.MICRONUTRIENT_COLUMNS:
        totals[col] = round(sum(float(x.get(col) or 0) for x in foods), 1)

    wearable = (
        dict(wearable_row)
        if wearable_row
        else {
            "log_date": selected_date,
            "steps": 0,
            "active_calories": 0,
            "avg_hr": 72,
            "resting_hr": 58,
            "sleep_hours": 0,
            "workout_minutes": 0,
            "workout_type": "None",
            "device_name": "No watch synced",
            "synced_at": None,
        }
    )

    nutrient_breakdown, exceeded_limits = compute_nutrient_status(
        foods, totals, profile_row, wearable.get("active_calories", 0)
    )

    metrics = (
        dict(metrics_row)
        if metrics_row
        else {
            "log_date": selected_date,
            "water_ml": 0,
            "weight_kg": profile_row["weight_kg"],
            "mood": "energized",
            "notes": "",
        }
    )

    nutrient_recommendations = recommend_foods_for_gaps(nutrient_breakdown)

    # 7-day nutrition averages & meal calorie breakdown for MyFitnessPal Day/Week views
    week_start = (end_d - timedelta(days=6)).isoformat()
    with db.get_conn() as conn:
        week_rows = conn.execute(
            "SELECT * FROM food_logs WHERE user_id = ? AND log_date BETWEEN ? AND ?",
            (user_id, week_start, end_d.isoformat()),
        ).fetchall()
        frequent_rows = conn.execute(
            """
            SELECT food_name, MAX(serving) AS serving,
                   ROUND(AVG(calories)) AS calories,
                   ROUND(AVG(protein_g), 1) AS protein_g,
                   ROUND(AVG(carbs_g), 1) AS carbs_g,
                   ROUND(AVG(fat_g), 1) AS fat_g,
                   ROUND(AVG(fiber_g), 1) AS fiber_g,
                   ROUND(AVG(sugar_g), 1) AS sugar_g,
                   COUNT(*) AS times_logged
            FROM food_logs
            WHERE user_id = ?
            GROUP BY LOWER(food_name)
            ORDER BY times_logged DESC, MAX(id) DESC
            LIMIT 8
            """,
            (user_id,),
        ).fetchall()
        recent_search_rows = conn.execute(
            """
            SELECT query, searched_at
            FROM recent_searches
            WHERE user_id = ?
            ORDER BY searched_at DESC
            LIMIT 8
            """,
            (user_id,),
        ).fetchall()
        recipe_rows = conn.execute(
            """
            SELECT id, recipe_name, cuisine, meal_type, servings, prep_minutes, cook_minutes,
                   per_serving_json, times_logged, total_servings_logged
            FROM saved_recipes
            WHERE user_id = ?
            ORDER BY times_logged DESC, id DESC
            LIMIT 6
            """,
            (user_id,),
        ).fetchall()
    week_days_count = max(1, len({r["log_date"] for r in week_rows}))
    week_totals = {
        "calories": round(sum(r["calories"] for r in week_rows) / week_days_count),
        "protein_g": round(sum(r["protein_g"] for r in week_rows) / week_days_count, 1),
        "carbs_g": round(sum(r["carbs_g"] for r in week_rows) / week_days_count, 1),
        "fat_g": round(sum(r["fat_g"] for r in week_rows) / week_days_count, 1),
        "fiber_g": round(sum(r["fiber_g"] for r in week_rows) / week_days_count, 1),
    }
    for col in db.MICRONUTRIENT_COLUMNS:
        week_totals[col] = round(
            sum(float(r[col] or 0) for r in week_rows) / week_days_count, 1
        )

    day_meals = {
        slot: sum(f["calories"] for f in foods if f["meal_type"] == slot)
        for slot in ("breakfast", "lunch", "dinner", "snack")
    }
    week_meals = {
        slot: round(
            sum(r["calories"] for r in week_rows if r["meal_type"] == slot)
            / week_days_count
        )
        for slot in ("breakfast", "lunch", "dinner", "snack")
    }

    return jsonify(
        {
            "selected_date": selected_date,
            "profile": sanitize_profile(profile_row),
            "totals": totals,
            "week_totals": week_totals,
            "meal_calories": {"day": day_meals, "week": week_meals},
            "micronutrients": nutrient_breakdown,
            "exceeded_limits": exceeded_limits,
            "nutrient_recommendations": nutrient_recommendations,
            "foods": foods,
            "favorites": favorites,
            "frequent_foods": [dict(r) for r in frequent_rows],
            "recent_searches": [r["query"] for r in recent_search_rows],
            "saved_recipes_summary": [
                {
                    "id": r["id"],
                    "recipe_name": r["recipe_name"],
                    "cuisine": r["cuisine"],
                    "meal_type": r["meal_type"],
                    "servings": r["servings"],
                    "prep_minutes": r["prep_minutes"],
                    "cook_minutes": r["cook_minutes"],
                    "per_serving": json.loads(r["per_serving_json"]),
                    "times_logged": r["times_logged"],
                    "total_servings_logged": r["total_servings_logged"],
                }
                for r in recipe_rows
            ],
            "wearable": wearable,
            "metrics": metrics,
            "timeline": timeline,
            "heatmap": heatmap,
            "streak_days": streak,
            "devices": devices,
            "server_time": db.utc_now_iso(),
        }
    )


def recommend_foods_for_gaps(breakdown: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Suggest curated foods that best fill today's lowest vitamins and minerals."""
    low_items = sorted(
        (n for n in breakdown if n["kind"] == "min" and n["pct"] < 80),
        key=lambda x: x["pct"],
    )[:4]
    if not low_items:
        return []
    scored = []
    for food in db.CURATED_FOODS:
        score = 0.0
        boosts = []
        for gap in low_items:
            val = float(food.get(gap["key"]) or 0)
            if val > 0 and gap["target"] > 0:
                gain = min(1.0, val / gap["target"])
                score += gain
                if gain >= 0.12:
                    boosts.append(f"{gap['label']} (+{round(val, 1)}{gap['unit']})")
        if boosts:
            scored.append((score, food, boosts[:2]))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {**item, "boosts": boosts, "source": "curated"}
        for _, item, boosts in scored[:4]
    ]


def compute_nutrient_status(
    foods: list[dict[str, Any]],
    totals: dict[str, Any],
    profile: dict[str, Any],
    active_burn: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Evaluate all micronutrients and detect what exceeded daily requirements."""
    limits = db.calculate_nutrient_limits(profile["gender"], profile["daily_calories"])
    breakdown: list[dict[str, Any]] = []
    exceeded: list[dict[str, Any]] = []

    def top_contributors(key: str) -> list[dict[str, Any]]:
        sorted_foods = sorted(
            (f for f in foods if float(f.get(key) or 0) > 0),
            key=lambda x: float(x.get(key) or 0),
            reverse=True,
        )
        return [
            {"food_name": f["food_name"], "amount": round(float(f[key]), 1)}
            for f in sorted_foods[:3]
        ]

    # Check macros & calories for over-consumption first
    effective_cal_limit = int(profile["daily_calories"]) + int(active_burn or 0)
    macro_checks = [
        ("calories", "Calories (vs Goal+Burn)", "kcal", totals["calories"], effective_cal_limit),
        ("carbs_g", "Carbohydrates", "g", totals["carbs_g"], profile["carbs_g"]),
        ("fat_g", "Healthy Fats", "g", totals["fat_g"], profile["fat_g"]),
    ]
    for key, label, unit, val, limit in macro_checks:
        if limit and val > limit * 1.05:
            exceeded.append(
                {
                    "key": key,
                    "label": label,
                    "unit": unit,
                    "value": round(val, 1),
                    "limit": limit,
                    "excess": round(val - limit, 1),
                    "pct": round((val / limit) * 100),
                    "top_sources": top_contributors(key),
                }
            )

    for spec in limits:
        key = spec["key"]
        val = round(float(totals.get(key) or 0), 1)
        target = spec["target"]
        upper = spec["upper_limit"]
        pct = round((val / max(0.1, target)) * 100)

        if upper is not None and val > upper:
            status = "over"
            exceeded.append(
                {
                    "key": key,
                    "label": spec["label"],
                    "unit": spec["unit"],
                    "value": val,
                    "limit": upper,
                    "excess": round(val - upper, 1),
                    "pct": round((val / upper) * 100),
                    "top_sources": top_contributors(key),
                }
            )
        elif spec["kind"] == "max":
            status = "warn" if pct >= 80 else "optimal"
        else:
            status = "optimal" if pct >= 80 else ("moderate" if pct >= 40 else "low")

        breakdown.append(
            {
                **spec,
                "value": val,
                "pct": pct,
                "status": status,
                "contributors": top_contributors(key),
            }
        )

    return breakdown, exceeded


def extract_off_nutrients(nutr: dict[str, Any]) -> dict[str, float]:
    """Convert Open Food Facts 100g nutriments (usually in g) to mg/mcg."""
    def to_mg(key: str) -> float:
        raw = float(nutr.get(key) or 0)
        return round(raw * 1000.0, 2) if 0 < raw < 5 else round(raw, 2)

    def to_mcg(key: str) -> float:
        raw = float(nutr.get(key) or 0)
        return round(raw * 1_000_000.0, 1) if 0 < raw < 0.01 else round(raw, 1)

    sodium_mg = to_mg("sodium_100g")
    if sodium_mg == 0 and nutr.get("salt_100g"):
        sodium_mg = round(float(nutr["salt_100g"]) * 400.0, 1)

    return {
        "vitamin_a_mcg": to_mcg("vitamin-a_100g"),
        "vitamin_c_mg": to_mg("vitamin-c_100g"),
        "vitamin_d_mcg": to_mcg("vitamin-d_100g"),
        "vitamin_e_mg": to_mg("vitamin-e_100g"),
        "vitamin_k_mcg": to_mcg("vitamin-k_100g"),
        "vitamin_b1_mg": to_mg("vitamin-b1_100g"),
        "vitamin_b2_mg": to_mg("vitamin-b2_100g"),
        "vitamin_b3_mg": to_mg("vitamin-pp_100g") or to_mg("vitamin-b3_100g"),
        "vitamin_b6_mg": to_mg("vitamin-b6_100g"),
        "vitamin_b9_mcg": to_mcg("vitamin-b9_100g"),
        "vitamin_b12_mcg": to_mcg("vitamin-b12_100g"),
        "iron_mg": to_mg("iron_100g"),
        "calcium_mg": to_mg("calcium_100g"),
        "magnesium_mg": to_mg("magnesium_100g"),
        "zinc_mg": to_mg("zinc_100g"),
        "potassium_mg": to_mg("potassium_100g"),
        "phosphorus_mg": to_mg("phosphorus_100g"),
        "selenium_mcg": to_mcg("selenium_100g"),
        "sodium_mg": sodium_mg,
        "sugar_g": round(float(nutr.get("sugars_100g") or 0), 1),
        "caffeine_mg": to_mg("caffeine_100g"),
        "cholesterol_mg": to_mg("cholesterol_100g"),
        "saturated_fat_g": round(float(nutr.get("saturated-fat_100g") or 0), 1),
    }


def insert_food_log_row(
    conn: Any,
    user_id: int,
    log_date: str,
    meal_type: str,
    data: dict[str, Any],
    source_override: str | None = None,
) -> int:
    """Shared helper to insert a food log with full macro and micronutrient columns."""
    now_iso = db.utc_now_iso()
    if meal_type not in ("breakfast", "lunch", "dinner", "snack"):
        meal_type = "snack"
    cols_sql = ", ".join(db.MICRONUTRIENT_COLUMNS)
    placeholders = ", ".join("?" for _ in db.MICRONUTRIENT_COLUMNS)
    cur = conn.execute(
        f"""
        INSERT INTO food_logs (
            user_id, log_date, meal_type, food_name, serving,
            calories, protein_g, carbs_g, fat_g, fiber_g,
            {cols_sql},
            source, is_favorite, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {placeholders}, ?, ?, ?, ?)
        """,
        (
            user_id,
            log_date,
            meal_type,
            str(data.get("food_name") or "")[:100],
            str(data.get("serving") or "1 serving")[:60],
            max(0, int(round(float(data.get("calories") or 0)))),
            max(0.0, round(float(data.get("protein_g") or 0), 1)),
            max(0.0, round(float(data.get("carbs_g") or 0), 1)),
            max(0.0, round(float(data.get("fat_g") or 0), 1)),
            max(0.0, round(float(data.get("fiber_g") or 0), 1)),
            *[max(0.0, round(float(data.get(col) or 0), 2)) for col in db.MICRONUTRIENT_COLUMNS],
            str(source_override or data.get("source") or "manual")[:20],
            1 if data.get("is_favorite") else 0,
            now_iso,
            now_iso,
        ),
    )
    return int(cur.lastrowid)


# -------------------------
# Food Search & Logging
# -------------------------


def build_off_food_item(
    p: dict[str, Any], off_host: str, code_override: str | None = None
) -> dict[str, Any] | None:
    """Normalize an Open Food Facts product cleanly around its 100g/100ml nutrient base."""
    name = (p.get("product_name") or "").strip()
    if not name and not code_override:
        return None
    nutr = p.get("nutriments") or {}
    kcal = nutr.get("energy-kcal_100g") or nutr.get("energy-kcal") or 0
    if not kcal and not code_override:
        return None

    brand = (p.get("brands") or "").split(",")[0].strip()
    label = f"{name} ({brand})" if (name and brand) else (name or f"Product {code_override}")
    raw_srv = str(p.get("serving_size") or p.get("quantity") or "").strip()
    hint_text = f"{raw_srv} {label}".lower()
    is_liquid = bool(
        re.search(
            r"(?:\d\s*(?:ml|ltr|ltrs|litre|litres|liter|liters|l\b)|\b(?:ml|ltr|litre|liter|milk|amul\s+gold|amul\s+taaza|amul\s+shakti|toned|full\s+cream|doodh|lassi|chaas|buttermilk|juice|drink|coffee|chai|tea|soda|water|oil|ghee)\b)",
            hint_text,
        )
    )
    base_unit = "ml" if is_liquid else "g"

    return {
        "name": label[:80],
        "cuisine": "indian" if off_host.startswith("in.") else "packaged",
        "region": "packaged",
        "food_group": "packaged",
        "serving": f"100 {base_unit}",
        "serving_grams": 100.0,
        "base_amount": 100,
        "base_unit": base_unit,
        "package_serving": raw_srv[:40],
        "calories": int(round(float(kcal or 0))),
        "protein_g": round(float(nutr.get("proteins_100g") or 0), 1),
        "carbs_g": round(float(nutr.get("carbohydrates_100g") or 0), 1),
        "fat_g": round(float(nutr.get("fat_100g") or 0), 1),
        "fiber_g": round(float(nutr.get("fiber_100g") or 0), 1),
        **extract_off_nutrients(nutr),
        "barcode": code_override or p.get("code") or "",
        "source": "openfoodfacts_in" if off_host.startswith("in.") else "openfoodfacts",
        "verification": "external_off",
        "verification_label": "Open Food Facts IN" if off_host.startswith("in.") else "Open Food Facts",
        "verified": False,
    }


_SEARCH_SYNONYMS = {
    "panner": "paneer",
    "panir": "paneer",
    "paner": "paneer",
    "pneer": "paneer",
    "sabji": "sabzi",
    "subji": "sabzi",
    "subzi": "sabzi",
    "bhaji": "sabzi",
    "alu": "aloo",
    "aaloo": "aloo",
    "batata": "aloo",
    "daal": "dal",
    "dahl": "dal",
    "roti": "roti",
    "rotis": "roti",
    "chapati": "roti",
    "chapathi": "roti",
    "phulka": "roti",
    "parantha": "paratha",
    "parotta": "paratha",
    "pratha": "paratha",
    "chawal": "rice",
    "chaval": "rice",
    "bhat": "rice",
    "chhole": "chole",
    "chana": "chickpeas",
    "dahi": "dahi",
    "curd": "dahi",
    "yogurt": "dahi",
    "doodh": "milk",
    "dudh": "milk",
    "anda": "egg",
    "ande": "egg",
    "omelet": "omelette",
    "murgh": "chicken",
    "murg": "chicken",
    "chiken": "chicken",
    "biriyani": "biryani",
    "pulav": "pulao",
    "pilaf": "pulao",
    "pau": "pav",
    "pao": "pav",
    "khichadi": "khichdi",
    "bhujiya": "bhujia",
    "chai": "chai",
    "tea": "chai",
    "kela": "banana",
    "seb": "apple",
    "tamatar": "tomato",
    "pyaz": "onion",
    "palak": "spinach",
    "gobi": "cauliflower",
    "gobhi": "cauliflower",
    "chaas": "buttermilk",
    "mattha": "buttermilk",
    "taak": "buttermilk",
    "wada": "vada",
    "poori": "puri",
    "chowmein": "noodles",
    "momo": "momos",
    "dumpling": "momos",
    "dumplings": "momos",
}
_SEARCH_STOPWORDS = {"ki", "ka", "ke", "wali", "wala", "with", "and", "or", "in", "the", "of", "a", "an"}


def normalize_search_tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    out: list[str] = []
    for w in words:
        if w in _SEARCH_STOPWORDS:
            continue
        out.append(_SEARCH_SYNONYMS.get(w, w))
    return out


def score_food_match(item: dict[str, Any], q_tokens: list[str], raw_q: str) -> float:
    if not q_tokens:
        return 1.0
    name_l = item["name"].lower()
    hay = (
        f"{name_l} {item.get('cuisine', '')} {item.get('food_group', '')} "
        f"{item.get('region', '').replace('_', ' ')} {item.get('serving', '').lower()} "
        f"{item.get('ingredients', '')} {item.get('aliases', '')}"
    )
    hay_tokens = normalize_search_tokens(hay)
    if raw_q and raw_q in name_l:
        return 120.0 if name_l.startswith(raw_q) else 100.0
    score = 0.0
    matched = 0
    for qt in q_tokens:
        if any(qt in ht for ht in hay_tokens):
            score += 36.0
            matched += 1
        else:
            best_sim = max((SequenceMatcher(None, qt, ht).ratio() for ht in hay_tokens), default=0.0)
            if best_sim >= 0.65:
                score += best_sim * 28.0
                matched += 1
    if matched == len(q_tokens):
        score += 38.0
    return score


def build_usda_food_item(f: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a USDA FoodData Central food item around 100g/100ml."""
    desc = str(f.get("description") or "").strip()
    if not desc:
        return None
    brand = str(f.get("brandOwner") or f.get("brandName") or "").strip()
    label = f"{desc.title()} ({brand})" if brand and brand.lower() not in desc.lower() else desc.title()

    nmap: dict[str, float] = {}
    for n in f.get("foodNutrients", []):
        num = str(n.get("nutrientNumber") or "")
        val = n.get("value")
        if num and val is not None:
            try:
                nmap[num] = float(val)
            except (TypeError, ValueError):
                pass

    kcal = int(round(nmap.get("208") or nmap.get("957") or nmap.get("958") or 0))
    prot = round(nmap.get("203", 0.0), 1)
    fat = round(nmap.get("204", 0.0), 1)
    carbs = round(nmap.get("205", 0.0), 1)
    if kcal <= 0 and prot <= 0 and carbs <= 0 and fat <= 0:
        return None

    hint = f"{label} {f.get('servingSizeUnit') or ''}".lower()
    is_liq = bool(re.search(r"\b(?:ml|litre|liter|milk|lassi|chaas|juice|drink|coffee|chai|tea|soup|water)\b", hint))
    unit = "ml" if is_liq else "g"

    return {
        "name": label[:80],
        "cuisine": "indian" if any(k in hint for k in ("aloo", "paneer", "dal", "roti", "naan", "curry", "masala", "samosa", "dosa", "idli", "chana", "rajma", "biryani", "lassi")) else "global",
        "region": "usda",
        "food_group": "beverages" if is_liq else "mains",
        "serving": f"100 {unit}",
        "serving_grams": 100.0,
        "base_amount": 100,
        "base_unit": unit,
        "calories": kcal,
        "protein_g": prot,
        "carbs_g": carbs,
        "fat_g": fat,
        "fiber_g": round(nmap.get("291", 0.0), 1),
        "vitamin_a_mcg": round(nmap.get("320", 0.0), 1),
        "vitamin_c_mg": round(nmap.get("401", 0.0), 1),
        "vitamin_d_mcg": round(nmap.get("328", 0.0), 1),
        "vitamin_e_mg": round(nmap.get("323", 0.0), 1),
        "vitamin_k_mcg": round(nmap.get("430", 0.0), 1),
        "vitamin_b1_mg": round(nmap.get("404", 0.0), 2),
        "vitamin_b2_mg": round(nmap.get("405", 0.0), 2),
        "vitamin_b3_mg": round(nmap.get("406", 0.0), 1),
        "vitamin_b6_mg": round(nmap.get("415", 0.0), 2),
        "vitamin_b9_mcg": round(nmap.get("435") or nmap.get("417") or 0.0, 1),
        "vitamin_b12_mcg": round(nmap.get("418", 0.0), 2),
        "iron_mg": round(nmap.get("303", 0.0), 1),
        "calcium_mg": round(nmap.get("301", 0.0), 1),
        "magnesium_mg": round(nmap.get("304", 0.0), 1),
        "zinc_mg": round(nmap.get("309", 0.0), 1),
        "potassium_mg": round(nmap.get("306", 0.0), 1),
        "phosphorus_mg": round(nmap.get("305", 0.0), 1),
        "selenium_mcg": round(nmap.get("317", 0.0), 1),
        "sodium_mg": round(nmap.get("307", 0.0), 1),
        "sugar_g": round(nmap.get("269", 0.0), 1),
        "caffeine_mg": round(nmap.get("262", 0.0), 1),
        "cholesterol_mg": round(nmap.get("601", 0.0), 1),
        "saturated_fat_g": round(nmap.get("606", 0.0), 1),
        "barcode": "",
        "source": "usda_fdc",
        "verification": "usda_reference",
        "verification_label": "USDA FoodData Central",
        "verified": True,
        "_rel": 28.0,
    }


def fetch_usda_foods(query_text: str) -> list[dict[str, Any]]:
    """Query official USDA FoodData Central public API (DEMO_KEY or USDA_API_KEY)."""
    api_key = os.environ.get("USDA_API_KEY", "DEMO_KEY").strip() or "DEMO_KEY"
    try:
        resp = requests.get(
            "https://api.nal.usda.gov/fdc/v1/foods/search",
            params={"api_key": api_key, "query": query_text, "pageSize": 10},
            timeout=3.8,
            headers={"User-Agent": "FitNetics-App/5.0"},
        )
        if not resp.ok:
            return []
        out: list[dict[str, Any]] = []
        for f in resp.json().get("foods", []):
            item = build_usda_food_item(f)
            if item:
                out.append(item)
        return out
    except requests.RequestException:
        return []


_FATSECRET_TOKEN_CACHE: dict[str, Any] = {"token": "", "expires_at": 0.0, "last_error": ""}


def get_fatsecret_token() -> str:
    """Fetch & cache OAuth 2.0 Client Credentials token from FatSecret if configured in .env."""
    cid = os.environ.get("FATSECRET_CLIENT_ID", "").strip()
    csec = os.environ.get("FATSECRET_CLIENT_SECRET", "").strip()
    if not cid or not csec:
        return ""
    now_ts = time.time()
    if _FATSECRET_TOKEN_CACHE["token"] and now_ts < _FATSECRET_TOKEN_CACHE["expires_at"] - 60:
        return _FATSECRET_TOKEN_CACHE["token"]
    try:
        r = requests.post(
            "https://oauth.fatsecret.com/connect/token",
            data={"grant_type": "client_credentials", "scope": "basic"},
            auth=(cid, csec),
            timeout=4.0,
        )
        if not r.ok:
            _FATSECRET_TOKEN_CACHE["last_error"] = f"HTTP {r.status_code}"
            return ""
        payload = r.json()
        tok = str(payload.get("access_token") or "")
        exp = float(payload.get("expires_in") or 3600)
        if tok:
            _FATSECRET_TOKEN_CACHE["token"] = tok
            _FATSECRET_TOKEN_CACHE["expires_at"] = now_ts + exp
            _FATSECRET_TOKEN_CACHE["last_error"] = ""
        return tok
    except requests.RequestException as exc:
        _FATSECRET_TOKEN_CACHE["last_error"] = str(exc)
        return ""


def parse_fatsecret_description(desc: str) -> dict[str, Any] | None:
    """Parse FatSecret food_description like 'Per 100g - Calories: 265kcal | Fat: 20.80g | Carbs: 1.20g | Protein: 18.30g'."""
    m_kcal = re.search(r"Calories:\s*([\d.]+)\s*kcal", desc, re.IGNORECASE)
    if not m_kcal:
        return None
    m_fat = re.search(r"Fat:\s*([\d.]+)\s*g", desc, re.IGNORECASE)
    m_carb = re.search(r"Carbs:\s*([\d.]+)\s*g", desc, re.IGNORECASE)
    m_prot = re.search(r"Protein:\s*([\d.]+)\s*g", desc, re.IGNORECASE)
    srv = desc.split(" - ")[0].strip() if " - " in desc else "1 serving"
    srv = re.sub(r"^Per\s+", "", srv, flags=re.IGNORECASE).strip() or "1 serving"
    m_g = re.search(r"([\d.]+)\s*(g|ml|oz)\b", srv, re.IGNORECASE)
    srv_g = float(m_g.group(1)) * (28.3495 if m_g.group(2).lower() == "oz" else 1.0) if m_g else 100.0
    return {
        "serving": srv,
        "serving_grams": max(1, int(round(srv_g))),
        "calories": int(round(float(m_kcal.group(1)))),
        "protein_g": round(float(m_prot.group(1)), 1) if m_prot else 0.0,
        "carbs_g": round(float(m_carb.group(1)), 1) if m_carb else 0.0,
        "fat_g": round(float(m_fat.group(1)), 1) if m_fat else 0.0,
    }


def fetch_fatsecret_foods(query_text: str) -> list[dict[str, Any]]:
    """Query FatSecret Platform API server-side when configured & IP-whitelisted."""
    tok = get_fatsecret_token()
    if not tok:
        return []
    try:
        resp = requests.get(
            "https://platform.fatsecret.com/rest/server.api",
            params={
                "method": "foods.search",
                "search_expression": query_text,
                "format": "json",
                "max_results": "8",
            },
            headers={"Authorization": f"Bearer {tok}", "User-Agent": "FitNetics-App/5.0"},
            timeout=3.8,
        )
        if not resp.ok:
            _FATSECRET_TOKEN_CACHE["last_error"] = f"HTTP {resp.status_code}"
            return []
        data = resp.json()
        if isinstance(data.get("error"), dict):
            _FATSECRET_TOKEN_CACHE["last_error"] = str(data["error"].get("message") or data["error"])
            return []
        foods_raw = (data.get("foods") or {}).get("food") or []
        if isinstance(foods_raw, dict):
            foods_raw = [foods_raw]
        out: list[dict[str, Any]] = []
        for f in foods_raw:
            parsed = parse_fatsecret_description(str(f.get("food_description") or ""))
            if not parsed:
                continue
            brand = str(f.get("brand_name") or "").strip()
            name = str(f.get("food_name") or "").strip()
            if not name:
                continue
            label = f"{name} ({brand})" if brand and brand.lower() not in name.lower() else name
            out.append(
                {
                    "name": label,
                    "serving": parsed["serving"],
                    "serving_grams": parsed["serving_grams"],
                    "cuisine": "fatsecret",
                    "food_group": "packaged" if brand else "mains",
                    "calories": parsed["calories"],
                    "protein_g": parsed["protein_g"],
                    "carbs_g": parsed["carbs_g"],
                    "fat_g": parsed["fat_g"],
                    "fiber_g": 0.0,
                    "sugar_g": 0.0,
                    "source": "fatsecret",
                    "verification": "usda_reference",
                    "verification_label": "FatSecret API",
                    "verified": False,
                    "_rel": 27.0,
                }
            )
        _FATSECRET_TOKEN_CACHE["last_error"] = ""
        return out
    except requests.RequestException as exc:
        _FATSECRET_TOKEN_CACHE["last_error"] = str(exc)
        return []


def fetch_off_foods(query_text: str, off_host: str) -> list[dict[str, Any]]:
    """Query Open Food Facts India/World search API."""
    try:
        resp = requests.get(
            f"https://{off_host}/cgi/search.pl",
            params={
                "search_terms": query_text,
                "search_simple": 1,
                "action": "process",
                "json": 1,
                "page_size": 8,
                "fields": "product_name,brands,serving_size,quantity,nutriments,code",
            },
            timeout=3.5,
            headers={"User-Agent": "FitNetics-App/5.0"},
        )
        if not resp.ok:
            return []
        out: list[dict[str, Any]] = []
        for p in resp.json().get("products", []):
            item_obj = build_off_food_item(p, off_host)
            if item_obj:
                item_obj["_rel"] = 24.0
                out.append(item_obj)
        return out
    except requests.RequestException:
        return []


@app.route("/api/foods/search", methods=["GET"])
@require_auth
def search_foods() -> Any:
    query = (request.args.get("q") or "").strip()
    cuisine = (request.args.get("cuisine") or "all").strip().lower()
    region = (request.args.get("region") or "all").strip().lower()
    food_group = (request.args.get("food_group") or "all").strip().lower()
    sort_by = (request.args.get("sort") or "relevance").strip().lower()
    provider = (request.args.get("provider") or "world").strip().lower()
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        prof_row = conn.execute("SELECT preferences_json, dietary_preference, allergies FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        user_prefs = normalize_preferences(prof_row["preferences_json"] if prof_row else "{}")
        user_allergies = [a.strip().lower() for a in str(prof_row["allergies"] if prof_row else "").split(",") if a.strip()]
        if len(query) >= 2 and request.args.get("save_recent") == "1":
            conn.execute(
                """
                INSERT INTO recent_searches (user_id, query, searched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, query) DO UPDATE SET searched_at = excluded.searched_at
                """,
                (user_id, query[:80], db.utc_now_iso()),
            )
            conn.commit()

    q_lower = query.lower()
    q_tokens = normalize_search_tokens(query)
    ext_query = " ".join(q_tokens) if q_tokens else query

    def run_local_filter(allow_relaxed_scope: bool = False) -> list[dict[str, Any]]:
        matches: list[dict[str, Any]] = []
        for item in db.CURATED_FOODS:
            item_cuisine = item.get("cuisine", "global")
            if not allow_relaxed_scope and cuisine != "all" and item_cuisine != cuisine:
                continue
            if not allow_relaxed_scope and region != "all" and item.get("region", "") != region:
                continue
            if food_group != "all" and item.get("food_group", "mains") != food_group:
                continue
            rel = score_food_match(item, q_tokens, q_lower)
            if q_tokens and rel <= 0:
                continue
            src_lbl = item.get("region", "indian").replace("_", " ") if item_cuisine == "indian" else item_cuisine
            matches.append(
                {
                    **item,
                    "source": src_lbl,
                    "verification": item.get("verification", "verified_curated"),
                    "verification_label": "Verified Curated",
                    "verified": True,
                    "_rel": rel,
                }
            )
        return matches

    local_matches = run_local_filter(False)
    if not local_matches and q_tokens:
        local_matches = run_local_filter(True)

    remote_matches: list[dict[str, Any]] = []
    allow_online = request.args.get("online", "1") == "1" and user_prefs.get("online_search_enabled", True)
    if len(ext_query) >= 2 and allow_online:
        off_host = "in.openfoodfacts.org" if (provider == "in" or cuisine == "indian") else "world.openfoodfacts.org"
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_usda = pool.submit(fetch_usda_foods, ext_query)
            f_off = pool.submit(fetch_off_foods, ext_query, off_host)
            f_fs = pool.submit(fetch_fatsecret_foods, ext_query)
            remote_matches.extend(f_fs.result())
            remote_matches.extend(f_usda.result())
            remote_matches.extend(f_off.result())

    combined = local_matches + remote_matches
    if sort_by == "fits_remaining":
        rem_kcal = max(50, int(request.args.get("remaining_kcal") or 500))
        fitting = [x for x in combined if int(x.get("calories") or 0) <= rem_kcal]
        if fitting:
            combined = fitting
        combined.sort(
            key=lambda x: (
                -(float(x.get("protein_g") or 0) / max(10, int(x.get("calories") or 50))),
                int(x.get("calories") or 0),
            )
        )
    elif sort_by == "protein_desc":
        combined.sort(key=lambda x: float(x.get("protein_g") or 0), reverse=True)
    elif sort_by == "calories_asc":
        combined.sort(key=lambda x: int(x.get("calories") or 0))
    elif sort_by == "name_asc":
        combined.sort(key=lambda x: str(x.get("name") or "").lower())
    elif sort_by == "indian_first":
        combined.sort(
            key=lambda x: (
                -float(x.get("_rel", 0)),
                0 if x.get("cuisine") == "indian" else 1,
                -float(x.get("protein_g") or 0),
            )
        )
    else:
        combined.sort(
            key=lambda x: (
                -float(x.get("_rel", 0)),
                0 if x.get("verified") else 1,
                -float(x.get("protein_g") or 0),
            )
        )
    for item in combined:
        item.pop("_rel", None)
        if user_allergies:
            hay_alg = f"{item.get('name', '')} {item.get('ingredients', '')} {item.get('aliases', '')}".lower()
            matched_alg = [alg for alg in user_allergies if alg in hay_alg]
            if matched_alg:
                item["allergen_warnings"] = matched_alg

    return jsonify(
        {
            "results": combined[:40],
            "total_curated": len(db.CURATED_FOODS),
            "source": "hybrid_usda_off" if remote_matches else "curated",
        }
    )


@app.route("/api/foods/suggestions", methods=["GET"])
@require_auth
def food_suggestions() -> Any:
    """Fast autocomplete suggestions matching dish names, aliases, and ingredients."""
    q = (request.args.get("q") or "").strip().lower()
    tokens = normalize_search_tokens(q)
    suggestions: list[dict[str, Any]] = []
    for item in db.CURATED_FOODS:
        score = score_food_match(item, tokens, q) if q else 1.0
        if score > 0:
            suggestions.append(
                {
                    "name": item["name"],
                    "cuisine": item.get("cuisine", "global"),
                    "calories": item["calories"],
                    "serving": item["serving"],
                    "score": score,
                }
            )
    suggestions.sort(key=lambda x: (-x["score"], x["name"]))
    return jsonify({"suggestions": suggestions[:8]})


@app.route("/api/foods/recent", methods=["GET", "DELETE"])
@require_auth
def food_recents() -> Any:
    """Fetch or clear user recent searches and frequently logged foods."""
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "DELETE":
            conn.execute("DELETE FROM recent_searches WHERE user_id = ?", (user_id,))
            conn.commit()
            return jsonify({"ok": True, "recent_searches": []})
        recents = [
            r["query"]
            for r in conn.execute(
                "SELECT query FROM recent_searches WHERE user_id = ? ORDER BY searched_at DESC LIMIT 10",
                (user_id,),
            ).fetchall()
        ]
        frequent = [
            dict(r)
            for r in conn.execute(
                """
                SELECT food_name, MAX(serving) AS serving,
                       ROUND(AVG(calories)) AS calories,
                       ROUND(AVG(protein_g), 1) AS protein_g,
                       ROUND(AVG(carbs_g), 1) AS carbs_g,
                       ROUND(AVG(fat_g), 1) AS fat_g,
                       COUNT(*) AS times_logged
                FROM food_logs
                WHERE user_id = ?
                GROUP BY LOWER(food_name)
                ORDER BY times_logged DESC
                LIMIT 8
                """,
                (user_id,),
            ).fetchall()
        ]
    return jsonify({"recent_searches": recents, "frequent_foods": frequent})


@app.route("/api/foods/barcode/<code>", methods=["GET"])
@require_auth
def barcode_lookup(code: str) -> Any:
    clean_code = re.sub(r"\D", "", code)
    for item in db.CURATED_FOODS:
        if item.get("barcode") == clean_code:
            return jsonify({"food": {**item, "source": "indian_db" if item.get("cuisine") == "indian" else "curated"}})

    hosts = ("in.openfoodfacts.org", "world.openfoodfacts.org") if clean_code.startswith("890") else ("world.openfoodfacts.org", "in.openfoodfacts.org")
    for host in hosts:
        try:
            resp = requests.get(
                f"https://{host}/api/v2/product/{clean_code}.json",
                timeout=3.5,
                headers={"User-Agent": "AuraFit-BCA-Project/1.0"},
            )
            if resp.ok:
                payload = resp.json()
                if payload.get("status") == 1:
                    food = build_off_food_item(payload["product"], host, code_override=clean_code)
                    if food:
                        return jsonify({"food": food})
        except requests.RequestException:
            pass

    return jsonify({"error": "Barcode not found in Open Food Facts (India/Global)"}), 404


@app.route("/api/food-logs", methods=["POST"])
@require_auth
def add_food_log() -> Any:
    data = request.get_json(silent=True) or {}
    food_name = (data.get("food_name") or "").strip()
    if not food_name:
        return jsonify({"error": "Food name is required"}), 400

    log_date = parse_iso_date(data.get("log_date"))
    meal_type = data.get("meal_type", "breakfast")
    with db.get_conn() as conn:
        new_id = insert_food_log_row(conn, g.user["user_id"], log_date, meal_type, data)
        conn.commit()
        created = dict(
            conn.execute("SELECT * FROM food_logs WHERE id = ?", (new_id,)).fetchone()
        )
    return jsonify({"food_log": created}), 201


@app.route("/api/food-logs/<int:log_id>", methods=["DELETE", "PATCH"])
@require_auth
def delete_or_update_food_log(log_id: int) -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "DELETE":
            cur = conn.execute(
                "DELETE FROM food_logs WHERE id = ? AND user_id = ?",
                (log_id, user_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Log entry not found"}), 404
            return jsonify({"ok": True})

        row = conn.execute(
            "SELECT * FROM food_logs WHERE id = ? AND user_id = ?",
            (log_id, user_id),
        ).fetchone()
        if not row:
            return jsonify({"error": "Log entry not found"}), 404

        data = request.get_json(silent=True) or {}
        scale = max(0.05, float(data.get("scale") or 1.0))
        serving = str(data.get("serving") or row["serving"])[:60]
        meal_type = data.get("meal_type") or row["meal_type"]
        if meal_type not in ("breakfast", "lunch", "dinner", "snack"):
            meal_type = row["meal_type"]

        updates = {
            "meal_type": meal_type,
            "serving": serving,
            "calories": max(0, int(round(float(row["calories"]) * scale))),
            "protein_g": round(float(row["protein_g"]) * scale, 1),
            "carbs_g": round(float(row["carbs_g"]) * scale, 1),
            "fat_g": round(float(row["fat_g"]) * scale, 1),
            "fiber_g": round(float(row["fiber_g"]) * scale, 1),
            "updated_at": db.utc_now_iso(),
        }
        for col in db.MICRONUTRIENT_COLUMNS:
            updates[col] = round(float(row[col] or 0) * scale, 2)

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE food_logs SET {set_sql} WHERE id = ? AND user_id = ?",
            (*updates.values(), log_id, user_id),
        )
        conn.commit()
        updated = dict(conn.execute("SELECT * FROM food_logs WHERE id = ?", (log_id,)).fetchone())
    return jsonify({"food_log": updated})


@app.route("/api/food-logs/<int:log_id>/favorite", methods=["POST"])
@require_auth
def toggle_favorite_food(log_id: int) -> Any:
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT is_favorite FROM food_logs WHERE id = ? AND user_id = ?",
            (log_id, g.user["user_id"]),
        ).fetchone()
        if not row:
            return jsonify({"error": "Log entry not found"}), 404
        next_val = 0 if row["is_favorite"] else 1
        conn.execute(
            "UPDATE food_logs SET is_favorite = ?, updated_at = ? WHERE id = ?",
            (next_val, db.utc_now_iso(), log_id),
        )
        conn.commit()
    return jsonify({"is_favorite": bool(next_val)})


@app.route("/api/food-logs/copy-yesterday", methods=["POST"])
@require_auth
def copy_yesterday_meals() -> Any:
    data = request.get_json(silent=True) or {}
    target_date = parse_iso_date(data.get("date"))
    prev_date = (date.fromisoformat(target_date) - timedelta(days=1)).isoformat()
    now_iso = db.utc_now_iso()
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        prev_rows = conn.execute(
            "SELECT * FROM food_logs WHERE user_id = ? AND log_date = ?",
            (user_id, prev_date),
        ).fetchall()
        if not prev_rows:
            return jsonify({"copied": 0, "message": "No meals logged yesterday"}), 200
        for row in prev_rows:
            insert_food_log_row(
                conn, user_id, target_date, row["meal_type"], dict(row), source_override="copied"
            )
        conn.commit()
    return jsonify({"copied": len(prev_rows)})


# -------------------------
# Daily Hydration & Weight
# -------------------------


@app.route("/api/metrics", methods=["PUT"])
@require_auth
def update_metrics() -> Any:
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    user_id = g.user["user_id"]
    now_iso = db.utc_now_iso()

    with db.get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM daily_metrics WHERE user_id = ? AND log_date = ?",
            (user_id, log_date),
        ).fetchone()
        profile = conn.execute(
            "SELECT weight_kg FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()

        current_water = existing["water_ml"] if existing else 0
        if "add_water_ml" in data:
            water_ml = max(0, current_water + int(data["add_water_ml"]))
        elif "water_ml" in data:
            water_ml = max(0, int(data["water_ml"]))
        else:
            water_ml = current_water

        weight_kg = (
            float(data["weight_kg"])
            if data.get("weight_kg") is not None
            else (existing["weight_kg"] if existing else profile["weight_kg"])
        )
        mood = str(data.get("mood") or (existing["mood"] if existing else "energized"))[:30]
        notes = str(data.get("notes") if "notes" in data else (existing["notes"] if existing else ""))[:300]

        conn.execute(
            """
            INSERT INTO daily_metrics (user_id, log_date, water_ml, weight_kg, mood, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, log_date) DO UPDATE SET
                water_ml = excluded.water_ml,
                weight_kg = excluded.weight_kg,
                mood = excluded.mood,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (user_id, log_date, water_ml, weight_kg, mood, notes, now_iso),
        )
        if data.get("weight_kg") is not None and log_date == date.today().isoformat():
            conn.execute(
                "UPDATE profiles SET weight_kg = ?, updated_at = ? WHERE user_id = ?",
                (weight_kg, now_iso, user_id),
            )
        conn.commit()
        row = dict(
            conn.execute(
                "SELECT * FROM daily_metrics WHERE user_id = ? AND log_date = ?",
                (user_id, log_date),
            ).fetchone()
        )
    return jsonify({"metrics": row})


# -------------------------
# Smartwatch & Wearable Sync
# -------------------------


def upsert_wearable_record(
    conn: Any, user_id: int, log_date: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Insert or update daily smartwatch telemetry."""
    now_iso = db.utc_now_iso()
    steps = max(0, int(float(payload.get("steps") or 0)))
    # If active_calories omitted, estimate ~0.04 kcal per step + workout burn
    workout_minutes = max(0, int(float(payload.get("workout_minutes") or 0)))
    raw_kcal = payload.get("active_calories")
    active_calories = (
        max(0, int(float(raw_kcal)))
        if raw_kcal is not None
        else int(round(steps * 0.042 + workout_minutes * 6.5))
    )
    avg_hr = max(40, min(220, int(float(payload.get("avg_hr") or 74))))
    resting_hr = max(35, min(140, int(float(payload.get("resting_hr") or 58))))
    sleep_hours = max(0.0, min(24.0, round(float(payload.get("sleep_hours") or 7.2), 1)))
    workout_type = str(payload.get("workout_type") or "Walking")[:40]
    device_name = str(payload.get("device_name") or "Smartwatch Sync")[:60]

    conn.execute(
        """
        INSERT INTO wearable_logs (
            user_id, log_date, steps, active_calories, avg_hr, resting_hr,
            sleep_hours, workout_minutes, workout_type, device_name, synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, log_date) DO UPDATE SET
            steps = excluded.steps,
            active_calories = excluded.active_calories,
            avg_hr = excluded.avg_hr,
            resting_hr = excluded.resting_hr,
            sleep_hours = excluded.sleep_hours,
            workout_minutes = excluded.workout_minutes,
            workout_type = excluded.workout_type,
            device_name = excluded.device_name,
            synced_at = excluded.synced_at
        """,
        (
            user_id,
            log_date,
            steps,
            active_calories,
            avg_hr,
            resting_hr,
            sleep_hours,
            workout_minutes,
            workout_type,
            device_name,
            now_iso,
        ),
    )
    return dict(
        conn.execute(
            "SELECT * FROM wearable_logs WHERE user_id = ? AND log_date = ?",
            (user_id, log_date),
        ).fetchone()
    )


@app.route("/api/wearable", methods=["PUT"])
@require_auth
def save_wearable() -> Any:
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    with db.get_conn() as conn:
        row = upsert_wearable_record(conn, g.user["user_id"], log_date, data)
        conn.commit()
    return jsonify({"wearable": row})


@app.route("/api/wearable/simulate", methods=["POST"])
@require_auth
def simulate_wearable_sync() -> Any:
    """Simulate a live smartwatch Bluetooth sync bump for quick demos."""
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        current = conn.execute(
            "SELECT * FROM wearable_logs WHERE user_id = ? AND log_date = ?",
            (user_id, log_date),
        ).fetchone()
        base_steps = current["steps"] if current else 4800
        base_workout = current["workout_minutes"] if current else 15
        new_steps = min(22000, base_steps + random.randint(1200, 2600))
        new_workout = min(150, base_workout + random.randint(10, 20))
        active_kcal = int(round(new_steps * 0.041 + new_workout * 4.2))
        payload = {
            "steps": new_steps,
            "active_calories": active_kcal,
            "avg_hr": random.randint(74, 88),
            "resting_hr": random.randint(55, 61),
            "sleep_hours": round(random.uniform(7.0, 8.1), 1),
            "workout_minutes": new_workout,
            "workout_type": data.get("workout_type") or random.choice(["Brisk Walk", "Running", "Strength", "Cycling"]),
            "device_name": data.get("device_name") or "AuraWatch S3 (BLE Sync)",
        }
        row = upsert_wearable_record(conn, user_id, log_date, payload)
        conn.commit()
    return jsonify({"wearable": row})


@app.route("/api/wearable/import", methods=["POST"])
@require_auth
def import_wearable_csv_or_json() -> Any:
    """Import smartwatch history from CSV or JSON export."""
    data = request.get_json(silent=True) or {}
    raw_text = (data.get("raw") or "").strip()
    device_name = (data.get("device_name") or "Imported Watch").strip()
    if not raw_text:
        return jsonify({"error": "Paste CSV or JSON export data first"}), 400

    records: list[dict[str, Any]] = []
    if raw_text.startswith("[") or raw_text.startswith("{"):
        try:
            parsed = json.loads(raw_text)
            records = parsed if isinstance(parsed, list) else [parsed]
        except json.JSONDecodeError as exc:
            return jsonify({"error": f"Invalid JSON: {exc}"}), 400
    else:
        reader = csv.DictReader(io.StringIO(raw_text))
        for r in reader:
            records.append({k.strip().lower(): v.strip() for k, v in r.items() if k})

    if not records:
        return jsonify({"error": "No valid rows found in import"}), 400

    imported = 0
    with db.get_conn() as conn:
        for rec in records[:60]:
            d = parse_iso_date(rec.get("date") or rec.get("log_date"))
            rec.setdefault("device_name", device_name)
            upsert_wearable_record(conn, g.user["user_id"], d, rec)
            imported += 1
        conn.commit()
    return jsonify({"imported": imported})


# -------------------------
# Nutrition & Wearable Analytics Reports
# -------------------------


def build_analytics_report(stats: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic analytics summary strictly from actual logged meals and telemetry."""
    days_logged = int(stats.get("days_logged", 0))
    period_days = int(stats.get("period_days", 7))
    incomplete_days = max(0, period_days - days_logged)
    target_kcal = stats["targets"]["daily_calories"]
    avg_in = stats["averages"]["calories_in"]
    avg_burn = stats["averages"]["active_calories"]
    net_avg = avg_in - avg_burn
    protein = stats["averages"]["protein_g"]
    protein_target = stats["targets"]["protein_g"]
    steps = stats["averages"]["steps"]
    sleep = stats["averages"]["sleep_hours"]
    water = stats["averages"]["water_ml"]

    if days_logged == 0:
        return {
            "wellness_score": 0,
            "headline": "Insufficient Logged Data for Period",
            "data_quality": f"0 of {period_days} days logged — record meals to compute real calorie & micronutrient averages.",
            "summary": (
                f"No meals were recorded in the last {period_days} days. Nutrition targets are set to "
                f"{target_kcal} kcal and {protein_target}g protein/day."
            ),
            "macro_analysis": {
                "calorie_balance": "No meal logs recorded for this window.",
                "protein_status": "Log at least 2 days of food to measure protein consistency.",
                "carb_fat_split": "Carbohydrates, fat, fiber, and sugar averages appear once meals are logged.",
            },
            "wearable_insights": {
                "activity": f"Wearable averages: {steps:,} steps/day and {stats['averages']['workout_minutes']} active mins/day.",
                "recovery": f"Sleep averaged {sleep} hrs/night and logged hydration averaged {water} ml/day.",
            },
            "micronutrient_alerts": {
                "over_limit": ["Insufficient meal data to evaluate upper limits."],
                "low_nutrients": ["Log meals to measure Vitamin C, D, B12, Iron, and Calcium."],
            },
            "action_items": [
                "Log breakfast, lunch, dinner, and snacks for at least 3 consecutive days.",
                f"Aim toward your {protein_target}g daily protein target using your Recipe Builder.",
                f"Hydrate with at least {stats['targets']['water_ml_target']} ml water daily.",
            ],
            "next_week_focus": "Build a 5-day food diary baseline for accurate trend tracking.",
        }

    cal_diff = abs(avg_in - target_kcal)
    score = 72
    if cal_diff <= 220:
        score += 10
    if protein >= protein_target * 0.85:
        score += 8
    if steps >= 8000:
        score += 6
    if sleep >= 7.0:
        score += 4
    score = max(45, min(97, score))

    protein_pct = int(round((protein / max(1, protein_target)) * 100))
    gap_note = (
        f"Note: {incomplete_days} of {period_days} days had no food logs and were excluded from meal averages."
        if incomplete_days > 0
        else f"Complete tracking across all {period_days} days."
    )
    return {
        "wellness_score": score,
        "headline": (
            "On-Target Calorie Balance & Solid Output"
            if net_avg <= target_kcal
            else "Intake Above Daily Budget — Review High-Density Meals"
        ),
        "data_quality": gap_note,
        "incomplete_days": incomplete_days,
        "logged_days": days_logged,
        "frequent_foods": stats.get("frequent_foods", []),
        "summary": (
            f"Across {days_logged} logged day(s) in the last {period_days} days, average food intake was "
            f"{avg_in} kcal/day with {avg_burn} kcal/day active burn (net {net_avg} kcal/day vs {target_kcal} kcal target). "
            f"Average fiber was {stats['averages'].get('fiber_g', 0)}g and sugar {stats['averages'].get('sugar_g', 0)}g/day. "
            f"{gap_note}"
        ),
        "macro_analysis": {
            "calorie_balance": (
                f"Average intake ({avg_in} kcal) vs target ({target_kcal} kcal) leaves a "
                f"{target_kcal - net_avg:+d} kcal net balance including wearable burn."
            ),
            "protein_status": (
                f"Averaging {protein}g protein/day ({protein_pct}% of your {protein_target}g goal). "
                + (
                    "Consistent muscle-supporting intake."
                    if protein_pct >= 85
                    else "Add 1 scoop whey, paneer, or 2 eggs to hit your protein target."
                )
            ),
            "carb_fat_split": (
                f"Carbs averaged {stats['averages']['carbs_g']}g, Fats {stats['averages']['fat_g']}g, "
                f"and Fiber {stats['averages'].get('fiber_g', 0)}g per logged day."
            ),
        },
        "wearable_insights": {
            "activity": (
                f"Daily steps averaged {steps:,} with {stats['averages']['workout_minutes']} active workout mins/day "
                f"and average HR {stats['averages']['avg_hr']} bpm."
            ),
            "recovery": (
                f"Sleep averaged {sleep} hrs/night and hydration averaged {water} ml/day."
            ),
        },
        "micronutrient_alerts": build_micro_report_lines(stats),
        "action_items": [
            (
                f"Increase hydration from {water} ml toward {stats['targets']['water_ml_target']} ml/day."
                if water < stats["targets"]["water_ml_target"]
                else "Maintain your daily hydration consistency."
            ),
            (
                f"Close your protein gap (+{max(15, protein_target - round(protein))}g/day) across main meals."
                if protein < protein_target * 0.9
                else "Protein consistency is on target — keep balanced spacing across meals."
            ),
            (
                f"Add +{max(1000, stats['targets']['steps_target'] - steps)} daily steps to reach {stats['targets']['steps_target']:,}/day."
                if steps < stats["targets"]["steps_target"]
                else "Step count exceeds daily target — prioritize recovery sleep."
            ),
        ],
        "next_week_focus": (
            f"Target {target_kcal} kcal intake, {protein_target}g protein, and {stats['targets']['steps_target']:,} steps/day."
        ),
    }


def build_micro_report_lines(stats: dict[str, Any]) -> dict[str, Any]:
    """Summarize actual micronutrient adequacy and over-limit intake."""
    avgs = stats.get("averages", {})
    excesses = []
    if avgs.get("caffeine_mg", 0) > 400:
        excesses.append(f"Caffeine averaged {avgs['caffeine_mg']} mg/day (over 400 mg limit).")
    if avgs.get("sodium_mg", 0) > 2300:
        excesses.append(f"Sodium averaged {avgs['sodium_mg']} mg/day (over 2,300 mg limit).")
    if avgs.get("sugar_g", 0) > 36:
        excesses.append(f"Sugar averaged {avgs['sugar_g']} g/day (above 36 g target).")
    if avgs.get("cholesterol_mg", 0) > 300:
        excesses.append(f"Cholesterol averaged {avgs['cholesterol_mg']} mg/day (over 300 mg limit).")

    gaps = []
    if avgs.get("fiber_g", 0) < 22:
        gaps.append(f"Fiber ({avgs.get('fiber_g', 0)} g vs 28 g)")
    if avgs.get("vitamin_c_mg", 0) < 60:
        gaps.append(f"Vitamin C ({avgs.get('vitamin_c_mg', 0)} mg vs 75-90 mg)")
    if avgs.get("vitamin_d_mcg", 0) < 10:
        gaps.append(f"Vitamin D ({avgs.get('vitamin_d_mcg', 0)} mcg vs 15 mcg)")
    if avgs.get("vitamin_b12_mcg", 0) < 1.8:
        gaps.append(f"Vitamin B12 ({avgs.get('vitamin_b12_mcg', 0)} mcg vs 2.4 mcg)")
    if avgs.get("calcium_mg", 0) < 700:
        gaps.append(f"Calcium ({avgs.get('calcium_mg', 0)} mg vs 1000 mg)")
    if avgs.get("iron_mg", 0) < 8:
        gaps.append(f"Iron ({avgs.get('iron_mg', 0)} mg vs 14-18 mg)")

    return {
        "over_limit": excesses if excesses else ["No daily upper limits (caffeine, sodium, sugar, cholesterol) exceeded on logged days."],
        "low_nutrients": gaps if gaps else ["Tracked vitamins and minerals meet baseline targets."],
    }


@app.route("/api/reports/history", methods=["GET"])
@require_auth
def list_analytics_reports() -> Any:
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, period_days, model_used, report_json, created_at
            FROM ai_reports
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 8
            """,
            (g.user["user_id"],),
        ).fetchall()
    reports = [
        {
            "id": r["id"],
            "period_days": r["period_days"],
            "engine": r["model_used"],
            "report": json.loads(r["report_json"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return jsonify({"reports": reports})


@app.route("/api/reports/generate", methods=["POST"])
@require_auth
def generate_analytics_report() -> Any:
    data = request.get_json(silent=True) or {}
    period_days = max(3, min(30, int(data.get("period_days") or 7)))
    user_id = g.user["user_id"]
    end_d = date.today()
    start_d = end_d - timedelta(days=period_days - 1)

    with db.get_conn() as conn:
        profile = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        micro_select = ", ".join(f"SUM({col}) AS {col}" for col in db.MICRONUTRIENT_COLUMNS)
        food_days = conn.execute(
            f"""
            SELECT log_date,
                   SUM(calories) AS calories,
                   SUM(protein_g) AS protein_g,
                   SUM(carbs_g) AS carbs_g,
                   SUM(fat_g) AS fat_g,
                   SUM(fiber_g) AS fiber_g,
                   {micro_select}
            FROM food_logs
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            GROUP BY log_date
            ORDER BY log_date ASC
            """,
            (user_id, start_d.isoformat(), end_d.isoformat()),
        ).fetchall()
        top_foods = conn.execute(
            """
            SELECT food_name, COUNT(*) AS times, ROUND(AVG(calories)) AS avg_kcal
            FROM food_logs
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            GROUP BY LOWER(food_name)
            ORDER BY times DESC
            LIMIT 6
            """,
            (user_id, start_d.isoformat(), end_d.isoformat()),
        ).fetchall()
        wearables = conn.execute(
            """
            SELECT log_date, steps, active_calories, avg_hr, resting_hr, sleep_hours, workout_minutes, workout_type
            FROM wearable_logs
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            """,
            (user_id, start_d.isoformat(), end_d.isoformat()),
        ).fetchall()
        metrics = conn.execute(
            """
            SELECT log_date, water_ml, weight_kg
            FROM daily_metrics
            WHERE user_id = ? AND log_date BETWEEN ? AND ?
            ORDER BY log_date ASC
            """,
            (user_id, start_d.isoformat(), end_d.isoformat()),
        ).fetchall()

    n_food = max(1, len(food_days))
    n_wear = max(1, len(wearables))
    n_met = max(1, len(metrics))
    weights = [m["weight_kg"] for m in metrics if m["weight_kg"]]

    stats = {
        "period_days": period_days,
        "days_logged": len(food_days),
        "goal": profile["goal"],
        "weight_start_kg": weights[0] if weights else profile["weight_kg"],
        "weight_latest_kg": weights[-1] if weights else profile["weight_kg"],
        "targets": {
            "daily_calories": profile["daily_calories"],
            "protein_g": profile["protein_g"],
            "carbs_g": profile["carbs_g"],
            "fat_g": profile["fat_g"],
            "water_ml_target": profile["water_ml_target"],
            "steps_target": profile["steps_target"],
        },
        "averages": {
            "calories_in": int(round(sum(r["calories"] for r in food_days) / n_food)) if food_days else 0,
            "protein_g": round(sum(r["protein_g"] for r in food_days) / n_food, 1) if food_days else 0.0,
            "carbs_g": round(sum(r["carbs_g"] for r in food_days) / n_food, 1) if food_days else 0.0,
            "fat_g": round(sum(r["fat_g"] for r in food_days) / n_food, 1) if food_days else 0.0,
            "fiber_g": round(sum(r["fiber_g"] for r in food_days) / n_food, 1) if food_days else 0.0,
            **{
                col: (round(sum(float(r[col] or 0) for r in food_days) / n_food, 1) if food_days else 0.0)
                for col in db.MICRONUTRIENT_COLUMNS
            },
            "steps": int(round(sum(r["steps"] for r in wearables) / n_wear)) if wearables else 0,
            "active_calories": int(round(sum(r["active_calories"] for r in wearables) / n_wear)) if wearables else 0,
            "avg_hr": int(round(sum(r["avg_hr"] for r in wearables) / n_wear)) if wearables else 0,
            "sleep_hours": round(sum(r["sleep_hours"] for r in wearables) / n_wear, 1) if wearables else 0.0,
            "workout_minutes": int(round(sum(r["workout_minutes"] for r in wearables) / n_wear)) if wearables else 0,
            "water_ml": int(round(sum(r["water_ml"] for r in metrics) / n_met)) if metrics else 0,
        },
        "frequent_foods": [dict(r) for r in top_foods],
    }

    engine_name = "FitNetics Deterministic Analytics Engine"
    report_obj = build_analytics_report(stats)
    now_iso = db.utc_now_iso()
    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO ai_reports (user_id, period_days, model_used, report_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, period_days, engine_name, json.dumps(report_obj), now_iso),
        )
        conn.commit()
        report_id = cur.lastrowid

    return jsonify(
        {
            "id": report_id,
            "period_days": period_days,
            "engine": engine_name,
            "stats": stats,
            "report": report_obj,
            "created_at": now_iso,
        }
    )


# -------------------------
# Weekly Grocery & Meal Prep Generator
# -------------------------


def build_grocery_plan(profile: dict[str, Any], diet_pref: str, frequent_names: list[str]) -> dict[str, Any]:
    """Generate a tailored weekly grocery list & prep guide from goal, diet preference & top foods."""
    goal_label = {
        "lose": "Fat Loss",
        "lean_lose": "Lean Cut",
        "maintain": "Maintenance",
        "gain": "Lean Muscle Gain",
    }.get(profile["goal"], "Balanced Fitness")

    protein_items = {
        "vegan": [
            "Extra-Firm Tofu (800g)",
            "Yellow Moong & Masoor Dal (1.5 kg)",
            "Kabuli Chana & Rajma (1 kg)",
            "Soy Chunks / Soya Granules (400g)",
            "Roasted Peanuts & Pumpkin Seeds (400g)",
        ],
        "vegetarian": [
            "Fresh Low-Fat Paneer (750g)",
            "Plain Curd / Greek Yogurt (1.5 kg)",
            "Yellow Moong & Toor Dal (1.2 kg)",
            "Besan & Kabuli Chana (1 kg)",
            "Whey Protein or Roasted Chana (500g)",
        ],
        "high_protein": [
            "Chicken Breast (1.2 kg) or Paneer (800g)",
            "Whole Eggs (30-pack)",
            "Unsweetened Whey Isolate (1 tub)",
            "Greek Yogurt / Skim Milk (2 L)",
            "Moong Dal & Black Chana (1 kg)",
        ],
    }.get(
        diet_pref,
        [
            "Eggs (24-pack) or Tofu (600g)",
            "Fresh Paneer (600g) / Chicken Breast (1 kg)",
            "Plain Curd / Yogurt (1 kg)",
            "Yellow Moong & Toor Dal (1 kg)",
            "Roasted Chana / Peanut Butter (500g)",
        ],
    )

    fav_note = f" (incorporating your staples: {', '.join(frequent_names[:3])})" if frequent_names else ""
    return {
        "plan_title": f"7-Day {goal_label} Grocery & Prep Plan ({diet_pref.replace('_', ' ').title()})",
        "daily_targets_summary": (
            f"{profile['daily_calories']} kcal · {profile['protein_g']}g P · "
            f"{profile['carbs_g']}g C · {profile['fat_g']}g F{fav_note}"
        ),
        "categories": [
            {"name": "Protein Foundation", "items": protein_items},
            {
                "name": "Grains, Lentils & Produce",
                "items": [
                    "Whole Wheat Chakki Atta (2 kg) & Rolled Oats (1 kg)",
                    "Basmati or Brown Rice (1 kg) & Poha (500g)",
                    "Spinach, Broccoli, Onions, Tomatoes, Potatoes",
                    "Bananas (1 dozen), Apples (6 pcs) & Citrus",
                ],
            },
            {
                "name": "Healthy Fats, Seeds & Pantry",
                "items": [
                    "Chia, Pumpkin & Flax Seeds (250g mix)",
                    "Almonds / Walnuts (250g)",
                    "Olive Oil / Mustard Oil / Desi Ghee",
                    "Ginger, Garlic, Lemon, Cumin & Garam Masala",
                ],
            },
        ],
        "meal_prep_ideas": [
            "Batch-soak chickpeas/rajma every Sunday so home curries cook in under 15 minutes.",
            "Pre-mix dry seed jars (chia + pumpkin + flax) in your Recipe Builder for 1-tap breakfast topping.",
            "Prep versatile Paneer or Tofu Rice Bowls for quick high-protein lunches.",
        ],
    }


@app.route("/api/reports/grocery-plan", methods=["POST"])
@require_auth
def generate_grocery_plan() -> Any:
    data = request.get_json(silent=True) or {}
    diet_pref = (data.get("diet_pref") or "balanced").strip().lower()
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        profile = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        favs = conn.execute(
            "SELECT food_name FROM food_logs WHERE user_id = ? GROUP BY LOWER(food_name) ORDER BY COUNT(*) DESC LIMIT 5",
            (user_id,),
        ).fetchall()

    plan = build_grocery_plan(profile, diet_pref, [f["food_name"] for f in favs])
    return jsonify({"plan": plan, "engine": "FitNetics Smart Grocery Planner"})


# -------------------------
# LAN Discovery & Cloud Backup Sync
# -------------------------


def detect_lan_ip() -> str:
    """Return local Wi-Fi IPv4 address for pairing Android devices."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


@app.route("/api/network-info", methods=["GET"])
@require_auth
def network_info() -> Any:
    port = int(os.environ.get("AURAFIT_PORT", "5050"))
    ip = detect_lan_ip()
    return jsonify({"lan_ip": ip, "port": port, "lan_url": f"http://{ip}:{port}"})


@app.route("/api/sync/export", methods=["GET"])
@require_auth
def export_backup() -> Any:
    """Export all user logs as a portable JSON bundle for cloud backup or migration."""
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        profile = sanitize_profile(
            dict(conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone())
        )
        foods = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM food_logs WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        ]
        wearables = [
            dict(r)
            for r in conn.execute(
                "SELECT log_date, steps, active_calories, avg_hr, resting_hr, sleep_hours, workout_minutes, workout_type, device_name FROM wearable_logs WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        ]
        metrics = [
            dict(r)
            for r in conn.execute(
                "SELECT log_date, water_ml, weight_kg, mood, notes FROM daily_metrics WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        ]
    return jsonify(
        {
            "exported_at": db.utc_now_iso(),
            "email": g.user["email"],
            "profile": profile,
            "food_logs": foods,
            "wearable_logs": wearables,
            "daily_metrics": metrics,
        }
    )


@app.route("/api/sync/import", methods=["POST"])
@require_auth
def import_backup() -> Any:
    """Restore/merge exported wearable and metric records into the signed-in account."""
    data = request.get_json(silent=True) or {}
    user_id = g.user["user_id"]
    now_iso = db.utc_now_iso()
    imported_counts = {"food_logs": 0, "wearable_logs": 0, "daily_metrics": 0}

    with db.get_conn() as conn:
        for f in data.get("food_logs", [])[:500]:
            if not f.get("food_name"):
                continue
            insert_food_log_row(
                conn,
                user_id,
                parse_iso_date(f.get("log_date")),
                f.get("meal_type", "snack"),
                f,
                source_override="backup",
            )
            imported_counts["food_logs"] += 1

        for w in data.get("wearable_logs", [])[:365]:
            upsert_wearable_record(conn, user_id, parse_iso_date(w.get("log_date")), w)
            imported_counts["wearable_logs"] += 1

        for m in data.get("daily_metrics", [])[:365]:
            conn.execute(
                """
                INSERT INTO daily_metrics (user_id, log_date, water_ml, weight_kg, mood, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, log_date) DO UPDATE SET
                    water_ml = excluded.water_ml,
                    weight_kg = excluded.weight_kg,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    parse_iso_date(m.get("log_date")),
                    int(m.get("water_ml") or 0),
                    m.get("weight_kg"),
                    str(m.get("mood") or "energized"),
                    str(m.get("notes") or ""),
                    now_iso,
                ),
            )
            imported_counts["daily_metrics"] += 1
        conn.commit()

    return jsonify({"imported": imported_counts})


# -------------------------
# Gym Workout Tracker & Personal Records (PRs)
# -------------------------


@app.route("/api/workouts", methods=["GET", "POST"])
@require_auth
def workouts_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "GET":
            selected_date = parse_iso_date(request.args.get("date"))
            day_logs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM workout_logs WHERE user_id = ? AND log_date = ? ORDER BY id DESC",
                    (user_id, selected_date),
                ).fetchall()
            ]
            history = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM workout_logs WHERE user_id = ? ORDER BY log_date DESC, id DESC LIMIT 30",
                    (user_id,),
                ).fetchall()
            ]
            prs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT exercise_name, muscle_group,
                           MAX(weight_kg) AS max_weight_kg,
                           MAX(est_1rm_kg) AS best_1rm_kg,
                           MAX(volume_kg) AS best_volume_kg,
                           COUNT(*) AS sessions
                    FROM workout_logs
                    WHERE user_id = ?
                    GROUP BY LOWER(exercise_name)
                    ORDER BY best_1rm_kg DESC
                    """,
                    (user_id,),
                ).fetchall()
            ]
            return jsonify({"day_logs": day_logs, "history": history, "prs": prs})

        data = request.get_json(silent=True) or {}
        ex_name = (data.get("exercise_name") or "").strip()
        if not ex_name:
            return jsonify({"error": "Exercise name is required"}), 400

        log_date = parse_iso_date(data.get("log_date"))
        muscle_group = str(data.get("muscle_group") or "Full Body")[:40]
        sets = max(1, int(data.get("sets") or 3))
        reps = max(1, int(data.get("reps") or 10))
        weight_kg = max(0.0, round(float(data.get("weight_kg") or 0), 1))
        rest_sec = max(0, int(data.get("rest_sec") or 90))
        notes = str(data.get("notes") or "")[:200]

        volume_kg = round(sets * reps * weight_kg, 1)
        est_1rm_kg = round(weight_kg * (1.0 + (reps / 30.0)), 1) if weight_kg > 0 else 0.0

        prev_best = conn.execute(
            "SELECT MAX(est_1rm_kg) AS best FROM workout_logs WHERE user_id = ? AND LOWER(exercise_name) = LOWER(?)",
            (user_id, ex_name),
        ).fetchone()
        is_new_pr = est_1rm_kg > 0 and (
            not prev_best or prev_best["best"] is None or est_1rm_kg > float(prev_best["best"])
        )

        now_iso = db.utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO workout_logs (
                user_id, log_date, exercise_name, muscle_group, sets, reps,
                weight_kg, rest_sec, volume_kg, est_1rm_kg, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                log_date,
                ex_name[:80],
                muscle_group,
                sets,
                reps,
                weight_kg,
                rest_sec,
                volume_kg,
                est_1rm_kg,
                notes,
                now_iso,
            ),
        )
        conn.commit()
        created = dict(
            conn.execute("SELECT * FROM workout_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
        )
    return jsonify({"workout": created, "is_new_pr": is_new_pr}), 201


@app.route("/api/workouts/<int:workout_id>", methods=["DELETE"])
@require_auth
def delete_workout(workout_id: int) -> Any:
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM workout_logs WHERE id = ? AND user_id = ?",
            (workout_id, g.user["user_id"]),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Workout log not found"}), 404
    return jsonify({"ok": True})


# -------------------------
# Body Measurements & Composition
# -------------------------


def estimate_navy_body_fat(
    gender: str,
    height_cm: float,
    waist_cm: float | None,
    neck_cm: float | None,
    hips_cm: float | None,
) -> float | None:
    """Compute US Navy body fat % estimate when tape measurements are available."""
    if not height_cm or not waist_cm or not neck_cm:
        return None
    try:
        if gender == "female" and hips_cm and (waist_cm + hips_cm - neck_cm) > 0:
            val = 163.205 * math.log10(waist_cm + hips_cm - neck_cm) - 97.684 * math.log10(height_cm) - 78.387
            return round(max(6.0, min(55.0, val)), 1)
        if (waist_cm - neck_cm) > 0:
            val = 86.010 * math.log10(waist_cm - neck_cm) - 70.041 * math.log10(height_cm) + 36.76
            return round(max(4.0, min(50.0, val)), 1)
    except ValueError:
        pass
    return None


@app.route("/api/measurements", methods=["GET", "PUT"])
@require_auth
def measurements_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        profile = dict(
            conn.execute("SELECT height_cm, gender FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM body_measurements WHERE user_id = ? ORDER BY log_date DESC LIMIT 24",
                    (user_id,),
                ).fetchall()
            ]
            latest = rows[0] if rows else None
            prev = rows[1] if len(rows) > 1 else None
            whtr = (
                round(latest["waist_cm"] / max(100.0, profile["height_cm"]), 2)
                if latest and latest.get("waist_cm")
                else None
            )
            return jsonify(
                {
                    "measurements": rows,
                    "latest": latest,
                    "previous": prev,
                    "waist_to_height_ratio": whtr,
                }
            )

        data = request.get_json(silent=True) or {}
        log_date = parse_iso_date(data.get("log_date"))

        def num_or_none(k: str) -> float | None:
            v = data.get(k)
            if v is None or str(v).strip() == "":
                return None
            return round(float(v), 1)

        waist = num_or_none("waist_cm")
        chest = num_or_none("chest_cm")
        arms = num_or_none("arms_cm")
        hips = num_or_none("hips_cm")
        thighs = num_or_none("thighs_cm")
        neck = num_or_none("neck_cm")
        bf = estimate_navy_body_fat(profile["gender"], profile["height_cm"], waist, neck, hips)

        conn.execute(
            """
            INSERT INTO body_measurements (
                user_id, log_date, waist_cm, chest_cm, arms_cm, hips_cm, thighs_cm, neck_cm, body_fat_pct, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, log_date) DO UPDATE SET
                waist_cm = excluded.waist_cm,
                chest_cm = excluded.chest_cm,
                arms_cm = excluded.arms_cm,
                hips_cm = excluded.hips_cm,
                thighs_cm = excluded.thighs_cm,
                neck_cm = excluded.neck_cm,
                body_fat_pct = excluded.body_fat_pct
            """,
            (user_id, log_date, waist, chest, arms, hips, thighs, neck, bf, db.utc_now_iso()),
        )
        conn.commit()
        saved = dict(
            conn.execute(
                "SELECT * FROM body_measurements WHERE user_id = ? AND log_date = ?",
                (user_id, log_date),
            ).fetchone()
        )
    return jsonify({"measurement": saved})


@app.route("/api/measurements/<int:meas_id>", methods=["DELETE"])
@require_auth
def delete_measurement(meas_id: int) -> Any:
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM body_measurements WHERE id = ? AND user_id = ?",
            (meas_id, g.user["user_id"]),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Measurement not found"}), 404
    return jsonify({"ok": True})


# -------------------------
# Social Challenges & Live Leaderboard
# -------------------------


@app.route("/api/challenges", methods=["GET", "POST"])
@require_auth
def challenges_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            title = (data.get("title") or "").strip()
            if not title:
                return jsonify({"error": "Challenge title is required"}), 400
            metric = data.get("metric", "steps")
            if metric not in ("steps", "volume", "logs"):
                metric = "steps"
            target_value = max(1, int(data.get("target_value") or 50000))
            code = f"AF{secrets.token_hex(3).upper()}"
            now_iso = db.utc_now_iso()
            cur = conn.execute(
                "INSERT INTO challenges (title, metric, target_value, invite_code, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (title[:80], metric, target_value, code, user_id, now_iso),
            )
            cid = cur.lastrowid
            conn.execute(
                "INSERT OR IGNORE INTO challenge_members (challenge_id, user_id, joined_at) VALUES (?, ?, ?)",
                (cid, user_id, now_iso),
            )
            conn.commit()
            return jsonify({"id": cid, "invite_code": code}), 201

        end_d = date.today()
        start_7 = (end_d - timedelta(days=6)).isoformat()
        start_14 = (end_d - timedelta(days=13)).isoformat()
        end_iso = end_d.isoformat()

        challenge_rows = conn.execute(
            "SELECT * FROM challenges ORDER BY id ASC"
        ).fetchall()
        results = []
        for ch in challenge_rows:
            cid = ch["id"]
            members = conn.execute(
                """
                SELECT u.id AS user_id, u.name
                FROM challenge_members cm
                JOIN users u ON u.id = cm.user_id
                WHERE cm.challenge_id = ?
                """,
                (cid,),
            ).fetchall()
            leaderboard = []
            joined = False
            for m in members:
                uid = m["user_id"]
                if uid == user_id:
                    joined = True
                if ch["metric"] == "steps":
                    row = conn.execute(
                        "SELECT COALESCE(SUM(steps), 0) AS score FROM wearable_logs WHERE user_id = ? AND log_date BETWEEN ? AND ?",
                        (uid, start_7, end_iso),
                    ).fetchone()
                elif ch["metric"] == "volume":
                    row = conn.execute(
                        "SELECT COALESCE(ROUND(SUM(volume_kg)), 0) AS score FROM workout_logs WHERE user_id = ? AND log_date BETWEEN ? AND ?",
                        (uid, start_7, end_iso),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT COUNT(*) AS score FROM food_logs WHERE user_id = ? AND log_date BETWEEN ? AND ?",
                        (uid, start_14, end_iso),
                    ).fetchone()
                score = int(row["score"] or 0)
                leaderboard.append(
                    {
                        "user_id": uid,
                        "name": m["name"],
                        "score": score,
                        "pct": min(100, round((score / max(1, ch["target_value"])) * 100)),
                        "is_me": uid == user_id,
                    }
                )
            leaderboard.sort(key=lambda x: x["score"], reverse=True)
            for idx, entry in enumerate(leaderboard, start=1):
                entry["rank"] = idx
            results.append(
                {
                    **dict(ch),
                    "joined": joined,
                    "leaderboard": leaderboard,
                }
            )
    return jsonify({"challenges": results})


@app.route("/api/challenges/join", methods=["POST"])
@require_auth
def join_challenge() -> Any:
    data = request.get_json(silent=True) or {}
    code = (data.get("invite_code") or "").strip().upper()
    cid = data.get("challenge_id")
    with db.get_conn() as conn:
        if code:
            row = conn.execute("SELECT id FROM challenges WHERE invite_code = ?", (code,)).fetchone()
        else:
            row = conn.execute("SELECT id FROM challenges WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify({"error": "Challenge or invite code not found"}), 404
        conn.execute(
            "INSERT OR IGNORE INTO challenge_members (challenge_id, user_id, joined_at) VALUES (?, ?, ?)",
            (row["id"], g.user["user_id"], db.utc_now_iso()),
        )
        conn.commit()
    return jsonify({"ok": True, "challenge_id": row["id"]})


# -------------------------
# Professional Recipe Builder (Full CRUD & Unit Conversion)
# -------------------------

UNIT_WEIGHT_GRAMS = {
    "g": 1.0,
    "gram": 1.0,
    "grams": 1.0,
    "kg": 1000.0,
    "ml": 1.0,
    "l": 1000.0,
    "liter": 1000.0,
    "oz": 28.3495,
    "tbsp": 15.0,
    "tsp": 5.0,
    "cup": 200.0,
    "cups": 200.0,
    "katori": 150.0,
    "glass": 250.0,
}


def compute_ingredient_scale(ing: dict[str, Any]) -> float:
    """Convert an ingredient's (amount, unit) or qty multiplier against its base serving_grams."""
    if "amount" in ing and ing.get("unit"):
        amt = max(0.0, float(ing.get("amount") or 0.0))
        unit = str(ing.get("unit") or "serving").strip().lower()
        base_g = max(
            1.0,
            float(ing.get("base_grams") or ing.get("serving_grams") or 100.0),
        )
        if unit in ("piece", "pieces", "pc", "pcs", "serving", "servings", "unit", "pack"):
            return amt
        grams_per_unit = UNIT_WEIGHT_GRAMS.get(unit)
        if grams_per_unit is not None:
            return (amt * grams_per_unit) / base_g
        return amt
    return max(0.0, float(ing.get("qty") or 1.0))


def compute_recipe_nutrition(
    ingredients: list[dict[str, Any]], servings: int
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Calculate total recipe nutrition, per-serving nutrition, and normalized stored ingredients."""
    div = max(1, servings)
    sums: dict[str, float] = {
        "calories": 0.0,
        "protein_g": 0.0,
        "carbs_g": 0.0,
        "fat_g": 0.0,
        "fiber_g": 0.0,
        **{col: 0.0 for col in db.MICRONUTRIENT_COLUMNS},
    }
    normalized_ings: list[dict[str, Any]] = []
    for ing in ingredients:
        scale = compute_ingredient_scale(ing)
        base_g = max(1.0, float(ing.get("base_grams") or ing.get("serving_grams") or 100.0))
        amount = float(ing.get("amount")) if "amount" in ing and ing.get("amount") is not None else round(scale * base_g, 1)
        unit = str(ing.get("unit") or "g").strip() or "g"

        ing_kcal = float(ing.get("calories") or 0.0)
        ing_p = float(ing.get("protein_g") or 0.0)
        ing_c = float(ing.get("carbs_g") or 0.0)
        ing_f = float(ing.get("fat_g") or 0.0)
        ing_fib = float(ing.get("fiber_g") or 0.0)

        for k in sums:
            sums[k] += float(ing.get(k) or 0.0) * scale

        rec_ing: dict[str, Any] = {
            "name": str(ing.get("name") or "Ingredient")[:80],
            "serving": str(ing.get("serving") or f"{base_g:g}g")[:40],
            "base_grams": round(base_g, 1),
            "amount": round(amount, 2),
            "unit": unit[:16],
            "qty": round(scale, 4),
            "calories": round(ing_kcal, 1),
            "protein_g": round(ing_p, 1),
            "carbs_g": round(ing_c, 1),
            "fat_g": round(ing_f, 1),
            "fiber_g": round(ing_fib, 1),
            "sugar_g": round(float(ing.get("sugar_g") or 0.0), 1),
            "scaled_calories": round(ing_kcal * scale),
            "scaled_protein_g": round(ing_p * scale, 1),
            "scaled_carbs_g": round(ing_c * scale, 1),
            "scaled_fat_g": round(ing_f * scale, 1),
            "scaled_fiber_g": round(ing_fib * scale, 1),
            "scaled_sugar_g": round(float(ing.get("sugar_g") or 0.0) * scale, 1),
        }
        for col in db.MICRONUTRIENT_COLUMNS:
            if col != "sugar_g":
                val = float(ing.get(col) or 0.0)
                if val:
                    rec_ing[col] = round(val, 2)
        normalized_ings.append(rec_ing)

    total_nutrition: dict[str, Any] = {
        "calories": int(round(sums["calories"])),
        "protein_g": round(sums["protein_g"], 1),
        "carbs_g": round(sums["carbs_g"], 1),
        "fat_g": round(sums["fat_g"], 1),
        "fiber_g": round(sums["fiber_g"], 1),
        **{col: round(sums[col], 1) for col in db.MICRONUTRIENT_COLUMNS},
    }
    per_serving: dict[str, Any] = {
        "calories": int(round(sums["calories"] / div)),
        "protein_g": round(sums["protein_g"] / div, 1),
        "carbs_g": round(sums["carbs_g"] / div, 1),
        "fat_g": round(sums["fat_g"] / div, 1),
        "fiber_g": round(sums["fiber_g"] / div, 1),
        **{col: round(sums[col] / div, 1) for col in db.MICRONUTRIENT_COLUMNS},
    }
    return total_nutrition, per_serving, normalized_ings


def format_recipe_row(r: Any) -> dict[str, Any]:
    ings = json.loads(r["ingredients_json"])
    per_srv = json.loads(r["per_serving_json"])
    raw_tot = r["total_nutrition_json"] if "total_nutrition_json" in r.keys() else "{}"
    tot = json.loads(raw_tot) if raw_tot and raw_tot != "{}" else {
        k: round(float(v or 0) * max(1, int(r["servings"])), 1)
        for k, v in per_srv.items()
        if isinstance(v, (int, float))
    }
    if "calories" in tot:
        tot["calories"] = int(round(tot["calories"]))
    return {
        "id": r["id"],
        "recipe_name": r["recipe_name"],
        "description": r["description"] if "description" in r.keys() else "",
        "cuisine": r["cuisine"] if "cuisine" in r.keys() else "indian",
        "meal_type": r["meal_type"] if "meal_type" in r.keys() else "lunch",
        "prep_minutes": int(r["prep_minutes"]) if "prep_minutes" in r.keys() else 10,
        "cook_minutes": int(r["cook_minutes"]) if "cook_minutes" in r.keys() else 15,
        "servings": int(r["servings"]),
        "instructions": r["instructions"] if "instructions" in r.keys() else "",
        "image_data": r["image_data"] if "image_data" in r.keys() else "",
        "ingredients": ings,
        "total_nutrition": tot,
        "per_serving": per_srv,
        "times_logged": int(r["times_logged"]) if "times_logged" in r.keys() else 0,
        "total_servings_logged": float(r["total_servings_logged"]) if "total_servings_logged" in r.keys() else 0.0,
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


@app.route("/api/recipes", methods=["GET", "POST"])
@require_auth
def recipes_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "GET":
            q = (request.args.get("q") or "").strip().lower()
            cuisine_f = (request.args.get("cuisine") or "all").strip().lower()
            rows = conn.execute(
                "SELECT * FROM saved_recipes WHERE user_id = ? ORDER BY updated_at DESC, id DESC",
                (user_id,),
            ).fetchall()
            recipes = [format_recipe_row(r) for r in rows]
            if cuisine_f != "all":
                recipes = [r for r in recipes if r["cuisine"].lower() == cuisine_f]
            if q:
                recipes = [
                    r
                    for r in recipes
                    if q in r["recipe_name"].lower()
                    or q in r["description"].lower()
                    or any(q in str(i.get("name", "")).lower() for i in r["ingredients"])
                ]
            return jsonify({"recipes": recipes})

        data = request.get_json(silent=True) or {}
        recipe_name = (data.get("recipe_name") or "").strip()
        ingredients = data.get("ingredients") or []
        servings = max(1, int(data.get("servings") or 1))
        if not recipe_name or not isinstance(ingredients, list) or not ingredients:
            return jsonify({"error": "Recipe name and at least 1 ingredient are required"}), 400

        total_nutr, per_serving, compact_ings = compute_recipe_nutrition(ingredients, servings)
        now_iso = db.utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO saved_recipes (
                user_id, recipe_name, description, cuisine, meal_type,
                prep_minutes, cook_minutes, servings, instructions, image_data,
                ingredients_json, total_nutrition_json, per_serving_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                recipe_name[:120],
                str(data.get("description") or "").strip()[:500],
                str(data.get("cuisine") or "indian").strip().lower()[:40],
                str(data.get("meal_type") or "lunch").strip().lower()[:30],
                max(0, int(data.get("prep_minutes") or 0)),
                max(0, int(data.get("cook_minutes") or 0)),
                servings,
                str(data.get("instructions") or "").strip()[:4000],
                validate_safe_image_data_url(data.get("image_data")),
                json.dumps(compact_ings),
                json.dumps(total_nutr),
                json.dumps(per_serving),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM saved_recipes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"recipe": format_recipe_row(created)}), 201


@app.route("/api/recipes/<int:recipe_id>", methods=["PUT", "DELETE"])
@require_auth
def recipe_detail_endpoint(recipe_id: int) -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "DELETE":
            cur = conn.execute(
                "DELETE FROM saved_recipes WHERE id = ? AND user_id = ?",
                (recipe_id, user_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Recipe not found"}), 404
            return jsonify({"ok": True})

        existing = conn.execute(
            "SELECT * FROM saved_recipes WHERE id = ? AND user_id = ?",
            (recipe_id, user_id),
        ).fetchone()
        if not existing:
            return jsonify({"error": "Recipe not found"}), 404

        data = request.get_json(silent=True) or {}
        recipe_name = (data.get("recipe_name") or existing["recipe_name"]).strip()
        ingredients = data.get("ingredients") if isinstance(data.get("ingredients"), list) else json.loads(existing["ingredients_json"])
        servings = max(1, int(data.get("servings") or existing["servings"]))
        if not recipe_name or not ingredients:
            return jsonify({"error": "Recipe name and at least 1 ingredient are required"}), 400

        total_nutr, per_serving, compact_ings = compute_recipe_nutrition(ingredients, servings)
        now_iso = db.utc_now_iso()
        conn.execute(
            """
            UPDATE saved_recipes SET
                recipe_name = ?, description = ?, cuisine = ?, meal_type = ?,
                prep_minutes = ?, cook_minutes = ?, servings = ?, instructions = ?,
                image_data = ?, ingredients_json = ?, total_nutrition_json = ?,
                per_serving_json = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                recipe_name[:120],
                str(data.get("description") if "description" in data else existing["description"]).strip()[:500],
                str(data.get("cuisine") or existing["cuisine"]).strip().lower()[:40],
                str(data.get("meal_type") or existing["meal_type"]).strip().lower()[:30],
                max(0, int(data.get("prep_minutes") if "prep_minutes" in data else existing["prep_minutes"])),
                max(0, int(data.get("cook_minutes") if "cook_minutes" in data else existing["cook_minutes"])),
                servings,
                str(data.get("instructions") if "instructions" in data else existing["instructions"]).strip()[:4000],
                (
                    validate_safe_image_data_url(data.get("image_data"))
                    if "image_data" in data
                    else str(existing["image_data"] or "")
                ),
                json.dumps(compact_ings),
                json.dumps(total_nutr),
                json.dumps(per_serving),
                now_iso,
                recipe_id,
                user_id,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM saved_recipes WHERE id = ?", (recipe_id,)).fetchone()
    return jsonify({"recipe": format_recipe_row(updated)})


@app.route("/api/recipes/<int:recipe_id>/duplicate", methods=["POST"])
@require_auth
def duplicate_recipe(recipe_id: int) -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        src = conn.execute(
            "SELECT * FROM saved_recipes WHERE id = ? AND user_id = ?",
            (recipe_id, user_id),
        ).fetchone()
        if not src:
            return jsonify({"error": "Recipe not found"}), 404
        now_iso = db.utc_now_iso()
        copy_name = f"Copy of {src['recipe_name']}"[:120]
        cur = conn.execute(
            """
            INSERT INTO saved_recipes (
                user_id, recipe_name, description, cuisine, meal_type,
                prep_minutes, cook_minutes, servings, instructions, image_data,
                ingredients_json, total_nutrition_json, per_serving_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                copy_name,
                src["description"],
                src["cuisine"],
                src["meal_type"],
                src["prep_minutes"],
                src["cook_minutes"],
                src["servings"],
                src["instructions"],
                src["image_data"],
                src["ingredients_json"],
                src["total_nutrition_json"],
                src["per_serving_json"],
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM saved_recipes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"recipe": format_recipe_row(created)}), 201


@app.route("/api/recipes/<int:recipe_id>/log", methods=["POST"])
@require_auth
def log_saved_recipe(recipe_id: int) -> Any:
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    meal_type = data.get("meal_type", "lunch")
    mult = max(0.25, float(data.get("servings_consumed") or data.get("multiplier") or 1.0))

    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM saved_recipes WHERE id = ? AND user_id = ?",
            (recipe_id, g.user["user_id"]),
        ).fetchone()
        if not row:
            return jsonify({"error": "Saved recipe not found"}), 404
        per = json.loads(row["per_serving_json"])
        payload: dict[str, Any] = {
            "food_name": row["recipe_name"],
            "serving": f"{mult:g} serving" if mult == 1.0 else f"{mult:g} servings (recipe)",
            "calories": round(float(per.get("calories", 0)) * mult),
            "protein_g": round(float(per.get("protein_g", 0)) * mult, 1),
            "carbs_g": round(float(per.get("carbs_g", 0)) * mult, 1),
            "fat_g": round(float(per.get("fat_g", 0)) * mult, 1),
            "fiber_g": round(float(per.get("fiber_g", 0)) * mult, 1),
        }
        for col in db.MICRONUTRIENT_COLUMNS:
            payload[col] = round(float(per.get(col) or 0) * mult, 1)

        new_id = insert_food_log_row(
            conn, g.user["user_id"], log_date, meal_type, payload, source_override="recipe"
        )
        conn.execute(
            """
            UPDATE saved_recipes
            SET times_logged = times_logged + 1,
                total_servings_logged = ROUND(total_servings_logged + ?, 2),
                updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (mult, db.utc_now_iso(), recipe_id, g.user["user_id"]),
        )
        conn.commit()
        created = dict(conn.execute("SELECT * FROM food_logs WHERE id = ?", (new_id,)).fetchone())
    return jsonify({"food_log": created}), 201


# -------------------------
# Intermittent Fasting Timer, Meal Presets & CSV Export
# -------------------------


@app.route("/api/fasting", methods=["POST"])
@require_auth
def toggle_fasting() -> Any:
    data = request.get_json(silent=True) or {}
    action = data.get("action", "toggle")
    goal_hours = max(10, min(24, int(data.get("goal_hours") or 16)))
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT fasting_start_iso, fasting_goal_hours FROM profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        cur_start = row["fasting_start_iso"] if row else ""
        if action == "start" or (action == "toggle" and not cur_start):
            next_start = db.utc_now_iso()
        elif action == "stop" or (action == "toggle" and cur_start):
            next_start = ""
        else:
            next_start = cur_start
        conn.execute(
            "UPDATE profiles SET fasting_start_iso = ?, fasting_goal_hours = ?, updated_at = ? WHERE user_id = ?",
            (next_start, goal_hours, db.utc_now_iso(), user_id),
        )
        conn.commit()
    return jsonify({"fasting_start_iso": next_start, "fasting_goal_hours": goal_hours})


@app.route("/api/meals/save-preset", methods=["POST"])
@require_auth
def save_meal_as_preset() -> Any:
    """Save all foods in a specific meal slot (e.g. Breakfast) as a reusable 1-tap preset."""
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    meal_type = data.get("meal_type", "breakfast")
    preset_name = (data.get("preset_name") or f"My {meal_type.title()}").strip()[:80]
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM food_logs WHERE user_id = ? AND log_date = ? AND meal_type = ?",
                (user_id, log_date, meal_type),
            ).fetchall()
        ]
        if not rows:
            return jsonify({"error": f"No items logged in {meal_type} to save"}), 400

        ingredients = [{**r, "name": r["food_name"], "qty": 1.0} for r in rows]
        per_serving = compute_recipe_totals(ingredients, 1)
        compact = [
            {
                "name": r["food_name"],
                "serving": r["serving"],
                "qty": 1.0,
                "calories": r["calories"],
                "protein_g": r["protein_g"],
            }
            for r in rows
        ]
        now_iso = db.utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO saved_recipes (
                user_id, recipe_name, servings, ingredients_json, per_serving_json, created_at, updated_at
            ) VALUES (?, ?, 1, ?, ?, ?, ?)
            """,
            (user_id, preset_name, json.dumps(compact), json.dumps(per_serving), now_iso, now_iso),
        )
        conn.commit()
        rid = cur.lastrowid
    return jsonify({"id": rid, "recipe_name": preset_name, "per_serving": per_serving}), 201


@app.route("/api/export/csv", methods=["GET"])
@require_auth
def export_foods_csv() -> Any:
    """Export all logged foods with macros, vitamins, caffeine & sodium as CSV."""
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM food_logs WHERE user_id = ? ORDER BY log_date DESC, id DESC",
            (g.user["user_id"],),
        ).fetchall()

    out = io.StringIO()
    cols = [
        "log_date", "meal_type", "food_name", "serving",
        "calories", "protein_g", "carbs_g", "fat_g", "fiber_g",
        *db.MICRONUTRIENT_COLUMNS,
    ]
    writer = csv.writer(out)
    writer.writerow(cols)
    for r in rows:
        writer.writerow([safe_csv_cell(r[c]) for c in cols])

    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=fitnetics-nutrition-logs.csv"},
    )


# -------------------------
# Admin Console (RBAC, Analytics, Users, Releases, Announcements & Audit Trail)
# -------------------------


@app.route("/api/admin/overview", methods=["GET"])
@require_roles("support", "admin", "super_admin")
def admin_overview() -> Any:
    """Real-time database statistics, DAU/WAU/MAU, growth series & feature usage."""
    today_dt = date.today()
    today_s = today_dt.isoformat()
    wau_s = (today_dt - timedelta(days=6)).isoformat()
    mau_s = (today_dt - timedelta(days=29)).isoformat()
    with db.get_conn() as conn:
        totals = conn.execute(
            """
            SELECT COUNT(*) AS total_users,
                   SUM(CASE WHEN is_guest = 0 AND account_status != 'system_peer' THEN 1 ELSE 0 END) AS registered_users,
                   SUM(CASE WHEN is_guest = 1 THEN 1 ELSE 0 END) AS guest_users,
                   SUM(CASE WHEN account_status = 'suspended' THEN 1 ELSE 0 END) AS suspended_users,
                   SUM(CASE WHEN email_verified = 1 THEN 1 ELSE 0 END) AS verified_users,
                   SUM(CASE WHEN substr(last_active_at, 1, 10) = ? THEN 1 ELSE 0 END) AS dau,
                   SUM(CASE WHEN substr(last_active_at, 1, 10) >= ? THEN 1 ELSE 0 END) AS wau,
                   SUM(CASE WHEN substr(last_active_at, 1, 10) >= ? THEN 1 ELSE 0 END) AS mau,
                   SUM(CASE WHEN substr(created_at, 1, 10) >= ? AND is_guest = 0 AND account_status != 'system_peer' THEN 1 ELSE 0 END) AS new_7d
            FROM users WHERE account_status != 'system_peer'
            """,
            (today_s, wau_s, mau_s, wau_s),
        ).fetchone()
        food_count = conn.execute("SELECT COUNT(*) AS c FROM food_logs").fetchone()["c"]
        recipe_count = conn.execute("SELECT COUNT(*) AS c FROM saved_recipes").fetchone()["c"]
        workout_count = conn.execute("SELECT COUNT(*) AS c FROM workout_logs").fetchone()["c"]
        report_count = conn.execute("SELECT COUNT(*) AS c FROM ai_reports").fetchone()["c"]
        meas_count = conn.execute("SELECT COUNT(*) AS c FROM body_measurements").fetchone()["c"]
        session_count = conn.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"]

        trend_rows = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS regs
            FROM users
            WHERE substr(created_at, 1, 10) >= ? AND account_status != 'system_peer'
            GROUP BY day ORDER BY day ASC
            """,
            ((today_dt - timedelta(days=13)).isoformat(),),
        ).fetchall()
        meal_trend = conn.execute(
            """
            SELECT log_date AS day, COUNT(*) AS logs
            FROM food_logs
            WHERE log_date >= ?
            GROUP BY log_date ORDER BY log_date ASC
            """,
            ((today_dt - timedelta(days=13)).isoformat(),),
        ).fetchall()

    reg_map = {r["day"]: r["regs"] for r in trend_rows}
    meal_map = {r["day"]: r["logs"] for r in meal_trend}
    growth_series = []
    for i in range(13, -1, -1):
        d_s = (today_dt - timedelta(days=i)).isoformat()
        growth_series.append({"date": d_s, "registrations": reg_map.get(d_s, 0), "food_logs": meal_map.get(d_s, 0)})

    return jsonify(
        {
            "overview": {
                "total_users": totals["total_users"] or 0,
                "registered_users": totals["registered_users"] or 0,
                "guest_users": totals["guest_users"] or 0,
                "suspended_users": totals["suspended_users"] or 0,
                "verified_users": totals["verified_users"] or 0,
                "dau": totals["dau"] or 0,
                "wau": totals["wau"] or 0,
                "mau": totals["mau"] or 0,
                "new_7d": totals["new_7d"] or 0,
                "total_food_logs": food_count,
                "total_recipes": recipe_count,
                "total_workouts": workout_count,
                "total_reports": report_count,
                "total_measurements": meas_count,
                "active_sessions": session_count,
            },
            "feature_usage": [
                {"feature": "Food Diary Logs", "count": food_count},
                {"feature": "Saved Recipes", "count": recipe_count},
                {"feature": "Gym Workouts", "count": workout_count},
                {"feature": "Body Measurements", "count": meas_count},
                {"feature": "Analytics Reports", "count": report_count},
            ],
            "growth_series": growth_series,
            "viewer_role": g.user.get("role", "admin"),
        }
    )


@app.route("/api/admin/users", methods=["GET"])
@require_roles("support", "admin", "super_admin")
def admin_list_users() -> Any:
    """List users with status, verification, activity summary & counts (zero credentials exposed)."""
    q = (request.args.get("q") or "").strip().lower()
    flt = (request.args.get("filter") or "all").strip().lower()
    sort_by = (request.args.get("sort") or "newest").strip().lower()

    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.email, u.name, u.is_admin, u.role, u.is_guest,
                   u.account_status, u.email_verified, u.mfa_enabled,
                   u.failed_login_attempts, u.last_login_at, u.last_active_at,
                   u.suspended_reason, u.created_at,
                   p.goal, p.weight_kg, p.height_cm, p.daily_calories, p.dietary_preference,
                   (SELECT COUNT(*) FROM food_logs f WHERE f.user_id = u.id) AS food_count,
                   (SELECT COUNT(*) FROM saved_recipes r WHERE r.user_id = u.id) AS recipe_count,
                   (SELECT COUNT(*) FROM workout_logs w WHERE w.user_id = u.id) AS workout_count,
                   (SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.id) AS active_sessions,
                   (SELECT GROUP_CONCAT(DISTINCT s.platform) FROM sessions s WHERE s.user_id = u.id) AS platforms
            FROM users u
            LEFT JOIN profiles p ON p.user_id = u.id
            WHERE u.account_status != 'system_peer'
            ORDER BY u.id DESC
            """
        ).fetchall()

    users_list = []
    for r in rows:
        item = dict(r)
        role_val = item.get("role") or ("super_admin" if item.get("is_admin") else "user")
        bmi_info = db.calculate_bmi(float(item.get("height_cm") or 170), float(item.get("weight_kg") or 70))
        users_list.append(
            {
                "id": item["id"],
                "name": item["name"],
                "email": item["email"],
                "role": role_val,
                "is_admin": role_val in ("admin", "super_admin", "support"),
                "is_guest": bool(item.get("is_guest")),
                "account_status": item.get("account_status") or "active",
                "email_verified": bool(item.get("email_verified")),
                "mfa_enabled": bool(item.get("mfa_enabled")),
                "failed_login_attempts": int(item.get("failed_login_attempts") or 0),
                "last_login_at": item.get("last_login_at") or "",
                "last_active_at": item.get("last_active_at") or item.get("created_at") or "",
                "suspended_reason": item.get("suspended_reason") or "",
                "created_at": item["created_at"],
                "goal": item.get("goal") or "maintain",
                "dietary_preference": item.get("dietary_preference") or "omnivore",
                "daily_calories": item.get("daily_calories") or 2200,
                "bmi": bmi_info["bmi"],
                "food_count": int(item.get("food_count") or 0),
                "recipe_count": int(item.get("recipe_count") or 0),
                "workout_count": int(item.get("workout_count") or 0),
                "active_sessions": int(item.get("active_sessions") or 0),
                "platforms": item.get("platforms") or "none",
            }
        )

    filtered = []
    for u in users_list:
        if flt == "guest" and not u["is_guest"]:
            continue
        if flt == "permanent" and u["is_guest"]:
            continue
        if flt == "suspended" and u["account_status"] != "suspended":
            continue
        if flt == "verified" and not u["email_verified"]:
            continue
        if flt == "unverified" and u["email_verified"]:
            continue
        if flt == "admin" and not u["is_admin"]:
            continue
        if q and q not in u["name"].lower() and q not in u["email"].lower() and str(u["id"]) != q:
            continue
        filtered.append(u)

    if sort_by == "active":
        filtered.sort(key=lambda x: x["last_active_at"], reverse=True)
    elif sort_by == "meals":
        filtered.sort(key=lambda x: x["food_count"], reverse=True)
    elif sort_by == "recipes":
        filtered.sort(key=lambda x: x["recipe_count"], reverse=True)

    return jsonify({"users": filtered, "total": len(filtered)})


@app.route("/api/admin/users/<int:target_id>", methods=["GET"])
@require_roles("support", "admin", "super_admin")
def admin_user_details(target_id: int) -> Any:
    """Detailed view of account metadata, login events, device sessions, nutrition & usage — NEVER credentials."""
    with db.get_conn() as conn:
        u = conn.execute(
            """
            SELECT id, email, name, is_admin, role, is_guest, account_status,
                   email_verified, mfa_enabled, failed_login_attempts,
                   last_login_at, last_active_at, suspended_reason, suspended_at, created_at
            FROM users WHERE id = ?
            """,
            (target_id,),
        ).fetchone()
        if not u:
            return jsonify({"error": "User not found"}), 404
        prof = conn.execute("SELECT * FROM profiles WHERE user_id = ?", (target_id,)).fetchone()
        sessions = [
            dict(r)
            for r in conn.execute(
                "SELECT device_name, platform, mfa_verified, last_seen, created_at FROM sessions WHERE user_id = ? ORDER BY last_seen DESC LIMIT 15",
                (target_id,),
            ).fetchall()
        ]
        logins = [
            dict(r)
            for r in conn.execute(
                "SELECT event_type, ip_address, platform, details, created_at FROM login_events WHERE user_id = ? ORDER BY id DESC LIMIT 20",
                (target_id,),
            ).fetchall()
        ]
        recent_meals = [
            dict(r)
            for r in conn.execute(
                "SELECT log_date, meal_type, food_name, calories, protein_g FROM food_logs WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (target_id,),
            ).fetchall()
        ]
        recipes = [
            dict(r)
            for r in conn.execute(
                "SELECT id, recipe_name, cuisine, servings, times_logged, created_at FROM saved_recipes WHERE user_id = ? ORDER BY id DESC LIMIT 10",
                (target_id,),
            ).fetchall()
        ]
        weights = [
            dict(r)
            for r in conn.execute(
                "SELECT log_date, weight_kg FROM daily_metrics WHERE user_id = ? AND weight_kg IS NOT NULL ORDER BY log_date DESC LIMIT 14",
                (target_id,),
            ).fetchall()
        ]

    u_dict = dict(u)
    u_dict["role"] = u_dict.get("role") or ("super_admin" if u_dict.get("is_admin") else "user")
    return jsonify(
        {
            "account": {
                "id": u_dict["id"],
                "name": u_dict["name"],
                "email": u_dict["email"],
                "role": u_dict["role"],
                "account_status": u_dict["account_status"],
                "email_verified": bool(u_dict["email_verified"]),
                "mfa_enabled": bool(u_dict["mfa_enabled"]),
                "is_guest": bool(u_dict["is_guest"]),
                "failed_login_attempts": int(u_dict["failed_login_attempts"] or 0),
                "last_login_at": u_dict["last_login_at"],
                "last_active_at": u_dict["last_active_at"],
                "suspended_reason": u_dict["suspended_reason"],
                "suspended_at": u_dict["suspended_at"],
                "created_at": u_dict["created_at"],
            },
            "nutrition": sanitize_profile(dict(prof)) if prof else None,
            "sessions": sessions,
            "login_events": logins,
            "recent_meals": recent_meals,
            "recipes": recipes,
            "weight_history": weights,
        }
    )


@app.route("/api/admin/users/<int:target_id>/suspend", methods=["POST"])
@require_roles("admin", "super_admin")
def admin_suspend_user(target_id: int) -> Any:
    if target_id == g.user["user_id"]:
        return jsonify({"error": "Cannot suspend your own account"}), 400
    reason = str((request.get_json(silent=True) or {}).get("reason") or "Policy review").strip()[:200]
    now_iso = db.utc_now_iso()
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email, role FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u:
            return jsonify({"error": "User not found"}), 404
        if u["role"] == "super_admin" and g.user["role"] != "super_admin":
            return jsonify({"error": "Only Super Admin can suspend another Super Admin"}), 403
        conn.execute(
            "UPDATE users SET account_status = 'suspended', suspended_reason = ?, suspended_at = ? WHERE id = ?",
            (reason, now_iso, target_id),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "suspend_user", target_id, u["email"], {"reason": reason}, get_client_ip()
        )
        conn.commit()
    return jsonify({"account_status": "suspended"})


@app.route("/api/admin/users/<int:target_id>/reactivate", methods=["POST"])
@require_roles("admin", "super_admin")
def admin_reactivate_user(target_id: int) -> Any:
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u:
            return jsonify({"error": "User not found"}), 404
        conn.execute(
            "UPDATE users SET account_status = 'active', suspended_reason = '', suspended_at = '', failed_login_attempts = 0, locked_until = '' WHERE id = ?",
            (target_id,),
        )
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "reactivate_user", target_id, u["email"], {}, get_client_ip()
        )
        conn.commit()
    return jsonify({"account_status": "active"})


@app.route("/api/admin/users/<int:target_id>/reset-password", methods=["POST"])
@require_roles("admin", "super_admin")
def admin_initiate_password_reset(target_id: int) -> Any:
    """Issue a time-limited password reset token without accessing or exposing any password."""
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email, is_guest FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u or u["is_guest"]:
            return jsonify({"error": "Permanent user not found"}), 404
        raw_tok = secrets.token_urlsafe(24)
        tok_hash = db.hash_token(raw_tok)
        exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).replace(microsecond=0).isoformat()
        conn.execute(
            "INSERT INTO password_reset_tokens (token_hash, user_id, email, initiated_by_admin, expires_at, created_at) VALUES (?, ?, ?, 1, ?, ?)",
            (tok_hash, target_id, u["email"], exp, db.utc_now_iso()),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "initiate_password_reset", target_id, u["email"], {"expires_minutes": 30}, get_client_ip()
        )
        conn.commit()
    return jsonify({"reset_token": raw_tok, "expires_at": exp, "message": "One-time reset token issued cleanly; existing sessions revoked."})


@app.route("/api/admin/users/<int:target_id>/role", methods=["POST"])
@require_roles("super_admin")
def admin_change_role(target_id: int) -> Any:
    if target_id == g.user["user_id"]:
        return jsonify({"error": "Cannot modify your own Super Admin role"}), 400
    new_role = str((request.get_json(silent=True) or {}).get("role") or "").strip().lower()
    if new_role not in ROLE_HIERARCHY:
        return jsonify({"error": "Invalid role"}), 400
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email, role, is_guest FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u or u["is_guest"]:
            return jsonify({"error": "Permanent user not found"}), 404
        is_adm = 1 if new_role in ("admin", "super_admin") else 0
        conn.execute("UPDATE users SET role = ?, is_admin = ? WHERE id = ?", (new_role, is_adm, target_id))
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "change_role", target_id, u["email"], {"from": u["role"], "to": new_role}, get_client_ip()
        )
        conn.commit()
    return jsonify({"role": new_role})


@app.route("/api/admin/users/<int:target_id>/revoke", methods=["POST"])
@require_roles("admin", "super_admin")
def admin_revoke_sessions(target_id: int) -> Any:
    with db.get_conn() as conn:
        u = conn.execute("SELECT email FROM users WHERE id = ?", (target_id,)).fetchone()
        cur = conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
        if u:
            db.log_admin_audit(
                conn, g.user["user_id"], g.user["email"], g.user["role"],
                "revoke_sessions", target_id, u["email"], {"revoked": cur.rowcount}, get_client_ip()
            )
        conn.commit()
    return jsonify({"revoked": cur.rowcount})


@app.route("/api/admin/users/<int:target_id>", methods=["DELETE"])
@require_roles("super_admin")
def admin_delete_user(target_id: int) -> Any:
    if target_id == g.user["user_id"]:
        return jsonify({"error": "Cannot delete your own active Super Admin account"}), 400
    confirm_email = str((request.get_json(silent=True) or {}).get("confirm_email") or "").strip().lower()
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, email FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u:
            return jsonify({"error": "User not found"}), 404
        if confirm_email != u["email"].lower():
            return jsonify({"error": "Confirmation email does not match target account"}), 400
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "delete_user", target_id, u["email"], {}, get_client_ip()
        )
        conn.execute("DELETE FROM users WHERE id = ?", (target_id,))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/audit-logs", methods=["GET"])
@require_roles("admin", "super_admin")
def admin_audit_logs() -> Any:
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM admin_audit_logs ORDER BY id DESC LIMIT 100"
        ).fetchall()
    return jsonify({"logs": [dict(r) for r in rows]})


@app.route("/api/admin/settings", methods=["GET", "PUT"])
@require_roles("super_admin")
def admin_system_settings() -> Any:
    with db.get_conn() as conn:
        if request.method == "GET":
            rows = conn.execute("SELECT key, value_json, updated_at FROM app_settings").fetchall()
            out = {r["key"]: json.loads(r["value_json"]) for r in rows}
            return jsonify({"settings": out})
        data = request.get_json(silent=True) or {}
        now_iso = db.utc_now_iso()
        allowed = {
            "allow_guest_mode": lambda v: bool(v),
            "max_failed_logins": lambda v: int(clamp_float(v, 3, 20, 5)),
            "lockout_minutes": lambda v: int(clamp_float(v, 1, 120, 10)),
            "maintenance_banner": lambda v: str(v or "").strip()[:240],
        }
        changed = {}
        for k, norm in allowed.items():
            if k in data:
                val = norm(data[k])
                changed[k] = val
                conn.execute(
                    "INSERT INTO app_settings (key, value_json, updated_by, updated_at) VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                    (k, json.dumps(val), g.user["user_id"], now_iso),
                )
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "update_system_settings", None, "app_settings", changed, get_client_ip()
        )
        conn.commit()
        rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
    return jsonify({"settings": {r["key"]: json.loads(r["value_json"]) for r in rows}})


# -------------------------
# Releases & Notifications Center
# -------------------------


@app.route("/api/admin/releases", methods=["GET", "POST"])
@require_roles("support", "admin", "super_admin")
def admin_releases_endpoint() -> Any:
    with db.get_conn() as conn:
        if request.method == "GET":
            rows = conn.execute(
                """
                SELECT r.*,
                       (SELECT COUNT(*) FROM update_events ue WHERE ue.release_id = r.id AND ue.event_type = 'checked') AS checks_count,
                       (SELECT COUNT(*) FROM update_events ue WHERE ue.release_id = r.id AND ue.event_type = 'started') AS started_count,
                       (SELECT COUNT(*) FROM update_events ue WHERE ue.release_id = r.id AND ue.event_type = 'completed') AS completed_count
                FROM app_releases r ORDER BY r.version_code DESC, r.id DESC LIMIT 30
                """
            ).fetchall()
            return jsonify({"releases": [dict(r) for r in rows]})

        if g.user["role"] not in ("admin", "super_admin"):
            return jsonify({"error": "Only Admin or Super Admin can publish releases"}), 403
        data = request.get_json(silent=True) or {}
        ver = str(data.get("version_name") or "").strip()[:24]
        title = str(data.get("release_title") or "").strip()[:120]
        if not ver or not title:
            return jsonify({"error": "Version name and release title required"}), 400
        code = int(clamp_float(data.get("version_code") or (APP_BUILD + 1), 1, 99999, APP_BUILD + 1))
        platform = str(data.get("platform") or "android").lower()
        channel = str(data.get("channel") or ("play_store" if platform == "android" else "web")).lower()
        notes = str(data.get("release_notes") or "").strip()[:2000]
        min_ver = str(data.get("min_supported_version") or "3.0.0").strip()[:24]
        is_mand = 1 if data.get("is_mandatory") else 0
        dl_url = str(data.get("download_url") or "").strip()[:300]
        checksum = str(data.get("sha256_checksum") or "").strip()[:128]
        status = str(data.get("status") or "published").lower()
        now_iso = db.utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO app_releases (
                version_name, version_code, platform, channel, release_title, release_notes,
                min_supported_version, is_mandatory, download_url, sha256_checksum, status,
                published_at, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ver, code, platform, channel, title, notes, min_ver, is_mand, dl_url, checksum, status, now_iso, g.user["user_id"], now_iso),
        )
        rid = cur.lastrowid
        if data.get("publish_announcement", True) and status == "published":
            conn.execute(
                "INSERT INTO announcements (title, message, category, target_audience, release_id, status, created_by, created_at) VALUES (?, ?, 'release', 'all', ?, 'published', ?, ?)",
                (f"Update {ver}: {title}", notes or f"FitNetics {ver} is now available.", rid, g.user["user_id"], now_iso),
            )
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "publish_release", rid, f"{ver} ({channel})", {"mandatory": bool(is_mand)}, get_client_ip()
        )
        conn.commit()
    return jsonify({"id": rid, "version_name": ver, "status": status}), 201


@app.route("/api/admin/releases/<int:release_id>", methods=["PATCH"])
@require_roles("admin", "super_admin")
def admin_update_release(release_id: int) -> Any:
    data = request.get_json(silent=True) or {}
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM app_releases WHERE id = ?", (release_id,)).fetchone()
        if not row:
            return jsonify({"error": "Release not found"}), 404
        status = str(data.get("status") or row["status"]).lower()
        is_mand = 1 if ("is_mandatory" in data and data["is_mandatory"]) else (0 if "is_mandatory" in data else row["is_mandatory"])
        conn.execute("UPDATE app_releases SET status = ?, is_mandatory = ? WHERE id = ?", (status, is_mand, release_id))
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "update_release", release_id, row["version_name"], {"status": status, "is_mandatory": bool(is_mand)}, get_client_ip()
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/announcements", methods=["GET", "POST"])
@require_roles("support", "admin", "super_admin")
def admin_announcements_endpoint() -> Any:
    with db.get_conn() as conn:
        if request.method == "GET":
            rows = conn.execute(
                """
                SELECT a.*,
                       (SELECT COUNT(*) FROM notification_reads nr WHERE nr.notification_id = a.id) AS read_count
                FROM announcements a ORDER BY a.id DESC LIMIT 40
                """
            ).fetchall()
            return jsonify({"announcements": [dict(r) for r in rows]})

        if g.user["role"] not in ("admin", "super_admin"):
            return jsonify({"error": "Only Admin or Super Admin can publish announcements"}), 403
        data = request.get_json(silent=True) or {}
        title = str(data.get("title") or "").strip()[:120]
        msg = str(data.get("message") or "").strip()[:1000]
        if not title or not msg:
            return jsonify({"error": "Title and message required"}), 400
        cat = str(data.get("category") or "feature").lower()
        aud = str(data.get("target_audience") or "all").lower()
        sched = str(data.get("scheduled_for") or "").strip()[:40]
        now_iso = db.utc_now_iso()
        status = "scheduled" if sched and sched > now_iso else "published"
        cur = conn.execute(
            "INSERT INTO announcements (title, message, category, target_audience, scheduled_for, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (title, msg, cat, aud, sched, status, g.user["user_id"], now_iso),
        )
        db.log_admin_audit(
            conn, g.user["user_id"], g.user["email"], g.user["role"],
            "create_announcement", cur.lastrowid, title, {"audience": aud, "status": status}, get_client_ip()
        )
        conn.commit()
    return jsonify({"id": cur.lastrowid, "status": status}), 201


@app.route("/api/notifications", methods=["GET"])
@require_auth
def user_notifications() -> Any:
    """Fetch active published/due announcements & unread counts respecting user role/platform."""
    now_iso = db.utc_now_iso()
    user_id = g.user["user_id"]
    plat = g.user.get("platform") or "web"
    is_adm = g.user.get("role") in ("admin", "super_admin", "support")
    allowed_aud = ["all", plat, "admins" if is_adm else "users"]
    placeholders = ", ".join("?" for _ in allowed_aud)
    with db.get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT a.*,
                   CASE WHEN nr.read_at IS NOT NULL THEN 1 ELSE 0 END AS is_read
            FROM announcements a
            LEFT JOIN notification_reads nr ON nr.notification_id = a.id AND nr.user_id = ?
            WHERE a.target_audience IN ({placeholders})
              AND (a.status = 'published' OR (a.status = 'scheduled' AND a.scheduled_for <= ?))
            ORDER BY a.id DESC LIMIT 25
            """,
            (user_id, *allowed_aud, now_iso),
        ).fetchall()
        maint = str(get_app_setting(conn, "maintenance_banner", "") or "")
    items = [{**dict(r), "is_read": bool(r["is_read"])} for r in rows]
    unread = sum(1 for x in items if not x["is_read"])
    return jsonify({"notifications": items, "unread_count": unread, "maintenance_banner": maint})


@app.route("/api/notifications/<int:notif_id>/read", methods=["POST"])
@require_auth
def mark_notification_read(notif_id: int) -> Any:
    with db.get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO notification_reads (user_id, notification_id, read_at) VALUES (?, ?, ?)",
            (g.user["user_id"], notif_id, db.utc_now_iso()),
        )
        conn.commit()
    return jsonify({"ok": True})


# -------------------------
# In-App Update Checker & Channel-Aware Play Store / Direct APK Delivery
# -------------------------


def parse_semver_tuple(ver: str) -> tuple[int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


@app.route("/api/app/update-event", methods=["POST"])
@require_auth
def track_update_event() -> Any:
    data = request.get_json(silent=True) or {}
    rel_id = data.get("release_id")
    ev_type = str(data.get("event_type") or "checked").lower()
    if ev_type not in ("checked", "dismissed", "started", "completed"):
        ev_type = "checked"
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO update_events (user_id, release_id, client_version, platform, event_type, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (g.user["user_id"], rel_id, str(data.get("client_version") or APP_VERSION), str(data.get("platform") or "web"), ev_type, db.utc_now_iso()),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/app/update-check", methods=["GET"])
@require_auth
def check_app_update() -> Any:
    """Check DB release table (by platform & channel) and GitHub Releases for non-Play direct APK channel."""
    client_version = (request.args.get("current_version") or APP_VERSION).strip()
    platform = (request.args.get("platform") or g.user.get("platform") or "web").strip().lower()
    channel = (request.args.get("channel") or ("direct_apk" if platform == "android" else "web")).strip().lower()
    try:
        client_build = int(request.args.get("current_build") or APP_BUILD)
    except ValueError:
        client_build = APP_BUILD

    db_rel = None
    with db.get_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM app_releases
            WHERE status = 'published' AND platform = ? AND channel = ?
            ORDER BY version_code DESC, id DESC LIMIT 1
            """,
            (platform, channel),
        ).fetchone()
        if not row:
            row = conn.execute(
                "SELECT * FROM app_releases WHERE status = 'published' AND platform = ? ORDER BY version_code DESC, id DESC LIMIT 1",
                (platform,),
            ).fetchone()
        if row:
            db_rel = dict(row)
            conn.execute(
                "INSERT INTO update_events (user_id, release_id, client_version, platform, event_type, created_at) VALUES (?, ?, ?, ?, 'checked', ?)",
                (g.user["user_id"], db_rel["id"], client_version, platform, db.utc_now_iso()),
            )
            conn.commit()

    latest_version = db_rel["version_name"] if db_rel else APP_VERSION
    latest_build = int(db_rel["version_code"]) if db_rel else APP_BUILD
    release_notes = db_rel["release_notes"] if db_rel else ""
    release_title = db_rel["release_title"] if db_rel else f"FitNetics v{latest_version}"
    min_supported = db_rel["min_supported_version"] if db_rel else "3.0.0"
    is_mandatory = bool(db_rel["is_mandatory"]) if db_rel else False
    sha256_checksum = db_rel["sha256_checksum"] if db_rel else ""
    release_url = db_rel["download_url"] if db_rel else "https://github.com/rokan27/aurafit/releases/latest"
    assets_map: dict[str, str] = {}

    # Direct APK channel only (never bypass Google Play on play_store channel!)
    if channel != "play_store":
        try:
            resp = requests.get(
                GITHUB_RELEASE_API,
                timeout=4.0,
                headers={"Accept": "application/vnd.github+json", "User-Agent": f"FitNetics-Updater/{APP_VERSION}"},
            )
            if resp.ok:
                rel = resp.json()
                for a in rel.get("assets", []):
                    nm, dl = str(a.get("name") or ""), str(a.get("browser_download_url") or "")
                    if "arm64-v8a" in nm and dl:
                        assets_map["arm64_v8a"] = dl
                    elif "armeabi-v7a" in nm and dl:
                        assets_map["armeabi_v7a"] = dl
                    elif "x86_64" in nm and dl:
                        assets_map["x86_64"] = dl
                    elif "universal" in nm and dl:
                        assets_map["universal"] = dl
                m = re.search(r"v?(\d+\.\d+\.\d+)", str(rel.get("tag_name") or ""))
                if m and parse_semver_tuple(m.group(1)) > parse_semver_tuple(latest_version):
                    latest_version = m.group(1)
                    release_url = rel.get("html_url") or release_url
        except requests.RequestException:
            pass

    if parse_semver_tuple(client_version) < parse_semver_tuple(min_supported):
        is_mandatory = True

    is_newer = (
        parse_semver_tuple(latest_version) > parse_semver_tuple(client_version)
        or latest_build > client_build
    )
    return jsonify(
        {
            "release_id": db_rel["id"] if db_rel else None,
            "channel": channel,
            "platform": platform,
            "current_version": client_version,
            "current_build": client_build,
            "latest_version": latest_version,
            "latest_build": latest_build,
            "release_title": release_title,
            "release_notes": release_notes,
            "min_supported_version": min_supported,
            "is_mandatory": is_mandatory,
            "update_available": is_newer,
            "sha256_checksum": sha256_checksum,
            "release_url": release_url,
            "assets": assets_map,
        }
    )


if __name__ == "__main__":
    port = int(os.environ.get("AURAFIT_PORT", "5050"))
    print(f"FitNetics server running at http://127.0.0.1:{port} (LAN enabled on 0.0.0.0:{port})")
    app.run(host="0.0.0.0", port=port, debug=False)
