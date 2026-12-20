# Keep AuraFit WebView @JavascriptInterface bridge intact under R8/ProGuard
-keepattributes *Annotation*
-keepclassmembers class com.aurafit.mobile.MainActivity$AuraFitBridge {
    @android.webkit.JavascriptInterface <methods>;
}
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class com.aurafit.mobile.FlavorUpdater { *; }

# Keep Google Play In-App Update classes when bundled in playStore flavor
-dontwarn com.google.android.play.core.**
-keep class com.google.android.play.core.** { *; }
