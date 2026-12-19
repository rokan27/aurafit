# AuraFit — Minimalist AI Nutrition & Smartwatch Sync Tracker

A modern, minimal cross-platform fitness & calorie tracking application built for **Web, Desktop, and Android** with live multi-device synchronization, smartwatch telemetry integration, interactive analytics charts, and **OpenRouter Free AI** detailed health reports.

## Features
- **Aesthetic & Minimal UI:** Clean editorial/Apple-Health inspired interface with Light & Obsidian Dark themes, tabular typography, and responsive mobile/desktop layouts.
- **Calorie & Macro Tracking:** Custom BMR/TDEE goal calculator, net calorie ring (Intake - Active Burn), macro bars (Protein, Carbs, Fat), water tracker, and quick-copy favorite meals.
- **Food Database & Barcode Lookup:** Built-in curated foods (including Indian & global staples) + live **Open Food Facts** search & barcode lookup.
- **Smartwatch & Fitness Tracker Sync:**
  - **Web Bluetooth (BLE)** live heart-rate monitor pairing (`0x180D` standard Heart Rate Service).
  - **CSV / JSON Import** for smartwatch/health exports (steps, active calories, heart rate, sleep).
  - **Smartwatch Demo Sync** to simulate real-time wearable telemetry during live presentations.
- **Interactive Charts & Heatmap:** Calorie intake vs. burned trends, weight progression, smartwatch steps/heart-rate zones, and a 28-day consistency heatmap.
- **OpenRouter AI Detailed Report:** Aggregates 7-day or 30-day nutrition + wearable metrics to generate structured, actionable reports with PDF export (and includes a deterministic offline fallback analyzer).
- **Multi-Device Sync (Web, Desktop, Android):** Central SQLite sync backend with token authentication, device tracking, and background sync across browsers, Desktop app window, and Android PWA / Capacitor APK.

## Project Structure
```text
aurafit/
├── app.py                  # Flask backend API, auth, sync, Open Food Facts proxy & OpenRouter AI
├── db.py                   # SQLite schema, migrations, seeding & helper queries
├── desktop_app.py          # Standalone Desktop App launcher (opens native app window)
├── .env.example            # Optional environment variables (OpenRouter API key, port)
├── requirements.txt        # Python dependencies (Flask, requests)
├── static/
│   ├── css/style.css       # Minimalist aesthetic design system (light/dark + print PDF)
│   ├── js/app.js           # SPA logic, charts, BLE smartwatch, sync engine, AI report renderer
│   ├── js/charts.js        # Custom crisp SVG rings & Chart.js visualizers
│   ├── manifest.json       # PWA manifest for Android & Desktop installation
│   ├── sw.js               # Service Worker for offline shell & PWA support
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
Open **http://127.0.0.1:5050** in your browser.
*(A pre-populated demo account is ready on the login screen, or you can create your own account!)*

### 2. Run as a Desktop App
```powershell
cd aurafit
python desktop_app.py
```
This launches the local sync server and opens AuraFit in a clean standalone Desktop application window (via Edge/Chrome `--app` mode, or system browser fallback).

### 3. Run & Sync on Android (Same Wi-Fi)
1. Start `python app.py` on your PC (`0.0.0.0:5050` is enabled).
2. Find your PC's local IP (`ipconfig`, e.g., `192.168.1.15`).
3. Open `http://<YOUR-PC-IP>:5050` in Chrome on your Android phone.
4. Tap **Install App / Add to Home Screen** to install it as an Android PWA.
5. Sign in with the **same account** on Web, Desktop, and Android — all food logs, smartwatch data, and AI reports sync automatically!

### 4. Optional: Enable Live OpenRouter Free AI Reports
1. Get a free API key from [openrouter.ai](https://openrouter.ai/).
2. Either paste it inside **Settings -> OpenRouter AI** in the app UI, or copy `.env.example` to `.env` and set `OPENROUTER_API_KEY=your_key`.
3. Choose any `:free` model on OpenRouter (or leave the default). Without a key, AuraFit automatically uses its built-in smart rule-based report generator so every feature still works offline.
