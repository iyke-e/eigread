package com.eigread.android.engine

import java.text.NumberFormat
import java.util.Locale

/**
 * Fast (<1 ms) speech normalizer ported 1-to-1 from eigRead Windows:
 * - Bare domains ("google.com" -> "google dot com"), URLs, emails
 * - Currency ("$2million" -> "2 million dollars", "$4.99" -> "4 dollars and 99 cents")
 * - Phone numbers spoken as grouped digits (never millions/billions)
 * - Calendar years ("1937" -> "nineteen thirty-seven", "1980s" -> "nineteen eighties")
 *   while protecting currency ($1937) and unit counts (1937 kg)
 * - Math chains ("8×8×8" -> "8 times 8 times 8") and numeric ranges ("200–500" -> "200 to 500")
 */
object SpeechNormalizer {

    private val digitWords = mapOf(
        '0' to "zero", '1' to "one", '2' to "two", '3' to "three", '4' to "four",
        '5' to "five", '6' to "six", '7' to "seven", '8' to "eight", '9' to "nine",
    )

    private val ones = arrayOf(
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
        "seventeen", "eighteen", "nineteen",
    )

    private val tens = arrayOf(
        "", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    )

    private val decadePlurals = mapOf(
        20 to "twenties", 30 to "thirties", 40 to "forties", 50 to "fifties",
        60 to "sixties", 70 to "seventies", 80 to "eighties", 90 to "nineties",
    )

    private val currencyNames = mapOf(
        "$" to Pair("dollar", "dollars"),
        "£" to Pair("pound", "pounds"),
        "€" to Pair("euro", "euros"),
        "₦" to Pair("naira", "naira"),
        "¥" to Pair("yen", "yen"),
    )

    private val currencyCents = mapOf(
        "$" to "cents",
        "£" to "pence",
        "€" to "cents",
        "₦" to "kobo",
    )

    private val scaleWords = mapOf(
        "k" to "thousand", "thousand" to "thousand",
        "m" to "million", "mn" to "million", "mil" to "million", "million" to "million",
        "b" to "billion", "bn" to "billion", "bil" to "billion", "billion" to "billion",
        "t" to "trillion", "tn" to "trillion", "trillion" to "trillion",
    )

    private val unitAfterNumber = setOf(
        "dollars", "dollar", "pounds", "pound", "euros", "euro", "naira", "yen", "cents",
        "miles", "mile", "km", "meters", "metres", "feet", "ft", "inches", "cm", "mm",
        "kg", "kilograms", "lbs", "pounds", "grams", "tons", "ounces", "liters", "gallons",
        "mb", "gb", "tb", "kb", "bytes", "megabytes", "gigabytes", "px", "pixels",
        "percent", "hours", "minutes", "seconds", "days", "weeks", "months", "people",
        "users", "pages", "words", "items", "copies", "shares", "points", "times",
    )

    private val emailHeaderRegex = Regex("""<[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}>""")
    private val urlRegex = Regex("""https?://[^\s<>()]+|www\.[^\s<>()]+""", RegexOption.IGNORE_CASE)
    private val emailRegex = Regex("""\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b""")
    private val bareDomainRegex = Regex(
        """(?<![a-zA-Z0-9@/_-])([a-zA-Z0-9-]{2,}(?:\.[a-zA-Z0-9-]{2,})*\.(?:com|org|net|io|ai|co|edu|gov|dev|app|me|uk|ng|ca|de|fr|in|xyz|info|biz|tv|gg))(?![a-zA-Z0-9/_-])""",
        RegexOption.IGNORE_CASE,
    )
    private val currencyRegex = Regex(
        """([$£€₦¥])\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*(trillion|billion|million|thousand|tn|bn|mn|bil|mil|[kmbt])?(?![a-zA-Z0-9])""",
        RegexOption.IGNORE_CASE,
    )
    private val phoneRegex = Regex(
        """(?<!\w)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?|\d{2,4}[\s.-])\d{3,4}[\s.-]\d{3,5}(?!\w)"""
    )
    private val purePhoneCheckRegex = Regex(
        """^\s*(?:\+?\d[\d\s().-]{6,18}\d)\s*$"""
    )
    private val longDigitsRegex = Regex("""(?<![\d,.])\d{7,15}(?![\d,.])""")
    private val time24hRegex = Regex("""\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s*([ap]\.?m\.?))?""", RegexOption.IGNORE_CASE)
    private val yearCandidateRegex = Regex("""(?<![\d.,$£€₦¥+-])\b(1[0-9]{3}|20[0-9]{2})(s)?\b(?!(?:[.,]\d|\d))""")
    private val multRegex = Regex("""(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)""")
    private val plusChainRegex = Regex("""(\d+(?:\.\d+)?)\s*\+\s*(\d+(?:\.\d+)?)""")
    private val numRangeRegex = Regex("""\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*[–—-]\s*(\d+(?:,\d{3})*(?:\.\d+)?)\b""")
    private val emojiSymbolRegex = Regex("""[\p{So}\p{Cs}✓✔•▪▫★☆→←↑↓]+""")
    private val markdownNoiseRegex = Regex("""[*_`#~|]+""")
    private val repeatedPunctRegex = Regex("""([!?.,])\1{2,}""")
    private val spaceBeforePunctRegex = Regex("""\s+([,.;:!?])""")
    private val multiSpaceRegex = Regex("""\s+""")

