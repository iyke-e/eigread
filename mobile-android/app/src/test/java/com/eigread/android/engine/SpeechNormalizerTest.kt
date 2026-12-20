package com.eigread.android.engine

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SpeechNormalizerTest {

    @Test
    fun currencyPronunciationMatchesInvariants() {
        assertEquals(
            "He raised 2 million dollars in seed funding.",
            SpeechNormalizer.normalizeForSpeech("He raised \$2million in seed funding."),
        )
        assertEquals(
            "Worth 100,000,000 dollars today.",
            SpeechNormalizer.normalizeForSpeech("Worth \$100000000 today."),
        )
        assertEquals(
            "Costs 4 dollars and 99 cents only.",
            SpeechNormalizer.normalizeForSpeech("Costs \$4.99 only."),
        )
    }

    @Test
    fun yearsVsCurrencyAndUnits() {
        val y1 = SpeechNormalizer.normalizeForSpeech("Published in 1937.")
        assertTrue("Expected nineteen thirty-seven, got: [$y1]", y1.contains("nineteen thirty-seven"))
        val y2 = SpeechNormalizer.normalizeForSpeech("Popular in the 1980s.")
        assertTrue("Expected nineteen eighties, got: [$y2]", y2.contains("nineteen eighties"))

        val money = SpeechNormalizer.normalizeForSpeech("It cost \$1937.")
        assertFalse("Money misread as year: [$money]", money.contains("nineteen thirty-seven"))
        assertTrue("Expected dollars, got: [$money]", money.contains("dollars"))

        val weight = SpeechNormalizer.normalizeForSpeech("Weighed 1937 kg total.")
        assertFalse("Unit misread as year: [$weight]", weight.contains("nineteen thirty-seven"))
    }

    @Test
    fun bareDomainsAndPhoneNumbers() {
        assertTrue(SpeechNormalizer.normalizeForSpeech("Visit google.com today.").contains("google dot com"))
        assertTrue(SpeechNormalizer.normalizeForSpeech("Check \"google.com\" now.").contains("google dot com"))

        assertTrue(SpeechNormalizer.isPhoneNumberString("+234 803 555 1234"))
        val phone = SpeechNormalizer.normalizeForSpeech("Call +1 415 555 2671 tomorrow.")
        assertTrue(phone.contains("four one five"))
        assertFalse(phone.lowercase().contains("million"))
    }

    @Test
    fun mathChainsAndRanges() {
        assertEquals("8 times 8 times 8", SpeechNormalizer.normalizeForSpeech("8×8×8"))
        assertEquals("8 plus 8 plus 8", SpeechNormalizer.normalizeForSpeech("8+8+8"))
        assertEquals("200 to 500 megabytes", SpeechNormalizer.normalizeForSpeech("200–500 megabytes"))
    }
}
