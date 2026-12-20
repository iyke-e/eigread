from __future__ import annotations

import re
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image

from .normalizer import is_phone_number_string
from .ocr_engine import OCRLine
from .stitcher import is_noise_line, normalize_key

# Chat bubble metadata patterns (WhatsApp, Telegram, Slack, Discord, Teams)
_CHAT_META_EXACT = {
    "today",
    "yesterday",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "online",
    "typing...",
    "typing",
    "recording audio...",
    "read",
    "delivered",
    "sent",
    "edited",
    "forwarded",
    "forwarded many times",
    "pinned",
    "chats",
    "unread",
    "all",
    "groups",
    "favourites",
    "favorites",
    "archived",
    "type a message",
    "search",
    "search or start a new chat",
    "search or start new chat",
    "ask meta ai or search",
    "click here for contact info",
    "new messages",
    "unread messages",
    "you deleted this message",
    "this message was deleted",
}

_CHAT_META_PATTERNS = [
    re.compile(r"^\d{1,2}:\d{2}(\s*[ap]\.?m\.?)?$", re.IGNORECASE),
    re.compile(r"^last seen\b", re.IGNORECASE),
    re.compile(r"^messages (and calls )?are end-to-end encrypted", re.IGNORECASE),
    re.compile(r"^\d+\s+unread messages?$", re.IGNORECASE),
    re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$"),
    re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s*\d{0,4}$", re.IGNORECASE),
    re.compile(r"^\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*\d{0,4}$", re.IGNORECASE),
    re.compile(r"^[✓✔•·\s]+$"),
]

# Trailing timestamp stuck onto the end of a chat bubble line (e.g. "See you soon 10:42 AM")
_TRAILING_CHAT_TIME_RE = re.compile(r"\s+\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?\s*[✓✔]*$", re.IGNORECASE)

# Email chrome / button / metadata patterns (Gmail, Outlook, Proton, Yahoo)
_EMAIL_META_EXACT = {
    "compose",
    "new mail",
    "inbox",
    "starred",
    "snoozed",
    "sent",
    "sent items",
    "drafts",
    "important",
    "chats",
    "scheduled",
    "all mail",
    "spam",
    "junk email",
    "trash",
    "deleted items",
    "archive",
    "categories",
    "social",
    "updates",
    "forums",
    "promotions",
    "favorites",
    "folders",
    "reply",
    "reply all",
    "forward",
    "delete",
    "print",
    "print all",
    "unsubscribe",
    "to me",
    "to: me",
    "focused",
    "other",
    "search mail",
    "search in mail",
    "mark as unread",
    "add star",
    "more",
    "less",
}

