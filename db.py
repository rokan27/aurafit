"""SQLite database layer, schema initialization, nutrition catalog, and demo seed data."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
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
                is_guest INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                device_name TEXT NOT NULL,
                platform TEXT NOT NULL,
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
        if "is_admin" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        if "is_guest" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN is_guest INTEGER NOT NULL DEFAULT 0")

        prof_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(profiles)").fetchall()
        }
        if "fasting_start_iso" not in prof_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN fasting_start_iso TEXT NOT NULL DEFAULT ''")
        if "fasting_goal_hours" not in prof_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN fasting_goal_hours INTEGER NOT NULL DEFAULT 16")
        if "onboarding_completed" not in prof_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN onboarding_completed INTEGER NOT NULL DEFAULT 1")
        if "preferences_json" not in prof_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN preferences_json TEXT NOT NULL DEFAULT '{}'")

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

        # Remove legacy demo account so users create their own account or use Guest mode
        conn.execute("DELETE FROM users WHERE email = ?", ("demo@aurafit.app",))
        admin_email = os.environ.get("AURAFIT_ADMIN_EMAIL", "").strip().lower()
        if admin_email:
            conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (admin_email,))
        conn.commit()
        ensure_social_challenges(conn)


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
    pw_hash, salt = hash_password("peer1234")
    today = date.today()

    for email, name, avg_steps, gym_vol in peer_seeds:
        u = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if not u:
            cur = conn.execute(
                "INSERT INTO users (email, name, password_hash, salt, created_at) VALUES (?, ?, ?, ?, ?)",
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


def seed_demo_account(conn: sqlite3.Connection) -> None:
    """Populate a realistic 14-day history for first-launch evaluation."""
    now_iso = utc_now_iso()
    pw_hash, salt = hash_password("demo1234")
    cur = conn.execute(
        "INSERT INTO users (email, name, password_hash, salt, created_at) VALUES (?, ?, ?, ?, ?)",
        ("demo@aurafit.app", "Aarav Sharma", pw_hash, salt, now_iso),
    )
    user_id = cur.lastrowid

    targets = calculate_targets(21, "male", 174, 72.4, "moderate", "lean_lose")

    conn.execute(
        """
        INSERT INTO profiles (
            user_id, age, gender, height_cm, weight_kg, target_weight_kg,
            activity_level, goal, daily_calories, protein_g, carbs_g, fat_g,
            water_ml_target, steps_target, onboarding_completed, preferences_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '{}', ?)
        """,
        (
            user_id,
            21,
            "male",
            174,
            72.4,
            68.5,
            "moderate",
            "lean_lose",
            targets["daily_calories"],
            targets["protein_g"],
            targets["carbs_g"],
            targets["fat_g"],
            targets["water_ml_target"],
            9500,
            now_iso,
        ),
    )

    today = date.today()
    sample_days = [
        # (breakfast_idx, lunch_idx, dinner_idx, snack_idx, steps, active_kcal, avg_hr, sleep, workout_min, workout_type, water, weight)
        (0, 5, 4, 8, 8420, 340, 76, 7.1, 35, "Strength", 2250, 73.6),
        (1, 15, 2, 9, 10250, 460, 81, 7.6, 50, "Running", 2750, 73.5),
        (13, 5, 3, 10, 7120, 275, 73, 6.8, 25, "Cycling", 2000, 73.4),
        (0, 11, 19, 8, 9640, 410, 79, 7.4, 45, "HIIT", 2500, 73.2),
        (16, 5, 4, 9, 11400, 520, 83, 7.8, 55, "Running", 2800, 73.1),
        (1, 15, 2, 10, 6800, 250, 71, 6.5, 20, "Walking", 1800, 73.1),
        (0, 5, 14, 8, 9100, 390, 77, 7.5, 40, "Strength", 2500, 72.9),
        (18, 12, 5, 9, 10850, 485, 80, 7.7, 50, "Badminton", 2750, 72.8),
        (0, 5, 4, 8, 8950, 370, 75, 7.2, 40, "Strength", 2400, 72.7),
        (1, 15, 19, 10, 12100, 560, 84, 8.0, 60, "Running", 3000, 72.6),
        (13, 5, 2, 8, 7900, 310, 74, 6.9, 30, "Yoga", 2250, 72.5),
        (0, 11, 4, 9, 9850, 430, 78, 7.5, 45, "Strength", 2600, 72.5),
        (16, 5, 3, 8, 10420, 465, 80, 7.6, 50, "Cycling", 2750, 72.4),
        (0, 5, 4, 8, 7640, 325, 74, 7.4, 35, "Strength", 2000, 72.4),
    ]

    for offset, row in enumerate(sample_days):
        d = (today - timedelta(days=len(sample_days) - 1 - offset)).isoformat()
        b_i, l_i, d_i, s_i, steps, active_kcal, avg_hr, sleep, w_min, w_type, water, wt = row
        meals = [
            ("breakfast", CURATED_FOODS[b_i]),
            ("breakfast", CURATED_FOODS[17]),  # Morning Black Coffee (Caffeine)
            ("lunch", CURATED_FOODS[l_i]),
            ("lunch", CURATED_FOODS[6]),  # Rice side
            ("dinner", CURATED_FOODS[d_i]),
            ("snack", CURATED_FOODS[s_i]),
        ]
        for idx, (meal_type, food) in enumerate(meals):
            cols_sql = ", ".join(MICRONUTRIENT_COLUMNS)
            placeholders = ", ".join("?" for _ in MICRONUTRIENT_COLUMNS)
            conn.execute(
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
                    d,
                    meal_type,
                    food["name"],
                    food["serving"],
                    food["calories"],
                    food["protein_g"],
                    food["carbs_g"],
                    food["fat_g"],
                    food["fiber_g"],
                    *[food.get(col, 0) for col in MICRONUTRIENT_COLUMNS],
                    "curated",
                    1 if idx in (0, 2) else 0,
                    now_iso,
                    now_iso,
                ),
            )

        conn.execute(
            """
            INSERT INTO wearable_logs (
                user_id, log_date, steps, active_calories, avg_hr, resting_hr,
                sleep_hours, workout_minutes, workout_type, device_name, synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                d,
                steps,
                active_kcal,
                avg_hr,
                57,
                sleep,
                w_min,
                w_type,
                "AuraWatch S3 (BLE)",
                now_iso,
            ),
        )

        conn.execute(
            """
            INSERT INTO daily_metrics (
                user_id, log_date, water_ml, weight_kg, mood, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                d,
                water,
                wt,
                "energized",
                "Consistent training & hydration",
                now_iso,
            ),
        )

    sample_report = {
        "wellness_score": 84,
        "headline": "Strong Protein Consistency & Steady Caloric Deficit",
        "summary": (
            "Over the past 14 days your average intake stayed well-aligned with your lean-loss "
            "target while smartwatch telemetry recorded an average of ~9,400 steps/day and 42 active "
            "minutes per session. Your weight trend dropped smoothly by 1.2 kg without crash dieting."
        ),
        "macro_analysis": {
            "calorie_balance": "Net deficit averages ~380 kcal/day after active smartwatch burn — ideal for sustainable fat loss.",
            "protein_status": "Strong intake (~115–130g/day) supporting lean muscle retention during strength sessions.",
            "carb_fat_split": "Balanced complex carbs around lunches and moderate healthy fats."
        },
        "wearable_insights": {
            "activity": "9,400+ avg daily steps with 400+ avg active kcal burned puts you in the top consistency tier.",
            "recovery": "Average sleep of 7.4 hours and resting HR of 57 bpm indicate healthy cardiovascular recovery."
        },
        "action_items": [
            "Boost hydration by +350 ml on Running and HIIT days to match sweat loss.",
            "Add 15g extra protein on lower-activity days (e.g., Greek yogurt or 2 egg whites).",
            "Keep sleep consistently above 7.5h prior to morning strength sessions."
        ],
        "next_week_focus": "Maintain 9,500 daily steps and aim for 135g+ protein on all 7 days."
    }

    conn.execute(
        """
        INSERT INTO ai_reports (user_id, period_days, model_used, report_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            user_id,
            14,
            "AuraFit Smart Analyzer (Local)",
            json.dumps(sample_report),
            now_iso,
        ),
    )

    # Seed sample gym workouts & PRs
    gym_seeds = [
        (today - timedelta(days=5), "Barbell Bench Press", "Chest", 4, 8, 60.0, 90),
        (today - timedelta(days=3), "Barbell Squat", "Legs", 4, 8, 80.0, 120),
        (today - timedelta(days=2), "Pull-Ups (Weighted)", "Back", 4, 10, 72.0, 90),
        (today - timedelta(days=1), "Barbell Bench Press", "Chest", 4, 8, 65.0, 90),
        (today, "Deadlift", "Back", 3, 5, 105.0, 150),
        (today, "Overhead Dumbbell Press", "Shoulders", 3, 10, 35.0, 75),
    ]
    for d_val, ex, mg, sets, reps, wt, rest in gym_seeds:
        vol = round(sets * reps * wt, 1)
        est_1rm = round(wt * (1 + reps / 30.0), 1)
        conn.execute(
            """
            INSERT INTO workout_logs (
                user_id, log_date, exercise_name, muscle_group, sets, reps, weight_kg,
                rest_sec, volume_kg, est_1rm_kg, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (user_id, d_val.isoformat(), ex, mg, sets, reps, wt, rest, vol, est_1rm, now_iso),
        )

    # Seed body measurements progression
    meas_seeds = [
        (today - timedelta(days=12), 84.5, 98.0, 34.5, 95.0, 56.5, 37.5, 17.6),
        (today - timedelta(days=6), 83.6, 98.2, 34.8, 94.4, 56.4, 37.5, 16.9),
        (today, 82.8, 98.5, 35.1, 93.8, 56.6, 37.5, 16.2),
    ]
    for d_val, w_cm, ch, arm, hip, th, nk, bf in meas_seeds:
        conn.execute(
            """
            INSERT INTO body_measurements (
                user_id, log_date, waist_cm, chest_cm, arms_cm, hips_cm, thighs_cm, neck_cm, body_fat_pct, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, d_val.isoformat(), w_cm, ch, arm, hip, th, nk, bf, now_iso),
        )

    # Seed a saved Super-Seed Mix recipe (Chia + Pumpkin + Flax + Sunflower)
    seed_ingredients = [
        {"name": "Chia Seeds (1 tbsp / 15g)", "qty": 1.0, **next(f for f in CURATED_FOODS if f["barcode"] == "8901053")},
        {"name": "Pumpkin Seeds / Kaddu Beej (1 tbsp / 15g)", "qty": 1.0, **next(f for f in CURATED_FOODS if f["barcode"] == "8901054")},
        {"name": "Flax Seeds / Alsi (1 tbsp / 15g)", "qty": 1.0, **next(f for f in CURATED_FOODS if f["barcode"] == "8901055")},
        {"name": "Sunflower Seeds (1 tbsp / 15g)", "qty": 1.0, **next(f for f in CURATED_FOODS if f["barcode"] == "8901056")},
    ]
    per_serv: dict[str, Any] = {
        "calories": sum(i["calories"] for i in seed_ingredients),
        "protein_g": round(sum(i["protein_g"] for i in seed_ingredients), 1),
        "carbs_g": round(sum(i["carbs_g"] for i in seed_ingredients), 1),
        "fat_g": round(sum(i["fat_g"] for i in seed_ingredients), 1),
        "fiber_g": round(sum(i["fiber_g"] for i in seed_ingredients), 1),
    }
    for col in MICRONUTRIENT_COLUMNS:
        per_serv[col] = round(sum(float(i.get(col) or 0) for i in seed_ingredients), 1)
    conn.execute(
        """
        INSERT INTO saved_recipes (
            user_id, recipe_name, servings, ingredients_json, per_serving_json, created_at, updated_at
        ) VALUES (?, ?, 1, ?, ?, ?, ?)
        """,
        (
            user_id,
            "Daily 4-Seed Mix (Chia, Pumpkin, Flax, Sunflower)",
            json.dumps([{"name": i["name"], "qty": 1.0, "calories": i["calories"], "protein_g": i["protein_g"]} for i in seed_ingredients]),
            json.dumps(per_serv),
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
