package com.eigread.android

import android.app.Application
import android.content.ComponentCallbacks2
import com.eigread.android.capability.AdaptiveProfile
import com.eigread.android.capability.DeviceCapabilityDetector
import com.eigread.android.capability.HardwareSnapshot
import com.eigread.android.capture.ScreenCaptureManager
import com.eigread.android.config.ReaderConfig
import com.eigread.android.config.ReaderPreferences
import com.eigread.android.engine.RelativeRect
import com.eigread.android.models.OfflineModelManager
import com.eigread.android.ocr.MlKitOcrEngine
import com.eigread.android.service.ReaderSessionController
import com.eigread.android.tts.AdaptiveTtsRouter
import com.eigread.android.tts.KokoroTtsEngine
import com.eigread.android.tts.SystemTtsEngine
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class EigReadApp : Application() {

    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    lateinit var preferences: ReaderPreferences
        private set
    lateinit var modelManager: OfflineModelManager
        private set
    lateinit var captureManager: ScreenCaptureManager
        private set
    lateinit var ocrEngine: MlKitOcrEngine
        private set
    lateinit var ttsRouter: AdaptiveTtsRouter
        private set
    lateinit var sessionController: ReaderSessionController
        private set

    lateinit var hardwareSnapshot: HardwareSnapshot
        private set

    private val _currentConfig = MutableStateFlow(ReaderConfig())
    val currentConfig: StateFlow<ReaderConfig> = _currentConfig.asStateFlow()

    private val _currentProfile = MutableStateFlow(
        DeviceCapabilityDetector.classify(HardwareSnapshot(4096, 2048, 4096, 4))
    )
    val currentProfile: StateFlow<AdaptiveProfile> = _currentProfile.asStateFlow()

    @Volatile
    var floatingPillRect: RelativeRect? = null

    override fun onCreate() {
        super.onCreate()
        preferences = ReaderPreferences(this)
        modelManager = OfflineModelManager(this)
        captureManager = ScreenCaptureManager(this)
        ocrEngine = MlKitOcrEngine()

        hardwareSnapshot = DeviceCapabilityDetector.inspect(this)
        _currentProfile.value = DeviceCapabilityDetector.classify(hardwareSnapshot)

        val systemTts = SystemTtsEngine(this)
        val kokoroTts = KokoroTtsEngine(
            modelManager = modelManager,
            threadCountProvider = { _currentProfile.value.inferenceThreads },
        )
        ttsRouter = AdaptiveTtsRouter(
            kokoro = kokoroTts,
            systemTts = systemTts,
            profileProvider = { _currentProfile.value },
            preferKokoroProvider = { _currentConfig.value.preferKokoro },
        )
        sessionController = ReaderSessionController(
            captureManager = captureManager,
            ocrEngine = ocrEngine,
            ttsEngine = ttsRouter,
            configProvider = { _currentConfig.value },
            profileProvider = { _currentProfile.value },
            pillRectProvider = { floatingPillRect },
        )

        appScope.launch {
            preferences.configFlow.collect { cfg ->
                _currentConfig.value = cfg
                _currentProfile.value = DeviceCapabilityDetector.classify(
                    snapshot = hardwareSnapshot,
                    overrideTier = cfg.tierOverride,
                )
            }
        }
        appScope.launch {
            ttsRouter.warmUp()
        }
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        @Suppress("DEPRECATION")
        if (level >= ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) {
            _currentProfile.value = DeviceCapabilityDetector.stepDownOnMemoryPressure(_currentProfile.value)
        }
    }
}
