from __future__ import annotations

import unittest

from PIL import Image

from app.layout_analyzer import (
    extract_main_body_lines,
    find_sentence_y,
    is_blank_or_whitespace,
    join_lines_as_prose,
)
from app.ocr_engine import OCRLine, shift_lines_vertical
from app.stitcher import normalize_key


def _line(
    text: str,
    rel_x1: float,
    rel_x2: float,
    rel_y1: float,
    rel_y2: float,
    y_px: int = 200,
    h_px: int = 24,
) -> OCRLine:
    norm = normalize_key(text)
    return OCRLine(
        text=text,
        norm=norm,
        words={w for w in norm.split() if len(w) >= 2},
        x=int(rel_x1 * 1000),
        y=y_px,
        width=max(10, int((rel_x2 - rel_x1) * 1000)),
        height=h_px,
        rel_x1=rel_x1,
        rel_x2=rel_x2,
        rel_y1=rel_y1,
        rel_y2=rel_y2,
    )


class TestLayoutAnalyzerInvariants(unittest.TestCase):
    def test_book_blank_page_never_falls_back_to_sidebars(self) -> None:
        # Simulate Adobe Reader with left tools (x<=0.22), right toolbar (x>=0.80),
        # top bar (y<0.095), and an empty white PDF page in the middle.
        sidebar_lines = [
            _line("All tools Edit Convert E-Sign", 0.05, 0.40, 0.04, 0.08, y_px=40),
            _line("Prepare a form", 0.02, 0.18, 0.25, 0.29, y_px=250),
            _line("Combine files", 0.02, 0.18, 0.35, 0.39, y_px=350),
            _line("Ask AI Assistant", 0.82, 0.98, 0.20, 0.24, y_px=200),
            _line("Page 62 of 255", 0.45, 0.55, 0.95, 0.98, y_px=950),
        ]
        white_img = Image.new("RGB", (1000, 800), (255, 255, 255))

        body = extract_main_body_lines(sidebar_lines, context="book")
        self.assertEqual(body, [])
        self.assertTrue(is_blank_or_whitespace(white_img, sidebar_lines, context="book"))

    def test_book_extracts_central_prose(self) -> None:
        lines = [
            _line("Left sidebar tool", 0.02, 0.19, 0.30, 0.34, y_px=300),
            _line("Linear thinking is so much more intuitive", 0.26, 0.74, 0.25, 0.29, y_px=250),
            _line("than exponential thinking in daily life.", 0.26, 0.72, 0.30, 0.34, y_px=280),
            _line("Right panel icon", 0.84, 0.97, 0.30, 0.34, y_px=300),
        ]
        white_img = Image.new("RGB", (1000, 800), (255, 255, 255))

        body = extract_main_body_lines(lines, context="book")
        self.assertEqual(len(body), 2)
        self.assertFalse(is_blank_or_whitespace(white_img, lines, context="book"))
        prose = join_lines_as_prose(body, context="book")
        self.assertIn("Linear thinking is so much more intuitive than exponential thinking", prose)

    def test_chat_isolates_right_pane_and_strips_metadata(self) -> None:
        lines = [
            _line("John Doe", 0.05, 0.24, 0.20, 0.24, y_px=200),
            _line("Yesterday preview text", 0.05, 0.26, 0.26, 0.30, y_px=260),
            _line("+234 803 555 1234", 0.35, 0.60, 0.08, 0.11, y_px=80),
            _line("Today", 0.55, 0.62, 0.18, 0.21, y_px=180),
            _line("Are we still meeting at noon? 10:42 AM", 0.36, 0.72, 0.26, 0.30, y_px=260),
            _line("Yes I am on my way now 10:45 AM", 0.58, 0.90, 0.36, 0.40, y_px=360),
        ]
        body = extract_main_body_lines(lines, context="chat")
        texts = [ln.text for ln in body]
        self.assertEqual(texts, ["Are we still meeting at noon?", "Yes I am on my way now"])

        prose = join_lines_as_prose(body, context="chat")
        self.assertIn("\n\n", prose)

    def test_email_split_pane_locks_right_open_message(self) -> None:
        lines = [
            _line("Inbox", 0.02, 0.12, 0.20, 0.24, y_px=200),
            _line("Promo Newsletter 1", 0.16, 0.38, 0.20, 0.24, y_px=200),
            _line("Promo Newsletter 2", 0.16, 0.38, 0.28, 0.32, y_px=280),
            _line("Promo Newsletter 3", 0.16, 0.38, 0.36, 0.40, y_px=360),
            _line("Reply", 0.45, 0.52, 0.16, 0.19, y_px=160),
            _line("Hi team, please review the attached quarterly engineering roadmap carefully.", 0.44, 0.92, 0.24, 0.28, y_px=240),
            _line("Let me know by Friday if anything needs to be updated before launch.", 0.44, 0.90, 0.30, 0.34, y_px=300),
        ]
        body = extract_main_body_lines(lines, context="email")
        texts = [ln.text for ln in body]
        self.assertEqual(len(texts), 2)
        self.assertTrue(all("Promo" not in t for t in texts))

    def test_book_preserves_big_heading_and_short_mid_paragraph(self) -> None:
        lines = [
            _line("Confounding Compounding", 0.30, 0.70, 0.11, 0.17, y_px=110, h_px=52),
            _line("Think about it.", 0.25, 0.42, 0.28, 0.31, y_px=280, h_px=24),
            _line("Linear thinking is far more intuitive than exponential growth", 0.25, 0.75, 0.36, 0.40, y_px=360, h_px=24),
            _line("when evaluating long term compounding over many decades.", 0.25, 0.75, 0.41, 0.45, y_px=410, h_px=24),
        ]
        body = extract_main_body_lines(lines, context="book")
        texts = [ln.text for ln in body]
        self.assertIn("Confounding Compounding", texts)
        self.assertIn("Think about it.", texts)

    def test_book_drops_adobe_promo_banner_and_keeps_bottom_page_line(self) -> None:
        lines = [
            _line("Do you want to add text? Try premium Edit a PDF tool to modify text & images.", 0.01, 0.30, 0.10, 0.12, y_px=120),
            _line("Warren, Charlie, and Rick made investments together and interviewed business", 0.15, 0.85, 0.88, 0.91, y_px=1050),
            _line("managers together. Then Rick kind of disappeared, at least relative to Buffett", 0.15, 0.83, 0.91, 0.95, y_px=1100),
        ]
        body = extract_main_body_lines(lines, context="book")
        texts = [ln.text for ln in body]
        self.assertEqual(len(texts), 2)
        self.assertTrue(all("Try premium" not in t for t in texts))
        self.assertTrue(any("managers together" in t for t in texts))

    def test_shift_and_find_sentence_y(self) -> None:
        lines = [
            _line("First sentence on screen right here.", 0.25, 0.75, 0.20, 0.24, y_px=200),
            _line("Second sentence lower down the page.", 0.25, 0.75, 0.60, 0.64, y_px=600),
        ]
        self.assertEqual(find_sentence_y("Second sentence lower down the page.", lines, min_y=100), 600)
        shift_lines_vertical(lines, -120)
        self.assertEqual(find_sentence_y("Second sentence lower down the page.", lines, min_y=100), 480)


if __name__ == "__main__":
    unittest.main()