_EMAIL_META_PATTERNS = [
    re.compile(r"^(to|cc|bcc):\s*(me|you|undisclosed)?$", re.IGNORECASE),
    re.compile(r"^<?[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}>?$"),
    re.compile(r"^\d+(\.\d+)?\s*(kb|mb|gb|bytes?)$", re.IGNORECASE),
    re.compile(r"^(mon|tue|wed|thu|fri|sat|sun),?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.IGNORECASE),
    re.compile(r"^\d{1,2}:\d{2}(\s*[ap]m)?\s*(\(\d+\s+(minutes?|hours?|days?)\s+ago\))?$", re.IGNORECASE),
    re.compile(r"^(inbox|drafts|sent|spam|trash)\s+\d+$", re.IGNORECASE),
]

# Generic web chrome phrases to skip in Article mode
_WEB_CHROME_EXACT = {
    "accept all",
    "reject all",
    "cookie settings",
    "manage cookies",
    "sign in",
    "log in",
    "sign up",
    "subscribe",
    "share",
    "follow",
    "advertisement",
    "sponsored",
    "menu",
    "home",
    "search",
    "skip to content",
    "back to top",
}


def _is_chat_metadata(text: str) -> bool:
    s = text.strip()
    low = s.lower()
    if not s or len(s) <= 1 or low in _CHAT_META_EXACT:
        return True
    if is_phone_number_string(s):
        return True
    if any(pat.match(s) for pat in _CHAT_META_PATTERNS):
        return True
    # Pure small unread counter badge (e.g. "3", "14")
    return s.isdigit() and len(s) <= 4


def _is_email_metadata(text: str) -> bool:
    s = text.strip()
    low = s.lower()
    if not s or len(s) <= 1 or low in _EMAIL_META_EXACT:
        return True
    return any(pat.match(s) for pat in _EMAIL_META_PATTERNS)


def _extract_chat_lines(ocr_lines: list[OCRLine]) -> list[OCRLine]:
    """
    Chat Profile (WhatsApp, Telegram, Slack, Discord):
    - Focuses on the right-hand active conversation pane (ignores left chat list).
    - Drops top contact header (phone number, 'online', 'last seen') & bottom input box.
    - Strips timestamps, date dividers, read receipts, and trailing inline bubble times.
    """
    has_left_pane = any(ln.rel_x2 < 0.34 for ln in ocr_lines)
    right_pane_lines = [ln for ln in ocr_lines if ln.rel_x1 >= 0.28]
    use_right_split = has_left_pane and len(right_pane_lines) >= 2

    cleaned: list[OCRLine] = []
    for ln in ocr_lines:
        if ln.rel_y1 < 0.13 or ln.rel_y2 > 0.89:
            continue
        if use_right_split and ln.rel_x1 < 0.28:
            continue

        stripped = _TRAILING_CHAT_TIME_RE.sub("", ln.text).strip()
        if _is_chat_metadata(stripped) or is_noise_line(stripped):
            continue

        norm = normalize_key(stripped)
        if not norm:
            continue

        cleaned.append(
            OCRLine(
                text=stripped,
                norm=norm,
                words={w for w in norm.split() if len(w) >= 2},
                x=ln.x,
                y=ln.y,
                width=ln.width,
                height=ln.height,
                rel_x1=ln.rel_x1,
                rel_x2=ln.rel_x2,
                rel_y1=ln.rel_y1,
                rel_y2=ln.rel_y2,
            )
        )
    return cleaned


def _extract_email_lines(ocr_lines: list[OCRLine]) -> list[OCRLine]:
    """
    Email Profile (Gmail, Outlook, Proton, Yahoo Mail, Thunderbird):
    - Drops left folder navigation (Inbox, Sent, Drafts) and top search/toolbar.
    - Detects split-pane reading view and locks strictly onto the open right-hand email.
    - Strips noisy metadata (To: me, raw <email@addr>, Reply/Forward/Unsubscribe).
    """
    candidates = [
        ln
        for ln in ocr_lines
        if 0.12 <= ln.rel_y1 and ln.rel_y2 <= 0.93 and ln.rel_x1 >= 0.14
    ]
    if not candidates:
        return []

    left_mid = [ln for ln in candidates if ln.rel_x1 < 0.41 and ln.rel_x2 < 0.48]
    right_pane = [ln for ln in candidates if ln.rel_x1 >= 0.40]
    right_prose_chars = sum(len(ln.norm) for ln in right_pane if not _is_email_metadata(ln.text))

    pane_lines = right_pane if (len(left_mid) >= 3 and right_prose_chars >= 65) else candidates
    return [
        ln for ln in pane_lines if not _is_email_metadata(ln.text) and not is_noise_line(ln.text)
    ]


def _drop_edge_running_headers(body: list[OCRLine]) -> list[OCRLine]:
    """Drop tiny isolated running book headers / footers while preserving large headings."""
    if len(body) >= 4:
        median_h = float(np.median([ln.height for ln in body]))
        first, second = body[0], body[1]
        is_large_heading = first.height >= median_h * 1.18
        if (
            not is_large_heading
            and len(first.words) <= 4
            and first.rel_y1 < 0.14
            and (second.y - (first.y + first.height)) > median_h * 2.5
            and not first.text.endswith((".", "?", "!"))
        ):
            body = body[1:]

    if len(body) >= 4:
        median_h = float(np.median([ln.height for ln in body]))
        last, prev = body[-1], body[-2]
        is_large_heading = last.height >= median_h * 1.18
        if (
            not is_large_heading
            and len(last.words) <= 4
            and last.rel_y2 > 0.87
            and (last.y - (prev.y + prev.height)) > median_h * 2.2
            and not last.text.endswith((".", "?", "!"))
        ):
            body = body[:-1]

    return body


_BOOK_CHROME_PATTERNS = [
    re.compile(r"^do you want to (add|edit) text\b", re.IGNORECASE),
    re.compile(r"\btry premium\b.*\bpdf tool\b", re.IGNORECASE),
    re.compile(r"^(free trial|ask ai assistant|all tools)\b", re.IGNORECASE),
]


def _extract_dominant_column(ocr_lines: list[OCRLine], context: str) -> list[OCRLine]:
    """Book / PDF / Web Article dominant column isolation."""
    filtered: list[OCRLine] = []
    for ln in ocr_lines:
        if is_noise_line(ln.text):
            continue
        if context == "book":
            # Strictly exclude PDF viewer top toolbars, promo banners, & left/right sidebars
            # so blank white pages NEVER fall back to reading UI tool panels.
            if ln.rel_y1 < 0.095 or ln.rel_y2 > 0.965:
                continue
            if ln.rel_x2 <= 0.22 or ln.rel_x1 >= 0.80:
                continue
            # Drop Adobe Acrobat top promo banner (anchored at far-left x<0.06, y<0.13)
            if ln.rel_x1 < 0.06 and ln.rel_y1 < 0.13:
                continue
            if any(pat.search(ln.text) for pat in _BOOK_CHROME_PATTERNS):
                continue
        elif context == "article" and ln.text.strip().lower() in _WEB_CHROME_EXACT:
            continue
        filtered.append(ln)

    if not filtered:
        return []

    # In Book/PDF mode, strict central-page bounds already removed sidebars/toolbars.
    # Keep ALL lines inside the central page so centered big-text headings and short
    # indented mid-paragraphs are NEVER dropped by horizontal histogram slicing!
    if context == "book":
        return _drop_edge_running_headers(filtered)

    bins = np.zeros(20, dtype=np.float32)
    for ln in filtered:
        weight = float(len(ln.norm)) * (1.8 if len(ln.words) >= 4 else 0.5)
        b1 = max(0, min(19, int(ln.rel_x1 * 20)))
        b2 = max(b1, min(19, int(ln.rel_x2 * 20)))
        bins[b1 : b2 + 1] += weight

    peak_bin = int(np.argmax(bins))
    peak_val = float(bins[peak_bin])
    if peak_val <= 0:
        return filtered

    thresh = peak_val * 0.22
    left_bin = peak_bin
    while left_bin > 0 and bins[left_bin - 1] >= thresh:
        left_bin -= 1
    right_bin = peak_bin
    while right_bin < 19 and bins[right_bin + 1] >= thresh:
        right_bin += 1

    col_x1 = max(0.0, left_bin / 20.0 - 0.04)
    col_x2 = min(1.0, (right_bin + 1) / 20.0 + 0.04)

    body = [
        ln
        for ln in filtered
        if (
            max(0.0, min(ln.rel_x2, col_x2) - max(ln.rel_x1, col_x1))
            / max(0.001, ln.rel_x2 - ln.rel_x1)
        )
        >= 0.45
        or (ln.rel_x1 >= col_x1 and ln.rel_x2 <= col_x2)
    ]

    return _drop_edge_running_headers(body or filtered)


_CONTEXT_EXTRACTORS: dict[str, Callable[[list[OCRLine]], list[OCRLine]]] = {
    "chat": _extract_chat_lines,
    "email": _extract_email_lines,
}


def extract_main_body_lines(
    ocr_lines: list[OCRLine],
    context: str = "general",
) -> list[OCRLine]:
    """Route OCR lines through the active context profile (Chat, Email, Book/PDF, Article)."""
    if not ocr_lines:
        return []
    extractor = _CONTEXT_EXTRACTORS.get(context)
    if extractor is not None:
        return extractor(ocr_lines)
    return _extract_dominant_column(ocr_lines, context=context)


def join_lines_as_prose(body_lines: list[OCRLine], context: str = "general") -> str:
    """
    Rejoin wrapped lines into natural spoken prose.
    In Chat mode, detects separate chat bubbles (vertical gap OR side flip between
    incoming left-aligned and sent right-aligned messages) so distinct messages have
    clean sentence/paragraph boundaries.
    """
    if not body_lines:
        return ""

    heights = [ln.height for ln in body_lines if ln.height > 0]
    median_h = float(np.median(heights)) if heights else 20.0
    gap_threshold = median_h * (0.85 if context == "chat" else 1.15)

    parts: list[str] = []
    prev: Optional[OCRLine] = None
    for ln in body_lines:
        txt = ln.text.strip()
        if not txt:
            continue
        if prev is None:
            parts.append(txt)
        else:
            v_gap = ln.y - (prev.y + prev.height)
            side_flipped = context == "chat" and abs(ln.rel_x1 - prev.rel_x1) > 0.14
            if parts[-1].endswith("-") and not parts[-1].endswith(" -") and len(parts[-1]) > 2:
                parts[-1] = parts[-1][:-1] + txt
            elif side_flipped or v_gap > gap_threshold:
                if not parts[-1].endswith((".", "!", "?", ":", '"', "'", "”", "’")):
                    parts[-1] += "."
                parts.append("\n\n" + txt)
            else:
                parts.append(" " + txt)
        prev = ln

    return "".join(parts).strip()


def has_significant_visual_figure(img: Image.Image, ocr_lines: list[OCRLine]) -> bool:
    """Detect whether the main viewport contains a large non-text chart, diagram, or photo."""
    try:
        rgb = np.asarray(img)
        h, w = rgb.shape[:2]
        if h < 120 or w < 120:
            return False

        y1, y2 = int(h * 0.12), int(h * 0.90)
        x1, x2 = int(w * 0.15), int(w * 0.85)
        roi = rgb[y1:y2, x1:x2].copy()
        rh, rw = roi.shape[:2]

        bg_color = tuple(int(c) for c in np.median(roi.reshape(-1, 3), axis=0))
        for ln in ocr_lines:
            lx1 = max(0, int(ln.rel_x1 * w) - x1 - 6)
            ly1 = max(0, int(ln.rel_y1 * h) - y1 - 4)
            lx2 = min(rw, int(ln.rel_x2 * w) - x1 + 6)
            ly2 = min(rh, int(ln.rel_y2 * h) - y1 + 4)
            if lx2 > lx1 and ly2 > ly1:
                roi[ly1:ly2, lx1:lx2] = bg_color

        diff = np.abs(roi.astype(np.int16) - np.array(bg_color, dtype=np.int16))
        mask = (np.max(diff, axis=2) > 28).astype(np.uint8) * 255
        kernel = np.ones((7, 7), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        roi_area = float(rh * rw)
        for cnt in contours:
            if cv2.contourArea(cnt) >= roi_area * 0.14:
                _, _, bw, bh = cv2.boundingRect(cnt)
                if bw >= rw * 0.18 and bh >= rh * 0.16:
                    return True
        return False
    except Exception:
        return False


def is_blank_or_whitespace(
    img: Image.Image,
    ocr_lines: list[OCRLine],
    context: str = "general",
) -> bool:
    """Return True when the active content pane has no meaningful body text to read."""
    body = extract_main_body_lines(ocr_lines, context=context)
    min_chars = 12
    body_chars = sum(len(ln.norm) for ln in body if len(ln.norm) >= 3)
    if body_chars >= min_chars:
        return False

    # In Book/PDF mode, an empty central page is always blank even if UI sidebars exist.
    if context == "book":
        return True

    w, h = img.size
    crop = img.crop((int(w * 0.2), int(h * 0.15), int(w * 0.8), int(h * 0.85))).convert("L")
    std = float(np.std(np.asarray(crop, dtype=np.float32)))
    if std < 14.0:
        return True
    return len(body) <= 1 and body_chars < 15


def find_sentence_y(
    sentence_text: str,
    ocr_lines: list[OCRLine],
    min_y: int = 0,
) -> Optional[int]:
    """
    Return the top screen Y coordinate of the OCR line best matching `sentence_text`
    so gentle teleprompter micro-scrolling knows when reading enters the lower half.
    """
    if not ocr_lines or not sentence_text.strip():
        return None

    norm_sentence = normalize_key(sentence_text)
    if len(norm_sentence) < 4:
        return None
    sent_words = {w for w in norm_sentence.split() if len(w) >= 3} or set(norm_sentence.split())

    best_y: Optional[int] = None
    best_score = 0.0
    for ln in ocr_lines:
        if ln.y + ln.height < min_y - 40:
            continue
        score = 0.0
        if len(ln.norm) >= 8 and (ln.norm in norm_sentence or norm_sentence in ln.norm):
            score = 1.0
        else:
            line_words = {w for w in ln.norm.split() if len(w) >= 3} or ln.words
            if line_words:
                overlap = len(line_words & sent_words)
                cov = overlap / float(len(line_words))
                if overlap >= 2 and cov >= 0.42:
                    score = cov
        if score > best_score:
            best_score = score
            best_y = ln.y
            if score >= 0.99:
                break
    return best_y
