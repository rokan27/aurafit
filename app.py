"""AuraFit Flask backend: auth, multi-device sync, nutrition proxy, smartwatch & OpenRouter AI."""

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
APP_VERSION = "2.5.0"
APP_BUILD = 15
GITHUB_RELEASE_API = "https://api.github.com/repos/rokan27/aurafit/releases/tags/mobile-latest"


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
    """Apply baseline security headers to HTML and API responses."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), bluetooth=(self), geolocation=()")
    if request.path.startswith("/api/"):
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
    """Protect API routes, enforce 30-day session TTL, and record device heartbeat."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        token = get_bearer_token()
        if not token:
            return jsonify({"error": "Authentication required"}), 401
        with db.get_conn() as conn:
            row = conn.execute(
                """
                SELECT s.token, s.user_id, s.device_name, s.platform, s.created_at,
                       u.email, u.name, u.is_admin, u.is_guest
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if not row:
                return jsonify({"error": "Invalid or expired session"}), 401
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
            conn.execute(
                "UPDATE sessions SET last_seen = ? WHERE token = ?",
                (db.utc_now_iso(), token),
            )
            conn.commit()
        g.user = dict(row)
        return fn(*args, **kwargs)

    return wrapper


def require_admin(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect admin-only routes using the authenticated user's admin flag."""

    @wraps(fn)
    @require_auth
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not g.user.get("is_admin") or g.user.get("is_guest"):
            return jsonify({"error": "Admin privileges required"}), 403
        return fn(*args, **kwargs)

    return wrapper


def detect_platform(user_agent: str, explicit_platform: str | None) -> str:
    """Infer client platform label for multi-device sync UI."""
    if explicit_platform in ("web", "android", "desktop"):
        return explicit_platform
    ua = user_agent.lower()
    if "electron" in ua or "aurafit-desktop" in ua:
        return "desktop"
    if "android" in ua or "mobile" in ua:
        return "android"
    return "web"


def sanitize_profile(row: dict[str, Any]) -> dict[str, Any]:
    """Return profile dict without exposing the raw OpenRouter secret key."""
    key = row.get("openrouter_api_key") or os.environ.get("OPENROUTER_API_KEY", "")
    masked = ""
    if key:
        masked = f"{key[:8]}...{key[-4:]}" if len(key) > 12 else "Configured"
    result = dict(row)
    result.pop("openrouter_api_key", None)
    result["has_openrouter_key"] = bool(key)
    result["openrouter_key_preview"] = masked
    result["onboarding_completed"] = bool(result.get("onboarding_completed", 1))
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
    """Serve main AuraFit single-page app."""
    return render_template("index.html")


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
            "SELECT COUNT(*) AS c FROM users WHERE is_admin = 1 AND is_guest = 0"
        ).fetchone()["c"] > 0
        is_admin = 1 if (email == admin_email or not has_admin) else 0

        cur = conn.execute(
            "INSERT INTO users (email, name, password_hash, salt, is_admin, is_guest, created_at) VALUES (?, ?, ?, ?, ?, 0, ?)",
            (email, name, pw_hash, salt, is_admin, now_iso),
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
        device_name = (data.get("device_name") or f"AuraFit {platform.title()}").strip()[:60]
        conn.execute(
            "INSERT INTO sessions (token, user_id, device_name, platform, last_seen, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token, user_id, device_name, platform, now_iso, now_iso),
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
                "is_guest": False,
            },
            "platform": platform,
            "device_name": device_name,
            "onboarding_completed": False,
        }
    ), 201


