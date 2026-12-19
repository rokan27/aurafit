package com.aurafit.mobile;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.splashscreen.SplashScreen;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

public class MainActivity extends AppCompatActivity {

    private static final String PREFS = "aurafit_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_SYNC_ENABLED = "sync_enabled";
    private static final int FILE_CHOOSER_REQ = 1001;
    private static final int CAMERA_PERM_REQ = 1002;

    private WebView webView;
    private SwipeRefreshLayout swipeRefresh;
    private ValueCallback<Uri[]> filePathCallback;
    private PermissionRequest pendingWebPermission;
    private volatile boolean isDownloadingUpdate = false;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        SplashScreen.installSplashScreen(this);
        super.onCreate(savedInstanceState);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#0B0C0E"));

        swipeRefresh = new SwipeRefreshLayout(this);
        swipeRefresh.setColorSchemeColors(Color.parseColor("#10B981"));

        webView = new WebView(this);
        swipeRefresh.addView(webView, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));
        root.addView(swipeRefresh, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));
        setContentView(root);

        // Ensure Android status bar and gesture nav bar never overlap web content/modals
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, windowInsets) -> {
            Insets insets = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars());
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        swipeRefresh.setOnChildScrollUpCallback((parent, child) -> webView.getScrollY() > 0);
        swipeRefresh.setOnRefreshListener(() -> webView.reload());

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setUserAgentString(settings.getUserAgentString() + " AuraFit-Android/2.2");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        }

        webView.addJavascriptInterface(new AuraFitBridge(), "AuraFitNative");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                swipeRefresh.setRefreshing(false);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String scheme = uri.getScheme();
                if ("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme) || "file".equalsIgnoreCase(scheme)) {
                    return false;
                }
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                swipeRefresh.setRefreshing(false);
                if (request != null && request.isForMainFrame()) {
                    Uri url = request.getUrl();
                    if (url != null && !"file".equalsIgnoreCase(url.getScheme())) {
                        loadConnectScreen(true);
                    }
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(() -> {
                    List<String> allowed = new ArrayList<>();
                    for (String res : request.getResources()) {
                        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(res)) {
                            allowed.add(res);
                        }
                    }
                    if (allowed.isEmpty()) {
                        request.deny();
                        return;
                    }
                    if (ContextCompat.checkSelfPermission(MainActivity.this, Manifest.permission.CAMERA)
                            == PackageManager.PERMISSION_GRANTED) {
                        request.grant(allowed.toArray(new String[0]));
                    } else {
                        pendingWebPermission = request;
                        ActivityCompat.requestPermissions(
                                MainActivity.this,
                                new String[]{Manifest.permission.CAMERA},
                                CAMERA_PERM_REQ
                        );
                    }
                });
            }

            @Override
            public boolean onShowFileChooser(
                    WebView view,
                    ValueCallback<Uri[]> callback,
                    FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                try {
                    Intent intent = params.createIntent();
                    startActivityForResult(intent, FILE_CHOOSER_REQ);
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
                return true;
            }
        });

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                }
            }
        });

        // Launch directly into AuraFit Standalone Mode on first open
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        boolean syncEnabled = prefs.getBoolean(KEY_SYNC_ENABLED, false);
        String savedUrl = prefs.getString(KEY_SERVER_URL, "");
        if (syncEnabled && savedUrl != null && !savedUrl.trim().isEmpty()) {
            String normalized = normalizeServerUrl(savedUrl);
            if (normalized != null) {
                webView.loadUrl(normalized);
                return;
            }
        }
        webView.loadUrl("file:///android_asset/www/index.html");
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == CAMERA_PERM_REQ && pendingWebPermission != null) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                pendingWebPermission.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            } else {
                pendingWebPermission.deny();
            }
            pendingWebPermission = null;
        }
    }

    private String normalizeServerUrl(String raw) {
        String clean = raw == null ? "" : raw.trim();
        if (clean.isEmpty()) {
            return null;
        }
        if (!clean.startsWith("http://") && !clean.startsWith("https://")) {
            clean = "http://" + clean;
        }
        Uri parsed = Uri.parse(clean);
        String scheme = parsed.getScheme();
        if ((!"http".equalsIgnoreCase(scheme) && !"https".equalsIgnoreCase(scheme)) || parsed.getHost() == null) {
            return null;
        }
        while (clean.endsWith("/")) {
            clean = clean.substring(0, clean.length() - 1);
        }
        return clean + "/?platform=android";
    }

    private void loadConnectScreen(boolean failed) {
        String url = "file:///android_asset/connect.html" + (failed ? "?err=1" : "");
        webView.loadUrl(url);
    }

    private void notifyUpdateJs(int pct, String status, boolean done, boolean error) {
        String safeMsg = status.replace("\\", "\\\\").replace("'", "\\'");
        String js = String.format(
                "window.onAuraFitUpdateProgress && window.onAuraFitUpdateProgress(%d, '%s', %s, %s);",
                pct, safeMsg, done ? "true" : "false", error ? "true" : "false"
        );
        runOnUiThread(() -> webView.evaluateJavascript(js, null));
    }

    private boolean isAllowedApkUrl(String raw) {
        if (raw == null) return false;
        Uri u = Uri.parse(raw.trim());
        String host = u.getHost() == null ? "" : u.getHost().toLowerCase();
        return "https".equalsIgnoreCase(u.getScheme()) && (
                "github.com".equals(host)
                        || host.endsWith(".githubusercontent.com")
                        || "githubusercontent.com".equals(host)
        );
    }

    private void installApkFile(File apkFile) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {
            notifyUpdateJs(100, "Allow 'Install unknown apps' for AuraFit, then retry.", true, false);
            Intent permIntent = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName()));
            permIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(permIntent);
            return;
        }
        Uri contentUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", apkFile);
        Intent installIntent = new Intent(Intent.ACTION_VIEW);
        installIntent.setDataAndType(contentUri, "application/vnd.android.package-archive");
        installIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(installIntent);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_CHOOSER_REQ && filePathCallback != null) {
            Uri[] results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
        }
    }

    private class AuraFitBridge {
        @JavascriptInterface
        public String getAppVersion() {
            try {
                PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
                return info.versionName != null ? info.versionName : "2.2.0";
            } catch (Exception e) {
                return "2.2.0";
            }
        }

        @JavascriptInterface
        public long getAppVersionCode() {
            try {
                PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    return info.getLongVersionCode();
                }
                return info.versionCode;
            } catch (Exception e) {
                return 12L;
            }
        }

        @JavascriptInterface
        public String getDeviceAbi() {
            if (Build.SUPPORTED_ABIS != null && Build.SUPPORTED_ABIS.length > 0) {
                return Build.SUPPORTED_ABIS[0];
            }
            return "universal";
        }

        @JavascriptInterface
        public void downloadAndInstallUpdate(String apkUrl) {
            if (isDownloadingUpdate) {
                notifyUpdateJs(0, "Download already in progress...", false, false);
                return;
            }
            if (!isAllowedApkUrl(apkUrl)) {
                notifyUpdateJs(0, "Blocked untrusted update URL.", true, true);
                return;
            }
            isDownloadingUpdate = true;
            notifyUpdateJs(2, "Starting download...", false, false);

            new Thread(() -> {
                HttpURLConnection conn = null;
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
                        conn.setRequestProperty("User-Agent", "AuraFit-Android-Updater/2.2");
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
                    File dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
                    if (dir == null) {
                        dir = new File(getCacheDir(), "updates");
                    }
                    if (!dir.exists()) {
                        dir.mkdirs();
                    }
                    File outApk = new File(dir, "AuraFit-update.apk");

                    try (InputStream in = conn.getInputStream();
                         FileOutputStream out = new FileOutputStream(outApk)) {
                        byte[] buf = new byte[16384];
                        long downloaded = 0;
                        int lastPct = -1;
                        int read;
                        while ((read = in.read(buf)) != -1) {
                            out.write(buf, 0, read);
                            downloaded += read;
                            if (total > 0) {
                                int pct = (int) Math.min(99, (downloaded * 100L) / total);
                                if (pct != lastPct) {
                                    lastPct = pct;
                                    notifyUpdateJs(pct, "Downloading update: " + pct + "%", false, false);
                                }
                            } else {
                                notifyUpdateJs(50, "Downloading (" + (downloaded / 1024) + " KB)...", false, false);
                            }
                        }
                        out.flush();
                    }

                    notifyUpdateJs(100, "Download complete! Opening Android installer...", true, false);
                    runOnUiThread(() -> installApkFile(outApk));
                } catch (Exception e) {
                    notifyUpdateJs(0, "Update failed: " + e.getMessage(), true, true);
                } finally {
                    if (conn != null) conn.disconnect();
                    isDownloadingUpdate = false;
                }
            }).start();
        }

        @JavascriptInterface
        public String getSavedUrl() {
            return getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_SERVER_URL, "");
        }

        @JavascriptInterface
        public void connectServer(String rawUrl) {
            String normalized = normalizeServerUrl(rawUrl);
            if (normalized == null) {
                return;
            }
            getSharedPreferences(PREFS, MODE_PRIVATE)
                    .edit()
                    .putBoolean(KEY_SYNC_ENABLED, true)
                    .putString(KEY_SERVER_URL, rawUrl.trim())
                    .apply();
            runOnUiThread(() -> webView.loadUrl(normalized));
        }

        @JavascriptInterface
        public void launchOfflineMode() {
            getSharedPreferences(PREFS, MODE_PRIVATE)
                    .edit()
                    .putBoolean(KEY_SYNC_ENABLED, false)
                    .apply();
            runOnUiThread(() -> webView.loadUrl("file:///android_asset/www/index.html"));
        }

        @JavascriptInterface
        public void openServerSetup() {
            runOnUiThread(() -> loadConnectScreen(false));
        }
    }
}
