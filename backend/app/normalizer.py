from __future__ import annotations

import re

_DIGIT_WORDS = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
}

_ONES = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_DECADE_PLURALS = {
    0: "hundreds",
    10: "tens",
    20: "twenties",
    30: "thirties",
    40: "forties",
    50: "fifties",
    60: "sixties",
    70: "seventies",
    80: "eighties",
    90: "nineties",
}

# Measurement / quantity units that indicate a 4-digit number is a count, NOT a year
_NON_YEAR_FOLLOW_RE = re.compile(
    r"^\s*(?:kg|g|mg|km|m|cm|mm|mi|ft|lb|lbs|oz|px|pt|em|rem|kb|mb|gb|tb|hz|khz|mhz|ghz|"
    r"w|kw|mw|v|ma|mah|%|percent|dollars?|euros?|pounds?|naira|yen|rupees?|"
    r"people|users?|pages?|items?|words?|bytes?|lines?|files?|miles?|feet|meters?|metres?|"
    r"hours?|minutes?|seconds?|days?|weeks?|months?|years?\s+old|copies|times|units?|points?|"
    r"calories|tons?|tonnes?|acres?|seats?|employees?|students?|books?|cars?|homes?|houses?)\b",
    re.IGNORECASE,
)

# Strong year context words immediately preceding a 4-digit year (e.g. "in 1937", "May 12, 1937")
_YEAR_PREFIX_RE = re.compile(
    r"(?:\b(?:in|since|by|from|to|until|till|before|after|during|around|circa|year|years|"
    r"born|died|founded|established|published|released|written|created|copyright|summer|winter|"
    r"spring|autumn|fall|early|mid|late|the|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s*,?\s*|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?,?\s*|"
    r"[©(\[–—-]\s*)$",
    re.IGNORECASE,
)

# Currency symbols followed by numbers and optional magnitude suffixes:
# $2million, $2.5 million, $500k, $1.2B, $1,000, $4.99, £50m, €200, ₦5,000
_CURRENCY_INFO = {
    "$": ("dollar", "dollars", "cent", "cents"),
    "£": ("pound", "pounds", "penny", "pence"),
    "€": ("euro", "euros", "cent", "cents"),
    "₦": ("naira", "naira", "kobo", "kobo"),
    "¥": ("yen", "yen", "", ""),
}

_MAGNITUDE_WORDS = {
    "k": "thousand",
    "thousand": "thousand",
    "m": "million",
    "mn": "million",
    "mil": "million",
    "million": "million",
    "b": "billion",
    "bn": "billion",
    "bil": "billion",
    "billion": "billion",
    "t": "trillion",
    "tn": "trillion",
    "trillion": "trillion",
}

_CURRENCY_RE = re.compile(
    r"(?:US|U\.S\.|CA|AU)?([$£€₦¥])\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(trillion|billion|million|thousand|tn|bn|bil|mn|mil|t|b|m|k)\b)?",
    re.IGNORECASE,
)

# 4-digit candidate year (1100-2099) with optional 's' for decades (1980s, 1990s)
# Allows trailing sentence punctuation like "in 1937." or "in 1937," while skipping decimals (1937.5) & currency ($1937)
_YEAR_CANDIDATE_RE = re.compile(
    r"(?<![\w$£€¥₦/:])(?<!\d[.,])((?:1[1-9]|20)\d{2})(s)?(?![\w/:])(?![.,]\d)"
)

# International & local phone numbers (explicitly excludes currency prefixes $ £ € ₦ ¥)
_PHONE_RE = re.compile(
    r"(?<![\w$£€¥₦])(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{2,4}(?!\w)"
)

# Standalone long digit sequences (8-15 digits, e.g. 08031234567) that aren't currency
_LONG_DIGITS_RE = re.compile(
    r"(?<![\w$£€¥₦,])\d{8,15}(?!\w)(?!\s*(?:dollars?|pounds?|euros?|naira|yen)\b)",
    re.IGNORECASE,
)

