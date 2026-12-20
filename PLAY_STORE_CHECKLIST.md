# AuraFit Google Play Store Readiness & Data Safety Guide (v4.0.0)

## 1. Android Build Architecture
- **Application ID:** `com.aurafit.mobile`
- **Target / Compile SDK:** `35` (Android 15 — compliant with current Play Console target API policy)
- **Minimum SDK:** `24` (Android 7.0)
- **Current Version:** `versionName "4.0.0"`, `versionCode 17`
- **Code Shrinking:** R8/ProGuard enabled (`minifyEnabled true`, `shrinkResources true`) with explicit `@JavascriptInterface` keep rules in `mobile/android/app/proguard-rules.pro`.

---

## 2. Flavor Separation (Play Store vs Direct APK)
| Feature | `playStore` Flavor (`AuraFit-PlayStore.aab`) | `direct` Flavor (`AuraFit-*.apk`) |
| --- | --- | --- |
| Distribution Channel | Google Play Console (`play_store`) | GitHub Releases (`direct_apk`) |
| Artifact Format | Android App Bundle (`.aab`) via `:app:bundlePlayStoreRelease` | Multi-ABI APKs (`arm64-v8a`, `armeabi-v7a`, `x86_64`, `universal`) |
| `REQUEST_INSTALL_PACKAGES` | **Omitted** (strictly prohibited by Play unless core installer app) | Included in `src/direct/AndroidManifest.xml` |
| Update Mechanism | Official Google Play `AppUpdateManager` (`IMMEDIATE` & `FLEXIBLE`) | Verified HTTPS download (`github.com`) + SHA-256 checksum & package cert validation |
| Cleartext HTTP Policy | Blocked (`cleartextTrafficPermitted="false"`, localhost/10.0.2.2 exempted) & `MIXED_CONTENT_NEVER_ALLOW` | Allowed for local home-WiFi PC sync servers |
| `android:allowBackup` | `false` | `false` |

---

## 3. Permissions Justification
- `INTERNET` / `ACCESS_NETWORK_STATE`: Syncing with user server, Open Food Facts barcode lookups (optional), and official update checks.
- `CAMERA` (`required="false"`): In-app barcode scanner only; prompt triggers strictly when user initiates Scan.
- `BLUETOOTH`, `BLUETOOTH_ADMIN`, `BLUETOOTH_SCAN`, `BLUETOOTH_CONNECT` (`hardware.bluetooth_le required="false"`): Future/optional wearable device telemetry workflows.

---

## 4. Play Console Data Safety Declaration Matrix
- **Account info (Name, Email, User ID):** Collected for authentication and account sync; encrypted in transit (HTTPS) and removable via in-app Account Deletion.
- **Health & Fitness (Height, Weight, Body Measurements, Food Diary, Workouts):** Collected only when entered by the user; optional local-only mode keeps everything on-device (`file:///android_asset/`).
- **App Activity & Crash/Update Events:** Update check metrics and optional anonymized analytics consent toggle (`consent_analytics`) in Settings.
- **Data Sharing with Third Parties:** No user personal profile data is sold or shared with advertisers. External food search queries only send search keywords / barcodes if the user keeps External Search enabled.
- **Account Deletion URL / In-App Deletion:** Supported directly via **Settings -> Delete My Account Permanently** (`DELETE /api/auth/account`).

---

## 5. Remaining Play Console Upload Actions (Operator Checklist)
1. **Generate Play Upload Keystore** (once, outside Git):
   ```bash
   keytool -genkey -v -keystore aurafit-upload.jks -keyalg RSA -keysize 2048 -validity 10000 -alias aurafit_upload
   ```
2. **Add GitHub Actions Secrets** in `rokan27/aurafit`:
   - `ANDROID_KEYSTORE_BASE64` (base64 of `aurafit-upload.jks`)
   - `ANDROID_KEYSTORE_PASSWORD`
   - `ANDROID_KEY_ALIAS`
   - `ANDROID_KEY_PASSWORD`
3. **Prepare Store Listing Graphics:** Upload high-res 512×512 app icon, 1024×500 feature graphic, and phone/tablet screenshots from live testing in Google Play Console.
4. **Host Public Privacy Policy URL:** Deploy `/privacy` or `PRIVACY_POLICY.md` publicly on HTTPS and paste the URL in Play Console -> App Content -> Privacy Policy & Data Safety.
5. **Upload `AuraFit-PlayStore.aab`** to Internal Testing first to test Play In-App Updates end-to-end (`AppUpdateManager`).
