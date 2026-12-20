from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator


def build_reading_prompt(
    describe_images: bool = True,
    continue_from: str = "",
    context: str = "general",
) -> str:
    image_rule = (
        "If the main content contains an important diagram, chart, or photo, "
        "briefly describe it in one natural spoken sentence where it appears."
        if describe_images
        else "Skip images and diagrams unless they contain essential text."
    )

    if context == "chat":
        context_rules = (
            "CONTEXT: This is a messaging/chat app (like WhatsApp, Telegram, or Slack).\n"
            "- Read ONLY the actual chat messages in the open conversation pane on the right.\n"
            "- STRICTLY IGNORE the left chat list, contact header, phone numbers, 'online'/'last seen' "
            "status, bubble timestamps (like 14:32 or 10:42 AM), date dividers (Today/Yesterday), "
            "read receipts, and the 'Type a message' input bar.\n"
        )
    elif context == "email":
        context_rules = (
            "CONTEXT: This is an email client (like Gmail or Outlook).\n"
            "- Read ONLY the currently open email (subject and message body).\n"
            "- STRICTLY IGNORE the left folder sidebar (Inbox, Sent, Drafts), any inbox preview list, "
            "Reply/Forward buttons, raw email addresses, timestamps, and Unsubscribe/legal footers.\n"
        )
    elif context == "book":
        context_rules = (
            "CONTEXT: This is a book or PDF document.\n"
            "- Read ONLY the main book page prose in natural reading order.\n"
            "- STRICTLY IGNORE toolbars, bookmark sidebars, page numbers, running headers/footers, "
            "and website watermarks (like OceanofPDF.com).\n"
        )
    else:
        context_rules = (
            "CONTEXT: Extract ONLY the primary readable body content (article, document, or main visual).\n"
            "- STRICTLY IGNORE toolbars, browser tabs, navbars, sidebars, ads, cookie banners, "
            "page numbers, and footers.\n"
        )

    continuation_hint = ""
    if continue_from:
        continuation_hint = f'\nAdditional guidance: "{continue_from[-220:]}"'

    return (
        "You are eigRead, a smart context-aware screen reader.\n"
        f"{context_rules}"
        f"- {image_rule}\n"
        "- Output ONLY clean spoken prose. No markdown (*, #, `), no bullet symbols, no intro phrases.\n"
        "- If there is no readable main content, output nothing."
        f"{continuation_hint}"
    )


class VisionProvider(ABC):
    @abstractmethod
    async def extract_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> str:
        """Analyze a base64-encoded JPEG screenshot and return clean spoken prose."""
        raise NotImplementedError

    async def stream_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> AsyncIterator[str]:
        """Yield text deltas as they are generated. Defaults to single-shot extraction."""
        text = await self.extract_readable_text(
            image_b64=image_b64,
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        )
        if text:
            yield text