    private val abbreviations = listOf(
        Regex("""\be\.g\.""", RegexOption.IGNORE_CASE) to "for example",
        Regex("""\bi\.e\.""", RegexOption.IGNORE_CASE) to "that is",
        Regex("""\betc\.""", RegexOption.IGNORE_CASE) to "etcetera",
        Regex("""\bvs\.""", RegexOption.IGNORE_CASE) to "versus",
        Regex("""\bDr\.""") to "Doctor",
        Regex("""\bMr\.""") to "Mister",
        Regex("""\bMrs\.""") to "Missus",
        Regex("""\bMs\.""") to "Ms",
        Regex("""\bProf\.""") to "Professor",
    )

    fun isPhoneNumberString(text: String): Boolean {
        val trimmed = text.trim()
        if (!purePhoneCheckRegex.matches(trimmed)) return false
        val digits = trimmed.count { it.isDigit() }
        return digits in 7..15
    }

    fun normalizeForSpeech(text: String, context: ReadingContext = ReadingContext.GENERAL): String {
        if (text.isBlank()) return ""
        var s = text.trim()

        if (context == ReadingContext.EMAIL) {
            s = emailHeaderRegex.replace(s, "")
        }

        // 1. URLs, emails, and bare domains first so dots are spoken as "dot"
        s = urlRegex.replace(s) { replaceUrl(it.value) }
        s = emailRegex.replace(s) { it.value.replace("@", " at ").replace(".", " dot ") }
        s = bareDomainRegex.replace(s) { it.groupValues[1].replace(".", " dot ") }

        // 2. Currency BEFORE phone numbers so $100000000 never becomes phone digits
        s = currencyRegex.replace(s) { replaceCurrency(it) }

        // 3. Phone numbers & long digit strings spoken digit-by-digit
        s = phoneRegex.replace(s) { replacePhone(it.value) }
        s = longDigitsRegex.replace(s) { digitsToSpoken(it.value) }

        // 4. Natural 24h time & calendar years
        s = time24hRegex.replace(s) { replaceTime(it) }
        s = normalizeYears(s)

        // 5. Math chains & numeric ranges
        while (multRegex.containsMatchIn(s)) {
            s = multRegex.replace(s, "$1 times $2")
        }
        while (plusChainRegex.containsMatchIn(s)) {
            s = plusChainRegex.replace(s, "$1 plus $2")
        }
        s = numRangeRegex.replace(s, "$1 to $2")

        // 6. Common abbreviations
        for ((pat, repl) in abbreviations) {
            s = pat.replace(s, repl)
        }

        // 7. Strip emojis, markdown symbols, and excess whitespace
        s = emojiSymbolRegex.replace(s, " ")
        s = markdownNoiseRegex.replace(s, "")
        s = repeatedPunctRegex.replace(s, "$1")
        s = spaceBeforePunctRegex.replace(s, "$1")
        return multiSpaceRegex.replace(s, " ").trim()
    }

    private fun replaceUrl(raw: String): String {
        val cleaned = raw.replace(Regex("""^https?://""", RegexOption.IGNORE_CASE), "")
            .replace(Regex("""^www\.""", RegexOption.IGNORE_CASE), "")
            .trimEnd('.', ',', ';', ')', ']')
        val host = cleaned.substringBefore('/').substringBefore('?')
        return host.replace(".", " dot ")
    }

