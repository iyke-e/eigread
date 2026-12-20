package com.eigread.android.service

import com.eigread.android.engine.ReadingContext

enum class ReaderStatus {
    IDLE,
    ANALYZING,
    READING,
    PAUSED,
    ERROR,
}

data class ReaderState(
    val status: ReaderStatus = ReaderStatus.IDLE,
    val context: ReadingContext = ReadingContext.GENERAL,
    val activePackage: String = "",
    val currentSentence: String = "",
    val sentenceIndex: Int = 0,
    val totalSentences: Int = 0,
    val pageCount: Int = 0,
    val activeVoiceEngine: String = "System Offline Voice",
    val statusNote: String = "",
    val error: String = "",
    val overlayRunning: Boolean = false,
)
