package com.eigread.android.engine

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Stateless Context-Specific Smart Layout Filters for Android screens:
 * - Isolates active Chat bubbles (strips headers, timestamps, phone numbers, input bar).
 * - Isolates open Email body (strips inbox metadata, reply/forward buttons).
 * - Strictly isolates central Book/PDF page so blank pages never read app toolbars.
 * - Excludes eigRead's own floating control pill coordinates.
 */
object LayoutAnalyzer {

    private val chatMetaExact = setOf(
        "today", "yesterday", "monday", "tuesday", "wednesday", "thursday", "friday",
        "saturday", "sunday", "online", "typing...", "typing", "recording audio...",
        "read", "delivered", "sent", "edited", "forwarded", "pinned", "chats", "unread",
        "all", "groups", "favorites", "favourites", "archived", "type a message", "message",
        "search", "new messages", "unread messages", "this message was deleted",
        "you deleted this message",
    )

    private val chatMetaPatterns = listOf(
        Regex("""^\d{1,2}:\d{2}(\s*[ap]\.?m\.?)?$""", RegexOption.IGNORE_CASE),
        Regex("""^last seen\b""", RegexOption.IGNORE_CASE),
        Regex("""^messages (and calls )?are end-to-end encrypted""", RegexOption.IGNORE_CASE),
        Regex("""^\d+\s+unread messages?$""", RegexOption.IGNORE_CASE),
        Regex("""^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$"""),
        Regex("""^[✓✔•·\s]+$"""),
    )

    private val trailingChatTimeRegex = Regex(
        """\s+\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?\s*[✓✔]*$""",
        RegexOption.IGNORE_CASE,
    )

    private val emailMetaExact = setOf(
        "compose", "new mail", "inbox", "starred", "snoozed", "sent", "drafts", "important",
        "all mail", "spam", "trash", "archive", "reply", "reply all", "forward", "delete",
        "unsubscribe", "to me", "to: me", "focused", "other", "search mail", "more", "less",
    )

    private val emailMetaPatterns = listOf(
        Regex("""^(to|cc|bcc):\s*(me|you|undisclosed)?$""", RegexOption.IGNORE_CASE),
        Regex("""^<?[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}>?$"""),
        Regex("""^\d+(\.\d+)?\s*(kb|mb|gb|bytes?)$""", RegexOption.IGNORE_CASE),
    )

    private val webChromeExact = setOf(
        "accept all", "reject all", "cookie settings", "manage cookies", "sign in", "log in",
        "sign up", "subscribe", "share", "follow", "advertisement", "sponsored", "menu",
        "home", "search", "skip to content", "back to top",
    )

    fun extractMainBodyLines(
        ocrLines: List<OCRLine>,
        context: ReadingContext = ReadingContext.GENERAL,
        excludePillRect: RelativeRect? = null,
    ): List<OCRLine> {
        if (ocrLines.isEmpty()) return emptyList()
        val visible = if (excludePillRect != null) {
            ocrLines.filterNot { excludePillRect.overlaps(it) }
        } else {
            ocrLines
        }

        return when (context) {
            ReadingContext.CHAT -> extractChatLines(visible)
            ReadingContext.EMAIL -> extractEmailLines(visible)
            ReadingContext.BOOK, ReadingContext.ARTICLE, ReadingContext.GENERAL ->
                extractDominantColumn(visible, context)
        }
    }

    fun joinLinesAsProse(
        bodyLines: List<OCRLine>,
        context: ReadingContext = ReadingContext.GENERAL,
    ): String {
        if (bodyLines.isEmpty()) return ""
        val heights = bodyLines.mapNotNull { if (it.height > 0) it.height else null }.sorted()
        val medianH = if (heights.isEmpty()) 24f else heights[heights.size / 2].toFloat()
        val gapThreshold = medianH * if (context == ReadingContext.CHAT) 0.85f else 1.15f

        val parts = mutableListOf<String>()
        var prev: OCRLine? = null
        for (ln in bodyLines) {
            val txt = ln.text.trim()
            if (txt.isEmpty()) continue
            if (prev == null) {
                parts.add(txt)
            } else {
                val vGap = ln.y - (prev.y + prev.height)
                val sideFlipped = context == ReadingContext.CHAT && abs(ln.relX1 - prev.relX1) > 0.14f
                val last = parts.last()
                when {
                    last.endsWith("-") && !last.endsWith(" -") && last.length > 2 -> {
                        parts[parts.lastIndex] = last.dropLast(1) + txt
                    }

                    sideFlipped || vGap > gapThreshold -> {
                        if (last.lastOrNull() !in setOf('.', '!', '?', ':', '"', '\'', '”', '’')) {
                            parts[parts.lastIndex] = "$last."
                        }
                        parts.add("\n\n$txt")
                    }

                    else -> parts.add(" $txt")
                }
            }
            prev = ln
        }
        return parts.joinToString("").trim()
    }

    fun isBlankOrWhitespace(
        ocrLines: List<OCRLine>,
        context: ReadingContext = ReadingContext.GENERAL,
        excludePillRect: RelativeRect? = null,
    ): Boolean {
        val body = extractMainBodyLines(ocrLines, context, excludePillRect)
        val minChars = if (context == ReadingContext.CHAT) 18 else 28
        val bodyChars = body.filter { it.norm.length >= 4 }.sumOf { it.norm.length }
        if (bodyChars >= minChars) return false
        if (context == ReadingContext.BOOK) return true
        return body.size <= 1 && bodyChars < 15
    }

