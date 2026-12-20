package com.eigread.android.engine

enum class ReadingContext(val wireName: String, val label: String) {
    CHAT("chat", "Chat"),
    EMAIL("email", "Email"),
    BOOK("book", "Book / PDF"),
    ARTICLE("article", "Article"),
    GENERAL("general", "General");

    companion object {
        fun fromOverride(override: String): ReadingContext? {
            return entries.firstOrNull { it.wireName.equals(override.trim(), ignoreCase = true) }
        }
    }
}
