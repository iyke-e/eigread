package com.eigread.android.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.eigread.android.capability.AdaptiveProfile
import com.eigread.android.capability.DeviceTier
import com.eigread.android.config.ReaderConfig
import com.eigread.android.models.ModelDownloadState
import com.eigread.android.models.ModelId
import com.eigread.android.service.ReaderState
import com.eigread.android.ui.theme.GoldAccent
import com.eigread.android.ui.theme.IvoryText
import com.eigread.android.ui.theme.LavenderAccent
import com.eigread.android.ui.theme.MutedText
import com.eigread.android.ui.theme.ObsidianBg
import com.eigread.android.ui.theme.ObsidianBorder
import com.eigread.android.ui.theme.ObsidianCard

// Exact speaker IDs for kokoro-multi-lang-v1_0 (full FP32 studio model, matching Windows)
private val KOKORO_VOICES = listOf(
    3 to "Heart (US F)",
    2 to "Bella (US F)",
    7 to "Nova (US F)",
    9 to "Sarah (US F)",
    10 to "Sky (US F)",
    11 to "Adam (US M)",
    16 to "Michael (US M)",
    21 to "Emma (UK F)",
    26 to "George (UK M)",
)

@Composable
fun HomeScreen(
    profile: AdaptiveProfile,
    config: ReaderConfig,
    readerState: ReaderState,
    modelStates: Map<ModelId, ModelDownloadState>,
    voiceTestStatus: String,
    hasOverlayPermission: Boolean,
    hasAccessibilityPermission: Boolean,
    onRequestOverlayPermission: () -> Unit,
    onRequestAccessibilityPermission: () -> Unit,
    onStartFloatingReader: () -> Unit,
    onStopFloatingReader: () -> Unit,
    onSpeedDelta: (Float) -> Unit,
    onSpeakerSelect: (Int) -> Unit,
    onTestVoice: () -> Unit,
    onAutoScrollToggle: (Boolean) -> Unit,
    onTierSelect: (DeviceTier?) -> Unit,
    onDownloadModel: (ModelId) -> Unit,
    onDeleteModel: (ModelId) -> Unit,
) {
    val kokoroState = modelStates[ModelId.KOKORO_STUDIO] ?: ModelDownloadState(ModelId.KOKORO_STUDIO, installed = false)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(ObsidianBg)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp, vertical = 20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        HeaderSection()

        FloatingControlCard(
            overlayRunning = readerState.overlayRunning,
            activeVoice = if (kokoroState.installed && profile.allowKokoroInt8) {
                "Kokoro v1.0 Studio (Natural Human Voice)"
            } else {
                readerState.activeVoiceEngine
            },
            currentSentence = readerState.currentSentence,
            errorText = readerState.error,
            hasOverlayPermission = hasOverlayPermission,
            hasAccessibilityPermission = hasAccessibilityPermission,
            onRequestOverlayPermission = onRequestOverlayPermission,
            onRequestAccessibilityPermission = onRequestAccessibilityPermission,
            onStartFloatingReader = onStartFloatingReader,
            onStopFloatingReader = onStopFloatingReader,
        )

        NaturalVoiceCard(
            kokoroState = kokoroState,
            selectedSpeakerId = config.kokoroSpeakerId,
            allowKokoro = profile.allowKokoroInt8,
            voiceTestStatus = voiceTestStatus,
            onDownloadKokoro = { onDownloadModel(ModelId.KOKORO_STUDIO) },
            onDeleteKokoro = { onDeleteModel(ModelId.KOKORO_STUDIO) },
            onSpeakerSelect = onSpeakerSelect,
            onTestVoice = onTestVoice,
        )

        QuickSettingsCard(
            config = config,
            onSpeedDelta = onSpeedDelta,
            onAutoScrollToggle = onAutoScrollToggle,
        )

        AdaptiveHardwareCard(
            profile = profile,
            selectedOverride = config.tierOverride,
            onTierSelect = onTierSelect,
        )

        OptionalVisionModelsCard(
            profile = profile,
            modelStates = modelStates,
            onDownloadModel = onDownloadModel,
            onDeleteModel = onDeleteModel,
        )

        Spacer(modifier = Modifier.height(24.dp))
    }
}

@Composable
private fun HeaderSection() {
    Column {
        Text(
            text = "eigRead",
            color = IvoryText,
            fontSize = 28.sp,
            fontWeight = FontWeight.Bold,
        )
        Text(
            text = "100% offline AI screen narrator · Adaptive for your phone",
            color = MutedText,
            fontSize = 13.sp,
        )
    }
}