# Math & numeric range symbols seen in books (e.g. "8×8×8", "200–500 megabytes", "8+8+8")
_MULT_RE = re.compile(r"(\d)\s*[×]\s*(\d)")
_PLUS_CHAIN_RE = re.compile(r"(\d)\s*\+\s*(\d)")
_NUM_RANGE_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*[–—]\s*(\d+(?:\.\d+)?)\b")

# URLs (http/https/www)
_URL_RE = re.compile(r"(?:https?://|www\.)([^\s/$.?#][^\s\"')>\]]*)", re.IGNORECASE)

# Bare domain names without http/www (supports quotes/brackets like "google.com" or (bbc.co.uk))
_TLDS = (
    r"com|org|net|io|ai|co|edu|gov|dev|app|me|tv|gg|so|xyz|info|biz|tech|cloud|news|store|site|online"
    r"|uk|ng|us|ca|au|de|fr|in|jp|za|ke|gh|eu|nl|ch|se"
)
_BARE_DOMAIN_RE = re.compile(
    rf"(?<![@\w/.-])((?:[a-zA-Z0-9-]+\.)+(?:co\.(?:uk|za|ke|jp|in|nz)|com\.(?:ng|au|br|mx)|(?:{_TLDS})))(?:/[^\s,.;:!?)>\"'\]]*)?(?=$|[\s,.;:!?)>\"'”’\]])",
    re.IGNORECASE,
)

# Email addresses
_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b")

# 24-hour times like 14:32 or 09:05 (not ratios or versions)
_TIME_24H_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s*([AaPp]\.?[Mm]\.?))?")

# Common abbreviations for smooth natural speech
_ABBREV_MAP = [
    (re.compile(r"\be\.g\.,?", re.IGNORECASE), "for example,"),
    (re.compile(r"\bi\.e\.,?", re.IGNORECASE), "that is,"),
    (re.compile(r"\betc\.", re.IGNORECASE), "et cetera."),
    (re.compile(r"\bw/o\b", re.IGNORECASE), "without"),
    (re.compile(r"\bw/\b", re.IGNORECASE), "with"),
    (re.compile(r"\bapprox\.", re.IGNORECASE), "approximately"),
    (re.compile(r"\bvs\.?\b", re.IGNORECASE), "versus"),
]

# Decorative symbols / markdown / repeated punctuation / emoji clusters
_EMOJI_SYMBOL_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0F"
    "\u200d"
    "]+",
    flags=re.UNICODE,
)
_MARKDOWN_NOISE_RE = re.compile(r"[*_`~#•▪▸►◆■□✓✔✕✖]+")


def is_phone_number_string(text: str) -> bool:
    """Return True if the entire string is just a phone number (e.g. chat contact header)."""
    s = text.strip()
    if not s:
        return False
    digits = re.sub(r"\D", "", s)
    if not (7 <= len(digits) <= 15):
        return False
    # Check that non-digit characters are only phone punctuation (+, -, spaces, parens, dots)
    non_phone = re.sub(r"[\d\s+\-().]", "", s)
    return len(non_phone) == 0


def _digits_to_spoken(raw: str) -> str:
    """Convert a phone number into natural grouped spoken digits instead of millions/billions."""
    s = raw.strip()
    prefix = "plus " if s.startswith("+") else ""
    digits = re.sub(r"\D", "", s)
    if len(digits) < 7:
        return raw

    # Group into readable 3-4 digit clusters (e.g. 0803 123 4567 -> "zero eight zero three, ...")
    groups: list[str] = []
    i = 0
    n = len(digits)
    while i < n:
        rem = n - i
        step = 4 if rem == 4 or (i == 0 and n == 11) else 3
        chunk = digits[i : i + step]
        groups.append(" ".join(_DIGIT_WORDS[d] for d in chunk))
        i += step
    return prefix + ", ".join(groups)


def _replace_phone(match: re.Match) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    # Avoid touching dates like 12/19/2026 or 2026-12-19 or short numbers like 100-200
    if len(digits) < 9 or len(digits) > 15:
        return raw
    if re.match(r"^\d{4}[-.]\d{2}[-.]\d{2}$", raw.strip()):
        return raw
    return _digits_to_spoken(raw)


