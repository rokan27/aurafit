# AuraFit Privacy Policy

**Effective Date:** December 20, 2026  
**Version:** 4.0.0  
**Application Package ID (Android):** `com.aurafit.mobile`

---

## 1. Overview
AuraFit ("we", "our") provides a cross-platform nutrition, recipe calculation, hydration, and fitness tracking application across Web, Desktop, and Android. We designed AuraFit around local-first privacy and transparent user control.

## 2. Information You Provide
- **Account Information:** Name, email address, securely hashed password (`scrypt` + per-user random salt), optional 2FA configuration, and optional profile avatar (PNG/JPEG/WebP).
- **Fitness & Nutrition Profile:** Age, gender, height, weight, target weight, activity level, daily calorie/macro goals, dietary preference, and declared food allergies.
- **Activity & Diary Logs:** Food diary entries, custom recipes, water intake, gym workouts, body measurements, challenge participation, and optional wearable telemetry imports.

## 3. Permissions & Third-Party Lookups
- **Camera Permission (Optional):** Used solely in-device for barcode scanning (`ZXing`/`Html5Qrcode`). Camera video frames are never uploaded or stored on AuraFit servers.
- **Bluetooth Permissions (Optional):** Used on supported devices when connecting compatible fitness telemetry flows.
- **External Food Search (Toggleable):** When "Live External Food Search" is enabled in Settings, text search queries and scanned barcodes are queried against USDA FoodData Central and Open Food Facts. You can disable external lookups at any time to use AuraFit strictly with the local curated database.
- **No Ad Trackers:** AuraFit contains no advertising SDKs, third-party ad networks, or behavioral profiling brokers.

## 4. Data Retention, Export & Permanent Deletion
- **Full Portability:** Users can download complete JSON backups (`Settings -> Download JSON Backup`) and CSV food diaries (`Download Food Diary CSV`) at any time.
- **Temporary Guest Accounts:** Automatically expire after 24 hours unless upgraded by the user.
- **Permanent Account Deletion:** Inside **Settings -> Account Security & Privacy**, click **Delete My Account Permanently**, type `DELETE`, and enter your password to immediately remove your user record, food logs, recipes, body measurements, workouts, and active sessions.

## 5. Contact & Compliance
- In-app Privacy Hub route: `/privacy` (available online and bundled offline in Android APK assets).
- For support or deletion assistance on hosted deployments, contact the server administrator listed in your deployment notice.
