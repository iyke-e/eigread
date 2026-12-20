package com.eigread.android.engine

import org.junit.Assert.assertEquals
import org.junit.Test

class ContextEngineTest {

    @Test
    fun detectsKnownAndroidApps() {
        assertEquals(ReadingContext.CHAT, ContextEngine.detect("com.whatsapp"))
        assertEquals(ReadingContext.EMAIL, ContextEngine.detect("com.google.android.gm"))
        assertEquals(ReadingContext.BOOK, ContextEngine.detect("com.amazon.kindle"))
        assertEquals(ReadingContext.ARTICLE, ContextEngine.detect("com.brave.browser"))
    }

    @Test
    fun manualOverrideTakesPrecedence() {
        assertEquals(
            ReadingContext.BOOK,
            ContextEngine.detect("com.whatsapp", override = "book"),
        )
    }
}