def _replace_url(match: re.Match) -> str:
    rest = match.group(1)
    domain = rest.split("/")[0].split("?")[0].lower()
    domain = re.sub(r"^www\.", "", domain)
    domain_spoken = domain.replace(".", " dot ")
    return f"a link to {domain_spoken}"


def _replace_bare_domain(match: re.Match) -> str:
    domain = match.group(1).lower()
    # Avoid matching abbreviations or single-letter prefixes like "a.co" unless multi-char host
    host = domain.split(".")[0]
    if len(host) < 2:
        return match.group(0)
    return domain.replace(".", " dot ")


def _two_digit_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    t, o = divmod(n, 10)
    return f"{_TENS[t]}-{_ONES[o]}" if o else _TENS[t]


def _year_to_words(year: int, is_decade: bool = False) -> str:
    """
    Convert a calendar year into natural human English speech:
      1937  -> 'nineteen thirty-seven'
      1905  -> 'nineteen oh five'
      1900  -> 'nineteen hundred'
      1980s -> 'nineteen eighties'
      2000  -> 'two thousand'
      2008  -> 'two thousand eight'
      2026  -> 'twenty twenty-six'
    """
    century, rem = divmod(year, 100)

    if century == 20:
        if rem == 0:
            return "two thousands" if is_decade else "two thousand"
        if rem < 10:
            return f"two thousand {_ONES[rem]}"
        if is_decade and rem in _DECADE_PLURALS:
            return f"twenty {_DECADE_PLURALS[rem]}"
        return f"twenty {_two_digit_words(rem)}"

    century_word = _two_digit_words(century)
    if rem == 0:
        return f"{century_word} hundreds" if is_decade else f"{century_word} hundred"
    if rem < 10:
        return f"{century_word} oh {_ONES[rem]}"
    if is_decade and rem in _DECADE_PLURALS:
        return f"{century_word} {_DECADE_PLURALS[rem]}"
    return f"{century_word} {_two_digit_words(rem)}"


def _replace_currency(match: re.Match) -> str:
    sym = match.group(1)
    num_str = match.group(2)
    mag_raw = match.group(3)
    singular, plural, sub_singular, sub_plural = _CURRENCY_INFO.get(
        sym, ("dollar", "dollars", "cent", "cents")
    )

    # Case 1: Magnitude suffix ($2million -> "2 million dollars", $500k -> "500 thousand dollars")
    if mag_raw:
        mag_word = _MAGNITUDE_WORDS.get(mag_raw.lower(), mag_raw.lower())
        return f"{num_str} {mag_word} {plural}"

    # Case 2: Dollars & cents ($4.99 -> "4 dollars and 99 cents")
    clean_num = num_str.replace(",", "")
    if "." in clean_num and sub_plural:
        whole_part, dec_part = clean_num.split(".", 1)
        if len(dec_part) == 2 and dec_part.isdigit():
            whole_val = int(whole_part) if whole_part.isdigit() else 0
            cents_val = int(dec_part)
            unit = singular if whole_val == 1 else plural
            if cents_val == 0:
                return f"{whole_part} {unit}"
            sub_unit = sub_singular if cents_val == 1 else sub_plural
            if whole_val == 0:
                return f"{cents_val} {sub_unit}"
            return f"{whole_part} {unit} and {cents_val} {sub_unit}"

    # Case 3: Plain amount ($1 -> "1 dollar", $100000000 -> "100,000,000 dollars")
    try:
        val = float(clean_num)
    except ValueError:
        val = 2.0
    unit = singular if val == 1.0 else plural
    if "," not in num_str and "." not in num_str and clean_num.isdigit() and len(clean_num) >= 5:
        num_str = f"{int(clean_num):,}"
    return f"{num_str} {unit}"


