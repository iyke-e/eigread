package com.eigread.android.capability

enum class DeviceTier(val label: String, val tagline: String) {
    LITE(
        label = "Lite",
        tagline = "Fast offline OCR + zero-overhead System TTS (safe for <4 GB RAM)",
    ),
    BALANCED(
        label = "Balanced",
        tagline = "Fast offline OCR + Kokoro-82M INT8 voice + optional SmolVLM2 500M",
    ),
    PRO(
        label = "Pro",
        tagline = "Fast offline OCR + Kokoro-82M INT8 voice + optional Gemma 4 E2B vision",
    ),
}

enum class VisionModelChoice(val displayName: String, val approxSizeMb: Int) {
    NONE("Text-Only (No VLM)", 0),
    SMOLVLM2_500M("SmolVLM2 500M (LiteRT-LM)", 363),
    GEMMA4_E2B("Gemma 4 E2B (LiteRT-LM)", 2600),
}

data class HardwareSnapshot(
    val totalRamMb: Long,
    val availableRamMb: Long,
    val freeStorageMb: Long,
    val cpuCores: Int,
    val isLowRamDevice: Boolean = false,
)

data class AdaptiveProfile(
    val tier: DeviceTier,
    val captureMaxWidthPx: Int,
    val prefetchSentenceCount: Int,
    val inferenceThreads: Int,
    val allowKokoroInt8: Boolean,
    val recommendedVisionModel: VisionModelChoice,
    val reason: String,
)
