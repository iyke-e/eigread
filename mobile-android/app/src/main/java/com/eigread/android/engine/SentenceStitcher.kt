package com.eigread.android.engine

import kotlin.math.max
import kotlin.math.min

/**
 * Clean sentence splitting, noise/watermark filtering, and per-sentence deduplication
 * across the last 45 read sentences (never using a one-way overlap gate).
 */
object SentenceStitcher {

    private val noisePatterns = listOf(
        Regex("""^(https?://|www\.)\S+$""", RegexOption.IGNORE_CASE),
        Regex("""^[a-z0-9-]+\.(com|org|net|io|pdf|edu|gov)$""", RegexOption.IGNORE_CASE),
        Regex("""^(page\s*)?\d{1,5}(\s*/\s*\d{1,5})?$""", RegexOption.IGNORE_CASE),
    )

    private val nonAlnumRegex = Regex("""[^a-z0-9]+""")
    private val multiSpaceRegex = Regex("""\s+""")
    private val sentenceBoundaryRegex = Regex("""(?<=[.!?])\s+(?=[A-Z0-9"'(\[])""")
    private val semicolonSplitRegex = Regex("""(?<=[;:])\s+""")

    fun normalizeKey(text: String): String {
        return nonAlnumRegex.replace(text.lowercase(), " ").trim()
    }

    fun isNoiseLine(text: String): Boolean {
        val s = text.trim()
        if (s.length < 2) return true
        return noisePatterns.any { it.matches(s) }
    }

    fun splitSentences(text: String): List<String> {
        val cleaned = multiSpaceRegex.replace(text, " ").trim()
        if (cleaned.isEmpty()) return emptyList()

        val result = mutableListOf<String>()
        for (raw in sentenceBoundaryRegex.split(cleaned)) {
            val part = raw.trim()
            if (part.isEmpty() || isNoiseLine(part)) continue
            if (part.length > 380) {
                var buf = ""
                for (sub in semicolonSplitRegex.split(part)) {
                    if (buf.length + sub.length + 1 <= 320) {
                        buf = "$buf $sub".trim()
                    } else {
                        if (buf.isNotEmpty()) result.add(buf)
                        buf = sub
                    }
                }
                if (buf.isNotEmpty()) result.add(buf)
            } else {
                result.add(part)
            }
        }
        return result
    }

    fun isSentenceDuplicate(candidate: String, recentSentences: List<String>): Boolean {
        val normCand = normalizeKey(candidate)
        if (normCand.length < 4) return true

        val candWords = normCand.split(" ").filter { it.length >= 3 }.toSet()
        val recent = recentSentences.takeLast(45)
        val joinedRecent = recent.joinToString(" ") { normalizeKey(it) }
        if (normCand.length >= 14 && normCand in joinedRecent) return true

        for (prev in recent) {
            val normPrev = normalizeKey(prev)
            if (normPrev.isEmpty()) continue
            if (normCand == normPrev) return true
            if (normCand.length >= 14 && (normCand in normPrev || normPrev in normCand)) return true

            if (candWords.size >= 4) {
                val prevWords = normPrev.split(" ").filter { it.length >= 3 }.toSet()
                if (prevWords.isNotEmpty()) {
                    val overlap = candWords.count { it in prevWords }
                    if (overlap.toDouble() / candWords.size >= 0.72) return true
                }
            }

            if (similarityRatio(normCand, normPrev) >= 0.78) return true
        }
        return false
    }

    private fun similarityRatio(a: String, b: String): Double {
        val maxLen = max(a.length, b.length)
        if (maxLen == 0) return 1.0
        val dist = levenshtein(a, b)
        return 1.0 - (dist.toDouble() / maxLen)
    }

    private fun levenshtein(a: String, b: String): Int {
        if (a == b) return 0
        if (a.isEmpty()) return b.length
        if (b.isEmpty()) return a.length

        var prev = IntArray(b.length + 1) { it }
        var curr = IntArray(b.length + 1)
        for (i in 1..a.length) {
            curr[0] = i
            for (j in 1..b.length) {
                val cost = if (a[i - 1] == b[j - 1]) 0 else 1
                curr[j] = min(min(curr[j - 1] + 1, prev[j] + 1), prev[j - 1] + cost)
            }
            val tmp = prev
            prev = curr
            curr = tmp
        }
        return prev[b.length]
    }
}