@app.route("/api/auth/guest", methods=["POST"])
def guest_signin() -> Any:
    """Create a temporary 24-hour guest account so anyone can try AuraFit cleanly."""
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
        cur = conn.execute(
            "INSERT INTO users (email, name, password_hash, salt, is_admin, is_guest, created_at) VALUES (?, ?, ?, ?, 0, 1, ?)",
            (guest_email, guest_name, pw_hash, salt, now_iso),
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
            "INSERT INTO sessions (token, user_id, device_name, platform, last_seen, created_at) VALUES (?, ?, ?, ?, ?, ?)",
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
                "is_guest": True,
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
        is_admin = 1 if (email == admin_email or not has_admin) else 0
        conn.execute(
            """
            UPDATE users SET email = ?, name = ?, password_hash = ?, salt = ?,
                             is_guest = 0, is_admin = ?
            WHERE id = ?
            """,
            (email, name, pw_hash, salt, is_admin, g.user["user_id"]),
        )
        conn.commit()
    return jsonify(
        {
            "user": {
                "id": g.user["user_id"],
                "email": email,
                "name": name,
                "is_admin": bool(is_admin),
                "is_guest": False,
            }
        }
    )


@app.route("/api/auth/login", methods=["POST"])
def login() -> Any:
    if not check_auth_rate_limit("login"):
        return jsonify({"error": "Too many sign-in attempts. Please wait a few minutes."}), 429
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    with db.get_conn() as conn:
        user = conn.execute(
            "SELECT id, email, name, password_hash, salt, is_admin, is_guest FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if not user or user["is_guest"] or not db.verify_password(
            password, user["password_hash"], user["salt"]
        ):
            return jsonify({"error": "Invalid email or password"}), 401

        now_iso = db.utc_now_iso()
        token = secrets.token_urlsafe(32)
        platform = detect_platform(
            request.headers.get("User-Agent", ""), data.get("platform")
        )
        device_name = (data.get("device_name") or f"AuraFit {platform.title()}").strip()[:60]
        conn.execute(
            "INSERT INTO sessions (token, user_id, device_name, platform, last_seen, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token, user["id"], device_name, platform, now_iso, now_iso),
        )
        prof_row = conn.execute(
            "SELECT onboarding_completed FROM profiles WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        conn.commit()

    return jsonify(
        {
            "token": token,
            "user": {
                "id": user["id"],
                "email": user["email"],
                "name": user["name"],
                "is_admin": bool(user["is_admin"]),
                "is_guest": False,
            },
            "platform": platform,
            "device_name": device_name,
            "onboarding_completed": bool(prof_row["onboarding_completed"]) if prof_row else True,
        }
    )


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
            "SELECT onboarding_completed FROM profiles WHERE user_id = ?",
            (g.user["user_id"],),
        ).fetchone()
    return jsonify(
        {
            "user": {
                "id": g.user["user_id"],
                "email": g.user["email"],
                "name": g.user["name"],
                "is_admin": bool(g.user.get("is_admin")),
                "is_guest": bool(g.user.get("is_guest")),
            },
            "device": {
                "device_name": g.user["device_name"],
                "platform": g.user["platform"],
            },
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

        api_key = existing["openrouter_api_key"]
        if "openrouter_api_key" in data and data["openrouter_api_key"] is not None:
            candidate = str(data["openrouter_api_key"]).strip()
            if candidate == "__CLEAR__":
                api_key = ""
            elif candidate:
                api_key = candidate

        model = str(data.get("openrouter_model") or existing["openrouter_model"]).strip()
        if data.get("name"):
            conn.execute(
                "UPDATE users SET name = ? WHERE id = ?",
                (str(data["name"]).strip()[:60], user_id),
            )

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
                fat_g = ?, water_ml_target = ?, steps_target = ?,
                openrouter_api_key = ?, openrouter_model = ?, onboarding_completed = ?, updated_at = ?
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
                api_key,
                model,
                onboarding_completed,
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
        "cuisine": "indian" if off_host.startswith("in.") else "global",
        "food_group": "packaged",
        "serving": f"100 {base_unit}",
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
    "pau": "pav",
    "pao": "pav",
    "khichadi": "khichdi",
    "bhujiya": "bhujia",
    "chai": "chai",
    "tea": "chai",
    "kela": "banana",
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
    hay = f"{name_l} {item.get('food_group', '')} {item.get('region', '').replace('_', ' ')} {item.get('serving', '').lower()}"
    hay_tokens = normalize_search_tokens(hay)
    if raw_q and raw_q in name_l:
        return 100.0
    score = 0.0
    matched = 0
    for qt in q_tokens:
        if any(qt in ht for ht in hay_tokens):
            score += 35.0
            matched += 1
        else:
            best_sim = max((SequenceMatcher(None, qt, ht).ratio() for ht in hay_tokens), default=0.0)
            if best_sim >= 0.68:
                score += best_sim * 28.0
                matched += 1
    if matched == len(q_tokens):
        score += 35.0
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
        "food_group": "beverages" if is_liq else "mains",
        "serving": f"100 {unit}",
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
            headers={"User-Agent": "AuraFit-BCA-Project/2.5"},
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
            headers={"User-Agent": "AuraFit-BCA-Project/2.5"},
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
    sort_by = (request.args.get("sort") or "indian_first").strip().lower()
    provider = (request.args.get("provider") or "in").strip().lower()

    q_lower = query.lower()
    q_tokens = normalize_search_tokens(query)
    ext_query = " ".join(q_tokens) if q_tokens else query

    def run_local_filter(allow_global_fallback: bool = False) -> list[dict[str, Any]]:
        matches: list[dict[str, Any]] = []
        for item in db.CURATED_FOODS:
            if not allow_global_fallback and cuisine != "all" and item.get("cuisine", "global") != cuisine:
                continue
            if not allow_global_fallback and region != "all" and item.get("region", "") != region:
                continue
            if food_group != "all" and item.get("food_group", "mains") != food_group:
                continue
            rel = score_food_match(item, q_tokens, q_lower)
            if q_tokens and rel <= 0:
                continue
            src_lbl = item.get("region", "indian").replace("_", " ") if item.get("cuisine") == "indian" else "curated"
            matches.append({**item, "source": src_lbl, "_rel": rel})
        return matches

    local_matches = run_local_filter(False)
    if not local_matches and q_tokens:
        local_matches = run_local_filter(True)

    remote_matches: list[dict[str, Any]] = []
    if len(ext_query) >= 2 and request.args.get("online", "1") == "1":
        off_host = "in.openfoodfacts.org" if provider == "in" or cuisine == "indian" else "world.openfoodfacts.org"
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_usda = pool.submit(fetch_usda_foods, ext_query)
            f_off = pool.submit(fetch_off_foods, ext_query, off_host)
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
    else:
        combined.sort(
            key=lambda x: (
                -float(x.get("_rel", 0)),
                0 if x.get("cuisine") == "indian" else 1,
                -float(x.get("protein_g") or 0),
            )
        )
    for item in combined:
        item.pop("_rel", None)

    return jsonify(
        {
            "results": combined[:30],
            "source": "hybrid_usda_off" if remote_matches else "curated",
        }
    )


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
# OpenRouter Free AI Reports
# -------------------------


def build_local_fallback_report(stats: dict[str, Any]) -> dict[str, Any]:
    """Deterministic nutrition + smartwatch analysis when no OpenRouter key is set."""
    target_kcal = stats["targets"]["daily_calories"]
    avg_in = stats["averages"]["calories_in"]
    avg_burn = stats["averages"]["active_calories"]
    net_avg = avg_in - avg_burn
    protein = stats["averages"]["protein_g"]
    protein_target = stats["targets"]["protein_g"]
    steps = stats["averages"]["steps"]
    sleep = stats["averages"]["sleep_hours"]
    water = stats["averages"]["water_ml"]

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
    return {
        "wellness_score": score,
        "headline": (
            "Balanced Deficit & Strong Wearable Output"
            if net_avg <= target_kcal
            else "Calorie Surplus Detected — Tune Portion Density"
        ),
        "summary": (
            f"Across the last {stats['period_days']} days ({stats['days_logged']} logged days), "
            f"your average intake was {avg_in} kcal/day with {avg_burn} kcal/day burned via smartwatch "
            f"activity (net {net_avg} kcal/day vs {target_kcal} kcal target). Average steps stood at "
            f"{steps:,}/day and sleep averaged {sleep}h."
        ),
        "macro_analysis": {
            "calorie_balance": (
                f"Average intake ({avg_in} kcal) vs target ({target_kcal} kcal) leaves a "
                f"{target_kcal - net_avg:+d} kcal net buffer including exercise burn."
            ),
            "protein_status": (
                f"Averaging {protein}g protein/day ({protein_pct}% of your {protein_target}g goal). "
                + (
                    "Great muscle-sparing intake."
                    if protein_pct >= 85
                    else "Add 1 scoop whey, paneer, or 2 eggs to hit your lean target."
                )
            ),
            "carb_fat_split": (
                f"Carbs averaged {stats['averages']['carbs_g']}g and fats {stats['averages']['fat_g']}g/day."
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
                f"Increase water intake from {water} ml toward {stats['targets']['water_ml_target']} ml/day."
                if water < stats["targets"]["water_ml_target"]
                else "Maintain your strong daily hydration habit."
            ),
            (
                f"Aim for +{max(15, protein_target - round(protein))}g protein daily to close your macro gap."
                if protein < protein_target * 0.9
                else "Protein consistency is dialed in — keep spreading it across 3–4 meals."
            ),
            (
                f"Push daily steps by +{max(1000, stats['targets']['steps_target'] - steps)} to hit your {stats['targets']['steps_target']:,} step goal."
                if steps < stats["targets"]["steps_target"]
                else "Excellent wearable step streak — schedule 1 active recovery walk this week."
            ),
        ],
        "next_week_focus": (
            f"Target {target_kcal} kcal intake, {protein_target}g protein, and {stats['targets']['steps_target']:,} steps/day."
        ),
    }


def build_micro_report_lines(stats: dict[str, Any]) -> dict[str, Any]:
    """Summarize vitamin/mineral adequacy and over-limit intake for AI fallback."""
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
    if avgs.get("vitamin_c_mg", 0) < 60:
        gaps.append(f"Vitamin C ({avgs.get('vitamin_c_mg', 0)} mg vs 75-90 mg)")
    if avgs.get("vitamin_d_mcg", 0) < 10:
        gaps.append(f"Vitamin D ({avgs.get('vitamin_d_mcg', 0)} mcg vs 15 mcg)")
    if avgs.get("calcium_mg", 0) < 700:
        gaps.append(f"Calcium ({avgs.get('calcium_mg', 0)} mg vs 1000 mg)")
    if avgs.get("iron_mg", 0) < 8:
        gaps.append(f"Iron ({avgs.get('iron_mg', 0)} mg)")

    return {
        "over_limit": excesses if excesses else ["No daily upper limits (caffeine, sodium, sugar, cholesterol) exceeded on average."],
        "low_nutrients": gaps if gaps else ["Key vitamins and minerals are well-covered."],
    }


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse JSON even if an LLM wraps it in markdown code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


@app.route("/api/ai/reports", methods=["GET"])
@require_auth
def list_ai_reports() -> Any:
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
    reports = []
    for r in rows:
        reports.append(
            {
                "id": r["id"],
                "period_days": r["period_days"],
                "model_used": r["model_used"],
                "report": json.loads(r["report_json"]),
                "created_at": r["created_at"],
            }
        )
    return jsonify({"reports": reports})


@app.route("/api/ai/report", methods=["POST"])
@require_auth
def generate_ai_report() -> Any:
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
            GROUP BY food_name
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
            "calories_in": int(round(sum(r["calories"] for r in food_days) / n_food)),
            "protein_g": round(sum(r["protein_g"] for r in food_days) / n_food, 1),
            "carbs_g": round(sum(r["carbs_g"] for r in food_days) / n_food, 1),
            "fat_g": round(sum(r["fat_g"] for r in food_days) / n_food, 1),
            "fiber_g": round(sum(r["fiber_g"] for r in food_days) / n_food, 1),
            **{
                col: round(sum(float(r[col] or 0) for r in food_days) / n_food, 1)
                for col in db.MICRONUTRIENT_COLUMNS
            },
            "steps": int(round(sum(r["steps"] for r in wearables) / n_wear)),
            "active_calories": int(round(sum(r["active_calories"] for r in wearables) / n_wear)),
            "avg_hr": int(round(sum(r["avg_hr"] for r in wearables) / n_wear)) if wearables else 72,
            "sleep_hours": round(sum(r["sleep_hours"] for r in wearables) / n_wear, 1) if wearables else 7.0,
            "workout_minutes": int(round(sum(r["workout_minutes"] for r in wearables) / n_wear)),
            "water_ml": int(round(sum(r["water_ml"] for r in metrics) / n_met)),
        },
        "frequent_foods": [dict(r) for r in top_foods],
    }

    api_key = (
        profile.get("openrouter_api_key")
        or os.environ.get("OPENROUTER_API_KEY", "")
    ).strip()
    requested_model = (
        data.get("model")
        or profile.get("openrouter_model")
        or os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    ).strip()

    report_obj: dict[str, Any] | None = None
    model_used = "AuraFit Smart Analyzer (Local Fallback)"
    mode = "local_fallback"
    note = ""

    if api_key:
        system_prompt = (
            "You are an expert sports nutritionist and wearable health analyst. "
            "Analyze the user's nutrition, calorie burn, sleep, heart rate, and weight stats. "
            "Reply ONLY with valid JSON matching this exact schema:\n"
            "{\n"
            '  "wellness_score": <integer 0-100>,\n'
            '  "headline": "<short 5-8 word insight>",\n'
            '  "summary": "<2-3 sentence executive summary with exact numbers>",\n'
            '  "macro_analysis": {\n'
            '    "calorie_balance": "<1-2 sentences>",\n'
            '    "protein_status": "<1-2 sentences>",\n'
            '    "carb_fat_split": "<1-2 sentences>"\n'
            "  },\n"
            '  "wearable_insights": {\n'
            '    "activity": "<1-2 sentences on steps, active burn, HR>",\n'
            '    "recovery": "<1-2 sentences on sleep & hydration>"\n'
            "  },\n"
            '  "micronutrient_alerts": {\n'
            '    "over_limit": ["<any nutrient consumed above safe daily limit like caffeine, sodium, sugar, cholesterol>"],\n'
            '    "low_nutrients": ["<any low vitamin or mineral like Vitamin C, D, B12, Iron, Calcium>"]\n'
            "  },\n"
            '  "action_items": ["<item 1>", "<item 2>", "<item 3>"],\n'
            '  "next_week_focus": "<1 concise goal sentence>"\n'
            "}"
        )
        try:
            resp = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost:5050",
                    "X-Title": "AuraFit BCA Tracker",
                },
                json={
                    "model": requested_model,
                    "temperature": 0.4,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": f"User telemetry & food stats:\n{json.dumps(stats, indent=2)}",
                        },
                    ],
                },
                timeout=25,
            )
            if resp.ok:
                payload = resp.json()
                content = payload["choices"][0]["message"]["content"]
                report_obj = extract_json_object(content)
                model_used = payload.get("model") or requested_model
                mode = "openrouter"
            else:
                note = f"OpenRouter returned HTTP {resp.status_code}; used local analyzer fallback."
        except Exception as exc:
            note = f"OpenRouter unavailable ({exc}); used local analyzer fallback."
    else:
        note = "No OpenRouter API key configured — generated using AuraFit Local Analyzer. Add your free OpenRouter key in Settings to enable cloud LLM reports."

    if report_obj is None:
        report_obj = build_local_fallback_report(stats)

    now_iso = db.utc_now_iso()
    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO ai_reports (user_id, period_days, model_used, report_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, period_days, model_used, json.dumps(report_obj), now_iso),
        )
        conn.commit()
        report_id = cur.lastrowid

    return jsonify(
        {
            "id": report_id,
            "period_days": period_days,
            "model_used": model_used,
            "mode": mode,
            "note": note,
            "stats": stats,
            "report": report_obj,
            "created_at": now_iso,
        }
    )


