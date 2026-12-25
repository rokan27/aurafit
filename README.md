# FitNetics — Editorial Nutrition, Recipe Builder & Fitness Analytics Platform

A modern, minimal cross-platform fitness, nutrition, recipe engineering, and wearable analytics application built for **Web, Desktop, and Android** with live multi-device synchronization.

## Features
- **Editorial Design System & 4 Curated Palettes:** Selectable **Paper**, **Cream**, **OLED**, and **Sage** themes with Light/Dark/System brightness switching, `Newsreader` editorial serif typography, tactile rounded Hero Focus cards, Daily Vibe pills, 7-day trend sparklines, Weekly Wrapped 4-slide recaps, and downloadable Share Today PNG story cards.
- **Global & Regional Indian Food Database:** 340+ curated dishes spanning North Indian, South Indian, Gujarati, Rajasthani, Bengali, Punjabi, Maharashtrian, Street Food, Sweets, plus **Chinese, Italian, Mexican, Japanese, Korean, Fast Food, Bakery, Produce, Beverages, and Raw Ingredients**, augmented by live USDA FoodData Central and Open Food Facts search with explicit source verification badges.
- **Fuzzy & Synonym Search Engine:** Matches regional spellings (`panner`, `sabji`, `chapati`, `dahi`, `chawal`), ingredients, food groups, recent searches, and frequently consumed foods.
- **Ingredient-Based Recipe Builder:** Create multi-ingredient recipes with automatic unit conversion (`g`, `kg`, `ml`, `L`, `cup`, `tbsp`, `tsp`, `oz`, `piece`), live total & per-serving calories, macros, fiber, sugar, and micronutrients, dynamic servings scaling, edit/duplicate/delete workflows, and direct food-diary logging.
- **Comprehensive Settings:** Persisted controls for Appearance (Light/Dark/System), Interface layout toggles, Nutrition units (`Metric` kg/cm/ml vs `Imperial` lb/oz/fl oz) & targets, Fasting configuration, Notification toggles, and JSON/CSV export.
- **Smartwatch & Fitness Module:** Web Bluetooth BLE HR monitor pairing, smartwatch telemetry CSV/JSON import, Gym workout tracker with 1RM/PR detection, Body Measurements, Social Challenges, and 28-day consistency analytics.
- **Deterministic Analytics Reports & Grocery Planner:** Real-data multi-day calorie, macro, vitamin/mineral, and incomplete-day quality reporting alongside goal-aligned weekly grocery planning.

## Project Structure
```text
aurafit/
├── app.py                  # Flask backend API, auth, sync, global search, recipe builder & analytics
├── db.py                   # SQLite schema, safe migrations & helper calculators
├── indian_foods_data.py    # Regional Indian cuisines & packaged staples dataset
├── global_foods_data.py    # International cuisines, cafe/fast food, produce & raw ingredients
├── desktop_app.py          # Standalone Desktop App launcher
├── .env.example            # Optional environment variables (USDA key, port, secret)
├── requirements.txt        # Python dependencies (Flask, requests)
├── static/
│   ├── css/style.css       # Modern responsive design system (light/dark/system + drawer/rail)
│   ├── js/app.js           # Modular SPA controller, Recipe Builder, Settings & Sync engine
│   ├── js/charts.js        # Theme-reactive SVG calorie ring & Chart.js visualizations
│   ├── manifest.json       # PWA manifest for Android & Desktop
│   ├── sw.js               # Service Worker for offline shell
│   └── icons/icon.svg      # App icon
└── templates/
    └── index.html          # Main responsive application shell
```

## Quick Start

### 1. Run the Web & Sync Server
```powershell
cd aurafit
python app.py
```
Open **http://127.0.0.1:5050** in your browser. Create your account or explore with instant Guest mode.

### 2. Run as a Desktop App
```powershell
cd aurafit
python desktop_app.py
```

### 3. Android Multi-ABI APKs & PWA
Every tagged release publishes native APKs (`arm64-v8a`, `armeabi-v7a`, `x86_64`, `universal`) and a Play Store `.aab` via GitHub Actions (`.github/workflows/build-android-apks.yml`).
