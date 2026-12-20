package com.aurafit.mobile;

import android.content.Intent;
import android.content.IntentSender;
import android.net.Uri;

import androidx.appcompat.app.AppCompatActivity;

import com.google.android.play.core.appupdate.AppUpdateInfo;
import com.google.android.play.core.appupdate.AppUpdateManager;
import com.google.android.play.core.appupdate.AppUpdateManagerFactory;
import com.google.android.play.core.appupdate.AppUpdateOptions;
import com.google.android.play.core.install.InstallStateUpdatedListener;
import com.google.android.play.core.install.model.AppUpdateType;
import com.google.android.play.core.install.model.InstallStatus;
import com.google.android.play.core.install.model.UpdateAvailability;

public final class FlavorUpdater {

    public interface ProgressCallback {
        void onProgress(int pct, String status, boolean done, boolean error);
    }

    private static final int PLAY_UPDATE_REQ = 2401;
    private static AppUpdateManager updateManager;
    private static InstallStateUpdatedListener stateListener;
    private static boolean lastMandatory = false;

    private FlavorUpdater() {}

    public static void startPlayUpdate(AppCompatActivity activity, boolean mandatory, ProgressCallback cb) {
        lastMandatory = mandatory;
        activity.runOnUiThread(() -> {
            try {
                if (updateManager == null) {
                    updateManager = AppUpdateManagerFactory.create(activity);
                }
                if (stateListener == null) {
                    stateListener = state -> {
                        if (state.installStatus() == InstallStatus.DOWNLOADING) {
                            long total = Math.max(1L, state.totalBytesToDownload());
                            int pct = (int) Math.min(99L, (state.bytesDownloaded() * 100L) / total);
                            cb.onProgress(pct, "Downloading Play Store update: " + pct + "%", false, false);
                        } else if (state.installStatus() == InstallStatus.DOWNLOADED) {
                            cb.onProgress(100, "Update ready — completing Google Play installation...", true, false);
                            updateManager.completeUpdate();
                        } else if (state.installStatus() == InstallStatus.FAILED) {
                            cb.onProgress(0, "Play update failed or cancelled.", true, true);
                        }
                    };
                    updateManager.registerListener(stateListener);
                }

                updateManager.getAppUpdateInfo()
                        .addOnSuccessListener(info -> handleUpdateInfo(activity, info, mandatory, cb))
                        .addOnFailureListener(err -> openPlayStoreListing(activity, cb));
            } catch (Exception e) {
                openPlayStoreListing(activity, cb);
            }
        });
    }

    private static void handleUpdateInfo(AppCompatActivity activity, AppUpdateInfo info, boolean mandatory, ProgressCallback cb) {
        int type = mandatory ? AppUpdateType.IMMEDIATE : AppUpdateType.FLEXIBLE;
        if (info.updateAvailability() == UpdateAvailability.UPDATE_AVAILABLE && info.isUpdateTypeAllowed(type)) {
            try {
                updateManager.startUpdateFlowForResult(
                        info,
                        activity,
                        AppUpdateOptions.newBuilder(type).build(),
                        PLAY_UPDATE_REQ
                );
                return;
            } catch (IntentSender.SendIntentException ignored) {
                // Fall through to Play listing
            }
        } else if (info.installStatus() == InstallStatus.DOWNLOADED) {
            updateManager.completeUpdate();
            return;
        }
        openPlayStoreListing(activity, cb);
    }

    private static void openPlayStoreListing(AppCompatActivity activity, ProgressCallback cb) {
        cb.onProgress(100, "Opening Google Play Store...", true, false);
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=" + activity.getPackageName())));
        } catch (Exception e) {
            try {
                activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=" + activity.getPackageName())));
            } catch (Exception ignored) {
                cb.onProgress(0, "Google Play Store app is unavailable on this device.", true, true);
            }
        }
    }

    public static void downloadAndInstallApk(AppCompatActivity activity, String apkUrl, String expectedSha256, ProgressCallback cb) {
        // Play Store flavor never sideloads APKs — always route to Play Store In-App Update flow
        startPlayUpdate(activity, false, cb);
    }

    public static void onResume(AppCompatActivity activity, ProgressCallback cb) {
        if (updateManager == null) return;
        updateManager.getAppUpdateInfo().addOnSuccessListener(info -> {
            if (info.installStatus() == InstallStatus.DOWNLOADED) {
                updateManager.completeUpdate();
            } else if (lastMandatory && info.updateAvailability() == UpdateAvailability.DEVELOPER_TRIGGERED_UPDATE_IN_PROGRESS) {
                try {
                    updateManager.startUpdateFlowForResult(
                            info,
                            activity,
                            AppUpdateOptions.newBuilder(AppUpdateType.IMMEDIATE).build(),
                            PLAY_UPDATE_REQ
                    );
                } catch (IntentSender.SendIntentException ignored) {}
            }
        });
    }

    public static void onDestroy(AppCompatActivity activity) {
        if (updateManager != null && stateListener != null) {
            updateManager.unregisterListener(stateListener);
            stateListener = null;
        }
    }
}