# -------------------------
# AI Meal Photo Estimator
# -------------------------


def fallback_meal_photo_estimate(hint: str) -> list[dict[str, Any]]:
    """Estimate meal items from hint keywords or return a balanced plate preview."""
    text = hint.lower()
    matched = [
        {
            "food_name": item["name"],
            "serving": item["serving"],
            "calories": item["calories"],
            "protein_g": item["protein_g"],
            "carbs_g": item["carbs_g"],
            "fat_g": item["fat_g"],
            "fiber_g": item["fiber_g"],
        }
        for item in db.CURATED_FOODS
        if any(w in item["name"].lower() for w in re.findall(r"[a-z]{3,}", text))
    ]
    if matched:
        return matched[:4]
    return [
        {
            "food_name": "Estimated Balanced Meal Plate",
            "serving": "1 plate (~320g)",
            "calories": 460,
            "protein_g": 26.0,
            "carbs_g": 52.0,
            "fat_g": 15.0,
            "fiber_g": 6.0,
        }
    ]


@app.route("/api/ai/meal-photo", methods=["POST"])
@require_auth
def estimate_meal_photo() -> Any:
    data = request.get_json(silent=True) or {}
    image_data_url = (data.get("image_data_url") or "").strip()
    hint = (data.get("hint") or "").strip()
    if not image_data_url and not hint:
        return jsonify({"error": "Upload a meal photo or describe your plate"}), 400

    with db.get_conn() as conn:
        profile = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (g.user["user_id"],)).fetchone()
        )

    api_key = (
        profile.get("openrouter_api_key")
        or os.environ.get("OPENROUTER_API_KEY", "")
    ).strip()
    vision_model = (
        data.get("model")
        or "google/gemma-3-27b-it:free"
    ).strip()

    items: list[dict[str, Any]] | None = None
    mode = "local_fallback"
    model_used = "AuraFit Meal Estimator (Local)"
    note = ""

    if api_key and image_data_url.startswith("data:image/"):
        prompt = (
            "Identify the foods visible in this meal photo and estimate calories and macros. "
            f"User hint: '{hint or 'none'}'. "
            "Respond ONLY with valid JSON: "
            '{"items": [{"food_name": "...", "serving": "...", "calories": 250, "protein_g": 15, "carbs_g": 30, "fat_g": 8, "fiber_g": 3}]}'
        )
        try:
            resp = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost:5050",
                    "X-Title": "AuraFit Meal Vision",
                },
                json={
                    "model": vision_model,
                    "temperature": 0.3,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": image_data_url}},
                            ],
                        }
                    ],
                },
                timeout=25,
            )
            if resp.ok:
                payload = resp.json()
                parsed = extract_json_object(payload["choices"][0]["message"]["content"])
                if isinstance(parsed.get("items"), list) and parsed["items"]:
                    items = parsed["items"]
                    mode = "openrouter_vision"
                    model_used = payload.get("model") or vision_model
            else:
                note = f"OpenRouter Vision returned HTTP {resp.status_code}; using editable local estimate."
        except Exception as exc:
            note = f"OpenRouter Vision unavailable ({exc}); using editable local estimate."
    else:
        note = "No OpenRouter key configured — generated editable local estimate from your meal hint/photo."

    if not items:
        items = fallback_meal_photo_estimate(hint)

    return jsonify({"items": items, "mode": mode, "model_used": model_used, "note": note})


