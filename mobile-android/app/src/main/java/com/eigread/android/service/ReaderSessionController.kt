package com.eigread.android.service

import com.eigread.android.capability.AdaptiveProfile
import com.eigread.android.capture.ScreenCaptureManager
import com.eigread.android.config.ReaderConfig
import com.eigread.android.engine.ContextEngine
import com.eigread.android.engine.LayoutAnalyzer
import com.eigread.android.engine.OCRLine
import com.eigread.android.engine.ReadingContext
import com.eigread.android.engine.RelativeRect
import com.eigread.android.engine.SentenceStitcher
import com.eigread.android.engine.SpeechNormalizer
import com.eigread.android.ocr.MlKitOcrEngine
import com.eigread.android.scroll.EigReadAccessibilityService
import com.eigread.android.tts.SynthesizedAudio
import com.eigread.android.tts.TtsEngine
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentHashMap

private data class CachedAudio(
    val audio: SynthesizedAudio,
    val speakerId: Int,
    val speed: Float,
)

/**
 * Continuous Zero-Break Flow Controller for eigRead Android:
 * - Captures via cached OnImageAvailableListener -> ML Kit offline OCR -> Context layout filters
 *   (excluding eigRead's own floating pill coordinates).
 * - Prefetches upcoming Kokoro sentences in the background (matching device tier prefetch count)
 *   for unbroken speech between sentences, while retaining 2 prior sentences for instant Skip Back.
 * - Holds unfinished bottom-edge sentences until scrolling completes them (zero skipped text).
 */
