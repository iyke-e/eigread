package com.eigread.android.engine

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SentenceStitcherTest {

    @Test
    fun noiseLinesFiltered() {
        assertTrue(SentenceStitcher.isNoiseLine("OceanoPDF.com"))
        assertTrue(SentenceStitcher.isNoiseLine("42"))
        assertTrue(SentenceStitcher.isNoiseLine("Page 12 / 255"))
        assertFalse(SentenceStitcher.isNoiseLine("Compound interest rewards patience."))
    }

    @Test
    fun preservesCommasWhenSplitting() {
        val parts = SentenceStitcher.splitSentences(
            "In the 1950s, IBM built a hard drive, and it was huge. Today it fits in a pocket."
        )
        assertEquals(2, parts.size)
        assertTrue(parts[0].contains("IBM built a hard drive, and it was huge."))
    }

    @Test
    fun catchesOcrTyposInRepeatedSentences() {
        val seen = listOf(
            "Linear thinking is so much more intuitive than exponential thinking.",
            "Compound interest rewards patience over long time horizons.",
        )
        assertTrue(SentenceStitcher.isSentenceDuplicate(seen[0], seen))
        assertTrue(
            SentenceStitcher.isSentenceDuplicate(
                "Linear thinking is so much more intuitive than exponentlal thinking!",
                seen,
            )
        )
        assertFalse(
            SentenceStitcher.isSentenceDuplicate(
                "IBM made a 3.5 megabyte hard drive in the 1950s.",
                seen,
            )
        )
    }
}
