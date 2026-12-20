package com.eigread.android

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionConfig
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import com.eigread.android.models.ModelId
import com.eigread.android.scroll.EigReadAccessibilityService
import com.eigread.android.service.FloatingReaderService
import com.eigread.android.ui.HomeScreen
import com.eigread.android.ui.theme.EigReadTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {

    private var hasOverlayPermission by mutableStateOf(false)
    private var voiceTestStatus by mutableStateOf("")

    private val projectionLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK && result.data != null) {
            val svcIntent = Intent(this, FloatingReaderService::class.java).apply {
                putExtra(FloatingReaderService.EXTRA_RESULT_CODE, result.resultCode)
                putExtra(FloatingReaderService.EXTRA_RESULT_DATA, result.data)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(svcIntent)
            } else {
                startService(svcIntent)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as EigReadApp
        hasOverlayPermission = Settings.canDrawOverlays(this)

        setContent {
            EigReadTheme {
                val profile by app.currentProfile.collectAsState()
                val config by app.currentConfig.collectAsState()
                val readerState by app.sessionController.state.collectAsState()
                val modelStates by app.modelManager.states.collectAsState()
                val accessibilityConnected by EigReadAccessibilityService.connected.collectAsState()

                HomeScreen(
                    profile = profile,
                    config = config,
                    readerState = readerState,
                    modelStates = modelStates,
                    voiceTestStatus = voiceTestStatus,
                    hasOverlayPermission = hasOverlayPermission,
                    hasAccessibilityPermission = accessibilityConnected,
                    onRequestOverlayPermission = { openOverlaySettings() },
                    onRequestAccessibilityPermission = {
                        startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                    },
                    onStartFloatingReader = { requestScreenCaptureAndStart() },
                    onStopFloatingReader = {
                        startService(
                            Intent(this, FloatingReaderService::class.java).apply {
                                action = FloatingReaderService.ACTION_STOP
                            }
                        )
                    },
                    onSpeedDelta = { delta ->
                        lifecycleScope.launch {
                            app.preferences.updateSpeed(config.ttsSpeed + delta)
                        }
                    },
                    onSpeakerSelect = { speakerId ->
                        lifecycleScope.launch {
                            app.preferences.updateKokoroSpeaker(speakerId)
                        }
                    },
                    onTestVoice = {
                        lifecycleScope.launch {
                            voiceTestStatus = "Speaking via ${app.ttsRouter.engineName}..."
                            val ok = app.ttsRouter.speakSentence(
                                text = "Hi, I am eigRead speaking completely offline with Kokoro.",
                                speed = config.ttsSpeed,
                                speakerId = config.kokoroSpeakerId,
                                pauseMs = 200L,
                            )
                            voiceTestStatus = if (ok) {
                                "Ready (${app.ttsRouter.engineName})"
                            } else {
                                app.ttsRouter.lastError ?: "Voice test failed (${app.ttsRouter.engineName})"
                            }
                        }
                    },
                    onAutoScrollToggle = { enabled ->
                        lifecycleScope.launch { app.preferences.updateAutoScroll(enabled) }
                    },
                    onTierSelect = { tier ->
                        lifecycleScope.launch { app.preferences.updateTierOverride(tier) }
                    },
                    onDownloadModel = { modelId ->
                        lifecycleScope.launch {
                            val ok = app.modelManager.download(modelId)
                            if (ok && modelId == ModelId.KOKORO_STUDIO) {
                                withContext(Dispatchers.Default) {
                                    app.ttsRouter.warmUp()
                                }
                            }
                        }
                    },
                    onDeleteModel = { modelId ->
                        if (modelId == ModelId.KOKORO_STUDIO) {
                            app.ttsRouter.close()
                        }
                        app.modelManager.deleteModel(modelId)
                    },
                )
            }
        }
    }

    override fun onResume() {
        super.onResume()
        hasOverlayPermission = Settings.canDrawOverlays(this)
    }

    private fun openOverlaySettings() {
        val intent = Intent(
            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
            Uri.parse("package:$packageName"),
        )
        startActivity(intent)
    }

    private fun requestScreenCaptureAndStart() {
        val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val captureIntent = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            mpm.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
        } else {
            mpm.createScreenCaptureIntent()
        }
        projectionLauncher.launch(captureIntent)
    }
}
