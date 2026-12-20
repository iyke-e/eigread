package com.eigread.android.scroll

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.view.accessibility.AccessibilityEvent
import com.eigread.android.engine.ReadingContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * AccessibilityService providing:
 * 1. Live foreground app package tracking (WhatsApp, Gmail, Kindle, Chrome, etc.)
 * 2. Smooth teleprompter-style micro-swipe scrolling via dispatchGesture()
 */
class EigReadAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        _connected.value = true
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            val pkg = event.packageName?.toString().orEmpty()
            if (pkg.isNotBlank() && pkg != packageName && !pkg.startsWith("com.android.systemui")) {
                _foregroundPackage.value = pkg
            }
        }
    }

    override fun onInterrupt() = Unit

    override fun onDestroy() {
        super.onDestroy()
        if (instance === this) {
            instance = null
            _connected.value = false
        }
    }

    fun gentleMicroScrollDown(context: ReadingContext): Boolean {
        return performVerticalSwipe(
            startYFraction = 0.64f,
            endYFraction = 0.42f,
            xFraction = if (context == ReadingContext.CHAT || context == ReadingContext.EMAIL) 0.62f else 0.50f,
            durationMs = 280L,
        )
    }

    fun advancePageScrollDown(context: ReadingContext): Boolean {
        return performVerticalSwipe(
            startYFraction = 0.78f,
            endYFraction = 0.24f,
            xFraction = if (context == ReadingContext.CHAT || context == ReadingContext.EMAIL) 0.62f else 0.50f,
            durationMs = 340L,
        )
    }

    private fun performVerticalSwipe(
        startYFraction: Float,
        endYFraction: Float,
        xFraction: Float,
        durationMs: Long,
    ): Boolean {
        val dm = resources.displayMetrics
        val x = dm.widthPixels * xFraction
        val yStart = dm.heightPixels * startYFraction
        val yEnd = dm.heightPixels * endYFraction

        val path = Path().apply {
            moveTo(x, yStart)
            lineTo(x, yEnd)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, durationMs)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return dispatchGesture(gesture, null, null)
    }

    companion object {
        @Volatile
        var instance: EigReadAccessibilityService? = null
            private set

        private val _connected = MutableStateFlow(false)
        val connected: StateFlow<Boolean> = _connected.asStateFlow()

        private val _foregroundPackage = MutableStateFlow("")
        val foregroundPackage: StateFlow<String> = _foregroundPackage.asStateFlow()
    }
}
