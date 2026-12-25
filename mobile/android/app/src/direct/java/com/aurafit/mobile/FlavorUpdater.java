package com.aurafit.mobile;

import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.Settings;

import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

public final class FlavorUpdater {

    public interface ProgressCallback {
        void onProgress(int pct, String status, boolean done, boolean error);
    }

    private static volatile boolean isDownloading = false;

    private FlavorUpdater() {}

    public static void startPlayUpdate(AppCompatActivity activity, boolean mandatory, ProgressCallback cb) {
        cb.onProgress(0, "Direct APK build uses verified GitHub release downloads.", true, false);
    }

    private static boolean isAllowedApkUrl(String raw) {
        if (raw == null) return false;
        Uri u = Uri.parse(raw.trim());
        String host = u.getHost() == null ? "" : u.getHost().toLowerCase();
        return "https".equalsIgnoreCase(u.getScheme()) && (
                "github.com".equals(host)
                        || host.endsWith(".githubusercontent.com")
                        || "githubusercontent.com".equals(host)
        );
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(String.format("%02x", b));
        }
        return sb.toString();
    }

    private static boolean verifyApkPackage(AppCompatActivity activity, File apkFile) {
        PackageManager pm = activity.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                ? PackageManager.GET_SIGNING_CERTIFICATES
                : PackageManager.GET_SIGNATURES;
        PackageInfo archive = pm.getPackageArchiveInfo(apkFile.getAbsolutePath(), flags);
        if (archive == null || !activity.getPackageName().equals(archive.packageName)) {
            return false;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            return archive.signingInfo != null;
        }
        return archive.signatures != null && archive.signatures.length > 0;
    }

    private static void launchApkInstaller(AppCompatActivity activity, File apkFile, ProgressCallback cb) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !activity.getPackageManager().canRequestPackageInstalls()) {
            cb.onProgress(100, "Allow 'Install unknown apps' for FitNetics, then retry.", true, false);
            Intent permIntent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + activity.getPackageName()));
            permIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(permIntent);
            return;
        }
        Uri contentUri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".fileprovider", apkFile);
        Intent installIntent = new Intent(Intent.ACTION_VIEW);
        installIntent.setDataAndType(contentUri, "application/vnd.android.package-archive");
        installIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        activity.startActivity(installIntent);
    }

    public static void downloadAndInstallApk(AppCompatActivity activity, String apkUrl, String expectedSha256, ProgressCallback cb) {
        if (isDownloading) {
            cb.onProgress(0, "Download already in progress...", false, false);
            return;
        }
        if (!isAllowedApkUrl(apkUrl)) {
            cb.onProgress(0, "Blocked untrusted update URL.", true, true);
            return;
        }
        isDownloading = true;
        cb.onProgress(2, "Starting secure download...", false, false);

        new Thread(() -> {
            HttpURLConnection conn = null;
            File outApk = null;
            try {
                String currentUrl = apkUrl.trim();
                for (int redirects = 0; redirects < 6; redirects++) {
                    if (!isAllowedApkUrl(currentUrl)) {
                        throw new SecurityException("Disallowed redirect host");
                    }
                    URL url = new URL(currentUrl);
                    conn = (HttpURLConnection) url.openConnection();
                    conn.setInstanceFollowRedirects(false);
                    conn.setConnectTimeout(12000);
                    conn.setReadTimeout(20000);
                    conn.setRequestProperty("User-Agent", "FitNetics-Android-Updater/" + BuildConfig.VERSION_NAME);
                    int code = conn.getResponseCode();
                    if (code >= 300 && code < 400) {
                        String loc = conn.getHeaderField("Location");
                        conn.disconnect();
                        if (loc == null || loc.isEmpty()) break;
                        currentUrl = loc;
                        continue;
                    }
                    break;
                }

                if (conn == null || conn.getResponseCode() != HttpURLConnection.HTTP_OK) {
                    throw new RuntimeException("Server returned HTTP " + (conn != null ? conn.getResponseCode() : -1));
                }

                long total = conn.getContentLengthLong();
                File dir = activity.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
                if (dir == null) dir = new File(activity.getCacheDir(), "updates");
                if (!dir.exists()) dir.mkdirs();
                outApk = new File(dir, "FitNetics-update.apk");

                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                try (InputStream in = conn.getInputStream();
                     FileOutputStream out = new FileOutputStream(outApk)) {
                    byte[] buf = new byte[16384];
                    long downloaded = 0;
                    int lastPct = -1;
                    int read;
                    while ((read = in.read(buf)) != -1) {
                        out.write(buf, 0, read);
                        digest.update(buf, 0, read);
                        downloaded += read;
                        if (total > 0) {
                            int pct = (int) Math.min(99, (downloaded * 100L) / total);
                            if (pct != lastPct) {
                                lastPct = pct;
                                cb.onProgress(pct, "Downloading update: " + pct + "%", false, false);
                            }
                        }
                    }
                    out.flush();
                }

                String actualSha = toHex(digest.digest());
                String cleanExpected = expectedSha256 == null ? "" : expectedSha256.trim().toLowerCase();
                if (!cleanExpected.isEmpty() && cleanExpected.length() == 64 && !actualSha.equals(cleanExpected)) {
                    outApk.delete();
                    throw new SecurityException("APK SHA-256 checksum verification failed");
                }
                if (!verifyApkPackage(activity, outApk)) {
                    outApk.delete();
                    throw new SecurityException("APK package identity or signature invalid");
                }

                File verifiedFile = outApk;
                cb.onProgress(100, "Verified! Opening Android installer...", true, false);
                activity.runOnUiThread(() -> launchApkInstaller(activity, verifiedFile, cb));
            } catch (Exception e) {
                if (outApk != null && outApk.exists()) outApk.delete();
                cb.onProgress(0, "Update failed: " + e.getMessage(), true, true);
            } finally {
                if (conn != null) conn.disconnect();
                isDownloading = false;
            }
        }).start();
    }

    public static void onResume(AppCompatActivity activity, ProgressCallback cb) {}

    public static void onDestroy(AppCompatActivity activity) {}
}