class ReaderSessionController(
    private val captureManager: ScreenCaptureManager,
    private val ocrEngine: MlKitOcrEngine,
    private val ttsEngine: TtsEngine,
    private val configProvider: () -> ReaderConfig,
    private val profileProvider: () -> AdaptiveProfile,
    private val pillRectProvider: () -> RelativeRect?,
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var runJob: Job? = null

    private val _state = MutableStateFlow(ReaderState())
    val state: StateFlow<ReaderState> = _state.asStateFlow()

    private val sentences = mutableListOf<Pair<String, Long>>()
    private val seenSentences = mutableListOf<String>()
    private val audioCache = ConcurrentHashMap<Int, CachedAudio>()
    private var deferredTail: Pair<String, Long>? = null

    @Volatile
    private var currentIdx = 0

    @Volatile
    private var paused = false

    @Volatile
    private var skipDelta = 0

    @Volatile
    private var lastScrollTs = 0L

    fun setOverlayRunning(running: Boolean) {
        _state.value = _state.value.copy(
            overlayRunning = running,
            activeVoiceEngine = ttsEngine.engineName,
        )
    }

    fun startReading() {
        stopReading()
        paused = false
        skipDelta = 0
        currentIdx = 0
        sentences.clear()
        seenSentences.clear()
        audioCache.clear()
        deferredTail = null
        runJob = scope.launch { runLoop() }
    }

    fun togglePause() {
        val st = _state.value.status
        if (st == ReaderStatus.READING) {
            paused = true
            ttsEngine.pause()
            _state.value = _state.value.copy(status = ReaderStatus.PAUSED)
        } else if (st == ReaderStatus.PAUSED) {
            paused = false
            ttsEngine.resume()
            _state.value = _state.value.copy(status = ReaderStatus.READING)
        } else if (st == ReaderStatus.IDLE || st == ReaderStatus.ERROR) {
            startReading()
        }
    }

    fun skip(delta: Int) {
        if (_state.value.status == ReaderStatus.READING || _state.value.status == ReaderStatus.PAUSED) {
            skipDelta += delta
            ttsEngine.stop()
        }
    }

    fun stopReading() {
        paused = false
        ttsEngine.stop()
        runJob?.cancel()
        runJob = null
        audioCache.clear()
        _state.value = _state.value.copy(
            status = ReaderStatus.IDLE,
            statusNote = "",
            error = "",
        )
    }

    private suspend fun runLoop() {
        var prefetchJob: Job? = null
        try {
            if (!captureManager.isActive) {
                _state.value = _state.value.copy(
                    status = ReaderStatus.ERROR,
                    error = "Screen capture is not active. Open eigRead and tap Start Floating eigRead.",
                )
                return
            }

            _state.value = _state.value.copy(
                status = ReaderStatus.ANALYZING,
                activeVoiceEngine = ttsEngine.engineName,
                statusNote = "Scanning screen...",
                error = "",
            )

            var bodyLines = scanCurrentScreenIntoBuffer()
            if (sentences.isEmpty()) {
                val advanced = advancePastBlankPages()
                if (advanced != null) bodyLines = advanced
            }

            if (sentences.isEmpty() && !flushDeferredTail()) {
                _state.value = _state.value.copy(
                    status = ReaderStatus.ERROR,
                    statusNote = "",
                    error = "No readable text found on screen.",
                )
                return
            }

            currentIdx = 0
            var consecutiveTtsErrors = 0
            _state.value = _state.value.copy(
                status = ReaderStatus.READING,
                statusNote = "",
                pageCount = 1,
            )

            if (ttsEngine.supportsPrefetch) {
                prefetchJob = scope.launch { prefetchWorker() }
            }

            while (scope.isActive) {
                if (skipDelta != 0) {
                    val d = skipDelta
                    skipDelta = 0
                    currentIdx = (currentIdx + d).coerceIn(0, sentences.size)
                    continue
                }

                if (currentIdx >= sentences.size) {
                    if (!configProvider().autoScroll) {
                        if (flushDeferredTail()) continue
                        break
                    }
                    val freshLines = advancePastBlankPages()
                    if (freshLines == null) {
                        if (flushDeferredTail()) continue
                        break
                    }
                    bodyLines = freshLines
                    _state.value = _state.value.copy(
                        status = ReaderStatus.READING,
                        pageCount = _state.value.pageCount + 1,
                    )
                    continue
                }

                while (paused && scope.isActive) {
                    delay(50)
                }

                val idx = currentIdx
                val (rawSentence, pauseMs) = sentences[idx]
                val cfg = configProvider()
                val ctx = _state.value.context

                maybeTeleprompterScroll(rawSentence, bodyLines, cfg, ctx)

                _state.value = _state.value.copy(
                    status = if (paused) ReaderStatus.PAUSED else ReaderStatus.READING,
                    currentSentence = rawSentence,
                    sentenceIndex = idx,
                    totalSentences = sentences.size,
                    activeVoiceEngine = ttsEngine.engineName,
                )

                val finished = speakCurrentSentence(idx, rawSentence, pauseMs, cfg, ctx)
                if (paused || skipDelta != 0) continue

                if (finished) {
                    consecutiveTtsErrors = 0
                    currentIdx++
                } else {
                    consecutiveTtsErrors++
                    if (consecutiveTtsErrors >= 2) {
                        _state.value = _state.value.copy(
                            status = ReaderStatus.ERROR,
                            error = "Voice synthesis failed (${ttsEngine.engineName}).",
                        )
                        return
                    }
                    delay(120)
                }
            }

            _state.value = _state.value.copy(status = ReaderStatus.IDLE, statusNote = "")
        } catch (_: CancellationException) {
            _state.value = _state.value.copy(status = ReaderStatus.IDLE, statusNote = "")
        } catch (exc: Exception) {
            _state.value = _state.value.copy(
                status = ReaderStatus.ERROR,
                error = exc.message ?: "Unexpected reader error",
                statusNote = "",
            )
        } finally {
            prefetchJob?.cancel()
            audioCache.clear()
        }
    }

    private suspend fun prefetchWorker() {
        while (scope.isActive) {
            val cfg = configProvider()
            val window = profileProvider().prefetchSentenceCount.coerceIn(1, 4)
            val start = currentIdx
            val end = minOf(start + window, sentences.size)
            var nextToSynth: Int? = null

            for (k in start until end) {
                val cached = audioCache[k]
                if (cached == null || cached.speakerId != cfg.kokoroSpeakerId || cached.speed != cfg.ttsSpeed) {
                    nextToSynth = k
                    break
                }
            }

            if (nextToSynth == null) {
                delay(40)
                continue
            }

            val (raw, pauseMs) = sentences.getOrNull(nextToSynth) ?: continue
            val spoken = SpeechNormalizer.normalizeForSpeech(raw, context = _state.value.context)
            val audio = if (spoken.isNotBlank()) {
                ttsEngine.synthesizeSentence(
                    text = spoken,
                    speed = cfg.ttsSpeed,
                    speakerId = cfg.kokoroSpeakerId,
                    pauseMs = pauseMs,
                )
            } else {
                SynthesizedAudio(ShortArray(0), 24000)
            }

            if (audio != null) {
                audioCache[nextToSynth] = CachedAudio(audio, cfg.kokoroSpeakerId, cfg.ttsSpeed)
                // Retain 2 previous sentences for instant Skip Back, evict older ones to save RAM
                audioCache.keys.filter { it < currentIdx - 2 }.forEach { audioCache.remove(it) }
            } else {
                delay(150)
            }
        }
    }

    private suspend fun speakCurrentSentence(
        idx: Int,
        rawSentence: String,
        pauseMs: Long,
        cfg: ReaderConfig,
        ctx: ReadingContext,
    ): Boolean {
        if (ttsEngine.supportsPrefetch) {
            val cached = waitForCachedAudio(idx, cfg)
            if (paused || skipDelta != 0) return false
            if (cached != null) {
                return ttsEngine.playSynthesized(cached.audio)
            }
        }
        val spoken = SpeechNormalizer.normalizeForSpeech(rawSentence, context = ctx)
        if (spoken.isBlank()) return true
        return ttsEngine.speakSentence(
            text = spoken,
            speed = cfg.ttsSpeed,
            speakerId = cfg.kokoroSpeakerId,
            pauseMs = pauseMs,
        )
    }

    private suspend fun waitForCachedAudio(idx: Int, cfg: ReaderConfig): CachedAudio? {
        val deadline = System.currentTimeMillis() + 12_000L
        while (scope.isActive && !paused && skipDelta == 0 && System.currentTimeMillis() < deadline) {
            val cached = audioCache[idx]
            if (cached != null && cached.speakerId == cfg.kokoroSpeakerId && cached.speed == cfg.ttsSpeed) {
                return cached
            }
            delay(35)
        }
        return null
    }

    private fun maybeTeleprompterScroll(
        rawSentence: String,
        bodyLines: List<OCRLine>,
        cfg: ReaderConfig,
        ctx: ReadingContext,
    ) {
        if (!cfg.autoScroll || bodyLines.isEmpty()) return
        val sentY = LayoutAnalyzer.findSentenceY(rawSentence, bodyLines) ?: return
        val screenH = profileProvider().captureMaxWidthPx * 16 / 9
        val now = System.currentTimeMillis()
        if (sentY > (screenH * 0.56f) && (now - lastScrollTs) > 1500L) {
            if (EigReadAccessibilityService.instance?.gentleMicroScrollDown(ctx) == true) {
                lastScrollTs = now
            }
        }
    }

    private suspend fun scanCurrentScreenIntoBuffer(afterGeneration: Long = 0L): List<OCRLine> {
        val frame = captureManager.captureFrame(afterGeneration = afterGeneration, waitMs = 550L)
            ?: return emptyList()
        val ocrLines = try {
            ocrEngine.scanLines(frame)
        } finally {
            frame.recycle()
        }

        val pkg = EigReadAccessibilityService.foregroundPackage.value
        val ctx = ContextEngine.detect(
            packageName = pkg,
            ocrTexts = ocrLines.map { it.text },
            override = configProvider().readingMode,
        )
        _state.value = _state.value.copy(context = ctx, activePackage = pkg)

        val pillRect = pillRectProvider()
        if (LayoutAnalyzer.isBlankOrWhitespace(ocrLines, ctx, pillRect)) {
            return emptyList()
        }

        val body = LayoutAnalyzer.extractMainBodyLines(ocrLines, ctx, pillRect)
        ingestBodyLines(body, ctx)
        return body
    }

    private suspend fun advancePastBlankPages(): List<OCRLine>? {
        val accessibility = EigReadAccessibilityService.instance ?: return null
        val ctx = _state.value.context
        val maxHops = if (ctx == ReadingContext.BOOK) 25 else 10

        try {
            for (hop in 0 until maxHops) {
                if (hop >= 1) {
                    _state.value = _state.value.copy(
                        status = ReaderStatus.ANALYZING,
                        statusNote = "Scrolling to next section (${hop + 1})...",
                    )
                }
                val genBeforeScroll = captureManager.currentGeneration()
                val scrolled = if (hop == 0) {
                    accessibility.gentleMicroScrollDown(ctx)
                } else {
                    accessibility.advancePageScrollDown(ctx)
                }
                if (!scrolled) return null
                lastScrollTs = System.currentTimeMillis()
                delay(420)

                val beforeCount = sentences.size
                val body = scanCurrentScreenIntoBuffer(afterGeneration = genBeforeScroll)
                if (sentences.size > beforeCount) {
                    return body
                }
            }
            return null
        } finally {
            _state.value = _state.value.copy(statusNote = "")
        }
    }

    private fun ingestBodyLines(body: List<OCRLine>, context: ReadingContext) {
        val prose = LayoutAnalyzer.joinLinesAsProse(body, context)
        if (prose.length < 12) return

        val seenSnapshot = seenSentences.toList()
        val newChunks = mutableListOf<Pair<String, Long>>()
        for (para in prose.split(Regex("""\n\s*\n"""))) {
            val paraSentences = SentenceStitcher.splitSentences(para)
                .map { it.replace(Regex("""\s+"""), " ").trim() }
                .filter { it.isNotEmpty() && !SentenceStitcher.isNoiseLine(it) }
                .filter { seenSnapshot.isEmpty() || !SentenceStitcher.isSentenceDuplicate(it, seenSnapshot) }

            paraSentences.forEachIndexed { idx, s ->
                seenSentences.add(s)
                val pauseMs = when {
                    idx == paraSentences.lastIndex -> PARAGRAPH_PAUSE_MS
                    s.lastOrNull() in setOf('.', '!', '?', '"', '\'', '”', '’') -> SENTENCE_PAUSE_MS
                    else -> CLAUSE_PAUSE_MS
                }
                newChunks.add(Pair(s, pauseMs))
            }
        }

        // Hold an unfinished bottom-edge sentence until the next scroll completes it
        if (
            configProvider().autoScroll &&
            newChunks.size >= 2 &&
            body.isNotEmpty() &&
            body.last().relY2 >= 0.85f &&
            newChunks.last().first.lastOrNull() !in setOf('.', '!', '?', ':', '"', '\'', '”', '’')
        ) {
            val tail = newChunks.removeAt(newChunks.lastIndex)
            if (seenSentences.lastOrNull() == tail.first) {
                seenSentences.removeAt(seenSentences.lastIndex)
            }
            deferredTail = tail
        } else {
            deferredTail = null
        }

        sentences.addAll(newChunks)
    }

    private fun flushDeferredTail(): Boolean {
        val tail = deferredTail ?: return false
        deferredTail = null
        if (SentenceStitcher.isSentenceDuplicate(tail.first, seenSentences)) return false
        seenSentences.add(tail.first)
        sentences.add(tail)
        return true
    }

    companion object {
        const val SENTENCE_PAUSE_MS = 420L
        const val PARAGRAPH_PAUSE_MS = 880L
        const val CLAUSE_PAUSE_MS = 220L
    }
}