def _normalize_years(text: str) -> str:
    def _repl(match: re.Match) -> str:
        year = int(match.group(1))
        is_decade = bool(match.group(2))
        start, end = match.span()

        before = text[max(0, start - 32) : start]
        after = text[end : min(len(text), end + 24)]

        # Never treat numbers followed by measurement/count units as years
        if not is_decade and _NON_YEAR_FOLLOW_RE.match(after):
            return match.group(0)

        # Decades like 1930s / 1990s / 2020s are almost always years
        if is_decade and (year % 10 == 0):
            return _year_to_words(year, is_decade=True)

        # Explicit year context words ("in 1937", "May 12, 1937", "(1937)", "1914-1918")
        has_prefix = bool(_YEAR_PREFIX_RE.search(before))
        has_range_after = bool(re.match(r"^\s*[–—-]\s*(?:1[1-9]|20)\d{2}\b", after))
        if has_prefix or has_range_after:
            return _year_to_words(year, is_decade=False)

        # Modern/historical standalone years (1800-2039) at sentence start or bare prose
        if 1800 <= year <= 2039 and not re.search(r"[#№]\s*$", before):
            return _year_to_words(year, is_decade=False)

        return match.group(0)

    return _YEAR_CANDIDATE_RE.sub(_repl, text)


def _replace_time(match: re.Match) -> str:
    hour = int(match.group(1))
    minute = int(match.group(2))
    ampm = match.group(3)

    if ampm:
        period = "AM" if ampm.lower().startswith("a") else "PM"
        h12 = hour % 12 or 12
    elif hour >= 13 or (hour == 0):
        period = "PM" if hour >= 12 else "AM"
        h12 = hour % 12 or 12
    else:
        # Ambiguous 1-12 time without AM/PM (e.g. 10:30) — keep natural
        period = ""
        h12 = hour

    if minute == 0:
        min_part = "o'clock" if not period else ""
    elif minute < 10:
        min_part = f"oh {minute}"
    else:
        min_part = str(minute)

    return " ".join(p for p in [str(h12), min_part, period] if p)


def normalize_for_speech(text: str, context: str = "general") -> str:
    """
    Fast (<1ms) speech normalizer run right before Kokoro-82M synthesis so phone numbers,
    URLs, emails, 24-hour times, abbreviations, and symbols sound completely natural.
    """
    if not text or not text.strip():
        return ""

    s = text.strip()

    # Strip raw angle-bracket email headers like "<sender@example.com>"
    if context == "email":
        s = re.sub(r"<[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}>", "", s)

    # 1. URLs, emails, and bare domains first
    s = _URL_RE.sub(_replace_url, s)
    s = _EMAIL_RE.sub(lambda m: m.group(0).replace("@", " at ").replace(".", " dot "), s)
    s = _BARE_DOMAIN_RE.sub(_replace_bare_domain, s)

    # 2. Natural currency BEFORE phone numbers (so $100000000 is never read as phone digits!)
    s = _CURRENCY_RE.sub(_replace_currency, s)

    # 3. Standalone phone/account numbers (never read as billions/millions)
    s = _PHONE_RE.sub(_replace_phone, s)
    s = _LONG_DIGITS_RE.sub(lambda m: _digits_to_spoken(m.group(0)), s)

    # 4. Natural time & calendar year pronunciation
    s = _TIME_24H_RE.sub(_replace_time, s)
    s = _normalize_years(s)

    # 5. Math chains ("8×8×8" -> "8 times 8 times 8", "8+8+8" -> "8 plus 8 plus 8") and ranges ("200–500" -> "200 to 500")
    while _MULT_RE.search(s):
        s = _MULT_RE.sub(r"\1 times \2", s)
    while _PLUS_CHAIN_RE.search(s):
        s = _PLUS_CHAIN_RE.sub(r"\1 plus \2", s)
    s = _NUM_RANGE_RE.sub(r"\1 to \2", s)

    # Abbreviations
    for pat, repl in _ABBREV_MAP:
        s = pat.sub(repl, s)

    # Clean emojis, markdown stars, checkmarks, and excessive punctuation
    s = _EMOJI_SYMBOL_RE.sub(" ", s)
    s = _MARKDOWN_NOISE_RE.sub("", s)
    s = re.sub(r"([!?.,])\1{2,}", r"\1", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s
