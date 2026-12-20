package com.eigread.android.models

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream
import java.io.BufferedInputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/**
 * Manages optional one-time offline model downloads into app-private storage (`filesDir/models`),
 * including automatic `.tar.bz2` extraction for Kokoro-82M INT8 (`model.int8.onnx`, `voices.bin`,
 * `tokens.txt`, `espeak-ng-data/`). After installation, eigRead runs 100% offline in Airplane Mode.
 */
class OfflineModelManager(private val context: Context) {

    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    private val modelsRoot: File
        get() = File(context.filesDir, "models").apply { mkdirs() }

    private val _states = MutableStateFlow(buildInitialStates())
    val states: StateFlow<Map<ModelId, ModelDownloadState>> = _states.asStateFlow()

    fun modelFile(id: ModelId): File = File(modelDir(id), id.targetFileName)

    fun modelDir(id: ModelId): File = File(modelsRoot, id.folderName)

    fun isInstalled(id: ModelId): Boolean {
        val dir = modelDir(id)
        if (id == ModelId.KOKORO_STUDIO) {
            val onnx = File(dir, "model.onnx")
            val voices = File(dir, "voices.bin")
            val tokens = File(dir, "tokens.txt")
            val espeak = File(dir, "espeak-ng-data")
            return onnx.exists() && onnx.length() > 100_000_000L &&
                voices.exists() && tokens.exists() && espeak.isDirectory
        }
        val f = modelFile(id)
        return f.exists() && f.length() > 1_000_000L
    }

    suspend fun download(id: ModelId): Boolean = withContext(Dispatchers.IO) {
        updateState(id) {
            it.copy(downloading = true, progress = 0f, statusText = "Connecting...", error = null)
        }
        val dir = modelDir(id).apply { mkdirs() }
        val dest = File(dir, id.targetFileName)
        val part = File(dir, "${id.targetFileName}.part")

        try {
            val existingBytes = if (part.exists()) part.length() else 0L
            val reqBuilder = Request.Builder().url(id.downloadUrl)
            if (existingBytes > 0L) {
                reqBuilder.addHeader("Range", "bytes=$existingBytes-")
            }

            client.newCall(reqBuilder.build()).execute().use { resp ->
                if (!resp.isSuccessful && resp.code != 206) {
                    throw IllegalStateException("Download failed (HTTP ${resp.code})")
                }
                val body = resp.body ?: throw IllegalStateException("Empty response body")
                val append = resp.code == 206 && existingBytes > 0L
                val totalBytes = (body.contentLength().takeIf { it > 0L } ?: 0L) +
                    if (append) existingBytes else 0L

                var downloaded = if (append) existingBytes else 0L
                FileOutputStream(part, append).use { out ->
                    body.byteStream().use { input ->
                        val buffer = ByteArray(1024 * 128)
                        while (true) {
                            val read = input.read(buffer)
                            if (read == -1) break
                            out.write(buffer, 0, read)
                            downloaded += read
                            if (totalBytes > 0L) {
                                val pct = (downloaded.toFloat() / totalBytes.toFloat()).coerceIn(0f, 0.92f)
                                val mbDone = downloaded / (1024 * 1024)
                                val mbTotal = totalBytes / (1024 * 1024)
                                updateState(id) {
                                    it.copy(progress = pct, statusText = "Downloading $mbDone / $mbTotal MB")
                                }
                            }
                        }
                    }
                }
            }

            if (dest.exists()) dest.delete()
            if (!part.renameTo(dest)) {
                part.copyTo(dest, overwrite = true)
                part.delete()
            }

            if (dest.name.endsWith(".tar.bz2")) {
                updateState(id) { it.copy(progress = 0.94f, statusText = "Extracting studio voice weights...") }
                extractTarBz2StripRoot(dest, dir)
                dest.delete()
                // Clean up any legacy INT8 folder so old weights don't waste phone storage
                if (id == ModelId.KOKORO_STUDIO) {
                    File(modelsRoot, "kokoro-int8").deleteRecursively()
                }
            }

            val ok = isInstalled(id)
            updateState(id) {
                it.copy(
                    installed = ok,
                    downloading = false,
                    progress = if (ok) 1f else 0f,
                    statusText = if (ok) "Ready offline" else "",
                    error = if (ok) null else "Extracted files incomplete",
                )
            }
            ok
        } catch (exc: Exception) {
            updateState(id) {
                it.copy(
                    installed = isInstalled(id),
                    downloading = false,
                    statusText = "",
                    error = exc.message ?: "Download failed",
                )
            }
            false
        }
    }

    fun deleteModel(id: ModelId) {
        modelDir(id).deleteRecursively()
        updateState(id) {
            it.copy(installed = false, downloading = false, progress = 0f, statusText = "", error = null)
        }
    }

    private fun extractTarBz2StripRoot(archive: File, targetDir: File) {
        val canonicalRoot = targetDir.canonicalPath + File.separator
        FileInputStream(archive).use { fis ->
            BufferedInputStream(fis, 1024 * 64).use { bis ->
                BZip2CompressorInputStream(bis).use { bzIn ->
                    TarArchiveInputStream(bzIn).use { tarIn ->
                        val buffer = ByteArray(1024 * 64)
                        while (true) {
                            val entry = tarIn.nextEntry ?: break
                            val stripped = entry.name.trimStart('/').substringAfter('/', "")
                            if (stripped.isEmpty()) continue

                            val outFile = File(targetDir, stripped)
                            if (!outFile.canonicalPath.startsWith(canonicalRoot)) {
                                continue
                            }
                            if (entry.isDirectory) {
                                outFile.mkdirs()
                            } else {
                                outFile.parentFile?.mkdirs()
                                FileOutputStream(outFile).use { fos ->
                                    while (true) {
                                        val n = tarIn.read(buffer)
                                        if (n == -1) break
                                        fos.write(buffer, 0, n)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    private fun buildInitialStates(): Map<ModelId, ModelDownloadState> {
        return ModelId.entries.associateWith { id ->
            ModelDownloadState(modelId = id, installed = isInstalled(id))
        }
    }

    private fun updateState(
        id: ModelId,
        transform: (ModelDownloadState) -> ModelDownloadState,
    ) {
        val current = _states.value.toMutableMap()
        val prev = current[id] ?: ModelDownloadState(id, isInstalled(id))
        current[id] = transform(prev)
        _states.value = current
    }
}
