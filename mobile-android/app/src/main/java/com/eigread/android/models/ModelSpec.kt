package com.eigread.android.models

import com.eigread.android.capability.DeviceTier

enum class ModelId(
    val title: String,
    val subtitle: String,
    val folderName: String,
    val approxSizeMb: Int,
    val minTier: DeviceTier,
    val downloadUrl: String,
    val targetFileName: String,
) {
    KOKORO_STUDIO(
        title = "Kokoro v1.0 Studio Voice",
        subtitle = "Full FP32 human narrator — identical to Windows eigRead, zero metallic reverb (~334 MB)",
        folderName = "kokoro-v1-studio",
        approxSizeMb = 334,
        minTier = DeviceTier.BALANCED,
        downloadUrl = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2",
        targetFileName = "kokoro-multi-lang-v1_0.tar.bz2",
    ),
    SMOLVLM2_500M(
        title = "SmolVLM2 500M Vision",
        subtitle = "Fast offline chart & image narrator for 4–7 GB RAM phones (~363 MB)",
        folderName = "smolvlm2-500m",
        approxSizeMb = 363,
        minTier = DeviceTier.BALANCED,
        downloadUrl = "https://huggingface.co/litert-community/SmolVLM2-500M/resolve/main/SmolVLM2-500M.litertlm",
        targetFileName = "SmolVLM2-500M.litertlm",
    ),
    GEMMA4_E2B(
        title = "Gemma 4 E2B Multimodal",
        subtitle = "High-accuracy offline diagram & image vision for 8 GB+ RAM phones (~2.6 GB)",
        folderName = "gemma4-e2b",
        approxSizeMb = 2600,
        minTier = DeviceTier.PRO,
        downloadUrl = "https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/resolve/main/gemma-4-E2B-it.litertlm",
        targetFileName = "gemma-4-E2B-it.litertlm",
    ),
}

data class ModelDownloadState(
    val modelId: ModelId,
    val installed: Boolean,
    val downloading: Boolean = false,
    val progress: Float = 0f,
    val statusText: String = "",
    val error: String? = null,
)
