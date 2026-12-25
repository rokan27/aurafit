"""SQLite database layer, schema initialization, nutrition catalog, and demo seed data."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import struct
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent / "aurafit.db"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_conn() -> sqlite3.Connection:
    """Create a SQLite connection with row dictionary access and foreign keys."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash a password with PBKDF2-HMAC-SHA256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        120_000,
    ).hex()
    return digest, actual_salt


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    """Constant-time password verification."""
    digest, _ = hash_password(password, salt)
    return hmac.compare_digest(digest, expected_hash)


def hash_token(raw_token: str) -> str:
    """Hash transient verification/reset tokens using SHA-256 before DB persistence."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_totp_secret() -> str:
    """Generate a base32-encoded 20-byte secret for RFC 6238 TOTP MFA."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def verify_totp_code(secret_b32: str, code: str, window: int = 1) -> bool:
    """Verify a 6-digit RFC 6238 TOTP code against the base32 secret with +/-30s drift window."""
    clean_code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(clean_code) != 6 or not secret_b32:
        return False
    padded = secret_b32.strip().upper() + "=" * ((8 - len(secret_b32.strip()) % 8) % 8)
    try:
        key = base64.b32decode(padded, casefold=True)
    except Exception:
        return False
    now_step = int(time.time() // 30)
    for offset in range(-window, window + 1):
        msg = struct.pack(">Q", now_step + offset)
        h = hmac.new(key, msg, hashlib.sha1).digest()
        pos = h[-1] & 0x0F
        num = ((h[pos] & 0x7F) << 24) | (h[pos + 1] << 16) | (h[pos + 2] << 8) | h[pos + 3]
        otp = f"{num % 1_000_000:06d}"
        if hmac.compare_digest(otp, clean_code):
            return True
    return False


def calculate_targets(
    age: int,
    gender: str,
    height_cm: float,
    weight_kg: float,
    activity_level: str,
    goal: str,
) -> dict[str, int]:
    """Calculate BMR, TDEE, and daily macro targets using Mifflin-St Jeor."""
    base = (10.0 * weight_kg) + (6.25 * height_cm) - (5.0 * age)
    bmr = base + (5.0 if gender == "male" else -161.0 if gender == "female" else -78.0)

    multipliers = {
        "sedentary": 1.2,
        "light": 1.375,
        "moderate": 1.55,
        "active": 1.725,
        "athlete": 1.9,
    }
    tdee = bmr * multipliers.get(activity_level, 1.55)

    goal_offsets = {
        "lose": -450,
        "lean_lose": -250,
        "maintain": 0,
        "gain": 300,
    }
    daily_calories = max(1200, int(round(tdee + goal_offsets.get(goal, 0))))

    protein_per_kg = 1.9 if goal in ("lose", "lean_lose", "gain") else 1.6
    protein_g = max(60, int(round(weight_kg * protein_per_kg)))
    fat_g = max(35, int(round((daily_calories * 0.27) / 9.0)))
    remaining_kcal = max(200, daily_calories - (protein_g * 4 + fat_g * 9))
    carbs_g = int(round(remaining_kcal / 4.0))
    water_ml_target = int(round(weight_kg * 35))

    return {
        "daily_calories": daily_calories,
        "protein_g": protein_g,
        "carbs_g": carbs_g,
        "fat_g": fat_g,
        "water_ml_target": water_ml_target,
    }


def calculate_bmi(height_cm: float, weight_kg: float) -> dict[str, Any]:
    """Compute BMI, category label, and healthy weight range from height and weight."""
    h_m = max(0.8, float(height_cm or 170.0) / 100.0)
    w_kg = max(25.0, float(weight_kg or 70.0))
    bmi = round(w_kg / (h_m * h_m), 1)
    if bmi < 18.5:
        category = "Underweight"
    elif bmi < 25.0:
        category = "Normal"
    elif bmi < 30.0:
        category = "Overweight"
    else:
        category = "Obese"
    return {
        "bmi": bmi,
        "bmi_category": category,
        "healthy_weight_min_kg": round(18.5 * h_m * h_m, 1),
        "healthy_weight_max_kg": round(24.9 * h_m * h_m, 1),
    }


MICRONUTRIENT_COLUMNS: tuple[str, ...] = (
    "vitamin_a_mcg",
    "vitamin_c_mg",
    "vitamin_d_mcg",
    "vitamin_e_mg",
    "vitamin_k_mcg",
    "vitamin_b1_mg",
    "vitamin_b2_mg",
    "vitamin_b3_mg",
    "vitamin_b6_mg",
    "vitamin_b9_mcg",
    "vitamin_b12_mcg",
    "iron_mg",
    "calcium_mg",
    "magnesium_mg",
    "zinc_mg",
    "potassium_mg",
    "phosphorus_mg",
    "selenium_mcg",
    "sodium_mg",
    "sugar_g",
    "caffeine_mg",
    "cholesterol_mg",
    "saturated_fat_g",
)


def calculate_nutrient_limits(gender: str, daily_calories: int) -> list[dict[str, Any]]:
    """Return daily RDA goals and safe upper-limit thresholds across all vitamins, minerals, and limits."""
    is_female = gender == "female"
    return [
        # Vitamins
        {"key": "vitamin_a_mcg", "label": "Vitamin A", "unit": "mcg", "category": "vitamin", "target": 700 if is_female else 900, "upper_limit": 3000, "kind": "min"},
        {"key": "vitamin_c_mg", "label": "Vitamin C", "unit": "mg", "category": "vitamin", "target": 75 if is_female else 90, "upper_limit": 2000, "kind": "min"},
        {"key": "vitamin_d_mcg", "label": "Vitamin D", "unit": "mcg", "category": "vitamin", "target": 15, "upper_limit": 100, "kind": "min"},
        {"key": "vitamin_e_mg", "label": "Vitamin E", "unit": "mg", "category": "vitamin", "target": 15, "upper_limit": 1000, "kind": "min"},
        {"key": "vitamin_k_mcg", "label": "Vitamin K", "unit": "mcg", "category": "vitamin", "target": 90 if is_female else 120, "upper_limit": None, "kind": "min"},
        {"key": "vitamin_b1_mg", "label": "Vitamin B1 (Thiamine)", "unit": "mg", "category": "vitamin", "target": 1.1 if is_female else 1.2, "upper_limit": None, "kind": "min"},
        {"key": "vitamin_b2_mg", "label": "Vitamin B2 (Riboflavin)", "unit": "mg", "category": "vitamin", "target": 1.1 if is_female else 1.3, "upper_limit": None, "kind": "min"},
        {"key": "vitamin_b3_mg", "label": "Vitamin B3 (Niacin)", "unit": "mg", "category": "vitamin", "target": 14 if is_female else 16, "upper_limit": 35, "kind": "min"},
        {"key": "vitamin_b6_mg", "label": "Vitamin B6", "unit": "mg", "category": "vitamin", "target": 1.3, "upper_limit": 100, "kind": "min"},
        {"key": "vitamin_b9_mcg", "label": "Vitamin B9 (Folate)", "unit": "mcg", "category": "vitamin", "target": 400, "upper_limit": 1000, "kind": "min"},
        {"key": "vitamin_b12_mcg", "label": "Vitamin B12", "unit": "mcg", "category": "vitamin", "target": 2.4, "upper_limit": None, "kind": "min"},
        # Minerals
        {"key": "iron_mg", "label": "Iron", "unit": "mg", "category": "mineral", "target": 18 if is_female else 8, "upper_limit": 45, "kind": "min"},
        {"key": "calcium_mg", "label": "Calcium", "unit": "mg", "category": "mineral", "target": 1000, "upper_limit": 2500, "kind": "min"},
        {"key": "magnesium_mg", "label": "Magnesium", "unit": "mg", "category": "mineral", "target": 310 if is_female else 400, "upper_limit": None, "kind": "min"},
        {"key": "zinc_mg", "label": "Zinc", "unit": "mg", "category": "mineral", "target": 8 if is_female else 11, "upper_limit": 40, "kind": "min"},
        {"key": "potassium_mg", "label": "Potassium", "unit": "mg", "category": "mineral", "target": 2600 if is_female else 3400, "upper_limit": None, "kind": "min"},
        {"key": "phosphorus_mg", "label": "Phosphorus", "unit": "mg", "category": "mineral", "target": 700, "upper_limit": 4000, "kind": "min"},
        {"key": "selenium_mcg", "label": "Selenium", "unit": "mcg", "category": "mineral", "target": 55, "upper_limit": 400, "kind": "min"},
        # Daily Watch-Out Limits & Fiber
        {"key": "fiber_g", "label": "Dietary Fiber", "unit": "g", "category": "limit", "target": max(25, round((daily_calories / 1000) * 14)), "upper_limit": None, "kind": "min"},
        {"key": "caffeine_mg", "label": "Caffeine", "unit": "mg", "category": "limit", "target": 400, "upper_limit": 400, "kind": "max"},
        {"key": "sodium_mg", "label": "Sodium", "unit": "mg", "category": "limit", "target": 2300, "upper_limit": 2300, "kind": "max"},
        {"key": "sugar_g", "label": "Total Sugar", "unit": "g", "category": "limit", "target": 25 if is_female else 36, "upper_limit": 25 if is_female else 36, "kind": "max"},
        {"key": "saturated_fat_g", "label": "Saturated Fat", "unit": "g", "category": "limit", "target": 22, "upper_limit": 22, "kind": "max"},
        {"key": "cholesterol_mg", "label": "Cholesterol", "unit": "mg", "category": "limit", "target": 300, "upper_limit": 300, "kind": "max"},
    ]


CURATED_FOODS: list[dict[str, Any]] = [
    {"name": "Oatmeal with Milk & Chia", "cuisine": "global", "food_group": "breakfast", "serving": "1 bowl (250g)", "calories": 285, "protein_g": 11.0, "carbs_g": 44.0, "fat_g": 7.0, "fiber_g": 6.5, "vitamin_a_mcg": 95, "vitamin_c_mg": 2.0, "vitamin_d_mcg": 1.8, "vitamin_e_mg": 0.9, "vitamin_k_mcg": 1.5, "vitamin_b1_mg": 0.35, "vitamin_b2_mg": 0.38, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.15, "vitamin_b9_mcg": 32, "vitamin_b12_mcg": 0.9, "iron_mg": 2.4, "calcium_mg": 240, "magnesium_mg": 92, "zinc_mg": 1.9, "potassium_mg": 380, "phosphorus_mg": 280, "selenium_mcg": 14, "sodium_mg": 110, "sugar_g": 9.5, "caffeine_mg": 0, "cholesterol_mg": 12, "saturated_fat_g": 2.2, "barcode": "8901001"},
    {"name": "Boiled Eggs (2 large)", "cuisine": "global", "food_group": "protein", "serving": "2 eggs (100g)", "calories": 155, "protein_g": 12.6, "carbs_g": 1.1, "fat_g": 10.6, "fiber_g": 0.0, "vitamin_a_mcg": 149, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 2.2, "vitamin_e_mg": 1.0, "vitamin_k_mcg": 0.3, "vitamin_b1_mg": 0.07, "vitamin_b2_mg": 0.51, "vitamin_b3_mg": 0.1, "vitamin_b6_mg": 0.12, "vitamin_b9_mcg": 44, "vitamin_b12_mcg": 1.1, "iron_mg": 1.2, "calcium_mg": 50, "magnesium_mg": 10, "zinc_mg": 1.1, "potassium_mg": 126, "phosphorus_mg": 172, "selenium_mcg": 30.8, "sodium_mg": 124, "sugar_g": 1.1, "caffeine_mg": 0, "cholesterol_mg": 372, "saturated_fat_g": 3.3, "barcode": "8901002"},
    {"name": "Paneer Bhurji (Low Oil)", "cuisine": "indian", "food_group": "protein", "serving": "150g", "calories": 295, "protein_g": 21.0, "carbs_g": 6.5, "fat_g": 20.5, "fiber_g": 1.2, "vitamin_a_mcg": 180, "vitamin_c_mg": 14.0, "vitamin_d_mcg": 0.4, "vitamin_e_mg": 1.2, "vitamin_k_mcg": 8.0, "vitamin_b1_mg": 0.08, "vitamin_b2_mg": 0.32, "vitamin_b3_mg": 0.7, "vitamin_b6_mg": 0.14, "vitamin_b9_mcg": 28, "vitamin_b12_mcg": 0.8, "iron_mg": 1.1, "calcium_mg": 420, "magnesium_mg": 28, "zinc_mg": 2.4, "potassium_mg": 260, "phosphorus_mg": 310, "selenium_mcg": 12, "sodium_mg": 460, "sugar_g": 2.5, "caffeine_mg": 0, "cholesterol_mg": 52, "saturated_fat_g": 11.5, "barcode": "8901003"},
    {"name": "Whole Wheat Roti (2 pcs)", "cuisine": "indian", "food_group": "mains", "serving": "2 rotis (80g)", "calories": 210, "protein_g": 7.2, "carbs_g": 41.0, "fat_g": 2.0, "fiber_g": 5.8, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.5, "vitamin_k_mcg": 1.2, "vitamin_b1_mg": 0.24, "vitamin_b2_mg": 0.11, "vitamin_b3_mg": 3.1, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 26, "vitamin_b12_mcg": 0.0, "iron_mg": 2.6, "calcium_mg": 28, "magnesium_mg": 68, "zinc_mg": 1.5, "potassium_mg": 210, "phosphorus_mg": 165, "selenium_mcg": 18, "sodium_mg": 220, "sugar_g": 0.8, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.4, "barcode": "8901004"},
    {"name": "Dal Tadka (Yellow Lentils)", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (200g)", "calories": 220, "protein_g": 11.5, "carbs_g": 31.0, "fat_g": 5.5, "fiber_g": 7.0, "vitamin_a_mcg": 35, "vitamin_c_mg": 9.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.8, "vitamin_k_mcg": 6.0, "vitamin_b1_mg": 0.28, "vitamin_b2_mg": 0.14, "vitamin_b3_mg": 1.8, "vitamin_b6_mg": 0.24, "vitamin_b9_mcg": 145, "vitamin_b12_mcg": 0.0, "iron_mg": 3.3, "calcium_mg": 42, "magnesium_mg": 64, "zinc_mg": 1.7, "potassium_mg": 460, "phosphorus_mg": 195, "selenium_mcg": 6, "sodium_mg": 540, "sugar_g": 2.1, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.1, "barcode": "8901005"},
    {"name": "Grilled Chicken Breast", "cuisine": "global", "food_group": "protein", "serving": "150g", "calories": 248, "protein_g": 46.5, "carbs_g": 0.0, "fat_g": 5.4, "fiber_g": 0.0, "vitamin_a_mcg": 9, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.2, "vitamin_e_mg": 0.4, "vitamin_k_mcg": 0.4, "vitamin_b1_mg": 0.11, "vitamin_b2_mg": 0.18, "vitamin_b3_mg": 16.5, "vitamin_b6_mg": 0.9, "vitamin_b9_mcg": 6, "vitamin_b12_mcg": 0.5, "iron_mg": 1.6, "calcium_mg": 22, "magnesium_mg": 44, "zinc_mg": 1.5, "potassium_mg": 490, "phosphorus_mg": 340, "selenium_mcg": 36, "sodium_mg": 390, "sugar_g": 0.0, "caffeine_mg": 0, "cholesterol_mg": 128, "saturated_fat_g": 1.5, "barcode": "8901006"},
    {"name": "Steamed Basmati Rice", "cuisine": "indian", "food_group": "mains", "serving": "1 cup (160g)", "calories": 205, "protein_g": 4.3, "carbs_g": 44.5, "fat_g": 0.4, "fiber_g": 0.6, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.7, "vitamin_b6_mg": 0.12, "vitamin_b9_mcg": 8, "vitamin_b12_mcg": 0.0, "iron_mg": 0.6, "calcium_mg": 16, "magnesium_mg": 19, "zinc_mg": 0.8, "potassium_mg": 55, "phosphorus_mg": 68, "selenium_mcg": 11, "sodium_mg": 12, "sugar_g": 0.1, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.1, "barcode": "8901007"},
    {"name": "Greek Yogurt / Hung Curd (Dahi)", "cuisine": "indian", "food_group": "protein", "serving": "150g", "calories": 135, "protein_g": 13.0, "carbs_g": 7.0, "fat_g": 5.5, "fiber_g": 0.0, "vitamin_a_mcg": 65, "vitamin_c_mg": 0.5, "vitamin_d_mcg": 0.1, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.3, "vitamin_b1_mg": 0.05, "vitamin_b2_mg": 0.36, "vitamin_b3_mg": 0.3, "vitamin_b6_mg": 0.09, "vitamin_b9_mcg": 16, "vitamin_b12_mcg": 1.0, "iron_mg": 0.1, "calcium_mg": 210, "magnesium_mg": 18, "zinc_mg": 0.9, "potassium_mg": 240, "phosphorus_mg": 190, "selenium_mcg": 14, "sodium_mg": 65, "sugar_g": 6.0, "caffeine_mg": 0, "cholesterol_mg": 15, "saturated_fat_g": 3.4, "barcode": "8901008"},
    {"name": "Whey Protein Shake", "cuisine": "global", "food_group": "protein", "serving": "1 scoop (32g)", "calories": 124, "protein_g": 24.0, "carbs_g": 3.0, "fat_g": 1.5, "fiber_g": 0.5, "vitamin_a_mcg": 12, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.05, "vitamin_b2_mg": 0.28, "vitamin_b3_mg": 0.4, "vitamin_b6_mg": 0.12, "vitamin_b9_mcg": 10, "vitamin_b12_mcg": 1.2, "iron_mg": 0.4, "calcium_mg": 160, "magnesium_mg": 25, "zinc_mg": 0.6, "potassium_mg": 180, "phosphorus_mg": 120, "selenium_mcg": 8, "sodium_mg": 135, "sugar_g": 1.5, "caffeine_mg": 0, "cholesterol_mg": 35, "saturated_fat_g": 0.8, "barcode": "8901009"},
    {"name": "Banana (Medium)", "cuisine": "indian", "food_group": "fruits", "serving": "1 piece (118g)", "calories": 105, "protein_g": 1.3, "carbs_g": 27.0, "fat_g": 0.4, "fiber_g": 3.1, "vitamin_a_mcg": 4, "vitamin_c_mg": 10.3, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.6, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.09, "vitamin_b3_mg": 0.8, "vitamin_b6_mg": 0.43, "vitamin_b9_mcg": 24, "vitamin_b12_mcg": 0.0, "iron_mg": 0.3, "calcium_mg": 6, "magnesium_mg": 32, "zinc_mg": 0.2, "potassium_mg": 422, "phosphorus_mg": 26, "selenium_mcg": 1.2, "sodium_mg": 1, "sugar_g": 14.4, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.1, "barcode": "8901010"},
    {"name": "Roasted Almonds (Badam)", "cuisine": "indian", "food_group": "snacks", "serving": "20g (16 nuts)", "calories": 116, "protein_g": 4.2, "carbs_g": 4.3, "fat_g": 10.0, "fiber_g": 2.5, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 5.2, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.22, "vitamin_b3_mg": 0.7, "vitamin_b6_mg": 0.03, "vitamin_b9_mcg": 9, "vitamin_b12_mcg": 0.0, "iron_mg": 0.7, "calcium_mg": 54, "magnesium_mg": 54, "zinc_mg": 0.6, "potassium_mg": 146, "phosphorus_mg": 96, "selenium_mcg": 0.8, "sodium_mg": 65, "sugar_g": 0.9, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.8, "barcode": "8901011"},
    {"name": "Idli with Sambar (3 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "1 plate", "calories": 290, "protein_g": 9.8, "carbs_g": 54.0, "fat_g": 3.6, "fiber_g": 5.4, "vitamin_a_mcg": 55, "vitamin_c_mg": 16.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.6, "vitamin_k_mcg": 12.0, "vitamin_b1_mg": 0.2, "vitamin_b2_mg": 0.15, "vitamin_b3_mg": 1.6, "vitamin_b6_mg": 0.2, "vitamin_b9_mcg": 62, "vitamin_b12_mcg": 0.0, "iron_mg": 2.4, "calcium_mg": 65, "magnesium_mg": 52, "zinc_mg": 1.1, "potassium_mg": 340, "phosphorus_mg": 135, "selenium_mcg": 6, "sodium_mg": 680, "sugar_g": 3.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.9, "barcode": "8901012"},
    {"name": "Masala Dosa (Light Ghee)", "cuisine": "indian", "food_group": "breakfast", "serving": "1 dosa", "calories": 360, "protein_g": 8.0, "carbs_g": 56.0, "fat_g": 11.0, "fiber_g": 4.0, "vitamin_a_mcg": 42, "vitamin_c_mg": 12.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.7, "vitamin_k_mcg": 8.0, "vitamin_b1_mg": 0.18, "vitamin_b2_mg": 0.11, "vitamin_b3_mg": 1.9, "vitamin_b6_mg": 0.26, "vitamin_b9_mcg": 38, "vitamin_b12_mcg": 0.0, "iron_mg": 2.1, "calcium_mg": 45, "magnesium_mg": 46, "zinc_mg": 0.9, "potassium_mg": 390, "phosphorus_mg": 125, "selenium_mcg": 5, "sodium_mg": 740, "sugar_g": 2.8, "caffeine_mg": 0, "cholesterol_mg": 15, "saturated_fat_g": 4.5, "barcode": "8901013"},
    {"name": "Peanut Butter Toast", "cuisine": "global", "food_group": "breakfast", "serving": "2 slices + 1 tbsp", "calories": 280, "protein_g": 10.5, "carbs_g": 32.0, "fat_g": 12.0, "fiber_g": 4.2, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 2.1, "vitamin_k_mcg": 0.5, "vitamin_b1_mg": 0.16, "vitamin_b2_mg": 0.12, "vitamin_b3_mg": 4.2, "vitamin_b6_mg": 0.15, "vitamin_b9_mcg": 35, "vitamin_b12_mcg": 0.0, "iron_mg": 1.8, "calcium_mg": 55, "magnesium_mg": 58, "zinc_mg": 1.2, "potassium_mg": 220, "phosphorus_mg": 130, "selenium_mcg": 12, "sodium_mg": 310, "sugar_g": 4.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 2.3, "barcode": "8901014"},
    {"name": "Sprouts & Veggie Chaat Salad", "cuisine": "indian", "food_group": "snacks", "serving": "1 bowl (180g)", "calories": 165, "protein_g": 11.0, "carbs_g": 25.0, "fat_g": 1.8, "fiber_g": 7.5, "vitamin_a_mcg": 120, "vitamin_c_mg": 42.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.4, "vitamin_k_mcg": 55.0, "vitamin_b1_mg": 0.22, "vitamin_b2_mg": 0.18, "vitamin_b3_mg": 1.5, "vitamin_b6_mg": 0.22, "vitamin_b9_mcg": 115, "vitamin_b12_mcg": 0.0, "iron_mg": 2.9, "calcium_mg": 48, "magnesium_mg": 62, "zinc_mg": 1.3, "potassium_mg": 410, "phosphorus_mg": 140, "selenium_mcg": 4, "sodium_mg": 195, "sugar_g": 4.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.3, "barcode": "8901015"},
    {"name": "Rajma Chawal Bowl", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (300g)", "calories": 395, "protein_g": 14.5, "carbs_g": 68.0, "fat_g": 6.5, "fiber_g": 9.0, "vitamin_a_mcg": 28, "vitamin_c_mg": 8.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.6, "vitamin_k_mcg": 10.0, "vitamin_b1_mg": 0.25, "vitamin_b2_mg": 0.12, "vitamin_b3_mg": 1.6, "vitamin_b6_mg": 0.26, "vitamin_b9_mcg": 130, "vitamin_b12_mcg": 0.0, "iron_mg": 3.8, "calcium_mg": 70, "magnesium_mg": 78, "zinc_mg": 1.9, "potassium_mg": 520, "phosphorus_mg": 240, "selenium_mcg": 11, "sodium_mg": 720, "sugar_g": 3.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.4, "barcode": "8901016"},
    {"name": "Avocado Egg Toast", "cuisine": "global", "food_group": "breakfast", "serving": "1 serving", "calories": 310, "protein_g": 13.0, "carbs_g": 26.0, "fat_g": 17.5, "fiber_g": 6.0, "vitamin_a_mcg": 105, "vitamin_c_mg": 8.5, "vitamin_d_mcg": 1.1, "vitamin_e_mg": 2.6, "vitamin_k_mcg": 21.0, "vitamin_b1_mg": 0.14, "vitamin_b2_mg": 0.34, "vitamin_b3_mg": 2.4, "vitamin_b6_mg": 0.29, "vitamin_b9_mcg": 88, "vitamin_b12_mcg": 0.6, "iron_mg": 2.0, "calcium_mg": 65, "magnesium_mg": 42, "zinc_mg": 1.2, "potassium_mg": 480, "phosphorus_mg": 160, "selenium_mcg": 19, "sodium_mg": 350, "sugar_g": 2.2, "caffeine_mg": 0, "cholesterol_mg": 186, "saturated_fat_g": 4.2, "barcode": "8901017"},
    {"name": "Black Coffee / Espresso", "cuisine": "global", "food_group": "beverages", "serving": "1 cup (200ml)", "calories": 5, "protein_g": 0.3, "carbs_g": 0.8, "fat_g": 0.0, "fiber_g": 0.0, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.0, "vitamin_k_mcg": 0.2, "vitamin_b1_mg": 0.01, "vitamin_b2_mg": 0.15, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.0, "vitamin_b9_mcg": 4, "vitamin_b12_mcg": 0.0, "iron_mg": 0.1, "calcium_mg": 5, "magnesium_mg": 7, "zinc_mg": 0.1, "potassium_mg": 116, "phosphorus_mg": 7, "selenium_mcg": 0.2, "sodium_mg": 5, "sugar_g": 0.0, "caffeine_mg": 145, "cholesterol_mg": 0, "saturated_fat_g": 0.0, "barcode": "8901018"},
    {"name": "Poha with Peanuts & Lemon", "cuisine": "indian", "food_group": "breakfast", "serving": "1 bowl (200g)", "calories": 270, "protein_g": 6.5, "carbs_g": 45.0, "fat_g": 7.5, "fiber_g": 3.4, "vitamin_a_mcg": 18, "vitamin_c_mg": 18.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.6, "vitamin_k_mcg": 5.0, "vitamin_b1_mg": 0.21, "vitamin_b2_mg": 0.09, "vitamin_b3_mg": 3.2, "vitamin_b6_mg": 0.16, "vitamin_b9_mcg": 34, "vitamin_b12_mcg": 0.0, "iron_mg": 3.1, "calcium_mg": 28, "magnesium_mg": 48, "zinc_mg": 1.0, "potassium_mg": 210, "phosphorus_mg": 115, "selenium_mcg": 4, "sodium_mg": 490, "sugar_g": 2.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.3, "barcode": "8901019"},
    {"name": "Grilled Salmon Fillet", "cuisine": "global", "food_group": "protein", "serving": "150g", "calories": 312, "protein_g": 34.0, "carbs_g": 0.0, "fat_g": 18.5, "fiber_g": 0.0, "vitamin_a_mcg": 88, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 14.2, "vitamin_e_mg": 2.8, "vitamin_k_mcg": 0.5, "vitamin_b1_mg": 0.34, "vitamin_b2_mg": 0.24, "vitamin_b3_mg": 12.1, "vitamin_b6_mg": 0.94, "vitamin_b9_mcg": 38, "vitamin_b12_mcg": 4.8, "iron_mg": 0.8, "calcium_mg": 20, "magnesium_mg": 44, "zinc_mg": 0.8, "potassium_mg": 620, "phosphorus_mg": 380, "selenium_mcg": 54, "sodium_mg": 280, "sugar_g": 0.0, "caffeine_mg": 0, "cholesterol_mg": 95, "saturated_fat_g": 3.9, "barcode": "8901020"},
    {"name": "Fresh Orange & Guava Bowl", "cuisine": "indian", "food_group": "fruits", "serving": "1 bowl (200g)", "calories": 112, "protein_g": 2.8, "carbs_g": 26.0, "fat_g": 0.8, "fiber_g": 6.2, "vitamin_a_mcg": 62, "vitamin_c_mg": 195.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.9, "vitamin_k_mcg": 2.6, "vitamin_b1_mg": 0.14, "vitamin_b2_mg": 0.08, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.16, "vitamin_b9_mcg": 72, "vitamin_b12_mcg": 0.0, "iron_mg": 0.5, "calcium_mg": 58, "magnesium_mg": 31, "zinc_mg": 0.3, "potassium_mg": 490, "phosphorus_mg": 45, "selenium_mcg": 1, "sodium_mg": 3, "sugar_g": 17.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.2, "barcode": "8901021"},
    {"name": "Cold Brew / Pre-Workout Coffee", "cuisine": "global", "food_group": "beverages", "serving": "1 tall glass (350ml)", "calories": 15, "protein_g": 0.4, "carbs_g": 2.0, "fat_g": 0.0, "fiber_g": 0.0, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.0, "vitamin_k_mcg": 0.2, "vitamin_b1_mg": 0.01, "vitamin_b2_mg": 0.18, "vitamin_b3_mg": 12.0, "vitamin_b6_mg": 1.4, "vitamin_b9_mcg": 4, "vitamin_b12_mcg": 2.5, "iron_mg": 0.1, "calcium_mg": 10, "magnesium_mg": 12, "zinc_mg": 0.1, "potassium_mg": 180, "phosphorus_mg": 10, "selenium_mcg": 0.2, "sodium_mg": 15, "sugar_g": 1.0, "caffeine_mg": 260, "cholesterol_mg": 0, "saturated_fat_g": 0.0, "barcode": "8901022"},
    {"name": "Energy Drink (250ml Can)", "cuisine": "global", "food_group": "beverages", "serving": "1 can (250ml)", "calories": 115, "protein_g": 0.0, "carbs_g": 28.0, "fat_g": 0.0, "fiber_g": 0.0, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.0, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.0, "vitamin_b2_mg": 1.5, "vitamin_b3_mg": 20.0, "vitamin_b6_mg": 5.0, "vitamin_b9_mcg": 0, "vitamin_b12_mcg": 5.0, "iron_mg": 0.0, "calcium_mg": 8, "magnesium_mg": 5, "zinc_mg": 0.0, "potassium_mg": 12, "phosphorus_mg": 0, "selenium_mcg": 0.0, "sodium_mg": 190, "sugar_g": 27.0, "caffeine_mg": 80, "cholesterol_mg": 0, "saturated_fat_g": 0.0, "barcode": "8901023"},
    {"name": "Masala Chai (Sweetened)", "cuisine": "indian", "food_group": "beverages", "serving": "1 cup (180ml)", "calories": 110, "protein_g": 3.0, "carbs_g": 15.0, "fat_g": 4.0, "fiber_g": 0.0, "vitamin_a_mcg": 42, "vitamin_c_mg": 0.5, "vitamin_d_mcg": 0.6, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.4, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.18, "vitamin_b3_mg": 0.2, "vitamin_b6_mg": 0.04, "vitamin_b9_mcg": 5, "vitamin_b12_mcg": 0.4, "iron_mg": 0.2, "calcium_mg": 110, "magnesium_mg": 14, "zinc_mg": 0.4, "potassium_mg": 150, "phosphorus_mg": 85, "selenium_mcg": 2.5, "sodium_mg": 45, "sugar_g": 12.0, "caffeine_mg": 45, "cholesterol_mg": 10, "saturated_fat_g": 2.4, "barcode": "8901024"},
    {"name": "Spinach Palak Paneer", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (220g)", "calories": 290, "protein_g": 16.0, "carbs_g": 10.0, "fat_g": 21.0, "fiber_g": 4.5, "vitamin_a_mcg": 490, "vitamin_c_mg": 28.0, "vitamin_d_mcg": 0.3, "vitamin_e_mg": 2.8, "vitamin_k_mcg": 440.0, "vitamin_b1_mg": 0.12, "vitamin_b2_mg": 0.35, "vitamin_b3_mg": 1.1, "vitamin_b6_mg": 0.24, "vitamin_b9_mcg": 165, "vitamin_b12_mcg": 0.6, "iron_mg": 4.9, "calcium_mg": 380, "magnesium_mg": 95, "zinc_mg": 2.1, "potassium_mg": 540, "phosphorus_mg": 265, "selenium_mcg": 9, "sodium_mg": 610, "sugar_g": 2.4, "caffeine_mg": 0, "cholesterol_mg": 42, "saturated_fat_g": 10.2, "barcode": "8901025"},
    {"name": "Moong Dal Chilla (2 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "2 chillas (160g)", "calories": 235, "protein_g": 14.5, "carbs_g": 32.0, "fat_g": 5.2, "fiber_g": 6.4, "vitamin_a_mcg": 24, "vitamin_c_mg": 11.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.9, "vitamin_k_mcg": 8.0, "vitamin_b1_mg": 0.32, "vitamin_b2_mg": 0.16, "vitamin_b3_mg": 1.9, "vitamin_b6_mg": 0.25, "vitamin_b9_mcg": 135, "vitamin_b12_mcg": 0.0, "iron_mg": 3.2, "calcium_mg": 48, "magnesium_mg": 72, "zinc_mg": 1.6, "potassium_mg": 430, "phosphorus_mg": 210, "selenium_mcg": 8, "sodium_mg": 340, "sugar_g": 2.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.9, "barcode": "8901026"},
    {"name": "Besan Chilla with Veggies (2 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "2 chillas (150g)", "calories": 245, "protein_g": 12.8, "carbs_g": 30.0, "fat_g": 7.5, "fiber_g": 5.8, "vitamin_a_mcg": 32, "vitamin_c_mg": 14.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.0, "vitamin_k_mcg": 7.0, "vitamin_b1_mg": 0.24, "vitamin_b2_mg": 0.14, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.28, "vitamin_b9_mcg": 148, "vitamin_b12_mcg": 0.0, "iron_mg": 3.1, "calcium_mg": 44, "magnesium_mg": 82, "zinc_mg": 1.7, "potassium_mg": 440, "phosphorus_mg": 195, "selenium_mcg": 7, "sodium_mg": 360, "sugar_g": 2.8, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.1, "barcode": "8901027"},
    {"name": "Rava Upma with Veggies", "cuisine": "indian", "food_group": "breakfast", "serving": "1 bowl (200g)", "calories": 250, "protein_g": 6.2, "carbs_g": 41.0, "fat_g": 6.8, "fiber_g": 3.2, "vitamin_a_mcg": 48, "vitamin_c_mg": 12.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.7, "vitamin_k_mcg": 6.0, "vitamin_b1_mg": 0.18, "vitamin_b2_mg": 0.08, "vitamin_b3_mg": 2.1, "vitamin_b6_mg": 0.11, "vitamin_b9_mcg": 28, "vitamin_b12_mcg": 0.0, "iron_mg": 1.8, "calcium_mg": 26, "magnesium_mg": 34, "zinc_mg": 0.9, "potassium_mg": 190, "phosphorus_mg": 98, "selenium_mcg": 12, "sodium_mg": 510, "sugar_g": 2.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.2, "barcode": "8901028"},
    {"name": "Aloo Paratha with Curd (1 pc)", "cuisine": "indian", "food_group": "breakfast", "serving": "1 paratha + 80g dahi", "calories": 340, "protein_g": 8.5, "carbs_g": 48.0, "fat_g": 12.5, "fiber_g": 4.4, "vitamin_a_mcg": 45, "vitamin_c_mg": 11.0, "vitamin_d_mcg": 0.2, "vitamin_e_mg": 0.8, "vitamin_k_mcg": 4.0, "vitamin_b1_mg": 0.19, "vitamin_b2_mg": 0.18, "vitamin_b3_mg": 2.4, "vitamin_b6_mg": 0.25, "vitamin_b9_mcg": 32, "vitamin_b12_mcg": 0.3, "iron_mg": 2.1, "calcium_mg": 115, "magnesium_mg": 52, "zinc_mg": 1.2, "potassium_mg": 380, "phosphorus_mg": 170, "selenium_mcg": 12, "sodium_mg": 480, "sugar_g": 3.2, "caffeine_mg": 0, "cholesterol_mg": 18, "saturated_fat_g": 5.4, "barcode": "8901029"},
    {"name": "Paneer Paratha (Light Ghee, 1 pc)", "cuisine": "indian", "food_group": "breakfast", "serving": "1 stuffed paratha (140g)", "calories": 370, "protein_g": 14.5, "carbs_g": 42.0, "fat_g": 16.0, "fiber_g": 4.0, "vitamin_a_mcg": 95, "vitamin_c_mg": 3.0, "vitamin_d_mcg": 0.3, "vitamin_e_mg": 0.7, "vitamin_k_mcg": 2.5, "vitamin_b1_mg": 0.18, "vitamin_b2_mg": 0.24, "vitamin_b3_mg": 2.1, "vitamin_b6_mg": 0.15, "vitamin_b9_mcg": 28, "vitamin_b12_mcg": 0.5, "iron_mg": 1.9, "calcium_mg": 235, "magnesium_mg": 48, "zinc_mg": 1.8, "potassium_mg": 210, "phosphorus_mg": 240, "selenium_mcg": 15, "sodium_mg": 430, "sugar_g": 2.1, "caffeine_mg": 0, "cholesterol_mg": 32, "saturated_fat_g": 7.8, "barcode": "8901030"},
    {"name": "Soya Chunks Masala Curry", "cuisine": "indian", "food_group": "protein", "serving": "1 bowl (200g)", "calories": 255, "protein_g": 28.0, "carbs_g": 20.0, "fat_g": 6.5, "fiber_g": 7.2, "vitamin_a_mcg": 28, "vitamin_c_mg": 12.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.8, "vitamin_k_mcg": 14.0, "vitamin_b1_mg": 0.32, "vitamin_b2_mg": 0.21, "vitamin_b3_mg": 1.8, "vitamin_b6_mg": 0.31, "vitamin_b9_mcg": 160, "vitamin_b12_mcg": 0.0, "iron_mg": 5.8, "calcium_mg": 185, "magnesium_mg": 135, "zinc_mg": 2.6, "potassium_mg": 780, "phosphorus_mg": 320, "selenium_mcg": 10, "sodium_mg": 560, "sugar_g": 3.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.1, "barcode": "8901031"},
    {"name": "Paneer Tikka (Grilled, 6 pcs)", "cuisine": "indian", "food_group": "protein", "serving": "180g", "calories": 320, "protein_g": 22.0, "carbs_g": 7.5, "fat_g": 22.5, "fiber_g": 1.5, "vitamin_a_mcg": 165, "vitamin_c_mg": 22.0, "vitamin_d_mcg": 0.4, "vitamin_e_mg": 1.1, "vitamin_k_mcg": 7.0, "vitamin_b1_mg": 0.07, "vitamin_b2_mg": 0.34, "vitamin_b3_mg": 0.8, "vitamin_b6_mg": 0.16, "vitamin_b9_mcg": 25, "vitamin_b12_mcg": 0.8, "iron_mg": 1.0, "calcium_mg": 440, "magnesium_mg": 30, "zinc_mg": 2.4, "potassium_mg": 280, "phosphorus_mg": 330, "selenium_mcg": 12, "sodium_mg": 520, "sugar_g": 3.0, "caffeine_mg": 0, "cholesterol_mg": 55, "saturated_fat_g": 12.2, "barcode": "8901032"},
    {"name": "Tandoori Chicken (2 Leg/Thigh)", "cuisine": "indian", "food_group": "protein", "serving": "200g", "calories": 310, "protein_g": 38.0, "carbs_g": 4.0, "fat_g": 15.0, "fiber_g": 0.5, "vitamin_a_mcg": 42, "vitamin_c_mg": 6.0, "vitamin_d_mcg": 0.3, "vitamin_e_mg": 0.6, "vitamin_k_mcg": 2.0, "vitamin_b1_mg": 0.14, "vitamin_b2_mg": 0.28, "vitamin_b3_mg": 12.4, "vitamin_b6_mg": 0.68, "vitamin_b9_mcg": 12, "vitamin_b12_mcg": 0.9, "iron_mg": 2.1, "calcium_mg": 48, "magnesium_mg": 42, "zinc_mg": 3.2, "potassium_mg": 460, "phosphorus_mg": 310, "selenium_mcg": 34, "sodium_mg": 640, "sugar_g": 1.5, "caffeine_mg": 0, "cholesterol_mg": 148, "saturated_fat_g": 4.3, "barcode": "8901033"},
    {"name": "Chicken Tikka (Boneless Grilled)", "cuisine": "indian", "food_group": "protein", "serving": "160g", "calories": 265, "protein_g": 41.0, "carbs_g": 3.5, "fat_g": 9.2, "fiber_g": 0.4, "vitamin_a_mcg": 30, "vitamin_c_mg": 5.0, "vitamin_d_mcg": 0.2, "vitamin_e_mg": 0.5, "vitamin_k_mcg": 1.5, "vitamin_b1_mg": 0.12, "vitamin_b2_mg": 0.22, "vitamin_b3_mg": 14.8, "vitamin_b6_mg": 0.82, "vitamin_b9_mcg": 10, "vitamin_b12_mcg": 0.7, "iron_mg": 1.7, "calcium_mg": 42, "magnesium_mg": 44, "zinc_mg": 1.8, "potassium_mg": 470, "phosphorus_mg": 325, "selenium_mcg": 35, "sodium_mg": 580, "sugar_g": 1.2, "caffeine_mg": 0, "cholesterol_mg": 124, "saturated_fat_g": 2.8, "barcode": "8901034"},
    {"name": "Chole (Chickpea Masala)", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (220g)", "calories": 280, "protein_g": 12.2, "carbs_g": 42.0, "fat_g": 7.4, "fiber_g": 9.2, "vitamin_a_mcg": 34, "vitamin_c_mg": 14.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.9, "vitamin_k_mcg": 8.0, "vitamin_b1_mg": 0.19, "vitamin_b2_mg": 0.11, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.28, "vitamin_b9_mcg": 175, "vitamin_b12_mcg": 0.0, "iron_mg": 3.6, "calcium_mg": 68, "magnesium_mg": 74, "zinc_mg": 2.1, "potassium_mg": 450, "phosphorus_mg": 210, "selenium_mcg": 7, "sodium_mg": 690, "sugar_g": 5.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.1, "barcode": "8901035"},
    {"name": "Kala Chana Masala", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (200g)", "calories": 240, "protein_g": 13.0, "carbs_g": 36.0, "fat_g": 5.2, "fiber_g": 9.8, "vitamin_a_mcg": 26, "vitamin_c_mg": 10.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.7, "vitamin_k_mcg": 6.0, "vitamin_b1_mg": 0.22, "vitamin_b2_mg": 0.12, "vitamin_b3_mg": 1.5, "vitamin_b6_mg": 0.26, "vitamin_b9_mcg": 158, "vitamin_b12_mcg": 0.0, "iron_mg": 4.2, "calcium_mg": 76, "magnesium_mg": 84, "zinc_mg": 2.0, "potassium_mg": 470, "phosphorus_mg": 205, "selenium_mcg": 6, "sodium_mg": 520, "sugar_g": 3.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.8, "barcode": "8901036"},
    {"name": "Moong Dal Khichdi", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (260g)", "calories": 285, "protein_g": 10.2, "carbs_g": 48.0, "fat_g": 5.5, "fiber_g": 4.8, "vitamin_a_mcg": 22, "vitamin_c_mg": 4.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.4, "vitamin_k_mcg": 3.0, "vitamin_b1_mg": 0.21, "vitamin_b2_mg": 0.11, "vitamin_b3_mg": 1.5, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 92, "vitamin_b12_mcg": 0.0, "iron_mg": 2.3, "calcium_mg": 38, "magnesium_mg": 54, "zinc_mg": 1.3, "potassium_mg": 320, "phosphorus_mg": 155, "selenium_mcg": 9, "sodium_mg": 480, "sugar_g": 1.4, "caffeine_mg": 0, "cholesterol_mg": 8, "saturated_fat_g": 2.4, "barcode": "8901037"},
    {"name": "Egg Bhurji (2 Eggs Indian Style)", "cuisine": "indian", "food_group": "protein", "serving": "1 plate (150g)", "calories": 215, "protein_g": 13.8, "carbs_g": 5.5, "fat_g": 15.2, "fiber_g": 1.4, "vitamin_a_mcg": 162, "vitamin_c_mg": 16.0, "vitamin_d_mcg": 2.2, "vitamin_e_mg": 1.3, "vitamin_k_mcg": 5.0, "vitamin_b1_mg": 0.09, "vitamin_b2_mg": 0.52, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 48, "vitamin_b12_mcg": 1.1, "iron_mg": 1.6, "calcium_mg": 62, "magnesium_mg": 18, "zinc_mg": 1.2, "potassium_mg": 210, "phosphorus_mg": 185, "selenium_mcg": 31, "sodium_mg": 380, "sugar_g": 2.8, "caffeine_mg": 0, "cholesterol_mg": 372, "saturated_fat_g": 4.2, "barcode": "8901038"},
    {"name": "Bhindi Masala (Okra Stir-Fry)", "cuisine": "indian", "food_group": "mains", "serving": "1 bowl (160g)", "calories": 145, "protein_g": 3.4, "carbs_g": 14.0, "fat_g": 8.4, "fiber_g": 4.8, "vitamin_a_mcg": 45, "vitamin_c_mg": 28.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.1, "vitamin_k_mcg": 48.0, "vitamin_b1_mg": 0.18, "vitamin_b2_mg": 0.09, "vitamin_b3_mg": 1.2, "vitamin_b6_mg": 0.28, "vitamin_b9_mcg": 72, "vitamin_b12_mcg": 0.0, "iron_mg": 1.3, "calcium_mg": 115, "magnesium_mg": 68, "zinc_mg": 0.8, "potassium_mg": 380, "phosphorus_mg": 78, "selenium_mcg": 1.5, "sodium_mg": 390, "sugar_g": 3.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.2, "barcode": "8901039"},
    {"name": "Sattu Protein Drink (Salted/Lemon)", "cuisine": "indian", "food_group": "protein", "serving": "1 tall glass (300ml)", "calories": 170, "protein_g": 11.5, "carbs_g": 25.0, "fat_g": 2.4, "fiber_g": 6.2, "vitamin_a_mcg": 2, "vitamin_c_mg": 12.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.4, "vitamin_k_mcg": 1.5, "vitamin_b1_mg": 0.19, "vitamin_b2_mg": 0.09, "vitamin_b3_mg": 1.2, "vitamin_b6_mg": 0.21, "vitamin_b9_mcg": 110, "vitamin_b12_mcg": 0.0, "iron_mg": 3.6, "calcium_mg": 42, "magnesium_mg": 68, "zinc_mg": 1.5, "potassium_mg": 340, "phosphorus_mg": 145, "selenium_mcg": 4, "sodium_mg": 260, "sugar_g": 1.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.3, "barcode": "8901040"},
    {"name": "Roasted Makhana (Fox Nuts)", "cuisine": "indian", "food_group": "snacks", "serving": "1 bowl (30g)", "calories": 108, "protein_g": 3.1, "carbs_g": 22.0, "fat_g": 0.5, "fiber_g": 2.2, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.2, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.06, "vitamin_b2_mg": 0.04, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.05, "vitamin_b9_mcg": 8, "vitamin_b12_mcg": 0.0, "iron_mg": 0.9, "calcium_mg": 35, "magnesium_mg": 42, "zinc_mg": 0.5, "potassium_mg": 165, "phosphorus_mg": 78, "selenium_mcg": 1, "sodium_mg": 145, "sugar_g": 0.4, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.2, "barcode": "8901041"},
    {"name": "Roasted Chana (Bhuna Chana)", "cuisine": "indian", "food_group": "snacks", "serving": "40g", "calories": 148, "protein_g": 8.6, "carbs_g": 23.0, "fat_g": 2.2, "fiber_g": 6.4, "vitamin_a_mcg": 4, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.3, "vitamin_k_mcg": 1.0, "vitamin_b1_mg": 0.14, "vitamin_b2_mg": 0.08, "vitamin_b3_mg": 0.9, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 88, "vitamin_b12_mcg": 0.0, "iron_mg": 2.5, "calcium_mg": 38, "magnesium_mg": 54, "zinc_mg": 1.3, "potassium_mg": 310, "phosphorus_mg": 132, "selenium_mcg": 3, "sodium_mg": 95, "sugar_g": 1.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.3, "barcode": "8901042"},
    {"name": "Khaman Dhokla (3 pcs)", "cuisine": "indian", "food_group": "snacks", "serving": "150g", "calories": 225, "protein_g": 8.4, "carbs_g": 34.0, "fat_g": 5.8, "fiber_g": 3.5, "vitamin_a_mcg": 10, "vitamin_c_mg": 5.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.6, "vitamin_k_mcg": 4.0, "vitamin_b1_mg": 0.16, "vitamin_b2_mg": 0.12, "vitamin_b3_mg": 1.0, "vitamin_b6_mg": 0.14, "vitamin_b9_mcg": 85, "vitamin_b12_mcg": 0.0, "iron_mg": 2.0, "calcium_mg": 36, "magnesium_mg": 44, "zinc_mg": 0.9, "potassium_mg": 250, "phosphorus_mg": 120, "selenium_mcg": 4, "sodium_mg": 590, "sugar_g": 6.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.8, "barcode": "8901043"},
    {"name": "Methi Thepla (2 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "2 theplas (90g)", "calories": 245, "protein_g": 6.8, "carbs_g": 36.0, "fat_g": 8.2, "fiber_g": 4.8, "vitamin_a_mcg": 95, "vitamin_c_mg": 6.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.8, "vitamin_k_mcg": 34.0, "vitamin_b1_mg": 0.19, "vitamin_b2_mg": 0.11, "vitamin_b3_mg": 2.2, "vitamin_b6_mg": 0.16, "vitamin_b9_mcg": 34, "vitamin_b12_mcg": 0.0, "iron_mg": 3.1, "calcium_mg": 58, "magnesium_mg": 54, "zinc_mg": 1.2, "potassium_mg": 230, "phosphorus_mg": 135, "selenium_mcg": 14, "sodium_mg": 360, "sugar_g": 1.6, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.2, "barcode": "8901044"},
    {"name": "South Indian Filter Coffee", "cuisine": "indian", "food_group": "beverages", "serving": "1 cup (150ml)", "calories": 92, "protein_g": 3.2, "carbs_g": 11.0, "fat_g": 3.8, "fiber_g": 0.0, "vitamin_a_mcg": 44, "vitamin_c_mg": 0.2, "vitamin_d_mcg": 0.7, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.3, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.22, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.04, "vitamin_b9_mcg": 6, "vitamin_b12_mcg": 0.5, "iron_mg": 0.1, "calcium_mg": 125, "magnesium_mg": 18, "zinc_mg": 0.4, "potassium_mg": 220, "phosphorus_mg": 98, "selenium_mcg": 2.8, "sodium_mg": 48, "sugar_g": 9.5, "caffeine_mg": 115, "cholesterol_mg": 12, "saturated_fat_g": 2.3, "barcode": "8901045"},
    {"name": "Buttermilk / Chaas (Spiced)", "cuisine": "indian", "food_group": "beverages", "serving": "1 glass (250ml)", "calories": 48, "protein_g": 2.8, "carbs_g": 4.8, "fat_g": 1.8, "fiber_g": 0.2, "vitamin_a_mcg": 22, "vitamin_c_mg": 2.0, "vitamin_d_mcg": 0.1, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 1.0, "vitamin_b1_mg": 0.03, "vitamin_b2_mg": 0.16, "vitamin_b3_mg": 0.1, "vitamin_b6_mg": 0.03, "vitamin_b9_mcg": 8, "vitamin_b12_mcg": 0.4, "iron_mg": 0.2, "calcium_mg": 118, "magnesium_mg": 14, "zinc_mg": 0.4, "potassium_mg": 165, "phosphorus_mg": 92, "selenium_mcg": 3, "sodium_mg": 290, "sugar_g": 4.5, "caffeine_mg": 0, "cholesterol_mg": 6, "saturated_fat_g": 1.1, "barcode": "8901046"},
    {"name": "Amla (Indian Gooseberry, 2 pcs)", "cuisine": "indian", "food_group": "fruits", "serving": "2 fresh amla (70g)", "calories": 31, "protein_g": 0.6, "carbs_g": 7.2, "fat_g": 0.1, "fiber_g": 3.0, "vitamin_a_mcg": 14, "vitamin_c_mg": 420.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.2, "vitamin_k_mcg": 3.0, "vitamin_b1_mg": 0.03, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.2, "vitamin_b6_mg": 0.06, "vitamin_b9_mcg": 4, "vitamin_b12_mcg": 0.0, "iron_mg": 0.9, "calcium_mg": 35, "magnesium_mg": 12, "zinc_mg": 0.1, "potassium_mg": 138, "phosphorus_mg": 14, "selenium_mcg": 0.5, "sodium_mg": 2, "sugar_g": 3.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.0, "barcode": "8901047"},
    {"name": "Pomegranate (Anar Bowl)", "cuisine": "indian", "food_group": "fruits", "serving": "1 cup (150g)", "calories": 125, "protein_g": 2.5, "carbs_g": 28.0, "fat_g": 1.8, "fiber_g": 6.0, "vitamin_a_mcg": 0, "vitamin_c_mg": 15.3, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.9, "vitamin_k_mcg": 24.6, "vitamin_b1_mg": 0.1, "vitamin_b2_mg": 0.08, "vitamin_b3_mg": 0.4, "vitamin_b6_mg": 0.11, "vitamin_b9_mcg": 57, "vitamin_b12_mcg": 0.0, "iron_mg": 0.5, "calcium_mg": 15, "magnesium_mg": 18, "zinc_mg": 0.5, "potassium_mg": 354, "phosphorus_mg": 54, "selenium_mcg": 0.8, "sodium_mg": 5, "sugar_g": 20.5, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.2, "barcode": "8901048"},
    {"name": "Medu Vada with Chutney (2 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "2 vadas (110g)", "calories": 295, "protein_g": 7.6, "carbs_g": 31.0, "fat_g": 15.5, "fiber_g": 3.8, "vitamin_a_mcg": 12, "vitamin_c_mg": 3.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.5, "vitamin_k_mcg": 5.0, "vitamin_b1_mg": 0.16, "vitamin_b2_mg": 0.09, "vitamin_b3_mg": 1.1, "vitamin_b6_mg": 0.14, "vitamin_b9_mcg": 68, "vitamin_b12_mcg": 0.0, "iron_mg": 2.1, "calcium_mg": 38, "magnesium_mg": 52, "zinc_mg": 1.1, "potassium_mg": 290, "phosphorus_mg": 140, "selenium_mcg": 4, "sodium_mg": 490, "sugar_g": 1.8, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 3.2, "barcode": "8901049"},
    {"name": "Vegetable Uttapam (2 pcs)", "cuisine": "indian", "food_group": "breakfast", "serving": "2 uttapams (200g)", "calories": 310, "protein_g": 8.4, "carbs_g": 54.0, "fat_g": 6.2, "fiber_g": 4.2, "vitamin_a_mcg": 44, "vitamin_c_mg": 18.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.8, "vitamin_k_mcg": 7.0, "vitamin_b1_mg": 0.16, "vitamin_b2_mg": 0.1, "vitamin_b3_mg": 1.5, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 46, "vitamin_b12_mcg": 0.0, "iron_mg": 1.9, "calcium_mg": 42, "magnesium_mg": 44, "zinc_mg": 0.9, "potassium_mg": 280, "phosphorus_mg": 120, "selenium_mcg": 5, "sodium_mg": 540, "sugar_g": 4.1, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.2, "barcode": "8901050"},
    {"name": "Samosa (1 medium piece)", "cuisine": "indian", "food_group": "snacks", "serving": "1 piece (100g)", "calories": 262, "protein_g": 4.5, "carbs_g": 28.0, "fat_g": 14.5, "fiber_g": 2.6, "vitamin_a_mcg": 18, "vitamin_c_mg": 9.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 1.4, "vitamin_k_mcg": 4.0, "vitamin_b1_mg": 0.11, "vitamin_b2_mg": 0.06, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.18, "vitamin_b9_mcg": 24, "vitamin_b12_mcg": 0.0, "iron_mg": 1.5, "calcium_mg": 22, "magnesium_mg": 28, "zinc_mg": 0.6, "potassium_mg": 240, "phosphorus_mg": 72, "selenium_mcg": 5, "sodium_mg": 510, "sugar_g": 2.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 5.8, "barcode": "8901051"},
    {"name": "Sweet Lassi (1 glass)", "cuisine": "indian", "food_group": "beverages", "serving": "1 glass (250ml)", "calories": 210, "protein_g": 6.8, "carbs_g": 31.0, "fat_g": 6.5, "fiber_g": 0.0, "vitamin_a_mcg": 72, "vitamin_c_mg": 1.0, "vitamin_d_mcg": 0.3, "vitamin_e_mg": 0.2, "vitamin_k_mcg": 0.4, "vitamin_b1_mg": 0.06, "vitamin_b2_mg": 0.32, "vitamin_b3_mg": 0.2, "vitamin_b6_mg": 0.08, "vitamin_b9_mcg": 18, "vitamin_b12_mcg": 0.9, "iron_mg": 0.2, "calcium_mg": 225, "magnesium_mg": 22, "zinc_mg": 0.9, "potassium_mg": 290, "phosphorus_mg": 185, "selenium_mcg": 6, "sodium_mg": 95, "sugar_g": 26.0, "caffeine_mg": 0, "cholesterol_mg": 22, "saturated_fat_g": 4.1, "barcode": "8901052"},
    # Seeds, Nuts & Superfoods (Great for Recipe Builder)
    {"name": "Chia Seeds (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 73, "protein_g": 2.5, "carbs_g": 6.3, "fat_g": 4.6, "fiber_g": 5.2, "vitamin_a_mcg": 2, "vitamin_c_mg": 0.2, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.09, "vitamin_b2_mg": 0.03, "vitamin_b3_mg": 1.3, "vitamin_b6_mg": 0.02, "vitamin_b9_mcg": 7, "vitamin_b12_mcg": 0.0, "iron_mg": 1.2, "calcium_mg": 95, "magnesium_mg": 50, "zinc_mg": 0.7, "potassium_mg": 61, "phosphorus_mg": 129, "selenium_mcg": 8.3, "sodium_mg": 2, "sugar_g": 0.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.5, "barcode": "8901053"},
    {"name": "Pumpkin Seeds / Kaddu Beej (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 84, "protein_g": 4.5, "carbs_g": 1.6, "fat_g": 7.4, "fiber_g": 0.9, "vitamin_a_mcg": 1, "vitamin_c_mg": 0.3, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.3, "vitamin_k_mcg": 1.1, "vitamin_b1_mg": 0.04, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.7, "vitamin_b6_mg": 0.02, "vitamin_b9_mcg": 9, "vitamin_b12_mcg": 0.0, "iron_mg": 1.3, "calcium_mg": 7, "magnesium_mg": 89, "zinc_mg": 1.2, "potassium_mg": 121, "phosphorus_mg": 185, "selenium_mcg": 1.4, "sodium_mg": 1, "sugar_g": 0.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.3, "barcode": "8901054"},
    {"name": "Flax Seeds / Alsi (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 80, "protein_g": 2.7, "carbs_g": 4.3, "fat_g": 6.3, "fiber_g": 4.1, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.1, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.6, "vitamin_b1_mg": 0.25, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.07, "vitamin_b9_mcg": 13, "vitamin_b12_mcg": 0.0, "iron_mg": 0.9, "calcium_mg": 38, "magnesium_mg": 59, "zinc_mg": 0.7, "potassium_mg": 122, "phosphorus_mg": 96, "selenium_mcg": 3.8, "sodium_mg": 4, "sugar_g": 0.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.6, "barcode": "8901055"},
    {"name": "Sunflower Seeds (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 88, "protein_g": 3.1, "carbs_g": 3.0, "fat_g": 7.7, "fiber_g": 1.3, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.2, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 5.3, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.22, "vitamin_b2_mg": 0.05, "vitamin_b3_mg": 1.3, "vitamin_b6_mg": 0.2, "vitamin_b9_mcg": 34, "vitamin_b12_mcg": 0.0, "iron_mg": 0.8, "calcium_mg": 12, "magnesium_mg": 49, "zinc_mg": 0.8, "potassium_mg": 97, "phosphorus_mg": 99, "selenium_mcg": 8.0, "sodium_mg": 1, "sugar_g": 0.4, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.7, "barcode": "8901056"},
    {"name": "Sesame Seeds / Til (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 86, "protein_g": 2.7, "carbs_g": 3.5, "fat_g": 7.5, "fiber_g": 1.8, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.12, "vitamin_b2_mg": 0.04, "vitamin_b3_mg": 0.7, "vitamin_b6_mg": 0.12, "vitamin_b9_mcg": 15, "vitamin_b12_mcg": 0.0, "iron_mg": 2.2, "calcium_mg": 146, "magnesium_mg": 53, "zinc_mg": 1.2, "potassium_mg": 70, "phosphorus_mg": 94, "selenium_mcg": 5.2, "sodium_mg": 2, "sugar_g": 0.1, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.0, "barcode": "8901057"},
    {"name": "Watermelon Seeds / Magaj (1 tbsp / 15g)", "cuisine": "indian", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 84, "protein_g": 4.2, "carbs_g": 2.3, "fat_g": 7.1, "fiber_g": 0.5, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.0, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.03, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.5, "vitamin_b6_mg": 0.01, "vitamin_b9_mcg": 9, "vitamin_b12_mcg": 0.0, "iron_mg": 1.1, "calcium_mg": 8, "magnesium_mg": 77, "zinc_mg": 1.5, "potassium_mg": 97, "phosphorus_mg": 113, "selenium_mcg": 1.0, "sodium_mg": 15, "sugar_g": 0.0, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 1.5, "barcode": "8901058"},
    {"name": "Hemp Seeds (1 tbsp / 15g)", "cuisine": "global", "food_group": "seeds", "serving": "1 tbsp (15g)", "calories": 83, "protein_g": 4.7, "carbs_g": 1.3, "fat_g": 7.3, "fiber_g": 0.6, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.1, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.0, "vitamin_b1_mg": 0.19, "vitamin_b2_mg": 0.04, "vitamin_b3_mg": 1.4, "vitamin_b6_mg": 0.09, "vitamin_b9_mcg": 17, "vitamin_b12_mcg": 0.0, "iron_mg": 1.2, "calcium_mg": 11, "magnesium_mg": 105, "zinc_mg": 1.5, "potassium_mg": 180, "phosphorus_mg": 248, "selenium_mcg": 0.4, "sodium_mg": 1, "sugar_g": 0.2, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.7, "barcode": "8901059"},
    {"name": "Walnuts / Akhrot (15g)", "cuisine": "indian", "food_group": "seeds", "serving": "4 halves (15g)", "calories": 98, "protein_g": 2.3, "carbs_g": 2.1, "fat_g": 9.8, "fiber_g": 1.0, "vitamin_a_mcg": 0, "vitamin_c_mg": 0.2, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.4, "vitamin_b1_mg": 0.05, "vitamin_b2_mg": 0.02, "vitamin_b3_mg": 0.2, "vitamin_b6_mg": 0.08, "vitamin_b9_mcg": 15, "vitamin_b12_mcg": 0.0, "iron_mg": 0.4, "calcium_mg": 15, "magnesium_mg": 24, "zinc_mg": 0.5, "potassium_mg": 66, "phosphorus_mg": 52, "selenium_mcg": 0.7, "sodium_mg": 0, "sugar_g": 0.4, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.9, "barcode": "8901060"},
    {"name": "Toned Milk (250ml)", "cuisine": "indian", "food_group": "beverages", "serving": "1 glass (250ml)", "calories": 145, "protein_g": 7.8, "carbs_g": 12.0, "fat_g": 7.5, "fiber_g": 0.0, "vitamin_a_mcg": 90, "vitamin_c_mg": 0.5, "vitamin_d_mcg": 1.2, "vitamin_e_mg": 0.1, "vitamin_k_mcg": 0.3, "vitamin_b1_mg": 0.08, "vitamin_b2_mg": 0.42, "vitamin_b3_mg": 0.2, "vitamin_b6_mg": 0.09, "vitamin_b9_mcg": 12, "vitamin_b12_mcg": 1.1, "iron_mg": 0.1, "calcium_mg": 295, "magnesium_mg": 26, "zinc_mg": 1.0, "potassium_mg": 360, "phosphorus_mg": 230, "selenium_mcg": 8.0, "sodium_mg": 105, "sugar_g": 12.0, "caffeine_mg": 0, "cholesterol_mg": 20, "saturated_fat_g": 4.6, "barcode": "8901061"},
    {"name": "Dates / Khajoor (2 pcs / 20g)", "cuisine": "indian", "food_group": "fruits", "serving": "2 dates (20g)", "calories": 56, "protein_g": 0.4, "carbs_g": 15.0, "fat_g": 0.0, "fiber_g": 1.4, "vitamin_a_mcg": 1, "vitamin_c_mg": 0.0, "vitamin_d_mcg": 0.0, "vitamin_e_mg": 0.0, "vitamin_k_mcg": 0.5, "vitamin_b1_mg": 0.01, "vitamin_b2_mg": 0.01, "vitamin_b3_mg": 0.3, "vitamin_b6_mg": 0.05, "vitamin_b9_mcg": 3, "vitamin_b12_mcg": 0.0, "iron_mg": 0.2, "calcium_mg": 13, "magnesium_mg": 11, "zinc_mg": 0.1, "potassium_mg": 139, "phosphorus_mg": 12, "selenium_mcg": 0.4, "sodium_mg": 0, "sugar_g": 13.3, "caffeine_mg": 0, "cholesterol_mg": 0, "saturated_fat_g": 0.0, "barcode": "8901062"},
]

from global_foods_data import GLOBAL_INTERNATIONAL_FOODS, extract_serving_grams
from indian_foods_data import REGIONAL_INDIAN_FOODS

CURATED_FOODS.extend(REGIONAL_INDIAN_FOODS)
_seen_food_names = {f["name"].strip().lower() for f in CURATED_FOODS}
for _gf in GLOBAL_INTERNATIONAL_FOODS:
    if _gf["name"].strip().lower() not in _seen_food_names:
        CURATED_FOODS.append(_gf)
        _seen_food_names.add(_gf["name"].strip().lower())

for _item in CURATED_FOODS:
    _item.setdefault("serving_grams", extract_serving_grams(_item.get("serving", "")))
    _item.setdefault("verified", True)
    _item.setdefault("verification", "verified_curated")
    _item.setdefault("ingredients", "")
    _item.setdefault("aliases", "")
    _item.setdefault("region", _item.get("cuisine", "global"))


def init_db() -> None:
    """Create tables if needed and seed the demo account on first run."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                role TEXT NOT NULL DEFAULT 'user',
                is_guest INTEGER NOT NULL DEFAULT 0,
                account_status TEXT NOT NULL DEFAULT 'active',
                email_verified INTEGER NOT NULL DEFAULT 0,
                mfa_secret TEXT NOT NULL DEFAULT '',
                mfa_enabled INTEGER NOT NULL DEFAULT 0,
                failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT NOT NULL DEFAULT '',
                last_login_at TEXT NOT NULL DEFAULT '',
                last_active_at TEXT NOT NULL DEFAULT '',
                suspended_reason TEXT NOT NULL DEFAULT '',
                suspended_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                device_name TEXT NOT NULL,
                platform TEXT NOT NULL,
                mfa_verified INTEGER NOT NULL DEFAULT 1,
                last_seen TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                age INTEGER NOT NULL DEFAULT 21,
                gender TEXT NOT NULL DEFAULT 'male',
                height_cm REAL NOT NULL DEFAULT 174,
                weight_kg REAL NOT NULL DEFAULT 72.0,
                target_weight_kg REAL NOT NULL DEFAULT 68.0,
                activity_level TEXT NOT NULL DEFAULT 'moderate',
                goal TEXT NOT NULL DEFAULT 'lean_lose',
                daily_calories INTEGER NOT NULL DEFAULT 2250,
                protein_g INTEGER NOT NULL DEFAULT 140,
                carbs_g INTEGER NOT NULL DEFAULT 250,
                fat_g INTEGER NOT NULL DEFAULT 68,
                water_ml_target INTEGER NOT NULL DEFAULT 2500,
                steps_target INTEGER NOT NULL DEFAULT 9000,
                fasting_start_iso TEXT NOT NULL DEFAULT '',
                fasting_goal_hours INTEGER NOT NULL DEFAULT 16,
                onboarding_completed INTEGER NOT NULL DEFAULT 0,
                preferences_json TEXT NOT NULL DEFAULT '{}',
                avatar_data TEXT NOT NULL DEFAULT '',
                dietary_preference TEXT NOT NULL DEFAULT 'omnivore',
                allergies TEXT NOT NULL DEFAULT '',
                consent_analytics INTEGER NOT NULL DEFAULT 1,
                consent_notifications INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS food_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                log_date TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                food_name TEXT NOT NULL,
                serving TEXT NOT NULL DEFAULT '1 serving',
                calories INTEGER NOT NULL,
                protein_g REAL NOT NULL DEFAULT 0,
                carbs_g REAL NOT NULL DEFAULT 0,
                fat_g REAL NOT NULL DEFAULT 0,
                fiber_g REAL NOT NULL DEFAULT 0,
                vitamin_c_mg REAL NOT NULL DEFAULT 0,
                vitamin_d_mcg REAL NOT NULL DEFAULT 0,
                vitamin_b12_mcg REAL NOT NULL DEFAULT 0,
                iron_mg REAL NOT NULL DEFAULT 0,
                calcium_mg REAL NOT NULL DEFAULT 0,
                potassium_mg REAL NOT NULL DEFAULT 0,
                sodium_mg REAL NOT NULL DEFAULT 0,
                sugar_g REAL NOT NULL DEFAULT 0,
                caffeine_mg REAL NOT NULL DEFAULT 0,
                cholesterol_mg REAL NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'manual',
                is_favorite INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_food_user_date
                ON food_logs(user_id, log_date);

            CREATE TABLE IF NOT EXISTS wearable_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                log_date TEXT NOT NULL,
                steps INTEGER NOT NULL DEFAULT 0,
                active_calories INTEGER NOT NULL DEFAULT 0,
                avg_hr INTEGER NOT NULL DEFAULT 72,
                resting_hr INTEGER NOT NULL DEFAULT 58,
                sleep_hours REAL NOT NULL DEFAULT 7.2,
                workout_minutes INTEGER NOT NULL DEFAULT 0,
                workout_type TEXT NOT NULL DEFAULT 'Walking',
                device_name TEXT NOT NULL DEFAULT 'AuraWatch',
                synced_at TEXT NOT NULL,
                UNIQUE(user_id, log_date)
            );

            CREATE TABLE IF NOT EXISTS daily_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                log_date TEXT NOT NULL,
                water_ml INTEGER NOT NULL DEFAULT 0,
                weight_kg REAL,
                mood TEXT NOT NULL DEFAULT 'energized',
                notes TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, log_date)
            );

            CREATE TABLE IF NOT EXISTS ai_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                period_days INTEGER NOT NULL DEFAULT 7,
                model_used TEXT NOT NULL,
                report_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS workout_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                log_date TEXT NOT NULL,
                exercise_name TEXT NOT NULL,
                muscle_group TEXT NOT NULL DEFAULT 'Full Body',
                sets INTEGER NOT NULL DEFAULT 3,
                reps INTEGER NOT NULL DEFAULT 10,
                weight_kg REAL NOT NULL DEFAULT 0,
                rest_sec INTEGER NOT NULL DEFAULT 90,
                volume_kg REAL NOT NULL DEFAULT 0,
                est_1rm_kg REAL NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_workout_user_date
                ON workout_logs(user_id, log_date);

            CREATE TABLE IF NOT EXISTS body_measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                log_date TEXT NOT NULL,
                waist_cm REAL,
                chest_cm REAL,
                arms_cm REAL,
                hips_cm REAL,
                thighs_cm REAL,
                neck_cm REAL,
                body_fat_pct REAL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, log_date)
            );

            CREATE TABLE IF NOT EXISTS saved_recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                recipe_name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                cuisine TEXT NOT NULL DEFAULT 'indian',
                meal_type TEXT NOT NULL DEFAULT 'lunch',
                prep_minutes INTEGER NOT NULL DEFAULT 10,
                cook_minutes INTEGER NOT NULL DEFAULT 15,
                servings INTEGER NOT NULL DEFAULT 1,
                instructions TEXT NOT NULL DEFAULT '',
                image_data TEXT NOT NULL DEFAULT '',
                ingredients_json TEXT NOT NULL,
                total_nutrition_json TEXT NOT NULL DEFAULT '{}',
                per_serving_json TEXT NOT NULL,
                times_logged INTEGER NOT NULL DEFAULT 0,
                total_servings_logged REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS recent_searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                query TEXT NOT NULL,
                searched_at TEXT NOT NULL,
                UNIQUE(user_id, query)
            );

            CREATE TABLE IF NOT EXISTS challenges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                metric TEXT NOT NULL,
                target_value INTEGER NOT NULL,
                invite_code TEXT UNIQUE NOT NULL,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS challenge_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                challenge_id INTEGER NOT NULL REFERENCES challenges(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                joined_at TEXT NOT NULL,
                UNIQUE(challenge_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS login_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                email TEXT NOT NULL DEFAULT '',
                event_type TEXT NOT NULL,
                ip_address TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT '',
                platform TEXT NOT NULL DEFAULT 'web',
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_login_events_user ON login_events(user_id, created_at);

            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                email TEXT NOT NULL,
                initiated_by_admin INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT NOT NULL,
                used_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_verification_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL,
                used_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                actor_email TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                target_user_id INTEGER,
                target_label TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                ip_address TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_created ON admin_audit_logs(created_at DESC);

            CREATE TABLE IF NOT EXISTS app_releases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version_name TEXT NOT NULL,
                version_code INTEGER NOT NULL,
                platform TEXT NOT NULL DEFAULT 'android',
                channel TEXT NOT NULL DEFAULT 'direct_apk',
                release_title TEXT NOT NULL,
                release_notes TEXT NOT NULL DEFAULT '',
                min_supported_version TEXT NOT NULL DEFAULT '3.0.0',
                is_mandatory INTEGER NOT NULL DEFAULT 0,
                download_url TEXT NOT NULL DEFAULT '',
                sha256_checksum TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'published',
                published_at TEXT NOT NULL,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS update_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                release_id INTEGER REFERENCES app_releases(id) ON DELETE CASCADE,
                client_version TEXT NOT NULL DEFAULT '',
                platform TEXT NOT NULL DEFAULT 'web',
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'feature',
                target_audience TEXT NOT NULL DEFAULT 'all',
                release_id INTEGER REFERENCES app_releases(id) ON DELETE SET NULL,
                scheduled_for TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'published',
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notification_reads (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                notification_id INTEGER NOT NULL REFERENCES announcements(id) ON DELETE CASCADE,
                read_at TEXT NOT NULL,
                PRIMARY KEY (user_id, notification_id)
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                updated_at TEXT NOT NULL
            );
            """
        )

        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(food_logs)").fetchall()
        }
        for col in MICRONUTRIENT_COLUMNS:
            if col not in existing_cols:
                conn.execute(
                    f"ALTER TABLE food_logs ADD COLUMN {col} REAL NOT NULL DEFAULT 0"
                )

        user_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        user_migrations = {
            "is_admin": "INTEGER NOT NULL DEFAULT 0",
            "role": "TEXT NOT NULL DEFAULT 'user'",
            "is_guest": "INTEGER NOT NULL DEFAULT 0",
            "account_status": "TEXT NOT NULL DEFAULT 'active'",
            "email_verified": "INTEGER NOT NULL DEFAULT 0",
            "mfa_secret": "TEXT NOT NULL DEFAULT ''",
            "mfa_enabled": "INTEGER NOT NULL DEFAULT 0",
            "failed_login_attempts": "INTEGER NOT NULL DEFAULT 0",
            "locked_until": "TEXT NOT NULL DEFAULT ''",
            "last_login_at": "TEXT NOT NULL DEFAULT ''",
            "last_active_at": "TEXT NOT NULL DEFAULT ''",
            "suspended_reason": "TEXT NOT NULL DEFAULT ''",
            "suspended_at": "TEXT NOT NULL DEFAULT ''",
        }
        for col_name, col_def in user_migrations.items():
            if col_name not in user_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

        # Backfill role from legacy is_admin flag cleanly
        conn.execute("UPDATE users SET role = 'super_admin' WHERE is_admin = 1 AND (role = '' OR role = 'user')")

        sess_cols = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
        if "mfa_verified" not in sess_cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN mfa_verified INTEGER NOT NULL DEFAULT 1")

        prof_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(profiles)").fetchall()
        }
        prof_migrations = {
            "fasting_start_iso": "TEXT NOT NULL DEFAULT ''",
            "fasting_goal_hours": "INTEGER NOT NULL DEFAULT 16",
            "onboarding_completed": "INTEGER NOT NULL DEFAULT 1",
            "preferences_json": "TEXT NOT NULL DEFAULT '{}'",
            "avatar_data": "TEXT NOT NULL DEFAULT ''",
            "dietary_preference": "TEXT NOT NULL DEFAULT 'omnivore'",
            "allergies": "TEXT NOT NULL DEFAULT ''",
            "consent_analytics": "INTEGER NOT NULL DEFAULT 1",
            "consent_notifications": "INTEGER NOT NULL DEFAULT 1",
        }
        for col_name, col_def in prof_migrations.items():
            if col_name not in prof_cols:
                conn.execute(f"ALTER TABLE profiles ADD COLUMN {col_name} {col_def}")

        rec_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(saved_recipes)").fetchall()
        }
        recipe_migrations = {
            "description": "TEXT NOT NULL DEFAULT ''",
            "cuisine": "TEXT NOT NULL DEFAULT 'indian'",
            "meal_type": "TEXT NOT NULL DEFAULT 'lunch'",
            "prep_minutes": "INTEGER NOT NULL DEFAULT 10",
            "cook_minutes": "INTEGER NOT NULL DEFAULT 15",
            "instructions": "TEXT NOT NULL DEFAULT ''",
            "image_data": "TEXT NOT NULL DEFAULT ''",
            "total_nutrition_json": "TEXT NOT NULL DEFAULT '{}'",
            "times_logged": "INTEGER NOT NULL DEFAULT 0",
            "total_servings_logged": "REAL NOT NULL DEFAULT 0",
        }
        for col_name, col_def in recipe_migrations.items():
            if col_name not in rec_cols:
                conn.execute(f"ALTER TABLE saved_recipes ADD COLUMN {col_name} {col_def}")

        # Remove legacy demo account & enforce admin provisioning via env var if configured
        conn.execute("DELETE FROM users WHERE email = ?", ("demo@aurafit.app",))
        admin_email = os.environ.get("AURAFIT_ADMIN_EMAIL", "").strip().lower()
        if admin_email:
            conn.execute(
                "UPDATE users SET is_admin = 1, role = 'super_admin' WHERE email = ?",
                (admin_email,),
            )
        ensure_initial_releases_and_settings(conn)
        conn.commit()
        ensure_social_challenges(conn)


def ensure_initial_releases_and_settings(conn: sqlite3.Connection) -> None:
    """Seed initial release catalog & platform settings if missing."""
    now_iso = utc_now_iso()
    if conn.execute("SELECT COUNT(*) AS c FROM app_releases").fetchone()["c"] == 0:
        seeds = [
            (
                "3.0.0", 16, "android", "direct_apk",
                "AuraFit v3.0.0 — Global Food DB & Recipe Builder",
                "Complete UI redesign, Settings controls, Global + Indian search & Ingredient Recipe Builder.",
                "3.0.0", 0,
                "https://github.com/rokan27/aurafit/releases/tag/v3.0.0", "", "published", now_iso
            ),
            (
                "5.0.0", 18, "android", "direct_apk",
                "FitNetics v5.0.0 — Editorial UI, 4 Themes & Play Store AAB",
                "Rebranded to FitNetics with Paper/Cream/OLED/Sage themes, Weekly Wrapped stories, Vibe tracker, Share Card & Play Store AAB.",
                "3.0.0", 0,
                "https://github.com/rokan27/aurafit/releases/tag/v5.0.0", "", "published", now_iso
            ),
            (
                "5.0.0", 18, "android", "play_store",
                "FitNetics v5.0.0 — Google Play Release",
                "FitNetics editorial UI with 4 customizable palettes, Weekly Wrapped, dietary personalization & Play In-App Updates.",
                "3.0.0", 0,
                "https://play.google.com/store/apps/details?id=com.aurafit.mobile", "", "published", now_iso
            ),
            (
                "5.0.0", 18, "web", "web",
                "FitNetics Web Platform v5.0.0",
                "Editorial DayMark-inspired UI, 4 color palettes (Paper, Cream, OLED, Sage), Weekly Wrapped & RBAC Admin Console.",
                "3.0.0", 0,
                "/", "", "published", now_iso
            ),
        ]
        for row in seeds:
            conn.execute(
                """
                INSERT INTO app_releases (
                    version_name, version_code, platform, channel, release_title, release_notes,
                    min_supported_version, is_mandatory, download_url, sha256_checksum, status, published_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*row, now_iso),
            )

    if conn.execute("SELECT COUNT(*) AS c FROM announcements").fetchone()["c"] == 0:
        conn.execute(
            """
            INSERT INTO announcements (title, message, category, target_audience, status, created_at)
            VALUES (?, ?, 'release', 'all', 'published', ?)
            """,
            (
                "Welcome to FitNetics v5.0",
                "Explore the new Paper, Cream, OLED & Sage themes, Daily Vibe tracker, Weekly Wrapped stories & Share Cards.",
                now_iso,
            ),
        )

    defaults = {
        "allow_guest_mode": True,
        "max_failed_logins": 5,
        "lockout_minutes": 10,
        "maintenance_banner": "",
    }
    for k, v in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            (k, json.dumps(v), now_iso),
        )


def log_admin_audit(
    conn: sqlite3.Connection,
    actor_user_id: int | None,
    actor_email: str,
    actor_role: str,
    action: str,
    target_user_id: int | None = None,
    target_label: str = "",
    metadata: dict[str, Any] | None = None,
    ip_address: str = "",
) -> None:
    """Append an immutable administrative audit record."""
    conn.execute(
        """
        INSERT INTO admin_audit_logs (
            actor_user_id, actor_email, actor_role, action,
            target_user_id, target_label, metadata_json, ip_address, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            actor_email,
            actor_role,
            action,
            target_user_id,
            target_label,
            json.dumps(metadata or {}),
            ip_address,
            utc_now_iso(),
        ),
    )


def record_login_event(
    conn: sqlite3.Connection,
    user_id: int | None,
    email: str,
    event_type: str,
    ip_address: str = "",
    user_agent: str = "",
    platform: str = "web",
    details: str = "",
) -> None:
    """Record security login/auth events for forensic inspection."""
    conn.execute(
        """
        INSERT INTO login_events (user_id, email, event_type, ip_address, user_agent, platform, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, email, event_type, ip_address[:64], user_agent[:220], platform[:24], details[:200], utc_now_iso()),
    )


def ensure_social_challenges(conn: sqlite3.Connection) -> None:
    """Ensure campus fitness challenges & peer demo competitors exist on any DB."""
    if conn.execute("SELECT COUNT(*) AS c FROM challenges").fetchone()["c"] > 0:
        return
    now_iso = utc_now_iso()
    demo_row = conn.execute(
        "SELECT id FROM users WHERE email = ?", ("demo@aurafit.app",)
    ).fetchone()
    creator_id = demo_row["id"] if demo_row else None

    peer_seeds = [
        ("rohan@campus.fit", "Rohan Verma", 11200, 3250),
        ("priya@campus.fit", "Priya Nair", 10450, 2600),
        ("kabir@campus.fit", "Kabir Mehta", 8700, 4100),
    ]
    peer_ids: list[int] = []
    pw_hash, salt = hash_password(secrets.token_urlsafe(24))
    today = date.today()

    for email, name, avg_steps, gym_vol in peer_seeds:
        u = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if not u:
            cur = conn.execute(
                "INSERT INTO users (email, name, password_hash, salt, role, account_status, created_at) VALUES (?, ?, ?, ?, 'user', 'system_peer', ?)",
                (email, name, pw_hash, salt, now_iso),
            )
            uid = cur.lastrowid
            conn.execute(
                "INSERT INTO profiles (user_id, updated_at) VALUES (?, ?)",
                (uid, now_iso),
            )
            for offset in range(7):
                d = (today - timedelta(days=offset)).isoformat()
                conn.execute(
                    """
                    INSERT OR IGNORE INTO wearable_logs (
                        user_id, log_date, steps, active_calories, avg_hr, resting_hr,
                        sleep_hours, workout_minutes, workout_type, device_name, synced_at
                    ) VALUES (?, ?, ?, ?, 78, 56, 7.5, 45, 'Running', 'Peer Watch', ?)
                    """,
                    (uid, d, avg_steps + (offset * 120), int(avg_steps * 0.044), now_iso),
                )
            conn.execute(
                """
                INSERT INTO workout_logs (
                    user_id, log_date, exercise_name, muscle_group, sets, reps, weight_kg,
                    rest_sec, volume_kg, est_1rm_kg, notes, created_at
                ) VALUES (?, ?, 'Barbell Squat', 'Legs', 4, 8, ?, 90, ?, ?, 'Campus peer', ?)
                """,
                (uid, today.isoformat(), round(gym_vol / 32, 1), gym_vol, round((gym_vol / 32) * 1.26, 1), now_iso),
            )
        else:
            uid = u["id"]
        peer_ids.append(uid)

    challenge_defs = [
        ("7-Day 70K Steps Sprint", "steps", 70000, "STEPS70K"),
        ("Weekly Iron Volume Club", "volume", 12000, "IRON12K"),
        ("14-Day Protein & Log Streak", "logs", 30, "STREAK14"),
    ]
    for title, metric, target, code in challenge_defs:
        cur = conn.execute(
            "INSERT INTO challenges (title, metric, target_value, invite_code, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, metric, target, code, creator_id, now_iso),
        )
        cid = cur.lastrowid
        members = ([creator_id] if creator_id else []) + peer_ids
        for uid in members:
            conn.execute(
                "INSERT OR IGNORE INTO challenge_members (challenge_id, user_id, joined_at) VALUES (?, ?, ?)",
                (cid, uid, now_iso),
            )
    conn.commit()
