package com.eigread.android.tts

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.util.Log
import com.eigread.android.models.ModelId
import com.eigread.android.models.OfflineModelManager
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs

/**
 * 100% offline Kokoro-82M INT8 neural TTS powered by Sherpa-ONNX v1.13.8 (built-in espeak-ng)
 * + persistent universal 16-bit PCM AudioTrack with trimmed silence & human breath pauses.
 * Serializes ONNX synthesis via a Mutex so concurrent prefetch & UI actions never thrash CPU.
 */
class KokoroTtsEngine(
    private val modelManager: OfflineModelManager,
    private val threadCountProvider: () -> Int,
) : TtsEngine {

    override val engineName: String = "Kokoro v1.0 Studio (Offline)"
    override val supportsPrefetch: Boolean = true

    @Volatile
    var lastError: String? = null
        private set

    private val synthMutex = Mutex()
    private val stopped = AtomicBoolean(false)
    private val paused = AtomicBoolean(false)

    @Volatile
    private var offlineTts: OfflineTts? = null

    @Volatile
    private var audioTrack: AudioTrack? = null

    override fun isReady(): Boolean = modelManager.isInstalled(ModelId.KOKORO_STUDIO)

    override fun warmUp() {
        if (!isReady()) return
        ensureNativeEngine()
    }

    override suspend fun synthesizeSentence(
        text: String,
        speed: Float,
        speakerId: Int,
        pauseMs: Long,
    ): SynthesizedAudio? = withContext(Dispatchers.Default) {
        if (text.isBlank()) return@withContext SynthesizedAudio(ShortArray(0), 24000)
        synthMutex.withLock {
            lastError = null
            val engine = ensureNativeEngine() ?: return@withContext null
            val sid = speakerId.coerceIn(0, (engine.numSpeakers() - 1).coerceAtLeast(0))
            val clampedSpeed = speed.coerceIn(0.6f, 2.0f)

            val generated = try {
                engine.generate(text = text, sid = sid, speed = clampedSpeed)
            } catch (t: Throwable) {
                lastError = "Kokoro generate failed: ${t.message ?: t.javaClass.simpleName}"
                Log.e(TAG, lastError, t)
                return@withContext null
            }

            val rawSamples = generated.samples
            val sampleRate = generated.sampleRate
            if (rawSamples.isEmpty() || sampleRate <= 0) {
                lastError = "Kokoro returned empty audio"
                return@withContext null
            }

            val scaledPauseMs = (pauseMs / clampedSpeed.coerceIn(0.75f, 1.45f)).toLong().coerceAtLeast(0L)
            val trimmed = trimSilenceAndPadBreath(rawSamples, sampleRate, scaledPauseMs)
            val pcm16 = floatToCleanPcm16(trimmed)
            SynthesizedAudio(pcm16 = pcm16, sampleRate = sampleRate)
        }
    }

    override suspend fun playSynthesized(audio: SynthesizedAudio): Boolean = withContext(Dispatchers.Default) {
        stopped.set(false)
        if (audio.pcm16.isEmpty()) return@withContext true
        streamPcm16(audio.pcm16, audio.sampleRate)
    }

    override suspend fun speakSentence(
        text: String,
        speed: Float,
        speakerId: Int,
        pauseMs: Long,
    ): Boolean {
        stopped.set(false)
        paused.set(false)
        val synth = synthesizeSentence(text, speed, speakerId, pauseMs) ?: return false
        if (stopped.get()) return false
        return playSynthesized(synth)
    }

    override fun pause() {
        paused.set(true)
    }

    override fun resume() {
        paused.set(false)
    }

    override fun stop() {
        stopped.set(true)
        paused.set(false)
        runCatching {
            audioTrack?.pause()
            audioTrack?.flush()
        }
    }

    override fun close() {
        stop()
        runCatching { audioTrack?.release() }
        audioTrack = null
        runCatching { offlineTts?.release() }
        offlineTts = null
    }

    @Synchronized
    private fun ensureNativeEngine(): OfflineTts? {
        offlineTts?.let { return it }
        if (!isReady()) {
            lastError = "Kokoro model files not installed yet"
            return null
        }
        val dir = modelManager.modelDir(ModelId.KOKORO_STUDIO)

        return try {
            val lexiconFile = File(dir, "lexicon-us-english.txt")
            val kokoroCfg = OfflineTtsKokoroModelConfig(
                model = File(dir, "model.onnx").absolutePath,
                voices = File(dir, "voices.bin").absolutePath,
                tokens = File(dir, "tokens.txt").absolutePath,
                dataDir = File(dir, "espeak-ng-data").absolutePath,
                lexicon = if (lexiconFile.exists()) lexiconFile.absolutePath else "",
                lang = "en",
                lengthScale = 1.0f,
            )
            val modelCfg = OfflineTtsModelConfig(
                kokoro = kokoroCfg,
                numThreads = threadCountProvider().coerceIn(2, 4),
                debug = false,
                provider = "cpu",
            )
            val ttsCfg = OfflineTtsConfig(model = modelCfg)
            OfflineTts(assetManager = null, config = ttsCfg).also {
                offlineTts = it
                Log.i(TAG, "OfflineTts ready @ ${it.sampleRate()}Hz (${it.numSpeakers()} voices)")
            }
        } catch (t: Throwable) {
            lastError = "Kokoro init failed: ${t.message ?: t.javaClass.simpleName}"
            Log.e(TAG, lastError, t)
            null
        }
    }

    private fun trimSilenceAndPadBreath(
        samples: FloatArray,
        sampleRate: Int,
        pauseMs: Long,
        threshold: Float = 0.008f,
    ): FloatArray {
        var start = -1
        var end = -1
        for (i in samples.indices) {
            if (abs(samples[i]) > threshold) {
                if (start == -1) start = i
                end = i
            }
        }
        if (start == -1 || end < start) return samples

        val padLead = (sampleRate * 0.025f).toInt()
        val padTail = (sampleRate * 0.050f).toInt()
        val sIdx = (start - padLead).coerceAtLeast(0)
        val eIdx = (end + padTail).coerceAtMost(samples.size)
        val speechLen = (eIdx - sIdx).coerceAtLeast(0)
        val breathFrames = ((sampleRate * pauseMs) / 1000L).toInt().coerceAtLeast(0)

        val out = FloatArray(speechLen + breathFrames)
        System.arraycopy(samples, sIdx, out, 0, speechLen)
        return out
    }

    /**
     * Removes any DC offset and applies gentle -0.7 dB headroom normalization so mobile
     * speakers and earbuds sound crisp, warm, and completely free of clipping/boominess.
     */
    private fun floatToCleanPcm16(samples: FloatArray): ShortArray {
        if (samples.isEmpty()) return ShortArray(0)
        var sum = 0.0
        var peak = 0f
        for (s in samples) {
            sum += s
        }
        val mean = (sum / samples.size).toFloat()
        for (s in samples) {
            val a = abs(s - mean)
            if (a > peak) peak = a
        }
        val gain = if (peak > 0.92f) 0.92f / peak else 1.0f
        return ShortArray(samples.size) { i ->
            val v = ((samples[i] - mean) * gain).coerceIn(-1f, 1f)
            (v * 32767f).toInt().toShort()
        }
    }

    private suspend fun streamPcm16(pcm16: ShortArray, sampleRate: Int): Boolean {
        val track = ensureAudioTrack(sampleRate) ?: return false
        if (track.playState != AudioTrack.PLAYSTATE_PLAYING) {
            track.play()
        }
        val blockFrames = (sampleRate * 0.07f).toInt().coerceAtLeast(512)
        var pos = 0
        while (pos < pcm16.size) {
            if (stopped.get()) return false
            if (paused.get()) {
                delay(40)
                continue
            }
            val count = minOf(blockFrames, pcm16.size - pos)
            val written = track.write(pcm16, pos, count, AudioTrack.WRITE_BLOCKING)
            if (written < 0) {
                lastError = "AudioTrack write error ($written)"
                Log.e(TAG, lastError!!)
                return false
            }
            pos += count
        }
        return !stopped.get()
    }

    @Synchronized
    private fun ensureAudioTrack(sampleRate: Int): AudioTrack? {
        audioTrack?.let { if (it.sampleRate == sampleRate && it.state == AudioTrack.STATE_INITIALIZED) return it }
        runCatching { audioTrack?.release() }
        audioTrack = null

        val minBuf = AudioTrack.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        ).coerceAtLeast(sampleRate / 2)

        return try {
            AudioTrack.Builder()
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(sampleRate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build()
                )
                .setBufferSizeInBytes(minBuf * 2)
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
                .also {
                    if (it.state == AudioTrack.STATE_INITIALIZED) {
                        audioTrack = it
                    } else {
                        lastError = "AudioTrack failed to initialize @ ${sampleRate}Hz"
                        Log.e(TAG, lastError!!)
                        it.release()
                    }
                }
                .takeIf { it.state == AudioTrack.STATE_INITIALIZED }
        } catch (t: Throwable) {
            lastError = "AudioTrack error: ${t.message ?: t.javaClass.simpleName}"
            Log.e(TAG, lastError, t)
            null
        }
    }

    companion object {
        private const val TAG = "eigReadKokoro"
    }
}
