package com.eigread.android.engine

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LayoutAnalyzerTest {

    private fun line(
        text: String,
        x1: Float,
        x2: Float,
        y1: Float,
        y2: Float,
        yPx: Int = 300,
    ): OCRLine {
        val norm = SentenceStitcher.normalizeKey(text)
        return OCRLine(
            text = text,
            norm = norm,
            words = norm.split(" ").filter { it.length >= 2 }.toSet(),
            x = (x1 * 1000).toInt(),
            y = yPx,
            width = ((x2 - x1) * 1000).toInt().coerceAtLeast(10),
            height = 28,
            relX1 = x1,
            relX2 = x2,
            relY1 = y1,
            relY2 = y2,
        )
    }

    @Test
    fun blankBookPageNeverReadsViewerToolbars() {
        val chrome = listOf(
            line("All tools Edit Convert", 0.05f, 0.80f, 0.05f, 0.08f, yPx = 60),
            line("Page 62 of 255", 0.35f, 0.65f, 0.94f, 0.97f, yPx = 1800),
        )
        assertTrue(LayoutAnalyzer.extractMainBodyLines(chrome, ReadingContext.BOOK).isEmpty())
        assertTrue(LayoutAnalyzer.isBlankOrWhitespace(chrome, ReadingContext.BOOK))
    }

    @Test
    fun excludesFloatingPillCoordinates() {
        val lines = listOf(
            line("eigRead Paused", 0.05f, 0.35f, 0.14f, 0.20f, yPx = 220),
            line("Real book sentence that should be narrated cleanly.", 0.12f, 0.88f, 0.40f, 0.45f, yPx = 640),
        )
        val pill = RelativeRect(0.03f, 0.12f, 0.40f, 0.22f)
        val body = LayoutAnalyzer.extractMainBodyLines(lines, ReadingContext.BOOK, excludePillRect = pill)
        assertEquals(1, body.size)
        assertFalse(body[0].text.contains("eigRead"))
    }

    @Test
    fun chatStripsTimestampsAndPhoneNumbers() {
        val lines = listOf(
            line("+234 803 555 1234", 0.15f, 0.70f, 0.06f, 0.09f, yPx = 80),
            line("Today", 0.45f, 0.55f, 0.15f, 0.18f, yPx = 190),
            line("Are we still meeting at noon? 10:42 AM", 0.12f, 0.75f, 0.25f, 0.29f, yPx = 320),
            line("Yes I am on my way now 10:45 AM", 0.35f, 0.88f, 0.35f, 0.39f, yPx = 450),
        )
        val body = LayoutAnalyzer.extractMainBodyLines(lines, ReadingContext.CHAT)
        assertEquals(listOf("Are we still meeting at noon?", "Yes I am on my way now"), body.map { it.text })
    }
}
