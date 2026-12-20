package com.eigread.android.tts

import android.content.Context
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import java.util.Locale
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Zero-download, 100% offline Android System TTS engine.
 * Used automatically on Lite (<4 GB RAM) devices or before Kokoro-82M INT8 is downloaded.
 */
class SystemTtsEngine(context: Context) : TtsEngine {

    override val engineName: String = "System Offline Voice"

    private val ready = AtomicBoolean(false)
    private val stopped = AtomicBoolean(false)
    private val paused = AtomicBoolean(false)

    @Volatile
    private var activeCompletion: CompletableDeferred<Boolean>? = null

    private val tts: TextToSpeech = TextToSpeech(context.applicationContext) { status ->
        if (status == TextToSpeech.SUCCESS) {
            tts.language = Locale.US
            ready.set(true)
        }
    }

    init {
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) = Unit

            override fun onDone(utteranceId: String?) {
                activeCompletion?.complete(true)
            }

            @Deprecated("Deprecated in Android API")
            @Suppress("OVERRIDE_DEPRECATION")
            override fun onError(utteranceId: String?) {
                activeCompletion?.complete(false)
            }

            override fun onStop(utteranceId: String?, interrupted: Boolean) {
                activeCompletion?.complete(false)
            }
        })
    }

    override fun isReady(): Boolean = ready.get()

    override fun warmUp() {
        // Trigger lazy initialization in constructor
        ready.get()
    }

    override suspend fun speakSentence(
        text: String,
        speed: Float,
        speakerId: Int,
        pauseMs: Long,
    ): Boolean {
        if (text.isBlank()) return true
        stopped.set(false)
        while (paused.get() && !stopped.get()) {
            delay(50)
        }
        if (stopped.get()) return false

        // Wait briefly for first-boot TTS init
        var waited = 0
        while (!ready.get() && waited < 2000 && !stopped.get()) {
            delay(50)
            waited += 50
        }
        if (!ready.get() || stopped.get()) return false

        val deferred = CompletableDeferred<Boolean>()
        activeCompletion = deferred

        tts.setSpeechRate(speed.coerceIn(0.6f, 2.0f))
        val id = UUID.randomUUID().toString()
        val params = Bundle().apply {
            putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, id)
        }
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, id)

        val finished = deferred.await()
        activeCompletion = null

        if (!finished || stopped.get()) return false

        // Speed-scaled natural human breath pause after full stops / paragraphs
        val scaledPause = (pauseMs / speed.coerceIn(0.75f, 1.45f)).toLong().coerceAtLeast(0L)
        var elapsed = 0L
        while (elapsed < scaledPause && !stopped.get()) {
            val step = minOf(40L, scaledPause - elapsed)
            delay(step)
            if (!paused.get()) elapsed += step
        }
        return !stopped.get()
    }

    override fun pause() {
        paused.set(true)
        tts.stop()
        activeCompletion?.complete(false)
    }

    override fun resume() {
        paused.set(false)
    }

    override fun stop() {
        stopped.set(true)
        paused.set(false)
        tts.stop()
        activeCompletion?.complete(false)
    }

    override fun close() {
        stop()
        runCatching { tts.shutdown() }
    }
}
