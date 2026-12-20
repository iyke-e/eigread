package com.eigread.android.capture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.util.DisplayMetrics
import android.view.WindowManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

/**
 * Captures the live Android screen via MediaProjection at the adaptive tier's max width
 * (720p on Lite, 900p on Balanced, 1080p on Pro).
 *
 * Uses an ImageReader.OnImageAvailableListener on a dedicated HandlerThread so the latest
 * screen frame is ALWAYS cached — even on completely static PDF/book pages that do not redraw.
 */
class ScreenCaptureManager(private val context: Context) {

    private val mainHandler = Handler(Looper.getMainLooper())
    private var captureThread: HandlerThread? = null
    private var captureHandler: Handler? = null
    private var projection: MediaProjection? = null
    private var projectionCallback: MediaProjection.Callback? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var imageReader: ImageReader? = null
    private var captureWidth: Int = 720
    private var captureHeight: Int = 1280

    private val latestFrame = AtomicReference<Bitmap?>(null)
    private val frameGeneration = AtomicLong(0L)

    val isActive: Boolean
        get() = projection != null && imageReader != null

    fun currentGeneration(): Long = frameGeneration.get()

    fun start(
        mediaProjection: MediaProjection,
        maxWidthPx: Int,
        onProjectionStopped: (() -> Unit)? = null,
    ) {
        stop()
        projection = mediaProjection

        // Mandatory on Android 14+ (API 34–36): register callback BEFORE createVirtualDisplay()
        val cb = object : MediaProjection.Callback() {
            override fun onStop() {
                stop()
                onProjectionStopped?.invoke()
            }
        }
        projectionCallback = cb
        mediaProjection.registerCallback(cb, mainHandler)

        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        wm.defaultDisplay.getRealMetrics(metrics)

        val rawW = metrics.widthPixels.coerceAtLeast(360)
        val rawH = metrics.heightPixels.coerceAtLeast(640)
        val scale = (maxWidthPx.toFloat() / rawW.toFloat()).coerceAtMost(1f)
        captureWidth = (rawW * scale).toInt().coerceAtLeast(360)
        captureHeight = (rawH * scale).toInt().coerceAtLeast(640)

        val thread = HandlerThread("eigRead-capture").apply { start() }
        captureThread = thread
        val handler = Handler(thread.looper)
        captureHandler = handler

        val reader = ImageReader.newInstance(captureWidth, captureHeight, PixelFormat.RGBA_8888, 2)
        reader.setOnImageAvailableListener({ r ->
            val image = runCatching { r.acquireLatestImage() }.getOrNull() ?: return@setOnImageAvailableListener
            try {
                val plane = image.planes[0]
                val buffer = plane.buffer
                val pixelStride = plane.pixelStride
                val rowStride = plane.rowStride
                val rowPadding = rowStride - pixelStride * captureWidth
                val paddedWidth = captureWidth + rowPadding / pixelStride

                val padded = Bitmap.createBitmap(paddedWidth, captureHeight, Bitmap.Config.ARGB_8888)
                padded.copyPixelsFromBuffer(buffer)
                val clean = if (paddedWidth != captureWidth) {
                    Bitmap.createBitmap(padded, 0, 0, captureWidth, captureHeight).also { padded.recycle() }
                } else {
                    padded
                }
                val old = latestFrame.getAndSet(clean)
                frameGeneration.incrementAndGet()
                // Delay recycling previous bitmap slightly so any concurrent copy finishes safely
                if (old != null && !old.isRecycled) {
                    handler.postDelayed({ runCatching { old.recycle() } }, 150L)
                }
            } catch (_: Throwable) {
                // Ignore transient frame copy errors during display rotation
            } finally {
                runCatching { image.close() }
            }
        }, handler)
        imageReader = reader

        virtualDisplay = mediaProjection.createVirtualDisplay(
            "eigReadCapture",
            captureWidth,
            captureHeight,
            metrics.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            reader.surface,
            null,
            handler,
        )
    }

    /**
     * Returns a fresh Bitmap copy of the latest screen frame.
     * When `afterGeneration > 0`, waits briefly for a newer frame (e.g. after scrolling or dismissing shade),
     * then falls back cleanly to the latest cached frame so static pages NEVER return null.
     */
    suspend fun captureFrame(afterGeneration: Long = 0L, waitMs: Long = 500L): Bitmap? =
        withContext(Dispatchers.Default) {
            val deadline = System.currentTimeMillis() + waitMs
            while (System.currentTimeMillis() < deadline) {
                val gen = frameGeneration.get()
                val bmp = latestFrame.get()
                if (bmp != null && !bmp.isRecycled && (afterGeneration == 0L || gen > afterGeneration)) {
                    val copy = runCatching { bmp.copy(Bitmap.Config.ARGB_8888, false) }.getOrNull()
                    if (copy != null) return@withContext copy
                }
                delay(40)
            }
            val fallback = latestFrame.get()
            if (fallback != null && !fallback.isRecycled) {
                runCatching { fallback.copy(Bitmap.Config.ARGB_8888, false) }.getOrNull()
            } else {
                null
            }
        }

    fun stop() {
        val cb = projectionCallback
        val proj = projection
        projectionCallback = null
        projection = null
        if (cb != null && proj != null) {
            runCatching { proj.unregisterCallback(cb) }
        }
        runCatching { virtualDisplay?.release() }
        runCatching { imageReader?.setOnImageAvailableListener(null, null) }
        runCatching { imageReader?.close() }
        runCatching { proj?.stop() }
        runCatching { captureThread?.quitSafely() }
        latestFrame.getAndSet(null)?.let { runCatching { it.recycle() } }
        frameGeneration.set(0L)
        virtualDisplay = null
        imageReader = null
        captureThread = null
        captureHandler = null
    }
}
