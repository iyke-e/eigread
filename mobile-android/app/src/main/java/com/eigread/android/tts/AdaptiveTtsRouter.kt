package com.eigread.android.tts

import com.eigread.android.capability.AdaptiveProfile

/**
 * Routes speech to Kokoro-82M INT8 when the device's adaptive tier allows it and weights are
 * installed; otherwise falls back transparently to zero-download offline Android System TTS.
 */
class AdaptiveTtsRouter(
    private val kokoro: KokoroTtsEngine,
    private val systemTts: SystemTtsEngine,
    private val profileProvider: () -> AdaptiveProfile,
    private val preferKokoroProvider: () -> Boolean,
) : TtsEngine {

    private fun activeEngine(): TtsEngine {
        val profile = profileProvider()
        return if (profile.allowKokoroInt8 && preferKokoroProvider() && kokoro.isReady()) {
            kokoro
        } else {
            systemTts
        }
    }

    val lastError: String?
        get() = kokoro.lastError

    override val engineName: String
        get() = activeEngine().engineName

    override val supportsPrefetch: Boolean
        get() = activeEngine().supportsPrefetch

    override fun isReady(): Boolean = activeEngine().isReady()

    override fun warmUp() {
        systemTts.warmUp()
        if (profileProvider().allowKokoroInt8 && kokoro.isReady()) {
            kokoro.warmUp()
        }
    }

    override suspend fun synthesizeSentence(
        text: String,
        speed: Float,
        speakerId: Int,
        pauseMs: Long,
    ): SynthesizedAudio? = activeEngine().synthesizeSentence(text, speed, speakerId, pauseMs)

    override suspend fun playSynthesized(audio: SynthesizedAudio): Boolean =
        activeEngine().playSynthesized(audio)

    override suspend fun speakSentence(
        text: String,
        speed: Float,
        speakerId: Int,
        pauseMs: Long,
    ): Boolean = activeEngine().speakSentence(text, speed, speakerId, pauseMs)

    override fun pause() {
        kokoro.pause()
        systemTts.pause()
    }

    override fun resume() {
        kokoro.resume()
        systemTts.resume()
    }

    override fun stop() {
        kokoro.stop()
        systemTts.stop()
    }

    override fun close() {
        kokoro.close()
        systemTts.close()
    }
}
