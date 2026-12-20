from __future__ import annotations

import asyncio
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Optional

import numpy as np
from PIL import Image

from .capture import (
    WindowTarget,
    capture_window,
    find_target_window,
    get_window_target_by_hwnd,
    images_are_nearly_identical,
)
from .config import LoudrConfig
from .context_engine import detect_context
from .layout_analyzer import (
    extract_main_body_lines,
    find_sentence_y,
    has_significant_visual_figure,
    is_blank_or_whitespace,
    join_lines_as_prose,
)
from .normalizer import normalize_for_speech
from .ocr_engine import OCREngine, OCRLine, shift_lines_vertical
from .scroller import (
    ScrollInputLock,
    advance_page_down,
    detect_visual_scroll_direction,
    measure_vertical_scroll_px,
    scroll_gentle_keys_down,
    scroll_window_down,
    scroll_window_down_strong,
)
from .stitcher import is_noise_line, is_sentence_duplicate, split_sentences
from .tts.kokoro_engine import KokoroTTSEngine
from .vision import get_vision_provider

BroadcastFn = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]
AudioCacheEntry = tuple[np.ndarray, int, str, float]

# Human narrator breath pauses (in milliseconds at 1.0x speed)
SENTENCE_PAUSE_MS = 420   # Natural breath after a full stop (., ?, !)
PARAGRAPH_PAUSE_MS = 880  # Relaxed narrator breath between paragraphs / chat bubbles
CLAUSE_PAUSE_MS = 220     # Brief breath only if an ultra-long sentence was split


@dataclass
class _RunState:
    """Mutable per-run coordination state shared across playback, lookahead OCR, and TTS prefetch."""

    target: WindowTarget
    live_body_lines: list[OCRLine]
    last_track_img: Image.Image
    scrolled_down_since_ocr_px: int = 0
    last_scroll_ts: float = 0.0
    idx: int = 0
    eof_reached: bool = False
    deferred_tail: Optional[tuple[str, int]] = None
    scroll_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    new_sentences_event: asyncio.Event = field(default_factory=asyncio.Event)
    cache_event: asyncio.Event = field(default_factory=asyncio.Event)
    audio_cache: dict[int, AudioCacheEntry] = field(default_factory=dict)
    bg_tasks: set[asyncio.Task] = field(default_factory=set)


