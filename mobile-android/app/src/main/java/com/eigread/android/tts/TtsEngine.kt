package com.eigread.android.tts

data class SynthesizedAudio(
    val pcm16: ShortArray,
    val sampleRate: Int,
)

/**
 * Clean abstraction for offline TTS engines (Kokoro-82M INT8 via Sherpa-ONNX or Android System TTS).
 * Supports split synthesize + play so ReaderSessionController can prefetch upcoming sentences
 * in the background with zero pause between sentences.
 */
interface TtsEngine {
    val engineName: String
    val supportsPrefetch: Boolean
        get() = false

    fun isReady(): Boolean
    fun warmUp()

    suspend fun synthesizeSentence(
        text: String,
        speed: Float = 1.05f,
        speakerId: Int = 0,
        pauseMs: Long = 420L,
    ): SynthesizedAudio? = null

    suspend fun playSynthesized(audio: SynthesizedAudio): Boolean = false

    suspend fun speakSentence(
        text: String,
        speed: Float = 1.05f,
        speakerId: Int = 0,
        pauseMs: Long = 420L,
    ): Boolean

    fun pause()
    fun resume()
    fun stop()
    fun close()
}
