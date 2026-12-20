from __future__ import annotations

import unittest

from app.normalizer import is_phone_number_string, normalize_for_speech


class TestNormalizerInvariants(unittest.TestCase):
    def test_currency_scales_and_amounts(self) -> None:
        self.assertEqual(
            normalize_for_speech("He raised $2million in seed funding."),
            "He raised 2 million dollars in seed funding.",
        )
        self.assertEqual(
            normalize_for_speech("Worth $100000000 today."),
            "Worth 100,000,000 dollars today.",
        )
        self.assertEqual(
            normalize_for_speech("Costs $4.99 only."),
            "Costs 4 dollars and 99 cents only.",
        )
        self.assertIn("pounds", normalize_for_speech("Paid £50k yesterday."))
        self.assertIn("euros", normalize_for_speech("Budget is €2.5B."))

    def test_years_vs_currency_and_units(self) -> None:
        out = normalize_for_speech("Published in 1937.")
        self.assertIn("nineteen thirty-seven", out)

        out_decade = normalize_for_speech("Popular in the 1980s.")
        self.assertIn("nineteen eighties", out_decade)

        # Must NOT convert currency or unit measurements into years
        out_money = normalize_for_speech("It cost $1937.")
        self.assertNotIn("nineteen thirty-seven", out_money)
        self.assertIn("dollars", out_money)

        out_unit = normalize_for_speech("Weighed 1937 kg total.")
        self.assertNotIn("nineteen thirty-seven", out_unit)

    def test_bare_domains_and_urls(self) -> None:
        self.assertIn("google dot com", normalize_for_speech("Visit google.com for info."))
        self.assertIn("google dot com", normalize_for_speech('Check "google.com" right now.'))
        self.assertIn("example dot org", normalize_for_speech("See (example.org) today."))

    def test_phone_numbers_spoken_as_digits(self) -> None:
        self.assertTrue(is_phone_number_string("+234 803 555 1234"))
        out = normalize_for_speech("Call +1 415 555 2671 tomorrow.")
        self.assertNotIn("billion", out.lower())
        self.assertNotIn("million", out.lower())
        self.assertIn("four one five", out)

    def test_math_chains_and_ranges(self) -> None:
        self.assertEqual(normalize_for_speech("8×8×8"), "8 times 8 times 8")
        self.assertEqual(normalize_for_speech("8+8+8"), "8 plus 8 plus 8")
        self.assertEqual(normalize_for_speech("200–500 megabytes"), "200 to 500 megabytes")

    def test_email_angle_bracket_stripping(self) -> None:
        out = normalize_for_speech("From Alice <alice@example.com> hello", context="email")
        self.assertNotIn("alice at example", out)
        self.assertIn("Alice", out)


if __name__ == "__main__":
    unittest.main()
