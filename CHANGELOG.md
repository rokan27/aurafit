# FitNetics Changelog

All notable changes across immutable versioned releases.

## [5.1.0] - 2026-12-25 (Build 20)
### Added & Improved
- **Selectable Dual-Mode Brand Logos (4 Styles × Light/Dark/Auto):** Users can switch between `Sage`, `Paper`, `Cream`, and `OLED` FitNetics emblems in Light, Dark, or Auto brightness inside both **Themes & Hub** and **Settings -> Appearance** (syncing live across header, sidebar, `/admin`, and browser favicon).
- **Dynamic Animations & Interactive Sparkline:** Smooth tab view slide-ins, spring modal transitions, animated SVG Calorie Ring sweep, smooth numeric count-ups on calorie metrics, and interactive 7-Day Sparkline point hover readouts + click-to-jump.
- **Android Adaptive & Density Launcher Icons:** Updated Android vector `ic_launcher_fg.xml` / `ic_launcher_bg.xml` and `mipmap-*` PNGs to the FitNetics Sage Monogram.

## [5.0.1] - 2026-12-25 (Build 19)
### Added & Changed
- **Minimal Food Search Bar:** Removed cluttered cuisine/category/sort dropdowns, regional filter pills, and partial-keystroke recent search chips for a cleaner DayMark food search experience.
- **Optional FatSecret OAuth 2.0 Backend Integration:** Added server-side FatSecret Platform API (`FATSECRET_CLIENT_ID` / `FATSECRET_CLIENT_SECRET` via `.env`) alongside Curated DB, USDA, and Open Food Facts.

## [5.0.0] - 2026-12-25 (Build 18)
### Added & Changed
- **Rebranded App to FitNetics:** Updated consumer UI, standalone `/admin` console, `/privacy` page, desktop launcher, PWA manifest/icons, Android launcher label (`FitNetics`), and release artifacts (`FitNetics-PlayStore.aab`, `FitNetics-*.apk`).
- **DayMark Editorial Redesign & 4 Themes (`Paper`, `Cream`, `OLED`, `Sage`):** Added `Newsreader` serif display headings paired with `Inter`, twin dark/tinted Hero Focus cards, Today's Vibe mood selector synced per date, 7-day interactive weekday sparkline trend card, All Tools square tile launcher, and tactile Palette Hub sheet.
- **Weekly Wrapped & Share Today's Card:** Added 4-slide Weekly Wrapped recap modal powered by live SQLite metrics and a Story PNG snapshot generator.

## [4.0.0] - 2026-12-20 (Build 17)
### Added
- **Standalone Protected Admin Console (`/admin`):** Real-time application KPIs, 14-day DAU/Registration Chart.js analytics, User Directory & Detailed Inspector (sessions, login events, food/workout stats — zero password/hash exposure), Suspend/Reactivate, Admin-initiated Password Reset token workflow, Role Management (`super_admin`, `admin`, `support`, `user`), Release Manager, Announcements Composer, System Settings, and immutable Audit Log.
- **Account Security & Privacy Hub:** TOTP Two-Factor Authentication (`setup`, `enable`, `disable`, login verification), Email Verification flow, Password Reset tokens with session revocation, Brute-force login lockout (5 failed attempts), GDPR Self-Service Account Deletion (`DELETE /api/auth/account`), safe PNG/JPEG/WebP avatar uploads, and `/privacy` page.
- **Personalization & User Experience:** Welcome hero summary card with meal quick-add actions, dietary preference (`omnivore`, `vegetarian`, `vegan`, etc.) & declared allergy warnings across food searches, In-App Notification Center drawer (`#notif-bell-btn`) + Maintenance Banner, and mandatory/optional App Update modal (`#update-modal`).
- **Android Play Store & Direct APK Flavor Split:** Separate `playStore` flavor (`AuraFit-PlayStore.aab`, targetSdk 35, R8/ProGuard enabled, `AppUpdateManager`, no `REQUEST_INSTALL_PACKAGES`) and `direct` flavor (SHA-256 + package cert verified self-updater, multi-ABI APKs).
- **Security & Compliance Docs:** Added `SECURITY_AUDIT.md`, `PRIVACY_POLICY.md`, and `PLAY_STORE_CHECKLIST.md`.

### Removed
- Removed hardcoded demo account credentials and `seed_demo_account` logic completely.

## [3.0.0] - 2026-12-19 (Build 16)
- Complete UI/UX redesign (Linear/Apple Health layout, fixed sidebar stretch, Settings page with persistent toggles & metric/imperial support).
- Global + Regional Indian food search engine (fuzzy matching, Hindi/regional transliteration, USDA + Open Food Facts verification badges).
- Rebuilt real Ingredient Recipe Builder with unit conversion (grams, ml, pieces, cups, katori, glass) and dynamic serving math.
- Removed OpenRouter integration completely.

## [2.0.0] - 2026-12-18
- Initial multi-ABI Android APK build pipeline, onboarding BMI wizard, barcode scanner, and wearable sync.