@Composable
private fun FloatingControlCard(
    overlayRunning: Boolean,
    activeVoice: String,
    currentSentence: String,
    errorText: String,
    hasOverlayPermission: Boolean,
    hasAccessibilityPermission: Boolean,
    onRequestOverlayPermission: () -> Unit,
    onRequestAccessibilityPermission: () -> Unit,
    onStartFloatingReader: () -> Unit,
    onStopFloatingReader: () -> Unit,
) {
    GlassCard {
        Text("Floating Narrator", color = IvoryText, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        Text("Active Voice: $activeVoice", color = LavenderAccent, fontSize = 12.sp)
        Text(
            text = "Drag the floating pill anywhere over your book, chat, email, or article and tap ▶ to narrate seamlessly.",
            color = MutedText,
            fontSize = 12.sp,
        )

        if (!hasOverlayPermission) {
            OutlinedButton(onClick = onRequestOverlayPermission, modifier = Modifier.fillMaxWidth()) {
                Text("1. Allow Floating Pill Over Apps")
            }
        }
        if (!hasAccessibilityPermission) {
            OutlinedButton(onClick = onRequestAccessibilityPermission, modifier = Modifier.fillMaxWidth()) {
                Text("2. Enable Smooth Auto-Scroll Service")
            }
        }

        if (overlayRunning) {
            Button(
                onClick = onStopFloatingReader,
                colors = ButtonDefaults.buttonColors(containerColor = GoldAccent, contentColor = ObsidianBg),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Stop Floating eigRead", fontWeight = FontWeight.SemiBold)
            }
        } else {
            Button(
                onClick = onStartFloatingReader,
                enabled = hasOverlayPermission,
                colors = ButtonDefaults.buttonColors(containerColor = LavenderAccent, contentColor = ObsidianBg),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Start Floating eigRead", fontWeight = FontWeight.SemiBold)
            }
        }

        if (errorText.isNotBlank()) {
            Text(text = errorText, color = GoldAccent, fontSize = 12.sp)
        }

        if (currentSentence.isNotBlank()) {
            Text(
                text = "“$currentSentence”",
                color = MutedText,
                fontSize = 12.sp,
                maxLines = 2,
            )
        }
    }
}

@Composable
private fun NaturalVoiceCard(
    kokoroState: ModelDownloadState,
    selectedSpeakerId: Int,
    allowKokoro: Boolean,
    voiceTestStatus: String,
    onDownloadKokoro: () -> Unit,
    onDeleteKokoro: () -> Unit,
    onSpeakerSelect: (Int) -> Unit,
    onTestVoice: () -> Unit,
) {
    GlassCard {
        Text("Natural Human Voice (Kokoro v1.0 Studio)", color = GoldAccent, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        Text(
            text = if (kokoroState.installed) {
                "Studio FP32 voice installed offline (zero metallic reverb). Pick your narrator below."
            } else {
                "Download Kokoro v1.0 Studio FP32 once (~334 MB) for the exact warm human voice from Windows — zero INT8 metallic reverb, 100% offline forever."
            },
            color = MutedText,
            fontSize = 12.sp,
        )

        if (kokoroState.downloading) {
            Text(
                text = kokoroState.statusText.ifBlank { "Downloading Kokoro v1.0 Studio..." },
                color = LavenderAccent,
                fontSize = 12.sp,
            )
            LinearProgressIndicator(
                progress = { kokoroState.progress },
                modifier = Modifier.fillMaxWidth(),
                color = LavenderAccent,
            )
        } else if (kokoroState.installed) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                KOKORO_VOICES.forEach { (id, label) ->
                    FilterChip(
                        selected = selectedSpeakerId == id,
                        onClick = { onSpeakerSelect(id) },
                        label = { Text(label) },
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = onTestVoice,
                    colors = ButtonDefaults.buttonColors(containerColor = LavenderAccent, contentColor = ObsidianBg),
                ) {
                    Text("Test Voice", fontWeight = FontWeight.SemiBold)
                }
                OutlinedButton(onClick = onDeleteKokoro) {
                    Text("Remove (334 MB)")
                }
            }
        } else {
            Button(
                onClick = onDownloadKokoro,
                enabled = allowKokoro,
                colors = ButtonDefaults.buttonColors(containerColor = GoldAccent, contentColor = ObsidianBg),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    if (allowKokoro) "Download Kokoro v1.0 Studio (~334 MB)" else "Switch Tier to Balanced/Pro for Kokoro",
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }

        if (voiceTestStatus.isNotBlank()) {
            Text(text = voiceTestStatus, color = LavenderAccent, fontSize = 12.sp)
        }

        kokoroState.error?.let { err ->
            Text(text = err, color = GoldAccent, fontSize = 11.sp)
        }
    }
}

@Composable
private fun AdaptiveHardwareCard(
    profile: AdaptiveProfile,
    selectedOverride: DeviceTier?,
    onTierSelect: (DeviceTier?) -> Unit,
) {
    GlassCard {
        Text(
            text = "Adaptive Tier: ${profile.tier.label}",
            color = IvoryText,
            fontWeight = FontWeight.SemiBold,
            fontSize = 16.sp,
        )
        Text(text = profile.reason, color = IvoryText, fontSize = 13.sp)
        Text(
            text = "${profile.captureMaxWidthPx}px capture · ${profile.prefetchSentenceCount}x prefetch · ${profile.inferenceThreads} threads · ${profile.recommendedVisionModel.displayName}",
            color = MutedText,
            fontSize = 12.sp,
        )

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FilterChip(
                selected = selectedOverride == null,
                onClick = { onTierSelect(null) },
                label = { Text("Auto") },
            )
            DeviceTier.entries.forEach { tier ->
                FilterChip(
                    selected = selectedOverride == tier,
                    onClick = { onTierSelect(tier) },
                    label = { Text(tier.label) },
                )
            }
        }
    }
}

@Composable
private fun QuickSettingsCard(
    config: ReaderConfig,
    onSpeedDelta: (Float) -> Unit,
    onAutoScrollToggle: (Boolean) -> Unit,
) {
    GlassCard {
        Text("Reading Flow", color = IvoryText, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("Speed: ${String.format("%.2fx", config.ttsSpeed)}", color = IvoryText)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { onSpeedDelta(-0.05f) }) { Text("−") }
                OutlinedButton(onClick = { onSpeedDelta(0.05f) }) { Text("+") }
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column {
                Text("Gentle Auto-Scroll", color = IvoryText)
                Text("Smooth teleprompter swipe while reading", color = MutedText, fontSize = 12.sp)
            }
            Switch(checked = config.autoScroll, onCheckedChange = onAutoScrollToggle)
        }
    }
}