# -------------------------
# Weekly AI Grocery & Meal Prep Generator
# -------------------------


def fallback_grocery_plan(profile: dict[str, Any]) -> dict[str, Any]:
    """Generate a budget-friendly weekly grocery & prep plan tailored to macros."""
    goal_label = {
        "lose": "Fat Loss",
        "lean_lose": "Lean Cut",
        "maintain": "Maintenance",
        "gain": "Lean Muscle Gain",
    }.get(profile["goal"], "Balanced Fitness")
    return {
        "plan_title": f"7-Day {goal_label} Student Grocery & Prep Plan",
        "daily_targets_summary": (
            f"{profile['daily_calories']} kcal · {profile['protein_g']}g P · "
            f"{profile['carbs_g']}g C · {profile['fat_g']}g F"
        ),
        "categories": [
            {
                "name": "High-Protein Staples",
                "items": [
                    "Eggs (30-pack) or Tofu (600g)",
                    "Low-fat Paneer (600g) / Chicken Breast (1 kg)",
                    "Greek Yogurt / Curd (1 kg)",
                    "Yellow Moong & Toor Dal (1 kg)",
                    "Whey Protein or Roasted Chana (500g)",
                ],
            },
            {
                "name": "Smart Complex Carbs",
                "items": [
                    "Rolled Oats (1 kg)",
                    "Whole Wheat Atta / Brown Bread",
                    "Basmati / Brown Rice (1 kg)",
                    "Poha & Sprouts Mix (500g)",
                    "Bananas (1 dozen) & Apples (6 pcs)",
                ],
            },
            {
                "name": "Healthy Fats & Fiber",
                "items": [
                    "Unsweetened Peanut Butter (340g)",
                    "Almonds & Chia Seeds (250g)",
                    "Spinach, Tomatoes, Onions, Cucumbers",
                    "Olive / Mustard Oil & Lemon",
                ],
            },
        ],
        "meal_prep_ideas": [
            "Overnight Protein Oats: Batch-prep 3 jars of oats + milk + chia + 1 banana for fast college mornings.",
            "High-Protein Lunch Bowl: Pair 150g grilled chicken or paneer bhurji with dal + 1 cup steamed rice.",
            "5-Minute Evening Snack: Sprouts veggie chaat or hung curd with roasted almonds.",
        ],
    }


