from __future__ import annotations

import unittest

from app.capture import WindowTarget
from app.context_engine import detect_context


def _target(title: str, proc: str) -> WindowTarget:
    return WindowTarget(
        hwnd=1,
        title=title,
        left=0,
        top=0,
        width=1280,
        height=800,
        process_name=proc,
    )


class TestContextEngine(unittest.TestCase):
    def test_process_and_title_detection(self) -> None:
        self.assertEqual(detect_context(_target("WhatsApp", "WhatsApp.exe")), "chat")
        self.assertEqual(detect_context(_target("Inbox - Gmail - Brave", "brave.exe")), "email")
        self.assertEqual(detect_context(_target("The_Psychology_of_Money.pdf", "Acrobat.exe")), "book")
        self.assertEqual(detect_context(_target("News Article - Brave", "brave.exe")), "article")

    def test_manual_override_wins(self) -> None:
        t = _target("WhatsApp", "WhatsApp.exe")
        self.assertEqual(detect_context(t, override="book"), "book")


if __name__ == "__main__":
    unittest.main()
