package com.eigread.android.engine

data class OCRLine(
    val text: String,
    val norm: String,
    val words: Set<String>,
    val x: Int,
    var y: Int,
    val width: Int,
    val height: Int,
    val relX1: Float,
    val relX2: Float,
    val relY1: Float,
    val relY2: Float,
)

data class RelativeRect(
    val x1: Float,
    val y1: Float,
    val x2: Float,
    val y2: Float,
) {
    fun overlaps(line: OCRLine): Boolean {
        return line.relX1 < x2 && line.relX2 > x1 && line.relY1 < y2 && line.relY2 > y1
    }
}

fun shiftLinesVertical(lines: List<OCRLine>, dy: Int) {
    if (dy == 0) return
    for (ln in lines) {
        ln.y += dy
    }
}
