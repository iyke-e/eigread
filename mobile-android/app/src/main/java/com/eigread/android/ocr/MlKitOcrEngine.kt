package com.eigread.android.ocr

import android.graphics.Bitmap
import com.eigread.android.engine.OCRLine
import com.eigread.android.engine.SentenceStitcher
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.tasks.await

/**
 * 100% offline bundled Google ML Kit Latin Text Recognizer.
 * Converts screen bitmaps into normalized OCRLine records for LayoutAnalyzer.
 */
class MlKitOcrEngine {

    private val recognizer by lazy {
        TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
    }

    suspend fun scanLines(bitmap: Bitmap): List<OCRLine> {
        val imgW = bitmap.width.coerceAtLeast(1).toFloat()
        val imgH = bitmap.height.coerceAtLeast(1).toFloat()
        val input = InputImage.fromBitmap(bitmap, 0)
        val result = runCatching { recognizer.process(input).await() }.getOrNull() ?: return emptyList()

        val lines = mutableListOf<OCRLine>()
        for (block in result.textBlocks) {
            for (line in block.lines) {
                val raw = line.text.trim()
                val box = line.boundingBox ?: continue
                if (raw.isEmpty()) continue

                val relX1 = (box.left / imgW).coerceIn(0f, 1f)
                val relX2 = (box.right / imgW).coerceIn(0f, 1f)
                val relY1 = (box.top / imgH).coerceIn(0f, 1f)
                val relY2 = (box.bottom / imgH).coerceIn(0f, 1f)

                // Drop Android system status bar and navigation gesture bar
                if (relY1 < 0.045f || relY2 > 0.965f) continue

                val norm = SentenceStitcher.normalizeKey(raw)
                if (norm.isEmpty()) continue

                lines.add(
                    OCRLine(
                        text = raw,
                        norm = norm,
                        words = norm.split(" ").filter { it.length >= 2 }.toSet(),
                        x = box.left,
                        y = box.top,
                        width = box.width().coerceAtLeast(8),
                        height = box.height().coerceAtLeast(8),
                        relX1 = relX1,
                        relX2 = relX2,
                        relY1 = relY1,
                        relY2 = relY2,
                    )
                )
            }
        }
        lines.sortWith(compareBy<OCRLine> { it.y / 18 }.thenBy { it.x })
        return lines
    }

    fun close() {
        runCatching { recognizer.close() }
    }
}
