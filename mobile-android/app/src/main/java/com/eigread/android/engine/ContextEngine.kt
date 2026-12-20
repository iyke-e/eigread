package com.eigread.android.engine

/**
 * Fast (<1 ms) Android context classifier matching eigRead desktop semantics:
 * identifies Chat, Email, Book/PDF, Article, or General from foreground package + OCR cues.
 */
object ContextEngine {

    private val chatPackages = setOf(
        "com.whatsapp",
        "com.whatsapp.w4b",
        "org.telegram.messenger",
        "org.telegram.plus",
        "com.slack",
        "com.discord",
        "org.thoughtcrime.securesms",
        "com.facebook.orca",
        "com.microsoft.teams",
        "com.google.android.apps.messaging",
    )

    private val emailPackages = setOf(
        "com.google.android.gm",
        "com.microsoft.office.outlook",
        "ch.protonmail.android",
        "com.yahoo.mobile.client.android.mail",
        "com.fsck.k9",
        "net.thunderbird.android",
    )

    private val bookPackages = setOf(
        "com.adobe.reader",
        "com.amazon.kindle",
        "com.google.android.apps.books",
        "org.readera",
        "com.faultexception.reader",
        "com.flyersoft.moonreader",
        "com.flyersoft.moonreaderp",
        "com.xodo.pdf.reader",
        "com.foxit.mobile.pdf.lite",
        "com.wps.moffice_eng",
    )

    private val browserPackages = setOf(
        "com.android.chrome",
        "com.brave.browser",
        "org.mozilla.firefox",
        "com.microsoft.emmx",
        "com.opera.browser",
        "com.sec.android.app.sbrowser",
        "com.vivaldi.browser",
    )

    private val timeChipRegex = Regex("""^\d{1,2}:\d{2}(\s*[ap]m)?$""", RegexOption.IGNORE_CASE)

    fun detect(
        packageName: String,
        ocrTexts: List<String> = emptyList(),
        override: String = "auto",
    ): ReadingContext {
        ReadingContext.fromOverride(override)?.let { return it }

        val pkg = packageName.trim().lowercase()
        if (pkg in chatPackages) return ReadingContext.CHAT
        if (pkg in emailPackages) return ReadingContext.EMAIL
        if (pkg in bookPackages || pkg.contains("pdf") || pkg.contains("ebook")) {
            return ReadingContext.BOOK
        }

        if (ocrTexts.isNotEmpty()) {
            val lower = ocrTexts.take(50).map { it.trim().lowercase() }.filter { it.isNotEmpty() }
            val joined = lower.joinToString(" | ")

            val emailHits = listOf("inbox", "reply", "forward", "compose", "unsubscribe", "sent")
                .count { joined.contains(it) }
            if (emailHits >= 2) return ReadingContext.EMAIL

            val timeChips = lower.count { timeChipRegex.matches(it) }
            val hasChatCue = listOf("type a message", "message", "online", "last seen", "today", "yesterday")
                .any { joined.contains(it) }
            if (timeChips >= 3 && hasChatCue) return ReadingContext.CHAT
        }

        if (pkg in browserPackages) return ReadingContext.ARTICLE
        return ReadingContext.GENERAL
    }
}