    fun findSentenceY(
        sentenceText: String,
        ocrLines: List<OCRLine>,
        minY: Int = 0,
    ): Int? {
        if (ocrLines.isEmpty() || sentenceText.isBlank()) return null
        val normSentence = SentenceStitcher.normalizeKey(sentenceText)
        if (normSentence.length < 4) return null
        val sentWords = normSentence.split(" ").filter { it.length >= 3 }.toSet()
            .ifEmpty { normSentence.split(" ").toSet() }

        var bestY: Int? = null
        var bestScore = 0.0
        for (ln in ocrLines) {
            if (ln.y + ln.height < minY - 40) continue
            val score = if (ln.norm.length >= 8 && (ln.norm in normSentence || normSentence in ln.norm)) {
                1.0
            } else {
                val lineWords = ln.norm.split(" ").filter { it.length >= 3 }.toSet().ifEmpty { ln.words }
                if (lineWords.isNotEmpty()) {
                    val overlap = lineWords.count { it in sentWords }
                    val cov = overlap.toDouble() / lineWords.size
                    if (overlap >= 2 && cov >= 0.42) cov else 0.0
                } else {
                    0.0
                }
            }
            if (score > bestScore) {
                bestScore = score
                bestY = ln.y
                if (score >= 0.99) break
            }
        }
        return bestY
    }

    private fun extractChatLines(ocrLines: List<OCRLine>): List<OCRLine> {
        val cleaned = mutableListOf<OCRLine>()
        for (ln in ocrLines) {
            // Drop Android status/contact header and bottom message input bar
            if (ln.relY1 < 0.11f || ln.relY2 > 0.88f) continue
            val stripped = trailingChatTimeRegex.replace(ln.text, "").trim()
            if (isChatMetadata(stripped) || SentenceStitcher.isNoiseLine(stripped)) continue
            val norm = SentenceStitcher.normalizeKey(stripped)
            if (norm.isEmpty()) continue
            cleaned.add(
                ln.copy(
                    text = stripped,
                    norm = norm,
                    words = norm.split(" ").filter { it.length >= 2 }.toSet(),
                )
            )
        }
        return cleaned
    }

    private fun extractEmailLines(ocrLines: List<OCRLine>): List<OCRLine> {
        return ocrLines.filter { ln ->
            ln.relY1 >= 0.11f &&
                ln.relY2 <= 0.91f &&
                !isEmailMetadata(ln.text) &&
                !SentenceStitcher.isNoiseLine(ln.text)
        }
    }

    private fun extractDominantColumn(ocrLines: List<OCRLine>, context: ReadingContext): List<OCRLine> {
        val filtered = ocrLines.filter { ln ->
            if (SentenceStitcher.isNoiseLine(ln.text)) return@filter false
            if (context == ReadingContext.BOOK) {
                // Strictly exclude top/bottom viewer toolbars and side edges
                if (ln.relY1 < 0.095f || ln.relY2 > 0.915f) return@filter false
                if (ln.relX2 <= 0.10f || ln.relX1 >= 0.92f) return@filter false
            } else if (context == ReadingContext.ARTICLE && ln.text.trim().lowercase() in webChromeExact) {
                return@filter false
            } else {
                if (ln.relY1 < 0.07f || ln.relY2 > 0.93f) return@filter false
            }
            true
        }
        if (filtered.isEmpty()) return emptyList()

        val bins = FloatArray(20)
        for (ln in filtered) {
            val weight = ln.norm.length * if (ln.words.size >= 4) 1.8f else 0.5f
            val b1 = (ln.relX1 * 20).toInt().coerceIn(0, 19)
            val b2 = (ln.relX2 * 20).toInt().coerceIn(b1, 19)
            for (b in b1..b2) bins[b] += weight
        }

        val peakBin = bins.indices.maxByOrNull { bins[it] } ?: return filtered
        val peakVal = bins[peakBin]
        if (peakVal <= 0f) return filtered

        val thresh = peakVal * 0.22f
        var leftBin = peakBin
        while (leftBin > 0 && bins[leftBin - 1] >= thresh) leftBin--
        var rightBin = peakBin
        while (rightBin < 19 && bins[rightBin + 1] >= thresh) rightBin++

        val colX1 = max(0f, leftBin / 20f - 0.04f)
        val colX2 = min(1f, (rightBin + 1) / 20f + 0.04f)

        val body = filtered.filter { ln ->
            val inter = max(0f, min(ln.relX2, colX2) - max(ln.relX1, colX1))
            val lnW = max(0.001f, ln.relX2 - ln.relX1)
            (inter / lnW) >= 0.45f || (ln.relX1 >= colX1 && ln.relX2 <= colX2)
        }
        return body.ifEmpty { filtered }
    }

    private fun isChatMetadata(text: String): Boolean {
        val s = text.trim()
        val low = s.lowercase()
        if (s.length <= 1 || low in chatMetaExact) return true
        if (SpeechNormalizer.isPhoneNumberString(s)) return true
        if (chatMetaPatterns.any { it.matches(s) }) return true
        return s.all { it.isDigit() } && s.length <= 4
    }

    private fun isEmailMetadata(text: String): Boolean {
        val s = text.trim()
        val low = s.lowercase()
        if (s.length <= 1 || low in emailMetaExact) return true
        return emailMetaPatterns.any { it.matches(s) }
    }
}