@app.route("/api/ai/grocery-plan", methods=["POST"])
@require_auth
def generate_grocery_plan() -> Any:
    data = request.get_json(silent=True) or {}
    diet_pref = (data.get("diet_pref") or "balanced").strip()
    user_id = g.user["user_id"]

    with db.get_conn() as conn:
        profile = dict(
            conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
        )
        favs = conn.execute(
            "SELECT food_name FROM food_logs WHERE user_id = ? GROUP BY food_name ORDER BY COUNT(*) DESC LIMIT 6",
            (user_id,),
        ).fetchall()

    api_key = (
        profile.get("openrouter_api_key")
        or os.environ.get("OPENROUTER_API_KEY", "")
    ).strip()
    model = (
        profile.get("openrouter_model")
        or os.environ.get("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    ).strip()

    plan: dict[str, Any] | None = None
    mode = "local_fallback"
    model_used = "AuraFit Budget Prep Planner (Local)"
    note = ""

    if api_key:
        prompt = (
            "Create a practical, student-budget 7-day grocery list & 3 meal prep ideas. "
            f"Diet preference: {diet_pref}. Goal: {profile['goal']}. "
            f"Daily targets: {profile['daily_calories']} kcal, {profile['protein_g']}g protein, "
            f"{profile['carbs_g']}g carbs, {profile['fat_g']}g fat. "
            f"User frequent foods: {[f['food_name'] for f in favs]}. "
            "Reply ONLY with valid JSON matching: "
            '{"plan_title": "...", "daily_targets_summary": "...", '
            '"categories": [{"name": "...", "items": ["...", "..."]}], '
            '"meal_prep_ideas": ["...", "...", "..."]}'
        )
        try:
            resp = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost:5050",
                    "X-Title": "AuraFit Grocery Planner",
                },
                json={
                    "model": model,
                    "temperature": 0.45,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=25,
            )
            if resp.ok:
                payload = resp.json()
                plan = extract_json_object(payload["choices"][0]["message"]["content"])
                mode = "openrouter"
                model_used = payload.get("model") or model
            else:
                note = f"OpenRouter returned HTTP {resp.status_code}; used local grocery planner."
        except Exception as exc:
            note = f"OpenRouter unavailable ({exc}); used local grocery planner."
    else:
        note = "Generated locally. Add your free OpenRouter key in Sync & Profile for custom AI meal-prep plans."

    if not plan or not plan.get("categories"):
        plan = fallback_grocery_plan(profile)

    return jsonify({"plan": plan, "mode": mode, "model_used": model_used, "note": note})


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
# Saved Recipe & Seed-Mix Builder
# -------------------------


def compute_recipe_totals(ingredients: list[dict[str, Any]], servings: int) -> dict[str, Any]:
    """Sum macros and all 23 micronutrients across weighted ingredients and divide by servings."""
    div = max(1, servings)
    sums: dict[str, float] = {
        "calories": 0.0,
        "protein_g": 0.0,
        "carbs_g": 0.0,
        "fat_g": 0.0,
        "fiber_g": 0.0,
        **{col: 0.0 for col in db.MICRONUTRIENT_COLUMNS},
    }
    for ing in ingredients:
        qty = max(0.0, float(ing.get("qty") or 1.0))
        for k in sums:
            sums[k] += float(ing.get(k) or 0.0) * qty

    per_serving: dict[str, Any] = {
        "calories": int(round(sums["calories"] / div)),
        "protein_g": round(sums["protein_g"] / div, 1),
        "carbs_g": round(sums["carbs_g"] / div, 1),
        "fat_g": round(sums["fat_g"] / div, 1),
        "fiber_g": round(sums["fiber_g"] / div, 1),
    }
    for col in db.MICRONUTRIENT_COLUMNS:
        per_serving[col] = round(sums[col] / div, 1)
    return per_serving


@app.route("/api/recipes", methods=["GET", "POST"])
@require_auth
def recipes_endpoint() -> Any:
    user_id = g.user["user_id"]
    with db.get_conn() as conn:
        if request.method == "GET":
            rows = conn.execute(
                "SELECT * FROM saved_recipes WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
            recipes = [
                {
                    "id": r["id"],
                    "recipe_name": r["recipe_name"],
                    "servings": r["servings"],
                    "ingredients": json.loads(r["ingredients_json"]),
                    "per_serving": json.loads(r["per_serving_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
            return jsonify({"recipes": recipes})

        data = request.get_json(silent=True) or {}
        recipe_name = (data.get("recipe_name") or "").strip()
        ingredients = data.get("ingredients") or []
        servings = max(1, int(data.get("servings") or 1))
        if not recipe_name or not isinstance(ingredients, list) or not ingredients:
            return jsonify({"error": "Recipe name and at least 1 ingredient are required"}), 400

        per_serving = compute_recipe_totals(ingredients, servings)
        compact_ings = [
            {
                "name": str(i.get("name") or "Ingredient")[:80],
                "serving": str(i.get("serving") or "1 unit")[:40],
                "qty": max(0.1, round(float(i.get("qty") or 1.0), 2)),
                "calories": round(float(i.get("calories") or 0) * float(i.get("qty") or 1.0)),
                "protein_g": round(float(i.get("protein_g") or 0) * float(i.get("qty") or 1.0), 1),
            }
            for i in ingredients
        ]
        now_iso = db.utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO saved_recipes (
                user_id, recipe_name, servings, ingredients_json, per_serving_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                recipe_name[:100],
                servings,
                json.dumps(compact_ings),
                json.dumps(per_serving),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        rid = cur.lastrowid
    return jsonify(
        {
            "recipe": {
                "id": rid,
                "recipe_name": recipe_name[:100],
                "servings": servings,
                "ingredients": compact_ings,
                "per_serving": per_serving,
            }
        }
    ), 201


@app.route("/api/recipes/<int:recipe_id>/log", methods=["POST"])
@require_auth
def log_saved_recipe(recipe_id: int) -> Any:
    data = request.get_json(silent=True) or {}
    log_date = parse_iso_date(data.get("log_date"))
    meal_type = data.get("meal_type", "snack")
    mult = max(0.25, float(data.get("multiplier") or 1.0))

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
            "serving": f"{mult:g} serving(s)" if mult != 1.0 else "1 serving (recipe)",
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
        conn.commit()
        created = dict(conn.execute("SELECT * FROM food_logs WHERE id = ?", (new_id,)).fetchone())
    return jsonify({"food_log": created}), 201


@app.route("/api/recipes/<int:recipe_id>", methods=["DELETE"])
@require_auth
def delete_recipe(recipe_id: int) -> Any:
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM saved_recipes WHERE id = ? AND user_id = ?",
            (recipe_id, g.user["user_id"]),
        )
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Recipe not found"}), 404
    return jsonify({"ok": True})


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
        headers={"Content-Disposition": "attachment; filename=aurafit-nutrition-logs.csv"},
    )


# -------------------------
# Admin Dashboard (Users & Sessions Management)
# -------------------------


@app.route("/api/admin/users", methods=["GET"])
@require_admin
def admin_list_users() -> Any:
    """List all registered permanent & guest users with BMI, logs count, and device sessions."""
    q = (request.args.get("q") or "").strip().lower()
    flt = (request.args.get("filter") or "all").strip().lower()

    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.email, u.name, u.is_admin, u.is_guest, u.created_at,
                   p.goal, p.weight_kg, p.height_cm, p.daily_calories, p.onboarding_completed,
                   (SELECT COUNT(*) FROM food_logs f WHERE f.user_id = u.id) AS food_count,
                   (SELECT COUNT(*) FROM workout_logs w WHERE w.user_id = u.id) AS workout_count,
                   (SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.id) AS active_sessions,
                   (SELECT GROUP_CONCAT(DISTINCT s.platform) FROM sessions s WHERE s.user_id = u.id) AS platforms,
                   (SELECT MAX(s.last_seen) FROM sessions s WHERE s.user_id = u.id) AS last_seen
            FROM users u
            LEFT JOIN profiles p ON p.user_id = u.id
            ORDER BY u.id DESC
            """
        ).fetchall()
        total_food = conn.execute("SELECT COUNT(*) AS c FROM food_logs").fetchone()["c"]
        total_sess = conn.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"]

    all_users = []
    for r in rows:
        item = dict(r)
        bmi_info = db.calculate_bmi(float(item.get("height_cm") or 170), float(item.get("weight_kg") or 70))
        item["is_admin"] = bool(item.get("is_admin"))
        item["is_guest"] = bool(item.get("is_guest"))
        item["onboarding_completed"] = bool(item.get("onboarding_completed"))
        item["bmi"] = bmi_info["bmi"]
        item["bmi_category"] = bmi_info["bmi_category"]
        item["platforms"] = item.get("platforms") or "none"
        all_users.append(item)

    stats = {
        "total_users": len(all_users),
        "permanent_users": sum(1 for u in all_users if not u["is_guest"]),
        "guest_users": sum(1 for u in all_users if u["is_guest"]),
        "admin_users": sum(1 for u in all_users if u["is_admin"]),
        "active_sessions": total_sess,
        "total_food_logs": total_food,
    }

    filtered = []
    for u in all_users:
        if flt == "guest" and not u["is_guest"]:
            continue
        if flt == "permanent" and u["is_guest"]:
            continue
        if flt == "admin" and not u["is_admin"]:
            continue
        if q and q not in u["name"].lower() and q not in u["email"].lower():
            continue
        filtered.append(u)

    return jsonify({"stats": stats, "users": filtered})


@app.route("/api/admin/users/<int:target_id>/toggle-admin", methods=["POST"])
@require_admin
def admin_toggle_role(target_id: int) -> Any:
    if target_id == g.user["user_id"]:
        return jsonify({"error": "Cannot change your own admin role"}), 400
    with db.get_conn() as conn:
        u = conn.execute("SELECT id, is_admin, is_guest FROM users WHERE id = ?", (target_id,)).fetchone()
        if not u:
            return jsonify({"error": "User not found"}), 404
        if u["is_guest"]:
            return jsonify({"error": "Guest accounts cannot be made admin"}), 400
        next_role = 0 if u["is_admin"] else 1
        conn.execute("UPDATE users SET is_admin = ? WHERE id = ?", (next_role, target_id))
        conn.commit()
    return jsonify({"is_admin": bool(next_role)})


@app.route("/api/admin/users/<int:target_id>/revoke", methods=["POST"])
@require_admin
def admin_revoke_sessions(target_id: int) -> Any:
    with db.get_conn() as conn:
        cur = conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
        conn.commit()
    return jsonify({"revoked": cur.rowcount})


@app.route("/api/admin/users/<int:target_id>", methods=["DELETE"])
@require_admin
def admin_delete_user(target_id: int) -> Any:
    if target_id == g.user["user_id"]:
        return jsonify({"error": "Cannot delete your own active admin account"}), 400
    with db.get_conn() as conn:
        cur = conn.execute("DELETE FROM users WHERE id = ?", (target_id,))
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "User not found"}), 404
    return jsonify({"ok": True})


# -------------------------
# In-App Update Checker
# -------------------------


def parse_semver_tuple(ver: str) -> tuple[int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


@app.route("/api/app/update-check", methods=["GET"])
@require_auth
def check_app_update() -> Any:
    """Check GitHub Releases (mobile-latest) for newer AuraFit builds & ABI APKs."""
    client_version = (request.args.get("current_version") or APP_VERSION).strip()
    try:
        client_build = int(request.args.get("current_build") or APP_BUILD)
    except ValueError:
        client_build = APP_BUILD

    fallback_assets = {
        "universal": "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-universal.apk",
        "arm64_v8a": "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-arm64-v8a.apk",
        "armeabi_v7a": "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-armeabi-v7a.apk",
        "x86_64": "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-x86_64.apk",
    }

    try:
        resp = requests.get(
            GITHUB_RELEASE_API,
            timeout=5.0,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "AuraFit-Updater/2.2"},
        )
        if not resp.ok:
            return jsonify(
                {
                    "current_version": client_version,
                    "current_build": client_build,
                    "latest_version": APP_VERSION,
                    "latest_build": APP_BUILD,
                    "update_available": False,
                    "release_url": "https://github.com/rokan27/aurafit/releases/tag/mobile-latest",
                    "release_notes": "Could not reach GitHub Releases right now.",
                    "assets": fallback_assets,
                }
            )
        rel = resp.json()
        latest_version = APP_VERSION
        latest_build = APP_BUILD
        assets_map = dict(fallback_assets)
        version_json_url = None
        for a in rel.get("assets", []):
            nm = str(a.get("name") or "")
            dl = str(a.get("browser_download_url") or "")
            if nm == "version.json" and dl:
                version_json_url = dl
            elif "arm64-v8a" in nm and dl:
                assets_map["arm64_v8a"] = dl
            elif "armeabi-v7a" in nm and dl:
                assets_map["armeabi_v7a"] = dl
            elif "x86_64" in nm and dl:
                assets_map["x86_64"] = dl
            elif "universal" in nm and dl:
                assets_map["universal"] = dl

        if version_json_url:
            try:
                v_resp = requests.get(version_json_url, timeout=4.0)
                if v_resp.ok:
                    v_data = v_resp.json()
                    latest_version = str(v_data.get("version") or latest_version)
                    latest_build = int(v_data.get("version_code") or latest_build)
            except (requests.RequestException, ValueError):
                pass
        else:
            m = re.search(r"v(\d+\.\d+\.\d+)", str(rel.get("name") or ""))
            if m:
                latest_version = m.group(1)

        is_newer = (
            parse_semver_tuple(latest_version) > parse_semver_tuple(client_version)
            or latest_build > client_build
        )
        return jsonify(
            {
                "current_version": client_version,
                "current_build": client_build,
                "latest_version": latest_version,
                "latest_build": latest_build,
                "update_available": is_newer,
                "published_at": rel.get("published_at") or "",
                "release_url": rel.get("html_url") or "https://github.com/rokan27/aurafit/releases/tag/mobile-latest",
                "release_notes": rel.get("body") or "",
                "assets": assets_map,
            }
        )
    except requests.RequestException:
        return jsonify(
            {
                "current_version": client_version,
                "current_build": client_build,
                "latest_version": APP_VERSION,
                "latest_build": APP_BUILD,
                "update_available": False,
                "offline": True,
                "release_url": "https://github.com/rokan27/aurafit/releases/tag/mobile-latest",
                "release_notes": "Offline — connect to the internet to check for updates.",
                "assets": fallback_assets,
            }
        )


if __name__ == "__main__":
    port = int(os.environ.get("AURAFIT_PORT", "5050"))
    print(f"AuraFit server running at http://127.0.0.1:{port} (LAN enabled on 0.0.0.0:{port})")
    app.run(host="0.0.0.0", port=port, debug=False)
