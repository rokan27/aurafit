package com.aurafit.mobile;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.util.ArrayList;
import java.util.List;

public class MainActivity extends Activity {

    private static final String PREFS = "aurafit_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_OFFLINE_MODE = "offline_mode";
    private static final int FILE_CHOOSER_REQ = 1001;

    private WebView webView;
    private ValueCallback<Uri[]> filePathCallback;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        webView = new WebView(this);
        setContentView(webView);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setUserAgentString(settings.getUserAgentString() + " AuraFit-Android/2.0");
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        }

        webView.addJavascriptInterface(new AuraFitBridge(), "AuraFitNative");

        webView.setWebViewClient(new WebViewClient() {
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
                    if (!allowed.isEmpty()) {
                        request.grant(allowed.toArray(new String[0]));
                    } else {
                        request.deny();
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

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        boolean offlineMode = prefs.getBoolean(KEY_OFFLINE_MODE, false);
        String savedUrl = prefs.getString(KEY_SERVER_URL, "");
        if (offlineMode) {
            webView.loadUrl("file:///android_asset/www/index.html");
        } else if (savedUrl != null && !savedUrl.trim().isEmpty()) {
            String normalized = normalizeServerUrl(savedUrl);
            if (normalized != null) {
                webView.loadUrl(normalized);
            } else {
                loadConnectScreen(false);
            }
        } else {
            loadConnectScreen(false);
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

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_CHOOSER_REQ && filePathCallback != null) {
            Uri[] results = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    private class AuraFitBridge {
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
                    .putBoolean(KEY_OFFLINE_MODE, false)
                    .putString(KEY_SERVER_URL, rawUrl.trim())
                    .apply();
            runOnUiThread(() -> webView.loadUrl(normalized));
        }

        @JavascriptInterface
        public void launchOfflineMode() {
            getSharedPreferences(PREFS, MODE_PRIVATE)
                    .edit()
                    .putBoolean(KEY_OFFLINE_MODE, true)
                    .apply();
            runOnUiThread(() -> webView.loadUrl("file:///android_asset/www/index.html"));
        }

        @JavascriptInterface
        public void openServerSetup() {
            getSharedPreferences(PREFS, MODE_PRIVATE)
                    .edit()
                    .putBoolean(KEY_OFFLINE_MODE, false)
                    .apply();
            runOnUiThread(() -> loadConnectScreen(false));
        }
    }
}
