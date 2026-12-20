# AuraFit Security Audit Report (v4.0.0)

## 1. Scope & Architecture Audited
- **Backend:** Flask (`app.py`), SQLite + safe PRAGMA/table migrations (`db.py`)
- **Frontend:** Consumer PWA (`templates/index.html`, `static/js/app.js`) and standalone Admin Console (`templates/admin.html`, `static/js/admin.js`), plus offline Android shim (`mobile/android/app/src/main/assets/local-api-shim.js`)
- **Android Native:** `mobile/android/app/build.gradle`, `AndroidManifest.xml`, `src/direct/AndroidManifest.xml`, `MainActivity.java`, `src/playStore/FlavorUpdater.java`, `src/direct/FlavorUpdater.java`

---

## 2. Vulnerabilities & Gaps Identified (Pre-Phase 2) & Fixes Implemented

| Severity | Finding | Remediation Implemented in v4.0.0 |
| --- | --- | --- |
| **Critical** | Hardcoded demo credentials / demo peer user seeded in `db.py` | Removed `seed_demo_account()` and hardcoded peer credentials completely; legacy `demo@aurafit.app` removed during migration; admin promotion controlled by `AURAFIT_ADMIN_EMAIL` (first-user bootstrap applies ONLY when `AURAFIT_ADMIN_EMAIL` is unset). |
| **High** | Admin panel embedded as a client view without full RBAC granularity or audit trail | Moved admin portal to dedicated server-gated route `/admin`, implemented `@require_roles("super_admin", "admin", "support")` across all `/api/admin/*` endpoints, prevented self-suspension/self-deletion/last-super-admin demotion, and recorded immutable rows in `admin_audit_logs`. |
| **High** | No brute-force login lockout or MFA protection | Added 5-attempt failed login lockout (15-minute cooldown) tracked in DB + `login_events` history; added pure-stdlib RFC 6238 6-digit TOTP MFA (`/api/auth/mfa/setup`, `enable`, `disable`, `verify-login`) with session `mfa_verified` enforcement in `require_auth`. |
| **High** | Google Play `.aab` shared `REQUEST_INSTALL_PACKAGES` and `usesCleartextTraffic="true"` with sideload APKs | Split Android project into `playStore` and `direct` product flavors. `playStore` flavor excludes `REQUEST_INSTALL_PACKAGES`, enforces `cleartextTrafficPermitted="false"` (loopback excepted for local dev) and `MIXED_CONTENT_NEVER_ALLOW`, and routes updates through official Google Play `AppUpdateManager`. |
| **High** | Direct APK self-updater lacked package signature & SHA-256 verification | Restricted `direct` updater URLs to HTTPS `github.com` / `*.githubusercontent.com` across up to 6 redirects, verified SHA-256 checksums (`SHA256SUMS.txt` / `version.json`) and archive `packageName` + signing certificate presence prior to launching `FileProvider` install intent. |
| **Medium** | Permissive image data URLs allowed SVG payloads | Added `validate_safe_image_data_url()` restricting `avatar_data` and `image_data` strictly to `data:image/(png|jpeg|webp);base64,...` within 1.4 MB size caps, eliminating SVG XSS vectors. |
| **Medium** | Missing HTTP security headers | Enforced `Content-Security-Policy` (`object-src 'none'`, `frame-ancestors 'self'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy` via Flask `@app.after_request`. |
| **Medium** | No password reset / email verification / GDPR deletion | Implemented SHA-256 hashed one-time tokens (`password_reset_tokens`, `email_verification_tokens`), session revocation on reset, `/privacy` page, JSON/CSV export, and `DELETE /api/auth/account` requiring explicit `"DELETE"` confirmation + password verification. |

---

## 3. Credential Privacy Guarantee (Admin Visibility)
- `users.password_hash`, `users.salt`, `users.mfa_secret`, session tokens, and password reset tokens are explicitly excluded from all `/api/admin/*` SQL queries and JSON serializers (`sanitize_profile`, user list, user detail inspector).
- Admins can initiate a password reset token (`POST /api/admin/users/<id>/reset-password`) without ever viewing existing secrets.

---

## 4. Production Deployment Recommendations
1. Run behind an HTTPS TLS reverse proxy (Nginx / Caddy / Cloudflare) with a Gunicorn or Waitress WSGI worker pool instead of the Flask development server.
2. Set strong environment secrets in `.env`: `AURAFIT_SECRET`, `AURAFIT_ADMIN_EMAIL`, and restricted filesystem permissions on `aurafit.db`.
3. Configure GitHub Actions Repository Secrets (`ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`) before submitting `AuraFit-PlayStore.aab` to Google Play Console.
