from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import httpx
import numpy as np
import sounddevice as sd

from ..config import MODELS_DIR

KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
)

KOKORO_MODEL_PATH = MODELS_DIR / "kokoro-v1.0.onnx"
KOKORO_VOICES_PATH = MODELS_DIR / "voices-v1.0.bin"

AVAILABLE_VOICES = [
    {"id": "af_heart", "label": "Heart (US Female — Warm)"},
    {"id": "af_bella", "label": "Bella (US Female — Clear)"},
    {"id": "af_nova", "label": "Nova (US Female — Bright)"},
    {"id": "am_adam", "label": "Adam (US Male — Deep)"},
    {"id": "am_michael", "label": "Michael (US Male — Calm)"},
    {"id": "bf_emma", "label": "Emma (UK Female — Natural)"},
    {"id": "bm_george", "label": "George (UK Male — Crisp)"},
]


def _trim_silence(
    audio: np.ndarray,
    sample_rate: int,
    pause_ms: int = 380,
    threshold: float = 0.008,
) -> np.ndarray:
    """Trim Kokoro's uneven built-in silence and append a clean human breath pause."""
    if audio.size == 0:
        return audio
    flat = np.abs(audio.reshape(-1))
    non_silent = np.where(flat > threshold)[0]
    if non_silent.size == 0:
        return audio.reshape(-1, 1)
    pad_lead = int(sample_rate * 0.025)
    pad_tail = int(sample_rate * 0.05)
    start = max(0, int(non_silent[0]) - pad_lead)
    end = min(len(flat), int(non_silent[-1]) + pad_tail)
    trimmed = audio[start:end].reshape(-1, 1)

    breath_frames = max(0, int(sample_rate * (pause_ms / 1000.0)))
    if breath_frames > 0:
        silence = np.zeros((breath_frames, 1), dtype=np.float32)
        trimmed = np.vstack([trimmed, silence])

    return np.ascontiguousarray(trimmed, dtype=np.float32)


class KokoroTTSEngine:
    """
    100% local, Apache-2.0 neural TTS powered by Kokoro-82M (kokoro-onnx).
    - Separates `synthesize()` from `play_audio()` so ReaderSession can prefetch
      the next chunk in the background while the current chunk is playing (0ms gap!).
    - Keeps ONE persistent `sounddevice.OutputStream` open across chunks so there
      are no audio device teardown/reopen hiccups between sentences.
    """

    def __init__(self) -> None:
        self._kokoro = None
        self._load_lock = threading.Lock()
        self._synth_lock = threading.Lock()
        self._stream_lock = threading.Lock()
        self._stream: Optional[sd.OutputStream] = None
        self._stream_sr: int = 0
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = not paused

    def models_ready(self) -> bool:
        return (
            KOKORO_MODEL_PATH.exists()
            and KOKORO_MODEL_PATH.stat().st_size > 10_000_000
            and KOKORO_VOICES_PATH.exists()
            and KOKORO_VOICES_PATH.stat().st_size > 100_000
        )

    async def ensure_models(
        self,
        on_progress: Optional[Callable[[str, float], None]] = None,
    ) -> None:
        if self.models_ready():
            return

        MODELS_DIR.mkdir(parents=True, exist_ok=True)

        async def _download(url: str, dest: Path, label: str) -> None:
            tmp = dest.with_suffix(dest.suffix + ".part")
            async with httpx.AsyncClient(follow_redirects=True, timeout=300.0) as client:
                async with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    done = 0
                    with tmp.open("wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                            fh.write(chunk)
                            done += len(chunk)
                            if on_progress and total > 0:
                                on_progress(label, min(1.0, done / total))
            tmp.replace(dest)

        if not KOKORO_VOICES_PATH.exists() or KOKORO_VOICES_PATH.stat().st_size < 100_000:
            await _download(KOKORO_VOICES_URL, KOKORO_VOICES_PATH, "Downloading Kokoro voices (~27 MB)")
        if not KOKORO_MODEL_PATH.exists() or KOKORO_MODEL_PATH.stat().st_size < 10_000_000:
            await _download(KOKORO_MODEL_URL, KOKORO_MODEL_PATH, "Downloading Kokoro-82M model (~310 MB)")

    def warm_up(self) -> None:
        """Eagerly load Kokoro ONNX weights if downloaded."""
        if self.models_ready():
            self._get_engine()

    def _get_engine(self):
        with self._load_lock:
            if self._kokoro is None:
                from kokoro_onnx import Kokoro

                self._kokoro = Kokoro(str(KOKORO_MODEL_PATH), str(KOKORO_VOICES_PATH))
            return self._kokoro

    def _ensure_stream(self, sample_rate: int) -> sd.OutputStream:
        with self._stream_lock:
            if self._stream is not None and self._stream_sr == sample_rate and self._stream.active:
                return self._stream
            self._close_stream_unlocked()
            stream = sd.OutputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                latency="low",
            )
            stream.start()
            self._stream = stream
            self._stream_sr = sample_rate
            return stream

    def _close_stream_unlocked(self) -> None:
        if self._stream is not None:
            try:
                self._stream.abort()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
            self._stream_sr = 0

    def close_stream(self) -> None:
        with self._stream_lock:
            self._close_stream_unlocked()

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.set()

    def reset_controls(self) -> None:
        self._stop_event.clear()
        self._pause_event.set()

    def _synthesize_sync(
        self,
        text: str,
        voice: str,
        speed: float,
        pause_ms: int = 380,
    ) -> tuple[np.ndarray, int]:
        with self._synth_lock:
            kokoro = self._get_engine()
            samples, sample_rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
            scaled_pause = int(pause_ms / max(0.75, min(1.45, speed)))
            audio = _trim_silence(
                np.asarray(samples, dtype=np.float32),
                sample_rate,
                pause_ms=scaled_pause,
            )
            return audio, sample_rate

    async def synthesize(
        self,
        text: str,
        voice: str = "af_heart",
        speed: float = 1.05,
        pause_ms: int = 380,
    ) -> tuple[np.ndarray, int]:
        """Synthesize text into `(audio_array, sample_rate)`."""
        return await asyncio.to_thread(self._synthesize_sync, text, voice, speed, pause_ms)

    def _play_audio_sync(
        self,
        audio: np.ndarray,
        sample_rate: int,
    ) -> bool:
        """
        Stream pre-synthesized PCM audio to the persistent OutputStream in 70ms blocks
        for instant pause/stop/skip responsiveness with low CPU overhead.
        """
        if self._stop_event.is_set():
            return False
        if audio.size == 0:
            return True

        stream = self._ensure_stream(sample_rate)
        block_frames = int(sample_rate * 0.07)
        pos = 0
        total_frames = len(audio)

        while pos < total_frames:
            if self._stop_event.is_set():
                return False
            if not self._pause_event.is_set():
                time.sleep(0.04)
                continue
            end = min(pos + block_frames, total_frames)
            try:
                stream.write(audio[pos:end])
            except Exception:
                return False
            pos = end

        return not self._stop_event.is_set()

    async def play_audio(
        self,
        audio: np.ndarray,
        sample_rate: int,
    ) -> bool:
        return await asyncio.to_thread(self._play_audio_sync, audio, sample_rate)
