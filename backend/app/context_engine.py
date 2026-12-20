from __future__ import annotations

import re
from typing import Literal, Sequence

from .capture import WindowTarget

ContextType = Literal["chat", "email", "book", "article", "general"]

_CHAT_PROCESSES = {
    "whatsapp.exe",
    "whatsapp.root.exe",
    "telegram.exe",
    "slack.exe",
    "discord.exe",
    "signal.exe",
    "ms-teams.exe",
    "teams.exe",
    "messenger.exe",
    "viber.exe",
}

_CHAT_TITLE_KEYWORDS = (
    "whatsapp",
    "telegram",
    "slack",
    "discord",
    "messenger",
    "signal",
    "microsoft teams",
    "google chat",
    "messages for web",
)

_EMAIL_PROCESSES = {
    "outlook.exe",
    "olk.exe",
    "thunderbird.exe",
    "hxoutlook.exe",
    "mailbird.exe",
    "emclient.exe",
}

_EMAIL_TITLE_KEYWORDS = (
    "gmail",
    "outlook",
    "yahoo mail",
    "proton mail",
    "protonmail",
    "icloud mail",
    "fastmail",
    "zoho mail",
    "inbox -",
    "inbox (",
    " - mail",
    "thunderbird",
)

_BOOK_PROCESSES = {
    "acrobat.exe",
    "acrord32.exe",
    "foxitpdfreader.exe",
    "foxitreader.exe",
    "sumatrapdf.exe",
    "kindle.exe",
    "calibre.exe",
    "ebook-viewer.exe",
    "xodo.exe",
    "pdfxcview.exe",
}

_BROWSER_PROCESSES = {
    "chrome.exe",
    "brave.exe",
    "msedge.exe",
    "firefox.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
}

_TIME_CHIP_RE = re.compile(r"^\d{1,2}:\d{2}(\s*[ap]m)?$", re.IGNORECASE)


def detect_context(
    target: WindowTarget,
    ocr_texts: Sequence[str] = (),
    override: str = "auto",
) -> ContextType:
    """
    Fast (<2ms) Context Classifier that identifies what kind of screen Loudr is reading:
    - "chat"    (WhatsApp, Telegram, Slack, Discord, Teams, etc.)
    - "email"   (Gmail, Outlook, Proton, Yahoo Mail, Thunderbird, etc.)
    - "book"    (Adobe Acrobat, Kindle, PDF viewers, EPUB readers)
    - "article" (Web browsers, Word, Notion, Docs)
    - "general" (Everything else)
    """
    if override in ("chat", "email", "book", "article", "general"):
        return override  # type: ignore[return-value]

    proc = (target.process_name or "").lower()
    title = (target.title or "").lower()

    # 1. Explicit process / window-title match (highest confidence)
    if proc in _CHAT_PROCESSES or any(k in title for k in _CHAT_TITLE_KEYWORDS):
        return "chat"

    if proc in _EMAIL_PROCESSES or any(k in title for k in _EMAIL_TITLE_KEYWORDS):
        return "email"

    if proc in _BOOK_PROCESSES or ".pdf" in title or ".epub" in title or "kindle" in title:
        return "book"

    # 2. Layout / OCR text signal fallback (catches web apps whose tab title is generic)
    if ocr_texts:
        lower_lines = [t.strip().lower() for t in ocr_texts if t and t.strip()]
        joined = " | ".join(lower_lines[:60])

        # Email cues: folder list + Reply/Forward/Compose
        email_hits = sum(
            1
            for cue in ("inbox", "sent", "drafts", "reply", "forward", "compose", "starred", "unsubscribe")
            if cue in joined
        )
        if email_hits >= 3:
            return "email"

        # Chat cues: "type a message" / "last seen" / multiple bare time chips like 14:32
        time_chips = sum(1 for ln in lower_lines if _TIME_CHIP_RE.match(ln))
        chat_cues = sum(
            1
            for cue in ("type a message", "last seen", "online", "today", "yesterday", "forwarded", "chats")
            if cue in joined
        )
        if chat_cues >= 2 or (time_chips >= 3 and chat_cues >= 1):
            return "chat"

    if proc in _BROWSER_PROCESSES or proc in ("winword.exe", "notion.exe", "obsidian.exe"):
        return "article"

    return "general"


CONTEXT_LABELS: dict[str, str] = {
    "auto": "Auto",
    "chat": "Chat",
    "email": "Email",
    "book": "Book / PDF",
    "article": "Web / Doc",
    "general": "General",
}
