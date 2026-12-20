package com.eigread.android.config

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.eigread.android.capability.DeviceTier
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "eigread_prefs")

data class ReaderConfig(
    val ttsSpeed: Float = 1.05f,
    val kokoroSpeakerId: Int = 3, // af_heart (warm US Female, matching Windows default)
    val readingMode: String = "auto",
    val autoScroll: Boolean = true,
    val describeImages: Boolean = false,
    val preferKokoro: Boolean = true,
    val tierOverride: DeviceTier? = null,
)

class ReaderPreferences(private val context: Context) {

    private object Keys {
        val TTS_SPEED = floatPreferencesKey("tts_speed")
        val KOKORO_SPEAKER = intPreferencesKey("kokoro_speaker")
        val READING_MODE = stringPreferencesKey("reading_mode")
        val AUTO_SCROLL = booleanPreferencesKey("auto_scroll")
        val DESCRIBE_IMAGES = booleanPreferencesKey("describe_images")
        val PREFER_KOKORO = booleanPreferencesKey("prefer_kokoro")
        val TIER_OVERRIDE = stringPreferencesKey("tier_override")
    }

    val configFlow: Flow<ReaderConfig> = context.dataStore.data.map { p ->
        val rawTier = p[Keys.TIER_OVERRIDE]
        ReaderConfig(
            ttsSpeed = (p[Keys.TTS_SPEED] ?: 1.05f).coerceIn(0.6f, 2.0f),
            kokoroSpeakerId = (p[Keys.KOKORO_SPEAKER] ?: 3).coerceIn(0, 52),
            readingMode = p[Keys.READING_MODE] ?: "auto",
            autoScroll = p[Keys.AUTO_SCROLL] ?: true,
            describeImages = p[Keys.DESCRIBE_IMAGES] ?: false,
            preferKokoro = p[Keys.PREFER_KOKORO] ?: true,
            tierOverride = rawTier?.let { runCatching { DeviceTier.valueOf(it) }.getOrNull() },
        )
    }

    suspend fun updateSpeed(speed: Float) {
        context.dataStore.edit { it[Keys.TTS_SPEED] = speed.coerceIn(0.6f, 2.0f) }
    }

    suspend fun updateKokoroSpeaker(speakerId: Int) {
        context.dataStore.edit { it[Keys.KOKORO_SPEAKER] = speakerId.coerceIn(0, 52) }
    }

    suspend fun updateReadingMode(mode: String) {
        context.dataStore.edit { it[Keys.READING_MODE] = mode }
    }

    suspend fun updateAutoScroll(enabled: Boolean) {
        context.dataStore.edit { it[Keys.AUTO_SCROLL] = enabled }
    }

    suspend fun updateDescribeImages(enabled: Boolean) {
        context.dataStore.edit { it[Keys.DESCRIBE_IMAGES] = enabled }
    }

    suspend fun updateTierOverride(tier: DeviceTier?) {
        context.dataStore.edit { prefs ->
            if (tier == null) prefs.remove(Keys.TIER_OVERRIDE) else prefs[Keys.TIER_OVERRIDE] = tier.name
        }
    }
}
