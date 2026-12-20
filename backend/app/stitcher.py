from __future__ import annotations

import re
from difflib import SequenceMatcher

# Ignore common PDF watermarks, standalone URLs, or bare page numbers
_NOISE_PATTERNS = [
    re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE),
    re.compile(r"^[a-z0-9-]+\.(com|org|net|io|pdf|edu|gov)$", re.IGNORECASE),
    re.compile(r"^(page\s*)?\d{1,5}(\s*/\s*\d{1,5})?$", re.IGNORECASE),
]


def is_noise_line(text: str) -> bool:
    s = text.strip()
    if len(s) < 2:
        return True
    for pat in _NOISE_PATTERNS:
        if pat.match(s):
            return True
    return False


def split_sentences(text: str) -> list[str]:
    """
    Split extracted prose into clean sentences WITHOUT chopping at commas/colons
    so speech flows naturally with proper intonation.
    """
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []

    raw_parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", cleaned)
    chunks: list[str] = []
    for part in raw_parts:
        part = part.strip()
        if not part or is_noise_line(part):
            continue
        # Only break an extraordinarily long run-on sentence (>380 chars)
        if len(part) > 380:
            sub = re.split(r"(?<=[;:])\s+", part)
            buf = ""
            for s in sub:
                if len(buf) + len(s) + 1 <= 320:
                    buf = f"{buf} {s}".strip()
                else:
                    if buf:
                        chunks.append(buf)
                    buf = s
            if buf:
                chunks.append(buf)
        else:
            chunks.append(part)
    return chunks


def normalize_key(text: str) -> str:
    """Lowercase alphanumeric key shared by deduplication, OCR, and layout matching."""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def is_sentence_duplicate(candidate: str, recent_sentences: list[str]) -> bool:
    """
    Return True if `candidate` already appeared in `recent_sentences` (sliding window
    of the last 45 sentences). Uses exact, substring, SequenceMatcher, AND word-overlap
    matching so minor OCR typos (e.g. 'RICHr' vs 'RICHT3', 'necessty' vs 'necessity')
    never trick eigRead into repeating an already-read paragraph.
    """
    norm_cand = normalize_key(candidate)
    if len(norm_cand) < 4:
        return True

    cand_words = {w for w in norm_cand.split() if len(w) >= 3}
    recent = recent_sentences[-45:]
    joined_recent = " ".join(normalize_key(s) for s in recent)
    if len(norm_cand) >= 14 and norm_cand in joined_recent:
        return True

    for prev in recent:
        norm_prev = normalize_key(prev)
        if not norm_prev:
            continue
        if norm_cand == norm_prev:
            return True
        if len(norm_cand) >= 14 and norm_cand in norm_prev:
            return True
        # Only let a shorter previous snippet suppress a longer candidate if it covers >=80%
        # of the candidate (prevents a truncated bottom-edge line from swallowing the full sentence!)
        if len(norm_prev) >= 14 and norm_prev in norm_cand and len(norm_prev) >= len(norm_cand) * 0.80:
            return True
        # Word-set overlap catches OCR noise like "0 Pause" or "RICHr" inside a repeated sentence
        if len(cand_words) >= 4:
            prev_words = {w for w in norm_prev.split() if len(w) >= 3}
            if prev_words:
                inter = len(cand_words & prev_words)
                if (inter / float(len(cand_words))) >= 0.72:
                    return True
        if SequenceMatcher(None, norm_cand, norm_prev).ratio() >= 0.78:
            return True

    return False