@Composable
private fun OptionalVisionModelsCard(
    profile: AdaptiveProfile,
    modelStates: Map<ModelId, ModelDownloadState>,
    onDownloadModel: (ModelId) -> Unit,
    onDeleteModel: (ModelId) -> Unit,
) {
    val visionModels = listOf(ModelId.SMOLVLM2_500M, ModelId.GEMMA4_E2B)
    GlassCard {
        Text("Optional Offline Vision AI", color = IvoryText, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
        Text(
            text = "Only models matched to your ${profile.tier.label} tier are recommended.",
            color = MutedText,
            fontSize = 12.sp,
        )

        visionModels.forEach { id ->
            val st = modelStates[id] ?: ModelDownloadState(id, installed = false)
            val recommended = profile.tier.ordinal >= id.minTier.ordinal
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = if (recommended) "${id.title} ★" else id.title,
                            color = if (recommended) IvoryText else MutedText,
                            fontWeight = FontWeight.Medium,
                            fontSize = 14.sp,
                        )
                        Text(text = id.subtitle, color = MutedText, fontSize = 11.sp)
                    }
                    if (st.installed) {
                        OutlinedButton(onClick = { onDeleteModel(id) }) { Text("Remove") }
                    } else if (!st.downloading) {
                        OutlinedButton(onClick = { onDownloadModel(id) }, enabled = recommended) {
                            Text(if (recommended) "Get" else "Heavy")
                        }
                    }
                }
                if (st.downloading) {
                    LinearProgressIndicator(
                        progress = { st.progress },
                        modifier = Modifier.fillMaxWidth(),
                        color = LavenderAccent,
                    )
                }
                st.error?.let { err ->
                    Text(text = err, color = GoldAccent, fontSize = 11.sp)
                }
            }
        }
    }
}

@Composable
private fun GlassCard(content: @Composable () -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        colors = CardDefaults.cardColors(containerColor = ObsidianCard),
        border = BorderStroke(1.dp, ObsidianBorder),
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            content()
        }
    }
}
