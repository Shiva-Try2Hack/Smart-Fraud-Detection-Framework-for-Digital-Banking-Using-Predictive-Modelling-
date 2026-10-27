package com.example.service

import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.hardware.display.DisplayManager
import android.os.Build
import android.view.Display
import java.io.File
import java.util.UUID

/**
 * Privacy-First Device and Telemetry Signal Collector for NEXUS Pay.
 *
 * Privacy Guarantees:
 * - device_id: Pseudorandom UUID generated per-install stored in SharedPreferences (NEVER hardware IMEI/MAC).
 * - Root / Emulator heuristics: Basic non-invasive checks (su binary paths, build tags, qemu flags).
 * - Remote-access packages: Scans ONLY explicit package names declared in <queries> manifest (NO QUERY_ALL_PACKAGES).
 * - Screen sharing detection: Detects active virtual or presentation displays via DisplayManager.
 *
 * Deployment Note:
 * In a real production Google Play deployment, local heuristic root/emulator checks
 * should be complemented by the Google Play Integrity API (standard verdict attestation token).
 */
object DeviceSignalCollector {

    private const val PREFS_NAME = "nexus_device_signals"
    private const val KEY_PSEUDO_DEVICE_ID = "pseudo_device_id"

    private val KNOWN_REMOTE_ACCESS_PACKAGES = listOf(
        "com.anydesk.anydeskandroid",
        "com.teamviewer.teamviewer.market.mobile",
        "com.teamviewer.host.market",
        "com.splashtop.remote.pad.v2",
        "com.zoho.assist",
        "com.ammyy.remote"
    )

    fun getOrCreateDeviceId(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        var deviceId = prefs.getString(KEY_PSEUDO_DEVICE_ID, null)
        if (deviceId.isNullOrBlank()) {
            deviceId = "DEV_" + UUID.randomUUID().toString().replace("-", "").take(16).uppercase()
            prefs.edit().putString(KEY_PSEUDO_DEVICE_ID, deviceId).apply()
        }
        return deviceId
    }

    fun isRootedOrEmulator(): Boolean {
        // 1. Emulator heuristics
        val isEmulator = (Build.FINGERPRINT.startsWith("generic")
                || Build.FINGERPRINT.startsWith("unknown")
                || Build.MODEL.contains("google_sdk")
                || Build.MODEL.contains("Emulator")
                || Build.MODEL.contains("Android SDK built for x86")
                || Build.MANUFACTURER.contains("Genymotion")
                || Build.BRAND.startsWith("generic") && Build.DEVICE.startsWith("generic")
                || "google_sdk" == Build.PRODUCT)

        if (isEmulator) return true

        // 2. Basic root binary check
        val suPaths = arrayOf(
            "/system/app/Superuser.apk",
            "/sbin/su",
            "/system/bin/su",
            "/system/xbin/su",
            "/data/local/xbin/su",
            "/data/local/bin/su",
            "/system/sd/xbin/su",
            "/system/bin/failsafe/su",
            "/data/local/su"
        )
        for (path in suPaths) {
            try {
                if (File(path).exists()) return true
            } catch (_: Exception) {}
        }

        return Build.TAGS != null && Build.TAGS.contains("test-keys")
    }

    fun isRemoteAccessAppDetected(context: Context): Boolean {
        val pm = context.packageManager
        for (pkg in KNOWN_REMOTE_ACCESS_PACKAGES) {
            try {
                pm.getPackageInfo(pkg, 0)
                return true
            } catch (_: PackageManager.NameNotFoundException) {
                // Not installed
            } catch (_: Exception) {}
        }
        return false
    }

    fun isScreenSharingActive(context: Context): Boolean {
        return try {
            val displayManager = context.getSystemService(Context.DISPLAY_SERVICE) as? DisplayManager ?: return false
            val displays = displayManager.displays
            // If more than 1 display or virtual display is registered, screen projection / mirror is active
            displays.any { it.displayId != Display.DEFAULT_DISPLAY }
        } catch (_: Exception) {
            false
        }
    }

    fun collectSignals(context: Context): Map<String, Any> {
        return mapOf(
            "device_id" to getOrCreateDeviceId(context),
            "is_new_device" to false,
            "is_rooted_or_emulator" to isRootedOrEmulator(),
            "remote_access_app_detected" to isRemoteAccessAppDetected(context),
            "sim_changed_recently" to false,
            "screen_sharing_active" to isScreenSharingActive(context),
            "call_in_progress" to false,
            "coarse_location" to "Bengaluru",
            "app_version" to "2.4.0",
            "session_age_seconds" to 120,
            "login_method" to "BIOMETRIC"
        )
    }
}
