package com.eigread.android.service

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.IBinder
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import com.eigread.android.EigReadApp
import com.eigread.android.engine.RelativeRect
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

/**
 * ForegroundService hosting the draggable Aether Obsidian floating pill over any app,
 * keeping MediaProjection alive with a minimal silent OS foreground notification.
 */
class FloatingReaderService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var windowManager: WindowManager
    private var pillView: View? = null
    private var playPauseBtn: TextView? = null
    private var statusBadge: TextView? = null
    private var collectorStarted = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        ensureSilentChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val app = application as EigReadApp
        if (intent?.action == ACTION_STOP) {
            stopEverything(app)
            return START_NOT_STICKY
        }

        val notification = buildSilentForegroundNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION or
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }

        val resultCode = intent?.getIntExtra(EXTRA_RESULT_CODE, Activity.RESULT_CANCELED)
            ?: Activity.RESULT_CANCELED
        @Suppress("DEPRECATION")
        val dataIntent = intent?.getParcelableExtra<Intent>(EXTRA_RESULT_DATA)

        if (resultCode == Activity.RESULT_OK && dataIntent != null) {
            val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
            val projection = runCatching { mpm.getMediaProjection(resultCode, dataIntent) }.getOrNull()
            if (projection != null) {
                runCatching {
                    app.captureManager.start(
                        mediaProjection = projection,
                        maxWidthPx = app.currentProfile.value.captureMaxWidthPx,
                        onProjectionStopped = { stopEverything(app) },
                    )
                }
            }
        }

        showFloatingPill(app)
        app.sessionController.setOverlayRunning(true)

        if (!collectorStarted) {
            collectorStarted = true
            scope.launch {
                app.sessionController.state.collect { st ->
                    playPauseBtn?.text = if (st.status == ReaderStatus.READING) "⏸" else "▶"
                    statusBadge?.text = when (st.status) {
                        ReaderStatus.READING -> st.context.label
                        ReaderStatus.ANALYZING -> "Scanning"
                        ReaderStatus.PAUSED -> "Paused"
                        ReaderStatus.ERROR -> "Retry"
                        ReaderStatus.IDLE -> "eigRead"
                    }
                }
            }
        }

        return START_STICKY
    }

    private fun showFloatingPill(app: EigReadApp) {
        if (pillView != null) return

        val bg = GradientDrawable().apply {
            cornerRadius = 64f
            setColor(Color.parseColor("#EB111320"))
            setStroke(2, Color.parseColor("#73A5B4FC"))
        }

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = bg
            setPadding(20, 14, 20, 14)
        }

        val backBtn = makePillButton("⏮") { app.sessionController.skip(-1) }
        val playBtn = makePillButton("▶") { app.sessionController.togglePause() }
        val nextBtn = makePillButton("⏭") { app.sessionController.skip(1) }
        val badge = TextView(this).apply {
            text = "eigRead"
            setTextColor(Color.parseColor("#EDE9FE"))
            textSize = 12f
            setPadding(16, 4, 16, 4)
        }
        val stopBtn = makePillButton("■") { app.sessionController.stopReading() }
        val closeBtn = makePillButton("✕") { stopEverything(app) }

        container.addView(backBtn)
        container.addView(playBtn)
        container.addView(nextBtn)
        container.addView(badge)
        container.addView(stopBtn)
        container.addView(closeBtn)

        playPauseBtn = playBtn
        statusBadge = badge

        val layoutType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            layoutType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 36
            y = 180
        }

        attachDragHandle(badge, container, params, app)
        pillView = container
        windowManager.addView(container, params)
        container.post { updatePillExclusionRect(app, container, params) }
    }

    private fun attachDragHandle(
        handle: View,
        container: View,
        params: WindowManager.LayoutParams,
        app: EigReadApp,
    ) {
        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f

        handle.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    touchX = event.rawX
                    touchY = event.rawY
                    true
                }

                MotionEvent.ACTION_MOVE -> {
                    params.x = initX + (event.rawX - touchX).toInt()
                    params.y = initY + (event.rawY - touchY).toInt()
                    runCatching { windowManager.updateViewLayout(container, params) }
                    updatePillExclusionRect(app, container, params)
                    true
                }

                else -> false
            }
        }
    }

    private fun updatePillExclusionRect(
        app: EigReadApp,
        view: View,
        params: WindowManager.LayoutParams,
    ) {
        val dm = resources.displayMetrics
        val w = dm.widthPixels.coerceAtLeast(1).toFloat()
        val h = dm.heightPixels.coerceAtLeast(1).toFloat()
        val vw = view.width.coerceAtLeast(220)
        val vh = view.height.coerceAtLeast(64)
        app.floatingPillRect = RelativeRect(
            x1 = (params.x / w).coerceIn(0f, 1f),
            y1 = (params.y / h).coerceIn(0f, 1f),
            x2 = ((params.x + vw) / w).coerceIn(0f, 1f),
            y2 = ((params.y + vh) / h).coerceIn(0f, 1f),
        )
    }

    private fun makePillButton(symbol: String, onClick: () -> Unit): TextView {
        return TextView(this).apply {
            text = symbol
            setTextColor(Color.parseColor("#F5F3FF"))
            textSize = 15f
            setPadding(14, 6, 14, 6)
            setOnClickListener { onClick() }
        }
    }

    private fun stopEverything(app: EigReadApp) {
        app.sessionController.stopReading()
        app.sessionController.setOverlayRunning(false)
        app.captureManager.stop()
        app.floatingPillRect = null
        removePill()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun removePill() {
        pillView?.let { runCatching { windowManager.removeView(it) } }
        pillView = null
    }

    override fun onDestroy() {
        super.onDestroy()
        removePill()
        scope.cancel()
    }

    private fun ensureSilentChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val ch = NotificationChannel(
                CHANNEL_ID,
                "eigRead Background Service",
                NotificationManager.IMPORTANCE_MIN,
            ).apply {
                setShowBadge(false)
            }
            nm.createNotificationChannel(ch)
        }
    }

    private fun buildSilentForegroundNotification(): Notification {
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle("eigRead")
            .setContentText("Floating narrator active")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setOngoing(true)
            .build()
    }

    companion object {
        const val CHANNEL_ID = "eigread_floating_service"
        const val NOTIFICATION_ID = 8765
        const val ACTION_STOP = "com.eigread.android.STOP_FLOATING"
        const val EXTRA_RESULT_CODE = "result_code"
        const val EXTRA_RESULT_DATA = "result_data"
    }
}
