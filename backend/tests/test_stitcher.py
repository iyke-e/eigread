from __future__ import annotations

import unittest

from app.stitcher import is_noise_line, is_sentence_duplicate, split_sentences


class TestStitcherInvariants(unittest.TestCase):
    def test_noise_filtering(self) -> None:
        self.assertTrue(is_noise_line("OceanoPDF.com"))
        self.assertTrue(is_noise_line("https://example.com/book"))
        self.assertTrue(is_noise_line("42"))
        self.assertTrue(is_noise_line("Page 12 / 255"))
        self.assertFalse(is_noise_line("Compound interest rewards patience."))

    def test_split_sentences_preserves_commas(self) -> None:
        text = "In the 1950s, IBM built a hard drive, and it was huge. Today it fits in a pocket."
        parts = split_sentences(text)
        self.assertEqual(len(parts), 2)
        self.assertIn("IBM built a hard drive, and it was huge.", parts[0])

    def test_per_sentence_dedup_catches_ocr_typos(self) -> None:
        seen = [
            "Linear thinking is so much more intuitive than exponential thinking.",
            "Compound interest rewards patience over long time horizons.",
        ]
        # Exact repeat
        self.assertTrue(is_sentence_duplicate(seen[0], seen))
        # Minor OCR corruption / typo must STILL be caught by 72% word-overlap or fuzzy ratio
        self.assertTrue(
            is_sentence_duplicate(
                "Linear thinking is so much more intuitive than exponentlal thinking!",
                seen,
            )
        )
        # Genuinely new sentence must NOT be flagged
        self.assertFalse(
            is_sentence_duplicate(
                "IBM made a 3.5 megabyte hard drive in the 1950s.",
                seen,
            )
        )


        # A short truncated fragment must NOT swallow the full sentence after scrolling
        truncated = ["Warren, Charlie, and Rick made investments together"]
        full_sentence = "Warren, Charlie, and Rick made investments together and interviewed business managers together."
        self.assertFalse(is_sentence_duplicate(full_sentence, truncated))


if __name__ == "__main__":
    unittest.main()