    private fun replaceCurrency(m: MatchResult): String {
        val sym = m.groupValues[1]
        val wholeRaw = m.groupValues[2].replace(",", "")
        val fracRaw = m.groupValues[3]
        val scaleRaw = m.groupValues[4].lowercase()
        val (singular, plural) = currencyNames[sym] ?: Pair("dollar", "dollars")

        val scaleWord = scaleWords[scaleRaw]
        if (scaleWord != null) {
            val numStr = if (fracRaw.isNotEmpty()) "$wholeRaw.$fracRaw" else wholeRaw
            return "$numStr $scaleWord $plural"
        }

        val wholeNum = wholeRaw.toLongOrNull()
        val formattedWhole = if (wholeNum != null && wholeRaw.length >= 5) {
            NumberFormat.getNumberInstance(Locale.US).format(wholeNum)
        } else {
            wholeRaw
        }

        if (fracRaw.isNotEmpty() && fracRaw.length == 2 && currencyCents.containsKey(sym)) {
            val centsVal = fracRaw.toIntOrNull() ?: 0
            val unitWord = if (wholeNum == 1L) singular else plural
            return if (centsVal == 0) {
                "$formattedWhole $unitWord"
            } else {
                "$formattedWhole $unitWord and $centsVal ${currencyCents[sym]}"
            }
        }

        val unitWord = if (wholeNum == 1L && fracRaw.isEmpty()) singular else plural
        val numStr = if (fracRaw.isNotEmpty()) "$formattedWhole.$fracRaw" else formattedWhole
        return "$numStr $unitWord"
    }

    private fun digitsToSpoken(digits: String): String {
        return digits.mapNotNull { digitWords[it] }.joinToString(" ")
    }

    private fun replacePhone(raw: String): String {
        val leadingPlus = raw.trim().startsWith("+")
        val groups = raw.split(Regex("""[\s().-]+""")).filter { it.isNotEmpty() }
        val spokenGroups = groups.map { digitsToSpoken(it) }.filter { it.isNotEmpty() }
        val joined = spokenGroups.joinToString(", ")
        return if (leadingPlus) "plus $joined" else joined
    }

    private fun replaceTime(m: MatchResult): String {
        val hour = m.groupValues[1].toIntOrNull() ?: return m.value
        val minute = m.groupValues[2].toIntOrNull() ?: return m.value
        val ampm = m.groupValues[3].replace(".", "").lowercase()

        val (h12, period) = when {
            ampm == "am" || ampm == "pm" -> Pair(if (hour == 0) 12 else hour, ampm.uppercase())
            hour == 0 -> Pair(12, "AM")
            hour in 13..23 -> Pair(hour - 12, "PM")
            else -> Pair(hour, "")
        }

        val minPart = when {
            minute == 0 -> if (period.isEmpty()) "o'clock" else ""
            minute < 10 -> "oh $minute"
            else -> minute.toString()
        }
        return listOf(h12.toString(), minPart, period).filter { it.isNotEmpty() }.joinToString(" ")
    }

    private fun normalizeYears(text: String): String {
        return yearCandidateRegex.replace(text) { m ->
            val year = m.groupValues[1].toIntOrNull() ?: return@replace m.value
            val isPlural = m.groupValues[2] == "s"
            val after = text.substring(m.range.last + 1).trimStart()
            val nextWord = after.takeWhile { it.isLetter() }.lowercase()
            if (nextWord in unitAfterNumber) return@replace m.value

            val before = text.substring(0, m.range.first).trimEnd().lowercase()
            if (before.endsWith("#") || before.endsWith("no.") || before.endsWith("number")) {
                return@replace m.value
            }

            speakYear(year, isPlural)
        }
    }

    private fun speakYear(year: Int, plural: Boolean): String {
        if (year in 2000..2009) {
            val rem = year - 2000
            return when {
                plural && rem == 0 -> "two thousands"
                rem == 0 -> "two thousand"
                else -> "two thousand ${ones[rem]}"
            }
        }
        val high = year / 100
        val low = year % 100
        val highWord = twoDigitWord(high)
        if (plural && low in decadePlurals) {
            return "$highWord ${decadePlurals[low]}"
        }
        val lowWord = when {
            low == 0 -> if (plural) "hundreds" else "hundred"
            low < 10 -> "oh ${ones[low]}"
            else -> twoDigitWord(low)
        }
        return "$highWord $lowWord"
    }

    private fun twoDigitWord(n: Int): String {
        if (n < 20) return ones[n]
        val t = tens[n / 10]
        val u = n % 10
        return if (u == 0) t else "$t-${ones[u]}"
    }
}