class ReaderSession:
    """
    Continuous Zero-Break Flow Engine for eigRead:
    - Live target window tracking (handles window move/resize/close cleanly mid-session).
    - Live Context Mode & Vision Provider switching without requiring restart.
    - Tracked background figure description tasks (cancelled cleanly on stop/switch).
    - Cooldown-guarded gentle micro-scrolling honoring the Settings Scroll Step slider.
    - Race-free Skip controls + 3-sentence backward audio retention for instant SkipBack.
    """

    def __init__(
        self,
        tts: KokoroTTSEngine,
        broadcast: BroadcastFn,
        get_config: Callable[[], LoudrConfig],
        ocr: Optional[OCREngine] = None,
    ) -> None:
        self.tts = tts
        self.broadcast = broadcast
        self._get_config = get_config
        self._ocr = ocr or OCREngine()
        self._scroll_input_lock = ScrollInputLock()

        self.status: str = "idle"
        self.window_title: str = ""
        self.locked_window_title: str = ""
        self.detected_context: str = "general"
        self.status_note: str = ""
        self.picking_window: bool = False
        self.sentences: list[str] = []
        self._sentence_pauses: list[int] = []
        self._seen_sentences: list[str] = []
        self.sentence_index: int = 0
        self.error: str = ""
        self.download_label: str = ""
        self.download_progress: float = 0.0
        self.page_count: int = 0

        self._task: Optional[asyncio.Task] = None
        self._stop_requested: bool = False
        self._skip_delta: int = 0
        self._paused: bool = False
        self._locked_hwnd: Optional[int] = None
        self._scroll_invert_override: Optional[bool] = None

    @property
    def locked_hwnd(self) -> Optional[int]:
        return self._locked_hwnd

    def warm_up_background(self) -> None:
        def _warm() -> None:
            try:
                self._ocr.warm_up()
            except Exception:
                pass
            try:
                self.tts.warm_up()
            except Exception:
                pass

        threading.Thread(target=_warm, name="eigread-warmup", daemon=True).start()

    def snapshot(self) -> dict[str, Any]:
        current = (
            self.sentences[self.sentence_index]
            if 0 <= self.sentence_index < len(self.sentences)
            else ""
        )
        return {
            "type": "state",
            "status": self.status,
            "window_title": self.window_title or self.locked_window_title,
            "locked_window_title": self.locked_window_title,
            "detected_context": self.detected_context,
            "status_note": self.status_note,
            "is_locked": self._locked_hwnd is not None,
            "picking_window": self.picking_window,
            "current_sentence": current,
            "sentences": self.sentences[-30:],
            "sentence_index": self.sentence_index,
            "total_sentences": len(self.sentences),
            "page_count": self.page_count,
            "error": self.error,
            "download_label": self.download_label,
            "download_progress": self.download_progress,
        }

    async def _emit(self) -> None:
        await self.broadcast(self.snapshot())

    async def set_picking(self, active: bool) -> None:
        self.picking_window = active
        await self._emit()

    async def lock_window(
        self,
        target: WindowTarget,
        cfg: LoudrConfig,
        auto_start: bool = False,
    ) -> None:
        prev_hwnd = self._locked_hwnd
        self._locked_hwnd = target.hwnd
        self.locked_window_title = target.title
        self.window_title = target.title
        self.picking_window = False
        self._scroll_invert_override = None

        was_active = self.status in ("reading", "analyzing", "paused")
        if auto_start or (was_active and prev_hwnd != target.hwnd):
            await self.start(cfg, target_override=target)
        else:
            await self._emit()

    async def unlock_window(self) -> None:
        self._locked_hwnd = None
        self.locked_window_title = ""
        self._scroll_invert_override = None
        await self._emit()

    async def start(
        self,
        cfg: LoudrConfig,
        target_override: Optional[WindowTarget] = None,
    ) -> None:
        await self.stop()
        self._stop_requested = False
        self._paused = False
        self._skip_delta = 0
        self.error = ""
        self.status_note = ""
        self.sentences = []
        self._sentence_pauses = []
        self._seen_sentences = []
        self.sentence_index = 0
        self.page_count = 0
        self._scroll_invert_override = None

        if target_override is not None:
            self._locked_hwnd = target_override.hwnd
            self.locked_window_title = target_override.title
            self.window_title = target_override.title

        self.tts.reset_controls()
        self._task = asyncio.create_task(self._run(cfg))

    async def stop(self) -> None:
        self._stop_requested = True
        self._paused = False
        self.tts.stop()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._scroll_input_lock.release()
        self.tts.close_stream()
        self.status_note = ""
        self.status = "idle"
        await self._emit()

    async def toggle_pause(self) -> None:
        if self.status == "reading":
            self._paused = True
            self._scroll_input_lock.release()
            self.tts.pause()
            self.status = "paused"
            await self._emit()
        elif self.status == "paused":
            self._paused = False
            if self._get_config().auto_scroll and self._locked_hwnd:
                self._scroll_input_lock.acquire(self._locked_hwnd)
            self.tts.resume()
            self.status = "reading"
            await self._emit()

    async def skip(self, delta: int) -> None:
        if self.status in ("reading", "paused"):
            self._skip_delta += delta
            self.tts.stop()

    def _effective_invert_scroll(self, cfg: LoudrConfig) -> bool:
        if self._scroll_invert_override is not None:
            return self._scroll_invert_override
        return cfg.invert_scroll

    def _capture_width(self) -> int:
        cfg = self._get_config()
        # Fast hybrid OCR needs crisp resolution (~1350px) so normal paragraphs are never missed;
        # only shrink to 780px when sending full pages directly to local Ollama/LM Studio VLMs.
        if cfg.fast_hybrid_mode:
            return max(cfg.max_image_width, 1350)
        if cfg.vision_provider in ("ollama", "lmstudio"):
            return min(cfg.max_image_width, 780)
        return cfg.max_image_width

    def _build_chunks_from_prose(
        self,
        prose: str,
        seen_before: list[str],
    ) -> list[tuple[str, int]]:
        chunks: list[tuple[str, int]] = []
        for para in re.split(r"\n\s*\n", prose):
            para_sentences: list[str] = []
            for s in split_sentences(para):
                s = re.sub(r"\s+", " ", s).strip()
                if not s or is_noise_line(s):
                    continue
                if seen_before and is_sentence_duplicate(s, seen_before):
                    continue
                self._seen_sentences.append(s)
                para_sentences.append(s)

            for i, s in enumerate(para_sentences):
                if i == len(para_sentences) - 1:
                    pause = PARAGRAPH_PAUSE_MS
                elif s.endswith((".", "!", "?", '"', "'", "”", "’")):
                    pause = SENTENCE_PAUSE_MS
                else:
                    pause = CLAUSE_PAUSE_MS
                chunks.append((s, pause))
        return chunks

    def _append_chunks(
        self,
        state: Optional[_RunState],
        chunks: list[tuple[str, int]],
    ) -> int:
        for text_item, pause_ms in chunks:
            self.sentences.append(text_item)
            self._sentence_pauses.append(pause_ms)
        if chunks and state is not None:
            state.new_sentences_event.set()
        return len(chunks)

    def _ingest_ocr_body(
        self,
        state: _RunState,
        body: list[OCRLine],
        context: str,
        hold_incomplete_tail: bool = True,
    ) -> int:
        prose = join_lines_as_prose(body, context=context)
        if len(prose) < 12:
            return 0

        # If the bottom-most line on screen is cut mid-sentence (no terminal punctuation)
        # and auto-scroll is enabled, hold that unfinished tail until the next scroll completes it!
        chunks = self._build_chunks_from_prose(prose, seen_before=list(self._seen_sentences))
        if (
            hold_incomplete_tail
            and self._get_config().auto_scroll
            and len(chunks) >= 2
            and body
            and body[-1].rel_y2 >= 0.86
            and not chunks[-1][0].endswith((".", "!", "?", ":", '"', "'", "”", "’"))
        ):
            tail = chunks.pop()
            # Un-mark the held tail from _seen_sentences so the complete version on the next scroll isn't skipped!
            if self._seen_sentences and self._seen_sentences[-1] == tail[0]:
                self._seen_sentences.pop()
            state.deferred_tail = tail
        else:
            state.deferred_tail = None

        return self._append_chunks(state, chunks)

    def _flush_deferred_tail(self, state: _RunState) -> bool:
        """Flush any held bottom-edge tail sentence when reaching true EOF so nothing is lost."""
        tail = state.deferred_tail
        state.deferred_tail = None
        if tail is None:
            return False
        text_item, pause_ms = tail
        if is_sentence_duplicate(text_item, self._seen_sentences):
            return False
        self._seen_sentences.append(text_item)
        self._append_chunks(state, [(text_item, pause_ms)])
        return True

    async def _ingest_vision_fallback(
        self,
        state: _RunState,
        image_b64: str,
        context: str,
        seen_before: list[str],
    ) -> int:
        cfg = self._get_config()
        prov = get_vision_provider(cfg)
        raw_text = await prov.extract_readable_text(
            image_b64=image_b64,
            describe_images=cfg.describe_images,
            context=context,
        )
        if not raw_text:
            return 0
        chunks = self._build_chunks_from_prose(raw_text, seen_before=seen_before)
        return self._append_chunks(state, chunks)

    async def _refresh_target(self, state: _RunState) -> Optional[WindowTarget]:
        fresh = await asyncio.to_thread(get_window_target_by_hwnd, state.target.hwnd)
        if fresh is not None:
            state.target = fresh
            self.window_title = fresh.title
            self.locked_window_title = fresh.title
        return fresh

    def _resolve_context(
        self,
        target: WindowTarget,
        ocr_texts: list[str] | tuple[str, ...] = (),
    ) -> str:
        cfg = self._get_config()
        ctx = detect_context(target=target, ocr_texts=ocr_texts, override=cfg.reading_mode)
        self.detected_context = ctx
        return ctx

    def _schedule_figure_description(
        self,
        state: _RunState,
        im: Image.Image,
        b64_img: str,
        lines_ref: list[OCRLine],
        context: str,
    ) -> None:
        if not self._get_config().describe_images:
            return

        async def _describe_figure_bg() -> None:
            has_fig = await asyncio.to_thread(has_significant_visual_figure, im, lines_ref)
            if not has_fig or self._stop_requested:
                return
            try:
                prov = get_vision_provider(self._get_config())
                desc = await prov.extract_readable_text(
                    image_b64=b64_img,
                    describe_images=True,
                    context=context,
                    continue_from=(
                        "Describe ONLY the chart, diagram, or image shown in the main content "
                        "in 1-2 short natural sentences. Do NOT repeat the body text."
                    ),
                )
                if self._stop_requested:
                    return
                desc = re.sub(r"\s+", " ", desc).strip()
                if desc and len(desc) >= 15 and not is_sentence_duplicate(desc, self._seen_sentences):
                    self._seen_sentences.append(desc)
                    self._append_chunks(state, [(desc, PARAGRAPH_PAUSE_MS)])
            except Exception:
                pass

        task = asyncio.create_task(_describe_figure_bg())
        state.bg_tasks.add(task)
        task.add_done_callback(state.bg_tasks.discard)

    async def _ensure_tts_models(self) -> None:
        if self.tts.models_ready():
            return
        self.status = "downloading_model"
        await self._emit()
        loop = asyncio.get_running_loop()

        def _on_prog(label: str, pct: float) -> None:
            self.download_label = label
            self.download_progress = round(pct, 3)
            loop.call_soon_threadsafe(lambda: asyncio.create_task(self._emit()))

        await self.tts.ensure_models(on_progress=_on_prog)
        self.download_label = ""
        self.download_progress = 0.0

    async def _advance_past_blank_pages(
        self,
        target: WindowTarget,
        before_img: Image.Image,
        cap_width: int,
        context: str,
    ) -> Optional[tuple[WindowTarget, Image.Image, str, list[OCRLine]]]:
        prev_img = before_img
        cur_target = target
        min_fresh_chars = 14
        max_hops = 30 if context == "book" else 12
        prev_was_blank = False

        def _center_crop(im: Image.Image) -> Image.Image:
            w, h = im.size
            return im.crop((int(w * 0.18), int(h * 0.10), int(w * 0.82), int(h * 0.92)))

        try:
            for hop in range(max_hops):
                if self._stop_requested:
                    return None

                refreshed = await asyncio.to_thread(get_window_target_by_hwnd, cur_target.hwnd)
                if not refreshed:
                    return None
                cur_target = refreshed

                if hop >= 1:
                    self.status = "analyzing"
                    self.status_note = f"Scrolling past blank space ({hop + 1})..."
                    await self._emit()

                live_cfg = self._get_config()
                invert = self._effective_invert_scroll(live_cfg)
                # Only accelerate to 2x notches when actively crossing blank white pages;
                # keep conservative steps over normal text so mid-paragraphs are never jumped over!
                notches = (
                    max(10, live_cfg.scroll_notches * 2)
                    if prev_was_blank
                    else max(3, min(6, live_cfg.scroll_notches))
                )

                await asyncio.to_thread(scroll_window_down, cur_target, notches, invert, context)
                await asyncio.sleep(0.28)
                img, b64 = await asyncio.to_thread(capture_window, cur_target, cap_width)
                direction = await asyncio.to_thread(detect_visual_scroll_direction, prev_img, img)

                if direction == "up":
                    self._scroll_invert_override = not invert
                    await asyncio.to_thread(scroll_window_down, cur_target, notches * 2, not invert, context)
                    await asyncio.sleep(0.32)
                    img, b64 = await asyncio.to_thread(capture_window, cur_target, cap_width)
                elif direction == "none" or images_are_nearly_identical(_center_crop(prev_img), _center_crop(img), threshold=1.2):
                    if context == "book":
                        await asyncio.to_thread(advance_page_down, cur_target)
                    else:
                        await asyncio.to_thread(scroll_window_down_strong, cur_target, notches, invert)
                    await asyncio.sleep(0.34)
                    img, b64 = await asyncio.to_thread(capture_window, cur_target, cap_width)
                    if images_are_nearly_identical(_center_crop(prev_img), _center_crop(img), threshold=1.2):
                        return None

                prev_img = img

                ocr_lines = await asyncio.to_thread(self._ocr.scan_lines, img, cur_target)
                if is_blank_or_whitespace(img, ocr_lines, context=context):
                    prev_was_blank = True
                    continue
                prev_was_blank = False

                body = extract_main_body_lines(ocr_lines, context=context)
                if not body:
                    continue

                if self._seen_sentences:
                    fresh_chars = sum(
                        len(ln.norm)
                        for ln in body
                        if len(ln.norm) >= 4 and not is_sentence_duplicate(ln.text, self._seen_sentences)
                    )
                    if fresh_chars < min_fresh_chars:
                        continue

                return cur_target, img, b64, ocr_lines

            return None
        finally:
            self.status_note = ""

    async def _gentle_micro_scroll_once(self, state: _RunState) -> int:
        async with state.scroll_lock:
            now = time.monotonic()
            # Cooldown prevents double-scrolling when main loop & lookahead trigger together
            if (now - state.last_scroll_ts) < 1.1:
                return 0
            # Never scroll blindly further until lookahead OCR has scanned what already scrolled in!
            # Prevents skipping middle paragraphs on long screens or after big headings.
            max_unscanned_px = max(120, int(state.target.height * 0.24))
            if state.scrolled_down_since_ocr_px >= max_unscanned_px:
                return 0
            cfg = self._get_config()
            if not cfg.auto_scroll or self._stop_requested:
                return 0
            if await self._refresh_target(state) is None:
                return 0

            ctx = self._resolve_context(state.target)
            invert = self._effective_invert_scroll(cfg)
            cw = self._capture_width()
            gentle_notches = max(2, min(5, (cfg.scroll_notches + 1) // 2))

            before_im, _ = await asyncio.to_thread(capture_window, state.target, cw)
            await asyncio.to_thread(scroll_window_down, state.target, gentle_notches, invert, ctx)
            await asyncio.sleep(0.14)
            after_im, _ = await asyncio.to_thread(capture_window, state.target, cw)
            dy, conf = await asyncio.to_thread(
                measure_vertical_scroll_px, before_im, after_im, state.target.height
            )

            if conf >= 0.72 and dy > 10:
                self._scroll_invert_override = not invert
                await asyncio.to_thread(scroll_window_down, state.target, gentle_notches * 2, not invert, ctx)
                await asyncio.sleep(0.16)
                after_im, _ = await asyncio.to_thread(capture_window, state.target, cw)
                dy, conf = await asyncio.to_thread(
                    measure_vertical_scroll_px, before_im, after_im, state.target.height
                )
            elif abs(dy) < 5:
                await asyncio.to_thread(scroll_gentle_keys_down, state.target, max(3, gentle_notches))
                await asyncio.sleep(0.14)
                after_im, _ = await asyncio.to_thread(capture_window, state.target, cw)
                dy, conf = await asyncio.to_thread(
                    measure_vertical_scroll_px, before_im, after_im, state.target.height
                )

            state.last_scroll_ts = time.monotonic()
            state.last_track_img = after_im
            if abs(dy) >= 4:
                shift_lines_vertical(state.live_body_lines, dy)
                if dy < 0:
                    state.scrolled_down_since_ocr_px += abs(dy)
            return dy

    async def _lookahead_scanner_worker(self, state: _RunState) -> None:
        """Silently prefetches upcoming paragraphs while speaking for zero-break flow."""
        last_scan_ts = 0.0
        while not self._stop_requested:
            await asyncio.sleep(0.30)
            if self._stop_requested or self._paused or self.status != "reading":
                continue
            cfg = self._get_config()
            if not cfg.auto_scroll or not cfg.fast_hybrid_mode:
                continue

            remaining = len(self.sentences) - state.idx
            now = time.monotonic()
            scan_trigger_px = max(80, int(state.target.height * 0.16))
            scrolled_enough_to_scan = state.scrolled_down_since_ocr_px >= scan_trigger_px

            # Scan immediately whenever enough new content has scrolled in (even if remaining > 5)
            # so middle paragraphs are NEVER scrolled past without being OCR'd first!
            if (
                (scrolled_enough_to_scan or (remaining <= 5 and state.scrolled_down_since_ocr_px >= 45))
                and (now - last_scan_ts) >= 0.75
            ):
                if await self._refresh_target(state) is None:
                    continue
                state.scrolled_down_since_ocr_px = 0
                last_scan_ts = now
                scan_start_scroll_ts = state.last_scroll_ts

                scan_im, scan_b64 = await asyncio.to_thread(capture_window, state.target, self._capture_width())
                fresh_ocr = await asyncio.to_thread(self._ocr.scan_lines, scan_im, state.target)
                if self._stop_requested:
                    return
                ctx = self._resolve_context(state.target, [ln.text for ln in fresh_ocr])
                fresh_body = extract_main_body_lines(fresh_ocr, context=ctx)
                if not fresh_body:
                    continue

                state.live_body_lines = fresh_body
                if state.last_scroll_ts == scan_start_scroll_ts:
                    state.last_track_img = scan_im
                if self._ingest_ocr_body(state, fresh_body, ctx) > 0:
                    self.page_count += 1
                    self._schedule_figure_description(state, scan_im, scan_b64, fresh_ocr, ctx)
            elif remaining <= 3 and state.scrolled_down_since_ocr_px < 45 and (now - last_scan_ts) >= 1.2:
                await self._gentle_micro_scroll_once(state)

    async def _synthesizer_worker(self, state: _RunState) -> None:
        """Prefetches up to 4 upcoming sentences and retains 3 prior sentences for 0ms SkipBack."""
        while not self._stop_requested:
            cfg = self._get_config()
            ctx = self._resolve_context(state.target)
            target_k = self._next_uncached_sentence_idx(state, cfg)

            if target_k is None:
                if state.eof_reached and state.idx >= len(self.sentences):
                    return
                await asyncio.sleep(0.03)
                continue

            spoken_text = normalize_for_speech(self.sentences[target_k], context=ctx)
            pause_ms = (
                self._sentence_pauses[target_k]
                if target_k < len(self._sentence_pauses)
                else SENTENCE_PAUSE_MS
            )
            if spoken_text:
                audio, sr = await self.tts.synthesize(
                    spoken_text,
                    voice=cfg.tts_voice,
                    speed=cfg.tts_speed,
                    pause_ms=pause_ms,
                )
            else:
                audio, sr = np.zeros((0, 1), dtype=np.float32), 24000

            state.audio_cache[target_k] = (audio, sr, cfg.tts_voice, cfg.tts_speed)
            state.cache_event.set()

            for old_k in list(state.audio_cache.keys()):
                if old_k < state.idx - 3:
                    state.audio_cache.pop(old_k, None)

    def _next_uncached_sentence_idx(self, state: _RunState, cfg: LoudrConfig) -> Optional[int]:
        for k in range(state.idx, min(state.idx + 4, len(self.sentences))):
            cached = state.audio_cache.get(k)
            if cached is None or cached[2] != cfg.tts_voice or cached[3] != cfg.tts_speed:
                return k
        return None

    async def _wait_for_synthesized_audio(
        self,
        state: _RunState,
        sentence_idx: int,
    ) -> Optional[tuple[np.ndarray, int]]:
        while not self._stop_requested and self._skip_delta == 0:
            cached = state.audio_cache.get(sentence_idx)
            cfg = self._get_config()
            if cached is not None and cached[2] == cfg.tts_voice and cached[3] == cfg.tts_speed:
                return cached[0], cached[1]
            state.cache_event.clear()
            try:
                await asyncio.wait_for(state.cache_event.wait(), timeout=0.05)
            except asyncio.TimeoutError:
                pass
        return None

    async def _handle_end_of_buffer(self, state: _RunState) -> bool:
        """Advance past the end of the current sentence buffer; returns True if new text was found."""
        cfg = self._get_config()
        if not cfg.auto_scroll:
            return False

        if await self._refresh_target(state) is None:
            self.error = "Locked window was closed or minimized."
            return False

        state.new_sentences_event.clear()
        try:
            await asyncio.wait_for(state.new_sentences_event.wait(), timeout=0.6)
        except asyncio.TimeoutError:
            pass

        if state.idx < len(self.sentences):
            return True

        ctx_adv = self._resolve_context(state.target)
        advanced = await self._advance_past_blank_pages(
            state.target,
            state.last_track_img,
            self._capture_width(),
            context=ctx_adv,
        )
        if advanced is None:
            if self._flush_deferred_tail(state):
                return True
            state.eof_reached = True
            return False

        state.target, adv_img, adv_b64, adv_ocr = advanced
        state.last_track_img = adv_img
        state.scrolled_down_since_ocr_px = 0
        ctx_adv = self._resolve_context(state.target, [ln.text for ln in adv_ocr])
        state.live_body_lines = extract_main_body_lines(adv_ocr, context=ctx_adv) or list(adv_ocr)

        if cfg.fast_hybrid_mode:
            added = self._ingest_ocr_body(state, state.live_body_lines, ctx_adv)
            if added > 0:
                self._schedule_figure_description(state, adv_img, adv_b64, adv_ocr, ctx_adv)
        else:
            added = await self._ingest_vision_fallback(
                state,
                adv_b64,
                ctx_adv,
                seen_before=list(self._seen_sentences),
            )

        if added > 0:
            self.page_count += 1
            self.status = "reading"
            return True

        state.eof_reached = True
        return False

    async def _playback_loop(self, state: _RunState) -> None:
        while not self._stop_requested:
            if self._skip_delta != 0:
                delta = self._skip_delta
                self._skip_delta = 0
                if self.sentences:
                    state.idx = max(0, min(len(self.sentences), state.idx + delta))
                continue

            if state.idx >= len(self.sentences):
                if not await self._handle_end_of_buffer(state):
                    return
                continue

            self.sentence_index = state.idx
            chunk_text = self.sentences[state.idx]

            # Gentle teleprompter scroll when reading enters the lower half of the window
            if self._get_config().auto_scroll and state.live_body_lines:
                sent_y = find_sentence_y(chunk_text, state.live_body_lines, min_y=state.target.top)
                if sent_y is not None and sent_y > (state.target.top + int(state.target.height * 0.54)):
                    await self._gentle_micro_scroll_once(state)

            await self._emit()

            audio_pair = await self._wait_for_synthesized_audio(state, state.idx)
            if self._stop_requested:
                return
            if audio_pair is None:
                continue

            audio, sr = audio_pair
            self.tts.reset_controls()
            if self._paused:
                self.tts.pause()

            finished = await self.tts.play_audio(audio, sr)
            if self._stop_requested:
                return
            if self._skip_delta == 0 and finished:
                state.idx += 1

    async def _cancel_tasks(self, tasks: list[asyncio.Task]) -> None:
        for task in tasks:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    async def _run(self, cfg: LoudrConfig) -> None:
        try:
            await self._ensure_tts_models()

            target = await asyncio.to_thread(find_target_window, self._locked_hwnd)
            if not target:
                self.error = "No readable window found. Press Ctrl+Shift+L in any window or use the crosshair."
                self.status = "error"
                await self._emit()
                return

            self._locked_hwnd = target.hwnd
            self.locked_window_title = target.title
            self.window_title = target.title
            self.status = "analyzing"
            await self._emit()

            cap_width = self._capture_width()
            img, b64 = await asyncio.to_thread(capture_window, target, cap_width)
            ocr_lines = await asyncio.to_thread(self._ocr.scan_lines, img, target)
            active_context = self._resolve_context(target, [ln.text for ln in ocr_lines])

            live_cfg = self._get_config()
            if (
                live_cfg.auto_scroll
                and active_context == "book"
                and is_blank_or_whitespace(img, ocr_lines, context="book")
            ):
                advanced = await self._advance_past_blank_pages(target, img, cap_width, context="book")
                if advanced is None:
                    self.status = "idle"
                    await self._emit()
                    return
                target, img, b64, ocr_lines = advanced

            body_lines = extract_main_body_lines(ocr_lines, context=active_context) or list(ocr_lines)
            state = _RunState(target=target, live_body_lines=body_lines, last_track_img=img)

            added = 0
            if live_cfg.fast_hybrid_mode and body_lines:
                added = self._ingest_ocr_body(state, body_lines, active_context)
                if added > 0:
                    self._schedule_figure_description(state, img, b64, ocr_lines, active_context)

            if added == 0:
                await self._ingest_vision_fallback(state, b64, active_context, seen_before=[])

            if not self.sentences:
                self.error = "Couldn't find readable content in that window."
                self.status = "error"
                await self._emit()
                return

            self.page_count = 1
            self.status = "reading"
            if self._get_config().auto_scroll:
                self._scroll_input_lock.acquire(target.hwnd)

            scanner_task = asyncio.create_task(self._lookahead_scanner_worker(state))
            synth_task = asyncio.create_task(self._synthesizer_worker(state))
            try:
                await self._playback_loop(state)
            finally:
                self._scroll_input_lock.release()
                await self._cancel_tasks([scanner_task, synth_task, *list(state.bg_tasks)])
                state.bg_tasks.clear()

            self.status = "idle"
            await self._emit()

        except asyncio.CancelledError:
            self.status = "idle"
            await self._emit()
        except Exception as exc:
            self.error = str(exc)
            self.status = "error"
            await self._emit()
        finally:
            self._scroll_input_lock.release()
            self.status_note = ""
            self.tts.close_stream()
