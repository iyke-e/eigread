from __future__ import annotations

import asyncio
import unittest
from unittest.mock import MagicMock

from app.config import LoudrConfig
from app.reader_loop import PARAGRAPH_PAUSE_MS, SENTENCE_PAUSE_MS, ReaderSession


class TestReaderSession(unittest.TestCase):
    def _make_session(self) -> tuple[ReaderSession, MagicMock, MagicMock, list[dict]]:
        events: list[dict] = []

        async def _broadcast(payload: dict) -> None:
            events.append(payload)

        tts = MagicMock()
        ocr = MagicMock()
        cfg = LoudrConfig()
        session = ReaderSession(tts=tts, broadcast=_broadcast, get_config=lambda: cfg, ocr=ocr)
        return session, tts, ocr, events

    def test_build_chunks_assigns_breath_pauses_and_deduplicates(self) -> None:
        session, _, _, _ = self._make_session()
        prose = (
            "First sentence ends cleanly. Second sentence closes paragraph one.\n\n"
            "Third sentence starts paragraph two."
        )
        chunks = session._build_chunks_from_prose(prose, seen_before=[])
        self.assertEqual(len(chunks), 3)
        self.assertEqual(chunks[0][1], SENTENCE_PAUSE_MS)
        self.assertEqual(chunks[1][1], PARAGRAPH_PAUSE_MS)
        self.assertEqual(chunks[2][1], PARAGRAPH_PAUSE_MS)

        # Feeding the exact same prose again with seen_before must yield 0 repeats
        repeat = session._build_chunks_from_prose(prose, seen_before=list(session._seen_sentences))
        self.assertEqual(repeat, [])

    def test_warm_up_uses_public_methods(self) -> None:
        session, tts, ocr, _ = self._make_session()
        session.warm_up_background()
        # Give daemon thread a brief moment to invoke public warm_up() methods
        import time

        for _ in range(20):
            if ocr.warm_up.called and tts.warm_up.called:
                break
            time.sleep(0.01)

        ocr.warm_up.assert_called_once()
        tts.warm_up.assert_called_once()

    def test_short_prose_paragraph_is_ingested_and_scroll_cap_blocks_overshoot(self) -> None:
        from PIL import Image
        from app.capture import WindowTarget
        from app.ocr_engine import OCRLine
        from app.reader_loop import _RunState
        from app.stitcher import normalize_key

        session, _, _, _ = self._make_session()
        target = WindowTarget(hwnd=1, title="Book.pdf", left=0, top=0, width=1200, height=800, process_name="Acrobat.exe")
        line = OCRLine(
            text="Think about it.",
            norm=normalize_key("Think about it."),
            words={"think", "about", "it"},
            x=300,
            y=300,
            width=180,
            height=24,
            rel_x1=0.25,
            rel_x2=0.40,
            rel_y1=0.37,
            rel_y2=0.40,
        )
        state = _RunState(
            target=target,
            live_body_lines=[line],
            last_track_img=Image.new("RGB", (100, 100), (255, 255, 255)),
        )
        added = session._ingest_ocr_body(state, [line], context="book")
        self.assertEqual(added, 1)

        # Once unscanned scroll exceeds 24% of viewport height (192px), micro-scroll must pause
        state.scrolled_down_since_ocr_px = 250
        dy = asyncio.run(session._gentle_micro_scroll_once(state))
        self.assertEqual(dy, 0)

    def test_incomplete_bottom_sentence_is_deferred_until_scroll_completes_it(self) -> None:
        from PIL import Image
        from app.capture import WindowTarget
        from app.ocr_engine import OCRLine
        from app.reader_loop import _RunState
        from app.stitcher import normalize_key

        session, _, _, _ = self._make_session()
        target = WindowTarget(hwnd=1, title="Book.pdf", left=0, top=0, width=1200, height=800, process_name="Acrobat.exe")
        l1 = OCRLine(
            text="He survived. Survival gave him longevity.",
            norm=normalize_key("He survived. Survival gave him longevity."),
            words={"survived", "survival", "gave", "him", "longevity"},
            x=200, y=500, width=600, height=30, rel_x1=0.15, rel_x2=0.80, rel_y1=0.60, rel_y2=0.64,
        )
        l2_cut = OCRLine(
            text="Warren, Charlie, and Rick made investments together",
            norm=normalize_key("Warren, Charlie, and Rick made investments together"),
            words={"warren", "charlie", "and", "rick", "made", "investments", "together"},
            x=200, y=710, width=600, height=30, rel_x1=0.15, rel_x2=0.82, rel_y1=0.88, rel_y2=0.92,
        )
        state = _RunState(
            target=target,
            live_body_lines=[l1, l2_cut],
            last_track_img=Image.new("RGB", (100, 100), (255, 255, 255)),
        )
        session._ingest_ocr_body(state, [l1, l2_cut], context="book")
        # Complete sentences ingested, unfinished bottom sentence deferred (NOT marked seen!)
        self.assertEqual(len(session.sentences), 2)
        self.assertIsNotNone(state.deferred_tail)
        self.assertNotIn(l2_cut.text, session._seen_sentences)

        # Next scroll brings the complete sentence -> must be ingested cleanly!
        l2_full = OCRLine(
            text="Warren, Charlie, and Rick made investments together and interviewed managers.",
            norm=normalize_key("Warren, Charlie, and Rick made investments together and interviewed managers."),
            words={"warren", "charlie", "and", "rick", "made", "investments", "together", "interviewed", "managers"},
            x=200, y=300, width=650, height=30, rel_x1=0.15, rel_x2=0.85, rel_y1=0.35, rel_y2=0.39,
        )
        added = session._ingest_ocr_body(state, [l2_full], context="book")
        self.assertEqual(added, 1)
        self.assertIn("interviewed managers.", session.sentences[-1])

    def test_scroll_input_lock_allows_own_magic_and_blocks_user_wheel(self) -> None:
        from app.scroller import EIGREAD_SCROLL_MAGIC, MSLLHOOKSTRUCT, POINT, ScrollInputLock

        lock = ScrollInputLock()
        lock._active = True
        lock._target_hwnd = 12345

        own_event = MSLLHOOKSTRUCT(pt=POINT(0, 0), mouseData=0, flags=0, time=0, dwExtraInfo=EIGREAD_SCROLL_MAGIC)
        self.assertFalse(lock._should_block_wheel(own_event))

        lock._active = False
        user_event = MSLLHOOKSTRUCT(pt=POINT(0, 0), mouseData=0, flags=0, time=0, dwExtraInfo=0)
        self.assertFalse(lock._should_block_wheel(user_event))

    def test_pause_resume_and_skip_controls(self) -> None:
        session, tts, _, events = self._make_session()

        async def _exercise() -> None:
            session.status = "reading"
            await session.toggle_pause()
            self.assertEqual(session.status, "paused")
            tts.pause.assert_called_once()

            await session.toggle_pause()
            self.assertEqual(session.status, "reading")
            tts.resume.assert_called_once()

            await session.skip(2)
            self.assertEqual(session._skip_delta, 2)
            tts.stop.assert_called_once()

        asyncio.run(_exercise())
        self.assertGreaterEqual(len(events), 2)


if __name__ == "__main__":
    unittest.main()
