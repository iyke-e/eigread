package com.eigread.android.capability

import android.app.ActivityManager
import android.content.Context
import android.os.StatFs

/**
 * Inspects phone RAM, free storage, and CPU cores to pick the safest offline AI tier
 * automatically so budget devices stay responsive and never OOM.
 */
object DeviceCapabilityDetector {

    private const val MB = 1024L * 1024L

    fun inspect(context: Context): HardwareSnapshot {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        am.getMemoryInfo(memInfo)

        val stat = StatFs(context.filesDir.absolutePath)
        val freeStorageMb = stat.availableBytes / MB

        return HardwareSnapshot(
            totalRamMb = memInfo.totalMem / MB,
            availableRamMb = memInfo.availMem / MB,
            freeStorageMb = freeStorageMb,
            cpuCores = Runtime.getRuntime().availableProcessors().coerceAtLeast(2),
            isLowRamDevice = am.isLowRamDevice,
        )
    }

    fun classify(
        snapshot: HardwareSnapshot,
        overrideTier: DeviceTier? = null,
    ): AdaptiveProfile {
        val detectedTier = overrideTier ?: detectTier(snapshot)
        val reason = if (overrideTier != null) {
            "Manual override (${overrideTier.label})"
        } else {
            buildReason(snapshot, detectedTier)
        }
        return profileFor(detectedTier, snapshot.cpuCores, reason)
    }

    /**
     * Gracefully step down one tier if Android reports memory pressure via onTrimMemory().
     */
    fun stepDownOnMemoryPressure(current: AdaptiveProfile): AdaptiveProfile {
        val nextTier = when (current.tier) {
            DeviceTier.PRO -> DeviceTier.BALANCED
            DeviceTier.BALANCED -> DeviceTier.LITE
            DeviceTier.LITE -> DeviceTier.LITE
        }
        return profileFor(
            tier = nextTier,
            cpuCores = current.inferenceThreads,
            reason = "Stepped down automatically due to low memory",
        )
    }

    private fun detectTier(s: HardwareSnapshot): DeviceTier {
        if (s.isLowRamDevice || s.totalRamMb < 3_600L || s.freeStorageMb < 900L) {
            return DeviceTier.LITE
        }
        if (s.totalRamMb >= 7_400L && s.freeStorageMb >= 4_000L && s.cpuCores >= 6) {
            return DeviceTier.PRO
        }
        return DeviceTier.BALANCED
    }

    private fun profileFor(tier: DeviceTier, cpuCores: Int, reason: String): AdaptiveProfile {
        return when (tier) {
            DeviceTier.LITE -> AdaptiveProfile(
                tier = DeviceTier.LITE,
                captureMaxWidthPx = 720,
                prefetchSentenceCount = 1,
                inferenceThreads = cpuCores.coerceIn(1, 2),
                allowKokoroInt8 = false,
                recommendedVisionModel = VisionModelChoice.NONE,
                reason = reason,
            )

            DeviceTier.BALANCED -> AdaptiveProfile(
                tier = DeviceTier.BALANCED,
                captureMaxWidthPx = 900,
                prefetchSentenceCount = 2,
                inferenceThreads = (cpuCores / 2).coerceIn(2, 4),
                allowKokoroInt8 = true,
                recommendedVisionModel = VisionModelChoice.SMOLVLM2_500M,
                reason = reason,
            )

            DeviceTier.PRO -> AdaptiveProfile(
                tier = DeviceTier.PRO,
                captureMaxWidthPx = 1080,
                prefetchSentenceCount = 4,
                inferenceThreads = (cpuCores / 2).coerceIn(4, 6),
                allowKokoroInt8 = true,
                recommendedVisionModel = VisionModelChoice.GEMMA4_E2B,
                reason = reason,
            )
        }
    }

    private fun buildReason(s: HardwareSnapshot, tier: DeviceTier): String {
        val ramGb = String.format("%.1f GB", s.totalRamMb / 1024.0)
        val storageGb = String.format("%.1f GB", s.freeStorageMb / 1024.0)
        return "Auto-selected ${tier.label}: $ramGb RAM · $storageGb free · ${s.cpuCores} cores"
    }
}
